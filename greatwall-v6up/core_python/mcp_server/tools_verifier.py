"""GreatWall Agent v0.4.2-alpha.2 颠倒双盲审 Stage 1（编辑部价值横评）与审稿官工具统一入口。

Stage 1 (`STAGE1_TRIAGE` · 零沙箱 / 零原生工具 / 零终端)：
- `get_triage_manuscript_and_peers`：分页拉取投稿正文与紧凑全馆索引，单次回执严格硬控 < 28 KB 杜绝 DSH Spill 死锁；
- `submit_stage1_triage_decision`：严守 Assume-True 价值假设、原题因果相关性与反先例级联，锁定 `candidate_tier(CORE_L3|TREE_VERIFIED)`、
  `N/S` 及 1–3 条精确可证伪 `claims_to_verify` 后立即结回合送入全新的 Stage 2 盲化红队会话。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .control_plane.subproblem_locks import get_subproblem_active_spec_revision
from .db_schema import (
    ALLOWED_CANDIDATE_TIERS,
    ALLOWED_TRIAGE_VERDICTS,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    rw_immediate_tx,
    utc_now_iso,
)
from .mcp_core_helpers import build_tool_receipt, enforce_role_tool_permission
from .tools_verifier_helpers import (
    apply_revise_or_exhaust as _apply_revise_or_exhaust,
    archive_to_l2_and_seal as _archive_to_l2_and_seal,
    record_verifier_ambiguous_alert as _maybe_record_verifier_ambiguous_alert,
    require_non_self_review as _require_non_self_review,
    is_local_lemma_review,
    validate_review_score,
)

_MAX_TRIAGE_PAYLOAD_BYTES = 26500
_MAX_PAPER_PAGE_CHARS = 16000
_MIN_PAPER_PAGE_CHARS = 1000


def _compact_str(text: Any, limit: int) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else (s[: max(1, limit - 1)] + "…")


def _build_compact_triage_peers(conn: sqlite3.Connection, qid: str, review_id: str) -> dict[str, Any]:
    """构造严格控制体积的同题全馆紧凑索引（每条 < 180 B），供 Stage 1 零沙箱编辑部查重与横评。"""
    q_row = conn.execute(
        "SELECT question_goal_md FROM subproblem_runtime_state WHERE question_id = ?",
        (qid,),
    ).fetchone()
    p0 = conn.execute(
        "SELECT goal_and_completion_md, latest_ruling_summary_md FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    question_goal_md = (
        str(q_row["question_goal_md"] or "").strip() if q_row else ""
    ) or (str(p0["goal_and_completion_md"] or "").strip() if p0 else "")
    latest_ruling_summary_md = str(p0["latest_ruling_summary_md"] or "").strip() if p0 else ""

    peer_l3 = [
        {
            "entry_id": str(r["entry_id"]),
            "kind": str(r["l3_entry_kind"] or ""),
            "cov": str(r["goal_coverage"] or ""),
            "rev": int(r["verified_spec_revision"] or 0),
            "scores": f"R{r['rigor_score'] or '-'}/N{r['novelty_score'] or '-'}/S{r['significance_score'] or '-'}",
            "title": _compact_str(r["title"], 75),
            "scope": _compact_str(r["exact_verified_scope_md"] or r["abstract_md"], 90),
        }
        for r in conn.execute(
            """
            SELECT entry_id, l3_entry_kind, goal_coverage, verified_spec_revision,
                   rigor_score, novelty_score, significance_score, title, abstract_md, exact_verified_scope_md
            FROM internal_research_ledger
            WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
              AND COALESCE(entry_tier, 'CORE') = 'CORE' AND superseded_by_entry_id IS NULL
            ORDER BY significance_score DESC, entry_id ASC
            LIMIT 25
            """,
            (qid,),
        ).fetchall()
    ]
    peer_l2 = [
        {
            "entry_id": str(r["entry_id"]),
            "cat": str(r["l2_category"] or ""),
            "title": _compact_str(r["title"], 70),
            "refuted": _compact_str(r["exact_refuted_scope_md"], 80),
        }
        for r in conn.execute(
            """
            SELECT entry_id, l2_category, title, exact_refuted_scope_md
            FROM internal_research_ledger
            WHERE question_id = ? AND ledger_type = 'L2_FAILURE_RECORD' AND is_active = 1
            ORDER BY created_at DESC
            LIMIT 15
            """,
            (qid,),
        ).fetchall()
    ]
    open_gaps = [
        {
            "gap_id": str(r["gap_id"]),
            "tier": str(r["gap_tier"] or "NON_BLOCKING"),
            "stmt": _compact_str(r["formal_statement_md"], 110),
        }
        for r in conn.execute(
            """
            SELECT gap_id, gap_tier, formal_statement_md
            FROM open_lemma_gaps
            WHERE question_id = ? AND status = 'OPEN'
            ORDER BY CASE WHEN gap_tier = 'LOAD_BEARING' THEN 0 ELSE 1 END, created_at ASC
            LIMIT 15
            """,
            (qid,),
        ).fetchall()
    ]
    peer_in_review = [
        {
            "review_id": str(r["review_id"]),
            "status": str(r["review_status"]),
            "tier": str(r["candidate_tier"] or ""),
            "title": _compact_str(r["manuscript_title"], 80),
        }
        for r in conn.execute(
            """
            SELECT review_id, review_status, candidate_tier, manuscript_title
            FROM review_queue
            WHERE question_id = ? AND review_id != ?
              AND review_status IN ('STAGE1_TRIAGE', 'STAGE2_BLIND_VERIFY')
            ORDER BY created_at ASC
            LIMIT 15
            """,
            (qid, review_id),
        ).fetchall()
    ]
    from .tools_topic_surveys import list_active_surveys_for_question

    peer_surveys = [
        {
            "survey_id": str(r.get("survey_id") or ""),
            "topic_slug": str(r.get("topic_slug") or ""),
            "title": _compact_str(r.get("title"), 90),
            "summary": _compact_str(r.get("one_line_summary"), 140),
        }
        for r in list_active_surveys_for_question(conn, qid, limit=8)
    ]
    return {
        "question_goal_md": question_goal_md[:4000],
        "latest_ruling_summary_md": latest_ruling_summary_md[:1200],
        "peer_core_l3_catalog": peer_l3,
        "peer_l2_catalog": peer_l2,
        "peer_surveys": peer_surveys,
        "open_lemma_gaps": open_gaps,
        "peer_in_review": peer_in_review,
    }


def tool_get_triage_manuscript_and_peers(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    review_id: str,
    paper_offset: int = 0,
    paper_limit: int = _MAX_PAPER_PAGE_CHARS,
) -> dict[str, Any]:
    """Stage 1 编辑部价值横评：纯只读、零沙箱、分页硬控 < 28 KB 拉取投稿正文与全馆紧凑参考。"""
    enforce_role_tool_permission(conn, caller_role, "get_triage_manuscript_and_peers", session_id=session_id)
    rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
    if rev is None:
        raise FailClosedError(ERR_NOT_FOUND, f"审稿单 {review_id!r} 不存在")
    if str(rev["review_status"]) != "STAGE1_TRIAGE":
        raise FailClosedError(
            ERR_LOCKED,
            f"审稿单 {review_id!r} 当前状态为 {rev['review_status']}，Stage 1 编辑部横评仅限 STAGE1_TRIAGE",
        )
    _require_non_self_review(session_id, str(rev["proposer_session_id"]), conn=conn, source_node_id=str(rev["source_node_id"] or ""))

    qid = str(rev["question_id"])
    full_paper = str(rev["column_a_snapshot_md"] or "")
    total_chars = len(full_paper)
    eff_offset = max(0, int(paper_offset or 0))
    eff_limit = max(_MIN_PAPER_PAGE_CHARS, min(_MAX_PAPER_PAGE_CHARS, int(paper_limit or _MAX_PAPER_PAGE_CHARS)))

    src_node = conn.execute(
        "SELECT node_id, family_id, branch_id, generation FROM lineage_nodes WHERE node_id = ?",
        (rev["source_node_id"],),
    ).fetchone()
    active_spec_rev = get_subproblem_active_spec_revision(conn, qid)
    rev_spec = int(rev["spec_revision"] or 0)

    data: dict[str, Any] = {
        "review_id": review_id,
        "question_id": qid,
        "source_type": str(rev["source_type"]),
        "manuscript_title": str(rev["manuscript_title"] or ""),
        "spec_revision": rev_spec,
        "active_spec_revision": active_spec_rev,
        "paper_offset": eff_offset,
        "paper_total_chars": total_chars,
    }
    if eff_offset == 0:
        data.update(
            {
                "author_family_id": str(src_node["family_id"] or "") if src_node else "",
                "author_node_id": str(rev["source_node_id"] or ""),
                "author_generation": int(src_node["generation"] or 1) if src_node else 1,
                "declared_citations": json.loads(rev["declared_citations_json"] or "[]"),
                "declared_supersedes": json.loads(rev["declared_supersedes_json"] or "[]"),
                "bound_obs_ids": json.loads(rev["bound_obs_ids_json"] or "[]"),
                "capsule_api_preview": _compact_str(rev["capsule_api_md"], 600),
                "chief_audit_focus_md": str(rev["chief_audit_focus_md"] or "")[:600],
                **_build_compact_triage_peers(conn, qid, review_id),
            }
        )

    # 精确字节预算裁剪：保证单次 JSON 回执总字节严格 < 28 KB，彻底杜绝无 read 工具时的 DSH Spill 死锁
    base_bytes = len(json.dumps(data, ensure_ascii=False).encode("utf-8"))
    avail_bytes = max(1200, _MAX_TRIAGE_PAYLOAD_BYTES - base_bytes)
    chunk = full_paper[eff_offset : eff_offset + eff_limit]
    while len(chunk.encode("utf-8")) > avail_bytes and len(chunk) > 256:
        cut = max(256, int(len(chunk) * avail_bytes / max(1, len(chunk.encode("utf-8"))) * 0.92))
        chunk = chunk[:cut]
    next_offset = eff_offset + len(chunk)
    has_more = next_offset < total_chars
    data["paper_md_chunk"] = chunk
    data["paper_chunk_chars"] = len(chunk)
    data["paper_has_more"] = has_more
    data["next_paper_offset"] = next_offset if has_more else None

    guidance = (
        f"当前仅返回第 {eff_offset}–{next_offset}/{total_chars} 字符，请继续调用 get_triage_manuscript_and_peers(review_id='{review_id}', paper_offset={next_offset}) 翻阅正文续页。"
        if has_more
        else "已完整拉取正文与同题全馆索引（含 CORE L3、L2 反例与已发布专题综述 peer_surveys；如需展开被取代旧版或精读条目请调 get_library_overview / get_library_entry）。"
        "请基于 Assume-True（只假定技术成立，绝不禁止按实质科学增量拒稿！）做独立编辑部横评：若稿件属自我套娃审计、复述已知/综述既定事实或边角微调，应果断 REJECT_LOW_VALUE / REJECT_DUPLICATE，勿将 TREE_VERIFIED 当免拒通道；调 submit_stage1_triage_decision 锁定初筛裁决并结束本回合。"
    )
    return build_tool_receipt(
        conn=conn,
        tool_name="get_triage_manuscript_and_peers",
        question_id=qid,
        next_step_guidance=guidance,
        data=data,
    )


def tool_submit_stage1_triage_decision(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    review_id: str,
    question_id: str,
    triage_verdict: str,
    novelty_score: int,
    significance_score: int,
    triage_rationale_md: str,
    candidate_tier: str = "",
    claims_to_verify: list[dict[str, Any]] | None = None,
    duplicate_of_entry_id: str | None = None,
    confirmed_supersedes_ids: list[str] | None = None,
    fulfilled_gap_ids: list[str] | None = None,
    delivery_notes_md: str = "",
    ambiguous_spec_alert_md: str = "",
) -> dict[str, Any]:
    """锁定 Stage 1 编辑部价值横评并立即结束当前会话（PASS_TO_VERIFY | REJECT_DUPLICATE | REJECT_LOW_VALUE）。"""
    enforce_role_tool_permission(conn, caller_role, "submit_stage1_triage_decision", session_id=session_id)
    rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
    if rev is None:
        raise FailClosedError(ERR_NOT_FOUND, f"审稿单 {review_id!r} 不存在")
    if rev["stage1_locked_at"] is not None or str(rev["review_status"]) != "STAGE1_TRIAGE":
        raise FailClosedError(ERR_LOCKED, f"STAGE1_TRIAGE_IMMUTABLE: {review_id!r} Stage 1 已锁定或已离队")
    if str(rev["question_id"]) != str(question_id):
        raise FailClosedError(ERR_INVALID_INPUT, f"question_id 不匹配：{question_id!r} != {rev['question_id']!r}")
    _require_non_self_review(session_id, str(rev["proposer_session_id"]), conn=conn, source_node_id=str(rev["source_node_id"] or ""))

    tv = str(triage_verdict or "").strip().upper()
    if tv not in ALLOWED_TRIAGE_VERDICTS:
        raise FailClosedError(ERR_INVALID_INPUT, f"triage_verdict 仅允许 {sorted(ALLOWED_TRIAGE_VERDICTS)}，实收 {triage_verdict!r}")
    validate_review_score("novelty_score", novelty_score)
    validate_review_score("significance_score", significance_score)
    rationale = str(triage_rationale_md or "").strip()
    if len(rationale) < 10:
        raise FailClosedError(ERR_INVALID_INPUT, "triage_rationale_md 必须提供 >= 10 字的价值横评依据")

    now = utc_now_iso()
    local_lemma = is_local_lemma_review(rev)

    if tv == "REJECT_DUPLICATE":
        dup_id = str(duplicate_of_entry_id or "").strip()
        if not dup_id:
            raise FailClosedError(ERR_INVALID_INPUT, "REJECT_DUPLICATE 必填在役撞车条目编号 duplicate_of_entry_id")
        dup_row = conn.execute(
            "SELECT entry_id FROM internal_research_ledger WHERE entry_id = ? AND ledger_type IN ('L3_VERIFIED', 'L2_FAILURE_RECORD') AND is_active = 1",
            (dup_id,),
        ).fetchone()
        if dup_row is None:
            raise FailClosedError(ERR_NOT_FOUND, f"duplicate_of_entry_id={dup_id!r} 不是有效的在役 L3 或 L2 条目")
        s1_json = json.dumps(
            {"triage_verdict": tv, "duplicate_of_entry_id": dup_id, "triage_rationale_md": rationale},
            ensure_ascii=False,
        )
        with rw_immediate_tx(conn):
            conn.execute(
                """
                UPDATE review_queue
                SET review_status = 'CLOSED_DUPLICATE', final_verdict = 'REJECT_DUPLICATE',
                    duplicate_of_entry_id = ?, novelty_score = ?, significance_score = ?,
                    stage1_ledger_json = ?, stage1_locked_at = ?, final_locked_at = ?,
                    delivery_notes_md = ?, updated_at = ?
                WHERE review_id = ?
                """,
                (dup_id, novelty_score, significance_score, s1_json, now, now, rationale[:2000], now, review_id),
            )
            if not local_lemma:
                conn.execute(
                    "UPDATE lineage_nodes SET node_status = CASE WHEN node_status = 'PENDING_REVIEW' THEN 'SEALED' ELSE node_status END, updated_at = ? WHERE node_id = ?",
                    (now, rev["source_node_id"]),
                )
            ambig_aid = _maybe_record_verifier_ambiguous_alert(
                conn, question_id=question_id, review_id=review_id, alert_md=ambiguous_spec_alert_md, now=now
            )
        from .control_plane.wave_engine import check_and_open_wave_conference

        check_and_open_wave_conference(conn, question_id=question_id)
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage1_triage_decision",
            question_id=question_id,
            next_step_guidance=f"Stage 1 零沙箱查重轻结案（与 {dup_id} 实质重复），本回合结束。",
            data={
                "review_id": review_id,
                "triage_verdict": tv,
                "review_status": "CLOSED_DUPLICATE",
                "duplicate_of_entry_id": dup_id,
                "ambiguous_spec_alert_id": ambig_aid,
            },
        )

    if tv == "REJECT_LOW_VALUE":
        s1_json = json.dumps({"triage_verdict": tv, "triage_rationale_md": rationale}, ensure_ascii=False)
        with rw_immediate_tx(conn):
            conn.execute(
                """
                UPDATE review_queue
                SET review_status = 'CLOSED_LOW_VALUE', final_verdict = 'REJECT_LOW_VALUE',
                    novelty_score = ?, significance_score = ?,
                    stage1_ledger_json = ?, stage1_locked_at = ?, final_locked_at = ?,
                    delivery_notes_md = ?, updated_at = ?
                WHERE review_id = ?
                """,
                (novelty_score, significance_score, s1_json, now, now, rationale[:2000], now, review_id),
            )
            if not local_lemma:
                conn.execute(
                    "UPDATE lineage_nodes SET node_status = CASE WHEN node_status = 'PENDING_REVIEW' THEN 'SEALED' ELSE node_status END, updated_at = ? WHERE node_id = ?",
                    (now, rev["source_node_id"]),
                )
            ambig_aid = _maybe_record_verifier_ambiguous_alert(
                conn, question_id=question_id, review_id=review_id, alert_md=ambiguous_spec_alert_md, now=now
            )
        from .control_plane.wave_engine import check_and_open_wave_conference

        check_and_open_wave_conference(conn, question_id=question_id)
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage1_triage_decision",
            question_id=question_id,
            next_step_guidance="Stage 1 零沙箱低价值/元审计轻结案（CLOSED_LOW_VALUE，不占用红队沙箱、不干扰主线），本回合结束。",
            data={
                "review_id": review_id,
                "triage_verdict": tv,
                "review_status": "CLOSED_LOW_VALUE",
                "novelty_score": novelty_score,
                "significance_score": significance_score,
                "ambiguous_spec_alert_id": ambig_aid,
            },
        )

    # PASS_TO_VERIFY：锁定 candidate_tier + N/S + 1–3 条精确可证伪 claims_to_verify
    tier = str(candidate_tier or "").strip().upper()
    if tier not in ALLOWED_CANDIDATE_TIERS:
        raise FailClosedError(ERR_INVALID_INPUT, f"PASS_TO_VERIFY 必填 candidate_tier ∈ {sorted(ALLOWED_CANDIDATE_TIERS)}，实收 {candidate_tier!r}")
    if tier == "CORE_L3":
        if significance_score <= 4:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"原题因果相关性铁律拦截：significance_score={significance_score} <= 4 严禁选 candidate_tier='CORE_L3'！脱离原题的元审计/局部工具请判 REJECT_LOW_VALUE。",
            )
        if max(novelty_score, significance_score) < 7:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"CORE_L3 候选要求 novelty_score >= 7 或 significance_score >= 7（当前 N={novelty_score}, S={significance_score}）；扎实本树常规推进请选 candidate_tier='TREE_VERIFIED'。",
            )
    else:
        if novelty_score > 6 or significance_score > 6:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"TREE_VERIFIED 候选要求 novelty_score <= 6 且 significance_score <= 6（当前 N={novelty_score}, S={significance_score}）；具跨派决策价值请选 candidate_tier='CORE_L3'。",
            )

    if not isinstance(claims_to_verify, list) or not (1 <= len(claims_to_verify) <= 3):
        raise FailClosedError(ERR_INVALID_INPUT, "PASS_TO_VERIFY 必须提炼 1–3 条精确可证伪的核心待验主张 claims_to_verify")
    clean_claims: list[dict[str, str]] = []
    for idx, raw_c in enumerate(claims_to_verify, 1):
        if not isinstance(raw_c, dict):
            raise FailClosedError(ERR_INVALID_INPUT, f"claims_to_verify[{idx - 1}] 必须为对象")
        stmt = str(raw_c.get("statement_md") or "").strip()
        if len(stmt) < 12:
            raise FailClosedError(ERR_INVALID_INPUT, f"claims_to_verify[{idx - 1}].statement_md 须 >= 12 字且为可证伪具体命题")
        cid = str(raw_c.get("claim_id") or "").strip() or f"C{idx}"
        if any(c["claim_id"] == cid for c in clean_claims):
            raise FailClosedError(ERR_INVALID_INPUT, f"待验主张编号 {cid} 重复，请为每条主张给出独立编号")
        clean_claims.append(
            {
                "claim_id": cid,
                "statement_md": stmt[:800],
                "falsification_check_md": str(raw_c.get("falsification_check_md") or "").strip()[:500],
            }
        )

    clean_sup = [str(s).strip() for s in (confirmed_supersedes_ids or []) if str(s).strip()]
    clean_gaps = [str(g).strip() for g in (fulfilled_gap_ids or []) if str(g).strip()]
    s1_payload = {
        "triage_verdict": tv,
        "candidate_tier": tier,
        "claims_to_verify": clean_claims,
        "triage_rationale_md": rationale[:2000],
        "confirmed_supersedes_ids": clean_sup,
        "fulfilled_gap_ids": clean_gaps,
        "delivery_notes_md": str(delivery_notes_md or "").strip()[:2000],
    }
    s1_json = json.dumps(s1_payload, ensure_ascii=False)
    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE review_queue
            SET review_status = 'STAGE2_BLIND_VERIFY',
                candidate_tier = ?,
                novelty_score = ?,
                significance_score = ?,
                stage1_ledger_json = ?,
                stage1_locked_at = ?,
                delivery_notes_md = ?,
                updated_at = ?
            WHERE review_id = ?
            """,
            (tier, novelty_score, significance_score, s1_json, now, str(delivery_notes_md or "").strip()[:2000], now, review_id),
        )
        ambig_aid = _maybe_record_verifier_ambiguous_alert(
            conn, question_id=question_id, review_id=review_id, alert_md=ambiguous_spec_alert_md, now=now
        )

    return build_tool_receipt(
        conn=conn,
        tool_name="submit_stage1_triage_decision",
        question_id=question_id,
        next_step_guidance=(
            f"Stage 1 编辑部价值横评已永久锁定（tier={tier}, N={novelty_score}, S={significance_score}, {len(clean_claims)} 条待验主张）并推送至 STAGE2_BLIND_VERIFY！"
            "本回合立即结束，宿主将自动拉起全新物理盲化异会话执行红队独立沙箱复验。"
        ),
        data={
            "review_id": review_id,
            "triage_verdict": tv,
            "review_status": "STAGE2_BLIND_VERIFY",
            "candidate_tier": tier,
            "novelty_score": novelty_score,
            "significance_score": significance_score,
            "claims_to_verify": clean_claims,
            "ambiguous_spec_alert_id": ambig_aid,
        },
    )


from .tools_verifier_stage2 import (  # noqa: F401, E402
    tool_get_blind_verify_sandbox,
    tool_submit_stage2_verify_verdict,
)
from .tools_verifier_merge import _stage3_final_audit  # noqa: F401, E402
