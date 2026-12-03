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
    review_id: str = "",
    conference_id: str = "",
    scope: str = "ALL",
    include_superseded: bool = False,
    filter_text: str = "",
    offset: int = 0,
    limit: int = 12,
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


def _is_library_entry_token(eid: str) -> bool:
    u = str(eid or "").strip().upper()
    return u.startswith(("L3-", "L2-", "R", "SURVEY-")) and not u.startswith("REV_")


def _resolve_entry_relations(
    conn: sqlite3.Connection,
    entry_id: str,
    *,
    blind_sanitized: bool = False,
) -> dict[str, list[str]]:
    """类 GitHub 1-hop 反向引用与取代关系摘要（供 get_library_entry 原生附带，零额外查询工具）。"""
    aid = str(entry_id or "").strip()
    if not aid:
        return {"cites": [], "cited_by": [], "supersedes": [], "superseded_by": []}
    cites: set[str] = set()
    cited_by: set[str] = set()
    supersedes: set[str] = set()
    superseded_by: set[str] = set()

    for r in conn.execute(
        "SELECT source_id, target_id, edge_type FROM epistemic_edges WHERE edge_track = 'CLAIM_DECLARED' AND (source_id = ? OR target_id = ?)",
        (aid, aid),
    ).fetchall():
        src = str(r["source_id"] or "").strip()
        dst = str(r["target_id"] or "").strip()
        et = str(r["edge_type"] or "").upper()
        if src == aid and dst and dst != aid:
            if blind_sanitized and not _is_library_entry_token(dst):
                continue
            if et == "SUPERSEDES":
                supersedes.add(dst)
            else:
                cites.add(dst)
        elif dst == aid and src and src != aid:
            if blind_sanitized and not _is_library_entry_token(src):
                continue
            if et == "SUPERSEDES":
                superseded_by.add(src)
            else:
                cited_by.add(src)

    for cr in conn.execute(
        "SELECT entry_id, superseded_by_entry_id, supersedes_ids_json, cited_entries_json FROM internal_research_ledger WHERE entry_id = ? OR superseded_by_entry_id = ?",
        (aid, aid),
    ).fetchall():
        eid = str(cr["entry_id"] or "").strip()
        sup_by = str(cr["superseded_by_entry_id"] or "").strip()
        if eid == aid:
            if sup_by and sup_by != aid:
                superseded_by.add(sup_by)
            for raw_json, bucket in ((cr["supersedes_ids_json"], supersedes), (cr["cited_entries_json"], cites)):
                try:
                    for x in json.loads(raw_json or "[]"):
                        xs = str(x or "").strip()
                        if xs and xs != aid and (not blind_sanitized or _is_library_entry_token(xs)):
                            bucket.add(xs)
                except Exception:
                    pass
        elif sup_by == aid and eid:
            supersedes.add(eid)

    return {
        "cites": sorted(cites)[:20],
        "cited_by": sorted(cited_by)[:20],
        "supersedes": sorted(supersedes)[:12],
        "superseded_by": sorted(superseded_by)[:12],
    }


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

    if eid_clean.upper().startswith("SURVEY-"):
        if tier == "TIER_0":
            raise FailClosedError(ERR_LOCKED, f"0–37% 独思期（TIER_0）物理锁定专题综述 {eid_clean!r}，完成 37% 反思后开放")
        from .tools_topic_surveys import fetch_library_survey_entry

        sv = fetch_library_survey_entry(conn, eid_clean.upper())
        if sv is None:
            raise FailClosedError(ERR_NOT_FOUND, f"专题综述 {eid_clean!r} 不存在")
        with rw_immediate_tx(conn):
            record_fact_edge(
                conn,
                source_id=fact_source,
                target_id=str(sv["survey_id"]),
                edge_type="READ",
                session_id=session_id,
                metadata={"role": caller_role, "conference_id": conference_id, "review_id": review_id},
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(sv["question_id"]),
            node_id=node_id or None,
            next_step_guidance=f"已拉取专题综述 {sv['survey_id']}（专题 `{sv['topic_slug']}` v{sv['revision']} · {sv['survey_kind']}）。",
            data={"wing": "TOPIC_SURVEY", "access_tier": tier, "entry": sv},
        )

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
        blind_mode = tier == "TIER_VERIFIER_BLIND_VERIFY"
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(ext["question_id"]),
            node_id=node_id or None,
            next_step_guidance=(
                f"已拉取外藏参考卡 {eid_clean}（若 read_depth='abstract_only' 需要全文公式，"
                f"可调 request_literature_survey 传 deepen_ref_id={eid_clean!r} 定向深化）。"
            ),
            data={
                "wing": "EXTERNAL_R",
                "access_tier": tier,
                "entry": dict(ext),
                "related_entries": _resolve_entry_relations(conn, eid_clean, blind_sanitized=blind_mode),
            },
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
                "related_entries": _resolve_entry_relations(
                    conn, eid_clean, blind_sanitized=(tier == "TIER_VERIFIER_BLIND_VERIFY")
                ),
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
    entry_dict = dict(led)
    if tier == "TIER_VERIFIER_BLIND_VERIFY":
        # v0.4.3 真双盲脱敏：放行已发表馆藏科学正文与精确成立域，物理剥离作者节点/分支/学派血统字段
        for _blind_col in ("author_node_id", "author_branch_id", "author_family_id"):
            entry_dict.pop(_blind_col, None)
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
            "entry": entry_dict,
            "capsule_api_md": str(led["capsule_api_md"] or ""),
            "related_entries": _resolve_entry_relations(
                conn, eid_clean, blind_sanitized=(tier == "TIER_VERIFIER_BLIND_VERIFY")
            ),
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
