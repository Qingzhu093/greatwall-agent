# GreatWall Agent 下一版本（`v0.5.0` / 下代底座）升级备忘录

> **记录时间**：`2026-12-07`  
> **设计底线（钱学森系统工程原则）**：面向推广与易用性，保持整体结构极简、和谐、可靠；用清晰的正交契约和出生固化取代运行时复杂补丁。

---

## 一、核心升级议题：Parse 0 一等公民异构模型池（第一阶段已于 `v0.4.3-alpha.7` 落地）

> ✅ **`v0.4.3-alpha.7` 落地进展**：单 DSH 宿主下的 Parse 0 异构模型路由引擎已提前交付（`control_plane/model_routing.py` + `host/model_routing.js` + `parse0_contract.model_routing_json` + `lineage_nodes.assigned_model_json` + `chief_operate(set_model_routing)`），支持 **6 种正交策略**（`FIXED_BY_ROLE / UNIFORM_RANDOM / WEIGHTED_RANDOM / CONDITIONAL_HETEROGENEOUS / PER_FAMILY_STICKY / ROUND_ROBIN`）、跨物理窗口自适应时钟（兼容 128k–1M）与确定性 `resume` 锁定，`config.json` 中临时 `role_model_overrides` 已清空归 `{}`。`v0.5.0` 仅需在此底座上补齐跨 Harness `runner` 字段与 `review_queue / wave_conferences` 级审计列。

### 1.1 现状痛点与 5 处单模型硬耦合定位
当前 `v0.4.3` 的“异构”仍停留在插件源码 `core_python/config.json` 中硬编码 `orchestration_and_eval.role_model_overrides`（把 `library_verifier / conference_chair / library_chronicler` 指向副模型，所有探索者仍跑在同一主模型）。这既不够异构（同一预训练先验导致多学派探索易趋同），也不利于对外推广与按课题灵活配置。

源码层面存在 **5 处必须一次性解耦的单模型硬耦合**：
1. **全局唯一 `this._modelBinding` 与全局唯一 `host.effectiveContextWindow`**
   - 位置：`dsh_plugin/lib/orchestrator.js:252-276`、`dsh_plugin/lib/host/capability_mount.js:101,187`、`dsh_plugin/lib/pair_lifecycle.js:236-239`。
   - 风险：一旦 200k 模型与 1M 模型混跑在同一池内，沿用全局 360k 窗口会导致小窗口模型永远无法触发 37%/62%/85% 阈值直至撞爆上下文。
2. **节点 / 审稿单 / 会议主席出生时不持久化绑定模型身份**
   - 位置：`lineage_nodes`、`review_queue`、`wave_conferences` 表缺模型归属字段。
   - 风险：在随机抽模模式下，若不出生固化落库，断线重启续跑同一会话时会半路切换模型，导致 KV Cache 作废及思考/工具协议报错。
3. **全局静态 `config.json` 与课题级 `parse0_contract` 倒挂**
   - 位置：`dsh_plugin/lib/agent_session_host.js:388-395` 直接读取插件根目录 `core_python/config.json`。
   - 风险：无法按课题在 Parse 0 声明异构策略与留档复现，且会污染单模型回归单测（如 `fake_llm_pipeline.test.mjs:767`）。
4. **缺少跨模型家族防自审与节点内交叉导师语义**
   - 随机池包含 $\ge 2$ 个模型家族时，双盲审（Stage 2）应支持优先避开作者所用模型家族；节点内探索者与伴随导师是否同模/异模应可清晰配置。
5. **缺乏启动期多模型统一探测与单模型故障降级**
   - 池中任一 provider 缺 Key 或中途断供时，缺少启动预检与池内健康模型降级路径。

---

### 1.2 目标架构蓝图（两层极简抽象）

**核心思想**：① 在 **Parse 0 契约**统一注册 `model_pool` 与分配模式；② 在 **建节点 / 建审稿 / 开会** 时一次性抽签固化模型与独立上下文窗口写入 DB，运行时彻底按实体自有记录执行。

#### A. Parse 0 `model_routing_policy_json` 四种开箱即用模式
用户先声明一个 `model_pool`（列表项含 `id / provider / model / reasoningEffort / weight / context_window_cap?`），再选择分配模式（若不配置，自动退化为单模型池 `[default_model]`，零门槛向后兼容）：

1. **`UNIFORM_RANDOM`（纯随机全异构）**
   - 不区分角色与学派，每次新建节点、审稿任务或会议主席时，从 `model_pool` 等概率纯随机抽取。
   - 默认支持细粒度护栏开关：
     - `avoid_same_family_on_blind_review: true`（池内 $\ge 2$ 模型时，双盲审优先避开作者模型家族）；
     - `pair_same_model: false`（默认节点内探索者与配对伴随各自独立纯随机抽模，最大化打破单模型盲区；需要省成本或做控制变量对照时可设为 `true`）。
2. **`WEIGHTED_RANDOM`（按比例随机 · 性价比与推广首选）**
   - 按各模型声明的 `weight` 比例随机分配（例如 `60% / 25% / 15%`），在控制算力账单的同时将多元预训练先验注入全院所有学派。
3. **`BY_ROLE`（按角色分池 · R5 异构矩阵的正规化）**
   - 按角色或角色组（探索线 / 裁判线 / 综述与查新线）绑定单一模型或指定子池（子池内部同样支持按比例随机）。
4. **`BY_FAMILY`（按学派树绑定或覆写 · 科研对照实验）**
   - `seed_families` 可选声明特定学派树固定使用某模型或子池，未声明者自动继承全局随机池，支持“同算法思想、异模型家族”的严格对照。

#### B. 底层 4 步解耦实施清单
1. **`ModelPoolResolver` 启动统一探测**：`startBackground` 启动时遍历 `model_pool` 调 `llmSvc.listModels()`，预检可用性并为每个模型算出各自独立的 `effectiveContextWindow = min(cap, detectedModelWindow)`。
2. **DB 出生即固化（天然沉淀跨模型科研归因账本）**：
   - `lineage_nodes` 新增 `explorer_model_json`、`companion_model_json`，建节点时一次性抽签写入模型及对应的 `effective_context_window`；
   - `review_queue` 新增 `stage1_model_json`、`stage2_model_json`；
   - `wave_conferences` 新增 `chair_model_json`。
3. **时钟与挂载彻底去全局单窗口**：`capability_mount.js` 与 `pair_lifecycle.js` 直接读取本节点/本会话固化的 `effectiveContextWindow`，不同物理窗口（128k / 200k / 360k / 1M）的模型混跑时 37% / 62% / 85% 水位互不干扰。
4. **退役全局静态 `role_model_overrides`**：`parse0_contract.model_routing_policy_json` 成为唯一课题级真源；UI/Parse 0 表单提供 3 个一键预设（`单模型` / `按比例全随机` / `探索与裁判分池`）。

---

## 二、附录：R5 实测留待下个大版本底座升级的其他架构债

1. **沙箱进程级隔离（OS Job Object / 进程命名空间）**
   - 背景：R5 实测中探索者在 Windows 共用主机视图执行 `Get-Process python | Stop-Process -Force`，跨沙箱误杀了同僚并行节点与 `greatwall_core_mcp`。
   - 方向：下代底座升级时通过受限进程视图 / OS Job Object 隔离，从根源替代脆弱的命令正则黑名单。
2. **仪器科（Works）与底座耦合重构（含分级升版免无谓重跑）**
   - 背景：R5 暴露 `q3_disc_d1_fusion` 停用后 `upgrade_instrument_with_calibration` 报 `ERR_NOT_FOUND`、重注册又报 `ERR_CONFLICT` 的升版死锁；此外 `sim_q3_shadow` 仅增加派生显示字段或交付侧车（`v8 → v9 → v10`）也会触发全量 25 节点历史观测重跑。
   - 方向：仪器注册表、版本状态机与一次性 `DISCRIMINATOR` 工单生命周期彻底解耦；仪器升版区分“改物理/判分口径（必重评）”与“仅增辅助字段/文档/交付通道（免全量重评）”。
3. **代谢纠错 / 学术区长程纠偏机制（待进一步构思）**
   - 背景：对极少数漏过盲审的既有入库结论，探索如何在研讨会学术区形成轻量、低摩擦的纠偏与替代闭环（避免重新沦为形式审计内卷）。
4. **`chief_propose_control_action(AMEND_RULING_DRAFT)` Payload 契约显式化**
   - 背景：R5 实测在线人机协同时，`gw_chief` 提交 `AMEND_RULING_DRAFT` 将正式条文拆分到了自定义键（`new_R0-5`/`new_C2`），未填充落签器 `proposals.py` 实际读取的 `payload.ruling_markdown` 与 `payload.summary_md`，若直接批准会退化为简略 `rationale_md`。
   - 方向：在 `tool_specs` 与 `tools_chief.py` 中对 `AMEND_RULING_DRAFT` 显式声明并校验 `ruling_markdown`（必填）与 `summary_md` 字段，杜绝字段错位。
5. **R5 16:37 地毯扫雷捕获的 4 项工程小坑（状态追踪）**
   - **`run_isolated_eval` 未透传 `spec`**（待核查/续修）：探索者调用隔离评测传入 `spec` 时未能透传，R5 连撞 3 张工单（`tkt_2f460dbca1`、`tkt_3acd0d1c93`、`tkt_5eff47e250`）；
   - ✅ **`NO_MD_DOSSIER_POLICY` 纯读命令误报**（**已在 `v0.4.3-alpha.7` 修复**）：精准收窄 `read_isolated_sandbox.js` 拦截逻辑，不再误杀含 `*.md` 的纯读复合命令；
   - ✅ **`manuscript_submissions` `paper_dir` 60,000 字硬上限过紧**（**已在 `v0.4.3-alpha.7` 修复**）：放宽 `paper.md` 上限至 `120 KB`（单文件/总正文熔断上限同步提升至 `1 MB`），并补全 `.jsonl` 与同级 `deliverables/{code,logs,dev}` 镜像；
   - **独立 CLI 调 `approve_proposal` 尾部挂起 + `PAIN_POINT` 缺撤回通道**（待续修）：无活跃事件池的独立 CLI 在完成 DB 落签后调 `wakeOrRestartIfIdle()` 导致进程挂死超时；另探索者误提 `PAIN_POINT` 工单（`tkt_e7af3cb327`）缺少撤回接口。

---

## 三、开放工具生态、协议收敛与解除“全院断网”旧规（2026-12-07 讨论共识）

### 3.1 现状症结与基础概念澄清
当前 `v0.4.3-alpha.6` 生态闭塞的三处源码卡口：
- `dsh_plugin/lib/host/capability_mount.js:54-67` 通过 `tools.restrict({ allow })` 将宿主已安装的外部科学 MCP 一刀切禁用；
- `capability_mount.js:157-167` 的 `system-prompt/assemble` 过滤器洗掉了标准 `SKILL.md` 技能目录；
- `read_isolated_sandbox.js:323-325` 仅豁免 GreatWall 自有工具，且写死“仅 `external_surveyor` 可联网”，阻碍现代半本地半联网科学工具接入。

**基础架构澄清（Skill / MCP 并非远程专属）**：
- **`SKILL.md`（Agent Skills 开放标准）**：100% 纯本地文件夹（`SKILL.md` + 可选 `scripts/*.py`），默认仅暴露 ~50 token 目录摘要，按需渐进加载，零网络/常驻进程依赖；
- **本地 MCP（`Stdio` 传输 · 占日常 90%）**：纯本地子进程（`stdin/stdout` JSON-RPC，如 `lean-lsp-mcp`、`latex-studio`、`greatwall_core_mcp`），不走网络；
- **远程 MCP（`Streamable HTTP`）**：连云端 API / 远程算力服务；
- **三大厂与社区生态已收敛至同一配方**：Google DeepMind (`google-deepmind/science-skills`、`scientific-literature`)、Anthropic (`Claude for Life Sciences` / Skills)、OpenAI (Codex Skills)、Harvard **ToolUniverse**（2,700+ 工具）、K-Dense **`scientific-skills`**、Stanford **Biomni**、EMBL-EBI **BioContextAI**、**`lean-lsp-mcp`** 底层全部统一在 **`SKILL.md` + `MCP`（Stdio/HTTP + 异步 MCP Tasks `SEP-1686`）+ Python/CLI（Code Mode / PTC）** 上。

### 3.2 `v0.5.0` 开放工具生态极简设计
1. **`instruments` 表去抽象化，与开放格式统一**
   - 不再搞复杂的多层升级分板抽象；`instruments` 降维为**仪器科私有课题账本**（仅标识“这是仪器科自研的课题工具 + 版本号 + 路径 + 是否为正式验收口径”）。
   - 仪器科产出的课题工具尽量直接按标准 **`SKILL.md` + 本地 Python CLI/脚本（或本地 MCP）** 格式落盘，使院内自研工具与外部社区科学插件对探索者呈现统一体验。
2. **一等公民课题生态清单（`greatwall.plugins.json` / Parse 0 字段）**
   - 直接原生承接三类标准资产：**`SKILL.md` 目录**（保留渐进披露不被洗掉）、**标准 `mcp.json`**（本地 Stdio + 远程 HTTP + 异步 MCP Tasks 挂起/唤醒）、**Python/CLI Code Mode**（鼓励探索者写短脚本批处理工具调用，避免中间 JSON 灌爆上下文）。
   - 对超大型聚合 MCP（如 ToolUniverse），遵循其自带 Meta-Tool / Tool Search 延迟发现机制，严禁一次性灌入数百工具 Schema 击穿 37%/62%/85% 节律时钟。
   - 本地科学插件的权限通过两层极简管理：① 角色可见性白名单（`allowed_roles`）；② 启动子进程时的 `cwd`/环境变量/可选沙箱边界。
3. **废除“仅外调员可联网”硬写死规则**
   - **默认公开科研模式（95% 场景）**：允许探索者直接调用课题配置的科研 MCP / Skill（含联网查 arXiv / PubMed / PubChem / UniProt / AlphaFold DB / LeanSearch 等公开库）；
   - **唯一默认断网岗位**：仅保留 **Stage 2 盲审验真**（通过不挂载联网 MCP + 可选沙箱无网实现，废除脆弱命令行联网正则）；
   - **涉密课题保护**：降级为可选开关 `confidential_mode: true`（仅处理未公开涉密数据时开启）；
   - **`external_surveyor` 重新定位**：不再充当“唯一能上网的接线员”，而是专注系统性开题综述、跨语种查重、沉淀规范 `[R###]` 卡片与专题综述的专职情报研究员。

---

## 四、科研向轻量沙箱路线（绝不自造防黑客轮子）

**核心定位共识**：GreatWall 是科研工作流工具，不是对抗恶意本地黑客的安全产品，也不是大型对抗性 RL 平台；**信任合作科研人员，重点防意外爆机、防误杀兄弟进程、防误改只读资产、防盲审意外破盲**。

### 双档零造轮子架构
1. **默认档（`lightweight` · 零外部依赖，个人笔记本开箱即用）**：
   - **防爆机 & 防误杀**：延续并完善已落地的 `core_python/evaluators/win32_job_guard.py`（Win32 Job Object 内存/进程树硬限）与 `dsh_plugin/lib/host/memory_guard.js`（Linux/macOS 用 `ulimit` + 进程组）；Shell 层仅保留一条硬防呆——拦截无明确 PID 的全机 `Stop-Process / taskkill / pkill`，防误杀 `greatwall_core_mcp` 与兄弟节点。
   - **防误改只读资产**：在建工作树/盲审沙箱时，直接对 `inputs/`、`.greatwall_trace/`、`submission/` 施加 **OS 只读文件属性**（Windows `attrib +R` / Linux `chmod -R a-w`），从而**大刀阔斧砍掉 `read_isolated_sandbox.js` 中 ~70% 脆弱的 Shell 文本黑名单正则**（如 `SHELL_WRITE_RE`、`isShellMutatingReadonlyDir`、LaTeX vs UNC 误判逻辑等）。
   - **防意外破盲 & 脏写 DB**：保留结构化文件工具（`read/write/edit/glob/grep`）的精确路径边界校验（零误杀），以及业务阶段只读锁（`REFLECT_37 / HOLIDAY_52 / HANDOFF_SEAL`）。
2. **强隔离可选档（直接复用现成开源/官方成品，绝不自研 ACL/WFP 内核轮子）**：
   - **Windows 优先试水**：**Microsandbox (`msb`, Apache-2.0)**（原生 WHP 硬件虚拟化，不依赖 Docker Desktop，提供 Python/TS SDK，当前 Windows 为 Preview 需实测稳定性）或 **Docker Sandboxes (`sbx`) / 原生 `docker run --network=none`**（最省心，适合 Stage 2 盲审与高危评测）；
   - **不押宝项**：`@anthropic-ai/sandbox-runtime` (`srt`) 在 Windows 仍处 Alpha（需管理员装本地账户 + NTFS ACL + WFP，且部分系统 TLS 绕过 WFP），暂不作为主力依赖；Linux 大规模并发服务器远期可参考 `Dormice`（Docker + gVisor + 50ms 冬眠）。

---

## 五、多 Harness 兼容战略（DSH / OpenCode / Pi / Codex / Antigravity）

### 5.1 平台定位与现实约束判断
- **Antigravity（AGY）暂不着急单独深度适配**：社区与推特已传出 Google 推进 AI Pro/Ultra 订阅适配 OpenCode / Pi 的风声（部分注册表已见端倪，尚未官宣）；先打通 OpenCode / Pi 路线，后续可低成本坐享其成（注：正式适配须严格遵守各厂商 ToS，绝不内置非官方 OAuth 偷接插件）。
- **无 GPT 订阅下的实测优先顺序**：
  1. **DSH**（现役旗舰主场，MIT 开源微内核，继续保留）；
  2. **OpenCode**（`@opencode-ai/sdk` + HTTP/SSE Server，社区大、可直接用现有 OpenCode Go Plus 本地零成本真机验证）与 **Pi**（`badlogic/pi-mono`，极简透明，`pi --mode rpc` stdio JSON 最易控、多 Provider 通吃）作为**首批破冰适配目标**；
  3. **Codex CLI**（`codex app-server` JSON-RPC / `codex exec --json`）与 **通用 ACP** 排在第二梯队——通用接口在 OpenCode/Pi 跑稳后薄写 ~150–200 行 Adapter，靠 Mock/兼容端点过单测并开放给有订阅的开源用户验证。
- **关于 DSH 官方 `@deepseek-ai/dsh-subagent-codex` 评估**：该插件将 Codex 包装成“一次性黑盒委派子工具”，适合单次外包任务（如一次性盲审或辅助写码），但不适合长城多阶段长会话状态机（37% 对话/62% 休假/85% 交班与实时水位采样）；一等公民多 Harness 调度应由编排层直连目标 CLI/SDK。

### 5.2 彻底去耦合的“三刀极简抽象”（解除轨迹、通讯、权限三大心结）
1. **权限与阶段锁下沉至 `greatwall_core_mcp.py`**：新增 `--role <role>` 启动参数（Stdio / Streamable HTTP），MCP 服务端自身按角色过滤工具集并按 SQLite 相位拦截只读态写库——不再依赖各宿主私有的 `tools.restrict` 钩子。
2. **放弃“单 tool call 中途毫秒级硬刹”，全面拥抱回合/消息制**：统一监听宿主标准事件流上报的 `tokenUsage`，达标后通过软中断（`abort` / `turn/interrupt` / `session/cancel`）或消息制切换阶段，**将 `AgentRunner` 压缩到仅 4 个核心原语**：`createSession` / `runTurn(onEvent)` / `interrupt` / `closeSession`。
3. **统一录轨 + 传话筒跨 Harness 通讯（零私有格式解析）**：
   - **轨迹统一录制**：绝不去逐家反解 `.v4.jsonl.zstd` / SQLite / rollout JSONL；编排器在消费各 Harness 统一事件流时，顺手把 `assistant_text + tool_call + tool_result + usage` 追加写入节点 `.greatwall_trace/trace.md`。**GPT 无 thinking 不影响伴随诊断**（关键依据是工具动作、实测报错/数值、`git diff` 与推进说明；有 thinking 截 200 字记，无则略过）。
   - **跨 Agent 通讯极简解**：37% 研讨等点对点对话本来就是**编排器传话筒（Relay）**（读 A 回复文本 → 作下一条 user message 喂给 B 的 `continueSession`）；研讨会全员写同一 SQLite 帖子表。无需复杂 P2P 跨进程通讯，哪怕探索者跑 OpenCode、伴随跑 DSH、盲审跑 Codex、主席跑 Pi 亦可无缝协作。
   - **异构池天然合流**：第一节 `model_pool` 每项只需增加可选字段 `runner: "dsh" | "opencode" | "pi" | "codex" | "acp"`（默认 `"dsh"`），即可实现同课题跨模型 × 跨 Harness 混编。

---

## 六、ARIS & SuperARIS 一手源码工程经验借鉴清单（精挑细选）

> **源码核验来源**：本地 [`wanshuiyin_ARIS_Auto_Research_In_Sleep`](file:///D:/Documents/deepseek%20harness/论文研读/wanshuiyin_ARIS_Auto_Research_In_Sleep/wanshuiyin_ARIS_中文综述.md)（Commit `ae2e4ae`）及上游 [`wanshuiyin/SuperARIS`](https://github.com/wanshuiyin/SuperARIS) 源码精读。

| 借鉴模块 | ARIS / SuperARIS 实证踩坑与工程解法 | 对 GreatWall `v0.5.0` 的直接落点 |
| :--- | :--- | :--- |
| **1. 反过度防御宪章（`review-scope-limits.md`）** | 实测 `gpt-6-astra` 在维护审稿时既能挖出“60s 误杀作业”等真 Bug，也极其热衷提议新增多余 SHA 绑定、毫秒级锁与兼容垫片。ARIS 用 **Find vs Propose 分离块** 明确“可报任何真实缺陷，但禁止提议安全防爆级过度防御（默认信任合作科研者）”。 | 直接引入 GreatWall **盲审官（S1/S2）、37% 伴随与未来代码/提示词自审契约**，既保锐度又砍掉过度防御噪音税。 |
| **2. 零依赖跨 CLI 桥接模式（`mcp-servers/codex-exec` & `model-worker`）** | ① `codex exec resume` 会把模型/沙箱/`cwd` 退回默认值，必须单文件本地持久化建线程参数并在每次 `resume` 强行重传；② Prompt 一律走 **`stdin`**（避开 Windows 命令行长度与引号转义坑）；③ 长调用每 **15s 发 MCP `notifications/progress` 心跳**（或改异步 `start/status` 轮询）防客户端 120s 超时；④ 凭据仅在拉起子进程瞬间注入 `env`，绝不写入状态文件或 System Prompt（避开 `ARIS-Code v0.4.14` 密钥泄漏坑）。 | 直接作为 GreatWall `CodexRunner` / `PiRunner` / 异步长任务 MCP 桥接器的工程编写范本。 |
| **3. 驱动权与裁决权彻底物理分离（`acceptance-gate.md`）** | 七字铁律：**“A goal/loop can DRIVE; it cannot ACQUIT.”** 严格区分 Type-A 客观脚本门与 Type-B 异构品味门；审计类调用严禁 `reply` 续聊（防叙事累积导致评分从 3/10 漂移到 8/10），必须 Fresh Thread 冷读且仅传原始路径（Paths-Only）。 | 与 GreatWall 颠倒双盲审高度同源；在异构模型池落地后，强化跨模型家族冷读与自进化模块（`/meta-optimize` 只读提议 vs 独立落地裁决）的权限隔离。 |
| **4. Append-Only 不可洗白义务台账 + `verify_pending` 隔离** | ① 审计重扫只能开新义务不能靠模型“改写措辞抹掉文本”自动消旧义务（否则标 `UNRESOLVED_DISAPPEARANCE`）；② `verify_papers.py` 遇 arXiv 406/429/5xx 瞬时拒访自动切 `curl` 或标 `verify_pending`，绝不计入幻觉率。 | 吸收到 `external_surveyor` 文献核验与退修闭环：网络瞬态故障绝不冤判为文献造假；红队指出的硬缺陷需绑定证据文件才可销项。 |
| **5. `ARIS-Code` 底层 Runtime 四大生产暗坑修复** | ① 流式解码必须按原始字节缓冲至完整 SSE 行再 UTF-8 解码，防跨 HTTP chunk 截断 3 字节中文/4 字节 Emoji；② 流式终止同时认非空 `finish_reason`（兼容国产代理不发 `[DONE]`），缺 `message_stop` 硬报 `premature_eof`；③ 工具输出**仅显示层折叠、模型层无损**；④ Shell 超时子进程必须 `kill_on_drop` 防事后落盘。 | 编写独立 `greatwall_orchestrator` 或自研流式客户端/执行器时的必查 Checklist。 |
| **6. `SuperARIS` Windows 多 CLI 协作与暖米色只读看板** | ① **绝不篡改用户原生 CLI（`codex`/`pi`/`agy`）的登录态与全局配置**；② 用**文件化指针 + 证据文件 + 核验回执**做跨 CLI 协作（明确“传输句柄只是指针，不另造第二套科学状态机”），未知投递宁可暂停等核实也不盲目重发；③ `superaris board --open` 提供**暖米色、纯只读、每 2s 轮询的 `127.0.0.1` 本地 Web 看板**；④ `usage_logs.py` 总结了 Claude 去重与 Codex `token_usage_record` / `token_count` 精确本地用量口径。 | ① 直接参考其**暖米色学术风纯只读本地 Web 指挥舱**设计思路，替代现有“黑化轰炸机仪表盘”；② 借鉴其 Windows 文件锁与不篡改原生 CLI 登录态的克制哲学；③ 必要时参考其本地用量归因口径做跨 Harness 成本看板。 |

---

## 七、关联前序战略调研索引（防遗失）

- Windows 沙箱四路线对比 × 开放插件标准地图 × `AgentHostPort` 架构调研：[greatwall_ecosystem_multihost_and_windows_sandbox_research.md](file:///C:/Users/wangy/.gemini/antigravity/brain/d2e9ca4e-8b59-4a58-8e92-4814b69d098e/greatwall_ecosystem_multihost_and_windows_sandbox_research.md)（`2026-12-06`）
- `BitMiracle-AI/Dormice` 源码深潜与开源 Agent 沙箱全景横评：[dormice_and_agent_sandbox_deep_dive.md](file:///C:/Users/wangy/.gemini/antigravity/brain/d2e9ca4e-8b59-4a58-8e92-4814b69d098e/dormice_and_agent_sandbox_deep_dive.md)（`2026-12-06`）
- R5 异构实战复盘与 `v0.5` 四项工程建议：[greatwall_v043_alpha6_nature_experiment_report.md](file:///C:/Users/wangy/.gemini/antigravity/brain/876955de-91fd-4fc5-acce-eaf1056eca17/greatwall_v043_alpha6_nature_experiment_report.md#L200-L220)（`2026-12-07`）
- 本地 ARIS 仓库全景中文综述：[wanshuiyin_ARIS_中文综述.md](file:///D:/Documents/deepseek%20harness/论文研读/wanshuiyin_ARIS_Auto_Research_In_Sleep/wanshuiyin_ARIS_中文综述.md)
