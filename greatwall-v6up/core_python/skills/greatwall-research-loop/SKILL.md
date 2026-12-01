---
name: greatwall-research-loop
description: 长城 Agent v0.4 通用科学发现主控冷启动与协同规程（8 角色物理分权 × 46 窄工具 × 类 GitHub 节点微仓库与多叉演化树图 × 纯净三书架图书馆与客观生态地图 × 四出口盲审与决策改变试金石 × 37% 外部专家双镜头反思与 85% HANDOFF_SEAL × 通用科学共同体研讨会）。
---

# 长城 Agent `v0.4` 启动总控实操规程

> **核心定位**：
> - GreatWall `v0.4` 是面向**纯数学定理证明、开放式科学机理探究、理论计算机与算法极值、复杂系统建模**等一切前沿开放课题的通用自主科学共同体系统。
> - **本规程 + `greatwall_orchestrate` 工具参数即为冷启动所需的全部完整指引**（切勿全盘搜索插件安装目录或 `asar` 包）。
> - 启动后的日常科研讨论、查阅节点微仓库与典藏胶囊、发起院内专题综述（`request_internal_survey`）、学派树扩缩编/休耕/剪枝/合体、以及 4 类宪章正门确认单签批，统一通过常驻 **「长城 · 科研总控 (`gw-chief`)」** 或右侧「长城科研指挥舱」进行。

---

## 一、主控唯一冷启动入口与 `v0.4` 核心机制

1. **`greatwall_orchestrate` 开放 4 个薄动作**：
   - `init`：签署 Parse 0 启动契约（支持为多子题登记专属 `question_goals_by_id` 与初始正交学派树 `seed_families`）；
   - `start`：锁定显式模型并拉起非阻塞后台事件池；
   - `status`：只读查询全院轻量态势骨架；
   - `stop`：停止事件池并释放活跃子会话。
2. **三大科学治理支柱（由内核确定性托管）**：
   - **类 GitHub 学派多叉演化树与节点微仓库（`pull_lineage`）**：每棵学派树维护 $\le 5$ 条置顶公理（`Pinned Axioms`）与 `< 4 KB` 缩进式多叉演化树图；每个节点以一句话 `About`、机制 `Topics`、自然学术散文 `README`、客观硬徽章（`[🏆 CORE L3-###]` / `[✅ Tree-Verified]` / `[📌]` / `[❌ Scoped-Failure]`）与干净 `Packages` 传承洞见；顺延工作树自动保洁并将父全量历史通过同卷硬链接只读收纳于 `.parent_archive/`；
   - **纯净三书架图书馆与四出口盲审闭环**：中央典藏 `[L3]` 仅收达到**「决策改变试金石」**的高价值突破（`entry_tier IN ('CORE', 'SUPERSEDED')`），常规本树有效工作授予 `VERIFIED_IN_TREE` 回写源节点 `[✅ Tree-Verified]`；`get_library_overview` 二合一呈现三书架与客观《馆藏生态地图》（`publish_archive_map`）；
   - **微观 `0% → 37% → 62% → 85%` 节律与宏观共同体研讨会**：`0%` 聚焦单子题完整判据与 `<=600` 字导师战略寄语 $\to$ `37%` 随机抽取 `Station` 9 维外部专家双镜头开展真实苏格拉底问诊并解锁全馆（秉持「校准而非跟风」定力）$\to$ `62%` 夜科学只读漫游 $\to$ `85%`（`HANDOFF_SEAL`）从容收官；波次研讨会实行独立分支代表制（子树祖先去重）、第 1 轮 NGT 背靠背立论、第 2 轮横向共享盲点交锋与主席零偏见组合治理（支持 `CONVERGE_SATURATED` 饱和结题直通 Stage 3 终签）。

---

## 二、Stage 1 (Parse 0) 标准冷启动流程（4 步到位）

1. **第 1 步：审阅课题公开资料**
   - 检查工作区题面文档与公开数据目录（如 `inputs/`、`data/`、`source_materials/`）。
2. **第 2 步：拟定《Parse 0 启动表单》并与人类对齐确认**
   - **① 课题总目标与各子题专属完成判据**（`goal_and_completion_md`，多子题建议同步明确每道子题的独立判据以便精确注入 `question_goal_md`）；
   - **② 子题列表与推进顺序**（`subquestions` 如 `["Q1","Q2"]`，可选 `question_order`）；
   - **③ 初始科研仪器清单**（`initial_instruments`：无现成脚本传 `[]`，由科研仪器科锻造并强制交付 `purpose_one_liner` 与 `usage_manual_md`）；
   - **④ 初始正交学派树**（`seed_families`：推荐每题拟定 `1~3` 条概念真正正交的学派树，当子题上限 $M \ge 4$ 时默认留出 1 个机动槽位）；
   - **⑤ 预算与并发默认档位（人类未指定时如实保持默认不设限，严禁自行编造数字）**：
     - `total_budget`：默认 `{}`（不设硬上限）；
     - `max_concurrent_workers`：默认 `6`（硬上限 `10`，不含 `+1` 人类保留槽）；
   - **⑥ 自主档位与交付规范**（默认 `autonomy_mode: "AUTOPILOT"`，物理禁用 `PAUSE_FOR_HUMAN` 停机甩锅，战略权衡记入 `human_review_notes_md`）。
3. **第 3 步：调用 `init` 落盘启动契约**
   - 调用 `greatwall_orchestrate(action="init", workspace_root="<绝对路径>", ...)`。
4. **第 4 步：调用 `start` 启动后台事件池并引导交接**
   - 调用 `greatwall_orchestrate(action="start", workspace_root="<绝对路径>")`；启动后简明汇报状态，引导人类在「长城科研指挥舱」或 `gw-chief` 会话中开展后续协同。
