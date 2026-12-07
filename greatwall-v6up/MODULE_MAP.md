# GreatWall V6-Up 模块地图（MODULE_MAP · `v0.4.3-alpha.7`）

面向人类协作者与 AI Agent 的一页架构导航：快速定位代码边界、工程分层红线与全栈验收命令。顶层架构说明见 [`../ARCHITECTURE.md`](../ARCHITECTURE.md)，四大子系统白皮书与精确 SQLite DDL 见 [`../docs/agent_kb_v0_3/README.md`](../docs/agent_kb_v0_3/README.md)。

---

## 1. Python 核心与单写真相源（`core_python/`）

> **并发、读写分离与体量铁律（`v0.4.0`）**：
> 1. **并发一致性**：并发纯只读（`open_ro_connection` + `ro_consistent_tx`）+ 锁外单次独立拷贝微仓库快照（废除同卷硬链接与本地克隆只读锁，远端原件不可变 × 本地副本可写）+ 严格进程级单写者短锁记总账（`_SINGLE_WRITER_LOCK` + `rw_immediate_tx`）+ 持久化事务 Outbox (`runtime_effects`) 异步驱动治理角色；
> 2. **JSON 严进 × Markdown 雅出**：写操作一律经强 Schema JSON 落 SQLite；模型全景阅读视图（`pull_lineage(tree)`、`get_library_overview`、`chief_read("question/<Q>/dashboard")`）由 Python 实时编译为纯净高信噪比 Markdown；
> 3. **模块化红线**：全仓核心 `.py` / `.js` 源码单文件严格 **`< 900` 行**（由 `tests/test_architecture_contracts.py` 强制门禁）。

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `mcp_server/db/` | 净室 `v0.4.3` 数据底座：`enums.py`（含双大区会议态、`PIVOT_CONSTRUCTIVE_BET`、`MANAGE_FRONTIER_POOL / RESOLVE_HOLIDAY_BETS`）、`schema_base.py`、`schema_v03*.py`、`schema_v04.py`（34 纯净业务表含 `model_routing_json / assigned_model_json` + 2 只读视图 + 5 业务防篡改触发器，退役 FTS5 虚表）、`migrations.py` & `migrations_v043.py`（新库直建 + 无损幂等热迁移） | 严禁恢复 `lineage_briefings / subproblem_living_surveys / publish_tier / FTS5 / pinned_axioms` 业务暴露 |
| `mcp_server/db_runtime.py` & `db_schema.py` | 真只读连接、进程级单写者锁与薄门面导出 | 写短事务内禁止包含耗时子进程或大目录多次拷贝 |
| `mcp_server/tool_registry.py` & `tool_specs_*.py` | **42 窄工具 × 8 角色单一契约源（`0.4.3`）**：正式退役 `propose_salvaged_lemma`；`conference_chair` 授权 `pull_lineage`；含双路径多篇专题综述、颠倒真双盲审 4 工具、`chief_operate(set_model_routing)` 与双大区研讨工具 | 严禁反向 import `tools_*.py` 或 `control_plane/` |
| `mcp_server/greatwall_core_mcp.py` & `control_plane_dispatch.py` | 快慢双线程池 stdio JSON-RPC 2.0 入口、`$/cancelRequest` 真取消、42 窄工具与控制面原语分发（含 `stage_conference_sandbox`、`set_node_assigned_model`、`get_model_routing_policy`） | 严禁手写重复工具 Schema |
| `mcp_server/control_plane/` | 无环控制面子域：`lineage_repo_view.py`（`<10KB` 演化树图保底不截断 `OPEN` 工单与夜科学 + 统一 `checkout` 克隆）、`conference_sandbox.py`（主席只读沙箱装配 + `.greatwall_lineage/<fid>_tree.md` 完整树投影）、`model_routing.py`（6 策略异构路由规范化与校验）、`local_git_ops.py`（路线 B+ 本地轻 `git init` 与防污染 `.gitignore`）、`tree_worktree_prep.py`、`worktree_inventory.py` & `workspace_sync.py`（`<4KB` 分层清单、跨路径 `UNCHANGED_COPY_OF` 指纹去噪、只读同卷硬链接、自主 `Push` 与 `cleanup_worktree_post_seal`）、`tree_frontier.py` & `tree_frontier_seed.py`、`paper_capsule.py` & `blind_sandbox.py` & `blind_sanitize.py`（同级 `deliverables/{code,logs,dev}` 镜像、`.jsonl`、`paper.md` 120k、结构化 `.json/.yaml/.csv` 与 `obs_snapshots/` 安全脱敏）、`wave_ledger.py`（`card1.open_leads / slot_summary`）、`wave_engine.py` & `wave_board_state.py` & `wave_board_reader.py`（含 `agenda / human_agenda_md` 实时刷新）、`wave_verdict_actions.py` & `wave_verdict_pool_actions.py` & `wave_verdict_gap_actions.py`、`operator_ops.py`、`scheduler_rules.py` & `delivery_freeze.py`、`ui_projection.py` | 单文件严格 `< 900` 行；严禁反向 import `tools_*.py` |
| `mcp_server/tools_*.py` | 8 角色窄工具实现：`tools_explorer_pull` & `tools_library_entry_pull`、`tools_explorer_eval`、`tools_companion` & `tools_companion_handoff`（`0..2` 零凑数、解除 `MEASURED` 强绑官方 `Obs`、单树挖空仅休耕、退修纯叶子三暗道物理拦截）、`tools_verifier*`（极简三出口与沉船打捞）、`tools_library_roles` & `tools_topic_surveys`、`tools_works*`（支持停用历史仪器直接升版重激活） | 禁止恢复已退役角色或旧死函数 |
| `agents/*.md` & `prompts/*.{yaml,md}` | 8 角色高品味通用科学宪章（含 `library_verifier_s1/s2.md`、`reviser.md`）、4 份保 KV Cache 伴随阶段任务书、11 维博导反思题库（`S01–S11`）与 **24+3 全中文夜科学题库**（`holiday_prompts.yaml`） | 严禁混入特定赛题过拟合术语或高压禁令腔；修改工具名须同步更新对应 `.md` |

---

## 2. DSH Cordis 插件层与模块化前端（`dsh_plugin/`）

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `lib/prompts.js` & `lib/contracts.generated.json` | 42 工具 × 8 角色跨层握手快照（`0.4.3`）与阶段工具白名单（`conference_chair` 升格只读 `read/glob/grep`） | 必须由 `node tools/build_contracts.mjs` 自动同步 |
| `lib/config.js` & `lib/control_service.js` | 动态 Config Schema（暴露 `maxEffectiveContextWindow`、`contextHolidayPct=0.62`、`contextHandoffPct=0.85`）与多工作区互斥控制服务 | 保持无宿主 Standard Schema v1 平滑回退 |
| `lib/pair_lifecycle.js` & `lib/host/context_holiday.js` & `lib/host/reflect_dialogue.js` & `lib/clock_and_turn_gap.js` | `0% → 37%（含 PIVOT_CONSTRUCTIVE_BET）→ 62% 双拍脱锚绿洲（HOLIDAY_BUFFER → HOLIDAY_52）→ 85% 双拍传灯仪式（终生自省 → 导师落墨，HANDOFF_SEAL 优先于 holidayDue）`；基于 DB 真源识别退修纯叶子 | 严禁以 `fs.existsSync('REVISION_TASK.md')` 猜身份；倡导字数读软预算 |
| `lib/host/model_routing.js` & `lib/host/capability_mount.js` & `lib/host/session_registry_ops.js` & `lib/agent_session_host.js` | 6 策略多模型异构路由引擎 + 跨物理窗口自适应时钟 + 确定性 `resume` 锁定；Stage 1 零原生会话精确裁剪；为 `conference_chair` 绑定外置只读沙箱 `conference_sandboxes/<conf_id>/` | `allowedNativeOverride=[]` 零原生态严禁挂载任何文件/终端原生工具 |
| `lib/orchestrator/dispatch_stage2.js` & `dispatch_stage3.js` | Stage 1 零沙箱零原生编辑部横评派发 + Stage 2 全新空白异会话双区盲审沙箱派发（`finally` 必清沙箱）+ Stage 3 冻结终核 | 绝不复用 Stage 1 会话跑 Stage 2 |
| `lib/read_isolated_sandbox.js` | 双向 `fs.realpathSync` 物理隔离守卫（只读保护官方 `inputs/`、外置不可变资产、盲审 `submission/` 与主席只读工作区 `conference_sandboxes/<conf_id>/`；本地克隆副本对探索者可写、对主席与参会伴随只读） | 绝不放开工作树越界写与隐藏校准集读权限 |
| `lib/orchestrator.js` & `lib/orchestrator/wave_conference_runner.js` & `wave_conference_prompts.js` | 真实派发 `RUN_TOPIC_SURVEY -> library_chronicler`；双大区真自由研讨会（`ACADEMIC` × `PORTFOLIO`，独立构造提示词、强制 2 轮→免陪跑不掐双人深辩、78% 上下文保护阀、显式四类代表身份、参会伴随锁定原隔离工作树与主席专属只读工作区装配） | `orchestrator.js` 保持 `< 900` 行；`try/finally` 包裹沙箱清理与槽位回收 |
| `client_src/` + `tools/build_client.mjs` → `lib/client.js` | 右侧科研指挥舱（三问信号灯、《馆藏生态地图》与公报、类 GitHub 节点微仓库抽屉） | 仅使用 DSH `--dsw-alias-*` 主题令牌，零第三方 UI 依赖 |

---

## 3. 全栈验收与两级测试命令

```powershell
# 1. Python 核心与 v0.4.3 全量回归（含多模型异构路由、盲审脱敏、双拍节律、900 行红线与热迁移）
pwsh -NoProfile -Command "uv run --with pytest python -m pytest -q --ignore=tests/legacy_v03 --ignore=tests/test_v031_operator_plane.py"

# 2. 跨层契约构建、前端打包、全量 Node 单测（88/88）与 Doctor 8/8 体检
pwsh -NoProfile -Command "Set-Location dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```
