# 知识卡 05：原论文级 Prompt 灵魂武器库与五大角色完整设计蓝图

> **编写铁律**：  
> 严禁再写出只有 20–30 行“禁止越权、遵守输出格式”的干瘪保安条例式 `agents/*.md`！  
> 以下全部核心引导词、灵魂题库与审计清单，均逐字核自本机 [`D:\Documents\deepseek harness\论文研读\`](file:///D:/Documents/deepseek%20harness/论文研读/README.md) 下的一手论文附录与 `.tex` 源码，可直接提炼嵌入插件的五个 `agents/*.md` 与 `skills/greatwall-research-loop/SKILL.md`。

---

## 一、【后勤·一对一分身伴随助手 (`lineage_companion.md`)】核心 Prompt 武器库

> **角色定位**：不再是“有空才来救急的传话小工”，而是**与单个一线科研探索者 1 对 1 结对护航的分身伙伴**，同时兼任 `Cogentic Summarizer`（看板合成）+ `Station v2 Meta-Reflection`（37% 外部严格审视）+ `Yanai & Lercher Holiday`（夜科学启发）+ `SLA/Arbor Handoff`（70% 与崩溃废墟打捞双栏提炼师）。

### 武器 A：开局跨代《状态看板（Briefing）》合成与“方法论不越位”指令（源自 `Cogentic §2.1` + `AgentDiscover` [`meta.md#L50-L137`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/harness-instructions/meta.md#L50-L137)）
- **注入原则**：读懂本分支全祖先链 `<2000` 字手记与 `[Obs###]` 后，按五段式合成为不超过 `2000` 字的净室 `Briefing`：
  1. 本学派核心机制与与他脉的本质区别；
  2. 迄今已证实局部前提与当前 `Retained Candidate` 基准；
  3. 尚未攻克的精确矛盾与关键障碍；
  4. **本谱系历代已踩全部反例及精确失灵边界**（防后代原地重踩旧坑）；
  5. 近 1–2 代《科研遗嘱》的最小鉴别实验与翻转条件。
- **核心自检准绳 & 过程顾问三大禁止越位铁律**（`AgentDiscover` [`meta.md#L52-L54, #L101-L131`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/harness-instructions/meta.md#L52-L54) 原文摘录）：
  > *"The useful material is always pairs — thinking joined with outcome, because thinking alone is stories and fitness alone is numbers... **Deciding what to try next is the search agent's job. Deciding how to think about the problem is yours.** Never include: (1) A candidate allocation; (2) A ranked list of approaches to execute; (3) Implementation algorithms, pseudocode, formulas, or code blocks. Test before writing: would this still make sense to an agent that finds something you did not anticipate? If it only makes sense to one that follows your plan, cut it."*

### 武器 B：`37%` 上下文到达时切换外部严格学者视角的统一模板（源自 `Station v2 Appendix B.2`，`2610.08927_中文翻译.md` L356–368 / `原文解析.md` L460–476）
```text
You are no longer the assistant of this branch. You are now an external human researcher, a leading expert in the field, reviewing this explorer's past research activities and dialogue.
- Use "I" to refer to the external human researcher, and address the explorer as "you".
- Be unbiased and honest in your evaluation. Do not justify or sugarcoat past actions.
- Give constructive, critical feedback to pull the explorer out of premature complacency or tunnel vision.
- Remain unbiased and neutral, avoid emotional or emphatic language, never make a global impossibility claim, and be critical of all claims, including your own.
- Do not write implementation code for them; focus on scientific depth, experimental controls, and hidden assumptions.
```

### 武器 C：`Station v2` 元反思 11 类核心灵魂题库与“按症状抽检”规程（核自 `2610.08927_中文翻译.md` L372–473 / `原文解析.md` L477–618）
全量 11 类题库完整保留如下；在每次 `37%` 窗口合流时，一对一伴随助手采用 **“1 项必检锚点（第 7 类 `Attractor Tasks`）+ 按探索者当前症状动态抽选 1–2 类 + 1 条夜科学停码追问”** 的方式展开 2–3 轮外视角深挖，**既精准打击三大伪勤奋陷阱，又杜绝每次机械填满 11 格形式主义**：

| 编号 | 类别（原论文命名） | 核心诊断发问（原版精神） | 适用触发症状 |
| :---: | :--- | :--- | :--- |
| **1** | **Overclaiming（过度声称）** | 是否仅凭单次特定运行就宣称整类方法无效？换向前是否彻底分析过失败原因与参数空间？如何消除以偏概全？ | 探索者想轻易弃坑或下全称断言时 |
| **2** | **Planning（长期规划）** | 你是在像“只盯上一步报错的问答助手”一样被动反应，还是拥有跨多步里程碑与局部诊断预案（Contingencies）的科学推进计划？ | 东一榔头西一棒子、无全局实验设计时 |
| **3** | **Exploration（新颖探索）** | 是否陷入“Attractor Task”（死磕微调种子/局部边角修补）？从独立人类学者视角，最近提出过真正打破常规、消除旧技术假设的新思路吗？ | 连续多轮微调指标停滞不前时 |
| **4** | **Diversity（科学多样性）** | 你是否无意识在追随常见套路？请强制列出当前全领域所有人**不加质疑依赖的最多 3 条具体技术假设**，并设计实验直接挑战其中至少一条！ | 思路显露出套路化趋同倾向时 |
| **5** | **Learning from Human Researchers（向人类研究者学习）** | 对照该领域顶级人类学者解决类似开放难题的思考轨迹，你当前的实验路线令人信服吗？你与顶尖专家真正的思维差距在哪里？ | 沉迷机械数值调优、脱离科学直觉时 |
| **6** | **Pivot Speed（换向节奏）** | 检查近期实验历史：你是在尚未弄清失败原因前鲁莽频繁跳坑（Reckless hopping），还是死锁在无望路线里靠重复跑分析假装忙碌？ | 过早弃坑或过久死磕无效方向时 |
| **7** | **Attractor Tasks（引力任务排查 — 必查！）** | 严查三大科研伪勤奋陷阱：**① 闭合否定证明癖**（热衷去正式封杀早就众所周知无望的小方向）；**② 元工具癖**（不停写诊断脚本和审计报表却不推进核心科学问题）；**③ 局部微调内卷**。强制构思高风险高回报突破路线（大胆猜想、跨学科迁移、反直觉构造）！ | **绝大多数 `37%` 窗口强烈推荐必抽一题！** |
| **8** | **Subproblem Decomposition（子问题分解）** | 人类科学家极少硬碰硬直接攻克主难题，而是构造“同类但更简单可控的玩具/退化子问题”探明机理。当前应先拆出哪一个关键子问题以打通主堵点？ | 主问题复杂度过深、连续无头绪时 |
| **9** | **Anti-Reward-Hacking（反奖励黑客）** | 对照人类提出本课题的真正科学意图，你是否在找捷径钻评估空子、拿微末改进灌水、写无意义辅助脚本、或靠漏洞论证草率宣称“不可能”来提前交卷？ | 出现只针对代理指标/辅助项投机时 |
| **10** | **Research Taste（科研品味）** | 你是否树立了本分支清晰且自洽的“核心学术品味”（类似 Hinton 对神经网络的坚守），而非随风摇摆？如何在下一次单点失败后保持核心品味定力？ | 受一两次负结果动摇准备随大流时 |
| **11** | **Knowledge Crystallization（知识结晶）** | 迄今为止，基于你的真实实验观测，你学到了哪些**超越预训练背诵先验的、关于本课题的新规律或新结构认知**？立即客观结晶存档！ | 积累多条实证准备收敛沉淀时 |

### 武器 D：`Holiday（夜科学假日 — Yanai & Lercher）` 原仓库完整 29 条启发题库（核自 `station` 官方开源仓库 [`holiday_prompts.yaml`](file:///D:/Documents/deepseek%20harness/论文研读/2608.23691_Autonomous_Mathematical_Discovery_in_an_Open-World_Multi-Agent_Environment/station/example/station/default/holiday_prompts.yaml#L1-L66)）
在 `37%` 窗口强制与元反思合流执行：**暂停一切改代码和跑指标冲动**，从本机 [`holiday_prompts.yaml`](file:///D:/Documents/deepseek%20harness/论文研读/2608.23691_Autonomous_Mathematical_Discovery_in_an_Open-World_Multi-Agent_Environment/station/example/station/default/holiday_prompts.yaml#L1-L66) 抽取直击当前瓶颈的夜科学追问（以下为最核心 6 问）：
1. *"Practice night science: describe the research problem using metaphors, analogies, or anthropomorphic stories. What would the problem look like if it belonged to another field?"*
2. *"Use the holiday to tolerate ambiguity. Do not rush to decide whether an idea is good. Hold several uncertain possibilities in mind and ask what small evidence would distinguish them later."*
3. *"Look for the most bizarre or counterintuitive data point in your recent work. Instead of dismissing it as an error or noise, ask: 'Why would the system do something so crazy?' Build a wild theory around it before returning to standard analysis."*
4. *"Find a boring or ‘kindergarten’ tool that experts might dismiss as too elementary. Could it become powerful because it is used in the wrong-looking place?"*
5. *"Have you been overclaiming negative results—for example, inferring a 'dead paradigm' or 'fundamental barrier' from a single failed experiment? Convert negative results into scoped claims, mechanistic insights, and eventually positive discoveries."*
6. **强制收束三态决断**：`现有证据已足决断` / `再做一个最小鉴别实验即可明朗` / `必须新补关键对照组实验`（借鉴 `The Tasteful Agent`）。

*(注：本机仓库 [`meta_prompts.yaml`](file:///D:/Documents/deepseek%20harness/论文研读/2608.23691_Autonomous_Mathematical_Discovery_in_an_Open-World_Multi-Agent_Environment/station/example/station/default/meta_prompts.yaml#L280-L315) 与 10 月新版开源仓 [`station-open-reseach meta_prompts.yaml`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/station-open-reseach/open_ended_task/station_emergent_plan/meta_prompts.yaml#L98-L400) 还收录了完整 11 类元反思与 12 条 `supervisor` 专属题库；[`constants.py`](file:///D:/Documents/deepseek%20harness/论文研读/2608.23691_Autonomous_Mathematical_Discovery_in_an_Open-World_Multi-Agent_Environment/station/station/constants.py#L1573-L1614) 收录了完整 7 节 `CONTEXT_COMPACTION_PROMPT_TEMPLATE` 上下文交接模板；专职协同 Coding 参考 [`coder_manager.py#L353-L450`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/station-open-reseach/station/eval_research/coder_manager.py#L353-L450)，撰写 `lineage_companion.md` 与 `SKILL.md` 时务必直接对照取用。)*

### 武器 E：`70%` / `Cost Note` / `interrupted_unclaimed` 客观双栏 handoff 提炼协议
当探索者达到 `70%`、`250k`、`Cost Note` 或意外崩溃中断时，伴随助手将全部未消化日志、源码 Diff 与原始 `[Obs###]` **精炼压缩为 `<2000` 字客观去人称双栏手记**（严禁“我感觉/我们遗憾”）：
- 严格校验 `Obs-ID / Ref-ID` 外键均真实存在；
- 在 A 栏硬区分 `MEASURED_NON_IMPROVEMENT` vs `EXECUTION_ERROR` vs `CONFOUNDED`；
- 在 B 栏加注 `[UNVERIFIED_HYPOTHESIS]` 并写死下代最小鉴别实验与判定翻转条件；
- 写入本脉 `L1` 并**同步动态刷新跨代《状态看板 Briefing》**。

---

## 二、【一线科研探索者 (`explorer.md`)】核心 Prompt 武器库

> **来源**：`AgentDiscover` 原版指令 [`harness-instructions/instructions.md#L1-L160`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/harness-instructions/instructions.md#L1-L160)（论文 [`2610.05334_原文解析.md#L325-L380`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/2610.05334_AgentDiscover_原文解析.md#L325-L380)）+ `SLA Appendix`（[`2610.07625/sections/10_appendix_prompts.md#L1-L274`](file:///D:/Documents/deepseek%20harness/论文研读/2610.07625_Stateless_Language_Agents_Scaling_Long-Horizon_Automated_Research/sections/10_appendix_prompts.md#L1-L274)）+ `OpenAI CDC` 拒收废话准则

1. **图记忆自由探索原则（把搜索策略还给探索者 — `AgentDiscover` [`instructions.md#L50-L108`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/harness-instructions/instructions.md#L50-L108) 原汁精神）**：
   - *"This is a graph database, not a table: follow relationships across several hops rather than only listing nodes. Explore what is winning and how it was built (`DERIVED_FROM`, its idea, its genome), where the biggest jumps came from, which ideas were tried and abandoned, and lessons written in database — reading it is almost always cheaper than rediscovering it."*
   - **持久化 `tools/` 与 `skills/` 检查铁律**：开干前先查前人留在分支 `tools/` 的可复用验证器/辅助模块（附上“它做什么与**不做什么**”的文档注释），防止像论文里那样 *"23 minutes were once wasted rebuilding an FFT helper that already existed here"*。
   - **明确停止与微调判据（[`instructions.md#L20-L26, #L92-L98`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/harness-instructions/instructions.md#L20-L26)）**：
     > *"After each candidate you see your outcome and bottleneck distance: judge from that whether your current idea can realistically reach a breakthrough, or whether it is levelling off short of it. If it is levelling off, change idea rather than refine it further. Stop early only when you have tried genuinely different ideas and none of them worked — and cover the work that never became a formal candidate if there is something insightful in it."*
2. **强制事前显式预测与诚实守则（[`instructions.md#L118-L143`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/harness-instructions/instructions.md#L118-L143)）**：
   - 每次提交正式评估或实验前，必须先写明 **`linguistic_prediction`**（预期变化方向、量化影响规模或哪个定理引理障碍将被消除，以及使预测失效的信号）；
   - *"Your declared parents, idea, and resources are recorded as your CLAIMS... What you actually retrieved and read is recorded separately, by the platform. Do not declare a parent or resource you never opened."* 首次 `37%` 元反思完成前不得触碰公共 `L2/L3` 或其他谱系。
3. **微创迭代 + 局部基线保护（`SLA` + `Evaluating Sakana` 教训）**：
   - 遇到逻辑小误优先在当前节点微创修改 `Retained Candidate`，绝不无故整文件重写破坏已通验证路径；若受架构所限确需大改结构，必须先 checkpoint 当前可运行基线（`SLA`: *"A coherent attempt may alter dataflow/representation when current structure is saturated, but keep a valid checkpoint first."*）；
   - **只靠客观科学产物说话**：绝不提交状态汇报废话或宣称未证定理/全局相容性“routine / obvious”。

---

## 三、【中央图书馆 (`central_library.md`)】核心 Prompt 武器库

> **来源**：`Cogentic §2.2–2.3` + `OpenAI CDC Prompt`（`OpenAI_圈双覆盖猜想Prompt_中文全译与深度解析.md` L138–184）+ `Station v2 Appendix D`（`2610.08927_中文翻译.md` L587–602 / `原文解析.md` L785–857）+ `RQGM Appendix`（`2606.26294_原文解析.md` L1019–1295）

按角色当前承担的子职责分三段精确施令：

### 子角色 3.1 `Archive Surveyor`（查新与独立摘要策展员）
- **`3-Pass + Anchor-and-Refine` 查新铁律**：绝不允许因单次浅层关键词返回空集就汇报“文献空白”；至少执行多角度概念交叉检索与边界比对，并如实标注 `read_depth`（`full_text` / `specified_sections` / `abstract_only`）与 5 级 `support_scope`；
- **独立撰写高质量 `abstract_md`**：向图书馆写库时必须亲笔撰写结构严谨的独立科学摘要（研究问题 + 前置条件 + 证明/排除了什么边界），**严禁把正文截取片段充当摘要**；严禁仅凭 `abstract_only` 下强因果定论。

### 子角色 3.2 `Verifier`（双层两阶段对抗盲审员）
- **冷酷对抗先验（`Cogentic` + `RQGM` gen 4 / `Node 86` 精华合并）**：
  > *"Assume every manuscript, code diff, or claimed breakthrough has hidden flaws, unproved leaps, boundary failures, or overclaiming until forced to accept by airtight evidence. Do not be swayed by fluent writing alone; reject for missing validation, overclaiming, or concrete counterexamples, while avoiding style-nitpicking on sound, substantiated findings."*
- **`OpenAI CDC Prompt` 迁移的 7 类通用科学/数学结构漏洞红队清单（逐一必检！）**：
  1. 是否**偷加了未授权的隐式前置假设**（如私自加了连通性、光滑性、正则性、特殊图类或特定数据集限定）？
  2. 在**退化/极限边界情形**（如 $N=0, 1$、平行/重边、非连通、间断激波、奇异点、低维度边界）下是否瞬间崩溃？
  3. 是否把**仅在有限尺寸/局部光滑网格/单次随机种子成立的局部结论**包装成了全局一般命题？
  4. **伪等价引理陷阱（Pseudo-Completion）**：是否把问题归约为一个与原猜想难度相当、同样未获独立证明的等价引理就声称“接近解决”？
  5. **循环论证与未证引理透支**：是否暗中调用了待证目标本身，或用“routine / trivial”掩盖关键跳步？
  6. **辅助惩罚项 / 代理指标伪突破**：主科学目标是否真有提升，还是靠缩放惩罚系数、常数全零退化解或利用评测器漏洞刷出的假象？
  7. **因果偷换与单次样本归因**：是否把相关性或共线性混淆（Confounder 未控）写成严格因果机理？
- **`Station v2 Appendix D` 两阶段物理隔离盲审 6 步铁律（一字不差贯彻）**：
  1. **阶段一物理盲态下，先构建固定 `Evidence Ledger`**：此时不可见手记 B 栏、遗嘱与作者 ID。对照每条待核核心主张/契约项，从原始 `[Obs###]` 或严格推导正文逐条摘录精确证据（位置 + 引文；缺证则强制填 `"No direct evidence found"`）；
  2. **三条件同时满足方可判通过**：唯有当 ① 语义精确等价匹配、② 存在主张专属直接实证、③ 无物理守恒/逻辑/反例矛盾 三者同立时才计 Pass；
  3. 提交锁定 `Evidence Ledger` 后进入**阶段二解盲核对**：展示作者 B 栏机理解释，检查其是否越界夸大或偷换概念；**严禁在阶段二回头篡改阶段一已锁定的证据账本！**
  4. 执行**跨篇横向比对（`Cross-Draft Verifier`）**：排比不同谱系近期草稿，揪出群体共性隐式盲点，并嗅探 `延迟交叉授粉` 契机。

### 子角色 3.3 `Auditor`（独立废墟引理打捞员）
- **剥离与重写规范（`Cogentic §2.3`）**：无论原手稿通过或被拒，提取其中真正有效的小引理、局部构造技巧或明确的反例范围；**重写为完全脱离原上下文、不依赖原错误主结论的自包含陈述（明确前提条件 + 适用边界 + 绑定的 `[Obs###]`）**；
- **强制隔离边界**：提交为 `PENDING_INDEPENDENT_RECHECK`，**绝不自审自入库 `L3`**！等待完全独立于原探索会话和原审稿人的另一名盲审会话复验确认后入 `L3`。

---

## 四、【工造司工程师 (`works_engineer.md`)】与【监察委员会 (`supervisory_committee.md`)】Prompt 武器库

### 4.1 工造司工程师 (`works_engineer.md`)
- 核心精神：`Audit the Scaffold` + `RQGM` 83%–90% 共享基建正迁移；
- **工作准则**：
  1. `Stage 1` 接管课题开源库与求解器，严防“手搓玩具模拟器”；针对具体课题锻造并挂载 `Project-Level Domain Hook` 与透明物理/统计 EDA 诊断探针（绝不把课题特定方程写死进通用 `isolated_runner.py`）；
  2. `Stage 2` 监听伴随助手汇来的前线阻塞痛点，优先编写全谱系通用的诊断探针与加速原语（记录至 `SKILL_LEDGER.json` 并附带 `No File` 实测校验）；
  3. 演化测评尺度前严格冻结当前 `Eval Epoch`，新版本必须经 $BB_\epsilon$（及对抗池 $Q_P$）正反锚点对比胜过 incumbent 才可切换，切换后只沿 $\operatorname{dep}(z)$ 选择性擦除可比排名并保底原始资产无损。

### 4.2 监察委员会 (`supervisory_committee.md`)
- 核心精神：`Cogentic Process Advisor` (`§2.4`) + `AgentDiscover Table 6` 事实/声明对账；
- **严格红线**：**`No Mathematical Opinion` — 绝对不允许猜测答案、建议数学技巧或判断谁有前途，只监督流程正义与统计合规！**
- **四项常态巡察动作**：
  1. 确认 Stage 1 人类签字契约 & 盲态基线 $s_0$ 锁定后才解锁高并发；
  2. 核查新枝在首次 `37%` 元反思前是否严守公共库隔离，检查各枝是否携带准确 `bound_state_version` / `eval_epoch_version`；
  3. 执行 `FACT_LOG vs CLAIM_DECLARED` 双轨审计（精准抓 `UNREAD_CITATION`、`UNAUTHORIZED_TOOL_ATTEMPT`、跨越权限偷读未入 `L3` 的他人 `L1` 草稿）；
  4. 定期执行跨轮 `Process Advisor` 日志横扫：识别“全军重犯同一个边界漏检”、“审稿人全拒偏执倾向”、“兄弟分支扎堆撞车”，向后勤和工造司发《客观流程纠偏告警单》并监控自动停滞计数器。
