# GreatWall Agent 开源后全版本演进时间线与 GitHub/Git 精确溯源（`oss_history/`）

> **权威依据**：本时间线逐条核自 [GitHub Releases (`Qingzhu093/greatwall-agent`)](https://github.com/Qingzhu093/greatwall-agent/releases)、本地 Git Tag 与提交历史（`7511cc4` → `7f9ec5d`）。  
> **说明**：开源后各版本的 `README.md`、`ARCHITECTURE.md`、`ROADMAP.md`、`REFERENCES.md` 与 `docs/agent_kb_v0_3/*` 均受 Git 全量追踪，因此无需在本地重复拷贝多套副本；通过下方精确 Commit / Tag 即可随时做任意两版之间的逐行交叉比对。

---

## 一、开源后版本全轨迹（`v0.1.0-alpha.1` → `v0.3.2`）

| 开源版本 | 日期 | Git Tag / Commit | `dsh_plugin/package.json` | GitHub Release 状态 | 核心变更与文档状态（标注详略） |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **开源准备** | 2026-11-23 | `7511cc4` | `3.0.0` | — | 新增 Apache-2.0 `LICENSE`、`NOTICE`、`CONTRIBUTING.md`、`ARCHITECTURE.md`、`ROADMAP.md`、`REFERENCES.md`，将 `README.md` 标题切换为 `# GreatWall Agent（长城）`；**首次在 `ARCHITECTURE.md` 中提出“四大工程”对外叙事并与“一委三部”并行映射** |
| **`v0.1.0-alpha.1`** | 2026-11-24 | `2f7930d` | `3.0.0` | Tag | 首个开源语义化预发布版；移除 README/CONTRIBUTING 中的脚本化 mock 测试命令 |
| **`v0.1.0-alpha.2`** | 2026-11-24 | `f464be0` → `02a18b0` | `3.0.0` | Release（较简明） | 规范 SemVer 预发布命名；新增英文 `README_EN.md` 与 Mermaid 闭环流程图；链接并打包第 7 轮科研实验报告（`round7_report` PDF + LaTeX） |
| **`v0.1.0-alpha.3`** | 2026-11-24 | `7d27b06` | `3.0.0` | Release（简明） | 新增前沿文献研读库 `docs/paper_study/`（37 篇论文 / 43 份深度中文研读 + 246 张配图），对齐 `REFERENCES.md` |
| **`v0.1.0-alpha.4`** | 2026-11-25 | `cdc1d62` | `3.0.0` | Release（详细，标 Unreviewed） | Stage-1 后端结构解耦：新增 `tool_registry.py`（7 角色 × 32 窄工具单一契约源）与 `control_plane/describe_contracts` 跨层握手、架构防腐门禁 |
| **`v0.2.0-alpha.1`** | 2026-11-25 | `476f5f3` | `3.0.0` | Release（极详细） | **第二轮系统性底座重构**：DSH `0.2.2-rc.5` 原生对齐、单源 `cordis.patch.yml`、Cordis 4.1 Standard Schema `Config`、RC5 严格 JSON Schema 适配器、Python 双线程池并发 + SQLite 进程级单写者锁；`ARCHITECTURE.md` 同步升级至 `v0.2.0-alpha.1`；深度踩坑复盘见 [`v0.2.0-alpha.1/handover_manual_v020.md`](./v0.2.0-alpha.1/handover_manual_v020.md) |
| **`v0.2.1-alpha.1`** | 2026-11-26 | `27afdb5` | `3.0.0`（代码未动） | Release（纯文档） | **纯文档里程碑**：新增 `docs/agent_kb_v0_3/`（`v0.3` 四大工程论文初版 + 迁移规范）、独立发布 [`docs/dsh_development_handbook.md`](../../dsh_development_handbook.md) 与 `handover_manual_v020.md`；此时原未开源遗留的 `docs/agent_kb/` 与 `ARCHITECTURE.md` 仍原样保留 |
| **`v0.2.2-alpha.1`** | 2026-11-26 | `66c1f3c` | `3.0.0`（代码未动） | Release（纯文档，极详细） | **`v0.3` 顶层架构正式冻结（纯文档）**：确立三大项目原则、重写并跨文档定稿全套 `docs/agent_kb_v0_3/`（含 Superagent `gw_chief` HCI 与精确 SQLite DDL 迁移规范），运行代码基线仍为 `v0.2.0-alpha.1` |
| **`v0.3.0-alpha.1`** | 2026-11-26 | `12de840` → `0df9a86` | `0.3.0-alpha.1` | Tag | **`v0.3` 架构首次全量代码落地**：`package.json` 版本号首次从 `3.0.0` 切至 `0.3.0-alpha.1`；落地 Superagent `gw-chief`、10 角色 × 44 工具、波次研讨会、45% 人工接管、模块化 UI 与 `v0.2.0-alpha.1` SQLite 迁移测试夹具 |
| **`v0.3.0-alpha.2`** | 2026-11-26 ~ 27 | `9c5b8f3` → `b04f743` → `e402614` | `0.3.0-alpha.2` | Release（极详细） | 修复 15 项多轮交叉审阅缺陷；重写 `ARCHITECTURE.md`、`ROADMAP.md` 与全景架构 SVG 图；为 `gw_chief` 挂载 `dsh-token-meter`；**将未开源时期遗留的 `docs/architecture/`、`docs/round*_audit/`、`docs/round7_report/`、`PROJECT.md` 移出主干归档**（注：当时因 `.gitignore` 写了 `archive/` 误伤，导致 `docs/archive/` 未同步入 Git，现已修复为 `/archive/`） |
| **`v0.3.0-alpha.3`** | 2026-11-27 | `59291e0` → `5b0a2a1` | `0.3.0-alpha.3` | Tag | `gw_chief` 只读边界 + Watchdog、主 cwd worktree 会话、DAG 树 UI、统一暂停/恢复与三层对齐 |
| **`v0.3.1`** | 2026-11-27 | `046b083` | `0.3.0-alpha.3` | Commit（未打 Tag） | 新增 Operator Plane 控制面、版本化运行编排（Run Arrangements）、常驻 `gw_chief` 与前端 UI 对齐 |
| **`v0.3.2`（现行）** | 2026-11-29 | `7f9ec5d` | `0.3.2` | Commit（`main`） | 反路灯三维盲审、`360k` 窗口 + 52% 停码夜科学（Context Holiday）、两轮点对点研讨会、院内专题综述、观测代码快照、53 窄工具 + 33 表、门面与四大工程文档全面翻新 + 完整施工手册 [`docs/greatwall_v0_3_2_architecture_and_engineering_manual.md`](../../greatwall_v0_3_2_architecture_and_engineering_manual.md) |

---

## 二、常见跨版本交叉比对命令（PowerShell / Git）

在仓库根目录执行以下命令，可零成本调出任意开源历史版本的文档原貌或差异：

```powershell
# 1. 对比「开源初代 v0.1-alpha」与「底座重构 v0.2.0-alpha.1」的 ARCHITECTURE.md 差异
git diff v0.1.0-alpha.1..v0.2.0-alpha.1 -- ARCHITECTURE.md

# 2. 对比「v0.2.0-alpha.1（一委三部）」与「v0.3.0-alpha.2（三层+gw_chief）」的 ARCHITECTURE.md 跃迁
git diff v0.2.0-alpha.1..v0.3.0-alpha.2 -- ARCHITECTURE.md

# 3. 对比「v0.2.2-alpha.1（v0.3 架构初定稿）」与「当前 v0.3.2」的四大工程论文变化
git diff v0.2.2-alpha.1..HEAD -- docs/agent_kb_v0_3/

# 4. 直接阅读某个历史版本的完整门面架构文档（例如 v0.2.0-alpha.1）
git show v0.2.0-alpha.1:ARCHITECTURE.md

# 5. 查看 v0.3.1 (046b083) 到 v0.3.2 (7f9ec5d) 的全部文件变动清单
git diff --stat 046b083..7f9ec5d
```
