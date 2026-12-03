"""Chief's human-authorized operator and paged reading tools (v0.3.3)."""

from __future__ import annotations

import json
import sqlite3
from uuid import uuid4

from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.node_interventions import _insert_intervention
from .control_plane.operator_ops import _active_node, operator_command, read_receipt
from .control_plane.operator_policy import check_question_branch_quota, epoch_id
from .control_plane.paper_capsule import build_library_overview, read_capsule_attachment, render_library_overview_md
from .control_plane.tree_frontier import add_frontier_lead, spawn_node_for_frontier_lead
from .db_schema import ERR_AUTH, ERR_INVALID_INPUT, ERR_NOT_FOUND, FailClosedError, rw_immediate_tx, utc_now_iso
from .mcp_core_helpers import enforce_role_tool_permission


def _mandate(conn, name, role, sid, rpc_id, handback_id=None):
    enforce_role_tool_permission(conn, role, name, session_id=sid)
    if not rpc_id and not handback_id:
        raise FailClosedError(ERR_AUTH, "请由人在科研总控会话直接下令，或提供待核销的分支转办单")


def tool_chief_operate(
    conn, caller_role, session_id, workspace_root, operation,
    arrangement=None, node_action=None, handback_id=None, details=None, arrangements=None, *, human_rpc_id="",
):
    _mandate(conn, "chief_operate", caller_role, session_id, human_rpc_id, handback_id)
    res = operator_command(
        conn, operation=operation, actor_source="branch_handback" if handback_id else "gw_chief_human",
        arrangement=arrangement, arrangements=arrangements, node_action=node_action, handback_id=handback_id,
        details=details, workspace_root=workspace_root,
    )
    return {"ok": True, "data": res}


def tool_chief_send_branch_note(
    conn,
    caller_role,
    session_id,
    node_id="",
    note_md="",
    family_id="",
    update_tree_mandate=False,
    *,
    human_rpc_id="",
):
    """定点投递单节点便签，或传 family_id 整树广播并可选更新树委任状 latest_tree_mandate_md。"""
    _mandate(conn, "chief_send_branch_note", caller_role, session_id, human_rpc_id)
    clean_note = str(note_md or "").strip()
    if not 1 <= len(clean_note) <= 1500:
        raise FailClosedError(ERR_INVALID_INPUT, "导师便签须为 1–1500 字")
    nid_s = str(node_id or "").strip()
    fid_s = str(family_id or "").strip()
    if not nid_s and not fid_s:
        raise FailClosedError(ERR_INVALID_INPUT, "chief_send_branch_note 须至少提供 node_id 或 family_id 之一")

    now = utc_now_iso()
    note_id = f"note_{uuid4().hex}"
    target_nodes: list[sqlite3.Row] = []
    mandate_updated = False

    with rw_immediate_tx(conn):
        if fid_s:
            fam = conn.execute("SELECT * FROM method_families WHERE family_id = ?", (fid_s,)).fetchone()
            if fam is None:
                raise FailClosedError(ERR_NOT_FOUND, f"学派树 {fid_s!r} 不存在")
            target_nodes = conn.execute(
                """
                SELECT * FROM lineage_nodes
                WHERE family_id = ?
                  AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
                  AND control_state NOT IN ('HIBERNATED')
                ORDER BY created_at ASC
                """,
                (fid_s,),
            ).fetchall()
            if update_tree_mandate:
                conn.execute(
                    "UPDATE method_families SET latest_tree_mandate_md = ? WHERE family_id = ?",
                    (clean_note, fid_s),
                )
                mandate_updated = True
                anchor_nid = str(target_nodes[0]["node_id"]) if target_nodes else f"family:{fid_s}"
                _insert_intervention(
                    conn,
                    node_id=anchor_nid,
                    question_id=str(fam["question_id"]),
                    action="TREE_MANDATE_UPDATED",
                    actor_source="chief_direct",
                    details={"family_id": fid_s, "note_id": note_id, "mandate_md": clean_note},
                    now=now,
                )
        else:
            target_nodes = [_active_node(conn, nid_s)]

        delivered_ids: list[str] = []
        for idx, node in enumerate(target_nodes):
            tnid = str(node["node_id"])
            ekey = note_id if idx == 0 and not fid_s else f"{note_id}:{tnid}"
            enqueue_runtime_effect(
                conn,
                effect_key=ekey,
                kind="DELIVER_BRANCH_NOTE",
                target_type="NODE",
                target_id=tnid,
                target_generation=int(node["control_generation"] or 1),
                payload={"message": clean_note, "note_id": note_id, "op_id": note_id, "family_id": fid_s or str(node["family_id"] or "")},
            )
            _insert_intervention(
                conn,
                node_id=tnid,
                question_id=str(node["question_id"]),
                action="ADVISOR_NOTE_SENT",
                actor_source="chief_direct",
                details={"note_id": note_id, "note_md": clean_note, "family_broadcast": bool(fid_s)},
                now=now,
            )
            delivered_ids.append(tnid)

        status = "DRAINING" if delivered_ids else "SETTLED"
        summary = f"整树便签 → {fid_s}（{len(delivered_ids)} 铲）" if fid_s else f"导师便签 → {nid_s}"
        conn.execute(
            """INSERT INTO operation_receipts(op_id,epoch_id,actor_source,command_kind,summary_md,status,
               pending_targets_json,created_at,updated_at,settled_at)
               VALUES(?,?,'gw_chief_human','SEND_BRANCH_NOTE',?,?,?,?,?,?)""",
            (note_id, epoch_id(conn), summary, status, json.dumps(delivered_ids), now, now, None if delivered_ids else now),
        )

    return {
        "ok": True,
        "data": {
            "op_id": note_id,
            "note_id": note_id,
            "node_id": nid_s or (delivered_ids[0] if delivered_ids else ""),
            "family_id": fid_s,
            "delivered_node_ids": delivered_ids,
            "mandate_updated": mandate_updated,
            "status": status,
            "pending_targets": delivered_ids,
            "failed_items": [],
        },
    }


def tool_chief_seed_branch(
    conn,
    caller_role,
    session_id,
    workspace_root,
    question_id,
    family_signature,
    blueprint_md,
    orthogonal_contrast,
    slot_quota=1,
    target_family_id="",
    *,
    human_rpc_id="",
):
    """按完整蓝图新建正交学派树（或向指定活跃树注入高优前沿）并动用 +1 人类保留槽立即拉起首把独占铲子。"""
    _mandate(conn, "chief_seed_branch", caller_role, session_id, human_rpc_id)
    blueprint = str(blueprint_md or "").strip()
    sig = str(family_signature or "").strip()
    contrast = str(orthogonal_contrast or "").strip()
    if not 10 <= len(blueprint) <= 8000 or not sig or not contrast:
        raise FailClosedError(ERR_INVALID_INPUT, "需要学派签名、正交差异与 10–8000 字蓝图")
    if type(slot_quota) is not int or slot_quota < 1:
        raise FailClosedError(ERR_INVALID_INPUT, "slot_quota 须为 >=1 的整数")

    qid = str(question_id or "").strip()
    if conn.execute("SELECT 1 FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone() is None:
        raise FailClosedError(ERR_NOT_FOUND, f"未登记子题 {qid!r}")

    tfid = str(target_family_id or "").strip()
    now = utc_now_iso()
    op_id = f"op_{uuid4().hex}"

    if tfid:
        fam = conn.execute(
            "SELECT * FROM method_families WHERE question_id = ? AND family_id = ? AND family_status = 'ACTIVE'",
            (qid, tfid),
        ).fetchone()
        if fam is None:
            raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid} 无活跃学派树 {tfid!r}")
        fid = tfid
        with rw_immediate_tx(conn):
            lead = add_frontier_lead(
                conn,
                question_id=qid,
                family_id=fid,
                goal_md=f"[人类蓝图] {sig}\n\n{blueprint}",
                lead_kind="EXTEND",
                created_by_source="chief_human",
                priority=300,
            )
    else:
        fid = f"fam_{qid.lower()}_human_{uuid4().hex[:5]}"
        check_question_branch_quota(conn, qid, family_id=fid, human_named=True)
        with rw_immediate_tx(conn):
            check_question_branch_quota(conn, qid, family_id=fid, human_named=True)
            conn.execute(
                """
                INSERT INTO method_families(
                    family_id, question_id, mechanism_signature, orthogonal_contrast,
                    family_status, slot_quota, protection_waves_left, latest_tree_mandate_md,
                    donor_node_ids_json, created_at
                ) VALUES (?, ?, ?, ?, 'ACTIVE', ?, 2, ?, '[]', ?)
                """,
                (fid, qid, sig[:200], contrast, slot_quota, blueprint[:4000], now),
            )
            lead = add_frontier_lead(
                conn,
                question_id=qid,
                family_id=fid,
                goal_md=f"[Human-Seeded Prior] {sig}（完整蓝图见 inputs/human_seed_blueprint.md）",
                lead_kind="EXTEND",
                created_by_source="chief_human",
                priority=300,
            )

    spawned = spawn_node_for_frontier_lead(
        conn,
        workspace_root=workspace_root,
        lead_id=lead["lead_id"],
        branch_kind="HUMAN_SEEDED",
        operator_named=True,
        blueprint_md=blueprint,
    )
    with rw_immediate_tx(conn):
        conn.execute(
            """INSERT INTO operation_receipts(op_id,epoch_id,actor_source,command_kind,summary_md,status,created_at,updated_at,settled_at)
               VALUES(?,?,'gw_chief_human','SEED_BRANCH',?,'SETTLED',?,?,?)""",
            (op_id, epoch_id(conn), f"{qid} 学派树 {fid} 已拉起人类种子 {spawned['node_id']}", now, now, now),
        )
    return {
        "ok": True,
        "data": {
            "question_id": qid,
            "family_id": fid,
            "slot_quota": slot_quota,
            "branch_id": spawned["branch_id"],
            "node_id": spawned["node_id"],
            "branch_kind": "HUMAN_SEEDED",
            "worktree_abs_path": spawned["worktree_abs_path"],
            "lead_id": lead["lead_id"],
            "op_id": op_id,
            "status": "SETTLED",
        },
    }


_TEXT_QUERIES = {
    ("question", "archive_map"): "SELECT archive_map_md AS content FROM subproblem_archive_maps WHERE question_id=? ORDER BY revision DESC LIMIT 1",
    ("question", "survey"): "SELECT archive_map_md AS content FROM subproblem_archive_maps WHERE question_id=? ORDER BY revision DESC LIMIT 1",
    ("node", "readme"): """SELECT COALESCE(about_md,'') || char(10) || char(10) || COALESCE(readme_md,'') AS content FROM lineage_nodes WHERE node_id=?""",
    ("node", "manuscript"): """SELECT COALESCE(about_md,'') || char(10) || char(10) || COALESCE(readme_md,'') || char(10) || char(10) || COALESCE(explorer_summary_md,'') AS content FROM lineage_nodes WHERE node_id=?""",
    ("node", "summary"): "SELECT COALESCE(explorer_summary_md, '') AS content FROM lineage_nodes WHERE node_id=?",
    ("node", "guidance"): "SELECT COALESCE(spawn_guidance_md, '') AS content FROM lineage_nodes WHERE node_id=?",
    ("conference", "minutes"): "SELECT minutes_md AS content FROM wave_conferences WHERE conference_id=?",
    ("conference", "communique"): "SELECT COALESCE(communique_public_md,'') || char(10) || char(10) || '```json' || char(10) || COALESCE(communique_json,'{}') || char(10) || '```' AS content FROM wave_conferences WHERE conference_id=?",
}


def tool_chief_read(conn: sqlite3.Connection, caller_role: str, session_id: str, resource: str, offset=0, limit=4000):
    enforce_role_tool_permission(conn, caller_role, "chief_read", session_id=session_id)
    parts = resource.strip("/").split("/")
    if len(parts) > 3 and parts[0] == "archive" and parts[1].isdigit():
        archive = conn.execute("SELECT archive_abs_path FROM epoch_archives WHERE epoch_id=?", (int(parts[1]),)).fetchone()
        if archive is None:
            raise FailClosedError(ERR_NOT_FOUND, f"没有纪元 {parts[1]} 的归档")
        from contextlib import closing
        from .db_schema import open_ro_connection
        with closing(open_ro_connection(archive["archive_abs_path"])) as prior:
            result = tool_chief_read(prior, caller_role, session_id, "/".join(parts[2:]), offset, limit)
            result["data"]["resource"] = resource
            return result

    text = None
    if len(parts) == 1 and parts[0] == "contract":
        row = conn.execute("SELECT goal_and_completion_md, delivery_spec_md, latest_ruling_summary_md FROM parse0_contract WHERE contract_id='active'").fetchone()
        if row:
            text = "\n\n".join(
                part for part in [
                    str(row["goal_and_completion_md"] or "").strip(),
                    str(row["delivery_spec_md"] or "").strip(),
                    (f"## 最新裁定摘要\n{row['latest_ruling_summary_md']}" if str(row["latest_ruling_summary_md"] or "").strip() else ""),
                ]
                if part
            )
    elif len(parts) == 3 and parts[0] == "question" and parts[2] == "dashboard":
        dash = build_library_overview(conn, parts[1])
        text, _ = render_library_overview_md(dash)
    elif len(parts) == 3 and parts[0] == "conference" and parts[2] == "board":
        row = conn.execute(
            "SELECT conference_id, question_id, wave_no, status, board_state_json, critiques_ledger_json FROM wave_conferences WHERE conference_id=?",
            (parts[1],),
        ).fetchone()
        if row:
            bs = json.loads(row["board_state_json"] or "{}") if "board_state_json" in row.keys() else {}
            posts = bs.get("posts") or json.loads(row["critiques_ledger_json"] or "[]")
            lines = [f"# 研讨会共享看板 {row['conference_id']}（{row['question_id']} Wave {row['wave_no']} · {row['status']}）"]
            for p in posts:
                pno = p.get("post_no", "?")
                lines.append(
                    f"\n## #{pno} [R{p.get('round')}] {p.get('node_id')} ({p.get('family_id') or ''}) · {p.get('speech_act')}\n"
                    f"回复帖号：{p.get('reply_to_post_nos') or []} | 点名：{p.get('target_node_ids') or []}\n\n"
                    f"{p.get('statement_md') or ''}"
                )
                if p.get("unverified_ideas"):
                    lines.append("\n未验证构想：\n" + "\n".join(f"- {u}" for u in p["unverified_ideas"]))
            text = "\n".join(lines)
    elif len(parts) >= 4 and parts[0] == "entry" and parts[2] == "capsule":
        rel_path = "/".join(parts[3:])
        erow = conn.execute("SELECT capsule_dir_abs_path FROM internal_research_ledger WHERE entry_id=?", (parts[1],)).fetchone()
        if erow is None or not str(erow["capsule_dir_abs_path"] or "").strip():
            raise FailClosedError(ERR_NOT_FOUND, f"馆藏条目 {parts[1]!r} 不存在或未固化物理胶囊")
        cap = read_capsule_attachment(str(erow["capsule_dir_abs_path"]), rel_path)
        text = str(cap.get("content") or "")
    elif len(parts) == 2 and parts[0] == "instrument":
        irow = conn.execute(
            "SELECT instrument_id, version, question_id, instrument_role, artifact_schema, purpose_one_liner, usage_manual_md, default_spec_json FROM instruments WHERE instrument_id=? AND is_active=1 ORDER BY version DESC LIMIT 1",
            (parts[1],),
        ).fetchone()
        if irow:
            text = (
                f"# 仪器使用手册 — {irow['instrument_id']} (v{irow['version']}, {irow['instrument_role']})\n\n"
                f"- **一句话用途**: {irow['purpose_one_liner'] or ''}\n"
                f"- **协议类型**: `{irow['artifact_schema']}`\n\n"
                f"{irow['usage_manual_md'] or ''}\n\n"
                f"## default_spec_json\n```json\n{irow['default_spec_json'] or '{}'}\n```"
            )
    elif len(parts) == 3 and parts[0] == "node" and parts[2] == "transcript":
        node = _active_node(conn, parts[1])
        return {"ok": True, "data": {"resource": resource, "session_id": f"gw-exp-{node['node_id']}"}}
    elif len(parts) == 2 and parts[0] in ("archive_map", "survey"):
        if parts[0] == "survey" and parts[1].upper().startswith("SURVEY-"):
            row = conn.execute(
                "SELECT body_md AS content FROM library_surveys WHERE survey_id=?",
                (parts[1].upper(),),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT body_md AS content FROM library_surveys WHERE question_id=? AND status='ACTIVE' ORDER BY created_at DESC LIMIT 1",
                (parts[1],),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT archive_map_md AS content FROM subproblem_archive_maps WHERE question_id=? ORDER BY revision DESC LIMIT 1",
                    (parts[1],),
                ).fetchone()
        text = str(row["content"] or "") if row else None
    elif len(parts) == 3 and (parts[0], parts[2]) in _TEXT_QUERIES:
        row = conn.execute(_TEXT_QUERIES[parts[0], parts[2]], (parts[1],)).fetchone()
        text = str(row["content"] or "") if row else None
    elif len(parts) == 3 and parts[0] == "review" and parts[2] == "ledger":
        row = conn.execute("SELECT * FROM review_queue WHERE review_id=?", (parts[1],)).fetchone()
        if row:
            text = json.dumps({k: row[k] for k in row.keys() if k.endswith(("_md", "_json", "_verdict"))}, ensure_ascii=False, indent=2)
    elif len(parts) == 2 and parts[0] == "entry":
        row = conn.execute("SELECT * FROM internal_research_ledger WHERE entry_id=?", (parts[1],)).fetchone()
        if row:
            text = json.dumps({k: row[k] for k in row.keys() if k.endswith(("_md", "_json", "_path"))}, ensure_ascii=False, indent=2)
        else:
            ext = conn.execute("SELECT * FROM external_literature_cards WHERE ref_id=?", (parts[1],)).fetchone()
            if ext:
                text = json.dumps(dict(ext), ensure_ascii=False, indent=2)
    elif len(parts) == 2 and parts[0] == "receipt":
        row = conn.execute("SELECT * FROM operation_receipts WHERE op_id=?", (parts[1],)).fetchone()
        if row:
            text = json.dumps(read_receipt(row), ensure_ascii=False, indent=2)
    if text is None:
        raise FailClosedError(ERR_NOT_FOUND, f"未知或尚无内容的资源 {resource}")
    return {"ok": True, "data": page_text(resource, text, offset, limit)}


def page_text(resource: str, text: str, offset: int, limit: int) -> dict:
    encoded = text.encode("utf-16-le")
    total = len(encoded) // 2
    start = min(total, max(0, int(offset)))
    end = min(total, start + min(6000, max(2, int(limit))))
    if start and start < total and 0xDC00 <= int.from_bytes(encoded[2*start:2*start+2], "little") <= 0xDFFF:
        start += 1
    if end < total and 0xDC00 <= int.from_bytes(encoded[2*end:2*end+2], "little") <= 0xDFFF:
        end -= 1
    return {"resource": resource, "offset": start, "total_chars": total, "next_offset": end if end < total else None,
            "text": encoded[2*start:2*end].decode("utf-16-le")}
