"""GreatWall v0.4 lineage_companion 节点微仓库封存、前沿池排班与论文胶囊投稿模块。"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Any

from ..evaluators.isolated_runner import sha256_file
from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.lineage_repo_view import scan_node_packages
from .db.enums import ALLOWED_HOLIDAY_OUTCOMES, ALLOWED_TREE_NEXT_ACTIONS
from .control_plane.paper_capsule import collect_paper_dir_submission
from .control_plane.tree_frontier import (
    add_frontier_lead,
    count_active_shovels_in_family,
    propagate_ancestor_invalidation_alerts,
)
from .control_plane.wave_verdict_actions import enqueue_salvage_review
from .control_plane_service import (
    backup_retained_candidate_snapshot,
    check_and_open_wave_conference,
    evaluate_subproblem_locks,
    extract_sanitized_code_diff_md,
    safe_resolve_in_worktree,
)
from .db_schema import (
    ALLOWED_DEAD_END_CATEGORIES,
    ALLOWED_EVIDENCE_GRADES,
    ERR_AUTH,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    rw_immediate_tx,
    utc_now_iso,
)
from .mcp_core_helpers import (
    build_tool_receipt,
    enforce_role_tool_permission,
    load_runtime_config,
    next_prefixed_id,
    record_fact_edge,
)

from .tools_companion_handoff_helpers import (  # noqa: F401
    _GENTLE_EXIT_PREFIXES,
    _VALID_FORMAL_OBSERVATIONS,
    _clean_pinned_axioms,
    _clean_topics,
    _enqueue_pain_point,
    _finalize_revise_leaf_without_resubmit,
    _find_handoff_observation,
    _handoff_observations,
    _has_pending_family_reviews,
    _is_gentle_exit,
    _loads_list,
    _no_other_active_or_open,
    _prepare_manuscripts,
    _resolve_lineage_key_for_submission,
    _resolve_mounted_capsule_ids,
)

_ABOUT_MIN_CHARS = 15
_ABOUT_SOFT_CHARS = 160
_ABOUT_MAX_CHARS = 240
_HEADLINE_SOFT_CHARS = 80
_HEADLINE_MAX_CHARS = 140
_README_SOFT_CHARS = 3000
_README_MAX_CHARS = 4500
_README_MIN_CHARS = 80
_README_MIN_CHARS_GENTLE = 20
_TERMINAL_NODE_STATUSES = ("AWAITING_TRIAGE", "PENDING_REVIEW", "BLOCKED_L4B", "SEALED", "CLOSED")

def tool_submit_node_handoff(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    node_id: str,
    branch_id: str,
    question_id: str,
    about_md: str,
    topics: list[str],
    readme_md: str,
    evidence_grade: str = "",
    obs_ids: list[str] | None = None,
    dead_ends: list[dict[str, Any]] | None = None,
    pinned_axioms: list[str] | None = None,
    candidate_rel_path: str | None = None,
    is_empty_crash: bool = False,
    tool_pain_point: str | None = None,
    tree_next_action: str = "CONTINUE",
    proposed_frontier_leads: list[dict[str, Any]] | None = None,
    blocking_gap_formal_statement: str | None = None,
    open_problem_ideas: list[dict[str, Any]] | None = None,
    barrier_proof_md: str | None = None,
    holiday_bet_outcome: dict[str, Any] | None = None,
    manuscript_submissions: list[dict[str, Any]] | None = None,
    acknowledged_review_ids: list[str] | None = None,
    ambiguous_spec_alert_md: str = "",
) -> dict[str, Any]:
    """封存节点微仓库（About / Topics / README / 死胡同 / 前沿）并按需异步送审论文胶囊。"""
    enforce_role_tool_permission(conn, caller_role, "submit_node_handoff", session_id=session_id, node_id=node_id)
    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")
    if str(node["branch_id"]) != str(branch_id) or str(node["question_id"]) != str(question_id):
        raise FailClosedError(ERR_AUTH, "branch_id 或 question_id 与节点注册记录不一致")

    cur_status = str(node["node_status"])
    already_sealed = bool(str(node["briefing_sealed_at"] or "").strip())
    clean_obs_ids = [str(o).strip() for o in (obs_ids or []) if str(o).strip()]

    if cur_status in _TERMINAL_NODE_STATUSES or already_sealed:
        same_content = (
            str(node["about_md"] or "").strip() == str(about_md or "").strip()
            and str(node["readme_md"] or "").strip() == str(readme_md or "").strip()
            and _loads_list(node["topics_json"]) == [str(t).strip() for t in (topics or []) if str(t).strip()]
            and str(node["evidence_grade"] or "").strip().upper() == str(evidence_grade or "").strip().upper()
            and str(node["candidate_rel_path"] or "").strip() == str(candidate_rel_path or "").strip()
            and str(node["bound_obs_ids_json"] or "[]") == json.dumps(clean_obs_ids, ensure_ascii=False)
        )
        if same_content:
            return build_tool_receipt(
                conn=conn,
                tool_name="submit_node_handoff",
                question_id=question_id,
                node_id=node_id,
                next_step_guidance=f"节点 {node_id} 已于此前提交相同交接内容（当前状态 {cur_status}），幂等跳过重复写入。",
                data={"node_id": node_id, "node_status": cur_status, "idempotent_skip": True},
            )
        raise FailClosedError(
            ERR_LOCKED,
            f"节点 {node_id!r} 已封存或处于终态 ({cur_status})，拒绝篡改已封存交接记录。",
        )

    now = utc_now_iso()
    fid = str(node["family_id"] or "")
    claimed_lead_row = conn.execute(
        "SELECT lead_id, lead_kind, target_review_id FROM tree_frontier_leads WHERE claimed_by_node_id = ? LIMIT 1",
        (node_id,),
    ).fetchone()
    is_revise_leaf = (
        cur_status == "ACTIVE_REVISING"
        or (claimed_lead_row is not None and str(claimed_lead_row["lead_kind"] or "") == "REVISE_MANUSCRIPT")
    )
    target_revise_rid = str(claimed_lead_row["target_review_id"] or "").strip() if claimed_lead_row else ""

    if bool(is_empty_crash):
        scratch = _loads_list(node["scratch_log_json"])
        scratch.append({"at": now, "reason": "empty_crash", "summary": str(about_md or readme_md or "empty crash")[:400]})
        revise_crash_outcome: dict[str, Any] | None = None
        with rw_immediate_tx(conn):
            conn.execute(
                """
                UPDATE lineage_nodes
                SET node_status = 'CLOSED', evidence_grade = 'NONE', pending_handoff_mode = NULL,
                    pending_handoff_reason = '', scratch_log_json = ?, updated_at = ?
                WHERE node_id = ?
                """,
                (json.dumps(scratch, ensure_ascii=False), now, node_id),
            )
            if is_revise_leaf and target_revise_rid:
                conn.execute(
                    "UPDATE tree_frontier_leads SET status = 'DONE', updated_at = ? WHERE claimed_by_node_id = ? AND status = 'CLAIMED'",
                    (now, node_id),
                )
                revise_crash_outcome = _finalize_revise_leaf_without_resubmit(
                    conn,
                    node=node,
                    target_review_id=target_revise_rid,
                    is_passive_interruption=True,
                    is_empty_crash=True,
                    reason_md=str(about_md or readme_md or "杂务铲子空崩溃中断"),
                    now=now,
                )
            else:
                conn.execute(
                    "UPDATE tree_frontier_leads SET status = 'OPEN', claimed_by_node_id = NULL, updated_at = ? WHERE claimed_by_node_id = ? AND status = 'CLAIMED'",
                    (now, node_id),
                )
            if tool_pain_point and str(tool_pain_point).strip():
                _enqueue_pain_point(conn, question_id, node_id, str(tool_pain_point).strip(), now)
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_node_handoff",
            question_id=question_id,
            node_id=node_id,
            next_step_guidance=(
                f"杂务铲子空崩溃收尾（{revise_crash_outcome.get('outcome') if revise_crash_outcome else 'CLOSED'}）。"
                if is_revise_leaf
                else "一字未产空崩溃已记入 scratch_log 并关闭该代节点，原前沿点已退回 OPEN 池。"
            ),
            data={"node_id": node_id, "node_status": "CLOSED", "is_empty_crash": True, "revise_leaf_outcome": revise_crash_outcome},
        )

    gentle_exit = _is_gentle_exit(str(node["pending_handoff_reason"] or ""), bool(int(node["is_pruned"] or 0)))
    is_passive_interrupt = gentle_exit or str(node["pending_handoff_mode"] or "").strip().upper() == "CRASH_RECOVERY"

    cfg = load_runtime_config()
    about_soft = int(cfg.get("max_about_soft_chars", _ABOUT_SOFT_CHARS))
    about_hard = int(cfg.get("max_about_chars", _ABOUT_MAX_CHARS))
    headline_hard = int(cfg.get("max_headline_chars", _HEADLINE_MAX_CHARS))
    readme_soft = int(cfg.get("max_readme_soft_chars", _README_SOFT_CHARS))
    readme_hard = int(cfg.get("max_readme_chars", _README_MAX_CHARS))
    soft_warnings: list[str] = []

    about = str(about_md or "").strip()
    if not _ABOUT_MIN_CHARS <= len(about) <= about_hard:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"about_md 须为 {_ABOUT_MIN_CHARS}–{about_hard} 字（倡导 <= {about_soft} 字，实收 {len(about)} 字）",
        )
    if len(about) > about_soft:
        soft_warnings.append(f"about_md={len(about)}字略超倡导值{about_soft}字（已弹性放行）")
    clean_topics = _clean_topics(topics, where="about_md")

    readme = str(readme_md or "").strip()
    min_readme = _README_MIN_CHARS_GENTLE if (gentle_exit or is_revise_leaf) else _README_MIN_CHARS
    if not readme:
        raise FailClosedError(ERR_INVALID_INPUT, "readme_md 不可为空：请写自然学术散文体节点主页")
    if len(readme) > readme_hard:
        raise FailClosedError(
            ERR_INVALID_INPUT, f"readme_md 超过 {readme_hard} 字硬上限（倡导 <= {readme_soft} 字，实收 {len(readme)} 字），请精简后重交"
        )
    if len(readme) > readme_soft:
        soft_warnings.append(f"readme_md={len(readme)}字略超倡导值{readme_soft}字（已弹性放行）")
    if len(readme) < min_readme:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"readme_md 当前 {len(readme)} 字，常规交班至少 {_README_MIN_CHARS} 字（温和退场/杂务收尾放宽至 {_README_MIN_CHARS_GENTLE} 字）",
        )
    # 自动用 about_md 回填数据库 headline_summary 列，确保下游谱系/UI/研讨会徽章零破坏
    headline = " ".join(about.split())[:headline_hard]

    grade = str(evidence_grade or "").strip().upper()
    if grade not in ALLOWED_EVIDENCE_GRADES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 evidence_grade={evidence_grade!r}，仅允许 {sorted(ALLOWED_EVIDENCE_GRADES)}")

    # v0.4.3 杂务纯叶子全量主线写权物理封禁：严禁杂务铲子篡改树状态、派生主线前沿、写悬赏/公理/障碍证明或核销夜科学赌注！
    if is_revise_leaf:
        next_act = "CONTINUE"
        proposed_frontier_leads = []
        open_problem_ideas = []
        pinned_axioms = None
        barrier_proof_md = None
        holiday_bet_outcome = None
    else:
        next_act = str(tree_next_action or "CONTINUE").strip().upper()
        if next_act not in ALLOWED_TREE_NEXT_ACTIONS:
            raise FailClosedError(ERR_INVALID_INPUT, f"非法 tree_next_action={tree_next_action!r}，仅允许 {sorted(ALLOWED_TREE_NEXT_ACTIONS)}")
        if next_act == "WAIT_FOR_LEMMA" and not str(blocking_gap_formal_statement or "").strip():
            blocking_gap_formal_statement = readme[:600]

    bound_obs_rows = _handoff_observations(conn, node_id, clean_obs_ids)
    if grade == "MEASURED":
        valid_rows = [row for row in bound_obs_rows if row["obs_status"] in _VALID_FORMAL_OBSERVATIONS]
        if not valid_rows:
            raise FailClosedError(ERR_INVALID_INPUT, "MEASURED 交班必须绑定至少一条有效正式观测")
        if node["artifact_dirty_since_last_obs"] and candidate_rel_path:
            current = safe_resolve_in_worktree(str(node["worktree_abs_path"]), candidate_rel_path)
            if current.is_file() and sha256_file(current) not in {row["candidate_entry_sha256"] for row in valid_rows}:
                raise FailClosedError(ERR_LOCKED, "人工修改后的候选尚无对应实测，旧观测仍可作为历史证据绑定")

    clean_dead_ends: list[dict[str, Any]] = []
    transient_env_logs: list[dict[str, Any]] = []
    for idx, de in enumerate(dead_ends or []):
        if not isinstance(de, dict):
            raise FailClosedError(ERR_INVALID_INPUT, f"dead_ends[{idx}] 必须为对象")
        cat = str(de.get("category") or "").strip().upper()
        if cat not in ALLOWED_DEAD_END_CATEGORIES:
            raise FailClosedError(ERR_INVALID_INPUT, f"dead_ends[{idx}].category={cat!r} 非法")
        scope_md = str(de.get("scope_condition_md") or "").strip()
        fail_md = str(de.get("failure_mechanism_md") or "").strip()
        if not scope_md or not fail_md:
            raise FailClosedError(ERR_INVALID_INPUT, f"dead_ends[{idx}] 必须包含非空 scope_condition_md 与 failure_mechanism_md")
        raw_topics = de.get("topics") or []
        de_topics = _clean_topics(raw_topics, where=f"dead_ends[{idx}]") if raw_topics else clean_topics[:2]
        if cat == "ENV_FAILURE":
            transient_env_logs.append({"at": now, "kind": "TRANSIENT_ENV_FAILURE", "scope": scope_md[:240], "detail": fail_md[:300]})
            continue
        clean_dead_ends.append(
            {
                "category": cat,
                "topics": de_topics,
                "scope_condition_md": scope_md,
                "failure_mechanism_md": fail_md,
                "bound_obs_id": str(de["bound_obs_id"]).strip() if de.get("bound_obs_id") else None,
                "invalidates_ancestor_node_id": str(de.get("invalidates_ancestor_node_id") or "").strip() or None,
            }
        )

    bet = json.loads(node["holiday_bet_json"] or "{}")
    if (not is_revise_leaf) and "testable_hypothesis_md" in bet:
        if not isinstance(holiday_bet_outcome, dict) or holiday_bet_outcome.get("outcome") not in ALLOWED_HOLIDAY_OUTCOMES:
            raise FailClosedError(ERR_INVALID_INPUT, "已登记夜科学赌注，须填写 holiday_bet_outcome")
        note = str(holiday_bet_outcome.get("note_md") or "").strip()
        if not note:
            raise FailClosedError(ERR_INVALID_INPUT, "夜科学赌注核销必须说明 note_md")
        outcome = holiday_bet_outcome["outcome"]
        bet.update(outcome=outcome, note_md=note)
        if outcome == "FALSIFIED":
            tested = next((row for row in bound_obs_rows if row["obs_status"] in _VALID_FORMAL_OBSERVATIONS), None)
            clean_dead_ends.append(
                {
                    "category": "SCIENTIFIC_REFUTATION",
                    "topics": ["holiday_bet"],
                    "scope_condition_md": bet["testable_hypothesis_md"],
                    "failure_mechanism_md": note,
                    "bound_obs_id": tested["obs_id"] if tested else None,
                    "invalidates_ancestor_node_id": None,
                }
            )
    elif (not is_revise_leaf) and holiday_bet_outcome is not None:
        raw_out = str(holiday_bet_outcome.get("outcome") or "").strip().upper() if isinstance(holiday_bet_outcome, dict) else ""
        if raw_out not in ("", "UNTESTED"):
            raise FailClosedError(ERR_INVALID_INPUT, "本节点没有待核销的夜科学赌注")

    clean_lemmas = _prepare_manuscripts(conn, node, manuscript_submissions or [])
    omitted_large_data_files: list[dict[str, Any]] = []
    for lm in clean_lemmas:
        omitted_large_data_files.extend(lm.get("omitted_large_data_files") or [])
    axioms = _clean_pinned_axioms(pinned_axioms)
    packages = scan_node_packages(str(node["worktree_abs_path"]), candidate_rel_path)

    # 根治 B-05：写事务锁外仅对本节点做 1 次保真快照，全部投稿项复用同一快照根
    node_snap_path = backup_retained_candidate_snapshot(
        workspace_root=workspace_root,
        branch_id=node_id,
        worktree_abs_path=str(node["worktree_abs_path"]),
        candidate_rel_path=None,
    )
    for lm in clean_lemmas:
        lm["snapshot_abs_path"] = node_snap_path

    sanitized_diff = extract_sanitized_code_diff_md(
        worktree_abs_path=str(node["worktree_abs_path"]),
        candidate_rel_path=candidate_rel_path,
        previous_snapshot_abs_path=node["retained_snapshot_abs_path"],
    )

    is_pruned_drain = bool(int(node["is_pruned"] or 0)) or str(node["pending_handoff_reason"] or "").startswith(
        "PRUNED_BY_WAVE_CONFERENCE"
    )
    if gentle_exit:
        target_status = "SEALED"
    elif next_act == "WAIT_FOR_LEMMA":
        target_status = "BLOCKED_L4B"
    elif next_act == "CONCLUDE":
        target_status = "CLOSED"
    else:
        target_status = "SEALED"

    inserted_dead_end_ids: list[str] = []
    created_review_ids: list[str] = []
    created_leads: list[dict[str, Any]] = []
    notified_ancestor_nodes: list[str] = []
    created_gap_id: str | None = None
    created_alert_id: str | None = None
    revise_leaf_outcome: dict[str, Any] | None = None
    node_spec_rev = int(node["spec_revision"] or 0)

    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE lineage_nodes
            SET node_status = ?,
                control_state = CASE WHEN ? THEN 'HIBERNATED' ELSE control_state END,
                is_pruned = CASE WHEN ? THEN 1 ELSE is_pruned END,
                about_md = ?, topics_json = ?, readme_md = ?, headline_summary = ?,
                evidence_grade = ?, sanitized_code_diff_md = ?, candidate_rel_path = ?,
                packages_json = ?, retained_snapshot_abs_path = ?, bound_obs_ids_json = ?,
                pending_handoff_mode = NULL, pending_handoff_reason = '',
                briefing_sealed_at = ?, holiday_bet_json = ?, updated_at = ?
            WHERE node_id = ?
            """,
            (
                target_status,
                gentle_exit,
                is_pruned_drain,
                about,
                json.dumps(clean_topics, ensure_ascii=False),
                readme,
                headline,
                grade,
                sanitized_diff,
                candidate_rel_path,
                json.dumps(packages, ensure_ascii=False),
                node_snap_path,
                json.dumps(clean_obs_ids, ensure_ascii=False),
                now,
                json.dumps(bet, ensure_ascii=False),
                now,
                node_id,
            ),
        )
        conn.execute(
            "UPDATE tree_frontier_leads SET status = 'DONE', updated_at = ? WHERE claimed_by_node_id = ? AND status = 'CLAIMED'",
            (now, node_id),
        )
        # v0.4.2-alpha.2 零计数污染：杂务铲子封存绝不递增波次计数与无 L3 停滞计数！
        if not is_revise_leaf:
            conn.execute(
                """
                UPDATE subproblem_runtime_state
                SET completed_nodes_since_last_conference = completed_nodes_since_last_conference + 1,
                    completed_nodes_since_last_l3 = completed_nodes_since_last_l3 + 1,
                    updated_at = ?
                WHERE question_id = ?
                """,
                (now, question_id),
            )
        if transient_env_logs:
            cur_sc = _loads_list(node["scratch_log_json"])
            cur_sc.extend(transient_env_logs)
            conn.execute(
                "UPDATE lineage_nodes SET scratch_log_json = ? WHERE node_id = ?",
                (json.dumps(cur_sc, ensure_ascii=False), node_id),
            )
        if axioms and fid:
            conn.execute(
                "UPDATE method_families SET pinned_axioms_json = ? WHERE family_id = ?",
                (json.dumps(axioms, ensure_ascii=False), fid),
            )
        for de in clean_dead_ends:
            de_id = f"de_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO lineage_dead_ends(
                    dead_end_id, question_id, branch_id, family_id, node_id, invalidates_ancestor_node_id,
                    category, topics_json, scope_condition_md, failure_mechanism_md, bound_obs_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    de_id,
                    question_id,
                    branch_id,
                    fid,
                    node_id,
                    de["invalidates_ancestor_node_id"],
                    de["category"],
                    json.dumps(de["topics"], ensure_ascii=False),
                    de["scope_condition_md"],
                    de["failure_mechanism_md"],
                    de["bound_obs_id"],
                    now,
                ),
            )
            inserted_dead_end_ids.append(de_id)
            if de["invalidates_ancestor_node_id"] and fid:
                notified_ancestor_nodes.extend(
                    propagate_ancestor_invalidation_alerts(
                        conn,
                        family_id=fid,
                        invalidated_ancestor_node_id=de["invalidates_ancestor_node_id"],
                        source_node_id=node_id,
                        reason_md=de["failure_mechanism_md"],
                    )
                )

        ack_rids = [str(r).strip() for r in (acknowledged_review_ids or []) if str(r).strip()]
        for lm in clean_lemmas:
            if lm["revises_review_id"]:
                ack_rids.append(lm["revises_review_id"])
        for arid in dict.fromkeys(ack_rids):
            conn.execute(
                "UPDATE review_queue SET feedback_consumed_at = COALESCE(feedback_consumed_at, ?), updated_at = ? WHERE review_id = ?",
                (now, now, arid),
            )

        for lm in clean_lemmas:
            lrev_id = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
            lin_key = lm["manuscript_lineage_key"] or lrev_id
            # v0.4.2-alpha.2：退修重投（revises_review_id 非空且母单已锁 Stage 1）直通 STAGE2_BLIND_VERIFY 并继承母单锁定值；新稿入 STAGE1_TRIAGE
            init_rev_status = "STAGE1_TRIAGE"
            inh_tier = ""
            inh_n: int | None = None
            inh_s: int | None = None
            inh_s1_json: str | None = None
            inh_s1_locked: str | None = None
            eff_supersedes = list(lm["declared_supersedes"])
            if lm["revises_review_id"]:
                prow = conn.execute(
                    """
                    SELECT candidate_tier, novelty_score, significance_score,
                           stage1_ledger_json, stage1_locked_at, declared_supersedes_json
                    FROM review_queue WHERE review_id = ?
                    """,
                    (lm["revises_review_id"],),
                ).fetchone()
                if (
                    prow is not None
                    and str(prow["stage1_locked_at"] or "").strip()
                    and str(prow["candidate_tier"] or "") in ("CORE_L3", "TREE_VERIFIED")
                ):
                    init_rev_status = "STAGE2_BLIND_VERIFY"
                    inh_tier = str(prow["candidate_tier"])
                    inh_n = prow["novelty_score"]
                    inh_s = prow["significance_score"]
                    inh_s1_json = prow["stage1_ledger_json"]
                    inh_s1_locked = prow["stage1_locked_at"]
                    if not eff_supersedes and prow["declared_supersedes_json"]:
                        try:
                            eff_supersedes = json.loads(prow["declared_supersedes_json"] or "[]")
                        except Exception:
                            pass
            conn.execute(
                """
                INSERT INTO review_queue(
                    review_id, question_id, source_node_id, source_type, proposer_session_id,
                    review_status, candidate_tier, novelty_score, significance_score,
                    stage1_ledger_json, stage1_locked_at,
                    manuscript_title, spec_revision, column_a_snapshot_md, column_b_snapshot_md,
                    bound_obs_ids_json, artifact_rel_path, artifact_snapshot_abs_path,
                    manuscript_dir_rel_path, supporting_rel_paths_json, revises_review_id, manuscript_lineage_key,
                    declared_supersedes_json, capsule_api_md, sanitized_code_diff_md, non_blocking,
                    declared_citations_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lrev_id,
                    question_id,
                    node_id,
                    lm["source_type"],
                    session_id or f"comp_{node_id}",
                    init_rev_status,
                    inh_tier,
                    inh_n,
                    inh_s,
                    inh_s1_json,
                    inh_s1_locked,
                    lm["title"],
                    node_spec_rev,
                    lm["proof"],
                    lm["scope"],
                    json.dumps(lm["bound_obs_ids"], ensure_ascii=False),
                    candidate_rel_path,
                    lm["snapshot_abs_path"],
                    lm["manuscript_dir_rel_path"],
                    json.dumps(lm["supporting_rel_paths"], ensure_ascii=False),
                    lm["revises_review_id"],
                    lin_key,
                    json.dumps(eff_supersedes, ensure_ascii=False),
                    lm["capsule_api_md"],
                    sanitized_diff,
                    int(lm["non_blocking"]),
                    json.dumps(lm["declared_citations"], ensure_ascii=False),
                    now,
                    now,
                ),
            )
            created_review_ids.append(lrev_id)

        # 杂务铲子纯事实三态收尾（不增冗余参数）：带匹配重投 -> 直降 Stage 2；未带重投 -> 被动中断接盘(至多1次) / 正常空手放弃沉 L2
        if is_revise_leaf and target_revise_rid:
            has_match_resubmit = any(lm["revises_review_id"] == target_revise_rid for lm in clean_lemmas)
            if has_match_resubmit:
                revise_leaf_outcome = {"outcome": "RESUBMITTED", "target_review_id": target_revise_rid, "new_review_ids": list(created_review_ids)}
            else:
                revise_leaf_outcome = _finalize_revise_leaf_without_resubmit(
                    conn,
                    node=node,
                    target_review_id=target_revise_rid,
                    is_passive_interruption=is_passive_interrupt,
                    is_empty_crash=False,
                    reason_md=readme,
                    now=now,
                )

        if (not is_revise_leaf) and (not gentle_exit) and fid:
            if next_act == "CONTINUE":
                raw_leads = list(proposed_frontier_leads or [])[:3]
                if not raw_leads:
                    raw_leads = [{"lead_kind": "EXTEND", "anchor_node_id": node_id, "goal_md": readme[:600], "priority": 75}]
                for ld in raw_leads:
                    if not isinstance(ld, dict):
                        continue
                    lkind = str(ld.get("lead_kind") or "EXTEND").strip().upper()
                    anchor = str(ld.get("anchor_node_id") or "").strip() or (node_id if lkind == "EXTEND" else None)
                    created_leads.append(
                        add_frontier_lead(
                            conn,
                            question_id=question_id,
                            family_id=fid,
                            source_node_id=node_id,
                            created_by_source="companion",
                            lead_kind=lkind,
                            anchor_node_id=anchor,
                            secondary_node_ids=ld.get("secondary_node_ids") or [],
                            target_review_id=ld.get("target_review_id"),
                            goal_md=str(ld.get("goal_md") or readme[:600]).strip(),
                            priority=int(ld.get("priority", 75) or 75),
                            clean_slate=bool(ld.get("clean_slate", False)),
                        )
                    )
            elif next_act == "WAIT_FOR_LEMMA":
                created_gap_id = next_prefixed_id(conn, "open_lemma_gaps", "gap_id", "gap_")
                gap_stmt_text = str(blocking_gap_formal_statement or readme)[:2000]
                # v0.4.2：一线挂起默认记为 NON_BLOCKING 开放悬赏（不锁死子题饱和收敛），
                # 仅研讨会公报 MANAGE_LEMMA_GAP / 组合终核 / 人类总控可升格为结题必破 LOAD_BEARING。
                conn.execute(
                    """
                    INSERT INTO open_lemma_gaps(
                        gap_id, question_id, blocked_node_id, blocked_family_id, created_by_source,
                        formal_statement_md, verification_spec_md, gap_tier, status, created_at
                    ) VALUES (?, ?, ?, ?, 'companion', ?, '', 'NON_BLOCKING', 'OPEN', ?)
                    """,
                    (created_gap_id, question_id, node_id, fid, gap_stmt_text, now),
                )
                if _no_other_active_or_open(conn, fid):
                    conn.execute(
                        "UPDATE method_families SET family_status = 'BLOCKED', blocking_lemma = ? WHERE family_id = ?",
                        (created_gap_id, fid),
                    )
            elif next_act == "CONCLUDE":
                if barrier_proof_md and len(str(barrier_proof_md).strip()) >= 20:
                    brev_id = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
                    conn.execute(
                        """
                        INSERT INTO review_queue(
                            review_id, question_id, source_node_id, source_type, proposer_session_id,
                            review_status, manuscript_title, spec_revision, column_a_snapshot_md, column_b_snapshot_md,
                            bound_obs_ids_json, artifact_rel_path, artifact_snapshot_abs_path, manuscript_lineage_key,
                            non_blocking, created_at, updated_at
                        ) VALUES (?, ?, ?, 'LEVEL4A_BARRIER', ?, 'STAGE1_TRIAGE', ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                        """,
                        (
                            brev_id,
                            question_id,
                            node_id,
                            session_id or f"comp_{node_id}",
                            f"Barrier Proof ({fid})",
                            node_spec_rev,
                            str(barrier_proof_md).strip(),
                            readme,
                            json.dumps(clean_obs_ids, ensure_ascii=False),
                            candidate_rel_path,
                            node_snap_path,
                            brev_id,
                            now,
                            now,
                        ),
                    )
                    created_review_ids.append(brev_id)
                if _no_other_active_or_open(conn, fid) and not created_review_ids and not _has_pending_family_reviews(conn, fid):
                    conn.execute(
                        "UPDATE method_families SET family_status = 'ARCHIVED', slot_quota = 0 WHERE family_id = ?",
                        (fid,),
                    )

        if gentle_exit and str(node["pending_handoff_reason"] or "").endswith(":SALVAGE"):
            sealed = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
            salvage_id = enqueue_salvage_review(conn, sealed, now)
            if salvage_id:
                created_review_ids.append(salvage_id)

        if open_problem_ideas and not gentle_exit:
            for item in list(open_problem_ideas)[:2]:
                if not isinstance(item, dict):
                    continue
                stmt = str(item.get("statement_md") or "").strip()[:1500]
                if len(stmt) < 12:
                    continue
                hint = str(item.get("verification_hint_md") or "").strip()[:600]
                idea_gid = next_prefixed_id(conn, "open_lemma_gaps", "gap_id", "gap_")
                conn.execute(
                    """
                    INSERT INTO open_lemma_gaps(
                        gap_id, question_id, blocked_node_id, blocked_family_id, created_by_source,
                        formal_statement_md, verification_spec_md, gap_tier, status, created_at
                    ) VALUES (?, ?, NULL, ?, 'companion', ?, ?, 'NON_BLOCKING', 'OPEN', ?)
                    """,
                    (idea_gid, question_id, fid or None, stmt, hint, now),
                )

        if tool_pain_point and str(tool_pain_point).strip():
            _enqueue_pain_point(conn, question_id, node_id, str(tool_pain_point).strip(), now)

        created_alert_id = _record_ambiguous_spec_alert_handoff(
            conn,
            question_id=question_id,
            source_label=f"lineage_companion:{node_id}",
            alert_md=ambiguous_spec_alert_md,
            now=now,
        )
        record_fact_edge(
            conn,
            source_id=node_id,
            target_id="submit_node_handoff",
            edge_type="USED_TOOL",
            session_id=session_id,
            metadata={"role": caller_role, "evidence_grade": grade, "tree_next_action": next_act},
        )

    opened_conf = check_and_open_wave_conference(conn, question_id=question_id)
    evaluate_subproblem_locks(conn, question_id=question_id)

    from .control_plane.tree_frontier import reconcile_tree_frontier_spawns

    spawned_next: list[dict[str, Any]] = []
    if opened_conf is None and not gentle_exit:
        spawned_next = reconcile_tree_frontier_spawns(conn, workspace_root=workspace_root, question_id=question_id)

    parts = [
        f"节点 {node_id} 微仓库已封存（状态 {target_status}，去向 {next_act}，"
        f"追加 {len(inserted_dead_end_ids)} 条 dead_ends，Packages={len(packages)} 个）"
    ]
    if created_review_ids:
        parts.append(f"已异步提交 {len(created_review_ids)} 份盲审稿 {created_review_ids}")
    if created_leads:
        parts.append(f"向学派树 {fid} 前沿池写入 {len(created_leads)} 条待挖方向")
    if spawned_next:
        parts.append(f"原子预认领并拉起 {len(spawned_next)} 把后继铲子 {[s['node_id'] for s in spawned_next]}")
    if created_gap_id:
        parts.append(f"已写入引理悬赏 {created_gap_id}")
    if notified_ancestor_nodes:
        parts.append(f"已向 {len(notified_ancestor_nodes)} 把在途后代铲子广播祖先证伪预警")
    if opened_conf is not None:
        parts.append(
            f"子题 {question_id} 已达波次阈值，自动开启脉冲研讨会 {opened_conf['conference_id']} (Wave {opened_conf['wave_no']})"
        )
    if revise_leaf_outcome:
        parts.append(f"杂务退修收尾结果：{revise_leaf_outcome.get('outcome')}")
    if soft_warnings:
        parts.append("字数缓冲提示：" + "，".join(soft_warnings))

    return build_tool_receipt(
        conn=conn,
        tool_name="submit_node_handoff",
        question_id=question_id,
        node_id=node_id,
        next_step_guidance="；".join(parts) + "。",
        data={
            "node_id": node_id,
            "node_status": target_status,
            "is_revise_leaf": is_revise_leaf,
            "revise_leaf_outcome": revise_leaf_outcome,
            "tree_next_action": next_act,
            "briefing_sealed_at": now,
            "evidence_grade": grade,
            "about_md": about,
            "topics": clean_topics,
            "packages": packages,
            "inserted_dead_end_ids": inserted_dead_end_ids,
            "created_review_ids": created_review_ids,
            "omitted_large_data_files": omitted_large_data_files,
            "created_frontier_leads": created_leads,
            "spawned_next_nodes": spawned_next,
            "created_gap_id": created_gap_id,
            "notified_ancestor_nodes": notified_ancestor_nodes,
            "ambiguous_spec_alert_id": created_alert_id,
            "opened_wave_conference": opened_conf,
            "has_sanitized_diff": bool(sanitized_diff),
            "retained_snapshot_abs_path": node_snap_path,
            "pinned_axioms": axioms,
        },
    )


from .tools_companion import _record_ambiguous_spec_alert as _record_ambiguous_spec_alert_handoff  # noqa: E402
