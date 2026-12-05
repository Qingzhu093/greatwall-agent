# GreatWall Agent (`v0.4.3-alpha.5`) 系统架构白皮书

> **版本与定位**：本文是 **GreatWall Agent `v0.4.3`**（Apache 2.0 + DCO）的系统级架构总纲。本文面向**没有任何历史对话上下文**的开源协作者、多智能体科研系统研究者与二次开发工程师，用清晰、完整的自然语言系统阐述整座架构的设计动机、运行全景、角色分权与四大工程子系统。  
> **配套权威手册体系**（全部与 `v0.4.3` 100% 对齐）：
> - 四大子系统零前提详述白皮书与全量数据/工具参考手册：[`docs/agent_kb_v0_3/README.md`](./docs/agent_kb_v0_3/README.md)
> - 总纲导航、8 角色窄工具总表与统一门禁规范：[`docs/agent_kb_v0_3/agent_kb_v0_3_00_INDEX_总导航_三层职责分离与里程碑路线.md`](./docs/agent_kb_v0_3/agent_kb_v0_3_00_INDEX_总导航_三层职责分离与里程碑路线.md)
> - 全量数据模型、SQLite DDL、触发器与工具契约参考：[`docs/agent_kb_v0_3/agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md`](./docs/agent_kb_v0_3/agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)
> - 源码模块边界、工程红线与验收命令：[`greatwall-v6up/MODULE_MAP.md`](./greatwall-v6up/MODULE_MAP.md)
> - 学术与工程参考全索引：[`REFERENCES.md`](./REFERENCES.md) · 演进路线图：[`ROADMAP.md`](./ROADMAP.md)

---

## 目录

- [0. 项目定位、核心交互范式与仓库结构](#0-项目定位核心交互范式与仓库结构)
- [1. 问题背景、前沿文献坐标与核心系统矛盾](#1-问题背景前沿文献坐标与核心系统矛盾)
- [2. 系统全景：三阶段生命周期与八角色物理分权](#2-系统全景三阶段生命周期与八角色物理分权)
- [3. 四大核心子系统深度拆解](#3-四大核心子系统深度拆解)
  - [3.1 设施工程（Infrastructure Engineering）](#31-设施工程infrastructure-engineering单写者底座统一门禁哲学总预备队槽位与人机协同)
  - [3.2 仪器科学工程（Instrument Science Engineering）](#32-仪器科学工程instrument-science-engineering面向开放社区插件的三层正交科研工具架构)
  - [3.3 后勤与谱系工程（Logistics & Lineage Engineering）](#33-后勤与谱系工程logistics--lineage-engineering类-github-节点微仓库匀称认知节律与退修纯叶子隔离)
  - [3.4 图书馆与评审工程（Library & Peer-Review Engineering）](#34-图书馆与评审工程library--peer-review-engineering轻索引多专题综述颠倒双盲审与双大区真自由研讨会)
- [4. 核心工程契约与测试验证基准](#4-核心工程契约与测试验证基准)
- [5. 已知技术债与坦诚局限](#5-已知技术债与坦诚局限)

---

## 0. 项目定位、核心交互范式与仓库结构

**GreatWall Agent（长城）** 是一套构建在开源 DeepSeek Harness（DSH）插件体系与 Python / SQLite 单写者状态内核之上的**长周期、多学派并发自主科研多智能体实验基座**。它的设计目标不是针对某一道特定竞赛题或单一数值优化榜单，而是为**纯数学定理证明、形式化验证（如 Lean 4）、构造性反例发现、复杂系统建模、实验科学与跨学科机理探索**提供一套通用、开放、可复现的科研共同体运行制度。

整座系统的 Agent-Computer Interface（ACI）与知识流转建立在三项一以贯之的核心范式之上：

1. **「JSON 严进，Markdown 雅出」（CQRS 读写分离）**：
   - **写入面（Model → System）**：所有向状态内核写入的动作一律走强类型 JSON Tool Schema 落入单写者 SQLite 数据库，结构化字段由 Schema、外键与数据库触发器硬保障零漂移；学术正文（如节点 `README.md`、论文主稿 `paper.md`、专题综述、研讨会发言）则让模型自由撰写自然流畅的学术 Markdown，不做死板的正则八股拷打；
   - **阅读面（System → Model）**：面向大模型的全景只读拉取视图（如学派树图 `pull_lineage(mode="tree")`、图书馆目录索引 `get_library_overview`、总控看板 `chief_read`）均由确定性 Python 代码从数据库实时渲染成高信噪比 Markdown，彻底消灭重复 JSON 键名噪音与转义灾难；
   - **控制与界面面（System → Runtime / UI）**：调度快照与指挥舱前端继续使用强结构化 JSON，确保并发编排与只读可视化稳健可靠。
2. **全院一统「工作区 + 类 Git 两层视图（View + Clone）」**：
   - 无论是单个学派内部的谱系演化树，还是全院共享的中央图书馆，都严格区分**“极轻量、自动同步的目录索引（View）”**与**“按需独立克隆至本地工作区的深度正文与源码（Clone）”**；
   - 探索者、伴随导师（含参会态）与研讨会主席全部配备受控工作区与原生 `read / glob / grep`（主席与参会伴随为零写零终端零 push 只读工作区），彻底告别脱离工作区的纯聊天 MCP 文本搬运妥协；任何新节点交班、新论文录用、新外藏卡片、新科研工具或新专题综述 `push` 入库时，索引目录由代码实时自动更新。
3. **宿主物理门禁与插件业务门禁清晰二分**：
   - 宿主平台的硬物理约束（如 DSH 工具单次返回 `>= 50 KB` 触发 Spill 落盘、单会话上下文窗口上限）由插件读接口的**轻索引、分页与分批精读**机制从代码层静默规避；
   - 插件自身的业务约束统一贯彻**「提示词清晰软引导 + 2.5–3 倍宽松防爆熔断 + 单一配置源」**的弹性缓冲哲学，把模型从无意义的凑字数与撞红线重试中解放出来。

全部可运行源码位于 [`greatwall-v6up/`](./greatwall-v6up/)（严格遵守单文件 `< 900` 行的模块化红线）：

```text
greatwall-v6up/
├── MODULE_MAP.md                              # 源码模块边界、工程红线与验收命令
├── core_python/                               # Python 3.11+ 单写者状态内核与开放工具执行器
│   ├── config.json                            # 统一单一配置源（窗口/水位/弹性缓冲熔断/波次/角色模型覆盖）
│   ├── agents/                                # 8 份任务无关的高品味通用科学宪章
│   ├── prompts/
│   │   ├── meta_reflection_categories.yaml    # 11 维通用外部专家反思题库（S01–S11，含范式忠实度与高风险跃迁）
│   │   └── holiday_prompts.yaml               # 62% 夜科学停码漫游随机启发题库
│   ├── evaluators/                            # 开放科研工具与多适配器隔离执行引擎（python_eval / cli_runner / toolkit_lib / mcp_plugin 契约）
│   ├── mcp_server/
│   │   ├── db/                                # SQLite WAL 单写者数据底座（34 纯净业务表 + 2 只读视图 + 5 防篡改触发器 + 幂等热迁移）
│   │   ├── db_runtime.py & db_schema.py       # 真只读连接、进程级单写者锁与薄门面
│   │   ├── tool_registry.py & tool_specs_*.py # 8 角色窄 MCP 工具单一契约源（CONTRACTS_SCHEMA_VERSION = "0.4.3"）
│   │   ├── greatwall_core_mcp.py              # 快慢双池并发 stdio JSON-RPC 2.0 入口与 $/cancelRequest 真取消
│   │   ├── academic_search_engine.py          # 受控外部学术检索与原文公式段落提取引擎
│   │   ├── works_discriminator_eval.py        # 一次性跨分支判别器对冻结快照直测与自动退役机制
│   │   ├── control_plane/                     # 无环控制面子域（谱系视图 / 工作树装配 / 前沿调度 / 论文胶囊 / 综述视图 / 盲审沙箱 / 研讨会账本与执行器 / 总控操作 / 终稿冻结 / UI 投影）
│   │   └── tools_*.py                         # 8 类角色窄工具实现
│   └── skills/                                # 主控操作规程 (SKILL.md) 与共享领域工具台账
├── dsh_plugin/                                # DSH Cordis 薄编排插件与零依赖只读指挥舱
│   ├── cordis.patch.yml & package.json        # 插件清单（v0.4.3）与 8 套角色 Preset
│   ├── client_src/                            # 零第三方依赖只读前端（三问与信号灯 / 馆藏与综述公报 / 类 GitHub 节点微仓库抽屉）
│   ├── lib/
│   │   ├── contracts.generated.json           # 由 Python 单源注册表自动同步生成的跨层契约快照
│   │   ├── clock_and_turn_gap.js              # 0.37 / 0.62 / 0.85 物理时钟与温和退场四前缀识别
│   │   ├── pair_lifecycle.js                  # 探索者 × 伴随导师单代生命周期驱动（含退修纯叶子轻快收口）
│   │   ├── read_isolated_sandbox.js           # 双向 realpathSync 沙箱守卫与阶段动态只读锁
│   │   ├── orchestrator/                      # Stage 1–3 调度、颠倒双盲审派发与双大区真自由研讨会引擎（含独立 prompts）
│   │   └── runtime/ & sessions/ & host/       # host.lock、普通/预备队/退修三通道槽位、Outbox 消费者、gw_chief 锚点卡
│   └── test/                                  # Node 编排与契约回归测试
└── tests/                                     # Python 架构契约、净室迁移与跨范式黄金回放测试
```

---

## 1. 问题背景、前沿文献坐标与核心系统矛盾

### 1.1 为什么通用多智能体框架撑不起长周期自主科研？

当前大语言模型已具备相当强的局部符号推导与编码能力，但在十小时级、跨学科并发的开放科学研究中，简单的“单会话长跑”或“聊天室式多智能体协作”会稳定地撞上五类结构性失效：

1. **长上下文注意力腐化与局部吸引子内卷**：单一会话累积到数十万 Token 后，注意力被早期局部修补锚定，模型容易在次要常数打磨、局部极值或等价难题归约中反复原地打转，而忘记原始科学目标；
2. **群体多样性坍塌（Diversity Collapse）**：若多个并发智能体在探索初期就彼此看到草稿，或在研讨会上按先后顺序可见发言，先发言者的观点会迅速引发锚定级联与阿谀附和，把昂贵的并发算力坍缩成昂贵的同质重复；
3. **路灯效应、馆藏灌水与过度声称**：模型倾向于挑选“容易写代码、容易出表格”的边角副题来制造推进幻觉，或将有限特例下的观测夸大为普遍定理；如果常规推进与真正改变研究格局的突破混杂入馆，中央知识库很快就会被低信噪比水文淹没；
4. **工具生态封闭与中层工程摩擦反噬科学思考**：若评测引擎被焊死成单一学科的 Python 打分脚本、或系统到处布满严苛死板的字数/文件数红线与低效目录拷贝，智能体的大半算力都会消耗在绕门禁、猜接口和修文书上，根本无法拓展到形式化证明、化学/生物计算或开放社区科学插件；
5. **宏观难以收敛与人类 PI 注意力过载**：缺乏客观停滞与饱和信号、缺乏开放题合法收敛通向终局的机制，以及缺乏低噪音的人机治理界面，会导致首个子题久拖不决，或迫使人类首席科学家沦为人工调度员。

### 1.2 六大前沿研究范式的系统性落位

GreatWall `v0.4.3` 将六条前沿学术与工程脉络有机统一到同一套可运行制度中：

| 前沿研究范式 | 核心实证洞察 | 在 GreatWall `v0.4.3` 中的系统落位 |
| :--- | :--- | :--- |
| **The Station v1/v2**<br>(`arXiv:2511.06309` / `2610.08927`) | 私有血统记忆 0% 开放 vs 公共馆 37% 解锁；微型论文与专题综述；AI 审稿直接对照公开 Archive 文献库；外部专家多维反思；夜科学停顿；「校准而非跟风」 | 本树微仓库 `0%` 全开 vs 外树 `L3/L2` `0%–37%` 温和隔离；独立多篇可按需/会后产出的专题综述；双盲审开放查阅脱敏公共馆藏；`37%` 随机双镜头外部专家反思（`S01–S11`）；`62%` 夜科学漫游；`37%` 后强调 Calibration, Not Herding |
| **ACL 2026 Diversity Collapse & NGT** | 先发言锚定级联与权威阿谀是群体坍塌主因；Nominal Group Technique（NGT）背靠背独立立论可有效保真多样性 | 研讨会第 1 轮 `ROUND_1_OPEN_POSTS` 物理隔离未交齐前他人发言，全员收齐后转入多轮自由交锋与主席点穴追辩 |
| **OpenAI 圈双覆盖猜想 (CDC) 提示词** | 按底层科学思想维护 `Approach Families`；严打等价归约伪完成；卡在定理级缺失引理即标阻塞；对抗性红队严审 | `method_families` 维护不可变立树基因 `mechanism_signature + orthogonal_contrast` 与学派独立性四根承重柱（永久下线易致锚定的 `pinned_axioms`）；单枝卡引理挂 `open_lemma_gaps` 腾槽；双区沙箱红队严审 + `VERIFIED_NARROWED` 精准剥离越界区间 |
| **Google Quantum Swarm**<br>(`arXiv:2611.09822`) | 异步已验证知识库设立「决策改变门槛」；周期性虚拟会议强制点对点质询；未验证构想显式标 `[UNVERIFIED]` | 纯净三书架 + 决策改变试金石（常规有效推进归 `VERIFIED_IN_TREE` 回写本树徽章，不灌水中央馆）；研讨会点对点质询与未测构想硬标注 |
| **Cogentic**<br>(`arXiv:2609.40324`) | 独立 Summarizer 蒸馏指针；对抗性 Verifier 基于共享已证实 Verified Ledger 找硬伤；沉淀反例 Record 并从废稿打捞局部引理 | 伴随导师提炼聚焦寄语与自然散文微仓库 `README.md`；红队在双区沙箱中对照脱敏已证馆藏逐条核验 `claims_to_verify`；`REFUTED` 前强制执行 `propose_salvaged_lemma` 沉船打捞自检 |
| **DeepSeek Super-agent & The Bitter Lesson** | 确定性校验与状态机下沉代码内核，提示词回归纯粹科学品味；物理剥权总控入口 + 人机注意力保护 | 8 份角色宪章彻底剥离特定赛题术语；常驻总控 `gw_chief` 全景只读审码 + 当面直执与 Plan-First 分层纪律；`AUTOPILOT` 物理禁用会议无限挂起 |

### 1.3 非标量科学任务的通用性坚守与五大系统矛盾

GreatWall 严守四条跨学科通用底线：**允许 0 判定器开局**（纯数学推导与开放理论题无需硬造打分脚本）、**正负成果平权入馆**（正向定理 `POS_THEOREM`、构造性反例 `NEG_COUNTEREXAMPLE`、不可能障碍 `BARRIER_PROOF` 同等尊严）、**工具与验收权威彻底解耦**（不把普通研究工具/社区插件强绑成行政门禁）、**多通道合法收敛**（支持完备解决与开放题优雅止盈 `PAUSED_SATURATED` 直通终局交付）。

整套架构围绕五对核心矛盾给出结构性解法：
1. **确定性代码控制 vs. 模型学术自主权**：并发事务、防篡改触发器、沙箱边界、槽位守恒 $\sum_{\text{ACTIVE}} k_i \le M$ 与大文件自愈归集全部交由代码兜底；科学推理、假设提出与同行评议完全归还模型；
2. **高并发扩展 vs. 树内无冲突与极速交班**：学派谱系树（DAG）与实时算力配额解耦；原子预认领 + 独占空白工作台 + 远端不可变微仓库 × 本地独立可写 Clone + 伴随按 `worktree_inventory` 自主 `Push` 锁外单次快照，支撑深代千文件目录秒级交班；
3. **跨树独立深潜 vs. 知识复用与对称交融**：`0%–37%` 仅开放本题目标、可用工具名录与外部经典文献 `[R###]`，保护独立起势；`37%+` 解锁中央图书馆轻索引、在役 `CORE L3` 胶囊与专题综述；跨树合体（`SYNTHESIS`）与树内合流（`INTRA_MERGE`）均以中立空白桌面 + 平等只读供体区起步，且合体树全代不断奶、支持可逆借槽；
4. **严格学术守门 vs. 算力精准投放**：颠倒双盲审先用零沙箱 Stage 1 过滤低价值与换皮重复稿，只把有潜力的稿件送入 Stage 2 独立双区盲沙箱红队验真；同时退修任务（`REVISE_MANUSCRIPT`）限定为独立纯叶子轻快修完重投，绝不污染主线谱系；
5. **科学防伪铁律 vs. 开放工具生态与人机协同工效**：底层防伪触发器与只读沙箱对全院（含 `gw_chief`）一视同仁；同时科研工具层通过多适配器开放接入自造脚本、外部 CLI 与开放社区科学 MCP 插件，并向人类 PI 提供低噪音总控入口与只读指挥舱。

---

## 2. 系统全景：三阶段生命周期与八角色物理分权

### 2.1 三层嵌套架构全景图

```mermaid
flowchart TB
    subgraph H["顶层人机协同平面（全景透明 · Plan-First · 保护人类注意力）"]
        PI["人类首席科学家 (PI)"]
        CHIEF["gw_chief 常驻总控<br/>对话式立项 · 全景只读审码（含外置胶囊/快照）<br/>调树/剪枝/点穴/合体/批公报/复审救济"]
        UI["右侧只读指挥舱<br/>三问信号灯 · 馆藏与专题综述 · 类 GitHub 微仓库抽屉"]
        PI <--> CHIEF & UI
    end

    subgraph BASE["设施工程（单写者底座 × 统一门禁）× 仪器科学工程（开放工具与插件底座）"]
        DB["SQLite WAL 单写者真相源 + Outbox 60s 租约<br/>主线槽 Σk_i ≤ M · 总预备队槽（自由突发科研）· 每树按需 +1 退修短槽<br/>温和退场四前缀 · 孤儿槽位回收 · 统一单一配置源"]
        INST["works_engineer（科研软件与插件工程师 RSE）<br/>多适配器：python_eval / cli_runner / mcp_plugin / toolkit_lib<br/>四维正交：tool_kind × adapter × origin × authority（默认 RESEARCH_TOOL）<br/>不可变实验记录本 [Obs-###] · 一次性 DISCRIMINATOR 直测后自动退役"]
    end

    subgraph MICRO["微观与谱系层（后勤与谱系工程 · 类 GitHub 微仓库 × 匀称节律）"]
        TREE["只追加学派谱系树 (method_families DAG · 独立性四根承重柱 · 无 pinned_axioms)<br/>pull_lineage(tree <10KB 含<=20条OPEN池与夜科学 / readme 零脏列 / filter / checkout 本地 Clone)<br/>统一空白桌面 × 伴随 PRE_SPAWN 按需 Clone × 85% 自主 Push 锁外快照 · 0..2 零凑数弹性池"]
        PAIR["并发探索单元 (独占 worktrees/<node_id>/ · 360k 窗口)<br/>主线/预备队节点：0% → 37%双镜头与漂移体检 → 62%夜科学 → 85% HANDOFF_SEAL<br/>退修任务 (REVISE_MANUSCRIPT)：纯叶子轻快修完重投，绝不派生新前沿与入席会议"]
        TREE <--> PAIR
    end

    subgraph MESO["中观学术准入层（颠倒双盲审 · 真学术双盲语义）"]
        VER["library_verifier 独立两段异会话守门<br/>Stage 1（零沙箱/零终端/<28KB 分页）：Assume-True 价值横评、查重、提炼 1–3 条 claims_to_verify<br/>Stage 2（全新空白双区沙箱）：物理盲掉作者/学派/源树/Stage 1 评分分档，允许只读查脱敏已发表馆藏与工具手册<br/>确定性合流：CORE L3 / VERIFIED_IN_TREE / REVISE 退修纯叶子 / CLOSED_LOW_VALUE / L2 + 沉船打捞"]
    end

    subgraph MACRO["宏观中央图书馆（轻索引 × 多专题综述）× 双大区真自由脉冲研讨会"]
        LIB["中央图书馆（全院统一 View + Clone）<br/>• 极轻实时索引 get_library_overview（三书架 + 工具插件名录 + 专题综述清单）<br/>• 纯净三书架：典藏突破 [L3] (CORE/SUPERSEDED) · 跨树反例 [L2] · 经典外藏 [R###]<br/>• 多篇独立专题综述 [SURVEY-###]（按需 Clone 精读）"]
        CHR["知识测绘与终稿官 (library_chronicler · 断网零写盘)<br/>• 双路径产综述：① 探索/总控按需专题综述 ② 研讨会后跨树汇流综述<br/>• Stage 3 终局汇编与外部不可变冻结导出"]
        CONF["双大区真自由脉冲研讨会 & 《研讨会公报》 (conference_chair · 专属只读工作区)<br/>• 递归 CTE 去重 + 四类代表显式身份 · 置顶 <24KB 零删减三卡首屏 · 全员只读 Clone<br/>• ACADEMIC 学术区 × PORTFOLIO 算力区：前2轮强制→真自由免陪跑不掐双人深辩<br/>• 三段式公报 (11 正交动作清三池) · 收敛硬需人类审批 (PENDING_HUMAN_APPROVAL)"]
    end

    H <--> DB
    PAIR <--> INST
    PAIR -.->|"papers/<slug>/ 自愈胶囊异步送审"| VER
    VER -->|"CORE L3 / Tree-Verified 徽章 / REVISE 纯叶子 / L2"| LIB & TREE
    LIB -.->|"0–37% 温和裁剪外藏与工具 | 37%+ 全馆轻索引、胶囊与专题综述按需 pull"| PAIR
    LIB <--> CHR
    LIB & PAIR ==>|"波次达标 / 冷启动 / 总控强召"| CONF
    CONF ==>|"公报委任状 + 调槽/休耕/剪枝/新树/合体/判别器/悬赏/收敛"| TREE & INST & CHR
```

### 2.2 宏观三阶段生命周期（Stage 1–3）

- **Stage 1（对话式协同立项与冷启动）**：人类 PI 在 `gw_chief` 对话窗敲定 `Parse 0` 契约——持久化每个子题的完整原始目标 `question_goal_md`、可选子题依赖序 `question_order`、预算配置、首批正交种子学派 `seed_families`（主线槽 $M \ge 4$ 时默认预留 1 机动席位），以及**可选的**显式官方基准验收工具（若本题存在客观基准测试；纯数学/开放理论题可完全留空）。随后并行执行：① `works_engineer` 配置初始科研仪器或接入已安装的社区科学插件并交付《工具使用手册》；② `external_surveyor` 经受控学术引擎建立多学派正交外部文献图谱（经典基础界 + $\ge 3$ 条正交现代路线）。确认就绪后自动进入 Stage 2。
- **Stage 2（多学派并发演化、颠倒双盲审、双路径专题综述与四幕 NGT 研讨会）**：各活跃学派树按配额 $k_i$ 原子认领前沿并在独占工作树内按 `0% → 37% → 62% → 85%` 推进；突发高优探索或人类点穴验证可自由动用**总预备队槽位**完整演化；成熟稿件以自愈论文胶囊异步送审，先经零沙箱 Stage 1 过滤再由全新空白会话的 Stage 2 双区沙箱红队验真；需要退修的 `CORE_L3` 候选由本树按需 `+1` 退修短槽以**纯叶子任务**轻快修完直通 Stage 2 重投；每达波次节拍，在**零打断慢分支**的前提下，经递归 CTE 祖先去重召集各独立分支最前线的亲历伴随导师召开四幕 NGT 研讨会，签发三段式《研讨会公报》调整算力格局并触发 `library_chronicler` 撰写/更新专题综述；平时也可按需触发特定主题的专题综述。
- **Stage 3（终局汇编与外部不可变冻结一步终签）**：当全部必答子题达成 `STOPPED_SOLVED`（单篇或组合 `FULL_GOAL`），或已合法进入 `PAUSED_SATURATED` 且拥有 $\ge 1$ 篇当前口径在役 `CORE L3`（或经人类批准部分交付），且在途铲子清零后，断网 `library_chronicler` 仅基于在役 `CORE L3` 胶囊汇编终局五件套并导出至工作区外不可变冻结目录；独立盲审官复跑核验通过、单写者事务核对磁盘 SHA-256 一致后，一步签发 `CLOSED_VERIFIED` 结项。

### 2.3 八角色最小权限物理隔离矩阵

全院严格划分为 **8 个职责正交、物理权限隔离的角色**，每个角色仅能看到并调用完成本职所需的窄 MCP 工具集：

| 角色名 | 归属工程 | 外网 / 原生文件 / 终端物理边界 | 核心职责定位 |
| :--- | :--- | :--- | :--- |
| **`gw_chief`** | 设施工程 | 零外网 · 只读 `read/glob/grep`（含工作区及外置胶囊/快照只读区）· 零写 · 零终端 | 常驻实验室主任与人机总入口：立项协同、全景只读审码与查账、紧急单点当面直执、宽泛决策 Plan-First 先议后行与审批卡呈送 |
| **`works_engineer`** | 仪器科学 | 零外网 · 仅写 `evaluators/` 与 `skills/`（及配置授权的插件适配层）· 受限终端 | 科研软件与插件工程师（RSE）：按需建造科学仪器与共享代码库、接入与封装开放社区科学插件、交付《工具使用手册》、修故障封漏洞、执行一次性跨分支判别对拍与历史 Stage B 重评 |
| **`explorer`** | 后勤与谱系 | 零外网 · 读写本节点独占 Worktree（只读挂区物理保护；37%/62%/85% 动态切只读）· 受限终端 | 一线独立学者：专注数学推演、代码实验、调用开放工具与社区插件、按需查阅馆藏与专题综述、在 37% 反思校准视野、在 62% 夜科学跨界联想、85% 亲笔总结并起草 `papers/<slug>/` 论文胶囊 |
| **`lineage_companion`** | 后勤与谱系 | 零外网 · 只读 `read/glob/grep`（本节点 Worktree）· 零写 · 零终端（**封存参会态动态卸载全部写档案工具，留在原只读工作树开放跨树只读 Clone**） | 苏格拉底导师与知识结晶师：`PRE_SPAWN` 写开局战略寄语与按需预 Clone；`37%` 按随机 2 维外部专家镜头 + 范式漂移体检真 P2P 问诊；`85%` 自主 Push 节点微仓库、`0..2` 零凑数前沿排班与异步送审；封存后凭亲历记忆代表分支出席双大区研讨会 |
| **`external_surveyor`** | 图书馆与评审 | **全院唯一可联网**（仅经白名单学术引擎）· 物理禁读院内一切文件与数据库表 · 零终端 | 对外学术采编员：直连 OpenAlex / arXiv / Crossref / Wikipedia 提取原文定理与公式段落，按**单卡单源零私货**产出外藏 `[R###]`，响应脱敏查新与全文深化 |
| **`library_chronicler`** | 图书馆与评审 | 零外网 · 零写盘 · 零终端 · 只读全馆内藏与 Stage 3 受控冻结导出 | 知识测绘师与终稿官：承接双路径专题综述撰写与迭代（按需专题综述 + 研讨会后跨树汇流综述），客观穿透不同学派术语勾勒共性结构与空白区（零路线指令）；Stage 3 导出不可变终局五件套 |
| **`library_verifier`** | 图书馆与评审 | 零外网 · **Stage 1**：零沙箱、零终端、只读查馆；**Stage 2**：全新空白异会话双区盲沙箱（`submission/` 只读 + `reviewer_scratch/` 受限可写 + 断网终端） | 颠倒双盲审守门人：Stage 1 秉持 Assume-True 与原题因果相关性做价值横评、查重并提炼 1–3 条精确 `claims_to_verify`；Stage 2 在隐去作者/学派/源树与 Stage 1 评分分档的真双盲沙箱中对照脱敏公共馆藏与工具手册做对抗红队验真，由内核确定性合流四出口并强检沉船打捞（`FULL_GOAL` 回归纯学术标签） |
| **`conference_chair`** | 图书馆与评审 | 零外网 · **专属只读工作区 `conference_sandboxes/<conf_id>/` + 原生 `read/glob/grep`** · 零写 · 零终端 · 跨树全院只读 Clone | 双大区脉冲研讨会主持人：审阅置顶 `<24KB` 零删减三卡首屏、专题综述目录与分批看板帖流，按需 Clone 节点源码与馆藏用原生只读工具核真，主持学术区/算力区焦点追辩并秉持 No Domain Prejudice 签发三段式《研讨会公报》11 类正交动作（含收敛硬需人类审批） |

---

## 3. 四大核心子系统深度拆解

### 3.1 设施工程（Infrastructure Engineering）：单写者底座、统一门禁哲学、总预备队槽位与人机协同
> 完整白皮书：[`ARCH_PAPER_01_设施工程`](./docs/agent_kb_v0_3/ARCH_PAPER_01_设施工程_Infrastructure_Engineering.md)

- **双层物理分离与进程级单写者真相源**：上层 Node.js 薄编排插件（`dsh_plugin/`）仅管会话托管、实时水位采样、沙箱拦截与只读 HTTP 投影；下层 Python 确定性内核（`core_python/`）以 SQLite WAL 为唯一状态真源，划分快池（`< 50ms` 真只读查询）与计算池（隔离执行、沙箱装配与 `$/cancelRequest` 实时进程树终止），所有写操作在锁外做完重活后经唯一进程锁 `_SINGLE_WRITER_LOCK` + `BEGIN IMMEDIATE` 毫秒级提交；辅以 `host.lock` 防双开与 `epoch_id` 纪元栅栏。
- **两类门禁清晰二分与单一配置源**：
  - **DSH 宿主物理门禁**（单次工具返回 `>= 50 KB` 触发 Spill、上下文窗口上限、子进程超时）：完全通过接口层的轻量索引、分页切片（`< 28 KB` / `< 36 KB`）与沙箱路径直挂静默避开，绝不把长文或大文件整块塞进单次 JSON 回执；
  - **插件业务门禁**（字数、条数、文件数上限）：全部收口至单一配置源 `core_python/config.json`，统一采用「提示词清晰倡导目标值 + 2.5–3 倍宽松防爆熔断」双层制，超量纯数据文件优雅省略并附清晰位置指引（零哈希折腾），杜绝低价值写错重试。
- **三通道算力调度与温和退场**：严格区分**主线研究槽（$\sum_{\text{ACTIVE}} k_i \le M$，支持 `slot_quota = 0` 可逆休耕）**、**总预备队 / 突发算力槽（Reserve Slot，自由承接人类临时点穴验证某方向、突发高优科研等一等公民探索，不受纯叶子限制）**、以及**按需退修短槽（每活跃树至多 `+1` 席，专供 `REVISE_MANUSCRIPT`）**；一切缩编、休眠、剪枝与归档走统一温和退场四前缀封存释槽，异常重启由 `recover_runtime_slots` 与 60 秒租约 Outbox 自动回收续跑。
- **`gw_chief` 与只读指挥舱**：全景只读审码（覆盖工作区与外置胶囊/快照）+ 树感知动态置顶锚点卡 + 分页只读阅读器 + 九类实体下钻查账；紧急单点当面直执、宽泛战略 Plan-First 先议后行；`AUTOPILOT` 物理禁用会议无限挂起人类。

### 3.2 仪器科学工程（Instrument Science Engineering）：面向开放社区插件的三层正交科研工具架构
> 完整白皮书：[`ARCH_PAPER_02_仪器科学工程`](./docs/agent_kb_v0_3/ARCH_PAPER_02_仪器科学工程_Instrument_Science_Engineering.md)

仪器科学工程彻底摆脱“单一学科 Python 竞赛打分机”的窄假设，建立面向跨学科探索与开放社区科学插件接入的**三层正交架构**：

1. **统一注册表 × 多形态执行适配器（Adapter）**：
   - 所有科学基础设施——无论是仪器科自造工具、人类提供的仿真器，还是从开放社区接入的外部科学插件——均通过统一的 Manifest、版本指纹与《工具使用手册》注册进同一张工具表，并在图书馆轻索引中抬头可见；
   - 原生支持四类适配器：**`python_eval`**（兼容现行 Python 验证/仿真脚本）、**`cli_runner`**（通用命令行与多文件工程目录适配器，直接承接 Lean 4 `lake build`、C++/Rust/Julia、OpenFOAM、RDKit/PyMOL、独立 Conda/uv 环境与容器）、**`mcp_plugin`**（开放社区科学 MCP 插件接入与观测留痕契约）、**`toolkit_lib`**（统一收编共享可导入领域代码库）；
   - 输入泛化为 `ArtifactRef`（单文件、目录、JSON 参数或外部数据库 ID），输出泛化为「结构化摘要 + 可选指标 + 任意产出文件/图表/证明日志路径 + 可选判定结果」，换到任何学科都不炸缸。
2. **四维正交属性，彻底把「验收权威」与「工具类型」剥离**：
   - **`tool_kind`**（功能形态：`ENV` / `ANALYZER` / `VERIFIER` / `TOOLKIT`）× **`adapter_type`** × **`source_origin`**（`WORKS_BUILT` / `COMMUNITY_PLUGIN` / `HUMAN_PROVIDED`）× **`authority_level`**（默认 **`RESEARCH_TOOL`**，自由建造、自由引入、自由使用，**绝不自动变成卡死论文的行政门槛**；唯有在 `Parse 0` 显式登记为官方必过验收标准时才标为 **`BENCHMARK_GATE`**）。
   - 纯数学定理证明或开放机理发现题可以 0 个 `BENCHMARK_GATE` 正常运行，论文是否达成 `FULL_GOAL` 由 Stage 2 红队审稿官结合原题目标与客观实证/证明做真正的科学判断。
3. **仪器科回归科研软件工程师（RSE）与不可变实验记录本**：
   - 仪器科专注三件事：按需造工具、接入封装社区科学插件、维修故障与封堵作弊漏洞（同时拦截非科学文书伪工单）；
   - 按工具形态执行**分级健康自检**（`VERIFIER` 跑正反例回归测试，`ENV / ANALYZER / TOOLKIT / COMMUNITY_PLUGIN` 跑可复现 Smoke Test），不再逼所有领域手捏静态 JSON 校准表；
   - 观测表 `observations` 回归“带完整输入指纹、工具版本指纹、运行环境与产物路径的不可变实验记录本”，一切客观可复现测量皆为一等公民 `[Obs-###]`；同时保留观测瞬间冻结代码快照、四元复合缓存、版本域隔离、Stage B 诚实重评，以及研讨会一次性 `DISCRIMINATOR` 冻结快照直测后自动退役机制。

### 3.3 后勤与谱系工程（Logistics & Lineage Engineering）：类 GitHub 节点微仓库、匀称认知节律与退修纯叶子隔离
> 完整白皮书：[`ARCH_PAPER_03_后勤工程`](./docs/agent_kb_v0_3/ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md)

- **只追加学派树 DAG × 类 GitHub 节点微仓库**：每个节点原生承载一句话 `about_md`、2–4 个具体机制 `topics`（禁填 `'general'`）、自然散文 `readme_md`、关键结论徽章 `headline_summary` 与源码优先排序的 `packages` 清单；`pull_lineage` 提供四模式：`tree`（`< 10 KB` 缩进演化树图）、`readme`（零运维脏列主页）、`filter`（跨分叉机制筛选）、`checkout`（独立拷贝至本地可写 `.greatwall_donors/<nid>/`）。
- **「远端不可变 × 本地全可写」统一空白工作台与伴随自主 Push / Clone**：常规 5 类节点（初代 / 顺延 / 回溯 / 同树内融 / 跨树合体）均从统一空白工作台（仅只读 `inputs/`）起步，由新一代伴随在 `0% PRE_SPAWN` 按需 `checkout` 预备本地可写副本（同时严守学派承诺期守夜纪律）；上一代伴随在 `85% HANDOFF_SEAL` 先审阅内置类 `git status` 分层清单 `worktree_inventory`，自主通过 `curated_packages` 执行锁外单次 `Push` 铸造不可变快照（超 `32 MB / 128 文件` 优雅省略并写 `OMITTED_LARGE_DATA.md`），彻底废除硬链接与本地克隆只读锁。
- **主线与预备队节点的匀称认知节律（`0% → 37% → 62% → 85%`）**：
  - `0%` 注入单子题完整原文与导师战略寄语；`0%–37%` 独立净室深潜（查馆仅露题面、可用工具名录与外藏 `[R###]`，温和裁剪不报错）；
  - `37%` 触发 1–2 轮真 P2P 外部专家双镜头苏格拉底反思（内置 `<4KB` `worktree_inventory` 防盲扫，内核 RNG 从 `S01–S11` 抽 2 维并叠加学派范式忠实度体检，第 2 拍完整透传答辩不截断），完成后解锁全馆轻索引、胶囊与专题综述（秉持「校准而非跟风」）；
  - `62%` 短时切只读进入夜科学（Night Science）停码漫游，登记跨界可证伪假说；恢复写码瞬间轻提按需扫一次 `get_library_overview` 对拍最新综述/异树边界；
  - `85%` 清醒交班（`HANDOFF_SEAL`）：全程采用粗粒度节律相位横幅 + `>=82%` 实时零滞后防空转安全阀 + 只读相位物理豁免时钟看门狗 + 遗嘱增量提取；探索者提交四栏强类型科研遗嘱（区分 Top-1 主杠杆与降级技术债），伴随导师按 `worktree_inventory`（`<4KB` 预算折叠）自主 `Push` 微仓库，按四档 `priority` 标尺（`1–100`）填报 **`0..2` 零凑数前沿**（弹性池 `max(12, slot_quota*6)`），单树挖空仅降槽休耕 `slot_quota=0`（归档权严守归研讨会/人类；若全子题活跃树全部休耕且在途审稿与退修短槽均已落定，内核自动按正常节拍拉起研讨会）。
- **盲审退修任务（`REVISE_MANUSCRIPT`）纯叶子隔离**：
  - **纯叶子限制仅绑定在 `REVISE_MANUSCRIPT` 任务语义上，绝不限制总预备队槽位（Python 与 Node 双端独立记账，绝不挤占主线位且缩编豁免）**。
  - 退修任务自动恢复送审冻结快照与含完整 `reviewer_comment_md` 的 `REVISION_TASK.md`（寄语附学派委任状摘录），**跳过 `PRE_SPAWN` 与 `37%/62%` 强刷循环**，封死“派生新主线前沿 / 写入悬赏 / 入席研讨会”三条暗道；修完由极简收尾伴随核对重投直通 Stage 2 增量 Diff 核验并自然封存；若遇宿主被动中断允许原路续修 1 次，若探索者确认无法修复则优雅收口沉淀 `L2(UNRESOLVED_OBJECTION)`。

### 3.4 图书馆与评审工程（Library & Peer-Review Engineering）：轻索引多专题综述、颠倒双盲审与双大区真自由研讨会
> 完整白皮书：[`ARCH_PAPER_04_图书馆工程`](./docs/agent_kb_v0_3/ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md)

- **类 GitHub 轻索引 × 纯净三书架 × 双路径多篇专题综述**：
  - **`get_library_overview` 彻底回归纯自动轻索引**：实时渲染题面原文、可用科研仪器与社区插件名录、三书架紧凑目录（在役 `CORE L3`、`L2` 反例、`[R###]` 外藏、`OPEN` 承重悬赏）以及**当前已发布的专题综述清单（仅列 `SURVEY-###` 标题、专题范围、关联波次与一句话摘要）**——随每次 `push` 自动同步，永不膨胀、永不塞爆首屏；
  - **多篇独立专题综述（`SURVEY-###`）双路径产出**：一个子题下可同时存在多篇针对不同专题或阶段的独立综述，不互相覆盖，通过两条路径产生：① **按需专题综述**（探索者/伴随/主席/总控按具体科学子领域或条目积累按需触发）；② **研讨会后汇流综述**（每波研讨会结案后，围绕跨树交锋、隐性同构与空白矩阵撰写或更新对应专题综述）。研究者按需调 `get_library_entry("SURVEY-###")` 精读；
  - **纯净三书架与自愈胶囊**：`[L3]` 只留 `CORE / SUPERSEDED`（同路线超越原子折叠）；`[L2]` 专收跨树反例与未解硬伤；`[R###]` 由唯一联网角色 `external_surveyor` 单卡单源维护；论文胶囊实行 `10 MB / 64 文件` 自愈打包，超量/超大纯数据文件自动优雅省略并生成清晰路径指引（`OMITTED_LARGE_DATA.md`），本地可写 Clone 仅返 `< 1.5 KB` 文件树与章节大纲。
- **颠倒双盲审（回归真正学术双盲审语义）**：
  - **Stage 1（编辑部价值横评，零沙箱、零终端、`< 28 KB` 分页）**：精准区分 `Assume-True` 技术假设（不无沙箱盲猜代码错）与编辑部科学价值把关（首屏内置 `peer_surveys`，果断 Desk Reject 自我套娃审计、换词复述已知/综述既定事实、边角微调与脱离原题的元工程副题，$S \le 4$ 硬阻断入 `CORE L3`，拆除 `TREE_VERIFIED` 免拒回收站属性；`REJECT_DUPLICATE` 支持撞车在役 `L3` 或 `L2`），对有实质增量稿件锁定 `(candidate_tier, N, S)` 并提炼 **1–3 条精确可证伪的 `claims_to_verify`** 送入 Stage 2；
  - **Stage 2（全新空白异会话真双盲红队沙箱验真）**：物理剥离**作者节点/学派血统、未发表源工作树 `worktrees/`，以及 Stage 1 的 `N/S` 分数与 `candidate_tier`**，彻底隔绝身份偏见与先验锚定；同时**开放只读查阅脱敏后的已发表中央馆藏（`CORE L3 / L2 / R###`）与工具手册（`INST:<id>`）**，使红队能够真正核查稿件对前置定理的引用是否越界滥用；在双区沙箱（`submission/` 只读 + `reviewer_scratch/` 可写，附自动生成的 `INCREMENTAL_DIFF.md`）内独立复算找反例，签发四态实证裁决（`VERIFIED_FULL / VERIFIED_NARROWED / NEEDS_CRITICAL_FIX / REFUTED`），`REFUTED` 前强制执行沉船引理打捞自检（`propose_salvaged_lemma`）；
  - **确定性合流矩阵**：内核原子合流 Stage 1 价值锁盘与 Stage 2 红队裁决，分流至 `CORE L3`（重置路灯计数）、`VERIFIED_IN_TREE`（原子回写 `[✅ Tree-Verified]` 徽章不灌水中央馆）、`REVISE`（`CORE_L3` 候选交本树退修纯叶子短槽，满 2 次退修终结入 `L2`；`TREE_VERIFIED` 缺陷稿轻结案 `CLOSED_LOW_VALUE` 不耗杂务算力）、或 `REFUTED`（沉淀 `L2` 反例架）。
- **双大区真自由脉冲研讨会与《研讨会公报》**：
  - 经波次节拍触发、全树自然挖空休耕直接触发或总控强召，零打断慢分支，通过递归 CTE 祖先去重召集四类显式身份的合法前线伴随（主线攻关 / 跨树合体 / 人类总预备队 / 慢分支代父出征），与拥有专属只读工作区 `conference_sandboxes/<conf_id>/` 的主席共用原生 `read/glob/grep` + `pull_lineage / get_library_entry` 本地 Clone；
  - 同一连续记忆会话跑通 **`ACADEMIC`（学术区：真假/反路灯/夜科学&好 open 鉴宝）→ `PORTFOLIO`（算力区：宏观远征 + 三池清算）** 两大区：每区前 2 轮强制全员开麦禁止早收，第 3 轮起进入免陪跑 + 反驳重新唤醒的真自由讨论（**绝不机械掐断双人深度激辩**，仅设 10 轮/78% 宽松物理兜底）；随后主席签发三段式《研讨会公报》（**11 类正交动作**含 `MANAGE_FRONTIER_POOL` 与 `RESOLVE_HOLIDAY_BETS`、`PRUNE_BRANCH_TIP` 零株连、5 道 Pre-flight 含「有槽必有单」守恒；**凡含 `CONVERGE_SUBPROBLEM` 哪怕处于 `AUTOPILOT` 一律强制挂起 `PENDING_HUMAN_APPROVAL` 待人类 PI 拍板**），核准落地后当场点火空槽并触发会后专题综述。

---

## 4. 核心工程契约与测试验证基准

- **跨层契约单一真源**：[`core_python/mcp_server/tool_registry.py`](./greatwall-v6up/core_python/mcp_server/tool_registry.py) 是全部 **8 角色窄 MCP 工具** 的唯一权威 Schema 定义，自动同步生成 [`contracts.generated.json`](./greatwall-v6up/dsh_plugin/lib/contracts.generated.json)，启动时强制跨语言版本握手；
- **净室 SQLite WAL 底座**：支持从历史旧库全自动幂等无损热迁移至 `v0.4.3`（涵盖双路径多篇专题综述表 `library_surveys`、开放科研工具正交元数据列、以及颠倒双盲审状态机与防篡改触发器），迁移完毕强制通过 `PRAGMA foreign_key_check` 与 `PRAGMA integrity_check`；
- **现代架构契约守卫**：以 `test_architecture_contracts.py`（含全仓单文件 `< 900` 行红线与跨层工具同步校验）、`npm run doctor`（宿主与插件健康自检）及真实多范式 CLI/内核端到端探针为核心验收基准。

---

## 5. 已知技术债与坦诚局限

1. **受控跨领域等预算对照实验待开展**：多学派并发制度在固定 Token 预算下相对单智能体基线的净产出增益，仍需在纯数学定理证明、算法/建模优化与开放机理发现三类真实课题上做严谨消融实验；
2. **应用层软沙箱向内核级容器演进**：当前隔离沙箱依赖路径规范化（`fs.realpathSync`）与命令解析守卫，对恶意逃逸属于应用层防线；长期演进目标是将 `cli_runner` 与探索沙箱接入 Docker / WSL2 / MicroVM + cgroups 级硬资源与网络命名空间隔离；
3. **超大规模并发（64+ 活跃铲子）的分层研讨会**：当前中小并发（2–12 路）下独立最前线代表制保真度最优；未来扩展至单子题数十把并发铲子时，需引入树内分层预摘要；
4. **基座推理天花板**：再严密的科研共同体制度也只能消除群体坍塌、路灯刷分、馆藏灌水、过度声称与工程摩擦，真正划时代的科学跃迁依然受制于底层模型的原创推理能力与人类首席科学家的关键点拨。
