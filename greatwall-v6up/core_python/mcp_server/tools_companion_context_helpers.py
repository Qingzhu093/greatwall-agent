"""lineage_companion 审稿反馈投影辅助函数（老版伴随参会负载已物理退役）。"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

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
