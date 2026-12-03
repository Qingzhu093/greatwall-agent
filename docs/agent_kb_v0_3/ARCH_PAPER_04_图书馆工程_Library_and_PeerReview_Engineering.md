# GreatWall Agent 图书馆与评审工程架构与运行机制详述白皮书（Library & Peer-Review Engineering）

> **适用版本**：GreatWall Agent `v0.4.3`  
> **文档定位（零前提可读原则）**：本文假设读者**没有任何过往对话上下文**，完整详述 GreatWall Agent 的**图书馆与评审工程（Library & Peer-Review Engineering）**。本子系统是全院跨学派知识沉淀、科学质量把关、多专题文献测绘、群体协同研讨与终局交付的中枢。阅读本文后，你可以完整复述：中央图书馆如何用“类 GitHub 实时轻索引 + 双路径多篇独立专题综述”根治索引与综述混为一谈的顽疾、纯净三书架与自愈胶囊如何组织全院资产、**颠倒双盲审如何在 Stage 1 过滤噪音并在 Stage 2 回归真正学术双盲审语义（盲掉身份与先验分、开放只读查阅脱敏已发表馆藏）**、**四幕 NGT 脉冲跨树研讨会从触发建会到散会落盘承接的完整状态机与每一步规则**，以及 Stage 3 外部不可变冻结一步终签如何收口。  
> **阅读说明**：本文以 **`v0.4.3` 完整系统设计规范**为主线撰写，并在第 7 章列出源码模块锚点与下一阶段代码重构的精确对齐清单。

---

## 目录

- [第 1 章：图书馆与评审工程的使命与四角色无状态分权编制](#第-1-章图书馆与评审工程的使命与四角色无状态分权编制)
- [第 2 章：类 GitHub 实时轻索引、纯净三书架、自愈论文胶囊与外藏情报局](#第-2-章类-github-实时轻索引纯净三书架自愈论文胶囊与外藏情报局)
- [第 3 章：双路径多篇独立专题综述体系（按需触发 × 研讨会后汇流）](#第-3-章双路径多篇独立专题综述体系按需触发--研讨会后汇流)
- [第 4 章：颠倒双盲审（Stage 1 价值横评 → Stage 2 回归真学术双盲的红队沙箱验真）](#第-4-章颠倒双盲审stage-1-价值横评--stage-2-回归真学术双盲的红队沙箱验真)
- [第 5 章：四幕 NGT 脉冲跨树研讨会与三段式《研讨会公报》完整机制](#第-5-章四幕-ngt-脉冲跨树研讨会与三段式研讨会公报完整机制)
  - [5.1 设计动机：为什么用“脉冲会议 + 亲历伴随 + NGT 背靠背 + 四幕交锋”？](#51-设计动机为什么用脉冲会议--亲历伴随--ngt-背靠背--四幕交锋)
  - [5.2 触发条件、波次节拍公式、开会锁盘与慢分支零打断](#52-触发条件波次节拍公式开会锁盘与慢分支零打断)
  - [5.3 参会席位收集（递归 CTE 祖先去重）与会话动态剥权](#53-参会席位收集递归-cte-祖先去重与会话动态剥权)
  - [5.4 四幕完整状态机、`< 6 KB` 置顶三卡首屏与分批无损读帖](#54-四幕完整状态机-6-kb-置顶三卡首屏与分批无损读帖)
  - [5.5 四幕通用科学共同体议题、硬门禁与数据落盘全流程](#55-四幕通用科学共同体议题硬门禁与数据落盘全流程)
  - [5.6 《研讨会公报》9 类标准动作、4 道 Pre-flight 门禁与三阶段拓扑执行器](#56-研讨会公报9-类标准动作4-道-pre-flight-门禁与三阶段拓扑执行器)
  - [5.7 散会后的自动点火、会后综述触发与微观承接闭环](#57-散会后的自动点火会后综述触发与微观承接闭环)
- [第 6 章：Stage 3 终局交付与外部不可变冻结一步终签](#第-6-章stage-3-终局交付与外部不可变冻结一步终签)
- [第 7 章：源码模块映射与 `v0.4.3` 代码对齐清单](#第-7-章源码模块映射与-v043-代码对齐清单)

---

## 第 1 章：图书馆与评审工程的使命与四角色无状态分权编制

多学派并发科研面临一对天然矛盾：**平时需要高度隔离以保护思想多样性，关键节点又需要高密度交锋、高质量学术评审与低噪音知识复用以产生跨学派跃迁。** 图书馆与评审工程正是为了统筹这一矛盾而设，由四个**完全无状态、按事件按需拉起、用完即销毁**的专职角色构成，物理权限互不重叠：

| 角色名 | 物理权限边界（网络 / 文件 / 终端） | 核心职责定位 |
| :--- | :--- | :--- |
| **`external_surveyor`**<br>（对外学术采编员） | **全院唯一可联网**（仅经受控白名单学术引擎 `query_academic_sources`）· **物理禁读院内一切文件与数据库表** · 零终端 | Stage 1 构建多学派正交外部文献图谱（经典基础界 + $\ge 3$ 条正交现代路线）；Stage 2 响应全院脱敏查新单与定向全文深化单，按**单卡单源零私货**产出外藏 `[R###]` |
| **`library_verifier`**<br>（独立双盲审稿官） | 绝对断网 · **Stage 1**：零沙箱、零终端、只读查馆；**Stage 2**：全新空白异会话双区盲沙箱（`submission/` 只读 + `reviewer_scratch/` 受限可写 + 断网 Shell） | 执行颠倒双盲审：Stage 1 秉持 Assume-True 与原题因果相关性做价值横评、查重并提炼 1–3 条精确 `claims_to_verify`；Stage 2 隐去作者/学派/源树与 Stage 1 评分分档，同时允许只读查阅脱敏已发表馆藏与工具手册做红队实证验真，由内核确定性合流并强检沉船打捞；兼任 Stage 3 终稿冻结包终核 |
| **`library_chronicler`**<br>（知识测绘与终稿官） | 绝对断网 · **零写盘 · 零终端** · 只读全馆内藏、分批精读胶囊与研讨会帖流、Stage 3 受控冻结导出 | ① 承接**双路径多篇独立专题综述**（按需专题综述 + 研讨会后跨树汇流综述），客观穿透不同学派术语勾勒共性结构与空白矩阵（严禁下达路线指令）；② Stage 3 仅基于在役 `CORE L3` 汇编终局五件套 |
| **`conference_chair`**<br>（脉冲研讨会主席） | 绝对断网 · **零文件读写 · 零终端** · 免 `node_id` 全馆查卷 | 主持四幕 NGT 脉冲研讨会：审阅置顶 `<6KB` 极简三卡首屏、专题综述清单与分批无损看板帖流，按需发起 1–3 组焦点追辩（上限 2 轮），秉持 **No Domain Prejudice（禁止低层技术微操）** 签发三段式《研讨会公报》治理研究组合并输出 Meta-Review 跨代品味反哺 |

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
    4. 跨树反例架 `[L2]` 目录与 `OPEN` 承重悬赏缺口清单；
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

彻底告别“一个子题全生命周期只能硬塞进唯一一篇覆盖式综述”的瓶颈，GreatWall `v0.4.3` 建立借鉴 *The Station* 又与 GitHub 轻索引完美解耦的**多篇独立专题综述体系（`library_surveys`，编号 `SURVEY-###`）**。

### 3.1 核心设计原则

1. **多篇并存、按专题演进、互不覆盖**：
   - 同一个子题下**允许同时存在多篇独立专题综述**（例如：`SURVEY-001`《几何与拓扑约束路线对比综述》、`SURVEY-002`《数值稳定性与边界失效图谱》、`SURVEY-003`《Wave 5 跨学派汇流与外藏覆盖度综合评述》）；
   - 每篇综述拥有独立 `survey_id`、`topic_slug`（专题标识）、`survey_kind`（`ON_DEMAND_TOPIC` 按需专题综述 / `POST_CONFERENCE_SYNTHESIS` 会后汇流综述）、`revision`、`title`、`one_line_summary`（直接自动浮现在 `get_library_overview` 轻索引中）、`body_md`（倡导 `1,500–8,000` 字 / 防爆熔断 `24,000` 字）以及经库实存校验的 `cited_entry_ids_json`；
   - 仅当编年史官明确针对**同一 `topic_slug` 专题**进行深化更新时才递增该专题的 `revision`（旧版可归档溯源），写新专题绝不会顶掉其他专题的综述！
2. **纯客观测绘铁律（零路线指令）**：
   - 无论哪条路径产出的综述，断网 `library_chronicler` 都只做**穿透不同学派私有术语的客观测绘**：梳理共性底层数学/科学结构、已确立的 `CORE L3` 阶梯、带精确前提的 `[L2]` 证伪边界、外藏 `[R###]` 覆盖度空白矩阵以及仍敞开的分歧点；**严禁替探索者发明点子或下达行政路线指令**。
3. **无损分批精读防 Spill**：
   - `library_chronicler` 启动时先调用 `< 18 KB` 的轻量快照 `get_chronicler_snapshot`（拿回全量紧凑目录、上一版同专题底稿、本波 `wave_delta`、外藏覆盖度空白矩阵与关联研讨会楼层索引），再按需用 **`read_chronicler_items`**（单次 `< 36 KB`）和 **`read_conference_posts`** 分批无损精读具体条目全文与帖流，彻底杜绝 50 KB 截断漏读。

### 3.2 两条并行产生路径（均完整保留、各司其职）

| 产生路径 | 触发主体与时机 | 典型内容焦点 | 生命周期与消费方式 |
| :--- | :--- | :--- | :--- |
| **路径 A：按需触发专题综述**<br>（`ON_DEMAND_TOPIC`） | `37%+` 探索者、伴随导师、研讨会主席或 `gw_chief` 在研究推进中针对某个具体细分主题/交叉领域调用 `request_topic_survey(question_id, topic_slug, focus_md, seed_entry_ids)` 异步发起（带轻量频控防刷单） | 深度横向比对某一具体科学子问题下的多篇 `CORE L3`、相关 `[L2]` 失效边界与经典外藏 `[R###]`，直接服务于一线研究者做跨派校准或准备跨树合体 | 落盘为独立 `SURVEY-###`，标题与一句话摘要立即浮现在 `get_library_overview`；全院研究者随时调 `get_library_entry("SURVEY-###")` 按需精读 |
| **路径 B：研讨会后汇流综述**<br>（`POST_CONFERENCE_SYNTHESIS`） | 每波脉冲研讨会结案（`submit_conference_verdict` 落库）时，由内核自动入队 Outbox `RUN_TOPIC_SURVEY`，拉起断网 `library_chronicler`；综述落盘的同一事务内幂等关闭该 Outbox 事件（根治重启重复编纂） | 围绕本波研讨会暴露的跨树隐性同构、群体盲点、最新 `wave_delta` 突破、外藏覆盖度空白以及未测构想脉络，撰写本波综合评述或迭代既有核心专题综述 | 落盘为独立 `SURVEY-###` 并绑定 `linked_conference_id`，供下一波探索者、伴随导师、主席与人类 PI 按需查阅 |

---

## 第 4 章：颠倒双盲审（Stage 1 价值横评 → Stage 2 回归真学术双盲的红队沙箱验真）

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
- **`submission/`（递归 `0o444 / 0o555` 物理只读）**：挂载待审手稿胶囊、`CLAIMS_TO_VERIFY.md`（Stage 1 提炼的 1–3 条零泄露核心命题）、全部已绑观测的冻结代码快照 `obs_snapshots/<obs_id>/`、公开工具与手册 `instruments_readonly/`，以及可能存在的 `OMITTED_LARGE_DATA.md`；
  - **三级母本与增量 Diff 自动挂载**：无论是退修重投、显式修订单，还是同树 5 代内已审祖先的迭代演进稿，内核自动挂载母本基线快照 `parent_baseline_readonly/` 并生成 **`INCREMENTAL_DIFF.md`**，大幅节省红队重复核验开销；
- **`reviewer_scratch/`（唯一可写区）**：供红队在断网 Shell 中自由编写反例构造脚本、极端边界压力测试与独立复算代码；
- **轻回执防 Spill + 幂等复用 + 强制清理**：`get_blind_verify_sandbox` 只返回沙箱路径、命题清单与紧凑观测摘要（`< 15 KB`，0 Spill）；沙箱带 `.sandbox_ready.json` 支持重试复用，审稿结束在 `try/finally` 中用 `_rmtree_force` 递归清除只读位并彻底销毁。

### 4.3 颠倒双盲审完整状态机与确定性合流矩阵

```mermaid
flowchart TD
    Sub["📄 异步非阻塞送审<br/>papers/<slug>/ 自愈胶囊或纯理论证明"] --> S1["⚖️ Stage 1：编辑部价值横评 (STAGE1_TRIAGE · 零沙箱/零终端/<28KB 分页)<br/>Assume-True 假设 + 原题因果相关性一票准绳 + 反先例级联<br/>锁定 novelty_score (N), significance_score (S), candidate_tier, 1–3 条 claims_to_verify"]

    S1 -->|"REJECT_DUPLICATE"| Dup["🗑️ 零沙箱轻结案 CLOSED_DUPLICATE<br/>(指明撞车条目号，不耗沙箱算力)"]
    S1 -->|"REJECT_LOW_VALUE<br/>(脱离原题/无增量噪音)"| Low1["🗑️ 零沙箱轻结案 CLOSED_LOW_VALUE<br/>(不污染 L2 反例架)"]
    S1 -->|"PASS_TO_VERIFY<br/>CORE_L3 (S>=5 且 N>=7 或 S>=7)<br/>或 TREE_VERIFIED"| S2["🔒 Stage 2：全新空白异会话真双盲红队沙箱验真 (STAGE2_BLIND_VERIFY)<br/>物理盲掉作者/学派/源树/Stage 1 分档与 N/S<br/>开放只读脱敏已发表馆藏 (L3/L2/R/SURVEY) 与工具手册 (INST)<br/>独立复算/构反例 -> 提交四态裁决 + rigor_score (R)"]

    S2 -->|"VERIFIED_FULL (R=7~10)<br/>或 VERIFIED_NARROWED (R=6~10)"| MergeTier{"Stage 1 candidate_tier<br/>与窄化后实质价值判定"}
    S2 -->|"NEEDS_CRITICAL_FIX (R=4~6)<br/>1–3 条致命硬伤"| FixBranch{"CORE_L3 候选<br/>还是 TREE_VERIFIED?"}
    S2 -->|"REFUTED (R=1~3)<br/>实锤反例击穿<br/>(提交前必先自检 propose_salvaged_lemma)"| L2Ref["⚡ [L2-###] (REFUTED)<br/>入跨树反例架与避坑雷达"]

    MergeTier -->|"CORE_L3 且窄化仍具跨派价值"| L3["🏛️ 中央典藏 [L3-###] (CORE)<br/>冻结胶囊 · 原子折叠旧版 SUPERSEDED<br/>清零 completed_nodes_since_last_l3 · 越界区间可选入 L2"]
    MergeTier -->|"TREE_VERIFIED 或窄化缩水为局部特例"| VIT["🌿 原子回写 [✅ Tree-Verified] 徽章与回执至源节点微仓库<br/>(触发器豁免 · 不灌水中央馆 · 不清零停滞计数)"]

    FixBranch -->|"TREE_VERIFIED 候选"| Low2["🗑️ 轻结案 CLOSED_LOW_VALUE<br/>(不浪费退修短槽算力)"]
    FixBranch -->|"CORE_L3 候选 & 退修链 < 2 次"| ShortSlot["🔄 挂高优 REVISE_MANUSCRIPT 退修纯叶子<br/>(修完直通 Stage 2 + INCREMENTAL_DIFF.md)"]
    FixBranch -->|"CORE_L3 候选 & 已满 2 次退修"| L2Obj["⚡ [L2-###] (UNRESOLVED_OBJECTION)<br/>终结退修链"]
    FixBranch -->|"COMPOSITE_FULL_GOAL 缺胶水引理"| Gap["🎯 写入 LOAD_BEARING 悬赏榜"]
```

### 4.4 关键评审红线与信号灯联动

1. **Stage 1 四大铁律**：
   - **Assume-True 价值假设**：Stage 1 零沙箱零终端，严禁凭肉眼直觉猜“代码大概跑不通”越权拒稿；一切真伪核验留给 Stage 2；
   - **原题因果相关性一票准绳与反先例级联**：凡脱离 `question_goal_md` 原始科学目标、围绕系统自身打包/门禁/元审计自造的副题，$S$ 必须压制在 **`<= 4`**（内核硬阻断 `S <= 4` 进入 `CORE_L3`），历史曾误收过类似旧条目绝不构成放行先例；
   - **零泄露 `claims_to_verify`**：提炼 1–3 条精确、可在沙箱内证伪的核心命题（每条聚焦 1–2 个决定性证伪抓手，避免堆砌冗长检查单把 Stage 2 拖成半小时审计），且绝不夹带作者、学派、`N/S` 或 `candidate_tier`。
2. **Stage 2 四大铁律**：
   - **用活 `VERIFIED_NARROWED`**：严格区分“全盘坍塌（`REFUTED`）”与“剥离越界外推后核心局部结论在精确子域 `exact_verified_scope_md` 内扎实成立（`VERIFIED_NARROWED`）”；
   - **防伪完成与去过拟合 `FULL_GOAL` 校验**：凡 `VERIFIED_NARROWED` 或等价未证难题归约（`is_equivalent_reduction=true`）严禁标为 `FULL_GOAL`；**仅当本题存在人类在 `Parse 0` 显式授权的 `BENCHMARK_GATE` 官方基准尺时**，申报 `FULL_GOAL` 才需绑定对应门禁观测收据，其他开放学科全权交由红队基于数学证明与客观实证作实质判断；
   - **强制沉船打捞自检**：提交 `REFUTED` 前必须审视废稿是否包含任何独立严密的局部引理/构造——若有，须**先调用 `propose_salvaged_lemma`** 另建标准审稿单（走完整 Stage 1 → Stage 2），并在必填的 `salvage_assessment_md` 中如实交代；
   - **执行通道全挂禁盲判**：若待验主张依赖代码运行而沙箱终端发生系统级故障导致根本无法执行，先报修 `submit_works_ticket(INSTRUMENT_ERROR)` 并结束回合，绝不盲判结案。
3. **非自审隔离、引用核验与信号灯联动**：
   - 盲审官严禁与投稿节点或伴随同会话；Stage 1 锁盘由触发器 `trg_reviews_lock_stage1` 永久锁定 `(stage1_ledger_json, novelty_score, significance_score, candidate_tier)`；
   - `confirmed_citations` 仅收录真实存在于中央馆藏或外藏的引用 ID（实验观测编号 `Obs-###` 归 `bound_obs_ids_json` 独立管理，内核自动剥离误填的 `Obs-###` 绝不误杀终判）；
   - **路灯预警（`STREETLIGHT_WARNING`）**：仅新增在役 `CORE L3` 才重置 `completed_nodes_since_last_l3 = 0`（`VERIFIED_IN_TREE` 不重置）；**饱和参考信号（`SATURATION_CANDIDATE`）**：连续 2 波无新增当前口径在役 `CORE L3` 点亮供主席研判。

---

## 第 5 章：四幕 NGT 脉冲跨树研讨会与三段式《研讨会公报》完整机制

> 本章用最高颗粒度完整拆解四幕脉冲研讨会的每一环，确保任何零上下文读者与施工协作者无需翻阅源码即可完整复述整套会议机制。

### 5.1 设计动机：为什么用“脉冲会议 + 亲历伴随 + NGT 背靠背 + 四幕交锋”？

1. **为什么不用常驻聊天群？** 开放科研需要“长时间互不干扰的异质深潜（Divergence）”与“短促高密度的跨学派碰撞（Convergence）”交替律动。常驻聊天室会导致智能体频繁互相锚定、迅速坍缩为同质思考。
2. **为什么是“亲历伴随导师”参会？** 一线探索者处于深度写码上下文中，被打断既浪费窗口又易受污染；刚完成 `85%` 封存的伴随导师亲历了 37% 问诊、62% 夜科学与 85% 遗嘱，是最懂本分支又最冷静的学术代表。
3. **为什么采用“R1 NGT 盲发 → 多轮自由交锋 → 主席焦点追辩 → 三段式公报”四幕结构？** 第 1 轮名义群体法（NGT）背靠背独立立论防止先发言锚定；随后放开多轮自由交锋（`FREE_DISCUSSION`）让各学派真正把隐性同构、互证与证伪辩透，直到自发收敛（`ready_to_converge`）或达轮次上限；主席再对残余关键分歧点穴追辩（1–3 组 `focus_topics`），最后基于客观账本签发公报，彻底告别“各说梦话”。

### 5.2 触发条件、波次节拍公式、开会锁盘与慢分支零打断

1. **三种建会入口（`wave_engine.py:check_and_open_wave_conference`）**：
   - **自动波次达标触发**：子题处于 `DISPATCHING` 且无进行中研讨会，当本波新封存主线/预备队节点数 `completed_nodes_since_last_conference >= threshold`（注：退修纯叶子不计入）时自动建会，其中：
     $$\text{effective\_slots} = \max\Big(\sum_{\text{ACTIVE}} \text{slot\_quota},\ \text{活跃在途主线节点数}\Big)$$
     $$\text{threshold} = \max\big(\text{wave\_conference\_min\_completed\_nodes},\ \text{effective\_slots} \times \text{wave\_conference\_branch\_multiplier}\big)$$
     默认 `min_completed_nodes = 2`、`multiplier = 2`；
   - **冷启动 / 人类或总控强召（`force=True`）**：只要子题未 `CLOSED / STOPPED_SOLVED`，人类 PI 可经 `gw_chief` 立即召会，并可选注入 `human_agenda_md` 特邀议题与 `discussion_rounds`（`2–5` 轮，默认 **`3`** 轮）；
   - **建会原子动作**：分配 `conference_id = wc_<qid>_w<wave_no>_<6hex>`、`chair_session_id = gw-chair-<conference_id>`，清零波次计数器，落库并入队 Outbox `RUN_WAVE_CONFERENCE`。
2. **开会锁盘与慢分支零打断**：
   - 会议未达终态前，本子题暂停派发新主线节点，防止槽位账本在讨论期间漂移；
   - **对在途慢铲子绝对零打断**：正在运行的慢探索节点继续自然推进，该分支派其最近一代已封存祖先的伴随导师出席即可。

### 5.3 参会席位收集（递归 CTE 祖先去重）与会话动态剥权

1. **递归 CTE 严格子树祖先去重（`wave_ledger.py`）**：收集本波新封存各独立分支末端节点 + 在途慢铲子的紧邻已封存父节点（自动排除 `REVISE_MANUSCRIPT` 退修纯叶子），经 SQL 递归 CTE 剔除子树下方已有后代入席的祖先节点，彻底杜绝“父子三代同台吵架”，把席位收束在独立活跃分支最前线（典型 `3–6` 席）。
2. **复用亲历伴随会话 + 动态零写权剥权（`wave_conference_runner.js`）**：宿主直接 `resume` 该分支的亲历伴随会话保留一手记忆，同时物理卸载全部写档案工具，仅保留只读查馆、分批读帖（`read_conference_posts`）与发言权。

### 5.4 四幕完整状态机、`< 6 KB` 置顶三卡首屏与分批无损读帖

```mermaid
stateDiagram-v2
    [*] --> CheckParticipants: check_and_open_wave_conference()<br/>入队 Outbox RUN_WAVE_CONFERENCE

    CheckParticipants --> ROUND_1_OPEN_POSTS: 参会封存末端 >= 2 席<br/>(第一幕：NGT 背靠背盲发 + 跨树查卷门禁)
    CheckParticipants --> ADJUDICATING: 参会末端 < 2 席 (含冷启动)<br/>跳过讨论直接签发公报

    ROUND_1_OPEN_POSTS --> FREE_DISCUSSION: 全员提交 R1 首帖<br/>解封全员 R1 帖文，进入第二幕自由交锋 (R2..Rk)

    FREE_DISCUSSION --> FREE_DISCUSSION: 尚有实质争议且未达 max_discussion_rounds<br/>继续下一轮点名质询与互证
    FREE_DISCUSSION --> CHAIR_MODERATION: 全员 ready_to_converge 或达 max_discussion_rounds (默认 3)<br/>进入第三幕主席审阅与焦点追辩

    CHAIR_MODERATION --> FOLLOWUP_DEBATE: 主席调 moderate_conference_round<br/>(CONTINUE_DEBATE，1–3 组 focus_topics，上限 2 轮)
    FOLLOWUP_DEBATE --> CHAIR_MODERATION: 被点名代表全部回应

    CHAIR_MODERATION --> ADJUDICATING: 主席调 moderate_conference_round<br/>(CONVERGE_TO_COMMUNIQUE，落盘 minutes_md)

    ADJUDICATING --> COMPLETED: AUTOPILOT 模式 (默认)<br/>submit_conference_verdict 通过 4 道 Pre-flight<br/>三阶段执行器原子落地 + 点火新树 + 触发会后专题综述
    ADJUDICATING --> PENDING_HUMAN_APPROVAL: WAVE_CONFIRM 模式<br/>生成带 Executive Diff 的审批卡
    PENDING_HUMAN_APPROVAL --> COMPLETED: 人类/总控带可选 overrides 批复落地
```

**主席置顶 `< 6 KB` 极简三卡首屏与分批无损读帖**：
- `agenda_json` 严禁塞入大块账本；主席调用 `get_conference_dossier(conference_id)` 时，置顶首屏严格控在 **`< 6 KB`**，包含极简三卡：
  - **卡 1（活跃流派演化矩阵）**：各树 `slot_quota`、在跑数、保护期、空余机动槽 `free_slots`、借槽关系 `borrowed_slot_from` 与最新 `about_md`；
  - **卡 2（高潜未测种子与实证对拍）**：`62%` `UNTESTED` 夜科学赌注、外藏未探索路线、一次性 `DISCRIMINATOR` 客观对拍报告；
  - **卡 3（目标完成度与精准信号灯）**：完整 `question_goal_md`、在役 `CORE L3` 进度、**在途核心审稿管线计数 `in_flight_core_pipeline_count`**（防止在已有重磅稿件送审途中误判停滞）、官方门禁观测汇总（如有）、`OPEN` 承重悬赏缺口、路灯与饱和信号灯；
- 紧随首屏之后给出**专题综述清单（标题与一句话摘要）**以及轻量楼层索引 **`posts_index`**；主席与参会代表通过 **`read_conference_posts`** 按帖号或轮次分批无损精读全文（单次 `< 36 KB`，彻底杜绝 50 KB Spill 截断漏帖）。

### 5.5 四幕通用科学共同体议题、硬门禁与数据落盘全流程

| 会议幕次 | 执行角色 | 核心工具与硬门禁 | 内容焦点与落盘 |
| :--- | :--- | :--- | :--- |
| **第一幕：R1 盲发**<br>`ROUND_1_OPEN_POSTS` | 全员封存伴随并发执行 | `get_companion_context(CONFERENCE_PARTICIPANT)` → 查馆 → `submit_conference_statement(round_no=1, speech_act="PROPOSE_AND_SELF_AUDIT", ...)`<br>**双硬门禁**：① NGT 物理隐藏他人 R1 帖；② 若存在他树活跃 `L3/L2`，首帖前必留会后查他树记录 | 核心科学对象与认知增量、真实障碍与精确失效范围、局部吸引子自检、可复用阶梯与未测构想（内核自动加 `[UNVERIFIED]`）；全员交齐自动切 `FREE_DISCUSSION` |
| **第二幕：多轮自由交锋**<br>`FREE_DISCUSSION` (`R2..Rk`) | 全员封存伴随并发执行 | `read_conference_posts` 精读他派发言 → `submit_conference_statement(round_no>=2, target_node_ids=[非空且不含自身], reply_to_post_nos, ready_to_converge, ...)` | 严禁客套附和；点名互怼穿透术语识破隐性同构与群体盲点、重审过早判死方向与外藏 `[R###]`、提出成熟跨学派嫁接或最小判别实验；支持自主判断 `ready_to_converge`（绝不硬写 `true`），收敛或达轮次上限切 `CHAIR_MODERATION` |
| **第三幕：主席焦点追辩**<br>`CHAIR_MODERATION` ↔ `FOLLOWUP_DEBATE` | `conference_chair` 与被点名代表 | `get_conference_dossier` + `read_conference_posts` → `moderate_conference_round(decision, focus_topics, minutes_md)` | 支持针对 **1–3 组独立战略焦点 `focus_topics`** 精准点名追辩（硬上限 `<= 2` 轮）；若属实证争议直接留到公报派 `DISCRIMINATOR` 客观对拍，无需空辩；明朗即落盘 `minutes_md` 切 `ADJUDICATING` |
| **第四幕：公报裁决**<br>`ADJUDICATING` | `conference_chair` | `submit_conference_verdict(conference_id, actions, rationale_md, communique_public_md, tree_mandates, node_takeaways, human_review_notes_md, ambiguous_spec_alert_md)` | 签发**三段式《研讨会公报》**（取消硬字数上限，防空 `>= 20` 字）：① 公报正文 + **Meta-Review 跨代品味反哺**（提炼本阶段最危险的 2–3 条局部吸引子/假严谨陷阱）；② **9 类标准调控动作**；③ 战略委任状 `tree_mandates` 与节点备忘 `node_takeaways`（严禁低层技术微操） |

### 5.6 《研讨会公报》9 类标准动作、4 道 Pre-flight 门禁与三阶段拓扑执行器

#### A. 9 类标准调控动作精确契约（`wave_verdict_actions.py`）

| 动作类型 (`type`) | 必填核心参数 | 行为语义与边界 |
| :--- | :--- | :--- |
| **1. `SET_TREE_SLOTS`** | `family_id`, `slot_quota` (`>= 0`) | 调节树配额；`slot_quota = 0` 为**可逆休耕**（不触发归档保护拦截）；多余在途铲子温和退场 |
| **2. `PRUNE_BRANCH_TIP`** | `node_id`, `reason`, *(可选)* `cancel_gap_ids` | 置 `is_pruned = 1`，**同时清理同 `branch_id` 分支下全部残余 `OPEN` 前沿**，防偏题支线继续顺延 |
| **3. `ARCHIVE_FAMILY`** | `family_id`, `reason`, *(可选)* `salvage_node_ids` | 永久归档停产学派树（若该树系借槽合体树，**按 `borrowed_slot_from` 原路退槽**），自动挑选最多 2 个未送审实证末端入队沉船打捞 |
| **4. `OPEN_NEW_TREE`** | `mechanism_signature`, `orthogonal_contrast`, `slot_quota` (`>=1`), *(可选)* `requires`, `seed_goal_md` | 开辟全新正交概念学派树（禁复活死树名），赋予 `protection_waves_left = 1` 保护期并写入种子前沿 |
| **5. `SPAWN_SYNTHESIS`** | `primary_node_id`, `secondary_node_id`, `synthesis_goal_md`, `slot_quota` (`>=1`), *(可选)* `borrowed_slot_from`, `requires` | 跨学派对称双供体合体建新树（双亲分属不同学派），中立空白桌面 + `MERGE_BRIEF.md` + 全代不断奶 + 可逆借槽支持 |
| **6. `DISCRIMINATOR`** | `description`, *(可选)* `target_node_ids` | 委托仪器科锻造一次性 `ANALYZER`（`RESEARCH_TOOL`）对争议节点冻结快照直测，报告直达下波硬账本，结案后自动退役 |
| **7. `MANAGE_LEMMA_GAP`** | `op` (`PROMOTE_TO_LOAD_BEARING \| CANCEL \| CREATE_LOAD_BEARING`), `gap_id` / `formal_statement_md` | 统一治理开放悬赏备忘池：将高价值 `NON_BLOCKING` 构想升格为全院攻关的 `LOAD_BEARING` 承重悬赏、新建跨树承重悬赏，或取消已过时悬赏 |
| **8. `CONVERGE_SUBPROBLEM`** | `mode` (`CONVERGE_FULL_COMPOSITE \| CONVERGE_SATURATED`), `summary_md`, *(组合必填)* `composite_entry_ids` ($\ge 2$) | 双通道收敛：`CONVERGE_FULL_COMPOSITE` 建组合终核盲审单核验通过签 `FULL_GOAL` 解锁下一子题；`CONVERGE_SATURATED` 优雅止盈置 `PAUSED_SATURATED` 释槽解锁下一子题并合法直通 Stage 3 |
| **9. `PAUSE_FOR_HUMAN`** | *(可选)* `reason` | 仅限 `WAVE_CONFIRM` 模式使用；**`AUTOPILOT` 下 Pre-flight 物理拒绝** |

#### B. 四道 Pre-flight 数据库干跑硬门禁（提交公报与总控带补丁批复前均执行）
1. **总铲子无债守恒门禁**：模拟推演全部归档、调槽、开新树与合体后，活跃树 $\sum_{\text{ACTIVE}} \text{slot\_quota} \le M$；
2. **保护期与防误杀门禁**：禁止 `ARCHIVE_FAMILY` 归档仍处 `protection_waves_left > 0` 或开会后刚产出新 `CORE L3` 的树（提示改用 `SET_TREE_SLOTS(0)` 可逆休耕），禁止复用已 `ARCHIVED` 死树名；
3. **真跨树合体门禁**：`SPAWN_SYNTHESIS` 双亲必须分属不同学派树；
4. **收敛排他与实证门槛 + `AUTOPILOT` 守卫**：单份公报至多 1 条 `CONVERGE_SUBPROBLEM`；`CONVERGE_SATURATED` 严禁同夹 `OPEN_NEW_TREE / SPAWN_SYNTHESIS` 且须无 `OPEN` 承重缺口；`CONVERGE_FULL_COMPOSITE` 须点名 $\ge 2$ 篇当前口径有效 `CORE L3`；`AUTOPILOT` 下硬拒 `PAUSE_FOR_HUMAN`。

#### C. 三阶段无损拓扑执行顺序
- **Phase 1（先腾槽、剪枝与悬赏整理）**：`ARCHIVE_FAMILY` → `PRUNE_BRANCH_TIP` → `SET_TREE_SLOTS` → `MANAGE_LEMMA_GAP`；
- **Phase 2（再用空槽增长）**：`OPEN_NEW_TREE` → `SPAWN_SYNTHESIS`；
- **Phase 3（最后派单与收敛）**：`DISCRIMINATOR` → `CONVERGE_SUBPROBLEM` → `PAUSE_FOR_HUMAN`。

### 5.7 散会后的自动点火、会后综述触发与微观承接闭环

公报执行完毕、会议置为 `COMPLETED` 的同一收口流程中，系统原子完成三件事：
1. **立刻点火空槽（`reconcile_tree_frontier_spawns`）**：按最新配额与饥饿树优先轮询，当场为新开树、合体树或唤醒休耕树派生探索铲子；
2. **自动入队会后汇流专题综述（`RUN_TOPIC_SURVEY`）**：拉起断网 `library_chronicler` 撰写或迭代对应波次/专题综述（综述落盘同事务幂等关闭该 Outbox 事件）；
3. **无缝注入下一代开局上下文**：更新后的 `latest_tree_mandate_md` 与 `communique_json.node_takeaways / meta_review` 自动注入各树下一代节点 `PRE_SPAWN`，由伴随导师内化进开局战略寄语传递给一线探索者。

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

## 第 7 章：源码模块映射与 `v0.4.3` 代码对齐清单

### 7.1 图书馆与评审工程核心源码锚点

| 职责域 | 精确源码文件 | 核心入口 / 关键对象 |
| :--- | :--- | :--- |
| **轻索引概览、Markdown 渲染与自愈胶囊** | `core_python/mcp_server/control_plane/paper_capsule.py`<br>`core_python/mcp_server/control_plane/library_survey_view.py`<br>`core_python/mcp_server/tools_explorer_pull.py` | `render_library_overview_md`、`trim_summary_to_bytes`、`freeze_l3_paper_capsule`（`OMITTED_LARGE_DATA.md`）、`get_library_overview`、`get_library_entry` |
| **外藏学术引擎与采编** | `core_python/mcp_server/academic_search_engine.py`<br>`core_python/mcp_server/tools_surveyor.py` | `query_academic_sources`（OpenAlex/arXiv/Crossref/Wikipedia）、`publish_external_literature_card` |
| **双路径多篇专题综述与 Stage 3 导出** | `core_python/mcp_server/tools_library_roles.py`<br>`core_python/mcp_server/tools_topic_surveys.py`<br>`core_python/mcp_server/control_plane/delivery_freeze.py` | `get_chronicler_snapshot`、`read_chronicler_items`、`publish_topic_survey`、`request_topic_survey`、`export_stage3_final_delivery` |
| **颠倒双盲审与双区沙箱** | `core_python/mcp_server/control_plane/blind_sandbox.py`<br>`core_python/mcp_server/tools_verifier.py`<br>`core_python/mcp_server/tools_verifier_stage2.py`<br>`core_python/mcp_server/tools_verifier_merge.py`<br>`core_python/mcp_server/tools_verifier_helpers.py`<br>`dsh_plugin/lib/orchestrator/dispatch_stage2.js` | `get_triage_manuscript_and_peers`、`submit_stage1_triage_decision`、`stage_blind_review_sandbox`、`get_blind_verify_sandbox`、`submit_stage2_verify_verdict`、`merge_stage1_and_stage2_verdict`、`propose_salvaged_lemma` |
| **四幕 NGT 研讨会与三阶段执行器** | `core_python/mcp_server/control_plane/wave_engine.py`<br>`core_python/mcp_server/control_plane/wave_ledger.py`<br>`core_python/mcp_server/control_plane/wave_board_reader.py`<br>`core_python/mcp_server/control_plane/wave_verdict_actions.py`<br>`core_python/mcp_server/control_plane/wave_verdict_gap_actions.py`<br>`dsh_plugin/lib/orchestrator/wave_conference_runner.js` | `check_and_open_wave_conference`、`build_wave_hard_ledger`、`read_conference_posts`、`preflight_validate_wave_actions`、`execute_wave_phases`、`WaveConferenceRunner` |
| **四角色高品味科学宪章** | `core_python/agents/external_surveyor.md`<br>`core_python/agents/library_verifier.md`<br>`core_python/agents/library_chronicler.md`<br>`core_python/agents/conference_chair.md` | 单卡单源铁律、颠倒真双盲宪章、双路径客观综述测绘、四幕 NGT 与 Meta-Review 品味反哺 |

### 7.2 现行代码基线与 `v0.4.3` 对齐清单

> [!NOTE]
> **后续 `v0.4.3` 代码重构阶段需在图书馆与评审工程中落地的核心升级**：
> 1. **拆解索引地图与多篇独立专题综述**：
>    - 新建 `library_surveys`（多篇独立专题综述 `SURVEY-###`）与 `topic_survey_requests`（按需专题综述请求队列），支持按需触发与会后触发两条并行路径，并将旧表 `subproblem_archive_maps` 历史综述无损迁入；
>    - 改造 `render_library_overview_md`，将 `get_library_overview` 彻底收敛为纯轻索引（仅展示已发布 `SURVEY-###` 标题与一句话摘要，不再内联整篇综述正文），同时在 `get_library_entry` 开放按 `SURVEY-###` 精读全文；
> 2. **Stage 2 回归学术真双盲审语义**：
>    - 在 `dispatch_stage2.js` 与 `tools_explorer_pull.py` / `tree_frontier.py` 中，向 Stage 2 红队开放只读调用脱敏版 `get_library_overview` 与 `get_library_entry`（查阅 `L3/L2/R/SURVEY/INST` 轻索引与正文，**物理剥离全部 `author_node_id / author_family_id / author_branch_id` 血统列与先验总分**，依然物理禁止触碰 `worktrees/` 且盲掉 Stage 1 的 `N/S` 与 `candidate_tier`），彻底退役冗余的 `query_library_catalog` 与 2 张 FTS5 虚表，并同步更新 `library_verifier.md`；
> 3. **研讨会活跃在途计数口径完全拉齐**：确保 `wave_engine.py` 与 `wave_ledger.py` 统计在途节点时统一排除 `HIBERNATED / HUMAN_ACTIVE / DRAIN_AFTER_TURN / DRAIN_AFTER_HANDOFF`、`is_pruned = 1` 与 `REVISE_MANUSCRIPT` 退修纯叶子；
> 4. **放宽专题综述与审稿单字段弹性缓冲**：同步将 `library_surveys`、退修意见与帖流上限统一接入 `core_python/config.json` 的 2.5–3x 宽松熔断配置。
