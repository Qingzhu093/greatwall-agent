"""Antigravity (`agy acp`) 与标准 ACP v2/v1 双栈传输客户端（防腐隔离层）。

本版核心升级：
1. 接入全院唯一流式静止看门狗 `TurnLivenessPolicy` / `TurnLivenessTracker`：
   默认零整轮短墙钟硬杀，只要有流式活动或在途工具就自动续命；
2. `set_model()` 针对 `agy` 启动瞬间模型目录未就绪导致的瞬态 `-32602 Unknown model ID`
   增加最多 3 次退避重试（0.5s → 1.5s → 3.0s），仍失败则严格抛错绝不静默降级；
3. 彻底剥离双轨旧 `driver.py`，自包含轻量传输请求/结果对象。
"""

from __future__ import annotations

import base64
import json
import os
import queue
import re
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ....evaluators.win32_job_guard import win32_job_guard
from ...env_probe import SanitizedLaunchSpec, sync_refreshed_auth_back
from ...hardening import (
    IncrementalJsonLineBuffer,
    OrphanProcessLedger,
    SleepAwareDeadline,
    redact_sensitive_text,
    terminate_process_tree,
)
from ...liveness import DEFAULT_IDLE_TIMEOUT_SEC, TurnLivenessPolicy, TurnLivenessTracker
from ...trace_projection import extract_acp_tool_output as _extract_acp_tool_output

_AGY_FAKE_END_TURN_MARKER = "\n⚠ agent executor error:"
_WRITE_OR_EXEC_TOOL_NAMES = frozenset({"shell", "bash", "code_execution", "exec_command", "write", "edit", "patch", "apply_patch"})
_WRITE_OR_EXEC_KINDS = frozenset({"execute", "edit"})
_DANGEROUS_MASS_KILL_RE = re.compile(
    r"(?is)("
    r"get-process\b[^;\n]*\|\s*stop-process\b"
    r"|stop-process\b[^\n]*-name\b"
    r"|taskkill\b[^\n]*/im\b"
    r"|\b(killall|pkill)\b"
    r"|wmic\b[^\n]*process\b[^\n]*delete\b"
    r")"
)
_SET_MODEL_RETRY_BACKOFFS: tuple[float, ...] = (1.0, 2.0, 4.0, 6.0)


@dataclass(frozen=True)
class AcpCapabilities:
    """底层 ACP 协议握手能力快照（仅限 ACP 传输层内部诊断）。"""

    harness: str
    supports_fork: bool = False
    supports_acp_v2: bool = False
    watermark_source: str = "proxy_bytes"
    supports_compaction: bool = False
    supports_steer: bool = False
    supports_http_mcp: bool = True


@dataclass
class AcpSessionRequest:
    """底层 ACP `session/new` / `session/resume` 传输请求参数。"""

    session_id: str
    role: str
    cwd: str
    workspace_root: str
    system_prompt_md: str = ""
    mcp_servers: list[dict[str, Any]] = field(default_factory=list)
    node_id: str = ""
    review_id: str = ""
    conference_id: str = ""
    stage1_blind_zero_tools: bool = False
    allow_web_search: bool = False
    fork_from_session_id: str = ""
    resume_session_id: str = ""


@dataclass
class AcpTurnOutcome:
    """底层 ACP 单回合原始结果对象。"""

    session_id: str
    ok: bool
    assistant_text: str = ""
    stop_reason: str = "end_turn"
    error_message: str = ""
    usage_tokens: int = 0
    context_used_tokens: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_read_tokens: int = 0
    context_window_size: int = 0
    background_tasks: list[dict[str, Any]] = field(default_factory=list)
    denied_tool_attempts: list[str] = field(default_factory=list)
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    protocol_version: str = "v1"


DriverCapabilities = AcpCapabilities
SessionRequest = AcpSessionRequest
TurnOutcome = AcpTurnOutcome


def _is_transient_unknown_model_err(exc: Exception) -> bool:
    txt = str(exc or "").lower()
    return ("-32602" in txt or "unknown model" in txt or "model not found" in txt)


class AcpSessionDriver:
    """纯 Python ACP v2/v1 双栈传输客户端。"""

    def __init__(
        self,
        launch_spec: SanitizedLaunchSpec,
        *,
        orphan_ledger: OrphanProcessLedger | None = None,
        init_timeout_sec: float = 25.0,
    ) -> None:
        self._spec = launch_spec
        self._orphan_ledger = orphan_ledger
        self._init_timeout_sec = max(3.0, float(init_timeout_sec))
        self._proc: subprocess.Popen[bytes] | None = None
        self._job_ctx: Any = None
        self._next_id = 0
        self._id_lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending_rpc: dict[int, queue.Queue[dict[str, Any] | None]] = {}
        self._notif_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._stream_closed = threading.Event()
        self._stderr_tail: list[str] = []
        self._closed = False
        self._is_v2 = False
        self._agent_capabilities: dict[str, Any] = {}
        self._server_info: dict[str, Any] = {}
        self._session_map: dict[str, str] = {}
        self._readonly_acp_sids: set[str] = set()

    @classmethod
    def for_harness(
        cls,
        harness: str,
        *,
        role: str,
        cwd: str,
        clean_root: str,
        system_prompt_md: str = "",
        stage1_blind_zero_tools: bool = False,
        allow_web_search: bool = False,
        binary_override: str | None = None,
        orphan_ledger: OrphanProcessLedger | None = None,
    ) -> "AcpSessionDriver":
        from ...sanitizers import build_sanitized_launch_spec

        spec = build_sanitized_launch_spec(
            harness,
            role=role,
            cwd=cwd,
            clean_root=clean_root,
            system_prompt_md=system_prompt_md,
            stage1_blind_zero_tools=stage1_blind_zero_tools,
            allow_web_search=allow_web_search,
            binary_override=binary_override,
        )
        return cls(spec, orphan_ledger=orphan_ledger)

    @property
    def launch_spec(self) -> SanitizedLaunchSpec:
        return self._spec

    @property
    def capabilities(self) -> AcpCapabilities:
        ac = self._agent_capabilities
        sess_caps = (
            ac.get("session") if isinstance(ac.get("session"), dict)
            else (ac.get("sessionCapabilities") if isinstance(ac.get("sessionCapabilities"), dict) else {})
        )
        mcp_caps = (
            sess_caps.get("mcp") if isinstance(sess_caps.get("mcp"), dict)
            else (ac.get("mcpCapabilities") if isinstance(ac.get("mcpCapabilities"), dict) else {})
        )
        top_meta = self._server_info.get("_meta") if isinstance(self._server_info.get("_meta"), dict) else {}
        steering_meta = top_meta.get("steering") if isinstance(top_meta.get("steering"), dict) else {}
        supports_fork = bool(
            self._spec.supports_fork
            and (self._is_v2 or ac.get("fork") or ac.get("sessionFork") or ("fork" in sess_caps))
        )
        watermark = "exact_usage" if (ac.get("usageReporting") or self._is_v2) else "proxy_bytes"
        return AcpCapabilities(
            harness=self._spec.harness,
            supports_fork=supports_fork,
            supports_acp_v2=self._is_v2,
            watermark_source=watermark,
            supports_compaction=bool(ac.get("compaction") or ("compaction" in sess_caps)),
            supports_steer=bool(self._is_v2 or steering_meta.get("supported")),
            supports_http_mcp=bool(mcp_caps.get("http") is not False and (mcp_caps.get("http") is not None or self._spec.supports_http_mcp)),
        )

    def start(self) -> dict[str, Any]:
        if self._proc is not None:
            return self._server_info
        popen_kwargs: dict[str, Any] = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "cwd": self._spec.cwd,
            "env": self._spec.env,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        self._proc = subprocess.Popen(self._spec.command, **popen_kwargs)
        self._job_ctx = win32_job_guard(self._proc.pid, enforce_memory_limit=False)
        self._job_ctx.__enter__()
        if self._orphan_ledger is not None:
            self._orphan_ledger.register(
                pid=self._proc.pid,
                harness=self._spec.harness,
                session_id="acp-daemon",
                cmd_hint=" ".join(self._spec.command[:3]),
            )

        threading.Thread(target=self._stdout_reader, daemon=True).start()
        threading.Thread(target=self._stderr_reader, daemon=True).start()

        try:
            try:
                init_res = self._call_rpc(
                    "initialize",
                    {
                        "protocolVersion": 2,
                        "info": {"name": "greatwall-v05-acp", "version": "0.5.0"},
                        "capabilities": {},
                    },
                    timeout_sec=self._init_timeout_sec,
                )
            except RuntimeError as v2_err:
                if self._proc is None or self._proc.poll() is not None:
                    raise v2_err
                init_res = self._call_rpc(
                    "initialize",
                    {
                        "protocolVersion": 1,
                        "clientInfo": {"name": "greatwall-v05-acp", "version": "0.5.0"},
                        "clientCapabilities": {},
                    },
                    timeout_sec=self._init_timeout_sec,
                )
            self._server_info = init_res if isinstance(init_res, dict) else {}
            pv = self._server_info.get("protocolVersion")
            self._is_v2 = str(pv).startswith("2") or pv == 2
            caps = self._server_info.get("capabilities") if self._is_v2 else self._server_info.get("agentCapabilities")
            if not isinstance(caps, dict):
                caps = self._server_info.get("agentCapabilities") or self._server_info.get("capabilities") or {}
            self._agent_capabilities = caps if isinstance(caps, dict) else {}
            return self._server_info
        except Exception:
            self.close()
            raise

    def _stdout_reader(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        buf = IncrementalJsonLineBuffer()
        try:
            while True:
                chunk = self._proc.stdout.read1(8192) if hasattr(self._proc.stdout, "read1") else self._proc.stdout.readline()
                if not chunk:
                    break
                for msg in buf.feed(chunk):
                    if "method" not in msg and msg.get("id") is not None:
                        with self._pending_lock:
                            waiter = self._pending_rpc.pop(msg["id"], None)
                        if waiter is not None:
                            waiter.put(msg)
                            continue
                    self._notif_queue.put(msg)
        except Exception as exc:
            self._stderr_tail.append(f"stdout_reader_error: {redact_sensitive_text(exc)}")
        finally:
            self._stream_closed.set()
            with self._pending_lock:
                waiters = list(self._pending_rpc.values())
                self._pending_rpc.clear()
            for w in waiters:
                w.put(None)
            self._notif_queue.put(None)

    def _stderr_reader(self) -> None:
        assert self._proc is not None and self._proc.stderr is not None
        for raw in self._proc.stderr:
            line = redact_sensitive_text(raw.decode("utf-8", errors="replace").rstrip())
            if line:
                self._stderr_tail.append(line)
                if len(self._stderr_tail) > 30:
                    self._stderr_tail.pop(0)

    def _send(self, payload: dict[str, Any]) -> None:
        with self._send_lock:
            if self._proc is None or self._proc.stdin is None or self._proc.poll() is not None:
                raise RuntimeError(f"ACP 子进程已退出: {' | '.join(self._stderr_tail[-5:])}")
            wire = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self._proc.stdin.write(wire)
            self._proc.stdin.flush()

    def set_session_readonly(self, session_id: str, readonly: bool) -> None:
        acp_sid = self._session_map.get(session_id, session_id)
        if not acp_sid:
            return
        if readonly:
            self._readonly_acp_sids.add(acp_sid)
        else:
            self._readonly_acp_sids.discard(acp_sid)
        if self._spec.harness == "codex" and self._proc is not None and self._proc.poll() is None:
            try:
                self.set_mode(session_id, "read-only" if readonly else "workspace-write")
            except Exception:
                pass

    def _is_permission_denied(self, params: dict[str, Any]) -> tuple[bool, str]:
        acp_sid = str(params.get("sessionId") or "")
        subject = params.get("subject") if isinstance(params.get("subject"), dict) else {}
        tool_call = (
            params.get("toolCall") if isinstance(params.get("toolCall"), dict)
            else (subject.get("toolCall") if isinstance(subject.get("toolCall"), dict) else {})
        )
        top_title = str(params.get("title") or "").strip()
        t_name = str(tool_call.get("name") or tool_call.get("toolName") or tool_call.get("title") or top_title).strip()
        t_name_l = t_name.lower()
        t_kind = str(tool_call.get("kind") or "").strip().lower()
        raw_in = tool_call.get("rawInput") if isinstance(tool_call.get("rawInput"), dict) else {}

        if t_name in self._spec.denied_permission_tools or t_name_l in self._spec.denied_permission_tools:
            return True, t_name

        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        is_opencode_mcp_exec = self._spec.harness == "opencode" and t_name_l == "execute" and isinstance(raw_in.get("code"), str)
        is_agy_gw_mcp = (
            self._spec.harness == "antigravity"
            and (
                t_name_l.startswith("mcp_greatwall_")
                or top_title.lower().startswith("run mcp_greatwall_")
                or (
                    t_name_l == "call_mcp_tool"
                    and str(raw_in.get("ServerName") or raw_in.get("serverName") or "").strip().lower() == "greatwall"
                )
            )
        )
        is_mcp_approval = (
            bool(meta.get("is_mcp_tool_approval"))
            or top_title.lower() == "run mcp tool?"
            or t_name_l.startswith("greatwall:")
            or is_opencode_mcp_exec
            or is_agy_gw_mcp
        )
        cmd_txt = str(raw_in.get("command") or raw_in.get("CommandLine") or tool_call.get("title") or top_title)
        if acp_sid in self._readonly_acp_sids and (not is_mcp_approval) and (t_name_l in _WRITE_OR_EXEC_TOOL_NAMES or t_kind in _WRITE_OR_EXEC_KINDS):
            return True, f"readonly_phase:{t_name or t_kind}"
        if t_name_l in ("shell", "bash", "exec_command") or t_kind == "execute":
            if _DANGEROUS_MASS_KILL_RE.search(cmd_txt):
                return True, f"mass_kill_blocked:{cmd_txt[:80]}"
        if t_name_l in ("write", "edit", "patch", "apply_patch") or t_kind == "edit":
            target_p = str(raw_in.get("path") or raw_in.get("filePath") or raw_in.get("file_path") or "")
            if not target_p and isinstance(tool_call.get("locations"), list):
                target_p = " ".join(str(loc.get("path") or "") for loc in tool_call["locations"] if isinstance(loc, dict))
            norm_p = target_p.replace("\\", "/").lower()
            if "/inputs/" in norm_p or norm_p.startswith("inputs/"):
                return True, f"readonly_inputs_blocked:{target_p[:80]}"
        return False, ""

    def _handle_incoming_request(self, msg: dict[str, Any], denied_log: list[str] | None = None) -> None:
        method = str(msg.get("method") or "")
        req_id = msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if method == "session/request_permission":
            options = params.get("options") if isinstance(params.get("options"), list) else []
            is_denied, deny_reason = self._is_permission_denied(params)
            if is_denied:
                if denied_log is not None:
                    denied_log.append(deny_reason)
                opt_id = self._pick_permission_option(options, prefer_kinds=("reject_once", "reject_always"))
                outcome = {"outcome": "selected", "optionId": opt_id} if opt_id else {"outcome": "cancelled"}
            else:
                opt_id = self._pick_permission_option(options, prefer_kinds=("allow_once", "allow_always"))
                outcome = {"outcome": "selected", "optionId": opt_id} if opt_id else {"outcome": "cancelled"}
            self._send({"jsonrpc": "2.0", "id": req_id, "result": {"outcome": outcome}})
            return
        self._send({
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Client method disabled in ACP v2/v1 headless mode: {method}"},
        })

    @staticmethod
    def _pick_permission_option(options: list[Any], *, prefer_kinds: tuple[str, ...]) -> str:
        reject_mode = any(k.startswith("reject") for k in prefer_kinds)
        for want in prefer_kinds:
            candidates = [
                opt for opt in options
                if isinstance(opt, dict) and str(opt.get("kind") or "") == want and opt.get("optionId")
            ]
            if not candidates:
                continue
            if reject_mode:
                for opt in candidates:
                    oid = str(opt.get("optionId") or "").lower()
                    if "cancel" not in oid:
                        return str(opt["optionId"])
            return str(candidates[0]["optionId"])
        return ""

    def get_acp_session_id(self, session_id: str) -> str:
        return self._session_map.get(session_id, "")

    def _call_rpc(
        self,
        method: str,
        params: dict[str, Any],
        *,
        timeout_sec: float | None = 30.0,
        idle_timeout_sec: float | None = None,
        tracker: TurnLivenessTracker | None = None,
        has_in_flight_work: Any = None,
        on_notification: Any = None,
        denied_log: list[str] | None = None,
        cancel_session_id: str | None = None,
        pump_notifications: bool = False,
        turn_deadline: SleepAwareDeadline | None = None,
    ) -> Any:
        with self._id_lock:
            self._next_id += 1
            req_id = self._next_id
        resp_q: queue.Queue[dict[str, Any] | None] = queue.Queue()
        with self._pending_lock:
            if self._stream_closed.is_set():
                raise RuntimeError(f"ACP 流已关闭 ({method!r}): {' | '.join(self._stderr_tail[-5:])}")
            self._pending_rpc[req_id] = resp_q
        try:
            self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        except Exception:
            with self._pending_lock:
                self._pending_rpc.pop(req_id, None)
            raise

        hard_deadline = turn_deadline or (SleepAwareDeadline(timeout_sec) if (timeout_sec is not None and tracker is None) else None)
        eff_idle = float(idle_timeout_sec) if idle_timeout_sec is not None else float(timeout_sec or DEFAULT_IDLE_TIMEOUT_SEC)
        idle_deadline = SleepAwareDeadline(eff_idle) if tracker is None else None
        cancel_sent = False
        cancel_grace_deadline: SleepAwareDeadline | None = None
        try:
            while True:
                if cancel_sent:
                    assert cancel_grace_deadline is not None
                    if cancel_grace_deadline.remaining_sec() <= 0:
                        raise TimeoutError(f"ACP RPC {method!r} 取消后宽限超时")
                    rem = cancel_grace_deadline.remaining_sec()
                elif tracker is not None:
                    stalled, stall_reason = tracker.check_stalled()
                    if stalled:
                        if cancel_session_id and not cancel_sent:
                            cancel_sent = True
                            self.cancel_session(cancel_session_id)
                            cancel_grace_deadline = SleepAwareDeadline(max(5.0, tracker.policy.cancel_settle_sec))
                            continue
                        raise TimeoutError(f"ACP RPC {method!r} 看门狗触发 ({stall_reason}, idle={tracker.policy.idle_timeout_sec:.0f}s)")
                    rem = 0.25
                else:
                    assert idle_deadline is not None
                    if idle_timeout_sec is not None and callable(has_in_flight_work) and has_in_flight_work():
                        idle_deadline = SleepAwareDeadline(eff_idle)
                    rem = idle_deadline.remaining_sec()
                    if hard_deadline is not None:
                        rem = min(rem, hard_deadline.remaining_sec())
                    if rem <= 0:
                        if cancel_session_id and not cancel_sent:
                            cancel_sent = True
                            self.cancel_session(cancel_session_id)
                            cancel_grace_deadline = SleepAwareDeadline(15.0)
                            continue
                        raise TimeoutError(f"ACP RPC {method!r} 超时 (idle={eff_idle}s)")

                def _drain_notifs() -> None:
                    nonlocal idle_deadline
                    if not pump_notifications:
                        return
                    while True:
                        try:
                            nmsg = self._notif_queue.get_nowait()
                        except queue.Empty:
                            break
                        if nmsg is None:
                            raise RuntimeError(f"ACP 流提前关闭 ({method!r}): {' | '.join(self._stderr_tail[-5:])}")
                        if not cancel_sent:
                            if tracker is not None:
                                tracker.mark_activity()
                            elif idle_deadline is not None:
                                idle_deadline = SleepAwareDeadline(eff_idle)
                        if "id" in nmsg and nmsg["id"] is not None:
                            self._handle_incoming_request(nmsg, denied_log=denied_log)
                        elif on_notification is not None:
                            on_notification(nmsg)

                _drain_notifs()

                try:
                    resp = resp_q.get(timeout=min(rem, 0.05 if pump_notifications else 0.25))
                except queue.Empty:
                    if self._proc is not None and self._proc.poll() is not None:
                        _drain_notifs()
                        raise RuntimeError(f"ACP 子进程早退 ({method!r}, rc={self._proc.returncode}): {' | '.join(self._stderr_tail[-5:])}")
                    continue

                _drain_notifs()

                if resp is None:
                    raise RuntimeError(f"ACP 流提前关闭 ({method!r}): {' | '.join(self._stderr_tail[-5:])}")
                if "error" in resp and resp["error"] is not None:
                    raise RuntimeError(f"ACP 错误 ({method}): {redact_sensitive_text(resp['error'])}")
                res = resp.get("result")
                if cancel_sent:
                    if isinstance(res, dict):
                        return {**res, "stopReason": "timeout_cancelled"}
                    return {"stopReason": "timeout_cancelled"}
                return res
        finally:
            with self._pending_lock:
                self._pending_rpc.pop(req_id, None)

    def open_session(self, req: AcpSessionRequest) -> str:
        if self._proc is None:
            self.start()
        if req.fork_from_session_id and self.capabilities.supports_fork:
            parent_acp = self._session_map.get(req.fork_from_session_id, req.fork_from_session_id)
            res = self._call_rpc(
                "session/fork",
                {
                    "sessionId": parent_acp,
                    "cwd": req.cwd or self._spec.cwd,
                    "mcpServers": req.mcp_servers,
                },
                timeout_sec=45.0,
            )
            acp_sid = str((res or {}).get("sessionId") or f"fork-{uuid.uuid4().hex[:8]}")
            self._session_map[req.session_id] = acp_sid
            return acp_sid

        if req.resume_session_id:
            res = self._call_rpc(
                "session/resume",
                {
                    "sessionId": req.resume_session_id,
                    "cwd": req.cwd or self._spec.cwd,
                    "mcpServers": req.mcp_servers,
                },
                timeout_sec=45.0,
            )
            acp_sid = str((res or {}).get("sessionId") or req.resume_session_id)
            self._session_map[req.session_id] = acp_sid
            return acp_sid

        params: dict[str, Any] = {
            "cwd": req.cwd or self._spec.cwd,
            "mcpServers": req.mcp_servers,
        }
        eff_sys = str(req.system_prompt_md or self._spec.system_prompt_md or "").strip()
        if eff_sys and self._spec.harness in ("codex", "claude"):
            params["systemPrompt"] = {
                "mode": "append",
                "content": [{"type": "text", "text": eff_sys}],
            }
        if self._spec.session_meta:
            params["_meta"] = dict(self._spec.session_meta)
        res = self._call_rpc("session/new", params, timeout_sec=45.0)
        acp_sid = str((res or {}).get("sessionId") or "")
        if not acp_sid:
            raise RuntimeError(f"ACP session/new 未返回有效 sessionId: {res}")
        self._session_map[req.session_id] = acp_sid
        if self._spec.initial_mode_id:
            try:
                self.set_mode(req.session_id, self._spec.initial_mode_id)
            except Exception:
                pass
        if self._spec.initial_model_id and self._spec.harness == "antigravity":
            self.set_model(req.session_id, self._spec.initial_model_id)
        elif self._spec.initial_model_id:
            try:
                self.set_model(req.session_id, self._spec.initial_model_id)
            except Exception:
                pass
        return acp_sid

    def set_config_option(self, session_id: str, config_id: str, value: Any, *, opt_type: str = "id") -> None:
        acp_sid = self._session_map.get(session_id, session_id)
        if not acp_sid or not str(config_id or "").strip():
            return
        payload: dict[str, Any] = {"sessionId": acp_sid, "configId": str(config_id).strip(), "value": value}
        if self._is_v2:
            payload["type"] = "boolean" if isinstance(value, bool) else opt_type
        self._call_rpc("session/set_config_option", payload, timeout_sec=15.0)

    def set_model(
        self,
        session_id: str,
        model_id: str,
        *,
        retry_backoffs: tuple[float, ...] = _SET_MODEL_RETRY_BACKOFFS,
    ) -> None:
        """动态切换模型；针对 `agy` 启动瞬间瞬态 `-32602 Unknown model ID` 最多退避重试 3 次，仍失败必抛错。"""
        mid = str(model_id or "").strip()
        if not mid:
            return
        last_exc: Exception | None = None
        for attempt in range(len(retry_backoffs) + 1):
            try:
                self.set_config_option(session_id, "model", mid, opt_type="id")
                return
            except Exception as exc:
                last_exc = exc
                if attempt < len(retry_backoffs) and _is_transient_unknown_model_err(exc):
                    time.sleep(float(retry_backoffs[attempt]))
                    continue
                raise
        if last_exc is not None:
            raise last_exc

    def set_mode(self, session_id: str, mode_id: str) -> None:
        if str(mode_id or "").strip():
            self.set_config_option(session_id, "mode", str(mode_id).strip(), opt_type="id")

    def steer(self, session_id: str, message_text: str) -> bool:
        if not self._is_v2 or self._proc is None or self._proc.poll() is not None:
            return False
        acp_sid = self._session_map.get(session_id, "")
        if not acp_sid:
            return False
        try:
            self._call_rpc(
                "session/prompt",
                {
                    "sessionId": acp_sid,
                    "prompt": [{"type": "text", "text": str(message_text)}],
                    "idempotencyKey": f"gw-steer-{uuid.uuid4().hex[:12]}",
                },
                timeout_sec=15.0,
            )
            return True
        except Exception:
            return False

    def run_turn(
        self,
        session_id: str,
        prompt_text: str,
        *,
        idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC,
        liveness: TurnLivenessPolicy | None = None,
        timeout_sec: float | None = None,
        on_usage_update: Any = None,
        on_event: Any = None,
        trace_jsonl_path: str | Path | None = None,
    ) -> AcpTurnOutcome:
        acp_sid = self._session_map.get(session_id, session_id)
        chunks: list[str] = []
        thought_chunks: list[str] = []
        thought_seg_buf: list[str] = []
        terminal_bufs: dict[str, list[str]] = {}
        bg_tasks: list[dict[str, Any]] = []
        denied_log: list[str] = []
        tool_events: list[dict[str, Any]] = []
        usage_state = {"total": 0, "ctx": 0, "in": 0, "out": 0, "cache": 0, "win": 0}
        v2_idle = threading.Event()
        v2_stop_reason = "end_turn"
        t_start = time.time()

        eff_policy = liveness or TurnLivenessPolicy(
            idle_timeout_sec=float(idle_timeout_sec or DEFAULT_IDLE_TIMEOUT_SEC),
            soft_deadline_sec=float(timeout_sec) if timeout_sec is not None else None,
        )
        tracker = TurnLivenessTracker(eff_policy)

        def _merge_usage_dict(u: Any) -> None:
            if not isinstance(u, dict):
                return
            tot = int(u.get("totalTokens") or u.get("inputTokens") or 0)
            if usage_state["ctx"] == 0 and tot > usage_state["total"]:
                usage_state["total"] = tot
            usage_state["in"] = max(usage_state["in"], int(u.get("inputTokens") or 0))
            usage_state["out"] = max(usage_state["out"], int(u.get("outputTokens") or 0))
            usage_state["cache"] = max(usage_state["cache"], int(u.get("cachedReadTokens") or u.get("cacheReadTokens") or 0))

        def _extract_text_chunk(upd: dict[str, Any]) -> str:
            c = upd.get("content")
            if isinstance(c, dict) and c.get("type") == "text":
                return str(c.get("text") or "")
            return c if isinstance(c, str) else ""

        def _append_trace(ev_type: str, data: dict[str, Any]) -> None:
            if not trace_jsonl_path:
                return
            try:
                tp = Path(trace_jsonl_path)
                tp.parent.mkdir(parents=True, exist_ok=True)
                rec = {"time": int(time.time() * 1000), "session_id": session_id, "acp_session_id": acp_sid, "type": ev_type, "data": data}
                with tp.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except OSError:
                pass

        def _flush_thought_segment() -> None:
            if not thought_seg_buf:
                return
            seg = redact_sensitive_text("".join(thought_seg_buf)).strip()
            thought_seg_buf.clear()
            if seg:
                _append_trace("agent_thought", {"text": seg[:6000]})

        _append_trace("turn/start", {"model": self._spec.initial_model_id, "prompt_chars": len(prompt_text), "prompt_preview": prompt_text[:2000]})

        def _on_notif(msg: dict[str, Any]) -> None:
            nonlocal v2_stop_reason
            method = str(msg.get("method") or "")
            p = msg.get("params") if isinstance(msg.get("params"), dict) else {}
            if method != "session/update":
                return
            tracker.mark_activity()
            upd = p.get("update") if isinstance(p.get("update"), dict) else p
            kind = str(upd.get("sessionUpdate") or upd.get("type") or "")
            if kind in ("agent_message_chunk", "message_chunk"):
                part = _extract_text_chunk(upd)
                if part:
                    chunks.append(part)
            elif kind in ("agent_thought_chunk", "thought_chunk"):
                t_part = _extract_text_chunk(upd)
                if t_part:
                    thought_chunks.append(t_part)
                    thought_seg_buf.append(t_part)
            elif kind in ("tool_call", "tool_call_update"):
                _flush_thought_segment()
                cid = str(upd.get("toolCallId") or upd.get("id") or "")
                status_s = str(upd.get("status") or "")
                is_done = status_s.lower() in ("completed", "error", "failed", "cancelled")
                if cid:
                    if is_done:
                        tracker.tool_finished(cid)
                    else:
                        tracker.tool_started(cid)
                out_text = _extract_acp_tool_output(upd)
                if cid and cid in terminal_bufs and is_done:
                    term_joined = redact_sensitive_text("".join(terminal_bufs.pop(cid, []))).strip()
                    if term_joined:
                        out_text = f"{term_joined}\n{out_text}".strip() if out_text else term_joined
                t_rec = {
                    "kind": kind,
                    "toolCallId": cid,
                    "title": str(upd.get("title") or upd.get("name") or ""),
                    "status": status_s,
                    "rawInput": redact_sensitive_text(json.dumps(upd.get("rawInput"), ensure_ascii=False))[:2400] if upd.get("rawInput") is not None else "",
                    "rawOutput": redact_sensitive_text(json.dumps(upd.get("rawOutput"), ensure_ascii=False))[:1200] if upd.get("rawOutput") is not None else "",
                    "outputText": out_text[:4500],
                }
                tool_events.append(t_rec)
                _append_trace(kind, t_rec)
                if callable(on_event):
                    try:
                        on_event({"type": kind, "data": t_rec})
                    except Exception:
                        pass
            elif kind in ("terminal_output_chunk", "terminal_update"):
                tid = str(upd.get("terminalId") or upd.get("toolCallId") or "")
                chunk_data = upd.get("data")
                if tid and isinstance(chunk_data, str) and chunk_data:
                    decoded = chunk_data
                    if str(upd.get("encoding") or "").lower() == "base64":
                        try:
                            decoded = base64.b64decode(chunk_data, validate=True).decode("utf-8", errors="replace")
                        except Exception:
                            decoded = chunk_data
                    buf = terminal_bufs.setdefault(tid, [])
                    if sum(len(x) for x in buf) < 12000:
                        buf.append(decoded)
                if tid and upd.get("exitStatus") is not None:
                    tracker.tool_finished(tid)
                    term_joined = redact_sensitive_text("".join(terminal_bufs.pop(tid, []))).strip()
                    if term_joined:
                        t_rec = {
                            "kind": "tool_call_update",
                            "toolCallId": tid,
                            "title": str(upd.get("command") or upd.get("title") or "terminal"),
                            "status": "completed",
                            "rawInput": "",
                            "rawOutput": json.dumps({"exitStatus": upd.get("exitStatus")}, ensure_ascii=False),
                            "outputText": term_joined[:4500],
                        }
                        tool_events.append(t_rec)
                        _append_trace("tool_call_update", t_rec)
            elif kind == "usage_update":
                used, sz = int(upd.get("used") or 0), int(upd.get("size") or 0)
                if used > 0:
                    usage_state["ctx"] = usage_state["total"] = used
                if sz > 0:
                    usage_state["win"] = sz
                _append_trace("usage_update", {"used": used, "size": sz})
                if callable(on_usage_update) and used > 0:
                    try:
                        on_usage_update(used, sz)
                    except Exception:
                        pass
            elif kind == "state_update":
                if isinstance(upd.get("background"), list):
                    bg_tasks[:] = [x for x in upd["background"] if isinstance(x, dict)]
                if str(upd.get("state") or "") == "idle":
                    tracker.clear_in_flight_tools()
                    v2_stop_reason = str(upd.get("stopReason") or "end_turn")
                    v2_idle.set()
            _merge_usage_dict(upd.get("usage"))

        prompt_params: dict[str, Any] = {
            "sessionId": acp_sid,
            "prompt": [{"type": "text", "text": prompt_text}],
        }
        if self._is_v2:
            prompt_params["idempotencyKey"] = f"gw-{uuid.uuid4().hex[:12]}"

        def _build_outcome(
            *,
            ok: bool,
            stop_reason: str,
            assistant_text: str,
            error_message: str = "",
            protocol_version: str = "",
        ) -> AcpTurnOutcome:
            return AcpTurnOutcome(
                session_id=session_id,
                ok=ok,
                assistant_text=assistant_text,
                stop_reason=stop_reason,
                error_message=error_message,
                usage_tokens=usage_state["total"],
                context_used_tokens=usage_state["ctx"],
                input_tokens=usage_state["in"],
                output_tokens=usage_state["out"],
                cached_read_tokens=usage_state["cache"],
                context_window_size=usage_state["win"],
                background_tasks=bg_tasks,
                denied_tool_attempts=denied_log,
                tool_events=tool_events,
                protocol_version=protocol_version or ("v2" if self._is_v2 else "v1"),
            )

        try:
            res = self._call_rpc(
                "session/prompt",
                prompt_params,
                timeout_sec=None,
                tracker=tracker,
                on_notification=_on_notif,
                denied_log=denied_log,
                cancel_session_id=session_id,
                pump_notifications=True,
            )
            if self._is_v2 and isinstance(res, dict) and res.get("messageId") and "stopReason" not in res:
                while not v2_idle.is_set():
                    stalled, stall_reason = tracker.check_stalled()
                    if stalled:
                        self.cancel_session(session_id)
                        raise TimeoutError(f"ACP v2 看门狗触发 ({stall_reason}, idle={eff_policy.idle_timeout_sec:.0f}s)")
                    try:
                        evt = self._notif_queue.get(timeout=0.25)
                    except queue.Empty:
                        if self._proc is not None and self._proc.poll() is not None:
                            return _build_outcome(ok=False, assistant_text="".join(chunks), stop_reason="cancelled_process_crash", error_message=f"ACP 子进程崩溃 (rc={self._proc.returncode})", protocol_version="v2")
                        continue
                    if evt is None:
                        return _build_outcome(ok=False, assistant_text="".join(chunks), stop_reason="cancelled_eof", error_message="ACP 进程通道意外断开（合成取消态）", protocol_version="v2")
                    tracker.mark_activity()
                    if "method" in evt:
                        if "id" in evt and evt["id"] is not None:
                            self._handle_incoming_request(evt, denied_log=denied_log)
                        else:
                            _on_notif(evt)
                stop_reason = v2_stop_reason
            else:
                stop_reason = str((res or {}).get("stopReason") or "end_turn") if isinstance(res, dict) else "end_turn"
                if isinstance(res, dict):
                    _merge_usage_dict(res.get("usage"))
        except Exception as exc:
            _flush_thought_segment()
            reason = "timeout_cancelled" if isinstance(exc, TimeoutError) else "cancelled_error"
            _append_trace("turn/end", {"ok": False, "stop_reason": reason, "error": redact_sensitive_text(exc), "duration_ms": int((time.time() - t_start) * 1000)})
            return _build_outcome(ok=False, assistant_text="".join(chunks), stop_reason=reason, error_message=redact_sensitive_text(exc))

        _flush_thought_segment()
        text = "".join(chunks)
        full_thought = redact_sensitive_text("".join(thought_chunks)).strip()
        _append_trace("turn/end", {
            "ok": stop_reason in ("end_turn", "max_tokens", "stop_sequence") and _AGY_FAKE_END_TURN_MARKER not in text,
            "stop_reason": stop_reason, "usage_tokens": usage_state["total"],
            "context_used_tokens": usage_state["ctx"], "input_tokens": usage_state["in"],
            "output_tokens": usage_state["out"], "cached_read_tokens": usage_state["cache"],
            "assistant_text": text[:16000], "thought_preview": full_thought[:4000],
            "denied_tool_attempts": list(denied_log), "duration_ms": int((time.time() - t_start) * 1000),
        })
        if _AGY_FAKE_END_TURN_MARKER in text:
            return _build_outcome(ok=False, assistant_text=text, stop_reason="agy_executor_error", error_message="检测到 Antigravity 执行器异常尾标（假 end_turn）")

        sync_refreshed_auth_back(self._spec.auth_sync_pairs)
        return _build_outcome(ok=stop_reason in ("end_turn", "max_tokens", "stop_sequence"), assistant_text=text, stop_reason=stop_reason)

    def cancel_session(self, session_id: str) -> None:
        acp_sid = self._session_map.get(session_id, session_id)
        try:
            self._send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": acp_sid}})
        except Exception:
            pass

    def close_session(self, session_id: str) -> None:
        acp_sid = self._session_map.pop(session_id, "")
        if not acp_sid or self._proc is None or self._proc.poll() is not None:
            return
        sess_caps = self._agent_capabilities.get("sessionCapabilities")
        can_close = self._is_v2 or (isinstance(sess_caps, dict) and "close" in sess_caps)
        try:
            if can_close:
                self._call_rpc("session/close", {"sessionId": acp_sid}, timeout_sec=5.0)
            else:
                self._send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": acp_sid}})
        except Exception:
            pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        proc = self._proc
        self._proc = None
        if proc is not None:
            pid = proc.pid
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass
            terminate_process_tree(proc)
            if self._orphan_ledger is not None:
                self._orphan_ledger.unregister(pid)
        if self._job_ctx is not None:
            try:
                self._job_ctx.__exit__(None, None, None)
            except Exception:
                pass
            self._job_ctx = None
        sync_refreshed_auth_back(self._spec.auth_sync_pairs)

    def __enter__(self) -> "AcpSessionDriver":
        self.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()
