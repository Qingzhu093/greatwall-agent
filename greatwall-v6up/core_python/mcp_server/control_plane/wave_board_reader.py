"""GreatWall Agent v0.4.2 研讨会共享看板目录索引、分批无损读帖与多轮自由讨论收口辅助。"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db_schema import ERR_NOT_FOUND, FailClosedError

_MAX_POSTS_BATCH_BYTES = 36000


def _one_line(text: Any, max_chars: int = 120) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= max_chars:
        return s
    return s[: max(10, max_chars - 1)].rstrip(" ，,;；:：") + "…"


def build_posts_index(posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """生成极简楼层目录清单（每帖约 180 B），彻底取代将万字帖文硬塞入 get_conference_dossier。"""
    index: list[dict[str, Any]] = []
    for p in posts or []:
        if not isinstance(p, dict):
            continue
        stmt = str(p.get("statement_md") or "")
        index.append(
            {
                "post_no": int(p.get("post_no") or 0),
                "round": int(p.get("round") or 0),
                "node_id": str(p.get("node_id") or ""),
                "family_id": str(p.get("family_id") or ""),
                "speech_act": str(p.get("speech_act") or ""),
                "reply_to_post_nos": list(p.get("reply_to_post_nos") or []),
                "ready_to_converge": bool(p.get("ready_to_converge", False)),
                "chars": len(stmt),
                "preview": _one_line(stmt, 120),
            }
        )
    return index


def read_conference_posts_batch(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    post_nos: list[int] | None = None,
    round_no: int | None = None,
    offset: int = 0,
    limit: int = 6,
    caller_role: str = "conference_chair",
    caller_node_id: str = "",
) -> dict[str, Any]:
    """按帖号列表或轮次分批无损精读研讨会发言全文（单次硬控 < 36 KB，严守 R1 NGT 盲发隔离）。"""
    conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")

    status = str(conf["status"] or "")
    board_state = json.loads(conf["board_state_json"] or "{}")
    posts = list(board_state.get("posts") or []) if isinstance(board_state, dict) else []
    if not posts:
        posts = json.loads(conf["critiques_ledger_json"] or "[]")

    # 严守 NGT 盲发隔离：参会代表在 ROUND_1_OPEN_POSTS 阶段禁止通过 read_conference_posts 偷看他人 R1 首帖
    if caller_role == "lineage_companion" and status in ("ROUND_1_OPEN_POSTS", "ROUND_1_CRITIQUE"):
        posts = [
            p for p in posts
            if int(p.get("round") or 0) != 1 or str(p.get("node_id") or "") == str(caller_node_id or "")
        ]

    wanted_nos = {int(n) for n in (post_nos or []) if isinstance(n, int) and n > 0}
    if wanted_nos:
        filtered = [p for p in posts if int(p.get("post_no") or 0) in wanted_nos]
    elif round_no is not None:
        filtered = [p for p in posts if int(p.get("round") or 0) == int(round_no)]
    else:
        filtered = list(posts)

    eff_offset = max(0, int(offset or 0))
    eff_limit = max(1, min(10, int(limit or 6)))
    window = filtered if wanted_nos else filtered[eff_offset : eff_offset + eff_limit]

    kept: list[dict[str, Any]] = []
    acc_bytes = 0
    for item in window:
        b = len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
        if kept and acc_bytes + b > _MAX_POSTS_BATCH_BYTES:
            break
        kept.append(item)
        acc_bytes += b

    return {
        "conference_id": str(conference_id),
        "question_id": str(conf["question_id"]),
        "status": status,
        "total_matching_posts": len(filtered),
        "offset": eff_offset,
        "returned_count": len(kept),
        "has_more": (eff_offset + len(kept) < len(filtered)) if not wanted_nos else (len(kept) < len(window)),
        "next_offset": eff_offset + len(kept),
        "bytes": acc_bytes,
        "posts": kept,
    }
