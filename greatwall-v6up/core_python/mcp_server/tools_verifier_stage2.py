"""GreatWall Agent v0.4.2-alpha.2 Stage 2 盲化定向红队沙箱验真与沉船引理打捞。

物理隔离原则：
- Stage 2 在全新独立空白会话中运行，彻底物理隐去作者、学派、Stage 1 的 N/S 分数、褒贬评语与 candidate_tier；
- 红队仅聚焦匿名双区沙箱 + Stage 1 提炼的 1–3 条 `claims_to_verify`（及退修重投的上轮硬伤清单），
  输出四态纯实证裁决（`VERIFIED_FULL | VERIFIED_NARROWED | NEEDS_CRITICAL_FIX | REFUTED`）；
- 由 `tools_verifier_merge.py` 确定性合流为最终归属。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .control_plane.blind_sandbox import stage_blind_review_sandbox
from .control_plane.blind_sanitize import collect_db_sensitive_ids, sanitize_blind_str
from .db_schema import (
    ALLOWED_VERIFY_VERDICTS,
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    utc_now_iso,
)
from .mcp_core_helpers import (
    build_tool_receipt,
    enforce_role_tool_permission,
    load_subproblem_constitution,
)
from .tools_verifier_helpers import (
    require_non_self_review as _require_non_self_review,
    validate_review_score,
)
from .tools_verifier_merge import _stage3_final_audit, merge_stage1_and_stage2_verdict

_REVISION_ITEM_SOFT_CHARS = 300
_REVISION_ITEM_HARD_CHARS = 1000


def tool_get_blind_verify_sandbox(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    review_id: str,
) -> dict[str, Any]:
    """Stage 2 盲化定向红队沙箱拉取（或 STAGE3_FINAL_AUDIT:<delivery_id> 不可变冻结包终核）。"""
    enforce_role_tool_permission(conn, caller_role, "get_blind_verify_sandbox", session_id=session_id)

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
        staged = stage_blind_review_sandbox(conn, workspace_root=workspace_root, review_id=review_id, reuse_if_ready=True)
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
        constitution = load_subproblem_constitution(conn, "ALL")
        return build_tool_receipt(
            conn=conn,
            tool_name="get_blind_verify_sandbox",
            question_id="ALL",
            next_step_guidance=(
                "请在空白沙箱核查不可变冻结包五件套未夸大任何 L3 边界且复现一致；"
                "通过请调 submit_stage2_verify_verdict(verify_verdict='VERIFIED_FULL') 一步原子结项，"
                "需退回重导请调 submit_stage2_verify_verdict(verify_verdict='NEEDS_CRITICAL_FIX', revision_requests=[...])。"
            ),
            data={
                "mode": "STAGE3_FINAL_AUDIT",
                "review_id": review_id,
                "delivery_id": target_did,
                "delivery_sha256": str(closure["latest_delivery_sha256"]),
                "question_goal_md": constitution["question_goal_md"],
                "latest_ruling_summary_md": constitution["latest_ruling_summary_md"],
                "frozen_delivery_dir_abs_path": str(closure["frozen_delivery_dir_abs_path"] or ""),
                "blind_sandbox_abs_path": staged["sandbox_abs_path"],
                "staged_files": staged["staged_files"],
                "verified_l3_scopes": l3_scopes,
            },
        )

    rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
    if rev is None:
        raise FailClosedError(ERR_NOT_FOUND, f"盲审单 {review_id!r} 不存在")
    if str(rev["review_status"]) != "STAGE2_BLIND_VERIFY" or rev["stage1_locked_at"] is None:
        raise FailClosedError(
            ERR_LOCKED,
            f"盲审单 {review_id!r} 当前状态为 {rev['review_status']}，Stage 2 红队验真仅限 STAGE2_BLIND_VERIFY",
        )
    _require_non_self_review(session_id, str(rev["proposer_session_id"]), conn=conn, source_node_id=str(rev["source_node_id"] or ""))

    staged = stage_blind_review_sandbox(conn, workspace_root=workspace_root, review_id=review_id, reuse_if_ready=True)
    db_sensitive_ids = collect_db_sensitive_ids(conn)
    obs_ids = json.loads(rev["bound_obs_ids_json"] or "[]")
    obs_list: list[dict[str, Any]] = []
    if obs_ids:
        ph = ",".join("?" for _ in obs_ids)
        for o in conn.execute(
            f"SELECT obs_id, instrument_id, instrument_version, tier, obs_status, tracks_json, details_text, frozen_code_snapshot_path FROM observations WHERE obs_id IN ({ph})",
            tuple(obs_ids),
        ).fetchall():
            details_raw = sanitize_blind_str(str(o["details_text"] or ""), extra_ids=db_sensitive_ids)
            tracks_raw = str(o["tracks_json"] or "{}")
            tracks_obj: Any = json.loads(tracks_raw) if len(tracks_raw) <= 1600 else {"_truncated": True, "hint": "完整观测轨迹请直接 read 沙箱内 observations.json"}
            obs_list.append(
                {
                    "obs_id": str(o["obs_id"]),
                    "instrument_id": str(o["instrument_id"]),
                    "instrument_version": int(o["instrument_version"]),
                    "tier": str(o["tier"]),
                    "obs_status": str(o["obs_status"]),
                    "tracks": tracks_obj,
                    "details_preview": details_raw[:320] + ("…(完整见 observations.json)" if len(details_raw) > 320 else ""),
                    "code_snapshot_rel_path": f"submission/obs_snapshots/{o['obs_id']}" if o["frozen_code_snapshot_path"] else None,
                }
            )

    try:
        s1_obj = json.loads(rev["stage1_ledger_json"] or "{}")
        if not isinstance(s1_obj, dict):
            s1_obj = {}
    except Exception:
        s1_obj = {}
    raw_claims = s1_obj.get("claims_to_verify") or []
    sanitized_claims = [
        {
            "claim_id": str(c.get("claim_id") or f"C{idx}"),
            "statement_md": sanitize_blind_str(str(c.get("statement_md") or ""), extra_ids=db_sensitive_ids),
            "falsification_check_md": sanitize_blind_str(str(c.get("falsification_check_md") or ""), extra_ids=db_sensitive_ids),
        }
        for idx, c in enumerate(raw_claims, 1)
        if isinstance(c, dict)
    ]

    prev_revision_requests: list[str] = []
    parent_rid = str(rev["revises_review_id"] or "").strip()
    if parent_rid:
        prow = conn.execute("SELECT revision_requests_json FROM review_queue WHERE review_id = ?", (parent_rid,)).fetchone()
        if prow is not None:
            try:
                parsed_prev = json.loads(prow["revision_requests_json"] or "[]")
                if isinstance(parsed_prev, list):
                    prev_revision_requests = [
                        sanitize_blind_str(str(x), extra_ids=db_sensitive_ids)
                        for x in parsed_prev
                        if str(x).strip()
                    ]
            except Exception:
                prev_revision_requests = []

    all_staged = list(staged.get("staged_files") or [])
    key_names = ("paper.md", "CLAIMS_TO_VERIFY.md", "INCREMENTAL_DIFF.md", "OMITTED_LARGE_DATA.md", "CAPSULE_API.md", "observations.json")
    prioritized = [f for f in all_staged if any(str(f).endswith(kn) for kn in key_names)]
    rest = [f for f in all_staged if f not in prioritized]
    compact_staged = (prioritized + rest)[:40]

    rev_spec = int(rev["spec_revision"] or 0)
    sanitized_title = sanitize_blind_str(str(rev["manuscript_title"] or ""), extra_ids=db_sensitive_ids)
    constitution = load_subproblem_constitution(conn, str(rev["question_id"]), max_goal_chars=2400, max_ruling_chars=1800)
    # 严守物理盲化与防 Spill（<18KB）：绝不返回 author_node_id / family_id / N / S / candidate_tier；完整正文与观测见沙箱磁盘！
    return build_tool_receipt(
        conn=conn,
        tool_name="get_blind_verify_sandbox",
        question_id=str(rev["question_id"]),
        next_step_guidance=(
            f"请严格针对 {len(sanitized_claims)} 条 claims_to_verify 在双区沙箱（submission/ 只读、reviewer_scratch/ 可写）独立复验"
            + (f"（退修重投请重点核对上轮 {len(prev_revision_requests)} 条硬伤与 submission/INCREMENTAL_DIFF.md）" if prev_revision_requests else "")
            + "；完整正文与观测记录请直接用 read 查看沙箱内 submission/paper.md 与 observations.json。"
            "核心机制成立仅需收窄成立域或声明模拟口径时请果断用 VERIFIED_NARROWED(R>=6)；"
            "完成后调用 submit_stage2_verify_verdict 提交纯实证裁决（confirmed_citations 留空即可，勿填 Obs-###）。"
        ),
        data={
            "review_id": review_id,
            "question_id": str(rev["question_id"]),
            "source_type": str(rev["source_type"]),
            "spec_revision": rev_spec,
            "question_goal_md": sanitize_blind_str(constitution["question_goal_md"], extra_ids=db_sensitive_ids),
            "latest_ruling_summary_md": sanitize_blind_str(constitution["latest_ruling_summary_md"], extra_ids=db_sensitive_ids),
            "manuscript_title": sanitized_title,
            "claims_to_verify": sanitized_claims,
            "is_revision_resubmission": bool(parent_rid),
            "previous_revision_requests": prev_revision_requests,
            "observations": obs_list,
            "blind_sandbox_abs_path": staged["sandbox_abs_path"],
            "staged_files": compact_staged,
            "staged_files_total_count": len(all_staged),
        },
    )


def tool_submit_stage2_verify_verdict(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    review_id: str,
    verify_verdict: str,
    question_id: str = "",
    ledger_items: list[dict[str, Any]] | None = None,
    rigor_score: int | None = None,
    l3_entry_kind: str | None = None,
    goal_coverage: str | None = None,
    updates_baseline: bool = False,
    is_equivalent_reduction: bool = False,
    narrowed_scope_still_substantive: bool = True,
    record_refuted_scope_to_l2: bool = False,
    title: str = "",
    abstract_md: str = "",
    exact_verified_scope_md: str | None = None,
    exact_refuted_scope_md: str | None = None,
    narrowed_l2_title: str | None = None,
    revision_requests: list[str] | None = None,
    salvage_target_md: str = "",
    salvage_assessment_md: str = "",
    reviewer_comment_md: str = "",
    tags: list[str] | None = None,
    confirmed_citations: list[str] | None = None,
    edge_type_overrides: dict[str, str] | None = None,
    exploit_ticket_payload: dict[str, Any] | None = None,
    ambiguous_spec_alert_md: str = "",
    workspace_root: str = "",
) -> dict[str, Any]:
    """Stage 2 盲化红队实证裁决（4 态）及 Stage 3 冻结包终签；内核与 Stage 1 锁定值原子合流。"""
    enforce_role_tool_permission(conn, caller_role, "submit_stage2_verify_verdict", session_id=session_id)
    now = utc_now_iso()

    if str(review_id).startswith("STAGE3_FINAL_AUDIT:"):
        return _stage3_final_audit(
            conn,
            review_id=review_id,
            verify_verdict=verify_verdict,
            target_did=str(review_id).split(":", 1)[1].strip(),
            revision_requests=revision_requests,
            abstract_md=abstract_md,
            reviewer_comment_md=reviewer_comment_md,
            now=now,
        )

    rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
    if rev is None:
        raise FailClosedError(ERR_NOT_FOUND, f"审稿单 {review_id!r} 不存在")
    if str(rev["review_status"]) != "STAGE2_BLIND_VERIFY" or rev["stage1_locked_at"] is None:
        raise FailClosedError(ERR_LOCKED, f"审稿单 {review_id!r} 未处于 STAGE2_BLIND_VERIFY，不可提交 Stage 2 裁决")
    if question_id and str(rev["question_id"]) != str(question_id):
        raise FailClosedError(ERR_INVALID_INPUT, f"question_id 不匹配：{question_id!r} != {rev['question_id']!r}")
    _require_non_self_review(session_id, str(rev["proposer_session_id"]), conn=conn, source_node_id=str(rev["source_node_id"] or ""))

    vv = str(verify_verdict or "").strip().upper()
    if vv not in ALLOWED_VERIFY_VERDICTS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 verify_verdict={verify_verdict!r}，仅允许 {sorted(ALLOWED_VERIFY_VERDICTS)}")
    validate_review_score("rigor_score", rigor_score)
    assert rigor_score is not None

    try:
        stage1_meta = json.loads(rev["stage1_ledger_json"] or "{}")
        if not isinstance(stage1_meta, dict):
            stage1_meta = {}
    except Exception:
        stage1_meta = {}

    s1_claim_ids = [
        str(c.get("claim_id") or f"C{idx}").strip()
        for idx, c in enumerate(stage1_meta.get("claims_to_verify") or [], 1)
        if isinstance(c, dict)
    ]
    if not isinstance(ledger_items, list) or not ledger_items:
        raise FailClosedError(ERR_INVALID_INPUT, "Stage 2 必须提供非空独立验真账本 ledger_items")
    normalized_ledger_items: list[dict[str, Any]] = []
    for idx, it in enumerate(ledger_items):
        if not isinstance(it, dict) or not str(it.get("claim", "")).strip() or not str(it.get("evidence_location_and_quote", "")).strip():
            raise FailClosedError(ERR_INVALID_INPUT, f"ledger_items[{idx}] 缺少 claim 或 evidence_location_and_quote")
        cid = str(it.get("claim_id") or "").strip()
        if not cid:
            cid = s1_claim_ids[idx] if idx < len(s1_claim_ids) else f"C{idx + 1}"
        normalized_ledger_items.append({**it, "claim_id": cid})

    soft_warnings: list[str] = []
    clean_verified = str(exact_verified_scope_md or "").strip()
    clean_refuted = str(exact_refuted_scope_md or "").strip()
    clean_salvage_target = str(salvage_target_md or "").strip()
    clean_salvage = str(salvage_assessment_md or "").strip() or clean_salvage_target
    clean_reqs: list[str] | None = None

    if vv == "VERIFIED_FULL":
        if not (7 <= rigor_score <= 10):
            raise FailClosedError(ERR_INVALID_INPUT, f"VERIFIED_FULL 要求 rigor_score ∈ [7, 10]（实收 {rigor_score}）")
        missing = set(s1_claim_ids) - {it["claim_id"] for it in normalized_ledger_items}
        if missing:
            raise FailClosedError(ERR_INVALID_INPUT, f"VERIFIED_FULL 缺少待验主张的核验记录：{sorted(missing)}")
        # 兼容旧账本的明确 VERIFIED 判定，缺失判定不能算作核验成功。
        if any(it.get("is_verified", it.get("verdict") == "VERIFIED") is not True for it in normalized_ledger_items):
            raise FailClosedError(ERR_INVALID_INPUT, "VERIFIED_FULL 要求 ledger_items 全部核心主张 is_verified=true；仅局部成立请改判 VERIFIED_NARROWED")
    elif vv == "VERIFIED_NARROWED":
        if not (6 <= rigor_score <= 10):
            raise FailClosedError(ERR_INVALID_INPUT, f"VERIFIED_NARROWED 要求 rigor_score ∈ [6, 10]（实收 {rigor_score}）")
        if not clean_verified:
            raise FailClosedError(ERR_INVALID_INPUT, "VERIFIED_NARROWED 必填 exact_verified_scope_md 写清收窄后的精确成立域与实验口径")
    elif vv == "NEEDS_CRITICAL_FIX":
        if not (4 <= rigor_score <= 6):
            raise FailClosedError(ERR_INVALID_INPUT, f"NEEDS_CRITICAL_FIX 要求 rigor_score ∈ [4, 6]（实收 {rigor_score}）")
        clean_reqs = [str(x).strip() for x in (revision_requests or []) if str(x).strip()]
        if not (1 <= len(clean_reqs) <= 3):
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"NEEDS_CRITICAL_FIX 必须给出 1–3 条核心致命硬伤 revision_requests（实收 {len(clean_reqs)} 条），严禁开出冗长琐碎清单",
            )
        for idx, item_txt in enumerate(clean_reqs, 1):
            if len(item_txt) > _REVISION_ITEM_HARD_CHARS:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"revision_requests[{idx - 1}] 内容过长（倡导 <= {_REVISION_ITEM_SOFT_CHARS} 字），请精简聚焦后重提交",
                )
    elif vv == "REFUTED":
        if not (1 <= rigor_score <= 4):
            raise FailClosedError(ERR_INVALID_INPUT, f"REFUTED 要求 rigor_score ∈ [1, 4]（实收 {rigor_score}）")
        if not clean_refuted:
            raise FailClosedError(ERR_INVALID_INPUT, "REFUTED 必填 exact_refuted_scope_md 写清精确反例或证伪边界")

    stage2_ledger_json = json.dumps(
        {
            "verify_verdict": vv,
            "rigor_score": rigor_score,
            "narrowed_scope_still_substantive": bool(narrowed_scope_still_substantive),
            "ledger_items": normalized_ledger_items,
            "salvage_target_md": clean_salvage_target,
            "salvage_assessment_md": clean_salvage,
            "reviewer_comment_md": str(reviewer_comment_md or "").strip(),
        },
        ensure_ascii=False,
    )

    res = merge_stage1_and_stage2_verdict(
        conn,
        rev=rev,
        session_id=session_id,
        workspace_root=workspace_root,
        verify_verdict=vv,
        stage2_ledger_json=stage2_ledger_json,
        rigor=rigor_score,
        stage1_meta=stage1_meta,
        l3_entry_kind=l3_entry_kind,
        goal_coverage=goal_coverage,
        updates_baseline=updates_baseline,
        is_equivalent_reduction=is_equivalent_reduction,
        narrowed_scope_still_substantive=narrowed_scope_still_substantive,
        record_refuted_scope_to_l2=record_refuted_scope_to_l2,
        title=title,
        abstract_md=abstract_md,
        exact_verified_scope_md=clean_verified or None,
        exact_refuted_scope_md=clean_refuted or None,
        narrowed_l2_title=narrowed_l2_title,
        revision_requests=clean_reqs if clean_reqs is not None else revision_requests,
        salvage_target_md=clean_salvage_target,
        salvage_assessment_md=clean_salvage,
        reviewer_comment_md=reviewer_comment_md,
        tags=tags,
        confirmed_citations=confirmed_citations,
        edge_type_overrides=edge_type_overrides,
        exploit_ticket_payload=exploit_ticket_payload,
        ambiguous_spec_alert_md=ambiguous_spec_alert_md,
        soft_warnings=soft_warnings,
        now=now,
    )
    # 审稿落盘后复查是否满足全树休耕自然开会条件（防止最后一张稿件审完后无节点永不开会）
    from .control_plane.wave_engine import check_and_open_wave_conference

    check_and_open_wave_conference(conn, question_id=str(rev["question_id"]))
    return res
