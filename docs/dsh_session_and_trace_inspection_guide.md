# GreatWall × DSH 会话轨迹、投影缓存与数据库联合排查指南

> **定位说明**：本文是一份**零前提、直接可用**的实证运维与测试分析知识手册。分析 GreatWall 任意一次 CLI / 桌面端跑测时，**不需要额外编写和维护专门的分析 CLI 工具**——只要掌握 DSH 落盘的三大只读数据源（`session_projcache`、`session.v4.jsonl.zstd`、`greatwall.db`）的精确位置、Schema 结构与关联键，即可直接用 Python 3.14 标准库（原生内置 `compression.zstd` + `sqlite3`）在几秒内完成全链路体检、根因定位与行为复盘。
>
> **实证基线**：本文所有路径、JSON 字段名、事件类型、Spill 文本特征与 SQL 表列均已于本机实测环境（Windows + Python 3.14.7 + DSH `session v4` / `projcache v7` + GreatWall `v0.4.3`）逐一核验，无推测性字段。

---

## 一、为什么直接读这三大数据源最靠谱？

在 GreatWall 迭代过程中，单独维护一套“日志/测试分析 CLI”很容易因为字段演进或角色增减而滞后甚至误报；反观 DSH 宿主与 GreatWall 内核落盘的三份一手事实源，结构极其稳定、信噪比极高：

| 事实源 | 本质 | 优势与最适合回答的问题 |
| :--- | :--- | :--- |
| **1. `session_projcache`（JSON）** | DSH 自动维护的**单会话预聚合缓存** | **零解压、O(1) 定位**。直接读出每次会话的 `cwd`、总轮次/步数、LLM 耗时 vs 工具耗时、TTFT、Token 用量、是否异常中断或存在挂起工具调用、首轮任务摘要。 |
| **2. `session.v4.jsonl.zstd`（Zstd JSONL）** | DSH 落盘的**完整原始事件流** | **100% 还原现场**。精确记录每一次 `assistant/message`（模型思考/文本 + 逐次 token）、`tool/call`（工具名与完整入参）、`tool/result`（完整返回、协议错误标志 `isError`、截断/Spill 路径）与 `turn/end`（正常结束还是被父控中止）。 |
| **3. `greatwall.db`（SQLite WAL）+ `epoch_telemetry_summary.json`** | GreatWall 内核的**权威业务账本与实时遥测** | **串起业务因果**。记录节点谱系树、探索提交、盲审队列与裁决、独立专题综述 `[SURVEY-###]`、仪器四维台账、认识论引用边（带 `session_id`），以及当前工作区的 `ws_hash` 与在跑会话清单。 |

> **关键环境红利**：Python 3.14 已原生内置 **`from compression import zstd`**，解压 `.v4.jsonl.zstd` **零第三方依赖**，无需安装 `zstandard`。

---

## 二、物理存储全景与精确路径定位

### 2.1 四类目录一览

设用户主目录为 `~`（Windows 下通常为 `C:\Users\<用户名>`，受 `DSH_HOME` 环境变量覆盖时以 `$DSH_HOME` 替代 `~/.dsh`）：

1. **GreatWall 工作区数据目录**：
   ```text
   ~/.dsh/greatwall-v6up/workspaces/<ws_hash>/
   ├── greatwall.db                   # 核心业务 SQLite（WAL 模式，查账必须只读打开）
   ├── greatwall.db-wal / -shm        # WAL 活跃日志（不要删、不要写）
   ├── epoch_telemetry_summary.json   # 实时轻量遥测（记录最近阶段、活跃/历史会话、模型绑定）
   ├── blind_sandboxes/               # Stage 2 盲审独立沙箱目录（blind_sandbox_<review_id>/）
   ├── library_capsules/              # 图书馆自愈胶囊（按条目落盘）
   ├── eval_artifacts/                # 仪器评测观测产物
   ├── instrument_snapshots/          # 观测瞬间冻结的仪器源码快照
   ├── snapshots/                     # 节点/工作树交付快照
   └── frozen_deliveries/             # Stage 3 冻结五件套交付包
   ```

2. **DSH 预聚合会话索引缓存（推荐首选入口）**：
   ```text
   ~/.dsh/storages/session_projcache/sessions/<session_id>.json
   ```
   - **最大优点**：直接以 `<session_id>.json` 平铺存放，**不需要知道会话启动时的 `cwd` 编码目录**，已知 `session_id` 即可 O(1) 命中；反过来，全盘扫描该目录（哪怕上千个小 JSON 也只需 ~0.2 秒）就能按 `identity.cwd` 反查出属于某个工作区的全部会话。

3. **DSH 原始完整事件轨迹**：
   ```text
   ~/.dsh/sessions/<encoded_cwd>/<session_id>/session.v4.jsonl.zstd
   ```
   - **极易踩坑的一点**：`<encoded_cwd>` 是**该会话启动时刻的 `cwd` 路径编码**（如 `--C-Users-wangy-...-mini_v043_ws--`）。
   - **同一轮 GreatWall 跑测产生的会话，并不都在同一个 `<encoded_cwd>` 桶里！** 例如：
     - `gw-exp-*`、`gw-comp-*`、`gw_tri_*`、`gw_works_engineer_*`、`gw_library_chronicler_*`、`gw-chief-*` 通常在**主工作区根目录**或分支 worktree 目录下；
     - `gw_ver_*`（Stage 2 沙箱盲审员）的启动 `cwd` 在 **`~/.dsh/greatwall-v6up/workspaces/<ws_hash>/blind_sandboxes/blind_sandbox_<review_id>`** 下！
   - 因此，**切忌只去主工作区对应的那个 `<encoded_cwd>` 目录找轨迹**，否则会漏掉所有 Stage 2 盲审员会话！最稳妥的做法是通过 `Path("~/.dsh/sessions").rglob("session.v4.jsonl.zstd")` 建立 `{p.parent.name: p}` 映射表，按 `<session_id>` 精确取文件。

4. **DSH 工具输出 Spill 临时落盘目录**：
   ```text
   %TEMP%\dsh-spill-<随机串>\session-<12位hex>\<12位hex>-<tool名>.txt
   ```
   - 当某次工具调用输出超过 DSH 宿主物理门槛（约 50 KB 或 `glob` 超过 100 条路径）时，DSH 会截断返回文本，并在末尾附上完整的落盘路径。

---

### 2.2 `ws_hash` 精确计算公式

与 `dsh_plugin/lib/telemetry.js` 中的 `computeWorkspaceHash()` 完全一致：对工作区真实路径规范化（Windows 下转小写）后取 UTF-8 的 SHA-256 前 16 位十六进制字符。

```python
import hashlib, os, sys
from pathlib import Path

def compute_ws_hash(workspace_root: str) -> str:
    real = os.path.realpath(workspace_root)
    norm = os.path.normpath(real)
    if sys.platform == "win32":
        norm = norm.lower()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
```

> **快速反查技巧**：如果你手里只有 `<ws_hash>`，想知道它对应哪个实际工作区路径，只需在 `session_projcache/sessions/gw-chief-<ws_hash>.json` 里看 `record.identity.cwd`，或者读 `workspaces/<ws_hash>/epoch_telemetry_summary.json` 即可秒级还原。

---

## 三、全角色 `session_id` 命名规律与 `greatwall.db` 联表对照

GreatWall 8 类角色（含持久会话与无状态短事务）的 `session_id` 命名、典型 `cwd` 以及在 `greatwall.db` 中的关联锚点如下表所示：

| 角色 (`role`) | `session_id` 命名格式 | 典型启动 `cwd` | `greatwall.db` 关联表与字段 |
| :--- | :--- | :--- | :--- |
| **`explorer`**（探索者 · 含参会只读 Fork） | `gw-exp-<node_id>`<br>*(双场海报会只读 Fork：`gw-fork-*`)* | 主工作区或分支 worktree | `lineage_nodes.node_id`、`epistemic_edges.session_id`、`review_queue.proposer_session_id` |
| **`lineage_companion`**（谱系伴随者） | `gw-comp-<node_id>` | 主工作区 | `lineage_nodes.companion_session_id` |
| **`library_verifier`（Stage 1 初筛）** | `gw_tri_<review_id>_<6位hex>` | 主工作区（零沙箱） | `review_queue.review_id`（`stage1_decision`） |
| **`library_verifier`（Stage 2 沙箱盲审）** | `gw_ver_<wsTag>_<review_id>` *(旧版曾用 `gw_ver_<review_id>_<6位hex>`)* | `workspaces/<ws_hash>/blind_sandboxes/blind_sandbox_<review_id>` | `review_queue.review_id`（`stage2_verdict`） |
| **`library_verifier`（Stage 3 终审）** | `gw_ver_s3_<6位hex>` | 主工作区 / 冻结交付目录 | Stage 3 冻结终签记录 |
| **`works_engineer`**（仪器科工程师） | `gw_works_engineer_<8位hex>` | 主工作区 | `instruments`、`works_tickets` |
| **`library_chronicler`**（馆藏修史官） | `gw_library_chronicler_<8位hex>`<br>*(双场双纪要：`gw-chron-<cid>-s1min`；按需综述：`gw-chron-*`)* | 主工作区 | `library_surveys`、`topic_survey_requests`、`library_entries` |
| **`external_surveyor`**（外藏查新员） | `gw_external_surveyor_<8位hex>` | 主工作区 | 外部文献采编与 `library_entries` |
| **宏观治理只读沙箱角色**（客座学者 / 算力顾问 / 算力终裁官 / 兼容主席） | `gw-adv-<cid>-s<1\|2>-<aid>`<br>`gw-council-<cid>-<aid>`<br>`gw-chair-<cid>-adjudicator`<br>*(兼容传统主席：`gw-chair-<cid>`)* | `workspaces/<ws_hash>/conference_sandboxes/<cid>` | `wave_conferences.conference_id`、`board_state_json`、`chair_session_id` |
| **`gw_chief`**（科研总控 Superagent） | `gw-chief-<ws_hash>`（第 2 纪元起追加 `-e<epochId>`） | 主工作区 | `epoch_telemetry_summary.json`、`operation_receipts`、`run_arrangements` |

### 如何一次捞全某次跑测的所有关联会话（零遗漏策略）

由于 `gw_ver_*` 在 `blind_sandboxes/` 下、而 `gw_works_engineer_*` / `gw_library_chronicler_*` 的 `session_id` 带随机后缀且不一定写进数据库字段，**最严密的捞取方式是“双路并集”**：

1. **按 `cwd` 匹配 `session_projcache`**：匹配 `record.identity.cwd` 等于/位于 `workspace_root` 下，**或者**包含 `workspaces\<ws_hash>\`（精确覆盖所有 `blind_sandboxes` 盲审会话）；
2. **按 `greatwall.db` 与 `epoch_telemetry_summary.json` 补全**：并入 `lineage_nodes`（`gw-exp-<node_id>` + `companion_session_id`）、`review_queue`（`proposer_session_id` + `gw_tri_<review_id>_*` + `gw_ver_<review_id>_*`）、`wave_conferences.chair_session_id`、`epistemic_edges.session_id` 及遥测文件中的 `sessions` 键。

---

## 四、数据结构精确 Schema 速查

### 4.1 `session_projcache`（`version: 7`）核心字段

文件位于 `~/.dsh/storages/session_projcache/sessions/<session_id>.json`，结构紧凑清晰：

```json
{
  "version": 7,
  "record": {
    "identity": {
      "formatVersion": 4,
      "createdAt": 1796302342550,
      "cwd": "C:\\Users\\...\\workspaces\\1b4107c969af59fc\\blind_sandboxes\\blind_sandbox_rev_smoke_s2_001",
      "isSeeded": false,
      "inheritedEventCount": 0
    },
    "rows": {
      "turnBoundary": {
        "seq": 84,
        "val": {
          "openTurnStartSeq": null,
          "lastStepStartSeq": 79,
          "lastStepBoundary": { "kind": "end", "seq": 83 },
          "lastTurn": 1
        }
      },
      "sessionStats": {
        "val": {
          "turns": 1,
          "steps": 12,
          "llmMs": 138791,
          "toolMs": 26339,
          "ttftMs": 32552,
          "ttftSteps": 12,
          "decodeMs": 106239,
          "decodeTokens": 10054,
          "lastTurn": 1,
          "openStep": null,
          "pendingCalls": {}
        }
      },
      "tokenMeasurement": {
        "val": {
          "anchor": {
            "assistantTokens": 1405,
            "usage": {
              "inputTokens": 1893,
              "outputTokens": 2770,
              "totalTokens": 26167,
              "cacheReadTokens": 21504
            }
          }
        }
      },
      "turnOutline": {
        "val": {
          "turns": [
            { "turn": 1, "seq": 5, "prompt": "...", "response": "..." }
          ]
        }
      }
    }
  }
}
```

**四个极有用的诊断信号（零解压秒判）**：
- `turnBoundary.val.openTurnStartSeq is not None`：说明该会话**仍在运行中，或中途异常崩溃**（尚未写入 `turn/end`）。
- `sessionStats.val.pendingCalls` 非空：说明有工具调用发出去后**一直卡住没返回**，可直接定位死锁/超时工具。
- `sessionStats.val.llmMs` vs `toolMs`：一眼分辨慢在模型推理还是慢在本地脚本/MCP 工具执行。
- `tokenMeasurement.val.anchor.usage`：**注意**这里仅是最近一次锚点快照的上下文占用；若要算整场会话的**累计消耗 Token**，应解压 `.v4.jsonl.zstd` 对所有 `assistant/message` 事件的 `data.usage` 求和。

---

### 4.2 `session.v4.jsonl.zstd`（`version: 4`）完整事件流 Schema

Zstd 解压后为 UTF-8 JSONL。第 0 行固定为会话头（`type == "session"`），后续每行结构均为 `{"type": "...", "seq": <int>, "time": <epoch_ms>, "data": {...}}`。

常见事件类型：`session`、`permission/preset`、`sandbox/mode`、`approval/policy`、`working-directory/change`、`agent/inbox/spliced`、`session/title`、`turn/start`、`step/start`、`system/message`、`user/message`、`request/header`、`request/context`、`assistant/message`、`tool/call`、`tool/result`、`step/end`、`turn/end`。

最核心的 6 种事件精确结构如下：

1. **会话头（`type == "session"`，第 0 行）**：
   ```json
   {
     "type": "session",
     "version": 4,
     "id": "gw-exp-node_q1_a82d1efa",
     "createdAt": 1796302253280,
     "cwd": "C:\\Users\\...\\mini_v043_ws",
     "isSeeded": false,
     "delegationDepth": 0,
     "agentPreset": "greatwall-explorer"
   }
   ```
   > `agentPreset` 直接标明了宿主实际加载的角色预设（如 `greatwall-explorer`），可用于第一时间核实有没有挂错角色。

2. **模型上下文声明（`type == "request/context"`）**：
   ```json
   { "data": { "provider": "opencode-go", "model": "deepseek-v4.1-flash", "contextWindow": 1000000 } }
   ```

3. **模型回复与思考（`type == "assistant/message"`）**：
   - `data.turn`、`data.step`：所在轮次与步数；
   - `data.message.content`：块数组，常见 `type` 为 `"text"`（`block["text"]`）、`"thinking"` / `"reasoning"`（若有）、`"tool-call"`（`id`、`name`、`arguments`）；
   - `data.usage`：`{"inputTokens": ..., "outputTokens": ..., "totalTokens": ..., "cacheReadTokens": ...}`（对所有 `assistant/message` 求和即得该会话精确累计 Token）；
   - **避坑提醒**：`data.stream` 里存有原始流式 chunk 数组，体积很大；打印调试时务必跳过 `data.stream`，只读 `data.message.content` 与 `data.usage`。

4. **工具调用请求（`type == "tool/call"`）**：
   ```json
   {
     "type": "tool/call",
     "seq": 18,
     "time": 1796302261678,
     "data": {
       "turn": 1,
       "step": 1,
       "callId": "call_ac473f038faf44ccb5c8da5f",
       "name": "get_library_overview",
       "arguments": "{\"question_id\":\"Q1\",\"node_id\":\"node_q1_a82d1efa\"}"
     }
   }
   ```
   - `data.arguments` 通常是 JSON 字符串（也可能是 dict），解析后即可看到完整入参；通过 `data.callId` 与后续 `tool/result` 精确配对并可算出单次工具调用的真实毫秒耗时（`result.time - call.time`）。

5. **工具执行结果（`type == "tool/result"`）**：
   ```json
   {
     "type": "tool/result",
     "seq": 19,
     "time": 1796302283596,
     "data": {
       "turn": 1,
       "step": 1,
       "message": {
         "role": "tool",
         "toolCallId": "call_ac473f038faf44ccb5c8da5f",
         "content": [ { "type": "text", "text": "{\"ok\":true,...}" } ],
         "isError": false
       },
       "meta": { "truncated": false }
     },
     "sourceEventSeqs": [18]
   }
   ```
   - **三层健康判定法则**（非常重要，缺一不可）：
     1. **宿主/协议层错误**：`data.message.isError == True`（工具抛异常、沙箱拦截 `SANDBOX_VIOLATION`、参数不合 Schema 等）；
     2. **GreatWall MCP 业务拒绝**：`isError` 为 `False`，但 `content[0].text` 解析为 JSON 后 `j.get("ok") is False`（例如门禁拦截、参数校验失败、权限/状态机拒绝）；
     3. **DSH 宿主 Spill / 截断**：`data.get("meta", {}).get("truncated") is True`，**或**返回文本尾部出现特征句：
        - `(Omitted <N> bytes. Full formatted result stored at: ...dsh-spill-...txt. Use read with offset/limit, or grep this path to search within it.)`
        - `(Showing 100 of <N> paths. Full sorted result stored at: ...dsh-spill-...txt. ...)`

6. **轮次结束原因（`type == "turn/end"`）**：
   - 正常自然完成：`data.reason == {"kind": "completed"}`；
   - 被编排器/外部父控提前中止（如超时止损、退场信号、外部测试脚手架主动 stop）：
     ```json
     { "turn": 1, "reason": { "kind": "aborted", "reason": { "kind": "parent" } } }
     ```

---

## 五、五个高频实战排查片段（即拷即用、纯只读）

以下片段均严格只读（SQLite 强制 `mode=ro`），可直接复制到临时脚本或 Python 交互环境运行，不修改任何线上/测试状态。

### 场景 1：零解压秒查某次跑测的全部会话总账（耗时 / 步数 / 状态）

```python
import json, os, sys, hashlib
from pathlib import Path

WORKSPACE_ROOT = r"你的工作区绝对路径"  # 或直接指定 WS_HASH
WS_HASH = hashlib.sha256(
    os.path.normpath(os.path.realpath(WORKSPACE_ROOT)).lower().encode("utf-8")
).hexdigest()[:16]

PC_DIR = Path.home() / ".dsh" / "storages" / "session_projcache" / "sessions"
ws_norm = os.path.normpath(os.path.realpath(WORKSPACE_ROOT)).lower()

rows = []
for p in PC_DIR.glob("*.json"):
    try:
        rec = json.loads(p.read_text(encoding="utf-8")).get("record", {})
    except Exception:
        continue
    ident = rec.get("identity") or {}
    cwd = str(ident.get("cwd") or "")
    cwd_low = cwd.lower()
    if ws_norm in cwd_low or f"workspaces\\{WS_HASH}" in cwd_low or f"workspaces/{WS_HASH}" in cwd_low:
        r = rec.get("rows") or {}
        st = (r.get("sessionStats") or {}).get("val") or {}
        tb = (r.get("turnBoundary") or {}).get("val") or {}
        rows.append((
            ident.get("createdAt") or 0,
            p.stem,
            st.get("turns", 0),
            st.get("steps", 0),
            round((st.get("llmMs", 0) or 0) / 1000, 1),
            round((st.get("toolMs", 0) or 0) / 1000, 1),
            st.get("decodeTokens", 0),
            "OPEN/ABORT?" if tb.get("openTurnStartSeq") is not None else "CLOSED",
            len(st.get("pendingCalls") or {}),
        ))

for r in sorted(rows):
    print(f"{r[1]:36s} turns={r[2]} steps={r[3]:2d} llm={r[4]:5.1f}s tool={r[5]:4.1f}s out_tok={r[6]:6d} state={r[7]} pending={r[8]}")
```

---

### 场景 2：全量体检（解压全部关联会话，扫协议报错 + MCP 业务拒绝 + Spill + 精确 Token）

```python
import json
from pathlib import Path
from compression import zstd

SESSIONS_ROOT = Path.home() / ".dsh" / "sessions"
TARGET_SIDS = ["gw-exp-...", "gw_ver_..."]  # 可直接接场景 1 捞出的 session_id 列表

index = {p.parent.name: p for p in SESSIONS_ROOT.rglob("session.v4.jsonl.zstd")}

for sid in TARGET_SIDS:
    p = index.get(sid)
    if not p:
        print(f"[MISS] {sid}")
        continue
    events = [
        json.loads(line)
        for line in zstd.decompress(p.read_bytes()).decode("utf-8", errors="replace").splitlines()
        if line.strip()
    ]
    calls, issues, turn_ends = {}, [], []
    tok = {"in": 0, "out": 0, "total": 0, "cache": 0}
    for ev in events:
        t, d = ev.get("type"), ev.get("data") or {}
        if t == "assistant/message":
            u = d.get("usage") or {}
            tok["in"] += u.get("inputTokens") or 0
            tok["out"] += u.get("outputTokens") or 0
            tok["total"] += u.get("totalTokens") or 0
            tok["cache"] += u.get("cacheReadTokens") or 0
        elif t == "tool/call":
            calls[d.get("callId")] = (d.get("name"), ev.get("time"))
        elif t == "tool/result":
            msg = d.get("message") or {}
            meta = d.get("meta") or {}
            tname, t0 = calls.get(msg.get("toolCallId"), ("?", None))
            txt = "\n".join(c.get("text", "") for c in msg.get("content") or [] if c.get("type") == "text")
            is_err = bool(msg.get("isError"))
            biz_ok, biz_msg = True, ""
            if txt.lstrip().startswith("{"):
                try:
                    j = json.loads(txt)
                    if j.get("ok") is False:
                        biz_ok = False
                        biz_msg = str(j.get("error") or j.get("message") or "")[:180]
                except Exception:
                    pass
            spilled = bool(meta.get("truncated")) or ("dsh-spill-" in txt) or ("Full formatted result stored at:" in txt)
            if is_err or (not biz_ok) or spilled:
                issues.append((ev.get("seq"), tname, is_err, biz_ok, spilled, biz_msg or txt[-160:]))
        elif t == "turn/end":
            turn_ends.append(d.get("reason"))

    print(f"[{sid}] calls={len(calls)} tokens={tok} turn_ends={turn_ends} issues={len(issues)}")
    for it in issues:
        print(f"  seq={it[0]} tool={it[1]} isError={it[2]} biz_ok={it[3]} spill={it[4]} :: {it[5]}")
```

---

### 场景 3：还原单个会话的可读行为时间线（排障利器）

当你怀疑某个探索者、盲审员或仪器科工程师“为什么做出某个决定”时，直接抽它的时间线：

```python
import json
from pathlib import Path
from compression import zstd

SID = "gw_ver_rev_smoke_s2_001_821796"
p = next((Path.home() / ".dsh" / "sessions").rglob(f"{SID}/session.v4.jsonl.zstd"))
events = [json.loads(l) for l in zstd.decompress(p.read_bytes()).decode("utf-8").splitlines() if l.strip()]

call_meta = {}
t_base = events[0].get("createdAt", 0)
for ev in events:
    dt = (ev.get("time", t_base) - t_base) / 1000.0
    t, d = ev.get("type"), ev.get("data") or {}
    if t == "assistant/message":
        for blk in (d.get("message") or {}).get("content") or []:
            if blk.get("type") == "text" and blk.get("text", "").strip():
                print(f"+{dt:6.1f}s [LLM step={d.get('step')}] {blk['text'].strip()[:260]}")
    elif t == "tool/call":
        call_meta[d.get("callId")] = (d.get("name"), ev.get("time", t_base))
        print(f"+{dt:6.1f}s [CALL] {d.get('name')}({str(d.get('arguments'))[:200]})")
    elif t == "tool/result":
        msg = d.get("message") or {}
        name, t0 = call_meta.get(msg.get("toolCallId"), ("?", ev.get("time", t_base)))
        ms = ev.get("time", t_base) - t0
        txt = "\n".join(c.get("text", "") for c in msg.get("content") or [] if c.get("type") == "text")
        print(f"+{dt:6.1f}s [RET  {ms:5d}ms err={msg.get('isError')}] {name} -> {txt.replace(chr(10), ' ')[:200]}")
    elif t == "turn/end":
        print(f"+{dt:6.1f}s [TURN_END] {d.get('reason')}")
```

---

### 场景 4：只读直查 `greatwall.db` 的高频 SQL 清单

打开数据库**务必使用只读 URI 模式**，避免干扰正在写入的 WAL 进程：

```python
import sqlite3
db = r"C:\Users\wangy\.dsh\greatwall-v6up\workspaces\<ws_hash>\greatwall.db"
conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
```

常用核心诊断查询：

```sql
-- 1. 问题与演化树节点总览（含伴随会话 ID）
SELECT question_id, node_id, branch_id, status, companion_session_id, session_epoch_id
FROM lineage_nodes ORDER BY created_at;

-- 2. 评审队列全貌（Stage 1 初筛 + Stage 2 深审 + 提交者会话）
SELECT review_id, question_id, node_id, stage1_decision, stage2_verdict,
       library_tier, proposer_session_id, created_at
FROM review_queue ORDER BY created_at;

-- 3. 图书馆独立专题综述（v0.4.3 双路径综述）
SELECT survey_id, question_id, topic_slug, survey_kind, status, version, created_at
FROM library_surveys ORDER BY created_at;

-- 4. 仪器台账（核查 v0.4.3 四维正交字段是否完整写入）
SELECT instrument_id, question_id, version, status,
       tool_kind, adapter_type, source_origin, authority_level
FROM instruments ORDER BY question_id, instrument_id, version;

-- 5. 认识论引用边（核查哪些会话真实调用了图书馆 / 谱系 / 仪器并建立引用）
SELECT session_id, edge_type, COUNT(*) AS cnt
FROM epistemic_edges GROUP BY session_id, edge_type ORDER BY cnt DESC;

-- 6. 研讨会记录（含主席会话与关联综述）
SELECT conference_id, question_id, status, chair_session_id, linked_survey_id, created_at
FROM wave_conferences ORDER BY created_at;
```

---

### 场景 5：联合核查“真双盲 + 轻索引 + 专题综述”专项验证清单

跑完新版本测试后，结合“轨迹 + 数据库”可 10 秒核验四条关键设计是否真落地：

1. **Stage 2 盲审是否真双盲且用上了脱敏图书馆**：
   - 在 `gw_ver_<review_id>_*` 的 `tool/call` 序列里看它是否调用了 `get_library_entry` / `query_library_catalog`；
   - 在对应 `tool/result` 文本中检查确认**不含** `author_node_id`、`author_branch_id`、`author_family_id` 泄露；
   - 核对其 `session.cwd` 确实在 `blind_sandboxes/blind_sandbox_<review_id>` 内，且有 `pwsh` 独立复验记录。
2. **轻索引是否取代了万字全文塞屏**：
   - 检查探索者 `get_library_overview` 的 `tool/result` 文本长度（应精简为目录/菜单轻索引，不触发 DSH 50KB Spill），且模型按需调用 `get_library_entry` 拉取具体条目或 `SURVEY-###`。
3. **双路径专题综述是否跑通**：
   - 查 `gw_library_chronicler_*` 轨迹里是否完成 `get_chronicler_snapshot` → `read_chronicler_items` → `publish_topic_survey`，并与 `greatwall.db` 的 `library_surveys` 表相互印证。
4. **仪器科是否摆脱过拟合硬锁**：
   - 查 `gw_works_engineer_*` 轨迹里 `register_question_instrument` 的入参及数据库 `instruments` 表，核验默认注册为 `authority_level = 'RESEARCH_TOOL'`（而非强绑旧式 `OFFICIAL_BENCHMARK`）。

---

## 六、只读排查铁律与常见避坑清单

1. **SQLite 必须用 `?mode=ro` 只读打开**：GreatWall 运行时采用 WAL 模式且由单写者 MCP 守护进程持有写锁；外部排查脚本若用普通读写模式打开，极易引发 `database is locked` 或损坏活跃事务。
2. **不要只扫单个 `<encoded_cwd>` 目录**：因为 Stage 2 盲审员在 `blind_sandboxes/`、部分探索者在 worktree 下运行，按主工作区编码路径直查会漏掉关键会话。始终优先查 `session_projcache` 或 `rglob("session.v4.jsonl.zstd")`。
3. **区分 `isError`（宿主协议错）与 `ok: false`（MCP 业务拒单）**：GreatWall MCP 工具出于可控引导，业务校验失败时通常返回合法 JSON `{"ok": false, "error": "..."}` 而 `isError` 仍为 `false`。只查 `isError` 会漏掉所有业务门禁拒单！
4. **不要把 `projcache.tokenMeasurement` 当累计总 Token**：那是单点锚定估算值；统计真实 API 消耗请累加 `.v4.jsonl.zstd` 中所有 `assistant/message` 事件的 `data.usage`。
5. **跳过 `assistant/message.data.stream`**：该字段存储逐 token 流式分片，直接 `json.dumps` 整个事件会瞬间刷爆终端；分析时只取 `data.message.content` 和 `data.usage`。
6. **正确理解 `turn/end` 中的 `aborted (parent)`**：它不是崩溃报错，通常意味着宿主编排器（或外层冒烟脚本）主动发出了停止/退场信号；若要排查真异常，需同时查看是否伴随工具报错、`openTurnStartSeq != null` 或 `pendingCalls` 非空。
