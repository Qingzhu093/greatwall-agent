"""GreatWall v0.5 Codex 全院单常驻原生 `codex app-server` 驱动（零第三方依赖）。

核心工程支柱（全面吸收 T3 Code / Paseo / AgentPool / AO / Vibe-Kanban 一手实战经验）：
1. 全院单常驻解包原生 `codex.exe app-server`（M-21）：
   - 自动解包 `codex.CMD` npm shim 直连原生 `codex.exe`，并纳入 Win32 Job Object + 三元组登记表；
   - 全院仅维护 1 份纯净隔离 `CODEX_HOME`（387MB Windows 沙箱永久只占 1 份、零 OAuth 并发刷新竞态、免装 `codex-acp`）；
2. 128 MiB 单行 JSON-RPC 多路复用（M-20）：
   - 单读泵按 `id` 路由 RPC 响应，按 `threadId` 路由流式通知，支持 6+ 并发 Thread 同时运行零干扰；
3. 生产级必守细节（M-06 / M-07 / M-22）：
   - HTTP MCP 必配 `default_tools_approval_mode = "approve"`（否则 `approvalPolicy="never"` 下长城写库 MCP 被静默拒绝）；
   - 单 Turn 热切 OS 级 `sandboxPolicy`（`{"type": "workspaceWrite"}` ↔ `{"type": "readOnly"}`）；
   - `thread/tokenUsage/updated` 严禁将 `cachedInputTokens` 二次加进 `inputTokens`；
   - 确认 `turn/started` 落盘后才标 `resumable=True`（防首轮前 `thread/resume` 报 `no rollout found`）；
   - `thread/fork` 遇 `is archived` 自动先 `thread/unarchive` 再重调；
   - `error(willRetry=True)` 仅记瞬态重连绝不判死；遇 `invalid_encrypted_content` 标 `session_broken=True`。
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from ..daemon.process_supervisor import ManagedProcessRegistry, Win32JobHandle
from .hardening import (
    IncrementalJsonLineBuffer,
    SleepAwareDeadline,
    atomic_write_text_retry,
    build_hardened_env,
    redact_sensitive_text,
    terminate_process_tree,
)
from .sanitizers import (
    _copy_or_symlink_auth_file,
    probe_harness_installation,
    sync_refreshed_auth_back,
)
from .session_interface import (
    EventCallback,
    HarnessSessionDriver,
    PersistedSessionRef,
    SessionHandle,
    SessionSpec,
    StepStopCallback,
    StreamEvent,
    UnifiedTurnResult,
    UsageSnapshot,
    build_harness_mcp_namespace_hint,
)
from .session_store import RuntimeSessionStore
from .trace_projection import FactLogEdgeRecorder


class CodexAppServerDriver(HarnessSessionDriver):
    """全院单常驻原生 `codex app-server` 多并发 Thread 驱动。"""

    harness_name = "codex"

    def __init__(
        self,
        *,
        shared_codex_home: str | Path,
        session_store: RuntimeSessionStore | None = None,
        process_registry: ManagedProcessRegistry | None = None,
        binary_override: str | None = None,
        init_timeout_sec: float = 30.0,
    ) -> None:
        self._shared_home = Path(os.path.realpath(str(shared_codex_home)))
        self._store = session_store
        self._proc_registry = process_registry
        self._binary_override = binary_override
        self._init_timeout_sec = float(init_timeout_sec)

        self._lifecycle_lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._id_lock = threading.Lock()
        self._next_id = 0

        self._proc: subprocess.Popen[bytes] | None = None
        self._job: Win32JobHandle | None = None
        self._proc_rec_id: str = ""
        self._stderr_tail: list[str] = []
        self._stream_closed = threading.Event()
        self._auth_sync_pairs: list[tuple[str, str]] = []

        self._pending_lock = threading.Lock()
        self._pending_rpc: dict[int, queue.Queue[dict[str, Any] | None]] = {}
        self._thread_queues: dict[str, queue.Queue[dict[str, Any] | None]] = {}
        self._live: dict[str, dict[str, Any]] = {}  # logical_sid -> ctx
        self._rate_limits: dict[str, Any] = {}

    def _prepare_shared_home(self) -> None:
        self._shared_home.mkdir(parents=True, exist_ok=True)
        real_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
        pairs: list[tuple[str, str]] = []
        for name in ("auth.json", "auth.lock"):
            mode = _copy_or_symlink_auth_file(real_home / name, self._shared_home / name)
            if name == "auth.json" and mode == "copy":
                pairs.append((str(self._shared_home / name), str(real_home / name)))
        self._auth_sync_pairs = pairs
        cfg_lines = [
            "# GreatWall v0.5 全院单共享纯净 Codex 配置（屏蔽私有 multi-agent/plugins/apps/plan）",
            'approval_policy = "on-request"',
            'web_search = "disabled"',
            "",
            "[agents]",
            "enabled = false",
            "",
            "[features]",
            "multi_agent = false",
            "multi_agent_v2 = false",
            "plugins = false",
            "apps = false",
            "connectors = false",
            "codex_hooks = false",
            "",
            "[tools.update_plan]",
            "enabled = false",
            "",
        ]
        atomic_write_text_retry(self._shared_home / "config.toml", "\n".join(cfg_lines))

    def _resolve_binary(self) -> str:
        if self._binary_override:
            return self._binary_override
        probe = probe_harness_installation("codex")
        exe = probe.get("native_cli_binary") or probe.get("cli_binary")
        if not exe:
            raise RuntimeError(f"未检测到 codex CLI: {probe.get('install_hint')}")
        return str(exe)

    def _ensure_server_started(self) -> None:
        with self._lifecycle_lock:
            if self._proc is not None and self._proc.poll() is None and not self._stream_closed.is_set():
                return
            self._prepare_shared_home()
            exe = self._resolve_binary()
            env = build_hardened_env(
                strip_keys=("CODEX_CONFIG",),
                overrides={
                    "CODEX_HOME": str(self._shared_home),
                    "NPM_CONFIG_LOGLEVEL": "error",
                    "NODE_NO_WARNINGS": "1",
                    "NO_COLOR": "1",
                    "RUST_LOG": "error",
                },
            )
            cmd = [exe, "app-server"]
            popen_kwargs: dict[str, Any] = {
                "stdin": subprocess.PIPE,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "cwd": str(self._shared_home),
                "env": env,
            }
            if os.name == "nt":
                popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._stream_closed.clear()
            self._stderr_tail.clear()
            self._proc = subprocess.Popen(cmd, **popen_kwargs)
            self._job = Win32JobHandle(self._proc.pid)
            if self._proc_registry is not None:
                self._proc_rec_id = self._proc_registry.register(
                    pid=self._proc.pid, owner_harness="codex", kind="app-server", command=cmd
                )
            threading.Thread(target=self._stdout_pump, name="gw-codex-stdout", daemon=True).start()
            threading.Thread(target=self._stderr_pump, name="gw-codex-stderr", daemon=True).start()

            self._rpc(
                "initialize",
                {
                    "clientInfo": {"name": "greatwall_v05", "title": "GreatWall v0.5", "version": "0.5.0"},
                    "capabilities": {"experimentalApi": True},
                },
                timeout_sec=self._init_timeout_sec,
            )
            self._send({"jsonrpc": "2.0", "method": "initialized", "params": {}})

    def _send(self, payload: dict[str, Any]) -> None:
        with self._send_lock:
            if self._proc is None or self._proc.stdin is None or self._proc.poll() is not None:
                raise RuntimeError(f"codex app-server 已退出: {' | '.join(self._stderr_tail[-6:])}")
            wire = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self._proc.stdin.write(wire)
            self._proc.stdin.flush()

    def _stdout_pump(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        # M-20：128 MiB 单行 JSONL 缓冲，根治 19.75 MB 长会话 resume 爆缓冲
        buf = IncrementalJsonLineBuffer(max_line_bytes=128 * 1024 * 1024)
        try:
            while True:
                chunk = self._proc.stdout.read1(16384) if hasattr(self._proc.stdout, "read1") else self._proc.stdout.readline()
                if not chunk:
                    break
                for msg in buf.feed(chunk):
                    self._dispatch_wire_message(msg)
        except Exception as exc:
            self._stderr_tail.append(f"stdout_pump_err: {redact_sensitive_text(exc)}")
        finally:
            self._stream_closed.set()
            with self._pending_lock:
                for q in self._pending_rpc.values():
                    q.put(None)
                self._pending_rpc.clear()
                for tq in self._thread_queues.values():
                    tq.put(None)

    def _stderr_pump(self) -> None:
        assert self._proc is not None and self._proc.stderr is not None
        for raw in self._proc.stderr:
            ln = redact_sensitive_text(raw.decode("utf-8", errors="replace").rstrip())
            if ln:
                self._stderr_tail.append(ln)
                if len(self._stderr_tail) > 30:
                    self._stderr_tail.pop(0)

    def _dispatch_wire_message(self, msg: dict[str, Any]) -> None:
        # 1. RPC 响应（有 id 无 method）
        if "method" not in msg and msg.get("id") is not None:
            with self._pending_lock:
                waiter = self._pending_rpc.pop(msg["id"], None)
            if waiter is not None:
                waiter.put(msg)
            return
        method = str(msg.get("method") or "")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        # 2. 服务端反向请求（如权限审批/elicitation）
        if msg.get("id") is not None:
            self._handle_server_request(msg["id"], method, params)
            return
        # 3. 账号级增量限流通知（M-06：增量 merge，不覆盖省略字段）
        if method == "account/rateLimits/updated":
            rl = params.get("rateLimits") if isinstance(params.get("rateLimits"), dict) else params
            if isinstance(rl, dict):
                self._rate_limits.update(rl)
            return
        # 4. 按 threadId 精准投递到所属并发 Thread 队列
        tid = str(params.get("threadId") or (params.get("thread") or {}).get("id") or "")
        if tid:
            with self._pending_lock:
                tq = self._thread_queues.get(tid)
            if tq is not None:
                tq.put(msg)

    def _handle_server_request(self, req_id: Any, method: str, params: dict[str, Any]) -> None:
        """处理 codex app-server 反向发起的审批请求（与只读状态联动）。"""
        tid = str(params.get("threadId") or "")
        readonly = False
        with self._lifecycle_lock:
            for ctx in self._live.values():
                if ctx["handle"].native_session_id == tid:
                    readonly = bool(ctx["handle"].readonly)
                    break
        if "commandExecution" in method or "fileChange" in method:
            decision = "decline" if readonly else "accept"
            try:
                self._send({"jsonrpc": "2.0", "id": req_id, "result": {"decision": decision}})
            except Exception:
                pass
            return
        # MCP 工具审批（若未命中 default_tools_approval_mode）在长城网关侧硬控，此处安全放行
        if "mcp" in method.lower() or "tool" in method.lower():
            try:
                self._send({"jsonrpc": "2.0", "id": req_id, "result": {"decision": "accept"}})
            except Exception:
                pass
            return
        try:
            self._send({"jsonrpc": "2.0", "id": req_id, "result": {"decision": "decline"}})
        except Exception:
            pass

    def _rpc(self, method: str, params: dict[str, Any], *, timeout_sec: float = 30.0) -> Any:
        with self._id_lock:
            self._next_id += 1
            req_id = self._next_id
        waiter: queue.Queue[dict[str, Any] | None] = queue.Queue()
        with self._pending_lock:
            if self._stream_closed.is_set():
                raise RuntimeError(f"codex app-server 流已关闭 ({method})")
            self._pending_rpc[req_id] = waiter
        try:
            self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
            dl = SleepAwareDeadline(timeout_sec)
            while True:
                rem = dl.remaining_sec()
                if rem <= 0:
                    raise TimeoutError(f"codex app-server RPC {method!r} 超时 ({timeout_sec}s)")
                try:
                    resp = waiter.get(timeout=min(rem, 0.5))
                except queue.Empty:
                    if self._proc is not None and self._proc.poll() is not None:
                        raise RuntimeError(f"codex app-server 进程崩溃 ({method}, rc={self._proc.returncode}): {' | '.join(self._stderr_tail[-5:])}")
                    continue
                if resp is None:
                    raise RuntimeError(f"codex app-server 连接中断 ({method})")
                if "error" in resp and resp["error"] is not None:
                    raise RuntimeError(f"codex app-server 错误 ({method}): {redact_sensitive_text(resp['error'])}")
                return resp.get("result")
        finally:
            with self._pending_lock:
                self._pending_rpc.pop(req_id, None)

    @staticmethod
    def _build_thread_config(mcp_url: str, extra_mcp_servers: list[dict[str, Any]] | None = None, *, allow_web: bool = False) -> dict[str, Any]:
        mcp_servers: dict[str, Any] = {}
        if mcp_url:
            # M-06 必守铁律：HTTP MCP 必须传 default_tools_approval_mode="approve"，否则 approvalPolicy="never" 下写库 MCP 被静默拒绝！
            mcp_servers["greatwall"] = {
                "url": mcp_url,
                "default_tools_approval_mode": "approve",
            }
        for ext in extra_mcp_servers or []:
            if isinstance(ext, dict) and ext.get("name"):
                name = str(ext["name"])
                if ext.get("url"):
                    mcp_servers[name] = {"url": str(ext["url"]), "default_tools_approval_mode": "approve"}
                elif ext.get("command"):
                    mcp_servers[name] = {
                        "command": str(ext["command"]),
                        "args": [str(a) for a in (ext.get("args") or [])],
                        "default_tools_approval_mode": "approve",
                    }
        return {
            "mcp_servers": mcp_servers,
            "web_search": "live" if allow_web else "disabled",
        }

    def open_session(self, spec: SessionSpec) -> SessionHandle:
        self._ensure_server_started()
        eff_cwd = str(Path(os.path.realpath(spec.cwd)))
        sandbox_str = "read-only" if (spec.readonly or spec.zero_local_tools) else "workspace-write"
        full_sys = (spec.system_prompt_md or "").strip()
        if full_sys:
            full_sys += build_harness_mcp_namespace_hint("codex")
        cfg = self._build_thread_config(spec.mcp_url, spec.extra_mcp_servers, allow_web=spec.allow_web_search)

        resumed = False
        if spec.resume_ref and spec.resume_ref.native_session_id and spec.resume_ref.resumable and not spec.resume_ref.broken:
            params: dict[str, Any] = {
                "threadId": spec.resume_ref.native_session_id,
                "cwd": eff_cwd,
                "approvalPolicy": "never" if (spec.readonly or spec.zero_local_tools) else "on-request",
                "sandbox": sandbox_str,
                "config": cfg,
            }
            if spec.model:
                params["model"] = spec.model
            if full_sys:
                params["developerInstructions"] = full_sys
            res = self._rpc("thread/resume", params, timeout_sec=60.0)
            thread_obj = (res or {}).get("thread") if isinstance(res, dict) else {}
            tid = str((thread_obj or {}).get("id") or spec.resume_ref.native_session_id)
            resumed = True
        else:
            params = {
                "cwd": eff_cwd,
                "approvalPolicy": "never" if (spec.readonly or spec.zero_local_tools) else "on-request",
                "sandbox": sandbox_str,
                "config": cfg,
            }
            if spec.model:
                params["model"] = spec.model
            if full_sys:
                params["developerInstructions"] = full_sys
            res = self._rpc("thread/start", params, timeout_sec=45.0)
            thread_obj = (res or {}).get("thread") if isinstance(res, dict) else {}
            tid = str((thread_obj or {}).get("id") or "")
            if not tid:
                raise RuntimeError(f"codex thread/start 未返回 thread.id: {res}")

        with self._pending_lock:
            self._thread_queues[tid] = queue.Queue()

        # M-22：新 thread/start 尚未发首轮前 rollout 未落盘，resumable 初始为 False（仅 resume 才为 True）
        ref = PersistedSessionRef(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=tid,
            cwd=eff_cwd,
            role=spec.role,
            node_id=spec.node_id,
            model=spec.model,
            clean_home_dir=str(self._shared_home),
            trace_jsonl_path=spec.trace_jsonl_path,
            resumable=resumed,
        )
        if self._store is not None:
            self._store.upsert(ref)

        handle = SessionHandle(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=tid,
            cwd=eff_cwd,
            role=spec.role,
            model=spec.model,
            readonly=bool(spec.readonly or spec.zero_local_tools),
            clean_home_dir=str(self._shared_home),
            trace_jsonl_path=spec.trace_jsonl_path,
            ref=ref,
        )
        fact_rec = FactLogEdgeRecorder(
            workspace_root=spec.workspace_root,
            role=spec.role,
            session_id=spec.logical_sid,
            node_id=spec.node_id,
        )
        with self._lifecycle_lock:
            self._live[spec.logical_sid] = {
                "handle": handle,
                "spec": spec,
                "fact_rec": fact_rec,
                "active_turn_id": "",
            }
        return handle

    def run_turn(
        self,
        handle: SessionHandle,
        prompt_text: str,
        *,
        timeout_sec: float = 1200.0,
        idle_timeout_sec: float = 420.0,
        on_event: EventCallback | None = None,
        should_stop_on_step: StepStopCallback | None = None,
    ) -> UnifiedTurnResult:
        with self._lifecycle_lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            raise RuntimeError(f"Codex 会话未打开: {handle.logical_sid}")
        tid = handle.native_session_id
        with self._pending_lock:
            tq = self._thread_queues.setdefault(tid, queue.Queue())
        # 清空旧残余通知
        while True:
            try:
                tq.get_nowait()
            except queue.Empty:
                break

        sandbox_policy: dict[str, Any] = (
            {"type": "readOnly"}
            if handle.readonly
            else {"type": "workspaceWrite", "writableRoots": [handle.cwd], "networkAccess": False}
        )
        turn_params: dict[str, Any] = {
            "threadId": tid,
            "cwd": handle.cwd,
            "input": [{"type": "text", "text": prompt_text}],
            "sandboxPolicy": sandbox_policy,
            "approvalPolicy": "never" if handle.readonly else "on-request",
        }
        if handle.model:
            turn_params["model"] = handle.model
        t0 = time.time()

        def _append_trace(ev_type: str, data: dict[str, Any]) -> None:
            if not handle.trace_jsonl_path:
                return
            try:
                tp = Path(handle.trace_jsonl_path)
                tp.parent.mkdir(parents=True, exist_ok=True)
                rec = {"time": int(time.time() * 1000), "session_id": handle.logical_sid, "type": ev_type, "data": data}
                with tp.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except OSError:
                pass

        _append_trace("turn/start", {"prompt_chars": len(prompt_text), "prompt_preview": prompt_text[:2000]})

        try:
            start_res = self._rpc("turn/start", turn_params, timeout_sec=30.0)
            turn_obj = (start_res or {}).get("turn") if isinstance(start_res, dict) else {}
            active_turn_id = str((turn_obj or {}).get("id") or "")
            with self._lifecycle_lock:
                ctx["active_turn_id"] = active_turn_id
            # M-22：确认首 Turn 受理后立刻落盘 resumable=True
            if self._store is not None:
                self._store.mark_resumable(handle.logical_sid, native_session_id=tid)
        except Exception as exc:
            err_s = redact_sensitive_text(exc)
            broken = "invalid_encrypted_content" in err_s.lower()
            if broken and self._store is not None:
                self._store.mark_broken(handle.logical_sid, reason="invalid_encrypted_content")
            return UnifiedTurnResult(
                session_id=handle.logical_sid,
                ok=False,
                stop_reason="session_broken" if broken else "error",
                error_code="invalid_encrypted_content" if broken else "TURN_START_ERROR",
                error_message=err_s,
                session_broken=broken,
                retryable=broken,
                duration_sec=time.time() - t0,
            )

        fact_rec: FactLogEdgeRecorder = ctx["fact_rec"]
        chunks: list[str] = []
        completed_texts: list[str] = []
        tool_events: list[dict[str, Any]] = []
        in_flight: set[str] = set()
        usage = UsageSnapshot(source="exact")
        stop_reason = "end_turn"
        watermark_trigger = ""
        error_msg = ""
        error_code = ""
        retryable = False
        session_broken = False

        hard_dl = SleepAwareDeadline(timeout_sec)
        idle_dl = SleepAwareDeadline(min(idle_timeout_sec, timeout_sec))

        while True:
            if in_flight:
                idle_dl = SleepAwareDeadline(min(idle_timeout_sec, timeout_sec))
            rem = min(hard_dl.remaining_sec(), idle_dl.remaining_sec())
            if rem <= 0:
                self.cancel(handle, reason="timeout")
                stop_reason = "timeout"
                error_msg = f"Codex Turn 超时 (hard={timeout_sec}s, idle={idle_timeout_sec}s)"
                break
            try:
                msg = tq.get(timeout=min(rem, 0.5))
            except queue.Empty:
                if self._proc is not None and self._proc.poll() is not None:
                    stop_reason = "error"
                    error_msg = f"codex app-server 进程崩溃 (rc={self._proc.returncode})"
                    break
                continue
            if msg is None:
                stop_reason = "error"
                error_msg = "codex app-server 流意外关闭"
                break
            idle_dl = SleepAwareDeadline(min(idle_timeout_sec, timeout_sec))
            method = str(msg.get("method") or "")
            p = msg.get("params") if isinstance(msg.get("params"), dict) else {}

            if method == "turn/started":
                turn_i = p.get("turn") if isinstance(p.get("turn"), dict) else {}
                if turn_i.get("id"):
                    with self._lifecycle_lock:
                        ctx["active_turn_id"] = str(turn_i["id"])
            elif method == "item/agentMessage/delta":
                delta = str(p.get("delta") or "")
                if delta:
                    chunks.append(delta)
            elif method == "item/started":
                item = p.get("item") if isinstance(p.get("item"), dict) else {}
                iid = str(item.get("id") or "")
                itype = str(item.get("type") or "")
                if iid and itype in ("commandExecution", "fileChange", "mcpToolCall"):
                    in_flight.add(iid)
            elif method == "item/completed":
                item = p.get("item") if isinstance(p.get("item"), dict) else {}
                iid = str(item.get("id") or "")
                itype = str(item.get("type") or "")
                in_flight.discard(iid)
                if itype == "agentMessage":
                    txt = str(item.get("text") or "").strip()
                    if txt:
                        completed_texts.append(txt)
                elif itype in ("commandExecution", "fileChange", "mcpToolCall"):
                    tname = str(item.get("tool") or item.get("command") or itype)
                    if itype == "mcpToolCall" and item.get("server"):
                        tname = f"mcp__{item['server']}__{item.get('tool') or ''}"
                    t_in = item.get("arguments") if isinstance(item.get("arguments"), dict) else {"command": str(item.get("command") or "")}
                    t_out = str(item.get("aggregatedOutput") or item.get("result") or "")
                    is_err = str(item.get("status") or "").lower() in ("failed", "error")
                    fact_rec.record_native_tool_completion(tool_name=tname, tool_input=t_in, is_error=is_err)
                    rec = {"kind": "tool_call_update", "toolCallId": iid, "title": tname, "status": "error" if is_err else "completed", "rawInput": json.dumps(t_in, ensure_ascii=False)[:2400], "outputText": t_out[:4500]}
                    tool_events.append(rec)
                    _append_trace("tool_call_update", rec)
                    if callable(on_event):
                        try:
                            on_event(StreamEvent(kind="tool_end", session_id=handle.logical_sid, tool_call_id=iid, tool_name=tname, tool_input=t_in, tool_output=t_out, status=rec["status"]))
                        except Exception:
                            pass
            elif method == "thread/tokenUsage/updated":
                tu = p.get("tokenUsage") if isinstance(p.get("tokenUsage"), dict) else {}
                last_b = tu.get("last") if isinstance(tu.get("last"), dict) else {}
                # M-06 必守铁律：Codex 上报的 inputTokens 已包含 cachedInputTokens，绝不重复相加！
                in_tok = int(last_b.get("inputTokens") or 0)
                out_tok = int(last_b.get("outputTokens") or 0)
                cache_tok = int(last_b.get("cachedInputTokens") or 0)
                win = int(tu.get("modelContextWindow") or 0)
                if in_tok > 0:
                    usage.input_tokens = in_tok
                    usage.output_tokens = out_tok
                    usage.cached_read_tokens = cache_tok
                    usage.context_used_tokens = in_tok + out_tok
                if win > 0:
                    usage.context_window_size = win
                if callable(should_stop_on_step) and not watermark_trigger and not in_flight:
                    trig = should_stop_on_step(usage)
                    if trig:
                        watermark_trigger = str(trig)
                        stop_reason = "watermark_stop"
                        try:
                            self._rpc("turn/interrupt", {"threadId": tid, "turnId": ctx.get("active_turn_id") or ""}, timeout_sec=5.0)
                        except Exception:
                            pass
            elif method == "error":
                # M-22：willRetry=True 仅是流式瞬态重连，绝不判死节点！
                if bool(p.get("willRetry")):
                    continue
                err_obj = p.get("error") if isinstance(p.get("error"), dict) else p
                emsg = redact_sensitive_text(err_obj.get("message") or err_obj)
                if "invalid_encrypted_content" in emsg.lower():
                    session_broken = True
                    stop_reason = "session_broken"
                    error_code = "invalid_encrypted_content"
                    retryable = True
                elif "usage limit" in emsg.lower() or "429" in emsg or "rate limit" in emsg.lower():
                    stop_reason = "usage_limit"
                    error_code = "CODEX_USAGE_LIMIT"
                    retryable = True
                else:
                    stop_reason = "error"
                    error_code = "CODEX_ERROR"
                error_msg = emsg
            elif method == "turn/completed":
                turn_c = p.get("turn") if isinstance(p.get("turn"), dict) else {}
                st = str(turn_c.get("status") or "").lower()
                if st == "failed" and not watermark_trigger:
                    err_o = turn_c.get("error") if isinstance(turn_c.get("error"), dict) else {}
                    emsg = redact_sensitive_text(err_o.get("message") or error_msg or "Codex turn failed")
                    if "invalid_encrypted_content" in emsg.lower():
                        session_broken = True
                        stop_reason = "session_broken"
                        error_code = "invalid_encrypted_content"
                        retryable = True
                    elif "usage limit" in emsg.lower() or "429" in emsg:
                        stop_reason = "usage_limit"
                        error_code = "CODEX_USAGE_LIMIT"
                        retryable = True
                    elif stop_reason == "end_turn":
                        stop_reason = "error"
                    error_msg = emsg
                elif st == "interrupted" and not watermark_trigger:
                    stop_reason = "cancelled"
                break

        with self._lifecycle_lock:
            ctx["active_turn_id"] = ""
        if session_broken and self._store is not None:
            self._store.mark_broken(handle.logical_sid, reason=error_code)
        sync_refreshed_auth_back(self._auth_sync_pairs)

        final_text = ("".join(chunks).strip()) or ("\n".join(completed_texts).strip())
        ok = stop_reason in ("end_turn", "watermark_stop")
        _append_trace("turn/end", {"ok": ok, "stop_reason": stop_reason, "context_used_tokens": usage.context_used_tokens, "assistant_text": final_text[:16000]})
        return UnifiedTurnResult(
            session_id=handle.logical_sid,
            ok=ok,
            assistant_text=final_text,
            stop_reason=stop_reason,
            watermark_trigger=watermark_trigger,
            error_message=error_msg,
            error_code=error_code,
            retryable=retryable,
            session_broken=session_broken,
            usage=usage,
            tool_events=tool_events,
            duration_sec=time.time() - t0,
        )

    def steer(self, handle: SessionHandle, message_text: str) -> bool:
        with self._lifecycle_lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx or not ctx.get("active_turn_id"):
            return False
        try:
            self._rpc(
                "turn/steer",
                {
                    "threadId": handle.native_session_id,
                    "expectedTurnId": ctx["active_turn_id"],
                    "input": [{"type": "text", "text": str(message_text)}],
                },
                timeout_sec=10.0,
            )
            return True
        except Exception:
            return False

    def cancel(self, handle: SessionHandle, *, reason: str = "cancelled") -> None:
        with self._lifecycle_lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            return
        turn_id = str(ctx.get("active_turn_id") or "")
        if not turn_id:
            return
        try:
            self._rpc("turn/interrupt", {"threadId": handle.native_session_id, "turnId": turn_id}, timeout_sec=10.0)
        except Exception:
            pass

    def set_readonly(self, handle: SessionHandle, readonly: bool, *, phase: str = "") -> None:
        handle.readonly = bool(readonly)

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
        """跨重启原生 `thread/fork`（M-07：遇 `is archived` 自动先 `thread/unarchive` 再重调）。"""
        self._ensure_server_started()
        eff_cwd = str(Path(os.path.realpath(new_cwd)))
        cfg = self._build_thread_config(new_mcp_url, allow_web=False)
        fork_params: dict[str, Any] = {
            "threadId": parent_ref.native_session_id,
            "cwd": eff_cwd,
            "approvalPolicy": "never",
            "sandbox": "read-only" if readonly else "workspace-write",
            "config": cfg,
        }
        if extra_system_prompt:
            fork_params["developerInstructions"] = extra_system_prompt + build_harness_mcp_namespace_hint("codex")
        try:
            res = self._rpc("thread/fork", fork_params, timeout_sec=60.0)
        except RuntimeError as exc:
            if "archived" in str(exc).lower():
                self._rpc("thread/unarchive", {"threadId": parent_ref.native_session_id}, timeout_sec=15.0)
                res = self._rpc("thread/fork", fork_params, timeout_sec=60.0)
            else:
                raise
        thread_obj = (res or {}).get("thread") if isinstance(res, dict) else {}
        new_tid = str((thread_obj or {}).get("id") or "")
        if not new_tid:
            raise RuntimeError(f"codex thread/fork 未返回 thread.id: {res}")
        with self._pending_lock:
            self._thread_queues[new_tid] = queue.Queue()

        ref = PersistedSessionRef(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id=new_tid,
            cwd=eff_cwd,
            role=parent_ref.role or "explorer",
            node_id=parent_ref.node_id,
            model=parent_ref.model,
            clean_home_dir=str(self._shared_home),
            trace_jsonl_path=trace_jsonl_path,
            resumable=True,
            extra={"forked_from": parent_ref.native_session_id},
        )
        if self._store is not None:
            self._store.upsert(ref)
        handle = SessionHandle(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id=new_tid,
            cwd=eff_cwd,
            role=ref.role,
            model=ref.model,
            readonly=bool(readonly),
            clean_home_dir=str(self._shared_home),
            trace_jsonl_path=trace_jsonl_path,
            ref=ref,
        )
        with self._lifecycle_lock:
            self._live[new_logical_sid] = {
                "handle": handle,
                "spec": None,
                "fact_rec": FactLogEdgeRecorder(workspace_root=eff_cwd, role=ref.role, session_id=new_logical_sid, node_id=ref.node_id),
                "active_turn_id": "",
            }
        return handle

    def close_session(self, handle: SessionHandle, *, archive: bool = False) -> None:
        with self._lifecycle_lock:
            self._live.pop(handle.logical_sid, None)
        with self._pending_lock:
            self._thread_queues.pop(handle.native_session_id, None)
        if archive and self._proc is not None and self._proc.poll() is None:
            try:
                self._rpc("thread/archive", {"threadId": handle.native_session_id}, timeout_sec=10.0)
            except Exception:
                pass

    def close(self) -> None:
        with self._lifecycle_lock:
            proc = self._proc
            job = self._job
            rec_id = self._proc_rec_id
            self._proc = None
            self._job = None
            self._proc_rec_id = ""
            self._live.clear()
        if proc is not None:
            terminate_process_tree(proc)
        if job is not None:
            job.terminate_and_close()
        if self._proc_registry and rec_id:
            self._proc_registry.unregister(rec_id)
        sync_refreshed_auth_back(self._auth_sync_pairs)
