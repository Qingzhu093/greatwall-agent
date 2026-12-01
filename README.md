# GreatWall Agent（长城）

[English](./README_EN.md) | **简体中文**

> **面向长周期、多学派并发自主科学发现的开源多智能体实验基座**  
> **当前版本**：`v0.4.0`（净室全栈升级定稿：8 角色 × 46 内核窄工具、JSON 严进 × Markdown 雅出、类 GitHub 节点微仓库、纯净三书架与四出口盲审、NGT 背靠背研讨会与通用科学共同体提示词体系；已完成全栈 CLI 排雷与第六轮 54 节点真实数据回放验证，非开箱即用的生产工具）  
> **开源协议**：[Apache License 2.0](./LICENSE) + [DCO 1.1](./CONTRIBUTING.md#三许可证与-dcodeveloper-certificate-of-origin签署要求) ｜ **运行底座**：[DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) `>= 0.2.2-rc.5` × Python `3.11+` × [MCP](https://modelcontextprotocol.io)

---

> ⚠️ **坦诚的前置说明**  
> GreatWall Agent 处于持续实测与迭代阶段。`v0.4.0` 是结合前六轮真实长程桌面测试暴露出的 14 项底层硬伤（`B-01 ~ B-14`）与 20 项中层实测缺陷（`M-01 ~ M-20`）开展的一次**零妥协净室升级**，已通过全栈自动化回归与真实 54 节点回放验证（Python 核心套件 **50+** 项全绿、Node 全栈 **64/64** 含零费用端到端沙盘、`doctor` **8/8**、8 大机制 CLI 探针 **5/5**、第六轮 54 节点独立迁移副本全栈 **6/6**）。  
> 同时我们保持客观克制：整套多智能体科研制度在等预算受控基线下相对单智能体裸跑的净收益，仍需更多跨学科课题的真机对照实验验证；本地直跑沙箱目前仍属应用层软防线（尚未接入 Docker / WSL2 容器级内核隔离）。  
> 我们以 **Apache 2.0 + DCO** 完全开源，希望把前沿自主科研与长程多智能体方向的关键制度与工程机制整合成一座透明、稳健、可拆改的开放实验基座。

---

## 一、为什么做 GreatWall Agent？

把大语言模型直接投入持续十余小时、多路线并发的纯数学证明、算法构造或开放科学探索中，单智能体或朴素蜂群框架很快会撞上五堵结构性高墙：

1. **长上下文退化与局部吸引子内卷**：上下文膨胀至数十万 Token 后，模型不仅推理变钝，还会被早期局部报错与微调轨迹牢牢锚定，反复在低价值局部极值里打转。
2. **高并发下的多样性坍塌（Diversity Collapse）**：多条探索分支若过早共享未经核验的草稿或主观综述，或在研讨会里抢先发言锚定他人，并发算力会迅速坍缩为昂贵的同质重复。
3. **路灯效应（Streetlight Effect）、馆藏灌水与过度声称**：模型天然偏向容易写代码、容易出图表的边角修补，或将有限计算下的未命中夸大为普遍不可能定理；若常规推进与突破性成果混杂入馆，中央知识库很快会被噪音淹没。
4. **工程摩擦反噬科学思考**：旧版长篇八股交班、千余文件目录反复拷贝超时、把评测脚本文书故障算到探索者头上、把 JSON 大对象整坨灌进模型上下文，会把探索者拖成“填表打包苦力”。
5. **人类注意力过载**：人类研究者同时最多有效跟进 3–5 个焦点；把十几个后台会话与长篇账本直接摊在界面上，很快会把 PI 拖成疲惫的人工调度员。

**GreatWall Agent `v0.4.0` 的回答很纯粹**：遵循 **DeepSeek Super-agent**、**The Bitter Lesson** 与 **`The Station` / `Cogentic` / `OpenAI CDC`** 的共同精神——**把校验、隔离、保洁、快照与状态机彻底下沉进确定性 Python/SQLite 代码内核；将 8 份角色提示词完全解放出来，用任务无关的高品味学术宪章塑造独立学者人格、科学品味与批判性交锋**，同等优雅地驾驭纯数学定理证明、形式化验证、复杂系统建模与无标量分数的开放机理发现。

---

## 二、系统全景与四大核心工程（`v0.4.0`）

![GreatWall Agent 系统架构全景图](./docs/assets/greatwall_architecture.svg)

整座系统采用 **「JSON 严进（SQLite 事实源）× Python 确定性渲染 Markdown 给模型雅出」** 的读写分离设计，由后台并发科研引擎与常驻总控 **`gw_chief`** + 右侧指挥舱协同运转：

```mermaid
flowchart LR
    H["人类首席科学家 (PI)"] <-->|"自然语言指挥 / 只读指挥舱巡检"| SA["人机协同入口\n常驻总控 gw_chief (只读审码 · 当面直执)\n+ 生态地图 & 节点微仓库只读面板"]
    SA -.->|"立项 / 调树 / 点穴 / 批公报 / 45%直连"| CORE
    subgraph CORE["后台并行科研共同体 (8 角色 × 46 内核窄工具)"]
        direction LR
        M1["1. 谱系微仓库与有界接力\n0%单题聚焦 -> 37%双镜头元反思\n-> 62%夜科学 -> 85% HANDOFF_SEAL\n.parent_archive 硬链接保洁 (<1s)"] --> M2["2. 四出口双盲评审与纯净三书架\n10MB自愈胶囊包 -> 双区空白沙箱\nCORE L3 / VERIFIED_IN_TREE / REVISE / L2\n外JSON元数据壳 + 内纯净 overview_md"]
        M2 --> M3["3. NGT 脉冲研讨会与《公报》\n递归CTE祖先去重 -> 置顶<6KB三卡\nR1背靠背盲发 -> R2盲点交锋 -> 追辩\n休耕让槽 / 跨树合体 / 组合或饱和收敛"]
        M3 -.->|"可逆休耕 · 开拓新树 · 跨树合体 · 解锁下题"| M1
    end
```

全院严格划分为 **四大正交工程 × 8 个物理最小权限隔离角色 × 46 个内核窄工具**：

| 四大子系统 | 一句话定位 | `v0.4.0` 核心机制 |
| :--- | :--- | :--- |
| **1. 设施工程**<br>（运行底座与人机总控） | **确定性并发底座 + 低噪音主任级总控** | **向内托底**：Node 薄插件 + Python 快慢双池单写者 SQLite 净室底座（33 业务表 + 2 FTS5 + 2 视图 + 4 防篡改硬触发器 + 1 纪元触发器），事务后 Outbox（含真实派发 `REFRESH_ARCHIVE_MAP`）、`host.lock`、`epoch_id` 与双向 `realpathSync` 沙箱守卫。<br>**向外接人**：常驻总控 **`gw_chief`** 拥有全景只读审码（含外置胶囊/快照）与六大当面直执权，配合树感知置顶锚点卡、`Executive Diff` 审批卡与 `AUTOPILOT` 档位硬契约，严格保护人类注意力。 |
| **2. 仪器科学工程**<br>（评测与可观测性） | **纯粹科学边界的隔离测量部门** | 极薄通用容器支持 `VERDICT / PROBE / ENV` 与 `probe / official / heavy` 三档同码调用（纯理论题允许 0 判定器开局）；强制交付《仪器使用手册》（`purpose_one_liner` + `usage_manual_md`）；观测瞬间冻结代码快照（`frozen_code_snapshot_path`）；判别器对冻结快照直测零谱系污染；**`v0.4` 新增纯粹科学边界门禁（硬拒非科学文书伪工单）与运行期主仪器稳定性契约**。 |
| **3. 后勤与谱系工程**<br>（探索节律与微仓库） | **类 GitHub 节点微仓库 × 弹性并发学派树** | 学派谱系树 DAG 与动态并发槽位 `slot_quota` 彻底解耦（无债守恒 $\sum k_i \le M$ + 可逆休耕 `slot_quota=0`）；探索者与伴随导师按 **`0%(<3.5KB 单题聚焦) → 37%(Station 原版 9 维外部专家双镜头) → 62%(夜科学) → 85%(HANDOFF_SEAL)`** 推进（独立退修短槽豁免水位强推，修完即交班重投）；废除 8000 字八股看板与 A/B 栏，改用 `save_spawn_guidance(<=600字)` + 节点微仓库（`about_md / topics / readme_md / headline_summary / packages`）+ **`pull_lineage`（`tree <4KB / readme / filter / checkout`）**；`.parent_archive/` 同卷硬链接保洁 + 温和退场四前缀防木乃伊。 |
| **4. 图书馆与评审工程**<br>（纯净三书架、盲审与研讨） | **决策改变级典藏 × 四出口盲审 × NGT 研讨会** | 物理分权 **4 角色**：`external_surveyor`（唯一联网 + `query_academic_sources` 学术引擎，单卡单源）、`library_verifier`（双区空白沙箱四出口：`CORE L3`、`VERIFIED_IN_TREE` 回写本树徽章、`REVISE` 独立短槽含自动 `REVISION_TASK.md` 与 `INCREMENTAL_DIFF.md`、`L2` 避坑雷达 + 沉船打捞）、`library_chronicler`（维护单正文客观《馆藏生态地图》`publish_archive_map`、按需专题综述与 Stage 3 终稿，支持 `PAUSED_SATURATED` 合法直通结项）、`conference_chair`（递归 CTE 祖先去重 + 置顶 `<6KB` 三卡首屏 + **R1 NGT 背靠背盲发** + 通用科学共同体交锋 + 三段式《研讨会公报》）；`get_library_overview` 返回纯净 Markdown 阅读视图（完整保留题面原文与生态地图）。 |

---

## 三、核心文档导航

| 文档 | 内容定位 |
| :--- | :--- |
| **[`ARCHITECTURE.md`](./ARCHITECTURE.md)** | **`v0.4.0` 系统架构总说明（推荐首读）**：通用科学共同体哲学、JSON 严进 × Markdown 雅出、8 角色 × 46 窄工具全貌、四大子系统深度拆解与坦诚局限 |
| **[`docs/agent_kb_v0_3/`](./docs/agent_kb_v0_3/README.md)** | **四大子系统独立架构白皮书与精确 SQLite DDL（已全量升级至 `v0.4.0`）**：零前提自然语言详述每个子系统的状态机、表结构、迁移契约与边界红线 |
| **[`greatwall-v6up/MODULE_MAP.md`](./greatwall-v6up/MODULE_MAP.md)** | **`v0.4.0` 源码模块单源地图**：目录边界、单文件 `< 900` 行红线与全栈一键验收命令 |
| **[`ROADMAP.md`](./ROADMAP.md)** | **演进路线图与问题清账本**：`v0.3.x → v0.4.0` 净室清账记录，以及真机对照实验、容器强隔离与异构模型群规划 |
| **[`docs/dsh_development_handbook.md`](./docs/dsh_development_handbook.md)** | **DSH `0.2.2-rc.5` 插件开发手册**：Cordis Bundle、Preset、RC5 Schema、会话托管与 Windows 排坑规范 |
| **[`docs/paper_study/README.md`](./docs/paper_study/README.md)** | **前沿文献研读库**：影响本项目设计的 37+ 篇论文与工程报告中文研读笔记 |
| **[`docs/archive/README.md`](./docs/archive/README.md)** | **历史演进与设计归档总馆**：开源后时间线与未开源历史演进对照归档 |
| **[`REFERENCES.md`](./REFERENCES.md)** & **[`CONTRIBUTING.md`](./CONTRIBUTING.md)** | 完整学术与工程溯源索引、开源协作指南（Apache 2.0 + DCO 1.1） |

---

## 四、快速上手与本地验证

### 1. 环境依赖
- **DeepSeek Harness (DSH)**：`>= 0.2.2-rc.5 < 0.3.0-0`
- **Node.js**：`>= 22.19.0` 或 `>= 24.0.0`
- **Python**：`>= 3.11`（控制面内核仅依赖 Python 标准库；具体科研课题按需安装 `numpy` / `scipy` / `sympy` / `lean` 等）

### 2. 克隆并挂载至 DSH Profile

```bash
git clone https://github.com/Qingzhu093/greatwall-agent.git
```

在 `~/.dsh/profiles/desktop/package.json`（或对应 Web Profile）中以本地软链挂载 `greatwall-v6up/dsh_plugin` 并加入 `dsh.profile.bundles`：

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

挂载完成后，在 DSH 左侧栏选择 **`长城 · 科研总控 (gw-chief)`** Preset 对话式协同立项（或通过薄入口 `greatwall_orchestrate` 执行 `init -> start`），打开右侧科研指挥舱即可开展长程协同科研。

### 3. 本地一键全栈验证

```powershell
# 1. Python 核心与 v0.4.0 净室全量回归（含 1800 文件保洁、四出口盲审、M-16~M-20 永久守卫、900 行红线与 v0.2.0 无损迁移）
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m unittest tests/test_v04_cleanroom_and_replay.py tests/test_architecture_contracts.py tests/test_v03_migration_and_infra.py tests/test_phase2_concurrency_and_cancel.py tests/test_v032_upgrade.py tests/test_p1_db_and_runner.py -v"

# 2. 跨层契约构建、前端打包、Node 全量单测（64 项含双剧本零费用端到端沙盘）与 Doctor 8 项体检
pwsh -NoProfile -Command "Set-Location greatwall-v6up/dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```

---

## 五、仓库目录结构

```text
greatwall-agent/
├── README.md                       # 项目总览与快速入口（本文档 · v0.4.0）
├── README_EN.md                    # English Overview (v0.4.0)
├── ARCHITECTURE.md                 # v0.4.0 系统架构总说明
├── ROADMAP.md                      # 问题清账本与中长期演进路线图
├── REFERENCES.md                   # 学术论文、工程报告与开源生态完整溯源
├── CONTRIBUTING.md                 # 贡献指南与 DCO 1.1 签署规约
├── LICENSE & NOTICE                # Apache License 2.0 协议正文与第三方归属声明
├── greatwall-v6up/                 # v0.4.0 核心可运行源码（全仓单文件严格 < 900 行）
│   ├── MODULE_MAP.md               # 源码模块边界、工程红线与验收命令
│   ├── core_python/                # Python 单写者内核（33 业务表 + 2 FTS5、无环控制面子域、8 角色 46 窄工具、9 维专家反思与通用科学宪章）
│   ├── dsh_plugin/                 # DSH Cordis 插件（8 套 Preset、runtime/、sessions/、host/、orchestrator/、client_src/）
│   └── tests/                      # Python 全量回归套件与 replay_v04 跨范式黄金物料库
└── docs/
    ├── agent_kb_v0_3/              # 四大子系统独立架构白皮书与精确 SQLite DDL（已全量同步至 v0.4.0）
    ├── dsh_development_handbook.md # DSH 0.2.2-rc.5 插件开发手册
    ├── paper_study/                # 前沿文献与工程报告深度研读库
    ├── assets/                     # 系统架构图资产
    └── archive/                    # 历史演进与设计归档（开源后时间线 + 未开源手稿与历轮审计）
```

---

## 六、参与贡献与开源协议

欢迎任何形式的 Issue、讨论与 PR——无论是真实长程实测反馈、容器强隔离沙箱、指挥舱 UI 打磨、新学科 MCP / Skill 插件，还是关于多智能体科研方法论的受控实证研究。提交前请阅读 [`CONTRIBUTING.md`](./CONTRIBUTING.md) 并使用 `git commit -s` 完成 DCO 签署。

本项目基于 **[Apache License 2.0](./LICENSE)** 开源，第三方引用与归属声明见 **[`NOTICE`](./NOTICE)**。
