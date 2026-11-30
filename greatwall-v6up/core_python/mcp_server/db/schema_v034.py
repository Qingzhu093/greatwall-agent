"""GreatWall Agent v0.3.4 权威增量 DDL：仪器使用手册、自适应二层禁区、有界前沿、源头三层馆藏退场与无人值守备忘。"""

from __future__ import annotations

V034_TREE_FRONTIER_LEADS_DDL = """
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
    requires_json TEXT NOT NULL DEFAULT '[]',
    goal_md TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 100,
    status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK(status IN ('OPEN', 'CLAIMED', 'DONE', 'DROPPED', 'SUPERSEDED')),
    claimed_by_node_id TEXT REFERENCES lineage_nodes(node_id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tree_leads_fam_status
    ON tree_frontier_leads(family_id, status, priority DESC, created_at ASC);
"""

V034_EPISTEMIC_EDGES_DDL = """
CREATE TABLE IF NOT EXISTS epistemic_edges (
    edge_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    edge_track TEXT NOT NULL CHECK(edge_track IN ('FACT_LOG', 'CLAIM_DECLARED')),
    edge_type TEXT NOT NULL CHECK(edge_type IN (
        'READ', 'RETRIEVED', 'USED_TOOL', 'MOUNTED_CAPSULE',
        'REQUIRED_PREMISE', 'INDEPENDENT_SUPPORT', 'MOTIVATING_REF',
        'INTRA_TREE_MERGE', 'ADDENDUM_OF', 'SUPERSEDES'
    )),
    session_id TEXT DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_edges_src_dst ON epistemic_edges(source_id, target_id, edge_track);
CREATE INDEX IF NOT EXISTS idx_edges_target ON epistemic_edges(target_id, edge_type);
"""

V034_MINI_PAPERS_VIEW_SQL = """
DROP VIEW IF EXISTS v_library_mini_papers_catalog;
CREATE VIEW v_library_mini_papers_catalog AS
SELECT
    l.entry_id,
    l.question_id,
    l.ledger_type,
    l.l3_entry_kind,
    l.goal_coverage,
    l.publish_tier,
    COALESCE(NULLIF(l.entry_tier, ''), CASE WHEN l.publish_tier = 'MARGINAL_NOTE' THEN 'ADDENDUM' ELSE 'CORE' END) AS entry_tier,
    l.parent_entry_id,
    l.superseded_by_entry_id,
    COALESCE(l.supersedes_ids_json, '[]') AS supersedes_ids_json,
    COALESCE(l.capsule_api_md, '') AS capsule_api_md,
    CASE WHEN COALESCE(TRIM(l.capsule_api_md), '') != '' THEN 1 ELSE 0 END AS has_capsule_api,
    COALESCE(l.delivery_notes_md, '') AS delivery_notes_md,
    (
        SELECT COUNT(*) FROM internal_research_ledger child
        WHERE child.parent_entry_id = l.entry_id AND child.is_active = 1
    ) AS addendum_count,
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
    CASE WHEN l.publish_tier = 'MARGINAL_NOTE' OR l.entry_tier IN ('ADDENDUM', 'SUPERSEDED') THEN 1 ELSE 0 END AS is_marginal,
    l.created_at
FROM internal_research_ledger l
WHERE l.is_active = 1
ORDER BY
    CASE COALESCE(NULLIF(l.entry_tier, ''), 'CORE')
        WHEN 'CORE' THEN 0
        WHEN 'ADDENDUM' THEN 1
        ELSE 2
    END ASC,
    is_marginal ASC,
    COALESCE(l.significance_score, 5) DESC,
    COALESCE(l.overall_score, 5.0) DESC,
    l.created_at DESC;
"""

V034_INCREMENTAL_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("instruments", "purpose_one_liner", "TEXT NOT NULL DEFAULT ''"),
    ("instruments", "usage_manual_md", "TEXT NOT NULL DEFAULT ''"),
    ("works_engineering_queue", "target_node_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("works_engineering_queue", "discriminator_eval_report_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("method_families", "taboo_clusters_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("method_families", "declared_mechanism_signature_md", "TEXT NOT NULL DEFAULT ''"),
    ("method_families", "donor_family_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("lineage_dead_ends", "cluster_tag", "TEXT NOT NULL DEFAULT 'general'"),
    ("tree_frontier_leads", "requires_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("review_queue", "declared_parent_entry_id", "TEXT DEFAULT NULL"),
    ("review_queue", "declared_supersedes_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("review_queue", "capsule_api_md", "TEXT NOT NULL DEFAULT ''"),
    ("review_queue", "delivery_notes_md", "TEXT NOT NULL DEFAULT ''"),
    ("internal_research_ledger", "entry_tier", "TEXT NOT NULL DEFAULT 'CORE'"),
    ("internal_research_ledger", "parent_entry_id", "TEXT DEFAULT NULL"),
    ("internal_research_ledger", "superseded_by_entry_id", "TEXT DEFAULT NULL"),
    ("internal_research_ledger", "supersedes_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("internal_research_ledger", "capsule_api_md", "TEXT NOT NULL DEFAULT ''"),
    ("internal_research_ledger", "delivery_notes_md", "TEXT NOT NULL DEFAULT ''"),
    ("survey_requests", "deepen_ref_id", "TEXT DEFAULT NULL"),
    ("survey_requests", "fulfilled_ref_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("wave_conferences", "human_review_notes_md", "TEXT NOT NULL DEFAULT ''"),
)
