"""GreatWall Agent v0.4 全量 46 窄 MCP 工具 JSON Schema 中文说明与权威枚举绑定（100% 同源 db_schema.py）。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .db.enums import (
    ALLOWED_CONFERENCE_SPEECH_ACTS,
    ALLOWED_CONVERGENCE_MODES,
    ALLOWED_HOLIDAY_OUTCOMES,
    ALLOWED_INTERNAL_SURVEY_SCOPES,
    ALLOWED_LEAD_KINDS,
    ALLOWED_LIBRARY_DETAIL_LEVELS,
    ALLOWED_MODERATE_DECISIONS,
    ALLOWED_PULL_LINEAGE_MODES,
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
    "conference_id": "科学共同体研讨会唯一 ID（例如 wc_q1_w1_xxxx）。",
    "title": "条目标题（清晰概括核心科学/数学机制与结论）。",
    "query_text": "检索或预演所用的自然语言/关键词查询文本。",
    "payload": "结构化 JSON 负载参数对象。",
    "summary_md": "简明 Markdown 摘要说明。",
    "rationale": "决策依据与客观理由说明。",
    "rationale_md": "决策依据与客观理由说明（Markdown）。",
    "notes": "附加备注与核验说明。",
    "abstract_md": "高密度客观摘要正文（Markdown）。",
    "exact_verified_scope_md": "精确已证实适用范围与前提边界说明。",
    "exact_refuted_scope_md": "精确已证伪或排除的边界范围说明。",
    "exact_preconditions_md": "成立前提与前置条件说明。",
    "formulas_or_operators_md": "核心公式、定理命题或构造结构摘录。",
    "source_citation": "外部来源引用（作者、年份、URL 或 DOI）。",
    "unavailable_reason_md": "客观不可得/无解查新结案说明。",
    "fulfilled_request_ids": "本次结案核销的查新请求 ID 列表。",
    "fulfilled_gap_ids": "本次 CORE L3 成果核销的悬赏缺口 gap_id 列表。",
    "narrowed_l2_title": "ACCEPT_NARROWED 削水分固化核心时同步归档至 L2 的越界反例标题。",
    "revision_requests": "盲审退修具体可操作修改要求列表。",
    "cross_draft_comparison_notes": "与同题在役 CORE L3 / L2 馆藏的横向对照与增量说明。",
    "exploit_ticket_payload": "发现评测漏洞时同事务签发给科研仪器科的 EXPLOIT 工单负载。",
    "minutes_md": "研讨会阶段收敛纪要与争议焦点正文。",
    "actions": "《研讨会公报》宏观组合治理动作列表（8 类标准动作）。",
    "selected_l3_ids_by_question": "按子题映射的终稿入选 CORE L3 条目 ID 列表。",
    "remaining_gaps_by_question": "按子题映射的开放边界与未闭合缺口诚实说明。",
    "formal_paper_md": "Stage 3 正式研究总报告正文（Markdown）。",
    "reproduction_candidate_nodes": "纳入最小可复现套件的候选节点 ID 列表。",
    "ambiguous_spec_alert_md": "可选：如发现题面/完成判据存在根本口径歧义，填写真实证据上浮至 compliance_alerts 直呈 gw_chief。",
}

_TOOL_PROP_PATCHES: dict[str, dict[str, dict[str, Any]]] = {
    "chief_trace_entity": {
        "entity_type": {
            "enum": ["question", "family", "node", "review", "entry", "conference", "proposal", "gap", "obs"],
            "description": "要沿强外键回忆链展开的目标实体类型。",
        },
        "entity_id": {"description": "目标实体唯一编号（如 Q1 / fam_a / node_xxx / rev_001 / L3-001 / wc_xxx / prop_xxx）。"},
    },
    "chief_read": {
        "resource": {
            "description": (
                "统一资源 URI：contract | question/<Q>/dashboard | archive_map/<Q> | "
                "node/<id>/(readme|summary|guidance|manuscript|transcript) | review/<id>/ledger | "
                "conference/<id>/(communique|board|minutes) | entry/<id> | entry/<id>/capsule/<rel_path> | "
                "instrument/<id> | receipt/<op_id> | archive/<epoch_id>/<上述任一路径>。"
            ),
        },
        "offset": {"minimum": 0, "description": "UTF-16 字符起始偏移（沿上一次返回的 next_offset 续读）。"},
        "limit": {"minimum": 1, "maximum": 16000, "description": "单页最大读取字符数（默认 4000）。"},
    },
    "chief_operate": {
        "operation": {"description": "人类当面直执操作枚举。"},
        "arrangement": {"description": "单条运行安排补丁。"},
        "arrangements": {"description": "多条运行安排列表（原子提交）。"},
        "node_action": {"description": "点名节点动作（retire|hibernate|pause_takeover|resume|early_handoff|reactivate）。"},
        "handback_id": {"description": "可选：分支转办至总控的一次性授权凭证 ID。"},
        "details": {"description": "扩展操作详细参数（含 question_goals_by_id 单子题判据、clean_slate 回溯空桌面等）。"},
    },
    "submit_works_ticket": {
        "question_id": {"description": "关联子题号（如 Q1 / ALL）。"},
        "ticket_type": {
            "enum": ["INSTRUMENT_ERROR", "PAIN_POINT", "DUPLICATE_TOOL", "EXPLOIT", "DISCRIMINATOR"],
            "description": "工单类型枚举（严禁提交文书排版/打包检查伪工单）。",
        },
        "description": {"minLength": 5, "description": "简明扼要的科学仪器或环境问题描述（>=5 字）。"},
        "instrument_id": {"description": "可选：关联的仪器或目标共享工具 ID。"},
    },
    "chief_send_branch_note": {
        "node_id": {"description": "接收导师点拨的目标节点 ID（与 family_id 二选一必填）。"},
        "family_id": {"description": "整树广播目标学派树 ID（与 node_id 二选一必填）。"},
        "note_md": {"minLength": 2, "maxLength": 4000, "description": "导师指导便签正文（2–4000 字 Markdown）。"},
        "update_tree_mandate": {"description": "传 family_id 时是否同步更新 method_families.latest_tree_mandate_md。"},
    },
    "chief_seed_branch": {
        "question_id": {"description": "目标子题编号（如 Q1）。"},
        "family_signature": {"description": "新学派核心机制签名（<=200 字）。"},
        "blueprint_md": {"minLength": 10, "maxLength": 8000, "description": "完整研究蓝图正文（10–8000 字）。"},
        "orthogonal_contrast": {"description": "与现有学派的正交概念差异说明。"},
        "slot_quota": {"minimum": 1, "description": "新树初始并发铲子配额（默认 1）。"},
        "target_family_id": {"description": "可选：非空则向已有学派树注入高优前沿。"},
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
        "target_id": {"description": "受影响目标 ID。"},
        "rationale_md": {"minLength": 5, "description": "给人类审阅的简明依据与影响说明（>=5 字）。"},
        "human_action_question": {"description": "单句确认提问。"},
    },
    "run_isolated_eval": {
        "tier": {"enum": sorted(ALLOWED_INSTRUMENT_TIERS), "description": "三档同码：probe | official | heavy。"},
        "artifact_rel_path": {"description": "相对当前 worktree 根目录的候选文件路径。"},
        "linguistic_prediction": {"description": "official/heavy 必填（>=5 字）可证伪事前预期。"},
        "declared_refs": {"description": "引用条目列表（默认 MOTIVATING_REF）。"},
        "job_id": {"description": "仅 heavy 幂等取回时传入先前 job_id，首次传 null。"},
    },
    "get_library_overview": {
        "node_id": {"description": "explorer / lineage_companion 调用必填；conference_chair 调用可留空。"},
        "conference_id": {"description": "conference_chair 或参会态伴随传入当前 conference_id。"},
    },
    "query_library_catalog": {
        "scope": {
            "enum": ["EXTERNAL_R", "INTERNAL_L3", "INTERNAL_L2", "AVOIDANCE_RADAR", "ALL"],
            "description": "检索范围（0–37% 自动允许 EXTERNAL_R；37%+ 解锁全馆三书架）。",
        },
        "keyword": {"description": "FTS5 中英文关键词（空串返回全部）。"},
        "node_id": {"description": "explorer / lineage_companion 调用必填；conference_chair 调用可留空。"},
        "conference_id": {"description": "conference_chair 或参会伴随传入当前 conference_id。"},
        "include_superseded": {"description": "是否同时展示已被新成果折叠取代的 SUPERSEDED L3 条目（默认 false）。"},
    },
    "get_library_entry": {
        "entry_id": {"description": "条目编号（R### / L3-### / L2-### 或 INST:<instrument_id>）。"},
        "node_id": {"description": "explorer / lineage_companion 调用必填；conference_chair / library_verifier 可留空。"},
        "review_id": {"description": "library_verifier Stage 2 横审查重绑定单号。"},
        "conference_id": {"description": "conference_chair 查卷或参会态伴随传入当前 conference_id。"},
        "detail_level": {
            "enum": ["", *sorted(ALLOWED_LIBRARY_DETAIL_LEVELS)],
            "description": "详情粒度：'summary_and_api'（<3KB 摘要+成立域+CAPSULE_API.md+文件表，挂载时默认启用）| 'full'（完整正文）。",
        },
        "attachment_rel_path": {"description": "可选：按相对路径单读该 L3 胶囊内的附件源码或数据（如 appendix/solver.py）。"},
        "mount_to_worktree": {"description": "可选：explorer 设为 true 将该 L3 胶囊只读挂载至 .greatwall_library/<entry_id>/。"},
    },
    "pull_lineage": {
        "mode": {
            "enum": sorted(ALLOWED_PULL_LINEAGE_MODES),
            "description": "演化树 Pull 模式：tree（<4KB 多叉演化树图）| readme（单节点微仓库主页）| filter（按机制 topic 跨分叉筛选）| checkout（检出历史干净资产）。",
        },
        "family_id": {"description": "可选：默认当前本树 family_id；SYNTHESIS 跨树合体初代特许传入双亲 family_id 浏览与检出。"},
        "target_node_id": {"description": "mode='readme' 或 'checkout' 时必填的目标节点 ID。"},
        "topic": {"description": "mode='filter' 时检索的具体机制标签或关键词。"},
        "rel_paths": {"description": "mode='checkout' 时可选指定检出的相对文件路径列表（空数组默认检出全部干净 packages）。"},
        "copy_to_local_tools": {"description": "mode='checkout' 时是否将检出的 tools/*.py 同步拷贝至本节点可编辑的 tools/ 目录。"},
    },
    "handback_to_chief": {
        "human_request_md": {"minLength": 5, "description": "人类在子节点聊天窗提出的跨树或全局原始诉求。"},
        "reason": {"description": "说明为何超出本节点权限范围并转交 gw-chief。"},
    },
    "get_companion_context": {
        "mode": {"enum": sorted(ALLOWED_COMPANION_MODES), "description": "伴随阶段模式（含 HANDOFF_SEAL）。"},
    },
    "save_spawn_guidance": {
        "focus_guidance_md": {
            "minLength": 10,
            "maxLength": 600,
            "description": "开局战略聚焦寄语（10–600 字：点明本代核心科学问题与本学派正交思想边界，严禁凑字数流水账）。",
        },
        "claimed_lead_id": {"description": "可选：确认本节点预认领的 tree_frontier_leads.lead_id。"},
        "active_claim_md": {"description": "可选：本节点的在途探索焦点声明（向同树兄弟铲子公示防撞车）。"},
        "pinned_axioms": {"description": "可选：更新本学派树 <=5 条置顶公理（本树实验已确立的底层不变量与边界铁律）。"},
    },
    "record_reflection_and_unlock_pull": {
        "holiday_prompt_id": {"minimum": 1, "maximum": 28, "description": "可选兼容参数，默认 null。"},
        "turns": {
            "minItems": 1,
            "maxItems": 2,
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "maxLength": 500},
                    "answer": {"type": "string", "maxLength": 500},
                },
                "required": ["question", "answer"],
            },
        },
        "verdict_3state": {"enum": sorted(ALLOWED_VERDICT_3STATE)},
    },
    "submit_node_handoff": {
        "about_md": {
            "minLength": 15,
            "maxLength": 160,
            "description": "必填（15–160 字）：节点微仓库完整一句话定位与核心结论（展示在多叉演化树图上，绝不截断）。",
        },
        "topics": {
            "minItems": 1,
            "maxItems": 5,
            "description": "必填（推荐 2–4 个）：具体底层数学/科学机制标签（严禁填写泛化空词 'general'）。",
        },
        "readme_md": {
            "maxLength": 3000,
            "description": "必填（常规交班 150–3000 字）：自然学术散文撰写的节点微仓库 README（阐述研究动机、核心推导/构造或实验发现、精确成立/失效边界）。",
        },
        "headline_summary": {
            "maxLength": 80,
            "description": "可选（<=80 字）：精炼关键进展徽章摘要（若有重要发现但暂未凑齐送审，在树图显示为 [📌 ...]）。",
        },
        "evidence_grade": {"enum": sorted(ALLOWED_EVIDENCE_GRADES)},
        "pinned_axioms": {"description": "可选：更新本学派树 <=5 条置顶公理。"},
        "tree_next_action": {
            "enum": sorted(ALLOWED_TREE_NEXT_ACTIONS),
            "description": "单树杈交班去向：CONTINUE | WAIT_FOR_LEMMA | CONCLUDE。",
        },
        "proposed_frontier_leads": {
            "description": "向本学派树写入 1–3 个待挖前沿（EXTEND / BACKTRACK_BRANCH / INTRA_MERGE / REVISE_MANUSCRIPT，回溯支持 clean_slate=true）。",
            "items": {
                "type": "object",
                "properties": {
                    "lead_kind": {"type": "string", "enum": sorted(ALLOWED_LEAD_KINDS)},
                    "anchor_node_id": {"type": ["string", "null"]},
                    "secondary_node_ids": {"type": "array", "items": {"type": "string"}},
                    "target_review_id": {"type": ["string", "null"]},
                    "clean_slate": {"type": "boolean"},
                    "goal_md": {"type": "string"},
                    "priority": {"type": "integer"},
                },
                "required": ["lead_kind", "goal_md"],
            },
        },
        "dead_ends": {
            "description": "精确界定范围的失败教训列表（必须写明具体成立/失效条件与机制，topics 严禁填 'general'，禁填瞬时 ENV_FAILURE）。",
            "items": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": sorted(ALLOWED_DEAD_END_CATEGORIES)},
                    "scope_condition_md": {"type": "string"},
                    "failure_mechanism_md": {"type": "string"},
                    "topics": {"type": "array", "items": {"type": "string"}},
                    "bound_obs_id": {"type": ["string", "null"]},
                    "invalidates_ancestor_node_id": {"type": ["string", "null"], "description": "可选：若证伪了某个共同祖先节点，填其 node_id 以实时预警同树在途后代。"},
                },
                "required": ["category", "scope_condition_md", "failure_mechanism_md"],
            },
        },
        "holiday_bet_outcome": {
            "description": "核销本班 62% 夜科学赌注。",
            "properties": {
                "outcome": {"type": "string", "enum": sorted(ALLOWED_HOLIDAY_OUTCOMES)},
                "note_md": {"type": "string", "description": "实验依据或未及验证说明（UNTESTED 免罚汇入研讨会种子池）。"},
            },
        },
        "manuscript_submissions": {
            "description": "异步论文送审列表：唯当成果足以改变同行后续研究决策时提交（支持 paper_dir 指定 papers/<slug>/ 或纯理论 claim_and_proof_md；内核自动归集日志与清单）。",
        },
        "acknowledged_review_ids": {"description": "本班已消化的历史审稿单 review_id 列表。"},
    },
    "submit_conference_statement": {
        "round_no": {"minimum": 1, "maximum": 6, "description": "1=背靠背独立学派立论，2=横向盲点交锋与交叉授粉，3–5=主席焦点追辩。"},
        "statement_md": {"minLength": 20, "maxLength": 6000, "description": "本轮学术研讨发言正文（20–6000 字）。"},
        "speech_act": {"enum": sorted(ALLOWED_CONFERENCE_SPEECH_ACTS), "description": "发言类型动作枚举。"},
        "unverified_ideas": {"description": "微观探索中浮现但尚未及验证的高潜构想清单。"},
        "target_node_ids": {"description": "点名交锋或拟议嫁接的参会代表节点 ID 列表。"},
        "reply_to_post_nos": {"description": "引用的看板帖子编号列表。"},
    },
    "moderate_conference_round": {
        "decision": {
            "enum": sorted(ALLOWED_MODERATE_DECISIONS),
            "description": "主持调度决策：CONTINUE_DEBATE（点名 1–3 名代表正面交锋，<=3 轮）| CONVERGE_TO_COMMUNIQUE（收敛签发公报）。",
        },
        "target_node_ids": {"description": "CONTINUE_DEBATE 时必填：点名追问的 1–3 名参会节点 ID。"},
        "focus_md": {"description": "CONTINUE_DEBATE 时必填：单一具体关键科学争议质询。"},
        "minutes_md": {"description": "CONVERGE_TO_COMMUNIQUE 时必填（>=20 字）：交锋纪要与共识/分歧汇总。"},
    },
    "publish_external_literature_card": {
        "outcome": {"enum": sorted(ALLOWED_SURVEY_OUTCOMES)},
        "read_depth": {"enum": [*sorted(ALLOWED_READ_DEPTHS), None]},
        "support_scope": {"enum": [*sorted(ALLOWED_SUPPORT_SCOPES), None]},
        "abstract_md": {"minLength": 60, "maxLength": 1500, "description": "文献高密度核心摘要（60–1500 字）。"},
    },
    "publish_archive_map": {
        "archive_map_md": {
            "minLength": 80,
            "maxLength": 2500,
            "description": "80–2500 字客观《馆藏生态地图》单正文（综合共性结构、已证阶梯、带前提的证伪边界与开放空白区，禁下路线指令）。",
        },
        "cited_entry_ids": {"description": "正文引用的在役 L3、L2 或 R### 条目编号列表。"},
        "trigger_reason": {"description": "触发原因标识（如 REFRESH_ARCHIVE_MAP / PRE_CONFERENCE）。"},
        "conference_id": {"description": "可选：关联的研讨会 ID，自动写回 wave_conferences.linked_archive_map_id。"},
    },
    "export_stage3_final_delivery": {
        "delivery_mode": {"enum": sorted(ALLOWED_DELIVERY_MODES)},
    },
    "submit_conference_verdict": {
        "communique_public_md": {"description": "《研讨会公报》第一段：全院可见学术共同体公报正文。"},
        "tree_mandates": {"description": "《研讨会公报》第二段：按 family_id 映射的战略委任状（只界定科学问题与正交边界，严禁低层技术微操）。"},
        "node_takeaways": {"description": "按参会 node_id 映射的关键学术反馈。"},
        "actions": {
            "description": (
                "《研讨会公报》第三段 8 类标准组合治理动作：SET_TREE_SLOTS | PRUNE_BRANCH_TIP | ARCHIVE_FAMILY | "
                "OPEN_NEW_TREE | SPAWN_SYNTHESIS | DISCRIMINATOR | CONVERGE_SUBPROBLEM | PAUSE_FOR_HUMAN。"
            ),
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": sorted(ALLOWED_WAVE_VERDICT_ACTIONS)},
                    "action_type": {"type": "string", "description": "兼容别名（推荐使用 type）。"},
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
                    "probe_requirement_md": {"type": "string"},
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
        "anomaly_or_analogy_md": {"minLength": 30, "maxLength": 600, "description": "观察到的反常现象或跨领域隐喻。"},
        "testable_hypothesis_md": {"minLength": 30, "maxLength": 500, "description": "可证伪的新科学假说。"},
        "falsification_experiment_md": {"minLength": 30, "maxLength": 500, "description": "最小证伪判别实验方案。"},
    },
    "request_internal_survey": {
        "query_md": {"minLength": 10, "maxLength": 1500, "description": "院内专题检索问题。"},
        "focus_scope": {"enum": sorted(ALLOWED_INTERNAL_SURVEY_SCOPES), "description": "限当前子题或跨子题。"},
    },
    "publish_internal_survey_report": {
        "report_md": {"minLength": 200, "maxLength": 16000, "description": "200–16000 字客观院内专题综述。"},
        "cited_entry_ids": {"description": "正文引用的 L3、L2 或 R### 编号。"},
        "cited_obs_ids": {"description": "正文引用的有效正式观测编号。"},
    },
    "upgrade_instrument_with_calibration": {
        "resolved_ticket_ids": {"description": "本次升版明确修复的 OPEN 工单编号（STAGE2_EVOLVE 健康主仪器升版须绑真实故障或漏洞工单）。"},
        "upgrade_summary_md": {"description": "修复与校准回归说明。"},
    },
    "submit_stage1_blind_ledger": {
        "rigor_score": {"minimum": 1, "maximum": 10, "description": "阶段一锁定的严密性分（1–10）；PASS 或 PARTIAL_PASS 须 >=7。"},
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
            "description": "Stage 1 四出口裁决：PASS | PARTIAL_PASS | REVISE | REFUTED。",
        },
    },
    "submit_stage2_unblind_verdict": {
        "novelty_score": {"minimum": 1, "maximum": 10, "description": "原创性 1–10（穿透新造词汇审视底层机制增量）。"},
        "significance_score": {"minimum": 1, "maximum": 10, "description": "决策改变级学术价值 1–10（其他学派读后是否会改变研究决策或站上新阶梯）。"},
        "reviewer_comment_md": {"description": "公开审稿评语（入 CORE L3 固化为 PEER_REVIEW.md；VERIFIED_IN_TREE 回写源节点 verifier_receipt_md）。"},
        "confirmed_citations": {"description": "确认实存的馆藏或外藏引用编号。"},
        "is_equivalent_reduction": {"description": "若本稿仅停留在等价未证难题归约则设为 true（禁标 FULL_GOAL）。"},
        "final_verdict": {
            "enum": sorted(ALLOWED_FINAL_VERDICTS),
            "description": "Stage 2 终判：ACCEPT | ACCEPT_NARROWED | VERIFIED_IN_TREE | REVISE | REFUTED | REJECT_DUPLICATE。",
        },
        "l3_entry_kind": {"enum": [*sorted(ALLOWED_L3_ENTRY_KINDS), None]},
        "goal_coverage": {"enum": [*sorted(ALLOWED_GOAL_COVERAGES), None]},
        "entry_tier": {"enum": ["CORE", None], "description": "入驻中央典藏时固定为 CORE。"},
        "updates_baseline": {"description": "是否显著刷新当前子题最佳基准或主定理界。"},
        "record_refuted_scope_to_l2": {"description": "VERIFIED_IN_TREE 时，若越界失灵区间属跨学派易踩普遍反例，设为 true 同步提取 1 条 [L2]。"},
        "duplicate_of_entry_id": {"description": "REJECT_DUPLICATE 时明确指明撞车的在役 CORE L3 条目编号。"},
        "edge_type_overrides": {
            "description": f"按引用 ID 升级承重前提边类型，合法值 {sorted(ALLOWED_CLAIMED_EDGE_TYPES)}。",
        },
    },
    "propose_salvaged_lemma": {
        "self_contained_proof_md": {"minLength": 20, "description": "自包含局部引理命题与严密证明/验证正文。"},
        "scope_notes_md": {"description": "精确适用前提与边界条件说明。"},
    },
    "register_question_instrument": {
        "instrument_role": {"enum": sorted(ALLOWED_INSTRUMENT_ROLES)},
    },
    "resolve_works_ticket": {
        "resolution": {"enum": sorted(ALLOWED_TICKET_RESOLUTIONS)},
    },
}


def enrich_tool_definitions(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """为全量 46 个窄工具 JSON Schema 统一注入中文说明、权威枚举与内嵌对象结构。"""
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
