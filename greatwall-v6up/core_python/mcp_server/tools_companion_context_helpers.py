"""lineage_companion 上下文投影与研讨会实时看板辅助函数（从 tools_companion.py 拆出，严守 <900 行红线）。"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .control_plane.wave_board_reader import build_posts_index, compact_hard_ledger
from .control_plane.wave_ledger import build_wave_hard_ledger

_ACTIVE_CONF_STATUSES = (
    "ROUND_1_OPEN_POSTS",
    "FREE_DISCUSSION",
    "ROUND_2_PEER_REPLIES",
    "CHAIR_MODERATION",
    "FOLLOWUP_DEBATE",
    "PORTFOLIO_DISCUSSION",
    "PORTFOLIO_MODERATION",
    "PORTFOLIO_FOLLOWUP",
    "SESSION1_R1_POSTERS",
    "SESSION1_R2_VISITING",
    "SESSION1_R3_CHECKOUT",
    "SESSION1_MINUTES",
    "SESSION2_R1_POSTERS",
    "SESSION2_R2_VISITING",
    "SESSION2_R3_CHECKOUT",
    "PORTFOLIO_COUNCIL",
    "ROUND_1_CRITIQUE",
    "ROUND_2_REBUTTAL",
    "SURVEY_REFRESHING",
)
# 普通主线 PRE_SPAWN 物理剔除 CLOSED_REVISE / CLOSED_LOW_VALUE，严禁退修/低价值评价倒灌主线
_FEEDBACK_REVIEW_STATUSES = (
    "CLOSED_REFUTED",
    "CLOSED_DUPLICATE",
    "CLOSED_TREE_VERIFIED",
)


def _loads_list_safe(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def unconsumed_review_feedback(
    conn: sqlite3.Connection, *, question_id: str, family_id: str, node_id: str
) -> list[dict[str, Any]]:
    """收集本树未消费审稿反馈（含 VERIFIED_IN_TREE 的 Tree-Verified 回写提示）。"""
    ph = ",".join("?" for _ in _FEEDBACK_REVIEW_STATUSES)
    rows = conn.execute(
        f"""
        SELECT r.review_id, r.manuscript_title, r.review_status, r.final_verdict,
               r.revision_requests_json, r.delivery_notes_md, r.manuscript_dir_rel_path,
               r.duplicate_of_entry_id, r.source_node_id, r.updated_at
        FROM review_queue r
        WHERE r.feedback_consumed_at IS NULL
          AND r.review_status IN ({ph})
          AND (
              r.source_node_id = ?
              OR (? != '' AND EXISTS (
                  SELECT 1 FROM lineage_nodes n WHERE n.node_id = r.source_node_id AND n.family_id = ?
              ))
              OR (? = '' AND EXISTS (
                  SELECT 1 FROM lineage_nodes n WHERE n.node_id = r.source_node_id AND n.question_id = ?
              ))
          )
        ORDER BY r.updated_at DESC LIMIT 6
        """,
        (*_FEEDBACK_REVIEW_STATUSES, node_id, family_id, family_id, family_id, question_id),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        status = str(r["review_status"])
        item: dict[str, Any] = {
            "review_id": str(r["review_id"]),
            "manuscript_title": str(r["manuscript_title"] or ""),
            "review_status": status,
            "final_verdict": r["final_verdict"],
            "manuscript_dir_rel_path": str(r["manuscript_dir_rel_path"] or ""),
            "revision_requests": _loads_list_safe(r["revision_requests_json"]),
        }
        if status == "CLOSED_TREE_VERIFIED":
            item["hint"] = (
                "【CLOSED_TREE_VERIFIED】本树常规推进已通过验真并原子回写 [✅ Tree-Verified] 至源节点微仓库；"
                "未入驻中央 CORE L3，无需退修，可直接在谱系树图中查看徽章。"
            )
        elif status == "CLOSED_DUPLICATE":
            item["duplicate_of_entry_id"] = r["duplicate_of_entry_id"]
            item["hint"] = "【CLOSED_DUPLICATE】与既有在役条目实质重复：请改换科学问题或引用既有条目，勿原样重投。"
        elif status == "CLOSED_REVISE":
            item["hint"] = "【CLOSED_REVISE】Stage 2 已批准针对高价值手稿的返工退修，请按 revision_requests 实质修订后通过 manuscript_submissions.revises_review_id 重投。"
        elif status == "CLOSED_LOW_VALUE":
            item["hint"] = "【CLOSED_LOW_VALUE】Stage 2 判定该存在技术缺陷的稿件学术增量不足，已轻结案（不污染 L2/L3 亦不强制退修）。"
        out.append(item)
    return out


def build_companion_conference_payload(
    conn: sqlite3.Connection, qid: str, *, viewer_node_id: str = ""
) -> dict[str, Any] | None:
    """构造参会伴随可见的研讨会实时负载（内置最新动态 hard_ledger，根治会中看板快照陈旧）。"""
    ph = ",".join("?" for _ in _ACTIVE_CONF_STATUSES)
    conf = conn.execute(
        f"""
        SELECT conference_id, question_id, wave_no, status, critiques_ledger_json,
               agenda_json, human_agenda_md, board_state_json, created_at
        FROM wave_conferences
        WHERE question_id = ? AND status IN ({ph})
        ORDER BY wave_no DESC LIMIT 1
        """,
        (qid, *_ACTIVE_CONF_STATUSES),
    ).fetchone()
    if conf is None:
        return None
    status = str(conf["status"])
    board_obj = json.loads(conf["board_state_json"] or "{}")
    if not isinstance(board_obj, dict):
        board_obj = {}
    all_posts = list(board_obj.get("posts") or [])
    if not all_posts:
        all_posts = json.loads(conf["critiques_ledger_json"] or "[]")
    cur_round = int(board_obj.get("current_round_no") or 1)
    cur_sec_round = int(board_obj.get("section_round") or 1)
    ngt_blind = status in ("ROUND_1_OPEN_POSTS", "ROUND_1_CRITIQUE")
    portfolio_r1_blind = status == "PORTFOLIO_DISCUSSION" and cur_sec_round == 1
    if ngt_blind and viewer_node_id:
        def _visible_in_r1(post: Any) -> bool:
            if not isinstance(post, dict):
                return False
            return (
                str(post.get("node_id") or "") == viewer_node_id
                or str(post.get("speech_act") or "") == "HUMAN_AGENDA_INJECTION"
            )
        visible_posts = [p for p in all_posts if _visible_in_r1(p)]
    elif portfolio_r1_blind and viewer_node_id:
        visible_posts = [
            p for p in all_posts
            if isinstance(p, dict) and not (
                str(p.get("section") or "ACADEMIC").upper() == "PORTFOLIO"
                and int(p.get("round") or 0) == cur_round
                and str(p.get("node_id") or "") != viewer_node_id
            )
        ]
    else:
        visible_posts = list(all_posts)
    posts_index = build_posts_index(visible_posts)
    recent_posts_index = posts_index[-24:] if len(posts_index) > 24 else posts_index
    # 排除 posts、已随大区任务书推送的 academic_minutes_md 与重复 posts_index，杜绝跨区刷新触发 50KB Spill
    compact_board = {k: v for k, v in board_obj.items() if k not in ("posts", "academic_minutes_md", "moderation_history")}
    if board_obj.get("academic_minutes_md"):
        compact_board["academic_minutes_chars"] = len(str(board_obj.get("academic_minutes_md") or ""))
    compact_board["posts_count"] = len(visible_posts)
    compact_board["recent_posts_preview"] = [
        {
            "post_no": p.get("post_no"),
            "round": p.get("round"),
            "node_id": p.get("node_id"),
            "family_id": p.get("family_id"),
            "speech_act": p.get("speech_act"),
            "ready_to_converge": bool(p.get("ready_to_converge", False)),
            "statement_preview": str(p.get("statement_md") or "")[:360],
        }
        for p in visible_posts[-4:]
        if isinstance(p, dict)
    ]
    agenda_obj = json.loads(conf["agenda_json"] or "{}")
    if isinstance(agenda_obj, dict):
        agenda_obj.pop("hard_ledger", None)
    # 实时重算当前题面硬账本，确保参会伴随在每一轮都能立即看到会中刚过审的新 L3/L2 与最新前沿池！
    live_ledger = compact_hard_ledger(build_wave_hard_ledger(conn, qid), max_bytes=12000)
    return {
        "conference_id": str(conf["conference_id"]),
        "wave_no": int(conf["wave_no"]),
        "status": status,
        "ngt_blind_round_1": ngt_blind,
        "agenda": agenda_obj,
        "live_hard_ledger": live_ledger,
        "human_agenda_md": str(conf["human_agenda_md"] or ""),
        "board_state": compact_board,
        "posts_index": recent_posts_index,
        "posts_index_omitted_older_count": max(0, len(posts_index) - len(recent_posts_index)),
        "posts_count": len(visible_posts),
        "read_posts_hint": "如需精读任意帖号（含更早轮次）或某轮全部发言全文，请调用 read_conference_posts(conference_id, post_nos=[...] 或 round_no=...)。",
    }
