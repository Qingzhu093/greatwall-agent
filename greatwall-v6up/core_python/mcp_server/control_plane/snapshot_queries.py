"""控制面只读 SQL 汇总查询层（从 scheduler_rules.py 拆出，严禁包含任何写操作）。

职责边界：
- 所有函数均为纯 SELECT 只读查询，天然兼容 `open_ro_connection` 与一致只读事务；
- 仅向上层 `scheduler_rules.py` 提供结构化行/计数字典，不含复杂业务策略判断。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any


def fetch_active_parse0_row(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    return dict(row) if row is not None else None


def fetch_closure_state_row(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM project_closure_state WHERE id = 1").fetchone()
    return dict(row) if row is not None else None


def fetch_l3_counts_by_question(conn: sqlite3.Connection) -> tuple[dict[str, int], dict[str, int]]:
    """按各子题当前生效口径 `subproblem_runtime_state.active_spec_revision` 统计 FULL_GOAL 与总 L3 数（改 Q1 不连坐 Q2）。"""
    spec_by_q = {
        str(r["question_id"]): int(r["active_spec_revision"] or 0)
        for r in conn.execute("SELECT question_id, active_spec_revision FROM subproblem_runtime_state").fetchall()
    }
    p0_row = conn.execute("SELECT latest_spec_revision FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    fallback_rev = int(p0_row["latest_spec_revision"] or 0) if p0_row else 0

    full_counts: dict[str, int] = {}
    any_counts: dict[str, int] = {}
    for r in conn.execute(
        """
        SELECT question_id, goal_coverage, verified_spec_revision, entry_tier, superseded_by_entry_id
        FROM internal_research_ledger
        WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1
        """
    ).fetchall():
        q = str(r["question_id"])
        any_counts[q] = any_counts.get(q, 0) + 1
        req_rev = spec_by_q.get(q, fallback_rev)
        is_core = (
            str(r["entry_tier"] or "CORE") == "CORE" and not str(r["superseded_by_entry_id"] or "").strip()
        )
        if r["goal_coverage"] == "FULL_GOAL" and is_core and r["verified_spec_revision"] >= req_rev:
            full_counts[q] = full_counts.get(q, 0) + 1
    return full_counts, any_counts


def fetch_subproblem_states(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return {
        str(r["question_id"]): dict(r)
        for r in conn.execute("SELECT * FROM subproblem_runtime_state ORDER BY question_id ASC").fetchall()
    }


def fetch_streetlight_warning_questions(conn: sqlite3.Connection) -> set[str]:
    """修 B-02 路灯警示：连续 4 个小节点无新 CORE L3，或最近 3 单结案盲审全为树内验真而无一入驻。

    - 口径一：子题 completed_nodes_since_last_l3 >= 4（长期在同一探照灯下原地踏步）；
    - 口径二：最近 3 单已结案盲审全为 CLOSED_TREE_VERIFIED 且没有任何 CLOSED_ACCEPTED。
    """
    warn: set[str] = set()
    for row in conn.execute("SELECT question_id, completed_nodes_since_last_l3 FROM subproblem_runtime_state").fetchall():
        if int(row["completed_nodes_since_last_l3"] or 0) >= 4:
            warn.add(str(row["question_id"]))
    for row in conn.execute(
        """
        WITH ranked AS (
            SELECT question_id, review_status, ROW_NUMBER() OVER (
                PARTITION BY question_id
                ORDER BY COALESCE(final_locked_at, updated_at) DESC, review_id DESC
            ) AS position
            FROM review_queue
            WHERE review_status IN ('CLOSED_ACCEPTED', 'CLOSED_TREE_VERIFIED')
        )
        SELECT question_id, COUNT(*) AS cnt,
               SUM(CASE WHEN review_status = 'CLOSED_TREE_VERIFIED' THEN 1 ELSE 0 END) AS tv_cnt
        FROM ranked WHERE position <= 3
        GROUP BY question_id
        """
    ).fetchall():
        if int(row["cnt"] or 0) == 3 and int(row["tv_cnt"] or 0) == 3:
            warn.add(str(row["question_id"]))
    return warn


def fetch_v03_queues(conn: sqlite3.Connection) -> dict[str, Any]:
    pending_proposals = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM control_proposals WHERE status = 'PENDING_HUMAN' ORDER BY created_at ASC"
        ).fetchall()
    ]
    active_conferences = [
        dict(r)
        for r in conn.execute(
            """
            SELECT * FROM wave_conferences
            WHERE status NOT IN ('COMPLETED','CANCELLED','EXPIRED','FAILED')
            ORDER BY created_at ASC
            """
        ).fetchall()
    ]
    open_lemma_gaps = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM open_lemma_gaps WHERE status = 'OPEN' AND gap_tier = 'LOAD_BEARING' ORDER BY question_id, created_at ASC"
        ).fetchall()
    ]
    archive_maps: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        """
        SELECT s.map_id, s.question_id, s.revision, s.archive_map_md,
               s.cited_entry_ids_json, s.trigger_reason, s.created_at
        FROM subproblem_archive_maps s
        INNER JOIN (
            SELECT question_id, MAX(revision) AS max_rev
            FROM subproblem_archive_maps
            GROUP BY question_id
        ) m ON s.question_id = m.question_id AND s.revision = m.max_rev
        ORDER BY s.question_id ASC
        """
    ).fetchall():
        archive_maps[str(r["question_id"])] = dict(r)
    pending_effects_count = int(
        conn.execute("SELECT COUNT(*) AS cnt FROM runtime_effects WHERE status IN ('PENDING','RUNNING')").fetchone()["cnt"] or 0
    )
    return {
        "pending_proposals": pending_proposals,
        "active_conferences": active_conferences,
        "open_lemma_gaps": open_lemma_gaps,
        "archive_maps": archive_maps,
        "pending_effects_count": pending_effects_count,
    }


def fetch_active_branch_family_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            """
            SELECT question_id, branch_id, family_id
            FROM lineage_nodes
            WHERE node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE', 'PENDING_REVIEW')
              AND control_state NOT IN ('HIBERNATED','DRAIN_AFTER_TURN')
              AND COALESCE(is_revise_leaf, 0) = 0
            GROUP BY question_id, branch_id
            """
        ).fetchall()
    ]


def fetch_topology_raw_data(conn: sqlite3.Connection, question_filter: str = "ALL") -> dict[str, Any]:
    qf = str(question_filter or "ALL").strip()
    is_all = qf.upper() == "ALL"

    if is_all:
        fam_rows = [dict(r) for r in conn.execute("SELECT * FROM method_families ORDER BY question_id, family_id").fetchall()]
        all_nodes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT node_id, question_id, branch_id, family_id, parent_node_id, generation,
                       spec_revision, node_status, COALESCE(is_revise_leaf, 0) AS is_revise_leaf,
                       worktree_abs_path, retained_snapshot_abs_path,
                       about_md, topics_json, readme_md, headline_summary, packages_json,
                       tree_verified, briefing_sealed_at, evidence_grade, candidate_rel_path, revise_count,
                       inplace_repair_count, last_revision_requests_json, pending_handoff_reason,
                       pressure_tokens, effective_context_window, first_reflection_unlocked,
                       created_at, updated_at
                FROM lineage_nodes
                ORDER BY generation ASC, created_at ASC
                """
            ).fetchall()
        ]
        rev_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT r.review_id, r.question_id, r.source_node_id, r.manuscript_title,
                       r.final_verdict, r.revision_requests_json, r.updated_at,
                       n.branch_id, n.family_id, n.retained_snapshot_abs_path, n.worktree_abs_path
                FROM review_queue r
                LEFT JOIN lineage_nodes n ON n.node_id = r.source_node_id
                WHERE r.review_status = 'CLOSED_REVISE'
                  AND r.non_blocking = 0
                ORDER BY r.updated_at DESC
                """
            ).fetchall()
        ]
    else:
        fam_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM method_families WHERE question_id = ? ORDER BY family_id",
                (qf,),
            ).fetchall()
        ]
        all_nodes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT node_id, question_id, branch_id, family_id, parent_node_id, generation,
                       spec_revision, node_status, COALESCE(is_revise_leaf, 0) AS is_revise_leaf,
                       worktree_abs_path, retained_snapshot_abs_path,
                       about_md, topics_json, readme_md, headline_summary, packages_json,
                       tree_verified, briefing_sealed_at, evidence_grade, candidate_rel_path, revise_count,
                       inplace_repair_count, last_revision_requests_json, pending_handoff_reason,
                       pressure_tokens, effective_context_window, first_reflection_unlocked,
                       created_at, updated_at
                FROM lineage_nodes
                WHERE question_id = ?
                ORDER BY generation ASC, created_at ASC
                """,
                (qf,),
            ).fetchall()
        ]
        rev_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT r.review_id, r.question_id, r.source_node_id, r.manuscript_title,
                       r.final_verdict, r.revision_requests_json, r.updated_at,
                       n.branch_id, n.family_id, n.retained_snapshot_abs_path, n.worktree_abs_path
                FROM review_queue r
                LEFT JOIN lineage_nodes n ON n.node_id = r.source_node_id
                WHERE r.review_status = 'CLOSED_REVISE'
                  AND r.non_blocking = 0
                  AND r.question_id = ?
                ORDER BY r.updated_at DESC
                """,
                (qf,),
            ).fetchall()
        ]

    reviewed_source_nodes = {
        str(r["source_node_id"])
        for r in conn.execute("SELECT source_node_id FROM review_queue").fetchall()
    }
    return {
        "fam_rows": fam_rows,
        "all_nodes": all_nodes,
        "rev_rows": rev_rows,
        "reviewed_source_nodes": reviewed_source_nodes,
    }


def fetch_closure_gate_raw_data(conn: sqlite3.Connection) -> dict[str, Any]:
    p0 = fetch_active_parse0_row(conn)
    closure = fetch_closure_state_row(conn)
    full_counts, all_l3_counts = fetch_l3_counts_by_question(conn)
    pending_reval = [
        dict(r)
        for r in conn.execute(
            "SELECT queue_id, obs_id, question_id FROM pending_revalidation_queue WHERE status = 'PENDING'"
        ).fetchall()
    ]
    pending_reviews = [
        dict(r)
        for r in conn.execute(
            "SELECT review_id, question_id, review_status FROM review_queue WHERE review_status IN ('STAGE1_TRIAGE', 'STAGE2_BLIND_VERIFY', 'STAGE1_BLIND', 'STAGE2_UNBLIND')"
        ).fetchall()
    ]
    used_handoffs = int(
        conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM lineage_nodes
            WHERE briefing_sealed_at IS NOT NULL
            """
        ).fetchone()["cnt"]
        or 0
    )
    used_official_evals = int(
        conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM observations
            WHERE tier IN ('official','heavy') AND revalidated_from_obs_id IS NULL
            """
        ).fetchone()["cnt"]
        or 0
    )
    used_total_tokens = int(
        conn.execute("SELECT COALESCE(SUM(spent_tokens), 0) AS tok FROM subproblem_runtime_state").fetchone()["tok"]
        or 0
    )
    return {
        "p0": p0,
        "closure": closure,
        "full_counts": full_counts,
        "all_l3_counts": all_l3_counts,
        "pending_reval": pending_reval,
        "pending_reviews": pending_reviews,
        "used_handoffs": used_handoffs,
        "used_official_evals": used_official_evals,
        "used_total_tokens": used_total_tokens,
    }


def fetch_snapshot_queues_and_tables(conn: sqlite3.Connection) -> dict[str, Any]:
    awaiting_triage = [
        dict(r)
        for r in conn.execute(
            """
            SELECT node_id, question_id, branch_id, family_id, evidence_grade, about_md, headline_summary, control_state
            FROM lineage_nodes
            WHERE node_status = 'AWAITING_TRIAGE'
            ORDER BY updated_at ASC
            """
        ).fetchall()
    ]
    active_nodes = [
        dict(r)
        for r in conn.execute(
            """
            SELECT n.node_id, n.question_id, n.branch_id, n.family_id, n.parent_node_id, n.generation, n.branch_kind,
                   n.protection_generations_left, n.branch_budget_nodes_left, n.companion_session_id,
                   n.briefing_sealed_at, n.secondary_donor_node_id, n.node_status, n.control_state,
                   n.control_generation, n.personal_turn_active, n.human_modified, n.artifact_dirty_since_last_obs,
                   n.worktree_abs_path, n.requires_json, n.premise_revoked, n.pressure_tokens,
                   n.effective_context_window, n.spec_revision, n.active_claim_md, n.intra_merge_node_ids_json,
                   n.is_pruned, n.is_revise_leaf, n.is_human_reserve, n.origin_research_node_id,
                   n.revision_round, n.revision_mode, n.first_reflection_unlocked, n.last_revision_requests_json,
                   n.lane_assignment, n.about_md, n.topics_json, n.spawn_guidance_md, n.readme_md, n.headline_summary,
                   n.tree_verified, n.explorer_summary_md, n.pending_handoff_mode, n.pending_handoff_reason, n.updated_at,
                   COALESCE(f.family_status, 'ACTIVE') AS family_status,
                   COALESCE((SELECT l.lead_kind FROM tree_frontier_leads l WHERE l.claimed_by_node_id = n.node_id LIMIT 1), '') AS claimed_lead_kind,
                   COALESCE((SELECT l.target_review_id FROM tree_frontier_leads l WHERE l.claimed_by_node_id = n.node_id LIMIT 1), '') AS target_review_id
            FROM lineage_nodes n
            LEFT JOIN method_families f ON f.family_id = n.family_id
            WHERE n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
            ORDER BY n.created_at ASC
            """
        ).fetchall()
    ]
    node_micro_repos: dict[str, str] = {}
    for br in conn.execute(
        """
        SELECT node_id, about_md, topics_json, spawn_guidance_md, readme_md,
               headline_summary, tree_verified, created_at
        FROM lineage_nodes
        WHERE COALESCE(readme_md, '') != ''
        ORDER BY created_at ASC
        """
    ).fetchall():
        bnid = str(br["node_id"])
        topics = ", ".join(str(t) for t in json.loads(br["topics_json"] or "[]"))
        node_micro_repos[bnid] = "\n\n".join(
            [
                f"#### About\n{br['about_md'] or ''}",
                f"#### Topics\n{topics or '（无）'}",
                f"#### Spawn Guidance\n{br['spawn_guidance_md'] or ''}",
                f"#### README\n{br['readme_md'] or ''}",
                f"#### Headline / Tree-Verified\n{br['headline_summary'] or ''} / {int(br['tree_verified'] or 0)}",
            ]
        )

    blind_reviews = [
        dict(r)
        for r in conn.execute(
            """
            SELECT review_id, question_id, source_node_id, source_type, review_status, proposer_session_id
            FROM review_queue
            WHERE review_status IN ('STAGE1_TRIAGE', 'STAGE2_BLIND_VERIFY', 'STAGE1_BLIND', 'STAGE2_UNBLIND')
            ORDER BY created_at ASC
            """
        ).fetchall()
    ]
    pending_surveys = [
        dict(r)
        for r in conn.execute(
            "SELECT req_id, question_id, node_id, topic_query, reason FROM survey_requests WHERE status = 'PENDING' ORDER BY created_at ASC"
        ).fetchall()
    ]
    open_works = [
        dict(r)
        for r in conn.execute(
            "SELECT ticket_id, question_id, ticket_type, instrument_id, payload_json, updated_at FROM works_engineering_queue WHERE status = 'OPEN' ORDER BY created_at ASC"
        ).fetchall()
    ]
    pending_reval = [
        dict(r)
        for r in conn.execute(
            "SELECT queue_id, obs_id, question_id, target_instrument_id, target_version, updated_at FROM pending_revalidation_queue WHERE status = 'PENDING' ORDER BY created_at ASC"
        ).fetchall()
    ]
    unhealthy_instruments = [
        dict(r)
        for r in conn.execute(
            "SELECT instrument_id, version, question_id, instrument_role, consecutive_error_count, updated_at FROM instruments WHERE is_active = 1 AND health_status = 'UNHEALTHY'"
        ).fetchall()
    ]
    active_instruments = [
        dict(r)
        for r in conn.execute(
            """
            SELECT instrument_id, version, question_id, instrument_role,
                   artifact_schema, health_status, default_spec_json, updated_at
            FROM instruments
            WHERE is_active = 1
            ORDER BY instrument_id, version
            """
        ).fetchall()
    ]
    ambiguous_alerts = [
        dict(r)
        for r in conn.execute(
            "SELECT alert_id, stage, notes, created_at FROM compliance_alerts WHERE status = 'ALERT_AMBIGUOUS_SPEC' ORDER BY created_at DESC LIMIT 10"
        ).fetchall()
    ]
    external_lit_count = int(conn.execute("SELECT COUNT(*) AS cnt FROM external_literature_cards").fetchone()["cnt"] or 0)
    latest_hb_row = conn.execute(
        """
        SELECT alert_id, stage, status, blocking_questions_json, notes, created_at
        FROM compliance_alerts
        WHERE stage = 'STAGE2_HEARTBEAT'
        ORDER BY created_at DESC LIMIT 1
        """
    ).fetchone()
    return {
        "awaiting_triage": awaiting_triage,
        "active_nodes": active_nodes,
        "node_micro_repos": node_micro_repos,
        "blind_reviews": blind_reviews,
        "pending_surveys": pending_surveys,
        "open_works": open_works,
        "pending_reval": pending_reval,
        "unhealthy_instruments": unhealthy_instruments,
        "active_instruments": active_instruments,
        "ambiguous_alerts": ambiguous_alerts,
        "external_lit_count": external_lit_count,
        "latest_hb_row": dict(latest_hb_row) if latest_hb_row is not None else None,
    }


def fetch_parse0_subquestions_and_order(conn: sqlite3.Connection) -> tuple[list[str], list[str]]:
    row = conn.execute("SELECT subquestions_json, question_order_json FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    req_qs = json.loads(row["subquestions_json"]) if row else ["Q1"]
    q_order = json.loads(row["question_order_json"]) if row else []
    return req_qs, q_order
