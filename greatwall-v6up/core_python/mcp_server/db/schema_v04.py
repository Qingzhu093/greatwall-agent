"""GreatWall Agent v0.4 纯净架构权威 DDL（节点微仓库、三书架馆藏、生态地图、封存锁豁免与视图）。"""

from __future__ import annotations

V04_ARCHIVE_MAPS_DDL = """
-- ============================================================================
-- 子题客观《馆藏生态地图》单正文表 (subproblem_archive_maps，替代废弃四栏综述表)
-- ============================================================================
CREATE TABLE IF NOT EXISTS subproblem_archive_maps (
    map_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    revision INTEGER NOT NULL,
    archive_map_md TEXT NOT NULL CHECK(length(archive_map_md) BETWEEN 80 AND 24000),
    cited_entry_ids_json TEXT NOT NULL DEFAULT '[]',
    trigger_reason TEXT NOT NULL DEFAULT 'MANUAL',
    created_at TEXT NOT NULL,
    UNIQUE(question_id, revision)
);
CREATE INDEX IF NOT EXISTS idx_archive_maps_q_rev ON subproblem_archive_maps(question_id, revision DESC);
"""

V04_LINEAGE_NODES_DDL = """
CREATE TABLE IF NOT EXISTS lineage_nodes (
    node_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    family_id TEXT,
    parent_node_id TEXT,
    generation INTEGER NOT NULL DEFAULT 1,
    branch_kind TEXT NOT NULL DEFAULT 'PURE'
        CHECK(branch_kind IN ('PURE','PROTECTED','SYNTHESIS','HUMAN_SEEDED')),
    protection_generations_left INTEGER NOT NULL DEFAULT 1,
    branch_budget_nodes_left INTEGER,
    companion_session_id TEXT NOT NULL DEFAULT '',
    briefing_sealed_at TEXT,
    secondary_donor_node_id TEXT,
    node_status TEXT NOT NULL DEFAULT 'EXPLORING' CHECK(node_status IN (
        'EXPLORING','AWAITING_TRIAGE','PENDING_REVIEW','ACTIVE_REVISING',
        'BLOCKED_L4B','SEALED','CLOSED','RETIRED'
    )),
    control_state TEXT NOT NULL DEFAULT 'AUTO_RUNNING',
    control_generation INTEGER NOT NULL DEFAULT 1,
    session_epoch_id INTEGER NOT NULL DEFAULT 1,
    pending_advisor_notes_json TEXT NOT NULL DEFAULT '[]',
    operator_arrangement_id TEXT,
    personal_turn_active INTEGER NOT NULL DEFAULT 0,
    human_modified INTEGER NOT NULL DEFAULT 0,
    artifact_dirty_since_last_obs INTEGER NOT NULL DEFAULT 0,
    last_reconciled_candidate_sha256 TEXT NOT NULL DEFAULT '',
    last_reconciled_tools_sha256 TEXT NOT NULL DEFAULT '',
    transient_retry_count INTEGER NOT NULL DEFAULT 0,
    worktree_abs_path TEXT NOT NULL,
    retained_snapshot_abs_path TEXT,
    evidence_grade TEXT NOT NULL DEFAULT 'NONE' CHECK(evidence_grade IN ('NONE','ARTIFACT_ONLY','MEASURED')),
    requires_json TEXT NOT NULL DEFAULT '[]',
    premise_revoked INTEGER NOT NULL DEFAULT 0,
    revise_count INTEGER NOT NULL DEFAULT 0,
    spawn_guidance_md TEXT NOT NULL DEFAULT '',
    explorer_summary_md TEXT NOT NULL DEFAULT '',
    about_md TEXT NOT NULL DEFAULT '',
    topics_json TEXT NOT NULL DEFAULT '[]',
    readme_md TEXT NOT NULL DEFAULT '',
    headline_summary TEXT NOT NULL DEFAULT '',
    packages_json TEXT NOT NULL DEFAULT '[]',
    tree_verified INTEGER NOT NULL DEFAULT 0,
    verifier_receipt_md TEXT NOT NULL DEFAULT '',
    verified_review_id TEXT DEFAULT NULL,
    sanitized_code_diff_md TEXT DEFAULT '',
    candidate_rel_path TEXT,
    bound_obs_ids_json TEXT NOT NULL DEFAULT '[]',
    pressure_tokens INTEGER NOT NULL DEFAULT 0,
    effective_context_window INTEGER NOT NULL DEFAULT 360000,
    spec_revision INTEGER NOT NULL DEFAULT 0,
    first_reflection_unlocked INTEGER NOT NULL DEFAULT 0,
    holiday_prompt_id INTEGER,
    holiday_bet_json TEXT NOT NULL DEFAULT '{}',
    holiday_completed INTEGER NOT NULL DEFAULT 0,
    pending_review_feedback_json TEXT NOT NULL DEFAULT '[]',
    peer_takeaways_json TEXT NOT NULL DEFAULT '[]',
    inplace_repair_count INTEGER NOT NULL DEFAULT 0,
    reopen_condition TEXT,
    last_revision_requests_json TEXT NOT NULL DEFAULT '[]',
    sampled_reflection_categories_json TEXT NOT NULL DEFAULT '[]',
    reflections_json TEXT NOT NULL DEFAULT '[]',
    scratch_log_json TEXT NOT NULL DEFAULT '[]',
    lane_assignment TEXT DEFAULT '',
    active_claim_md TEXT NOT NULL DEFAULT '',
    intra_merge_node_ids_json TEXT NOT NULL DEFAULT '[]',
    is_pruned INTEGER NOT NULL DEFAULT 0,
    is_revise_leaf INTEGER NOT NULL DEFAULT 0,
    is_human_reserve INTEGER NOT NULL DEFAULT 0,
    origin_research_node_id TEXT,
    revision_round INTEGER NOT NULL DEFAULT 0,
    revision_mode TEXT NOT NULL DEFAULT '',
    pending_handoff_mode TEXT CHECK(pending_handoff_mode IS NULL OR pending_handoff_mode IN ('HANDOFF_SEAL','CRASH_RECOVERY')),
    pending_handoff_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nodes_q_branch_status ON lineage_nodes(question_id, branch_id, node_status);
CREATE INDEX IF NOT EXISTS idx_nodes_family ON lineage_nodes(question_id, family_id, node_status);
"""

V04_LINEAGE_DEAD_ENDS_DDL = """
CREATE TABLE IF NOT EXISTS lineage_dead_ends (
    dead_end_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    family_id TEXT NOT NULL DEFAULT '',
    node_id TEXT NOT NULL,
    invalidates_ancestor_node_id TEXT,
    category TEXT NOT NULL CHECK(category IN ('SCIENTIFIC_REFUTATION','IMPL_FAILURE','ENV_FAILURE')),
    topics_json TEXT NOT NULL DEFAULT '[]',
    scope_condition_md TEXT NOT NULL,
    failure_mechanism_md TEXT NOT NULL,
    bound_obs_id TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dead_ends_branch ON lineage_dead_ends(branch_id, created_at);
CREATE INDEX IF NOT EXISTS idx_dead_ends_family ON lineage_dead_ends(family_id, created_at);
"""

V04_METHOD_FAMILIES_DDL = """
CREATE TABLE IF NOT EXISTS method_families (
    family_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    mechanism_signature TEXT NOT NULL,
    orthogonal_contrast TEXT NOT NULL,
    declared_mechanism_signature_md TEXT NOT NULL DEFAULT '',
    pinned_axioms_json TEXT NOT NULL DEFAULT '[]',
    family_status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(family_status IN ('ACTIVE','BLOCKED','ARCHIVED')),
    blocking_lemma TEXT,
    slot_quota INTEGER NOT NULL DEFAULT 1,
    protection_waves_left INTEGER NOT NULL DEFAULT 1,
    latest_tree_mandate_md TEXT NOT NULL DEFAULT '',
    donor_node_ids_json TEXT NOT NULL DEFAULT '[]',
    donor_family_ids_json TEXT NOT NULL DEFAULT '[]',
    borrowed_slot_from TEXT DEFAULT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_families_q ON method_families(question_id, family_status);
"""

V04_REVIEW_QUEUE_DDL = """
CREATE TABLE IF NOT EXISTS review_queue (
    review_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    source_node_id TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK(source_type IN (
        'LEVEL1_MANUSCRIPT','LEVEL4A_BARRIER','SALVAGE','AUDITOR_SALVAGED_LEMMA','LOCAL_LEMMA_SUBMISSION',
        'SNAPSHOT_MANUSCRIPT','COMPOSITE_FULL_GOAL'
    )),
    proposer_session_id TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'STAGE1_TRIAGE' CHECK(review_status IN (
        'STAGE1_TRIAGE','STAGE2_BLIND_VERIFY','STAGE1_BLIND','STAGE2_UNBLIND',
        'CLOSED_ACCEPTED','CLOSED_TREE_VERIFIED','CLOSED_REVISE','CLOSED_LOW_VALUE',
        'CLOSED_REFUTED','CLOSED_DUPLICATE'
    )),
    candidate_tier TEXT NOT NULL DEFAULT '' CHECK(candidate_tier IN ('','CORE_L3','TREE_VERIFIED')),
    manuscript_title TEXT NOT NULL DEFAULT '',
    non_blocking INTEGER NOT NULL DEFAULT 1,
    declared_citations_json TEXT NOT NULL DEFAULT '[]',
    declared_supersedes_json TEXT NOT NULL DEFAULT '[]',
    composite_entry_ids_json TEXT NOT NULL DEFAULT '[]',
    rigor_score INTEGER,
    novelty_score INTEGER,
    significance_score INTEGER,
    spec_revision INTEGER NOT NULL DEFAULT 0,
    column_a_snapshot_md TEXT NOT NULL DEFAULT '',
    column_b_snapshot_md TEXT NOT NULL DEFAULT '',
    capsule_api_md TEXT NOT NULL DEFAULT '',
    delivery_notes_md TEXT NOT NULL DEFAULT '',
    bound_obs_ids_json TEXT NOT NULL DEFAULT '[]',
    artifact_rel_path TEXT,
    artifact_snapshot_abs_path TEXT,
    manuscript_dir_rel_path TEXT NOT NULL DEFAULT '',
    supporting_rel_paths_json TEXT NOT NULL DEFAULT '[]',
    revises_review_id TEXT NOT NULL DEFAULT '',
    manuscript_lineage_key TEXT NOT NULL DEFAULT '',
    origin_research_node_id TEXT NOT NULL DEFAULT '',
    salvaged_from_review_id TEXT NOT NULL DEFAULT '',
    salvage_target_md TEXT NOT NULL DEFAULT '',
    duplicate_of_entry_id TEXT DEFAULT NULL,
    feedback_consumed_at TEXT,
    chief_audit_focus_md TEXT NOT NULL DEFAULT '',
    sanitized_code_diff_md TEXT NOT NULL DEFAULT '',
    stage1_ledger_json TEXT,
    stage2_ledger_json TEXT,
    stage1_locked_at TEXT,
    final_locked_at TEXT,
    final_verdict TEXT CHECK(
        final_verdict IN ('ACCEPT','ACCEPT_NARROWED','VERIFIED_IN_TREE','REVISE','REJECT_LOW_VALUE','REFUTED','REJECT_DUPLICATE')
        OR final_verdict IS NULL
    ),
    revision_requests_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_review_status ON review_queue(review_status, question_id);
"""

V04_INTERNAL_RESEARCH_LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS internal_research_ledger (
    entry_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    ledger_type TEXT NOT NULL CHECK(ledger_type IN ('L3_VERIFIED','L2_FAILURE_RECORD')),
    l3_entry_kind TEXT CHECK(l3_entry_kind IN ('POS_THEOREM','NEG_COUNTEREXAMPLE','BARRIER_PROOF') OR l3_entry_kind IS NULL),
    goal_coverage TEXT CHECK(goal_coverage IN ('FULL_GOAL','PARTIAL_OR_LEMMA','EQUIVALENT_REDUCTION') OR goal_coverage IS NULL),
    entry_tier TEXT NOT NULL DEFAULT 'CORE' CHECK(entry_tier IN ('CORE','SUPERSEDED','')),
    updates_baseline INTEGER NOT NULL DEFAULT 0,
    superseded_by_entry_id TEXT DEFAULT NULL,
    supersedes_ids_json TEXT NOT NULL DEFAULT '[]',
    capsule_api_md TEXT NOT NULL DEFAULT '',
    delivery_notes_md TEXT NOT NULL DEFAULT '',
    verified_spec_revision INTEGER NOT NULL DEFAULT 0,
    author_node_id TEXT,
    author_branch_id TEXT,
    author_family_id TEXT,
    tags_json TEXT NOT NULL DEFAULT '[]',
    cited_entries_json TEXT NOT NULL DEFAULT '[]',
    rigor_score INTEGER,
    novelty_score INTEGER,
    significance_score INTEGER,
    overall_score REAL,
    reviewer_comment_md TEXT NOT NULL DEFAULT '',
    l2_category TEXT CHECK(l2_category IN ('REFUTED','UNRESOLVED_OBJECTION') OR l2_category IS NULL),
    title TEXT NOT NULL,
    abstract_md TEXT NOT NULL,
    exact_verified_scope_md TEXT,
    exact_refuted_scope_md TEXT,
    body_proof_or_code_md TEXT NOT NULL,
    bound_obs_ids_json TEXT NOT NULL DEFAULT '[]',
    capsule_dir_abs_path TEXT NOT NULL DEFAULT '',
    capsule_manifest_json TEXT NOT NULL DEFAULT '{}',
    verified_review_id TEXT REFERENCES review_queue(review_id),
    is_active INTEGER NOT NULL DEFAULT 1,
    recheck_required INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ledger_q_type ON internal_research_ledger(question_id, ledger_type, is_active);

CREATE UNIQUE INDEX IF NOT EXISTS uq_l3_verified_review
ON internal_research_ledger(verified_review_id)
WHERE ledger_type = 'L3_VERIFIED';
"""

V04_EPISTEMIC_EDGES_DDL = """
CREATE TABLE IF NOT EXISTS epistemic_edges (
    edge_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    edge_track TEXT NOT NULL CHECK(edge_track IN ('FACT_LOG', 'CLAIM_DECLARED')),
    edge_type TEXT NOT NULL CHECK(edge_type IN (
        'READ', 'RETRIEVED', 'USED_TOOL', 'MOUNTED_CAPSULE',
        'REQUIRED_PREMISE', 'INDEPENDENT_SUPPORT', 'MOTIVATING_REF',
        'INTRA_TREE_MERGE', 'SUPERSEDES'
    )),
    session_id TEXT DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_edges_src_dst ON epistemic_edges(source_id, target_id, edge_track);
CREATE INDEX IF NOT EXISTS idx_edges_target ON epistemic_edges(target_id, edge_type);
"""

V04_RUNTIME_EFFECTS_DDL = """
CREATE TABLE IF NOT EXISTS runtime_effects (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    effect_key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK(kind IN (
        'SPAWN_PAIR',
        'DRAIN_AND_STOP_NODE',
        'CANCEL_NODE_SESSION',
        'WAKE_BLOCKED_BRANCH',
        'REFRESH_ARCHIVE_MAP',
        'RUN_TOPIC_SURVEY',
        'RUN_INTERNAL_SURVEY',
        'RUN_WAVE_CONFERENCE',
        'NOTIFY_POLICY_CHANGED',
        'NOTIFY_CHIEF', 'DELIVER_BRANCH_NOTE', 'DELIVER_HANDBACK_RECEIPT'
    )),
    target_type TEXT NOT NULL CHECK(target_type IN ('NODE', 'QUESTION', 'PROJECT')),
    target_id TEXT NOT NULL,
    target_generation INTEGER NOT NULL DEFAULT 1,
    external_handle_id TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN (
        'PENDING', 'RUNNING', 'DONE', 'CANCELLED', 'FAILED'
    )),
    owner_instance_id TEXT NOT NULL DEFAULT '',
    claimed_at TEXT,
    lease_expires_at TEXT,
    superseded_by_seq INTEGER,
    attempts INTEGER NOT NULL DEFAULT 0,
    due_at TEXT NOT NULL DEFAULT '',
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_effects_status_due ON runtime_effects(status, due_at, seq);
CREATE INDEX IF NOT EXISTS idx_effects_target ON runtime_effects(target_type, target_id, status);
"""

V04_WAVE_CONFERENCES_DDL = """
CREATE TABLE IF NOT EXISTS wave_conferences (
    conference_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    wave_no INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'ASSEMBLING' CHECK(status IN (
        'ASSEMBLING',
        'ROUND_1_OPEN_POSTS', 'ROUND_2_PEER_REPLIES', 'FREE_DISCUSSION', 'CHAIR_MODERATION', 'FOLLOWUP_DEBATE',
        'PORTFOLIO_DISCUSSION', 'PORTFOLIO_MODERATION', 'PORTFOLIO_FOLLOWUP',
        'SESSION1_R1_POSTERS', 'SESSION1_R2_VISITING', 'SESSION1_R3_CHECKOUT', 'SESSION1_MINUTES',
        'SESSION2_R1_POSTERS', 'SESSION2_R2_VISITING', 'SESSION2_R3_CHECKOUT', 'PORTFOLIO_COUNCIL',
        'ROUND_1_CRITIQUE', 'ROUND_2_REBUTTAL', 'SURVEY_REFRESHING',
        'ADJUDICATING', 'PENDING_HUMAN_APPROVAL', 'COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED'
    )),
    participant_nodes_json TEXT NOT NULL,
    agenda_json TEXT NOT NULL DEFAULT '{}',
    human_agenda_md TEXT NOT NULL DEFAULT '',
    human_review_notes_md TEXT NOT NULL DEFAULT '',
    critiques_ledger_json TEXT NOT NULL DEFAULT '[]',
    board_state_json TEXT NOT NULL DEFAULT '{}',
    minutes_md TEXT NOT NULL DEFAULT '',
    peer_takeaways_json TEXT NOT NULL DEFAULT '{}',
    communique_json TEXT NOT NULL DEFAULT '{}',
    communique_public_md TEXT NOT NULL DEFAULT '',
    linked_archive_map_id TEXT DEFAULT NULL,
    linked_survey_id TEXT DEFAULT NULL,
    chair_session_id TEXT NOT NULL DEFAULT '',
    verdict_json TEXT,
    convergence_mode TEXT CHECK(convergence_mode IN ('NONE', 'CONVERGE_FULL_COMPOSITE', 'CONVERGE_SATURATED') OR convergence_mode IS NULL),
    synthesis_budget_nodes INTEGER NOT NULL DEFAULT 2,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    UNIQUE(question_id, wave_no)
);
"""

V04_TREE_FRONTIER_LEADS_DDL = """
CREATE TABLE IF NOT EXISTS tree_frontier_leads (
    lead_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    family_id TEXT NOT NULL REFERENCES method_families(family_id),
    source_node_id TEXT REFERENCES lineage_nodes(node_id),
    created_by_source TEXT NOT NULL DEFAULT 'companion'
        CHECK(created_by_source IN ('parse0_seed', 'companion', 'conference_communique', 'chief_human', 'verifier_revise', 'gap_fulfilled')),
    lead_kind TEXT NOT NULL DEFAULT 'EXTEND'
        CHECK(lead_kind IN ('EXTEND', 'BACKTRACK_BRANCH', 'INTRA_MERGE', 'SYNTHESIS_MERGE', 'REVISE_MANUSCRIPT')),
    anchor_node_id TEXT REFERENCES lineage_nodes(node_id),
    secondary_node_ids_json TEXT NOT NULL DEFAULT '[]',
    target_review_id TEXT REFERENCES review_queue(review_id),
    revision_mode TEXT NOT NULL DEFAULT '',
    requires_json TEXT NOT NULL DEFAULT '[]',
    clean_slate INTEGER NOT NULL DEFAULT 0,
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

# 封存锁显式豁免异步盲审回写列：tree_verified, verifier_receipt_md, verified_review_id
V04_SEALED_HANDOFF_TRIGGER_SQL = """
DROP TRIGGER IF EXISTS trg_nodes_lock_sealed_handoff;
CREATE TRIGGER trg_nodes_lock_sealed_handoff
BEFORE UPDATE OF briefing_sealed_at, about_md, topics_json, readme_md, explorer_summary_md, headline_summary, bound_obs_ids_json, candidate_rel_path ON lineage_nodes
WHEN OLD.briefing_sealed_at IS NOT NULL
  AND (
      COALESCE(NEW.briefing_sealed_at, '') != COALESCE(OLD.briefing_sealed_at, '')
      OR COALESCE(NEW.about_md, '') != COALESCE(OLD.about_md, '')
      OR COALESCE(NEW.topics_json, '') != COALESCE(OLD.topics_json, '')
      OR COALESCE(NEW.readme_md, '') != COALESCE(OLD.readme_md, '')
      OR COALESCE(NEW.explorer_summary_md, '') != COALESCE(OLD.explorer_summary_md, '')
      OR COALESCE(NEW.headline_summary, '') != COALESCE(OLD.headline_summary, '')
      OR COALESCE(NEW.bound_obs_ids_json, '') != COALESCE(OLD.bound_obs_ids_json, '')
      OR COALESCE(NEW.candidate_rel_path, '') != COALESCE(OLD.candidate_rel_path, '')
  )
BEGIN
    SELECT RAISE(ABORT, 'SEALED_HANDOFF_IMMUTABLE');
END;
"""

V04_MINI_PAPERS_VIEW_SQL = """
DROP VIEW IF EXISTS v_library_mini_papers_catalog;
CREATE VIEW v_library_mini_papers_catalog AS
SELECT
    l.entry_id,
    l.question_id,
    l.ledger_type,
    l.l3_entry_kind,
    l.goal_coverage,
    CASE
        WHEN l.ledger_type = 'L2_FAILURE_RECORD' THEN ''
        ELSE COALESCE(NULLIF(l.entry_tier, ''), 'CORE')
    END AS entry_tier,
    COALESCE(l.updates_baseline, 0) AS updates_baseline,
    l.superseded_by_entry_id,
    COALESCE(l.supersedes_ids_json, '[]') AS supersedes_ids_json,
    COALESCE(l.capsule_api_md, '') AS capsule_api_md,
    CASE WHEN COALESCE(TRIM(l.capsule_api_md), '') != '' THEN 1 ELSE 0 END AS has_capsule_api,
    COALESCE(l.delivery_notes_md, '') AS delivery_notes_md,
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
    l.created_at
FROM internal_research_ledger l
WHERE l.is_active = 1
ORDER BY
    CASE COALESCE(NULLIF(l.entry_tier, ''), 'CORE')
        WHEN 'CORE' THEN 0
        ELSE 1
    END ASC,
    COALESCE(l.significance_score, 5) DESC,
    COALESCE(l.overall_score, 5.0) DESC,
    l.created_at DESC;
"""

V043_LIBRARY_SURVEYS_DDL = """
-- ============================================================================
-- v0.4.3 多篇独立专题综述主表与按需专题综述请求队列（双路径并存、互不覆盖）
-- ============================================================================
CREATE TABLE IF NOT EXISTS library_surveys (
    survey_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    topic_slug TEXT NOT NULL,
    survey_kind TEXT NOT NULL CHECK(survey_kind IN ('ON_DEMAND_TOPIC', 'POST_CONFERENCE_SYNTHESIS')),
    revision INTEGER NOT NULL DEFAULT 1,
    title TEXT NOT NULL,
    one_line_summary TEXT NOT NULL DEFAULT '',
    body_md TEXT NOT NULL CHECK(length(body_md) BETWEEN 80 AND 24000),
    cited_entry_ids_json TEXT NOT NULL DEFAULT '[]',
    linked_conference_id TEXT DEFAULT NULL,
    linked_request_id TEXT DEFAULT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE', 'SUPERSEDED')),
    created_at TEXT NOT NULL,
    UNIQUE(question_id, topic_slug, revision)
);
CREATE INDEX IF NOT EXISTS idx_library_surveys_q_status ON library_surveys(question_id, status, created_at DESC);

CREATE TABLE IF NOT EXISTS topic_survey_requests (
    req_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    requester_role TEXT NOT NULL,
    requester_node_id TEXT DEFAULT NULL,
    topic_slug TEXT NOT NULL,
    focus_md TEXT NOT NULL,
    seed_entry_ids_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING', 'FULFILLED', 'CANCELLED')),
    fulfilled_survey_id TEXT DEFAULT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_topic_survey_req_q_status ON topic_survey_requests(question_id, status, created_at ASC);
"""

V04_INCREMENTAL_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("instruments", "purpose_one_liner", "TEXT NOT NULL DEFAULT ''"),
    ("instruments", "usage_manual_md", "TEXT NOT NULL DEFAULT ''"),
    ("instruments", "tool_kind", "TEXT NOT NULL DEFAULT 'ANALYZER'"),
    ("instruments", "adapter_type", "TEXT NOT NULL DEFAULT 'python_eval'"),
    ("instruments", "source_origin", "TEXT NOT NULL DEFAULT 'WORKS_BUILT'"),
    ("instruments", "authority_level", "TEXT NOT NULL DEFAULT 'RESEARCH_TOOL'"),
    ("instruments", "env_allowlist_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("observations", "adapter_type", "TEXT NOT NULL DEFAULT 'python_eval'"),
    ("observations", "output_artifacts_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("parse0_contract", "benchmark_gate_instruments_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("parse0_contract", "max_revise_per_family", "INTEGER NOT NULL DEFAULT 1"),
    ("parse0_contract", "human_reserve_slots", "INTEGER NOT NULL DEFAULT 1"),
    ("parse0_contract", "max_concurrent_workers", "INTEGER"),
    ("parse0_contract", "model_routing_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("lineage_nodes", "assigned_model_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("lineage_nodes", "is_revise_leaf", "INTEGER NOT NULL DEFAULT 0"),
    ("lineage_nodes", "is_human_reserve", "INTEGER NOT NULL DEFAULT 0"),
    ("lineage_nodes", "origin_research_node_id", "TEXT"),
    ("lineage_nodes", "revision_round", "INTEGER NOT NULL DEFAULT 0"),
    ("lineage_nodes", "revision_mode", "TEXT NOT NULL DEFAULT ''"),
    ("lineage_nodes", "sampled_reflection_categories_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("review_queue", "origin_research_node_id", "TEXT NOT NULL DEFAULT ''"),
    ("review_queue", "salvaged_from_review_id", "TEXT NOT NULL DEFAULT ''"),
    ("review_queue", "salvage_target_md", "TEXT NOT NULL DEFAULT ''"),
    ("tree_frontier_leads", "revision_mode", "TEXT NOT NULL DEFAULT ''"),
    ("wave_conferences", "linked_survey_id", "TEXT DEFAULT NULL"),
    ("works_engineering_queue", "target_node_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("works_engineering_queue", "discriminator_eval_report_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("subproblem_runtime_state", "question_goal_md", "TEXT NOT NULL DEFAULT ''"),
    ("survey_requests", "deepen_ref_id", "TEXT DEFAULT NULL"),
    ("survey_requests", "fulfilled_ref_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("method_families", "borrowed_slot_from", "TEXT DEFAULT NULL"),
)
