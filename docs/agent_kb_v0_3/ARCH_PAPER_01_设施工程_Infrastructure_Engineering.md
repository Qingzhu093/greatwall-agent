# GreatWall Agent 设施工程架构说明（Infrastructure Engineering）

> **适用版本**：GreatWall Agent `v0.3.4`  
> **文档定位**：本文面向系统架构师与开源协作者，从零前提视角系统拆解 GreatWall Agent 的**设施工程（Infrastructure Engineering）**。设施工程是整座科研系统的运行底座与**人机协同控制中枢**：向内，它用确定性代码管理跨进程通信、单写者并发事务、会话生命周期、双向目录沙箱隔离与故障恢复；向外，它通过视野与权限全面升级的常驻总控会话（`gw_chief`）、多游标树置顶锚点卡、Executive Diff 审批卡与右侧「树森林 · 论文胶囊 · 公报」工作台，把高并发后台的运行态转化为丝滑、高信噪比的人机科研协作体验。

---

## 1. 设施工程要解决哪些实际问题？

当系统在一台机器上同时运行多个大模型会话，让它们连续十余小时在多棵学派谱系树上并行推导、写代码、跑隔离评测并召开跨树同行研讨会，同时允许人类首席科学家（PI）随时介入点拨、调整路线或手改代码时，系统必须解决七类核心工程与人机工效难题：

1. **数据库状态与后台进程脱节（状态撕裂）**：若编排器一边改数据库一边直接调异步接口启停会话，中途遇断网或重启就会造成“数据库记已停、进程仍在空烧额度”或“会话已死、并发槽位永久占死”。
2. **辅助会话常驻内存浪费与跨轮串库**：伴随助手、会议主席等角色无需全程驻留内存；若人类误点开上一轮课题残留的历史会话，必须防止旧会话把脏数据串写进新一轮数据库。
3. **沙箱越界防护与正常科研写作、验算及总控审阅的摩擦**：
   - 既要严禁探索者偷读外树草稿、隐藏校准集或生成过程性汇报公文，又要允许其在 `<worktree>/papers/<slug>/` 起草学术论文、只读挂载馆藏胶囊，并允许盲审官在受控 `reviewer_scratch/` 编写独立反例验证脚本；
   - 同时，当节点快照与 `L3` 论文胶囊外置到工作区外存储后，**绝不能把需要替人类审码把关的 `gw_chief` 拦在门外变成“半盲”**。
4. **低阶传话筒官僚角色空转与人类注意力过载**：早期用低阶 LLM 会话充当阶段盖章员（原监察委）和传话调度员（原后勤总管），既增加延迟又易漏调死锁；退役它们后，必须把树级/树内调度权顺畅归还给人类 PI × `gw_chief`。
5. **混淆“防模型作弊红线”与“人类主任调度自由”**：绕过盲审直接入库必须物理焊死；但人类协同立项、增减单树铲子配额、剪枝点穴、解锁下一子题、带修改批复《研讨会公报》或发起独立复审，应当面一句话即时生效，绝不制造繁琐障碍。
6. **慢任务堵死快控制与虚假提前报喜**：重型仿真不能阻塞暂停指令；数据库刚改标志而后台进程尚未退出时，绝不能谎报“已停稳”。
7. **人类亲自接管改码后的让权与免摩擦接力**：人类进探索会话对话或改码时系统必须无条件退避让权，恢复托管时自动做 SHA-256 对账并顺畅衔接重测与论文整理。

---

## 2. 总体架构：双层物理分离、去官僚硬化与系统边界划分

### 2.1 Node.js 薄插件 + Python 单写者状态内核

```mermaid
flowchart TB
    H["人类首席科学家 (PI)\n常驻总控 gw_chief (立项/审码/调树/批公报) · 树森林与胶囊侧栏 · 按需直连任意探索节点"] --> NODE["上层：DSH Cordis 插件层 (Node.js / ESM)\n会话托管(create/resume) · 并发槽位分配 · 同步沙箱守卫 · Human-Mandate Gate · HTTP 只读投影"]
    NODE <-->|"stdio JSON-RPC 2.0 + $/cancelRequest 实时取消"| PY["下层：Python 确定性状态内核\n快池 (fast_pool <50ms) + 计算池 (compute_pool) + 单写者事务锁 + 确定性阶段守卫"]
    PY <--> DB[("SQLite WAL 状态库\n$PLUGIN_DATA/workspaces/<ws_hash>/greatwall.db")]
```

- **上层（`dsh_plugin/`）保持极薄**：不维护第二份状态真源，专职对接 DSH (`>= 0.2.2-rc.5`) 宿主生命周期、挂载角色最小工具集、执行同步沙箱守卫与人类授权门禁、采样上下文 Token 水位并消费异步副作用。
- **下层（`core_python/`）掌握唯一真源**：划分为毫秒级状态控制快池（`fast_pool`）与重型评测计算池（`compute_pool`，支持 `$/cancelRequest` 实时杀子进程树）；所有写操作统一经过进程级单写者锁（`_SINGLE_WRITER_LOCK`）与 `BEGIN IMMEDIATE` 串行提交，配合 `host.lock` 单实例锁彻底根除并发写冲突。
- **阶段门禁确定性直通（退役低阶橡皮图章）**：Stage 1 立项就绪检查（契约落盘、初始仪器与外藏核查完成、首批正交学派树建档）与 Stage 3 终稿冻结包实时 SHA-256 比对结项，全部由 Python 单写者事务内的确定性守卫毫秒级原子完成；运行期若发现题面口径存在数学/物理歧义，伴随助手、盲审官或研讨会主席直接通过工具的可选字段 `ambiguous_spec_alert_md` 写入 `compliance_alerts`，自动置顶呈报 `gw_chief`。

### 2.2 科研防伪硬底线 vs. `gw_chief` 人机协同调度全权

| 边界类别 | 硬性规定 | 可否豁免 |
| :--- | :--- | :---: |
| **科研防伪底线（数据面 · 焊死于触发器与沙箱）** | 1. 探索者严禁联网、纯血树前 37% 硬锁外树正向馆藏、52% 反思期与 70% 交接期强制只读。<br>2. **任何角色（含 `gw_chief`）均严禁替探索者直接修改代码，严禁偷读 `_hidden_calibrations/` 或在审盲审沙箱，严禁绕过独立空白沙箱两阶段盲审直接写入 `L3_VERIFIED`**（受触发器 `trg_l3_require_verified_review` 硬锁保护）。<br>3. 人工改码恢复托管前必经 SHA-256 指纹对账，未重测代码严禁绑定旧 `[Obs-###]`。 | **绝对不可豁免** |
| **`gw_chief` 主任级调度自由（控制面 · 人类当面授权直执）** | 对话式协同起草/签署 `Parse 0` 立项契约、调整子题权重与总槽位上限 $M$、动态增减单棵树并发铲子配额 `slot_quota`、下发树委任状与整树广播便签、定点剪除路灯废枝、向 `tree_frontier_leads` 注入回溯/内融高优任务、跨树直接嫁接开合体树、带修改补丁批复《研讨会公报》、提前解锁后续子题 `Q2` 或手动触发多篇 `L3` 组合终核、维护悬赏缺口、对疑似误判稿发起换会话独立重审或点名沉船打捞。 | **人类在 `gw_chief` 当面一句话（凭 `human_rpc_id`）原子生效** |

---

## 3. 会话生命周期、纪元隔离与双向沙箱守卫

### 3.1 按需磁盘恢复与伴随日常态/参会态物理剥权
1. **常驻总控（`gw-chief-<ws_hash>`）**：常驻侧栏、重启自动 `resume`，自动认领用户新建的 `greatwall-chief` 预设会话。
2. **探索者（`gw-exp-<node_id>`）**：绑定独立节点目录 `worktrees/<node_id>/`，支持 `52%` 与 `70%` 动态只读锁定，封存后释放归档。
3. **伴随助手（`gw-comp-<node_id>`）与研讨会主席（`gw-chair-<conf_id>`）**：按固定编号按需从磁盘恢复、用完即 `dispose` 释放内存。**关键安全分水岭**：当已封存末端节点的伴随（`briefing_sealed_at IS NOT NULL`）被唤醒出席脉冲研讨会时，宿主在恢复瞬间**物理卸载其全部日常写档案工具与发起专题综述工具**，仅挂载会议态只读查卷与发言工具集（`SEALED_COMPANION_CONFERENCE_TOOLS`），杜绝参会讨论反向篡改本树档案。
4. **纪元栅栏（`epoch_id`）**：每轮课题绑定递增 `epoch_id`（由触发器 `trg_lineage_session_epoch` 自动同步新节点），旧纪元残留会话发起任何写调用立即报 `ERR_STALE_EPOCH` 拦截。

### 3.2 双向目录隔离与沙箱守卫细则（`read_isolated_sandbox.js`）
- **受控资产全部外置**：`greatwall.db`、观测代码快照（`eval_artifacts/`）、节点保留快照（`snapshots/`）、不可变论文胶囊（`library_capsules/`）、隐藏校准集（`_hidden_calibrations/`）、临时盲审沙箱（`blind_sandboxes/`）与终局冻结包（`frozen_deliveries/`）全部存放于工作区外的 `$PLUGIN_DATA/workspaces/<ws_hash>/`。
- **精细化同步工具守卫（六条物理准则）**：
  1. **缺省路径自动锚定与精确路径段防逃逸**：缺省路径自动锚定至本会话隔离根目录；按路径段检查 `'..'` 并结合 `fs.realpathSync` 规范化前缀校验，既防符号链接逃逸又不误伤正则省略号 `...`。
  2. **放行 `<worktree>/papers/<slug>/` 学术写作，严禁根目录过程公文**：拦截 `HANDOFF*.md`、`*_AUDIT.md`、`REVIEW*.md` 等过程性公文写入，但**显式放行 `<worktree>/papers/<slug>/` 下的微型论文 `paper.md`、`appendix/` 与 `supporting/` 正常起草**。
  3. **三类只读参考挂载区硬保护**：对探索者工作树内的 `inputs/`（公开题面）、`.greatwall_donors/`（跨树合体双供体）、`.greatwall_intra_donors/`（`0%` 树内融合兄弟供体）与 **`.greatwall_library/`（`37%+` 只读挂载的馆藏 `L3` 论文胶囊）** 实施严格只读保护，拦截一切 `write / edit` 与写文件 Shell 命令。
  4. **双区空白盲审沙箱精准隔离**：对 `library_verifier` 绑定的 `blind_sandbox_<review_id>/`，`submission/` 子树物理锁死只读并拦截任何写命令（凡稿件声明 `parent_entry_id` / `revises_review_id` / `supersedes_entry_ids`，内核自动挂载母本已审快照与精确文件级 Diff 清单，并将本题活跃公开仪器源码连同 `usage_manual_md` 挂入 `instruments_readonly/`）；**唯一放行路径严格位于 `<sandbox>/reviewer_scratch/` 内的受限 `write` 与断网 `shell`**，支持盲审官亲手编写独立反例与验算脚本，同时宿主强制覆写其 MCP 调用绑定的 `review_id` 防跨单串读。
  5. **`gw_chief` 全景只读审码放行（消除外置资产盲区）**：允许 `gw_chief` 通过只读 `read / glob / grep` 审阅当前科研工作区（含公开输入、`evaluators/` 公开源码、活跃 `worktrees/`、`final_delivery/`）**以及本工作区外置受控只读资产目录 `library_capsules/`、`snapshots/`、`eval_artifacts/` 与 `frozen_deliveries/`**；继续物理拦截一切写工具、Shell 命令、`greatwall.db`、`_hidden_calibrations/` 与在审 `blind_sandboxes/`。
  6. **唯一联网角色物理断内网**：仅 `external_surveyor` 拥有 `web_search / web_fetch`（自动将 arXiv 链接转为 `/html/`），物理剥夺其一切本地文件与 Shell 工具。

---

## 4. 事务后副作用队列（Outbox）、多游标槽位账本与四态回执

1. **事务后 Outbox（`runtime_effects`）**：所有跨进程宿主动作（拉起节点对、温和收尾停机、取消会话、唤醒待引理树杈、运行按需专题综述、驱动脉冲研讨会 `RUN_WAVE_CONFERENCE`、通知总控、单发或整树广播导师便签等）均在同一 SQLite 写事务内递增 `control_generation` 入队，由后台消费者按 60 秒租约并发幂等执行，崩溃重启零撕裂续跑。
2. **唯一无债守恒律下的槽位账本（含 `+1` 人类优先槽）**：
   - **坚守全院唯一无债主线守恒律 $\sum_{\text{ACTIVE}} k_i \le M$（任何时刻账本 100% 闭合，零借贷、零到期爆炸）**：每个子题维护最大并发活跃铲子上限 `max_active_branches = M`，下辖各活跃学派树持有并发铲子配额 `slot_quota = k_i`；
   - **Parse 0 默认留白**：当子题常规上限 $M \ge 4$ 时，开局种子树默认分配 $M-1$ 席（如 3 棵树各 1 席），**天然保留 1 个机动席位**供首轮合体或新正交树零阻力点火，无需任何“三层槽位池 + 孵化期豁免”式借贷设计；
   - **彻底解耦「休耕让槽 `SET_TREE_SLOTS(k_i=0)`」与「死刑归档 `ARCHIVE_FAMILY`」**：保护期 `protection_waves_left` 与开会后新产出的主干 `CORE` `L3` 免死金牌**仅拦截不可逆的 `ARCHIVE_FAMILY`，绝不拦截 `SET_TREE_SLOTS(k_i=0)`**；边际收益低的老树可随时置 `slot_quota = 0` 进入**可逆休耕态**（保留全部历史资产、`L3` 与前沿池，后续波次随时可调回 $\ge 1$），当场释放真实配额给新树或合体树；
   - **主线探索与盲审退修物理隔离**：主线 `slot_quota` 专跑科学探索（`EXTEND / BACKTRACK_BRANCH / INTRA_MERGE / CROSS_TREE_SYNTHESIS`）；每棵活跃树仅保留 `alpha.2` 已验证的**按需盲审退修短槽**（至多 `+1` 席，仅当存在 `OPEN` 态 `REVISE_MANUSCRIPT` 时拉起，修完即归零，全院总并发统一受宿主 `max_concurrent_workers` 硬约束）；
   - **温和缩编退场律硬化**：凡 `FINISH_CURRENT_HANDOFF` 缩编（无论节点是否因全局暂停短暂离开运行槽），一律只置 `DRAIN_AFTER_HANDOFF`（恢复后跑完本代 `70%` 封存自然退场），**物理禁止未经显式休眠指令将在途节点静默打入永冻 `HIBERNATED`**；节点或学派树受命缩编/归档时数据库 0 秒停派新活，彻底退出回写 `worker_exited = 1` 后才释放为 `FREE`；
   - 常驻保留 `+1` 人类优先槽，专供 `chief_seed_branch` 蓝图种树、`inject_frontier_lead(spawn_immediately=True)` 树内点穴或人工点名恢复立即点火。
3. **四态操作回执（`operation_receipts`）**：如实跟踪每条运维指令处于 `SETTLED`、`DRAINING`、`PARTIAL_FAILED` 或 `SUPERSEDED`。

---

## 5. 常驻总控（`gw_chief`）六大扩权与人机工效（Ergonomics）设计

### 5.1 全景透明的只读溯源体系
- **`chief_trace_entity` 全实体覆盖**：支持 `question / family / node / entry / review / conference / proposal / gap / obs` 九类实体多跳追账——其中新增的 **`family` 视图**一次返回该学派树的机制签名、`slot_quota`、在跑铲子 `active_claim_md` 占坑图、完整节点拓扑（含分叉、内融与剪枝标记）、`tree_frontier_leads` 待挖池与最新树委任状。
- **`chief_read` 分页深读升级**：支持直读 `contract`、`question/<qid>/dashboard`（确定性 SQL 状态盘）、`conference/<cid>/communique`（《研讨会公报》全文）、`conference/<cid>/board`（看板交锋帖与追辩流）、`node/<nid>/will`（探索者遗嘱）、`entry/<id>/capsule/<rel_path>`（胶囊附录代码、`CAPSULE_API.md`）、`INST:<instrument_id>`（《仪器使用手册》）及跨纪元历史归档。
- **`gw_chief` 专属三层 Pull 视图（默认不倾倒长文档）**：L0 轻量全局总览（`chief_get_overview_snapshot`：自主档位、各子题与槽位实时占满/休耕态、活跃研讨会、待确认提案/事后审阅备忘、异常告警）$\to$ L1 强外键链式下钻（`chief_trace_entity`）与零副作用预演（`chief_preview_impact`）$\to$ L2 单点精读（`chief_read` 按 UTF-16 分页读取契约、公报、手稿、胶囊、仪器手册、回执与实时动态）；严守 Plan-First 与宪章门禁，绝不代改探索代码。

### 5.2 `Human-Mandate Gate` 六大当面直执权（告别低效束缚）与档位硬契约
在真实人类对话回合（携带宿主验证的 `human_rpc_id` 或有效 `handback_id`）中，`gw_chief` 可通过 `chief_operate`、`chief_seed_branch` 与 `chief_send_branch_note` 一句话直执：
1. **对话式协同立项（`init_or_update_parse0`）**：浏览工作区 `inputs/` 后与人类商定各子题原始完成判据、首批正交学派树与铲子分配，当面确认即刻落盘点火，免去手填外部大 JSON。
2. **学派树与树内前沿点穴（`family_manage / prune_tip / inject_frontier_lead / spawn_synthesis_tree`）**：动态调单树铲子配额、改写树委任状、整树广播导师便签、无死锁归档死树；直接剪除路灯废枝、向指定树插入最高优（`priority=300`）回溯分叉或 `0%` 双兄弟内融任务，或跨两棵树当场嫁接开合体新树。
3. **研讨会深度协同与“带补丁批复公报”**：开会前/中向看板注入 PI 核心质询议题（`inject_conference_agenda`）；在 `WAVE_CONFIRM` 拍板《公报》时支持 **`approve_wave_verdict(overrides=...)`**——直接按人类口述微调铲子配额、剔除误杀动作或追加委任状批注，重过 Pre-flight 校验后原子落地，彻底告别“要么照单全收、要么整场会白开”的僵局。
4. **子题防卡死解锁与组合终核直发（`subproblem_govern`）**：专治首题久攻不下——支持人类提前解锁 `Q2` 开启并行探索、点名多篇互补 `L3` 送空白沙箱跑组合完备终核，或手动新增/清理 `open_lemma_gaps` 伪缺口唤醒挂起树杈。
5. **阳光学术救济（`review_remedy`）**：严守不直接改写 `L3` 底线，但支持对疑似被单个盲审会话误杀的好手稿发起**换全新沙箱会话的独立复审**（附 `chief_audit_focus_md` 核查焦点），或点名对任意历史节点启动 `Auditor` 沉船引理打捞。
6. **精简聚焦的高危确认卡**：仅对后台自动上浮提案及 **修改已生效题面判据（`AMEND_RULING_DRAFT`）、跨纪元清空重建（`ADVANCE_EPOCH`）、终局部分交付（`AUTHORIZE_PARTIAL_DELIVERY`）与 `WAVE_CONFIRM` 公报确认** 4 类宪章级动作生成双端幂等 Action Card。
7. **真无人值守「档位即硬契约」**：系统默认档位为 **`AUTOPILOT`**，Pre-flight 门禁在该档位下**物理禁用 `PAUSE_FOR_HUMAN` 动作**（提交即被 Fail-Closed 拦截）！主席必须在当前保守口径下给出确定性调度裁决，任何口径疑问或留意事项统一写入公报 `human_review_notes_md` 留存面板与 `gw_chief` 收件箱；人类醒来随时通过调槽或下波议程做 **O(1) 前向纠偏**，100% 根绝夜间意外停摆（需每波人工签字时显式切回 `WAVE_CONFIRM`）。
8. **`gw_chief` 参谋协作原则（先议后行）**：**紧急/明确单步指令直执**（如单树调槽、单点剪枝、点名复审），而**涉及方向、槽位结构、群发便签、改题或会议议程的模糊/宽泛指令一律先议后行**（`chief_propose_control_action` 出 Plan 待人类确认后再落库）；会议议程支持 `inject_conference_agenda(replace_existing=True)` 覆写撤回。

### 5.3 三项关键人机工效（Ergonomics）保障
1. **树感知置顶「全院现况锚点卡」与高信噪比收件箱**：每次推理前注入的永不压缩置顶卡改为**按学派树聚合展示活跃铲子与占坑数**（如 `Q1 [3/4铲]: fam_alg(2/2) fam_spec(1/2)`），并将 **`SATURATION_CANDIDATE`（连续两波零核心增量建议止盈）、`STREETLIGHT_WARNING`（路灯边缘补丁堆积）、`AMBIGUOUS_SPEC_ALERT`（题面口径歧义）与 `WAVE_COMMUNIQUE_PUBLISHED`** 纳入置顶高亮与收件箱唤醒，让 `gw_chief` 在关键拐点主动提醒人类决策。
2. **长篇《研讨会公报》的 `Executive Diff` 审批卡**：公报取消字数上限后，待拍板卡片顶部自动生成 **`<= 300` 字结构化变更账单**（四通道收敛对账结论 + 各树铲子配额增减对比表 + 新建/合体/归档/剪枝清单），支持一键展开公报全文或直接在聊天框口述微调放行。
3. **右侧只读工作台全面对齐 `v0.3.4`（[`client_src/`](../../greatwall-v6up/dsh_plugin/client_src/)）**：彻底淘汰旧四栏综述白板，升级为直观的 **「子题完成判据进度 & 信号灯」+「多游标学派树森林图（展示配额 $k_i$、占坑声明、分叉/内融边与剪枝态）」+「`L3` 微型论文胶囊浏览器（直看正文、附录代码与三维审稿单）」+「《研讨会公报》与看板交锋折叠流」**。

---

## 6. 宿主集成铁律速查

1. **严格 JSON Schema 子集**：禁用 `oneOf / anyOf / allOf / $ref`，数组必带 `items`，由 `tool_registry.py`（45 窄工具，`CONTRACTS_SCHEMA_VERSION = "0.3.4"`）单源生成 `contracts.generated.json`。
2. **单根挂载与规范销毁顺序**：根服务禁止在子 Preset 重复声明；会话结束严格执行“先 `handle.dispose()`、后 `archiveSession()`”；Windows 探索者继承父会话权限状态（`_inheritParentPermissionState`）。
