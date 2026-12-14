"""GreatWall Agent v0.4.3 双路径多篇独立专题综述引擎（按需触发 × 研讨会后汇流）。

核心原则：
1. 图书馆概览 `get_library_overview` 彻底回归类 GitHub 实时轻索引（仅展示专题综述清单，绝不塞万字正文）；
2. 同子题下允许同时存在多篇不同 `topic_slug` 的独立专题综述（`SURVEY-###`），互不覆盖；
   仅对同一 `topic_slug` 迭代更新时递增 `revision` 并将旧版置 `SUPERSEDED`；
3. 支持两条并行产生路径：
   - 路径 A (`ON_DEMAND_TOPIC`)：`explorer`(37%+) / `lineage_companion` / `conference_chair` / `gw_chief` 调 `request_topic_survey` 异步发起；
   - 路径 B (`POST_CONFERENCE_SYNTHESIS`)：每波脉冲研讨会结案自动入队 `RUN_TOPIC_SURVEY`（兼容 `REFRESH_ARCHIVE_MAP`）触发。
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Any

from .control_plane.effects_outbox import enqueue_runtime_effect
from .control_plane.tree_frontier import resolve_library_access_tier
from .db_schema import (
    ALLOWED_SURVEY_KINDS,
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
    load_runtime_config,
    next_prefixed_id,
)

_MIN_SURVEY_CHARS = 80
_SLUG_RE = re.compile(r"[^a-zA-Z0-9_\u4e00-\u9fff-]+")


def _normalize_topic_slug(raw: str) -> str:
    cleaned = _SLUG_RE.sub("_", str(raw or "").strip().lower()).strip("_-")
    return (cleaned or "global_landscape")[:48]


def _verify_cited_entry_ids(conn: sqlite3.Connection, question_id: str, cited_ids: list[str]) -> list[str]:
    clean: list[str] = []
    seen: set[str] = set()
    for raw in cited_ids or []:
        cid = str(raw or "").strip()
        if not cid or cid in seen:
            continue
        seen.add(cid)
        in_int = conn.execute(
            "SELECT 1 FROM internal_research_ledger WHERE entry_id = ? AND is_active = 1 AND (? = 'ALL' OR question_id = ?)",
            (cid, question_id, question_id),
        ).fetchone()
        in_ext = conn.execute(
            "SELECT 1 FROM external_literature_cards WHERE ref_id = ? AND (? = 'ALL' OR question_id = ? OR question_id = 'ALL')",
            (cid, question_id, question_id),
        ).fetchone()
        in_sur = conn.execute(
            "SELECT 1 FROM library_surveys WHERE survey_id = ?",
            (cid,),
        ).fetchone()
        in_gap = conn.execute(
            "SELECT 1 FROM open_lemma_gaps WHERE gap_id = ? AND (? = 'ALL' OR question_id = ?)",
            (cid, question_id, question_id),
        ).fetchone()
        if in_int is None and in_ext is None and in_sur is None and in_gap is None:
            raise FailClosedError(ERR_INVALID_INPUT, f"综述引用编号 {cid!r} 在本子题馆藏中不存在")
        clean.append(cid)
    return clean


def list_active_surveys_for_question(
    conn: sqlite3.Connection, question_id: str, limit: int = 12
) -> list[dict[str, Any]]:
    """返回子题在役多篇专题综述紧凑目录（零正文，专供 get_library_overview 与研讨会轻索引）。"""
    tables = {
        str(r["name"])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "library_surveys" not in tables:
        return []
    rows = conn.execute(
        """
        SELECT survey_id, question_id, topic_slug, survey_kind, revision, title,
               one_line_summary, linked_conference_id, created_at
        FROM library_surveys
        WHERE question_id = ? AND status = 'ACTIVE'
        ORDER BY created_at DESC, survey_id DESC
        LIMIT ?
        """,
        (str(question_id), max(1, min(30, int(limit or 12)))),
    ).fetchall()
    return [
        {
            "survey_id": str(r["survey_id"]),
            "question_id": str(r["question_id"]),
            "topic_slug": str(r["topic_slug"]),
            "survey_kind": str(r["survey_kind"]),
            "revision": int(r["revision"] or 1),
            "title": str(r["title"] or "")[:120],
            "one_line_summary": str(r["one_line_summary"] or "")[:180],
            "linked_conference_id": r["linked_conference_id"],
            "created_at": str(r["created_at"] or ""),
        }
        for r in rows
    ]


def fetch_library_survey_entry(conn: sqlite3.Connection, survey_id: str) -> dict[str, Any] | None:
    """按 SURVEY-### 编号读取单篇专题综述完整正文。"""
    row = conn.execute(
        "SELECT * FROM library_surveys WHERE survey_id = ?",
        (str(survey_id or "").strip(),),
    ).fetchone()
    if row is None:
        return None
    d = dict(row)
    try:
        d["cited_entry_ids"] = json.loads(d.get("cited_entry_ids_json") or "[]")
    except Exception:
        d["cited_entry_ids"] = []
    return d


def tool_request_topic_survey(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    topic_slug: str,
    focus_md: str,
    seed_entry_ids: list[str] | None = None,
    node_id: str = "",
) -> dict[str, Any]:
    """路径 A：按需发起一篇针对特定科学子领域的异步专题综述请求，并入队 RUN_TOPIC_SURVEY。"""
    enforce_role_tool_permission(
        conn, caller_role, "request_topic_survey", session_id=session_id, node_id=node_id or None
    )
    qid = str(question_id or "").strip()
    if conn.execute("SELECT 1 FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone() is None:
        raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid!r} 不存在")

    nid = str(node_id or "").strip()
    if caller_role == "explorer":
        if not nid:
            raise FailClosedError(ERR_INVALID_INPUT, "explorer 发起按需专题综述须提供有效 node_id")
        nrow = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
        if nrow is None:
            raise FailClosedError(ERR_NOT_FOUND, f"节点 {nid!r} 不存在")
        access = resolve_library_access_tier(conn, caller_role=caller_role, node_row=nrow)
        if not access["allow_full_overview"]:
            raise FailClosedError(
                ERR_LOCKED,
                f"当前查馆层级 {access['tier']} 尚未解锁全馆，完成 37% 外部专家反思后方可按需发起跨树专题综述",
            )

    slug = _normalize_topic_slug(topic_slug)
    focus = str(focus_md or "").strip()
    if len(focus) < 10:
        raise FailClosedError(ERR_INVALID_INPUT, "focus_md 至少 10 字，请明确本次专题综述想厘清的科学问题或对比维度")
    clean_seeds = [str(x).strip() for x in (seed_entry_ids or []) if str(x).strip()][:24]
    now = utc_now_iso()

    with rw_immediate_tx(conn):
        dup = conn.execute(
            "SELECT req_id FROM topic_survey_requests WHERE question_id = ? AND topic_slug = ? AND status = 'PENDING' LIMIT 1",
            (qid, slug),
        ).fetchone()
        if dup is not None:
            return build_tool_receipt(
                conn=conn,
                tool_name="request_topic_survey",
                question_id=qid,
                node_id=nid or None,
                next_step_guidance=f"同专题 `{slug}` 已有待处理综述请求 {dup['req_id']}，已自动合并防重复排队。",
                data={"req_id": str(dup["req_id"]), "topic_slug": slug, "deduplicated": True},
            )
        req_id = f"tsr_{uuid.uuid4().hex[:10]}"
        conn.execute(
            """
            INSERT INTO topic_survey_requests(
                req_id, question_id, requester_role, requester_node_id, topic_slug,
                focus_md, seed_entry_ids_json, status, fulfilled_survey_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', NULL, ?, ?)
            """,
            (req_id, qid, caller_role, nid or None, slug, focus[:2000], json.dumps(clean_seeds, ensure_ascii=False), now, now),
        )
        enqueue_runtime_effect(
            conn,
            effect_key=f"topic_survey:{qid}:{slug}:{req_id}",
            kind="RUN_TOPIC_SURVEY",
            target_type="QUESTION",
            target_id=qid,
            payload={
                "question_id": qid,
                "survey_kind": "ON_DEMAND_TOPIC",
                "topic_slug": slug,
                "request_id": req_id,
                "focus_md": focus[:1200],
                "seed_entry_ids": clean_seeds,
                "trigger_reason": "ON_DEMAND_TOPIC_REQUEST",
            },
        )

    return build_tool_receipt(
        conn=conn,
        tool_name="request_topic_survey",
        question_id=qid,
        node_id=nid or None,
        next_step_guidance=(
            f"已入队按需专题综述请求 {req_id}（专题 `{slug}`）。完成后将生成独立 `SURVEY-###` 并在 `get_library_overview` 目录中浮现，可随时按需精读。"
        ),
        data={"req_id": req_id, "question_id": qid, "topic_slug": slug, "status": "PENDING"},
    )


def tool_publish_topic_survey(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str,
    topic_slug: str,
    title: str,
    one_line_summary: str,
    body_md: str,
    cited_entry_ids: list[str],
    survey_kind: str = "POST_CONFERENCE_SYNTHESIS",
    conference_id: str | None = None,
    request_id: str | None = None,
    trigger_reason: str = "RUN_TOPIC_SURVEY",
) -> dict[str, Any]:
    """双路径发布或迭代独立专题综述 [SURVEY-###]（按需专题综述 / 研讨会后汇流综述）。"""
    enforce_role_tool_permission(conn, caller_role, "publish_topic_survey", session_id=session_id)
    qid = str(question_id or "").strip()
    if conn.execute("SELECT 1 FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone() is None:
        raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid!r} 不存在")

    kind_u = str(survey_kind or "POST_CONFERENCE_SYNTHESIS").strip().upper()
    if kind_u not in ALLOWED_SURVEY_KINDS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 survey_kind={survey_kind!r}，仅允许 {sorted(ALLOWED_SURVEY_KINDS)}")

    cfg = load_runtime_config()
    soft_chars = int(cfg.get("max_topic_survey_soft_chars", cfg.get("max_archive_map_soft_chars", 8000)) or 8000)
    hard_chars = max(2000, min(24000, int(cfg.get("max_topic_survey_chars", cfg.get("max_archive_map_chars", 24000)) or 24000)))

    text = str(body_md or "").strip()
    if len(text) < _MIN_SURVEY_CHARS:
        raise FailClosedError(ERR_INVALID_INPUT, f"专题综述正文至少 {_MIN_SURVEY_CHARS} 字（实收 {len(text)} 字）")
    if len(text) > hard_chars:
        raise FailClosedError(ERR_INVALID_INPUT, f"专题综述正文内容过长（倡导 <= {soft_chars} 字），请精简聚焦后重提交")
    slug = _normalize_topic_slug(topic_slug)
    clean_title = str(title or "").strip()[:120]
    if len(clean_title) < 4:
        raise FailClosedError(ERR_INVALID_INPUT, "title 至少 4 字，请给出清晰的专题综述标题")
    clean_one = str(one_line_summary or "").strip()[:200] or clean_title
    cited = _verify_cited_entry_ids(conn, qid, list(cited_entry_ids or []))
    now = utc_now_iso()
    conf_id = str(conference_id or "").strip()
    req_id = str(request_id or "").strip()

    with rw_immediate_tx(conn):
        prev_rev = int(
            conn.execute(
                "SELECT COALESCE(MAX(revision), 0) AS m FROM library_surveys WHERE question_id = ? AND topic_slug = ?",
                (qid, slug),
            ).fetchone()["m"]
            or 0
        )
        new_rev = prev_rev + 1
        survey_id = next_prefixed_id(conn, "library_surveys", "survey_id", "SURVEY-")
        if prev_rev > 0:
            conn.execute(
                "UPDATE library_surveys SET status = 'SUPERSEDED' WHERE question_id = ? AND topic_slug = ? AND status = 'ACTIVE'",
                (qid, slug),
            )
        is_s1_memo = slug.endswith("_session1_memo")
        is_s1_brief = slug.endswith("_session1_brief")
        survey_status = "SUPERSEDED" if is_s1_brief else "ACTIVE"
        conn.execute(
            """
            INSERT INTO library_surveys(
                survey_id, question_id, topic_slug, survey_kind, revision,
                title, one_line_summary, body_md, cited_entry_ids_json,
                linked_conference_id, linked_request_id, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                survey_id,
                qid,
                slug,
                kind_u,
                new_rev,
                clean_title,
                clean_one,
                text,
                json.dumps(cited, ensure_ascii=False),
                conf_id or None,
                req_id or None,
                survey_status,
                now,
            ),
        )

        # 同步维护旧表 subproblem_archive_maps 兼容视图：会议中途的备忘录/轻导引绝不覆盖全景地图
        map_id: str | None = None
        if not (is_s1_memo or is_s1_brief):
            map_rev = int(
                conn.execute(
                    "SELECT COALESCE(MAX(revision), 0) AS m FROM subproblem_archive_maps WHERE question_id = ?",
                    (qid,),
                ).fetchone()["m"]
                or 0
            ) + 1
            map_id = f"map_{qid.lower()}_r{map_rev}"
            conn.execute(
                """
                INSERT INTO subproblem_archive_maps(
                    map_id, question_id, revision, archive_map_md, cited_entry_ids_json, trigger_reason, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (map_id, qid, map_rev, text, json.dumps(cited, ensure_ascii=False), str(trigger_reason or kind_u), now),
            )

        linked_conf = False
        if kind_u == "POST_CONFERENCE_SYNTHESIS" and not is_s1_brief:
            if not conf_id:
                s1_wait = conn.execute(
                    "SELECT conference_id FROM wave_conferences WHERE question_id = ? AND status = 'SESSION1_MINUTES' ORDER BY wave_no DESC LIMIT 1",
                    (qid,),
                ).fetchone()
                if s1_wait is not None:
                    conf_id = str(s1_wait["conference_id"])
            if not conf_id:
                unlinked = conn.execute(
                    "SELECT conference_id FROM wave_conferences WHERE question_id = ? AND status = 'COMPLETED' AND linked_survey_id IS NULL ORDER BY wave_no DESC LIMIT 1",
                    (qid,),
                ).fetchone()
                conf_id = str(unlinked["conference_id"]) if unlinked is not None else ""
            if conf_id:
                cur = conn.execute(
                    "UPDATE wave_conferences SET linked_survey_id = ?, linked_archive_map_id = COALESCE(?, linked_archive_map_id) WHERE conference_id = ? AND question_id = ?",
                    (survey_id, map_id, conf_id, qid),
                )
                linked_conf = cur.rowcount > 0

        if req_id:
            conn.execute(
                "UPDATE topic_survey_requests SET status = 'FULFILLED', fulfilled_survey_id = ?, updated_at = ? WHERE req_id = ?",
                (survey_id, now, req_id),
            )
            conn.execute(
                "UPDATE runtime_effects SET status = 'DONE', completed_at = COALESCE(completed_at, ?), updated_at = ? WHERE kind = 'RUN_TOPIC_SURVEY' AND effect_key LIKE ? AND status IN ('PENDING', 'RUNNING')",
                (now, now, f"%:{req_id}"),
            )
        else:
            # 会后路径同事务幂等关闭该子题在途会后/批触发综述 Outbox，杜绝重启重编（不误关按需专题综述单）
            conn.execute(
                """
                UPDATE runtime_effects
                SET status = 'DONE', completed_at = COALESCE(completed_at, ?), updated_at = ?
                WHERE kind IN ('REFRESH_ARCHIVE_MAP', 'RUN_TOPIC_SURVEY')
                  AND target_id = ?
                  AND status IN ('PENDING', 'RUNNING')
                  AND (effect_key LIKE 'topic_survey:%:wave:%' OR effect_key NOT LIKE 'topic_survey:%')
                """,
                (now, now, qid),
            )

    session1_advanced = False
    session1_memo_saved = False
    if conf_id:
        c_row = conn.execute("SELECT status FROM wave_conferences WHERE conference_id = ?", (conf_id,)).fetchone()
        if c_row is not None and str(c_row["status"] or "") == "SESSION1_MINUTES":
            from .control_plane.wave_poster_state import (
                record_session1_memo_only,
                record_session1_minutes_and_advance,
            )

            if slug.endswith("_session1_memo"):
                memo_res = record_session1_memo_only(
                    conn, conference_id=conf_id, memo_md=text, survey_id=survey_id
                )
                session1_memo_saved = bool(memo_res.get("memo_recorded"))
            else:
                adv_res = record_session1_minutes_and_advance(
                    conn,
                    conference_id=conf_id,
                    minutes_md=text,
                    survey_id=survey_id,
                    is_session2_brief=slug.endswith("_session1_brief"),
                )
                session1_advanced = bool(adv_res.get("transitioned"))

    if session1_advanced:
        tail_guide = " 已落盘《第二场互补轻导引》并将会议自动推进至 SESSION2_R1_POSTERS。"
    elif session1_memo_saved:
        tail_guide = " 已归档第一份《第一场详尽备忘录》（专供图书馆与独立算力小局）；待发布第二份《第二场互补轻导引》后将自动开启第二场。"
    else:
        tail_guide = ""

    return build_tool_receipt(
        conn=conn,
        tool_name="publish_topic_survey",
        question_id=qid,
        next_step_guidance=(
            f"专题综述 `{survey_id}`（专题 `{slug}` v{new_rev} · {kind_u} · {len(text)} 字 · 引用 {len(cited)} 条）已发布并自动同步至图书馆轻索引。"
            + tail_guide
        ),
        data={
            "survey_id": survey_id,
            "map_id": map_id,
            "question_id": qid,
            "topic_slug": slug,
            "survey_kind": kind_u,
            "revision": new_rev,
            "title": clean_title,
            "one_line_summary": clean_one,
            "cited_entry_ids": cited,
            "linked_conference_id": conf_id or None,
            "linked_conference_applied": linked_conf,
            "session1_memo_saved": session1_memo_saved,
            "session1_minutes_advanced": session1_advanced,
            "linked_request_id": req_id or None,
        },
    )
