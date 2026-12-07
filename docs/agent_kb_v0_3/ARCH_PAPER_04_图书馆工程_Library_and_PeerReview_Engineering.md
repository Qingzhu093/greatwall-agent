# GreatWall Agent 图书馆与评审工程架构与运行机制详述白皮书（Library & Peer-Review Engineering）

> **适用版本**：GreatWall Agent `v0.4.3-alpha.7`  
> **文档定位（零前提可读原则）**：本文假设读者**没有任何过往对话上下文**，完整详述 GreatWall Agent 的**图书馆与评审工程（Library & Peer-Review Engineering）**。本子系统是全院跨学派知识沉淀、科学质量把关、多专题文献测绘、群体协同研讨与终局交付的中枢。阅读本文后，你可以完整复述：中央图书馆如何用“全院一统只读工作区 View + Clone 协议、类 GitHub 实时轻索引与双路径多篇独立专题综述”根治索引与综述混为一谈的顽疾、纯净三书架与自愈胶囊如何组织全院资产、**颠倒双盲审如何在 Stage 1 过滤噪音并在 Stage 2 回归真正学术双盲审语义（且 `FULL_GOAL` 回归纯学术标签不绕过研讨会秒切 Stage 3）**、**双大区真自由脉冲跨树研讨会（`ACADEMIC` 学术区 × `PORTFOLIO` 算力区）从触发建会、前 2 轮强制全员开麦、第 3 轮起免陪跑真自由讨论（绝不机械掐断双人深辩）、三池正交清算到收敛硬需人类拍板（`PENDING_HUMAN_APPROVAL`）的完整状态机与每一步规则**，以及 Stage 3 外部不可变冻结一步终签如何收口。  
> **阅读说明**：本文以 **`v0.4.3` 完整系统设计规范**为主线撰写，并在第 7 章列出源码模块锚点与下一阶段代码重构的精确对齐清单。

---

## 目录

- [第 1 章：图书馆与评审工程的使命与四角色无状态分权编制](#第-1-章图书馆与评审工程的使命与四角色无状态分权编制)
- [第 2 章：类 GitHub 实时轻索引、纯净三书架、自愈论文胶囊与外藏情报局](#第-2-章类-github-实时轻索引纯净三书架自愈论文胶囊与外藏情报局)
- [第 3 章：双路径多篇独立专题综述体系（按需触发 × 研讨会后汇流）](#第-3-章双路径多篇独立专题综述体系按需触发--研讨会后汇流)
- [第 4 章：颠倒双盲审（Stage 1 价值横评 → Stage 2 回归真学术双盲的红队沙箱验真）](#第-4-章颠倒双盲审stage-1-价值横评--stage-2-回归真学术双盲的红队沙箱验真)
- [第 5 章：双大区真自由脉冲跨树研讨会与三段式《研讨会公报》完整机制](#第-5-章双大区真自由脉冲跨树研讨会与三段式研讨会公报完整机制)
  - [5.1 设计动机：为什么用“脉冲会议 + 亲历伴随 + 学术/算力双大区 + 真自由讨论”？](#51-设计动机为什么用脉冲会议--亲历伴随--学术算力双大区--真自由讨论)
  - [5.2 触发条件、波次节拍公式、全树自然休耕开会与慢分支零打断](#52-触发条件波次节拍公式全树自然休耕开会与慢分支零打断)
  - [5.3 四类合法参会席位（递归 CTE 祖先去重）、只读工作区与动态剥权](#53-四类合法参会席位递归-cte-祖先去重只读工作区与动态剥权)
  - [5.4 双大区同构状态机、`< 24 KB` 零删减三卡首屏与分批无损读帖](#54-双大区同构状态机-24-kb-零删减三卡首屏与分批无损读帖)
  - [5.5 双大区议题边界、「前 2 轮强制 + 真自由免陪跑不掐双人深辩」与防假收敛](#55-双大区议题边界前-2-轮强制--真自由免陪跑不掐双人深辩与防假收敛)
  - [5.6 《研讨会公报》11 类正交动作、Pre-flight 守恒门禁、人类收敛硬审批与三阶段执行器](#56-研讨会公报11-类正交动作pre-flight-守恒门禁人类收敛硬审批与三阶段执行器)
  - [5.7 散会后的自动点火、会后综述触发与微观承接闭环](#57-散会后的自动点火会后综述触发与微观承接闭环)
- [第 6 章：Stage 3 终局交付与外部不可变冻结一步终签](#第-6-章stage-3-终局交付与外部不可变冻结一步终签)
- [第 7 章：源码模块映射与 `v0.4.3` 代码对齐清单](#第-7-章源码模块映射与-v043-代码对齐清单)

---

## 第 1 章：图书馆与评审工程的使命与四角色无状态分权编制

多学派并发科研面临一对天然矛盾：**平时需要高度隔离以保护思想多样性，关键节点又需要高密度交锋、高质量学术评审与低噪音知识复用以产生跨学派跃迁。** 图书馆与评审工程正是为了统筹这一矛盾而设，由四个**完全无状态、按事件按需拉起、用完即销毁**的专职角色构成，物理权限互不重叠：

| 角色名 | 物理权限边界（网络 / 文件 / 终端） | 核心职责定位 |
| :--- | :--- | :--- |
| **`external_surveyor`**<br>（对外学术采编员） | **全院唯一可联网**（受控学术引擎 `query_academic_sources` + 原生开放 `web_search / web_fetch`）· **物理禁读院内一切文件与数据库表** · 零终端 | Stage 1 构建多学派正交外部文献图谱（经典基础界 + $\ge 3$ 条正交现代路线）；Stage 2 响应全院脱敏查新单与定向全文深化单，按**单卡单源零私货**产出外藏 `[R###]`（未传 `ref_id` 时内核自动分配） |
| **`library_verifier`**<br>（独立双盲审稿官） | 绝对断网 · **Stage 1**（`library_verifier_s1.md`）：零沙箱、零终端、只读查馆；**Stage 2**（`library_verifier_s2.md`）：全新空白异会话双区盲沙箱（`submission/` 只读且源码零篡改 + `reviewer_scratch/` 受限可写 + 断网 Shell） | 执行颠倒双盲审：Stage 1 秉持 Assume-True 与原题因果相关性做价值横评、查重（水稿仅死于此）并提炼 1–3 条精确 `claims_to_verify`；Stage 2 隐去作者/学派/源树与 Stage 1 评分分档，允许只读查阅脱敏已发表馆藏与工具手册做红队实证验真，合流极简三出口（通过 / 修 `FIX` / 捞 `SALVAGE`，正式废除反客为主的 `propose_salvaged_lemma`）；兼任 Stage 3 终稿冻结包终核 |
| **`library_chronicler`**<br>（知识测绘与终稿官） | 绝对断网 · **零写盘 · 零终端** · 只读全馆内藏、分批精读胶囊与研讨会帖流、Stage 3 受控冻结导出 | ① 承接**双路径多篇独立专题综述**（按需专题综述 + 研讨会后跨树汇流综述），客观穿透不同学派术语勾勒共性结构与空白矩阵（严禁下达路线指令）；② Stage 3 仅基于在役 `CORE L3` 汇编终局五件套 |
| **`conference_chair`**<br>（脉冲研讨会主席） | 绝对断网 · **专属只读研讨会工作区 `conference_sandboxes/<conf_id>/` + 原生 `read / glob / grep`** · 零写 · 零终端 · 全院跨树只读 `pull_lineage` / `get_library_entry` 本地 Clone | 主持双大区脉冲研讨会（`ACADEMIC` 学术区 × `PORTFOLIO` 算力区）：审阅置顶 `<24KB` 零删减三卡首屏（含名实对照、空白外藏与 `card3.full_goal_core_l3_ids`）、专题综述清单与分批无损看板帖流，按需 Clone 任意树节点源码或馆藏核查真伪，独立发动反温室共识焦点追辩，秉持 **No Domain Prejudice** 签发三段式《研讨会公报》执行 11 类正交动作（含三池清算；含收敛动作一律挂起待人类拍板） |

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

彻底告别“一个子题全生命周期只能硬塞进唯一一篇覆盖式综述”的瓶颈，GreatWall `v0.4.3` 建立借鉴 *The Station* 又与 GitHub 轻索引完美解耦的**多篇独立专题综述体系（`library_surveys`，编号 `SURVEY-###`）**。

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

### 3.3 全院 8 角色差异化 `Index → Pull` 视图矩阵（绝不预挂全馆，自适应 Clone 与无损分页）

图书馆严格遵循 **「MCP 轻索引（`< 12 KB`）→ 显式按编号 `Pull`」** 两步律：既绝不在 37% 一键把全馆文件塞进工作空间（防止模型盲目通读烧穿上下文），也不一刀切把几十 KB 全文塞进 MCP JSON 撞 50 KB Spill。`get_library_entry` 由内核根据调用方的**隔离/脱敏权限**与**物理沙箱形态**自动投影最匹配的视图：

| 调用角色（及阶段） | 权限与脱敏边界 | 显式 `Pull` (`get_library_entry`) 自动投影视图 |
| :--- | :--- | :--- |
| **`explorer`（`0%–37%` / `37%–85%`）与配对期 `lineage_companion`** | `0%–37%` 仅外藏 `[R###]` 与 `INST`（合体树含双亲 `CORE L3`）；`37%+` 全馆开放 | **独立可写 `git clone` 视图**：内核将 `L3-###` 完整胶囊或 `SURVEY / L2 / R / INST` 的 `README.md` 独立拷贝（Copy）至工作树本地可写目录 `.greatwall_library/<ID>/`（远端不可变原件物理安全），MCP 仅返 `< 1.5 KB` 目录清单与章节大纲 `toc`，由 Agent 用原生 `read / grep / import` 按需读用或原地实验改造（0 Spill） |
| **`library_verifier` · Stage 2（双区盲审沙箱）** | 物理剥离作者/学派血统与敏感注释（双盲脱敏） | **脱敏只读 `git clone` 视图**：内核将经统一脱敏正则清洗后的只读副本检出至 `blind_sandbox_<rev>/.greatwall_library/<ID>/`，供红队直接 `read / grep / pwsh` 核对前置定理成立域 |
| **`conference_chair` 与参会态 `lineage_companion`** | 全馆只读 + 全院跨树只读（零写、零终端、零 push） | **全院统一只读 `git clone` 视图（告别 MCP 搬文本妥协！）**：`conference_chair` 检出至外置专属只读工作区 `conference_sandboxes/<conf_id>/.greatwall_library/<ID>/`（及 `pull_lineage(checkout)` 至 `.greatwall_donors/<nid>/`），参会态伴随检出至原只读工作树 `.greatwall_library/<ID>/` 与 `.greatwall_donors/<nid>/`，MCP 仅返 `< 1.5 KB` 大纲，全员统一使用原生 `read / glob / grep` 精准审阅 |
| **`library_verifier` · Stage 1（零沙箱）** | Stage 1 零沙箱零原生工具 | **受控无损分页纯文本视图**：自动返回正文切片（支持 `body_offset / body_limit`，单页硬控防 Spill）与 1-hop `related_entries` |
| **`library_chronicler` / `gw_chief` / `external_surveyor` / `works_engineer`** | 各司其职（外采员唯一联网且物理零院内视图） | 测绘官与总控走专属分批只读接口（`read_chronicler_items` / `chief_read`）；仪器科走 `get_works_engineering_queue` 轻索引与按 `ticket_id` 单查 |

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
- **`submission/`（递归 `0o444 / 0o555` 物理只读 · 源码零篡改 + 结构化安全脱敏 + 完整交付物镜像）**：挂载待审手稿胶囊（可执行源码 `.py / .sha256` 等一律二进制 `shutil.copy2` 零触碰；`.md / .txt` 文档与结构化 `.json / .yaml / .yml / .csv` 及 `obs_snapshots/` 经 `blind_sanitize.py` 安全脱敏清洗身份字段而完整保留数值结构；自动镜像同级 `deliverables/{code,logs,dev}` 与 `.jsonl` 日志；`paper.md` 容限放宽至 `120 KB`，单文件/总正文熔断 `1 MB`）、`CLAIMS_TO_VERIFY.md`、已绑观测快照 `obs_snapshots/<obs_id>/`、公开工具手册 `instruments_readonly/`（彻底移除顶层冗余旧 `tools/` 硬链接），以及可能存在的 `OMITTED_LARGE_DATA.md`；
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

## 第 5 章：双大区真自由脉冲跨树研讨会与三段式《研讨会公报》完整机制

> 本章用最高颗粒度完整拆解 `v0.4.3-alpha.7` 双大区真自由脉冲研讨会的每一环（含主席沙箱 `.greatwall_lineage/` 完整树投影、`card1.open_leads` 直呈、热注入 `human_agenda_md` 置顶横幅、每轮前动态刷新快照与 `10 + 10` 上限），确保任何零上下文读者与施工协作者无需翻阅源码即可完整复述整套会议机制。

### 5.1 设计动机：为什么用“脉冲会议 + 亲历伴随 + 学术/算力双大区 + 真自由讨论”？

1. **为什么不用常驻聊天群？** 开放科研需要“长时间互不干扰的异质深潜（Divergence）”与“短促高密度的跨学派碰撞（Convergence）”交替律动。常驻聊天室会导致智能体频繁互相锚定、迅速坍缩为同质思考。
2. **为什么拆成同一会话、记忆与历史帖连贯的「学术区 × 算力区」双大区？**
   - 研讨会肩负两类截然不同又前后相扣的宏观使命：一是**学术真伪与反路灯鉴宝**（哪些新机理站得住？全院是不是困在同一盏概念路灯下？哪些夜科学假说与好 `open` 方向是真火种？），二是**算力流转与三池清算**（槽位怎么配？开哪棵正交新树、休耕哪棵内卷树、合体哪两条成熟线、各树 `OPEN` 工单池与夜科学池里具体留谁裁谁？）。
   - 若混在一锅里聊，学术争鸣会被算力讨价还价稀释，或者三池细节会把会议拖入宏观短视；若拆成两场割裂的会议，又会丢掉上下文。将同一块共享看板分为 **`ACADEMIC`（学术区）** 与 **`PORTFOLIO`（算力区）** 两大区，同一批保活 `resume` 伴随导师与主席无缝连贯推进，**不设僵硬流程步数，只设清晰科学/算力议题**，先定“科学上值不值得”，再定“算力上怎么落子”！
3. **为什么坚持「前 2 轮强制开麦 + 第 3 轮起真自由免陪跑不掐双人深辩」？**
   - 第 1 轮背靠背独立亮牌（NGT）斩断先发言锚定；第 2 轮强制全员互评杜绝“第一次看见同行帖子就草率点 `ready_to_converge=true` 敷衍收场”；
   - 第 3 轮起允许已聊透的导师静坐旁听不再陪跑，但只要有新点名反驳即自动重新唤醒，且**绝不用低软顶（如 2–4 轮）粗暴掐断两位学者围绕关键反例/边界的深度激辩**——真正高质量的双人多轮交锋往往是全场最有价值的科学产出，仅在极宽松物理防爆底线（单区 10 轮或伴随上下文达 `78%` 安全水位）时才保护性交棒主席。

### 5.2 触发条件、波次节拍公式、全树自然休耕开会与慢分支零打断

1. **三种干净自然的建会条件（`wave_engine.py:check_and_open_wave_conference`）**：
   - **自动波次达标触发**：子题处于 `DISPATCHING` 且无进行中研讨会，当本波新封存主线/预备队节点数 `completed_nodes_since_last_conference >= threshold`（退修纯叶子不计入）时自动建会，其中：
     $$\text{effective\_slots} = \max\Big(\sum_{\text{ACTIVE}} \text{slot\_quota},\ \text{活跃在途主线节点数}\Big)$$
     $$\text{threshold} = \max\big(\text{wave\_conference\_min\_completed\_nodes},\ \text{effective\_slots} \times \text{wave\_conference\_branch\_multiplier}\big)$$
     默认 `min_completed_nodes = 2`、`multiplier = 2`；
   - **全树自然挖空休耕直接开正常研讨会（防全院大萧条与审稿抢跑死锁）**：当某 `DISPATCHING` 子题**全部活跃树均已自然挖空休耕（$\sum_{\text{ACTIVE}} \text{slot\_quota} = 0$ 且活跃在途主线节点数 $= 0$）、本子题在途盲审队列与退修短槽均已落定（`not has_pending_review_or_revise_pipeline`），且存在已封存的历史或本波前线节点**时，意味着当前批次全部路线与在途审稿已交卷，系统自然而然直接召开正常研讨会（正常会议怎么走它就怎么走）；若主线休耕时尚有在途审稿或退修叶，则等待审稿终判（Stage 1/2 结案出口）或退修叶放弃重投结案后自动复查并立即拉起研讨会，绝不陷入无人值守死锁；
   - **冷启动 / 人类或总控强召（`force=True`）**：只要子题未 `CLOSED / STOPPED_SOLVED`，人类 PI 可经 `gw_chief` 立即召会，并可选注入 `human_agenda_md` 特邀议题；
   - **建会原子动作**：分配 `conference_id = wc_<qid>_w<wave_no>_<6hex>`、`chair_session_id = gw-chair-<conference_id>`，清零波次计数器，落库并入队 Outbox `RUN_WAVE_CONFERENCE`。
2. **开会锁盘与慢分支零打断**：
   - 会议未达终态前，本子题暂停派发新主线节点，防止槽位账本在讨论期间漂移；
   - **对在途慢铲子绝对零打断**：正在运行的慢探索节点继续自然推进，该分支派其最近一代已封存祖先的伴随导师代席即可。

### 5.3 四类合法参会席位（递归 CTE 祖先去重）、只读工作区与动态剥权

1. **递归 CTE 严格子树祖先去重 + 四类代表身份显式透传（`wave_ledger.py`）**：
   - 收集本波新封存各独立分支末端节点 + 在途慢铲子的紧邻已封存父节点（**物理排除 `is_revise_leaf = 1` 的退修纯叶子**），经 SQL 递归 CTE 剔除子树下方已有后代入席的祖先节点，将席位收束在独立活跃分支最前线；
   - **`participants_compact` 与双大区参会提示词显式标注四类合法代表身份**（彻底根治“代表脸盲”）：① **主线攻关代表**（`PURE`）；② **跨树合体代表**（`SYNTHESIS`，标注 `donor_family_ids` 与 `borrowed_slot_from`）；③ **人类总预备队代表**（`HUMAN_SEEDED` / `is_human_reserve = 1`）；④ **慢分支代父出征代表**（`slow_branch_snapshot = true`，标注正在热跑的 `in_flight_generation`）。
2. **全员只读工作区 + 统一 `View / Clone` + 动态零写权剥权**：
   - **参会伴随**：直接 `resume` 亲历会话（保留一手记忆），留在已只读锁定的原工作树内保留原生 `read / glob / grep`，宿主动态卸载全部写档案工具，同时开放全院跨树只读 `pull_lineage(tree/readme/filter/checkout)` 与 `get_library_entry` 本地 Clone；
   - **研讨会主席**：建会/入场时由 `conference_sandbox.py` 自动装配外置专属只读工作区 `conference_sandboxes/<conf_id>/`（含只读公开题面 `inputs/` 与 **`.greatwall_lineage/<family_id>_tree.md` 完整无截断演化树与全量 `OPEN` 池投影**），同样配备原生 `read / glob / grep`（零写、零终端、零 push）与跨树全院只读 `pull_lineage` / `get_library_entry` 本地 Clone。

### 5.4 双大区同构状态机、`< 24 KB` 零删减三卡首屏与分批无损读帖

```mermaid
stateDiagram-v2
    [*] --> CheckParticipants: check_and_open_wave_conference()<br/>入队 Outbox RUN_WAVE_CONFERENCE

    CheckParticipants --> ROUND_1_OPEN_POSTS: 参会封存末端 >= 2 席<br/>(学术区 R1：NGT 背靠背独立亮牌)
    CheckParticipants --> ADJUDICATING: 参会末端 < 2 席 (含冷启动)<br/>跳过讨论直接签发公报

    ROUND_1_OPEN_POSTS --> FREE_DISCUSSION: 全员交齐 R1 首帖 (section=ACADEMIC)<br/>解封 R1 帖文，进入学术区 R2 (强制全员互评)

    FREE_DISCUSSION --> FREE_DISCUSSION: R2 物理禁早收；R3+ 自由讨论<br/>(免陪跑 + 反驳重新唤醒 · 不掐断双人深辩 · 10轮/78%安全底线)
    FREE_DISCUSSION --> CHAIR_MODERATION: 活跃发声者自然收束或触安全底线<br/>进入学术区主席研判

    CHAIR_MODERATION --> FOLLOWUP_DEBATE: 主席调 moderate_conference_round<br/>(CONTINUE_DEBATE，1–3 组焦点，上限 2 轮)
    FOLLOWUP_DEBATE --> CHAIR_MODERATION: 被点名代表全部回应

    CHAIR_MODERATION --> PORTFOLIO_DISCUSSION: 主席调 moderate_conference_round<br/>(ADVANCE_TO_PORTFOLIO，落盘学术纪要，切入算力区 P1)

    PORTFOLIO_DISCUSSION --> PORTFOLIO_DISCUSSION: P1/P2 强制全员亮牌与互评；P3+ 自由清池讨论<br/>(免陪跑 + 反驳重新唤醒 · 不掐断双人深辩 · 10轮/78%安全底线)
    PORTFOLIO_DISCUSSION --> PORTFOLIO_MODERATION: 算力区自然收束或触安全底线

    PORTFOLIO_MODERATION --> PORTFOLIO_FOLLOWUP: 主席调 CONTINUE_DEBATE (上限 1 轮)
    PORTFOLIO_FOLLOWUP --> PORTFOLIO_MODERATION: 被点名代表全部回应

    PORTFOLIO_MODERATION --> ADJUDICATING: 主席调 CONVERGE_TO_COMMUNIQUE<br/>落盘总纪要进入公报签发

    ADJUDICATING --> COMPLETED: AUTOPILOT 且不含 CONVERGE_SUBPROBLEM<br/>Pre-flight 通过 → 三阶段原子落地 + 点火新树 + 会后综述
    ADJUDICATING --> PENDING_HUMAN_APPROVAL: WAVE_CONFIRM 或含 CONVERGE_SUBPROBLEM<br/>(无人类绝不擅自收敛结题！挂起省算力等 PI 拍板)
    PENDING_HUMAN_APPROVAL --> COMPLETED: 人类/总控带可选 overrides 批复落地
```

**主席置顶 `< 24 KB` 零删减三卡首屏与分批无损读帖**：
- `agenda_json` 严禁塞入大块账本；主席调用 `get_conference_dossier(conference_id)` 时，置顶首屏控制在安全的 **`< 24 KB`**（远低于 50 KB Spill 红线，**永久禁止清空 `orthogonal_contrast`、`latest_about_md`、`agenda.questions`、`unexplored_external_cards`、`full_goal_core_l3_ids` 等核心治理字段**），包含三张高信噪比卡片（各树具体 `OPEN` 工单与代码细节统一按需通过 `pull_lineage(mode="tree"|"checkout")` 获取，不撑爆首屏）：
  - **卡 1（活跃流派名实照妖矩阵）**：并排呈每棵树的不可变 `mechanism_signature` 与 `orthogonal_contrast`、当前实干 `latest_about_md`（与代际）、`slot_quota`、在跑数、`open_frontier_leads_count`、**紧凑 `open_leads`（含精确 `lead_id / priority / lead_kind`）与 `slot_summary`**、防归档保护期（明确标注“可正常休耕调槽”）、空余机动槽 `free_slots` 与借槽关系 `borrowed_slot_from / slot_lent_to`；
  - **卡 2（高潜未测种子、新增开放构想与空白外藏矿脉）**：`62%` `UNTESTED` 夜科学赌注（经 `RESOLVE_HOLIDAY_BETS` 显式核销后自动移出待决池）、新增 `NON_BLOCKING` 开放构想（`recent_open_ideas`）、仅按在役 `L3/L2` 实质检验口径筛出的空白外藏 `unexplored_external_cards`、以及一次性 `DISCRIMINATOR` 客观对拍报告；
  - **卡 3（目标完成度、候选完备 `L3` 与精准信号灯）**：完整 `question_goal_md`、在役 `CORE L3` 进度、**经 Stage 2 贴标 `FULL_GOAL` 的候选 `full_goal_core_l3_ids`（由研讨会综合研判是否提请人类收敛）**、在途核心审稿管线计数 `in_flight_core_pipeline_count`、官方门禁观测汇总（如有）、`OPEN` 承重悬赏缺口、路灯与饱和信号灯；
- 紧随首屏给出专题综述清单与带 `section / section_round` 标记的楼层索引 **`posts_index`**；主席与参会代表通过 **`read_conference_posts(section="ALL"|"ACADEMIC"|"PORTFOLIO", ...)`** 按区、帖号或轮次分批无损精读全文（单次 `< 36 KB`）。
- **每轮前动态刷新看板快照 + 热注入议题置顶横幅 + 拆清主线/退修前沿计数**：研讨会每进入新一轮及主席控场前，动态实时刷新 `hard_ledger`（同步透出 `agenda` 与 `human_agenda_md`，绝不丢单），若存在人类通过 `inject_conference_agenda` 热注入的 `human_agenda_md`，`wave_conference_runner.js` 在首屏以醒目置顶横幅直呈全员；同时 `card1.families` 将主线待挖前沿数与退修队列数彻底拆清并附精确 `open_leads`，彻底消灭主席盲猜 `lead_id` 撞 Pre-flight 拒单。

### 5.5 双大区议题边界、「前 2 轮强制 + 真自由免陪跑不掐双人深辩」与防假收敛

| 大区 / 阶段 | 执行角色 | 核心工具与硬门禁 | 议题边界与收束规则 |
| :--- | :--- | :--- | :--- |
| **第一大区 · `ACADEMIC` 学术区**<br>`ROUND_1_OPEN_POSTS`（R1 盲发）→ `FREE_DISCUSSION`（R2 强制互评，R3+ 自由讨论） | 全体合法封存伴随（携带 4 类显式身份） | `get_companion_context` + `pull_lineage` / `get_library_entry`（本地 Clone + 原生 `read/glob/grep`）+ `read_conference_posts(section="ACADEMIC")` → `submit_conference_statement`<br>**门禁**：R1 NGT 物理盲发 + 跨树查卷门禁；**R1 & R2 物理禁止提前收敛** | **只谈「真假、深度与科学价值」**：① 本代新机理/定理/反例与范式忠实度自白；② 把全场路线假设取交集，穿透术语拆解概念级集体路灯盲区；③ 用宏观标尺为新分支方向、62% 夜科学假说、好 open 问题与空白外藏 `[R###]` 鉴宝真伪与范式归属 |
| **学术区主席控场**<br>`CHAIR_MODERATION` ↔ `FOLLOWUP_DEBATE`（`<= 2` 轮） | `conference_chair` 与被点名代表 | `get_conference_dossier` + `read_conference_posts` + `pull_lineage(checkout)` 原生读码 → `moderate_conference_round(CONTINUE_DEBATE \| ADVANCE_TO_PORTFOLIO)` | 独立反温室共识质询（1–3 组 `focus_topics`）；确认科学大局明朗后调 **`ADVANCE_TO_PORTFOLIO`** 写入《学术区共识纪要》切入算力区 |
| **第二大区 · `PORTFOLIO` 算力区**<br>`PORTFOLIO_DISCUSSION`（P1 全员亮算力方案，P2 强制全员互评，P3+ 自由清池讨论） | 同一批保活 `resume` 伴随（记忆与学术帖文全程保留） | `pull_lineage(mode="tree")` 按需翻看任意树完整 `OPEN` 池与夜科学池 + `read_conference_posts(section="PORTFOLIO")` → `submit_conference_statement`<br>**门禁**：**P1 & P2 物理禁止提前收敛** | **只谈「算力流转与三池清算」**：① 顺着学术区结论讨论开正交新树、休耕让槽、成熟双线跨树合体、归档或提请收敛；② 逐池公开评议各树 `OPEN` 工单的 `DROP / REPRIORITIZE / SEED`、待决夜科学假说的 `PROMOTE_TO_LEAD / DISMISSED` 与悬赏池升降级 |
| **算力区主席控场 & 公报裁决**<br>`PORTFOLIO_MODERATION` ↔ `PORTFOLIO_FOLLOWUP`（`<= 1` 轮）→ `ADJUDICATING` | `conference_chair` | `moderate_conference_round(CONTINUE_DEBATE \| CONVERGE_TO_COMMUNIQUE)` → `submit_conference_verdict` | 必要时 1 轮算力焦点追辩，随后签发三段式《研讨会公报》（11 类正交动作 + 5 道 Pre-flight 门禁 + Meta-Review 品味反哺） |

**真自由讨论（R3+ / P3+）防假收敛与免陪跑核心法则**：
1. **`ready_to_converge` 严格语义（默认 `false`）**：填 `true` 仅表示“针对我的质疑已全部答复完毕、我对他人最新发言已无新增科学/算力异议、愿意静坐旁听”，绝不代表礼貌附和；
2. **免陪跑静坐与反驳重新唤醒**：上一轮已填 `ready_to_converge = true` 且最新一轮未被任何新帖通过 `reply_to_post_nos / target_node_ids` 点名的代表，下一轮跳过静坐不再唤醒；一旦有新帖点名反驳或追问他，下一轮自动重新唤醒他获得回应权，且该轮物理不得提前收束；
3. **绝不机械掐断双人深辩**：只要场上仍有活跃发言者提出新质疑（`CRITIQUE_SEAM / WARN_STREETLIGHT` 点名同行）或填 `ready_to_converge = false`，讨论自然延续，哪怕仅剩两位代表持续多轮针锋相对；仅在宽松物理兜底线（单区满 `10` 轮，或宿主检测到活跃待发言伴随上下文触及 `78%` 安全水位）时保护性交棒主席。

### 5.6 《研讨会公报》11 类正交动作、Pre-flight 守恒门禁、人类收敛硬审批与三阶段执行器

#### A. 11 类正交标准调控动作精确契约（`wave_verdict_actions.py` + `wave_verdict_pool_actions.py`）

| 动作类型 (`type`) | 必填核心参数 | 行为语义与边界 |
| :--- | :--- | :--- |
| **1. `SET_TREE_SLOTS`** | `family_id`, `slot_quota` (`>= 0`) | 调节树配额；`slot_quota = 0` 为**可逆休耕**（不触发归档保护拦截）；多余在途主线铲子温和退场，**物理豁免 `is_revise_leaf = 1` 退修纯叶子与 `is_human_reserve = 1` 人类总预备队** |
| **2. `PRUNE_BRANCH_TIP`** | `node_id`, `reason`, *(可选)* `cancel_gap_ids` | **零株连**：仅置指定节点 `is_pruned = 1`、温和 `DRAIN` 该节点本身、自动 `DROPPED` 以该节点为 `anchor_node_id` 或 `INTRA_MERGE` 副供体的未认领工单，绝不株连整棵树或兄弟/合法在跑子代 |
| **3. `ARCHIVE_FAMILY`** | `family_id`, `reason`, *(可选)* `salvage_node_ids` | 永久归档停产学派树（若该树系借槽合体树，**按 `borrowed_slot_from` 原路退槽**），自动挑选最多 2 个未送审实证末端入队沉船打捞 |
| **4. `OPEN_NEW_TREE`** | `mechanism_signature`, `orthogonal_contrast`, `slot_quota` (`>=1`), *(可选)* `requires`, `seed_goal_md` | 开辟全新正交概念学派树（禁复活死树名），赋予 `protection_waves_left = 1` 保护期并写入种子前沿 |
| **5. `SPAWN_SYNTHESIS`** | `primary_node_id`, `secondary_node_id`, `synthesis_goal_md`, `slot_quota` (`>=1`), *(推荐)* `mechanism_signature`, `orthogonal_contrast`, *(可选)* `borrowed_slot_from`, `requires` | 跨学派对称双供体合体建新树（双亲分属不同学派，显式锚定超越任一单边母树的新耦合机制），中立空白桌面 + 全代不断奶 + 可逆借槽支持 |
| **6. `MANAGE_FRONTIER_POOL`** | `op` (`DROP \| REPRIORITIZE \| SEED`), 对应 `lead_ids` / `(lead_id, priority)` / `(family_id, goal_md, priority, lead_kind, anchor_node_id, secondary_node_ids/donor_node_ids, clean_slate)` | **池 ①（`OPEN` 工单池）精准手术刀**：淘汰过时/误吹高优旧单（`DROP`）、调整在池单优先级（`REPRIORITIZE`）、或按战略向指定活跃树补种 `EXTEND / BACKTRACK_BRANCH / INTRA_MERGE` 新工单（`SEED`） |
| **7. `RESOLVE_HOLIDAY_BETS`** | `node_id`, `resolution` (`PROMOTE_TO_LEAD \| DISMISSED`), *(转正时可选)* `target_family_id`, `goal_md`, `priority`, `reason` | **池 ③（夜科学未测假说池）四态闭环手术刀**：将 `UNTESTED` 赌注显式结案为 `PROMOTE_TO_LEAD`（原子更新 `outcome='PROMOTED'` 并注入目标树 `OPEN` 池）或 `DISMISSED`（更新 `outcome='DISMISSED'` 移出 `card2` 待决池） |
| **8. `MANAGE_LEMMA_GAP`** | `op` (`PROMOTE_LOAD_BEARING \| DEMOTE_NON_BLOCKING \| CANCEL \| CREATE`), `gap_id` / `gap_ids` / `formal_statement_md` | **池 ②（全院悬赏备忘池）治理手术刀**：升级承重悬赏、降级过重悬赏、新建悬赏或取消过时悬赏 |
| **9. `DISCRIMINATOR`** | `description`, *(可选)* `target_node_ids` | 委托仪器科锻造一次性 `ANALYZER`（`RESEARCH_TOOL`）对已有真实可运行代码快照的争议节点直测，报告直达下波硬账本，结案后自动退役 |
| **10. `CONVERGE_SUBPROBLEM`** | `mode` (`CONVERGE_FULL_COMPOSITE \| CONVERGE_SATURATED`), `summary_md`, *(完备必填)* `composite_entry_ids` ($\ge 1$ 篇 `FULL_GOAL` 或 $\ge 2$ 篇拼装核心 L3) | **唯一合法 Stage 3 收敛入口 + 人类硬审批门禁**：`CONVERGE_FULL_COMPOSITE` 兼容单篇 `FULL_GOAL`（`rigor >= 7`，批复后直接置 `STOPPED_SOLVED` 并温和 `DRAIN` 在途节点）或多篇拼装终核；`CONVERGE_SATURATED` 置 `PAUSED_SATURATED`。**凡公报含本动作，无论是否处于 `AUTOPILOT`，一律强制挂起 `PENDING_HUMAN_APPROVAL` 省算力等人类 PI 拍板！** |
| **11. `PAUSE_FOR_HUMAN`** | *(可选)* `reason` | 仅限 `WAVE_CONFIRM` 模式使用；`AUTOPILOT` 下 Pre-flight 物理拒绝（收敛请直接使用 `CONVERGE_SUBPROBLEM`，内核自动挂起审批） |

#### B. 五道 Pre-flight 数据库干跑硬门禁（提交公报与总控带补丁批复前均执行）
1. **总铲子无债守恒门禁**：模拟推演全部归档、调槽、开新树与合体后，活跃树 $\sum_{\text{ACTIVE}} \text{slot\_quota} \le M$；
2. **保护期与防误杀门禁**：禁止 `ARCHIVE_FAMILY` 归档仍处 `protection_waves_left > 0` 或开会后刚产出新 `CORE L3` 的树（提示改用 `SET_TREE_SLOTS(0)` 可逆休耕），禁止复用已 `ARCHIVED` 死树名；
3. **真跨树合体与三池实存门禁**：`SPAWN_SYNTHESIS` 双亲必须分属不同学派树；`MANAGE_FRONTIER_POOL` 与 `RESOLVE_HOLIDAY_BETS` 目标工单/赌注须实存有效；
4. **收敛排他与实证门槛 + `AUTOPILOT` 守卫**：单份公报至多 1 条 `CONVERGE_SUBPROBLEM`；`CONVERGE_SATURATED` 严禁同夹 `OPEN_NEW_TREE / SPAWN_SYNTHESIS` 且须无 `OPEN` 承重缺口；`CONVERGE_FULL_COMPOSITE` 须全部为当前口径在役 `CORE L3`（`rigor >= 7`），且若仅点名 1 篇须已具 `goal_coverage = 'FULL_GOAL'`；`AUTOPILOT` 下硬拒 `PAUSE_FOR_HUMAN`；
5. **纯物理「有槽必有单」守恒门禁（含结题豁免）**：模拟全部 Phase 1–3 动作后，凡 `ACTIVE` 且 `slot_quota > 0` 的树若 `在途主线数 + OPEN 非退修主线工单数 == 0`，Pre-flight 拦截提示补 `MANAGE_FRONTIER_POOL(SEED)` 或 `SET_TREE_SLOTS(0)` 休耕（若公报同时含 `CONVERGE_SUBPROBLEM` 则自动豁免）。

#### C. 三阶段无损拓扑执行顺序
- **Phase 0（先裁旧与调槽）**：`ARCHIVE_FAMILY` → `PRUNE_BRANCH_TIP` → `SET_TREE_SLOTS`；
- **Phase 1（再用空槽增长与清前端池）**：`OPEN_NEW_TREE` → `SPAWN_SYNTHESIS` → `MANAGE_FRONTIER_POOL` → `RESOLVE_HOLIDAY_BETS`；
- **Phase 2（最后跨树协同与终局）**：`DISCRIMINATOR` → `MANAGE_LEMMA_GAP` → `CONVERGE_SUBPROBLEM` → `PAUSE_FOR_HUMAN`。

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
| **轻索引概览、Markdown 渲染与自愈胶囊** | `core_python/mcp_server/control_plane/paper_capsule.py`<br>`core_python/mcp_server/control_plane/library_survey_view.py`<br>`core_python/mcp_server/tools_explorer_pull.py`<br>`core_python/mcp_server/tools_library_entry_pull.py` | `render_library_overview_md`、`trim_summary_to_bytes`、`freeze_l3_paper_capsule`（`OMITTED_LARGE_DATA.md`）、`get_library_overview`、`get_library_entry` |
| **外藏学术引擎与采编** | `core_python/mcp_server/academic_search_engine.py`<br>`core_python/mcp_server/tools_surveyor.py` | `query_academic_sources`（OpenAlex/arXiv/Crossref/Wikipedia）、`publish_external_literature_card` |
| **双路径多篇专题综述与 Stage 3 导出** | `core_python/mcp_server/tools_library_roles.py`<br>`core_python/mcp_server/tools_topic_surveys.py`<br>`core_python/mcp_server/control_plane/delivery_freeze.py` | `get_chronicler_snapshot`、`read_chronicler_items`、`publish_topic_survey`、`request_topic_survey`、`export_stage3_final_delivery` |
| **颠倒双盲审与双区沙箱** | `core_python/mcp_server/control_plane/blind_sandbox.py`<br>`core_python/mcp_server/control_plane/blind_sanitize.py`<br>`core_python/mcp_server/tools_verifier.py`<br>`core_python/mcp_server/tools_verifier_stage2.py`<br>`core_python/mcp_server/tools_verifier_merge.py`<br>`core_python/mcp_server/tools_verifier_helpers.py`<br>`dsh_plugin/lib/orchestrator/dispatch_stage2.js` | `get_triage_manuscript_and_peers`、`submit_stage1_triage_decision`、`stage_blind_review_sandbox`、`sanitize_blind_structured_text`、`get_blind_verify_sandbox`、`submit_stage2_verify_verdict`、`merge_stage1_and_stage2_verdict` |
| **双大区真自由研讨会与三阶段执行器** | `core_python/mcp_server/control_plane/conference_sandbox.py`<br>`core_python/mcp_server/control_plane/wave_engine.py`<br>`core_python/mcp_server/control_plane/wave_board_state.py`<br>`core_python/mcp_server/control_plane/wave_ledger.py`<br>`core_python/mcp_server/control_plane/wave_board_reader.py`<br>`core_python/mcp_server/control_plane/wave_verdict_actions.py`<br>`core_python/mcp_server/control_plane/wave_verdict_pool_actions.py`<br>`core_python/mcp_server/control_plane/wave_verdict_gap_actions.py`<br>`dsh_plugin/lib/orchestrator/wave_conference_runner.js`<br>`dsh_plugin/lib/orchestrator/wave_conference_prompts.js` | `stage_conference_sandbox`（`.greatwall_lineage/` 投影）、`check_and_open_wave_conference`、`build_wave_hard_ledger`、`read_conference_posts(section=...)`、`preflight_validate_wave_actions`、`execute_wave_phases`、`WaveConferenceRunner` |
| **四角色高品味科学宪章** | `core_python/agents/external_surveyor.md`<br>`core_python/agents/library_verifier.md`<br>`core_python/agents/library_chronicler.md`<br>`core_python/agents/conference_chair.md` | 单卡单源铁律、颠倒真双盲宪章、双路径客观综述测绘、双大区真自由研讨与人类收敛硬门禁 |

### 7.2 现行 `v0.4.3-alpha.7` 已对齐说明

> [!NOTE]
> **本轮 `v0.4.3-alpha.7` 在图书馆与评审工程中已全面落地的核心升级**：
> 1. **盲审 Stage 2 六连雷彻底拆弹**：新增 `blind_sanitize.py` 对 `.json / .yaml / .yml / .csv` 与 `obs_snapshots/` 执行结构安全脱敏；自动镜像同级 `deliverables/{code,logs,dev}` 与 `.jsonl`；`paper.md` 容限放宽至 `120 KB`（熔断 `1 MB`）；移除沙箱顶层冗余旧 `tools/` 硬链接；
> 2. **研讨会主席工作区完整树投影 + 热注入置顶闭环**：新建 `conference_sandbox.py` 落盘 `.greatwall_lineage/<fid>_tree.md`；`card1` 直呈 `open_leads` 与 `slot_summary`；修复 `refresh_conference_live_snapshot` 漏返 `agenda / human_agenda_md` 并在 `wave_conference_runner.js` 置顶醒目展示；重铸 `conference_chair.md`、`companion_conference.md` 与 `wave_conference_prompts.js` 的独立思辨品味；
> 3. **沿袭 `alpha.6` 极简三出口与退修双轨闭合**：正式下线 `propose_salvaged_lemma`（42 工具），统一收口为通过 / 修 `FIX` / 捞 `SALVAGE`，优先级 `500/400/300` 硬分层。
