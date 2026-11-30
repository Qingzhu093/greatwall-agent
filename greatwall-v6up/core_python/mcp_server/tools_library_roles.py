"""GreatWall Agent v0.3 中央图书馆三角色工具（external_surveyor / library_chronicler / conference_chair）+ 圆桌发言工具。

物理分权红线（ARCH_PAPER_04 §2）：
1. `external_surveyor`（唯一联网）：绝对物理禁读任何院内 L3/L2/草稿，仅读写脱敏查新单与外藏 [R###]；
2. `library_chronicler`（零外网零代码）：读内藏硬账本与圆桌纪要，发布 <=1500 字《子题全局总览》，Stage 3 组装并原子冻结五件套；
3. `conference_chair`（零外网零代码）：第 2 拍落盘交锋纪要切 SURVEY_REFRESHING，第 4 拍读最新总览签发 6 类宏观调整单。
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Any

from .control_plane.delivery_freeze import export_stage3_deliverables_v03
from .control_plane.paper_capsule import build_deterministic_subproblem_dashboard
from .control_plane.wave_engine import (
    append_conference_statement,
    build_wave_hard_ledger,
    submit_wave_verdict_decision,
)
from .db_schema import (
    ALLOWED_READ_DEPTHS,
    ALLOWED_SUPPORT_SCOPES,
    ALLOWED_SURVEY_OUTCOMES,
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
)


# ============================================================================
# 1. external_surveyor（2 个：唯一可连外网，物理零院内成果泄露）
# ============================================================================
def tool_get_survey_requests(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str = "ALL",
) -> dict[str, Any]:
    """仅返回脱敏后的外部查新请求（含 deepen_ref_id 定向深化指针）与已有外藏 [R###] L0 轻量目录（严禁返回任何院内 L3/L2 或分支草稿！）。"""
    enforce_role_tool_permission(conn, caller_role, "get_survey_requests", session_id=session_id)
    qf = str(question_id or "ALL").strip()
    if qf.upper() == "ALL":
        reqs = [
            dict(r)
            for r in conn.execute(
                "SELECT req_id, question_id, topic_query, reason, deepen_ref_id, status, created_at FROM survey_requests WHERE status = 'PENDING' ORDER BY created_at ASC"
            ).fetchall()
        ]
        ext_cards = [
            dict(r)
            for r in conn.execute(
                "SELECT ref_id, question_id, title, read_depth, support_scope FROM external_literature_cards ORDER BY ref_id"
            ).fetchall()
        ]
    else:
        reqs = [
            dict(r)
            for r in conn.execute(
                "SELECT req_id, question_id, topic_query, reason, deepen_ref_id, status, created_at FROM survey_requests WHERE status = 'PENDING' AND question_id = ? ORDER BY created_at ASC",
                (qf,),
            ).fetchall()
        ]
        ext_cards = [
            dict(r)
            for r in conn.execute(
                "SELECT ref_id, question_id, title, read_depth, support_scope FROM external_literature_cards WHERE question_id = ? ORDER BY ref_id",
                (qf,),
            ).fetchall()
        ]

    return build_tool_receipt(
        conn=conn,
        tool_name="get_survey_requests",
        question_id=qf,
        next_step_guidance=(
            f"现有 {len(reqs)} 条待采编外部查新请求与 {len(ext_cards)} 张外藏 [R###] L0 索引（严格物理隔离院内成果）。"
            " 请优先调用 query_academic_sources 检索 OpenAlex/arXiv/Crossref/Wikipedia，确保单卡对应单一权威文献。"
        ),
        data={"pending_requests": reqs, "existing_external_cards": ext_cards},
    )


_SELF_INVENTED_FORMULA_RE = re.compile(
    r"(?:本文自拟|本人自拟|本卡自编|我推导的公式|此处自行构造|未见于原文献的自编)",
    re.IGNORECASE,
)


def tool_publish_external_literature_card(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    ref_id: str | None = None,
    title: str | None = None,
    abstract_md: str | None = None,
    exact_preconditions_md: str | None = None,
    formulas_or_operators_md: str | None = None,
    read_depth: str | None = None,
    support_scope: str | None = None,
    source_citation: str | None = None,
    fulfilled_request_ids: list[str] | None = None,
    outcome: str = "CARD_PUBLISHED",
    unavailable_reason_md: str | None = None,
) -> dict[str, Any]:
    """入库单卡单文献外藏参考卡 [R###]（CARD_PUBLISHED）或对不存在来源诚实结案（UNAVAILABLE_REPORT，绝不造伪卡）。"""
    enforce_role_tool_permission(conn, caller_role, "publish_external_literature_card", session_id=session_id)
    out_u = str(outcome or "CARD_PUBLISHED").strip().upper()
    if out_u not in ALLOWED_SURVEY_OUTCOMES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 outcome={outcome!r}")
    now = utc_now_iso()

    if out_u == "UNAVAILABLE_REPORT":
        reason_clean = str(unavailable_reason_md or "").strip()
        if len(reason_clean) < 10:
            raise FailClosedError(ERR_INVALID_INPUT, "UNAVAILABLE_REPORT 必须提供 >=10 字的 unavailable_reason_md")
        req_ids = [str(r).strip() for r in (fulfilled_request_ids or []) if str(r).strip()]
        closed_reqs: list[str] = []
        if req_ids:
            with rw_immediate_tx(conn):
                for req_id in req_ids:
                    cur = conn.execute(
                        """
                        UPDATE survey_requests
                        SET status = 'CLOSED_UNAVAILABLE', fulfilled_ref_id = NULL, resolution_note = ?, updated_at = ?
                        WHERE req_id = ? AND status = 'PENDING'
                        """,
                        (reason_clean[:1500], now, req_id),
                    )
                    if cur.rowcount > 0:
                        closed_reqs.append(req_id)
        return build_tool_receipt(
            conn=conn,
            tool_name="publish_external_literature_card",
            question_id=question_id,
            next_step_guidance=(
                f"已诚实结案 {len(closed_reqs)} 条无解查新单（未插伪卡）。"
                if closed_reqs
                else "已如实记录自驱采编不可得报告（未插伪卡）。"
            ),
            data={
                "outcome": "UNAVAILABLE_REPORT",
                "ref_id": None,
                "closed_unavailable_request_ids": closed_reqs,
                "self_initiated": len(req_ids) == 0,
            },
        )

    rid = str(ref_id or "").strip()
    abs_clean = str(abstract_md or "").strip()
    pre_clean = str(exact_preconditions_md or "").strip()
    form_clean = str(formulas_or_operators_md or "").strip()
    cit_clean = str(source_citation or "").strip()
    if not rid:
        raise FailClosedError(ERR_INVALID_INPUT, "ref_id 不能为空")
    if len(abs_clean) < 60 or len(abs_clean) > 1500:
        raise FailClosedError(ERR_INVALID_INPUT, f"abstract_md 长度须在 60–1500 字之间（实收 {len(abs_clean)} 字）")
    if not pre_clean or not form_clean:
        raise FailClosedError(ERR_INVALID_INPUT, "exact_preconditions_md 与 formulas_or_operators_md 不能为空")
    if read_depth not in ALLOWED_READ_DEPTHS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 read_depth={read_depth!r}")
    if support_scope not in ALLOWED_SUPPORT_SCOPES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 support_scope={support_scope!r}")
    if not cit_clean:
        raise FailClosedError(ERR_INVALID_INPUT, "source_citation 不能为空")
    if _SELF_INVENTED_FORMULA_RE.search(f"{abs_clean}\n{form_clean}"):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            "外藏参考卡必须忠实摘录原文献定理、算子或算法框架，严禁夹带自编未验证公式！",
        )

    fulfilled: list[str] = []
    with rw_immediate_tx(conn):
        conn.execute(
            """
            INSERT INTO external_literature_cards(
                ref_id, question_id, title, abstract_md, exact_preconditions_md,
                formulas_or_operators_md, read_depth, support_scope, source_citation,
                is_unverified_external, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(ref_id) DO UPDATE SET
                question_id = excluded.question_id, title = excluded.title,
                abstract_md = excluded.abstract_md, exact_preconditions_md = excluded.exact_preconditions_md,
                formulas_or_operators_md = excluded.formulas_or_operators_md, read_depth = excluded.read_depth,
                support_scope = excluded.support_scope, source_citation = excluded.source_citation
            """,
            (
                rid,
                question_id,
                str(title or "").strip(),
                abs_clean,
                pre_clean,
                form_clean,
                read_depth,
                support_scope,
                cit_clean,
                now,
            ),
        )
        for raw_req_id in fulfilled_request_ids or []:
            req_id_s = str(raw_req_id).strip()
            if not req_id_s:
                continue
            existing_req = conn.execute(
                "SELECT status, fulfilled_ref_id, fulfilled_ref_ids_json FROM survey_requests WHERE req_id = ?",
                (req_id_s,),
            ).fetchone()
            if existing_req is None:
                continue
            try:
                ref_list = json.loads(existing_req["fulfilled_ref_ids_json"] or "[]")
                if not isinstance(ref_list, list):
                    ref_list = []
            except Exception:
                ref_list = []
            if existing_req["fulfilled_ref_id"] and str(existing_req["fulfilled_ref_id"]) not in ref_list:
                ref_list.append(str(existing_req["fulfilled_ref_id"]))
            if rid not in ref_list:
                ref_list.append(rid)
            conn.execute(
                """
                UPDATE survey_requests
                SET status = 'FULFILLED',
                    fulfilled_ref_id = COALESCE(fulfilled_ref_id, ?),
                    fulfilled_ref_ids_json = ?,
                    updated_at = ?
                WHERE req_id = ? AND status IN ('PENDING', 'FULFILLED')
                """,
                (rid, json.dumps(ref_list, ensure_ascii=False), now, req_id_s),
            )
            fulfilled.append(req_id_s)

    return build_tool_receipt(
        conn=conn,
        tool_name="publish_external_literature_card",
        question_id=question_id,
        next_step_guidance=f"外藏参考卡 {rid} 已入库（单卡权威文献，已关联查新单 {fulfilled}）。若同一查新单覆盖多流派，可继续发布下一张独立 [R###] 卡并传相同 fulfilled_request_ids 追加关联。",
        data={"outcome": "CARD_PUBLISHED", "ref_id": rid, "is_unverified_external": True, "fulfilled_request_ids": fulfilled},
    )


# ============================================================================
# 2. library_chronicler（3 个：零外网零代码，1500 字总览 + Stage 3 冻结终稿）
# ============================================================================
def tool_get_chronicler_snapshot(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str = "ALL",
    conference_id: str | None = None,
) -> dict[str, Any]:
    """零外网只读拉取硬账本、圆桌交锋纪要、全量已审 L3/L2、排雷视图与活跃悬赏缺口。"""
    enforce_role_tool_permission(conn, caller_role, "get_chronicler_snapshot", session_id=session_id)
    qf = str(question_id or "ALL").strip()
    p0 = conn.execute("SELECT * FROM parse0_contract WHERE contract_id = 'active'").fetchone()

    where_q = "" if qf.upper() == "ALL" else " AND question_id = ?"
    q_args: tuple[Any, ...] = () if qf.upper() == "ALL" else (qf,)

    l3 = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM internal_research_ledger WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1{where_q} ORDER BY question_id, entry_id",
            q_args,
        ).fetchall()
    ]
    l2 = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM internal_research_ledger WHERE ledger_type = 'L2_FAILURE_RECORD' AND is_active = 1{where_q} ORDER BY question_id, entry_id",
            q_args,
        ).fetchall()
    ]
    ext = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM external_literature_cards WHERE 1=1{where_q} ORDER BY ref_id",
            q_args,
        ).fetchall()
    ]
    gaps = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM open_lemma_gaps WHERE status = 'OPEN' AND gap_tier = 'LOAD_BEARING'{where_q} ORDER BY question_id, created_at ASC",
            q_args,
        ).fetchall()
    ]
    conf = None
    if conference_id:
        crow = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
        if crow:
            conf = dict(crow)
    hard_ledger = build_wave_hard_ledger(conn, qf) if qf.upper() != "ALL" else None
    prev_survey = (
        conn.execute("SELECT * FROM subproblem_living_surveys WHERE question_id = ? ORDER BY revision DESC LIMIT 1", (qf,)).fetchone()
        if qf.upper() != "ALL"
        else None
    )

    return build_tool_receipt(
        conn=conn,
        tool_name="get_chronicler_snapshot",
        question_id=qf,
        next_step_guidance="v0.3.3 综述官已从研讨会中场解耦：请按需撰写专题内参或汇编 Stage 3 终稿与不可变论文胶囊套件（严禁凭空编造未核验结论）。",
        data={
            "goal_and_completion_md": str(p0["goal_and_completion_md"]) if p0 else "",
            "required_questions": json.loads(p0["subquestions_json"]) if p0 else [],
            "hard_ledger": hard_ledger,
            "conference": conf,
            "previous_living_survey": dict(prev_survey) if prev_survey else None,
            "l3_verified": [r for r in l3 if r["publish_tier"] != "MARGINAL_NOTE"],
            "marginal_papers": [r for r in l3 if r["publish_tier"] == "MARGINAL_NOTE"],
            "l2_failures": l2,
            "external_literature": ext,
            "open_lemma_gaps": gaps,
        },
    )


def tool_publish_living_survey(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    sec1_baseline_and_instruments_md: str,
    sec2_l3_lemma_tree_md: str,
    sec3_avoidance_radar_md: str,
    sec4_explicit_gaps_md: str,
    conference_id: str | None = None,
    trigger_reason: str = "WAVE_CONFERENCE",
    marginal_notes_md: str = "",
) -> dict[str, Any]:
    """发布子题唯一《子题全局总览与明确缺口导览》（硬限 <= 4000 字），并联动圆桌推进至 ADJUDICATING。"""
    enforce_role_tool_permission(conn, caller_role, "publish_living_survey", session_id=session_id)
    qid = str(question_id or "").strip()
    qrow = conn.execute("SELECT question_id FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
    if qrow is None:
        raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid!r} 不存在")

    secs = [
        str(sec1_baseline_and_instruments_md or "").strip(),
        str(sec2_l3_lemma_tree_md or "").strip(),
        str(sec3_avoidance_radar_md or "").strip(),
        str(sec4_explicit_gaps_md or "").strip(),
    ]
    if any(len(s) < 2 for s in secs):
        raise FailClosedError(ERR_INVALID_INPUT, "总览四栏均不能为空")
    total_chars = sum(len(s) for s in secs)
    from .mcp_core_helpers import load_runtime_config
    max_survey_chars = int(load_runtime_config().get("max_living_survey_chars", 4000))
    if total_chars > max_survey_chars:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"《子题全局总览》总字数超限：{total_chars} > {max_survey_chars} 字！请精简为高密度阶段总览索引（全量悬赏已存在 open_lemma_gaps，只需列 Top 索引编号）。",
        )

    marginal = marginal_notes_md.strip()
    stamp = "[系统禁令：以下条目属非承重边缘注记，严禁后勤据此新开分支，严禁探索者将其列为主攻目标]"
    stamped = f"{stamp}\n\n{marginal}" if marginal else ""
    if len(stamped) > 1500:
        raise FailClosedError(ERR_INVALID_INPUT, f"总览边缘附栏含系统印章当前 {len(stamped)} 字，上限 1500 字，请精简后重交")
    if marginal and marginal in secs[3]:
        raise FailClosedError(ERR_INVALID_INPUT, "边缘注记须单独填写，第四栏仅供承重缺口")
    for entry_id in set(re.findall(r"L3-\d+", "\n".join(secs))):
        row = conn.execute(
            "SELECT publish_tier FROM internal_research_ledger WHERE entry_id = ?", (entry_id,),
        ).fetchone()
        if row is not None and row["publish_tier"] == "MARGINAL_NOTE":
            raise FailClosedError(ERR_INVALID_INPUT, f"总览核心四栏不得引用边缘注记 {entry_id}")
    for gap_id in set(re.findall(r"gap_[a-zA-Z0-9_]+", secs[3])):
        row = conn.execute("SELECT gap_tier FROM open_lemma_gaps WHERE gap_id = ?", (gap_id,)).fetchone()
        if row is None or row["gap_tier"] != "LOAD_BEARING":
            raise FailClosedError(ERR_INVALID_INPUT, f"总览第四栏只能收录实存承重缺口：{gap_id}")

    now = utc_now_iso()
    with rw_immediate_tx(conn):
        max_rev_row = conn.execute(
            "SELECT COALESCE(MAX(revision), 0) AS m FROM subproblem_living_surveys WHERE question_id = ?",
            (qid,),
        ).fetchone()
        new_rev = int(max_rev_row["m"] or 0) + 1
        survey_id = f"sv_{qid.lower()}_r{new_rev}"
        conn.execute(
            """
            INSERT INTO subproblem_living_surveys(
                survey_id, question_id, revision,
                sec1_baseline_and_instruments_md, sec2_l3_lemma_tree_md,
                sec3_avoidance_radar_md, sec4_explicit_gaps_md,
                marginal_notes_md, total_chars, trigger_reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (survey_id, qid, new_rev, secs[0], secs[1], secs[2], secs[3], stamped, total_chars, str(trigger_reason or "WAVE_CONFERENCE"), now),
        )
        if conference_id:
            conn.execute(
                """
                UPDATE wave_conferences
                SET linked_survey_id = ?, status = 'ADJUDICATING'
                WHERE conference_id = ? AND question_id = ? AND status = 'SURVEY_REFRESHING'
                """,
                (survey_id, str(conference_id), qid),
            )

    return build_tool_receipt(
        conn=conn,
        tool_name="publish_living_survey",
        question_id=qid,
        next_step_guidance=f"总览 {survey_id}（v{new_rev}，{total_chars}/{max_survey_chars} 字）已发布；若绑定波次圆桌已切至 ADJUDICATING 唤醒裁判拍板。",
        data={"survey_id": survey_id, "question_id": qid, "revision": new_rev, "total_chars": total_chars},
    )


def tool_export_stage3_final_delivery(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    delivery_mode: str,
    formal_paper_md: str,
    selected_l3_ids_by_question: dict[str, list[str]],
    remaining_gaps_by_question: dict[str, str],
    reproduction_candidate_nodes: list[str],
    cancel_event: Any = None,
) -> dict[str, Any]:
    """零外网对内综述官导出 Stage 3 五件套并原子锁定外部不可变冻结目录。"""
    enforce_role_tool_permission(conn, caller_role, "export_stage3_final_delivery", session_id=session_id)
    res = export_stage3_deliverables_v03(
        conn,
        workspace_root=workspace_root,
        delivery_mode=delivery_mode,
        formal_paper_md=formal_paper_md,
        selected_l3_ids_by_question=selected_l3_ids_by_question,
        remaining_gaps_by_question=remaining_gaps_by_question,
        reproduction_candidate_nodes=reproduction_candidate_nodes,
        cancel_event=cancel_event,
    )
    return build_tool_receipt(
        conn=conn,
        tool_name="export_stage3_final_delivery",
        question_id="ALL",
        next_step_guidance=(
            f"五件套已导出 {res['delivery_id']} (SHA={res['delivery_sha256'][:12]}) 并原子锁定外部不可变冻结目录；"
            "现交由 library_verifier 只读该冻结副本核验并一步原子终签 CLOSED_VERIFIED。"
        ),
        data=res,
    )


# ============================================================================
# 3. conference_chair（3 个）+ lineage_companion 圆桌发言（1 个）
# ============================================================================
def tool_submit_conference_statement(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    conference_id: str,
    node_id: str,
    round_no: int,
    statement_md: str,
    target_node_ids: list[str] | None = None,
    reply_to_post_nos: list[int] | None = None,
    speech_act: str = "PROPOSE_AND_SELF_AUDIT",
    unverified_ideas: list[str] | None = None,
) -> dict[str, Any]:
    enforce_role_tool_permission(conn, caller_role, "submit_conference_statement", session_id=session_id, node_id=node_id)
    res = append_conference_statement(
        conn,
        conference_id=conference_id,
        node_id=node_id,
        round_no=round_no,
        statement_md=statement_md,
        target_node_ids=target_node_ids,
        reply_to_post_nos=reply_to_post_nos,
        speech_act=speech_act,
        unverified_ideas=unverified_ideas,
    )
    return build_tool_receipt(
        conn=conn,
        tool_name="submit_conference_statement",
        question_id="ALL",
        node_id=node_id,
        next_step_guidance=f"第 {round_no} 轮研讨会发言（#{res.get('post_no')}）已发布至共享看板（会议现处于 {res['status']}）。",
        data=res,
    )


def tool_get_conference_dossier(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    conference_id: str,
) -> dict[str, Any]:
    enforce_role_tool_permission(conn, caller_role, "get_conference_dossier", session_id=session_id)
    conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
    qid = str(conf["question_id"])
    hard_ledger = build_wave_hard_ledger(conn, qid)
    dashboard = build_deterministic_subproblem_dashboard(conn, qid)
    board_state = json.loads(conf["board_state_json"] or "{}") if "board_state_json" in conf.keys() else {}
    comm_json = json.loads(conf["communique_json"] or "{}") if "communique_json" in conf.keys() else {}
    comm_public = str(conf["communique_public_md"] or "") if "communique_public_md" in conf.keys() else ""
    st = str(conf["status"])
    if st in ("CHAIR_MODERATION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL"):
        guidance = "请审阅共享看板全部自由挂帖与跟帖，调用 moderate_conference_round 选择 CONTINUE_DEBATE（定向点名 1–3 名末端追辩，至多 3 轮）或 CONVERGE_TO_COMMUNIQUE 收敛直入 ADJUDICATING。"
    elif st == "ADJUDICATING":
        guidance = "请对照硬账本三大件（原始判据对照卡、方法树槽位矩阵、饱和/路灯信号灯）与讨论看板，调用 submit_conference_verdict 签发三段式《研讨会公报》（含 communique_public_md、tree_mandates、node_takeaways 与 8 类标准 actions）。"
    elif st == "FOLLOWUP_DEBATE":
        guidance = "当前处于定向追辩轮次，等待被点名末端通过 submit_conference_statement 回复后自动返回 CHAIR_MODERATION。"
    else:
        guidance = f"研讨会当前状态为 {st}，请结合硬账本与确定性状态盘跟进。"
    return build_tool_receipt(
        conn=conn,
        tool_name="get_conference_dossier",
        question_id=qid,
        next_step_guidance=guidance,
        data={
            "conference": {
                "conference_id": str(conf["conference_id"]),
                "question_id": qid,
                "wave_no": int(conf["wave_no"]),
                "status": st,
                "participants": json.loads(conf["participant_nodes_json"] or "[]"),
                "board_state": board_state,
                "critiques_ledger": json.loads(conf["critiques_ledger_json"] or "[]"),
                "minutes_md": conf["minutes_md"],
                "agenda": json.loads(conf["agenda_json"] or "{}"),
                "peer_takeaways": json.loads(conf["peer_takeaways_json"] or "{}"),
                "communique_public_md": comm_public,
                "communique": comm_json,
                "linked_survey_id": conf["linked_survey_id"],
            },
            "hard_ledger": hard_ledger,
            "deterministic_dashboard": dashboard,
        },
    )


def tool_record_conference_minutes(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    conference_id: str,
    minutes_md: str,
) -> dict[str, Any]:
    enforce_role_tool_permission(conn, caller_role, "record_conference_minutes", session_id=session_id)
    clean_min = minutes_md.strip()
    if not 30 <= len(clean_min) <= 6000:
        raise FailClosedError(ERR_INVALID_INPUT, f"圆桌纪要当前 {len(clean_min)} 字，须为 30–6000 字，请调整后重交")
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (conference_id,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"圆桌会议 {conference_id!r} 不存在")
        if conf["status"] not in ("ROUND_1_CRITIQUE", "ROUND_2_REBUTTAL"):
            raise FailClosedError(ERR_LOCKED, f"会议 {conference_id!r} 状态为 {conf['status']}，不可落盘第 2 拍纪要")
        branch_by_node = {p["node_id"]: p["branch_id"] for p in json.loads(conf["participant_nodes_json"])}
        takeaways: dict[str, list[dict[str, Any]]] = {branch: [] for branch in branch_by_node.values()}
        for statement in json.loads(conf["critiques_ledger_json"]):
            if int(statement["round"]) < 2:
                continue
            branches = {branch_by_node[node] for node in statement["target_node_ids"]}
            if statement.get("speech_act") == "CONFIRM_TAKEAWAY":
                branches.add(branch_by_node[statement["node_id"]])
            for branch in branches:
                takeaways[branch].append(statement)
        conn.execute(
            """
            UPDATE wave_conferences SET minutes_md = ?, peer_takeaways_json = ?, status = 'SURVEY_REFRESHING'
            WHERE conference_id = ?
            """,
            (clean_min, json.dumps(takeaways, ensure_ascii=False), conference_id),
        )
        for branch, entries in takeaways.items():
            conn.execute(
                """
                UPDATE lineage_nodes SET peer_takeaways_json = ? WHERE node_id = (
                    SELECT node_id FROM lineage_nodes WHERE question_id = ? AND branch_id = ?
                    ORDER BY generation DESC LIMIT 1
                )
                """,
                (json.dumps(entries, ensure_ascii=False), conf["question_id"], branch),
            )
    return build_tool_receipt(
        conn=conn,
        tool_name="record_conference_minutes",
        question_id=str(conf["question_id"]),
        next_step_guidance="第 2 拍圆桌交锋纪要已落盘并切至 SURVEY_REFRESHING，待综述官刷新总览后将原地唤醒你执行第 4 拍拍板。",
        data={"conference_id": str(conference_id), "status": "SURVEY_REFRESHING"},
    )


def tool_moderate_conference_round(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    conference_id: str,
    decision: str,
    target_node_ids: list[str] | None = None,
    focus_md: str = "",
    minutes_md: str = "",
) -> dict[str, Any]:
    """脉冲研讨会主持人中段调度：定向点名 1–3 名末端追辩（<=3 轮）或收敛直入 ADJUDICATING。"""
    enforce_role_tool_permission(conn, caller_role, "moderate_conference_round", session_id=session_id)
    dec = str(decision or "").strip().upper()
    if dec not in ("CONTINUE_DEBATE", "CONVERGE_TO_COMMUNIQUE"):
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 decision={decision!r}，须为 CONTINUE_DEBATE 或 CONVERGE_TO_COMMUNIQUE")
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (conference_id,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
        if str(conf["status"]) not in ("CHAIR_MODERATION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL"):
            raise FailClosedError(ERR_LOCKED, f"会议 {conference_id!r} 当前状态为 {conf['status']}，不可调用 moderate_conference_round")
        participants = json.loads(conf["participant_nodes_json"] or "[]")
        valid_node_ids = {str(p.get("node_id") or "") for p in participants if isinstance(p, dict)}
        board_state = json.loads(conf["board_state_json"] or "{}") if "board_state_json" in conf.keys() else {}
        if not isinstance(board_state, dict):
            board_state = {}
        followup_rounds = int(board_state.get("followup_rounds_used", 0) or 0)

        if dec == "CONTINUE_DEBATE":
            if followup_rounds >= 3:
                raise FailClosedError(ERR_LOCKED, "动态追辩已达上限 3 轮，请改用 CONVERGE_TO_COMMUNIQUE 收敛进入 ADJUDICATING 签发公报")
            targets = [str(x).strip() for x in (target_node_ids or []) if str(x).strip()]
            targets = list(dict.fromkeys(targets))
            if not 1 <= len(targets) <= 3:
                raise FailClosedError(ERR_INVALID_INPUT, "CONTINUE_DEBATE 必须点名 1–3 名参会末端节点")
            invalid = [t for t in targets if t not in valid_node_ids]
            if invalid:
                raise FailClosedError(ERR_INVALID_INPUT, f"点名追辩节点不在本场参会席中: {invalid}")
            clean_focus = str(focus_md or "").strip()
            if len(clean_focus) < 10:
                raise FailClosedError(ERR_INVALID_INPUT, "CONTINUE_DEBATE 必须提供 >=10 字的具体核验焦点 focus_md")
            next_round_no = 3 + followup_rounds
            board_state["followup_rounds_used"] = followup_rounds + 1
            board_state["current_round_no"] = next_round_no
            board_state["pending_followup_targets"] = targets
            board_state["responded_followup_targets"] = []
            board_state["current_focus_md"] = clean_focus
            history = list(board_state.get("moderation_history") or [])
            history.append({"round_no": next_round_no, "decision": dec, "targets": targets, "focus_md": clean_focus, "at": utc_now_iso()})
            board_state["moderation_history"] = history
            conn.execute(
                "UPDATE wave_conferences SET status = 'FOLLOWUP_DEBATE', board_state_json = ? WHERE conference_id = ?",
                (json.dumps(board_state, ensure_ascii=False), conference_id),
            )
            return build_tool_receipt(
                conn=conn,
                tool_name="moderate_conference_round",
                question_id=str(conf["question_id"]),
                next_step_guidance=f"已开启第 {followup_rounds + 1}/3 轮定向追辩（round={next_round_no}），点名 {targets} 围绕焦点答辩后将重新唤醒主持人。",
                data={"conference_id": str(conference_id), "status": "FOLLOWUP_DEBATE", "round_no": next_round_no, "targets": targets},
            )

        clean_min = str(minutes_md or "").strip()
        if len(clean_min) < 20:
            raise FailClosedError(ERR_INVALID_INPUT, "CONVERGE_TO_COMMUNIQUE 必须提供 >=20 字的会议纪要 minutes_md（无上限）")
        takeaways: dict[str, list[dict[str, Any]]] = {nid: [] for nid in valid_node_ids if nid}
        for stmt in json.loads(conf["critiques_ledger_json"] or "[]"):
            if int(stmt.get("round", 0) or 0) < 2:
                continue
            for tid in stmt.get("target_node_ids") or []:
                if tid in takeaways:
                    takeaways[tid].append(stmt)
            if stmt.get("speech_act") == "CONFIRM_TAKEAWAY" and stmt.get("node_id") in takeaways:
                takeaways[stmt["node_id"]].append(stmt)
        board_state["converged_at"] = utc_now_iso()
        conn.execute(
            """
            UPDATE wave_conferences
            SET minutes_md = ?, peer_takeaways_json = ?, board_state_json = ?, status = 'ADJUDICATING'
            WHERE conference_id = ?
            """,
            (clean_min, json.dumps(takeaways, ensure_ascii=False), json.dumps(board_state, ensure_ascii=False), conference_id),
        )
    return build_tool_receipt(
        conn=conn,
        tool_name="moderate_conference_round",
        question_id=str(conf["question_id"]),
        next_step_guidance="讨论已收敛并直切 ADJUDICATING（已取消旧中场综述环节），请在下一拍调用 submit_conference_verdict 签发三段式《研讨会公报》。",
        data={"conference_id": str(conference_id), "status": "ADJUDICATING"},
    )


def tool_submit_conference_verdict(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    conference_id: str,
    actions: list[dict[str, Any]] | None = None,
    rationale_md: str = "",
    communique_public_md: str = "",
    tree_mandates: dict[str, Any] | None = None,
    node_takeaways: dict[str, Any] | None = None,
    ambiguous_spec_alert_md: str = "",
    human_review_notes_md: str = "",
) -> dict[str, Any]:
    enforce_role_tool_permission(conn, caller_role, "submit_conference_verdict", session_id=session_id)
    eff_actions = list(actions) if isinstance(actions, list) else []
    res = submit_wave_verdict_decision(
        conn,
        workspace_root=workspace_root,
        conference_id=conference_id,
        verdict_payload={
            "actions": eff_actions,
            "rationale_md": rationale_md,
            "communique_public_md": communique_public_md,
            "tree_mandates": tree_mandates or {},
            "node_takeaways": node_takeaways or {},
            "ambiguous_spec_alert_md": ambiguous_alert if (ambiguous_alert := ambiguous_spec_alert_md) else "",
            "human_review_notes_md": human_review_notes_md,
        },
        rationale_md=rationale_md,
    )
    return build_tool_receipt(
        conn=conn,
        tool_name="submit_conference_verdict",
        question_id=str(res.get("question_id") or "ALL"),
        next_step_guidance=(
            f"《研讨会公报》已签发并进入 {res['status']}（提案 {res.get('proposal_id')} 待人类把关或带补丁批复）。"
            if res.get("status") == "PENDING_HUMAN_APPROVAL"
            else f"AUTOPILOT《研讨会公报》已落地完成（执行 {len(res.get('executed') or [])} 项，跳过 {len(res.get('skipped') or [])} 项）。"
        ),
        data=res,
    )
