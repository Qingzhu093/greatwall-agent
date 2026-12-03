# GreatWall V6-Up 模块地图（MODULE_MAP · `v0.4.2-alpha.2`）

面向人类协作者与 AI Agent 的一页架构导航：快速定位代码边界、工程分层红线与全栈验收命令。顶层架构说明见 [`../ARCHITECTURE.md`](../ARCHITECTURE.md)，四大子系统白皮书与精确 SQLite DDL 见 [`../docs/agent_kb_v0_3/README.md`](../docs/agent_kb_v0_3/README.md)。

---

## 1. Python 核心与单写真相源（`core_python/`）

> **并发、读写分离与体量铁律（`v0.4.0`）**：
> 1. **并发一致性**：并发纯只读（`open_ro_connection` + `ro_consistent_tx`）+ 锁外单次轻量快照与同卷 `os.link` 硬链接保洁（`< 1s` 根治交班超时）+ 严格进程级单写者短锁记总账（`_SINGLE_WRITER_LOCK` + `rw_immediate_tx`）+ 持久化事务 Outbox (`runtime_effects`) 异步驱动治理角色；
> 2. **JSON 严进 × Markdown 雅出**：写操作一律经强 Schema JSON 落 SQLite；模型全景阅读视图（`pull_lineage(tree)`、`get_library_overview`、`chief_read("question/<Q>/dashboard")`）由 Python 实时编译为纯净高信噪比 Markdown；
> 3. **模块化红线**：全仓核心 `.py` / `.js` 源码单文件严格 **`< 900` 行**（由 `tests/test_architecture_contracts.py` 强制门禁）。

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `mcp_server/db/` | 净室 `v0.4.2-alpha.2` 数据底座：`enums.py`（`STAGE1_TRIAGE / STAGE2_BLIND_VERIFY`、`SALVAGE`、`HANDOFF_SEAL`、`CLOSED_TREE_VERIFIED`、`CLOSED_LOW_VALUE`）、`schema_base.py`、`schema_v03*.py`、`schema_v04.py`（`review_queue` 新增 `candidate_tier / stage2_ledger_json`、`subproblem_archive_maps` 弹性 `8500` 字、新版 `trg_reviews_lock_stage1` 锁 Stage 1 价值横评与 `trg_l3_require_verified_review(R>=6)`）、`migrations.py`（新库直建 + `_migrate_v042_alpha2_schema` 无损热迁移） | 严禁恢复 `lineage_briefings / subproblem_living_surveys / publish_tier / ADDENDUM / MARGINAL_NOTE` 等废弃结构 |
| `mcp_server/db_runtime.py` & `db_schema.py` | 真只读连接、进程级单写者锁与薄门面导出 | 写短事务内禁止包含耗时子进程或大目录多次拷贝 |
| `mcp_server/tool_registry.py` & `tool_specs_*.py` | **44 窄工具 × 8 角色单一契约源（`0.4.2-alpha.2`）**：含颠倒双盲审 5 工具（`get_triage_manuscript_and_peers / submit_stage1_triage_decision / get_blind_verify_sandbox / submit_stage2_verify_verdict / propose_salvaged_lemma`）、`pull_lineage`、`get_library_overview`、`save_spawn_guidance`、`publish_archive_map`、`read_chronicler_items`、`read_conference_posts` | 严禁反向 import `tools_*.py` 或 `control_plane/` |
| `mcp_server/greatwall_core_mcp.py` & `control_plane_dispatch.py` | 快慢双线程池 stdio JSON-RPC 2.0 入口、`$/cancelRequest` 真取消、44 窄工具与控制面原语分发 | 严禁手写重复工具 Schema |
| `mcp_server/control_plane/` | 无环控制面子域：`lineage_repo_view`（`<4KB` 多叉演化树图与微仓库 `readme/filter/checkout`）、`tree_worktree_prep`（中立对称融合、`.parent_archive/` 硬链接只读抽屉、杂务中断续修继承与 `REVISION_TASK.md`）、`tree_frontier` & `tree_frontier_seed`（杂务原子派发跳过 `PRE_SPAWN` + 反向查馆隔离 `resolve_library_access_tier`）、`paper_capsule`（`512KB / 2MB / 4MB / 6000字` 优雅省略超大纯数据与清晰相对路径指引，零哈希）、`blind_sandbox`（双区盲化 + `CLAIMS_TO_VERIFY.md` + `OMITTED_LARGE_DATA.md` + `INCREMENTAL_DIFF.md`）、`wave_ledger`（`in_flight_core_pipeline_count` + `official_bench_obs_by_instrument` 校准双红灯）、`wave_engine` & `wave_verdict_actions`、`operator_ops`、`scheduler_rules` & `delivery_freeze`、`ui_projection` | 单文件严格 `< 900` 行；严禁反向 import `tools_*.py` |
| `mcp_server/tools_*.py` | 8 角色窄工具实现：`tools_explorer_pull`、`tools_companion` & `tools_companion_handoff`（杂务纯叶子主线写禁令与三态收尾、双轨字数缓冲、封堵暗道 2）、`tools_verifier` & `tools_verifier_stage2` & `tools_verifier_merge`（Stage 1 零沙箱 `<28KB` 分页横评 → Stage 2 盲化红队验真、确定性合流矩阵、`VERIFIED_NARROWED(R>=6)`、`REFUTED` 沉船打捞）、`tools_library_roles`（`publish_archive_map` `6000/8500` 双轨缓冲）、`tools_works` & `works_discriminator_eval` & `works_revalidation` | 禁止恢复已退役角色或旧死函数 |
| `agents/*.md` & `prompts/meta_reflection_categories.yaml` | 8 角色高品味通用科学宪章与 `The Station` 原版 9 维外部专家反思题库（`S01–S09`） | 严禁混入特定赛题过拟合术语或机械打地鼠禁令；修改工具名须同步更新对应 `.md` |

---

## 2. DSH Cordis 插件层与模块化前端（`dsh_plugin/`）

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `lib/prompts.js` & `lib/contracts.generated.json` | 44 工具 × 8 角色跨层握手快照（`0.4.2-alpha.2`）与阶段工具白名单 | 必须由 `node tools/build_contracts.mjs` 自动同步 |
| `lib/config.js` & `lib/control_service.js` | 动态 Config Schema（暴露 `maxEffectiveContextWindow`、`contextHolidayPct=0.62`、`contextHandoffPct=0.85`）与多工作区互斥控制服务 | 保持无宿主 Standard Schema v1 平滑回退 |
| `lib/pair_lifecycle.js` & `lib/clock_and_turn_gap.js` | `0% → 37% → 62% → 85%` 匀称节律；基于 DB 真源识别 `ACTIVE_REVISING` 杂务铲子并注入极简纯叶子 `HANDOFF_SEAL` Prompt | 严禁以 `fs.existsSync('REVISION_TASK.md')` 猜身份；倡导字数读软预算 |
| `lib/host/capability_mount.js` & `lib/agent_session_host.js` | 支持 `allowedNativeOverride` 精确裁剪 Stage 1 零原生会话与双端物理隔离 | `allowedNativeOverride=[]` 零原生态严禁挂载任何文件/终端原生工具 |
| `lib/orchestrator/dispatch_stage2.js` & `dispatch_stage3.js` | Stage 1 零沙箱零原生编辑部横评派发 + Stage 2 全新空白异会话双区盲审沙箱派发（`finally` 必清沙箱）+ Stage 3 冻结终核 | 绝不复用 Stage 1 会话跑 Stage 2 |
| `lib/read_isolated_sandbox.js` | 双向 `fs.realpathSync` 物理隔离守卫（只读保护 `inputs / .parent_archive / .greatwall_donors / .greatwall_intra_donors / .greatwall_library`，`gw_chief` 放行外置胶囊/快照只读审码） | 绝不放开工作树越界写与隐藏校准集读权限 |
| `lib/orchestrator.js` & `lib/orchestrator/wave_conference_runner.js` | 真实派发 `REFRESH_ARCHIVE_MAP -> library_chronicler`；四幕脉冲研讨会（拆除 R3 假收敛乌龙，强化主席追辩权） | `orchestrator.js` 保持 `< 900` 行；`try/finally` 包裹沙箱清理与槽位回收 |
| `client_src/` + `tools/build_client.mjs` → `lib/client.js` | 右侧科研指挥舱（三问信号灯、《馆藏生态地图》与公报、类 GitHub 节点微仓库抽屉） | 仅使用 DSH `--dsw-alias-*` 主题令牌，零第三方 UI 依赖 |

---

## 3. 全栈验收与两级测试命令

```powershell
# 1. Python 核心与 v0.4.0 净室全量回归（含 1800 文件保洁、四出口盲审、M-16~M-20 永久守卫、900 行红线与 v0.2.0 无损迁移）
pwsh -NoProfile -Command "python -m unittest tests/test_v04_cleanroom_and_replay.py tests/test_architecture_contracts.py tests/test_v03_migration_and_infra.py tests/test_phase2_concurrency_and_cancel.py tests/test_v032_upgrade.py tests/test_p1_db_and_runner.py -v"

# 2. 跨层契约构建、前端打包、64 项 Node 全栈单测（含双剧本零费用端到端沙盘）与 Doctor 8/8 体检
pwsh -NoProfile -Command "Set-Location dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```
