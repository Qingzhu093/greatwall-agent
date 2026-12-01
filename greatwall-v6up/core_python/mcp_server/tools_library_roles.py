"""GreatWall Agent v0.4 中央图书馆三角色工具（external_surveyor / library_chronicler / conference_chair）。

物理分权红线：
1. external_surveyor（唯一联网）：绝对物理禁读任何院内 L3/L2/草稿，仅读写脱敏查新单与外藏 [R###]；
2. library_chronicler（零外网零代码）：读三书架硬账本，发布客观《馆藏生态地图》，Stage 3 组装并原子冻结五件套；
3. conference_chair（零外网零代码）：读置顶极简三卡账本（<6KB）与看板帖流，签发三段式《研讨会公报》。
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from .control_plane.delivery_freeze import export_stage3_deliverables_v03
from .control_plane.wave_engine import (
    append_conference_statement,
    build_wave_hard_ledger,
    submit_wave_verdict_decision,
)
from .control_plane.wave_ledger import (
    compact_conference_participants,
    compact_hard_ledger,
    fit_conference_first_screen,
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

_MAX_ARCHIVE_MAP_CHARS = 2500
_MIN_ARCHIVE_MAP_CHARS = 80
_DOSSIER_HARD_LEDGER_BUDGET = 4200


def _loads_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


# ============================================================================
# 1. external_surveyor（2 个：唯一可连外网，物理零院内成果泄露）
# ============================================================================
def tool_get_survey_requests(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str = "ALL",
) -> dict[str, Any]:
    """仅返回脱敏后的外部查新请求（含 deepen_ref_id 定向深化指针）与已有外藏 [R###] 轻量目录。"""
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
            f"现有 {len(reqs)} 条待采编外部查新请求与 {len(ext_cards)} 张外藏 [R###] 索引（严格物理隔离院内成果）。"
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
    """入库单卡单文献外藏参考卡 [R###]（CARD_PUBLISHED）或对不存在来源诚实结案（UNAVAILABLE_REPORT）。"""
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
                f"已诚实结案 {len(closed_reqs)} 条无解查新单（未插伪卡）。" if closed_reqs else "已如实记录自驱采编不可得报告（未插伪卡）。"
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
            (rid, question_id, str(title or "").strip(), abs_clean, pre_clean, form_clean, read_depth, support_scope, cit_clean, now),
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
            ref_list = _loads_list(existing_req["fulfilled_ref_ids_json"])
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
# 2. library_chronicler（3 个：零外网零代码，三书架快照 + 生态地图 + Stage 3 冻结终稿）
# ============================================================================
def tool_get_chronicler_snapshot(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str = "ALL",
    conference_id: str | None = None,
) -> dict[str, Any]:
    """零外网只读拉取三书架硬账本：在役 CORE L3、L2 反例、外藏 [R###] 与最新《馆藏生态地图》。"""
    enforce_role_tool_permission(conn, caller_role, "get_chronicler_snapshot", session_id=session_id)
    qf = str(question_id or "ALL").strip()
    p0 = conn.execute("SELECT * FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    where_q = "" if qf.upper() == "ALL" else " AND question_id = ?"
    q_args: tuple[Any, ...] = () if qf.upper() == "ALL" else (qf,)

    l3 = [
        dict(r)
        for r in conn.execute(
            f"""
            SELECT entry_id, question_id, l3_entry_kind, goal_coverage, entry_tier,
                   superseded_by_entry_id, updates_baseline, verified_spec_revision,
                   author_family_id, author_node_id, title, abstract_md, exact_verified_scope_md,
                   rigor_score, novelty_score, significance_score, overall_score, capsule_dir_abs_path
            FROM internal_research_ledger
            WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1{where_q}
            ORDER BY question_id, entry_id
            """,
            q_args,
        ).fetchall()
    ]
    core_l3 = [
        r for r in l3 if str(r["entry_tier"] or "CORE") == "CORE" and not str(r["superseded_by_entry_id"] or "").strip()
    ]
    l2 = [
        dict(r)
        for r in conn.execute(
            f"""
            SELECT entry_id, question_id, l2_category, title, abstract_md, exact_refuted_scope_md, created_at
            FROM internal_research_ledger
            WHERE ledger_type = 'L2_FAILURE_RECORD' AND is_active = 1{where_q}
            ORDER BY question_id, entry_id
            """,
            q_args,
        ).fetchall()
    ]
    ext = [
        dict(r)
        for r in conn.execute(
            f"""
            SELECT ref_id, question_id, title, abstract_md, exact_preconditions_md,
                   read_depth, support_scope, source_citation
            FROM external_literature_cards WHERE 1=1{where_q} ORDER BY ref_id
            """,
            q_args,
        ).fetchall()
    ]
    gaps = [
        dict(r)
        for r in conn.execute(
            f"""
            SELECT gap_id, question_id, blocked_family_id, formal_statement_md, created_at
            FROM open_lemma_gaps
            WHERE status = 'OPEN' AND gap_tier = 'LOAD_BEARING'{where_q}
            ORDER BY question_id, created_at ASC
            """,
            q_args,
        ).fetchall()
    ]
    archive_maps = [
        dict(r)
        for r in conn.execute(
            f"""
            SELECT map_id, question_id, revision, archive_map_md, cited_entry_ids_json, trigger_reason, created_at
            FROM subproblem_archive_maps
            WHERE (? = 'ALL' OR question_id = ?)
            ORDER BY question_id, revision DESC
            """,
            (qf, qf),
        ).fetchall()
    ]
    latest_by_q: dict[str, dict[str, Any]] = {}
    for m in archive_maps:
        latest_by_q.setdefault(str(m["question_id"]), m)
    conf = None
    if conference_id:
        crow = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
        if crow:
            conf = dict(crow)
    hard_ledger = build_wave_hard_ledger(conn, qf) if qf.upper() != "ALL" else None

    return build_tool_receipt(
        conn=conn,
        tool_name="get_chronicler_snapshot",
        question_id=qf,
        next_step_guidance=(
            "请据三书架硬账本（在役 CORE L3 / L2 反例 / 外藏 R###）撰写客观《馆藏生态地图》并调 publish_archive_map 发布，"
            "或汇编 Stage 3 终稿与不可变论文胶囊套件（严禁凭空编造未核验结论）。"
        ),
        data={
            "goal_and_completion_md": str(p0["goal_and_completion_md"]) if p0 else "",
            "required_questions": _loads_list(p0["subquestions_json"]) if p0 else [],
            "hard_ledger": hard_ledger,
            "conference": conf,
            "core_l3_verified": core_l3,
            "superseded_l3": [r for r in l3 if r not in core_l3],
            "l2_failures": l2,
            "external_literature": ext,
            "open_lemma_gaps": gaps,
            "latest_archive_maps": list(latest_by_q.values()),
            "archive_map_history": archive_maps[:10],
        },
    )


def _verify_cited_entry_ids(conn: sqlite3.Connection, question_id: str, cited: list[str]) -> list[str]:
    """核验《馆藏生态地图》引用的条目编号实存（L3/L2 条目或外藏 [R###]）。"""
    clean = list(dict.fromkeys(str(c).strip() for c in (cited or []) if str(c).strip()))
    missing: list[str] = []
    for eid in clean:
        row = conn.execute(
            """
            SELECT question_id FROM internal_research_ledger WHERE entry_id = ? AND is_active = 1
            UNION ALL
            SELECT question_id FROM external_literature_cards WHERE ref_id = ?
            """,
            (eid, eid),
        ).fetchone()
        if row is None:
            missing.append(eid)
        elif str(row["question_id"]) not in (question_id, "ALL"):
            missing.append(f"{eid}(跨子题)")
    if missing:
        raise FailClosedError(ERR_INVALID_INPUT, f"《馆藏生态地图》引用了不存在的条目编号: {missing}")
    return clean


def tool_publish_archive_map(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    archive_map_md: str,
    cited_entry_ids: list[str],
    trigger_reason: str = "REFRESH_ARCHIVE_MAP",
    conference_id: str | None = None,
) -> dict[str, Any]:
    """发布或刷新子题客观《馆藏生态地图》（单正文 80–2500 字，引用编号须实存）。"""
    enforce_role_tool_permission(conn, caller_role, "publish_archive_map", session_id=session_id)
    qid = str(question_id or "").strip()
    if conn.execute("SELECT 1 FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone() is None:
        raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid!r} 不存在")
    text = str(archive_map_md or "").strip()
    if not _MIN_ARCHIVE_MAP_CHARS <= len(text) <= _MAX_ARCHIVE_MAP_CHARS:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"archive_map_md 须为 {_MIN_ARCHIVE_MAP_CHARS}–{_MAX_ARCHIVE_MAP_CHARS} 字（实收 {len(text)} 字）",
        )
    cited = _verify_cited_entry_ids(conn, qid, list(cited_entry_ids or []))
    reason = str(trigger_reason or "REFRESH_ARCHIVE_MAP").strip() or "REFRESH_ARCHIVE_MAP"
    now = utc_now_iso()
    conf_id = str(conference_id or "").strip()

    with rw_immediate_tx(conn):
        new_rev = (
            int(
                conn.execute(
                    "SELECT COALESCE(MAX(revision), 0) AS m FROM subproblem_archive_maps WHERE question_id = ?",
                    (qid,),
                ).fetchone()["m"]
                or 0
            )
            + 1
        )
        map_id = f"map_{qid.lower()}_r{new_rev}"
        conn.execute(
            """
            INSERT INTO subproblem_archive_maps(
                map_id, question_id, revision, archive_map_md, cited_entry_ids_json, trigger_reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (map_id, qid, new_rev, text, json.dumps(cited, ensure_ascii=False), reason, now),
        )
        linked = False
        if conf_id:
            cur = conn.execute(
                "UPDATE wave_conferences SET linked_archive_map_id = ? WHERE conference_id = ? AND question_id = ?",
                (map_id, conf_id, qid),
            )
            linked = cur.rowcount > 0
            if not linked:
                raise FailClosedError(ERR_NOT_FOUND, f"研讨会 {conf_id!r} 不存在或不属于子题 {qid!r}")

    return build_tool_receipt(
        conn=conn,
        tool_name="publish_archive_map",
        question_id=qid,
        next_step_guidance=(
            f"《馆藏生态地图》{map_id}（v{new_rev}，{len(text)}/{_MAX_ARCHIVE_MAP_CHARS} 字，引用 {len(cited)} 条）已发布"
            + (f"，并回写研讨会 {conf_id} 的 linked_archive_map_id" if linked else "")
            + "。"
        ),
        data={
            "map_id": map_id,
            "question_id": qid,
            "revision": new_rev,
            "trigger_reason": reason,
            "cited_entry_ids": cited,
            "linked_conference_id": conf_id or None,
            "linked_applied": linked,
        },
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
# 3. conference_chair（3 个）+ lineage_companion 研讨会发言（1 个）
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
    """拉取研讨会置顶极简三卡账本（hard_ledger 首键，三卡 + 参会概览首屏 <6KB）、生态地图与看板帖流。"""
    enforce_role_tool_permission(conn, caller_role, "get_conference_dossier", session_id=session_id)
    conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
    qid = str(conf["question_id"])
    hard_ledger = compact_hard_ledger(build_wave_hard_ledger(conn, qid), max_bytes=_DOSSIER_HARD_LEDGER_BUDGET)
    board_state = json.loads(conf["board_state_json"] or "{}")
    comm_json = json.loads(conf["communique_json"] or "{}")
    comm_public = str(conf["communique_public_md"] or "")
    participants = _loads_list(conf["participant_nodes_json"])
    participants_compact = compact_conference_participants(conn, qid, participants)
    agenda_obj = json.loads(conf["agenda_json"] or "{}")
    if isinstance(agenda_obj, dict):
        # 修 M-20：严禁把未压缩 hard_ledger 经 agenda_json 重复塞入主席首屏
        agenda_obj.pop("hard_ledger", None)
    archive_map_row = conn.execute(
        """
        SELECT map_id, revision, archive_map_md FROM subproblem_archive_maps
        WHERE question_id = ? ORDER BY revision DESC LIMIT 1
        """,
        (qid,),
    ).fetchone()
    archive_map_md = str(archive_map_row["archive_map_md"] or "") if archive_map_row is not None else ""
    st = str(conf["status"])
    if st in ("CHAIR_MODERATION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL"):
        guidance = "请审阅共享看板全部自由挂帖与跟帖，调用 moderate_conference_round 选择 CONTINUE_DEBATE（点名 1–3 名末端追辩，至多 3 轮）或 CONVERGE_TO_COMMUNIQUE 收敛直入 ADJUDICATING。"
    elif st == "ADJUDICATING":
        guidance = "请对照极简三卡账本（活跃流派演进轨迹、未测种子池、结题与饱和信号）与看板帖流，调用 submit_conference_verdict 签发三段式《研讨会公报》。"
    elif st == "FOLLOWUP_DEBATE":
        guidance = "当前处于定向追辩轮次，等待被点名末端通过 submit_conference_statement 回复后自动返回 CHAIR_MODERATION。"
    else:
        guidance = f"研讨会当前状态为 {st}，请结合极简三卡账本与确定性和状态盘跟进。"

    conference_meta: dict[str, Any] = {
        "conference_id": str(conf["conference_id"]),
        "question_id": qid,
        "wave_no": int(conf["wave_no"]),
        "status": st,
        "agenda": agenda_obj,
        "human_agenda_md": str(conf["human_agenda_md"] or "")[:400],
        "human_review_notes_md": str(conf["human_review_notes_md"] or "")[:400],
        "convergence_mode": conf["convergence_mode"],
        "linked_archive_map_id": conf["linked_archive_map_id"],
        "archive_map_meta": (
            {
                "map_id": str(archive_map_row["map_id"]),
                "revision": int(archive_map_row["revision"]),
                "chars": len(archive_map_md),
            }
            if archive_map_row is not None
            else None
        ),
        "minutes_md": str(conf["minutes_md"] or "")[:500],
        "communique_public_md": comm_public[:500] if comm_public else "",
        "first_screen_bytes": 0,
    }
    first_screen_bytes = fit_conference_first_screen(hard_ledger, conference_meta, participants_compact)
    conference_meta["first_screen_bytes"] = first_screen_bytes
    # 再校准计入 first_screen_bytes 数字本身后的真实字节数
    conference_meta["first_screen_bytes"] = len(
        json.dumps(
            {
                "hard_ledger": hard_ledger,
                "conference_meta": conference_meta,
                "participants_compact": participants_compact,
            },
            ensure_ascii=False,
        ).encode("utf-8")
    )

    # 修 B-01 / M-20：hard_ledger 置首，置顶三块（hard_ledger + conference_meta + participants_compact）严格 <6KB；
    # 完整 archive_map_md 紧随首屏之后供主席精读，board_posts 殿后
    data: dict[str, Any] = {
        "hard_ledger": hard_ledger,
        "conference_meta": conference_meta,
        "participants_compact": participants_compact,
        "archive_map_md": archive_map_md,
        "board_posts": {
            "board_state": board_state,
            "critiques_ledger": _loads_list(conf["critiques_ledger_json"]),
            "peer_takeaways": json.loads(conf["peer_takeaways_json"] or "{}"),
            "communique": comm_json,
        },
    }
    return build_tool_receipt(
        conn=conn,
        tool_name="get_conference_dossier",
        question_id=qid,
        next_step_guidance=guidance,
        data=data,
    )


def tool_record_conference_minutes(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    conference_id: str,
    minutes_md: str,
) -> dict[str, Any]:
    """兼容保留：圆桌交锋纪要落盘并切 SURVEY_REFRESHING（仅旧链式流程使用）。"""
    enforce_role_tool_permission(conn, caller_role, "record_conference_minutes", session_id=session_id)
    clean_min = minutes_md.strip()
    if not 30 <= len(clean_min) <= 6000:
        raise FailClosedError(ERR_INVALID_INPUT, f"圆桌纪要当前 {len(clean_min)} 字，须为 30–6000 字，请调整后重交")
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (conference_id,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"圆桌会议 {conference_id!r} 不存在")
        if str(conf["status"]) not in ("ROUND_1_CRITIQUE", "ROUND_2_REBUTTAL"):
            raise FailClosedError(ERR_LOCKED, f"会议 {conference_id!r} 状态为 {conf['status']}，不可落盘第 2 拍纪要")
        participants = _loads_list(conf["participant_nodes_json"])
        branch_by_node = {str(p.get("node_id")): str(p.get("branch_id") or "") for p in participants if isinstance(p, dict)}
        takeaways: dict[str, list[dict[str, Any]]] = {b: [] for b in branch_by_node.values() if b}
        for statement in _loads_list(conf["critiques_ledger_json"]):
            if int(statement.get("round", 0) or 0) < 2:
                continue
            branches = {branch_by_node.get(str(n), "") for n in (statement.get("target_node_ids") or [])}
            if statement.get("speech_act") == "CONFIRM_TAKEAWAY":
                branches.add(branch_by_node.get(str(statement.get("node_id")), ""))
            for branch in branches:
                if branch:
                    takeaways[branch].append(statement)
        conn.execute(
            "UPDATE wave_conferences SET minutes_md = ?, peer_takeaways_json = ?, status = 'SURVEY_REFRESHING' WHERE conference_id = ?",
            (clean_min, json.dumps(takeaways, ensure_ascii=False), conference_id),
        )
    return build_tool_receipt(
        conn=conn,
        tool_name="record_conference_minutes",
        question_id=str(conf["question_id"]),
        next_step_guidance="第 2 拍圆桌交锋纪要已落盘并切至 SURVEY_REFRESHING。",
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
        participants = _loads_list(conf["participant_nodes_json"])
        valid_node_ids = {str(p.get("node_id") or "") for p in participants if isinstance(p, dict)}
        board_state = json.loads(conf["board_state_json"] or "{}")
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
        for stmt in _loads_list(conf["critiques_ledger_json"]):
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
        next_step_guidance="讨论已收敛并直切 ADJUDICATING，请在下一拍调用 submit_conference_verdict 签发三段式《研讨会公报》。",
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
    human_review_notes_md: str = "",
    ambiguous_spec_alert_md: str = "",
) -> dict[str, Any]:
    enforce_role_tool_permission(conn, caller_role, "submit_conference_verdict", session_id=session_id)
    res = submit_wave_verdict_decision(
        conn,
        workspace_root=workspace_root,
        conference_id=conference_id,
        verdict_payload={
            "actions": list(actions) if isinstance(actions, list) else [],
            "rationale_md": rationale_md,
            "communique_public_md": communique_public_md,
            "tree_mandates": tree_mandates or {},
            "node_takeaways": node_takeaways or {},
            "ambiguous_spec_alert_md": ambiguous_spec_alert_md,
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
