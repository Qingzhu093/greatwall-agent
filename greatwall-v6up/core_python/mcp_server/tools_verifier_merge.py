"""GreatWall Agent v0.4.2-alpha.2 Stage 2 确定性终局合流矩阵与 Stage 3 冻结包一步终签。

职责边界：
- 将 Stage 1 已锁定的 `(candidate_tier, novelty_score, significance_score, confirmed_supersedes_ids, fulfilled_gap_ids)`
  与 Stage 2 盲化红队实证裁决 `(verify_verdict, rigor_score, narrowed_scope_still_substantive)` 原子合流；
- 校验 `FULL_GOAL` 在役 `VERDICT / ENV` 官方底座正式观测；
- 承接 `CORE L3` 冻结入馆、`VERIFIED_IN_TREE` 原子回写、杂务退修入队、`CLOSED_LOW_VALUE` 轻结案与 `L2` 反例沉淀；
- 承接 `STAGE3_FINAL_AUDIT:<delivery_id>` 不可变冻结包终签与退修。
"""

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
    ALLOWED_GOAL_COVERAGES,
    ALLOWED_L3_ENTRY_KINDS,
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    FailClosedError,
    rw_immediate_tx,
    utc_now_iso,
)
from .mcp_core_helpers import build_tool_receipt, next_prefixed_id
from .tools_verifier_helpers import (
    apply_revise_or_exhaust,
    apply_stage2_core_and_supersedes,
    archive_to_l2_and_seal,
    composite_entries,
    enqueue_exploit_ticket_if_present,
    enqueue_salvage_revise_lead,
    fulfill_open_gaps_and_wake_branches,
    is_local_lemma_review,
    record_publication_citations,
    record_verifier_ambiguous_alert,
    require_unclosed_stage2,
    review_author,
    validate_library_citations,
)

_VALID_OFFICIAL_OBS_STATUSES = ("VALID_PASS", "VALID_UNDECIDED", "MEASURED_REJECTION")


def _stage3_final_audit(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    verify_verdict: str,
    target_did: str,
    revision_requests: list[str] | None,
    abstract_md: str,
    reviewer_comment_md: str,
    now: str,
) -> dict[str, Any]:
    """Stage 3 不可变冻结目录一步原子终签或退回重导（仅接 VERIFIED_FULL / NEEDS_CRITICAL_FIX）。"""
    vv = str(verify_verdict or "").strip().upper()
    if vv in ("VERIFIED_FULL", "ACCEPT"):
        closed = finalize_stage3_closure_on_verifier_accept(conn, target_delivery_id=target_did)
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage2_verify_verdict",
            question_id="ALL",
            next_step_guidance=f"五件套冻结包 {target_did} 已通过终核并原子结项（CLOSED_VERIFIED），全卷子题已置 CLOSED！",
            data={"mode": "STAGE3_FINAL_AUDIT", "verify_verdict": "VERIFIED_FULL", **closed},
        )
    if vv not in ("NEEDS_CRITICAL_FIX", "REVISE"):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"STAGE3_FINAL_AUDIT 仅接受 verify_verdict='VERIFIED_FULL'（一步终签）或 'NEEDS_CRITICAL_FIX'（退回重导），实收 {verify_verdict!r}",
        )

    rev_notes = (
        "; ".join(str(x).strip() for x in (revision_requests or []) if str(x).strip())
        or str(reviewer_comment_md or "").strip()
        or str(abstract_md or "").strip()
        or "请修正冻结包边界表述与复现一致性"
    )
    returned_to_stage2 = False
    next_closure_status = "REVISION_REQUESTED"
    with rw_immediate_tx(conn):
        closure = conn.execute("SELECT * FROM project_closure_state WHERE id = 1").fetchone()
        if closure is None or str(closure["status"]) != "DELIVERY_EXPORTED":
            raise FailClosedError(ERR_LOCKED, "当前项目不处于 DELIVERY_EXPORTED 状态")
        if not target_did or target_did != str(closure["latest_delivery_id"] or ""):
            raise FailClosedError(
                ERR_CONFLICT,
                f"终核退修拦截：审定版本 {target_did!r} != 当前最新版本 {closure['latest_delivery_id']!r}",
            )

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
        tool_name="submit_stage2_verify_verdict",
        question_id="ALL",
        next_step_guidance=(
            "检测到终核期间结项资格已因口径升版/变更失效，已退回 STAGE2_EVOLVE / OPEN 恢复探索补齐新口径成果。"
            if returned_to_stage2
            else "终核退修已置为 REVISION_REQUESTED，派回 library_chronicler 修正并重导新版本冻结包。"
        ),
        data={
            "mode": "STAGE3_FINAL_AUDIT",
            "verify_verdict": "NEEDS_CRITICAL_FIX",
            "delivery_id": target_did,
            "closure_status": next_closure_status,
            "returned_to_stage2": returned_to_stage2,
            "verifier_final_audit_passed": False,
            "revision_requests": revision_requests or [rev_notes],
        },
    )


def _check_full_goal_official_obs(conn: sqlite3.Connection, *, question_id: str, bound_obs: list[str]) -> None:
    """v0.4.3：仅当本题存在人类/Parse 0 显式授权的 BENCHMARK_GATE 官方验收尺时，才硬校验至少 1 条有效正式观测。"""
    inst_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(instruments)").fetchall()}
    if "authority_level" not in inst_cols:
        return
    gate_insts = {
        str(r["instrument_id"])
        for r in conn.execute(
            """
            SELECT instrument_id FROM instruments
            WHERE is_active = 1 AND authority_level = 'BENCHMARK_GATE'
              AND (question_id = ? OR question_id = 'ALL')
            """,
            (question_id,),
        ).fetchall()
    }
    if not gate_insts:
        return
    if not bound_obs:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"FULL_GOAL 官方基准门禁校验失败：子题 {question_id} 存在显式授权的 BENCHMARK_GATE 官方尺 {sorted(gate_insts)}，"
            "标为 FULL_GOAL 必须绑定至少 1 条该基准门禁的有效正式观测 [Obs-###]；"
            "若仅完成局部验证或兼容模拟，请改标 goal_coverage='PARTIAL_OR_LEMMA'。",
        )
    ph = ",".join("?" for _ in bound_obs)
    matched = conn.execute(
        f"""
        SELECT obs_id, instrument_id, obs_status FROM observations
        WHERE obs_id IN ({ph}) AND tier IN ('official', 'heavy')
          AND obs_status IN ('VALID_PASS', 'VALID_UNDECIDED', 'MEASURED_REJECTION')
        """,
        tuple(bound_obs),
    ).fetchall()
    if not any(str(r["instrument_id"]) in gate_insts for r in matched):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"FULL_GOAL 官方基准门禁校验失败：bound_obs={bound_obs} 中未命中子题 {question_id} 显式 BENCHMARK_GATE {sorted(gate_insts)} 的有效正式观测；"
            "请改标 goal_coverage='PARTIAL_OR_LEMMA'。",
        )


def _merge_tree_verified(
    conn: sqlite3.Connection,
    *,
    rev: sqlite3.Row,
    qid: str,
    review_id: str,
    stage2_ledger_json: str,
    rigor: int,
    novelty: int,
    significance: int,
    overall: float,
    reviewer_comment_md: str,
    exact_verified_scope_md: str,
    record_refuted_scope_to_l2: bool,
    clean_refuted: str,
    narrowed_l2_title: str | None,
    exploit_ticket_payload: dict[str, Any] | None,
    ambiguous_spec_alert_md: str,
    downgraded_from_core: bool,
    now: str,
) -> dict[str, Any]:
    receipt = (
        str(reviewer_comment_md or "").strip()
        or str(exact_verified_scope_md or "").strip()
        or "已通过 Stage 2 独立盲化红队复验（归档本树 VERIFIED_IN_TREE 徽章）。"
    )
    origin_nid = review_author(conn, rev)[0] or str(rev["source_node_id"])
    src_nid = str(rev["source_node_id"])
    l2_id: str | None = None
    with rw_immediate_tx(conn):
        require_unclosed_stage2(conn, review_id)
        conn.execute(
            """
            UPDATE review_queue
            SET review_status = 'CLOSED_TREE_VERIFIED', final_verdict = 'VERIFIED_IN_TREE',
                rigor_score = ?, stage2_ledger_json = ?, final_locked_at = ?, updated_at = ?
            WHERE review_id = ?
            """,
            (rigor, stage2_ledger_json, now, now, review_id),
        )
        # 多稿回执追加拼接不覆盖，归属写回 origin_research_node_id
        orig_row = conn.execute(
            "SELECT verifier_receipt_md FROM lineage_nodes WHERE node_id = ?",
            (origin_nid,),
        ).fetchone()
        old_rcpt = str(orig_row["verifier_receipt_md"] or "").strip() if orig_row is not None else ""
        tagged_rcpt = f"[{review_id}] {receipt}"
        if old_rcpt and f"[{review_id}]" not in old_rcpt:
            merged_rcpt = f"{old_rcpt}\n---\n{tagged_rcpt}"[-2000:]
        else:
            merged_rcpt = tagged_rcpt[:2000]
        conn.execute(
            """
            UPDATE lineage_nodes
            SET node_status = CASE WHEN node_status = 'PENDING_REVIEW' THEN 'SEALED' ELSE node_status END,
                tree_verified = 1, verifier_receipt_md = ?, verified_review_id = ?, updated_at = ?
            WHERE node_id = ?
            """,
            (merged_rcpt, review_id, now, origin_nid),
        )
        if src_nid and src_nid != origin_nid:
            conn.execute(
                """
                UPDATE lineage_nodes
                SET node_status = CASE WHEN node_status = 'PENDING_REVIEW' THEN 'SEALED' ELSE node_status END,
                    updated_at = ?
                WHERE node_id = ?
                """,
                (now, src_nid),
            )
        if bool(record_refuted_scope_to_l2) and clean_refuted:
            l2_id = archive_to_l2_and_seal(
                conn,
                rev=rev,
                l2_category="REFUTED",
                title=str(narrowed_l2_title or "").strip() or f"[树内验真越界反例] {rev['manuscript_title']}",
                abstract_md=clean_refuted,
                refuted_scope=clean_refuted,
                now=now,
                seal_source_node=False,
                rigor_score=rigor,
                novelty_score=novelty,
                significance_score=significance,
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
        tool_name="submit_stage2_verify_verdict",
        question_id=qid,
        next_step_guidance=(
            f"审稿单 {review_id} 经红队盲审合流为 VERIFIED_IN_TREE"
            + ("（因收窄后缩水为局部特例自动降级）" if downgraded_from_core else "")
            + f"：已原子回写 [✅ Tree-Verified] 徽章至源正线节点 {origin_nid}（不写入 CORE L3、不重置停滞计数）"
            + (f"，同步沉淀越界反例 {l2_id}" if l2_id else "")
            + "。"
        ),
        data={
            "review_id": review_id,
            "final_verdict": "VERIFIED_IN_TREE",
            "review_status": "CLOSED_TREE_VERIFIED",
            "source_node_id": src_nid,
            "origin_research_node_id": origin_nid,
            "tree_verified": 1,
            "verifier_receipt_md": receipt[:600],
            "verified_review_id": review_id,
            "downgraded_from_core": downgraded_from_core,
            "created_l2_id": l2_id,
            "rigor_score": rigor,
            "overall_score": overall,
            "exploit_ticket_id": exploit_tid,
            "ambiguous_spec_alert_id": ambig_aid,
        },
    )


def merge_stage1_and_stage2_verdict(
    conn: sqlite3.Connection,
    *,
    rev: sqlite3.Row,
    session_id: str,
    workspace_root: str,
    verify_verdict: str,
    stage2_ledger_json: str,
    rigor: int,
    stage1_meta: dict[str, Any],
    l3_entry_kind: str | None,
    goal_coverage: str | None,
    updates_baseline: bool,
    is_equivalent_reduction: bool,
    narrowed_scope_still_substantive: bool,
    record_refuted_scope_to_l2: bool,
    title: str,
    abstract_md: str,
    exact_verified_scope_md: str | None,
    exact_refuted_scope_md: str | None,
    narrowed_l2_title: str | None,
    revision_requests: list[str] | None,
    salvage_target_md: str = "",
    salvage_assessment_md: str = "",
    reviewer_comment_md: str = "",
    tags: list[str] | None,
    confirmed_citations: list[str] | None,
    edge_type_overrides: dict[str, str] | None,
    exploit_ticket_payload: dict[str, Any] | None,
    ambiguous_spec_alert_md: str,
    soft_warnings: list[str],
    now: str,
) -> dict[str, Any]:
    """确定性合流矩阵：将 Stage 1 锁定的 (candidate_tier, N, S) 与 Stage 2 红队实证裁决原子落库。"""
    review_id = str(rev["review_id"])
    qid = str(rev["question_id"])
    tier = str(rev["candidate_tier"] or stage1_meta.get("candidate_tier") or "CORE_L3").strip().upper()
    novelty = int(rev["novelty_score"] or 7)
    significance = int(rev["significance_score"] or 7)
    overall = round(0.40 * float(rigor) + 0.25 * float(novelty) + 0.35 * float(significance), 2)
    bound_obs = json.loads(rev["bound_obs_ids_json"] or "[]")
    local_lemma = is_local_lemma_review(rev)
    composite = str(rev["source_type"]) == "COMPOSITE_FULL_GOAL"
    clean_refuted = str(exact_refuted_scope_md or "").strip()
    clean_verified = str(exact_verified_scope_md or "").strip()

    # 1. REFUTED -> CLOSED_REFUTED + 立即沉淀 L2(REFUTED) + 条件挂载 SALVAGE 退修轨（限 1 轮，禁二次打捞）
    if verify_verdict == "REFUTED":
        clean_salvage_target = str(salvage_target_md or "").strip()
        salvage_info: dict[str, Any] = {"enqueued": False}
        with rw_immediate_tx(conn):
            require_unclosed_stage2(conn, review_id)
            conn.execute(
                """
                UPDATE review_queue
                SET review_status = 'CLOSED_REFUTED', final_verdict = 'REFUTED',
                    rigor_score = ?, stage2_ledger_json = ?, salvage_target_md = ?,
                    final_locked_at = ?, updated_at = ?
                WHERE review_id = ?
                """,
                (rigor, stage2_ledger_json, clean_salvage_target[:2000], now, now, review_id),
            )
            comment_parts = [str(reviewer_comment_md or "").strip()]
            if clean_salvage_target:
                comment_parts.append(f"[可打捞目标] {clean_salvage_target}")
            elif salvage_assessment_md:
                comment_parts.append(f"[沉船打捞自查] {salvage_assessment_md}")
            l2_id = archive_to_l2_and_seal(
                conn,
                rev=rev,
                l2_category="REFUTED",
                title=str(title or "").strip() or f"[证伪否定] {rev['manuscript_title']}",
                abstract_md=str(abstract_md or "").strip() or clean_refuted,
                refuted_scope=clean_refuted,
                now=now,
                seal_source_node=not local_lemma,
                rigor_score=rigor,
                novelty_score=novelty,
                significance_score=significance,
                reviewer_comment_md="\n\n".join(p for p in comment_parts if p),
            )
            if (not composite) and clean_salvage_target:
                salvage_info = enqueue_salvage_revise_lead(
                    conn, rev=rev, salvage_target_md=clean_salvage_target, now=now
                )
            exploit_tid = enqueue_exploit_ticket_if_present(
                conn, question_id=qid, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
            )
            ambig_aid = record_verifier_ambiguous_alert(
                conn, question_id=qid, review_id=review_id, alert_md=ambiguous_spec_alert_md, now=now
            )
        salvage_tail = (
            f"；已同步向本树退修轨挂载 SALVAGE 打捞单 {salvage_info.get('created_salvage_lead_id')}（限 1 轮独立重写重走 Stage 1）。"
            if salvage_info.get("enqueued")
            else ("；母单本身已是打捞稿，按规则禁止二次套娃打捞。" if salvage_info.get("reason") == "NO_NESTED_SALVAGE" else "。")
        )
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage2_verify_verdict",
            question_id=qid,
            next_step_guidance=f"Stage 2 红队证伪结案，已沉淀跨树反例 {l2_id} (REFUTED){salvage_tail}",
            data={
                "review_id": review_id,
                "verify_verdict": verify_verdict,
                "final_verdict": "REFUTED",
                "review_status": "CLOSED_REFUTED",
                "rigor_score": rigor,
                "created_l2_id": l2_id,
                "salvage_target_md": clean_salvage_target,
                "salvage_assessment_md": salvage_assessment_md,
                "salvage_lead": salvage_info,
                "exploit_ticket_id": exploit_tid,
                "ambiguous_spec_alert_id": ambig_aid,
            },
        )

    # 2. NEEDS_CRITICAL_FIX -> 无论 CORE_L3 还是 TREE_VERIFIED 统一挂退修轨 FIX（CORE_L3<=2 轮，TREE_VERIFIED<=1 轮，超限沉 L2）
    if verify_verdict == "NEEDS_CRITICAL_FIX":
        req_items = [str(x).strip() for x in (revision_requests or []) if str(x).strip()]
        with rw_immediate_tx(conn):
            require_unclosed_stage2(conn, review_id)
            conn.execute(
                "UPDATE review_queue SET rigor_score = ?, stage2_ledger_json = ?, updated_at = ? WHERE review_id = ?",
                (rigor, stage2_ledger_json, now, review_id),
            )
            r_info = apply_revise_or_exhaust(conn, rev=rev, revision_items=req_items, reason_text="; ".join(req_items), now=now)
            exploit_tid = enqueue_exploit_ticket_if_present(
                conn, question_id=qid, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
            )
            ambig_aid = record_verifier_ambiguous_alert(
                conn, question_id=qid, review_id=review_id, alert_md=ambiguous_spec_alert_md, now=now
            )
        warn_tail = (" 提示：" + "；".join(soft_warnings)) if soft_warnings else ""
        return build_tool_receipt(
            conn=conn,
            tool_name="submit_stage2_verify_verdict",
            question_id=qid,
            next_step_guidance=(
                "组合完备稿缺胶水引理，已写入可空节点 LOAD_BEARING 悬赏。"
                if r_info.get("composite_glue_gaps")
                else (
                    f"同退修链已满 {r_info.get('max_revise_rounds', 2)} 轮退修上限，自动终结转 L2(UNRESOLVED_OBJECTION) {r_info.get('created_l2_id')}。"
                    if r_info["exhausted_to_l2"]
                    else f"Stage 2 判 NEEDS_CRITICAL_FIX（{tier} · 第 {r_info['revise_count']}/{r_info.get('max_revise_rounds', 2)} 轮），已挂高优 FIX 退修轨。{warn_tail}"
                )
            ),
            data={
                "review_id": review_id,
                "verify_verdict": verify_verdict,
                "final_verdict": "REFUTED" if r_info.get("exhausted_to_l2") else "REVISE",
                "rigor_score": rigor,
                "overall_score": overall,
                "exploit_ticket_id": exploit_tid,
                "ambiguous_spec_alert_id": ambig_aid,
                **r_info,
            },
        )

    # 3. VERIFIED_FULL / VERIFIED_NARROWED -> 判断归入 TREE_VERIFIED 还是 CORE L3
    if tier == "TREE_VERIFIED" or (verify_verdict == "VERIFIED_NARROWED" and not bool(narrowed_scope_still_substantive)):
        return _merge_tree_verified(
            conn,
            rev=rev,
            qid=qid,
            review_id=review_id,
            stage2_ledger_json=stage2_ledger_json,
            rigor=rigor,
            novelty=novelty,
            significance=significance,
            overall=overall,
            reviewer_comment_md=reviewer_comment_md,
            exact_verified_scope_md=clean_verified,
            record_refuted_scope_to_l2=record_refuted_scope_to_l2,
            clean_refuted=clean_refuted,
            narrowed_l2_title=narrowed_l2_title,
            exploit_ticket_payload=exploit_ticket_payload,
            ambiguous_spec_alert_md=ambiguous_spec_alert_md,
            downgraded_from_core=(tier == "CORE_L3"),
            now=now,
        )

    # 4. 合流进入中央 CORE L3 (ACCEPT / ACCEPT_NARROWED)
    fv = "ACCEPT" if verify_verdict == "VERIFIED_FULL" else "ACCEPT_NARROWED"
    kind_u = str(l3_entry_kind or "POS_THEOREM").strip().upper()
    if kind_u not in ALLOWED_L3_ENTRY_KINDS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 l3_entry_kind={l3_entry_kind!r}，允许 {sorted(ALLOWED_L3_ENTRY_KINDS)}")
    cov_u = str(goal_coverage or ("FULL_GOAL" if composite else "PARTIAL_OR_LEMMA")).strip().upper()
    if cov_u not in ALLOWED_GOAL_COVERAGES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 goal_coverage={goal_coverage!r}，允许 {sorted(ALLOWED_GOAL_COVERAGES)}")
    if composite and (fv != "ACCEPT" or cov_u != "FULL_GOAL"):
        raise FailClosedError(ERR_INVALID_INPUT, "组合完备稿录用须通过完整目标核验（VERIFIED_FULL + FULL_GOAL）")
    if (fv == "ACCEPT_NARROWED" or bool(is_equivalent_reduction)) and cov_u == "FULL_GOAL":
        raise FailClosedError(
            ERR_INVALID_INPUT,
            "防伪完成硬护栏：VERIFIED_NARROWED 或 is_equivalent_reduction=true 严禁标为 FULL_GOAL！请设为 PARTIAL_OR_LEMMA 或 EQUIVALENT_REDUCTION。",
        )
    if cov_u == "FULL_GOAL":
        _check_full_goal_official_obs(conn, question_id=qid, bound_obs=bound_obs)

    clean_title = str(title or "").strip() or str(rev["manuscript_title"] or "").strip()
    clean_scope = clean_verified or str(reviewer_comment_md or "").strip()
    clean_abs = str(abstract_md or "").strip() or clean_scope or str(rev["column_b_snapshot_md"] or "").strip()[:600]
    if not clean_title or len(clean_abs) < 20 or not clean_scope:
        raise FailClosedError(ERR_INVALID_INPUT, "入驻 CORE L3 须具备有效 title、>=20 字摘要 abstract_md 及 exact_verified_scope_md")

    rev_spec = int(rev["spec_revision"] or 0)
    s1_supersedes = stage1_meta.get("confirmed_supersedes_ids")
    s1_gaps = stage1_meta.get("fulfilled_gap_ids")
    s1_delivery_notes = str(stage1_meta.get("delivery_notes_md") or rev["delivery_notes_md"] or "").strip()
    merged_notes = "\n".join(x for x in (s1_delivery_notes, str(reviewer_comment_md or "").strip()) if x)[:2000]

    created_narrowed_l2_id: str | None = None
    woken_gaps: list[dict[str, Any]] = []
    skipped_drifted_gaps: list[str] = []
    superseded_ids: list[str] = []
    skipped_drifted_sup: list[str] = []
    capsule_dir_abs = ""
    capsule_manifest_obj: dict[str, Any] = {}
    entry_id = ""

    with rw_immediate_tx(conn):
        require_unclosed_stage2(conn, review_id)
        children = composite_entries(conn, rev) if composite else []
        # 盲态 Stage 2 看不到全馆 L3/L2，若红队把实验观测编号 Obs-### 误填进 confirmed_citations，自动剔除（观测归 bound_obs_ids_json 管）；
        # 若剔除后为空，则自动承接原稿 declared_citations_json 中经库核验实存的馆藏/外藏 ID，绝不因盲态误填 Obs-### 踢飞终判。
        raw_cits = [str(c).strip() for c in (confirmed_citations or []) if str(c).strip() and not str(c).strip().upper().startswith("OBS-")]
        if not raw_cits:
            try:
                decl_cits = [str(c).strip() for c in json.loads(rev["declared_citations_json"] or "[]") if str(c).strip()]
            except Exception:
                decl_cits = []
            for dc in decl_cits:
                if dc.upper().startswith("OBS-"):
                    continue
                exists = conn.execute(
                    "SELECT 1 FROM internal_research_ledger WHERE entry_id = ? AND is_active = 1 UNION ALL SELECT 1 FROM external_literature_cards WHERE ref_id = ?",
                    (dc, dc),
                ).fetchone()
                if exists is not None:
                    raw_cits.append(dc)
        citations = validate_library_citations(conn, [*raw_cits, *(r["entry_id"] for r in children)])
        active_spec_rev = get_subproblem_active_spec_revision(conn, qid)
        if rev_spec < active_spec_rev and cov_u == "FULL_GOAL":
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"子题口径防伪完成硬护栏：手稿口径 v{rev_spec} < 子题 {qid} 当前生效口径 v{active_spec_rev}，禁标 FULL_GOAL！",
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
            UPDATE review_queue
            SET review_status = 'CLOSED_ACCEPTED', final_verdict = ?, rigor_score = ?,
                stage2_ledger_json = ?, final_locked_at = ?, delivery_notes_md = ?, updated_at = ?
            WHERE review_id = ?
            """,
            (fv, rigor, stage2_ledger_json, now, merged_notes, now, review_id),
        )

        entry_id = next_prefixed_id(conn, "internal_research_ledger", "entry_id", "L3-")
        if workspace_root:
            fresh_rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone() or rev
            capsule_dir_abs, capsule_manifest_obj = freeze_l3_paper_capsule(
                conn,
                workspace_root=workspace_root,
                review_row=fresh_rev,
                entry_id=entry_id,
                title=clean_title,
                abstract_md=clean_abs,
                exact_verified_scope_md=clean_scope,
                body_proof_or_code_md=str(rev["column_a_snapshot_md"] or ""),
                rigor_score=rigor,
                novelty_score=novelty,
                significance_score=significance,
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
                entry_id, qid, kind_u, cov_u, clean_title, clean_abs, clean_scope, clean_refuted or None,
                str(rev["column_a_snapshot_md"] or ""), json.dumps(bound_obs, ensure_ascii=False),
                capsule_dir_abs, json.dumps(capsule_manifest_obj, ensure_ascii=False),
                review_id, rev_spec, int(bool(updates_baseline)), now,
                *review_author(conn, rev), json.dumps(tags or [], ensure_ascii=False),
                json.dumps(citations, ensure_ascii=False), rigor, novelty, significance, overall,
                str(reviewer_comment_md or "")[:2000],
            ),
        )

        tier_meta = apply_stage2_core_and_supersedes(
            conn,
            entry_id=entry_id,
            question_id=qid,
            rev=rev,
            confirmed_supersedes_ids=s1_supersedes if isinstance(s1_supersedes, list) else None,
            delivery_notes_md=merged_notes,
            session_id=session_id,
            now=now,
        )
        superseded_ids = tier_meta["superseded_entry_ids"]
        skipped_drifted_sup = tier_meta.get("skipped_drifted_supersedes_ids", [])
        record_publication_citations(conn, entry_id, citations, session_id, composite=composite)

        if fv == "ACCEPT_NARROWED" and bool(record_refuted_scope_to_l2) and clean_refuted:
            created_narrowed_l2_id = archive_to_l2_and_seal(
                conn,
                rev=rev,
                l2_category="REFUTED",
                title=str(narrowed_l2_title or "").strip() or f"[缩窄越界边界] {clean_title}",
                abstract_md=clean_refuted,
                refuted_scope=clean_refuted,
                now=now,
                seal_source_node=False,
                rigor_score=rigor,
                novelty_score=novelty,
                significance_score=significance,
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

        latest_survey = conn.execute(
            "SELECT created_at FROM library_surveys WHERE question_id = ? AND topic_slug = 'global_landscape' ORDER BY created_at DESC LIMIT 1",
            (qid,),
        ).fetchone()
        enqueued_initial_survey = False
        if latest_survey is None:
            enqueue_runtime_effect(
                conn,
                effect_key=f"run_topic_survey:{qid}:init:{entry_id}",
                kind="RUN_TOPIC_SURVEY",
                target_type="QUESTION",
                target_id=qid,
                payload={
                    "question_id": qid,
                    "survey_kind": "POST_CONFERENCE_SYNTHESIS",
                    "topic_slug": "global_landscape",
                    "trigger_reason": "INITIAL_TOPIC_SURVEY",
                    "new_core_l3_entry_id": entry_id,
                    "superseded_entry_ids": superseded_ids,
                },
            )
            enqueued_initial_survey = True
        else:
            new_l3_since = int(
                conn.execute(
                    """
                    SELECT COUNT(*) AS c FROM internal_research_ledger
                    WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
                      AND COALESCE(entry_tier, 'CORE') = 'CORE' AND superseded_by_entry_id IS NULL
                      AND created_at > ?
                    """,
                    (qid, str(latest_survey["created_at"])),
                ).fetchone()["c"]
                or 0
            )
            pending_surv = conn.execute(
                """
                SELECT 1 FROM runtime_effects
                WHERE kind = 'RUN_TOPIC_SURVEY' AND target_id = ? AND status IN ('PENDING', 'RUNNING')
                LIMIT 1
                """,
                (qid,),
            ).fetchone()
            if new_l3_since >= 3 and pending_surv is None:
                enqueue_runtime_effect(
                    conn,
                    effect_key=f"run_topic_survey:{qid}:batch3:{entry_id}",
                    kind="RUN_TOPIC_SURVEY",
                    target_type="QUESTION",
                    target_id=qid,
                    payload={
                        "question_id": qid,
                        "survey_kind": "POST_CONFERENCE_SYNTHESIS",
                        "topic_slug": "global_landscape",
                        "trigger_reason": "CORE_L3_ACCUMULATED_3",
                        "new_core_l3_entry_id": entry_id,
                        "superseded_entry_ids": superseded_ids,
                    },
                )
                enqueued_initial_survey = True

        req_gaps = [str(g).strip() for g in (s1_gaps if isinstance(s1_gaps, list) else []) if str(g).strip()]
        woken_gaps = fulfill_open_gaps_and_wake_branches(
            conn, question_id=qid, fulfilled_gap_ids=req_gaps, fulfilled_by_l3_id=entry_id, now=now
        )
        woken_ids = {str(g["gap_id"]) for g in woken_gaps}
        skipped_drifted_gaps = [g for g in req_gaps if g not in woken_ids]
        exploit_tid = enqueue_exploit_ticket_if_present(
            conn, question_id=qid, review_id=review_id, exploit_ticket_payload=exploit_ticket_payload, now=now
        )
        ambig_aid = record_verifier_ambiguous_alert(
            conn, question_id=qid, review_id=review_id, alert_md=ambiguous_spec_alert_md, now=now
        )

    lock_eval = evaluate_subproblem_locks(conn, question_id=qid)
    spawned_for_gaps: list[dict[str, Any]] = []
    if workspace_root and any(g.get("queued_lead_id") for g in woken_gaps):
        from .control_plane.tree_frontier import reconcile_tree_frontier_spawns

        spawned_for_gaps = reconcile_tree_frontier_spawns(conn, workspace_root=workspace_root, question_id=qid)

    return build_tool_receipt(
        conn=conn,
        tool_name="submit_stage2_verify_verdict",
        question_id=qid,
        next_step_guidance=(
            f"审稿单 {review_id} 经 Stage 2 盲审合流为 {fv}，入驻中央 CORE L3 {entry_id}（R={rigor}, N={novelty}, S={significance}, overall={overall}）"
            + (f" 并固化不可变胶囊 {capsule_dir_abs}" if capsule_dir_abs else "")
            + (f"，折叠旧版 {superseded_ids}" if superseded_ids else "")
            + (f"，同步沉淀越界反例 {created_narrowed_l2_id}" if created_narrowed_l2_id else "")
            + ("；已触发首版定期知识综述初始化。" if enqueued_initial_survey else "；已重置无 L3 停滞计数。")
        ),
        data={
            "review_id": review_id,
            "verify_verdict": verify_verdict,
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
            "skipped_drifted_supersedes_ids": skipped_drifted_sup,
            "rigor_score": rigor,
            "novelty_score": novelty,
            "significance_score": significance,
            "overall_score": overall,
            "verified_spec_revision": rev_spec,
            "fulfilled_gaps": woken_gaps,
            "skipped_drifted_gap_ids": skipped_drifted_gaps,
            "spawned_for_gaps": spawned_for_gaps,
            "exploit_ticket_id": exploit_tid,
            "ambiguous_spec_alert_id": ambig_aid,
            "subproblem_lock_eval": lock_eval.get("evaluated", []),
        },
    )
