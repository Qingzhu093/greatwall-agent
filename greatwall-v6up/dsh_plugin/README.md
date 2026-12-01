# dsh-greatwall-v6up（`v0.4.0`）

长城科研共同体 **GreatWall Agent V6-Up** 的 DeepSeek Harness Cordis 插件包，最低宿主版本为 **`0.2.2-rc.5`**。

## `v0.4.0` 核心架构升级亮点

1. **纯净三书架图书馆 × 四出口盲审 × Markdown 雅出视图**：
   - 废除历史 `publish_tier / ADDENDUM / MARGINAL_NOTE / parent_entry_id` 双轨重叠与旧四栏活态综述表 `subproblem_living_surveys`；中央典藏 `[L3]` 唯留 **`CORE / SUPERSEDED`**，常规本树有效工作走 **`VERIFIED_IN_TREE`** 原子回写源节点 `[✅ Tree-Verified]` 徽章（封存锁触发器 `trg_nodes_lock_sealed_handoff` 显式豁免回写列）；
   - **`get_library_overview`** 升级为 **外 JSON 元数据壳 + Python 确定性渲染的纯净 `overview_md`**（0–37% 温和裁剪不报错；37%+ 完整保留子题目标原文 `question_goal_md` 与客观《馆藏生态地图》不截断，仪器按常驻与专项判别器分组）；
   - **`get_library_entry`** 新增轻量 `detail_level="summary_and_api"`（挂载时默认启用，`< 4 KB` 直呈 `CAPSULE_API.md` 与成立域）；`paper_capsule.py` 放宽配额至 **`10 MB / 64 文件`** 并自动将 `>= 1 MB / .log` 剥离至 `supporting/raw_logs/`；
   - Outbox 副作用 `REFRESH_ARCHIVE_MAP` 真实接线拉起 `library_chronicler` 异步调用 **`publish_archive_map`** 维护客观《馆藏生态地图》。
2. **类 GitHub 节点微仓库 × `.parent_archive/` 硬链接保洁 × `0% → 37% → 62% → 85%` 认知节律**：
   - 废除 8,000 字五段式 `lineage_briefings` 与 A/B 双栏八股交班，正名为 **`save_spawn_guidance`（`<= 600` 字）**、节点微仓库（`about_md / topics_json / readme_md / headline_summary / packages_json`）与 **`pull_lineage`（`tree < 4 KB / readme / filter / checkout`）**；
   - [`lib/pair_lifecycle.js`](./lib/pair_lifecycle.js) 与 [`lib/clock_and_turn_gap.js`](./lib/clock_and_turn_gap.js) 显式透传 `0% (< 3.5 KB 单子题完整判据聚焦) → 37% (Station 原版 S01–S09 外部专家双镜头元反思，1,500 字/轮) → 62% (夜科学只读漫游) → 85% (HANDOFF_SEAL)`，且独立退修短槽（`REVISION_TASK.md`）豁免水位强推，修完即可自然封存重投；统一识别温和退场四前缀（休眠/缩编/剪枝/归档），跑完当前回合完整封存防木乃伊；
   - 桌面保洁采用 `.parent_archive/` 同卷硬链接 `os.link` + `0o444` 只读抽屉（已纳入 [`lib/read_isolated_sandbox.js`](./lib/read_isolated_sandbox.js) 只读保护列表）与锁外单次轻量快照（`1,800` 文件交班 `< 1s`）。
3. **NGT 背靠背脉冲研讨会 × 通用科学共同体提示词体系**：
   - [`lib/orchestrator/wave_conference_runner.js`](./lib/orchestrator/wave_conference_runner.js) 驱动通用科学共同体四阶段议题：**递归 CTE 祖先去重** + 主席置顶极简三卡首屏 **`< 6 KB`**（根治 `agenda_json` 重复嵌入与 50KB 截断致盲）+ **第 1 轮 NGT 背靠背物理盲发** + 第 2 轮横向盲点交锋 + 主席动态追辩（`<= 3` 轮）+ 三段式《研讨会公报》；
   - 全部 8 份角色系统提示词（`core_python/agents/*.md`）重写为高品味通用科研宪章，彻底剥离特定赛题术语。
4. **常驻科研总控 (`gw_chief`) 与模块化指挥舱 UI**：
   - 常驻 `greatwall-chief`（全景只读审码含外置胶囊/快照 + 六大当面直执权 + `Executive Diff` 审批卡 + `AUTOPILOT` 物理禁用 `PAUSE_FOR_HUMAN`）；
   - [`client_src/`](./client_src/) 升级为「三问与信号灯 / 馆藏生态地图与公报 / 多游标学派树与类 GitHub 节点微仓库抽屉」，经 [`tools/build_client.mjs`](./tools/build_client.mjs) 打包至 [`lib/client.js`](./lib/client.js)（零第三方 UI 库依赖，仅使用 DSH `--dsw-alias-*` 主题令牌）。

## 8 套单源角色 Preset（[`cordis.patch.yml`](./cordis.patch.yml)）

严格对齐全院 **8 角色 × 46 个内核窄 MCP 工具**（`CONTRACTS_SCHEMA_VERSION = "0.4.0"`），全量挂载 `@deepseek-ai/dsh-tool-executor-native`：

- `greatwall-chief`：Superagent 总控（全景只读审码、零写/零终端/零外网，启用 `dsh-compaction-basic`）
- `greatwall-explorer`：一线探索者（读写本节点 worktree + 受限 Shell，只读保护 `inputs / .parent_archive / .greatwall_donors / .greatwall_intra_donors / .greatwall_library`，严禁开启 `pruner`）
- `greatwall-verifier`：双区空白沙箱盲审官（`submission/` 只读 + `reviewer_scratch/` 受限可写 + 断网 Shell，宿主强绑定 `review_id`）
- `greatwall-companion`：单节点伴随导师（只读本节点 worktree，按需 `resume`，封存参会物理卸载写工具）
- `greatwall-works`：科研仪器科（读写 `evaluators/` 与 `skills/`，禁改 `worktrees/`，拦截非科学文书伪工单）
- `greatwall-external-surveyor`：对外学术采编（**唯一可联网** + 受控学术引擎 `query_academic_sources`，物理禁读任何院内成果）
- `greatwall-chronicler`：知识测绘与终稿官（零外网、零终端、零写盘，发布《馆藏生态地图》、按需专题综述与 Stage 3 终稿）
- `greatwall-db-only`：物理 0 原生工具（专供 `conference_chair` 纯 SQLite 状态机驱动）

## 从 DSH 0.2.2-rc.3 升级到 0.2.2-rc.5 说明

- **RC4 模型拒答**：DeepSeek 流式拒答以 `turn/end` 的 `error.code = CONTENT_REFUSED` 结束；长城保留原始错误并在遥测记录 `model_content_refused`，不触发无效重试。
- **RC5 文献搜索**：仅 `external_surveyor` 使用受控学术检索与 DSH Web 能力；搜索路由与自定义网关沿用 DSH RC5 官方设置。

## 构建、测试与自检

```bash
node tools/build_contracts.mjs   # 从 Python 单源注册表同步 46 工具 × 8 角色契约快照 (v0.4.0)
npm run build:client             # 从 client_src/ 重新生成 lib/client.js
npm test                         # 运行 64 项 Node 全栈单测与双剧本零费用端到端沙盘
npm run doctor                   # 检查 46 工具、8 角色、8 套 Preset 与运行环境 (8/8 OK)
```
