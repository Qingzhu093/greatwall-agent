"""GreatWall v0.3.3 lineage_companion（一对一分身伴随助手）4 个阶段工具。

v0.3.3 核心升级：
- 精确按 `parent_node_id` 回溯父看板，彻底杜绝同树多把并发铲子串台；
- `save_lineage_briefing` 与 `submit_node_handoff` 放宽至 <=8000 字，`mechanism_summary <=200` 字；
- 彻底移除 `triage_core.py` 脆弱脚本与 `logistics_coordinator` 依赖，由 `tree_next_action` + `proposed_frontier_leads` 驱动单树杈自治与多游标前沿池自动补槽；
- 支持 `papers/<slug>/` 微型论文包投稿、防未改动旧目录重投、自动并入 `MOUNTED_CAPSULE` 引用审计集、自动串联 `manuscript_lineage_key` 退修链；
- 支持 `dead_ends[].invalidates_ancestor_node_id` 实时预警同树在途后代铲子，与可选 `ambiguous_spec_alert_md` 直呈 `gw_chief`。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from ..evaluators.isolated_runner import sha256_file
from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.paper_capsule import collect_paper_dir_submission
from .control_plane.tree_frontier import (
    add_frontier_lead,
    build_adaptive_taboo_view,
    count_active_shovels_in_family,
    propagate_ancestor_invalidation_alerts,
    reconcile_tree_frontier_spawns,
)
from .control_plane.wave_verdict_actions import enqueue_salvage_review
from .control_plane_service import (
    backup_retained_candidate_snapshot,
    check_and_open_wave_conference,
    evaluate_subproblem_locks,
    extract_sanitized_code_diff_md,
    get_subproblem_active_spec_revision,
    safe_resolve_in_worktree,
)
from .db.enums import ALLOWED_HOLIDAY_OUTCOMES, ALLOWED_TREE_NEXT_ACTIONS
from .db_schema import (
    ALLOWED_COMPANION_MODES,
    ALLOWED_DEAD_END_CATEGORIES,
    ALLOWED_EVIDENCE_GRADES,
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
    next_prefixed_id,
    record_fact_edge,
    resolve_effective_context_window,
)

_ACTIVE_CONF_STATUSES = (
    "ROUND_1_OPEN_POSTS",
    "ROUND_2_PEER_REPLIES",
    "CHAIR_MODERATION",
    "FOLLOWUP_DEBATE",
    "ROUND_1_CRITIQUE",
    "ROUND_2_REBUTTAL",
    "SURVEY_REFRESHING",
)


def _record_ambiguous_spec_alert(
    conn: sqlite3.Connection,
    *,
    question_id: str,
    source_label: str,
    alert_md: str,
    now: str,
) -> str | None:
    clean = str(alert_md or "").strip()
    if len(clean) < 5:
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


def tool_get_companion_context(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    branch_id: str,
    node_id: str,
    mode: str,
) -> dict[str, Any]:
    """按阶段严格隔离返回伴随上下文：PRE_SPAWN / REFLECT_37 / HANDOFF_70 / CRASH_RECOVERY / CONFERENCE_PARTICIPANT。"""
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
    active_spec_rev = get_subproblem_active_spec_revision(conn, qid)

    if mode_u == "CONFERENCE_PARTICIPANT":
        if not str(node["briefing_sealed_at"] or "").strip():
            raise FailClosedError(ERR_LOCKED, f"节点 {node_id!r} 尚未完成 70% 封存，禁止进入研讨会参会态")
        ph = ",".join("?" for _ in _ACTIVE_CONF_STATUSES)
        conf = conn.execute(
            f"""
            SELECT conference_id, question_id, wave_no, status, critiques_ledger_json,
                   agenda_json, human_agenda_md, board_state_json, created_at
            FROM wave_conferences
            WHERE question_id = ? AND status IN ({ph})
            ORDER BY wave_no DESC LIMIT 1
            """,
            (qid, *_ACTIVE_CONF_STATUSES),
        ).fetchone()
        active_conf_payload = None
        if conf:
            board_obj = json.loads(conf["board_state_json"] or "{}")
            ledger_posts = json.loads(conf["critiques_ledger_json"] or "[]")
            # 消除 board_state.posts 与 critiques_ledger 双份全量重复拷贝导致的上下文翻倍膨胀
            if isinstance(board_obj, dict) and board_obj.get("posts"):
                ledger_posts = []
            active_conf_payload = {
                "conference_id": str(conf["conference_id"]),
                "wave_no": int(conf["wave_no"]),
                "status": str(conf["status"]),
                "agenda": json.loads(conf["agenda_json"] or "{}"),
                "human_agenda_md": str(conf["human_agenda_md"] or ""),
                "board_state": board_obj,
                "critiques_ledger": ledger_posts,
            }
        return build_tool_receipt(
            conn=conn,
            tool_name="get_companion_context",
            question_id=qid,
            node_id=node_id,
            next_step_guidance="你当前处于独立研讨会参会态（TIER_CONF，零档案写权），请结合共享看板与跨树查卷调用 submit_conference_statement 发言。",
            data={
                "mode": "CONFERENCE_PARTICIPANT",
                "node_id": node_id,
                "branch_id": branch_id,
                "family_id": fid,
                "question_id": qid,
                "briefing_sealed_at": str(node["briefing_sealed_at"]),
                "mechanism_summary": str(node["mechanism_summary"] or ""),
                "column_a_facts_md": str(node["column_a_facts_md"] or "")[:3000],
                "bound_obs_ids": json.loads(node["bound_obs_ids_json"] or "[]"),
                "active_conference": active_conf_payload,
            },
        )

    # 严格按 parent_node_id 精确回溯父代看板（杜绝同树多把并发铲子按 branch_id 盲取最新行串台！）
    parent_node = (
        conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node["parent_node_id"],)).fetchone()
        if node["parent_node_id"]
        else None
    )
    prev_briefing = (
        conn.execute(
            "SELECT * FROM lineage_briefings WHERE node_id = ? ORDER BY created_at DESC LIMIT 1",
            (str(parent_node["node_id"]),),
        ).fetchone()
        if parent_node is not None
        else None
    )
    if fid:
        dead_ends_total = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM lineage_dead_ends WHERE family_id = ? OR (COALESCE(family_id,'') = '' AND branch_id = ?)",
                (fid, branch_id),
            ).fetchone()["cnt"]
            or 0
        )
    else:
        dead_ends_total = int(
            conn.execute("SELECT COUNT(*) AS cnt FROM lineage_dead_ends WHERE branch_id = ?", (branch_id,)).fetchone()["cnt"]
            or 0
        )

    if mode_u == "PRE_SPAWN":
        active_instruments = [
            {
                "instrument_id": str(r["instrument_id"]),
                "version": int(r["version"]),
                "question_id": str(r["question_id"]),
                "instrument_role": str(r["instrument_role"]),
                "artifact_schema": str(r["artifact_schema"] or "python_run"),
                "purpose_one_liner": str(r["purpose_one_liner"] or "")[:140],
                "health_status": str(r["health_status"]),
            }
            for r in conn.execute(
                """
                SELECT instrument_id, version, question_id, instrument_role, artifact_schema, purpose_one_liner, health_status
                FROM instruments
                WHERE is_active = 1 AND health_status = 'HEALTHY' AND (question_id = ? OR question_id = 'ALL')
                ORDER BY instrument_id, version
                """,
                (qid,),
            ).fetchall()
        ]
        wt_path = Path(str(node["worktree_abs_path"]))
        donors_dir = wt_path / ".greatwall_donors"
        donor_mounts = sorted(p.name for p in donors_dir.iterdir() if p.is_dir()) if donors_dir.is_dir() else []
        intra_dir = wt_path / ".greatwall_intra_donors"
        intra_mounts = sorted(p.name for p in intra_dir.iterdir() if p.is_dir()) if intra_dir.is_dir() else []

        fam_row = conn.execute("SELECT * FROM method_families WHERE family_id = ?", (fid,)).fetchone() if fid else None
        tree_mandate_md = str(fam_row["latest_tree_mandate_md"] or "") if fam_row else ""

        claimed_lead = conn.execute(
            "SELECT * FROM tree_frontier_leads WHERE claimed_by_node_id = ? ORDER BY updated_at DESC LIMIT 1",
            (node_id,),
        ).fetchone()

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

        # 仅返回与本节点/本树相关的公报委任与点名排雷（严禁在 0% PRE_SPAWN 泄露外树正向 L3 正文！）
        wave = conn.execute(
            """
            SELECT conference_id, wave_no, peer_takeaways_json, communique_json, completed_at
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
            parent_nid = str(parent_node["node_id"]) if parent_node is not None else ""
            wave_takeaways = {
                "conference_id": str(wave["conference_id"]),
                "wave_no": int(wave["wave_no"]),
                "tree_mandate_md": tree_mandate_md,
                "node_takeaway": node_tks.get(parent_nid) or packed.get(parent_nid) or packed.get(branch_id, []),
            }

        # 未消费审稿反馈（优先看 review_queue.feedback_consumed_at IS NULL + 父节点挂账）
        feedback = [
            item
            for ancestor in (parent_node, node)
            if ancestor is not None
            for item in json.loads(ancestor["pending_review_feedback_json"] or "[]")
        ]
        if fid:
            unconsumed_revs = conn.execute(
                """
                SELECT r.review_id, r.manuscript_title, r.review_status, r.final_verdict,
                       r.revision_requests_json, r.manuscript_dir_rel_path, r.updated_at
                FROM review_queue r
                JOIN lineage_nodes n ON n.node_id = r.source_node_id
                WHERE n.family_id = ?
                  AND r.review_status IN ('CLOSED_REVISE', 'CLOSED_REFUTED', 'CLOSED_DUPLICATE')
                  AND r.feedback_consumed_at IS NULL
                ORDER BY r.updated_at DESC LIMIT 6
                """,
                (fid,),
            ).fetchall()
            seen_rids = {str(f.get("review_id") or "") for f in feedback if isinstance(f, dict)}
            for ur in unconsumed_revs:
                rid = str(ur["review_id"])
                if rid in seen_rids:
                    continue
                feedback.append(
                    {
                        "review_id": rid,
                        "manuscript_title": str(ur["manuscript_title"] or ""),
                        "review_status": str(ur["review_status"]),
                        "final_verdict": ur["final_verdict"],
                        "manuscript_dir_rel_path": str(ur["manuscript_dir_rel_path"] or ""),
                        "revision_requests": json.loads(ur["revision_requests_json"] or "[]"),
                    }
                )

        # 仅返回本树自己发起的院内综述（防止 0% 提前灌入他树思路）
        reports = (
            [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT r.survey_req_id, r.question_id, r.report_md, r.cited_entry_ids_json, r.cited_obs_ids_json
                    FROM internal_survey_requests r JOIN lineage_nodes n ON n.node_id = r.requester_node_id
                    WHERE n.family_id = ? AND r.status = 'FULFILLED'
                    ORDER BY r.fulfilled_at DESC LIMIT 2
                    """,
                    (fid,),
                ).fetchall()
            ]
            if fid
            else []
        )

        payload: dict[str, Any] = {
            "mode": "PRE_SPAWN",
            "node_id": node_id,
            "branch_id": branch_id,
            "family_id": fid,
            "question_id": qid,
            "generation": int(node["generation"]),
            "branch_kind": str(node["branch_kind"] or "PURE"),
            "active_spec_revision": active_spec_rev,
            "node_status": str(node["node_status"]),
            "tree_mandate_md": tree_mandate_md,
            "claimed_lead": dict(claimed_lead) if claimed_lead else None,
            "active_claim_md": str(node["active_claim_md"] or ""),
            "sibling_active_claims": sibling_claims,
            "donor_mount_dirs": donor_mounts,
            "intra_donor_mount_dirs": intra_mounts,
            "latest_wave_takeaways": wave_takeaways,
            "pending_review_feedback": feedback,
            "internal_survey_reports": reports,
            "active_instruments": active_instruments,
            "previous_briefing": dict(prev_briefing) if prev_briefing else None,
            "latest_parent_handoff": (
                {
                    "node_id": str(parent_node["node_id"]),
                    "mechanism_summary": str(parent_node["mechanism_summary"] or ""),
                    "evidence_grade": str(parent_node["evidence_grade"]),
                    "column_a_facts_md": str(parent_node["column_a_facts_md"] or ""),
                    "will_md": str(parent_node["will_md"] or ""),
                }
                if parent_node
                else None
            ),
            "active_revision_requests": json.loads(node["last_revision_requests_json"] or "[]"),
            "retained_snapshot_abs_path": node["retained_snapshot_abs_path"],
            "lineage_dead_ends_count": dead_ends_total,
            "adaptive_taboo_index": build_adaptive_taboo_view(conn, family_id=fid, branch_id=branch_id),
        }
        return build_tool_receipt(
            conn=conn,
            tool_name="get_companion_context",
            question_id=qid,
            node_id=node_id,
            next_step_guidance="请结合本树委任状、同树兄弟占坑图、自适应二层禁区索引与精确父看板，执行真实认知蒸馏并调 save_lineage_briefing（总长 <= 8000 字，严禁原样复读父看板）。",
            data=payload,
        )

    if mode_u == "REFLECT_37":
        cfg = load_runtime_config()
        win = resolve_effective_context_window(conn, node_window=node["effective_context_window"], cfg=cfg)
        reflect_pct = float(cfg.get("context_reflect_hint_pct", 0.37))
        cur_tokens = int(node["pressure_tokens"] or 0)
        if cur_tokens / float(win) < reflect_pct:
            raise FailClosedError(
                ERR_LOCKED,
                f"当前上下文水位 {cur_tokens}/{win} ({cur_tokens / win:.1%}) 未达到 {reflect_pct:.0%} 阈值，严禁提前拉取 REFLECT_37 专属馆藏目录与死胡同摘要！",
            )

        adaptive_taboo = build_adaptive_taboo_view(conn, family_id=fid, branch_id=branch_id)
        dead_ends_summary = [
            {
                "dead_end_id": str(r["dead_end_id"]),
                "cluster_tag": str(r["cluster_tag"] or "general"),
                "category": str(r["category"]),
                "scope_condition_md": str(r["scope_condition_md"])[:160],
                "failure_mechanism_md": str(r["failure_mechanism_md"])[:180],
            }
            for r in conn.execute(
                """
                SELECT dead_end_id, cluster_tag, category, scope_condition_md, failure_mechanism_md
                FROM lineage_dead_ends
                WHERE (? != '' AND family_id = ?) OR branch_id = ?
                ORDER BY created_at DESC LIMIT 8
                """,
                (fid, fid, branch_id),
            ).fetchall()
        ]
        library_catalog_preview = [
            {
                "entry_id": str(r["entry_id"]),
                "ledger_type": str(r["ledger_type"]),
                "entry_tier": str(r["entry_tier"] or "CORE"),
                "l3_entry_kind": r["l3_entry_kind"],
                "l2_category": r["l2_category"],
                "author_family_id": r["author_family_id"],
                "title": str(r["title"])[:100],
                "abstract_preview": str(r["abstract_md"])[:150],
            }
            for r in conn.execute(
                """
                SELECT entry_id, ledger_type, entry_tier, l3_entry_kind, l2_category, author_family_id, title, abstract_md
                FROM internal_research_ledger
                WHERE is_active = 1 AND question_id = ? AND COALESCE(entry_tier, 'CORE') != 'SUPERSEDED'
                  AND (ledger_type = 'L2_FAILURE_RECORD' OR COALESCE(entry_tier, 'CORE') = 'CORE')
                ORDER BY created_at DESC LIMIT 12
                """,
                (qid,),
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

        return build_tool_receipt(
            conn=conn,
            tool_name="get_companion_context",
            question_id=qid,
            node_id=node_id,
            next_step_guidance=(
                "【真实苏格拉底双拍问诊协议】第 1 拍请先结合盲区类别 C01–C11 向探索者抛出 1–2 个直击隐含假设要害的对抗性问题（严禁自问自答编造探索者回复！）；"
                "待宿主将探索者真实应答传回你的第 2 拍后，再调用 record_reflection_and_unlock_pull 录入真实问答、verdict_3state、diagnosis_summary_md 与 recommended_entry_ids 解锁 TIER_2。"
            ),
            data={
                "mode": "REFLECT_37",
                "node_id": node_id,
                "branch_id": branch_id,
                "family_id": fid,
                "question_id": qid,
                "pressure_tokens": int(node["pressure_tokens"] or 0),
                "observations": obs_rows,
                "adaptive_taboo_index": adaptive_taboo,
                "lineage_dead_ends_summary": dead_ends_summary,
                "central_library_l3_l2_catalog_preview": library_catalog_preview,
                "meta_reflection_categories": load_meta_reflection_categories(),
            },
        )

    # HANDOFF_70 / CRASH_RECOVERY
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
    # 扫描工作树内 papers/ 目录帮助伴随识别可投稿微型论文包
    papers_root = Path(str(node["worktree_abs_path"])) / "papers"
    discovered_paper_dirs: list[str] = []
    if papers_root.is_dir():
        for d in sorted(papers_root.iterdir()):
            if d.is_dir() and (d / "paper.md").is_file():
                discovered_paper_dirs.append(f"papers/{d.name}")

    return build_tool_receipt(
        conn=conn,
        tool_name="get_companion_context",
        question_id=qid,
        node_id=node_id,
        next_step_guidance=(
            "请对照探索者亲笔遗嘱、Worktree 工件与客观 [Obs###] 撰写 <=8000 字 A/B 双栏手记与 <=200 字 mechanism_summary；"
            "通过 tree_next_action (CONTINUE/WAIT_FOR_LEMMA/CONCLUDE) 与 proposed_frontier_leads 管理本树前沿池，并通过 manuscript_submissions 异步投稿，调 submit_node_handoff 封存。"
        ),
        data={
            "mode": mode_u,
            "node_id": node_id,
            "holiday_bet": json.loads(node["holiday_bet_json"] or "{}"),
            "branch_id": branch_id,
            "question_id": qid,
            "family_id": fid,
            "worktree_abs_path": str(node["worktree_abs_path"]),
            "discovered_paper_dirs": discovered_paper_dirs,
            "retained_snapshot_abs_path": node["retained_snapshot_abs_path"],
            "explorer_will_md": str(node["will_md"] or node["explorer_will_md"] or ""),
            "pending_handoff_mode": node["pending_handoff_mode"],
            "pending_handoff_reason": str(node["pending_handoff_reason"] or ""),
            "observations": obs_rows,
            "probe_diagnostic_logs": probes,
            "reflections": json.loads(node["reflections_json"] or "[]"),
        },
    )


def tool_save_lineage_briefing(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    branch_id: str,
    node_id: str,
    sec1_mechanism: str,
    sec2_verified_baseline: str,
    sec3_bottleneck: str,
    sec4_dead_ends: str,
    sec5_immediate_will: str,
    claimed_lead_id: str | None = None,
    active_claim_md: str = "",
    taboo_clusters: dict[str, str] | None = None,
) -> dict[str, Any]:
    """定额滚动重压缩看板：五段非空且总长 <= 8000 字，支持维护自适应二层禁区簇摘要 taboo_clusters。"""
    enforce_role_tool_permission(conn, caller_role, "save_lineage_briefing", session_id=session_id, node_id=node_id)
    node = conn.execute("SELECT question_id, branch_id, family_id, briefing_sealed_at, active_claim_md FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")
    if str(node["branch_id"]) != str(branch_id):
        raise FailClosedError(ERR_AUTH, f"节点 {node_id!r} 不属于分支 {branch_id!r}")
    if str(node["briefing_sealed_at"] or "").strip():
        raise FailClosedError(ERR_LOCKED, f"节点 {node_id!r} 已封存，严禁再写行前看板")

    sections = {
        "sec1_mechanism": str(sec1_mechanism or "").strip(),
        "sec2_verified_baseline": str(sec2_verified_baseline or "").strip(),
        "sec3_bottleneck": str(sec3_bottleneck or "").strip(),
        "sec4_dead_ends": str(sec4_dead_ends or "").strip(),
        "sec5_immediate_will": str(sec5_immediate_will or "").strip(),
    }
    for name, text in sections.items():
        if not text or len(text) < 2:
            raise FailClosedError(ERR_INVALID_INPUT, f"看板段落 {name!r} 不可为空或仅标点占位")

    cfg = load_runtime_config()
    max_total = int(cfg.get("max_briefing_chars", 8000))
    total_chars = sum(len(v) for v in sections.values())
    if total_chars > max_total:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"定额滚动重写看板总字数超限：{total_chars} > {max_total} 字！严禁静默切片，请精简后重写。",
        )

    bid = f"brf_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    eff_claim = str(active_claim_md or "").strip() or str(node["active_claim_md"] or "").strip() or sections["sec5_immediate_will"][:600]
    fid = str(node["family_id"] or "").strip()

    with rw_immediate_tx(conn):
        conn.execute(
            """
            INSERT INTO lineage_briefings(
                briefing_id, branch_id, node_id,
                sec1_mechanism, sec2_verified_baseline, sec3_bottleneck, sec4_dead_ends, sec5_immediate_will,
                total_chars, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                bid,
                branch_id,
                node_id,
                sections["sec1_mechanism"],
                sections["sec2_verified_baseline"],
                sections["sec3_bottleneck"],
                sections["sec4_dead_ends"],
                sections["sec5_immediate_will"],
                total_chars,
                now,
            ),
        )
        conn.execute(
            "UPDATE lineage_nodes SET active_claim_md = ?, updated_at = ? WHERE node_id = ?",
            (eff_claim[:2000], now, node_id),
        )
        if fid and isinstance(taboo_clusters, dict) and taboo_clusters:
            frow = conn.execute("SELECT taboo_clusters_json FROM method_families WHERE family_id = ?", (fid,)).fetchone()
            try:
                cur_tc = json.loads(frow["taboo_clusters_json"] or "{}") if frow else {}
                if not isinstance(cur_tc, dict):
                    cur_tc = {}
            except Exception:
                cur_tc = {}
            for k, v in taboo_clusters.items():
                if str(k).strip() and str(v).strip():
                    cur_tc[str(k).strip()[:60]] = str(v).strip()[:240]
            conn.execute(
                "UPDATE method_families SET taboo_clusters_json = ? WHERE family_id = ?",
                (json.dumps(cur_tc, ensure_ascii=False), fid),
            )
        if claimed_lead_id and str(claimed_lead_id).strip():
            conn.execute(
                """
                UPDATE tree_frontier_leads
                SET status = 'CLAIMED', claimed_by_node_id = ?, updated_at = ?
                WHERE lead_id = ? AND status = 'OPEN'
                """,
                (node_id, now, str(claimed_lead_id).strip()),
            )

    return build_tool_receipt(
        conn=conn,
        tool_name="save_lineage_briefing",
        question_id=str(node["question_id"]),
        node_id=node_id,
        next_step_guidance=f"看板 {bid} 已落库（总长 {total_chars}/{max_total} 字，占坑声明已公示），探索者现已就绪启动。",
        data={"briefing_id": bid, "total_chars": total_chars, "max_briefing_chars": max_total, "active_claim_md": eff_claim[:400]},
    )


def tool_record_reflection_and_unlock_pull(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    node_id: str,
    selected_categories: list[str],
    turns: list[dict[str, Any]],
    verdict_3state: str,
    diagnosis_summary_md: str = "",
    recommended_entry_ids: list[str] | None = None,
    holiday_prompt_id: int | None = None,
) -> dict[str, Any]:
    """记录 37% 真实 P2P 苏格拉底问答、诊断结论与推荐馆藏 ID，并置位 first_reflection_unlocked = 1。"""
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
            f"当前上下文水位 {pressure}/{window} ({pressure / window:.1%}) 未达到 {reflect_pct:.0%} 反思阈值，严禁提前解锁内藏！",
        )

    categories = load_meta_reflection_categories()
    if (
        not isinstance(selected_categories, list)
        or len(selected_categories) not in (1, 2)
        or any(not isinstance(category, str) or category not in categories for category in selected_categories)
        or len(set(selected_categories)) != len(selected_categories)
    ):
        raise FailClosedError(ERR_INVALID_INPUT, "selected_categories 须从 C01–C11 选择 1–2 个不同类别")
    if holiday_prompt_id is not None and (type(holiday_prompt_id) is not int or not 1 <= holiday_prompt_id <= 28):
        raise FailClosedError(ERR_INVALID_INPUT, "兼容字段 holiday_prompt_id 仅允许 1–28 或 null")

    max_turns = int(cfg.get("reflection_max_turns", 2))
    max_chars_turn = int(cfg.get("reflection_max_chars_per_turn", 600))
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
    rec_ids = list(dict.fromkeys(str(x).strip() for x in (recommended_entry_ids or []) if str(x).strip()))[:4]

    existing = json.loads(node["reflections_json"] or "[]")
    now = utc_now_iso()
    existing.append(
        {
            "at": now,
            "selected_categories": [str(c) for c in selected_categories],
            "turns": turns,
            "verdict_3state": verdict_u,
            "diagnosis_summary_md": diag_clean,
            "recommended_entry_ids": rec_ids,
        }
    )

    with rw_immediate_tx(conn):
        conn.execute(
            "UPDATE lineage_nodes SET first_reflection_unlocked = 1, reflections_json = ?, updated_at = ? WHERE node_id = ?",
            (json.dumps(existing, ensure_ascii=False), now, node_id),
        )

    return build_tool_receipt(
        conn=conn,
        tool_name="record_reflection_and_unlock_pull",
        question_id=str(node["question_id"]),
        node_id=node_id,
        next_step_guidance="37% 元反思已落库并当场置位 first_reflection_unlocked = 1！诊断结论与推荐馆藏将同步推送至探索者。",
        data={
            "node_id": node_id,
            "first_reflection_unlocked": 1,
            "verdict_3state": verdict_u,
            "diagnosis_summary_md": diag_clean,
            "recommended_entry_ids": rec_ids,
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
