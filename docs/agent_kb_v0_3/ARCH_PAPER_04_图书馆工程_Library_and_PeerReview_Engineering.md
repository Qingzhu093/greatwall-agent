# GreatWall Agent 图书馆与评审工程架构说明（Library & Peer-Review Engineering）

> **适用版本**：GreatWall Agent `v0.3.3`  
> **文档定位**：本文从零前提视角完整拆解 GreatWall Agent 的**图书馆与评审工程（Library & Peer-Review Engineering）**。本子系统是跨学派树知识沉淀、科学质量同行评议与宏观森林治理的总枢纽，统一管辖四大模块：**① 外藏 `[R###]` 与内藏 `L3` 微型论文胶囊 / `L2` 避坑雷达**；**② 确定性 SQL 馆藏状态盘 + 按需院内专题文献综述**；**③ 双区空白沙箱中的通用型两阶段三维同行盲审与沉船打捞**；**④ 活跃前沿末端全量参会的脉冲研讨会与三段式《研讨会公报（Wave Conference Communiqué）》（统筹四通道强制收敛、开拓正交新树、反路灯定点剪枝、动态铲子调配与 `gw_chief` 带补丁协同批复）**。

---

## 1. 图书馆与评审工程要根治哪六个真实病灶？

1. **首题（Q1）永远无法收敛的顽疾**：旧版缺乏对 `Parse 0` 原始完成判据的逐项硬对账，综述官与参会代表不断把文末延伸设想当成“未解缺口”无限推移终点线；复杂题急需的多篇拼图组合终核（`COMPOSITE_FULL_GOAL`）既未挂载子篇代码附录，又存在一旦被判 `REVISE` 就直接掉入 `CLOSED_REFUTED` 污染 `L2`（或撞死 `open_lemma_gaps.blocked_node_id` 非空外键）的严重漏洞；同时边角修补不断清零停滞计数器，骗过了饱和止盈机制。
2. **“活态四栏大综述（Living Survey）”引发的群体趋同与二传失真**：单人撰写的常驻主观四栏总览既诱导全院探索者在 `37%` 后视角趋同，又在研讨会中场（`SURVEY_REFRESHING`）充当多余二传手拖慢节奏。
3. **`L3` 论文“有皮无肉”与盲审沙箱残缺**：旧版论文挤在交班框里无独立代码附录与佐证数据包；盲审沙箱存在漏拷 `tools/`、丢弃 `runs/`、全只读无处写反例脚本等缺陷，且缺乏核查“被引用前置定理是否被偷换前提”、原样复跑公开仪器及 Stage 2 锁盘后按 `review_id` 安全查重原文的手段。
4. **盲审硬编码规则与通用非标量框架自相矛盾**：在代码中写死一刀切“`≥5%` 标量提升”“`novelty<=3` 强制改判重复退稿”“正则抠 `20%` 精简”，与纯定理证明、构造反例、Pareto 仿真和开放机理发现直接冲突。
5. **路灯效应吞噬算力**：模型本能沉溺于零测度退化修补、无机制微调或为已死路线刷格式证明，若不在评审分层与研讨会剪枝两端同时阻断，全院算力将空耗在路灯下。
6. **研讨会短促死板、主持人无查卷权、并发竞态与电报式字数桎梏**：背对背盲投两轮即散会，主持人看不见争议论文与附录代码、无法点名追辩；公报与发言被过死字数硬截断逼成干瘪电报；开会期间快铲子乱领新活导致槽位账本漂移，人类审批公报也缺乏微调覆写通道。

---

## 2. 图书馆四角色物理分权编制（全部无状态按需拉起，零僵尸工具）

| 角色名 | 网络 / 文件 / 终端物理边界 | `v0.3.3` 核心职责与权限边界 |
| :--- | :--- | :--- |
| **`external_surveyor`**<br>（对外文献检索员） | **全院唯一可联网**（透传代理、自动改写 arXiv `/html/`）· 物理禁读任何院内文件与表 | 响应脱敏外网查新请求，产出标注 `read_depth` 的外藏参考卡 `[R###]`；查无可靠来源如实报 `UNAVAILABLE_REPORT` |
| **`library_verifier`**<br>（独立空白沙箱盲审官） | 绝对断网 · 双区空白沙箱（`submission/` 只读 + **`reviewer_scratch/` 受限 `write`** + 断网终端） | ① 通用型两阶段三维同行盲审（Stage 1 附脱敏引用前提与只读公开仪器盲测锁 `Rigor`；**Stage 2 经宿主绑定 `review_id` 强验 `stage1_locked_at IS NOT NULL` 后解锁只读 `get_library_entry` 深度查重**）；② 沉船引理打捞（带完整快照且 `non_blocking=1` 交异会话复验）；③ 多篇组合完备终核与 Stage 3 终核 |
| **`library_chronicler`**<br>（馆内专题综述与终稿官） | 绝对断网 · 零文件写与终端 · 只读全部内藏与胶囊附件 | **正式退出研讨会中场并下架 `publish_living_survey`！** 专司两大纯粹职能：① 日常响应 `37%+` 探索者、伴随或 `gw_chief` 的按需院内专题文献综述（`200–16,000` 字）；② Stage 3 基于确证 `L3` 胶囊汇编终局五件套 |
| **`conference_chair`**<br>（脉冲研讨会主持人） | 绝对断网 · 零文件读写与终端 · **具免 `node_id` 全馆只读查卷权** | ① 巡检共享看板并按需调 `get_library_entry` 亲查争议论文与代码附录；② 中段调 `moderate_conference_round` 定向点名涉事末端追辩（`<=3` 轮，下架旧 `record_conference_minutes`）；③ 下半场直接签发无字数电报限制的三段式**《研讨会公报》**并过四道 Pre-flight 硬门禁 |

---

## 3. 原子知识底座：微型论文胶囊（`L3`）、避坑雷达（`L2`）与确定性状态盘

### 3.1 `L3` 自包含微型论文胶囊规范（Mini-Paper Capsule）

1. **工作树起草目录（由 `explorer` 在 `52%–70%` 亲笔整理，`<worktree>/papers/<slug>/`）**：
   - `paper.md`（必选，UTF-8，**`<= 60,000` 字 / `256 KB`**）：完整写透问题界定、符号定义、核心定理/构造、精确成立前提与边界、严密证明或算法分析、绑定 `[Obs-###]` 及局限性说明；
   - `appendix/`（按需，代码与复现脚本）：常见源码与验证脚本，单文件 `<= 256 KB`，目录总计 `<= 2 MB`，最多 `32` 个文件；
   - `supporting/`（按需，实测数据与图表佐证）：`.json / .csv / .tsv / .txt / .md / .png / .svg`，文本总计 `<= 1 MB`，单图 `<= 2 MB`，最多 `24` 个文件；
   - **向后兼容**：旧式未建 `papers/<slug>/` 目录的行内投稿，内核自动生成虚拟 `paper.md` 并兜底收集入口脚本、`tools/` 与受控 `runs/` 文本数据。
2. **入馆不可变胶囊（`$PLUGIN_DATA/workspaces/<ws_hash>/library_capsules/<L3-ID>/`）**：
   - Stage 2 录用瞬间，内核将脱敏后的 `paper.md`、`appendix/`、`supporting/`、盲审官在 `reviewer_scratch/` 留存的独立复验脚本 `verification/`（可选，`<=64 KB`）及公开审稿附页 `PEER_REVIEW.md`（含 `Evidence Ledger`、`[R, N, S]` 评分与评语）原子冻结入目录，生成含全文件 SHA-256 的 `capsule_manifest.json`；
   - **跨树按需单读、只读挂载与总控透明审阅**：`37%+` 探索者/伴随（及合体树 `gen==1` 初代）、主持人与 Stage 2 盲审官调 `get_library_entry` 可获取附件清单并传 `attachment_rel_path` 单读附录源码；探索者传 `mount_to_worktree=True` 可将整颗胶囊**只读挂载**至 `.greatwall_library/<L3-ID>/` 直接复用（同时自动写入 `MOUNTED_CAPSULE` 边，后续投稿自动并入引用核查集防漏报前提）；`gw_chief` 亦可直接用只读文件工具或 `chief_read` 审阅任意胶囊源码；
   - **正负成果平权入馆**：`POS_THEOREM`（正向定理/主解/算法）、`NEG_COUNTEREXAMPLE`（严格构造反例）、`BARRIER_PROOF`（结构不可能定理/天花板障碍证明）同享 `L3` 地位；后两类自动同步投影至 **`AVOIDANCE_RADAR` 避坑雷达**。

### 3.2 `L2` 实锤证伪与退修链超限归档规则
- 专收两类跨树排雷负资产：
  1. **`REFUTED`**：盲审沙箱反例直接击穿的错误命题，及 `ACCEPT_NARROWED` 剥离出的越界失灵区间（若某树宣称的“路线不可能证明”反被盲审驳回，明确标为 `[未证通的阻碍宣称]`，绝不误标该学派死亡）；
  2. **`UNRESOLVED_OBJECTION`（精确退修链串联与终结）**：首次投稿自动设 `manuscript_lineage_key = review_id`；后续重投若显式填 `revises_review_id`，**或同 `family_id` 下 `manuscript_dir_rel_path` 相同且存在未消费 `CLOSED_REVISE` 单**，内核自动串联继承同一 `manuscript_lineage_key`。当同一退修链累计前 `2` 次均判 `REVISE`、第 `3` 次（无论在 Stage 1 还是 Stage 2）仍未能消解实质逻辑异议判 `REVISE` 时，内核自动将其终结为 `CLOSED_REFUTED` 并归档入 `L2(UNRESOLVED_OBJECTION)`，同时将关联退修任务置为终结，不再挂回本树前沿池。
- 强制保持 `publish_tier = ''`，严禁混入纯代码崩溃（`CANDIDATE_ERROR` 永留本树 `L1`）。

### 3.3 确定性 SQL 状态盘 + 按需院内专题综述
- **子题全局状态盘（`get_living_survey` 内部确定性化）**：实时由 SQLite 精确返回——① 子题原始完成判据摘要、`active_spec_revision`、活跃仪器健康态与当前最优基线 `L3`；② 按重要性分层排序的核心 `L3` 目录卡（`MARGINAL_NOTE` 沉底折叠计总数）；③ `AVOIDANCE_RADAR` 避坑雷达；④ 真实活跃的 `OPEN + LOAD_BEARING` 悬赏缺口；⑤ 最近一期**《研讨会公报》公开战局摘要**。零 LLM 主观脑补，杜绝私造伪缺口。
- **院内按需专题文献综述（`request_internal_survey` $\to$ `library_chronicler`）**：响应 `37%+` 探索者、伴随或 `gw_chief` 针对具体科学子问题的检索请求，断网精读相关 `L3` 胶囊与 `L2` 卡片出具 **`200–16,000` 字** 客观对比报告（核验文中全部 `[L3/L2/R/Obs]` 编号实存且至少有效引用 1 条，取消逐段强制正则死锁，严守不代出新点子、不下路线指令纪律）。

---

## 4. 双区空白沙箱：盲审官四项权限补齐与通用型两阶段三维盲审

### 4.1 双区空白沙箱构造与盲审官四项权限闭环
每次评审唤醒全新无状态 `library_verifier`（过 `_require_non_self_review` 异会话防自审锁），现建一次性沙箱 `blind_sandbox_<review_id>/`，审毕即删：

```text
blind_sandbox_<review_id>/
├── submission/                         # 递归 0o444 / 0o555 物理只读！严禁篡改
│   ├── paper.md                        # 脱敏微型论文正文（附总控复审焦点提示 chief_audit_focus_md 如存在）
│   ├── appendix/                       # 脱敏源码、tools/ 与复现脚本（修复无单文件入口漏拷 Bug！）
│   ├── supporting/                     # 脱敏实测数据 runs/ 与图表佐证
│   ├── obs_snapshots/<obs_id>/         # 观测瞬间不可变代码快照
│   ├── observations.json               # 脱敏绑定 [Obs-###] 客观收据
│   ├── cited_premises_blind.json       # 【补齐 1】declared_citations + 已挂载胶囊条目的脱敏陈述与精确成立域！
│   ├── instruments_readonly/           # 【补齐 2】本题活跃公开仪器只读副本（物理隔离隐藏校准集）！
│   ├── composite_capsules/<L3-ID>/     # (仅 COMPOSITE_FULL_GOAL) 挂载全部子篇完整不可变胶囊！
│   └── public_inputs/                  # 按手稿 spec_revision 冻结的公开题面与数据
└── reviewer_scratch/                   # 【补齐 3】受限可写区 (0o755 + 开放路径锁死 write 与断网 shell)！
```
- **【补齐 4】宿主强绑定 `review_id` 下的 Stage 2 深度查重权**：宿主在转发盲审官的 `get_library_entry` 调用时，**强制注入并覆写当前会话绑定的 `review_id`**（严防盲审官手填旧结案单号越权）；在 Stage 1 未锁盘前服务端硬拒访问，一旦 `stage1_locked_at IS NOT NULL` 进入 Stage 2 即放行只读全馆原文与代码附录，支撑硬核查重。

### 4.2 通用型两阶段三维同行评审、阳光救济与组合终核防误毙

- **Stage 1（纯盲态真伪红队实测）**：核查 `cited_premises_blind.json` 是否偷换或遗漏被引前置定理前提，利用 `instruments_readonly/` 与 `reviewer_scratch/` 原样复跑代码并编写极端边界/反例脚本排查 7 类陷阱。落盘即由 `trg_reviews_lock_stage1` 永久焊死 `Evidence Ledger` 与 `rigor_score`（局部严密判 `PARTIAL_PASS` 推进 Stage 2 `ACCEPT_NARROWED` 同事务收编局部 `L3` + 越界失灵入 `L2`）。
- **Stage 2（全馆锚点解盲与无矛盾同行定档）**：
  - **内核只焊死 4 条学术诚实红线**：① Stage 1 锁盘不可逆；② `ACCEPT_NARROWED` 与 `is_equivalent_reduction=true` 禁标 `FULL_GOAL`；③ 旧口径 `rev_spec < active_spec_rev` 禁标 `FULL_GOAL`；④ `Significance <= 4` 由内核兜底归入 `MARGINAL_NOTE`。
  - **废除三类违背通用框架的机械硬编码**：废除一刀切 `≥5%` 标量门槛、废除 `novelty<=3` 强改查重退稿、废除 `20%` 正则抠字，由盲审官解盲翻卷后显式裁决 `REJECT_DUPLICATE` 与三档 `publish_tier`（`BASELINE_UPDATE` / `VERIFIED_INCREMENTAL` / `MARGINAL_NOTE`）。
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
   - **在途慢铲子兜底代表**：绝不打断正在跑的慢铲子，若其存在紧邻已封存父节点（且未被剪除）则由该父节点伴随代表出席；若某新建树连第 1 代都尚未封存，在《方法树全景矩阵》中如实列为 **“初代在研（保护期）”** 免派代表发言；
   - **剔除陈年死枝**：前几波早已停挖或已被剪除的老叶子一律不入席。

### 5.2 研讨会推进状态机（去中场综述 + 去中心化看板 + 主持人查卷动态追辩）

```mermaid
stateDiagram-v2
    [*] --> ASSEMBLING: 纯代码生成《子题原始完成判据对照卡》+《方法树全景矩阵与槽位账本》+《实质增量与饱和信号灯》(含 PI 注入议题)
    ASSEMBLING --> ROUND_1_OPEN_POSTS: 参会末端 >= 2
    ASSEMBLING --> ADJUDICATING: 参会末端 < 2（单末端对账或空子题冷启动开拓首批正交树）

    ROUND_1_OPEN_POSTS --> ROUND_2_PEER_REPLIES: 本次会议跨树查卷门禁通过 -> 序贯自由挂帖 (#1..#N, <=6000字)
    ROUND_2_PEER_REPLIES --> CHAIR_MODERATION: 全员自由点对点跟帖互评 (reply_to_post_nos)

    CHAIR_MODERATION --> FOLLOWUP_DEBATE: 主持人查卷巡检 -> moderate_conference_round(CONTINUE_DEBATE, 点名 1-3 名涉事末端, <=3 轮)
    FOLLOWUP_DEBATE --> CHAIR_MODERATION: 被点名末端答辩完毕（SQLite 完整持久化，崩溃重启零丢失续跑）

    CHAIR_MODERATION --> ADJUDICATING: 焦点辩透（或满 3 轮上限）-> moderate_conference_round(CONVERGE_TO_COMMUNIQUE)
    ADJUDICATING --> PENDING_HUMAN_APPROVAL: 签发《研讨会公报》+ 过 Pre-flight 四门禁（生成 Executive Diff 卡片待人类确认或带补丁批复）
    ADJUDICATING --> COMPLETED: 签发《研讨会公报》+ 过 Pre-flight 四门禁（AUTOPILOT 三阶段落地）
    PENDING_HUMAN_APPROVAL --> COMPLETED: 人类直接批准或经 gw_chief 带 overrides 微调放行 -> 三阶段无损拓扑落地
```

### 5.3 《研讨会公报》三大战略抓手、在途收尾语义与四道 Pre-flight 硬门禁

主持人在 `ADJUDICATING` 调用 `submit_conference_verdict` 签发无字数电报限制的三段式 **《第 $W$ 波次研讨会公报》**（公开正文 `communique_public_md` + 树委任状 `tree_mandates` & 末端点名排雷 `node_takeaways` + 宏观动作 `actions`）：

1. **抓手一：第一顺位强制「四通道子题收敛对账」**：置顶逐项核对 `Parse 0` 原始完成判据——① **单篇已通关**（快闸门自动直通）；② **多篇拼图已凑齐**（`CONVERGE_SUBPROBLEM(mode="CONVERGE_FULL_COMPOSITE", composite_entry_ids=[...])` 送组合终核）；③ **边际收益饱和止盈**（硬账本排除 `MARGINAL_NOTE` 统计连续 2 波零核心增量点亮 `SATURATION_CANDIDATE`，越过最短投入窗后签发 `CONVERGE_SATURATED` 解锁下一题）；④ **波次上限兜底（`max_waves`）**。
2. **抓手二：正交新树开拓（`OPEN_NEW_TREE`）与跨树双末端合体（`SPAWN_SYNTHESIS`）**：当现有树撞上共性理论天花板、发现互斥反常机制或新子题冷启动时开辟正交新树，严禁开换皮变体树或改名复活 `ARCHIVED` 死树；新树与合体树享有 `1` 个波次保护期。
3. **抓手三：反路灯定点剪枝、动态重分铲子与受控整树打捞**：
   - **`PRUNE_BRANCH_TIP`**：置 `is_pruned = 1` 封死路灯废枝并取消无效悬赏；**若该枝下方恰有在途慢铲子，对其下发温和 `DRAIN_AND_STOP_NODE` 封存留档并标剪除，不再衍生后代**；
   - **`SET_TREE_SLOTS`**：动态增减各树并发铲子配额 $k_i$；**若新配额小于该树当前在途铲子数，超出部分不强杀，自动转入诚实 `DRAINING`（跑完当前代 `70%` 封存后停派）**；
   - **`ARCHIVE_FAMILY`**：配额清零归档（在途铲子温和 `DRAINING`）；开启 `salvage_audit=True` 且未显式指定 `salvage_node_ids` 时，**内核自动选取该树未剪枝末端中有实证记录且未入 `L3` 的最近最多 `2` 个代表节点**入队异步打捞，兼顾精华回收与算力可控。
4. **四道 Pre-flight 数据库干跑硬门禁 + 人类带补丁批复闭环**：
   - 提交瞬间干跑校验：**① 总铲子守恒 $\sum k_i \le M$**；**② 保护期与防误杀核验**；**③ 真跨树合体与正交签名 `<=200` 字核验**；**④ 收敛排他硬锁**；
   - 在 `WAVE_CONFIRM` 模式下生成带 `Executive Diff` 的审批卡，支持人类一键通过，或直接在 `gw_chief` 口述微调意见由 `approve_wave_verdict(overrides=...)` 重过四道门禁后即时生效。

---

## 6. Stage 3 终局交付：胶囊全量直通与外部不可变冻结一步终核

全部必答子题达标或饱和结案（或人类批准部分交付）且在途铲子清零后，断网 `library_chronicler` 仅基于有效 `L3_VERIFIED` 导出五件套终稿，并将全部入选 `L3` 的不可变胶囊完整汇入 **`reproduction_suite/verified_capsules/<L3-ID>/`** 锁定至工作区外不可变冻结目录；独立盲审官 `library_verifier` 在双区沙箱实跑复现套件、严查无过度声称，单写者短事务实时重算冻结目录 SHA-256 一致即一步签发 `CLOSED_VERIFIED`。
