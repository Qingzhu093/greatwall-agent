"""GreatWall Agent v0.4 全量 46 窄 MCP 工具 JSON Schema 中文说明与权威枚举绑定（100% 同源 db_schema.py）。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .db.enums import (
    ALLOWED_ADAPTER_TYPES,
    ALLOWED_AUTHORITY_LEVELS,
    ALLOWED_CANDIDATE_TIERS,
    ALLOWED_CONFERENCE_SPEECH_ACTS,
    ALLOWED_CONVERGENCE_MODES,
    ALLOWED_HOLIDAY_OUTCOMES,
    ALLOWED_INTERNAL_SURVEY_SCOPES,
    ALLOWED_LEAD_KINDS,
    ALLOWED_LIBRARY_DETAIL_LEVELS,
    ALLOWED_MODERATE_DECISIONS,
    ALLOWED_PULL_LINEAGE_MODES,
    ALLOWED_SOURCE_ORIGINS,
    ALLOWED_SURVEY_KINDS,
    ALLOWED_TOOL_KINDS,
    ALLOWED_TREE_NEXT_ACTIONS,
    ALLOWED_TRIAGE_VERDICTS,
    ALLOWED_VERIFY_VERDICTS,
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
    "actions": "《研讨会公报》宏观组合治理动作列表（11 类正交动作）。",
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
        "note_md": {"minLength": 2, "description": "导师指导便签正文（倡导 <=4000 字 Markdown）。"},
        "update_tree_mandate": {"description": "传 family_id 时是否同步更新 method_families.latest_tree_mandate_md。"},
    },
    "chief_seed_branch": {
        "question_id": {"description": "目标子题编号（如 Q1）。"},
        "family_signature": {"description": "新学派核心机制签名（<=200 字）。"},
        "blueprint_md": {"minLength": 10, "description": "完整研究蓝图正文（倡导 <=8000 字）。"},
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
        "node_id": {"description": "explorer / lineage_companion 调用必填；conference_chair / library_verifier 调用可留空。"},
        "review_id": {"description": "library_verifier Stage 1 或 Stage 2 绑定审稿单号（宿主自动注入；Stage 2 物理剥离作者/学派血统）。"},
        "conference_id": {"description": "conference_chair 或参会态伴随传入当前 conference_id。"},
        "scope": {
            "enum": ["ALL", "EXTERNAL_R", "INTERNAL_L3", "INTERNAL_L2", "SURVEYS", "INSTRUMENTS"],
            "description": "索引范围：默认 ALL 返回全馆首屏轻索引；超首屏翻页时传单书架名称。",
        },
        "include_superseded": {"description": "是否展开已被新版取代的 SUPERSEDED 历史 L3 条目（默认 false）。"},
        "filter_text": {"description": "可选：中英/数学公式多词子串相关性筛选词（馆藏很少时留空直接读目录即可）。"},
        "offset": {"description": "可选：单书架超首屏翻页偏移量（默认 0）。"},
    },
    "get_library_entry": {
        "entry_id": {"description": "条目编号（R### / L3-### / L2-### / SURVEY-### 或 INST:<instrument_id>）。"},
        "node_id": {"description": "explorer / lineage_companion 调用必填；conference_chair / library_verifier 可留空。"},
        "review_id": {"description": "library_verifier Stage 1 或 Stage 2 绑定单号（Stage 2 自动脱敏并只读检出至盲审沙箱 .greatwall_library/<ID>/）。"},
        "conference_id": {"description": "conference_chair 或参会态伴随传入当前 conference_id（chair 克隆至专属只读沙箱 conference_sandboxes/<conf_id>/.greatwall_library/<ID>/；参会伴随克隆至原工作树 .greatwall_library/<ID>/；仅离树无沙箱角色返无损分页纯文本）。"},
        "body_offset": {"minimum": 0, "description": "无沙箱角色纯文本分页起始字符偏移（默认 0；续读传 next_body_offset）；有工作区/沙箱角色自动 Clone 落盘忽略此参数。"},
        "body_limit": {"minimum": 1000, "maximum": 36000, "description": "无沙箱角色单页最大字符数（默认 24000，硬上限 36000 防 Spill）。"},
    },
    "request_topic_survey": {
        "topic_slug": {"description": "专题短标识（如 geometry_bounds / spectral_gap），同子题不同专题多篇并存互不覆盖。"},
        "focus_md": {"minLength": 10, "description": "本次按需专题综述希望客观梳理或对比的科学子问题与关注焦点。"},
        "seed_entry_ids": {"description": "可选：建议重点精读的种子馆藏/外藏编号列表（如 ['L3-001', 'R002']）。"},
    },
    "pull_lineage": {
        "mode": {
            "enum": sorted(ALLOWED_PULL_LINEAGE_MODES),
            "description": "演化树 Pull 模式：tree（<10KB 多叉演化树图 + 完整 OPEN 待挖工单池 + 本树待决夜科学假说）| readme（单节点微仓库主页）| filter（按机制 topic 跨分叉筛选）| checkout（完整独立拷贝历史微仓库至本地目录 .greatwall_donors/<nid>/；探索期可写、研讨会主席与参会伴随只读隔离）。",
        },
        "family_id": {"description": "可选：默认当前本树 family_id；SYNTHESIS 跨树合体树全代特许双亲跨树，研讨会 conference_chair 与参会态伴随（传 conference_id）享有全院跨树只读查阅与检出权限。"},
        "conference_id": {"description": "研讨会主席（conference_chair）或参会态伴随（lineage_companion）跨树只读查阅/检出时传入当前活跃 conference_id。"},
        "target_node_id": {"description": "mode='readme' 或 'checkout' 时必填的目标节点 ID。"},
        "topic": {"description": "mode='filter' 时检索的具体机制标签或关键词。"},
        "rel_paths": {"description": "mode='checkout' 时可选指定检出的相对文件/目录路径列表（空数组默认原样克隆整座微仓库）。"},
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
            "description": "开局战略聚焦寄语（倡导 10–600 字：点明本代核心科学问题与本学派正交思想边界）。",
        },
        "claimed_lead_id": {"description": "可选：确认本节点预认领的 tree_frontier_leads.lead_id。"},
        "active_claim_md": {"description": "可选：本节点的在途探索焦点声明（向同树兄弟铲子公示防撞车）。"},
    },
    "record_reflection_and_unlock_pull": {
        "selected_categories": {
            "description": "可选兼容字段；本节点 37% 固定抽中的 2 个反思维度由内核自动固化登记，无需自选。",
        },
        "turns": {
            "minItems": 1,
            "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "answer": {"type": "string"},
                },
                "required": ["question", "answer"],
            },
        },
        "verdict_3state": {"enum": sorted(ALLOWED_VERDICT_3STATE)},
    },
    "submit_node_handoff": {
        "about_md": {
            "minLength": 10,
            "description": "必填（倡导 15–160 字）：节点微仓库完整一句话定位与核心结论（内核自动同步回填轻量徽章摘要）。",
        },
        "topics": {
            "minItems": 1,
            "maxItems": 5,
            "description": "必填（推荐 2–4 个）：具体底层数学/科学机制标签（严禁填写泛化空词 'general'）。",
        },
        "readme_md": {
            "description": "必填（倡导 300–3000 字）：自然学术散文撰写的节点微仓库 README。",
        },
        "evidence_grade": {"enum": sorted(ALLOWED_EVIDENCE_GRADES)},
        "curated_packages": {"description": "伴随导师自主核定 Push 入库节点微仓库的相对文件/目录路径清单（不限目录与后缀；纯理论无代码传 []；本次送审论文内核自动并入；仅受路径安全与超大纯数据物理防爆省略保护）。"},
        "tree_next_action": {
            "enum": sorted(ALLOWED_TREE_NEXT_ACTIONS),
            "description": "单树杈交班去向：CONTINUE | WAIT_FOR_LEMMA | CONCLUDE。",
        },
        "proposed_frontier_leads": {
            "description": "按实向本学派树写入 0–2 个待挖前沿（EXTEND / BACKTRACK_BRANCH / INTRA_MERGE / REVISE_MANUSCRIPT，回溯支持 clean_slate=true；若本支路确已走完或证伪请显式传 []，绝不硬凑）。",
            "items": {
                "type": "object",
                "properties": {
                    "lead_kind": {"type": "string", "enum": sorted(ALLOWED_LEAD_KINDS)},
                    "anchor_node_id": {"type": ["string", "null"]},
                    "secondary_node_ids": {"type": "array", "items": {"type": "string"}},
                    "target_review_id": {"type": ["string", "null"]},
                    "clean_slate": {"type": "boolean"},
                    "goal_md": {"type": "string"},
                    "priority": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 100,
                        "description": "全院统一 1–100 优先级（大数优先，默认 50）：45–60 标准顺延，65–80 明确高杠杆重点/成熟内融，85–100 原则上留给会议正式立项或必须打断排班的颠覆性插队，20–40 次优补点。",
                    },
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
        "round_no": {"minimum": 1, "maximum": 32, "description": "全局递增轮次（学术区与算力区共享连续计数，上限 32；前 2 轮全员强制，第 3 轮起真自由讨论）。"},
        "statement_md": {"minLength": 10, "description": "本轮学术/算力研讨发言正文（倡导 <=4000 字）。"},
        "speech_act": {"enum": sorted(ALLOWED_CONFERENCE_SPEECH_ACTS), "description": "发言类型动作枚举。"},
        "unverified_ideas": {"description": "微观探索中浮现但尚未及验证的高潜构想清单。"},
        "target_node_ids": {"description": "点名交锋、追问或拟议嫁接的参会代表节点 ID 列表（自由讨论阶段被点名的静坐代表将自动重新唤醒）。"},
        "reply_to_post_nos": {"description": "引用的看板帖子编号列表（对应作者在自由讨论阶段将自动重新唤醒）。"},
        "ready_to_converge": {"description": "自由讨论轮专属信号（默认 false，强制前 2 轮忽略）：仅当你确认针对你的质疑已答复完毕且对他人观点确无新增异议、愿静坐旁听时才设 true（绝非礼貌赞同）。"},
    },
    "read_conference_posts": {
        "section": {
            "enum": ["ALL", "ACADEMIC", "PORTFOLIO"],
            "description": "按大区筛选帖流：ALL（全部）| ACADEMIC（仅学术区）| PORTFOLIO（仅算力区）。",
        },
    },
    "moderate_conference_round": {
        "decision": {
            "enum": sorted(ALLOWED_MODERATE_DECISIONS),
            "description": "主持调度决策：CONTINUE_DEBATE（1–3 组独立焦点 focus_topics 点穴追辩：学术区 <=2 轮、算力区 <=1 轮）| ADVANCE_TO_PORTFOLIO（学术区专属：锁存学术纪要切入算力区，禁跳过算力区直收）| CONVERGE_TO_COMMUNIQUE（算力区专属：收敛进入 ADJUDICATING 签发公报）。",
        },
        "target_node_ids": {"description": "单焦点兼容字段：点名追问的 1–3 名参会节点 ID（多焦点请优先传 focus_topics）。"},
        "focus_md": {"description": "单焦点兼容字段：具体关键科学/算力争议质询（多焦点请优先传 focus_topics）。"},
        "minutes_md": {"description": "ADVANCE_TO_PORTFOLIO 或 CONVERGE_TO_COMMUNIQUE 时必填（>=30 字）：本大区共识/分歧与盲区纪要。"},
    },
    "publish_external_literature_card": {
        "outcome": {"enum": sorted(ALLOWED_SURVEY_OUTCOMES)},
        "read_depth": {"enum": [*sorted(ALLOWED_READ_DEPTHS), None]},
        "support_scope": {"enum": [*sorted(ALLOWED_SUPPORT_SCOPES), None]},
        "abstract_md": {"minLength": 60, "maxLength": 1500, "description": "文献高密度核心摘要（60–1500 字）。"},
    },
    "publish_topic_survey": {
        "topic_slug": {"description": "专题标识短语（会后全景地形图固定为 global_landscape；按需专题自定义如 geometry_bounds）；不同专题多篇并存互不覆盖，同专题迭代递增版本号。"},
        "survey_kind": {"enum": sorted(ALLOWED_SURVEY_KINDS), "description": "综述产出路径：ON_DEMAND_TOPIC（按需专题）| POST_CONFERENCE_SYNTHESIS（会后汇流）。"},
        "title": {"minLength": 4, "description": "专题综述标题（倡导 <=120 字，将自动展示于图书馆轻索引）。"},
        "one_line_summary": {"description": "一句话高信噪比摘要（倡导 <=200 字，将自动展示于图书馆轻索引，便于研究者决定是否按需精读）。"},
        "body_md": {
            "minLength": 10,
            "description": "独立专题综述正文（倡导 1500–8000 字；纯客观测绘，严禁下达路线指令）。",
        },
        "cited_entry_ids": {"description": "正文引用的在役 L3 / L2 / R### / SURVEY-### 条目编号列表。"},
        "conference_id": {"description": "可选：关联的研讨会 ID，自动写回 wave_conferences.linked_survey_id。"},
        "request_id": {"description": "可选：关联的按需专题综述请求单 req_id，自动核销该请求。"},
        "trigger_reason": {"description": "触发原因标识（如 RUN_TOPIC_SURVEY / ON_DEMAND_TOPIC_REQUEST / WAVE_ADJUDICATED）。"},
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
                "《研讨会公报》第三段 11 类正交组合治理动作数组（每项用 type 指定动作类型）："
                "SET_TREE_SLOTS(family_id, slot_quota) | "
                "PRUNE_BRANCH_TIP(node_id, reason, cancel_gap_ids?) | "
                "ARCHIVE_FAMILY(family_id, reason, salvage_audit?, salvage_node_ids?) | "
                "OPEN_NEW_TREE(mechanism_signature, orthogonal_contrast, slot_quota?, seed_goal_md?, requires?) | "
                "SPAWN_SYNTHESIS(primary_node_id, secondary_node_id, synthesis_goal_md, borrowed_slot_from?, target_family_id?, slot_quota?, requires?) | "
                "MANAGE_FRONTIER_POOL(op='DROP'|'REPRIORITIZE'|'SEED', lead_id|lead_ids|family_id, priority?, goal_md?, lead_kind?, anchor_node_id?, clean_slate?) | "
                "RESOLVE_HOLIDAY_BETS(node_id, resolution='PROMOTE_TO_LEAD'|'DISMISSED', target_family_id?, priority?, goal_md?, reason?；亦支持批量 items) | "
                "MANAGE_LEMMA_GAP(op='CREATE'|'PROMOTE_LOAD_BEARING'|'DEMOTE_NON_BLOCKING'|'CANCEL', gap_id|gap_ids 或 CREATE 时 formal_statement_md + gap_tier) | "
                "DISCRIMINATOR(description, target_node_ids?, instrument_id?) | "
                "CONVERGE_SUBPROBLEM(mode, summary_md, composite_entry_ids?；触发强制 PENDING_HUMAN_APPROVAL 等人类批复) | "
                "PAUSE_FOR_HUMAN(reason，AUTOPILOT 下禁用)。"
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
                    "target_family_id": {"type": "string", "description": "SPAWN_SYNTHESIS 或 RESOLVE_HOLIDAY_BETS 目标学派 ID。"},
                    "borrowed_slot_from": {"type": "string", "description": "SPAWN_SYNTHESIS 借调槽位的休耕母树 family_id（合体失败可原路退槽）。"},
                    "requires": {"type": "array", "items": {"type": "string"}, "description": "前置条件数组（仅允许 L3-### 或 OBS:<instrument_id>:PASS）。"},
                    "op": {
                        "type": "string",
                        "enum": [
                            "CREATE",
                            "PROMOTE_LOAD_BEARING",
                            "DEMOTE_NON_BLOCKING",
                            "CANCEL",
                            "DROP",
                            "REPRIORITIZE",
                            "SEED",
                            "PROMOTE_TO_LEAD",
                            "DISMISSED",
                        ],
                        "description": "子操作枚举：MANAGE_LEMMA_GAP(CREATE/PROMOTE_LOAD_BEARING/DEMOTE_NON_BLOCKING/CANCEL) | MANAGE_FRONTIER_POOL(DROP/REPRIORITIZE/SEED) | RESOLVE_HOLIDAY_BETS(PROMOTE_TO_LEAD/DISMISSED)。",
                    },
                    "lead_id": {"type": "string", "description": "MANAGE_FRONTIER_POOL(DROP/REPRIORITIZE) 目标单条工单 lead_id。"},
                    "lead_ids": {"type": "array", "items": {"type": "string"}, "description": "MANAGE_FRONTIER_POOL(DROP/REPRIORITIZE) 批量目标工单 lead_id 数组。"},
                    "priority": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 100,
                        "description": "全院统一 1–100 工单优先级（大数优先）：85–100 研讨会钦定高优立项/夜科学高优转正/紧急插队，65–80 强力推荐，45–60 标准顺延（伴随默认 50），20–40 次优备选，1–19 极低优候补。",
                    },
                    "goal_md": {"type": "string", "description": "MANAGE_FRONTIER_POOL(SEED) 或 RESOLVE_HOLIDAY_BETS(PROMOTE_TO_LEAD) 的任务目标描述。"},
                    "lead_kind": {"type": "string", "enum": sorted(ALLOWED_LEAD_KINDS), "description": "SEED 新工单类型（默认 EXTEND）。"},
                    "anchor_node_id": {"type": ["string", "null"], "description": "SEED 新工单可选锚定父节点 ID。"},
                    "clean_slate": {"type": "boolean", "description": "SEED 回溯或重开时是否建议空桌面起步。"},
                    "bet_node_id": {"type": "string", "description": "RESOLVE_HOLIDAY_BETS 兼容别名（推荐直接填 node_id）。"},
                    "resolution": {"type": "string", "enum": ["PROMOTE_TO_LEAD", "DISMISSED"], "description": "RESOLVE_HOLIDAY_BETS 裁决结论（PROMOTE_TO_LEAD | DISMISSED）。"},
                    "outcome": {"type": "string", "enum": ["PROMOTE_TO_LEAD", "DISMISSED"], "description": "RESOLVE_HOLIDAY_BETS 兼容别名（推荐填 resolution）。"},
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "node_id": {"type": "string"},
                                "bet_node_id": {"type": "string"},
                                "resolution": {"type": "string", "enum": ["PROMOTE_TO_LEAD", "DISMISSED"]},
                                "outcome": {"type": "string", "enum": ["PROMOTE_TO_LEAD", "DISMISSED"]},
                                "target_family_id": {"type": "string"},
                                "priority": {"type": "integer", "minimum": 1, "maximum": 100},
                                "goal_md": {"type": "string"},
                                "reason": {"type": "string"},
                            },
                            "additionalProperties": True,
                        },
                        "description": "RESOLVE_HOLIDAY_BETS 可选批量裁决数组。",
                    },
                    "gap_id": {"type": "string", "description": "MANAGE_LEMMA_GAP(PROMOTE/DEMOTE/CANCEL) 目标单条悬赏 ID（如 gap_005）。"},
                    "gap_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "MANAGE_LEMMA_GAP(PROMOTE/DEMOTE/CANCEL) 批量目标悬赏 ID 数组（可选替代 gap_id）。",
                    },
                    "formal_statement_md": {"type": "string", "description": "MANAGE_LEMMA_GAP(CREATE) 必填（>=12 字）：悬赏正式陈述。"},
                    "verification_spec_md": {"type": "string", "description": "MANAGE_LEMMA_GAP(CREATE) 可选：核验标准说明。"},
                    "gap_tier": {
                        "type": "string",
                        "enum": ["LOAD_BEARING", "NON_BLOCKING"],
                        "description": "MANAGE_LEMMA_GAP(CREATE) 悬赏层级，默认 LOAD_BEARING。",
                    },
                    "question_id": {"type": "string"},
                    "description": {"type": "string"},
                    "probe_requirement_md": {"type": "string"},
                    "instrument_id": {"type": "string"},
                    "target_node_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "DISCRIMINATOR 关联的节点 ID 列表（仅填写含已封存代码或可测产物的节点；若目标节点均为纯理论节点无产物，请改开 PAIN_POINT 通用分析仪器工单）。",
                    },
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
        "anomaly_or_analogy_md": {"minLength": 10, "description": "观察到的反常现象或跨领域隐喻（倡导 <=600 字）。"},
        "testable_hypothesis_md": {"minLength": 10, "description": "可证伪的新科学假说（倡导 <=500 字）。"},
        "falsification_experiment_md": {"minLength": 10, "description": "最小证伪判别实验方案（倡导 <=500 字）。"},
    },
    "get_works_engineering_queue": {
        "ticket_id": {"description": "可选：传入具体工单编号（如 tkt_xxx）直查该工单完整无截断描述与关联冻结快照路径；留空返回轻索引列表。"},
    },
    "upgrade_instrument_with_calibration": {
        "artifact_schema": {
            "enum": [
                "python_run",
                "raw_file",
                "raw_artifact",
                "json",
                "text",
                "markdown",
                "lean",
                "lean4",
                "counterexample_json",
                None,
            ],
            "description": "可选更新被测候选产物协议（python_run 为含 run(public_input) 的 Python 模块；raw_file/json/lean 等直传原始文件路径给 evaluate）。",
        },
        "default_spec": {
            "properties": {
                "public_input": {"type": "object", "additionalProperties": True},
                "interface_hint": {"type": "string"},
                "timeout_sec": {"type": "number"},
            },
            "additionalProperties": True,
            "description": "可选更新默认评估配置（public_input / interface_hint / timeout_sec）。",
        },
        "resolved_ticket_ids": {"description": "本次升版明确修复的 OPEN 工单编号（STAGE2_EVOLVE 下仅对健康 BENCHMARK_GATE 官方基准尺升版须绑真实故障或漏洞工单）。"},
        "upgrade_summary_md": {"description": "修复与校准回归说明。"},
    },
    "get_triage_manuscript_and_peers": {
        "paper_offset": {"minimum": 0, "description": "正文分页字符偏移（默认 0；长稿翻页时传 next_paper_offset）。"},
        "paper_limit": {"minimum": 1000, "maximum": 16000, "description": "单页最多返回正文字符数（硬上限 16000，确保单次回执 <28KB 防 Spill）。"},
    },
    "submit_stage1_triage_decision": {
        "triage_verdict": {
            "enum": sorted(ALLOWED_TRIAGE_VERDICTS),
            "description": "Stage 1 编辑部价值横评裁决：PASS_TO_VERIFY | REJECT_DUPLICATE | REJECT_LOW_VALUE。",
        },
        "novelty_score": {"minimum": 1, "maximum": 10, "description": "原创性 1–10（Assume-True 价值假设下穿透新造词汇评估机制增量）。"},
        "significance_score": {"minimum": 1, "maximum": 10, "description": "原题因果相关性与决策改变级价值 1–10（脱离原题的元审计一律 <=4）。"},
        "candidate_tier": {
            "enum": ["", *sorted(ALLOWED_CANDIDATE_TIERS)],
            "description": "PASS_TO_VERIFY 时必填：CORE_L3（须 N>=7 或 S>=7 且 S>=5）| TREE_VERIFIED（N<=6 且 S<=6，同样进 Stage 2 独立盲审）。",
        },
        "claims_to_verify": {
            "minItems": 1,
            "maxItems": 3,
            "description": "PASS_TO_VERIFY 时必填（1–3 条精确可证伪核心待验主张，交 Stage 2 盲化红队定向复验）。",
        },
        "triage_rationale_md": {"minLength": 10, "description": "编辑部价值横评依据（>=10 字）。"},
        "duplicate_of_entry_id": {"description": "REJECT_DUPLICATE 时必填：撞车的在役 CORE L3 条目编号。"},
    },
    "submit_stage2_verify_verdict": {
        "verify_verdict": {
            "enum": [*sorted(ALLOWED_VERIFY_VERDICTS), "ACCEPT", "REVISE"],
            "description": "Stage 2 盲化红队实证终裁：VERIFIED_FULL | VERIFIED_NARROWED | NEEDS_CRITICAL_FIX | REFUTED（Stage 3 终核仅接受 VERIFIED_FULL 或 NEEDS_CRITICAL_FIX）。",
        },
        "rigor_score": {"minimum": 1, "maximum": 10, "description": "红队独立复验严谨度分（VERIFIED_FULL: 7–10; VERIFIED_NARROWED: 6–10; NEEDS_CRITICAL_FIX: 4–6; REFUTED: 1–4）。"},
        "ledger_items": {
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "claim_id": {"type": "string", "description": "与 Stage 1 claims_to_verify 一一对应的命题编号（如 C1 / C2）。"},
                    "evidence_location_and_quote": {"type": "string"},
                    "sandbox_check_cmd_or_note": {"type": ["string", "null"]},
                    "is_verified": {"type": "boolean"},
                },
                "required": ["claim", "evidence_location_and_quote"],
            },
        },
        "narrowed_scope_still_substantive": {"description": "VERIFIED_NARROWED 专用：剥离越界后核心发现是否仍具实质突破性（false 则自动降级 VERIFIED_IN_TREE）。"},
        "salvage_target_md": {"description": "REFUTED 时可选（非空 >=15 字）：仅当废稿中确有可独立成立的局部引理/反例/方法值得抢救时填写（写清目标命题与成立边界），系统将在沉淀 L2 后自动挂出 1 轮 SALVAGE 退修单；无独立可捞价值则留空。"},
        "salvage_assessment_md": {"description": "兼容别名（等价于 salvage_target_md，新调用请优先使用 salvage_target_md）。"},
        "revision_requests": {
            "minItems": 1,
            "maxItems": 3,
            "items": {"type": "string"},
            "description": "NEEDS_CRITICAL_FIX 时必填（1–3 条致命硬伤，每条倡导 <=300 字）。",
        },
        "reviewer_comment_md": {"description": "公开审稿评语（入 CORE L3 固化为 PEER_REVIEW.md；VERIFIED_IN_TREE 回写源节点 verifier_receipt_md）。"},
        "confirmed_citations": {"description": "可选：经脱敏查阅中央馆藏/外藏核实成立的引用 ID（如 L3-### / R###），留空则自动承接原稿实存引用；严禁填入实验观测编号 Obs-###。"},
        "is_equivalent_reduction": {"description": "若本稿仅停留在等价未证难题归约则设为 true（禁标 FULL_GOAL）。"},
        "l3_entry_kind": {"enum": [*sorted(ALLOWED_L3_ENTRY_KINDS), None]},
        "goal_coverage": {"enum": [*sorted(ALLOWED_GOAL_COVERAGES), None]},
        "updates_baseline": {"description": "是否显著刷新当前子题最佳基准或主定理界。"},
        "record_refuted_scope_to_l2": {"description": "VERIFIED_NARROWED 时，若越界失灵区间属跨学派易踩反例，设为 true 同步沉淀 1 条 [L2]。"},
        "edge_type_overrides": {
            "additionalProperties": {"type": "string", "enum": sorted(ALLOWED_CLAIMED_EDGE_TYPES)},
            "description": f"按引用 ID 升级承重前提边类型，合法值 {sorted(ALLOWED_CLAIMED_EDGE_TYPES)}。",
        },
        "exploit_ticket_payload": {
            "properties": {
                "instrument_id": {"type": "string", "description": "存在评测漏洞的目标仪器 ID。"},
                "description": {"type": "string", "description": "评测漏洞机制与复现说明。"},
                "exploit_type": {"type": "string"},
                "repro_steps": {"type": "string"},
                "evidence": {"type": "string"},
                "fix_suggestion": {"type": "string"},
            },
            "additionalProperties": True,
            "description": "发现评测漏洞时同事务签发给科研仪器科的 EXPLOIT 工单负载。",
        },
    },
    "register_question_instrument": {
        "instrument_role": {"enum": ["", *sorted(ALLOWED_INSTRUMENT_ROLES)], "description": "兼容历史角色枚举（可与 tool_kind 二选一）。"},
        "tool_kind": {"enum": ["", *sorted(ALLOWED_TOOL_KINDS)], "description": "科学功能形态：ENV | ANALYZER | VERIFIER | TOOLKIT。"},
        "adapter_type": {"enum": sorted(ALLOWED_ADAPTER_TYPES), "description": "执行载体类型（默认 python_eval）。"},
        "source_origin": {"enum": sorted(ALLOWED_SOURCE_ORIGINS), "description": "工具来源归属（默认 WORKS_BUILT）。"},
        "authority_level": {"enum": sorted(ALLOWED_AUTHORITY_LEVELS), "description": "验收权威层级（默认 RESEARCH_TOOL；仅 Parse 0 显式指定官方尺时为 BENCHMARK_GATE）。"},
        "artifact_schema": {
            "enum": [
                "python_run",
                "raw_file",
                "raw_artifact",
                "json",
                "text",
                "markdown",
                "lean",
                "lean4",
                "counterexample_json",
            ],
            "description": "被测候选产物协议（python_run 为含 run(public_input) 的 Python 模块；raw_file/json/lean 等直传原始文件路径给 evaluate）。",
        },
        "default_spec": {
            "properties": {
                "public_input": {"type": "object", "additionalProperties": True},
                "interface_hint": {"type": "string"},
                "timeout_sec": {"type": "number"},
            },
            "additionalProperties": True,
            "description": "仪器默认评估配置对象（public_input / interface_hint / timeout_sec）。",
        },
    },
    "resolve_works_ticket": {
        "resolution": {"enum": sorted(ALLOWED_TICKET_RESOLUTIONS)},
    },
}


def enrich_tool_definitions(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """为全量 43 个窄工具 JSON Schema 统一注入中文说明、权威枚举与内嵌对象结构。"""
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
