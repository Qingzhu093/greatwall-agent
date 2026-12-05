---
name: greatwall-research-loop
description: 长城 Agent v0.4.3 通用科学发现主控冷启动与协同规程（8 角色物理分权 × 43 窄工具 × 全院统一只读/可写类 Git 微仓库 Push/Pull 继承 × 双路径独立专题综述 [SURVEY-###] × 颠倒双盲审 × 37% 外部专家双镜头反思与范式体检 × 62% 夜科学动态挂载与 85% HANDOFF_SEAL × 双大区真自由脉冲研讨会与人类收敛硬门禁）。
---

# 长城 Agent `v0.4.3` 启动总控实操规程

> **核心定位**：
> - GreatWall `v0.4.3` 是面向**纯数学定理证明、开放式科学机理探究、理论计算机与算法极值、复杂系统建模**等一切前沿开放课题的通用自主科学共同体系统。
> - **本规程 + `greatwall_orchestrate` 工具参数即为冷启动所需的全部完整指引**（切勿全盘搜索插件安装目录或 `asar` 包）。
> - 启动后的日常科研讨论、查阅节点微仓库与典藏胶囊、审阅会后/按需专题综述 `[SURVEY-###]`、学派树扩缩编/休耕/剪枝/对称交融、以及 4 类宪章正门确认单签批，统一通过常驻 **「长城 · 科研总控 (`gw-chief`)」** 或右侧「长城科研指挥舱」进行。

---

## 一、主控唯一冷启动入口与 `v0.4` 核心机制

1. **`greatwall_orchestrate` 开放 4 个薄动作**：
   - `init`：签署 Parse 0 启动契约（支持为多子题登记专属 `question_goals_by_id` 与初始正交学派树 `seed_families`）；
   - `start`：锁定显式模型并拉起非阻塞后台事件池；
   - `status`：只读查询全院轻量态势骨架；
   - `stop`：停止事件池并释放活跃子会话。
2. **三大科学治理支柱（由内核确定性托管）**：
   - **全院统一「类 Git 两层视图（View + Clone）」与节点微仓库（`pull_lineage`）**：每棵学派树以不可变立树基因（`mechanism_signature + orthogonal_contrast`）守住学派独立性，维护 `< 10 KB` 缩进式多叉演化树图、完整 `OPEN` 待挖工单池与本树待决夜科学假说（已彻底废弃易诱发趋同的置顶公理）；每个节点由本代伴随在 85% 自主 `Push` 铸造不可变微仓库（`About / Topics / README.md / Packages`），按实填报 `0..2` 条前沿工单；常规新节点从洁净空白工作台起步并由伴随在 `PRE_SPAWN` 按需 `Clone` 历史微仓库至本地可写目录 `.greatwall_donors/<nid>/`；研讨会主席与参会伴随统一拥有只读工作区 + 原生 `read / glob / grep` + 全院跨树只读 Clone（零写、零 Shell）；
   - **纯净三书架图书馆与四出口盲审闭环**：中央典藏 `[L3]` 仅收达到**「决策改变试金石」**的高价值突破（`entry_tier IN ('CORE', 'SUPERSEDED')`），常规本树有效工作授予 `VERIFIED_IN_TREE` 回写源节点 `[✅ Tree-Verified]`；单篇 `FULL_GOAL` 不再绕过研讨会秒停子题，收敛权唯一归研讨会与人类；`get_library_overview` 呈现纯净类 GitHub 轻索引与专题综述书架 `[SURVEY-###]`，`get_library_entry` 统一按角色执行工作区/沙箱 `DISK_CLONE` 落盘；
   - **微观 `0% → 37% → 62% → 85%` 节律与宏观双大区真自由研讨会**：`0%` 聚焦单子题完整判据与学派承诺期守夜 $\to$ `37%` 抽取外部专家双镜头开展真实苏格拉底问诊与范式忠实度体检并解锁全馆（秉持「校准而非跟风」定力）$\to$ `62%` 夜科学只读漫游（动态挂载 `submit_holiday_bet`）$\to$ `85%`（`HANDOFF_SEAL`）清醒交班；波次研讨会分为 **`ACADEMIC` 学术区 × `PORTFOLIO` 算力区**，两区同构「前 2 轮全员强制开麦 → 第 3 轮起真自由讨论（免陪跑 + 反驳唤醒 + 不掐断深度激辩）」，支持 11 类正交治理动作与三池精准清算；**凡公报含 `CONVERGE_SUBPROBLEM` 即使在 `AUTOPILOT` 下也强制挂起 `PENDING_HUMAN_APPROVAL` 省算力等人类拍板**。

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
     - `max_concurrent_workers`：默认 `6`（硬上限 `10`，普通主线并发槽）；另有独立桶 `max_revise_per_family`（每活跃学派树并发退修短槽上限，默认 `1`）与 `human_reserve_slots`（总预备队保留槽，默认 `1`）均支持在 Parse 0 按需配置；
   - **⑥ 自主档位与交付规范**（默认 `autonomy_mode: "AUTOPILOT"`，物理禁用 `PAUSE_FOR_HUMAN` 停机甩锅，战略权衡记入 `human_review_notes_md`）。
3. **第 3 步：调用 `init` 落盘启动契约**
   - 调用 `greatwall_orchestrate(action="init", workspace_root="<绝对路径>", ...)`。
4. **第 4 步：调用 `start` 启动后台事件池并引导交接**
   - 调用 `greatwall_orchestrate(action="start", workspace_root="<绝对路径>")`；启动后简明汇报状态，引导人类在「长城科研指挥舱」或 `gw-chief` 会话中开展后续协同。
