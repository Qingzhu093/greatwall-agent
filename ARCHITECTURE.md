# GreatWall Agent (`v0.3.4`) 系统架构说明

> **版本与状态声明**：本架构说明对应 **`v0.3.4`** 架构定稿（**Apache 2.0 + DCO**）。`v0.3.4` 以第一性原理消除状态机债务、查询泥石流、算力死锁与激励扭曲，共落地 CHG-01 ~ CHG-08 八项顶层改动。  
> **文档定位**：本文面向开源协作者、多智能体科研系统研究者与二次改造开发者，从第一性原理出发，系统阐述 GreatWall Agent 的问题背景、六大前沿文献坐标、核心设计原则、8 角色物理分权体系、四大正交子系统工作机理、深度人机协同工效、精确工程契约以及当前坦诚局限。  
> **配套阅读**：
> - 四大子系统独立架构论文与精确 SQLite DDL：[`docs/agent_kb_v0_3/`](./docs/agent_kb_v0_3/README.md)
> - 源码模块边界与验收命令：[`greatwall-v6up/MODULE_MAP.md`](./greatwall-v6up/MODULE_MAP.md)
> - 学术与工程参考全索引：[`REFERENCES.md`](./REFERENCES.md) · 后续演进计划：[`ROADMAP.md`](./ROADMAP.md)

---

## 目录

- [0. 项目定位与代码结构](#0-项目定位与代码结构)
- [1. 问题背景、前沿文献坐标与核心系统矛盾](#1-问题背景前沿文献坐标与核心系统矛盾)
  - [1.1 为什么通用多智能体框架撑不起长程自主科研？](#11-为什么通用多智能体框架撑不起长程自主科研)
  - [1.2 六大前沿科研智能体范式在本架构中的精准落位](#12-六大前沿科研智能体范式在本架构中的精准落位)
  - [1.3 非标量科学任务的挑战与通用性坚守](#13-非标量科学任务的挑战与通用性坚守)
  - [1.4 三大设计原则与五大系统矛盾](#14-三大设计原则与五大系统矛盾)
  - [1.5 开源初心（Apache 2.0 + DCO）](#15-开源初心apache-20--dco)
- [2. 系统全景：三阶段生命周期与八角色物理分权](#2-系统全景三阶段生命周期与八角色物理分权)
  - [2.1 三层嵌套架构全景图](#21-三层嵌套架构全景图)
  - [2.2 宏观三阶段生命周期（Stage 1–3）](#22-宏观三阶段生命周期stage-13)
  - [2.3 八角色最小权限隔离矩阵](#23-八角色最小权限隔离矩阵)
- [3. 四大核心子系统深度拆解](#3-四大核心子系统深度拆解)
  - [3.1 设施工程（Infrastructure Engineering）：运行底座、`gw_chief` 全景扩权与人机工效](#31-设施工程infrastructure-engineering运行底座gw_chief-全景扩权与人机工效)
  - [3.2 仪器科学工程（Instrument Science Engineering）：隔离测量、手册门禁与判别器直测](#32-仪器科学工程instrument-science-engineering隔离测量手册门禁与判别器直测)
  - [3.3 后勤与谱系工程（Logistics & Lineage Engineering）：多游标学派树、休耕让槽与三层 Pull](#33-后勤与谱系工程logistics--lineage-engineering多游标学派树休耕让槽与三层-pull)
  - [3.4 图书馆与评审工程（Library & Peer-Review Engineering）：三层馆藏、单一严审与《研讨会公报》](#34-图书馆与评审工程library--peer-review-engineering三层馆藏单一严审与研讨会公报)
- [4. 核心工程契约概览](#4-核心工程契约概览)
- [5. 已知技术债与当前坦诚局限](#5-已知技术债与当前坦诚局限)

---

## 0. 项目定位与代码结构

**GreatWall Agent（长城）** 是一套构建在开源 DeepSeek Harness（DSH）插件体系与 Python / SQLite 单写者状态内核之上的**长周期、多学派并发自主科研多智能体实验基座**。它的目标不是为某一道特定题目硬编码死板流水线，而是将前沿自主科研系统的关键方法论——**只追加不可变学派谱系树与弹性并发槽位解耦（严守唯一无债守恒律 $\sum_{\text{ACTIVE}} k_i \le M$，并以可逆休耕 `SET_TREE_SLOTS(k_i=0)` 替代不可逆误杀）、两层记忆与非对称防趋同隔离、全院统一三层渐进 Pull 协议（L0 骨架 $\to$ L1 过滤漫游 $\to$ L2 单点精读）与 8 角色专属视图矩阵、有界短会话接力、结构化元反思与夜科学停顿、可演化隔离实验仪器与《仪器使用手册》强制交付门禁、判别器对冻结快照直测、双区空白沙箱单一纯粹严审（自动挂载母本与精确 Diff）、`CORE/ADDENDUM/SUPERSEDED` 三层馆藏与 `CAPSULE_API.md` 胶囊契约、受控学术引擎驱动的外藏多流派建卡、Pull 驱动跨树融合（`.greatwall_donors/DONOR_INDEX.md`）、由去中心化碰撞与《研讨会公报》极简三卡驱动的宏观树治理与四通道收敛，以及由全景常驻总控 `gw_chief` 驱动的高信噪比人机协同与 `AUTOPILOT` 档位硬契约**——整合成一座透明、稳健、可拆改的开放基座。

全部可运行源码位于 [`greatwall-v6up/`](./greatwall-v6up/)：

```text
greatwall-v6up/
├── MODULE_MAP.md                          # 模块边界、工程红线与验收命令
├── core_python/                           # Python 3.11+ 单写者状态内核与隔离评测执行器
│   ├── config.json                        # 有效窗口、保护期、研讨会追辩上限与配额默认参数
│   ├── agents/                            # 8 类核心角色的系统提示词模板
│   ├── prompts/
│   │   ├── meta_reflection_categories.yaml # 11 类结构化元反思诊断目录（C01–C11，含 Research Taste）
│   │   └── holiday_prompts.yaml           # 52% 暂停编程反思随机启发题库
│   ├── evaluators/
│   │   ├── base_instrument.py             # 仪器标准取数 get_public_input() 与四态返回体校验
│   │   └── isolated_runner.py             # 跨进程可取消隔离执行、复合缓存、观测瞬间快照与校准回归
│   ├── mcp_server/
│   │   ├── db/                            # 模块化数据底座（核心物理表 + 2 FTS5 + 2 视图 + 4 防篡改触发器 + 1 纪元触发器 + schema_v034 无损热迁移）
│   │   ├── db_runtime.py & db_schema.py   # 真只读连接、进程级单写者锁与薄门面
│   │   ├── tool_registry.py               # 8 角色 × 45 内核窄 MCP 工具单一权威注册表（Schema v0.3.4）
│   │   ├── greatwall_core_mcp.py          # 双池并发 stdio JSON-RPC 2.0 入口与 $/cancelRequest 取消
│   │   ├── academic_search_engine.py      # query_academic_sources 受控学术检索与全文公式提取引擎
│   │   ├── works_discriminator_eval.py    # 判别器对冻结快照直测引擎（零伪探索节点、零谱系污染）
│   │   ├── control_plane/                 # 控制面子域（paper_capsule / blind_sandbox / wave_engine / wave_verdict_actions / operator_ops / delivery_freeze / tree_worktree_prep / workspace_sync 等）
│   │   └── tools_*.py                     # 8 类角色窄工具实现、多游标谱系树演化内核与三层 Pull 视图
│   └── skills/                            # 主控操作手册 (SKILL.md) 与共享探针台账 SKILL_LEDGER.json
├── dsh_plugin/                            # DSH (>= 0.2.2-rc.5) Cordis 插件与只读前端工作台
│   ├── cordis.patch.yml & package.json    # 插件清单与单源角色 Preset 注册
│   ├── client_src/                        # 零第三方依赖前端源码（树森林、论文胶囊浏览器、公报与运行大盘）
│   ├── lib/
│   │   ├── contracts.generated.json       # 由 Python 注册表自动生成的跨层契约快照
│   │   ├── runtime/                       # host.lock、并发槽位分配、瞬态重试与 Outbox 消费者
│   │   ├── sessions/                      # 人类接管让权、常驻总控 (gw_chief) 树感知锚点卡与 Executive Diff 审批卡
│   │   ├── orchestrator/                  # 三阶段派发与脉冲研讨会驱动 (wave_conference_runner.js)
│   │   ├── pair_lifecycle.js              # 单代探索者 × 伴随助手 0%→37%→52%→70% 生命周期编排与双亲供体索引
│   │   └── read_isolated_sandbox.js       # 双向沙箱守卫（papers/ 放行、馆藏挂载只读、双区盲审、gw_chief 外置胶囊只读放行）
│   └── test/                              # Node 插件与跨进程联调回归测试
└── tests/                                 # Python 状态机、多游标树、论文胶囊、双区盲审与公报收敛测试
```

---

## 1. 问题背景、前沿文献坐标与核心系统矛盾

### 1.1 为什么通用多智能体框架撑不起长程自主科研？

当前基座模型拥有强大的局部符号推演与编程带宽，但其学术品味（Research Taste）与长程自我纠偏能力依然薄弱。一旦进入十小时级、多路线并发的科学探索，通用编排框架会集中暴露出五类典型失效模式：

1. **长上下文退化与路径惯性**：单会话膨胀至数十万 Token 后，注意力被早期报错与局部修补锚定，难以跳出既有框架重新审视问题；
2. **双形态群体趋同坍塌（Diversity Collapse）**：
   - 在**有明确预期目标**的课题中，早期暴露领先方案会诱导所有分支迅速扑向同一个“看似巧妙但存在结构天花板或循环等价归约”的局部吸引子；
   - 在**开放探索**课题中，全员共读同一份主观撰写的全局在研综述，会引发群体共振式的跟风；
3. **路灯效应（Streetlight Effect）与过度声称（Overclaiming）**：模型天然倾向挑选容易写代码、容易出漂亮图表的边角问题（如零测度退化修补、无机制微调、为已死路线反复补写否定格式证明），或将特例结论夸大为通解；
4. **工程故障与科学证伪混淆**：评测脚本损坏、代码语法报错与科学假说被反例推翻混为一谈，导致好路线被误杀或用报错垃圾污染公共知识库；
5. **宏观无法收敛与人机控制失衡**：缺乏完成判据硬对账、边际收益饱和信号与硬槽位机会成本时，系统会不断衍生子问题导致首题永不收敛；而若总控角色对新资产失明或权限被死板卡死，人类研究者又无法顺畅拨正航向。

### 1.2 六大前沿科研智能体范式在本架构中的精准落位

GreatWall 拒绝概念堆砌，每一项核心机制均源自近年工业界与学术界的实证研究并相互咬合（完整文献索引见 [`REFERENCES.md`](./REFERENCES.md)）：

| 前沿研究范式 | 核心实证洞察 | 在 GreatWall `v0.3.4` 中的精准工程落位 |
| :--- | :--- | :--- |
| **The Station v1/v2**<br>(`arXiv:2608.23691`, `2610.08927`) | 本血统私有笔记 Tick 0 开放 vs 公共馆后期解锁；微型学术论文库 + 按需 `Archive Surveyor`；三维同行评审 `[R, N, S]`；11 类元反思与 Holiday 停码思考；开放发现防路灯 | 本树两层记忆 `0%` 全开 vs 外树正向 `L3` `0–37%` 物理上锁；`library_capsules/` 论文胶囊与 `CAPSULE_API.md` 积木契约；`library_chronicler` 只读《子题知识导览图》与按需专题综述；`37%` 双拍真实苏格拉底 P2P 问诊 + `52%` 夜科学绿洲；三维盲审与 `MARGINAL_NOTE` 沉底 |
| **OpenAI 圈双覆盖猜想 (CDC) 提示词** | 早期隐藏受青睐路线保独立；按数学思想而非字面维护 `Approach Families`；严打等价强度归约伪完成；卡定理级缺失引理即标阻塞；7 类陷阱对抗性红队严审 | `method_families` 学派树隔离与弹性槽位分配；单树杈卡引理挂 `open_lemma_gaps` 腾出铲子；盲审 Stage 1 红队实测与 `PARTIAL_PASS -> ACCEPT_NARROWED` 降级收编 |
| **Google Quantum Swarm**<br>(`arXiv:2611.09822`) | 异步已验证资产库 Wiki（实质改进或精简门槛 + 附证据死胡同笔记）+ 周期性虚拟会议 Conference（强制点对点直接回复质询，未验证构想零权重） | `L3` 确证胶囊库 + `AVOIDANCE_RADAR` 避坑雷达；波次脉冲研讨会各活跃前沿末端去中心化挂帖与点对点跟帖交锋，未验真构想硬标 `[UNVERIFIED]` |
| **OpenAI `distributed_agent`**<br>(`Sun2026` GPT-Rosalind) | 报告正文 + 强绑定实测 `Evidence ID` 的结构化附录（Fail-Closed 校验）；运行时代码强制隔离先验摘要防诱导；确定性宿主预诊断盘点 | 微型论文包强制分离 `paper.md` 正文、`appendix/` 代码与 `supporting/` 佐证数据；`get_living_survey` 与 `query_library_catalog` 升级为纯 SQL 确定性状态盘与 L1 目录，根除主观综述幻觉与造题 |
| **Cogentic**<br>(`arXiv:2609.40324`) | 独立 Summarizer 按需编简报给路径不硬塞全文；对抗性审稿默认每步皆错；`Record`（失败尝试与具体异议）+ `Verified Ledger`（Auditor 沉船局部真引理独立重验） | `lineage_companion` 掌握上下文组装主权，按 `parent_node_id` 蒸馏看板并按需 L1/L2 Pull；`L2_FAILURE_RECORD` 专收实锤反例与超限未决异议；`Auditor` 沉船打捞带快照交异会话盲审入 `L3` |
| **Stateless Language Agents (SLA)** & **DSH Super-agent** | **有状态外部搜索 × 无状态短会话**；**物理剥权的主控入口 + 置顶真源卡 + 人机注意力保护** | SQLite WAL 单写者真相库 + 只追加不可变节点快照树 + `360k` 短会话接力；全景只读且具主任级当面调度权的常驻总控 `gw_chief`（先议后行 + `AUTOPILOT` 物理禁用 `PAUSE_FOR_HUMAN`） |

### 1.3 非标量科学任务的挑战与通用性坚守

大量真实科研课题——如纯解析定理证明、构造性反例、多目标 Pareto 物理仿真或无预设打分器的机理探索——根本不存在单一标量目标函数。为此，GreatWall 在架构底层严守四条通用性底线：
1. **允许 0 判定器开局与多维非标量观测**：立项契约不强制要求打分器；仪器返回任意维度的 `tracks` 字典并支持 `OK + UNDECIDED`；
2. **四类科研载体与正负发现平权入馆**：数值/仿真代码、形式化证明（如 Lean 4）、构造性反例与自包含解析推导同等准入；严格反例（`NEG_COUNTEREXAMPLE`）与结构阻碍证明（`BARRIER_PROOF`）与正向定理同享 `L3` 一等公民地位；
3. **废除伪自动化标量与正则审稿硬编码**：不在内核强套一刀切的“`≥5%` 标量提升”“`novelty<=3` 强改重复退稿”或“正则抠 `20%` 精简”，内核只焊死客观真伪与防越界红线，将学术价值定档交还解盲后的同行评审；
4. **四通道收敛与人机解锁双保障**：支持单篇通关、多篇互补局部引理组合完备终核（`CONVERGE_FULL_COMPOSITE`）、开放题连续无实质核心增量的边际收益饱和止盈（`CONVERGE_SATURATED`）与波次上限兜底，并允许人类 PI 通过 `gw_chief` 随时提前解锁后续子题或手动点名发起组合终核。

### 1.4 三大设计原则与五大系统矛盾

系统始终遵循 **① 第一性原理**、**② 钱学森《工程控制论》系统边界律（稳健性优先于防御性）** 与 **③ 清晰自然语言表达原则（拒绝自造黑话与电报式字数截断）**，正面化解五大系统矛盾：

1. **确定性控制 vs. 模型自主权**：单写者事务、防篡改触发器、双向沙箱、盲审 Stage 1 锁盘、原子预认领与**全院唯一无债主线守恒律 $\sum_{\text{ACTIVE}} k_i \le M$** 由确定性代码严格执行；具体科学推导、树内演化意图、同行评审与跨树论辩完整交还模型自主发挥。
2. **可扩展高并发 vs. 树内无冲突治理**：**将「学派谱系树（Append-Only DAG 知识容器）」与「并发铲子配额 $k_i$（Active Cursors）」彻底解耦**——通过“单写者原子预认领 + 每节点独立检出 Worktree + 按 `parent_node_id` 精确寻址看板 + 只追加不覆写 + 祖先证伪实时便签 + 单树杈级挂起/收兵粒度”消除树内并发矛盾；并**彻底解耦可逆休耕 `SET_TREE_SLOTS(k_i=0)` 与永久归档 `ARCHIVE_FAMILY`**——休耕保留全部历史资产与 `L3` 免死资格、随时可调回 $\ge 1$，账本任何时刻 100% 闭合，零借贷、零到期爆炸。
3. **跨树隔离（防趋同） vs. 树内贯通与合体嫁接**：本树两层记忆从 `0%` 起全通；严格切分**伴随日常态与封存参会态**——纯血日常未过 `37%` 硬锁外树正向 `L3`；跨树合体新树初代（`gen==1`）探索者与伴随同步归入 `TIER_2_SYN`，经 `.greatwall_donors/DONOR_INDEX.md` 供体目录按需 Pull 双亲祖先链、未入胶囊底座模块与 `L3` 胶囊完成嫁接，`37%` 后全面开放全馆检索与只读挂载。**全院统一三层渐进 Pull（L0 骨架 $\le 4\text{ KB}$ $\to$ L1 过滤与 1-hop 漫游 $\to$ L2 单点精读）并按 8 角色认知边界严格分治**，物理根除全表 JSON 倾倒。
4. **防路灯效应 vs. 保护开放探索品味**：废除常驻手写四栏大综述；三维盲审保护深层机理与结构障碍突破，仅将零测度边角修补沉底为 `MARGINAL_NOTE`（不刷基线、不计实质波次增量）；**研讨会账本化繁为简为「三张纯客观事实卡」（各树波次演进轨迹 / 未兑现高潜种子池 / 折叠式结题成熟度摘要），用相对比较自然反路灯，零人造打分公式**；`gw_chief` 用定点剪枝与槽位重分配夺回算力。
5. **科研防伪铁律 vs. 主任级人机协同工效**：将防造假红线焊死在触发器与沙箱层（绝不绕过盲审直写 `L3`），同时向 `gw_chief` 全面放开外置胶囊/快照只读视野与立项、调树、点穴、带补丁批公报、解锁子题及独立复审权限，配合树感知置顶卡与 `Executive Diff` 卡片保护人类注意力；**`AUTOPILOT` 档位下 Pre-flight 门禁物理禁用 `PAUSE_FOR_HUMAN`**，任何口径疑问统一记入公报 `human_review_notes_md` 留待人类醒来 O(1) 前向纠偏。

### 1.5 开源初心（Apache 2.0 + DCO）

作为一名数学系背景的发起者，把前沿多智能体科研思路真正做成一座开放、透明、可运行、可拆改的实验基座，是一件值得持续打磨的事——不愿看它停在本地硬盘里沉寂（*“章台柳，章台柳，昔日青青今在否？”*），更希望哪怕能帮到一位素未谋面的研究者或开发者（*“假如我能使一颗心免于哀伤，那我便不虚此生。”*）。本项目以 **Apache 2.0 + DCO** 完全开源，如实公开全部架构设计、源码与演进思考。

---

## 2. 系统全景：三阶段生命周期与八角色物理分权

### 2.1 三层嵌套架构全景图

```mermaid
flowchart TB
    subgraph H["顶层人机协同平面（全景透明 · 当面直执 · 先议后行 · 保护人类注意力）"]
        PI["人类首席科学家 (PI)"]
        CHIEF["gw_chief 常驻总控<br/>对话式协同立项 · 审阅工作区与外置胶囊/快照 · 调树与前沿点穴<br/>带补丁批复公报 · 解锁子题/独立复审<br/>（方向/槽位/群发/改题/议程类宽泛指令先议后行）"]
        UI["DSH 树森林 · 论文胶囊 · 公报只读工作台"]
        PI <--> CHIEF & UI
    end

    subgraph BASE["设施工程 (单写者底座) × 仪器科学工程 (客观测量标尺)"]
        DB["SQLite WAL 单写者真相库 + Outbox 副作用队列 + 4 防篡改硬触发器<br/>唯一无债守恒律 Σk_i ≤ M · 可逆休耕 SET_TREE_SLOTS(k_i=0)<br/>温和缩编 DRAIN_AFTER_HANDOFF"]
        INST["works_engineer + 三档四态物理隔离评测台 + 观测瞬间代码快照<br/>《仪器使用手册》强制交付门禁（purpose_one_liner / usage_manual_md）<br/>判别器对冻结快照直测"]
    end

    subgraph MICRO["微观与树内自治层 L1（后勤与谱系工程 · 学派树 DAG × 可调 k_i 把并发铲子）"]
        TREE["只追加学派谱系树 (method_families DAG)<br/>• L0 骨架视图（≤4 KB）+ 自适应二层禁区索引（≤8 条平铺 / 超过 8 条折叠为簇目录）<br/>• 本树前沿池 Top-K=5 有界滚动窗口（顺延 / 回溯分叉 / 0% 树内融合 / 修退修稿 / 总控点穴）"]
        PAIR["并发探索单元 (独立 worktrees/<node_id>/ · 360k 窗口)<br/>explorer (0→37→52→70%) ◄──► lineage_companion<br/>上下文组装主权 · 37% 真 P2P 问诊<br/>合体初代另附 .greatwall_donors/DONOR_INDEX.md"]
        TREE <--> PAIR
    end

    subgraph MESO["中观学术准入层（双区空白沙箱单一纯粹严审 · 宿主强绑定 review_id）"]
        VER["library_verifier 独立空白沙箱法庭<br/>只读 submission/（含母本已审快照与精确 Diff、脱敏引用前提、只读公开仪器与手册）<br/>+ 可写 reviewer_scratch/<br/>Stage 1 锁 Rigor → Stage 2 强绑定查全馆显式定档<br/>（CORE/ADDENDUM + delivery_notes_md 非阻塞剥离）"]
    end

    subgraph MACRO["宏观馆藏与治理层（三层馆藏 × 只读导览 × 脉冲研讨会《公报》极简三卡）"]
        LIB["中央图书馆原子资产<br/>• 三层馆藏：CORE 主干置顶 / ADDENDUM 附页折叠计数 / SUPERSEDED 逻辑退场<br/>• L3 微型论文胶囊（含 CAPSULE_API.md）+ L2 实锤证伪 → AVOIDANCE_RADAR 避坑雷达<br/>• [R###] 外藏卡（external_surveyor + query_academic_sources 学术引擎）<br/>• get_living_survey / query_library_catalog：纯 SQL 确定性 L0/L1 目录（零幻觉）"]
        CHR["纯只读《子题知识导览图》& 终稿官 (library_chronicler · 退出研讨会中场)<br/>• 日常：客观聚类与空白区地图（零账本修改权、严禁路线指令、不对 0–37% 开放）<br/>• Stage 3：基于 CORE L3 汇编不可变终局交付包（统一消化 delivery_notes_md）"]
        CONF["波次脉冲研讨会 & 《研讨会公报 (Wave Communiqué)》 (conference_chair · 免 node_id 查全馆)<br/>• 开会期暂停本子题新派发保账本稳定；各活跃树最前线已封存末端全量出席<br/>• 上半场：查外树卷 → 自由挂帖 → 自由跟帖 → 主席巡检动态点名追辩 (≤3 轮)<br/>• 下半场：极简三卡账本 + 机制名实核查 → 签发《公报》（四通道对账 / 开拓 / 融合 / 反路灯 / 重分 k_i）<br/>• AUTOPILOT 下物理禁用 PAUSE_FOR_HUMAN"]
    end

    H <--> DB
    PAIR <--> INST
    PAIR -.->|"papers/<slug>/ 异步送盲审"| VER
    VER -->|"固化胶囊（CORE/ADDENDUM/SUPERSEDED）/ 唤醒待引理树杈 / 退修信挂回本树"| LIB
    LIB -.->|"0% 放行避坑雷达(合体gen1放行双亲) | 37%+ 全馆检索与胶囊只读挂载"| PAIR
    LIB <--> CHR
    LIB & PAIR ==>|"波次达标 / 空树冷启动 / 总控强召"| CONF
    CONF ==>|"公报树委任状 + 末端排雷 + SET_TREE_SLOTS / PRUNE / SYNTHESIS / OPEN / CONVERGE"| TREE
```

### 2.2 宏观三阶段生命周期（Stage 1–3）

- **Stage 1（对话式协同立项与冷启动，零官僚直通）**：人类 PI 可直接在 `gw_chief` 对话窗协同敲定课题契约（`Parse 0`：各子题目标与原始完成判据、可选串行依赖 `question_order`、预算上限，以及各子题首批正交学派树 `seed_families` 与初始铲子分配）；系统并行执行 `works_engineer` 初始仪器校准上线（**必须同步交付 `purpose_one_liner` 与 `usage_manual_md`，缺手册物理拒登**）与 `external_surveyor` 经 `query_academic_sources` 直连学术引擎的**开局多学派正交文献图谱预采**（覆盖经典基础界 + 至少 3 条互不正交的现代技术路线代表作），确定性门禁核验就绪后立即创建初始树前沿进入 Stage 2。**若子题常规上限 $M \ge 4$，开局种子树默认只占 $M-1$ 席，天然保留 1 个机动席位**供首轮合体或新正交树零阻力点火。
- **Stage 2（多游标树并发探索、异步三维盲审、脉冲研讨会与总控协同）**：各学派树按配额 $k_i$ 原子预认领待挖前沿并在独立 `worktrees/<node_id>/` 中推进（`0% → 37% → 52% → 70%`）；阶段性成果从 `papers/<slug>/` 切出快照异步送盲审固化为不可变 `L3` 微型论文胶囊；每隔一波完成节点（或总控强召、或新解锁空子题冷启动），暂停该子题新派发并召集各活跃树最前线已封存末端伴随召开脉冲研讨会，签发《研讨会公报》（`AUTOPILOT` 档位直接三阶段落地，`WAVE_CONFIRM` 档位下经 `Executive Diff` 卡片一键通过或由 `gw_chief` 带补丁微调放行），执行**四通道完成度强制对账**、机制名实核查、正交新树开拓、路灯废枝剪除、Pull 驱动跨树双末端合体与铲子重分配，及时收敛解锁下一子题。**主线 `slot_quota` 专跑科学探索，盲审退修使用每棵活跃树至多 `+1` 席的按需短槽，与主线物理隔离。**
- **Stage 3（终局汇编与外部不可变冻结一步终核）**：全部必答子题达标或饱和结案（或批准部分交付）且在途铲子清零后，断网的 `library_chronicler` 仅基于有效 `CORE` `L3` 胶囊导出五件套终稿（含 `reproduction_suite/verified_capsules/` 完整复现代码包，并统一消化 `delivery_notes_md` 非阻塞润色备注）并锁定工作区外不可变冻结目录；独立盲审官 `library_verifier` 只读该冻结包实跑核验，单写者短事务实时比对磁盘 SHA-256 一致即一步签发 `CLOSED_VERIFIED`。

### 2.3 八角色最小权限隔离矩阵（8 角色 × 45 内核窄工具）

`v0.3.3` 正式退役早期遗留的两个低阶传话筒角色（`logistics_coordinator` 与 `supervisory_committee`）并清理废弃僵尸工具；`v0.3.4` 在此基础上新增 `query_academic_sources` 受控学术引擎工具，全院精炼为 **8 个权限物理隔离的高含金量角色 × 45 个内核窄工具**：

| 角色名 | 所属子系统 | 外网 / 原生文件 / 终端权限 | 核心职责 |
| :--- | :--- | :--- | :--- |
| **`gw_chief`** | 设施工程 | 无外网 · 只读 `read/glob/grep`（含工作区及外置胶囊/快照只读区）· 无写 · 无终端 | 实验室主任与人机主入口：对话式协同立项、只读审阅工作树与馆藏胶囊代码、当面直执调树配额/剪枝/注入回溯或内融前沿/跨树合体、带修改补丁批复《公报》、提前解锁子题/触发组合终核、发起阳光独立复审与点名打捞；**紧急明确单步指令直执，涉及方向/槽位/群发便签/改题/会议议程的宽泛指令先议后行** |
| **`works_engineer`** | 仪器科学 | 无外网 · 仅写仪器目录 · 受限终端 | 判定器/探针/环境开发、《仪器使用手册》强制交付、自声明校准集 100% 回归升版、判别器对冻结快照直测回执、Stage B 重评与工单精确结案 |
| **`explorer`** | 后勤与谱系 | 无外网 · 仅读写本节点 Worktree（公开输入、供体与馆藏挂载只读；52%/70% 切只读）· 受限终端 | 一线科研作者：`0%` 起可查本树 L0 拓扑骨架与自适应二层禁区索引；纯血 `0–37%` 锁外树馆藏独立破题（合体树 `gen==1` 经 `DONOR_INDEX.md` 按需 Pull 双亲）；`37%` 真 P2P 问诊后解锁全馆与胶囊挂载；`52%` 停码反思；亲笔起草 `papers/<slug>/` 论文包与科研遗嘱 |
| **`lineage_companion`** | 后勤与谱系 | 无外网 · 只读本节点 Worktree · 无写 · 无终端（**日常态与封存参会态工具物理隔离**） | 上下文组装主权方、伴随质检、树内装配师 & 末端参会代表：`PRE_SPAWN` 蒸馏极薄元数据指针与定额看板；`37%` 首回合只提核心盲点质询、待探索者真实应答后汇总并附馆藏 Pull 指针解锁；`70%` 客观分栏封存、维护 Top-5 有界前沿池并异步送审论文包；封存后卸载写工具代表末端出席研讨会 |
| **`external_surveyor`** | 图书馆与评审 | **全院唯一可联网** · 专用受控学术引擎（`query_academic_sources`）· 物理禁读院内任何文件与表 | 直连 OpenAlex / arXiv / Crossref / Wikipedia 检索并解析 arXiv HTML/ar5iv/TeX 公式段落，按**单卡单源零私货**铁律产出外藏卡 `[R###]`，查无实据如实报不可得报告 |
| **`library_chronicler`** | 图书馆与评审 | 无外网 · 无终端 · 只读内藏与 Stage 3 受控导出 | **退出研讨会中场！** 专司：① 生成**纯只读《子题知识导览图》**（零账本修改权、严禁路线指令、不对 `0–37%` 开放）；② 按需响应 `37%+` 具体问题出具 `200–16,000` 字客观文献对比综述；③ Stage 3 基于 `CORE` `L3` 胶囊汇编终局五件套 |
| **`library_verifier`** | 图书馆与评审 | 无外网 · 一次性双区空白沙箱（`submission/` 只读 + **`reviewer_scratch/` 受限可写** + 断网终端） | **单一纯粹**两阶段三维同行盲审（Stage 1 盲测锁严谨度 / Stage 2 宿主强绑定 `review_id` 查全馆显式定档 + 源头原子三层定性）、沉船残骸打捞、多篇组合完备终核与 Stage 3 终核 |
| **`conference_chair`** | 图书馆与评审 | 无外网 · 无文件读写 · 无终端 · **具免 `node_id` 全馆只读查卷权** | 脉冲研讨会主持人：以**极简三卡账本**巡检战局、翻阅争议论文与代码附录核实真伪、执行机制名实核查、中段动态点名涉事末端追辩（`<=3` 轮）、下半场签发无电报限制的三段式**《研讨会公报》**（`AUTOPILOT` 下物理禁用 `PAUSE_FOR_HUMAN`） |

---

## 3. 四大核心子系统深度拆解

### 3.1 设施工程（Infrastructure Engineering）：运行底座、`gw_chief` 全景扩权与人机工效
> 详细设计文档：[`ARCH_PAPER_01_设施工程`](./docs/agent_kb_v0_3/ARCH_PAPER_01_设施工程_Infrastructure_Engineering.md)

- **Node.js 薄插件 + Python 单写者内核**：双池物理分离（`fast_pool` / `compute_pool`）+ `$/cancelRequest` 实时取消；单写者 SQLite WAL + 60 秒租约并发 Outbox + `host.lock` 防双开 + `epoch_id` 纪元栅栏；同步双向沙箱放行 `<worktree>/papers/<slug>/`、只读保护供体与 `.greatwall_library/`、隔离盲审双区，并**向 `gw_chief` 显式开放外置 `library_capsules/` 与 `snapshots/` 只读审阅**。
- **唯一无债守恒律与可逆休耕**：每子题维护 `max_active_branches = M`，所有活跃树满足 $\sum_{\text{ACTIVE}} k_i \le M$（任何时刻账本 100% 闭合）；缩编一律置 `DRAIN_AFTER_HANDOFF`（跑完本代 `70%` 封存自然退场），**物理禁止未经显式休眠指令将在途节点静默打入永冻 `HIBERNATED`**；老树边际收益低时用 `SET_TREE_SLOTS(k_i=0)` 进入**可逆休耕态**（保留全部历史资产、`L3` 与前沿池，随时可调回 $\ge 1$）当场腾出真实配额，永久归档 `ARCHIVE_FAMILY` 才是不可逆动作。
- **常驻总控 `gw_chief` 与人机工效闭环**：在严守“不代改探索代码、不绕过盲审直写 `L3`”底线下，`Human-Mandate Gate` 支持人类当面一句话执行对话式协同立项、单树铲子配额与委任状调整、整树广播便签、剪枝与注入高优前沿点、直接跨树合体、带修改补丁批复《研讨会公报》（`approve_wave_verdict(overrides=...)`）、提前解锁子题/发起组合终核、独立复审与点名打捞，并以 `inject_conference_agenda(replace_existing=True)` 覆写撤回议程；配套**树感知置顶锚点卡（高亮饱和/路灯/口径歧义信号）**、**公报 `Executive Diff` 审批卡**与**右侧「树森林 · 论文胶囊 · 公报」工作台**。
- **档位即硬契约**：系统默认档位 `AUTOPILOT`，Pre-flight 门禁在该档位下**物理禁用 `PAUSE_FOR_HUMAN` 动作**，主席必须给出确定性调度裁决，任何口径疑问与留意事项统一写入公报 `human_review_notes_md` 留存面板与 `gw_chief` 收件箱；需每波人工签字时显式切回 `WAVE_CONFIRM`。

### 3.2 仪器科学工程（Instrument Science Engineering）：隔离测量、手册门禁与判别器直测
> 详细设计文档：[`ARCH_PAPER_02_仪器科学工程`](./docs/agent_kb_v0_3/ARCH_PAPER_02_仪器科学工程_Instrument_Science_Engineering.md)

- **极薄通用测量协议**：统一支持 `VERDICT / PROBE / ENV` 三类插件与 `probe / official / heavy` 三档调用，四态归因确保平台故障对探索者绝对零处罚；
- **《仪器使用手册》强制交付双硬门禁**：`register_question_instrument` 与 `upgrade_instrument_with_calibration` 必须同步交付 **L0 名录层 `purpose_one_liner`（$\le 120$ 字）与 L2 完整手册 `usage_manual_md`（候选制品输入契约 / 最小可复跑 `run_isolated_eval` 样例与 `spec` 说明 / `tracks` 字段词典与 `CANDIDATE_ERROR` 排障要点），缺手册物理拒登**；探索者开局 L0 只见一句话名录，调用前按需 L2 Pull（`get_library_entry(entry_id="INST:<instrument_id>")`）即插即用；
- **判别器上线即对冻结快照直测（零探索槽占用、零谱系污染）**：研讨会 `DISCRIMINATOR` 工单显式点名 `target_node_ids`，工造司完成注册校准的同时直接调用 `isolated_runner` 对目标节点已冻结的候选快照执行受控评测，客观对比结果写入 `discriminator_eval_report_json` 并直达下波研讨会账本——**绝不为此派发 `Explorer + Companion` 伪探索节点**；
- **四元复合缓存与观测瞬间代码快照（`frozen_code_snapshot_path`）**：每次正式观测自动冻结当次入口脚本与 `tools/` 快照，解除后续增写辅助脚本与起草论文导致的交班拒绑，并在盲审沙箱中挂载至 `submission/obs_snapshots/<obs_id>/` 与 `submission/instruments_readonly/`（随附 `usage_manual_md`）；
- **自声明正/负校准集 100% 回归门禁**、版本域隔离 Stage B 重评与工单精确 `resolution_note` 结案。

### 3.3 后勤与谱系工程（Logistics & Lineage Engineering）：多游标学派树、休耕让槽与三层 Pull
> 详细设计文档：[`ARCH_PAPER_03_后勤工程`](./docs/agent_kb_v0_3/ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md)

- **学派树（Append-Only DAG）与并发铲子配额（`slot_quota`）解耦**：每棵树可动态持有 $k_i \ge 1$ 把并发铲子（$\sum_{\text{ACTIVE}} k_i \le M$）；靠**单写者原子预认领 + 在途占坑声明（`active_claim_md`）**防 `0%` 抢活撞车，靠**按 `parent_node_id` 精确寻址**防看板串台，靠**祖先证伪实时便签**化解异步信息差；前沿池不足时宁缺毋滥，漏填时自动补默认 `EXTEND` 防断代。
- **三层渐进 Pull 与上下文组装主权**：`0%` 宿主只注入 $\le 2\text{ KB}$ 极薄元数据指针（节点身份、契约核心、仪器一句话名录、目录入口），**严禁倾倒全量 `inputs/` 目录树与 `tools/` JSON**；L0 骨架视图硬上限 $\le 4\text{ KB}$（仅 ID、拓扑边、一句话定位、状态标记与计数），L1 统一支持 `limit/offset` 翻页、结构化过滤（置顶 `CORE`、折叠 `ADDENDUM`、隐藏 `SUPERSEDED`、FTS5 `keyword`）与 `related_to_entry_id` 1-hop 漫游，L2 才完整拉取单点正文、仪器手册、代码或只读挂载胶囊（绝不电报截断核心推导）。
- **自适应二层禁区索引与有界前沿池**：瞬时 `ENV_FAILURE` 与当场修好的低级语法错物理禁入全树死胡同表；入库死胡同必须挂 `cluster_tag` 与簇总纲；全树死胡同 $\le 8$ 条时 L0 平铺展示，$> 8$ 条自动折叠为**第一层《禁区主题簇目录》**（$< 1.5\text{ KB}$），按需 `read_lineage_graph(view="dead_ends", cluster_tag="...")` 展开第二层簇内明细——零容量遗忘、零悬空指针；伴随自拟主线前沿实行**树级 Top-$K$ 有界滚动窗口（每树仅保留最高优/最新 `K=5` 条 `OPEN`，超出转 `SUPERSEDED` 归档）**，人类/研讨会钦定前沿与盲审 `REVISE_MANUSCRIPT` 独立豁免保护。
- **树形两层记忆与日常态/参会态严格隔离**：本树两层记忆从 `0%` 起全通；纯血日常未过 `37%` 硬锁外树正向 `L3`（合体新树 `gen==1` 初代探索者与伴随同步归入 `TIER_2_SYN`，经 `.greatwall_donors/DONOR_INDEX.md` 按需 Pull 双亲祖先链、未入胶囊模块与 `L3` 胶囊），封存后激活更新版 `trg_nodes_lock_sealed_handoff`（同锁 `explorer_will_md`）并卸载写工具进入参会态。
- **`37%` 双拍真实苏格拉底 P2P 问诊**：伴随首回合**仅提核心盲点质询**（内核物理拦截首回合调 `record_reflection_and_unlock_pull`）$\to$ 探索者真实应答交锋（`1–2` 轮）$\to$ 伴随汇总共识并附馆藏精准 Pull 指针后解锁，结论直注探索者上下文；宿主前置清洗 `\r` 进度条垃圾。
- **`70%` 双角色收官与单树杈级正交双决定**：探索者亲笔起草 `papers/<slug>/` 论文包与科研遗嘱；伴随核实分栏封存（保留受控 `<=5MB` `runs/`，旧已录用论文目录自动标 `PUBLISHED_AS_<L3-ID>.json` 防重投，挂载胶囊自动并入引用审计集），**正式手稿必须指向完整实存的 `papers/<slug>/` 目录（堵死空目录裸投）**；单把铲子 `WAIT_FOR_LEMMA` 或 `CONCLUDE` **仅挂起/终结当前树杈**，唯有全树无在途铲子且无其他 `OPEN` 前沿点时整棵树才归约为 `BLOCKED` 或 `ARCHIVED`。

### 3.4 图书馆与评审工程（Library & Peer-Review Engineering）：三层馆藏、单一严审与《研讨会公报》
> 详细设计文档：[`ARCH_PAPER_04_图书馆工程`](./docs/agent_kb_v0_3/ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md)

- **源头原子定性的三层馆藏结构**：投稿时伴随可声明 `parent_entry_id`（附页归属）或 `supersedes_entry_ids`（旧版取代），由盲审官在 Stage 2 解盲终判时核实并**同事务原子落库**为 `entry_tier = CORE / ADDENDUM` 与 `superseded_by_entry_id`：`CORE` 主干（`LANDMARK / CORE_RESULT / BASELINE_UPDATE`）L0 默认置顶；`ADDENDUM` 附页经 `parent_entry_id` 挂母论文名下、L0 折叠显示计数、**不发老树免死金牌**；`SUPERSEDED` 旧版 L0 默认隐藏、L2 溯源仍完整可读。**严禁 `library_chronicler` 后台异步改写取代关系（零竞态、零误杀）。**
- **微型论文胶囊（`L3`）、`CAPSULE_API.md` 与避坑雷达（`L2`）**：过审论文原子固化至不可变目录 `library_capsules/<L3-ID>/{paper.md, CAPSULE_API.md, appendix/, supporting/, PEER_REVIEW.md}`；凡含代码的胶囊包必须包含 **`CAPSULE_API.md`（$\le 500$ 字：核心入口、函数签名、输入输出格式、一条复跑命令）**，L1/L2 直接透出，支撑 `37%+` 与合体树一键挂载即调；`get_living_survey` / `query_library_catalog` 为纯 SQL 确定性 L0/L1 目录，`library_chronicler` 回归**纯只读导览图**与按需专题综述。
- **双区空白沙箱单一纯粹严审**：`submission/` 只读（附脱敏引用前提、只读公开仪器与手册，**并对声明 `parent_entry_id` / `revises_review_id` / `supersedes_entry_ids` 的稿件自动挂载母本已审快照与精确文件级 Diff 清单**）+ `reviewer_scratch/` 受限可写；Stage 2 经宿主强绑定 `review_id` 开放 `get_library_entry` 深度查重，清除一刀切标量/正则硬编码，将零测度边角修补打入 `MARGINAL_NOTE` 四重隔离反路灯；**唯有命题错误、推导/实验证据断裂、代码不可复现或刷分作弊才允许判 `REVISE / REFUTED` 或写 `LOAD_BEARING gap`，摘要措辞、声明补注、表格排版、日志命名等非科学实质瑕疵一律记入非阻塞字段 `delivery_notes_md`**；退修链按 `revises_review_id` 或同树同目录自动串联、满 3 次 `REVISE` 归入 `L2(UNRESOLVED_OBJECTION)`；组合终核 `REVISE` 安全写入可空节点 `open_lemma_gaps`；附件配额将 `supporting/raw_logs/` 与论文核心代码区分离计限。
- **外藏情报局与受控学术引擎**：`external_surveyor` 专设零本地文件访问的白名单学术引擎 `query_academic_sources`（OpenAlex / arXiv / Crossref / Wikipedia MediaWiki，并支持服务端解析 arXiv HTML / `ar5iv` / TeX 源码中的定理与公式段落），Stage 1 强制建立**多学派正交文献图谱**（经典基础界 + 至少 3 条互不正交的现代路线），**单卡单源零私货**（每张 `[R###]` 严格锚定 1 篇权威文献或 1 个明确经典定理，严禁自编未验证构造公式），支持 `deepen_ref_id` 按需全文深化；`lineage_companion`（`37%+`）与 `conference_chair` 可提交脱敏查新单（内核硬拦截含院内 ID 的泄漏文本）。
- **脉冲研讨会与无电报限制的三段式《研讨会公报》**：开会期间暂停本子题新派发保账本稳定，召集**各活跃树最前线已封存末端伴随全量出席**（初代未封存树列“初代在研”免派代表）；主席以**极简三卡账本**（各树波次演进轨迹 / 未兑现高潜种子池 / 折叠式结题成熟度摘要）替代满屏包装对账，并执行**机制名实核查**（实跑内核与另一树实质同构即置 `SET_TREE_SLOTS(0)` 休耕或归档并轨）；经自由挂帖（`<=6000` 字）、自由跟帖与主持人查卷动态点名追辩（`<=3` 轮）后签发《研讨会公报》，执行**四通道强制收敛对账、正交新树开拓（`OPEN_NEW_TREE` 双源于 `UNTESTED` 赌注池与外藏未探索方法族）、Pull 驱动跨树融合（`SPAWN_SYNTHESIS`：主目录洁净 + 双亲全量遗产零删减按需 Pull）、反路灯定点剪枝与铲子动态调配**（缩编与剪枝对在途慢铲子一律温和 `DRAIN_AFTER_HANDOFF`，整树打捞默认限选最多 2 个实证末端防算力爆炸），经四道 Pre-flight 门禁校验后三阶段无损落盘；**仅开会后新产出主干 `CORE` `L3` 才拦截永久 `ARCHIVE_FAMILY`（`ADDENDUM` 附页不拦，且任何 `L3` 均不拦截 `SET_TREE_SLOTS(0)` 可逆休耕）。**

---

## 4. 核心工程契约概览

- **跨层契约单一真源**：[`core_python/mcp_server/tool_registry.py`](./greatwall-v6up/core_python/mcp_server/tool_registry.py)（`CONTRACTS_SCHEMA_VERSION = "0.3.4"`，**8 角色 × 45 个内核窄工具**，含 `query_academic_sources`），由 `build_contracts.mjs` 与 `control_plane/describe_contracts` 自动同步并强校验 Node/Python 100% 一致。
- **持久化底座**：单写者 SQLite 数据库（含 `tree_frontier_leads` 等核心业务表、`schema_v034` 无损升级约束表、2 张 FTS5 全文检索表、2 个只读视图 `v_library_avoidance_radar` 与 `v_library_mini_papers_catalog`，以及 4 条防篡改硬触发器 + 1 条纪元继承触发器），支持存量旧库幂等无损热迁移。完整 SQLite DDL 与全角色工具参数契约见 [`agent_kb_v0_3_04`](./docs/agent_kb_v0_3/agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)。

---

## 5. 已知技术债与当前坦诚局限

1. **受控多课题对照实验待开展**：`v0.3.4` 系统性重构了唯一无债守恒律与可逆休耕、三层渐进 Pull、手册门禁与判别器直测、三层馆藏、单一严审母本 Diff、Pull 驱动跨树融合、极简三卡与 `AUTOPILOT` 硬契约，后续需在固定 Token 预算下开展多领域对照压测，定量评估相对单智能体基线的净收益。
2. **超大规模（64+ 并发）末端参会分层聚合待演进**：在中小并发（2–12 把活跃铲子）下，活跃前沿末端全量参会信息保真度最高；前沿池已由 Top-$K$ 有界窗口约束，未来若扩展至单子题数十把并发铲子，可在树内先做同树末端折页摘要或按树取 Top-$K$ 前沿末端入席。
3. **开放科学任务的审美上限**：框架能用制度消除早泄趋同、过度声称、路灯刷分与死循环不收敛，但突破性科学直觉的上限仍取决于基座模型能力与人类 PI 的关键点拨。
4. **应用层沙箱与单宿主耦合**：当前隔离沙箱依赖路径规范化与命令守卫（非容器/微虚拟机内核隔离），插件层仍深度绑定 DSH Cordis 运行时。
