# dsh-greatwall-v6up（`v0.4.3-alpha.5`）

长城科研共同体 **GreatWall Agent V6-Up** 的 DeepSeek Harness Cordis 插件包，最低宿主版本为 **`0.2.2-rc.5`**。

## `v0.4.3` 核心架构升级亮点

1. **纯净三书架图书馆 × 四出口盲审 × Markdown 雅出视图**：
   - 废除历史 `publish_tier / ADDENDUM / MARGINAL_NOTE / parent_entry_id` 双轨重叠与旧四栏活态综述表 `subproblem_living_surveys`；中央典藏 `[L3]` 唯留 **`CORE / SUPERSEDED`**，常规本树有效工作走 **`VERIFIED_IN_TREE`** 原子回写源节点 `[✅ Tree-Verified]` 徽章（封存锁触发器 `trg_nodes_lock_sealed_handoff` 显式豁免回写列）；
   - **`get_library_overview`** 升级为 **外 JSON 元数据壳 + Python 确定性渲染的纯净 `overview_md`**（0–37% 温和裁剪不报错；37%+ 完整保留子题目标原文 `question_goal_md` 与客观《馆藏生态地图》不截断，仪器按常驻与专项判别器分组）；
   - **`get_library_entry`** 对有沙箱角色（探索者/伴随）独立拷贝（Clone）至本地可写 `.greatwall_library/<ID>/`（MCP 仅返 `< 1.5 KB` 目录与大纲），对 Stage 2 盲审落盘双盲脱敏只读副本；`paper_capsule.py` 配额 **`10 MB / 64 文件`** 并自动将 `>= 1 MB / .log` 优雅省略并生成 `OMITTED_LARGE_DATA.md`；
   - Outbox 副作用 `RUN_TOPIC_SURVEY` 真实接线拉起 `library_chronicler` 异步调用 **`publish_topic_survey`** 维护双路径多篇独立专题综述 `[SURVEY-###]`。
2. **类 GitHub 节点微仓库 × 伴随自主 `Push / Clone` × `0% → 37% → 62% → 85%` 认知节律**：
   - 废除 8,000 字五段式 `lineage_briefings` 与 A/B 双栏八股交班，正名为 **`save_spawn_guidance`（`<= 600` 字倡导）**、节点微仓库（`about_md / topics_json / readme_md / headline_summary / packages_json`）与 **`pull_lineage`（`tree < 10 KB / readme / filter / checkout`）**；
   - [`lib/pair_lifecycle.js`](./lib/pair_lifecycle.js) 与 [`lib/clock_and_turn_gap.js`](./lib/clock_and_turn_gap.js) 显式透传 `0% → 37% (S01–S11 外部专家双镜头元反思含范式体检与 worktree_inventory，完整透传答辩) → 62% (夜科学只读漫游) → 85% (HANDOFF_SEAL)`，采用粗粒度节律横幅 + 只读相位豁免时钟看门狗 + `>=82%` 连续零工具防空转安全阀 + 遗嘱增量提取；独立退修短槽（`REVISION_TASK.md`）豁免水位强推，修完即可自然封存重投；统一识别温和退场四前缀；
   - 遵循「远端不可变原件 × 本地全可写工作台」第一性原理：所有新探索节点从洁净空白桌面（仅只读 `inputs/`）起步，由新一代伴随在 `PRE_SPAWN` 按需 `pull_lineage(checkout)` 预备本地可写副本并守住学派承诺期，上一代伴随在 `85% HANDOFF_SEAL` 先审阅内置类 `git status` 清单 `worktree_inventory` 再自主核定 `curated_packages` 执行 `Push`。
3. **双大区真自由脉冲研讨会 × 全员只读工作区 View/Clone × 人类收敛硬审批**：
   - [`lib/orchestrator/wave_conference_runner.js`](./lib/orchestrator/wave_conference_runner.js) 驱动同一会话连贯的 **`ACADEMIC`（学术区）× `PORTFOLIO`（算力区）** 双大区自由讨论：递归 CTE 祖先去重 + 显式透传四类合法代表身份（主线攻关 / 跨树合体 / 人类总预备队 / 慢分支代父出征）+ 主席专属只读工作区 `conference_sandboxes/<conf_id>/` 与全员原生 `read/glob/grep` + 前 2 轮强制全员开麦 + 第 3 轮起免陪跑与反驳重新唤醒（绝不机械掐断双人深辩，仅设 10 轮/78% 上下文保护阀）+ 三段式《研讨会公报》（11 类正交动作清三池；含 `CONVERGE_SUBPROBLEM` 哪怕 `AUTOPILOT` 也强制挂起 `PENDING_HUMAN_APPROVAL` 待人类拍板）；
   - 全部 8 份角色系统提示词（`core_python/agents/*.md`）对标 *The Station* 高品味科研哲学精雕，立起「学派独立性四根承重柱」（彻底下线 `pinned_axioms`）。
4. **常驻科研总控 (`gw_chief`) 与模块化指挥舱 UI**：
   - 常驻 `greatwall-chief`（全景只读审码含外置胶囊/快照 + 六大当面直执权 + `Executive Diff` 审批卡 + `AUTOPILOT` 物理禁用 `PAUSE_FOR_HUMAN`）；
   - [`client_src/`](./client_src/) 升级为「三问与信号灯 / 馆藏生态地图与公报 / 多游标学派树与类 GitHub 节点微仓库抽屉」，经 [`tools/build_client.mjs`](./tools/build_client.mjs) 打包至 [`lib/client.js`](./lib/client.js)（零第三方 UI 库依赖，仅使用 DSH `--dsw-alias-*` 主题令牌）。

## 8 套单源角色 Preset（[`cordis.patch.yml`](./cordis.patch.yml)）

严格对齐全院 **8 角色 × 43 个内核窄 MCP 工具**（`CONTRACTS_SCHEMA_VERSION = "0.4.3"`），全量挂载 `@deepseek-ai/dsh-tool-executor-native`：

- `greatwall-chief`：Superagent 总控（全景只读审码、零写/零终端/零外网，启用 `dsh-compaction-basic`）
- `greatwall-explorer`：一线探索者（读写本节点 worktree + 受限 Shell，仅只读保护官方 `inputs/`，本地克隆的 `.greatwall_donors/` 与 `.greatwall_library/` 完全可写，严禁开启 `pruner`）
- `greatwall-verifier`：双区空白沙箱盲审官（`submission/` 只读 + `reviewer_scratch/` 受限可写 + 断网 Shell，宿主强绑定 `review_id`）
- `greatwall-companion`：单节点伴随导师（只读本节点 worktree，按需 `resume`，封存参会物理卸载写工具）
- `greatwall-works`：科研仪器科（读写 `evaluators/` 与 `skills/`，禁改 `worktrees/`，拦截非科学文书伪工单）
- `greatwall-external-surveyor`：对外学术采编（**唯一可联网** + 受控学术引擎 `query_academic_sources`，物理禁读任何院内成果）
- `greatwall-chronicler`：知识测绘与终稿官（零外网、零终端、零写盘，发布《馆藏生态地图》、按需专题综述与 Stage 3 终稿）
- `greatwall-db-only`：研讨会主席专用只读工作区预设（挂载外置只读 `conference_sandboxes/<conf_id>/` 与原生 `read / glob / grep`，零写、零终端、零外网，全院跨树只读 Clone）

## 从 DSH 0.2.2-rc.3 升级到 0.2.2-rc.5 说明

- **RC4 模型拒答**：DeepSeek 流式拒答以 `turn/end` 的 `error.code = CONTENT_REFUSED` 结束；长城保留原始错误并在遥测记录 `model_content_refused`，不触发无效重试。
- **RC5 文献搜索**：仅 `external_surveyor` 使用受控学术检索与 DSH Web 能力；搜索路由与自定义网关沿用 DSH RC5 官方设置。

## 构建、测试与自检

```bash
node tools/build_contracts.mjs   # 从 Python 单源注册表同步 43 工具 × 8 角色契约快照 (v0.4.3)
npm run build:client             # 从 client_src/ 重新生成 lib/client.js
npm test                         # 运行全量 Node 编排、沙箱与双大区研讨会回归单测
npm run doctor                   # 检查 43 工具、8 角色、8 套 Preset 与运行环境 (8/8 OK)
```
