# GreatWall Agent 图书馆与评审工程架构说明（Library & Peer-Review Engineering）

> **适用版本**：GreatWall Agent `v0.3.4`  
> **文档定位**：本文从零前提视角完整拆解 GreatWall Agent 的**图书馆与评审工程（Library & Peer-Review Engineering）**。本子系统是跨学派树知识沉淀、科学质量同行评议与宏观森林治理的总枢纽，统一管辖四大模块：**① 外藏 `[R###]` 与内藏三层馆藏（`CORE / ADDENDUM / SUPERSEDED`）/ `L3` 微型论文胶囊（含 `CAPSULE_API.md`）/ `L2` 避坑雷达**；**② 确定性 SQL 三层目录 + 纯只读《子题知识导览图》+ 按需院内专题文献综述**；**③ 双区空白沙箱中的单一纯粹两阶段三维同行盲审（自动挂载母本与精确 Diff、`delivery_notes_md` 非阻塞剥离）与沉船打捞**；**④ 活跃前沿末端全量参会的脉冲研讨会与三段式《研讨会公报（Wave Conference Communiqué）》（以极简三卡账本统筹四通道强制收敛、机制名实核查、开拓 `OPEN_NEW_TREE`、Pull 驱动跨树融合 `SPAWN_SYNTHESIS`、反路灯定点剪枝、动态铲子调配与 `gw_chief` 带补丁协同批复）**。

---

## 1. 图书馆与评审工程要根治哪八个真实病灶？

1. **首题（Q1）永远无法收敛的顽疾**：旧版缺乏对 `Parse 0` 原始完成判据的逐项硬对账，综述官与参会代表不断把文末延伸设想当成“未解缺口”无限推移终点线；复杂题急需的多篇拼图组合终核（`COMPOSITE_FULL_GOAL`）既未挂载子篇代码附录，又存在一旦被判 `REVISE` 就直接掉入 `CLOSED_REFUTED` 污染 `L2`（或撞死 `open_lemma_gaps.blocked_node_id` 非空外键）的严重漏洞；同时边角修补不断清零停滞计数器，骗过了饱和止盈机制。
2. **“活态四栏大综述（Living Survey）”引发的群体趋同与二传失真**：单人撰写的常驻主观四栏总览既诱导全院探索者在 `37%` 后视角趋同，又在研讨会中场（`SURVEY_REFRESHING`）充当多余二传手拖慢节奏。
3. **`L3` 论文“有皮无肉”与盲审沙箱残缺**：旧版论文挤在交班框里无独立代码附录与佐证数据包；盲审沙箱存在漏拷 `tools/`、丢弃 `runs/`、全只读无处写反例脚本等缺陷，且缺乏核查“被引用前置定理是否被偷换前提”、原样复跑公开仪器及 Stage 2 锁盘后按 `review_id` 安全查重原文的手段。
4. **盲审硬编码规则与通用非标量框架自相矛盾**：在代码中写死一刀切“`≥5%` 标量提升”“`novelty<=3` 强制改判重复退稿”“正则抠 `20%` 精简”，与纯定理证明、构造反例、Pareto 仿真和开放机理发现直接冲突。
5. **路灯效应吞噬算力**：模型本能沉溺于零测度退化修补、无机制微调或为已死路线刷格式证明，若不在评审分层与研讨会剪枝两端同时阻断，全院算力将空耗在路灯下。
6. **研讨会短促死板、主持人无查卷权、并发竞态与电报式字数桎梏**：背对背盲投两轮即散会，主持人看不见争议论文与附录代码、无法点名追辩；公报与发言被过死字数硬截断逼成干瘪电报；开会期间快铲子乱领新活导致槽位账本漂移，人类审批公报也缺乏微调覆写通道。
7. **馆藏“只进不出”与胶囊不可复用**：第五轮实测 20 篇 `L3` 平铺混杂（v5–v12 同台打架）；20 个胶囊仅被挂载 **2 次**；Stage 1 专题综述 100% 失败；`ADDENDUM` 附页靠“防归档免死金牌”锁死老树进化。**根治靠源头原子三层退场 + `CAPSULE_API.md` 即插即用契约，而不是让编年史官后台异步改写 `supersedes`**（不跑沙箱代码的角色后台改状态既有并发竞态、又有误杀有效成果风险）——**所有馆藏结构关系必须在盲审 Stage 2 落锤那一刻同事务原子敲定**。
8. **外藏“网页残片拼凑”与盲审算力黑洞**：`web_fetch` 15/15 全败、`web_search` 只返残碎网页 snippet，采编员只能靠默写老教材或拼凑野鸡学位论文残句，6/8 外藏停在 `abstract_only`；同时盲审吞噬 **`33.7%` 全院算力（850.7 分钟）**，组合终核因“摘要漏写非官方声明”写入 3 条 `LOAD_BEARING gap` 误锁子题四小时。**根治靠专用学术引擎 + 沙箱自动挂载母本 Diff + 硬伤与包装瑕疵一刀切分离，而不是设立标准更低的“附页快核轻审双轨制”**（后者必被钻空子逃避红队严审，且双套状态机使评审复杂度翻倍）。

---

## 2. 图书馆四角色物理分权编制（全部无状态按需拉起，零僵尸工具）

全院 `CONTRACTS_SCHEMA_VERSION = "0.3.4"` 注册表共 **8 角色 × 45 内核窄工具**，其中图书馆四角色各持最小专属工具集（`external_surveyor` 3 个含 `query_academic_sources`；`library_chronicler` 与院内综述共享 6 个；`conference_chair` 3 个；`library_verifier` 5 个），另加全院共享的 `submit_works_ticket`：

| 角色名 | 网络 / 文件 / 终端物理边界 | `v0.3.4` 核心职责与权限边界 |
| :--- | :--- | :--- |
| **`external_surveyor`**<br>（对外文献检索员） | **全院唯一可联网** · 专属受控学术引擎 `query_academic_sources`（零本地文件访问）· 物理禁读任何院内文件与表 | 直连 OpenAlex / arXiv / Crossref / Wikipedia MediaWiki，并可按 `arxiv_id` / `oa_url` 服务端解析 HTML / `ar5iv` / TeX 源码中的定理与公式段落；按**单卡单源零私货**铁律产出标注 `read_depth` 的外藏参考卡 `[R###]`；查无可靠来源如实报 `UNAVAILABLE_REPORT` |
| **`library_verifier`**<br>（独立空白沙箱盲审官） | 绝对断网 · 双区空白沙箱（`submission/` 只读 + **`reviewer_scratch/` 受限 `write`** + 断网终端） | ① **单一纯粹**两阶段三维同行盲审（Stage 1 附脱敏引用前提、只读公开仪器与手册、**母本已审快照与精确 Diff** 盲测锁 `Rigor`；**Stage 2 经宿主绑定 `review_id` 强验 `stage1_locked_at IS NOT NULL` 后解锁只读 `get_library_entry` 深度查重**）；② **源头原子三层定性**（`entry_tier = CORE / ADDENDUM`、`confirmed_supersedes_ids`、`delivery_notes_md`）；③ 沉船引理打捞（带完整快照且 `non_blocking=1` 交异会话复验）；④ 多篇组合完备终核与 Stage 3 终核 |
| **`library_chronicler`**<br>（馆内专题综述与终稿官） | 绝对断网 · 零文件写与终端 · 只读全部内藏与胶囊附件 | **正式退出研讨会中场并下架 `publish_living_survey`！** 专司三大纯粹职能：① 生成**纯只读《子题知识导览图》**（客观聚类与空白区地图，**零权限修改任何 `L3` 状态、严禁下路线指令、严禁对 `0–37%` 开放**）；② 日常响应 `37%+` 探索者、伴随或 `gw_chief` 的按需院内专题文献综述（`200–16,000` 字）；③ Stage 3 基于 `CORE` `L3` 胶囊汇编终局五件套 |
| **`conference_chair`**<br>（脉冲研讨会主持人） | 绝对断网 · 零文件读写与终端 · **具免 `node_id` 全馆只读查卷权** | ① 以**极简三卡账本**巡检战局、按需调 `get_library_entry` 亲查争议论文与代码附录；② **机制名实核查**（跨树全景判定实跑内核是否与另一树实质同构）；③ 中段调 `moderate_conference_round` 定向点名涉事末端追辩（`<=3` 轮）；④ 下半场直接签发无字数电报限制的三段式**《研讨会公报》**并过四道 Pre-flight 硬门禁（**`AUTOPILOT` 下物理禁用 `PAUSE_FOR_HUMAN`**） |

---

## 3. 原子知识底座：三层馆藏（`CORE / ADDENDUM / SUPERSEDED`）、`CAPSULE_API.md` 与避坑雷达（`L2`）

### 3.1 源头原子定性的三层馆藏结构（审计留痕，逻辑退场）

投稿时伴随可声明 `parent_entry_id`（附页归属）或 `supersedes_entry_ids`（旧版取代），由 **盲审官在 Stage 2 解盲终判时核实并同事务原子落库**（`entry_tier` 与 `superseded_by_entry_id`）：

| 层级 | 定位与准入 | L0 目录表现 |
| :--- | :--- | :--- |
| **主干层 `CORE`** | 推进认知或性能边界的独立成果（含 `LANDMARK / CORE_RESULT / BASELINE_UPDATE`） | **默认置顶** |
| **附页层 `ADDENDUM`** | 针对已有主干 `L3` 的复现核查、局部参数补充或勘误，通过 `parent_entry_id` 挂在母论文名下 | **默认折叠显示计数，不淹没目录，不发老树免死金牌** |
| **已取代层 `SUPERSEDED`** | 被同路线更完整新 `L3` 严格覆盖的旧版（`superseded_by_entry_id` 非空） | **默认隐藏，L2 溯源仍完整可读** |

**严禁 `library_chronicler` 后台异步改写取代关系**——所有馆藏结构关系必须在盲审 Stage 2 落锤那一刻同事务原子敲定，零并发竞态、零误杀。

### 3.2 `L3` 自包含微型论文胶囊规范（Mini-Paper Capsule）

1. **工作树起草目录（由 `explorer` 在 `52%–70%` 亲笔整理，`<worktree>/papers/<slug>/`）**：
   - `paper.md`（必选，UTF-8，**`<= 60,000` 字 / `256 KB`**）：完整写透问题界定、符号定义、核心定理/构造、精确成立前提与边界、严密证明或算法分析、绑定 `[Obs-###]` 及局限性说明；
   - **`CAPSULE_API.md`（含代码则必选，$\le 500$ 字）**：核心入口、函数签名、输入输出格式与一条可复跑命令——**即插即用积木契约**，L1/L2 直接透出，支撑 `37%+` 与合体树一键挂载即调；
   - `appendix/`（按需，代码与复现脚本）：常见源码与验证脚本，单文件 `<= 256 KB`，目录总计 `<= 2 MB`，最多 `32` 个文件；
   - `supporting/`（按需，实测数据与图表佐证）：`.json / .csv / .tsv / .txt / .md / .png / .svg`，文本总计 `<= 1 MB`，单图 `<= 2 MB`；**原始实验日志区 `supporting/raw_logs/` 与论文核心代码区分离计限**，不再卡死合法多种子实证交付；
   - **堵死空目录裸投**：正式手稿必须指向完整实存的 `papers/<slug>/` 目录；
   - **向后兼容**：旧式未建 `papers/<slug>/` 目录的行内投稿，内核自动生成虚拟 `paper.md` 并兜底收集入口脚本、`tools/` 与受控 `runs/` 文本数据。
2. **入馆不可变胶囊（`$PLUGIN_DATA/workspaces/<ws_hash>/library_capsules/<L3-ID>/`）**：
   - Stage 2 录用瞬间，内核将脱敏后的 `paper.md`、`CAPSULE_API.md`、`appendix/`、`supporting/`、盲审官在 `reviewer_scratch/` 留存的独立复验脚本 `verification/`（可选，`<=64 KB`）及公开审稿附页 `PEER_REVIEW.md`（含 `Evidence Ledger`、`[R, N, S]` 评分与评语）原子冻结入目录，生成含全文件 SHA-256 的 `capsule_manifest.json`；
   - **跨树按需单读、只读挂载与总控透明审阅**：`37%+` 探索者/伴随（及合体树 `gen==1` 初代）、主持人与 Stage 2 盲审官调 `get_library_entry` 可获取附件清单并传 `attachment_rel_path` 单读附录源码；探索者传 `mount_to_worktree=True` 可将整颗胶囊**只读挂载**至 `.greatwall_library/<L3-ID>/` 直接复用（同时自动写入 `MOUNTED_CAPSULE` 边，后续投稿自动并入引用核查集防漏报前提）；`gw_chief` 亦可直接用只读文件工具或 `chief_read` 审阅任意胶囊源码；
   - **正负成果平权入馆**：`POS_THEOREM`（正向定理/主解/算法）、`NEG_COUNTEREXAMPLE`（严格构造反例）、`BARRIER_PROOF`（结构不可能定理/天花板障碍证明）同享 `L3` 地位；后两类自动同步投影至 **`AVOIDANCE_RADAR` 避坑雷达**。

### 3.3 `L2` 实锤证伪与退修链超限归档规则
- 专收两类跨树排雷负资产：
  1. **`REFUTED`**：盲审沙箱反例直接击穿的错误命题，及 `ACCEPT_NARROWED` 剥离出的越界失灵区间（若某树宣称的“路线不可能证明”反被盲审驳回，明确标为 `[未证通的阻碍宣称]`，绝不误标该学派死亡）；
  2. **`UNRESOLVED_OBJECTION`（精确退修链串联与终结）**：首次投稿自动设 `manuscript_lineage_key = review_id`；后续重投若显式填 `revises_review_id`，**或同 `family_id` 下 `manuscript_dir_rel_path` 相同且存在未消费 `CLOSED_REVISE` 单**，内核自动串联继承同一 `manuscript_lineage_key`。当同一退修链累计前 `2` 次均判 `REVISE`、第 `3` 次（无论在 Stage 1 还是 Stage 2）仍未能消解实质逻辑异议判 `REVISE` 时，内核自动将其终结为 `CLOSED_REFUTED` 并归档入 `L2(UNRESOLVED_OBJECTION)`，同时将关联退修任务置为终结，不再挂回本树前沿池。
- 强制保持 `publish_tier = ''`，严禁混入纯代码崩溃（`CANDIDATE_ERROR` 永留本树 `L1`）。

### 3.4 确定性 SQL 三层目录 + 纯只读知识导览 + 按需院内专题综述
- **子题全局状态盘（`get_living_survey` 内部确定性化）**：实时由 SQLite 精确返回——① 子题原始完成判据摘要、`active_spec_revision`、活跃仪器健康态与当前最优基线 `L3`；② 按重要性分层排序的核心 `L3` 目录卡（`MARGINAL_NOTE` 沉底折叠计总数）；③ `AVOIDANCE_RADAR` 避坑雷达；④ 真实活跃的 `OPEN + LOAD_BEARING` 悬赏缺口；⑤ 最近一期**《研讨会公报》公开战局摘要**。零 LLM 主观脑补，杜绝私造伪缺口。
- **L0/L1 分层目录与 1-hop 图谱漫游（`query_library_catalog`）**：默认置顶 `CORE`、折叠 `ADDENDUM`（显示附页计数）、隐藏 `SUPERSEDED`（`include_superseded=False`），支持 `keyword` FTS5 检索、`entry_tier_filter`、`limit/offset` 分页与 `related_to_entry_id` 关系漫游；**底层三层 SQL 目录本身已 100% 实时干净自洽，即便导览图未生成也不影响正确性**。
- **纯只读《子题知识导览图》（零账本修改权）**：当子题活跃主干 `CORE` `L3` 累积较多（如 $\ge 6$ 篇）或研讨会收敛后，异步触发 `library_chronicler` 生成一份**纯只读导览视图**（客观聚类与空白区地图，**零权限修改任何 `L3` 状态、严禁下路线指令、严禁对 `0–37%` 开放**）。
- **院内按需专题文献综述（`request_internal_survey` $\to$ `library_chronicler`）**：响应 `37%+` 探索者、伴随或 `gw_chief` 针对具体科学子问题的检索请求，断网精读相关 `L3` 胶囊与 `L2` 卡片出具 **`200–16,000` 字** 客观对比报告（核验文中全部 `[L3/L2/R/Obs]` 编号实存且至少有效引用 1 条，取消逐段强制正则死锁，严守不代出新点子、不下路线指令纪律）；**Stage 1 专题综述在 0 内藏时合法引用题面与外藏 `[R###]`**。

### 3.5 外藏文献情报局：受控学术引擎 × 多学派正交图谱 × 单卡单源零私货

第五轮实测深层病根有四：① **工具瘸腿**（`web_fetch` 全败、`web_search` 只返残碎 snippet、无任何学术数据库 API）；② **开局敷衍**（`Stage 1` 仅要求“发 1 张 `[R001]` 即放行”，完全漏掉近 15 年主动感知、自适应次模、集员估计等正交前沿流派，从源头加剧路灯效应）；③ **入口闭塞**（仅 `explorer` 可发起查新，伴随与研讨会主席无权查新）；④ **卡片失范**（单卡混塞 10 篇杂文并夹带采编员自编的“本文构造公式”）。`v0.3.4` 四维根治：

1. **配备受控内核级《学术检索与全文提取工具》`query_academic_sources`**：为 `external_surveyor` 专设零本地文件访问的白名单学术引擎，直连 **OpenAlex / arXiv / Crossref / Wikipedia MediaWiki REST API**，并支持按 `arxiv_id` 或 `oa_url` 服务端直接拉取解析 **arXiv HTML / `ar5iv` / TeX 源码 / OA 正文中的定理与公式段落**，彻底摆脱对脆弱通用网页爬虫的依赖；
2. **Stage 1「多学派正交文献图谱」开局**：废除“凑 1 张卡即过关”，要求围绕核心子题系统检索 **基础理论界 + 至少 3 条互不正交的现代技术路线代表作**，为全院开局与后续新树提供真正开阔的学术视野；
3. **单卡单源 & 零私货铁律**：每张 `[R###]` 严格锚定 **1 篇权威文献或 1 个明确经典定理**，只客观提取文献原文定理、前提与算子，**严禁采编员在文献卡内自行捏造“迁移到本题的未验证构造公式”**；支持对高价值卡按需全文深化（`request_literature_survey(deepen_ref_id=...)`）；
4. **向 `lineage_companion`（`37%+`）与 `conference_chair` 开放脱敏查新权**：允许伴随在问诊/交班破局时、主席在筹备 `OPEN_NEW_TREE` 新学派时提交脱敏外部查新单（内核硬拦截包含院内 ID 的泄漏文本），并将回执升级为多卡列表 `fulfilled_request_ids`。

---

## 4. 双区空白沙箱：单一纯粹严审、母本精确 Diff 与硬伤/包装一刀切分离

### 4.1 双区空白沙箱构造与盲审官四项权限闭环
每次评审唤醒全新无状态 `library_verifier`（过 `_require_non_self_review` 异会话防自审锁），现建一次性沙箱 `blind_sandbox_<review_id>/`，审毕即删：

```text
blind_sandbox_<review_id>/
├── submission/                         # 递归 0o444 / 0o555 物理只读！严禁篡改
│   ├── paper.md                        # 脱敏微型论文正文（附总控复审焦点提示 chief_audit_focus_md 如存在）
│   ├── CAPSULE_API.md                  # 胶囊即插即用积木契约（含代码稿件必有）
│   ├── appendix/                       # 脱敏源码、tools/ 与复现脚本（修复无单文件入口漏拷 Bug！）
│   ├── supporting/                     # 脱敏实测数据 runs/ 与图表佐证（raw_logs/ 独立计限）
│   ├── obs_snapshots/<obs_id>/         # 观测瞬间不可变代码快照
│   ├── observations.json               # 脱敏绑定 [Obs-###] 客观收据
│   ├── cited_premises_blind.json       # 【补齐 1】declared_citations + 已挂载胶囊条目的脱敏陈述与精确成立域！
│   ├── instruments_readonly/           # 【补齐 2】本题活跃公开仪器只读副本 + usage_manual_md 使用手册（物理隔离隐藏校准集）！
│   ├── parent_snapshot/ + parent_diff.md  # 【v0.3.4 新增】母本已审快照与精确文件级 Diff 清单（仅声明 parent_entry_id / revises_review_id / supersedes_entry_ids 时挂载）
│   ├── composite_capsules/<L3-ID>/     # (仅 COMPOSITE_FULL_GOAL) 挂载全部子篇完整不可变胶囊！
│   └── public_inputs/                  # 按手稿 spec_revision 冻结的公开题面与数据
└── reviewer_scratch/                   # 【补齐 3】受限可写区 (0o755 + 开放路径锁死 write 与断网 shell)！
```
- **【补齐 4】宿主强绑定 `review_id` 下的 Stage 2 深度查重权**：宿主在转发盲审官的 `get_library_entry` 调用时，**强制注入并覆写当前会话绑定的 `review_id`**（严防盲审官手填旧结案单号越权）；在 Stage 1 未锁盘前服务端硬拒访问，一旦 `stage1_locked_at IS NOT NULL` 进入 Stage 2 即放行只读全馆原文与代码附录，支撑硬核查重。

### 4.2 单一纯粹两阶段三维同行评审、阳光救济与组合终核防误毙

**保持全院唯一纯粹的双阶段盲审标准，靠「沙箱自动挂载母本与精确 Diff」自然提速**——凡声明 `parent_entry_id`（附页）、`revises_review_id`（退修）或 `supersedes_entry_ids`（升版）的稿件，内核在构建只读沙箱 `submission/` 时自动挂载母本已审快照与精确文件级 Diff 清单；验真底线一分不降，但盲审官一眼锁定增量差异、无需从零重读重跑未改动的母本证明，自然省回大半算力。**绝不设立标准更低的“附页快核轻审双轨制”**（必被伪装成 `ADDENDUM` 钻空子逃避红队严审，且双套状态机使评审复杂度翻倍）。

- **Stage 1（纯盲态真伪红队实测）**：核查 `cited_premises_blind.json` 是否偷换或遗漏被引前置定理前提，利用 `instruments_readonly/` 与 `reviewer_scratch/` 原样复跑代码并编写极端边界/反例脚本排查 7 类陷阱。落盘即由 `trg_reviews_lock_stage1` 永久焊死 `Evidence Ledger` 与 `rigor_score`（局部严密判 `PARTIAL_PASS` 推进 Stage 2 `ACCEPT_NARROWED` 同事务收编局部 `L3` + 越界失灵入 `L2`）。**纯文字包装小节严禁判 `REVISE`**，一律留到 Stage 2 记入 `delivery_notes_md`。
- **Stage 2（全馆锚点解盲与无矛盾同行定档 + 源头原子三层定性）**：
  - **内核只焊死 4 条学术诚实红线**：① Stage 1 锁盘不可逆；② `ACCEPT_NARROWED` 与 `is_equivalent_reduction=true` 禁标 `FULL_GOAL`；③ 旧口径 `rev_spec < active_spec_rev` 禁标 `FULL_GOAL`；④ `Significance <= 4` 由内核兜底归入 `MARGINAL_NOTE`。
  - **废除三类违背通用框架的机械硬编码**：废除一刀切 `≥5%` 标量门槛、废除 `novelty<=3` 强改查重退稿、废除 `20%` 正则抠字，由盲审官解盲翻卷后显式裁决 `REJECT_DUPLICATE` 与三档 `publish_tier`（`BASELINE_UPDATE` / `VERIFIED_INCREMENTAL` / `MARGINAL_NOTE`）。
  - **科学实质硬伤与文档包装瑕疵一刀切物理分离**：**唯有命题错误、推导/实验证据断裂、代码不可复现或刷分作弊才允许判 `REVISE / REFUTED` 或写入 `LOAD_BEARING gap`**；凡属摘要措辞、声明补注、表格排版、日志命名等**非科学实质瑕疵，一律随录用记入非阻塞字段 `delivery_notes_md`**（留待 Stage 3 终稿汇总统一润色），**物理终结因文书小节引发的二审三审循环与子题误锁**。
  - **源头原子三层定性**：同事务写入 `entry_tier = CORE / ADDENDUM`、`parent_entry_id` 与 `confirmed_supersedes_ids`（旧版自动转 `SUPERSEDED` 退居二线，L2 溯源仍完整可读）。
  - **保护开放发现 vs. 四重隔离反路灯**：高 `Significance` 保护揭示深层机理、自发对称破缺与整类方法天花板阻碍证明；将零测度退化修补、无机理微调与重复闭合否定证明打入 **`MARGINAL_NOTE`**——**① 不刷子题基线；② 不计实质波次进展（不阻塞饱和收敛！）；③ 禁生或核销悬赏缺口；④ 连续 `>=2` 篇点亮 `STREETLIGHT_WARNING` 警报直通 `gw_chief` 与研讨会！**
- **沉船打捞、组合终核防误毙与总控阳光救济**：
  - `propose_salvaged_lemma` 强制继承源节点 `retained_snapshot_abs_path` 且置 `non_blocking = 1`，交异会话盲审复验入 `L3`；
  - **组合终核（`COMPOSITE_FULL_GOAL`）关键修复**：若拼接处尚缺胶水小引理而判 `REVISE`，记为 `CLOSED_REVISE` 并将所缺胶水命题写入支持可空节点的 **`open_lemma_gaps(LOAD_BEARING, blocked_node_id=NULL, origin_review_id=review_id)`**，严禁误入 `L2`；
  - **阳光救济（`gw_chief`）**：若人类发现单次盲审误杀好稿或遗漏死节点妙招，可通过 `chief_operate(operation="review_remedy")` 发起换新盲审会话的独立复审（附 `chief_audit_focus_md`）或点名节点启动沉船打捞，全程不破盲审触发器铁律。

---

## 5. 脉冲跨树研讨会与三段式《研讨会公报（Wave Conference Communiqué）》

### 5.1 参会资格与开会期间的并发账本稳定规则

当子题 `completed_nodes_since_last_conference >= max(2, 当前活跃总铲子数 * 2)`（或人类/`gw_chief` 强召、或空树子题冷启动）时原子建会：
1. **本子题暂停新派发保账本稳定**：研讨会处于活跃态（`ASSEMBLING` 至 `COMPLETED` 前）期间，**该子题暂停派发新 `SPAWN_PAIR`**（在途慢铲子与异步盲审照常运行），确保主持人提交公报时的槽位账本与开会快照严格一致。
2. **各活跃树最前线已封存末端全量出席**：
   - **本波新封存最前线末端**：`briefing_sealed_at > 上次已完成研讨会时间`、`is_pruned = 0` 且下方无更新已封存子节点；
   - **在途慢铲子兜底代表**：绝不打断正在跑的慢铲子，若其存在紧邻已封存父节点（且未被剪除）则由该父节点伴随代表出席；若某新建树连第 1 代都尚未封存，在《各树波次演进轨迹》卡中如实列为 **“初代在研（保护期）”** 免派代表发言；
   - **剔除陈年死枝**：前几波早已停挖或已被剪除的老叶子一律不入席。

### 5.2 研讨会推进状态机（去中场综述 + 去中心化看板 + 主持人查卷动态追辩）

```mermaid
stateDiagram-v2
    [*] --> ASSEMBLING: 纯代码生成极简三卡账本（各树波次演进轨迹 / 未兑现高潜种子池 / 结题成熟度摘要）+ 槽位账本（含 PI 注入议题）
    ASSEMBLING --> ROUND_1_OPEN_POSTS: 参会末端 >= 2
    ASSEMBLING --> ADJUDICATING: 参会末端 < 2（单末端对账或空子题冷启动开拓首批正交树）

    ROUND_1_OPEN_POSTS --> ROUND_2_PEER_REPLIES: 本次会议跨树查卷门禁通过 -> 序贯自由挂帖 (#1..#N, <=6000字)
    ROUND_2_PEER_REPLIES --> CHAIR_MODERATION: 全员自由点对点跟帖互评 (reply_to_post_nos)

    CHAIR_MODERATION --> FOLLOWUP_DEBATE: 主持人查卷巡检 -> moderate_conference_round(CONTINUE_DEBATE, 点名 1-3 名涉事末端, <=3 轮)
    FOLLOWUP_DEBATE --> CHAIR_MODERATION: 被点名末端答辩完毕（SQLite 完整持久化，崩溃重启零丢失续跑）

    CHAIR_MODERATION --> ADJUDICATING: 焦点辩透（或满 3 轮上限）-> moderate_conference_round(CONVERGE_TO_COMMUNIQUE)
    ADJUDICATING --> COMPLETED: 签发《研讨会公报》+ 过 Pre-flight 四门禁（AUTOPILOT 直接三阶段落地；物理禁用 PAUSE_FOR_HUMAN）
    ADJUDICATING --> PENDING_HUMAN_APPROVAL: 签发《研讨会公报》+ 过 Pre-flight 四门禁（WAVE_CONFIRM 生成 Executive Diff 卡片待人类确认或带补丁批复）
    PENDING_HUMAN_APPROVAL --> COMPLETED: 人类直接批准或经 gw_chief 带 overrides 微调放行 -> 三阶段无损拓扑落地
```

### 5.3 《研讨会公报》极简三卡、机制名实核查、Pull 驱动融合与四道 Pre-flight 硬门禁

主持人在 `ADJUDICATING` 调用 `submit_conference_verdict` 签发无字数电报限制的三段式 **《第 $W$ 波次研讨会公报》**（公开正文 `communique_public_md` + 树委任状 `tree_mandates` & 末端点名排雷 `node_takeaways` + 宏观动作 `actions`）：

1. **账本化繁为简为「三张纯客观事实卡」（用相对比较自然反路灯，零人造打分公式）**：
   - **卡片 1 ·《各树波次演进轨迹》**：每棵树消耗代次 vs 新增主干 `CORE` 数 vs 新增附页 `ADDENDUM` 数 + 声明签名 vs 最新实跑摘要（谁在推边界、谁在原地刷附页、哪两棵树实跑同构，一目了然）；
   - **卡片 2 ·《未兑现高潜种子池》**：直接提取本波各树 `52%` 夜科学 **`UNTESTED` 赌注** 与未涉足外藏 `[R###]`，强制主席审视“是否值得休耕低边际老树，用机动槽开新树或跨树合体”；
   - **卡片 3 ·《结题成熟度摘要》**：平时折叠底层包装细节（`delivery_notes_md`），仅在候选 `CONVERGE_SUBPROBLEM` 收口时展开逐项核查，彻底把探索期研讨会从“教务处对账”解放回“科学战略圆桌”。
2. **抓手一：第一顺位强制「四通道子题收敛对账」**：置顶逐项核对 `Parse 0` 原始完成判据——① **单篇已通关**（快闸门自动直通）；② **多篇拼图已凑齐**（`CONVERGE_SUBPROBLEM(mode="CONVERGE_FULL_COMPOSITE", composite_entry_ids=[...])` 送组合终核）；③ **边际收益饱和止盈**（硬账本排除 `MARGINAL_NOTE` 统计连续 2 波零核心增量点亮 `SATURATION_CANDIDATE`，越过最短投入窗后签发 `CONVERGE_SATURATED` 解锁下一题）；④ **波次上限兜底（`max_waves`）**。
3. **抓手二：机制名实核查归位研讨会 + 正交开拓 + Pull 驱动跨树融合**：
   - **机制签名一致性核查正式归属研讨会**（绝不塞给 `37%` 问诊或盲审）：树内允许自由变异、盲审只问真伪；主席基于跨树全景执行**机制名实核查**——若某树实跑内核已与另一树实质同构，直接将其置为休耕 `SET_TREE_SLOTS(0)` 或归档并轨，腾出真实正交槽位；
   - **正交开拓（`OPEN_NEW_TREE`）双源点火**：以全院 `52%` 夜科学留下的 **`UNTESTED` 重大范式赌注池** 与 **外藏 `[R###]` 未探索方法族** 为核心弹药库；空白工作树起步，`orthogonal_contrast` 须锚定数学表示、决策变量或核心假设层的本质正交性；严禁开换皮变体树或改名复活 `ARCHIVED` 死树；写入 `protection_waves_left = 1`；
   - **Pull 驱动跨树融合（`SPAWN_SYNTHESIS`：主目录洁净 + 双亲全遗产按需 Pull，绝不一刀切删减）**：当两树能力互补时触发，直接使用子题机动席位或将低增益老树休耕（`k_i=0`）腾槽，享 `protection_waves_left = 1`；
     - **不硬塞根目录**：新树可写根目录保持干净（不把任一父树的旧主脚本铺满根目录绑架思路，也不塞爆开局 `<system-reminder>`）；
     - **不删减未入胶囊资产**：双亲供体节点（`primary_node_id`, `secondary_node_id`）的**完整快照文件树、已验胶囊与谱系历史 100% 原样保留**于 `.greatwall_donors/<donor_id>/`！开局仅注入轻量 L0 索引 `.greatwall_donors/DONOR_INDEX.md`，伴随与探索者在 `TIER_2_SYN` 下：① 特许通过 `read_lineage_graph` 只读 Pull 双亲祖先推导链与结构性禁区；② 按需读取/提取尚未打入胶囊的实用底座模块，或挂载双亲 `L3` 胶囊（`CAPSULE_API.md`），真正用有状态 Pull 实现精准嫁接；
     - **明确嫁接契约**：`synthesis_goal_md` 须指明主供体模块、次供体模块及拟弥合的接口缝隙。
4. **抓手三：反路灯定点剪枝、动态重分铲子、判别器直测与受控整树打捞**：
   - **`PRUNE_BRANCH_TIP`**：置 `is_pruned = 1` 封死路灯废枝并取消无效悬赏；**若该枝下方恰有在途慢铲子，对其下发温和 `DRAIN_AND_STOP_NODE` 封存留档并标剪除，不再衍生后代**；
   - **`SET_TREE_SLOTS`**：动态增减各树并发铲子配额 $k_i$；**置 `slot_quota = 0` 即进入可逆休耕态**（保留全部历史资产、`L3` 免死资格与前沿池，随时可调回 $\ge 1$），**且任何 `L3` 与保护期均不拦截此动作**；若新配额小于该树当前在途铲子数，超出部分不强杀，自动转入诚实 `DRAIN_AFTER_HANDOFF`（跑完当前代 `70%` 封存后停派）；
   - **`ARCHIVE_FAMILY`**：不可逆配额清零归档（在途铲子温和 `DRAIN_AFTER_HANDOFF`）；**保护期 `protection_waves_left > 0` 与“开会后新产出主干 `CORE` `L3`”才拦截此动作，`ADDENDUM` 附页不享免死金牌**；开启 `salvage_audit=True` 且未显式指定 `salvage_node_ids` 时，内核自动选取该树未剪枝末端中有实证记录且未入 `L3` 的最近最多 `2` 个代表节点入队异步打捞；
   - **`DISCRIMINATOR`**：显式点名 `target_node_ids` 交工造司锻造判别仪器；工造司注册校准后直接对目标节点**冻结快照**直测，回执经 `discriminator_eval_report_json` 直达下波研讨会账本（零伪探索节点、零谱系污染）。
5. **四道 Pre-flight 数据库干跑硬门禁 + 人类带补丁批复闭环**：
   - 提交瞬间干跑校验：**① 总铲子守恒 $\sum_{\text{ACTIVE}} k_i \le M$**；**② 保护期与防误杀核验（仅拦 `ARCHIVE_FAMILY`）**；**③ 真跨树合体与正交签名 `<=200` 字核验**；**④ 收敛排他硬锁**；
   - **`AUTOPILOT` 档位（系统默认）下物理禁用 `PAUSE_FOR_HUMAN` 动作**（提交即 Fail-Closed 拦截），主席必须给出确定性调度裁决，任何口径疑问与留意事项统一写入 `human_review_notes_md` 留存面板与 `gw_chief` 收件箱；
   - 在 `WAVE_CONFIRM` 模式下生成带 `Executive Diff` 的审批卡，支持人类一键通过，或直接在 `gw_chief` 口述微调意见由 `approve_wave_verdict(overrides=...)` 重过四道门禁后即时生效。

---

## 6. Stage 3 终局交付：胶囊全量直通与外部不可变冻结一步终核

全部必答子题达标或饱和结案（或人类批准部分交付）且在途铲子清零后，断网 `library_chronicler` 仅基于有效 `CORE` `L3_VERIFIED` 导出五件套终稿（**统一消化 `delivery_notes_md` 非阻塞润色备注**），并将全部入选 `L3` 的不可变胶囊完整汇入 **`reproduction_suite/verified_capsules/<L3-ID>/`** 锁定至工作区外不可变冻结目录；独立盲审官 `library_verifier` 在双区沙箱实跑复现套件、严查无过度声称，单写者短事务实时重算冻结目录 SHA-256 一致即一步签发 `CLOSED_VERIFIED`。
