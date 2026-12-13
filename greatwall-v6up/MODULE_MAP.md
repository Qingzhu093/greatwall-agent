# GreatWall V6-Up 模块地图（MODULE_MAP · `v0.5.0`）

面向人类协作者与 AI Agent 的一页架构导航：快速定位代码边界、工程分层红线与全栈验收命令。顶层架构说明见 [`../ARCHITECTURE.md`](../ARCHITECTURE.md)，四大子系统白皮书与精确 SQLite DDL 见 [`../docs/agent_kb_v0_3/README.md`](../docs/agent_kb_v0_3/README.md)。

---

## 1. 宿主无关 Python 核心与多 Harness 运行时（`core_python/`）

> **并发、读写分离、双模解耦与体量铁律（`v0.5.0`）**：
> 1. **并发一致性**：并发纯只读（`open_ro_connection` + `ro_consistent_tx`）+ 锁外单次独立拷贝微仓库快照（废除同卷硬链接与本地克隆只读锁，远端原件不可变 × 本地副本可写）+ 严格进程级单写者短锁记总账（`_SINGLE_WRITER_LOCK` + `rw_immediate_tx`）+ 持久化事务 Outbox (`runtime_effects`) 异步驱动治理角色；
> 2. **双模运行底座**：同一套 Python 内核既通过 `stdio JSON-RPC 2.0` 服务 DSH 插件，也通过 Per-Session 动态 HTTP/SSE MCP 网关（`session_mcp_gateway.py`）+ 无头四家去污 ACP v2/v1 驱动层（`core_python/runtime/`）原生驾驭外部编程智能体，且共享完全一致的 SQLite WAL 与只读控制面视图；
> 3. **JSON 严进 × Markdown 雅出**：写操作一律经强 Schema JSON 落 SQLite；模型全景阅读视图（`pull_lineage(tree)`、`get_library_overview`、`chief_read("question/<Q>/dashboard")`）由 Python 实时编译为纯净高信噪比 Markdown；
> 4. **模块化红线**：全仓核心 `.py` / `.js` 源码单文件严格 **`< 900` 行**（由 `tests/test_architecture_contracts.py` 强制门禁）。

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `mcp_server/db/` | 净室 `v0.5.0` 数据底座：`enums.py`（双场无主席海报研讨状态机与三席算力制衡、`PIVOT_CONSTRUCTIVE_BET`、`MANAGE_FRONTIER_POOL / RESOLVE_HOLIDAY_BETS`）、`schema_base.py`、`schema_v03*.py`、`schema_v04.py`（34 纯净业务表含 `model_routing_json / assigned_model_json` + 2 只读视图 + 5 业务防篡改触发器，退役 FTS5 虚表）、`migrations.py` & `migrations_v043.py`（新库直建 + 无损幂等热迁移） | 严禁恢复 `lineage_briefings / subproblem_living_surveys / publish_tier / FTS5 / pinned_axioms` 业务暴露；外部生态与 ACP 会话不增新业务表 |
| `mcp_server/db_runtime.py` & `db_schema.py` | 真只读连接、进程级单写者锁与薄门面导出 | 写短事务内禁止包含耗时子进程或大目录多次拷贝 |
| `mcp_server/tool_registry.py` & `tool_specs_*.py` | **42 窄工具 × 8 类标准角色单一契约源**：`explorer` 与 `conference_chair` 同步授权 `submit_conference_statement / read_conference_posts` 以支撑一线封存只读 Fork 参会与客座/算力顾问席位动态裁剪；含双路径多篇专题综述、颠倒真双盲审 4 工具、`chief_operate(set_model_routing)` 与宏观研讨工具 | 严禁反向 import `tools_*.py` 或 `control_plane/` |
| `mcp_server/greatwall_core_mcp.py` & `control_plane_dispatch.py` | 快慢双线程池 stdio JSON-RPC 2.0 入口、`$/cancelRequest` 真取消、42 窄工具与控制面原语分发（含 `stage_conference_sandbox`、`set_node_assigned_model`、`get_model_routing_policy`、`advance_poster_round_or_timeout`、`save_phase0_ecosystem` / `load_phase0_ecosystem` / `get_role_ecosystem_grants` 等） | 严禁手写重复工具 Schema |
| `mcp_server/session_mcp_gateway.py` | **双模 Per-Session 动态 HTTP/SSE MCP 网关**：仅绑 `127.0.0.1`、随机会话 Bearer Token、按会话已绑定 `node_id/review_id/conference_id` 在 `tools/list` 动态剥离对应必填字段（`_adapt_tool_schema_for_binding`）、按角色/阶段热挂载工具并推送 `notifications/tools/list_changed`、面向静态 MCP 客户端的 `static_holiday_declaration` 双锁（保 KV Cache + 非 `HOLIDAY_52` 物理 `LOCKED`）、透明代理 Phase 0 外部科学 MCP（并对封闭角色物理剔除）、提供 `stdio` 兼容桥接与 `gateway_rpc_audit.jsonl` 全量审计 | 严禁监听 `0.0.0.0` 或跳过会话身份校验 |
| `mcp_server/control_plane/` | 无环控制面子域：原有全套控制面子域（`lineage_repo_view.py`、`conference_sandbox.py`、`model_routing.py`、`local_git_ops.py`、`tree_worktree_prep.py`、`worktree_inventory.py`、`workspace_sync.py`、`tree_frontier*.py`、`paper_capsule.py`、`blind_sandbox.py`、`blind_sanitize.py`、`wave_ledger.py`、`wave_poster_state.py`、`wave_engine.py`、`wave_board_*.py`、`wave_verdict_*.py`、`operator_ops.py`、`scheduler_rules.py`、`delivery_freeze.py`、`ui_projection.py`）+ **`phase0_ecosystem.py`**（零新表 `phase0_ecosystem.json` 读写与开放/封闭角色授权白名单）+ **`external_mcp_client.py`**（外部 stdio/HTTP MCP 进程生命周期管理与安全调用代理） | 单文件严格 `< 900` 行；严禁反向 import `tools_*.py` |
| `mcp_server/tools_*.py` | 8 类角色窄工具实现：`tools_explorer_pull` & `tools_library_entry_pull`、`tools_explorer_eval`、`tools_companion`（`PRE_SPAWN` 懒投影 `.greatwall_donors/_wave_<W>_checkout_notes.md` 并仅返轻量目录防 50 KB Spill）& `tools_companion_handoff`、`tools_verifier*`、`tools_library_roles` & `tools_topic_surveys`、`tools_works*` | 禁止恢复已退役角色或旧死函数 |
| `runtime/` | **统一 7 方法契约的高保真原生四家驱动栈与官方合规登录验真**：`session_interface.py`、`session_store.py`、`auth_manager.py`（官方 `agy login --status` / `codex login status` + 0-Token `account/read` / `opencode.db` 非敏感元查询 / Claude M-18 防封强校验与前台官方交互登录透传）、`antigravity_driver.py` & `gw_agy_hook.py`（官方 `agy --model <id> acp` + 官方 6 钩子 0ms 读写锁/零毒化刹停/同 `cwd` 深拷贝 `.db` 本体 Fork）、`opencode_serve_driver.py` & `_opencode_http.py`（OpenCode V2 专属 `serve --port 0` + `Model.Ref {providerID,id[,variant]}` + PATCH 热切只读 + 跨进程原生 Fork）、`codex_appserver_driver.py`（全院单常驻 `codex app-server` + 单共享 `CODEX_HOME` 彻底消灭 387MB 膨胀 + OS 级单 Turn 只读 + 跨重启 `thread/fork`）、`claude_sdk_driver.py`（`stream-json` + M-18 强制显式 `ANTHROPIC_API_KEY` 防封阻断）、`acp_driver.py`（单读泵多路复用 + 尾通知排空防竞态）、`sanitizers.py`、`hardening.py`、`trace_projection.py`（`.greatwall_trace/` + `FactLogEdgeRecorder`）、`cli_doctor.py` | 严禁篡改 `HOME`/`USERPROFILE`、严禁蹭 Claude 个人订阅 OAuth、严禁调用全量覆写的 `PUT /environment`；单文件严格 `< 900` 行 |
| `daemon/` | **零 DSH 依赖的纯 Python 独立无头编排守护进程**：`loop.py`（`GreatWallDaemon` 主调度循环，含 `RUNNABLE_WAVE_STATUSES` 防重跑与统一 `host.lock` 防双活）、`cli.py`（`python -m core_python.daemon.cli`，含 `doctor / auth / init / start / status / pause / resume / stop / approve / reject / takeover / handback / mcp-chief / pin-note / inject-agenda / amend-ruling / early-handoff / human-stop / advance-epoch`）、`chief_mcp_server.py`（标准零依赖 stdio MCP Server，供任意 IDE/CLI 挂载 `gw_chief` 与实时锚点卡并物理隔离 `control_plane/*`）、`control_api.py`（`127.0.0.1` Bearer Token 轻量控制面）、`driver_router.py`（四家原生驱动池、逻辑子角色→8 规范角色映射、本地/MCP 只读解耦与异构冷却避让）、`explorer_runner.py`（`PRE_SPAWN`/360K 封顶水位刹停/37% `REFLECT_37_ASK` 物理锁与 `gw-comp-<nid>` resume 复用/62% 断点续跑夜科学/85% 传灯与伴随封存）、`governance_runner.py`（颠倒双盲审 S1/S2、外藏采编、仪器工单、动态综述与 Stage 3 冻结五件套导出/一步终签）、`conference_runner.py`（7 幕双场无主席海报会、内核 `r2_batches` 对齐、两步双纪要物理分离与三席算力制衡局）、`effects_consumer.py`（Outbox 快慢双泳道 + `steer` 热注入 + 离线便签回退入队）、`process_supervisor.py`、`memory_guard.py`、`usage_cooldown.py`、`telemetry.py` | 绝不改动 `agents/*.md` 原文与老库 DDL；单文件严格 `< 900` 行 |
| `evaluators/` & `plugins/` | 隔离执行引擎与开源插件参考：`isolated_runner.py`、**`cli_runner.py`**（通用多文件命令行/仿真/Lean 4 适配器）、**`win32_job_guard.py`**（隔离评测默认 3GB/4GB 内存护栏 + ACP 宿主 `enforce_memory_limit=False` 零孤儿原子清树）；**`plugins/sympy_mcp_server.py`** & **`plugins/sympy_skill/sympy-symbolic-math/SKILL.md`**（开箱即用只读 `SymPy` 符号代数 MCP 服务器与 `SKILL.md`） | 严禁让外部插件绕过封闭角色白名单 |
| `agents/*.md` & `prompts/*.{yaml,md}` | 8 类标准角色 + 会内 4 类特化席位高品味通用科学宪章、4 份保 KV Cache 伴随阶段任务书、11 维博导反思题库（`S01–S11`）与 **24+3 全中文夜科学题库**（`holiday_prompts.yaml`） | 严禁混入特定赛题过拟合术语或高压禁令腔；修改工具名须同步更新对应 `.md` |

---

## 2. DSH Cordis 插件层与模块化前端（`dsh_plugin/`）

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `lib/prompts.js` & `lib/contracts.generated.json` | 42 工具 × 8 类标准角色跨层握手快照与会内 4 席精确工具白名单（`POSTER_PARTICIPANT / POSTER_ADVISOR / PORTFOLIO_ADVISOR / PORTFOLIO_ADJUDICATOR`） | 必须由 `node tools/build_contracts.mjs` 自动同步 |
| `lib/config.js` & `lib/control_service.js` | 动态 Config Schema（暴露 `maxEffectiveContextWindow`、`contextHolidayPct=0.62`、`contextHandoffPct=0.85`）与多工作区互斥控制服务 | 保持无宿主 Standard Schema v1 平滑回退 |
| `lib/pair_lifecycle.js` & `lib/host/context_holiday.js` & `lib/host/reflect_dialogue.js` & `lib/clock_and_turn_gap.js` | `0% → 37%（含 PIVOT_CONSTRUCTIVE_BET）→ 62% 双拍脱锚绿洲（HOLIDAY_BUFFER → HOLIDAY_52）→ 85% 双拍传灯仪式（终生自省 → 导师落墨，HANDOFF_SEAL 优先于 holidayDue）`；基于 DB 真源识别退修纯叶子 | 严禁以 `fs.existsSync('REVISION_TASK.md')` 猜身份；倡导字数读软预算 |
| `lib/host/model_routing.js` & `lib/host/session_fork.js` & `lib/host/capability_mount.js` & `lib/host/session_registry_ops.js` & `lib/agent_session_host.js` | 6 策略多模型异构路由引擎 + 跨物理窗口自适应时钟 + 封存一线探索者零污染只读 `session_fork` + 确定性 `resume` 锁定；Stage 1 零原生会话精确裁剪；为客座学者与三席算力官绑定外置只读沙箱 `conference_sandboxes/<conf_id>/` | `allowedNativeOverride=[]` 零原生态严禁挂载任何文件/终端原生工具 |
| `lib/orchestrator/dispatch_stage2.js` & `dispatch_stage3.js` | Stage 1 零沙箱零原生编辑部横评派发 + Stage 2 全新空白异会话双区盲审沙箱派发（工作区哈希隔离 `gw_ver_<wsTag>_<reviewId>`，`finally` 必清沙箱）+ Stage 3 冻结终核 | 绝不复用 Stage 1 会话跑 Stage 2 |
| `lib/read_isolated_sandbox.js` | 双向 `fs.realpathSync` 物理隔离守卫（只读保护官方 `inputs/`、外置不可变资产、盲审 `submission/` 与只读会议工作区 `conference_sandboxes/<conf_id>/`；本地克隆副本对探索者可写、对参会与算力官只读） | 绝不放开工作树越界写与隐藏校准集读权限 |
| `lib/orchestrator.js` & `lib/orchestrator/runtime_port.js` & `wave_poster_runner.js` & `wave_poster_prompts.js` & `wave_conference_runner.js` | 经 `runtime_port.js` 抽象运行时端口，真实派发 `RUN_TOPIC_SURVEY -> library_chronicler`；默认驱动 **`v0.5.0` 双场无主席海报学术会 × 同会话两步接力双纪要 × 三席独立旁观算力制衡局**（并保留 `wave_conference_runner.js` 兼容传统单主席模式） | `orchestrator.js` 保持 `< 900` 行；`try/finally` 包裹沙箱清理、临时 Fork 归档与槽位回收 |
| `client_src/` + `tools/build_client.mjs` → `lib/client.js` | 右侧科研指挥舱（三问信号灯、《馆藏生态地图》与公报、类 GitHub 节点微仓库抽屉） | 仅使用 DSH `--dsw-alias-*` 主题令牌，零第三方 UI 依赖 |

---

## 3. 全栈验收与两级测试命令

```powershell
# 1. Python 全量回归（含架构契约/900 行红线、P1 修复、P2 Phase 0 开放生态与 SymPy、P3 ACP 四家去污与网关、双场海报会与热迁移）
pwsh -NoProfile -Command "python -m unittest discover -s tests -p 'test_*.py'"

# 2. 多 Harness 本机只读健康体检与无 DSH 守护进程启动
pwsh -NoProfile -Command "python -m core_python.daemon.cli doctor"

# 3. 跨层契约构建、前端打包、全量 Node 单测与 Doctor 健康体检
pwsh -NoProfile -Command "Set-Location dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```
