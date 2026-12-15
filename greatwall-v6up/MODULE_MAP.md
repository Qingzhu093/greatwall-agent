# GreatWall V6-Up 模块地图（MODULE_MAP · `v0.5.0-alpha.4`）

面向人类协作者与 AI Agent 的一页架构导航：快速定位代码边界、工程分层红线与全栈验收命令。顶层架构说明见 [`../ARCHITECTURE.md`](../ARCHITECTURE.md)，四大子系统白皮书与精确 SQLite DDL 见 [`../docs/agent_kb_v0_3/README.md`](../docs/agent_kb_v0_3/README.md)。

---

## 1. 宿主无关 Python 核心与多 Harness 运行时（`core_python/`）

> **并发、读写分离、双模解耦与体量铁律（`v0.5.0-alpha.4`）**：
> 1. **并发一致性**：并发纯只读（`open_ro_connection` + `ro_consistent_tx`）+ 锁外单次独立拷贝微仓库快照（废除同卷硬链接与本地克隆只读锁，远端原件不可变 × 本地副本可写）+ 严格进程级单写者短锁记总账（`_SINGLE_WRITER_LOCK` + `rw_immediate_tx`）+ 持久化事务 Outbox (`runtime_effects`) 异步驱动治理角色；
> 2. **双模运行底座**：同一套 Python 内核既通过 `stdio JSON-RPC 2.0` 服务 DSH 插件，也通过 Per-Session 动态 HTTP/SSE MCP 网关（`session_mcp_gateway.py`）+ 唯一 `RoleViewSpec` 视图真相源 + 按厂商物理分家的防腐驱动栈（`core_python/runtime/adapters/`）+ 纯 Python 无头编排守护进程（`core_python/daemon/`）原生驾驭外部编程智能体，且共享完全一致的 SQLite WAL 与只读控制面视图；
> 3. **JSON 严进 × Markdown 雅出**：写操作一律经强 Schema JSON 落 SQLite；模型全景阅读视图（`pull_lineage(tree)`、`get_library_overview`、`chief_read("question/<Q>/dashboard")`）由 Python 实时编译为纯净高信噪比 Markdown；
> 4. **模块化红线**：核心内核 `.py` / `.js` 源码单文件严格 **`< 900` 行**（由 `tests/test_architecture_contracts.py` 强制门禁）。

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `mcp_server/db/` | 净室 `v0.5.0` 数据底座：`enums.py`（双场无主席海报研讨状态机与三席算力制衡、`PIVOT_CONSTRUCTIVE_BET`、`MANAGE_FRONTIER_POOL / RESOLVE_HOLIDAY_BETS`，物理退役伴随参会权）、`schema_base.py`、`schema_v03*.py`、`schema_v04.py`（34 纯净业务表含 `model_routing_json / assigned_model_json` + 2 只读视图 + 5 业务防篡改触发器，退役 FTS5 虚表）、`migrations.py` & `migrations_v043.py`（新库直建 + 无损幂等热迁移） | 严禁恢复 `lineage_briefings / subproblem_living_surveys / publish_tier / FTS5 / pinned_axioms` 业务暴露；外部生态与 ACP 会话不增新业务表 |
| `mcp_server/db_runtime.py` & `db_schema.py` | 真只读连接、进程级单写者锁与薄门面导出 | 写短事务内禁止包含耗时子进程或大目录多次拷贝 |
| `mcp_server/tool_registry.py` & `tool_specs_*.py` | **42 窄工具 × 8 类标准角色单一契约源**：`explorer` 与 `conference_chair` 同步授权 `submit_conference_statement / read_conference_posts` 以支撑一线封存只读 Fork 参会与客座/算力顾问席位动态裁剪；`lineage_companion` 全年 0 会议工具；含双路径多篇专题综述、颠倒真双盲审 4 工具、`chief_operate(set_model_routing)` 与宏观研讨工具 | 严禁反向 import `tools_*.py` 或 `control_plane/` |
| `mcp_server/greatwall_core_mcp.py` & `control_plane_dispatch.py` | 快慢双线程池 stdio JSON-RPC 2.0 入口、`$/cancelRequest` 真取消、42 窄工具与控制面原语分发（含 `stage_conference_sandbox`、`set_node_assigned_model`、`get_model_routing_policy`、`advance_poster_round_or_timeout`、`save_phase0_ecosystem` / `load_phase0_ecosystem` / `get_role_ecosystem_grants` 等） | 严禁手写重复工具 Schema |
| `mcp_server/session_mcp_gateway.py` | **双模 Per-Session 动态 HTTP/SSE MCP 网关**：仅绑 `127.0.0.1`、随机会话 Bearer Token、唯一消费 `RoleViewSpec`（`register_session_from_view`）、按会话已绑定 `node_id/review_id/conference_id` 在 `tools/list` 动态剥离对应必填字段、按角色/阶段热挂载工具并推送 `notifications/tools/list_changed`、`declared_only_tools` 与探索者只读相位核心工具静态 Schema 双锁保 KV Cache（执行期物理返回 `LOCKED`，防客户端缓存抹丢 `run_isolated_eval`）、透明代理 Phase 0 外部科学 MCP（并对封闭角色物理剔除）、记录真实 `turn_signals` 验收台账与 `gateway_rpc_audit.jsonl` 全量审计 | 严禁监听 `0.0.0.0` 或跳过会话身份校验 |
| `mcp_server/control_plane/` | 无环控制面子域：原有全套控制面子域（`lineage_repo_view.py`、`conference_sandbox.py`、`model_routing.py`、`local_git_ops.py`、`tree_worktree_prep.py`、`worktree_inventory.py`、`workspace_sync.py`、`tree_frontier*.py`、`paper_capsule.py`、`blind_sandbox.py`、`blind_sanitize.py`、`wave_ledger.py`、`wave_poster_state.py`、`wave_engine.py`、`wave_board_*.py`、`wave_verdict_*.py`、`operator_ops.py`、`scheduler_rules.py`、`delivery_freeze.py`、`ui_projection.py`）+ **`phase0_ecosystem.py`**（零新表 `phase0_ecosystem.json` 读写与开放/封闭角色授权白名单）+ **`external_mcp_client.py`**（外部 stdio/HTTP MCP 进程生命周期管理与安全调用代理） | 单文件严格 `< 900` 行；严禁反向 import `tools_*.py` |
| `mcp_server/tools_*.py` | 8 类角色窄工具实现：`tools_explorer_pull` & `tools_library_entry_pull`（`TIER_CONF` 物理只读）、`tools_explorer_eval`、`tools_companion`（`PRE_SPAWN` 懒投影 `.greatwall_donors/_wave_<W>_checkout_notes.md` 并仅返轻量目录防 50 KB Spill）& `tools_companion_handoff`、`tools_verifier*`、`tools_library_roles` & `tools_topic_surveys`（会后综述幂等关闭 Outbox 绝不误关按需单）、`tools_works*` | 禁止恢复已退役角色或旧死函数 |
| `runtime/` | **唯一视图契约、极简看门狗与按厂商物理分家的防腐驱动栈**：`contracts.py`（唯一 `RoleViewSpec` + 7 方法 `HarnessSessionDriver` 契约）、`liveness.py`（全院唯一 420s 流式静止看门狗，在途工具自动续命）、`env_probe.py` & `sanitizers.py`、`session_store.py`、`auth_manager.py`、`adapters/antigravity/`（官方 `agy acp` + 6 钩子 + `-32602` 重试 + 同 `cwd` 深拷贝本体只读 Fork）、`adapters/opencode/`（专属 `serve --port 0` + `RoleViewSpec` 权限表 + `works_engineer` 放行 `external_directory` + PATCH 热切只读 + 跨进程原生 Fork）、`adapters/codex/`（全院单常驻 `app-server` + 单共享 `CODEX_HOME` + `reasoning/commentary` 落盘 + `WORKSPACE_RW` `never`/`danger-full-access` + `READONLY` AST 纯读放行 + 归档线程 `thread/unarchive` 自愈）、`adapters/claude/`（`stream-json` + M-18 强制 `ANTHROPIC_API_KEY`）及薄兼容门面、`trace_projection.py`（`.greatwall_trace/` + `FactLogEdgeRecorder`）、`hardening.py`、`cli_doctor.py` | 严禁篡改 `HOME`/`USERPROFILE`、严禁蹭 Claude 个人订阅 OAuth、严禁写整轮短墙钟硬杀；各厂商私有协议逻辑严格限定于对应 `adapters/<harness>/` |
| `daemon/` | **零 DSH 依赖的纯 Python 独立无头编排守护进程（1:1 零缩水对齐原版宪法）**：`loop.py` & `worker_slots.py`（`GreatWallDaemon` 主循环、派发前拦截已冷却绑定模型、三桶动态算力 `normal/revise_short/human_reserve`、单项指数退避熔断、真实研讨会 `board_state_json` 指纹、`pause/resume` 控制面联动与 `hasPendingHumanWait` 防早退）、`cli.py`（含源码仓子树防污染警告）、`chief_mcp_server.py`（标准 stdio `gw mcp-chief`，kwargs 锁定可信身份 + `chief_get_node_recent_activity` 尾部脉搏）、`control_api.py`、`driver_router.py`（唯一消费 `RoleViewSpec` + 实时 DB 异构路由：`UNIFORM_RANDOM` 纯无条件随机 / `CONDITIONAL_HETEROGENEOUS` 反同构避让 + 保持原工作树 Fork）、`prompt_builders.py` & `explorer_runner.py`（去大字报平静科研消息 + 0%/37%/62%/85% 全程只读双拍交班 + 先封存再释槽）、`governance_runner.py`（双盲审 S1/S2 互斥 + `works_bench/inputs/` 只读投影 + 双路径全景四要素综述 + Stage 3 终签）、`conference_prompts.py` & `conference_runner.py`（单幕权威推进 + 两步 `publish_topic_survey` 双纪要 + 三席真并发制衡 + 0 末端冷启动）、`effects_consumer.py`、`process_supervisor.py`、`memory_guard.py`、`usage_cooldown.py`（跨重启持久化 `provider_cooldowns.json` + 多平台自然语言恢复时刻解析）、`telemetry.py` | 严禁在各 runner 散传布尔开关绕开 `RoleViewSpec`，严禁在提示词与派单消息混入赛题特定词 |
| `evaluators/` & `plugins/` | 隔离执行引擎与开源插件参考：`isolated_runner.py`、**`cli_runner.py`**（通用多文件命令行/仿真/Lean 4 适配器）、**`win32_job_guard.py`**（隔离评测默认 3GB/4GB 内存护栏 + ACP 宿主 `enforce_memory_limit=False` 零孤儿原子清树）；**`plugins/sympy_mcp_server.py`** & **`plugins/sympy_skill/sympy-symbolic-math/SKILL.md`**（开箱即用只读 `SymPy` 符号代数 MCP 服务器与 `SKILL.md`） | 严禁让外部插件绕过封闭角色白名单 |
| `agents/*.md` & `prompts/*.{yaml,md}` | 15 份角色宪章（8 类标准角色 + 会内/审稿特化席位，实行「上篇朴素科研品味 0 工具名 × 下篇客观物理边界与工具心智地图」物理二分）、3 份保 KV Cache 伴随阶段任务书（`PRE_SPAWN / REFLECT_37 / HANDOFF`）、11 维元反思题库（`S01–S11`，含思考-结果配对）与 **27+3 全中文夜科学题库**（`holiday_prompts.yaml`，30 条） | 严禁混入特定赛题过拟合术语、括号大字报或高压禁令腔；修改工具名须同步更新对应 `.md` |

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
# 1. Python 全量回归（含架构契约、36 项缺陷合规套件、P1/P2/P3 与双场海报会热迁移）
pwsh -NoProfile -Command "python -m unittest discover -s tests -p 'test_*.py'"

# 2. 多 Harness 本机只读健康体检与无 DSH 守护进程启动
pwsh -NoProfile -Command "python -m core_python.daemon.cli doctor"

# 3. 跨层契约构建、前端打包、全量 Node 单测与 Doctor 健康体检
pwsh -NoProfile -Command "Set-Location dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```
