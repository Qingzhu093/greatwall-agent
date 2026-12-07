"""GreatWall Agent v0.4.3 类 GitHub 纯自动图书馆轻索引查询模块（零 FTS5，支持多词子串相关性过滤、翻页与 Stage 2 真双盲脱敏）。"""

from __future__ import annotations

import sqlite3
from typing import Any

from ..db_schema import ERR_INVALID_INPUT, FailClosedError, score_multitoken_match
from .subproblem_locks import get_subproblem_active_spec_revision


def _active_instrument_roster(conn: sqlite3.Connection, question_id: str) -> list[dict[str, Any]]:
    """活跃科研仪器一句话名录（0% 起全角色可见）。"""
    return [
        {
            "instrument_id": str(r["instrument_id"]),
            "version": int(r["version"]),
            "instrument_role": str(r["instrument_role"]),
            "artifact_schema": str(r["artifact_schema"] or "python_run"),
            "health_status": str(r["health_status"] or "HEALTHY"),
            "purpose_one_liner": str(r["purpose_one_liner"] or "")[:140],
            "manual_entry_id": f"INST:{r['instrument_id']}",
        }
        for r in conn.execute(
            """
            SELECT instrument_id, version, instrument_role, artifact_schema, health_status, purpose_one_liner
            FROM instruments
            WHERE is_active = 1 AND (question_id = ? OR question_id = 'ALL')
            ORDER BY instrument_id, version DESC
            """,
            (question_id,),
        ).fetchall()
    ]


def _external_classics_menu(
    conn: sqlite3.Connection,
    question_id: str,
    limit: int = 12,
    *,
    offset: int = 0,
    filter_text: str = "",
) -> tuple[list[dict[str, Any]], int]:
    """外藏 [R###] 经典文献菜单（物理零院内泄露，0% 起开放，附覆盖度空白标注，支持多词子串过滤与翻页）。"""
    from .library_survey_view import build_external_r_coverage_matrix

    cov_map = {x["ref_id"]: x["coverage_status"] for x in build_external_r_coverage_matrix(conn, question_id)}
    rows = conn.execute(
        """
        SELECT ref_id, title, abstract_md, exact_preconditions_md, formulas_or_operators_md,
               read_depth, support_scope, is_unverified_external
        FROM external_literature_cards
        WHERE question_id = ? OR question_id = 'ALL'
        ORDER BY ref_id
        """,
        (question_id,),
    ).fetchall()
    q_filter = str(filter_text or "").strip()
    scored: list[tuple[int, dict[str, Any]]] = []
    for r in rows:
        sc = (
            score_multitoken_match(
                q_filter, r["title"], r["abstract_md"], r["formulas_or_operators_md"], r["exact_preconditions_md"], r["ref_id"]
            )
            if q_filter
            else 1
        )
        if sc <= 0:
            continue
        scored.append(
            (
                sc,
                {
                    "entry_id": str(r["ref_id"]),
                    "title": str(r["title"])[:110],
                    "read_depth": str(r["read_depth"]),
                    "support_scope": str(r["support_scope"]),
                    "coverage_status": cov_map.get(str(r["ref_id"]), "UNEXPLORED_MINE"),
                    "abstract_preview": str(r["abstract_md"] or "")[:120],
                    "is_unverified_external": bool(r["is_unverified_external"]),
                },
            )
        )
    if q_filter:
        scored.sort(key=lambda x: (-x[0], x[1]["entry_id"]))
    items = [it for _, it in scored]
    total = len(items)
    eff_off = max(0, int(offset or 0))
    eff_lim = max(1, int(limit or 12))
    return items[eff_off : eff_off + eff_lim], total


def _core_l3_catalog(
    conn: sqlite3.Connection,
    question_id: str,
    *,
    allowed_l3_family_ids: set[str] | None,
    limit: int,
    offset: int = 0,
    include_superseded: bool = False,
    filter_text: str = "",
    blind_sanitized: bool = False,
) -> tuple[list[dict[str, Any]], int, int]:
    """典藏突破架 L3 目录（默认仅在役 CORE 并折叠 SUPERSEDED；支持 include_superseded / 多词过滤 / 翻页 / Stage 2 脱敏）。"""
    from .library_survey_view import extract_capsule_api_one_liner

    rows = conn.execute(
        """
        SELECT entry_id, l3_entry_kind, goal_coverage, entry_tier, superseded_by_entry_id,
               verified_spec_revision, author_family_id, title, abstract_md, exact_verified_scope_md,
               capsule_dir_abs_path, capsule_api_md, rigor_score, novelty_score,
               significance_score, overall_score, created_at
        FROM internal_research_ledger
        WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
        ORDER BY CASE WHEN COALESCE(entry_tier, 'CORE') = 'CORE' AND COALESCE(superseded_by_entry_id, '') = '' THEN 0 ELSE 1 END ASC,
                 COALESCE(significance_score, 5) DESC, COALESCE(overall_score, 5.0) DESC, created_at DESC, entry_id
        """,
        (question_id,),
    ).fetchall()
    q_filter = str(filter_text or "").strip()
    scored: list[tuple[int, int, dict[str, Any]]] = []
    superseded_count = 0
    for idx, r in enumerate(rows):
        if allowed_l3_family_ids is not None and str(r["author_family_id"] or "") not in allowed_l3_family_ids:
            continue
        is_sup = str(r["entry_tier"] or "CORE").upper() == "SUPERSEDED" or bool(str(r["superseded_by_entry_id"] or "").strip())
        if is_sup:
            superseded_count += 1
            if not include_superseded:
                continue
        sc = (
            score_multitoken_match(
                q_filter, r["title"], r["capsule_api_md"], r["abstract_md"], r["exact_verified_scope_md"], r["entry_id"]
            )
            if q_filter
            else 1
        )
        if sc <= 0:
            continue
        api_one = extract_capsule_api_one_liner(r["capsule_api_md"], 84)
        card: dict[str, Any] = {
            "entry_id": str(r["entry_id"]),
            "l3_entry_kind": r["l3_entry_kind"],
            "goal_coverage": r["goal_coverage"],
            "entry_tier": "SUPERSEDED" if is_sup else "CORE",
            "superseded_by_entry_id": r["superseded_by_entry_id"],
            "verified_spec_revision": int(r["verified_spec_revision"] or 0),
            "title": str(r["title"])[:100],
            "abstract_preview": str(r["abstract_md"] or "")[:140],
            "has_capsule": bool(str(r["capsule_dir_abs_path"] or "").strip()),
            "has_capsule_api": bool(api_one),
            "capsule_api_one_liner": api_one,
            "overall_score": r["overall_score"],
        }
        if not blind_sanitized:
            card["author_family_id"] = r["author_family_id"]
        scored.append((sc, idx, card))
    if q_filter:
        scored.sort(key=lambda x: (-x[0], x[1]))
    items = [it for _, _, it in scored]
    total = len(items)
    eff_off = max(0, int(offset or 0))
    eff_lim = max(1, int(limit or 12))
    return items[eff_off : eff_off + eff_lim], total, superseded_count


def _l2_counterexample_catalog(
    conn: sqlite3.Connection,
    question_id: str,
    limit: int,
    *,
    offset: int = 0,
    filter_text: str = "",
) -> tuple[list[dict[str, Any]], int]:
    """L2 反例/未解异议目录（全院共享避坑，支持多词子串过滤与翻页）。"""
    rows = conn.execute(
        """
        SELECT entry_id, l2_category, title, abstract_md, exact_refuted_scope_md
        FROM internal_research_ledger
        WHERE question_id = ? AND ledger_type = 'L2_FAILURE_RECORD' AND is_active = 1
        ORDER BY created_at DESC, entry_id
        """,
        (question_id,),
    ).fetchall()
    q_filter = str(filter_text or "").strip()
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for idx, r in enumerate(rows):
        sc = (
            score_multitoken_match(q_filter, r["title"], r["exact_refuted_scope_md"], r["abstract_md"], r["entry_id"])
            if q_filter
            else 1
        )
        if sc <= 0:
            continue
        scored.append(
            (
                sc,
                idx,
                {
                    "entry_id": str(r["entry_id"]),
                    "l2_category": r["l2_category"],
                    "title": str(r["title"])[:100],
                    "scope_preview": str(r["exact_refuted_scope_md"] or r["abstract_md"] or "")[:140],
                },
            )
        )
    if q_filter:
        scored.sort(key=lambda x: (-x[0], x[1]))
    items = [it for _, _, it in scored]
    total = len(items)
    eff_off = max(0, int(offset or 0))
    eff_lim = max(1, int(limit or 12))
    return items[eff_off : eff_off + eff_lim], total


def _open_bounties(
    conn: sqlite3.Connection,
    question_id: str,
    limit: int,
    *,
    blind_sanitized: bool = False,
) -> list[dict[str, Any]]:
    """返回全部 LOAD_BEARING 承重必破悬赏 + 最新 `limit` 条 NON_BLOCKING 开放启发备忘（避免高数量非阻塞项挤掉承重项或漏展示）。"""
    out: list[dict[str, Any]] = []
    lb_rows = conn.execute(
        """
        SELECT gap_id, gap_tier, blocked_family_id, formal_statement_md
        FROM open_lemma_gaps
        WHERE question_id = ? AND status = 'OPEN' AND gap_tier = 'LOAD_BEARING'
        ORDER BY created_at DESC
        """,
        (question_id,),
    ).fetchall()
    nb_rows = conn.execute(
        """
        SELECT gap_id, gap_tier, blocked_family_id, formal_statement_md
        FROM open_lemma_gaps
        WHERE question_id = ? AND status = 'OPEN' AND COALESCE(gap_tier, 'NON_BLOCKING') != 'LOAD_BEARING'
        ORDER BY created_at DESC LIMIT ?
        """,
        (question_id, max(1, int(limit))),
    ).fetchall()
    for r in (*lb_rows, *nb_rows):
        item: dict[str, Any] = {
            "gap_id": str(r["gap_id"]),
            "gap_tier": str(r["gap_tier"] or "NON_BLOCKING"),
            "formal_statement_md": str(r["formal_statement_md"] or "")[:160],
        }
        if not blind_sanitized:
            item["blocked_family_id"] = r["blocked_family_id"]
        out.append(item)
    return out


def _latest_archive_map(conn: sqlite3.Connection, question_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT map_id, revision, archive_map_md, trigger_reason, created_at
        FROM subproblem_archive_maps
        WHERE question_id = ?
        ORDER BY revision DESC LIMIT 1
        """,
        (question_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "map_id": str(row["map_id"]),
        "revision": int(row["revision"]),
        "archive_map_md": str(row["archive_map_md"] or ""),
        "trigger_reason": str(row["trigger_reason"] or ""),
        "created_at": str(row["created_at"]),
    }


def build_library_overview(
    conn: sqlite3.Connection,
    question_id: str,
    *,
    access_tier: str = "TIER_2",
    allow_full_overview: bool = True,
    allowed_l3_family_ids: set[str] | None = None,
    donor_family_ids: set[str] | None = None,
    node_row: sqlite3.Row | None = None,
    scope: str = "ALL",
    include_superseded: bool = False,
    filter_text: str = "",
    offset: int = 0,
    limit: int = 12,
) -> dict[str, Any]:
    """类 GitHub 纯自动实时轻索引（唯一馆藏浏览与筛选入口）。

    - 0–37%（TIER_0 / TIER_1）：温和裁剪，仅返回题面判据、活跃工具名录与外藏 [R###]（合体树另附双亲 CORE L3）；
    - 37%+ / TIER_CONF / Stage 1 / Stage 2（脱敏）：完整轻索引（支持按 scope 翻页、include_superseded 与多词子串 filter_text）；
    - TIER_VERIFIER_BLIND_VERIFY（Stage 2 真双盲）：物理剥离全部 author_family_id / blocked_family_id 血统字段。
    """
    from ..tools_topic_surveys import list_active_surveys_for_question

    qid = str(question_id or "").strip()
    scope_u = str(scope or "ALL").strip().upper()
    if scope_u not in ("ALL", "EXTERNAL_R", "INTERNAL_L3", "INTERNAL_L2", "SURVEYS", "INSTRUMENTS"):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 scope={scope!r}，仅允许 ['ALL', 'EXTERNAL_R', 'INTERNAL_L3', 'INTERNAL_L2', 'SURVEYS', 'INSTRUMENTS']",
        )
    max_lim = 30 if scope_u != "ALL" else 20
    eff_limit = max(1, min(max_lim, int(limit or 12)))
    eff_offset = max(0, int(offset or 0))
    q_filter = str(filter_text or "").strip()
    blind_sanitized = str(access_tier) == "TIER_VERIFIER_BLIND_VERIFY"

    from ..mcp_core_helpers import load_subproblem_constitution

    sub = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
    constitution = load_subproblem_constitution(conn, qid, max_goal_chars=2400, max_ruling_chars=1800)
    active_rev = max(get_subproblem_active_spec_revision(conn, qid), int(constitution.get("active_spec_revision") or 0))
    question_goal_md = str(constitution.get("question_goal_md") or "")
    latest_ruling_summary_md = str(constitution.get("latest_ruling_summary_md") or "")

    insts_all = _active_instrument_roster(conn, qid)
    if q_filter and scope_u in ("ALL", "INSTRUMENTS"):
        insts_scored = [
            (score_multitoken_match(q_filter, x.get("instrument_id"), x.get("purpose_one_liner"), x.get("instrument_role")), x)
            for x in insts_all
        ]
        insts = [x for sc, x in sorted(insts_scored, key=lambda t: -t[0]) if sc > 0]
    else:
        insts = insts_all if scope_u in ("ALL", "INSTRUMENTS") else []

    if scope_u in ("ALL", "EXTERNAL_R"):
        ext_menu, ext_total = _external_classics_menu(
            conn, qid, eff_limit, offset=(eff_offset if scope_u == "EXTERNAL_R" else 0), filter_text=q_filter
        )
    else:
        ext_menu, ext_total = [], 0

    payload: dict[str, Any] = {
        "deterministic": True,
        "question_id": qid,
        "access_tier": access_tier,
        "blind_sanitized": blind_sanitized,
        "scope": scope_u,
        "offset": eff_offset,
        "limit": eff_limit,
        "include_superseded": bool(include_superseded),
        "filter_text": q_filter,
        "full_overview_unlocked": bool(allow_full_overview),
        "active_spec_revision": active_rev,
        "question_goal_md": (question_goal_md if scope_u == "ALL" else ""),
        "latest_ruling_summary_md": (latest_ruling_summary_md if scope_u == "ALL" else ""),
        "dispatch_state": str(sub["dispatch_state"]) if sub is not None else "DISPATCHING",
        "completed_nodes_since_last_l3": int(sub["completed_nodes_since_last_l3"] or 0) if sub is not None else 0,
        "active_instruments": insts,
        "external_classics_menu": ext_menu,
        "external_r_total": ext_total,
    }
    if not allow_full_overview:
        payload["trimmed_notice"] = (
            "当前查馆层级 " + str(access_tier) + "：为防过早锚定，暂只返回本题判据、活跃仪器名录与全部外藏 [R###] 菜单；"
            "达到 37% 上下文水位时宿主会自动唤起伴随导师问诊，完成后立即解锁在役 CORE L3、L2 反例与专题综述书架。"
        )
        if node_row is not None and str(node_row["branch_kind"] or "") == "SYNTHESIS":
            parents = [
                str(x) for x in (node_row["parent_node_id"], node_row["secondary_donor_node_id"]) if x
            ]
            if parents:
                ph = ",".join("?" for _ in parents)
                payload["synthesis_parent_core_l3"] = [
                    {
                        "entry_id": str(r["entry_id"]),
                        "parent_node_id": str(r["author_node_id"] or ""),
                        "title": str(r["title"])[:100],
                        "exact_verified_scope_md": str(r["exact_verified_scope_md"] or "")[:160],
                    }
                    for r in conn.execute(
                        f"""
                        SELECT entry_id, author_node_id, title, exact_verified_scope_md
                        FROM internal_research_ledger
                        WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1
                          AND COALESCE(entry_tier, 'CORE') = 'CORE'
                          AND author_node_id IN ({ph})
                        ORDER BY created_at DESC LIMIT ?
                        """,
                        (*parents, eff_limit),
                    ).fetchall()
                ]
        return payload

    if scope_u in ("ALL", "INTERNAL_L3"):
        core_l3, l3_total, superseded_count = _core_l3_catalog(
            conn,
            qid,
            allowed_l3_family_ids=allowed_l3_family_ids,
            limit=eff_limit,
            offset=(eff_offset if scope_u == "INTERNAL_L3" else 0),
            include_superseded=bool(include_superseded),
            filter_text=q_filter,
            blind_sanitized=blind_sanitized,
        )
    else:
        core_l3, l3_total, superseded_count = [], 0, 0
    payload["core_l3_catalog"] = core_l3
    payload["core_l3_total"] = l3_total
    payload["superseded_folded_count"] = superseded_count

    if scope_u in ("ALL", "INTERNAL_L2"):
        l2_cat, l2_total = _l2_counterexample_catalog(
            conn, qid, eff_limit, offset=(eff_offset if scope_u == "INTERNAL_L2" else 0), filter_text=q_filter
        )
    else:
        l2_cat, l2_total = [], 0
    payload["l2_counterexample_catalog"] = l2_cat
    payload["l2_total"] = l2_total

    if scope_u in ("ALL", "SURVEYS"):
        all_surveys = list_active_surveys_for_question(conn, qid, limit=60)
        if q_filter:
            sv_scored = [
                (score_multitoken_match(q_filter, sv.get("title"), sv.get("topic_slug"), sv.get("one_line_summary"), sv.get("survey_id")), sv)
                for sv in all_surveys
            ]
            filtered_sv = [sv for sc, sv in sorted(sv_scored, key=lambda t: -t[0]) if sc > 0]
        else:
            filtered_sv = all_surveys
        sv_off = eff_offset if scope_u == "SURVEYS" else 0
        payload["topic_surveys_menu"] = filtered_sv[sv_off : sv_off + eff_limit]
        payload["topic_surveys_total"] = len(filtered_sv)
    else:
        payload["topic_surveys_menu"] = []
        payload["topic_surveys_total"] = 0

    payload["open_lemma_gaps"] = _open_bounties(conn, qid, 15, blind_sanitized=blind_sanitized) if scope_u == "ALL" else []
    payload["latest_archive_map"] = _latest_archive_map(conn, qid) if scope_u == "ALL" else None
    if donor_family_ids and not blind_sanitized:
        payload["synthesis_donor_family_ids"] = sorted(donor_family_ids)
    return payload
