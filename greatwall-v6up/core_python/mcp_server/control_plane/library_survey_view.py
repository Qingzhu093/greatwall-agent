"""GreatWall Agent v0.4.2 图书馆定期增量综述视图、外藏覆盖度矩阵与大体量两层 Markdown 渲染。

核心职责：
1. `build_chronicler_compact_snapshot`：为编年史官提供严格 < 18 KB 的无截断全局快照
   （上一版综述底稿 + 本波 Delta + 全量紧凑索引 + 外藏 [R###] 覆盖度空白矩阵 + 核心依赖边）；
2. `read_chronicler_items_batch`：按需分批精读 L3 / L2 / R / GAP / 研讨会帖文全文（单次 < 36 KB）；
3. `render_library_overview_md_v042`：两层调用第一层纯净 Markdown 视图（按学派分组 + 目录行直露 `API:` 签名 + 分层悬赏池）。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db_schema import ERR_INVALID_INPUT, ERR_NOT_FOUND, FailClosedError

_MAX_BATCH_BYTES = 36000


def _loads_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _compact_one_line(text: Any, max_chars: int) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= max_chars:
        return s
    return s[: max(10, max_chars - 1)].rstrip(" ，,;；:：") + "…"


def extract_capsule_api_one_liner(capsule_api_md: Any, max_chars: int = 84) -> str:
    """从 CAPSULE_API.md 提取真正可调用的模块/函数签名或接口入口，跳过“节点/一句话/学派”等背景元信息行。"""
    raw = str(capsule_api_md or "").strip()
    if not raw:
        return ""
    import re as _re

    meta_skip_re = _re.compile(
        r"^(?:节点|一句话|学派|子题|口径|模拟器|证据级|时间|日期|状态|作者|版本|CAPSULE_API)\b",
        _re.IGNORECASE,
    )
    code_sig_re = _re.compile(
        r"(?:\b(?:def|class|async\s+def)\s+[a-zA-Z_][a-zA-Z0-9_]*\s*\([^)]*\)|\bfrom\s+[a-zA-Z0-9_.]+\s+import\s+.+|`[a-zA-Z0-9_./-]+\.py(?:::[a-zA-Z0-9_]+)?`|`[a-zA-Z_][a-zA-Z0-9_./-]*\([^()]{0,60}\)`|[a-zA-Z_][a-zA-Z0-9_]*\.[a-zA-Z_][a-zA-Z0-9_]*\([^()]{0,60}\))"
    )

    sig_candidates: list[str] = []
    prose_candidates: list[str] = []
    fallback_heading = ""
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("```") or stripped.startswith("---"):
            continue
        is_heading = stripped.startswith("#")
        clean = stripped.lstrip("#*- >").replace("**", "").strip()
        if len(clean) < 4:
            continue
        if is_heading:
            if not fallback_heading and not clean.upper().startswith("CAPSULE_API"):
                fallback_heading = clean
            continue
        m_sig = code_sig_re.search(clean)
        if m_sig and not meta_skip_re.match(clean):
            sig_candidates.append(clean)
            if len(sig_candidates) >= 2:
                break
            continue
        if not meta_skip_re.match(clean) and len(clean) >= 8:
            prose_candidates.append(clean)

    if sig_candidates:
        return _compact_one_line("; ".join(sig_candidates), max_chars)
    if prose_candidates:
        return _compact_one_line(prose_candidates[0], max_chars)
    return _compact_one_line(fallback_heading or raw, max_chars)


def build_external_r_coverage_matrix(conn: sqlite3.Connection, question_id: str) -> list[dict[str, Any]]:
    """基于馆藏引用与真实阅读边，确定性计算外藏 [R###] × 院内探索覆盖度对照表。"""
    qf = str(question_id or "ALL").strip()
    where_q = "" if qf.upper() == "ALL" else " AND question_id = ?"
    q_args: tuple[Any, ...] = () if qf.upper() == "ALL" else (qf,)

    ext_rows = conn.execute(
        f"SELECT ref_id, question_id, title, read_depth, support_scope FROM external_literature_cards WHERE 1=1{where_q} ORDER BY ref_id",
        q_args,
    ).fetchall()
    if not ext_rows:
        return []

    led_rows = conn.execute(
        f"""
        SELECT entry_id, ledger_type, entry_tier, superseded_by_entry_id, cited_entries_json
        FROM internal_research_ledger WHERE is_active = 1{where_q}
        """,
        q_args,
    ).fetchall()
    cited_l3_map: dict[str, list[str]] = {}
    cited_l2_map: dict[str, list[str]] = {}
    for lr in led_rows:
        eid = str(lr["entry_id"])
        ltype = str(lr["ledger_type"] or "")
        is_core = ltype == "L3_VERIFIED" and str(lr["entry_tier"] or "CORE") == "CORE" and not str(lr["superseded_by_entry_id"] or "").strip()
        for cid in _loads_list(lr["cited_entries_json"]):
            cstr = str(cid or "").strip()
            if not cstr.startswith("R"):
                continue
            if is_core:
                cited_l3_map.setdefault(cstr, []).append(eid)
            elif ltype == "L2_FAILURE_RECORD":
                cited_l2_map.setdefault(cstr, []).append(eid)

    read_counts: dict[str, int] = {}
    for rr in conn.execute(
        """
        SELECT target_id, COUNT(*) AS cnt FROM epistemic_edges
        WHERE edge_track = 'FACT_LOG' AND edge_type IN ('READ', 'RETRIEVED') AND target_id LIKE 'R%'
        GROUP BY target_id
        """
    ).fetchall():
        read_counts[str(rr["target_id"])] = int(rr["cnt"] or 0)

    matrix: list[dict[str, Any]] = []
    for er in ext_rows:
        rid = str(er["ref_id"])
        l3_hits = cited_l3_map.get(rid, [])
        l2_hits = cited_l2_map.get(rid, [])
        reads = read_counts.get(rid, 0)
        status = "EXPLORED" if (l3_hits or l2_hits) else ("READ_ONLY" if reads > 0 else "UNEXPLORED_MINE")
        item_r: dict[str, Any] = {
            "ref_id": rid,
            "title": _compact_one_line(er["title"], 40),
            "read_depth": str(er["read_depth"] or ""),
            "node_read_count": reads,
            "coverage_status": status,
        }
        if l3_hits:
            item_r["cited_by_core_l3"] = l3_hits[:6]
        if l2_hits:
            item_r["cited_by_l2"] = l2_hits[:4]
        matrix.append(item_r)
    return matrix


def build_chronicler_compact_snapshot(
    conn: sqlite3.Connection,
    question_id: str = "ALL",
    conference_id: str | None = None,
) -> dict[str, Any]:
    """构建单次 <28KB 的编年史官增量综述快照（绝不截断 question_goal_md；详情按需走 read_chronicler_items 分批精读）。"""
    from .wave_board_reader import build_posts_index

    qf = str(question_id or "ALL").strip()
    p0 = conn.execute("SELECT goal_and_completion_md, subquestions_json FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    where_q = "" if qf.upper() == "ALL" else " AND question_id = ?"
    q_args: tuple[Any, ...] = () if qf.upper() == "ALL" else (qf,)

    sub_goal = ""
    if qf.upper() != "ALL":
        srow = conn.execute("SELECT question_goal_md FROM subproblem_runtime_state WHERE question_id = ?", (qf,)).fetchone()
        if srow and str(srow["question_goal_md"] or "").strip():
            sub_goal = str(srow["question_goal_md"]).strip()
    if not sub_goal and p0:
        sub_goal = str(p0["goal_and_completion_md"] or "").strip()

    latest_map_row = (
        conn.execute(
            "SELECT map_id, question_id, revision, archive_map_md, cited_entry_ids_json, trigger_reason, created_at "
            "FROM subproblem_archive_maps WHERE question_id = ? ORDER BY revision DESC LIMIT 1",
            (qf,),
        ).fetchone()
        if qf.upper() != "ALL"
        else None
    )
    previous_survey = dict(latest_map_row) if latest_map_row is not None else None
    since_ts = str(previous_survey["created_at"]) if previous_survey else ""

    l3_rows = conn.execute(
        f"""
        SELECT entry_id, question_id, l3_entry_kind, goal_coverage, entry_tier,
               superseded_by_entry_id, updates_baseline, verified_spec_revision,
               author_family_id, title, overall_score, capsule_api_md, created_at
        FROM internal_research_ledger
        WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1{where_q}
        ORDER BY question_id, entry_id
        """,
        q_args,
    ).fetchall()
    core_index: list[dict[str, Any]] = []
    superseded_index: list[dict[str, Any]] = []
    delta_l3_ids: list[str] = []
    for r in l3_rows:
        is_core = str(r["entry_tier"] or "CORE") == "CORE" and not str(r["superseded_by_entry_id"] or "").strip()
        if is_core:
            item: dict[str, Any] = {
                "entry_id": str(r["entry_id"]),
                "family_id": str(r["author_family_id"] or ""),
                "kind": str(r["l3_entry_kind"] or ""),
                "cov": "FULL" if r["goal_coverage"] == "FULL_GOAL" else "PARTIAL",
                "score": r["overall_score"],
                "title": _compact_one_line(r["title"], 38),
            }
            api_s = extract_capsule_api_one_liner(r["capsule_api_md"], 40)
            if api_s:
                item["api"] = api_s
            core_index.append(item)
        else:
            superseded_index.append(
                {
                    "entry_id": str(r["entry_id"]),
                    "superseded_by": str(r["superseded_by_entry_id"] or ""),
                }
            )
        if not since_ts or str(r["created_at"]) > since_ts:
            delta_l3_ids.append(str(r["entry_id"]))

    l2_rows = conn.execute(
        f"""
        SELECT entry_id, question_id, l2_category, author_family_id, title, created_at
        FROM internal_research_ledger
        WHERE ledger_type = 'L2_FAILURE_RECORD' AND is_active = 1{where_q}
        ORDER BY question_id, entry_id
        """,
        q_args,
    ).fetchall()
    l2_index: list[dict[str, Any]] = []
    delta_l2_ids: list[str] = []
    for r in l2_rows:
        l2_index.append(
            {
                "entry_id": str(r["entry_id"]),
                "cat": str(r["l2_category"] or "REFUTED"),
                "family_id": str(r["author_family_id"] or ""),
                "title": _compact_one_line(r["title"], 38),
            }
        )
        if not since_ts or str(r["created_at"]) > since_ts:
            delta_l2_ids.append(str(r["entry_id"]))

    gap_rows = conn.execute(
        f"""
        SELECT gap_id, question_id, blocked_family_id, gap_tier, formal_statement_md, created_at
        FROM open_lemma_gaps WHERE status = 'OPEN'{where_q}
        ORDER BY CASE WHEN gap_tier = 'LOAD_BEARING' THEN 0 ELSE 1 END, created_at DESC, gap_id DESC
        """,
        q_args,
    ).fetchall()
    lb_gaps = [g for g in gap_rows if str(g["gap_tier"] or "NON_BLOCKING") == "LOAD_BEARING"]
    nb_gaps = [g for g in gap_rows if str(g["gap_tier"] or "NON_BLOCKING") != "LOAD_BEARING"][:15]
    open_gaps = [
        {
            "gap_id": str(g["gap_id"]),
            "gap_tier": str(g["gap_tier"] or "NON_BLOCKING"),
            "family_id": str(g["blocked_family_id"] or "ANY"),
            "statement": _compact_one_line(g["formal_statement_md"], 110),
        }
        for g in (*lb_gaps, *nb_gaps)
    ]

    r_coverage = build_external_r_coverage_matrix(conn, qf)

    core_id_set = {x["entry_id"] for x in core_index}
    dep_edges: list[dict[str, str]] = []
    if core_id_set:
        for er in conn.execute(
            """
            SELECT source_id, target_id, edge_type FROM epistemic_edges
            WHERE edge_track = 'CLAIM_DECLARED' AND edge_type IN ('REQUIRED_PREMISE', 'SUPERSEDES')
            ORDER BY created_at DESC LIMIT 80
            """
        ).fetchall():
            if str(er["source_id"]) in core_id_set or str(er["target_id"]) in core_id_set:
                dep_edges.append(
                    {"src": str(er["source_id"]), "rel": str(er["edge_type"]), "dst": str(er["target_id"])}
                )
            if len(dep_edges) >= 35:
                break

    conf_summary: dict[str, Any] | None = None
    target_cid = str(conference_id or "").strip()
    if not target_cid and qf.upper() != "ALL":
        last_conf = conn.execute(
            "SELECT conference_id, wave_no, status, communique_public_md, board_state_json FROM wave_conferences "
            "WHERE question_id = ? AND status = 'COMPLETED' ORDER BY wave_no DESC LIMIT 1",
            (qf,),
        ).fetchone()
    elif target_cid:
        last_conf = conn.execute(
            "SELECT conference_id, wave_no, status, communique_public_md, board_state_json FROM wave_conferences WHERE conference_id = ?",
            (target_cid,),
        ).fetchone()
    else:
        last_conf = None
    if last_conf is not None:
        bstate = json.loads(last_conf["board_state_json"] or "{}")
        posts = list(bstate.get("posts") or []) if isinstance(bstate, dict) else []
        compact_posts = [
            {
                "post_no": int(p.get("post_no") or 0),
                "round": int(p.get("round") or 0),
                "node_id": str(p.get("node_id") or ""),
                "speech_act": str(p.get("speech_act") or ""),
            }
            for p in posts[-16:]
            if isinstance(p, dict)
        ]
        conf_summary = {
            "conference_id": str(last_conf["conference_id"]),
            "wave_no": int(last_conf["wave_no"]),
            "status": str(last_conf["status"]),
            "communique_preview": _compact_one_line(last_conf["communique_public_md"], 240),
            "posts_count": len(posts),
            "posts_index": compact_posts,
        }

    from ..tools_topic_surveys import list_active_surveys_for_question

    active_surveys = list_active_surveys_for_question(conn, qf, limit=12) if qf.upper() != "ALL" else []
    pending_reqs = [
        dict(r)
        for r in conn.execute(
            f"SELECT req_id, question_id, requester_role, topic_slug, focus_md, seed_entry_ids_json, created_at "
            f"FROM topic_survey_requests WHERE status = 'PENDING'{where_q} ORDER BY created_at ASC LIMIT 8",
            q_args,
        ).fetchall()
    ]

    snap = {
        "question_id": qf,
        "question_goal_md": sub_goal,
        "required_questions": _loads_list(p0["subquestions_json"]) if p0 else [],
        "active_topic_surveys": active_surveys,
        "pending_topic_survey_requests": pending_reqs,
        "previous_survey": previous_survey,
        "wave_delta": {
            "since_created_at": since_ts,
            "new_or_updated_l3_ids": delta_l3_ids,
            "new_l2_ids": delta_l2_ids,
            "latest_conference_id": conf_summary["conference_id"] if conf_summary else None,
        },
        "full_compact_index": {
            "core_l3_count": len(core_index),
            "core_l3": core_index,
            "superseded_l3_count": len(superseded_index),
            "superseded_l3": superseded_index,
            "l2_count": len(l2_index),
            "l2_failures": l2_index,
        },
        "external_r_coverage_matrix": r_coverage,
        "epistemic_dependency_edges": dep_edges,
        "open_lemma_gaps": open_gaps,
        "latest_conference": conf_summary,
    }
    # v0.4.3-alpha.4 生产大库预算保护（< 28 KB，远低于 50 KB Spill 红线，永久禁止截断 question_goal_md）
    budget_bytes = 28000
    def _sz(obj: dict[str, Any]) -> int:
        return len(json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    if _sz(snap) > budget_bytes and isinstance(snap.get("previous_survey"), dict):
        prev_md = str(snap["previous_survey"].get("archive_map_md") or "")
        if len(prev_md) > 1600:
            snap["previous_survey"] = {
                **snap["previous_survey"],
                "archive_map_md": prev_md[:1200] + "\n…[旧综述已节略以守 28KB 快照预算；如需完整全文请调 read_chronicler_items(kind='SURVEY')]…\n" + prev_md[-300:],
                "truncated_in_snapshot": True,
            }
    if _sz(snap) > budget_bytes and isinstance(snap.get("latest_conference"), dict):
        snap["latest_conference"]["posts_index"] = snap["latest_conference"]["posts_index"][-8:]
    if _sz(snap) > budget_bytes:
        snap["full_compact_index"]["superseded_l3"] = [x["entry_id"] for x in superseded_index]
    if _sz(snap) > budget_bytes:
        for item in snap["full_compact_index"]["core_l3"]:
            item.pop("api", None)
            item["title"] = _compact_one_line(item.get("title"), 48)
        for item in snap["full_compact_index"]["l2_failures"]:
            item["title"] = _compact_one_line(item.get("title"), 48)
    return snap


def read_chronicler_items_batch(
    conn: sqlite3.Connection,
    *,
    question_id: str,
    kind: str,
    ids: list[str] | None = None,
    offset: int = 0,
    limit: int = 6,
) -> dict[str, Any]:
    """分批无损精读指定类型的条目全文（L3 / L2 / R / GAP / SURVEY），单次硬控 < 36 KB。研讨会帖文请统一调用 `read_conference_posts`。"""
    kind_u = str(kind or "").strip().upper()
    if kind_u not in ("L3", "L2", "R", "GAP", "SURVEY"):
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 kind={kind!r}，仅允许 L3 | L2 | R | GAP | SURVEY（精读研讨会帖请调用 read_conference_posts）")
    qid = str(question_id or "ALL").strip()
    eff_limit = max(1, min(10, int(limit or 6)))
    eff_offset = max(0, int(offset or 0))
    clean_ids = [str(x).strip() for x in (ids or []) if str(x).strip()]

    where_q = "" if qid.upper() == "ALL" else " AND question_id = ?"
    q_args: tuple[Any, ...] = () if qid.upper() == "ALL" else (qid,)

    items: list[dict[str, Any]] = []
    if kind_u == "L3":
        if clean_ids:
            ph = ",".join("?" for _ in clean_ids)
            rows = conn.execute(
                f"SELECT entry_id, question_id, l3_entry_kind, goal_coverage, entry_tier, superseded_by_entry_id, "
                f"author_family_id, title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md, "
                f"capsule_api_md, delivery_notes_md, cited_entries_json, overall_score, created_at "
                f"FROM internal_research_ledger WHERE ledger_type = 'L3_VERIFIED' AND entry_id IN ({ph}) ORDER BY entry_id",
                tuple(clean_ids),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT entry_id, question_id, l3_entry_kind, goal_coverage, entry_tier, superseded_by_entry_id, "
                f"author_family_id, title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md, "
                f"capsule_api_md, delivery_notes_md, cited_entries_json, overall_score, created_at "
                f"FROM internal_research_ledger WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1{where_q} "
                f"ORDER BY entry_id LIMIT ? OFFSET ?",
                (*q_args, eff_limit, eff_offset),
            ).fetchall()
        items = [dict(r) for r in rows]
    elif kind_u == "L2":
        if clean_ids:
            ph = ",".join("?" for _ in clean_ids)
            rows = conn.execute(
                f"SELECT entry_id, question_id, l2_category, author_family_id, title, abstract_md, exact_refuted_scope_md, cited_entries_json, created_at "
                f"FROM internal_research_ledger WHERE ledger_type = 'L2_FAILURE_RECORD' AND entry_id IN ({ph}) ORDER BY entry_id",
                tuple(clean_ids),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT entry_id, question_id, l2_category, author_family_id, title, abstract_md, exact_refuted_scope_md, cited_entries_json, created_at "
                f"FROM internal_research_ledger WHERE ledger_type = 'L2_FAILURE_RECORD' AND is_active = 1{where_q} "
                f"ORDER BY entry_id LIMIT ? OFFSET ?",
                (*q_args, eff_limit, eff_offset),
            ).fetchall()
        items = [dict(r) for r in rows]
    elif kind_u == "R":
        if clean_ids:
            ph = ",".join("?" for _ in clean_ids)
            rows = conn.execute(
                f"SELECT ref_id, question_id, title, abstract_md, exact_preconditions_md, formulas_or_operators_md, read_depth, support_scope, source_citation "
                f"FROM external_literature_cards WHERE ref_id IN ({ph}) ORDER BY ref_id",
                tuple(clean_ids),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT ref_id, question_id, title, abstract_md, exact_preconditions_md, formulas_or_operators_md, read_depth, support_scope, source_citation "
                f"FROM external_literature_cards WHERE 1=1{where_q} ORDER BY ref_id LIMIT ? OFFSET ?",
                (*q_args, eff_limit, eff_offset),
            ).fetchall()
        items = [dict(r) for r in rows]
    elif kind_u == "SURVEY":
        if clean_ids:
            ph = ",".join("?" for _ in clean_ids)
            rows = conn.execute(
                f"SELECT survey_id, question_id, topic_slug, survey_kind, revision, title, one_line_summary, body_md, cited_entry_ids_json, status, created_at "
                f"FROM library_surveys WHERE survey_id IN ({ph}) ORDER BY survey_id",
                tuple(clean_ids),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT survey_id, question_id, topic_slug, survey_kind, revision, title, one_line_summary, body_md, cited_entry_ids_json, status, created_at "
                f"FROM library_surveys WHERE status = 'ACTIVE'{where_q} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (*q_args, eff_limit, eff_offset),
            ).fetchall()
        items = [dict(r) for r in rows]
    else:
        if clean_ids:
            ph = ",".join("?" for _ in clean_ids)
            rows = conn.execute(
                f"SELECT gap_id, question_id, blocked_node_id, blocked_family_id, created_by_source, gap_tier, status, formal_statement_md, verification_spec_md, created_at "
                f"FROM open_lemma_gaps WHERE gap_id IN ({ph}) ORDER BY gap_id",
                tuple(clean_ids),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT gap_id, question_id, blocked_node_id, blocked_family_id, created_by_source, gap_tier, status, formal_statement_md, verification_spec_md, created_at "
                f"FROM open_lemma_gaps WHERE status = 'OPEN'{where_q} ORDER BY CASE WHEN gap_tier = 'LOAD_BEARING' THEN 0 ELSE 1 END, created_at ASC LIMIT ? OFFSET ?",
                (*q_args, eff_limit, eff_offset),
            ).fetchall()
        items = [dict(r) for r in rows]

    total_matching = len(items)
    if not clean_ids:
        if kind_u == "L3":
            cnt_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM internal_research_ledger WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1{where_q}",
                q_args,
            ).fetchone()
            total_matching = int(cnt_row["cnt"] or 0) if cnt_row else len(items)
        elif kind_u == "L2":
            cnt_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM internal_research_ledger WHERE ledger_type = 'L2_FAILURE_RECORD' AND is_active = 1{where_q}",
                q_args,
            ).fetchone()
            total_matching = int(cnt_row["cnt"] or 0) if cnt_row else len(items)
        elif kind_u == "R":
            cnt_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM external_literature_cards WHERE 1=1{where_q}",
                q_args,
            ).fetchone()
            total_matching = int(cnt_row["cnt"] or 0) if cnt_row else len(items)
        elif kind_u == "SURVEY":
            cnt_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM library_surveys WHERE status = 'ACTIVE'{where_q}",
                q_args,
            ).fetchone()
            total_matching = int(cnt_row["cnt"] or 0) if cnt_row else len(items)
        else:
            cnt_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM open_lemma_gaps WHERE status = 'OPEN'{where_q}",
                q_args,
            ).fetchone()
            total_matching = int(cnt_row["cnt"] or 0) if cnt_row else len(items)

    kept: list[dict[str, Any]] = []
    acc_bytes = 0
    for it in items:
        b = len(json.dumps(it, ensure_ascii=False).encode("utf-8"))
        if kept and acc_bytes + b > _MAX_BATCH_BYTES:
            break
        kept.append(it)
        acc_bytes += b

    return {
        "question_id": qid,
        "kind": kind_u,
        "offset": eff_offset,
        "total_matching": total_matching,
        "returned_count": len(kept),
        "has_more": (eff_offset + len(kept) < total_matching) if not clean_ids else (len(kept) < len(items)),
        "next_offset": eff_offset + len(kept),
        "bytes": acc_bytes,
        "items": kept,
    }


def render_library_overview_md_v042(overview: dict[str, Any], *, max_bytes: int = 22000) -> tuple[str, int]:
    """将结构化三书架轻索引渲染为纯净高信噪比 Markdown 阅读视图（支持单书架翻页、多词过滤与 Stage 2 真双盲脱敏）。"""
    qid = str(overview.get("question_id") or "")
    rev = int(overview.get("active_spec_revision") or 0)
    tier = str(overview.get("access_tier") or "TIER_2")
    dstate = str(overview.get("dispatch_state") or "DISPATCHING")
    full = bool(overview.get("full_overview_unlocked"))
    blind = bool(overview.get("blind_sanitized")) or tier == "TIER_VERIFIER_BLIND_VERIFY"
    scope_u = str(overview.get("scope") or "ALL").upper()
    offset = int(overview.get("offset") or 0)
    include_sup = bool(overview.get("include_superseded"))
    q_filter = str(overview.get("filter_text") or "").strip()

    def _build(
        *,
        l3_cap: int | None,
        l2_cap: int | None,
        ext_cap: int | None,
        inst_chars: int,
        title_chars: int,
        api_chars: int,
    ) -> str:
        header_tags = [f"口径 v{rev}", tier, dstate]
        if scope_u != "ALL":
            header_tags.append(f"scope={scope_u}")
        if offset > 0:
            header_tags.append(f"offset={offset}")
        if include_sup:
            header_tags.append("含SUPERSEDED")
        if q_filter:
            header_tags.append(f"filter={q_filter!r}")
        lines: list[str] = [
            f"# 图书馆轻索引 · {qid}（{' · '.join(header_tags)}）",
        ]
        goal = str(overview.get("question_goal_md") or "").strip()
        if goal:
            lines.extend(["", "## 本题目标与完成判据", goal])

        insts = overview.get("active_instruments") or []
        if insts:
            primary_insts = [x for x in insts if "discriminator" not in str(x.get("instrument_id") or "").lower()]
            disc_insts = [x for x in insts if "discriminator" in str(x.get("instrument_id") or "").lower()]
            lines.extend(["", f"## 活跃科研仪器与工具名录（共 {len(insts)} 台 · 详细手册调 `get_library_entry(\"INST:<id>\")`）"])
            for it in primary_insts:
                iid = str(it.get("instrument_id") or "")
                role = str(it.get("instrument_role") or "PROBE")
                ver = int(it.get("version") or 1)
                desc = _compact_one_line(it.get("purpose_one_liner"), inst_chars)
                lines.append(f"- `INST:{iid}` (v{ver}, {role}): {desc}")
            if disc_insts:
                lines.append(f"- **专项判别器 ({len(disc_insts)} 台)**：")
                for it in disc_insts:
                    iid = str(it.get("instrument_id") or "")
                    ver = int(it.get("version") or 1)
                    desc = _compact_one_line(it.get("purpose_one_liner"), max(32, inst_chars - 12))
                    lines.append(f"  - `INST:{iid}` (v{ver}): {desc}")

        eco_lines = [str(x).strip() for x in (overview.get("phase0_ecosystem_lines") or []) if str(x).strip()]
        if eco_lines and not blind:
            lines.extend(["", f"## Phase 0 开放科学插件与技能名录（共 {len(eco_lines)} 项 · 本角色已授权）"])
            lines.extend(eco_lines)

        exts = overview.get("external_classics_menu") or []
        ext_total = int(overview.get("external_r_total") or len(exts))
        shown_exts = exts if ext_cap is None else exts[:ext_cap]
        if shown_exts or scope_u == "EXTERNAL_R":
            lines.extend(["", f"## 经典文献架 [R###]（展示 {len(shown_exts)}/{ext_total}）"])
            for r in shown_exts:
                scope = str(r.get("support_scope") or "").replace("BACKGROUND_REFERENCE", "BG").replace("DIRECT_PRECEDENT", "DIRECT")
                depth = str(r.get("read_depth") or "").replace("abstract_only", "abs").replace("full_text", "full")
                cov_tag = " · 空白矿脉" if r.get("coverage_status") == "UNEXPLORED_MINE" else ""
                title = _compact_one_line(r.get("title"), title_chars)
                lines.append(f"- `{r.get('entry_id')}` [{scope}|{depth}{cov_tag}] {title}")
            if not shown_exts:
                lines.append("- *（无匹配外藏条目）*")
            elif offset + len(shown_exts) < ext_total:
                next_off = (offset if scope_u == "EXTERNAL_R" else 0) + len(shown_exts)
                lines.append(
                    f"- *（另有 {ext_total - next_off} 张外藏卡片未展开，调 `get_library_overview(question_id='{qid}', scope='EXTERNAL_R', offset={next_off})` 翻页）*"
                )

        if not full:
            notice = str(overview.get("trimmed_notice") or "").strip()
            if notice:
                lines.extend(["", f"> {notice}"])
            syn_parents = overview.get("synthesis_parent_core_l3") or []
            if syn_parents:
                lines.extend(["", "## 跨树合体双亲在役 CORE L3"])
                for sp in syn_parents:
                    lines.append(
                        f"- `{sp.get('entry_id')}` (parent=`{sp.get('parent_node_id')}`): "
                        f"{_compact_one_line(sp.get('title'), title_chars)}"
                    )
            return "\n".join(lines)

        # v0.4.3 类 GitHub 轻索引：只展示多篇独立专题综述清单（编号/专题/一句话摘要），绝不把万字综述正文塞进首屏
        surveys_menu = overview.get("topic_surveys_menu") or []
        surveys_total = int(overview.get("topic_surveys_total") or len(surveys_menu))
        if surveys_menu or scope_u == "SURVEYS":
            lines.extend([
                "",
                f"## 专题综述书架 [SURVEY-###]（展示 {len(surveys_menu)}/{surveys_total} · 调 `get_library_entry(\"SURVEY-###\")` 按需检出阅读）",
            ])
            for sv in surveys_menu:
                skind = "按需专题" if sv.get("survey_kind") == "ON_DEMAND_TOPIC" else "会后汇流"
                sv_title = _compact_one_line(sv.get("title"), title_chars)
                sv_sum = _compact_one_line(sv.get("one_line_summary"), 96)
                lines.append(
                    f"- `{sv.get('survey_id')}` [{skind}|`{sv.get('topic_slug')}` v{int(sv.get('revision') or 1)}] "
                    f"**{sv_title}**：{sv_sum}"
                )
            if not surveys_menu:
                lines.append("- *（暂无匹配专题综述）*")
        elif scope_u == "ALL" and isinstance(overview.get("latest_archive_map"), dict) and str(overview["latest_archive_map"].get("archive_map_md") or "").strip():
            amap = overview["latest_archive_map"]
            amap_preview = _compact_one_line(amap.get("archive_map_md"), 240)
            lines.extend([
                "",
                f"## 专题综述书架（历史综述 `{amap.get('map_id', '')}` v{amap.get('revision', 1)}）",
                f"- {amap_preview}",
            ])

        core_l3 = overview.get("core_l3_catalog") or []
        l3_total = int(overview.get("core_l3_total") or len(core_l3))
        sup_cnt = int(overview.get("superseded_folded_count") or 0)
        shown_l3 = core_l3 if l3_cap is None else core_l3[:l3_cap]
        if scope_u in ("ALL", "INTERNAL_L3"):
            sup_hint = f"已展开含 SUPERSEDED {sup_cnt} 篇" if include_sup else f"已折叠 SUPERSEDED {sup_cnt} 篇"
            lines.extend(["", f"## 典藏突破架 [L3]（展示 {len(shown_l3)}/{l3_total} · {sup_hint} · 调 `get_library_entry(\"L3-###\")` 检出整颗胶囊）"])
            if shown_l3:
                def _fmt_l3_line(c: dict[str, Any]) -> str:
                    tags = [
                        str(c.get("l3_entry_kind") or "L3"),
                        "FULL" if c.get("goal_coverage") == "FULL_GOAL" else "PARTIAL",
                        f"v{int(c.get('verified_spec_revision') or 0)}",
                    ]
                    if str(c.get("entry_tier") or "").upper() == "SUPERSEDED":
                        tags.append(f"SUPERSEDED->{c.get('superseded_by_entry_id') or '?'}")
                    if c.get("overall_score") is not None and not blind:
                        tags.append(f"{float(c['overall_score']):.2f}")
                    title = _compact_one_line(c.get("title"), title_chars)
                    api_hint = _compact_one_line(c.get("capsule_api_one_liner"), api_chars) if api_chars > 0 else ""
                    api_seg = f" | `API: {api_hint}`" if api_hint else (" | `CAPSULE`" if c.get("has_capsule") else "")
                    return f"- `{c.get('entry_id')}` [{'|'.join(tags)}] {title}{api_seg}"

                if blind:
                    # Stage 2 真双盲：严禁按学派分组，物理剥离任何学派血统与先验总分
                    for c in shown_l3:
                        lines.append(_fmt_l3_line(c))
                else:
                    by_fam: dict[str, list[dict[str, Any]]] = {}
                    for c in shown_l3:
                        by_fam.setdefault(str(c.get("author_family_id") or "other"), []).append(c)
                    for fam_key, fam_items in by_fam.items():
                        lines.append(f"### 学派 `{fam_key}` ({len(fam_items)})")
                        for c in fam_items:
                            lines.append(_fmt_l3_line(c))
                next_off = (offset if scope_u == "INTERNAL_L3" else 0) + len(shown_l3)
                if next_off < l3_total:
                    lines.append(
                        f"- *（另有 {l3_total - next_off} 篇 L3，调 `get_library_overview(question_id='{qid}', scope='INTERNAL_L3', offset={next_off})` 翻页查阅）*"
                    )
            else:
                lines.append("- *（暂无匹配 L3 条目）*")

        l2s = overview.get("l2_counterexample_catalog") or []
        l2_total = int(overview.get("l2_total") or len(l2s))
        shown_l2 = l2s if l2_cap is None else l2s[:l2_cap]
        if shown_l2 or scope_u == "INTERNAL_L2":
            lines.extend(["", f"## 跨树反例架 [L2]（展示 {len(shown_l2)}/{l2_total}）"])
            for item in shown_l2:
                cat = str(item.get("l2_category") or "REFUTED")
                title = _compact_one_line(item.get("title"), title_chars)
                lines.append(f"- `{item.get('entry_id')}` [{cat}] {title}")
            if not shown_l2:
                lines.append("- *（暂无匹配反例条目）*")
            else:
                next_off = (offset if scope_u == "INTERNAL_L2" else 0) + len(shown_l2)
                if next_off < l2_total:
                    lines.append(
                        f"- *（另有 {l2_total - next_off} 条反例，调 `get_library_overview(question_id='{qid}', scope='INTERNAL_L2', offset={next_off})` 翻页查阅）*"
                    )

        gaps = overview.get("open_lemma_gaps") or []
        if gaps and scope_u == "ALL":
            lb_gaps = [g for g in gaps if str(g.get("gap_tier") or "") == "LOAD_BEARING"]
            idea_gaps = [g for g in gaps if str(g.get("gap_tier") or "") != "LOAD_BEARING"]
            shown_ideas = idea_gaps[:15]
            lines.extend(["", f"## 开放悬赏与高潜 Idea 备忘池（共 {len(gaps)} 条：承重必破 {len(lb_gaps)} / 启发备忘展示 {len(shown_ideas)}/{len(idea_gaps)}）"])
            for g in lb_gaps:
                fam_seg = "" if blind else f" ({str(g.get('blocked_family_id') or 'ANY')})"
                lines.append(f"- `[承重必破]` `{g.get('gap_id')}`{fam_seg}: {_compact_one_line(g.get('formal_statement_md'), 110)}")
            for g in shown_ideas:
                fam_seg = "" if blind else f" ({str(g.get('blocked_family_id') or 'ANY')})"
                lines.append(f"- `[开放备忘]` `{g.get('gap_id')}`{fam_seg}: {_compact_one_line(g.get('formal_statement_md'), 110)}")
            if len(idea_gaps) > len(shown_ideas):
                lines.append(f"- *（其余 {len(idea_gaps) - len(shown_ideas)} 条早期非阻塞启发备忘已折叠）*")
        ruling = str(overview.get("latest_ruling_summary_md") or "").strip()
        if ruling and scope_u == "ALL":
            lines.extend(["", "## 最新裁定摘要", ruling])
        return "\n".join(lines)

    plans = (
        (None, None, None, 64, 84, 68),
        (16, 12, 12, 54, 70, 52),
        (12, 8, 8, 44, 56, 36),
        (10, 6, 6, 36, 48, 0),
    )
    md = ""
    size = 0
    for l3_c, l2_c, ext_c, inst_ch, tit_ch, api_ch in plans:
        md = _build(l3_cap=l3_c, l2_cap=l2_c, ext_cap=ext_c, inst_chars=inst_ch, title_chars=tit_ch, api_chars=api_ch)
        size = len(md.encode("utf-8"))
        if size <= max_bytes:
            return md, size
    return md, size
