"""GreatWall v0.3 盲审官内部辅助模块：异会话防自审、L2 归档、悬赏核销唤醒与 EXPLOIT 工单。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.subproblem_locks import get_subproblem_active_spec_revision
from .db_schema import (
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    FailClosedError,
)
from .mcp_core_helpers import load_runtime_config, next_prefixed_id, record_declared_refs


def require_non_self_review(
    session_id: str,
    proposer_session_id: str,
    *,
    conn: sqlite3.Connection | None = None,
    source_node_id: str = "",
) -> None:
    sid = str(session_id or "").strip()
    if not sid:
        raise FailClosedError(ERR_CONFLICT, "SELF_REVIEW_FORBIDDEN: 审稿会话缺少合法 session_id，严禁匿名自审！")
    if sid == str(proposer_session_id or "").strip():
        raise FailClosedError(ERR_CONFLICT, "SELF_REVIEW_FORBIDDEN: 异会话盲审强拦截，严禁提议/打捞会话自审自己提交的手稿或引理！")
    if conn is not None and source_node_id:
        prior = conn.execute(
            "SELECT 1 FROM epistemic_edges WHERE source_id = ? AND session_id = ? AND edge_track = 'FACT_LOG' LIMIT 1",
            (source_node_id, sid),
        ).fetchone()
        if prior is not None:
            raise FailClosedError(ERR_CONFLICT, "SELF_REVIEW_FORBIDDEN: 异会话盲审强拦截，严禁曾参与该节点探索或交接的会话自审该节点手稿！")


def is_local_lemma_review(rev: sqlite3.Row) -> bool:
    """裁决 2：从活节点独立拆交的局部引理走一次性盲审，绝不锁死也不打断继续推进的原分支。"""
    return bool(rev["non_blocking"])


def validate_review_score(name: str, score: int | None) -> None:
    if type(score) is not int or not 1 <= score <= 10:
        raise FailClosedError(ERR_INVALID_INPUT, f"{name} 必须是 1–10 的整数")


def require_unclosed_stage2(conn: sqlite3.Connection, review_id: str) -> None:
    row = conn.execute("SELECT review_status FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
    if row is None or row["review_status"] != "STAGE2_BLIND_VERIFY":
        raise FailClosedError(ERR_LOCKED, f"审稿单 {review_id} 未处于 STAGE2_BLIND_VERIFY 或已有终判")


def review_author(conn: sqlite3.Connection, review: sqlite3.Row) -> tuple[str | None, str | None, str | None]:
    if review["source_type"] == "COMPOSITE_FULL_GOAL":
        return None, None, None
    keys = set(review.keys())
    origin_id = str(review["origin_research_node_id"] or "").strip() if "origin_research_node_id" in keys else ""
    src_id = str(review["source_node_id"] or "").strip()
    if not origin_id and src_id:
        srow = conn.execute(
            "SELECT origin_research_node_id, node_id FROM lineage_nodes WHERE node_id = ?",
            (src_id,),
        ).fetchone()
        if srow is not None:
            origin_id = str(srow["origin_research_node_id"] or "").strip() or str(srow["node_id"])
    target_id = origin_id or src_id
    if not target_id:
        return None, None, None
    node = conn.execute(
        "SELECT node_id, branch_id, family_id FROM lineage_nodes WHERE node_id = ?",
        (target_id,),
    ).fetchone()
    return tuple(node) if node is not None else (target_id, None, None)


def build_peer_calibration_pack(conn: sqlite3.Connection, question_id: str) -> dict[str, Any]:
    contract = conn.execute(
        "SELECT goal_and_completion_md, latest_ruling_summary_md FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    papers = conn.execute(
        """
        SELECT entry_id, title, scope_md, author_family_id, rigor_score, novelty_score,
               significance_score, overall_score, entry_tier, verified_spec_revision
        FROM v_library_mini_papers_catalog
        WHERE question_id = ? AND ledger_type = 'L3_VERIFIED'
        """,
        (question_id,),
    )
    gaps = conn.execute(
        """
        SELECT gap_id, blocked_node_id, formal_statement_md, verification_spec_md
        FROM open_lemma_gaps WHERE question_id = ? AND status = 'OPEN' AND gap_tier = 'LOAD_BEARING'
        ORDER BY created_at
        """,
        (question_id,),
    )
    radar = conn.execute("SELECT * FROM v_library_avoidance_radar WHERE question_id = ?", (question_id,))
    return {
        "goal_and_completion_md": contract["goal_and_completion_md"] if contract else "",
        "latest_ruling_summary_md": contract["latest_ruling_summary_md"] if contract else "",
        "papers": [dict(row) for row in papers],
        "open_lemma_gaps": [dict(row) for row in gaps],
        "avoidance_radar": [dict(row) for row in radar],
    }


def composite_entries(conn: sqlite3.Connection, review: sqlite3.Row) -> list[dict[str, Any]]:
    ids = json.loads(review["composite_entry_ids_json"])
    result = [dict(row) for row in conn.execute(
        """
        SELECT * FROM internal_research_ledger
        WHERE entry_id IN (SELECT value FROM json_each(?)) AND question_id = ?
          AND ledger_type = 'L3_VERIFIED' AND is_active = 1
          AND COALESCE(entry_tier, 'CORE') = 'CORE' AND superseded_by_entry_id IS NULL
          AND verified_spec_revision >= ? AND rigor_score >= 6
        ORDER BY entry_id
        """,
        (review["composite_entry_ids_json"], review["question_id"],
         get_subproblem_active_spec_revision(conn, review["question_id"])),
    )]
    if len(ids) < 2 or len(result) != len(ids):
        raise FailClosedError(ERR_LOCKED, "组合完备核验须包含至少两篇当前口径且严密性达标的有效 L3")
    return result


def validate_library_citations(
    conn: sqlite3.Connection, ids: list[str], *, question_id: str | None = None,
) -> list[str]:
    unique_ids = list(dict.fromkeys(ids))
    for ref in unique_ids:
        row = conn.execute(
            """
            SELECT question_id FROM internal_research_ledger WHERE entry_id = ? AND is_active = 1
            UNION ALL SELECT question_id FROM external_literature_cards WHERE ref_id = ?
            """,
            (ref, ref),
        ).fetchone()
        if row is None:
            raise FailClosedError(ERR_INVALID_INPUT, f"引用 {ref!r} 不存在或已失效")
        if question_id is not None and row["question_id"] not in (question_id, "ALL"):
            raise FailClosedError(ERR_INVALID_INPUT, f"引用 {ref!r} 超出子题 {question_id} 专题范围")
    return unique_ids


def record_publication_citations(
    conn: sqlite3.Connection, entry_id: str, citations: list[str], session_id: str, *, composite: bool,
) -> None:
    record_declared_refs(
        conn, source_id=entry_id, declared_refs=citations, session_id=session_id,
        default_edge_type="REQUIRED_PREMISE" if composite else "MOTIVATING_REF",
    )


def archive_to_l2_and_seal(
    conn: sqlite3.Connection,
    *,
    rev: sqlite3.Row,
    l2_category: str,
    title: str,
    abstract_md: str,
    refuted_scope: str,
    now: str,
    seal_source_node: bool = True,
    rigor_score: int | None = None,
    novelty_score: int | None = None,
    significance_score: int | None = None,
    reviewer_comment_md: str = "",
) -> str:
    entry_id = next_prefixed_id(conn, "internal_research_ledger", "entry_id", "L2-")
    conn.execute(
        """
        INSERT INTO internal_research_ledger(
            entry_id, question_id, ledger_type, l3_entry_kind, goal_coverage, l2_category,
            title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md,
            body_proof_or_code_md, bound_obs_ids_json, verified_review_id,
            verified_spec_revision, is_active, created_at, author_node_id, author_branch_id, author_family_id,
            rigor_score, novelty_score, significance_score, reviewer_comment_md, entry_tier
        ) VALUES (?, ?, 'L2_FAILURE_RECORD', NULL, NULL, ?, ?, ?, NULL, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, '')
        """,
        (
            entry_id,
            str(rev["question_id"]),
            l2_category,
            title or str(rev["manuscript_title"]),
            abstract_md or refuted_scope,
            refuted_scope,
            str(rev["column_a_snapshot_md"] or ""),
            str(rev["bound_obs_ids_json"] or "[]"),
            str(rev["review_id"]),
            int(rev["spec_revision"] or 0),
            now,
            *review_author(conn, rev),
            rigor_score if rigor_score is not None else rev["rigor_score"],
            novelty_score, significance_score, reviewer_comment_md,
        ),
    )
    if seal_source_node and not is_local_lemma_review(rev):
        conn.execute(
            "UPDATE lineage_nodes SET node_status = 'SEALED', updated_at = ? WHERE node_id = ?",
            (now, str(rev["source_node_id"])),
        )
    return entry_id


def apply_revise_or_exhaust(
    conn: sqlite3.Connection,
    *,
    rev: sqlite3.Row,
    revision_items: list[str],
    reason_text: str,
    now: str,
) -> dict[str, Any]:
    """v0.3.3 退修处理：
    1. COMPOSITE_FULL_GOAL 判 REVISE：记 CLOSED_REVISE 并将所缺胶水命题写入可空 open_lemma_gaps(blocked_node_id=NULL)，绝不误入 L2；
    2. 按 manuscript_lineage_key 精确统计同退修链历史 CLOSED_REVISE 次数，满 3 次自动终结为 CLOSED_REFUTED 并归档 L2(UNRESOLVED_OBJECTION)；
    3. 未超限则记 CLOSED_REVISE，向同树 tree_frontier_leads 插入 REVISE_MANUSCRIPT 前沿点并投递分支审稿反馈（绝不篡改已封存节点）。
    """
    qid = str(rev["question_id"])
    rev_id = str(rev["review_id"])

    # 1. 组合完备终核防误毙：仅对实质科学/证明缝隙写 LOAD_BEARING 悬赏，过滤纯文档排版/局限性小节包装瑕疵（防伪缺口锁死子题）！
    if str(rev["source_type"]) == "COMPOSITE_FULL_GOAL":
        import re

        packaging_re = re.compile(r"(?:排版|格式|润色|章节标题|局限性声明小节|致谢|注释风格|markdown格式)", re.IGNORECASE)
        conn.execute(
            """
            UPDATE review_queue
            SET review_status = 'CLOSED_REVISE', final_verdict = 'REVISE',
                final_locked_at = ?, revision_requests_json = ?, updated_at = ?
            WHERE review_id = ?
            """,
            (now, json.dumps(revision_items, ensure_ascii=False), now, rev_id),
        )
        created_gap_ids: list[str] = []
        for item_text in revision_items[:3]:
            clean_it = str(item_text).strip()
            if packaging_re.search(clean_it) and len(clean_it) < 80:
                continue
            gid = next_prefixed_id(conn, "open_lemma_gaps", "gap_id", "gap_")
            conn.execute(
                """
                INSERT INTO open_lemma_gaps(
                    gap_id, question_id, blocked_node_id, blocked_family_id, origin_review_id,
                    created_by_source, formal_statement_md, verification_spec_md, gap_tier, status, created_at
                ) VALUES (?, ?, NULL, NULL, ?, 'composite_verifier', ?, ?, 'LOAD_BEARING', 'OPEN', ?)
                """,
                (gid, qid, rev_id, clean_it[:2000], f"来自组合终核 {rev_id} 的拼接胶水缺口", now),
            )
            created_gap_ids.append(gid)
        return {
            "exhausted_to_l2": False,
            "composite_glue_gaps": created_gap_ids,
            "revise_count": 1,
            "node_status": "UNCHANGED",
        }

    # 2. 按 manuscript_lineage_key 统计该退修链此前已被判 REVISE 的次数
    lineage_key = str(rev["manuscript_lineage_key"] or "").strip() if "manuscript_lineage_key" in rev.keys() else ""
    if not lineage_key:
        lineage_key = rev_id
    prior_revises = int(
        conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM review_queue
            WHERE manuscript_lineage_key = ? AND review_id != ? AND review_status = 'CLOSED_REVISE'
            """,
            (lineage_key, rev_id),
        ).fetchone()["cnt"]
        or 0
    )
    cfg = load_runtime_config()
    tier = str(rev["candidate_tier"] or "CORE_L3").strip().upper() if "candidate_tier" in rev.keys() else "CORE_L3"
    if tier == "TREE_VERIFIED":
        max_revise_before_l2 = 1
    else:
        max_revise_before_l2 = int(cfg.get("max_revise_rounds_before_l2", 2))
    total_revise_after = prior_revises + 1

    # 超出本档退修轮次上限（CORE_L3 满 2 轮、TREE_VERIFIED 满 1 轮）自动终结入 L2(UNRESOLVED_OBJECTION)
    if prior_revises >= max_revise_before_l2:
        conn.execute(
            """
            UPDATE review_queue
            SET review_status = 'CLOSED_REFUTED', final_verdict = 'REFUTED',
                final_locked_at = ?, revision_requests_json = ?, updated_at = ?
            WHERE review_id = ?
            """,
            (now, json.dumps(revision_items, ensure_ascii=False), now, rev_id),
        )
        # 取消该退修链尚未认领的旧 REVISE_MANUSCRIPT 前沿点
        conn.execute(
            """
            UPDATE tree_frontier_leads SET status = 'DROPPED', updated_at = ?
            WHERE status = 'OPEN' AND lead_kind = 'REVISE_MANUSCRIPT'
              AND target_review_id IN (SELECT review_id FROM review_queue WHERE manuscript_lineage_key = ?)
            """,
            (now, lineage_key),
        )
        l2_id = archive_to_l2_and_seal(
            conn,
            rev=rev,
            l2_category="UNRESOLVED_OBJECTION",
            title=f"[REVISE超限] {rev['manuscript_title']}",
            abstract_md=reason_text or "; ".join(revision_items) or f"同退修链满 {max_revise_before_l2} 轮退修仍未消解核心异议",
            refuted_scope=reason_text or "; ".join(revision_items) or "退修链超限未解异议",
            now=now,
            seal_source_node=False,
        )
        return {
            "exhausted_to_l2": True,
            "manuscript_lineage_key": lineage_key,
            "revise_count": total_revise_after,
            "max_revise_rounds": max_revise_before_l2,
            "revision_mode": "FIX",
            "created_l2_id": l2_id,
            "node_status": "UNCHANGED",
        }

    # 3. 常规异步退修（模式 A：FIX）：记 CLOSED_REVISE，向同树退修轨挂 REVISE_MANUSCRIPT（三档硬分层优先级）
    conn.execute(
        """
        UPDATE review_queue
        SET review_status = 'CLOSED_REVISE', final_verdict = 'REVISE',
            final_locked_at = ?, revision_requests_json = ?, updated_at = ?
        WHERE review_id = ?
        """,
        (now, json.dumps(revision_items, ensure_ascii=False), now, rev_id),
    )

    src_node = conn.execute(
        "SELECT node_id, family_id, branch_id, question_id FROM lineage_nodes WHERE node_id = ?",
        (rev["source_node_id"],),
    ).fetchone()
    created_revise_lead_id: str | None = None
    if src_node is not None:
        fid = str(src_node["family_id"] or "")
        # 若学派树活跃，写入高优 REVISE_MANUSCRIPT 前沿点供同树独立退修专员认领修订
        if fid:
            fam_row = conn.execute("SELECT family_status FROM method_families WHERE family_id = ?", (fid,)).fetchone()
            if fam_row is not None and str(fam_row["family_status"]) == "ACTIVE":
                from .control_plane.tree_frontier import add_frontier_lead
                rel_dir = str(rev["manuscript_dir_rel_path"] or "").strip() if "manuscript_dir_rel_path" in rev.keys() else ""
                goal_txt = (
                    f"【修·FIX】修订退修稿 {rev_id}（{rev['manuscript_title']}，目录 {rel_dir or '行内稿'}，第 {total_revise_after}/{max_revise_before_l2} 轮）："
                    + "; ".join(revision_items[:3])
                )
                nv = int(rev["novelty_score"] or 7)
                sv = int(rev["significance_score"] or 7)
                base_prio = 400 if tier == "TREE_VERIFIED" else 500
                revise_priority = base_prio + (nv + sv) * 5
                ld = add_frontier_lead(
                    conn,
                    question_id=qid,
                    family_id=fid,
                    source_node_id=str(src_node["node_id"]),
                    created_by_source="verifier_revise",
                    lead_kind="REVISE_MANUSCRIPT",
                    revision_mode="FIX",
                    anchor_node_id=str(src_node["node_id"]),
                    target_review_id=rev_id,
                    goal_md=goal_txt,
                    priority=revise_priority,
                )
                created_revise_lead_id = ld["lead_id"]

    return {
        "exhausted_to_l2": False,
        "local_lemma_one_shot": bool(is_local_lemma_review(rev)),
        "manuscript_lineage_key": lineage_key,
        "revise_count": total_revise_after,
        "max_revise_rounds": max_revise_before_l2,
        "revision_mode": "FIX",
        "created_revise_lead_id": created_revise_lead_id,
        "node_status": "UNCHANGED",
    }


def enqueue_salvage_revise_lead(
    conn: sqlite3.Connection,
    *,
    rev: sqlite3.Row,
    salvage_target_md: str,
    now: str,
) -> dict[str, Any]:
    """出口 3（REFUTED）条件沉船打捞：在非二次打捞的前提下，挂一条 SALVAGE 模式退修工单（上限 1 轮，优先级 300+(N+S)*5）。"""
    _ = now
    clean_target = str(salvage_target_md or "").strip()
    if not clean_target:
        return {"enqueued": False, "reason": "EMPTY_SALVAGE_TARGET"}
    if str(rev["source_type"] or "") == "COMPOSITE_FULL_GOAL":
        return {"enqueued": False, "reason": "COMPOSITE_NOT_SALVAGEABLE"}
    keys = set(rev.keys())
    already_salvaged = str(rev["salvaged_from_review_id"] or "").strip() if "salvaged_from_review_id" in keys else ""
    if already_salvaged:
        return {"enqueued": False, "reason": "NO_NESTED_SALVAGE", "salvaged_from_review_id": already_salvaged}

    src_node = conn.execute(
        "SELECT node_id, family_id, question_id FROM lineage_nodes WHERE node_id = ?",
        (rev["source_node_id"],),
    ).fetchone()
    if src_node is None or not str(src_node["family_id"] or "").strip():
        return {"enqueued": False, "reason": "SOURCE_NODE_OR_FAMILY_MISSING"}
    fid = str(src_node["family_id"])
    fam_row = conn.execute("SELECT family_status FROM method_families WHERE family_id = ?", (fid,)).fetchone()
    if fam_row is None or str(fam_row["family_status"]) != "ACTIVE":
        return {"enqueued": False, "reason": "FAMILY_NOT_ACTIVE"}

    from .control_plane.tree_frontier import add_frontier_lead

    nv = int(rev["novelty_score"] or 7)
    sv = int(rev["significance_score"] or 7)
    salvage_priority = 300 + (nv + sv) * 5
    rev_id = str(rev["review_id"])
    ld = add_frontier_lead(
        conn,
        question_id=str(rev["question_id"]),
        family_id=fid,
        source_node_id=str(src_node["node_id"]),
        created_by_source="verifier_revise",
        lead_kind="REVISE_MANUSCRIPT",
        revision_mode="SALVAGE",
        anchor_node_id=str(src_node["node_id"]),
        target_review_id=rev_id,
        goal_md=f"【捞·SALVAGE】从证伪稿 {rev_id}（{rev['manuscript_title']}）中剥离主命题，独立重写局部成果：{clean_target[:2000]}",
        priority=salvage_priority,
    )
    return {
        "enqueued": True,
        "created_salvage_lead_id": ld["lead_id"],
        "revision_mode": "SALVAGE",
        "priority": salvage_priority,
    }


def enqueue_exploit_ticket_if_present(
    conn: sqlite3.Connection,
    *,
    question_id: str,
    review_id: str,
    exploit_ticket_payload: dict[str, Any] | None,
    now: str,
) -> str | None:
    """盲审发现评测器漏洞/反作弊漏洞时同事务签发 EXPLOIT 工单交工造司修补。"""
    if not isinstance(exploit_ticket_payload, dict) or not exploit_ticket_payload:
        return None
    tid = f"tkt_{uuid.uuid4().hex[:10]}"
    inst_id = str(exploit_ticket_payload.get("instrument_id") or "").strip() or None
    payload = {"source": "library_verifier", "review_id": review_id, **exploit_ticket_payload}
    conn.execute(
        """
        INSERT INTO works_engineering_queue(ticket_id, question_id, ticket_type, instrument_id, payload_json, status, created_at, updated_at)
        VALUES (?, ?, 'EXPLOIT', ?, ?, 'OPEN', ?, ?)
        """,
        (tid, question_id, inst_id, json.dumps(payload, ensure_ascii=False), now, now),
    )
    return tid


def fulfill_open_gaps_and_wake_branches(
    conn: sqlite3.Connection,
    *,
    question_id: str,
    fulfilled_gap_ids: list[str] | None,
    fulfilled_by_l3_id: str,
    now: str,
) -> list[dict[str, Any]]:
    """原子核销 open_lemma_gaps（含 LOAD_BEARING 与 NON_BLOCKING 备忘池）并通过正门前沿队列唤醒受阻分支。

    v0.4.2：彻底废除旁路 INSERT 复用旧工作树目录的野节点插入；核销阻塞引理后：
    1. 将原 BLOCKED_L4B 节点平滑封存为 SEALED（完整保留原目录与快照）；
    2. 若所属学派树处于 BLOCKED，恢复为 ACTIVE；
    3. 向目标树 tree_frontier_leads 写入 priority=240 的高优唤醒前沿（source='gap_fulfilled'），
       由事务提交后的 reconcile_tree_frontier_spawns 建洁净新目录并严格按 slot_quota 守恒派发。
    """
    clean_ids = [str(g).strip() for g in (fulfilled_gap_ids or []) if str(g).strip()]
    if not clean_ids:
        return []

    from .control_plane.tree_frontier import add_frontier_lead

    woken: list[dict[str, Any]] = []
    for gid in clean_ids:
        gap = conn.execute(
            "SELECT * FROM open_lemma_gaps WHERE gap_id = ? AND question_id = ? AND status = 'OPEN'",
            (gid, question_id),
        ).fetchone()
        if gap is None:
            continue
        conn.execute(
            """
            UPDATE open_lemma_gaps
            SET status = 'FULFILLED', fulfilled_by_entry_id = ?, fulfilled_at = ?
            WHERE gap_id = ?
            """,
            (fulfilled_by_l3_id, now, gid),
        )
        blk_nid = str(gap["blocked_node_id"] or "").strip()
        blk_node = (
            conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ? AND node_status = 'BLOCKED_L4B'", (blk_nid,)).fetchone()
            if blk_nid
            else None
        )
        queued_lead_id: str | None = None
        if blk_node is not None:
            try:
                old_reqs = json.loads(blk_node["requires_json"] or "[]")
                if not isinstance(old_reqs, list):
                    old_reqs = []
            except Exception:
                old_reqs = []
            cleaned_reqs: list[str] = []
            for req in old_reqs:
                r_str = str(req or "").strip()
                if not r_str:
                    continue
                if r_str.startswith("L3-"):
                    l3_row = conn.execute(
                        "SELECT is_active FROM internal_research_ledger WHERE entry_id = ? AND ledger_type = 'L3_VERIFIED'",
                        (r_str,),
                    ).fetchone()
                    if l3_row is not None and int(l3_row["is_active"] or 0) == 0:
                        continue
                if r_str not in cleaned_reqs:
                    cleaned_reqs.append(r_str)
            if fulfilled_by_l3_id and fulfilled_by_l3_id not in cleaned_reqs:
                cleaned_reqs.append(fulfilled_by_l3_id)

            conn.execute(
                "UPDATE lineage_nodes SET node_status = 'SEALED', reopen_condition = ?, updated_at = ? WHERE node_id = ?",
                (f"悬赏缺口 {gid} 已由 {fulfilled_by_l3_id} 核销唤醒", now, blk_nid),
            )
            fam_id = str(blk_node["family_id"] or gap["blocked_family_id"] or "").strip()
            if fam_id:
                conn.execute(
                    "UPDATE method_families SET family_status = 'ACTIVE', blocking_lemma = NULL WHERE family_id = ? AND family_status = 'BLOCKED'",
                    (fam_id,),
                )
                gap_stmt = str(gap["formal_statement_md"] or "").strip()[:400]
                wake_goal = (
                    f"【悬赏 {gid} 已由 {fulfilled_by_l3_id} 核销唤醒】原阻塞命题已确立（{gap_stmt}）。"
                    f"请从锚点 `{blk_nid}` 继续推进，并按需挂载复用 `{fulfilled_by_l3_id}` 结论与胶囊。"
                )
                lead = add_frontier_lead(
                    conn,
                    question_id=question_id,
                    family_id=fam_id,
                    source_node_id=blk_nid,
                    created_by_source="gap_fulfilled",
                    lead_kind="EXTEND",
                    anchor_node_id=blk_nid,
                    requires=cleaned_reqs,
                    goal_md=wake_goal,
                    priority=240,
                )
                queued_lead_id = str(lead["lead_id"])
            conn.execute(
                """
                UPDATE subproblem_runtime_state
                SET dispatch_state = 'DISPATCHING', block_reason_code = '', block_detail_md = '', updated_at = ?
                WHERE question_id = ? AND desired_state = 'ACTIVE' AND dispatch_state = 'PAUSED_BLOCKED'
                  AND block_reason_code = 'ALL_BRANCHES_BLOCKED'
                """,
                (now, question_id),
            )
        woken.append(
            {
                "gap_id": gid,
                "blocked_node_id": blk_nid or None,
                "queued_lead_id": queued_lead_id,
                "fulfilled_by_l3_id": fulfilled_by_l3_id,
            }
        )
    return woken


def apply_stage2_core_and_supersedes(
    conn: sqlite3.Connection,
    *,
    entry_id: str,
    question_id: str,
    rev: sqlite3.Row,
    confirmed_supersedes_ids: list[str] | None,
    delivery_notes_md: str,
    session_id: str,
    now: str,
) -> dict[str, Any]:
    """入驻 CORE 后的原子取代与附记（v0.4 唯一状态变更点，编年史官纯只读）：

    1. 对 confirmed_supersedes_ids（缺省回退读手稿声明的 declared_supersedes_json）
       同事务原子置 entry_tier='SUPERSEDED', superseded_by_entry_id=entry_id 并写 SUPERSEDES 边；
    2. 写入 capsule_api_md 与非阻塞润色附记 delivery_notes_md。
    """
    if confirmed_supersedes_ids is None:
        try:
            parsed_decl = json.loads(str(rev["declared_supersedes_json"] or "[]"))
            sup_candidates = [str(s).strip() for s in (parsed_decl if isinstance(parsed_decl, list) else []) if str(s).strip()]
        except Exception:
            sup_candidates = []
    else:
        sup_candidates = [str(s).strip() for s in confirmed_supersedes_ids if str(s).strip()]

    superseded_done: list[str] = []
    skipped_drifted: list[str] = []
    for old_id in dict.fromkeys(sup_candidates):
        if old_id == entry_id:
            continue
        old_row = conn.execute(
            "SELECT entry_id, question_id, superseded_by_entry_id FROM internal_research_ledger WHERE entry_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1",
            (old_id,),
        ).fetchone()
        if old_row is None or str(old_row["question_id"]) != question_id:
            skipped_drifted.append(old_id)
            continue
        if str(old_row["superseded_by_entry_id"] or "").strip():
            # 馆藏漂移幂等过滤：退修期间该旧 L3 已被他稿抢先取代，静默跳过绝不炸终审
            skipped_drifted.append(old_id)
            continue
        conn.execute(
            "UPDATE internal_research_ledger SET entry_tier = 'SUPERSEDED', superseded_by_entry_id = ? WHERE entry_id = ?",
            (entry_id, old_id),
        )
        conn.execute(
            """
            INSERT INTO epistemic_edges(edge_id, source_id, target_id, edge_track, edge_type, session_id, metadata_json, created_at)
            VALUES (?, ?, ?, 'CLAIM_DECLARED', 'SUPERSEDES', ?, '{}', ?)
            """,
            (f"ce_{uuid.uuid4().hex[:12]}", entry_id, old_id, session_id, now),
        )
        superseded_done.append(old_id)

    cap_api = str(rev["capsule_api_md"] or "").strip() if "capsule_api_md" in rev.keys() else ""
    d_notes = str(delivery_notes_md or "").strip()[:3000]
    conn.execute(
        """
        UPDATE internal_research_ledger
        SET entry_tier = 'CORE', supersedes_ids_json = ?, capsule_api_md = ?, delivery_notes_md = ?
        WHERE entry_id = ?
        """,
        (json.dumps(superseded_done, ensure_ascii=False), cap_api, d_notes, entry_id),
    )
    return {
        "entry_tier": "CORE",
        "superseded_entry_ids": superseded_done,
        "skipped_drifted_supersedes_ids": skipped_drifted,
        "has_delivery_notes": bool(d_notes),
    }

def record_verifier_ambiguous_alert(
    conn: sqlite3.Connection, *, question_id: str, review_id: str, alert_md: str, now: str
) -> str | None:
    """盲审官发现题面歧义时登记合规告警并通知 gw_chief（供 Stage 1/2/3 共用）。"""
    clean = str(alert_md or "").strip()
    s_norm = "".join(ch for ch in clean.lower() if ch not in " \t\r\n，。、：:；;（）()[]【】-—_")
    noop_prefixes = ("无歧义", "无新歧义", "无题面歧义", "未发现歧义", "暂无歧义", "无须告警", "无需告警", "无告警", "none", "null", "n/a", "na", "noambigu")
    if len(clean) < 5 or any(s_norm.startswith(p) for p in noop_prefixes):
        return None
    aid = f"ca_{uuid.uuid4().hex[:10]}"
    conn.execute(
        """
        INSERT INTO compliance_alerts(alert_id, stage, status, blocking_questions_json, notes, created_at)
        VALUES (?, 'AMBIGUOUS_SPEC_ALERT', 'ALERT_AMBIGUOUS_SPEC', ?, ?, ?)
        """,
        (aid, json.dumps([question_id], ensure_ascii=False), f"[library_verifier:{review_id}] {clean[:2000]}", now),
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
            "review_id": review_id,
            "notes": clean[:1000],
        },
    )
    return aid
