# GreatWall Agent `v0.3.2` 架构升级与工程施工详述手册

> **适用基线**：DeepSeek Harness (DSH) **`0.2.2-rc.5`**（`@deepseek-ai/cordis@4.1.0`、`@deepseek-ai/schemastery@3.19.0`）+ GreatWall 代码库 **`v0.3.1`**（含第三轮实验 Wave 1–4 热修复基线，[`greatwall-v6up/`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up)）  
> **配套拆解知识库**：[`docs/agent_kb_v0_3/README.md`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/docs/agent_kb_v0_3/README.md) · [`00_INDEX_总导航`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/docs/agent_kb_v0_3/agent_kb_v0_3_00_INDEX_总导航_三层职责分离与里程碑路线.md) · [`01_设施工程`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/docs/agent_kb_v0_3/ARCH_PAPER_01_设施工程_Infrastructure_Engineering.md) · [`02_仪器科学工程`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/docs/agent_kb_v0_3/ARCH_PAPER_02_仪器科学工程_Instrument_Science_Engineering.md) · [`03_后勤工程`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/docs/agent_kb_v0_3/ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) · [`04_图书馆工程`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/docs/agent_kb_v0_3/ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md) · [`04_数据模型与旧库迁移`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/docs/agent_kb_v0_3/agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)  
> **文档定位（零前提可读原则）**：本手册是 GreatWall Agent `v0.3.2` 的**唯一权威架构总纲与一线代码施工蓝图**。本文假设读者**没有任何历史对话上下文**——第 1 章从系统基本运作图景与第三轮 17 小时实机运行数据讲起，完整还原真实问题与根因链条；第 2 至第 6 章结合国际前沿多智能体科研系统（Google DeepMind Quantum Swarm、The Station v2、Stanford Virtual Lab、ColMAD、ProofCouncil）的源码级机制，逐一讲透中央图书馆、三维盲审、脉冲式同行拼图工作坊、院内专题综述员、微观单班岗夜科学与工程硬化的第一性原理及状态流转；第 7 至第 9 章给出经过真实 SQLite 迁移验证的精确 DDL、53 个内核窄工具契约、逐文件修改清单与全真端到端验收剧本。

---

## 目录

- **第 1 章：背景、实机症结与 `v0.3.2` 顶层演进蓝图（零前提导读）**
  - 1.1 三分钟看懂 GreatWall Agent：三层科研治理架构与核心角色
  - 1.2 第三轮 17 小时实机运行取证：做对了什么，又暴露出哪五大深层病灶？
  - 1.3 国际前沿系统的源码级启示：什么值得吸收，什么必须坚决拒绝？
  - 1.4 `v0.3.2` 的核心设计公理与全局参数总表
- **第 2 章：中央图书馆重塑（上）——非阻塞微型学术论文库、观测代码快照解耦与院内专题综述员**
  - 2.1 打破“图书馆休克”双锁：观测瞬间轻量代码快照与默认非阻塞快照投稿
  - 2.2 馆藏微型学术论文（Archive Mini-Paper）标准规格：署名、谱系、引文网与公开审稿附页
  - 2.3 补齐 `preview / read / create / survey` 四大能力：零外网院内专题综述员（`Archive Surveyor` 模式）
- **第 3 章：中央图书馆重塑（中）——空白沙箱两阶段三维盲审与全馆锚点防路灯机制**
  - 3.1 为什么绝不设立“常驻记忆盲审官”或拉盲审官上圆桌？——空白沙箱 + 锚点注入原则
  - 3.2 Stage 1（盲态实跑验真）：评定严密性（`Rigor` 1–10）与反过度声称（Anti-Overclaim）硬法则
  - 3.3 Stage 2（解盲全馆横审）：注入《全馆摘要锚点包》，评定新颖性（`Novelty`）与重要性（`Significance`）
  - 3.4 三档发表分层（`MARGINAL_NOTE` 物理分流）与剩余缺口二分法（承重级 vs 改良级）
- **第 4 章：中央图书馆重塑（下：核心攻坚）——脉冲式同行拼图工作坊、三阶段无损执行与双模收敛**
  - 4.1 为什么不建常驻水贴论坛，也不搞零和红蓝互撕？——脉冲工作坊的定位与职责分工
  - 4.2 四拍制脉冲会议全流程（`ColMAD` 非零和议程 × Google 五步点对点回复链 × 总览双栏隔离）
  - 4.3 控制面三阶段无损拓扑执行器：先腾槽、后合体开枝、再派单与双模宏观收敛
  - 4.4 散会后的微观承接闭环：由下一代伴随助手自主消化纪要并执笔重写看板
- **第 5 章：后勤微观单班岗进化——`360k` 紧凑窗口、37% 完整 11 类元反思与 52% 停码夜科学绿洲**
  - 5.1 为什么把默认有效窗口从 `500k` 收紧至 `360k`？——对抗长程上下文惯性漂移
  - 5.2 37% 问诊升级：完整引入 Station 11 类外部专家元反思（含第 11 类 `Research Taste` 科研品味）
  - 5.3 ~52% 停码夜科学绿洲（Holiday Oasis）：2 回合宿主只读锁、跨界类比与可证伪赌注闭环
- **第 6 章：仪器科学、沙箱守卫与外藏采编的工程硬化收口**
  - 6.1 工造司工单精确结案备注（`resolution_note`）与杜绝静默连带关单
  - 6.2 原生沙箱守卫硬化：缺省路径自动锚定分支 `worktree` 与精确路径段 `..` 校验
  - 6.3 对外采编员（`external_surveyor`）高可靠多通道抓取与代理透传
- **第 7 章：精确 SQLite 增量 DDL（`schema_v032.py`）、旧库无损热迁移与工具 Schema 契约**
- **第 8 章：逐文件精确改造施工指南（Python 单写者内核 + DSH Cordis 插件 + 提示词资产）**
- **第 9 章：四批次稳健交付顺序与 L1/L2/L3 端到端全真验收剧本**

---

## 第 1 章：背景、实机症结与 `v0.3.2` 顶层演进蓝图（零前提导读）

### 1.1 三分钟看懂 GreatWall Agent：三层科研治理架构与核心角色

GreatWall Agent（长城科研智能体系统）是一套运行在本地桌面端 DeepSeek Harness（DSH）宿主之上、面向**高难度数理推导、算法构造与开放式科学发现**的多智能体协同攻关系统。

为什么一般的多智能体框架在面对硬核数理与科学问题时会迅速失效？因为单个大模型在长程探索中极易陷入两类致命退化：一是**自我欺骗与过度声称**（把未经验证的猜想或特例数值巧合吹嘘成普遍定理）；二是**过早群体趋同**（一旦所有智能体实时共享草稿，全员会在几轮之内坍缩到同一条平庸路线上打转）。

为了从工程制度上根治这两大顽疾，GreatWall 确立了**「微观纯血探索 — 中观谱系分诊与物理盲审 — 宏观脉冲圆桌与人机总控」**三层职责分离架构，将全院划分为 **10 个权限物理隔离的标准角色**，所有状态变更均收敛于本地唯一的 SQLite WAL 单写者内核：

```mermaid
flowchart TB
  subgraph MACRO["宏观层：战略收敛、路线融合与人机协同治理"]
    PI["人类首席科学家 (PI)"] <--> CHIEF["常驻科研总控 (gw_chief)<br/>运维直执 + 全局科研参谋"]
    SUP["监察委员会 (supervisory_committee)<br/>Stage 1 立项门禁 / 口径歧义裁决"]
    CHAIR["脉冲圆桌主席 (conference_chair)<br/>主持同行工作坊 / 签发宏观路线调整"]
  end

  subgraph MESO["中观层：中央图书馆 (4角色编制) · 后勤谱系 · 科研仪器科"]
    subgraph LIB["中央图书馆工程 (外藏与内藏物理隔离)"]
      EXT["对外采编员 (external_surveyor)<br/>唯一联网 / 禁读院内成果 / 产外藏卡 R###"]
      VER["独立盲审官 (library_verifier)<br/>零外网空白沙箱实跑 / 两阶段三维盲审"]
      CHR["内藏综述与编纂官 (library_chronicler)<br/>零外网 / 子题总览 + 院内专题综述 + 终稿导出"]
    end
    LOG["后勤与谱系总管 (logistics_coordinator)<br/>方法学派登记 / 分诊兜底 / 正交开枝"]
    WRK["科研仪器工程师 (works_engineer)<br/>评测仪器校准升版 / Stage A-B 重评 / 公共探针"]
  end

  subgraph MICRO["微观层：物理隔离 Git Worktree 单班岗接力 (1对1 双会话)"]
    COMP["专属伴随助手 (lineage_companion)<br/>0%写看板 / 37%元反思问诊 / 70%清醒交班 / 封存后代赴圆桌"]
    EXP["一线科研探索者 (explorer)<br/>零外网独立推导与写码 / 0-37%独思净室 / 52%夜科学 / 调仪器验真"]
    COMP <-->|"微观上下文治理"| EXP
  end

  MACRO --> MESO --> MICRO
  MICRO -.->|"非阻塞快照投稿 / 观测收据"| LIB
```

在 `v0.3.0` 至 `v0.3.1` 的演进中，我们已经建成了坚实的底座：
- **微观接力制**：每条研究分支（`branch`）由一代代节点（`node`）接力推进。每一代探索者（`explorer`）在独立的 Git Worktree 目录内工作，绝对断网；前 37% 上下文水位处于“独思净室”（禁看院内其他分支成果，防止先入为主），37% 水位接受伴随助手（`lineage_companion`）问诊后解锁内藏文献库，70% 水位在头脑尚清醒时停笔交班，把“经实测确认的客观事实（A 栏）”与“未验证猜想（B 栏）”严格分栏移交下一代。
- **物理盲审制**：任何结论要想进入院内确证账本（`internal_research_ledger` 的 `L3_VERIFIED`），必须送交每次现建现删、零历史残留的独立盲审官（`library_verifier`）在空白沙箱中重跑代码并逐行核查证明，由 SQLite 硬触发器 `trg_l3_require_verified_review` 在数据库底层焊死防伪红线。
- **人机协同总控面（`v0.3.1`）**：引入常驻总控 `gw_chief`、版本化运行安排 `run_arrangements` 与四态诚实回执 `operation_receipts`，让人类 PI 能随时用自然语言调整子题权重、并发上限、在途收尾方式或注入导师点拨便签。

---

### 1.2 第三轮 17 小时实机运行取证：做对了什么，又暴露出哪五大深层病灶？

在完成 `v0.3.1` 后，研究团队针对一套包含 4 道递进子题（人类要求按 `Q1 -> Q2 -> Q3 -> Q4` 顺序攻关）的几何与优化赛题开展了长达 **17 小时（跨 4 波在线热修复，累计运行 156 个会话、71 次正式隔离评测）** 的第三轮全真压测。

对实验数据库与全量会话日志的逐帧法医级审计揭示了一个极具启发性的反差：**一线单个探索节点的局部数理推导能力非常强悍，早在实验前中期就已经实质证出了 Q1 的核心充要判据；但整个科研系统却在中观图书馆流转与宏观圆桌收敛上发生了严重的“肠梗阻”与“路灯效应”，导致全院在后十几个小时里围着 Q1 的零测度退化边角料反复空转，迟迟无法收敛推进到 Q2！**

具体而言，实机数据暴露出五个环环相扣的制度与工程症结：

#### 病灶一：全院陷入严重的「边角料路灯效应（Streetlight Effect）」
- **实机现象**：Q1 的主干数学结构（有界凸多边形充要判据、无界域对偶锥可行域准则及反例构造）在前两波探索中已被多条支线攻克。然而，由于评测器极易对“浮点容差 $10^{-11}$ 临界扰动”、“面积为零的退化单点/共线切线”给出显眼的局部报错，后续生成的十几个节点全部被吸引到这些照得最亮、最容易跑出数值差异的零测度角落里来回修补。
- **制度根因**：
  1. **盲审只有一维标尺**：现行盲审官只审“逻辑有没有错（严密性 Rigor）”，完全不评判“这篇稿子相比馆藏老论文有没有新东西（新颖性 Novelty）”以及“它对攻克整道题的主干目标到底重不重要（重要性 Significance）”。一篇修补 $10^{-12}$ 浮点边角料的补丁，在账本里与一篇攻克主定理的基石论文享有同等地位。
  2. **圆桌吐槽被无差别升格为全院悬赏缺口**：圆桌会议上同行随口指出的一个次要退化细节，在第 3 拍被综述官原样抄进《子题全局总览》第 4 栏 `sec4_explicit_gaps_md`（明确缺口榜），下一代所有分支一看总览，误以为这是必须死磕的头号阻塞任务，导致边角料自我繁殖、永不收敛。
  3. **串行解锁门禁存在“多篇拼图死锁”**：在 [`scheduler_rules.py:74-93`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/control_plane/scheduler_rules.py#L74-L93) 中，`question_order` 解锁 Q2 的唯一条件是存在**单篇**标记为 `FULL_GOAL` 的 `L3` 论文。当 Q1 的完整解答天然由两篇互补的严密论文（例如 `L3-001` 有界情形 + `L3-002` 无界情形与反例）共同拼齐，或者面对没有唯一标准答案的开放式问题时，系统缺乏“多篇组合完备核验”与“边际收益枯竭止盈”双模收敛通道，把后续子题死死锁住。

#### 病灶二：「图书馆休克」——71 次正式观测竟有 0 条绑进交班，17 小时仅产生 1 篇馆藏！
- **实机现象**：全院探索者共跑出了 71 条合法的 `official` 观测收据（`[Obs###]`），但在 70% 交班落库时，所有 7 个跑满全班的节点最终写入数据库的 `bound_obs_ids_json` 竟然 **100% 是空数组 `[]`**，证据等级被迫全部自贬为 `'ARTIFACT_ONLY'`；整整 17 小时仅触发了 1 次盲审，中央图书馆几乎成了空馆！
- **代码级真凶（双重死锁）**：
  1. **`tools/` 全目录递归哈希连坐锁**：[`tools_companion.py:620-648`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/tools_companion.py#L620-L648) 在 70% 交班校验 `obs_ids` 时，强行要求交班瞬间的 `tools/` 全目录递归 SHA-256 必须与数小时前跑出该 `[Obs###]` 时一字不差！而在真实科研中，探索者在跑完主实验 `Obs-015` 后，往往会继续在 `tools/` 下写一个画图脚本或边界测试脚本——结果整个 `tools/` 目录哈希一变，系统直接抛出 `ERR_LOCKED` 拒绝绑定本代跑出的全部正式观测！伴随助手在连续碰壁后，只能忍痛把 `obs_ids` 清空才能交班成功。
  2. **阻塞式送审冻结整条活跃分支**：在 [`triage_core.py:257`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/triage_core.py#L257) 中，一旦节点选择 `LEVEL_1` 正式投稿，整条分支就被锁入 `PENDING_REVIEW` 停工等待；而可选的局部引理拆交字段 `local_lemma_submissions` 既缺乏清晰示例，又藏在深层可选字典中（第三轮 50 次交班调用中有 22 次因猜错子字段名被拒）。结果各分支“要么不敢投、要么投不进”，本该百花齐放的学术文献馆彻底断粮。

#### 病灶三：图书馆馆藏形态单薄，且缺少「院内零外网专题文献综述员」
- **实机现象**：现行 `internal_research_ledger` 只有干瘪的正文与真伪标签，既没有记录首发作者节点与所属学派谱系（`author_node_id / branch_id / family_id`），也没有结构化的论文间引用关系（`cited_entries_json`）、三维评审打分和公开的审稿人评语附页（`reviewer_comment_md`）。
- **编制缺口**：现行图书馆虽有 `external_surveyor`（只查外网文献，严禁看院内数据）和 `library_chronicler`（只在圆桌会后写一篇固定 4000 字全题概览），但当某条探索分支在 37% 解锁后想要针对某个具体数学专题提问——例如*“请帮我梳理馆内所有关于无界锥边界切线失效的实验记录、反例参数与尚未排除的隐含假设”*——系统里**没有任何角色能提供按需定制的院内文献综述（`Archive Survey`）**，探索者只能自己盲目翻目录卡。

#### 病灶四：脉冲圆桌会议「议而不合、签批失真、满额死锁」
- **实机现象**：
  1. **竞争式互撕与单向广播**：旧版圆桌照搬红蓝对抗话术，参会代表只顾挑刺攻击对手或各说各话，缺乏像真实科研讨论班那样“拆解他人底座技巧、指出接口拼接坑点（Seam Pitfall）、主动贡献自己未发表的辅助引理”的非零和拼图协作。
  2. **满槽位执行顺序反置导致新建合体支线流产**：当 Q1 的 3 个并发分支名额已满（`3/3`），圆桌主席同时签发“休眠 1 条老支线（`HIBERNATE`）+ 合体新开 1 条融合支线（`SPAWN_SYNTHESIS`）”时，执行器未遵循“先集中休眠腾槽、后开枝合体”的两阶段拓扑顺序，且新开融合分支被主供体学派 `>50%` 聚拢锁误伤拦截，导致最宝贵的跨脉融合流产。
  3. **主席具体意图在落盘时退化为机械套话，纪要被硬切片截断**：`record_conference_minutes` 对超出 4000 字的纪要直接做 `[:4000]` 拦腰截断，砍掉了末尾最关键的共识结论；圆桌决议传给新分支时曾丢失主席撰写的具体融合蓝图，落成一句空洞的“旁路双供体融合验证”。

#### 病灶五：微观单班岗窗口过宽（`500k`）拖慢代谢，且「37% 元反思」与「夜科学」混为一谈
- **实机现象**：`500,000` tokens 的默认有效窗口让单个节点在线存活长达数小时，后期上下文沉重、推理变慢且思维彻底固化；同时现行代码在 37% 水位把“外部专家元反思问诊”与“夜科学随机提示词”塞进同一次 `<=300` 字的仓促问答里，且漏掉了原版文献最核心的**第 11 类元反思 `Research Taste`（科研品味：拷问自己是不是在刷无聊的局部边角料）**，探索者口头应付两句后立刻回到原代码继续死磕，完全没有起到“停下写码、跳出局部吸引子、重新审视失败路径”的破局作用。

---

### 1.3 国际前沿系统的源码级启示：什么值得吸收，什么必须坚决拒绝？

在确立 `v0.3.2` 方案前，我们深入研读并横向对比了五套代表性系统的原始实现与论文源码：
1. **The Station v2**（`arXiv:2608.23691` & `arXiv:2610.08927`，本机开源仓库 `station/`）：
   - **吸收精华 ①（三维评审 + 反过度声称）**：其 `REVIEWER.md` 与 `constants.py` 强制审稿人按 **严密性（`Rigor` 1–10）、新颖性（`Novelty` 1–10）、重要性（`Significance` 1–10）** 三维打分，明确规定“特例吹成普遍定理属于严重 `Overclaiming` 必须退改”，并将剩余问题拆分为阻塞级与文末局限性。
   - **吸收精华 ②（微型论文库 `create/preview/read/survey` 与 `ARCHIVE_SURVEYOR` 铁律）**：其档案馆允许随时非阻塞发表阶段性论文，并设有专职文献综述助手，在系统提示词中焊死了一条黄金边界——**综述助手只负责全面客观梳理已有证据、引用坐标与隐含假设，绝对禁止替探索者头脑风暴新点子或下达研究指令！**
   - **吸收精华 ③（完整 11 类元反思与停码 Holiday 机制）**：其 `meta_prompts.yaml` 包含完整的 11 类认知纠偏提示（特别是第 2 类反过度声称、第 8 类逃离局部吸引子、第 11 类科研品味）；其 `Holiday` 机制通过每隔固定周期**物理锁死代码提交与发稿权限 2 个回合**，迫使智能体停手做跨学科类比与重审失败路线。
   - **坚决拒绝**：拒绝其“所有智能体随时自由读写公共水贴聊天室（Public Memory Room）”——那正是引发全群体滚雪球趋同的温床，GreatWall 坚持**平时物理隔离独思 + 按波次触发脉冲会议**的节律。
2. **Google DeepMind Quantum Swarm**（`arXiv:2611.09822`，本机 LaTeX 源码 `swarm.tex` / `collaboration.tex` / `fig_app_conference.tex`）：
   - **吸收精华（Wiki 硬账本与 Conference 五步点对点拼图协同）**：Google 将协作严格拆成两条轨道——一条是只收验证通过成果的 `Verified Wiki`（对应长城的 `L3_VERIFIED` 馆藏），另一条是展示半成品构想与接口排雷的 `Conference`。在其展示的真实突破链条中，跨团队突破靠的不是吵架，而是清晰的五步点对点接力：**① 复核他人已发表底座并抛出本队未验证新模块（标注 `UNVERIFIED`）$\to$ ② 同行认可催化剂思路并追问证明架构 $\to$ ③ 给出分块证明计划 $\to$ ④ 同行精准指出拼接进底座时的共轭恒等式坑点（Seam Pitfall）并给出修法 $\to$ ⑤ 确认采纳并回本队独立验证发表**。同时，Google 在附录中引用 **`ColMAD`（Collaborative Multi-Agent Debate）** 指出：纯零和竞争辩论会诱发“为了赢辩论而诡辩（Debate Hacking）”，必须采用非零和协作议程，并要求主席遵守 **`No Mathematical Micro-Management`（禁止数学微操，具体构造留给会后团队自己做）**。
3. **Stanford Virtual Lab**（*Nature* 2025，`zou-group/virtual-lab` 开源实现）：
   - **吸收精华（确定性议程状态机）**：其 `run_meeting` 之所以极其稳健、不跑偏，靠的不是花哨的自由群聊框架，而是极简的确定性循环：`agenda`（会议背景与硬账本）+ `agenda_questions`（3 个必答结构化问题）+ `agenda_rules`（严禁空泛套话与微操）+ 固定 2 轮发言 + 主席结构化总结。这证明我们的脉冲会议完全不需要引入臃肿的第三方聊天框架，直接在 `wave_conference_runner.js` + `wave_engine.py` 上升级议程契约即可干净落地！

---

### 1.4 `v0.3.2` 的核心设计公理与全局参数总表

综上，`v0.3.2` 在 **100% 保持 `v0.3.0` 防作弊红线与 `v0.3.1` 运维总控平面不变** 的前提下，确立四条核心设计公理：

1. **发稿非阻塞、快照自包含公理**：每一次正式观测自动冻结当次代码快照，每一次阶段性突破支持随时非阻塞切出微型论文送审，原分支不停工续推，让中央图书馆真正成为活水涌动的学术文献库。
2. **空白沙箱审真伪、全馆锚点定分量公理**：盲审官坚持“每单新建一次性空白会话、零压缩失真”；Stage 1 盲态实跑定 `Rigor`，Stage 2 注入全馆摘要锚点定 `Novelty` 与 `Significance`，将低重要性边角料物理分流至 `MARGINAL_NOTE`，从源头掐断路灯效应。
3. **脉冲拼图协作、散会伴随执笔公理**：脉冲会议归属图书馆工程统一治理，参会者为各支线最近一代**已封存伴随助手**（绝不拉拽正在写码的探索者，慢支线派上代封存伴随参会）；上半场做非零和点对点排雷搭桥，下半场由主席做宏观休眠/融合/开枝/双模收敛决断；散会后由**下一代伴随助手**自主消化纪要并写入行前看板。
4. **中段强制停码破局公理**：单班岗窗口收紧至 `360k` tokens；37% 专注 11 类外部专家元反思（含科研品味拷问），52% 物理锁死写码与评测工具 2 回合开展夜科学发散并立下 1 个可证伪赌注，在 52%–70% 立即实测兑现。

为确保主手册与全套 7 份 `agent_kb` 文档零偏差对齐，特锁死 **`v0.3.2` 全局权威参数与规模锚点总表**：

| 维度 | 权威设定值（`v0.3.2` 唯一口径） | 说明与约束位置 |
| :--- | :--- | :--- |
| **标准角色数 / 内核窄工具数** | **10 个角色 / 53 个内核 MCP 窄工具**（另加宿主 `chief_watchdog_status` 共 54 个） | 单一真源 [`tool_registry.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/tool_registry.py)，`CONTRACTS_SCHEMA_VERSION = "0.3.2"` |
| **SQLite 物理表规模** | **33 张核心物理表 + 2 张 FTS5 全文表 + 2 个只读视图 + 4 条硬触发器** | `v0.3.1` 32 张表基础上新增第 33 表 `internal_survey_requests` 及视图 `v_library_mini_papers_catalog` |
| **单班岗默认有效窗口上限** | **`360,000` tokens**（`W = min(360000, 模型物理窗口)`，支持配置覆盖） | 替代原 `500,000`，加快代际新陈代谢，抑制长上下文注意力衰减 |
| **单班岗四段式时钟水位** | **`0%` 发车 $\to$ `37%` 11 类元反思 $\to$ `52%` 停码夜科学绿洲 $\to$ `70%` 两步交班** | 37% 解锁内藏与院内 `survey`；52% 只读锁 2 回合落 `holiday_bet_json`；70% 封存交班 |
| **37% 问诊轮次与字数硬限** | **`<= 2` 轮对话，每轮回答 `<= 500` 字**，从 11 类元反思中对症选 `1–2` 类 | 移除旧版强制必选第 7 类硬编码及夜科学混杂，放宽原 `300` 字过窄上限 |
| **行前看板 / 交班手稿字数硬限** | 行前看板五段总长 **`<= 3600` 字**；70% 交班 A+B+遗嘱总长 **`<= 5000` 字**（`mechanism_summary < 100` 字） | 数据库 `CHECK(total_chars <= 3600)` 与 `submit_node_handoff` 校验 |
| **子题总览 / 院内专题综述 / 圆桌纪要** | 子题总览核心四栏 **`<= 4000` 字**（独立 `marginal_notes_md <= 1500` 字）；院内专题综述 **`800–4000` 字**；圆桌纪要 **`<= 6000` 字** | 超限一律返回结构化精简提示（`ERR_INVALID_INPUT`），**严禁后台静默切片截断** |
| **盲审三维打分与馆藏三档分层** | `rigor_score` / `novelty_score` / `significance_score`（均 **1–10 整数**），`overall_score`（**1.0–10.0**） | `publish_tier`：`'BASELINE_UPDATE' \| 'VERIFIED_INCREMENTAL' \| 'MARGINAL_NOTE'` |
| **脉冲会议第 4 拍 7 类宏观动作** | `HIBERNATE`, `SPAWN_SYNTHESIS`, `OPEN_NEW_BRANCH`, `PROTECT`, `DISCRIMINATOR`, `CONVERGE_SUBPROBLEM`, `PAUSE_FOR_HUMAN` | 执行器严格按 **Phase 1 腾槽 $\to$ Phase 2 合体/开枝 $\to$ Phase 3 工单/双模收敛** 顺序落地 |

---

## 第 2 章：中央图书馆重塑（上）——非阻塞微型学术论文库、观测代码快照解耦与院内专题综述员

### 2.1 打破“图书馆休克”双锁：观测瞬间轻量代码快照与默认非阻塞快照投稿

要让图书馆发挥全院知识中枢的作用，第一步就是把第三轮实验里查明的“0 观测绑入交班”和“送审即停工”两把错锁彻底解开。

#### 改造一：每条正式观测永久绑定自身的不可变轻量代码快照（`frozen_code_snapshot_path`）
- **问题复盘**：旧版只在跑评测时计算了 `candidate_entry_sha256` 和 `tools_dir_sha256` 两个哈希值，却没有把当时的脚本存下来；等到几个小时后 70% 交班时，再去检查当前工作目录的 `tools/` 哈希是否没变。这等于惩罚探索者在主实验之后继续写任何辅助分析或可视化脚本。
- **`v0.3.2` 精确机制**：
  1. 当探索者调用 `run_isolated_eval(tier='official' | 'heavy')` 执行正式评测并生成 `obs_id` 时，评测执行器 [`isolated_runner.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/evaluators/isolated_runner.py) 在隔离沙箱起跑的同一瞬间，将当次被测入口文件（`artifact_rel_path`）及本地 `tools/` 源码目录（排除 `__pycache__`、`.git` 及超体积临时缓存，单次快照上限 `10 MB`）原子拷贝至插件数据区只读快照目录：
     `$PLUGIN_DATA/workspaces/<ws_hash>/eval_artifacts/<obs_id>/code_snapshot/`，并将绝对路径写入新增列 `observations.frozen_code_snapshot_path`。
  2. **交班与投稿彻底摆脱目录连坐**：在 70% 交班（`submit_node_handoff`）或提交微型论文时，只要所声明的 `obs_id` 确属本节点或本血统祖先合法产出的有效收据（`obs_status IN ('VALID_PASS', 'MEASURED_REJECTION', 'VALID_UNDECIDED')`），**无论探索者后来在工作目录里又新增或修改了多少其他脚本，该 `obs_id` 均可 100% 合法绑定！**
  3. **盲审复验零失真挂载**：当盲审官在 Stage 1 复核该稿件时，`get_blind_manuscript` 不仅把稿件当前主候选文件拷入盲审沙箱，还会把所绑定的每条 `[Obs###]` 对应的 `frozen_code_snapshot_path` 只读挂载到盲审沙箱的 `obs_snapshots/<obs_id>/` 下，盲审官一眼就能核对当时跑出这组数据的精确源码，丝毫不怕后续改码干扰。
  4. **人工改码防伪红线依然严守**：`lineage_nodes.artifact_dirty_since_last_obs = 1` 仅拦截“人类接管手工改了代码后，一次正式评测都没重跑，却试图把未测新代码当作 `MEASURED` 成果声称”的行为；历史已产出的真实 `[Obs###]` 仍可诚实绑定其旧快照，绝不冤枉合法实验。

#### 改造二：默认非阻塞快照投稿（`non_blocking = 1`）——边发阶段论文、边继续深挖
借鉴 The Station 的 Archive 论文流与现代预印本/期刊异步审稿制度，`v0.3.2` 将“向图书馆投递论文”从沉重的“全支线停工大考”升级为轻盈的**非阻塞快照投稿（Non-blocking Snapshot Publication）**：

```mermaid
sequenceDiagram
  participant EXP as 探索者 (Node G_k)
  participant COMP as 伴随助手 (70% 交班)
  participant DB as SQLite 审稿与派工内核
  participant NEXT as 下一代节点 (Node G_{k+1})
  participant VER as 独立盲审官 (空白沙箱)

  EXP->>COMP: 到达 70% 水位，已证出阶段主引理并绑好 [Obs-015]
  COMP->>DB: submit_node_handoff(manuscript_submissions=[{title, abstract_md, claim_and_proof_md, bound_obs_ids, non_blocking: true}], recommended_triage={CONTINUE})
  DB->>DB: 1. 切出不可变代码与证明快照入队 review_queue(source_type='SNAPSHOT_MANUSCRIPT', non_blocking=1)
  DB->>DB: 2. 原分支绝不锁入 PENDING_REVIEW！当场派生 Node G_{k+1} 继续攻关后续难点
  par 分支不停工继续探索
    DB->>NEXT: 启动 G_{k+1} (PRE_SPAWN 看板注明“引理X已送审，本代继续推无界情形”)
  and 后台并行独立两阶段盲审
    DB->>VER: 拉起一次性空白沙箱审阅该快照稿件
    VER->>DB: Stage 1 (Rigor) -> Stage 2 (Novelty & Significance)
    alt 录用 (ACCEPT / ACCEPT_NARROWED)
      DB->>DB: 写入 L3_VERIFIED 微型论文，全院 37%+ 可读可引
    else 退修 (REVISE)
      DB->>DB: 将审稿修改意见追加至该分支当前最新节点的 pending_review_feedback_json
    end
  end
```

- **投递入口统一与平滑兼容**：
  - 在 `submit_node_handoff` 中提供语义清晰的 **`manuscript_submissions`** 数组参数（同时 100% 保留旧参数名 `local_lemma_submissions` 作为向后兼容别名，并在工具说明中直接附上完整 JSON 填写示例，彻底消灭猜字段名报错！）；
  - 每篇投稿支持显式指定 `non_blocking: true`（默认值）：内核立即把证明全文、声明引用的前序条目 `declared_citations`、绑定的 `bound_obs_ids` 及对应快照封入 `review_queue(source_type='SNAPSHOT_MANUSCRIPT', non_blocking=1)`，而原分支按 `ROUTINE_CONTINUATION` 正常续生下一代节点，**实现“零等待流水线科研”**；
  - 仅当某条分支确认整道题已经彻底做完、无需再派下一代探索时，才使用阻塞式终稿送审（`LEVEL_1` / `non_blocking=false`），分支进入 `PENDING_REVIEW` 静候终判。
- **异步退修意见的精准回流**：
  如果非阻塞投出的快照稿被盲审官判为 `REVISE`，内核绝不会粗暴打断正在跑的新一代探索者，而是将结构化审稿意见追加到该分支当前活跃/待生节点的 `pending_review_feedback_json` 列（同时通过 `DELIVER_BRANCH_NOTE` 温和提示或留待下一代 `0% PRE_SPAWN` 伴随助手读取），由伴随助手自主决定在下一班看板中安排补洞重投。

---

### 2.2 馆藏微型学术论文（Archive Mini-Paper）标准规格：署名、谱系、引文网与公开审稿附页

在 `v0.3.2` 中，每一条写入 `internal_research_ledger` 的记录不再是一段孤立的字符串，而是一篇五脏俱全、可溯源、可互引、带同行评议分数的**馆藏微型学术论文（Archive Mini-Paper）**。其完整结构如下：

| 论文分区 | 数据库存储字段 | 谁来填写 / 核验 | 核心作用 |
| :--- | :--- | :--- | :--- |
| **元数据与血统署名** | `entry_id` (`L3-001` / `L2-001`), `question_id`, `author_node_id`, `author_branch_id`, `author_family_id`, `tags_json`, `verified_spec_revision` | 内核根据送审单 `source_node_id` 自动溯源写入（不可伪造） | 让后来的探索者、综述员与脉冲会议主席一眼看清该成果出自哪个方法学派与哪条支线，支撑跨学派正交查重与贡献归因 |
| **标题与结构化摘要** | `title`, `abstract_md`, `exact_verified_scope_md`（或 `exact_refuted_scope_md`） | 投稿人初拟，盲审官 Stage 2 终审定稿 | 供 `query_library_catalog`（相当于 `preview`）高速浏览，强制写明**精确前提条件与不适用边界** |
| **引用网络与实证收据** | `cited_entries_json`（如 `["L3-001", "R002"]`）, `bound_obs_ids_json`（如 `["obs_q1_015"]`） | 投稿声明 + 内核核验，落库时同步写入 `epistemic_edges` | 构建院内知识演化 DAG；若某篇前置 `L3` 因题面口径修订失效，顺着引用边自动标出受影响下游论文 |
| **正文（证明与核心算法）** | `body_proof_or_code_md` | A 栏自包含推导、定理证明与脱敏核心代码 | 供 `get_library_entry`（相当于 `read`）全文精读与站在前人肩膀上直接复用 |
| **三维同行评审卡与附页** | `rigor_score`, `novelty_score`, `significance_score`, `overall_score`, `publish_tier`, `reviewer_comment_md` | `library_verifier` 两阶段独立评定写入 | **随正文公开展示**！后人读论文时不仅看到作者怎么说，还能直接读到盲审官指出的局限性与含金量打分 |

---

### 2.3 补齐 `preview / read / create / survey` 四大能力：零外网院内专题综述员（`Archive Surveyor` 模式）

对照一流科研文献库的四项基本原语，GreatWall 中央图书馆在 `v0.3.2` 形成完整闭环：
1. **`create`（发表）**：`submit_node_handoff(manuscript_submissions=[...])` 非阻塞快照投稿 $\to$ 两阶段三维盲审入馆；
2. **`preview`（速览目录卡）**：`query_library_catalog`（升级返回每篇论文的三维评分 `[R:9 N:8 S:9 | BASELINE_UPDATE]`、所属学派 `author_family_id`、引用列表与精确成立域，每张卡 `<= 350` 字，按 `significance_score DESC, overall_score DESC` 优先排序，`MARGINAL_NOTE` 默认折叠在末尾）；
3. **`read`（精读全文）**：`get_library_entry`（返回完整证明/代码正文 + 盲审官公开评语 `reviewer_comment_md` + 绑定观测摘要，并自动记录 `READ` 认知边）；
4. **`survey`（按需定制院内专题文献综述）**：全新推出 **`request_internal_survey` $\to$ `library_chronicler`（`Archive Surveyor` 模式）$\to$ `get_internal_survey_report`**！

#### 为什么必须由 `library_chronicler` 承担院内专题综述，而绝不能交给 `external_surveyor`？
这是一个关乎科研防作弊底线的架构区分：
- **`external_surveyor`（外藏采编员）** 是全院**唯一允许联网**的角色。为了防止它把本院正在攻关的内部解法或题面机密拼进搜索引擎 Query 泄露出去，或者搜到现成赛题答案直接灌回院内，它在数据库权限层被物理禁止读取任何 `internal_research_ledger`、`observations` 或分支手稿。
- **`library_chronicler`（内藏综述与编纂官）** 则是**绝对零外网、零代码执行权限**的纯院内学者。它原本只在波次圆桌会后被唤醒写一篇全题概览；平时完全空闲。让它在日常探索期间兼任按需响应的 **院内专题综述员（`Archive Surveyor`）**，既 100% 严守了内外藏物理隔离墙，又完美盘活了图书馆编制！

#### 院内按需专题综述的端到端异步工作流与「铁律护栏」
1. **发起请求（非阻塞秒返）**：
   - 已过 37% 问诊解锁的 `explorer`、任意阶段的 `lineage_companion`、以及 `gw_chief` 均可调用 `request_internal_survey(question_id, query_md, focus_scope)`（例如：*“汇总 Q1 目前所有关于无界凸多边形极射线退化的 L3/L2 结论、涉及的 [Obs] 反例数值以及各篇审稿附页指出的未覆盖假设”*）。
   - **防滥用配额**：每个探索节点单班岗限提 `2` 次院内综述请求；相同子题高度重合的 `PENDING` 请求支持合并返回。
   - 内核写入第 33 张表 `internal_survey_requests(survey_req_id, question_id, requester_role, requester_node_id, query_md, status='PENDING')`，并同事务向 `runtime_effects` 投递一条 `kind='RUN_INTERNAL_SURVEY'` 副作用，立即向调用者返回 `survey_req_id`（探索者无需原地干等，可继续手头推演或阅读其他条目）。
2. **一次性零外网综述会话精读编纂**：
   - Node 宿主后台消费 `RUN_INTERNAL_SURVEY`，拉起一个干净的短事务 `library_chronicler` 会话。
   - 综述员先调用 `get_internal_survey_task(survey_req_id)` 获取请求详情、该子题（或跨子题）全量馆藏微型论文目录卡、公开死胡同雷达及有效观测摘要，再按需调用只读工具精读最相关的几篇 `L3/L2` 原文与审稿评语，最后调用 `publish_internal_survey_report(survey_req_id, report_md, cited_entry_ids, cited_obs_ids)` 落库结案（篇幅 `800–4000` 字）。
3. **自动送达与拉取阅读**：
   - 报告生成后，若请求方会话仍在线，宿主在下一步上下文温和提示 *“[图书馆专题综述已送达] `isurv_xxx` 已完成，可调用 `get_internal_survey_report` 查阅”*；若原节点已交班，下一代 `0% PRE_SPAWN` 伴随助手的上下文包会自动附带该报告供写看板使用。
4. **焊死在提示词与结构校验中的「Archive Surveyor 三不铁律」**（直接吸取 Station `ARCHIVE_SURVEYOR.md` 精髓）：
   - **一不代出新点子**：严禁在综述报告中头脑风暴未验证的新解法或替探索者设计下一步算法；
   - **二不下达行政指令**：严禁命令探索者“你应该走 A 路线放弃 B 路线”；
   - **三不无据断言**：报告中的每一条事实陈述必须精确锚定馆藏编号（`[L3-###]`、`[L2-###]`、`[R###]` 或 `[Obs-###]`），客观呈现“哪些已被确证、哪些已被证伪、不同论文之间存在什么未弥合的前提缝隙”。

---

## 第 3 章：中央图书馆重塑（中）——空白沙箱两阶段三维盲审与全馆锚点防路灯机制

### 3.1 为什么绝不设立“常驻记忆盲审官”或拉盲审官上圆桌？——空白沙箱 + 锚点注入原则

在讨论如何让盲审官评判“新颖性（Novelty）”与“重要性（Significance）”时，一个极易踩中的工程陷阱是：*“要不要保留同一个常驻盲审官会话让它一直审遍所有稿子，并把它拉进脉冲圆桌跟各分支辩论？”*

经过严密的上下文工程推演，我们**坚决否决“常驻有状态盲审官”**，继续坚持 **「每张审稿单新建一次性无状态 `library_verifier` 会话 + 现建现删空白沙箱」**，原因有三：
1. **常驻会话必遭上下文压缩（Compaction）污染**：审过五六篇包含大量公式和报错日志的稿件后，常驻会话一旦触发自动摘要压缩，早期论文的精确前提条件就会变成模糊印象，直接导致误判漏判；
2. **先入为主破坏 Stage 1 双盲公正性**：如果盲审官脑子里装满了上一场圆桌吵架的门派偏见，看到类似代码风格就会未审先判；
3. **解盲横审所需的“全院视野”，靠数据库确定性组装一份 2000–3000 字的《全馆摘要与评分锚点包》在 Stage 2 精确注入，远比靠不可控的聊天残留记忆精准百倍！**

---

### 3.2 Stage 1（盲态实跑验真）：评定严密性（`Rigor` 1–10）与反过度声称（Anti-Overclaim）硬法则

当 `library_verifier` 调用 `get_blind_manuscript(review_id)` 进入第一阶段时，它看不到作者是谁、看不到馆内已有其他论文，面前只有**完全匿名的 A 栏客观证明/构造、脱敏候选代码、以及系统直接从数据库 `observations` 表提取的真实评测输出与 `frozen_code_snapshot_path` 只读快照**（系统数据库真值优先级绝对高于稿件自述）。

盲审官在空白沙箱中亲手跑探针、造极端反例、逐行核查逻辑链，并在调用 `submit_stage1_blind_ledger` 永久锁定第一阶段账本时，必须给出 **`rigor_score`（1–10 整数）** 与四态裁决（`PASS` / `PARTIAL_PASS` / `REVISE` / `REFUTED`）：

- **`rigor_score` 刚性评分锚点**：
  - **`9–10` 分（铁证无瑕）**：逻辑推导每一步充要/充分性严丝合缝，显式列清所有退化边界并逐一闭合，沙箱独立复跑与边界压力探针 100% 吻合，零未声明假设。
  - **`7–8` 分（主干严密）**：核心定理与算法构造严格成立且经独立实跑验证，仅存在不影响结论有效域的表述瑕疵或已诚实声明的局部适用范围限制（达到 `L3_VERIFIED` 准入底线：`rigor_score >= 7`，或降级收编局部引理时该局部引理本身 `rigor_score >= 7`）。
  - **`5–6` 分（存在缺口或过度声称）**：主干思路合理，但关键步骤跳步、隐含了未证明的正则性假设、数值实验样本单一未覆盖病态边界，或**把仅在子域成立的结果声称为全局通解**。
  - **`1–4` 分（逻辑断裂或实测证伪）**：核心推导存在致命错误、循环论证、偷换概念、硬编码作弊（触发 `EXPLOIT` 工单），或被盲审官当场构造反例击穿。
- **反过度声称铁律（Zero-Tolerance for Overclaiming）**：
  吸收 Station 审稿准则——凡稿件标题或主结论声称解决了一般情形 $P$，但证明或实验仅覆盖了特例 $P_0 \subsetneq P$（例如仅对有界多边形证毕却声称任意凸集成立）：
  - 若特例 $P_0$ 本身的证明完整达到了 `rigor_score >= 7`，盲审官在 Stage 1 **严禁判 `PASS`**，必须判 **`PARTIAL_PASS`（局部严密、主声称越界）**，强制进入 Stage 2 执行 `ACCEPT_NARROWED`（把特例 $P_0$ 削足适履收编为 `PARTIAL_OR_LEMMA`，同时将越界部分记入 `L2_FAILURE_RECORD` 排雷雷达）；
  - 若连特例 $P_0$ 都未闭环，一律判 **`REVISE`** 退回补证。

---

### 3.3 Stage 2（解盲全馆横审）：注入《全馆摘要锚点包》，评定新颖性（`Novelty`）与重要性（`Significance`）

一旦 Stage 1 锁定为 `PASS` 或 `PARTIAL_PASS`，盲审官调用 `get_unblinded_manuscript_and_peers(review_id)` 进入第二阶段解盲横审。此时，Python 内核自动从数据库实时拼装一份零噪声的 **《全馆摘要与评分锚点包（ peer_calibration_pack ）》** 返回给盲审官：
1. **子题原始目标与当前生效题面口径**（`goal_and_completion_md` + `latest_ruling_summary_md`）；
2. **本题全部现存有效 `L3_VERIFIED` 论文的结构化清单**（含每篇的 `entry_id`、标题、成立域 `exact_verified_scope_md`、所属学派 `author_family_id`、以及历史三维评分 `[R, N, S]` 作为跨期打分标尺，防止分数通货膨胀！）；
3. **本题当前活跃的承重级悬赏缺口列表**（`open_lemma_gaps WHERE status='OPEN' AND gap_tier='LOAD_BEARING'`）与排雷视图摘要。

对照这份全馆全景账本，盲审官在 `submit_stage2_unblind_verdict` 中独立评定另外两个关键维度：

| 维度 | 评分范围 | 评分锚点标准（1–10 整数） | 硬性治理后果（防重复、掐路灯） |
| :--- | :---: | :--- | :--- |
| **新颖性 (`novelty_score`)** | `1–10` | **9–10**：开辟全新正交方法学派或引入意想不到的关键构造/不变量；<br/>**6–8**：在已有框架上攻克了此前未覆盖的重要新子域（如从有界推广到无界）或给出本质更简洁的证明；<br/>**4–5**：在已知路线上的常规引理推进；<br/>**1–3**：结论与馆藏已有 `L3` 完全等价/被包含，且证明长度或计算复杂度未实现 $\ge 20\%$ 实质精简。 | **查重拒稿闸门**：凡 `novelty_score <= 3` 且无实质精简，强制裁定为 **`REJECT_DUPLICATE`**（状态置为 `CLOSED_DUPLICATE`）：既不写入 `L3` 造成馆藏注水，也不冤枉写入 `L2` 错误库，直接结案释放审计注意力！ |
| **重要性 (`significance_score`)** | `1–10` | **9–10**：直接达成全题 `FULL_GOAL`，或攻克卡住多条支线的承重级核心瓶颈/关键等价归约；<br/>**6–8**：构成通往终局不可或缺的实质性拼图模块（如主定理的一半充要方向、关键普适反例障碍）；<br/>**5**：有用的辅助工具引理；<br/>**1–4**：**典型路灯边角料**——仅针对零测度退化单点、极端数值浮点容差微调、或已被主定理自然涵盖的琐碎特例。 | **防路灯物理分流闸门**：凡 `rigor_score >= 7` 但 **`significance_score <= 4`**，即使逻辑无懈可击，内核也**强制覆写其 `publish_tier = 'MARGINAL_NOTE'`（边缘技术注记）**！ |

综合总分由内核按确定性加权公式自动计算落库（杜绝心算偏差）：
$$\text{overall\_score} = \text{round}\!\left(0.40 \times \text{rigor\_score} + 0.25 \times \text{novelty\_score} + 0.35 \times \text{significance\_score},\; 1\right)$$

---

### 3.4 三档发表分层（`MARGINAL_NOTE` 物理分流）与剩余缺口二分法（承重级 vs 改良级）

正是通过三维评分，中央图书馆建立起两道扼杀“路灯效应”的制度大坝：

1. **馆藏三档分层治理（`publish_tier`）**：
   - **`'BASELINE_UPDATE'`（刷新全题最佳主干基线）**：要求 `rigor_score >= 7` 且 `significance_score >= 7`，并且实质推进了全题完成度或主指标；更新 `subproblem_runtime_state.baseline_entry_id`。
   - **`'VERIFIED_INCREMENTAL'`（确证核心增量拼图）**：要求 `rigor_score >= 7` 且 `significance_score >= 5`；进入《子题全局总览》第 2 栏核心引理树，供各支线组装调用。
   - **`'MARGINAL_NOTE'`（边缘技术注记，`significance_score <= 4`）**：保留在数据库中备查，但**① 绝不刷新子题基线；② 绝不进入《子题全局总览》核心四栏；③ 严禁触发任何新的悬赏缺口或分支裂变；④ 当同一子题连续产出 `>= 2` 篇 `MARGINAL_NOTE` 且无核心进展时，调度快照自动亮起 `STREETLIGHT_WARNING` 路灯告警，提示圆桌主席收拢或止盈！**
2. **剩余问题强制二分法（防止改良瑕疵变成全院死磕黑洞）**：
   盲审官在撰写公开审稿评语 `reviewer_comment_md` 时，必须把稿件尚未解决的问题严格二分为两类：
   - **承重阻塞级缺口（`LOAD_BEARING`）**：不补上这一步，子题的核心目标（`goal_and_completion_md`）在数学或工程上就根本不成立。**唯有此类缺口**才允许留在或写入 `open_lemma_gaps(gap_tier='LOAD_BEARING')` 面向全院悬赏。
   - **锦上添花改良项（`IMPROVEMENT`）**：诸如常数因子还能再紧一点、浮点容差从 $10^{-9}$ 推到 $10^{-13}$、极个别零测度退化情形的优雅化表述。此类事项**只许写在论文末尾的 `reviewer_comment_md`（`Limitations` 段落）供终稿诚实说明，严禁注册为悬赏缺口！**

---

## 第 4 章：中央图书馆重塑（下：核心攻坚）——脉冲式同行拼图工作坊、三阶段无损执行与双模收敛

> **架构归属说明**：在 GreatWall `v0.3.2` 中，**波次脉冲会议（Wave Conference）正式统一纳入《图书馆工程》管辖**。原因在于：图书馆掌握着全院唯一的跨分支公共真相（已审微型论文库、三维评分账本与子题总览），脉冲会议本质上就是**以图书馆硬账本为基座、召集各谱系封存伴随代表开展阶段性知识对齐、同行接口排雷与宏观战略收敛的学术研讨会**。

### 4.1 为什么不建常驻水贴论坛，也不搞零和红蓝互撕？——脉冲工作坊的定位与职责分工

在敲定脉冲会议的代码实现前，我们先回答四个最关键的架构边界问题：

1. **为什么坚持“脉冲会议制”，不搞常驻公共聊天室？**
   科学突破需要**长时间互不打扰的深潜异质探索（Divergence）**与**短促高密度的跨路线碰撞（Convergence）**交替律动。常驻论坛会让智能体每写几行代码就去刷帖跟风；而每隔一波节点交班才触发一次的脉冲会议，既保住了平时各分支在独立 Worktree 里的纯粹性，又能在关键节点打破信息孤岛。
2. **为什么参会者必须是“最近一代已封存的 `lineage_companion`”，绝不拉 `explorer`？慢分支怎么办？**
   - 一线 `explorer` 正在自己的局部代码上下文里专心推演，既无跨分支视野、更不该被外部争论污染上下文；
   - `lineage_companion` 本就是微观层负责管理探索者上下文的“学术秘书兼领队”，刚在 70% 交班时提炼完本支线的客观事实（A 栏）与未验证构想（B 栏）。
   - **慢分支的优雅处理**：当某道子题触发波次圆桌（如累计完成 3 个节点）时，若分支 A、B 刚交班封存，而分支 C 的第 2 代探索者还在跑实验未到 70%——系统**绝不强行中断分支 C 在跑的探索者**，而是直接自动抽取分支 C **上一代已封存节点（第 1 代）的伴随数据快照**新建一次性只读参会会话代表 C 出席！由于已封存节点的 `briefing_sealed_at IS NOT NULL` 受数据库触发器硬锁保护，且参会态物理卸载了写看板与交班工具，**参会过程对在跑分支实现 100% 零打断、零污染**。
3. **参会阵容还有谁？要不要再加人？**
   不需要拉盲审官（它的严谨观点已经以三维分数和 `reviewer_comment_md` 附在每篇馆藏论文上了）。最精干高效的参会阵容正是 **`N` 名活跃支线封存伴随代表 + `1` 名内藏综述官（`library_chronicler`，第 3 拍介入客观记账分栏）+ `1` 名圆桌主席（`conference_chair`，第 2 拍提炼纪要、第 4 拍宏观拍板）+ 人类 PI（可选递交特邀议题或在 `WAVE_CONFIRM` 下落签）**。
4. **为什么从“红蓝零和辩论”升级为“非零和同行拼图工作坊（`ColMAD` × Google 五步法）”？**
   在旧版零和辩论提示词下，为了防止自己分支被休眠，代表们要么夸大自家进度，要么死抠对手的零测度瑕疵（这正是把全院推向路灯效应的帮凶！）。在 `v0.3.2` 中，我们明确向所有参会代表宣告：**上半场同行工作坊不直接决定谁死谁活，核心使命是对照整道题的完成判据做“拼图对齐与接口排雷（Seam Critique & Module Sharing）”**。

---

### 4.2 四拍制脉冲会议全流程（`ColMAD` 非零和议程 × Google 五步点对点回复链 × 总览双栏隔离）

我们直接借鉴 Stanford `virtual-lab` 的确定性议程编排器与 Google DeepMind `Quantum Swarm` 的五步点对点回复链，在现有 [`wave_conference_runner.js`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/dsh_plugin/lib/orchestrator/wave_conference_runner.js) 与 [`wave_engine.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/control_plane/wave_engine.py) 上构建零脆弱依赖的**四拍制脉冲会议状态机**：

```mermaid
flowchart LR
  B1["第 1 拍: ASSEMBLING<br/>Python 确定性组装硬账本<br/>+ 3问结构化议程 agenda_json<br/>+ 路灯告警检测"] --> B2R1["第 2 拍 R1: PROPOSE_AND_SELF_AUDIT<br/>各脉亮已绑证据真底座<br/>+ 自曝失效边界<br/>+ 抛 UNVERIFIED 可嫁接模块"]
  B2R1 --> B2R2["第 2 拍 R2: 点对点回复链<br/>强制 target_node_ids 非空<br/>CRITIQUE_SEAM / ENDORSE_AND_OFFER<br/>WARN_STREETLIGHT / CONFIRM_TAKEAWAY"]
  B2R2 --> B2M["主席汇总纪要 minutes_md (<=6000字)<br/>内核自动分拣各脉 peer_takeaways_json"]
  B2M --> B3["第 3 拍: SURVEY_REFRESHING<br/>综述官刷新 <=4000字核心四栏总览<br/>边角吐槽强制隔离进 marginal_notes_md"]
  B3 --> B4["第 4 拍: ADJUDICATING<br/>主席严禁数学微操，签发宏观动作<br/>三阶段执行器: 先腾槽 -> 后合体开枝 -> 双模收敛"]
```

#### 第 1 拍（`ASSEMBLING`）：Python 确定性生成「硬账本 + 三问议程包（`agenda_json`）」
开会前不调大模型，由 Python 内核在 `<50ms` 内直接查询 SQLite 生成不可篡改的会议案卷：
- **客观硬账本**：各参会分支最新封存节点的 A 栏、绑定的真实 `[Obs###]` 通过率与耗时、该题所有已发表微型论文的 `[Rigor, Novelty, Significance]` 分数与成立域、当前剩余承重缺口 `open_lemma_gaps(LOAD_BEARING)`、以及**路灯监测指标**（如近 2 波是否连续产出 `MARGINAL_NOTE`、各分支方法学派重合度、距离 `FULL_GOAL` 还差哪几块承重拼图）。
- **`virtual-lab` 式三道必答议程问题（`agenda_json.questions`）** + 人类可选特邀议题（`human_agenda_md`）：
  1. *【拼图覆盖核对】* 对照题面完成判据，馆内已有 `L3` 与本波各脉实证结果加起来已经严密覆盖了哪些子域？还剩哪个**真正承重（Load-Bearing）**的未解缺口？
  2. *【接口排雷与嫁接】* 如果要把他脉的某个引理/算子嫁接到本脉主干上，接口处（前提假设、坐标系、退化边界）会在哪里断裂（Seam Pitfall）？具体该如何修补？
  3. *【反路灯自省】* 当前是否有支线正在零测度边角料或低 `Significance` 细节上空耗算力？是否已具备多篇 `L3` 组合完备收敛或饱和止盈的条件？

#### 第 2 拍（上半场：`ROUND_1_CRITIQUE` $\to$ `ROUND_2_REBUTTAL` $\to$ 纪要归集）：点对点同行工作坊
升级 `submit_conference_statement` 工具契约，将散漫发言变成高信噪比的点对点结构化交锋：
- **Round 1（`speech_act = 'PROPOSE_AND_SELF_AUDIT'`，并发执行）**：
  每名参会伴随代表同时阅读第 1 拍硬账本，提交 3 项结构化内容（单条 `<= 1200` 字）：
  1. **本脉实证底座**：仅限绑定了 `[Obs###]` 或 `[L3-###]` 的硬结果；
  2. **诚实自曝边界（Self-Audit）**：明确写出本脉方法在哪里会失效或卡壳（严禁隐瞒短板）；
  3. **半成品构想与可贡献组件**：抛出尚未完全证完但可供同行复用的模块（系统强制打上 `[UNVERIFIED]` 标签，对应 Google 图示中的虚线框提案）。
- **Round 2（点对点强制回复链，并发执行）**：
  每名参会代表完整读到全员 Round 1 发言后，**当参会分支数 $\ge 2$ 时，内核硬校验 `target_node_ids` 必须非空（彻底消灭自顾自广播）**，并从四类协同动作中显式选择 `speech_act`（可组合点名回应多位同行）：
  - **`CRITIQUE_SEAM`（接口排雷）**：精准指出对方某步推导或模块拼接时的前提漏洞/反例坑点，并附上建设性修法建议（如 Google 案例第 4 步）；
  - **`ENDORSE_AND_OFFER`（背书与搭桥）**：确认对方思路可行，主动提供本脉某段代码/引理与之拼装；
  - **`WARN_STREETLIGHT`（路灯吹哨）**：有理有据指出某项争论属于非承重边角料，建议降为文末注记停止死磕；
  - **`CONFIRM_TAKEAWAY`（本脉采纳确认）**：明确登记本支线下一代准备吸收验证哪位同行的哪条建议。
- **主席落盘纪要与内核自动提取分脉备忘**：
  - `conference_chair` 调用 `record_conference_minutes(conference_id, minutes_md)`，上限从 `4000` 字提升至 **`6000` 字**；若超出 `6000` 字，内核返回 `ERR_INVALID_INPUT` 明确提示当前字数要求主席精简重交，**彻底废除旧版 `[:4000]` 静默拦腰截断代码**！
  - 在同一事务内，Python 内核根据 Round 1/2 的 `target_node_ids` 引用图，自动为每条参会分支生成一份专属的 **`peer_takeaways_json`**（包含“同行对你指出的接口坑点”与“你确认采纳的搭桥建议”），同时写进 `wave_conferences.peer_takeaways_json` 与该分支待续班交接槽。

#### 第 3 拍（`SURVEY_REFRESHING`）：综述官物理隔离“承重缺口”与“边缘吐槽”
`library_chronicler` 读取最新馆藏与刚出炉的圆桌纪要，调用升级后的 `publish_living_survey`：
- **核心四栏（`total_chars <= 4000` 字）**：第 1 栏当前最佳基线与仪器、第 2 栏核心 `L3` 引理拼图树（仅含 `BASELINE_UPDATE` 与 `VERIFIED_INCREMENTAL`）、第 3 栏硬证伪排雷雷达、第 4 栏 **`sec4_explicit_gaps_md`（硬规约：只准收录阻断题面完成判据的 `LOAD_BEARING` 承重缺口！）**；
- **新增独立附栏 `marginal_notes_md`（`<= 1500` 字，不占核心 4000 字额度）**：所有 `MARGINAL_NOTE` 级论文以及圆桌上被吹哨识别出的零测度退化细节、浮点微调争议，统一收容进此栏，并在顶部自动加盖系统警示印章：`[系统禁令：以下条目属非承重边缘注记，严禁后勤据此新开分支，严禁探索者将其列为主攻目标]`。

#### 第 4 拍（下半场：`ADJUDICATING`）：主席严守“禁止数学微操”，签发宏观战略决断
`conference_chair` 读取刚刷新的分栏总览后，调用 `submit_conference_verdict(conference_id, actions, rationale_md)`。
- **主席铁律（`No Mathematical Micro-Management`）**：主席**严禁**替探索者编写具体数学证明步骤或指定微观参数取值，只基于三维得分、路线正交性与槽位配额做出**宏观组织决断**：
  1. **收拢腾槽（`HIBERNATE`）**：休眠长期卡在低 `Significance` 边角料或路线完全同质化的冗余分支；若该分支手头有未发表的闪光局部引理，勾选 `salvage_audit: true`；
  2. **跨脉嫁接合体（`SPAWN_SYNTHESIS`）**：当上半场工作坊明确浮现出“A 脉主框架 + B 脉关键引理/算子”互补方案时，指定 `primary_node_id`、`secondary_node_id` 与清晰的**宏观嫁接目标说明 `synthesis_goal_md`**（审批卡与执行器读取同一字段，彻底消灭套话覆盖！）；
  3. **开拓新正交方向（`OPEN_NEW_BRANCH`）** / **延长重点幼苗保护期（`PROTECT`）** / **向工造司下达鉴别探针工单（`DISCRIMINATOR`，携带完整 `probe_requirement_md`）**；
  4. **子题宏观收敛止盈（`CONVERGE_SUBPROBLEM`，`v0.3.2` 全新关键动作！）** 或 **挂起请示人类（`PAUSE_FOR_HUMAN`）**。

---

### 4.3 控制面三阶段无损拓扑执行器：先腾槽、后合体开枝、再派单与双模宏观收敛

为了彻底根治第三轮实验第二场圆桌暴露出的“槽位满额死锁”、“合体被学派占比锁误杀”、“遗产打捞空转”与“多篇拼图无法解锁 Q2”四大执行层顽疾，`v0.3.2` 将 [`wave_engine.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/control_plane/wave_engine.py) 中的 `execute_approved_wave_verdict` 重构为确定性的**三阶段拓扑排序执行器**：

#### Phase 1：先集中执行全部 `HIBERNATE`（释放并发名额 + 温和抢救在跑遗嘱 + 真实入队遗产打捞）
无论主席在 `actions` 数组里把 `HIBERNATE` 写在第几项，执行器**永远排在第一阶段优先执行所有 `HIBERNATE`**：
1. **在跑节点的温和抢救封存**：若被休眠分支当前恰好有一个处于 `EXPLORING` 的在跑节点，内核不再直接将其粗暴改成空白 `CLOSED` 丢弃未落盘工作，而是将其置为 `DRAIN_AFTER_TURN` / 触发一次轻量抢救交班（保留已跑出的 `[Obs###]` 与一句话遗嘱），干净退出会话并将分支名额当场从活跃计数中扣除！
2. **`salvage_audit: true` 真实落地**：旧版勾了 `salvage_audit` 只记了句日志；`v0.3.2` 中若该休眠节点尚未送审过且 `column_a_facts_md` 非空，内核当场在 `review_queue` 创建一张 `source_type='AUDITOR_SALVAGED_LEMMA', non_blocking=1` 的打捞审稿单，交由 `library_verifier` 淘金收编。

#### Phase 2：再利用刚腾出的新鲜槽位执行 `SPAWN_SYNTHESIS` / `OPEN_NEW_BRANCH` / `PROTECT`
1. **名额无缝衔接**：因为 Phase 1 已经完成了休眠释槽，此时 `check_question_branch_quota(conn, question_id)` 算出的就是扣除休眠支线后的真实剩余空位（例如从 `3/3` 变为 `2/3`，新合体支线稳稳拿到第 3 槽！）。
2. **`SPAWN_SYNTHESIS` 豁免单一主供体学派 `>50%` 聚拢锁**：跨学派融合分支（`branch_kind = 'SYNTHESIS'`，`primary` 与 `secondary` 来自不同支线/学派）本质上是多样性嫁接而非单一学派无脑复制，内核对其显式豁免单学派 `>50%` 占比拦截（仅受子题总分支上限 `max_active_branches` 与每波 `synthesis_budget_nodes` 约束）。
3. **生成自说明的双供体嫁接清单 `DONOR_MANIFEST.md`**：在创建合体分支 Worktree 时，内核不仅将副供体代码拷入只读参考目录 `.greatwall_donors/<secondary_node_id>/`，还自动在该目录下生成一份结构化的 **`DONOR_MANIFEST.md`**，完整列出：主席签发的 `synthesis_goal_md`、主/副供体各自的机制摘要与已绑 `[Obs###]`、圆桌上双方的点对点接口排雷记录、以及副供体目录文件树索引。

#### Phase 3：最后执行 `DISCRIMINATOR` 工单、`PAUSE_FOR_HUMAN` 与 **`CONVERGE_SUBPROBLEM` 双模宏观收敛**
针对“子题何时算做完、如何顺利推进到 `question_order` 里的 Q2/Q3/Q4”，`CONVERGE_SUBPROBLEM` 提供两条严谨对称的通路：

1. **通路 A：`CONVERGE_FULL_COMPOSITE`（多篇 `L3` 拼图组合完备通关——面向有明确判据的赛题/定理题）**
   - **适用场景**：单篇 `L3` 各自只标了 `PARTIAL_OR_LEMMA`（如 `L3-001` 证毕有界域、`L3-002` 证毕无界域与反例），但圆桌核对发现它们合在一起已 100% 严密覆盖题面全部要求。
   - **零后门防作弊闭环**：内核**绝不绕过盲审直接改写数据库状态**！而是根据主席点名的 `composite_entry_ids`（要求每篇均为当前有效 `L3_VERIFIED`、`verified_spec_revision >= active_spec_revision` 且 `rigor_score >= 7`），在 `review_queue` 中自动创建一张高优先级的 **`source_type = 'COMPOSITE_FULL_GOAL'`** 组合完备核验单。
   - 一次性空白沙箱 `library_verifier` 被唤醒，逐条对照题面 `goal_and_completion_md` 核查这几篇已审 `L3` 之间是否存在逻辑缝隙、前提冲突或漏掉的子情形。一旦核验无误签发 `ACCEPT(goal_coverage='FULL_GOAL')`，内核正式写入一篇显式引用全部子论文的总成 `L3_VERIFIED(goal_coverage='FULL_GOAL')`——**完全合法通过 `trg_l3_require_verified_review` 硬触发器，自然触发锁一 `STOPPED_SOLVED`，并瞬间解锁 `question_order` 中的下一题 Q2，且未来 Stage 3 `FULL` 完美结题门禁零阻碍通过！**
2. **通路 B：`CONVERGE_SATURATED`（最低投入窗后边际收益枯竭止盈——面向开放式科学发现题）**
   - **适用场景**：对于没有固定封顶答案的开放探索题，当已满足最低投入时间窗 `min_commitment_sec`、所有承重阻塞缺口已清零（或被确证为 `BARRIER_PROOF` 理论上限），且连续波次无高 `Significance` 进展时，主席签发 `CONVERGE_SATURATED`（在 `WAVE_CONFIRM` 下经人类一键确认，在 `AUTOPILOT` 下核验硬指标后生效）。
   - **解锁后续子题升级**：子题 `dispatch_state` 置为 `'PAUSED_SATURATED'`，温和收尾在途分支释放全部槽位；同时**同步升级 [`scheduler_rules.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/control_plane/scheduler_rules.py) 中的 `get_question_order_status`**：只要前置子题 `prev_q` 处于 `'STOPPED_SOLVED'`、经确认收敛的 `'PAUSED_SATURATED'` 或人工显式结案的 `'CLOSED'`，均视为前置阶段圆满收官，立即解锁后续子题 `Q2 -> Q3 -> Q4` 开工！（注：若未来进入 Stage 3 终稿导出，仅含 `PAUSED_SATURATED` 而无 `FULL_GOAL` 的开放子题诚实走有据部分交付或开放成果交付说明，绝不虚标完备证明。）

---

### 4.4 散会后的微观承接闭环：由下一代伴随助手自主消化纪要并执笔重写看板

会议开完了，决议怎么真正转化成一线探索者下一班岗的高质量行动？
在 `v0.3.2` 中，我们彻底摒弃“把几千字圆桌吵架原记录直接塞进探索者上下文”或“靠死板模板拼一句套话任务”的粗糙做法，将接力棒交给最懂本支线脉络的**下一代伴随助手（`lineage_companion` 的 `0% PRE_SPAWN` 阶段）**：

1. **保留续推的支线**：当某条支线启动会议后的新一代节点时，`get_companion_context(mode='PRE_SPAWN')` 自动向该代伴随助手注入 **`latest_wave_takeaways`** 数据包（内含：刚刷新的《子题全局总览》核心四栏、圆桌纪要 `minutes_md`、以及内核专门为本支线分拣出的 `peer_takeaways` 点对点接口坑点与搭桥清单）。伴随助手可先用只读 `get_library_entry` 查阅同行提到的关键 `[L3-###]`，然后**亲自执笔**，将消化后的具体验证计划、接口避坑要点与禁止触碰的边角料红线融进五段式 `<= 3600` 字行前看板（`save_lineage_briefing`），干干净净地交给新一代探索者发车。
2. **新诞生的双供体合体支线（`SYNTHESIS`）**：首代伴随助手在 `0% PRE_SPAWN` 阶段拥有受沙箱守卫保护的只读 `read / glob / grep` 权限，直接打开工作区内的 `.greatwall_donors/<sec_nid>/DONOR_MANIFEST.md` 与双供体核心源码，把主/副供体的嫁接接口、变量映射与首班验证实验写成一份脉络清晰的五段式看板，再唤醒首代探索者动手编码——真正做到**“宏观靠会议拍板定向，微观靠伴随精编喂料，一线探索者心无旁骛攻坚”**！

---

## 第 5 章：后勤微观单班岗进化——`360k` 紧凑窗口、37% 完整 11 类元反思与 52% 停码夜科学绿洲

### 5.1 为什么把默认有效窗口从 `500k` 收紧至 `360k`？——对抗长程上下文惯性漂移

在第三轮实验中，我们将 `max_effective_context_window` 设在了 `500,000` tokens。实机遥测表明：当探索会话累积超过 `250k` tokens（即跑过原定 50% 水位）后，不仅单轮模型首字延迟（TTFT）显著拉长，更严重的是上下文里堆积了大量同质化的报错堆栈与微调尝试，导致大模型注意力被近期局部噪声锁定（Context Inertia），很难再跳出既有代码框架。

为此，`v0.3.2` 将单班岗默认有效窗口上限调优为 **`360,000` tokens**（`W = min(config.max_effective_context_window, model_physical_window)`，支持在插件配置中按需调整）：
- **`0% -> 37%`（约 `0 -> 133k` tokens）**：纯净独思净室——零内藏干扰，基于本脉看板与公开仪器迅速建立独立第一性原理推演与初版实证；
- **`37%`（约 `133k` tokens）**：外部专家 11 类元反思问诊——体检方法论盲点、拷问科研品味，随即解锁中央图书馆内藏阅读权与院内专题 `survey` 提问权；
- **`52%`（约 `187k` tokens）**：停码夜科学绿洲（Holiday Oasis）——在吸收完馆藏与跑过一轮中段实验后，强制停手 2 回合跳出局部吸引子，立下 1 个破局赌注；
- **`52% -> 70%`（约 `187k -> 252k` tokens）**：破局冲刺与收敛验证——用剩余充沛且清醒的算力实测兑现夜科学赌注、打包阶段微型论文；
- **`70%`（约 `252k` tokens）**：两步清醒交班——此时距离物理窗口上限尚有超过 `100k` tokens 的宽裕清醒余量，从容完成 A/B 分栏手稿、非阻塞发稿与谱系接力。

---

### 5.2 37% 问诊升级：完整引入 Station 11 类外部专家元反思（含第 11 类 `Research Taste` 科研品味）

我们对本机保存的 The Station 原始配置（`meta_prompts.yaml`）与现行代码做了逐项比对，发现现行 37% 问诊存在三处明显缩水：① 漏掉了专门克制路灯效应的**第 11 类 `Research Taste`（科研品味）**；② 代码里写死了“每次必须强制包含第 7 类验证偏差”，挤占了对症下药的名额；③ 把本该独立停码执行的“夜科学随机提示词”硬塞进了同一次 `<= 300` 字的短促问答里。

在 `v0.3.2` 中，37% 问诊彻底纯粹化为**「对症 11 类外部专家元反思」**：
1. **移除夜科学混杂与第 7 类硬编码锁**：`record_reflection_and_unlock_pull` 将 `holiday_prompt_id` 改为可选兼容字段（默认 `null`，正式移交 52% 绿洲），允许 `lineage_companion` 根据探索者前 37% 的真实轨迹，从完整的 **`meta_reflection_categories.yaml`（C01–C11）** 中自由精准挑选 **`1–2` 个最切中病灶的维度**发问；单轮回答上限从 `300` 字放宽至 **`500` 字**（最多 2 轮）。
2. **完整对齐的 11 类元反思目录（`C01`–`C11`）**：
   - **`C01_ASSUMPTION_BLINDSPOT`（隐含假设盲区）**：你是否在无意识中默认了有界性、光滑性、凸性、非退化或独立同分布等题面并未赋予的前提？
   - **`C02_OVERCLAIM_AND_SCOPE`（过度声称与边界膨胀）**：你声称的一般结论是否其实只在刚跑过的几个对称/低维特例上成立？反例会出现在哪个边界？
   - **`C03_PROXY_METRIC_DRIFT`（代理指标偏移 / 刷分陷阱）**：你优化的局部数值代理指标是否已经偏离了题面真正的数学充要判据？
   - **`C04_COMPLEXITY_BLOAT`（补丁堆砌与奥卡姆剃刀缺失）**：代码是否正在靠不断打 `if-else` 特判补丁维持通过？背后是否藏着一个能统摄全局的不变量或对偶原理？
   - **`C05_MISSING_ABLAT_CONTROL`（缺失消融与反事实对照）**：拿掉你最得意的那个复杂模块，简单基线表现如何？增益真来自核心机制吗？
   - **`C06_IMPLEMENTATION_BUG_MASK`（实现缺陷掩盖理论真伪）**：实验失败究竟是因为数学猜想错了，还是因为数值精度、离散化步长或索引越界写错了？
   - **`C07_CONFIRMATION_BIAS`（证实偏差与温室测试）**：你的自造测试集是不是全挑了“温和好算”的样本？有没有专门构造旨在摧毁自己结论的病态对抗样本？
   - **`C08_ATTRACTOR_TRAP`（局部吸引子死循环）**：过去几轮修改是否只是在同一个死胡同参数邻域里微调打转，边际收益趋近于零？
   - **`C09_DECOMPOSITION_GRANULARITY`（子问题拆解失当）**：当前卡壳是因为一口气试图证太大的命题吗？能否先切出一个自包含的承重引理单独证透并非阻塞投稿？
   - **`C10_REPRESENTATION_MISMATCH`（表征与坐标系错配）**：在当前代数/几何表征下极其繁琐的推导，换到对偶空间、极坐标、图谱域或生成函数下是否会瞬间坍缩简化？
   - **`C11_RESEARCH_TASTE`（科研品味与反路灯拷问——`v0.3.2` 核心新增）**：你此刻花费大量算力死磕的问题，究竟是决定整道题成败的**承重脊梁（Load-Bearing Spine）**，还是仅仅因为报错显眼而吸引你去捡硬币的**零测度路灯边角料**？如果是后者，立即停手转向主干！

问诊完成落库瞬间，内核置 `first_reflection_unlocked = 1`，同步解锁中央图书馆内藏目录阅读（`query_library_catalog`、`get_library_entry`）、子题总览拉取（`get_living_survey`）以及**院内按需专题综述提问权（`request_internal_survey`）**。

---

### 5.3 ~52% 停码夜科学绿洲（Holiday Oasis）：2 回合宿主只读锁、跨界类比与可证伪赌注闭环

弗朗索瓦·雅各布（François Jacob）将科学研究区分为受逻辑与计划驱动的“昼科学（Day Science）”和凭直觉、跨界隐喻与凝视反常驱动的“夜科学（Night Science）”。The Station 的实验证明：**如果不从物理上暂时没收智能体的写代码与提交工具，光靠提示词劝它“发散思考”，大模型在工具惯性驱使下依然会顺手改两行参数继续跑脚本**。

因此，`v0.3.2` 在单班岗中段 **`52%` 上下文水位**（`context_holiday_pct = 0.52`，要求 `first_reflection_unlocked == 1` 且 `holiday_completed == 0`）设立独立的**停码夜科学绿洲**：

```mermaid
sequenceDiagram
  participant HOST as DSH Node 宿主 (pair_lifecycle.js)
  participant EXP as 探索者会话 (explorer)
  participant DB as SQLite 内核 (lineage_nodes)

  Note over HOST,EXP: 探索者上下文达到 52% 水位 (约 187k / 360k tokens)
  HOST->>HOST: 1. 立即执行 setSessionReadonly(expSessionId, true)<br/>物理锁死 write / edit / bash 及 run_isolated_eval 等写工具
  HOST->>EXP: 2. 注入 [52% 夜科学绿洲开启通知] + 对症抽取的 holiday_prompts.yaml (#1~#28)
  Note over EXP: Turn 1 (纯粹漫游)：禁写码跑实验，可用 read / get_library_entry<br/>重审本脉失败死胡同、凝视反常数据、跨数学/物理领域寻找同构类比
  EXP-->>HOST: 输出第 1 回合夜科学跨界推演思考
  HOST->>EXP: 3. 注入 [夜科学第 2 回合收敛提示]：请调用 submit_holiday_bet 立下 1 个可证伪赌注
  EXP->>DB: 调用只读豁免工具 submit_holiday_bet(node_id, anomaly_or_analogy_md, testable_hypothesis_md, falsification_experiment_md)
  DB->>DB: 写入 holiday_bet_json，置 holiday_completed = 1
  HOST->>HOST: 4. 捕获 holiday_completed == 1，当场解除只读锁 setSessionReadonly(expSessionId, false)
  Note over EXP,DB: 52% -> 70%：探索者立即动手编码并调用 run_isolated_eval 实测验证该赌注！<br/>70% 交班时由伴随助手核销 outcome ('CONFIRMED' | 'FALSIFIED' | 'UNTESTED')
```

- **宿主级硬只读门禁（绝不流于形式）**：
  - 进入 52% 绿洲瞬间，[`pair_lifecycle.js`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/dsh_plugin/lib/pair_lifecycle.js) 调用 `setSessionReadonly(expSessionId, true)`：探索者的 `write`、`edit`、`bash` 原生工具与 `run_isolated_eval` 等写库工具被 `guard()` 同步拦截（返回明确提示：*“当前处于 52% 夜科学停码绿洲（共 2 回合），请暂停改码与跑分，专注跨界类比或重审失败假设；第 2 回合调用 `submit_holiday_bet` 后即刻自动恢复全部工具”*）。
  - 唯一在夜科学只读态下放行的写库窄工具是 **`submit_holiday_bet`**（在 `read_isolated_sandbox.js` 中显式列为 `HOLIDAY_UNLOCK_TOOL`）。
- **容错保底不卡死**：如果探索者在第 1 回合就直接想通并提前调用了 `submit_holiday_bet`，或者连续经过 2 个完整回合仍未调用该工具，宿主在第 2 回合结束时保底自动解除只读锁（若未提交则记 `holiday_completed = 1, outcome = 'SKIPPED_TIMEOUT'`），**100% 保证探索主流程绝不因绿洲卡死**。
- **70% 交班闭环对账**：伴随助手在 `HANDOFF_70` 读取 `get_companion_context` 时会看到本节点 52% 立下的 `holiday_bet_json`，并在 `submit_node_handoff` 中如实核销该赌注在 52%–70% 期间是被实测证实（`CONFIRMED`，往往直接促成一篇高新颖度微型论文！）、被证伪（`FALSIFIED`，自动沉淀为一条高质量 `SCIENTIFIC_REFUTATION` 死胡同记录）还是未及测试（`UNTESTED`，留入遗嘱供下代评估）。

---

## 第 6 章：仪器科学、沙箱守卫与外藏采编的工程硬化收口

在打磨核心科研与会议机制的同时，`v0.3.2` 将第三轮全量日志审计查出的三项底层工程毛刺一并彻底铲除：

### 6.1 工造司工单精确结案备注（`resolution_note`）与杜绝静默连带关单

- **原问题**：① [`works_engineering_queue`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/db/schema_base.py#L420-L430) 表结构缺少独立的 `resolution_note` 列且 `status` 只认 `'OPEN' | 'RESOLVED'`，导致 `resolve_works_ticket` 传入的 `WONTFIX / DUPLICATE` 与结案说明只能塞进 `payload_json` 或丢失；② `upgrade_instrument_with_calibration` 在升版仪器时会顺手把该仪器名下所有 `OPEN` 工单一锅端静默标为 `RESOLVED`，不留片言只语，导致报修的探索分支和总控不知道工单到底是怎么修好的、还是被误关的。
- **`v0.3.2` 修复规范**：
  1. `works_engineering_queue` 补齐 `resolution_note TEXT NOT NULL DEFAULT ''` 与 `resolved_by_version INTEGER`，并将 `status` 约束正式对齐为 `('OPEN', 'RESOLVED', 'WONTFIX', 'DUPLICATE')`；
  2. `upgrade_instrument_with_calibration` 新增可选参数 `resolved_ticket_ids: list[str]` 与 `upgrade_summary_md: str`：**只自动结案本次显式声明已修复的目标工单**，并自动写入结构化结案备注 `"[Instrument v{new_ver} 校准通过自动结案] " + upgrade_summary_md`；其余未点名的独立工单（如其他维度的 `DISCRIMINATOR` 需求单）保持 `OPEN`，由 `works_engineer` 逐单调用 `resolve_works_ticket` 显式交代处理结果。

---

### 6.2 原生沙箱守卫硬化：缺省路径自动锚定分支 `worktree` 与精确路径段 `..` 校验

- **原问题**：第三轮日志中出现了数百次无谓的原生工具拦截报错——① 探索者调用 `glob(pattern="*.py")` 或 `grep(pattern="def solve")` 时未传可选的 `path` 参数，DSH 原生工具默认回退搜索宿主主工作区根目录（而非该节点的隔离 `worktrees/<branch_id>`），随即被沙箱守卫判定越界拦截；② 探索者在 `grep` 正则表达式或命令行参数里写了数学省略号 `...` 或区间 `1..10`，被旧守卫粗暴的子串包含判断 `str.includes('..')` 误判为目录穿越攻击！
- **`v0.3.2` 修复规范**：
  1. **缺省路径无感重定向**：在 [`read_isolated_sandbox.js`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/dsh_plugin/lib/read_isolated_sandbox.js) 的 `beforeToolCall / guard` 钩子中，凡绑定了专属沙箱根目录（探索分支 `worktree_abs_path` 或盲审官临时空白沙箱 `blind_sandbox_dir`）的会话，调用 `read / glob / grep` 未显式传 `path`（或传 `'.'`）时，自动将参数规范化重写为该会话绑定的沙箱绝对路径；
  2. **精确路径段 `..` 判定**：仅对文件路径类参数按路径分隔符 `[/\\]` 切分后检查是否存在**独立路径段 `segment === '..'`**，并对拼接后的目标路径做 `fs.realpathSync`（对尚不存在的新写入文件取父目录 `realpath`）前缀包含核验——既 100% 封死真实的软链接与上级目录逃逸，又彻底放行正则内容与代码文本里的合法 `...` / `1..10`。

---

### 6.3 对外采编员（`external_surveyor`）高可靠多通道抓取与代理透传

- **原问题**：第三轮实验中 `external_surveyor` 虽然搜到了高度契合的学术文献链接，但 10 次 `web_fetch` 抓取全文因目标学术站点反爬 TLS 指纹拦截或子进程未继承系统代理而 `0/10` 全灭，被迫退回仅凭摘要建卡。
- **`v0.3.2` 修复规范**：
  1. 宿主在拉起唯一联网角色 `external_surveyor` 时，显式透传系统/DSH 网络代理环境变量（`HTTPS_PROXY / HTTP_PROXY / ALL_PROXY`）；
  2. 在外藏采编辅助层与系统提示词中内置**学术源标准化改写策略**：遇到 arXiv 摘要页或 PDF 链接自动优先改写请求轻量无反爬的 `https://arxiv.org/html/<id>` 或 `https://export.arxiv.org/api/query?id_list=<id>` 元数据/TeX 源接口；若单页抓取仍受阻，诚实按已获取摘要落盘 `read_depth = 'abstract_only'` 或调用 `UNAVAILABLE_REPORT` 快速结案，严禁在单条死链上循环重试耗尽回合。

---

## 第 7 章：精确 SQLite 增量 DDL（`schema_v032.py`）、旧库无损热迁移与工具 Schema 契约

> **实测保障声明**：本章所列全部 DDL、表重建语句与历史数据回填 SQL，均已在开启 `PRAGMA foreign_keys = ON` 的真实 Python `sqlite3` 环境下，针对 **① 全新空库、② `v020_legacy_sample.db` 克隆体、③ 第三轮 17 小时真实实验库 `greatwall.db` 克隆体** 三种基线完成实跑验证，`PRAGMA foreign_key_check` 0 违例、`PRAGMA integrity_check == 'ok'`。

### 7.1 新增模块 `core_python/mcp_server/db/schema_v032.py` 完整 DDL

```sql
-- ============================================================================
-- 33. 院内零外网专题文献综述请求与报告表 (internal_survey_requests)
-- 与外网 survey_requests 物理分表，严防 external_surveyor 误触院内机密
-- ============================================================================
CREATE TABLE IF NOT EXISTS internal_survey_requests (
    survey_req_id TEXT PRIMARY KEY,
    epoch_id INTEGER NOT NULL DEFAULT 1,
    question_id TEXT NOT NULL REFERENCES subproblem_runtime_state(question_id),
    requester_role TEXT NOT NULL CHECK(requester_role IN ('explorer', 'lineage_companion', 'gw_chief')),
    requester_node_id TEXT REFERENCES lineage_nodes(node_id),
    requester_session_id TEXT NOT NULL DEFAULT '',
    query_md TEXT NOT NULL CHECK(length(query_md) BETWEEN 10 AND 1500),
    focus_scope TEXT NOT NULL DEFAULT 'QUESTION_ONLY'
        CHECK(focus_scope IN ('QUESTION_ONLY', 'CROSS_QUESTION_ALL')),
    status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK(status IN ('PENDING', 'RUNNING', 'FULFILLED', 'FAILED')),
    report_md TEXT NOT NULL DEFAULT '' CHECK(length(report_md) <= 4000),
    cited_entry_ids_json TEXT NOT NULL DEFAULT '[]',
    cited_obs_ids_json TEXT NOT NULL DEFAULT '[]',
    chronicler_session_id TEXT NOT NULL DEFAULT '',
    error_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    fulfilled_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_int_survey_q_status
    ON internal_survey_requests(question_id, status, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_int_survey_node
    ON internal_survey_requests(requester_node_id, created_at DESC);

-- ============================================================================
-- 只读视图 ②：馆藏微型学术论文全景目录视图 (v_library_mini_papers_catalog)
-- 按重要性与综合分优先排序，自动将 MARGINAL_NOTE 沉底防路灯干扰
-- ============================================================================
DROP VIEW IF EXISTS v_library_mini_papers_catalog;
CREATE VIEW v_library_mini_papers_catalog AS
SELECT
    l.entry_id,
    l.question_id,
    l.ledger_type,
    l.l3_entry_kind,
    l.goal_coverage,
    l.publish_tier,
    l.verified_spec_revision,
    l.author_node_id,
    l.author_branch_id,
    l.author_family_id,
    l.title,
    l.abstract_md,
    COALESCE(l.exact_verified_scope_md, l.exact_refuted_scope_md, '') AS scope_md,
    l.tags_json,
    l.cited_entries_json,
    l.bound_obs_ids_json,
    l.rigor_score,
    l.novelty_score,
    l.significance_score,
    l.overall_score,
    l.reviewer_comment_md,
    CASE WHEN l.publish_tier = 'MARGINAL_NOTE' THEN 1 ELSE 0 END AS is_marginal,
    l.created_at
FROM internal_research_ledger l
WHERE l.is_active = 1
ORDER BY
    is_marginal ASC,
    COALESCE(l.significance_score, 5) DESC,
    COALESCE(l.overall_score, 5.0) DESC,
    l.created_at DESC;
```

---

### 7.2 既有 8 张表的幂等增量列清单与枚举升级规则（`migrations.py`）

#### 1. 安全 `ALTER TABLE ADD COLUMN` 幂等增量列（共 27 列）

| 目标表名 | 新增列名 | SQLite 类型与默认约束 | 工程用途 |
| :--- | :--- | :--- | :--- |
| `observations` | `frozen_code_snapshot_path` | `TEXT NOT NULL DEFAULT ''` | `official/heavy` 评测瞬间冻结入口脚本与 `tools/` 快照，彻底解除后续写辅助脚本导致交班拒绑 |
| `lineage_nodes` | `holiday_prompt_id` | `INTEGER` | 52% 停码夜科学绿洲抽取的对症提示编号（`1–28`） |
| `lineage_nodes` | `holiday_bet_json` | `TEXT NOT NULL DEFAULT '{}'` | 52% 夜科学立下的可证伪赌注及 70% 交班核销结果 |
| `lineage_nodes` | `holiday_completed` | `INTEGER NOT NULL DEFAULT 0` | `0`=未完成夜科学，`1`=已完成 2 回合夜科学并解锁写权限 |
| `lineage_nodes` | `pending_review_feedback_json` | `TEXT NOT NULL DEFAULT '[]'` | 非阻塞快照投稿被判 `REVISE` 时回流至本分支最新节点的修改意见队列 |
| `lineage_nodes` | `peer_takeaways_json` | `TEXT NOT NULL DEFAULT '[]'` | 脉冲会议第 2 拍散会后自动归集给本脉下代 `PRE_SPAWN` 伴随助手的接口排雷与搭桥清单 |
| `review_queue` | `non_blocking` | `INTEGER NOT NULL DEFAULT 1` | `1`=非阻塞快照送审（原分支不停工续推）；`0`=收官阻塞送审 |
| `review_queue` | `declared_citations_json` | `TEXT NOT NULL DEFAULT '[]'` | 投稿时声明引用的前序 `[L3-###]/[L2-###]/[R###]` 清单 |
| `review_queue` | `composite_entry_ids_json` | `TEXT NOT NULL DEFAULT '[]'` | 多篇 `L3` 组合完备终审单（`COMPOSITE_FULL_GOAL`）待核验的子条目列表 |
| `review_queue` | `rigor_score` | `INTEGER` | Stage 1 盲态实跑锁定的严密性得分（`1–10`） |
| `review_queue` | `novelty_score` | `INTEGER` | Stage 2 解盲横审评定的新颖性得分（`1–10`） |
| `review_queue` | `significance_score` | `INTEGER` | Stage 2 解盲横审评定的主干重要性得分（`1–10`） |
| `internal_research_ledger` | `author_node_id` | `TEXT` | 首发作者节点 ID（迁移时自动从关联 `review_queue.source_node_id` 回填） |
| `internal_research_ledger` | `author_branch_id` | `TEXT` | 首发分支 ID（迁移时自动从 `lineage_nodes` 回填） |
| `internal_research_ledger` | `author_family_id` | `TEXT` | 首发方法学派 ID（迁移时自动从 `lineage_nodes` 回填） |
| `internal_research_ledger` | `tags_json` | `TEXT NOT NULL DEFAULT '[]'` | 论文主题与方法关键词数组 |
| `internal_research_ledger` | `cited_entries_json` | `TEXT NOT NULL DEFAULT '[]'` | 经盲审确认的前序馆藏/外藏引用列表 |
| `internal_research_ledger` | `rigor_score` | `INTEGER` | 严密性得分（`1–10`） |
| `internal_research_ledger` | `novelty_score` | `INTEGER` | 新颖性得分（`1–10`） |
| `internal_research_ledger` | `significance_score` | `INTEGER` | 重要性得分（`1–10`） |
| `internal_research_ledger` | `overall_score` | `REAL` | 加权综合分 `round(0.40*R + 0.25*N + 0.35*S, 1)` |
| `internal_research_ledger` | `reviewer_comment_md` | `TEXT NOT NULL DEFAULT ''` | 随正文公开展示的盲审官同行评议附页（含优缺点与 `Limitations`） |
| `open_lemma_gaps` | `gap_tier` | `TEXT NOT NULL DEFAULT 'LOAD_BEARING'` | `'LOAD_BEARING'`（承重阻塞缺口）或 `'IMPROVEMENT'`（禁派工改良项） |
| `open_lemma_gaps` | `source_entry_id` | `TEXT` | 产生该缺口的来源审稿单或论文 ID |
| `subproblem_living_surveys` | `marginal_notes_md` | `TEXT NOT NULL DEFAULT ''` | 与核心四栏物理隔离的边缘注记栏（硬限 `<= 1500` 字，不占核心 4000 字配额） |
| `wave_conferences` | `agenda_json` | `TEXT NOT NULL DEFAULT '{}'` | 第 1 拍确定性组装的三问结构化议程与路灯告警快照 |
| `wave_conferences` | `human_agenda_md` | `TEXT NOT NULL DEFAULT ''` | 人类 PI 特邀讨论议题 |
| `wave_conferences` | `peer_takeaways_json` | `TEXT NOT NULL DEFAULT '{}'` | 按 `branch_id` 索引的本波点对点同行排雷与采纳字典 |
| `wave_conferences` | `convergence_mode` | `TEXT` | `'NONE' \| 'CONVERGE_FULL_COMPOSITE' \| 'CONVERGE_SATURATED'` |
| `works_engineering_queue` | `resolution_note` | `TEXT NOT NULL DEFAULT ''` | 工单显式结案说明（严禁空白静默关单） |
| `works_engineering_queue` | `resolved_by_version` | `INTEGER` | 若随仪器升版修复，记录对应的新仪器版本号 |

*(注：`lineage_nodes.effective_context_window` 在 `schema_base.py` 新建表默认值同步更新为 `360000`；已存在的历史已完成节点保留原窗口值以维持历史水位百分比真实可查。)*

#### 2. 幂等表重建升级 `CHECK` 约束与触发器保护（复用 `_rebuild_table_without_fk`）
在 `migrations.py` 新增 `_migrate_v032_constraints_and_backfill(conn)`，对以下三张含严格 `CHECK` 的表执行幂等无损重建，并重挂触发器：
1. **`review_queue`**：
   - `source_type` 放开 `'SNAPSHOT_MANUSCRIPT'` 与 `'COMPOSITE_FULL_GOAL'`；
   - `review_status` 放开 `'CLOSED_DUPLICATE'`；
   - `final_verdict` 放开 `'REJECT_DUPLICATE'`；
   - **重挂 `trg_reviews_lock_stage1` 触发器**（将 `rigor_score` 一并纳入 Stage 1 锁定不可篡改范围：`BEFORE UPDATE OF stage1_ledger_json, stage1_locked_at, rigor_score ON review_queue WHEN OLD.stage1_locked_at IS NOT NULL ...`！）。
2. **`runtime_effects`**：
   - `kind` 放开 `'RUN_INTERNAL_SURVEY'`。
3. **`works_engineering_queue`**：
   - `status` 放开 `'WONTFIX'` 与 `'DUPLICATE'`。
4. **历史馆藏血统自动回填 SQL**：
   ```sql
   UPDATE internal_research_ledger
   SET author_node_id = (
           SELECT r.source_node_id FROM review_queue r
           WHERE r.review_id = internal_research_ledger.verified_review_id
       ),
       author_branch_id = (
           SELECT n.branch_id FROM review_queue r
           JOIN lineage_nodes n ON n.node_id = r.source_node_id
           WHERE r.review_id = internal_research_ledger.verified_review_id
       ),
       author_family_id = (
           SELECT n.family_id FROM review_queue r
           JOIN lineage_nodes n ON n.node_id = r.source_node_id
           WHERE r.review_id = internal_research_ledger.verified_review_id
       )
   WHERE author_node_id IS NULL AND verified_review_id IS NOT NULL;
   ```

---

### 7.3 全系统 53 个内核窄工具增量与升级契约详表（符合 DSH `0.2.2-rc.5` 严格 Schema 子集）

> **DSH Schema 铁律提醒**：所有 MCP `inputSchema` 严禁使用 `oneOf / anyOf / allOf / $ref`；可选字段统一使用 `{"type": ["string", "null"], "default": None}` 或合理默认值。

#### A. `v0.3.2` 全新增加的 5 个内核 MCP 窄工具（48 $\to$ 53）

| 序号 | 工具名 | 授权角色 | 读写 / 特性 | 精确 `inputSchema` 参数契约与行为定义 |
| :---: | :--- | :--- | :---: | :--- |
| **49** | `request_internal_survey` | `explorer` (37%+), `lineage_companion`, `gw_chief` | `write` | **参数**：`question_id: str`, `query_md: str` (10–1500字), `focus_scope: str = "QUESTION_ONLY"` (`QUESTION_ONLY \| CROSS_QUESTION_ALL`), `node_id: str \| None = None`。<br/>**行为**：校验 `explorer` 已完成 37% 问诊且本节点累计请求 `<= 2` 次；写入 `internal_survey_requests(PENDING)` 并投递 `RUN_INTERNAL_SURVEY` 副作用，立即返回 `survey_req_id`（非阻塞）。 |
| **50** | `get_internal_survey_report` | `explorer` (37%+), `lineage_companion`, `gw_chief` | `read` | **参数**：`survey_req_id: str = ""`, `question_id: str = "ALL"`。<br/>**行为**：按 ID 查询单篇报告全文（含 `status`, `report_md`, `cited_entry_ids`, `cited_obs_ids`），或列出该子题最近已完成的院内专题综述目录。 |
| **51** | `get_internal_survey_task` | `library_chronicler` | `read` | **参数**：`survey_req_id: str`。<br/>**行为**：供零外网综述员拉取待办请求原文、目标子题全量馆藏目录卡（含三维分与成立域）、排雷视图摘要及关联有效观测列表。 |
| **52** | `publish_internal_survey_report` | `library_chronicler` | `write` (`concludes_turn`) | **参数**：`survey_req_id: str`, `report_md: str` (800–4000字), `cited_entry_ids: list[str]`, `cited_obs_ids: list[str] = []`。<br/>**行为**：核验所有被引用 ID 真实存在且正文无违规指令标记，将请求置为 `FULFILLED` 落库，并向原请求分支/总控投递温和到达提示。 |
| **53** | `submit_holiday_bet` | `explorer` | `write` (52%只读态唯一豁免工具) | **参数**：`node_id: str`, `anomaly_or_analogy_md: str` (30–600字), `testable_hypothesis_md: str` (30–500字), `falsification_experiment_md: str` (30–500字)。<br/>**行为**：登记 52% 夜科学绿洲收敛出的唯一可证伪赌注至 `lineage_nodes.holiday_bet_json`，置 `holiday_completed = 1`；宿主捕获后当场解除只读锁恢复写码与评测工具。 |

#### B. `v0.3.2` 向后兼容扩充的 8 个既有核心工具

1. **`submit_node_handoff`（`lineage_companion`）**：
   - 新增标准参数 `manuscript_submissions: list[dict] | None = None`（与旧名 `local_lemma_submissions` 双向兼容合并），子项结构明确文档化并附示例：
     `{"title": str, "abstract_md": str, "claim_and_proof_md": str, "exact_scope_md": str, "bound_obs_ids": list[str], "declared_citations": list[str], "tags": list[str], "non_blocking": bool = True}`；
   - 新增可选参数 `holiday_bet_outcome: dict | None = None`（`{"outcome": "CONFIRMED" | "FALSIFIED" | "UNTESTED", "note_md": str}`）。
2. **`submit_stage1_blind_ledger`（`library_verifier`）**：
   - 新增必填整数参数 `rigor_score: int`（`1 <= rigor_score <= 10`）；当 `stage1_verdict == 'PASS'` 时内核硬校验 `rigor_score >= 7`（未满 7 分不得判 `PASS`）。
3. **`get_unblinded_manuscript_and_peers`（`library_verifier`）**：
   - 返回负载新增 `peer_calibration_pack`（本题全量有效 `L3` 的标题、学派、成立域与历史 `[R, N, S]` 分数标尺）及 `composite_entries_full`（当审理 `COMPOSITE_FULL_GOAL` 组合单时返回待拼装各篇全文）。
4. **`submit_stage2_unblind_verdict`（`library_verifier`）**：
   - `final_verdict` 新增 `'REJECT_DUPLICATE'`；`publish_tier` 新增 `'MARGINAL_NOTE'`；
   - 新增 `novelty_score: int | None`（1–10）、`significance_score: int | None`（1–10）、`reviewer_comment_md: str = ""`、`tags: list[str] = []`、`confirmed_citations: list[str] = []`；
   - 内核硬规则：若 `novelty_score <= 3` 且未勾选实质精简，强制走 `REJECT_DUPLICATE`；若 `significance_score <= 4` 且录用，内核自动强制设 `publish_tier = 'MARGINAL_NOTE'`。
5. **`submit_conference_statement`（`lineage_companion` 封存参会态）**：
   - 新增 `speech_act: str = "PROPOSE_AND_SELF_AUDIT"`（Round 1 固定为 `'PROPOSE_AND_SELF_AUDIT'`；Round 2 枚举为 `'CRITIQUE_SEAM' | 'ENDORSE_AND_OFFER' | 'WARN_STREETLIGHT' | 'CONFIRM_TAKEAWAY'`）；
   - 新增 `unverified_ideas: list[str] = []`（强制打上 `[UNVERIFIED]` 标记展示）；Round 2 当参会数 $\ge 2$ 时硬校验 `len(target_node_ids) >= 1`。
6. **`record_conference_minutes`（`conference_chair`）**：
   - 字数上限从 `4000` 升至 **`6000` 字**；超限抛出 `ERR_INVALID_INPUT` 附精确当前字数要求主席精简，严禁后台硬切片。
7. **`publish_living_survey`（`library_chronicler`）**：
   - 新增 `marginal_notes_md: str = ""`（`<= 1500` 字，单独落列，不计入核心四栏 `<= 4000` 字配额）。
8. **`submit_conference_verdict`（`conference_chair`）**：
   - `actions[i].action_type` 正式纳入 `'CONVERGE_SUBPROBLEM'`，子字段明确文档化：
     - `SPAWN_SYNTHESIS`：`primary_node_id`, `secondary_node_id`, `target_family_id`, `synthesis_goal_md`（必填非空）；
     - `HIBERNATE`：`target_node_id`, `salvage_audit: bool = False`, `reason_md`；
     - `DISCRIMINATOR`：`instrument_id`, `probe_requirement_md`（必填非空）；
     - `CONVERGE_SUBPROBLEM`：`convergence_mode` (`'CONVERGE_FULL_COMPOSITE' | 'CONVERGE_SATURATED'`), `composite_entry_ids: list[str] = []`, `rationale_md`。

---

## 第 8 章：逐文件精确改造施工指南（Python 单写者内核 + DSH Cordis 插件 + 提示词资产）

为保障施工零遗漏、零越界，按模块列出精确的文件级改造清单：

### 8.1 Python 单写者内核（`greatwall-v6up/core_python/mcp_server/`）

| 文件路径 | 精确改造内容 |
| :--- | :--- |
| [`db/enums.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/db/enums.py) | 扩充 `ALLOWED_PUBLISH_TIERS`（+`'MARGINAL_NOTE'`）、`ALLOWED_REVIEW_SOURCE_TYPES`（+`'SNAPSHOT_MANUSCRIPT'`, `'COMPOSITE_FULL_GOAL'`）、`ALLOWED_FINAL_VERDICTS`（+`'REJECT_DUPLICATE'`）、`ALLOWED_WAVE_VERDICT_ACTIONS`（+`'CONVERGE_SUBPROBLEM'`）、`ALLOWED_RUNTIME_EFFECT_KINDS`（+`'RUN_INTERNAL_SURVEY'`）；新增 `ALLOWED_CONFERENCE_SPEECH_ACTS`、`ALLOWED_CONVERGENCE_MODES`、`ALLOWED_HOLIDAY_OUTCOMES`。 |
| `db/schema_v032.py` *(新建)* | 存放第 33 张表 `internal_survey_requests` 与视图 `v_library_mini_papers_catalog` 的权威创建 SQL。 |
| [`db/schema_base.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/db/schema_base.py) & [`db/schema_v03.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/db/schema_v03.py) | 同步新库默认列、`lineage_nodes.effective_context_window` 默认值 `360000`、扩充后的 `CHECK` 枚举以及 `trg_reviews_lock_stage1` 对 `rigor_score` 的不可变锁保护。 |
| [`db/migrations.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/db/migrations.py) | 接入 `V032_SCHEMA_SQL`、27 个幂等增量列、`_migrate_v032_constraints_and_backfill` 表重建与既有 `L3/L2` 作者/分支/学派血统自动回填逻辑。 |
| [`tool_registry.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/tool_registry.py) & [`mcp_schema_docs.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/mcp_schema_docs.py) | 升级 `CONTRACTS_SCHEMA_VERSION = "0.3.2"`，注册 5 个新工具并扩充 8 个既有工具 Schema；在 `mcp_schema_docs.py` 中补齐 `manuscript_submissions`、`submit_conference_verdict` 各动作子字段与 `submit_holiday_bet` 的一键照抄 JSON 示例。 |
| [`../evaluators/isolated_runner.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/evaluators/isolated_runner.py) | 在 `official / heavy` 评测生成 `obs_id` 时，轻量冻结入口脚本与本地 `tools/` 代码至 `eval_artifacts/<obs_id>/code_snapshot/` 并写入 `observations.frozen_code_snapshot_path`。 |
| [`tools_companion.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/tools_companion.py) | ① 解除 70% 交班对当前 `tools/` 全目录递归哈希必须与旧观测一致的连坐锁（改为信任 `observations.frozen_code_snapshot_path`）；② 支持 `manuscript_submissions` 默认非阻塞入队；③ 37% 问诊移除第 7 类硬编码必选，单轮放宽至 `500` 字；④ `PRE_SPAWN` 注入 `latest_wave_takeaways`、`pending_review_feedback` 与已完成的院内专题综述；⑤ Round 2 参会发言强制校验 `target_node_ids` 非空与 `speech_act`。 |
| [`tools_explorer_eval.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/tools_explorer_eval.py) & [`tools_explorer_pull.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/tools_explorer_pull.py) | 实现 `submit_holiday_bet`、`request_internal_survey`、`get_internal_survey_report`；升级 `query_library_catalog`（展示三维分与学派，折叠沉底 `MARGINAL_NOTE`）与 `get_library_entry`（附带公开 `reviewer_comment_md`）。 |
| [`tools_verifier.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/tools_verifier.py) | Stage 1 挂载各 `[Obs###]` 冻结代码快照并锁定 `rigor_score`；Stage 2 组装注入《全馆摘要锚点包》，强制核验 `novelty_score` 查重闸门（`<=3` 判 `REJECT_DUPLICATE`）与 `significance_score` 防路灯闸门（`<=4` 强转 `MARGINAL_NOTE`），自动溯源填充作者谱系与计算 `overall_score`；支持 `COMPOSITE_FULL_GOAL` 组合终核。 |
| [`tools_library_roles.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/tools_library_roles.py) | 实现 `get_internal_survey_task` 与 `publish_internal_survey_report`（含防越权指令静态检查）；升级 `publish_living_survey` 接收独立 `marginal_notes_md`；升级 `record_conference_minutes` 为 `6000` 字不截断硬校验并自动提取各脉 `peer_takeaways_json`。 |
| [`control_plane/wave_engine.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/control_plane/wave_engine.py) & [`scheduler_rules.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/control_plane/scheduler_rules.py) | ① 第 1 拍组装三问结构化议程 `agenda_json` 与路灯告警；② `execute_approved_wave_verdict` 重写为 **Phase 1 休眠腾槽 + 遗产打捞入队 $\to$ Phase 2 合体豁免 `>50%` 锁 + 生成 `DONOR_MANIFEST.md` $\to$ Phase 3 双模收敛**；③ 升级 `get_question_order_status` 支持 `STOPPED_SOLVED`、`PAUSED_SATURATED`、`CLOSED` 解锁后续子题。 |
| [`tools_works.py`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/mcp_server/tools_works.py) | 修复 `resolve_works_ticket` 写入 `resolution_note` 与精确状态枚举；修复 `upgrade_instrument_with_calibration` 仅结案显式点名工单并留存版本备注。 |

---

### 8.2 DSH Cordis 宿主插件与提示词资产（`greatwall-v6up/dsh_plugin/` & `prompts/` & `agents/`）

| 文件路径 | 精确改造内容 |
| :--- | :--- |
| [`dsh_plugin/package.json`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/dsh_plugin/package.json) & [`lib/config.js`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/dsh_plugin/lib/config.js) | 默认 `maxEffectiveContextWindow` 调为 `360000`；新增配置项 `contextHolidayPct`（默认 `0.52`，范围 `0.42–0.62`）。 |
| [`dsh_plugin/lib/pair_lifecycle.js`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/dsh_plugin/lib/pair_lifecycle.js) | 在 `post-step` 水位巡检中新增 **52% 夜科学绿洲状态机**：到达 52% 时置只读锁 `setSessionReadonly(expSessionId, true)` 并从 `holiday_prompts.yaml` 抽取提示注入；监听 `submit_holiday_bet` 落库或满 2 回合保底解除只读锁。 |
| [`dsh_plugin/lib/read_isolated_sandbox.js`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/dsh_plugin/lib/read_isolated_sandbox.js) | ① 夜科学只读态显式豁免 `submit_holiday_bet`；② `read / glob / grep` 缺省 `path` 自动重写至当前会话绑定的 `worktree_abs_path` 或盲审沙箱；③ 将子串 `'..'` 检查升级为按路径段精确匹配 `segment === '..'` + `realpath` 边界核验。 |
| [`dsh_plugin/lib/runtime/effects_consumer.js`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/dsh_plugin/lib/runtime/effects_consumer.js) & [`orchestrator/wave_conference_runner.js`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/dsh_plugin/lib/orchestrator/wave_conference_runner.js) | ① 新增消费 `RUN_INTERNAL_SURVEY` 副作用，后台非阻塞拉起一次性零外网 `library_chronicler` 完成专题综述并推送到达通知；② 圆桌编排器向 Round 1/2 参会伴随注入第 1 拍 `agenda_json` 三问议程与点对点回复规则；③ 为 `external_surveyor` 透传代理环境变量。 |
| `core_python/prompts/meta_reflection_categories.yaml` *(新建/补全)* & [`core_python/prompts/holiday_prompts.yaml`](file:///d:/antigravity/长城agent设计v6up（Gemini负责）/greatwall-v6up/core_python/prompts/holiday_prompts.yaml) | 完整固化 `C01–C11` 全部 11 类元反思诊断提示词（突出 `C02` 反过度声称、`C08` 吸引子逃逸、`C11` 科研品味）；整理 `1–28` 号夜科学跨界类比提示词供 52% 绿洲专用。 |
| `core_python/agents/*.md` | 同步更新 `library_verifier.md`（三维打分锚点与反过度声称）、`library_chronicler.md`（`Archive Surveyor` 三不铁律与总览边缘分栏）、`conference_chair.md`（禁止数学微操与双模收敛）、`lineage_companion.md`（非阻塞投稿、点对点圆桌回复链与散会后自主写看板）、`explorer.md`（360k 节拍与 52% 夜科学赌注）角色说明书。 |

---

## 第 9 章：四批次稳健交付顺序与 L1/L2/L3 端到端全真验收剧本

### 9.1 四批次稳健交付顺序（每批独立可测、随时可回退）

1. **Batch 1（数据底座、观测快照解耦与硬化收口）**：
   落地 `schema_v032.py`、`migrations.py`、`enums.py`、`isolated_runner.py`（`frozen_code_snapshot_path`）、`tools_companion.py`（解开 `tools/` 目录连坐锁 + 非阻塞 `manuscript_submissions`）、`tools_works.py`（精确 `resolution_note`）与 `read_isolated_sandbox.js`（默认路径重写与精确 `..` 校验）。
2. **Batch 2（微型学术论文库、三维盲审与零外网院内专题综述员）**：
   落地 `tools_verifier.py`（Stage 1 `Rigor` + 反过度声称 `PARTIAL_PASS`；Stage 2《全馆摘要锚点包》+ `Novelty/Significance` + `MARGINAL_NOTE` 分流 + `COMPOSITE_FULL_GOAL` 核验）、`tools_library_roles.py` 与 `effects_consumer.js` 的 `RUN_INTERNAL_SURVEY` 院内专题综述全链路。
3. **Batch 3（脉冲式同行拼图工作坊、三阶段执行器与双模收敛）**：
   落地 `wave_engine.py`（三问议程组装、Phase 1/2/3 三阶段无损拓扑执行、`DONOR_MANIFEST.md`）、`scheduler_rules.py`（多模收敛解锁 `question_order`）、`wave_conference_runner.js`（Round 2 强制点对点回复链）与散会后下代 `PRE_SPAWN` 伴随自主写看板。
4. **Batch 4（`360k` 时钟、37% 完整 11 类元反思与 52% 停码夜科学绿洲）**：
   落地 `meta_reflection_categories.yaml`、`pair_lifecycle.js` 52% 只读绿洲状态机、`submit_holiday_bet` 工具与全套 `agents/*.md` 提示词校准。

---

### 9.2 L1 / L2 / L3 全真验收剧本（Must-Pass Gate）

- **L1（Schema 迁移与契约门禁测试）**：
  1. 在空库、`v020_legacy_sample.db` 克隆体与第三轮真实 `greatwall.db` 克隆体上开启 `PRAGMA foreign_keys = ON` 执行 `init_database_schema`，断言 33 张物理表齐全、历史 `L3-001` 自动回填 `author_node_id / branch_id / family_id` 成功、`PRAGMA foreign_key_check` 0 违例；
  2. 核验 `export_contracts_snapshot()` 精确导出 `53` 个工具且全部通过 DSH Schemastery 严格子集校验（零 `oneOf / anyOf / $ref`）；
  3. 触发器防篡改测试：锁死 Stage 1 后尝试 UPDATE `rigor_score` 必抛 `STAGE1_LEDGER_IMMUTABLE`；尝试绕过 `CLOSED_ACCEPTED` 盲审单直接 INSERT `COMPOSITE_FULL_GOAL` 型 `L3` 必抛 `L3_REQUIRES_MATCHING_VERIFIED_REVIEW`。
- **L2（关键机制集成回归测试）**：
  1. **观测快照解耦与非阻塞投稿测试**：节点跑出 `Obs-001` 后往 `tools/` 新写 `plot_debug.py`，70% 交班调用 `submit_node_handoff(obs_ids=['Obs-001'], manuscript_submissions=[{..., non_blocking: True}])` 一次成功，且原分支当场续生第 2 代节点不锁入 `PENDING_REVIEW`；
  2. **反路灯三维盲审分流测试**：提交一篇与既有 `L3` 等价的重复稿，Stage 2 给出 `novelty_score=2`，断言落入 `CLOSED_DUPLICATE` 不污 `L2/L3`；提交一篇零测度容差修补稿，Stage 2 给出 `rigor_score=8, significance_score=3`，断言内核强制标为 `MARGINAL_NOTE`，且不刷新子题基线、不进总览核心四栏；
  3. **满槽位圆桌三阶段执行测试**：设 `Q1.max_active_branches = 3` 且当前 3 条分支满员（其中 1 条来自占 `2/3` 的主学派），主席同时签发 `[SPAWN_SYNTHESIS, HIBERNATE(salvage_audit=True)]`，断言执行器先休眠腾出第 3 槽并生成遗产打捞盲审单，再成功创建双供体融合分支与 `.greatwall_donors/.../DONOR_MANIFEST.md`，零配额死锁；
  4. **双模收敛解锁 Q2 测试**：配置 `question_order = ["Q1", "Q2"]`，分别验证 `CONVERGE_FULL_COMPOSITE`（两篇互补 `L3` 经盲审组合终核生成 `FULL_GOAL` 总成篇）与 `CONVERGE_SATURATED`（开放题满足最低投入窗后饱和止盈）均能合法将 Q1 收官并自动解锁 Q2 派工；
  5. **52% 夜科学绿洲闭环测试**：模拟探索会话越过 52% 水位，断言 `write / bash / run_isolated_eval` 被只读门禁拦截，唯独 `submit_holiday_bet` 可调；调用 `submit_holiday_bet` 后当场自动解锁全部写与评测工具。
- **L3（桌面端真机全链路冒烟测试）**：
  在 DSH `0.2.2-rc.5` Desktop 加载插件，跑通包含 `Q1 -> Q2` 的迷你双题攻关：观测到一线分支非阻塞投出阶段微型论文、37%+ 节点调用 `request_internal_survey` 收到带精确引用的院内专题综述、波次圆桌完成点对点排雷并经组合完备收敛顺利转场攻克 Q2，全程零静默吞错、零路灯空转。
