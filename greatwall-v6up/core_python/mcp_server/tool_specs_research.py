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
        description="[explorer] 统一三档仪器隔离调用：probe（诊断不记 Obs）/ official（正式凭证）/ heavy（冻结快照异步幂等取回）；可调 get_library_entry('INST:<id>') 查阅仪器手册。",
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
        description="[explorer] 62% 夜科学只读漫游唯一写入入口，登记可证伪非线性构想并恢复实验。",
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
        description="[全院统一类 GitHub 轻索引入口] 自动维护的超轻馆藏目录（<12KB，绝不倾倒综述正文）：0–37% 无报错返回判据、活跃工具名录与外藏 [R###]；37%+/参会/审稿返回完整三书架与多篇专题综述 [SURVEY-###] 索引；支持按 scope 翻页、展开 SUPERSEDED 与中英公式多词 filter_text 筛选；Stage 2 审稿调用时物理剥离作者/学派血统。",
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
        description="[馆藏单点 Pull / 全院统一工作区 Clone 视图] 按编号拉取 L3-### / L2-### / R### / SURVEY-### 或 'INST:<instrument_id>'，原生附带 1-hop related_entries：探索者与配对伴随独立拷贝至 .greatwall_library/<ID>/（本地可写，远端不可变）；研讨会主席与参会伴随统一落盘只读副本至各自只读工作区 .greatwall_library/<ID>/ 用原生 read/glob/grep 检阅；Stage 2 盲审落盘双盲脱敏只读副本；仅无沙箱角色（如 Stage 1 初筛）返无损分页纯文本视图。",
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
        description="[explorer/lineage_companion/conference_chair] 提交脱敏外部学术查新单或深化指定 [R###] 卡（deepen_ref_id），严禁夹带院内节点或分支私有标识。",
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
        description="[explorer(37%+)/lineage_companion/conference_chair/gw_chief] 路径 A 按需发起一篇针对特定科学子领域的异步专题综述请求，完成后生成独立 [SURVEY-###] 并自动浮现于图书馆轻索引。",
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
        description="[explorer/lineage_companion/conference_chair] 两层干净学派演化树 Pull：mode='tree'（<10KB 多叉演化树图+硬徽章+Packages+完整 OPEN 工单池<=20条+本树待决夜科学假说）| 'readme'（单节点微仓库干净主页）| 'filter'（按机制 topic 跨分叉筛选）| 'checkout'（探索者与配对伴随拷贝至本工作树 .greatwall_donors/<nid>/ 可写；参会伴随与研讨会主席享全院跨树只读视野，checkout 落盘只读副本至各自工作区 .greatwall_donors/<nid>/ 并用原生 read/glob/grep 核真，远端原件物理不可变）。",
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
        description="[explorer] 越界转办：人类直连本子节点对话提出跨树或全局调度诉求时，原样转交 gw-chief 统筹。",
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
        description="[lineage_companion] 按阶段获取紧凑隔离视图（PRE_SPAWN / REFLECT_37 / HANDOFF_SEAL 含类 git status 分层工作台清单 worktree_inventory / CRASH_RECOVERY）。",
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
        description="[lineage_companion] 开局战略聚焦寄语（focus_guidance_md <=600 字：聚焦核心科学问题、立树机制基因与正交思想边界，绝不堆砌流水账），公示在途探索声明。",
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
        description="[lineage_companion] 在完成真实外部专家视角苏格拉底问答后记录反思诊断结论，解锁 37%+ 跨树馆藏（本节点固定抽中的 2 个反思维度由内核自动固化绑定）。",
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
        description="[lineage_companion] 85% HANDOFF_SEAL 节点微仓库自主 Push 封存：先审阅内置类 git status 清单 worktree_inventory（按需定向 glob/read，禁根目录 glob('**/*')），通过 curated_packages 自主核定入库清单，落盘唯一 README.md、登记死胡同、按实填报 0..2 条 proposed_frontier_leads（无高价值方向直接传 [] 绝不硬凑；本树自然挖空仅降槽休耕 slot_quota=0，归档权归研讨会/人类）并按需异步送审。",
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
        description="[参会学者 / 客座学者 / 算力建议官] 在脉冲研讨会提交发言（海报 POSTER / 逛摊笔记 VISIT_NOTE / 反共识结账 CHECKOUT / 独立算力建议 PORTFOLIO_ADVICE，兼容旧双大区 speech_act；倡导 <=4000 字）。",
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
        description="[library_verifier] Stage 1 编辑部价值横评纯只读分页拉取（零沙箱、零终端、单次回执 <28KB 防 Spill）：返回投稿正文切片、原题目标及同题在役 CORE L3/L2/OPEN 悬赏紧凑索引。",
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
        description="[library_verifier] 锁定 Stage 1 编辑部价值横评并立即结束当前会话：PASS_TO_VERIFY 锁定 candidate_tier(CORE_L3|TREE_VERIFIED)、N/S 及 1–3 条可证伪 claims_to_verify 送入全新 Stage 2 盲审沙箱；REJECT_DUPLICATE / REJECT_LOW_VALUE 零沙箱轻结案。",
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
        description="[library_verifier] Stage 2 盲化定向红队沙箱拉取（或 STAGE3_FINAL_AUDIT 冻结包终核）：物理隐去作者/学派/N/S/candidate_tier，仅挂载匿名手稿、INCREMENTAL_DIFF.md、claims_to_verify、观测快照与公开仪器。",
        input_schema=_schema({"review_id": {"type": "string"}}, ["review_id"]),
    ),
    _spec(
        name="submit_stage2_verify_verdict",
        roles="library_verifier",
        access="write",
        needs_workspace_root=True,
        concludes_turn=True,
        description="[library_verifier] Stage 2 盲化红队实证终裁（VERIFIED_FULL | VERIFIED_NARROWED | NEEDS_CRITICAL_FIX | REFUTED）及 Stage 3 冻结包终签：由内核与 Stage 1 已锁定 tier/N/S 原子合流入 CORE L3、VERIFIED_IN_TREE、FIX/SALVAGE 退修轨或 L2（判 REFUTED 时可填 salvage_target_md 交由本树退修专员限 1 轮独立打捞）。",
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
