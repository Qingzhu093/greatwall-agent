# GreatWall Agent 设施工程架构说明（Infrastructure Engineering）

> **适用版本**：GreatWall Agent `v0.4.0`  
> **文档定位**：本文从零前提视角系统拆解 GreatWall Agent 的**设施工程（Infrastructure Engineering）**。设施工程是整座科研系统的运行底座与**人机协同控制中枢**：向内，它用确定性代码管理跨进程通信、单写者并发事务、会话生命周期、双向 `fs.realpathSync` 目录沙箱、温和退场与故障恢复；向外，它通过常驻总控会话（`gw_chief`）、树感知置顶锚点卡、`Executive Diff` 审批卡与右侧「三问信号灯 · 馆藏生态地图 · 类 GitHub 节点微仓库」只读指挥舱，把高并发后台转化为低噪音、高信噪比的人机协同体验。

---

## 1. 设施工程要解决哪些实际问题？

1. **数据库状态与后台进程脱节（状态撕裂）**：防止中途断网/重启导致槽位永久占死、孤儿任务滞留或双开写坏数据库。
2. **温和缩编把在途节点冻成木乃伊（`B-07`）**：解决旧版仅认 `HIBERNATED_BY_WAVE_CONFERENCE` 而把 `DRAINED_BY_SLOT_REDUCTION / PRUNED / ARCHIVED` 误当普通暂停丢弃、导致烧了几十万 Token 的在途成果凭空蒸发的问题。
3. **Windows 只读沙箱清理死循环与孤儿槽位泄漏（`B-10`）**：解决 `0o444` 只读文件导致 `shutil.rmtree` 抛 `Errno 13` 及异常路径漏执行熔断/释槽的问题。
4. **沙箱越界防护与科研写作、硬链接抽屉及总控审阅的精准边界**：既防探索者越界读他树或偷改只读区，又放行 `papers/<slug>/` 学术写作、只读保护 `.parent_archive/` 硬链接抽屉与 `.greatwall_library/` 挂载胶囊，并向 `gw_chief` 开放外置胶囊/快照只读审码。
5. **配置时钟脱节与 Outbox 空转（`B-13`）**：杜绝硬编码 `0.70` 覆盖 `config.json` 的 `0.37 / 0.62 / 0.85` 水位，并确保 `REFRESH_ARCHIVE_MAP` 副作用真实拉起 `library_chronicler` 刷新生态地图。
6. **人类注意力过载与主任级调度自由**：严格焊死科研防伪数据面红线，同时赋予 `gw_chief` 当面直执六大治理动作与宽泛指令“先议后行”的清晰平衡。

---

## 2. 总体架构：双层物理分离、单写者底座与边界划分

### 2.1 Node.js 薄插件 + Python 快慢双池单写者内核

```mermaid
flowchart TB
    H["人类首席科学家 (PI)\n常驻总控 gw_chief (全景只读审码 / 六大直执) · 右侧微仓库与生态地图指挥舱 · 45% 随时直连"] --> NODE["上层：DSH Cordis 插件层 (Node.js / ESM · v0.4.0)\n会话托管(create/resume) · 0.37/0.62/0.85 实时时钟 · 双向沙箱守卫 · Outbox 消费 · HTTP 只读投影"]
    NODE <-->|"stdio JSON-RPC 2.0 + $/cancelRequest 实时取消"| PY["下层：Python 确定性状态内核 (全仓单文件 < 900 行)\n快池 (fast_pool <50ms) + 计算池 (compute_pool) + _SINGLE_WRITER_LOCK + 净室 SQLite"]
    PY <--> DB[("SQLite WAL 净室状态库 (33 业务表 + 2 FTS5 + 2 视图 + 11 触发器)\n$PLUGIN_DATA/workspaces/<ws_hash>/greatwall.db")]
```

- **上层（`dsh_plugin/`）保持极薄**：不维护第二份状态真源；插件配置表单（[`lib/config.js`](../../greatwall-v6up/dsh_plugin/lib/config.js)）原生暴露 `maxEffectiveContextWindow`（默认 `360_000`）、`contextHolidayPct`（默认 `0.62`，允许 `0.42–0.72`）与 `contextHandoffPct`（默认 `0.85`，允许 `0.65–0.92`），启动时经 `configureClockThresholds()` 统一注入实时时钟。
- **下层（`core_python/`）掌握唯一真源**：快池（`fast_pool`）保障控制面只读快照 `< 50ms`，计算池（`compute_pool`）支持 `$/cancelRequest` 实时终止子进程树；所有写事务经 `_SINGLE_WRITER_LOCK` + `BEGIN IMMEDIATE` 串行提交，耗时的目录快照拷贝一律放在写事务锁外执行。
- **确定性阶段门禁**：Stage 1 立项就绪核验与 Stage 3 冻结包实时 SHA-256 一步签收（支持 `PAUSED_SATURATED` 且含 $\ge 1$ 篇在役 `CORE L3` 的开放子题合法结项 `B-12`）均由单写者事务原子完成。

### 2.2 科研防伪底线 vs. `gw_chief` 主任级调度自由

| 边界类别 | 硬性规定 | 可否豁免 |
| :--- | :--- | :---: |
| **科研防伪底线（数据面 · 触发器与沙箱焊死）** | 1. 探索者零外网、`0–37%` 隔离他树正向 `L3`、`62%` 夜科学期与 `85%` 交班期动态切只读。<br>2. **任何角色（含 `gw_chief`）均严禁替探索者修改代码、偷读 `_hidden_calibrations/` 或在审盲审沙箱，严禁绕过独立空白沙箱盲审直写 `L3_VERIFIED`**（`trg_l3_require_verified_review` 硬锁）。<br>3. 人类改码交还托管前必经 SHA-256 指纹对账。 | **绝对不可豁免** |
| **`gw_chief` 主任级调度自由（控制面 · 人类当面授权直执）** | 对话式立项、调单树 `slot_quota` 与委任状、整树广播便签、剪枝点穴、注入前沿与跨树合体、带补丁批复《公报》、提前解锁子题/触发组合终核、发起换会话独立复审与沉船打捞。 | **人类当面一句话（`human_rpc_id`）原子生效；宽泛方向指令先议后行** |

---

## 3. 会话生命周期、温和退场与双向沙箱守卫

### 3.1 按需磁盘恢复、温和退场四前缀与伴随参会物理剥权
1. **常驻总控（`gw-chief-<ws_hash>`）**：常驻侧栏、重启自动 `resume`。
2. **探索者（`gw-exp-<node_id>`）**：绑定 `worktrees/<node_id>/`，支持 `62%` 与 `85%` 动态只读锁；**统一识别温和退场四前缀（`HIBERNATED_BY_WAVE_CONFERENCE`、`DRAINED_BY_SLOT_REDUCTION`、`PRUNED_BY_WAVE_CONFERENCE`、`ARCHIVED_BY_WAVE_CONFERENCE`）**，跑完当前回合立即走完“探索者只读总结 + 伴随 `HANDOFF_SEAL` 微仓库封存”再释槽（`B-07`）。
3. **伴随导师（`gw-comp-<node_id>`）与研讨会主席（`gw-chair-<conf_id>`）**：按固定 ID 按需从磁盘恢复、用完即 `dispose`。已封存末端伴随出席研讨会时，宿主**物理卸载全部写档案与发起综述工具**，仅挂载 `SEALED_COMPANION_CONFERENCE_TOOLS`。
4. **纪元栅栏（`epoch_id`）**：由 `trg_lineage_session_epoch` 自动同步，旧纪元残留会话发写请求立报 `ERR_STALE_EPOCH`。

### 3.2 双向目录隔离与沙箱守卫六条物理准则（`read_isolated_sandbox.js`）
- **受控资产全部外置**：`greatwall.db`、`eval_artifacts/`、`snapshots/`、`library_capsules/`、`instrument_snapshots/`、`_hidden_calibrations/`、`blind_sandboxes/` 与 `frozen_deliveries/` 均存放在工作区外的 `$PLUGIN_DATA/workspaces/<ws_hash>/`。
- **六条物理准则**：
  1. **缺省路径自动锚定 + `fs.realpathSync` 路径段防逃逸**：防符号链接穿透，且不误杀省略号 `...`；
  2. **放行 `<worktree>/papers/<slug>/` 学术写作，严禁根目录过程公文**：允许自由起草论文胶囊，拦截 `HANDOFF*.md / *_AUDIT.md` 等过程公文；
  3. **五类只读挂载抽屉硬保护**：对工作树内的 **`inputs/`、`.parent_archive/`（同卷硬链接只读历史抽屉）、`.greatwall_donors/`、`.greatwall_intra_donors/` 与 `.greatwall_library/`** 实施严格只读拦截；
  4. **双区空白盲审沙箱精准隔离**：`submission/` 递归 `0o444 / 0o555` 物理只读；唯一可写区限定于 `reviewer_scratch/`；宿主强制覆写盲审官 MCP 调用绑定的 `review_id`；沙箱销毁采用 `_rmtree_force` 清只读位并严格置于 `try/finally`；
  5. **`gw_chief` 全景只读审码放行**：允许只读查阅当前科研工作区及外置 `library_capsules/`、`snapshots/`、`eval_artifacts/`、`frozen_deliveries/`；物理禁止写工具、Shell、`greatwall.db`、`_hidden_calibrations/` 与在审 `blind_sandboxes/`；
  6. **唯一联网角色物理断内网**：仅 `external_surveyor` 具联网与学术引擎能力，物理剥夺一切本地文件与 Shell 工具。

---

## 4. 事务后 Outbox、无债槽位账本与四态回执

1. **事务后 Outbox（`runtime_effects`）**：跨进程宿主动作（拉起节点对、温和退场、取消会话、唤醒待引理树杈、**`REFRESH_ARCHIVE_MAP` 真实拉起 `library_chronicler` 刷新《馆藏生态地图》**、`RUN_INTERNAL_SURVEY`、`RUN_WAVE_CONFERENCE`、`DELIVER_BRANCH_NOTE` 统一载荷 `{note_id, note_md}` 等）均在单写者事务内入队，60 秒租约并发消费、崩溃零撕裂续跑。
2. **唯一无债守恒律下的槽位账本（含 `+1` 人类优先槽与独立退修短槽）**：
   - 全院主线严守 $\sum_{\text{ACTIVE}} k_i \le M$（$M \ge 4$ 时 Parse 0 默认占 $M-1$ 席留 1 机动席位）；
   - 可逆休耕 `SET_TREE_SLOTS(0)` 与永久归档 `ARCHIVE_FAMILY` 彻底解耦；
   - 独立退修短槽（每活跃树按需至多 `+1` 席）与主线物理隔离，且豁免 85% 强推循环，修完即退；
   - 补齐启动与循环级孤儿槽位对账回收（`B-10`）。
3. **四态操作回执（`operation_receipts`）**：如实跟踪 `SETTLED / DRAINING / PARTIAL_FAILED / SUPERSEDED`。

---

## 5. 常驻总控（`gw_chief`）与右侧指挥舱人机工效

1. **全景只读溯源**：`chief_trace_entity` 返回节点微仓库字段（`about_md / topics / tree_verified / headline_summary`）与学派树全景；`chief_read` 支持分页精读 `contract`、`question/<qid>/dashboard`（Python 渲染纯净 Markdown 概览）、`conference/<cid>/communique`、`conference/<cid>/board`、`node/<nid>/readme`、`node/<nid>/summary`、`entry/<id>/capsule/<rel_path>` 与 `INST:<instrument_id>` 手册。
2. **六大当面直执权 + `AUTOPILOT` 硬契约**：支持对话立项、`family_manage`、`prune_tip`、`inject_frontier_lead`、`spawn_synthesis_tree`、`approve_wave_verdict(overrides=...)`、`subproblem_govern`、`review_remedy`；默认 `AUTOPILOT` 下 Pre-flight 物理禁用 `PAUSE_FOR_HUMAN`，口径疑问记入 `human_review_notes_md` 供人类 O(1) 前向纠偏；宽泛方向/槽位/群发/改题指令先议后行。
3. **右侧只读指挥舱（[`client_src/`](../../greatwall-v6up/dsh_plugin/client_src/)）**：三大纯无依赖视图——`ThreeQuestionsView`（三问进度与信号灯）、`LivingSurveyView`（客观《馆藏生态地图》与公报流）、`BranchDetailDrawer`（多游标学派树与类 GitHub 节点微仓库抽屉：客观徽章、`#topics`、`About`、展开看 `600` 字导师寄语 / `README.md` / 探索者总结 / 盲审回执 / `Packages`）。

---

## 6. 宿主集成铁律速查

1. **严格 JSON Schema 子集**：禁用 `oneOf / anyOf / allOf / $ref`，数组必带 `items`，由 `tool_registry.py`（**8 角色 × 46 工具，`CONTRACTS_SCHEMA_VERSION = "0.4.0"`**）单源生成 `contracts.generated.json`。
2. **单根挂载、规范销毁与全仓 `< 900` 行红线**：根服务禁止在子 Preset 重复声明；会话结束严格执行“先 `handle.dispose()`、后 `archiveSession()`”；核心 `.py / .js` 模块严格 `< 900` 行并由架构契约单测守卫。
