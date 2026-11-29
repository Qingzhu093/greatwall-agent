# GreatWall Agent 历史演进与设计归档总馆（`docs/archive/`）

> **整理原则（严格区分「开源后」与「未开源时期」两条文件历史）**：  
> 本目录收录 GreatWall Agent 的全部可读历史设计文档、施工手册、转交踩坑复盘与真机审计报告，并按照**真实诞生时间与仓库文件历史**严格拆分为两大板块：**以开源后（Post-OSS）版本轨迹为主轴**，同时完整保留**未开源内部研发期（Pre-OSS）**的全部演进资产。
>
> **现行有效文档（`v0.3.2`）请直接查阅主干目录**：
> - 根目录权威总览：[`README.md`](../../README.md) ｜ [`ARCHITECTURE.md`](../../ARCHITECTURE.md) ｜ [`ROADMAP.md`](../../ROADMAP.md) ｜ [`REFERENCES.md`](../../REFERENCES.md)
> - 现行 `v0.3.2` 完整施工手册：[`docs/greatwall_v0_3_2_architecture_and_engineering_manual.md`](../greatwall_v0_3_2_architecture_and_engineering_manual.md)
> - 现行 `v0.3.2` 四大子系统架构论文与 DDL：[`docs/agent_kb_v0_3/README.md`](../agent_kb_v0_3/README.md)
> - 现行通用 DSH `0.2.2-rc.5` 开发手册（跨版本长期有效）：[`docs/dsh_development_handbook.md`](../dsh_development_handbook.md)
> - 本地重型原始快照（旧版插件源码、早期 `.agents` 运行日志与压测仓库，不推 GitHub）：[`/archive/README.md`](../../archive/README.md)

---

## 一、开源后 vs 未开源时期：两套版本号与标题体系对照（必读防踩坑）

本项目在 **2026-11-23（commit `7511cc4`）正式开源** 前后，存在**两套完全不同的版本号与文档标题体系**，且两段时期的文件历史并不重合：

| 对比维度 | 未开源内部研发期（Pre-OSS，2026-11-09 ~ 11-23 `f1d0186`） | 正式开源期（Post-OSS，2026-11-23 `7511cc4` ~ 至今 `v0.3.2`） |
| :--- | :--- | :--- |
| **项目名与 README 主标题** | `# 长城科研共同体 V6-Up (v2.2)` → `# 长城科研共同体 V6-Up (v3.0) · GreatWall Agent` | `# GreatWall Agent（长城）`（标准开源双语入口 `README.md` / `README_EN.md`） |
| **版本号体系** | 内部代号 **`V6` → `V6-Up v1.0 / v2.0 / v2.2 / v3.0`**（`dsh_plugin/package.json` 依次为 `2.2.0` → `3.0.0`），并辅以 **第 1–7 轮实机测试** 编号 | GitHub Releases 语义化版本（SemVer）：**`v0.1.0-alpha.1` → `v0.1.0-alpha.4` → `v0.2.0-alpha.1` → `v0.2.1-alpha.1` → `v0.2.2-alpha.1` → `v0.3.0-alpha.1..3` → `v0.3.1` → `v0.3.2`** |
| **过渡期交叠的真实历史（防混淆！）** | `pre_oss/04_v3.0_final_pre_oss/` 下的 `04` 白皮书(`v3.0`)、`05` 思辨集、`09` 工程总说明书(`v3.0`)、`agent_kb/` 和 `PROJECT.md` **全部定稿于未开源时期的 2026-11-22（`6d62f5a`）** | 开源初期（`v0.1.0-alpha.1` ~ `v0.2.2-alpha.1`），**新写了开源门面 `ARCHITECTURE.md`（首次引入“四大工程”对外叙事并与“一委三部”并行映射）**，而未开源遗留的 `docs/architecture/`、`docs/agent_kb/`、`docs/round*_audit/` 与 `package.json` 中的 `"3.0.0"` 在仓库中保留到了 `v0.2.2-alpha.1`；直到 **`v0.3.0-alpha.1` (`12de840`)** 才将 `package.json` 切为 `0.3.0-alpha.1`，并于 **`v0.3.0-alpha.2` (`b04f743`)** 将未开源时期的旧文档全部移出主干归档 |
| **顶层与施工文档标题风格** | **中文流水号混编 + 长中文副标题**：`手写project.md`、`PROJECT.md`、`01/02/03`（Teamwork 调研与落地）、`04`（论文融合专报 / 白皮书 v3.0）、`05`（思辨絮语集）、`09`（实施侧工程交接 / 零前提工程总说明书）；实机复盘顺延编为 `06/07/08`；第 4–5 轮审阅使用收件人公文体（`01_交顶层设计者_...`、`02_交中层实施_...`） | **标准开源根文件 + 英文工程域 / 语义版本蛇形命名**：`ARCHITECTURE.md`、`ROADMAP.md`、`REFERENCES.md`、`docs/agent_kb_v0_3/ARCH_PAPER_01~04`、`docs/dsh_development_handbook.md`、`docs/handover_manual_v020.md`、`docs/greatwall_v0_3_2_architecture_and_engineering_manual.md` |
| **知识库组织口径** | `agent_kb/00~06`：按早期组织隐喻编排（一委三部、五车道复苏、三本账、Auditor、工造司 RQGM） | `docs/agent_kb_v0_3/`：按四大正交工程域独立成篇（设施工程 / 仪器科学工程 / 后勤工程 / 图书馆工程 + 精确 SQLite DDL） |

---

## 二、开源后版本总览（主轴：`oss_history/` + Git 精确溯源）

开源后的所有正式架构演进均有完整的 **GitHub Releases / Git Tag / Commit 轨迹**（详见 [`oss_history/RELEASE_TIMELINE.md`](./oss_history/RELEASE_TIMELINE.md)）：

| 开源版本 | 发布日期 | Git Tag / Commit | `package.json` | 本版核心演进与文档状态 |
| :--- | :--- | :--- | :--- | :--- |
| **`v0.1.0-alpha.1 ~ .3`** | 2026-11-24 | `2f7930d` → `7d27b06` | `3.0.0`（沿用） | Apache-2.0 正式开源；**首次启用开源文档体系**（`ARCHITECTURE.md` `v0.1-alpha` 引入四大工程与“一委三部”映射、`README_EN.md`、37 篇 `docs/paper_study/`）；未开源时期的 `docs/architecture/`、`docs/agent_kb/`、`docs/round7_report/` 原样保留在仓库中 |
| **`v0.1.0-alpha.4`** | 2026-11-25 | `cdc1d62` | `3.0.0`（沿用） | Stage-1 后端结构解耦、32 窄工具单契约源（`tool_registry.py`）与架构防腐门禁（标记 Unreviewed） |
| **`v0.2.0-alpha.1`** | 2026-11-25 | `476f5f3` | `3.0.0`（沿用） | **重大底座重构**：DSH `0.2.2-rc.5` 原生对齐、Cordis 4.1 Standard Schema、双线程池并发 + SQLite 单写者锁；`ARCHITECTURE.md` 更新至 `v0.2.0-alpha.1`；踩坑复盘归档于 [`oss_history/v0.2.0-alpha.1/handover_manual_v020.md`](./oss_history/v0.2.0-alpha.1/handover_manual_v020.md) |
| **`v0.2.1-alpha.1 ~ v0.2.2-alpha.1`** | 2026-11-26 | `27afdb5` → `66c1f3c` | `3.0.0`（代码未动） | **纯文档定稿里程碑**：新增并定稿 `docs/agent_kb_v0_3/`（`v0.3` 四大工程论文、Superagent `gw_chief` HCI、SQLite 迁移契约），同时独立发布长期有效的 [`docs/dsh_development_handbook.md`](../dsh_development_handbook.md) 与 `handover_manual_v020.md` |
| **`v0.3.0-alpha.1 ~ .3`** | 2026-11-26 ~ 27 | `12de840` → `5b0a2a1` | `0.3.0-alpha.1` → `.3` | **全面升级至 `v0.3` 现代架构**：代码与版本号统一对齐 SemVer；在四大工程框架下升级为三层职责分离 + 常驻总控 `gw_chief` + 10 角色 44 工具 + 波次研讨会 + 45% 人工接管 + DAG 树 UI；`v0.3.0-alpha.2` 重写 `ARCHITECTURE.md` 并将未开源时期旧文档移出主干 |
| **`v0.3.1`** | 2026-11-27 | `046b083` | `0.3.0-alpha.3` | 新增 Operator Plane 控制面、版本化运行编排（Run Arrangements）、常驻 `gw_chief` 与前端全面对齐 |
| **`v0.3.2`（现行）** | 2026-11-29 | `7f9ec5d` | `0.3.2` | 反路灯三维盲审、`360k` 窗口 + 52% 停码夜科学、两轮点对点研讨会、院内专题综述、观测代码快照、53 窄工具 + 33 表 + 完整施工手册 [`docs/greatwall_v0_3_2_architecture_and_engineering_manual.md`](../greatwall_v0_3_2_architecture_and_engineering_manual.md) |

---

## 三、按文档职能交叉比对索引（快速找齐同类文档）

### 1. 顶层思想与架构白皮书
- **【未开源 · 思想原点】**：[`pre_oss/01_manifesto/手写project.md`](./pre_oss/01_manifesto/手写project.md)（2026-11-09，钱学森工程控制论与 AI for Science 第一性纲领）
- **【未开源 · 过程演进快照（4 个已去重节点）】**：
  1. [`pre_oss/03_design_snapshots/01_20261118_pre_round2_v1_dsh/`](./pre_oss/03_design_snapshots/01_20261118_pre_round2_v1_dsh/) — 迁入 DSH 初期、第二轮测试前原稿
  2. [`pre_oss/03_design_snapshots/02_20261119_post_round4_v2.2/`](./pre_oss/03_design_snapshots/02_20261119_post_round4_v2.2/) — 二轮复盘减法收敛后的 `v2.2` 定稿（第四轮测试基准）
  3. [`pre_oss/03_design_snapshots/03_20261121_v3.0_draft/`](./pre_oss/03_design_snapshots/03_20261121_v3.0_draft/) — 第四轮复盘后“去过拟合通用科研版”`v3.0` 初稿
  4. [`pre_oss/03_design_snapshots/04_20261121_v3.0_pre_round5/`](./pre_oss/03_design_snapshots/04_20261121_v3.0_pre_round5/) — 改写为自包含白皮书后的第五轮修订前基准
- **【未开源 · 终稿定版（`V6-Up v3.0`，2026-11-22）】**：
  - [`pre_oss/04_v3.0_final_pre_oss/architecture/04_长城 Agent V6-Up：面向长周期自主科学发现的多智能体系统架构白皮书（v3.0）.md`](./pre_oss/04_v3.0_final_pre_oss/architecture/04_长城%20Agent%20V6-Up：面向长周期自主科学发现的多智能体系统架构白皮书（v3.0）.md)
  - [`pre_oss/04_v3.0_final_pre_oss/architecture/05_V6Up架构演进思辨与文献取舍絮语集.md`](./pre_oss/04_v3.0_final_pre_oss/architecture/05_V6Up架构演进思辨与文献取舍絮语集.md)
  - [`pre_oss/04_v3.0_final_pre_oss/PROJECT_v0.2.md`](./pre_oss/04_v3.0_final_pre_oss/PROJECT_v0.2.md)（原根目录 `PROJECT.md`，内容为内部 `v3.0` 入口总览，归档时留名为 `PROJECT_v0.2.md`）
- **【开源后 · 历史版 `ARCHITECTURE.md` 与 `agent_kb_v0_3`】**：通过 [`oss_history/RELEASE_TIMELINE.md`](./oss_history/RELEASE_TIMELINE.md) 中的 `git show` / `git diff` 精准查阅 `v0.1.0-alpha.1` / `v0.2.0-alpha.1` / `v0.2.2-alpha.1` / `v0.3.0-alpha.2` 原文
- **【开源后 · 现行 `v0.3.2`】**：[`ARCHITECTURE.md`](../../ARCHITECTURE.md) & [`docs/agent_kb_v0_3/`](../agent_kb_v0_3/README.md)

### 2. 工程施工手册与知识库
- **【未开源 · Teamwork 早期落地稿】**：[`pre_oss/02_teamwork_and_v1/03_V6一委三部架构落地指南.md`](./pre_oss/02_teamwork_and_v1/03_V6一委三部架构落地指南.md)（仅供参考，内含已废弃早期草案）
- **【未开源 · `V6-Up v3.0` 零前提工程总说明书与知识库】**：
  - [`pre_oss/04_v3.0_final_pre_oss/architecture/09长城 Agent V6-Up（v3.0）零前提工程架构与系统开发总说明书.md`](./pre_oss/04_v3.0_final_pre_oss/architecture/09长城%20Agent%20V6-Up（v3.0）零前提工程架构与系统开发总说明书.md)
  - [`pre_oss/04_v3.0_final_pre_oss/agent_kb/00_INDEX_Agent知识库总导航与必读映射.md`](./pre_oss/04_v3.0_final_pre_oss/agent_kb/00_INDEX_Agent知识库总导航与必读映射.md)（含 7 角色 Prompt 武器库 `05` 与文献行号索引 `06`）
- **【开源后 · 现行 `v0.3.2` 施工总手册】**：[`docs/greatwall_v0_3_2_architecture_and_engineering_manual.md`](../greatwall_v0_3_2_architecture_and_engineering_manual.md) & [`agent_kb_v0_3_04` 精确 DDL](../agent_kb_v0_3/agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)

### 3. 转交建议书、纠偏令与宿主开发指南（重点高亮“至今仍有用”的文档）
- **【开源后 · 长期有效 · 现行主干】DSH `0.2.2-rc.5` 开发手册**：[`docs/dsh_development_handbook.md`](../dsh_development_handbook.md) — 纯客观、去业务化的 Cordis / Preset / Schema / Windows 避坑权威手册，对当前及后续开发均直接有效。
- **【开源后 · 高参考价值 · 推荐必读】`v0.2.0-alpha.1` 转交手册与 12 坑复盘**：[`oss_history/v0.2.0-alpha.1/handover_manual_v020.md`](./oss_history/v0.2.0-alpha.1/handover_manual_v020.md) — 详录单写者锁心法、Cordis `~standard` 校验、事务内 `raise` 回滚补偿等 12 条真实深坑与根治方案，底层工程底线至今适用。
- **【未开源 · 早期交接与纠偏档案】**：
  - [`pre_oss/02_teamwork_and_v1/转交档案_Teamwork实施流程与已实现技术细节详录.md`](./pre_oss/02_teamwork_and_v1/转交档案_Teamwork实施流程与已实现技术细节详录.md)
  - [`pre_oss/02_teamwork_and_v1/Teamwork阶段审阅与架构纠偏指令报告.md`](./pre_oss/02_teamwork_and_v1/Teamwork阶段审阅与架构纠偏指令报告.md)

### 4. 未开源时期真机实战审计与科研实验报告（`pre_oss/05_field_audits/`）
- [`round1_audit/`](./pre_oss/05_field_audits/round1_audit/) — `06` QuarticOscillator 首轮实机复盘与功能对账
- [`round2_audit/`](./pre_oss/05_field_audits/round2_audit/) — `07` 第二轮（CUMCM B 题）全链路复盘、`08` 审阅质询与架构重整报告，以及 `audit_A ~ audit_E` 五份专项取证报告
- [`round4_audit/`](./pre_oss/05_field_audits/round4_audit/) — 针对 `v2.2` 第四轮测试的顶层原文对照稿、中层验收清单（原版 & 对齐版）及 `第六轮审阅（针对第四轮测试）.md`
- [`round5_audit/`](./pre_oss/05_field_audits/round5_audit/) — 第五轮深度法医报告、顶层驳斥纠偏令与修订交底书
- [`round7_report/`](./pre_oss/05_field_audits/round7_report/) — **第 7 轮实机测试科研实验报告**（LaTeX 源码 `main.tex`、`references.bib`、图表 `figures/` 及 PDF 成品，曾随 `v0.1.0-alpha.2` 打包发布于 GitHub Release）

### 5. 未开源早期背景调研（`pre_oss/02_teamwork_and_v1/`）
- [`01_现状痛点诊断与第一性任务重构报告.md`](./pre_oss/02_teamwork_and_v1/01_现状痛点诊断与第一性任务重构报告.md)（V1–V4 实战教训背景）
- [`02_RSI与AIforscience跨领域前沿调研报告.md`](./pre_oss/02_teamwork_and_v1/02_RSI与AIforscience跨领域前沿调研报告.md)（早期综述，开源后已升级为 [`docs/paper_study/`](../paper_study/README.md) 37+ 篇深度研读库）

---

## 四、目录结构一览

```text
docs/archive/
├── README.md                                  # 本总索引（两套标题体系译码 + 跨代交叉比对入口）
├── oss_history/                               # 【开源后时期】Post-OSS（2026-11-23 ~ 至今）
│   ├── RELEASE_TIMELINE.md                    # 开源全版本 GitHub Release 轨迹与一键 git diff/show 命令
│   └── v0.2.0-alpha.1/
│       └── handover_manual_v020.md            # v0.2.0-alpha.1 开发转交手册与 12 坑复盘
└── pre_oss/                                   # 【未开源时期】Pre-OSS 内部代号 V6 / V6-Up（2026-11-09 ~ 11-23）
    ├── 01_manifesto/                          # 手写project.md（思想原点）
    ├── 02_teamwork_and_v1/                    # 01/02/03 报告、Teamwork 转交档案与纠偏令
    ├── 03_design_snapshots/                   # 4 个严格递进的内部演化快照（已按 SHA256 去重）
    │   ├── 01_20261118_pre_round2_v1_dsh/
    │   ├── 02_20261119_post_round4_v2.2/
    │   ├── 03_20261121_v3.0_draft/
    │   └── 04_20261121_v3.0_pre_round5/
    ├── 04_v3.0_final_pre_oss/                 # 未开源终稿 V6-Up v3.0（2026-11-22 定稿）
    │   ├── PROJECT_v0.2.md                    # 原根目录 PROJECT.md（内部 v3.0 总入口）
    │   ├── architecture/                      # 04 白皮书(v3.0)、05 思辨絮语集、09 零前提工程总说明书
    │   └── agent_kb/                          # 00~06 完整知识卡与 7 角色 Prompt 武器库（已去重）
    └── 05_field_audits/                       # 第 1、2、4、5 轮实机法医审计 + 第 7 轮科研实验报告
        ├── round1_audit/
        ├── round2_audit/
        ├── round4_audit/
        ├── round5_audit/
        └── round7_report/
```
