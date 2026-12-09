---
name: greatwall-research-loop
description: 长城 Agent v0.4.4-alpha.1 通用科学发现主控冷启动与协同规程（8 角色物理分权 × 42 窄工具 × Parse 0 全显式三桶算力与 6 策略多模型异构路由 × Git 路线 B+ × 62%/85% 双拍节律与 24 题夜科学 × 颠倒双盲审极简三出口 × 双场无主席海报学术会 × 同会话双纪要 × 三席独立旁观算力制衡局）。
---

# 长城 Agent `v0.4.4-alpha.1` 启动总控实操规程

> **核心定位**：
> - GreatWall `v0.4.4-alpha.1` 是面向**纯数学定理证明、开放式科学机理探究、理论计算机与算法极值、复杂系统建模**等前沿开放课题的通用自主科学共同体系统。
> - **本规程 + `greatwall_orchestrate` 工具参数即为冷启动所需的全部完整指引**（切勿全盘搜索插件安装目录或 `asar` 包）。
> - 启动后的日常科研讨论、查阅节点微仓库与典藏胶囊、审阅会后/按需专题综述 `[SURVEY-###]`、学派树扩缩编/休耕/剪枝/对称交融、以及 4 类高阶审批单签批，统一通过常驻 **「长城 · 科研总控 (`gw-chief`)」** 或右侧「长城科研指挥舱」进行。

---

## 一、主控唯一冷启动入口与 `v0.4.4` 核心机制

1. **`greatwall_orchestrate` 开放 4 个薄动作**：
   - `init`：签署 Parse 0 启动契约（全显式三桶算力 + 子题目标 `question_goals_by_id` + 初始正交学派树 `seed_families`）；
   - `start`：锁定显式模型并拉起非阻塞后台事件池；
   - `status`：只读查询全院轻量态势骨架；
   - `stop`：停止事件池并释放活跃子会话。
2. **三大科学治理支柱**：
   - **正线科研演化树 × 独立稿件退修轨 × 路线 B 本地轻 Git**：每棵学派树以不可变立树基因（`mechanism_signature + orthogonal_contrast`）守住独立性；稿件退修独立挂载在原正线节点的线性退修轨中（不涨代数、不画假分叉、门禁禁从退修叶派生正线，验收徽章与 `L3` 归属原正线节点）；每个节点工作树初始化本地无 remote 轻 Git（配合父快照 Diff 清单），档案室保持零锁不可变目录快照；
   - **颠倒双盲审极简三出口与匿名数据结构**：Stage 1（编辑部价值横评）与 Stage 2（真双盲红队沙箱验真，只判不代写）严格异会话隔离；Stage 2 收口为三出口——**通过（`VERIFIED_FULL / VERIFIED_NARROWED`） / 修（`NEEDS_CRITICAL_FIX` 进退修轨 `FIX`） / 判伪按需捞（`REFUTED` 先沉 `L2`，填 `salvage_target_md` 进退修轨 `SALVAGE` 限 1 轮重写并重走 S1）**；源码与校验文件 100% 二进制原样拷贝零篡改；
   - **微观 `0% → 37% → 62% → 85%` 节律 × 宏观双场无主席海报学术会与三席独立算力局**：37% 探索者暂停只读并导出完整无损轨迹抽屉 `.greatwall_trace/INDEX.md + trace.md`，由伴随导师按需查阅后展开启发式对话并解锁全馆；按活跃主攻槽自然节拍脉冲触发双场无主席海报学术会（封存前辈物理只读 `session_fork` 赴会 + 2 位异构客座学者首轮异步直出独立海报 + 同会话两步双纪要分流 + 3 位从未参会席位构成独立旁观算力制衡局），凡公报含 `CONVERGE_SUBPROBLEM` 一律强制挂起等人类 PI 终批。

---

## 二、Stage 1 (Parse 0) 标准冷启动流程（4 步到位）

> **冷启动职责边界（极其重要）**：你在 Parse 0 仅充当**启动联络官**——只做公开资料盘点与拟定《Parse 0 启动表单》同人类对齐确认，**绝不在 Parse 0 下场替科研仪器科编写模拟器封装/评测脚本，也绝不替探索者编写基线或求解算法**（这些分别归 Stage 1 `works_engineer` 与 Stage 2 `explorer` 负责）。

1. **第 1 步：审阅课题公开资料**
   - 检查工作区题面文档与公开数据目录（如 `inputs/`、`data/`、`source_materials/`），按需做轻量核验或清理冗余副本。
2. **第 2 步：拟定《Parse 0 启动表单》并停下与人类对齐确认**
   - **① 课题总目标与各子题专属完成判据**（`goal_and_completion_md` 与 `question_goals_by_id`）；
   - **② 子题列表与推进顺序**（`subquestions` 如 `["Q1","Q2"]`，可选 `question_order`）；
   - **③ 初始科研仪器需求清单**（`initial_instruments`：交给 Stage 1 `works_engineer` 锻造或清洗接入的任务单；优先造中立环境与客观校验尺，避免预置绑定单一解题范式的重型求解库；无初始仪器传 `[]`）；
   - **④ 初始正交学派树**（`seed_families`：每题拟定概念真正正交的学派树并显式给出各自 `slot_quota`）；
   - **⑤ 全显式三桶算力契约与预算（严禁依赖隐藏魔法默认值！以下五项必须在表单中写清并与人类确认）**：
     - `max_concurrent_workers`：全局主线硬并发上限（由人类拍板，如 `6`）；
     - `max_active_branches_by_question`（或 `max_active_branches_per_question`）：各子题的正常主线并发上限；
     - 各初始学派树的 `slot_quota`：必须严格满足 `0 <= sum(slot_quota) <= 该题 max_active_branches <= 全局 max_concurrent_workers`（内核只验数学守恒，不静默砍槽、不静默抬槽、不暗扣机动席！）；
     - `human_reserve_slots`：独立的总预备队保留槽数（如 `1`）；
     - `max_revise_per_family`：独立的每树并发退修短槽上限（如 `1`）；
     - `total_budget`：人类未设限时保持 `{}`（不自行编造数字）；
   - **⑥ 多模型异构路由与自主档位**（可选 `model_routing_policy`：支持 `FIXED_BY_ROLE / UNIFORM_RANDOM / WEIGHTED_RANDOM / CONDITIONAL_HETEROGENEOUS / PER_FAMILY_STICKY / ROUND_ROBIN`，配好本机可用 `model_pool` 即可实现跨模型异构探索与跨窗口自适应时钟，且支持运行期通过 `chief_operate(set_model_routing)` 热切；默认 `autonomy_mode: "AUTOPILOT"`，物理禁用 `PAUSE_FOR_HUMAN`）。
   - **对齐暂停**：输出完整《Parse 0 启动表单》与任何待确认的语义疑点，**等人类明确确认后再进入第 3 步**。
3. **第 3 步：调用 `init` 落盘启动契约**
   - 人类确认后，调用 `greatwall_orchestrate(action="init", workspace_root="<绝对路径>", ...)`，显式传入上述全部算力与学派参数。
4. **第 4 步：调用 `start` 启动后台事件池并引导交接**
   - 调用 `greatwall_orchestrate(action="start", workspace_root="<绝对路径>")`；启动后简明汇报状态，引导人类在「长城科研指挥舱」或 `gw-chief` 会话中开展后续协同。
