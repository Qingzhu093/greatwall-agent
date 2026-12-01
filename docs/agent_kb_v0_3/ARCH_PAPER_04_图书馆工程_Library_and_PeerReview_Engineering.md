# GreatWall Agent 图书馆与评审工程架构说明（Library & Peer-Review Engineering）

> **适用版本**：GreatWall Agent `v0.4.0`  
> **文档定位**：本文从零前提视角完整拆解 GreatWall Agent 的**图书馆与评审工程（Library & Peer-Review Engineering）**。本子系统是全院跨学派知识沉淀、科学质量守门与宏观森林治理的中枢，涵盖四大纯净模块：**① 纯净三书架（`CORE/SUPERSEDED [L3]`、`[L2]` 反例架、`[R###]` 经典文献架）与「JSON 严进 × Markdown 雅出」概览视图**；**② 客观《馆藏生态地图》（`publish_archive_map`）与按需院内专题综述**；**③ 双区空白沙箱中的四出口盲审与「决策改变试金石」（含 `VERIFIED_IN_TREE` 徽章回写与独立退修短槽）**；**④ 递归 CTE 祖先去重 × 置顶 `<6KB` 三卡首屏 × R1 NGT 背靠背盲发的通用科学共同体研讨会与《研讨会公报》**。

---

## 1. 图书馆与评审工程在 `v0.4.0` 中彻底清零了哪些历史病灶？

1. **双轨分级杂糅与馆藏灌水**：旧版同时存在 `publish_tier (BASELINE_UPDATE / VERIFIED_INCREMENTAL / MARGINAL_NOTE)` 与 `entry_tier (CORE / ADDENDUM / SUPERSEDED)`，导致路灯预警（`B-02`）与饱和信号（`B-03`）失灵。`v0.4.0` 物理删除 `publish_tier / ADDENDUM / MARGINAL_NOTE / parent_entry_id`，确立**「决策改变试金石」**：中央 `[L3]` 唯留 `CORE / SUPERSEDED`，常规有效工作走 **`VERIFIED_IN_TREE`** 回写本树微仓库 `[✅ Tree-Verified]` 徽章。
2. **Stage 2 霸王锁禁拒稿（`B-06`）与退修短槽卡死（`M-18`）**：删除 `PARTIAL_PASS` 强制 `ACCEPT_NARROWED` 的霸王锁，放开三维门槛自然分流至 `ACCEPT_NARROWED / VERIFIED_IN_TREE / REVISE`；同时对投稿选 `CONCLUDE` 但仍有在审稿件的学派树实施保护，并在沙箱中自动挂载母本快照与 `INCREMENTAL_DIFF.md`。
3. **打包苦役与单读 `49.9 KB` 爆窗（`B-08 / M-05 / M-19`）**：胶囊 `supporting/` 配额从 `1 MB / 24 文件` 放宽至 **`10 MB / 64 文件`**，内核自动将 `>= 1 MB` 或 `.log` 文件归集至 `supporting/raw_logs/`；`get_library_entry` 新增轻量 `detail_level="summary_and_api"`（挂载时默认 `< 4 KB` 直呈 `CAPSULE_API.md`），并用数学严格有界的 `trim_summary_to_bytes` 根治中文 UTF-8 截断死循环。
4. **JSON 骨架噪音淹没上下文**：`get_library_overview` 由嵌套 JSON 对象数组升级为 **外 JSON 元数据壳 + Python 实时渲染的纯净 `overview_md`**，体积腰斩近半，**绝不阉割完整子题原文与《馆藏生态地图》**。
5. **研讨会 50KB 主席致盲（`B-01 / M-20`）、父子同台冗余（`B-04`）与 R1 锚定级联**：移除 `agenda_json` 中重复嵌套的 45.6KB 未压缩 `hard_ledger`，主席置顶首屏压缩至 **`< 6 KB`**（真实 Wave 5 实测 `5,049 B`）；递归 CTE 严格剔除已有封存后代出席的祖先；R1 落地 **NGT 背靠背物理盲发**；议题 100% 脱离特定赛题术语。
6. **剪枝/归档 SQL 崩溃（`B-11`）与饱和结题卡死 Stage 3（`B-12`）**：修复 `wave_verdict_actions.py` 与 `operator_ops.py` 全部错列与非法枚举；Stage 3 终局门禁正式承认 `PAUSED_SATURATED` 且含 $\ge 1$ 篇当前口径在役 `CORE L3` 的子题合法结项。

---

## 2. 图书馆四角色物理分权编制（全部无状态按需拉起）

| 角色名 | 网络 / 文件 / 终端物理边界 | `v0.4.0` 核心职责与工具集 |
| :--- | :--- | :--- |
| **`external_surveyor`**<br>（对外学术采编 · 4 工具） | **全院唯一可联网** · 受控学术引擎 `query_academic_sources` · 物理禁读院内一切 | 直连 OpenAlex / arXiv / Crossref / Wikipedia 提取原文定理与公式，Stage 1 构建多学派正交文献图谱（基础界 + $\ge 3$ 正交现代路线），按**单卡单源零私货**产出 `[R###]` |
| **`library_verifier`**<br>（双盲审稿官 · 7 工具） | 绝对断网 · 双区空白沙箱（`submission/` 只读 + `reviewer_scratch/` 受限 `write` + 断网 Shell） | 对抗性怀疑先验 + 四出口分流（`CORE L3` / `VERIFIED_IN_TREE` / `REVISE` / `REFUTED`）；Stage 2 宿主强绑定 `review_id` 查重定级；沉船打捞 `propose_salvaged_lemma`；组合终核与 Stage 3 一步终签 |
| **`library_chronicler`**<br>（知识测绘与终稿官 · 6 工具） | 绝对断网 · 零写盘 · 零终端 · 只读全部内藏与胶囊附件 | ① 响应 Outbox `REFRESH_ARCHIVE_MAP` 调用 **`publish_archive_map`** 维护客观《馆藏生态地图》（`80–2,500` 字单正文，零路线指令）；② 按需撰写专题文献综述（`200–16,000` 字）；③ Stage 3 基于在役 `CORE L3` 汇编终局五件套 |
| **`conference_chair`**<br>（脉冲研讨会主席 · 9 工具） | 绝对断网 · 零文件 · 零终端 · 免 `node_id` 全馆查卷 | 遵循 **No Domain Prejudice** 原则，依置顶 `<6KB` 极简三卡、完整生态地图与看板帖流动态追辩（`<=3` 轮），签发三段式《研讨会公报》治理研究组合 |

---

## 3. 纯净三书架、`overview_md` 与微型论文胶囊规范

### 3.1 纯净三书架与「决策改变试金石」
入驻中央典藏的唯一准绳：**“另一位称职的研究者读完这篇工作后，是否会改变其后续的研究决策或直接站上新的推演阶梯？”**

1. **典藏突破架 `[L3-###]`（`entry_tier IN ('CORE', 'SUPERSEDED')`）**：只收具备跨学派价值的硬核知识阶梯（`POS_THEOREM`、`NEG_COUNTEREXAMPLE`、`BARRIER_PROOF` 平权入馆，配 `updates_baseline` 布尔位）。同路线新成果全面超越覆盖旧版时，Stage 2 原子将旧版置为 `SUPERSEDED` 默认折叠（写 `SUPERSEDES` 边，溯源仍完整可读）。
2. **跨树反例与证伪架 `[L2-###]`（`REFUTED` / `UNRESOLVED_OBJECTION`）**：专收沙箱实锤反例、`ACCEPT_NARROWED` 剥离出的越界失灵命题，以及同一退修链连修 3 次仍未消解的逻辑硬伤；同步投影至 `v_library_avoidance_radar`。
3. **人类经典文献架 `[R###]`**：`external_surveyor` 单卡单源维护，支持 `deepen_ref_id` 按需全文深化；`0%` 起向全院开放。

### 3.2 `get_library_overview`（JSON 严进 × Markdown 雅出）与 `get_library_entry` 轻量挂载
- **`get_library_overview`**：
  - `0–37%`（`TIER_0`）：**温和裁剪不报错**，仅呈现本题完整目标原文、活跃仪器名录与全部外藏 `[R###]`（跨树合体初代另附双亲在役 `CORE L3`）；
  - `37%+` / 参会态 / 主席态：返回极简 JSON 元数据壳（`question_id / access_tier / full_overview_unlocked / active_spec_revision / counts / entry_ids / overview_bytes`）+ Python 实时编译的纯净 **`overview_md`**（完整题面原文 + 自动分组的活跃仪器一句话名录 + 完整《馆藏生态地图》+ 在役 `CORE L3` + 折叠 `SUPERSEDED` 计数 + `L2` 反例 + 外藏 `[R###]` + `OPEN` 悬赏缺口 + 裁定摘要，**绝不截断题面与生态地图**）。
- **`get_library_entry`**：
  - `detail_level="summary_and_api"`（`mount_to_worktree=True` 时默认启用，有界裁剪至 **`<= 3,600 B`** 绝不死循环）：直呈摘要、精确成立域、`CAPSULE_API.md` 与文件表；
  - `detail_level="full"` 或传 `attachment_rel_path`：按需精读全文或单个附录脚本；
  - 支持 `entry_id="INST:<instrument_id>"` 查阅活跃或已退役仪器的完整《仪器使用手册》。

### 3.3 `L3` 自包含微型论文胶囊（`10 MB / 64 文件` 自愈归集）
工作树 `<worktree>/papers/<slug>/` 含 `paper.md`（`<= 60,000` 字 / `256 KB`）、`CAPSULE_API.md`（含代码必选，`<= 500` 字）、`appendix/`、`supporting/`（**放宽至 `10 MB / 64 文件`**，凡 `>= 1 MB` 或 `.log` 由内核自动归入 `supporting/raw_logs/` 并生成 `capsule_manifest.json`）；录用后原子冻结至 `$PLUGIN_DATA/.../library_capsules/<L3-ID>/` 并附公开审稿单 `PEER_REVIEW.md`。

---

## 4. 双区空白沙箱与四出口双盲审全闭环

```mermaid
flowchart TD
    Sub["📄 异步非阻塞送审 papers/<slug>/<br/>(10MB 自愈胶囊包)"] --> S1["🔒 Stage 1 对抗性双盲沙箱验真<br/>(submission/ 只读含母本快照 + INCREMENTAL_DIFF.md<br/>+ reviewer_scratch/ 受限可写)"]
    S1 -->|"① PASS (R >= 7)"| S2["⚖️ Stage 2 解盲横审与三维品味定级<br/>overall = 0.40R + 0.25N + 0.35S"]
    S1 -->|"② PARTIAL_PASS (R >= 7)"| S2
    S1 -->|"③ REVISE (R = 5~6)"| RevLoop{"同退修链历史 REVISE < 2?"}
    S1 -->|"④ REFUTED (R = 1~4)"| L2["⚡ 跨树反例架 [L2-###] (REFUTED)"]
    RevLoop -->|"是"| ShortSlot["🔄 独立退修短槽 REVISE_MANUSCRIPT<br/>(自动生成 REVISION_TASK.md · 免强刷 85% 水位)"]
    RevLoop -->|"否 (满 3 次)"| L2Obj["⚡ [L2-###] (UNRESOLVED_OBJECTION)"]
    L2 -.->|"含严密局部引理 propose_salvaged_lemma"| S1
    S2 -->|"R>=7 且 (N>=7 或 S>=7) 且 overall>=7.0<br/>ACCEPT / ACCEPT_NARROWED"| L3["🏛️ 中央典藏 [L3-###] (CORE)<br/>(折叠旧版 SUPERSEDED + 触发 REFRESH_ARCHIVE_MAP)"]
    S2 -->|"R>=7 但属本树常规推进<br/>(N<=6 且 S<=6 或 overall<7.0)"| VIT["🌿 VERIFIED_IN_TREE (CLOSED_TREE_VERIFIED)<br/>原子回写 [✅ Tree-Verified] 徽章至源节点<br/>(触发器豁免 · 零馆内灌水 · 不重置停滞计数)"]
    S2 -->|"换皮重复无实质增量"| Dup["🗑️ REJECT_DUPLICATE"]
    S2 -->|"组合终核缺胶水引理"| Gap["🎯 open_lemma_gaps (blocked_node_id 可空)"]
```

- **科学硬伤与文书包装一刀切分离**：唯命题错误、推导/实验断裂、不可复现或作弊才判 `REVISE / REFUTED`；摘要措辞、表格排版、日志命名等非科学瑕疵一律记入非阻塞 `delivery_notes_md` 留待 Stage 3 统一润色。
- **路灯与饱和信号精准联动（`B-02 / B-03`）**：唯晋升在役 `CORE L3` 才重置 `completed_nodes_since_last_l3 = 0`；子题 `completed_nodes_since_last_l3 >= 4` 或近 3 单全落 `VERIFIED_IN_TREE` 点亮 `STREETLIGHT_WARNING`；连续 2 波无新增 `CORE L3` 点亮 `SATURATION_CANDIDATE`。

---

## 5. NGT 脉冲跨树研讨会与三段式《研讨会公报》

### 5.1 拓扑前提与 `< 6 KB` 置顶三卡首屏
1. **递归 CTE 严格子树祖先去重（`B-04`）**：先收集本波新封存前线末端与在途慢铲子的紧邻已封存父节点，再用 SQL 递归 CTE 剔除一切子树下方已有封存后代入席的祖先，彻底杜绝父子同台冗余（典型每场收束至 3–6 席）。
2. **主席首屏 `< 6 KB` 铁律（`B-01 / M-20`）**：`wave_engine.py` 严禁把未压缩 `hard_ledger` 写入 `agenda_json`（读取端 `tools_library_roles.py` 与 `tools_companion.py` 同步 `pop("hard_ledger")` 免疫旧库）；`get_conference_dossier` 顶层键顺序固定为 **`hard_ledger`（置顶首键）→ `conference_meta` → `participants_compact`（以上三块经 `fit_conference_first_screen` 严格控在 `< 6 KB`）→ 完整 `archive_map_md` → `board_posts`**，根绝 50KB 截断致盲。
3. **第 1 轮 NGT 背靠背物理盲发（`M-03`）**：`ROUND_1_OPEN_POSTS` 期间 `get_companion_context(CONFERENCE_PARTICIPANT)` 按 `viewer_node_id` 物理过滤他人本轮发言（仅见本人帖与人类议题注入，`ngt_blind_round_1 = true`），全场收齐后自动跃迁至 `ROUND_2_PEER_REPLIES` 全量解封。

### 5.2 通用科学共同体四阶段议题与三段式《研讨会公报》
全部议题剥离对特定学科或标量分数的预设，由 [`wave_conference_runner.js`](../../greatwall-v6up/dsh_plugin/lib/orchestrator/wave_conference_runner.js) 驱动：
1. **Round 1（独立学派立论）**：底层科学对象与实质认知增量、真实障碍与精确失效范围（Scoped Obstructions）、吸引子诚实自检（Attractor Self-Audit）、可复用阶梯与未测高潜构想；
2. **Round 2（横向盲点交锋与延迟交叉授粉）**：严禁客套附和，聚焦穿透术语识破隐性同构与群体共享盲点、重审过早判死方向、成熟的跨学派嫁接或最小判别实验建议；
3. **Chair Moderation（`<= 3` 轮焦点追辩）**：仅针对影响组合治理的关键科学争议点名 `1–3` 位代表交锋，明朗后立即收敛至 `ADJUDICATING`；
4. **Adjudicating（签发三段式《研讨会公报》）**：遵循 **No Domain Prejudice**（严禁低层技术微操），按底层思想流派执行 `SET_TREE_SLOTS`（含 `0` 槽可逆休耕）、`PRUNE_BRANCH_TIP`、`ARCHIVE_FAMILY`（自动选最多 2 实证末端打捞）、`OPEN_NEW_TREE`、`SPAWN_SYNTHESIS`、`DISCRIMINATOR`、`CONVERGE_SUBPROBLEM`（`CONVERGE_FULL_COMPOSITE` / `CONVERGE_SATURATED`），四道 Pre-flight 门禁校验后三阶段无损落盘（`AUTOPILOT` 物理禁用 `PAUSE_FOR_HUMAN`）。

---

## 6. Stage 3 终局交付：饱和合法结项与外部不可变冻结一步终核

全部必答子题达成 `FULL_GOAL` **或合法进入 `PAUSED_SATURATED` 且拥有 $\ge 1$ 篇当前口径在役 `CORE L3`**（须在终稿诚实界定已证范围与开放边界，`B-12`），且在途铲子清零后，断网 `library_chronicler` 仅基于在役 `CORE L3` 导出五件套终稿（汇入 `reproduction_suite/verified_capsules/` 并消化 `delivery_notes_md`）至工作区外不可变冻结目录；独立盲审官复跑核验通过、单写者短事务实时重算冻结目录 SHA-256 一致即一步签发 `CLOSED_VERIFIED`。
