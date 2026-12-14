"""GreatWall v0.5 Claude Code 防腐适配器（严格 ANTHROPIC_API_KEY 防封 + RoleViewSpec + 静止看门狗）。"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from ...contracts import (
    HarnessSessionDriver,
    LocalAccessLevel,
    PersistedSessionRef,
    RoleViewSpec,
    SessionHandle,
    SessionSpec,
    StreamEvent,
    UnifiedTurnResult,
    UsageSnapshot,
    build_harness_mcp_namespace_hint,
)
from ...env_probe import probe_harness_installation
from ...hardening import (
    IncrementalJsonLineBuffer,
    atomic_write_text_retry,
    build_hardened_env,
    redact_sensitive_text,
)
from ...liveness import (
    DEFAULT_CANCEL_SETTLE_SEC,
    DEFAULT_IDLE_TIMEOUT_SEC,
    TurnLivenessPolicy,
    TurnLivenessTracker,
)
from ...session_store import RuntimeSessionStore
from ...trace_projection import FactLogEdgeRecorder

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
        cli_bin = str(probe.get("cli_binary") or probe.get("cli_bin") or "").strip()
        if not cli_bin:
            raise FileNotFoundError("未检测到官方 `claude` CLI，请先安装 Claude Code CLI 并设置 ANTHROPIC_API_KEY")
        return cli_bin

    def _write_mcp_config(self, cfg_dir: Path, mcp_url: str) -> Path:
        cfg_dir.mkdir(parents=True, exist_ok=True)
        cfg_path = cfg_dir / "mcp_config.json"
        doc = {"mcpServers": {"greatwall": {"type": "http", "url": str(mcp_url)}}}
        atomic_write_text_retry(cfg_path, json.dumps(doc, ensure_ascii=False, indent=2))
        return cfg_path

    def _disallowed_tools_for(self, *, local_access: LocalAccessLevel, allow_web_search: bool) -> list[str]:
        blocked: list[str] = ["Agent", "Task", "SlashCommand", "Skill", "EnterPlanMode", "ExitPlanMode"]
        if local_access == LocalAccessLevel.NONE:
            blocked.extend(_ALL_LOCAL_TOOLS)
        elif local_access == LocalAccessLevel.READONLY:
            blocked.extend(_WRITE_TOOLS)
        if not allow_web_search:
            blocked.extend(_WEB_TOOLS)
        return sorted(set(blocked))

    def open_session(self, spec: SessionSpec) -> SessionHandle:
        self._require_api_key()
        self._resolve_binary()
        view: RoleViewSpec = spec.effective_view()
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
            role="conference_participant" if view.logical_role == "conference_participant" else view.canonical_role,
            node_id=spec.node_id,
            model=spec.model,
            clean_home_dir=str(clean_home),
            trace_jsonl_path=spec.trace_jsonl_path,
            workspace_root=spec.workspace_root,
            resumable=bool(native_sid),
            extra={
                "logical_role": view.logical_role,
                **({"conference_id": spec.conference_id} if spec.conference_id else {}),
            },
        )
        handle = SessionHandle(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=str(Path(spec.cwd).resolve()),
            role=view.canonical_role,
            model=spec.model,
            readonly=view.readonly,
            clean_home_dir=str(clean_home),
            trace_jsonl_path=spec.trace_jsonl_path,
            view=view,
            ref=ref,
            extra={
                "workspace_root": spec.workspace_root,
                "mcp_url": spec.mcp_url,
                "mcp_cfg_path": str(mcp_cfg),
                "system_prompt_md": full_sys,
                "local_access": view.local_access,
                "allow_web_search": view.allow_web_search,
                "fork_from_native_sid": "",
            },
        )
        if self._store is not None:
            self._store.upsert(ref)
        return handle

    def fork_session(
        self,
        parent_ref: PersistedSessionRef,
        *,
        new_logical_sid: str,
        new_cwd: str,
        new_mcp_url: str,
        workspace_root: str = "",
        conference_id: str = "",
        readonly: bool = True,
        extra_system_prompt: str = "",
        clean_root: str = "",
        trace_jsonl_path: str = "",
    ) -> SessionHandle:
        self._require_api_key()
        self._resolve_binary()
        if not parent_ref.native_session_id:
            raise ValueError("Claude fork_session 缺少父会话 native_session_id")
        eff_ws = str(workspace_root or parent_ref.workspace_root or "")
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
            role="conference_participant" if (conference_id or readonly) else parent_ref.role,
            node_id=parent_ref.node_id,
            model=parent_ref.model,
            clean_home_dir=str(cfg_home),
            trace_jsonl_path=trace_jsonl_path,
            workspace_root=eff_ws,
            resumable=False,
            extra={
                "forked_from": parent_ref.native_session_id,
                **({"conference_id": conference_id} if conference_id else {}),
            },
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
                "workspace_root": eff_ws,
                "mcp_url": new_mcp_url,
                "mcp_cfg_path": str(mcp_cfg),
                "system_prompt_md": sys_append,
                "local_access": LocalAccessLevel.READONLY if readonly else LocalAccessLevel.WORKSPACE_RW,
                "allow_web_search": False,
                "fork_from_native_sid": parent_ref.native_session_id,
            },
        )
        if self._store is not None:
            self._store.upsert(ref)
        return handle

    def set_readonly(self, handle: SessionHandle, readonly: bool, *, phase: str = "") -> None:
        handle.readonly = bool(readonly)
        if handle.extra.get("local_access") != LocalAccessLevel.NONE:
            handle.extra["local_access"] = LocalAccessLevel.READONLY if readonly else LocalAccessLevel.WORKSPACE_RW
        if phase:
            handle.extra["phase"] = phase

    def run_turn(
        self,
        handle: SessionHandle,
        prompt_text: str,
        *,
        idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC,
        liveness: TurnLivenessPolicy | None = None,
        on_event: Callable[[StreamEvent], None] | None = None,
        should_stop_on_step: Callable[[UsageSnapshot], str | None] | None = None,
        timeout_sec: float | None = None,
    ) -> UnifiedTurnResult:
        api_key = self._require_api_key()
        cli_bin = self._resolve_binary()
        eff_policy = liveness or TurnLivenessPolicy(
            idle_timeout_sec=float(idle_timeout_sec or DEFAULT_IDLE_TIMEOUT_SEC),
            soft_deadline_sec=float(timeout_sec) if timeout_sec is not None else None,
        )
        tracker = TurnLivenessTracker(eff_policy)

        local_acc = handle.extra.get("local_access")
        if not isinstance(local_acc, LocalAccessLevel):
            local_acc = LocalAccessLevel.READONLY if handle.readonly else LocalAccessLevel.WORKSPACE_RW
        disallowed = self._disallowed_tools_for(
            local_access=local_acc,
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
        proc_rec_id = ""
        if self._proc_reg is not None:
            try:
                proc_rec_id = self._proc_reg.register(
                    pid=proc.pid, owner_harness="claude", kind="cli_turn", command=cmd, meta={"logical_sid": handle.logical_sid}
                )
            except Exception:
                pass

        line_q: queue.Queue[bytes | None] = queue.Queue()

        def _reader() -> None:
            try:
                assert proc.stdout is not None
                while True:
                    chunk = proc.stdout.readline()
                    if not chunk:
                        break
                    line_q.put(chunk)
            finally:
                line_q.put(None)

        threading.Thread(target=_reader, daemon=True).start()

        usage = UsageSnapshot(context_window_size=_DEFAULT_CLAUDE_WINDOW, source="exact")
        text_parts: list[str] = []
        stop_reason = "end_turn"
        wm_trig = ""
        err_msg = ""
        err_code = ""
        t0 = time.time()
        fact_rec = (
            FactLogEdgeRecorder(
                workspace_root=str(handle.extra.get("workspace_root") or ""),
                role=handle.role,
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
        try:
            while True:
                if cancel_ev.is_set():
                    stop_reason = "cancelled"
                    proc.terminate()
                    break
                stalled, stall_reason = tracker.check_stalled()
                if stalled:
                    stop_reason = "timeout"
                    err_code = "IDLE_TIMEOUT" if stall_reason == "idle_timeout" else "SOFT_DEADLINE"
                    err_msg = f"Claude 回合看门狗触发 ({stall_reason}, idle={eff_policy.idle_timeout_sec:.0f}s)"
                    proc.terminate()
                    break
                try:
                    chunk = line_q.get(timeout=0.5)
                except queue.Empty:
                    continue
                if chunk is None:
                    break
                tracker.mark_activity()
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
                            if should_stop_on_step is not None and not tracker.has_in_flight_tools:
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
                            elif btype == "thinking" and blk.get("thinking"):
                                if on_event is not None:
                                    on_event(StreamEvent(kind="thinking", session_id=handle.logical_sid, text=str(blk["thinking"])))
                            elif btype == "tool_use":
                                cid = str(blk.get("id") or "")
                                tn = str(blk.get("name") or "")
                                ti = blk.get("input") if isinstance(blk.get("input"), dict) else {}
                                tracker.tool_started(cid or tn)
                                if on_event is not None:
                                    on_event(StreamEvent(kind="tool_start", session_id=handle.logical_sid, tool_call_id=cid, tool_name=tn, tool_input=ti))
                    elif etype == "user":
                        msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
                        for blk in msg.get("content") or []:
                            if isinstance(blk, dict) and blk.get("type") == "tool_result":
                                cid = str(blk.get("tool_use_id") or "")
                                tracker.tool_finished(cid)
                                if fact_rec is not None:
                                    fact_rec.record_native_tool_completion(
                                        tool_name=str(blk.get("name") or "tool"),
                                        tool_input={},
                                        is_error=bool(blk.get("is_error", False)),
                                    )
                    elif etype == "result":
                        tracker.clear_in_flight_tools()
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
                if stop_reason == "watermark_stop":
                    break
            try:
                proc.wait(timeout=eff_policy.cancel_settle_sec)
            except subprocess.TimeoutExpired:
                proc.kill()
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
            if self._proc_reg is not None and proc_rec_id:
                try:
                    self._proc_reg.unregister(proc_rec_id)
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
            duration_sec=time.time() - t0,
        )

    def steer(self, handle: SessionHandle, message_text: str) -> bool:
        return False

    def cancel(
        self,
        handle: SessionHandle,
        *,
        reason: str = "cancelled",
        wait_settled_sec: float = DEFAULT_CANCEL_SETTLE_SEC,
    ) -> None:
        with self._lock:
            ev = self._cancel_flags.get(handle.logical_sid)
            proc = self._active_procs.get(handle.logical_sid)
        if ev is not None:
            ev.set()
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=max(1.0, float(wait_settled_sec)))
            except Exception:
                try:
                    proc.kill()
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
