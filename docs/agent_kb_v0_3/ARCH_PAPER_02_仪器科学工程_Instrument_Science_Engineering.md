# GreatWall Agent 仪器科学工程架构与运行机制详述白皮书（Instrument Science Engineering）

> **适用版本**：GreatWall Agent `v0.5.0`  
> **文档定位（零前提可读原则）**：本文假设读者**没有任何过往对话上下文**，系统拆解 GreatWall Agent 的**仪器科学工程（Instrument Science Engineering，亦称“科研仪器科 / 工造司”）**。阅读本文后，你可以完整复述：为什么科研工具系统既绝不能被写死成单一学科的 Python 竞赛评分机、也绝不能因堆砌复杂官僚分类门禁而令复杂度爆炸；**Phase 0 极简开放科学工具生态（`phase0_ecosystem.json` + 外部标准科学 MCP / 随仓只读 `SymPy` 插件 + `agentskills.io` `SKILL.md` + `cli_runner` 通用命令行适配器）**如何以零新增数据库表实现即插即用与开放/封闭角色物理隔离；为什么必须将“科研工具用途”与“题面官方验收门槛（`BENCHMARK_GATE`）”彻底解耦；观测记录本、Win32 防蓝屏硬护栏与观测瞬间代码快照如何保障可复现性，以及仪器科如何克制聚焦跨波次复用的通用科研基建。  
> **阅读说明**：本文以 **`v0.5.0` 极简开放科研工具与插件完整设计规范**为主线撰写，并在第 8 章列出源码模块锚点与当前对齐清单。

---

## 目录

- [第 1 章：仪器科学工程的使命与跨学科开放难题](#第-1-章仪器科学工程的使命与跨学科开放难题)
- [第 2 章：Phase 0 极简开放科学工具生态与多形态执行适配器](#第-2-章phase-0-极简开放科学工具生态与多形态执行适配器)
- [第 3 章：《工具使用手册》强制交付、统一目录与分级健康自检](#第-3-章工具使用手册强制交付统一目录与分级健康自检)
- [第 4 章：不可变实验记录本（`observations`）、三档调用与观测瞬间快照](#第-4-章不可变实验记录本observations三档调用与观测瞬间快照)
- [第 5 章：纯粹科学边界、版本域隔离与 Stage B 诚实重评](#第-5-章纯粹科学边界版本域隔离与-stage-b-诚实重评)
- [第 6 章：仪器科职责边界与历史兼容的冻结快照直测引擎（`DISCRIMINATOR`）](#第-6-章仪器科职责边界与历史兼容的冻结快照直测引擎discriminator)
- [第 7 章：防洪报修队列、工具维护治理与自动熔断机制](#第-7-章防洪报修队列工具维护治理与自动熔断机制)
- [第 8 章：源码模块映射与 `v0.5.0` 代码对齐清单](#第-8-章源码模块映射与-v050-代码对齐清单)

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

## 第 2 章：Phase 0 极简开放科学工具生态与多形态执行适配器

在仪器科学的设计上，长城刻意拒绝“给工具再造一整套重型官僚审批流和繁杂分类门禁”的工程过度设计，而是采用钱学森《工程控制论》推崇的高性价比简洁方案：**以零新增 SQLite 表的 Phase 0 开放生态声明（`phase0_ecosystem.json`）承接一切外部标准 MCP、标准 `agentskills.io` 技能包与通用 `cli_runner`，同时保留轻量的 `instruments` 观测注册表与不可变实验记录本。**

```mermaid
flowchart TB
    subgraph P0["入口 A：Phase 0 极简开放科学工具生态（零新表 phase0_ecosystem.json）"]
        MCP["外部标准科学 MCP 服务器 (stdio / http)<br/>示例：随仓内置只读 SymPy 符号代数插件<br/>(sympy_calculus / solve / linear_algebra / simplify)"]
        SK["标准技能包 (agentskills.io SKILL.md)<br/>领域研究方法论与操作规程按需挂载"]
        GATE["Per-Session 网关与 DSH 桥接按角色白名单分发<br/>• 开放角色 (explorer / companion / works) 白名单即插即用<br/>• 封闭角色 (library_verifier / chronicler / external_surveyor) 物理剔除"]
        MCP & SK --> GATE
    end

    subgraph L1["入口 B：院内仪器注册表 (instruments) + 可插拔执行适配器"]
        A1["python_eval 适配器<br/>Python 验证器/数值仿真<br/>(isolated_runner.py + Win32 3GB/4GB 护栏)"]
        A2["cli_runner 适配器<br/>通用命令行与多文件工程<br/>(evaluators/cli_runner.py · Lean 4 / C++ / Rust / Conda)"]
        A3["toolkit_lib / mcp_plugin 兼容适配<br/>共享只读领域代码库与可观测外部插件"]
    end

    subgraph L2["核心解耦底线（克制不官僚）"]
        M4["工具用途与官方验收权威彻底解耦<br/>• 默认 RESEARCH_TOOL：自由引入、自由调用、永不卡论文<br/>• 显式 BENCHMARK_GATE：仅当 Parse 0 明确指定方为官方验收尺"]
    end

    subgraph L3["不可变实验记录本 (observations) × 四态隔离归因 × 跨代可比性"]
        O1["ArtifactRef 泛化输入<br/>单文件 / 工程目录 / JSON / 外部 ID"]
        O2["结构化输出 + 产物附件<br/>summary + metrics + output_artifacts + 可选 verdict"]
        O3["四态物理归因<br/>OK | CANDIDATE_ERROR | INSTRUMENT_ERROR | INFRA_ERROR"]
    end

    L1 --> L2 --> L3
```

### 2.1 Phase 0 极简开放生态：外部标准 MCP 与 `agentskills.io` `SKILL.md` 即插即用

先判断要解决的是发现工具、允许调用，还是固定实验凭据。看见名录或读到手册只说明工具可发现。声明文件按角色发放权限，默认开放对象为探索者与仪器科。伴随等角色还要看本次会话是否启用扩展。审稿官的两个阶段及终签、编年官、外藏采编员始终排除外部扩展，采编员的指定学术检索另有授权。会议分叉也关闭扩展。启动原生 CLI 时，用户个人插件不属于课题声明。

例如探索者用符号代数 MCP 化简一个式子，返回值可用于构思。若要把它作为可重放测量引用，需通过已登记的受控适配器固定输入、工具版本与输出，取得正式观测编号。自由问答和 probe 都不能冒充正式观测。没有廉价判定器时可提交可检查的推导，明确给出适用前提与尚缺的步骤。


在立项阶段（Phase 0），人类或 `gw_chief` 只需通过控制面原语 `control_plane/save_phase0_ecosystem` 维护一份轻量的 `phase0_ecosystem.json`（由 [`control_plane/phase0_ecosystem.py`](../../greatwall-v6up/core_python/mcp_server/control_plane/phase0_ecosystem.py) 与 [`control_plane/external_mcp_client.py`](../../greatwall-v6up/core_python/mcp_server/control_plane/external_mcp_client.py) 驱动），即可零改码把开放社区的科研工具接进长城：

1. **标准外部科学 MCP 服务器（`mcp_servers`）**：
   - 支持标准 `stdio` 与 `http` 两类 MCP 传输，启动子进程时严格过滤敏感宿主环境变量并校验路径安全；
   - **随仓参考样板（[`core_python/plugins/sympy_mcp_server.py`](../../greatwall-v6up/core_python/plugins/sympy_mcp_server.py) 与 [`SKILL.md`](../../greatwall-v6up/core_python/plugins/sympy_skill/sympy-symbolic-math/SKILL.md)）**：内置一套零外部复杂配置的只读符号数学 MCP 服务器与对应 `SKILL.md`，提供 `sympy_calculus`（求导/积分/极限/泰勒展开）、`sympy_solve`（代数/超越方程组求解）、`sympy_linear_algebra`（行列式/求逆/秩/特征值/RREF）与 `sympy_simplify`（化简/因式分解/配方法验证）四个工具，已通过 OpenCode ACP 真机 15/15 零错调用验证；
   - **角色级安全分发与封闭角色物理剔除**：网关（`session_mcp_gateway.py`）自动将已授权的外部 MCP 工具并入开放角色（`explorer`、`lineage_companion`、`works_engineer`）的 `tools/list` 并同时投影到 `get_library_overview` 抬头名录；而对负责独立学术裁决、全馆测绘与外部检索的三类封闭角色（`library_verifier`、`library_chronicler`、`external_surveyor`），`get_role_ecosystem_grants()` 强制返回 `blocked=True, allowed_mcp_tools=[]`，在网关层做物理剔除，绝不污染盲审中立性。
2. **标准技能包（`skill_packs` · 兼容 `agentskills.io` `SKILL.md`）**：
   - 支持直接挂入包含 `SKILL.md` 的开源社区科学技能目录（同时向 DSH `skillpack.js` 与无头 ACP 角色透传已授权技能摘要），无需为不同 Harness 重复造私有插件。

### 2.2 院内仪器执行适配器与权威解耦（保持兼容、拒绝官僚化）

对于需要纳入 `[Obs-###]` 不可变实验记录本与冻结代码快照的院内测试/验证脚本与命令行工具，系统继续提供精简稳定的执行适配器（对应表 `instruments` 保留原有 `tool_kind / adapter_type / source_origin / authority_level` 兼容字段，但不对其层层叠床架屋加行政门禁）：

| Adapter 类型 | 适用学科与典型场景 | 输入载体（`ArtifactRef`） | 输出与观测留痕 |
| :--- | :--- | :--- | :--- |
| **`python_eval`** | 数学建模、算法基准、Python 数值与符号验证器（100% 兼容既有脚本，内置 Win32 3GB/4GB 内存护栏） | Python 模块（`run(public_input)` 或自定义入口）、单文件或 JSON | 标准四态字典 + 指标字典 + 可选附件路径；支持 Stage A 持久化与 Stage B 重评 |
| **`cli_runner`** | **真实落地（`evaluators/cli_runner.py`）**：Lean 4 (`lake build`)、Coq、C++/Rust/Julia 求解器、OpenFOAM、RDKit/PyMOL CLI、独立 Conda/uv 虚拟环境 | **任意文件或完整工程目录路径** + 可选参数 JSON（绝不强把二进制或大目录转成 JSON 字符串） | 进程退出码 + 结构化结果摘要 + **任意产出文件/图表/证明日志目录**，支持受控环境变量白名单与超时/内存防蓝屏护栏 |
| **`mcp_plugin`** | 需写入 `[Obs-###]` 观测本的外部科学 MCP 插件（常规自由交互型外部 MCP 优先直接走 Phase 0 生态零摩擦接入） | 外部工具 JSON 参数或实体标识符（如 UniProt ID / SMILES / DOI） | 固化「调用入参 + 插件版本 + 返回摘要与下载产物路径」为可复现的 `[Obs-###]` 收据 |
| **`toolkit_lib`** | 跨树共享的可导入领域计算库与公共脚手架（统一收编原 `SKILL_LEDGER`） | 由探索者在工作树中直接 `import` 或命令行调用 | 以只读目录同步/挂载至工作树，带版本指针、API 手册与最小自检 |

**最核心的一条解耦底线（`authority_level`）**：
- **默认 `RESEARCH_TOOL`（覆盖 95% 以上工具与全部 Phase 0 社区插件）**：所有日常自造仪器、分析探针、公共代码库以及外部科学插件默认均属自由科研工具——**自由引入、自由调用，绝不会因为注册进库就变成卡死全院论文的行政红线**；
- **显式 `BENCHMARK_GATE`（默认无）**：唯有当人类首席科学家在 `Parse 0` 契约中显式指定“本题存在必须通过的官方验收标准工具”时，才授予该工具 `BENCHMARK_GATE` 权威。纯数学证明或开放机理课题允许 0 验收门禁顺畅开局，论文是否真正达成 `FULL_GOAL` 始终由颠倒双盲审红队结合 `question_goal_md` 原始目标与严格实证证据作实质裁决。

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

从 `v0.4.3` 起，`observations` 表不再只是“记录分数和 PASS/FAIL 的打分表”，而是全院的**不可变客观实验记录本**：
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

在 `v0.5.0` 的默认宏治理体系（双场无主席海报学术会 × 三席独立旁观算力制衡局）中，**仪器科（`works_engineer`）回归其纯粹的科研基础设施本职——建造与维护跨波次复用的通用实验环境、高性能分析工具、共享代码库与开放社区插件，修补环境故障与封堵评测漏洞**。会议不再向仪器科派发拖慢节奏的一次性单轮判别短单，避免打断仪器科的通用基建节奏；凡涉及假说与机制分歧，直接在后续波次的学派探索与对照实验中自然推进。

同时，底层内核仍向后兼容保留了冻结快照直测引擎（`works_discriminator_eval.py`），当人类总控或传统单主席模式显式派发 `DISCRIMINATOR` 对比任务时，仍遵循以下无污染机制：

```mermaid
flowchart LR
    CONF["兼容单主席公报或总控派发 DISCRIMINATOR<br/>(附 target_node_ids 与判别需求)"] --> TKT["写入 works_engineering_queue<br/>(ticket_type='DISCRIMINATOR', status='OPEN')"]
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

## 第 8 章：源码模块映射与 `v0.5.0` 代码对齐清单

### 8.1 仪器科学工程核心源码锚点

| 职责域 | 精确源码文件 | 核心入口 / 关键对象 |
| :--- | :--- | :--- |
| **Phase 0 极简开放生态与外部 MCP 客户端** | `core_python/mcp_server/control_plane/phase0_ecosystem.py`<br>`core_python/mcp_server/control_plane/external_mcp_client.py`<br>`core_python/plugins/sympy_mcp_server.py`<br>`core_python/plugins/sympy_skill/sympy-symbolic-math/SKILL.md` | `save_phase0_ecosystem`、`load_phase0_ecosystem`、`get_role_ecosystem_grants`（封闭角色物理剔除）、`render_ecosystem_catalog_lines`、`ExternalMcpClientManager`、随仓只读 `SymPy` MCP 样板 |
| **工具契约与多适配器执行引擎** | `core_python/evaluators/base_instrument.py`<br>`core_python/evaluators/isolated_runner.py`<br>`core_python/evaluators/cli_runner.py`<br>`core_python/evaluators/win32_job_guard.py`<br>`core_python/evaluators/calibration_runner.py` | 协议校验、四态归因、四元复合缓存、通用多文件 `cli_runner`、Windows Win32 `Job Object` 3GB/4GB 内存护栏与零孤儿清树、冻结代码快照与健康自检运行器 |
| **工单提交与科学边界拦截** | `core_python/mcp_server/control_plane/lifecycle_ops.py` | `submit_works_ticket`、`_NON_SCIENTIFIC_TICKET_RE`、防洪流控 |
| **仪器注册、自检升版与结案** | `core_python/mcp_server/tools_works.py`<br>`core_python/mcp_server/works_revalidation.py` | `get_works_engineering_queue`、`register_question_instrument`、`upgrade_instrument_with_calibration`、`recompute_stage_b_only`、`resolve_works_ticket` |
| **判别器冻结快照直测引擎** | `core_python/mcp_server/works_discriminator_eval.py` | 对 `target_node_ids` 冻结快照隔离对拍并生成结构化对比报告 |
| **工具契约与角色宪章** | `core_python/mcp_server/tool_specs_governance.py`<br>`core_python/agents/works_engineer.md` | 5 个仪器科窄工具 Schema 与科研软件工程师（RSE）宪章 |

### 8.2 现行代码基线与 `v0.5.0` 对齐清单

> [!NOTE]
> **现行 `v0.5.0` 完整对齐状态**：
> 1. **Phase 0 极简开放生态全面落地**：零新增 SQLite 表，通过 `phase0_ecosystem.json` + `ExternalMcpClientManager` + `session_mcp_gateway.py` 实现标准外部科学 MCP 与 `agentskills.io` `SKILL.md` 即插即用，随仓提供只读 `SymPy` 符号代数 MCP 插件并在 0 判定器纯理论题（Motzkin 多项式）跨宿主实测中由 OpenCode 探索者达成 **21/21 连续零错调用**，同时在网关层对 `library_verifier`（Stage 1 & Stage 2）、`library_chronicler` 与 `external_surveyor` 实施物理剔除验真；
> 2. **通用多文件命令行适配器真实落地**：`core_python/evaluators/cli_runner.py` 正式上线，与 `isolated_runner.py` 共同受 Windows Win32 `Job Object`（默认 3GB/4GB 内存护栏 + 退出 `TerminateJobObject` 清树）保护；
> 3. **兼容与克制底线保持完好**：`instruments` 表原有兼容列、权威解耦（仅 `Parse 0` 显式指定为 `BENCHMARK_GATE`）、四态防错归因、停用历史仪器升版重激活与 Stage B 诚实重评全部无损保留，拒绝任何无谓的官僚分类门禁膨胀。
