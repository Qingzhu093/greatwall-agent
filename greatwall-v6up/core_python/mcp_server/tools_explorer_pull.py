"""GreatWall v0.4 纯净三书架图书馆 Pull、仪器手册查询、谱系微仓库检出与脱敏查新工具。"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Any

from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.lineage_repo_view import execute_pull_lineage
from .control_plane.paper_capsule import (
    build_library_overview,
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
    rw_immediate_tx,
    sanitize_fts5_query,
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
_OVERVIEW_MAX_BYTES = 16000


def _fetch_node_if_needed(conn: sqlite3.Connection, caller_role: str, node_id: str) -> sqlite3.Row | None:
    nid = str(node_id or "").strip()
    if not nid:
        if caller_role in ("conference_chair", "library_verifier"):
            return None
        raise FailClosedError(ERR_INVALID_INPUT, f"角色 {caller_role!r} 调用此工具必须提供有效 node_id")
    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
    if node is None:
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
    conference_id: str = "",
    limit: int = 12,
) -> dict[str, Any]:
    """纯净三书架馆藏概览：极简 JSON 元数据壳 + Python 确定性渲染的纯净 Markdown 阅读视图（绝不阉割题面与生态地图）。"""
    enforce_role_tool_permission(
        conn, caller_role, "get_library_overview", session_id=session_id, node_id=node_id or None
    )
    node = _fetch_node_if_needed(conn, caller_role, node_id)
    access = resolve_library_access_tier(
        conn, caller_role=caller_role, node_row=node, conference_id=conference_id
    )
    qid = str(question_id or (node["question_id"] if node is not None else "")).strip()
    if not qid:
        raise FailClosedError(ERR_INVALID_INPUT, "question_id 不能为空")

    full = bool(access["allow_full_overview"])
    overview = build_library_overview(
        conn,
        qid,
        access_tier=str(access["tier"]),
        allow_full_overview=full,
        allowed_l3_family_ids=access["allowed_l3_family_ids"],
        donor_family_ids=access.get("allowed_donor_family_ids") or set(),
        node_row=node,
        limit=limit,
    )
    overview_md, md_bytes = render_library_overview_md(overview, max_bytes=_OVERVIEW_MAX_BYTES)
    warnings = [] if full else [str(overview.get("trimmed_notice") or "")]
    core_items = overview.get("core_l3_catalog") or []
    l2_items = overview.get("l2_counterexample_catalog") or []
    ext_items = overview.get("external_classics_menu") or []
    inst_items = overview.get("active_instruments") or []
    gaps = overview.get("open_lemma_gaps") or []
    amap = overview.get("latest_archive_map") or {}

    guidance = (
        f"已返回 {qid} 纯净三书架 Markdown 概览（口径 v{overview['active_spec_revision']}，在役 CORE L3="
        f"{len(core_items)}，已折叠 SUPERSEDED={int(overview.get('superseded_folded_count') or 0)}，"
        f"L2 反例={len(l2_items)}，外藏 R###={len(ext_items)}，OPEN 悬赏={len(gaps)}，"
        f"生态地图 v{amap.get('revision', '—')}）。"
        "精读条目或仪器手册请调 get_library_entry；关键词检索请调 query_library_catalog；谱系微仓库请调 pull_lineage。"
        if full
        else (
            f"当前查馆层级 {access['tier']}：已温和裁剪为本题判据 + 活跃仪器名录 + 全部外藏 [R###] 菜单（未报错、未泄露跨树 L3/L2）。"
            "完成 37% 外部专家镜头反思后即可解锁在役 CORE L3、L2 反例与完整《馆藏生态地图》。"
        )
    )
    data = {
        "question_id": qid,
        "access_tier": str(access["tier"]),
        "full_overview_unlocked": full,
        "active_spec_revision": int(overview["active_spec_revision"]),
        "counts": {
            "instruments": len(inst_items),
            "external_r": len(ext_items),
            "core_l3": len(core_items),
            "superseded_l3_folded": int(overview.get("superseded_folded_count") or 0),
            "l2_counterexamples": len(l2_items),
            "open_lemma_gaps": len(gaps),
            "archive_map_revision": int(amap.get("revision") or 0),
        },
        "entry_ids": {
            "core_l3": [str(x["entry_id"]) for x in core_items],
            "l2": [str(x["entry_id"]) for x in l2_items],
            "external_r": [str(x["entry_id"]) for x in ext_items],
            "instruments": [str(x["instrument_id"]) for x in inst_items],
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


def _resolve_related_entry_ids(conn: sqlite3.Connection, anchor_id: str) -> set[str]:
    aid = str(anchor_id or "").strip()
    if not aid:
        return set()
    rows = conn.execute(
        "SELECT source_id, target_id FROM epistemic_edges WHERE source_id = ? OR target_id = ?",
        (aid, aid),
    ).fetchall()
    out: set[str] = set()
    for r in rows:
        if str(r["source_id"]) != aid:
            out.add(str(r["source_id"]))
        if str(r["target_id"]) != aid:
            out.add(str(r["target_id"]))
    supersede_rows = conn.execute(
        "SELECT entry_id, superseded_by_entry_id FROM internal_research_ledger WHERE entry_id = ? OR superseded_by_entry_id = ?",
        (aid, aid),
    ).fetchall()
    for cr in supersede_rows:
        for k in ("entry_id", "superseded_by_entry_id"):
            val = str(cr[k] or "").strip()
            if val and val != aid:
                out.add(val)
    return out


def tool_query_library_catalog(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    scope: str = "ALL",
    keyword: str = "",
    node_id: str = "",
    conference_id: str = "",
    include_superseded: bool = False,
    related_to_entry_id: str = "",
    limit: int = 12,
    offset: int = 0,
) -> dict[str, Any]:
    """三书架目录卡分页与 1-hop 知识图谱漫游（include_superseded 控制 CORE / SUPERSEDED）。"""
    enforce_role_tool_permission(
        conn, caller_role, "query_library_catalog", session_id=session_id, node_id=node_id or None
    )
    node = _fetch_node_if_needed(conn, caller_role, node_id)
    access = resolve_library_access_tier(
        conn, caller_role=caller_role, node_row=node, conference_id=conference_id
    )
    tier = str(access["tier"])
    allow_l2 = bool(access["allow_l2"])
    allow_all_l3 = bool(access["allow_all_l3"])
    allowed_l3_fams: set[str] | None = access["allowed_l3_family_ids"]

    scope_u = str(scope or "ALL").strip().upper()
    if scope_u not in ("EXTERNAL_R", "INTERNAL_L3", "INTERNAL_L2", "AVOIDANCE_RADAR", "ALL"):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 scope={scope!r}，仅允许 ['ALL', 'AVOIDANCE_RADAR', 'EXTERNAL_R', 'INTERNAL_L2', 'INTERNAL_L3']",
        )
    eff_limit = max(1, min(30, int(limit or 12)))
    eff_offset = max(0, int(offset or 0))
    include_sup = bool(include_superseded)
    related_set = _resolve_related_entry_ids(conn, related_to_entry_id) if str(related_to_entry_id or "").strip() else None
    fts_q = sanitize_fts5_query(keyword)
    cards: list[dict[str, Any]] = []
    warnings: list[str] = []

    if scope_u == "AVOIDANCE_RADAR":
        if not allow_l2:
            raise FailClosedError(ERR_LOCKED, f"当前层级 {tier} 物理锁定内部排雷视图，完成 37% 陪伴元反思后开放")
        kw_s = str(keyword or "").strip()
        rows = conn.execute(
            """
            SELECT entry_id, question_id, radar_kind, title, scope_md, created_at
            FROM v_library_avoidance_radar
            WHERE (? = 'ALL' OR question_id = ?)
              AND (? = '' OR title LIKE ? OR scope_md LIKE ?)
            ORDER BY created_at DESC
            """,
            (question_id, question_id, kw_s, f"%{kw_s}%", f"%{kw_s}%"),
        ).fetchall()
        for r in rows:
            eid = str(r["entry_id"])
            if related_set is not None and eid not in related_set:
                continue
            cards.append(
                {
                    "entry_id": eid,
                    "wing": "AVOIDANCE_RADAR",
                    "radar_kind": str(r["radar_kind"]),
                    "question_id": str(r["question_id"]),
                    "title": str(r["title"])[:110],
                    "abstract_preview": str(r["scope_md"] or "")[:150],
                }
            )
        paged = cards[eff_offset : eff_offset + eff_limit]
        return build_tool_receipt(
            conn=conn,
            tool_name="query_library_catalog",
            question_id=question_id,
            node_id=node_id or None,
            next_step_guidance=f"已检索排雷视图 {len(paged)}/{len(cards)} 条（offset={eff_offset}）。",
            data={"unlocked": True, "access_tier": tier, "total_count": len(cards), "offset": eff_offset, "limit": eff_limit, "cards": paged},
        )

    if scope_u in ("EXTERNAL_R", "ALL"):
        if fts_q:
            rows = conn.execute(
                """
                SELECT c.ref_id, c.question_id, c.title, c.abstract_md, c.read_depth, c.support_scope, c.is_unverified_external
                FROM external_literature_cards c
                JOIN external_literature_fts f ON f.rowid = c.rowid
                WHERE external_literature_fts MATCH ?
                  AND (? = 'ALL' OR c.question_id = ? OR c.question_id = 'ALL')
                ORDER BY c.ref_id
                """,
                (fts_q, question_id, question_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT ref_id, question_id, title, abstract_md, read_depth, support_scope, is_unverified_external
                FROM external_literature_cards
                WHERE ? = 'ALL' OR question_id = ? OR question_id = 'ALL'
                ORDER BY ref_id
                """,
                (question_id, question_id),
            ).fetchall()
        for r in rows:
            eid = str(r["ref_id"])
            if related_set is not None and eid not in related_set:
                continue
            cards.append(
                {
                    "entry_id": eid,
                    "wing": "EXTERNAL_R",
                    "question_id": str(r["question_id"]),
                    "title": str(r["title"])[:110],
                    "abstract_preview": str(r["abstract_md"])[:150],
                    "read_depth": str(r["read_depth"]),
                    "support_scope": str(r["support_scope"]),
                    "is_unverified_external": bool(r["is_unverified_external"]),
                }
            )

    if scope_u in ("INTERNAL_L3", "INTERNAL_L2", "ALL"):
        if tier == "TIER_0":
            if scope_u in ("INTERNAL_L3", "INTERNAL_L2"):
                raise FailClosedError(ERR_LOCKED, "0–37% 净室独思期物理锁定内藏 L3/L2，完成 37% 陪伴元反思后立即可读")
            warnings.append("当前处于 0–37% 独思净室期（TIER_0），本次仅返回左翼外藏 [R###]；完成 37% 反思后将解锁内藏书架。")
        else:
            ltypes: list[str] = []
            if scope_u in ("INTERNAL_L3", "ALL"):
                if allow_all_l3 or (allowed_l3_fams is not None and len(allowed_l3_fams) > 0):
                    ltypes.append("L3_VERIFIED")
            if scope_u in ("INTERNAL_L2", "ALL") and allow_l2:
                ltypes.append("L2_FAILURE_RECORD")
            if tier in ("TIER_1", "TIER_2_SYN"):
                warnings.append(
                    f"当前查馆层级 {tier}：已自动过滤外树正向 L3（仅放行允许学派树 {sorted(allowed_l3_fams or set())} 的 L3 与全院 L2 避坑雷达）。"
                )
            if ltypes:
                ph = ",".join("?" for _ in ltypes)
                fts_clause = (
                    "AND l.rowid IN (SELECT rowid FROM internal_research_fts WHERE internal_research_fts MATCH ?)"
                    if fts_q
                    else ""
                )
                rows = conn.execute(
                    f"""
                    SELECT c.*, l.l2_category
                    FROM v_library_mini_papers_catalog c JOIN internal_research_ledger l ON l.entry_id = c.entry_id
                    WHERE c.ledger_type IN ({ph}) AND (? = 'ALL' OR c.question_id = ?) {fts_clause}
                    ORDER BY
                        CASE WHEN c.entry_tier = 'CORE' THEN 0 ELSE 1 END ASC,
                        COALESCE(c.significance_score, 5) DESC,
                        COALESCE(c.overall_score, 5.0) DESC, c.created_at DESC, c.entry_id
                    """,
                    (*ltypes, question_id, question_id, *((fts_q,) if fts_q else ())),
                ).fetchall()
                for r in rows:
                    eid = str(r["entry_id"])
                    if related_set is not None and eid not in related_set:
                        continue
                    etier = str(r["entry_tier"] or "CORE").upper()
                    is_superseded = etier == "SUPERSEDED" or bool(str(r["superseded_by_entry_id"] or "").strip())
                    if str(r["ledger_type"]) == "L3_VERIFIED":
                        if is_superseded and not include_sup:
                            continue
                        if not allow_all_l3:
                            is_pos = str(r["l3_entry_kind"] or "POS_THEOREM") == "POS_THEOREM"
                            if is_pos and str(r["author_family_id"] or "") not in (allowed_l3_fams or set()):
                                continue
                    cards.append(
                        {
                            "entry_id": eid,
                            "wing": str(r["ledger_type"]),
                            "question_id": str(r["question_id"]),
                            "l3_entry_kind": r["l3_entry_kind"],
                            "goal_coverage": r["goal_coverage"],
                            "entry_tier": etier,
                            "superseded_by_entry_id": r["superseded_by_entry_id"],
                            "verified_spec_revision": int(r["verified_spec_revision"] or 0),
                            "l2_category": r["l2_category"],
                            "title": str(r["title"])[:110],
                            "abstract_preview": str(r["abstract_md"] or r["scope_md"] or "")[:150],
                            "author_family_id": r["author_family_id"],
                            "has_capsule": bool(str(r["capsule_dir_abs_path"] or "").strip()),
                            "has_capsule_api": bool(r["has_capsule_api"]),
                            "overall_score": r["overall_score"],
                        }
                    )

    paged = cards[eff_offset : eff_offset + eff_limit]
    return build_tool_receipt(
        conn=conn,
        tool_name="query_library_catalog",
        question_id=question_id,
        node_id=node_id or None,
        warnings=warnings,
        next_step_guidance=(
            f"共匹配 {len(cards)} 张目录卡，当前返回 {len(paged)} 张（offset={eff_offset}, limit={eff_limit}, 层级={tier}, "
            f"include_superseded={include_sup}）；选定条目调 get_library_entry 拉取 API 卡、全文或挂载胶囊。"
        ),
        data={"unlocked": tier != "TIER_0", "access_tier": tier, "total_count": len(cards), "offset": eff_offset, "limit": eff_limit, "cards": paged},
    )


def _capsule_file_list(capsule_manifest: dict[str, Any], limit: int = 24) -> list[str]:
    files = capsule_manifest.get("files") if isinstance(capsule_manifest, dict) else None
    if not isinstance(files, list):
        return []
    return [str(f.get("rel_path") or "") for f in files if isinstance(f, dict)][:limit]


def tool_get_library_entry(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    entry_id: str,
    node_id: str = "",
    review_id: str = "",
    conference_id: str = "",
    detail_level: str = "",
    attachment_rel_path: str = "",
    mount_to_worktree: bool = False,
    workspace_root: str = "",
) -> dict[str, Any]:
    """馆藏单点精读/挂载：支持 INST:<id> 仪器手册、[R###] 外藏卡与 L3/L2 条目，detail_level 控制轻量或全文。"""
    _ = workspace_root
    enforce_role_tool_permission(
        conn, caller_role, "get_library_entry", session_id=session_id, node_id=node_id or None
    )
    eid_clean = str(entry_id or "").strip()
    detail = str(detail_level or "").strip().lower()
    if detail and detail not in ALLOWED_LIBRARY_DETAIL_LEVELS:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 detail_level={detail_level!r}，仅允许 {sorted(ALLOWED_LIBRARY_DETAIL_LEVELS)} 或空字符串",
        )

    if eid_clean.upper().startswith("INST:"):
        inst_id = eid_clean.split(":", 1)[1].strip()
        inst = conn.execute(
            "SELECT * FROM instruments WHERE instrument_id = ? ORDER BY is_active DESC, version DESC LIMIT 1",
            (inst_id,),
        ).fetchone()
        if inst is None:
            raise FailClosedError(ERR_NOT_FOUND, f"科研仪器 {inst_id!r} 不存在")
        try:
            def_spec = json.loads(inst["default_spec_json"] or "{}")
        except Exception:
            def_spec = {}
        active_flag = bool(int(inst["is_active"] or 0))
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(inst["question_id"]),
            node_id=node_id or None,
            next_step_guidance=(
                f"已拉取仪器 {inst_id} v{inst['version']} ({inst['instrument_role']}"
                + ("" if active_flag else " · 已退役归档")
                + ") 的《仪器使用手册》与默认规格。"
            ),
            data={
                "wing": "INSTRUMENT_MANUAL",
                "entry": {
                    "entry_id": f"INST:{inst_id}",
                    "instrument_id": str(inst["instrument_id"]),
                    "version": int(inst["version"]),
                    "question_id": str(inst["question_id"]),
                    "instrument_role": str(inst["instrument_role"]),
                    "artifact_schema": str(inst["artifact_schema"] or "python_run"),
                    "health_status": str(inst["health_status"]),
                    "is_active": active_flag,
                    "purpose_one_liner": str(inst["purpose_one_liner"] or ""),
                    "usage_manual_md": str(inst["usage_manual_md"] or ""),
                    "default_spec": def_spec,
                },
            },
        )

    node = _fetch_node_if_needed(conn, caller_role, node_id)
    access = resolve_library_access_tier(
        conn, caller_role=caller_role, node_row=node, conference_id=conference_id, review_id=review_id
    )
    tier = str(access["tier"])
    fact_source = str(node_id or review_id or conference_id or session_id or caller_role)

    ext = conn.execute("SELECT * FROM external_literature_cards WHERE ref_id = ?", (eid_clean,)).fetchone()
    if ext is not None:
        with rw_immediate_tx(conn):
            record_fact_edge(
                conn,
                source_id=fact_source,
                target_id=eid_clean,
                edge_type="READ",
                session_id=session_id,
                metadata={"role": caller_role, "conference_id": conference_id, "review_id": review_id},
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(ext["question_id"]),
            node_id=node_id or None,
            next_step_guidance=(
                f"已拉取外藏参考卡 {eid_clean}（若 read_depth='abstract_only' 需要全文公式，"
                f"可调 request_literature_survey 传 deepen_ref_id={eid_clean!r} 定向深化）。"
            ),
            data={"wing": "EXTERNAL_R", "access_tier": tier, "entry": dict(ext)},
        )

    led = conn.execute("SELECT * FROM internal_research_ledger WHERE entry_id = ?", (eid_clean,)).fetchone()
    if led is None:
        raise FailClosedError(ERR_NOT_FOUND, f"图书馆条目 {eid_clean!r} 不存在")
    if tier == "TIER_0":
        raise FailClosedError(ERR_LOCKED, f"0–37% 独思期（TIER_0）物理锁定内藏条目 {eid_clean!r}，完成 37% 反思后开放")
    if str(led["ledger_type"]) == "L3_VERIFIED" and not access["allow_all_l3"]:
        is_pos = str(led["l3_entry_kind"] or "POS_THEOREM") == "POS_THEOREM"
        allowed_fams = access["allowed_l3_family_ids"] or set()
        if is_pos and str(led["author_family_id"] or "") not in allowed_fams:
            raise FailClosedError(
                ERR_LOCKED,
                f"查馆隔离拦截（{tier}）：条目 {eid_clean!r} 隶属他树 {led['author_family_id']!r}，"
                f"当前仅允许读取 {sorted(allowed_fams)} 的正向 L3 胶囊与全院 L2 避坑记录！",
            )

    capsule_dir = str(led["capsule_dir_abs_path"] or "").strip()
    capsule_manifest: dict[str, Any] = {}
    if led["capsule_manifest_json"]:
        try:
            capsule_manifest = json.loads(led["capsule_manifest_json"] or "{}")
        except Exception:
            capsule_manifest = {}

    attachment_data: dict[str, Any] | None = None
    if str(attachment_rel_path or "").strip():
        attachment_data = read_capsule_attachment(capsule_dir, attachment_rel_path)

    mount_data: dict[str, Any] | None = None
    if bool(mount_to_worktree):
        if caller_role != "explorer" or node is None:
            raise FailClosedError(ERR_AUTH, "仅 explorer 可使用 mount_to_worktree=True 将胶囊只读挂载至自身工作树")
        mount_data = mount_capsule_to_worktree(capsule_dir, str(node["worktree_abs_path"]), eid_clean)

    with rw_immediate_tx(conn):
        record_fact_edge(
            conn,
            source_id=fact_source,
            target_id=eid_clean,
            edge_type="READ",
            session_id=session_id,
            metadata={
                "role": caller_role,
                "conference_id": conference_id,
                "review_id": review_id,
                "attachment_rel_path": str(attachment_rel_path or ""),
                "detail_level": detail,
            },
        )
        if mount_data is not None and node is not None:
            record_fact_edge(
                conn,
                source_id=str(node["node_id"]),
                target_id=eid_clean,
                edge_type="MOUNTED_CAPSULE",
                session_id=session_id,
                metadata={"mounted_rel_dir": mount_data["mounted_rel_dir"]},
            )

    # 轻量摘要通道（修 B-08）：挂载或显式 summary_and_api 时只给摘要、成立域、API 卡与胶囊文件清单，严控 < 3 KB
    light_mode = detail == "summary_and_api" or (detail == "" and bool(mount_to_worktree))
    if light_mode:
        summary = {
            "entry_id": eid_clean,
            "ledger_type": str(led["ledger_type"]),
            "entry_tier": str(led["entry_tier"] or "CORE"),
            "l3_entry_kind": led["l3_entry_kind"],
            "l2_category": led["l2_category"],
            "goal_coverage": led["goal_coverage"],
            "title": str(led["title"])[:160],
            "abstract_md": str(led["abstract_md"] or "")[:600],
            "exact_verified_scope_md": str(led["exact_verified_scope_md"] or "")[:400],
            "exact_refuted_scope_md": str(led["exact_refuted_scope_md"] or "")[:400],
            "capsule_api_md": str(led["capsule_api_md"] or ""),
            "capsule_files": _capsule_file_list(capsule_manifest),
            "body_omitted": True,
            "body_full_chars": len(str(led["body_proof_or_code_md"] or "")),
        }
        summary, size = _trim_to_bytes(summary, _SUMMARY_MAX_BYTES, shrink_key="capsule_api_md")
        guidance = (
            f"已返回内藏 {led['ledger_type']} 条目 {eid_clean} 的轻量摘要与精确成立域（{size} 字节 < 3 KB，未倾倒正文）"
            + (f"，并只读挂载整颗胶囊至 `{mount_data['mounted_rel_dir']}`（已写 MOUNTED_CAPSULE 边）" if mount_data else "")
            + "。需要完整证明正文请传 detail_level='full' 单读。"
        )
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(led["question_id"]),
            node_id=node_id or None,
            next_step_guidance=guidance,
            data={
                "wing": str(led["ledger_type"]),
                "access_tier": tier,
                "detail_level": "summary_and_api",
                "summary": summary,
                "summary_bytes": size,
                "capsule_manifest_files": _capsule_file_list(capsule_manifest, limit=64),
                "attachment": attachment_data,
                "mounted_capsule": mount_data,
            },
        )

    observations = [
        dict(row)
        for row in conn.execute(
            "SELECT obs_id, instrument_id, instrument_version, tier, obs_status, tracks_json, details_text FROM observations WHERE obs_id IN (SELECT value FROM json_each(?)) ORDER BY obs_id",
            (led["bound_obs_ids_json"],),
        )
    ]
    guidance = f"已拉取内藏 {led['ledger_type']} 条目 {eid_clean}（entry_tier={led['entry_tier'] or 'CORE'}, 层级 {tier}）"
    if led["superseded_by_entry_id"]:
        guidance += f"【注意：本条目已被新版 {led['superseded_by_entry_id']} 取代】"
    if attachment_data is not None:
        guidance += f" 及附件 `{attachment_data['attachment_rel_path']}`"
    if mount_data is not None:
        guidance += f"，并只读挂载整颗胶囊至 `{mount_data['mounted_rel_dir']}`（已写 MOUNTED_CAPSULE 边）"
    return build_tool_receipt(
        conn=conn,
        tool_name="get_library_entry",
        question_id=str(led["question_id"]),
        node_id=node_id or None,
        next_step_guidance=guidance + "。",
        data={
            "wing": str(led["ledger_type"]),
            "access_tier": tier,
            "detail_level": "full",
            "entry": dict(led),
            "capsule_api_md": str(led["capsule_api_md"] or ""),
            "observations": observations,
            "capsule_manifest": capsule_manifest,
            "attachment": attachment_data,
            "mounted_capsule": mount_data,
        },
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
    node_id: str,
    mode: str = "tree",
    family_id: str = "",
    target_node_id: str | None = None,
    topic: str = "",
    rel_paths: list[str] | None = None,
    copy_to_local_tools: bool = False,
    limit: int = 20,
) -> dict[str, Any]:
    """两层干净学派演化树 Pull：tree / readme / filter / checkout（检出干净资产并记 FACT_LOG 事实边）。"""
    enforce_role_tool_permission(conn, caller_role, "pull_lineage", session_id=session_id, node_id=node_id)
    res = execute_pull_lineage(
        conn,
        workspace_root=workspace_root,
        caller_role=caller_role,
        node_id=node_id,
        mode=mode,
        family_id=family_id,
        target_node_id=target_node_id,
        topic=topic,
        rel_paths=rel_paths,
        copy_to_local_tools=copy_to_local_tools,
        limit=limit,
    )
    mode_l = str(mode or "tree").strip().lower()
    if mode_l == "checkout":
        checked = list(res.get("checked_out_files") or [])
        with rw_immediate_tx(conn):
            for rel in checked[:64]:
                record_fact_edge(
                    conn,
                    source_id=node_id,
                    target_id=str(res.get("target_node_id") or ""),
                    edge_type="MOUNTED_CAPSULE",
                    session_id=session_id,
                    metadata={"mode": "checkout", "rel_path": rel, "is_cross_donor": bool(res.get("is_cross_donor"))},
                )
        guidance = (
            f"已从节点 {res.get('target_node_id')} 检出 {len(checked)} 个干净资产至 `{res.get('mount_dir_rel')}`"
            "（已写 FACT_LOG 事实边，只读 0o444；如需在本地 tools/ 直接复用请传 copy_to_local_tools=True）。"
        )
    elif mode_l == "tree":
        guidance = (
            f"已读取学派树 {res.get('family_id')} 的 <4KB 多叉演化树图（节点 {res.get('node_count')} 个，"
            f"置顶公理 {len(res.get('pinned_axioms') or [])} 条，待挖前沿 {res.get('open_leads_count')} 个）。"
            "单节点微仓库请用 mode='readme'，按机制筛选请用 mode='filter'。"
        )
    elif mode_l == "readme":
        repo = res.get("repository") or {}
        guidance = (
            f"已返回节点 {repo.get('node_id')} 的干净微仓库主页（徽章 {repo.get('badge')}）；"
            "如需复用其代码资产请用 mode='checkout'。"
        )
    else:
        guidance = (
            f"已在学派树 {res.get('family_id')} 内按主题 {topic!r} 匹配 "
            f"{len(res.get('matched_nodes') or [])} 个节点与 {len(res.get('matched_dead_ends') or [])} 条禁区记录。"
        )
    with rw_immediate_tx(conn):
        record_fact_edge(
            conn,
            source_id=node_id,
            target_id=f"pull_lineage:{mode_l}",
            edge_type="USED_TOOL",
            session_id=session_id,
            metadata={"mode": mode_l, "family_id": res.get("family_id") or family_id},
        )
    return build_tool_receipt(
        conn=conn,
        tool_name="pull_lineage",
        question_id=str(
            (conn.execute("SELECT question_id FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone() or {"question_id": "ALL"})["question_id"]
        ),
        node_id=node_id,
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
