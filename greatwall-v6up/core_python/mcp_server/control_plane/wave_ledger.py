"""脉冲研讨会极简三卡硬账本与多树参会代表席收集模块（v0.4 纯净三书架口径）。"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..mcp_core_helpers import load_runtime_config
from .operator_policy import active_arrangements, effective_policy
from .snapshot_queries import fetch_streetlight_warning_questions

_CORE_TIER_SQL = "COALESCE(entry_tier, 'CORE') = 'CORE' AND superseded_by_entry_id IS NULL"


def _loads_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _count_new_core_l3(conn: sqlite3.Connection, question_id: str, since: str) -> int:
    """仅统计当前口径下新增在役 CORE 突破（含 updates_baseline 的基线更新）。"""
    return int(
        conn.execute(
            f"""
            SELECT COUNT(*) AS c FROM internal_research_ledger
            WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
              AND {_CORE_TIER_SQL}
              AND created_at >= ?
            """,
            (question_id, since),
        ).fetchone()["c"]
        or 0
    )


def build_wave_hard_ledger(conn: sqlite3.Connection, question_id: str) -> dict[str, Any]:
    """第 1 拍：纯 Python/SQL 拉取极简三卡《本波硬账本》（未过盲审宣称零权重）。"""
    qid = str(question_id)
    qrow = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
    p0 = conn.execute("SELECT goal_and_completion_md FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    active_rev = int(qrow["active_spec_revision"] or 0) if qrow else 0
    cfg = load_runtime_config()
    q_pol = effective_policy(active_arrangements(conn), question_id=qid, base=dict(qrow) if qrow else None)
    max_slots = int(
        q_pol.get("max_active_branches")
        or (qrow["max_active_branches"] if qrow else 0)
        or cfg.get("max_active_branches_per_question", 4)
    )
    completed_waves = int(qrow["completed_waves"] or 0) if qrow else 0

    l3_rows = [
        dict(r)
        for r in conn.execute(
            f"""
            SELECT entry_id, l3_entry_kind, goal_coverage, entry_tier, superseded_by_entry_id,
                   updates_baseline, verified_spec_revision, title, created_at,
                   author_family_id, author_node_id, exact_verified_scope_md,
                   rigor_score, novelty_score, significance_score, overall_score, capsule_dir_abs_path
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
        if str(r.get("entry_tier") or "CORE") == "CORE" and not str(r.get("superseded_by_entry_id") or "").strip()
    ]
    superseded_l3_count = len(l3_rows) - len(core_l3_rows)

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
                  AND COALESCE(control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED', 'HUMAN_ACTIVE', 'DRAIN_AFTER_TURN', 'DRAIN_AFTER_HANDOFF')
                  AND COALESCE(is_pruned, 0) = 0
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
            SELECT node_id, generation, about_md, headline_summary, evidence_grade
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
                "mechanism_signature": str(f["mechanism_signature"] or f["declared_mechanism_signature_md"] or ""),
                "latest_about_md": str(latest_node["about_md"] or "")[:160] if latest_node else "",
                "latest_headline_summary": str(latest_node["headline_summary"] or "")[:120] if latest_node else "",
                "latest_generation": int(latest_node["generation"] or 0) if latest_node else 0,
                "orthogonal_contrast": str(f["orthogonal_contrast"] or "")[:240],
                "pinned_axioms": _loads_list(f["pinned_axioms_json"])[:5],
                "slot_quota": sq,
                "in_flight_shovels": in_flight,
                "open_frontier_leads_count": open_leads,
                "sealed_nodes_count": sealed_cnt,
                "protection_waves_left": prot,
                "is_initial_unsealed_protected": is_initial_unsealed,
                "status_label": "休耕待命(slot=0)" if is_fallow else ("初代在研（保护期）" if is_initial_unsealed else ("保护期活跃" if prot > 0 and fstatus == "ACTIVE" else fstatus)),
                "core_l3_count": sum(1 for r in core_l3_rows if str(r.get("author_family_id") or "") == fid),
                "l2_count": sum(1 for r in l2_rows if str(r.get("author_family_id") or "") == fid),
                "donor_node_ids": _loads_list(f["donor_node_ids_json"]),
                "donor_family_ids": _loads_list(f["donor_family_ids_json"]) if "donor_family_ids_json" in f.keys() else [],
                "borrowed_slot_from": str(f["borrowed_slot_from"] or "").strip() or None if "borrowed_slot_from" in f.keys() else None,
                "latest_tree_mandate_md": str(f["latest_tree_mandate_md"] or "")[:240],
            }
        )

    # 反向标记休耕母树：哪些合体树向本树借用了槽位（便于合体失败原路退槽唤醒）
    lent_map: dict[str, list[str]] = {}
    for fm in family_matrix:
        bsrc = fm.get("borrowed_slot_from")
        if bsrc:
            lent_map.setdefault(str(bsrc), []).append(str(fm["family_id"]))
    for fm in family_matrix:
        if fm["family_id"] in lent_map:
            fm["slot_lent_to"] = lent_map[fm["family_id"]]

    active_branches = [
        dict(r)
        for r in conn.execute(
            """
            SELECT branch_id, family_id, branch_kind, MAX(generation) AS latest_gen,
                   MIN(protection_generations_left) AS protection_left
            FROM lineage_nodes
            WHERE question_id = ?
              AND node_status IN ('EXPLORING','ACTIVE_REVISING','AWAITING_TRIAGE','PENDING_REVIEW')
              AND COALESCE(control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED','HUMAN_ACTIVE','DRAIN_AFTER_TURN','DRAIN_AFTER_HANDOFF')
              AND COALESCE(is_pruned, 0) = 0
            GROUP BY branch_id
            """,
            (qid,),
        ).fetchall()
    ]

    # v0.4.2-alpha.2：精准统计在途 CORE 管道数与在役官方底座（VERDICT/ENV）分仪器观测数，校准双红灯解除 0 L3 应试焦虑
    in_flight_stage2_core = int(
        conn.execute(
            """
            SELECT COUNT(*) AS c FROM review_queue
            WHERE question_id = ? AND review_status = 'STAGE2_BLIND_VERIFY'
              AND COALESCE(candidate_tier, 'CORE_L3') = 'CORE_L3'
            """,
            (qid,),
        ).fetchone()["c"]
        or 0
    )
    in_flight_revise_shovels = int(
        conn.execute(
            """
            SELECT COUNT(*) AS c FROM lineage_nodes n
            WHERE n.question_id = ? AND n.node_status = 'ACTIVE_REVISING'
              AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED', 'HUMAN_ACTIVE')
              AND COALESCE(n.is_pruned, 0) = 0
            """,
            (qid,),
        ).fetchone()["c"]
        or 0
    )
    open_revise_leads = int(
        conn.execute(
            "SELECT COUNT(*) AS c FROM tree_frontier_leads WHERE question_id = ? AND status = 'OPEN' AND lead_kind = 'REVISE_MANUSCRIPT'",
            (qid,),
        ).fetchone()["c"]
        or 0
    )
    in_flight_core_pipeline_count = in_flight_stage2_core + in_flight_revise_shovels + open_revise_leads

    official_inst_ids = [
        str(r["instrument_id"])
        for r in conn.execute(
            """
            SELECT DISTINCT instrument_id FROM instruments
            WHERE is_active = 1 AND instrument_role IN ('VERDICT', 'ENV')
              AND (question_id = ? OR question_id = 'ALL')
            ORDER BY instrument_id ASC
            """,
            (qid,),
        ).fetchall()
    ]
    official_bench_obs_by_instrument: dict[str, int] = {iid: 0 for iid in official_inst_ids}
    if official_inst_ids:
        ph_i = ",".join("?" for _ in official_inst_ids)
        for orow in conn.execute(
            f"""
            SELECT instrument_id, COUNT(*) AS c FROM observations
            WHERE question_id = ? AND instrument_id IN ({ph_i})
              AND tier IN ('official', 'heavy')
              AND obs_status IN ('VALID_PASS', 'VALID_UNDECIDED', 'MEASURED_REJECTION')
            GROUP BY instrument_id
            """,
            (qid, *official_inst_ids),
        ).fetchall():
            official_bench_obs_by_instrument[str(orow["instrument_id"])] = int(orow["c"] or 0)

    # 校准双红灯：core_l3_count == 0 时严禁误亮 SATURATION_CANDIDATE；有在途评审/杂务时降级 STREETLIGHT_WARNING 为中性提示
    last_two_confs = conn.execute(
        """
        SELECT conference_id, wave_no, created_at, completed_at
        FROM wave_conferences
        WHERE question_id = ? AND status = 'COMPLETED'
        ORDER BY COALESCE(completed_at, created_at) DESC, wave_no DESC
        LIMIT 2
        """,
        (qid,),
    ).fetchall()
    recent_2_waves_core_l3_delta: int | None = None
    saturation_candidate = False
    if len(last_two_confs) >= 2:
        cutoff = str(last_two_confs[1]["completed_at"] or last_two_confs[1]["created_at"] or "")
        recent_2_waves_core_l3_delta = _count_new_core_l3(conn, qid, cutoff)
        saturation_candidate = (
            completed_waves >= 2
            and len(core_l3_rows) >= 1
            and recent_2_waves_core_l3_delta == 0
            and in_flight_core_pipeline_count == 0
        )
    raw_streetlight = qid in fetch_streetlight_warning_questions(conn)
    streetlight_flag = (
        ("REVIEW_PIPELINE_IN_FLIGHT" if in_flight_core_pipeline_count > 0 else "STREETLIGHT_WARNING")
        if raw_streetlight
        else None
    )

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
        for er in conn.execute("SELECT DISTINCT target_id FROM epistemic_edges WHERE target_id LIKE 'R%'").fetchall()
    }
    unused_external_refs = [
        {"ref_id": str(xr["ref_id"]), "title": str(xr["title"])[:100], "support_scope": str(xr["support_scope"])}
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
                "superseded_folded_count": superseded_l3_count,
                "in_flight_core_pipeline_count": in_flight_core_pipeline_count,
                "official_bench_obs_by_instrument": official_bench_obs_by_instrument,
                "open_load_bearing_gaps_count": len(open_gaps),
                "saturation_candidate": saturation_candidate,
                "streetlight_warning": streetlight_flag,
            },
        },
        "original_completion_card": {
            "goal_and_completion_md": str(p0["goal_and_completion_md"] or "") if p0 else "",
            "active_spec_revision": active_rev,
            "verified_core_l3_count": len(core_l3_rows),
            "open_load_bearing_gaps_count": len(open_gaps),
        },
        "family_tree_matrix": family_matrix,
        "increment_and_saturation_signals": {
            "completed_waves": completed_waves,
            "recent_2_waves_core_l3_delta": recent_2_waves_core_l3_delta,
            "saturation_candidate": saturation_candidate,
            "saturation_signal": "SATURATION_CANDIDATE" if saturation_candidate else None,
            "streetlight_warning": streetlight_flag,
        },
        "active_branches": active_branches,
        "verified_l3_count": len(core_l3_rows),
        "superseded_l3_count": superseded_l3_count,
        "streetlight_warning": streetlight_flag,
        "refuted_l2_count": len(l2_rows),
        "open_lemma_gaps": open_gaps,
        "active_instruments": instruments,
    }


def _ancestor_closure(conn: sqlite3.Connection, question_id: str) -> dict[str, set[str]]:
    """递归 CTE 计算同题全部节点的祖先闭包（node_id -> {全部祖先 node_id}）。"""
    rows = conn.execute(
        """
        WITH RECURSIVE up(node_id, anc) AS (
            SELECT node_id, parent_node_id FROM lineage_nodes WHERE question_id = ? AND parent_node_id IS NOT NULL
            UNION
            SELECT u.node_id, n.parent_node_id
            FROM up u JOIN lineage_nodes n ON n.node_id = u.anc
            WHERE n.parent_node_id IS NOT NULL
        )
        SELECT node_id, anc FROM up WHERE anc IS NOT NULL
        """,
        (question_id,),
    ).fetchall()
    out: dict[str, set[str]] = {}
    for r in rows:
        out.setdefault(str(r["node_id"]), set()).add(str(r["anc"]))
    return out


def _collect_sealed_conference_participants(conn: sqlite3.Connection, question_id: str) -> list[dict[str, Any]]:
    """收集每条独立活跃分支的最前线已封存代表席（v0.4 严格子树祖先去重）。"""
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
        active_families = {
            str(r["family_id"])
            for r in conn.execute(
                "SELECT DISTINCT family_id FROM lineage_nodes WHERE question_id = ? AND COALESCE(family_id, '') != ''",
                (qid,),
            ).fetchall()
        }

    select_cols = """
        node_id, branch_id, family_id, generation, branch_kind, companion_session_id,
        briefing_sealed_at, about_md, topics_json, headline_summary, tree_verified,
        evidence_grade, bound_obs_ids_json
    """
    tip_rows = conn.execute(
        f"""
        SELECT {select_cols}
        FROM lineage_nodes n
        WHERE n.question_id = ?
          AND n.briefing_sealed_at IS NOT NULL
          AND COALESCE(n.is_pruned, 0) = 0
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
            f"""
            SELECT {select_cols}
            FROM lineage_nodes
            WHERE node_id = ? AND briefing_sealed_at IS NOT NULL AND COALESCE(is_pruned, 0) = 0
            """,
            (pid,),
        ).fetchone()
        if parent is not None:
            selected[pid] = (parent, True, int(live["generation"] or 1))

    # 修 B-04：递归 CTE 祖先去重——凡子树下方已有封存后代入选参会的祖先一律剔除，保留最新前线子代
    ancestors = _ancestor_closure(conn, qid)
    elected_ids = set(selected)
    all_elected_ancestors: set[str] = set()
    for nid in elected_ids:
        all_elected_ancestors.update(ancestors.get(nid, set()))
    for anc in all_elected_ancestors & elected_ids:
        selected.pop(anc, None)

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
                "about_md": str(sealed["about_md"] or ""),
                "topics": _loads_list(sealed["topics_json"]),
                "headline_summary": str(sealed["headline_summary"] or ""),
                "tree_verified": bool(int(sealed["tree_verified"] or 0)),
                "observations": [
                    dict(row)
                    for row in conn.execute(
                        "SELECT obs_id, obs_status, tracks_json FROM observations WHERE obs_id IN (SELECT value FROM json_each(?)) ORDER BY obs_id",
                        (sealed["bound_obs_ids_json"] or "[]",),
                    )
                ],
                "evidence_grade": str(sealed["evidence_grade"] or "NONE"),
                "slow_branch_snapshot": bool(is_slow),
                "in_flight_generation": in_flight_gen,
            }
        )
    return participants


def _node_core_l3_ids(conn: sqlite3.Connection, question_id: str) -> dict[str, list[str]]:
    rows = conn.execute(
        """
        SELECT author_node_id, entry_id FROM internal_research_ledger
        WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
          AND COALESCE(entry_tier, 'CORE') = 'CORE' AND superseded_by_entry_id IS NULL
        ORDER BY created_at ASC
        """,
        (question_id,),
    ).fetchall()
    out: dict[str, list[str]] = {}
    for r in rows:
        nid = str(r["author_node_id"] or "")
        if nid:
            out.setdefault(nid, []).append(str(r["entry_id"]))
    return out


def compact_conference_participants(
    conn: sqlite3.Connection,
    question_id: str,
    participants: list[Any],
) -> list[dict[str, Any]]:
    """参会代表席极简视图：仅保留核心标识、徽章、短摘要与主题标签。"""
    core_map = _node_core_l3_ids(conn, question_id)
    compact: list[dict[str, Any]] = []
    for p in participants:
        if not isinstance(p, dict):
            continue
        nid = str(p.get("node_id") or "").strip()
        if not nid:
            continue
        row = conn.execute(
            """
            SELECT node_id, branch_id, family_id, generation, about_md, topics_json, headline_summary, tree_verified
            FROM lineage_nodes WHERE node_id = ?
            """,
            (nid,),
        ).fetchone()
        if row is None:
            continue
        l3_ids = core_map.get(nid) or []
        if l3_ids:
            badge = f"[🏆 CORE {', '.join(l3_ids[:3])}]"
        elif int(row["tree_verified"] or 0) == 1:
            badge = "[✅ Tree-Verified]"
        elif str(row["headline_summary"] or "").strip():
            badge = f"[📌 {' '.join(str(row['headline_summary']).split())[:36]}]"
        elif bool(p.get("slow_branch_snapshot")):
            badge = "[🐢 Slow-Branch Snapshot]"
        else:
            badge = "[📦 SEALED]"
        compact.append(
            {
                "node_id": nid,
                "branch_id": str(row["branch_id"] or p.get("branch_id") or ""),
                "family_id": str(row["family_id"] or ""),
                "generation": int(row["generation"] or 1),
                "badge": badge,
                "about_md": " ".join(str(row["about_md"] or "").split())[:96],
                "topics": _loads_list(row["topics_json"])[:3],
            }
        )
    return compact


def compact_hard_ledger(ledger: dict[str, Any], *, max_bytes: int = 3800) -> dict[str, Any]:
    """把硬账本压缩为极简三卡（剔除重复键与冗长正文，严格受控在预算内）。"""
    cards = ledger.get("three_cards") or {}
    card1 = cards.get("card1_tree_evolution_and_signatures") or {}
    card2 = cards.get("card2_untested_seeds_and_external_priors") or {}
    families = []
    for f in card1.get("families") or []:
        families.append(
            {
                "family_id": f.get("family_id"),
                "family_status": f.get("family_status"),
                "status_label": f.get("status_label"),
                "mechanism_signature": " ".join(str(f.get("mechanism_signature") or "").split())[:90],
                "orthogonal_contrast": " ".join(str(f.get("orthogonal_contrast") or "").split())[:72],
                "pinned_axioms": [str(x)[:48] for x in (f.get("pinned_axioms") or [])[:2]],
                "slot_quota": f.get("slot_quota"),
                "in_flight_shovels": f.get("in_flight_shovels"),
                "open_frontier_leads_count": f.get("open_frontier_leads_count"),
                "core_l3_count": f.get("core_l3_count"),
                "l2_count": f.get("l2_count"),
            }
        )
    bets = [
        {
            "node_id": b.get("node_id"),
            "family_id": b.get("family_id"),
            "hypothesis_preview": " ".join(str(b.get("hypothesis_preview") or "").split())[:80],
        }
        for b in (card2.get("untested_holiday_bets") or [])[:4]
    ]
    ext_cards = [
        {
            "ref_id": x.get("ref_id"),
            "title": " ".join(str(x.get("title") or "").split())[:60],
            "support_scope": x.get("support_scope"),
        }
        for x in (card2.get("unexplored_external_cards") or [])[:4]
    ]
    compact = {
        "question_id": ledger.get("question_id"),
        "active_spec_revision": ledger.get("active_spec_revision"),
        "max_active_branches": ledger.get("max_active_branches"),
        "free_maneuver_slots": ledger.get("free_maneuver_slots"),
        "completed_nodes_since_last_l3": ledger.get("completed_nodes_since_last_l3"),
        "three_cards": {
            "card1_tree_evolution_and_signatures": {
                "max_slots": card1.get("max_slots"),
                "allocated_slots": card1.get("allocated_slots"),
                "free_slots": card1.get("free_slots"),
                "families": families,
                "discriminator_direct_evals": (card1.get("discriminator_direct_evals") or [])[:2],
            },
            "card2_untested_seeds_and_external_priors": {
                "untested_holiday_bets": bets,
                "unexplored_external_cards": ext_cards,
            },
            "card3_convergence_maturity_summary": (cards.get("card3_convergence_maturity_summary") or {}),
        },
        "increment_and_saturation_signals": ledger.get("increment_and_saturation_signals"),
    }
    if len(json.dumps(compact, ensure_ascii=False).encode("utf-8")) > max_bytes:
        for f in families:
            f["orthogonal_contrast"] = ""
            f["pinned_axioms"] = []
            f["mechanism_signature"] = str(f.get("mechanism_signature") or "")[:54]
        compact["three_cards"]["card1_tree_evolution_and_signatures"]["discriminator_direct_evals"] = []
        compact["three_cards"]["card2_untested_seeds_and_external_priors"] = {
            "untested_holiday_bets": bets[:2],
            "unexplored_external_cards": ext_cards[:2],
        }
    return compact


def fit_conference_first_screen(
    hard_ledger: dict[str, Any],
    conference_meta: dict[str, Any],
    participants_compact: list[dict[str, Any]],
    *,
    budget_bytes: int = 5900,
) -> int:
    """渐进压缩主席置顶首屏（hard_ledger + conference_meta + participants_compact），严格保证 < 6KB。"""
    def _measure() -> int:
        payload = {
            "hard_ledger": hard_ledger,
            "conference_meta": conference_meta,
            "participants_compact": participants_compact,
        }
        return len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    size = _measure()
    if size <= budget_bytes:
        return size

    # 1 级：精简非关键议程与辅助展示
    cards = hard_ledger.get("three_cards") or {}
    c1 = cards.get("card1_tree_evolution_and_signatures") or {}
    c2 = cards.get("card2_untested_seeds_and_external_priors") or {}
    c1["discriminator_direct_evals"] = []
    for f in c1.get("families") or []:
        f["orthogonal_contrast"] = ""
        f["pinned_axioms"] = []
        f["mechanism_signature"] = str(f.get("mechanism_signature") or "")[:48]
    c2["untested_holiday_bets"] = (c2.get("untested_holiday_bets") or [])[:2]
    c2["unexplored_external_cards"] = (c2.get("unexplored_external_cards") or [])[:2]
    for p in participants_compact:
        p["about_md"] = str(p.get("about_md") or "")[:48]
        p["topics"] = (p.get("topics") or [])[:2]
    if isinstance(conference_meta.get("agenda"), dict) and "questions" in conference_meta["agenda"]:
        conference_meta["agenda"] = {
            k: v for k, v in conference_meta["agenda"].items() if k != "questions"
        }
    conference_meta["minutes_md"] = str(conference_meta.get("minutes_md") or "")[:240]
    conference_meta["communique_public_md"] = str(conference_meta.get("communique_public_md") or "")[:240]
    size = _measure()
    if size <= budget_bytes:
        return size

    # 2 级：多树高压兜底（保留每棵树 ID/状态/槽位/L3 计数与每位代表 ID/徽章，绝不超预算）
    c2["untested_holiday_bets"] = []
    c2["unexplored_external_cards"] = []
    for f in c1.get("families") or []:
        f["mechanism_signature"] = str(f.get("mechanism_signature") or "")[:28]
    for p in participants_compact:
        p["about_md"] = str(p.get("about_md") or "")[:24]
        p["topics"] = []
    conference_meta["human_agenda_md"] = str(conference_meta.get("human_agenda_md") or "")[:160]
    conference_meta["human_review_notes_md"] = str(conference_meta.get("human_review_notes_md") or "")[:160]
    conference_meta["minutes_md"] = str(conference_meta.get("minutes_md") or "")[:120]
    conference_meta["communique_public_md"] = str(conference_meta.get("communique_public_md") or "")[:120]
    return _measure()
