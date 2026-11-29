"""GreatWall v0.3.3 共享渐进式馆藏 Pull、0% 本树谱系图、确定性状态盘、胶囊挂载与越界退回工具。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.paper_capsule import (
    build_deterministic_subproblem_dashboard,
    mount_capsule_to_worktree,
    read_capsule_attachment,
)
from .control_plane.tree_frontier import resolve_library_access_tier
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
) -> dict[str, Any]:
    """v0.3.3 纯 SQL 确定性子题全局状态盘（conference_chair 免 node_id；纯血日常未过 37% 硬拦 ERR_LOCKED）。"""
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
    )
    # 兼容旧测试/调用方读取历史 survey 字段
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
            f"已返回 {qid} 纯 SQL 确定性状态盘（口径 v{dashboard['active_spec_revision']}，核心 L3={len(dashboard['core_l3_catalog'])}，折叠边缘注记={dashboard['marginal_notes_folded_count']}，OPEN 悬赏={len(dashboard['open_lemma_gaps'])}）；"
            "如需精读或挂载胶囊请调 get_library_entry。"
        ),
        data={
            "question_id": qid,
            "access_tier": access["tier"],
            "dashboard": dashboard,
            "survey": dict(legacy_survey) if legacy_survey else None,
            "open_lemma_gaps": dashboard["open_lemma_gaps"],
        },
    )


def tool_query_library_catalog(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    scope: str = "ALL",
    keyword: str = "",
    node_id: str = "",
    conference_id: str = "",
) -> dict[str, Any]:
    """二级目录卡按需检索（严格按 TIER_0 / TIER_1 / TIER_2_SYN / TIER_2 / TIER_CONF 隔离过滤）。"""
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
            ORDER BY created_at DESC LIMIT 30
            """,
            (question_id, question_id, kw_s, f"%{kw_s}%", f"%{kw_s}%"),
        ).fetchall()
        for r in rows:
            cards.append(
                {
                    "entry_id": str(r["entry_id"]),
                    "wing": "AVOIDANCE_RADAR",
                    "radar_kind": str(r["radar_kind"]),
                    "question_id": str(r["question_id"]),
                    "title": str(r["title"]),
                    "abstract_preview": str(r["scope_md"] or "")[:350],
                }
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="query_library_catalog",
            question_id=question_id,
            node_id=node_id or None,
            next_step_guidance=f"已检索排雷视图 {len(cards)} 条（合并已证伪 L2 与负向 L3 反例/阻碍证明）。",
            data={"unlocked": True, "access_tier": tier, "cards": cards},
        )

    # 左翼外藏 [R###] 从 0% 起全程开放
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
            cards.append(
                {
                    "entry_id": str(r["ref_id"]),
                    "wing": "EXTERNAL_R",
                    "question_id": str(r["question_id"]),
                    "title": str(r["title"]),
                    "abstract_preview": str(r["abstract_md"])[:350],
                    "read_depth": str(r["read_depth"]),
                    "support_scope": str(r["support_scope"]),
                    "is_unverified_external": bool(r["is_unverified_external"]),
                }
            )

    # 右翼内藏 L3 / L2
    if scope_u in ("INTERNAL_L3", "INTERNAL_L2", "ALL"):
        if tier == "TIER_0":
            if scope_u in ("INTERNAL_L3", "INTERNAL_L2"):
                raise FailClosedError(ERR_LOCKED, "0-37% 净室独思期物理锁定内藏 L3/L2，完成 37% 伴随元反思后立即可读")
            warnings.append("当前处于 0-37% 独思净室期（TIER_0），本次仅返回左翼外藏 [R###]；完成 37% 元反思后将解锁全馆 L3/L2。")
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
                    ORDER BY c.is_marginal, COALESCE(c.significance_score, 5) DESC,
                             COALESCE(c.overall_score, 5.0) DESC, c.created_at DESC, c.entry_id
                    """,
                    (*ltypes, question_id, question_id, *((fts_q,) if fts_q else ())),
                ).fetchall()
                for r in rows:
                    if str(r["ledger_type"]) == "L3_VERIFIED" and not allow_all_l3:
                        # 负向反例/障碍证明对 TIER_1/TIER_2_SYN 属于排雷资产仍可读，正向 L3 严格按学派树白名单过滤
                        is_pos = str(r["l3_entry_kind"] or "POS_THEOREM") == "POS_THEOREM"
                        if is_pos and str(r["author_family_id"] or "") not in (allowed_l3_fams or set()):
                            continue
                    cards.append(
                        {
                            "entry_id": str(r["entry_id"]),
                            "wing": str(r["ledger_type"]),
                            "question_id": str(r["question_id"]),
                            "l3_entry_kind": r["l3_entry_kind"],
                            "goal_coverage": r["goal_coverage"],
                            "publish_tier": r["publish_tier"],
                            "verified_spec_revision": int(r["verified_spec_revision"] or 0),
                            "l2_category": r["l2_category"],
                            "title": str(r["title"]),
                            "abstract_preview": str(r["abstract_md"])[:350],
                            "scope_md": r["scope_md"],
                            "author_node_id": r["author_node_id"],
                            "author_branch_id": r["author_branch_id"],
                            "author_family_id": r["author_family_id"],
                            "has_capsule": bool(str(r["capsule_dir_abs_path"] or "").strip()) if "capsule_dir_abs_path" in r.keys() else False,
                            "rigor_score": r["rigor_score"],
                            "novelty_score": r["novelty_score"],
                            "significance_score": r["significance_score"],
                            "overall_score": r["overall_score"],
                            "is_marginal": bool(r["is_marginal"]),
                            "tags": json.loads(r["tags_json"]),
                            "cited_entries": json.loads(r["cited_entries_json"]),
                        }
                    )

    return build_tool_receipt(
        conn=conn,
        tool_name="query_library_catalog",
        question_id=question_id,
        node_id=node_id or None,
        warnings=warnings,
        next_step_guidance=f"共检索到 {len(cards)} 张目录卡（层级 {tier}）；选定高相关条目调 get_library_entry 拉取正文或胶囊附件。",
        data={"unlocked": tier != "TIER_0", "access_tier": tier, "cards": cards},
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
    """三级详卡按 ID 拉取全文与胶囊附件清单，支持单读附件与只读挂载至 `.greatwall_library/`（写 MOUNTED_CAPSULE 边）。"""
    _ = workspace_root
    enforce_role_tool_permission(
        conn,
        caller_role,
        "get_library_entry",
        session_id=session_id,
        node_id=node_id or None,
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

    ext = conn.execute("SELECT * FROM external_literature_cards WHERE ref_id = ?", (entry_id,)).fetchone()
    if ext is not None:
        with rw_immediate_tx(conn):
            record_fact_edge(
                conn,
                source_id=fact_source,
                target_id=entry_id,
                edge_type="READ",
                session_id=session_id,
                metadata={"role": caller_role, "conference_id": conference_id, "review_id": review_id},
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(ext["question_id"]),
            node_id=node_id or None,
            next_step_guidance=f"已拉取外藏参考卡 {entry_id}（未复验外部摘要，须在推导/计算中自行核验适用前提）。",
            data={"wing": "EXTERNAL_R", "access_tier": tier, "entry": dict(ext)},
        )

    led = conn.execute("SELECT * FROM internal_research_ledger WHERE entry_id = ?", (entry_id,)).fetchone()
    if led is not None:
        if tier == "TIER_0":
            raise FailClosedError(ERR_LOCKED, f"0-37% 独思期（TIER_0）物理锁定内藏条目 {entry_id!r}，完成 37% 反思后开放")
        if str(led["ledger_type"]) == "L3_VERIFIED" and not access["allow_all_l3"]:
            is_pos = str(led["l3_entry_kind"] or "POS_THEOREM") == "POS_THEOREM"
            allowed_fams = access["allowed_l3_family_ids"] or set()
            if is_pos and str(led["author_family_id"] or "") not in allowed_fams:
                raise FailClosedError(
                    ERR_LOCKED,
                    f"查馆隔离拦截（{tier}）：条目 {entry_id!r} 隶属他树 {led['author_family_id']!r}，当前仅允许读取 {sorted(allowed_fams)} 的正向 L3 胶囊与全院 L2 避坑记录！",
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
            mount_data = mount_capsule_to_worktree(capsule_dir, str(node["worktree_abs_path"]), str(entry_id))

        with rw_immediate_tx(conn):
            record_fact_edge(
                conn,
                source_id=fact_source,
                target_id=entry_id,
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
                    target_id=entry_id,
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
        guidance = f"已拉取内藏 {led['ledger_type']} 条目 {entry_id}（层级 {tier}）"
        if attachment_data is not None:
            guidance += f" 及附件 `{attachment_data['attachment_rel_path']}`"
        if mount_data is not None:
            guidance += f"，并只读挂载整颗胶囊至 `{mount_data['mounted_rel_dir']}`（已写 MOUNTED_CAPSULE 边，投稿时将自动并入引用审计集）"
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
                "observations": observations,
                "capsule_manifest": capsule_manifest,
                "attachment": attachment_data,
                "mounted_capsule": mount_data,
            },
        )

    raise FailClosedError(ERR_NOT_FOUND, f"图书馆条目 {entry_id!r} 不存在")


def tool_request_literature_survey(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    node_id: str,
    question_id: str,
    topic_query: str,
    reason: str,
) -> dict[str, Any]:
    """委托对外采编员 external_surveyor 检索外部文献/标准定理卡。"""
    enforce_role_tool_permission(conn, caller_role, "request_literature_survey", session_id=session_id, node_id=node_id)
    if not str(topic_query or "").strip() or not str(reason or "").strip():
        raise FailClosedError(ERR_INVALID_INPUT, "topic_query 与 reason 均不能为空")
    req_id = next_prefixed_id(conn, "survey_requests", "req_id", "sreq_")
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conn.execute(
            """
            INSERT INTO survey_requests(req_id, question_id, node_id, topic_query, reason, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'PENDING', ?, ?)
            """,
            (req_id, question_id, node_id, topic_query.strip(), reason.strip(), now, now),
        )
    return build_tool_receipt(
        conn=conn,
        tool_name="request_literature_survey",
        question_id=question_id,
        node_id=node_id,
        next_step_guidance=f"脱敏查新请求 {req_id} 已入队，后台 external_surveyor 完成后将入库 [R###]。",
        data={"req_id": req_id, "status": "PENDING"},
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
) -> dict[str, Any]:
    """v0.3.3：从 0% 起全开翻阅本学派谱系树完整拓扑（含在途占坑、树内融合边、剪枝标记）与全树共享死胡同（物理硬锁 family_id）。"""
    enforce_role_tool_permission(conn, caller_role, "read_lineage_graph", session_id=session_id, node_id=node_id)
    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")

    node_fam = str(node["family_id"] or "").strip()
    node_branch = str(node["branch_id"] or "").strip()
    req_fam = str(family_id or "").strip()
    req_branch = str(branch_id or "").strip()

    if req_fam and node_fam and req_fam != node_fam:
        raise FailClosedError(
            ERR_AUTH,
            f"学派树物理隔离拦截：节点 {node_id!r} 隶属学派树 {node_fam!r}，严禁跨树偷读 {req_fam!r}！",
        )
    if req_branch and not node_fam and req_branch != node_branch:
        raise FailClosedError(
            ERR_AUTH,
            f"门派物理隔离拦截：节点 {node_id!r} 隶属分支 {node_branch!r}，严禁跨分支偷读 {req_branch!r}！",
        )
    eff_fam = node_fam or req_fam

    view_l = str(view or "tree").strip().lower()
    if view_l not in ("tree", "nodes", "dead_ends"):
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 view={view!r}，仅允许 'tree' | 'nodes' | 'dead_ends'")

    if view_l == "dead_ends":
        if eff_fam:
            de_rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM lineage_dead_ends
                    WHERE family_id = ? OR (COALESCE(family_id, '') = '' AND branch_id = ?)
                    ORDER BY created_at ASC
                    """,
                    (eff_fam, node_branch),
                ).fetchall()
            ]
        else:
            de_rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM lineage_dead_ends WHERE branch_id = ? ORDER BY created_at ASC",
                    (node_branch,),
                ).fetchall()
            ]
        return build_tool_receipt(
            conn=conn,
            tool_name="read_lineage_graph",
            question_id=str(node["question_id"]),
            node_id=node_id,
            next_step_guidance=f"已拉取本学派树 {eff_fam or node_branch} 全树共享的 {len(de_rows)} 条历史死胡同记录。",
            data={"view": "dead_ends", "family_id": eff_fam, "branch_id": node_branch, "dead_ends": de_rows},
        )

    if target_node_id:
        tgt = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (target_node_id,)).fetchone()
        if tgt is None:
            raise FailClosedError(ERR_NOT_FOUND, f"目标谱系节点 {target_node_id!r} 不存在")
        if eff_fam:
            if str(tgt["family_id"] or "") != eff_fam:
                raise FailClosedError(ERR_AUTH, f"学派树物理隔离拦截：目标节点 {target_node_id!r} 不属于本树 {eff_fam!r}")
        elif str(tgt["branch_id"]) != node_branch:
            raise FailClosedError(ERR_AUTH, f"门派物理隔离拦截：目标节点 {target_node_id!r} 不属于本分支 {node_branch!r}")
        return build_tool_receipt(
            conn=conn,
            tool_name="read_lineage_graph",
            question_id=str(node["question_id"]),
            node_id=node_id,
            next_step_guidance=f"已读取本树节点 {target_node_id} 完整记录。",
            data={"view": view_l, "family_id": eff_fam, "node": dict(tgt)},
        )

    if eff_fam:
        nodes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT node_id, branch_id, parent_node_id, generation, node_status, control_state,
                       evidence_grade, mechanism_summary, active_claim_md, intra_merge_node_ids_json,
                       is_pruned, column_a_facts_md, will_md, created_at
                FROM lineage_nodes
                WHERE family_id = ?
                ORDER BY generation ASC, created_at ASC
                """,
                (eff_fam,),
            ).fetchall()
        ]
        fam_row = conn.execute("SELECT * FROM method_families WHERE family_id = ?", (eff_fam,)).fetchone()
        open_leads = [
            dict(r)
            for r in conn.execute(
                """
                SELECT lead_id, lead_kind, anchor_node_id, secondary_node_ids_json, target_review_id,
                       goal_md, priority, status, claimed_by_node_id, created_at
                FROM tree_frontier_leads
                WHERE family_id = ? AND status IN ('OPEN', 'CLAIMED')
                ORDER BY priority DESC, created_at ASC
                """,
                (eff_fam,),
            ).fetchall()
        ]
        node_ids = [str(n["node_id"]) for n in nodes]
        intra_edges: list[dict[str, Any]] = []
        if node_ids:
            ph = ",".join("?" for _ in node_ids)
            intra_edges = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT edge_id, source_id, target_id, edge_type, metadata_json, created_at
                    FROM epistemic_edges
                    WHERE edge_type = 'INTRA_TREE_MERGE' AND source_id IN ({ph})
                    """,
                    tuple(node_ids),
                ).fetchall()
            ]
    else:
        nodes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT node_id, branch_id, parent_node_id, generation, node_status, control_state,
                       evidence_grade, mechanism_summary, active_claim_md, intra_merge_node_ids_json,
                       is_pruned, column_a_facts_md, will_md, created_at
                FROM lineage_nodes
                WHERE branch_id = ?
                ORDER BY generation ASC, created_at ASC
                """,
                (node_branch,),
            ).fetchall()
        ]
        fam_row = None
        open_leads = []
        intra_edges = []

    sibling_claims = [
        {
            "node_id": str(n["node_id"]),
            "parent_node_id": n["parent_node_id"],
            "active_claim_md": str(n.get("active_claim_md") or ""),
        }
        for n in nodes
        if str(n["node_status"]) in ("EXPLORING", "ACTIVE_REVISING") and str(n["node_id"]) != str(node_id)
    ]

    return build_tool_receipt(
        conn=conn,
        tool_name="read_lineage_graph",
        question_id=str(node["question_id"]),
        node_id=node_id,
        next_step_guidance=f"已读取本学派树 {eff_fam or node_branch} 共 {len(nodes)} 个节点（在途兄弟铲子 {len(sibling_claims)} 把，待挖前沿 {len(open_leads)} 项）。",
        data={
            "view": view_l,
            "family_id": eff_fam,
            "branch_id": node_branch,
            "family_meta": dict(fam_row) if fam_row else None,
            "nodes": nodes,
            "sibling_active_claims": sibling_claims,
            "frontier_leads": open_leads,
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
