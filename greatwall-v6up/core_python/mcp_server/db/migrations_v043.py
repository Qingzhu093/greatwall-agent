"""GreatWall Agent v0.4.3 幂等无损热迁移（多篇专题综述表、开放工具正交列、统一弹性熔断与 RUN_TOPIC_SURVEY）。"""

from __future__ import annotations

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
        if "'PORTFOLIO_DISCUSSION'" not in sql_wc:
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
