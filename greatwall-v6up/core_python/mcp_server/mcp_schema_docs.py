"""GreatWall Agent v0.3.3 全量 44 窄 MCP 工具 JSON Schema 中文说明与权威枚举绑定（100% 同源 db_schema.py）。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .db.enums import (
    ALLOWED_CONFERENCE_SPEECH_ACTS,
    ALLOWED_CONVERGENCE_MODES,
    ALLOWED_HOLIDAY_OUTCOMES,
    ALLOWED_INTERNAL_SURVEY_SCOPES,
    ALLOWED_LEAD_KINDS,
    ALLOWED_MODERATE_DECISIONS,
    ALLOWED_TREE_NEXT_ACTIONS,
)
from .db_schema import (
    ALLOWED_CLAIMED_EDGE_TYPES,
    ALLOWED_COMPANION_MODES,
    ALLOWED_DEAD_END_CATEGORIES,
    ALLOWED_DELIVERY_MODES,
    ALLOWED_EVIDENCE_GRADES,
    ALLOWED_FINAL_VERDICTS,
    ALLOWED_GOAL_COVERAGES,
    ALLOWED_INSTRUMENT_ROLES,
    ALLOWED_INSTRUMENT_TIERS,
    ALLOWED_L3_ENTRY_KINDS,
    ALLOWED_PUBLISH_TIERS,
    ALLOWED_READ_DEPTHS,
    ALLOWED_STAGE1_VERDICTS,
    ALLOWED_SUPPORT_SCOPES,
    ALLOWED_SURVEY_OUTCOMES,
    ALLOWED_TICKET_RESOLUTIONS,
    ALLOWED_VERDICT_3STATE,
    ALLOWED_WAVE_VERDICT_ACTIONS,
)

_COMMON_DESCRIPTIONS: dict[str, str] = {
    "node_id": "探索节点唯一 ID（例如 node_q1_xxxx）。",
    "branch_id": "谱系路径展示标签（例如 fam_a:root）。",
    "family_id": "学派谱系树唯一 ID（例如 fam_q1_spectral）。",
    "question_id": "所属子题编号（例如 Q1、Q2，或全卷查询时的 ALL）。",
    "review_id": "盲审工单 ID（例如 rev_001，或 Stage 3 冻结终核模式 STAGE3_FINAL_AUDIT:<delivery_id>）。",
    "obs_id": "正式观测收据 ID（例如 Obs-001）。",
    "instrument_id": "科研仪器唯一 ID（例如 inst_q1_geom）。",
    "conference_id": "脉冲研讨会唯一 ID（例如 wc_q1_w1_xxxx）。",
    "title": "条目标题（概括核心数学/物理机制与结论）。",
    "query_text": "检索或预演所用的自然语言/关键词查询文本。",
    "payload": "结构化 JSON 负载参数对象。",
    "summary_md": "简明 Markdown 摘要说明。",
    "rationale": "决策依据与客观理由说明。",
    "rationale_md": "决策依据与客观理由说明（Markdown）。",
    "notes": "附加备注与核验说明。",
    "abstract_md": "高密度客观摘要正文（Markdown）。",
    "exact_verified_scope_md": "精确已证实适用范围与边界条件说明。",
    "exact_refuted_scope_md": "精确已证伪或排除的边界范围说明。",
    "exact_preconditions_md": "成立前提与数学/物理前置条件说明。",
    "formulas_or_operators_md": "核心公式、算子或算法结构摘录。",
    "source_citation": "外部来源引用（作者、年份、URL 或 DOI）。",
    "unavailable_reason_md": "客观不可得/无解查新结案说明。",
    "fulfilled_request_ids": "本次结案核销的查新请求 ID 列表。",
    "fulfilled_gap_ids": "本次 L3 成果核销的悬赏缺口 gap_id 列表。",
    "narrowed_l2_title": "ACCEPT_NARROWED 降级收编时同步归档的 L2 失败记录标题。",
    "revision_requests": "盲审退修具体可操作修改要求列表。",
    "cross_draft_comparison_notes": "与同题既有 L3/L2 馆藏的横向对照与增量/重复说明。",
    "exploit_ticket_payload": "发现仪器漏洞/反作弊漏洞时同事务签发给工造司的 EXPLOIT 工单负载。",
    "minutes_md": "研讨会阶段收敛纪要与争议焦点正文（无硬字数截断）。",
    "actions": "《研讨会公报》宏观动作列表（8 类标准动作）。",
    "selected_l3_ids_by_question": "按子题映射的终稿入选 L3 条目 ID 列表。",
    "remaining_gaps_by_question": "按子题映射的未闭合缺口与边界诚实说明。",
    "formal_paper_md": "Stage 3 正式研究总报告正文（Markdown）。",
    "reproduction_candidate_nodes": "纳入最小可复现套件的候选节点 ID 列表。",
    "ambiguous_spec_alert_md": "可选：如发现题面/完成判据存在根本口径歧义，填写真实证据上浮至 compliance_alerts 直呈 gw_chief。",
}

_TOOL_PROP_PATCHES: dict[str, dict[str, dict[str, Any]]] = {
    "chief_trace_entity": {
        "entity_type": {
            "enum": ["question", "family", "node", "review", "entry", "conference", "proposal", "gap", "obs"],
            "description": "要沿强外键回忆链展开的目标实体类型（含 v0.3.3 学派树 family）。",
        },
        "entity_id": {"description": "目标实体唯一编号（如 Q1 / fam_a / node_xxx / rev_001 / L3-001 / wc_xxx / prop_xxx）。"},
    },
    "chief_read": {
        "resource": {
            "description": (
                "统一资源 URI：contract | question/<Q>/dashboard | survey/<Q> | "
                "node/<id>/(manuscript|briefing|will|transcript) | review/<id>/ledger | "
                "conference/<id>/(communique|board|minutes) | entry/<id> | entry/<id>/capsule/<rel_path> | "
                "receipt/<op_id> | archive/<epoch_id>/<上述任一路径>。"
            ),
        },
        "offset": {"minimum": 0, "description": "UTF-16 字符起始偏移（沿上一次返回的 next_offset 续读）。"},
        "limit": {"minimum": 1, "maximum": 16000, "description": "单页最大读取字符数（默认 4000）。"},
    },
    "chief_operate": {
        "operation": {
            "description": "人类当面直执操作枚举（覆盖立项、调槽、委任状、归档/重激活、剪枝、插前沿、跨树合体、开会/注议题、带补丁批复公报、子题治理与学术救济）。",
        },
        "arrangement": {"description": "单条运行安排补丁（含 scope_type、target_id、dispatch_policy、priority_weight、max_active_branches 等）。"},
        "arrangements": {"description": "多条运行安排列表（原子提交）。"},
        "node_action": {"description": "点名节点动作（node_ids + mode: retire|hibernate|pause_takeover|resume|early_handoff|reactivate + 可选 archive_family/reason）。"},
        "handback_id": {"description": "可选：人类在探索者窗口发起并转办至总控的一次性授权凭证 ID。"},
        "details": {"description": "各扩展操作的详细参数对象（见工具文档与对应 operation 字段说明）。"},
    },
    "submit_works_ticket": {
        "question_id": {"description": "关联子题号（如 Q1 / ALL）。"},
        "ticket_type": {
            "enum": ["INSTRUMENT_ERROR", "PAIN_POINT", "DUPLICATE_TOOL", "EXPLOIT", "DISCRIMINATOR"],
            "description": "工单类型枚举：仪器报错 / 痛点 / 重复造轮子 / 漏洞 / 鉴别器。",
        },
        "description": {"minLength": 5, "description": "简明扼要的问题或共享工具需求描述（>=5 字）。"},
        "instrument_id": {"description": "可选：关联的仪器或目标共享工具 ID。"},
    },
    "chief_send_branch_note": {
        "node_id": {"description": "接收导师点拨的目标节点 ID（与 family_id 二选一必填）。"},
        "family_id": {"description": "整树广播目标学派树 ID（与 node_id 二选一必填，同步投递该树所有在途铲子）。"},
        "note_md": {"minLength": 2, "maxLength": 4000, "description": "导师指导便签正文（1–4000 字 Markdown）。"},
        "update_tree_mandate": {"description": "传 family_id 整树广播时，是否同步更新 method_families.latest_tree_mandate_md。"},
    },
    "chief_seed_branch": {
        "question_id": {"description": "目标子题编号（如 Q1）。"},
        "family_signature": {"description": "新学派核心机制签名（<=200 字）。"},
        "blueprint_md": {"minLength": 10, "maxLength": 8000, "description": "完整研究蓝图正文（10–8000 字）。"},
        "orthogonal_contrast": {"description": "与现有学派的正交差异说明。"},
        "slot_quota": {"minimum": 1, "description": "新树初始并发铲子配额（默认 1）。"},
        "target_family_id": {"description": "可选：若非空则向已有学派树注入高优种子前沿而非新建树。"},
    },
    "chief_preview_impact": {
        "preview_kind": {
            "enum": ["run_arrangement", "ruling_amendment", "avoidance_check", "wave_verdict", "subproblem_budget"],
            "description": "零副作用推测预演类型。",
        },
        "arrangement": {"description": "preview_kind='run_arrangement' 时待预演的运行安排草案。"},
    },
    "chief_propose_control_action": {
        "action_type": {
            "enum": ["AMEND_RULING_DRAFT", "AUTHORIZE_PARTIAL_DELIVERY", "ADVANCE_EPOCH", "APPROVE_WAVE_VERDICT"],
            "description": "4 类宪章正门确认单动作枚举。",
        },
        "target_id": {"description": "受影响目标 ID（子题号 / 节点 ID / 会议 ID 等）。"},
        "rationale_md": {"minLength": 5, "description": "给人类审阅的简明依据与影响范围说明（>=5 字）。"},
        "human_action_question": {"description": "单句确认提问（展示在原生审批卡上）。"},
    },
    "run_isolated_eval": {
        "tier": {"enum": sorted(ALLOWED_INSTRUMENT_TIERS), "description": "三档同码：probe | official | heavy。"},
        "artifact_rel_path": {"description": "相对当前 worktree 根目录的候选文件路径。"},
        "linguistic_prediction": {"description": "official/heavy 必填（>=5 字）可证伪事前自然语言预期。"},
        "declared_refs": {"description": "引用条目列表（默认 MOTIVATING_REF）。"},
        "job_id": {"description": "仅 heavy 幂等取回时传入先前 job_id，首次传 null。"},
    },
    "get_living_survey": {
        "node_id": {"description": "explorer / lineage_companion 调用必填；conference_chair 调用可留空。"},
        "conference_id": {"description": "conference_chair 主持研讨会时传入当前 conference_id（免 node_id）。"},
    },
    "query_library_catalog": {
        "scope": {
            "enum": ["EXTERNAL_R", "INTERNAL_L3", "INTERNAL_L2", "AVOIDANCE_RADAR", "ALL"],
            "description": "检索范围（按 TIER_0/TIER_1/TIER_2_SYN/TIER_2/TIER_CONF 严格过滤）。",
        },
        "keyword": {"description": "FTS5 中英文关键词（空串返回全部）。"},
        "node_id": {"description": "explorer / lineage_companion 调用必填；conference_chair 调用可留空。"},
        "conference_id": {"description": "conference_chair 或参会伴随传入当前 conference_id。"},
    },
    "get_library_entry": {
        "entry_id": {"description": "条目编号（R### / L3-### / L2-###），静默记录 FACT_LOG(READ)。"},
        "node_id": {"description": "explorer / lineage_companion 调用必填；conference_chair / library_verifier 可留空。"},
        "review_id": {"description": "library_verifier Stage 2 锁盘后深度查重绑定单号（由宿主强制覆写校验）。"},
        "conference_id": {"description": "conference_chair 查卷或参会态伴随传入当前 conference_id。"},
        "attachment_rel_path": {"description": "可选：按相对路径单读该 L3 胶囊内的附件源码或数据（如 appendix/solver.py）。"},
        "mount_to_worktree": {"description": "可选：explorer 设为 true 可将该 L3 胶囊只读挂载至工作树 .greatwall_library/<entry_id>/ 并写 MOUNTED_CAPSULE 边。"},
    },
    "read_lineage_graph": {
        "family_id": {"description": "可选：默认为当前节点所属 family_id（传入他树 ID 将被硬拦截 ERR_AUTH）。"},
        "view": {"enum": ["tree", "nodes", "dead_ends"], "description": "本树谱系视图：tree（默认完整拓扑+占坑+融合边）| nodes | dead_ends。"},
    },
    "handback_to_chief": {
        "human_request_md": {"minLength": 5, "description": "人类在子节点聊天窗提出的超出本节点权限的原始诉求。"},
        "reason": {"description": "说明为何超出本节点权限范围并需交 gw-chief 统筹。"},
    },
    "get_companion_context": {
        "mode": {"enum": sorted(ALLOWED_COMPANION_MODES), "description": "伴随阶段模式。"},
    },
    "save_lineage_briefing": {
        "claimed_lead_id": {"description": "可选：确认本把铲子在 PRE_SPAWN 预认领的 tree_frontier_leads.lead_id。"},
        "active_claim_md": {"description": "可选：本把铲子的在途占坑目标声明（向同树兄弟铲子公示，防止重复开荒）。"},
    },
    "record_reflection_and_unlock_pull": {
        "holiday_prompt_id": {"minimum": 1, "maximum": 28, "description": "旧调用兼容参数，默认 null。"},
        "turns": {
            "minItems": 1,
            "maxItems": 2,
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "maxLength": 300},
                    "answer": {"type": "string", "maxLength": 300},
                },
                "required": ["question", "answer"],
            },
        },
        "verdict_3state": {"enum": sorted(ALLOWED_VERDICT_3STATE)},
    },
    "submit_node_handoff": {
        "mechanism_summary": {"maxLength": 200, "description": "必填 <=200 字纯底层机理摘要。"},
        "evidence_grade": {"enum": sorted(ALLOWED_EVIDENCE_GRADES)},
        "tree_next_action": {
            "enum": sorted(ALLOWED_TREE_NEXT_ACTIONS),
            "description": "单树杈交班去向：CONTINUE（继续沿前沿池推进）| WAIT_FOR_LEMMA（当前树杈挂起并写悬赏缺口）| CONCLUDE（当前树杈封存结案，不影响本树其他活跃树杈）。",
        },
        "proposed_frontier_leads": {
            "description": "本节点交班时向本学派树 tree_frontier_leads 写入的 1–3 个待挖前沿（EXTEND / BACKTRACK_BRANCH / INTRA_MERGE / REVISE_MANUSCRIPT）。",
            "items": {
                "type": "object",
                "properties": {
                    "lead_kind": {"type": "string", "enum": sorted(ALLOWED_LEAD_KINDS)},
                    "anchor_node_id": {"type": ["string", "null"]},
                    "secondary_node_ids": {"type": "array", "items": {"type": "string"}},
                    "target_review_id": {"type": ["string", "null"]},
                    "goal_md": {"type": "string"},
                    "priority": {"type": "integer"},
                },
                "required": ["lead_kind", "goal_md"],
            },
        },
        "dead_ends": {
            "items": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": sorted(ALLOWED_DEAD_END_CATEGORIES)},
                    "scope_condition_md": {"type": "string"},
                    "failure_mechanism_md": {"type": "string"},
                    "bound_obs_id": {"type": ["string", "null"]},
                    "invalidates_ancestor_node_id": {"type": ["string", "null"], "description": "可选：若本死胡同证伪了某个共同祖先节点，填其 node_id 以实时预警同树全部在途后代铲子。"},
                },
                "required": ["category", "scope_condition_md", "failure_mechanism_md"],
            },
        },
        "holiday_bet_outcome": {
            "description": "核销本班 52% 夜科学赌注。",
            "properties": {
                "outcome": {"type": "string", "enum": sorted(ALLOWED_HOLIDAY_OUTCOMES)},
                "note_md": {"type": "string", "description": "实验依据或未测试原因。"},
            },
        },
        "manuscript_submissions": {
            "description": "非阻塞异步微型论文投稿列表：推荐通过 paper_dir 指定工作树内 papers/<slug>/ 目录（含 paper.md、appendix/、supporting/），退修重投填写 revises_review_id。",
        },
        "local_lemma_submissions": {
            "description": "可选：向后兼容的局部引理拆交列表（建议统一使用 manuscript_submissions + paper_dir）。",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "必填：局部引理标题。"},
                    "column_a_self_contained_proof_md": {"type": "string", "minLength": 20, "description": "必填（>=20字）：自包含证明正文。"},
                    "column_b_scope_notes_md": {"type": "string", "description": "可选：适用范围与边界备注。"},
                    "bound_obs_ids": {"type": "array", "items": {"type": "string"}, "description": "可选：绑定的 [Obs###] 编号列表。"},
                    "artifact_rel_path": {"type": ["string", "null"], "description": "可选：对应产物相对路径。"},
                },
                "required": ["title", "column_a_self_contained_proof_md"],
            },
        },
        "acknowledged_review_ids": {"description": "本班已明确消化或回应的历史审稿单 review_id 列表（内核自动记录 feedback_consumed_at）。"},
    },
    "submit_conference_statement": {
        "round_no": {"minimum": 1, "maximum": 6, "description": "1=自由挂帖，2=自由跟帖互评，3–5=主持人点名追辩轮次。"},
        "statement_md": {"minLength": 20, "maxLength": 6000, "description": "本轮看板发言正文（<=6000 字，拒绝干瘪电报）。"},
        "speech_act": {"enum": sorted(ALLOWED_CONFERENCE_SPEECH_ACTS), "description": "发言类型动作枚举。"},
        "unverified_ideas": {"description": "未验证设想清单，内核自动去重并加 [UNVERIFIED] 标记。"},
        "target_node_ids": {"description": "点名回应或协作的参会末端节点 ID 列表。"},
        "reply_to_post_nos": {"description": "可选：引用的看板帖子编号列表（如 [1, 3]）。"},
    },
    "moderate_conference_round": {
        "decision": {
            "enum": sorted(ALLOWED_MODERATE_DECISIONS),
            "description": "主持调度决策：CONTINUE_DEBATE（点名 1–3 名末端追辩，上限 3 轮）| CONVERGE_TO_COMMUNIQUE（汇总要点直入 ADJUDICATING 签发公报）。",
        },
        "target_node_ids": {"description": "CONTINUE_DEBATE 时必填：点名追辩的 1–3 名参会末端节点 ID。"},
        "focus_md": {"description": "CONTINUE_DEBATE 时必填：本轮追辩的具体核验焦点与质询问题。"},
        "minutes_md": {"description": "CONVERGE_TO_COMMUNIQUE 时必填（>=20 字，无上限）：完整交锋纪要与共识/分歧汇总。"},
    },
    "publish_external_literature_card": {
        "outcome": {"enum": sorted(ALLOWED_SURVEY_OUTCOMES)},
        "read_depth": {"enum": [*sorted(ALLOWED_READ_DEPTHS), None]},
        "support_scope": {"enum": [*sorted(ALLOWED_SUPPORT_SCOPES), None]},
        "abstract_md": {"minLength": 60, "maxLength": 1500, "description": "文献高密度核心摘要（60–1500 字）。"},
    },
    "export_stage3_final_delivery": {
        "delivery_mode": {"enum": sorted(ALLOWED_DELIVERY_MODES)},
    },
    "submit_conference_verdict": {
        "communique_public_md": {"description": "三段式《研讨会公报》第一段：全院可见公开战局正文（无硬字数截断，涵盖原始判据对账、学派成败、核心分歧与路线规划）。"},
        "tree_mandates": {"description": "三段式《研讨会公报》第二段：按 family_id 映射的各学派树战略委任状（覆写 method_families.latest_tree_mandate_md）。"},
        "node_takeaways": {"description": "按参会末端 node_id 映射的点名排雷与下一步指令（同步写入 lineage_nodes.peer_takeaways_json）。"},
        "actions": {
            "description": (
                "《研讨会公报》第三段 8 类标准宏观动作：SET_TREE_SLOTS | PRUNE_BRANCH_TIP | ARCHIVE_FAMILY | "
                "OPEN_NEW_TREE | SPAWN_SYNTHESIS | DISCRIMINATOR | CONVERGE_SUBPROBLEM | PAUSE_FOR_HUMAN。"
            ),
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": sorted(ALLOWED_WAVE_VERDICT_ACTIONS)},
                    "action_type": {"type": "string", "description": "向后兼容别名（推荐使用 type）。"},
                    "family_id": {"type": "string"},
                    "slot_quota": {"type": "integer", "minimum": 0},
                    "node_id": {"type": "string"},
                    "cancel_gap_ids": {"type": "array", "items": {"type": "string"}},
                    "salvage_audit": {"type": "boolean", "default": False},
                    "salvage_node_ids": {"type": "array", "items": {"type": "string"}},
                    "mechanism_signature": {"type": "string"},
                    "orthogonal_contrast": {"type": "string"},
                    "seed_goal_md": {"type": "string"},
                    "primary_node_id": {"type": "string"},
                    "secondary_node_id": {"type": "string"},
                    "synthesis_goal_md": {"type": "string"},
                    "question_id": {"type": "string"},
                    "description": {"type": "string"},
                    "instrument_id": {"type": "string"},
                    "mode": {"type": "string", "enum": sorted(ALLOWED_CONVERGENCE_MODES)},
                    "convergence_mode": {"type": "string"},
                    "composite_entry_ids": {"type": "array", "items": {"type": "string"}},
                    "summary_md": {"type": "string"},
                    "reason": {"type": "string"},
                    "reason_md": {"type": "string"},
                    "rationale_md": {"type": "string"},
                },
            },
        },
    },
    "submit_holiday_bet": {
        "anomaly_or_analogy_md": {"minLength": 30, "maxLength": 600, "description": "说明反常或跨领域类比。"},
        "testable_hypothesis_md": {"minLength": 30, "maxLength": 500, "description": "写出实测可证伪的假设。"},
        "falsification_experiment_md": {"minLength": 30, "maxLength": 500, "description": "描述能推翻假设的判据。"},
    },
    "request_internal_survey": {
        "query_md": {"minLength": 10, "maxLength": 1500, "description": "院内专题检索问题。"},
        "focus_scope": {"enum": sorted(ALLOWED_INTERNAL_SURVEY_SCOPES), "description": "限当前子题或跨子题。"},
    },
    "publish_internal_survey_report": {
        "report_md": {"minLength": 200, "maxLength": 16000, "description": "200–16000 字客观院内专题综述（核验全部引用编号实存且至少有效引用 1 条）。"},
        "cited_entry_ids": {"description": "正文引用的 L3、L2 或 R 编号。"},
        "cited_obs_ids": {"description": "正文引用的有效正式观测编号。"},
    },
    "upgrade_instrument_with_calibration": {
        "resolved_ticket_ids": {"description": "本次升版明确修复的 OPEN 工单编号。"},
        "upgrade_summary_md": {"description": "点名自动结案时必填的修复与校准说明。"},
    },
    "submit_stage1_blind_ledger": {
        "rigor_score": {"minimum": 1, "maximum": 10, "description": "阶段一锁定的严密性分；PASS 或 PARTIAL_PASS 须 >=7。"},
        "ledger_items": {
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "evidence_location_and_quote": {"type": "string"},
                    "sandbox_check_cmd_or_note": {"type": ["string", "null"]},
                    "is_verified": {"type": "boolean"},
                },
                "required": ["claim", "evidence_location_and_quote"],
            },
        },
        "stage1_verdict": {
            "enum": sorted(ALLOWED_STAGE1_VERDICTS),
            "description": "Stage 1 裁决：PASS | PARTIAL_PASS | REVISE | REFUTED。",
        },
    },
    "submit_stage2_unblind_verdict": {
        "novelty_score": {"description": "新颖性 1–10（由盲审官解盲翻卷后综合同行裁决，不机械按阈值强改退稿）。"},
        "significance_score": {"description": "重要性 1–10；<=4 由内核强制兜底归入 MARGINAL_NOTE。"},
        "reviewer_comment_md": {"description": "公开审稿附页（随论文胶囊固化为 PEER_REVIEW.md）。"},
        "confirmed_citations": {"description": "确认实存的馆藏或外藏引用编号。"},
        "is_equivalent_reduction": {"description": "若本稿为等价归约则设为 true（禁标 FULL_GOAL）。"},
        "final_verdict": {"enum": sorted(ALLOWED_FINAL_VERDICTS)},
        "l3_entry_kind": {"enum": [*sorted(ALLOWED_L3_ENTRY_KINDS), None]},
        "goal_coverage": {"enum": [*sorted(ALLOWED_GOAL_COVERAGES), None]},
        "publish_tier": {"enum": [*sorted(ALLOWED_PUBLISH_TIERS), None]},
        "edge_type_overrides": {
            "description": f"按引用 ID 升级承重前提边类型，合法值 {sorted(ALLOWED_CLAIMED_EDGE_TYPES)}。",
        },
    },
    "register_question_instrument": {
        "instrument_role": {"enum": sorted(ALLOWED_INSTRUMENT_ROLES)},
    },
    "resolve_works_ticket": {
        "resolution": {"enum": sorted(ALLOWED_TICKET_RESOLUTIONS)},
    },
}


def enrich_tool_definitions(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """为全量 44 个窄工具 JSON Schema 统一注入中文说明、权威枚举与内嵌对象结构。"""
    enriched: list[dict[str, Any]] = []
    for tool in tools:
        t = deepcopy(tool)
        name = str(t.get("name", ""))
        schema = t.get("inputSchema")
        if isinstance(schema, dict):
            props = schema.get("properties")
            if isinstance(props, dict):
                patches = _TOOL_PROP_PATCHES.get(name, {})
                for pname, pdef in props.items():
                    if not isinstance(pdef, dict):
                        continue
                    if pname in _COMMON_DESCRIPTIONS and "description" not in pdef:
                        pdef["description"] = _COMMON_DESCRIPTIONS[pname]
                    patch = patches.get(pname)
                    if patch:
                        pdef.update(patch)
                    if not pdef.get("description"):
                        pdef["description"] = f"参数 {pname}。"
        enriched.append(t)
    return enriched
