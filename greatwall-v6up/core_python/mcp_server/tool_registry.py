"""GreatWall Agent v0.3.3 全系统 8 角色 × 44 窄 MCP 工具单一契约注册表（Single Source of Truth）。

职责边界：
- 集中声明 8 大标准角色与全部 44 个窄工具的唯一权威元数据（退役 logistics_coordinator 与 supervisory_committee，下架 publish_living_survey 与 record_conference_minutes，新增 moderate_conference_round）；
- 自动派生 RBAC 白名单、只读拦截表、长耗时表、回合收尾表与 `control_plane/describe_contracts` 握手快照；
- 严禁反向 import `tools_*.py` 或 `control_plane/*`。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .db_schema import CORE_ERROR_CODES
from .mcp_schema_docs import enrich_tool_definitions

CONTRACTS_SCHEMA_VERSION = "0.3.3"

CANONICAL_ROLES: tuple[str, ...] = (
    "gw_chief", "works_engineer", "explorer", "lineage_companion",
    "external_surveyor", "library_chronicler", "library_verifier", "conference_chair",
)

ERROR_CODES: tuple[str, ...] = tuple(sorted(CORE_ERROR_CODES))


def _schema(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required}


def _spec(
    *,
    name: str,
    roles: str | tuple[str, ...],
    access: str,
    description: str,
    input_schema: dict[str, Any],
    needs_workspace_root: bool = False,
    long_running: bool = False,
    concludes_turn: bool = False,
) -> dict[str, Any]:
    role_tuple = (roles,) if isinstance(roles, str) else tuple(roles)
    if not role_tuple:
        raise ValueError(f"工具 {name!r} 缺少授权角色")
    for r in role_tuple:
        if r not in CANONICAL_ROLES:
            raise ValueError(f"非法角色: {r!r}")
    if access not in ("read", "write"):
        raise ValueError(f"非法读写属性: {access!r}")
    return {
        "name": name,
        "role": role_tuple[0],
        "roles": role_tuple,
        "access": access,
        "needs_workspace_root": needs_workspace_root,
        "long_running": long_running,
        "concludes_turn": concludes_turn,
        "description": description,
        "inputSchema": input_schema,
    }


_SCOPE_SCHEMA = {
    "scope_type": {"type": "string", "enum": ["PROJECT", "QUESTION", "NODE"]},
    "target_id": {"type": "string"},
}
_ARRANGEMENT_SCHEMA = _schema(
    {
        **_SCOPE_SCHEMA,
        "priority_weight": {"type": "integer"},
        "max_active_branches": {"type": "integer"},
        "max_concurrent_workers": {"type": "integer"},
        "autonomy_mode": {"type": "string", "enum": ["AUTOPILOT", "WAVE_CONFIRM"]},
        "dispatch_policy": {"type": "string", "enum": ["NORMAL", "NO_NEW_DISPATCH", "PAUSED_ALL"]},
        "inflight_drain_mode": {"type": "string", "enum": ["FINISH_CURRENT_TURN", "FINISH_CURRENT_HANDOFF", "IMMEDIATE_YIELD"]},
        "ends_on_kind": {"type": "string", "enum": ["MANUAL", "AT_TIME", "AFTER_INFLIGHT_BATCH"]},
        "expires_at": {"type": ["string", "null"]},
        "summary_md": {"type": "string"},
        "watch_batch_scope": {**_schema(_SCOPE_SCHEMA, list(_SCOPE_SCHEMA)), "type": ["object", "null"]},
    },
    list(_SCOPE_SCHEMA),
)

_CHIEF_OPERATIONS: list[str] = [
    "init_or_update_parse0", "apply_arrangement", "revoke_arrangement", "node_intervene",
    "family_manage", "prune_tip", "inject_frontier_lead", "spawn_synthesis_tree",
    "open_wave_conference", "inject_conference_agenda", "approve_wave_verdict", "subproblem_govern",
    "review_remedy", "submit_ticket", "cancel_ticket", "request_survey",
    "recover_queue", "pin_note",
]

_RAW_TOOL_SPECS: tuple[dict[str, Any], ...] = (
    # ========================================================================
    # 1. gw_chief（内核 8 个窄工具，另有宿主级 chief_get_node_recent_activity）
    # ========================================================================
    _spec(
        name="chief_get_overview_snapshot",
        roles="gw_chief",
        access="read",
        description="[gw_chief] Inline & Spill 全院轻量总览：返回自主档位、各子题状态/口径/多游标树森林与槽位账本、待拍板提案、告警与活跃研讨会。",
        input_schema=_schema({"question_id": {"type": "string", "default": "ALL"}}, []),
    ),
    _spec(
        name="chief_trace_entity",
        roles="gw_chief",
        access="read",
        description="[gw_chief] 强外键 Chain of Recall 回忆链只读展开：支持 question / family / node / review / entry / conference / proposal / gap / obs 多跳查账。",
        input_schema=_schema(
            {
                "entity_type": {"type": "string"},
                "entity_id": {"type": "string"},
            },
            ["entity_type", "entity_id"],
        ),
    ),
    _spec(
        name="chief_read",
        roles="gw_chief",
        access="read",
        description="[gw_chief] 按 UTF-16 游标分页只读任意对象：contract、question/<Q>/dashboard、survey/<Q>、node/<id>/(manuscript|briefing|will|transcript)、review/<id>/ledger、conference/<id>/(communique|board|minutes)、entry/<id>[/capsule/<rel>]、receipt/<op_id> 与 archive/<epoch>/...",
        input_schema=_schema(
            {
                "resource": {"type": "string"},
                "offset": {"type": "integer", "default": 0},
                "limit": {"type": "integer", "default": 4000},
            },
            ["resource"],
        ),
    ),
    _spec(
        name="chief_operate",
        roles="gw_chief",
        access="write",
        needs_workspace_root=True,
        description="[gw_chief] 人类当面授权（human_rpc_id）或一次性转办授权（handback_id）下，一站式直执立项、调槽、剪枝、插前沿、跨树合体、带补丁批复公报、子题治理与学术救济，返回四态操作回执。",
        input_schema=_schema(
            {
                "operation": {"type": "string", "enum": _CHIEF_OPERATIONS},
                "arrangement": {**_ARRANGEMENT_SCHEMA, "type": ["object", "null"]},
                "arrangements": {"type": ["array", "null"], "items": _ARRANGEMENT_SCHEMA},
                "node_action": {
                    "type": ["object", "null"],
                    "properties": {
                        "node_ids": {"type": "array", "items": {"type": "string"}},
                        "mode": {"type": "string", "enum": ["retire", "hibernate", "pause_takeover", "resume", "early_handoff", "reactivate"]},
                        "archive_family": {"type": "boolean"},
                        "reason": {"type": "string"},
                    },
                    "required": ["node_ids", "mode"],
                },
                "handback_id": {"type": ["string", "null"]},
                "details": {
                    "type": ["object", "null"],
                    "properties": {
                        "arrangement_id": {"type": "string"},
                        "family_id": {"type": "string"},
                        "mode": {"type": "string"},
                        "slot_quota": {"type": "integer"},
                        "mandate_md": {"type": "string"},
                        "salvage_audit": {"type": "boolean"},
                        "node_id": {"type": "string"},
                        "cancel_gap_ids": {"type": "array", "items": {"type": "string"}},
                        "lead_kind": {"type": "string"},
                        "anchor_node_id": {"type": ["string", "null"]},
                        "secondary_node_ids": {"type": "array", "items": {"type": "string"}},
                        "goal_md": {"type": "string"},
                        "spawn_immediately": {"type": "boolean"},
                        "primary_node_id": {"type": "string"},
                        "secondary_node_id": {"type": "string"},
                        "synthesis_goal_md": {"type": "string"},
                        "conference_id": {"type": "string"},
                        "human_agenda_md": {"type": "string"},
                        "post_to_board": {"type": "boolean"},
                        "proposal_id": {"type": "string"},
                        "overrides": {
                            "type": ["object", "null"],
                            "properties": {
                                "drop_action_indices": {"type": "array", "items": {"type": "integer"}},
                                "patch_actions": {"type": "array", "items": {"type": "object"}},
                                "extra_tree_mandates": {"type": "object"},
                                "extra_communique_note_md": {"type": "string"},
                            },
                        },
                        "question_id": {"type": "string"},
                        "sub_op": {"type": "string"},
                        "composite_entry_ids": {"type": "array", "items": {"type": "string"}},
                        "gap_action": {"type": "string"},
                        "gap_id": {"type": "string"},
                        "formal_statement_md": {"type": "string"},
                        "verification_spec_md": {"type": "string"},
                        "remedy_kind": {"type": "string"},
                        "review_id": {"type": "string"},
                        "source_node_id": {"type": "string"},
                        "chief_audit_focus_md": {"type": "string"},
                        "ticket_type": {"type": "string"},
                        "ticket_id": {"type": "string"},
                        "instrument_id": {"type": "string"},
                        "description": {"type": "string"},
                        "topic_query": {"type": "string"},
                        "reason": {"type": "string"},
                        "note_id": {"type": "string"},
                        "content_md": {"type": "string"},
                        "summary_md": {"type": "string"},
                        "goal_and_completion_md": {"type": "string"},
                        "subquestions": {"type": "array", "items": {"type": "string"}},
                        "question_order": {"type": "array", "items": {"type": "string"}},
                        "seed_families": {"type": "array", "items": {"type": "object"}},
                        "initial_instruments": {"type": "array", "items": {"type": "object"}},
                        "autonomy_mode": {"type": "string"},
                        "max_concurrent_workers": {"type": "integer"},
                        "delivery_spec_md": {"type": "string"},
                        "shared_inputs_rel_paths": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            ["operation"],
        ),
    ),
    _spec(
        name="chief_send_branch_note",
        roles="gw_chief",
        access="write",
        description="[gw_chief] 经当面人类授权发导师便签：传 node_id 定点投递单把铲子，或传 family_id 整树广播给本树全部在途铲子并可选更新树委任状。",
        input_schema=_schema(
            {
                "note_md": {"type": "string"},
                "node_id": {"type": "string", "default": ""},
                "family_id": {"type": "string", "default": ""},
                "update_tree_mandate": {"type": "boolean", "default": False},
            },
            ["note_md"],
        ),
    ),
    _spec(
        name="chief_seed_branch",
        roles="gw_chief",
        access="write",
        needs_workspace_root=True,
        description="[gw_chief] 经当面人类授权按完整蓝图新建正交学派树（或向指定树注入高优前沿）并动用 +1 人类保留槽立即拉起首把铲子。",
        input_schema=_schema(
            {
                "question_id": {"type": "string"},
                "family_signature": {"type": "string"},
                "blueprint_md": {"type": "string"},
                "orthogonal_contrast": {"type": "string"},
                "slot_quota": {"type": "integer", "default": 1},
                "target_family_id": {"type": "string", "default": ""},
            },
            ["question_id", "family_signature", "blueprint_md", "orthogonal_contrast"],
        ),
    ),
    _spec(
        name="chief_preview_impact",
        roles="gw_chief",
        access="read",
        description="[gw_chief] 零副作用推测预演：只读测算改题影响面、排雷视图查重、运行安排或公报调整受影响学派树与分支清单。",
        input_schema=_schema(
            {
                "preview_kind": {"type": "string", "enum": ["run_arrangement", "ruling_amendment", "avoidance_check", "wave_verdict", "subproblem_budget"]},
                "arrangement": {**_ARRANGEMENT_SCHEMA, "type": ["object", "null"]},
                "question_id": {"type": "string", "default": "ALL"},
                "query_text": {"type": "string", "default": ""},
                "target_id": {"type": ["string", "null"], "default": None},
            },
            ["preview_kind"],
        ),
    ),
    _spec(
        name="chief_propose_control_action",
        roles="gw_chief",
        access="write",
        description="[gw_chief] 唯一结构化提案提交口：将人类自然语言意图整理为 4 类宪章正门确认单写入 control_proposals，等待人类显式落签。",
        input_schema=_schema(
            {
                "action_type": {"type": "string", "enum": ["AMEND_RULING_DRAFT", "AUTHORIZE_PARTIAL_DELIVERY", "ADVANCE_EPOCH", "APPROVE_WAVE_VERDICT"]},
                "target_id": {"type": "string"},
                "payload": {"type": "object", "default": {}},
                "rationale_md": {"type": "string"},
                "human_action_question": {"type": "string", "default": ""},
            },
            ["action_type", "target_id", "rationale_md"],
        ),
    ),
    # ========================================================================
    # 2. explorer & 共享只读 Pull 工具（8 个）
    # ========================================================================
    _spec(
        name="run_isolated_eval",
        roles="explorer",
        access="write",
        needs_workspace_root=True,
        long_running=True,
        description="[explorer] 统一三档仪器隔离调用：probe（诊断不记 Obs）/ official（正式凭证）/ heavy（冻结快照异步幂等取回）。",
        input_schema=_schema(
            {
                "node_id": {"type": "string"},
                "question_id": {"type": "string"},
                "instrument_id": {"type": "string"},
                "tier": {"type": "string"},
                "artifact_rel_path": {"type": "string"},
                "linguistic_prediction": {"type": "string"},
                "declared_refs": {"type": "array", "items": {"type": "string"}, "default": []},
                "job_id": {"type": ["string", "null"], "default": None},
            },
            ["node_id", "question_id", "instrument_id", "tier", "artifact_rel_path", "linguistic_prediction", "declared_refs"],
        ),
    ),
    _spec(
        name="submit_holiday_bet",
        roles="explorer",
        access="write",
        description="[explorer] 52% 夜科学只读绿洲唯一写入入口，登记可证伪赌注并恢复写码和评测。",
        input_schema=_schema(
            {
                "node_id": {"type": "string"},
                "anomaly_or_analogy_md": {"type": "string"},
                "testable_hypothesis_md": {"type": "string"},
                "falsification_experiment_md": {"type": "string"},
            },
            ["node_id", "anomaly_or_analogy_md", "testable_hypothesis_md", "falsification_experiment_md"],
        ),
    ),
    _spec(
        name="get_living_survey",
        roles=("explorer", "lineage_companion", "conference_chair"),
        access="read",
        description="[explorer(37%+)/lineage_companion(TIER_2/CONF)/conference_chair] 拉取纯 SQL 确定性子题状态盘（原始完成判据、基线、核心 L3、避坑雷达、活跃悬赏与最新《研讨会公报》摘要）。",
        input_schema=_schema(
            {
                "question_id": {"type": "string"},
                "node_id": {"type": "string", "default": ""},
                "conference_id": {"type": "string", "default": ""},
            },
            ["question_id"],
        ),
    ),
    _spec(
        name="query_library_catalog",
        roles=("explorer", "lineage_companion", "conference_chair"),
        access="read",
        description="[explorer/lineage_companion/conference_chair] 二级目录卡 Pull（严格按 TIER_0/TIER_1/TIER_2_SYN/TIER_2/TIER_CONF 隔离，返回 <=350 字简介卡与排雷视图）。",
        input_schema=_schema(
            {
                "question_id": {"type": "string"},
                "scope": {"type": "string"},
                "keyword": {"type": "string", "default": ""},
                "node_id": {"type": "string", "default": ""},
                "conference_id": {"type": "string", "default": ""},
            },
            ["question_id", "scope"],
        ),
    ),
    _spec(
        name="get_library_entry",
        roles=("explorer", "lineage_companion", "conference_chair", "library_verifier"),
        access="read",
        needs_workspace_root=True,
        description="[explorer/lineage_companion/conference_chair/library_verifier(Stage2锁盘后)] 三级完整原文与论文胶囊附件 Pull；支持 attachment_rel_path 单读附录与 mount_to_worktree=True 只读挂载胶囊至 .greatwall_library/ 并写 MOUNTED_CAPSULE 边。",
        input_schema=_schema(
            {
                "entry_id": {"type": "string"},
                "node_id": {"type": "string", "default": ""},
                "review_id": {"type": "string", "default": ""},
                "conference_id": {"type": "string", "default": ""},
                "attachment_rel_path": {"type": "string", "default": ""},
                "mount_to_worktree": {"type": "boolean", "default": False},
            },
            ["entry_id"],
        ),
    ),
    _spec(
        name="request_literature_survey",
        roles="explorer",
        access="write",
        description="[explorer] 委托对外采编员 external_surveyor 检索外部文献/标准定理卡（脱敏查新单）。",
        input_schema=_schema(
            {
                "node_id": {"type": "string"},
                "question_id": {"type": "string"},
                "topic_query": {"type": "string"},
                "reason": {"type": "string"},
            },
            ["node_id", "question_id", "topic_query", "reason"],
        ),
    ),
    _spec(
        name="read_lineage_graph",
        roles=("explorer", "lineage_companion"),
        access="read",
        description="[explorer/lineage_companion] 0% 起全开翻阅本学派谱系树完整拓扑（含在途占坑 active_claim_md、树内融合边、剪枝标记）与全树共享死胡同表（硬锁 family_id 防跨树偷窥）。",
        input_schema=_schema(
            {
                "node_id": {"type": "string"},
                "family_id": {"type": "string", "default": ""},
                "branch_id": {"type": "string", "default": ""},
                "target_node_id": {"type": ["string", "null"], "default": None},
                "view": {"type": "string", "default": "tree"},
            },
            ["node_id"],
        ),
    ),
    _spec(
        name="handback_to_chief",
        roles="explorer",
        access="write",
        description="[explorer] 越界退回权：人类直连本子节点对话时若提出改题/停他枝/结题等跨树或全局诉求，原样退回 gw-chief 收件箱，本节点绝不越权执行。",
        input_schema=_schema(
            {
                "node_id": {"type": "string"},
                "question_id": {"type": "string"},
                "human_request_md": {"type": "string"},
                "reason": {"type": "string"},
            },
            ["node_id", "question_id", "human_request_md", "reason"],
        ),
    ),
    # ========================================================================
    # 3. lineage_companion（5 个专属阶段工具 + 封存参会看板发言工具）
    # ========================================================================
    _spec(
        name="get_companion_context",
        roles="lineage_companion",
        access="read",
        description="[lineage_companion] 获取 PRE_SPAWN / REFLECT_37 / HANDOFF_70 / CRASH_RECOVERY / CONFERENCE_PARTICIPANT 上下文（含树级委任状、同树占坑地图、未消费审稿反馈与按 parent_node_id 精确回溯的父看板）。",
        input_schema=_schema(
            {
                "branch_id": {"type": "string"},
                "node_id": {"type": "string"},
                "mode": {"type": "string"},
            },
            ["branch_id", "node_id", "mode"],
        ),
    ),
    _spec(
        name="save_lineage_briefing",
        roles="lineage_companion",
        access="write",
        concludes_turn=True,
        description="[lineage_companion] 定额滚动重压缩写入五段式行前看板（总长 <= 8000 字），并确认本把铲子在途占坑声明 active_claim_md。",
        input_schema=_schema(
            {
                "branch_id": {"type": "string"},
                "node_id": {"type": "string"},
                "sec1_mechanism": {"type": "string"},
                "sec2_verified_baseline": {"type": "string"},
                "sec3_bottleneck": {"type": "string"},
                "sec4_dead_ends": {"type": "string"},
                "sec5_immediate_will": {"type": "string"},
                "claimed_lead_id": {"type": ["string", "null"], "default": None},
                "active_claim_md": {"type": "string", "default": ""},
            },
            ["branch_id", "node_id", "sec1_mechanism", "sec2_verified_baseline", "sec3_bottleneck", "sec4_dead_ends", "sec5_immediate_will"],
        ),
    ),
    _spec(
        name="record_reflection_and_unlock_pull",
        roles="lineage_companion",
        access="write",
        concludes_turn=True,
        description="[lineage_companion] 记录 <=2 轮(<=500字/轮) 37% 外部专家问诊并当场解锁 first_reflection_unlocked=1（释放本节点进入 TIER_2 跨树查馆权）。",
        input_schema=_schema(
            {
                "node_id": {"type": "string"},
                "selected_categories": {"type": "array", "items": {"type": "string"}},
                "holiday_prompt_id": {"type": ["integer", "null"], "default": None},
                "turns": {"type": "array", "items": {"type": "object"}},
                "verdict_3state": {"type": "string"},
            },
            ["node_id", "selected_categories", "turns", "verdict_3state"],
        ),
    ),
    _spec(
        name="submit_node_handoff",
        roles="lineage_companion",
        access="write",
        needs_workspace_root=True,
        concludes_turn=True,
        description="[lineage_companion] 70% 两步清醒交班独占落库与封存加锁（总长 <=8000 字）：驱动单树杈 CONTINUE / WAIT_FOR_LEMMA / CONCLUDE、写入本树前沿池 proposed_frontier_leads、异步投递 papers/<slug>/ 微型论文胶囊、触发祖先证伪实时预警与口径歧义上浮。",
        input_schema=_schema(
            {
                "node_id": {"type": "string"},
                "branch_id": {"type": "string"},
                "question_id": {"type": "string"},
                "mechanism_summary": {"type": "string"},
                "evidence_grade": {"type": "string"},
                "column_a_facts_md": {"type": "string"},
                "column_b_hypothesis_md": {"type": "string"},
                "will_md": {"type": "string"},
                "obs_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                "dead_ends": {"type": "array", "items": {"type": "object"}, "default": []},
                "candidate_rel_path": {"type": ["string", "null"], "default": None},
                "is_empty_crash": {"type": "boolean", "default": False},
                "tool_pain_point": {"type": ["string", "null"], "default": None},
                "tree_next_action": {"type": "string", "default": "CONTINUE"},
                "proposed_frontier_leads": {
                    "type": ["array", "null"],
                    "default": None,
                    "items": _schema(
                        {
                            "lead_kind": {"type": "string"},
                            "anchor_node_id": {"type": ["string", "null"], "default": None},
                            "secondary_node_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                            "target_review_id": {"type": ["string", "null"], "default": None},
                            "goal_md": {"type": "string"},
                            "priority": {"type": "integer", "default": 100},
                        },
                        ["lead_kind", "goal_md"],
                    ),
                },
                "blocking_gap_formal_statement": {"type": ["string", "null"], "default": None},
                "barrier_proof_md": {"type": ["string", "null"], "default": None},
                "recommended_triage": {"type": ["object", "null"], "default": None},
                "holiday_bet_outcome": {
                    **_schema({"outcome": {"type": "string"}, "note_md": {"type": "string"}}, ["outcome", "note_md"]),
                    "type": ["object", "null"],
                    "default": None,
                },
                "manuscript_submissions": {
                    "type": ["array", "null"],
                    "default": None,
                    "items": _schema(
                        {
                            "title": {"type": "string"},
                            "paper_dir": {"type": ["string", "null"], "default": None},
                            "revises_review_id": {"type": ["string", "null"], "default": None},
                            "abstract_md": {"type": "string", "default": ""},
                            "claim_and_proof_md": {"type": "string", "default": ""},
                            "exact_scope_md": {"type": "string", "default": ""},
                            "bound_obs_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                            "declared_citations": {"type": "array", "items": {"type": "string"}, "default": []},
                            "tags": {"type": "array", "items": {"type": "string"}, "default": []},
                            "non_blocking": {"type": "boolean", "default": True},
                        },
                        ["title"],
                    ),
                },
                "local_lemma_submissions": {"type": ["array", "null"], "items": {"type": "object"}, "default": None},
                "acknowledged_review_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                "ambiguous_spec_alert_md": {"type": "string", "default": ""},
            },
            ["node_id", "branch_id", "question_id", "mechanism_summary", "evidence_grade", "column_a_facts_md", "column_b_hypothesis_md", "will_md", "obs_ids", "dead_ends", "is_empty_crash"],
        ),
    ),
    _spec(
        name="submit_conference_statement",
        roles="lineage_companion",
        access="write",
        concludes_turn=True,
        description="[lineage_companion(封存参会态)] 在脉冲研讨会共享看板提交自由挂帖、点对点跟帖或主持人点名追辩发言（单帖 <=6000 字，已封存节点零档案写权）。",
        input_schema=_schema(
            {
                "conference_id": {"type": "string"},
                "node_id": {"type": "string"},
                "round_no": {"type": "integer"},
                "statement_md": {"type": "string"},
                "speech_act": {"type": "string", "default": "PROPOSE_AND_SELF_AUDIT"},
                "unverified_ideas": {"type": "array", "items": {"type": "string"}, "default": []},
                "target_node_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                "reply_to_post_nos": {"type": "array", "items": {"type": "integer"}, "default": []},
            },
            ["conference_id", "node_id", "round_no", "statement_md"],
        ),
    ),
    # ========================================================================
    # 4. external_surveyor（2 个，唯一联网，物理禁读任何院内成果）
    # ========================================================================
    _spec(
        name="get_survey_requests",
        roles="external_surveyor",
        access="read",
        description="[external_surveyor] 仅返回脱敏外部文献查新请求与已有外藏 [R###] 目录（物理零院内 L3/L2 泄露）。",
        input_schema=_schema({"question_id": {"type": "string", "default": "ALL"}}, ["question_id"]),
    ),
    _spec(
        name="publish_external_literature_card",
        roles="external_surveyor",
        access="write",
        description="[external_surveyor] 发布带诚实阅读深度标注的外藏参考卡 [R###]（CARD_PUBLISHED）或无解诚实结案（UNAVAILABLE_REPORT）。",
        input_schema=_schema(
            {
                "outcome": {"type": "string", "default": "CARD_PUBLISHED"},
                "ref_id": {"type": ["string", "null"], "default": None},
                "question_id": {"type": "string"},
                "title": {"type": ["string", "null"], "default": None},
                "abstract_md": {"type": ["string", "null"], "default": None},
                "exact_preconditions_md": {"type": ["string", "null"], "default": None},
                "formulas_or_operators_md": {"type": ["string", "null"], "default": None},
                "read_depth": {"type": ["string", "null"], "default": None},
                "support_scope": {"type": ["string", "null"], "default": None},
                "source_citation": {"type": ["string", "null"], "default": None},
                "fulfilled_request_ids": {"type": ["array", "null"], "items": {"type": "string"}, "default": None},
                "unavailable_reason_md": {"type": ["string", "null"], "default": None},
            },
            ["question_id"],
        ),
    ),
    # ========================================================================
    # 5. library_chronicler & 院内零外网专题综述（6 个，正式退出研讨会中场）
    # ========================================================================
    _spec(
        name="get_chronicler_snapshot",
        roles="library_chronicler",
        access="read",
        description="[library_chronicler] 零外网只读拉取指定子题或全卷的硬账本、已审 L3 胶囊与 L2 卡片、可用仪器与活跃悬赏缺口。",
        input_schema=_schema(
            {
                "question_id": {"type": "string", "default": "ALL"},
                "conference_id": {"type": ["string", "null"], "default": None},
            },
            ["question_id"],
        ),
    ),
    _spec(
        name="export_stage3_final_delivery",
        roles="library_chronicler",
        access="write",
        needs_workspace_root=True,
        long_running=True,
        concludes_turn=True,
        description="[library_chronicler] 仅基于已审 L3 导出 Stage 3 五件套并将全部入选 L3 不可变胶囊完整汇入 reproduction_suite/verified_capsules/ 冻结锁定，交盲审官一步终核放行。",
        input_schema=_schema(
            {
                "delivery_mode": {"type": "string"},
                "formal_paper_md": {"type": "string"},
                "selected_l3_ids_by_question": {"type": "object"},
                "remaining_gaps_by_question": {"type": "object"},
                "reproduction_candidate_nodes": {"type": "array", "items": {"type": "string"}},
            },
            ["delivery_mode", "formal_paper_md", "selected_l3_ids_by_question", "remaining_gaps_by_question", "reproduction_candidate_nodes"],
        ),
    ),
    _spec(
        name="request_internal_survey",
        roles=("explorer", "lineage_companion", "gw_chief"),
        access="write",
        description="[explorer(37%+)/lineage_companion(TIER_2)/gw_chief] 异步请求零外网院内专题文献综述，每节点最多两次。",
        input_schema=_schema(
            {
                "question_id": {"type": "string"},
                "query_md": {"type": "string"},
                "focus_scope": {"type": "string", "default": "QUESTION_ONLY"},
                "node_id": {"type": ["string", "null"], "default": None},
            },
            ["question_id", "query_md"],
        ),
    ),
    _spec(
        name="get_internal_survey_report",
        roles=("explorer", "lineage_companion", "gw_chief"),
        access="read",
        description="[explorer(37%+)/lineage_companion(TIER_2)/gw_chief] 读取院内专题综述报告及引用，或列出已结案目录。",
        input_schema=_schema(
            {
                "survey_req_id": {"type": "string", "default": ""},
                "question_id": {"type": "string", "default": "ALL"},
            },
            [],
        ),
    ),
    _spec(
        name="get_internal_survey_task",
        roles="library_chronicler",
        access="read",
        description="[library_chronicler] 读取专题原始查询、全馆目录与胶囊索引、排雷雷达与有效观测摘要。",
        input_schema=_schema({"survey_req_id": {"type": "string"}}, ["survey_req_id"]),
    ),
    _spec(
        name="publish_internal_survey_report",
        roles="library_chronicler",
        access="write",
        concludes_turn=True,
        description="[library_chronicler] 发布 200–16000 字客观院内专题综述（核验全部引用编号实存且至少有效引用 1 条）并通知请求方。",
        input_schema=_schema(
            {
                "survey_req_id": {"type": "string"},
                "report_md": {"type": "string"},
                "cited_entry_ids": {"type": "array", "items": {"type": "string"}},
                "cited_obs_ids": {"type": "array", "items": {"type": "string"}, "default": []},
            },
            ["survey_req_id", "report_md", "cited_entry_ids"],
        ),
    ),
    # ========================================================================
    # 6. conference_chair（3 个，零外网零写码，具备免 node_id 全馆查卷权）
    # ========================================================================
    _spec(
        name="get_conference_dossier",
        roles="conference_chair",
        access="read",
        description="[conference_chair] 只读拉取《子题原始完成判据对照卡》《方法树全景矩阵与槽位账本》《实质增量与饱和信号灯》、完整共享看板帖流与历史公报。",
        input_schema=_schema({"conference_id": {"type": "string"}}, ["conference_id"]),
    ),
    _spec(
        name="moderate_conference_round",
        roles="conference_chair",
        access="write",
        concludes_turn=True,
        description="[conference_chair] 在 CHAIR_MODERATION 阶段巡检看板与查卷后决策：CONTINUE_DEBATE 定向点名 1–3 名参会末端追辩（<=3 轮），或 CONVERGE_TO_COMMUNIQUE 收敛并汇总要点直入 ADJUDICATING。",
        input_schema=_schema(
            {
                "conference_id": {"type": "string"},
                "decision": {"type": "string"},
                "target_node_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                "focus_md": {"type": "string", "default": ""},
                "minutes_md": {"type": "string", "default": ""},
            },
            ["conference_id", "decision"],
        ),
    ),
    _spec(
        name="submit_conference_verdict",
        roles="conference_chair",
        access="write",
        needs_workspace_root=True,
        concludes_turn=True,
        description="[conference_chair] 在 ADJUDICATING 签发无硬字数限制的三段式《研讨会公报》（公开战局正文 + 树战略委任状/末端排雷 + 8 类宏观动作），过四道 Pre-flight 干跑门禁后按自主档位审批或直落。",
        input_schema=_schema(
            {
                "conference_id": {"type": "string"},
                "actions": {"type": "array", "items": {"type": "object"}},
                "rationale_md": {"type": "string"},
                "communique_public_md": {"type": "string", "default": ""},
                "tree_mandates": {"type": "object", "default": {}},
                "node_takeaways": {"type": "object", "default": {}},
                "ambiguous_spec_alert_md": {"type": "string", "default": ""},
            },
            ["conference_id", "actions", "rationale_md"],
        ),
    ),
    # ========================================================================
    # 7. library_verifier（5 个，双区空白沙箱实跑，Stage 2 解锁查卷）
    # ========================================================================
    _spec(
        name="get_blind_manuscript",
        roles="library_verifier",
        access="read",
        needs_workspace_root=True,
        description="[library_verifier] Stage 1 盲态拉取并挂载双区空白盲审沙箱（只读 submission/ 含论文胶囊、脱敏引用前提、只读公开仪器与组合子篇胶囊 + 可写 reviewer_scratch/）。",
        input_schema=_schema({"review_id": {"type": "string"}}, ["review_id"]),
    ),
    _spec(
        name="submit_stage1_blind_ledger",
        roles="library_verifier",
        access="write",
        concludes_turn=True,
        description="[library_verifier] 永久锁定 Stage 1 证据账本，支持 PASS / PARTIAL_PASS / REVISE / REFUTED，并可同事务签发 EXPLOIT 工单与口径歧义上浮告警。",
        input_schema=_schema(
            {
                "review_id": {"type": "string"},
                "question_id": {"type": "string"},
                "ledger_items": {"type": "array", "items": {"type": "object"}},
                "stage1_verdict": {"type": "string"},
                "rigor_score": {"type": "integer"},
                "revision_or_refutation_reason": {"type": ["string", "null"], "default": None},
                "exact_refuted_scope_md": {"type": ["string", "null"], "default": None},
                "exploit_ticket_payload": {"type": ["object", "null"], "default": None},
                "ambiguous_spec_alert_md": {"type": "string", "default": ""},
            },
            ["review_id", "question_id", "ledger_items", "stage1_verdict", "rigor_score"],
        ),
    ),
    _spec(
        name="get_unblinded_manuscript_and_peers",
        roles="library_verifier",
        access="read",
        needs_workspace_root=True,
        description="[library_verifier] Stage 2 解盲横审（附带本题全部 OPEN 悬赏缺口列表与生效口径），或 Stage 3 冻结包终核 (STAGE3_FINAL_AUDIT:<delivery_id>)。",
        input_schema=_schema({"review_id": {"type": "string"}}, ["review_id"]),
    ),
    _spec(
        name="submit_stage2_unblind_verdict",
        roles="library_verifier",
        access="write",
        needs_workspace_root=True,
        concludes_turn=True,
        description="[library_verifier] Stage 2 通用终判（固化不可变 L3 论文胶囊、退修链 3 次超限入 L2、COMPOSITE_FULL_GOAL 判 REVISE 写胶水缺口）及 Stage 3 不可变冻结目录一步核签结项。",
        input_schema=_schema(
            {
                "review_id": {"type": "string"},
                "final_verdict": {"type": "string"},
                "l3_entry_kind": {"type": ["string", "null"], "default": None},
                "goal_coverage": {"type": ["string", "null"], "default": None},
                "publish_tier": {"type": ["string", "null"], "default": None},
                "is_equivalent_reduction": {"type": "boolean", "default": False},
                "title": {"type": "string", "default": ""},
                "abstract_md": {"type": "string", "default": ""},
                "exact_verified_scope_md": {"type": ["string", "null"], "default": None},
                "exact_refuted_scope_md": {"type": ["string", "null"], "default": None},
                "narrowed_l2_title": {"type": ["string", "null"], "default": None},
                "revision_requests": {"type": ["array", "null"], "items": {"type": "string"}, "default": None},
                "cross_draft_comparison_notes": {"type": "string", "default": ""},
                "fulfilled_gap_ids": {"type": ["array", "null"], "items": {"type": "string"}, "default": None},
                "exploit_ticket_payload": {"type": ["object", "null"], "default": None},
                "edge_type_overrides": {"type": ["object", "null"], "default": None},
                "novelty_score": {"type": ["integer", "null"], "default": None},
                "significance_score": {"type": ["integer", "null"], "default": None},
                "reviewer_comment_md": {"type": "string", "default": ""},
                "tags": {"type": "array", "items": {"type": "string"}, "default": []},
                "confirmed_citations": {"type": "array", "items": {"type": "string"}, "default": []},
                "ambiguous_spec_alert_md": {"type": "string", "default": ""},
            },
            ["review_id", "final_verdict"],
        ),
    ),
    _spec(
        name="propose_salvaged_lemma",
        roles="library_verifier",
        access="write",
        description="[library_verifier] 沉船遗产打捞：对从未送审而被归档/已闭节点提取自包含局部引理建独立盲审单（自动继承源码快照且 non_blocking=1）。",
        input_schema=_schema(
            {
                "source_node_id": {"type": "string"},
                "question_id": {"type": "string"},
                "title": {"type": "string"},
                "abstract_md": {"type": "string"},
                "column_a_self_contained_proof_md": {"type": "string"},
                "column_b_scope_notes_md": {"type": "string"},
                "bound_obs_ids": {"type": "array", "items": {"type": "string"}, "default": []},
            },
            ["source_node_id", "question_id", "title", "abstract_md", "column_a_self_contained_proof_md", "column_b_scope_notes_md", "bound_obs_ids"],
        ),
    ),
    # ========================================================================
    # 8. 全院共享报修（1 个）+ works_engineer（6 个）
    # ========================================================================
    _spec(
        name="submit_works_ticket",
        roles=(
            "explorer",
            "lineage_companion",
            "library_verifier",
            "conference_chair",
            "library_chronicler",
            "external_surveyor",
        ),
        access="write",
        description="[全院共享] 向科研仪器科（工造司）报修仪器缺陷或提出公共工具需求（内置同键 OPEN 幂等合并、单会话限 2 单与全院队列防洪阀）。",
        input_schema=_schema(
            {
                "question_id": {"type": "string", "default": "ALL"},
                "ticket_type": {"type": "string", "enum": ["INSTRUMENT_ERROR", "PAIN_POINT", "DUPLICATE_TOOL", "EXPLOIT", "DISCRIMINATOR"]},
                "description": {"type": "string"},
                "instrument_id": {"type": ["string", "null"], "default": None},
            },
            ["question_id", "ticket_type", "description"],
        ),
    ),
    _spec(
        name="get_works_engineering_queue",
        roles="works_engineer",
        access="read",
        description="[works_engineer] 纯只读 (<50ms) 返回仪器清单、熔断状态、故障/痛点/反作弊/鉴别工单与 pending_revalidation 队列。",
        input_schema=_schema({"question_id": {"type": "string", "default": "ALL"}}, ["question_id"]),
    ),
    _spec(
        name="register_question_instrument",
        roles="works_engineer",
        access="write",
        needs_workspace_root=True,
        long_running=True,
        description='[works_engineer] 注册新科研仪器（PROBE/ENV 可传 null 免校准集；VERDICT 须提供校准集 JSON 数组：[{"case_id":"c1","artifact_rel_path":"...","spec":{},"expected_status":"OK","expected_verdict":"PASS"}]）。',
        input_schema=_schema(
            {
                "question_id": {"type": "string"},
                "instrument_id": {"type": "string"},
                "instrument_role": {"type": "string"},
                "instrument_rel_path": {"type": "string"},
                "calibration_suite_rel_path": {"type": ["string", "null"], "default": None},
                "artifact_schema": {"type": "string", "default": "python_run"},
                "plugin_protocol_version": {"type": "string", "default": "v3"},
                "default_spec": {"type": ["object", "null"], "default": None},
            },
            ["question_id", "instrument_id", "instrument_role", "instrument_rel_path", "artifact_schema", "plugin_protocol_version"],
        ),
    ),
    _spec(
        name="upgrade_instrument_with_calibration",
        roles="works_engineer",
        access="write",
        needs_workspace_root=True,
        long_running=True,
        description="[works_engineer] 校准集 100% 通过即升版仪器，仅将本仪器旧观测入待重评队列（零误杀他题）。",
        input_schema=_schema(
            {
                "question_id": {"type": "string"},
                "instrument_id": {"type": "string"},
                "new_instrument_rel_path": {"type": "string"},
                "calibration_suite_rel_path": {"type": "string"},
                "artifact_schema": {"type": ["string", "null"], "default": None},
                "default_spec": {"type": ["object", "null"], "default": None},
                "resolved_ticket_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                "upgrade_summary_md": {"type": "string", "default": ""},
            },
            ["question_id", "instrument_id", "new_instrument_rel_path", "calibration_suite_rel_path"],
        ),
    ),
    _spec(
        name="recompute_stage_b_only",
        roles="works_engineer",
        access="write",
        needs_workspace_root=True,
        long_running=True,
        description="[works_engineer] 读持久化 Stage A 产物按新版仪器诚实重评（保留旧收据，缺字段标 INCOMPATIBLE）。",
        input_schema=_schema({"obs_id": {"type": "string"}, "question_id": {"type": "string"}}, ["obs_id", "question_id"]),
    ),
    _spec(
        name="update_skill_ledger",
        roles="works_engineer",
        access="write",
        needs_workspace_root=True,
        description="[works_engineer] No-File 校验后向工作区隔离 SKILL_LEDGER.json 登记共享工具/探针。",
        input_schema=_schema(
            {
                "skill_id": {"type": "string"},
                "applicable_scope": {"type": "string"},
                "version": {"type": "integer"},
                "raw_success_count": {"type": "integer"},
                "raw_failure_count": {"type": "integer"},
                "verified_artifact_rel_path": {"type": "string"},
                "rollback_pointer": {"type": "string"},
            },
            ["skill_id", "applicable_scope", "version", "raw_success_count", "raw_failure_count", "verified_artifact_rel_path", "rollback_pointer"],
        ),
    ),
    _spec(
        name="resolve_works_ticket",
        roles="works_engineer",
        access="write",
        description="[works_engineer] 显式结案工造司工单（RESOLVED / WONTFIX / DUPLICATE）。",
        input_schema=_schema(
            {"ticket_id": {"type": "string"}, "resolution": {"type": "string"}, "resolution_note": {"type": "string"}},
            ["ticket_id", "resolution", "resolution_note"],
        ),
    ),
)

TOOL_SPECS: tuple[dict[str, Any], ...] = tuple(
    {
        **raw,
        "inputSchema": enriched["inputSchema"],
    }
    for raw, enriched in zip(
        _RAW_TOOL_SPECS,
        enrich_tool_definitions(
            [{"name": s["name"], "description": s["description"], "inputSchema": s["inputSchema"]} for s in _RAW_TOOL_SPECS]
        ),
        strict=True,
    )
)

TOOL_SPEC_BY_NAME: dict[str, dict[str, Any]] = {s["name"]: s for s in TOOL_SPECS}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {"name": s["name"], "description": s["description"], "inputSchema": deepcopy(s["inputSchema"])}
    for s in TOOL_SPECS
]

ALLOWED_TOOLS_BY_ROLE: dict[str, frozenset[str]] = {
    role: frozenset(s["name"] for s in TOOL_SPECS if role in s["roles"])
    for role in CANONICAL_ROLES
}

ROLE_TOOL_ORDER: dict[str, tuple[str, ...]] = {
    role: tuple(s["name"] for s in TOOL_SPECS if role in s["roles"])
    for role in CANONICAL_ROLES
}

ALL_TOOL_NAMES: frozenset[str] = frozenset(s["name"] for s in TOOL_SPECS)
ALL_31_TOOL_NAMES: frozenset[str] = ALL_TOOL_NAMES

READONLY_BLOCKED_MCP_TOOLS: frozenset[str] = frozenset(
    s["name"] for s in TOOL_SPECS if s["access"] == "write"
)
LONG_RUNNING_MCP_TOOLS: frozenset[str] = frozenset(
    s["name"] for s in TOOL_SPECS if s["long_running"]
)
TURN_CONCLUDING_TOOLS: frozenset[str] = frozenset(
    s["name"] for s in TOOL_SPECS if s["concludes_turn"]
)


def export_contracts_snapshot() -> dict[str, Any]:
    """导出机器可读的单源契约快照，供 Node 插件握手校验与静态架构门禁使用。"""
    return {
        "schema_version": CONTRACTS_SCHEMA_VERSION,
        "tool_count": len(TOOL_SPECS),
        "canonical_roles": list(CANONICAL_ROLES),
        "role_mcp_tools": {role: list(ROLE_TOOL_ORDER[role]) for role in CANONICAL_ROLES},
        "readonly_blocked_mcp_tools": sorted(READONLY_BLOCKED_MCP_TOOLS),
        "long_running_mcp_tools": sorted(LONG_RUNNING_MCP_TOOLS),
        "turn_concluding_tools": sorted(TURN_CONCLUDING_TOOLS),
        "error_codes": list(ERROR_CODES),
    }
