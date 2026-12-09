"""GreatWall Agent v0.4.3 幂等无损热迁移（多篇专题综述表、开放工具正交列、统一弹性熔断与 RUN_TOPIC_SURVEY）。"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Callable

from ..db_runtime import rw_immediate_tx
from .schema_v04 import (
    V04_ARCHIVE_MAPS_DDL,
    V04_RUNTIME_EFFECTS_DDL,
    V04_WAVE_CONFERENCES_DDL,
    V043_LIBRARY_SURVEYS_DDL,
)


def _extract_first_heading_or_line(md: str, fallback: str) -> tuple[str, str]:
    """从历史 archive_map_md 中提取标题与一句话摘要，用于无损迁入 library_surveys。"""
    title = ""
    summary = ""
    for raw in str(md or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("```"):
            continue
        if line.startswith("#") and not title:
            title = line.lstrip("#").strip()[:120]
            continue
        clean = line.lstrip("-*> ").strip()
        if len(clean) >= 8 and not summary:
            summary = clean[:180]
            if title:
                break
    return (title or fallback)[:120], (summary or title or fallback)[:200]


def migrate_v043_schema(
    conn: sqlite3.Connection,
    *,
    table_sql_fn: Callable[[sqlite3.Connection, str], str],
    rebuild_clean_table_fn: Callable[..., None],
) -> None:
    """幂等升级任意历史存量库至 v0.4.3。"""
    conn.executescript(V043_LIBRARY_SURVEYS_DDL)

    tables = {
        str(r["name"])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "subproblem_archive_maps" in tables:
        sql_amap = table_sql_fn(conn, "subproblem_archive_maps")
        if "24000" not in sql_amap:
            rebuild_clean_table_fn(conn, "subproblem_archive_maps", V04_ARCHIVE_MAPS_DDL)

    if "runtime_effects" in tables:
        sql_eff = table_sql_fn(conn, "runtime_effects")
        if "'RUN_TOPIC_SURVEY'" not in sql_eff:
            rebuild_clean_table_fn(conn, "runtime_effects", V04_RUNTIME_EFFECTS_DDL)

    if "wave_conferences" in tables:
        sql_wc = table_sql_fn(conn, "wave_conferences")
        if "'PORTFOLIO_DISCUSSION'" not in sql_wc or "'SESSION1_R1_POSTERS'" not in sql_wc:
            wc_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(wave_conferences)").fetchall()}
            if "convergence_mode" in wc_cols:
                conn.execute(
                    "UPDATE wave_conferences SET convergence_mode = 'NONE' "
                    "WHERE COALESCE(convergence_mode, '') NOT IN ('NONE', 'CONVERGE_FULL_COMPOSITE', 'CONVERGE_SATURATED')"
                )
                conn.commit()
            rebuild_clean_table_fn(conn, "wave_conferences", V04_WAVE_CONFERENCES_DDL)

    with rw_immediate_tx(conn):
        # 1. 回填 instruments 四维正交列中的 tool_kind（兼容 VERDICT/ENV/PROBE -> VERIFIER/ENV/ANALYZER）
        if "instruments" in tables:
            inst_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(instruments)").fetchall()
            }
            if "tool_kind" in inst_cols:
                conn.execute(
                    """
                    UPDATE instruments
                    SET tool_kind = CASE UPPER(COALESCE(instrument_role, 'PROBE'))
                        WHEN 'VERDICT' THEN 'VERIFIER'
                        WHEN 'ENV' THEN 'ENV'
                        ELSE 'ANALYZER'
                    END
                    WHERE COALESCE(tool_kind, '') = ''
                       OR (tool_kind = 'ANALYZER' AND UPPER(COALESCE(instrument_role, '')) IN ('VERDICT', 'ENV'))
                    """
                )

        # 1b. v0.4.3-alpha.2：幂等回填 lineage_nodes.is_revise_leaf 与 is_human_reserve 一等公民列
        if "lineage_nodes" in tables:
            node_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(lineage_nodes)").fetchall()
            }
            if "is_revise_leaf" in node_cols:
                conn.execute(
                    """
                    UPDATE lineage_nodes
                    SET is_revise_leaf = 1
                    WHERE COALESCE(is_revise_leaf, 0) = 0
                      AND (
                          node_status = 'ACTIVE_REVISING'
                          OR EXISTS (
                              SELECT 1 FROM tree_frontier_leads l
                              WHERE l.claimed_by_node_id = lineage_nodes.node_id
                                AND l.lead_kind = 'REVISE_MANUSCRIPT'
                          )
                      )
                    """
                )
            if "is_human_reserve" in node_cols:
                conn.execute(
                    """
                    UPDATE lineage_nodes
                    SET is_human_reserve = 1
                    WHERE COALESCE(is_human_reserve, 0) = 0
                      AND branch_kind = 'HUMAN_SEEDED'
                    """
                )

        # 2. 将历史 subproblem_archive_maps 无损迁入 library_surveys（若 library_surveys 尚无对应记录）
        if "subproblem_archive_maps" in tables and "library_surveys" in tables:
            existing_cnt = int(
                conn.execute("SELECT COUNT(*) AS c FROM library_surveys").fetchone()["c"] or 0
            )
            old_maps = conn.execute(
                """
                SELECT map_id, question_id, revision, archive_map_md, cited_entry_ids_json, trigger_reason, created_at
                FROM subproblem_archive_maps
                ORDER BY question_id ASC, revision ASC
                """
            ).fetchall()
            if existing_cnt == 0 and old_maps:
                max_rev_by_q: dict[str, int] = {}
                for row in old_maps:
                    q = str(row["question_id"])
                    r = int(row["revision"] or 1)
                    if r > max_rev_by_q.get(q, 0):
                        max_rev_by_q[q] = r

                conf_by_map: dict[str, str] = {}
                if "wave_conferences" in tables:
                    for cr in conn.execute(
                        "SELECT conference_id, linked_archive_map_id FROM wave_conferences WHERE linked_archive_map_id IS NOT NULL"
                    ).fetchall():
                        conf_by_map[str(cr["linked_archive_map_id"])] = str(cr["conference_id"])

                seq = 0
                for row in old_maps:
                    seq += 1
                    sid = f"SURVEY-{seq:03d}"
                    qid = str(row["question_id"])
                    rev = int(row["revision"] or 1)
                    body = str(row["archive_map_md"] or "").strip()
                    if len(body) < 80:
                        continue
                    title, one_line = _extract_first_heading_or_line(body, f"{qid} 领域综合评述 v{rev}")
                    linked_cid = conf_by_map.get(str(row["map_id"]))
                    status = "ACTIVE" if rev == max_rev_by_q.get(qid) else "SUPERSEDED"
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO library_surveys(
                            survey_id, question_id, topic_slug, survey_kind, revision,
                            title, one_line_summary, body_md, cited_entry_ids_json,
                            linked_conference_id, linked_request_id, status, created_at
                        ) VALUES (?, ?, 'wave_overview', 'POST_CONFERENCE_SYNTHESIS', ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                        """,
                        (
                            sid,
                            qid,
                            rev,
                            title,
                            one_line,
                            body[:24000],
                            str(row["cited_entry_ids_json"] or "[]"),
                            linked_cid,
                            status,
                            str(row["created_at"]),
                        ),
                    )
                    if linked_cid and "wave_conferences" in tables:
                        wc_cols = {
                            str(r["name"])
                            for r in conn.execute("PRAGMA table_info(wave_conferences)").fetchall()
                        }
                        if "linked_survey_id" in wc_cols:
                            conn.execute(
                                "UPDATE wave_conferences SET linked_survey_id = ? WHERE conference_id = ? AND linked_survey_id IS NULL",
                                (sid, linked_cid),
                            )

        # 3. v0.4.3-alpha.6：8 列幂等零表重建回填（三桶并发真源、正线/退修双列解耦、退修模式与审查归属）
        _backfill_v043_alpha6_columns(conn, tables)


def _infer_legacy_max_concurrent_workers(conn: sqlite3.Connection, tables: set[str]) -> int:
    """为尚未落库 max_concurrent_workers 的历史旧库安全推算合理的并发初值。"""
    cfg_val = 0
    try:
        for row in conn.execute("PRAGMA database_list").fetchall():
            db_file = str(row["file"] or "").strip()
            if not db_file:
                continue
            p = Path(db_file).resolve()
            for cand in (p.parent / "config.json", p.parent.parent / "config.json"):
                if cand.is_file():
                    raw = json.loads(cand.read_text(encoding="utf-8"))
                    if isinstance(raw, dict) and raw.get("max_concurrent_workers") is not None:
                        v = int(raw["max_concurrent_workers"])
                        if v > 0:
                            cfg_val = v
                            break
            if cfg_val > 0:
                break
    except Exception:
        cfg_val = 0

    max_subq = 0
    if "subproblem_runtime_state" in tables:
        sub_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(subproblem_runtime_state)").fetchall()}
        if "max_active_branches" in sub_cols:
            row = conn.execute("SELECT MAX(COALESCE(max_active_branches, 0)) AS m FROM subproblem_runtime_state").fetchone()
            max_subq = int((row["m"] if row else 0) or 0)

    max_fam_sum = 0
    if "method_families" in tables:
        row = conn.execute(
            """
            SELECT MAX(s) AS m FROM (
                SELECT SUM(COALESCE(slot_quota, 0)) AS s
                FROM method_families
                WHERE family_status = 'ACTIVE'
                GROUP BY question_id
            )
            """
        ).fetchone()
        max_fam_sum = int((row["m"] if row else 0) or 0)

    return max(1, cfg_val, max_subq, max_fam_sum)


def _backfill_v043_alpha6_columns(conn: sqlite3.Connection, tables: set[str]) -> None:
    """幂等回填 v0.4.3-alpha.6 的 8 个新增列，保证任意历史存量库平滑接入。"""
    # 3a. parse0_contract.max_concurrent_workers
    if "parse0_contract" in tables:
        p0_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(parse0_contract)").fetchall()}
        if "max_concurrent_workers" in p0_cols:
            p0 = conn.execute(
                "SELECT max_concurrent_workers FROM parse0_contract WHERE contract_id = 'active'"
            ).fetchone()
            if p0 is not None and p0["max_concurrent_workers"] is None:
                inferred = _infer_legacy_max_concurrent_workers(conn, tables)
                conn.execute(
                    "UPDATE parse0_contract SET max_concurrent_workers = ? WHERE contract_id = 'active' AND max_concurrent_workers IS NULL",
                    (inferred,),
                )

    # 3b. lineage_nodes.{origin_research_node_id, revision_round, revision_mode}
    if "lineage_nodes" in tables:
        node_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(lineage_nodes)").fetchall()}
        if {"origin_research_node_id", "revision_round", "revision_mode"}.issubset(node_cols):
            # 非退修叶归属自身
            conn.execute(
                """
                UPDATE lineage_nodes
                SET origin_research_node_id = node_id
                WHERE COALESCE(is_revise_leaf, 0) = 0
                  AND COALESCE(origin_research_node_id, '') = ''
                """
            )
            # 历史退修叶沿 parent_node_id 向上回溯至最近非退修祖先
            rows = conn.execute(
                """
                SELECT node_id, parent_node_id, COALESCE(is_revise_leaf, 0) AS is_revise_leaf,
                       COALESCE(origin_research_node_id, '') AS origin_research_node_id,
                       COALESCE(revision_round, 0) AS revision_round,
                       COALESCE(revision_mode, '') AS revision_mode,
                       COALESCE(revise_count, 0) AS revise_count
                FROM lineage_nodes
                """
            ).fetchall()
            node_map = {str(r["node_id"]): r for r in rows}
            for r in rows:
                if int(r["is_revise_leaf"] or 0) != 1:
                    continue
                nid = str(r["node_id"])
                origin_id = str(r["origin_research_node_id"] or "").strip()
                rev_round = int(r["revision_round"] or 0)
                rev_mode = str(r["revision_mode"] or "").strip()
                if not origin_id or rev_round <= 0 or not rev_mode:
                    cur = nid
                    depth = 0
                    visited: set[str] = {cur}
                    resolved_origin = ""
                    while cur in node_map:
                        parent_id = str(node_map[cur]["parent_node_id"] or "").strip()
                        if not parent_id or parent_id in visited:
                            break
                        visited.add(parent_id)
                        depth += 1
                        p_row = node_map.get(parent_id)
                        if p_row is None:
                            resolved_origin = parent_id
                            break
                        if int(p_row["is_revise_leaf"] or 0) == 0:
                            resolved_origin = parent_id
                            break
                        cur = parent_id
                    if not origin_id:
                        origin_id = resolved_origin or nid
                    if rev_round <= 0:
                        rev_round = max(1, depth, int(r["revise_count"] or 0))
                    if not rev_mode:
                        rev_mode = "FIX"
                    conn.execute(
                        """
                        UPDATE lineage_nodes
                        SET origin_research_node_id = ?,
                            revision_round = ?,
                            revision_mode = ?
                        WHERE node_id = ?
                        """,
                        (origin_id, rev_round, rev_mode, nid),
                    )

    # 3c. review_queue.origin_research_node_id
    if "review_queue" in tables:
        rq_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(review_queue)").fetchall()}
        if "origin_research_node_id" in rq_cols:
            if "lineage_nodes" in tables:
                conn.execute(
                    """
                    UPDATE review_queue
                    SET origin_research_node_id = COALESCE(
                        (
                            SELECT COALESCE(NULLIF(n.origin_research_node_id, ''), n.node_id)
                            FROM lineage_nodes n
                            WHERE n.node_id = review_queue.source_node_id
                        ),
                        review_queue.source_node_id
                    )
                    WHERE COALESCE(origin_research_node_id, '') = ''
                    """
                )
            else:
                conn.execute(
                    """
                    UPDATE review_queue
                    SET origin_research_node_id = source_node_id
                    WHERE COALESCE(origin_research_node_id, '') = ''
                    """
                )

    # 3d. tree_frontier_leads.revision_mode
    if "tree_frontier_leads" in tables:
        tfl_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(tree_frontier_leads)").fetchall()}
        if "revision_mode" in tfl_cols:
            conn.execute(
                """
                UPDATE tree_frontier_leads
                SET revision_mode = 'FIX'
                WHERE lead_kind = 'REVISE_MANUSCRIPT'
                  AND COALESCE(revision_mode, '') = ''
                """
            )
