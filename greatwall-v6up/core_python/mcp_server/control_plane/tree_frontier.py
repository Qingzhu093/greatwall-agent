"""控制面子域（v0.3.4）：多游标学派谱系树、Top-K 有界前沿池、前置条件硬校验、六级查馆隔离与祖先证伪实时预警。"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import sqlite3
import stat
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
    rw_immediate_tx,
    utc_now_iso,
)
from ..mcp_core_helpers import load_runtime_config, record_fact_edge, resolve_effective_context_window
from .effects_outbox import enqueue_runtime_effect
from .subproblem_locks import get_subproblem_active_spec_revision
from .tree_worktree_prep import (
    _copy_dir_clean,
    _set_tree_readonly,
    prepare_node_worktree as _prepare_node_worktree,
    resolve_revise_leaf_lineage as _resolve_revise_leaf_lineage,
    write_published_markers_to_worktree,
)

__all__ = [
    "add_frontier_lead",
    "count_active_chore_shovels_in_family",
    "count_active_shovels_in_family",
    "count_active_shovels_in_question",
    "ensure_parse0_seed_trees",
    "has_active_wave_conference",
    "propagate_ancestor_invalidation_alerts",
    "reconcile_tree_frontier_spawns",
    "resolve_library_access_tier",
    "spawn_node_for_frontier_lead",
    "write_published_markers_to_worktree",
]

_COMPANION_OPEN_LEAD_MIN_BUFFER = 12
_PURE_PACKAGING_RE = re.compile(r"^(?:仅|只)?(?:粘贴|补齐表\s*\d+|重打包|修改摘要措辞|不做新实验|别做新实验)")


def _slugify_id(raw: str, prefix: str = "fam") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(raw or "").strip()).strip("_")
    if not cleaned:
        return f"{prefix}_{uuid.uuid4().hex[:8]}"
    return cleaned[:48]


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
    revision_mode: str = "",
    requires: list[str] | None = None,
    priority: int = 100,
    clean_slate: bool = False,
) -> dict[str, Any]:
    """向学派树 `tree_frontier_leads` 写入待挖前沿；伴随自拟普通前沿实行每树 Top-5 有界滚动窗口。

    `clean_slate=True` 表示新挖铲子只挂载祖先只读抽屉、不继承桌面杂物（纯净净室开局）。
    """
    kind_u = str(lead_kind or "EXTEND").strip().upper()
    if kind_u not in ALLOWED_LEAD_KINDS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 lead_kind={lead_kind!r}，允许值: {sorted(ALLOWED_LEAD_KINDS)}")
    src_l = str(created_by_source or "companion").strip().lower()
    if src_l not in ALLOWED_LEAD_SOURCES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 created_by_source={created_by_source!r}")
    clean_goal = str(goal_md or "").strip()
    if not clean_goal:
        raise FailClosedError(ERR_INVALID_INPUT, "前沿目标 goal_md 不能为空")
    if src_l == "companion" and kind_u != "REVISE_MANUSCRIPT" and _PURE_PACKAGING_RE.search(clean_goal):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            "主线探索前沿禁止提交纯文书粘贴/禁止实验类杂务（退修请显式使用 lead_kind='REVISE_MANUSCRIPT'）",
        )

    sec_ids = [str(x).strip() for x in (secondary_node_ids or []) if str(x).strip()]
    clean_reqs = [str(r).strip() for r in (requires or []) if str(r).strip()]
    clean_rev_id = str(target_review_id or "").strip() or None
    rev_mode = str(revision_mode or "").strip().upper()
    if kind_u == "REVISE_MANUSCRIPT":
        if not rev_mode:
            rev_mode = "FIX"
        if rev_mode not in ("FIX", "SALVAGE"):
            raise FailClosedError(ERR_INVALID_INPUT, f"非法 revision_mode={revision_mode!r}，REVISE_MANUSCRIPT 仅允许 'FIX' 或 'SALVAGE'")
    else:
        rev_mode = ""
        # v0.4.3-alpha.6 硬门禁：非退修主线工单严禁引用 is_revise_leaf=1 作为锚点或供体（物理隔离正线树与退修轨）
        ref_nids = [n for n in [anchor_node_id, *sec_ids] if str(n or "").strip()]
        for ref_nid in ref_nids:
            chk = conn.execute(
                "SELECT COALESCE(is_revise_leaf, 0) AS is_revise_leaf, origin_research_node_id FROM lineage_nodes WHERE node_id = ?",
                (str(ref_nid),),
            ).fetchone()
            if chk is not None and int(chk["is_revise_leaf"] or 0) == 1:
                orig_hint = str(chk["origin_research_node_id"] or "").strip()
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"主线前沿 {kind_u} 严禁引用稿件退修叶 {ref_nid!r} 作为 anchor_node_id 或 secondary_node_ids"
                    + (f"（请改用其源正线科研节点 {orig_hint!r}）" if orig_hint else ""),
                )
    if src_l == "companion" and kind_u == "REVISE_MANUSCRIPT":
        if not clean_rev_id:
            raise FailClosedError(ERR_INVALID_INPUT, "伴随提交 REVISE_MANUSCRIPT 必须绑定真实有效的 target_review_id（普通探索请用 EXTEND/BACKTRACK_BRANCH）")
        rchk = conn.execute(
            "SELECT 1 FROM review_queue WHERE review_id = ? AND question_id = ?",
            (clean_rev_id, str(question_id)),
        ).fetchone()
        if rchk is None:
            raise FailClosedError(ERR_NOT_FOUND, f"REVISE_MANUSCRIPT 指定的 target_review_id={clean_rev_id!r} 在本题审稿队列中不存在")
    eff_priority = max(1, min(100, int(priority))) if src_l == "companion" else int(priority)
    if kind_u == "INTRA_MERGE":
        if not anchor_node_id or not sec_ids:
            raise FailClosedError(ERR_INVALID_INPUT, "INTRA_MERGE 必须同时指定 anchor_node_id 与非空 secondary_node_ids")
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
            lead_kind, anchor_node_id, secondary_node_ids_json, target_review_id, revision_mode, requires_json,
            goal_md, priority, clean_slate, status, claimed_by_node_id, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', NULL, ?, ?)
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
            clean_rev_id,
            rev_mode,
            json.dumps(clean_reqs, ensure_ascii=False),
            clean_goal[:4000],
            eff_priority,
            int(bool(clean_slate)),
            now,
            now,
        ),
    )

    # v0.4.3-alpha.5：废除静态 Top-5 截断，改为弹性缓冲窗口 max(12, slot_quota * 6) 防误杀好分支，深度修剪交由研讨会 MANAGE_FRONTIER_POOL
    if src_l == "companion" and kind_u != "REVISE_MANUSCRIPT":
        fam_q_row = conn.execute(
            "SELECT slot_quota FROM method_families WHERE family_id = ?",
            (str(family_id),),
        ).fetchone()
        cur_sq = int(fam_q_row["slot_quota"] or 0) if fam_q_row is not None else 0
        elastic_cap = max(_COMPANION_OPEN_LEAD_MIN_BUFFER, cur_sq * 6)
        overflow_rows = conn.execute(
            """
            SELECT lead_id FROM tree_frontier_leads
            WHERE family_id = ? AND status = 'OPEN'
              AND created_by_source = 'companion' AND lead_kind != 'REVISE_MANUSCRIPT'
            ORDER BY MIN(100, MAX(1, priority)) DESC, created_at DESC
            LIMIT -1 OFFSET ?
            """,
            (str(family_id), elastic_cap),
        ).fetchall()
        for orow in overflow_rows:
            conn.execute(
                "UPDATE tree_frontier_leads SET status = 'SUPERSEDED', updated_at = ? WHERE lead_id = ?",
                (now, str(orow["lead_id"])),
            )

    return {
        "lead_id": lead_id,
        "question_id": str(question_id),
        "family_id": str(family_id),
        "lead_kind": kind_u,
        "anchor_node_id": anchor_node_id,
        "secondary_node_ids": sec_ids,
        "target_review_id": clean_rev_id,
        "revision_mode": rev_mode,
        "requires": clean_reqs,
        "priority": eff_priority,
        "clean_slate": bool(clean_slate),
        "status": "OPEN",
    }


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
    wt_dir: Path | None = None
    try:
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
            fam_donor_fams = json.loads(fam["donor_family_ids_json"] or "[]") if "donor_family_ids_json" in fam.keys() else []
            lead_reqs = json.loads(lead["requires_json"] or "[]") if "requires_json" in lead.keys() else []

            # INTRA_MERGE 合并深浅不同侧枝时取所有供体最大代数 + 1，防止代数倒退
            donor_gens = [int(anchor_row["generation"])] if anchor_row is not None else []
            for sid in secondary_intra:
                srow = conn.execute("SELECT generation FROM lineage_nodes WHERE node_id = ?", (str(sid),)).fetchone()
                if srow is not None:
                    donor_gens.append(int(srow["generation"] or 1))
            next_gen = (max(donor_gens) + 1) if donor_gens else 1
            eff_kind = branch_kind
            if not eff_kind:
                if str(lead["created_by_source"]) == "chief_human" and next_gen == 1:
                    eff_kind = "HUMAN_SEEDED"
                elif cross_donors or fam_donor_fams or str(lead["lead_kind"]).upper() == "SYNTHESIS_MERGE":
                    # v0.4.2：合体树全生命周期（Gen 1, Gen 2, ... 及内部再分叉）永久继承 SYNTHESIS 血统，绝不断奶
                    eff_kind = "SYNTHESIS"
                elif anchor_row is not None and str(anchor_row["branch_kind"] or "") == "SYNTHESIS":
                    eff_kind = "SYNTHESIS"
                else:
                    eff_kind = "PURE"

            node_id = f"node_{qid.lower()}_{uuid.uuid4().hex[:8]}"
            if anchor_row is not None and str(lead["lead_kind"]) == "EXTEND":
                branch_id = str(anchor_row["branch_id"])
            else:
                branch_id = f"{fid}:{node_id[-6:]}"

            q_rev = get_subproblem_active_spec_revision(conn, qid)
            comp_sid = f"gw-comp-{node_id}"
            sec_donor_col = cross_donors[1] if len(cross_donors) > 1 else (cross_donors[0] if cross_donors else None)

            is_revise_lead = str(lead["lead_kind"]) == "REVISE_MANUSCRIPT"
            lead_rev_mode = (
                (str(lead["revision_mode"] or "").strip().upper() if "revision_mode" in lead.keys() else "") or "FIX"
            ) if is_revise_lead else ""

            rev_reqs_json = "[]"
            target_rev_id = str(lead["target_review_id"] or "").strip()
            target_rev_row: sqlite3.Row | None = None
            if target_rev_id:
                target_rev_row = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (target_rev_id,)).fetchone()
                if target_rev_row and target_rev_row["revision_requests_json"]:
                    rev_reqs_json = str(target_rev_row["revision_requests_json"])

            # v0.4.3-alpha.6：正线树与退修轨双列解耦，退修叶不递增正线 generation，始终绑定最初正线节点 origin_research_node_id
            origin_research_nid = node_id
            rev_round_val = 0
            if is_revise_lead:
                origin_research_nid, next_gen, rev_round_val = _resolve_revise_leaf_lineage(
                    conn,
                    node_id=node_id,
                    anchor_id=anchor_id,
                    anchor_row=anchor_row,
                    target_rev_id=target_rev_id,
                    target_rev_row=target_rev_row,
                    lead_rev_mode=lead_rev_mode,
                    default_gen=next_gen,
                )

            wt_dir = _prepare_node_worktree(
                conn,
                workspace_root=workspace_root,
                node_id=node_id,
                question_id=qid,
                family_row=fam,
                anchor_node=anchor_row,
                secondary_intra_ids=secondary_intra,
                cross_donor_ids=cross_donors if (not is_revise_lead and next_gen == 1) else [],
                blueprint_md=blueprint_md,
                lead_kind=str(lead["lead_kind"]),
                clean_slate=bool(int(lead["clean_slate"] or 0)),
                target_review_id=target_rev_id,
                revision_mode=lead_rev_mode,
            )

            is_human_reserve_flag = 1 if (bool(operator_named) or eff_kind == "HUMAN_SEEDED") else 0
            init_node_status = "ACTIVE_REVISING" if is_revise_lead else "EXPLORING"
            init_unlocked = 1 if is_revise_lead else 0
            init_holiday_done = 1 if is_revise_lead else 0
            fam_mandate_excerpt = " ".join(str(fam["latest_tree_mandate_md"] or "").split())[:240]
            fam_sig_excerpt = " ".join(str(fam["mechanism_signature"] or "").split())[:120]
            mandate_hint = (
                f"；【学派最新委任状摘录（{fam_sig_excerpt}）】{fam_mandate_excerpt}"
                if fam_mandate_excerpt
                else ""
            )
            if is_revise_lead and lead_rev_mode == "SALVAGE":
                init_spawn_guidance = (
                    f"【沉船打捞专员 · SALVAGE · 限 1 轮】原稿 `{target_rev_id}` 主命题已被证伪；"
                    f"请严格对照 REVISION_TASK.md 中的 salvage_target_md 剥离错误主命题，在 papers/<new_slug>/ 重写独立自包含短稿并自验，完成后直接总结并结束回合{mandate_hint}。"
                )
            elif is_revise_lead:
                init_spawn_guidance = (
                    f"【稿件退修专员 · FIX · 第 {rev_round_val} 轮】请严格对照根目录 REVISION_TASK.md 中的原锁定命题与 1–3 条核心硬伤补齐证据并修订原稿目录；"
                    f"改完后通读全文并核对 git diff，完成后直接总结修改与闭环清单并结束回合{mandate_hint}。"
                )
            else:
                init_spawn_guidance = ""
            init_active_claim = (
                f"[{lead_rev_mode or 'FIX'}] {target_rev_id}"
                if (is_revise_lead and target_rev_id)
                else str(lead["goal_md"] or "")[:2000]
            )

            init_ctx_window = resolve_effective_context_window(conn)
            from ..mcp_core_helpers import load_meta_reflection_categories
            _cat_keys = sorted(load_meta_reflection_categories())
            init_sampled_reflections = (
                random.SystemRandom().sample(_cat_keys, min(2, len(_cat_keys)))
                if (not is_revise_lead and _cat_keys)
                else []
            )
            conn.execute(
                """
                INSERT INTO lineage_nodes(
                    node_id, question_id, branch_id, family_id, parent_node_id, generation,
                    branch_kind, protection_generations_left, companion_session_id,
                    secondary_donor_node_id, node_status, control_state, control_generation,
                    effective_context_window,
                    worktree_abs_path, about_md, spawn_guidance_md, evidence_grade,
                    active_claim_md, intra_merge_node_ids_json, requires_json, is_pruned,
                    is_revise_leaf, is_human_reserve,
                    origin_research_node_id, revision_round, revision_mode,
                    spec_revision, last_revision_requests_json, sampled_reflection_categories_json,
                    first_reflection_unlocked, holiday_completed, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'AUTO_RUNNING', 1, ?, ?, ?, ?, 'NONE', ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    init_node_status,
                    init_ctx_window,
                    str(wt_dir),
                    "",
                    init_spawn_guidance,
                    init_active_claim,
                    json.dumps(secondary_intra, ensure_ascii=False),
                    json.dumps(lead_reqs, ensure_ascii=False),
                    1 if is_revise_lead else 0,
                    is_human_reserve_flag,
                    origin_research_nid,
                    rev_round_val,
                    lead_rev_mode,
                    q_rev,
                    rev_reqs_json,
                    json.dumps(init_sampled_reflections, ensure_ascii=False),
                    init_unlocked,
                    init_holiday_done,
                    now,
                    now,
                ),
            )
            conn.execute(
                "UPDATE tree_frontier_leads SET status = 'CLAIMED', claimed_by_node_id = ?, updated_at = ? WHERE lead_id = ?",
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
    except BaseException:
        if wt_dir is not None and wt_dir.exists():
            shutil.rmtree(
                wt_dir,
                onexc=lambda fn, p, _exc: (os.chmod(p, stat.S_IWRITE), fn(p)),
            )
        raise

    return {
        "node_id": node_id,
        "question_id": qid,
        "family_id": fid,
        "branch_id": branch_id,
        "generation": next_gen,
        "branch_kind": eff_kind,
        "is_revise_leaf": is_revise_lead,
        "origin_research_node_id": origin_research_nid,
        "revision_round": rev_round_val,
        "revision_mode": lead_rev_mode,
        "lead_id": lead_id,
        "worktree_abs_path": str(wt_dir),
        "active_claim_md": str(lead["goal_md"] or ""),
    }


def has_active_wave_conference(conn: sqlite3.Connection, question_id: str) -> bool:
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


def count_active_chore_shovels_in_family(conn: sqlite3.Connection, family_id: str) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM lineage_nodes n
        WHERE n.family_id = ?
          AND n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED', 'HUMAN_ACTIVE', 'DRAIN_AFTER_TURN', 'DRAIN_AFTER_HANDOFF')
          AND COALESCE(n.is_pruned, 0) = 0
          AND COALESCE(n.is_revise_leaf, 0) = 1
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
          AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED', 'HUMAN_ACTIVE', 'DRAIN_AFTER_TURN', 'DRAIN_AFTER_HANDOFF')
          AND COALESCE(n.is_pruned, 0) = 0
          AND COALESCE(n.is_revise_leaf, 0) = 0
          AND COALESCE(n.is_human_reserve, 0) = 0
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
          AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED', 'HUMAN_ACTIVE', 'DRAIN_AFTER_TURN', 'DRAIN_AFTER_HANDOFF')
          AND COALESCE(n.is_pruned, 0) = 0
          AND COALESCE(n.is_revise_leaf, 0) = 0
          AND COALESCE(n.is_human_reserve, 0) = 0
        """,
        (str(question_id),),
    ).fetchone()
    return int(row["cnt"] or 0) if row else 0


def _pick_ready_open_lead(
    conn: sqlite3.Connection,
    family_id: str,
    *,
    revise_only: bool,
) -> str | None:
    """在指定学派树中选择优先级最高且 `requires_json` 前置条件已满足的 `OPEN` 前沿。"""
    from .scheduler_rules import check_branch_requires_satisfied

    op = "=" if revise_only else "!="
    rows = conn.execute(
        f"""
        SELECT lead_id, COALESCE(requires_json, '[]') AS requires_json
        FROM tree_frontier_leads
        WHERE family_id = ? AND status = 'OPEN' AND lead_kind {op} 'REVISE_MANUSCRIPT'
        ORDER BY CASE WHEN created_by_source = 'companion' THEN MIN(100, MAX(1, priority)) ELSE priority END DESC,
                 created_at DESC
        """,
        (str(family_id),),
    ).fetchall()
    for r in rows:
        try:
            reqs = json.loads(r["requires_json"] or "[]")
        except Exception:
            reqs = []
        ok, _ = check_branch_requires_satisfied(conn, reqs)
        if ok:
            return str(r["lead_id"])
    return None


def reconcile_tree_frontier_spawns(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    question_id: str | None = None,
) -> list[dict[str, Any]]:
    """巡检活跃学派树并发配额：校验 requires_json 后原子预认领最高优就绪 `OPEN` 前沿拉起新节点。"""
    p0 = conn.execute(
        "SELECT stage, max_concurrent_workers, max_revise_per_family, human_reserve_slots FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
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

    from .operator_policy import active_arrangements, load_effective_question_policy
    from .scheduler_rules import get_question_order_status

    arrs = active_arrangements(conn)
    order_status = get_question_order_status(conn)
    spawned: list[dict[str, Any]] = []

    for qrow in q_rows:
        qid = str(qrow["question_id"])
        if str(qrow["dispatch_state"] or "DISPATCHING") != "DISPATCHING":
            continue
        if not order_status.get(qid, {}).get("unlocked", True):
            continue
        q_pol = load_effective_question_policy(conn, question_id=qid, arrangements=arrs, state_row=qrow, contract_row=p0)
        if str(q_pol.get("dispatch_policy", "NORMAL")) != "NORMAL":
            continue
        if has_active_wave_conference(conn, qid):
            continue

        max_q_shovels = max(1, int(q_pol.get("max_active_branches", qrow["max_active_branches"] or 3)))
        cur_q_shovels = count_active_shovels_in_question(conn, qid)

        active_fams = conn.execute(
            "SELECT * FROM method_families WHERE question_id = ? AND family_status = 'ACTIVE' ORDER BY created_at ASC",
            (qid,),
        ).fetchall()

        # 1) 每棵活跃树按单树上限（Parse 0 / 运行安排可调，默认 +1）按需派生退修短槽
        q_max_revise = max(0, int(q_pol["max_revise_per_family"]))
        if q_max_revise > 0:
            for fam in active_fams:
                fid = str(fam["family_id"])
                while count_active_chore_shovels_in_family(conn, fid) < q_max_revise:
                    rev_lead_id = _pick_ready_open_lead(conn, fid, revise_only=True)
                    if rev_lead_id is None:
                        break
                    spawned.append(spawn_node_for_frontier_lead(conn, workspace_root=workspace_root, lead_id=rev_lead_id))

        if cur_q_shovels >= max_q_shovels:
            continue

        # 2) 主线研究槽位补齐（饥饿树/新树优先轮询，避免早期建树长期垄断空槽）
        fam_states = [
            {"fam": fam, "fid": str(fam["family_id"]), "quota": max(0, int(fam["slot_quota"] or 0)),
             "in_fam": count_active_shovels_in_family(conn, str(fam["family_id"]))}
            for fam in active_fams if max(0, int(fam["slot_quota"] or 0)) > 0
        ]
        while cur_q_shovels < max_q_shovels:
            candidates = [s for s in fam_states if s["in_fam"] < s["quota"]]
            if not candidates:
                break
            candidates.sort(key=lambda s: (s["in_fam"], s["in_fam"] / max(1, s["quota"]), str(s["fam"]["created_at"] or "")))
            progressed = False
            for st in candidates:
                if cur_q_shovels >= max_q_shovels:
                    break
                next_lead_id = _pick_ready_open_lead(conn, st["fid"], revise_only=False)
                if next_lead_id is None:
                    st["quota"] = st["in_fam"]
                    continue
                spawned.append(spawn_node_for_frontier_lead(conn, workspace_root=workspace_root, lead_id=next_lead_id))
                st["in_fam"] += 1
                cur_q_shovels += 1
                progressed = True
                break
            if not progressed:
                break

    return spawned


from .tree_frontier_seed import ensure_parse0_seed_trees  # noqa: F401, E402


def propagate_ancestor_invalidation_alerts(
    conn: sqlite3.Connection,
    *,
    family_id: str,
    invalidated_ancestor_node_id: str,
    source_node_id: str,
    reason_md: str,
) -> list[str]:
    """当某节点证伪共同祖先时，实时向同树所有在途后代铲子注入高优预警。"""
    anc = str(invalidated_ancestor_node_id or "").strip()
    if not anc or not family_id:
        return []
    descendants = conn.execute(
        """
        WITH RECURSIVE desc_tree(node_id) AS (
            SELECT node_id FROM lineage_nodes
            WHERE family_id = ?
              AND (
                  parent_node_id = ?
                  OR EXISTS (SELECT 1 FROM json_each(COALESCE(intra_merge_node_ids_json, '[]')) WHERE value = ?)
              )
            UNION
            SELECT n.node_id FROM lineage_nodes n
            JOIN desc_tree d ON (
                n.parent_node_id = d.node_id
                OR EXISTS (SELECT 1 FROM json_each(COALESCE(n.intra_merge_node_ids_json, '[]')) WHERE value = d.node_id)
            )
            WHERE n.family_id = ?
        )
        SELECT n.node_id, n.question_id, n.pending_advisor_notes_json, n.control_generation
        FROM lineage_nodes n JOIN desc_tree d ON n.node_id = d.node_id
        WHERE n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND n.node_id != ?
        """,
        (family_id, anc, anc, family_id, source_node_id),
    ).fetchall()
    now = utc_now_iso()
    notified: list[str] = []
    alert_text = (
        f"⚠️【同树共同祖先证伪实时预警】兄弟节点 `{source_node_id}` 在交班死胡同中实证证伪了祖先节点 `{anc}`："
        f"{reason_md[:400]}。请立即核查你的当前推导是否依赖该祖先假设！"
    )
    for row in descendants:
        nid = str(row["node_id"])
        notes = json.loads(row["pending_advisor_notes_json"] or "[]")
        notes.append({"id": f"anc_inv_{anc}_{now}", "at": now, "source": "ancestor_invalidation", "note_md": alert_text})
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
            payload={
                "node_id": nid,
                "note_id": f"anc_{source_node_id}_{nid}",
                "note_md": alert_text,
                "urgent": True,
            },
        )
        notified.append(nid)
    return notified


def _tier_view(
    tier: str,
    allow_full_overview: bool,
    allow_l2: bool,
    allow_all_l3: bool,
    allowed_l3_family_ids: set[str] | None,
    allowed_donor_family_ids: set[str],
) -> dict[str, Any]:
    """统一构造查馆权限视图；`allow_living_survey` 仅作为历史内部漏读的兼容别名保留。"""
    return {
        "tier": tier,
        "allow_full_overview": allow_full_overview,
        "allow_living_survey": allow_full_overview,
        "allow_l2": allow_l2,
        "allow_all_l3": allow_all_l3,
        "allowed_l3_family_ids": allowed_l3_family_ids,
        "allowed_donor_family_ids": allowed_donor_family_ids,
    }


def _donor_family_ids(conn: sqlite3.Connection, node_row: sqlite3.Row, fid: str, branch_kind: str) -> set[str]:
    """计算 SYNTHESIS 合体树绑定的双亲供体学派集合（优先读取 donor_family_ids_json，全代不断奶）。"""
    donor_fams: set[str] = set()
    if not fid:
        return donor_fams
    frow = conn.execute(
        "SELECT donor_node_ids_json, donor_family_ids_json FROM method_families WHERE family_id = ?",
        (fid,),
    ).fetchone()
    if frow is not None:
        try:
            for df in json.loads(frow["donor_family_ids_json"] or "[]"):
                if str(df or "").strip() and str(df).strip() != fid:
                    donor_fams.add(str(df).strip())
        except Exception:
            pass
    if branch_kind != "SYNTHESIS" and not donor_fams:
        return donor_fams
    donor_ids: list[str] = []
    if frow is not None:
        try:
            donor_ids.extend(json.loads(frow["donor_node_ids_json"] or "[]"))
        except Exception:
            pass
    for col in ("parent_node_id", "secondary_donor_node_id"):
        if node_row[col]:
            donor_ids.append(str(node_row[col]))
    for did in donor_ids:
        drow = conn.execute("SELECT family_id FROM lineage_nodes WHERE node_id = ?", (str(did),)).fetchone()
        if drow is not None and drow["family_id"] and str(drow["family_id"]) != fid:
            donor_fams.add(str(drow["family_id"]))
    return donor_fams


def _participant_of_active_conference(
    conn: sqlite3.Connection, *, question_id: str, conference_id: str, node_id: str
) -> bool:
    """判断节点是否为本子题（或指定会场）仍在进行中的研讨会参会代表。"""
    conf_id = str(conference_id or "").strip()
    sql_tail = "AND status NOT IN ('COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED')"
    if conf_id:
        crow = conn.execute(
            f"SELECT participant_nodes_json FROM wave_conferences WHERE conference_id = ? {sql_tail}",
            (conf_id,),
        ).fetchone()
    else:
        crow = conn.execute(
            f"""
            SELECT participant_nodes_json FROM wave_conferences
            WHERE question_id = ? {sql_tail}
            ORDER BY wave_no DESC LIMIT 1
            """,
            (question_id,),
        ).fetchone()
    if crow is None:
        return False
    parts = json.loads(crow["participant_nodes_json"] or "[]")
    return node_id in {str(p.get("node_id") or "") for p in parts if isinstance(p, dict)}


def resolve_library_access_tier(
    conn: sqlite3.Connection,
    *,
    caller_role: str,
    node_row: sqlite3.Row | None = None,
    conference_id: str = "",
    review_id: str = "",
) -> dict[str, Any]:
    """统一计算 v0.4 查馆隔离权限矩阵（`allow_full_overview` 取代旧 `allow_living_survey`）。"""
    role = str(caller_role or "").strip()

    if role == "conference_chair":
        return _tier_view("TIER_CONF", True, True, True, None, set())

    if role == "library_verifier":
        rid = str(review_id or "").strip()
        if not rid:
            raise FailClosedError(ERR_LOCKED, "审稿官调用查馆工具必须绑定有效的 review_id，且仅在 STAGE1_TRIAGE 编辑部横评阶段开放")
        if rid.startswith("STAGE3_FINAL_AUDIT:"):
            raise FailClosedError(ERR_LOCKED, "Stage 3 冻结终核禁止直接查询馆藏（仅允许读取 INST:<id> 仪器手册与冻结包目录）")
        rrow = conn.execute(
            "SELECT review_status FROM review_queue WHERE review_id = ?", (rid,)
        ).fetchone()
        if rrow is None:
            raise FailClosedError(ERR_NOT_FOUND, f"绑定的审稿单 {rid!r} 不存在")
        rstatus = str(rrow["review_status"] or "")
        if rstatus == "STAGE1_TRIAGE":
            return _tier_view("TIER_VERIFIER_TRIAGE", True, True, True, None, set())
        if rstatus == "STAGE2_BLIND_VERIFY":
            # v0.4.3 回归真实学术双盲审语义：只读开放脱敏已发表馆藏轻索引与正文（物理剥离作者/学派血统），供红队核查前置引理边界
            return _tier_view("TIER_VERIFIER_BLIND_VERIFY", True, True, True, None, set())
        raise FailClosedError(
            ERR_LOCKED,
            f"审稿单 review_id={rid} 当前状态为 {rstatus}，已结案或不可用查馆接口（仅放行 INST:<id>）",
        )

    if node_row is None:
        raise FailClosedError(ERR_INVALID_INPUT, f"角色 {role!r} 查询图书馆必须提供有效 node_id")

    fid = str(node_row["family_id"] or "").strip()
    gen = int(node_row["generation"] or 1)
    branch_kind = str(node_row["branch_kind"] or "PURE").strip().upper()
    unlocked = int(node_row["first_reflection_unlocked"] or 0) == 1
    is_sealed = bool(str(node_row["briefing_sealed_at"] or "").strip())
    donor_fams = _donor_family_ids(conn, node_row, fid, branch_kind)

    if role in ("lineage_companion", "explorer") and is_sealed:
        if _participant_of_active_conference(
            conn,
            question_id=str(node_row["question_id"]),
            conference_id=conference_id,
            node_id=str(node_row["node_id"]),
        ):
            return _tier_view("TIER_CONF", True, True, True, None, donor_fams)

    if unlocked:
        return _tier_view("TIER_2", True, True, True, None, donor_fams)

    if branch_kind == "SYNTHESIS" or donor_fams:
        allowed_fams = set(donor_fams)
        if fid:
            allowed_fams.add(fid)
        return _tier_view("TIER_2_SYN", False, True, False, allowed_fams, donor_fams)

    if role == "lineage_companion":
        return _tier_view("TIER_1", False, True, False, {fid} if fid else set(), donor_fams)

    return _tier_view("TIER_0", False, False, False, set(), donor_fams)
