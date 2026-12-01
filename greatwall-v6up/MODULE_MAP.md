# GreatWall V6-Up 模块地图（MODULE_MAP · `v0.4.0`）

面向人类协作者与 AI Agent 的一页架构导航：快速定位代码边界、工程分层红线与全栈验收命令。顶层架构说明见 [`../ARCHITECTURE.md`](../ARCHITECTURE.md)，四大子系统白皮书与精确 SQLite DDL 见 [`../docs/agent_kb_v0_3/README.md`](../docs/agent_kb_v0_3/README.md)。

---

## 1. Python 核心与单写真相源（`core_python/`）

> **并发、读写分离与体量铁律（`v0.4.0`）**：
> 1. **并发一致性**：并发纯只读（`open_ro_connection` + `ro_consistent_tx`）+ 锁外单次轻量快照与同卷 `os.link` 硬链接保洁（`< 1s` 根治交班超时）+ 严格进程级单写者短锁记总账（`_SINGLE_WRITER_LOCK` + `rw_immediate_tx`）+ 持久化事务 Outbox (`runtime_effects`) 异步驱动治理角色；
> 2. **JSON 严进 × Markdown 雅出**：写操作一律经强 Schema JSON 落 SQLite；模型全景阅读视图（`pull_lineage(tree)`、`get_library_overview`、`chief_read("question/<Q>/dashboard")`）由 Python 实时编译为纯净高信噪比 Markdown；
> 3. **模块化红线**：全仓核心 `.py` / `.js` 源码单文件严格 **`< 900` 行**（由 `tests/test_architecture_contracts.py` 强制门禁）。

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `mcp_server/db/` | 净室 `v0.4.0` 数据底座：`enums.py`（`HANDOFF_SEAL`、`CLOSED_TREE_VERIFIED`、`VERIFIED_IN_TREE`、`REFRESH_ARCHIVE_MAP`）、`schema_base.py`、`schema_v03*.py`、`schema_v04.py`（33 业务表 + 2 FTS5 + 2 视图、`subproblem_archive_maps`、微仓库列与徽章豁免封存触发器 `trg_nodes_lock_sealed_handoff`）、`migrations.py`（新库直建 + `v0.2.0/v0.3.x → v0.4.0` 无损热迁移） | 严禁恢复 `lineage_briefings / subproblem_living_surveys / publish_tier / ADDENDUM / MARGINAL_NOTE` 等废弃结构 |
| `mcp_server/db_runtime.py` & `db_schema.py` | 真只读连接、进程级单写者锁与薄门面导出 | 写短事务内禁止包含耗时子进程或大目录多次拷贝 |
| `mcp_server/tool_registry.py` & `tool_specs_*.py` | **46 窄工具 × 8 角色单一契约源（`0.4.0`）**：含 `pull_lineage`、`get_library_overview`、`save_spawn_guidance`、`publish_archive_map`、`query_academic_sources` | 严禁反向 import `tools_*.py` 或 `control_plane/` |
| `mcp_server/greatwall_core_mcp.py` & `control_plane_dispatch.py` | 快慢双线程池 stdio JSON-RPC 2.0 入口、`$/cancelRequest` 真取消、46 窄工具与控制面原语分发 | 严禁手写重复工具 Schema |
| `mcp_server/control_plane/` | 无环控制面子域：`lineage_repo_view`（`<4KB` 类 GitHub 多叉演化树图与微仓库 `readme/filter/checkout`）、`tree_worktree_prep`（5+1 类检出、`.parent_archive/` 硬链接只读抽屉、`REVISION_TASK.md`）、`tree_frontier`、`paper_capsule`（`10MB/64` 文件自愈归集 + `render_library_overview_md` 纯净 Markdown 渲染 + 有界 `trim_summary_to_bytes`）、`blind_sandbox`（双区隔离 + `INCREMENTAL_DIFF.md` + `_rmtree_force`）、`wave_ledger`（递归 CTE 祖先去重 + `compact_hard_ledger` + `fit_conference_first_screen <6KB`）、`wave_engine` & `wave_verdict_actions`（NGT R1 盲发 + `PRUNE/ARCHIVE` 零 SQL 错）、`operator_ops` & `operator_ops_helpers`、`scheduler_rules` & `delivery_freeze`（支持 `PAUSED_SATURATED` 结项）、`ui_projection` | 单文件严格 `< 900` 行；严禁反向 import `tools_*.py` |
| `mcp_server/tools_*.py` | 8 角色窄工具实现：`tools_explorer_pull`（`overview_md` + 轻量 `summary_and_api <4KB` + 历史仪器手册回退读取）、`tools_companion` & `tools_companion_handoff`（`<=600` 字寄语、Station 9 维双镜头 `1,500` 字/轮、硬拒 `'general'` 标签、`CONCLUDE` 在审保护）、`tools_verifier` & `tools_verifier_stage2`（四出口盲审与 `VERIFIED_IN_TREE` 徽章回写）、`tools_library_roles`（置顶 `<6KB` 主席首屏与 `publish_archive_map`）、`tools_works` & `works_discriminator_eval` & `works_revalidation`（拦截文书伪工单、运行期主仪器稳定性契约、一次性判别器冻结快照直测后自动退役） | 禁止恢复已退役角色或旧死函数 |
| `agents/*.md` & `prompts/meta_reflection_categories.yaml` | 8 角色高品味通用科学宪章与 `The Station` 原版 9 维外部专家反思题库（`S01–S09`） | 严禁混入特定赛题过拟合术语或机械打地鼠禁令；修改工具名须同步更新对应 `.md` |

---

## 2. DSH Cordis 插件层与模块化前端（`dsh_plugin/`）

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `lib/prompts.js` & `lib/contracts.generated.json` | 46 工具 × 8 角色跨层握手快照（`0.4.0`）与阶段工具白名单 | 必须由 `node tools/build_contracts.mjs` 自动同步 |
| `lib/config.js` & `lib/control_service.js` | 动态 Config Schema（暴露 `maxEffectiveContextWindow`、`contextHolidayPct=0.62`、`contextHandoffPct=0.85`）与多工作区互斥控制服务 | 保持无宿主 Standard Schema v1 平滑回退 |
| `lib/pair_lifecycle.js` & `lib/clock_and_turn_gap.js` | `0%(<3.5KB 单子题聚焦) → 37%(外部专家双镜头) → 62%(夜科学) → 85%(HANDOFF_SEAL)` 匀称节律；`REVISE_MANUSCRIPT` 独立退修短槽免强刷水位；温和退场四前缀完整封存防木乃伊 | 显式透传 `reflectPct / holidayPct / handoffPct`；严禁暴力截断跨题契约 |
| `lib/read_isolated_sandbox.js` | 双向 `fs.realpathSync` 物理隔离守卫（只读保护 `inputs / .parent_archive / .greatwall_donors / .greatwall_intra_donors / .greatwall_library`，`gw_chief` 放行外置胶囊/快照只读审码） | 绝不放开工作树越界写与隐藏校准集读权限 |
| `lib/orchestrator.js` & `lib/orchestrator/wave_conference_runner.js` | 真实派发 `REFRESH_ARCHIVE_MAP -> library_chronicler`；四阶段通用科学共同体研讨会议题与 R1 NGT 背靠背盲发 | 单文件严格 `< 900` 行；`try/finally` 包裹沙箱清理与槽位回收 |
| `client_src/` + `tools/build_client.mjs` → `lib/client.js` | 右侧科研指挥舱（三问信号灯、《馆藏生态地图》与公报、类 GitHub 节点微仓库抽屉） | 仅使用 DSH `--dsw-alias-*` 主题令牌，零第三方 UI 依赖 |

---

## 3. 全栈验收与两级测试命令

```powershell
# 1. Python 核心与 v0.4.0 净室全量回归（含 1800 文件保洁、四出口盲审、M-16~M-20 永久守卫、900 行红线与 v0.2.0 无损迁移）
pwsh -NoProfile -Command "python -m unittest tests/test_v04_cleanroom_and_replay.py tests/test_architecture_contracts.py tests/test_v03_migration_and_infra.py tests/test_phase2_concurrency_and_cancel.py tests/test_v032_upgrade.py tests/test_p1_db_and_runner.py -v"

# 2. 跨层契约构建、前端打包、64 项 Node 全栈单测（含双剧本零费用端到端沙盘）与 Doctor 8/8 体检
pwsh -NoProfile -Command "Set-Location dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```
