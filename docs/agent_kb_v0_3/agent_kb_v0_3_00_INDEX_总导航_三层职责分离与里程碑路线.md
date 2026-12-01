# GreatWall Agent `v0.4.0` 顶层架构总纲与项目根本原则

> **文档定位**：本文是 GreatWall Agent `v0.4.0` 架构知识库的总导航，与根目录 [`ARCHITECTURE.md`](../../ARCHITECTURE.md) 100% 对齐。全套由 **1 份总纲 + 4 篇独立工程白皮书 + 1 份精确 SQLite DDL 与工具契约规范** 构成，确保任何开发者或研究者仅凭本套文档即可完整理解整座系统的病灶动机、制度原理、读写分离设计与工程落点。

---

## 一、GreatWall 四大设计基石

1. **第一性原理（First Principles）**：不迷信流行的多智能体噱头，直面大模型在长程自主科研中的真实结构瓶颈——长上下文退化、局部吸引子内卷、先发言锚定级联导致的群体多样性坍塌、馆藏灌水与过度声称、千文件快照超时与 JSON 噪音致盲，逐一给出简洁直接的底层解法。
2. **钱学森《工程控制论》与 The Bitter Lesson（代码兜底 × 解放品味）**：将并发一致性、防伪触发器、双向沙箱、槽位守恒、桌面保洁与大日志归集彻底下沉到确定性 Python/SQLite 代码内核；将全部 8 份角色提示词完全解放出来，用任务无关的高品味学术散文塑造独立学者人格、研究品味（Research Taste）与批判性交锋，绝不堆砌针对特定赛题的过拟合术语或打地鼠式补丁。
3. **JSON 严进 × Markdown 雅出（CQRS 读写分离）**：模型写入系统一律走强类型 JSON Tool Schema 落单写者 SQLite（零解析漂移）；系统吐给模型阅读的全景视图（`pull_lineage(tree)`、`get_library_overview`）由确定性 Python 实时渲染为高信噪比 Markdown（零重复键名噪音、零 `\n` 转义、绝不阉割题面原文与生态地图）。
4. **清晰自然语言表达原则（Clarity Without Jargon）**：拒绝自造黑话、历史概念杂糅与电报式字数截断——宁愿做零妥协净室清理，也绝不保留指鹿为马的双轨兼容壳。

---

## 二、整座系统的三层运行画面与四大正交工程

```mermaid
flowchart LR
    E1["设施工程 (ARCH_PAPER_01)\n单写者净室底座 / 双向沙箱 / 温和退场 / gw_chief 全景总控"] -.->|"支撑运行、安全隔离与低噪音人机协同"| CORE
    E2["仪器科学工程 (ARCH_PAPER_02)\n纯粹科学边界 / 强制手册 / 观测快照 / 一次性判别器自动退役"] -.->|"提供客观多维实证收据与稳定基准"| CORE
    subgraph CORE["科研探索、四出口学术评审与 NGT 脉冲收敛主干"]
        M1["微观与谱系层 (后勤与谱系)\n类 GitHub 节点微仓库 × .parent_archive 硬链接保洁 (<1s)\n0%单题聚焦 -> 37%双镜头反思 -> 62%夜科学 -> 85% HANDOFF_SEAL\n(独立退修短槽免强刷水位，修完即重投)"] --> M2["中观学术准入层 (纯净三书架 × 四出口盲审)\n10MB 自愈论文包 -> 双区空白沙箱 (母本 + INCREMENTAL_DIFF)\nCORE L3 / VERIFIED_IN_TREE / REVISE / L2 + 沉船打捞"]
        M1 & M2 --> M3["宏观脉冲外环 (NGT 研讨会与《公报》)\n递归 CTE 祖先去重 -> 置顶 <6KB 极简三卡\nR1 背靠背盲发 -> R2 盲点同构交锋 -> 追辩 (≤3轮)\n休耕让槽 / 跨树合体 / 组合或饱和收敛直通 Stage 3"]
    end
```

---

## 三、全院 8 大标准角色 × 46 个内核窄工具分配总表（`CONTRACTS_SCHEMA_VERSION = "0.4.0"`）

> **净室工具集说明**：与 `v0.3.4`（45 工具）相比，`v0.4.0` 完成 3 处正名（`get_living_survey → get_library_overview`、`read_lineage_graph → pull_lineage`、`save_lineage_briefing → save_spawn_guidance`）、1 处新增（`publish_archive_map`），全院精确为 **8 个物理隔离角色 × 46 个内核窄工具**（28 只读禁写 / 7 长耗时 / 11 回合收尾；另含宿主级 `chief_get_node_recent_activity`）。

| 角色名 | 归属工程 | 外网 / 原生文件 / 终端权限 | 授权挂载的内核窄工具清单（全院去重共 **46** 个） |
| :--- | :--- | :--- | :--- |
| **`gw_chief`** (10) | 设施工程 | 零外网 · 只读 `read/glob/grep`（含工作区及外置胶囊/快照）· 零写 · 零终端 | `chief_get_overview_snapshot`, `chief_trace_entity`, `chief_read`, `chief_operate`, `chief_send_branch_note`, `chief_seed_branch`, `chief_preview_impact`, `chief_propose_control_action`, `request_internal_survey`, `get_internal_survey_report` *(+宿主 `chief_get_node_recent_activity`)* |
| **`works_engineer`** (6) | 仪器科学 | 零外网 · 仅写 `evaluators/` 与 `skills/` · 受限终端 | `get_works_engineering_queue`, `register_question_instrument`, `upgrade_instrument_with_calibration`, `recompute_stage_b_only`, `update_skill_ledger`, `resolve_works_ticket` |
| **`explorer`** (11) | 后勤与谱系 | 零外网 · 读写本节点 `worktree`（`inputs / .parent_archive / donors / .greatwall_library` 只读；62%/85% 切只读）· 受限终端 | `run_isolated_eval`, `submit_holiday_bet`, **`get_library_overview`**, `query_library_catalog`, `get_library_entry`, `request_literature_survey`, **`pull_lineage`**, `handback_to_chief`, `request_internal_survey`, `get_internal_survey_report`, `submit_works_ticket` |
| **`lineage_companion`** (13) | 后勤与谱系 | 零外网 · 只读本节点 `worktree` · 零写 · 零终端（**封存参会态物理卸载全部写与综述工具**） | **`get_library_overview`**, `query_library_catalog`, `get_library_entry`, `request_literature_survey`, **`pull_lineage`**, `get_companion_context`, **`save_spawn_guidance`**, `record_reflection_and_unlock_pull`, `submit_node_handoff`, `submit_conference_statement`, `request_internal_survey`, `get_internal_survey_report`, `submit_works_ticket` |
| **`external_surveyor`** (4) | 图书馆与评审 | **全院唯一可联网** · 物理禁读院内任何文件与表 | `get_survey_requests`, `query_academic_sources`, `publish_external_literature_card`, `submit_works_ticket` |
| **`library_chronicler`** (6) | 图书馆与评审 | 零外网 · 零终端 · 零写盘 · 只读内藏与 Stage 3 受控导出 | `get_chronicler_snapshot`, **`publish_archive_map`**, `export_stage3_final_delivery`, `get_internal_survey_task`, `publish_internal_survey_report`, `submit_works_ticket` |
| **`library_verifier`** (7) | 图书馆与评审 | 零外网 · 双区空白沙箱（`submission/` 只读 + `reviewer_scratch/` 受限 `write` + 断网终端） | `get_library_entry`（宿主强绑定 `review_id` 仅 Stage 2 解锁）, `get_blind_manuscript`, `submit_stage1_blind_ledger`, `get_unblinded_manuscript_and_peers`, `submit_stage2_unblind_verdict`, `propose_salvaged_lemma`, `submit_works_ticket` |
| **`conference_chair`** (9) | 图书馆与评审 | 零外网 · 零文件 · 零终端 | **`get_library_overview`**, `query_library_catalog`, `get_library_entry`（均免 `node_id` 直读）, `request_literature_survey`, `get_internal_survey_report`, `get_conference_dossier`, `moderate_conference_round`, `submit_conference_verdict`, `submit_works_ticket` |

---

## 四、全局体量与字数护栏分级规范（`v0.4.0`）

| 类别 | 载体 / 视图 | `v0.4.0` 规范 | 设计理由 |
| :--- | :--- | :---: | :--- |
| **高频拉取导航视图**<br>（Python 渲染纯净 Markdown） | `pull_lineage(mode="tree")` 多叉演化树图 | **`< 4 KB`** | 涵盖置顶公理、客观徽章、topics、about 与 packages，实测真实 8 棵树最大 `3,754 B` |
| | `get_library_overview`（外 JSON 元数据壳 + 内 `overview_md`） | **`<= 16 KB`**<br>*(绝不截断题面与生态地图)* | 完整保留单子题目标原文与《馆藏生态地图》不阉割，实测真实第六轮 Q3 全量仅 `15,271 B` |
| | `get_library_entry(detail_level="summary_and_api")` | **`< 4 KB`** | 挂载胶囊默认直呈摘要、精确成立域与 `CAPSULE_API.md`，杜绝 49.9KB 爆窗 |
| | `get_conference_dossier` 主席置顶首屏（三卡 + 参会概览） | **`< 6 KB`** | `hard_ledger` 首键置顶、`agenda` 零冗余污染，实测真实 Wave 5 仅 `5,049 B`（完整生态地图紧随其后） |
| **单节点微仓库与对话类** | `save_spawn_guidance` 开局导师战略寄语 | **`<= 600` 字** | 聚焦核心方向与学派边界，彻底淘汰 8,000 字五段式八股流水账 |
| | 节点微仓库 `about_md` / `topics` / `readme_md` | `15–160` 字 / `2–4` 个 / `150–3,000` 字 | 自然学术散文，硬拒泛化空标签 `'general'`，内核自动扫描 `packages_json` |
| | `37%` 外部专家双镜头问答 `turns[i]` | **`<= 1,500` 字/轮** | 解除旧版 500 字电报截断，让 Station 双镜头带公式把逻辑问清答透 |
| **档案、地图、公报与论文类** | 《馆藏生态地图》`publish_archive_map` | **`80 – 2,500` 字** | 单正文纯客观版图测绘，零路线指令 |
| | 《研讨会公报》`communique_public_md` / 委任状 / 纪要 | **取消硬字数上限**（防空 `>= 20` 字） | 完整论证收敛与组合治理；审批卡附 `<= 300` 字 `Executive Diff` |
| | 研讨会单帖 / 按需专题综述 / 微型论文包 | `<= 6,000` 字 / `200–16,000` 字 / `<= 60,000` 字（胶囊 `<= 10 MB / 64 文件`） | 大日志自动归入 `supporting/raw_logs/`，卸除打包苦役 |

---

## 五、版本演进里程碑纪要（`v0.3.0` $\to$ `v0.4.0`）

1. **`v0.3.0`**：确立微/中/宏三层分离、单写者 SQLite + `runtime_effects` 崩溃恢复、双阶段空白沙箱盲审与 Stage 3 外部不可变冻结终核。
2. **`v0.3.1`**：落地常驻总控 `gw_chief` 三层防失忆上下文、`Human-Mandate Gate` 与四态诚实回执。
3. **`v0.3.2`**：引入观测瞬间代码快照解耦、三维盲审与停码夜科学绿洲。
4. **`v0.3.3 – v0.3.4`**：退役两虚设传话角色精炼至 8 角色、解耦学派树 DAG 与 `slot_quota`、引入可逆休耕、受控学术引擎 `query_academic_sources`、强制《仪器使用手册》与判别器冻结快照直测。
5. **`v0.4.0`（净室全栈升级与通用科学品味革命——当前定稿）**：
   - 清零前六轮 14 项底层硬伤（`B-01 ~ B-14`）与深度 CLI 实测 20 项中层缺陷（`M-01 ~ M-20`）；
   - 废除五段式看板、A/B 双栏八股、`publish_tier / ADDENDUM / MARGINAL_NOTE` 与 `HANDOFF_70`，确立**类 GitHub 节点微仓库**、**`.parent_archive/` 硬链接保洁**与 **纯净三书架 × 四出口盲审（含 `VERIFIED_IN_TREE` 徽章回写与独立退修短槽免强刷水位）**；
   - 确立 **「JSON 严进 × Markdown 雅出」**（`pull_lineage(tree) < 4 KB` + `get_library_overview` 纯净 `overview_md`）；
   - 移植 Station 原版 9 维外部专家双镜头反思（`S01–S09`，`1,500` 字/轮），校准 **`0% → 37% → 62% → 85%`** 匀称节律，落地 **NGT 背靠背盲发研讨会**、递归 CTE 祖先去重、`< 6 KB` 主席首屏、仪器科纯粹科学边界与一次性判别器自动退役，并重写全部 8 份任务无关的高品味通用科学宪章。
