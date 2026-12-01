"""GreatWall Agent v0.4 Stage 2 三维品味终判、四出口精准分流与沉船引理打捞。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from .control_plane.delivery_freeze import finalize_stage3_closure_on_verifier_accept
from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.paper_capsule import freeze_l3_paper_capsule
from .control_plane.scheduler_rules import check_stage2_closure_gate_data
from .control_plane.subproblem_locks import evaluate_subproblem_locks, get_subproblem_active_spec_revision
from .db_schema import (
    ALLOWED_CLAIMED_EDGE_TYPES,
    ALLOWED_FINAL_VERDICTS,
    ALLOWED_GOAL_COVERAGES,
    ALLOWED_L3_ENTRY_KINDS,
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    rw_immediate_tx,
    utc_now_iso,
)
from .mcp_core_helpers import build_tool_receipt, enforce_role_tool_permission, next_prefixed_id
from .tools_verifier_helpers import (
    apply_revise_or_exhaust as _apply_revise_or_exhaust,
    archive_to_l2_and_seal as _archive_to_l2_and_seal,
    composite_entries,
    enqueue_exploit_ticket_if_present,
    fulfill_open_gaps_and_wake_branches,
    is_local_lemma_review,
    record_publication_citations,
    record_verifier_ambiguous_alert,
    require_non_self_review as _require_non_self_review,
    require_unclosed_stage2,
    review_author,
    validate_library_citations,
    validate_review_score,
)

_ACCEPT_VERDICTS = ("ACCEPT", "ACCEPT_NARROWED")
_MIN_RIGOR = 7
_MIN_PEAK_SCORE = 7
_MIN_OVERALL = 7.0


def _stage3_final_audit(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    fv: str,
    target_did: str,
    revision_requests: list[str] | None,
    abstract_md: str,
    now: str,
) -> dict[str, Any]:
    """Stage 3 不可变冻结目录一步原子终签或退修。"""
    if fv in _ACCEPT_VERDICTS:
        closed = finalize_stage3_closure_on_verifier_accept(conn, target_delivery_id=target_did)
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage2_unblind_verdict",
            question_id="ALL",
            next_step_guidance=f"五件套冻结包 {target_did} 已通过终核并原子结项（CLOSED_VERIFIED），全卷子题已置 CLOSED！",
            data={"mode": "STAGE3_FINAL_AUDIT", **closed},
        )
    rev_notes = "; ".join(str(x) for x in (revision_requests or []) if str(x).strip()) or str(abstract_md or "请修正边界表述与复现一致性")
    returned_to_stage2 = False
    next_closure_status = "REVISION_REQUESTED"
    with rw_immediate_tx(conn):
        closure = conn.execute("SELECT * FROM project_closure_state WHERE id = 1").fetchone()
        if closure is None or str(closure["status"]) != "DELIVERY_EXPORTED":
            raise FailClosedError(ERR_LOCKED, "当前项目不处于 DELIVERY_EXPORTED 状态")
        if not target_did or target_did != str(closure["latest_delivery_id"] or ""):
            raise FailClosedError(ERR_CONFLICT, f"终核退修拦截：审定版本 {target_did!r} != 当前最新版本 {closure['latest_delivery_id']!r}")

        manifest_mode = "FULL"
        manifest_q_revs: dict[str, int] = {}
        frozen_raw = str(closure["frozen_delivery_dir_abs_path"] or "").strip()
        if frozen_raw:
            manifest_fp = Path(frozen_raw) / "delivery_manifest.json"
            if manifest_fp.is_file():
                try:
                    m_obj = json.loads(manifest_fp.read_text(encoding="utf-8"))
                    if isinstance(m_obj, dict):
                        manifest_mode = str(m_obj.get("delivery_mode") or manifest_mode).strip().upper()
                        if isinstance(m_obj.get("subproblem_spec_revisions"), dict):
                            manifest_q_revs = {str(k): int(v or 0) for k, v in m_obj["subproblem_spec_revisions"].items()}
                except Exception:
                    pass

        gate_now = check_stage2_closure_gate_data(
            conn, mode=manifest_mode, human_aborted=(manifest_mode == "PARTIAL_ON_HUMAN_STOP")
        )
        stale_qs: list[str] = []
        if manifest_mode == "FULL":
            for qid_chk in gate_now.get("required_questions") or []:
                cur_q_rev = get_subproblem_active_spec_revision(conn, str(qid_chk))
                frozen_q_rev = manifest_q_revs.get(str(qid_chk), -1)
                if frozen_q_rev >= 0 and cur_q_rev != frozen_q_rev:
                    stale_qs.append(f"{qid_chk}(v{frozen_q_rev}->v{cur_q_rev})")
        if (not gate_now["closure_allowed"]) or stale_qs:
            returned_to_stage2 = True
            next_closure_status = "OPEN"

        cur = conn.execute(
            """
            UPDATE project_closure_state
            SET status = ?, verifier_final_audit_passed = 0, verifier_revision_notes = ?, updated_at = ?
            WHERE id = 1 AND status = 'DELIVERY_EXPORTED' AND latest_delivery_id = ?
            """,
            (next_closure_status, rev_notes[:2000], now, target_did),
        )
        if cur.rowcount != 1:
            raise FailClosedError(ERR_CONFLICT, f"终核退修版本冲突：{target_did!r} 状态已变更")
        if returned_to_stage2:
            conn.execute("UPDATE parse0_contract SET stage = 'STAGE2_EVOLVE', updated_at = ? WHERE contract_id = 'active'", (now,))
    return build_tool_receipt(
        conn=conn,
        tool_name="submit_stage2_unblind_verdict",
        question_id="ALL",
        next_step_guidance=(
            "检测到终核期间结项资格已因口径升版/变更失效，已退回 STAGE2_EVOLVE / OPEN 恢复探索补齐新口径成果。"
            if returned_to_stage2
            else "终核退修已置为 REVISION_REQUESTED，派回 library_chronicler 修正并重导新版本冻结包。"
        ),
        data={
            "mode": "STAGE3_FINAL_AUDIT",
            "delivery_id": target_did,
            "closure_status": next_closure_status,
            "returned_to_stage2": returned_to_stage2,
            "verifier_final_audit_passed": False,
            "revision_requests": revision_requests or [rev_notes],
        },
    )


def tool_submit_stage2_unblind_verdict(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    review_id: str,
    final_verdict: str,
    l3_entry_kind: str | None = None,
    goal_coverage: str | None = None,
    entry_tier: str | None = None,
    updates_baseline: bool = False,
    confirmed_supersedes_ids: list[str] | None = None,
    record_refuted_scope_to_l2: bool = False,
    duplicate_of_entry_id: str | None = None,
    delivery_notes_md: str = "",
    is_equivalent_reduction: bool = False,
    title: str = "",
    abstract_md: str = "",
    exact_verified_scope_md: str | None = None,
    exact_refuted_scope_md: str | None = None,
    narrowed_l2_title: str | None = None,
    revision_requests: list[str] | None = None,
    cross_draft_comparison_notes: str = "",
    fulfilled_gap_ids: list[str] | None = None,
    exploit_ticket_payload: dict[str, Any] | None = None,
    edge_type_overrides: dict[str, str] | None = None,
    novelty_score: int | None = None,
    significance_score: int | None = None,
    reviewer_comment_md: str = "",
    tags: list[str] | None = None,
    confirmed_citations: list[str] | None = None,
    ambiguous_spec_alert_md: str = "",
    workspace_root: str = "",
) -> dict[str, Any]:
    """Stage 2 三维品味终判与 Stage 3 不可变冻结目录一步原子终签。"""
    enforce_role_tool_permission(conn, caller_role, "submit_stage2_unblind_verdict", session_id=session_id)
    fv = str(final_verdict or "").strip().upper()
    if fv not in ALLOWED_FINAL_VERDICTS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 final_verdict={final_verdict!r}，仅允许 {sorted(ALLOWED_FINAL_VERDICTS)}")
    now = utc_now_iso()

    if str(review_id).startswith("STAGE3_FINAL_AUDIT:"):
        return _stage3_final_audit(
            conn,
            review_id=review_id,
            fv=fv,
            target_did=str(review_id).split(":", 1)[1].strip(),
            revision_requests=revision_requests,
            abstract_md=abstract_md,
            now=now,
        )

    rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
    if rev is None:
        raise FailClosedError(ERR_NOT_FOUND, f"审稿单 {review_id!r} 不存在")
    if str(rev["review_status"]) != "STAGE2_UNBLIND" or rev["stage1_locked_at"] is None:
        raise FailClosedError(ERR_LOCKED, f"审稿单 {review_id!r} 未处于 STAGE2_UNBLIND，不可下达终判")
    _require_non_self_review(session_id, str(rev["proposer_session_id"]), conn=conn, source_node_id=str(rev["source_node_id"] or ""))

    qid = str(rev["question_id"])
    bound_obs = json.loads(rev["bound_obs_ids_json"] or "[]")
    local_lemma = is_local_lemma_review(rev)
    composite = str(rev["source_type"]) == "COMPOSITE_FULL_GOAL"
    rigor = rev["rigor_score"]
    clean_refuted = str(exact_refuted_scope_md or "").strip()

    for field, score in (("novelty_score", novelty_score), ("significance_score", significance_score)):
        if score is not None:
            validate_review_score(field, score)
    overall: float | None = (
        round(0.40 * float(rigor) + 0.25 * float(novelty_score) + 0.35 * float(significance_score), 2)
        if (rigor is not None and novelty_score is not None and significance_score is not None)
        else None
    )

    if fv == "REJECT_DUPLICATE":
        dup = str(duplicate_of_entry_id or "").strip() or None
        item = {
            "review_id": review_id,
            "review_status": "CLOSED_DUPLICATE",
            "final_verdict": "REJECT_DUPLICATE",
            "duplicate_of_entry_id": dup,
            "reviewer_comment_md": str(reviewer_comment_md or "")[:1200],
            "created_at": now,
        }
        with rw_immediate_tx(conn):
            require_unclosed_stage2(conn, review_id)
            conn.execute(
                """
                UPDATE review_queue SET review_status = 'CLOSED_DUPLICATE', final_verdict = 'REJECT_DUPLICATE',
                    final_locked_at = ?, duplicate_of_entry_id = ?, novelty_score = ?, significance_score = ?, updated_at = ?
                WHERE review_id = ?
                """,
                (now, dup, novelty_score, significance_score, now, review_id),
            )
            if not local_lemma:
                conn.execute(
                    "UPDATE lineage_nodes SET node_status = 'SEALED', updated_at = ? WHERE node_id = ?",
                    (now, rev["source_node_id"]),
                )
            conn.execute(
                "UPDATE lineage_nodes SET pending_review_feedback_json = json_insert(pending_review_feedback_json, '$[#]', json(?)) WHERE node_id = ?",
                (json.dumps(item, ensure_ascii=False), rev["source_node_id"]),
            )
            enqueue_runtime_effect(
                conn,
                effect_key=f"review_duplicate:{review_id}",
                kind="DELIVER_BRANCH_NOTE",
                target_type="NODE",
                target_id=str(rev["source_node_id"]),
                payload={"node_id": str(rev["source_node_id"]), "note_id": f"dup_{review_id}", "note_md": f"投稿 {review_id} 被判与 {dup or '既有在役条目'} 实质重复，请改换科学问题或引用既有条目。", "urgent": False},
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage2_unblind_verdict",
            question_id=qid,
            next_step_guidance="查重退稿，审稿单已结案并挂未消费审稿反馈至源节点微仓库。",
            data={"review_id": review_id, "review_status": "CLOSED_DUPLICATE", "final_verdict": fv, "duplicate_of_entry_id": dup},
        )

    if fv == "VERIFIED_IN_TREE":
        if rigor is not None and int(rigor) < _MIN_RIGOR:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"VERIFIED_IN_TREE 要求 rigor_score >= {_MIN_RIGOR}（当前 {rigor}）；严密性不足请判 REVISE 或 REFUTED。",
            )
        receipt = str(reviewer_comment_md or "").strip() or "本树常规推进已通过 Stage 2 独立验真（未达中央 CORE L3 突破标准）。"
        l2_id: str | None = None
        with rw_immediate_tx(conn):
            require_unclosed_stage2(conn, review_id)
            conn.execute(
                """
                UPDATE review_queue SET review_status = 'CLOSED_TREE_VERIFIED', final_verdict = 'VERIFIED_IN_TREE',
                    final_locked_at = ?, novelty_score = ?, significance_score = ?, delivery_notes_md = ?, updated_at = ?
                WHERE review_id = ?
                """,
                (now, novelty_score, significance_score, str(delivery_notes_md or receipt)[:2000], now, review_id),
            )
            # 封存锁触发器已豁免这三列，可安全原子回写源节点微仓库；若原为阻塞 PENDING_REVIEW 则顺势封存
            conn.execute(
                """
                UPDATE lineage_nodes
                SET node_status = CASE WHEN node_status = 'PENDING_REVIEW' THEN 'SEALED' ELSE node_status END,
                    tree_verified = 1, verifier_receipt_md = ?, verified_review_id = ?, updated_at = ?
                WHERE node_id = ?
                """,
                (receipt[:2000], review_id, now, rev["source_node_id"]),
            )
            if bool(record_refuted_scope_to_l2) and clean_refuted:
                l2_id = _archive_to_l2_and_seal(
                    conn,
                    rev=rev,
                    l2_category="REFUTED",
                    title=str(narrowed_l2_title or "").strip() or f"[树内验真失灵边界] {rev['manuscript_title']}",
                    abstract_md=str(exact_refuted_scope_md or "").strip() or clean_refuted,
                    refuted_scope=clean_refuted,
                    now=now,
                    seal_source_node=False,
                    novelty_score=novelty_score,
                    significance_score=significance_score,
                    reviewer_comment_md=reviewer_comment_md,
                )
            exploit_tid = enqueue_exploit_ticket_if_present(
                conn, question_id=qid, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
            )
            ambig_aid = record_verifier_ambiguous_alert(
                conn, question_id=qid, review_id=review_id, alert_md=ambiguous_spec_alert_md, now=now
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage2_unblind_verdict",
            question_id=qid,
            next_step_guidance=(
                f"审稿单 {review_id} 判 VERIFIED_IN_TREE：已原子回写 [✅ Tree-Verified] 至源节点 {rev['source_node_id']} 微仓库"
                "（不写入 CORE L3、不重置无 L3 停滞计数）"
                + (f"，并同步归档失灵边界 {l2_id}" if l2_id else "")
                + "。"
            ),
            data={
                "review_id": review_id,
                "final_verdict": fv,
                "review_status": "CLOSED_TREE_VERIFIED",
                "source_node_id": str(rev["source_node_id"]),
                "tree_verified": 1,
                "verifier_receipt_md": receipt[:600],
                "verified_review_id": review_id,
                "created_l2_id": l2_id,
                "overall_score": overall,
                "exploit_ticket_id": exploit_tid,
                "ambiguous_spec_alert_id": ambig_aid,
            },
        )

    if fv == "REVISE":
        req_items = [str(x).strip() for x in (revision_requests or []) if str(x).strip()]
        if not req_items:
            raise FailClosedError(ERR_INVALID_INPUT, "Stage 2 判 REVISE 必须提供非空 revision_requests")
        with rw_immediate_tx(conn):
            require_unclosed_stage2(conn, review_id)
            conn.execute(
                "UPDATE review_queue SET novelty_score = ?, significance_score = ? WHERE review_id = ?",
                (novelty_score, significance_score, review_id),
            )
            r_info = _apply_revise_or_exhaust(conn, rev=rev, revision_items=req_items, reason_text="; ".join(req_items), now=now)
            exploit_tid = enqueue_exploit_ticket_if_present(
                conn, question_id=qid, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage2_unblind_verdict",
            question_id=qid,
            next_step_guidance=(
                "组合完备稿缺胶水引理，已写入可空节点 open_lemma_gaps（绝不误入 L2，也不打断原树）。"
                if r_info.get("composite_glue_gaps")
                else (
                    "局部引理一次性盲审未通过，意见已留档，原推进分支不受任何打断。"
                    if r_info.get("local_lemma_one_shot")
                    else (
                        f"同退修链已满 2 次退修（本次第 {r_info['revise_count']} 次），自动转 L2(UNRESOLVED_OBJECTION) {r_info.get('created_l2_id')}。"
                        if r_info["exhausted_to_l2"]
                        else f"Stage 2 判 REVISE（累计返工 {r_info['revise_count']} 次），已挂 REVISE_MANUSCRIPT 待办至源树前沿池。"
                    )
                )
            ),
            data={"review_id": review_id, "final_verdict": "REVISE", "exploit_ticket_id": exploit_tid, "overall_score": overall, **r_info},
        )

    if fv == "REFUTED":
        raise_scope = clean_refuted
        if not raise_scope:
            raise FailClosedError(ERR_INVALID_INPUT, "Stage 2 判 REFUTED 必须填写 exact_refuted_scope_md")
        with rw_immediate_tx(conn):
            require_unclosed_stage2(conn, review_id)
            conn.execute(
                """
                UPDATE review_queue SET review_status = 'CLOSED_REFUTED', final_verdict = 'REFUTED',
                    final_locked_at = ?, novelty_score = ?, significance_score = ?, updated_at = ?
                WHERE review_id = ?
                """,
                (now, novelty_score, significance_score, now, review_id),
            )
            l2_id = _archive_to_l2_and_seal(
                conn,
                rev=rev,
                l2_category="REFUTED",
                title=str(title or "").strip() or f"[证伪否定] {rev['manuscript_title']}",
                abstract_md=str(abstract_md or "").strip() or raise_scope,
                refuted_scope=raise_scope,
                now=now,
                seal_source_node=not local_lemma,
                novelty_score=novelty_score,
                significance_score=significance_score,
                reviewer_comment_md=reviewer_comment_md,
            )
            exploit_tid = enqueue_exploit_ticket_if_present(
                conn, question_id=qid, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage2_unblind_verdict",
            question_id=qid,
            next_step_guidance=f"Stage 2 判 REFUTED，已入库 L2 反例 {l2_id}。",
            data={"review_id": review_id, "final_verdict": "REFUTED", "created_l2_id": l2_id, "exploit_ticket_id": exploit_tid},
        )

    # ---- ACCEPT / ACCEPT_NARROWED：高价值突破入驻中央 CORE L3 ----
    kind_u = str(l3_entry_kind or "").strip().upper()
    cov_u = str(goal_coverage or "").strip().upper()
    if kind_u not in ALLOWED_L3_ENTRY_KINDS:
        raise FailClosedError(ERR_INVALID_INPUT, f"ACCEPT* 必须提供合法 l3_entry_kind {sorted(ALLOWED_L3_ENTRY_KINDS)}")
    if cov_u not in ALLOWED_GOAL_COVERAGES:
        raise FailClosedError(ERR_INVALID_INPUT, f"ACCEPT* 必须提供合法 goal_coverage {sorted(ALLOWED_GOAL_COVERAGES)}")
    req_tier = str(entry_tier or "CORE").strip().upper()
    if req_tier not in ("", "CORE"):
        raise FailClosedError(ERR_INVALID_INPUT, "ACCEPT* 入驻中央馆藏仅允许 entry_tier='CORE'（旧版由 supersedes 机制自动折叠）")

    if overall is None or float(rigor or 0) < _MIN_RIGOR or max(int(novelty_score or 0), int(significance_score or 0)) < _MIN_PEAK_SCORE or overall < _MIN_OVERALL:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"入驻中央 CORE L3 三维品味未达标：rigor={rigor}, novelty={novelty_score}, significance={significance_score}, "
            f"overall={overall}（硬要求 rigor>={_MIN_RIGOR} 且 novelty 或 significance>={_MIN_PEAK_SCORE} 且 overall>={_MIN_OVERALL}）。"
            "本树常规推进请改判 VERIFIED_IN_TREE。",
        )
    if composite and (fv != "ACCEPT" or cov_u != "FULL_GOAL"):
        raise FailClosedError(ERR_INVALID_INPUT, "组合完备稿录用须通过完整目标核验（ACCEPT、FULL_GOAL）")
    if (fv == "ACCEPT_NARROWED" or bool(is_equivalent_reduction)) and cov_u == "FULL_GOAL":
        raise FailClosedError(
            ERR_INVALID_INPUT,
            "防伪完成硬护栏：ACCEPT_NARROWED 或 is_equivalent_reduction=true 严禁标为 FULL_GOAL！请设为 PARTIAL_OR_LEMMA 或 EQUIVALENT_REDUCTION。",
        )

    clean_title = str(title or "").strip()
    clean_abs = str(abstract_md or "").strip()
    clean_scope = str(exact_verified_scope_md or "").strip()
    if not clean_title or len(clean_abs) < 40 or not clean_scope:
        raise FailClosedError(ERR_INVALID_INPUT, "ACCEPT* 必须填写非空 title、>=40 字独立 abstract_md 及 exact_verified_scope_md")
    if fv == "ACCEPT_NARROWED" and not clean_refuted:
        raise FailClosedError(ERR_INVALID_INPUT, "ACCEPT_NARROWED 必须提供 exact_refuted_scope_md 以同事务落库主命题越界边界 L2")

    rev_spec = int(rev["spec_revision"] or 0)
    created_narrowed_l2_id: str | None = None
    woken_gaps: list[dict[str, Any]] = []
    exploit_tid: str | None = None
    ambig_aid: str | None = None
    entry_id = ""
    capsule_dir_abs = ""
    capsule_manifest_obj: dict[str, Any] = {}
    superseded_ids: list[str] = []

    with rw_immediate_tx(conn):
        require_unclosed_stage2(conn, review_id)
        children = composite_entries(conn, rev) if composite else []
        citations = validate_library_citations(conn, [*(confirmed_citations or []), *(r["entry_id"] for r in children)])
        active_spec_rev = get_subproblem_active_spec_revision(conn, qid)
        if rev_spec < active_spec_rev and cov_u == "FULL_GOAL":
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"子题口径防伪完成硬护栏：该手稿绑定旧口径 v{rev_spec} < 子题 {qid} 当前生效口径 v{active_spec_rev}，禁止标为 FULL_GOAL！",
            )

        if isinstance(edge_type_overrides, dict):
            for ref_dst, new_etype in edge_type_overrides.items():
                nt = str(new_etype).strip().upper()
                if nt not in ALLOWED_CLAIMED_EDGE_TYPES:
                    raise FailClosedError(ERR_INVALID_INPUT, f"edge_type_overrides 包含非法边类型: {new_etype!r}")
                if bound_obs:
                    oph = ",".join("?" for _ in bound_obs)
                    conn.execute(
                        f"UPDATE epistemic_edges SET edge_type = ? WHERE edge_track = 'CLAIM_DECLARED' AND target_id = ? AND source_id IN ({oph})",
                        (nt, str(ref_dst), *bound_obs),
                    )

        conn.execute(
            """
            UPDATE review_queue SET review_status = 'CLOSED_ACCEPTED', final_verdict = ?, final_locked_at = ?,
                novelty_score = ?, significance_score = ?, delivery_notes_md = ?, updated_at = ?
            WHERE review_id = ?
            """,
            (fv, now, novelty_score, significance_score, str(delivery_notes_md or reviewer_comment_md or "")[:2000], now, review_id),
        )

        entry_id = next_prefixed_id(conn, "internal_research_ledger", "entry_id", "L3-")
        if workspace_root:
            capsule_dir_abs, capsule_manifest_obj = freeze_l3_paper_capsule(
                conn,
                workspace_root=workspace_root,
                review_row=rev,
                entry_id=entry_id,
                title=clean_title,
                abstract_md=clean_abs,
                exact_verified_scope_md=clean_scope,
                body_proof_or_code_md=str(rev["column_a_snapshot_md"] or ""),
                rigor_score=rigor,
                novelty_score=novelty_score,
                significance_score=significance_score,
                overall_score=overall,
                reviewer_comment_md=reviewer_comment_md,
            )

        conn.execute(
            """
            INSERT INTO internal_research_ledger(
                entry_id, question_id, ledger_type, l3_entry_kind, goal_coverage, l2_category,
                title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md,
                body_proof_or_code_md, bound_obs_ids_json, capsule_dir_abs_path, capsule_manifest_json,
                verified_review_id, verified_spec_revision, entry_tier, updates_baseline, is_active, created_at,
                author_node_id, author_branch_id, author_family_id, tags_json, cited_entries_json,
                rigor_score, novelty_score, significance_score, overall_score, reviewer_comment_md
            ) VALUES (?, ?, 'L3_VERIFIED', ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CORE', ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id,
                qid,
                kind_u,
                cov_u,
                clean_title,
                clean_abs,
                clean_scope,
                clean_refuted or None,
                str(rev["column_a_snapshot_md"] or ""),
                json.dumps(bound_obs, ensure_ascii=False),
                capsule_dir_abs,
                json.dumps(capsule_manifest_obj, ensure_ascii=False),
                review_id,
                rev_spec,
                int(bool(updates_baseline)),
                now,
                *review_author(conn, rev),
                json.dumps(tags or [], ensure_ascii=False),
                json.dumps(citations, ensure_ascii=False),
                rigor,
                novelty_score,
                significance_score,
                overall,
                str(reviewer_comment_md or "")[:2000],
            ),
        )

        from .tools_verifier_helpers import apply_stage2_core_and_supersedes

        tier_meta = apply_stage2_core_and_supersedes(
            conn,
            entry_id=entry_id,
            question_id=qid,
            rev=rev,
            confirmed_supersedes_ids=confirmed_supersedes_ids,
            delivery_notes_md=delivery_notes_md,
            session_id=session_id,
            now=now,
        )
        superseded_ids = tier_meta["superseded_entry_ids"]
        record_publication_citations(conn, entry_id, citations, session_id, composite=composite)

        if fv == "ACCEPT_NARROWED" and clean_refuted:
            created_narrowed_l2_id = _archive_to_l2_and_seal(
                conn,
                rev=rev,
                l2_category="REFUTED",
                title=str(narrowed_l2_title or "").strip() or f"[缩窄越界边界] {clean_title}",
                abstract_md=clean_refuted,
                refuted_scope=clean_refuted,
                now=now,
                seal_source_node=False,
                novelty_score=novelty_score,
                significance_score=significance_score,
                reviewer_comment_md=reviewer_comment_md,
            )

        if isinstance(edge_type_overrides, dict):
            for ref_dst, new_etype in edge_type_overrides.items():
                nt = str(new_etype).strip().upper()
                if ref_dst in citations:
                    if not composite:
                        conn.execute(
                            "UPDATE epistemic_edges SET edge_type = ? WHERE source_id = ? AND target_id = ? AND edge_track = 'CLAIM_DECLARED'",
                            (nt, entry_id, ref_dst),
                        )
                    continue
                conn.execute(
                    """
                    INSERT INTO epistemic_edges(edge_id, source_id, target_id, edge_track, edge_type, session_id, metadata_json, created_at)
                    VALUES (?, ?, ?, 'CLAIM_DECLARED', ?, ?, '{}', ?)
                    """,
                    (f"ce_{uuid.uuid4().hex[:12]}", entry_id, str(ref_dst), nt, session_id, now),
                )

        if not local_lemma:
            conn.execute(
                "UPDATE lineage_nodes SET node_status = 'SEALED', updated_at = ? WHERE node_id = ?",
                (now, str(rev["source_node_id"])),
            )

        # 唯入驻 CORE L3 时重置无 L3 停滞计数并排队刷新《馆藏生态地图》
        q_rev_row = conn.execute(
            "SELECT active_spec_revision FROM subproblem_runtime_state WHERE question_id = ?", (qid,)
        ).fetchone()
        active_q_rev = int(q_rev_row["active_spec_revision"] or 0) if q_rev_row else 0
        if bool(updates_baseline) and rev_spec >= active_q_rev:
            conn.execute(
                "UPDATE subproblem_runtime_state SET completed_nodes_since_last_l3 = 0, baseline_entry_id = ?, updated_at = ? WHERE question_id = ?",
                (entry_id, now, qid),
            )
        else:
            conn.execute(
                "UPDATE subproblem_runtime_state SET completed_nodes_since_last_l3 = 0, updated_at = ? WHERE question_id = ?",
                (now, qid),
            )
        enqueue_runtime_effect(
            conn,
            effect_key=f"refresh_archive_map:{qid}:{entry_id}",
            kind="REFRESH_ARCHIVE_MAP",
            target_type="QUESTION",
            target_id=qid,
            payload={
                "question_id": qid,
                "trigger_reason": "REFRESH_ARCHIVE_MAP",
                "new_core_l3_entry_id": entry_id,
                "superseded_entry_ids": superseded_ids,
            },
        )
        woken_gaps = fulfill_open_gaps_and_wake_branches(
            conn, question_id=qid, fulfilled_gap_ids=fulfilled_gap_ids, fulfilled_by_l3_id=entry_id, now=now
        )
        exploit_tid = enqueue_exploit_ticket_if_present(
            conn, question_id=qid, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
        )
        ambig_aid = record_verifier_ambiguous_alert(
            conn, question_id=qid, review_id=review_id, alert_md=ambiguous_spec_alert_md, now=now
        )

    lock_eval = evaluate_subproblem_locks(conn, question_id=qid)

    return build_tool_receipt(
        conn=conn,
        tool_name="submit_stage2_unblind_verdict",
        question_id=qid,
        next_step_guidance=(
            f"审稿单 {review_id} 终判 {fv}，已入驻中央 CORE L3 {entry_id}（{kind_u}/{cov_u}/v{rev_spec}，overall={overall}）"
            + (f" 并固化不可变胶囊 {capsule_dir_abs}" if capsule_dir_abs else "")
            + (f"，折叠被取代旧版 {superseded_ids}" if superseded_ids else "")
            + (f"，同步归档越界边界 {created_narrowed_l2_id}" if created_narrowed_l2_id else "")
            + (f"，核销并唤醒 {len(woken_gaps)} 条悬赏缺口" if woken_gaps else "")
            + "；已重置无 L3 停滞计数并排队 REFRESH_ARCHIVE_MAP。"
        ),
        data={
            "review_id": review_id,
            "final_verdict": fv,
            "created_l3_id": entry_id,
            "capsule_dir_abs_path": capsule_dir_abs,
            "capsule_manifest": capsule_manifest_obj,
            "created_narrowed_l2_id": created_narrowed_l2_id,
            "l3_entry_kind": kind_u,
            "goal_coverage": cov_u,
            "entry_tier": "CORE",
            "updates_baseline": int(bool(updates_baseline)),
            "superseded_entry_ids": superseded_ids,
            "overall_score": overall,
            "verified_spec_revision": rev_spec,
            "fulfilled_gaps": woken_gaps,
            "exploit_ticket_id": exploit_tid,
            "ambiguous_spec_alert_id": ambig_aid,
            "subproblem_lock_eval": lock_eval.get("evaluated", []),
        },
    )


def tool_propose_salvaged_lemma(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    source_node_id: str,
    question_id: str,
    title: str,
    abstract_md: str,
    self_contained_proof_md: str,
    scope_notes_md: str = "",
    bound_obs_ids: list[str] | None = None,
    column_a_self_contained_proof_md: str | None = None,
    column_b_scope_notes_md: str | None = None,
) -> dict[str, Any]:
    """沉船引理打捞：从废稿或已归档节点提取独立严密局部引理，新建 STAGE1_BLIND 交异会话复验。"""
    enforce_role_tool_permission(conn, caller_role, "propose_salvaged_lemma", session_id=session_id)
    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (source_node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"源节点 {source_node_id!r} 不存在")
    if str(node["question_id"]) != str(question_id):
        raise FailClosedError(ERR_INVALID_INPUT, f"question_id 与源节点不匹配 ({question_id!r} != {node['question_id']!r})")
    if str(node["node_status"]) in ("ACTIVE_REVISING", "EXPLORING", "PENDING_REVIEW"):
        raise FailClosedError(
            ERR_LOCKED,
            f"AUDITOR_SALVAGE_FORBIDDEN: 源节点 {source_node_id!r} 当前处于 {node['node_status']}，严禁打捞在研或返工中分支！",
        )

    # 兼容旧键名回退
    proof = str(self_contained_proof_md or column_a_self_contained_proof_md or "").strip()
    scope_notes = str(scope_notes_md or column_b_scope_notes_md or "").strip()
    clean_obs = [str(o).strip() for o in (bound_obs_ids or []) if str(o).strip()]
    for oid in clean_obs:
        if conn.execute("SELECT 1 FROM observations WHERE obs_id = ?", (oid,)).fetchone() is None:
            raise FailClosedError(ERR_NOT_FOUND, f"绑定观测 {oid!r} 不存在")
    if not str(title or "").strip() or not proof:
        raise FailClosedError(ERR_INVALID_INPUT, "title 与 self_contained_proof_md 不能为空")
    clean_abs = str(abstract_md or "").strip()
    if len(clean_abs) < 40:
        raise FailClosedError(ERR_INVALID_INPUT, "打捞引理须提供 >=40 字独立摘要 abstract_md")

    rev_id = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
    node_spec = int(node["spec_revision"] or 0)
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conn.execute(
            """
            INSERT INTO review_queue(
                review_id, question_id, source_node_id, source_type, proposer_session_id,
                review_status, manuscript_title, spec_revision, column_a_snapshot_md, column_b_snapshot_md,
                bound_obs_ids_json, artifact_rel_path, artifact_snapshot_abs_path,
                manuscript_lineage_key, non_blocking, sanitized_code_diff_md, created_at, updated_at
            ) VALUES (?, ?, ?, 'AUDITOR_SALVAGED_LEMMA', ?, 'STAGE1_BLIND', ?, ?, ?, ?, ?, ?, ?, ?, 1, '', ?, ?)
            """,
            (
                rev_id,
                question_id,
                source_node_id,
                str(session_id or f"auditor_{uuid.uuid4().hex[:6]}"),
                title.strip(),
                node_spec,
                proof,
                f"摘要：{clean_abs}\n\n适用范围：{scope_notes or '（见正文）'}",
                json.dumps(clean_obs, ensure_ascii=False),
                node["candidate_rel_path"],
                node["retained_snapshot_abs_path"],
                rev_id,
                now,
                now,
            ),
        )

    return build_tool_receipt(
        conn=conn,
        tool_name="propose_salvaged_lemma",
        question_id=question_id,
        next_step_guidance=f"沉船遗产引理已建独立盲审单 {rev_id}（STAGE1_BLIND），须由另一独立 library_verifier 会话在空白沙箱复验通过后入 L3。",
        data={"created_review_id": rev_id, "source_node_id": source_node_id, "review_status": "STAGE1_BLIND"},
    )