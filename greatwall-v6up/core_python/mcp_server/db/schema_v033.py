"""GreatWall Agent v0.3.3 多游标谱系树、微型论文胶囊与研讨会公报权威 DDL。"""

from __future__ import annotations

V033_SCHEMA_SQL = """
-- ============================================================================
-- 34. 多游标学派谱系树待挖前沿池 (tree_frontier_leads)
-- 支撑顺延、回溯分叉、0% 树内融合、异步退修认领与 gw_chief 人工点穴
-- ============================================================================
CREATE TABLE IF NOT EXISTS tree_frontier_leads (
    lead_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    family_id TEXT NOT NULL REFERENCES method_families(family_id),
    source_node_id TEXT REFERENCES lineage_nodes(node_id),
    created_by_source TEXT NOT NULL DEFAULT 'companion'
        CHECK(created_by_source IN ('parse0_seed', 'companion', 'conference_communique', 'chief_human')),
    lead_kind TEXT NOT NULL DEFAULT 'EXTEND'
        CHECK(lead_kind IN ('EXTEND', 'BACKTRACK_BRANCH', 'INTRA_MERGE', 'REVISE_MANUSCRIPT')),
    anchor_node_id TEXT REFERENCES lineage_nodes(node_id),
    secondary_node_ids_json TEXT NOT NULL DEFAULT '[]',
    target_review_id TEXT REFERENCES review_queue(review_id),
    goal_md TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 100,
    status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK(status IN ('OPEN', 'CLAIMED', 'DONE', 'DROPPED')),
    claimed_by_node_id TEXT REFERENCES lineage_nodes(node_id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tree_leads_fam_status
    ON tree_frontier_leads(family_id, status, priority DESC, created_at ASC);
"""

V033_OPEN_LEMMA_GAPS_DDL = """
CREATE TABLE IF NOT EXISTS open_lemma_gaps (
    gap_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    blocked_node_id TEXT REFERENCES lineage_nodes(node_id),
    blocked_family_id TEXT REFERENCES method_families(family_id),
    origin_review_id TEXT REFERENCES review_queue(review_id),
    created_by_source TEXT NOT NULL DEFAULT 'companion'
        CHECK(created_by_source IN ('companion', 'composite_verifier', 'chief_human')),
    formal_statement_md TEXT NOT NULL,
    verification_spec_md TEXT NOT NULL DEFAULT '',
    gap_tier TEXT NOT NULL DEFAULT 'LOAD_BEARING' CHECK(gap_tier IN ('LOAD_BEARING', 'IMPROVEMENT')),
    source_entry_id TEXT,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'FULFILLED', 'CANCELLED')),
    fulfilled_by_entry_id TEXT REFERENCES internal_research_ledger(entry_id),
    created_at TEXT NOT NULL,
    fulfilled_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_lemma_gaps_q_status ON open_lemma_gaps(question_id, status);
"""

V033_EPISTEMIC_EDGES_DDL = """
CREATE TABLE IF NOT EXISTS epistemic_edges (
    edge_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    edge_track TEXT NOT NULL CHECK(edge_track IN ('FACT_LOG', 'CLAIM_DECLARED')),
    edge_type TEXT NOT NULL CHECK(edge_type IN (
        'READ', 'RETRIEVED', 'USED_TOOL', 'MOUNTED_CAPSULE',
        'REQUIRED_PREMISE', 'INDEPENDENT_SUPPORT', 'MOTIVATING_REF',
        'INTRA_TREE_MERGE'
    )),
    session_id TEXT DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_edges_src_dst ON epistemic_edges(source_id, target_id, edge_track);
CREATE INDEX IF NOT EXISTS idx_edges_target ON epistemic_edges(target_id, edge_type);
"""

V033_WAVE_CONFERENCES_DDL = """
CREATE TABLE IF NOT EXISTS wave_conferences (
    conference_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    wave_no INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'ASSEMBLING' CHECK(status IN (
        'ASSEMBLING',
        'ROUND_1_OPEN_POSTS', 'ROUND_2_PEER_REPLIES', 'CHAIR_MODERATION', 'FOLLOWUP_DEBATE',
        'ROUND_1_CRITIQUE', 'ROUND_2_REBUTTAL', 'SURVEY_REFRESHING',
        'ADJUDICATING', 'PENDING_HUMAN_APPROVAL', 'COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED'
    )),
    participant_nodes_json TEXT NOT NULL,
    agenda_json TEXT NOT NULL DEFAULT '{}',
    human_agenda_md TEXT NOT NULL DEFAULT '',
    critiques_ledger_json TEXT NOT NULL DEFAULT '[]',
    board_state_json TEXT NOT NULL DEFAULT '{}',
    minutes_md TEXT NOT NULL DEFAULT '',
    peer_takeaways_json TEXT NOT NULL DEFAULT '{}',
    communique_json TEXT NOT NULL DEFAULT '{}',
    communique_public_md TEXT NOT NULL DEFAULT '',
    linked_survey_id TEXT REFERENCES subproblem_living_surveys(survey_id),
    chair_session_id TEXT NOT NULL DEFAULT '',
    verdict_json TEXT,
    convergence_mode TEXT CHECK(convergence_mode IN ('NONE', 'CONVERGE_FULL_COMPOSITE', 'CONVERGE_SATURATED') OR convergence_mode IS NULL),
    synthesis_budget_nodes INTEGER NOT NULL DEFAULT 2,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    UNIQUE(question_id, wave_no)
);
"""

V033_SEALED_HANDOFF_TRIGGER_SQL = """
DROP TRIGGER IF EXISTS trg_nodes_lock_sealed_handoff;
CREATE TRIGGER trg_nodes_lock_sealed_handoff
BEFORE UPDATE OF briefing_sealed_at, column_a_facts_md, column_b_hypothesis_md, will_md, explorer_will_md, bound_obs_ids_json, candidate_rel_path ON lineage_nodes
WHEN OLD.briefing_sealed_at IS NOT NULL
  AND (
      COALESCE(NEW.briefing_sealed_at, '') != COALESCE(OLD.briefing_sealed_at, '')
      OR COALESCE(NEW.column_a_facts_md, '') != COALESCE(OLD.column_a_facts_md, '')
      OR COALESCE(NEW.column_b_hypothesis_md, '') != COALESCE(OLD.column_b_hypothesis_md, '')
      OR COALESCE(NEW.will_md, '') != COALESCE(OLD.will_md, '')
      OR COALESCE(NEW.explorer_will_md, '') != COALESCE(OLD.explorer_will_md, '')
      OR COALESCE(NEW.bound_obs_ids_json, '') != COALESCE(OLD.bound_obs_ids_json, '')
      OR COALESCE(NEW.candidate_rel_path, '') != COALESCE(OLD.candidate_rel_path, '')
  )
BEGIN
    SELECT RAISE(ABORT, 'SEALED_HANDOFF_IMMUTABLE');
END;
"""

V033_MINI_PAPERS_VIEW_SQL = """
DROP VIEW IF EXISTS v_library_mini_papers_catalog;
CREATE VIEW v_library_mini_papers_catalog AS
SELECT
    l.entry_id,
    l.question_id,
    l.ledger_type,
    l.l3_entry_kind,
    l.goal_coverage,
    l.publish_tier,
    l.verified_spec_revision,
    l.author_node_id,
    l.author_branch_id,
    l.author_family_id,
    l.title,
    l.abstract_md,
    COALESCE(l.exact_verified_scope_md, l.exact_refuted_scope_md, '') AS scope_md,
    l.tags_json,
    l.cited_entries_json,
    l.bound_obs_ids_json,
    l.capsule_dir_abs_path,
    l.capsule_manifest_json,
    l.rigor_score,
    l.novelty_score,
    l.significance_score,
    l.overall_score,
    l.reviewer_comment_md,
    CASE WHEN l.publish_tier = 'MARGINAL_NOTE' THEN 1 ELSE 0 END AS is_marginal,
    l.created_at
FROM internal_research_ledger l
WHERE l.is_active = 1
ORDER BY
    is_marginal ASC,
    COALESCE(l.significance_score, 5) DESC,
    COALESCE(l.overall_score, 5.0) DESC,
    l.created_at DESC;
"""
