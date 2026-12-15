# GreatWall Agent 设施工程架构与运行机制详述白皮书（Infrastructure Engineering）

> **适用版本**：GreatWall Agent `v0.5.0`  
> **文档定位（零前提可读原则）**：本文假设读者**没有任何过往对话上下文**，用清晰、平实的自然语言完整阐述 GreatWall Agent 的**设施工程（Infrastructure Engineering）**。无论你是审阅顶层设计的人类首席科学家（PI），还是需要定位模块开展施工的工程协作者，阅读本文后都能完整复述：整座系统如何以宿主无关的 Python 单写者内核支撑**双模运行（DSH 原生插件 × 无头 Per-Session 动态 HTTP/SSE MCP 网关与四家去污 ACP v2/v1 驱动）**、如何做到跨进程并发不撕裂与流式长考不误杀、如何将“宿主物理门禁”与“插件业务门禁”彻底划清界限并统一收口、如何用三通道算力调度把“总预备队槽位”与“退修短槽”解耦、如何通过双向物理沙箱、ACP 权限回调轻沙箱与零污染会话只读 Fork 守住科研防伪红线、如何用温和退场与崩溃恢复保证长跑零丢活，以及如何借由常驻总控 `gw_chief` 与只读指挥舱实现低噪音的人机协同。  
> **阅读说明**：本文以 **`v0.5.0` 完整系统设计规范**为主线撰写，所有文件名、表名、配置项与工具签名均经源码核对，并在第 8 章列出源码模块锚点与当前对齐清单。

---

## 目录

- [第 1 章：设施工程的使命与设计公理](#第-1-章设施工程的使命与设计公理)
- [第 2 章：双模物理分离架构、多 Harness ACP 底座与单写者真相源](#第-2-章双模物理分离架构多-harness-acp-底座与单写者真相源)
- [第 3 章：跨层契约单一真源、双层门禁哲学与统一配置体系](#第-3-章跨层契约单一真源双层门禁哲学与统一配置体系)
- [第 4 章：会话生命周期、纪元栅栏与温和退场机制](#第-4-章会话生命周期纪元栅栏与温和退场机制)
- [第 5 章：物理隔离存储与双向目录沙箱守卫](#第-5-章物理隔离存储与双向目录沙箱守卫)
- [第 6 章：事务后 Outbox、三通道算力槽位账本与故障恢复](#第-6-章事务后-outbox三通道算力槽位账本与故障恢复)
- [第 7 章：人机协同总控平面（`gw_chief`、权限边界与只读指挥舱）](#第-7-章人机协同总控平面gw_chief权限边界与只读指挥舱)
- [第 8 章：源码模块映射与 `v0.5.0` 代码对齐清单](#第-8-章源码模块映射与-v050-代码对齐清单)

---

## 第 1 章：设施工程的使命与设计公理

在十小时级、多学派并发的自主科研长跑中，哪怕大模型的单步推理能力再强，只要底层基础设施不够稳健，系统就会在五类经典故障中崩盘：

1. **多进程并发撕裂与假死锁**：多个探索会话、盲审会话、研讨会与前端轮询同时读写状态库，轻则 `SQLITE_BUSY` 报错，重则把半成品状态写进数据库或因双开工作区把库写坏。
2. **后台调度与会话实体脱节**：宿主进程崩溃、网络瞬断、或研讨会决定缩减某条研究路线的并发名额时，若未把“数据库状态”与“真实存活会话”解耦对齐，就会出现两类极端灾难——要么**孤儿槽位永久占死**导致后续新路线完全无法启动，要么把已经跑了几十万 Token 的在途探索直接粗暴杀掉导致成果白白蒸发。
3. **沙箱防线“要么漏水、要么误杀”**：科研探索需要执行 Python / Shell 脚本与外部科学工具，但又必须严防探索者偷看其他学派未解锁的成果、偷改原始公开数据、篡改历史不可变快照或窥探盲审隐藏校准集；另一方面，沙箱规则若过于粗暴（例如一刀切禁止所有带重定向符号 `>` 的命令），又会误杀正常的日志分析与论文撰写。
4. **门禁体系混乱与配置多头漂移**：如果分不清“DSH 宿主自身的物理天花板（如 50 KB Spill 落盘）”和“插件自己人为设定的字数/文件数业务上限”，就会出现一边读接口动辄吐出 50 KB 触发宿主落盘、一边写接口却因为模型多写了 200 字就硬报错重试的荒谬摩擦；如果阈值散落在十几个代码文件里各自硬编码，改一处漏五处，长程运行就会暗病频发。
5. **人类注意力过载与防伪底线失守**：人类首席科学家（PI）既不能被拖进琐碎的分支排班和报错弹窗里当人工调度员，也不能因为放权给总控 Agent 就打开“替探索者改码、绕过盲审直写核心典藏”的作弊后门。

针对以上五类矛盾，设施工程确立五条不可动摇的设计公理：
- **公理 1（稳健性优先于防御性）**：把事务一致性、文件隔离、槽位守恒、崩溃恢复与防篡改红线 100% 下沉到确定性的 Python/SQLite 与 Node 宿主守卫代码中；绝不靠在提示词里“反复叮嘱模型自觉遵守”来维持系统正确性。
- **公理 2（单一真相源与薄宿主编排）**：SQLite WAL 数据库是全系统唯一的状态真相源；上层 Node.js 插件只做会话托管、时钟采样、沙箱拦截与 HTTP 只读投影，绝不维护第二份会漂移的内存状态机。
- **公理 3（宿主物理门禁靠接口规避 × 插件业务门禁统一弹性缓冲）**：所有读工具用轻索引、分页与路径直挂静默避开宿主 50 KB Spill；所有业务字数与文件数防线统一收口至单一配置源，采用「提示词清晰软引导 + 2.5–3 倍宽松防爆熔断」。
- **公理 4（数据面防伪焊死 × 控制面主任级自由）**：任何角色（包括总控 `gw_chief`）都不可豁免数据面科研防伪红线；但在人类当面授权下，`gw_chief` 享有完整的控制面治理权（立项、调槽、剪枝、点穴、合体、带补丁批公报与复审救济）。
- **公理 5（优雅降级与零丢活）**：一切计划内缩编、休眠、剪枝与归档，均通过“温和退场”让在途探索者完成当前回合与只读总结，再由伴随导师封存进微仓库后释槽；一切非预期重启，均通过 `host.lock`、事务后 Outbox 与孤儿槽位回收实现幂等续跑。

---

## 第 2 章：双模物理分离架构、多 Harness ACP 底座与单写者真相源

### 2.1 双模运行时全景图

GreatWall Agent 以宿主无关的 **Python 确定性内核（`core_python/`）** 和 SQLite WAL 状态库为唯一心脏，并对外提供**完全同构、同库 100% 互操作的双模运行底座**：
- **模式 A（DSH 原生插件模式）**：上层为挂载在 DeepSeek Harness（DSH）中的轻薄 Node.js Cordis 插件（`dsh_plugin/`），经 `runtime_port.js` 端口抽象与下层 Python 内核通过 `stdio` JSON-RPC 2.0 通信；
- **模式 B（零 DSH 依赖纯 Python 无头编排守护进程 + 高保真原生四家驱动模式）**：由 `core_python/daemon/`（`GreatWallDaemon`、`LocalControlApiServer`、`python -m core_python.daemon.cli`）独立接管 Stage 1–3 全套调度与微/中/宏观执行闭环；Python 内核拉起仅监听 `127.0.0.1` 的 **`session_mcp_gateway.py`**（Streamable HTTP / SSE MCP 网关），南向通过统一 7 方法 **`HarnessSessionDriver`** 契约原生驾驭 Antigravity G3（`agy acp` + 官方 6 钩子）、OpenCode V2（专属 `opencode serve` REST/SSE）、Codex（全院单常驻 `codex app-server`）与 Claude（强制 `ANTHROPIC_API_KEY` `stream-json`）。

```mermaid
flowchart TB
    subgraph HUMAN["顶层人机交互界面"]
        PI["人类首席科学家 (PI)"]
        CHIEF["常驻科研总控会话 (gw-chief)<br/>只读审码 · 常规先议后行 · 当面直执"]
        UI["右侧科研指挥舱 (HTTP 只读轮询)<br/>三问信号灯 · 馆藏与专题综述 · 微仓库抽屉"]
        PI <--> CHIEF
        PI <--> UI
    end

    subgraph MODE_A["模式 A：DSH Cordis 插件 (Node.js / ESM · dsh_plugin/)"]
        CTRL["多工作区互斥控制服务 (control_service.js)<br/>host.lock 独占锁 · 启停/暂停/恢复"]
        ORCH["主控编排循环 (orchestrator.js × runtime_port.js)<br/>Stage 1–3 调度 · 三通道槽位 · Outbox 消费"]
        HOST["会话宿主与时钟 (agent_session_host.js / clock_and_turn_gap.js)<br/>按需 resume/create · 0.37/0.62/0.85 实时水位采样"]
        SBX["双向沙箱拦截器 (read_isolated_sandbox.js)<br/>工具调用前拦截 · fs.realpathSync 防逃逸 · Shell 写保护"]
        ROUTES["控制台路由 (console_routes.js)<br/>只读桥接独立服务 UI 轮询，不阻塞主控写入"]
    end

    subgraph MODE_B["模式 B：无头多 Harness 防腐运行层 (core_python/runtime/ & daemon/ & session_mcp_gateway.py)"]
        GW["Per-Session 动态 HTTP/SSE MCP 网关 (127.0.0.1)<br/>唯一消费 RoleViewSpec · 随机会话 Bearer Token<br/>Phase 0 外部科学 MCP 白名单代理 · turn_signals 验收台账"]
        ACP["唯一视图契约与四家防腐适配器 (contracts.py + liveness.py + adapters/*)<br/>0 行自写认证 · 全院唯一 420s 流式静止看门狗 · 独立进程/沙箱隔离<br/>Antigravity G3 / OpenCode V2 / Codex 单常驻 / Claude API Key"]
    end

    subgraph PY["下层：宿主无关 Python 确定性状态内核 (core_python/mcp_server/)"]
        RPC["stdio JSON-RPC 2.0 入口 (greatwall_core_mcp.py)<br/>支持 $/cancelRequest 实时取消"]
        FAST["快池 (fast_pool)<br/>只读快照 / UI 投影 / 状态查询 (<50ms)"]
        COMP["计算池 (compute_pool)<br/>多适配器工具执行 / 沙箱装配 / 目录快照拷贝"]
        WRITER["进程级单写者锁 (_SINGLE_WRITER_LOCK)<br/>SQLite BEGIN IMMEDIATE 短事务提交"]
    end

    DB[("唯一真相源：SQLite WAL 状态库<br/>$PLUGIN_DATA/workspaces/<ws_hash>/greatwall.db<br/>34 张纯净业务表 + 2 只读视图 + 5 防篡改触发器")]

    CHIEF & ORCH & HOST <-->|"主写/读写 MCP Bridge"| RPC
    ROUTES <-->|"独立只读 MCP Bridge"| FAST
    CTRL --> ORCH --> HOST --> SBX
    ACP <-->|"Per-Session HTTP/SSE + Token"| GW
    GW --> FAST & COMP
    RPC --> FAST & COMP
    FAST -->|"ro_consistent_tx (mode=ro)"| DB
    COMP -->|"耗时磁盘/子进程计算在写锁外执行"| WRITER
    WRITER -->|"rw_immediate_tx"| DB
```

### 2.3 唯一视图真相源、Per-Session 动态 MCP 网关与四家防腐适配器设计机理

为了让个人研究者零成本复用自己已有的官方 CLI 订阅，同时防止四家底层 CLI 的物理摩擦与版本差异反噬上层科研制度，模式 B 确立了**“唯一真相源 + 厂商防腐区物理分家 + 极简静止看门狗”**五件套基础设施：

1. **唯一视图真相源（`core_python/runtime/contracts.py`：`RoleViewSpec`）**：
   - 上层编排器（`core_python/daemon/`）、`SessionMcpGateway` 与四家防腐适配器全部唯一消费 `resolve_role_view(role, phase, stage)` 返回的 `RoleViewSpec`；
   - 精确区分三档本地执行视图（`LocalAccessLevel`: `NONE` / `READONLY` / `WORKSPACE_RW`）、两档联网边界（`WebAccessLevel`: `DENY` / `ACADEMIC_ONLY`）与 `block_mcp_writes`（仅在探索者停码思考相位阻断写库 MCP，绝不误伤伴随、盲审与算力局的合法落库工具）；
   - 从单一源头物理焊死关键治理互斥边界：颠倒双盲审 Stage 1（`NONE` + 5 初筛工具）与 Stage 2/3（`WORKSPACE_RW` + 5 红队工具）物理互斥；三席算力局中旁观建议官（禁 `submit_conference_verdict`）与终局决策官（禁 `submit_conference_statement`）物理互斥；伴随导师（`lineage_companion`）全年 0 会议工具（老版伴随参会权已物理退役），37% Round 1（`REFLECT_37_ASK`）静态保留 Schema 保 KV Cache 并在网关执行期物理拦截 `record_reflection_and_unlock_pull`。
2. **Per-Session 隔离动态 HTTP/SSE MCP 网关（`session_mcp_gateway.py`）**：
   - 仅绑定 `127.0.0.1` 随机端口，经 `register_session_from_view()` 为每个存活 Agent 会话签发独立随机 Bearer Token 并绑定其 `(role, node_id, review_id, conference_id, view)`；
   - **绑定感知 Schema 自适配（`_adapt_tool_schema_for_binding`）**：在 `tools/list` 阶段自动剔除已由宿主绑定的 `node_id / review_id / conference_id` 必填项并在 `tools/call` 时透明注入，杜绝模型反复报参数缺失；
   - **动态热挂载与 `static_holiday_declaration` 全只读相位双锁**：既支持推送 `notifications/tools/list_changed`，也面向静态工具列表宿主在建会首拍静态声明 `submit_holiday_bet`，并在探索者只读相位（37%/62%/85%，非 `CONFERENCE_FORK`）对核心写工具与 `run_isolated_eval` 同样保持 Schema 静态声明以守住 KV Cache、防止客户端缓存抹丢评测工具，在非允许相位由网关执行期物理返回 `LOCKED`；每次合法调用同时记入 `turn_signals`（含精简回执 `data`），作为编排器验收真实落盘的唯一客观凭证；
   - **透明聚合 Phase 0 外部科学 MCP 与封闭角色物理剔除**：对开放角色自动代理 `phase0_ecosystem.json` 中登记的外部科学 MCP 工具（如只读 `SymPy`）；对 `library_verifier`、`library_chronicler`、`external_surveyor` 物理屏蔽全部外部插件；全量审计写入 `gateway_rpc_audit.jsonl`。
3. **四家防腐适配器物理分家（`core_python/runtime/adapters/{antigravity,opencode,codex,claude}/`）**：
   - 绝不自写 OAuth、绝不篡改 `HOME`/`USERPROFILE`，各家独有的进程托管、权限回调与凭证同步物理隔离在各自子目录，公共只读探针收敛于 `env_probe.py`：
     - **Antigravity G3（`adapters/antigravity/`）**：走未修改官方 `agy acp`（要求 `>= 1.5.1`，`--gemini-dir`、`--app-data-dir antigravity-acp`、`--include-default-customizations=false --disable-telemetry`）+ 官方 6 钩子（`hook_entry.py` 经薄入口 `gw_agy_hook.py` 实现 0ms 读写锁与零毒化水位刹停）；`set_model` 针对瞬态 `-32602` 内置最多 3 次退避重试且绝不静默降级；跨进程海报会只读 Fork 保持已封存原探索者的 `worktree_abs_path` 与独立 `--gemini-dir` 深拷贝 `.db/.db-wal/.db-shm/.meta` + `brain/<uuid>/`，实现零 Protobuf 改写的 S1/S2 双次无损本体只读 Fork；
     - **OpenCode V2（`adapters/opencode/`）**：专属 `opencode serve --port 0`（不撞桌面端端口），仅透传用户自定义 `providers`（绝不透传私有 `mcp/skills/plugins`），由 `RoleViewSpec` 生成权限表（其中 `works_engineer` 放行受控 `external_directory` 以便读写 `evaluators/`，而盲审官物理硬拒）并在 `set_readonly()` 时同步 `PATCH /api/session/{id}` 与内存权限回调，依托共享 `opencode.db` WAL 实现跨进程原生 `POST /api/session/{id}/fork`；
     - **Codex（`adapters/codex/`）**：Windows 自动解包 `codex.CMD` 定位底层原生 `codex.exe`，全院永久仅常驻 1 个 `codex app-server` 与 1 份共享 `CODEX_HOME`（彻底消灭 387MB/会话膨胀，支持非管理员 copy 模式单调回写 `auth.json`）；严格区分 `NONE`（硬拒一切命令与文件修改）、`READONLY`（OS 级 `readOnly` 沙箱 + 硬拒 `fileChange` + 基于原生 AST `commandActions` 放行伴随纯读/硬拒写盘，探索者停码思考相位全拒 Shell）与 `WORKSPACE_RW`（`approvalPolicy="never"` + `danger-full-access` 根治 Windows 沙箱静默拒写），完整捕获 `reasoning` 与 `commentary` 思考流落盘至 `.greatwall_trace/`，并在 `thread/resume` 遇已归档线程时自动执行 `thread/unarchive` 自愈续传；
     - **Claude（`adapters/claude/`）**：走官方 `claude -p --output-format stream-json`，强制显式 `ANTHROPIC_API_KEY`（M-18 防封底线，未配置时即使本机有 `~/.claude` 个人订阅态也一律 Fail-Closed 阻断），支持 `--resume <id> --fork-session`。
4. **全院唯一流式静止看门狗与零孤儿清树（`core_python/runtime/liveness.py` & `hardening.py`）**：
   - 1:1 回归原版 DSH `transient_retry.js` 极简原则：全院唯一采用 **`TurnLivenessPolicy(idle_timeout_sec=420.0)`** 流式静止看门狗，**废除一切 240s 分档、整轮短墙钟硬杀与 7200s 僵尸天顶**；只要持续收到文本、思考片段、工具进展或存在未闭合的在途工具（如隔离评测、长脚本运行、MCP 调用），静止计时器自动清零续命；唯一受控例外是双场海报会 R1 仅对外聘客座学者施加原版 `900s` 长尾宽裕推进护栏（一线探索者仅受 420s 静止看门狗约束）；
   - 四家驱动 `cancel()` 均等待在途回合在 `cancel_settle_sec=10s` 内落定终态后再返回；Windows 子进程一律挂接 `win32_job_guard`（`KILL_ON_JOB_CLOSE` + 退出原子清树）并在重启时经 `(pid, create_time, cmdline)` 三元组零误杀收割孤儿进程；
   - **跨重启持久化限流冷却与派发前拦截（`daemon/usage_cooldown.py` & `loop.py`）**：将四家 429/Quota 冷却状态原子持久化至 `.greatwall_runtime/provider_cooldowns.json`，内置跨平台自然语言重置时刻解析器（`parse_reset_hint_epoch_sec`，含跨日英文日期/12h/24h/相对时长，过期时间戳自动退回指数退避防风暴）；主调度循环在节点派发前主动筛除已绑定模型正处于全局冷却的节点，杜绝反复轰炸限流接口，遇 403 `VALIDATION_REQUIRED` 则挂起对应 Provider 交由人类处理且不判死节点。
5. **跨平台无损轨迹投影与持久会话定位（`runtime/trace_projection.py` & `session_store.py`）**：
   - 统一提取并脱敏四家思考流（`agent_thought`）与工具输出正文，按与 DSH `blackbox_projection.js` 同构格式导出 `.greatwall_trace/{INDEX.md, trace.md}` 供 37% 伴随与总控按行号抽读，同时经 `FactLogEdgeRecorder` 沉淀认知边；`RuntimeSessionStore` 持久化跨进程/跨重启会话定位引用，支撑伴随跨阶段原生 `resume` 保 KV Cache 与封存后数小时无损本体 Fork。

### 2.2 为什么必须采用“快慢双池 + 锁外重活 + 进程级单写者”？

1. **快慢双线程池隔离（`greatwall_core_mcp.py`）**：
   - `fast_pool` 专门承载高并发只读快照、轻索引拉取与 UI 投影请求，通过 SQLite 真只读连接（`file:...?mode=ro` + `PRAGMA query_only=ON`）保证 `< 50ms` 响应；
   - `compute_pool` 专门承载隔离实验/工具子进程（`run_isolated_eval`）、双区盲审沙箱装配与工作树目录拷贝等长耗时 I/O 操作，并支持 JSON-RPC `$/cancelRequest` 实时终止底层进程树，避免取消任务后留下僵尸进程。
2. **UI 轮询独立只读桥接（`console_routes.js`）**：
   - 前端定期轮询 `ui_inspector` 与遥测状态，经过独立的只读桥接器访问数据库，既不会在写入高峰期拖慢界面，也不会阻塞主编排通道；前端配合 `inFlightRef` 防抖，避免上一次轮询未返回时堆积重复请求。
3. **写锁外做重活、写锁内只记短账（`db_runtime.py`）**：
   - 全进程所有 SQLite 写入通过唯一的可重入锁 `_SINGLE_WRITER_LOCK` 配合 `BEGIN IMMEDIATE` 事务串行执行，彻底消灭多写者竞争引发的 `SQLITE_BUSY`；
   - **铁律**：文件拷贝、快照归档、外部学术 HTTP 抓取与工具执行子进程**绝对禁止放在写事务锁内**，必须在锁外完成全部重活，再进毫秒级短事务一次性写库落盘。
4. **防双开工作区独占锁（`host.lock`）**：
   - 每个工作区的数据目录位于 `$PLUGIN_DATA/workspaces/<ws_hash>/`，其中工作区哈希按统一算法计算：
     ```text
     ws_hash = sha256(os.path.abspath(workspace_path).lower().encode("utf-8")).hexdigest()[:16]
     ```
   - 当 DSH Desktop 或 `dsh web` 启动编排器时，先在该目录抢占 `host.lock`（记录 PID、实例 ID 与时间戳）；若另一实例正活跃运行同一工作区，则拒绝双写以防数据库撕裂；正常停机后立即释放 `host.lock`。

---

## 第 3 章：跨层契约单一真源、双层门禁哲学与统一配置体系

### 3.1 单一契约源与跨层握手

系统横跨 Python 与 Node.js 两种语言，为彻底防止“Python 改了工具名或必填参数、Node 侧白名单或提示词还在叫旧名字”的割裂，设施工程强制执行**单一真源（Single Source of Truth）**：
1. Python 侧 [`tool_registry.py`](../../greatwall-v6up/core_python/mcp_server/tool_registry.py) 是全部 **8 个标准角色 × 42 个内核窄工具**（`CONTRACTS_SCHEMA_VERSION = "0.4.3"`）的唯一权威定义；
2. 所有工具 Schema 严格遵守 DSH Cordis 兼容的 **JSON Schema 子集**：禁用 `oneOf / anyOf / allOf / $ref`，所有 `array` 类型必须显式声明 `items` 结构；
3. 通过构建脚本 `node dsh_plugin/tools/build_contracts.mjs` 自动同步生成 [`contracts.generated.json`](../../greatwall-v6up/dsh_plugin/lib/contracts.generated.json)，并在插件启动时与 Python 控制面 `control_plane/describe_contracts` 执行启动握手，发现任何工具集或版本漂移立即拒绝启动。

### 3.2 双层门禁哲学：清晰区分「DSH 宿主物理门禁」与「插件业务门禁」

在长程自主科研中，必须把两类性质截然不同的限制彻底分开治理，绝不混为一谈：

#### A. DSH 宿主物理门禁（物理定律，由插件读接口设计静默避开）
DSH 宿主平台本身存在若干物理限制，其中最典型的是：**单次 MCP 工具返回体 `>= 50 KB` 时，宿主会强制触发 Spill 落盘**（把返回 JSON 存成临时文件，迫使模型额外花费轮次分段 `read_file`）；此外还有单会话上下文窗口上限与子进程执行超时。
- **治理原则**：绝不指望模型自己“小心别读超”，而是**在插件的读工具代码层彻底消除大坨单次回执**：
  - 高频导航接口统一控制在安全的 `10–28 KB` 区间（远低于 50 KB 红线，且**永久禁止以静默清空核心语义字段凑字节**）：`pull_lineage(tree) < 10 KB`、`get_library_overview < 12 KB` 不内联综述全文、`get_conference_dossier` 零删减三卡首屏 `< 24 KB`、`get_chronicler_snapshot < 28 KB` 且永不截断 `question_goal_md`；
  - 正文与帖流接口全部做成**有界分页 / 分批精读**（`get_triage_manuscript_and_peers < 28 KB`、`read_conference_posts / read_chronicler_items < 36 KB`、`get_library_entry` 有沙箱角色独立 Clone 仅返 `< 1.5 KB` 大纲）；
  - 沙箱准备接口（`get_blind_verify_sandbox`）只回传沙箱磁盘路径、核心待验命题清单与紧凑索引（`< 15 KB`），完整正文和观测源码已挂在沙箱磁盘目录中供按需查阅，彻底根治 Spill。

#### B. 插件业务门禁（防呆防爆护栏，统一采用「软引导 + 2.5–3x 宽松缓冲 + 单一配置源」）
过去系统里散落着大量写得过紧的业务字数/数量红线（如多写几十个字或附录多出几个数据文件就抛出 `FailClosedError` 打断正常科研），不仅毫无学术收益，反而制造了大量无意义的重试消耗。`v0.4.3` 对全部插件业务门禁建立三条统一铁律：
1. **提示词层负责「高质量软引导」**：在 8 份角色宪章中清晰传达写作目标（例如“开局寄语建议 `<= 600` 字直击重点”“单篇专题综述建议 `1,500–8,000` 字逻辑凝练”）；
2. **代码层仅保留「3–4 倍宽松防爆熔断」**：数据库 `CHECK` 约束与 Python 校验只用于拦截死循环刷屏、空提交或几十 MB 级内存爆炸（例如寄语硬上限 `2,400` 字、微仓库 `about_md` 硬上限 `600` 字、`readme_md` 硬上限 `12,000` 字、单篇专题综述硬上限 `24,000` 字、退修意见单条硬上限 `1,000` 字）；
3. **单一配置源集中收口 + 只读相位时钟豁免**：所有阈值集中在 `core_python/config.json`（代码内兜底默认常数与 `config.json` 100% 同步）；探索者处于宿主持有的只读受控子状态（`REFLECT_37 / HOLIDAY_52 / HANDOFF_SEAL`）时，实时时钟看门狗物理豁免、严禁发 `cancel` 中断当前只读回合，且 `continueAliveAgent` 严格仅提取本轮新增消息切片；大文件/超量纯数据采用“优雅省略 + 清晰位置指引（`OMITTED_LARGE_DATA.md`）”而非硬拒交班。

### 3.3 全局权威运行时配置（`core_python/config.json` 与 Parse 0 多模型异构路由）

所有核心节律、窗口、弹性熔断与会议节拍统一收口在 [`core_python/config.json`](../../greatwall-v6up/core_python/config.json) 中，并在编排器启动时通过 `configureClockThresholds()` 注入 Node 实时时钟：

| 配置类别 | 关键配置项 | 权威默认值 | 含义与作用范围 |
| :--- | :--- | :---: | :--- |
| **认知节律窗口** | `context_window_cap_tokens` | `360000` | 单节点有效窗口上限；真实窗口取 `min(360000, 模型物理窗口)` |
| | `context_reflect_hint_pct` / `context_holiday_pct` / `context_handoff_pct` | `0.37` / `0.62` / `0.85` | 37% 外部专家双镜头反思 / 62% 夜科学漫游 / 85% 清醒交班三档物理水位 |
| **业务弹性熔断** | `max_spawn_guidance_chars`（倡导 / 熔断） | `600` / `2400` | 开局导师战略寄语倡导目标与防爆熔断 |
| | `max_about_chars` / `max_readme_chars`（倡导 / 熔断） | `160/600` · `3000/12000` | 节点微仓库简介与自然散文正文 |
| | `reflection_max_turns` / `reflection_max_chars_per_turn`（倡导 / 熔断） | `3` / `1500 (4000)` | 37% 问诊轮次与每轮发言上限（第 2 拍完整透传不截断） |
| | `max_topic_survey_chars`（倡导 / 熔断） | `8000` / `24000` | 单篇独立专题综述正文上限 |
| **并发与会议** | `default_autonomy_mode` | `"AUTOPILOT"` | 默认全自动模式（研讨会 Pre-flight 物理禁用 `PAUSE_FOR_HUMAN`） |
| | `max_concurrent_workers` / `hard_cap` / `human_reserve_slots` / `max_revise_per_family` | Parse 0 显式入库（硬上限 `10`） | **三桶并发唯一真相源落 `parse0_contract` + `subproblem_runtime_state` + `method_families`**；Parse 0 显式声明并按纯数学守恒 Fail-Closed 校验，零静默砍槽/抬槽 |
| | `wave_conference_mode` / `advisor_count` / `portfolio_advisor_count` / `r1_advisor_timeout_sec` | `"dual_poster_council"` / `2` / `2` / `900` | 默认双场无主席海报学术会 × 三席独立旁观算力制衡局（2 位首轮异步客座理论学者 + 2 位独立旁观算力顾问 + 1 位无状态终裁官；R1 单席宽裕超时与 $\ge 80\%$ 优雅推进） |
| | `wave_conference_branch_multiplier` / `min_completed_nodes` / `trigger_nodes` | `2` / `2` / `null` | 按活跃主攻槽位自然数触发脉冲（`max(min_completed_nodes, active_main_slots * multiplier)`，亦支持显式 `trigger_nodes` 覆写与全树自然休耕直接开会） |
| **多模型异构路由与硬件护栏** | `model_routing`（`parse0_contract.model_routing_json` 优先覆盖） | `enabled: false`（模板开箱零副作用） | 支持 **6 种正交策略**（`FIXED_BY_ROLE / UNIFORM_RANDOM / WEIGHTED_RANDOM / CONDITIONAL_HETEROGENEOUS / PER_FAMILY_STICKY / ROUND_ROBIN`，其中 `UNIFORM_RANDOM` 在健康候选池内严格等概率无条件抽样，反同构避让专属 `CONDITIONAL_HETEROGENEOUS`），Parse 0 声明或运行期 `chief_operate(set_model_routing)` 热修改；启动核验线上可用模型、跨物理窗口自适应时钟（128k–1M）、节点出生固化至 `lineage_nodes.assigned_model_json` 防 `resume` 漂移；`role_model_overrides` 回归 `{}` 仅作兼容回退 |
| | `transient_retry_delays_sec` / `job_object_process_mem_mb` | `[15, 30, 60]` / `3584` | 网络 `TRANSPORT` 瞬断进退避重连绝不误杀节点进崩溃抢救；Windows 双路内存护栏（`isolated_runner` 内置 Win32 `Job Object` + `dsh_plugin` 守护进程/桌面端受管内存守卫） |

- **幂等能力挂载（`capability_mount.js` + `agent_session_host.js`）**：无论是首次 `create` 还是从磁盘 `resume` 既有会话，宿主都会提前在 `_setupHandledAgentIds` 与 `MOUNTED_AGENT_CTXS (WeakSet)` 中登记归属，阻止全局监听器抢跑重复注入提示词或重复注册 MCP 工具。

---

## 第 4 章：会话生命周期、纪元栅栏与温和退场机制

### 4.1 各类角色的会话托管模式

| 角色类型 | 会话 ID 规范 | 托管方式与生命周期 |
| :--- | :--- | :--- |
| **常驻总控 `gw_chief`** | `gw-chief-<ws_hash>` | 常驻侧栏长会话，跨重启自动 `resume`，负责接听人类自然语言指令 |
| **探索者 `explorer`** | `gw-exp-<node_id>`<br>*(参会只读 Fork：`gw-fork-...`)* | 与单代节点 1:1 绑定；独立拆分 `explorer.md`（主线/预备队 `0%→37%→62% 双拍→85% 双拍`）与 `reviser.md`（盲审退修纯叶子轻快修完即交班）；封存后先 `handle.dispose()` 再 `archiveSession()`；召开双场海报学术会时由 `session_fork.js` 对封存会话做零污染只读 `Fork`（不扰后台新代，散场即销毁临时 Fork） |
| **伴随导师 `lineage_companion`** | `gw-comp-<node_id>` | 与单代节点 1:1 绑定，严格禁止跨代复用（防认知污染）；顶部永久固定精简 `lineage_companion.md` 保住 95%+ KV Cache，3 份阶段任务书（`PRE_SPAWN / REFLECT_37 / HANDOFF`）作为首轮 `User Message` 追加；全年 0 会议工具 |
| **宏观治理只读沙箱角色** (`conference_advisor` / `portfolio_advisor` / `portfolio_adjudicator` / 兼容 `conference_chair`) | `gw-adv-<cid>-s<1\|2>-<aid>`<br>`gw-council-<cid>-<aid>`<br>`gw-chair-<cid>-adjudicator` | 共享 `greatwall-db-only` 只读沙箱预设与外置只读工作区 `conference_sandboxes/<conf_id>/`（挂载只读 `inputs/`、`.greatwall_lineage/` 全量演化树投影与原生 `read/glob/grep`），由宿主按阶段精确裁剪工具子集；每场独立、散会即归档 |
| **无状态治理角色** (`library_verifier` / `library_chronicler` / `external_surveyor` / `works_engineer`) | 按工作区短哈希 + 审稿/综述/工单 ID 现建一次性会话（如 `gw_ver_<wsTag>_<reviewId>`、`gw-chron-<cid>-s1min`） | 每单新建干净空白会话（特别地，颠倒双盲审的 Stage 1 与 Stage 2 强制分属**两个完全独立的空白会话**且带工作区哈希防跨区碰撞；双场中间两份纪要由同一 `gw-chron-<cid>-s1min` 会话两步接力），用完立即销毁并归档 |

### 4.2 纪元栅栏（`epoch_id`）

当人类通过 `ADVANCE_EPOCH` 发起跨纪元大重构（重置探索森林并归档旧纪元至 `epoch_archives`）时，`parse0_contract.epoch_id` 递增。数据库触发器 `trg_lineage_session_epoch` 自动为新建节点打上最新纪元编号；任何残存的旧纪元会话若再发出写请求，会被内核立即拦截返回 `ERR_STALE_EPOCH`，并在重新打开时强制降级为只读档案视图。

### 4.3 温和退场四前缀与防“冻成木乃伊”状态机

在多学派动态治理中，研讨会或人类总控随时可能对某棵学派树执行休眠、缩编、剪枝或归档。设施工程严格禁止直接杀进程丢弃在途工作，而是规定了统一的**温和退场四前缀协议（`GENTLE_EXIT_PREFIXES`）**：

- `HIBERNATED_BY_WAVE_CONFERENCE`（研讨会休眠让槽）
- `DRAINED_BY_SLOT_REDUCTION`（调低树配额 `slot_quota` 触发多余在途铲子缩编）
- `PRUNED_BY_WAVE_CONFERENCE`（研讨会定点剪枝 `PRUNE_BRANCH_TIP`）
- `ARCHIVED_BY_WAVE_CONFERENCE`（研讨会永久归档学派树 `ARCHIVE_FAMILY`）

```mermaid
stateDiagram-v2
    [*] --> AUTO_RUNNING: 节点派发启动
    AUTO_RUNNING --> DRAIN_AFTER_TURN: 研讨会/总控写入温和退场标记<br/>(control_state=DRAIN_AFTER_TURN + 四前缀 reason)
    DRAIN_AFTER_TURN --> EXPLORER_WILL: 探索者自然结束当前回合<br/>宿主识别四前缀，绝不当普通暂停丢弃
    EXPLORER_WILL --> HANDOFF_SEAL: 探索者切只读完成亲笔总结<br/>移交伴随导师封装节点微仓库
    HANDOFF_SEAL --> SEALED_RELEASED: 伴随 submit_node_handoff 落库<br/>释放运行槽位并归档会话
    DRAIN_AFTER_TURN --> HIBERNATED: 若进程已崩溃/跨迁移重启无活会话<br/>recover_runtime_slots 自动回收转 HIBERNATED 释槽
```

> **双重保护价值**：在线运行时，已经消耗数十万 Token 的在途探索者能完整把实验事实、观测收据与失败教训封存进微仓库（零浪费）；而在跨机迁移、异常断电或检查点回档时，没有活会话对应的孤儿 `DRAIN_AFTER_TURN` 节点又会被 `recover_runtime_slots` 自动转成 `HIBERNATED` 释放槽位，绝不会堵死后续新树的派发。

---

## 第 5 章：物理隔离存储与双向目录沙箱守卫

### 5.1 工作区内外资产物理分离布局

所有不可被探索者篡改的“平台真相与隔离资产”全部存储在科研工作区目录**之外**的 `$PLUGIN_DATA/workspaces/<ws_hash>/` 中：

```text
<workspace_root>/                              # 科研工作区（人类与总控可读）
├── inputs/                                    # 原始公开输入数据（对探索者只读）
├── evaluators/                                # 自造科研仪器、共享代码库与插件适配脚本（仅 works_engineer 可写）
├── works_bench/                               # 仪器工程师物理隔离工作台（自动只读投影 ./inputs/，零跨目录触碰 worktrees/）
├── .greatwall_runtime/                        # 无头守护进程本地运行态（provider_cooldowns.json / acp_sessions.json / traces/ / neutral_cwd/）
├── skills/                                    # 历史共享工具只读兼容目录（v0.4.3 起共享工具统一走 instruments 注册）
└── worktrees/<node_id>/                       # 每个探索节点完全独立的可写工作台（除 inputs/ 外全可自由读写）
    ├── inputs/                                # [只读] 公开题面、输入数据与仪器手册挂载
    ├── .greatwall_donors/<nid>/               # [本地可写 Clone] 伴随 PRE_SPAWN 预备或探索者自拉的历史节点微仓库（独立 Copy，远端原件不可变）
    └── .greatwall_library/<ID>/               # [本地可写 Clone] 显式 Pull 独立拷贝的公共馆藏（L3 胶囊 / SURVEY / L2 / R / INST，远端原件不可变）

$PLUGIN_DATA/workspaces/<ws_hash>/             # 外置隔离资产区（探索者物理禁触）
├── greatwall.db                               # SQLite WAL 唯一状态真源
├── host.lock                                  # 防双开独占锁
├── epoch_telemetry_summary.json               # 轻量运行态遥测
├── snapshots/<node_id>/                       # 经伴随导师自主 Push 铸造的不可变节点微仓库（含伴随选定资产 + 唯一 README.md，超大纯数据物理防爆优雅省略）
├── eval_artifacts/<obs_id>/                   # 观测瞬间冻结代码快照 + 原始输出产物/图表附件
├── instrument_snapshots/<inst_id>/v<N>/       # 历史仪器/工具版本冻结快照
├── _hidden_calibrations/                      # 隐藏校准/回归用例集（全院除工造司外禁读）
├── library_capsules/<L3-ID>/                  # 已录用中央典藏不可变论文胶囊
├── blind_sandboxes/blind_sandbox_<rev_id>/    # 一次性双区盲审沙箱 (submission/ 只读 + reviewer_scratch/ 可写)
├── conference_sandboxes/<conf_id>/            # 研讨会主席专属只读工作区 (inputs/ + 按需只读 Clone 的 .greatwall_donors/ 与 .greatwall_library/)
└── frozen_deliveries/<delivery_id>/           # Stage 3 外部不可变终稿冻结包
```

### 5.2 双向沙箱守卫的六条物理铁律（`read_isolated_sandbox.js`）

本节六条描述 DSH 的调用拦截。无头多 Harness 模式不再复制脆弱的正则命令守卫，而是由唯一真相源 `RoleViewSpec`（`contracts.py`）向各家防腐适配器映射确定性视图边界：OpenCode 允许承载 MCP 的 `execute`，按 `RoleViewSpec` 禁用原生写/读/网操作并同步至权限回调（仅对 `works_engineer` 放行 `external_directory`）；Codex 按 `NONE / READONLY / WORKSPACE_RW` 分别执行全拒、OS 级 `readOnly` 沙箱 + 原生 AST `commandActions` 读放行/写硬拒，以及 `approvalPolicy="never" + danger-full-access`（根治 Windows 沙箱静默拒写）；Antigravity 由官方 `PreToolUse` 钩子实时执行 0ms 读写锁。两者均不靠网关清单声称进程无法读取宿主目录——科研工作区与数据目录必须放在平台源码仓库之外（`gw start` 会在误落入源码子树时发出警告），任何一次读到上级项目的复验须单列并换干净环境复查。

**如何读无头超时与活跃度看门狗**。无头模式全面回归原版 DSH 极简哲学，由 `core_python/runtime/liveness.py` 统一实行单根流式静止看门狗（`idle_timeout_sec = 420.0` 秒，即 7 分钟）：只要流式通道持续收到思考片段、正文增量、工具启停事件，或当前存在未闭合的在途工具（如隔离评测、长耗时脚本或 MCP 调用），静止计时器即自动清零续命，绝不凭固定短墙钟误杀正在深入推理的科研会话；长探索依靠 `37% / 62% / 85%` 认知上下文水位自然收口（百分比衡量上下文占用，不能换算为分钟）。全院唯一的显式宽裕时间护栏是双场海报会 R1 仅针对外聘客座学者设置的 `900s`（`ADVISOR_R1_GRACE_WAIT_SEC`）长尾宽裕推进机制，用于在个别客座学者卡顿而其余席位已交齐 $\ge 80\%$ 时稳健推进会议。

检查故障时先核对建会、模型绑定与 `RoleViewSpec`，再看 `.greatwall_runtime/traces/` 最后一次本会话有效事件、未闭合工具、取消原因与 `turn_signals` 落库验收记录。审稿或会议发言若在回复阶段断流，先查 DB 队列与已发帖账本，避免重复派发。


每当受管 Agent 发起原生文件工具（`read / glob / grep / write / edit`）或 Shell 工具调用前，宿主拦截器 `createSandboxCallEvaluator` 在执行前完成静态与规范化路径判定：

1. **缺省路径与 `node_id` 自动锚定 + `fs.realpathSync` 规范化防逃逸**：
   - 若探索者或盲审官调用 `read / glob / grep` 未传路径、传 `.`，或误传工作区根目录 `<workspace_root>`，守卫自动将其安全重定向到其所属的 `worktrees/<node_id>/` 或 `blind_sandbox_<rev_id>/`；宿主对探索者/伴随调用 Schema 含 `node_id` 的 MCP 工具缺省自动注入当前 `nodeId`；
   - 所有路径经 `fs.realpathSync` 展开真实物理路径并逐段校验，彻底封堵符号链接穿透与 `..` 路径穿越（同时修正 UNC 路径正则不误杀 LaTeX 双反斜杠 `\\hat\r` 与正文省略号 `...`）。
2. **精准区分“防作弊官方只读区”与“本地自由可写 Clone 副本”**：
   - 仅对真正不可篡改的三类边界实施物理只读保护：外置 `$PLUGIN_DATA/` 原件、官方公开数据与仪器手册 `inputs/`、以及 Stage 2 盲审沙箱的 `submission/`；
   - 探索者拉取到工作树内的 `.greatwall_donors/<nid>/` 与 `.greatwall_library/<ID>/` 均采用**独立普通拷贝（Copy）且本地完全可写**——探索者可在本地自由运行、改参、魔改或删除，绝不影响远端不可变原件与其他节点，彻底告别同卷硬链接权限连坐与多余抽屉只读拦截；
   - Shell 守卫通过 `isShellMutatingReadonlyDir()` 守住 `inputs/`（探索者）与 `submission/`（盲审官），允许从只读目录读取或拷贝至合法可写区，同时拦截以只读目录为写入/删除/移动目标的操作，不误伤箭头/比较符号（`=>`、`->`、`>=`）。
3. **放行学术论文撰写，拦截根目录过程公文**：
   - 允许探索者在 `papers/<slug>/` 内自由编写 `paper.md`、`CAPSULE_API.md` 与附录，但禁止在根目录散落 `HANDOFF*.md`、`*_AUDIT.md` 等过程公文污染工作树（`NO_MD_DOSSIER_POLICY` 精准校验仅拦截写入，绝不误杀含 `*.md` 的纯读复合 Shell 命令）。
4. **阶段动态只读锁、粗粒度相位提示与夜科学动态挂载**：
   - 宿主在工具回执 `state_snapshot.clock_band` 与每次续推提示中向探索者展示粗粒度研究节律相位（废除精确小数催命横幅），并设临近交班带安全阀（实时透出 `pressurePct`，仅当水位 $\ge 82\%$ 且连续 2 轮零工具输出时和平切入遗嘱回合，0%–81% 深耕纪律不松动）；
   - `submit_holiday_bet` 在 `0%–62%`、常规研究期及 62% 双拍脱锚绿洲首拍（`HOLIDAY_BUFFER`）物理隐藏，仅在进入 Turn 2（`HOLIDAY_52`）时由宿主动态挂载，落盘即自动卸载；
   - 当探索者进入 `37%` 元反思问诊（`REFLECT_37`）、`62%` 双拍夜科学（`HOLIDAY_BUFFER → HOLIDAY_52`）或 `85%` 双拍传灯交班（`HANDOFF_SEAL`）时，宿主实时将该会话切换为只读态，物理拦截一切写文件、Shell 执行与隔离工具调用，同时实时时钟看门狗物理豁免只读相位，严禁误杀正在写遗嘱的会话。
5. **`gw_chief` 全景只读审码与 `conference_chair` 专属只读工作区边界**：
   - 允许 `gw_chief` 只读查阅工作区代码及外置的 `library_capsules/`、`snapshots/`、`eval_artifacts/`、`frozen_deliveries/`，同时物理剥夺其写工具与 Shell，并禁读 `greatwall.db`、`_hidden_calibrations/` 与 `blind_sandboxes/`；
   - `conference_chair`（承载客座学者与三席算力官）配备外置专属只读工作区 `conference_sandboxes/<conf_id>/`（含只读公开题面 `inputs/`）与原生只读工具 `read / glob / grep`（零写、零终端、零 push），可通过统一的 `pull_lineage(checkout)` 与 `get_library_entry` 将任意封存节点与馆藏只读克隆到 `.greatwall_donors/` 与 `.greatwall_library/` 中直接核查源码与正文；一线探索者参会时则由宿主对其已封存原本体会话在原只读工作树内做无损只读 `Fork`（伴随导师的老版参会权已彻底退役，专注 0%/37%/85% 树内传承与封存）。
6. **唯一联网角色物理断内网**：
   - 仅 `external_surveyor` 允许联网（专用学术引擎 `query_academic_sources` + 原生 `web_search / web_fetch` 开放文献检索），物理剥夺其一切本地文件读写与 Shell 工具，从根本上杜绝院内私有数据外泄或混入外部文献卡。

---

## 第 6 章：事务后 Outbox、三通道算力槽位账本与故障恢复

### 6.1 持久化事务后 Outbox（`runtime_effects`）

Python 内核修改数据库后，不在写事务内直接跨进程拉起或取消会话，而是采用 **Transactional Outbox** 模式：
- 在同一 SQLite 写事务内，将需要宿主执行的异步副作用写入 `runtime_effects` 表（带唯一去重键 `effect_key` 与世代号 `target_generation`）；
- Node.js 侧 `effects_consumer.js` 以 **60 秒租约（`lease_expires_at`）** 并发认领并执行副作用，完成后置 `DONE`；若宿主在中途崩溃重启，租约到期后自动被新实例重新认领续跑，实现崩溃零撕裂。

核心 Outbox 事件类型包括：
- `SPAWN_NODE_PAIR`：拉起新探索者 × 伴随导师节点对；
- `DRAIN_NODE` / `CANCEL_SESSION`：向指定在途节点下达温和退场或紧急取消信号；
- `DELIVER_BRANCH_NOTE`：将人类导师便签或“共同祖先证伪实时预警”投递到目标在途节点（载荷统一为 `{note_id, note_md}`）；
- `WAKE_BLOCKED_BRANCH`：承重悬赏引理 `open_lemma_gaps` 被新 `CORE L3` 核销后，走正门前沿队列唤醒此前挂起的分支；
- `RUN_TOPIC_SURVEY`（兼容别名 `REFRESH_ARCHIVE_MAP`）：研讨会结案或收到按需专题综述申请后，异步拉起断网 `library_chronicler` 撰写或迭代对应专题综述，并在综述落盘的同一事务内幂等关闭对应 Outbox 任务（根治异常重启重复编纂）；
- `RUN_WAVE_CONFERENCE`：启动或断点续跑双场海报会，旧库兼容双大区模式。

### 6.2 三通道算力调度：总预备队槽位与退修纯叶子彻底解耦

系统用确定性槽位账本（`operator_runtime_slots` + `method_families.slot_quota` + `WorkerSlotAllocator`）管理并发算力，**清晰分离“算力调度槽位”与“任务演化语义”**，设立三条互不挤占的物理通道：

| 算力通道 | 容量与守恒律 | 承担职责 | 运行节点是否受“纯叶子”限制？ |
| :--- | :--- | :--- | :--- |
| **1. 主线研究槽** | **Parse 0 全显式三桶入库**：单题满足 `0 <= sum(slot_quota) <= max_active_branches[q] <= max_concurrent_workers <= hard_cap`（多题允许 `sum_q(max_active_branches[q]) >= max_concurrent_workers` 共享总池；缺参或违背不等式 Fail-Closed 报错，零暗扣/静默砍抬槽） | 承载各活跃学派树的常规并发探索、深挖与跨树合体 | **否（一等公民科研节点）**：完整执行 `0%→37%→62%→85%`，自由交班、自由派生前沿与分支 |
| **2. 总预备队 / 突发算力槽（Reserve Slot）** | Parse 0 显式 `human_reserve_slots` 落 `parse0_contract`（**Python 侧 `count_active_shovels_*`、`OCCUPIED_BRANCHES` 与 Node 侧 `WorkerSlotAllocator` 全链路一致排除 `is_human_reserve = 1`**，绝不暗中挤占主线配额，且 `SET_TREE_SLOTS` 缩编物理豁免） | 承担**突发高优算力需求**——例如人类 PI 通过 `gw_chief` 临时点穴验证某个新想法（`chief_seed_branch` / `HUMAN_SEEDED`）、紧急加急探索或人类介入恢复节点，无需干等主线腾槽即可立即点火 | **否（绝对一等公民科研节点）**：完全自由探索、自由交班、自由在谱系树上生长分支与投稿，并携带显式身份标签出席研讨会 |
| **3. 按需退修短槽** | Parse 0 显式 `max_revise_per_family` 落 `parse0_contract`（不挤占主线 `slot_quota`，且 **`SET_TREE_SLOTS` 缩编物理豁免 `is_revise_leaf = 1`**） | 专门承载盲审 Stage 2 退修轨【修 `FIX`】与沉船【捞 `SALVAGE`】（`lead_kind = 'REVISE_MANUSCRIPT'`） | **纯叶子限制仅绑定在 `REVISE_MANUSCRIPT` 任务本身**：跳过 `PRE_SPAWN` 与 `37%/62%/85%` 强刷、绝不派生新主线前沿或入席研讨会，修/捞完后由极简收尾伴随核对重投并自然封存 |

> **为什么必须明确解耦“预备队槽位”与“退修纯叶子”？** 预备队槽位是实验室应对人类临时加急验证或突发灵感的总机动兵力，理应自由生长、产出完整谱系成果；而盲审退修任务（`REVISE_MANUSCRIPT`）的目标只是精准消解红队指出的 1–3 条硬伤并把稿件重投回 Stage 2，将其任务语义限定为纯叶子既防止退修补丁污染主线演化树，又绝不束缚预备队槽位的科研自由度。

### 6.3 孤儿槽位回收与饥饿树优先公平轮询

- **启动/循环级孤儿回收（`recover_runtime_slots`）**：编排器启动或恢复时，向 Python 内核上报当前进程内真实存活的 `live_node_ids`。内核在同一事务中既清理过期的 `operator_runtime_slots`，也将所有不在 `live_node_ids` 中且卡在 `DRAIN_AFTER_TURN / DRAIN_AFTER_HANDOFF` 状态的孤儿节点自动转为 `HIBERNATED`；同时活跃分支计数统一排除 `HIBERNATED / HUMAN_ACTIVE / DRAIN_AFTER_TURN / DRAIN_AFTER_HANDOFF` 与 `is_pruned = 1` 节点，确保检查点迁移或崩溃重启后不会出现“僵尸节点堵死空槽”。
- **饥饿树优先公平轮询（`reconcile_tree_frontier_spawns`）**：当子题尚有空余主线名额且多棵活跃树均有 `slot_quota > 0` 与待挖前沿时，调度器按“当前在跑铲子数最少 → 配额占比最低 → 建树时间最早”排序轮询派发，确保研讨会新开或唤醒的学派树第一时间拿到启动名额，不被早期老树垄断。

---

## 第 7 章：人机协同总控平面（`gw_chief`、权限边界与只读指挥舱）

### 7.1 `gw_chief` 的双重纪律：数据面绝对禁区 × 控制面“紧急直执 / 常规先议后行”

常驻总控 `gw_chief` 是人类 PI 面向整座科研系统的唯一对话入口：
- **三层防失忆上下文**：① 树感知动态置顶锚点卡（随子题规模自适应 `400–1200` 字，始终呈现自主档位、各题状态、学派森林与待办）；② `chief_read` UTF-16 分页只读阅读器（可分页精读契约、纯净 Markdown 子题看板、任意专题综述 `survey/<survey_id>`、节点微仓库 `node/<id>/(readme|summary|transcript)`、外置论文胶囊、科研工具手册 `INST:<id>`、研讨会公报与看板原文）；③ `chief_trace_entity` 九类强外键实体下钻查账（`question / family / node / review / entry / conference / proposal / gap / obs`）。
- **操作纪律分层**：
  1. **只读巡检、查账与预演**：无需人类确认，直接调用 `chief_get_overview_snapshot`、`chief_trace_entity`、`chief_read`、`chief_preview_impact` 与只读 `read/glob/grep` 审码汇报；
  2. **紧急止血或人类明确下达的具体单点指令**：可携当面人类授权（`human_rpc_id`）直接调用 `chief_operate`、`chief_send_branch_note`、`chief_seed_branch`（动用总预备队槽位立即点火）、`request_topic_survey` 落地，并写入四态诚实回执 `operation_receipts`（`SETTLED / DRAINING / PARTIAL_FAILED / SUPERSEDED`）；
  3. **宽泛方向调整、大规模调槽、群发便签、改题改判据、更改研讨会议程或跨纪元重置**：严格遵循 **Plan-First（先议后行）**——先用 `chief_preview_impact` 推演影响面，向人类清晰呈现执行方案与默认规则，待人类明确批准后再提交落盘或经 `chief_propose_control_action` 呈送带 `Executive Diff` 的审批卡。
- **`AUTOPILOT` 硬契约与人类收敛硬门禁**：在默认全自动模式下，常规研讨会公报物理禁止用 `PAUSE_FOR_HUMAN` 无故挂起全院停摆；若出现题面口径歧义或重大战略权衡，统一记入 `compliance_alerts` 与 `human_review_notes_md`，由 `gw_chief` 汇总呈报给人类做 $O(1)$ 前向纠偏；**但凡公报拟宣布子题收敛结题（包含 `CONVERGE_SUBPROBLEM` 动作，无论是 `CONVERGE_FULL_COMPOSITE` 还是 `CONVERGE_SATURATED`），哪怕处于 `AUTOPILOT` 模式也一律强制挂起为 `PENDING_HUMAN_APPROVAL`**，暂停该子题派单省算力并推送高优 `Executive Diff` 等人类 PI 亲自拍板（批准进 Stage 3 或带补丁打回继续深挖），绝不在无人类在场时擅自关灯结题！人类也可随时直连单个子节点做局部指导（改码后交还前必经 SHA-256 指纹对账，越界全局诉求由探索者调 `handback_to_chief` 原样转回 `gw_chief`）。

### 7.2 右侧只读指挥舱（`dsh_plugin/client_src/`）

指挥舱采用零第三方 UI 依赖的纯 DSH 主题令牌组件，分为三大只读视图：
1. **三问与信号灯视图（`ThreeQuestionsView`）**：呈现各子题进度、Token 账本、串行解锁状态、路灯警告灯、饱和参考灯与主线/预备队/退修槽位分布；
2. **馆藏与专题综述公报视图（`LivingSurveyView`）**：呈现纯净三书架（`CORE L3` / `L2` / `[R###]`）、多篇可切换精读的专题综述（`SURVEY-###`）、可用科研工具与社区插件名录以及历次《研讨会公报》；
3. **学派树与类 GitHub 节点微仓库抽屉（`BranchDetailDrawer`）**：以多叉演化树形态展示各学派及其节点，点击任意节点即展开其客观徽章栏（`CORE L3` / `Tree-Verified` / 关键结论摘要）、`#topics` 标签、一句话 `About`、导师寄语、自然散文 `README.md`、探索者亲笔总结、盲审回执与可复用 `Packages` 清单。

---

## 第 8 章：源码模块映射与 `v0.5.0` 代码对齐清单

### 8.1 设施工程核心源码锚点

| 职责域 | 精确源码文件 | 核心入口 / 关键对象 |
| :--- | :--- | :--- |
| **Python 并发入口与单写者底座** | `core_python/mcp_server/greatwall_core_mcp.py`<br>`core_python/mcp_server/db_runtime.py`<br>`core_python/mcp_server/control_plane_dispatch.py` | `fast_pool / compute_pool`、`$/cancelRequest`、`_SINGLE_WRITER_LOCK`、`open_ro_connection`、`rw_immediate_tx` |
| **独立无头 Python 守护进程与跨平台编排引擎** | `core_python/daemon/loop.py`<br>`core_python/daemon/worker_slots.py`<br>`core_python/daemon/cli.py`<br>`core_python/daemon/chief_mcp_server.py`<br>`core_python/daemon/control_api.py`<br>`core_python/daemon/driver_router.py`<br>`core_python/daemon/prompt_builders.py`<br>`core_python/daemon/explorer_runner.py`<br>`core_python/daemon/governance_runner.py`<br>`core_python/daemon/conference_prompts.py`<br>`core_python/daemon/conference_runner.py`<br>`core_python/daemon/effects_consumer.py`<br>`core_python/daemon/process_supervisor.py`<br>`core_python/daemon/memory_guard.py`<br>`core_python/daemon/usage_cooldown.py`<br>`core_python/daemon/telemetry.py` | `GreatWallDaemon`、`WorkerSlotAllocator`（三桶动态算力 + 指数退避熔断 + 真实研讨会指纹）、`ChiefStdioMcpServer`（`gw mcp-chief` 含 `chief_get_node_recent_activity`）、`LocalControlApiServer`、`MultiHarnessRouter`（唯一消费 `RoleViewSpec` + 实时 DB 异构路由 + 全院反同构避让）、`ExplorerLifecycleRunner`（1:1 零缩水 0%/37%/62%/85% 全程只读传灯）、`GovernanceRunner`（双盲审 S1/S2 互斥 + 双路径综述 + Stage 3 终签）、`WaveConferenceRunner`（单幕权威推进 + 两步 `publish_topic_survey` 双纪要 + 三席真并发制衡）、`OutboxEffectsConsumer` |
| **唯一视图契约、动态 MCP 网关与四家防腐适配器** | `core_python/mcp_server/session_mcp_gateway.py`<br>`core_python/runtime/contracts.py`<br>`core_python/runtime/liveness.py`<br>`core_python/runtime/env_probe.py`<br>`core_python/runtime/sanitizers.py`<br>`core_python/runtime/session_store.py`<br>`core_python/runtime/adapters/antigravity/`<br>`core_python/runtime/adapters/opencode/`<br>`core_python/runtime/adapters/codex/`<br>`core_python/runtime/adapters/claude/`<br>`core_python/runtime/trace_projection.py`<br>`core_python/runtime/auth_manager.py`<br>`core_python/runtime/hardening.py`<br>`core_python/runtime/cli_doctor.py` | `RoleViewSpec` / `resolve_role_view` / `HarnessSessionDriver` 唯一 7 方法契约、`TurnLivenessPolicy` / `TurnLivenessTracker`（全院唯一 420s 静止看门狗）、`SessionMcpGateway`（`register_session_from_view` + `declared_only_tools` + `turn_signals` 验收）、四家独立防腐适配器（`AntigravityDriver` / `OpenCodeServeDriver` / `CodexAppServerDriver` / `ClaudeSdkDriver`）与向后兼容薄门面、`FactLogEdgeRecorder` |
| **单一契约源与跨层同步** | `core_python/mcp_server/tool_registry.py`<br>`dsh_plugin/tools/build_contracts.mjs`<br>`dsh_plugin/lib/contracts.generated.json` | `TOOL_SPECS`、`ALLOWED_TOOLS_BY_ROLE`（8 角色）、`CONTRACTS_SCHEMA_VERSION` |
| **总控操作、回执与槽位回收** | `core_python/mcp_server/control_plane/operator_ops.py`<br>`core_python/mcp_server/control_plane/operator_ops_helpers.py`<br>`core_python/mcp_server/control_plane/operator_policy.py`<br>`core_python/mcp_server/tools_chief.py` | `recover_runtime_slots`、`OCCUPIED_BRANCHES`、`effective_policy`、`chief_operate`、`chief_read`、`chief_trace_entity` |
| **事务后 Outbox、槽位与 UI 投影** | `core_python/mcp_server/control_plane/effects_outbox.py`<br>`core_python/mcp_server/control_plane/ui_projection.py`<br>`dsh_plugin/lib/runtime/effects_consumer.js`<br>`dsh_plugin/lib/runtime/worker_slots.js` | `enqueue_runtime_effect`、60 秒租约认领与消费、`WorkerSlotAllocator`、`ui_inspector` |
| **DSH 会话宿主、端口抽象与沙箱守卫** | `dsh_plugin/lib/orchestrator/runtime_port.js`<br>`dsh_plugin/lib/agent_session_host.js`<br>`dsh_plugin/lib/host/model_routing.js`<br>`dsh_plugin/lib/host/session_fork.js`<br>`core_python/mcp_server/control_plane/model_routing.py`<br>`dsh_plugin/lib/host/session_registry_ops.js`<br>`dsh_plugin/lib/host/capability_mount.js`<br>`dsh_plugin/lib/clock_and_turn_gap.js`<br>`dsh_plugin/lib/read_isolated_sandbox.js`<br>`dsh_plugin/lib/runtime/transient_retry.js` | `createDshRuntimePort`、`resolveHostSessionModelAndWindow`、`computeEffectiveWindow`、`forkSealedExplorerSessionForConference`、`attachAndNameSessionOp`、`MOUNTED_AGENT_CTXS`、`GENTLE_EXIT_PREFIXES`、`configureClockThresholds`、`isShellMutatingReadonlyDir`、`createSandboxCallEvaluator` |
| **控制服务、路由与指挥舱前端** | `dsh_plugin/lib/control_service.js`<br>`dsh_plugin/lib/console_routes.js`<br>`dsh_plugin/client_src/` | `host.lock`、`getOrCreateReadonlyBridge`、`GreatwallConsoleBody` |

### 8.2 现行代码基线与 `v0.5.0-alpha.3` 诚实对齐清单

> [!NOTE]
> **现行 `v0.5.0-alpha.3` 已完成代码对齐与待真机压测边界**：
> 1. **已完成代码对齐、R1 11 小时实测热修与全仓提示词重铸**：
>    - **防腐架构收口**：确立 `contracts.py`（唯一 `RoleViewSpec` + 7 方法 `HarnessSessionDriver`）与 `liveness.py`（全院唯一 420s 流式静止看门狗，彻底移除整轮短墙钟与退役双轨 `driver.py / session_interface.py`），并将 Antigravity / OpenCode / Codex / Claude 四家驱动与去污启动器物理分家至 `core_python/runtime/adapters/<harness>/`；物理退役伴随导师的老版参会权（全年 10 工具、0 会议工具）；
>    - **顶层科研灵魂 1:1 零缩水还原与 4 层提示词重铸**：纯 Python 无头编排栈（`core_python/daemon/`）已与原版 DSH 顶层设计全面对齐；并在 `v0.5.0-alpha.3` 完成全仓 15 份角色宪章、3 份伴随阶段任务书、30 条夜科学题库（27+3）、11 维元反思题库（`S01–S11`）、全部微/中/宏观运行时消息与 42 个 MCP 工具 Schema 描述的重铸——彻底实行「上篇朴素科研品味（0 工具名 / 0 大字报横幅 / 0 硬命令墙）× 下篇客观物理边界与工具心智地图」物理二分，清零 v0.4.0 考古黑话与 2 处赛题特定词泄漏；
>    - **R1 11 小时四家大杯通宵实测热修与工业护航**：经 Antigravity Neon + Codex 6.2 Sol + OpenCode DSF + Step-5 长程大杯实战淬炼并落库热修——跨重启持久化冷却账本 `provider_cooldowns.json` 与派发前拦截已冷却绑定模型、`UNIFORM_RANDOM` 回归纯无条件等概率随机、探索者只读相位核心工具静态 Schema 双锁保 KV Cache 与防客户端缓存丢工具、Codex `WORKSPACE_RW` 根治 Windows 沙箱静默拒写及归档线程 `thread/unarchive` 自动恢复；叠加统一 `host.lock`、Win32 Job Object + PID 三元组零误杀收割、后台 WAL 检查点、4GB 内存护栏、Antigravity `-32602` 重试与 Claude 显式 `ANTHROPIC_API_KEY` 强制阻断，均已由 **Python 109 项（108 passed, 1 skipped）+ Node 95/95** 全量自动化回归钉死；
> 2. **待开展的后续长程对照与演进边界**：
>    - 需在 `v0.5.0-alpha.3` 重铸后的新提示词体系上开展新一轮跨学科等预算对照与过程显微镜抽检，定量评估新品味宪章对 37% 反思、62% 夜科学、双盲审与双场海报会的实际改善；
>    - 由持有效 `ANTHROPIC_API_KEY` 的协作者补齐 Claude 原生驱动的真机长跑认证；按需提供可选的容器级强隔离后端（Docker / WSL2 / OpenSandbox），并在内核与无头编排经受住更多跨领域长程检验后再围绕科研决策流重构独立工作台 UI。
