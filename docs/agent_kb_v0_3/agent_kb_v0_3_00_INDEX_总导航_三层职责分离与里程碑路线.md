# GreatWall Agent `v0.3.3` 顶层架构总纲与项目根本原则

> **文档定位**：本文是 GreatWall Agent `v0.3.3` 顶层设计套件的总导航，与根目录 [`ARCHITECTURE.md`](../../ARCHITECTURE.md) 严格对齐。全套拆解由 **1 份总纲 + 4 篇独立工程架构论文 + 1 份精确数据库与工具契约规范** 组成，确保任何未接触过历史讨论的架构师、研究者或工程师，仅凭这套文档即可无死角看懂整座系统的真实病灶、制度原理、人机协同工效与工程实现。

---

## 一、GreatWall 三大项目根本原则

1. **第一性原理（First Principles）**：不迷信流行的多智能体噱头，永远回到高难度科研攻关的本质约束出发——大模型在长程任务中为什么会注意力退化、为什么会群体趋同、为什么会过度声称、为什么会在零测度边角料下陷入路灯效应、为什么第一道子题迟迟无法收敛，针对每一处真实病灶给出最简洁直接的制度解法。
2. **钱学森《工程控制论》系统边界律（稳健性优先于防御性）**：真正优秀的系统是由边界清晰、相互配合、整体稳健的组件构成的有机整体。用确定性代码（SQLite 单写者事务、防篡改触发器、双向沙箱守卫、总槽位守恒与 Pre-flight 预校验）焊死并发一致性与科研防伪红线，同时**废除用正则抠百分比、用单一标量公式或低阶传话筒智能体干预学术评议的防御性补丁**，把真正的科学直觉、树级战略方向盘与同行评议自由归还大模型与人类首席科学家（PI）。
3. **清晰自然语言表达原则（Clarity Without Jargon）**：保持学术与工程严谨性，坚决拒绝自造黑话和电报式字数截断——凡是用平实自然语言讲不清楚的设计，往往说明架构本身还没想透。

---

## 二、整座系统的三层运行画面与四大正交工程

```mermaid
flowchart LR
    E1["设施工程 (ARCH_PAPER_01)\n单写者底座 / 双向沙箱 / gw_chief 全景扩权与树森林面板"] -.->|"支撑运行、隔离安全与丝滑人机协同"| CORE
    E2["仪器科学工程 (ARCH_PAPER_02)\n三档四态隔离测量 / 观测代码快照 / 校准升版"] -.->|"提供客观多维实证收据与鉴别探针"| CORE
    subgraph CORE["科研探索、学术发表与脉冲收敛主干"]
        M1["微观与树内自治 (后勤与谱系)\n多游标学派树 DAG × 原子预认领独立 Worktree\n0%->37%元反思->52%夜科学->70%遗嘱与单树杈级前沿演化"] --> M2["中观学术准入 (图书馆盲审)\npapers/<slug>/ 异步送审双区空白沙箱\nStage 1 锁真伪 -> Stage 2 强绑定查重三维评议 -> 固化胶囊"]
        M1 & M2 --> M3["宏观脉冲外环 (图书馆研讨会与《公报》)\n活跃树最前线末端全量参会 -> 去中心化看板交锋\n主席查卷动态追辩 -> 签发三段式《研讨会公报》\n(四通道强制收敛 / 开拓正交树 / 反路灯剪枝 / 带补丁协同放行)"]
    end
```

1. **设施工程（`ARCH_PAPER_01`）**：负责 Node.js 薄插件与 Python 快慢双池单写者内核、按需会话唤醒、8 角色最小权限双向沙箱（放行 `<worktree>/papers/<slug>/`、只读锁定供体与馆藏挂载区、隔离盲审双区、向 `gw_chief` 只读放行外置论文胶囊与节点快照）、60 秒租约并发 Outbox、`epoch_id` 纪元隔离，以及视野与权限全面升级的常驻总控 **`gw_chief`**（对话式协同立项、多游标树与前沿池微操、带修改补丁批复《研讨会公报》、子题解锁与组合终核直发、阳光独立复审与点名打捞、树感知置顶锚点卡与右侧「树森林 · 胶囊 · 公报」工作台）。
2. **仪器科学工程（`ARCH_PAPER_02`）**：负责零学科硬编码的通用隔离评测容器、同一份仪器代码三档调用（`probe / official / heavy`）、四态归因零连坐、四元复合缓存、**观测瞬间轻量代码快照（`frozen_code_snapshot_path`）**，以及自声明正/负校准集 100% 回归升版与工单精确 `resolution_note` 结案。
3. **后勤与谱系工程（`ARCH_PAPER_03`）**：将**学派谱系树（`method_families` 只追加 DAG）**与**动态可调并发铲子配额（`slot_quota`）**解耦；通过单写者原子预认领防 `0%` 抢活撞车、严格按 `parent_node_id` 寻址防看板串台、靠在途占坑声明与祖先证伪实时便签消除并发矛盾；本树两层记忆从 `0%` 起全通，严格切分伴随日常态（纯血未过 `37%` 硬锁外树正向 `L3`，合体树 `gen==1` 探索者与伴随同步归入 `TIER_2_SYN`）与封存参会态；`70%` 实行探索者遗嘱 + 伴随核实双角色接力，以单树杈级 `CONTINUE / WAIT_FOR_LEMMA / CONCLUDE` 与异步胶囊投稿彻底取代旧六级分诊与虚设后勤总管。
4. **图书馆与评审工程（`ARCH_PAPER_04`）**：维护外藏 `[R###]`、不可变 `L3` 微型论文胶囊库（`library_capsules/<L3-ID>/`）与 `L2` 避坑雷达；以纯 SQL 确定性状态盘 + 按需院内专题综述（`library_chronicler` 退出研讨会中场并下架旧活态综述工具）取代常驻四栏手写综述；实行双区空白沙箱通用型两阶段三维同行盲审（补齐 Stage 1 脱敏引用前提与只读公开仪器、宿主强绑定 `review_id` 下的 Stage 2 `get_library_entry` 深度查重、`reviewer_scratch/` 受限 `write`，废除一刀切 `5% / novelty<=3 / 20%` 硬编码，修复组合终核 `REVISE` 外键可空写缺口）；周期性暂停本子题新派发并召集各活跃树最前线已封存末端伴随召开脉冲研讨会，经看板碰撞与主持人查卷动态追辩（`<=3` 轮）后直接签发无字数限制的三段式**《研讨会公报》**。

---

## 三、全院 8 大标准角色 × 内核窄工具分配总表（`CONTRACTS_SCHEMA_VERSION = "0.3.3"`）

> **角色与工具清理说明**：正式退役 `logistics_coordinator` 与 `supervisory_committee` 两个低阶传话筒角色，并彻底从角色激活工具集中下架已淘汰的 `publish_living_survey` 与 `record_conference_minutes`（杜绝大模型误调废弃接口），全院内核窄工具精炼为 **44 个**（另加宿主级 `chief_get_node_recent_activity`）。

| 角色名 | 归属工程 | 外网 / 原生文件 / 终端权限 | 授权挂载的内核窄工具清单（全院去重共 **44** 个） |
| :--- | :--- | :--- | :--- |
| **`gw_chief`** | 设施工程 | 零外网 · 只读 `read/glob/grep`（含工作区及外置胶囊/快照只读资产）· 零写 · 零终端 | 独占 8：`chief_get_overview_snapshot`, `chief_trace_entity`（支持 `family` 全景）, `chief_read`（支持状态盘/公报/看板/遗嘱/胶囊）, `chief_operate`（立项、调树配额、剪枝点穴、跨树合体、带补丁批公报、解锁子题/组合终核、独立复审/打捞）, `chief_send_branch_note`（支持整树广播）, `chief_seed_branch`, `chief_preview_impact`, `chief_propose_control_action`<br/>共享 2：`request_internal_survey`, `get_internal_survey_report` *(+宿主 `chief_get_node_recent_activity`)* |
| **`works_engineer`** | 仪器科学 | 零外网 · 仅写仪器目录 · 受限终端 | 独占 6：`get_works_engineering_queue`, `register_question_instrument`, `upgrade_instrument_with_calibration`, `recompute_stage_b_only`, `update_skill_ledger`, `resolve_works_ticket` |
| **`explorer`** | 后勤与谱系 | 零外网 · 读写本节点 `worktree`（公开输入、供体与馆藏挂载只读；`papers/<slug>/` 放行；52%/70% 切只读）· 受限终端 | 独占 4：`run_isolated_eval`, `request_literature_survey`, `handback_to_chief`, `submit_holiday_bet`<br/>共享 7：`read_lineage_graph`（0% 起限本树）, `get_living_survey`（37%+ 确定性状态盘）, `query_library_catalog`, `get_library_entry`（合体 `gen==1` 豁免双亲胶囊；`37%+` 支持胶囊只读挂载）, `request_internal_survey`（37%+）, `get_internal_survey_report`（37%+）, `submit_works_ticket` |
| **`lineage_companion`** | 后勤与谱系 | 零外网 · 只读本节点 `worktree` · 零写 · 零终端（**封存参会态物理卸载全部写档案与发起综述工具**） | 独占 5：`get_companion_context`, `save_lineage_briefing`, `record_reflection_and_unlock_pull`, `submit_node_handoff`, `submit_conference_statement`<br/>共享 7：`read_lineage_graph`（0% 起限本树）, `get_living_survey`（日常未过37%锁）, `query_library_catalog`（日常未过37%仅放行外藏/避坑/本树）, `get_library_entry`（日常未过37%禁读外树正向 `L3`）, `request_internal_survey`（仅日常 `37%+`）, `get_internal_survey_report`（仅日常 `37%+`）, `submit_works_ticket` |
| **`external_surveyor`** | 图书馆与评审 | **全院唯一可联网** · 物理禁读院内任何文件与表 | 独占 2：`get_survey_requests`, `publish_external_literature_card`<br/>共享 1：`submit_works_ticket` |
| **`library_chronicler`** | 图书馆与评审 | 零外网 · 零终端 · 只读内藏与 Stage 3 受控导出 | 独占 4：`get_chronicler_snapshot`, `get_internal_survey_task`, `publish_internal_survey_report`, `export_stage3_final_delivery`<br/>共享 1：`submit_works_ticket` |
| **`library_verifier`** | 图书馆与评审 | 零外网 · 双区空白沙箱（`submission/` 只读 + `reviewer_scratch/` 受限 `write` + 断网终端） | 独占 5：`get_blind_manuscript`, `submit_stage1_blind_ledger`, `get_unblinded_manuscript_and_peers`, `submit_stage2_unblind_verdict`, `propose_salvaged_lemma`<br/>共享 2：**`get_library_entry`（宿主强绑定 `review_id`，仅 Stage 2 锁盘后只读查全馆）**, `submit_works_ticket` |
| **`conference_chair`** | 图书馆与评审 | 零外网 · 零文件 · 零终端 | 独占 3：`get_conference_dossier`, **`moderate_conference_round`（动态追辩控场）**, `submit_conference_verdict`（签发三段式《研讨会公报》）<br/>共享 4：**`get_living_survey`**, **`query_library_catalog`**, **`get_library_entry`**（均免 `node_id` 直读）, `submit_works_ticket` |

---

## 四、全局字数护栏分级规范（彻底告别“发电报式”截断）

| 类别 | 载体 / 字段 | `v0.3.3` 规范 | 设计理由 |
| :--- | :--- | :---: | :--- |
| **档案、公报与学术论文类**<br>（按需读取，不强塞每次会话） | 《研讨会公报》`communique_public_md`、树委任状 `tree_mandates`、末端排雷 `node_takeaways`、讨论精华 `minutes_md` | **取消硬字数上限**（仅防空 `>= 20` 字；审批卡附 `<=300` 字 `Executive Diff`） | 完整写透完成度对账、接口公式排雷与收敛论证，同时兼顾人类拍板效率 |
| | 研讨会看板单帖 `statement_md` | **`<= 6,000` 字** | 支撑完整推导、反例构造与代码接口交锋 |
| | 按需院内专题综述 `report_md` | **`200 – 16,000` 字** | 窄题不必凑字注水、厚馆藏能深入写透 |
| | 微型论文正文 `papers/<slug>/paper.md` | **`<= 60,000` 字**（且 `<= 256 KB`） | 自包含定理证明、符号定义与误差分析 |
| **会话必注入定额索引/标签类**<br>（保留宽松护栏，防 `O(N)` 膨胀） | 行前看板 `lineage_briefings` & `70%` 交班手记 | **`<= 8,000` 字** | 仅占 `360k` 窗口约 `2%`，宽裕且恒定有界 |
| | `37%` 元反思单轮问答 `turns[i]` | **`<= 1,500` 字/轮** | 足够把带公式的逻辑盲点问清答透 |
| | 学派机制签名 `mechanism_signature / summary` | **`<= 200` 字** | 避免写全数学术语触发误拦截 |

---

## 五、版本演进里程碑纪要（`v0.3.0` $\to$ `v0.3.3`）

1. **`v0.3.0`**：确立微/中/宏三层分离、单写者 SQLite + `runtime_effects` 崩溃恢复、两阶段空白沙箱盲审与 Stage 3 外部不可变冻结终核。
2. **`v0.3.1`**：落地常驻总控 `gw_chief` 三层防失忆上下文、`Human-Mandate Gate` 当面直执运行安排 `run_arrangements` 与四态诚实回执。
3. **`v0.3.2`**：引入观测瞬间代码快照解耦（`frozen_code_snapshot_path`）、三维盲审分流、院内专题综述原型与 `52%` 夜科学停码绿洲。
4. **`v0.3.3`（多游标谱系树、论文胶囊、通用同行盲审、《研讨会公报》收敛与 `gw_chief` 全景协同——当前定稿）**：
   - 退役 `logistics_coordinator` 与 `supervisory_committee` 虚设角色并清理废弃工具（精炼为 8 角色 × 44 窄工具），确立 **「只追加学派谱系树 DAG × 动态可调并发铲子配额 `slot_quota`」** 模型（含原子预认领、按 `parent_node_id` 寻址与单树杈级挂起/收兵粒度），消除六级分诊屎山；
   - 纠正本树两层记忆 `0%` 全开与跨树日常态/参会态物理隔离（补齐合体树初代探索者双亲胶囊权限），落地长代次 `PUBLISHED_AS_<L3-ID>.json` 防重投与挂载胶囊自动引用溯源；
   - 落地不可变 `L3` 微型论文胶囊库（`library_capsules/`）、纯 SQL 确定性馆藏状态盘、双区空白沙箱四项权限补齐（清除标量/正则硬编码，修复组合终核 `open_lemma_gaps` 可空外键与退修链超限闭环）；
   - 确立活跃前沿末端全量参会、动态追辩（`<=3` 轮）与三段式**《研讨会公报》**（四通道强制收敛对账、正交开拓树与反路灯剪枝），并全面升级 **`gw_chief` 只读视野、六大当面直执权（含带补丁批复公报、解锁子题与独立复审）及右侧「树森林 · 胶囊 · 公报」面板工效**。
