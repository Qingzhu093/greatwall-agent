# GreatWall Agent 后勤与谱系工程架构说明（Logistics & Lineage Engineering）

> **适用版本**：GreatWall Agent `v0.4.0`  
> **文档定位**：本文从零前提视角完整拆解 GreatWall Agent 的**后勤与谱系工程（Logistics & Lineage Engineering）**。本子系统统辖一线科研生产的两大核心机制：**① 多游标学派谱系树与类 GitHub 节点微仓库**——将只追加学派树（DAG，附 `<=5` 条置顶公理 `pinned_axioms`）与弹性并发配额 `slot_quota` 彻底解耦，以 `save_spawn_guidance (<=600字)`、`pull_lineage (tree <4KB / readme / filter / checkout)` 与 `.parent_archive/` 同卷硬链接保洁取代冗长八股表单与目录膨胀；**② 匀称单代认知节律与双角色接力**——探索者（`explorer`）与伴随导师（`lineage_companion`）按 **`0%(<3.5KB 单题聚焦) → 37%(Station 原版 9 维外部专家双镜头 · 1,500 字/轮) → 62%(夜科学漫游) → 85%(HANDOFF_SEAL)`** 协同推进，同时让**独立退修短槽免强刷水位**，并对温和退场四前缀执行完整清醒封存。

---

## 1. 后勤与谱系工程在 `v0.4.0` 中根治了哪些核心痛点？

1. **五段式 8,000 字看板的高报错率与开局跨题腰斩（`B-14`）**：旧版 `save_lineage_briefing` 诱导模型凑流水账，且多子题契约硬截前 1,200 字导致 Q3/Q4 探索者开局丢掉自身题面定义。`v0.4.0` 彻底删除 `lineage_briefings` 表，改为单子题持久化完整原文 `question_goal_md` + `<= 600` 字 `save_spawn_guidance`。
2. **千文件深代目录引发的 `60,000ms` 交班超时风暴（`B-05`）**：旧版深代工作树滚至 1,798 个文件、单次交班同步连拷 2–3 遍冲破超时。`v0.4.0` 落地 **`.parent_archive/` 同卷硬链接 `os.link` + `0o444` 只读抽屉**（列入快照 `skip_names` 防套娃）+ 写事务锁外单次轻量快照，实测 1,800 文件交班耗时 `< 1s`。
3. **死胡同坍缩 `'general'` 与单读倾倒 30 个运维脏列（`B-08`）**：旧版 `dead_ends.items` 缺 Schema 导致 62.9% 坍缩 `'general'`，`read_lineage_graph` 单读暴露 `pressure_tokens / companion_session_id` 等脏列。`v0.4.0` 硬拒 `'general'`，正名 **`pull_lineage`** 并 100% 剥离数据库运维列。
4. **37% 反思死锁与 500 字电报截断（`M-16`）**：完整移植 `The Station` 原版 **9 维通用外部专家镜头题库（`S01–S09`）**，由内核 RNG 随机抽 2 镜真 P2P 问诊，并将每轮字数上限放宽至 **`1,500` 字**。
5. **收官推至 85% 后的节律失衡与退修短槽空转**：将夜科学从旧 `52%` 校准至 **`62%`**（三段比例 `37% : 25% : 23%` 匀称衔接）；对携带 `REVISION_TASK.md` 的 **`REVISE_MANUSCRIPT` 独立退修短槽豁免 37%/62%/85% 强推循环**，按审稿意见修完验真并结束回合即自然进入 `HANDOFF_SEAL` 重投。
6. **缩编木乃伊（`B-07`）与投稿选 `CONCLUDE` 掐死退修（`M-18`）**：温和退场四前缀统一走完只读总结 + `HANDOFF_SEAL` 封存；节点投稿并选 `tree_next_action='CONCLUDE'` 时，若本树仍有在审稿件则保留 `ACTIVE` 与槽位，确保后续被判 `REVISE` 可无缝拉起退修短槽。

---

## 2. 核心拓扑：只追加学派谱系树（DAG） × 动态并发铲子（`slot_quota`）

### 2.1 无债守恒律与可逆休耕
1. **唯一无债主线守恒律 $\sum_{\text{ACTIVE}} k_i \le M$**：每个子题设上限 `max_active_branches = M`，下辖活跃树配额之和绝不超额；$M \ge 4$ 时 Parse 0 默认占 $M-1$ 席留 1 机动席位。
2. **可逆休耕 `SET_TREE_SLOTS(0)` vs 永久归档 `ARCHIVE_FAMILY`**：保护期与新 `CORE L3` 免死金牌仅拦截永久归档，绝不拦截可逆休耕。
3. **主线槽位与独立退修短槽物理隔离**：每棵活跃树按需享有至多 `+1` 席独立 `REVISE_MANUSCRIPT` 短槽（不占主线 `slot_quota`，修完即归零）。

### 2.2 五项并发工程原语
1. **每节点独占 `worktrees/<node_id>/` + 不可变 `snapshots/<node_id>/`**；
2. **单写者原子预认领 + 在途占坑声明（`active_claim_md`）**；
3. **只追加不覆写（Append-Only DAG）**：节点微仓库列各写各行，天然零冲突；
4. **共同祖先证伪实时预警便签（`invalidates_ancestor_node_id` → `DELIVER_BRANCH_NOTE`）**；
5. **温和退场四前缀完整封存**（休眠 / `DRAINED_BY_SLOT_REDUCTION` / 剪枝 / 归档）。

---

## 3. 类 GitHub 节点微仓库 × `pull_lineage` 四模式 × 5+1 类检出规则

### 3.1 节点微仓库原生字段与 `pull_lineage`
废除旧 A/B 八股分栏后，每个封存节点即是一座结构清晰的微型科研仓库：
- `spawn_guidance_md`（`<= 600` 字）：开局导师战略聚焦寄语；
- `about_md`（`15–160` 字）：一句话精炼定位；
- `topics_json`（`2–4` 个具体机制标签，**内核硬拒 `'general'`**）；
- `readme_md`（`150–3,000` 字自然学术散文：动机、核心推导/实测、精确失效边界与正式观测）；
- `headline_summary`（可选精炼结论徽章）与内核自动扫描的 `packages_json`（干净资产清单）；
- 异步回写列（封存触发器 `trg_nodes_lock_sealed_handoff` 显式豁免）：`tree_verified`、`verifier_receipt_md`、`verified_review_id`。

**`pull_lineage` 四模式**（Python 确定性渲染，严格隔离跨树偷读，跨树合体初代特许传入双亲 `family_id`）：
1. **`mode="tree"`（`< 4 KB` 缩进式多叉演化树图）**：呈现学派正交边界 `orthogonal_contrast`、$\le 5$ 条置顶公理 `pinned_axioms`、客观硬徽章（`[🏆 CORE L3-###]` / `[✅ Tree-Verified]` / `[📌 摘要]` / `[❌ Scoped-Failure]` / `[🚧 EXPLORING]`）、`topics`、`About` 与 `Packages`；
2. **`mode="readme"`**：干净投影单节点微仓库主页、死胡同、观测记录与盲审回执，**100% 物理剥离数据库运维脏列**；
3. **`mode="filter"`**：按具体机制 `topic` 跨分叉精准检索正向节点与失败记录；
4. **`mode="checkout"`**：一键只读检出同树旁系叔伯/远祖（`.greatwall_intra_donors/<nid>/`）或跨树合体双亲（`.greatwall_donors/<nid>/`）的干净代码与资产。

### 3.2 5+1 类分支工作树准备规则（`tree_worktree_prep.py`）
1. **初代种子（`Gen 1 PURE / HUMAN_SEEDED`）**：只读 `inputs/` + 洁净空桌面；
2. **顺延深挖（`EXTEND`）**：桌面仅保留父节点干净 `tools/*.py`、入口件与顶层轻量汇总；父快照全量历史通过**同卷硬链接 `os.link` + `0o444` 只读**收纳进 `.parent_archive/`（毫秒级、零膨胀、纳入 `skip_names` 永不套娃）；
3. **回溯分叉（`BACKTRACK_BRANCH`）**：回到指定历史锚点的干净 `tools/`，支持 `clean_slate=True` 洁净起步按需 `checkout`；
4. **同树内融（`INTRA_MERGE`）**：继承主锚点干净桌面 + 副供体只读挂载至 `.greatwall_intra_donors/<nid>/`；
5. **跨树合体初代（`SYNTHESIS Gen 1`）**：根 `tools/` 保持**中立空白**（防偏袒单方），双亲全量快照只读挂载至 `.greatwall_donors/<nid>/` 并自动生成 `DONOR_INDEX.md`；
6. **独立退修短槽（`REVISE_MANUSCRIPT`）**：从送审冻结快照恢复 `papers/<slug>/` 与 `tools/`，根目录自动生成内联审稿账本与退修要求的 **`REVISION_TASK.md`**。

---

## 4. 单代探索匀称节律（`0% → 37% → 62% → 85%`）与日常态/参会态权限隔离

每把活跃铲子对应有效窗口 `W = min(360,000, 模型物理窗口)` 的无状态短会话：

1. **`0%` 开局单题聚焦（`< 3.5 KB`）**：伴随导师调用 `save_spawn_guidance` 写 `<= 600` 字战略聚焦与学派边界提醒 + `active_claim_md`（可选更新 `<= 5` 条 `pinned_axioms`）；探索者开局直读本题完整判据 `question_goal_md`、`get_library_overview`（`TIER_0` 温和裁剪不报错：仅含题面、活跃仪器名录与全部外藏 `[R###]`）与 `pull_lineage(mode="tree")`。
2. **`0%–37%` 先立己见独思期**：不接触外树正向 `L3`（跨树合体初代 `TIER_2_SYN` 双角色同步豁免，可按需 Pull 双亲胶囊与谱系完成嫁接）。
3. **`37%` 外部专家视角双镜头元反思（`REFLECT_37`）**：水位跨过 `37%` 准时暂挂；内核从 Station 原版 **9 大通用维度题库（`S01–S09`）** 中随机抽取 **2 道不同维度镜头**，伴随导师以“领域顶尖外部审稿人”视角开展 1–2 轮真 P2P 苏格拉底问答（**上限 `1,500` 字/轮**，物理拦截首回合跳过问答直接解锁），完成后解锁全馆 `TIER_2` 并秉持 **「校准而非跟风（Calibration, Not Herding）」** 定力。
4. **`62%` 夜科学漫游（`HOLIDAY_52` 阶段枚举 · 默认水位 `0.62`）**：精准落在 `37%` 与 `85%` 正中点（三段时长比 **`37% : 25% : 23%`**），短时切只读 2 回合随机抽跨界启发卡，调 `submit_holiday_bet` 登记可证伪假说后恢复；来不及完整验证的重大构想可免罚标 `UNTESTED` 汇入研讨会种子池。
5. **`85%` 从容收官（`HANDOFF_SEAL`）**：Worktree 切只读，探索者亲笔撰写 `explorer_summary_md`；伴随核查磁盘与 `[Obs-###]`，锁外单次轻量快照后调 `submit_node_handoff` 封存节点微仓库、更新前沿池（Top-5 有界窗口）与异步送审 `papers/<slug>/`，并激活封存触发器 `trg_nodes_lock_sealed_handoff`（封存后物理卸载写工具进入参会态 `TIER_CONF`）。
6. **独立退修短槽免强刷水位**：携带 `REVISION_TASK.md` 的退修节点专注按审稿清单修订并复跑验证，探索者正常结束回合即跳过 37%/62%/85% 强推循环直接进入 `HANDOFF_SEAL` 重投。

### 跨树隔离真值表（以 `briefing_sealed_at` 为不可逆物理分水岭）

| 角色 × 运行态 × 节点条件 | 权限档位 | 本树 `pull_lineage` | 外藏 `[R###]` | 避坑雷达 `L2` | 本树条目 & 显式 `requires` | 外树 `CORE L3`、`overview_md` 全貌与生态地图 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`explorer` · 纯血（或合体 `gen>=2`）`0–37%`** | `TIER_0` | 允许 | 允许 | 温和隐藏 | 允许显式前置 | `get_library_overview` 温和裁剪不报错；`query/entry` 硬锁 |
| **`lineage_companion` · 日常态未过 `37%`** | `TIER_1` | 允许 | 允许 | 允许 | 允许 | 物理硬锁外树正向 `L3` |
| **`explorer` & `lineage_companion` · 合体初代 (`gen==1`)** | `TIER_2_SYN` | 允许（含双亲） | 允许 | 允许 | 允许 | 允许按需 Pull 与挂载双亲胶囊/源码完成嫁接 |
| **`explorer` & `lineage_companion` · `37%–85%`** | `TIER_2` | 允许 | 允许 | 允许 | 允许 | 全面开放（`overview_md` + 轻量挂载 `<4KB`） |
| **`lineage_companion` · 封存参会态 (`briefing_sealed_at IS NOT NULL`)** | `TIER_CONF` | 允许 | 允许 | 允许 | 允许 | 全馆只读开放，写工具物理卸载 |

---

## 5. 正交双决定与「单树杈 vs 整棵树」粒度律

1. **决定 A（`tree_next_action`：`CONTINUE / WAIT_FOR_LEMMA / CONCLUDE`）**：
   - `CONTINUE`：写入 `1~N` 条前沿（`EXTEND / BACKTRACK_BRANCH / INTRA_MERGE / REVISE_MANUSCRIPT`，漏填自动兜底默认 `EXTEND`），Top-5 有界滚动窗口防堆积；
   - `WAIT_FOR_LEMMA`：仅挂起当前树杈并将纯命题契约写入 `open_lemma_gaps(LOAD_BEARING)`，唯有全树无在途铲子且无其他 `OPEN` 前沿时整树才转 `BLOCKED`；
   - `CONCLUDE`：终结当前树杈；**唯有本树无其他在途铲子、无剩余 `OPEN` 前沿且无本树在审稿件（`M-18` 退修保护）时**，整棵树才归约为 `ARCHIVED` 并释槽。
2. **决定 B（`manuscript_submissions`：`0~N` 篇独立异步送审）**：支持自包含 `papers/<slug>/` 目录送审或纯理论无目录 `claim_and_proof_md` 送审；挂载过的 `.greatwall_library/<L3-ID>/` 自动并入引用审计集；原树不因投稿冻结。
