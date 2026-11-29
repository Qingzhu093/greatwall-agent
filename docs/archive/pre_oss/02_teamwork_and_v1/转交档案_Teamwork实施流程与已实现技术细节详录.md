# 转交档案：长城 Agent V6-Up (`greatwall-v6up-plugin`) Teamwork 实施流程与已实现技术细节详录

> **文档性质与用途**：本档案是一份**纯客观事实记录与技术还原文档**，专用于传回长城 Agent V6-Up 原始框架设计对话中进行人机协同审视与架构纠偏。本文只交代 Teamwork 团队实际按什么流程推进、如何理解输入规范与宿主边界、实际产出了哪些文件、以及每一项功能在源码中具体是如何落地的，**不预设结论、不做额外设计推销**。  
> **归档时间**：2026-11-18 14:17（北京时间）  
> **当前执行状态**：Teamwork 智能体团队已全部停止（无活跃后台子代理或定时任务）；整体推进停留在 **M2（基础设施层）第 3 轮修补的中途现场**，**M3（插件编排层）与 M4（本机挂载与极简端到端实验）均尚未开始**。

---

## 一、 Teamwork 执行全流程与运行机制还原

本次任务由用户通过 `/teamwork` 启动，完整经历了以下推进流程（所有中间工作记录留存于 `C:\Users\wangy\.gemini\antigravity\scratch\teamwork\59c6d967-320e-402f-8d99-e4bd3cf8ab6c\.agents\teamwork\`）：

### 1.1 前置需求确认与任务拆解定调
1. **需求访谈（`teamwork_interviewer`）**：向用户确认了 7 项执行边界，确定核心约束为：
   - 目标目录：`d:\antigravity\长城agent设计v6up（Gemini负责）\greatwall-v6up-plugin`；
   - 构建完成后直接挂载至本机全局插件目录 `C:\Users\wangy\.gemini\config\plugins\` 做真实加载核验；
   - 运行环境与依赖无额外强制限制，鼓励合理利用成熟工具/不重复造轮子；
   - 需真实验证并运行一次**非常简单的端到端科研样例闭环实验**（**严禁使用本机任何国赛 B 题**），目标仅在于跑通流程并暴露框架与宿主真实边界；
   - 先在工作目录内产出《宿主机边界与文献源码对齐说明》作为后续编码依据。

### 1.2 Teamwork 内部组织架构与运行流程
Teamwork 在执行期采用了**“顶层监督/Sentinel Cron + 唯一活跃主协调器（Orchestrator）+ 阶段性 Worker + 5 人并行独立验证门禁（Gate）”**的流水线：

```text
[Step 0: 3 路并行调研]
  ├── explorer_survey_1 (正面权威规范 & 历史反例禁用清单)
  ├── explorer_survey_2 (6 篇核心文献与源码仓库一手核验)
  └── spec_miner_survey_3 (Antigravity 宿主规范、参考插件与本机环境探查)
          │
          ▼ 汇总为内部 PROJECT.md，拆分为 M1 -> M2 -> M3 -> M4
[M1: 需求与边界对齐文档] —— 经历 4 轮迭代才 PASS Gate
  每轮固定循环：1 个 worker 修改文档 -> 5 人并行验证 (2 Reviewer + 2 Challenger + 1 Auditor)
  期间因单个 Orchestrator 达到 16 个子代理 spawn 上限，触发了 Succession Protocol 软交接：
  orchestrator_1 (4af81492) -> orchestrator_1_gen2 (8f9d79d0) -> [断线重启后] -> orchestrator_1_gen3 (b8091133)
          │
          ▼ M1 第 4 轮全票 PASS
[M2: 核心持久化基础设施与跨进程隔离评估器] —— 当前卡在第 3 轮中途
  ├── 第 1 轮：explorer_m2 蓝图勘察 -> worker_m2 产出 12 个 .py 文件 (19/19 测试通过)
  │           -> 5 人验证波次判定 FAIL (打回原因：61 个错误码膨胀 + 多处物理/形式化/并发/状态漏洞)
  ├── 第 2 轮：worker_m2_r2 收敛为 8 个 ERR_* 错误码并修补漏洞 (23/23 测试通过)
  │           -> 5 人验证波次：reviewer_m2_2_1 APPROVE, auditor_m2_2 CLEAN,
  │              但 reviewer_m2_2_2 / challenger_m2_2_1 / challenger_m2_2_2 判定 FAIL/REJECT
  └── 第 3 轮（中途暂停）：worker_m2_r3 刚改完部分源码、尚未同步修改旧测试时，按用户指令终止全部团队
          │
[M3: 插件编排层] —— 尚未开始
[M4: 本机挂载 + Rubric 评审 + 极简端到端实验] —— 尚未开始
```

**运行过程中的关键中断事件**：
- 2026-11-18 00:37（北京时间）在 M2 第 1 轮代码刚交付阶段，因 `RESOURCE_EXHAUSTED (429)` 及随后服务重启，Teamwork 全部后台子代理中断；
- 2026-11-18 13:22 用户指示恢复后，Teamwork 清理失效的 `gen2` 并启动 `orchestrator_1_gen3` 从 M2 第 1 轮补齐缺失的 3 名验证者继续推进，随后历经 M2 第 1 轮打回、第 2 轮打回，至第 3 轮修改途中被人工叫停。

---

## 二、 Teamwork 对原规范的解析与宿主边界实测结论

在写下任何业务代码前，Teamwork 通过 Step 0 与 M1（4 轮打磨）形成了 46,446 字节的《[宿主机边界与文献源码对齐说明.md](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up-plugin/宿主机边界与文献源码对齐说明.md)》。**后续所有 M2 实现均严格依据该文档展开。**

### 2.1 对设计源头与裁剪边界的解析（Teamwork 实际采用了什么口径）
1. **时钟与门禁口径**：
   - 严格裁剪了“实验 Tick”、跨会话代数时钟（`Gen`）及固定 `20/60/75/240` 步数锁；
   - 全系统仅保留**单会话上下文长度**为物理真时钟（`37%` 触发元反思 + 夜科学假日提醒，每会话一次；`70%` 或 `250k` 先到者触发强停笔交接；`Cost Note` 动态止损），辅以三大原生事件门禁（`unlock_library_after_first_reflection`、`require_evidence_for_level4a`、`stagnation_consecutive_non_l1_handoffs=8`）；`lineage_nodes.tree_depth` 仅作拓扑深度记录，不作任何锁控。
2. **结构与角色收敛口径**：
   - 按 `05` 絮语集将“谱系总助手”退化为外置持久化的状态库与看板，不再常驻独立传话 LLM；
   - 保留 4 类子代理：`explorer`、`lineage_companion`（双模：平时随 `Steering Feedback` 提醒，必要时独立只读唤醒做元反思或废墟打捞）、`reviewer`（兼顾两阶段盲审与 `Auditor` 废墟引理二次验收入 L3）、`process_advisor`（零数学偏见 + 双轨对账 + 停滞看门狗）；
   - 将原手写设想中的“第一人称认知母本”按 `04`/`05` 收敛为 **“<2000 字符、客观去人称、A/B 双栏《节点科学交接手记》”**（A 栏实测事实与已排除项，B 栏反常线索与 `[UNVERIFIED_HYPOTHESIS]` 遗嘱提案）；
   - 将《04》与《05》提及的工程加固件（`SLA`、`GPT-Rosalind`、`RQGM`、`ResearchOS`、`ConcurrencyControl`、`Bayesian-Agent`）全部直接下沉编码为 M2 基础设施的硬特性（见第四、五、六章）。

### 2.2 本机 Antigravity 宿主实测边界（Survey 3 一手探查结论）
Teamwork 在本机核验了 `Antigravity.exe` 二进制符号、只读 RPC（`GetAllPlugins` / `GetMcpServerStates` / `GetAllCustomAgentConfigs`）、已有参考插件及本机环境，得出了直接决定后续技术栈与接口设计的关键约束：
1. **本机 Python 环境与零第三方依赖决定**：
   - 本机 `python` 为 **Python 3.14.7**（内置 SQLite **3.50.4**，支持 `WAL`、`FTS5`、`JSON1`、`WITH RECURSIVE`、`THREADSAFE=1`；无 `python3` 命令）；
   - 本机 Python 环境中 **未安装** `mcp`、`fastmcp`、`pytest`、`httpx`、`jsonschema`。因此 Teamwork 决定**不引入任何第三方库，全部基于 Python 标准库实现零依赖 stdio JSON-RPC 2.0 MCP 服务及 `unittest` 测试套件**。
2. **`plugin.json` 与 `mcp_config.json` 边界**：
   - `plugin.json` 仅支持 10 个官方顶层字段，全局挂载在 `C:\Users\wangy\.gemini\config\plugins\<dir>\` 自动发现，不得脚本手改宿主 `config.json`；
   - `AGY_PLUGIN_ROOT` 环境变量不存在；`mcp_config.json` 的 `command`/`args` 不展开 `${PLUGIN_ROOT}`，但宿主启动 MCP 时自动将 `cwd` 设为 `pluginRoot` 并向进程环境注入 `PLUGIN_ROOT` 与 `PLUGIN_DATA`，因此决定采用 `"command": "python"` + `"args": ["mcp_server/greatwall_core_mcp.py"]`，且不得在相对 `cwd` 下建 `.db` 污染全局插件安装目录，要求业务调用必传 `workspace_root` 绝对路径并落盘至 `$PLUGIN_DATA/workspaces/<ws_hash>/greatwall.db`。
3. **Antigravity 子代理与 Token 观测硬边界（直接导致 M2 鉴权与水位逻辑膨胀）**：
   - 对比实测已有插件发现：`agents/*.md` 若包含 `mcpServers`、`subagent: true`、`model: inherit` 或 MCP 工具名，`GetAllPlugins` 会将 `.agents` 解析为 `null`，且宿主**没有 `EnableWriteTools` 字段**；
   - Antigravity 子代理工具集中**没有 `invoke_subagent` 权限**（禁止嵌套派发），且一旦 `manage_subagents(kill)` 会删除分支临时工作区，因此探索者所有成果必须实时落盘进外部 SQLite；
   - 因为自定义 `agents/*.md` 存在加载不确定性，Teamwork 决定将 `invoke_subagent(TypeName="self")` 作为可靠主干——但 `self` 会继承协调器自身全量工具集。**为了防止 `TypeName="self"` 下的子代理自报身份提权、调用协调器工具或偷看盲审字段，Teamwork 在 M1 第 2–4 轮决定将全部权限隔离、会话鉴权、`coordinator_token` 密钥检验及 11 项盲审剥离全部硬编码进 MCP 服务端底层**；
   - Antigravity 宿主**不会自动把实时上下文 Token 数传给 MCP 工具**，因此 Teamwork 在 MCP 服务端为每个 `session_id` 增设了基于返回字符数与交互字符累计（`est_chars / 3.8`）的启发式水位兜底。

---

## 三、 当前工作区文件盘点（已落盘 vs 未动工）

目标目录：`d:\antigravity\长城agent设计v6up（Gemini负责）\greatwall-v6up-plugin\`

### 3.1 当前已存在的真实文件（共 13 个文件）

| 分类 | 文件路径（相对 `greatwall-v6up-plugin/`） | 大小 / 行数 | 当前状态 |
| :--- | :--- | :---: | :--- |
| **对齐文档** | `宿主机边界与文献源码对齐说明.md` | 46,446 B / 164 行 | ✅ M1 定稿完成 |
| **持久化底座** | `mcp_server/__init__.py` | 703 B / 29 行 | ✅ 已落盘 |
| **持久化底座** | `mcp_server/db_schema.py` | 20,921 B / 551 行 | 🔄 M2 r3 已更新 |
| **核心 MCP** | `mcp_server/greatwall_core_mcp.py` | 140,950 B / 3,253 行 | 🔄 M2 r3 改至半途（未收尾） |
| **隔离沙箱** | `evaluators/__init__.py` | 179 B / 5 行 | ✅ 已落盘 |
| **隔离沙箱** | `evaluators/isolated_runner.py` | 21,146 B / 579 行 | 🔄 M2 r3 已更新 |
| **领域适配器** | `evaluators/domains/__init__.py` | 305 B / 11 行 | ✅ 已落盘 |
| **领域适配器** | `evaluators/domains/formal_proof.py` | 18,322 B / 475 行 | 🔄 M2 r3 已更新 |
| **领域适配器** | `evaluators/domains/physics_sim.py` | 18,134 B / 421 行 | 🔄 M2 r3 已更新 |
| **领域适配器** | `evaluators/domains/pareto_frontier.py` | 7,612 B / 205 行 | 🔄 M2 r3 已更新 |
| **真实测试** | `tests/test_core_db_and_ledger.py` | 67,232 B / 1,673 行 | ⚠️ 停留在 M2 r2 版本 |
| **真实测试** | `tests/test_isolated_runner.py` | 25,083 B / 562 行 | ⚠️ 停留在 M2 r2 版本（1 处报错） |
| **真实测试** | `tests/test_mcp_stdio_server.py` | 13,030 B / 345 行 | ⚠️ 停留在 M2 r2 版本 |

### 3.2 规划中但尚未创建的 M3 / M4 文件
`plugin.json`、`mcp_config.json`、`config.json`、`README.md`、`rules/AGENTS.md`、`skills/SKILL_LEDGER.json`、`skills/greatwall-research-loop/SKILL.md`、`agents/{explorer,lineage_companion,reviewer,process_advisor}.md`、`templates/node_handoff_template.md`、`experiments/e2e_boundary_report.md` —— **以上全部尚未创建**。

---

## 四、 已实现成果详录（一）：SQLite WAL 数据库底座（`mcp_server/db_schema.py`）

### 4.1 路径隔离与连接并发模型
- **存储路径解析（`resolve_storage_paths`）**：
  - 优先读取环境变量 `GREATWALL_DB_PATH`（必须为合法绝对路径、无 `\x00` 空字节），否则读取 `PLUGIN_DATA` 并按规范化后的 `workspace_root` 计算 16 位 SHA-256 哈希，落盘至 `$PLUGIN_DATA/workspaces/<ws_hash>/greatwall.db`（配套目录 `artifacts/snapshots` 与 `artifacts/outputs`）。两者皆缺或 `workspace_root` 为空/相对路径时直接抛出 `FailClosedError`。
- **读写分离与防锁死连接模型**：
  - `open_rw_connection`：强制以 `autocommit=True` 打开连接，执行并断言 `PRAGMA journal_mode=WAL` 返回 `'wal'`，设置 `busy_timeout=5000`、`foreign_keys=ON`、`synchronous=NORMAL`；写事务由 `rw_immediate_tx` 显式执行 `BEGIN IMMEDIATE` 包裹。
  - `open_ro_connection`：强制检查 `db_path.exists()`，以 `?mode=ro` URI + `autocommit=True` + `PRAGMA query_only=ON` 打开短寿命只读连接（用于读查询，查完立即关闭，再用独立写连接记 `FACT_LOG` 与字符水位）。

### 4.2 数据库表结构（Schema DDL）
底座包含 **1 张系统状态键值表 + 5 张核心业务表 + 2 张独立内容 FTS5 虚表 + 3 个同步触发器 + 4 个索引**：

1. **`system_meta(key PK, value_json, updated_at)`**：全局键值杂项表，实际承载了：`coordinator_token_hash`（加盐 SHA-256）、`state_version`、`eval_epoch_version`、`eval_epoch_frozen`、`eval_epoch_melted`、`obs_seq`、`lib_seq`、`parse0_contract`、`ready_queue`、`pending_revalidation`、`anchor_stats`、每个会话的状态对象 `session:<session_id>`、阶段一审稿存档 `review_stage1:<session_id>`、失效前提阻断标志 `invalid_premise_block:<node_id>` 及迟到交接记录 `late_handoff:<node_id>:<hex>`。
2. **`lineage_nodes`**：
   - 字段：`node_id (PK)`, `parent_id (FK self)`, `family_id`, `tree_depth`, `first_reflection_unlocked (0/1)`, `branch_status ('active'|'paused_4b'|'closed_4a'|'merged')`, `handoff_note_md`, `will_md`, `retained_candidate_id`（刻意不加外键防止与 `candidates` 产生循环插入死锁）, `reopen_condition`, `briefing_snapshot_md`, `bound_state_version`, `created_at`。
3. **`candidates`**：
   - 字段：`candidate_hash`, `node_id (FK -> lineage_nodes)`, `artifact_path`, `eval_status`, `source_session_id`, `created_at`；
   - 主键：`PRIMARY KEY (candidate_hash, node_id)`（第 2 轮从单主键改造而来，用于防止跨血统提交相同代码发生碰撞覆盖）。
4. **`observations`**：
   - 字段：`obs_id (PK, [Obs###])`, `node_id (FK)`, `question_id`, `claim_summary`, `candidate_hash`, `domain`, `evaluator_spec_json`, `condition_json`, `session_id`, `eval_epoch_version`, `validity_state ('VALID'|'EXECUTION_ERROR'|'CONFOUNDED'|'INVALIDATED'|'PENDING_REVALIDATION')`, `raw_metrics_json`, `raw_output_path`, `comparable_rank_score (REAL NULL)`, `dep_slots_json`, `run_claim_id`, `cost_usd`, `tokens_used`, `created_at`；
   - 约束：复合外键 `(candidate_hash, node_id) REFERENCES candidates(candidate_hash, node_id)` 及 `UNIQUE (node_id, run_claim_id)`（实现同节点幂等、跨节点不冲突）。
5. **`library_entries`**：
   - 字段：`entry_id (PK, [F###]/[R###]/[B###])`, `ledger_tier ('L1'|'L2'|'L3')`, `family_id`, `title`, `claim_scope_md`, `justification_md`, `status ('active'|'recheck_triggered'|'downgraded'|'retracted_premise_invalid'|'retracted_insufficient_support')`, `read_depth ('full_text'|'specified_sections'|'abstract_only')`, `support_scope`（`GPT-Rosalind` 5 级枚举）, `eval_epoch_version`, `created_from_node_id (FK)`, `created_at`。
6. **`epistemic_edges`**：
   - 字段：`edge_id (PK)`, `src_id`, `dst_id`, `edge_track ('FACT_LOG'|'CLAIM_DECLARED')`, `edge_type ('REQUIRED_PREMISE'|'INDEPENDENT_SUPPORT'|'MOTIVATING_REF'|'READ'|'RETRIEVED'|'USED_TOOL'|'PRODUCED')`, `metadata_json`, `created_at`。
7. **FTS5 虚表与防注入**：
   - `lineage_fts(node_id UNINDEXED, family_id UNINDEXED, handoff_col_a_md)`：独立内容表，**仅由写入层切出 A 栏同步更新**，不存 B 栏；
   - `library_fts(entry_id UNINDEXED, ledger_tier UNINDEXED, family_id UNINDEXED, title, claim_scope_md)`：由触发器随 `library_entries` 自动增删改同步；
   - `sanitize_fts5_query`：剥离 FTS5 元字符与保留字（`AND/OR/NOT/NEAR`），逐词构造 `<target_col> : "<escaped>"` 字面匹配防侧信道列注入。

### 4.3 错误码、双栏切分与外键阻断辅助
- **8 个正交核心错误码**（第 2 轮从初版 61 个 `FAIL_CLOSED_*` 错误码精简收敛）：`ERR_AUTH`, `ERR_INVALID_INPUT`, `ERR_NOT_FOUND`, `ERR_CONFLICT`, `ERR_LOCKED`, `ERR_INVARIANT`, `ERR_EXECUTION`, `ERR_STORAGE`。
- **双栏手记切分（`_find_column_headers` / `split_handoff_columns` / `has_dual_column_structure`）**：
  - 逐行扫描手记文本，用 CommonMark 围栏状态机跳过代码块（第 3 轮修补了“反引号 info string 内含反引号应视为行内代码跨度而非开围栏”的围栏翻转绕过），要求围栏外恰好存在 1 个 A 栏标题和 1 个 B 栏标题且 A 在 B 前（支持 `### A 栏` 或 `### Column A`）。
- **外键阻断校验（`validate_handoff_refs_exist`）**：
  - 校验手记 `claimed_refs_json` 中的每条 `[Obs###]` / `[F###]` / `[R###]` / `[B###]` 在 `observations` 或 `library_entries` 中真实存在，且边类型必须属于 `REQUIRED_PREMISE | INDEPENDENT_SUPPORT | MOTIVATING_REF`，否则抛 `ERR_NOT_FOUND` / `ERR_INVALID_INPUT`。

---

## 五、 已实现成果详录（二）：核心 MCP 服务与协同内核（`mcp_server/greatwall_core_mcp.py`，3,253 行）

该单文件承担了整个系统的状态机、权限隔离、MCP 协议层、盲审脱敏、双轨审计、水位控制、以及 `RQGM` 数学与重评内核。

### 5.1 协议与帧格式兼容（L3137–L3253）
- 实现了标准 `stdio JSON-RPC 2.0`（`protocolVersion: "2024-11-05"`），支持 `initialize`、`ping`、`tools/list`、`tools/call`；
- `_read_next_message` / `_write_message` 自动嗅探并原样回写 **逐行 NDJSON**（Antigravity 默认）和 **LSP `Content-Length:` / `Content-Type:` 头帧**。

### 5.2 会话鉴权、水位控制与盲审物理剥离基础设施
1. **双重令牌与角色隔离机制**：
   - 初次调用 `manage_eval_epoch(action="init_parse0")` 建库时生成 `coordinator_token` 并仅返回给调用者，数据库 `system_meta` 仅存加盐 SHA-256 哈希；后续管理操作均需 `hmac.compare_digest` 校验该令牌；
   - 协调器调用 `register_session` 为每个子代理签发随机高熵 `session_id`（若外部传入则强制 `len >= 20`、ASCII 无空白、不同字符 `>= 6` 防低熵碰撞），绑定 `{role, bound_node_id, blind_locked, char_budget, est_chars, max_effective_tokens, reflect_hint_sent, stage1_locked, trial_count, recent_scores}`；
   - 任何未注册或越权调用（如 `explorer` 调用 `promote_or_triage_branch`、或非法尝试自解锁）会通过 `_record_unauthorized_attempt_and_raise` 在独立写事务中记入 `epistemic_edges (edge_track='FACT_LOG', edge_type='USED_TOOL', authorized=False)` 再抛出错误（注：部分只读入口如 `get_lineage_briefing` / `read_lineage_graph` / `query_library_mcp` 在未注册 `session_id` 时仅抛 `ERR_AUTH` 未记 `FACT_LOG`）。
2. **启发式上下文水位与 `Steering Feedback`（`_update_session_watermark_and_steering`, L331–L404）**：
   - 取 `max(历史峰值, 调用方传入 explicit_context_tokens, int(est_chars / 3.8))` 作为 `effective_tokens`（单调不减），不仅试验提交会累计字符，连 `get_lineage_briefing` / `read_lineage_graph` / `query_library_mcp` 返回的文本长度都会原子累加到 `est_chars`；
   - 当 `pct >= 0.37` 且允许触发提示时（未解锁 `explorer` 至少须已有 1 条 `VALID` 观测才允许触发，防止故意提交报错消耗水位偷解锁），设 `reflect_hint_sent=True` 并发出 `META_REFLECTION_AND_HOLIDAY`；
   - 当 `pct >= 0.70` 或 `effective_tokens >= 250000` 发出 `FORCE_HANDOFF_STOP`；
   - 当 `trial_count >= 5` 且最近 3 次得分均未超过此前历史最高分时发出 `COST_NOTE`。
3. **盲审物理剥离与他会话脱敏（`_sanitize_*`, L412–L470）**：
   - 所有只读接口永久剥离 `observations.evaluator_spec_json` 并对 `condition_json` 递归剥离 `hidden_*`/`secret_*`；
   - 非盲审模式下，对非本会话的 `observations.session_id` 与 `candidates.source_session_id` 统一替换为 `"REDACTED_OTHER_SESSION"`；
   - 当 `reviewer` 处于 `blind_locked=True`（阶段一盲审未解盲）时，服务端**物理移除**以下字段：`handoff_note_md`、`handoff_col_b_md`、`will_md`、`ancestor_wills`、`briefing_snapshot_md`、`reopen_condition`、`justification_md`、`observations.comparable_rank_score`、`observations.session_id`、`observations.raw_output_path`、`candidates.source_session_id`、`lineage_nodes.family_id`、`library_entries.family_id`、`library_entries.created_from_node_id`。

### 5.3 暴露给 Agent 的 8 个扁平 MCP 工具原语清单

| # | 工具名 | 允许角色 | 核心输入参数（均含公共 `workspace_root=""`） | 实际内部行为与门禁逻辑 |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `get_lineage_briefing` | 全员 | `session_id, node_id` | 先用短命 `?mode=ro` 查询节点、父辈/祖父辈近 1–2 代遗嘱、候选、观测、关联库条目；`explorer` 限制仅能读自身 `bound_node_id` 或同血统已解锁节点；再开写事务为返回观测写 `FACT_LOG: RETRIEVED` 并累加水位，返回 `steering_feedback`。 |
| 2 | `read_lineage_graph` | 全员 | `session_id, query_type (node \| fts_search \| tree_ancestors \| observations), target_id, keyword, family_id, limit` | 短命 `?mode=ro` 查询。`explorer` 未过首轮反思锁直接 `ERR_LOCKED`，`family_id` 强制锁死为自身血统且查询他节点时要求目标已解锁；盲审 `reviewer` 传非空 `family_id` 直接 `ERR_LOCKED`，且做物理剥离；`tree_ancestors` 使用 `WITH RECURSIVE`（含 `lvl < 64` 与路径防环）；查询完开写事务记 `FACT_LOG: RETRIEVED` 并累加水位。 |
| 3 | `query_library_mcp` | 全员 | `session_id, ledger_tier (L1\|L2\|L3), query, entry_id, read_depth (full_text\|specified_sections\|abstract_only)` | `explorer` 未解锁拒读 `L2/L3`、读 `L1` 限制同血统；盲审模式下 FTS5 强制仅匹配 `title` 列并剔除 `justification_md` 等；真实按 `read_depth` 裁剪返回字段（`abstract_only` 只返摘要、`specified_sections` 加 `claim_scope_md`、`full_text` 才含 `justification_md`）；写 `FACT_LOG: READ` 并累加水位。 |
| 4 | `submit_trial_observation` | `explorer`, `coordinator` | `session_id, node_id, run_claim_id, candidate_path, domain, evaluator_spec_json, linguistic_prediction, context_tokens, total_context_window` | 按 `(node_id, run_claim_id)` 检查同节点幂等；将候选源码绝对路径复制一份快照至 `artifacts/snapshots/`（防工作区销毁断链）；释放 DB 锁后同步调用 `isolated_runner.run_isolated_evaluation`；拿到结果后开启 `BEGIN IMMEDIATE` 写事务，**重新核对当前 `eval_epoch_version`**（修补了第 2 轮 TOCTOU 竞态：若评估期间纪元已升级，则将 `VALID` 降格入队 `PENDING_REVALIDATION` 且分数置 `NULL`），写入 `candidates`、`observations`、`FACT_LOG: PRODUCED/USED_TOOL`，更新水位。 |
| 5 | `submit_node_handoff` | `explorer`, `lineage_companion`, `coordinator` | `session_id, node_id, bound_state_version, eval_epoch_version, handoff_note_md, will_md, claimed_refs_json, trigger_first_reflection` | 校验 `len < 2000` Unicode 字符与双栏结构；拒绝非正或未来版本号；校验外键存在；检查 `trigger_first_reflection` 是否合法（`explorer` 必须已有 `reflect_hint_sent=True` 且至少 1 条 `VALID` 观测）；若声明依赖了已作废前提（`has_invalid_premise`），拒绝覆写主表并将本节点观测直接标为 `INVALIDATED` + 写阻断标记；若版本号落后（`is_version_late`），拒绝覆写主表与 `lineage_fts` 并标为 `PENDING_REVALIDATION`；正常提交则更新 `lineage_nodes`、拆 A 栏更新 `lineage_fts` 并写 `CLAIM_DECLARED` 边。 |
| 6 | `promote_or_triage_branch` | 仅 `reviewer` 与 `coordinator` | `session_id, node_id, triage_level, action, payload_json` | `explorer` 调用直接写越权 `FACT_LOG` 并拒绝。按 `action` 分流：<br>• `submit_review_verdict`（`reviewer`）：须带非空 `evidence_ledger` 与 `verdict`，若 `stage1_locked=True` 禁止重放篡改；<br>• `auditor_salvage`（`reviewer`）：引用 `VALID` 观测将废墟引理直入 `L3`（置空 `family_id`）；<br>• `triage_decision`（`coordinator`）：`Routine/L1/L2/L3/L4a/L4b`（L4a 强校验反证/阻碍证明写入 `L2` 并封死；L4b 必写 `reopen_condition` 入 `ready_queue`；局部常规分诊不递增全局 `state_version`）；<br>• `fork_branch`（`coordinator`）：支持 `orthogonal`（开新 `family_id`）/ `lateral` / `cross_pollinate`；<br>• `reopen_ready_queue` / `dispatch_ready_queue`（`coordinator`）；<br>• `invalidate_observation`（`coordinator`）：沿 `CLAIM_DECLARED` 传播（`REQUIRED_PREMISE -> retracted_premise_invalid`、`INDEPENDENT_SUPPORT -> recheck_triggered`、`MOTIVATING_REF` 不连坐），并递增 `state_version`。 |
| 7 | `audit_provenance_edges` | `process_advisor`, `coordinator` | `session_id, node_id, family_id` | 对比 `FACT_LOG`（`READ`/`RETRIEVED`/`PRODUCED`）与 `CLAIM_DECLARED`，结合 `(created_at, rowid)` 严格时序检测：**未读先引**（`UNREAD_CITATION`）、**越权跨血统引用**（`CROSS_LINEAGE_L1_CITATION`）、**未解锁提前引用**、及**越权工具调用记录**（`UNAUTHORIZED_TOOL_ATTEMPT`），对返回 `metadata` 做脱敏掩码。 |
| 8 | `manage_eval_epoch` | `coordinator` | `action, payload_json, session_id, coordinator_token` | 9 个管理动作：`init_parse0`（建库并签发 `coordinator_token`）、`register_session`、`unlock_blind_stage2`（校验已交阶段一 `evidence_ledger` 后解盲并锁死 `stage1_locked=True`）、`freeze_epoch`、`meltdown_upgrade`（升纪元+擦除旧 `VALID` 分数入队重评）、`anchor_eval`（计算纯标准库 $BB_\epsilon$ 与 $Q_P$ 决定是否晋升）、`selective_erase`（按 `slot_id` 擦除分数入队）、`lazy_reval`（批量重评队列）、`skill_ledger_update`（原子更新 `SKILL_LEDGER.json` 的 $S/F$ 计数并检查落盘）。 |

---

## 六、 已实现成果详录（三）：跨进程隔离评估器与三领域适配器（`evaluators/`）

### 6.1 `evaluators/isolated_runner.py`（579 行）
实现了**两阶段双子进程物理隔离**，全文件无 `pickle`：
- **Stage A（执行子进程）**：
  - 在独立 `TemporaryDirectory` 中生成 `_stage_a_runner.py` shim，通过 `python -I`（Python 隔离模式）+ `_build_clean_env`（仅保留 `PATH`/`SYSTEMROOT`/`WINDIR`/`COMSPEC`/`PATHEXT` 等最小环境变量，剥除 `PLUGIN_DATA`/`GREATWALL_DB_PATH`/`COORDINATOR_TOKEN`）运行候选代码；
  - 调用 `_strip_hidden_recursive` 递归剔除 `public_input` 内一切 `_HIDDEN_SPEC_KEYS`（如 `ground_truth`, `reference_u_final`, `reference_frontier`, `r_nadir`, `expected_theorem_sha256` 等）与 `hidden_*`/`secret_*`；
  - 候选返回值仅通过沙箱内 `candidate_output.json` 文件接收，**彻底忽略候选 `stdout`**；并将原始输出快照持久化为 `artifacts/outputs/cand_out_<hash>.json` 供后续懒重评使用。
- **Stage B（独立计分子进程）**：
  - 再起一个 `python -I` 子进程执行本文件 `--stage-b` 入口，屏蔽 Stage B 的 `stderr`/异常堆栈回流，仅输出脱敏判决字典（`validity_state`, `raw_metrics`, `domain_invariants_passed`, `comparable_rank_score`, `failure_category`, `raw_output_path`）；
  - 通用校验关卡：非字典拦截 → 递归拦截 `NaN`/`Inf` → `required_keys` 校验 → `expected_length` 校验（排除 `bool`）→ `check_non_constant_key` 退化常量拦截 → 分发至 `domains/` 适配器（`generic` 域保留候选输出中的数值 `score`）。
  - 额外提供 `run_stage_b_revaluation`，供 MCP `lazy_reval` 直接对历史持久化输出文件在独立子进程重算分数，防止直接信任产物里自报的 `"score"` 字段。

### 6.2 三领域适配器（`evaluators/domains/`，合计 1,101 行）
1. **`physics_sim.py`（421 行）**：针对一维守恒律（如 Burgers 方程）编写的领域检查器。
   - 校验 `u_init`/`u_final`/`dx` 合法性与题目锚定（防止候选自己修改初值或把 `dx` 缩成 `1e-12` 逃避误差惩罚）；
   - 若为 `outflow`/`open` 边界且未提供参考解及净通量规格（`expected_net_mass_change` / `inflow_flux` + `outflow_flux`），直接判 `INVALIDATED / MISSING_BOUNDARY_FLUX_SPEC`（第 3 轮新增）；
   - 检查质量守恒、`u_history` 首尾与中间帧、二次凸熵非增 $E(u) = 0.5\sum u^2 dx$、以及针对对称/跨声速膨胀激波的一套离散 Oleinik 单侧 Lipschitz 衰减局部判据（第 3 轮为解决第 2 轮全局总熵差放水漏洞而重写）。
2. **`formal_proof.py`（475 行）**：针对 Lean 4 与结构化证明义务依赖图的检查器。
   - 对规范化命题文本计算 SHA-256 锁定原命题不可篡改；
   - 实现了词法扫描器 `_strip_lean_comments_and_strings`（剥离 `--` 和嵌套 `/- ... -/` 注释及字符串）检查 `#print axioms <target_name>` 并强制追加（第 3 轮修补了注释诱饵绕过）；
   - 校验禁止 `sorryAx`、区分 `pure_kernel`（仅允许 `propext`/`Classical.choice`/`Quot.sound`）与 `external_certificate`；支持拉起本机 `lean` CLI（当前本机未安装 Lean 4，走可选结构化验证或 `require_lean_cli=True` 拒止）；
   - 对 `obligations` 依赖图执行三色 DFS 拦截重复 ID（第 3 轮新增）、悬空依赖与依赖环，递归统计实际已证比例而不强制局部子目标单调递减。
3. **`pareto_frontier.py`（205 行）**：多目标优化检查器。
   - 支持向量或字典目标，使用默认 `numerical_tol=1e-12` 容差过滤 `r_nadir` 底线（任一维跌破即 `INVALIDATED / NADIR_FLOOR_VIOLATED`）；
   - 对比 `reference_frontier` 判定 Pareto 支配关系、计算矩形超体积与加权标量，并在非支配且至少一维超过前沿极值 `novelty_margin` 时打标 `level3_candidate=True`。

---

## 七、 暴露的问题清单、测试实况与暂停时刻精确现场

### 7.1 暂停前全量自动化测试现状
`tests/` 下共有 3 个全部基于真实 SQLite WAL 文件和真实子进程的测试文件（共 2,580 行，无 Mock、无随机概率模拟）：
- `tests/test_core_db_and_ledger.py`（1,673 行，15 项测试）
- `tests/test_isolated_runner.py`（562 行，5 项测试）
- `tests/test_mcp_stdio_server.py`（345 行，3 项测试）

在团队暂停后于工作目录实测 `python -W default -m unittest discover -s tests -p 'test_*.py' -v` 结果为：
- **22 / 23 通过，1 项失败**（耗时 `12.971s`，无 `ResourceWarning`）。
- **唯一失败项**：`test_domain_physics_sim_burgers`（`tests/test_isolated_runner.py:463`），原因仅仅是 `worker_m2_r3` 在第 3 轮刚改完 `physics_sim.py`（禁止缺省通量的 `outflow` 免检放行，返回 `INVALIDATED / MISSING_BOUNDARY_FLUX_SPEC`），还没来得及同步修改 `tests/` 里对应的旧断言，即被暂停。

### 7.2 M2 两轮验证波次发现的缺陷与暂停时刻尚未收口的尾项

1. **M2 第 1 轮暴露并已在第 2 轮修掉的主要问题**：
   - 违背极简美学产生的 61 个碎裂 `FAIL_CLOSED_*` 错误码 → 已收敛为 8 个正交 `ERR_*`；
   - `candidates` 单主键导致跨血统提交同一脚本时发生碰撞、共享 `run_claim_id` 越权回放 → 已改为复合主键 `(candidate_hash, node_id)` 与 `UNIQUE (node_id, run_claim_id)`；
   - 局部 `triage_decision` 误递增全局 `state_version` 引起无辜平行分支交接被误伤 → 已改为仅前提作废/纪元升级时递增；
   - 双栏正则误切代码围栏内的 `### B 栏` 及 `#### B 组实验` → 已改用逐行状态机；
   - `lazy_reval` 曾直接读取产物中自报的 `"score"` 且可能洗白作废记录 → 已改为只重评 `PENDING_REVALIDATION` 并复用 Stage B 子进程重算。

2. **M2 第 2 轮对抗测试发现的深水区漏洞及其截至暂停时刻的修复进度**：

| 第 2 轮暴露的问题 | 问题实质（简述） | 第 3 轮暂停时刻代码现场 |
| :--- | :--- | :--- |
| **内联反引号围栏翻转** | 手记首行写 ```` ```inline``` text ```` 导致状态机误进入代码块，跳过真实 `### B 栏` 将主观秘密漏进 A 栏与盲审 | ✅ **已在 `db_schema.py:397` 修复**（按 CommonMark 规则剔除 `info` 含反引号的行内跨度，且闭合行后仅允许空白）。 |
| **TOCTOU 纪元竞态** | `submit_trial_observation` 跑子进程期间若并发触发 `meltdown_upgrade` 升级纪元，子进程跑完回来未复查当前纪元直接按旧纪元 `VALID` 落库 | ✅ **已在 `greatwall_core_mcp.py:1345-1359` 修复**（写入事务内重读 `cur_epoch_now`，过期则自动转入 `PENDING_REVALIDATION`）。 |
| **`condition_json` 隐藏键直通 & 盲审 `raw_output_path`** | 嵌套在 `public_input` 内的隐藏键直通写进 DB 读出，且盲审未剥 `raw_output_path` | ✅ **已在 `greatwall_core_mcp.py:438, 444, 1305` 修复**。 |
| **`has_invalid_premise` 交接被拒后仍可复活** | 交接引用作废前提被拒但未记录阻断边，导致随后 `lazy_reval` 将该节点观测洗回 `VALID` | ✅ **已在 `greatwall_core_mcp.py:1636-1694` 修复**（直接置 `INVALIDATED` 并写 `invalid_premise_block:{node_id}`）。 |
| **`physics_sim` Oleinik 判据放水 & 开放边界免检** | 无熵修正 Roe 在伴随压缩激波/微粘性时绕过全域总熵判据；`outflow` 缺省通量直接置 `True` 放行爆炸解 | 🔄 **源码已改完（`physics_sim.py:176-363`），但尚未经第 3 轮挑战者复验，且旧测试 `L463` 尚未更新**。 |
| **`formal_proof` `#print axioms` 诱饵 & 重复 ID** | `-- #print axioms` 注释绕过追加检查；重复 `obligation.id` 后者覆盖前者 | 🔄 **源码已改完（`formal_proof.py:35-140`），尚缺 `require_lean_cli=True` 真输出校验与新测试**。 |
| **`isolated_runner` 单配 `check_non_constant_key` 绕过** | 候选返回标量而非列表时跳过常数退化检查 | ✅ **已在 `isolated_runner.py:217` 修复**（非列表直接拦截）。 |
| **`pareto_frontier` 省略 `objective_names` 键序错位** | 不排序改保留插入序 | ✅ **已在 `pareto_frontier.py:47` 修复**（不再 `sorted()`，保留字典序）。 |
| **`lazy_reval` 持大锁跑外部子进程** | `with rw_immediate_tx(rw_conn):` 锁住整个库再循环拉起 Stage B 子进程，超过 5 秒致全库其他并发操作报 `database is locked` | ❌ **暂停时尚未修改**（`greatwall_core_mcp.py:2723-2807` 仍在事务内同步调用 `run_stage_b_revaluation`）。 |
| **`skill_ledger_update` 跨工作区写穿** | `allowed_roots` 放入了整个裸 `PLUGIN_DATA` 根目录而非仅 `paths["data_dir"]`，工作区 1 可改写工作区 2 文件 | ❌ **暂停时尚未修改**（`greatwall_core_mcp.py:2828-2830` 仍包含 `plugin_data_env`）。 |
| **其它次要未修补缺口** | ① `read_lineage_graph` 查询同血统他节点未校验目标 `first_reflection_unlocked == 1`；② `audit_provenance_edges` 对无绑定节点代交跨越血统 `[Obs###]` 引用的检测与部分未注册只读接口漏记越权 `FACT_LOG` | ❌ **暂停时尚未修改**（`worker_m2_r3` 正准备修改 `mcp_server/` 时被暂停）。 |

---

## 八、 客观规模与体量观察（供设计对话参考）

- **截至暂停时刻的代码膨胀度**：仅完成基础设施层 M2（插件外壳与编排层 M3 尚为零行），当前已落盘的 12 个 `.py` 文件代码总量达 **8,109 行**（另有 `宿主机边界与文献源码对齐说明.md` 164 行 / 46.4 KB）：
  - `mcp_server/`：3,833 行（仅 `greatwall_core_mcp.py` 单文件达 **3,253 行** / 140 KB）
  - `evaluators/`：1,696 行（其中 3 个特定科学领域适配器占 **1,101 行**）
  - `tests/`：2,580 行
- **待人机协同确认的核心议题线索**：
  1. 原设计期望的“极简编排插件”与当前 3,253 行全权服务端状态机之间的定位差异（尤其是针对 Antigravity `TypeName="self"` 兜底与无原生 Token 注入的假设性防御是否过度复杂）；
  2. “通用编排沙箱底座”与“具体学科判定逻辑（如 `physics_sim.py` 内置偏微分方程 Oleinik 判据）”的职责边界划分；
  3. 尚未动笔的 M3（`SKILL.md` 编排闭环 + 4 类角色契约）与 M4（本机真实挂载与极简端到端实验）在原设计中的准确形态与简化空间。
