# GreatWall Agent 全量数据模型、SQLite DDL、触发器与 42 工具契约参考手册（`v0.5.0`）

> **适用版本**：GreatWall Agent `v0.5.0`（`CONTRACTS_SCHEMA_VERSION = "0.4.3"` · 42 窄工具跨层契约 · 零新表 Phase 0 开放科学工具生态与 ACP 会话注册表）  
> **文档定位（权威施工参考）**：本文是 GreatWall Agent 数据库真相源与 MCP 工具接口的**全量权威参考手册**，涵盖 `core_python/mcp_server/db/` 与 `core_python/mcp_server/tool_registry.py` 的完整规范。阅读本文后，人类审阅者与开发协作者无需翻阅十余个源码文件，即可直接查明**全部 34 张纯净核心业务表的列级结构与状态机语义（已彻底退役对中文失效的 FTS5 虚表与 6 条同步触发器）、2 个只读视图、5 条纯业务防篡改硬约束触发器、零新表轻量文件契约（`phase0_ecosystem.json`、`acp_sessions.json`、`gateway_rpc_audit.jsonl`）、全院 8 类标准角色 × 42 个内核窄工具的精确参数签名与行为边界，以及从历史旧库到 `v0.5.0` 的幂等无损热迁移规程**。

---

## 目录

- [第一部分：数据库全景与全部 34 张表列级结构参考](#第一部分数据库全景与全部-34-张表列级结构参考)
- [第二部分：核心只读视图、5 条触发器与零新表轻量运行契约](#第二部分核心只读视图5-条触发器与零新表轻量运行契约)
- [第三部分：全院 8 角色 × 42 个内核窄工具全量精确契约表](#第三部分全院-8-角色--42-个内核窄工具全量精确契约表)
- [第四部分：存量旧库到 `v0.5.0` 幂等无损热迁移规程](#第四部分存量旧库到-v050-幂等无损热迁移规程)
- [第五部分：代码契约单一真源与 `v0.5.0` 同步核查清单](#第五部分代码契约单一真源与-v050-同步核查清单)

---

## 第一部分：数据库全景与全部 34 张表列级结构参考

标准初始化生成的 `$PLUGIN_DATA/workspaces/<ws_hash>/greatwall.db` 采用 SQLite WAL 模式，包含：**34 张纯净核心业务表 + 2 个只读视图 + 5 条纯业务硬约束触发器**（已彻底退役历史上对中文检索失效的 2 张 FTS5 虚表与 6 条同步触发器，统一采用类 GitHub 轻索引与中英公式多词子串相关性筛选）。

### 1.1 设施工程与人机总控域（14 张业务表）

| 表名 | 主键 | 核心业务列与关键枚举语义 |
| :--- | :--- | :--- |
| **`parse0_contract`** | `contract_id` (`'active'`) | `goal_and_completion_md`、`subquestions_json`、`question_order_json`、`initial_instruments_json`、`benchmark_gate_instruments_json`（可选，显式声明哪些子题挂接了 `BENCHMARK_GATE` 官方验收尺；纯数学与开放理论题可为空）、`seed_families_json`、`total_budget_json`、**三桶全显式并发真源**（`max_concurrent_workers` 桶 1 全局主线上限、`human_reserve_slots` 桶 2 总预备队上限、`max_revise_per_family` 桶 3 每树退修短槽上限）、**`model_routing_json`**（Parse 0 声明或 `chief_operate(set_model_routing)` 热更新的多模型异构路由策略 JSON）、`min_commitment_window_sec`、`delivery_spec_md`、`shared_inputs_json`、`stage1_works_checked`、`latest_spec_revision`、`latest_ruling_summary_md`、`ruling_fingerprint_sha256`、`autonomy_mode` (`AUTOPILOT \| WAVE_CONFIRM`)、`stage` (`STAGE1_PARSE0 \| STAGE2_EVOLVE \| STAGE3_CONSOLIDATE \| CLOSED_VERIFIED`)、`epoch_id` |
| **`subproblem_runtime_state`** | `question_id` | **`question_goal_md`**（单子题完整原文目标）、`priority_weight`、`max_active_branches`（主线槽上限 $M$）、`dispatch_policy`、`desired_state`、`dispatch_state`（`DISPATCHING \| PAUSED_SATURATED \| STOPPED_SOLVED \| CLOSED` 等）、`active_spec_revision`、`solved_entry_id`、`baseline_entry_id`、`baseline_metric_value`、`metric_direction`、`question_token_budget`、`spent_tokens`、`completed_waves`、`max_waves`、`completed_nodes_since_last_l3`（仅新增 `CORE L3` 清零）、`completed_nodes_since_last_conference`（退修纯叶子不计入）、`block_reason_code`、`dispatch_generation` |
| **`runtime_effects`** | `seq` | 持久化事务后 Outbox：`effect_key`、`kind`（含 `SPAWN_NODE_PAIR / DRAIN_NODE / CANCEL_SESSION / DELIVER_BRANCH_NOTE / WAKE_BLOCKED_BRANCH / RUN_TOPIC_SURVEY [兼容 REFRESH_ARCHIVE_MAP] / RUN_WAVE_CONFERENCE`）、`target_type`、`target_id`、`target_generation`、`external_handle_id`、`payload_json`、`status`、`owner_instance_id`、`claimed_at`、`lease_expires_at`（60 秒租约）、`superseded_by_seq`、`attempts`、`last_error` |
| **`operator_runtime_slots`** | `node_id` | 进程级实时占槽账本：`owner_id`、`launch_id`、`slot_tier`（`normal \| reserve \| chore_revise`）、`worker_exited`、`started_at` |
| **`run_arrangements`** | `arrangement_id` | 人类版本化运行安排栈：`arrangement_version`、`epoch_id`、`scope_type`、`target_id`、`patch_json`、`summary_md`、`ends_on_kind`、`expires_at`、`watch_node_ids_json`、`status`、`superseded_by_id`、`actor_source`、`op_id` |
| **`operation_receipts`** | `op_id` | 控制面操作四态诚实回执：`epoch_id`、`actor_source`、`command_kind`、`summary_md`、`status`（`SETTLED \| DRAINING \| PARTIAL_FAILED \| SUPERSEDED`）、`pending_targets_json`、`failed_items_json`、`superseded_by_op_id`、`origin_handback_id` |
| **`control_proposals`** | `proposal_id` | 高危控制操作审批单：`proposed_by`、`action_type`（`AMEND_RULING_DRAFT \| AUTHORIZE_PARTIAL_DELIVERY \| ADVANCE_EPOCH \| APPROVE_WAVE_VERDICT`）、`target_id`、`payload_json`、`rationale_md`、`status`、`approved_by_source` |
| **`node_interventions`** | `intervention_id` | 人类干预、SHA-256 改码对账、导师便签与祖先证伪预警：`node_id`、`question_id`、`action`、`actor_source`、`prev/curr_candidate_sha256`、`prev/curr_tools_sha256`、`artifact_dirty`、`cross_branch_note`、`details_json` |
| **`chief_pinned_notes`** | `note_id` | `gw_chief` 置顶备忘：`epoch_id`、`question_id`、`content_md`、`is_active` |
| **`handback_records`** | `handback_id` | 探索者越界转办单：`epoch_id`、`source_node_id`、`question_id`、`human_request_md`、`explorer_reason_md`、`origin_human_rpc_id`、`origin_human_mandate`、`status`、`resolved_op_id`、`resolution_summary_md` |
| **`compliance_alerts`** | `alert_id` | 题面口径歧义等合规告警：`stage`、`status`、`blocking_questions_json`、`notes` |
| **`project_closure_state`** | `id` (`1`) | Stage 3 交付状态：`status`（`OPEN \| DELIVERY_EXPORTED \| REVISION_REQUESTED \| CLOSED_VERIFIED`）、`delivery_mode`（`FULL \| PARTIAL_ON_BUDGET \| PARTIAL_ON_HUMAN_STOP`）、`latest_delivery_id`、`latest_delivery_sha256`、`frozen_delivery_dir_abs_path`、`verifier_audited_delivery_id`、`verifier_audited_delivery_sha256`、`verifier_final_audit_passed`、`verifier_revision_notes` |
| **`epoch_archives`** / **`saved_graph_queries`** | `epoch_id` / `query_name` | 跨纪元归档台账（`archive_abs_path`、`last_spec_revision`、`inherited_external_literature`、`inherited_instruments`）与内核预置只读统计视图 |

### 1.2 仪器科学工程域（6 张业务表）

| 表名 | 主键 | 核心业务列与关键枚举语义 |
| :--- | :--- | :--- |
| **`instruments`** | `(instrument_id, version)` | **开放科研工具与社区插件统一注册表**：<br>• 作用域与四维正交属性：`question_id`（具体子题或 `'ALL'` 全项目通用）、**`tool_kind`**（`ENV \| ANALYZER \| VERIFIER \| TOOLKIT`，兼容映射历史 `instrument_role`）、**`adapter_type`**（`python_eval \| cli_runner \| mcp_plugin \| toolkit_lib`）、**`source_origin`**（`WORKS_BUILT \| COMMUNITY_PLUGIN \| HUMAN_PROVIDED`）、**`authority_level`**（默认 **`RESEARCH_TOOL`**，仅 Parse 0 显式指定为官方验收尺时为 **`BENCHMARK_GATE`**）<br>• 运行与手册：`instrument_rel_path`、`frozen_snapshot_path`、`instrument_sha256`、`calibration_suite_rel_path`（分级健康自检/回归集）、`env_allowlist_json`（受控运行环境白名单）、`artifact_schema`、`plugin_protocol_version`、`default_spec_json`、`purpose_one_liner`、`usage_manual_md`<br>• 生命周期与健康：`health_status`（`HEALTHY \| UNHEALTHY`）、`consecutive_error_count`（$\ge 3$ 熔断）、`is_active`（一次性判别器结案即置 `0` 退役，历史手册仍可溯源） |
| **`observations`** | `obs_id` | **不可变科研实验记录本 `[Obs-###]`**：`question_id`、`branch_id`、`node_id`、`instrument_id`、`instrument_version`、`adapter_type`、`tier`（`official \| heavy`）、四元哈希（`candidate_entry_sha256 / tools_dir_sha256 / spec_sha256 / instrument_sha256` + `cache_key`）、**`frozen_code_snapshot_path`**、`stage_a_artifact_path`、`output_artifacts_json`（生成的图表/结构/证明日志等产物路径清单）、`revalidated_from_obs_id`、`obs_status`（`VALID_PASS \| MEASURED_REJECTION \| VALID_UNDECIDED \| CANDIDATE_ERROR \| INSTRUMENT_ERROR \| INFRA_ERROR \| PENDING_REVALIDATION \| SUPERSEDED_REVALIDATED \| INCOMPATIBLE`）、`tracks_json`、`details_text`、`linguistic_prediction`、`spec_json` |
| **`probe_diagnostic_logs`** | `probe_id` | 快速 `probe` 调试与诊断日志：`node_id`、`question_id`、`instrument_id`、`instrument_version`、`status`、`tracks_json`、`details_text` |
| **`async_eval_jobs`** | `job_id` | `heavy` 异步重计算作业：`obs_id`、`question_id`、`branch_id`、`node_id`、`instrument_id`、`instrument_version`、`artifact_snapshot_path`、`frozen_instrument_path`、`spec_snapshot_json`、`cache_key`、`linguistic_prediction`、`declared_refs_json`、`status`、`budget_charged`、`error_text` |
| **`pending_revalidation_queue`** | `queue_id` | 工具升版后的 Stage B 待重评队列：`obs_id`、`question_id`、`target_instrument_id`、`target_version`、`status` |
| **`works_engineering_queue`** | `ticket_id` | 五类工程工单：`question_id`、`ticket_type`（`INSTRUMENT_ERROR \| PAIN_POINT \| DUPLICATE_TOOL \| EXPLOIT \| DISCRIMINATOR`）、`instrument_id`、`target_node_ids_json`、`discriminator_eval_report_json`、`payload_json`、`status`（`OPEN \| RESOLVED \| DUPLICATE \| WONTFIX`）、`resolution_note`、`resolved_by_version` |

### 1.3 后勤与谱系工程域（6 张业务表）

| 表名 | 主键 | 核心业务列与关键枚举语义 |
| :--- | :--- | :--- |
| **`method_families`** | `family_id` | 学派谱系树：`question_id`、`mechanism_signature`（不可变基因）、`orthogonal_contrast`（不可变正交边界）、`declared_mechanism_signature_md`、`pinned_axioms_json`（历史兼容列默认 `'[]'`，业务协议已永久下线）、`family_status`（`ACTIVE \| BLOCKED \| ARCHIVED`）、`blocking_lemma`、`slot_quota`（`0` 为可逆休耕）、`protection_waves_left`、`latest_tree_mandate_md`、`donor_node_ids_json`、`donor_family_ids_json`、**`borrowed_slot_from`**（跨树合体向休耕母树借槽溯源，失败归档原路退槽） |
| **`tree_frontier_leads`** | `lead_id` | 树内待挖前沿池：`question_id`、`family_id`、`source_node_id`、`created_by_source`（`parse0_seed / companion / conference_communique / chief_human / verifier_revise / gap_fulfilled`）、`lead_kind`（`EXTEND \| BACKTRACK_BRANCH \| INTRA_MERGE \| SYNTHESIS_MERGE \| REVISE_MANUSCRIPT`；仅 `REVISE_MANUSCRIPT` 锁定为纯叶子任务）、**`revision_mode`**（`'' \| 'FIX' \| 'SALVAGE'`，不改 `CHECK` 约束即区分退修【修】与沉船【捞】）、`anchor_node_id`、`secondary_node_ids_json`、`target_review_id`、`requires_json`、`clean_slate`、`goal_md`、`priority`（伴随自拟夹紧 `1–100`；`gap_fulfilled=240`、`SYNTHESIS_MERGE=250`；退修硬分层 `CORE_L3 修=500+(N+S)*5 > TREE_VERIFIED 修=400+(N+S)*5 > SALVAGE 捞=300+(N+S)*5`）、`status`（`OPEN \| CLAIMED \| SUPERSEDED \| DROPPED \| DONE`）、`claimed_by_node_id` |
| **`lineage_nodes`** | `node_id` | **原生类 GitHub 节点微仓库主表**：<br>• 谱系、退修轨双列解耦与状态：`question_id / branch_id / family_id / parent_node_id`（退修叶专指代码承接基线）`/ origin_research_node_id`（永久指回最初正线科研源节点，供 `L3` 与 `Tree-Verified` 归属回挂）`/ revision_round (0\|1\|2) / revision_mode (''\|'FIX'\|'SALVAGE') / generation`（退修叶继承原正线代数不递增）`/ branch_kind (PURE\|PROTECTED\|SYNTHESIS\|HUMAN_SEEDED) / is_revise_leaf / is_human_reserve / node_status (EXPLORING\|AWAITING_TRIAGE\|PENDING_REVIEW\|ACTIVE_REVISING\|BLOCKED_L4B\|SEALED\|CLOSED\|RETIRED) / control_state / is_pruned / session_epoch_id / companion_session_id / briefing_sealed_at / pending_handoff_mode / pending_handoff_reason`<br>• 微仓库核心列：`spawn_guidance_md / explorer_summary_md / about_md / topics_json / readme_md / headline_summary / packages_json / active_claim_md / bound_obs_ids_json / candidate_rel_path / sanitized_code_diff_md`（跨父代目录级 Diff）`/ evidence_grade (NONE\|ARTIFACT_ONLY\|MEASURED)`<br>• 异步盲审回写列（封存锁豁免）：`tree_verified / verifier_receipt_md / verified_review_id`（多稿场景以 `review_queue.origin_research_node_id` 全量聚合不丢失）<br>• 时钟与节律列：`pressure_tokens / effective_context_window / assigned_model_json`（固化节点级异构底模与有效窗口，防 `resume` 漂移）`/ first_reflection_unlocked / reflections_json / holiday_prompt_id / holiday_bet_json / holiday_completed / peer_takeaways_json / pending_review_feedback_json / worktree_abs_path / retained_snapshot_abs_path` |
| **`lineage_dead_ends`** | `dead_end_id` | 全树共享死胡同：`question_id`、`branch_id`、`family_id`、`node_id`、`invalidates_ancestor_node_id`（触发同树兄弟实时排雷预警）、`category`（`SCIENTIFIC_REFUTATION \| IMPL_FAILURE \| ENV_FAILURE`）、`topics_json`（禁填 `'general'`）、`scope_condition_md`、`failure_mechanism_md`、`bound_obs_id` |
| **`epistemic_edges`** | `edge_id` | 全院知识与事实溯源边：`source_id`、`target_id`、`edge_track`（`FACT_LOG \| CLAIM_DECLARED`）、`edge_type`（`READ / RETRIEVED / USED_TOOL / MOUNTED_CAPSULE / REQUIRED_PREMISE / INDEPENDENT_SUPPORT / MOTIVATING_REF / INTRA_TREE_MERGE / SUPERSEDES`）、`session_id`、`metadata_json` |
| **`open_lemma_gaps`** | `gap_id` | 开放悬赏备忘池：`question_id`、`blocked_node_id`（可空）、`blocked_family_id`、`origin_review_id`、`created_by_source`、`formal_statement_md`、`verification_spec_md`、**`gap_tier`**（`NON_BLOCKING` 默认开放备忘 \| `LOAD_BEARING` 经会议/组合终核/总控升格的承重缺口）、`source_entry_id`、`status`（`OPEN \| FULFILLED \| CANCELLED`）、`fulfilled_by_entry_id` |

### 1.4 图书馆与评审工程域（8 张纯净业务表）

| 表名 | 主键 | 核心业务列与关键枚举语义 |
| :--- | :--- | :--- |
| **`external_literature_cards`** | `ref_id` | 外藏单卡单源 `[R###]`：`question_id`、`title`、`abstract_md`、`exact_preconditions_md`、`formulas_or_operators_md`、`read_depth`（`abstract_only \| specified_sections \| full_text`）、`support_scope`、`source_citation`、`is_unverified_external`（恒为 `1`） |
| **`survey_requests`** | `req_id` | 外藏脱敏查新队列：`question_id`、`node_id`、`topic_query`、`reason`、`deepen_ref_id`、`status`、`fulfilled_ref_id`、`fulfilled_ref_ids_json`、`resolution_note` |
| **`internal_research_ledger`** | `entry_id` | **纯净馆藏主表**：`question_id`、`ledger_type`（`L3_VERIFIED \| L2_FAILURE_RECORD`）、`l3_entry_kind`（`POS_THEOREM \| NEG_COUNTEREXAMPLE \| BARRIER_PROOF`）、`goal_coverage`（`FULL_GOAL \| PARTIAL_OR_LEMMA \| EQUIVALENT_REDUCTION`）、**`entry_tier`**（`CORE \| SUPERSEDED \| ''`）、`updates_baseline`、`superseded_by_entry_id`、`supersedes_ids_json`、`capsule_api_md`、`delivery_notes_md`、`verified_spec_revision`、`author_node_id / author_branch_id / author_family_id`（**Stage 2 查馆视图中物理脱敏剥离**）、`tags_json`、`cited_entries_json`、`rigor_score / novelty_score / significance_score / overall_score`、`reviewer_comment_md`、`l2_category`、`title / abstract_md / exact_verified_scope_md / exact_refuted_scope_md / body_proof_or_code_md`、`bound_obs_ids_json`、`capsule_dir_abs_path`、`capsule_manifest_json`、`verified_review_id`、`is_active`、`recheck_required` |
| **`review_queue`** | `review_id` | 颠倒双盲审队列：`question_id`、`source_node_id`（物理执笔/产出该份快照的节点）、**`origin_research_node_id`**（科研归属的最初正线节点，打通 5 代已审基线快车道与多稿回执聚合）、`source_type`（保留历史 `AUDITOR_SALVAGED_LEMMA` 兼容旧库）、`proposer_session_id`、`review_status`（`STAGE1_TRIAGE \| STAGE2_BLIND_VERIFY \| CLOSED_ACCEPTED \| CLOSED_TREE_VERIFIED \| CLOSED_REVISE \| CLOSED_LOW_VALUE \| CLOSED_REFUTED \| CLOSED_DUPLICATE`）、`candidate_tier`（`CORE_L3 \| TREE_VERIFIED`）、`manuscript_title`、`non_blocking`、`declared_citations_json`、`declared_supersedes_json`、`composite_entry_ids_json`、`rigor_score / novelty_score / significance_score`、`spec_revision`、`capsule_api_md`、`delivery_notes_md`、`bound_obs_ids_json`、`artifact_rel_path / artifact_snapshot_abs_path / manuscript_dir_rel_path / supporting_rel_paths_json`、`revises_review_id`（仅【修 `FIX`】继承母单跳过 S1）、**`salvaged_from_review_id`**（非空即沉船【捞 `SALVAGE`】稿，强制走 S1、新开 `manuscript_lineage_key` 且禁二次打捞）、**`salvage_target_md`**（Stage 2 判 `REFUTED` 时指出的可捞局部引理指示）、`manuscript_lineage_key`、`duplicate_of_entry_id`、`stage1_ledger_json`、`stage2_ledger_json`、`stage1_locked_at`、`final_locked_at`、`final_verdict`、`revision_requests_json` |
| **`library_surveys`** | `survey_id` (`SURVEY-###`) | **多篇独立专题综述与会议双纪要主表（互不覆盖）**：`question_id`、`topic_slug`（专题标识；双场会议中间接力使用 `wave_<W>_session1_memo` 详尽备忘录与 `wave_<W>_session1_brief` 轻导引）、`survey_kind`（`ON_DEMAND_TOPIC \| POST_CONFERENCE_SYNTHESIS`）、`revision`（同一 `topic_slug` 迭代递增）、`title`、`one_line_summary`（自动浮现于 `get_library_overview` 轻索引）、`body_md`（倡导 `1,500–8,000` 字 / 防爆熔断 `24,000` 字）、`cited_entry_ids_json`、`linked_conference_id`、`linked_request_id`、`status`（`ACTIVE \| SUPERSEDED`，其中 `*_session1_memo` 保持 `ACTIVE` 留馆，`*_session1_brief` 自动折为 `SUPERSEDED` 且均不覆写 `subproblem_archive_maps`）、`created_at` |
| **`topic_survey_requests`** | `req_id` | **按需专题综述请求队列（路径 A）**：`question_id`、`requester_role`、`requester_node_id`、`topic_slug`、`focus_md`、`seed_entry_ids_json`、`status`（`PENDING \| FULFILLED \| CANCELLED`）、`fulfilled_survey_id`、`created_at`、`updated_at` |
| **`subproblem_archive_maps`** | `map_id` | 历史兼容只读归档视图/过渡表（历史波次单篇综述在热迁移时自动无损导入 `library_surveys`；双场会议中间备忘录与轻导引严禁覆盖本表） |
| **`wave_conferences`** | `conference_id` | 宏观脉冲研讨会主表（默认 `dual_poster_council` 双场无主席海报会 × 三席算力制衡，向后兼容传统单主席模式）：`question_id`、`wave_no`、`status`（双场态：`SESSION1_R1_POSTERS \| SESSION1_R2_VISITING \| SESSION1_R3_CHECKOUT \| SESSION1_MINUTES \| SESSION2_R1_POSTERS \| SESSION2_R2_VISITING \| SESSION2_R3_CHECKOUT \| PORTFOLIO_COUNCIL \| ADJUDICATING \| PENDING_HUMAN_APPROVAL \| COMPLETED \| CANCELLED \| EXPIRED \| FAILED`；兼保留传统态 `ROUND_1_OPEN_POSTS / FREE_DISCUSSION / PORTFOLIO_DISCUSSION` 等）、`participant_nodes_json`（一线封存前线 + 客座学者与旁观算力顾问席位元数据）、`agenda_json`（轻量元数据，严禁嵌大账本）、`human_agenda_md`、`human_review_notes_md`、`critiques_ledger_json`、`board_state_json`（含 `conference_mode / r2_batches / visit_counts / session1_memo_md / session1_brief_md / posts` 等）、`minutes_md`、`peer_takeaways_json`、`communique_json`、`communique_public_md`、`linked_survey_id`、`chair_session_id`、`verdict_json`、`convergence_mode`、`synthesis_budget_nodes` |

---

## 第二部分：核心只读视图、5 条触发器与零新表轻量运行契约

### 2.1 2 个只读视图
1. **`v_library_mini_papers_catalog`**：从 `internal_research_ledger`（`is_active = 1`）实时投影纯净书架目录，按 `CORE` 置顶、`significance_score DESC`、`overall_score DESC`、`created_at DESC` 排序。
2. **`v_library_avoidance_radar`**：聚合 `L2_FAILURE_RECORD` 与 `BARRIER_PROOF / NEG_COUNTEREXAMPLE` 构成全院跨树避坑雷达。

### 2.2 全部 5 条纯业务硬约束触发器精确语义

| 触发器名称 | 挂载表 | 强制语义与防篡改边界 |
| :--- | :--- | :--- |
| **`trg_l3_require_verified_review`** | `internal_research_ledger` | **防伪第一红线**：禁止绕过双盲审向 `internal_research_ledger` 直接插入 `L3_VERIFIED`（必须关联 `review_queue` 中已核验通过且 `COALESCE(r.rigor_score, 0) >= 6` 的 `verified_review_id`） |
| **`trg_reviews_lock_stage1`** | `review_queue` | **Stage 1 价值横评防篡改锁**：Stage 1 一旦锁定（`stage1_locked_at IS NOT NULL`），永久禁止事后篡改 `stage1_ledger_json`、`novelty_score`、`significance_score` 与 `candidate_tier`（违者 `RAISE(ABORT, 'STAGE1_TRIAGE_IMMUTABLE')`），同时允许 Stage 2 独立写入 `rigor_score` 与 `stage2_ledger_json` |
| **`trg_nodes_lock_sealed_handoff`** | `lineage_nodes` | **微仓库封存锁（带精确豁免）**：节点封存（`briefing_sealed_at IS NOT NULL`）后锁死 `briefing_sealed_at / about_md / topics_json / readme_md / explorer_summary_md / headline_summary / bound_obs_ids_json / candidate_rel_path`（违者 `RAISE(ABORT, 'SEALED_HANDOFF_IMMUTABLE')`），**显式豁免 `tree_verified / verifier_receipt_md / verified_review_id`** 以支持异步回写 `[✅ Tree-Verified]` 徽章 |
| **`trg_obs_pending_reval_require_queue`** | `observations` | **重评一致性锁**：任何观测更新为 `PENDING_REVALIDATION` 时，强制要求 `pending_revalidation_queue` 中存在对应待重评记录 |
| **`trg_lineage_session_epoch`** | `lineage_nodes` | **纪元栅栏自动继承**：新节点插入时自动继承 `parse0_contract.epoch_id`，配合运行期校验阻断旧纪元残存会话写库 |

### 2.3 零新表轻量外置运行契约（不污染 34 张核心业务表）

核对库时按实际表名计数。第一组最后一行合列了 `epoch_archives` 和 `saved_graph_queries`。合计 14 + 6 + 6 + 8 = 34，排除 SQLite 内建的 `sqlite_sequence`。重启恢复时先定位工作区和纪元，再用 `review_id` 连接 `review_queue`、来源节点和收录记录。Stage 1 锁定的匿名清单随稿保存，Stage 2 的文件投影位于 `submission/CLAIMS_TO_VERIFY.md`。同一审稿编号下稿件可能已经修订，不能仅凭目录存在判定可沿用旧稿。宿主显示一轮完成也不能替代裁决回执和数据库终态。


为保持 SQLite 核心科研库表长期精干克制，开放科学插件清单、ACP 外部会话索引与动态网关审计采用**原子文件持久化**，零新增 SQLite 表：
1. **`phase0_ecosystem.json`**（位于 `$PLUGIN_DATA/workspaces/<ws_hash>/` 或工作区配置目录，由 `control_plane/phase0_ecosystem.py` 读写）：登记立项阶段挂载的外部标准科学 `mcp_servers`（含 `stdio/http` 传输、允许暴露的工具名白名单与授权角色）及标准 `agentskills.io` `skill_packs`（`SKILL.md` 目录）；对 `library_verifier`、`library_chronicler`、`external_surveyor` 三类封闭角色实施静态物理剔除，并经 `control_plane/{save_phase0_ecosystem, load_phase0_ecosystem, get_role_ecosystem_grants}` 暴露控制面原语。
2. **`acp_sessions.json`**（由 `runtime/trace_projection.py` 中 `AcpSessionRegistry` 原子读写）：持久化记录 `session_id → {harness, acp_session_id, role, model_id, cwd, clean_profile_dir, trace_jsonl_path, node_id}` 映射，支撑跨进程审计与诊断。
3. **`gateway_rpc_audit.jsonl`** 与 **`acp_traces/<session_id>.jsonl`**（由 `session_mcp_gateway.py` 与 `acp_driver.py` 追加写）：分别记录每次 MCP 工具调用的会话、角色、阶段、参数摘要、耗时与报错状态，以及逐事件的 ACP 流式思考段、完整工具输出正文与上下文水位，并统一经 `export_acp_trace_to_worktree()` 投影为工作台 `.greatwall_trace/{INDEX.md, trace.md}`。

---

## 第三部分：全院 8 角色 × 42 个内核窄工具全量精确契约表

下表按工程域与角色分组，**完整列出全部 42 个独立内核窄 MCP 工具**（参数后缀 `*` 表示必填；另加宿主级只读活动追踪工具 `chief_get_node_recent_activity`；对探索者与伴随调用声明了 `node_id` 的工具，宿主自动缺省注入当前 `nodeId`）。

### 3.1 探索、谱系与共享馆藏读取（9 个工具）

| 工具名 | 授权角色 | 精确参数签名（`*` 必填） | 核心职责与防呆边界 |
| :--- | :--- | :--- | :--- |
| **`run_isolated_eval`** | `explorer` | `node_id*, question_id*, instrument_id*, tier*[probe\|official\|heavy], artifact_rel_path*, linguistic_prediction*, declared_refs*, job_id` | 多适配器隔离工具调用入口（支持 `python_eval / cli_runner / mcp_plugin`）；`official/heavy` 必填 `>=5` 字事前预期并原子冻结快照与产出附件 |
| **`submit_holiday_bet`** | `explorer` | `node_id*, anomaly_or_analogy_md*, testable_hypothesis_md*, falsification_experiment_md*` | `62%` 夜科学只读漫游唯一写入入口，落盘 `holiday_bet_json` 后立即恢复写权 |
| **`handback_to_chief`** | `explorer` | `node_id*, question_id*, human_request_md*, reason*` | 人类直连子节点提出全局/跨树诉求时原样转办回 `gw_chief` |
| **`pull_lineage`** | `explorer`, `lineage_companion`, `conference_chair` | `node_id, conference_id, mode[tree\|readme\|filter\|checkout], family_id, target_node_id, topic, rel_paths, limit` | 类 GitHub 谱系四模式 Pull：`tree (<10KB，含完整 <=20 条 OPEN 工单池与本树待决夜科学假说)` / `readme (零脏列)` / `filter` / `checkout`（探索者与配对伴随落盘本地可写 `.greatwall_donors/<nid>/`；`conference_chair` 落盘 `conference_sandboxes/<conf_id>/.greatwall_donors/<nid>/`、参会态伴随落盘原只读工作树 `.greatwall_donors/<nid>/`，均以只读副本供原生 `read/glob/grep` 审阅） |
| **`get_library_overview`** | `explorer`, `lineage_companion`, `conference_chair`, `library_verifier`(S1 & S2脱敏) | `question_id*, node_id, review_id, conference_id, scope[ALL\|EXTERNAL_R\|INTERNAL_L3\|INTERNAL_L2\|SURVEYS\|INSTRUMENTS], include_superseded, filter_text, offset, limit` | **唯一类 GitHub 纯自动轻索引入口**（`<12KB` 不塞综述全文）：0–37% 温和裁剪仅呈题面、工具插件名录与外藏 `[R###]`；37%+/参会/审稿呈三书架紧凑目录与多篇专题综述 `[SURVEY-###]` 清单，支持按书架翻页、展开历史 `SUPERSEDED` 与中英公式多词筛选；Stage 2 调用时物理脱敏剥离作者/学派血统与总分 |
| **`get_library_entry`** | `explorer`, `lineage_companion`, `conference_chair`, `library_verifier`(S1 & S2脱敏) | `entry_id*, node_id, review_id, conference_id, detail_level[\|full\|summary_and_api], attachment_rel_path, mount_to_worktree` | 统一按需 `pull` 精读五类对象：`L3-###` / `L2-###` / `R###` / `SURVEY-###` / `INST:<id>`，原生附带 1-hop `related_entries`（`cites / cited_by / supersedes / superseded_by`）；挂载默认 `summary_and_api <=3.6KB`；Stage 2 物理脱敏剥离作者与学派字段 |
| **`request_literature_survey`** | `explorer`, `lineage_companion`, `conference_chair` | `question_id*, topic_query*, reason*, node_id, deepen_ref_id` | 提交脱敏外部学术查新单或定向全文深化 `[R###]` 卡 |
| **`request_topic_survey`** | `explorer`(37%+), `lineage_companion`, `conference_chair`, `gw_chief` | `question_id*, topic_slug*, focus_md*, seed_entry_ids, node_id` | **按需触发专题综述（路径 A）**：针对具体科学子领域或交叉主题发起异步专题综述请求并入队 `RUN_TOPIC_SURVEY` |
| **`submit_works_ticket`** | **全院 8 角色共享** | `question_id*, ticket_type*[INSTRUMENT_ERROR\|PAIN_POINT\|DUPLICATE_TOOL\|EXPLOIT\|DISCRIMINATOR], description*, instrument_id, target_node_ids` | 报修、申请新工具/社区插件接入或委托跨分支判别实验；拦截非科学文书伪工单；单会话限 2 单、同键合并 |

### 3.2 伴随导师专属工具（5 个工具）

| 工具名 | 授权角色 | 精确参数签名（`*` 必填） | 核心职责与防呆边界 |
| :--- | :--- | :--- | :--- |
| **`get_companion_context`** | `lineage_companion` | `branch_id*, node_id*, mode*[PRE_SPAWN\|REFLECT_37\|HANDOFF_SEAL\|CRASH_RECOVERY\|CONFERENCE_PARTICIPANT]` | 按阶段拉取专属紧凑视图；`PRE_SPAWN` 自动将本树（合体树为双亲）前辈两场会议完整《结账手记》无损投影至工作台本地只读文件 `.greatwall_donors/_wave_<W>_checkout_notes.md`，JSON 仅返轻量目录与路径（严防 50 KB Spill）；`REFLECT_37` 与 `HANDOFF_SEAL` 均内置 `<4KB` 类 `git status` 分层清洁清单 `worktree_inventory` |
| **`save_spawn_guidance`** | `lineage_companion` | `branch_id*, node_id*, focus_guidance_md*, active_claim_md, claimed_lead_id` | 开局写入战略聚焦寄语（倡导 `<=600` 字 / 熔断 `2,400` 字）与公示在途声明（历史 `pinned_axioms` 已下线静默忽略） |
| **`record_reflection_and_unlock_pull`** | `lineage_companion` | `node_id*, selected_categories*, turns*, verdict_3state*[MINIMAL_EXPERIMENT_NEXT\|NEED_CONTROL_GROUP\|SUFFICIENT_EVIDENCE\|PIVOT_CONSTRUCTIVE_BET], diagnosis_summary_md` | 校验 1–2 个不同反思维度（`S01–S11`，含 `S11` 范式忠实度与高风险跃迁）、1–2 轮真 P2P 问答（支持 `PIVOT_CONSTRUCTIVE_BET` 果断转向建设性赌注），解锁 `37%+` 全馆 `TIER_2` |
| **`submit_node_handoff`** | `lineage_companion` | `node_id*, branch_id*, question_id*, about_md*, topics*, readme_md*, evidence_grade*[ARTIFACT_ONLY\|MEASURED\|NONE], obs_ids*, dead_ends*, curated_packages, candidate_rel_path, is_empty_crash*, tool_pain_point, tree_next_action[CONTINUE\|WAIT_FOR_LEMMA\|CONCLUDE], proposed_frontier_leads(0..2), open_problem_ideas, blocking_gap_formal_statement, barrier_proof_md, holiday_bet_outcome, manuscript_submissions, acknowledged_review_ids, ambiguous_spec_alert_md` | `85% HANDOFF_SEAL` 原子封存微仓库（自主 `curated_packages` 锁外单次快照、`0..2` 零凑数与弹性前沿池 `max(12, slot_quota*6)`、归档权不下放单树挖空仅休耕 `slot_quota=0`、退修纯叶子三条暗道物理拦截、异步送审） |
| **`submit_conference_statement`** | `explorer`（封存只读 Fork）、`conference_chair`（客座学者 / 旁观算力顾问）、`lineage_companion`（兼容态） | `conference_id*, node_id*, round_no*(1–32), statement_md*, speech_act[POSTER\|VISIT_NOTE\|CHECKOUT\|PORTFOLIO_ADVICE\|PROPOSE_AND_SELF_AUDIT\|CRITIQUE_SEAM\|ENDORSE_AND_OFFER\|WARN_STREETLIGHT\|CONFIRM_TAKEAWAY], unverified_ideas, target_node_ids, reply_to_post_nos, ready_to_converge` | 双场无主席海报会（R1/R4 `POSTER`、R2/R5 微批次 `VISIT_NOTE`、R3/R6 `CHECKOUT`）与三席旁观算力顾问（`PORTFOLIO_ADVICE`）统一发言入口；兼容传统单主席双大区模式 |

### 3.3 颠倒双盲审稿官专属工具（4 个工具，正式下线 `propose_salvaged_lemma`）

| 工具名 | 授权角色 | 精确参数签名（`*` 必填） | 核心职责与防呆边界 |
| :--- | :--- | :--- | :--- |
| **`get_triage_manuscript_and_peers`** | `library_verifier` (Stage 1) | `review_id*, paper_offset(0), paper_limit(16000)` | Stage 1 零沙箱零终端只读分页拉取（`<28KB` 防 Spill），返回正文切片、原题目标与同题紧凑索引（含 `peer_core_l3 / peer_l2 / peer_surveys`） |
| **`submit_stage1_triage_decision`** | `library_verifier` (Stage 1) | `review_id*, question_id*, triage_verdict*[PASS_TO_VERIFY\|REJECT_DUPLICATE\|REJECT_LOW_VALUE], novelty_score*(1–10), significance_score*(1–10), triage_rationale_md*, candidate_tier[CORE_L3\|TREE_VERIFIED], claims_to_verify(1–3条), duplicate_of_entry_id, confirmed_supersedes_ids, fulfilled_gap_ids, delivery_notes_md, ambiguous_spec_alert_md` | 锁定 Stage 1 价值横评（`S <= 4` 硬拒 `CORE_L3`；`REJECT_DUPLICATE` 支持指向在役 `L3` 或 `L2`）；`PASS_TO_VERIFY` 送全新空白 Stage 2 真双盲沙箱；`REJECT_*` 零沙箱轻结案（水稿仅死于此） |
| **`get_blind_verify_sandbox`** | `library_verifier` (Stage 2) | `review_id*` | Stage 2 全新异会话双区盲沙箱装配（`<15KB` 轻回执，隐去作者/学派/源树与 Stage 1 评分分档，源码与校验文件二进制拷贝零篡改、`parent_baseline_readonly/` 物理排除节点内部 `README.md`，挂载 `CLAIMS_TO_VERIFY.md`、`INCREMENTAL_DIFF.md`、`OMITTED_LARGE_DATA.md`）或 Stage 3 冻结终核 |
| **`submit_stage2_verify_verdict`** | `library_verifier` (Stage 2) | `review_id*, verify_verdict*[VERIFIED_FULL\|VERIFIED_NARROWED\|NEEDS_CRITICAL_FIX\|REFUTED], question_id, ledger_items, rigor_score, l3_entry_kind, goal_coverage, updates_baseline, is_equivalent_reduction, narrowed_scope_still_substantive, record_refuted_scope_to_l2, title, abstract_md, exact_verified_scope_md, exact_refuted_scope_md, narrowed_l2_title, revision_requests(1–3条), salvage_target_md, salvage_assessment_md, reviewer_comment_md, tags, confirmed_citations, edge_type_overrides, exploit_ticket_payload, ambiguous_spec_alert_md` | Stage 2 红队实证终裁与极简三出口确定性合流：① 通过归属 `origin_research_node_id`；② `NEEDS_CRITICAL_FIX` 无论 `CORE_L3` 或 `TREE_VERIFIED` 均挂退修轨【修 `FIX`】（上限 `2/1` 轮）；③ `REFUTED` 先沉 `[L2]`，若填 `salvage_target_md` 且非二次打捞单则挂退修轨【捞 `SALVAGE`】（重投重走 Stage 1，上限 `1` 轮）；以及 Stage 3 冻结包一步终签 |

### 3.4 外藏采编、双路径专题综述、双场双纪要与三席算力治理（11 个工具）

| 工具名 | 授权角色 | 精确参数签名（`*` 必填） | 核心职责与防呆边界 |
| :--- | :--- | :--- | :--- |
| **`get_survey_requests`** | `external_surveyor` | `question_id*` | 拉取脱敏外部查新单（含 `deepen_ref_id` 定向深化单）与已有 `[R###]` 目录 |
| **`query_academic_sources`** | `external_surveyor` | `query, sources, arxiv_id, wikipedia_title, oa_url, max_results` | 受控内核级学术检索引擎（OpenAlex / arXiv / Crossref / Wikipedia，物理断内网） |
| **`publish_external_literature_card`** | `external_surveyor` | `outcome[CARD_PUBLISHED\|UNAVAILABLE_REPORT], ref_id, question_id*, title, abstract_md, exact_preconditions_md, formulas_or_operators_md, read_depth, support_scope, source_citation, fulfilled_request_ids, unavailable_reason_md` | 单卡单权威来源发布 `[R###]` 或诚实无解结案 |
| **`get_chronicler_snapshot`** | `library_chronicler` | `question_id*, conference_id, topic_slug, request_id` | 断网只读 `<28KB` 轻量快照（永久完整保留 `question_goal_md` 原文）：同专题上一版底稿、本波 `wave_delta`、全量紧凑索引、已发布专题综述清单、外藏覆盖度空白矩阵与关联研讨会楼层索引 |
| **`read_chronicler_items`** | `library_chronicler` | `question_id*, kind*[L3\|L2\|R\|GAP\|SURVEY], ids, offset, limit` | 按类型与编号分页无损精读馆藏条目完整正文（单次 `<36KB`，彻底根治 Spill；精读研讨会帖文统一用 `read_conference_posts`） |
| **`publish_topic_survey`** | `library_chronicler` | `question_id*, topic_slug*, survey_kind*[ON_DEMAND_TOPIC\|POST_CONFERENCE_SYNTHESIS], title*, one_line_summary*, body_md*, cited_entry_ids*, conference_id, request_id` | 发布或迭代独立专题综述 `[SURVEY-###]` 及双场中间双纪要（识别 `*_session1_memo` 以 `ACTIVE` 留馆暂不推进、识别 `*_session1_brief` 折叠 `SUPERSEDED` 且原子切入第二场，二者均不覆写 `subproblem_archive_maps`） |
| **`export_stage3_final_delivery`** | `library_chronicler` | `delivery_mode*[FULL\|PARTIAL_ON_BUDGET\|PARTIAL_ON_HUMAN_STOP], formal_paper_md*, selected_l3_ids_by_question*, remaining_gaps_by_question*, reproduction_candidate_nodes*` | 基于在役 `CORE L3` 导出终局五件套至外部不可变冻结目录并算整体 SHA-256 |
| **`get_conference_dossier`** | `conference_chair`（三席算力官与兼容主席） | `conference_id*` | 返回置顶 `<24KB` 零删减三卡 `hard_ledger`（并排呈名实对照、未实质检验外藏、`card3.full_goal_core_l3_ids`、`in_flight_core_pipeline_count`）、参会席位与专题综述清单及楼层索引 `posts_index` |
| **`read_conference_posts`** | `explorer`（封存只读 Fork）、`conference_chair`（客座学者/三席算力官）、`lineage_companion`、`library_chronicler` | `conference_id*, section[ALL\|ACADEMIC\|PORTFOLIO], post_nos, round_no, offset, limit` | 按场次、帖号或轮次分批无损精读海报、逛摊笔记、结账手记与算力建议全文（单次 `<36KB`，严守 R1/R4 与算力顾问背靠背盲发隔离） |
| **`moderate_conference_round`** | `conference_chair`（兼容单主席模式） | `conference_id*, decision*[CONTINUE_DEBATE\|ADVANCE_TO_PORTFOLIO\|CONVERGE_TO_COMMUNIQUE], focus_topics, target_node_ids, focus_md, minutes_md` | 向后兼容传统单主席双大区模式的阶段推进工具 |
| **`submit_conference_verdict`** | `conference_chair`（算力终裁官与兼容主席） | `conference_id*, actions*, rationale_md*, communique_public_md, tree_mandates, node_takeaways, human_review_notes_md, ambiguous_spec_alert_md` | 签发《算力裁决公报》（10 类正交核心动作含 `OPEN_NEW_TREE` 显式命名、新树/合体统一 2 波幼苗保护期 + 5 道 Pre-flight 含「有槽必有单」守恒 + 三阶段执行器；凡含 `CONVERGE_SUBPROBLEM` 哪怕 `AUTOPILOT` 也强制挂起 `PENDING_HUMAN_APPROVAL` 待人类审批） |

### 3.5 科研仪器科专属工具（5 个工具）

| 工具名 | 授权角色 | 精确参数签名（`*` 必填） | 核心职责与防呆边界 |
| :--- | :--- | :--- | :--- |
| **`get_works_engineering_queue`** | `works_engineer` | `question_id*, include_resolved, limit` | 拉取 `OPEN` 工单（含完整 `description` 与 `payload`）、熔断工具、待重评观测与调用计数 |
| **`register_question_instrument`** | `works_engineer` | `question_id*, instrument_id*, tool_kind*[ENV\|ANALYZER\|VERIFIER\|TOOLKIT], adapter_type[python_eval\|cli_runner\|mcp_plugin\|toolkit_lib], source_origin[WORKS_BUILT\|COMMUNITY_PLUGIN\|HUMAN_PROVIDED], instrument_rel_path*, purpose_one_liner*, usage_manual_md*, calibration_suite_rel_path, env_allowlist, artifact_schema, plugin_protocol_version, default_spec` | 注册新科研工具、社区插件适配或共享领域代码库（`tool_kind="TOOLKIT"`，默认 `authority_level='RESEARCH_TOOL'`；按形态执行分级健康自检/正反例回归；全类必填《工具使用手册》；兼容历史 `instrument_role` 入参） |
| **`upgrade_instrument_with_calibration`** | `works_engineer` | `question_id*, instrument_id*, new_instrument_rel_path*, calibration_suite_rel_path, purpose_one_liner, usage_manual_md*, env_allowlist, artifact_schema, default_spec, resolved_ticket_ids, upgrade_summary_md` | 自检通过后升版工具；`STAGE2_EVOLVE` 下健康 `BENCHMARK_GATE` 必绑 `INSTRUMENT_ERROR/EXPLOIT` 工单；自动触发旧观测 `PENDING_REVALIDATION` |
| **`recompute_stage_b_only`** | `works_engineer` | `obs_id*, question_id*` | 读取持久化原始产物按新版工具诚实重评（不兼容标 `INCOMPATIBLE`） |
| **`resolve_works_ticket`** | `works_engineer` | `ticket_id*, resolution*[RESOLVED\|DUPLICATE\|WONTFIX], resolution_note*, instrument_id, target_node_ids` | 显式结案工单；`DISCRIMINATOR` 工单带冻结快照直测生成对比报告并自动退役专属一次性 `ANALYZER`（`is_active=0`） |

### 3.6 常驻科研总控 `gw_chief` 专属工具（8 个工具）

| 工具名 | 授权角色 | 精确参数签名（`*` 必填） | 核心职责与防呆边界 |
| :--- | :--- | :--- | :--- |
| **`chief_get_overview_snapshot`** | `gw_chief` | `question_id` | 轻量全局总览：自主档位、各题进展、学派演化森林、待批提案与活跃研讨会 |
| **`chief_trace_entity`** | `gw_chief` | `entity_type*[question\|family\|node\|review\|entry\|conference\|proposal\|gap\|obs], entity_id*` | 强外键 Chain of Recall 九类实体下钻查账 |
| **`chief_read`** | `gw_chief` | `resource*, offset, limit` | UTF-16 分页只读单对象（`contract / question/<Q>/dashboard / survey/<id> / node/<id>/(readme\|summary\|transcript) / conference/<cid>/(communique\|board) / entry/<id>/capsule/<rel> / INST:<id>` 等） |
| **`chief_preview_impact`** | `gw_chief` | `preview_kind*[run_arrangement\|ruling_amendment\|avoidance_check\|wave_verdict\|subproblem_budget], arrangement, question_id, query_text, target_id` | 零副作用预演，支撑 Plan-First 先议后行 |
| **`chief_operate`** | `gw_chief` | `operation*[19 枚举: init_or_update_parse0\|set_model_routing\|apply_arrangement\|revoke_arrangement\|node_intervene\|family_manage\|prune_tip\|inject_frontier_lead\|spawn_synthesis_tree\|open_wave_conference\|inject_conference_agenda\|approve_wave_verdict\|subproblem_govern\|review_remedy\|submit_ticket\|cancel_ticket\|request_survey\|recover_queue\|pin_note], arrangement, arrangements, node_action, handback_id, details` | 人类当面授权下执行立项、热切异构模型路由（`set_model_routing`）、调槽、剪枝、插前沿、合体、召会、带补丁批公报、复审救济与队列恢复，产出四态 `operation_receipts` |
| **`chief_send_branch_note`** | `gw_chief` | `note_md*, node_id, family_id, update_tree_mandate` | 定点投递单节点或整树广播导师便签（可选更新 `latest_tree_mandate_md`） |
| **`chief_seed_branch`** | `gw_chief` | `question_id*, family_signature*, blueprint_md*, orthogonal_contrast*, slot_quota, target_family_id` | 按人类蓝图新建正交树或注入高优前沿并动用**总预备队槽位**立即点火（一等公民自由演化） |
| **`chief_propose_control_action`** | `gw_chief` | `action_type*[AMEND_RULING_DRAFT\|AUTHORIZE_PARTIAL_DELIVERY\|ADVANCE_EPOCH\|APPROVE_WAVE_VERDICT], target_id*, payload, rationale_md*, human_action_question` | 将重大宪章级决策整理为带 `Executive Diff` 的 `control_proposals` 审批卡待人类落签 |

*(精确核计：`9 + 5 + 4 + 11 + 5 + 8 = 42` 个独立内核窄工具，另加宿主级 `chief_get_node_recent_activity`。)*

---

## 第四部分：存量旧库到 `v0.5.0` 幂等无损热迁移规程

`init_database_schema(conn)`（[`core_python/mcp_server/db/migrations.py`](../../greatwall-v6up/core_python/mcp_server/db/migrations.py)）启动时全自动幂等执行，支持从任意历史存量库（`v0.2.0 / v0.3.x / v0.4.0–v0.4.4`）无损升级至 **`v0.5.0`**（`v0.4.4 → v0.5.0` 保持 34 张业务表结构完全向后兼容，零破坏性改表）：

1. **清理历史 FTS5 遗产**：幂等卸除历史残留的 6 条 FTS5 同步触发器与 2 张对中文失效的 FTS5 虚表（`external_literature_fts`、`internal_research_fts`），瘦身为纯净 34 张业务表；
2. **多篇专题综述无损升维**：新建 `library_surveys` 与 `topic_survey_requests`，将历史 `subproblem_archive_maps` 中的各版综述记录自动转换迁入 `library_surveys`（按 `POST_CONFERENCE_SYNTHESIS` 保留完整历史正文、引用清单与关联研讨会编号，绝不丢数据）；
3. **开放科研工具正交列无损补齐**：为 `instruments` 幂等补增 `tool_kind`（按 `VERDICT→VERIFIER / ENV→ENV / PROBE→ANALYZER` 回填）、`adapter_type`（默认 `python_eval`）、`source_origin`（默认 `WORKS_BUILT`）、`authority_level`（默认 `RESEARCH_TOOL`）与 `env_allowlist_json`；为 `observations` 补增 `adapter_type` 与 `output_artifacts_json`；为 `parse0_contract` 补增 `benchmark_gate_instruments_json`；
4. **研讨会状态机无损扩展（覆盖双场海报态与传统双大区态）**：若存量旧库 `wave_conferences` 表 `CHECK` 约束尚未包含 `SESSION1_R1_POSTERS .. PORTFOLIO_COUNCIL` 或 `PORTFOLIO_DISCUSSION` 等状态，热迁移原子重建表保留全部历史记录并放宽约束；
5. **零表重建增量热迁移**：通过幂等 `ALTER TABLE ADD COLUMN` 依次为 `parse0_contract` 补 `max_concurrent_workers` 与 `model_routing_json`、为 `lineage_nodes` 补 `origin_research_node_id / revision_round / revision_mode / assigned_model_json`、为 `review_queue` 补 `origin_research_node_id / salvaged_from_review_id / salvage_target_md`、为 `tree_frontier_leads` 补 `revision_mode`，自动幂等回填历史行；**0 新表、5 条触发器零破坏**；
6. **视图、触发器与完整性强制断言**：重建 2 个只读视图与 5 条纯业务硬约束触发器，最终执行 `PRAGMA foreign_key_check` 与 `PRAGMA integrity_check` 断言 0 违例。

---

## 第五部分：代码契约单一真源与 `v0.5.0` 同步核查清单

> [!NOTE]
> **`v0.5.0` 已落地的契约单一真源核查清单**：
> 1. `core_python/mcp_server/db/` 净室 34 张业务表 + 2 视图 + 5 条业务硬触发器；外置 `phase0_ecosystem.json`、`acp_sessions.json` 与 `gateway_rpc_audit.jsonl` 保持零新表持久化；
> 2. `tool_registry.py`：`EXPECTED_TOOL_COUNT = 42`（跨 DSH `stdio` 插件与 Per-Session 动态 HTTP/SSE MCP 网关共用同一份 Schema 真源；外部科学 MCP 工具通过网关按角色白名单动态合入开放角色工具列表、对封闭角色物理剔除）；
> 3. 执行 `node greatwall-v6up/dsh_plugin/tools/build_contracts.mjs` 重新生成 `contracts.generated.json`；
> 4. 运行 `python -m unittest discover -s tests -p "test_*.py"`（覆盖 `test_architecture_contracts.py`、P1/P2/P3 全量回归、单文件 `< 900` 行红线与无环导入）、`npm test` 与 `npm run doctor` 验证 100% 全绿。
