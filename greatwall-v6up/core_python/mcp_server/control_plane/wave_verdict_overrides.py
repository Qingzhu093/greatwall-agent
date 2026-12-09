"""研讨会公报审批差分摘要与人类/总控批复补丁引擎。"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db_schema import ERR_INVALID_INPUT, ERR_LOCKED, ERR_NOT_FOUND, FailClosedError, rw_immediate_tx
from .wave_verdict_actions import _action_kind, preflight_validate_wave_actions


def build_executive_diff_md(
    conf: sqlite3.Row,
    actions: list[dict[str, Any]],
    preflight: dict[str, Any],
) -> str:
    """生成审批卡顶部 <=300 字的 Executive Diff 摘要（树配额变化、增删动作与收敛意向）。"""
    parts: list[str] = [
        f"【{conf['question_id']} Wave {conf['wave_no']}】拟执行 {len(actions)} 项动作，调整后总槽位 {preflight['total_slots_after']}/{preflight['max_slots']}："
    ]
    for idx, a in enumerate(actions):
        kind = _action_kind(a)
        if kind == "SET_TREE_SLOTS":
            parts.append(f"[{idx}]调槽 {a.get('family_id')}->{a.get('slot_quota')}")
        elif kind == "PRUNE_BRANCH_TIP":
            parts.append(f"[{idx}]剪枝 {a.get('node_id') or a.get('target_node_id')}")
        elif kind == "ARCHIVE_FAMILY":
            parts.append(f"[{idx}]归档树 {a.get('family_id')}{'(含抢救审)' if a.get('salvage_audit') else ''}")
        elif kind == "OPEN_NEW_TREE":
            parts.append(f"[{idx}]新开树 {a.get('family_id') or 'auto'}(槽{a.get('slot_quota', 1)})")
        elif kind == "SPAWN_SYNTHESIS":
            parts.append(f"[{idx}]跨树合体 {a.get('primary_node_id')}+{a.get('secondary_node_id')}")
        elif kind == "DISCRIMINATOR":
            parts.append(f"[{idx}]判别工单 {a.get('instrument_id') or 'NEW'}")
        elif kind == "MANAGE_FRONTIER_POOL":
            parts.append(f"[{idx}]前沿池 {a.get('op') or a.get('pool_op')} {a.get('family_id') or a.get('lead_id') or ''}".strip())
        elif kind == "RESOLVE_HOLIDAY_BETS":
            bet_items = a.get("items") or []
            bet_label = a.get("node_id") or f"x{len(bet_items)}"
            parts.append(f"[{idx}]夜科学清算 {bet_label}")
        elif kind == "MANAGE_LEMMA_GAP":
            parts.append(f"[{idx}]悬赏治理 {a.get('op') or a.get('gap_op')} {a.get('gap_id') or 'NEW'}")
        elif kind == "CONVERGE_SUBPROBLEM":
            parts.append(f"[{idx}]收敛 {a.get('mode') or a.get('convergence_mode')}")
        elif kind == "PAUSE_FOR_HUMAN":
            parts.append(f"[{idx}]挂起待人类拍板")
    diff = "；".join(parts)
    return diff[:298] + "……" if len(diff) > 300 else diff


def apply_wave_verdict_overrides(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    overrides: dict[str, Any],
) -> dict[str, Any]:
    """对处于 PENDING_HUMAN_APPROVAL 的公报应用人类/总控补丁并重跑 Pre-flight 门禁。"""
    if not isinstance(overrides, dict):
        raise FailClosedError(ERR_INVALID_INPUT, "overrides 必须为对象")
    conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
    if str(conf["status"]) != "PENDING_HUMAN_APPROVAL":
        raise FailClosedError(ERR_LOCKED, f"仅 PENDING_HUMAN_APPROVAL 状态可应用公报补丁（当前 {conf['status']}）")

    verdict = json.loads(conf["verdict_json"] or "{}")
    actions = list(verdict.get("actions") or [])
    drop_set = {int(i) for i in (overrides.get("drop_action_indices") or []) if isinstance(i, int)}
    patched_actions = [a for idx, a in enumerate(actions) if idx not in drop_set]
    for patch in overrides.get("patch_actions") or []:
        if not isinstance(patch, dict):
            raise FailClosedError(ERR_INVALID_INPUT, "patch_actions 每项须为动作对象")
        copy_p = dict(patch)
        idx = copy_p.pop("index", None)
        if isinstance(idx, int) and 0 <= idx < len(patched_actions):
            patched_actions[idx] = copy_p
        else:
            patched_actions.append(copy_p)

    preflight = preflight_validate_wave_actions(conn, conf, patched_actions)

    tree_mandates = dict(verdict.get("tree_mandates") or {})
    for fid, note in (overrides.get("extra_tree_mandates") or {}).items():
        if str(fid).strip() and str(note or "").strip():
            prev = str(tree_mandates.get(str(fid).strip()) or "").strip()
            tree_mandates[str(fid).strip()] = (prev + "\n\n[总控批注] " + str(note).strip()).strip() if prev else str(note).strip()

    extra_note = str(overrides.get("extra_communique_note_md") or "").strip()
    comm_md = str(verdict.get("communique_public_md") or conf["communique_public_md"] or "").strip()
    if extra_note:
        comm_md = (comm_md + "\n\n## 总控批复附注\n\n" + extra_note).strip()

    verdict["actions"] = patched_actions
    verdict["tree_mandates"] = tree_mandates
    verdict["communique_public_md"] = comm_md
    verdict["human_overrides_applied"] = overrides
    prev_comm = json.loads(conf["communique_json"] or "{}")
    comm_json = {
        "tree_mandates": tree_mandates,
        "node_takeaways": verdict.get("node_takeaways") or {},
        "family_checkout_notes": prev_comm.get("family_checkout_notes") or {},
        "actions": patched_actions,
        "executive_diff_md": build_executive_diff_md(conf, patched_actions, preflight),
    }

    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE wave_conferences
            SET verdict_json = ?, communique_public_md = ?, communique_json = ?
            WHERE conference_id = ?
            """,
            (
                json.dumps(verdict, ensure_ascii=False),
                comm_md,
                json.dumps(comm_json, ensure_ascii=False),
                str(conference_id),
            ),
        )
    return {
        "conference_id": str(conference_id),
        "actions_count": len(patched_actions),
        "executive_diff_md": comm_json["executive_diff_md"],
        "preflight": preflight,
    }
