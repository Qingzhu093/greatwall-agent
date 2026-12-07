"""控制面子域 1：工作区与 Worktree 同步、公开输入/裁决同步、物理快照与工具扫描。"""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
from pathlib import Path
from typing import Any

from ...evaluators.isolated_runner import sha256_file
from ..db_schema import (
    ERR_INVALID_INPUT,
    FailClosedError,
    resolve_storage_paths,
    rw_immediate_tx,
    utc_now_iso,
)
from ..mcp_core_helpers import core_python_root
from .blind_sanitize import _SENSITIVE_COMMENT_RE, sanitize_blind_str, sanitize_blind_text  # noqa: F401

_PUBLIC_INPUT_DEFAULT_DIRS = (
    "source_materials",
    "problem_pack",
    "inputs",
    "data",
    "rulings",
    "attachments",
    "附件",
)
_PUBLIC_INPUT_TOP_EXTS = frozenset(
    {".md", ".txt", ".pdf", ".doc", ".docx", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xlsx"}
)
_FORBIDDEN_SHARED_NAMES = frozenset(
    {
        "worktrees",
        "evaluators",
        "final_delivery",
        "logs",
        "paper",
        "simulator",
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".dsh",
        ".pytest_cache",
        ".mypy_cache",
    }
)


def _is_forbidden_public_path(rel_parts: tuple[str, ...]) -> bool:
    for part in rel_parts:
        low = part.lower()
        if low in _FORBIDDEN_SHARED_NAMES:
            return True
        if low.startswith("_hidden") or low.startswith("greatwall.db"):
            return True
    return False


def discover_public_input_entries(
    workspace_root: str,
    explicit_rel_paths: list[str] | None = None,
) -> list[str]:
    """发现工作区公开题面、输入数据与《补充裁决文档》（严格排除 worktrees/_hidden*/evaluators/final_delivery 等隔离目录）。"""
    ws = Path(os.path.realpath(workspace_root or ""))
    if not ws.is_dir():
        return []
    found: list[str] = []
    seen: set[str] = set()

    def _add_rel(rel_posix: str) -> None:
        norm = rel_posix.strip().strip("/")
        if not norm or norm in seen:
            return
        seen.add(norm)
        found.append(norm)

    # 1. 显式声明的公开输入 / 裁决文档路径
    for raw in explicit_rel_paths or []:
        rel_str = str(raw or "").strip().replace("\\", "/")
        if not rel_str or "\x00" in rel_str:
            continue
        try:
            cand = Path(os.path.realpath(ws / rel_str))
            rel = cand.relative_to(ws)
        except Exception:
            continue
        if not cand.exists() or not rel.parts or _is_forbidden_public_path(rel.parts):
            continue
        _add_rel(rel.as_posix())

    # 2. 自动探测常规公开输入目录与工作区顶层公开文档
    for dname in _PUBLIC_INPUT_DEFAULT_DIRS:
        dpath = ws / dname
        if dpath.is_dir() and not _is_forbidden_public_path((dname,)):
            _add_rel(dname)

    try:
        for child in sorted(ws.iterdir(), key=lambda p: p.name.lower()):
            if not child.is_file():
                continue
            if _is_forbidden_public_path((child.name,)):
                continue
            if child.suffix.lower() in _PUBLIC_INPUT_TOP_EXTS:
                _add_rel(child.name)
    except OSError:
        pass

    return found


def _link_or_copy_readonly_file(src: str | Path, dst: str | Path) -> str:
    """只读公共资产同步优先走同卷硬链接（零额外磁盘占用），跨卷或异常自动安全回退 copy2。"""
    src_p = Path(src)
    dst_p = Path(dst)
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    if dst_p.exists() or dst_p.is_symlink():
        try:
            os.chmod(dst_p, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        try:
            dst_p.unlink()
        except OSError:
            pass
    try:
        os.link(src_p, dst_p)
        return str(dst_p)
    except OSError:
        return str(shutil.copy2(src_p, dst_p))


def sync_public_inputs_to_worktree(
    workspace_root: str,
    target_root: str | Path,
    explicit_rel_paths: list[str] | None = None,
    *,
    rulings_revision_dir: Path | None = None,
    skip_live_rulings: bool = False,
) -> list[str]:
    """将公开题面、公开输入与《补充裁决文档》同步到目标沙箱/工作树的 `inputs/` 目录。"""
    ws = Path(os.path.realpath(workspace_root or ""))
    tgt_base = Path(os.path.realpath(str(target_root)))
    if not ws.is_dir() or not tgt_base.is_dir():
        return []
    entries = discover_public_input_entries(str(ws), explicit_rel_paths)
    inputs_dir = tgt_base / "inputs"
    mounted: list[str] = []

    if entries or (rulings_revision_dir and rulings_revision_dir.is_dir()):
        inputs_dir.mkdir(parents=True, exist_ok=True)

    for rel_posix in entries:
        if skip_live_rulings and (rel_posix == "rulings" or rel_posix.startswith("rulings/")):
            continue
        src = ws / rel_posix
        if not src.exists():
            continue
        # 若来源本身就是工作区顶层的 `inputs/` 或 `inputs/...`，剥去重复前缀避免出现 `inputs/inputs/...`
        if rel_posix == "inputs":
            dst = inputs_dir
        elif rel_posix.startswith("inputs/"):
            dst = inputs_dir / rel_posix[len("inputs/") :]
        else:
            dst = inputs_dir / rel_posix
        try:
            if src.is_dir():
                for fp in sorted(src.rglob("*")):
                    if not fp.is_file() or fp.suffix.lower() == ".pyc" or "__pycache__" in fp.parts:
                        continue
                    rel_sub = fp.relative_to(src)
                    if _is_forbidden_public_path(rel_sub.parts):
                        continue
                    out_fp = dst / rel_sub
                    out_fp.parent.mkdir(parents=True, exist_ok=True)
                    _link_or_copy_readonly_file(fp, out_fp)
                    mounted.append(out_fp.relative_to(tgt_base).as_posix())
            elif src.is_file():
                if src.suffix.lower() == ".pyc":
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                _link_or_copy_readonly_file(src, dst)
                mounted.append(dst.relative_to(tgt_base).as_posix())
        except OSError:
            continue

    # 若指定历史裁决快照目录（用于旧 spec_revision 手稿盲审），只挂载该版本对应的 rulings/
    if rulings_revision_dir and rulings_revision_dir.is_dir():
        dst_rulings = inputs_dir / "rulings"
        for fp in sorted(rulings_revision_dir.rglob("*")):
            if not fp.is_file() or fp.name == "_manifest.json":
                continue
            rel_sub = fp.relative_to(rulings_revision_dir)
            out_fp = dst_rulings / rel_sub
            out_fp.parent.mkdir(parents=True, exist_ok=True)
            try:
                _link_or_copy_readonly_file(fp, out_fp)
                mounted.append(out_fp.relative_to(tgt_base).as_posix())
            except OSError:
                continue

    return mounted


def sync_approved_public_inputs(
    workspace_root: str,
    target_root: str | Path,
    explicit_rel_paths: list[str] | None = None,
    *,
    spec_revision: int = 0,
    question_id: str | None = None,
) -> list[str]:
    """按已批准的 `spec_revision` 与 `question_id` 装配公开材料（绝不将工作区未批准 `rulings/` 草稿或其他子题裁决混入目标目录）。"""
    tgt_base = Path(os.path.realpath(str(target_root)))
    if not tgt_base.is_dir():
        return []

    # 清理目标工作树旧挂载的 inputs/rulings，避免同工作树跨代残留未审批草稿或无关子题裁决
    dst_rulings = tgt_base / "inputs" / "rulings"
    if dst_rulings.exists():
        shutil.rmtree(dst_rulings, ignore_errors=True)

    mounted = sync_public_inputs_to_worktree(
        workspace_root,
        target_root,
        explicit_rel_paths,
        skip_live_rulings=True,
    )

    rev_num = max(0, int(spec_revision or 0))
    if rev_num <= 0:
        return mounted

    paths = resolve_storage_paths(workspace_root, create_dirs=False)
    rev_dir = paths["ruling_revisions_dir"] / f"v{rev_num}"
    if not rev_dir.is_dir():
        return mounted

    manifest_files: dict[str, Any] = {}
    manifest_fp = rev_dir / "_manifest.json"
    if manifest_fp.is_file():
        try:
            m_obj = json.loads(manifest_fp.read_text(encoding="utf-8"))
            if isinstance(m_obj, dict) and isinstance(m_obj.get("files"), dict):
                manifest_files = m_obj["files"]
        except Exception:
            manifest_files = {}

    q_filter = str(question_id or "").strip()
    for fp in sorted(rev_dir.rglob("*")):
        if not fp.is_file() or fp.name == "_manifest.json":
            continue
        rel_sub = fp.relative_to(rev_dir)
        rel_posix = rel_sub.as_posix()
        if q_filter and manifest_files:
            meta = manifest_files.get(rel_posix)
            if isinstance(meta, dict):
                aff = [str(x).strip() for x in (meta.get("affected_question_ids") or []) if str(x).strip()]
                if aff and "ALL" not in [x.upper() for x in aff] and q_filter not in aff:
                    continue
        out_fp = dst_rulings / rel_sub
        out_fp.parent.mkdir(parents=True, exist_ok=True)
        try:
            _link_or_copy_readonly_file(fp, out_fp)
            mounted.append(out_fp.relative_to(tgt_base).as_posix())
        except OSError:
            continue

    return mounted


def sync_public_instruments_and_skills_to_worktree(
    conn: sqlite3.Connection,
    workspace_root: str,
    target_root: str | Path,
) -> list[str]:
    """将已激活的公开 PROBE/ENV 仪器源码、SKILL_LEDGER 共享探针及全量活跃仪器说明书清单只读镜像至探索者 Worktree。

    严守安全边界：
    1. 绝不拷贝任何校准集（`calibration_suite_rel_path` / `_hidden_calibrations`）或 `VERDICT` 裁判内部隐藏真值；
    2. `PROBE` 与 `ENV` 仪器（以及 `SKILL_LEDGER.json` 登记的共享探针）同步至 `<worktree>/inputs/instruments/`
       与 `<worktree>/tools/shared_probes/`，使探索者在自身 Worktree 内即可用 `pwsh` / `import` 直接运行探针与模拟器；
    3. 生成 `<worktree>/inputs/instruments/INSTRUMENT_CATALOG.json`，清晰列出全部活跃仪器（含 `VERDICT`）的
       `instrument_id`、`version`、`artifact_schema` 与 `default_spec_json`（含 `interface_hint`）。
    """
    ws = Path(os.path.realpath(workspace_root or ""))
    tgt_base = Path(os.path.realpath(str(target_root)))
    if not tgt_base.is_dir():
        return []

    core_root = Path(__file__).resolve().parent.parent
    inst_out_dir = tgt_base / "inputs" / "instruments"
    skills_out_dir = inst_out_dir / "skills"
    # v0.4.3-alpha.7：同步前清理目标 inputs/instruments/ 中已下线的旧版仪器与 __pycache__，且不再向 tools/shared_probes/ 双份拷贝
    if inst_out_dir.exists():
        _force_remove_tree(inst_out_dir)
    synced: list[str] = []

    try:
        active_rows = conn.execute(
            """
            SELECT instrument_id, version, question_id, instrument_role, instrument_rel_path,
                   frozen_snapshot_path, artifact_schema, health_status, default_spec_json,
                   purpose_one_liner, usage_manual_md, updated_at
            FROM instruments
            WHERE is_active = 1
            ORDER BY question_id, instrument_id, version DESC
            """
        ).fetchall()
    except Exception:
        active_rows = []

    manuals_dir = inst_out_dir / "manuals"
    catalog_entries: list[dict[str, Any]] = []
    for r in active_rows:
        iid = str(r["instrument_id"])
        role_u = str(r["instrument_role"]).upper()
        rel_p = str(r["instrument_rel_path"] or "").strip()
        frozen_p = str(r["frozen_snapshot_path"] or "").strip() if "frozen_snapshot_path" in r.keys() else ""
        one_liner = str(r["purpose_one_liner"] or "").strip() if "purpose_one_liner" in r.keys() else ""
        manual_md = str(r["usage_manual_md"] or "").strip() if "usage_manual_md" in r.keys() else ""
        try:
            spec_obj = json.loads(r["default_spec_json"] or "{}")
            if not isinstance(spec_obj, dict):
                spec_obj = {}
        except Exception:
            spec_obj = {}

        local_mirror_rel: str | None = None
        manual_rel: str | None = None
        if manual_md:
            safe_manual_id = re.sub(r"[^a-zA-Z0-9_.-]+", "_", iid)
            manuals_dir.mkdir(parents=True, exist_ok=True)
            man_fp = manuals_dir / f"{safe_manual_id}.md"
            try:
                man_fp.write_text(manual_md, encoding="utf-8")
                manual_rel = man_fp.relative_to(tgt_base).as_posix()
                synced.append(manual_rel)
            except OSError:
                pass

        if role_u in ("PROBE", "ENV"):
            src_fp: Path | None = None
            if ws.is_dir() and rel_p:
                cand_ws = Path(os.path.realpath(ws / rel_p))
                if cand_ws.is_file() and "_hidden" not in cand_ws.as_posix().lower():
                    src_fp = cand_ws
            if src_fp is None and rel_p:
                cand_core = Path(os.path.realpath(core_root / rel_p))
                if cand_core.is_file() and "_hidden" not in cand_core.as_posix().lower():
                    src_fp = cand_core
            if src_fp is None and frozen_p:
                cand_frz = Path(frozen_p)
                if cand_frz.is_file():
                    src_fp = cand_frz

            if src_fp is not None and src_fp.is_file() and src_fp.suffix.lower() != ".pyc" and "__pycache__" not in src_fp.parts:
                safe_name = Path(rel_p).name if rel_p else f"{iid}.py"
                inst_out_dir.mkdir(parents=True, exist_ok=True)
                dst1 = inst_out_dir / safe_name
                try:
                    _link_or_copy_readonly_file(src_fp, dst1)
                    local_mirror_rel = dst1.relative_to(tgt_base).as_posix()
                    synced.append(local_mirror_rel)
                except OSError:
                    pass

        catalog_entries.append(
            {
                "instrument_id": iid,
                "version": int(r["version"]),
                "question_id": str(r["question_id"]),
                "instrument_role": role_u,
                "artifact_schema": str(r["artifact_schema"] or "python_run"),
                "health_status": str(r["health_status"] or "HEALTHY"),
                "purpose_one_liner": one_liner or str(spec_obj.get("interface_hint") or "")[:160],
                "interface_hint": str(spec_obj.get("interface_hint") or ""),
                "default_spec": spec_obj,
                "worktree_local_path": local_mirror_rel,
                "manual_local_path": manual_rel,
            }
        )

    # 同步 SKILL_LEDGER.json 中的共享探针
    try:
        paths = resolve_storage_paths(workspace_root, create_dirs=False)
        ledger_path = paths["skills_ledger_path"]
        if not ledger_path.is_file():
            ledger_path = core_root / "skills" / "SKILL_LEDGER.json"
        if ledger_path.is_file():
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
            skills_map = ledger.get("skills") if isinstance(ledger, dict) else {}
            if isinstance(skills_map, dict):
                for sid, sinfo in sorted(skills_map.items()):
                    if not isinstance(sinfo, dict):
                        continue
                    v_rel = str(sinfo.get("verified_artifact_rel_path") or "").strip()
                    if not v_rel:
                        continue
                    src_sk: Path | None = None
                    if ws.is_dir() and (ws / v_rel).is_file():
                        src_sk = ws / v_rel
                    elif (core_root / v_rel).is_file():
                        src_sk = core_root / v_rel
                    if src_sk is not None and src_sk.is_file() and src_sk.suffix.lower() != ".pyc" and "_hidden" not in src_sk.as_posix().lower():
                        skills_out_dir.mkdir(parents=True, exist_ok=True)
                        dst_sk = skills_out_dir / Path(v_rel).name
                        try:
                            _link_or_copy_readonly_file(src_sk, dst_sk)
                            synced.append(dst_sk.relative_to(tgt_base).as_posix())
                        except OSError:
                            pass
    except Exception:
        pass

    if catalog_entries:
        inst_out_dir.mkdir(parents=True, exist_ok=True)
        cat_fp = inst_out_dir / "INSTRUMENT_CATALOG.json"
        try:
            cat_fp.write_text(
                json.dumps(
                    {
                        "schema_version": "3.0.0",
                        "note": "活跃科研仪器与本地只读镜像清单：PROBE/ENV 已单一同步至 inputs/instruments/（共享技能在 inputs/instruments/skills/）可直接本地只读调用；正式 [Obs###] 凭证请调 run_isolated_eval(tier='official')。",
                        "instruments": catalog_entries,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            synced.append(cat_fp.relative_to(tgt_base).as_posix())
        except OSError:
            pass

    return synced


def sync_public_instruments_to_all_active_worktrees(
    conn: sqlite3.Connection,
    workspace_root: str,
) -> int:
    """当工造司注册/升版仪器或更新共享探针时，增量同步至所有当前活跃探索分支的 Worktree。"""
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT worktree_abs_path
            FROM lineage_nodes
            WHERE node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
            """
        ).fetchall()
    except Exception:
        return 0
    count = 0
    for r in rows:
        wt = str(r["worktree_abs_path"] or "").strip()
        if wt and Path(wt).is_dir():
            sync_public_instruments_and_skills_to_worktree(conn, workspace_root, wt)
            count += 1
    return count


def inspect_public_rulings_draft_status(conn: sqlite3.Connection, *, workspace_root: str) -> dict[str, Any]:
    """v0.3 纯只读检测工作区 `rulings/` 是否存在尚未经人类提案落签的磁盘草稿变更（彻底废除扫磁盘自动升版暗门！）。"""
    p0 = conn.execute(
        "SELECT latest_spec_revision, latest_ruling_summary_md, ruling_fingerprint_sha256 FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    if p0 is None:
        return {"draft_changed": False, "latest_spec_revision": 0, "latest_ruling_summary_md": "", "ruling_files": []}

    cur_rev = int(p0["latest_spec_revision"] or 0)
    cur_fp = str(p0["ruling_fingerprint_sha256"] or "")
    cur_summary = str(p0["latest_ruling_summary_md"] or "")

    ws = Path(os.path.realpath(workspace_root or ""))
    rulings_dir = ws / "rulings"
    files: list[Path] = []
    if rulings_dir.is_dir():
        files = sorted(
            (p for p in rulings_dir.rglob("*") if p.is_file() and not _is_forbidden_public_path(p.relative_to(rulings_dir).parts)),
            key=lambda p: p.relative_to(rulings_dir).as_posix(),
        )

    h = hashlib.sha256()
    for fp in files:
        rel = fp.relative_to(rulings_dir).as_posix()
        h.update(f"{rel}:{sha256_file(fp)}\n".encode("utf-8"))
    new_fp = h.hexdigest() if files else ""

    return {
        "draft_changed": bool(new_fp and new_fp != cur_fp),
        "latest_spec_revision": cur_rev,
        "latest_ruling_summary_md": cur_summary,
        "ruling_files": [fp.relative_to(rulings_dir).as_posix() for fp in files],
        "note": "v0.3 磁盘 rulings/ 变更仅作草稿只读提示，须由人类确认 AMEND_RULING_DRAFT 提案方可升版生效。",
    }


def sync_public_rulings(conn: sqlite3.Connection, *, workspace_root: str) -> dict[str, Any]:
    """向后兼容别名：严禁扫盘静默升版，仅返回只读草稿提示。"""
    st = inspect_public_rulings_draft_status(conn, workspace_root=workspace_root)
    return {
        "changed": False,
        "draft_changed": st["draft_changed"],
        "latest_spec_revision": st["latest_spec_revision"],
        "latest_ruling_summary_md": st["latest_ruling_summary_md"],
        "ruling_files": st["ruling_files"],
        "note": st["note"],
    }


def safe_resolve_in_worktree(worktree_abs_path: str, rel_path: str) -> Path:
    """规范化解析分支工作树内相对路径，杜绝 `..` 逃逸与空字节。"""
    raw = str(rel_path or "").strip()
    if not raw or "\x00" in raw or not str(worktree_abs_path or "").strip():
        raise FailClosedError(ERR_INVALID_INPUT, f"工作树路径或相对路径非法: {rel_path!r}")
    wt_root = Path(os.path.realpath(worktree_abs_path))
    target = Path(os.path.realpath(wt_root / raw))
    try:
        target.relative_to(wt_root)
    except ValueError as exc:
        raise FailClosedError(ERR_INVALID_INPUT, f"路径逃逸出节点 worktree 边界: {rel_path!r}") from exc
    return target


_SNAPSHOT_RUNS_TEXT_EXTS = frozenset({".json", ".csv", ".tsv", ".txt", ".md", ".log", ".yaml", ".yml"})
_SNAPSHOT_RUNS_MAX_FILE_BYTES = 1 * 1024 * 1024
_SNAPSHOT_RUNS_MAX_TOTAL_BYTES = 5 * 1024 * 1024


def _make_writable_and_retry(func: Any, path: str, _exc_info: Any) -> None:
    """Windows 下清理只读封印文件（如 papers/<slug>/PUBLISHED_AS_L3-*.json）时先解除只读位再重试。"""
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except OSError:
        pass


def _force_remove_tree(target_dir: Path) -> None:
    if not target_dir.exists():
        return
    shutil.rmtree(target_dir, onexc=_make_writable_and_retry)


def _safe_copy_file(src: str | Path, dst: str | Path) -> str:
    """安全覆盖复制文件：目标若为只读先解锁再写，并将快照副本置为可写避免下次覆盖触发 Errno 13。"""
    dst_p = Path(dst)
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    if dst_p.exists():
        try:
            os.chmod(dst_p, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
    out = shutil.copy2(src, dst_p)
    try:
        os.chmod(dst_p, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass
    return str(out)


_REPO_MAX_FILES = 128
_REPO_MAX_TOTAL_BYTES = 32 * 1024 * 1024
_REPO_MAX_SINGLE_DATA_BYTES = 2 * 1024 * 1024
_REPO_MAX_SINGLE_ANY_BYTES = 8 * 1024 * 1024
_REPO_OMITTABLE_DATA_EXTS = frozenset(
    {
        ".log",
        ".csv",
        ".tsv",
        ".json",
        ".jsonl",
        ".npy",
        ".npz",
        ".pkl",
        ".pickle",
        ".pt",
        ".pth",
        ".ckpt",
        ".bin",
        ".dat",
        ".h5",
        ".hdf5",
        ".parquet",
        ".arrow",
        ".feather",
        ".tar",
        ".gz",
        ".zip",
        ".zst",
        ".zstd",
    }
)
_REPO_ALWAYS_SKIP_DIRS = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        ".greatwall_donors",
        ".greatwall_library",
        ".greatwall_trace",
        ".greatwall_lineage",
    }
)


def copy_tree_clean(
    src_dir: str | Path,
    dst_dir: str | Path,
    *,
    readonly: bool = False,
    skip_names: frozenset[str] = frozenset(),
) -> int:
    """独立拷贝目录树（彻底废除硬链接，绝不在同卷下反向污染远端不可变原件或活工作树权限）。"""
    src = Path(os.path.realpath(str(src_dir)))
    dst = Path(dst_dir)
    if not src.is_dir():
        return 0
    default_skip = _REPO_ALWAYS_SKIP_DIRS | frozenset({"inputs"}) | skip_names
    dst.mkdir(parents=True, exist_ok=True)
    count = 0
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in default_skip]
        rel_root = Path(root).relative_to(src)
        out_root = dst / rel_root
        out_root.mkdir(parents=True, exist_ok=True)
        for fname in files:
            if fname.endswith(".pyc"):
                continue
            s_fp = Path(root) / fname
            d_fp = out_root / fname
            _safe_copy_file(s_fp, d_fp)
            if readonly:
                try:
                    os.chmod(d_fp, 0o444)
                except OSError:
                    pass
            count += 1
    return count


def list_snapshot_repo_files(snapshot_abs_path: str | Path, *, max_items: int = 48) -> list[str]:
    """列出节点不可变微仓库中真实入库的文件清单（排除合成 README.md 与省略说明，源码/论文优先于纯数据/日志排序）。"""
    snap = Path(os.path.realpath(str(snapshot_abs_path or "")))
    if not snap.is_dir():
        return []
    candidates: list[tuple[int, str]] = []
    for fp in snap.rglob("*"):
        if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix.lower() == ".pyc":
            continue
        rel = fp.relative_to(snap).as_posix()
        if rel in ("README.md", "OMITTED_LARGE_DATA.md"):
            continue
        is_data = 1 if fp.suffix.lower() in _REPO_OMITTABLE_DATA_EXTS else 0
        candidates.append((is_data, rel))
    candidates.sort(key=lambda item: (item[0], item[1]))
    return [rel for _, rel in candidates[:max_items]]


from .worktree_inventory import cleanup_worktree_post_seal, summarize_worktree_inventory  # noqa: F401, E402


def backup_retained_candidate_snapshot(
    *,
    workspace_root: str,
    branch_id: str,
    worktree_abs_path: str,
    candidate_rel_path: str | None = None,
    review_id: str | None = None,
    curated_packages: list[str] | None = None,
    submitted_paper_dirs: list[str] | None = None,
    repo_readme_md: str | None = None,
) -> str:
    """将伴随导师自主核定的资产铸造为不可变类 GitHub 节点微仓库快照。

    v0.4.3-alpha.3 第一性原理契约（The Bitter Lesson）：
    1. 彻底废除系统越俎代庖自动盲扫 tools/*.py 与人类先验 .gitignore 业务黑名单；
    2. 微仓库收录内容完全遵从：伴随显式选定的 curated_packages + 本次送审论文目录 submitted_paper_dirs + candidate_rel_path；
    3. 内核仅守两道纯物理底线：① 防 .. 越界与防重复打包官方 inputs/；② 物理防爆优雅省略（超 32MB / 128 文件时保留源码与文档，跳过超量纯数据/日志并自动生成 OMITTED_LARGE_DATA.md）；
    4. 自动落盘唯一完整 README.md。
    """
    paths = resolve_storage_paths(workspace_root)
    safe_branch = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(branch_id or "default").strip()) or "default"
    if review_id:
        safe_rev = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(review_id).strip())
        snap_dir = paths["snapshots_dir"] / safe_branch / "reviews" / safe_rev
    else:
        snap_dir = paths["snapshots_dir"] / safe_branch / "retained_candidate"
    if snap_dir.exists():
        _force_remove_tree(snap_dir)
    snap_dir.mkdir(parents=True, exist_ok=True)

    wt = Path(os.path.realpath(worktree_abs_path))
    omitted: list[tuple[str, int, str]] = []
    if wt.is_dir():
        explicit_rels: list[str] = []
        seen_req: set[str] = set()

        def _push_rel(raw_rel: str | None) -> None:
            clean = str(raw_rel or "").strip().replace("\\", "/").strip("/")
            if not clean or clean in seen_req:
                return
            parts = Path(clean).parts
            if ".." in parts or not parts:
                return
            # 物理安全底线：官方只读 inputs/ 与内部 .git/ 等系统目录严禁打入永久微仓库快照
            if parts[0].lower() == "inputs" or any(p in _REPO_ALWAYS_SKIP_DIRS for p in parts):
                return
            seen_req.add(clean)
            explicit_rels.append(clean)

        for pdir in submitted_paper_dirs or []:
            _push_rel(pdir)
        _push_rel(candidate_rel_path)
        for p_rel in curated_packages or []:
            _push_rel(p_rel)

        # 收集候选真实文件列表（源码/文档优先于纯数据/日志，确保防爆省略时永远保留核心代码与正文）
        collected: dict[str, Path] = {}
        for clean_rel in explicit_rels:
            try:
                src = safe_resolve_in_worktree(worktree_abs_path, clean_rel)
            except FailClosedError:
                continue
            if src.is_file():
                rel_posix = src.relative_to(wt).as_posix()
                if rel_posix.split("/", 1)[0].lower() != "inputs" and src.suffix.lower() != ".pyc":
                    collected[rel_posix] = src
            elif src.is_dir():
                for root, dirs, files in os.walk(src):
                    dirs[:] = [d for d in dirs if d not in _REPO_ALWAYS_SKIP_DIRS and d.lower() != "inputs"]
                    for fname in sorted(files):
                        if fname.endswith(".pyc"):
                            continue
                        fp = Path(root) / fname
                        rel_posix = fp.relative_to(wt).as_posix()
                        collected[rel_posix] = fp

        def _sort_priority(item: tuple[str, Path]) -> tuple[int, int, str]:
            rel_p, fp = item
            ext = fp.suffix.lower()
            is_data = 1 if ext in _REPO_OMITTABLE_DATA_EXTS else 0
            try:
                sz = fp.stat().st_size
            except OSError:
                sz = 0
            return (is_data, sz, rel_p)

        total_bytes = 0
        copied_count = 0
        for rel_posix, fp in sorted(collected.items(), key=_sort_priority):
            try:
                fsize = fp.stat().st_size
            except OSError:
                continue
            ext = fp.suffix.lower()
            is_omittable_data = ext in _REPO_OMITTABLE_DATA_EXTS
            if is_omittable_data and fsize > _REPO_MAX_SINGLE_DATA_BYTES:
                omitted.append((rel_posix, fsize, f"单个纯数据/日志文件超过 {_REPO_MAX_SINGLE_DATA_BYTES // (1024 * 1024)} MB 物理上限"))
                continue
            if fsize > _REPO_MAX_SINGLE_ANY_BYTES:
                omitted.append((rel_posix, fsize, f"单个文件超过 {_REPO_MAX_SINGLE_ANY_BYTES // (1024 * 1024)} MB 物理上限"))
                continue
            if copied_count >= _REPO_MAX_FILES:
                omitted.append((rel_posix, fsize, f"微仓库文件总数达到 {_REPO_MAX_FILES} 物理熔断上限"))
                continue
            if total_bytes + fsize > _REPO_MAX_TOTAL_BYTES:
                omitted.append((rel_posix, fsize, f"微仓库总大小达到 {_REPO_MAX_TOTAL_BYTES // (1024 * 1024)} MB 物理熔断上限"))
                continue
            _safe_copy_file(fp, snap_dir / Path(rel_posix))
            total_bytes += fsize
            copied_count += 1

    if omitted:
        om_lines = [
            "# OMITTED_LARGE_DATA.md（节点微仓库物理防爆省略说明）",
            "",
            "以下纯数据/日志或超量文件在节点微仓库 Push 封存时触发物理体量熔断被优雅省略（核心源码、论文与配置已完整保留）：",
            "",
        ]
        for rel_p, sz, reason in omitted[:120]:
            om_lines.append(f"- `{rel_p}` ({sz:,} B) — {reason}")
        if len(omitted) > 120:
            om_lines.append(f"- ... 其余 {len(omitted) - 120} 个超量文件一并省略")
        (snap_dir / "OMITTED_LARGE_DATA.md").write_text("\n".join(om_lines) + "\n", encoding="utf-8")

    if str(repo_readme_md or "").strip():
        readme_fp = snap_dir / "README.md"
        readme_fp.write_text(str(repo_readme_md).rstrip() + "\n", encoding="utf-8")

    return str(snap_dir)


def restore_retained_candidate_snapshot(snapshot_abs_path: str, worktree_abs_path: str) -> bool:
    """从物理快照还原分支工作区（用于 LEVEL_2 原地修补或回退健康祖先）。"""
    snap = Path(snapshot_abs_path)
    wt = Path(worktree_abs_path)
    if not snap.is_dir() or not wt.is_dir():
        return False
    for item in snap.rglob("*"):
        if item.is_file():
            rel = item.relative_to(snap)
            dst = wt / rel
            _safe_copy_file(item, dst)
    return True


def extract_sanitized_code_diff_md(
    *,
    worktree_abs_path: str,
    candidate_rel_path: str | None,
    previous_snapshot_abs_path: str | None = None,
) -> str:
    """跨父代目录级脱敏代码 Unified Diff（不依赖单文件 candidate_rel_path；优先结合本地轻 Git，.git 损坏无缝降级纯 Python difflib）。"""
    if not worktree_abs_path:
        return ""
    from .local_git_ops import build_directory_code_diff_md

    return build_directory_code_diff_md(
        worktree_abs_path,
        previous_snapshot_abs_path=previous_snapshot_abs_path,
        candidate_rel_path=candidate_rel_path,
    )


def scan_worktree_tools_manifest(worktree_abs_path: str) -> list[dict[str, Any]]:
    """自动扫描 `<worktree>/tools/*.py` 生成高信噪比可用模块清单 Push 给探索者。"""
    tools_dir = Path(worktree_abs_path) / "tools"
    if not tools_dir.is_dir():
        return []
    manifest: list[dict[str, Any]] = []
    for py_file in sorted(tools_dir.rglob("*.py")):
        if py_file.name.startswith("_") or "__pycache__" in py_file.parts:
            continue
        rel = py_file.relative_to(Path(worktree_abs_path)).as_posix()
        src = py_file.read_text(encoding="utf-8", errors="replace")
        mod_doc = ""
        exports: list[str] = []
        try:
            tree = ast.parse(src, filename=str(py_file))
            mod_doc = (ast.get_docstring(tree) or "").strip()
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                    fn_doc = (ast.get_docstring(node) or "").strip().splitlines()[0] if ast.get_docstring(node) else ""
                    args_sig = ", ".join(a.arg for a in node.args.args)
                    exports.append(f"{node.name}({args_sig})" + (f" — {fn_doc}" if fn_doc else ""))
        except SyntaxError:
            mod_doc = "（语法解析失败）"
        manifest.append(
            {
                "rel_path": rel,
                "docstring": mod_doc or "无 docstring（建议补充 What it does / Interface / What it does NOT do）",
                "exports": exports,
            }
        )
    return manifest

