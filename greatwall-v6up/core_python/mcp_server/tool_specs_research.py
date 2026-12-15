"""GreatWall Agent v0.4 科研前线与盲审窄工具契约（explorer / lineage_companion / library_verifier）。"""

from __future__ import annotations

from typing import Any

from .db.enums import (
    ALLOWED_DEAD_END_CATEGORIES,
    ALLOWED_EVIDENCE_GRADES,
    ALLOWED_HOLIDAY_OUTCOMES,
    ALLOWED_LEAD_KINDS,
    ALLOWED_TREE_NEXT_ACTIONS,
    ALLOWED_VERDICT_3STATE,
)
from .tool_specs_common import _schema, _spec

RESEARCH_TOOL_SPECS: tuple[dict[str, Any], ...] = (
    # ========================================================================
    # 1. explorer & 共享 Pull 工具（8 个）
    # ========================================================================
    _spec(
        name="run_isolated_eval",
        roles="explorer",
        access="write",
        needs_workspace_root=True,
        long_running=True,
        description="调用隔离科研仪器：probe 快速调试（不记正式观测）；official/heavy 签发正式观测 [Obs-###]（heavy 异步幂等取回）；调用前可先查 INST:<id> 手册。",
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
        description="62% 夜科学休假第二回合解锁：记录一条灵感来源、可检验猜想与最小检验思路。",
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
        name="get_library_overview",
        roles=("explorer", "lineage_companion", "conference_chair", "library_verifier"),
        access="read",
        description="拉取全院图书馆轻索引目录：0–37% 返回子题目标、活跃仪器与外藏 [R###]；37%+/参会/盲审返回在役 CORE L3、L2 反例、开放悬赏与专题综述索引；支持按 scope、offset 与 filter_text 翻页筛选（Stage 2 自动脱敏）。",
        input_schema=_schema(
            {
                "question_id": {"type": "string"},
                "node_id": {"type": "string", "default": ""},
                "review_id": {"type": "string", "default": ""},
                "conference_id": {"type": "string", "default": ""},
                "scope": {"type": "string", "default": "ALL"},
                "include_superseded": {"type": "boolean", "default": False},
                "filter_text": {"type": "string", "default": ""},
                "offset": {"type": "integer", "default": 0},
                "limit": {"type": "integer", "default": 12},
            },
            ["question_id"],
        ),
    ),
    _spec(
        name="get_library_entry",
        roles=("explorer", "lineage_companion", "conference_chair", "library_verifier"),
        access="read",
        needs_workspace_root=True,
        description="按编号拉取 L3-### / L2-### / R### / SURVEY-### 或 INST:<id>（附 1-hop 关联索引）：有工作区/沙箱的角色会独立拷贝至本地 .greatwall_library/<ID>/（远端不可变），无沙箱角色（如 Stage 1 审稿）返回分页纯文本。",
        input_schema=_schema(
            {
                "entry_id": {"type": "string"},
                "node_id": {"type": "string", "default": ""},
                "review_id": {"type": "string", "default": ""},
                "conference_id": {"type": "string", "default": ""},
                "body_offset": {"type": "integer", "default": 0},
                "body_limit": {"type": "integer", "default": 24000},
            },
            ["entry_id"],
        ),
    ),
    _spec(
        name="request_literature_survey",
        roles=("explorer", "lineage_companion", "conference_chair"),
        access="write",
        description="提交脱敏外部学术查新请求，或传 deepen_ref_id 深化指定 [R###] 卡片（勿夹带院内节点或分支编号）。",
        input_schema=_schema(
            {
                "question_id": {"type": "string"},
                "topic_query": {"type": "string"},
                "reason": {"type": "string"},
                "node_id": {"type": "string", "default": ""},
                "deepen_ref_id": {"type": ["string", "null"], "default": None},
            },
            ["question_id", "topic_query", "reason"],
        ),
    ),
    _spec(
        name="request_topic_survey",
        roles=("explorer", "lineage_companion", "conference_chair", "gw_chief"),
        access="write",
        description="按需委托知识测绘官围绕指定科学子问题撰写一篇独立专题综述 [SURVEY-###]。",
        input_schema=_schema(
            {
                "question_id": {"type": "string"},
                "topic_slug": {"type": "string"},
                "focus_md": {"type": "string"},
                "seed_entry_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                "node_id": {"type": "string", "default": ""},
            },
            ["question_id", "topic_slug", "focus_md"],
        ),
    ),
    _spec(
        name="pull_lineage",
        roles=("explorer", "lineage_companion", "conference_chair"),
        access="read",
        needs_workspace_root=True,
        description="浏览或检出学派演化树资产：tree（树图、OPEN 线索与待决夜科学）| readme（单节点微仓库主页）| filter（按机制关键词筛选）| checkout（独立拷贝节点微仓库至本地 .greatwall_donors/<nid>/，远端不可变）。",
        input_schema=_schema(
            {
                "node_id": {"type": "string", "default": ""},
                "conference_id": {"type": "string", "default": ""},
                "mode": {"type": "string", "default": "tree"},
                "family_id": {"type": "string", "default": ""},
                "target_node_id": {"type": ["string", "null"], "default": None},
                "topic": {"type": "string", "default": ""},
                "rel_paths": {"type": "array", "items": {"type": "string"}, "default": []},
                "limit": {"type": "integer", "default": 20},
            },
            [],
        ),
    ),
    _spec(
        name="handback_to_chief",
        roles="explorer",
        access="write",
        description="当人类在当前节点窗口提出跨学派或全局调度诉求时，原样转交 gw_chief 处理。",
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
    # 2. lineage_companion（4 个核心阶段工具：开局定调、37%反思、85%交班封存，老版伴随参会已物理退役）
    # ========================================================================
    _spec(
        name="get_companion_context",
        roles="lineage_companion",
        access="read",
        description="按阶段获取伴随导师结构化上下文（PRE_SPAWN / REFLECT_37 / HANDOFF_SEAL / CRASH_RECOVERY，封存阶段附工作区增量清单 worktree_inventory）。",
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
        name="save_spawn_guidance",
        roles="lineage_companion",
        access="write",
        concludes_turn=True,
        description="保存本节点开局笔记（focus_guidance_md，建议 <=600 字）与同树兄弟防撞车声明（active_claim_md）。",
        input_schema=_schema(
            {
                "branch_id": {"type": "string"},
                "node_id": {"type": "string"},
                "focus_guidance_md": {"type": "string"},
                "active_claim_md": {"type": "string", "default": ""},
                "claimed_lead_id": {"type": ["string", "null"], "default": None},
            },
            ["branch_id", "node_id", "focus_guidance_md"],
        ),
    ),
    _spec(
        name="record_reflection_and_unlock_pull",
        roles="lineage_companion",
        access="write",
        concludes_turn=True,
        description="记录 37% 反思对话与诊断纪要，并解锁探索者对全院图书馆的查阅权限（抽中的 2 个反思维度由内核自动绑定）。",
        input_schema=_schema(
            {
                "node_id": {"type": "string"},
                "selected_categories": {"type": "array", "items": {"type": "string"}, "default": []},
                "turns": {"type": "array", "items": {"type": "object"}},
                "verdict_3state": {
                    "type": "string",
                    "enum": sorted(ALLOWED_VERDICT_3STATE),
                },
                "diagnosis_summary_md": {"type": "string", "default": ""},
            },
            ["node_id", "turns", "verdict_3state"],
        ),
    ),
    _spec(
        name="submit_node_handoff",
        roles="lineage_companion",
        access="write",
        needs_workspace_root=True,
        concludes_turn=True,
        description="85% 封存节点微仓库：核定 curated_packages 入库清单、撰写 about_md/topics/readme_md、登记死胡同边界、按需提交 0–2 条下一代前沿线索与异步送审稿件。",
        input_schema=_schema(
            {
                "node_id": {"type": "string"},
                "branch_id": {"type": "string"},
                "question_id": {"type": "string"},
                "about_md": {"type": "string"},
                "topics": {"type": "array", "items": {"type": "string"}},
                "readme_md": {"type": "string"},
                "evidence_grade": {
                    "type": "string",
                    "enum": sorted(ALLOWED_EVIDENCE_GRADES),
                },
                "obs_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                "dead_ends": {
                    "type": "array",
                    "default": [],
                    "items": _schema(
                        {
                            "category": {
                                "type": "string",
                                "enum": sorted(ALLOWED_DEAD_END_CATEGORIES),
                            },
                            "scope_condition_md": {"type": "string"},
                            "failure_mechanism_md": {"type": "string"},
                            "topics": {"type": "array", "items": {"type": "string"}, "default": []},
                            "bound_obs_id": {"type": ["string", "null"], "default": None},
                            "invalidates_ancestor_node_id": {"type": ["string", "null"], "default": None},
                        },
                        ["category", "scope_condition_md", "failure_mechanism_md"],
                    ),
                },
                "curated_packages": {"type": ["array", "null"], "items": {"type": "string"}, "default": None},
                "candidate_rel_path": {"type": ["string", "null"], "default": None},
                "is_empty_crash": {"type": "boolean", "default": False},
                "tool_pain_point": {"type": ["string", "null"], "default": None},
                "tree_next_action": {
                    "type": "string",
                    "enum": sorted(ALLOWED_TREE_NEXT_ACTIONS),
                    "default": "CONTINUE",
                },
                "proposed_frontier_leads": {
                    "type": ["array", "null"],
                    "default": None,
                    "items": _schema(
                        {
                            "lead_kind": {
                                "type": "string",
                                "enum": sorted(ALLOWED_LEAD_KINDS),
                            },
                            "anchor_node_id": {"type": ["string", "null"], "default": None},
                            "secondary_node_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                            "target_review_id": {"type": ["string", "null"], "default": None},
                            "clean_slate": {"type": "boolean", "default": False},
                            "goal_md": {"type": "string"},
                            "priority": {"type": "integer", "default": 50},
                        },
                        ["lead_kind", "goal_md"],
                    ),
                },
                "blocking_gap_formal_statement": {"type": ["string", "null"], "default": None},
                "open_problem_ideas": {
                    "type": "array",
                    "default": [],
                    "items": _schema(
                        {
                            "statement_md": {"type": "string"},
                            "verification_hint_md": {"type": "string", "default": ""},
                        },
                        ["statement_md"],
                    ),
                },
                "barrier_proof_md": {"type": ["string", "null"], "default": None},
                "holiday_bet_outcome": {
                    **_schema(
                        {
                            "outcome": {
                                "type": "string",
                                "enum": sorted(ALLOWED_HOLIDAY_OUTCOMES),
                            },
                            "note_md": {"type": "string"},
                        },
                        ["outcome", "note_md"],
                    ),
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
                            "supersedes_entry_ids": {"type": "array", "items": {"type": "string"}, "default": []},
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
                "acknowledged_review_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                "ambiguous_spec_alert_md": {"type": "string", "default": ""},
            },
            ["node_id", "branch_id", "question_id", "about_md", "topics", "readme_md", "evidence_grade", "obs_ids", "dead_ends", "is_empty_crash"],
        ),
    ),
    _spec(
        name="submit_conference_statement",
        roles=("explorer", "conference_chair"),
        access="write",
        concludes_turn=True,
        description="在学术海报会或独立算力建议环节提交本轮发言（POSTER / VISIT_NOTE / CHECKOUT / PORTFOLIO_ADVICE）。",
        input_schema=_schema(
            {
                "conference_id": {"type": "string"},
                "node_id": {"type": "string"},
                "round_no": {"type": "integer"},
                "statement_md": {"type": "string"},
                "speech_act": {
                    "type": "string",
                    "description": "发言类型：海报集市三拍填 POSTER | VISIT_NOTE | CHECKOUT；三席制衡算力建议填 PORTFOLIO_ADVICE（兼容旧版 PROPOSE_AND_SELF_AUDIT | CRITIQUE_SEAM | WARN_STREETLIGHT | ENDORSE_AND_OFFER | CONFIRM_TAKEAWAY）",
                },
                "unverified_ideas": {"type": "array", "items": {"type": "string"}, "default": []},
                "target_node_ids": {"type": "array", "items": {"type": "string"}, "default": []},
                "reply_to_post_nos": {"type": "array", "items": {"type": "integer"}, "default": []},
                "ready_to_converge": {"type": "boolean", "default": False},
            },
            ["conference_id", "node_id", "round_no", "statement_md"],
        ),
    ),
    # ========================================================================
    # 3. library_verifier（4 个：Stage 1 编辑部价值横评 + Stage 2 盲化定向红队验真）
    # ========================================================================
    _spec(
        name="get_triage_manuscript_and_peers",
        roles="library_verifier",
        access="read",
        description="Stage 1 盲审只读分页拉取：返回待审稿件正文切片、原题目标及同题在役 CORE L3 / L2 / 开放悬赏目录索引。",
        input_schema=_schema(
            {
                "review_id": {"type": "string"},
                "paper_offset": {"type": "integer", "default": 0},
                "paper_limit": {"type": "integer", "default": 16000},
            },
            ["review_id"],
        ),
    ),
    _spec(
        name="submit_stage1_triage_decision",
        roles="library_verifier",
        access="write",
        concludes_turn=True,
        description="提交 Stage 1 价值初筛裁决并结束会话：PASS_TO_VERIFY 锁定档位、N/S 分数与 1–3 条待验主张进入 Stage 2 沙箱；REJECT_DUPLICATE / REJECT_LOW_VALUE 直接结案。",
        input_schema=_schema(
            {
                "review_id": {"type": "string"},
                "question_id": {"type": "string"},
                "triage_verdict": {"type": "string"},
                "novelty_score": {"type": "integer"},
                "significance_score": {"type": "integer"},
                "candidate_tier": {"type": "string", "default": ""},
                "claims_to_verify": {
                    "type": ["array", "null"],
                    "default": None,
                    "items": _schema(
                        {
                            "claim_id": {"type": "string", "default": ""},
                            "statement_md": {"type": "string"},
                            "falsification_check_md": {"type": "string", "default": ""},
                        },
                        ["statement_md"],
                    ),
                },
                "triage_rationale_md": {"type": "string"},
                "duplicate_of_entry_id": {"type": ["string", "null"], "default": None},
                "confirmed_supersedes_ids": {"type": ["array", "null"], "items": {"type": "string"}, "default": None},
                "fulfilled_gap_ids": {"type": ["array", "null"], "items": {"type": "string"}, "default": None},
                "delivery_notes_md": {"type": "string", "default": ""},
                "ambiguous_spec_alert_md": {"type": "string", "default": ""},
            },
            ["review_id", "question_id", "triage_verdict", "novelty_score", "significance_score", "triage_rationale_md"],
        ),
    ),
    _spec(
        name="get_blind_verify_sandbox",
        roles="library_verifier",
        access="read",
        needs_workspace_root=True,
        description="拉取 Stage 2 双盲沙箱信息（或 Stage 3 终稿冻结包）：物理隐去作者、学派与 Stage 1 评分分档，挂载匿名手稿、待验主张、增量 Diff 与观测快照。",
        input_schema=_schema({"review_id": {"type": "string"}}, ["review_id"]),
    ),
    _spec(
        name="submit_stage2_verify_verdict",
        roles="library_verifier",
        access="write",
        needs_workspace_root=True,
        concludes_turn=True,
        description="提交 Stage 2 实证终裁（VERIFIED_FULL | VERIFIED_NARROWED | NEEDS_CRITICAL_FIX | REFUTED）或 Stage 3 终签，并自动入库 L3/L2 或触发 FIX/SALVAGE 退修。",
        input_schema=_schema(
            {
                "review_id": {"type": "string"},
                "question_id": {"type": "string", "default": ""},
                "verify_verdict": {"type": "string"},
                "ledger_items": {
                    "type": ["array", "null"], "default": None,
                    "description": "按待验编号逐项记录。VERIFIED_FULL 必须覆盖全部主张且逐项 is_verified=true。",
                    "items": {"type": "object", "properties": {
                        "claim_id": {"type": "string"}, "claim": {"type": "string"},
                        "evidence_location_and_quote": {"type": "string"},
                        "sandbox_check_cmd_or_note": {"type": "string"}, "is_verified": {"type": "boolean"},
                    }, "required": ["claim", "evidence_location_and_quote"]},
                },
                "rigor_score": {"type": ["integer", "null"], "default": None},
                "l3_entry_kind": {"type": ["string", "null"], "default": None},
                "goal_coverage": {"type": ["string", "null"], "default": None},
                "updates_baseline": {"type": "boolean", "default": False},
                "is_equivalent_reduction": {"type": "boolean", "default": False},
                "narrowed_scope_still_substantive": {"type": "boolean", "default": True},
                "record_refuted_scope_to_l2": {"type": "boolean", "default": False},
                "title": {"type": "string", "default": ""},
                "abstract_md": {"type": "string", "default": ""},
                "exact_verified_scope_md": {"type": ["string", "null"], "default": None},
                "exact_refuted_scope_md": {"type": ["string", "null"], "default": None},
                "narrowed_l2_title": {"type": ["string", "null"], "default": None},
                "revision_requests": {"type": ["array", "null"], "items": {"type": "string"}, "default": None},
                "salvage_target_md": {"type": "string", "default": ""},
                "salvage_assessment_md": {"type": "string", "default": ""},
                "reviewer_comment_md": {"type": "string", "default": ""},
                "tags": {"type": "array", "items": {"type": "string"}, "default": []},
                "confirmed_citations": {"type": "array", "items": {"type": "string"}, "default": []},
                "edge_type_overrides": {"type": ["object", "null"], "default": None},
                "exploit_ticket_payload": {"type": ["object", "null"], "default": None},
                "ambiguous_spec_alert_md": {"type": "string", "default": ""},
            },
            ["review_id", "verify_verdict"],
        ),
    ),
)
