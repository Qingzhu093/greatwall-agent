# GreatWall Agent 后勤与谱系工程架构与运行机制详述白皮书（Logistics & Lineage Engineering）

> **适用版本**：GreatWall Agent `v0.5.0`  
> **文档定位（零前提可读原则）**：本文假设读者**没有任何过往对话上下文**，完整详述 GreatWall Agent 的**后勤与谱系工程（Logistics & Lineage Engineering）**。如果说图书馆与研讨会是全院的“学术共同体广场”，那么后勤与谱系工程就是每一条学派路线赖以运转的“研究实验室与代际传承引擎”。阅读本文后，你可以完整复述：学派谱系树（DAG）如何与动态并发槽位解耦、类 GitHub 节点微仓库与 `pull_lineage` 四模式如何替代传统八股交班、统一空白工作台与伴随自主 Push / `PRE_SPAWN` 按需 Clone（含前辈研讨会《结账手记》本地只读投影反哺与跨平台统一 `.greatwall_trace/` 轨迹投影）如何运作、主线/预备队探索节点如何按 `0% → 37% → 62% 双拍动态热挂载 → 85% 双拍` 匀称节律协同、前沿排班的四档品味标尺与开放悬赏备忘池如何流转、盲审退修任务（`REVISE_MANUSCRIPT`）为何被精确隔离为纯叶子而不束缚总预备队槽位，以及全院跨树信息隔离真值表。  
> **阅读说明**：本文以 **`v0.5.0` 完整系统设计规范**为主线撰写，所有机制、状态流转与源码锚点均经查证，并在第 9 章列出当前代码对齐清单。

---

## 目录

- [第 1 章：后勤与谱系工程的使命与要解决的核心科研难题](#第-1-章后勤与谱系工程的使命与要解决的核心科研难题)
- [第 2 章：核心拓扑——只追加学派谱系树（DAG）× 动态并发铲子（`slot_quota`）](#第-2-章核心拓扑只追加学派谱系树dag-动态并发铲子slot_quota)
- [第 3 章：类 GitHub 节点微仓库与 `pull_lineage` 四模式读写分离](#第-3-章类-github-节点微仓库与-pull_lineage-四模式读写分离)
- [第 4 章：统一空白工作台、伴随 `PRE_SPAWN` 按需 `Clone` 与退修纯叶子装配](#第-4-章统一空白工作台伴随-pre_spawn-按需-clone-与退修纯叶子装配)
- [第 5 章：单代认知节律（`0% → 37% → 62% → 85%`）与双角色协同全时序](#第-5-章单代认知节律0--37--62--85与双角色协同全时序)
- [第 6 章：前沿排班品味宪章、`0..2` 零凑数弹性池与退修纯叶子隔离](#第-6-章前沿排班品味宪章02-零凑数弹性池与退修纯叶子隔离)
- [第 7 章：交班正交双决定、开放悬赏备忘池与「单树杈 vs 整棵树」粒度律](#第-7-章交班正交双决定开放悬赏备忘池与单树杈-vs-整棵树粒度律)
- [第 8 章：跨树信息隔离真值表（单代探索 vs 合体全代 vs 参会态）](#第-8-章跨树信息隔离真值表单代探索-vs-合体全代-vs-参会态)
- [第 9 章：源码模块映射与 `v0.5.0` 代码对齐清单](#第-9-章源码模块映射与-v050-代码对齐清单)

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

- **学派谱系树（`method_families`）与学派独立性四根承重柱**：以底层科学思想与数学表征为核心界定一条独立学派，每棵树持久化其不可变立树基因 **`mechanism_signature`（核心机制签名）+ `orthogonal_contrast`（与他派的正交思想边界）**、`latest_tree_mandate_md`（最近一期研讨会主席下达的战略委任状），以及合体树的双亲血统 `donor_family_ids_json / donor_node_ids_json` 与可逆借槽指针 `borrowed_slot_from`。（历史 `pinned_axioms_json` 已在 `alpha.5` 彻底从业务协议、树图与提示词中下线，根除多线并发覆写冲突与单代未证假设锚定致全树坍塌。）为从制度上正面保障学派长程独立性、抵御向最小阻力同构吸引子滑落，系统确立**四根承重柱**：
  1. **柱 ① 不可变立树基因（纯树 × 合体树双态）**：建树时确定的 `mechanism_signature + orthogonal_contrast` 是学派最高身份锚点，单代探索者与伴随无权私自篡改——纯学派树锚定与他派概念正交的底层表征；跨树合体树（`SYNTHESIS`）锚定超越任一单边母树的不可约耦合机制与边界；
  2. **柱 ② 微循环承诺期守夜 + `37%` 双态忠实度体检 +「借刀不换魂」**：
     - **纯学派树**：`0%–37%` 物理屏蔽他树内藏，`0% PRE_SPAWN` 严守承诺期（未真编码/推导实测本派范式前，严禁绕道复刻他派基线）；`37% REFLECT_37` 体检排查未试先逃的范式漂移；`37%+` 严守 **「借刀不换魂」**（把异派 `CORE L3` 当引理/基准/工具属合法借镜，绝不扣漂移帽；若涌现强跨派机制融合冲动，应记入遗嘱/研讨会提议 `SPAWN_SYNTHESIS` 独立开合体树，绝不在纯树内私下换魂导致纯坐标系灭绝）；
     - **跨树合体树（`SYNTHESIS`）**：`0%–37%` 享有 `TIER_2_SYN` 双亲对称视野（第三方学派仍隔离），允许对照双单亲做消融检验；`37%` 体检专查「伪合体 / 退化单边母树 / 1+1≤1 拼盘」，`Gen 2+` 以自身耦合骨架为主干不当母树同步镜像树；
  3. **柱 ③ 探索期单树物理隔离**：探索者与 `0%–85%` 配对期伴随的 `pull_lineage` 物理锁死在本树内（唯 `SYNTHESIS` 合体树全代永久保留双亲跨树权限）；
  4. **柱 ④ 研讨会双态名实照妖**：纯树若滑向他派表征则判“范式偏离 / 隐性趋同”，正当出口是休耕或另开新树；合体树专照是否产出了超越单边母树的耦合增益，若退化为单边分身则直接归档并按 `borrowed_slot_from` 原路退槽。
- **节点谱系图（`lineage_nodes`）**：树内每个节点是一个只追加、不可覆写的历史里程碑，支持顺延（`EXTEND`）、回溯开岔（`BACKTRACK_BRANCH`）、同树多枝对称合流（`INTRA_MERGE`）与跨树双亲合体（`SYNTHESIS`），构成有向无环图（DAG）。
- **动态并发铲子配额（`slot_quota`）**：由研讨会公报或总控随时弹性调节：
  - `slot_quota >= 1`：树内可并发运行至多 $k_i$ 把主线探索铲子；
  - **`slot_quota = 0`（可逆休耕）**：暂不向该树派发新主线铲子，把算力让给更急迫的方向（包括借给跨树合体树试跑），但完整保留其 `ACTIVE` 身份、微仓库与待挖前沿池，未来随时可一键唤醒（保护期 `protection_waves_left > 0` 与新 `CORE L3` 免死金牌仅拦截永久归档 `ARCHIVE_FAMILY`，绝不拦截可逆休耕）。

### 2.2 五项并发工程原语

1. **物理目录独占**：每个节点独占 `worktrees/<node_id>/`，封存后同步留存不可变外置快照 `snapshots/<node_id>/`，同树多把并行铲子天然零文件冲突；
2. **原子预认领与兄弟占坑声明（`active_claim_md`）**：多把铲子同属一棵树时，从 `tree_frontier_leads` 原子认领不同前沿，并在开局通过 `save_spawn_guidance` 公示各自的 `active_claim_md`，伴随在 `PRE_SPAWN` 视图中可看到所有同树兄弟的 `sibling_claims`，主动错开切入点；
3. **只追加写各行（Append-Only）**：每个节点只写自己的微仓库行，绝不并发覆盖父节点或共享文档；
4. **共同祖先证伪实时预警（含 `INTRA_MERGE` 双亲血脉）**：若某代探索者在 `submit_node_handoff` 登记的 `dead_ends` 中指明 `invalidates_ancestor_node_id`，内核立刻沿着谱系图（同时遍历 `parent_node_id` 与 `intra_merge_node_ids_json` 副供体血脉）定位同一祖先下的全部在途后代节点，写入 `DELIVER_BRANCH_NOTE` Outbox 实时发去排雷预警，避免兄弟或合流分支继续在已被推翻的前提上空耗算力；同时 `INTRA_MERGE` 新节点代数取全部供体最大代数 `+ 1` 且 `PRE_SPAWN` 对所有 `merge_donors` 完全对称呈现；
5. **饥饿树优先的公平派发（`reconcile_tree_frontier_spawns`）**：当子题尚有空余主线名额时，优先为当前在跑铲子最少、配额占比最低的新树或饥饿树派发节点，防止单棵早期老树垄断全题槽位。

---

## 第 3 章：类 GitHub 节点微仓库与 `pull_lineage` 四模式读写分离

### 3.1 节点微仓库原生数据模型

每一个封存节点都是一座极简高信噪比的**“类 GitHub 科研微仓库”**（原生存储在 `lineage_nodes` 表中），遵循「提示词软引导 + 宽松防爆熔断」的统一门禁规范：

| 微仓库字段 | 倡导目标 / 防爆熔断 | 写入角色与时机 | 核心用途 |
| :--- | :---: | :--- | :--- |
| **`spawn_guidance_md`** | `<= 600` 字 / 熔断 `2,400` 字 | `lineage_companion`（`PRE_SPAWN`） | 导师开局双轨战略聚焦、学派承诺期守夜与克隆路径说明（禁止复读父代正文） |
| **`explorer_summary_md`** | 自然学术散文 | `explorer`（`85%` 只读总结） | 探索者退场前亲笔四栏科研遗嘱（区分 Top-1 主杠杆与降级技术债；仅取本轮新增回复） |
| **`about_md`** | `15–160` 字 / 熔断 `600` 字 | `lineage_companion`（`HANDOFF_SEAL`） | 凝练的一句话仓库简介，直接展示在全树演化图上 |
| **`topics_json`** | `2–4` 个具体机制标签 | `lineage_companion`（`HANDOFF_SEAL`） | 用于跨分叉主题检索；**内核硬拒绝泛化空标签 `'general'`** |
| **`readme_md`** | `300–3,000` 字 / 熔断 `12,000` 字 | `lineage_companion`（`HANDOFF_SEAL`） | 自然学术散文笔记：研究动机、核心推导/实测、带精确前提的失效边界与正式 `[Obs-###]` |
| **`headline_summary`** | 内核自动派生（`<= 240` 字） | Python 内核（由 `about_md` 回填） | 关键成果徽章短语（如 `[📌 双侧分辨率窗定理]`），无需伴随重复填报 |
| **`packages_json`** | 自动扫描 JSON 数组（源码优先排序） | Python 内核自动生成 | 自动清点本节点微仓库真实入库的资产清单（源码/论文/配置优先于纯数据/日志） |
| **`tree_verified` / `verifier_receipt_md` / `verified_review_id`** | 异步回写列（封存锁豁免） | `library_verifier`（Stage 2） | 常规有效稿件获颁 `VERIFIED_IN_TREE` 时原子回写 `[✅ Tree-Verified]` 徽章与回执至源正线节点 `origin_research_node_id`；单节点多稿审稿回执经 `review_queue.origin_research_node_id` 全量聚合不覆盖 |
| **`origin_research_node_id` / `revision_round` / `revision_mode`** | 退修轨双列解耦（不递增 `generation`） | 内核派生退修叶时固化 | `parent_node_id` 在退修叶上专指代码物理承接源（第 2 轮接第 1 轮代码），`origin_research_node_id` 永久指回最初正线科研源节点，确保 `CORE L3` 与 `Tree-Verified` 金章源头归属正线节点 |

> **封存不可变锁的精确豁免**：节点一旦封存（`briefing_sealed_at IS NOT NULL`），数据库触发器 `trg_nodes_lock_sealed_handoff` 永久锁死 `about_md / topics_json / readme_md / explorer_summary_md / headline_summary / bound_obs_ids_json / candidate_rel_path`，**同时显式豁免 `tree_verified / verifier_receipt_md / verified_review_id`**，确保异步盲审结束后能够零报错回写树内验真徽章。

### 3.2 `pull_lineage` 四模式（类 GitHub 索引与检出）

探索者、伴随导师与宏观治理只读沙箱角色统一通过 [`pull_lineage`](../../greatwall-v6up/core_python/mcp_server/control_plane/lineage_repo_view.py) 读取谱系（普通分支探索期 `0%–85%` 物理禁止跨树 `pull_lineage`，跨学派知识复用走中央图书馆公开 `CORE L3` 胶囊与专题综述；跨树合体树全代特许传入双亲 `family_id`；进入脉冲研讨会后，封存一线探索者的只读 Fork、2 位跨界客座理论学者以及三席独立旁观算力官在各自只读工作区内统一享有全院跨树只读 `pull_lineage` 与本地 Clone）：

1. **`mode="tree"`（`< 10 KB` 类 GitHub 缩进式多叉演化树图、主线前沿池与独立退修轨）**：
   - Python 实时将整棵学派树编译为紧凑 Markdown 仓库主页：顶部呈现不可变 `mechanism_signature`、`orthogonal_contrast` 与 `latest_tree_mandate_md` 战略聚焦，下方 `## 多叉演化树图` **物理过滤 `is_revise_leaf = 0`（仅展示正线科研演化树）**，各代节点直接挂其真实归属徽章（`[🏆 CORE L3-###]`、`[✅ Tree-Verified]`、`[📌 headline]`、`[❌ Scoped-Failure]`、`[🚧 EXPLORING]`）、`#topics`、一句话 `About` 与可检出 `Packages`；
   - `## 待挖前沿池` 仅列主线 `OPEN` 工单（排除 `REVISE_MANUSCRIPT`，最多 20 条）；下方单列 **`## 稿件退修轨 (Revision Track)`** 展示退修队列与退修叶状态，以及该树待决 `UNTESTED` 夜科学假说；**在 `< 10 KB` 预算下优先折叠远祖历史行，硬保障全部 `OPEN` 工单 `lead_id` 与待决夜科学假说永不被尾部截断**；
   - 每次节点交班 `push` 或研讨会清池时自动随表刷新，无需大模型手工维护，即使演化至 20–30 节点依然清晰无截断。
2. **`mode="readme"`（单节点微仓库干净主页）**：
   - 投影指定 `target_node_id` 的完整 `about_md`、`topics`、`readme_md`、关联 `lineage_dead_ends`、正式 `[Obs-###]` 记录、盲审 `verifier_receipt_md` 与 `packages` 清单，**100% 物理剥离数据库运维脏列**。
3. **`mode="filter"`（按底层机制标签跨分叉筛选）**：
   - 传入 `topic`，一键筛出本树（含已剪枝或旁系分叉）所有关联该机制的正向节点与失败死胡同，避免重复踩远祖或叔伯分支早就踏过的坑。
4. **`mode="checkout"`（按需独立拷贝历史微仓库至本地工作区 `.greatwall_donors/<nid>/`）**：
   - 探索者与未封存配对期伴随（含 `0% PRE_SPAWN` 预备桌面）将目标不可变微仓库独立拷贝至本地可写 `.greatwall_donors/<nid>/`（自由运行与修改，远端原件物理不可变）；
   - 研讨会客座学者与三席算力官（落盘至专属只读工作区 `conference_sandboxes/<conf_id>/.greatwall_donors/<nid>/`）以及封存一线参会只读 Fork（落盘至原只读工作树 `.greatwall_donors/<nid>/`）以只读副本检出任意封存节点源码与原装 `README.md`，直接用原生 `read / glob / grep` 核查，彻底消除 MCP 搬运长文件妥协。

---

## 第 4 章：统一空白工作台、伴随 `PRE_SPAWN` 按需 `Clone` 与退修纯叶子装配

检查一次交接时，先从空白桌面倒推下一代如何复现。tree 找到分叉，readme 确认假设和适用范围，filter 缩小主题，checkout 取回文件。这里的 Push 指伴随选取资产后由内核封存，Clone 指生成工作副本。节点本地 Git 用于对比工作进度，没有中央远端，不能用远端提交次数衡量交接质量。

例如“发现即锁定”的算法被一个三点图否定，主页应写出两条路径、严格的距离差、失败发生的那一步和允许重新松弛后尚未解决的复杂度。保留最小输入与可复现实现，剔除噪声日志和重复父本。没有可靠新方向时显式交空前沿即可，兄弟节点仍可继续。


遵循 **The Bitter Lesson** 与「远端不可变原件 × 本地自由工作台」第一性原理，[`tree_worktree_prep.py`](../../greatwall-v6up/core_python/mcp_server/control_plane/tree_worktree_prep.py) 彻底废除系统越俎代庖自动盲扫 `tools/*.py`、历史硬链接只读抽屉与五套碎片化预拷贝特判，将全部 6 类派生场景收束为极简统一模型：

| 派生类型 | 内核开局桌面 | 新一代全新伴随（`0% PRE_SPAWN`）自主策展 | 探索者上岗后 |
| :--- | :--- | :--- | :--- |
| **1. 初代种子** (`Gen 1 PURE / HUMAN_SEEDED`) | 洁净空白工作台 + 只读 `inputs/` | 无历史祖先可拉，直接写开局战略寄语 | 从第一性原理自由开写；人类点播可动用总预备队槽位 |
| **2. 顺延深挖** (`EXTEND`) | 洁净空白工作台 + 只读 `inputs/` | 读演化树与父 `README` 后，自主决定是否调用 `pull_lineage(checkout)` 将父微仓库（或更优祖先）独立拷贝至 `.greatwall_donors/<nid>/`，并在寄语中写明路径 | 本地副本完全可写，可直接改造运行、推倒重写，或 `0%` 起随时自拉本树任意节点 |
| **3. 回溯分叉** (`BACKTRACK_BRANCH`) | 洁净空白工作台 + 只读 `inputs/` | 按需 `checkout` 历史锚点微仓库；若 `clean_slate=True` 或旧架构已证伪则刻意留白避免锚定 | 轻装重起或基于本地可写副本迭代 |
| **4. 同树对称内融** (`INTRA_MERGE`) | 洁净空白工作台 + 只读 `inputs/` | 依据 `PRE_SPAWN` 结构化 `merge_donors` 平等将各供体微仓库各自 `checkout` 至独立 `.greatwall_donors/<nid>/`（零主从偏袒） | 双方本地可写副本平等呈现，自由综合改造 |
| **5. 跨树对称合体** (`SYNTHESIS_MERGE`) | 洁净空白工作台 + 只读 `inputs/` | **全新中立伴随**享有 `TIER_2_SYN`，平等读双亲两棵树并 `checkout` 双亲核心微仓库（及按需 `get_library_entry` 预拉双亲 `CORE L3`）；**全生命周期（`Gen 1, Gen 2+`）永久继承 `SYNTHESIS` 血统不断奶**，支持借槽归还 | 双亲副本平等可写，全代持续保留双亲溯源与 `CORE L3` 权限 |
| **6. 盲审退修任务** (`REVISE_MANUSCRIPT`) | **唯一由内核直接还原的轻快特例**：完整原样拷贝原送审冻结快照（可写）+ 生成含 `claims_to_verify / revision_requests / reviewer_comment_md` 的 `REVISION_TASK.md`，并在 `init_spawn_guidance` 中附学派 `latest_tree_mandate_md` 精炼摘录 | 跳过 `PRE_SPAWN / 37% / 62%`（仅修完后拉起极简收尾伴随核对重投，UI 标为「退修极简收尾」） | 精准外科手术消解 1–3 条硬伤后即自然收口重投 |

> **前辈研讨会《结账手记》的本地只读投影（严守 View + Clone，零 50 KB Spill 反哺到树）**：
> 当上一波脉冲研讨会落幕、本树（或跨树合体树的双亲两棵树）派生新一代探索节点并进入 `PRE_SPAWN` 时，内核通过 `wave_poster_state.project_wave_checkout_notes_to_worktree` 自动将本树/双亲全部亲历者在两场学术会写下的**完整无损《结账手记》**投影为工作台本地只读文件 `.greatwall_donors/_wave_<W>_checkout_notes.md`。`get_companion_context(PRE_SPAWN)` 的 MCP JSON 返回体本身绝不塞入数万字全文，仅返回轻量目录索引（`session_no / node_id / family_id / post_no / chars / 220 字摘要`）与该本地相对路径（`latest_wave_takeaways.checkout_notes_rel_path`）。伴随导师按需用原生 `read` 翻阅完整手记，把会议中暴露的反常现象、核心分歧、死墙复活条件与跨树接口真正写进开局医嘱并告知探索者桌面入口，彻底兼得“跨代信息零截断”与“永不触发 DSH 50 KB Spill”。
>
> **本地轻 Git 工作台（路线 B+）× 写锁外单次自主 `Push` 快照 × Post-Seal GC**：
> 1. **单节点本地轻 `git init` 与防污染 `.gitignore`（零中央裸库、零 `origin`）**：工作树开局装配完毕后，若本机存在 `git`，内核仅在该节点自己的 `worktrees/<node_id>/` 内初始化本地 Git 仓库（`.gitignore` 默认屏蔽 `inputs / tools / .greatwall_* / __pycache__ / runs`，彻底阻止 `git add -A` 把仪器科脚本反复打进 `.git`）并提交初始基线 Commit，**绝不配置任何 `remote`**；只读公共输入与公共仪器统一收口 `inputs/`（取消 `tools/shared_probes/` 双份重复拷贝），工作区原件与节点只读副本独立拷贝，以免同卷硬链接共享只读属性，或后续修改原件改变既有输入。大数据需按同时在用的工作树数量估算占用；
> 2. **跨路径指纹去噪清单、跨父代目录级 Diff 与 Post-Seal GC**：`worktree_inventory` 对比父节点快照 SHA-256（支持跨路径识别标注 `UNCHANGED_COPY_OF:<parent_rel>`，叠加本地 `git status` 标注 `[NEW] / [MODIFIED] / [UNCHANGED]`）；85% 交班封存时，伴随自主核定 `curated_packages`（解除 `MEASURED` 强绑官方 `Obs` 与脱节 `artifact_dirty_since_last_obs` 硬锁），内核在写锁外一次性铸造不可变快照 `snapshots/<node_id>/`、计算跨父代目录级 Diff，并在快照校验落盘后自动执行 `cleanup_worktree_post_seal` 清理工作树临时垃圾，稳健遏制磁盘膨胀。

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
    COMP->>DB: save_spawn_guidance (双轨战略寄语 <=600字倡导, active_claim_md)
    HOST->>EXP: 注入本题完整判据 question_goal_md + 工具/插件名录 + 外藏 [R###] + 演化树 + 导师寄语

    Note over HOST,DB: 阶段 1：0%–37% 独立深思净室 (TIER_0)
    EXP->>DB: 独立推演写码、pull_lineage、调用开放科研工具/插件 [Obs-###]
    Note right of EXP: 0–37% 调 get_library_overview 温和裁剪不报错<br/>(仅见题面、工具插件名录、外藏 [R###]，隐藏他树 L3/L2/综述 防早期锚定)

    Note over HOST,DB: 阶段 2：37% REFLECT_37（外部专家双镜头苏格拉底问诊）
    HOST-->>EXP: 水位 >= 37% 触发只读静默锁 (REFLECT_37)
    HOST->>COMP: resume 伴随 (mode=REFLECT_37)，内核 RNG 从 S01–S11 抽 2 维镜头（内置 worktree_inventory）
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
    Note over COMP,DB: briefing_sealed_at 落盘，触发器永久锁死微仓库正文；<br/>默认每场从封存探索者独立只读分叉，伴随在下一代开局查阅结账手记
```

### 5.1 为什么是 `0% → 37% → 62% → 85%`？（三段匀称比例 `37% : 25% : 23%`）

- **有效窗口锚定 `360,000` tokens**（`W = min(360000, 模型物理窗口)`）：避免超长会话注意力腐化；
- **开局 `0%` 单题完整注入与学派承诺期守夜**：直接读取 `subproblem_runtime_state.question_goal_md` 完整单子题定义，绝不对多题总契约做截断腰斩；初代（`Gen 1`）或本树尚未真正实现并实测过其核心正交范式（`orthogonal_contrast`）前，伴随导师在 `PRE_SPAWN` 必须护航探索者直面本学派核心机制构造最小原型，严禁命其先绕去做他派基线；
- **`37%` 博导元反思与跨平台无损轨迹投影（借鉴 *The Station*）**：
  - 不设 `evalCount >= 1` 限制，纯数学理论推导节点同样准时在 `37%` 获得反思与全馆解锁；
  - 无论运行在 DSH 宿主（`blackbox_projection.js`）还是无头 ACP 多 Harness 底座（`core_python/runtime/trace_projection.py`），系统都会在检查点将探索者至今的完整思考流、工具调用与工具输出正文统一投影为工作台文件 **`.greatwall_trace/INDEX.md`（带精确行号的紧凑目录）+ `.greatwall_trace/trace.md`（三级标题 `### Thinking` / `### ToolCall` / `### ToolResult` 无损正文）**，并随 37% 首轮 `User Message` 推送目录给伴随导师按行号精准抽读（既保住伴随固定精简顶部 System Prompt 的 95%+ KV Cache，又避免一次性读全本撑爆上下文）；
  - 内核 RNG 从完整深度还原版 [`meta_reflection_categories.yaml`](../../greatwall-v6up/core_python/prompts/meta_reflection_categories.yaml) 的 11 大博导反思维度（`S01–S11`，单次仅随机抽 2 维入窗约 `3 KB`，既厚实又不撑上下文）中抽取 2 个不同维度，伴随以**温和但直击本质的博导视角**（废除冷酷审稿人错位人设与 `450` 字限制）与探索者开展 **1–2 轮**（最多 3 轮硬顶、单轮倡导 `<= 1,500` 字）自然苏格拉底对话，同步核对立树正交基因防止未试先逃，解锁全馆 `TIER_2`；
  - 解锁全馆后秉持 **「校准而非跟风（Calibration, Not Herding）」**：先扫轻索引，再显式 `get_library_entry` 将目标条目独立拷贝（本地可写）进 `.greatwall_library/<ID>/` 用原生 `read / grep / import` 按需取用与本地实验改造，同时坚守本学派核心正交视角。
- **`62%` 双拍夜科学休假（Night Science · 27+3 全中文题库与动态工具热挂载）**：精准落在 `37%` 与 `85%` 的黄金中点，按双拍节奏运行——Turn 1（`HOLIDAY_BUFFER`）切入只读且**物理锁定 `submit_holiday_bet`**（DSH 侧由沙箱守卫拦截、ACP 侧由权限回调物理阻写与静态工具表返回 `LOCKED`），结合 27 张探索者启发卡（`holiday_prompts.yaml` id 1–27，另附 3 张导师卡 id 28–30，共 30 条）先无功利放空审视主线假设；Turn 2（`HOLIDAY_52`）解锁 `submit_holiday_bet`（支持 `notifications/tools/list_changed` 动态热挂载或静态声明双锁放行），凝练单一干净的可证伪猜想落盘后立即恢复写权，并在恢复写码的首条续推提示中轻提按需扫一次 `get_library_overview` 对拍最新边界；
- **`85%` 双拍传灯仪式（`HANDOFF_SEAL` · 优先级高于 `holidayDue`）**：
  - 废除精确小数催命横幅，改用粗粒度相位横幅与 `>= 82%` 实时防空转安全阀；**时序上硬保障 `HANDOFF_SEAL` 优先级高于 `holidayDue`**，杜绝 85% 触顶时被未跑的 62% 夜科学抢跑截胡；
  - **只读相位物理豁免时钟看门狗**，并分两拍完成传灯——Turn 1（终生自省）引导探索者先切换为导师视角复盘这一代的机理、盲区、未竟 `open` 与夜科学线索；Turn 2（导师落墨）正式写出四栏科研遗嘱（仅取本轮新增消息切片，空回复干净补发 1 次）；
  - 伴随在 `get_companion_context(HANDOFF_SEAL)` 中拿到 `< 4 KB` 分层清洁清单 `worktree_inventory`（含跨路径 `UNCHANGED_COPY_OF` 去噪），自主核定 `curated_packages` 落盘唯一 `README.md` 与不可变快照 `snapshots/<node_id>/`，随后内核执行 `cleanup_worktree_post_seal` 清理工作树冗余临时文件。

---

## 第 6 章：前沿排班品味宪章、`0..2` 零凑数弹性池与退修纯叶子隔离

### 6.1 导师前沿排班品味校正权与 `priority` 四档标尺

在真实深代长跑中，一线探索者经常陷入“局部完美主义洁癖”——明明刚刚确立了一个直击原题瓶颈的高杠杆新机理，交班时却把“查清少数边角样本失配、收紧次要常数、修补外围辅助脚本”排在第 1 位，而把“兑现刚握住的核心机理”排在后面。

为此，系统明确赋予伴随导师在 `submit_node_handoff` 提交 `proposed_frontier_leads` 时的**品味校正权与统一四档 `priority` 标尺（大数优先，伴随自拟前沿内核硬夹紧 `[1, 100]`）**：

| `priority` 区间 | 档位名称 | 适用范围与红线 |
| :---: | :--- | :--- |
| **`85–100`** | **主攻突破档** | 直接冲击原始科学目标核心瓶颈，或乘胜兑现本代刚确立的高杠杆机理钥匙（严禁授予纯元审计、流程校验或局部边角修补） |
| **`60–84`** | **承重引理与合流档** | 证明关键承重中间引理、成熟同树对称内融（`INTRA_MERGE`），或针对有效 `target_review_id` 的盲审硬伤退修（伴随默认兜底优先级 `75`） |
| **`35–59`** | **局部收紧档** | 次要边界收紧、局部样本失配归因或常规消融补点 |
| **`1–34`** | **低优备选档** | 远景构想或低优先备查支线 |

**伴随交班「`0..2` 零凑数」纪律与弹性前沿缓冲池（面向大规模多线并行）**：
- 伴随在 `HANDOFF_SEAL` 可通过 `pull_lineage(mode="tree")` 一眼看清本树全部现有 `OPEN` 工单避免重复造单；`proposed_frontier_leads` 彻底废除“每代硬凑高/中/低 3 条”的八股，改为按实填报 **`0..2` 条**：只有一个明确主攻方向就只写 1 条，若本支路确已走完或被实证证伪可直接传 `[]`（内核尊重显式空数组，绝不强塞兜底工单）；
- 废除 `tree_frontier.py` 原死板 `Top-5` 静态截断，改为随树配额弹性缓冲上限 `max(12, slot_quota * 6)`，将过时/误吹高优旧单的语义淘汰与重排权干净交还研讨会算力区的 `MANAGE_FRONTIER_POOL`！

### 6.2 独立稿件退修轨（`REVISE_MANUSCRIPT`）：双模式（修 `FIX` / 捞 `SALVAGE`）纯叶子与三暗道隔离

> **核心边界重申**：**纯叶子限制（Dead-end Leaf）仅绑定在 `lead_kind == 'REVISE_MANUSCRIPT'`（盲审退修轨任务，建节点时固化 `is_revise_leaf = 1`、`origin_research_node_id`、`revision_round`、`revision_mode`，不递增 `generation`），绝不限制总预备队槽位（`is_human_reserve = 1`）！** 全院采用 Parse 0 全显式落库的三桶并发槽位模型（`max_concurrent_workers` / `human_reserve_slots` / `max_revise_per_family`）。

对于 `lead_kind == 'REVISE_MANUSCRIPT'` 退修轨任务，按 `revision_mode` 清晰分为两类，共用独立退修专员提示词 `reviser.md` 与纯叶子隔离：

1. **轻快启动、`claim_id` 精确对照与独立退修专员**：
   - 自动恢复原送审冻结快照（或前任中断退修工作树）并生成内联 `claims_to_verify`（带 `C1/C2/C3` 逐条对照）、`revision_requests`（或 `salvage_target_md`）与审稿人总评的 `REVISION_TASK.md`，挂载专属轻快 `reviser.md` 系统提示词；
   - 跳过 `PRE_SPAWN` 与 `37%/62%` 强推循环，修/捞完后由极简收尾伴随核对重投；退修转正入 `CORE L3` 或 `Tree-Verified` 时，数据库源头将金章与 `author_node_id` 归属回 **`origin_research_node_id`（最初正线节点）**，且祖先退修转正后在下代正线 `PRE_SPAWN` 自动透出只读复用提示；
2. **三条谱系污染暗道与跨轨引用物理封死**：
   - 退修叶物理不渲染入 `## 多叉演化树图`（单列于 `## 稿件退修轨`），非 `REVISE_MANUSCRIPT` 工单引用 `is_revise_leaf = 1` 节点一律 Fail-Closed 拦截；
   - 物理封禁派生主线前沿、阻塞整棵树与入席研讨会；
3. **双模式精确路由与三态收口**：
   - **模式 A（修 `revision_mode='FIX'` · 源自 `NEEDS_CRITICAL_FIX`）**：`CORE_L3` 最多 2 轮、`TREE_VERIFIED` 最多 1 轮；重投传 `revises_review_id` 继承 `manuscript_lineage_key` **跳过 Stage 1 直通 Stage 2**；主动空手放弃沉 `[L2]` (`UNRESOLVED_OBJECTION`)；
   - **模式 B（捞 `revision_mode='SALVAGE'` · 源自 `REFUTED` + `salvage_target_md`）**：最多 1 轮（禁二次套娃打捞）；退修专员剥离被击穿主命题重写独立局部引理短稿，重投时内核写入 `salvaged_from_review_id`、新开独立 `manuscript_lineage_key` 并**强制重走 Stage 1 重新定档与提炼新 `claims_to_verify`**；因母稿主命题已写过 `[L2]`，主动空手放弃时优雅收口**严禁重复写 `[L2]`**；
   - **被动中断续修**：任一模式遭遇进程崩溃或被动中断，均允许继承 `revision_mode` 与 `origin_research_node_id` 原路续修至多 1 次。

---

## 第 7 章：交班正交双决定、开放悬赏备忘池与「单树杈 vs 整棵树」粒度律

节点到达 `HANDOFF_SEAL` 时，伴随导师在 `submit_node_handoff` 中做出两项**完全正交、互不阻塞**的决定：

1. **决定 A（谱系演化去向 `tree_next_action` 与「归档权不下放」铁律）**：
   - **`CONTINUE`**：按实写入 **`0..2` 条**下一步前沿（`EXTEND / BACKTRACK_BRANCH / INTRA_MERGE`，绝不凑数；显式传 `[]` 表示本支路已走完或证伪，若导致本树无在跑主线且无剩余 `OPEN` 主线工单，自动将本树 `slot_quota` 降为 `0` 进入可逆休耕待命）；同时可选通过 `open_problem_ideas` 向开放悬赏备忘池登记非阻塞开放构想（默认 `gap_tier = 'NON_BLOCKING'`）；
   - **`WAIT_FOR_LEMMA`**：仅挂起**当前这一条树杈**，并将卡住它的科学前提写入 `open_lemma_gaps`；
     - **开放悬赏备忘池分级制度**：一线交班写入的缺口默认归入 `NON_BLOCKING`（开放备忘，供全院跨树参考而不强锁树态）；唯有经算力终裁官（旧模式为主席）`MANAGE_LEMMA_GAP` 升格、组合终核（`COMPOSITE_FULL_GOAL`）缺胶水引理或人类/总控显式批示的定理级缺口才获颁 **`LOAD_BEARING`（承重缺口）**；
     - **「单树杈 vs 整棵树」粒度律**：只有当全树既无其他在途铲子、也无其他 `OPEN` 前沿时，整棵树才转为 `BLOCKED`；
     - **正门队列唤醒**：一旦他树新 `CORE L3` 核销该承重缺口，内核彻底摒弃旁路复用旧目录，而是向对应学派树写入高优正门前沿 `add_frontier_lead(created_by_source='gap_fulfilled', priority=240)` 并由 `reconcile_tree_frontier_spawns` 按槽位守恒建洁净新工作树点火唤醒；
   - **`CONCLUDE`**：终结**当前这一条树杈**；**归档权严守归研讨会与人类（绝不下放给单节点伴随！）**——即使本树已无其他在途主线与剩余 `OPEN` 主线前沿，单节点伴随也**绝不自动触发永久 `ARCHIVE_FAMILY`**，统一仅自动将该树主线 `slot_quota` 降为 `0`（进入可逆休耕待命态，完整保留资产与异步退修短槽资格），待研讨会算力区统筹去留；若整个子题所有活跃树均已自然挖空休耕（`sum(slot_quota) == 0` 且在途主线为 `0`）且本子题在途盲审队列与退修短槽均已落定（若仍有在途审稿或退修叶则等待其结案/放弃重投后立即复查），内核自然直接召开正常波次研讨会共议下一步算力远征！
2. **决定 B（学术异步送审 `manuscript_submissions`）**：
   - 支持提交 `0~N` 篇独立论文包（自包含 `papers/<slug>/` 目录，或纯理论无目录的 `claim_and_proof_md`）；
   - 凡本节点挂载过的 `.greatwall_library/<L3-ID>/` 胶囊自动并入引用审计集；
   - **默认非阻塞**：投稿立刻异步入颠倒双盲审 Stage 1 队列，原学派树不停工继续演化下一代。

---

## 第 8 章：跨树信息隔离真值表（单代探索 vs 合体全代 vs 参会态）

以节点微仓库封存时间戳 `briefing_sealed_at` 为不可逆物理分水岭，全院跨树拉取权限严格服从以下权限真值表：

| 角色 × 运行态 × 节点类型 | 权限档位 | 本树 `pull_lineage` | 工具手册与外藏 `[R###]` | 避坑雷达 `[L2]` | 本树条目与显式 `requires` | 外树 `CORE L3`、全馆轻索引与多篇专题综述 `[SURVEY-###]` |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`explorer` · 纯血 / 人类点播 `0%–37%`** | `TIER_0` | 允许 | 允许 | 温和隐藏 | 允许显式前置 | `get_library_overview` **温和裁剪不报错**（仅给题面、工具名录与外藏）；`query / entry` 物理硬锁外树 L3/L2/综述 |
| **`lineage_companion` · 日常态未过 `37%`** | `TIER_1` | 允许 | 允许 | 允许 | 允许 | 物理硬锁外树正向 `L3` 与跨树综述 |
| **`explorer` & `lineage_companion` · 跨树合体树（全代不断奶 `Gen 1, Gen 2+`）** | `TIER_2_SYN` | 允许（含双亲树） | 允许 | 允许 | 允许 | 永久放行双亲在役 `CORE L3` 与双亲胶囊/源码只读检出，37%+ 解锁全馆 |
| **`explorer` & `lineage_companion` · `37%–85%`** | `TIER_2` | 允许 | 允许 | 允许 | 允许 | 全面只读开放（全馆轻索引、独立可写本地 Clone 胶囊、`SURVEY-###` 专题综述按需 pull、可发起按需专题综述） |
| **`explorer`（封存参会只读 Fork）或兼容态 `lineage_companion` (`briefing_sealed_at IS NOT NULL`)** | `TIER_CONF` | **全院跨树只读允许（含 `checkout` 落盘 `.greatwall_donors/`）** | 允许 | 允许 | 允许 | **全馆只读本地 Clone 开放（`.greatwall_library/` + 原生 `read/glob/grep`）；宿主物理卸载全部写与终端工具，仅保留查馆、跨树只读检出、分批读帖与海报/逛摊/结账发言权** |
| **客座理论学者 / 独立算力顾问 / 算力终裁官（复用 `conference_chair` 只读底座）** | `TIER_CHAIR` | **全院跨树只读允许（`checkout` 落盘专属只读沙箱 `conference_sandboxes/<conf_id>/.greatwall_donors/`）** | 允许（含只读 `inputs/` 与 `.greatwall_lineage/` 全量演化树） | 允许 | 允许 | **全馆只读本地 Clone 开放（`.greatwall_library/` + 原生 `read/glob/grep`）；零写、零终端、零 push；按阶段精确裁剪工具子集** |

---

## 第 9 章：源码模块映射与 `v0.5.0` 代码对齐清单

### 9.1 后勤与谱系工程核心源码锚点

| 职责域 | 精确源码文件 | 核心入口 / 关键对象 |
| :--- | :--- | :--- |
| **类 GitHub 微仓库渲染与 `pull_lineage`** | `core_python/mcp_server/control_plane/lineage_repo_view.py`<br>`core_python/mcp_server/tools_explorer_pull.py` | `execute_pull_lineage`（`tree / readme / filter / checkout`）、`render_family_tree_markdown` |
| **统一空白工作台、本地手记投影与伴随自主 Push** | `core_python/mcp_server/control_plane/tree_worktree_prep.py`<br>`core_python/mcp_server/control_plane/workspace_sync.py`<br>`core_python/mcp_server/control_plane/wave_poster_state.py`<br>`core_python/runtime/trace_projection.py` | `prepare_node_worktree`、`copy_tree_clean`、`REVISION_TASK.md`、`backup_retained_candidate_snapshot`、`project_wave_checkout_notes_to_worktree`（`.greatwall_donors/_wave_<W>_checkout_notes.md`）、`export_acp_trace_to_worktree`（`.greatwall_trace/{INDEX.md, trace.md}`） |
| **学派树前沿池、退修短槽与公平派发** | `core_python/mcp_server/control_plane/tree_frontier.py` | `add_frontier_lead`（弹性缓冲 `max(12, slot_quota*6)`、`[1, 100]` 夹紧）、`reconcile_tree_frontier_spawns`（总预备队独立记账不挤占主线槽）、`resolve_library_access_tier` |
| **伴随导师全周期与交班封存** | `core_python/mcp_server/tools_companion.py`<br>`core_python/mcp_server/tools_companion_handoff.py`<br>`core_python/mcp_server/tools_companion_handoff_helpers.py`<br>`core_python/mcp_server/control_plane/worktree_inventory.py` | `get_companion_context`（`PRE_SPAWN` 懒投影本地结账手记并返回轻量目录）、`save_spawn_guidance`、`record_reflection_and_unlock_pull`、`submit_node_handoff`（`0..2` 零凑数、单树挖空仅休耕不下放归档权）、`summarize_worktree_inventory`（`<4KB` 预算折叠） |
| **单代节律编排、时钟与角色宪章** | `dsh_plugin/lib/pair_lifecycle.js`<br>`dsh_plugin/lib/clock_and_turn_gap.js`<br>`core_python/prompts/meta_reflection_categories.yaml`<br>`core_python/prompts/companion_pre_spawn.md`<br>`core_python/agents/explorer.md` & `lineage_companion.md` | `driveExplorerCompanionPair`、四段时钟与退修纯叶子轻快收口、`S01–S11` 反思题库 |

### 9.2 现行代码基线与 `v0.5.0` 对齐清单

> [!NOTE]
> **现行 `v0.5.0` 已对齐说明**：
> 1. **跨平台无损轨迹投影与双模夜科学门禁全数实机验真**：`core_python/runtime/trace_projection.py` 将 ACP 思考流与工具输出正文统一投影为与 DSH 同构的 `.greatwall_trace/{INDEX.md, trace.md}`；`62%` 双拍夜科学同时支持 `notifications/tools/list_changed` 动态热挂载（OpenCode）与 `static_holiday_declaration` 静态双锁（Codex 25 秒 100% 验真，兼保 KV Cache 与非 `HOLIDAY_52` 物理 `LOCKED`）；
> 2. **会议成果无损反哺到树（回归 View + Clone）**：`PRE_SPAWN` 在伴随调用 `get_companion_context` 时按需懒投影本树（合体树为双亲）前辈的两场《结账手记》至工作台 `.greatwall_donors/_wave_<W>_checkout_notes.md`（已在 Test C Wave 2 双新节点 2/2 实机验真落盘），接口仅返轻量目录与路径，彻底根绝 50 KB Spill；
> 3. **高品味提示词二分重铸与双拍认知节律（`v0.5.0-alpha.3`）**：全仓完成「上篇朴素学术品味（0 工具名 / 0 括号大字报 / 0 硬命令墙）× 下篇物理边界与工具心智地图」重铸，统一 `explorer.md`、`lineage_companion.md` 与 3 份保 KV Cache 伴随阶段任务书（`PRE_SPAWN / REFLECT_37 / HANDOFF`）及 30 条全中文夜科学题库（27 探索者 + 3 导师）和 11 维元反思题库（融入“思考-结果配对”观察法）；`62%` 双拍夜科学、`85%` 双拍清醒交班以及 `37%` 反思第四态 `PIVOT_CONSTRUCTIVE_BET` 均已在 DSH、Antigravity G3、Codex 与 OpenCode 跨宿主实战中跑穿；
> 4. **Git 路线 B+ 卫生、正线/退修双列解耦与幼苗保护期兑现**：`.gitignore` 屏蔽只读挂区与临时缓存，封存自动 Post-Seal GC；`pull_lineage(tree)` 在 `< 10 KB` 预算下硬保底不截断 `OPEN` 主线工单与待决夜科学假说；新开树与跨树合体树统一兑现 **2 波幼苗保护期**；夜科学内部阶段枚举名继续沿用 `'HOLIDAY_BUFFER'` 与 `'HOLIDAY_52'` 以保持向后兼容。
