"""GreatWall v0.5 Claude 原生 API-Key 驱动（`runtime/claude_sdk_driver.py`）。

合规红线（M-18，不可妥协）：
- **强制显式 `ANTHROPIC_API_KEY`**：严禁蹭个人 Claude Pro/Max 订阅 OAuth（`~/.claude`）。
  即使本机已安装 `claude` CLI 且已登录个人订阅，只要未显式提供 `ANTHROPIC_API_KEY`，
  本驱动一律 Fail-Closed 拒绝启动，并自动将 `CLAUDE_CONFIG_DIR` 隔离至独立干净目录。

核心能力（严格实现 7 方法 `HarnessSessionDriver` 契约）：
1. 走官方 `claude -p --output-format stream-json --verbose` + `--strict-mcp-config` + `--setting-sources ""`，
   彻底屏蔽用户本机全局插件/MCP 串味；
2. 探索期按 `readonly` / `zero_local_tools` / `allow_web_search` 精确通过 `--disallowedTools` 收口本地工具；
3. 实时解析 `stream-json` 里的 `assistant` / `tool_use` / `result` 精确 `usage`（`input + cache_creation + cache_read`），
   支持 `should_stop_on_step` 安全间隙刹停、429/overloaded 冷却归一化及 `FACT_LOG` 轨迹写边；
4. 原生支持 `fork_session()`（官方 `--resume <parent_sid> --fork-session` 无损只读分叉并热换挂载海报会 5 工具 MCP）。
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .hardening import (
    IncrementalJsonLineBuffer,
    atomic_write_text_retry,
    build_hardened_env,
    redact_sensitive_text,
)
from .sanitizers import probe_harness_installation
from .session_interface import (
    HarnessSessionDriver,
    PersistedSessionRef,
    SessionHandle,
    SessionSpec,
    StreamEvent,
    UnifiedTurnResult,
    UsageSnapshot,
    build_harness_mcp_namespace_hint,
)
from .session_store import RuntimeSessionStore
from .trace_projection import FactLogEdgeRecorder

_WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit", "Bash")
_ALL_LOCAL_TOOLS = (*_WRITE_TOOLS, "Read", "Glob", "Grep", "LS", "TodoWrite", "Task", "Agent")
_WEB_TOOLS = ("WebSearch", "WebFetch")
_DEFAULT_CLAUDE_WINDOW = 200_000


class ClaudeApiKeyRequiredError(PermissionError):
    """M-18 防封红线异常：缺少显式 ANTHROPIC_API_KEY 时严禁蹭个人订阅 OAuth。"""


class ClaudeSdkDriver(HarnessSessionDriver):
    """基于官方 Claude CLI `stream-json` 协议且强制 API-Key 合规校验的原生驱动。"""

    harness_name = "claude"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        claude_bin: str | None = None,
        session_store: RuntimeSessionStore | None = None,
        process_registry: Any | None = None,
    ) -> None:
        self._explicit_api_key = str(api_key or "").strip()
        self._claude_bin = str(claude_bin or "").strip()
        self._store = session_store
        self._proc_reg = process_registry
        self._lock = threading.RLock()
        self._active_procs: dict[str, subprocess.Popen[bytes]] = {}
        self._cancel_flags: dict[str, threading.Event] = {}

    def _require_api_key(self) -> str:
        key = self._explicit_api_key or str(os.environ.get("ANTHROPIC_API_KEY") or "").strip()
        if not key:
            raise ClaudeApiKeyRequiredError(
                "M-18 合规阻断：ClaudeSdkDriver 强制要求显式配置 ANTHROPIC_API_KEY，"
                "严禁借用个人 Claude Pro/Max 订阅 OAuth 运行无人值守科研循环！"
            )
        return key

    def _resolve_binary(self) -> str:
        if self._claude_bin and Path(self._claude_bin).is_file():
            return self._claude_bin
        probe = probe_harness_installation("claude")
        cli_bin = str(probe.get("cli_bin") or "").strip()
        if not cli_bin:
            raise FileNotFoundError("未检测到官方 `claude` CLI，请先安装 Claude Code CLI 并设置 ANTHROPIC_API_KEY")
        return cli_bin

    def _write_mcp_config(self, cfg_dir: Path, mcp_url: str) -> Path:
        cfg_dir.mkdir(parents=True, exist_ok=True)
        cfg_path = cfg_dir / "mcp_config.json"
        doc = {
            "mcpServers": {
                "greatwall": {
                    "type": "http",
                    "url": str(mcp_url),
                }
            }
        }
        atomic_write_text_retry(cfg_path, json.dumps(doc, ensure_ascii=False, indent=2))
        return cfg_path

    def _disallowed_tools_for(self, *, readonly: bool, zero_local_tools: bool, allow_web_search: bool) -> list[str]:
        blocked: list[str] = ["Agent", "Task", "SlashCommand", "Skill"]
        if zero_local_tools:
            blocked.extend(_ALL_LOCAL_TOOLS)
        elif readonly:
            blocked.extend(_WRITE_TOOLS)
        if not allow_web_search:
            blocked.extend(_WEB_TOOLS)
        return sorted(set(blocked))

    def open_session(self, spec: SessionSpec) -> SessionHandle:
        self._require_api_key()
        self._resolve_binary()
        clean_home = Path(spec.clean_root or (Path(spec.workspace_root) / ".greatwall_runtime" / "claude_homes" / spec.logical_sid))
        clean_home.mkdir(parents=True, exist_ok=True)
        mcp_cfg = self._write_mcp_config(clean_home, spec.mcp_url)

        native_sid = ""
        if spec.resume_ref and spec.resume_ref.native_session_id and not spec.resume_ref.broken:
            native_sid = spec.resume_ref.native_session_id

        guidance = build_harness_mcp_namespace_hint("claude")
        full_sys = f"{spec.system_prompt_md}\n\n{guidance}".strip() if spec.system_prompt_md else guidance

        ref = PersistedSessionRef(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=str(Path(spec.cwd).resolve()),
            role=spec.role,
            node_id=spec.node_id,
            model=spec.model,
            clean_home_dir=str(clean_home),
            trace_jsonl_path=spec.trace_jsonl_path,
            resumable=bool(native_sid),
        )
        handle = SessionHandle(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=str(Path(spec.cwd).resolve()),
            role=spec.role,
            model=spec.model,
            readonly=bool(spec.readonly),
            clean_home_dir=str(clean_home),
            trace_jsonl_path=spec.trace_jsonl_path,
            ref=ref,
            extra={
                "workspace_root": spec.workspace_root,
                "mcp_url": spec.mcp_url,
                "mcp_cfg_path": str(mcp_cfg),
                "system_prompt_md": full_sys,
                "zero_local_tools": bool(spec.zero_local_tools),
                "allow_web_search": bool(spec.allow_web_search),
                "fork_from_native_sid": "",
            },
        )
        if self._store is not None:
            self._store.put(ref)
        return handle

    def fork_session(
        self,
        parent_ref: PersistedSessionRef,
        *,
        new_logical_sid: str,
        new_cwd: str,
        new_mcp_url: str,
        readonly: bool = True,
        extra_system_prompt: str = "",
        clean_root: str = "",
        trace_jsonl_path: str = "",
    ) -> SessionHandle:
        self._require_api_key()
        self._resolve_binary()
        if not parent_ref.native_session_id:
            raise ValueError("Claude fork_session 缺少父会话 native_session_id")
        # 复用父会话隔离 CLAUDE_CONFIG_DIR（保证 --resume <parent_sid> --fork-session 可读历史）
        cfg_home = Path(parent_ref.clean_home_dir or clean_root or new_cwd)
        mcp_dir = Path(clean_root) if clean_root else (cfg_home / f"fork_{new_logical_sid}")
        mcp_cfg = self._write_mcp_config(mcp_dir, new_mcp_url)
        guidance = build_harness_mcp_namespace_hint("claude")
        sys_append = f"{extra_system_prompt}\n\n{guidance}".strip() if extra_system_prompt else guidance

        ref = PersistedSessionRef(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id="",
            cwd=str(Path(new_cwd).resolve()),
            role=parent_ref.role,
            node_id=parent_ref.node_id,
            model=parent_ref.model,
            clean_home_dir=str(cfg_home),
            trace_jsonl_path=trace_jsonl_path,
            resumable=False,
        )
        handle = SessionHandle(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id="",
            cwd=str(Path(new_cwd).resolve()),
            role=parent_ref.role,
            model=parent_ref.model,
            readonly=bool(readonly),
            clean_home_dir=str(cfg_home),
            trace_jsonl_path=trace_jsonl_path,
            ref=ref,
            extra={
                "workspace_root": "",
                "mcp_url": new_mcp_url,
                "mcp_cfg_path": str(mcp_cfg),
                "system_prompt_md": sys_append,
                "zero_local_tools": False,
                "allow_web_search": False,
                "fork_from_native_sid": parent_ref.native_session_id,
            },
        )
        if self._store is not None:
            self._store.put(ref)
        return handle

    def set_readonly(self, handle: SessionHandle, readonly: bool, *, phase: str = "") -> None:
        handle.readonly = bool(readonly)
        if phase:
            handle.extra["phase"] = phase

    def run_turn(
        self,
        handle: SessionHandle,
        prompt_text: str,
        *,
        timeout_sec: float = 900.0,
        idle_timeout_sec: float = 300.0,
        on_event: Callable[[StreamEvent], None] | None = None,
        should_stop_on_step: Callable[[UsageSnapshot], str | None] | None = None,
    ) -> UnifiedTurnResult:
        api_key = self._require_api_key()
        cli_bin = self._resolve_binary()
        disallowed = self._disallowed_tools_for(
            readonly=handle.readonly,
            zero_local_tools=bool(handle.extra.get("zero_local_tools", False)),
            allow_web_search=bool(handle.extra.get("allow_web_search", False)),
        )
        cmd: list[str] = [
            cli_bin,
            "-p",
            prompt_text,
            "--output-format",
            "stream-json",
            "--verbose",
            "--strict-mcp-config",
            "--mcp-config",
            str(handle.extra.get("mcp_cfg_path") or ""),
            "--setting-sources",
            "",
            "--permission-mode",
            "bypassPermissions",
            "--disallowedTools",
            ",".join(disallowed),
        ]
        if handle.model:
            cmd.extend(["--model", handle.model])
        sys_md = str(handle.extra.get("system_prompt_md") or "").strip()
        if sys_md and not handle.native_session_id:
            cmd.extend(["--append-system-prompt", sys_md])
        fork_src = str(handle.extra.get("fork_from_native_sid") or "").strip()
        if fork_src and not handle.native_session_id:
            cmd.extend(["--resume", fork_src, "--fork-session"])
        elif handle.native_session_id:
            cmd.extend(["--resume", handle.native_session_id])

        env = build_hardened_env(
            overrides={
                "ANTHROPIC_API_KEY": api_key,
                "CLAUDE_CONFIG_DIR": handle.clean_home_dir,
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            },
            strip_keys=("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN"),
        )
        cancel_ev = threading.Event()
        with self._lock:
            self._cancel_flags[handle.logical_sid] = cancel_ev

        proc = subprocess.Popen(
            cmd,
            cwd=handle.cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        with self._lock:
            self._active_procs[handle.logical_sid] = proc
        if self._proc_reg is not None:
            try:
                self._proc_reg.register(proc.pid, role=f"claude:{handle.logical_sid}", cmdline_hint="claude")
            except Exception:
                pass

        usage = UsageSnapshot(context_window_size=_DEFAULT_CLAUDE_WINDOW, source="exact")
        text_parts: list[str] = []
        stop_reason = "end_turn"
        wm_trig = ""
        err_msg = ""
        err_code = ""
        fact_rec = (
            FactLogEdgeRecorder(
                workspace_root=str(handle.extra.get("workspace_root") or ""),
                node_id=handle.ref.node_id if handle.ref else "",
                session_id=handle.logical_sid,
            )
            if handle.extra.get("workspace_root")
            else None
        )
        trace_fp = Path(handle.trace_jsonl_path) if handle.trace_jsonl_path else None
        if trace_fp:
            trace_fp.parent.mkdir(parents=True, exist_ok=True)

        buf = IncrementalJsonLineBuffer()
        t0 = time.monotonic()
        try:
            assert proc.stdout is not None
            while True:
                if cancel_ev.is_set():
                    stop_reason = "cancelled"
                    proc.terminate()
                    break
                if time.monotonic() - t0 > timeout_sec:
                    stop_reason = "timeout"
                    err_msg = f"Claude turn timeout ({timeout_sec:.0f}s)"
                    proc.terminate()
                    break
                chunk = proc.stdout.readline()
                if not chunk:
                    break
                for obj in buf.feed(chunk):
                    if not isinstance(obj, dict):
                        continue
                    sid_seen = str(obj.get("session_id") or "").strip()
                    if sid_seen and not handle.native_session_id:
                        handle.native_session_id = sid_seen
                        handle.extra["fork_from_native_sid"] = ""
                        if handle.ref:
                            handle.ref.native_session_id = sid_seen
                            handle.ref.resumable = True
                        if self._store is not None:
                            self._store.mark_resumable(handle.logical_sid, sid_seen)
                    etype = str(obj.get("type") or "")
                    if trace_fp:
                        try:
                            with trace_fp.open("a", encoding="utf-8") as tf:
                                tf.write(json.dumps(obj, ensure_ascii=False) + "\n")
                        except OSError:
                            pass
                    if etype == "assistant":
                        msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
                        u = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
                        if u:
                            inp = int(u.get("input_tokens") or 0)
                            cc = int(u.get("cache_creation_input_tokens") or 0)
                            cr = int(u.get("cache_read_input_tokens") or 0)
                            out = int(u.get("output_tokens") or 0)
                            usage.input_tokens = inp
                            usage.cached_read_tokens = cr
                            usage.output_tokens += out
                            usage.context_used_tokens = inp + cc + cr
                            if should_stop_on_step is not None:
                                trig = should_stop_on_step(usage)
                                if trig:
                                    wm_trig = trig
                                    stop_reason = "watermark_stop"
                                    proc.terminate()
                                    break
                        for blk in msg.get("content") or []:
                            if not isinstance(blk, dict):
                                continue
                            btype = str(blk.get("type") or "")
                            if btype == "text" and blk.get("text"):
                                text_parts.append(str(blk["text"]))
                            elif btype == "tool_use":
                                tn = str(blk.get("name") or "")
                                ti = blk.get("input") if isinstance(blk.get("input"), dict) else {}
                                if fact_rec is not None:
                                    fact_rec.observe_tool_call(tool_name=tn, tool_input=ti)
                                if on_event is not None:
                                    on_event(StreamEvent(kind="tool_start", session_id=handle.logical_sid, tool_name=tn, tool_input=ti))
                    elif etype == "result":
                        if obj.get("is_error"):
                            err_msg = str(obj.get("result") or obj.get("error") or "claude_result_error")
                            low = err_msg.lower()
                            if "rate_limit" in low or "429" in low or "overloaded" in low:
                                stop_reason = "usage_limit"
                                err_code = "CLAUDE_RATE_LIMIT"
                            else:
                                stop_reason = "error"
                        elif obj.get("result") and not text_parts:
                            text_parts.append(str(obj["result"]))
            proc.wait(timeout=10.0)
            stderr_txt = ""
            if proc.stderr is not None:
                try:
                    stderr_txt = proc.stderr.read().decode("utf-8", errors="replace").strip()
                except Exception:
                    pass
            if proc.returncode not in (0, None) and stop_reason == "end_turn":
                stop_reason = "error"
                err_msg = redact_sensitive_text(stderr_txt or f"claude exit={proc.returncode}")
        finally:
            with self._lock:
                self._active_procs.pop(handle.logical_sid, None)
                self._cancel_flags.pop(handle.logical_sid, None)
            if self._proc_reg is not None:
                try:
                    self._proc_reg.unregister(proc.pid)
                except Exception:
                    pass

        ok = stop_reason in ("end_turn", "watermark_stop")
        return UnifiedTurnResult(
            session_id=handle.logical_sid,
            ok=ok,
            assistant_text="\n".join(text_parts).strip(),
            stop_reason=stop_reason,
            watermark_trigger=wm_trig,
            error_message=err_msg,
            error_code=err_code,
            retryable=stop_reason == "usage_limit",
            usage=usage,
        )

    def steer(self, handle: SessionHandle, message_text: str) -> bool:
        return False

    def cancel(self, handle: SessionHandle, *, reason: str = "cancelled") -> None:
        with self._lock:
            ev = self._cancel_flags.get(handle.logical_sid)
            proc = self._active_procs.get(handle.logical_sid)
        if ev is not None:
            ev.set()
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass

    def close_session(self, handle: SessionHandle, *, archive: bool = False) -> None:
        self.cancel(handle, reason="close_session")

    def close(self) -> None:
        with self._lock:
            procs = list(self._active_procs.values())
            self._active_procs.clear()
        for p in procs:
            try:
                p.terminate()
            except Exception:
                pass
