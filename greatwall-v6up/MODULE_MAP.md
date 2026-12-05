# GreatWall V6-Up 模块地图（MODULE_MAP · `v0.4.3-alpha.5`）

面向人类协作者与 AI Agent 的一页架构导航：快速定位代码边界、工程分层红线与全栈验收命令。顶层架构说明见 [`../ARCHITECTURE.md`](../ARCHITECTURE.md)，四大子系统白皮书与精确 SQLite DDL 见 [`../docs/agent_kb_v0_3/README.md`](../docs/agent_kb_v0_3/README.md)。

---

## 1. Python 核心与单写真相源（`core_python/`）

> **并发、读写分离与体量铁律（`v0.4.0`）**：
> 1. **并发一致性**：并发纯只读（`open_ro_connection` + `ro_consistent_tx`）+ 锁外单次独立拷贝微仓库快照（废除同卷硬链接与本地克隆只读锁，远端原件不可变 × 本地副本可写）+ 严格进程级单写者短锁记总账（`_SINGLE_WRITER_LOCK` + `rw_immediate_tx`）+ 持久化事务 Outbox (`runtime_effects`) 异步驱动治理角色；
> 2. **JSON 严进 × Markdown 雅出**：写操作一律经强 Schema JSON 落 SQLite；模型全景阅读视图（`pull_lineage(tree)`、`get_library_overview`、`chief_read("question/<Q>/dashboard")`）由 Python 实时编译为纯净高信噪比 Markdown；
> 3. **模块化红线**：全仓核心 `.py` / `.js` 源码单文件严格 **`< 900` 行**（由 `tests/test_architecture_contracts.py` 强制门禁）。

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `mcp_server/db/` | 净室 `v0.4.3` 数据底座：`enums.py`（含 `PORTFOLIO_DISCUSSION / PORTFOLIO_MODERATION / PORTFOLIO_FOLLOWUP` 双大区会议态与 `MANAGE_FRONTIER_POOL / RESOLVE_HOLIDAY_BETS`）、`schema_base.py`、`schema_v03*.py`、`schema_v04.py`（34 纯净业务表 + 2 只读视图 + 5 业务防篡改触发器，退役 FTS5 虚表）、`migrations.py` & `migrations_v043.py`（新库直建 + 无损幂等热迁移） | 严禁恢复 `lineage_briefings / subproblem_living_surveys / publish_tier / FTS5 / pinned_axioms` 业务暴露 |
| `mcp_server/db_runtime.py` & `db_schema.py` | 真只读连接、进程级单写者锁与薄门面导出 | 写短事务内禁止包含耗时子进程或大目录多次拷贝 |
| `mcp_server/tool_registry.py` & `tool_specs_*.py` | **43 窄工具 × 8 角色单一契约源（`0.4.3`）**：`conference_chair` 升格授权 `pull_lineage`（10 工具）；含双路径多篇专题综述（`publish_topic_survey / request_topic_survey`）、颠倒真双盲审 5 工具、双大区 `read_conference_posts(section)` 与 `moderate_conference_round(ADVANCE_TO_PORTFOLIO)` | 严禁反向 import `tools_*.py` 或 `control_plane/` |
| `mcp_server/greatwall_core_mcp.py` & `control_plane_dispatch.py` | 快慢双线程池 stdio JSON-RPC 2.0 入口、`$/cancelRequest` 真取消、43 窄工具与控制面原语分发（含 `stage_conference_sandbox`） | 严禁手写重复工具 Schema |
| `mcp_server/control_plane/` | 无环控制面子域：`lineage_repo_view.py`（`<10KB` 演化树图含 `<=20` 条 `OPEN` 池与待决夜科学 + 统一探索/伴随/主席 `checkout` 克隆与幂等 `conference_sandboxes/<conf_id>/` 装配）、`tree_worktree_prep.py`（统一空白工作台 + 退修纯叶子原稿恢复与含 `reviewer_comment_md` 的 `REVISION_TASK.md`）、`worktree_inventory.py` & `workspace_sync.py`（`<4KB` 分层清洁清单 + 自主 `Push`）、`tree_frontier.py` & `tree_frontier_seed.py`（弹性前沿池 `max(12, slot_quota*6)`、总预备队独立记账不挤占主线槽、退修短槽）、`paper_capsule.py`、`blind_sandbox.py`、`wave_ledger.py`（`<24KB` 零删减三卡含 `full_goal_core_l3_ids` 与带 `worktree_abs_path` 的四类代表身份）、`wave_engine.py` & `wave_board_state.py` & `wave_board_reader.py`（双大区状态机、全树休耕待在途审稿与退修短槽落定后自然开会、免陪跑不掐双人深辩、收敛硬需人类审批）、`wave_verdict_actions.py` & `wave_verdict_pool_actions.py` & `wave_verdict_gap_actions.py`（11 类正交动作、零株连剪枝、退修/预备队缩编豁免、「有槽必有单」守恒）、`operator_ops.py`、`scheduler_rules.py` & `delivery_freeze.py`、`ui_projection.py` | 单文件严格 `< 900` 行；严禁反向 import `tools_*.py` |
| `mcp_server/tools_*.py` | 8 角色窄工具实现：`tools_explorer_pull` & `tools_library_entry_pull`（全院统一只读工作区 Clone）、`tools_explorer_eval`（`heavy` 复用 `_freeze_obs_code_snapshot` 保留自由子目录）、`tools_companion` & `tools_companion_handoff`（`0..2` 零凑数、单树挖空仅休耕不下放归档权、退修纯叶子三暗道物理拦截）、`tools_verifier*`（`FULL_GOAL` 回归纯学术标签）、`tools_library_roles` & `tools_topic_surveys`、`tools_works*` | 禁止恢复已退役角色或旧死函数 |
| `agents/*.md` & `prompts/meta_reflection_categories.yaml` | 8 角色 Station 级高品味通用科学宪章（含学派独立性四根承重柱、双大区研讨与人类收敛门禁）与 11 维反思题库（`S01–S11`，含 `S11_PARADIGM_FIDELITY_AND_HIGH_RISK_LEAP`） | 严禁混入特定赛题过拟合术语或缩水删减既有精华；修改工具名须同步更新对应 `.md` |

---

## 2. DSH Cordis 插件层与模块化前端（`dsh_plugin/`）

| 路径 | 职责 | 禁止放入 / 边界红线 |
| --- | --- | --- |
| `lib/prompts.js` & `lib/contracts.generated.json` | 43 工具 × 8 角色跨层握手快照（`0.4.3`）与阶段工具白名单（`conference_chair` 升格只读 `read/glob/grep`） | 必须由 `node tools/build_contracts.mjs` 自动同步 |
| `lib/config.js` & `lib/control_service.js` | 动态 Config Schema（暴露 `maxEffectiveContextWindow`、`contextHolidayPct=0.62`、`contextHandoffPct=0.85`）与多工作区互斥控制服务 | 保持无宿主 Standard Schema v1 平滑回退 |
| `lib/pair_lifecycle.js` & `lib/clock_and_turn_gap.js` | `0% → 37%（含范式漂移体检）→ 62% → 82%+ 零滞后安全阀 / 85%` 匀称节律；基于 DB 真源识别退修纯叶子并注入「退修极简收尾」Prompt | 严禁以 `fs.existsSync('REVISION_TASK.md')` 猜身份；倡导字数读软预算 |
| `lib/host/capability_mount.js` & `lib/host/session_registry_ops.js` & `lib/agent_session_host.js` | 支持 `allowedNativeOverride` 精确裁剪 Stage 1 零原生会话、拆出会话注册/命名/归档辅助严守 `< 900` 行红线、为 `conference_chair` 绑定外置只读沙箱 `conference_sandboxes/<conf_id>/`、`continueAliveAgent` 实时透出 `pressurePct` | `allowedNativeOverride=[]` 零原生态严禁挂载任何文件/终端原生工具 |
| `lib/orchestrator/dispatch_stage2.js` & `dispatch_stage3.js` | Stage 1 零沙箱零原生编辑部横评派发 + Stage 2 全新空白异会话双区盲审沙箱派发（`finally` 必清沙箱）+ Stage 3 冻结终核 | 绝不复用 Stage 1 会话跑 Stage 2 |
| `lib/read_isolated_sandbox.js` | 双向 `fs.realpathSync` 物理隔离守卫（只读保护官方 `inputs/`、外置不可变资产、盲审 `submission/` 与主席只读工作区 `conference_sandboxes/<conf_id>/`；本地克隆副本对探索者可写、对主席与参会伴随只读） | 绝不放开工作树越界写与隐藏校准集读权限 |
| `lib/orchestrator.js` & `lib/orchestrator/wave_conference_runner.js` & `wave_conference_prompts.js` | 真实派发 `RUN_TOPIC_SURVEY -> library_chronicler`；双大区真自由研讨会（`ACADEMIC` × `PORTFOLIO`，独立构造提示词、强制 2 轮→免陪跑不掐双人深辩、78% 上下文保护阀、显式四类代表身份、参会伴随锁定原隔离工作树与主席专属只读工作区装配） | `orchestrator.js` 保持 `< 900` 行；`try/finally` 包裹沙箱清理与槽位回收 |
| `client_src/` + `tools/build_client.mjs` → `lib/client.js` | 右侧科研指挥舱（三问信号灯、《馆藏生态地图》与公报、类 GitHub 节点微仓库抽屉） | 仅使用 DSH `--dsw-alias-*` 主题令牌，零第三方 UI 依赖 |

---

## 3. 全栈验收与两级测试命令

```powershell
# 1. Python 核心与 v0.4.3 全量回归（含双大区研讨会、统一只读 Clone、三池清算、900 行红线与旧库无损热迁移）
pwsh -NoProfile -Command "python -m unittest discover -s tests -v"

# 2. 跨层契约构建、前端打包、全量 Node 单测与 Doctor 8/8 体检
pwsh -NoProfile -Command "Set-Location dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```
