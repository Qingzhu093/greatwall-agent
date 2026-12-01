"""GreatWall Agent v0.4 基础核心表 DDL 与硬触发器（零 v0.3 八股遗留列）。"""

from __future__ import annotations

BASE_SCHEMA_SQL = """
-- ============================================================================
-- 1. Parse 0 六项启动契约表 (parse0_contract)
-- ============================================================================
CREATE TABLE IF NOT EXISTS parse0_contract (
    contract_id TEXT PRIMARY KEY,
    goal_and_completion_md TEXT NOT NULL,
    subquestions_json TEXT NOT NULL DEFAULT '["Q1"]',
    question_order_json TEXT NOT NULL DEFAULT '[]',
    initial_instruments_json TEXT NOT NULL DEFAULT '[]',
    seed_families_json TEXT NOT NULL DEFAULT '[]',
    total_budget_json TEXT NOT NULL DEFAULT '{}',
    min_commitment_window_sec INTEGER NOT NULL DEFAULT 0,
    delivery_spec_md TEXT NOT NULL DEFAULT '',
    shared_inputs_json TEXT NOT NULL DEFAULT '[]',
    stage1_works_checked INTEGER NOT NULL DEFAULT 0,
    latest_spec_revision INTEGER NOT NULL DEFAULT 0,
    latest_ruling_summary_md TEXT NOT NULL DEFAULT '',
    ruling_fingerprint_sha256 TEXT NOT NULL DEFAULT '',
    autonomy_mode TEXT NOT NULL DEFAULT 'WAVE_CONFIRM'
        CHECK(autonomy_mode IN ('WAVE_CONFIRM','AUTOPILOT')),
    human_signed_at TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'STAGE1_PARSE0'
        CHECK(stage IN ('STAGE1_PARSE0','STAGE2_EVOLVE','STAGE3_CONSOLIDATE','CLOSED_VERIFIED')),
    consecutive_non_l1_handoffs INTEGER NOT NULL DEFAULT 0,
    epoch_id INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- ============================================================================
-- 2. 科研仪器科注册与版本表 (instruments)
-- ============================================================================
CREATE TABLE IF NOT EXISTS instruments (
    instrument_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    question_id TEXT NOT NULL,
    instrument_role TEXT NOT NULL CHECK(instrument_role IN ('VERDICT','PROBE','ENV')),
    instrument_rel_path TEXT NOT NULL,
    frozen_snapshot_path TEXT,
    instrument_sha256 TEXT NOT NULL,
    calibration_suite_rel_path TEXT,
    purpose_one_liner TEXT NOT NULL DEFAULT '',
    usage_manual_md TEXT NOT NULL DEFAULT '',
    artifact_schema TEXT NOT NULL DEFAULT 'python_run',
    plugin_protocol_version TEXT NOT NULL DEFAULT 'v3',
    health_status TEXT NOT NULL DEFAULT 'HEALTHY' CHECK(health_status IN ('HEALTHY','UNHEALTHY')),
    consecutive_error_count INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    default_spec_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (instrument_id, version)
);
CREATE INDEX IF NOT EXISTS idx_instruments_q_active ON instruments(question_id, is_active);

-- ============================================================================
-- 3. 真相 ①：观测账 (observations，旧收据永久不可覆写)
-- ============================================================================
CREATE TABLE IF NOT EXISTS observations (
    obs_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    instrument_version INTEGER NOT NULL,
    tier TEXT NOT NULL CHECK(tier IN ('official','heavy')),
    candidate_entry_sha256 TEXT NOT NULL,
    tools_dir_sha256 TEXT NOT NULL,
    spec_sha256 TEXT NOT NULL,
    instrument_sha256 TEXT NOT NULL,
    cache_key TEXT NOT NULL DEFAULT '',
    frozen_code_snapshot_path TEXT NOT NULL DEFAULT '',
    stage_a_artifact_path TEXT,
    revalidated_from_obs_id TEXT REFERENCES observations(obs_id),
    obs_status TEXT NOT NULL CHECK(obs_status IN (
        'VALID_PASS','MEASURED_REJECTION','VALID_UNDECIDED',
        'CANDIDATE_ERROR','INSTRUMENT_ERROR','INFRA_ERROR',
        'PENDING_REVALIDATION','SUPERSEDED_REVALIDATED','INCOMPATIBLE'
    )),
    tracks_json TEXT NOT NULL DEFAULT '{}',
    details_text TEXT DEFAULT '',
    linguistic_prediction TEXT DEFAULT '',
    spec_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_obs_node_q ON observations(question_id, node_id, obs_status);
CREATE INDEX IF NOT EXISTS idx_obs_cache_key ON observations(cache_key, obs_status);
CREATE INDEX IF NOT EXISTS idx_obs_inst ON observations(instrument_id, instrument_version, obs_status);

-- ============================================================================
-- 4. 诊断日志 (probe_diagnostic_logs，高频 probe 绝不污染 observations)
-- ============================================================================
CREATE TABLE IF NOT EXISTS probe_diagnostic_logs (
    probe_id TEXT PRIMARY KEY,
    node_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    instrument_version INTEGER NOT NULL,
    status TEXT NOT NULL,
    tracks_json TEXT NOT NULL DEFAULT '{}',
    details_text TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_probe_node ON probe_diagnostic_logs(node_id, created_at);

-- ============================================================================
-- 5. 重型排队作业 (async_eval_jobs，入队即冻结现场，幂等取回仅扣费一次)
-- ============================================================================
CREATE TABLE IF NOT EXISTS async_eval_jobs (
    job_id TEXT PRIMARY KEY,
    obs_id TEXT,
    question_id TEXT NOT NULL,
    branch_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    instrument_version INTEGER NOT NULL,
    artifact_snapshot_path TEXT NOT NULL,
    frozen_instrument_path TEXT,
    spec_snapshot_json TEXT NOT NULL,
    cache_key TEXT NOT NULL,
    linguistic_prediction TEXT NOT NULL,
    declared_refs_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL CHECK(status IN ('QUEUED','RUNNING','COMPLETED','FAILED')),
    budget_charged INTEGER NOT NULL DEFAULT 0,
    error_text TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_async_jobs_status ON async_eval_jobs(status, created_at);

-- ============================================================================
-- 6. 真相 ②：学派演化树与节点微仓库 (lineage_nodes，v0.4 纯净微仓库结构)
-- ============================================================================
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
    reflections_json TEXT NOT NULL DEFAULT '[]',
    scratch_log_json TEXT NOT NULL DEFAULT '[]',
    lane_assignment TEXT DEFAULT '',
    active_claim_md TEXT NOT NULL DEFAULT '',
    intra_merge_node_ids_json TEXT NOT NULL DEFAULT '[]',
    is_pruned INTEGER NOT NULL DEFAULT 0,
    pending_handoff_mode TEXT CHECK(pending_handoff_mode IS NULL OR pending_handoff_mode IN ('HANDOFF_SEAL','CRASH_RECOVERY')),
    pending_handoff_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nodes_q_branch_status ON lineage_nodes(question_id, branch_id, node_status);
CREATE INDEX IF NOT EXISTS idx_nodes_family ON lineage_nodes(question_id, family_id, node_status);

-- ============================================================================
-- 7. 真相 ②：学派精确界定范围的失败教训表 (lineage_dead_ends)
-- ============================================================================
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

-- ============================================================================
-- 8. 真相 ③左翼：人类经典文献架 (external_literature_cards + FTS5)
-- ============================================================================
CREATE TABLE IF NOT EXISTS external_literature_cards (
    ref_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    title TEXT NOT NULL,
    abstract_md TEXT NOT NULL CHECK(length(abstract_md) BETWEEN 60 AND 1500),
    exact_preconditions_md TEXT NOT NULL,
    formulas_or_operators_md TEXT NOT NULL,
    read_depth TEXT NOT NULL CHECK(read_depth IN ('full_text','specified_sections','abstract_only')),
    support_scope TEXT NOT NULL CHECK(support_scope IN (
        'DIRECT_PROOF_OR_EXACT_MEASUREMENT',
        'CONDITIONALLY_VERIFIED',
        'NEGATIVE_REFUTATION',
        'HEURISTIC_CORRELATION',
        'BACKGROUND_REFERENCE'
    )),
    source_citation TEXT NOT NULL,
    is_unverified_external INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS external_literature_fts USING fts5(
    ref_id UNINDEXED,
    title,
    abstract_md,
    exact_preconditions_md,
    formulas_or_operators_md,
    content='external_literature_cards',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS trg_ext_lit_ai AFTER INSERT ON external_literature_cards BEGIN
    INSERT INTO external_literature_fts(rowid, ref_id, title, abstract_md, exact_preconditions_md, formulas_or_operators_md)
    VALUES (new.rowid, new.ref_id, new.title, new.abstract_md, new.exact_preconditions_md, new.formulas_or_operators_md);
END;

CREATE TRIGGER IF NOT EXISTS trg_ext_lit_ad AFTER DELETE ON external_literature_cards BEGIN
    INSERT INTO external_literature_fts(external_literature_fts, rowid, ref_id, title, abstract_md, exact_preconditions_md, formulas_or_operators_md)
    VALUES ('delete', old.rowid, old.ref_id, old.title, old.abstract_md, old.exact_preconditions_md, old.formulas_or_operators_md);
END;

CREATE TRIGGER IF NOT EXISTS trg_ext_lit_au AFTER UPDATE ON external_literature_cards BEGIN
    INSERT INTO external_literature_fts(external_literature_fts, rowid, ref_id, title, abstract_md, exact_preconditions_md, formulas_or_operators_md)
    VALUES ('delete', old.rowid, old.ref_id, old.title, old.abstract_md, old.exact_preconditions_md, old.formulas_or_operators_md);
    INSERT INTO external_literature_fts(rowid, ref_id, title, abstract_md, exact_preconditions_md, formulas_or_operators_md)
    VALUES (new.rowid, new.ref_id, new.title, new.abstract_md, new.exact_preconditions_md, new.formulas_or_operators_md);
END;

-- ============================================================================
-- 9. 四出口盲审状态机 (review_queue，支持 CLOSED_TREE_VERIFIED / VERIFIED_IN_TREE)
-- ============================================================================
CREATE TABLE IF NOT EXISTS review_queue (
    review_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    source_node_id TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK(source_type IN (
        'LEVEL1_MANUSCRIPT','LEVEL4A_BARRIER','AUDITOR_SALVAGED_LEMMA','LOCAL_LEMMA_SUBMISSION',
        'SNAPSHOT_MANUSCRIPT','COMPOSITE_FULL_GOAL'
    )),
    proposer_session_id TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'STAGE1_BLIND' CHECK(review_status IN (
        'STAGE1_BLIND','STAGE2_UNBLIND','CLOSED_ACCEPTED','CLOSED_TREE_VERIFIED',
        'CLOSED_REVISE','CLOSED_REFUTED','CLOSED_DUPLICATE'
    )),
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
    duplicate_of_entry_id TEXT DEFAULT NULL,
    feedback_consumed_at TEXT,
    chief_audit_focus_md TEXT NOT NULL DEFAULT '',
    sanitized_code_diff_md TEXT NOT NULL DEFAULT '',
    stage1_ledger_json TEXT,
    stage1_locked_at TEXT,
    final_locked_at TEXT,
    final_verdict TEXT CHECK(
        final_verdict IN ('ACCEPT','ACCEPT_NARROWED','VERIFIED_IN_TREE','REVISE','REFUTED','REJECT_DUPLICATE')
        OR final_verdict IS NULL
    ),
    revision_requests_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_review_status ON review_queue(review_status, question_id);

-- ============================================================================
-- 10. 真相 ③右翼：典藏突破架与跨树反例架 (internal_research_ledger + FTS5)
-- ============================================================================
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

CREATE VIRTUAL TABLE IF NOT EXISTS internal_research_fts USING fts5(
    entry_id UNINDEXED,
    title,
    abstract_md,
    exact_verified_scope_md,
    exact_refuted_scope_md,
    content='internal_research_ledger',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS trg_int_led_ai AFTER INSERT ON internal_research_ledger BEGIN
    INSERT INTO internal_research_fts(rowid, entry_id, title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md)
    VALUES (new.rowid, new.entry_id, new.title, new.abstract_md, COALESCE(new.exact_verified_scope_md,''), COALESCE(new.exact_refuted_scope_md,''));
END;

CREATE TRIGGER IF NOT EXISTS trg_int_led_ad AFTER DELETE ON internal_research_ledger BEGIN
    INSERT INTO internal_research_fts(internal_research_fts, rowid, entry_id, title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md)
    VALUES ('delete', old.rowid, old.entry_id, old.title, old.abstract_md, COALESCE(old.exact_verified_scope_md,''), COALESCE(old.exact_refuted_scope_md,''));
END;

CREATE TRIGGER IF NOT EXISTS trg_int_led_au AFTER UPDATE ON internal_research_ledger BEGIN
    INSERT INTO internal_research_fts(internal_research_fts, rowid, entry_id, title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md)
    VALUES ('delete', old.rowid, old.entry_id, old.title, old.abstract_md, COALESCE(old.exact_verified_scope_md,''), COALESCE(old.exact_refuted_scope_md,''));
    INSERT INTO internal_research_fts(rowid, entry_id, title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md)
    VALUES (new.rowid, new.entry_id, new.title, new.abstract_md, COALESCE(new.exact_verified_scope_md,''), COALESCE(new.exact_refuted_scope_md,''));
END;

-- ============================================================================
-- 11. 待重评队列 (pending_revalidation_queue)
-- ============================================================================
CREATE TABLE IF NOT EXISTS pending_revalidation_queue (
    queue_id TEXT PRIMARY KEY,
    obs_id TEXT NOT NULL REFERENCES observations(obs_id),
    question_id TEXT NOT NULL,
    target_instrument_id TEXT NOT NULL,
    target_version INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','DONE','INCOMPATIBLE')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reval_status ON pending_revalidation_queue(status, question_id);

-- ============================================================================
-- 12. 动态学派族谱 (method_families，含 pinned_axioms_json 置顶公理)
-- ============================================================================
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
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_families_q ON method_families(question_id, family_status);

-- ============================================================================
-- 13. 认知与审计边表 (epistemic_edges)
-- ============================================================================
CREATE TABLE IF NOT EXISTS epistemic_edges (
    edge_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    edge_track TEXT NOT NULL CHECK(edge_track IN ('FACT_LOG','CLAIM_DECLARED')),
    edge_type TEXT NOT NULL CHECK(edge_type IN (
        'READ','RETRIEVED','USED_TOOL','MOUNTED_CAPSULE',
        'REQUIRED_PREMISE','INDEPENDENT_SUPPORT','MOTIVATING_REF',
        'INTRA_TREE_MERGE','SUPERSEDES'
    )),
    session_id TEXT DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_edges_src_dst ON epistemic_edges(source_id, target_id, edge_track);
CREATE INDEX IF NOT EXISTS idx_edges_target ON epistemic_edges(target_id, edge_type);

-- ============================================================================
-- 14. 部门工单表 (works_engineering_queue & survey_requests)
-- ============================================================================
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

CREATE TABLE IF NOT EXISTS survey_requests (
    req_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    topic_query TEXT NOT NULL,
    reason TEXT NOT NULL,
    deepen_ref_id TEXT DEFAULT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','FULFILLED','CLOSED_UNAVAILABLE')),
    fulfilled_ref_id TEXT,
    fulfilled_ref_ids_json TEXT NOT NULL DEFAULT '[]',
    resolution_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_survey_status ON survey_requests(status, question_id);

-- ============================================================================
-- 15. 合规告警与只读图视图 (compliance_alerts & saved_graph_queries)
-- ============================================================================
CREATE TABLE IF NOT EXISTS compliance_alerts (
    alert_id TEXT PRIMARY KEY,
    stage TEXT NOT NULL CHECK(stage IN ('PARSE0_GATE','STAGE2_HEARTBEAT','AMBIGUOUS_SPEC_ALERT','CLOSURE_GATE')),
    status TEXT NOT NULL CHECK(status IN ('PASSED','ALERT_AMBIGUOUS_SPEC','ALERT','BLOCKED')),
    blocking_questions_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_graph_queries (
    query_name TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    sql_select TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- ============================================================================
-- 16. 终局冻结与核签状态表 (project_closure_state，单行 id=1)
-- ============================================================================
CREATE TABLE IF NOT EXISTS project_closure_state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','DELIVERY_EXPORTED','REVISION_REQUESTED','CLOSED_VERIFIED')),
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

-- ============================================================================
-- 硬触发器
-- ============================================================================
"""

STAGE1_TRIGGER_SQL = """
DROP TRIGGER IF EXISTS trg_reviews_lock_stage1;
CREATE TRIGGER trg_reviews_lock_stage1
BEFORE UPDATE OF stage1_ledger_json, stage1_locked_at, rigor_score ON review_queue
WHEN OLD.stage1_locked_at IS NOT NULL
  AND (
      COALESCE(NEW.stage1_ledger_json, '') != COALESCE(OLD.stage1_ledger_json, '')
      OR COALESCE(NEW.stage1_locked_at, '') != COALESCE(OLD.stage1_locked_at, '')
      OR COALESCE(NEW.rigor_score, -1) != COALESCE(OLD.rigor_score, -1)
  )
BEGIN
    SELECT RAISE(ABORT, 'STAGE1_LEDGER_IMMUTABLE');
END;

"""

BASE_SCHEMA_SQL += """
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
END;

CREATE TRIGGER IF NOT EXISTS trg_obs_pending_reval_require_queue
BEFORE UPDATE OF obs_status ON observations
WHEN NEW.obs_status = 'PENDING_REVALIDATION'
  AND NOT EXISTS (
      SELECT 1 FROM pending_revalidation_queue q
      WHERE q.obs_id = NEW.obs_id AND q.status = 'PENDING'
  )
BEGIN
    SELECT RAISE(ABORT, 'PENDING_REVALIDATION_MISSING_QUEUE_ROW');
END;
"""
