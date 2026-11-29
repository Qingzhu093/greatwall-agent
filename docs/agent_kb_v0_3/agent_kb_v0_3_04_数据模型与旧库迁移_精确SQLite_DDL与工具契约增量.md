# 知识卡 04（`v0.3.3` 权威定稿）：全量数据模型、精确 SQLite DDL、无损热迁移与 8 角色窄工具契约

> **权威基线**：本文件与根目录 [`ARCHITECTURE.md`](../../ARCHITECTURE.md) 及四篇子系统架构论文（`ARCH_PAPER_01`–`04`）100% 严密对齐，完整定义 **多游标学派谱系树（`method_families` + `tree_frontier_leads` + `lineage_nodes`）、不可变微型论文胶囊（`library_capsules/`）、无字数电报限制的《研讨会公报（Wave Communiqué）》数据模型、存量旧库幂等无损热迁移流水线、4 条防篡改硬触发器 + 1 条纪元继承触发器**，以及 **`CONTRACTS_SCHEMA_VERSION = "0.3.3"` 全院 8 角色 × 44 个内核 MCP 窄工具精确契约（含 `gw_chief` 全套人机协同扩权）**。

---

## 一、核心物理表全景总索引与兼容字段语义映射

### 1.1 核心物理表总表（兼容存量库 + 新增 `tree_frontier_leads`）

| 所属子系统 | 物理表名 | 主键 | 核心职责与 `v0.3.3` 演进要点 |
| :--- | :--- | :--- | :--- |
| **一、设施工程** | `parse0_contract` | `contract_id` | 立项契约、子题原始完成判据、`seed_families_json`、`question_order_json`、纪元 `epoch_id` |
| | `subproblem_runtime_state` | `question_id` | 子题最大并发铲子上限 `max_active_branches`、权重、生效口径与三道停工锁 |
| | `runtime_effects` | `seq` | 60 秒租约并发事务后副作用 Outbox 队列 |
| | `node_interventions` | `intervention_id` | 人工接管让权、SHA-256 改码对账、单节点/整树指导便签与实时预警审计表 |
| | `control_proposals` | `proposal_id` | 高危控制操作双端幂等审批单（带 Executive Diff 摘要） |
| | `run_arrangements` / `operation_receipts` | `arrangement_id` / `op_id` | 版本化人类运行安排栈与四态诚实操作回执 |
| | `chief_pinned_notes` / `handback_records` | `note_id` / `handback_id` | 总控置顶共识备忘与带人类凭证的子节点越界转办单 |
| | `operator_runtime_slots` / `epoch_archives` | `node_id` / `epoch_id` | 进程级真实占槽账本与跨纪元归档台账 |
| | `compliance_alerts` / `project_closure_state` | `alert_id` / `id` | 口径歧义结构化上浮告警（直通 `gw_chief` 置顶卡）与 Stage 3 不可变冻结交付状态 |
| | *(只读兼容保留)* `saved_graph_queries` | `query_name` | 仅承载内核预置固定只读统计视图，不再向模型暴露动态 SQL 注册 |
| **二、仪器科学工程** | `instruments` | `(instrument_id, version)` | `VERDICT / PROBE / ENV` 注册、版本源码快照与隐藏校准集路径 |
| | `observations` | `obs_id` | 正式观测收据（含四元复合哈希与 **`frozen_code_snapshot_path`**） |
| | `probe_diagnostic_logs` / `async_eval_jobs` | `probe_id` / `job_id` | 快速 `probe` 诊断日志与 `heavy` 异步评测队列 |
| | `pending_revalidation_queue` / `works_engineering_queue` | `queue_id` / `ticket_id` | Stage B 待重评队列与含精确 `resolution_note` 的五类工单表 |
| **三、后勤与谱系工程** | **`method_families`** | `family_id` | **学派谱系树主表（新增 `slot_quota`、`protection_waves_left`、`latest_tree_mandate_md`、`donor_node_ids_json`）** |
| | **`tree_frontier_leads`** *(v0.3.3 新增)* | `lead_id` | **本树待挖前沿池（支撑顺延、回溯分叉、`0%` 树内融合、退修认领与 `gw_chief` 人工点穴）** |
| | **`lineage_nodes`** | `node_id` | **树节点表（每活跃节点独占 `worktrees/<node_id>/`；新增 `active_claim_md`、`intra_merge_node_ids_json`、`is_pruned`）** |
| | `lineage_dead_ends` | `dead_end_id` | 学派树共享死胡同表（新增 `family_id`、`invalidates_ancestor_node_id`） |
| | `lineage_briefings` | `briefing_id` | 五段式定额行前看板（上限放宽至 **`total_chars <= 8000`**，严格按 `node_id / parent_node_id` 精确寻址） |
| | `epistemic_edges` | `edge_id` | 事实读取边、承重引用边、胶囊挂载边（`MOUNTED_CAPSULE`）与树内融合边（`INTRA_TREE_MERGE`） |
| | `open_lemma_gaps` | `gap_id` | 定理级缺失引理公共悬赏榜（**`blocked_node_id` 升级为可空**，支撑组合终核写缺口与总控人工维护） |
| **四、图书馆与评审** | `external_literature_cards` *(+FTS5)* / `survey_requests` | `ref_id` / `req_id` | 外藏公开参考卡 `[R###]` 与脱敏外网查新队列 |
| | **`internal_research_ledger`** *(+FTS5)* | `entry_id` | **馆藏微型论文与避坑库（新增不可变胶囊 `capsule_dir_abs_path` 与 `capsule_manifest_json`）** |
| | **`review_queue`** | `review_id` | **双阶段三维盲审队列（新增 `manuscript_dir_rel_path`、`revises_review_id`、`manuscript_lineage_key`、`feedback_consumed_at`、`chief_audit_focus_md`）** |
| | **`internal_survey_requests`** | `survey_req_id` | **按需院内零外网专题文献综述表（`report_md` 放宽至 `<= 16000` 字）** |
| | **`wave_conferences`** | `conference_id` | **脉冲研讨会与《研讨会公报》表（新状态机 + `board_state_json` + 无字数限制 `communique_public_md / communique_json`）** |
| *(历史只读保留)* | `subproblem_living_surveys` | `survey_id` | 旧版四栏总览历史存档表（`v0.3.3` 已下架 `publish_living_survey`，`get_living_survey` 升级为纯 SQL 确定性状态盘） |

### 1.2 历史 `branch_*` 命名在多游标谱系树下的精确语义映射

为保证存量数据库热迁移零破坏，保留部分物理列名与工具名中的 `branch` 字样，其 `v0.3.3` 权威语义如下：
1. **`subproblem_runtime_state.max_active_branches`**：物理代表该子题允许同时运行的**最大并发活跃铲子总数 $M$**（满足子题下各活跃树 $\sum k_i \le M$）。
2. **`lineage_nodes.branch_id` & `lineage_briefings.branch_id`**：退化为创建该树杈时的谱系路径标签（默认取 `f"{family_id}:{root_or_fork_id}"`），仅作展示追踪；**一切父代看板回溯、代码底座继承与权限校验一律严格按 `family_id` 与 `parent_node_id`（`anchor_node_id`）精确寻址，严禁再按 `WHERE branch_id = ? ORDER BY created_at DESC` 盲取最新行**（杜绝同树多把并发铲子看板互相串台）。
3. **`chief_seed_branch`**：物理含义升级为**按人类蓝图新建一棵正交学派树 `method_family`（或向指定已有树注入高优种子节点）并动用 `+1` 人类优先保留槽立即拉起首把铲子**。
4. **`chief_send_branch_note`**：升级支持单节点 `node_id` 投递或按 `family_id` **整树广播**（同步更新 `method_families.latest_tree_mandate_md` 并实时推送给本树所有在途铲子）。

---

## 二、`v0.3.3` 新增表、增量列与约束升级精确 SQLite DDL

### 2.1 新增表：`tree_frontier_leads`（多游标学派树待挖前沿池）

```sql
CREATE TABLE IF NOT EXISTS tree_frontier_leads (
    lead_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    family_id TEXT NOT NULL REFERENCES method_families(family_id),
    source_node_id TEXT REFERENCES lineage_nodes(node_id),
    created_by_source TEXT NOT NULL DEFAULT 'companion'
        CHECK(created_by_source IN ('parse0_seed', 'companion', 'conference_communique', 'chief_human')),
    lead_kind TEXT NOT NULL DEFAULT 'EXTEND'
        CHECK(lead_kind IN ('EXTEND', 'BACKTRACK_BRANCH', 'INTRA_MERGE', 'REVISE_MANUSCRIPT')),
    anchor_node_id TEXT REFERENCES lineage_nodes(node_id),        -- 挂载父节点快照起点（初代种子可为 NULL）
    secondary_node_ids_json TEXT NOT NULL DEFAULT '[]',           -- 0% 树内融合吸收的同树兄弟节点 ID 列表
    target_review_id TEXT REFERENCES review_queue(review_id),     -- REVISE_MANUSCRIPT 关联退修单
    goal_md TEXT NOT NULL,                                        -- 具体待挖子方向与占坑目标描述
    priority INTEGER NOT NULL DEFAULT 100,                        -- chief_human 默认 300 置顶优先认领
    status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK(status IN ('OPEN', 'CLAIMED', 'DONE', 'DROPPED')),
    claimed_by_node_id TEXT REFERENCES lineage_nodes(node_id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tree_leads_fam_status
    ON tree_frontier_leads(family_id, status, priority DESC, created_at ASC);
```

### 2.2 存量核心表幂等新增列（`ALTER TABLE ADD COLUMN`）

```sql
-- 1. method_families：升级为一等公民学派谱系树（并发铲子配额、波次保护期、树级公报委任状与双亲供体）
ALTER TABLE method_families ADD COLUMN slot_quota INTEGER NOT NULL DEFAULT 1;
ALTER TABLE method_families ADD COLUMN protection_waves_left INTEGER NOT NULL DEFAULT 1;
ALTER TABLE method_families ADD COLUMN latest_tree_mandate_md TEXT NOT NULL DEFAULT '';
ALTER TABLE method_families ADD COLUMN donor_node_ids_json TEXT NOT NULL DEFAULT '[]';

-- 2. lineage_nodes：在途占坑声明、0% 树内融合源节点与反路灯定点剪枝标记
ALTER TABLE lineage_nodes ADD COLUMN active_claim_md TEXT NOT NULL DEFAULT '';
ALTER TABLE lineage_nodes ADD COLUMN intra_merge_node_ids_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE lineage_nodes ADD COLUMN is_pruned INTEGER NOT NULL DEFAULT 0;

-- 3. lineage_dead_ends：全树共享归属与共同祖先证伪实时预警指针
ALTER TABLE lineage_dead_ends ADD COLUMN family_id TEXT NOT NULL DEFAULT '';
ALTER TABLE lineage_dead_ends ADD COLUMN invalidates_ancestor_node_id TEXT;

-- 4. review_queue：微型论文包目录 + 异步退修链追踪 + 显式消费时间戳 + 总控独立复审焦点
ALTER TABLE review_queue ADD COLUMN manuscript_dir_rel_path TEXT NOT NULL DEFAULT '';
ALTER TABLE review_queue ADD COLUMN supporting_rel_paths_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE review_queue ADD COLUMN revises_review_id TEXT NOT NULL DEFAULT '';
ALTER TABLE review_queue ADD COLUMN manuscript_lineage_key TEXT NOT NULL DEFAULT '';
ALTER TABLE review_queue ADD COLUMN feedback_consumed_at TEXT;
ALTER TABLE review_queue ADD COLUMN chief_audit_focus_md TEXT NOT NULL DEFAULT '';

-- 5. internal_research_ledger：不可变微型论文胶囊路径与 SHA-256 文件清单
ALTER TABLE internal_research_ledger ADD COLUMN capsule_dir_abs_path TEXT NOT NULL DEFAULT '';
ALTER TABLE internal_research_ledger ADD COLUMN capsule_manifest_json TEXT NOT NULL DEFAULT '{}';

-- 6. wave_conferences：去中心化共享看板状态与三段式《研讨会公报》
ALTER TABLE wave_conferences ADD COLUMN board_state_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE wave_conferences ADD COLUMN communique_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE wave_conferences ADD COLUMN communique_public_md TEXT NOT NULL DEFAULT '';
```

### 2.3 五张核心表约束无损升级（`_rebuild_table_without_fk`）

1. **`lineage_briefings`**：`total_chars` 上限放宽至 **`CHECK(total_chars <= 8000)`**；
2. **`internal_survey_requests`**：`report_md` 上限放宽至 **`CHECK(length(report_md) <= 16000)`**；
3. **`open_lemma_gaps`**（修复组合终核与人工建缺口的外键硬冲突）：**解除 `blocked_node_id` 的 `NOT NULL` 约束改为可空外键**，新增 `blocked_family_id`、`origin_review_id` 与 `created_by_source`：
   ```sql
   CREATE TABLE IF NOT EXISTS open_lemma_gaps (
       gap_id TEXT PRIMARY KEY,
       question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
       blocked_node_id TEXT REFERENCES lineage_nodes(node_id),           -- 组合终核或总控手工悬赏时允许为 NULL！
       blocked_family_id TEXT REFERENCES method_families(family_id),
       origin_review_id TEXT REFERENCES review_queue(review_id),         -- COMPOSITE_FULL_GOAL 判 REVISE 时记录来源审稿单
       created_by_source TEXT NOT NULL DEFAULT 'companion'
           CHECK(created_by_source IN ('companion', 'composite_verifier', 'chief_human')),
       formal_statement_md TEXT NOT NULL,
       verification_spec_md TEXT NOT NULL DEFAULT '',
       gap_tier TEXT NOT NULL DEFAULT 'LOAD_BEARING' CHECK(gap_tier IN ('LOAD_BEARING', 'IMPROVEMENT')),
       source_entry_id TEXT,
       status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'FULFILLED', 'CANCELLED')),
       fulfilled_by_entry_id TEXT REFERENCES internal_research_ledger(entry_id),
       created_at TEXT NOT NULL,
       fulfilled_at TEXT
   );
   ```
4. **`epistemic_edges`**（补齐树内融合边与胶囊挂载边 `CHECK` 枚举）：
   ```sql
   CREATE TABLE IF NOT EXISTS epistemic_edges (
       edge_id TEXT PRIMARY KEY,
       source_id TEXT NOT NULL,
       target_id TEXT NOT NULL,
       edge_track TEXT NOT NULL CHECK(edge_track IN ('FACT_LOG', 'CLAIM_DECLARED')),
       edge_type TEXT NOT NULL CHECK(edge_type IN (
           'READ', 'RETRIEVED', 'USED_TOOL', 'MOUNTED_CAPSULE',
           'REQUIRED_PREMISE', 'INDEPENDENT_SUPPORT', 'MOTIVATING_REF',
           'INTRA_TREE_MERGE'
       )),
       session_id TEXT DEFAULT '',
       metadata_json TEXT NOT NULL DEFAULT '{}',
       created_at TEXT NOT NULL
   );
   ```
5. **`wave_conferences`**：新增 `ROUND_1_OPEN_POSTS / ROUND_2_PEER_REPLIES / CHAIR_MODERATION / FOLLOWUP_DEBATE`（保留旧状态枚举兼容历史库读取），**彻底移除 `minutes_md` 与 `communique_public_md` 的硬字数截断 `CHECK`**：
   ```sql
   CREATE TABLE IF NOT EXISTS wave_conferences (
       conference_id TEXT PRIMARY KEY,
       question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
       wave_no INTEGER NOT NULL,
       status TEXT NOT NULL DEFAULT 'ASSEMBLING' CHECK(status IN (
           'ASSEMBLING',
           'ROUND_1_OPEN_POSTS', 'ROUND_2_PEER_REPLIES', 'CHAIR_MODERATION', 'FOLLOWUP_DEBATE',
           'ROUND_1_CRITIQUE', 'ROUND_2_REBUTTAL', 'SURVEY_REFRESHING',
           'ADJUDICATING', 'PENDING_HUMAN_APPROVAL', 'COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED'
       )),
       participant_nodes_json TEXT NOT NULL,
       agenda_json TEXT NOT NULL DEFAULT '{}',
       human_agenda_md TEXT NOT NULL DEFAULT '',
       critiques_ledger_json TEXT NOT NULL DEFAULT '[]',
       board_state_json TEXT NOT NULL DEFAULT '{}',
       minutes_md TEXT NOT NULL DEFAULT '',
       peer_takeaways_json TEXT NOT NULL DEFAULT '{}',
       communique_json TEXT NOT NULL DEFAULT '{}',
       communique_public_md TEXT NOT NULL DEFAULT '',
       linked_survey_id TEXT REFERENCES subproblem_living_surveys(survey_id),
       chair_session_id TEXT NOT NULL DEFAULT '',
       verdict_json TEXT,
       convergence_mode TEXT CHECK(convergence_mode IN ('NONE', 'CONVERGE_FULL_COMPOSITE', 'CONVERGE_SATURATED') OR convergence_mode IS NULL),
       synthesis_budget_nodes INTEGER NOT NULL DEFAULT 2,
       created_at TEXT NOT NULL,
       completed_at TEXT,
       UNIQUE(question_id, wave_no)
   );
   ```

### 2.4 视图升级与触发器加固（4 条防篡改硬触发器 + 1 条纪元继承触发器）

- 重建 `v_library_mini_papers_catalog` 视图（清洗存量 `L2_FAILURE_RECORD.publish_tier = ''`，暴露 `capsule_dir_abs_path`、`capsule_manifest_json` 与 `is_marginal` 排序）。
- **升级封存防篡改硬触发器 `trg_nodes_lock_sealed_handoff`**（补锁 `explorer_will_md`，并移除已废除的 `ACTIVE_REVISING` 绕过分支）：
  ```sql
  DROP TRIGGER IF EXISTS trg_nodes_lock_sealed_handoff;
  CREATE TRIGGER trg_nodes_lock_sealed_handoff
  BEFORE UPDATE OF briefing_sealed_at, column_a_facts_md, column_b_hypothesis_md, will_md, explorer_will_md, bound_obs_ids_json, candidate_rel_path ON lineage_nodes
  WHEN OLD.briefing_sealed_at IS NOT NULL
    AND (
        COALESCE(NEW.briefing_sealed_at, '') != COALESCE(OLD.briefing_sealed_at, '')
        OR COALESCE(NEW.column_a_facts_md, '') != COALESCE(OLD.column_a_facts_md, '')
        OR COALESCE(NEW.column_b_hypothesis_md, '') != COALESCE(OLD.column_b_hypothesis_md, '')
        OR COALESCE(NEW.will_md, '') != COALESCE(OLD.will_md, '')
        OR COALESCE(NEW.explorer_will_md, '') != COALESCE(OLD.explorer_will_md, '')
        OR COALESCE(NEW.bound_obs_ids_json, '') != COALESCE(OLD.bound_obs_ids_json, '')
        OR COALESCE(NEW.candidate_rel_path, '') != COALESCE(OLD.candidate_rel_path, '')
    )
  BEGIN
      SELECT RAISE(ABORT, 'SEALED_HANDOFF_IMMUTABLE');
  END;
  ```
- 连同 `trg_reviews_lock_stage1`、`trg_l3_require_verified_review`、`trg_obs_pending_reval_require_queue`（共 **4 条防篡改硬触发器**）及 `trg_lineage_session_epoch`（**1 条纪元自动继承触发器**）全部幂等重装。

---

## 三、`v0.3.3` 全院 8 角色 × 44 个内核窄工具精确契约（`CONTRACTS_SCHEMA_VERSION = "0.3.3"`）

> **工具集清理说明**：退役 `logistics_coordinator`（4 工具）与 `supervisory_committee`（4 工具），并彻底从角色激活工具集中下架已淘汰的 `publish_living_survey` 与 `record_conference_minutes`（杜绝大模型推理时看到废弃 Schema 误调！），新增 `moderate_conference_round` 1 个，全院内核窄工具精炼为 **44 个**（另含宿主级监控工具 `chief_get_node_recent_activity`）。

### 3.1 核心新增与重构工具精确签名表

| 工具名 | 变更类型 | 授权角色 | 精确参数、鉴权与行为契约 |
| :--- | :---: | :--- | :--- |
| **`chief_operate`** | **大幅扩权** | `gw_chief` | 凭人类当面 `human_rpc_id`（或有效 `handback_id`）一站式直执 15 类运行与学术治理操作（详见 3.2 节）：`init_or_update_parse0`、`apply_arrangement`、`revoke_arrangement`、`node_intervene`、`family_manage`(`set_slots / set_mandate / archive / reactivate`)、`prune_tip`、`inject_frontier_lead`、`spawn_synthesis_tree`、`open_wave_conference`、`inject_conference_agenda`、`approve_wave_verdict`（**支持 `overrides` 带补丁放行公报**）、`subproblem_govern`(`unlock_subproblem / trigger_composite_audit / manage_lemma_gap`)、`review_remedy`(`request_rereview / trigger_salvage`)、`submit_ticket` / `cancel_ticket`、`request_survey`、`pin_note`、`recover_queue` |
| **`chief_send_branch_note`** | 树级广播升级 | `gw_chief` | `(note_md, node_id="", family_id="")`（二选一必填，`1–4000` 字）：传 `node_id` 定点投递单把铲子；传 `family_id` 整树广播给该树全部在途铲子并可选同步更新 `latest_tree_mandate_md` |
| **`chief_seed_branch`** | 蓝图种树升级 | `gw_chief` | `(question_id, family_signature, blueprint_md, orthogonal_contrast, slot_quota=1, target_family_id="")`：创建新正交学派树（或向指定树注入种子前沿）并动用 `+1` 人类保留槽立即拉起首把铲子 |
| **`chief_trace_entity` & `chief_read`** | 全景视野补齐 | `gw_chief` | `chief_trace_entity` 新增 **`entity_type="family"`**（返回树配额、在途占坑图、节点 DAG、`tree_frontier_leads` 与委任状），`node` 补齐 `explorer_will_md / active_claim_md / is_pruned`；`chief_read` 新增 **`question/<qid>/dashboard`**、**`conference/<cid>/communique`**、**`conference/<cid>/board`**、**`node/<nid>/will`**、**`entry/<id>/capsule/<rel_path>`** |
| **`moderate_conference_round`** | **新增** | `conference_chair` | `(conference_id, decision, target_node_ids=[], focus_md="", minutes_md="")`<br/>• 仅 `CHAIR_MODERATION` 可调；`CONTINUE_DEBATE` 限追辩 `<=3` 轮、点名 `1–3` 位参会末端切至 `FOLLOWUP_DEBATE`；`CONVERGE_TO_COMMUNIQUE` 要求 `len(minutes_md) >= 20`（无字数上限），汇总 `peer_takeaways_json` 直切 `ADJUDICATING` |
| **`read_lineage_graph`** | `0%` 全开本树 | `explorer`、`lineage_companion`（**新增**） | `(node_id, family_id="", branch_id="", target_node_id=None, view="tree")`<br/>• 从 **`0%` 起全开**，返回本学派树完整节点拓扑（含 `INTRA_TREE_MERGE` 边、`is_pruned`、在途 `active_claim_md`）或全树共享 `dead_ends`；物理硬锁 `family_id == node.family_id`（跨树立报 `ERR_AUTH`） |
| **`save_lineage_briefing`** | 占坑与放宽 | `lineage_companion` | 上限放宽至 `<=8000` 字；新增可选 `claimed_lead_id` 与 `active_claim_md` 确认本把铲子在途占坑声明 |
| **`submit_node_handoff`** | 树内自治 + 胶囊 | `lineage_companion` | 总长放宽至 `<=8000` 字、`mechanism_summary <=200` 字；`tree_next_action ∈ {'CONTINUE', 'WAIT_FOR_LEMMA', 'CONCLUDE'}` + `proposed_frontier_leads[]`（`EXTEND / BACKTRACK_BRANCH / INTRA_MERGE / REVISE_MANUSCRIPT`）；`dead_ends[]` 支持 `invalidates_ancestor_node_id` 实时预警同树后代铲子；`manuscript_submissions[]` 支持 `paper_dir`, `revises_review_id`（自动并入本节点 `.greatwall_library/` 挂载胶囊至引用审计集，拦截未改动旧已录用目录重投）；新增 `acknowledged_review_ids` 与可选 `ambiguous_spec_alert_md=""` |
| **`get_living_survey`** | 确定性状态盘 + 免 `node_id` | `explorer`(37%+)、`lineage_companion`(`TIER_2/CONF`)、`conference_chair` | `(question_id, node_id="", conference_id="")`<br/>• `conference_chair` 免 `node_id` 直读；纯血日常未过 `37%` 硬拦 `ERR_LOCKED`；返回纯 SQL 确定性状态盘（原始判据、`active_spec_revision`、基线与核心 `L3`、避坑雷达、`OPEN` 悬赏榜、最新《公报》摘要） |
| **`query_library_catalog` & `get_library_entry`** | 鉴权补参 + 胶囊挂载 | `explorer`、`lineage_companion`、`conference_chair`、`library_verifier`(仅Stage2) | `query_library_catalog(question_id, scope, keyword="", node_id="", conference_id="")`<br/>`get_library_entry(entry_id, node_id="", review_id="", conference_id="", attachment_rel_path="", mount_to_worktree=False)`<br/>• 严格按 `TIER_0 / TIER_1 / TIER_2_SYN(含合体树 gen==1 探索者与伴随) / TIER_2 / TIER_CONF` 分级；**`library_verifier` 调用时宿主强制覆写绑定会话的 `review_id` 并硬验 `stage1_locked_at IS NOT NULL`**；`mount_to_worktree=True` 将胶囊只读挂入 `.greatwall_library/<entry_id>/` 并写 `MOUNTED_CAPSULE` 边 |
| **`get_blind_manuscript` & `submit_stage1_blind_ledger`** | 双区沙箱四补齐 | `library_verifier` | 双区沙箱挂载只读 `submission/{paper.md, appendix/, supporting/, obs_snapshots/, cited_premises_blind.json, instruments_readonly/, composite_capsules/}` + 可写 `reviewer_scratch/`；`submit_stage1_blind_ledger` 新增可选 `ambiguous_spec_alert_md=""` |
| **`submit_stage2_unblind_verdict`** | 通用评议 + 防误毙 | `library_verifier` | 移除 `novelty<=3` 强改退稿与 `20%` 正则抠字，保留 4 条诚实红线；同退修链满 3 次 `REVISE` 自动入 `L2(UNRESOLVED_OBJECTION)` 并终结退修链；**`COMPOSITE_FULL_GOAL` 判 `REVISE` 记 `CLOSED_REVISE` 并写胶水缺口入 `open_lemma_gaps(blocked_node_id=NULL, origin_review_id=review_id)`**；支持可选 `ambiguous_spec_alert_md=""` |
| **`propose_salvaged_lemma`** | 快照补齐 | `library_verifier` | 自动继承源节点 `retained_snapshot_abs_path` 且置 `non_blocking = 1` |
| **`submit_conference_statement`** | 看板与追辩 | `lineage_companion`(封存参会态) | 新增 `reply_to_post_nos=[]`；单帖 `<=6000` 字；去重 `[UNVERIFIED]`；`ROUND_1_OPEN_POSTS` 核验跨树查卷门禁（按本次 `conference_id` 启动后计时）；`FOLLOWUP_DEBATE` 仅放行被点名末端，答毕弹回 `CHAIR_MODERATION` |
| **`submit_conference_verdict`** | 三段式《公报》 | `conference_chair` | `(conference_id, actions, rationale_md, communique_public_md, tree_mandates={}, node_takeaways={}, ambiguous_spec_alert_md="")`（均无硬字数上限）；提交必过四道 Pre-flight 干跑门禁（详见 3.3 节） |
| **`publish_internal_survey_report`** | 放宽去死锁 | `library_chronicler` | 放宽至 `200–16000` 字；核验全部 `[L3/L2/R/Obs]` 编号实存且至少有效引用 1 条 |

### 3.2 `gw_chief` 扩权动作字典（`chief_operate` 人类当面一句话直执）

| `operation` 枚举 | 核心 `details` 参数与原子行为（严守不代写探索代码、不绕过盲审直写 `L3` 红线） |
| :--- | :--- |
| **`init_or_update_parse0`** | `{goal_and_completion_md, subquestions, question_order, seed_families, initial_instruments, autonomy_mode, max_concurrent_workers}`：在 `gw_chief` 对话窗内直接协同落盘立项契约并启动 Stage 1/2（已进 Stage 2 后改判据走 `AMEND_RULING_DRAFT` 确认卡） |
| **`family_manage`** | `{family_id, mode: "set_slots" \| "set_mandate" \| "archive" \| "reactivate", slot_quota?, mandate_md?, salvage_audit?}`：动态调树并发铲子数（校验 $\sum k_i \le M$，缩编超出部分自动温和 `DRAINING`）、下发树战略委任状、无死锁归档死树（在途铲子自动转 `DRAINING` + 可选打捞）或重激活 |
| **`prune_tip`** | `{node_id, reason, cancel_gap_ids=[]}`：定点剪除路灯废枝（置 `is_pruned=1`，若该枝有在途慢铲子则温和收尾停派后代） |
| **`inject_frontier_lead`** | `{family_id, lead_kind, anchor_node_id?, secondary_node_ids=[], goal_md, spawn_immediately=True}`：向指定学派树插入最高优（`priority=300`）人工待挖前沿（顺延 / 回溯历史节点分叉 / `0%` 双兄弟树内融合），可选动用 `+1` 人类保留槽立即拉起铲子 |
| **`spawn_synthesis_tree`** | `{question_id, primary_node_id, secondary_node_id, synthesis_goal_md, slot_quota=1}`：不等下一波研讨会，当场跨两棵不同树嫁接创建新合体树并点火 |
| **`inject_conference_agenda`** | `{conference_id, human_agenda_md, post_to_board=True}`：向准备中或进行中的研讨会注入 PI 核心质询议题并置顶挂入共享看板 |
| **`approve_wave_verdict`** | `{proposal_id, overrides?: {drop_action_indices?, patch_actions?, extra_tree_mandates?, extra_communique_note_md?}}`：**支持带修改意见批复《研讨会公报》**——直接微调槽位、剔除误杀动作或追加委任状，重跑 Pre-flight 校验通过即刻原子落地，无需推倒重开整场会议 |
| **`subproblem_govern`** | `{question_id, sub_op: "unlock_subproblem" \| "trigger_composite_audit" \| "manage_lemma_gap", composite_entry_ids?, gap_action?, gap_id?, formal_statement_md?}`：打破串行死等提前解锁 `Q2`、人工点名多篇 `L3` 送组合完备终核、或手动新增/取消 `open_lemma_gaps` 悬赏并唤醒挂起树杈 |
| **`review_remedy`** | `{remedy_kind: "request_rereview" \| "trigger_salvage", review_id?, source_node_id?, chief_audit_focus_md}`：阳光学术救济——换全新空白沙箱会话重审疑似被误杀稿件（附核查焦点），或点名对任意已封存节点启动 `Auditor` 沉船引理打捞 |

### 3.3 《研讨会公报》`actions[]` 八类标准动作精确 JSON 键名字典

1. **`SET_TREE_SLOTS`**：`{"type": "SET_TREE_SLOTS", "family_id": "fam_a", "slot_quota": 2, "reason": "..."}`
2. **`PRUNE_BRANCH_TIP`**：`{"type": "PRUNE_BRANCH_TIP", "node_id": "node_09", "cancel_gap_ids": ["gap_02"], "reason": "..."}`
3. **`ARCHIVE_FAMILY`**：`{"type": "ARCHIVE_FAMILY", "family_id": "fam_b", "salvage_audit": true, "salvage_node_ids": [], "reason": "..."}`（未显式指定 `salvage_node_ids` 时，内核自动选取该树未剪枝末端中有实证记录且未入 `L3` 的最近最多 `2` 个代表节点异步打捞）
4. **`OPEN_NEW_TREE`**：`{"type": "OPEN_NEW_TREE", "family_id": "fam_d", "mechanism_signature": "<=200字", "orthogonal_contrast": "...", "slot_quota": 1, "seed_goal_md": "..."}`
5. **`SPAWN_SYNTHESIS`**：`{"type": "SPAWN_SYNTHESIS", "primary_node_id": "node_06", "secondary_node_id": "node_11", "slot_quota": 1, "synthesis_goal_md": "..."}`
6. **`DISCRIMINATOR`**：`{"type": "DISCRIMINATOR", "question_id": "Q1", "description": "需要区分 A/B 假说的鉴别探针..."}`
7. **`CONVERGE_SUBPROBLEM`**：`{"type": "CONVERGE_SUBPROBLEM", "mode": "CONVERGE_FULL_COMPOSITE" | "CONVERGE_SATURATED", "composite_entry_ids": ["L3-01", "L3-04"], "summary_md": "..."}`
8. **`PAUSE_FOR_HUMAN`**：`{"type": "PAUSE_FOR_HUMAN", "question_id": "Q1", "reason": "..."}`

---

## 四、存量旧库（`v0.2.0` – `v0.3.2`）原地无损热迁移顺序

`init_database_schema(conn)` 启动时幂等执行：
1. 创建 `tree_frontier_leads` 新表，并补齐 `method_families`、`lineage_nodes`、`lineage_dead_ends`、`review_queue`、`internal_research_ledger`、`wave_conferences` 新增列；
2. 自动回填存量数据：将存量 `lineage_dead_ends` 关联回对应节点的 `family_id`，为存量活跃 `method_families` 回填当前活跃铲子数（至少为 1）作为初始 `slot_quota`，并为存量未封顶节点生成初始 `OPEN` 前沿记录；
3. 按需通过 `_rebuild_table_without_fk` 无损升级 `lineage_briefings`（`<=8000`）、`internal_survey_requests`（`<=16000`）、`open_lemma_gaps`（`blocked_node_id` 可空）、`epistemic_edges`（新增 `INTRA_TREE_MERGE / MOUNTED_CAPSULE`）与 `wave_conferences`（新状态机 + 移除硬字数上限）；
4. 清洗存量 `L2_FAILURE_RECORD.publish_tier = ''`，重建 `v_library_mini_papers_catalog` 视图，幂等重装 4 条防篡改硬触发器与 1 条纪元继承触发器；
5. 执行 `PRAGMA foreign_key_check` 断言 0 违例。
