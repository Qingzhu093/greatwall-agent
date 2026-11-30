"""GreatWall v0.3.4 共享三层渐进式馆藏 Pull（L0/L1/L2）、自适应二层禁区谱系图、仪器手册查询与脱敏查新工具。"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Any

from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.paper_capsule import (
    build_deterministic_subproblem_dashboard,
    mount_capsule_to_worktree,
    read_capsule_attachment,
)
from .control_plane.tree_frontier import build_adaptive_taboo_view, resolve_library_access_tier
from .db_schema import (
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


def tool_get_living_survey(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    node_id: str = "",
    conference_id: str = "",
    limit: int = 12,
) -> dict[str, Any]:
    """v0.3.4 纯 SQL 确定性子题全局状态盘（L0 <= 4KB；纯血日常未过 37% 硬拦 ERR_LOCKED）。"""
    enforce_role_tool_permission(
        conn,
        caller_role,
        "get_living_survey",
        session_id=session_id,
        node_id=node_id or None,
    )
    node = _fetch_node_if_needed(conn, caller_role, node_id)
    access = resolve_library_access_tier(
        conn,
        caller_role=caller_role,
        node_row=node,
        conference_id=conference_id,
    )
    if not access["allow_living_survey"]:
        raise FailClosedError(
            ERR_LOCKED,
            f"当前查馆层级为 {access['tier']}，物理锁定全院《子题全局状态盘》（防过早锚定）；完成 37% 伴随元反思或进入研讨会参会态后立即解锁！",
        )

    qid = str(question_id or (node["question_id"] if node is not None else "")).strip()
    if not qid:
        raise FailClosedError(ERR_INVALID_INPUT, "question_id 不能为空")

    dashboard = build_deterministic_subproblem_dashboard(
        conn,
        qid,
        allowed_l3_family_ids=access["allowed_l3_family_ids"],
        limit=limit,
    )
    legacy_survey = conn.execute(
        """
        SELECT survey_id, question_id, revision, trigger_reason,
               sec1_baseline_and_instruments_md, sec2_l3_lemma_tree_md,
               sec3_avoidance_radar_md, sec4_explicit_gaps_md, marginal_notes_md, total_chars, created_at
        FROM subproblem_living_surveys
        WHERE question_id = ?
        ORDER BY revision DESC LIMIT 1
        """,
        (qid,),
    ).fetchone()

    return build_tool_receipt(
        conn=conn,
        tool_name="get_living_survey",
        question_id=qid,
        node_id=node_id or None,
        next_step_guidance=(
            f"已返回 {qid} L0 状态盘（口径 v{dashboard['active_spec_revision']}，主干 CORE L3={len(dashboard['core_l3_catalog'])}，折叠附页={dashboard['marginal_notes_folded_count']}，已取代={dashboard['superseded_folded_count']}，OPEN 悬赏={len(dashboard['open_lemma_gaps'])}）；"
            "查手册或精读/挂载胶囊请调 get_library_entry。"
        ),
        data={
            "question_id": qid,
            "access_tier": access["tier"],
            "dashboard": dashboard,
            "survey": dict(legacy_survey) if legacy_survey else None,
            "open_lemma_gaps": dashboard["open_lemma_gaps"],
        },
    )


def _resolve_related_entry_ids(conn: sqlite3.Connection, anchor_id: str) -> set[str]:
    aid = str(anchor_id or "").strip()
    if not aid:
        return set()
    rows = conn.execute(
        """
        SELECT source_id, target_id FROM epistemic_edges
        WHERE source_id = ? OR target_id = ?
        """,
        (aid, aid),
    ).fetchall()
    out: set[str] = set()
    for r in rows:
        if str(r["source_id"]) != aid:
            out.add(str(r["source_id"]))
        if str(r["target_id"]) != aid:
            out.add(str(r["target_id"]))
    child_rows = conn.execute(
        "SELECT entry_id, parent_entry_id, superseded_by_entry_id FROM internal_research_ledger WHERE entry_id = ? OR parent_entry_id = ? OR superseded_by_entry_id = ?",
        (aid, aid, aid),
    ).fetchall()
    for cr in child_rows:
        for k in ("entry_id", "parent_entry_id", "superseded_by_entry_id"):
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
    entry_tier_filter: str = "CORE_AND_ADDENDUM",
    include_superseded: bool = False,
    related_to_entry_id: str = "",
    limit: int = 12,
    offset: int = 0,
) -> dict[str, Any]:
    """L1 目录卡分页与关系漫游检索（支持 entry_tier_filter、include_superseded 与 related_to_entry_id 1-hop 过滤）。"""
    enforce_role_tool_permission(
        conn,
        caller_role,
        "query_library_catalog",
        session_id=session_id,
        node_id=node_id or None,
    )
    node = _fetch_node_if_needed(conn, caller_role, node_id)
    access = resolve_library_access_tier(
        conn,
        caller_role=caller_role,
        node_row=node,
        conference_id=conference_id,
    )
    tier = access["tier"]
    allow_l2 = bool(access["allow_l2"])
    allow_all_l3 = bool(access["allow_all_l3"])
    allowed_l3_fams: set[str] | None = access["allowed_l3_family_ids"]

    scope_u = str(scope or "ALL").strip().upper()
    if scope_u not in ("EXTERNAL_R", "INTERNAL_L3", "INTERNAL_L2", "AVOIDANCE_RADAR", "ALL"):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 scope={scope!r}，仅允许 ['ALL', 'AVOIDANCE_RADAR', 'EXTERNAL_R', 'INTERNAL_L2', 'INTERNAL_L3']",
        )
    et_filter = str(entry_tier_filter or "CORE_AND_ADDENDUM").strip().upper()
    eff_limit = max(1, min(30, int(limit or 12)))
    eff_offset = max(0, int(offset or 0))
    related_set = _resolve_related_entry_ids(conn, related_to_entry_id) if str(related_to_entry_id or "").strip() else None

    fts_q = sanitize_fts5_query(keyword)
    cards: list[dict[str, Any]] = []
    warnings: list[str] = []

    if scope_u == "AVOIDANCE_RADAR":
        if not allow_l2:
            raise FailClosedError(ERR_LOCKED, f"当前层级 {tier} 物理锁定内部排雷视图，完成 37% 伴随元反思后开放")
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
        total_cnt = len(cards)
        paged = cards[eff_offset : eff_offset + eff_limit]
        return build_tool_receipt(
            conn=conn,
            tool_name="query_library_catalog",
            question_id=question_id,
            node_id=node_id or None,
            next_step_guidance=f"已检索排雷视图 {len(paged)}/{total_cnt} 条（offset={eff_offset}）。",
            data={"unlocked": True, "access_tier": tier, "total_count": total_cnt, "offset": eff_offset, "limit": eff_limit, "cards": paged},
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
                raise FailClosedError(ERR_LOCKED, "0-37% 净室独思期物理锁定内藏 L3/L2，完成 37% 伴随元反思后立即可读")
            warnings.append("当前处于 0-37% 独思净室期（TIER_0），本次仅返回左翼外藏 [R###]；完成 37% 元反思后将解锁内藏 L3/L2。")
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
                addenda_counts = {
                    str(ar["parent_entry_id"]): int(ar["cnt"] or 0)
                    for ar in conn.execute(
                        "SELECT parent_entry_id, COUNT(*) AS cnt FROM internal_research_ledger WHERE parent_entry_id IS NOT NULL AND is_active = 1 GROUP BY parent_entry_id"
                    ).fetchall()
                }
                rows = conn.execute(
                    f"""
                    SELECT c.*, l.l2_category
                    FROM v_library_mini_papers_catalog c JOIN internal_research_ledger l ON l.entry_id = c.entry_id
                    WHERE c.ledger_type IN ({ph}) AND (? = 'ALL' OR c.question_id = ?) {fts_clause}
                    ORDER BY
                        CASE WHEN c.entry_tier = 'CORE' THEN 0 WHEN c.entry_tier = 'ADDENDUM' THEN 1 ELSE 2 END ASC,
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
                        if is_superseded and not include_superseded and et_filter != "ALL":
                            continue
                        if et_filter == "CORE_ONLY" and etier != "CORE":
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
                            "parent_entry_id": r["parent_entry_id"],
                            "superseded_by_entry_id": r["superseded_by_entry_id"],
                            "addendum_count": addenda_counts.get(eid, 0),
                            "publish_tier": r["publish_tier"],
                            "verified_spec_revision": int(r["verified_spec_revision"] or 0),
                            "l2_category": r["l2_category"],
                            "title": str(r["title"])[:110],
                            "abstract_preview": str(r["abstract_md"] or r["scope_md"] or "")[:150],
                            "author_family_id": r["author_family_id"],
                            "has_capsule": bool(str(r["capsule_dir_abs_path"] or "").strip()),
                            "has_capsule_api": bool(r["has_capsule_api"]),
                            "overall_score": r["overall_score"],
                            "is_marginal": bool(r["is_marginal"]),
                        }
                    )

    total_cnt = len(cards)
    paged = cards[eff_offset : eff_offset + eff_limit]
    return build_tool_receipt(
        conn=conn,
        tool_name="query_library_catalog",
        question_id=question_id,
        node_id=node_id or None,
        warnings=warnings,
        next_step_guidance=f"共匹配 {total_cnt} 张目录卡，当前返回 {len(paged)} 张（offset={eff_offset}, limit={eff_limit}, 层级={tier}）；选定条目调 get_library_entry 拉取全文、API 卡或挂载胶囊。",
        data={"unlocked": tier != "TIER_0", "access_tier": tier, "total_count": total_cnt, "offset": eff_offset, "limit": eff_limit, "cards": paged},
    )


def tool_get_library_entry(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    entry_id: str,
    node_id: str = "",
    review_id: str = "",
    conference_id: str = "",
    attachment_rel_path: str = "",
    mount_to_worktree: bool = False,
    workspace_root: str = "",
) -> dict[str, Any]:
    """L2 单点精读：支持 INST:<id> 仪器使用手册（0% 全开放）、[R###] 外藏卡、L3/L2 全文及胶囊挂载。"""
    _ = workspace_root
    enforce_role_tool_permission(
        conn,
        caller_role,
        "get_library_entry",
        session_id=session_id,
        node_id=node_id or None,
    )
    eid_clean = str(entry_id or "").strip()

    # 1. 活跃科研仪器使用手册（INST:<instrument_id>）：全角色 0% 起无锁秒查！
    if eid_clean.upper().startswith("INST:"):
        inst_id = eid_clean.split(":", 1)[1].strip()
        inst = conn.execute(
            "SELECT * FROM instruments WHERE instrument_id = ? AND is_active = 1 ORDER BY version DESC LIMIT 1",
            (inst_id,),
        ).fetchone()
        if inst is None:
            raise FailClosedError(ERR_NOT_FOUND, f"活跃科研仪器 {inst_id!r} 不存在")
        try:
            def_spec = json.loads(inst["default_spec_json"] or "{}")
        except Exception:
            def_spec = {}
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(inst["question_id"]),
            node_id=node_id or None,
            next_step_guidance=f"已拉取仪器 {inst_id} v{inst['version']} ({inst['instrument_role']}) 的《仪器使用手册》与默认规格。",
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
                    "purpose_one_liner": str(inst["purpose_one_liner"] or ""),
                    "usage_manual_md": str(inst["usage_manual_md"] or ""),
                    "default_spec": def_spec,
                },
            },
        )

    node = _fetch_node_if_needed(conn, caller_role, node_id)
    access = resolve_library_access_tier(
        conn,
        caller_role=caller_role,
        node_row=node,
        conference_id=conference_id,
        review_id=review_id,
    )
    tier = access["tier"]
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
            next_step_guidance=f"已拉取外藏参考卡 {eid_clean}（若 read_depth='abstract_only' 需要全文公式，可调 request_literature_survey 传 deepen_ref_id={eid_clean!r} 定向深化）。",
            data={"wing": "EXTERNAL_R", "access_tier": tier, "entry": dict(ext)},
        )

    led = conn.execute("SELECT * FROM internal_research_ledger WHERE entry_id = ?", (eid_clean,)).fetchone()
    if led is not None:
        if tier == "TIER_0":
            raise FailClosedError(ERR_LOCKED, f"0-37% 独思期（TIER_0）物理锁定内藏条目 {eid_clean!r}，完成 37% 反思后开放")
        if str(led["ledger_type"]) == "L3_VERIFIED" and not access["allow_all_l3"]:
            is_pos = str(led["l3_entry_kind"] or "POS_THEOREM") == "POS_THEOREM"
            allowed_fams = access["allowed_l3_family_ids"] or set()
            if is_pos and str(led["author_family_id"] or "") not in allowed_fams:
                raise FailClosedError(
                    ERR_LOCKED,
                    f"查馆隔离拦截（{tier}）：条目 {eid_clean!r} 隶属他树 {led['author_family_id']!r}，当前仅允许读取 {sorted(allowed_fams)} 的正向 L3 胶囊与全院 L2 避坑记录！",
                )

        capsule_dir = str(led["capsule_dir_abs_path"] or "").strip() if "capsule_dir_abs_path" in led.keys() else ""
        capsule_manifest: dict[str, Any] = {}
        if "capsule_manifest_json" in led.keys() and led["capsule_manifest_json"]:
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
                },
            )
            if mount_data is not None:
                record_fact_edge(
                    conn,
                    source_id=str(node["node_id"]),
                    target_id=eid_clean,
                    edge_type="MOUNTED_CAPSULE",
                    session_id=session_id,
                    metadata={"mounted_rel_dir": mount_data["mounted_rel_dir"]},
                )

        observations = [
            dict(row)
            for row in conn.execute(
                """
                SELECT obs_id, instrument_id, instrument_version, tier, obs_status, tracks_json, details_text
                FROM observations WHERE obs_id IN (SELECT value FROM json_each(?)) ORDER BY obs_id
                """,
                (led["bound_obs_ids_json"],),
            )
        ]
        addenda = [
            dict(ar)
            for ar in conn.execute(
                """
                SELECT entry_id, title, abstract_md, created_at
                FROM internal_research_ledger
                WHERE parent_entry_id = ? AND is_active = 1
                ORDER BY created_at ASC
                """,
                (eid_clean,),
            ).fetchall()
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
                "entry": dict(led),
                "capsule_api_md": str(led["capsule_api_md"] or ""),
                "addenda": addenda,
                "observations": observations,
                "capsule_manifest": capsule_manifest,
                "attachment": attachment_data,
                "mounted_capsule": mount_data,
            },
        )

    raise FailClosedError(ERR_NOT_FOUND, f"图书馆条目 {eid_clean!r} 不存在")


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
        conn,
        caller_role,
        "request_literature_survey",
        session_id=session_id,
        node_id=nid_clean or None,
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
        ext_exists = conn.execute("SELECT 1 FROM external_literature_cards WHERE ref_id = ?", (dref,)).fetchone()
        if ext_exists is None:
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


def tool_read_lineage_graph(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    node_id: str,
    family_id: str = "",
    branch_id: str = "",
    target_node_id: str | None = None,
    view: str = "tree",
    cluster_tag: str = "",
    limit: int = 12,
    offset: int = 0,
) -> dict[str, Any]:
    """v0.3.4：L0 精简谱系拓扑 + 自适应二层禁区索引（<=4KB）；特许合体节点只读双亲谱系与禁区；单节点详情走 target_node_id L2 精读。"""
    enforce_role_tool_permission(conn, caller_role, "read_lineage_graph", session_id=session_id, node_id=node_id)
    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")

    access = resolve_library_access_tier(conn, caller_role=caller_role, node_row=node)
    donor_fams: set[str] = access.get("allowed_donor_family_ids") or set()

    node_fam = str(node["family_id"] or "").strip()
    node_branch = str(node["branch_id"] or "").strip()
    req_fam = str(family_id or "").strip()
    req_branch = str(branch_id or "").strip()
    allowed_read_fams = ({node_fam} if node_fam else set()) | set(donor_fams)

    if req_fam and allowed_read_fams and req_fam not in allowed_read_fams:
        raise FailClosedError(
            ERR_AUTH,
            f"学派树物理隔离拦截：节点 {node_id!r} 仅允许读取自身或合法双亲学派树 {sorted(allowed_read_fams)}，严禁跨树偷读 {req_fam!r}！",
        )
    if req_branch and not node_fam and req_branch != node_branch:
        raise FailClosedError(
            ERR_AUTH,
            f"门派物理隔离拦截：节点 {node_id!r} 隶属分支 {node_branch!r}，严禁跨分支偷读 {req_branch!r}！",
        )
    eff_fam = req_fam if (req_fam and req_fam in allowed_read_fams) else (node_fam or req_fam)

    view_l = str(view or "tree").strip().lower()
    if view_l not in ("tree", "nodes", "dead_ends"):
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 view={view!r}，仅允许 'tree' | 'nodes' | 'dead_ends'")
    eff_limit = max(1, min(30, int(limit or 12)))
    eff_offset = max(0, int(offset or 0))
    ctag = str(cluster_tag or "").strip()

    if view_l == "dead_ends":
        ctag_sql = " AND COALESCE(NULLIF(TRIM(cluster_tag), ''), 'general') = ?" if ctag else ""
        ctag_args: tuple[Any, ...] = (ctag,) if ctag else ()
        if eff_fam:
            all_de = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT dead_end_id, family_id, node_id, COALESCE(NULLIF(TRIM(cluster_tag), ''), 'general') AS cluster_tag,
                           category, scope_condition_md, failure_mechanism_md, bound_obs_id, created_at
                    FROM lineage_dead_ends
                    WHERE (family_id = ? OR (COALESCE(family_id, '') = '' AND branch_id = ?)){ctag_sql}
                    ORDER BY created_at DESC
                    """,
                    (eff_fam, node_branch, *ctag_args),
                ).fetchall()
            ]
        else:
            all_de = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT dead_end_id, family_id, node_id, COALESCE(NULLIF(TRIM(cluster_tag), ''), 'general') AS cluster_tag,
                           category, scope_condition_md, failure_mechanism_md, bound_obs_id, created_at
                    FROM lineage_dead_ends WHERE branch_id = ?{ctag_sql} ORDER BY created_at DESC
                    """,
                    (node_branch, *ctag_args),
                ).fetchall()
            ]
        paged_de = all_de[eff_offset : eff_offset + eff_limit]
        return build_tool_receipt(
            conn=conn,
            tool_name="read_lineage_graph",
            question_id=str(node["question_id"]),
            node_id=node_id,
            next_step_guidance=f"已拉取学派树 {eff_fam or node_branch} 禁区明细 {len(paged_de)}/{len(all_de)} 条" + (f"（簇={ctag}）" if ctag else "") + "。",
            data={
                "view": "dead_ends",
                "family_id": eff_fam,
                "branch_id": node_branch,
                "cluster_tag": ctag or None,
                "total_count": len(all_de),
                "offset": eff_offset,
                "limit": eff_limit,
                "dead_ends": paged_de,
            },
        )

    if target_node_id:
        tgt = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (target_node_id,)).fetchone()
        if tgt is None:
            raise FailClosedError(ERR_NOT_FOUND, f"目标谱系节点 {target_node_id!r} 不存在")
        tgt_fam = str(tgt["family_id"] or "").strip()
        if allowed_read_fams:
            if tgt_fam not in allowed_read_fams:
                raise FailClosedError(ERR_AUTH, f"学派树物理隔离拦截：目标节点 {target_node_id!r} 不属于允许读取的学派树 {sorted(allowed_read_fams)}")
        elif str(tgt["branch_id"]) != node_branch:
            raise FailClosedError(ERR_AUTH, f"门派物理隔离拦截：目标节点 {target_node_id!r} 不属于本分支 {node_branch!r}")
        return build_tool_receipt(
            conn=conn,
            tool_name="read_lineage_graph",
            question_id=str(node["question_id"]),
            node_id=node_id,
            next_step_guidance=f"已按 L2 单点精读拉取节点 {target_node_id} 完整记录（含 column_a_facts_md 与 will_md）。",
            data={"view": view_l, "family_id": tgt_fam or eff_fam, "node": dict(tgt)},
        )

    # L0 树拓扑骨架：物理剔除 column_a_facts_md / will_md 大字段，附带自适应二层禁区索引，确保 < 4KB
    if eff_fam:
        raw_nodes = conn.execute(
            """
            SELECT node_id, branch_id, parent_node_id, generation, node_status, control_state,
                   evidence_grade, mechanism_summary, active_claim_md, intra_merge_node_ids_json,
                   is_pruned, created_at
            FROM lineage_nodes
            WHERE family_id = ?
            ORDER BY generation ASC, created_at ASC
            """,
            (eff_fam,),
        ).fetchall()
        fam_row = conn.execute(
            "SELECT family_id, question_id, mechanism_signature, declared_mechanism_signature_md, family_status, slot_quota, donor_family_ids_json FROM method_families WHERE family_id = ?",
            (eff_fam,),
        ).fetchone()
        open_leads = [
            {
                "lead_id": str(r["lead_id"]),
                "lead_kind": str(r["lead_kind"]),
                "anchor_node_id": r["anchor_node_id"],
                "goal_preview": str(r["goal_md"] or "")[:95],
                "priority": int(r["priority"] or 0),
                "status": str(r["status"]),
                "claimed_by_node_id": r["claimed_by_node_id"],
            }
            for r in conn.execute(
                """
                SELECT lead_id, lead_kind, anchor_node_id, goal_md, priority, status, claimed_by_node_id
                FROM tree_frontier_leads
                WHERE family_id = ? AND status IN ('OPEN', 'CLAIMED')
                ORDER BY priority DESC, created_at ASC LIMIT 5
                """,
                (eff_fam,),
            ).fetchall()
        ]
        node_ids = [str(n["node_id"]) for n in raw_nodes]
        intra_edges: list[dict[str, Any]] = []
        if node_ids:
            ph = ",".join("?" for _ in node_ids)
            intra_edges = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT edge_id, source_id, target_id, edge_type, created_at
                    FROM epistemic_edges
                    WHERE edge_type = 'INTRA_TREE_MERGE' AND source_id IN ({ph})
                    """,
                    tuple(node_ids),
                ).fetchall()
            ]
    else:
        raw_nodes = conn.execute(
            """
            SELECT node_id, branch_id, parent_node_id, generation, node_status, control_state,
                   evidence_grade, mechanism_summary, active_claim_md, intra_merge_node_ids_json,
                   is_pruned, created_at
            FROM lineage_nodes
            WHERE branch_id = ?
            ORDER BY generation ASC, created_at ASC
            """,
            (node_branch,),
        ).fetchall()
        fam_row = None
        open_leads = []
        intra_edges = []

    nodes = [
        {
            "node_id": str(n["node_id"]),
            "parent_node_id": n["parent_node_id"],
            "generation": int(n["generation"] or 0),
            "node_status": str(n["node_status"]),
            "evidence_grade": n["evidence_grade"],
            "mechanism_summary": str(n["mechanism_summary"] or "")[:95],
            "active_claim_md": str(n["active_claim_md"] or "")[:85],
            "is_pruned": bool(n["is_pruned"]),
        }
        for n in raw_nodes[-16:]
    ]
    sibling_claims = [
        {
            "node_id": str(n["node_id"]),
            "parent_node_id": n["parent_node_id"],
            "active_claim_md": str(n["active_claim_md"] or "")[:85],
        }
        for n in raw_nodes
        if str(n["node_status"]) in ("EXPLORING", "ACTIVE_REVISING") and str(n["node_id"]) != str(node_id)
    ]
    taboo_index = build_adaptive_taboo_view(conn, family_id=eff_fam, branch_id=node_branch)

    return build_tool_receipt(
        conn=conn,
        tool_name="read_lineage_graph",
        question_id=str(node["question_id"]),
        node_id=node_id,
        next_step_guidance=(
            f"已读取学派树 {eff_fam or node_branch} L0 拓扑骨架（节点={len(raw_nodes)}，在途占坑={len(sibling_claims)}，前沿={len(open_leads)}，禁区模式={taboo_index['mode']} 共 {taboo_index['total_count']} 条）。"
            " 单节点完整事实与遗嘱请传 target_node_id 精读；展开禁区簇请传 view='dead_ends', cluster_tag='...'。"
        ),
        data={
            "view": view_l,
            "family_id": eff_fam,
            "branch_id": node_branch,
            "allowed_donor_family_ids": sorted(donor_fams),
            "family_meta": dict(fam_row) if fam_row else None,
            "total_nodes_count": len(raw_nodes),
            "nodes": nodes,
            "sibling_active_claims": sibling_claims,
            "frontier_leads": open_leads,
            "adaptive_taboo_index": taboo_index,
            "intra_tree_merge_edges": intra_edges,
        },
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
