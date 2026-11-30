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
    if row["review_status"] != "STAGE2_UNBLIND":
        raise FailClosedError(ERR_LOCKED, f"审稿单 {review_id} 已有终判")


def review_author(conn: sqlite3.Connection, review: sqlite3.Row) -> tuple[str | None, str | None, str | None]:
    if review["source_type"] == "COMPOSITE_FULL_GOAL":
        return None, None, None
    node = conn.execute(
        "SELECT node_id, branch_id, family_id FROM lineage_nodes WHERE node_id = ?",
        (review["source_node_id"],),
    ).fetchone()
    return tuple(node) if node is not None else (review["source_node_id"], None, None)


def build_peer_calibration_pack(conn: sqlite3.Connection, question_id: str) -> dict[str, Any]:
    contract = conn.execute(
        "SELECT goal_and_completion_md, latest_ruling_summary_md FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    papers = conn.execute(
        """
        SELECT entry_id, title, scope_md, author_family_id, rigor_score, novelty_score,
               significance_score, overall_score, publish_tier, verified_spec_revision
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
          AND ledger_type = 'L3_VERIFIED' AND is_active = 1 AND publish_tier != 'MARGINAL_NOTE'
          AND verified_spec_revision >= ? AND rigor_score >= 7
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
            entry_id, question_id, ledger_type, l3_entry_kind, goal_coverage, publish_tier, l2_category,
            title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md,
            body_proof_or_code_md, bound_obs_ids_json, verified_review_id,
            verified_spec_revision, is_active, created_at, author_node_id, author_branch_id, author_family_id,
            rigor_score, novelty_score, significance_score, reviewer_comment_md, entry_tier
        ) VALUES (?, ?, 'L2_FAILURE_RECORD', NULL, NULL, '', ?, ?, ?, NULL, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, '')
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
    max_revise_before_l2 = int(cfg.get("max_revise_rounds_before_l2", 2))
    total_revise_after = prior_revises + 1

    # 第 3 次 REVISE（prior_revises >= 2）自动终结退修链入 L2(UNRESOLVED_OBJECTION)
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
            abstract_md=reason_text or "; ".join(revision_items) or "同退修链满 3 次退修仍未消解核心异议",
            refuted_scope=reason_text or "; ".join(revision_items) or "退修链超限未解异议",
            now=now,
            seal_source_node=False,
        )
        return {
            "exhausted_to_l2": True,
            "manuscript_lineage_key": lineage_key,
            "revise_count": total_revise_after,
            "created_l2_id": l2_id,
            "node_status": "UNCHANGED",
        }

    # 3. 常规异步退修：记 CLOSED_REVISE，向同树前沿池挂 REVISE_MANUSCRIPT 并投递反馈（严禁篡改已封存原节点！）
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
        # 若学派树活跃，写入高优 REVISE_MANUSCRIPT 前沿点供同树后续铲子认领修订
        if fid:
            fam_row = conn.execute("SELECT family_status FROM method_families WHERE family_id = ?", (fid,)).fetchone()
            if fam_row is not None and str(fam_row["family_status"]) == "ACTIVE":
                from .control_plane.tree_frontier import add_frontier_lead
                rel_dir = str(rev["manuscript_dir_rel_path"] or "").strip() if "manuscript_dir_rel_path" in rev.keys() else ""
                goal_txt = (
                    f"修订退修稿 {rev_id}（{rev['manuscript_title']}，目录 {rel_dir or '行内稿'}，第 {total_revise_after} 次退修）："
                    + "; ".join(revision_items[:4])
                )
                ld = add_frontier_lead(
                    conn,
                    question_id=qid,
                    family_id=fid,
                    source_node_id=str(src_node["node_id"]),
                    created_by_source="companion",
                    lead_kind="REVISE_MANUSCRIPT",
                    anchor_node_id=str(src_node["node_id"]),
                    target_review_id=rev_id,
                    goal_md=goal_txt,
                    priority=400,
                )
                created_revise_lead_id = ld["lead_id"]

        # 将审稿意见同步推送给同树最新活跃节点（若有）
        latest = conn.execute(
            """
            SELECT node_id FROM lineage_nodes
            WHERE question_id = ? AND ((? != '' AND family_id = ?) OR branch_id = ?)
            ORDER BY CASE WHEN node_status IN ('EXPLORING', 'ACTIVE_REVISING') THEN 0 ELSE 1 END,
                     generation DESC, created_at DESC
            LIMIT 1
            """,
            (qid, fid, fid, str(src_node["branch_id"])),
        ).fetchone()
        if latest is not None:
            item = {
                "review_id": rev_id,
                "manuscript_lineage_key": lineage_key,
                "revise_round": total_revise_after,
                "revision_requests": revision_items,
                "created_at": now,
            }
            conn.execute(
                """
                UPDATE lineage_nodes SET pending_review_feedback_json =
                    json_insert(pending_review_feedback_json, '$[#]', json(?)) WHERE node_id = ?
                """,
                (json.dumps(item, ensure_ascii=False), latest["node_id"]),
            )
            enqueue_runtime_effect(
                conn,
                effect_key=f"review_feedback:{rev_id}",
                kind="DELIVER_BRANCH_NOTE",
                target_type="NODE",
                target_id=str(latest["node_id"]),
                payload={"message": f"投稿 {rev_id} 已退修（第 {total_revise_after} 轮），请查阅待处理审稿意见。"},
            )

    return {
        "exhausted_to_l2": False,
        "local_lemma_one_shot": bool(is_local_lemma_review(rev)),
        "manuscript_lineage_key": lineage_key,
        "revise_count": total_revise_after,
        "created_revise_lead_id": created_revise_lead_id,
        "node_status": "UNCHANGED",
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
    """原子核销 open_lemma_gaps 并自动唤醒受阻的 BLOCKED_L4B 分支（建新代 EXPLORING + 投递 WAKE_BLOCKED_BRANCH）。"""
    clean_ids = [str(g).strip() for g in (fulfilled_gap_ids or []) if str(g).strip()]
    if not clean_ids:
        return []

    woken: list[dict[str, Any]] = []
    active_spec_rev = get_subproblem_active_spec_revision(conn, question_id)
    for gid in clean_ids:
        gap = conn.execute(
            "SELECT * FROM open_lemma_gaps WHERE gap_id = ? AND question_id = ? AND status = 'OPEN' AND gap_tier = 'LOAD_BEARING'",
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
        next_node_id = None
        if blk_node is not None:
            next_node_id = f"node_{question_id.lower()}_{uuid.uuid4().hex[:8]}"
            # 清理已失效（被撤回 is_active=0）的旧前置，并把刚核销的新 L3 注入下代依赖与交接遗嘱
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

            gap_stmt = str(gap["formal_statement_md"] or "").strip()[:300]
            prev_will = str(blk_node["will_md"] or "").strip()
            wake_will = (
                f"[悬赏缺口 {gid} 已由 {fulfilled_by_l3_id} 核销唤醒]\n"
                f"核销引理：{fulfilled_by_l3_id}（原缺口：{gap_stmt}）。请直接检索并复用 {fulfilled_by_l3_id} 继续推进。"
                + (f"\n原节点遗嘱：{prev_will}" if prev_will else "")
            )[:1800]

            conn.execute(
                "UPDATE lineage_nodes SET node_status = 'CLOSED', updated_at = ? WHERE node_id = ?",
                (now, blk_nid),
            )
            conn.execute(
                """
                INSERT INTO lineage_nodes(
                    node_id, question_id, branch_id, family_id, parent_node_id, generation, node_status,
                    worktree_abs_path, retained_snapshot_abs_path, mechanism_summary, requires_json,
                    revise_count, inplace_repair_count, last_revision_requests_json, spec_revision,
                    branch_kind, protection_generations_left, branch_budget_nodes_left, companion_session_id,
                    will_md, reopen_condition, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'EXPLORING', ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    next_node_id,
                    question_id,
                    str(blk_node["branch_id"]),
                    blk_node["family_id"],
                    blk_nid,
                    int(blk_node["generation"]) + 1,
                    str(blk_node["worktree_abs_path"]),
                    blk_node["retained_snapshot_abs_path"],
                    str(blk_node["mechanism_summary"] or "")[:99],
                    json.dumps(cleaned_reqs, ensure_ascii=False),
                    int(blk_node["revise_count"] or 0),
                    str(blk_node["last_revision_requests_json"] or "[]"),
                    active_spec_rev,
                    str(blk_node["branch_kind"] or "PURE"),
                    max(1, int(blk_node["protection_generations_left"] or 0)),
                    blk_node["branch_budget_nodes_left"] if "branch_budget_nodes_left" in blk_node.keys() else None,
                    f"gw-comp-{next_node_id}",
                    wake_will,
                    f"悬赏缺口 {gid} 已由 {fulfilled_by_l3_id} 核销唤醒",
                    now,
                    now,
                ),
            )
            enqueue_runtime_effect(
                conn,
                effect_key=f"wake_gap:{gid}:{next_node_id}",
                kind="WAKE_BLOCKED_BRANCH",
                target_type="NODE",
                target_id=next_node_id,
                payload={"gap_id": gid, "fulfilled_by_l3_id": fulfilled_by_l3_id, "previous_node_id": blk_nid, "question_id": question_id},
            )
            # 若子题此前因 ALL_BRANCHES_BLOCKED 暂停，自动恢复 DISPATCHING
            conn.execute(
                """
                UPDATE subproblem_runtime_state
                SET dispatch_state = 'DISPATCHING', block_reason_code = '', block_detail_md = '', updated_at = ?
                WHERE question_id = ? AND desired_state = 'ACTIVE' AND dispatch_state = 'PAUSED_BLOCKED'
                  AND block_reason_code = 'ALL_BRANCHES_BLOCKED'
                """,
                (now, question_id),
            )
        woken.append({"gap_id": gid, "woken_node_id": next_node_id, "fulfilled_by_l3_id": fulfilled_by_l3_id})
    return woken


def apply_stage2_source_tier_and_supersedes(
    conn: sqlite3.Connection,
    *,
    entry_id: str,
    question_id: str,
    rev: sqlite3.Row,
    publish_tier: str,
    entry_tier: str | None,
    parent_entry_id: str | None,
    confirmed_supersedes_ids: list[str] | None,
    delivery_notes_md: str,
    session_id: str,
    now: str,
) -> dict[str, Any]:
    """v0.3.4 源头三层馆藏定性与原子取代机制（唯一状态变更点，编年史官纯只读）：
    1. 确定 entry_tier ('CORE' | 'ADDENDUM') 并绑定可选 parent_entry_id（写 ADDENDUM_OF 边）；
    2. 对 confirmed_supersedes_ids（或回退读取手稿声明 declared_supersedes_json 中由审稿确认的同题旧 L3）
       同事务原子置 entry_tier='SUPERSEDED', superseded_by_entry_id=entry_id 并写 SUPERSEDES 边；
    3. 写入 capsule_api_md 与非阻塞润色附记 delivery_notes_md。
    """
    eff_parent = str(parent_entry_id or (rev["declared_parent_entry_id"] if "declared_parent_entry_id" in rev.keys() else "") or "").strip() or None
    raw_etier = str(entry_tier or "").strip().upper()
    if publish_tier == "MARGINAL_NOTE" or eff_parent:
        eff_etier = "ADDENDUM" if raw_etier != "CORE" or publish_tier == "MARGINAL_NOTE" else "CORE"
        if eff_parent and raw_etier == "":
            eff_etier = "ADDENDUM"
    else:
        eff_etier = "ADDENDUM" if raw_etier == "ADDENDUM" else "CORE"

    if eff_parent:
        p_exists = conn.execute(
            "SELECT entry_id FROM internal_research_ledger WHERE entry_id = ? AND ledger_type = 'L3_VERIFIED'",
            (eff_parent,),
        ).fetchone()
        if p_exists is None:
            raise FailClosedError(ERR_INVALID_INPUT, f"挂载母本 parent_entry_id={eff_parent!r} 不存在或非 L3 条目")

    if confirmed_supersedes_ids is None:
        raw_decl_sup = str(rev["declared_supersedes_json"] or "[]") if "declared_supersedes_json" in rev.keys() else "[]"
        try:
            parsed_decl = json.loads(raw_decl_sup)
            sup_candidates = [str(s).strip() for s in (parsed_decl if isinstance(parsed_decl, list) else []) if str(s).strip()]
        except Exception:
            sup_candidates = []
    else:
        sup_candidates = [str(s).strip() for s in confirmed_supersedes_ids if str(s).strip()]
    superseded_done: list[str] = []
    if eff_etier == "CORE":
        for old_id in dict.fromkeys(sup_candidates):
            if old_id == entry_id:
                continue
            old_row = conn.execute(
                "SELECT entry_id, question_id FROM internal_research_ledger WHERE entry_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1",
                (old_id,),
            ).fetchone()
            if old_row is None or str(old_row["question_id"]) != question_id:
                raise FailClosedError(ERR_INVALID_INPUT, f"待取代旧条目 {old_id!r} 不存在或不属于同子题 {question_id}")
            conn.execute(
                """
                UPDATE internal_research_ledger
                SET entry_tier = 'SUPERSEDED', superseded_by_entry_id = ?
                WHERE entry_id = ?
                """,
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

    if eff_parent:
        conn.execute(
            """
            INSERT INTO epistemic_edges(edge_id, source_id, target_id, edge_track, edge_type, session_id, metadata_json, created_at)
            VALUES (?, ?, ?, 'CLAIM_DECLARED', 'ADDENDUM_OF', ?, '{}', ?)
            """,
            (f"ce_{uuid.uuid4().hex[:12]}", entry_id, eff_parent, session_id, now),
        )

    cap_api = str(rev["capsule_api_md"] or "").strip() if "capsule_api_md" in rev.keys() else ""
    d_notes = str(delivery_notes_md or "").strip()[:3000]
    conn.execute(
        """
        UPDATE internal_research_ledger
        SET entry_tier = ?, parent_entry_id = ?, supersedes_ids_json = ?, capsule_api_md = ?, delivery_notes_md = ?
        WHERE entry_id = ?
        """,
        (eff_etier, eff_parent, json.dumps(superseded_done, ensure_ascii=False), cap_api, d_notes, entry_id),
    )
    return {
        "entry_tier": eff_etier,
        "parent_entry_id": eff_parent,
        "superseded_entry_ids": superseded_done,
        "has_delivery_notes": bool(d_notes),
    }
