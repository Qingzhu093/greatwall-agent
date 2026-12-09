"""GreatWall Agent v0.4 全仓权威枚举与统一错误码（Single Source of Truth）。"""

from __future__ import annotations

from typing import Any

# ============================================================================
# 统一错误码
# ============================================================================
ERR_AUTH = "ERR_AUTH"
ERR_INVALID_INPUT = "ERR_INVALID_INPUT"
ERR_NOT_FOUND = "ERR_NOT_FOUND"
ERR_CONFLICT = "ERR_CONFLICT"
ERR_LOCKED = "ERR_LOCKED"
ERR_INVARIANT = "ERR_INVARIANT"
ERR_EXECUTION = "ERR_EXECUTION"
ERR_STORAGE = "ERR_STORAGE"
ERR_STALE_EPOCH = "ERR_STALE_EPOCH"
ERR_MISSING_MODEL_BINDING = "MISSING_MODEL_BINDING"
ERR_HUMAN_STOP_NOT_RECORDED = "HUMAN_STOP_NOT_RECORDED"

CORE_ERROR_CODES = frozenset(
    {
        ERR_AUTH,
        ERR_INVALID_INPUT,
        ERR_NOT_FOUND,
        ERR_CONFLICT,
        ERR_LOCKED,
        ERR_INVARIANT,
        ERR_EXECUTION,
        ERR_STORAGE,
        ERR_STALE_EPOCH,
        ERR_MISSING_MODEL_BINDING,
        ERR_HUMAN_STOP_NOT_RECORDED,
    }
)


class FailClosedError(Exception):
    """Fail-Closed 结构化阻断异常。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code if code in CORE_ERROR_CODES else ERR_INVALID_INPUT
        self.message = message

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error_code": self.code,
            "error": self.message,
        }


# ============================================================================
# 仪器科学工程枚举
# ============================================================================
ALLOWED_INSTRUMENT_ROLES = frozenset({"VERDICT", "PROBE", "ENV"})
ALLOWED_TOOL_KINDS = frozenset({"ENV", "ANALYZER", "VERIFIER", "TOOLKIT"})
ALLOWED_ADAPTER_TYPES = frozenset({"python_eval", "cli_runner", "mcp_plugin", "toolkit_lib"})
ALLOWED_SOURCE_ORIGINS = frozenset({"WORKS_BUILT", "COMMUNITY_PLUGIN", "HUMAN_PROVIDED"})
ALLOWED_AUTHORITY_LEVELS = frozenset({"RESEARCH_TOOL", "BENCHMARK_GATE"})
ALLOWED_SURVEY_KINDS = frozenset({"ON_DEMAND_TOPIC", "POST_CONFERENCE_SYNTHESIS"})
ALLOWED_TOPIC_SURVEY_REQUEST_STATUSES = frozenset({"PENDING", "FULFILLED", "CANCELLED"})
ALLOWED_INSTRUMENT_TIERS = frozenset({"probe", "official", "heavy"})
ALLOWED_INSTRUMENT_STATUSES = frozenset({"OK", "CANDIDATE_ERROR", "INSTRUMENT_ERROR", "INFRA_ERROR"})
ALLOWED_VERDICTS = frozenset({"PASS", "FAIL", "UNDECIDED"})
ALLOWED_OBS_STATUSES = frozenset(
    {
        "VALID_PASS",
        "MEASURED_REJECTION",
        "VALID_UNDECIDED",
        "CANDIDATE_ERROR",
        "INSTRUMENT_ERROR",
        "INFRA_ERROR",
        "PENDING_REVALIDATION",
        "SUPERSEDED_REVALIDATED",
        "INCOMPATIBLE",
    }
)
ALLOWED_WORKS_TICKET_TYPES = frozenset(
    {"INSTRUMENT_ERROR", "PAIN_POINT", "DUPLICATE_TOOL", "EXPLOIT", "DISCRIMINATOR"}
)
ALLOWED_TICKET_RESOLUTIONS = frozenset({"RESOLVED", "WONTFIX", "DUPLICATE"})

# ============================================================================
# 谱系微仓库与单分支接力枚举
# ============================================================================
ALLOWED_NODE_STATUSES = frozenset(
    {"EXPLORING", "AWAITING_TRIAGE", "PENDING_REVIEW", "ACTIVE_REVISING", "BLOCKED_L4B", "SEALED", "CLOSED", "RETIRED"}
)
ALLOWED_BRANCH_KINDS = frozenset({"PURE", "PROTECTED", "SYNTHESIS", "HUMAN_SEEDED"})
ALLOWED_NODE_CONTROL_STATES = frozenset(
    {"AUTO_RUNNING", "PAUSE_DRAINING", "HUMAN_ACTIVE", "EARLY_HANDOFF_READY", "HIBERNATED", "DRAIN_AFTER_TURN", "DRAIN_AFTER_HANDOFF"}
)
ALLOWED_EVIDENCE_GRADES = frozenset({"NONE", "ARTIFACT_ONLY", "MEASURED"})
ALLOWED_DEAD_END_CATEGORIES = frozenset({"SCIENTIFIC_REFUTATION", "IMPL_FAILURE", "ENV_FAILURE"})
ALLOWED_COMPANION_MODES = frozenset(
    {"PRE_SPAWN", "REFLECT_37", "HANDOFF_SEAL", "CRASH_RECOVERY", "CONFERENCE_PARTICIPANT"}
)
ALLOWED_PULL_LINEAGE_MODES = frozenset({"tree", "readme", "filter", "checkout"})
ALLOWED_LIBRARY_DETAIL_LEVELS = frozenset({"summary_and_api", "full"})
ALLOWED_VERDICT_3STATE = frozenset({"PIVOT_CONSTRUCTIVE_BET", "SUFFICIENT_EVIDENCE", "MINIMAL_EXPERIMENT_NEXT", "NEED_CONTROL_GROUP"})
ALLOWED_TRIAGE_LEVELS = frozenset({"ROUTINE_CONTINUATION", "LEVEL_1", "LEVEL_2", "LEVEL_3", "LEVEL_4A", "LEVEL_4B"})
ALLOWED_TRIAGE_ACTIONS = frozenset(
    {"CONTINUE", "SUBMIT_BLIND_REVIEW", "INPLACE_REPAIR", "SPAWN_PROTECTED", "SEAL_BARRIER", "PAUSE_TO_READY_QUEUE"}
)
ALLOWED_FORK_MODES = frozenset({"orthogonal", "lateral", "cross_pollinate", "synthesis", "human_seeded"})
ALLOWED_LEMMA_GAP_STATUSES = frozenset({"OPEN", "FULFILLED", "CANCELLED"})
ALLOWED_LEMMA_GAP_SOURCES = frozenset({"companion", "composite_verifier", "conference_communique", "chief_human"})
ALLOWED_LEAD_KINDS = frozenset({"EXTEND", "BACKTRACK_BRANCH", "INTRA_MERGE", "SYNTHESIS_MERGE", "REVISE_MANUSCRIPT"})
ALLOWED_LEAD_STATUSES = frozenset({"OPEN", "CLAIMED", "DONE", "DROPPED", "SUPERSEDED"})
ALLOWED_LEAD_SOURCES = frozenset({"parse0_seed", "companion", "conference_communique", "chief_human", "verifier_revise", "gap_fulfilled"})
ALLOWED_TREE_NEXT_ACTIONS = frozenset({"CONTINUE", "WAIT_FOR_LEMMA", "CONCLUDE"})
ALLOWED_MODERATE_DECISIONS = frozenset({"CONTINUE_DEBATE", "ADVANCE_TO_PORTFOLIO", "CONVERGE_TO_COMMUNIQUE"})

# ============================================================================
# 纯净三书架图书馆、四出口盲审与宏观研讨会枚举
# ============================================================================
ALLOWED_READ_DEPTHS = frozenset({"full_text", "specified_sections", "abstract_only"})
ALLOWED_SUPPORT_SCOPES = frozenset(
    {
        "DIRECT_PROOF_OR_EXACT_MEASUREMENT",
        "CONDITIONALLY_VERIFIED",
        "NEGATIVE_REFUTATION",
        "HEURISTIC_CORRELATION",
        "BACKGROUND_REFERENCE",
    }
)
ALLOWED_SURVEY_OUTCOMES = frozenset({"CARD_PUBLISHED", "UNAVAILABLE_REPORT"})
ALLOWED_SURVEY_STATUSES = frozenset({"PENDING", "FULFILLED", "CLOSED_UNAVAILABLE"})
ALLOWED_L3_ENTRY_KINDS = frozenset({"POS_THEOREM", "NEG_COUNTEREXAMPLE", "BARRIER_PROOF"})
ALLOWED_GOAL_COVERAGES = frozenset({"FULL_GOAL", "PARTIAL_OR_LEMMA", "EQUIVALENT_REDUCTION"})
ALLOWED_ENTRY_TIERS = frozenset({"CORE", "SUPERSEDED"})
ALLOWED_L2_CATEGORIES = frozenset({"REFUTED", "UNRESOLVED_OBJECTION"})
ALLOWED_REVIEW_SOURCE_TYPES = frozenset(
    {
        "LEVEL1_MANUSCRIPT",
        "LEVEL4A_BARRIER",
        "SALVAGE",
        "AUDITOR_SALVAGED_LEMMA",
        "LOCAL_LEMMA_SUBMISSION",
        "SNAPSHOT_MANUSCRIPT",
        "COMPOSITE_FULL_GOAL",
    }
)
ALLOWED_REVIEW_STATUSES = frozenset(
    {
        "STAGE1_TRIAGE",
        "STAGE2_BLIND_VERIFY",
        "STAGE1_BLIND",
        "STAGE2_UNBLIND",
        "CLOSED_ACCEPTED",
        "CLOSED_TREE_VERIFIED",
        "CLOSED_REVISE",
        "CLOSED_LOW_VALUE",
        "CLOSED_REFUTED",
        "CLOSED_DUPLICATE",
    }
)
ALLOWED_TRIAGE_VERDICTS = frozenset({"PASS_TO_VERIFY", "REJECT_DUPLICATE", "REJECT_LOW_VALUE"})
ALLOWED_CANDIDATE_TIERS = frozenset({"CORE_L3", "TREE_VERIFIED"})
ALLOWED_VERIFY_VERDICTS = frozenset({"VERIFIED_FULL", "VERIFIED_NARROWED", "NEEDS_CRITICAL_FIX", "REFUTED"})
ALLOWED_STAGE1_VERDICTS = frozenset({"PASS", "PARTIAL_PASS", "NEEDS_FIX", "REFUTED"})
ALLOWED_FINAL_VERDICTS = frozenset(
    {"ACCEPT", "ACCEPT_NARROWED", "VERIFIED_IN_TREE", "REVISE", "REJECT_LOW_VALUE", "REFUTED", "REJECT_DUPLICATE"}
)
ALLOWED_CLAIMED_EDGE_TYPES = frozenset(
    {
        "REQUIRED_PREMISE",
        "INDEPENDENT_SUPPORT",
        "MOTIVATING_REF",
        "INTRA_TREE_MERGE",
        "SUPERSEDES",
    }
)
ALLOWED_FACT_EDGE_TYPES = frozenset({"READ", "RETRIEVED", "USED_TOOL", "MOUNTED_CAPSULE"})
ALLOWED_WAVE_STATUSES = frozenset(
    {
        "ASSEMBLING",
        "ROUND_1_OPEN_POSTS",
        "ROUND_2_PEER_REPLIES",
        "FREE_DISCUSSION",
        "CHAIR_MODERATION",
        "FOLLOWUP_DEBATE",
        "PORTFOLIO_DISCUSSION",
        "PORTFOLIO_MODERATION",
        "PORTFOLIO_FOLLOWUP",
        "SESSION1_R1_POSTERS",
        "SESSION1_R2_VISITING",
        "SESSION1_R3_CHECKOUT",
        "SESSION1_MINUTES",
        "SESSION2_R1_POSTERS",
        "SESSION2_R2_VISITING",
        "SESSION2_R3_CHECKOUT",
        "PORTFOLIO_COUNCIL",
        "ROUND_1_CRITIQUE",
        "ROUND_2_REBUTTAL",
        "SURVEY_REFRESHING",
        "ADJUDICATING",
        "PENDING_HUMAN_APPROVAL",
        "COMPLETED",
        "CANCELLED",
        "EXPIRED",
        "FAILED",
    }
)
ALLOWED_WAVE_VERDICT_ACTIONS = frozenset(
    {
        "SET_TREE_SLOTS",
        "PRUNE_BRANCH_TIP",
        "ARCHIVE_FAMILY",
        "OPEN_NEW_TREE",
        "SPAWN_SYNTHESIS",
        "MANAGE_FRONTIER_POOL",
        "RESOLVE_HOLIDAY_BETS",
        "DISCRIMINATOR",
        "MANAGE_LEMMA_GAP",
        "CONVERGE_SUBPROBLEM",
        "PAUSE_FOR_HUMAN",
    }
)

ALLOWED_CONFERENCE_SPEECH_ACTS = frozenset(
    {
        "POSTER",
        "VISIT_NOTE",
        "CHECKOUT",
        "PORTFOLIO_ADVICE",
        "PROPOSE_AND_SELF_AUDIT",
        "CRITIQUE_SEAM",
        "ENDORSE_AND_OFFER",
        "WARN_STREETLIGHT",
        "CONFIRM_TAKEAWAY",
    }
)
ALLOWED_CONVERGENCE_MODES = frozenset({"CONVERGE_FULL_COMPOSITE", "CONVERGE_SATURATED"})
ALLOWED_HOLIDAY_OUTCOMES = frozenset({"CONFIRMED", "FALSIFIED", "UNTESTED", "PROMOTED", "DISMISSED"})
ALLOWED_INTERNAL_SURVEY_SCOPES = frozenset({"QUESTION_ONLY", "CROSS_QUESTION_ALL"})

# ============================================================================
# 设施工程、子题停工锁与总控操作枚举
# ============================================================================
ALLOWED_MODEL_ROUTING_STRATEGIES = frozenset(
    {
        "FIXED",
        "FIXED_BY_ROLE",
        "UNIFORM_RANDOM",
        "WEIGHTED_RANDOM",
        "CONDITIONAL_HETEROGENEOUS",
        "PER_FAMILY_STICKY",
        "ROUND_ROBIN",
    }
)
ALLOWED_AUTONOMY_MODES = frozenset({"WAVE_CONFIRM", "AUTOPILOT"})
ALLOWED_SUBPROBLEM_DESIRED_STATES = frozenset({"ACTIVE", "PAUSED", "CLOSED"})
ALLOWED_SUBPROBLEM_DISPATCH_STATES = frozenset(
    {
        "DISPATCHING",
        "STOPPED_SOLVED",
        "PAUSED_SATURATED",
        "PAUSED_HUMAN",
        "PAUSED_BLOCKED",
        "CLOSED",
    }
)
ALLOWED_METRIC_DIRECTIONS = frozenset({"HIGHER_BETTER", "LOWER_BETTER", "QUALITATIVE"})
ALLOWED_INTERVENTION_ACTIONS = frozenset(
    {
        "PAUSE_REQUESTED",
        "CONTROL_YIELDED",
        "HUMAN_CHAT_DETECTED",
        "CODE_RECONCILED",
        "RESUME_REQUESTED",
        "EARLY_HANDOFF_AUTHORIZED",
        "ADVISOR_NOTE_SENT",
        "NODE_HIBERNATED",
        "NODE_RETIRED",
        "NODE_REACTIVATED",
        "TIP_PRUNED",
        "TREE_MANDATE_UPDATED",
        "ANCESTOR_INVALIDATED_ALERT",
    }
)
ALLOWED_INTERVENTION_ACTORS = frozenset({"human_ui", "control_plane", "chief_approved", "chief_direct"})
ALLOWED_RUNTIME_EFFECT_KINDS = frozenset(
    {
        "SPAWN_PAIR",
        "DRAIN_AND_STOP_NODE",
        "CANCEL_NODE_SESSION",
        "WAKE_BLOCKED_BRANCH",
        "REFRESH_ARCHIVE_MAP",
        "RUN_TOPIC_SURVEY",
        "RUN_INTERNAL_SURVEY",
        "RUN_WAVE_CONFERENCE",
        "NOTIFY_POLICY_CHANGED",
        "NOTIFY_CHIEF",
        "DELIVER_BRANCH_NOTE",
        "DELIVER_HANDBACK_RECEIPT",
    }
)
ALLOWED_RUNTIME_EFFECT_TARGETS = frozenset({"NODE", "QUESTION", "PROJECT"})
ALLOWED_RUNTIME_EFFECT_STATUSES = frozenset({"PENDING", "RUNNING", "DONE", "CANCELLED", "FAILED"})
ALLOWED_PROPOSAL_ACTIONS = frozenset(
    {
        "SET_SUBPROBLEM_STATE",
        "AUTHORIZE_EARLY_HANDOFF",
        "AMEND_RULING_DRAFT",
        "AUTHORIZE_PARTIAL_DELIVERY",
        "APPROVE_WAVE_VERDICT",
        "SEED_HUMAN_BRANCH",
        "SUBMIT_WORKS_OR_SURVEY_TICKET",
        "SET_AUTONOMY_MODE",
        "ADVANCE_EPOCH",
    }
)
ALLOWED_PROPOSAL_STATUSES = frozenset(
    {"PENDING_HUMAN", "APPROVED_EXECUTED", "REJECTED", "EXPIRED", "SUPERSEDED"}
)
ALLOWED_DISPATCH_POLICIES = frozenset({"NORMAL", "NO_NEW_DISPATCH", "PAUSED_ALL"})
ALLOWED_DRAIN_MODES = frozenset({"FINISH_CURRENT_TURN", "FINISH_CURRENT_HANDOFF", "IMMEDIATE_YIELD"})
ALLOWED_OPERATION_STATUSES = frozenset({"SETTLED", "DRAINING", "PARTIAL_FAILED", "SUPERSEDED"})
ALLOWED_DELIVERY_MODES = frozenset({"FULL", "PARTIAL_ON_BUDGET", "PARTIAL_ON_HUMAN_STOP"})
ALLOWED_COMPLIANCE_STAGES = frozenset({"PARSE0_GATE", "STAGE2_HEARTBEAT", "AMBIGUOUS_SPEC_ALERT", "CLOSURE_GATE"})
ALLOWED_COMPLIANCE_STATUSES = frozenset({"PASSED", "ALERT_AMBIGUOUS_SPEC", "ALERT", "BLOCKED"})
