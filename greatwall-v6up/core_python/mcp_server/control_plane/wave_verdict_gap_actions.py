"""GreatWall Agent v0.4.2 研讨会公报悬赏治理动作（MANAGE_LEMMA_GAP）与跨树交融可逆借槽关联。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..db_schema import ERR_INVALID_INPUT, ERR_LOCKED, ERR_NOT_FOUND, FailClosedError
from ..mcp_core_helpers import next_prefixed_id
from .tree_frontier import add_frontier_lead

ALLOWED_GAP_OPS = frozenset({"CREATE", "PROMOTE_LOAD_BEARING", "DEMOTE_NON_BLOCKING", "CANCEL"})
_GAP_OP_ALIASES = {
    "CLOSE_OBSOLETE": "CANCEL",
    "CLOSE": "CANCEL",
    "PROMOTE": "PROMOTE_LOAD_BEARING",
    "DEMOTE": "DEMOTE_NON_BLOCKING",
}
_GAP_ACTION_EXAMPLE = (
    '示例：{"type":"MANAGE_LEMMA_GAP","op":"PROMOTE_LOAD_BEARING|DEMOTE_NON_BLOCKING|CANCEL","gap_id":"gap_001"}'
    '（批量可传 "gap_ids":["gap_001","gap_002"]；新建用 {"type":"MANAGE_LEMMA_GAP","op":"CREATE","formal_statement_md":"...","gap_tier":"LOAD_BEARING|NON_BLOCKING"}）'
)


def _normalize_gap_op(action: dict[str, Any]) -> str:
    raw = str(action.get("op") or action.get("gap_op") or "").strip().upper()
    return _GAP_OP_ALIASES.get(raw, raw)


def _extract_target_gap_ids(action: dict[str, Any]) -> list[str]:
    """同时兼容单数 gap_id 与复数 gap_ids 数组，保序去重返回目标悬赏编号列表。"""
    out: list[str] = []
    single = str(action.get("gap_id") or "").strip()
    if single:
        out.append(single)
    raw_multi = action.get("gap_ids")
    if isinstance(raw_multi, str):
        for part in raw_multi.split(","):
            gid = part.strip()
            if gid and gid not in out:
                out.append(gid)
    elif isinstance(raw_multi, list):
        for item in raw_multi:
            gid = str(item or "").strip()
            if gid and gid not in out:
                out.append(gid)
    return out


def validate_manage_lemma_gap_action(conn: sqlite3.Connection, qid: str, action: dict[str, Any], idx: int) -> None:
    """Pre-flight 静态与数据库校验 MANAGE_LEMMA_GAP 动作。"""
    op = _normalize_gap_op(action)
    if op not in ALLOWED_GAP_OPS:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"actions[{idx}] MANAGE_LEMMA_GAP 非法 op={op!r}，仅允许 {sorted(ALLOWED_GAP_OPS)}；{_GAP_ACTION_EXAMPLE}",
        )
    if op == "CREATE":
        stmt = str(action.get("formal_statement_md") or action.get("statement_md") or "").strip()
        if len(stmt) < 12:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"actions[{idx}] MANAGE_LEMMA_GAP(CREATE) 须提供 >=12 字的 formal_statement_md；{_GAP_ACTION_EXAMPLE}",
            )
        tier = str(action.get("gap_tier") or "LOAD_BEARING").strip().upper()
        if tier not in ("LOAD_BEARING", "NON_BLOCKING"):
            raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] MANAGE_LEMMA_GAP(CREATE) 非法 gap_tier={tier!r}")
        return

    gids = _extract_target_gap_ids(action)
    if not gids:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"actions[{idx}] MANAGE_LEMMA_GAP({op}) 必须指定 gap_id（或 gap_ids 数组）；{_GAP_ACTION_EXAMPLE}",
        )
    for gid in gids:
        row = conn.execute(
            "SELECT gap_id, status FROM open_lemma_gaps WHERE gap_id = ? AND question_id = ?",
            (gid, qid),
        ).fetchone()
        if row is None:
            raise FailClosedError(ERR_NOT_FOUND, f"actions[{idx}] 悬赏 {gid!r} 在子题 {qid!r} 中不存在")


def exec_manage_lemma_gap_action(
    conn: sqlite3.Connection,
    conf: sqlite3.Row,
    action: dict[str, Any],
    now: str,
) -> dict[str, Any]:
    """执行 MANAGE_LEMMA_GAP：在研讨会全局视野下立项、升格、降级或取消悬赏/备忘（支持单条 gap_id 或批量 gap_ids）。"""
    qid = str(conf["question_id"])
    op = _normalize_gap_op(action)
    if op == "CREATE":
        gid = next_prefixed_id(conn, "open_lemma_gaps", "gap_id", "gap_")
        stmt = str(action.get("formal_statement_md") or action.get("statement_md") or "").strip()[:2000]
        vspec = str(action.get("verification_spec_md") or "").strip()[:1000]
        tier = str(action.get("gap_tier") or "LOAD_BEARING").strip().upper()
        if tier not in ("LOAD_BEARING", "NON_BLOCKING"):
            tier = "LOAD_BEARING"
        fam_id = str(action.get("family_id") or "").strip() or None
        conn.execute(
            """
            INSERT INTO open_lemma_gaps(
                gap_id, question_id, blocked_node_id, blocked_family_id, created_by_source,
                formal_statement_md, verification_spec_md, gap_tier, status, created_at
            ) VALUES (?, ?, NULL, ?, 'conference_communique', ?, ?, ?, 'OPEN', ?)
            """,
            (gid, qid, fam_id, stmt, vspec, tier, now),
        )
        return {"op": op, "gap_id": gid, "gap_tier": tier, "status": "OPEN"}

    gids = _extract_target_gap_ids(action)
    if op == "PROMOTE_LOAD_BEARING":
        for gid in gids:
            conn.execute(
                "UPDATE open_lemma_gaps SET gap_tier = 'LOAD_BEARING' WHERE gap_id = ? AND question_id = ? AND status = 'OPEN'",
                (gid, qid),
            )
        res: dict[str, Any] = {"op": op, "gap_id": gids[0], "gap_tier": "LOAD_BEARING"}
    elif op == "DEMOTE_NON_BLOCKING":
        for gid in gids:
            conn.execute(
                "UPDATE open_lemma_gaps SET gap_tier = 'NON_BLOCKING' WHERE gap_id = ? AND question_id = ? AND status = 'OPEN'",
                (gid, qid),
            )
        res = {"op": op, "gap_id": gids[0], "gap_tier": "NON_BLOCKING"}
    else:
        for gid in gids:
            conn.execute(
                "UPDATE open_lemma_gaps SET status = 'CANCELLED' WHERE gap_id = ? AND question_id = ? AND status = 'OPEN'",
                (gid, qid),
            )
        res = {"op": "CANCEL", "gap_id": gids[0], "status": "CANCELLED"}
    if len(gids) > 1:
        res["gap_ids"] = gids
    return res


def infer_borrowed_slot_from(actions: list[dict[str, Any]], explicit_borrowed: str = "") -> str | None:
    """若合体动作未显式传 borrowed_slot_from，则自动关联同公报 Phase 1 降槽至 0 的休耕树。"""
    clean = str(explicit_borrowed or "").strip()
    if clean:
        return clean
    fallowed: list[str] = []
    for a in actions or []:
        if not isinstance(a, dict):
            continue
        k = str(a.get("type") or a.get("action_type") or "").strip().upper()
        if k == "SET_TREE_SLOTS" and int(a.get("slot_quota", 1) or 0) == 0:
            fid = str(a.get("family_id") or "").strip()
            if fid and fid not in fallowed:
                fallowed.append(fid)
    return fallowed[0] if len(fallowed) == 1 else None


def exec_spawn_synthesis_action(
    conn: sqlite3.Connection,
    conf: sqlite3.Row,
    action: dict[str, Any],
    now: str,
    *,
    all_actions: list[dict[str, Any]],
    clean_reqs: list[str],
) -> dict[str, Any]:
    """执行跨树双供体合体 SPAWN_SYNTHESIS：专属 SYNTHESIS_MERGE 前沿 + 可逆借槽 borrowed_slot_from。"""
    qid = str(conf["question_id"])
    primary = conn.execute(
        "SELECT * FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
        (str(action["primary_node_id"]).strip(), qid),
    ).fetchone()
    secondary = conn.execute(
        "SELECT * FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
        (str(action["secondary_node_id"]).strip(), qid),
    ).fetchone()
    if primary is None or secondary is None:
        raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid} 缺少跨树合体双供体节点")
    if str(primary["family_id"] or "") == str(secondary["family_id"] or ""):
        raise FailClosedError(ERR_LOCKED, "SPAWN_SYNTHESIS 双供体必须来自不同学派树")

    fid = str(action.get("target_family_id") or f"fam_{qid.lower()}_syn_{uuid.uuid4().hex[:6]}").strip()
    slot_quota = int(action.get("slot_quota", 1))
    goal = str(action["synthesis_goal_md"]).strip()
    sig = str(action.get("mechanism_signature") or f"跨树合体({primary['family_id']}+{secondary['family_id']}): {goal}").strip()[:200]
    contrast = str(
        action.get("orthogonal_contrast")
        or f"跨树深层耦合 {primary['family_id']}({primary['node_id']}) × {secondary['family_id']}({secondary['node_id']})：须产出超越任一单边母树的新耦合机制与边界（目标：{goal[:140]}），防退化为单边分身"
    ).strip()
    borrowed_from = infer_borrowed_slot_from(all_actions, str(action.get("borrowed_slot_from") or ""))

    if conn.execute("SELECT 1 FROM method_families WHERE question_id = ? AND family_id = ?", (qid, fid)).fetchone():
        raise FailClosedError(ERR_LOCKED, f"目标合体学派树 {fid!r} 已存在")

    conn.execute(
        """
        INSERT INTO method_families(
            family_id, question_id, mechanism_signature, declared_mechanism_signature_md, orthogonal_contrast,
            family_status, slot_quota, protection_waves_left, latest_tree_mandate_md,
            donor_node_ids_json, donor_family_ids_json, borrowed_slot_from, created_at
        ) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, 2, ?, ?, ?, ?, ?)
        """,
        (
            fid,
            qid,
            sig,
            sig,
            contrast,
            slot_quota,
            goal[:4000],
            json.dumps([str(primary["node_id"]), str(secondary["node_id"])], ensure_ascii=False),
            json.dumps([str(primary["family_id"]), str(secondary["family_id"])], ensure_ascii=False),
            borrowed_from,
            now,
        ),
    )
    goal_with_reqs = goal + (f"\n\n[前置条件] {', '.join(clean_reqs)}" if clean_reqs else "")
    lead = add_frontier_lead(
        conn,
        question_id=qid,
        family_id=fid,
        goal_md=goal_with_reqs,
        lead_kind="SYNTHESIS_MERGE",
        created_by_source="conference_communique",
        anchor_node_id=None,
        secondary_node_ids=[],
        requires=clean_reqs,
        priority=250,
    )
    return {
        "family_id": fid,
        "primary_node_id": str(primary["node_id"]),
        "secondary_node_id": str(secondary["node_id"]),
        "borrowed_slot_from": borrowed_from,
        "slot_quota": slot_quota,
        "protection_waves_left": 2,
        "seed_lead_id": lead["lead_id"],
        "requires": clean_reqs,
    }
