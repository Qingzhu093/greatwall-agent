"""GreatWall v0.3.4 工造司判别器直测引擎（零伪探索节点污染谱系树）。

当研讨会签发 `DISCRIMINATOR` 工单并点名 `target_node_ids` 时，
工造司锻造完判别探针并在 `resolve_works_ticket` 传入 `instrument_id` 后，
直接定位各目标节点已存的冻结代码快照（最新有效观测 `frozen_code_snapshot_path` 或节点 `retained_snapshot_abs_path`），
在受控 `isolated_runner` 容器中执行客观对比评测，并将对比报告持久化到 `discriminator_eval_report_json`。
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from ..evaluators.isolated_runner import run_isolated_instrument
from .db_schema import ERR_INVALID_INPUT, ERR_NOT_FOUND, FailClosedError, resolve_storage_paths
from .mcp_core_helpers import core_python_root, utc_now_iso


def resolve_ws_or_core_file(workspace_root: str, rel_path: str) -> Path:
    ws = Path(os.path.realpath(workspace_root))
    c1 = Path(os.path.realpath(ws / rel_path))
    if c1.is_file():
        return c1
    c2 = Path(os.path.realpath(core_python_root() / rel_path))
    if c2.is_file():
        return c2
    raise FailClosedError(ERR_NOT_FOUND, f"找不到相对路径文件 {rel_path!r}（已检查工作区与 core_python）")


def freeze_instrument_snapshot(
    workspace_root: str,
    instrument_id: str,
    version: int,
    inst_abs: Path,
    inst_sha: str,
) -> str:
    """将已通过校准的仪器源码按版本冻结归档至不可变快照目录，防止同路径连续升版串版本。"""
    import re
    import shutil

    paths = resolve_storage_paths(workspace_root)
    safe_id = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(instrument_id))
    dst = paths["instrument_snapshots_dir"] / f"{safe_id}_v{int(version)}_{inst_sha[:10]}{inst_abs.suffix or '.py'}"
    shutil.copy2(inst_abs, dst)
    return str(dst)


def norm_rel_path(workspace_root: str, abs_path: Path, raw_rel: str) -> str:
    ws = Path(os.path.realpath(workspace_root))
    try:
        return abs_path.relative_to(ws).as_posix()
    except ValueError:
        try:
            return abs_path.relative_to(core_python_root()).as_posix()
        except ValueError:
            return str(raw_rel).replace("\\", "/")


def normalize_and_validate_manual(
    *,
    instrument_id: str,
    instrument_role: str,
    artifact_schema: str,
    default_spec: dict[str, Any] | None,
    purpose_one_liner: str,
    usage_manual_md: str,
    enforce_strict: bool,
    fallback_one_liner: str = "",
    fallback_manual: str = "",
) -> tuple[str, str]:
    """统一校验或兼容回填仪器 L0 一句话用途与 L2 结构化《仪器使用手册》。"""
    p_clean = str(purpose_one_liner or "").strip()
    m_clean = str(usage_manual_md or "").strip()
    if enforce_strict:
        if len(p_clean) < 5:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"注册仪器 {instrument_id!r} 必须提供 >=5 字的 purpose_one_liner（一句话用途摘要），缺手册拒绝入库！",
            )
        if m_clean.startswith("$(") or "$(Get-Content" in m_clean or "cat " == m_clean[:4]:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"仪器 {instrument_id!r} 的 usage_manual_md 检测到未展开的 Shell 命令字面量 ({m_clean[:60]!r})，请直接传入真实 Markdown 正文内容！",
            )
        if len(m_clean) < 20:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"仪器 {instrument_id!r} 必须同步交付结构化 usage_manual_md《仪器使用手册》（>=20 字，含接口契约、最小样例与 tracks 字段说明），缺手册拒绝入库！",
            )
        return p_clean[:240], m_clean[:8000]

    hint = str((default_spec or {}).get("interface_hint") or "").strip()
    eff_p = p_clean or fallback_one_liner or hint[:160] or f"{instrument_role} 仪器 ({artifact_schema})"
    eff_m = (
        m_clean
        or fallback_manual
        or f"# {instrument_id} ({instrument_role})\n\n- **协议类型**: `{artifact_schema}`\n- **接口提示**: {hint or '参见 default_spec 与校准集'}\n"
    )
    return eff_p[:240], eff_m[:8000]


def _locate_node_frozen_candidate(
    conn: sqlite3.Connection,
    node_id: str,
    *,
    artifact_schema: str = "python_run",
) -> tuple[Path | None, Path | None, str]:
    """定位指定节点可复跑的冻结候选入口文件与工作树根目录（兼容 python_run 与 json/raw_file 数据产物）。"""
    schema_l = str(artifact_schema or "python_run").strip().lower()
    wants_raw = schema_l in ("raw_file", "raw_artifact", "json", "text", "markdown", "lean", "lean4", "counterexample_json")
    obs_row = conn.execute(
        """
        SELECT frozen_code_snapshot_path
        FROM observations
        WHERE node_id = ? AND obs_status IN ('VALID_PASS', 'MEASURED_REJECTION', 'VALID_UNDECIDED')
        ORDER BY created_at DESC LIMIT 1
        """,
        (node_id,),
    ).fetchone()
    if obs_row is not None:
        snap_str = str(obs_row["frozen_code_snapshot_path"] or "").strip()
        if snap_str:
            snap_dir = Path(snap_str)
            if snap_dir.is_dir():
                if wants_raw:
                    raw_files = sorted(
                        p for p in snap_dir.iterdir()
                        if p.is_file() and p.suffix.lower() in (".json", ".txt", ".md", ".lean")
                    )
                    if raw_files:
                        return raw_files[0], snap_dir, f"obs_snapshot:{snap_dir.name}/{raw_files[0].name}"
                py_files = sorted(p for p in snap_dir.iterdir() if p.is_file() and p.suffix.lower() == ".py")
                if py_files:
                    return py_files[0], snap_dir, f"obs_snapshot:{snap_dir.name}/{py_files[0].name}"

    nrow = conn.execute(
        "SELECT retained_snapshot_abs_path, worktree_abs_path, candidate_rel_path FROM lineage_nodes WHERE node_id = ?",
        (node_id,),
    ).fetchone()
    if nrow is None:
        return None, None, "node_not_found"

    cand_rel = str(nrow["candidate_rel_path"] or "").strip().replace("\\", "/")
    for base_raw, label in (
        (str(nrow["retained_snapshot_abs_path"] or "").strip(), "retained_snapshot"),
        (str(nrow["worktree_abs_path"] or "").strip(), "worktree"),
    ):
        if not base_raw:
            continue
        base_dir = Path(base_raw)
        if not base_dir.is_dir():
            continue
        if cand_rel:
            cand_fp = base_dir / cand_rel
            if cand_fp.is_file():
                return cand_fp, base_dir, f"{label}:{cand_rel}"
        if wants_raw:
            for sub in ("artifacts", ""):
                search_d = (base_dir / sub) if sub else base_dir
                if search_d.is_dir():
                    jfiles = sorted(
                        p for p in search_d.iterdir()
                        if p.is_file() and p.suffix.lower() == ".json"
                    )
                    if jfiles:
                        rel_j = jfiles[0].relative_to(base_dir).as_posix()
                        return jfiles[0], base_dir, f"{label}:{rel_j}"
        for fallback_name in ("solution.py", "candidate.py", "solver.py", "main.py"):
            cand_fp = base_dir / fallback_name
            if cand_fp.is_file():
                return cand_fp, base_dir, f"{label}:{fallback_name}"
        top_py = sorted(p for p in base_dir.iterdir() if p.is_file() and p.suffix.lower() == ".py")
        if top_py:
            return top_py[0], base_dir, f"{label}:{top_py[0].name}"
        src_dir = base_dir / "src"
        if src_dir.is_dir():
            src_py = sorted(
                p for p in src_dir.iterdir()
                if p.is_file() and p.suffix.lower() == ".py" and not p.name.startswith("test_")
            )
            if src_py:
                return src_py[0], base_dir, f"{label}:src/{src_py[0].name}"

    return None, None, "no_candidate_artifact_found"


def run_discriminator_on_frozen_nodes(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    instrument_id: str,
    target_node_ids: list[str],
    cancel_event: Any = None,
) -> dict[str, Any]:
    """对目标节点列表使用指定活跃仪器运行隔离对比评测（零新增谱系节点、零写污染观测表）。"""
    inst_row = conn.execute(
        "SELECT * FROM instruments WHERE instrument_id = ? AND is_active = 1 ORDER BY version DESC LIMIT 1",
        (instrument_id,),
    ).fetchone()
    if inst_row is None:
        return {
            "executed": False,
            "instrument_id": instrument_id,
            "reason": f"活跃仪器 {instrument_id!r} 未找到",
            "results": [],
        }

    frozen_inst = str(inst_row["frozen_snapshot_path"] or "").strip()
    inst_path: Path | None = Path(frozen_inst) if (frozen_inst and Path(frozen_inst).is_file()) else None
    if inst_path is None:
        rel_p = str(inst_row["instrument_rel_path"] or "").strip()
        ws = Path(os.path.realpath(workspace_root or ""))
        if ws.is_dir() and rel_p and (ws / rel_p).is_file():
            inst_path = ws / rel_p
        elif rel_p and (core_python_root() / rel_p).is_file():
            inst_path = core_python_root() / rel_p

    if inst_path is None or not inst_path.is_file():
        return {
            "executed": False,
            "instrument_id": instrument_id,
            "reason": "仪器可执行文件缺失",
            "results": [],
        }

    try:
        spec = json.loads(inst_row["default_spec_json"] or "{}")
        if not isinstance(spec, dict):
            spec = {}
    except Exception:
        spec = {}

    results: list[dict[str, Any]] = []
    inst_schema = str(inst_row["artifact_schema"] or "python_run")
    for nid in list(dict.fromkeys(str(x).strip() for x in target_node_ids if str(x).strip()))[:8]:
        cand_fp, wt_root, source_hint = _locate_node_frozen_candidate(conn, nid, artifact_schema=inst_schema)
        nrow = conn.execute("SELECT family_id, branch_id FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
        fam_id = str(nrow["family_id"] or "") if nrow else ""
        if cand_fp is None or wt_root is None:
            results.append(
                {
                    "node_id": nid,
                    "family_id": fam_id,
                    "status": "SKIPPED",
                    "verdict": None,
                    "tracks": {},
                    "source": source_hint,
                    "details": f"未找到可评测候选快照 ({source_hint})",
                }
            )
            continue

        eval_res = run_isolated_instrument(
            instrument_path=inst_path,
            instrument_role=str(inst_row["instrument_role"]),
            artifact_path=cand_fp,
            spec=spec,
            tier="probe" if str(inst_row["instrument_role"]).upper() == "PROBE" else "official",
            artifact_schema=str(inst_row["artifact_schema"] or "python_run"),
            worktree_root=str(wt_root),
            cancel_event=cancel_event,
        )
        results.append(
            {
                "node_id": nid,
                "family_id": fam_id,
                "source": source_hint,
                "status": str(eval_res.get("status") or ""),
                "verdict": eval_res.get("verdict"),
                "tracks": eval_res.get("tracks") or {},
                "details": str(eval_res.get("details") or "")[:400],
            }
        )

    return {
        "executed": True,
        "instrument_id": instrument_id,
        "instrument_version": int(inst_row["version"]),
        "evaluated_at": utc_now_iso(),
        "results": results,
    }
