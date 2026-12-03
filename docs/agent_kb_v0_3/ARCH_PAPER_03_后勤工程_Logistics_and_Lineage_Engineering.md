# GreatWall Agent 后勤与谱系工程架构与运行机制详述白皮书（Logistics & Lineage Engineering）

> **适用版本**：GreatWall Agent `v0.4.3`  
> **文档定位（零前提可读原则）**：本文假设读者**没有任何过往对话上下文**，完整详述 GreatWall Agent 的**后勤与谱系工程（Logistics & Lineage Engineering）**。如果说图书馆与研讨会是全院的“学术共同体广场”，那么后勤与谱系工程就是每一条学派路线赖以运转的“研究实验室与代际传承引擎”。阅读本文后，你可以完整复述：学派谱系树（DAG）如何与动态并发槽位解耦、类 GitHub 节点微仓库与 `pull_lineage` 四模式如何替代传统八股交班、5+1 类工作树检出与 `.parent_archive/` 硬链接保洁及对称交融模型如何运作、主线/预备队探索节点如何按 `0% → 37% → 62% → 85%` 匀称节律协同、前沿排班的四档品味标尺与开放悬赏备忘池如何流转、盲审退修任务（`REVISE_MANUSCRIPT`）为何被精确隔离为纯叶子而不束缚总预备队槽位，以及五档跨树信息隔离真值表。  
> **阅读说明**：本文以 **`v0.4.3` 完整系统设计规范**为主线撰写，所有机制、状态流转与源码锚点均经查证，并在第 9 章列出下一阶段代码重构的精确对齐清单。

---

## 目录

- [第 1 章：后勤与谱系工程的使命与要解决的核心科研难题](#第-1-章后勤与谱系工程的使命与要解决的核心科研难题)
- [第 2 章：核心拓扑——只追加学派谱系树（DAG）× 动态并发铲子（`slot_quota`）](#第-2-章核心拓扑只追加学派谱系树dag-动态并发铲子slot_quota)
- [第 3 章：类 GitHub 节点微仓库与 `pull_lineage` 四模式读写分离](#第-3-章类-github-节点微仓库与-pull_lineage-四模式读写分离)
- [第 4 章：5+1 类工作树检出、`.parent_archive/` 硬链接保洁与对称交融模型](#第-4-章51-类工作树检出parent_archive-硬链接保洁与对称交融模型)
- [第 5 章：单代认知节律（`0% → 37% → 62% → 85%`）与双角色协同全时序](#第-5-章单代认知节律0--37--62--85与双角色协同全时序)
- [第 6 章：前沿排班品味宪章、Top-5 有界窗口与退修纯叶子隔离](#第-6-章前沿排班品味宪章top-5-有界窗口与退修纯叶子隔离)
- [第 7 章：交班正交双决定、开放悬赏备忘池与「单树杈 vs 整棵树」粒度律](#第-7-章交班正交双决定开放悬赏备忘池与单树杈-vs-整棵树粒度律)
- [第 8 章：跨树信息隔离真值表（单代探索 vs 合体全代 vs 参会态）](#第-8-章跨树信息隔离真值表单代探索-vs-合体全代-vs-参会态)
- [第 9 章：源码模块映射与 `v0.4.3` 代码对齐清单](#第-9-章源码模块映射与-v043-代码对齐清单)

---

## 第 1 章：后勤与谱系工程的使命与要解决的核心科研难题

在“无状态短会话 × 有状态外部搜索树（Stateless Language Agents）”范式下，每一代探索者（`explorer`）只在有限上下文窗口（默认 `360,000` tokens）内工作一个班次，随后清醒交班封存、由下一代探索者轻装接力。要让这种接力既不失忆、不腐化、不陷入局部吸引子，后勤与谱系工程必须正面破解六大难题：

1. **知识传承“流水账化”与读取失灵**：如果开局和交班要求伴随导师填写繁琐的八股表格，模型就会被迫凑字数、抄路径、写废话；如果拉取历史时直接倾倒整张数据库行或暴力截断长文本，探索者要么被运维脏列淹没，要么读到半截断句。
2. **深代工作树文件爆炸与交班超时**：顺延到第 6–10 代时，工作树里往往堆满前代残留的实验日志、中间数据、草稿脚本与上千个文件；若每一代继续全盘复制目录，不仅桌面混乱干扰注意力，同步拷贝更会在交班时拖垮性能。
3. **局部吸引子、局部洁癖与“监工化”伴随导师**：探索者在长程推导中极易陷入两种极端——要么在已收敛的局部极值/自造元副题里打转，要么刚证明出一个直击主目标的高杠杆新机理却因“局部洁癖（想先查清少数边角样本失配）”而过早换向；同时，如果伴随导师整天催打包、核哈希，就会丧失“外部专家级苏格拉底导师”的纠偏价值。
4. **单树并发写冲突与过早跨树趋同**：同一棵学派树可能同时派出多把并行铲子（`slot_quota >= 2`）分头探索，必须保证目录零碰撞、任务不撞车；而不同学派树在探索早期（`0%–37%`）又必须保持独立净室思考，防止早期看到他树领先方案就集体跟风趋同。
5. **跨分支/跨树融合的天然偏袒与断奶失忆**：将两条不同路线融合时，如果直接把其中一方的文件塞进默认桌面而把另一方塞进子目录，模型就会天然偏向主桌面路线；如果跨树合体树在第二代以后失去对双亲馆藏的溯源权限，融合成果又会迅速退化回单边路线。
6. **盲审退修任务污染主线与挤占算力**：被盲审打回的稿件（`REVISE_MANUSCRIPT`）只需聚焦修复 1–3 条硬伤并重投 Stage 2；若像主线探索一样强刷到 85% 水位、允许派生新前沿或出席研讨会，既会白烧数十万 Token，又会把补丁工作混成主线分叉污染谱系树。

---

## 第 2 章：核心拓扑——只追加学派谱系树（DAG）× 动态并发铲子（`slot_quota`）

### 2.1 学派树与并发配额彻底解耦

系统将**研究思想谱系**与**实时算力配额**拆分为两张完全正交的维度：

- **学派谱系树（`method_families`）**：以底层科学思想与数学表征为核心界定一条独立学派，每棵树持久化其 `mechanism_signature`（核心机制签名）、`orthogonal_contrast`（与他派的正交思想边界）、`pinned_axioms_json`（$\le 5$ 条经本树实验结晶出的底层不变量与边界铁律）、`latest_tree_mandate_md`（最近一期研讨会主席下达的战略委任状），以及合体树的双亲血统 `donor_family_ids_json / donor_node_ids_json` 与可逆借槽指针 `borrowed_slot_from`。
- **节点谱系图（`lineage_nodes`）**：树内每个节点是一个只追加、不可覆写的历史里程碑，支持顺延（`EXTEND`）、回溯开岔（`BACKTRACK_BRANCH`）、同树多枝对称合流（`INTRA_MERGE`）与跨树双亲合体（`SYNTHESIS`），构成有向无环图（DAG）。
- **动态并发铲子配额（`slot_quota`）**：由研讨会公报或总控随时弹性调节：
  - `slot_quota >= 1`：树内可并发运行至多 $k_i$ 把主线探索铲子；
  - **`slot_quota = 0`（可逆休耕）**：暂不向该树派发新主线铲子，把算力让给更急迫的方向（包括借给跨树合体树试跑），但完整保留其 `ACTIVE` 身份、微仓库与待挖前沿池，未来随时可一键唤醒（保护期 `protection_waves_left > 0` 与新 `CORE L3` 免死金牌仅拦截永久归档 `ARCHIVE_FAMILY`，绝不拦截可逆休耕）。

### 2.2 五项并发工程原语

1. **物理目录独占**：每个节点独占 `worktrees/<node_id>/`，封存后同步留存不可变外置快照 `snapshots/<node_id>/`，同树多把并行铲子天然零文件冲突；
2. **原子预认领与兄弟占坑声明（`active_claim_md`）**：多把铲子同属一棵树时，从 `tree_frontier_leads` 原子认领不同前沿，并在开局通过 `save_spawn_guidance` 公示各自的 `active_claim_md`，伴随在 `PRE_SPAWN` 视图中可看到所有同树兄弟的 `sibling_claims`，主动错开切入点；
3. **只追加写各行（Append-Only）**：每个节点只写自己的微仓库行，绝不并发覆盖父节点或共享文档；
4. **共同祖先证伪实时预警**：若某代探索者在 `submit_node_handoff` 登记的 `dead_ends` 中指明 `invalidates_ancestor_node_id`，内核立刻沿着谱系图定位同一祖先下的其他在途兄弟节点，写入 `DELIVER_BRANCH_NOTE` Outbox 实时发去排雷预警，避免兄弟分支继续在已被推翻的前提上空耗算力；
5. **饥饿树优先的公平派发（`reconcile_tree_frontier_spawns`）**：当子题尚有空余主线名额时，优先为当前在跑铲子最少、配额占比最低的新树或饥饿树派发节点，防止单棵早期老树垄断全题槽位。

---

## 第 3 章：类 GitHub 节点微仓库与 `pull_lineage` 四模式读写分离

### 3.1 节点微仓库原生数据模型

每一个封存节点都是一座极简高信噪比的**“类 GitHub 科研微仓库”**（原生存储在 `lineage_nodes` 表中），遵循「提示词软引导 + 宽松防爆熔断」的统一门禁规范：

| 微仓库字段 | 倡导目标 / 防爆熔断 | 写入角色与时机 | 核心用途 |
| :--- | :---: | :--- | :--- |
| **`spawn_guidance_md`** | `<= 600` 字 / 熔断 `1,800` 字 | `lineage_companion`（`PRE_SPAWN`） | 导师开局双轨战略聚焦与学派边界提醒（禁止复读父代正文） |
| **`explorer_summary_md`** | 自然学术散文 | `explorer`（`85%` 只读总结） | 探索者退场前亲笔四栏科研遗嘱（区分 Top-1 主杠杆与降级技术债） |
| **`about_md`** | `15–160` 字 / 熔断 `400` 字 | `lineage_companion`（`HANDOFF_SEAL`） | 凝练的一句话仓库简介，直接展示在全树演化图上 |
| **`topics_json`** | `2–4` 个具体机制标签 | `lineage_companion`（`HANDOFF_SEAL`） | 用于跨分叉主题检索；**内核硬拒绝泛化空标签 `'general'`** |
| **`readme_md`** | `300–3,000` 字 / 熔断 `9,000` 字 | `lineage_companion`（`HANDOFF_SEAL`） | 自然学术散文笔记：研究动机、核心推导/实测、带精确前提的失效边界与正式 `[Obs-###]` |
| **`headline_summary`** | 内核自动派生（`<= 200` 字） | Python 内核（由 `about_md` 回填） | 关键成果徽章短语（如 `[📌 双侧分辨率窗定理]`），无需伴随重复填报 |
| **`packages_json`** | 自动扫描 JSON 数组 | Python 内核自动生成 | 自动清点本节点干净可复用的代码与数据资产清单 |
| **`tree_verified` / `verifier_receipt_md` / `verified_review_id`** | 异步回写列（封存锁豁免） | `library_verifier`（Stage 2） | 常规有效稿件获颁 `VERIFIED_IN_TREE` 时原子回写 `[✅ Tree-Verified]` 荣誉徽章与审稿回执 |

> **封存不可变锁的精确豁免**：节点一旦封存（`briefing_sealed_at IS NOT NULL`），数据库触发器 `trg_nodes_lock_sealed_handoff` 永久锁死 `about_md / topics_json / readme_md / explorer_summary_md / headline_summary / bound_obs_ids_json / candidate_rel_path`，**同时显式豁免 `tree_verified / verifier_receipt_md / verified_review_id`**，确保异步盲审结束后能够零报错回写树内验真徽章。

### 3.2 `pull_lineage` 四模式（类 GitHub 索引与检出）

探索者与伴随导师统一通过 [`pull_lineage`](../../greatwall-v6up/core_python/mcp_server/control_plane/lineage_repo_view.py) 读取本树谱系（普通分支物理禁止跨树 `pull_lineage`，跨学派知识复用走中央图书馆公开 `CORE L3` 胶囊与专题综述；唯跨树合体树全代特许传入双亲 `family_id` 浏览并检出双亲历史资产）：

1. **`mode="tree"`（`< 4 KB` 类 GitHub 缩进式多叉演化树图）**：
   - Python 实时将整棵学派树编译为紧凑 Markdown 树图：顶部呈现学派 `orthogonal_contrast` 与 $\le 5$ 条置顶公理 `Pinned Axioms`，下方按父子缩进展示各代节点及其客观硬徽章（`[🏆 CORE L3-###]`、`[✅ Tree-Verified]`、`[📌 headline]`、`[❌ Scoped-Failure]`、`[🚧 EXPLORING]`）、`#topics`、一句话 `About` 与可检出 `Packages`；
   - 每次节点交班 `push` 时自动随表刷新，无需大模型手工维护，即使演化至 20+ 节点依然严格控制在 `4 KB` 以内。
2. **`mode="readme"`（单节点微仓库干净主页）**：
   - 投影指定 `target_node_id` 的完整 `about_md`、`topics`、`readme_md`、关联 `lineage_dead_ends`、正式 `[Obs-###]` 记录、盲审 `verifier_receipt_md` 与 `packages` 清单，**100% 物理剥离数据库运维脏列**。
3. **`mode="filter"`（按底层机制标签跨分叉筛选）**：
   - 传入 `topic`，一键筛出本树（含已剪枝或旁系分叉）所有关联该机制的正向节点与失败死胡同，避免重复踩远祖或叔伯分支早就踏过的坑。
4. **`mode="checkout"`（按需只读检出旁系/双亲资产）**：
   - 传入 `target_node_id` 与可选 `rel_paths`，内核将目标历史节点不可变快照中的干净代码或数据只读检出到 `.greatwall_intra_donors/<nid>/`（同树旁系）或 `.greatwall_donors/<nid>/`（跨树合体双亲），可选开启 `copy_to_local_tools=True` 直接拷入当前 `tools/` 使用。

---

## 第 4 章：5+1 类工作树检出、`.parent_archive/` 硬链接保洁与对称交融模型

每次派生新节点前，[`tree_worktree_prep.py`](../../greatwall-v6up/core_python/mcp_server/control_plane/tree_worktree_prep.py) 按前沿类型（`lead_kind`）精准装配洁净工作区，既消灭深代目录垃圾滚雪球，又保证所有融合节点从绝对中立的对称桌面起步：

| 派生类型 | 桌面 `tools/` 与根文件 | 只读历史/供体挂载区 | 特殊文件与机制 |
| :--- | :--- | :--- | :--- |
| **1. 初代种子** (`Gen 1 PURE / HUMAN_SEEDED`) | 洁净空白工作区 | 仅只读 `inputs/` | 无历史包袱，直接从第一性原理起步；人类点播的 `HUMAN_SEEDED` 可动用**总预备队槽位**立即点火并自由演化 |
| **2. 顺延深挖** (`EXTEND`) | 仅保留父节点干净 `tools/*.py`、入口件与顶层轻量汇总（自动过滤临时草稿与大日志） | **`.parent_archive/`（父快照全量历史，同卷硬链接 `os.link` + `0o444` 只读）** | 毫秒级装配、零磁盘翻倍膨胀、兼容 `realpathSync` 沙箱，且列入交班快照 `skip_names` 永不套娃 |
| **3. 回溯分叉** (`BACKTRACK_BRANCH`) | 回到指定历史锚点 `anchor_node_id` 的干净 `tools/`；若设 `clean_slate=True` 则完全空白桌面起步 | 锚点快照挂入 `.parent_archive/`，可随时 `pull_lineage(checkout)` 按需取件 | 专治深代思路固化、想从早期干净节点另起炉灶的场景 |
| **4. 同树对称内融** (`INTRA_MERGE`) | 根 `tools/` **保持中立空白**（平等对待融合双方，防天然偏袒） | 所有融合源节点快照平等只读挂入 `.greatwall_donors/<nid>/` | 自动生成融合导引 **`MERGE_BRIEF.md`**（并排呈现各源节点 `about / topics / packages / readme`） |
| **5. 跨树对称合体** (`SYNTHESIS_MERGE`) | 根 `tools/` **保持中立空白** | 双亲全量快照平等只读挂入 `.greatwall_donors/<nid>/` | 自动生成 **`MERGE_BRIEF.md`**；**合体树全生命周期（`Gen 1, Gen 2, ...` 及内部再分叉）永久继承 `SYNTHESIS` 血统不断奶**，始终享有双亲 `CORE L3` 与 `pull_lineage` 溯源权；同时通过 `method_families.borrowed_slot_from` 记录借槽母树，合体探索若失败归档可原路退还槽位给休耕母树 |
| **6. 盲审退修任务** (`REVISE_MANUSCRIPT`) | 从原送审冻结快照精准恢复 `papers/<slug>/` 与 `tools/` | `inputs/` 与原审观测资产 | 根目录自动生成内联审稿硬伤清单与修改要点的 **`REVISION_TASK.md`**；任务语义锁定为**纯叶子** |

> **写锁外单次轻量快照**：节点交班封存时，`tools_companion_handoff.py` 在 `_SINGLE_WRITER_LOCK` **写锁之外**执行一次跳过 `.parent_archive / __pycache__ / .git` 的轻量目录快照归档至 `snapshots/<node_id>/`，随后送审直接复用该快照，实测千文件目录交班耗时 `< 1s`。

---

## 第 5 章：单代认知节律（`0% → 37% → 62% → 85%`）与双角色协同全时序

每一把活跃的主线铲子与总预备队突发科研铲子，均由一对 1:1 绑定的角色驱动：**一线探索者（`explorer`）**专注纯粹科研推导、代码实验与工具调用，**伴随导师（`lineage_companion`）**承担开局战略聚焦、37% 外部专家苏格拉底问诊、85% 微仓库结晶与异步送审——让探索者完全摆脱行政杂务。

```mermaid
sequenceDiagram
    participant HOST as 编排宿主 (pair_lifecycle.js)
    participant COMP as 伴随导师 (lineage_companion)
    participant EXP as 一线探索者 (explorer)
    participant DB as SQLite 状态内核

    Note over HOST,DB: 阶段 0：0% PRE_SPAWN（单题精准聚焦）
    HOST->>COMP: 拉起伴随 (mode=PRE_SPAWN)
    COMP->>DB: get_companion_context (本树演化图、兄弟占坑、最新公报委任状/takeaways)
    COMP->>DB: save_spawn_guidance (双轨战略寄语 <=600字倡导, active_claim_md, pinned_axioms)
    HOST->>EXP: 注入本题完整判据 question_goal_md + 工具/插件名录 + 外藏 [R###] + 演化树 + 导师寄语

    Note over HOST,DB: 阶段 1：0%–37% 独立深思净室 (TIER_0)
    EXP->>DB: 独立推演写码、pull_lineage、调用开放科研工具/插件 [Obs-###]
    Note right of EXP: 0–37% 调 get_library_overview 温和裁剪不报错<br/>(仅见题面、工具插件名录、外藏 [R###]，隐藏他树 L3/L2/综述 防早期锚定)

    Note over HOST,DB: 阶段 2：37% REFLECT_37（外部专家双镜头苏格拉底问诊）
    HOST-->>EXP: 水位 >= 37% 触发只读静默锁 (REFLECT_37)
    HOST->>COMP: resume 伴随 (mode=REFLECT_37)，内核 RNG 从 S01–S10 抽 2 维镜头
    COMP->>EXP: 1–2 轮真 P2P 苏格拉底问答（倡导 <=1,500 字/轮，熔断 4,000 字）
    COMP->>DB: record_reflection_and_unlock_pull (写入 verdict_3state 与推荐馆藏/综述 ID)
    HOST-->>EXP: 解除只读锁，解锁全馆 TIER_2（轻索引、CORE L3 胶囊与多篇专题综述按需 pull）

    Note over HOST,DB: 阶段 3：62% HOLIDAY（夜科学停码漫游 · 2 回合）
    HOST-->>EXP: 水位 >= 62% 触发只读锁 + 随机启发卡
    EXP->>DB: 暂离代码做跨领域非线性类比，调 submit_holiday_bet 登记可证伪假说后立即恢复写权
    Note right of EXP: 62%→85% 享有完整 23% 窗口兑现赌注或深挖核心机理

    Note over HOST,DB: 阶段 4：85% HANDOFF_SEAL（四栏科研遗嘱 + 微仓库封存）
    HOST-->>EXP: 水位 >= 85%（或温和退场四前缀）切只读
    EXP-->>HOST: 亲笔撰写四栏科研遗嘱（核心洞见 / 死胡同 / Top-1 主杠杆与机会成本 / 降级技术债）
    HOST->>COMP: resume 伴随 (mode=HANDOFF_SEAL) 传入遗嘱与黑匣子轨迹
    COMP->>DB: 核查磁盘与 [Obs-###]，调 submit_node_handoff 封存微仓库、排班前沿与异步送审
    Note over COMP,DB: briefing_sealed_at 落盘，触发器永久锁死微仓库正文；<br/>伴随保留会话记忆待命，随时以零写权参会态出席四幕 NGT 研讨会
```

### 5.1 为什么是 `0% → 37% → 62% → 85%`？（三段匀称比例 `37% : 25% : 23%`）

- **有效窗口锚定 `360,000` tokens**（`W = min(360000, 模型物理窗口)`）：避免超长会话注意力腐化；
- **开局 `0%` 单题完整注入**：直接读取 `subproblem_runtime_state.question_goal_md` 完整单子题定义，绝不对多题总契约做截断腰斩；
- **`37%` 外部专家双镜头反思（移植并扩展自 *The Station*）**：
  - 不设 `evalCount >= 1` 限制，纯数学理论推导节点同样准时在 `37%` 获得问诊与全馆解锁；
  - 由内核 RNG 从 [`meta_reflection_categories.yaml`](../../greatwall-v6up/core_python/prompts/meta_reflection_categories.yaml) 的 **10 大通用科学品味维度（`S01–S10`）** 中随机抽取 2 个不同维度（涵盖：深度理解 vs 短视刷分、知识结晶、反过度声称、原题因果距离与长程瓶颈、逃离局部吸引子与元工程内卷、挑战共享假设、定力与换向平衡、认识论诚实、独特学术品味，以及 **`S10` 主目标杠杆 vs 局部洁癖与机会成本**），严禁伴随自己挑软柿子题或跳过问答直接解锁；
  - 解锁全馆后秉持 **「校准而非跟风（Calibration, Not Herding）」**：按需 `pull` 他派严密引理、反例边界与相关专题综述（`SURVEY-###`），同时坚守本学派核心正交视角。
- **`62%` 夜科学漫游（Night Science）**：精准落在 `37%` 与 `85%` 的黄金中点，短暂停码 2 回合做跨领域类比联想；若在 `62%–85%` 内来不及完成实验验证的大构想，允许免罚标为 `UNTESTED` 汇入研讨会未测种子池；
- **`85%` 清醒收官（`HANDOFF_SEAL`）**：在 37% 之后留足深挖与验真空间（终局仍保留 ~13–15% 物理缓冲零溢窗）；探索者提交**四栏强类型科研遗嘱**——强制将“下一代唯一最高杠杆主攻建议（Top-1 Main Bet）”与“降级备选的局部修补/技术债”物理分栏，并回答反事实机会成本考题。

---

## 第 6 章：前沿排班品味宪章、Top-5 有界窗口与退修纯叶子隔离

### 6.1 导师前沿排班品味校正权与 `priority` 四档标尺

在真实深代长跑中，一线探索者经常陷入“局部完美主义洁癖”——明明刚刚确立了一个直击原题瓶颈的高杠杆新机理，交班时却把“查清少数边角样本失配、收紧次要常数、修补外围辅助脚本”排在第 1 位，而把“兑现刚握住的核心机理”排在后面。

为此，系统明确赋予伴随导师在 `submit_node_handoff` 提交 `proposed_frontier_leads` 时的**品味校正权与统一四档 `priority` 标尺（大数优先，伴随自拟前沿内核硬夹紧 `[1, 100]`）**：

| `priority` 区间 | 档位名称 | 适用范围与红线 |
| :---: | :--- | :--- |
| **`85–100`** | **主攻突破档** | 直接冲击原始科学目标核心瓶颈，或乘胜兑现本代刚确立的高杠杆机理钥匙（严禁授予纯元审计、流程校验或局部边角修补） |
| **`60–84`** | **承重引理与合流档** | 证明关键承重中间引理、成熟同树对称内融（`INTRA_MERGE`），或针对有效 `target_review_id` 的盲审硬伤退修（伴随默认兜底优先级 `75`） |
| **`35–59`** | **局部收紧档** | 次要边界收紧、局部样本失配归因或常规消融补点 |
| **`1–34`** | **低优备选档** | 远景构想或低优先备查支线 |

**伴随主线前沿 Top-5 有界滚动窗口（`tree_frontier.py`）**：每棵学派树中由伴随自拟的 `OPEN` 非退修前沿最多保留优先级最高的 **5 条**（按夹紧后的 `[1, 100]` 优先级与最新创建时间排序），超出的旧前沿自动置为 `SUPERSEDED`，防止陈年低价值杂务永久滞留队列把新主攻方向挤死。

### 6.2 盲审退修任务（`REVISE_MANUSCRIPT`）纯叶子生命周期与三暗道隔离

> **核心边界重申**：**纯叶子限制（Dead-end Leaf）仅绑定在 `lead_kind == 'REVISE_MANUSCRIPT'`（盲审退修任务）这一种任务语义上，绝不限制总预备队槽位！** 坐落在总预备队槽位上的人类点穴验证或突发加急科研节点依然是一等公民，完全自由演化与分支。

对于 `lead_kind == 'REVISE_MANUSCRIPT'` 退修任务，系统为其量身定制了完整、轻快、零污染的**纯叶子生命周期**：

1. **轻快启动与免强刷**：
   - 自动恢复原送审冻结快照并生成内联红队硬伤清单的 `REVISION_TASK.md`；
   - **跳过 `PRE_SPAWN` 导师寄语会话**（直接以 `REVISION_TASK.md` 聚焦开局），**豁免 `37% / 62% / 85%` 强推循环**——只要探索者针对 1–3 条硬伤修改完毕、复跑验真并自然结束回合，宿主即直接进入 `HANDOFF_SEAL` 重投；
2. **三条谱系污染暗道物理封死**：
   - **暗道 1（禁止派生主线前沿）**：退修节点交班时，内核忽略/拒绝一切新增 `EXTEND / BACKTRACK_BRANCH / INTRA_MERGE` 主线前沿的企图，不触动本树 `tree_frontier_leads` 主队列；
   - **暗道 2（禁止向主线写阻塞悬赏）**：退修节点不得通过 `WAIT_FOR_LEMMA` 把整棵活跃学派树置为 `BLOCKED`；
   - **暗道 3（禁止入席脉冲研讨会）**：退修纯叶子节点不计入波次研讨会触发阈值，也永不进入研讨会参会席位列表，绝不让“改稿补丁”混进学术共同体前沿议事桌；
3. **三种收口分支闭环**：
   - **正常修完重投**：提交修订稿后自动继承原 `manuscript_lineage_key`，**直通盲审 Stage 2** 凭自动生成的 `INCREMENTAL_DIFF.md` 复核（免重复跑 Stage 1 价值横评），本退修叶子随即自然封存释槽；
   - **宿主被动中断恢复**：若退修节点在半途遭遇断电、进程崩溃或超时等被动中断，内核允许原路派生续修接盘**至多 1 次**，防无限卡死；
   - **探索者正常确认无法修复（空手放弃）**：若探索者经实证发现红队指出的硬伤确属根本性无法修补，交班未重投新稿件时，内核优雅收口该退修链并将原审稿单沉淀至 `[L2]`（`UNRESOLVED_OBJECTION`），绝不反复拉起无效退修。

---

## 第 7 章：交班正交双决定、开放悬赏备忘池与「单树杈 vs 整棵树」粒度律

节点到达 `HANDOFF_SEAL` 时，伴随导师在 `submit_node_handoff` 中做出两项**完全正交、互不阻塞**的决定：

1. **决定 A（谱系演化去向 `tree_next_action`）**：
   - **`CONTINUE`**：写入 `1~3` 条下一步前沿（`EXTEND / BACKTRACK_BRANCH / INTRA_MERGE`；若漏填则由内核兜底生成一条 `EXTEND` 前沿，优先级 `75`）；同时可选通过 `open_problem_ideas` 向开放悬赏备忘池登记非阻塞开放构想（默认 `gap_tier = 'NON_BLOCKING'`）；
   - **`WAIT_FOR_LEMMA`**：仅挂起**当前这一条树杈**，并将卡住它的科学前提写入 `open_lemma_gaps`；
     - **开放悬赏备忘池分级制度**：一线交班写入的缺口默认归入 `NON_BLOCKING`（开放备忘，供全院跨树参考而不强锁树态）；唯有经研讨会主席 `MANAGE_LEMMA_GAP` 升格、组合终核（`COMPOSITE_FULL_GOAL`）缺胶水引理或人类/总控显式批示的定理级缺口才获颁 **`LOAD_BEARING`（承重缺口）**；
     - **「单树杈 vs 整棵树」粒度律**：只有当全树既无其他在途铲子、也无其他 `OPEN` 前沿时，整棵树才转为 `BLOCKED`；
     - **正门队列唤醒**：一旦他树新 `CORE L3` 核销该承重缺口，内核彻底摒弃旁路复用旧目录，而是向对应学派树写入高优正门前沿 `add_frontier_lead(created_by_source='gap_fulfilled', priority=240)` 并由 `reconcile_tree_frontier_spawns` 按槽位守恒建洁净新工作树点火唤醒；
   - **`CONCLUDE`**：终结**当前这一条树杈**；**在审保护红线**：唯有当本树既无其他在途铲子、无剩余 `OPEN` 前沿、**且无本树在审稿件（`review_queue` 非终态）**时，整棵树才归约为 `ARCHIVED` 并释槽；若仍有稿件在盲审中，树保持 `ACTIVE` 与槽位，确保后续若被判 `REVISE` 可无缝拉起退修短槽。
2. **决定 B（学术异步送审 `manuscript_submissions`）**：
   - 支持提交 `0~N` 篇独立论文包（自包含 `papers/<slug>/` 目录，或纯理论无目录的 `claim_and_proof_md`）；
   - 凡本节点挂载过的 `.greatwall_library/<L3-ID>/` 胶囊自动并入引用审计集；
   - **默认非阻塞**：投稿立刻异步入颠倒双盲审 Stage 1 队列，原学派树不停工继续演化下一代。

---

## 第 8 章：跨树信息隔离真值表（单代探索 vs 合体全代 vs 参会态）

以节点微仓库封存时间戳 `briefing_sealed_at` 为不可逆物理分水岭，全院跨树拉取权限严格服从以下五档真值表：

| 角色 × 运行态 × 节点类型 | 权限档位 | 本树 `pull_lineage` | 工具手册与外藏 `[R###]` | 避坑雷达 `[L2]` | 本树条目与显式 `requires` | 外树 `CORE L3`、全馆轻索引与多篇专题综述 `[SURVEY-###]` |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`explorer` · 纯血 / 人类点播 `0%–37%`** | `TIER_0` | 允许 | 允许 | 温和隐藏 | 允许显式前置 | `get_library_overview` **温和裁剪不报错**（仅给题面、工具名录与外藏）；`query / entry` 物理硬锁外树 L3/L2/综述 |
| **`lineage_companion` · 日常态未过 `37%`** | `TIER_1` | 允许 | 允许 | 允许 | 允许 | 物理硬锁外树正向 `L3` 与跨树综述 |
| **`explorer` & `lineage_companion` · 跨树合体树（全代不断奶 `Gen 1, Gen 2+`）** | `TIER_2_SYN` | 允许（含双亲树） | 允许 | 允许 | 允许 | 永久放行双亲在役 `CORE L3` 与双亲胶囊/源码只读检出，37%+ 解锁全馆 |
| **`explorer` & `lineage_companion` · `37%–85%`** | `TIER_2` | 允许 | 允许 | 允许 | 允许 | 全面只读开放（全馆轻索引、`<4KB` 胶囊挂载、`SURVEY-###` 专题综述按需 pull、可发起按需专题综述） |
| **`lineage_companion` · 封存参会态 (`briefing_sealed_at IS NOT NULL`)** | `TIER_CONF` | 允许 | 允许 | 允许 | 允许 | 全馆只读开放；**宿主物理卸载全部写档案工具，仅保留查馆、分批读帖与研讨会发言权** |

---

## 第 9 章：源码模块映射与 `v0.4.3` 代码对齐清单

### 9.1 后勤与谱系工程核心源码锚点

| 职责域 | 精确源码文件 | 核心入口 / 关键对象 |
| :--- | :--- | :--- |
| **类 GitHub 微仓库渲染与 `pull_lineage`** | `core_python/mcp_server/control_plane/lineage_repo_view.py`<br>`core_python/mcp_server/tools_explorer_pull.py` | `execute_pull_lineage`（`tree / readme / filter / checkout`）、`render_family_tree_markdown` |
| **5+1 类工作树检出、硬链接保洁与对称交融** | `core_python/mcp_server/control_plane/tree_worktree_prep.py`<br>`core_python/mcp_server/control_plane/workspace_sync.py` | `prepare_node_worktree`、`.parent_archive/` `os.link`、`MERGE_BRIEF.md`、`REVISION_TASK.md`、`backup_retained_candidate_snapshot` |
| **学派树前沿池、退修短槽与公平派发** | `core_python/mcp_server/control_plane/tree_frontier.py` | `add_frontier_lead`（Top-5 滚动窗、`[1, 100]` 夹紧）、`reconcile_tree_frontier_spawns`、`resolve_library_access_tier` |
| **伴随导师全周期与交班封存** | `core_python/mcp_server/tools_companion.py`<br>`core_python/mcp_server/tools_companion_handoff.py`<br>`core_python/mcp_server/tools_companion_handoff_helpers.py` | `get_companion_context`、`save_spawn_guidance`、`record_reflection_and_unlock_pull`、`submit_node_handoff` |
| **单代节律编排、时钟与角色宪章** | `dsh_plugin/lib/pair_lifecycle.js`<br>`dsh_plugin/lib/clock_and_turn_gap.js`<br>`core_python/prompts/meta_reflection_categories.yaml`<br>`core_python/agents/explorer.md` & `lineage_companion.md` | `driveExplorerCompanionPair`、四段时钟与退修纯叶子轻快收口、`S01–S10` 反思题库 |

### 9.2 现行代码基线与 `v0.4.3` 对齐清单

> [!NOTE]
> **后续 `v0.4.3` 代码重构阶段需在后勤与谱系工程中收口的对齐项**：
> 1. **统一弹性字数熔断配置接入**：将 `save_spawn_guidance`、`about_md`（自动同步回填 `headline_summary`）、`readme_md`、`record_reflection_and_unlock_pull`、`submit_holiday_bet` 的硬校验上限统一迁移至 `core_python/config.json` 读取（2.5–3x 弹性熔断），并在 `explorer.md / lineage_companion.md` 保持清晰的软引导口径（特别补强退修时**禁止把 `paper.md` 过度压缩丢失样本量与置信区间等关键实验口径**的提示词护栏）；
> 2. **`REVISE_MANUSCRIPT` 退修纯叶子与总预备队槽位彻底正名**：核对 `pair_lifecycle.js` 与 `tree_frontier.py`，确保纯叶子判定唯一锚定 `lead_kind == 'REVISE_MANUSCRIPT'`，不与总预备队槽位耦合；
> 3. **夜科学内部阶段枚举名兼容说明**：配置与文档统一使用 `62%`（`context_holiday_pct = 0.62`），Node 内部历史只读阶段枚举字符串暂沿用 `'HOLIDAY_52'` 以保持旧日志向后兼容（实际阈值严格由 `config.json` 驱动）。
