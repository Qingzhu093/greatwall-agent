"""GreatWall v0.4 纯净三书架图书馆 Pull、仪器手册查询、谱系微仓库检出与脱敏查新工具。"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.lineage_repo_view import execute_pull_lineage
from .control_plane.paper_capsule import (
    build_library_overview,
    materialize_library_entry_to_sandbox,
    mount_capsule_to_worktree,
    read_capsule_attachment,
    render_library_overview_md,
    trim_summary_to_bytes,
)
from .control_plane.tree_frontier import resolve_library_access_tier
from .db_schema import (
    ALLOWED_LIBRARY_DETAIL_LEVELS,
    ERR_AUTH,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    resolve_storage_paths,
    rw_immediate_tx,
    utc_now_iso,
)
from .mcp_core_helpers import (
    build_tool_receipt,
    enforce_role_tool_permission,
    next_prefixed_id,
    record_fact_edge,
)

_INTERNAL_LEAK_RE = re.compile(
    r"\b(?:node_[a-zA-Z0-9_-]+|fam_[a-zA-Z0-9_-]+|branch_[a-zA-Z0-9_-]+|L[23]-\d+|Obs-?\d+|obs_[a-zA-Z0-9_-]+)\b"
)
_SUMMARY_MAX_BYTES = 3600
_OVERVIEW_MAX_BYTES = 22000
_FULL_ENTRY_MAX_BYTES = 38000


def _clip_utf8_head_tail(text: str, max_bytes: int, *, notice: str) -> tuple[str, bool]:
    """按 UTF-8 字节预算做头尾保真裁剪（75% 开头 + 25% 结尾），防止超大条目触发宿主 50 KB Spill。"""
    raw = str(text or "")
    enc = raw.encode("utf-8")
    if len(enc) <= max_bytes:
        return raw, False
    notice_bytes = notice.encode("utf-8")
    avail = max(512, max_bytes - len(notice_bytes))
    head_budget = int(avail * 0.75)
    tail_budget = max(128, avail - head_budget)
    head_str = enc[:head_budget].decode("utf-8", errors="ignore").rstrip()
    tail_str = enc[-tail_budget:].decode("utf-8", errors="ignore").lstrip()
    return f"{head_str}{notice}{tail_str}", True


def _fetch_node_if_needed(conn: sqlite3.Connection, caller_role: str, node_id: str) -> sqlite3.Row | None:
    nid = str(node_id or "").strip()
    if not nid:
        if caller_role in ("conference_chair", "library_verifier"):
            return None
        raise FailClosedError(ERR_INVALID_INPUT, f"角色 {caller_role!r} 调用此工具必须提供有效 node_id")
    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
    if node is None:
        if caller_role == "conference_chair":
            return None
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {nid!r} 不存在")
    return node


def _trim_to_bytes(payload: dict[str, Any], limit: int, *, shrink_key: str) -> tuple[dict[str, Any], int]:
    return trim_summary_to_bytes(payload, limit, shrink_key=shrink_key)


def tool_get_library_overview(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    node_id: str = "",
    review_id: str = "",
    conference_id: str = "",
    scope: str = "ALL",
    include_superseded: bool = False,
    filter_text: str = "",
    offset: int = 0,
    limit: int = 12,
    workspace_root: str = "",
) -> dict[str, Any]:
    """类 GitHub 纯自动轻索引唯一入口：支持按书架翻页、展开历史 SUPERSEDED、多词子串筛选与 Stage 2 真双盲脱敏。"""
    enforce_role_tool_permission(
        conn, caller_role, "get_library_overview", session_id=session_id, node_id=node_id or None
    )
    node = _fetch_node_if_needed(conn, caller_role, node_id)
    access = resolve_library_access_tier(
        conn, caller_role=caller_role, node_row=node, conference_id=conference_id, review_id=review_id
    )
    qid = str(question_id or (node["question_id"] if node is not None else "")).strip()
    if not qid:
        raise FailClosedError(ERR_INVALID_INPUT, "question_id 不能为空")

    full = bool(access["allow_full_overview"])
    scope_u = str(scope or "ALL").strip().upper()
    if not full and scope_u in ("INTERNAL_L3", "INTERNAL_L2", "SURVEYS"):
        raise FailClosedError(
            ERR_LOCKED,
            f"当前查馆层级 {access['tier']}（0–37% 独思净室期）物理锁定内藏 {scope_u}，达到 37% 水位完成伴随问诊后自动解锁",
        )
    overview = build_library_overview(
        conn,
        qid,
        access_tier=str(access["tier"]),
        allow_full_overview=full,
        allowed_l3_family_ids=access["allowed_l3_family_ids"],
        donor_family_ids=access.get("allowed_donor_family_ids") or set(),
        node_row=node,
        scope=scope_u,
        include_superseded=bool(include_superseded),
        filter_text=str(filter_text or ""),
        offset=int(offset or 0),
        limit=int(limit or 12),
    )
    eff_ws = str(workspace_root or os.environ.get("GREATWALL_WORKSPACE_ROOT") or "").strip()
    if eff_ws and not bool(overview.get("blind_sanitized")):
        from .control_plane.phase0_ecosystem import render_ecosystem_catalog_lines
        eco_lines = render_ecosystem_catalog_lines(eff_ws, caller_role)
        if eco_lines:
            overview["phase0_ecosystem_lines"] = eco_lines
    overview_md, md_bytes = render_library_overview_md(overview, max_bytes=_OVERVIEW_MAX_BYTES)
    warnings = [] if full else [str(overview.get("trimmed_notice") or "")]
    core_items = overview.get("core_l3_catalog") or []
    l2_items = overview.get("l2_counterexample_catalog") or []
    ext_items = overview.get("external_classics_menu") or []
    inst_items = overview.get("active_instruments") or []
    gaps = overview.get("open_lemma_gaps") or []
    surveys = overview.get("topic_surveys_menu") or []
    amap = overview.get("latest_archive_map") or {}

    if full:
        guidance = (
            f"已返回 {qid} 类 GitHub 纯净轻索引（口径 v{overview['active_spec_revision']}，层级 {access['tier']}，"
            f"scope={scope_u}，L3={len(core_items)}/{int(overview.get('core_l3_total') or len(core_items))}，"
            f"已折叠 SUPERSEDED={int(overview.get('superseded_folded_count') or 0)}，"
            f"L2={len(l2_items)}/{int(overview.get('l2_total') or len(l2_items))}，"
            f"外藏 R###={len(ext_items)}/{int(overview.get('external_r_total') or len(ext_items))}，"
            f"专题综述 SURVEY={len(surveys)}/{int(overview.get('topic_surveys_total') or len(surveys))}，"
            f"OPEN 悬赏={len(gaps)}）。"
            "按编号精读任意条目（含 1-hop 反向引用）请调 get_library_entry（如 L3-001 / L2-001 / R001 / SURVEY-001 / INST:<id>）；"
            "超首屏翻页/查历史旧版/筛词请直接复用 get_library_overview(scope=..., offset=..., include_superseded=..., filter_text=...)。"
        )
    else:
        guidance = (
            f"当前查馆层级 {access['tier']}：已温和裁剪为本题判据 + 活跃工具名录 + 全部外藏 [R###] 菜单（未报错、未泄露跨树 L3/L2/综述）。"
            "达到 37% 上下文水位时宿主会自动挂起并唤起伴随导师问诊（无需主动调用反思工具），完成后即刻解锁在役 CORE L3、L2 反例与专题综述书架。"
        )
    data = {
        "question_id": qid,
        "access_tier": str(access["tier"]),
        "blind_sanitized": bool(overview.get("blind_sanitized")),
        "scope": scope_u,
        "offset": int(overview.get("offset") or 0),
        "limit": int(overview.get("limit") or 12),
        "include_superseded": bool(include_superseded),
        "filter_text": str(filter_text or "").strip(),
        "full_overview_unlocked": full,
        "active_spec_revision": int(overview["active_spec_revision"]),
        "counts": {
            "instruments": len(inst_items),
            "external_r": len(ext_items),
            "external_r_total": int(overview.get("external_r_total") or len(ext_items)),
            "core_l3": len(core_items),
            "core_l3_total": int(overview.get("core_l3_total") or len(core_items)),
            "superseded_l3_folded": int(overview.get("superseded_folded_count") or 0),
            "l2_counterexamples": len(l2_items),
            "l2_total": int(overview.get("l2_total") or len(l2_items)),
            "topic_surveys": len(surveys),
            "topic_surveys_total": int(overview.get("topic_surveys_total") or len(surveys)),
            "open_lemma_gaps": len(gaps),
            "archive_map_revision": int(amap.get("revision") or 0),
        },
        "overview_bytes": md_bytes,
        "overview_md": overview_md,
    }
    return build_tool_receipt(
        conn=conn,
        tool_name="get_library_overview",
        question_id=qid,
        node_id=node_id or None,
        warnings=[w for w in warnings if w],
        next_step_guidance=guidance,
        data=data,
    )


from .tools_library_entry_pull import (  # noqa: F401
    _capsule_file_list,
    _is_library_entry_token,
    _render_external_card_markdown,
    _render_ledger_entry_markdown,
    _resolve_entry_relations,
    _resolve_pull_sandbox_dir,
    _slice_lossless_text,
    tool_get_library_entry,
)


def tool_request_literature_survey(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    topic_query: str,
    reason: str,
    node_id: str = "",
    deepen_ref_id: str | None = None,
) -> dict[str, Any]:
    """委托对外采编员 external_surveyor 检索外部文献或定向深化已有 [R###]（内置院内敏感标识硬脱敏校验）。"""
    nid_clean = str(node_id or "").strip()
    enforce_role_tool_permission(
        conn, caller_role, "request_literature_survey", session_id=session_id, node_id=nid_clean or None
    )
    tq = str(topic_query or "").strip()
    rsn = str(reason or "").strip()
    if not tq or not rsn:
        raise FailClosedError(ERR_INVALID_INPUT, "topic_query 与 reason 均不能为空")

    leak_match = _INTERNAL_LEAK_RE.search(f"{tq}\n{rsn}")
    if leak_match:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"防院内泄密拦截：外部查新请求严禁夹带院内节点/谱系/馆藏/观测编号（检测到 {leak_match.group(0)!r}），请改写为纯学术概念提问！",
        )

    if caller_role in ("explorer", "lineage_companion"):
        if not nid_clean:
            raise FailClosedError(ERR_INVALID_INPUT, f"{caller_role} 发起外部查新必须提供绑定 node_id")
        nrow = conn.execute(
            "SELECT first_reflection_unlocked, node_status FROM lineage_nodes WHERE node_id = ?",
            (nid_clean,),
        ).fetchone()
        if nrow is None:
            raise FailClosedError(ERR_NOT_FOUND, f"节点 {nid_clean!r} 不存在")
        if caller_role == "lineage_companion" and not int(nrow["first_reflection_unlocked"] or 0) and str(nrow["node_status"]) == "EXPLORING":
            raise FailClosedError(ERR_LOCKED, "伴随助手须待节点到达 37% 问诊或交接阶段方可发起脱敏外部查新")

    dref = str(deepen_ref_id or "").strip() or None
    if dref:
        if conn.execute("SELECT 1 FROM external_literature_cards WHERE ref_id = ?", (dref,)).fetchone() is None:
            raise FailClosedError(ERR_NOT_FOUND, f"待深化外藏卡 {dref!r} 不存在")

    req_id = next_prefixed_id(conn, "survey_requests", "req_id", "sreq_")
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conn.execute(
            """
            INSERT INTO survey_requests(req_id, question_id, node_id, topic_query, reason, deepen_ref_id, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)
            """,
            (req_id, question_id, nid_clean or caller_role, tq, rsn, dref, now, now),
        )
    return build_tool_receipt(
        conn=conn,
        tool_name="request_literature_survey",
        question_id=question_id,
        node_id=nid_clean or None,
        next_step_guidance=f"脱敏查新请求 {req_id} 已入队" + (f"（定向深化 {dref} 全文与公式）" if dref else "") + "，后台 external_surveyor 完成后将入库 [R###]。",
        data={"req_id": req_id, "deepen_ref_id": dref, "status": "PENDING"},
    )


def tool_pull_lineage(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    node_id: str = "",
    conference_id: str = "",
    mode: str = "tree",
    family_id: str = "",
    target_node_id: str | None = None,
    topic: str = "",
    rel_paths: list[str] | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """两层干净学派演化树 Pull：tree / readme / filter / checkout（全院统一 View + 本地 Clone，记 FACT_LOG 事实边）。"""
    nid_clean = str(node_id or "").strip()
    cid_clean = str(conference_id or "").strip()
    enforce_role_tool_permission(conn, caller_role, "pull_lineage", session_id=session_id, node_id=nid_clean or None)
    res = execute_pull_lineage(
        conn,
        workspace_root=workspace_root,
        caller_role=caller_role,
        node_id=nid_clean,
        conference_id=cid_clean,
        mode=mode,
        family_id=family_id,
        target_node_id=target_node_id,
        topic=topic,
        rel_paths=rel_paths,
        limit=limit,
    )
    mode_l = str(mode or "tree").strip().lower()
    fact_source = nid_clean or cid_clean or session_id or caller_role
    if mode_l == "checkout":
        checked = list(res.get("checked_out_files") or [])
        with rw_immediate_tx(conn):
            for rel in checked[:64]:
                record_fact_edge(
                    conn,
                    source_id=fact_source,
                    target_id=str(res.get("target_node_id") or ""),
                    edge_type="MOUNTED_CAPSULE",
                    session_id=session_id,
                    metadata={
                        "mode": "checkout",
                        "rel_path": rel,
                        "is_cross_donor": bool(res.get("is_cross_donor")),
                        "conference_readonly": bool(res.get("conference_readonly")),
                    },
                )
        if res.get("local_writable", True):
            guidance = (
                f"已将节点 {res.get('target_node_id')} 微仓库的 {len(checked)} 个文件（含原装 README.md）独立拷贝至 `{res.get('mount_dir_rel')}/`——"
                "本地副本完全可写、可自由运行与修改，绝不影响远端不可变快照原件。"
            )
        else:
            guidance = (
                f"已将节点 {res.get('target_node_id')} 微仓库的 {len(checked)} 个文件（含原装 README.md）只读检出至 `{res.get('mount_dir_rel')}/`——"
                "请直接使用原生 read / glob / grep 核阅代码、实证与文书，远端快照物理不可变。"
            )
    elif mode_l == "tree":
        guidance = (
            f"已读取学派树 {res.get('family_id')} 的多叉演化树图（节点 {res.get('node_count')} 个，"
            f"待挖 OPEN 前沿 {res.get('open_leads_count')} 个，待决夜科学假说 {res.get('untested_holiday_bets_count', 0)} 条）。"
            "单节点微仓库请用 mode='readme'，按机制筛选请用 mode='filter'，检出本地目录原生阅读请用 mode='checkout'。"
        )
    elif mode_l == "readme":
        repo = res.get("repository") or {}
        guidance = (
            f"已返回节点 {repo.get('node_id')} 的干净微仓库主页（徽章 {repo.get('badge')}）；"
            "如需查阅或复用其完整文件请用 mode='checkout' 落盘本地并用原生 read / glob / grep 浏览。"
        )
    else:
        guidance = (
            f"已在学派树 {res.get('family_id')} 内按主题 {topic!r} 匹配 "
            f"{len(res.get('matched_nodes') or [])} 个节点与 {len(res.get('matched_dead_ends') or [])} 条禁区记录。"
        )
    with rw_immediate_tx(conn):
        record_fact_edge(
            conn,
            source_id=fact_source,
            target_id=f"pull_lineage:{mode_l}",
            edge_type="USED_TOOL",
            session_id=session_id,
            metadata={"mode": mode_l, "family_id": res.get("family_id") or family_id, "conference_id": cid_clean},
        )
    qid = "ALL"
    if nid_clean:
        nrow = conn.execute("SELECT question_id FROM lineage_nodes WHERE node_id = ?", (nid_clean,)).fetchone()
        if nrow is not None:
            qid = str(nrow["question_id"] or "ALL")
    elif cid_clean:
        crow = conn.execute("SELECT question_id FROM wave_conferences WHERE conference_id = ?", (cid_clean,)).fetchone()
        if crow is not None:
            qid = str(crow["question_id"] or "ALL")
    return build_tool_receipt(
        conn=conn,
        tool_name="pull_lineage",
        question_id=qid,
        node_id=nid_clean or None,
        next_step_guidance=guidance,
        data=res,
    )


def tool_handback_to_chief(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    node_id: str,
    question_id: str,
    human_request_md: str,
    reason: str,
    *,
    human_rpc_id: str = "",
    human_message: str = "",
) -> dict[str, Any]:
    """越界退回权：将人类在本探索节点提出的全局/跨分支诉求原样退回 gw_chief 收件箱。"""
    enforce_role_tool_permission(conn, caller_role, "handback_to_chief", session_id=session_id, node_id=node_id)
    node = conn.execute("SELECT question_id, branch_id FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")
    if str(node["question_id"]) != str(question_id):
        raise FailClosedError(ERR_INVALID_INPUT, f"节点 {node_id!r} 归属 {node['question_id']!r} != {question_id!r}")
    req_md = str(human_request_md or "").strip()
    rsn = str(reason or "").strip()
    if len(req_md) < 3 or len(rsn) < 3:
        raise FailClosedError(ERR_INVALID_INPUT, "human_request_md 与 reason 均不能为空")

    from .control_plane.operator_policy import epoch_id

    handback_id = f"hb_{uuid.uuid4().hex}"
    eff_res: dict[str, Any] = {}
    with rw_immediate_tx(conn):
        if human_rpc_id and human_message.strip():
            req_md = human_message.strip()
            existing = conn.execute(
                "SELECT handback_id FROM handback_records WHERE source_node_id=? AND origin_human_rpc_id=?",
                (node_id, human_rpc_id),
            ).fetchone()
            if existing:
                return {"ok": True, "data": {"handback_id": existing["handback_id"], "handed_back": True}}
        else:
            human_rpc_id = ""
        conn.execute(
            """INSERT INTO handback_records(handback_id,epoch_id,source_node_id,question_id,human_request_md,
               explorer_reason_md,origin_human_rpc_id,origin_human_mandate,created_at) VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                handback_id,
                epoch_id(conn),
                node_id,
                question_id,
                req_md[:8000],
                rsn[:600],
                human_rpc_id,
                int(bool(human_rpc_id)),
                utc_now_iso(),
            ),
        )
        eff_res = enqueue_runtime_effect(
            conn,
            effect_key=f"handback:{handback_id}",
            kind="NOTIFY_CHIEF",
            target_type="PROJECT",
            target_id="gw-chief",
            payload={
                "event_type": "EXPLORER_HANDBACK",
                "handback_id": handback_id,
                "origin_human_mandate": bool(human_rpc_id),
                "node_id": node_id,
                "branch_id": str(node["branch_id"]),
                "question_id": question_id,
                "human_request_md": req_md[:2000],
                "reason": rsn[:600],
            },
        )
    return build_tool_receipt(
        conn=conn,
        tool_name="handback_to_chief",
        question_id=question_id,
        node_id=node_id,
        next_step_guidance="已将该全局/跨树诉求原样退回科研总控 gw-chief 收件箱，请告知用户前往主控窗确认，本节点切勿越权执行。",
        data={"handback_id": handback_id, "effect_seq": eff_res.get("seq"), "node_id": node_id, "question_id": question_id, "handed_back": True},
    )
