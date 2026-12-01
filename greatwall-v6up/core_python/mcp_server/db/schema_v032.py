"""院内零外网专题文献综述请求表与纯净馆藏目录视图 DDL（v0.4）。"""

from __future__ import annotations

from .schema_v04 import V04_MINI_PAPERS_VIEW_SQL

V032_SCHEMA_SQL = """
-- ============================================================================
-- 33. 院内零外网专题文献综述请求与报告表 (internal_survey_requests)
-- 与外网 survey_requests 物理分表，严防 external_surveyor 误触院内机密
-- ============================================================================
CREATE TABLE IF NOT EXISTS internal_survey_requests (
    survey_req_id TEXT PRIMARY KEY,
    epoch_id INTEGER NOT NULL DEFAULT 1,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    requester_role TEXT NOT NULL CHECK(requester_role IN ('explorer', 'lineage_companion', 'gw_chief')),
    requester_node_id TEXT REFERENCES lineage_nodes(node_id),
    requester_session_id TEXT NOT NULL DEFAULT '',
    query_md TEXT NOT NULL CHECK(length(query_md) BETWEEN 10 AND 1500),
    focus_scope TEXT NOT NULL DEFAULT 'QUESTION_ONLY'
        CHECK(focus_scope IN ('QUESTION_ONLY', 'CROSS_QUESTION_ALL')),
    status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK(status IN ('PENDING', 'RUNNING', 'FULFILLED', 'FAILED')),
    report_md TEXT NOT NULL DEFAULT '' CHECK(length(report_md) <= 16000),
    cited_entry_ids_json TEXT NOT NULL DEFAULT '[]',
    cited_obs_ids_json TEXT NOT NULL DEFAULT '[]',
    chronicler_session_id TEXT NOT NULL DEFAULT '',
    error_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    fulfilled_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_int_survey_q_status
    ON internal_survey_requests(question_id, status, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_int_survey_node
    ON internal_survey_requests(requester_node_id, created_at DESC);
"""

MINI_PAPERS_VIEW_SQL = V04_MINI_PAPERS_VIEW_SQL
