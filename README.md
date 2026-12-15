# GreatWall Agent（长城）

[English](./README_EN.md) | **简体中文**

> **面向长周期、多学派并发自主科学发现的开源多智能体实验基座**  
> **当前版本**：`v0.5.0-alpha.4`（宿主无关 Python 单写者内核 · 8 类物理隔离标准角色 × 42 个内核窄 MCP 工具 · 双模运行底座：DSH Cordis 插件 × 零 DSH 依赖纯 Python 无头编排守护进程 `core_python/daemon/`、Per-Session 动态 HTTP/SSE MCP 网关与按厂商分家的四家防腐原生协议驱动栈 `core_python/runtime/adapters/` · Phase 0 极简开放科学工具生态与内置 SymPy MCP · 全仓二分重铸高品味提示词与 27+3 夜科学题库 · 颠倒双盲审 · 双场无主席海报学术会 × 双纪要 × 三席独立旁观算力制衡局 · 类 GitHub 节点微仓库；持续演进的开放实验基座，非开箱即用的生产工具）<br>
> **开源协议**：[Apache License 2.0](./LICENSE) + [DCO 1.1](./CONTRIBUTING.md#三许可证与-dcodeveloper-certificate-of-origin签署要求) ｜ **运行底座**：独立纯 Python 无头守护进程（`core_python/daemon/` 驱动 Antigravity G3 / OpenCode V2 / Codex / Claude）或 [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) `>= 0.2.2-rc.3` × Python `3.11+` × [MCP](https://modelcontextprotocol.io) / [ACP](https://agentclientprotocol.com)

---

> ⚠️ **坦诚的前置说明**  
> GreatWall Agent 仍处于持续长程实战与快速演进阶段。历经多轮真实压测与净室重构，当前 `v0.5.0-alpha.4` 已具备宿主无关的单写者状态内核、零 DSH 依赖的纯 Python 无头编排守护进程（`core_python/daemon/` + `LocalControlApiServer` + `gw mcp-chief` 标准 stdio MCP 入口）、Per-Session 动态 HTTP/SSE MCP 网关与按厂商物理分家的四家防腐原生协议驱动栈（统一 7 方法契约 `HarnessSessionDriver` × 唯一视图真相源 `RoleViewSpec` × 唯一 420s 流式静止看门狗）、Phase 0 开放科学工具生态（支持标准外部 stdio/HTTP AI4Science MCP 自动落库 `FACT_LOG` 认知边，内置只读 `SymPy` MCP 样板）、全仓 4 层提示词「朴素科研品味 × 物理环境工具」物理二分重铸、双场无主席海报研讨与三席算力制衡、无损热迁移与跨层自动化回归护航（全仓单文件 `< 900` 行红线、**Python 109 项 + Node 95 项全套回归**、`gw doctor` 自检），并已完成 **脱离 DSH 的御三家（Antigravity G3 × OpenCode V2 × Codex）中杯闭环实证与 R1 11.5 小时四模型跨平台通宵实验**（完整结构展示与问题复盘见 [`v0.5.0` R1 多模型跨平台实验报告（PDF）](./docs/reports/v0.5.0_r1/GreatWall_v050_R1_Empirical_Report.pdf)）。  
> 同时我们保持清醒克制：跨平台实机全链路认证严格按两档诚实标定——**Tier-1（已真机跨宿主深水全链路认证）**为 **DeepSeek Harness (`DSH`)**、**Antigravity G3 (`agy 1.5.30` 官方 `agy acp` + 官方 6 钩子)**、**OpenCode V2 (`opencode 2.5.1` 专属 `opencode serve` REST/SSE + 跨进程原生 Fork)** 与 **Codex (`codex-cli 0.177.4` 全院单常驻 `codex app-server` + OS 级只读沙箱/AST 纯读校验 + 跨重启原生 `thread/fork` 与归档线程自愈)**；**Tier-2（协议落地与 M-18 显式 `ANTHROPIC_API_KEY` 防封强阻断就绪，待持有效 API Key 协作者实机长跑认证）**为 **Claude (`adapters/claude/`)**。整套多智能体科研制度在等算力预算下相对单智能体基线的净收益仍需更多跨学科长程对照实验；隔离执行目前仍属面向个人开源控制台的轻沙箱与 OS 级只读隔离；而无客观标量分数的开放科学探索本身，依然存在尚未解决的梯度缺失难题。  
> 我们以 **Apache 2.0 + DCO** 完全开源，希望把前沿自主科研方向的核心思路整合成一座透明、稳健、可拆改的开放实验基座。

---

## 一、为什么做 GreatWall Agent？

近两年，OpenAI（大规模多智能体协作攻关圈双覆盖猜想与流体方程难题）、Google DeepMind（自动定理证明 *Cogentic* 与量子算法发现 *Quantum Swarm*）以及 *The Station* 等前沿工作，已经展现出长周期多智能体自主科学发现的巨大潜力。但这类系统大多闭源，而直接把大模型或通用多智能体框架投入持续十余小时的数学证明、算法构造或开放机理探索，很快就会撞上五堵结构性高墙：

1. **长上下文退化与局部吸引子内卷**：单会话拉长到数十万 Token 后，模型不仅推理变钝，还会被早期局部直觉与边角修补牢牢锚定，用流畅的学术辞令自我合理化并停止实质探索。
2. **高并发下的群体多样性坍塌（Diversity Collapse）**：多个分支若在初期共享未审定草稿，或在研讨会上按先后顺序可见发言，先发言者的观点会迅速引发锚定级联与盲从，把并发算力坍缩为昂贵的同质重复。
3. **路灯效应、馆藏灌水与过度声称**：模型天然偏向挑选“容易写代码、容易出表格”的边角副题，或把有限特例下的观测夸大为普遍定理；若常规推进与真正改变研究格局的突破混杂入馆，公共知识库很快就会被水文淹没。
4. **工具生态封闭与工程摩擦反噬科学思考**：把评测环境焊死成单一学科的 Python 打分机，或把平台报错冤枉成科学失败、在死板门禁与大目录拷贝上空耗算力，会让系统寸步难行、更无法拓展到纯理论证明或开放社区科学工具。
5. **宏观难以收敛与人类注意力过载**：缺乏客观停滞与开放题收敛机制、缺少低噪音的人机治理界面，很快会把人类首席科学家（PI）拖成疲惫的人工调度员。

**GreatWall Agent 的思路很朴素**：不把大模型当成全知全能的神，而是定位为**服务一线科研探索者的学术共同体**——把并发隔离、状态持久化、防篡改与轻索引下沉为确定性程序，将角色提示词彻底解放为任务无关的高品味科学宪章，通过**四大正交核心工程**同等支撑纯数学定理证明、形式化验证（Lean 4）、复杂系统建模与跨学科开放发现。

---

## 二、系统全景与四大核心工程（`v0.5.0`）

![GreatWall Agent 系统架构全景图](./docs/assets/greatwall_architecture.svg)

```mermaid
flowchart LR
    H["人类首席科学家 (PI)"] <-->|"对话式立项 / 低噪音巡检 / 收敛拍板"| SA["人机协同入口\n常驻只读总控 gw_chief（全景审码 · 当面直执）\n+ DSH 只读指挥舱 / 无头 ACP 多 Harness 运行底座"]
    SA -.->|"立项 / 调槽 / 总预备队点穴 / 批公报"| CORE
    subgraph CORE["宿主无关后台并行科研共同体（8 类物理隔离角色 × 42 内核窄工具 · Phase 0 开放科学 MCP/Skill/CLI）"]
        direction LR
        M1["1. 多学派演化树与微仓库\n空白桌面 × 伴随自主 Push/Clone × Git 路线 B+\n0% 深潜 → 37% 11维反思(.greatwall_trace) → 62% 双拍夜科学 → 85% 双拍传灯\n退修任务纯叶子短槽隔离 · 跨宿主/跨模型异构协作"] --> M2["2. 颠倒双盲审与纯净三书架\nStage 1 零沙箱价值横评 → Stage 2 真双盲红队验真\nCORE L3 / Tree-Verified / REVISE / L2+打捞\n轻索引 + 双路径多篇专题综述"]
        M2 --> M3["3. 双场无主席海报研讨 × 三席算力制衡\n封存一线只读 Fork + 2 位异构客座学者\n场1(R1海报→R2微批次逛摊→R3结账) → 双纪要(备忘录/轻导引) → 场2\n2 位独立算力顾问 + 1 位终裁官落槌 · 结账手记本地投影反哺"]
        M3 -.->|"调槽 · 可逆休耕 · 开新树(2波保护) · 跨树合体 · 三池清淤"| M1
    end
```

整座系统收口为 **四大正交核心工程**，覆盖 **8 类职责与权限物理隔离的标准角色 × 42 个内核窄 MCP 工具**：

| 四大核心工程 | 核心使命 | `v0.5.0` 关键运转机制 |
| :--- | :--- | :--- |
| **1. 设施工程**<br>（双模运行底座与独立守护进程） | **确定性单写者内核 + 独立 Python 无头守护进程 + 四家原生协议驱动栈** | 宿主无关 Python 快慢双池单写者 SQLite WAL 内核（34 纯净业务表 + 2 只读视图 + 5 防篡改触发器）提供**双模同库运行**：① DSH Cordis 薄插件（`runtime_port.js` × `stdio JSON-RPC` × `realpathSync` 沙箱与右侧指挥舱）；② **零 DSH 依赖纯 Python 无头编排守护进程（`core_python/daemon/`）**（含 `GreatWallDaemon`、127.0.0.1 Bearer Token 轻量控制面、Outbox 双泳道、Win32 Job Object + PID 三元组零误杀收割、4GB 内存护栏、三家 429/403 冷却器）+ **Per-Session 动态 HTTP/SSE MCP 网关**（`chunked` 支持、绑定字段剥离、`static_holiday_declaration` 双锁与 `turn_signals` 验收）+ **7 方法统一原生四家驱动栈**（Antigravity G3 官方 6 钩子、OpenCode V2 专属 `serve`、Codex 全院单常驻 `app-server` 零 387MB 膨胀、Claude 强制 `ANTHROPIC_API_KEY` 防封校验）。配套三通道槽位与常驻只读总控 `gw_chief`。 |
| **2. 仪器科学工程**<br>（极简开放科研工具生态） | **Phase 0 开放科学插件一键挂入 + 客观实验记录本** | 拒绝复杂官僚分类门禁与新库表，采用轻量 `phase0_ecosystem.json` 在立项阶段统一登记外部标准科学 **MCP 服务器**（随仓内置只读 `SymPy` 符号代数插件 `core_python/plugins/sympy_mcp_server.py` 作为样板）、标准 **`agentskills.io` `SKILL.md` 技能卡** 与通用命令行适配器 **`cli_runner`**（承接 Lean 4、C++/Rust/Julia、仿真器与虚拟环境）；开放角色按白名单即插即用，封闭审稿/测绘角色物理剔除；保留权威解耦（纯理论题支持 0 判定器开局）、“判不了绝不判负”四态隔离、Win32 3GB/4GB 防蓝屏护栏与 `[Obs-###]` 不可变观测记录本。 |
| **3. 后勤与谱系工程**<br>（并发探索与微仓库） | **只追加学派演化树 × 类 GitHub 节点微仓库** | 学派树（DAG）与并发配额彻底解耦（支持 `slot_quota=0` 可逆休耕）；每代节点抽象为带 `about / topics / README / packages` 的类 GitHub 微仓库，全院统一轻索引 View + 本地可写 Clone；所有新节点从洁净空白工作台起步，由伴随导师按需 `Clone` 祖先代码并精读懒投影至工作台的前辈会议结账手记（`.greatwall_donors/_wave_<W>_checkout_notes.md`）与完整研究轨迹（`.greatwall_trace/{INDEX.md, trace.md}`），交班时自主 `Push` 快照；遵循 **`0% 独立深潜 → 37% 11 维外部专家双镜头反思 → 62% 双拍夜科学动态热挂载 → 85% 双拍清醒交班与零凑数前沿`**；审稿退修任务限定为纯叶子短槽隔离。 |
| **4. 图书馆与评审工程**<br>（馆藏、双盲审与宏观研讨） | **轻索引多专题综述 × 颠倒双盲审 × 双场无主席海报会与三席算力制衡** | 物理分权协作：`external_surveyor`（全院唯一联网、单卡单源采编经典外藏 `[R###]`）、`library_chronicler`（断网按需与会后双路径撰写多篇独立专题综述 `SURVEY-###`、双场中间同会话两步接力产出《第一场详尽备忘录》与《第二场轻导引》，以及 Stage 3 冻结五件套）、`library_verifier`（**颠倒双盲审**：Stage 1 零沙箱 Assume-True 价值横评过滤水文 → Stage 2 全新空白双区沙箱隐去身份与初评分、物理剔除外部科学插件、对照脱敏已发表馆藏与工具手册做对抗红队验真，极简三出口收口为通过 `CORE L3 / Tree-Verified`、修 `FIX`、捞 `SALVAGE`）、以及**双场无主席海报学术会 × 三席独立旁观算力制衡局**（封存一线只读 `Fork` 本体携手 2 位首轮异步客座学者完成两场 R1 海报 → R2 微批次逛摊 → R3 结账手记；散会后由 2 位独立算力顾问背靠背出谋、第 3 位终裁官落槌 10 类正交动作，凡涉及子题收敛一律强制挂起待人类拍板）。 |

---

## 三、核心文档导航

| 文档 | 内容定位 |
| :--- | :--- |
| **[`ARCHITECTURE.md`](./ARCHITECTURE.md)** | **`v0.5.0` 系统架构白皮书（推荐首读）**：设计哲学与开源初心、双模与多 Harness 协议边界、角色物理分权与四大核心工程自然语言深度拆解 |
| **[`ROADMAP.md`](./ROADMAP.md)** | **问题清账本与开放研究议题（`v0.5.0`）**：`v0.1 → v0.5.0` 完整演进清账、P0–P3 优先级、独立 Python Daemon、多宿主真机认证、容器强隔离与等预算对照实验规划 |
| **[`docs/agent_kb_v0_3/`](./docs/agent_kb_v0_3/README.md)** | **四大子系统零前提权威白皮书与精确 SQLite DDL**：完整状态机、数据表结构、热迁移契约与 42 工具规范 |
| **[`greatwall-v6up/MODULE_MAP.md`](./greatwall-v6up/MODULE_MAP.md)** | **`v0.5.0` 一页源码模块地图**：代码目录边界、单文件 `< 900` 行红线与全栈一键验收命令 |
| **[`docs/dsh_development_handbook.md`](./docs/dsh_development_handbook.md)** | **DSH 插件开发手册**：Cordis Bundle、Preset、Schema、会话托管与 Windows 排坑规范 |
| **[`docs/paper_study/README.md`](./docs/paper_study/README.md)** | **前沿文献深度研读库**：影响本项目设计的 37+ 篇自主科研论文与工程报告中文研读笔记 |
| **[`docs/archive/README.md`](./docs/archive/README.md)** | **历史演进与设计归档总馆**：开源后发布时间线与早期手稿/审计归档 |
| **[`REFERENCES.md`](./REFERENCES.md)** & **[`CONTRIBUTING.md`](./CONTRIBUTING.md)** | 完整学术与工程溯源索引、开源协作指南（Apache 2.0 + DCO 1.1） |

---

## 四、快速上手与本地验证

### 1. 环境依赖
- **DeepSeek Harness (DSH)**：`>= 0.2.2-rc.3 < 0.3.0-0`（推荐 `0.2.2-rc.5`）
- **Node.js**：`>= 22.19.0` 或 `>= 24.0.0`
- **Python**：`>= 3.11`（控制面内核仅依赖 Python 标准库；具体科研课题按需安装 `numpy` / `scipy` / `sympy` / `lean` 等）

### 2. 克隆并挂载至 DSH Profile

```bash
git clone https://github.com/Qingzhu093/greatwall-agent.git
```

在 `~/.dsh/profiles/desktop/package.json`（或对应 Web / CLI Profile）中以本地软链挂载 `greatwall-v6up/dsh_plugin` 并加入 `dsh.profile.bundles`：

```json
{
  "dependencies": {
    "dsh-greatwall-v6up": "link:/path/to/greatwall-agent/greatwall-v6up/dsh_plugin"
  },
  "dsh": {
    "profile": {
      "bundles": ["...其他 bundles...", "dsh-greatwall-v6up"]
    }
  }
}
```

挂载完成后，在 DSH 中选择 **`长城 · 科研总控 (gw-chief)`** Preset 进行对话式协同立项（或通过薄入口 `greatwall_orchestrate` 执行无头自动化调度），打开右侧科研指挥舱即可开始长程自主探索。

### 3. 本地一键全栈验证与多 Harness 体检

第一次运行建议把研究工作区和 GREATWALL_DATA_DIR 放在平台源码仓库之外。公开输入目录只放准备向研究员和审稿人公开的材料。会话引用、运行日志和私人配置应单独存放。网关按角色筛选工具，原生宿主仍有各自的文件访问规则。直接运行个人 CLI 与经长城建会的环境可能不同。

立项后可在下方 start 命令末尾加 `--pool "opencode:opencode-go/deepseek-v4.1-flash#max,codex:gpt-6-luna#low,opencode:stepfun-air/step-5#high,antigravity:gemini-4-neon-low"`。示例依赖本机可用的提供方和模型。OpenCode 的井号后缀是 variant，Codex 的后缀是独立推理档位，Antigravity 使用完整模型标识。候选池供调度抽取，不保证四席同时出现。做同题对照时需逐席固定候选并核对实际回执。

[实验报告索引](./docs/reports/README.md)收录 [`v0.5.0` R1 多模型跨平台实验报告（PDF）](./docs/reports/v0.5.0_r1/GreatWall_v050_R1_Empirical_Report.pdf)与 `v0.4.4` 历史报告；[专项测试方法](./docs/reports/cross_harness_notes/cups_method.md)说明如何核对会话、数据库与产物；[小杯与中杯记录](./docs/reports/cross_harness_notes/cups1213.md)给出前期交接与盲审实例。


```powershell
# 1. Python 核心与全量回归（含开放生态、ACP 多 Harness 去污与网关、双场海报会、颠倒双盲审、900 行红线与旧库无损热迁移）
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m unittest discover -s tests -p 'test_*.py'"

# 2. 多 Harness 官方合规登录态与实时线上可用模型体检（0 Token 元数据查询，零抽提 Token）
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m core_python.daemon.cli auth status --models"

# （如需登录/重登，前台直通原厂官方交互登录，完成后自动复验）
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m core_python.daemon.cli auth login antigravity"

# 3. 脱离 DSH 初始化并启动独立纯 Python 无头编排守护进程（支持 status / pause / resume / stop / approve / reject / takeover / handback / pin-note / inject-agenda / early-handoff / human-stop / advance-epoch）
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m core_python.daemon.cli init --workspace /path/to/research_ws --contract /path/to/parse0_contract.json"
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m core_python.daemon.cli start --workspace /path/to/research_ws"

# （可选）在任意支持标准 stdio MCP 的 IDE/CLI 中挂载常驻只读总控 gw_chief
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m core_python.daemon.cli mcp-chief --workspace /path/to/research_ws"

# 4. DSH 跨层契约构建、前端打包、全量 Node 单测与 Doctor 健康体检
pwsh -NoProfile -Command "Set-Location greatwall-v6up/dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```

---

## 五、仓库目录结构

```text
greatwall-agent/
├── README.md                       # 中文总览（本文档 · v0.5.0）
├── README_EN.md                    # English Overview (v0.5.0)
├── ARCHITECTURE.md                 # v0.5.0 系统架构白皮书（设计哲学 + 双模多 Harness + 四大核心工程深度拆解）
├── ROADMAP.md                      # 问题清账本与中长期开放研究路线图
├── REFERENCES.md                   # 学术论文、工程报告与开源生态完整溯源
├── CONTRIBUTING.md                 # 贡献指南与 DCO 1.1 签署规约
├── LICENSE & NOTICE                # Apache License 2.0 协议正文与第三方归属声明
├── greatwall-v6up/                 # v0.5.0 核心可运行源码（全仓单文件严格 < 900 行）
│   ├── MODULE_MAP.md               # 源码模块边界、工程红线与验收命令
│   ├── core_python/                # 宿主无关 Python 单写者内核（34 纯净表 + 2 视图、Per-Session 动态 MCP 网关、四家原生驱动运行时、Phase 0 开放生态与内置 SymPy 插件、8 类标准角色 × 42 窄工具）
│   ├── dsh_plugin/                 # DSH Cordis 插件（8 套 Preset、runtime_port.js、sessions/、host/、orchestrator/、client_src/）
│   └── tests/                      # Python 架构契约、净室热迁移、开放生态与 ACP 可移植性全量回归套件
└── docs/
    ├── agent_kb_v0_3/              # 四大子系统权威白皮书与精确 SQLite DDL（已全量同步至 v0.5.0）
    ├── dsh_development_handbook.md # DSH 插件开发手册
    ├── paper_study/                # 37+ 篇自主科研前沿文献中文深度研读库
    ├── reports/                    # 正式实验报告与实证档案（v0.5.0 R1 / v0.4.4 R1 PDF+TeX+插图、跨宿主专项笔记）
    ├── assets/                     # 系统架构图资产
    └── archive/                    # 历史演进与设计归档（开源后时间线 + 早期手稿与历轮审计）
```

---

## 六、参与贡献与开源协议

欢迎任何形式的 Issue、Discussion 与 PR——无论是跨领域真机长程实测、Docker / WSL2 容器级强隔离沙箱、Lean 4 / 领域 MCP 科研插件、指挥舱 UI 美学打磨，还是关于自主科研多智能体机制的等预算受控消融研究。提交前请阅读 [`CONTRIBUTING.md`](./CONTRIBUTING.md) 并使用 `git commit -s` 完成 DCO 签署。

本项目基于 **[Apache License 2.0](./LICENSE)** 开源，第三方引用与归属声明见 **[`NOTICE`](./NOTICE)**。
