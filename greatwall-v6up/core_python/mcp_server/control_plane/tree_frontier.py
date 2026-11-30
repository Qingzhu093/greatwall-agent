"""控制面子域（v0.3.3）：多游标学派谱系树、前沿池原子预认领、五级查馆隔离与祖先证伪实时预警。

核心职责：
1. Parse 0 `seed_families_json` 幂等建树与首把铲子拉起（零依赖已退役的 logistics_coordinator）；
2. 单写者事务内原子预认领 `tree_frontier_leads` 最高优 `OPEN` 前沿 -> `CLAIMED` -> 创建独占 `worktrees/<node_id>/`；
3. 按节点创建独立工作树，挂载祖先快照、`PUBLISHED_AS_<L3-ID>.json` 防重投标记、`.greatwall_intra_donors/`（0% 树内融合）与 `.greatwall_donors/`（跨树合体）；
4. 五级查馆隔离权限统一判定 `_resolve_library_access_tier`（TIER_0 / TIER_1 / TIER_2_SYN / TIER_2 / TIER_CONF / TIER_VERIFIER_STAGE2）；
5. 祖先证伪实时预警传播（向同树所有在途后代铲子注入高优提醒）。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from ..db_schema import (
    ALLOWED_LEAD_KINDS,
    ALLOWED_LEAD_SOURCES,
    ERR_AUTH,
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    resolve_storage_paths,
    rw_immediate_tx,
    utc_now_iso,
)
from ..mcp_core_helpers import record_fact_edge
from .effects_outbox import enqueue_runtime_effect
from .subproblem_locks import get_subproblem_active_spec_revision
from .workspace_sync import (
    sync_approved_public_inputs,
    sync_public_instruments_and_skills_to_worktree,
)


def _slugify_id(raw: str, prefix: str = "fam") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(raw or "").strip()).strip("_")
    if not cleaned:
        return f"{prefix}_{uuid.uuid4().hex[:8]}"
    return cleaned[:48]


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
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name in skip_names or item.name in (".git", "__pycache__", ".venv", "venv", "node_modules"):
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
        paper_sha = ""
        if paper_fp.is_file():
            paper_sha = hashlib.sha256(paper_fp.read_bytes()).hexdigest()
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
                        "note": "该论文目录已通过盲审录用为 L3；严禁未实质修改即重复投稿，如需撰写新成果请新建 papers/<new_slug>/ 目录。",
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


def add_frontier_lead(
    conn: sqlite3.Connection,
    *,
    question_id: str,
    family_id: str,
    goal_md: str,
    lead_kind: str = "EXTEND",
    created_by_source: str = "companion",
    source_node_id: str | None = None,
    anchor_node_id: str | None = None,
    secondary_node_ids: list[str] | None = None,
    target_review_id: str | None = None,
    priority: int = 100,
) -> dict[str, Any]:
    """向学派树 `tree_frontier_leads` 写入一条标准化待挖前沿（要求调用方已在事务中或自行包装事务）。"""
    kind_u = str(lead_kind or "EXTEND").strip().upper()
    if kind_u not in ALLOWED_LEAD_KINDS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 lead_kind={lead_kind!r}，允许值: {sorted(ALLOWED_LEAD_KINDS)}")
    src_l = str(created_by_source or "companion").strip().lower()
    if src_l not in ALLOWED_LEAD_SOURCES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 created_by_source={created_by_source!r}")
    clean_goal = str(goal_md or "").strip()
    if not clean_goal:
        raise FailClosedError(ERR_INVALID_INPUT, "前沿目标 goal_md 不能为空")

    sec_ids = [str(x).strip() for x in (secondary_node_ids or []) if str(x).strip()]
    if kind_u == "INTRA_MERGE":
        if not anchor_node_id or not sec_ids:
            raise FailClosedError(ERR_INVALID_INPUT, "INTRA_MERGE 必须同时指定 anchor_node_id 与非空 secondary_node_ids")
        # 校验所有融合节点确属同一棵学派树（0% 树内融合严禁跨树偷渡）
        for nid in [anchor_node_id, *sec_ids]:
            nrow = conn.execute("SELECT family_id FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
            if nrow is None or str(nrow["family_id"] or "") != str(family_id):
                raise FailClosedError(ERR_AUTH, f"树内融合拦截：节点 {nid!r} 不属于本学派树 {family_id!r}")

    lead_id = f"lead_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO tree_frontier_leads(
            lead_id, question_id, family_id, source_node_id, created_by_source,
            lead_kind, anchor_node_id, secondary_node_ids_json, target_review_id,
            goal_md, priority, status, claimed_by_node_id, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', NULL, ?, ?)
        """,
        (
            lead_id,
            str(question_id),
            str(family_id),
            source_node_id,
            src_l,
            kind_u,
            anchor_node_id,
            json.dumps(sec_ids, ensure_ascii=False),
            target_review_id,
            clean_goal[:4000],
            int(priority),
            now,
            now,
        ),
    )
    return {
        "lead_id": lead_id,
        "question_id": str(question_id),
        "family_id": str(family_id),
        "lead_kind": kind_u,
        "anchor_node_id": anchor_node_id,
        "secondary_node_ids": sec_ids,
        "target_review_id": target_review_id,
        "priority": int(priority),
        "status": "OPEN",
    }


def _prepare_node_worktree(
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
) -> Path:
    """为单个活跃节点创建物理独占工作树 `worktrees/<node_id>/` 并同步只读材料与供体。"""
    ws = Path(os.path.realpath(workspace_root or os.getcwd()))
    wt_dir = ws / "worktrees" / node_id
    wt_dir.mkdir(parents=True, exist_ok=True)
    (wt_dir / "tools").mkdir(parents=True, exist_ok=True)
    (wt_dir / "papers").mkdir(parents=True, exist_ok=True)
    (wt_dir / "runs").mkdir(parents=True, exist_ok=True)

    # 1. 继承锚点父节点的代码底座（优先 retained_snapshot_abs_path，其次父工作树）
    if anchor_node is not None:
        snap_p = str(anchor_node["retained_snapshot_abs_path"] or "").strip()
        parent_wt = str(anchor_node["worktree_abs_path"] or "").strip()
        src_base = Path(snap_p) if (snap_p and Path(snap_p).is_dir()) else (Path(parent_wt) if (parent_wt and Path(parent_wt).is_dir()) else None)
        if src_base is not None:
            _copy_dir_clean(
                src_base,
                wt_dir,
                skip_names=frozenset({"inputs", ".greatwall_donors", ".greatwall_intra_donors", ".greatwall_library"}),
            )

    # 2. 为本树已过审 L3 的旧论文目录写只读防重投标记
    write_published_markers_to_worktree(conn, str(family_row["family_id"]), wt_dir)

    # 3. 0% 树内融合：只读挂载同树兄弟节点快照至 .greatwall_intra_donors/<sibling_node_id>/
    if secondary_intra_ids:
        intra_root = wt_dir / ".greatwall_intra_donors"
        intra_root.mkdir(parents=True, exist_ok=True)
        for sid in secondary_intra_ids:
            srow = conn.execute(
                "SELECT node_id, retained_snapshot_abs_path, worktree_abs_path, mechanism_summary, column_a_facts_md FROM lineage_nodes WHERE node_id = ?",
                (sid,),
            ).fetchone()
            if srow is None:
                continue
            src_s = str(srow["retained_snapshot_abs_path"] or "").strip()
            if not src_s or not Path(src_s).is_dir():
                src_s = str(srow["worktree_abs_path"] or "").strip()
            dst_s = intra_root / sid
            dst_s.mkdir(parents=True, exist_ok=True)
            if src_s and Path(src_s).is_dir():
                _copy_dir_clean(
                    Path(src_s),
                    dst_s,
                    skip_names=frozenset({"inputs", ".greatwall_donors", ".greatwall_intra_donors", ".greatwall_library"}),
                )
            (dst_s / "SIBLING_SUMMARY.md").write_text(
                f"# 同树兄弟供体 {sid}\n\n## 核心机制\n{srow['mechanism_summary'] or ''}\n\n## A栏事实\n{srow['column_a_facts_md'] or ''}\n",
                encoding="utf-8",
            )
            _set_tree_readonly(dst_s)

    # 4. 跨树合体（SYNTHESIS gen==1）：挂载双亲供体源码至 .greatwall_donors/
    if cross_donor_ids:
        donors_root = wt_dir / ".greatwall_donors"
        donors_root.mkdir(parents=True, exist_ok=True)
        manifest_lines = ["# Cross-Tree Synthesis Donor Manifest\n"]
        for did in cross_donor_ids:
            drow = conn.execute(
                "SELECT node_id, family_id, retained_snapshot_abs_path, worktree_abs_path, mechanism_summary, column_a_facts_md FROM lineage_nodes WHERE node_id = ?",
                (did,),
            ).fetchone()
            if drow is None:
                continue
            src_d = str(drow["retained_snapshot_abs_path"] or "").strip()
            if not src_d or not Path(src_d).is_dir():
                src_d = str(drow["worktree_abs_path"] or "").strip()
            dst_d = donors_root / did
            dst_d.mkdir(parents=True, exist_ok=True)
            if src_d and Path(src_d).is_dir():
                _copy_dir_clean(
                    Path(src_d),
                    dst_d,
                    skip_names=frozenset({"inputs", ".greatwall_donors", ".greatwall_intra_donors", ".greatwall_library"}),
                )
            manifest_lines.append(
                f"## Donor `{did}` (family `{drow['family_id']}`)\n- Mechanism: {drow['mechanism_summary'] or ''}\n"
            )
            _set_tree_readonly(dst_d)
        (donors_root / "DONOR_MANIFEST.md").write_text("\n".join(manifest_lines), encoding="utf-8")

    # 5. 同步公开题面/生效裁决与活跃科研仪器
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


def spawn_node_for_frontier_lead(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    lead_id: str,
    branch_kind: str | None = None,
    operator_named: bool = False,
    blueprint_md: str = "",
) -> dict[str, Any]:
    """单写者事务内原子预认领指定 `OPEN` 前沿点 -> `CLAIMED`，创建独占节点工作树并入队 `SPAWN_PAIR`。"""
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        lead = conn.execute(
            "SELECT * FROM tree_frontier_leads WHERE lead_id = ? AND status = 'OPEN'",
            (lead_id,),
        ).fetchone()
        if lead is None:
            raise FailClosedError(ERR_CONFLICT, f"前沿任务 {lead_id!r} 不存在或已被其他铲子认领")

        qid = str(lead["question_id"])
        fid = str(lead["family_id"])
        fam = conn.execute("SELECT * FROM method_families WHERE family_id = ?", (fid,)).fetchone()
        if fam is None:
            raise FailClosedError(ERR_NOT_FOUND, f"学派树 {fid!r} 不存在")
        if str(fam["family_status"]) != "ACTIVE":
            raise FailClosedError(ERR_LOCKED, f"学派树 {fid!r} 状态为 {fam['family_status']}，不可认领新铲子")

        anchor_id = str(lead["anchor_node_id"] or "").strip() or None
        anchor_row = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (anchor_id,)).fetchone() if anchor_id else None
        secondary_intra = json.loads(lead["secondary_node_ids_json"] or "[]")
        cross_donors = json.loads(fam["donor_node_ids_json"] or "[]") if "donor_node_ids_json" in fam.keys() else []

        next_gen = (int(anchor_row["generation"]) + 1) if anchor_row is not None else 1
        eff_kind = branch_kind
        if not eff_kind:
            if str(lead["created_by_source"]) == "chief_human" and next_gen == 1:
                eff_kind = "HUMAN_SEEDED"
            elif cross_donors and next_gen == 1:
                eff_kind = "SYNTHESIS"
            elif anchor_row is not None and str(anchor_row["branch_kind"] or "") == "SYNTHESIS":
                eff_kind = "SYNTHESIS"
            else:
                eff_kind = "PURE"

        node_id = f"node_{qid.lower()}_{uuid.uuid4().hex[:8]}"
        # 展示用谱系标签：顺延沿用父 branch_id，分叉/初代生新路径标签
        if anchor_row is not None and str(lead["lead_kind"]) == "EXTEND":
            branch_id = str(anchor_row["branch_id"])
        else:
            branch_id = f"{fid}:{node_id[-6:]}"

        q_rev = get_subproblem_active_spec_revision(conn, qid)
        comp_sid = f"gw-comp-{node_id}"
        sec_donor_col = cross_donors[1] if len(cross_donors) > 1 else (cross_donors[0] if cross_donors else None)

        # 读取退修单的修改意见（若 lead_kind == REVISE_MANUSCRIPT）
        rev_reqs_json = "[]"
        target_rev_id = str(lead["target_review_id"] or "").strip()
        if target_rev_id:
            rrow = conn.execute("SELECT revision_requests_json FROM review_queue WHERE review_id = ?", (target_rev_id,)).fetchone()
            if rrow and rrow["revision_requests_json"]:
                rev_reqs_json = str(rrow["revision_requests_json"])

        wt_dir = _prepare_node_worktree(
            conn,
            workspace_root=workspace_root,
            node_id=node_id,
            question_id=qid,
            family_row=fam,
            anchor_node=anchor_row,
            secondary_intra_ids=secondary_intra,
            cross_donor_ids=cross_donors if next_gen == 1 else [],
            blueprint_md=blueprint_md,
        )

        # 原子将 lead 置为 CLAIMED 并创建 lineage_nodes
        conn.execute(
            """
            INSERT INTO lineage_nodes(
                node_id, question_id, branch_id, family_id, parent_node_id, generation,
                branch_kind, protection_generations_left, companion_session_id,
                secondary_donor_node_id, node_status, control_state, control_generation,
                worktree_abs_path, mechanism_summary, evidence_grade,
                active_claim_md, intra_merge_node_ids_json, is_pruned,
                spec_revision, last_revision_requests_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'EXPLORING', 'AUTO_RUNNING', 1, ?, ?, 'NONE', ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                node_id,
                qid,
                branch_id,
                fid,
                anchor_id,
                next_gen,
                eff_kind,
                int(fam["protection_waves_left"] or 1) if "protection_waves_left" in fam.keys() else 1,
                comp_sid,
                sec_donor_col,
                str(wt_dir),
                str(fam["mechanism_signature"] or "")[:200],
                str(lead["goal_md"] or "")[:2000],
                json.dumps(secondary_intra, ensure_ascii=False),
                q_rev,
                rev_reqs_json,
                now,
                now,
            ),
        )
        conn.execute(
            """
            UPDATE tree_frontier_leads
            SET status = 'CLAIMED', claimed_by_node_id = ?, updated_at = ?
            WHERE lead_id = ?
            """,
            (node_id, now, lead_id),
        )
        for sid in secondary_intra:
            record_fact_edge(
                conn,
                source_id=node_id,
                target_id=sid,
                edge_type="INTRA_TREE_MERGE",
                edge_track="CLAIM_DECLARED",
                metadata={"family_id": fid, "lead_id": lead_id},
            )
        enqueue_runtime_effect(
            conn,
            effect_key=f"spawn:{node_id}",
            kind="SPAWN_PAIR",
            target_type="NODE",
            target_id=node_id,
            target_generation=1,
            payload={
                "node_id": node_id,
                "question_id": qid,
                "family_id": fid,
                "branch_id": branch_id,
                "lead_id": lead_id,
                "operator_named": bool(operator_named),
            },
        )

    return {
        "node_id": node_id,
        "question_id": qid,
        "family_id": fid,
        "branch_id": branch_id,
        "generation": next_gen,
        "branch_kind": eff_kind,
        "lead_id": lead_id,
        "worktree_abs_path": str(wt_dir),
        "active_claim_md": str(lead["goal_md"] or ""),
    }


def has_active_wave_conference(conn: sqlite3.Connection, question_id: str) -> bool:
    """检查指定子题是否存在活跃脉冲研讨会（开会期暂停该子题新 SPAWN_PAIR 保槽位账本稳定）。"""
    row = conn.execute(
        """
        SELECT 1 FROM wave_conferences
        WHERE question_id = ?
          AND status NOT IN ('COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED')
        LIMIT 1
        """,
        (str(question_id),),
    ).fetchone()
    return row is not None


_CHORE_LEAD_KINDS = ("REVISE_MANUSCRIPT",)


def count_active_chore_shovels_in_family(conn: sqlite3.Connection, family_id: str) -> int:
    """统计指定学派树当前正在运行的按需退修/杂务临时铲数（每树最多 1 席，无单休眠）。"""
    row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM lineage_nodes n
        WHERE n.family_id = ?
          AND n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED')
          AND COALESCE(n.is_pruned, 0) = 0
          AND EXISTS (
              SELECT 1 FROM tree_frontier_leads l
              WHERE l.claimed_by_node_id = n.node_id AND l.lead_kind = 'REVISE_MANUSCRIPT'
          )
        """,
        (str(family_id),),
    ).fetchone()
    return int(row["cnt"] or 0) if row else 0


def count_active_shovels_in_family(conn: sqlite3.Connection, family_id: str) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM lineage_nodes n
        WHERE n.family_id = ?
          AND n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED')
          AND COALESCE(n.is_pruned, 0) = 0
          AND NOT EXISTS (
              SELECT 1 FROM tree_frontier_leads l
              WHERE l.claimed_by_node_id = n.node_id AND l.lead_kind = 'REVISE_MANUSCRIPT'
          )
        """,
        (str(family_id),),
    ).fetchone()
    return int(row["cnt"] or 0) if row else 0


def count_active_shovels_in_question(conn: sqlite3.Connection, question_id: str) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM lineage_nodes n
        WHERE n.question_id = ?
          AND n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED')
          AND COALESCE(n.is_pruned, 0) = 0
          AND NOT EXISTS (
              SELECT 1 FROM tree_frontier_leads l
              WHERE l.claimed_by_node_id = n.node_id AND l.lead_kind = 'REVISE_MANUSCRIPT'
          )
        """,
        (str(question_id),),
    ).fetchone()
    return int(row["cnt"] or 0) if row else 0


def reconcile_tree_frontier_spawns(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    question_id: str | None = None,
) -> list[dict[str, Any]]:
    """巡检活跃学派树并发铲子配额：在未开会、未停工且前沿池非空时，原子预认领最高优 `OPEN` 前沿拉起新节点。"""
    p0 = conn.execute("SELECT stage FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    if p0 is None or str(p0["stage"] or "") not in ("STAGE1_PARSE0", "STAGE2_EVOLVE"):
        return []
    closure = conn.execute("SELECT human_stop_requested_at FROM project_closure_state WHERE id = 1").fetchone()
    if closure is not None and str(closure["human_stop_requested_at"] or "").strip():
        return []

    q_filter = str(question_id or "").strip()
    if q_filter:
        q_rows = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (q_filter,)).fetchall()
    else:
        q_rows = conn.execute(
            "SELECT * FROM subproblem_runtime_state ORDER BY priority_weight DESC, question_id ASC"
        ).fetchall()

    from .scheduler_rules import get_question_order_status
    from .operator_policy import active_arrangements, effective_policy

    arrs = active_arrangements(conn)
    order_status = get_question_order_status(conn)
    spawned: list[dict[str, Any]] = []

    for qrow in q_rows:
        qid = str(qrow["question_id"])
        if str(qrow["dispatch_state"] or "DISPATCHING") != "DISPATCHING":
            continue
        if not order_status.get(qid, {}).get("unlocked", True):
            continue
        q_pol = effective_policy(arrs, question_id=qid, base=dict(qrow))
        if str(q_pol.get("dispatch_policy", "NORMAL")) != "NORMAL":
            continue
        # 研讨会活跃期暂停本子题新 SPAWN_PAIR（保障主持人槽位账本稳定）
        if has_active_wave_conference(conn, qid):
            continue

        max_q_shovels = max(1, int(q_pol.get("max_active_branches", qrow["max_active_branches"] or 3)))
        cur_q_shovels = count_active_shovels_in_question(conn, qid)

        active_fams = conn.execute(
            """
            SELECT * FROM method_families
            WHERE question_id = ? AND family_status = 'ACTIVE'
            ORDER BY created_at ASC
            """,
            (qid,),
        ).fetchall()

        # 1) 每棵活跃树按需 +1 退修/杂务临时槽（仅在存在 OPEN REVISE_MANUSCRIPT 时拉起，用完即退，不常态化占常规编制）
        for fam in active_fams:
            fid = str(fam["family_id"])
            if count_active_chore_shovels_in_family(conn, fid) >= 1:
                continue
            revise_lead = conn.execute(
                """
                SELECT lead_id FROM tree_frontier_leads
                WHERE family_id = ? AND status = 'OPEN' AND lead_kind = 'REVISE_MANUSCRIPT'
                ORDER BY priority DESC, created_at ASC LIMIT 1
                """,
                (fid,),
            ).fetchone()
            if revise_lead is not None:
                created = spawn_node_for_frontier_lead(
                    conn,
                    workspace_root=workspace_root,
                    lead_id=str(revise_lead["lead_id"]),
                )
                spawned.append(created)

        if cur_q_shovels >= max_q_shovels:
            continue

        # 2) 常规主线研究槽位补齐（按各树 slot_quota 与子题 max_active_branches 配额）
        for fam in active_fams:
            if cur_q_shovels >= max_q_shovels:
                break
            fid = str(fam["family_id"])
            quota = max(0, int(fam["slot_quota"] or 0))
            if quota <= 0:
                continue
            in_fam = count_active_shovels_in_family(conn, fid)
            while in_fam < quota and cur_q_shovels < max_q_shovels:
                next_lead = conn.execute(
                    """
                    SELECT lead_id FROM tree_frontier_leads
                    WHERE family_id = ? AND status = 'OPEN' AND lead_kind != 'REVISE_MANUSCRIPT'
                    ORDER BY priority DESC, created_at ASC LIMIT 1
                    """,
                    (fid,),
                ).fetchone()
                if next_lead is None:
                    # 空前沿池宁缺毋滥，绝不凭空生成垃圾铲子
                    break
                created = spawn_node_for_frontier_lead(
                    conn,
                    workspace_root=workspace_root,
                    lead_id=str(next_lead["lead_id"]),
                )
                spawned.append(created)
                in_fam += 1
                cur_q_shovels += 1

    return spawned


def ensure_parse0_seed_trees(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
) -> dict[str, Any]:
    """根据 `parse0_contract.seed_families_json` 幂等建立首批正交学派树并原子点火（取代已退役的后勤开局建枝）。"""
    p0 = conn.execute(
        "SELECT subquestions_json, seed_families_json, goal_and_completion_md FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    if p0 is None:
        return {"created_families": [], "spawned_nodes": []}

    subqs = json.loads(p0["subquestions_json"] or "[]")
    default_q = str(subqs[0]) if subqs else "Q1"
    raw_seeds_parsed = json.loads(p0["seed_families_json"] or "[]")
    raw_seeds: list[Any] = []
    if isinstance(raw_seeds_parsed, list):
        raw_seeds = raw_seeds_parsed
    elif isinstance(raw_seeds_parsed, dict):
        for sq, items in raw_seeds_parsed.items():
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        raw_seeds.append({"question_id": sq, **item})
                    elif isinstance(item, str) and item.strip():
                        raw_seeds.append({"question_id": sq, "mechanism_signature": item.strip()})
    if not raw_seeds:
        return {"created_families": [], "spawned_nodes": []}

    now = utc_now_iso()
    created_families: list[str] = []
    with rw_immediate_tx(conn):
        for idx, item in enumerate(raw_seeds):
            if isinstance(item, str):
                sig = item.strip()
                if not sig:
                    continue
                qid = default_q
                fid = _slugify_id(f"fam_{qid.lower()}_seed{idx + 1}", "fam")
                contrast = f"Parse 0 种子正交方向 #{idx + 1}"
                quota = 1
                goal_md = f"围绕 Parse 0 种子方向 `{sig}` 开展首代探索与实证验证。"
            elif isinstance(item, dict):
                qid = str(item.get("question_id") or default_q).strip() or default_q
                sig = str(item.get("mechanism_signature") or item.get("signature") or item.get("name") or "").strip()
                if not sig:
                    continue
                raw_fid = str(item.get("family_id") or "").strip()
                fid = _slugify_id(raw_fid, "fam") if raw_fid else _slugify_id(f"fam_{qid.lower()}_seed{idx + 1}", "fam")
                contrast = str(item.get("orthogonal_contrast") or item.get("contrast") or f"Parse 0 种子正交方向 #{idx + 1}").strip()
                quota = max(1, int(item.get("slot_quota", 1) or 1))
                goal_md = str(item.get("seed_goal_md") or item.get("goal_md") or f"围绕学派 `{sig}` 开展首代探索与实证。").strip()
            else:
                continue

            existing = conn.execute("SELECT family_id FROM method_families WHERE family_id = ?", (fid,)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO method_families(
                        family_id, question_id, mechanism_signature, orthogonal_contrast,
                        family_status, slot_quota, protection_waves_left, latest_tree_mandate_md,
                        donor_node_ids_json, created_at
                    ) VALUES (?, ?, ?, ?, 'ACTIVE', ?, 1, '', '[]', ?)
                    """,
                    (fid, qid, sig[:200], contrast[:500], quota, now),
                )
                created_families.append(fid)
                add_frontier_lead(
                    conn,
                    question_id=qid,
                    family_id=fid,
                    goal_md=goal_md,
                    lead_kind="EXTEND",
                    created_by_source="parse0_seed",
                    priority=150,
                )

    spawned = reconcile_tree_frontier_spawns(conn, workspace_root=workspace_root)
    return {"created_families": created_families, "spawned_nodes": spawned}


def propagate_ancestor_invalidation_alerts(
    conn: sqlite3.Connection,
    *,
    family_id: str,
    invalidated_ancestor_node_id: str,
    source_node_id: str,
    reason_md: str,
) -> list[str]:
    """当某节点证伪了共同祖先时，实时向同树所有以该祖先为先辈的在途后代铲子注入高优预警。"""
    anc = str(invalidated_ancestor_node_id or "").strip()
    if not anc or not family_id:
        return []
    descendants = conn.execute(
        """
        WITH RECURSIVE desc_tree(node_id) AS (
            SELECT node_id FROM lineage_nodes WHERE parent_node_id = ? AND family_id = ?
            UNION
            SELECT n.node_id FROM lineage_nodes n JOIN desc_tree d ON n.parent_node_id = d.node_id
            WHERE n.family_id = ?
        )
        SELECT n.node_id, n.question_id, n.pending_advisor_notes_json, n.control_generation
        FROM lineage_nodes n JOIN desc_tree d ON n.node_id = d.node_id
        WHERE n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND n.node_id != ?
        """,
        (anc, family_id, family_id, source_node_id),
    ).fetchall()
    now = utc_now_iso()
    notified: list[str] = []
    alert_text = (
        f"⚠️【同树共同祖先证伪实时预警】兄弟节点 `{source_node_id}` 在交班死胡同中实证证伪了祖先节点 `{anc}`："
        f"{reason_md[:400]}。请立即核查你的当前推导是否依赖该祖先假设，避免继续在失效前提上空耗算力！"
    )
    for row in descendants:
        nid = str(row["node_id"])
        notes = json.loads(row["pending_advisor_notes_json"] or "[]")
        notes.append({"at": now, "source": "ancestor_invalidation", "note_md": alert_text})
        conn.execute(
            "UPDATE lineage_nodes SET pending_advisor_notes_json = ?, updated_at = ? WHERE node_id = ?",
            (json.dumps(notes, ensure_ascii=False), now, nid),
        )
        conn.execute(
            """
            INSERT INTO node_interventions(
                intervention_id, node_id, question_id, action, actor_source,
                cross_branch_note, details_json, created_at
            ) VALUES (?, ?, ?, 'ANCESTOR_INVALIDATED_ALERT', 'control_plane', ?, ?, ?)
            """,
            (
                f"intv_{uuid.uuid4().hex[:10]}",
                nid,
                str(row["question_id"]),
                alert_text[:500],
                json.dumps({"invalidated_ancestor_node_id": anc, "source_node_id": source_node_id}, ensure_ascii=False),
                now,
            ),
        )
        enqueue_runtime_effect(
            conn,
            effect_key=f"anc_inv:{source_node_id}:{nid}",
            kind="DELIVER_BRANCH_NOTE",
            target_type="NODE",
            target_id=nid,
            target_generation=int(row["control_generation"] or 1),
            payload={"node_id": nid, "note_md": alert_text, "urgent": True},
        )
        notified.append(nid)
    return notified


def resolve_library_access_tier(
    conn: sqlite3.Connection,
    *,
    caller_role: str,
    node_row: sqlite3.Row | None = None,
    conference_id: str = "",
    review_id: str = "",
) -> dict[str, Any]:
    """统一计算 v0.3.3 六级查馆隔离权限矩阵（严格落实日常态 vs 参会态 vs 合体初代 vs Stage 2 盲审隔离）。

    返回字典：
    - `tier`: 'TIER_CONF' | 'TIER_VERIFIER_STAGE2' | 'TIER_2' | 'TIER_2_SYN' | 'TIER_1' | 'TIER_0'
    - `allow_living_survey`: bool
    - `allow_l2`: bool
    - `allow_all_l3`: bool
    - `allowed_l3_family_ids`: set[str] | None（None 表示不限学派树；空集合表示禁止所有 L3）
    """
    role = str(caller_role or "").strip()

    # 1. conference_chair（免 node_id，全馆只读查卷）
    if role == "conference_chair":
        return {
            "tier": "TIER_CONF",
            "allow_living_survey": True,
            "allow_l2": True,
            "allow_all_l3": True,
            "allowed_l3_family_ids": None,
        }

    # 2. library_verifier（仅 Stage 2 锁盘后凭绑定 review_id 解锁深度查重）
    if role == "library_verifier":
        rid = str(review_id or "").strip()
        if not rid:
            raise FailClosedError(ERR_LOCKED, "盲审官调用查馆工具必须绑定有效的 review_id，且仅在 Stage 1 锁盘后开放")
        rrow = conn.execute(
            "SELECT review_status, stage1_locked_at FROM review_queue WHERE review_id = ?",
            (rid,),
        ).fetchone()
        if rrow is None:
            raise FailClosedError(ERR_NOT_FOUND, f"绑定的审稿单 {rid!r} 不存在")
        if not str(rrow["stage1_locked_at"] or "").strip():
            raise FailClosedError(
                ERR_LOCKED,
                f"Stage 1 盲态锁盘前物理禁止盲审官读取馆藏（review_id={rid} 尚未锁定 stage1_locked_at）",
            )
        return {
            "tier": "TIER_VERIFIER_STAGE2",
            "allow_living_survey": False,
            "allow_l2": True,
            "allow_all_l3": True,
            "allowed_l3_family_ids": None,
        }

    if node_row is None:
        raise FailClosedError(ERR_INVALID_INPUT, f"角色 {role!r} 查询图书馆必须提供有效 node_id")

    fid = str(node_row["family_id"] or "").strip()
    gen = int(node_row["generation"] or 1)
    branch_kind = str(node_row["branch_kind"] or "PURE").strip().upper()
    unlocked = int(node_row["first_reflection_unlocked"] or 0) == 1
    is_sealed = bool(str(node_row["briefing_sealed_at"] or "").strip())

    # 3. 封存伴随处于活跃脉冲研讨会参会席 -> TIER_CONF（全馆只读）
    if role == "lineage_companion" and is_sealed:
        conf_id = str(conference_id or "").strip()
        if conf_id:
            crow = conn.execute(
                """
                SELECT participant_nodes_json, status FROM wave_conferences
                WHERE conference_id = ? AND status NOT IN ('COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED')
                """,
                (conf_id,),
            ).fetchone()
        else:
            crow = conn.execute(
                """
                SELECT participant_nodes_json, status FROM wave_conferences
                WHERE question_id = ? AND status NOT IN ('COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED')
                ORDER BY wave_no DESC LIMIT 1
                """,
                (str(node_row["question_id"]),),
            ).fetchone()
        if crow is not None:
            parts = json.loads(crow["participant_nodes_json"] or "[]")
            part_ids = {str(p.get("node_id") or "") for p in parts if isinstance(p, dict)}
            if str(node_row["node_id"]) in part_ids:
                return {
                    "tier": "TIER_CONF",
                    "allow_living_survey": True,
                    "allow_l2": True,
                    "allow_all_l3": True,
                    "allowed_l3_family_ids": None,
                }

    # 4. 已过 37% 元反思 -> TIER_2（全馆开放）
    if unlocked:
        return {
            "tier": "TIER_2",
            "allow_living_survey": True,
            "allow_l2": True,
            "allow_all_l3": True,
            "allowed_l3_family_ids": None,
        }

    # 5. 合体新树 gen == 1：探索者与伴随同步归入 TIER_2_SYN（放行双亲供体树 + 本树 L3 及全院 L2）
    if branch_kind == "SYNTHESIS" and gen == 1:
        allowed_fams: set[str] = set()
        if fid:
            allowed_fams.add(fid)
            frow = conn.execute("SELECT donor_node_ids_json FROM method_families WHERE family_id = ?", (fid,)).fetchone()
            donor_ids: list[str] = []
            if frow and "donor_node_ids_json" in frow.keys():
                try:
                    donor_ids.extend(json.loads(frow["donor_node_ids_json"] or "[]"))
                except Exception:
                    pass
            if node_row["parent_node_id"]:
                donor_ids.append(str(node_row["parent_node_id"]))
            if node_row["secondary_donor_node_id"]:
                donor_ids.append(str(node_row["secondary_donor_node_id"]))
            for did in donor_ids:
                drow = conn.execute("SELECT family_id FROM lineage_nodes WHERE node_id = ?", (str(did),)).fetchone()
                if drow and drow["family_id"]:
                    allowed_fams.add(str(drow["family_id"]))
        return {
            "tier": "TIER_2_SYN",
            "allow_living_survey": False,
            "allow_l2": True,
            "allow_all_l3": False,
            "allowed_l3_family_ids": allowed_fams,
        }

    # 6. 未过 37% 的伴随日常态 -> TIER_1（仅放行本树 L3 + 全院 L2 避坑，硬锁外树正向 L3 与状态盘）
    if role == "lineage_companion":
        return {
            "tier": "TIER_1",
            "allow_living_survey": False,
            "allow_l2": True,
            "allow_all_l3": False,
            "allowed_l3_family_ids": {fid} if fid else set(),
        }

    # 7. 未过 37% 的纯血探索者 -> TIER_0（仅外藏 [R###] + 本树 read_lineage_graph）
    return {
        "tier": "TIER_0",
        "allow_living_survey": False,
        "allow_l2": False,
        "allow_all_l3": False,
        "allowed_l3_family_ids": set(),
    }
