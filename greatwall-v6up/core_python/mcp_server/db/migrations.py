"""GreatWall Agent v0.4 纯净数据库初始化与 v0.3.x -> v0.4 破坏性净室迁移引擎。

职责：
1. 新库直接创建零历史包袱的 v0.4 纯净表、FTS5、触发器与视图；
2. 存量 v0.3.x 数据库打开时（如离线回放测试切片），自动将有效科研数据无损迁入微仓库与三书架馆藏，
   物理重建剥离全部 v0.3 废弃列（publish_tier / parent_entry_id / column_a_facts_md / taboo_clusters_json 等），
   并物理 DROP 废弃表 lineage_briefings 与 subproblem_living_surveys。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from ..db_runtime import rw_immediate_tx
from .enums import ERR_STORAGE, FailClosedError
from .schema_base import BASE_SCHEMA_SQL, STAGE1_TRIGGER_SQL
from .schema_v03 import V03_SCHEMA_SQL
from .schema_v031 import V031_SCHEMA_SQL
from .schema_v032 import V032_SCHEMA_SQL
from .schema_v033 import V033_OPEN_LEMMA_GAPS_DDL
from .schema_v04 import (
    V04_ARCHIVE_MAPS_DDL,
    V04_EPISTEMIC_EDGES_DDL,
    V04_INCREMENTAL_COLUMNS,
    V04_INTERNAL_RESEARCH_LEDGER_DDL,
    V04_LINEAGE_DEAD_ENDS_DDL,
    V04_LINEAGE_NODES_DDL,
    V04_METHOD_FAMILIES_DDL,
    V04_MINI_PAPERS_VIEW_SQL,
    V04_REVIEW_QUEUE_DDL,
    V04_RUNTIME_EFFECTS_DDL,
    V04_SEALED_HANDOFF_TRIGGER_SQL,
    V04_TREE_FRONTIER_LEADS_DDL,
    V04_WAVE_CONFERENCES_DDL,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _detect_legacy_v2_database(conn: sqlite3.Connection) -> None:
    """检测旧版 v2.2 数据库：直接 Fail-Closed 阻止破坏性覆盖。"""
    tables = {
        str(r["name"])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "observations" in tables:
        obs_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(observations)").fetchall()}
        if "cache_key" not in obs_cols or "obs_status" not in obs_cols:
            raise FailClosedError(
                ERR_STORAGE,
                "检测到旧版 v2.2 数据库（observations 表结构不兼容），请更换工作区目录或移走旧库后再启动！",
            )
    if "lineage_nodes" in tables:
        node_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(lineage_nodes)").fetchall()}
        if "node_status" not in node_cols:
            raise FailClosedError(
                ERR_STORAGE,
                "检测到旧版 v2.2 数据库（lineage_nodes 表结构不兼容），请更换工作区目录或移走旧库后再启动！",
            )


def _run_without_fk(conn: sqlite3.Connection, fn) -> None:
    """在事务外短暂关闭外键并开启 legacy_alter_table，单事务内完成表重建，最后执行外键完整性硬校验。"""
    if conn.in_transaction:
        conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.execute("PRAGMA legacy_alter_table = ON;")
    try:
        with rw_immediate_tx(conn):
            fn(conn)
    finally:
        conn.execute("PRAGMA legacy_alter_table = OFF;")
        conn.execute("PRAGMA foreign_keys = ON;")


def _table_cols(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _table_sql(conn: sqlite3.Connection, table: str) -> str:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return str(row["sql"] or "") if row else ""


def _exec_multi_sql(conn: sqlite3.Connection, script: str) -> None:
    """在当前活跃事务内安全逐条执行多语句 SQL（用 sqlite3.complete_statement 正确跨越 BEGIN...END 分号）。"""
    buf: list[str] = []
    for line in script.splitlines():
        stripped = line.strip()
        if not buf and (not stripped or stripped.startswith("--")):
            continue
        buf.append(line)
        candidate = "\n".join(buf)
        if sqlite3.complete_statement(candidate):
            stmt = candidate.strip()
            if stmt and stmt != ";":
                conn.execute(stmt)
            buf.clear()
    tail = "\n".join(buf).strip()
    if tail and tail != ";":
        conn.execute(tail if tail.endswith(";") else f"{tail};")


def _rebuild_clean_table(conn: sqlite3.Connection, table: str, clean_ddl_script: str, extra_triggers_sql: str = "") -> None:
    """将指定表按 v0.4 纯净 DDL 重建，仅拷贝交集列，彻底剥离已废弃的历史列。"""
    def _do(c: sqlite3.Connection) -> None:
        trigs = c.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = ?",
            (table,),
        ).fetchall()
        for t in trigs:
            c.execute(f'DROP TRIGGER IF EXISTS "{t["name"]}"')
        prev = f"_{table}_v03_old"
        c.execute(f'DROP TABLE IF EXISTS "{prev}"')
        c.execute(f'ALTER TABLE "{table}" RENAME TO "{prev}"')
        _exec_multi_sql(c, clean_ddl_script)
        new_cols = [str(r["name"]) for r in c.execute(f'PRAGMA table_info("{table}")').fetchall()]
        old_cols = _table_cols(c, prev)
        common = [col for col in new_cols if col in old_cols]
        if common:
            col_csv = ", ".join(f'"{col}"' for col in common)
            c.execute(f'INSERT INTO "{table}" ({col_csv}) SELECT {col_csv} FROM "{prev}"')
        c.execute(f'DROP TABLE "{prev}"')
        if extra_triggers_sql:
            _exec_multi_sql(c, extra_triggers_sql)

    _run_without_fk(conn, _do)


_INTERNAL_LEDGER_GUARD_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS trg_l3_require_verified_review
BEFORE INSERT ON internal_research_ledger
WHEN NEW.ledger_type = 'L3_VERIFIED'
  AND (
      NEW.verified_review_id IS NULL
      OR NOT EXISTS (
          SELECT 1 FROM review_queue r
          WHERE r.review_id = NEW.verified_review_id
            AND r.question_id = NEW.question_id
            AND r.review_status = 'CLOSED_ACCEPTED'
            AND r.stage1_locked_at IS NOT NULL
            AND r.final_locked_at IS NOT NULL
            AND r.final_verdict IN ('ACCEPT', 'ACCEPT_NARROWED')
      )
  )
BEGIN
    SELECT RAISE(ABORT, 'L3_REQUIRES_MATCHING_VERIFIED_REVIEW');
END
"""

_LINEAGE_EPOCH_TRIGGER = """
CREATE TRIGGER IF NOT EXISTS trg_lineage_session_epoch AFTER INSERT ON lineage_nodes
WHEN NEW.session_epoch_id = 1
BEGIN
    UPDATE lineage_nodes SET session_epoch_id=COALESCE(
        (SELECT epoch_id FROM parse0_contract WHERE contract_id='active'), 1
    ) WHERE node_id=NEW.node_id;
END
"""


def _migrate_v03x_to_v04_cleanroom(conn: sqlite3.Connection) -> None:
    """若检测到存量 v0.3.x 旧列或旧表，执行一次性净室升级，100% 物理清除旧包袱。"""
    tables = {
        str(r["name"])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    node_cols = _table_cols(conn, "lineage_nodes")
    ledger_cols = _table_cols(conn, "internal_research_ledger")
    fam_cols = _table_cols(conn, "method_families")
    de_cols = _table_cols(conn, "lineage_dead_ends")
    rq_cols = _table_cols(conn, "review_queue")

    needs_cleanroom = (
        "lineage_briefings" in tables
        or "subproblem_living_surveys" in tables
        or "column_a_facts_md" in node_cols
        or "mechanism_summary" in node_cols
        or "publish_tier" in ledger_cols
        or "parent_entry_id" in ledger_cols
        or "taboo_clusters_json" in fam_cols
        or "cluster_tag" in de_cols
        or "declared_parent_entry_id" in rq_cols
        or "'HANDOFF_SEAL'" not in _table_sql(conn, "lineage_nodes")
        or "'CLOSED_TREE_VERIFIED'" not in _table_sql(conn, "review_queue")
        or "'REFRESH_ARCHIVE_MAP'" not in _table_sql(conn, "runtime_effects")
        or "linked_archive_map_id" not in _table_cols(conn, "wave_conferences")
        or "clean_slate" not in _table_cols(conn, "tree_frontier_leads")
    )
    if not needs_cleanroom:
        return

    # 1. 先移除依赖旧列的视图与封存锁触发器
    conn.execute("DROP VIEW IF EXISTS v_library_mini_papers_catalog;")
    conn.execute("DROP TRIGGER IF EXISTS trg_nodes_lock_sealed_handoff;")
    conn.executescript(V04_ARCHIVE_MAPS_DDL)

    # 2. 幂等补齐 v0.4 新列以便先做存量数据无损映射
    pre_additions: tuple[tuple[str, str, str], ...] = (
        ("lineage_nodes", "spawn_guidance_md", "TEXT NOT NULL DEFAULT ''"),
        ("lineage_nodes", "explorer_summary_md", "TEXT NOT NULL DEFAULT ''"),
        ("lineage_nodes", "about_md", "TEXT NOT NULL DEFAULT ''"),
        ("lineage_nodes", "topics_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("lineage_nodes", "readme_md", "TEXT NOT NULL DEFAULT ''"),
        ("lineage_nodes", "headline_summary", "TEXT NOT NULL DEFAULT ''"),
        ("lineage_nodes", "packages_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("lineage_nodes", "tree_verified", "INTEGER NOT NULL DEFAULT 0"),
        ("lineage_nodes", "verifier_receipt_md", "TEXT NOT NULL DEFAULT ''"),
        ("lineage_nodes", "verified_review_id", "TEXT DEFAULT NULL"),
        ("lineage_dead_ends", "topics_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("method_families", "pinned_axioms_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("method_families", "declared_mechanism_signature_md", "TEXT NOT NULL DEFAULT ''"),
        ("method_families", "donor_family_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("internal_research_ledger", "entry_tier", "TEXT NOT NULL DEFAULT 'CORE'"),
        ("internal_research_ledger", "updates_baseline", "INTEGER NOT NULL DEFAULT 0"),
        ("internal_research_ledger", "superseded_by_entry_id", "TEXT DEFAULT NULL"),
        ("internal_research_ledger", "supersedes_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("internal_research_ledger", "capsule_api_md", "TEXT NOT NULL DEFAULT ''"),
        ("internal_research_ledger", "delivery_notes_md", "TEXT NOT NULL DEFAULT ''"),
        ("review_queue", "declared_supersedes_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("review_queue", "capsule_api_md", "TEXT NOT NULL DEFAULT ''"),
        ("review_queue", "delivery_notes_md", "TEXT NOT NULL DEFAULT ''"),
        ("review_queue", "duplicate_of_entry_id", "TEXT DEFAULT NULL"),
        ("wave_conferences", "human_review_notes_md", "TEXT NOT NULL DEFAULT ''"),
        ("wave_conferences", "linked_archive_map_id", "TEXT DEFAULT NULL"),
        ("tree_frontier_leads", "requires_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("tree_frontier_leads", "clean_slate", "INTEGER NOT NULL DEFAULT 0"),
    )
    for tbl, col, col_def in pre_additions:
        if tbl in tables and col not in _table_cols(conn, tbl):
            conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {col_def}")

    with rw_immediate_tx(conn):
        # 2a. 从旧表 lineage_briefings 提取最新一条指导回填至 spawn_guidance_md
        if "lineage_briefings" in tables:
            b_rows = conn.execute(
                """
                SELECT node_id, sec5_immediate_will, sec3_bottleneck
                FROM lineage_briefings
                ORDER BY created_at DESC
                """
            ).fetchall()
            seen_nids: set[str] = set()
            for br in b_rows:
                nid = str(br["node_id"])
                if nid in seen_nids:
                    continue
                seen_nids.add(nid)
                guidance = str(br["sec5_immediate_will"] or br["sec3_bottleneck"] or "").strip()[:600]
                if guidance:
                    conn.execute(
                        "UPDATE lineage_nodes SET spawn_guidance_md = ? WHERE node_id = ? AND spawn_guidance_md = ''",
                        (guidance, nid),
                    )

        # 2b. 从旧表 subproblem_living_surveys 提取最新综述迁入 subproblem_archive_maps
        if "subproblem_living_surveys" in tables:
            s_rows = conn.execute(
                "SELECT * FROM subproblem_living_surveys ORDER BY question_id ASC, revision ASC"
            ).fetchall()
            for sr in s_rows:
                parts = [
                    str(sr["sec1_baseline_and_instruments_md"] or "").strip(),
                    str(sr["sec2_l3_lemma_tree_md"] or "").strip(),
                    str(sr["sec3_avoidance_radar_md"] or "").strip(),
                    str(sr["sec4_explicit_gaps_md"] or "").strip(),
                ]
                merged = "\n\n".join(p for p in parts if p)[:2400]
                if merged:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO subproblem_archive_maps(
                            map_id, question_id, revision, archive_map_md, cited_entry_ids_json, trigger_reason, created_at
                        ) VALUES (?, ?, ?, ?, '[]', ?, ?)
                        """,
                        (
                            str(sr["survey_id"]),
                            str(sr["question_id"]),
                            int(sr["revision"]),
                            merged,
                            str(sr["trigger_reason"] or "MIGRATED_V03"),
                            str(sr["created_at"]),
                        ),
                    )

        # 2c. 迁移存量 lineage_nodes 旧八股字段至微仓库列
        node_cols_now = _table_cols(conn, "lineage_nodes")
        if {"mechanism_summary", "column_a_facts_md", "column_b_hypothesis_md", "will_md", "explorer_will_md"} & node_cols_now:
            rows = conn.execute("SELECT * FROM lineage_nodes").fetchall()
            for r in rows:
                rdict = dict(r)
                nid = str(rdict["node_id"])
                about = str(rdict.get("about_md") or rdict.get("mechanism_summary") or "").strip()[:160]
                exp_sum = str(rdict.get("explorer_summary_md") or rdict.get("explorer_will_md") or "").strip()
                readme = str(rdict.get("readme_md") or "").strip()
                if not readme:
                    segs = [
                        str(rdict.get("column_a_facts_md") or "").strip(),
                        str(rdict.get("column_b_hypothesis_md") or "").strip(),
                        str(rdict.get("will_md") or "").strip(),
                    ]
                    readme = "\n\n".join(s for s in segs if s)[:3000]
                conn.execute(
                    """
                    UPDATE lineage_nodes
                    SET about_md = ?, explorer_summary_md = ?, readme_md = ?
                    WHERE node_id = ?
                    """,
                    (about, exp_sum, readme, nid),
                )

        # 2d. 迁移 lineage_dead_ends.cluster_tag -> topics_json（忽略泛化 'general'）
        if "cluster_tag" in _table_cols(conn, "lineage_dead_ends"):
            de_rows = conn.execute("SELECT dead_end_id, cluster_tag, topics_json FROM lineage_dead_ends").fetchall()
            for dr in de_rows:
                tag = str(dr["cluster_tag"] or "").strip()
                if tag and tag.lower() != "general" and str(dr["topics_json"] or "[]") == "[]":
                    conn.execute(
                        "UPDATE lineage_dead_ends SET topics_json = ? WHERE dead_end_id = ?",
                        (json.dumps([tag], ensure_ascii=False), str(dr["dead_end_id"])),
                    )

        # 2e. 清洗 internal_research_ledger 前先卸下旧 FTS5 触发器与虚表，防止 UPDATE 触及旧索引导致 malformed
        for trig_name in ("trg_int_led_ai", "trg_int_led_ad", "trg_int_led_au"):
            conn.execute(f"DROP TRIGGER IF EXISTS {trig_name}")
        conn.execute("DROP TABLE IF EXISTS internal_research_fts")

        ledger_cols_now = _table_cols(conn, "internal_research_ledger")
        if "publish_tier" in ledger_cols_now:
            conn.execute(
                """
                UPDATE internal_research_ledger
                SET updates_baseline = CASE WHEN publish_tier = 'BASELINE_UPDATE' THEN 1 ELSE updates_baseline END
                WHERE ledger_type = 'L3_VERIFIED'
                """
            )
        conn.execute(
            """
            UPDATE internal_research_ledger
            SET entry_tier = CASE
                WHEN ledger_type = 'L2_FAILURE_RECORD' THEN ''
                WHEN entry_tier = 'SUPERSEDED' OR COALESCE(superseded_by_entry_id, '') != '' THEN 'SUPERSEDED'
                ELSE 'CORE'
            END
            """
        )

        # 2f. 清洗枚举升级值
        if "linked_survey_id" in _table_cols(conn, "wave_conferences"):
            conn.execute(
                "UPDATE wave_conferences SET linked_archive_map_id = linked_survey_id WHERE linked_archive_map_id IS NULL AND linked_survey_id IS NOT NULL"
            )

    # 3. 逐表重建为 100% 纯净 v0.4 表结构（物理剥离旧列 + 更新 CHECK 约束）
    def _clean_handoff_mode(c: sqlite3.Connection) -> None:
        c.execute("UPDATE lineage_nodes SET pending_handoff_mode = 'HANDOFF_SEAL' WHERE pending_handoff_mode = 'HANDOFF_70'")

    if "'HANDOFF_70'" in _table_sql(conn, "lineage_nodes") or "column_a_facts_md" in _table_cols(conn, "lineage_nodes"):
        # 先把旧表的 HANDOFF_70 置空或在新表重建时转换：因为旧表 CHECK 只认 HANDOFF_70，我们在重建拷贝时用 SQL 表达式转换
        def _rebuild_nodes(c: sqlite3.Connection) -> None:
            trigs = c.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'lineage_nodes'").fetchall()
            for t in trigs:
                c.execute(f'DROP TRIGGER IF EXISTS "{t["name"]}"')
            c.execute("DROP TABLE IF EXISTS _lineage_nodes_v03_old")
            c.execute("ALTER TABLE lineage_nodes RENAME TO _lineage_nodes_v03_old")
            for stmt in V04_LINEAGE_NODES_DDL.split(";"):
                if stmt.strip():
                    c.execute(stmt.strip())
            new_cols = [str(r["name"]) for r in c.execute("PRAGMA table_info(lineage_nodes)").fetchall()]
            old_cols = _table_cols(c, "_lineage_nodes_v03_old")
            common = [col for col in new_cols if col in old_cols]
            sel_exprs = [
                "CASE WHEN pending_handoff_mode = 'HANDOFF_70' THEN 'HANDOFF_SEAL' ELSE pending_handoff_mode END"
                if col == "pending_handoff_mode"
                else f'"{col}"'
                for col in common
            ]
            col_csv = ", ".join(f'"{col}"' for col in common)
            c.execute(f"INSERT INTO lineage_nodes ({col_csv}) SELECT {', '.join(sel_exprs)} FROM _lineage_nodes_v03_old")
            c.execute("DROP TABLE _lineage_nodes_v03_old")
            c.execute(_LINEAGE_EPOCH_TRIGGER)

        _run_without_fk(conn, _rebuild_nodes)
    else:
        _run_without_fk(conn, _clean_handoff_mode)

    if "cluster_tag" in _table_cols(conn, "lineage_dead_ends") or "topics_json" not in _table_cols(conn, "lineage_dead_ends"):
        _rebuild_clean_table(conn, "lineage_dead_ends", V04_LINEAGE_DEAD_ENDS_DDL)

    if "taboo_clusters_json" in _table_cols(conn, "method_families") or "pinned_axioms_json" not in _table_cols(conn, "method_families"):
        _rebuild_clean_table(conn, "method_families", V04_METHOD_FAMILIES_DDL)

    if "declared_parent_entry_id" in _table_cols(conn, "review_queue") or "'CLOSED_TREE_VERIFIED'" not in _table_sql(conn, "review_queue"):
        _rebuild_clean_table(conn, "review_queue", V04_REVIEW_QUEUE_DDL)

    l_cols_chk = _table_cols(conn, "internal_research_ledger")
    if (
        "publish_tier" in l_cols_chk
        or "parent_entry_id" in l_cols_chk
        or "verified_spec_revision" not in l_cols_chk
        or "updates_baseline" not in l_cols_chk
    ):
        _rebuild_clean_table(
            conn,
            "internal_research_ledger",
            V04_INTERNAL_RESEARCH_LEDGER_DDL,
        )
        # v0.2.0 老库回填 verified_spec_revision：从对应 review_queue.spec_revision 精确继承
        with rw_immediate_tx(conn):
            conn.execute(
                """
                UPDATE internal_research_ledger
                SET verified_spec_revision = COALESCE(
                    (SELECT r.spec_revision FROM review_queue r WHERE r.review_id = internal_research_ledger.verified_review_id),
                    verified_spec_revision
                )
                WHERE ledger_type = 'L3_VERIFIED' AND verified_spec_revision = 0 AND verified_review_id IS NOT NULL
                """
            )
    if "'DISCRIMINATOR'" not in _table_sql(conn, "works_engineering_queue"):
        _WORKS_V04_DDL = """
        CREATE TABLE IF NOT EXISTS works_engineering_queue (
            ticket_id TEXT PRIMARY KEY,
            question_id TEXT NOT NULL,
            ticket_type TEXT NOT NULL CHECK(ticket_type IN ('INSTRUMENT_ERROR','PAIN_POINT','DUPLICATE_TOOL','EXPLOIT','DISCRIMINATOR')),
            instrument_id TEXT,
            target_node_ids_json TEXT NOT NULL DEFAULT '[]',
            discriminator_eval_report_json TEXT NOT NULL DEFAULT '{}',
            payload_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','RESOLVED','WONTFIX','DUPLICATE')),
            resolution_note TEXT NOT NULL DEFAULT '',
            resolved_by_version INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_works_tickets_status ON works_engineering_queue(status, question_id);
        """
        _rebuild_clean_table(conn, "works_engineering_queue", _WORKS_V04_DDL)
    # v0.4.3 净室瘦身：幂等清理历史残留的 2 张 FTS5 虚表与 6 条同步触发器，保留业务硬约束触发器 trg_l3_require_verified_review
    for _old_fts_trig in (
        "trg_ext_lit_ai",
        "trg_ext_lit_ad",
        "trg_ext_lit_au",
        "trg_int_led_ai",
        "trg_int_led_ad",
        "trg_int_led_au",
    ):
        conn.execute(f"DROP TRIGGER IF EXISTS {_old_fts_trig}")
    conn.execute("DROP TABLE IF EXISTS external_literature_fts")
    conn.execute("DROP TABLE IF EXISTS internal_research_fts")
    conn.executescript(_INTERNAL_LEDGER_GUARD_TRIGGERS.rstrip().rstrip(";") + ";\n")

    if "'ADDENDUM_OF'" in _table_sql(conn, "epistemic_edges") or "'SUPERSEDES'" not in _table_sql(conn, "epistemic_edges"):
        with rw_immediate_tx(conn):
            conn.execute("DELETE FROM epistemic_edges WHERE edge_type = 'ADDENDUM_OF'")
        _rebuild_clean_table(conn, "epistemic_edges", V04_EPISTEMIC_EDGES_DDL)

    if "'REFRESH_LIVING_SURVEY'" in _table_sql(conn, "runtime_effects") or "'REFRESH_ARCHIVE_MAP'" not in _table_sql(conn, "runtime_effects"):
        def _rebuild_effects(c: sqlite3.Connection) -> None:
            c.execute("DROP TABLE IF EXISTS _runtime_effects_v03_old")
            c.execute("ALTER TABLE runtime_effects RENAME TO _runtime_effects_v03_old")
            for stmt in V04_RUNTIME_EFFECTS_DDL.split(";"):
                if stmt.strip():
                    c.execute(stmt.strip())
            new_cols = [str(r["name"]) for r in c.execute("PRAGMA table_info(runtime_effects)").fetchall()]
            old_cols = _table_cols(c, "_runtime_effects_v03_old")
            common = [col for col in new_cols if col in old_cols]
            sel_exprs = [
                "CASE WHEN kind = 'REFRESH_LIVING_SURVEY' THEN 'REFRESH_ARCHIVE_MAP' ELSE kind END"
                if col == "kind"
                else f'"{col}"'
                for col in common
            ]
            col_csv = ", ".join(f'"{col}"' for col in common)
            c.execute(f"INSERT INTO runtime_effects ({col_csv}) SELECT {', '.join(sel_exprs)} FROM _runtime_effects_v03_old")
            c.execute("DROP TABLE _runtime_effects_v03_old")

        _run_without_fk(conn, _rebuild_effects)

    if "linked_survey_id" in _table_cols(conn, "wave_conferences") or "linked_archive_map_id" not in _table_cols(conn, "wave_conferences"):
        if "convergence_mode" in _table_cols(conn, "wave_conferences"):
            conn.execute(
                "UPDATE wave_conferences SET convergence_mode = 'NONE' "
                "WHERE COALESCE(convergence_mode, '') NOT IN ('NONE', 'CONVERGE_FULL_COMPOSITE', 'CONVERGE_SATURATED')"
            )
            conn.commit()
        _rebuild_clean_table(conn, "wave_conferences", V04_WAVE_CONFERENCES_DDL)

    if "tree_frontier_leads" in tables and ("clean_slate" not in _table_cols(conn, "tree_frontier_leads") or "'SUPERSEDED'" not in _table_sql(conn, "tree_frontier_leads")):
        def _rebuild_leads(c: sqlite3.Connection) -> None:
            c.execute("DROP TABLE IF EXISTS _tree_frontier_leads_v03_old")
            c.execute("ALTER TABLE tree_frontier_leads RENAME TO _tree_frontier_leads_v03_old")
            for stmt in V04_TREE_FRONTIER_LEADS_DDL.split(";"):
                if stmt.strip():
                    c.execute(stmt.strip())
            new_cols = [str(r["name"]) for r in c.execute("PRAGMA table_info(tree_frontier_leads)").fetchall()]
            old_cols = _table_cols(c, "_tree_frontier_leads_v03_old")
            common = [col for col in new_cols if col in old_cols]
            sel_exprs = [
                "CASE WHEN status = 'ABANDONED' THEN 'DROPPED' ELSE status END"
                if col == "status"
                else f'"{col}"'
                for col in common
            ]
            col_csv = ", ".join(f'"{col}"' for col in common)
            c.execute(f"INSERT INTO tree_frontier_leads ({col_csv}) SELECT {', '.join(sel_exprs)} FROM _tree_frontier_leads_v03_old")
            c.execute("DROP TABLE _tree_frontier_leads_v03_old")

        _run_without_fk(conn, _rebuild_leads)

    # 4. 物理删除两张废弃旧表
    def _drop_obsolete_tables(c: sqlite3.Connection) -> None:
        c.execute("DROP TABLE IF EXISTS lineage_briefings")
        c.execute("DROP TABLE IF EXISTS subproblem_living_surveys")

    _run_without_fk(conn, _drop_obsolete_tables)


def _ensure_incremental_columns_and_defaults(conn: sqlite3.Connection) -> None:
    """幂等补齐增量列、回填子题初始行与 project_closure_state(1) 单例行。"""
    now = _utc_now_iso()
    for tbl, col, col_def in V04_INCREMENTAL_COLUMNS:
        cols = _table_cols(conn, tbl)
        if cols and col not in cols:
            conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {col_def}")

    slot_cols = _table_cols(conn, "operator_runtime_slots")
    if slot_cols:
        if "slot_tier" not in slot_cols:
            conn.execute("ALTER TABLE operator_runtime_slots ADD COLUMN slot_tier TEXT NOT NULL DEFAULT 'normal'")
        if "worker_exited" not in slot_cols:
            conn.execute("ALTER TABLE operator_runtime_slots ADD COLUMN worker_exited INTEGER NOT NULL DEFAULT 0")

    closure_cols = _table_cols(conn, "project_closure_state")
    if closure_cols:
        sql_closure = _table_sql(conn, "project_closure_state")
        if "'REVISION_REQUESTED'" not in sql_closure or "'EXPORTED_PENDING_VERIFY'" in sql_closure:
            _CLOSURE_V04_DDL = """
            CREATE TABLE IF NOT EXISTS project_closure_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                status TEXT NOT NULL DEFAULT 'OPEN'
                    CHECK (status IN ('OPEN', 'DELIVERY_EXPORTED', 'REVISION_REQUESTED', 'CLOSED_VERIFIED')),
                delivery_mode TEXT,
                latest_delivery_id TEXT,
                latest_delivery_sha256 TEXT,
                frozen_delivery_dir_abs_path TEXT NOT NULL DEFAULT '',
                verifier_audited_delivery_id TEXT,
                verifier_audited_delivery_sha256 TEXT,
                verifier_final_audit_passed INTEGER NOT NULL DEFAULT 0,
                verifier_revision_notes TEXT NOT NULL DEFAULT '',
                human_stop_requested_at TEXT,
                supervisory_signed_at TEXT,
                updated_at TEXT NOT NULL
            );
            """
            def _rebuild_closure(c: sqlite3.Connection) -> None:
                c.execute("DROP TABLE IF EXISTS _project_closure_state_old")
                c.execute("ALTER TABLE project_closure_state RENAME TO _project_closure_state_old")
                c.execute(_CLOSURE_V04_DDL.strip())
                new_cols = [str(r["name"]) for r in c.execute("PRAGMA table_info(project_closure_state)").fetchall()]
                old_cols = _table_cols(c, "_project_closure_state_old")
                common = [col for col in new_cols if col in old_cols]
                sel_exprs = [
                    "CASE WHEN status IN ('EXPORTED_PENDING_REVIEW', 'EXPORTED_PENDING_VERIFY') THEN 'DELIVERY_EXPORTED' ELSE status END"
                    if col == "status"
                    else f'"{col}"'
                    for col in common
                ]
                col_csv = ", ".join(f'"{col}"' for col in common)
                c.execute(f"INSERT INTO project_closure_state ({col_csv}) SELECT {', '.join(sel_exprs)} FROM _project_closure_state_old")
                c.execute("DROP TABLE _project_closure_state_old")
            _run_without_fk(conn, _rebuild_closure)
            closure_cols = _table_cols(conn, "project_closure_state")
        for c_name, c_def in (
            ("delivery_mode", "TEXT"),
            ("latest_delivery_id", "TEXT"),
            ("latest_delivery_sha256", "TEXT"),
            ("frozen_delivery_dir_abs_path", "TEXT NOT NULL DEFAULT ''"),
            ("verifier_audited_delivery_id", "TEXT"),
            ("verifier_audited_delivery_sha256", "TEXT"),
            ("verifier_final_audit_passed", "INTEGER NOT NULL DEFAULT 0"),
            ("verifier_revision_notes", "TEXT NOT NULL DEFAULT ''"),
            ("human_stop_requested_at", "TEXT"),
            ("supervisory_signed_at", "TEXT"),
        ):
            if c_name not in closure_cols:
                conn.execute(f"ALTER TABLE project_closure_state ADD COLUMN {c_name} {c_def}")

    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE lineage_nodes
            SET companion_session_id = 'gw-comp-' || node_id
            WHERE companion_session_id = ''
            """
        )
        conn.execute(
            """
            UPDATE instruments
            SET purpose_one_liner = COALESCE(NULLIF(purpose_one_liner, ''), instrument_role || ' 测量仪器 ' || instrument_id)
            WHERE COALESCE(purpose_one_liner, '') = ''
            """
        )
        p0 = conn.execute(
            """
            SELECT goal_and_completion_md, subquestions_json, latest_spec_revision, min_commitment_window_sec,
                   total_budget_json, stage, human_signed_at, created_at
            FROM parse0_contract
            WHERE contract_id = 'active'
            """
        ).fetchone()
        if p0 is not None:
            try:
                subqs = json.loads(p0["subquestions_json"] or "[]")
            except Exception:
                subqs = []
            try:
                total_budget = json.loads(p0["total_budget_json"] or "{}")
                if not isinstance(total_budget, dict):
                    total_budget = {}
            except Exception:
                total_budget = {}

            latest_rev = int(p0["latest_spec_revision"] or 0)
            min_commit = max(0, int(p0["min_commitment_window_sec"] or 0))
            started_ts = str(p0["human_signed_at"] or p0["created_at"] or now)
            is_closed = str(p0["stage"] or "") == "CLOSED_VERIFIED"
            q_token_budget = max(0, int(total_budget.get("question_token_budget", 0) or 0))
            max_waves = max(0, int(total_budget.get("max_waves", 0) or 0))
            full_goal_md = str(p0["goal_and_completion_md"] or "").strip()

            for raw_q in subqs:
                qid = str(raw_q).strip()
                if not qid:
                    continue
                existing = conn.execute(
                    "SELECT question_id, question_goal_md FROM subproblem_runtime_state WHERE question_id = ?",
                    (qid,),
                ).fetchone()
                if existing is not None:
                    if not str(existing["question_goal_md"] or "").strip() and len(subqs) == 1 and full_goal_md:
                        conn.execute(
                            "UPDATE subproblem_runtime_state SET question_goal_md = ? WHERE question_id = ?",
                            (full_goal_md, qid),
                        )
                    continue

                solved_row = conn.execute(
                    """
                    SELECT entry_id, verified_spec_revision
                    FROM internal_research_ledger
                    WHERE question_id = ?
                      AND ledger_type = 'L3_VERIFIED'
                      AND is_active = 1
                      AND entry_tier = 'CORE'
                      AND goal_coverage = 'FULL_GOAL'
                      AND verified_spec_revision >= ?
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (qid, latest_rev),
                ).fetchone()

                if is_closed:
                    desired, dispatch = "CLOSED", "CLOSED"
                elif solved_row is not None:
                    desired, dispatch = "ACTIVE", "STOPPED_SOLVED"
                else:
                    desired, dispatch = "ACTIVE", "DISPATCHING"

                q_goal = full_goal_md if len(subqs) == 1 else ""
                conn.execute(
                    """
                    INSERT INTO subproblem_runtime_state(
                        question_id, question_goal_md, contract_id, desired_state, dispatch_state,
                        active_spec_revision, solved_entry_id, solved_at_spec_revision,
                        started_at, min_commitment_sec, question_token_budget, max_waves, updated_at
                    ) VALUES (?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        qid,
                        q_goal,
                        desired,
                        dispatch,
                        latest_rev,
                        str(solved_row["entry_id"]) if solved_row is not None else None,
                        int(solved_row["verified_spec_revision"]) if solved_row is not None else None,
                        started_ts,
                        min_commit,
                        q_token_budget,
                        max_waves,
                        now,
                    ),
                )

        conn.execute(
            """
            INSERT OR IGNORE INTO project_closure_state(id, status, verifier_final_audit_passed, updated_at)
            VALUES (1, 'OPEN', 0, ?)
            """,
            (now,),
        )


def _migrate_v042_schema(conn: sqlite3.Connection) -> None:
    """幂等升级 v0.4.0/v0.4.1 旧库至 v0.4.2 约束与列（100% 保留数据、触发器与外键）。"""
    tables = {
        str(r["name"])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "subproblem_archive_maps" in tables:
        sql_amap = _table_sql(conn, "subproblem_archive_maps")
        if "<= 2500" in sql_amap or "<=2500" in sql_amap:
            _rebuild_clean_table(conn, "subproblem_archive_maps", V04_ARCHIVE_MAPS_DDL)

    if "open_lemma_gaps" in tables:
        sql_gap = _table_sql(conn, "open_lemma_gaps")
        if "'NON_BLOCKING'" not in sql_gap or "'conference_communique'" not in sql_gap:
            _rebuild_clean_table(conn, "open_lemma_gaps", V033_OPEN_LEMMA_GAPS_DDL)

    if "review_queue" in tables:
        sql_rq = _table_sql(conn, "review_queue")
        if "'CLOSED_LOW_VALUE'" not in sql_rq or "'REJECT_LOW_VALUE'" not in sql_rq:
            _rebuild_clean_table(conn, "review_queue", V04_REVIEW_QUEUE_DDL, extra_triggers_sql=STAGE1_TRIGGER_SQL)

    if "tree_frontier_leads" in tables:
        sql_tfl = _table_sql(conn, "tree_frontier_leads")
        if "'SYNTHESIS_MERGE'" not in sql_tfl or "'gap_fulfilled'" not in sql_tfl:
            _rebuild_clean_table(conn, "tree_frontier_leads", V04_TREE_FRONTIER_LEADS_DDL)

    if "wave_conferences" in tables:
        sql_wc = _table_sql(conn, "wave_conferences")
        if "'FREE_DISCUSSION'" not in sql_wc:
            _rebuild_clean_table(conn, "wave_conferences", V04_WAVE_CONFERENCES_DDL)


def _migrate_v042_alpha2_schema(conn: sqlite3.Connection) -> None:
    """幂等升级 v0.4.0/v0.4.1/v0.4.2 存量库至 v0.4.2-alpha.2（颠倒盲审 + 8500 字缓冲）。"""
    tables = {
        str(r["name"])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "subproblem_archive_maps" in tables:
        sql_amap = _table_sql(conn, "subproblem_archive_maps")
        if "16000" not in sql_amap and "24000" not in sql_amap:
            _rebuild_clean_table(conn, "subproblem_archive_maps", V04_ARCHIVE_MAPS_DDL)

    if "review_queue" in tables:
        rq_cols = _table_cols(conn, "review_queue")
        sql_rq = _table_sql(conn, "review_queue")
        if (
            "'STAGE1_TRIAGE'" not in sql_rq
            or "'SALVAGE'" not in sql_rq
            or "candidate_tier" not in rq_cols
            or "stage2_ledger_json" not in rq_cols
        ):
            # 重建时不提前挂 trg_reviews_lock_stage1，留待下方统一安全重置在途旧单后由 init_database_schema 统一重装
            _rebuild_clean_table(conn, "review_queue", V04_REVIEW_QUEUE_DDL)

        # 关键：卸除旧触发器后再把尚未结案的存量在途旧单（含 STAGE1_BLIND / STAGE2_UNBLIND）统一安全重置回 STAGE1_TRIAGE，
        # 彻底避免旧 STAGE2_UNBLIND 带着 N=NULL, S=NULL 被新 trg_reviews_lock_stage1 永久锁死；全部 CLOSED_* 历史行原样保留。
        conn.execute("DROP TRIGGER IF EXISTS trg_reviews_lock_stage1")
        with rw_immediate_tx(conn):
            conn.execute(
                """
                UPDATE review_queue
                SET review_status = 'STAGE1_TRIAGE',
                    candidate_tier = '',
                    stage1_locked_at = NULL,
                    stage1_ledger_json = NULL,
                    stage2_ledger_json = NULL,
                    rigor_score = NULL,
                    novelty_score = NULL,
                    significance_score = NULL
                WHERE review_status IN ('STAGE1_BLIND', 'STAGE2_UNBLIND')
                """
            )


def init_database_schema(conn: sqlite3.Connection) -> None:
    """幂等初始化 v0.4.2-alpha.2 全量纯净 Schema，或将存量 v0.3.x / v0.4.x 数据库无损热迁移至 v0.4.2-alpha.2。"""
    _detect_legacy_v2_database(conn)
    conn.executescript(BASE_SCHEMA_SQL)
    conn.executescript(V03_SCHEMA_SQL)
    conn.executescript(V031_SCHEMA_SQL)
    if V032_SCHEMA_SQL.strip():
        conn.executescript(V032_SCHEMA_SQL)
    conn.executescript(V04_ARCHIVE_MAPS_DDL)
    conn.executescript(V04_TREE_FRONTIER_LEADS_DDL)

    _migrate_v03x_to_v04_cleanroom(conn)
    _migrate_v042_schema(conn)
    _migrate_v042_alpha2_schema(conn)
    _ensure_incremental_columns_and_defaults(conn)
    from .migrations_v043 import migrate_v043_schema
    migrate_v043_schema(conn, table_sql_fn=_table_sql, rebuild_clean_table_fn=_rebuild_clean_table)

    conn.executescript(STAGE1_TRIGGER_SQL)
    conn.executescript(V04_SEALED_HANDOFF_TRIGGER_SQL)
    conn.executescript(V04_MINI_PAPERS_VIEW_SQL)
    conn.commit()

    fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
    if fk_violations:
        raise FailClosedError(ERR_STORAGE, f"v0.4 数据库外键完整性校验失败: {len(fk_violations)} 条异常")
