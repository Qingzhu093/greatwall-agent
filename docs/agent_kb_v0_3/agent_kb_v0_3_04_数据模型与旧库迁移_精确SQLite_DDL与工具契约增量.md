# 知识卡 04（`v0.4.0` 权威净室定稿）：全量数据模型、精确 SQLite DDL、无损热迁移与 8 角色 × 46 窄工具契约

> **权威基线**：本文件与根目录 [`ARCHITECTURE.md`](../../ARCHITECTURE.md)、[`MODULE_MAP.md`](../../greatwall-v6up/MODULE_MAP.md) 及四篇子系统架构白皮书（`ARCH_PAPER_01`–`04`）100% 精确对齐，直接对应真实源码 [`core_python/mcp_server/db/schema_v04.py`](../../greatwall-v6up/core_python/mcp_server/db/schema_v04.py) 与 [`dsh_plugin/lib/contracts.generated.json`](../../greatwall-v6up/dsh_plugin/lib/contracts.generated.json)（`CONTRACTS_SCHEMA_VERSION = "0.4.0"`）。

---

## 一、净室 `v0.4.0` 物理表、视图与触发器全景总索引

新库初始化共生成 **33 张核心业务表 + 2 张 FTS5 虚拟表（合计 35 表）+ 2 个只读视图 + 11 条触发器（4 条防篡改硬触发器 + 1 条纪元继承触发器 + 6 条 FTS5 同步触发器）+ 32 条索引**。

> **净室物理删除清单（与 `v0.3.x` 决裂）**：物理删除 `lineage_briefings` 表、`subproblem_living_surveys` 表、`lineage_nodes` 旧列（`column_a_facts_md / column_b_hypothesis_md / will_md / explorer_will_md / mechanism_summary`）、`internal_research_ledger` 旧列（`publish_tier / parent_entry_id`）、`method_families.taboo_clusters_json` 以及旧枚举 `'ADDENDUM' / 'MARGINAL_NOTE' / 'HANDOFF_70'`。

| 所属子系统 | 物理表名（33 业务表 + 2 FTS5） | 主键 | `v0.4.0` 核心职责与演进要点 |
| :--- | :--- | :--- | :--- |
| **一、设施工程 (13)** | `parse0_contract` | `contract_id` | 立项契约、`question_order_json`、`seed_families_json`、默认 `AUTOPILOT`、`epoch_id` |
| | `subproblem_runtime_state` | `question_id` | **`question_goal_md`（B-14 单子题完整原文目标）**、`max_active_branches`、三道停工锁与 `PAUSED_SATURATED` |
| | `runtime_effects` | `seq` | 60 秒租约并发 Outbox（**`'REFRESH_ARCHIVE_MAP'` 替代旧活态综述**） |
| | `node_interventions` | `intervention_id` | 人工接管、SHA-256 改码对账、单节点/整树便签与祖先证伪实时预警 |
| | `control_proposals` | `proposal_id` | 高危控制操作双端幂等审批单（带 `Executive Diff`） |
| | `run_arrangements` / `operation_receipts` | `arrangement_id` / `op_id` | 版本化人类运行安排栈与四态诚实回执 |
| | `chief_pinned_notes` / `handback_records` | `note_id` / `handback_id` | 总控置顶备忘与越界转办单 |
| | `operator_runtime_slots` / `epoch_archives` | `node_id` / `epoch_id` | 进程级占槽账本与跨纪元归档台账 |
| | `compliance_alerts` / `project_closure_state` | `alert_id` / `id` | 口径歧义告警与 Stage 3 不可变冻结交付状态（含 `REVISION_REQUESTED`） |
| | `saved_graph_queries` | `query_name` | 内核预置只读统计视图 |
| **二、仪器科学 (6)** | `instruments` | `(instrument_id, version)` | `VERDICT / PROBE / ENV`、`purpose_one_liner`、`usage_manual_md`、版本快照路径与一次性判别器自动退役（`is_active=0`） |
| | `observations` | `obs_id` | 正式观测收据（四元复合缓存哈希 + `frozen_code_snapshot_path`） |
| | `probe_diagnostic_logs` / `async_eval_jobs` | `probe_id` / `job_id` | `probe` 诊断日志与 `heavy` 异步作业 |
| | `pending_revalidation_queue` / `works_engineering_queue` | `queue_id` / `ticket_id` | Stage B 待重评队列与五类工单（含 `target_node_ids_json`、`discriminator_eval_report_json`） |
| **三、后勤与谱系 (6)** | **`method_families`** | `family_id` | 学派谱系树（**新增 `pinned_axioms_json`**, `slot_quota`, `protection_waves_left`, `latest_tree_mandate_md`, `donor_node_ids_json`, `donor_family_ids_json`） |
| | **`tree_frontier_leads`** | `lead_id` | 待挖前沿池（`EXTEND / BACKTRACK_BRANCH / INTRA_MERGE / REVISE_MANUSCRIPT`，新增 `clean_slate` 与 `SUPERSEDED` 状态） |
| | **`lineage_nodes`** | `node_id` | **原生节点微仓库表**：`spawn_guidance_md`、`explorer_summary_md`、`about_md`、`topics_json`、`readme_md`、`headline_summary`、`packages_json`、`tree_verified`、`verifier_receipt_md`、`verified_review_id`、`pending_handoff_mode IN ('HANDOFF_SEAL','CRASH_RECOVERY')` |
| | `lineage_dead_ends` | `dead_end_id` | 全树共享死胡同（**`topics_json` 硬拒 `'general'`** + `invalidates_ancestor_node_id`） |
| | `epistemic_edges` | `edge_id` | `READ / RETRIEVED / USED_TOOL / MOUNTED_CAPSULE / REQUIRED_PREMISE / INDEPENDENT_SUPPORT / MOTIVATING_REF / INTRA_TREE_MERGE / SUPERSEDES` |
| | `open_lemma_gaps` | `gap_id` | 定理级缺失引理悬赏榜（`blocked_node_id` 可空，支撑组合终核与人工悬赏） |
| **四、图书馆与评审 (8)** | `external_literature_cards` *(+FTS5)* / `survey_requests` | `ref_id` / `req_id` | 外藏单卡单源 `[R###]` 与脱敏查新队列（含 `deepen_ref_id`、`fulfilled_ref_ids_json`） |
| | **`internal_research_ledger`** *(+FTS5)* | `entry_id` | **纯净馆藏台账**：`entry_tier IN ('CORE','SUPERSEDED','')`、`updates_baseline`、`superseded_by_entry_id`、`capsule_api_md`、`delivery_notes_md`、`capsule_dir_abs_path`、`capsule_manifest_json` |
| | **`review_queue`** | `review_id` | 四出口双盲审队列（`review_status` 含 `CLOSED_TREE_VERIFIED`、`final_verdict` 含 `VERIFIED_IN_TREE`） |
| | **`subproblem_archive_maps`** *(v0.4 新增)* | `map_id` | 单正文客观《馆藏生态地图》表（`archive_map_md <= 2,500` 字） |
| | `internal_survey_requests` | `survey_req_id` | 按需院内零外网专题综述（`report_md <= 16,000` 字） |
| | **`wave_conferences`** | `conference_id` | NGT 脉冲研讨会与三段式公报表（`linked_archive_map_id`，`agenda_json` 严禁嵌套 `hard_ledger`） |

---

## 二、`v0.4.0` 权威核心表、封存锁豁免触发器与只读视图 DDL

### 2.1 新增表：`subproblem_archive_maps`（客观《馆藏生态地图》）

```sql
CREATE TABLE IF NOT EXISTS subproblem_archive_maps (
    map_id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    revision INTEGER NOT NULL,
    archive_map_md TEXT NOT NULL CHECK(length(archive_map_md) <= 2500),
    cited_entry_ids_json TEXT NOT NULL DEFAULT '[]',
    trigger_reason TEXT NOT NULL DEFAULT 'MANUAL',
    created_at TEXT NOT NULL,
    UNIQUE(question_id, revision)
);
CREATE INDEX IF NOT EXISTS idx_archive_maps_q_rev ON subproblem_archive_maps(question_id, revision DESC);
```

### 2.2 `lineage_nodes`（纯净微仓库核心列）与豁免回写列的封存触发器

`lineage_nodes` 新增核心微仓库与异步徽章回写列：
- `spawn_guidance_md TEXT NOT NULL DEFAULT ''`
- `explorer_summary_md TEXT NOT NULL DEFAULT ''`
- `about_md TEXT NOT NULL DEFAULT ''`、`topics_json TEXT NOT NULL DEFAULT '[]'`、`readme_md TEXT NOT NULL DEFAULT ''`、`headline_summary TEXT NOT NULL DEFAULT ''`、`packages_json TEXT NOT NULL DEFAULT '[]'`
- `tree_verified INTEGER NOT NULL DEFAULT 0`、`verifier_receipt_md TEXT NOT NULL DEFAULT ''`、`verified_review_id TEXT DEFAULT NULL`
- `pending_handoff_mode TEXT CHECK(pending_handoff_mode IS NULL OR pending_handoff_mode IN ('HANDOFF_SEAL','CRASH_RECOVERY'))`

**封存不可变硬触发器（显式豁免 `tree_verified / verifier_receipt_md / verified_review_id`，确保已封存节点在 Stage 2 获颁 `VERIFIED_IN_TREE` 时可安全原子回写徽章）**：

```sql
DROP TRIGGER IF EXISTS trg_nodes_lock_sealed_handoff;
CREATE TRIGGER trg_nodes_lock_sealed_handoff
BEFORE UPDATE OF briefing_sealed_at, about_md, topics_json, readme_md, explorer_summary_md, headline_summary, bound_obs_ids_json, candidate_rel_path ON lineage_nodes
WHEN OLD.briefing_sealed_at IS NOT NULL
  AND (
      COALESCE(NEW.briefing_sealed_at, '') != COALESCE(OLD.briefing_sealed_at, '')
      OR COALESCE(NEW.about_md, '') != COALESCE(OLD.about_md, '')
      OR COALESCE(NEW.topics_json, '') != COALESCE(OLD.topics_json, '')
      OR COALESCE(NEW.readme_md, '') != COALESCE(OLD.readme_md, '')
      OR COALESCE(NEW.explorer_summary_md, '') != COALESCE(OLD.explorer_summary_md, '')
      OR COALESCE(NEW.headline_summary, '') != COALESCE(OLD.headline_summary, '')
      OR COALESCE(NEW.bound_obs_ids_json, '') != COALESCE(OLD.bound_obs_ids_json, '')
      OR COALESCE(NEW.candidate_rel_path, '') != COALESCE(OLD.candidate_rel_path, '')
  )
BEGIN
    SELECT RAISE(ABORT, 'SEALED_HANDOFF_IMMUTABLE');
END;
```

### 2.3 纯净三书架目录视图 `v_library_mini_papers_catalog`

```sql
DROP VIEW IF EXISTS v_library_mini_papers_catalog;
CREATE VIEW v_library_mini_papers_catalog AS
SELECT
    l.entry_id, l.question_id, l.ledger_type, l.l3_entry_kind, l.goal_coverage,
    CASE WHEN l.ledger_type = 'L2_FAILURE_RECORD' THEN '' ELSE COALESCE(NULLIF(l.entry_tier, ''), 'CORE') END AS entry_tier,
    COALESCE(l.updates_baseline, 0) AS updates_baseline,
    l.superseded_by_entry_id,
    COALESCE(l.supersedes_ids_json, '[]') AS supersedes_ids_json,
    COALESCE(l.capsule_api_md, '') AS capsule_api_md,
    CASE WHEN COALESCE(TRIM(l.capsule_api_md), '') != '' THEN 1 ELSE 0 END AS has_capsule_api,
    COALESCE(l.delivery_notes_md, '') AS delivery_notes_md,
    l.verified_spec_revision, l.author_node_id, l.author_branch_id, l.author_family_id,
    l.title, l.abstract_md,
    COALESCE(l.exact_verified_scope_md, l.exact_refuted_scope_md, '') AS scope_md,
    l.tags_json, l.cited_entries_json, l.bound_obs_ids_json,
    l.capsule_dir_abs_path, l.capsule_manifest_json,
    l.rigor_score, l.novelty_score, l.significance_score, l.overall_score,
    l.reviewer_comment_md, l.created_at
FROM internal_research_ledger l
WHERE l.is_active = 1
ORDER BY
    CASE COALESCE(NULLIF(l.entry_tier, ''), 'CORE') WHEN 'CORE' THEN 0 ELSE 1 END ASC,
    COALESCE(l.significance_score, 5) DESC,
    COALESCE(l.overall_score, 5.0) DESC,
    l.created_at DESC;
```

连同 `trg_reviews_lock_stage1`、`trg_l3_require_verified_review`、`trg_obs_pending_reval_require_queue`（共 **4 条防篡改硬触发器**）、`trg_lineage_session_epoch`（**1 条纪元继承触发器**）及 6 条 FTS5 同步触发器，合计 **11 条触发器**全部幂等重装。

---

## 三、`v0.4.0` 全院 8 角色 × 46 个内核窄工具精确契约（`CONTRACTS_SCHEMA_VERSION = "0.4.0"`）

### 3.1 `v0.4.0` 核心新增、正名与重构工具精确签名表

| 工具名 | 变更类型 | 授权角色 | 精确契约与防呆规则 |
| :--- | :---: | :--- | :--- |
| **`get_library_overview`** | **正名 + Markdown 雅出** | `explorer`, `lineage_companion`, `conference_chair` | `(question_id, node_id="", conference_id="", limit=12)`<br/>• 0–37% 温和裁剪不报错；37%+ 返回极简 JSON 元数据壳（`counts / entry_ids / access_tier`）+ Python 确定性渲染的纯净 `overview_md`（完整保留 `question_goal_md` 与客观《馆藏生态地图》，自动分组仪器名录） |
| **`pull_lineage`** | **正名 + 四模式** | `explorer`, `lineage_companion` | `(node_id, mode="tree" \| "readme" \| "filter" \| "checkout", family_id="", target_node_id="", topic="", checkout_rel_paths=[])`<br/>• `tree` `< 4 KB` 类 GitHub 多叉树图；`readme` 100% 剥离运维脏列；`filter` 按 `topic` 筛选；`checkout` 只读检出同树旁系或合体双亲资产 |
| **`save_spawn_guidance`** | **正名 + 瘦身** | `lineage_companion` | `(branch_id, node_id, focus_guidance_md <= 600字, active_claim_md="", claimed_lead_id=None, pinned_axioms=None)`<br/>• 替代 8,000 字 `save_lineage_briefing`，同步支持更新本树 $\le 5$ 条 `pinned_axioms` |
| **`publish_archive_map`** | **新增** | `library_chronicler` | `(question_id, archive_map_md 80–2500字, cited_entry_ids=[], trigger_reason="L3_ACCEPTED")`<br/>• 校验引用条目实存，落库 `subproblem_archive_maps` 并自动内联进 `get_library_overview` |
| **`get_library_entry`** | **轻量挂载 + 历史仪器回退** | `explorer`, `lineage_companion`, `conference_chair`, `library_verifier`(Stage2) | `(entry_id, node_id="", review_id="", conference_id="", detail_level="", attachment_rel_path="", mount_to_worktree=False)`<br/>• `mount_to_worktree=True` 默认 `summary_and_api <= 3,600 B`（有界裁剪绝不死循环）；`INST:<id>` 支持读取活跃及已退役历史仪器手册 |
| **`record_reflection_and_unlock_pull`** | **Station 9 维 + 放宽至 1500 字** | `lineage_companion` | 校验 `S01–S09` 选 1–2 个不同维度、1–2 轮真 P2P 问答（每轮 **`<= 1,500` 字**）、`verdict_3state` 与推荐馆藏 ID，解锁全馆 |
| **`submit_node_handoff`** | **原生微仓库 + 在审保护** | `lineage_companion` | 写 `about_md(15–160字)`、`topics(2–4个禁'general')`、`readme_md(150–3000字)`、`headline_summary`、`dead_ends`、`proposed_frontier_leads`、`manuscript_submissions`；写锁外单次快照；`CONCLUDE` 含在审稿件时保护树不早归档（`M-18`） |
| **`submit_stage2_unblind_verdict`** | **四出口盲审** | `library_verifier` | 删除 `PARTIAL_PASS` 霸王锁（`B-06`）；三维分流至 `ACCEPT / ACCEPT_NARROWED`（入 `CORE L3` 折叠旧版 `SUPERSEDED` + 入队 `REFRESH_ARCHIVE_MAP`）、`VERIFIED_IN_TREE`（原子回写源节点 `[✅ Tree-Verified]` 徽章）、`REVISE`、`REFUTED`、`REJECT_DUPLICATE` |
| **`get_conference_dossier`** | **`<6KB` 置顶三卡** | `conference_chair` | `hard_ledger` 首键置顶、`conference_meta.agenda` 严禁嵌套 `hard_ledger`、`fit_conference_first_screen` 保证三块首屏 `< 6 KB`，完整 `archive_map_md` 紧随其后、`board_posts` 殿后 |
| **`resolve_works_ticket`** | **判别器直测自动退役** | `works_engineer` | `DISCRIMINATOR` 工单完成冻结快照直测落盘 `discriminator_eval_report_json` 后，同事务将非 `ENV`、非 `ALL` 的一次性判别器自动置 `is_active = 0` 退役 |
| **`chief_operate` / `chief_read` / `chief_trace_entity`** | **微仓库与生态地图对齐** | `gw_chief` | `chief_read` 支持 `question/<Q>/dashboard`（纯净 Markdown）、`node/<nid>/readme`、`node/<nid>/summary`；`chief_trace_entity` 暴露微仓库与徽章全字段 |

### 3.2 《研讨会公报》`actions[]` 八类标准动作（`AUTOPILOT` 物理禁用 `PAUSE_FOR_HUMAN`）
1. `SET_TREE_SLOTS`（`slot_quota = 0` 为可逆休耕）
2. `PRUNE_BRANCH_TIP`（修复 `tree_frontier_leads.status='DROPPED'` 与 `node_interventions` 全列对齐 `B-11`）
3. `ARCHIVE_FAMILY`（自动选最多 2 实证末端异步打捞）
4. `OPEN_NEW_TREE`（双源于 `62%` `UNTESTED` 赌注池与外藏未探索流派）
5. `SPAWN_SYNTHESIS`（中立空白工作树 + `.greatwall_donors/DONOR_INDEX.md` + 跨树 `pull_lineage(checkout)`）
6. `DISCRIMINATOR`（显式 `target_node_ids`，工造司冻结快照直测后自动退役）
7. `CONVERGE_SUBPROBLEM`（`CONVERGE_FULL_COMPOSITE` / `CONVERGE_SATURATED`，饱和直通 Stage 3 `B-12`）
8. `PAUSE_FOR_HUMAN`（仅 `WAVE_CONFIRM` 允许，`AUTOPILOT` Pre-flight 物理拒绝）

---

## 四、存量旧库（`v0.2.0` / `v0.3.x` → `v0.4.0`）幂等无损净室热迁移

`init_database_schema(conn)` 启动时全自动幂等执行（已通过真实 `v0.2.0` 老库与第六轮 54 节点真实 `v0.3` 大库迁移验证）：
1. 重建并清理旧 FTS5 触发器，防止改表期间触发 `database disk image is malformed`（`M-12`）；
2. 重建 `lineage_nodes`（把旧 `will_md / column_a_facts_md / column_b_hypothesis_md / mechanism_summary` 无损汇入 `about_md / readme_md / explorer_summary_md`，把旧 `HANDOFF_70` 迁移为 `HANDOFF_SEAL`）、`internal_research_ledger`（剥离 `publish_tier / parent_entry_id`，统一 `entry_tier` 为 `CORE / SUPERSEDED`）、`review_queue`（开放 `VERIFIED_IN_TREE / CLOSED_TREE_VERIFIED`）、`runtime_effects`（`REFRESH_LIVING_SURVEY → REFRESH_ARCHIVE_MAP`）、`project_closure_state`（补齐 `REVISION_REQUESTED` 约束 `M-17`）；
3. 删除已废弃的 `lineage_briefings` 与 `subproblem_living_surveys` 表，新建 `subproblem_archive_maps`，补齐 `subproblem_runtime_state.question_goal_md` 与 `method_families.pinned_axioms_json` 等全部增量列；
4. 重建 `v_library_mini_papers_catalog` 视图、重装 11 条触发器（含徽章豁免版 `trg_nodes_lock_sealed_handoff`），并重编两张 FTS5 索引；
5. 执行 `PRAGMA foreign_key_check` 与 `PRAGMA integrity_check` 断言 0 违例。
