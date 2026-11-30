---
name: greatwall-research-loop
description: 长城 Agent v0.3.4 科研自主发现主控冷启动与协同规程（8 角色物理分权 × 45 窄工具 × 唯一无债守恒槽位与可逆休耕 × 三层渐进 Pull 与自适应二层禁区索引 × 仪器手册门禁与判别器冻结快照直测 × 三层馆藏与 CAPSULE_API 胶囊 × 单一严审母本 Diff 与 delivery_notes 非阻塞剥离 × Pull 驱动跨树融合 × 极简三卡公报与 AUTOPILOT 硬契约）。
---

# 长城 Agent `v0.3.4` 启动总控实操规程

> **首先牢记（避免浪费任何一轮）**：
> - **本规程 + `greatwall_orchestrate` 工具参数即为冷启动所需的全部完整指引！**
> - **严禁满硬盘搜索插件安装目录、DSH `asar` 包或插件源码**——底层 8 角色专属提示词、45 窄工具、多游标学派谱系树、三层渐进 Pull、双区盲审沙箱与脉冲研讨会引擎全部由插件内核自动托管。
> - **冷启动角色分工**：常规会话可通过 `greatwall_orchestrate` 完成 `init -> start`；启动后的日常科研讨论、读代码与胶囊、发起院内专题文献综述（`request_internal_survey`）、学派树扩缩编/剪枝/注入前沿/手动建合体树/发整树广播便签、以及 4 类宪章确认单签字（含研讨会公报 `overrides` 补丁批复），统一通过常驻 **「长城 · 科研总控 (`gw-chief`)」** 或右侧「长城科研指挥舱」进行。

---

## 一、主控唯一冷启动入口与 `v0.3.4` 权限边界（强制执行）

1. **`greatwall_orchestrate` 仅开放 4 个薄动作**：
   - `init`：签署 Parse 0 启动契约（并可一次性登记每道子题的种子学派树 `seed_families`）；
   - `start`：锁定显式模型并拉起非阻塞后台事件池；
   - `status`：只读查询全院轻量态势骨架（每子题一行核心状态，绝不倾倒长原文）；
   - `stop`：停止事件池并释放活跃子会话。
   - **已废除旧版动作**：`greatwall_orchestrate` **不再提供 `pause`、`resume`、`human_stop`、`abort_node`、`sync_rulings`**；`logistics_coordinator` 与 `supervisory_committee` 已永久退役。
2. **日常运维直执与宪章正门清晰分层**：
   - **日常操控直执**：在 `gw-chief` 会话中人类当面下令，总控可直接落库执行运行安排、学派树扩缩编/委任状/归档/激活、单末端剪枝、前沿方向注入、合体树创建、研讨会议题注入（`inject_conference_agenda(replace_existing=True)` 可覆写撤回）、子题解锁与盲审重审/抢救审，并返回结构化回执；
   - **先议后行纪律**：紧急/明确单步指令直执；涉及方向、槽位结构、群发便签、改题或会议议程的模糊/宽泛指令，一律先出 Plan（`chief_propose_control_action`）待人类确认后再落库；
   - **4 类宪章正门确认单**：改题升版（`AMEND_RULING_DRAFT`）、部分结题（`AUTHORIZE_PARTIAL_DELIVERY`）、推进新纪元（`ADVANCE_EPOCH`）与研讨会公报拍板（`APPROVE_WAVE_VERDICT`，附 `<=300` 字 `executive_diff_md` 并支持人类微调 `overrides` 补丁批复）。
3. **`v0.3.4` 核心科研自治节拍（由插件后台自动托管）**：
   - **多游标学派谱系树与唯一无债守恒律**：每棵学派树独立拥有并发槽位配额 `slot_quota` 与前沿池 `tree_frontier_leads`，全院任何时刻满足 $\sum_{\text{ACTIVE}} k_i \le M$；交班后原子预认领下一方向自动补槽，无中间人阻塞；
   - **单班岗 `360k` 四段节拍**：`0%` 伴随精编蒸馏看板（`<=8000` 字，宿主仅注 $\le 2\text{ KB}$ 元数据指针，查馆仅开放本树谱系与外藏 `[R###]`）$\to$ `37%` **双拍真实苏格拉底 P2P 问诊**（首回合仅质询、内核拦截首回合解锁；探索者应答 1–2 轮后附馆藏 Pull 指针解锁全馆）$\to$ `52%` 停码夜科学绿洲（2 回合宿主只读锁 + `submit_holiday_bet` 可证伪赌注）$\to$ `70%` 清醒交班、`papers/<slug>/` 非阻塞投稿与 Top-5 有界前沿排班；
   - **双区盲审沙箱与三层馆藏胶囊**：盲审官在只读 `submission/`（含母本已审快照与精确 Diff）+ 可写 `reviewer_scratch/` 中跑独立复核脚本，录用后自动固化不可变论文胶囊（含 `paper.md`、`CAPSULE_API.md`、`PEER_REVIEW.md` 与 `verification/`）并按 `CORE / ADDENDUM / SUPERSEDED` 三层定性，支持一键只读挂载到后续分支；
   - **动态追辩脉冲研讨会与三段式《研讨会公报》**：波次会由各活跃学派树最前线未剪枝末端参会，经 `ROUND_1_OPEN_POSTS -> ROUND_2_PEER_REPLIES -> CHAIR_MODERATION <-> FOLLOWUP_DEBATE (<=3轮) -> ADJUDICATING`，以**极简三卡账本**与四道 Pre-flight 门禁完成宏观调配；**`AUTOPILOT` 档位物理禁用 `PAUSE_FOR_HUMAN`**。
4. **显式模型绑定与物理越权红线**：
   - `start` 自动继承当前主控模型（或显式传 `provider` / `model`），解析失败直接拒启 `MISSING_MODEL_BINDING`；
   - 严禁直连/篡改 SQLite `greatwall.db`、代改 `worktrees/` 或覆盖 `evaluators/`；严禁使用原生 `subagent` 工具自行派单；工作区磁盘零过程公文。

---

## 二、`v0.3.4` 核心架构摘要（CHG-01 ~ CHG-08 一页速查）

| 改动 | 子系统 | 落地要点（术语与字段名严格对齐顶层改动书） |
| :---: | :--- | :--- |
| **CHG-01** | 后勤 & 设施 | 坚守**唯一无债守恒律 $\sum_{\text{ACTIVE}} k_i \le M$**；Parse 0 默认留 1 个机动席；**彻底解耦可逆休耕 `SET_TREE_SLOTS(k_i=0)` 与永久归档 `ARCHIVE_FAMILY`**（休耕保留全部资产与 `L3` 免死资格）；盲审退修用每树至多 `+1` 按需短槽；缩编一律 `DRAIN_AFTER_HANDOFF`，**禁静默打入 `HIBERNATED`** |
| **CHG-02** | 仪器工程 | `register_question_instrument` / `upgrade_instrument_with_calibration` **强制交付 `purpose_one_liner` + `usage_manual_md`（缺手册拒登）**；`DISCRIMINATOR` 工单点名 `target_node_ids`，工造司上线即对**冻结快照直测**（零伪探索节点、零谱系污染） |
| **CHG-03** | 全院基础协议 | **三层渐进 Pull：L0 骨架 $\le 4\text{ KB}$ $\to$ L1 过滤与 1-hop 漫游 $\to$ L2 单点精读/挂载**，并配 **8 角色差异化专属视图矩阵**；L0 物理禁止夹带长正文 |
| **CHG-04** | 后勤工程 | 上下文组装主权归伴随（`\le 2\text{ KB}` 指针，禁倒 `inputs/`/`tools/` 全量）；**自适应二层禁区索引**（$\le 8$ 条平铺、$>8$ 条折叠为簇目录 $	o$ `read_lineage_graph(view="dead_ends", cluster_tag=...)` 展开）；**前沿池 Top-$K=5$ 有界窗口**；**`37%` 真 P2P 问诊** |
| **CHG-05** | 图书馆工程 | **源头原子三层退场 `CORE / ADDENDUM / SUPERSEDED`**（Stage 2 同事务落库，零异步改写）；**纯只读《子题知识导览图》**；胶囊必带 **`CAPSULE_API.md`（$\le 500$ 字）**；外藏配 `query_academic_sources` 学术引擎、开局多学派正交图谱、**单卡单源零私货**、`deepen_ref_id` 深化 |
| **CHG-06** | 评审工程 | **单一纯粹严审 + 沙箱自动挂载母本已审快照与精确 Diff**；**硬伤与包装一刀切**：仅命题错误/证据断裂/不可复现/刷分可判 `REVISE`，其余记入非阻塞 `delivery_notes_md`；`supporting/raw_logs/` 与核心代码区分离计限 |
| **CHG-07** | 宏观研讨会 | 写透 `OPEN_NEW_TREE`（双源：`UNTESTED` 赌注池 + 外藏未探索方法族）与 **Pull 驱动 `SPAWN_SYNTHESIS`**（主目录洁净 + 双亲全遗产零删减，按需 Pull `.greatwall_donors/DONOR_INDEX.md`）；**机制名实核查归位研讨会** |
| **CHG-08** | 动力学与人机 | 研讨会账本化繁为简为**极简三卡**（波次演进轨迹 / 未兑现高潜种子池 / 折叠式结题成熟度）；**仅开会后新产出主干 `CORE` `L3` 才拦 `ARCHIVE_FAMILY`**（`ADDENDUM` 不拦）；**`AUTOPILOT` 物理禁用 `PAUSE_FOR_HUMAN`**，疑问统一记 `human_review_notes_md`；`gw_chief` 先议后行 |

---

## 三、Stage 1 (Parse 0) 标准冷启动流程（4 步到位）

当人类给出科研/数模课题要求按长城启动时，**按以下 4 步推进**：

1. **第 1 步：读题与公开资料就位**
   - 检查工作区里的题面文档（PDF/DOCX/Markdown）与数据目录（如 `inputs/`、`data/`、`附件/`）。
2. **第 2 步：拟定《Parse 0 六项启动表单》并与人类对齐确认**
   - **① 课题总目标与明确完成判据**（`goal_and_completion_md`）：每问做到什么程度算 `FULL_GOAL`；
   - **② 必答子题与推进顺序**（`subquestions` 如 `["Q1","Q2","Q3"]`，可选 `question_order`）；
   - **③ 初始科研仪器清单**（`initial_instruments`）：无现成脚本可传 `[]`（由工造司在 Stage 1 锻造，**锻造时必须同步交付 `purpose_one_liner` 与 `usage_manual_md`，缺手册物理拒登**），已有脚本则传 `[{ instrument_id, question_id, instrument_type, script_rel_path, description }]`；
   - **④ 种子方法学派树**（`seed_families`）：**强烈建议为每道子题拟定 1~3 个正交初始学派树** `[{ family_id, question_id, mechanism_signature, orthogonal_contrast, slot_quota, seed_prompt }]`（若传 `[]`，进入 Stage 2 后将由首轮 0 末端冷启动研讨会或 `gw_chief` 手动补种）；**当子题常规上限 $M \ge 4$ 时，初始种子树合计默认只占 $M-1$ 席，天然保留 1 个机动席位**供首轮合体或新正交树点火；
   - **⑤ 总预算、窗口与并发默认档位（严禁主控自行编造数字）**：
     - `total_budget`：**所有预算子项默认均不设限（留空 `{}` 即不设硬上限）**；仅当人类明确提出限额要求时才按需填写：`max_total_handoffs`（全院交班上限）、`max_official_evals`（全院正式评测上限）、`max_total_tokens`（全院累计 Token 上限，单位 tokens）、`max_wall_clock_sec`（全院最长运行时长，单位秒）、`question_token_budget`（单子题 Token 上限，默认 `0` 不设限）、`max_waves`（单子题最大波次，默认 `0` 不设限）；
     - `min_commitment_window_sec`：默认 `0`（秒，不强制锁定时长）；
     - `max_concurrent_workers`（在 `start` 时生效）：**默认 `6`**（硬上限 `10`，不含 `+1` 人类保留槽）；
     - `effective_context_window`（在 `start` 时生效）：默认自动按 `min(360000, 模型物理窗口)` 计算；
     - **铁律**：人类未主动指定预算限额或并发槽位数时，在向人类呈现的 Parse 0 确认表单中必须**如实写明“默认不设限 / 并发默认 6”**并留空传参，**严禁主控自行拍脑袋放大或编造预算与并发数字**。
   - **⑥ 自主档位与交付规范**（`autonomy_mode`: `"AUTOPILOT"` 默认长期无人值守、研讨会公报自动落地且随时可追查纠偏（**该档位物理禁用 `PAUSE_FOR_HUMAN`**）/ `"WAVE_CONFIRM"` 逐波人工签字；`delivery_spec_md`）。
3. **第 3 步：调用 `init` 落盘 Parse 0 契约**
   - 调用 `greatwall_orchestrate(action="init", workspace_root="<绝对路径>", goal_and_completion_md=..., subquestions=..., seed_families=..., ...)`。
4. **第 4 步：调用 `start` 启动后台事件池并交接退场**
   - 调用 `greatwall_orchestrate(action="start", workspace_root="<绝对路径>")`。
   - 收到 `started: true` 后，立即向人类简明汇报启动成功、绑定模型与当前阶段，并引导人类后续打开右侧「长城科研指挥舱」面板或「长城 · 科研总控 (`gw-chief`)」进行日常查账、审阅提案与调控。
