"""脉冲研讨会硬账本三大件与多游标树参会代表席收集模块（从 wave_engine.py 拆出）。"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..mcp_core_helpers import load_runtime_config
from .operator_policy import active_arrangements, effective_policy
from .snapshot_queries import fetch_streetlight_warning_questions

def build_wave_hard_ledger(conn: sqlite3.Connection, question_id: str) -> dict[str, Any]:
    """第 1 拍：纯 Python/SQL 拉取铁面《本波硬账本》三大件（未过盲审宣称零权重）。"""
    qid = str(question_id)
    qrow = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
    p0 = conn.execute("SELECT goal_and_completion_md FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    active_rev = int(qrow["active_spec_revision"] or 0) if qrow else 0
    cfg = load_runtime_config()
    q_pol = effective_policy(active_arrangements(conn), question_id=qid, base=dict(qrow) if qrow else None)
    max_slots = int(q_pol.get("max_active_branches") or (qrow["max_active_branches"] if qrow else 0) or cfg.get("max_active_branches_per_question", 4))
    completed_waves = int(qrow["completed_waves"] or 0) if qrow else 0

    l3_rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT entry_id, l3_entry_kind, goal_coverage, publish_tier, entry_tier, parent_entry_id,
                   superseded_by_entry_id, verified_spec_revision, title, created_at,
                   author_family_id, author_node_id, exact_verified_scope_md, rigor_score, novelty_score,
                   significance_score, overall_score, capsule_dir_abs_path
            FROM internal_research_ledger
            WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
            ORDER BY created_at DESC, entry_id DESC
            """,
            (qid,),
        ).fetchall()
    ]
    core_l3_rows = [
        r
        for r in l3_rows
        if str(r.get("entry_tier") or "CORE") == "CORE"
        and not str(r.get("superseded_by_entry_id") or "").strip()
        and str(r.get("publish_tier") or "") != "MARGINAL_NOTE"
    ]
    marginal_l3_rows = [
        r for r in l3_rows if str(r.get("entry_tier") or "") == "ADDENDUM" or str(r.get("publish_tier") or "") == "MARGINAL_NOTE"
    ]

    l2_rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT entry_id, l2_category, title, author_family_id, exact_refuted_scope_md, created_at
            FROM internal_research_ledger
            WHERE question_id = ? AND ledger_type = 'L2_FAILURE_RECORD' AND is_active = 1
            ORDER BY created_at DESC
            """,
            (qid,),
        ).fetchall()
    ]
    open_gaps = [
        dict(r)
        for r in conn.execute(
            """
            SELECT gap_id, blocked_node_id, origin_review_id, created_by_source, formal_statement_md, created_at
            FROM open_lemma_gaps
            WHERE question_id = ? AND status = 'OPEN' AND gap_tier = 'LOAD_BEARING'
            ORDER BY created_at ASC
            """,
            (qid,),
        ).fetchall()
    ]
    instruments = [
        dict(r)
        for r in conn.execute(
            "SELECT instrument_id, version, instrument_role, health_status FROM instruments WHERE is_active = 1 AND (question_id = ? OR question_id = 'ALL')",
            (qid,),
        ).fetchall()
    ]

    # 三大件之二：《方法树全景矩阵与槽位账本》
    fam_rows = conn.execute(
        "SELECT * FROM method_families WHERE question_id = ? ORDER BY family_status ASC, created_at ASC",
        (qid,),
    ).fetchall()
    family_matrix: list[dict[str, Any]] = []
    total_allocated_slots = 0
    for f in fam_rows:
        fid = str(f["family_id"])
        fstatus = str(f["family_status"] or "ACTIVE")
        sq = int(f["slot_quota"] or 0) if fstatus == "ACTIVE" else 0
        total_allocated_slots += sq
        in_flight = int(
            conn.execute(
                """
                SELECT COUNT(*) AS c FROM lineage_nodes
                WHERE question_id = ? AND family_id = ?
                  AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
                  AND control_state NOT IN ('HIBERNATED', 'DRAIN_AFTER_TURN')
                """,
                (qid, fid),
            ).fetchone()["c"]
            or 0
        )
        open_leads = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM tree_frontier_leads WHERE question_id = ? AND family_id = ? AND status = 'OPEN'",
                (qid, fid),
            ).fetchone()["c"]
            or 0
        )
        sealed_cnt = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM lineage_nodes WHERE question_id = ? AND family_id = ? AND briefing_sealed_at IS NOT NULL",
                (qid, fid),
            ).fetchone()["c"]
            or 0
        )
        prot = int(f["protection_waves_left"] or 0)
        is_initial_unsealed = fstatus == "ACTIVE" and sealed_cnt == 0
        is_fallow = fstatus == "ACTIVE" and sq == 0
        latest_node = conn.execute(
            """
            SELECT node_id, generation, mechanism_summary, evidence_grade
            FROM lineage_nodes
            WHERE question_id = ? AND family_id = ?
            ORDER BY generation DESC, created_at DESC LIMIT 1
            """,
            (qid, fid),
        ).fetchone()
        family_matrix.append(
            {
                "family_id": fid,
                "family_status": fstatus,
                "is_fallow": is_fallow,
                "mechanism_signature": str(f["mechanism_signature"] or ""),
                "declared_mechanism_signature_md": str(f["declared_mechanism_signature_md"] or f["mechanism_signature"] or ""),
                "latest_observed_mechanism_summary": str(latest_node["mechanism_summary"] or "") if latest_node else "",
                "latest_generation": int(latest_node["generation"] or 0) if latest_node else 0,
                "orthogonal_contrast": str(f["orthogonal_contrast"] or ""),
                "slot_quota": sq,
                "in_flight_shovels": in_flight,
                "open_frontier_leads_count": open_leads,
                "sealed_nodes_count": sealed_cnt,
                "protection_waves_left": prot,
                "is_initial_unsealed_protected": is_initial_unsealed,
                "status_label": "休耕待命(slot=0)" if is_fallow else ("初代在研（保护期）" if is_initial_unsealed else ("保护期活跃" if prot > 0 and fstatus == "ACTIVE" else fstatus)),
                "core_l3_count": sum(1 for r in core_l3_rows if str(r.get("author_family_id") or "") == fid),
                "addendum_l3_count": sum(1 for r in marginal_l3_rows if str(r.get("author_family_id") or "") == fid),
                "l2_count": sum(1 for r in l2_rows if str(r.get("author_family_id") or "") == fid),
                "donor_node_ids": json.loads(f["donor_node_ids_json"] or "[]"),
                "latest_tree_mandate_md": str(f["latest_tree_mandate_md"] or ""),
            }
        )

    active_branches = [
        dict(r)
        for r in conn.execute(
            """
            SELECT branch_id, family_id, branch_kind, MAX(generation) AS latest_gen,
                   MIN(protection_generations_left) AS protection_left
            FROM lineage_nodes
            WHERE question_id = ?
              AND node_status IN ('EXPLORING','ACTIVE_REVISING','AWAITING_TRIAGE','PENDING_REVIEW')
              AND control_state NOT IN ('HIBERNATED','DRAIN_AFTER_TURN')
              AND COALESCE(is_pruned, 0) = 0
            GROUP BY branch_id
            """,
            (qid,),
        ).fetchall()
    ]

    # 三大件之三：《实质增量与饱和信号灯》（排除 MARGINAL_NOTE）
    last_two_confs = conn.execute(
        """
        SELECT conference_id, wave_no, created_at, completed_at
        FROM wave_conferences
        WHERE question_id = ? AND status = 'COMPLETED'
        ORDER BY completed_at DESC, wave_no DESC
        LIMIT 2
        """,
        (qid,),
    ).fetchall()
    recent_2_waves_core_l3_delta: int | None = None
    saturation_candidate = False
    if len(last_two_confs) >= 2:
        cutoff = str(last_two_confs[1]["completed_at"] or last_two_confs[1]["created_at"] or "")
        recent_2_waves_core_l3_delta = int(
            conn.execute(
                """
                SELECT COUNT(*) AS c FROM internal_research_ledger
                WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
                  AND COALESCE(publish_tier, '') != 'MARGINAL_NOTE'
                  AND created_at >= ?
                """,
                (qid, cutoff),
            ).fetchone()["c"]
            or 0
        )
        saturation_candidate = recent_2_waves_core_l3_delta == 0
    streetlight_flag = "STREETLIGHT_WARNING" if qid in fetch_streetlight_warning_questions(conn) else None

    # v0.3.4 极简三卡补充：Card 1 判别器直测报告 + Card 2 52% UNTESTED 科学赌注与未引用外藏 [R###] 种子池
    disc_reports = [
        {
            "ticket_id": str(dr["ticket_id"]),
            "instrument_id": dr["instrument_id"],
            "report": json.loads(dr["discriminator_eval_report_json"] or "{}"),
            "updated_at": str(dr["updated_at"]),
        }
        for dr in conn.execute(
            """
            SELECT ticket_id, instrument_id, discriminator_eval_report_json, updated_at
            FROM works_engineering_queue
            WHERE question_id = ? AND ticket_type = 'DISCRIMINATOR' AND discriminator_eval_report_json IS NOT NULL
            ORDER BY updated_at DESC LIMIT 4
            """,
            (qid,),
        ).fetchall()
    ]

    untested_bets: list[dict[str, Any]] = []
    for brow in conn.execute(
        "SELECT node_id, family_id, holiday_bet_json FROM lineage_nodes WHERE question_id = ? AND holiday_bet_json != '{}' ORDER BY created_at DESC LIMIT 30",
        (qid,),
    ).fetchall():
        try:
            bobj = json.loads(brow["holiday_bet_json"] or "{}")
        except Exception:
            bobj = {}
        if isinstance(bobj, dict) and bobj.get("testable_hypothesis_md") and str(bobj.get("outcome") or "UNTESTED") == "UNTESTED":
            untested_bets.append(
                {
                    "node_id": str(brow["node_id"]),
                    "family_id": brow["family_id"],
                    "hypothesis_preview": str(bobj.get("testable_hypothesis_md") or "")[:200],
                }
            )

    cited_ext_set = {
        str(er["target_id"])
        for er in conn.execute(
            "SELECT DISTINCT target_id FROM epistemic_edges WHERE target_id LIKE 'R%'"
        ).fetchall()
    }
    unused_external_refs = [
        {
            "ref_id": str(xr["ref_id"]),
            "title": str(xr["title"])[:100],
            "support_scope": str(xr["support_scope"]),
        }
        for xr in conn.execute(
            "SELECT ref_id, title, support_scope FROM external_literature_cards WHERE question_id = ? OR question_id = 'ALL' ORDER BY ref_id ASC",
            (qid,),
        ).fetchall()
        if str(xr["ref_id"]) not in cited_ext_set
    ][:8]

    return {
        "question_id": qid,
        "active_spec_revision": active_rev,
        "completed_waves": completed_waves,
        "completed_nodes_since_last_conference": int(qrow["completed_nodes_since_last_conference"] or 0) if qrow else 0,
        "completed_nodes_since_last_l3": int(qrow["completed_nodes_since_last_l3"] or 0) if qrow else 0,
        "spent_tokens": int(qrow["spent_tokens"] or 0) if qrow else 0,
        "question_token_budget": int(qrow["question_token_budget"] or 0) if qrow else 0,
        "max_active_branches": max_slots,
        "total_allocated_slots": total_allocated_slots,
        "free_maneuver_slots": max(0, max_slots - total_allocated_slots),
        # v0.3.4 极简三卡结构（供研讨会主席做路线演化、机制签名核查与算力重配）
        "three_cards": {
            "card1_tree_evolution_and_signatures": {
                "max_slots": max_slots,
                "allocated_slots": total_allocated_slots,
                "free_slots": max(0, max_slots - total_allocated_slots),
                "families": family_matrix,
                "discriminator_direct_evals": disc_reports,
            },
            "card2_untested_seeds_and_external_priors": {
                "untested_holiday_bets": untested_bets[:8],
                "unexplored_external_cards": unused_external_refs,
            },
            "card3_convergence_maturity_summary": {
                "active_spec_revision": active_rev,
                "core_l3_count": len(core_l3_rows),
                "folded_addendum_count": len(marginal_l3_rows),
                "open_load_bearing_gaps_count": len(open_gaps),
                "saturation_candidate": saturation_candidate,
                "streetlight_warning": streetlight_flag,
            },
        },
        "original_completion_card": {
            "goal_and_completion_md": str(p0["goal_and_completion_md"] or "") if p0 else "",
            "active_spec_revision": active_rev,
            "verified_core_l3_count": len(core_l3_rows),
            "verified_core_l3": core_l3_rows,
            "folded_marginal_note_count": len(marginal_l3_rows),
            "open_load_bearing_gaps_count": len(open_gaps),
            "open_load_bearing_gaps": open_gaps,
        },
        "family_tree_matrix": family_matrix,
        "increment_and_saturation_signals": {
            "completed_waves": completed_waves,
            "recent_2_waves_core_l3_delta": recent_2_waves_core_l3_delta,
            "saturation_candidate": saturation_candidate,
            "saturation_signal": "SATURATION_CANDIDATE" if saturation_candidate else None,
            "streetlight_warning": streetlight_flag,
        },
        # 兼容既有读取键
        "active_branches": active_branches,
        "verified_l3_count": len(core_l3_rows),
        "verified_l3": core_l3_rows,
        "marginal_l3_count": len(marginal_l3_rows),
        "streetlight_warning": streetlight_flag,
        "refuted_l2_count": len(l2_rows),
        "refuted_l2": l2_rows,
        "open_lemma_gaps": open_gaps,
        "active_instruments": instruments,
    }


def _collect_sealed_conference_participants(conn: sqlite3.Connection, question_id: str) -> list[dict[str, Any]]:
    """收集各活跃学派树最前线已封存未剪枝末端代表席（v0.3.3）：
    - 仅纳入活跃学派树（`method_families.family_status = 'ACTIVE'`）节点；
    - 剔除已剪枝（`is_pruned = 1`）与陈年死枝（须 `briefing_sealed_at > 上次已完成研讨会时间` 且下方无更新已封存未剪枝子代）；
    - 慢铲子兜底：若活跃树有在途慢铲子，其紧邻已封存未剪枝父节点也纳入代表席（标 `slow_branch_snapshot=True`）；
    - 初代在研无任何已封存节点的新树自动免派代表。
    """
    qid = str(question_id)
    last_conf = conn.execute(
        """
        SELECT created_at, completed_at FROM wave_conferences
        WHERE question_id = ? AND status = 'COMPLETED'
        ORDER BY COALESCE(completed_at, created_at) DESC LIMIT 1
        """,
        (qid,),
    ).fetchone()
    last_conf_at = str((last_conf["completed_at"] or last_conf["created_at"] or "") if last_conf else "")

    active_families = {
        str(r["family_id"])
        for r in conn.execute(
            "SELECT family_id FROM method_families WHERE question_id = ? AND family_status = 'ACTIVE'",
            (qid,),
        ).fetchall()
    }
    if not active_families:
        # 兜底兼容：老单测未写入 method_families 时直接按非休眠节点收集
        active_families = {
            str(r["family_id"])
            for r in conn.execute(
                "SELECT DISTINCT family_id FROM lineage_nodes WHERE question_id = ? AND COALESCE(family_id, '') != ''",
                (qid,),
            ).fetchall()
        }

    # 1) 本波新封存的最前线未剪枝叶子
    tip_rows = conn.execute(
        """
        SELECT n.node_id, n.branch_id, n.family_id, n.generation, n.branch_kind, n.companion_session_id,
               n.briefing_sealed_at, n.mechanism_summary, n.evidence_grade, n.column_a_facts_md, n.bound_obs_ids_json
        FROM lineage_nodes n
        WHERE n.question_id = ?
          AND n.briefing_sealed_at IS NOT NULL
          AND COALESCE(n.is_pruned, 0) = 0
          AND n.control_state NOT IN ('HIBERNATED')
          AND (? = '' OR n.briefing_sealed_at > ?)
          AND NOT EXISTS (
              SELECT 1 FROM lineage_nodes c
              WHERE c.parent_node_id = n.node_id
                AND c.briefing_sealed_at IS NOT NULL
                AND COALESCE(c.is_pruned, 0) = 0
          )
        ORDER BY n.family_id, n.briefing_sealed_at DESC, n.node_id
        """,
        (qid, last_conf_at, last_conf_at),
    ).fetchall()

    selected: dict[str, tuple[sqlite3.Row, bool, int | None]] = {}
    for row in tip_rows:
        fid = str(row["family_id"] or "")
        if active_families and fid and fid not in active_families:
            continue
        nid = str(row["node_id"])
        live_child = conn.execute(
            """
            SELECT node_id, generation FROM lineage_nodes
            WHERE parent_node_id = ? AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
            ORDER BY generation DESC LIMIT 1
            """,
            (nid,),
        ).fetchone()
        selected[nid] = (row, bool(live_child), int(live_child["generation"]) if live_child else None)

    # 2) 在途慢铲子兜底：其紧邻已封存未剪枝父节点也作为慢枝快照代表参会
    in_flight_rows = conn.execute(
        """
        SELECT node_id, parent_node_id, family_id, generation
        FROM lineage_nodes
        WHERE question_id = ?
          AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
          AND control_state NOT IN ('HIBERNATED', 'DRAIN_AFTER_TURN')
          AND COALESCE(is_pruned, 0) = 0
          AND parent_node_id IS NOT NULL
        """,
        (qid,),
    ).fetchall()
    for live in in_flight_rows:
        fid = str(live["family_id"] or "")
        if active_families and fid and fid not in active_families:
            continue
        pid = str(live["parent_node_id"] or "")
        if not pid or pid in selected:
            continue
        parent = conn.execute(
            """
            SELECT node_id, branch_id, family_id, generation, branch_kind, companion_session_id,
                   briefing_sealed_at, mechanism_summary, evidence_grade, column_a_facts_md, bound_obs_ids_json
            FROM lineage_nodes
            WHERE node_id = ? AND briefing_sealed_at IS NOT NULL AND COALESCE(is_pruned, 0) = 0
            """,
            (pid,),
        ).fetchone()
        if parent is not None:
            selected[pid] = (parent, True, int(live["generation"] or 1))

    participants: list[dict[str, Any]] = []
    for nid, (sealed, is_slow, in_flight_gen) in selected.items():
        participants.append(
            {
                "branch_id": str(sealed["branch_id"]),
                "node_id": nid,
                "family_id": str(sealed["family_id"] or ""),
                "generation": int(sealed["generation"] or 1),
                "branch_kind": str(sealed["branch_kind"] or "PURE"),
                "companion_session_id": str(sealed["companion_session_id"] or f"gw-comp-{nid}"),
                "mechanism_summary": str(sealed["mechanism_summary"] or ""),
                "column_a_facts_md": str(sealed["column_a_facts_md"] or ""),
                "observations": [
                    dict(row)
                    for row in conn.execute(
                        """
                        SELECT obs_id, obs_status, tracks_json FROM observations
                        WHERE obs_id IN (SELECT value FROM json_each(?)) ORDER BY obs_id
                        """,
                        (sealed["bound_obs_ids_json"] or "[]",),
                    )
                ],
                "evidence_grade": str(sealed["evidence_grade"] or "NONE"),
                "slow_branch_snapshot": bool(is_slow),
                "in_flight_generation": in_flight_gen,
            }
        )
    return participants


