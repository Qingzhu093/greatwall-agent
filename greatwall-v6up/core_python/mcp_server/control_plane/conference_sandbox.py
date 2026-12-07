"""研讨会主席专属只读工作区装配与完整演化树文件投影（从 lineage_repo_view.py 拆出以严守 900 行架构红线）。"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Callable

from ..db_schema import ERR_INVALID_INPUT, ERR_NOT_FOUND, FailClosedError, resolve_storage_paths
from .subproblem_locks import get_subproblem_active_spec_revision
from .workspace_sync import _force_remove_tree, sync_approved_public_inputs


def _loads_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _chmod_tree_readonly(root: Path) -> None:
    """将研讨会只读工作区检出副本或 inputs 设为只读权限，物理防止误写。"""
    for fp in root.rglob("*"):
        if fp.is_file():
            try:
                os.chmod(fp, 0o444)
            except OSError:
                pass


def project_family_tree_to_workspace(
    conn: sqlite3.Connection,
    *,
    target_root: Path,
    family_id: str,
    focus_node_id: str = "",
    readonly: bool = False,
    render_fn: Callable[..., dict[str, Any]],
) -> str | None:
    """将指定学派完整无损演化树落盘至 `<target_root>/.greatwall_lineage/<family_id>_tree.md`，返回相对路径。"""
    try:
        lin_dir = target_root / ".greatwall_lineage"
        for d in (target_root, lin_dir):
            if d.exists():
                try:
                    os.chmod(d, 0o755)
                except OSError:
                    pass
        lin_dir.mkdir(parents=True, exist_ok=True)
        safe_fid = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(family_id or "")) or "family"
        tfp = lin_dir / f"{safe_fid}_tree.md"
        if tfp.exists():
            try:
                os.chmod(tfp, 0o666)
            except OSError:
                pass
        full_tree = render_fn(conn, family_id=family_id, focus_node_id=focus_node_id, max_bytes=None)
        tfp.write_text(str(full_tree["tree_markdown"] or "") + "\n", encoding="utf-8")
        if readonly:
            try:
                os.chmod(tfp, 0o444)
            except OSError:
                pass
        return tfp.relative_to(target_root).as_posix()
    except Exception:
        return None


def stage_conference_sandbox(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    conference_id: str,
    refresh_inputs: bool = False,
) -> dict[str, Any]:
    """为研讨会主席幂等装配专属只读工作区 `$PLUGIN_DATA/workspaces/<ws_hash>/conference_sandboxes/<conf_id>/`（含只读公开 inputs/ 与全量无损 .greatwall_lineage/）。"""
    from .lineage_repo_view import render_family_tree_markdown

    cid = str(conference_id or "").strip()
    if not cid:
        raise FailClosedError(ERR_INVALID_INPUT, "conference_id 不能为空")
    conf = conn.execute(
        "SELECT conference_id, question_id FROM wave_conferences WHERE conference_id = ?",
        (cid,),
    ).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"研讨会 {cid!r} 不存在")
    qid = str(conf["question_id"] or "").strip()
    safe_cid = re.sub(r"[^a-zA-Z0-9_.-]+", "_", cid) or "conf"
    paths = resolve_storage_paths(workspace_root, create_dirs=True)
    sb_dir = paths["conference_sandboxes_dir"] / safe_cid
    sb_dir.mkdir(parents=True, exist_ok=True)

    p0_row = conn.execute("SELECT shared_inputs_json FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    shared_rels = _loads_list(p0_row["shared_inputs_json"]) if p0_row else []
    q_rev = get_subproblem_active_spec_revision(conn, qid) if qid else 0
    mounted_inputs: list[str] = []
    if workspace_root and Path(workspace_root).is_dir():
        inputs_dir = sb_dir / "inputs"
        if refresh_inputs or not inputs_dir.is_dir():
            if inputs_dir.exists():
                _force_remove_tree(inputs_dir)
            mounted_inputs = sync_approved_public_inputs(
                workspace_root,
                sb_dir,
                [str(x) for x in shared_rels if str(x).strip()],
                spec_revision=q_rev,
                question_id=qid or None,
            )
            if inputs_dir.is_dir():
                _chmod_tree_readonly(inputs_dir)
        else:
            mounted_inputs = sorted(
                fp.relative_to(sb_dir).as_posix()
                for fp in inputs_dir.rglob("*")
                if fp.is_file()
            )

    lineage_dir = sb_dir / ".greatwall_lineage"
    staged_tree_files: list[str] = []
    if qid:
        if lineage_dir.exists():
            _force_remove_tree(lineage_dir)
        lineage_dir.mkdir(parents=True, exist_ok=True)
        fam_rows = conn.execute(
            "SELECT family_id FROM method_families WHERE question_id = ? ORDER BY family_status ASC, created_at ASC",
            (qid,),
        ).fetchall()
        for fr in fam_rows:
            fid_i = str(fr["family_id"] or "").strip()
            if not fid_i:
                continue
            rel_t = project_family_tree_to_workspace(
                conn,
                target_root=sb_dir,
                family_id=fid_i,
                readonly=False,
                render_fn=render_family_tree_markdown,
            )
            if rel_t:
                staged_tree_files.append(rel_t)
        if lineage_dir.is_dir():
            _chmod_tree_readonly(lineage_dir)

    return {
        "conference_id": cid,
        "question_id": qid,
        "sandbox_abs_path": str(Path(os.path.realpath(str(sb_dir)))),
        "mounted_inputs_count": len(mounted_inputs),
        "staged_tree_files": staged_tree_files,
    }
