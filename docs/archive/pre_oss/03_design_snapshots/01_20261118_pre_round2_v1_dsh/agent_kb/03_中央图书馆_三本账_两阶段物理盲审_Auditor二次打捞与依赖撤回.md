# 知识卡 03：中央图书馆完整建设与对抗审计规约

> **核心依据来源**：  
> - `Cogentic` [`§2.2–2.3, §2.5`](file:///D:/Documents/deepseek%20harness/论文研读/2609.40324_Cogentic_Multi-Agent_Orchestration_for_Automated_Proof_Discovery/2609.40324_Cogentic_中文综述.md#L167-L233)（`Individual + Cross-Draft Verifier`、`The Record + The Verified Ledger`、独立 `Auditor` 废墟打捞二次复验）  
> - `Station v2 (10 月新版开源仓)`：[`eval_archive_surveyor.py`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/station-open-reseach/station/eval_archive_surveyor.py#L1-L450)（`Archive Surveyor` 成熟分支资格校验、每作者并发限额、`.draft.md`/`.md` 独立调研会话与并行提交定稿） & [`eval_archive/auto_evaluator.py`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/station-open-reseach/station/eval_archive/auto_evaluator.py#L1-L300)（独立 LLM 馆藏盲审评测队列）  
> - `Station v2` [`Appendix D`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/2610.08927_Station_OpenEndedDiscovery_中文翻译.md#L584-L603)（无标尺盲审固定 `Evidence Ledger` 6 步法则；英文解析 [`原文解析#L785-L857`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/2610.08927_Station_OpenEndedDiscovery_原文解析.md#L785-L857)）  
> - `GPT-Rosalind (distributed_agent)` [`官方仓库解析#L46-L115`](file:///D:/Documents/deepseek%20harness/论文研读/Sun2026_Distributed_AI_Agents_Enable_Comprehensive_Discovery_of_Biological_Insights_at_Scale/Sun2026_GPT-Rosalind_DistributedAgents_官方仓库框架与工程架构深度解析.md#L46-L115)（六账本 Fail-Closed 外键检查、返回值物理隐藏先验摘要）  
> - `ResearchOS` [`2610.2216`](file:///D:/Documents/deepseek%20harness/论文研读/2610.2216_ResearchOS_Research_Compilation_for_Multi-Agent_Scientific_Discovery/2610.2216_ResearchOS_中文综述.md)（三档阅读深度与证据权限粒度）

---

## 一、中央图书馆核心职能与三大角色分工

中央图书馆是长城社区唯一的知识策展中心与学术守门人，内设三个清晰职责（绝不允许混为一谈或自审自入库）：
1. **`Archive Surveyor`（文献馆员）**：负责 `Stage 1` 外部 `3-Pass + Anchor-and-Refine` 查新蒸馏与外部文献入库，以及 `Stage 2` 元反思解锁后的馆藏检索与跨分支研究综述生成。
2. **`Verifier`（双层两阶段对抗盲审团）**：拆分为**单篇对抗审稿（`Individual Verifier`）**与**跨篇横向比对审稿（`Cross-Draft Verifier`，兼任跨谱系交叉授粉星探）**，强制执行**两阶段物理隔离盲审**。
3. **`Auditor`（独立废墟打捞审计员）**：无论手稿通过与否，负责打捞被拒或阻塞草稿中的有效局部引理与反例，将其重写为自包含独立命题，并**强制递交另一名完全隔离的独立审稿会话二次验证**后方可写入 `L3`。

---

## 二、彻底修复“空壳图书馆”：三本账（`L1 / L2 / L3`）完整读写闭环

Teamwork 初版存在的三大致命建设漏洞在本节全面封堵：

### 2.1 三本账的真实物理/逻辑语义与流转
| 账本级别 | 性质与可见性边界 | 真实写入触发器（缺一不可） | 核心必填数据结构 |
| :--- | :--- | :--- | :--- |
| **`L1`（谱系私有账本）** | 各学派/谱系私有工作空间，**跨血统物理不可见** | 探索者或一对一伴随助手每完成一次节点交接或中间备忘提交，自动把 `<2000` 字手记与代码草稿同步写入本分支私有的 `L1` 条目 | `lineage_id` / `branch_id`、`node_id`、`title`、`abstract_md`、`body_md`（A/B 栏全文）、`candidate_sha256`、`obs_ids` |
| **`L2`（`The Record` 失败试错与反例雷达）** | **首轮 `37%` 元反思解锁后对全社区公开可查** | 任何被盲审团退回/证伪的手稿、`Level 2` 超限放弃的顽固环境陷阱、伪解反例、以及 `Level 4a` 《结构阻碍证明》均强制入库 | `record_id`、`claim_attempted`、`method_family`、`failure_reason`、`exact_refuted_scope`、`obs_ids`、`eval_epoch` |
| **`L3`（`The Verified Ledger` 黄金验证账本）** | **全社区最高可信基石**，过首轮元反思解锁后全员免重证引用 | ① **通过两阶段盲审的 `Level 1` 完整成果**；<br>② **通过 `Auditor` 剥离 + 独立第二会话二次复验的局部中间引理**；<br>③ **`Archive Surveyor` 在 Stage 1 经人工契约核定入库的权威外部先验文献 `[R###]`** | `ledger_id`、`source_type` (`EXPLORATION_L1`/`AUDITOR_LEMMA`/`EXTERNAL_SURVEY`)、`title`、**真实独立的 `abstract_md`**、`claim_scope_md`（含成立前提+精确适用边界）、`justification_md`、`read_depth`、`support_scope`、`obs_or_ref_ids`、**严格剥离作者分支与分数** |

### 2.2 `Archive Surveyor` 真实外部入库规范与禁绝 `[:120]` 伪摘要铁律
1. **外部先验文献 `[R###]` 正式入库接口**：图书馆必须提供专属的外部文献/综述入库方法（例如 `publish_library_survey_entry(...)`），供 `Archive Surveyor` 在 `Stage 1` 完成 `3-Pass + Anchor-and-Refine` 查新（严禁如 Sakana AI Scientist 仅凭浅层关键词空集即宣称新颖）后，将权威外部论文核心结论、精确数学定义、适用前置假设和综述摘要持久化入库；后续全员引用外部文献必须持有真实的 `[R###]` 外键！
2. **彻底根除 `scope_full[:120]` 字符串切片伪摘要**：
   - 任何写入中央图书馆（无论 `L1 / L2 / L3` 还是外部综述）的条目，数据库中**必须设有独立的一等字段 `abstract_md`**（100–300 字高密度科学摘要，说明“研究什么对象、核心前提是什么、证得或排除了什么边界”）；
   - 当调用方请求 `read_depth="abstract_only"` 或列表预览时，**直接返回真实撰写的 `abstract_md` 字段，绝不允许用 `scope_full[:120]` 从正文第 120 字符硬生生腰斩代码或公式**！
3. **三档阅读深度与五级证据支持粒度**：
   - `read_depth` 强制枚举：`full_text` / `specified_sections` / `abstract_only`；
   - `support_scope` 五级粒度：`DIRECT_PROOF_OR_EXACT_MEASUREMENT` / `CONDITIONALLY_VERIFIED` / `NEGATIVE_REFUTATION` / `HEURISTIC_CORRELATION` / `BACKGROUND_REFERENCE`；
   - **硬约束**：`read_depth == "abstract_only"` 的引用严禁用来支撑决定性的因果推论或全局排他性声明！

---

## 三、双层两阶段物理隔离盲审规程（`Stage 1` $\to$ `Stage 2`）

借鉴 `GPT-Rosalind` 返回层隐藏先验与 `Station v2 Appendix D` 固定 `Evidence Ledger` 规程，把盲审彻底做真：

### 阶段一（盲态硬证据独立定性 — 基础设施物理屏蔽 + 数据库不可逆只读锁）
1. **MCP 接口层物理屏蔽（Hard Blinding）**：当审稿会话请求审阅待审手稿时，如果手稿审稿态为 `STAGE1_BLIND`，数据库查询层**物理禁止 SELECT 并禁止返回**：手记 B 栏机理解释与猜想、作者《科研遗嘱》、祖先推导叙事、作者/分支/谱系 ID、以及历史上该分支的排名分。
2. **仅投喂客观裸材料**：只返回——① 原问题与契约要求（`Stage 1` 人类确认的《科学意图契约》及课题验证钩子说明）；② 候选代码 Diff / 严格数学推导 A 栏正文；③ 隔离沙箱出具的原始 `[Obs###]` 输出收据与课题探针诊断报告；④ 声明引用的外键 ID 对应的原始证据详情。
3. **强制先建“不可逆只读” `Evidence Ledger` 再裁决**：
   - 审稿人必须逐条对照核心科学主张/契约检查项，写下**固定证据账本（`Evidence Ledger`）**，每条必须给出“原始 `[Obs###]` 或推导行精确引文 + 位置”，缺失则必须写明 `"No direct evidence found"`；
   - 只有在该证据账本彻底提交锁定（写入数据库且设置不可逆时间戳 `stage1_locked_at IS NOT NULL`，数据库写接口硬拦截一切对已锁 `stage1_ledger_json` 的二次修改）之后，才允许对每项主张判定 **通过（1）或 否决（0）**——必须同时满足三条件：① **语义等价匹配**；② **有主张专属直接实证**；③ **无逻辑/物理自相矛盾或领域守恒违背**。

### 阶段二（解盲机理对质 — 只能维持或下调裁决，严禁回改 Stage 1 账本）
1. 仅在阶段一 `Evidence Ledger` 已入库锁定（`stage1_locked_at IS NOT NULL`）后，系统解开 B 栏作者机理分析、边界解释与引用声明；
2. 审稿人逐项核对阶段一的冷酷证据账本 vs 作者 B 栏叙事：重点排查是否存在**辅助惩罚项掩盖主目标退化**、**拿单次种子或局部光滑初值包装为普遍定理**、或**与 `FACT_LOG` 冲突的假引/先用后查**；**若发现违例，审稿人只能维持或下调最终裁决（如将阶段一 `PASS` 改判为 `REVISE_SCOPE` / `REJECT_TO_L2`），数据库层永久禁止回头修改阶段一已锁定的 `Evidence Ledger`**！
3. **跨篇横向比对（`Cross-Draft Verifier`）**：同时横览当前多个谱系近期手稿与审稿结论，揪出单篇审稿容易遗漏的“共性未证假设盲区”，并在发现“A 的结构缺失恰好由 B 的 L3 原语补足”时，向后勤与伴随助手发出**延迟交叉授粉提案**。

---

## 四、独立 `Auditor` 废墟打捞（二次独立验证）与 `DEPENDS_ON` 撤回传播

### 4.1 独立 `Auditor` 二次隔离复验（杜绝自审自入库）
- **触发时机**：任何通过或被拒手稿，或因 `Level 4b` 阻塞/异常退场留下的半成品手记，均进入 `Auditor` 打捞扫描视野；
- **两步强制分离**：
  1. `Auditor` 会话扫描草稿与 `[Obs###]`，若发现某局部中间引理（Intermediate Lemma）、局部构造技巧或反例区间本身成立且具复用价值，将其**彻底剥离原失败上下文**，改写成自包含命题（包含明确的前置假设清单 + 已验证精确适用边界 + 绑定的独立 `[Obs###]`）；
  2. 系统强制将改写后的自包含引理标记为 `PENDING_INDEPENDENT_RECHECK`，**绝不允许 `Auditor` 自己直接写入 `L3`！** 必须由系统总线另起一名**与原探索会话、原审稿会话完全隔离的独立复验审稿人**，在物理盲态下复验该自包含引理完全不依赖原错误结论且证据链闭环后，方能正式入库 `L3`。

### 4.2 Fail-Closed 外键检查与 `DEPENDS_ON` 三分类撤回传播
- **Fail-Closed 外键存在性校验**：任何手稿、`L2/L3` 结论声明引用的 `[Obs###]`、`[R###]` 或已有 `L3` 条目 ID，写入前由数据库强检是否真实存在；不存在直接硬拒入库（报错而非静默丢弃）；
- **上游证伪级联传播规则**：一旦上游某个 `Obs` 或 `L3` 条目因隐藏集泄漏、代码 Bug 或新反例被标记为 `INVALIDATED`，立即沿 `DEPENDS_ON` 边传播：
  1. `REQUIRED_PREMISE`（承重必要前提）$\to$ 下游直接标为 `retracted_premise_invalid`，撤出可信使用集；
  2. `INDEPENDENT_SUPPORT`（多条独立实证之一）$\to$ **绝不机械一刀切连坐！** 仅切断该条失效边并将结论标为 `recheck_triggered`，推送独立盲审基于剩余有效独立证据重新定级（维持 / 缩窄适用边界 / 证据不足撤回）；
  3. `MOTIVATING_REF`（启发背景参考）$\to$ 不连坐撤回已被下游自身独立实证撑住的结论；
  - 每次传播同步触发 `Level 4b` `Reopen Condition` 扫描，凡依赖“假优基准”受阻的兄弟分支立即推入 `Ready Queue`！
