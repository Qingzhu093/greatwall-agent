"""GreatWall v0.4 lineage_companion（一对一分身伴随助手）阶段工具。

v0.4 纯净净室要点：
- 彻底废除五段式开局八股看板与自适应禁区黑名单；
- `save_spawn_guidance` 只写 `spawn_guidance_md` + `active_claim_md`（置顶公理已于 v0.4.3-alpha.5 彻底移除，旧入参静默兼容）；
- PRE_SPAWN 返回本树多叉演化树图、父节点微仓库 About/Topics/README 与未消费审稿反馈；
- REFLECT_37 从 `meta_reflection_categories.yaml` 随机抽 2 道不同维度外部专家镜头；
- HANDOFF_SEAL 返回探索者亲笔总结与正式观测；CONFERENCE_PARTICIPANT 返回参会微仓库三卡。
"""

from __future__ import annotations

import json
import random
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.lineage_repo_view import fetch_ancestor_revision_hints, render_family_tree_markdown
from .control_plane.workspace_sync import summarize_worktree_inventory
from .tools_companion_context_helpers import (
    build_companion_conference_payload as _conference_payload,
    unconsumed_review_feedback as _unconsumed_review_feedback,
)
from .db.enums import ALLOWED_HOLIDAY_OUTCOMES, ALLOWED_TREE_NEXT_ACTIONS  # noqa: F401
from .db_schema import (
    ALLOWED_COMPANION_MODES,
    ALLOWED_VERDICT_3STATE,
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
    load_meta_reflection_categories,
    load_runtime_config,
    load_subproblem_constitution,
    resolve_effective_context_window,
)

_ACTIVE_CONF_STATUSES = (
    "ROUND_1_OPEN_POSTS",
    "FREE_DISCUSSION",
    "ROUND_2_PEER_REPLIES",
    "CHAIR_MODERATION",
    "FOLLOWUP_DEBATE",
    "PORTFOLIO_DISCUSSION",
    "PORTFOLIO_MODERATION",
    "PORTFOLIO_FOLLOWUP",
    "ROUND_1_CRITIQUE",
    "ROUND_2_REBUTTAL",
    "SURVEY_REFRESHING",
)
# v0.4.2-alpha.2 封堵暗道 2：普通主线 PRE_SPAWN 物理剔除 CLOSED_REVISE / CLOSED_LOW_VALUE，严禁退修/低价值评价倒灌主线！
_FEEDBACK_REVIEW_STATUSES = (
    "CLOSED_REFUTED",
    "CLOSED_DUPLICATE",
    "CLOSED_TREE_VERIFIED",
)


def _is_noop_ambiguous_alert(text: str) -> bool:
    s = str(text or "").strip().lower()
    if len(s) < 5:
        return True
    s_norm = "".join(ch for ch in s if ch not in " \t\r\n，。、：:；;（）()[]【】-—_")
    noop_prefixes = ("无歧义", "无新歧义", "无题面歧义", "未发现歧义", "暂无歧义", "无须告警", "无需告警", "无告警", "none", "null", "n/a", "na", "noambigu")
    return any(s_norm.startswith(p) for p in noop_prefixes)


def _record_ambiguous_spec_alert(
    conn: sqlite3.Connection,
    *,
    question_id: str,
    source_label: str,
    alert_md: str,
    now: str,
) -> str | None:
    clean = str(alert_md or "").strip()
    if _is_noop_ambiguous_alert(clean):
        return None
    aid = f"ca_{uuid.uuid4().hex[:10]}"
    conn.execute(
        """
        INSERT INTO compliance_alerts(alert_id, stage, status, blocking_questions_json, notes, created_at)
        VALUES (?, 'AMBIGUOUS_SPEC_ALERT', 'ALERT_AMBIGUOUS_SPEC', ?, ?, ?)
        """,
        (aid, json.dumps([question_id], ensure_ascii=False), f"[{source_label}] {clean[:2000]}", now),
    )
    enqueue_runtime_effect(
        conn,
        effect_key=f"ambig_alert:{aid}",
        kind="NOTIFY_CHIEF",
        target_type="PROJECT",
        target_id="gw-chief",
        payload={
            "event_type": "AMBIGUOUS_SPEC_ALERT",
            "alert_id": aid,
            "question_id": question_id,
            "source": source_label,
            "notes": clean[:1000],
        },
    )
    return aid


def _loads_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def tool_get_companion_context(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    branch_id: str,
    node_id: str,
    mode: str,
) -> dict[str, Any]:
    """按阶段严格隔离返回伴随上下文：PRE_SPAWN / REFLECT_37 / HANDOFF_SEAL / CRASH_RECOVERY / CONFERENCE_PARTICIPANT。"""
    enforce_role_tool_permission(conn, caller_role, "get_companion_context", session_id=session_id, node_id=node_id)
    mode_u = str(mode or "").strip().upper()
    if mode_u not in ALLOWED_COMPANION_MODES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法伴随模式 {mode!r}，仅限 {sorted(ALLOWED_COMPANION_MODES)}")

    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")
    if str(node["branch_id"]) != str(branch_id):
        raise FailClosedError(ERR_AUTH, f"节点 {node_id!r} 不属于分支 {branch_id!r}")

    qid = str(node["question_id"])
    fid = str(node["family_id"] or "")

    if mode_u == "CONFERENCE_PARTICIPANT":
        if not str(node["briefing_sealed_at"] or "").strip():
            raise FailClosedError(ERR_LOCKED, f"节点 {node_id!r} 尚未完成封存，禁止进入研讨会参会态")
        node_dead_ends = [
            {
                "category": str(r["category"]),
                "scope_condition_md": str(r["scope_condition_md"] or "")[:240],
                "failure_mechanism_md": str(r["failure_mechanism_md"] or "")[:240],
            }
            for r in conn.execute(
                "SELECT category, scope_condition_md, failure_mechanism_md FROM lineage_dead_ends WHERE node_id = ? ORDER BY created_at DESC LIMIT 8",
                (node_id,),
            ).fetchall()
        ]
        node_leads = [
            {
                "lead_id": str(r["lead_id"]),
                "lead_kind": str(r["lead_kind"]),
                "priority": int(r["priority"] or 0),
                "status": str(r["status"]),
                "goal_md": str(r["goal_md"] or "")[:300],
            }
            for r in conn.execute(
                "SELECT lead_id, lead_kind, priority, status, goal_md FROM tree_frontier_leads WHERE source_node_id = ? ORDER BY priority DESC LIMIT 5",
                (node_id,),
            ).fetchall()
        ]
        reflections_brief = [
            {
                "verdict_3state": r.get("verdict_3state"),
                "diagnosis_summary_md": str(r.get("diagnosis_summary_md") or "")[:360],
            }
            for r in _loads_list(node["reflections_json"])[-2:]
            if isinstance(r, dict)
        ]
        try:
            holiday_bet_obj = json.loads(node["holiday_bet_json"] or "{}")
        except Exception:
            holiday_bet_obj = {}
        constitution = load_subproblem_constitution(conn, qid)
        return build_tool_receipt(
            conn=conn,
            tool_name="get_companion_context",
            question_id=qid,
            node_id=node_id,
            next_step_guidance=(
                "你当前处于双大区研讨会参会态（TIER_CONF，只读工作区，全院跨树只读）："
                "可随时调用 pull_lineage(mode='tree'|'readme'|'checkout') 或 get_library_entry 落盘只读副本并用原生 read/glob/grep 核真，"
                "按 section 调用 read_conference_posts 精读他人帖文，再调用 submit_conference_statement 发言。"
            ),
            data={
                "mode": "CONFERENCE_PARTICIPANT",
                "node_id": node_id,
                "branch_id": branch_id,
                "family_id": fid,
                "question_id": qid,
                "question_goal_md": constitution["question_goal_md"],
                "latest_ruling_summary_md": constitution["latest_ruling_summary_md"],
                "branch_kind": str(node["branch_kind"] or "PURE"),
                "is_human_reserve": bool(int(node["is_human_reserve"] or 0)) if "is_human_reserve" in node.keys() else False,
                "about_md": str(node["about_md"] or ""),
                "topics": _loads_list(node["topics_json"]),
                "headline_summary": str(node["headline_summary"] or ""),
                "readme_md": str(node["readme_md"] or "")[:3000],
                "tree_verified": bool(int(node["tree_verified"] or 0)),
                "holiday_bet": holiday_bet_obj if isinstance(holiday_bet_obj, dict) else {},
                "reflections_brief": reflections_brief,
                "node_dead_ends": node_dead_ends,
                "proposed_frontier_leads": node_leads,
                "active_conference": _conference_payload(conn, qid, viewer_node_id=node_id),
            },
        )

    parent_node = (
        conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node["parent_node_id"],)).fetchone()
        if node["parent_node_id"]
        else None
    )

    if mode_u == "PRE_SPAWN":
        return _build_pre_spawn_context(conn, node=node, parent_node=parent_node, branch_id=branch_id, node_id=node_id, qid=qid, fid=fid)

    if mode_u == "REFLECT_37":
        return _build_reflect_37_context(conn, node=node, branch_id=branch_id, node_id=node_id, qid=qid, fid=fid)

    return _build_handoff_context(conn, node=node, mode_u=mode_u, node_id=node_id, qid=qid, fid=fid, branch_id=branch_id)


def _build_pre_spawn_context(
    conn: sqlite3.Connection,
    *,
    node: sqlite3.Row,
    parent_node: sqlite3.Row | None,
    branch_id: str,
    node_id: str,
    qid: str,
    fid: str,
) -> dict[str, Any]:
    active_instruments = [
        {
            "instrument_id": str(r["instrument_id"]),
            "version": int(r["version"]),
            "question_id": str(r["question_id"]),
            "instrument_role": str(r["instrument_role"]),
            "artifact_schema": str(r["artifact_schema"] or "python_run"),
            "purpose_one_liner": str(r["purpose_one_liner"] or "")[:140],
            "health_status": str(r["health_status"]),
            "manual_entry_id": f"INST:{r['instrument_id']}",
        }
        for r in conn.execute(
            """
            SELECT instrument_id, version, question_id, instrument_role, artifact_schema,
                   purpose_one_liner, health_status
            FROM instruments
            WHERE is_active = 1 AND health_status = 'HEALTHY' AND (question_id = ? OR question_id = 'ALL')
            ORDER BY instrument_id, version
            """,
            (qid,),
        ).fetchall()
    ]

    wt_path = Path(str(node["worktree_abs_path"]))
    donor_mounts = _list_subdirs(wt_path / ".greatwall_donors")
    library_mounts = _list_subdirs(wt_path / ".greatwall_library")

    fam_row = conn.execute("SELECT * FROM method_families WHERE family_id = ?", (fid,)).fetchone() if fid else None
    tree_mandate_md = str(fam_row["latest_tree_mandate_md"] or "") if fam_row else ""
    lineage_tree = (
        render_family_tree_markdown(conn, family_id=fid, focus_node_id=node_id)["tree_markdown"] if fid else ""
    )

    claimed_lead = conn.execute(
        "SELECT * FROM tree_frontier_leads WHERE claimed_by_node_id = ? ORDER BY updated_at DESC LIMIT 1",
        (node_id,),
    ).fetchone()

    # 构建结构化 merge_donors（供 INTRA_MERGE 与 SYNTHESIS_MERGE 的全新伴随在 PRE_SPAWN 平等浏览与自主预 Clone）
    merge_donor_ids: list[str] = []
    if fam_row is not None and "donor_node_ids_json" in fam_row.keys():
        merge_donor_ids.extend(str(x).strip() for x in _loads_list(fam_row["donor_node_ids_json"]) if str(x).strip())
    if "intra_merge_node_ids_json" in node.keys():
        intra_ids = [str(x).strip() for x in _loads_list(node["intra_merge_node_ids_json"]) if str(x).strip()]
        if intra_ids:
            if parent_node is not None:
                merge_donor_ids.append(str(parent_node["node_id"]))
            merge_donor_ids.extend(intra_ids)
    if node["secondary_donor_node_id"]:
        if parent_node is not None:
            merge_donor_ids.append(str(parent_node["node_id"]))
        merge_donor_ids.append(str(node["secondary_donor_node_id"]))
    merge_donor_ids = list(dict.fromkeys(x for x in merge_donor_ids if x and x != node_id))

    merge_donors: list[dict[str, Any]] = []
    for did in merge_donor_ids:
        drow = conn.execute(
            "SELECT node_id, family_id, about_md, topics_json, packages_json, readme_md FROM lineage_nodes WHERE node_id = ?",
            (did,),
        ).fetchone()
        if drow is None:
            continue
        dfam = str(drow["family_id"] or "")
        donor_l3s = [
            {"entry_id": str(r["entry_id"]), "title": str(r["title"])[:80]}
            for r in conn.execute(
                """
                SELECT entry_id, title FROM internal_research_ledger
                WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1 AND author_family_id = ?
                  AND COALESCE(entry_tier, 'CORE') = 'CORE' AND superseded_by_entry_id IS NULL
                ORDER BY created_at DESC LIMIT 4
                """,
                (dfam,),
            ).fetchall()
        ]
        merge_donors.append(
            {
                "node_id": str(drow["node_id"]),
                "family_id": dfam,
                "about_md": str(drow["about_md"] or ""),
                "topics": _loads_list(drow["topics_json"]),
                "packages": _loads_list(drow["packages_json"]),
                "family_core_l3": donor_l3s,
                "readme_excerpt": str(drow["readme_md"] or "")[:1800],
            }
        )
    sibling_claims = (
        [
            {
                "node_id": str(r["node_id"]),
                "parent_node_id": r["parent_node_id"],
                "active_claim_md": str(r["active_claim_md"] or ""),
            }
            for r in conn.execute(
                """
                SELECT node_id, parent_node_id, active_claim_md
                FROM lineage_nodes
                WHERE family_id = ? AND node_id != ? AND node_status IN ('EXPLORING', 'ACTIVE_REVISING')
                """,
                (fid, node_id),
            ).fetchall()
        ]
        if fid
        else []
    )

    wave = conn.execute(
        """
        SELECT conference_id, wave_no, peer_takeaways_json, communique_json
        FROM wave_conferences
        WHERE question_id = ? AND status = 'COMPLETED'
        ORDER BY wave_no DESC LIMIT 1
        """,
        (qid,),
    ).fetchone()
    wave_takeaways = None
    if wave is not None:
        packed = json.loads(wave["peer_takeaways_json"] or "{}")
        comm_obj = json.loads(wave["communique_json"] or "{}")
        node_tks = comm_obj.get("node_takeaways") if isinstance(comm_obj.get("node_takeaways"), dict) else {}
        fam_checkouts = comm_obj.get("family_checkout_notes") if isinstance(comm_obj.get("family_checkout_notes"), dict) else {}
        parent_nid = str(parent_node["node_id"]) if parent_node is not None else ""
        fam_notes = list(fam_checkouts.get(fid, [])) if fid else []
        # 若本树为新立跨树合体树，尚无同名结账手记，自动回捞双亲学派的结账手记，杜绝合体 G1 传承断层
        if not fam_notes and fam_row is not None and "donor_family_ids_json" in fam_row.keys():
            for dfid in _loads_list(fam_row["donor_family_ids_json"]):
                fam_notes.extend(fam_checkouts.get(str(dfid).strip(), []))
        from .control_plane.wave_poster_state import project_wave_checkout_notes_to_worktree

        light_notes, checkout_notes_rel = project_wave_checkout_notes_to_worktree(
            wt_path, wave_no=int(wave["wave_no"]), family_id=fid, fam_notes=fam_notes
        )
        wave_takeaways = {
            "conference_id": str(wave["conference_id"]),
            "wave_no": int(wave["wave_no"]),
            "tree_mandate_md": tree_mandate_md,
            "checkout_notes_rel_path": checkout_notes_rel,
            "family_checkout_notes": light_notes,
            "node_takeaway": node_tks.get(parent_nid) or packed.get(parent_nid) or packed.get(branch_id, []),
        }

    constitution = load_subproblem_constitution(conn, qid)
    return build_tool_receipt(
        conn=conn,
        tool_name="get_companion_context",
        question_id=qid,
        node_id=node_id,
        next_step_guidance=(
            "请核对本树演化树图（lineage_tree）、父代微仓库（latest_parent_handoff）、供体列表（merge_donors，如有）、"
            "同树兄弟占坑与最新委任状：按需调用 pull_lineage(mode='checkout', target_node_id=...)（跨树合体可并用 get_library_entry 拉双亲 CORE L3）"
            "将合适微仓库提前 Clone 到工作台本地可写目录（初代种子或 clean_slate 推倒重来时保持桌面留白），"
            "最后调 save_spawn_guidance（focus_guidance_md 倡导 <=600 字：点明核心科学问题、学派边界与已预备克隆路径）。"
        ),
        data={
            "mode": "PRE_SPAWN",
            "node_id": node_id,
            "branch_id": branch_id,
            "family_id": fid,
            "question_id": qid,
            "question_goal_md": constitution["question_goal_md"],
            "latest_ruling_summary_md": constitution["latest_ruling_summary_md"],
            "generation": int(node["generation"]),
            "branch_kind": str(node["branch_kind"] or "PURE"),
            "node_status": str(node["node_status"]),
            "active_spec_revision": int(node["spec_revision"] or 0),
            "tree_mandate_md": tree_mandate_md,
            "lineage_tree": lineage_tree,
            "claimed_lead": dict(claimed_lead) if claimed_lead else None,
            "active_claim_md": str(node["active_claim_md"] or ""),
            "sibling_active_claims": sibling_claims,
            "merge_donors": merge_donors,
            "donor_mount_dirs": donor_mounts,
            "library_mount_dirs": library_mounts,
            "latest_wave_takeaways": wave_takeaways,
            "pending_review_feedback": _unconsumed_review_feedback(
                conn, question_id=qid, family_id=fid, node_id=node_id
            ),
            "active_instruments": active_instruments,
            "latest_parent_handoff": (
                {
                    "node_id": str(parent_node["node_id"]),
                    "about_md": str(parent_node["about_md"] or ""),
                    "topics": _loads_list(parent_node["topics_json"]),
                    "readme_md": str(parent_node["readme_md"] or ""),
                    "headline_summary": str(parent_node["headline_summary"] or ""),
                    "tree_verified": bool(int(parent_node["tree_verified"] or 0)),
                    "evidence_grade": str(parent_node["evidence_grade"]),
                    "packages": _loads_list(parent_node["packages_json"]),
                }
                if (parent_node is not None and len(merge_donors) < 2)
                else None
            ),
            "active_revision_requests": _loads_list(node["last_revision_requests_json"]),
            "ancestor_revision_hints": fetch_ancestor_revision_hints(conn, node["parent_node_id"]),
            "retained_snapshot_abs_path": node["retained_snapshot_abs_path"],
        },
    )


def _parent_snapshot_of(conn: sqlite3.Connection, node: sqlite3.Row) -> str | None:
    pid = str(node["parent_node_id"] or "").strip()
    if not pid:
        return None
    row = conn.execute("SELECT retained_snapshot_abs_path FROM lineage_nodes WHERE node_id = ?", (pid,)).fetchone()
    return str(row["retained_snapshot_abs_path"] or "").strip() or None if row else None


def _build_reflect_37_context(
    conn: sqlite3.Connection,
    *,
    node: sqlite3.Row,
    branch_id: str,
    node_id: str,
    qid: str,
    fid: str,
) -> dict[str, Any]:
    cfg = load_runtime_config()
    win = resolve_effective_context_window(conn, node_window=node["effective_context_window"], cfg=cfg)
    reflect_pct = float(cfg.get("context_reflect_hint_pct", 0.37))
    cur_tokens = int(node["pressure_tokens"] or 0)
    if cur_tokens / float(win) < reflect_pct:
        raise FailClosedError(
            ERR_LOCKED,
            f"当前上下文水位 {cur_tokens}/{win} ({cur_tokens / win:.1%}) 未达到 {reflect_pct:.0%} 阈值，严禁提前拉取 REFLECT_37 专属馆藏目录与死胡同摘要！",
        )

    dead_ends_summary = [
        {
            "dead_end_id": str(r["dead_end_id"]),
            "category": str(r["category"]),
            "topics": _loads_list(r["topics_json"]),
            "scope_condition_md": str(r["scope_condition_md"])[:160],
            "failure_mechanism_md": str(r["failure_mechanism_md"])[:180],
        }
        for r in conn.execute(
            """
            SELECT dead_end_id, category, topics_json, scope_condition_md, failure_mechanism_md
            FROM lineage_dead_ends
            WHERE (? != '' AND family_id = ?) OR branch_id = ?
            ORDER BY created_at DESC LIMIT 8
            """,
            (fid, fid, branch_id),
        ).fetchall()
    ]
    obs_rows = [
        {
            "obs_id": str(r["obs_id"]),
            "instrument_id": str(r["instrument_id"]),
            "instrument_version": int(r["instrument_version"]),
            "obs_status": str(r["obs_status"]),
            "tracks": json.loads(r["tracks_json"] or "{}"),
        }
        for r in conn.execute(
            "SELECT obs_id, instrument_id, instrument_version, obs_status, tracks_json FROM observations WHERE node_id = ? ORDER BY created_at ASC",
            (node_id,),
        ).fetchall()
    ]

    categories = load_meta_reflection_categories()
    sampled_keys = _resolve_node_sampled_reflection_categories(node, categories)
    sampled = [{"category": k, "lens_md": categories[k]} for k in sampled_keys]

    fam_row_37 = conn.execute(
        "SELECT mechanism_signature, orthogonal_contrast FROM method_families WHERE family_id = ?",
        (fid,),
    ).fetchone() if fid else None
    fam_sig_37 = str(fam_row_37["mechanism_signature"] or "").strip() if fam_row_37 else ""
    fam_contrast_37 = str(fam_row_37["orthogonal_contrast"] or "").strip() if fam_row_37 else ""

    constitution = load_subproblem_constitution(conn, qid)
    return build_tool_receipt(
        conn=conn,
        tool_name="get_companion_context",
        question_id=qid,
        node_id=node_id,
        next_step_guidance=(
            "【37% 科研导师同行研讨】结合工作台增量清单与探索者 0%–37% 轨迹（.greatwall_trace/INDEX.md + trace.md），"
            "兼顾本节点固定抽中的 2 个深度反思视角（sampled_expert_lenses），以温和严谨的资深博导口吻和探索者开展 1–2 轮（至多 3 轮）对话，"
            "帮其跳出盲区、检验深层隐含假设；待达成清晰认知后调用 record_reflection_and_unlock_pull 落库并立即解锁 37%+ 全馆查阅"
            "（本次抽中的 2 维已由内核自动固化绑定，无需另行挑选类别）。"
        ),
        data={
            "mode": "REFLECT_37",
            "node_id": node_id,
            "branch_id": branch_id,
            "family_id": fid,
            "family_mechanism_signature": fam_sig_37,
            "family_orthogonal_contrast": fam_contrast_37,
            "question_id": qid,
            "question_goal_md": constitution["question_goal_md"],
            "latest_ruling_summary_md": constitution["latest_ruling_summary_md"],
            "pressure_tokens": int(node["pressure_tokens"] or 0),
            "worktree_inventory": summarize_worktree_inventory(
                str(node["worktree_abs_path"]),
                parent_snapshot_abs_path=_parent_snapshot_of(conn, node),
            ),
            "observations": obs_rows,
            "lineage_dead_ends_summary": dead_ends_summary,
            "sampled_expert_lenses": sampled,
            "sampled_category_keys": sampled_keys,
        },
    )


def _build_handoff_context(
    conn: sqlite3.Connection,
    *,
    node: sqlite3.Row,
    mode_u: str,
    node_id: str,
    qid: str,
    fid: str,
    branch_id: str,
) -> dict[str, Any]:
    obs_rows = [
        dict(r)
        for r in conn.execute(
            "SELECT obs_id, instrument_id, instrument_version, tier, obs_status, tracks_json, details_text, created_at FROM observations WHERE node_id = ? ORDER BY created_at ASC",
            (node_id,),
        ).fetchall()
    ]
    probes = [
        dict(r)
        for r in conn.execute(
            "SELECT probe_id, instrument_id, status, tracks_json, details_text, created_at FROM probe_diagnostic_logs WHERE node_id = ? ORDER BY created_at DESC LIMIT 15",
            (node_id,),
        ).fetchall()
    ]
    papers_root = Path(str(node["worktree_abs_path"])) / "papers"
    discovered_paper_dirs: list[str] = []
    if papers_root.is_dir():
        for d in sorted(papers_root.iterdir()):
            if d.is_dir() and (d / "paper.md").is_file():
                discovered_paper_dirs.append(f"papers/{d.name}")

    worktree_inventory = summarize_worktree_inventory(
        str(node["worktree_abs_path"]),
        parent_snapshot_abs_path=_parent_snapshot_of(conn, node),
    )

    claimed_lead = conn.execute(
        "SELECT target_review_id, revision_mode FROM tree_frontier_leads WHERE claimed_by_node_id = ? LIMIT 1",
        (node_id,),
    ).fetchone()
    target_rev_id = str(claimed_lead["target_review_id"] or "") if claimed_lead else ""
    rev_mode = str(node["revision_mode"] or (claimed_lead["revision_mode"] if claimed_lead else "") or "").strip().upper()
    constitution = load_subproblem_constitution(conn, qid)
    from .tools_companion_handoff_helpers import _VALID_FORMAL_OBSERVATIONS
    valid_formal_obs_ids = [
        str(r["obs_id"])
        for r in obs_rows
        if str(r.get("obs_status") or "").upper() in _VALID_FORMAL_OBSERVATIONS
    ]
    family_open_frontier_leads: list[dict[str, Any]] = []
    if fid:
        open_lead_rows = conn.execute(
            """
            SELECT lead_id, lead_kind, anchor_node_id, created_by_source, priority, goal_md
            FROM tree_frontier_leads
            WHERE family_id = ? AND status = 'OPEN' AND COALESCE(lead_kind, 'EXTEND') != 'REVISE_MANUSCRIPT'
            ORDER BY CASE WHEN created_by_source = 'companion' THEN MIN(100, MAX(1, priority)) ELSE priority END DESC,
                     created_at DESC
            LIMIT 10
            """,
            (fid,),
        ).fetchall()
        for lr in open_lead_rows:
            prio_val = int(lr["priority"] or 0)
            src_val = str(lr["created_by_source"] or "companion")
            item: dict[str, Any] = {
                "lead_id": str(lr["lead_id"]),
                "lead_kind": str(lr["lead_kind"]),
                "anchor_node_id": str(lr["anchor_node_id"] or "") or None,
                "created_by_source": src_val,
                "goal_md": " ".join(str(lr["goal_md"] or "").split())[:180],
            }
            if prio_val > 100:
                item["priority_label"] = _format_system_priority_label(src_val)
            else:
                item["priority"] = prio_val
            family_open_frontier_leads.append(item)
    return build_tool_receipt(
        conn=conn,
        tool_name="get_companion_context",
        question_id=qid,
        node_id=node_id,
        next_step_guidance=(
            "请先审阅内置的类 git status 分层清单 worktree_inventory（已自动折叠 inputs/.greatwall_donors/.greatwall_library/.greatwall_trace 与超 25 文件的大批量运行产物目录；"
            "仅需对核心源码子目录做定向 glob/read，严禁对根目录盲调无过滤的 glob('**/*')！），再对照探索者亲笔总结（explorer_summary_md）与有效观测白名单 valid_formal_obs_ids，"
            "以微仓库 Maintainer 身份在 curated_packages 中自主指定本节点要 Push 入库的文件/目录清单"
            "（不限目录与后缀，本次送审论文目录内核自动并入；大批量运行产物目录切勿整包填入，最多挑 1–2 个精炼汇总文件；纯理论无代码传 []），"
            "写齐 about_md（倡导 15–160 字）、topics（2–4 个具体标签）、readme_md（倡导 <=3000 字，末尾简列入库核心文件入口）、dead_ends、"
            "proposed_frontier_leads 与 manuscript_submissions（obs_ids 仅绑定 valid_formal_obs_ids 中的有效编号），调 submit_node_handoff 原子 Push 封存。"
        ),
        data={
            "mode": mode_u,
            "node_id": node_id,
            "holiday_bet": json.loads(node["holiday_bet_json"] or "{}"),
            "branch_id": branch_id,
            "question_id": qid,
            "question_goal_md": constitution["question_goal_md"],
            "latest_ruling_summary_md": constitution["latest_ruling_summary_md"],
            "family_id": fid,
            "is_revise_leaf": bool(int(node["is_revise_leaf"] or 0)),
            "revision_mode": rev_mode,
            "target_review_id": target_rev_id,
            "origin_research_node_id": str(node["origin_research_node_id"] or node_id),
            "worktree_abs_path": str(node["worktree_abs_path"]),
            "worktree_inventory": worktree_inventory,
            "discovered_paper_dirs": discovered_paper_dirs,
            "retained_snapshot_abs_path": node["retained_snapshot_abs_path"],
            "explorer_summary_md": str(node["explorer_summary_md"] or ""),
            "pending_handoff_mode": node["pending_handoff_mode"],
            "pending_handoff_reason": str(node["pending_handoff_reason"] or ""),
            "valid_formal_obs_ids": valid_formal_obs_ids,
            "family_open_frontier_leads": family_open_frontier_leads,
            "observations": obs_rows,
            "probe_diagnostic_logs": probes,
            "reflections": _loads_list(node["reflections_json"]),
        },
    )


def _format_system_priority_label(source: str) -> str:
    s = str(source or "").strip().lower()
    if s == "chief_human":
        return "系统置顶·人类注入"
    if s == "gap_fulfilled":
        return "系统置顶·悬赏唤醒"
    if s == "parse0_seed":
        return "系统置顶·初始种子"
    if s == "conference_communique":
        return "系统置顶·新树/合体首单"
    return "系统置顶"


def _list_subdirs(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir() if p.is_dir()) if root.is_dir() else []


def tool_save_spawn_guidance(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    branch_id: str,
    node_id: str,
    focus_guidance_md: str,
    active_claim_md: str = "",
    claimed_lead_id: str | None = None,
    pinned_axioms: list[str] | None = None,
) -> dict[str, Any]:
    """开局战略聚焦寄语：写入节点 spawn_guidance_md / active_claim_md（置顶公理旧入参静默忽略）。"""
    enforce_role_tool_permission(conn, caller_role, "save_spawn_guidance", session_id=session_id, node_id=node_id)
    node = conn.execute(
        "SELECT question_id, branch_id, family_id, briefing_sealed_at, active_claim_md, worktree_abs_path FROM lineage_nodes WHERE node_id = ?",
        (node_id,),
    ).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")
    if str(node["branch_id"]) != str(branch_id):
        raise FailClosedError(ERR_AUTH, f"节点 {node_id!r} 不属于分支 {branch_id!r}")
    if str(node["briefing_sealed_at"] or "").strip():
        raise FailClosedError(ERR_LOCKED, f"节点 {node_id!r} 已封存，严禁再写开局寄语")

    cfg = load_runtime_config()
    soft_chars = int(cfg.get("spawn_guidance_soft_chars", 600))
    hard_chars = int(cfg.get("spawn_guidance_hard_chars", cfg.get("max_spawn_guidance_chars", 2400)))
    guidance = str(focus_guidance_md or "").strip()
    if len(guidance) < 10:
        raise FailClosedError(ERR_INVALID_INPUT, f"focus_guidance_md 至少 10 字（倡导 <= {soft_chars} 字，实收 {len(guidance)} 字）")
    if len(guidance) > hard_chars:
        raise FailClosedError(ERR_INVALID_INPUT, f"focus_guidance_md 内容过长（倡导 <= {soft_chars} 字），请精简聚焦后重提交")

    eff_claim = (str(active_claim_md or "").strip() or str(node["active_claim_md"] or "").strip() or guidance)[:2000]
    _ = pinned_axioms  # v0.4.3-alpha.5 已彻底移除置顶公理概念，参数仅静默兼容旧调用
    now = utc_now_iso()
    claimed_lead_applied = False

    with rw_immediate_tx(conn):
        conn.execute(
            "UPDATE lineage_nodes SET spawn_guidance_md = ?, active_claim_md = ?, updated_at = ? WHERE node_id = ?",
            (guidance, eff_claim, now, node_id),
        )
        if claimed_lead_id and str(claimed_lead_id).strip():
            cur = conn.execute(
                """
                UPDATE tree_frontier_leads
                SET status = 'CLAIMED', claimed_by_node_id = ?, updated_at = ?
                WHERE lead_id = ? AND status = 'OPEN'
                """,
                (node_id, now, str(claimed_lead_id).strip()),
            )
            claimed_lead_applied = cur.rowcount > 0

    if str(node["worktree_abs_path"] or "").strip():
        from .control_plane.local_git_ops import refresh_local_git_base_commit
        refresh_local_git_base_commit(str(node["worktree_abs_path"]), message="pre-spawn base")

    return build_tool_receipt(
        conn=conn,
        tool_name="save_spawn_guidance",
        question_id=str(node["question_id"]),
        node_id=node_id,
        next_step_guidance=(
            f"开局聚焦寄语已落库（{len(guidance)} 字，占坑声明已公示），探索者现已就绪启动。"
        ),
        data={
            "node_id": node_id,
            "focus_guidance_chars": len(guidance),
            "active_claim_md": eff_claim[:400],
            "claimed_lead_id": str(claimed_lead_id or "") or None,
            "claimed_lead_applied": claimed_lead_applied,
        },
    )


def _resolve_node_sampled_reflection_categories(
    node: sqlite3.Row,
    categories: dict[str, str],
) -> list[str]:
    """解析本节点固定分配的 2 个 37% 反思维度：优先读取建节点时持久化的真随机抽签，老库/手工行按 node_id 确定性均匀兜底。"""
    keys = sorted(categories)
    if not keys:
        return []
    raw_stored = node["sampled_reflection_categories_json"] if "sampled_reflection_categories_json" in node.keys() else "[]"
    stored = [str(c) for c in _loads_list(raw_stored) if isinstance(c, str) and c in categories]
    dedup_stored = list(dict.fromkeys(stored))
    if len(dedup_stored) >= min(2, len(keys)):
        return dedup_stored[:2]
    import hashlib
    seed_int = int(hashlib.sha256(f"reflect37:{node['node_id']}".encode("utf-8")).hexdigest(), 16)
    return random.Random(seed_int).sample(keys, min(2, len(keys)))


def tool_record_reflection_and_unlock_pull(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    node_id: str,
    turns: list[dict[str, Any]],
    verdict_3state: str,
    selected_categories: list[str] | None = None,
    diagnosis_summary_md: str = "",
    recommended_entry_ids: list[str] | None = None,
) -> dict[str, Any]:
    """记录 37% 真实 P2P 苏格拉底问答、诊断结论与固定双维反思镜头，并置位 first_reflection_unlocked = 1。"""
    enforce_role_tool_permission(conn, caller_role, "record_reflection_and_unlock_pull", session_id=session_id, node_id=node_id)
    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")
    if str(node["briefing_sealed_at"] or "").strip():
        raise FailClosedError(ERR_LOCKED, f"节点 {node_id!r} 已封存，禁止补记元反思")

    cfg = load_runtime_config()
    window = resolve_effective_context_window(conn, node_window=node["effective_context_window"], cfg=cfg)
    reflect_pct = float(cfg.get("context_reflect_hint_pct", 0.37))
    pressure = int(node["pressure_tokens"] or 0)
    if pressure / float(max(1, window)) < reflect_pct:
        raise FailClosedError(
            ERR_LOCKED,
            f"当前上下文水位 {pressure}/{window} ({pressure / window:.1%}) 未达到 {reflect_pct:.0%} 反思阈值，严禁提前解锁馆藏！",
        )

    categories = load_meta_reflection_categories()
    effective_categories = _resolve_node_sampled_reflection_categories(node, categories)
    _ = selected_categories  # 2 维由内核按节点固定分配并自动落库，不再依赖伴随重填

    max_turns = max(3, int(cfg.get("reflection_max_turns", 3)))
    max_chars_turn = int(cfg.get("reflection_max_chars_per_turn", 4000))
    if not isinstance(turns, list) or len(turns) == 0 or len(turns) > max_turns:
        raise FailClosedError(ERR_INVALID_INPUT, f"turns 必须包含 1 到 {max_turns} 轮精简问答")
    for idx, t in enumerate(turns):
        if not isinstance(t, dict) or not str(t.get("question", "")).strip() or not str(t.get("answer", "")).strip():
            raise FailClosedError(ERR_INVALID_INPUT, f"turns[{idx}] 必须同时包含非空 question 与 answer")
        if len(str(t["question"]).strip()) > max_chars_turn or len(str(t["answer"]).strip()) > max_chars_turn:
            actual = max(len(str(t["question"]).strip()), len(str(t["answer"]).strip()))
            raise FailClosedError(ERR_INVALID_INPUT, f"第 {idx + 1} 轮当前 {actual} 字，上限 {max_chars_turn} 字，请精简后重交")

    verdict_u = str(verdict_3state or "").strip().upper()
    if verdict_u not in ALLOWED_VERDICT_3STATE:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 verdict_3state={verdict_3state!r}，仅允许 {sorted(ALLOWED_VERDICT_3STATE)}")

    diag_clean = str(diagnosis_summary_md or "").strip()[:1200]
    _ = recommended_entry_ids  # v0.4.3-alpha.2 已废除伴随硬塞推荐清单，保留可选形参向后兼容

    existing = _loads_list(node["reflections_json"])
    now = utc_now_iso()
    existing.append(
        {
            "at": now,
            "selected_categories": effective_categories,
            "turns": turns,
            "verdict_3state": verdict_u,
            "diagnosis_summary_md": diag_clean,
        }
    )

    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE lineage_nodes
            SET first_reflection_unlocked = 1,
                sampled_reflection_categories_json = ?,
                reflections_json = ?,
                updated_at = ?
            WHERE node_id = ?
            """,
            (
                json.dumps(effective_categories, ensure_ascii=False),
                json.dumps(existing, ensure_ascii=False),
                now,
                node_id,
            ),
        )

    return build_tool_receipt(
        conn=conn,
        tool_name="record_reflection_and_unlock_pull",
        question_id=str(node["question_id"]),
        node_id=node_id,
        next_step_guidance="37% 外部专家镜头反思已落库并当场置位 first_reflection_unlocked = 1！跨树 L3/L2/SURVEY 馆藏已解锁，探索者可调 get_library_overview 按需检出。",
        data={
            "node_id": node_id,
            "first_reflection_unlocked": 1,
            "selected_categories": effective_categories,
            "verdict_3state": verdict_u,
            "diagnosis_summary_md": diag_clean,
        },
    )


from .tools_companion_handoff import (  # noqa: F401, E402
    _enqueue_pain_point,
    _find_handoff_observation,
    _handoff_observations,
    _prepare_manuscripts,
    _resolve_lineage_key_for_submission,
    _resolve_mounted_capsule_ids,
    tool_submit_node_handoff,
)
