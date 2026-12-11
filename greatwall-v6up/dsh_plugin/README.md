# dsh-greatwall-v6up（`v0.5.0`）

长城科研共同体 **GreatWall Agent V6-Up** 的 DeepSeek Harness Cordis 插件包（作为宿主无关 `core_python/` 内核的原生 DSH 宿主模式，最低宿主版本为 **`0.2.2-rc.3`**，推荐 **`0.2.2-rc.5`**；同库与无头 ACP 多 Harness 模式 100% 互操作）。

## 核心架构特性（`v0.5.0`）

1. **纯净三书架图书馆 × 颠倒双盲审三出口 × Markdown 雅出视图**：
   - 中央典藏 `[L3]` 唯留 **`CORE / SUPERSEDED`**，常规本树有效工作走 **`VERIFIED_IN_TREE`** 原子回写源正线节点 `[✅ Tree-Verified]` 徽章（封存锁触发器 `trg_nodes_lock_sealed_handoff` 显式豁免回写列）；盲审收口为极简三出口（通过 `CORE L3 / Tree-Verified`、修 `FIX` 直通 Stage 2、沉船捞 `SALVAGE` 重走 Stage 1），Stage 2 沙箱按工作区短哈希隔离（`gw_ver_<wsTag>_<reviewId>`）；
   - **`get_library_overview`** 为外 JSON 元数据壳 + Python 确定性渲染的纯净轻索引 `overview_md`（0–37% 温和裁剪不报错；37%+ 完整保留子题目标原文 `question_goal_md`、纯净三书架与多篇独立专题综述/会议备忘录清单）；
   - **`get_library_entry`** 对有沙箱角色独立拷贝（Clone）至本地可写 `.greatwall_library/<ID>/`（MCP 仅返 `< 1.5 KB` 目录与大纲），对 Stage 2 盲审落盘双盲脱敏只读副本；`paper_capsule.py` 配额 **`10 MB / 64 文件`** 并自动将超大纯数据优雅省略并生成 `OMITTED_LARGE_DATA.md`；
   - Outbox 副作用 `RUN_TOPIC_SURVEY` 真实接线拉起 `library_chronicler` 异步调用 **`publish_topic_survey`** 维护双路径多篇独立专题综述 `[SURVEY-###]`。
2. **类 GitHub 节点微仓库 × 伴随自主 `Push / Clone` × `0% → 37% → 62% 双拍 → 85% 双拍` 认知节律**：
   - 以 **`save_spawn_guidance`（`<= 600` 字倡导）**、节点微仓库（`about_md / topics_json / readme_md / headline_summary / packages_json`）与 **`pull_lineage`（`tree < 10 KB / readme / filter / checkout`）** 统一全院谱系流转；
   - [`lib/pair_lifecycle.js`](./lib/pair_lifecycle.js) 与 [`lib/clock_and_turn_gap.js`](./lib/clock_and_turn_gap.js) 显式驱动 `0% → 37%（S01–S11 外部专家双镜头元反思含 PIVOT_CONSTRUCTIVE_BET）→ 62% 双拍夜科学脱锚绿洲（HOLIDAY_BUFFER → HOLIDAY_52，24 题全中文启发库）→ 85% 双拍清醒传灯（终生自省 → 导师落墨，HANDOFF_SEAL 优先于 holidayDue）`；独立退修短槽（`reviser.md`）豁免水位强推，修完即自然封存重投；统一识别温和退场四前缀；
   - 遵循「远端不可变原件 × 本地全可写工作台」第一性原理：所有新探索节点从洁净空白桌面（仅只读 `inputs/`）起步，内核自动将本树（合体树为双亲）前辈在研讨会写下的完整无损《结账手记》投影为本地只读文件 `.greatwall_donors/_wave_<W>_checkout_notes.md`，由新一代伴随在 `PRE_SPAWN` 按需 `read` 消化并 `pull_lineage(checkout)` 预备本地可写参考副本；85% 交班时审阅内置类 `git status` 清单 `worktree_inventory` 自主 `Push` 快照并自动执行 Post-Seal GC 清理临时垃圾。
3. **双场无主席海报学术会 × 双纪要测绘 × 三席独立旁观算力制衡局**：
   - [`lib/orchestrator/wave_poster_runner.js`](./lib/orchestrator/wave_poster_runner.js) 驱动默认宏治理闭环：学术双场不设主席、不发算力账，由 [`lib/host/session_fork.js`](./lib/host/session_fork.js) 零污染只读 `Fork` 封存一线探索者本体，携手 2 位首轮异步跨界客座理论学者完成两场「R1 背靠背挂海报 → R2 微批次自然拥挤度逛摊 → R3 反共识结账手记」；两场之间由 `library_chronicler` 在同会话两步接力产出《第一场详尽备忘录》（`ACTIVE` 留书架并供算力局）与约 750 字纯路标《第二场轻导引》（`SUPERSEDED` 折叠专喂第二场）；
   - 散会后交由从未在学术场发言的 **2 位独立旁观算力顾问**背靠背出谋，再由第 3 位无状态算力终裁官落槌 10 类正交动作（`OPEN_NEW_TREE` 显式命名、新树与合体树统一兑现 2 波幼苗保护期；凡含 `CONVERGE_SUBPROBLEM` 哪怕 `AUTOPILOT` 也强制挂起 `PENDING_HUMAN_APPROVAL` 待人类拍板）。
4. **常驻科研总控 (`gw_chief`)、端口解耦与 Phase 0 开放生态同步**：
   - 常驻 `greatwall-chief`（全景只读审码含外置胶囊/快照 + 当面直执权 + `Executive Diff` 审批卡 + `AUTOPILOT` 物理禁用无故挂起）；支持 Parse 0 六策略多模型异构路由（含双向对称反同构与跨物理窗口自适应时钟）；
   - 通过 [`lib/orchestrator/runtime_port.js`](./lib/orchestrator/runtime_port.js) 解耦编排层与宿主实现，支持 [`lib/skillpack.js`](./lib/skillpack.js) 与 `core_python/` Phase 0 开放科学生态（`phase0_ecosystem.json`）及外部 `agentskills.io` 技能包同源挂载（对封闭审稿/测绘角色物理屏蔽）；
   - [`client_src/`](./client_src/) 提供「三问与信号灯 / 馆藏生态地图与公报 / 多游标学派树与类 GitHub 节点微仓库抽屉」，经 [`tools/build_client.mjs`](./tools/build_client.mjs) 打包至 [`lib/client.js`](./lib/client.js)（零第三方 UI 库依赖，仅使用 DSH `--dsw-alias-*` 主题令牌）。

## 8 套单源标准角色 Preset（[`cordis.patch.yml`](./cordis.patch.yml)）

严格对齐全院 **8 类标准角色 × 42 个内核窄 MCP 工具**，全量挂载 `@deepseek-ai/dsh-tool-executor-native`：

- `greatwall-chief`：Superagent 总控（全景只读审码、零写/零终端/零外网，启用 `dsh-compaction-basic`）
- `greatwall-explorer`：一线探索者（读写本节点 worktree + 受限 Shell，仅只读保护官方 `inputs/`，本地克隆的 `.greatwall_donors/` 与 `.greatwall_library/` 完全可写，严禁开启 `pruner`；封存参会态由宿主零污染只读 Fork 并裁剪为只读工具集）
- `greatwall-verifier`：颠倒双盲审官（Stage 1 零沙箱零原生工具；Stage 2 双区空白沙箱 `submission/` 只读 + `reviewer_scratch/` 受限可写 + 断网 Shell，按工作区哈希强绑定）
- `greatwall-companion`：单节点伴随导师（只读本节点 worktree，按需 `resume`，顶栏固定精简提示词保 KV Cache）
- `greatwall-works`：科研仪器科（读写 `evaluators/` 与 `skills/`，禁改 `worktrees/`，拦截非科学文书伪工单）
- `greatwall-external-surveyor`：对外学术采编（**唯一可联网** + 受控学术引擎 `query_academic_sources`，物理禁读任何院内成果）
- `greatwall-chronicler`：知识测绘与终稿官（零外网、零终端、零写盘，负责双场中间双纪要接力、双路径多篇专题综述与 Stage 3 终稿冻结）
- `greatwall-db-only`：只读宏观治理沙箱预设（挂载外置只读 `conference_sandboxes/<conf_id>/` 与原生 `read / glob / grep`，零写、零终端、零外网，全院跨树只读 Clone；按阶段裁剪工具分别承载客座理论学者、独立旁观算力顾问、无状态算力终裁官以及向后兼容的传统主席模式）

## 从 DSH 0.2.2-rc.3 升级到 0.2.2-rc.5 说明

- **RC4 模型拒答**：DeepSeek 流式拒答以 `turn/end` 的 `error.code = CONTENT_REFUSED` 结束；长城保留原始错误并在遥测记录 `model_content_refused`，不触发无效重试。
- **RC5 文献搜索**：仅 `external_surveyor` 使用受控学术检索与 DSH Web 能力；搜索路由与自定义网关沿用 DSH RC5 官方设置。

## 构建、测试与自检

```bash
node tools/build_contracts.mjs   # 从 Python 单源注册表同步 42 工具 × 8 类角色契约快照
npm run build:client             # 从 client_src/ 重新生成 lib/client.js
npm test                         # 运行全量 Node 编排、沙箱与双场海报研讨回归单测
npm run doctor                   # 检查 42 工具、8 角色、8 套 Preset 与运行环境
```
