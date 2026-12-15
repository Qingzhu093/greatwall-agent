# GreatWall Agent 图书馆与评审工程架构与运行机制详述白皮书（Library & Peer-Review Engineering）

> **适用版本**：GreatWall Agent `v0.5.0`  
> **文档定位（零前提可读原则）**：本文假设读者**没有任何过往对话上下文**，完整详述 GreatWall Agent 的**图书馆与评审工程（Library & Peer-Review Engineering）**。本子系统是全院跨学派知识沉淀、科学质量把关、多专题文献测绘、宏观学术交锋、独立算力制衡与终局交付的中枢。阅读本文后，你可以完整复述：中央图书馆如何用“全院一统只读工作区 View + Clone 协议、类 GitHub 实时轻索引（含 Phase 0 开放科学插件名录）与双路径多篇独立专题综述”根治索引与综述混为一谈的顽疾、纯净三书架与自愈胶囊如何组织全院资产、**颠倒双盲审如何在 Stage 1 过滤噪音并在 Stage 2 回归真正学术双盲审语义（物理剔除外部科学插件、极简三出口与 `FULL_GOAL` 纯学术标签）**、**双场无主席海报学术会 × 同会话两步接力双纪要 × 三席独立旁观算力制衡局（含跨 Harness 原生 `session/fork` 与冷启降级边界、2 位异步客座学者、两场三拍、2 位未参会算力顾问 + 第 3 位终裁官落槌 10 类动作、收敛硬需人类拍板与结账手记懒投影反哺到树）**，以及 Stage 3 外部不可变冻结一步终签如何收口。  
> **阅读说明**：本文以 **`v0.5.0` 完整系统设计规范**为主线撰写，并在第 7 章列出源码模块锚点与当前代码对齐清单。

---

## 目录

- [第 1 章：图书馆与评审工程的使命与四角色无状态分权编制](#第-1-章图书馆与评审工程的使命与四角色无状态分权编制)
- [第 2 章：类 GitHub 实时轻索引、纯净三书架、自愈论文胶囊与外藏情报局](#第-2-章类-github-实时轻索引纯净三书架自愈论文胶囊与外藏情报局)
- [第 3 章：双路径多篇独立专题综述体系（按需触发 × 研讨会后汇流）](#第-3-章双路径多篇独立专题综述体系按需触发--研讨会后汇流)
- [第 4 章：颠倒双盲审（Stage 1 价值横评 → Stage 2 回归真学术双盲的红队沙箱验真）](#第-4-章颠倒双盲审stage-1-价值横评--stage-2-回归真学术双盲的红队沙箱验真)
- [第 5 章：双场无主席海报学术会 × 双纪要测绘 × 三席独立旁观算力制衡局完整机制](#第-5-章双场无主席海报学术会--双纪要测绘--三席独立旁观算力制衡局完整机制)
  - [5.1 设计动机：为什么撤除学术主席、让封存一线本体直出、并把学术交流与算力制衡物理拆开？](#51-设计动机为什么撤除学术主席让封存一线本体直出并把学术交流与算力制衡物理拆开)
  - [5.2 触发条件、按活跃主槽自然数节拍、全树自然休耕开会与慢分支零打断](#52-触发条件按活跃主槽自然数节拍全树自然休耕开会与慢分支零打断)
  - [5.3 参会席位编制（递归 CTE 祖先去重 + 零污染只读 Fork + 2 位首轮异步客座学者）与全院只读工作区](#53-参会席位编制递归-cte-祖先去重--零污染只读-fork--2-位首轮异步客座学者与全院只读工作区)
  - [5.4 双场无主席海报会与三席算力制衡完整状态机（含 `< 24 KB` 零删减三卡首屏）](#54-双场无主席海报会与三席算力制衡完整状态机含-24-kb-零删减三卡首屏)
  - [5.5 每场三拍自然节奏、R2 微批次自然拥挤度反馈与同会话两步接力「双纪要」机理](#55-每场三拍自然节奏r2-微批次自然拥挤度反馈与同会话两步接力双纪要机理)
  - [5.6 三席独立旁观算力制衡局：10 类正交核心动作、5 道 Pre-flight 门禁、2 波保护期与人类收敛硬审批](#56-三席独立旁观算力制衡局10-类正交核心动作5-道-pre-flight-门禁2-波保护期与人类收敛硬审批)
  - [5.7 散会后的自动点火、会后综述触发与本地只读投影无损反哺到树](#57-散会后的自动点火会后综述触发与本地只读投影无损反哺到树)
- [第 6 章：Stage 3 终局交付与外部不可变冻结一步终签](#第-6-章stage-3-终局交付与外部不可变冻结一步终签)
- [第 7 章：源码模块映射与 `v0.5.0` 代码对齐清单](#第-7-章源码模块映射与-v050-代码对齐清单)

---

## 第 1 章：图书馆与评审工程的使命与四角色无状态分权编制

多学派并发科研面临一对天然矛盾：**平时需要高度隔离以保护思想多样性，关键节点又需要高密度交锋、高质量学术评审与低噪音知识复用以产生跨学派跃迁。** 图书馆与评审工程正是为了统筹这一矛盾而设，由四个**完全无状态、按事件按需拉起、用完即销毁**的专职角色构成，物理权限互不重叠（且 `external_surveyor`、`library_verifier`、`library_chronicler` 三类封闭角色在网关与 Phase 0 生态层均被物理剔除全部外部科学插件，确保中立性与沙箱洁净）：

| 角色名 | 物理权限边界（网络 / 文件 / 终端） | 核心职责定位 |
| :--- | :--- | :--- |
| **`external_surveyor`**<br>（对外学术采编员） | **全院唯一可联网**（受控学术引擎 `query_academic_sources` + 原生开放 `web_search / web_fetch`）· **物理禁读院内一切文件与数据库表** · 零终端 | Stage 1 构建多学派正交外部文献图谱（经典基础界 + $\ge 3$ 条正交现代路线）；Stage 2 响应全院脱敏查新单与定向全文深化单，按**单卡单源零私货**产出外藏 `[R###]`（未传 `ref_id` 时内核自动分配） |
| **`library_verifier`**<br>（独立双盲审稿官） | 绝对断网 · **Stage 1**（`library_verifier_s1.md`）：零沙箱、零终端、只读查馆；**Stage 2**（`library_verifier_s2.md`）：全新空白异会话双区盲沙箱（`submission/` 只读且源码零篡改 + `reviewer_scratch/` 受限可写 + 断网 Shell） | 执行颠倒双盲审：Stage 1 秉持 Assume-True 与原题因果相关性做价值横评、查重（水稿仅死于此）并提炼 1–3 条精确 `claims_to_verify`；Stage 2 隐去作者/学派/源树与 Stage 1 评分分档，允许只读查阅脱敏已发表馆藏与工具手册做红队实证验真，合流极简三出口（通过 / 修 `FIX` / 捞 `SALVAGE`，正式废除反客为主的 `propose_salvaged_lemma`）；兼任 Stage 3 终稿冻结包终核 |
| **`library_chronicler`**<br>（知识测绘与终稿官） | 绝对断网 · **零写盘 · 零终端** · 只读全馆内藏、分批精读胶囊与研讨会帖流、Stage 3 受控冻结导出 | ① 承接**双路径多篇独立专题综述**（按需专题综述 + 研讨会后跨树汇流综述），客观穿透不同学派术语勾勒共性结构与空白矩阵（严禁下达路线指令）；② 在双场海报会中间同会话两步接力产出《第一场详尽备忘录》（`ACTIVE` 留书架并供算力局）与约 750 字《第二场轻导引》（`SUPERSEDED` 折叠专喂第二场）；③ Stage 3 仅基于在役 `CORE L3` 汇编终局五件套 |
| **宏观治理只读沙箱席位**<br>（复用 `conference_chair` / `greatwall-db-only` 只读底座，按阶段动态裁剪工具白名单） | 绝对断网 · **专属只读研讨会工作区 `conference_sandboxes/<conf_id>/` + 原生 `read / glob / grep`** · 零写 · 零终端 · 全院跨树只读 `pull_lineage` / `get_library_entry` 本地 Clone | 在 `v0.5.0` 默认模式中物理拆分为三类互不越权的独立席位：① **2 位异构跨界客座理论学者（`conference_advisor`）**：首轮异步加入学术双场，提供不带本树私心的盲区视角；② **2 位独立旁观算力顾问（`portfolio_advisor`）**：从未在学术场发言，散会后背靠背研读全景档案、详尽备忘录与两场结账手记，各自提出算力方案与反共识押注建议；③ **1 位无状态算力终裁官（`portfolio_adjudicator`）**：综合两份独立建议一次性落槌 10 类正交公报动作（含收敛硬挂待人类拍板）；同时底层向后兼容传统单主席模式 |

---

## 第 2 章：类 GitHub 实时轻索引、纯净三书架、自愈论文胶囊与外藏情报局

### 2.1 类 GitHub 轻索引与「JSON 严进 × Markdown 雅出」

中央图书馆与谱系树遵循**同一套类 GitHub `pull / push` 索引哲学**：把**“自动维护的极轻目录索引”**与**“按需拉取的深度正文”**彻底解耦，根绝“把万字长综述硬塞进首屏目录导致每次查馆都爆窗、反过来又逼着模型去压缩删减目录”的荒谬循环。

- **`get_library_overview(question_id, node_id, review_id, conference_id, scope, include_superseded, filter_text, offset, limit)`（全院唯一类 GitHub 纯自动实时轻索引入口）**：
  - **零 LLM 成本、随 `push` 自动同步、彻底退役旧 FTS5 搜索工具**：每当有新 `CORE L3`、`L2` 反例、外藏 `[R###]`、科研工具/插件或专题综述 `[SURVEY-###]` 入馆时，Python 内核实时渲染这份精简 Markdown 目录（`< 12 KB`，远低于 DSH 50 KB Spill 红线）；馆藏超首屏时直接传 `scope / offset` 翻页、`include_superseded=True` 查历史旧版或 `filter_text` 按中英/公式多词子串筛选；Stage 2 盲审调用时物理剥离作者/学派血统与先验总分；
  - **`0%–37%`（`TIER_0`）**：**温和裁剪不报错**，展示本题完整原始目标 `question_goal_md`、可用科研仪器与社区插件名录（含共享工具库），以及全部外藏 `[R###]` 菜单（跨树合体树另附双亲在役 `CORE L3`）；隐藏他树 `L3/L2` 与跨树专题综述以保护早期独立起势；
  - **`37%+` / 参会态 / 主席态**：返回极简 JSON 元数据壳 + Python 实时渲染的纯净 `overview_md`，清爽列出六块轻量索引：
    1. 本题完整原始目标 `question_goal_md`（绝不阉割）；
    2. 可用科研仪器、社区科学插件与共享工具库名录（标注 `authority_level`、健康状态与一句话用途）；
    3. 典藏突破架在役 `CORE L3` 目录（按学派分组，含标题、核心成立域摘要、直露 `API:` 签名，以及已折叠 `SUPERSEDED` 计数）；
    4. 跨树反例架 `[L2]` 目录与开放悬赏清单（默认展示全部 `LOAD_BEARING` + 最近活跃 Top-15 条 `NON_BLOCKING`，防长跑堆积）；
    5. 经典外藏文献架 `[R###]` 书目；
    6. **多篇已发布专题综述清单（`[SURVEY-###]`）**：仅列出每篇综述的编号、标题、专题焦点、产出路径（按需/波次会后）、一句话摘要与更新时间——**绝不把综述全文塞进首屏**！
- **`get_library_entry(entry_id, ..., detail_level, mount_to_worktree)`（按需 `pull` 精读、只读挂载与 1-hop 反向引用）**：
  - 支持统一按编号精读全馆五类一等对象：**`L3-###`**、**`L2-###`**、**`R###`**、**`SURVEY-###`**（专题综述全文）与 **`INST:<instrument_id>`**（活跃及已退役科研工具/社区插件完整手册），并原生附带类 GitHub 风格的 1-hop **`related_entries`**（`cites / cited_by / supersedes / superseded_by`，Stage 2 仅暴露馆藏编号，绝不泄露作者与节点 ID）；
  - 当读取论文或执行 `mount_to_worktree=True` 挂载胶囊到 `.greatwall_library/<L3-ID>/` 时，默认 `detail_level="summary_and_api"`（严格控在 **`<= 3,600 B`**），直呈摘要、精确成立域、`CAPSULE_API.md` 接口卡与附件目录表；需要深读某节正文或某份附录脚本时再传 `detail_level="full"` 或 `attachment_rel_path`。

### 2.2 纯净三书架与「决策改变试金石」

中央图书馆只保留三座职责极其清晰的纯净书架（辅以独立的多篇专题综述架 `SURVEY-###`）：

1. **典藏突破架 `[L3-###]`（`internal_research_ledger`，`ledger_type='L3_VERIFIED'`，`entry_tier IN ('CORE', 'SUPERSEDED')`）**：
   - 入馆唯一准绳——**决策改变试金石**：*“这篇工作若成立，是否直接推进了原始科学目标（`question_goal_md`），且另一位称职的跨学派研究者读完后，是否会实质改变其后续研究决策，或直接站上新的推演阶梯？”*
   - 正负成果平权入馆：`POS_THEOREM`（正向定理/新构造/新基线）、`NEG_COUNTEREXAMPLE`（重大构造性反例）、`BARRIER_PROOF`（严密结构不可能障碍证明），辅以 `updates_baseline` 标记是否刷新基线；
   - **源头原子退场防灌水**：当同路线新突破全面超越覆盖旧版典藏时，Stage 1 预锁定、Stage 2 落锤合流时通过 `confirmed_supersedes_ids` 同事务将旧版置为 `entry_tier = 'SUPERSEDED'` 并写入 `SUPERSEDES` 边，在常规轻索引中默认折叠（仍支持 `include_superseded=True` 溯源），保持在役 `CORE` 典藏高信噪比。
2. **跨树反例与证伪架 `[L2-###]`（`ledger_type='L2_FAILURE_RECORD'`）**：
   - 专收三类全院通用的硬核负资产：① Stage 2 沙箱实锤反例击穿的错误命题（`REFUTED`）；② `VERIFIED_NARROWED` 削去水分后剥离出的普遍越界失灵区间；③ 同一稿件退修链累计满 2 次退修仍未消解或退修节点确认无法修补的实质硬伤（`UNRESOLVED_OBJECTION`）；
   - 同步投影至只读视图 `v_library_avoidance_radar`（避坑雷达）；普通工程代码报错（`CANDIDATE_ERROR`）严禁入 `L2`。
3. **人类经典文献架 `[R###]`（`external_literature_cards`）**：
   - 由全院唯一联网角色 `external_surveyor` 通过受控学术引擎 `query_academic_sources`（直连 OpenAlex / arXiv / Crossref / Wikipedia MediaWiki REST API，支持服务端提取 arXiv HTML / `ar5iv` / TeX 源码 / OA 正文中的定理与公式段落）构建；
   - 严守**单卡单权威来源、零私货**铁律（只忠实摘录原文献定理、前提与算子，严禁夹带自编公式），并如实标注 `read_depth`（`abstract_only / specified_sections / full_text`）与 `is_unverified_external = 1`；全院探索者、伴随与研讨会主席均可提交脱敏查新单或通过 `deepen_ref_id` 请求对某张高价值卡做全文深化。

### 2.3 自包含微型论文胶囊（`10 MB / 64 文件` 自愈打包与超大纯数据优雅省略）

探索者在工作树 `<worktree>/papers/<slug>/` 下撰写待送审稿件，标准结构为：
- `paper.md`（正文 `<= 60,000` 字 / `256 KB`）；
- `CAPSULE_API.md`（含可复用代码时必填，即插即用接口说明）；
- `appendix/`（可复现核心代码与推导脚本）；
- `supporting/`（实验佐证数据与日志）。

**自愈打包与优雅省略协议（`paper_capsule.py`）**：
- 胶囊总上限 `10 MB`，核心收录文件上限 **`64` 个**；凡 `>= 1 MB` 或 `.log` 文件自动归集至 `supporting/raw_logs/` 并由内核自动生成 `capsule_manifest.json`（零手工搓哈希）；
- 当实验目录内产生超量或超大的纯数据文件（如大 `.csv / .json / .npy / .txt`）时，内核**绝不直接报错阻断只读交班**，而是优雅跳过这些超量纯数据文件、保留全部核心代码与正文，并自动生成清晰可读的 **`OMITTED_LARGE_DATA.md`**（标明被省略文件的原始位置与体量，提示审稿官勿误判为缺失文件）。
- 稿件录用入 `CORE L3` 后，内核原子冻结整座胶囊至 `$PLUGIN_DATA/workspaces/<ws_hash>/library_capsules/<L3-ID>/`，并自动附上公开审稿单 `PEER_REVIEW.md`。

---

## 第 3 章：双路径多篇独立专题综述体系（按需触发 × 研讨会后汇流）

彻底告别“一个子题全生命周期只能硬塞进唯一一篇覆盖式综述”的瓶颈，GreatWall `v0.5.0` 维护借鉴 *The Station* 又与 GitHub 轻索引完美解耦的**多篇独立专题综述体系（`library_surveys`，编号 `SURVEY-###`）**，并在同一张洁净书架上自然收纳双场研讨会产出的《第一场详尽备忘录》（绝不覆盖旧表全景地形图）。

### 3.1 核心设计原则

1. **多篇并存、按专题演进、互不覆盖**：
   - 同一个子题下**允许同时存在多篇独立专题综述**（例如：`SURVEY-001`《几何与拓扑约束路线对比综述》、`SURVEY-002`《数值稳定性与边界失效图谱》、`SURVEY-003`《Wave 5 跨学派汇流与外藏覆盖度综合评述》）；
   - 每篇综述拥有独立 `survey_id`、`topic_slug`（专题标识）、`survey_kind`（`ON_DEMAND_TOPIC` 按需专题综述 / `POST_CONFERENCE_SYNTHESIS` 会后汇流综述）、`revision`、`title`、`one_line_summary`（直接自动浮现在 `get_library_overview` 轻索引中）、`body_md`（倡导 `1,500–8,000` 字 / 防爆熔断 `24,000` 字）以及经库实存校验的 `cited_entry_ids_json`；
   - 仅当编年史官明确针对**同一 `topic_slug` 专题**进行深化更新时才递增该专题的 `revision`（旧版可归档溯源），写新专题绝不会顶掉其他专题的综述！
2. **纯客观测绘铁律（零路线指令）**：
   - 无论哪条路径产出的综述，断网 `library_chronicler` 都只做**穿透不同学派私有术语的客观测绘**：梳理共性底层数学/科学结构、已确立的 `CORE L3` 阶梯、带精确前提的 `[L2]` 证伪边界、外藏 `[R###]` 覆盖度空白矩阵以及仍敞开的分歧点；**严禁替探索者发明点子或下达行政路线指令**。
3. **无损分批精读防 Spill**：
   - `library_chronicler` 启动时先调用 `< 28 KB` 的轻量快照 `get_chronicler_snapshot`（永久完整保留 `question_goal_md` 原文，拿回全量紧凑目录、上一版同专题底稿、本波 `wave_delta`、外藏覆盖度空白矩阵与关联研讨会楼层索引），再按需用 **`read_chronicler_items`**（单次 `< 36 KB`）和 **`read_conference_posts`** 分批无损精读具体条目全文与帖流，彻底杜绝 50 KB 截断漏读。

### 3.2 两条并行产生路径（均完整保留、各司其职）

| 产生路径 | 触发主体与时机 | 典型内容焦点 | 生命周期与消费方式 |
| :--- | :--- | :--- | :--- |
| **路径 A：按需触发专题综述**<br>（`ON_DEMAND_TOPIC`） | `37%+` 探索者、伴随导师、研讨会主席或 `gw_chief` 在研究推进中针对某个具体细分主题/交叉领域调用 `request_topic_survey(question_id, topic_slug, focus_md, seed_entry_ids)` 异步发起（带轻量频控防刷单） | 深度横向比对某一具体科学子问题下的多篇 `CORE L3`、相关 `[L2]` 失效边界与经典外藏 `[R###]`，直接服务于一线研究者做跨派校准或准备跨树合体 | 落盘为独立 `SURVEY-###`，标题与一句话摘要立即浮现在 `get_library_overview`；全院研究者随时调 `get_library_entry("SURVEY-###")` 按需精读 |
| **路径 B：研讨会后 / 累积更新全景地形图**<br>（`POST_CONFERENCE_SYNTHESIS`） | ① 每波脉冲研讨会结案时确定性自动入队 Outbox `RUN_TOPIC_SURVEY`；② 同一子题自上次综述以来累计新增 **`>= 3` 篇在役 `CORE L3`** 时自动轻触发一次刷新，维护 `topic_slug="global_landscape"`（倡导 `1,500–8,000` 字 / 熔断 `24,000` 字） | 面向 `37%+` 一线探索者的《全域机理地形图与跨学派等价字典》（严禁写成行政会议流水账）：写透① 跨学派术语/符号等价翻译表、② 已锁死可直接拼装的定理/常数/胶囊积木、③ `[L2]` 证伪禁区的精确成立前提、④ 距原题完整闭合尚缺的关键拼图 | 落盘为独立 `SURVEY-###` 并绑定 `linked_conference_id`，与路径 A 按需专题在书架上并列共存、互不覆盖 |
| **双场中间双纪要测绘**<br>（`wave_<W>_session1_memo` & `wave_<W>_session1_brief`） | 双场无主席海报学术会第一场 R3 结账完毕后，自动唤醒断网 `library_chronicler` 在同会话 `gw-chron-<cid>-s1min` 内两步接力完成 | ① **详尽备忘录**（`*_session1_memo`）：完整记录第一场源码实锤、分歧边界、夜科学/开放线索与未触碰外藏，不设窄截断，为后端三席算力局提供全景客观依据；② **约 750 字轻导引**（`*_session1_brief`）：仅作极简路标，标清已聊透热点与尚未翻开的空白角落，专喂第二场破除“白熊效应” | 详尽备忘录以 `ACTIVE` 留在图书馆书架供全院按需查阅（不覆写全景地形图 `subproblem_archive_maps`）；轻导引自动落库为 `SUPERSEDED`（不占默认书架、不覆写 `linked_survey_id`、留底可审计），并原子切入 `SESSION2_R1_POSTERS` |

### 3.3 全院 8 角色差异化 `Index → Pull` 视图矩阵（绝不预挂全馆，自适应 Clone 与无损分页）

图书馆严格遵循 **「MCP 轻索引（`< 12 KB`）→ 显式按编号 `Pull`」** 两步律：既绝不在 37% 一键把全馆文件塞进工作空间（防止模型盲目通读烧穿上下文），也不一刀切把几十 KB 全文塞进 MCP JSON 撞 50 KB Spill。`get_library_entry` 由内核根据调用方的**隔离/脱敏权限**与**物理沙箱形态**自动投影最匹配的视图：

| 调用角色（及阶段） | 权限与脱敏边界 | 显式 `Pull` (`get_library_entry`) 自动投影视图 |
| :--- | :--- | :--- |
| **`explorer`（`0%–37%` / `37%–85%`）与配对期 `lineage_companion`** | `0%–37%` 仅外藏 `[R###]` 与 `INST`（合体树含双亲 `CORE L3`）；`37%+` 全馆开放 | **独立可写 `git clone` 视图**：内核将 `L3-###` 完整胶囊或 `SURVEY / L2 / R / INST` 的 `README.md` 独立拷贝（Copy）至工作树本地可写目录 `.greatwall_library/<ID>/`（远端不可变原件物理安全），MCP 仅返 `< 1.5 KB` 目录清单与章节大纲 `toc`，由 Agent 用原生 `read / grep / import` 按需读用或原地实验改造（0 Spill） |
| **`library_verifier` · Stage 2（双区盲审沙箱）** | 物理剥离作者/学派血统与敏感注释（双盲脱敏） | **脱敏只读 `git clone` 视图**：内核将经统一脱敏正则清洗后的只读副本检出至 `blind_sandbox_<rev>/.greatwall_library/<ID>/`，供红队直接 `read / grep / pwsh` 核对前置定理成立域 |
| **客座学者、三席算力官与封存一线参会只读 Fork** | 全馆只读 + 全院跨树只读（零写、零终端、零 push） | **全院统一只读 `git clone` 视图（告别 MCP 搬文本妥协！）**：客座学者与三席算力官检出至外置专属只读工作区 `conference_sandboxes/<conf_id>/.greatwall_library/<ID>/`（及 `pull_lineage(checkout)` 至 `.greatwall_donors/<nid>/`），封存一线探索者只读 Fork 检出至原只读工作树 `.greatwall_library/<ID>/` 与 `.greatwall_donors/<nid>/`，MCP 仅返 `< 1.5 KB` 大纲，全员统一使用原生 `read / glob / grep` 精准审阅 |
| **`library_verifier` · Stage 1（零沙箱）** | Stage 1 零沙箱零原生工具 | **受控无损分页纯文本视图**：自动返回正文切片（支持 `body_offset / body_limit`，单页硬控防 Spill）与 1-hop `related_entries` |
| **`library_chronicler` / `gw_chief` / `external_surveyor` / `works_engineer`** | 各司其职（外采员唯一联网且物理零院内视图） | 测绘官与总控走专属分批只读接口（`read_chronicler_items` / `chief_read`）；仪器科走 `get_works_engineering_queue` 轻索引与按 `ticket_id` 单查 |

---

## 第 4 章：颠倒双盲审（Stage 1 价值横评 → Stage 2 回归真学术双盲的红队沙箱验真）

**怎样区分选题、真伪与可修复性**。编辑先问“如果成立，这份稿件会改变哪项既有结论”。可以用一个最短的反例搜索任务表达怀疑。清单要保留对象、量词和边界，不能把连通树扩写成任意森林。独立复验从匿名清单和稿件出发，逐条报告检验范围、证据与结论。一份只声称通用正确性的算法稿，遇到一个满足全部前提的反例，主张即被推翻。改写成另一个算法属于新工作。若原主张仍成立，仅缺可补的证明环节或附件，才走修订。可独立成立的局部命题需说明缩小后的适用域。

**如何核对一次复验**。原稿区 `submission/` 内只有一份由账本投影的 `CLAIMS_TO_VERIFY.md`，验算脚本放在 `reviewer_scratch/`。中断后先核对审稿状态和提交物版本。即使收到工具成功回执，也要读最终裁决、实际书架与后续任务。启动时排除个人扩展，在平台仓库之外准备独立数据目录。若评审读了平台实现去猜字段，保留故障轨迹并单列该样本。没有看到作者名也不足以证明隔离合格。


### 4.1 为什么要“颠倒两段”且必须“回归真正学术双盲审语义”？

1. **为什么先做 Stage 1 价值横评，再做 Stage 2 沙箱红队验真（颠倒双盲审）？**
   - 独立沙箱复跑验真是整座系统算力最昂贵的环节。如果每篇低价值边角稿或换皮重复稿都先建沙箱跑十几分钟红队验算，最后才在解盲横评时发现“跟已有 `L3-001` 同构重复”或“纯属偏题元工程”，算力就会白白烧光；
   - 将两阶段彻底颠倒并拆成**两个完全独立的空白会话**后：零沙箱、零终端的 Stage 1 先用极低成本把重复稿和偏题噪音稿干净过滤掉，并为有潜力的稿件提炼 1–3 条精确可证伪的 `claims_to_verify`；只有真正值得验真的少数稿件（`CORE_L3` 候选与 `TREE_VERIFIED` 候选）才进入 Stage 2 接受深度红队沙箱验真——**好钢全用在刀刃上，同时绝不免审发任何徽章**。
2. **为什么 Stage 2 必须回归真正的学术双盲审语义（而非连公共图书馆一起屏蔽）？**
   - 借鉴 *The Station*（AI Reviewer 对照公开 Archive 审稿）与 *Cogentic*（Adversarial Verifier 基于共享已证 Verified Ledger 找硬伤），以及人类学术界通行百年的双盲审常规：
     - **真正应当物理屏蔽的（身份与先验偏见）**：作者节点 ID、学派树 ID、父子血统、未发表的源工作树 `worktrees/`，以及 Stage 1 给出的 `N/S` 分数与 `candidate_tier`（彻底隔绝人情光环与编辑部先验分锚定）；
     - **理应向红队开放的（已公开发表的公共科学文献与工具手册）**：允许 Stage 2 只读查阅**脱敏后的已发表中央馆藏**（`CORE L3 / L2 / R### / SURVEY-###`，内核物理剥离其中的 `author_node_id / author_family_id / author_branch_id` 作者血统列，只呈科学正文与 `exact_verified_scope_md`）以及科研工具手册（`INST:<id>`）。
   - **治本收益**：当稿件第 3 步声称“由 `[L3-001]` 可得……”时，红队可以立刻调阅 `[L3-001]` 的精确成立域核查作者有没有**断章取义或越界引用**，同时也能准确核实或剔除稿件的 `confirmed_citations`（彻底消灭“看不见馆藏只能拿 `Obs-###` 瞎填引用”的语义撕裂）。

### 4.2 一次性双区空白沙箱与同树 5 代增量 Diff 快车道（`blind_sandbox.py`）

进入 Stage 2 的每一单盲审，都会在工作区外现建一座零历史残留的独立沙箱 `$PLUGIN_DATA/.../blind_sandboxes/blind_sandbox_<review_id>/`：
- **`submission/`（递归 `0o444 / 0o555` 物理只读 · 源码零篡改 + 结构化安全脱敏 + 完整交付物镜像）**：挂载待审手稿胶囊（可执行源码 `.py / .sha256` 等一律二进制 `shutil.copy2` 零触碰；`.md / .txt` 文档与结构化 `.json / .yaml / .yml / .csv` 及 `obs_snapshots/` 经 `blind_sanitize.py` 安全脱敏清洗身份字段而完整保留数值结构；自动镜像同级 `deliverables/{code,logs,dev}` 与 `.jsonl` 日志；`paper.md` 容限放宽至 `120 KB`，单文件/总正文熔断 `1 MB`）、`CLAIMS_TO_VERIFY.md`（当审稿单为退修复审 `revises_review_id` 非空时，内核自动在文件顶部注入 4 行退修复审口径说明，提醒红队对照新修订稿核查修复进展而不被首审静态旧表述误导）、已绑观测快照 `obs_snapshots/<obs_id>/`、公开工具手册 `instruments_readonly/`（彻底移除顶层冗余旧 `tools/` 硬链接），以及可能存在的 `OMITTED_LARGE_DATA.md`；
  - **三级母本与增量 Diff 自动挂载**：无论是退修重投、显式修订单，还是同树 5 代内已审祖先的迭代演进稿（按 `origin_research_node_id` 精确命中包含退修转正在内的前序已审稿），内核仅挂载母稿论文目录/正文与附录至 `parent_baseline_readonly/`（**物理排除节点内部 `README.md` 防泄露学派身份与内部笔记**）并生成 `INCREMENTAL_DIFF.md`；
- **`reviewer_scratch/`（唯一可写区）**：供红队在断网 Shell 中自由编写反例构造脚本、极端边界压力测试与独立复算代码（归档 `verification/` 时仅收精炼复验脚本，跳过 `runs_tmp / __pycache__ / *.jsonl`）；
- **轻回执防 Spill + 幂等复用 + 强制清理**：`get_blind_verify_sandbox` 只返回沙箱路径、命题清单与紧凑观测摘要（`< 15 KB`，0 Spill）；沙箱带 `.sandbox_ready.json` 支持重试复用，审稿结束在 `try/finally` 中用 `_rmtree_force` 递归清除只读位并彻底销毁。

### 4.3 颠倒双盲审完整状态机与确定性合流矩阵

```mermaid
flowchart TD
    Sub["📄 异步非阻塞送审<br/>papers/<slug>/ 自愈胶囊或纯理论证明（探索期匿名撰稿）"] --> S1["⚖️ Stage 1：编辑部价值横评 (STAGE1_TRIAGE · 零沙箱/零终端/<28KB 分页)<br/>Assume-True 假设 + 原题因果相关性 + 消除端到端系统集成降档倒挂<br/>锁定 novelty_score (N), significance_score (S), candidate_tier, 1–3 条 claims_to_verify"]

    S1 -->|"REJECT_DUPLICATE"| Dup["🗑️ 零沙箱轻结案 CLOSED_DUPLICATE<br/>(水稿与撞车仅死于 Stage 1)"]
    S1 -->|"REJECT_LOW_VALUE"| Low1["🗑️ 零沙箱轻结案 CLOSED_LOW_VALUE<br/>(不污染 L2 反例架)"]
    S1 -->|"PASS_TO_VERIFY<br/>CORE_L3 或 TREE_VERIFIED"| S2["🔒 Stage 2：全新空白异会话真双盲红队沙箱验真 (STAGE2_BLIND_VERIFY)<br/>源码二进制拷贝零篡改 · 排除父 README.md · 开放脱敏公共馆藏与工具手册<br/>独立复算/构反例 -> 极简三出口终裁（正式下线 propose_salvaged_lemma）"]

    S2 -->|"出口 1：VERIFIED_FULL / VERIFIED_NARROWED"| MergeTier{"Stage 1 candidate_tier<br/>与窄化后实质价值判定"}
    S2 -->|"出口 2：NEEDS_CRITICAL_FIX<br/>1–3 条致命硬伤"| FixBranch{"修 (FIX) 轮次检查<br/>CORE_L3 <= 2 轮 · TREE_VERIFIED <= 1 轮"}
    S2 -->|"出口 3：REFUTED<br/>实锤反例击穿"| L2Ref["⚡ 第一步：立刻沉淀 [L2-###] (REFUTED)<br/>第一时间全院避坑"]

    MergeTier -->|"CORE_L3 且窄化仍具跨派价值"| L3["🏛️ 中央典藏 [L3-###] (CORE)<br/>author_node_id 源头归属 origin_research_node_id"]
    MergeTier -->|"TREE_VERIFIED 或窄化缩水为局部特例"| VIT["🌿 原子回写 [✅ Tree-Verified] 徽章至 origin_research_node_id<br/>多稿回执经 review_queue 全量聚合不覆盖"]

    FixBranch -->|"未超限"| ShortSlot["🔄 挂退修轨【修 FIX】短槽<br/>重投传 revises_review_id 跳过 S1 直通 S2 · 放弃沉 L2"]
    FixBranch -->|"超限"| L2Obj["⚡ [L2-###] (UNRESOLVED_OBJECTION)<br/>终结退修链"]
    FixBranch -->|"COMPOSITE_FULL_GOAL 缺胶水引理"| Gap["🎯 写入 LOAD_BEARING 悬赏榜"]

    L2Ref -->|"填 salvage_target_md 且非二次打捞单"| SalvageSlot["🛟 挂退修轨【捞 SALVAGE】短槽 (限 1 轮)<br/>剥离重写独立短稿 -> 重投必须重走 Stage 1 重新定档<br/>放弃不重复写 L2"]
    L2Ref -->|"无料可捞 (salvage_target_md 为空)"| DoneRef["🏁 直接结案，零退修浪费"]
```

### 4.4 关键评审红线与信号灯联动

1. **Stage 1 四大铁律**：
   - **精准区分 `Assume-True` 技术假设与编辑部科学把关**：`Assume-True` 只禁止零沙箱时肉眼瞎猜“代码有 bug / 数字造假”，**绝不禁止编辑部按科学价值与实质增量果断 Desk Reject**！首屏内置 `peer_surveys` 与 `peer_core_l3 / peer_l2`，凡自我套娃审计/重算旧地板、换词复述已知 `L3/L2/SURVEY` 既定事实、无新机制的边角微调，或脱离 `question_goal_md` 的系统元工程副题（$S \le 4$ 硬阻断入 `CORE_L3`），必须直接 `REJECT_LOW_VALUE` 或 `REJECT_DUPLICATE`（`duplicate_of_entry_id` 支持指向在役 `L3` 或 `L2`）；
   - **拆除 `TREE_VERIFIED` 的免拒回收站属性**：`TREE_VERIFIED` 须提出本树此前未确立的新机制/新引理/新构造反例或实质刷新本树可复现基线，严禁把无增量稿降档塞进 `TREE_VERIFIED` 浪费 Stage 2 沙箱算力；历史误收旧条目绝不构成放行先例（反先例级联）；
   - **零泄露 `claims_to_verify`**：提炼 1–3 条精确、可在沙箱内证伪的核心命题（每条聚焦 1–2 个决定性证伪抓手，避免堆砌冗长检查单把 Stage 2 拖成半小时审计），且绝不夹带作者、学派、`N/S` 或 `candidate_tier`。
2. **Stage 2 四大铁律**：
   - **用活 `VERIFIED_NARROWED`**：严格区分“全盘坍塌（`REFUTED`）”与“剥离越界外推后核心局部结论在精确子域 `exact_verified_scope_md` 内扎实成立（`VERIFIED_NARROWED`）”；
   - **防伪完成与去过拟合 `FULL_GOAL` 校验（回归纯学术标签）**：凡 `VERIFIED_NARROWED` 或等价未证难题归约（`is_equivalent_reduction=true`）严禁标为 `FULL_GOAL`；**仅当本题存在人类在 `Parse 0` 显式授权的 `BENCHMARK_GATE` 官方基准尺时**，申报 `FULL_GOAL` 才需绑定对应门禁观测收据，其他开放学科全权交由红队基于数学证明与客观实证作实质判断；**`FULL_GOAL` 仅作为学术标签沉淀并透出于 `card3.full_goal_core_l3_ids`，不再绕过研讨会与人类直接拉闸切 Stage 3**！
   - **极简三出口与沉船打捞退修轨（正式下线 `propose_salvaged_lemma`）**：Stage 2 红队不再反客为主替作者代写新稿；若判 `REFUTED`，第一步立即沉淀 `[L2]`，同时若审稿官在可选字段 `salvage_target_md` 中明确指出文中某局部引理独立严密可捞（且母单 `salvaged_from_review_id` 为空、非二次打捞单），内核自动向原节点挂接退修轨【捞 `SALVAGE`】（限 1 轮，交由原作者派系的退修专员剥离重写并重走 Stage 1 重新定档）；若通篇无料可捞则直接结案零浪费；红队自产 `[L2]` 须附独立收敛核验或验证探针并设搜索脚本计算上限；
   - **执行通道全挂禁盲判**：若待验主张依赖代码运行而沙箱终端发生系统级故障导致根本无法执行，先报修 `submit_works_ticket(INSTRUMENT_ERROR)` 并结束回合，绝不盲判结案。
3. **非自审隔离、引用核验与信号灯联动**：
   - 盲审官严禁与投稿节点或伴随同会话；Stage 1 锁盘由触发器 `trg_reviews_lock_stage1` 永久锁定 `(stage1_ledger_json, novelty_score, significance_score, candidate_tier)`；
   - `confirmed_citations` 仅收录真实存在于中央馆藏或外藏的引用 ID（实验观测编号 `Obs-###` 归 `bound_obs_ids_json` 独立管理，内核自动剥离误填的 `Obs-###` 绝不误杀终判）；
   - **路灯预警（`STREETLIGHT_WARNING`）**：仅新增在役 `CORE L3` 才重置 `completed_nodes_since_last_l3 = 0`（`VERIFIED_IN_TREE` 不重置）；**饱和参考信号（`SATURATION_CANDIDATE`）**：连续 2 波无新增当前口径在役 `CORE L3` 点亮供主席研判。

---

## 第 5 章：双场无主席海报学术会 × 双纪要测绘 × 三席独立旁观算力制衡局完整机制

> 本章用最高颗粒度完整拆解 GreatWall Agent `v0.5.0` 的默认宏观治理体系（`wave_conference_mode = "dual_poster_council"`），确保任何零上下文读者与施工协作者无需翻阅源码即可完整理解并复述从脉冲建会、双场无主席海报学术交流、同会话两步双纪要、三席独立旁观算力制衡到会后本地投影无损反哺到树的每一环（底层亦完整保留传统单主席双大区模式 `legacy_chair` 以兼容历史测试与可选切换）。

### 5.1 设计动机：为什么撤除学术主席、让封存一线本体直出、并把学术交流与算力制衡物理拆开？

在长程多学派科研与受控宏观治理消融实验中，我们观察到旧式“伴随代理人参会 + 学术主席主持 + 学术区/算力区同桌连开”的架构存在四条根源性失灵：

1. **为什么让「封存一线探索者本体只读 Fork」直出，而不是让伴随导师代打？**
   - 伴随导师的日常职责是挑刺审查与整理遗嘱，一旦派他们代表学派上会，极易把原本应当发散启发的学术交流异化成“严密性道德内卷与会计学院式挑错”；反观亲手写过代码、实测过反常现象、撞过真实南墙的一线探索者，才真正拥有对原题底层结构的一手直觉与科学信念。采用零污染只读 `Fork` 让最新封存节点的一线探索者本体参会，既完整保留其鲜活一手记忆，又绝不打断后台继续推进的新一代节点。
2. **为什么撤除学术主席，转而采用「无主席海报展 + 2 位首轮异步客座理论学者」？**
   - 在大模型共同体中，只要存在一位有权“总结定调、点名追问”的学术主席，后训练带来的权威顺从倾向就会迅速把所有与会者吸附到主席的叙事口径上，扼杀少数派洞见；同时，当并发实验室扩展到 10–30 席时，主席集中控场也会成为明显的上下文瓶颈。撤除学术主席、改用**去中心化的海报展（R1 挂海报 → R2 微批次逛摊 → R3 反共识结账）**，再平行引入 **2 位不带任何本树私心的异构跨界客座理论学者**在首轮异步发帖照亮共享盲区，既天然具备 10–30 席的扩展性，又把审稿/证伪的职责清晰留给独立双盲审，让学术会真正回归思想碰撞与原型萌芽。
3. **为什么必须开两场、且中间必须由 `library_chronicler` 写「一详一简」双纪要？**
   - 实验反复证实，无论规则怎么打磨，单场会议的群体注意力天然会被 1–2 个最成熟显眼的热点话题吸干，冷门外藏文献 `[R###]`、粗糙但高潜的夜科学火种与激进新原型很难抢到讨论带宽；
   - 如果直接加开第二场、并把第一场的一份长纪要喂给第二场，测绘官出于“信息保全焦虑”会把第一场全部悬案细节写满，结果反而触发强烈的“白熊效应”，把第二场重新吸回第一场的旧坑。拆成**同会话两步接力双纪要**——先安心把第一场所有源码铁证、分歧边界、夜科学/开放线索与未触碰外藏无损写入《第一场详尽备忘录》（归档留书架并完整交予后端算力局），再轻装凝练一份约 **750 字**的纯路标《第二场轻导引》喂给第二场——就能在“零信息丢失”与“彻底摆脱旧热点引力”之间取得完美平衡。
4. **为什么把「学术讨论」与「算力分配」物理拆开，改由「三席独立旁观算力制衡局」裁决？**
   - 让带着本树私心的一线选手在会上直接讨价还价槽位，学术讨论就会立刻滑向本位护短与保守维稳（谁也不敢提议休耕老树、开正交新树或做大单跨树合体）；而如果只靠单一算力主席一言堂，又容易受单一模型偏见左右。因此，学术双场**绝不发放任何算力账本、不聊槽位争抢**，只聊科学、夜科学、开放线索与冷门外藏；散会后，交由从未在学术场发言的 **2 位异构独立旁观算力顾问**背靠背审阅全局事实与两场成果、各自出具含“反共识押注”的算力方案，最后由 **第 3 位无状态算力终裁官**综合两份独立建议一次性落槌，真正实现“裁判与运动员物理分离”和“稳健 × 激进双视角制衡”。

### 5.2 触发条件、按活跃主槽自然数节拍、全树自然休耕开会与慢分支零打断

1. **三种清晰直白的建会条件（`wave_engine.py:check_and_open_wave_conference`）**：
   - **按活跃主攻槽位自然数自动触发**：子题处于 `DISPATCHING` 且无进行中研讨会，当本波新封存主线/预备队节点数 `completed_nodes_since_last_conference >= threshold`（退修纯叶子不计入）时自动建会：
     - 若配置了显式 `wave_conference_trigger_nodes`（允许人类/总控按需调节），直接以该数值为阈值；
     - 否则按当前活跃主攻算力与在途节点自然数计算：
       $$\text{effective\_slots} = \max\Big(\sum_{\text{ACTIVE}} \text{slot\_quota},\ \text{活跃在途主线节点数}\Big)$$
       $$\text{threshold} = \max\big(\text{wave\_conference\_min\_completed\_nodes},\ \text{effective\_slots} \times \text{wave\_conference\_branch\_multiplier}\big)$$
       默认 `min_completed_nodes = 2`、`multiplier = 2`（例如三树各 2 槽共 6 主攻槽，默认每完成 12 个节点自动触发一轮脉冲研讨会）；
   - **全树自然挖空休耕直接开正常研讨会（防全院大萧条与审稿抢跑死锁）**：当某 `DISPATCHING` 子题**全部活跃树均已自然挖空休耕（$\sum_{\text{ACTIVE}} \text{slot\_quota} = 0$ 且活跃在途主线节点数 $= 0$）、本子题在途盲审队列与退修短槽均已落定（`not has_pending_review_or_revise_pipeline`），且存在已封存的历史或本波前线节点**时，系统自然直接召开正常研讨会；若休耕时尚有在途盲审或退修叶，则等待审稿终判或退修收口后立即复查并召会；
   - **冷启动 / 人类或总控主动拉齐（`force=True`）**：只要子题未 `CLOSED / STOPPED_SOLVED`，人类 PI 可经 `gw_chief` 随时主动拉齐召开研讨会，并可选注入 `human_agenda_md` 特邀议题（置顶醒目展示于两场学术会与三席算力局）。
2. **开会锁盘与慢分支零打断**：
   - 会议未达终态前，本子题暂停派发新主线节点，防止槽位账本在讨论与裁决期间漂移；
   - **对在途慢铲子绝对零打断**：正在推进的慢探索节点不受会议影响继续运行，该分支自动取其最近一代已封存祖先的一线探索者会话只读 Fork 代席参会（显式标注 `slow_branch_snapshot = true`）。

### 5.3 参会席位编制（递归 CTE 祖先去重 + 零污染只读 Fork + 2 位首轮异步客座学者）与全院只读工作区

1. **学术双场席位编制（不向 `lineage_nodes` 插入任何假节点）**：
   - **一线封存前线代表（经递归 CTE 严格子树祖先去重）**：收集本波新封存各独立分支末端节点 + 在途慢铲子的紧邻已封存父节点（**物理排除 `is_revise_leaf = 1` 的退修纯叶子**），经 SQL 递归 CTE 剔除子树下方已有后代入席的祖先，将席位收束在独立活跃分支最前线，并显式标明主线攻关（`PURE`）、跨树合体（`SYNTHESIS`）、人类总预备队（`HUMAN_SEEDED`）或慢分支代父出征身份；
   - **只读会话分叉与降级边界。无头入口由 driver_router 选择原生分叉，OpenCode serve 与 Codex app-server 都有相应实现。以下 ACP 例子只适用于兼容驱动**：在 DSH 宿主（`dsh_plugin/lib/host/session_fork.js`）以及支持原生 ACP `session/fork` 的外部宿主（如 Codex `codex-acp` 经 `AcpSessionRegistry` 持久化 `native_session_id`，**已实机验证原探索进程彻底关杀重启后仍可精准拉起原生 `session/fork` 召回纯内存未落盘记忆**；以及 Claude `claude-agent-acp`），宿主直接对每位封存一线探索者的原始会话执行物理只读 `Fork`（每场独立 Fork，散场即销毁归档），保留该节点完整的实验推理记忆，同时动态挂载 `conference_participant.md`、物理卸载全部写与终端工具，仅保留 `POSTER_PARTICIPANT_MCP_TOOLS`（查馆、跨树只读 `pull_lineage` / `get_library_entry` 本地 Clone、分批读帖 `read_conference_posts` 与发言 `submit_conference_statement`）；当运行在不支持原生 `session/fork` 的宿主（如 OpenCode ACP v1）或缺失源会话 ID 时，系统诚实降级为 **`SNAPSHOT_DEGRADED_READONLY`**（以初始 `readonly=True` 冷启短会话挂载该节点微仓库与遗嘱参会），不伪造原生分叉能力；
   - **2 位跨界客座理论学者（`advisor_alpha / advisor_beta`）**：自动从模型池错开分配异构模型，挂载 `conference_advisor.md` 与 `POSTER_ADVISOR_MCP_TOOLS`，运行在专属只读工作区 `conference_sandboxes/<conf_id>/`（含只读 `inputs/`、`.greatwall_lineage/<fid>_tree.md` 完整演化树投影与原生 `read/glob/grep`），**在首轮 R1 即与一线学者异步并行发帖**；
   - **R1 单席宽裕超时与 $\ge 80\%$ 优雅推进**：因客座学者需要全院跨树摸底耗时可能较长，R1/R4 内置单席宽裕超时门禁（默认 `wave_conference_r1_advisor_timeout_sec = 900` 秒）；若个别席位超时且已交齐 $\ge 80\%$ 席位，内核通过 `advance_poster_round_or_timeout` 优雅推进至逛摊阶段，绝不因单席卡慢拖死整场会议。
2. **后端三席独立旁观算力局席位编制（从未在学术场发过言）**：
   - **2 位独立旁观算力顾问（`council_alpha / council_beta`）**：自动错开异构模型，挂载 `portfolio_advisor.md` 与 `PORTFOLIO_ADVISOR_MCP_TOOLS`，运行于同一专属只读工作区 `conference_sandboxes/<conf_id>/`，背靠背审阅全量资料后各自提交 `PORTFOLIO_ADVICE`；
   - **1 位无状态算力终裁官（`gw-chair-<cid>-adjudicator`）**：挂载 `portfolio_adjudicator.md` 与 `PORTFOLIO_ADJUDICATOR_MCP_TOOLS`，等权审阅三卡硬账本、第一场详尽备忘录、两场全部结账手记与两份独立算力建议书，一次性调用 `submit_conference_verdict` 落槌。

### 5.4 双场无主席海报会与三席算力制衡完整状态机（含 `< 24 KB` 零删减三卡首屏）

```mermaid
stateDiagram-v2
    [*] --> CheckParticipants: check_and_open_wave_conference()<br/>入队 Outbox RUN_WAVE_CONFERENCE

    CheckParticipants --> SESSION1_R1_POSTERS: 参会封存末端 >= 2 席<br/>(场 1 · R1：一线只读 Fork + 2 客座学者异步盲挂海报)
    CheckParticipants --> ADJUDICATING: 参会末端 < 2 席 (含冷启动)<br/>跳过海报会直接交算力终裁落槌

    SESSION1_R1_POSTERS --> SESSION1_R2_VISITING: 全员交齐 R1 海报 (或单席超时且 >=80% 宽裕推进)
    SESSION1_R2_VISITING --> SESSION1_R3_CHECKOUT: 1–3 个随机微批次逛摊全部完成<br/>(后批仅见去光环洗牌目录 + visit_count)
    SESSION1_R3_CHECKOUT --> SESSION1_MINUTES: 全员并发提交《反共识结账手记》<br/>销毁归档场 1 临时 Fork

    SESSION1_MINUTES --> SESSION2_R1_POSTERS: library_chronicler 同会话两步接力<br/>① 写《第一场详尽备忘录》(ACTIVE 留馆供算力局)<br/>② 写 ~750 字《第二场轻导引》(SUPERSEDED) → 原子切场 2

    SESSION2_R1_POSTERS --> SESSION2_R2_VISITING: 重新洁净只读 Fork · 场 2 R4 盲挂海报
    SESSION2_R2_VISITING --> SESSION2_R3_CHECKOUT: 场 2 R5 微批次逛摊 (按需 Clone 代码核真)
    SESSION2_R3_CHECKOUT --> PORTFOLIO_COUNCIL: 场 2 R6 提交《结账手记》并销毁临时 Fork

    PORTFOLIO_COUNCIL --> ADJUDICATING: 2 位未参会异构旁观算力顾问<br/>背靠背提交独立 PORTFOLIO_ADVICE

    ADJUDICATING --> COMPLETED: 第 3 位无状态算力终裁官落槌<br/>AUTOPILOT 且不含 CONVERGE_SUBPROBLEM → Pre-flight 落地 + 点火 + 综述
    ADJUDICATING --> PENDING_HUMAN_APPROVAL: WAVE_CONFIRM 或含 CONVERGE_SUBPROBLEM<br/>(无人类绝不擅自收敛结题！挂起省算力等 PI 拍板)
    PENDING_HUMAN_APPROVAL --> COMPLETED: 人类/总控带可选 overrides 批复落地
```

**`< 24 KB` 零删减三卡首屏与学术/算力视图清晰隔离**：
- 学术双场全员**只看科学事实、全院树图/微仓库源码、中央馆藏、待决夜科学猜想、开放线索与空白外藏 `[R###]`**，绝不向一线或客座学者塞入算力槽位账本；
- 后端三席算力官调用 `get_conference_dossier(conference_id)` 时，置顶首屏严格控制在安全的 **`< 24 KB`**（远低于 50 KB Spill 红线，**永久禁止清空 `orthogonal_contrast`、`latest_about_md`、`agenda.questions`、`unexplored_external_cards`、`full_goal_core_l3_ids` 等核心治理字段**），并配 `.greatwall_lineage/<fid>_tree.md` 完整无截断树投影供原生 `read/grep` 细查：
  - **卡 1（活跃流派名实照妖矩阵）**：并排呈每棵树的不可变 `mechanism_signature` 与 `orthogonal_contrast`、当前实干 `latest_about_md`（与代际）、`slot_quota`、在跑数、拆清的主线 `OPEN` 前沿池（含精确 `lead_id / priority / lead_kind`）与退修队列、幼苗防归档保护期（明确标注“可正常休耕调槽”）、空余机动槽 `free_slots` 与借槽关系 `borrowed_slot_from / slot_lent_to`；
  - **卡 2（高潜未测种子、新增开放构想与空白外藏矿脉）**：`62%` `UNTESTED` 夜科学赌注（经 `RESOLVE_HOLIDAY_BETS` 显式核销后自动移出待决池）、新增 `NON_BLOCKING` 开放构想（`recent_open_ideas`）以及仅按在役 `L3/L2` 实质检验口径筛出的空白外藏 `unexplored_external_cards`；
  - **卡 3（目标完成度、候选完备 `L3` 与精准信号灯）**：完整 `question_goal_md`、在役 `CORE L3` 进度、经 Stage 2 贴标 `FULL_GOAL` 的候选 `full_goal_core_l3_ids`、在途核心审稿管线计数 `in_flight_core_pipeline_count`、官方门禁观测汇总（如有）、`OPEN` 承重悬赏缺口、路灯与饱和信号灯。
- 所有帖文按场次与轮次建立索引 `posts_index`，全员与测绘官通过 **`read_conference_posts`** 分批无损精读全文（单次 `< 36 KB`）。

### 5.5 每场三拍自然节奏、R2 微批次自然拥挤度反馈与同会话两步接力「双纪要」机理

1. **通用高品味常驻议题（绝不剧透是否存在第二场）**：
   - 两场学术会面向一切开放科学问题采用三道自然朴素的常驻议题：① **直视反常与本质**（最出乎意料的反常现象与剥去术语后的真正核心困难）；② **松动共享的隐含前提**（大家默许为理所当然却从未被检验的前提或表征）；③ **打捞沉睡火种与清理旧坑**（安静躺着的夜科学猜想、长期开放线索与书架上没人动过的外藏文献 `[R###]`，哪些值得跨界试跑、哪些已被交叉证死该体面结案）。绝不在提示词里剧透“这是第一场、先摘成熟果子”，避免人为制造敷衍与保留。
2. **每场三拍自然节奏（以场 1 为例，场 2 完全同构为 R4 / R5 / R6）**：
   - **第一拍（R1 / R4 · 盲挂海报）**：全员（一线只读 Fork + 2 位客座学者）背靠背并发张贴学术海报（`POSTER`），未交齐前物理互不可见；
   - **第二拍（R2 / R5 · 微批次自然拥挤度逛摊）**：为兼顾去中心化自由选逛与防止“众人扎堆同一摊位、冷门高潜摊位无人问津”，内核按参会规模将代表随机打散为 **1–3 个微批次**（$N \le 8 \to 1$ 批；$9\text{–}18 \to 2$ 批；$N \ge 19 \to 3$ 批），分批并发逛摊（`VISIT_NOTE`）。每批逛摊者看到的展板目录都会经确定性随机洗牌去光环，并附带纯客观事实的当前被访问计数（`visit_count`）——**绝不透传前批的评论全文**！这让后批学者能自然留意到被冷落的高潜展板，又不引发任何“看别人怎么夸/骂就跟着附和”的评价级联；逛摊中随时可用 `pull_lineage(checkout)` 与 `get_library_entry` 把对方源码和文献拉进本地只读核查；
   - **第三拍（R3 / R6 · 无上下文自包含《反共识结账手记》）**：全员并发撰写结账手记（`CHECKOUT`），严守**“无上下文自然语言自包含”**准则——不靠内部编号暗语，直接向自己学派树的下一代和未参会同行讲清：本场真正改变了自己判断的硬事实是什么、还有哪条关键分歧没定论、哪条旧路在什么精确前提下值得复活、以及有哪些具体的跨树耦合或新原型接口值得立刻动手试。
3. **同会话两步接力「双纪要」机制（`SESSION1_MINUTES`）**：
   - 场 1 结账完成后，宿主拉起断网 `library_chronicler`（固定会话 `gw-chron-<cid>-s1min`）在同一连续上下文内连续完成两步调用 `publish_topic_survey`（零新增 MCP 工具）：
     - **Step 1（详尽备忘录 `topic_slug = "wave_<W>_session1_memo"`）**：完整梳理第一场暴露出的硬事实、代码级证伪、关键机制分歧、夜科学/开放线索盘点与尚未被触碰的空白外藏 `[R###]` 地图；落库为 `library_surveys.status = 'ACTIVE'`（留馆供全院与三席算力官完整查阅），**绝不覆盖 `subproblem_archive_maps` 全景地形图**，且暂不推进会议状态；
     - **Step 2（第二场轻导引 `topic_slug = "wave_<W>_session1_brief"`）**：在所有细节已安全入档、彻底卸下“怕丢信息”的心理包袱后，测绘官顺手在同会话写一份约 **750 字**的清爽纯路标——两三句话勾出第一场已经充分透彻讨论的区域，随后重点点出**尚未翻开的空白角落、冷门外藏与值得另辟蹊径的盲区**；该轻导引自动落库为 `status = 'SUPERSEDED'`（不占默认书架、不覆写 `linked_survey_id`、留底可审计），并原子把会议推进至 `SESSION2_R1_POSTERS`，将轻导引清爽注入第二场开局，而把详尽备忘录无损送往后端三席算力局。

### 5.6 三席独立旁观算力制衡局：10 类正交核心动作、5 道 Pre-flight 门禁、2 波保护期与人类收敛硬审批

#### A. 10 类正交核心算力调控动作（`wave_verdict_actions.py` + `wave_verdict_pool_actions.py` + `wave_verdict_gap_actions.py`）

| 动作类型 (`type`) | 必填核心参数 | 行为语义与边界 |
| :--- | :--- | :--- |
| **1. `SET_TREE_SLOTS`** | `family_id`, `slot_quota` (`>= 0`) | 调节树配额；`slot_quota = 0` 为**可逆休耕**（不受保护期拦截）；多余在途主线铲子温和退场，**物理豁免 `is_revise_leaf = 1` 退修纯叶子与 `is_human_reserve = 1` 人类总预备队** |
| **2. `PRUNE_BRANCH_TIP`** | `node_id`, `reason`, *(可选)* `cancel_gap_ids` | **零株连**：仅置指定节点 `is_pruned = 1`、温和 `DRAIN` 该节点本身、自动 `DROPPED` 以该节点为 `anchor_node_id` 或 `INTRA_MERGE` 副供体的未认领工单，绝不株连整棵树或兄弟/合法在跑子代 |
| **3. `ARCHIVE_FAMILY`** | `family_id`, `reason`, *(可选)* `salvage_node_ids` | 永久归档已挖空或实质合流的停产学派树（若系借槽合体树，**按 `borrowed_slot_from` 原路退槽**），自动挑选最多 2 个未送审实证末端入队沉船打捞 |
| **4. `OPEN_NEW_TREE`** | `mechanism_signature`, `orthogonal_contrast`, `slot_quota` (`>=1`), *(推荐)* `family_id`, *(可选)* `requires`, `seed_goal_md` | 开辟全新正交概念学派树（支持显式指定 `family_id` 便于同公报精准对齐委任状与额外并发 `SEED`，禁复活死树名），**自动赋予 `protection_waves_left = 2` 两波幼苗保护期**并自动以主目标写入第 1 条高优种子前沿 |
| **5. `SPAWN_SYNTHESIS`** | `primary_node_id`, `secondary_node_id`, `synthesis_goal_md`, `slot_quota` (`>=1`), *(推荐)* `mechanism_signature`, `orthogonal_contrast`, *(可选)* `target_family_id`, `borrowed_slot_from`, `requires` | 跨学派对称双供体合体建全新树（双亲须分属不同学派，`target_family_id` 留空或填全新名严禁复用老树名），中立空白桌面 + 全代不断奶 + 可逆借槽支持 + **自动赋予 `protection_waves_left = 2` 两波幼苗保护期** |
| **6. `MANAGE_FRONTIER_POOL`** | `op` (`DROP \| REPRIORITIZE \| SEED`), 对应 `lead_ids` / `(lead_id, priority)` / `(family_id, goal_md, priority, lead_kind, anchor_node_id, secondary_node_ids/donor_node_ids, clean_slate)` | **池 ①（`OPEN` 工单池）精准手术刀**：淘汰过时/误吹高优旧单（`DROP`）、调整在池单优先级（`REPRIORITIZE`）、或向活跃树补种与首单正交的并发新工单（`SEED`） |
| **7. `RESOLVE_HOLIDAY_BETS`** | `node_id`, `resolution` (`PROMOTE_TO_LEAD \| DISMISSED`), *(转正时可选)* `target_family_id`, `goal_md`, `priority`, `reason` | **池 ③（夜科学未测假说池）四态闭环手术刀**：将 `UNTESTED` 赌注显式结案为 `PROMOTE_TO_LEAD`（原子更新 `outcome='PROMOTED'` 并注入目标树 `OPEN` 池）或 `DISMISSED`（更新 `outcome='DISMISSED'` 移出 `card2` 待决池，须附复活条件） |
| **8. `MANAGE_LEMMA_GAP`** | `op` (`PROMOTE_LOAD_BEARING \| DEMOTE_NON_BLOCKING \| CANCEL \| CREATE`), `gap_id` / `gap_ids` / `formal_statement_md` | **池 ②（全院悬赏备忘池）治理手术刀**：升级承重悬赏、降级过重悬赏、新建悬赏或取消已结案/合并的旧悬赏，保证数据库与公报正文严格一致 |
| **9. `CONVERGE_SUBPROBLEM`** | `mode` (`CONVERGE_FULL_COMPOSITE \| CONVERGE_SATURATED`), `summary_md`, *(完备必填)* `composite_entry_ids` ($\ge 1$ 篇 `FULL_GOAL` 或 $\ge 2$ 篇拼装核心 L3) | **唯一合法 Stage 3 收敛入口 + 人类硬审批门禁**：`CONVERGE_FULL_COMPOSITE` 兼容单篇 `FULL_GOAL`（`rigor >= 7`）或多篇拼装终核；`CONVERGE_SATURATED` 置 `PAUSED_SATURATED`。**凡公报含本动作，无论是否处于 `AUTOPILOT`，一律强制挂起 `PENDING_HUMAN_APPROVAL` 省算力等人类 PI 拍板！** |
| **10. `PAUSE_FOR_HUMAN`** | *(可选)* `reason` | 仅限非全自动档位（`WAVE_CONFIRM`）使用；`AUTOPILOT` 下 Pre-flight 物理拒绝（收敛请直接使用 `CONVERGE_SUBPROBLEM`，内核自动挂起审批） |

*(注：旧版 `DISCRIMINATOR` 动作在后端执行器中作为向后兼容路径保留，但在 `v0.5.0` 默认三席算力终裁官契约中已下线，让仪器科专心维护跨波次复用的通用科研工具基建。)*

#### B. 五道 Pre-flight 数据库干跑硬门禁（提交公报与总控带补丁批复前均执行）
1. **总铲子无债守恒门禁**：模拟推演全部归档、调槽、开新树与合体后，活跃树 $\sum_{\text{ACTIVE}} \text{slot\_quota} \le M$；
2. **保护期与防误杀门禁**：禁止 `ARCHIVE_FAMILY` 归档仍处 `protection_waves_left > 0` 或开会后刚产出新 `CORE L3` 的树（提示改用 `SET_TREE_SLOTS(0)` 可逆休耕），禁止复用已 `ARCHIVED` 死树名；
3. **真跨树合体与三池实存门禁**：`SPAWN_SYNTHESIS` 双亲必须分属不同学派树且目标树名不得复用老树名；`MANAGE_FRONTIER_POOL` 与 `RESOLVE_HOLIDAY_BETS` 目标工单/赌注须实存有效；
4. **收敛排他与实证门槛 + `AUTOPILOT` 守卫**：单份公报至多 1 条 `CONVERGE_SUBPROBLEM`；`CONVERGE_SATURATED` 严禁同夹 `OPEN_NEW_TREE / SPAWN_SYNTHESIS` 且须无 `OPEN` 承重缺口；`CONVERGE_FULL_COMPOSITE` 须全部为当前口径在役 `CORE L3`（`rigor >= 7`），且若仅点名 1 篇须已具 `goal_coverage = 'FULL_GOAL'`；`AUTOPILOT` 下硬拒 `PAUSE_FOR_HUMAN`；
5. **纯物理「有槽必有单」守恒门禁（含结题豁免）**：模拟全部 Phase 0–2 动作后，凡 `ACTIVE` 且 `slot_quota > 0` 的树若 `在途主线数 + OPEN 非退修主线工单数 == 0`，Pre-flight 拦截提示补 `MANAGE_FRONTIER_POOL(SEED)` 或 `SET_TREE_SLOTS(0)` 休耕（若公报同时含 `CONVERGE_SUBPROBLEM` 则自动豁免）。

#### C. 三阶段无损拓扑执行顺序
- **Phase 0（先裁旧与调槽）**：`ARCHIVE_FAMILY` → `PRUNE_BRANCH_TIP` → `SET_TREE_SLOTS`；
- **Phase 1a（开新与合体）**：`OPEN_NEW_TREE` → `SPAWN_SYNTHESIS`；
- **Phase 1b（三池清淤）**：`MANAGE_FRONTIER_POOL` → `RESOLVE_HOLIDAY_BETS`；
- **Phase 2（悬赏与终局）**：`MANAGE_LEMMA_GAP` → `CONVERGE_SUBPROBLEM` → `PAUSE_FOR_HUMAN`。

### 5.7 散会后的自动点火、会后综述触发与本地只读投影无损反哺到树

公报执行完毕、会议置为 `COMPLETED` 的同一收口流程中，系统原子完成三件事，确保会议智慧真正流回一线演化树：
1. **立刻点火空槽（`reconcile_tree_frontier_spawns`）**：按最新配额与饥饿树优先轮询，当场为新开树、合体树或唤醒休耕树派生洁净探索工作树；
2. **自动入队会后汇流专题综述（`RUN_TOPIC_SURVEY`）**：拉起断网 `library_chronicler` 撰写或迭代对应波次的全域地形图专题综述（`POST_CONFERENCE_SYNTHESIS`）；
3. **类 GitHub 本地只读投影无损反哺到下一代工作台（彻底杜绝 50 KB Spill）**：
   - 下一代节点进入 `PRE_SPAWN` 时，内核一方面通过更新后的 `latest_tree_mandate_md` 与 `communique_json.node_takeaways` 传递宏观委任，另一方面调用 `wave_poster_state.project_wave_checkout_notes_to_worktree`，将本树（跨树合体树则自动汇总双亲两棵树）全部亲历者在两场学术会中写下的**完整无损《结账手记》**投影为本地只读文件 **`.greatwall_donors/_wave_<W>_checkout_notes.md`**；
   - `get_companion_context(PRE_SPAWN)` 仅向伴随导师返回轻量目录索引（场次、节点、学派、字数与 220 字预览）及该本地文件路径，伴随导师按需 `read` 精读后将一手反常线索、跨派分歧与复活条件无缝写入开局笔记，探索者亦可在工作台上随时查阅原手记，完成从“宏观海报碰撞”到“微观代码突破”的零损耗闭环。

---

## 第 6 章：Stage 3 终局交付与外部不可变冻结一步终签

1. **三通道进入 Stage 3（`scheduler_rules.py:check_stage2_closure_gate_data`）**：
   - **`FULL`（标准完备结项）**：所有必答子题均达到 `STOPPED_SOLVED`，**或者已合法进入 `PAUSED_SATURATED` 且拥有 $\ge 1$ 篇当前口径在役 `CORE L3`**（终稿须诚实界定已证范围与开放边界），且全院在途铲子清零；
   - **`PARTIAL_ON_BUDGET` / `PARTIAL_ON_HUMAN_STOP`**：预算耗尽或经人类明确批准部分交付。
2. **外部不可变冻结五件套导出（`delivery_freeze.py`）**：
   - 断网 `library_chronicler` 调用 `export_stage3_final_delivery`，**仅基于在役 `CORE L3` 胶囊**汇编完整五件套（终局学术报告、`reproduction_suite/verified_capsules/`、`04_lineage_roadmap.json`、`delivery_manifest.json` 等，并统一消化各篇 `delivery_notes_md` 包装润色意见），原子冻结至工作区外 `$PLUGIN_DATA/.../frozen_deliveries/<delivery_id>/`，全目录只读并计算整体 SHA-256 存入 `project_closure_state`（置 `DELIVERY_EXPORTED`）。
3. **一步原子终签或安全退修回流（`tools_verifier_stage2.py`）**：
   - 一次性空白沙箱 `library_verifier` 审阅冻结包并复跑验证；
   - **通过（`VERIFIED_FULL`）**：单写者短事务实时重算磁盘冻结目录 SHA-256，与登记指纹 100% 一致即一步签发 `CLOSED_VERIFIED` 并将全卷子题置 `CLOSED`；
   - **退修（`NEEDS_CRITICAL_FIX`）**：若纯属终稿表述/边界问题，置 `REVISION_REQUESTED` 派回 `library_chronicler` 修订重导新版本冻结包；若终核期间因人类改题升版导致某子题结项资格失效，则自动回退 `STAGE2_EVOLVE / OPEN` 恢复探索补齐新口径成果。

---

## 第 7 章：源码模块映射与 `v0.5.0` 代码对齐清单

### 7.1 图书馆与评审工程核心源码锚点

| 职责域 | 精确源码文件 | 核心入口 / 关键对象 |
| :--- | :--- | :--- |
| **轻索引概览、Markdown 渲染与自愈胶囊** | `core_python/mcp_server/control_plane/paper_capsule.py`<br>`core_python/mcp_server/control_plane/library_survey_view.py`<br>`core_python/mcp_server/control_plane/phase0_ecosystem.py`<br>`core_python/mcp_server/tools_explorer_pull.py`<br>`core_python/mcp_server/tools_library_entry_pull.py` | `render_library_overview_md`（聚合 Phase 0 授权插件名录）、`trim_summary_to_bytes`、`freeze_l3_paper_capsule`（`OMITTED_LARGE_DATA.md`）、`get_library_overview`、`get_library_entry` |
| **外藏学术引擎与采编** | `core_python/mcp_server/academic_search_engine.py`<br>`core_python/mcp_server/tools_surveyor.py` | `query_academic_sources`（OpenAlex/arXiv/Crossref/Wikipedia）、`publish_external_literature_card` |
| **双路径专题综述、双纪要测绘与 Stage 3 导出** | `core_python/mcp_server/tools_library_roles.py`<br>`core_python/mcp_server/tools_topic_surveys.py`<br>`core_python/mcp_server/control_plane/delivery_freeze.py` | `get_chronicler_snapshot`、`read_chronicler_items`、`publish_topic_survey`（双纪要分流：`*_session1_memo` `ACTIVE` / `*_session1_brief` `SUPERSEDED`）、`request_topic_survey`、`export_stage3_final_delivery` |
| **颠倒双盲审与双区沙箱** | `core_python/mcp_server/control_plane/blind_sandbox.py`<br>`core_python/mcp_server/control_plane/blind_sanitize.py`<br>`core_python/mcp_server/tools_verifier.py`<br>`core_python/mcp_server/tools_verifier_stage2.py`<br>`core_python/mcp_server/tools_verifier_merge.py`<br>`core_python/mcp_server/tools_verifier_helpers.py`<br>`dsh_plugin/lib/orchestrator/dispatch_stage2.js` | `get_triage_manuscript_and_peers`、`submit_stage1_triage_decision`、`stage_blind_review_sandbox`、`sanitize_blind_structured_text`、`get_blind_verify_sandbox`、`submit_stage2_verify_verdict`、`merge_stage1_and_stage2_verdict`（工作区哈希隔离 `gw_ver_<wsTag>_<reviewId>`；封闭角色物理剔除外部科学插件） |
| **双场无主席海报学术会 × 三席独立算力制衡局** | `core_python/mcp_server/control_plane/conference_sandbox.py`<br>`core_python/mcp_server/control_plane/wave_poster_state.py`<br>`core_python/mcp_server/control_plane/wave_engine.py`<br>`core_python/mcp_server/control_plane/wave_ledger.py`<br>`core_python/mcp_server/control_plane/wave_board_reader.py`<br>`core_python/mcp_server/control_plane/wave_verdict_actions.py`<br>`core_python/mcp_server/control_plane/wave_verdict_pool_actions.py`<br>`core_python/mcp_server/control_plane/wave_verdict_gap_actions.py`<br>`core_python/mcp_server/control_plane/wave_verdict_overrides.py`<br>`core_python/daemon/conference_prompts.py` & `conference_runner.py`<br>`core_python/runtime/adapters/{antigravity,opencode,codex,claude}/`<br>`dsh_plugin/lib/host/session_fork.js`<br>`dsh_plugin/lib/orchestrator/wave_poster_runner.js`<br>`dsh_plugin/lib/orchestrator/wave_poster_prompts.js` | `stage_conference_sandbox`（`.greatwall_lineage/` 投影）、`init_dual_poster_board_state`、`compute_r2_batches`、`record_session1_memo_only`、`record_session1_minutes_and_advance`、`project_wave_checkout_notes_to_worktree`、DSH `forkSealedExplorerSessionForConference` & 四家防腐驱动原生/深拷贝只读 `fork_session`、`WaveConferenceRunner`、`runDualPosterWaveConference`、`preflight_validate_wave_actions`、`execute_wave_phases` |
| **高品味科学宪章** | `core_python/agents/external_surveyor.md`<br>`core_python/agents/library_verifier_s1.md` & `s2.md`<br>`core_python/agents/library_chronicler.md`<br>`core_python/agents/conference_participant.md`<br>`core_python/agents/conference_advisor.md`<br>`core_python/agents/portfolio_advisor.md`<br>`core_python/agents/portfolio_adjudicator.md` | 单卡单源铁律、颠倒真双盲宪章、双路径客观综述与同会话双纪要测绘、一线封存海报参会、跨界客座理论视角、双旁观算力反共识建议与无状态终裁落槌 |

### 7.2 现行 `v0.5.0` 已对齐说明与异构实机验真

> [!NOTE]
> **现行 `v0.5.0` 在图书馆与评审工程中已完整落地并通过跨宿主真机全链路审计的核心机制**：
> 1. **历史 ACP 组合的盲审与退修试验（结论限于当时样本）**：经 Codex ACP v2 × OpenCode ACP v1 双向角色反转实战检验，Stage 1 秒拒水稿（`CLOSED_LOW_VALUE`），Stage 2 在隐去真实 `node_id` / `family_id`（零泄露）且物理剔除外部科学插件的双区沙箱中独立编写复算代码抓穿数学硬伤（含 $\mathrm{tr}(A^4)=0$ 误判与 Motzkin 三平方公式多出 $\frac{9}{4}y^2$ 证伪）；精准验证正交双轨——Test B `FIX` 退修重投跳过 Stage 1 直通 Stage 2，Test D `REFUTED` 原子写入 `L2-001` 并派生 `SALVAGE` 纯叶子重投**强制重走 `STAGE1_TRIAGE`** 最终以 0 判定器纯理论入藏 `L3-001`（作者精准归属原始研究节点 `origin_research_node_id`）；
> 2. **双场无主席海报学术会 × 双纪要 × 三席独立算力制衡全链路跑穿**：Test C 实机跑穿 7 阶段 26 篇跨宿主帖文（双正交学派零坍缩），验证 Codex 两次跨进程关杀重启后原生 `session/fork` 精准复述纯内存口令，OpenCode 优雅降级参会；同会话两步接力产出 `SURVEY-001`《第一场详尽备忘录》（`ACTIVE`, 14,356 字）与 `SURVEY-002`《第二场轻导引》（`SUPERSEDED`, 1,011 字）及会后专题综述 `SURVEY-003`（`ACTIVE`, 8,910 字），S2 实质唤醒冷门外藏 `[R002]`；三席算力局落槌结案失实夜科学赌注并派生 Wave 2 新节点，且与真实 Node DSH 插件同库 100% 零错互操作；
> 3. **类 GitHub 本地懒投影反哺与零 50 KB Spill**：新一代伴随调用 `get_companion_context(PRE_SPAWN)` 时按需懒投影本树/双亲全部结账手记至 `.greatwall_donors/_wave_<W>_checkout_notes.md` 并仅返回轻量目录，同时 `get_library_overview` 动态呈现授权角色可见的 Phase 0 外部科学插件名录。
