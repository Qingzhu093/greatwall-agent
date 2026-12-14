# GreatWall Agent `v0.5.0` 顶层架构总纲与跨手册导航（`00_INDEX`）

> **适用版本**：GreatWall Agent `v0.5.0`（`CONTRACTS_SCHEMA_VERSION = "0.4.3"` · 42 窄工具跨层契约 · 双模 DSH / 无头 ACP 多 Harness 运行底座 · Phase 0 极简开放科学工具生态）  
> **文档定位**：本文是 GreatWall Agent 架构知识库的总导航，与根目录 [`ARCHITECTURE.md`](../../ARCHITECTURE.md) 100% 对齐。全套由 **1 份总纲 + 4 篇零前提子系统详述白皮书（`ARCH_PAPER_01`–`04`）+ 1 份全量数据模型与工具契约参考手册（`04_数据模型`）** 构成，确保任何没有过往上下文的审阅者或开发协作者仅凭文档即可完整复述整座系统的运行机理并精准施工。

---

## 一、GreatWall 五大顶层设计基石

1. **第一性原理与跨学科通用性**：直面大模型在十小时级开放自主科研中的五类核心困难——局部吸引子与路灯效应、谱系知识流水账化、中央馆藏被水文淹没、群体研讨锚定坍塌与中层工程摩擦反噬科学思考——绝不针对单一赛题或数值榜单做过拟合硬编码，天然兼容纯数学定理证明、形式化验证、复杂建模与跨学科实验科学。
2. **代码兜底确定性 × 解放科学品味（工程控制论 × The Bitter Lesson）**：把并发一致性、防篡改触发器、双向沙箱、槽位守恒、远端原件物理不可变与超大纯数据优雅省略 100% 下沉到确定性的 Python/SQLite 与 Node 宿主代码中；把微仓库 Push/Clone 策展与科研探索完全交还给 8 份通用高品味角色宪章。
3. **全院一统「工作区 + 类 Git 两层视图（View + Clone）」× CQRS 读写分离（JSON 严进，Markdown 雅出）**：写入一律走强类型 JSON Tool Schema 落单写者 SQLite；阅读面全院统一为两层协议——第一层轻索引目录 View（谱系 `pull_lineage(tree) <10KB`、图书馆 `get_library_overview <12KB`、会议首屏 `<24KB`、前辈结账手记目录 `<5KB`）由确定性 Python 实时渲染；第二层深度源码、论文胶囊与完整《结账手记》通过 `pull_lineage(checkout)`、`get_library_entry` 与本地只读投影（`.greatwall_donors/_wave_<W>_checkout_notes.md`）落盘至工作区，由探索者、伴随导师、参会代表与算力官统一使用原生只读 `read / glob / grep` 精准查阅，彻底杜绝 MCP 返回大坨正文撞 50 KB Spill。
4. **极简开放科学工具生态与验收权威解耦**：不在仪器科堆砌繁琐的官僚分类门禁与新数据库表，而是通过 Phase 0 轻量声明文件 `phase0_ecosystem.json` 将外部标准科学 MCP（如内置只读 `SymPy` 插件）、`agentskills.io` `SKILL.md` 与 `cli_runner` 命令行工具一键接入，按开放/封闭角色白名单安全分发，并将普通科研工具与题面显式官方验收基准彻底解耦。
5. **宿主无关双模运行与物理/业务门禁清晰二分**：同一套 Python 单写者内核同时服务 DSH 原生插件与无头 Per-Session 动态 HTTP/SSE MCP 网关 + 四家去污 ACP v2/v1 多 Harness 驱动；宿主物理限制（如 50KB Spill 落盘、上下文上限、进程树清理与流式思考超时）由底层分页、轻索引、流式静止看门狗与权限回调轻沙箱静默化解，插件自身业务门禁统一收敛为「提示词清晰软引导 + 2.5–3 倍宽松防爆熔断 + 单一配置源」。

---

## 二、整座系统的三层运行画面与四大正交工程

```mermaid
flowchart LR
    E1["设施工程 (ARCH_PAPER_01)\n双模单写者底座(DSH插件 × Per-Session动态MCP网关 + 四家去污ACP驱动)\n流式看门狗 / 权限回调轻沙箱 / .greatwall_trace投影 / Parse 0 异构路由\n主线 × 总预备队 × 退修三通道槽位 / 温和退场 / gw_chief 总控"] -.->|"支撑稳健运行、跨宿主解耦、物理隔离与人机协同"| CORE
    E2["仪器科学工程 (ARCH_PAPER_02)\nPhase 0 极简开放科学工具生态（零新表 · 开放白名单 × 封闭剔除）\n外部标准科学 MCP(内置 SymPy) / agentskills.io SKILL.md / cli_runner\n工具用途与官方验收解耦 · 不可变观测本 [Obs-###] · 四态隔离"] -.->|"提供开放跨学科测量与可复现实验收据"| CORE
    subgraph CORE["科研探索、颠倒双盲审、多专题综述与双场无主席海报研讨 × 三席算力制衡主干"]
        M1["微观与谱系层 (ARCH_PAPER_03 · 后勤与谱系)\n正线演化树 × 独立稿件退修轨双列解耦 · Git 路线 B+（硬链接 · Post-Seal GC）\n立树基因与学派独立性 · 伴随 0..2 零凑数弹性池 · 固定极简顶部提示词保 KV Cache\n前辈会议结账手记自动本地只读投影 (.greatwall_donors/_wave_<W>_checkout_notes.md)\n主线/预备队：0% → 37% 博导反思(含 PIVOT_CONSTRUCTIVE_BET) → 62% 双拍夜科学(24题) → 85% 双拍传灯\n对称交融 + 可逆休耕（归档不下放）· 退修纯叶子双模式（修 FIX / 捞 SALVAGE）"] --> M2["中观学术准入层 (ARCH_PAPER_04 · 颠倒双盲审)\nStage 1 零沙箱/零终端/<28KB 分页价值横评与去重（水稿仅死于此）\nStage 2 真双盲沙箱红队验真（源码零篡改 + 结构化安全脱敏 + deliverables 镜像 + 开放脱敏公共馆藏）\n极简三出口合流：通过 (CORE L3/Tree-Verified) · 修 (直通 S2) · 捞 (沉 L2 + 重走 S1)"]
        M1 & M2 --> M3["宏观图书馆 × 双场无主席海报会 × 三席算力制衡 (ARCH_PAPER_04)\n学术双场(零主席·零算力账)：封存一线只读 Fork + 2 位首轮异步异构客座学者\n场1(R1盲挂海报→R2微批次逛摊→R3反共识结账) → 同会话双纪要(详尽备忘录 ACTIVE / ~750字轻导引 SUPERSEDED) → 场2\n三席独立算力局：2 位未参会算力顾问背靠背出谋 + 1 位无状态终裁官落槌 10 类动作(新树/合体2波保护) · 收敛硬需人类审批"]
    end
```

---

## 三、全院 8 大标准角色 × 内核窄工具分配总表（42 窄工具跨层契约）

全院精确固化为 **8 类物理隔离标准角色 Preset × 42 个内核窄 MCP 工具**（另加宿主级只读追踪工具 `chief_get_node_recent_activity`；在双场无主席海报研讨与三席算力制衡局中，宿主通过阶段精确白名单动态裁剪工具子集，复用 `explorer` 与 `conference_chair` 两套只读安全底座承载一线封存 Fork、客座理论学者、独立算力顾问与算力终裁官；完整参数签名与行为契约见 [`04_数据模型`](./agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)）：

| 角色名 | 归属工程 | 外网 / 原生文件 / 终端物理边界 | 授权挂载的内核窄工具清单 |
| :--- | :--- | :--- | :--- |
| **`gw_chief`** (9) | 设施工程 | 零外网 · 只读 `read/glob/grep`（含工作区及外置胶囊/快照）· 零写 · 零终端 | `chief_get_overview_snapshot`, `chief_trace_entity`, `chief_read`, `chief_operate`, `chief_send_branch_note`, `chief_seed_branch`, `chief_preview_impact`, `chief_propose_control_action`, `request_topic_survey` *(+宿主 `chief_get_node_recent_activity`)* |
| **`works_engineer`** (5) | 仪器科学 | 零外网 · 仅写 `evaluators/` 与 `skills/`（只读 `worktrees/` 禁终端触碰）· 受限终端 | `get_works_engineering_queue`, `register_question_instrument`, `upgrade_instrument_with_calibration`, `recompute_stage_b_only`, `resolve_works_ticket` |
| **`explorer`** (11) | 后勤与谱系 | 零外网 · 读写本节点 `worktree`（本地轻 `git init` 零 remote；只读区物理保护；37%/62%/85% 动态切只读；**封存参会态由宿主零污染只读 Fork，卸载写与终端工具、仅开放查馆、跨树只读 Clone、读帖与发海报/逛摊/结账**）· 受限终端 | `run_isolated_eval`, `submit_holiday_bet`, `get_library_overview`, `get_library_entry`, `request_literature_survey`, `request_topic_survey`, `pull_lineage`, `handback_to_chief`, `submit_conference_statement`, `read_conference_posts`, `submit_works_ticket` |
| **`lineage_companion`** (12) | 后勤与谱系 | 零外网 · 只读 `read/glob/grep`（本节点 `worktree`）· 零写 · 零终端（固定精简顶部提示词保 95%+ KV Cache，4 阶段任务书走 User Message；在传统单主席兼容模式参会时动态卸载全部写工具） | `get_library_overview`, `get_library_entry`, `request_literature_survey`, `request_topic_survey`, `pull_lineage`, `get_companion_context`, `save_spawn_guidance`, `record_reflection_and_unlock_pull`, `submit_node_handoff`, `submit_conference_statement`, `read_conference_posts`, `submit_works_ticket` |
| **`external_surveyor`** (4) | 图书馆与评审 | **全院唯一可联网**（受控学术引擎 + 开放 `web_search / web_fetch`）· 物理禁读院内一切文件与表 · 零终端 | `get_survey_requests`, `query_academic_sources`, `publish_external_literature_card`, `submit_works_ticket` |
| **`library_chronicler`** (6) | 图书馆与评审 | 零外网 · 零终端 · 零写盘 · 只读内藏与 Stage 3 受控冻结导出 | `get_chronicler_snapshot`, `read_chronicler_items`, `publish_topic_survey`, `export_stage3_final_delivery`, `read_conference_posts`, `submit_works_ticket` |
| **`library_verifier`** (7) | 图书馆与评审 | 零外网 · **Stage 1**：零沙箱零原生工具；**Stage 2**：全新空白异会话双区盲沙箱（`submission/` 只读且源码零篡改 + `reviewer_scratch/` 可写 + 断网终端） | **Stage 1**：`get_triage_manuscript_and_peers`, `get_library_overview`, `get_library_entry`, `submit_stage1_triage_decision`, `submit_works_ticket`<br>**Stage 2**：`get_blind_verify_sandbox`, `get_library_overview`（脱敏只读）, `get_library_entry`（脱敏只读 `L3/L2/R/SURVEY/INST`）, `submit_stage2_verify_verdict`, `submit_works_ticket` |
| **`conference_chair`** (11)<br>*(承载客座学者与三席算力官只读沙箱底座)* | 图书馆与评审 | 零外网 · **专属只读研讨会工作区 `conference_sandboxes/<conf_id>/` + 原生 `read/glob/grep`** · 零写 · 零终端 · 跨树全院只读 `pull_lineage` / `get_library_entry` 本地 Clone（按席位精确裁剪工具白名单） | `pull_lineage`, `get_library_overview`, `get_library_entry`, `request_literature_survey`, `request_topic_survey`, `submit_conference_statement`, `get_conference_dossier`, `read_conference_posts`, `moderate_conference_round`, `submit_conference_verdict`, `submit_works_ticket` |

*(注：旧版 `query_library_catalog`、`publish_archive_map`、`update_skill_ledger` 与反客为主的 `propose_salvaged_lemma` 均已正式退役——沉船打捞统一收口为 Stage 2 填 `salvage_target_md` 派原节点退修轨【捞 `SALVAGE`】并重走 Stage 1；完整契约见 [`04_数据模型`](./agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)。)*

---

## 四、双层门禁总览：宿主物理门禁 vs 插件业务弹性缓冲（单一配置源 `config.json`）

### 4.1 A 类：宿主物理门禁（由内核与驱动层静默化解，绝不让模型撞墙）

| 宿主物理限制 | 真实边界 | GreatWall 内核与驱动层的静默规避设计 |
| :--- | :---: | :--- |
| **MCP 单次返回 Spill 阈值** | `>= 50 KB` 触发落盘 | 所有读工具在 `10–36 KB` 合理区间内静默避开 50 KB 红线，且**永久禁止靠静默清空核心语义字段凑字节**：`pull_lineage(tree) < 10 KB`、`get_library_overview` 轻索引（含 Phase 0 授权开放插件名录、不含综述全文，`< 12 KB`）、`get_library_entry` 本地 Clone 仅返 `< 1.5 KB` 大纲、`get_companion_context(PRE_SPAWN)` 将本树/双亲完整会议《结账手记》投影至 `.greatwall_donors/_wave_<W>_checkout_notes.md` 并仅返轻量目录、`get_conference_dossier` 零删减三卡首屏 `< 24 KB`、`get_chronicler_snapshot < 28 KB`（绝不截断 `question_goal_md`）、`get_triage_manuscript_and_peers < 28 KB` 分页、`read_conference_posts / read_chronicler_items < 36 KB` 分批、`get_blind_verify_sandbox < 15 KB` |
| **单会话上下文窗口上限与前缀缓存失真** | `W = min(360k, 物理窗口)` | 按异构底模物理窗口自适应计算 `W`；ACP 驱动严采 `usage_update.used`（`context_used_tokens`）而非易受 Prefix Cache 失真的单步 `input_tokens`，执行 `0% → 37% → 62% 双拍 → 85% 双拍` 清醒交班 |
| **深度推理耗时、目录沙箱与子进程树隔离** | 长思考超时、宿主机路径安全与 Windows 孤儿进程 | DSH `fs.realpathSync` 双向守卫 / ACP `session/request_permission` 回调轻沙箱；流式静止看门狗（持续收到思考块或在途工具不误杀）；`$/cancelRequest` 实时杀子进程树；Windows `win32_job_guard`（隔离评测 3GB/4GB 硬限 + ACP 宿主退出 `TerminateJobObject` 零孤儿清树） |

### 4.2 B 类：插件业务门禁（提示词软引导 + 2.5–3x 宽松防爆熔断，统一收口于 `config.json`）

所有面向大模型的写作与打包业务约束均遵循同一哲学——**提示词讲清高质量写作目标，代码层只放 2.5–3 倍宽松防爆熔断，绝不因为模型多写了几十个字或实验多产了几个纯数据文件就报错打断**：

| 载体 / 机制 | 提示词倡导目标值（软引导） | 代码层宽松防爆熔断（硬上限） | 详情所在章节 |
| :--- | :---: | :---: | :--- |
| **开局战略寄语 `save_spawn_guidance`** | `<= 600` 字（双轨清晰） | **`2,400` 字** | [`ARCH_PAPER_03 §3.1`](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) |
| **节点一句话简介 `about_md`** *(自动回填 `headline_summary` 徽章)* | `15–160` 字 | **`600` 字**（徽章 `240` 字） | [`ARCH_PAPER_03 §3.1`](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) |
| **节点微仓库 `readme_md`** | `300–3,000` 字（自然散文） | **`12,000` 字** | [`ARCH_PAPER_03 §3.1`](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) |
| **学派独立性锚点（无置顶公理）** | 不可变 `mechanism_signature` + `orthogonal_contrast` | **永久移除 `pinned_axioms_json` 业务暴露**，以独立性四根承重柱护航 | [`ARCH_PAPER_03 §2.1`](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) |
| **37% 博导元反思（`S01–S11` 抽 2 维 + `<=12KB` 配对时间线）** | `1–2` 轮（硬顶 3 轮），`<= 1,500` 字/轮 | **`4,000` 字/轮** | [`ARCH_PAPER_03 §5.1`](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) |
| **62% 夜科学赌注各栏 `submit_holiday_bet`** | `100–600` 字/栏 | **`2,000` 字/栏** | [`ARCH_PAPER_03 §5.1`](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) |
| **专题综述 `publish_topic_survey`（独立多篇）** | `1,500–8,000` 字/篇 | **`24,000` 字/篇** | [`ARCH_PAPER_04 §3`](./ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md) |
| **盲审退修硬伤清单 `revision_requests`** | `1–3` 条，每条 `<= 300` 字 | **单条 `1,000` 字** | [`ARCH_PAPER_04 §4`](./ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md) |
| **研讨会单帖 / 《研讨会公报》** | 单帖 `<= 4,000` 字；公报凝练 | **单帖 `12,000` 字；公报无硬上限** | [`ARCH_PAPER_04 §5.5`](./ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md) |
| **论文胶囊打包（`papers/<slug>/`）** | `paper.md <= 120 KB`（总正文/单文件熔断 `1 MB`）；`<= 10 MB` | **`64` 核心文件（含 `.jsonl` 与同级 `deliverables/{code,logs,dev}` 镜像）；超量/超大纯数据优雅省略并写 `OMITTED_LARGE_DATA.md`，绝不阻断交班** | [`ARCH_PAPER_04 §2.3`](./ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md) |
| **前沿排班优先级与弹性池** | 伴随按实填报 **`0..2` 条（零凑数，允许 `[]`）** + `priority` 四档 `1–100` | **弹性缓冲上限 `max(12, slot_quota * 6)`**（淘汰权收归研讨会算力区 `MANAGE_FRONTIER_POOL`） | [`ARCH_PAPER_03 §6`](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) |

---

## 五、按场景快速查证索引

遇到相互矛盾的叙述，先确定运行入口、角色、阶段和证据。默认学术会看图书馆卷的双场海报流程，兼容单主席只解释历史会议。无头宿主的执行能力看设施卷的原生驱动和本机实际回执。数据库可接受什么看数据卷，谁可以在此刻调用还要看角色绑定和相位。工具签名里保留一个参数，不能据此推断每个角色都能使用它。

以一次错误猜想为例。探索者可以在本树留下未经验证的笔记，伴随可将反例和复活条件封存。编辑只判断这项主张若成立能增加什么。复验者须重新找证据。只有形成可定位的馆藏记录后，编年官才有可引用的材料。后来者读了反例、改变了自己的实验，才形成一次可以核查的知识复用。


| 我现在想搞清楚…… | 直接翻阅 |
| :--- | :--- |
| 整座系统如何防并发撕裂、沙箱怎么防逃逸、总预备队槽位怎么用、两类门禁怎么划界？ | [`ARCH_PAPER_01_设施工程`](./ARCH_PAPER_01_设施工程_Infrastructure_Engineering.md) |
| 以后怎么接入 Lean 4 / C++ / RDKit / 开放社区科学 MCP 插件？`BENCHMARK_GATE` 和普通科研工具怎么解耦？ | [`ARCH_PAPER_02_仪器科学工程`](./ARCH_PAPER_02_仪器科学工程_Instrument_Science_Engineering.md) |
| 谱系树和类 GitHub 微仓库怎么流转？37%/62%/85% 怎么配合？退修纯叶子和普通节点有什么区别？ | [`ARCH_PAPER_03_后勤工程`](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) |
| 图书馆轻索引和双路径多篇专题综述怎么分工？颠倒双盲审怎么回到学术真双盲？双场无主席海报学术会、双纪要、三席独立算力制衡局与人类收敛门禁怎么走？ | [`ARCH_PAPER_04_图书馆工程`](./ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md) |
| 某张表有哪些列、哪条触发器锁了什么字段、某个 MCP 工具的精确参数签名与热迁移规程？ | [`04_数据模型与工具契约`](./agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md) |
