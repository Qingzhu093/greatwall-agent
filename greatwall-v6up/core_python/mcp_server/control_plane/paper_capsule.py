"""控制面子域（v0.3.3）：不可变微型论文胶囊（L3 Mini-Paper Capsule）与纯 SQL 确定性子题状态盘。

核心规范（ARCH_PAPER_04 §3）：
1. 采集 `<worktree>/papers/<slug>/{paper.md(<=60k字/256KB), appendix/(<=2MB,32文件), supporting/(<=1MB文本,单图<=2MB,24文件)}`；
2. 拦截未改动已过审旧目录重投（核对 `PUBLISHED_AS_<L3-ID>.json` 的 `paper_md_sha256`）；
3. 过审入馆瞬间冻结至 `$PLUGIN_DATA/workspaces/<ws_hash>/library_capsules/<L3-ID>/` 并生成 `PEER_REVIEW.md` 与 `capsule_manifest.json`；
4. 支持按 `attachment_rel_path` 安全单读附件与 `mount_to_worktree=True` 只读挂载至 `.greatwall_library/<L3-ID>/`；
5. 提供纯 SQL 确定性子题状态盘（供 `get_living_survey` 与 `chief_read("question/<Q>/dashboard")` 共用）。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from ..db_schema import (
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_NOT_FOUND,
    FailClosedError,
    resolve_storage_paths,
    utc_now_iso,
)
from .subproblem_locks import get_subproblem_active_spec_revision
from .workspace_sync import safe_resolve_in_worktree

_SENSITIVE_ID_RE = re.compile(r"\b(?:branch|node|session|explorer|author)_[a-zA-Z0-9_-]+\b")
_PAPER_MD_MAX_CHARS = 60_000
_PAPER_MD_MAX_BYTES = 256 * 1024
_APPENDIX_MAX_FILE_BYTES = 256 * 1024
_APPENDIX_MAX_TOTAL_BYTES = 2 * 1024 * 1024
_APPENDIX_MAX_FILES = 32
_SUPPORTING_TEXT_EXTS = frozenset({".json", ".csv", ".tsv", ".txt", ".md", ".yaml", ".yml"})
_SUPPORTING_IMAGE_EXTS = frozenset({".png", ".svg"})
_SUPPORTING_MAX_TEXT_TOTAL = 1 * 1024 * 1024
_SUPPORTING_MAX_IMAGE_FILE = 2 * 1024 * 1024
_SUPPORTING_MAX_FILES = 24
_RAW_LOGS_MAX_TOTAL_BYTES = 4 * 1024 * 1024
_RAW_LOGS_MAX_FILES = 64
_CAPSULE_API_MAX_CHARS = 4000
_VERIFICATION_MAX_TOTAL_BYTES = 64 * 1024
_TEXT_SANITIZE_EXTS = frozenset({".md", ".txt", ".py", ".c", ".cpp", ".h", ".rs", ".jl", ".m", ".r", ".sh", ".ps1", ".json", ".csv", ".tsv", ".yaml", ".yml", ".lean", ".tex"})


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sanitize_text(text: str) -> str:
    return _SENSITIVE_ID_RE.sub("<REDACTED_ID>", str(text or ""))


def _chmod_readonly_tree(root: Path) -> None:
    if not root.exists():
        return
    for p in root.rglob("*"):
        if p.is_file():
            try:
                os.chmod(p, 0o444)
            except OSError:
                pass


def collect_paper_dir_submission(
    worktree_abs_path: str,
    paper_dir_rel: str,
) -> dict[str, Any]:
    """校验并采集 `<worktree>/papers/<slug>/` 微型论文包，同时拦截未改动过审旧目录重投。"""
    clean_rel = str(paper_dir_rel or "").strip().replace("\\", "/").strip("/")
    if not clean_rel:
        raise FailClosedError(ERR_INVALID_INPUT, "paper_dir 不可为空")
    pdir = safe_resolve_in_worktree(worktree_abs_path, clean_rel)
    if not pdir.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"工作树内论文目录 {clean_rel!r} 不存在")

    paper_fp = pdir / "paper.md"
    if not paper_fp.is_file():
        raise FailClosedError(ERR_INVALID_INPUT, f"论文目录 {clean_rel!r} 缺少必选正文文件 paper.md")

    raw_bytes = paper_fp.read_bytes()
    if len(raw_bytes) > _PAPER_MD_MAX_BYTES:
        raise FailClosedError(ERR_INVALID_INPUT, f"{clean_rel}/paper.md 体积超过 256 KB 上限（实际 {len(raw_bytes)} 字节）")
    paper_text = raw_bytes.decode("utf-8", errors="replace").strip()
    if len(paper_text) < 20:
        raise FailClosedError(ERR_INVALID_INPUT, f"{clean_rel}/paper.md 正文过短（至少 20 字）")
    if len(paper_text) > _PAPER_MD_MAX_CHARS:
        raise FailClosedError(ERR_INVALID_INPUT, f"{clean_rel}/paper.md 超过 {_PAPER_MD_MAX_CHARS} 字上限（实际 {len(paper_text)} 字）")

    paper_sha = _sha256_bytes(raw_bytes)
    # 拦截未改动已过审旧目录重复投稿
    for marker_fp in sorted(pdir.glob("PUBLISHED_AS_*.json")):
        try:
            mobj = json.loads(marker_fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        prev_sha = str(mobj.get("paper_md_sha256") or "")
        entry_id = str(mobj.get("entry_id") or marker_fp.stem.removeprefix("PUBLISHED_AS_"))
        if prev_sha and prev_sha == paper_sha:
            raise FailClosedError(
                ERR_CONFLICT,
                f"防重投拦截：目录 {clean_rel!r} 已录用为 {entry_id} 且 paper.md 未发生任何改动！如需发表新成果请新建 papers/<new_slug>/ 目录。",
            )

    capsule_api_md = ""
    api_fp = pdir / "CAPSULE_API.md"
    if api_fp.is_file():
        capsule_api_md = api_fp.read_bytes().decode("utf-8", errors="replace").strip()
        if len(capsule_api_md) > _CAPSULE_API_MAX_CHARS:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"{clean_rel}/CAPSULE_API.md 超过 {_CAPSULE_API_MAX_CHARS} 字上限（实际 {len(capsule_api_md)} 字）",
            )

    appendix_files: list[str] = []
    has_py_appendix = False
    app_dir = pdir / "appendix"
    if app_dir.is_dir():
        app_total = 0
        for fp in sorted(app_dir.rglob("*")):
            if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix.lower() == ".pyc":
                continue
            if fp.suffix.lower() == ".py":
                has_py_appendix = True
            sz = fp.stat().st_size
            if sz > _APPENDIX_MAX_FILE_BYTES:
                raise FailClosedError(ERR_INVALID_INPUT, f"appendix 附件 {fp.name} 超过 256 KB 上限")
            app_total += sz
            if app_total > _APPENDIX_MAX_TOTAL_BYTES:
                raise FailClosedError(ERR_INVALID_INPUT, "appendix/ 目录总计超过 2 MB 上限")
            appendix_files.append(fp.relative_to(pdir).as_posix())
            if len(appendix_files) > _APPENDIX_MAX_FILES:
                raise FailClosedError(ERR_INVALID_INPUT, f"appendix/ 文件数超过 {_APPENDIX_MAX_FILES} 个上限")

    supporting_files: list[str] = []
    raw_log_files: list[str] = []
    sup_dir = pdir / "supporting"
    if sup_dir.is_dir():
        sup_text_total = 0
        raw_logs_total = 0
        for fp in sorted(sup_dir.rglob("*")):
            if not fp.is_file():
                continue
            rel_to_sup = fp.relative_to(sup_dir)
            is_raw_log = len(rel_to_sup.parts) >= 2 and rel_to_sup.parts[0] == "raw_logs"
            ext = fp.suffix.lower()
            if ext not in _SUPPORTING_TEXT_EXTS and ext not in _SUPPORTING_IMAGE_EXTS and not (is_raw_log and ext == ".log"):
                continue
            sz = fp.stat().st_size
            if is_raw_log:
                raw_logs_total += sz
                if raw_logs_total > _RAW_LOGS_MAX_TOTAL_BYTES:
                    raise FailClosedError(ERR_INVALID_INPUT, "supporting/raw_logs/ 原始日志总计超过 4 MB 上限")
                raw_log_files.append(fp.relative_to(pdir).as_posix())
                if len(raw_log_files) > _RAW_LOGS_MAX_FILES:
                    raise FailClosedError(ERR_INVALID_INPUT, f"supporting/raw_logs/ 文件数超过 {_RAW_LOGS_MAX_FILES} 个上限")
                continue
            if ext in _SUPPORTING_IMAGE_EXTS:
                if sz > _SUPPORTING_MAX_IMAGE_FILE:
                    raise FailClosedError(ERR_INVALID_INPUT, f"supporting 图表 {fp.name} 超过 2 MB 上限")
            else:
                sup_text_total += sz
                if sup_text_total > _SUPPORTING_MAX_TEXT_TOTAL:
                    raise FailClosedError(ERR_INVALID_INPUT, "supporting/ 文本数据总计超过 1 MB 上限（大批量运行日志请放入 supporting/raw_logs/）")
            supporting_files.append(fp.relative_to(pdir).as_posix())
            if len(supporting_files) > _SUPPORTING_MAX_FILES:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"supporting/ 核心图表与数据文件数超过 {_SUPPORTING_MAX_FILES} 个上限（原始长日志请归入 supporting/raw_logs/）",
                )

    return {
        "manuscript_dir_rel_path": clean_rel,
        "paper_md": paper_text,
        "paper_md_sha256": paper_sha,
        "capsule_api_md": capsule_api_md,
        "has_py_appendix": has_py_appendix,
        "appendix_rel_paths": appendix_files,
        "supporting_rel_paths": [*supporting_files, *raw_log_files],
    }


def freeze_l3_paper_capsule(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    review_row: sqlite3.Row | dict[str, Any],
    entry_id: str,
    title: str,
    abstract_md: str,
    exact_verified_scope_md: str,
    body_proof_or_code_md: str,
    rigor_score: int | None = None,
    novelty_score: int | None = None,
    significance_score: int | None = None,
    overall_score: float | None = None,
    reviewer_comment_md: str = "",
    sandbox_dir: str | Path | None = None,
) -> tuple[str, dict[str, Any]]:
    """Stage 2 录用瞬间固化不可变 L3 微型论文胶囊至 `library_capsules/<L3-ID>/` 并生成全文件 SHA-256 清单。"""
    paths = resolve_storage_paths(workspace_root)
    capsule_dir = paths["library_capsules_dir"] / str(entry_id)
    if capsule_dir.exists():
        # 先恢复写权限以便幂等重建
        for p in capsule_dir.rglob("*"):
            try:
                os.chmod(p, 0o644 if p.is_file() else 0o755)
            except OSError:
                pass
        shutil.rmtree(capsule_dir, ignore_errors=True)
    capsule_dir.mkdir(parents=True, exist_ok=True)

    # 1. 写入脱敏 paper.md
    paper_body = _sanitize_text(body_proof_or_code_md or "")
    paper_header = (
        f"# {title}\n\n"
        f"- **Entry ID**: `{entry_id}`\n"
        f"- **Question**: `{review_row['question_id']}`\n"
        f"- **Exact Verified Scope**: {exact_verified_scope_md or '（见正文）'}\n\n"
        f"## Abstract\n\n{_sanitize_text(abstract_md)}\n\n"
        f"## Body / Proof / Method\n\n{paper_body}\n"
    )
    (capsule_dir / "paper.md").write_text(paper_header, encoding="utf-8")

    # 2. 从审稿快照拷贝脱敏 appendix/ 与 supporting/
    snap_path_str = str(review_row["artifact_snapshot_abs_path"] or "").strip() if "artifact_snapshot_abs_path" in review_row.keys() else ""
    paper_dir_rel = str(review_row["manuscript_dir_rel_path"] or "").strip() if "manuscript_dir_rel_path" in review_row.keys() else ""
    snap_root = Path(snap_path_str) if (snap_path_str and Path(snap_path_str).is_dir()) else None

    def _copy_sanitized_sub(src_sub: Path, dst_sub: Path, *, max_bytes: int, max_files: int) -> None:
        if not src_sub.is_dir():
            return
        total = 0
        count = 0
        for fp in sorted(src_sub.rglob("*")):
            if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix.lower() == ".pyc":
                continue
            if fp.name.startswith("PUBLISHED_AS_"):
                continue
            sz = fp.stat().st_size
            if count >= max_files or total + sz > max_bytes:
                break
            rel = fp.relative_to(src_sub)
            out_fp = dst_sub / rel
            out_fp.parent.mkdir(parents=True, exist_ok=True)
            if fp.suffix.lower() in _TEXT_SANITIZE_EXTS:
                txt = _sanitize_text(fp.read_text(encoding="utf-8", errors="replace"))
                out_fp.write_text(txt, encoding="utf-8")
            else:
                shutil.copy2(fp, out_fp)
            total += sz
            count += 1

    if snap_root is not None:
        pdir_in_snap = (snap_root / paper_dir_rel) if paper_dir_rel else None
        if pdir_in_snap is not None and pdir_in_snap.is_dir():
            api_in_snap = pdir_in_snap / "CAPSULE_API.md"
            if api_in_snap.is_file():
                api_txt = _sanitize_text(api_in_snap.read_text(encoding="utf-8", errors="replace"))[:_CAPSULE_API_MAX_CHARS]
                (capsule_dir / "CAPSULE_API.md").write_text(api_txt, encoding="utf-8")
            _copy_sanitized_sub(pdir_in_snap / "appendix", capsule_dir / "appendix", max_bytes=_APPENDIX_MAX_TOTAL_BYTES, max_files=_APPENDIX_MAX_FILES)
            _copy_sanitized_sub(
                pdir_in_snap / "supporting",
                capsule_dir / "supporting",
                max_bytes=_SUPPORTING_MAX_TEXT_TOTAL + _RAW_LOGS_MAX_TOTAL_BYTES + _SUPPORTING_MAX_IMAGE_FILE * 2,
                max_files=_SUPPORTING_MAX_FILES + _RAW_LOGS_MAX_FILES,
            )
        else:
            # 兜底收集旧式投稿的入口脚本与 tools/、runs/
            _copy_sanitized_sub(snap_root / "tools", capsule_dir / "appendix" / "tools", max_bytes=_APPENDIX_MAX_TOTAL_BYTES, max_files=_APPENDIX_MAX_FILES)
            art_rel = str(review_row["artifact_rel_path"] or "").strip() if "artifact_rel_path" in review_row.keys() else ""
            if art_rel and (snap_root / art_rel).is_file():
                dst_art = capsule_dir / "appendix" / Path(art_rel).name
                dst_art.parent.mkdir(parents=True, exist_ok=True)
                raw = (snap_root / art_rel).read_text(encoding="utf-8", errors="replace")
                dst_art.write_text(_sanitize_text(raw), encoding="utf-8")
            _copy_sanitized_sub(snap_root / "runs", capsule_dir / "supporting" / "runs", max_bytes=_SUPPORTING_MAX_TEXT_TOTAL, max_files=_SUPPORTING_MAX_FILES)

    # 3. 收集盲审官在 reviewer_scratch/ 留存的独立复验脚本（可选 <=64 KB）
    sb_root = Path(str(sandbox_dir)) if sandbox_dir else (paths["blind_sandboxes_dir"] / f"blind_sandbox_{review_row['review_id']}")
    scratch_dir = sb_root / "reviewer_scratch"
    if scratch_dir.is_dir():
        _copy_sanitized_sub(scratch_dir, capsule_dir / "verification", max_bytes=_VERIFICATION_MAX_TOTAL_BYTES, max_files=16)

    # 4. 生成公开审稿附页 PEER_REVIEW.md
    stage1_ledger = []
    try:
        stage1_ledger = json.loads(review_row["stage1_ledger_json"] or "[]")
    except Exception:
        stage1_ledger = []
    ledger_lines = []
    for idx, it in enumerate(stage1_ledger, 1):
        if isinstance(it, dict):
            ledger_lines.append(
                f"{idx}. [{'VERIFIED' if it.get('is_verified') else 'UNVERIFIED'}] {it.get('claim', '')}\n"
                f"   - Evidence: {it.get('evidence_location_and_quote', '')}\n"
                f"   - Check: {it.get('sandbox_check_cmd_or_note', '') or 'N/A'}"
            )
    peer_review_md = (
        f"# Peer Review Report — {entry_id}\n\n"
        f"- **Review ID**: `{review_row['review_id']}`\n"
        f"- **Scores**: Rigor={rigor_score}, Novelty={novelty_score}, Significance={significance_score}, Overall={overall_score}\n"
        f"- **Verified At**: `{utc_now_iso()}`\n\n"
        f"## Reviewer Comment\n\n{_sanitize_text(reviewer_comment_md or '（无额外附页评语）')}\n\n"
        f"## Stage 1 Blind Evidence Ledger\n\n" + ("\n".join(ledger_lines) if ledger_lines else "（无条目）") + "\n"
    )
    (capsule_dir / "PEER_REVIEW.md").write_text(peer_review_md, encoding="utf-8")

    # 5. 生成全文件 SHA-256 清单 capsule_manifest.json
    files_manifest: list[dict[str, Any]] = []
    for fp in sorted(capsule_dir.rglob("*")):
        if not fp.is_file() or fp.name == "capsule_manifest.json":
            continue
        rel = fp.relative_to(capsule_dir).as_posix()
        data = fp.read_bytes()
        files_manifest.append(
            {
                "rel_path": rel,
                "size_bytes": len(data),
                "sha256": _sha256_bytes(data),
            }
        )
    manifest_obj = {
        "schema_version": "0.3.3",
        "entry_id": str(entry_id),
        "review_id": str(review_row["review_id"]),
        "question_id": str(review_row["question_id"]),
        "frozen_at": utc_now_iso(),
        "file_count": len(files_manifest),
        "files": files_manifest,
    }
    (capsule_dir / "capsule_manifest.json").write_text(
        json.dumps(manifest_obj, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    _chmod_readonly_tree(capsule_dir)
    return str(capsule_dir), manifest_obj


def read_capsule_attachment(capsule_dir_abs_path: str, attachment_rel_path: str, *, max_bytes: int = 128 * 1024) -> dict[str, Any]:
    """安全按相对路径单读不可变论文胶囊内的附件文本（禁逃逸）。"""
    cdir = Path(os.path.realpath(str(capsule_dir_abs_path or "")))
    if not cdir.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, "该条目未关联不可变论文胶囊目录")
    rel = str(attachment_rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not rel or "\x00" in rel:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 attachment_rel_path={attachment_rel_path!r}")
    target = Path(os.path.realpath(cdir / rel))
    try:
        target.relative_to(cdir)
    except ValueError as exc:
        raise FailClosedError(ERR_INVALID_INPUT, f"附件路径逃逸胶囊边界: {attachment_rel_path!r}") from exc
    if not target.is_file():
        raise FailClosedError(ERR_NOT_FOUND, f"胶囊中不存在附件 {rel!r}")
    raw = target.read_bytes()
    truncated = len(raw) > max_bytes
    text = raw[:max_bytes].decode("utf-8", errors="replace")
    return {
        "attachment_rel_path": rel,
        "size_bytes": len(raw),
        "truncated": truncated,
        "content": text,
    }


def mount_capsule_to_worktree(capsule_dir_abs_path: str, worktree_abs_path: str, entry_id: str) -> dict[str, Any]:
    """将不可变 L3 胶囊只读挂载至 `<worktree>/.greatwall_library/<entry_id>/` 供探索者本地直接复用。"""
    cdir = Path(os.path.realpath(str(capsule_dir_abs_path or "")))
    wt = Path(os.path.realpath(str(worktree_abs_path or "")))
    if not cdir.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"条目 {entry_id!r} 尚未固化物理胶囊目录，无法挂载")
    if not wt.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"目标工作树目录不存在: {worktree_abs_path!r}")

    dst = wt / ".greatwall_library" / str(entry_id)
    if dst.exists():
        for p in dst.rglob("*"):
            try:
                os.chmod(p, 0o644 if p.is_file() else 0o755)
            except OSError:
                pass
        shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(cdir, dst)
    _chmod_readonly_tree(dst)
    rel_files = sorted(p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file())
    return {
        "entry_id": str(entry_id),
        "mounted_rel_dir": f".greatwall_library/{entry_id}",
        "file_count": len(rel_files),
        "files": rel_files,
    }


def build_deterministic_subproblem_dashboard(
    conn: sqlite3.Connection,
    question_id: str,
    *,
    allowed_l3_family_ids: set[str] | None = None,
    limit: int = 12,
) -> dict[str, Any]:
    """v0.3.4 纯 SQL 确定性子题全局状态盘（L0 严控 <= 4KB：仅展活跃 CORE L3 摘要与仪器一句话用途）。"""
    qid = str(question_id or "").strip()
    eff_limit = max(1, min(20, int(limit or 12)))
    p0 = conn.execute(
        "SELECT goal_and_completion_md, delivery_spec_md, latest_ruling_summary_md FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    sub = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
    active_rev = get_subproblem_active_spec_revision(conn, qid)

    instruments = [
        {
            "instrument_id": str(r["instrument_id"]),
            "version": int(r["version"]),
            "instrument_role": str(r["instrument_role"]),
            "artifact_schema": str(r["artifact_schema"] or "python_run"),
            "health_status": str(r["health_status"] or "HEALTHY"),
            "purpose_one_liner": str(r["purpose_one_liner"] or "")[:140],
            "manual_entry_id": f"INST:{r['instrument_id']}",
        }
        for r in conn.execute(
            """
            SELECT instrument_id, version, instrument_role, artifact_schema, health_status, purpose_one_liner
            FROM instruments
            WHERE is_active = 1 AND (question_id = ? OR question_id = 'ALL')
            ORDER BY instrument_id, version DESC
            """,
            (qid,),
        ).fetchall()
    ]

    l3_rows = conn.execute(
        """
        SELECT entry_id, l3_entry_kind, goal_coverage, publish_tier, entry_tier,
               parent_entry_id, superseded_by_entry_id, verified_spec_revision,
               author_family_id, title, abstract_md,
               capsule_dir_abs_path, capsule_api_md, rigor_score, novelty_score, significance_score, overall_score, created_at
        FROM internal_research_ledger
        WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
        ORDER BY
            COALESCE(significance_score, 5) DESC,
            COALESCE(overall_score, 5.0) DESC,
            created_at DESC
        """,
        (qid,),
    ).fetchall()

    core_l3: list[dict[str, Any]] = []
    marginal_count = 0
    superseded_count = 0
    for r in l3_rows:
        if allowed_l3_family_ids is not None and str(r["author_family_id"] or "") not in allowed_l3_family_ids:
            continue
        etier = str(r["entry_tier"] or "CORE").upper()
        if etier == "SUPERSEDED" or str(r["superseded_by_entry_id"] or "").strip():
            superseded_count += 1
            continue
        if etier == "ADDENDUM" or str(r["publish_tier"] or "") == "MARGINAL_NOTE":
            marginal_count += 1
            continue
        if len(core_l3) >= eff_limit:
            continue
        core_l3.append(
            {
                "entry_id": str(r["entry_id"]),
                "l3_entry_kind": r["l3_entry_kind"],
                "goal_coverage": r["goal_coverage"],
                "entry_tier": "CORE",
                "verified_spec_revision": int(r["verified_spec_revision"] or 0),
                "author_family_id": r["author_family_id"],
                "title": str(r["title"])[:100],
                "abstract_preview": str(r["abstract_md"] or "")[:140],
                "has_capsule": bool(str(r["capsule_dir_abs_path"] or "").strip()),
                "has_capsule_api": bool(str(r["capsule_api_md"] or "").strip()),
                "overall_score": r["overall_score"],
            }
        )

    avoidance_radar = [
        {
            "entry_id": str(r["entry_id"]),
            "radar_kind": str(r["radar_kind"]),
            "title": str(r["title"])[:90],
            "scope_preview": str(r["scope_md"] or "")[:120],
        }
        for r in conn.execute(
            """
            SELECT entry_id, radar_kind, title, scope_md
            FROM v_library_avoidance_radar
            WHERE question_id = ?
            ORDER BY created_at DESC LIMIT 8
            """,
            (qid,),
        ).fetchall()
    ]

    open_gaps = [
        {
            "gap_id": str(r["gap_id"]),
            "blocked_family_id": r["blocked_family_id"],
            "formal_statement_md": str(r["formal_statement_md"] or "")[:160],
        }
        for r in conn.execute(
            """
            SELECT gap_id, blocked_family_id, formal_statement_md
            FROM open_lemma_gaps
            WHERE question_id = ? AND status = 'OPEN' AND gap_tier = 'LOAD_BEARING'
            ORDER BY created_at ASC LIMIT 8
            """,
            (qid,),
        ).fetchall()
    ]

    latest_comm = conn.execute(
        """
        SELECT conference_id, wave_no, communique_public_md, minutes_md, completed_at
        FROM wave_conferences
        WHERE question_id = ? AND status = 'COMPLETED'
        ORDER BY wave_no DESC LIMIT 1
        """,
        (qid,),
    ).fetchone()

    return {
        "deterministic": True,
        "question_id": qid,
        "active_spec_revision": active_rev,
        "dispatch_state": str(sub["dispatch_state"]) if sub else "DISPATCHING",
        "baseline_entry_id": sub["baseline_entry_id"] if sub else None,
        "solved_entry_id": sub["solved_entry_id"] if sub else None,
        "parse0_goal_summary_md": str(p0["goal_and_completion_md"] or "")[:500] if p0 else "",
        "latest_ruling_summary_md": str(p0["latest_ruling_summary_md"] or "")[:400] if p0 else "",
        "active_instruments": instruments,
        "core_l3_catalog": core_l3,
        "marginal_notes_folded_count": marginal_count,
        "superseded_folded_count": superseded_count,
        "avoidance_radar": avoidance_radar,
        "open_lemma_gaps": open_gaps,
        "latest_wave_communique": (
            {
                "conference_id": str(latest_comm["conference_id"]),
                "wave_no": int(latest_comm["wave_no"]),
                "communique_public_md": str(latest_comm["communique_public_md"] or latest_comm["minutes_md"] or "")[:500],
                "completed_at": latest_comm["completed_at"],
            }
            if latest_comm
            else None
        ),
    }
