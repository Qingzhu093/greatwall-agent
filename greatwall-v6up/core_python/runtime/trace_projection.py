"""GreatWall v0.5 ACP 会话轨迹无损投影（`.greatwall_trace/`）与持久化会话索引。

设计对齐 DSH 原版 `dsh_plugin/lib/blackbox_projection.js`：
1. 将 ACP JSONL 黑匣子轨迹（包含分段 `agent_thought` 思考流、完整 `tool_call`/`tool_call_update` 的输入与 `content`+`rawOutput` 结果、以及 `turn/end` 回复）无损渲染为：
   - `.greatwall_trace/trace.md`（保留 Thinking ≤4000 字、Text ≤5600 字、ToolCall ≤2400 字、ToolResult ≤4200 字，头尾保留省略中段）；
   - `.greatwall_trace/INDEX.md`（带每步精确 `Lstart–Lend` 行号目录，体积清爽供伴随按行号 `read` / `grep` 精读）。
2. 提供零 SQLite 新表的轻量原子持久化索引 `AcpSessionRegistry`（落盘 `<data_dir>/acp_sessions.json`），
   记录 `session_id -> harness / acp_session_id / model_id / clean_profile_dir / trace_jsonl_path / cwd`，
   支撑编排器跨进程/重启后继续定位原会话执行 `session/fork` 或 `session/resume`。
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from .hardening import atomic_write_text_retry, redact_sensitive_text


def _trim_head_tail(text: str, max_len: int) -> str:
    s = str(text or "").strip()
    if not s or len(s) <= max_len:
        return s
    head = int(max_len * 0.42)
    tail = int(max_len * 0.52)
    omitted = len(s) - head - tail
    return f"{s[:head]}\n…[本块过长，已安全省略中间 {omitted} 字]…\n{s[-tail:]}"


def export_acp_trace_to_worktree(
    trace_jsonl: str | Path,
    worktree_abs_path: str | Path,
    *,
    stage: str = "REFLECT_37",
    session_id: str = "",
) -> dict[str, Any]:
    """将 ACP 会话 JSONL 无损导出至工作树只读抽屉 `.greatwall_trace/INDEX.md + trace.md`。"""
    tp = Path(trace_jsonl)
    wt = Path(worktree_abs_path)
    if not tp.is_file() or not wt.is_dir():
        return {"ok": False, "reason": "missing_trace_or_worktree", "indexMarkdown": "", "totalSteps": 0, "totalLines": 0}

    events: list[dict[str, Any]] = []
    for raw in tp.read_text(encoding="utf-8", errors="replace").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                events.append(obj)
        except Exception:
            continue

    # 合并同一 toolCallId 的最新输入与最终输出，避免 pending/in_progress 或 terminal+exec_command 重复刷屏
    steps: list[dict[str, Any]] = []
    tool_inputs: dict[str, tuple[str, str]] = {}  # call_id -> (title, rawInput)
    completed_tool_step_idx: dict[str, int] = {}  # call_id -> index in steps
    turn_idx = 0

    for ev in events:
        et = str(ev.get("type") or "")
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        if et == "turn/start":
            turn_idx += 1
            raw_p = str(data.get("prompt_preview") or "").strip()
            if turn_idx == 1 and len(raw_p) > 600 and "当前分配工作区与任务契约" in raw_p:
                body_p = f"### Opening Prompt (trimmed)\n{raw_p[:420]}\n…[开局任务契约已折叠，共 {data.get('prompt_chars', len(raw_p))} 字]"
                one = "开局任务契约与起跑引导"
            else:
                body_p = f"### Text\n{_trim_head_tail(raw_p, 2400)}"
                one = raw_p.replace("\n", " ")[:140] or f"Turn {turn_idx} 指令"
            steps.append({"role": "user", "body": body_p, "oneLine": one})
        elif et == "agent_thought":
            th = _trim_head_tail(str(data.get("text") or ""), 4000)
            if th:
                steps.append({
                    "role": "assistant",
                    "body": f"### Thinking\n{th}",
                    "oneLine": f"[Thinking] {th.replace(chr(10), ' ')[:130]}",
                })
        elif et in ("tool_call", "tool_call_update"):
            cid = str(data.get("toolCallId") or "")
            title = str(data.get("title") or "").strip()
            raw_in = str(data.get("rawInput") or "").strip()
            if cid:
                prev_t, prev_in = tool_inputs.get(cid, ("", ""))
                eff_t = title or prev_t or "tool"
                eff_in = raw_in if len(raw_in) > len(prev_in) else prev_in
                tool_inputs[cid] = (eff_t, eff_in)
            else:
                eff_t, eff_in = title or "tool", raw_in
            status = str(data.get("status") or "").lower()
            if status in ("completed", "error", "failed"):
                out_body = str(data.get("outputText") or data.get("rawOutput") or "").strip()
                if cid and cid in completed_tool_step_idx:
                    prev_idx = completed_tool_step_idx[cid]
                    # 同一个 toolCallId 先发 terminal_update（已带 stdout）后发空 exec_command completed 时跳过冗余空步
                    if not out_body:
                        continue
                    if out_body in steps[prev_idx]["body"]:
                        continue
                err_tag = " [ERROR]" if status in ("error", "failed") else ""
                sections = []
                if eff_in and eff_in != "{}":
                    sections.append(f"### ToolCall: {eff_t}\n{_trim_head_tail(eff_in, 2400)}")
                else:
                    sections.append(f"### ToolCall: {eff_t}")
                if out_body:
                    sections.append(f"### ToolResult: {eff_t}{err_tag}\n{_trim_head_tail(out_body, 4200)}")
                preview = (out_body or eff_in or eff_t).replace("\n", " ")[:120]
                if cid:
                    completed_tool_step_idx[cid] = len(steps)
                steps.append({
                    "role": "tool",
                    "body": "\n\n".join(sections),
                    "oneLine": f"[{eff_t}{err_tag}] {preview}",
                })
        elif et == "turn/end":
            sections = []
            th_fallback = str(data.get("thought_text") or data.get("thought_preview") or "").strip()
            # 仅当本轮未单独落盘 agent_thought 事件时补录 thought_preview（向后兼容旧 trace）
            if th_fallback and not (steps and steps[-1]["body"].startswith("### Thinking")):
                sections.append(f"### Thinking\n{_trim_head_tail(th_fallback, 4000)}")
            txt = _trim_head_tail(str(data.get("assistant_text") or ""), 5600)
            used = data.get("context_used_tokens") or data.get("usage_tokens") or 0
            stop = data.get("stop_reason") or ""
            denied = data.get("denied_tool_attempts") or []
            meta_line = f"(ctx={used}, stop={stop}" + (f", denied={denied}" if denied else "") + ")"
            if txt:
                sections.append(f"### Text {meta_line}\n{txt}")
            elif sections or denied:
                sections.append(f"### TurnEnd {meta_line}")
            if sections:
                head = (txt or th_fallback or meta_line).replace("\n", " ")[:130]
                steps.append({
                    "role": "assistant",
                    "body": "\n\n".join(sections),
                    "oneLine": f"[Turn {turn_idx} {meta_line}] {head}",
                })

    trace_dir = wt / ".greatwall_trace"
    trace_dir.mkdir(parents=True, exist_ok=True)
    trace_lines: list[str] = [
        f"# 探索者完整研究轨迹快照（{stage} · session={session_id or tp.stem}）",
        f"> 共 {len(steps)} 步。请配合 INDEX.md 使用 `read(file_path=\".greatwall_trace/trace.md\", offset=..., limit=...)` 或 `grep` 按需查阅关键步段，切勿一次性全量读入撑爆上下文。",
        "",
    ]
    index_entries: list[dict[str, Any]] = []
    for idx, st in enumerate(steps, 1):
        start_ln = len(trace_lines) + 1
        block = f"## Step #{idx} [{st['role']}]\n{st['body']}\n"
        trace_lines.extend(block.split("\n"))
        end_ln = len(trace_lines)
        index_entries.append({
            "stepNo": idx,
            "role": st["role"],
            "startLine": start_ln,
            "endLine": end_ln,
            "oneLine": str(st["oneLine"]).replace("|", "/")[:155],
        })

    max_rows = 36
    shown: list[dict[str, Any]] = index_entries
    if len(index_entries) > max_rows:
        head_n, tail_n = 8, 16
        mid_pool = index_entries[head_n : len(index_entries) - tail_n]
        step = max(1, (len(mid_pool) + (max_rows - head_n - tail_n) - 1) // max(1, max_rows - head_n - tail_n))
        mid_sample = mid_pool[::step]
        omitted = len(mid_pool) - len(mid_sample)
        shown = [
            *index_entries[:head_n],
            {"divider": True, "text": f"- ...（中段共省略 {omitted} 条索引行；如需检索中段细节，请直接对 `.greatwall_trace/trace.md` 使用 `grep`）"},
            *mid_sample,
            *index_entries[len(index_entries) - tail_n :],
        ]

    index_md_lines = [
        f"# 探索者轨迹目录（{stage} · 共 {len(steps)} 步 / {len(trace_lines)} 行）",
        "- 完整无损轨迹文件：`.greatwall_trace/trace.md`",
        "- 优雅查法：先扫本目录定位关键拐点与末段进展，再用 `read(file_path=\".greatwall_trace/trace.md\", offset=<行号>, limit=120)` 或 `grep` 精准精读；**严禁一次性整本读入**。",
        "",
    ]
    for e in shown:
        if e.get("divider"):
            index_md_lines.append(e["text"])
        else:
            index_md_lines.append(f"- **Step #{e['stepNo']}** (L{e['startLine']}–L{e['endLine']}) [{e['role']}]: {e['oneLine']}")

    index_md = "\n".join(index_md_lines)
    atomic_write_text_retry(trace_dir / "trace.md", "\n".join(trace_lines))
    atomic_write_text_retry(trace_dir / "INDEX.md", index_md)
    return {
        "ok": True,
        "traceDir": str(trace_dir),
        "indexRelPath": ".greatwall_trace/INDEX.md",
        "traceRelPath": ".greatwall_trace/trace.md",
        "indexMarkdown": index_md,
        "totalSteps": len(steps),
        "totalLines": len(trace_lines),
    }


class AcpSessionRegistry:
    """零 SQLite 新表的轻量 ACP 持久化会话注册表（支撑跨重启 `session/fork` 与轨迹溯源）。"""

    def __init__(self, registry_path: str | Path) -> None:
        self._path = Path(registry_path)
        self._lock = threading.Lock()

    def _load_unlocked(self) -> dict[str, dict[str, Any]]:
        if not self._path.is_file():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("sessions"), dict):
                return data["sessions"]
        except Exception:
            pass
        return {}

    def _save_unlocked(self, sessions: dict[str, dict[str, Any]]) -> None:
        payload = {"schema_version": "0.5.0", "updated_at": int(time.time()), "sessions": sessions}
        atomic_write_text_retry(self._path, json.dumps(payload, ensure_ascii=False, indent=2))

    def upsert(
        self,
        session_id: str,
        *,
        harness: str,
        acp_session_id: str,
        role: str,
        model_id: str = "",
        cwd: str = "",
        clean_profile_dir: str = "",
        trace_jsonl_path: str = "",
        node_id: str = "",
    ) -> dict[str, Any]:
        rec = {
            "session_id": str(session_id),
            "harness": str(harness),
            "acp_session_id": str(acp_session_id),
            "role": str(role),
            "model_id": str(model_id),
            "cwd": str(cwd),
            "clean_profile_dir": str(clean_profile_dir),
            "trace_jsonl_path": str(trace_jsonl_path),
            "node_id": str(node_id),
            "updated_at": int(time.time()),
        }
        with self._lock:
            sessions = self._load_unlocked()
            sessions[str(session_id)] = rec
            self._save_unlocked(sessions)
        return rec

    def get(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._load_unlocked().get(str(session_id))

    def list_all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return dict(self._load_unlocked())


def extract_acp_tool_output(upd: dict[str, Any], *, max_chars: int = 4500) -> str:
    """从 ACP tool_call_update 提取完整工具正文（合并 content 数组与 rawOutput，避免仅存 metadata 丢 stdout）。"""
    parts: list[str] = []
    content = upd.get("content")
    if isinstance(content, str) and content.strip():
        parts.append(content.strip())
    elif isinstance(content, list):
        for blk in content:
            if isinstance(blk, str) and blk.strip():
                parts.append(blk.strip())
            elif isinstance(blk, dict):
                btype = str(blk.get("type") or "")
                inner = blk.get("content")
                if isinstance(blk.get("text"), str) and blk["text"].strip():
                    parts.append(blk["text"].strip())
                elif isinstance(inner, dict) and isinstance(inner.get("text"), str) and inner["text"].strip():
                    parts.append(inner["text"].strip())
                elif isinstance(inner, str) and inner.strip():
                    parts.append(inner.strip())
                elif btype == "diff" or blk.get("newText") is not None:
                    fp = str(blk.get("path") or "")
                    nt = str(blk.get("newText") or "")[:1200]
                    parts.append(f"[diff {fp}]\n{nt}")
                elif blk.get("output") is not None:
                    parts.append(str(blk.get("output")))
    raw_out = upd.get("rawOutput")
    if raw_out is not None:
        if isinstance(raw_out, str) and raw_out.strip():
            parts.append(raw_out.strip())
        elif isinstance(raw_out, dict):
            meta_only = set(raw_out.keys()) <= {"metadata"} and isinstance(raw_out.get("metadata"), dict)
            if (not parts) or (not meta_only):
                parts.append(json.dumps(raw_out, ensure_ascii=False))
        else:
            parts.append(json.dumps(raw_out, ensure_ascii=False))
    merged = redact_sensitive_text("\n".join(p for p in parts if p).strip())
    if len(merged) <= max_chars:
        return merged
    head = int(max_chars * 0.45)
    tail = int(max_chars * 0.50)
    return f"{merged[:head]}\n…[工具输出省略 {len(merged) - head - tail} 字]…\n{merged[-tail:]}"
