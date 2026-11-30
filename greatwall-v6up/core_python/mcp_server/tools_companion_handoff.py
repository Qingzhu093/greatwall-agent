"""GreatWall v0.3.3 lineage_companion 70% 交班封存、前沿池排班与微型论文胶囊投稿模块。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from ..evaluators.isolated_runner import sha256_file
from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.paper_capsule import collect_paper_dir_submission
from .control_plane.tree_frontier import (
    add_frontier_lead,
    count_active_shovels_in_family,
    propagate_ancestor_invalidation_alerts,
    reconcile_tree_frontier_spawns,
)
from .control_plane.wave_verdict_actions import enqueue_salvage_review
from .control_plane_service import (
    backup_retained_candidate_snapshot,
    check_and_open_wave_conference,
    evaluate_subproblem_locks,
    extract_sanitized_code_diff_md,
    get_subproblem_active_spec_revision,
    safe_resolve_in_worktree,
)
from .db.enums import ALLOWED_HOLIDAY_OUTCOMES, ALLOWED_TREE_NEXT_ACTIONS
from .db_schema import (
    ALLOWED_COMPANION_MODES,
    ALLOWED_DEAD_END_CATEGORIES,
    ALLOWED_EVIDENCE_GRADES,
    ALLOWED_VERDICT_3STATE,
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
    load_meta_reflection_categories,
    load_runtime_config,
    next_prefixed_id,
    record_fact_edge,
    resolve_effective_context_window,
)

_ACTIVE_CONF_STATUSES = (
    "ROUND_1_OPEN_POSTS",
    "ROUND_2_PEER_REPLIES",
    "CHAIR_MODERATION",
    "FOLLOWUP_DEBATE",
    "ROUND_1_CRITIQUE",
    "ROUND_2_REBUTTAL",
    "SURVEY_REFRESHING",
)


def _record_ambiguous_spec_alert(
    conn: sqlite3.Connection,
    *,
    question_id: str,
    source_label: str,
    alert_md: str,
    now: str,
) -> str | None:
    clean = str(alert_md or "").strip()
    if len(clean) < 5:
        return None
    aid = f"ca_{uuid.uuid4().hex[:10]}"
    conn.execute(
        """
        INSERT INTO compliance_alerts(alert_id, stage, status, blocking_questions_json, notes, created_at)
        VALUES (?, 'AMBIGUOUS_SPEC_ALERT', 'ALERT_AMBIGUOUS_SPEC', ?, ?, ?)
        """,
        (aid, json.dumps([question_id], ensure_ascii=False), f"[{source_label}] {clean[:2000]}", now),
    )
    enqueue_runtime_effect(
        conn,
        effect_key=f"ambig_alert:{aid}",
        kind="NOTIFY_CHIEF",
        target_type="PROJECT",
        target_id="gw-chief",
        payload={
            "event_type": "AMBIGUOUS_SPEC_ALERT",
            "alert_id": aid,
            "question_id": question_id,
            "source": source_label,
            "notes": clean[:1000],
        },
    )
    return aid


def _enqueue_pain_point(conn: sqlite3.Connection, question_id: str, node_id: str, text: str, now: str) -> None:
    tid = f"tkt_{uuid.uuid4().hex[:10]}"
    conn.execute(
        """
        INSERT INTO works_engineering_queue(ticket_id, question_id, ticket_type, instrument_id, payload_json, status, created_at, updated_at)
        VALUES (?, ?, 'PAIN_POINT', NULL, ?, 'OPEN', ?, ?)
        """,
        (tid, question_id, json.dumps({"node_id": node_id, "description": text}, ensure_ascii=False), now, now),
    )


_VALID_FORMAL_OBSERVATIONS = frozenset({"VALID_PASS", "MEASURED_REJECTION", "VALID_UNDECIDED"})


def _find_handoff_observation(conn: sqlite3.Connection, node_id: str, obs_id: str) -> sqlite3.Row:
    obs = conn.execute(
        """
        WITH RECURSIVE ancestry(node_id, parent_node_id) AS (
            SELECT node_id, parent_node_id FROM lineage_nodes WHERE node_id = ?
            UNION
            SELECT n.node_id, n.parent_node_id
            FROM lineage_nodes n JOIN ancestry a ON n.node_id = a.parent_node_id
        )
        SELECT o.* FROM observations o JOIN ancestry a ON a.node_id = o.node_id
        WHERE o.obs_id = ? AND o.tier IN ('official', 'heavy')
          AND o.question_id = (SELECT question_id FROM lineage_nodes WHERE node_id = ?)
        """,
        (node_id, obs_id, node_id),
    ).fetchone()
    if obs is None:
        raise FailClosedError(ERR_NOT_FOUND, f"正式观测 {obs_id!r} 不属于节点 {node_id!r} 的本题谱系")
    return obs


def _handoff_observations(conn: sqlite3.Connection, node_id: str, obs_ids: list[str]) -> list[sqlite3.Row]:
    return [_find_handoff_observation(conn, node_id, obs_id) for obs_id in obs_ids]


def _resolve_mounted_capsule_ids(conn: sqlite3.Connection, node_id: str) -> list[str]:
    """查询本节点通过 mount_to_worktree=True 挂载过的所有 L3 胶囊 ID，用于投稿时自动并入引用审计集。"""
    rows = conn.execute(
        """
        SELECT DISTINCT target_id FROM epistemic_edges
        WHERE source_id = ? AND edge_type = 'MOUNTED_CAPSULE'
        ORDER BY created_at ASC
        """,
        (node_id,),
    ).fetchall()
    return [str(r["target_id"]) for r in rows if str(r["target_id"] or "").strip()]


def _resolve_lineage_key_for_submission(
    conn: sqlite3.Connection,
    *,
    family_id: str,
    revises_review_id: str,
    manuscript_dir_rel_path: str,
) -> tuple[str, str]:
    """精确串联退修链：显式 revises_review_id 或同树同目录未消费 CLOSED_REVISE 单自动继承同一 manuscript_lineage_key。"""
    rev_ref = str(revises_review_id or "").strip()
    if rev_ref:
        prev = conn.execute(
            "SELECT review_id, manuscript_lineage_key FROM review_queue WHERE review_id = ?",
            (rev_ref,),
        ).fetchone()
        if prev is None:
            raise FailClosedError(ERR_NOT_FOUND, f"revises_review_id={rev_ref!r} 对应的历史审稿单不存在")
        key = str(prev["manuscript_lineage_key"] or prev["review_id"])
        return rev_ref, key

    rel_dir = str(manuscript_dir_rel_path or "").strip()
    if family_id and rel_dir:
        prev = conn.execute(
            """
            SELECT r.review_id, r.manuscript_lineage_key
            FROM review_queue r
            JOIN lineage_nodes n ON n.node_id = r.source_node_id
            WHERE n.family_id = ?
              AND r.manuscript_dir_rel_path = ?
              AND r.review_status = 'CLOSED_REVISE'
              AND r.feedback_consumed_at IS NULL
            ORDER BY r.updated_at DESC LIMIT 1
            """,
            (family_id, rel_dir),
        ).fetchone()
        if prev is not None:
            return str(prev["review_id"]), str(prev["manuscript_lineage_key"] or prev["review_id"])

    return "", ""


def _prepare_manuscripts(
    conn: sqlite3.Connection,
    node: sqlite3.Row,
    workspace_root: str,
    candidate_rel_path: str | None,
    manuscripts: list[dict[str, Any]],
    legacy_submissions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    prepared: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    mounted_caps = _resolve_mounted_capsule_ids(conn, str(node["node_id"]))
    fid = str(node["family_id"] or "")

    for entries, legacy in ((manuscripts, False), (legacy_submissions, True)):
        for entry in entries:
            if not isinstance(entry, dict):
                raise FailClosedError(ERR_INVALID_INPUT, "投稿项必须为 JSON 对象")
            title = str(entry.get("title") or "").strip()
            if not title:
                raise FailClosedError(ERR_INVALID_INPUT, "投稿必须提供非空 title")

            paper_dir_rel = str(entry.get("paper_dir") or "").strip()
            supporting_rels: list[str] = []
            capsule_api_md = str(entry.get("capsule_api_md") or "").strip()
            if paper_dir_rel:
                pkg = collect_paper_dir_submission(str(node["worktree_abs_path"]), paper_dir_rel)
                paper_dir_rel = pkg["manuscript_dir_rel_path"]
                supporting_rels = pkg["supporting_rel_paths"]
                proof = pkg["paper_md"]
                if pkg.get("capsule_api_md"):
                    capsule_api_md = str(pkg["capsule_api_md"])
                abstract = str(entry.get("abstract_md") or "").strip() or proof[:400]
                scope = str(entry.get("exact_scope_md") or "").strip() or "（详见论文正文 paper.md 适用边界章节）"
            else:
                proof_key = "column_a_self_contained_proof_md" if legacy else "claim_and_proof_md"
                scope_key = "column_b_scope_notes_md" if legacy else "exact_scope_md"
                proof = str(entry.get(proof_key) or "").strip()
                scope = str(entry.get(scope_key) or "").strip()
                abstract = "" if legacy else str(entry.get("abstract_md") or "").strip()
                if (legacy and len(proof) < 20) or (not legacy and (not (abstract and proof and scope) or len(proof) < 40)):
                    raise FailClosedError(
                        ERR_INVALID_INPUT,
                        "未使用 paper_dir 时，投稿须提供 >=40 字完整自包含证明正文、摘要与精确成立域（推荐直接打包至 papers/<slug>/ 作为 paper_dir 投稿）",
                    )

            norm_title = " ".join(title.lower().split())
            if norm_title in seen_titles:
                continue
            seen_titles.add(norm_title)

            obs_ids = [str(x).strip() for x in (entry.get("bound_obs_ids") or []) if str(x).strip()]
            rows = _handoff_observations(conn, str(node["node_id"]), obs_ids)
            if any(row["obs_status"] not in _VALID_FORMAL_OBSERVATIONS for row in rows):
                raise FailClosedError(ERR_INVALID_INPUT, "投稿只允许绑定有效正式观测")

            artifact = entry.get("artifact_rel_path", candidate_rel_path) if legacy else (entry.get("artifact_rel_path") or candidate_rel_path)
            raw_citations = [str(c).strip() for c in (entry.get("declared_citations") or []) if str(c).strip()]
            declared_parent = str(entry.get("parent_entry_id") or "").strip() or None
            declared_supersedes = list(dict.fromkeys(str(s).strip() for s in (entry.get("supersedes_entry_ids") or []) if str(s).strip()))
            # 自动并入本节点挂载过的 L3 胶囊及声明挂载/取代的母本至引用审计集（防偷用不报）
            extra_refs = [x for x in ([declared_parent] if declared_parent else []) + declared_supersedes if x]
            merged_citations = list(dict.fromkeys([*raw_citations, *mounted_caps, *extra_refs]))
            tags = [str(t).strip() for t in (entry.get("tags") or []) if str(t).strip()]
            revises_id, lineage_key = _resolve_lineage_key_for_submission(
                conn,
                family_id=fid,
                revises_review_id=str(entry.get("revises_review_id") or ""),
                manuscript_dir_rel_path=paper_dir_rel,
            )

            background = scope if legacy else f"摘要：{abstract}\n\n精确成立域：{scope}\n\n标签：{', '.join(tags)}"
            prepared.append(
                {
                    "title": title,
                    "proof": proof,
                    "scope": background,
                    "bound_obs_ids": obs_ids,
                    "declared_citations": merged_citations,
                    "declared_parent_entry_id": declared_parent,
                    "declared_supersedes": declared_supersedes,
                    "capsule_api_md": capsule_api_md[:4000],
                    "artifact_rel_path": artifact,
                    "manuscript_dir_rel_path": paper_dir_rel,
                    "supporting_rel_paths": supporting_rels,
                    "revises_review_id": revises_id,
                    "manuscript_lineage_key": lineage_key,
                    "non_blocking": True,
                    "source_type": "LOCAL_LEMMA_SUBMISSION" if legacy else "SNAPSHOT_MANUSCRIPT",
                }
            )

    for item in prepared:
        item["snapshot_abs_path"] = backup_retained_candidate_snapshot(
            workspace_root=workspace_root,
            branch_id=f"lemma_{node['node_id']}_{uuid.uuid4().hex[:10]}",
            worktree_abs_path=str(node["worktree_abs_path"]),
            candidate_rel_path=None if item["manuscript_dir_rel_path"] else item["artifact_rel_path"],
        )
    return prepared


def tool_submit_node_handoff(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    node_id: str,
    branch_id: str,
    question_id: str,
    mechanism_summary: str,
    evidence_grade: str,
    column_a_facts_md: str,
    column_b_hypothesis_md: str,
    will_md: str,
    obs_ids: list[str] | None = None,
    dead_ends: list[dict[str, Any]] | None = None,
    candidate_rel_path: str | None = None,
    is_empty_crash: bool = False,
    tool_pain_point: str | None = None,
    tree_next_action: str = "CONTINUE",
    proposed_frontier_leads: list[dict[str, Any]] | None = None,
    blocking_gap_formal_statement: str | None = None,
    barrier_proof_md: str | None = None,
    recommended_triage: dict[str, Any] | None = None,
    local_lemma_submissions: list[dict[str, Any]] | None = None,
    manuscript_submissions: list[dict[str, Any]] | None = None,
    holiday_bet_outcome: dict[str, Any] | None = None,
    acknowledged_review_ids: list[str] | None = None,
    ambiguous_spec_alert_md: str = "",
    taboo_clusters: dict[str, str] | None = None,
) -> dict[str, Any]:
    """v0.3.3 70% 两步清醒交班独占写 DAG 页、落封存锁、维护本树前沿池与异步微型论文胶囊投稿。"""
    enforce_role_tool_permission(conn, caller_role, "submit_node_handoff", session_id=session_id, node_id=node_id)
    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")
    if str(node["branch_id"]) != str(branch_id) or str(node["question_id"]) != str(question_id):
        raise FailClosedError(ERR_AUTH, "branch_id 或 question_id 与节点注册记录不一致")

    cur_status = str(node["node_status"])
    already_sealed = bool(str(node["briefing_sealed_at"] or "").strip())
    if cur_status in ("AWAITING_TRIAGE", "PENDING_REVIEW", "BLOCKED_L4B", "SEALED", "CLOSED") or already_sealed:
        norm_obs = json.dumps([str(o).strip() for o in (obs_ids or []) if str(o).strip()], ensure_ascii=False)
        same_content = (
            str(node["mechanism_summary"] or "").strip() == str(mechanism_summary or "").strip()
            and str(node["evidence_grade"] or "").strip().upper() == str(evidence_grade or "").strip().upper()
            and str(node["column_a_facts_md"] or "").strip() == str(column_a_facts_md or "").strip()
            and str(node["column_b_hypothesis_md"] or "").strip() == str(column_b_hypothesis_md or "").strip()
            and str(node["will_md"] or "").strip() == str(will_md or "").strip()
            and str(node["candidate_rel_path"] or "").strip() == str(candidate_rel_path or "").strip()
            and str(node["bound_obs_ids_json"] or "[]") == norm_obs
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

    if bool(is_empty_crash):
        scratch = json.loads(node["scratch_log_json"] or "[]")
        scratch.append({"at": now, "reason": "empty_crash", "summary": str(column_a_facts_md or will_md or "empty crash")[:400]})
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
            # 释放该节点预认领的前沿点回 OPEN 以便下一把铲子重挖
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
            next_step_guidance="一字未产空崩溃已记入 scratch_log 并关闭该代节点，原前沿点已退回 OPEN 池。",
            data={"node_id": node_id, "node_status": "CLOSED", "is_empty_crash": True},
        )

    mech = str(mechanism_summary or "").strip()
    if not mech or len(mech) > 200:
        raise FailClosedError(ERR_INVALID_INPUT, f"mechanism_summary 必填且必须 <= 200 字纯核心机制（实收 {len(mech)} 字）")

    grade = str(evidence_grade or "").strip().upper()
    if grade not in ALLOWED_EVIDENCE_GRADES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 evidence_grade={evidence_grade!r}，仅允许 {sorted(ALLOWED_EVIDENCE_GRADES)}")

    col_a = str(column_a_facts_md or "").strip()
    col_b = str(column_b_hypothesis_md or "").strip()
    will = str(will_md or "").strip()
    if not col_a or not col_b or not will:
        raise FailClosedError(ERR_INVALID_INPUT, "column_a_facts_md、column_b_hypothesis_md 与 will_md 必须非空")

    cfg = load_runtime_config()
    max_handoff = int(cfg.get("max_handoff_chars", 8000))
    if len(col_a) + len(col_b) + len(will) > max_handoff:
        raise FailClosedError(ERR_INVALID_INPUT, f"交接手记总字数超限：{len(col_a) + len(col_b) + len(will)} > {max_handoff} 字")

    # 解析 tree_next_action（兼容历史 recommended_triage 写法）
    next_act = str(tree_next_action or "CONTINUE").strip().upper()
    if isinstance(recommended_triage, dict) and tree_next_action == "CONTINUE":
        old_act = str(recommended_triage.get("action") or "").strip().upper()
        if old_act == "PAUSE_TO_READY_QUEUE":
            next_act = "WAIT_FOR_LEMMA"
            if not blocking_gap_formal_statement:
                blocking_gap_formal_statement = recommended_triage.get("blocking_gap_formal_statement")
        elif old_act == "SEAL_BARRIER":
            next_act = "CONCLUDE"
            if not barrier_proof_md:
                barrier_proof_md = recommended_triage.get("barrier_proof_md")
    if next_act not in ALLOWED_TREE_NEXT_ACTIONS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 tree_next_action={tree_next_action!r}，仅允许 {sorted(ALLOWED_TREE_NEXT_ACTIONS)}")

    if next_act == "WAIT_FOR_LEMMA" and not str(blocking_gap_formal_statement or "").strip():
        blocking_gap_formal_statement = will[:600]

    clean_obs_ids = [str(o).strip() for o in (obs_ids or []) if str(o).strip()]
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
        # v0.3.4 禁区净化铁律：瞬时环境故障/超时（ENV_FAILURE）仅归档至节点自身 scratch_log，绝不污染全树结构性禁区表！
        if cat == "ENV_FAILURE":
            transient_env_logs.append({"at": now, "kind": "TRANSIENT_ENV_FAILURE", "scope": scope_md[:240], "detail": fail_md[:300]})
            continue
        inv_anc = str(de.get("invalidates_ancestor_node_id") or "").strip() or None
        ctag = str(de.get("cluster_tag") or "general").strip()[:60] or "general"
        clean_dead_ends.append(
            {
                "category": cat,
                "cluster_tag": ctag,
                "scope_condition_md": scope_md,
                "failure_mechanism_md": fail_md,
                "bound_obs_id": str(de["bound_obs_id"]).strip() if de.get("bound_obs_id") else None,
                "invalidates_ancestor_node_id": inv_anc,
            }
        )

    bet = json.loads(node["holiday_bet_json"] or "{}")
    if "testable_hypothesis_md" in bet:
        if holiday_bet_outcome is None or holiday_bet_outcome.get("outcome") not in ALLOWED_HOLIDAY_OUTCOMES:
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
                    "cluster_tag": "holiday_bet",
                    "scope_condition_md": bet["testable_hypothesis_md"],
                    "failure_mechanism_md": note,
                    "bound_obs_id": tested["obs_id"] if tested else None,
                    "invalidates_ancestor_node_id": None,
                }
            )
    elif holiday_bet_outcome is not None:
        raw_out = str(holiday_bet_outcome.get("outcome") or "").strip().upper() if isinstance(holiday_bet_outcome, dict) else ""
        if raw_out not in ("", "UNTESTED"):
            raise FailClosedError(ERR_INVALID_INPUT, "本节点没有待核销的夜科学赌注")

    clean_lemmas = _prepare_manuscripts(
        conn, node, workspace_root, candidate_rel_path, manuscript_submissions or [], local_lemma_submissions or [],
    )
    # 为节点本身保留全保真快照（供后续前沿子代继承与沉船打捞）
    node_snap_path = backup_retained_candidate_snapshot(
        workspace_root=workspace_root,
        branch_id=node_id,
        worktree_abs_path=str(node["worktree_abs_path"]),
        candidate_rel_path=None,
    )
    sanitized_diff = extract_sanitized_code_diff_md(
        worktree_abs_path=str(node["worktree_abs_path"]),
        candidate_rel_path=candidate_rel_path,
        previous_snapshot_abs_path=node["retained_snapshot_abs_path"],
    )

    wave_hibernation = str(node["pending_handoff_reason"] or "").startswith(("HIBERNATED_BY_WAVE_CONFERENCE", "PRUNED_BY_WAVE_CONFERENCE", "DRAINED_BY_SLOT_REDUCTION"))
    is_pruned_drain = str(node["pending_handoff_reason"] or "").startswith("PRUNED_BY_WAVE_CONFERENCE") or int(node["is_pruned"] or 0) == 1

    if wave_hibernation or is_pruned_drain:
        target_status = "SEALED"
    elif next_act == "WAIT_FOR_LEMMA":
        target_status = "BLOCKED_L4B"
    elif next_act == "CONCLUDE":
        target_status = "CLOSED"
    else:
        target_status = "SEALED"

    inserted_dead_end_ids: list[str] = []
    created_lemma_review_ids: list[str] = []
    created_leads: list[dict[str, Any]] = []
    notified_ancestor_nodes: list[str] = []
    created_gap_id: str | None = None
    created_alert_id: str | None = None
    node_spec_rev = int(node["spec_revision"] or 0)

    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE lineage_nodes
            SET node_status = ?,
                control_state = CASE WHEN ? THEN 'HIBERNATED' ELSE control_state END,
                is_pruned = CASE WHEN ? THEN 1 ELSE is_pruned END,
                mechanism_summary = ?,
                evidence_grade = ?,
                column_a_facts_md = ?,
                column_b_hypothesis_md = ?,
                will_md = ?,
                sanitized_code_diff_md = ?,
                candidate_rel_path = ?,
                retained_snapshot_abs_path = ?,
                bound_obs_ids_json = ?,
                pending_handoff_mode = NULL,
                pending_handoff_reason = '',
                briefing_sealed_at = ?,
                holiday_bet_json = ?,
                updated_at = ?
            WHERE node_id = ?
            """,
            (
                target_status,
                wave_hibernation,
                is_pruned_drain,
                mech,
                grade,
                col_a,
                col_b,
                will,
                sanitized_diff,
                candidate_rel_path,
                node_snap_path,
                json.dumps(clean_obs_ids, ensure_ascii=False),
                now,
                json.dumps(bet, ensure_ascii=False),
                now,
                node_id,
            ),
        )
        # 将本节点预认领的前沿点置 DONE
        conn.execute(
            "UPDATE tree_frontier_leads SET status = 'DONE', updated_at = ? WHERE claimed_by_node_id = ? AND status = 'CLAIMED'",
            (now, node_id),
        )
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
            try:
                cur_sc = json.loads(node["scratch_log_json"] or "[]")
                if not isinstance(cur_sc, list):
                    cur_sc = []
            except Exception:
                cur_sc = []
            cur_sc.extend(transient_env_logs)
            conn.execute(
                "UPDATE lineage_nodes SET scratch_log_json = ? WHERE node_id = ?",
                (json.dumps(cur_sc, ensure_ascii=False), node_id),
            )
        if fid and isinstance(taboo_clusters, dict) and taboo_clusters:
            frow = conn.execute("SELECT taboo_clusters_json FROM method_families WHERE family_id = ?", (fid,)).fetchone()
            try:
                cur_tc = json.loads(frow["taboo_clusters_json"] or "{}") if frow else {}
                if not isinstance(cur_tc, dict):
                    cur_tc = {}
            except Exception:
                cur_tc = {}
            for k, v in taboo_clusters.items():
                if str(k).strip() and str(v).strip():
                    cur_tc[str(k).strip()[:60]] = str(v).strip()[:240]
            conn.execute(
                "UPDATE method_families SET taboo_clusters_json = ? WHERE family_id = ?",
                (json.dumps(cur_tc, ensure_ascii=False), fid),
            )
        # 写入死胡同并触发祖先证伪实时预警
        for de in clean_dead_ends:
            de_id = f"de_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO lineage_dead_ends(
                    dead_end_id, question_id, branch_id, family_id, node_id, invalidates_ancestor_node_id,
                    category, cluster_tag, scope_condition_md, failure_mechanism_md, bound_obs_id, created_at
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
                    de.get("cluster_tag", "general"),
                    de["scope_condition_md"],
                    de["failure_mechanism_md"],
                    de["bound_obs_id"],
                    now,
                ),
            )
            inserted_dead_end_ids.append(de_id)
            if de["invalidates_ancestor_node_id"] and fid:
                notified = propagate_ancestor_invalidation_alerts(
                    conn,
                    family_id=fid,
                    invalidated_ancestor_node_id=de["invalidates_ancestor_node_id"],
                    source_node_id=node_id,
                    reason_md=de["failure_mechanism_md"],
                )
                notified_ancestor_nodes.extend(notified)

        # 显式标记已消化的审稿单 feedback_consumed_at
        ack_rids = [str(r).strip() for r in (acknowledged_review_ids or []) if str(r).strip()]
        for lm in clean_lemmas:
            if lm["revises_review_id"]:
                ack_rids.append(lm["revises_review_id"])
        for arid in dict.fromkeys(ack_rids):
            conn.execute(
                "UPDATE review_queue SET feedback_consumed_at = COALESCE(feedback_consumed_at, ?), updated_at = ? WHERE review_id = ?",
                (now, now, arid),
            )

        # 异步微型论文胶囊投稿
        for lm in clean_lemmas:
            lrev_id = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
            lin_key = lm["manuscript_lineage_key"] or lrev_id
            conn.execute(
                """
                INSERT INTO review_queue(
                    review_id, question_id, source_node_id, source_type, proposer_session_id,
                    review_status, manuscript_title, spec_revision, column_a_snapshot_md, column_b_snapshot_md,
                    bound_obs_ids_json, artifact_rel_path, artifact_snapshot_abs_path,
                    manuscript_dir_rel_path, supporting_rel_paths_json, revises_review_id, manuscript_lineage_key,
                    declared_parent_entry_id, declared_supersedes_json, capsule_api_md,
                    sanitized_code_diff_md, non_blocking, declared_citations_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'STAGE1_BLIND', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lrev_id,
                    question_id,
                    node_id,
                    lm["source_type"],
                    session_id or f"comp_{node_id}",
                    lm["title"],
                    node_spec_rev,
                    lm["proof"],
                    lm["scope"],
                    json.dumps(lm["bound_obs_ids"], ensure_ascii=False),
                    lm["artifact_rel_path"],
                    lm["snapshot_abs_path"],
                    lm["manuscript_dir_rel_path"],
                    json.dumps(lm["supporting_rel_paths"], ensure_ascii=False),
                    lm["revises_review_id"],
                    lin_key,
                    lm["declared_parent_entry_id"],
                    json.dumps(lm["declared_supersedes"], ensure_ascii=False),
                    lm["capsule_api_md"],
                    sanitized_diff,
                    int(lm["non_blocking"]),
                    json.dumps(lm["declared_citations"], ensure_ascii=False),
                    now,
                    now,
                ),
            )
            created_lemma_review_ids.append(lrev_id)

        # 单树杈交班自治：CONTINUE / WAIT_FOR_LEMMA / CONCLUDE
        if not wave_hibernation and not is_pruned_drain and fid:
            if next_act == "CONTINUE":
                raw_leads = list(proposed_frontier_leads or [])[:3]
                if not raw_leads:
                    # 伴随漏填时自动补 1 条默认顺延前沿（anchor = 本节点）
                    raw_leads = [{"lead_kind": "EXTEND", "anchor_node_id": node_id, "goal_md": will, "priority": 100}]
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
                            goal_md=str(ld.get("goal_md") or will).strip(),
                            priority=int(ld.get("priority", 100) or 100),
                        )
                    )
            elif next_act == "WAIT_FOR_LEMMA":
                created_gap_id = next_prefixed_id(conn, "open_lemma_gaps", "gap_id", "gap_")
                conn.execute(
                    """
                    INSERT INTO open_lemma_gaps(
                        gap_id, question_id, blocked_node_id, blocked_family_id, created_by_source,
                        formal_statement_md, verification_spec_md, gap_tier, status, created_at
                    ) VALUES (?, ?, ?, ?, 'companion', ?, ?, 'LOAD_BEARING', 'OPEN', ?)
                    """,
                    (created_gap_id, question_id, node_id, fid, str(blocking_gap_formal_statement or will)[:2000], "", now),
                )
                # 仅当本树无其他活跃铲子且无其他 OPEN 前沿时，才将整棵树置为 BLOCKED
                other_active = count_active_shovels_in_family(conn, fid)
                other_open = int(
                    conn.execute(
                        "SELECT COUNT(*) AS c FROM tree_frontier_leads WHERE family_id = ? AND status = 'OPEN'",
                        (fid,),
                    ).fetchone()["c"]
                    or 0
                )
                if other_active == 0 and other_open == 0:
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
                        ) VALUES (?, ?, ?, 'LEVEL4A_BARRIER', ?, 'STAGE1_BLIND', ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                        """,
                        (
                            brev_id,
                            question_id,
                            node_id,
                            session_id or f"comp_{node_id}",
                            f"Barrier Proof ({fid})",
                            node_spec_rev,
                            str(barrier_proof_md).strip(),
                            col_b,
                            json.dumps(clean_obs_ids, ensure_ascii=False),
                            candidate_rel_path,
                            node_snap_path,
                            brev_id,
                            now,
                            now,
                        ),
                    )
                    created_lemma_review_ids.append(brev_id)
                other_active = count_active_shovels_in_family(conn, fid)
                other_open = int(
                    conn.execute(
                        "SELECT COUNT(*) AS c FROM tree_frontier_leads WHERE family_id = ? AND status = 'OPEN'",
                        (fid,),
                    ).fetchone()["c"]
                    or 0
                )
                if other_active == 0 and other_open == 0:
                    conn.execute(
                        "UPDATE method_families SET family_status = 'ARCHIVED', slot_quota = 0 WHERE family_id = ?",
                        (fid,),
                    )

        if wave_hibernation and str(node["pending_handoff_reason"] or "").endswith(":SALVAGE"):
            sealed = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
            salvage_id = enqueue_salvage_review(conn, sealed, now)
            if salvage_id:
                created_lemma_review_ids.append(salvage_id)

        if tool_pain_point and str(tool_pain_point).strip():
            _enqueue_pain_point(conn, question_id, node_id, str(tool_pain_point).strip(), now)

        created_alert_id = _record_ambiguous_spec_alert(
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

    # 先触发脉冲研讨会检查与三道停工锁（若本班正好触发研讨会，则开会期自动暂停新 SPAWN_PAIR）
    opened_conf = check_and_open_wave_conference(conn, question_id=question_id)
    evaluate_subproblem_locks(conn, question_id=question_id)

    # 未触发开会且未停工时，原子从前沿池补槽拉起下一把铲子
    spawned_next: list[dict[str, Any]] = []
    if opened_conf is None and not wave_hibernation and not is_pruned_drain:
        spawned_next = reconcile_tree_frontier_spawns(conn, workspace_root=workspace_root, question_id=question_id)

    parts = [f"节点 {node_id} 已封存落库（状态 {target_status}，去向 {next_act}，追加 {len(inserted_dead_end_ids)} 条 dead_ends）"]
    if created_lemma_review_ids:
        parts.append(f"已异步提交 {len(created_lemma_review_ids)} 份盲审稿 {created_lemma_review_ids}")
    if created_leads:
        parts.append(f"向学派树 {fid} 前沿池写入 {len(created_leads)} 条待挖方向")
    if spawned_next:
        parts.append(f"原子预认领并拉起 {len(spawned_next)} 把后继铲子 {[s['node_id'] for s in spawned_next]}")
    if created_gap_id:
        parts.append(f"已写入引理悬赏 {created_gap_id}")
    if notified_ancestor_nodes:
        parts.append(f"已向 {len(notified_ancestor_nodes)} 把在途后代铲子广播祖先证伪预警")
    if opened_conf is not None:
        parts.append(f"子题 {question_id} 已达波次阈值，自动开启脉冲研讨会 {opened_conf['conference_id']} (Wave {opened_conf['wave_no']})")

    return build_tool_receipt(
        conn=conn,
        tool_name="submit_node_handoff",
        question_id=question_id,
        node_id=node_id,
        next_step_guidance="；".join(parts) + "。",
        data={
            "node_id": node_id,
            "node_status": target_status,
            "tree_next_action": next_act,
            "briefing_sealed_at": now,
            "evidence_grade": grade,
            "inserted_dead_end_ids": inserted_dead_end_ids,
            "created_lemma_review_ids": created_lemma_review_ids,
            "created_frontier_leads": created_leads,
            "spawned_next_nodes": spawned_next,
            "created_gap_id": created_gap_id,
            "notified_ancestor_nodes": notified_ancestor_nodes,
            "ambiguous_spec_alert_id": created_alert_id,
            "opened_wave_conference": opened_conf,
            "has_sanitized_diff": bool(sanitized_diff),
        },
    )
