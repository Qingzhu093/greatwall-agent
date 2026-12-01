"""GreatWall Agent v0.4 中央图书馆·独立空白沙箱两阶段盲审（library_verifier 5 个窄工具）。

v0.4 四出口精准分流：
- ACCEPT / ACCEPT_NARROWED：三维品味达标的高价值突破入驻中央 CORE L3，替代旧版并重置无 L3 停滞计数；
- VERIFIED_IN_TREE：本树常规推进/局部微调，绝不写入 L3，仅原子回写源节点 [✅ Tree-Verified]；
- REVISE：组合完备稿缺胶水引理写可空节点悬赏；普通稿同退修链满 2 次（第 3 次）转 L2(UNRESOLVED_OBJECTION)；
- REJECT_DUPLICATE / REFUTED：查重退稿与实测证伪短路结案。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from .control_plane.blind_sandbox import stage_blind_review_sandbox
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
    ALLOWED_STAGE1_VERDICTS,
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
    build_peer_calibration_pack,
    composite_entries,
    enqueue_exploit_ticket_if_present,
    fulfill_open_gaps_and_wake_branches,
    is_local_lemma_review,
    record_publication_citations,
    record_verifier_ambiguous_alert as _maybe_record_verifier_ambiguous_alert,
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


def tool_get_blind_manuscript(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    review_id: str,
) -> dict[str, Any]:
    """Stage 1 盲态拉取：在独立空白沙箱中仅挂载手稿正文、脱敏代码/证明与客观 [Obs###]。"""
    enforce_role_tool_permission(conn, caller_role, "get_blind_manuscript", session_id=session_id)
    rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
    if rev is None:
        raise FailClosedError(ERR_NOT_FOUND, f"盲审单 {review_id!r} 不存在")
    if str(rev["review_status"]) != "STAGE1_BLIND":
        raise FailClosedError(ERR_LOCKED, f"盲审单 {review_id!r} 当前状态为 {rev['review_status']}，Stage 1 仅限 STAGE1_BLIND")
    _require_non_self_review(session_id, str(rev["proposer_session_id"]), conn=conn, source_node_id=str(rev["source_node_id"] or ""))

    staged = stage_blind_review_sandbox(conn, workspace_root=workspace_root, review_id=review_id)
    obs_ids = json.loads(rev["bound_obs_ids_json"] or "[]")
    obs_list: list[dict[str, Any]] = []
    if obs_ids:
        ph = ",".join("?" for _ in obs_ids)
        for o in conn.execute(
            f"SELECT obs_id, instrument_id, instrument_version, tier, obs_status, tracks_json, details_text, frozen_code_snapshot_path FROM observations WHERE obs_id IN ({ph})",
            tuple(obs_ids),
        ).fetchall():
            obs_list.append(
                {
                    "obs_id": str(o["obs_id"]),
                    "instrument_id": str(o["instrument_id"]),
                    "instrument_version": int(o["instrument_version"]),
                    "tier": str(o["tier"]),
                    "obs_status": str(o["obs_status"]),
                    "tracks": json.loads(o["tracks_json"] or "{}"),
                    "details": str(o["details_text"] or ""),
                    "code_snapshot_rel_path": f"obs_snapshots/{o['obs_id']}" if o["frozen_code_snapshot_path"] else None,
                }
            )

    rev_spec = int(rev["spec_revision"] or 0)
    return build_tool_receipt(
        conn=conn,
        tool_name="get_blind_manuscript",
        question_id=str(rev["question_id"]),
        next_step_guidance=(
            f"请按手稿绑定口径 spec_revision=v{rev_spec} 在独立空白沙箱实跑检验，排查结构漏洞并填写 Evidence Ledger；"
            "若主结论击穿但局部引理严密，可判 PARTIAL_PASS 推进至 Stage 2 由终判分流。"
        ),
        data={
            "review_id": review_id,
            "question_id": str(rev["question_id"]),
            "source_type": str(rev["source_type"]),
            "spec_revision": rev_spec,
            "manuscript_title": str(rev["manuscript_title"]),
            "column_a_snapshot_md": str(rev["column_a_snapshot_md"]),
            "sanitized_code_diff_md": str(rev["sanitized_code_diff_md"]),
            "observations": obs_list,
            "blind_sandbox_abs_path": staged["sandbox_abs_path"],
            "staged_files": staged["staged_files"],
        },
    )


def tool_submit_stage1_blind_ledger(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    review_id: str,
    question_id: str,
    ledger_items: list[dict[str, Any]],
    stage1_verdict: str,
    rigor_score: int,
    revision_or_refutation_reason: str | None = None,
    exact_refuted_scope_md: str | None = None,
    exploit_ticket_payload: dict[str, Any] | None = None,
    ambiguous_spec_alert_md: str = "",
) -> dict[str, Any]:
    """锁定 Stage 1 不可逆 Evidence Ledger，按 PASS / PARTIAL_PASS / REVISE / REFUTED 分流。"""
    enforce_role_tool_permission(conn, caller_role, "submit_stage1_blind_ledger", session_id=session_id)
    rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
    if rev is None:
        raise FailClosedError(ERR_NOT_FOUND, f"盲审单 {review_id!r} 不存在")
    if rev["stage1_locked_at"] is not None or str(rev["review_status"]) != "STAGE1_BLIND":
        raise FailClosedError(ERR_LOCKED, f"STAGE1_LEDGER_IMMUTABLE: {review_id!r} Stage 1 已锁定或已完结")
    if str(rev["question_id"]) != str(question_id):
        raise FailClosedError(ERR_INVALID_INPUT, f"question_id 不匹配：{question_id!r} != {rev['question_id']!r}")
    _require_non_self_review(session_id, str(rev["proposer_session_id"]), conn=conn, source_node_id=str(rev["source_node_id"] or ""))

    if not isinstance(ledger_items, list) or not ledger_items:
        raise FailClosedError(ERR_INVALID_INPUT, "ledger_items 必须为非空 Evidence Ledger 列表")
    for idx, it in enumerate(ledger_items):
        if not isinstance(it, dict) or not str(it.get("claim", "")).strip() or not str(it.get("evidence_location_and_quote", "")).strip():
            raise FailClosedError(ERR_INVALID_INPUT, f"ledger_items[{idx}] 缺少 claim 或 evidence_location_and_quote")

    sv = str(stage1_verdict or "").strip().upper()
    if sv not in ALLOWED_STAGE1_VERDICTS:
        raise FailClosedError(ERR_INVALID_INPUT, f"stage1_verdict 仅允许 {sorted(ALLOWED_STAGE1_VERDICTS)}，实收 {stage1_verdict!r}")

    now = utc_now_iso()
    validate_review_score("rigor_score", rigor_score)
    if sv in ("PASS", "PARTIAL_PASS") and rigor_score < _MIN_RIGOR:
        raise FailClosedError(ERR_INVALID_INPUT, f"{sv} 要求 rigor_score >= {_MIN_RIGOR}")
    if sv == "PASS" and any(item.get("is_verified") is False for item in ledger_items):
        raise FailClosedError(ERR_INVALID_INPUT, "主声称有未验证证据，局部严密时须用 PARTIAL_PASS，否则退修")
    ledger_json = json.dumps({"stage1_verdict": sv, "ledger_items": ledger_items}, ensure_ascii=False)

    if sv in ("PASS", "PARTIAL_PASS"):
        with rw_immediate_tx(conn):
            conn.execute(
                """
                UPDATE review_queue
                SET stage1_ledger_json = ?, stage1_locked_at = ?, rigor_score = ?, review_status = 'STAGE2_UNBLIND', updated_at = ?
                WHERE review_id = ?
                """,
                (ledger_json, now, rigor_score, now, review_id),
            )
            exploit_tid = enqueue_exploit_ticket_if_present(
                conn, question_id=question_id, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
            )
            ambig_aid = _maybe_record_verifier_ambiguous_alert(
                conn, question_id=question_id, review_id=review_id, alert_md=ambiguous_spec_alert_md, now=now
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage1_blind_ledger",
            question_id=question_id,
            next_step_guidance=(
                "Stage 1 盲审账本已锁定为 PARTIAL_PASS（主结论有缺口但局部引理严密）！"
                "请调 get_unblinded_manuscript_and_peers 进入 Stage 2，由三维品味自由裁决 ACCEPT_NARROWED / VERIFIED_IN_TREE。"
                if sv == "PARTIAL_PASS"
                else "Stage 1 盲审账本已永久锁定并 PASS！请立即调用 get_unblinded_manuscript_and_peers 进入 Stage 2 解盲横审。"
            ),
            data={"review_id": review_id, "stage1_verdict": sv, "rigor_score": rigor_score, "review_status": "STAGE2_UNBLIND", "exploit_ticket_id": exploit_tid, "ambiguous_spec_alert_id": ambig_aid},
        )

    if sv == "REVISE":
        reason = str(revision_or_refutation_reason or "").strip()
        if not reason:
            raise FailClosedError(ERR_INVALID_INPUT, "Stage 1 判 REVISE 必须提供具体可操作的 revision_or_refutation_reason")
        with rw_immediate_tx(conn):
            conn.execute(
                "UPDATE review_queue SET stage1_ledger_json = ?, stage1_locked_at = ?, rigor_score = ?, updated_at = ? WHERE review_id = ?",
                (ledger_json, now, rigor_score, now, review_id),
            )
            r_info = _apply_revise_or_exhaust(conn, rev=rev, revision_items=[reason], reason_text=reason, now=now)
            exploit_tid = enqueue_exploit_ticket_if_present(
                conn, question_id=question_id, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage1_blind_ledger",
            question_id=question_id,
            next_step_guidance=(
                "一次性局部引理盲审未通过，意见已留档，原推进分支不受任何打断。"
                if r_info.get("local_lemma_one_shot")
                else (
                    f"Stage 1 判 REVISE 但已满最大返工轮次，已归档 L2 ({r_info.get('created_l2_id')}) 并置 SEALED。"
                    if r_info["exhausted_to_l2"]
                    else f"Stage 1 判 REVISE（累计返工 {r_info['revise_count']} 次），已挂 REVISE_MANUSCRIPT 待办。"
                )
            ),
            data={"review_id": review_id, "stage1_verdict": "REVISE", "exploit_ticket_id": exploit_tid, **r_info},
        )

    reason = str(revision_or_refutation_reason or "").strip()
    scope_ref = str(exact_refuted_scope_md or "").strip()
    if not reason or not scope_ref:
        raise FailClosedError(ERR_INVALID_INPUT, "Stage 1 判 REFUTED 必须填写 revision_or_refutation_reason 与 exact_refuted_scope_md")
    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE review_queue
            SET stage1_ledger_json = ?, stage1_locked_at = ?, rigor_score = ?, final_locked_at = ?,
                review_status = 'CLOSED_REFUTED', final_verdict = 'REFUTED', updated_at = ?
            WHERE review_id = ?
            """,
            (ledger_json, now, rigor_score, now, now, review_id),
        )
        l2_id = _archive_to_l2_and_seal(
            conn,
            rev=rev,
            l2_category="REFUTED",
            title=f"[证伪否定] {rev['manuscript_title']}",
            abstract_md=reason,
            refuted_scope=scope_ref,
            now=now,
            seal_source_node=not is_local_lemma_review(rev),
            rigor_score=rigor_score,
        )
        exploit_tid = enqueue_exploit_ticket_if_present(
            conn, question_id=question_id, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
        )
    return build_tool_receipt(
        conn=conn,
        tool_name="submit_stage1_blind_ledger",
        question_id=question_id,
        next_step_guidance=f"Stage 1 实测证伪短路结案，已归档 {l2_id} (REFUTED)。",
        data={
            "review_id": review_id,
            "stage1_verdict": "REFUTED",
            "created_l2_id": l2_id,
            "node_status": "UNCHANGED" if is_local_lemma_review(rev) else "SEALED",
            "exploit_ticket_id": exploit_tid,
        },
    )


def tool_get_unblinded_manuscript_and_peers(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    review_id: str,
) -> dict[str, Any]:
    """Stage 2 解盲横审拉取（同题在役 CORE L3、OPEN 悬赏）或 Stage 3 冻结包终核。"""
    enforce_role_tool_permission(conn, caller_role, "get_unblinded_manuscript_and_peers", session_id=session_id)

    if str(review_id).startswith("STAGE3_FINAL_AUDIT:"):
        target_did = str(review_id).split(":", 1)[1].strip()
        closure = conn.execute("SELECT * FROM project_closure_state WHERE id = 1").fetchone()
        if closure is None or str(closure["status"]) != "DELIVERY_EXPORTED":
            raise FailClosedError(ERR_LOCKED, "当前项目未处于 DELIVERY_EXPORTED 待终核状态")
        if not target_did or target_did != str(closure["latest_delivery_id"] or ""):
            raise FailClosedError(
                ERR_CONFLICT,
                f"终核版本不匹配：请求 {target_did!r} != 当前最新导出版本 {closure['latest_delivery_id']!r}",
            )
        staged = stage_blind_review_sandbox(conn, workspace_root=workspace_root, review_id=review_id)
        l3_scopes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT entry_id, question_id, l3_entry_kind, goal_coverage, verified_spec_revision,
                       title, exact_verified_scope_md, exact_refuted_scope_md
                FROM internal_research_ledger
                WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1
                ORDER BY question_id, entry_id
                """
            ).fetchall()
        ]
        return build_tool_receipt(
            conn=conn,
            tool_name="get_unblinded_manuscript_and_peers",
            question_id="ALL",
            next_step_guidance="请在空白沙箱核查不可变冻结包五件套未夸大任何 L3 边界且复现一致，调 submit_stage2_unblind_verdict(ACCEPT) 将直接一步原子结项。",
            data={
                "mode": "STAGE3_FINAL_AUDIT",
                "review_id": review_id,
                "delivery_id": target_did,
                "delivery_sha256": str(closure["latest_delivery_sha256"]),
                "frozen_delivery_dir_abs_path": str(closure["frozen_delivery_dir_abs_path"] or ""),
                "blind_sandbox_abs_path": staged["sandbox_abs_path"],
                "staged_files": staged["staged_files"],
                "verified_l3_scopes": l3_scopes,
            },
        )

    rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
    if rev is None:
        raise FailClosedError(ERR_NOT_FOUND, f"审稿单 {review_id!r} 不存在")
    if str(rev["review_status"]) != "STAGE2_UNBLIND" or rev["stage1_locked_at"] is None:
        raise FailClosedError(ERR_LOCKED, f"审稿单 {review_id!r} 尚未通过并锁定 Stage 1 盲审，禁止提前解盲")
    _require_non_self_review(session_id, str(rev["proposer_session_id"]), conn=conn, source_node_id=str(rev["source_node_id"] or ""))

    qid = str(rev["question_id"])
    peer_l3 = [
        dict(r)
        for r in conn.execute(
            """
            SELECT entry_id, l3_entry_kind, goal_coverage, entry_tier, verified_spec_revision,
                   title, abstract_md, exact_verified_scope_md
            FROM internal_research_ledger
            WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
              AND COALESCE(entry_tier, 'CORE') = 'CORE' AND superseded_by_entry_id IS NULL
            ORDER BY entry_id
            """,
            (qid,),
        ).fetchall()
    ]
    open_gaps = [
        dict(r)
        for r in conn.execute(
            "SELECT gap_id, blocked_node_id, formal_statement_md, verification_spec_md FROM open_lemma_gaps WHERE question_id = ? AND status = 'OPEN' AND gap_tier = 'LOAD_BEARING' ORDER BY created_at ASC",
            (qid,),
        ).fetchall()
    ]
    peer_in_review = [
        dict(r)
        for r in conn.execute(
            "SELECT review_id, source_type, review_status, manuscript_title FROM review_queue WHERE question_id = ? AND review_id != ? AND review_status IN ('STAGE1_BLIND', 'STAGE2_UNBLIND')",
            (qid, review_id),
        ).fetchall()
    ]
    fact_reads = [
        dict(r)
        for r in conn.execute(
            "SELECT source_id, target_id, edge_type, created_at FROM epistemic_edges WHERE source_id = ? AND edge_track = 'FACT_LOG' ORDER BY created_at ASC",
            (rev["source_node_id"],),
        ).fetchall()
    ]
    declared_edges = [
        dict(r)
        for r in conn.execute(
            "SELECT source_id, target_id, edge_type FROM epistemic_edges WHERE edge_track = 'CLAIM_DECLARED' AND source_id IN (SELECT obs_id FROM observations WHERE node_id = ?)",
            (rev["source_node_id"],),
        ).fetchall()
    ]

    active_spec_rev = get_subproblem_active_spec_revision(conn, qid)
    p0_rev_row = conn.execute("SELECT latest_ruling_summary_md FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    latest_ruling_summary = str(p0_rev_row["latest_ruling_summary_md"] or "") if p0_rev_row else ""
    rev_spec = int(rev["spec_revision"] or 0)
    spec_outdated = rev_spec < active_spec_rev

    ledger = json.loads(rev["stage1_ledger_json"] or "[]")
    ledger_items = ledger["ledger_items"] if isinstance(ledger, dict) else ledger
    composite = composite_entries(conn, rev) if rev["source_type"] == "COMPOSITE_FULL_GOAL" else []

    return build_tool_receipt(
        conn=conn,
        tool_name="get_unblinded_manuscript_and_peers",
        question_id=qid,
        next_step_guidance=(
            f"注意：该手稿绑定旧口径 v{rev_spec} < 本子题 {qid} 当前生效口径 v{active_spec_rev}，禁止标为 FULL_GOAL！"
            if spec_outdated
            else f"请结合三维品味（rigor / novelty / significance）与同题在役 CORE L3 及 {len(open_gaps)} 条 OPEN 悬赏，"
            "调 submit_stage2_unblind_verdict 下达终判：高价值突破 ACCEPT/ACCEPT_NARROWED，本树常规推进用 VERIFIED_IN_TREE。"
        ),
        data={
            "review_id": review_id,
            "question_id": qid,
            "source_type": str(rev["source_type"]),
            "spec_revision": rev_spec,
            "active_spec_revision": active_spec_rev,
            "spec_revision_outdated": spec_outdated,
            "latest_ruling_summary_md": latest_ruling_summary,
            "column_b_snapshot_md": str(rev["column_b_snapshot_md"]),
            "stage1_ledger": ledger_items,
            "rigor_score": rev["rigor_score"],
            "declared_citations": json.loads(rev["declared_citations_json"]),
            "declared_supersedes": json.loads(rev["declared_supersedes_json"] or "[]"),
            "peer_calibration_pack": build_peer_calibration_pack(conn, qid),
            "composite_entries_full": composite,
            "peer_l3_entries": peer_l3,
            "open_lemma_gaps": open_gaps,
            "peer_in_review": peer_in_review,
            "informational_fact_log_reads": fact_reads,
            "declared_reference_edges": declared_edges,
        },
    )


from .tools_verifier_stage2 import (  # noqa: F401, E402
    _stage3_final_audit,
    tool_propose_salvaged_lemma,
    tool_submit_stage2_unblind_verdict,
)