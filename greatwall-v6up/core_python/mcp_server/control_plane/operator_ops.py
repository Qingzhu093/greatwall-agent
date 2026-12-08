"""Single-writer operator actions and physical slot settlement."""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from uuid import uuid4

from ..db_schema import ERR_AUTH, ERR_CONFLICT, ERR_INVALID_INPUT, ERR_LOCKED, ERR_NOT_FOUND, FailClosedError
from ..db_schema import rw_immediate_tx, utc_now_iso
from .effects_outbox import enqueue_runtime_effect
from .node_interventions import _insert_intervention
from .operator_ops_helpers import (
    ACTIVE,
    DRAIN_STATES,
    _active_node,
    _apply_arrangement,
    _archive_family,
    _drain_node,
    _dump,
    _expire_and_settle,
    _finish_exited_slots,
    _id,
    _intervene,
    _pin_note,
    _settle_receipts,
    _supersede_receipts,
    read_receipt,
    recent_receipts,
)
from .operator_policy import active_arrangements, drain_arrangement, effective_policy, epoch_id, load_effective_question_policy


def operator_command(
    conn: sqlite3.Connection, *, operation: str, actor_source: str,
    arrangement: dict | None = None, arrangements: list[dict] | None = None, node_action: dict | None = None,
    handback_id: str | None = None, details: dict | None = None, workspace_root: str = "",
) -> dict[str, Any]:
    op_id = _id("op")
    actor = "chief_direct" if actor_source != "human_ui" else actor_source
    now = utc_now_iso()
    details = details or {}
    summary = str((arrangement or {}).get("summary_md") or details.get("summary_md") or (node_action or {}).get("reason") or operation)
    pending: set[str] = set()
    failed: list[dict] = []
    data: dict[str, Any] = {}
    from .proposals import pending_wave_proposal_target
    from .wave_verdict_actions import prepare_wave_growth

    wave_target = pending_wave_proposal_target(conn, details["proposal_id"]) if operation == "approve_wave_verdict" and details.get("proposal_id") else None
    reconcile_qid: str | None = None
    with prepare_wave_growth(conn, workspace_root, wave_target) as prepared_growth, rw_immediate_tx(conn):
        if operation != "init_or_update_parse0" and not conn.execute("SELECT 1 FROM parse0_contract WHERE contract_id='active'").fetchone():
            raise FailClosedError(ERR_LOCKED, "请先签署 Parse 0，再修改运行安排")
        if handback_id:
            mandate = conn.execute(
                """SELECT * FROM handback_records WHERE handback_id=? AND epoch_id=? AND status='PENDING_CHIEF'
                   AND origin_human_mandate=1 AND origin_human_rpc_id<>''""", (handback_id, epoch_id(conn)),
            ).fetchone()
            if mandate is None:
                raise FailClosedError(ERR_AUTH, "转办授权已失效或已核销")
        if operation == "init_or_update_parse0":
            from .lifecycle_ops import init_parse0_contract
            from .tree_frontier import ensure_parse0_seed_trees
            goal_md = str(details.get("goal_and_completion_md") or "").strip()
            subqs = list(details.get("subquestions") or details.get("question_order") or [])
            if not goal_md or not subqs:
                raise FailClosedError(ERR_INVALID_INPUT, "init_or_update_parse0 必填 details.goal_and_completion_md 与 subquestions")
            raw_seeds = details.get("seed_families")
            seed_list: list[Any] = []
            if isinstance(raw_seeds, list):
                seed_list = list(raw_seeds)
            elif isinstance(raw_seeds, dict):
                for sq, items in raw_seeds.items():
                    if isinstance(items, list):
                        for item in items:
                            if isinstance(item, dict):
                                seed_list.append({"question_id": sq, **item})
                            elif isinstance(item, str) and item.strip():
                                seed_list.append({"question_id": sq, "mechanism_signature": item.strip()})
            p0_res = init_parse0_contract(
                conn,
                goal_and_completion_md=goal_md,
                subquestions=subqs,
                question_goals_by_id=details.get("question_goals_by_id") if isinstance(details.get("question_goals_by_id"), dict) else None,
                shared_inputs_rel_paths=list(details.get("shared_inputs_rel_paths") or []),
                delivery_spec_md=str(details.get("delivery_spec_md") or ""),
                autonomy_mode=str(details.get("autonomy_mode") or "AUTOPILOT"),
                seed_families=seed_list,
                max_revise_per_family=details.get("max_revise_per_family"),
                human_reserve_slots=details.get("human_reserve_slots"),
                model_routing_policy=details.get("model_routing_policy") if isinstance(details.get("model_routing_policy"), dict) else None,
            )
            data.update(p0_res)
            if workspace_root and seed_list:
                data["seed_trees"] = ensure_parse0_seed_trees(conn, workspace_root=workspace_root)
        elif operation == "apply_arrangement":
            patches = (arrangements or []) + ([arrangement] if arrangement else [])
            if not patches:
                raise FailClosedError(ERR_INVALID_INPUT, "缺少运行安排")
            applied = [_apply_arrangement(conn, patch, op_id, actor_source) for patch in patches]
            data.update(applied[-1][0])
            data["arrangements"] = [record for record, _ in applied]
            if node_action:
                pending, failed = _intervene(conn, action=node_action, actor=actor, op_id=op_id)
            explicit = set((node_action or {}).get("node_ids") or [])
            active = active_arrangements(conn)
            for nid in sorted({nid for _, watched in applied for nid in watched} - explicit):
                n = _active_node(conn, nid)
                source, mode = drain_arrangement(active, n["question_id"], nid)
                if mode and source["op_id"] == op_id and n["node_status"] in ACTIVE and n["control_state"] in ("AUTO_RUNNING", *DRAIN_STATES):
                    _supersede_receipts(conn, {nid}, op_id)
                    if _drain_node(conn, n, mode, op_id, actor, arrangement_id=source["arrangement_id"]):
                        pending.add(nid)
        elif operation == "node_intervene":
            pending, failed = _intervene(conn, action=node_action or {}, actor=actor, op_id=op_id)
        elif operation == "revoke_arrangement":
            aid = str(details.get("arrangement_id") or "")
            cur = conn.execute(
                """UPDATE run_arrangements SET status='REVOKED',updated_at=?,resolved_at=?
                   WHERE arrangement_id=? AND epoch_id=? AND status='ACTIVE'""", (now, now, aid, epoch_id(conn)),
            )
            if cur.rowcount != 1:
                raise FailClosedError(ERR_NOT_FOUND, f"没有活动运行安排 {aid}")
            data["arrangement_id"] = aid
        elif operation == "family_manage":
            from .wave_verdict_actions import enqueue_salvage_review
            fid = str(details.get("family_id") or "").strip()
            fam = conn.execute("SELECT * FROM method_families WHERE family_id=?", (fid,)).fetchone()
            if fam is None:
                raise FailClosedError(ERR_NOT_FOUND, f"未知学派树 {fid!r}")
            fmode = str(details.get("mode") or "").strip().lower()
            if fmode == "set_slots":
                sq = details.get("slot_quota")
                if type(sq) is not int or sq < 0:
                    raise FailClosedError(ERR_INVALID_INPUT, "family_manage(set_slots) 须提供 >=0 的整数 slot_quota")
                conn.execute("UPDATE method_families SET slot_quota=? WHERE family_id=?", (sq, fid))
                live_nodes = conn.execute(
                    """SELECT * FROM lineage_nodes
                       WHERE family_id=? AND node_status IN ('EXPLORING','AWAITING_TRIAGE')
                         AND COALESCE(is_revise_leaf, 0) = 0
                         AND control_state NOT IN ('HIBERNATED','DRAIN_AFTER_TURN')
                       ORDER BY created_at DESC""",
                    (fid,),
                ).fetchall()
                drained_ids: list[str] = []
                if len(live_nodes) > sq:
                    for n in live_nodes[: len(live_nodes) - sq]:
                        if _drain_node(conn, n, "FINISH_CURRENT_HANDOFF", op_id, actor):
                            pending.add(str(n["node_id"]))
                        drained_ids.append(str(n["node_id"]))
                if sq > 0:
                    reconcile_qid = str(fam["question_id"])
                data.update({"family_id": fid, "slot_quota": sq, "drained_node_ids": drained_ids})
            elif fmode == "set_mandate":
                mandate_md = str(details.get("mandate_md") or "").strip()
                if not mandate_md:
                    raise FailClosedError(ERR_INVALID_INPUT, "family_manage(set_mandate) 须提供非空 mandate_md")
                conn.execute("UPDATE method_families SET latest_tree_mandate_md=? WHERE family_id=?", (mandate_md[:8000], fid))
                anchor_row = conn.execute(
                    "SELECT node_id FROM lineage_nodes WHERE family_id=? ORDER BY created_at DESC LIMIT 1",
                    (fid,),
                ).fetchone()
                if anchor_row is not None:
                    _insert_intervention(
                        conn, node_id=str(anchor_row["node_id"]), question_id=str(fam["question_id"]),
                        action="TREE_MANDATE_UPDATED", actor_source=actor,
                        details={"family_id": fid, "mandate_md": mandate_md[:1500], "op_id": op_id}, now=now,
                    )
                data.update({"family_id": fid, "mandate_updated": True})
            elif fmode == "archive":
                conn.execute("UPDATE method_families SET family_status='ARCHIVED', slot_quota=0 WHERE family_id=?", (fid,))
                conn.execute("UPDATE tree_frontier_leads SET status='DROPPED', updated_at=? WHERE family_id=? AND status='OPEN'", (now, fid))
                live_nodes = conn.execute(
                    """SELECT * FROM lineage_nodes WHERE family_id=?
                       AND node_status IN ('EXPLORING','ACTIVE_REVISING','AWAITING_TRIAGE')
                       AND control_state NOT IN ('HIBERNATED','DRAIN_AFTER_TURN')""",
                    (fid,),
                ).fetchall()
                drained_ids = []
                for n in live_nodes:
                    if _drain_node(conn, n, "IMMEDIATE_YIELD", op_id, actor):
                        pending.add(str(n["node_id"]))
                    drained_ids.append(str(n["node_id"]))
                salvage_ids: list[str] = []
                if bool(details.get("salvage_audit", False)):
                    tips = conn.execute(
                        """SELECT * FROM lineage_nodes WHERE family_id=? AND COALESCE(is_pruned,0)=0
                           AND COALESCE(readme_md,'')!='' ORDER BY COALESCE(briefing_sealed_at,updated_at) DESC LIMIT 2""",
                        (fid,),
                    ).fetchall()
                    for t in tips:
                        rid = enqueue_salvage_review(conn, t, now)
                        if rid:
                            salvage_ids.append(rid)
                data.update({"family_id": fid, "family_status": "ARCHIVED", "drained_node_ids": drained_ids, "salvage_review_ids": salvage_ids})
            elif fmode == "reactivate":
                sq = int(details.get("slot_quota") or 1)
                if sq < 1:
                    sq = 1
                conn.execute("UPDATE method_families SET family_status='ACTIVE', slot_quota=? WHERE family_id=?", (sq, fid))
                reconcile_qid = str(fam["question_id"])
                data.update({"family_id": fid, "family_status": "ACTIVE", "slot_quota": sq})
            else:
                raise FailClosedError(ERR_INVALID_INPUT, "family_manage.mode 仅接受 set_slots / set_mandate / archive / reactivate")
        elif operation == "prune_tip":
            nid = str(details.get("node_id") or "").strip()
            target = _active_node(conn, nid)
            reason = str(details.get("reason") or details.get("summary_md") or "PRUNED_BY_CHIEF").strip()
            conn.execute("UPDATE lineage_nodes SET is_pruned=1, updated_at=? WHERE node_id=?", (now, nid))
            cur_ab = conn.execute(
                "UPDATE tree_frontier_leads SET status='DROPPED', updated_at=? WHERE status='OPEN' AND (anchor_node_id=? OR source_node_id=?)",
                (now, nid, nid),
            )
            cancelled_gaps: list[str] = []
            for gid in details.get("cancel_gap_ids") or []:
                g_cur = conn.execute("UPDATE open_lemma_gaps SET status='CANCELLED' WHERE gap_id=? AND status='OPEN'", (str(gid).strip(),))
                if g_cur.rowcount > 0:
                    cancelled_gaps.append(str(gid).strip())
            live_children = conn.execute(
                """SELECT * FROM lineage_nodes WHERE (node_id=? OR parent_node_id=?)
                   AND node_status IN ('EXPLORING','ACTIVE_REVISING','AWAITING_TRIAGE')
                   AND control_state NOT IN ('HIBERNATED','DRAIN_AFTER_TURN')""",
                (nid, nid),
            ).fetchall()
            drained_ids = []
            for n in live_children:
                conn.execute("UPDATE lineage_nodes SET is_pruned=1 WHERE node_id=?", (n["node_id"],))
                if _drain_node(conn, n, "FINISH_CURRENT_HANDOFF", op_id, actor):
                    pending.add(str(n["node_id"]))
                drained_ids.append(str(n["node_id"]))
            _insert_intervention(
                conn, node_id=nid, question_id=str(target["question_id"]), action="TIP_PRUNED",
                actor_source=actor, details={"reason": reason, "cancelled_gap_ids": cancelled_gaps, "op_id": op_id}, now=now,
            )
            data.update({"node_id": nid, "abandoned_leads": int(cur_ab.rowcount or 0), "cancelled_gap_ids": cancelled_gaps, "drained_node_ids": drained_ids})
        elif operation == "inject_frontier_lead":
            from .tree_frontier import add_frontier_lead, spawn_node_for_frontier_lead
            fid = str(details.get("family_id") or "").strip()
            fam = conn.execute("SELECT * FROM method_families WHERE family_id=? AND family_status='ACTIVE'", (fid,)).fetchone()
            if fam is None:
                raise FailClosedError(ERR_NOT_FOUND, f"活跃学派树 {fid!r} 不存在")
            goal_md = str(details.get("goal_md") or details.get("summary_md") or "").strip()
            if not goal_md:
                raise FailClosedError(ERR_INVALID_INPUT, "inject_frontier_lead 必填 details.goal_md")
            lead = add_frontier_lead(
                conn,
                question_id=str(fam["question_id"]),
                family_id=fid,
                goal_md=goal_md,
                lead_kind=str(details.get("lead_kind") or "EXTEND").upper(),
                created_by_source="chief_human",
                anchor_node_id=details.get("anchor_node_id"),
                secondary_node_ids=list(details.get("secondary_node_ids") or []),
                priority=300,
            )
            data.update({"lead_id": lead["lead_id"], "family_id": fid, "question_id": str(fam["question_id"])})
            if bool(details.get("spawn_immediately", False)) and workspace_root:
                spawned = spawn_node_for_frontier_lead(conn, workspace_root=workspace_root, lead_id=lead["lead_id"], operator_named=True)
                data["spawned_node"] = spawned
            else:
                reconcile_qid = str(fam["question_id"])
        elif operation == "spawn_synthesis_tree":
            from .tree_frontier import add_frontier_lead, spawn_node_for_frontier_lead
            p_node = _active_node(conn, str(details.get("primary_node_id") or "").strip())
            s_node = _active_node(conn, str(details.get("secondary_node_id") or "").strip())
            if str(p_node["question_id"]) != str(s_node["question_id"]):
                raise FailClosedError(ERR_INVALID_INPUT, "spawn_synthesis_tree 双亲节点须属于同一子题")
            if str(p_node["family_id"] or "") == str(s_node["family_id"] or ""):
                raise FailClosedError(ERR_INVALID_INPUT, "spawn_synthesis_tree 双亲节点须来自不同学派树")
            qid = str(p_node["question_id"])
            goal_md = str(details.get("synthesis_goal_md") or details.get("goal_md") or "").strip()
            if not goal_md:
                raise FailClosedError(ERR_INVALID_INPUT, "spawn_synthesis_tree 必填 details.synthesis_goal_md")
            tfid = str(details.get("family_id") or details.get("target_family_id") or f"fam_{qid.lower()}_syn_{uuid4().hex[:5]}").strip()
            sq = max(1, int(details.get("slot_quota") or 1))
            sig = f"总控跨树合体({p_node['family_id']}+{s_node['family_id']}): {goal_md}"[:200]
            conn.execute(
                """INSERT INTO method_families(
                    family_id, question_id, mechanism_signature, orthogonal_contrast,
                    family_status, slot_quota, protection_waves_left, latest_tree_mandate_md,
                    donor_node_ids_json, created_at
                ) VALUES (?, ?, ?, ?, 'ACTIVE', ?, 2, ?, ?, ?)""",
                (tfid, qid, sig, f"跨树合体 {p_node['node_id']} + {s_node['node_id']}", sq, goal_md[:4000],
                 _dump([str(p_node["node_id"]), str(s_node["node_id"])]), now),
            )
            lead = add_frontier_lead(
                conn, question_id=qid, family_id=tfid, goal_md=goal_md,
                lead_kind="EXTEND", created_by_source="chief_human", priority=300,
            )
            data.update({"family_id": tfid, "question_id": qid, "lead_id": lead["lead_id"], "slot_quota": sq})
            if workspace_root:
                spawned = spawn_node_for_frontier_lead(
                    conn, workspace_root=workspace_root, lead_id=lead["lead_id"], branch_kind="SYNTHESIS", operator_named=True
                )
                data["spawned_node"] = spawned
        elif operation == "inject_conference_agenda":
            cid = str(details.get("conference_id") or "").strip()
            agenda_md = str(details.get("human_agenda_md") or "").strip()
            if not cid or not agenda_md:
                raise FailClosedError(ERR_INVALID_INPUT, "inject_conference_agenda 必填 details.conference_id 与 human_agenda_md")
            conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id=?", (cid,)).fetchone()
            if conf is None:
                raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {cid!r} 不存在")
            if str(conf["status"]) in ("COMPLETED", "CANCELLED", "EXPIRED", "FAILED"):
                raise FailClosedError(ERR_CONFLICT, f"研讨会 {cid!r} 已终结 ({conf['status']})，不可再插话")
            replace_existing = bool(details.get("replace_existing", False))
            prev_h = str(conf["human_agenda_md"] or "").strip()
            already_present = (not replace_existing) and bool(prev_h) and (agenda_md in prev_h)
            if already_present:
                merged_h = prev_h
            else:
                merged_h = agenda_md if replace_existing else ((prev_h + "\n\n" + agenda_md).strip() if prev_h else agenda_md)
            ag_obj = json.loads(conf["agenda_json"] or "{}")
            ag_obj["human_agenda_md"] = merged_h
            bs = json.loads(conf["board_state_json"] or "{}") if "board_state_json" in conf.keys() else {}
            posted_now = False
            if bool(details.get("post_to_board", True)) and not already_present:
                posts = list(bs.get("posts") or [])
                if replace_existing:
                    for old_p in posts:
                        if old_p.get("speech_act") == "HUMAN_AGENDA_INJECTION":
                            old_p["superseded"] = True
                            old_p["statement_md"] = "[已由总控更正并覆写，本条作废]"
                next_no = max((int(p.get("post_no") or 0) for p in posts), default=0) + 1
                posts.append({
                    "post_no": next_no,
                    "round": int(bs.get("current_round_no") or 1),
                    "node_id": "gw_chief",
                    "family_id": "HUMAN_CHIEF",
                    "target_node_ids": [],
                    "reply_to_post_nos": [],
                    "speech_act": "HUMAN_AGENDA_INJECTION",
                    "statement_md": agenda_md,
                    "unverified_ideas": [],
                    "at": now,
                })
                bs["posts"] = posts
                posted_now = True
            conn.execute(
                "UPDATE wave_conferences SET human_agenda_md=?, agenda_json=?, board_state_json=? WHERE conference_id=?",
                (merged_h, _dump(ag_obj), _dump(bs), cid),
            )
            data.update({
                "conference_id": cid,
                "human_agenda_md": merged_h,
                "posted_to_board": posted_now,
                "deduplicated": already_present,
            })
        elif operation == "subproblem_govern":
            from ..mcp_core_helpers import next_prefixed_id
            from .subproblem_locks import get_subproblem_active_spec_revision
            qid = str(details.get("question_id") or "").strip()
            sub_op = str(details.get("sub_op") or details.get("mode") or "").strip().lower()
            qrow = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id=?", (qid,)).fetchone()
            if qrow is None:
                raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid!r} 不存在")
            if sub_op == "unlock_subproblem":
                cur_max_w = int(qrow["max_waves"] or 6)
                cur_w = int(qrow["completed_waves"] or 0)
                new_max_w = max(cur_max_w, cur_w + 3)
                conn.execute(
                    """UPDATE subproblem_runtime_state
                       SET desired_state='ACTIVE', dispatch_state='DISPATCHING', block_reason_code='',
                           max_waves=?, dispatch_generation=dispatch_generation+1, updated_at=?
                       WHERE question_id=?""",
                    (new_max_w, now, qid),
                )
                reconcile_qid = qid
                data.update({"question_id": qid, "dispatch_state": "DISPATCHING", "max_waves": new_max_w})
            elif sub_op == "trigger_composite_audit":
                entry_ids = [str(e).strip() for e in (details.get("composite_entry_ids") or []) if str(e).strip()]
                if len(entry_ids) < 2 or len(set(entry_ids)) != len(entry_ids):
                    raise FailClosedError(ERR_INVALID_INPUT, "trigger_composite_audit 须提供至少 2 篇不同的核心 L3")
                active_rev = get_subproblem_active_spec_revision(conn, qid)
                rows = conn.execute(
                    """SELECT entry_id, bound_obs_ids_json FROM internal_research_ledger
                       WHERE question_id=? AND entry_id IN (SELECT value FROM json_each(?))
                         AND ledger_type='L3_VERIFIED' AND is_active=1 AND verified_spec_revision>=?
                         AND rigor_score>=6 AND entry_tier='CORE'""",
                    (qid, _dump(entry_ids), active_rev),
                ).fetchall()
                if len(rows) != len(entry_ids):
                    raise FailClosedError(ERR_LOCKED, "组合终核须全部为当前口径、有效且 rigor>=6 的核心 L3")
                obs_ids = sorted({obs for r in rows for obs in json.loads(r["bound_obs_ids_json"] or "[]")})
                rev_id = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
                mlk = f"mlk_comp_{qid.lower()}_{uuid4().hex[:8]}"
                pre_s1 = _dump({
                    "triage_verdict": "PRE_APPROVED_COMPOSITE",
                    "candidate_tier": "CORE_L3",
                    "claims_to_verify": [{
                        "claim_id": "C1",
                        "statement_md": f"组合子篇 {entry_ids} 拼接后覆盖子题 {qid} 完整目标且各前提/边界无胶水缺口",
                        "falsification_check_md": "核查全部子篇接口前提衔接、版本口径与完整目标实证覆盖",
                    }],
                })
                conn.execute(
                    """INSERT INTO review_queue(
                        review_id, question_id, source_node_id, source_type, proposer_session_id,
                        review_status, candidate_tier, novelty_score, significance_score,
                        stage1_ledger_json, stage1_locked_at,
                        manuscript_title, spec_revision, column_a_snapshot_md, composite_entry_ids_json,
                        declared_citations_json, bound_obs_ids_json, manuscript_lineage_key,
                        chief_audit_focus_md, non_blocking, created_at, updated_at
                    ) VALUES (?, ?, '', 'COMPOSITE_FULL_GOAL', 'gw-chief', 'STAGE2_BLIND_VERIFY', 'CORE_L3', 8, 9, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                    (rev_id, qid, pre_s1, now, f"{qid} 总控组合完备核验", active_rev,
                     str(details.get("summary_md") or "人类总控主动发起组合完备终核"),
                     _dump(entry_ids), _dump(entry_ids), _dump(obs_ids), mlk,
                     str(details.get("chief_audit_focus_md") or ""), now, now),
                )
                data.update({"question_id": qid, "review_id": rev_id, "composite_entry_ids": entry_ids})
            elif sub_op == "manage_lemma_gap":
                gact = str(details.get("gap_action") or "").strip().lower()
                if gact == "create":
                    stmt = str(details.get("formal_statement_md") or "").strip()
                    if not stmt:
                        raise FailClosedError(ERR_INVALID_INPUT, "create 缺口必填 formal_statement_md")
                    gid = f"gap_{qid.lower()}_{uuid4().hex[:8]}"
                    conn.execute(
                        """INSERT INTO open_lemma_gaps(
                            gap_id, question_id, blocked_node_id, blocked_family_id, created_by_source,
                            formal_statement_md, verification_spec_md, gap_tier, status, created_at
                        ) VALUES (?, ?, NULL, ?, 'chief_human', ?, ?, 'LOAD_BEARING', 'OPEN', ?)""",
                        (gid, qid, details.get("family_id") or None, stmt, str(details.get("verification_spec_md") or ""), now),
                    )
                    data.update({"gap_id": gid, "status": "OPEN"})
                elif gact in ("cancel", "fulfill"):
                    gid = str(details.get("gap_id") or "").strip()
                    new_st = "CANCELLED" if gact == "cancel" else "FULFILLED"
                    cur_g = conn.execute(
                        "UPDATE open_lemma_gaps SET status=?, fulfilled_at=? WHERE gap_id=? AND question_id=?",
                        (new_st, now if gact == "fulfill" else None, gid, qid),
                    )
                    if cur_g.rowcount != 1:
                        raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid} 无缺口 {gid!r}")
                    data.update({"gap_id": gid, "status": new_st})
                else:
                    raise FailClosedError(ERR_INVALID_INPUT, "manage_lemma_gap.gap_action 仅允许 create / cancel / fulfill")
            else:
                raise FailClosedError(ERR_INVALID_INPUT, "subproblem_govern.sub_op 仅允许 unlock_subproblem / trigger_composite_audit / manage_lemma_gap")
        elif operation == "review_remedy":
            from ..mcp_core_helpers import next_prefixed_id
            from .wave_verdict_actions import enqueue_salvage_review
            rkind = str(details.get("remedy_kind") or details.get("mode") or "").strip().lower()
            if rkind == "request_rereview":
                orig_rid = str(details.get("review_id") or "").strip()
                orig = conn.execute("SELECT * FROM review_queue WHERE review_id=?", (orig_rid,)).fetchone()
                if orig is None:
                    raise FailClosedError(ERR_NOT_FOUND, f"审稿单 {orig_rid!r} 不存在")
                focus_md = str(details.get("chief_audit_focus_md") or details.get("reason") or "总控要求重新独立盲审复核").strip()
                new_rid = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
                conn.execute(
                    """INSERT INTO review_queue(
                        review_id, question_id, source_node_id, source_type, proposer_session_id,
                        non_blocking, manuscript_title, spec_revision, column_a_snapshot_md, column_b_snapshot_md,
                        bound_obs_ids_json, declared_citations_json, composite_entry_ids_json,
                        artifact_rel_path, artifact_snapshot_abs_path, manuscript_dir_rel_path,
                        supporting_rel_paths_json, revises_review_id, manuscript_lineage_key,
                        chief_audit_focus_md, sanitized_code_diff_md, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 'gw-chief', 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        new_rid, orig["question_id"], orig["source_node_id"], orig["source_type"],
                        f"[总控复审] {orig['manuscript_title']}", int(orig["spec_revision"] or 0),
                        orig["column_a_snapshot_md"], orig["column_b_snapshot_md"],
                        orig["bound_obs_ids_json"], orig["declared_citations_json"], orig["composite_entry_ids_json"],
                        orig["artifact_rel_path"], orig["artifact_snapshot_abs_path"], orig["manuscript_dir_rel_path"],
                        orig["supporting_rel_paths_json"], orig_rid, orig["manuscript_lineage_key"] or f"mlk_re_{orig_rid}",
                        focus_md[:2000], orig["sanitized_code_diff_md"], now, now,
                    ),
                )
                data.update({"original_review_id": orig_rid, "new_review_id": new_rid, "chief_audit_focus_md": focus_md})
            elif rkind == "trigger_salvage":
                snid = str(details.get("source_node_id") or details.get("node_id") or "").strip()
                target = _active_node(conn, snid)
                rid = enqueue_salvage_review(conn, target, now)
                if not rid:
                    raise FailClosedError(ERR_LOCKED, f"节点 {snid!r} 无可抢救实证记录，或已在审/已录用 L3")
                data.update({"source_node_id": snid, "salvage_review_id": rid})
            else:
                raise FailClosedError(ERR_INVALID_INPUT, "review_remedy.remedy_kind 仅允许 request_rereview / trigger_salvage")
        elif operation == "pin_note":
            data.update(_pin_note(conn, details))
        elif operation == "submit_ticket":
            from .lifecycle_ops import submit_works_ticket
            data.update(submit_works_ticket(
                conn, question_id=str(details.get("question_id") or "ALL"),
                ticket_type=str(details.get("ticket_type") or "PAIN_POINT"), instrument_id=details.get("instrument_id"),
                description=str(details.get("description") or ""), source=actor_source,
            ))
        elif operation == "cancel_ticket":
            from .lifecycle_ops import cancel_works_ticket
            res_cancel = cancel_works_ticket(
                conn, ticket_id=str(details.get("ticket_id") or ""),
                reason=str(details.get("reason") or details.get("summary_md") or ""), actor=actor_source,
            )
            data.update({
                "ticket_id": res_cancel["ticket_id"],
                "ticket_status": res_cancel["status"],
                "resolution": res_cancel["resolution"],
                "cancel_reason": res_cancel["cancel_reason"],
            })
        elif operation == "request_survey":
            qid = str(details.get("question_id") or "ALL").strip() or "ALL"
            topic = str(details.get("topic_query") or "").strip()
            reason = str(details.get("reason") or details.get("summary_md") or "科研总控按人类指示定向补采外藏文献").strip()
            if not topic:
                raise FailClosedError(ERR_INVALID_INPUT, "request_survey 必填 details.topic_query（检索主题）")
            req_id = f"srv_{uuid4().hex[:10]}"
            conn.execute(
                """INSERT INTO survey_requests(req_id, question_id, node_id, topic_query, reason, status, created_at, updated_at)
                   VALUES(?, ?, 'gw_chief', ?, ?, 'PENDING', ?, ?)""",
                (req_id, qid, topic, reason, now, now),
            )
            data.update({"req_id": req_id, "question_id": qid, "topic_query": topic, "survey_status": "PENDING"})
        elif operation == "open_wave_conference":
            from .wave_engine import check_and_open_wave_conference
            qid = str(details.get("question_id") or "").strip()
            if not qid or qid.upper() == "ALL":
                raise FailClosedError(ERR_INVALID_INPUT, "open_wave_conference 必须指定单个子题 details.question_id（如 Q1）")
            qrow = conn.execute("SELECT dispatch_state FROM subproblem_runtime_state WHERE question_id=?", (qid,)).fetchone()
            if qrow is None:
                raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid!r} 不存在")
            if str(qrow["dispatch_state"]) in ("CLOSED", "STOPPED_SOLVED"):
                raise FailClosedError(ERR_CONFLICT, f"子题 {qid!r} 已结题 ({qrow['dispatch_state']})，无需再开圆桌")
            existing_conf = conn.execute(
                "SELECT conference_id, status FROM wave_conferences WHERE question_id=? AND status NOT IN ('COMPLETED','CANCELLED','EXPIRED','FAILED') LIMIT 1",
                (qid,),
            ).fetchone()
            if existing_conf is not None:
                raise FailClosedError(ERR_CONFLICT, f"子题 {qid!r} 已有进行中的圆桌 {existing_conf['conference_id']}（{existing_conf['status']}）")
            opened = check_and_open_wave_conference(
                conn,
                question_id=qid,
                force=True,
                human_agenda_md=details.get("human_agenda_md", ""),
                discussion_rounds=details.get("discussion_rounds"),
            )
            if not opened:
                raise FailClosedError(ERR_CONFLICT, f"子题 {qid!r} 当前无法召开圆桌会议")
            data.update({
                "conference_id": opened["conference_id"],
                "question_id": qid,
                "wave_no": opened["wave_no"],
                "conference_status": opened["status"],
                "participant_count": opened["participant_count"],
                "discussion_rounds": opened["discussion_rounds"],
                "chair_session_id": opened["chair_session_id"],
            })
        elif operation == "approve_wave_verdict":
            from .proposals import approve_control_proposal
            from .wave_engine import apply_wave_verdict_overrides
            proposal_id = str(details.get("proposal_id") or "")
            row = conn.execute("SELECT action_type, target_id FROM control_proposals WHERE proposal_id=?", (proposal_id,)).fetchone()
            if row is None or row["action_type"] != "APPROVE_WAVE_VERDICT":
                raise FailClosedError(ERR_INVALID_INPUT, "请提供待签批的脉冲研讨会公报提案")
            dec = str(details.get("decision") or "APPROVE").strip().upper()
            if dec == "APPROVE" and isinstance(details.get("overrides"), dict) and details["overrides"]:
                ov_res = apply_wave_verdict_overrides(conn, conference_id=str(row["target_id"]), overrides=details["overrides"])
                data["overrides_applied"] = ov_res
            data.update(approve_control_proposal(
                conn, workspace_root=workspace_root, proposal_id=proposal_id,
                decision=dec, approved_by_source=actor_source, prepared_growth=prepared_growth,
            ))
        elif operation == "set_model_routing":
            from .model_routing import set_parse0_model_routing_policy
            raw_policy = details.get("model_routing_policy")
            if raw_policy is None and isinstance(details.get("policy"), dict):
                raw_policy = details.get("policy")
            if raw_policy is None:
                raise FailClosedError(ERR_INVALID_INPUT, "set_model_routing 必填 details.model_routing_policy（传 {} 可恢复默认回退模式）")
            saved_policy = set_parse0_model_routing_policy(conn, raw_policy)
            data["model_routing_policy"] = saved_policy
        elif operation == "recover_queue":
            res = conn.execute(
                """UPDATE runtime_effects SET status='PENDING',owner_instance_id='',lease_expires_at=NULL,
                   due_at=?, updated_at=?, attempts=0, completed_at=NULL
                   WHERE status='FAILED' AND kind IN ('SPAWN_PAIR','WAKE_BLOCKED_BRANCH','REFRESH_ARCHIVE_MAP','RUN_WAVE_CONFERENCE')""",
                (now, now),
            )
            data["requeued_effects"] = res.rowcount
        else:
            raise FailClosedError(ERR_INVALID_INPUT, f"未知运行操作 {operation!r}")
        status = "DRAINING" if pending else ("PARTIAL_FAILED" if failed else "SETTLED")
        conn.execute(
            """INSERT INTO operation_receipts(op_id,epoch_id,actor_source,command_kind,summary_md,status,
               pending_targets_json,failed_items_json,origin_handback_id,created_at,updated_at,settled_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (op_id, epoch_id(conn), actor_source, operation.upper(), summary, status, _dump(sorted(pending)),
             _dump(failed), handback_id, now, now, None if pending else now),
        )
        if handback_id and (status != "PARTIAL_FAILED" or len(failed) < len((node_action or {}).get("node_ids") or [])):
            conn.execute(
                """UPDATE handback_records SET status='EXECUTED',resolved_op_id=?,resolution_summary_md=?,resolved_at=?
                   WHERE handback_id=?""", (op_id, summary, now, handback_id),
            )
            enqueue_runtime_effect(
                conn, effect_key=f"handback:{handback_id}:receipt", kind="DELIVER_HANDBACK_RECEIPT",
                target_type="NODE", target_id=mandate["source_node_id"],
                payload={"message": f"转办 {handback_id} 已受理，回执 {op_id}（{status}）。{summary}"},
            )
        _expire_and_settle(conn, op_id)
        receipt = read_receipt(conn.execute("SELECT * FROM operation_receipts WHERE op_id=?", (op_id,)).fetchone())
    if reconcile_qid and workspace_root:
        from .tree_frontier import reconcile_tree_frontier_spawns
        data["reconcile_spawns"] = reconcile_tree_frontier_spawns(conn, workspace_root=workspace_root, question_id=reconcile_qid)
    return {**receipt, **data}


def _note_key(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("id") or item.get("note_id") or "")
    return ""


def branch_notes(conn: sqlite3.Connection, node_id: str, action: str, note: dict | None) -> dict:
    with rw_immediate_tx(conn):
        row = _active_node(conn, node_id)
        notes = json.loads(row["pending_advisor_notes_json"] or "[]")
        target_id = _note_key(note)
        if action == "queue_note" and isinstance(note, dict):
            norm_note = {"id": target_id, **note} if target_id and "id" not in note else note
            if not target_id or not any(_note_key(item) == target_id for item in notes):
                notes.append(norm_note)
        elif action == "ack_note" and target_id:
            notes = [item for item in notes if _note_key(item) != target_id]
        if action != "notes":
            conn.execute("UPDATE lineage_nodes SET pending_advisor_notes_json=? WHERE node_id=?",
                         (_dump(notes), node_id))
        return {"notes": notes}


def admit_runtime_slot(
    conn: sqlite3.Connection, node_id: str, owner_id: str, launch_id: str, generation: int,
    slot_tier: str = "normal", slot_cap: int = 6,
) -> dict:
    with rw_immediate_tx(conn):
        node = _active_node(conn, node_id)
        if node["control_state"] != "AUTO_RUNNING" or node["control_generation"] != generation or node["node_status"] not in ACTIVE:
            return {"admitted": False}
        rows = active_arrangements(conn, persist_expiry=True)
        state = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id=?", (node["question_id"],)).fetchone()
        policy = load_effective_question_policy(conn, node["question_id"], node_id, arrangements=rows, state_row=state)
        explicit = conn.execute(
            "SELECT 1 FROM runtime_effects WHERE kind='SPAWN_PAIR' AND target_id=? AND target_generation=? AND status NOT IN ('CANCELLED','FAILED') AND json_extract(payload_json,'$.operator_named')=1",
            (node_id, generation),
        ).fetchone() is not None
        close = conn.execute("SELECT status,human_stop_requested_at FROM project_closure_state WHERE id=1").fetchone()
        if (state and state["dispatch_state"] != "DISPATCHING") or (close and (close["human_stop_requested_at"] or close["status"] != "OPEN")):
            return {"admitted": False}
        if node["personal_turn_active"]:
            return {"admitted": False}
        if policy["dispatch_policy"] != "NORMAL" and not (explicit and policy["dispatch_policy"] == "NO_NEW_DISPATCH"):
            return {"admitted": False}
        max_rev_per_fam = max(0, int(policy["max_revise_per_family"]))
        res_slots_cap = max(0, int(policy["human_reserve_slots"]))
        is_revise_slot = bool(int(node["is_revise_leaf"] or 0) == 1 or str(node["node_status"] or "") == "ACTIVE_REVISING")
        is_reserve_node = bool(int(node["is_human_reserve"] or 0) == 1 or explicit or str(node["branch_kind"] or "") == "HUMAN_SEEDED")
        if is_revise_slot:
            # 退修短槽独立通道：严格按单树上限运行（Parse 0/安排可调，默认每树 +1），不挤占主线 normal 槽与全局 slot_cap
            if max_rev_per_fam <= 0:
                return {"admitted": False}
            fam_rev_live = conn.execute(
                """SELECT COUNT(*) FROM operator_runtime_slots s JOIN lineage_nodes n ON n.node_id=s.node_id
                   WHERE n.family_id=? AND s.node_id<>?
                     AND (COALESCE(n.is_revise_leaf, 0) = 1 OR n.node_status='ACTIVE_REVISING')""",
                (node["family_id"], node_id),
            ).fetchone()[0]
            if fam_rev_live >= max_rev_per_fam:
                return {"admitted": False}
            eff_slot_tier = "revise_short"
        else:
            # 主线席位计数仅统计非退修主线节点，避免他树退修短槽挤占本树合法主线配额
            n_live = conn.execute(
                """SELECT COUNT(*) FROM operator_runtime_slots s JOIN lineage_nodes n ON n.node_id=s.node_id
                   WHERE n.question_id=?
                     AND COALESCE(n.is_revise_leaf, 0) = 0
                     AND n.node_status<>'ACTIVE_REVISING'""",
                (node["question_id"],),
            ).fetchone()[0]
            if n_live >= policy["max_active_branches"]:
                return {"admitted": False}
            eff_slot_tier = slot_tier if slot_tier in ("normal", "human_reserve") else "normal"
            if eff_slot_tier == "human_reserve":
                if not is_reserve_node or conn.execute("SELECT COUNT(*) FROM operator_runtime_slots WHERE slot_tier='human_reserve'").fetchone()[0] >= res_slots_cap:
                    return {"admitted": False}
            elif conn.execute("SELECT COUNT(*) FROM operator_runtime_slots WHERE slot_tier='normal'").fetchone()[0] >= slot_cap:
                return {"admitted": False}
        cur = conn.execute(
            "INSERT OR IGNORE INTO operator_runtime_slots(node_id,owner_id,launch_id,slot_tier,started_at) VALUES(?,?,?,?,?)",
            (node_id, owner_id, launch_id, eff_slot_tier, utc_now_iso()),
        )
        if cur.rowcount and eff_slot_tier == "human_reserve" and int(node["is_human_reserve"] or 0) == 0:
            conn.execute("UPDATE lineage_nodes SET is_human_reserve=1 WHERE node_id=?", (node_id,))
        return {"admitted": cur.rowcount == 1, "slot_tier": eff_slot_tier}


def release_runtime_slot(conn: sqlite3.Connection, node_id: str, owner_id: str, launch_id: str) -> dict:
    with rw_immediate_tx(conn):
        cur = conn.execute(
            "UPDATE operator_runtime_slots SET worker_exited=1 WHERE node_id=? AND owner_id=? AND launch_id=?",
            (node_id, owner_id, launch_id),
        )
        if cur.rowcount:
            _expire_and_settle(conn)
        held = conn.execute("SELECT 1 FROM operator_runtime_slots WHERE node_id=?", (node_id,)).fetchone()
        return {"released": cur.rowcount == 1 and held is None, "pending_quiescence": held is not None}


def recover_runtime_slots(conn: sqlite3.Connection, owner_id: str, live_node_ids: list[str] | None = None) -> dict:
    live_json = _dump(live_node_ids or [])
    stale = """owner_id<>? OR (worker_exited=0 AND node_id NOT IN (SELECT value FROM json_each(?)))"""
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        # 既回收挂在陈旧 runtime_slots 里的排空节点，也回收跨迁移/重启遗留的无活会话游离排空节点
        conn.execute(
            """UPDATE lineage_nodes SET control_state='HIBERNATED',updated_at=?
               WHERE control_state IN ('DRAIN_AFTER_TURN','DRAIN_AFTER_HANDOFF')
                 AND node_id NOT IN (SELECT value FROM json_each(?))""",
            (now, live_json),
        )
        cur = conn.execute(f"DELETE FROM operator_runtime_slots WHERE {stale}", (owner_id, live_json))
        _expire_and_settle(conn)
        return {"recovered_slots": cur.rowcount}
