# 知识卡 04：工造司与评测引擎工程规约（共享探针 × 可插拔钩子 × `RQGM` 四支柱）

> **核心依据来源**：  
> - `RQGM` [`中文综述#L11-L106`](file:///D:/Documents/deepseek%20harness/论文研读/2606.26294_The_Red_Queen_Godel_Machine_Co-Evolving_Agents_and_Their_Evaluators/2606.26294_RedQueenGodelMachine_中文综述.md#L11-L106) & [`原文解析#L400-L475`](file:///D:/Documents/deepseek%20harness/论文研读/2606.26294_The_Red_Queen_Godel_Machine_Co-Evolving_Agents_and_Their_Evaluators/2606.26294_RedQueenGodelMachine_原文解析.md#L400-L475) & [`L1335-L1562`](file:///D:/Documents/deepseek%20harness/论文研读/2606.26294_The_Red_Queen_Godel_Machine_Co-Evolving_Agents_and_Their_Evaluators/2606.26294_RedQueenGodelMachine_原文解析.md#L1335-L1562)  
> - `Station v2 (10 月新版开源仓)`：[`rooms/theory.py`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/station-open-reseach/station/rooms/theory.py#L1-L250) & [`eval_theory/auto_evaluator.py`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/station-open-reseach/station/eval_theory/auto_evaluator.py#L1-L400)（Lean 4 定理库累积拼接 `lake build` 验证、禁 `sorry` 正式提交 vs `sandbox` 沙箱、失败召唤 `TheoryDebugger`）；[`eval_research/base_evaluator.py`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/station-open-reseach/station/eval_research/base_evaluator.py#L1-L190)（可插拔任务评测基类与次级诊断指标结构化输出）  
> - `Audit the Scaffold, Not the Checkpoint` [`2609.34924`](file:///D:/Documents/deepseek%20harness/论文研读/2609.34924_Audit_the_Scaffold_Not_the_Checkpoint_A_Stationarity_Dichotomy_for_Recursive_Self-Improvement_in_Agentic_Coding/2609.34924_AuditTheScaffold_中文综述.md)（冻结模型权重的平稳性二分法定理：唯工具与诊断脚手架演化能突破假设类上限）  
> - `AgentDiscover` 官方开源仓：[`evaluator.py#L197-L267`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/agentdiscover/server/evaluator.py#L197-L267)（被评脚本 `network="none"` 隔离评估与只取末行 JSON）、[`tools_search.py#L253-L368`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/agentdiscover/server/tools_search.py#L253-L368)（`_genome_lock` 哈希去重锁 & **`_noise_phrase` 中位数突变步长噪声预警**）、[`Appendix C & A.4`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/2610.05334_AgentDiscover_原文解析.md#L309-L315)  
> - `Bayesian-Agent` [`2606.08348`](file:///D:/Documents/deepseek%20harness/论文研读/2606.08348_Bayesian-Agent_Posterior-Guided_Skill_Evolution_Across_LLM_Agent_Harnesses/2606.08348_Bayesian-Agent_中文综述.md)（`SKILL_LEDGER.json` 原始分母 $(S,F)$）

---

## 一、活体“工造司工程师 (`Works Engineer`)”在 `Stage 1–2` 的不可替代性

**反模式警示**：不要把工造司缩水成几个写死在 Python 里的静态评分函数。`Audit the Scaffold` (`2609.34924`) 证明：在基座 LLM 权重冻结条件下，同质多次采样只是在同一固定分布内抽奖（失败重叠度 $m^* = k$）；**唯有工造司持续演进与打造高质量诊断探针、环境基础设施和可信验证工具，才能真实扩张探索群体的有效假设空间 $\mathcal{H}_t(C)$**；而 `RQGM` (`2606.26294`) 实证表明，跨角色被接受补丁中 **83%–90%** 修改的是**全员共享基础设施（Shared Surfaces）**。

### 工造司工程师的核心使命
1. **`Stage 1` 接管环境与基线锚定**：
   - 接管开源依赖与计算工具（例如 PDE 求解内核、Lean 4 / 符号引擎、生信只读库），**严禁让探索者在草稿里从零手写玩具模拟器**；
   - 锻造确定性 EDA 物理/统计探针与透明分解指标（例如残差长尾剖面、质量/熵守恒漂移序列、各工况耗时向量），锁定盲态零号强基线 $s_0$。
2. **`Stage 2` 倾听前线痛点，优先打造共享基建**：
   - 通过伴随助手与后勤流转接收一线“工具缺位 / 黑盒无诊断信号 / 评测慢”痛点；
   - 打造面向全分支的**共享只读诊断探针**与性能加速原语；严禁替单一探索分支硬编码偏袒性的启发式求解参数。

---

## 二、通用底座隔离评估容器 vs 课题级可插拔验证钩子（硬解耦协议）

| 层次 | 所属文件/归属 | 允许包含的逻辑 | 绝对禁止（防底座腐化红线） |
| :--- | :--- | :--- | :--- |
| **通用底座跨进程容器** | [`evaluators/isolated_runner.py`](../greatwall-v6up-plugin/evaluators/isolated_runner.py)（底座静态代码） | ① 执行子进程与计分子进程严格分离（各自独立 Python 进程）；<br>② 环境变量白名单清洗，**禁用 `pickle` 反序列化传参**（防 `__reduce__` 与全局 Monkey-patch）；<br>③ 隐藏数据集只挂载给计分子进程，评估期 `network="none"` 且仅解析末行协议 JSON 屏蔽无关输出（参考 [`evaluator.py#L230-L263`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/agentdiscover/server/evaluator.py#L230-L263)）；<br>④ 通用输出健壮性拦截（维度形状、`NaN/Inf`、常数/全零退化解及与父代差异 $\le$ 图谱中位数突变步长的噪声预警，参考 [`tools_search.py#L338-L368`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/agentdiscover/server/tools_search.py#L338-L368) `_noise_phrase`）；<br>⑤ **标准可插拔课题钩子接口（`domain_hook_path`）** | **严禁硬编码具体学科公式或专业领域判官！**（例如绝对不可在通用评估器里写死 Burgers 激波熵判据、单细胞基因列表或某定理的硬编码检查逻辑） |
| **课题级可插拔验证钩子** | `<workspace>/evaluators/hooks/<topic>_hook.py`（**由工造司针对具体课题动态生成并挂载**） | ① **形式化证明**：规范化原命题 SHA-256 防改题面、`#print axioms` 公理审计、参照 `station-open-reseach` [`eval_theory/auto_evaluator.py#L290-L362`](file:///D:/Documents/deepseek%20harness/论文研读/2610.08927_Can_AI_Agents_Make_Open-Ended_Scientific_Discovery_Evidence_from_Station/station-open-reseach/station/eval_theory/auto_evaluator.py#L290-L362) 将新定理与历史已验全库按提交序拼接执行 `lake build` 禁 `sorry` 编译验证；<br>② **多保真物理仿真**：`Tier-1 -> Tier-2/3` 课程、领域守恒不变量（质量、凸熵、边界通量）；<br>③ **多目标帕累托**：Stage 1 人类锁定的各维底线向量 $\mathbf{r}_{\text{nadir}}$ 拦截奇异解 | 不得绕开通用容器直接暴露隐藏验证集路径；不得在未更新 `eval_epoch_version` 的情况下静默篡改评分尺。 |

> **Windows 宿主的坦诚沙箱声明**：在 Windows + Antigravity 环境下，跨进程子进程与环境变量清洗能够防住绝大多数 LLM 无意越界读取与进程内 monkeypatch，但**不能等同于 Linux Landlock 内核级文件系统强沙箱**。务必结合宿主策略与留出独立复核验证集来兜底。

---

## 三、`RQGM` 受控效用演化四大工程支柱（精确数学公式与实现）

当工造司需要对验证标准、课程难度（`Walk-to-Jump` 渐进障碍课程）或盲审规则进行演化升级时，**严禁在纪元中间直接改分**，必须严格履行 `RQGM` (`arXiv:2606.26294`) 四大支柱：

### 支柱 1：纪元局部平稳冻结与漏洞即时熔断（Epoch-Local Stationarity）
- 同一 `eval_epoch_version`（$\boldsymbol{j}$）内部，正式验证脚本、任务池分布与审稿门禁规则**绝对冻结**，确保跨代节点比较尺度一致；
- **异常漏洞熔断**：一旦发现评测泄漏、脚本越界读取或伪解刷分通道（如 `AgentDiscover Appendix C` 类漏洞），**立即触发熔断**：冻结并停用旧纪元产生的排名可比性，切换至安全修复后的新 `eval_epoch_version`。

### 支柱 2：双向正反锚点替换门禁（$BB_\epsilon$ 与对抗池 $Q_P$）
挑战者工具/审稿规约想替换当前在位者 $e_{\text{old}}$ 时，**不能只靠新标准自己打高分，必须在人类/真值锚点上PK**（默认 $\epsilon = 0.05$，至少 5 个锚点样本 `eval_anchor_min_samples = 5`；**平局时严格保留在位者 `tie -> incumbent`** 防止震荡）：
1. **纯客观槽位 / 一般工具门禁（$\epsilon$-Best-Belief 下界）**：
   $$BB_\epsilon(e) = I^{-1}_\epsilon\!\left(1 + S^{\mathrm{gt}}_e,\, 1 + F^{\mathrm{gt}}_e\right)$$
   其中 $S^{\mathrm{gt}}_e, F^{\mathrm{gt}}_e$ 为在独立真值锚点集上的正确与失败次数，$I^{-1}_\epsilon$ 为正则化不完全 Beta 函数的 $\epsilon$-分位数（Python 标准库可用二分/牛顿或直方Beta CDF实现，零第三方 SciPy 依赖）。
2. **对抗盲审 / 防伪突破槽位门禁（带对抗池 $P$ 的双向正反校准）**：
   将旧版审稿人错放的“AI 伪突破 / 浮夸论文”纳入对抗池 $P$，同时死守人类金标正例 $p_+$（含曾被误杀的反常高价值正例）与常规负例 $p_-$：
   $$Q_P(e) = \frac{1}{2}\, p_+(e) + \frac{1}{4}\, p_-(e) + \frac{1}{4}\, r_P(e)$$
   **工程意义**：既惩罚对 AI 废话心慈手软（要求提升对抗池拦截率 $r_P$），又用 $\frac{1}{2} p_+$ 死死拽住审稿人不能演化成 Sakana 式“为了零误放而 9/10 无脑全拒”的偏执狂！

### 支柱 3：沿依赖集 $\operatorname{dep}(z)$ 的选择性擦除（Selective Erasure）
每条观测与评分记录 $z$ 必须记录 `dep_slots`（它用到了哪个课题钩子 / 哪个盲审槽位）：
- 当槽位 $m$ 升版替换为 $\kappa_m^{(j'_m)}$ 时，**绝对不可全库销毁重来**！
- **精确执行规则**：仅扫描 $m \in \operatorname{dep}(z)$ 且 $\kappa_m(z) \ne \kappa_m^{(j'_m)}$ 的历史记录，擦除其**可比排名分 `comparable_rank_score = NULL`** 并重算受影响分诊/优先级缓存；**100% 无损保留代码快照 SHA、手记、原始输出文件 `raw_output_path` 以及不依赖 $m$ 的锚点记录**！

### 支柱 4：基于已缓存产物的按需均摊重评（Amortized On-Demand Re-scoring）
- 擦除 `comparable_rank_score` 后，**禁止阻塞主循环去对几百个死节点做全库重评**；
- 仅当后续调度/复活/交叉授粉或 `Stage 3 Comparator` 再次选中某个旧候选时，工造司才基于该候选**已缓存的代码与原始产物**用新钩子按需重算一次；按 `RQGM Prop. 5`，在指数级纪元间隔 $\rho > 1$（如 $\rho = 2$）下，总重评开销严格有界于 $\le \frac{\rho}{\rho - 1} B$（不会发生 $\mathcal{O}(B^2)$ 爆炸）。

---

## 四、双层工具边界（`<worktree>/tools/` vs 全社区共享）与 `SKILL_LEDGER.json` 演进账本

明确划清个人/顾问查询视图、分支代码复用与全社区公共工具之间的三条工程边界：
1. **A 档（只读图查询视图 `register_saved_graph_query`）归伴随助手与监察委**：用于把常忘问的历史排查视角（如“近 5 条同家族失败边界”）封装成只读参数化 SQL 视图，经写子句拦截 + `EXPLAIN QUERY PLAN` 校验后挂出并以 `USED_TOOL` 跟踪实用度，不涉及可执行 Python 代码；
2. **第一层代码（分支私有 `<worktree>/tools/`）随分支工作树代际自留**：依据 `AgentDiscover` [`instructions.md#L50-L67`](file:///D:/Documents/deepseek%20harness/论文研读/2610.05334_AgentDiscover_Autonomous_Discovery_with_Minimal_Search_Scaffolding/AgentDiscover/harness-instructions/instructions.md#L50-L67)，探索者在各自 `dsh-experimental-tool-worktree` 留存可复用模块，每个模块 docstring 必须显式写清 **`What it does`、`Interface` 以及 `What it does NOT do`**；探索者开干前先查本分支 `tools/`（避免如论文实录般白费 23 分钟重造已有 FFT 辅助模块），默认不跨分支直接拷贝；
3. **第二层代码（B 档全社区共享探针）与 `SKILL_LEDGER.json` 由工造司专掌晋升**：当某分支 `tools/` 中的诊断/验证模块显露出跨学派 `RQGM` 正迁移价值时，提请**工造司**接手去偏见重构、补全单测与 **`No File` 落盘检验**，方准晋升至全社区共享池并依据 [`Bayesian-Agent`](file:///D:/Documents/deepseek%20harness/论文研读/2606.08348_Bayesian-Agent_Posterior-Guided_Skill_Evolution_Across_LLM_Agent_Harnesses/2606.08348_Bayesian-Agent_中文综述.md) 三铁律登记：
   - 在 `skills/SKILL_LEDGER.json` 必须记录：`skill_id`, `applicable_scope`（适用课题类型与输入边界）, `version`, `raw_success_count (S)`, `raw_failure_count (F)`, `last_verified_artifact_path`, `rollback_pointer`；
   - 禁止根据**单次偶然失败**直接改写共享全局规则；
   - **强制 `No File` 落盘核验**：每次更新探针、技能或钩子脚本后，必须实测其目标产出文件路径非空且实际可执行通过，方准递增生效版本号。
