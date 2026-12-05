"""控制面子域（v0.4.3-alpha.3）：统一极简空白工作台装配与退修纯叶子原稿还原。"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import stat
from pathlib import Path

from .subproblem_locks import get_subproblem_active_spec_revision
from .workspace_sync import (
    copy_tree_clean,
    sync_approved_public_inputs,
    sync_public_instruments_and_skills_to_worktree,
)

_SKIP_MOUNT_NAMES = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        "inputs",
        ".greatwall_donors",
        ".greatwall_library",
    }
)


def _set_tree_readonly(root: Path) -> None:
    if not root.exists():
        return
    for p in root.rglob("*"):
        try:
            if p.is_file():
                os.chmod(p, 0o444)
        except OSError:
            pass


def _copy_dir_clean(src: Path, dst: Path, *, skip_names: frozenset[str] = frozenset()) -> None:
    if not src.is_dir():
        return
    merged_skip = _SKIP_MOUNT_NAMES | skip_names
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name in merged_skip:
            continue
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(
                item,
                target,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"),
                dirs_exist_ok=True,
            )
        elif item.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            try:
                os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass


def write_published_markers_to_worktree(
    conn: sqlite3.Connection,
    family_id: str,
    worktree_path: Path,
) -> list[str]:
    """为本树历史上已录用 L3 的 `papers/<slug>/` 写入只读标记 `PUBLISHED_AS_<L3-ID>.json`，拦截未改动重投。"""
    if not family_id or not worktree_path.is_dir():
        return []
    rows = conn.execute(
        """
        SELECT l.entry_id, l.verified_review_id, r.manuscript_dir_rel_path, r.manuscript_title
        FROM internal_research_ledger l
        JOIN review_queue r ON r.review_id = l.verified_review_id
        WHERE l.ledger_type = 'L3_VERIFIED'
          AND l.is_active = 1
          AND l.author_family_id = ?
          AND COALESCE(r.manuscript_dir_rel_path, '') != ''
        """,
        (family_id,),
    ).fetchall()
    written: list[str] = []
    for r in rows:
        rel_dir = str(r["manuscript_dir_rel_path"] or "").strip().strip("/").replace("\\", "/")
        if not rel_dir:
            continue
        target_dir = worktree_path / rel_dir
        if not target_dir.is_dir():
            continue
        paper_fp = target_dir / "paper.md"
        paper_sha = hashlib.sha256(paper_fp.read_bytes()).hexdigest() if paper_fp.is_file() else ""
        marker_name = f"PUBLISHED_AS_{r['entry_id']}.json"
        marker_fp = target_dir / marker_name
        try:
            if marker_fp.exists():
                os.chmod(marker_fp, 0o644)
            marker_fp.write_text(
                json.dumps(
                    {
                        "entry_id": str(r["entry_id"]),
                        "review_id": str(r["verified_review_id"] or ""),
                        "title": str(r["manuscript_title"] or ""),
                        "manuscript_dir_rel_path": rel_dir,
                        "paper_md_sha256": paper_sha,
                        "note": "该论文目录已通过盲审录用为 L3；严禁未实质修改即重复投稿，发表新成果请新建 papers/<new_slug>/。",
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            os.chmod(marker_fp, 0o444)
            written.append(f"{rel_dir}/{marker_name}")
        except OSError:
            continue
    return written


def _prepare_revision_task_bundle(
    conn: sqlite3.Connection,
    *,
    target_review_id: str,
    wt_dir: Path,
    anchor_node: sqlite3.Row | None = None,
) -> None:
    """`REVISE_MANUSCRIPT` 专属装配：首次退修恢复母稿快照；中断接盘续修优先继承前任杂务已改一半的代码与正文，并生成 `REVISION_TASK.md`。"""
    rrow = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (target_review_id,)).fetchone()
    if rrow is None:
        return

    # 暗雷 1 修复：若为中断接盘续修（anchor_node 不是原始母稿源节点），严禁用旧母稿快照覆写前任杂务已修改的工作树！
    is_resuming_interrupted = (
        anchor_node is not None and str(anchor_node["node_id"] or "") != str(rrow["source_node_id"] or "")
    )
    copied_source = False
    if is_resuming_interrupted and anchor_node is not None:
        anc_snap = str(anchor_node["retained_snapshot_abs_path"] or "").strip()
        anc_wt = str(anchor_node["worktree_abs_path"] or "").strip()
        src_cand = Path(anc_snap) if (anc_snap and Path(anc_snap).is_dir()) else (Path(anc_wt) if (anc_wt and Path(anc_wt).is_dir()) else None)
        if src_cand is not None:
            copy_tree_clean(src_cand, wt_dir, readonly=False, skip_names=_SKIP_MOUNT_NAMES)
            copied_source = True
    if not copied_source:
        snap_p = str(rrow["artifact_snapshot_abs_path"] or "").strip()
        if snap_p and Path(snap_p).is_dir():
            copy_tree_clean(Path(snap_p), wt_dir, readonly=False, skip_names=_SKIP_MOUNT_NAMES)

    rev_reqs = []
    try:
        rev_reqs = json.loads(rrow["revision_requests_json"] or "[]")
    except Exception:
        rev_reqs = []

    # 暗雷 2 修复：新架构中红队验真账本位于 stage2_ledger_json（兼容旧库回退 stage1_ledger_json），并同步附上 Stage 1 锁定的 claims_to_verify
    claims_md = ""
    try:
        s1_obj = json.loads(rrow["stage1_ledger_json"] or "{}")
        if isinstance(s1_obj, dict) and isinstance(s1_obj.get("claims_to_verify"), list):
            c_lines = []
            for idx, c in enumerate(s1_obj["claims_to_verify"], 1):
                if isinstance(c, dict) and str(c.get("statement_md") or "").strip():
                    c_lines.append(f"- **{c.get('claim_id') or f'C{idx}'}**: {c['statement_md']}")
            claims_md = "\n".join(c_lines)
    except Exception:
        claims_md = ""

    ledger_md = ""
    reviewer_comment_md = ""
    try:
        raw_s2 = (rrow["stage2_ledger_json"] if "stage2_ledger_json" in rrow.keys() else None) or rrow["stage1_ledger_json"] or "{}"
        l_obj = json.loads(raw_s2)
        if isinstance(l_obj, dict):
            reviewer_comment_md = str(l_obj.get("reviewer_comment_md") or "").strip()
            items = l_obj.get("ledger_items") or []
            lines = []
            for it in items[:10]:
                if isinstance(it, dict):
                    mark = "✅" if it.get("is_verified") else "❌"
                    lines.append(f"  - {mark} {it.get('claim', '')}: {it.get('sandbox_check_cmd_or_note') or it.get('evidence_location_and_quote') or ''}")
            ledger_md = "\n".join(lines)
    except Exception:
        ledger_md = ""
    if not reviewer_comment_md and "delivery_notes_md" in rrow.keys():
        reviewer_comment_md = str(rrow["delivery_notes_md"] or "").strip()

    req_bullets = "\n".join(f"{i}. {req}" for i, req in enumerate(rev_reqs, 1)) or "（请对照下方红队验真账本消除核心硬伤）"
    dir_hint = str(rrow["manuscript_dir_rel_path"] or "").strip() or "papers/<slug>"
    resume_note = (
        f"- **续修接盘提示**：本工作树已继承前任中断杂务节点 `{anchor_node['node_id']}` 的在研代码与正文修改，请先核查现有进度再补齐剩余硬伤。\n"
        if is_resuming_interrupted and anchor_node is not None
        else ""
    )
    task_md = (
        f"# 异步盲审退修任务单 (`{target_review_id}`)\n\n"
        f"- **原稿标题**：{rrow['manuscript_title']}\n"
        f"- **原稿目录**：`{dir_hint}`\n"
        f"{resume_note}"
        f"- **重投契约**：请严格围绕原锁定待验主张补齐下方 1–3 条核心硬伤（严禁偷换为无关新命题），自测通过后直接总结修改清单并结束回合，由伴随通过 `manuscript_submissions` 传入 `revises_review_id='{target_review_id}'` 直通 Stage 2 重投。\n\n"
        + (f"## 原锁定核心待验主张 (claims_to_verify)\n{claims_md}\n\n" if claims_md else "")
        + f"## 红队硬伤修改要求 (1–3 条)\n{req_bullets}\n\n"
        + (f"## Stage 2 审稿人总评与详细批注\n{reviewer_comment_md}\n\n" if reviewer_comment_md else "")
        + f"## Stage 2 红队验真账本摘要\n{ledger_md or '（无附加账本明细）'}\n"
    )
    (wt_dir / "REVISION_TASK.md").write_text(task_md, encoding="utf-8")


def prepare_node_worktree(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    node_id: str,
    question_id: str,
    family_row: sqlite3.Row,
    anchor_node: sqlite3.Row | None,
    secondary_intra_ids: list[str],
    cross_donor_ids: list[str],
    blueprint_md: str = "",
    lead_kind: str = "EXTEND",
    clean_slate: bool = False,
    target_review_id: str | None = None,
) -> Path:
    """v0.4.3-alpha.3 极简工作树装配：
    1. 常规 5 类探索节点（初代 / 顺延 / 回溯 / 同树交融 / 跨树合体）一律从干净空白工作台起步（仅同步只读 inputs/ 与仪器手册），
       由新一代全新伴随在 0% PRE_SPAWN 按需自主 pull_lineage(checkout) 预备桌面，探索者随后完全自由读写；
    2. 唯一例外为盲审退修纯叶子（REVISE_MANUSCRIPT，跳过 PRE_SPAWN），由内核直接完整恢复原送审冻结快照并写入 REVISION_TASK.md。
    """
    _ = (secondary_intra_ids, cross_donor_ids, clean_slate)
    ws = Path(os.path.realpath(workspace_root or os.getcwd()))
    wt_dir = ws / "worktrees" / node_id
    wt_dir.mkdir(parents=True, exist_ok=True)

    kind_u = str(lead_kind or "EXTEND").strip().upper()
    if kind_u == "REVISE_MANUSCRIPT" and target_review_id:
        _prepare_revision_task_bundle(conn, target_review_id=str(target_review_id), wt_dir=wt_dir, anchor_node=anchor_node)
        write_published_markers_to_worktree(conn, str(family_row["family_id"]), wt_dir)

    p0 = conn.execute("SELECT shared_inputs_json FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    shared_rels = json.loads(p0["shared_inputs_json"] or "[]") if p0 else []
    q_rev = get_subproblem_active_spec_revision(conn, question_id)
    sync_approved_public_inputs(str(ws), wt_dir, shared_rels, spec_revision=q_rev, question_id=question_id)
    sync_public_instruments_and_skills_to_worktree(conn, str(ws), wt_dir)

    if blueprint_md.strip():
        inputs_dir = wt_dir / "inputs"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        (inputs_dir / "human_seed_blueprint.md").write_text(blueprint_md.strip(), encoding="utf-8")

    return wt_dir
