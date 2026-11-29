# GreatWall Agent 后勤与谱系工程架构说明（Logistics & Lineage Engineering）

> **适用版本**：GreatWall Agent `v0.3.3`  
> **文档定位**：本文从零前提视角完整拆解 GreatWall Agent 的**后勤与谱系工程（Logistics & Lineage Engineering）**。本子系统直接管辖一线科研生产的两大核心机制：**① 多游标学派谱系树（Multi-Cursor Lineage Tree）**——将作为知识容器的“只追加学派树（Append-Only DAG）”与作为算力游标的“并发铲子配额（`slot_quota`）”解耦，支撑从 3 槽位精耕到 64 槽位大规模并发无冲突运行；**② 单代认知节律与双角色接力**——`explorer`（探索者）与 `lineage_companion`（伴随助手）如何按 `0% → 37% → 52% → 70%` 推进、如何严格切分日常态与参会态权限防止群体趋同，以及如何靠“探索者科研遗嘱 + 本树待挖前沿池（含 `gw_chief` 人工点穴）”优雅完成树内顺延、回溯分叉、`0%` 树内融合与独立论文投稿。

---

## 1. 后勤与谱系工程要根治哪六个真实痛点？

1. **“单链竹竿”与“一树一铲子”的扩展性死结**：旧架构把研究分支写死为不能回头的单链竹竿，一旦想换子方向就得找虚设的后勤总管新开分支抢全局槽位；而若限制每棵学派树只能有 1 把铲子，当算力扩展到大规模并发时，树内明明涌现出多条高价值分叉却只能排队挖到天荒地老。
2. **同一棵树多把铲子并发时的信息矛盾、抢活撞车与看板串台**：若多把铲子共享可变目录、同时进 `0%` 盲抢同一条前沿线索、按旧 `branch_id` 盲取最新看板，或在祖先假设已被兄弟铲子证伪时浑然不知，就会互相覆盖文件、重复挖坑或空烧算力。
3. **纵向家传失忆 vs. 横向 `0%` 早泄趋同的双重错位**：一方面，若锁住 `0%` 查询本树历史图谱的权限或快照误删 `papers/runs` 目录，后代就会在 `0–37%` 反复重踩自家老坑；另一方面，若允许纯血树的伴随助手在未过 `37%` 的日常态里通读外树正向 `L3` 写进行前看板，探索者的 `0–37%` 独思破题期就会瞬间破功，引发全院趋同坍塌。
4. **预设“嫡长子主脉”与“六级分诊屎山”的僵化绕路**：真实科研中往往不起眼的侧枝突然破局成为新重心，根本不存在事先钦定的“主脉”；旧版 `LEVEL_1~4B` 六级分诊把树内延续、代码修补、学术投稿与跨树保护搅成一锅粥，还用脆弱的 Python 字数/状态判断替代科学直觉。
5. **交班记忆与论文起草抢字数、微观双角色权责不清**：若让 `70%` 交班框同时充当谱系笔记与投稿正文，或混淆“唯一有写文件权的探索者”与“只读质检员伴随助手”的分工，就会产出几百字空壳论文与残缺交班。
6. **死树复活与单枝连坐整树漏洞**：若拓扑查询漏判休眠态或已归档树，刚被淘汰的死树会被误当“缺编”复活；反之，在多铲子树下，若单把铲子卡在引理上就把整棵树连坐封死，又会冤杀同树正在健康推进的兄弟树杈。

---

## 2. 核心拓扑：只追加学派谱系树（DAG） × 动态并发铲子（`slot_quota`）

### 2.1 树是不可变知识容器，铲子是弹性算力游标

GreatWall 将每个子题下的探索空间组织为若干棵数学思想正交的**学派谱系树（`method_families`）**，每棵树分配一个可由《研讨会公报》或人类授权 `gw_chief` 动态调整的**并发铲子配额 `slot_quota = k_i`**（默认 $1 \sim 3$ 把，所有活跃树满足 $\sum k_i \le M$，其中 $M$ 为子题最大并发活跃铲子上限 `max_active_branches`）：

```mermaid
flowchart TB
    subgraph TREE_A["学派树 A：代数不变量派 (method_family · 当前配额 k_A = 2 把铲子)"]
        N0["node_0 (已完成 · 不可变只读快照)"]
        N1["node_1 (已完成 · 不可变只读快照)"]
        N2["node_2 (已完成 · 死胡同已探明)"]
        C1["🔨 活跃铲子 1: node_3\n独立目录 worktrees/node_3/\n原子预认领占坑: 攻克奇异边界引理"]
        C2["🔨 活跃铲子 2: node_4 (自 node_0 回溯分叉 + 吸收 node_2 局部经验)\n独立目录 worktrees/node_4/\n原子预认领占坑: 测试对偶紧界构造"]
        N0 --> N1 --> N2
        N1 --> C1
        N0 -->|"parent_node_id 精确回溯底座"| C2
        N2 -.->|"0% 树内融合边 (INTRA_TREE_MERGE)"| C2
    end
    FRONTIER["本树待挖前沿池 (tree_frontier_leads)\n• OPEN: 修补退修稿 rev_04 / gw_chief 人工点穴 (priority=300)\n• CLAIMED by node_3 / node_4"]
    TREE_A <--> FRONTIER
```

### 2.2 四项并发工程原语：让树内 $k_i$ 把铲子零冲突协同

1. **物理磁盘按节点独立隔离（永不共享可变 Worktree）**：树上每个已完成节点都是冻结在 `$PLUGIN_DATA/.../snapshots/<node_id>/` 的**不可变只读快照**；每把正在运行的活跃铲子都在自己专属的 `worktrees/<node_id>/` 目录中从选定的结构父节点（`anchor_node_id`）快照检出开工，多把铲子物理零写冲突。
2. **单写者“原子预认领”+ 在途占坑声明（`active_claim_md`）防撞车**：
   - **杜绝并发 `0%` 抢同一任务**：调度器在拉起新节点 `PRE_SPAWN` **之前**，先在 Python 单写者事务内按 `(priority DESC, created_at ASC)` 将本树最高优的一条 `OPEN` 前沿点原子置为 `CLAIMED`，并将其 `goal_md` 预填入新节点的 `active_claim_md`；伴随助手在 `0%` 写完行前看板时可进一步精炼该占坑声明。因此哪怕两把铲子同一毫秒启动，也绝不会挑中同一子任务！
3. **只追加不覆写（Append-Only DAG）**：任何铲子跑满 `70%` 封存交班时，仅向本树追加新完成节点、全树共享死胡同（`lineage_dead_ends`）与新发现的待挖前沿点（`tree_frontier_leads`），永不回头覆写历史节点。
4. **共同祖先证伪实时预警便签**：若铲子 1 在探索中严格证伪了本树某个历史节点 `node_0` 的根基假设（伴随在登记死胡同时填写 `invalidates_ancestor_node_id = "node_0"`），内核在同一事务自动向同树所有挂在 `node_0` 子树下的在途兄弟铲子发送 `DELIVER_BRANCH_NOTE` 实时预警，让兄弟铲子当场知情止损。

### 2.3 初始树冷启动与前沿池饥饿兜底规则（退役 `logistics_coordinator` 后的确定性闭环）

1. **Stage 1 与新子题解锁时的初始树建档**：
   - 立项阶段由人类与 `gw_chief` 在 `Parse 0`（`seed_families`）直接声明首批正交学派树与初始 `tree_frontier_leads(parse0_seed)`；
   - 若后续子题（如 `Q2`）在 `Q1` 收敛解锁（或被 `gw_chief` 手动提前解锁）时尚无任何活跃学派树，内核自动触发一场 **0 参会末端的冷启动研讨会直入 `ADJUDICATING`**，由 `conference_chair` 依据 `Q2` 题面与外藏 `[R###]` 调用 `OPEN_NEW_TREE` 开辟首批正交树（人类亦可随时通过 `chief_seed_branch` 直接种树）。
2. **前沿池少于配额时“宁缺毋滥”，漏填前沿时“自动顺延防断代”**：
   - 若某树配额 `slot_quota = 2`，但当前 `tree_frontier_leads` 中仅有 `1` 条 `OPEN` 任务（如新树刚起步仅有 1 个种子方向），第 2 把铲子**保持空闲不盲目硬凑派发**，待第 1 把铲子交班分化出多条分叉（或人类通过 `gw_chief` 注入新前沿）后自然补满；
   - 若伴随助手在 `70%` 选择 `tree_next_action = 'CONTINUE'` 却漏填 `proposed_frontier_leads`，内核在同一事务自动兜底生成 1 条默认 `EXTEND(anchor_node_id=当前节点)`，彻底杜绝因漏填参数导致学派树意外断代。

---

## 3. 树形两层上下文拼接与「日常态 vs 参会态」权限隔离律

### 3.1 树形结构下的两层家传记忆（从 `0%` 起对本树全通，严格按 `parent_node_id` 继承）

- **第一层：表面视图（Surface View — 恒定有界直注 `0%` 伴随）**
  1. **结构父节点精确底座**：严格按本次选定的 `parent_node_id`（`anchor_node_id`）精确读取结构父节点的行前看板、A/B 栏事实与代码模块树（**严禁按历史兼容列 `branch_id` 盲取最新行，杜绝同树左右分叉看板串台**；若本次为 `0%` 树内融合，同时挂载同树兄弟供体只读路径 `.greatwall_intra_donors/<bro_node_id>/`）；
  2. **全树全局近期动态与死胡同账本**：本树按时间最新封存的 `1–2` 个节点摘要、**全树共享的最近 12 条 `lineage_dead_ends` 明细**，以及当前同树在途兄弟铲子的 `active_claim_md` 占坑位置；
  3. **本树待办与公报/总控指引**：本树已预认领的前沿目标与其余 `OPEN` 列表、本树自产手稿已审账单与未消费退修信，以及最新发给**本树的战略委任状 `latest_tree_mandate_md` 与挂载父节点收到的点名排雷备忘 `node_takeaways`**。
- **第二层：深层谱系图谱（Deep Tree DAG — `0%` 起按需 Pull）**
  - `read_lineage_graph` 从 **`0%` 起向探索者与伴随助手全面开放**，直接返回本树完整的节点拓扑图（含分叉边、`INTRA_TREE_MERGE` 树内融合边、剪枝标记 `is_pruned` 与各节点摘要），支持按 `target_node_id` 调阅本树任意历史祖先或兄弟节点的完整记录——服务端以硬件级租户锁死 `family_id == node.family_id`（跨树偷读立报 `ERR_AUTH`）。

### 3.2 严格切分「伴随日常态」与「伴随封存参会态」的跨树隔离真值表

服务端以 **`briefing_sealed_at` 不可逆封存时间戳** 为物理分水岭，彻底根除跨树早泄趋同与时间套利：

1. **日常态铁律（`briefing_sealed_at IS NULL`）**：只要伴随仍握有修改本树看板或交班档案的写权限，其跨树馆藏访问权就**严格绑定本节点是否已完成 `37%` 独立破题**！哪怕节点在 `<37%` 因异常中断或人工提前交班进入 `CRASH_RECOVERY / HANDOFF_70`，伴随写交班档案时也**绝不解锁外树正向 `L3`**；上一代预约但跨代才出炉的跨树专题综述同样延迟至本代 `37%` 呈递。
2. **跨树合体新树初代（`gen == 1`）双角色同步豁免**：由研讨会 `SPAWN_SYNTHESIS` 或 `gw_chief` 新建的合体树，在其**初代种子节点（`generation == 1`）**中，**`lineage_companion`（`PRE_SPAWN`）与 `explorer`（`0%–37%`）同步归入 `TIER_2_SYN`**——不仅开放 `.greatwall_donors/` 双亲快照，也允许初代探索者在 `0%–37%` 直接查阅和挂载双亲关联 `L3` 胶囊的精确前提边界与附录代码完成嫁接；从 **`generation >= 2`** 起自动回归与纯血树完全一致的 `0–37%` 隔离律。
3. **封存参会态铁律（`CONFERENCE_PARTICIPANT`）**：仅限 `briefing_sealed_at IS NOT NULL`（触发器 `trg_nodes_lock_sealed_handoff` 已永久焊死本节点 A/B 栏与 `explorer_will_md`）的前沿末端伴随进入；宿主在唤醒瞬间**物理卸载其全部 4 个写档案与发起综述工具**，仅挂载会议态只读查卷与发言工具集，实现 **100% 零回流污染**。

| 角色 × 运行态 × 节点条件 | 权限档位 | 本树全量 DAG (`read_lineage_graph` 锁本树) | 外藏 `[R###]` | 跨树死路避坑雷达 `AVOIDANCE_RADAR` | 本树自产条目 & 显式 `requires` 前置 `L3` | 外树正向 `L3`、确定性状态盘、公报公开全文、跨树专题综述 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`explorer` · 纯血树（或合体树 `gen>=2`）`0%–37%`** | **`TIER_0`** | **允许** | **允许** | 锁（由伴随 `0%` 看板与 `37%` 问诊排雷） | 允许只读本节点显式 `requires` 前置 | **物理硬锁 (`ERR_LOCKED`)** |
| **`lineage_companion` · 日常态未过 `37%`**（纯血树或合体树 `gen>=2` 的 `PRE_SPAWN` 及 `<37%` 提前/抢救交班） | **`TIER_1`** | **允许** | **允许** | **允许**（只剪死枝，不诱导正向趋同） | **允许**（含本树退修意见与声明前置） | **物理硬锁 (`ERR_LOCKED`)**（仅收本树公报委任状与点名排雷） |
| **`lineage_companion` (`PRE_SPAWN`) & `explorer` (`0%–37%`) · 合体新树初代**（`SYNTHESIS` 且 `gen==1`） | **`TIER_2_SYN`** | **允许** | **允许** | **允许** | **允许** | **允许**（配合 `.greatwall_donors/DONOR_MANIFEST.md` 查阅双亲 `L3` 胶囊完成嫁接） |
| **`lineage_companion` · 日常态 `37% REFLECT_37` 及过 `37%` 后的 `HANDOFF_70`** | **`TIER_2`** | **允许** | **允许** | **允许** | **允许** | **允许**（`37%` 首次全馆排雷对比并解锁探索者；`70%` 核对投稿引用） |
| **`explorer` · `37%–70%`**（`first_reflection_unlocked=1`） | **`TIER_2`** | **允许** | **允许** | **允许** | **允许** | **全面开放**（支持胶囊只读挂载 `.greatwall_library/<L3-ID>/` 与专题综述） |
| **`lineage_companion` · 封存参会态 (`CONFERENCE_PARTICIPANT`)**（写工具物理卸载） | **`TIER_CONF`** | **允许** | **允许** | **允许** | **允许** | **全馆只读开放**（强制先查外树卷再挂帖，档案已锁零串味） |

---

## 4. 单代探索认知节律（`0% → 37% → 52% → 70%`）

每把活跃铲子对应一个有效上下文窗口 `W = min(360,000, 模型物理窗口)` 的无状态短会话：

1. **`0% PRE_SPAWN`（确认预认领前沿点、树内 `0%` 融合与定额看板）**：
   - 内核已为本节点原子预认领 `tree_frontier_leads` 最高优任务（若带 `INTRA_MERGE` 同树兄弟节点，自动将兄弟不可变快照只读挂入 `<worktree>/.greatwall_intra_donors/<bro_node_id>/` 并在 `epistemic_edges` 写入合法的 `INTRA_TREE_MERGE` 边）；
   - 伴随整合表面视图与按需拉取的本树 DAG，调用 `save_lineage_briefing` 写入五段式行前看板（**`<= 8,000` 字**）并确认 `active_claim_md`。
2. **`0%–37%` 先立己见独思期（约 `0–133k` tokens）**：在接触外树正向解法前，完全依凭本学派机制签名与本树两层记忆独立推演第一版数学架构或原型并获取初步观测。
3. **`37%` 结构化外部专家元反思（`REFLECT_37`）**：水位跨过 `37%` 准时暂挂（无评测次数门槛）；伴随升级至 `TIER_2` 巡检全馆，从 **11 类元反思诊断目录（`C01–C11`，含 `C11_RESEARCH_TASTE` 科研品味拷问）** 对症挑 `1–2` 类开展 `<=2` 轮精简拷问（单轮 **`<= 1,500` 字**），恪守“三不给红线”，调用 `record_reflection_and_unlock_pull` 解锁探索者全馆权限。
4. **`52%` 夜科学停码反思绿洲（`HOLIDAY_52`，约 `187k` tokens）**：宿主短时切只读锁（`<=2` 回合），按树去重随机抽取跨领域启发卡；探索者调用 `submit_holiday_bet` 提交三元组科学赌注后解锁写码。**防半途而废原则**：`52%–70%` 优先完成原主线收尾与 `papers/<slug>/` 整理，顺手做轻量探针检验赌注；需推倒重来的大想法如实标 `UNTESTED` 留入本树前沿池供下一把铲子在 `0%–37%` 专门深挖。

---

## 5. `70%` 双角色收官、多铲子粒度规则与防重投溯源闭环

### 5.1 探索者与伴随助手的清晰接力分工（含长代次防膨胀与自动引用溯源）

| 阶段 | 执行角色 | 职责与确定性工程保障 |
| :--- | :--- | :--- |
| **收尾前准备**<br>（`52%–70%` 可写态） | **`explorer`（探索者）** | 1. 完成主线推导/代码收口与正式观测 `[Obs-###]`；<br>2. **亲笔在 `<worktree>/papers/<slug>/` 起草自包含微型论文包**（`paper.md <=60,000字`、`appendix/` 代码、`supporting/` 数据）。<br>*(防重投标记：祖先已过审入馆的旧目录在检出时自动附带只读 `PUBLISHED_AS_<L3-ID>.json`，一目了然区分已发旧稿与在写新稿！)* |
| **步骤 1：只读撰写科研遗嘱**<br>（达 `70%` 或提前交班） | **`explorer`（探索者）** | Worktree 切只读，探索者亲笔撰写高权重**科研遗嘱（`explorer_will_md`）**：总结得失、指明可送审的 `papers/<slug>/`、交代 `52%` 赌注实测情况，并明确提出下一步树内演化建议（顺延、回溯分叉、`0%` 树内融合、修退修稿、本树杈卡引理挂起或本树杈收兵）。落库后探索者退场。 |
| **步骤 2：审计封存、前沿池更新与异步送审** | **`lineage_companion`（伴随助手）** | 只读核查磁盘源码与 `[Obs-###]`，调用 `submit_node_handoff` 原子完成：<br>1. **受控全保真快照归档**：保留入口文件、`tools/`、`papers/` 及文本类 `runs/` 摘要（单节点 `runs/` 总计 **`<= 5 MB`**，防十代快照膨胀）；<br>2. **真伪分栏与永久加锁**：实证入 A 栏、未测入 B 栏（总长 **`<= 8,000` 字**，`mechanism_summary <= 200` 字），激活 `trg_nodes_lock_sealed_handoff` 同步锁死 A/B 栏与 `explorer_will_md`；<br>3. **登记 `52%` 赌注结局**（`CONFIRMED / FALSIFIED / UNTESTED`）、全树死胡同（支持 `invalidates_ancestor_node_id` 预警兄弟铲子）、确认已处理退修单（`acknowledged_review_ids`）及可选题面歧义告警（`ambiguous_spec_alert_md`）；<br>4. **执行下方正交双决定**（见 5.2 节）。 |

### 5.2 正交双决定与多铲子树下的「单树杈 vs 整棵树」精确粒度律

1. **决定 A：本树杈演化动作（`tree_next_action`，三选一，绝不误杀同树兄弟铲子！）**
   - **`CONTINUE`（常态树内演化）**：将 `1 ~ N` 条后续待挖任务写入 `tree_frontier_leads`（`EXTEND / BACKTRACK_BRANCH / INTRA_MERGE / REVISE_MANUSCRIPT`；漏填时内核自动兜底生成 1 条默认 `EXTEND`；纯代码报错 `CANDIDATE_ERROR` 直接顺延或回溯父快照修补，仅记本树 `IMPL_FAILURE` 绝不入中央 `L2`）。只要本树在跑铲子数 `< slot_quota` 且有 `OPEN` 前沿点，内核当场原子预认领并拉起空闲铲子！
   - **`WAIT_FOR_LEMMA`（当前树杈卡在定理级缺失引理）**：将剥离私有叙事的纯命题契约挂入 `open_lemma_gaps(LOAD_BEARING, blocked_node_id=当前节点)`，**仅挂起当前这条树杈**！释放出的这把铲子优先转去认领本树 `tree_frontier_leads` 中其他 `OPEN` 前沿点继续干活；**唯有当本树既无其他在途活跃铲子、也无其他 `OPEN` 前沿点时**，整棵树 `method_families.family_status` 才转为 `BLOCKED` 零算力等待（任一核心 `L3` 勾选 `fulfilled_gap_ids` 或 `gw_chief` 清理缺口即自动恢复 `ACTIVE` 并唤醒该树杈）。
   - **`CONCLUDE`（当前树杈收兵结案）**：当前子方向已证死（同步提交不可能证明/反例论文包）或挖尽，**仅终结当前树杈不再衍生子节点**；同样**唯有当本树已无其他在途活跃铲子且无剩余 `OPEN` 前沿点时**，整棵树 `family_status` 才体面归约为 `ARCHIVED` 并释放全部配额。
2. **决定 B：独立异步学术投稿（`manuscript_submissions`，`0 ~ N` 篇）**
   - 只要本节点准备好了够格的 `papers/<slug>/` 论文包，一律切出不可变快照异步投递 `review_queue`（拦截对内容 SHA-256 未改动的已审结旧 `paper_dir` 重复盲投）；
   - **挂载胶囊自动溯源防漏引**：凡本节点通过 `get_library_entry(mount_to_worktree=True)` 挂载过的馆藏胶囊（`MOUNTED_CAPSULE` 边），内核在打包送审时**自动将其 `<L3-ID>` 并入该稿件的待核查引用集**，确保引用的外部代码与定理前提在盲审 Stage 1/2 100% 接受核验；
   - 原树绝不因投稿而冻结；退修信按 `family_id` 挂回本树待办池供空闲铲子回跳修补或显式放弃。

### 5.3 防死树复活与宏观波次计数器联动
- [`snapshot_queries.py`](../../greatwall-v6up/core_python/mcp_server/control_plane/snapshot_queries.py) 严格过滤 `control_state IN ('HIBERNATED', 'DRAIN_AFTER_TURN')`、`is_pruned = 1` 的剪除废枝与 `family_status = 'ARCHIVED'`（`slot_quota = 0`）的归档死树。
- 每次节点封存将 `completed_nodes_since_last_conference` 加 1；达到波次阈值 `max(2, 当前活跃总铲子数 * 2)` 即原子触发宏观脉冲研讨会，并在研讨会进行期间暂停本子题新 `SPAWN_PAIR` 派发以保持会议账本稳定。
