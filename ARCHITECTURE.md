# GreatWall Agent (`v0.4.0`) 系统架构说明

> **版本与状态声明**：本架构说明对应 **`v0.4.0` 净室全栈升级定稿**（**Apache 2.0 + DCO**）。`v0.4.0` 面向前六轮长程真机实测暴露出的 **14 项底层硬伤（`B-01 ~ B-14`）** 与深度 CLI 压测揪出的 **20 项中层缺陷（`M-01 ~ M-20`）** 开展零妥协净室重构：全面清零 `v0.3.x` 双轨包袱，确立 **「JSON 严进 × Markdown 雅出」** 的读写分离范式、**类 GitHub 节点微仓库**、**纯净三书架与四出口盲审闭环**、**`0% → 37% → 62% → 85%` 匀称节律**（退修短槽免强刷水位）与 **NGT 背靠背通用科学共同体研讨会**。  
> **文档定位**：本文面向开源协作者、多智能体科研系统研究者与二次改造开发者，从第一性原理系统阐述 GreatWall Agent 的问题背景、前沿文献坐标、三大原则与五大矛盾、8 角色 × 46 窄工具物理分权体系、四大正交子系统工作机理、精确工程契约以及当前坦诚局限。  
> **配套阅读**：
> - 四大子系统独立架构白皮书与精确 SQLite DDL（已全量升级至 `v0.4.0`）：[`docs/agent_kb_v0_3/`](./docs/agent_kb_v0_3/README.md)
> - 源码模块边界、900 行红线与验收命令：[`greatwall-v6up/MODULE_MAP.md`](./greatwall-v6up/MODULE_MAP.md)
> - 学术与工程参考全索引：[`REFERENCES.md`](./REFERENCES.md) · 演进清账本与路线图：[`ROADMAP.md`](./ROADMAP.md)

---

## 目录

- [0. 项目定位、读写分离范式与代码结构](#0-项目定位读写分离范式与代码结构)
- [1. 问题背景、前沿文献坐标与核心系统矛盾](#1-问题背景前沿文献坐标与核心系统矛盾)
- [2. 系统全景：三阶段生命周期与八角色物理分权](#2-系统全景三阶段生命周期与八角色物理分权)
- [3. 四大核心子系统深度拆解](#3-四大核心子系统深度拆解)
  - [3.1 设施工程（Infrastructure Engineering）](#31-设施工程infrastructure-engineering运行底座gw_chief-全景总控与人机工效)
  - [3.2 仪器科学工程（Instrument Science Engineering）](#32-仪器科学工程instrument-science-engineering纯粹科学边界隔离测量与一次性判别器自动退役)
  - [3.3 后勤与谱系工程（Logistics & Lineage Engineering）](#33-后勤与谱系工程logistics--lineage-engineering节点微仓库多叉演化树与匀称认知节律)
  - [3.4 图书馆与评审工程（Library & Peer-Review Engineering）](#34-图书馆与评审工程library--peer-review-engineering纯净三书架四出口盲审与-ngt-脉冲研讨会)
- [4. 核心工程契约与测试验证矩阵](#4-核心工程契约与测试验证矩阵)
- [5. 已知技术债与当前坦诚局限](#5-已知技术债与当前坦诚局限)

---

## 0. 项目定位、读写分离范式与代码结构

**GreatWall Agent（长城）** 是一套构建在开源 DeepSeek Harness（DSH `>= 0.2.2-rc.5`）插件体系与 Python / SQLite 单写者状态内核之上的**长周期、多学派并发自主科研多智能体实验基座**。

在 `v0.4.0` 中，整座系统确立了一项贯穿全栈的 Agent-Computer Interface（ACI）核心原则——**「JSON 严进，Markdown 雅出」（CQRS 读写分离）**：
- **写入面（Model → System）**：所有向内核写入数据的动作一律走强类型 **JSON Tool Schema** 落入单写者 **SQLite**（结构字段靠 Schema + 约束 + 触发器硬校验零漂移；长正文散文字段如 `readme_md`、`archive_map_md`、`paper.md` 让模型自由撰写自然学术 Markdown，绝不做死板正则拷打）；
- **阅读面（System → Model）**：面向大模型的全景只读拉取视图（如 `pull_lineage(mode="tree")` 类 GitHub 多叉演化树图 `< 4 KB`、`get_library_overview` 外 JSON 元数据壳 + 内纯净 `overview_md`）均由确定性 Python 代码从 SQLite 实时渲染成高信噪比 Markdown，彻底消除重复 JSON 键名噪音与 `\n` 转义灾难，**一字不阉割完整子题目标原文与《馆藏生态地图》**；
- **控制面与 UI 消费面（System → Runtime / UI）**：调度快照（`schedule_snapshot`）与指挥舱投影（`ui_inspector`）继续走强结构化 JSON，确保并发调度与前端组件稳健零脆弱。

全部可运行源码位于 [`greatwall-v6up/`](./greatwall-v6up/)（全仓源码单文件严格 `< 900` 行）：

```text
greatwall-v6up/
├── MODULE_MAP.md                          # 模块边界、900 行工程红线与验收命令
├── core_python/                           # Python 3.11+ 单写者状态内核与隔离评测执行器
│   ├── config.json                        # 360k 窗口上限、0.37 / 0.62 / 0.85 三档水位、1500 字反思上限与配额配置
│   ├── agents/                            # 8 份高品味通用科学宪章（零特定赛题过拟合术语）
│   ├── prompts/
│   │   ├── meta_reflection_categories.yaml # The Station 原版 9 维通用外部专家反思题库（S01–S09）
│   │   └── holiday_prompts.yaml           # 62% 夜科学停码漫游随机启发题库
│   ├── evaluators/
│   │   ├── base_instrument.py             # 仪器标准取数 get_public_input() 与四态返回体校验
│   │   └── isolated_runner.py             # 跨进程可取消隔离执行、四元复合缓存、观测瞬间快照与校准回归
│   ├── mcp_server/
│   │   ├── db/                            # 净室 v0.4.0 数据底座（33 业务表 + 2 FTS5 + 2 视图 + 4 防篡改触发器 + 1 纪元触发器 + 无损迁移）
│   │   ├── db_runtime.py & db_schema.py   # 真只读连接、进程级单写者锁与薄门面
│   │   ├── tool_registry.py & tool_specs_*.py # 8 角色 × 46 内核窄 MCP 工具单一契约源（Schema 0.4.0）
│   │   ├── greatwall_core_mcp.py          # 快慢双池并发 stdio JSON-RPC 2.0 入口与 $/cancelRequest 真取消
│   │   ├── academic_search_engine.py      # query_academic_sources 受控学术检索与公式段落提取引擎
│   │   ├── works_discriminator_eval.py    # 判别器对冻结快照直测与自动退役机制
│   │   ├── control_plane/                 # 无环控制面子域（lineage_repo_view / tree_worktree_prep / paper_capsule / blind_sandbox / wave_ledger / wave_engine / wave_verdict_actions / operator_ops / delivery_freeze / ui_projection 等）
│   │   └── tools_*.py                     # 8 类角色窄工具实现（含独立拆分的 tools_verifier_stage2 / tools_explorer_pull / tools_companion_handoff）
│   └── skills/                            # 主控操作规程 (SKILL.md) 与共享探针台账 SKILL_LEDGER.json
├── dsh_plugin/                            # DSH (>= 0.2.2-rc.5) Cordis 插件与模块化只读指挥舱
│   ├── cordis.patch.yml & package.json    # 插件清单（v0.4.0）与 8 套单源角色 Preset
│   ├── client_src/                        # 零第三方依赖前端源码（三问与信号灯 / 馆藏生态地图与公报 / 节点微仓库抽屉）
│   ├── lib/
│   │   ├── contracts.generated.json       # 由 Python 注册表自动生成的 46 工具 × 8 角色跨层契约快照
│   │   ├── clock_and_turn_gap.js          # 0.37 / 0.62 / 0.85 三档物理时钟与温和退场四前缀识别
│   │   ├── pair_lifecycle.js              # 单代探索者 × 伴随导师生命周期编排（含退修短槽免强刷 85%）
│   │   ├── read_isolated_sandbox.js       # 双向 realpathSync 沙箱守卫（保护 inputs / .parent_archive / donors / library）
│   │   ├── orchestrator/                  # 三阶段派发与 NGT 通用科学共同体研讨会驱动 (wave_conference_runner.js)
│   │   ├── runtime/ & sessions/ & host/   # host.lock、并发槽位、Outbox 消费者（含 REFRESH_ARCHIVE_MAP）、gw_chief 锚点卡与审批卡
│   └── test/                              # 64 项 Node 全栈与双剧本零费用端到端沙盘测试
└── tests/                                 # Python 全量回归套件与 replay_v04 跨范式黄金物料库
```

---

## 1. 问题背景、前沿文献坐标与核心系统矛盾

### 1.1 为什么通用多智能体框架撑不起长程自主科研？

当前基座模型拥有强大的局部符号推演与编程带宽，但其学术品味（Research Taste）与长程自我纠偏能力依然薄弱。一旦进入十小时级、多学派并发的科学探索，通用框架会集中暴露五类结构性失效：

1. **长上下文退化与局部吸引子内卷**：单会话膨胀后注意力被早期局部修补锚定，在低价值局部极值或等价归约里反复打转；
2. **群体多样性坍塌（Diversity Collapse）**：早期暴露领先草稿或在研讨会里抢先发言锚定他人，迅速把并发算力坍缩成昂贵的同质重复；
3. **路灯效应、馆藏灌水与过度声称**：模型偏向容易写代码、容易出图表的边角修补，或把有限计算下的未命中夸大为普遍不可能定理；若常规推进与真正突破混杂入馆，中央馆很快被噪音淹没；
4. **中层工程摩擦反噬科学思考**：冗长八股表单、千余文件目录反复拷贝超时、把评测脚本故障或文书包装瑕疵打回重审、把大坨未压缩 JSON 灌进上下文触发截断致盲，会把智能体拖垮在非科学杂务上；
5. **宏观无法收敛与人类注意力过载**：缺乏客观饱和信号、开放题直通终局机制与低噪音总控界面，导致首题久拖不决或人类 PI 被拖成人工调度员。

### 1.2 六大前沿范式在 `v0.4.0` 中的精准落位

| 前沿研究范式 | 核心实证洞察 | 在 GreatWall `v0.4.0` 中的精准落位 |
| :--- | :--- | :--- |
| **The Station v1/v2**<br>(`arXiv:2608.23691`, `2610.08927`) | 私有血统记忆 0% 开放 vs 公共馆 37% 解锁；微型论文与客观地图；三维评审；9 维外部专家反思；夜科学停顿；「校准而非跟风」 | 本树微仓库 `0%` 全开 vs 外树 `L3/L2` `0–37%` 温和裁剪；`publish_archive_map` 客观《馆藏生态地图》；**完整移植 Station 9 维通用反思题库 (`S01–S09`)** 随机抽 2 镜；`62%` 夜科学漫游；`37%` 后强调 Calibration, Not Herding |
| **ACL 2026 Diversity Collapse & NGT** | 先发言锚定级联与阿谀附和是群体思维坍塌主因；Nominal Group Technique（NGT）背靠背独立立论可显著保真多样性 | 研讨会 `ROUND_1_OPEN_POSTS` 物理隔离未交齐前他人发言（`ngt_blind_round_1 = true`），收齐后自动切 `ROUND_2_PEER_REPLIES` 全量解封横向交锋 |
| **OpenAI 圈双覆盖猜想 (CDC) 提示词** | 按底层思想维护 `Approach Families`；严打等价归约伪完成；卡定理级缺失引理即标阻塞；7 类陷阱对抗红队严审 | `method_families` 附置顶公理 `pinned_axioms` 与正交边界 `orthogonal_contrast`；单树杈卡引理挂 `open_lemma_gaps` 腾槽；双区沙箱红队严审 + `ACCEPT_NARROWED` 剥离越界 |
| **Google Quantum Swarm**<br>(`arXiv:2611.09822`) | 异步已验证知识库（决策改变门槛）+ 周期性虚拟会议强制点对点质询，未验证构想显式标记 | 纯净三书架 + **「决策改变试金石」**（常规有效推进归 `VERIFIED_IN_TREE` 回写本树徽章，不灌水中央馆）；研讨会点对点跟帖与 `[UNVERIFIED]` 硬标注 |
| **Cogentic**<br>(`arXiv:2609.40324`) | 独立 Summarizer 蒸馏指针；对抗性审稿默认每步存疑；`Record`（反例/异议）+ `Verified Ledger` + 沉船局部引理打捞 | 伴随导师写 `<=600` 字 `save_spawn_guidance` 与自然散文微仓库 `readme_md`；四出口双盲审 + `propose_salvaged_lemma` 与归档自动打捞 |
| **DeepSeek Super-agent & The Bitter Lesson** | **校验与状态机下沉代码内核，提示词回归纯粹科学品味**；物理剥权总控入口 + 置顶真源卡 + 人机注意力保护 | 8 份角色宪章 100% 脱离赛题过拟合术语；常驻总控 `gw_chief` 全景只读审码 + 六大当面直执权 + `AUTOPILOT` 物理禁用 `PAUSE_FOR_HUMAN` |

### 1.3 非标量科学任务的通用性坚守与五大系统矛盾

GreatWall 面向**纯数学定理证明、形式化验证（Lean 4）、构造性反例、复杂系统建模与无单一标量分数的开放机理发现**，严守四大通用底线：允许 0 判定器开局、正负成果（`POS_THEOREM / NEG_COUNTEREXAMPLE / BARRIER_PROOF`）平权入馆、废除一刀切标量/正则审稿硬编码、支持四通道收敛（含 `PAUSED_SATURATED` 合法直通 Stage 3 终签）。

全栈正面化解五大矛盾：
1. **确定性代码控制 vs. 模型学术自主权**：事务、触发器、沙箱、槽位守恒 $\sum_{\text{ACTIVE}} k_i \le M$ 与 `10 MB` 胶囊打包自愈由代码内核兜底；科学推理与同行评议完全交还模型。
2. **高并发扩展 vs. 树内无冲突与极速交班**：学派树 DAG 与槽位配额解耦；原子预认领 + 独立 `worktrees/<node_id>/` + **`.parent_archive/` 同卷硬链接保洁 + 锁外单次轻量快照（`1,800` 文件 `< 1s`）** 根治 60s 交班超时风暴。
3. **跨树隔离（防趋同） vs. 树内贯通与跨树嫁接**：`0–37%` 调 `get_library_overview` 温和裁剪不报错（仅给题面、仪器名录与外藏 `[R###]`）；`SYNTHESIS` 合体初代根 `tools/` 保持中立空白，凭 `.greatwall_donors/DONOR_INDEX.md` 与 `pull_lineage(checkout)` 按需提取双亲资产。
4. **反路灯、防灌水 vs. 保护探索品味**：废除 `publish_tier / ADDENDUM / MARGINAL_NOTE` 杂糅，中央 `[L3]` 唯留 `CORE / SUPERSEDED`，常规有效推进走 `VERIFIED_IN_TREE` 回写本树 `[✅ Tree-Verified]` 徽章；路灯与饱和信号仅统计新增 `CORE L3`。
5. **科研防伪红线 vs. 主任级人机协同工效**：触发器与沙箱焊死防造假底线，同时开放 `gw_chief` 全景只读审码与六大当面直执权，配合树感知锚点卡与 `Executive Diff` 审批卡。

---

## 2. 系统全景：三阶段生命周期与八角色物理分权

### 2.1 三层嵌套架构全景图（`v0.4.0`）

```mermaid
flowchart TB
    subgraph H["顶层人机协同平面（全景透明 · 当面直执 · 先议后行 · 保护人类注意力）"]
        PI["人类首席科学家 (PI)"]
        CHIEF["gw_chief 常驻总控<br/>对话式协同立项 · 全景只读审码（含外置胶囊/快照）<br/>调树/剪枝/点穴/合体 · 带补丁批公报 · 解锁子题与独立复审"]
        UI["右侧指挥舱（三问信号灯 · 馆藏生态地图 · 类 GitHub 节点微仓库抽屉）"]
        PI <--> CHIEF & UI
    end

    subgraph BASE["设施工程 (单写者底座) × 仪器科学工程 (纯粹科学测量标尺)"]
        DB["SQLite WAL 净室库（33 业务表 + 2 FTS5 + 2 视图 + 4 防篡改硬触发器）<br/>唯一无债守恒 Σk_i ≤ M · 可逆休耕 SET_TREE_SLOTS(0) · 温和退场四前缀封存"]
        INST["works_engineer + 三档四态隔离评测台 + 观测瞬间代码快照<br/>《仪器使用手册》强制交付 · 拦截文书伪工单 · 运行期主仪器稳定性契约<br/>一次性 DISCRIMINATOR 冻结快照直测后自动退役"]
    end

    subgraph MICRO["微观与谱系层（后勤与谱系工程 · 类 GitHub 微仓库 × 匀称认知节律）"]
        TREE["只追加学派谱系树 (method_families DAG · pinned_axioms ≤ 5)<br/>• pull_lineage(tree <4KB / readme 零脏列 / filter / checkout)<br/>• .parent_archive/ 同卷硬链接保洁 + 锁外单次轻量快照 (<1s)"]
        PAIR["并发探索单元 (独立 worktrees/<node_id>/ · 360k 窗口)<br/>explorer (0%→37%双镜头→62%夜科学→85% HANDOFF_SEAL) ◄──► lineage_companion<br/>save_spawn_guidance (≤600字) · 退修短槽 REVISION_TASK.md 免强刷水位"]
        TREE <--> PAIR
    end

    subgraph MESO["中观学术准入层（双区空白沙箱四出口盲审 · 决策改变试金石）"]
        VER["library_verifier 独立双区空白沙箱法庭<br/>只读 submission/（母本快照 + INCREMENTAL_DIFF.md + 观测快照 + 公开仪器）+ 可写 reviewer_scratch/<br/>四出口：① CORE L3（折叠旧版 SUPERSEDED） ② VERIFIED_IN_TREE（回写本树徽章）<br/>③ REVISE（独立退修短槽，满 3 次入 L2） ④ REFUTED → L2 反例架（+ 沉船打捞）"]
    end

    subgraph MACRO["宏观纯净三书架 × 客观生态地图 × NGT 脉冲研讨会《公报》"]
        LIB["中央图书馆纯净三书架（JSON 严进 × Markdown 雅出）<br/>• 典藏突破架 [L3] (CORE / SUPERSEDED) · 跨树反例架 [L2] · 经典文献架 [R###]<br/>• get_library_overview：外 JSON 元数据壳 + 内纯净 overview_md（绝不阉割题面与生态地图）<br/>• get_library_entry(summary_and_api <4KB)：挂载胶囊默认直呈 CAPSULE_API.md"]
        CHR["知识测绘与终稿官 (library_chronicler · 零外网零写盘)<br/>• Outbox REFRESH_ARCHIVE_MAP 驱动 publish_archive_map 刷新客观《馆藏生态地图》<br/>• 按需专题综述 · Stage 3 终稿（支持 PAUSED_SATURATED 合法结项）"]
        CONF["NGT 脉冲研讨会 & 三段式《研讨会公报》 (conference_chair)<br/>• 递归 CTE 祖先去重 · 置顶 <6KB 极简三卡首屏（agenda 零冗余污染）<br/>• R1 NGT 背靠背盲发 → R2 盲点与同构交锋 → 主席追辩 (≤3 轮) → 三段式公报<br/>• AUTOPILOT 物理禁用 PAUSE_FOR_HUMAN"]
    end

    H <--> DB
    PAIR <--> INST
    PAIR -.->|"papers/<slug>/ (10MB 自愈胶囊) 异步送审"| VER
    VER -->|"CORE L3 / VERIFIED_IN_TREE 徽章 / REVISE 短槽 / L2"| LIB & TREE
    LIB -.->|"0–37% 温和裁剪外藏 | 37%+ 完整 overview_md 与胶囊只读挂载"| PAIR
    LIB <--> CHR
    LIB & PAIR ==>|"波次达标 / 冷启动 / 总控强召"| CONF
    CONF ==>|"公报委任状 + SET_TREE_SLOTS / PRUNE / SYNTHESIS / OPEN / CONVERGE"| TREE
```

### 2.2 宏观三阶段生命周期（Stage 1–3）

- **Stage 1（对话式协同立项与冷启动）**：人类 PI 在 `gw_chief` 对话窗敲定 `Parse 0`（持久化单子题完整目标 `question_goal_md` 根治跨题腰斩 `B-14`、可选串行依赖 `question_order`、预算与首批正交树 `seed_families`；$M \ge 4$ 时默认留 1 机动席位）。并行执行 `works_engineer` 初始仪器校准上线（附必填《仪器使用手册》）与 `external_surveyor` 经 `query_academic_sources` 建立多学派正交文献图谱（经典基础界 + $\ge 3$ 条正交现代路线），确定性门禁核验后进入 Stage 2。
- **Stage 2（微仓库并发演化、四出口盲审与 NGT 脉冲研讨会）**：各学派树按配额 $k_i$ 原子预认领前沿并在独立 `worktrees/<node_id>/` 中按 `0% → 37% → 62% → 85%` 推进；独立退修短槽按 `REVISION_TASK.md` 轻快修完即交班重投；成熟成果以 `10 MB` 自愈论文包异步送双区空白沙箱盲审；每达波次节拍，暂停本子题新派发，经递归 CTE 祖先去重召集独立活跃分支最前线代表召开 NGT 研讨会并签发《研讨会公报》，驱动可逆休耕、正交新树开辟、跨树合体、反路灯剪枝与四通道收敛。
- **Stage 3（终局汇编与外部不可变冻结一步终核）**：全部必答子题完成 `FULL_GOAL` **或已合法进入 `PAUSED_SATURATED` 且拥有 $\ge 1$ 篇当前口径在役 `CORE L3`**（或人类批准部分交付）且在途铲子清零后，断网 `library_chronicler` 基于在役 `CORE L3` 胶囊导出五件套终稿至工作区外不可变冻结目录；独立盲审官复跑核验，单写者事务比对磁盘 SHA-256 一致即一步签发 `CLOSED_VERIFIED`。

### 2.3 八角色最小权限隔离矩阵（8 角色 × 46 内核窄工具）

全院精确固化为 **8 个物理隔离角色 × 46 个内核窄 MCP 工具**（`CONTRACTS_SCHEMA_VERSION = "0.4.0"`，另加宿主级 `chief_get_node_recent_activity`）：

| 角色名 | 归属工程 | 外网 / 原生文件 / 终端权限 | 核心职责与工具数 |
| :--- | :--- | :--- | :--- |
| **`gw_chief`** | 设施工程 | 无外网 · 只读 `read/glob/grep`（含工作区及外置胶囊/快照只读区）· 无写 · 无终端 | 实验室主任与人机总入口：对话立项、全景只读审码、六大当面直执权（调树/剪枝/点穴/合体/带补丁批公报/解锁子题/阳光复审）、宽泛指令先议后行（**10 工具**） |
| **`works_engineer`** | 仪器科学 | 无外网 · 仅写 `evaluators/` 与 `skills/` · 受限终端 | 三类仪器注册与校准升版（附必填手册）、拦截非科学文书伪工单、守护运行期主仪器稳定性、一次性判别器对冻结快照直测并自动退役、Stage B 重评（**6 工具**） |
| **`explorer`** | 后勤与谱系 | 无外网 · 读写本节点 Worktree（`inputs / .parent_archive / donors / .greatwall_library` 只读；62%/85% 切只读）· 受限终端 | 一线独立学者：`0%` 起读本子题完整判据、`get_library_overview`、`pull_lineage(tree)` 独立破局；`37%` 外部专家双镜头问诊校准视野；`62%` 夜科学漫游；`85%` 亲笔总结；达决策改变标准时起草 `papers/<slug>/` 论文包（**11 工具**） |
| **`lineage_companion`** | 后勤与谱系 | 无外网 · 只读本节点 Worktree · 无写 · 无终端（**封存参会态物理卸载写工具**） | 苏格拉底导师与知识结晶师：`PRE_SPAWN` 写 `<=600` 字 `save_spawn_guidance`；`37%` 依随机抽中 2 个 Station 外部专家镜头真 P2P 问诊（`1,500` 字/轮）；`85%` 封装节点微仓库（`about_md / topics / readme_md / headline_summary`）并异步送审；封存后代表分支出席 NGT 研讨会（**13 工具**） |
| **`external_surveyor`** | 图书馆与评审 | **全院唯一可联网** · 专用学术引擎 `query_academic_sources` · 物理禁读院内一切 | 直连 OpenAlex / arXiv / Crossref / Wikipedia 提取原文定理与公式段落，按**单卡单源零私货**产出外藏 `[R###]`（**4 工具**） |
| **`library_chronicler`** | 图书馆与评审 | 无外网 · 无写盘 · 无终端 · 只读内藏与 Stage 3 受控导出 | 响应 Outbox `REFRESH_ARCHIVE_MAP` 调用 `publish_archive_map` 维护纯客观《馆藏生态地图》（`80–2,500` 字，零路线指令）；按需撰写专题综述；Stage 3 冻结终稿（**6 工具**） |
| **`library_verifier`** | 图书馆与评审 | 无外网 · 双区空白沙箱（`submission/` 只读 + `reviewer_scratch/` 受限可写 + 断网终端） | 对抗性双盲红队与典藏守门人：Stage 1 盲测锁严谨度（挂载母本快照与 `INCREMENTAL_DIFF.md`）；Stage 2 宿主强绑定 `review_id` 查重定级，执行四出口分流（`CORE L3` / `VERIFIED_IN_TREE` / `REVISE` / `L2`）与沉船打捞（**7 工具**） |
| **`conference_chair`** | 图书馆与评审 | 无外网 · 无文件读写 · 无终端 · 免 `node_id` 全馆查卷 | 脉冲研讨会主持人：审阅置顶 `<6KB` 极简三卡、完整生态地图与看板帖流，按底层科学机制与 No Domain Prejudice 原则动态追辩（`<=3` 轮）并签发三段式《研讨会公报》（**9 工具**） |

---

## 3. 四大核心子系统深度拆解

### 3.1 设施工程（Infrastructure Engineering）：运行底座、`gw_chief` 全景总控与人机工效
> 详细白皮书：[`ARCH_PAPER_01_设施工程`](./docs/agent_kb_v0_3/ARCH_PAPER_01_设施工程_Infrastructure_Engineering.md)

- **净室单写者底座与双池真取消**：Node 薄插件 + Python 快慢双池（`fast_pool < 50ms` / `compute_pool` 支持 `$/cancelRequest` 实时杀子进程树）；进程级 `_SINGLE_WRITER_LOCK` + `BEGIN IMMEDIATE` 串行写事务；`host.lock` 防双开与 `epoch_id` 纪元栅栏；Windows 沙箱清理采用 `_rmtree_force` 递归清只读位并严格包裹在 `try/finally` 中，彻底根治孤儿槽位与 `Errno 13` 死循环（`B-10`）。
- **Outbox 全链路真实接线**：事务后 `runtime_effects` 按 60 秒租约并发消费，**`REFRESH_ARCHIVE_MAP` 真实拉起 `library_chronicler` 异步刷新《馆藏生态地图》**（`B-13`），`DELIVER_BRANCH_NOTE` 载荷统一为 `{note_id, note_md}`（`B-09`）。
- **温和退场四前缀与无债槽位守恒**：全院严守 $\sum_{\text{ACTIVE}} k_i \le M$，老树可随时 `SET_TREE_SLOTS(0)` 可逆休耕；对休眠、缩编（`DRAINED_BY_SLOT_REDUCTION`）、剪枝、归档四类温和退场，探索者跑完当前回合立即进入只读总结 + `HANDOFF_SEAL` 封存再释槽，根绝“在途节点冻成木乃伊”（`B-07`）。
- **`gw_chief` 与指挥舱 UI**：全景只读审码（含外置 `library_capsules/`、`snapshots/`、`eval_artifacts/`），六大当面直执权 + 宽泛指令先议后行 + `AUTOPILOT` 物理禁用 `PAUSE_FOR_HUMAN`；前端 `client_src/` 升级为「三问信号灯 · 馆藏生态地图与公报 · 类 GitHub 节点微仓库抽屉」。

### 3.2 仪器科学工程（Instrument Science Engineering）：纯粹科学边界、隔离测量与一次性判别器自动退役
> 详细白皮书：[`ARCH_PAPER_02_仪器科学工程`](./docs/agent_kb_v0_3/ARCH_PAPER_02_仪器科学工程_Instrument_Science_Engineering.md)

- **纯粹科学边界门禁与运行期主仪器稳定性契约（`v0.4.0` 新增）**：内核自动拦截要求编写“论文排版/字数检查/manifest 打包脚本”的非科学文书工单；进入 `STAGE2_EVOLVE` 后，已处于 `HEALTHY` 的主判据仪器（`VERDICT / ENV`）唯绑定真实 `INSTRUMENT_ERROR` 或 `EXPLOIT` 工单方可升版，确保跨代评测基准稳定可比。
- **《仪器使用手册》强制交付门禁**：注册与升版必填 `purpose_one_liner`（一句话简介）与 `usage_manual_md`（接口契约、最小复跑样例与 `tracks` 词典）；探索者在 `overview_md` 中只见分组精简名录，按需调 `get_library_entry("INST:<id>")` 查阅完整手册。
- **观测瞬间冻结快照 & 一次性判别器直测后自动退役**：每次正式观测原子冻结代码快照至 `eval_artifacts/<obs_id>/code_snapshot/`；研讨会 `DISCRIMINATOR` 工单由工造司直测目标冻结快照并将报告写入 `discriminator_eval_report_json`，**直测结案后内核自动将该一次性判别器置 `is_active = 0` 退役**（不误退通用 `ENV` 或全局仪器，历史手册仍可凭 `INST:<id>` 溯源），彻底防止长程运行中过期判别器越滚越多污染每代探索者开局与盲审沙箱。

### 3.3 后勤与谱系工程（Logistics & Lineage Engineering）：节点微仓库、多叉演化树与匀称认知节律
> 详细白皮书：[`ARCH_PAPER_03_后勤工程`](./docs/agent_kb_v0_3/ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md)

- **类 GitHub 节点微仓库与 `pull_lineage` 四模式**：彻底废除 8,000 字 `lineage_briefings` 与 A/B 八股交班，确立原生微仓库字段（`spawn_guidance_md <= 600字`、`about_md 15–160字`、`topics_json 2–4个禁填'general'`、`readme_md 150–3000字自然学术散文`、`headline_summary`、自动扫描 `packages_json`、`pinned_axioms <= 5条`）。`pull_lineage` 提供：
  - `mode="tree"`：`< 4 KB` 类 GitHub 缩进式多叉演化树图（含置顶公理、客观硬徽章 `[🏆 CORE]` / `[✅ Tree-Verified]` / `[📌]`、topics 与 packages）；
  - `mode="readme"`：100% 物理剥离数据库运维脏列的干净节点主页；
  - `mode="filter"`：跨分叉按机制 `topic` 精确筛选正反节点；
  - `mode="checkout"`：一键检出同树旁系（`.greatwall_intra_donors/`）或跨树合体双亲（`.greatwall_donors/`）干净代码与资产。
- **5+1 类分支工作树检出与 `.parent_archive/` 硬链接保洁（`B-05`）**：顺延深挖（`EXTEND`）桌面仅保留干净 `tools/*.py` 与顶层轻汇总，父快照全量历史通过**同卷硬链接 `os.link` + `0o444` 只读**收纳进 `.parent_archive/`（纳入快照 `skip_names` 防套娃），配合写事务锁外单次轻量快照，实测 `1,800` 文件交班耗时 **`< 1s`**；`SYNTHESIS` 合体初代根 `tools/` 保持中立空白；`REVISE_MANUSCRIPT` 退修短槽自动生成内联审稿账本的 `REVISION_TASK.md`。
- **匀称认知节律（`0% → 37% → 62% → 85%`）与退修短槽豁免**：
  - **`0%` 单题聚焦（`< 3.5 KB`）**：注入 `subproblem_runtime_state.question_goal_md` 完整本题原文（根治多题契约腰斩 `B-14`）与 `<=600` 字导师战略寄语；
  - **`37%` 外部专家双镜头反思**：从 Station 9 维通用题库（`S01–S09`）由内核 RNG 抽取 2 个不同维度镜头开展 1–2 轮真苏格拉底问答（放宽至 **`1,500` 字/轮**，告别 500 字电报截断），解锁全馆后秉持「校准而非跟风」原则；
  - **`62%` 夜科学漫游**：精准位于 `37%` 与 `85%` 正中点（三段比例 `37% : 25% : 23%`），短时切只读 2 回合登记跨界假说 `submit_holiday_bet`；
  - **`85%`（`HANDOFF_SEAL`）从容收官**：给足 37% 后的深挖与验真空间，探索者只读亲笔总结，伴随封装微仓库并异步送审；
  - **独立退修短槽免强刷水位**：携带 `REVISION_TASK.md` 的 `REVISE_MANUSCRIPT` 短槽豁免 37%/62%/85% 强推循环，按审稿意见修完验真并结束回合后直接进入 `HANDOFF_SEAL` 重投，不白烧 30 万 Token。

### 3.4 图书馆与评审工程（Library & Peer-Review Engineering）：纯净三书架、四出口盲审与 NGT 脉冲研讨会
> 详细白皮书：[`ARCH_PAPER_04_图书馆工程`](./docs/agent_kb_v0_3/ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md)

- **纯净三书架 × 「JSON 严进，Markdown 雅出」**：
  - 物理删除 `publish_tier / ADDENDUM / MARGINAL_NOTE / parent_entry_id` 与旧四栏表 `subproblem_living_surveys`；
  - 中央典藏架 **`[L3]`** 仅留 `CORE / SUPERSEDED`（同路线超越覆盖时原子折叠旧版），跨树反例架 **`[L2]`** 专收证伪与超限异议，经典文献架 **`[R###]`** 由 `external_surveyor` 单卡单源维护；
  - **`get_library_overview`**：`0–37%` 温和裁剪不报错；`37%+` 返回极简 JSON 元数据壳（`counts / entry_ids / access_tier`）+ Python 实时渲染的纯净 **`overview_md`**（完整保留题面原文与 `publish_archive_map` 撰写的客观《馆藏生态地图》，绝不截断核心认知信息）；
  - **`get_library_entry`**：新增 `detail_level="summary_and_api"`（挂载时默认启用，`< 4 KB` 直呈摘要、精确成立域与 `CAPSULE_API.md`），胶囊打包放宽至 **`10 MB / 64 文件`** 并自动将 `>= 1 MB / .log` 归入 `supporting/raw_logs/`。
- **四出口双盲审与「决策改变试金石」**：
  - 移除旧版 Stage 2 霸王锁（`B-06`），三维打分 `overall = 0.40R + 0.25N + 0.35S`：
    1. **`CORE L3`（`ACCEPT` / `ACCEPT_NARROWED`）**：`R >= 7` 且 `(N >= 7 或 S >= 7)` 且 `overall >= 7.0`，入驻中央典藏（`ACCEPT_NARROWED` 同步剥离越界部分入 `L2`），重置停滞计数并触发 Outbox `REFRESH_ARCHIVE_MAP`；
    2. **`VERIFIED_IN_TREE`（`CLOSED_TREE_VERIFIED`）**：`R >= 7` 但仅属本树常规推进（`N <= 6` 且 `S <= 6` 或 `overall < 7.0`），原子回写 `[✅ Tree-Verified]` 徽章与 `verifier_receipt_md` 至已封存源节点（触发器豁免回写列，不灌水中央馆、不重置停滞计数）；
    3. **`REVISE`**：生成本树独立 `REVISE_MANUSCRIPT` 退修短槽（投稿节点选 `CONCLUDE` 时若有在审稿件受保护不早死 `M-18`），重投沙箱自动挂载母本快照与 `INCREMENTAL_DIFF.md`，满 3 次自动归 `L2(UNRESOLVED_OBJECTION)`；
    4. **`REFUTED`**：入 `L2` 反例架，废稿中若含严密局部引理可经 `propose_salvaged_lemma` 异会话打捞。
- **NGT 背靠背通用科学共同体研讨会与《研讨会公报》**：
  - **递归 CTE 子树祖先去重（`B-04`）**：凡子树下方已有封存后代入席的祖先一律不重复上桌，仅保留独立活跃分支最前线代表；
  - **主席置顶 `< 6 KB` 极简三卡首屏（`B-01 / M-20`）**：`hard_ledger` 置首，彻底根除 `agenda_json` 重复塞入未压缩大账本的 63KB 爆炸，完整《馆藏生态地图》紧随首屏后供精读，`board_posts` 殿后；
  - **第 1 轮 NGT 背靠背物理盲发**：收齐前物理隐藏他人本轮发言，斩断先发言锚定级联；第 2 轮聚焦隐性同构、群体共享盲点、精确失效范围与成熟跨学派嫁接；
  - **四阶段通用议题与三段式公报**：零特定赛题术语，主席按 No Domain Prejudice 治理研究组合，支持 `PRUNE_BRANCH_TIP / SET_TREE_SLOTS / ARCHIVE_FAMILY / OPEN_NEW_TREE / SPAWN_SYNTHESIS / DISCRIMINATOR / CONVERGE_SUBPROBLEM`（修复剪枝/归档全套 SQL 错列 `B-11` 与饱和直通 Stage 3 `B-12`）。

---

## 4. 核心工程契约与测试验证矩阵

- **跨层契约单一真源**：[`core_python/mcp_server/tool_registry.py`](./greatwall-v6up/core_python/mcp_server/tool_registry.py)（`CONTRACTS_SCHEMA_VERSION = "0.4.0"`，**8 角色 × 46 个内核窄工具**），由 `build_contracts.mjs` 与 `control_plane/describe_contracts` 自动同步并强校验 Node/Python 100% 一致。
- **净室 SQLite 底座**：**33 张核心业务表 + 2 张 FTS5 虚拟表 + 2 个只读视图 + 4 条防篡改硬触发器（`trg_nodes_lock_sealed_handoff` 精确豁免徽章回写列）+ 1 条纪元继承触发器 + 6 条 FTS5 同步触发器**，支持从 `v0.2.0` / `v0.3.x` 存量旧库幂等无损热迁移。完整精确 DDL 见 [`agent_kb_v0_3_04`](./docs/agent_kb_v0_3/agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)。
- **全栈验证基准（`v0.4.0` 发布前实测全绿）**：
  - Python 核心回归套件（含 `test_v04_cleanroom_and_replay.py` 9 项净室与 M-16~M-20 永久守卫、`test_architecture_contracts.py` 单文件 `< 900` 行红线、`v0.2.0` 迁移、并发与取消）：**50/50 PASS**；
  - Node 全栈回归（含双剧本零费用端到端沙盘）+ `doctor`：**64/64 PASS** + **8/8 `[OK]`**；
  - 8 大中层机制 CLI 深探针：**5/5 PASS**；
  - 第六轮真实 54 节点独立迁移副本全栈压测（含 Wave 5 首屏 `5,049 B`、Q3 纯净 `overview_md` `15,271 B`、前端三视图渲染与真实 `PRUNE_BRANCH_TIP`）：**6/6 PASS**。

---

## 5. 已知技术债与当前坦诚局限

1. **受控跨领域等预算对照实验待开展**：`v0.4.0` 已在代码级与真实 54 节点回放上清除全部已知中层硬伤，但多学派制度在固定 Token 预算下相对单智能体基线的净收益，仍待纯数学证明、算法优化与开放机理发现三类真机课题的定量消融实验检验。
2. **应用层软沙箱与单宿主绑定**：当前隔离沙箱依赖路径规范化（`fs.realpathSync`）与命令守卫，尚未接入 Docker / WSL2 / MicroVM 内核级容器与 cgroups 硬资源隔离；插件编排层目前仍绑定 DSH Cordis 运行时。
3. **超大规模并发（64+ 活跃铲子）的分层研讨会待演进**：当前中小并发（2–12 路）下独立活跃分支最前线代表制信息保真度最优；未来若扩展至单子题数十把并发铲子，可在树内先做同树末端分层摘要。
4. **科学直觉天花板**：制度能消除群体坍塌、路灯刷分、馆藏灌水、过度声称与工程卡死，但真正划时代的科学洞见上限依然取决于基座模型推理能力与人类 PI 的关键点拨。
