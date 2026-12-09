# GreatWall Agent 仪器科学工程架构与运行机制详述白皮书（Instrument Science Engineering）

> **适用版本**：GreatWall Agent `v0.4.4-alpha.1`  
> **文档定位（零前提可读原则）**：本文假设读者**没有任何过往对话上下文**，系统拆解 GreatWall Agent 的**仪器科学工程（Instrument Science Engineering，亦称“科研仪器科 / 工造司”）**。阅读本文后，你可以完整复述：为什么科研工具系统绝不能被写死成单一学科的 Python 竞赛评分机、面向开放社区科学插件的**三层正交科研工具架构**如何运转、四类执行适配器如何无痛承接 Python 脚本 / Lean 4 / C++ / 化学与生物计算 CLI / 外部科学 MCP 插件与共享代码库、为什么必须将“工具能力类型”与“题面官方验收权威（`BENCHMARK_GATE`）”彻底解耦、观测记录本与观测瞬间代码快照如何保障可复现性，以及仪器科如何专注跨波次复用的通用科研基建。  
> **阅读说明**：本文以 **`v0.4.4` 开放科研工具与插件完整设计规范**为主线撰写，并在第 8 章列出源码模块锚点与当前对齐清单。

---

## 目录

- [第 1 章：仪器科学工程的使命与跨学科开放难题](#第-1-章仪器科学工程的使命与跨学科开放难题)
- [第 2 章：面向开放社区插件的三层正交科研工具架构](#第-2-章面向开放社区插件的三层正交科研工具架构)
- [第 3 章：《工具使用手册》强制交付、统一目录与分级健康自检](#第-3-章工具使用手册强制交付统一目录与分级健康自检)
- [第 4 章：不可变实验记录本（`observations`）、三档调用与观测瞬间快照](#第-4-章不可变实验记录本observations三档调用与观测瞬间快照)
- [第 5 章：纯粹科学边界、版本域隔离与 Stage B 诚实重评](#第-5-章纯粹科学边界版本域隔离与-stage-b-诚实重评)
- [第 6 章：仪器科职责边界与历史兼容的冻结快照直测引擎（`DISCRIMINATOR`）](#第-6-章仪器科职责边界与历史兼容的冻结快照直测引擎discriminator)
- [第 7 章：防洪报修队列、工具维护治理与自动熔断机制](#第-7-章防洪报修队列工具维护治理与自动熔断机制)
- [第 8 章：源码模块映射与 `v0.4.4` 代码对齐清单](#第-8-章源码模块映射与-v044-代码对齐清单)

---

## 第 1 章：仪器科学工程的使命与跨学科开放难题

在真实科研实验室中，仪器工程师（Research Software Engineer, RSE）的职责是**建造、接入、校准并维护研究共同体赖以探索客观世界的科学工具**——而不是充当“只会给单文件 Python 作业判 PASS/FAIL 的在线评测机管理员”。

如果把科研工具系统设计得过于狭隘或隐性过拟合竞赛评分场景，一旦换到不同学科（例如纯数学 Lean 4 证明、分子动力学与结构生物学、流体仿真、多文件算法工程，或未来从开放社区直接引入的各类科学插件），系统立刻会在六个方面全面撞墙：

1. **执行协议写死在“单文件 Python `run/evaluate`”**：真实科研的候选制品可能是多文件 Lean 4 工程目录、C++/Rust 编译产物、`.pdb/.cif` 分子结构文件、大型矩阵 `.npy/.parquet`，工具本身可能是独立 Conda/uv 虚拟环境里的二进制 CLI、GPU 计算程序或外部科学 MCP 服务。若容器只认单一 `.py` 且强行把输入输出塞进扁平 JSON，跨领域必炸缸。
2. **工具功能、运行载体与验收权威混为一谈**：造一台“局部跨分支对比探针”或引入一个“外部化学性质计算插件”，与“本题人类指定的官方必须通过的验收标准”是完全正交的两件事。若系统把任意注册的检验/环境工具都自动当成全题 `FULL_GOAL` 必须绑定的行政门槛，就会反过来卡死纯理论推演或新范式突破论文。
3. **观测表被二元 `PASS/FAIL` 与扁平标量绑架**：大量前沿科学实验产出的是高维数据结构、统计分布、谱图、证明树日志或分子构象文件，而不是单一布尔值或标量分数；同时探索者在拿到正式实验收据后还会在工作树里继续画图分析与写论文，绝不能因为后续改了分析脚本就作废历史实验记录。
4. **平台工具故障误伤科学探索**：“候选算法自身写错”“仪器或社区插件内部报错”“宿主环境/网络超时”三者必须物理隔离归因；绝不能因为仪器故障或环境波动冤枉探索者、扣预算或把正常路线记成科学死胡同。
5. **“僵尸工具”与双轨割裂**：仪器科造出的工具和引入的社区插件若没有清晰的使用手册与统一发现入口，或把隔离评测器与公共领域代码库割裂在两张互不相通的账本里，探索者要么看不见、要么猜接口反复报错。
6. **非科学“伪工具癌”与一次性判别器熵增**：探索者陷入文书焦虑时可能要求仪器科写“论文字数/排版检查脚本”；研讨会委托的一次性跨分支对拍脚本若跑完后永不退役，也会越积越多污染后续探索与盲审环境。

**因此，仪器科学工程的清晰定位是：研究共同体的开放科学工具、插件与度量衡工程部——统一承载“自造仪器 + 社区科学插件 + 共享领域代码库”，以严密的版本溯源与隔离归因保障科学可复现性，同时绝不向任何单一学科过拟合。**

---

## 第 2 章：面向开放社区插件的三层正交科研工具架构

GreatWall `v0.4.3` 建立一套面向跨学科通用科研与开放社区插件生态的**三层正交架构**：

```mermaid
flowchart TB
    subgraph L1["第 1 层：统一科研工具与插件注册表 (instruments) + 四类执行适配器"]
        A1["python_eval 适配器<br/>Python 验证器/数值仿真<br/>(兼容 run/evaluate 与文件直传)"]
        A2["cli_runner 适配器<br/>通用命令行与多文件工程<br/>(Lean 4 / C++ / Rust / Conda / uv / Docker)"]
        A3["mcp_plugin 适配器<br/>开放社区科学 MCP 插件<br/>(化学 / 生信 / 结构生物 / 数据库 / 云仿真)"]
        A4["toolkit_lib 适配器<br/>共享只读领域代码库<br/>(统一收编原 SKILL_LEDGER)"]
    end

    subgraph L2["第 2 层：四维正交元数据（彻底摘离工具类型与验收权威）"]
        M1["tool_kind (功能形态)<br/>ENV | ANALYZER | VERIFIER | TOOLKIT"]
        M2["adapter_type (执行载体)<br/>python_eval | cli_runner | mcp_plugin | toolkit_lib"]
        M3["source_origin (来源归属)<br/>WORKS_BUILT | COMMUNITY_PLUGIN | HUMAN_PROVIDED"]
        M4["authority_level (验收权威 · 默认 RESEARCH_TOOL)<br/>RESEARCH_TOOL (95% 自由使用)<br/>BENCHMARK_GATE (仅 Parse 0 显式指定)"]
    end

    subgraph L3["第 3 层：不可变实验记录本 (observations) × 隔离归因 × 跨代可比性"]
        O1["ArtifactRef 泛化输入<br/>单文件 / 工程目录 / JSON / 外部 ID"]
        O2["结构化输出 + 产物附件<br/>summary + metrics + output_artifacts + 可选 verdict"]
        O3["四态物理归因<br/>OK | CANDIDATE_ERROR | INSTRUMENT_ERROR | INFRA_ERROR"]
    end

    L1 --> L2 --> L3
```

### 2.1 第 1 层：统一工具注册表 × 四类可插拔执行适配器（Adapter）

任何科研工具——无论是 `works_engineer` 为本题从零编写的仪器、人类开题提供的基准环境，还是未来从开放社区直接安装的科学插件——都通过**同一套轻量 Manifest（编号、版本指纹、用途摘要、结构化《工具使用手册》、运行环境声明与自检方案）**注册进系统，按真实运行形态挂载对应适配器：

| Adapter 类型 | 适用学科与典型场景 | 输入载体（`ArtifactRef`） | 输出与观测留痕 |
| :--- | :--- | :--- | :--- |
| **`python_eval`** | 数学建模、算法基准、Python 数值与符号验证器（100% 兼容既有脚本） | Python 模块（`run(public_input)` 或自定义入口）、单文件或 JSON | 标准四态字典 + 指标字典 + 可选附件路径；支持 Stage A 持久化与 Stage B 重评 |
| **`cli_runner`** | **Lean 4 (`lake build`)、Coq、C++/Rust/Julia 求解器、OpenFOAM、RDKit/PyMOL/OpenMM CLI、独立 Conda/uv 虚拟环境、容器** | **任意文件或完整工程目录路径** + 可选参数 JSON（绝不强把二进制或大目录转成 JSON 字符串！） | 进程退出码 + 结构化结果摘要 + **任意产出文件/图表/证明日志目录**，支持按插件 Manifest 声明受控环境变量白名单（如 `CONDA`、`VIRTUAL_ENV`、`LEAN_PATH`、`CUDA_VISIBLE_DEVICES`） |
| **`mcp_plugin`** | **面向开放社区直接接入的外部科学 MCP 插件**（如 PubChem/ChEMBL、AlphaFold/Foldseek、基因组数据库、物理仿真云服务等） | 外部工具 JSON 参数或实体标识符（如 UniProt ID / SMILES / DOI） | 探索者按统一手册调用受控外部工具，内核自动将「调用入参 + 插件版本 + 返回摘要与下载产物路径」固化为可复现的 `[Obs-###]` 收据 |
| **`toolkit_lib`** | 跨树共享的可导入领域计算库与公共脚手架（**将原先割裂的 `SKILL_LEDGER` 正式收编进统一工具体系**） | 由探索者在工作树中直接 `import` 或命令行调用 | 以只读目录同步/挂载至工作树，带版本指针、API 手册、最小自检与复用溯源 |

### 2.2 第 2 层：四维正交属性——彻底解耦「工具能力」与「验收权威」

每件工具在 `instruments` 注册表中携带四个彼此独立、绝不互相劫持的正交维度：

1. **`tool_kind`（客观科学功能）**：
   - **`ENV`**：可控实验/仿真环境（给定方案或参数，产生客观现象与实验数据）；
   - **`ANALYZER`**：机理诊断、统计分析、可视化、反例搜索与**跨分支对比判别探针**（不强迫输出 PASS/FAIL）；
   - **`VERIFIER`**：自动化或形式化检验器（如 Lean 4 编译器校验、约束满足验证器、基准测试器，可输出 `PASS / FAIL / UNDECIDED`）；
   - **`TOOLKIT`**：公共可复用领域代码库、数据接口或社区工具封装。
2. **`adapter_type`（执行载体）**：`python_eval | cli_runner | mcp_plugin | toolkit_lib`。
3. **`source_origin`（来源归属）**：`WORKS_BUILT`（仪器科自造或定制维护）、`COMMUNITY_PLUGIN`（外部/社区科学插件接入）、`HUMAN_PROVIDED`（人类开题提供）。
4. **`authority_level`（验收权威，核心解耦开关！）**：
   - **`RESEARCH_TOOL`（默认值，覆盖 95% 以上工具）**：所有日常自造仪器、跨分支判别器、分析探针、公共代码库以及社区科学插件默认均属此层级——它们**自由建造、自由引入、自由调用，绝不会因为注册进库就莫名其妙变成卡死全院论文的行政门槛**！
   - **`BENCHMARK_GATE`（显式官方验收尺，默认无！）**：**唯有当人类首席科学家在 `Parse 0` 契约中显式指定“本题存在必须通过的官方验收标准工具”时，才对该指定工具授予 `BENCHMARK_GATE` 权威**。
     - 对于带有官方仿真验收或基准榜单的工程/竞赛课题：人类在 `Parse 0` 挂接对应的 `BENCHMARK_GATE`，审稿合流 `FULL_GOAL` 时由内核核对是否具备该门禁工具的有效正式观测；
     - 对于开放式纯数学猜想、理论物理推导、新材料/生信机理探索课题：**本题不设机械的 `BENCHMARK_GATE`**，任何论文是否达成 `FULL_GOAL`，由 Stage 2 盲审红队结合 `question_goal_md` 原始目标与严格证明/可复现实验证据做真正的科学实质裁决！

### 2.3 四态物理归因协议

无论经由哪一类适配器执行，所有工具调用结果都统一归约为**四态物理归因**（[base_instrument.py](../../greatwall-v6up/core_python/evaluators/base_instrument.py)），确保“判不了绝不冤枉判负”：

- **`OK`**：工具正常运行完毕，返回客观摘要、可选指标字典 `metrics`、可选输出产物路径 `output_artifacts` 与可选 `verdict`（仅 `VERIFIER` 或显式校验模式输出 `PASS | FAIL | UNDECIDED`，其他工具可为 `None`）；
- **`CANDIDATE_ERROR`**：探索者的候选代码、输入文件或证明草稿自身存在语法/编译/运行时/契约错误。留在本树由探索者自行修正，**永不污染中央图书馆跨树反例架 `[L2]`**；
- **`INSTRUMENT_ERROR`**：工具脚本自身 Bug、接口契约违约或社区插件适配层报错。**对探索者绝对零处罚**——不扣预算、不写脏缓存、不记死胡同，并在同一事务内自动向 `works_engineer` 派发高优修缮工单；
- **`INFRA_ERROR`**：宿主机超时、内存不足、外部社区服务暂时不可达等环境故障。同样**对探索者零处罚**，不污染缓存。

---

## 第 3 章：《工具使用手册》强制交付、统一目录与分级健康自检

### 3.1 强制交付《工具使用手册》与统一图书馆发现入口

为了彻底根治“工具建好了但没人知道、或者猜接口反复报错”的痛点：
1. **双字段必填门禁**：无论是仪器科自造工具，还是封装接入一个开放社区科学插件，注册或升版时都必须同步交付：
   - `purpose_one_liner`：一句清晰说明该工具的科学用途、适用学科/子题范围与来源属性；
   - `usage_manual_md`：结构化《工具使用手册》，写明输入 `ArtifactRef` 契约、最小可复跑调用样例、配置参数、输出摘要/附件字段含义及依赖环境说明（拒绝空白、过短或未展开的 Shell 字面量占位符）。
2. **统一曝光进图书馆轻索引**：
   - 在探索者开局与 `get_library_overview` 的轻量目录索引中，设有专门的**《可用科研仪器与科学插件名录》**（覆盖本题专用工具、`question_id="ALL"` 全项目通用工具、已接入的社区科学插件以及共享 `TOOLKIT` 代码库），按单行紧凑呈现，绝不塞爆上下文；
   - 任何角色（包括探索者、伴随导师、盲审官与总控）按需调用 **`get_library_entry(entry_id="INST:<instrument_id>")`** 即可秒读完整《工具使用手册》；即使一次性判别器已退役（`is_active = 0`），依然可凭 `INST:<id>` 完整溯源其历史版本手册与冻结快照。

### 3.2 分级健康自检（取代僵化静态 JSON 校准表）

跨学科科研工具形态各异，强迫所有工具都手捏一套静态 JSON 字典用例并不现实。`v0.4.3` 实行与工具形态相匹配的**分级健康自检门禁**：

| 工具形态 | 上线 / 升版前的必过自检要求 |
| :--- | :--- |
| **确定性 `VERIFIER` 检验器 / `BENCHMARK_GATE` 官方尺** | **正/负/毒样本回归测试 100% 匹配**：必须附带存放于外置隐蔽区 `_hidden_calibrations/` 的回归集，至少覆盖坏样本（`CANDIDATE_ERROR`）、已知作弊毒样本（`OK + FAIL`，历史上抓获的 `EXPLOIT` 必纳入永久回归）与合法正例（`OK + PASS`），子进程 100% 通过方可上线 |
| **`ENV` / `ANALYZER` / `cli_runner` / `mcp_plugin` / `toolkit_lib`** | **最小可复现健康自检（Smoke Test）**：只需附带 1 条真实可运行的最小冒烟自检，验证运行环境就绪、输入输出与《工具使用手册》一致、无崩溃或协议违约即可上线，不再强迫非确定性模拟、形式化编译或外部社区插件去手捏僵化 JSON |

---

## 第 4 章：不可变实验记录本（`observations`）、三档调用与观测瞬间快照

### 4.1 观测表回归「不可变科研实验记录本」本质

在 `v0.4.3` 中，`observations` 表不再只是“记录分数和 PASS/FAIL 的打分表”，而是全院的**不可变客观实验记录本**：
- 任何经由受控工具/插件跑出的客观可复现测量，无论它是否带二元 `PASS/FAIL`（例如化学分子对接能量与结构文件、Lean 4 形式化编译日志、物理场仿真演化曲线、跨分支机理诊断剖面），只要留存了完整复现元数据，都享有签发一等公民收据 **`[Obs-###]`** 的同等地位；
- 每条 `[Obs-###]` 永久绑定：`instrument_id` + `instrument_version` + `adapter_type` + 输入指纹 + 规格指纹 + 冻结代码/输入快照路径 + 输出摘要/指标/产物附件路径 + 事前可证伪预期 `linguistic_prediction`。

### 4.2 同一份候选制品的三档调用（`run_isolated_eval`）

| 调用档位 | 用途定位 | 落库目标 | 核心约束 |
| :--- | :--- | :--- | :--- |
| **`probe`** | 高频快速调试、参数摸底与低成本诊断 | `probe_diagnostic_logs` | 不占用正式观测号，便于快速试错定位 |
| **`official`** | 正式受控实验/验真，产出可被论文与审稿引用的凭证 | `observations`（签发不可覆写 `[Obs-###]`） | 调用前必填 `>= 5` 字的事前可证伪预期 `linguistic_prediction`（防事后编故事），同步自动冻结当次代码/制品快照 |
| **`heavy`** | 异步重计算实验（大规模仿真、长时间证明编译或批量采样） | `async_eval_jobs` → 完成后落 `observations` | 提交瞬间冻结代码、输入与工具版本入队，立即返回 `job_id`，支持长时计算、崩溃续跑与幂等取回 |

### 4.3 四元复合缓存与观测瞬间冻结快照解耦

```mermaid
sequenceDiagram
    participant EXP as 探索者 (explorer)
    participant RUN as 多适配器隔离执行器 (isolated_runner)
    participant FS as 外置资产区 ($PLUGIN_DATA)
    participant DB as SQLite 单写者库

    EXP->>RUN: run_isolated_eval(tier="official", artifact, linguistic_prediction)
    RUN->>RUN: 计算四元复合 cache_key<br/>(entry_sha256 + tools_sha256 + spec_sha256 + inst_sha256)
    RUN->>DB: 查缓存是否命中有效观测
    alt 缓存未命中
        RUN->>RUN: 按 adapter_type 隔离执行 (python_eval / cli_runner / mcp_plugin)
        RUN->>FS: 原子冻结本次候选制品快照与输出产物<br/>-> eval_artifacts/<obs_id>/{code_snapshot, outputs}/
        RUN->>DB: 单写者短事务写入 observations ([Obs-###])<br/>绑定 (instrument_id, version, frozen_code_snapshot_path, output_artifacts)
    end
    RUN-->>EXP: 返回 [Obs-###] 收据、四态归因、摘要、指标与产物路径
```

**关键解耦红利**：
- 探索者拿到 `[Obs-042]` 之后，可以完全放心地继续在同一工作树里写画图脚本、做消融分析或撰写 `papers/<slug>/`，**绝不会因为工作树后续变动导致交班拒绑历史观测**；
- 送审时，Stage 2 双区盲审沙箱直接把每条已绑观测的冻结快照挂载到只读区 `submission/obs_snapshots/<obs_id>/`，保证盲审复现 100% 还原当时产生收据的精确版本。

---

## 第 5 章：纯粹科学边界、版本域隔离与 Stage B 诚实重评

借鉴 *The Red Queen Gödel Machine (RQGM)* 与 *Audit the Scaffold* 思想，仪器科在保持开放的同时守牢三条科学底线：

1. **纯粹科学边界门禁**：`submit_works_ticket` 自动拦截要求编写“论文排版检查器、字数统计器、manifest 打包辅助脚本”等非科学文书伪工单，确保仪器科的算力 100% 投入到真实的科学测量工具与社区科学插件工程中；
2. **运行期基准稳定性契约**：进入 `STAGE2_EVOLVE` 后，**仅对 `authority_level == 'BENCHMARK_GATE'` 且处于 `HEALTHY` 状态的官方必过基准尺**锁死无故障升版（唯当绑定真实 `INSTRUMENT_ERROR` 或 `EXPLOIT` 工单时方可升版），防止运行中途随意晃动基准标尺破坏跨代可比性；普通 `RESEARCH_TOOL`（不论 `VERIFIER / ENV / ANALYZER / TOOLKIT`）均可响应 `PAIN_POINT` 正常升版或以独立新工具注册上线，互不误杀；
3. **版本域隔离与 Stage B 诚实重评**：
   - 每条 `[Obs-###]` 永久绑定 `(instrument_id, instrument_version)`，不同版本工具跑出的结果严禁混为一谈；
   - 当工具因修故障或封漏洞升版至 `v(N+1)` 时，旧版本观测由内核在同一写事务内置为 `PENDING_REVALIDATION` 并入队 `pending_revalidation_queue`（受触发器 `trg_obs_pending_reval_require_queue` 强制一致）；
   - 对于支持两阶段分离的工具，`works_engineer` 调用 `recompute_stage_b_only` 读取持久化原始产物按新版重算并保留血缘 `revalidated_from_obs_id`，不兼容则诚实标为 `INCOMPATIBLE`，绝不伪造可比成绩。

---

## 第 6 章：仪器科职责边界与历史兼容的冻结快照直测引擎（`DISCRIMINATOR`）

在 `v0.4.4` 的默认宏治理体系（双场无主席海报学术会 × 三席独立旁观算力制衡局）中，**仪器科（`works_engineer`）回归其纯粹的科研基础设施本职——建造与维护跨波次复用的通用实验环境、高性能分析工具、共享代码库与开放社区插件，修补环境故障与封堵评测漏洞**。会议不再向仪器科派发拖慢节奏的一次性单轮判别短单，避免打断仪器科的通用基建节奏；凡涉及假说与机制分歧，直接在后续波次的学派探索与对照实验中自然推进。

同时，底层内核仍向后兼容保留了冻结快照直测引擎（`works_discriminator_eval.py`），当人类总控或传统单主席模式显式派发 `DISCRIMINATOR` 对比任务时，仍遵循以下无污染机制：

```mermaid
flowchart LR
    CONF["研讨会公报签发 DISCRIMINATOR<br/>(附 target_node_ids 与判别需求)"] --> TKT["写入 works_engineering_queue<br/>(ticket_type='DISCRIMINATOR', status='OPEN')"]
    TKT --> WE["works_engineer 建造并注册<br/>一次性 ANALYZER 判别工具<br/>(authority_level='RESEARCH_TOOL')"]
    WE --> RES["works_engineer 调用 resolve_works_ticket<br/>(resolution='RESOLVED', instrument_id=...)"]
    RES --> EVAL["works_discriminator_eval.py 自动触发<br/>对 target_node_ids 的冻结快照执行隔离对比评测<br/>(零伪探索节点 · 零谱系污染)"]
    EVAL --> RPT["客观对比报告写入<br/>discriminator_eval_report_json<br/>直达下波研讨会硬账本"]
    RPT --> RET["同事务自动退役该一次性判别工具<br/>(instruments.is_active = 0)<br/>历史手册仍可凭 INST:<id> 溯源"]
```

**三项保障**：
1. **零谱系污染**：直测引擎优先定位目标节点的 `observations.frozen_code_snapshot_path`、`lineage_nodes.candidate_rel_path` 或封存快照根目录（不再只猜单一的 `solution.py`），直接隔离对拍，不派生伪探索节点；
2. **默认 `RESEARCH_TOOL` 永不误伤主线**：一次性判别器归属 `tool_kind = 'ANALYZER'`、`authority_level = 'RESEARCH_TOOL'`，绝不会因为被造出来就触发任何 `FULL_GOAL` 硬门禁；
3. **结案即自动退役与按需升版重激活**：工单 `RESOLVED` 结案时，内核同事务自动将该子题专属一次性判别工具置 `is_active = 0` 退役（自动豁免 `question_id = 'ALL'` 的全局工具以及 `BENCHMARK_GATE` 官方基准尺）；若后续波次需要基于同 ID 迭代复用，允许 `upgrade_instrument_with_calibration` 直接对 `is_active = 0` 历史仪器升版并重新激活，杜绝“升版报不存在、重注册报冲突”的死锁。

---

## 第 7 章：防洪报修队列、工具维护治理与自动熔断机制

1. **五类标准化工程工单（`submit_works_ticket`）**：
   - 全院 8 个角色共享提交入口，支持五类工单：`INSTRUMENT_ERROR`（工具脚本或插件故障）、`EXPLOIT`（盲审或探索抓获的评测漏洞）、`DISCRIMINATOR`（跨分支判别对拍）、`PAIN_POINT`（影响多树的领域工具需求或社区插件接入请求）与 `DUPLICATE_TOOL`（重复工具整合）；
   - **防洪流控**：单会话最多提交 2 张工单，相同 `(question_id, ticket_type, instrument_id)` 自动合并递增 `report_count`；当全院 `OPEN` 工单总数 $\ge 8$ 时，拦截非总控/非人类发起的低优工单（`PAIN_POINT / DUPLICATE_TOOL`），保证 `INSTRUMENT_ERROR / EXPLOIT / DISCRIMINATOR` 永远畅通；
   - **轻索引队列与安全查阅边界**：`get_works_engineering_queue` 默认返回轻索引单行摘要（根治大队列 50 KB Spill），传入 `ticket_id` 可按需直查单张工单完整无截断 `description`、结构化 `payload` 与关联冻结快照路径；每单结案必须附带明确 `resolution_note`，严禁静默关单；`works_engineer` 查阅探索分支 `worktrees/` 代码仅通过原生只读工具 `read / glob / grep`，Shell 严禁触碰 `worktrees/`。
2. **自动熔断机制**：同一工具连续触发 `INSTRUMENT_ERROR` 达到 **3 次**（`instrument_unhealthy_consecutive_error_threshold = 3`）时，内核自动置 `health_status = 'UNHEALTHY'` 熔断，阻止后续探索者继续踩坑，直至 `works_engineer` 修复升版并通过自检后恢复 `HEALTHY`。
3. **共享代码库注册表统一**：原平行维护的 `update_skill_ledger` 工具已正式退役，共享领域代码库统一通过 `register_question_instrument(tool_kind="TOOLKIT", authority_level="RESEARCH_TOOL")` 纳入 `instruments` 表与图书馆轻索引，彻底消除“仪器表”与“技能台账”两张皮。

---

## 第 8 章：源码模块映射与 `v0.4.4` 代码对齐清单

### 8.1 仪器科学工程核心源码锚点

| 职责域 | 精确源码文件 | 核心入口 / 关键对象 |
| :--- | :--- | :--- |
| **工具契约与多适配器执行引擎** | `core_python/evaluators/base_instrument.py`<br>`core_python/evaluators/isolated_runner.py`<br>`core_python/evaluators/calibration_runner.py` | 协议校验、四态归因、四元复合缓存、冻结代码快照与健康自检/回归运行器 |
| **工单提交与科学边界拦截** | `core_python/mcp_server/control_plane/lifecycle_ops.py` | `submit_works_ticket`、`_NON_SCIENTIFIC_TICKET_RE`、防洪流控 |
| **仪器注册、自检升版与结案** | `core_python/mcp_server/tools_works.py`<br>`core_python/mcp_server/works_revalidation.py` | `get_works_engineering_queue`、`register_question_instrument`、`upgrade_instrument_with_calibration`、`recompute_stage_b_only`、`resolve_works_ticket` |
| **判别器冻结快照直测引擎** | `core_python/mcp_server/works_discriminator_eval.py` | 对 `target_node_ids` 冻结快照隔离对拍并生成结构化对比报告 |
| **工具契约与角色宪章** | `core_python/mcp_server/tool_specs_governance.py`<br>`core_python/agents/works_engineer.md` | 5 个仪器科窄工具 Schema 与科研软件工程师（RSE）宪章 |

### 8.2 现行代码基线与 `v0.4.4` 对齐清单

> [!NOTE]
> **`v0.4.3-alpha.7` 落地状态与延后项清晰标注**：
> 1. **已完成与 `alpha.7` 对齐**：
>    - 彻底拔除 `tools_verifier_merge.py` 中对任意 `VERDICT/ENV` 硬拦截 `FULL_GOAL` 的隐性过拟合，改为仅当 `authority_level == 'BENCHMARK_GATE'` 时生效；
>    - `instruments` 表已幂等补齐四维正交列（`tool_kind / adapter_type / source_origin / authority_level / env_allowlist_json`），默认 `RESEARCH_TOOL`；`observations` 补齐 `adapter_type / output_artifacts_json`；`parse0_contract` 补齐 `benchmark_gate_instruments_json`；
>    - **`alpha.6–alpha.7` 硬件防蓝屏、反引力阱与最小止血**：`isolated_runner.py` 内置 Windows 原生 Win32 `Job Object` 内存/进程树硬隔离并固定 `OMP/OPENBLAS/MKL_NUM_THREADS=2`；取消 `tools/shared_probes/` 双份冗余拷贝统一收口单一只读 `inputs/instruments/`（同卷硬链接省磁盘）；允许 `upgrade_instrument_with_calibration` 对历史 `is_active = 0` 停用仪器直接升版重激活。
> 2. **刻意延后按需实现（工具与开放科研插件生态大重构留待 `v0.5.0`）**：
>    - `isolated_runner.py` 当前维持稳定可靠的 `python_eval` 隔离执行引擎；`cli_runner`（Lean 4 / C++ / Conda / Docker 多文件命令行适配器）与 `mcp_plugin`（外部社区科学 MCP 插件观测留痕运行时桥接）已在架构与数据模型中预留标准扩展槽，留待后续大版本演进。
