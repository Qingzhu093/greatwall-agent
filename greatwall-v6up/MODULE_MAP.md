# GreatWall V6-Up 模块地图（MODULE_MAP · `v0.3.4`）

面向人类协作者与后续接手 AI Agent 的一页架构导航：快速定位代码边界、四大工程分层红线与整机验收命令。顶层设计论文见 [`../docs/agent_kb_v0_3/`](../docs/agent_kb_v0_3/README.md)。

---

## 1. Python 核心与单写真相源（`core_python/`）

> **并发与一致性铁律（`v0.3.4`）**：**并发纯只读（`open_ro_connection` + `ro_consistent_tx`）+ 并发纯外部隔离计算（锁外 100% 并行，含观测代码快照冻结、`DISCRIMINATOR` 冻结快照直测、论文胶囊打包与 Stage 3 不可变冻结目录 SHA-256 计算）+ 严格进程级单写者短锁记总账（`_SINGLE_WRITER_LOCK` + `rw_immediate_tx`）+ 持久化事务 Outbox (`runtime_effects`) 并发车道驱动异步副作用**。

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `mcp_server/db/` | 模块化数据底座：`enums.py`（权威枚举，含 `CORE/ADDENDUM/SUPERSEDED`）、`schema_base.py`、`schema_v03.py` ~ `schema_v034.py`（仪器使用手册列、源头三层分拣列、`DISCRIMINATOR` 目标节点与评测报告列、`human_review_notes_md`、多文献 `fulfilled_ref_ids_json`）、`migrations.py`（幂等热迁移 + 4 防篡改硬触发器 + 1 纪元触发器 + 外键校验） | 禁止直接 `ALTER RENAME` 不开 `PRAGMA legacy_alter_table = ON`；严禁破坏防篡改/L3 盲审硬触发器 |
| `mcp_server/db_runtime.py` & `db_schema.py` | 真只读连接、进程级单写者锁 `_SINGLE_WRITER_LOCK`、异常安全连接关闭与薄聚合门面（`<100` 行） | 写短事务内禁止包含耗时子进程或大目录哈希计算 |
| `mcp_server/tool_registry.py` & `tool_specs_*.py` | **45 窄工具 × 8 角色单一契约源（`v0.3.4`）**：`tool_specs_common.py`、`tool_specs_research.py`、`tool_specs_governance.py` 分域定义，`tool_registry.py` 薄门面聚合（新增外藏学术检索 `query_academic_sources`） | 严禁 import 业务实现 `tools_*.py` 或 `control_plane/` |
| `mcp_server/greatwall_core_mcp.py` & `control_plane_dispatch.py` | 双池并发 stdio JSON-RPC 2.0 入口（`fast_pool` / `compute_pool`）、`$/cancelRequest` 真取消注册表、45 窄工具与控制面原语分发 | 严禁堆砌 SQL 事务或重复手写工具 Schema |
| `mcp_server/mcp_core_helpers.py` & `mcp_schema_docs.py` | RBAC 鉴权、路径安全、统一回执外壳与 45 工具全量中文 Schema/枚举增强 | 严禁反向依赖 `tools_*.py` 或 `control_plane/` |
| `mcp_server/control_plane/` | 无环单写者子域：`tree_frontier` & `tree_worktree_prep`（Top-5 有界前沿池、Pull 驱动跨树洁净工作树 `.greatwall_donors/DONOR_INDEX.md`、自适应二层禁区簇目录 `<=8 FLAT / >8 CLUSTERED`）、`paper_capsule`（`supporting/raw_logs/` 分离配额与 `CAPSULE_API.md`）、`blind_sandbox`（自动挂载 `parent_baseline_readonly/` 与 `INCREMENTAL_DIFF.md`）、`wave_engine`、`wave_ledger`（极简三卡）& `wave_verdict_actions`（仅新 `CORE` L3 拦 `ARCHIVE_FAMILY`、`AUTOPILOT` 物理禁用 `PAUSE_FOR_HUMAN`）、`operator_policy` & `operator_ops`（无债守恒 $\sum k_i \le M$ 与可逆休耕 `k_i=0`）、`workspace_sync`（同步镜像 `inputs/instruments/manuals/`）等 | 严禁反向 import `tools_*.py`；单文件保持 `<1000` 行；严禁按历史 `branch_id` 盲取父代看板 |
| `mcp_server/tools_*.py` & `academic_search_engine.py` & `works_discriminator_eval.py` | 8 角色窄工具实现：`tools_chief` + `tools_operator`、`tools_explorer_eval` + `tools_explorer_pull`（L0 `<4KB` 轻量骨架、`INST:<id>` 0% 手册直查、`entry_tier_filter` 与 1-hop 漫游）、`tools_companion` + `tools_companion_handoff`（`ENV_FAILURE` 不入全树禁区、37% 诊断注入、母本/取代声明）、`academic_search_engine` + `tools_library_roles` + `tools_internal_survey`、`tools_verifier` + `tools_verifier_helpers`（同事务原子定性 `CORE/ADDENDUM/SUPERSEDED` 与非阻塞 `delivery_notes_md`）、`tools_works` + `works_discriminator_eval`（强制手册门禁与冻结快照直测） | 禁止恢复已退役角色；严禁 `external_surveyor` 访问本地文件或院内成果 |
| `evaluators/isolated_runner.py` & `control_plane/observation_artifacts.py` | 三档（`probe`/`official`/`heavy`）四态隔离仪器执行器、校准门禁、`cancel_event` 强杀子进程树与锁外冻结观测瞬间代码快照 | 严禁向探索者泄露 `_hidden_calibrations/` |
| `agents/*.md` & `config.json` | 8 份 `v0.3.4` 角色系统提示词与全局参数（有效窗口、保护期、研讨会追辩上限、配额默认参数） | 修改工具名须同步更新对应 `.md`（架构门禁强制校验） |

---

## 2. DSH Cordis 插件层与模块化前端（`dsh_plugin/`）

> **与 DSH `0.2.2-rc.5` 的原生融合**：单源 `cordis.patch.yml` Preset（含 `headless` Profile 条件回退注册表）、动态探测 `@deepseek-ai/schemastery` + Standard Schema v1 回退、`ctx.agents.resume` 确定性会话唤醒、`@deepseek-ai/dsh-action-cards` 原生 `Executive Diff` 待拍板卡、`source.rpcId` 人类插话让权与当面直执凭证、零第三方依赖前端打包 `client_src/ -> lib/client.js`。

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `cordis.patch.yml` & `lib/presets.js` | **单源角色 Preset**（覆盖全院 8 角色 + `headless` 无感激活回退）：`greatwall-chief`、`greatwall-explorer`（严禁开 `pruner`）、`greatwall-verifier`、`greatwall-companion`、`greatwall-works`、`greatwall-external-surveyor`（唯一联网）、`greatwall-chronicler`、`greatwall-db-only` | 严禁给 `explorer` 开 `dsh-compaction-tool-result-pruner`；严禁写磁盘 Preset 文件 |
| `lib/runtime/` | 设施运行底座：`instance_lock.js`（`host.lock` 防双活）、`worker_slots.js`（`maxWorkers + 1` 人类保留槽）、`transient_retry.js`、`effects_consumer.js`（SQLite Outbox 60s 租约消费） | 不做科研业务裁决 |
| `lib/sessions/` | `human_takeover.js`（`source.rpcId` 人类让权）与 `chief_runtime.js`（树感知置顶锚点卡、饱和/路灯/口径歧义高信噪比收件箱、带 `Executive Diff` 的 `greatwall_proposal` Action Card） | 严禁任何大模型 MCP 工具伪造 `caller: 'human_ui'` |
| `lib/orchestrator.js` & `lib/orchestrator/` | 后台事件池主控 + 编排子域：`dispatch_stage1.js`（0 缺口零 Token 快检、Stage 1 诊断透出与初始种子树建档）、`dispatch_stage2.js`（多游标树原子预认领派发、盲审宿主强绑定 `review_id`、研讨会期间本子题停新派）、`dispatch_stage3.js`、`wave_conference_runner.js`（独立参会伴随会话 `gw-comp-<nid>-<cid>`、看板挂帖/跟帖、动态追辩 `<=3` 轮与《研讨会公报》驱动） | 不直接写 SQLite；`resume` 严禁扫盘静默升版 |
| `lib/agent_session_host.js` & `lib/host/` | 会话宿主、8 角色原生工具断言（`read_image` 设为可选以兼容纯文本模型）、`capability_mount.js`（37% 首拍物理卸载解锁工具、参会态物理卸载写工具） | **红线**：保留 `_inheritParentPermissionState`；收尾严格先 `dispose()` 再 `archiveSession()` |
| `lib/pair_lifecycle.js` & `lib/read_isolated_sandbox.js` | 单节点 `0%→37%(双拍只读锁死苏格拉底真P2P)→52%→70%` 生命周期编排、双向隔离 Guard（放行 `papers/<slug>/`、只读保护 `.greatwall_donors/` / `.greatwall_intra_donors/` / `.greatwall_library/`、隔离盲审双区、向 `gw_chief` 只读放行外置 `library_capsules/` 与 `snapshots/`） | 严禁恢复 `evalCount >= 1` 反思锁；严禁向运行中探索者广播粗暴 steer |
| `client_src/` + `tools/build_client.mjs` → `lib/client.js` | 模块化右侧工作台源码（子题判据进度与信号灯、多游标学派树森林图、`L3` 微型论文胶囊浏览器、《研讨会公报》与看板交锋流、运行安排大盘） | 严禁引用 `@deepseek-ai/dsh-client-ui-primitives`；仅使用 DSH `--dsw-alias-*` 主题令牌 |
| `tools/doctor.mjs` | 运行环境、Python↔Node 45 工具 × 8 角色跨层契约、Preset、前端红线与 DSH 挂载一键体检 | 零额外 npm 依赖，支持 `--json` |

---

## 3. 验收与防腐门禁命令

在 `greatwall-v6up/` 目录下执行以下验收。跨层契约由 Python 注册表生成至 `dsh_plugin/lib/contracts.generated.json`，随前端一并构建。

```powershell
# 1. Python 全量单元、旧库无损迁移、多游标谱系树、论文胶囊、双区盲审与公报收敛测试
pwsh -NoProfile -Command "python -m unittest discover -s tests -p 'test_*.py' -v"

# 2. Node 前端产物构建、全量单测、v0.3.3 运行时/总控扩权/研讨会测试与契约体检
pwsh -NoProfile -Command "Set-Location dsh_plugin; node tools/build_client.mjs; npm test; npm run doctor"
```
