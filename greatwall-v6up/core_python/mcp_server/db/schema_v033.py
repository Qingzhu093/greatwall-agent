"""GreatWall Agent v0.4 多游标谱系树前沿池与关联 DDL 导出。"""

from __future__ import annotations

from .schema_v04 import (
    V04_EPISTEMIC_EDGES_DDL,
    V04_MINI_PAPERS_VIEW_SQL,
    V04_SEALED_HANDOFF_TRIGGER_SQL,
    V04_TREE_FRONTIER_LEADS_DDL,
    V04_WAVE_CONFERENCES_DDL,
)

V033_SCHEMA_SQL = V04_TREE_FRONTIER_LEADS_DDL

V033_OPEN_LEMMA_GAPS_DDL = """
CREATE TABLE IF NOT EXISTS open_lemma_gaps (
    gap_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    blocked_node_id TEXT REFERENCES lineage_nodes(node_id),
    blocked_family_id TEXT REFERENCES method_families(family_id),
    origin_review_id TEXT REFERENCES review_queue(review_id),
    created_by_source TEXT NOT NULL DEFAULT 'companion'
        CHECK(created_by_source IN ('companion', 'composite_verifier', 'conference_communique', 'chief_human')),
    formal_statement_md TEXT NOT NULL,
    verification_spec_md TEXT NOT NULL DEFAULT '',
    gap_tier TEXT NOT NULL DEFAULT 'NON_BLOCKING' CHECK(gap_tier IN ('LOAD_BEARING', 'NON_BLOCKING', 'IMPROVEMENT')),
    source_entry_id TEXT,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'FULFILLED', 'CANCELLED')),
    fulfilled_by_entry_id TEXT REFERENCES internal_research_ledger(entry_id),
    created_at TEXT NOT NULL,
    fulfilled_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_lemma_gaps_q_status ON open_lemma_gaps(question_id, status);
"""

V033_EPISTEMIC_EDGES_DDL = V04_EPISTEMIC_EDGES_DDL
V033_WAVE_CONFERENCES_DDL = V04_WAVE_CONFERENCES_DDL
V033_SEALED_HANDOFF_TRIGGER_SQL = V04_SEALED_HANDOFF_TRIGGER_SQL
V033_MINI_PAPERS_VIEW_SQL = V04_MINI_PAPERS_VIEW_SQL
