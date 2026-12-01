"""Operator 动作与运行槽位结算辅助子模块（从 operator_ops.py 拆出，严守单文件 < 900 行红线）。"""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from uuid import uuid4

from ..db_schema import ERR_CONFLICT, ERR_INVALID_INPUT, ERR_LOCKED, ERR_NOT_FOUND, FailClosedError, utc_now_iso
from .effects_outbox import cancel_stale_effects_for_target, enqueue_runtime_effect
from .node_interventions import _insert_intervention, authorize_early_handoff, pause_node, resume_node
from .operator_policy import (
    active_arrangements,
    check_question_branch_quota,
    drain_arrangement,
    effective_policy,
    epoch_id,
    runtime_slots,
    scoped_to,
    validate_arrangement,
)

DRAIN_STATES = ("DRAIN_AFTER_TURN", "DRAIN_AFTER_HANDOFF")
ACTIVE = ("EXPLORING", "ACTIVE_REVISING")


def _id(kind: str) -> str:
    return f"{kind}_{uuid4().hex}"


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def read_receipt(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    result["pending_targets"] = json.loads(result.pop("pending_targets_json"))
    result["failed_items"] = json.loads(result.pop("failed_items_json"))
    return result


def recent_receipts(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    return [
        read_receipt(row)
        for row in conn.execute(
            "SELECT * FROM operation_receipts WHERE epoch_id=? ORDER BY created_at DESC LIMIT ?",
            (epoch_id(conn), limit),
        )
    ]


def _active_node(conn: sqlite3.Connection, node_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM lineage_nodes WHERE node_id=?", (node_id,)).fetchone()
    if row is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id} 不存在")
    return row


def _drain_node(
    conn: sqlite3.Connection,
    node: sqlite3.Row,
    mode: str,
    op_id: str,
    actor: str,
    *,
    retire: bool = False,
    arrangement_id: str | None = None,
) -> bool:
    nid = node["node_id"]
    is_live = conn.execute("SELECT 1 FROM operator_runtime_slots WHERE node_id=?", (nid,)).fetchone() is not None
    gen = node["control_generation"] + 1
    now = utc_now_iso()
    immediate = retire or mode == "IMMEDIATE_YIELD"
    new_state = "DRAIN_AFTER_HANDOFF" if mode == "FINISH_CURRENT_HANDOFF" else "DRAIN_AFTER_TURN"
    if not is_live and (retire or mode != "FINISH_CURRENT_HANDOFF" or node["node_status"] not in ACTIVE):
        new_state = "HIBERNATED"
    conn.execute(
        "UPDATE lineage_nodes SET node_status=?, control_state=?, control_generation=?, updated_at=?, operator_arrangement_id=? WHERE node_id=?",
        ("RETIRED" if retire else node["node_status"], new_state, gen, now, arrangement_id, nid),
    )
    cancel_stale_effects_for_target(
        conn,
        target_type="NODE",
        target_id=nid,
        below_generation=gen,
        kinds=("SPAWN_PAIR", "DRAIN_AND_STOP_NODE", "CANCEL_NODE_SESSION"),
    )
    if immediate and (is_live or retire):
        enqueue_runtime_effect(
            conn,
            effect_key=f"operator:{nid}:g{gen}",
            kind="CANCEL_NODE_SESSION" if retire else "DRAIN_AND_STOP_NODE",
            target_type="NODE",
            target_id=nid,
            target_generation=gen,
            payload={
                "op_id": op_id,
                "reason": "OPERATOR_RETIRE" if retire else "OPERATOR_HIBERNATE",
                "grace_sec": 0 if retire else 3,
                "keep_session_for_human": False,
            },
        )
    _insert_intervention(
        conn,
        node_id=nid,
        question_id=node["question_id"],
        actor_source=actor,
        action="NODE_RETIRED" if retire else "NODE_HIBERNATED",
        details={"op_id": op_id, "drain_mode": mode, "pending_retirement": is_live},
        now=now,
    )
    return is_live


def _settle_receipts(conn: sqlite3.Connection) -> None:
    current = {row["node_id"] for row in runtime_slots(conn)}
    now = utc_now_iso()
    for row in conn.execute("SELECT * FROM operation_receipts WHERE status='DRAINING'").fetchall():
        receipt = read_receipt(row)
        op_id = receipt["op_id"]
        failed = receipt["failed_items"]
        remaining = []
        for nid in receipt["pending_targets"]:
            effect = conn.execute(
                """SELECT status,last_error FROM runtime_effects
                   WHERE target_type='NODE' AND target_id=? AND json_extract(payload_json,'$.op_id')=?
                   ORDER BY seq DESC LIMIT 1""",
                (nid, op_id),
            ).fetchone()
            if effect and effect["status"] == "FAILED":
                failed.append({"target_id": nid, "error": effect["last_error"], "retry_hint": "重新发起该节点的操作"})
            elif effect and effect["status"] in ("PENDING", "RUNNING"):
                remaining.append(nid)
            elif receipt["command_kind"] == "SEND_BRANCH_NOTE":
                continue
            elif nid in current or conn.execute(
                """SELECT 1 FROM lineage_nodes WHERE node_id=? AND control_state='DRAIN_AFTER_HANDOFF'
                     AND node_status IN ('AWAITING_TRIAGE','EXPLORING','ACTIVE_REVISING')""",
                (nid,),
            ).fetchone():
                remaining.append(nid)
        status = "DRAINING" if remaining else ("PARTIAL_FAILED" if failed else "SETTLED")
        if remaining != receipt["pending_targets"] or status != receipt["status"]:
            conn.execute(
                """UPDATE operation_receipts SET status=?, pending_targets_json=?, failed_items_json=?,
                   updated_at=?, settled_at=? WHERE op_id=?""",
                (status, _dump(remaining), _dump(failed), now, None if remaining else now, op_id),
            )


def _finish_exited_slots(conn: sqlite3.Connection) -> int:
    eligible = conn.execute(
        """SELECT s.node_id FROM operator_runtime_slots s JOIN lineage_nodes n ON n.node_id=s.node_id
           WHERE s.worker_exited=1 AND NOT EXISTS (
             SELECT 1 FROM runtime_effects e WHERE e.target_type='NODE' AND e.target_id=s.node_id
               AND e.target_generation=n.control_generation AND e.status IN ('PENDING','RUNNING')
               AND e.kind IN ('CANCEL_NODE_SESSION','DRAIN_AND_STOP_NODE')
           ) AND NOT EXISTS (
             SELECT 1 FROM async_eval_jobs j WHERE j.node_id=s.node_id AND j.status='RUNNING'
           ) AND NOT (n.control_state='DRAIN_AFTER_TURN' AND EXISTS (
             SELECT 1 FROM async_eval_jobs j WHERE j.node_id=s.node_id AND j.status='QUEUED'
           ) AND NOT EXISTS (
             SELECT 1 FROM runtime_effects e WHERE e.target_type='NODE' AND e.target_id=s.node_id
               AND e.target_generation=n.control_generation AND e.kind IN ('CANCEL_NODE_SESSION','DRAIN_AND_STOP_NODE')
           ))"""
    ).fetchall()
    now = utc_now_iso()
    for row in eligible:
        conn.execute("DELETE FROM operator_runtime_slots WHERE node_id=?", (row["node_id"],))
        conn.execute(
            """UPDATE lineage_nodes SET control_state='HIBERNATED',updated_at=? WHERE node_id=?
               AND control_state='DRAIN_AFTER_TURN'""",
            (now, row["node_id"]),
        )
    return len(eligible)


def _supersede_receipts(
    conn: sqlite3.Connection,
    node_ids: set[str],
    op_id: str | None,
    *,
    command_kind: str | None = None,
) -> None:
    now = utc_now_iso()
    for row in conn.execute(
        """SELECT * FROM operation_receipts WHERE status='DRAINING'
           AND command_kind IN ('APPLY_ARRANGEMENT','NODE_INTERVENE') AND (? IS NULL OR command_kind=?)""",
        (command_kind, command_kind),
    ).fetchall():
        receipt = read_receipt(row)
        pending = set(receipt["pending_targets"])
        if pending & node_ids:
            left = sorted(pending - node_ids)
            conn.execute(
                "UPDATE operation_receipts SET status=?, pending_targets_json=?, superseded_by_op_id=?, updated_at=?, settled_at=? WHERE op_id=?",
                ("DRAINING" if left else "SUPERSEDED", _dump(left), op_id, now, None if left else now, row["op_id"]),
            )


def _expire_and_settle(conn: sqlite3.Connection, replacing_op_id: str | None = None) -> None:
    _finish_exited_slots(conn)
    rows = active_arrangements(conn, persist_expiry=True)
    restored = set()
    now = utc_now_iso()
    for node in conn.execute(
        """SELECT * FROM lineage_nodes WHERE operator_arrangement_id IS NOT NULL
           AND control_state IN ('DRAIN_AFTER_TURN','DRAIN_AFTER_HANDOFF','HIBERNATED')
           AND node_status IN ('EXPLORING','ACTIVE_REVISING','AWAITING_TRIAGE')"""
    ).fetchall():
        nid = node["node_id"]
        arrangement, mode = drain_arrangement(rows, node["question_id"], nid)
        if mode:
            if node["operator_arrangement_id"] != arrangement["arrangement_id"]:
                if node["control_state"] == "HIBERNATED" or node["node_status"] == "AWAITING_TRIAGE":
                    conn.execute(
                        "UPDATE lineage_nodes SET operator_arrangement_id=? WHERE node_id=?",
                        (arrangement["arrangement_id"], nid),
                    )
                else:
                    _drain_node(
                        conn,
                        node,
                        mode,
                        arrangement["op_id"],
                        "chief_direct",
                        arrangement_id=arrangement["arrangement_id"],
                    )
            continue
        generation = node["control_generation"] + 1
        conn.execute(
            """UPDATE lineage_nodes SET control_state='AUTO_RUNNING',operator_arrangement_id=NULL,
               control_generation=?,updated_at=? WHERE node_id=?""",
            (generation, now, nid),
        )
        cancel_stale_effects_for_target(
            conn,
            target_type="NODE",
            target_id=nid,
            below_generation=generation,
            kinds=("DRAIN_AND_STOP_NODE",),
        )
        if node["control_state"] in DRAIN_STATES:
            restored.add(nid)
    if restored:
        _supersede_receipts(conn, restored, replacing_op_id, command_kind="APPLY_ARRANGEMENT")
    _settle_receipts(conn)


def _apply_arrangement(conn: sqlite3.Connection, params: dict[str, Any], op_id: str, actor: str) -> tuple[dict, list]:
    scope, target, patch, ends, expires = validate_arrangement(params)
    if scope == "NODE":
        _active_node(conn, target)
    if scope == "QUESTION" and conn.execute("SELECT 1 FROM subproblem_runtime_state WHERE question_id=?", (target,)).fetchone() is None:
        raise FailClosedError(ERR_NOT_FOUND, f"子题 {target} 不存在")
    now = utc_now_iso()
    aid = _id("arr")
    scope_row = {"scope_type": scope, "target_id": target}
    slots = runtime_slots(conn)
    watched = [r["node_id"] for r in slots if scoped_to(scope_row, r["question_id"], r["node_id"])]
    batch_scope = params.get("watch_batch_scope")
    if ends == "AFTER_INFLIGHT_BATCH" and batch_scope:
        if batch_scope.get("scope_type") not in ("PROJECT", "QUESTION", "NODE") or not batch_scope.get("target_id"):
            raise FailClosedError(ERR_INVALID_INPUT, "批次观察需要有效的 scope_type 与 target_id")
        if batch_scope["scope_type"] == "QUESTION" and not conn.execute(
            "SELECT 1 FROM subproblem_runtime_state WHERE question_id=?",
            (batch_scope["target_id"],),
        ).fetchone():
            raise FailClosedError(ERR_NOT_FOUND, "批次观察的子题不存在")
        if batch_scope["scope_type"] == "NODE":
            _active_node(conn, batch_scope["target_id"])
    batch_ids = [
        r["node_id"] for r in slots if scoped_to(batch_scope or scope_row, r["question_id"], r["node_id"])
    ]
    version = conn.execute("SELECT COALESCE(MAX(arrangement_version), 0) + 1 FROM run_arrangements").fetchone()[0]
    status = "EXPIRED" if ends == "AFTER_INFLIGHT_BATCH" and not batch_ids else "ACTIVE"
    if status == "ACTIVE":
        for old in active_arrangements(conn, persist_expiry=True):
            if old["scope_type"] != scope or old["target_id"] != target or not old["patch"].keys() & patch.keys():
                continue
            retained = {key: value for key, value in old["patch"].items() if key not in patch}
            if retained:
                conn.execute(
                    "UPDATE run_arrangements SET patch_json=?, updated_at=? WHERE arrangement_id=?",
                    (_dump(retained), now, old["arrangement_id"]),
                )
            else:
                conn.execute(
                    "UPDATE run_arrangements SET status='SUPERSEDED', superseded_by_id=?, resolved_at=?, updated_at=? WHERE arrangement_id=?",
                    (aid, now, now, old["arrangement_id"]),
                )
                conn.execute(
                    """UPDATE operation_receipts SET status='SUPERSEDED', pending_targets_json='[]',
                       superseded_by_op_id=?, settled_at=?, updated_at=? WHERE op_id=? AND command_kind='APPLY_ARRANGEMENT'
                       AND status='SETTLED' AND op_id<>?
                       AND NOT EXISTS (SELECT 1 FROM run_arrangements WHERE op_id=? AND status='ACTIVE')""",
                    (op_id, now, now, old["op_id"], op_id, old["op_id"]),
                )
    conn.execute(
        """INSERT INTO run_arrangements(
            arrangement_id,arrangement_version,epoch_id,scope_type,target_id,patch_json,summary_md,ends_on_kind,
            expires_at,watch_node_ids_json,status,actor_source,op_id,created_at,updated_at,resolved_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            aid,
            version,
            epoch_id(conn),
            scope,
            target,
            _dump(patch),
            str(params.get("summary_md") or ""),
            ends,
            expires,
            _dump(batch_ids if ends == "AFTER_INFLIGHT_BATCH" else []),
            status,
            actor,
            op_id,
            now,
            now,
            now if status == "EXPIRED" else None,
        ),
    )
    if status == "ACTIVE" and scope in ("PROJECT", "QUESTION"):
        arrs_now = active_arrangements(conn)
        q_targets = (
            [target]
            if scope == "QUESTION"
            else [r["question_id"] for r in conn.execute("SELECT question_id FROM subproblem_runtime_state").fetchall()]
        )
        for qid in q_targets:
            eff = effective_policy(arrs_now, question_id=str(qid))
            conn.execute(
                "UPDATE subproblem_runtime_state SET priority_weight=?, max_active_branches=?, dispatch_policy=?, updated_at=? WHERE question_id=?",
                (int(eff["priority_weight"]), int(eff["max_active_branches"]), str(eff["dispatch_policy"]), now, str(qid)),
            )
    return {"arrangement_id": aid, "arrangement_version": version, "arrangement_status": status}, watched if status == "ACTIVE" else []


def _archive_family(conn: sqlite3.Connection, fid: str) -> None:
    if conn.execute(
        """SELECT 1 FROM lineage_nodes WHERE family_id=?
           AND node_status IN ('EXPLORING','ACTIVE_REVISING','AWAITING_TRIAGE','PENDING_REVIEW','BLOCKED_L4B')""",
        (fid,),
    ).fetchone():
        raise FailClosedError(ERR_CONFLICT, f"学派 {fid} 仍有保留分支")
    conn.execute("UPDATE method_families SET family_status='ARCHIVED' WHERE family_id=?", (fid,))


def _intervene(conn: sqlite3.Connection, *, action: dict, actor: str, op_id: str) -> tuple[set, list]:
    mode = action.get("mode")
    targets = list(dict.fromkeys(action.get("node_ids") or []))
    if not targets or mode not in ("retire", "hibernate", "pause_takeover", "resume", "early_handoff", "reactivate"):
        raise FailClosedError(ERR_INVALID_INPUT, "节点操作需要 node_ids 和有效 mode")
    pending = set()
    failures = []
    family_ids = set()
    for nid in targets:
        try:
            node = _active_node(conn, nid)
            if mode == "reactivate":
                if node["node_status"] != "RETIRED":
                    raise FailClosedError(ERR_LOCKED, f"{nid} 不是已撤编分支")
                check_question_branch_quota(conn, node["question_id"], replacing_branch_id=node["branch_id"], human_named=True)
                if conn.execute(
                    """SELECT 1 FROM lineage_nodes WHERE branch_id=? AND node_id<>?
                       AND (generation>? OR node_status IN ('EXPLORING','ACTIVE_REVISING','AWAITING_TRIAGE','PENDING_REVIEW'))""",
                    (node["branch_id"], nid, node["generation"]),
                ).fetchone():
                    raise FailClosedError(ERR_CONFLICT, "分支已有更新代次或其他活跃节点")
                conn.execute("UPDATE method_families SET family_status='ACTIVE' WHERE family_id=? AND family_status='ARCHIVED'", (node["family_id"],))
                conn.execute("UPDATE lineage_nodes SET node_status='EXPLORING' WHERE node_id=?", (nid,))
                resume_node(conn, node_id=nid, actor_source=actor, operator_named=True)
                _insert_intervention(
                    conn,
                    node_id=nid,
                    question_id=node["question_id"],
                    actor_source=actor,
                    action="NODE_REACTIVATED",
                    details={"op_id": op_id},
                    now=utc_now_iso(),
                )
            elif mode == "resume":
                check_question_branch_quota(
                    conn,
                    node["question_id"],
                    family_id=node["family_id"],
                    replacing_branch_id=node["branch_id"],
                    human_named=True,
                )
                resume_node(
                    conn,
                    node_id=nid,
                    actor_source=actor,
                    operator_named=True,
                    cross_branch_note=str(action.get("cross_branch_note") or action.get("reason") or ""),
                )
            elif mode == "pause_takeover":
                res = pause_node(conn, node_id=nid, actor_source=actor, reason=str(action.get("reason") or "OPERATOR_PAUSE"))
                conn.execute(
                    """UPDATE runtime_effects SET payload_json=json_set(payload_json,'$.op_id',?)
                       WHERE effect_key=?""",
                    (op_id, f"drain:{nid}:pause:g{res['control_generation']}"),
                )
                pending.add(nid)
            elif mode == "early_handoff":
                authorize_early_handoff(
                    conn,
                    node_id=nid,
                    actor_source=actor,
                    reason=str(action.get("reason") or "OPERATOR_HANDOFF"),
                    cross_branch_note=str(action.get("cross_branch_note") or ""),
                )
            else:
                if node["node_status"] not in ACTIVE and not (mode == "retire" and node["node_status"] == "BLOCKED_L4B"):
                    raise FailClosedError(ERR_LOCKED, f"{nid} 当前状态 {node['node_status']} 不接受 {mode}")
                if _drain_node(conn, node, "IMMEDIATE_YIELD", op_id, actor, retire=mode == "retire") or mode == "retire":
                    pending.add(nid)
                if mode == "retire" and node["family_id"]:
                    family_ids.add(node["family_id"])
            _supersede_receipts(conn, {nid}, op_id)
        except FailClosedError as exc:
            failures.append({"target_id": nid, "error": exc.message, "retry_hint": "调整操作目标或条件后重试"})
    if action.get("archive_family"):
        for family in sorted(family_ids):
            try:
                _archive_family(conn, family)
            except FailClosedError as exc:
                failures.append({"target_id": family, "error": exc.message, "retry_hint": "保留其余分支或再确认归档"})
    return pending, failures


def _pin_note(conn: sqlite3.Connection, details: dict) -> dict:
    nid = str(details.get("note_id") or _id("note"))
    now = utc_now_iso()
    if details.get("mode") == "unpin":
        conn.execute(
            "UPDATE chief_pinned_notes SET is_active=0,updated_at=? WHERE note_id=? AND epoch_id=?",
            (now, nid, epoch_id(conn)),
        )
        return {"note_id": nid}
    note = str(details.get("content_md") or "").strip()
    used = conn.execute(
        "SELECT COALESCE(SUM(LENGTH(content_md)),0) FROM chief_pinned_notes WHERE epoch_id=? AND is_active=1 AND note_id<>?",
        (epoch_id(conn), nid),
    ).fetchone()[0]
    if not 1 <= len(note) <= 200 or used + len(note) > 400:
        raise FailClosedError(ERR_INVALID_INPUT, "每条置顶备忘限 200 字，全院合计限 400 字")
    conn.execute(
        """INSERT INTO chief_pinned_notes(note_id,epoch_id,question_id,content_md,is_active,created_at,updated_at)
           VALUES(?,?,?,?,1,?,?) ON CONFLICT(note_id) DO UPDATE SET
           question_id=excluded.question_id,content_md=excluded.content_md,is_active=1,updated_at=excluded.updated_at
           WHERE chief_pinned_notes.epoch_id=excluded.epoch_id""",
        (nid, epoch_id(conn), str(details.get("question_id") or "ALL"), note, now, now),
    )
    return {"note_id": nid}
