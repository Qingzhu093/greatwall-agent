"""GreatWall v0.5 OpenCode V2 (`v2.5.1+`) 原生 `opencode serve` HTTP+SSE 驱动（零第三方依赖）。

核心工程支柱（全面吸收 Paseo / Vibe-Kanban / AgentPool 一手实战经验）：
1. 每活跃会话专属隔离 `opencode serve --hostname 127.0.0.1 --port <free>`：
   - 隔离 `OPENCODE_CONFIG_DIR` / `XDG_CONFIG_HOME` / `XDG_STATE_HOME`（写 `service.json: {"port": 0}` 绝不撞桌面端 `28894`）；
   - 刻意保留原 `XDG_DATA_HOME` 共享 `opencode.db`（SQLite WAL + `busy_timeout=5000`），零改动复用本机登录态并支持跨进程跨重启原生 `POST /api/session/{parent_id}/fork`；
   - 专属 `opencode.json` 直挂本会话唯一 `greatwall` HTTP MCP 与角色 `instructions` 文件，零多槽 MCP 串味；
2. 工业级避坑防线（M-08 / M-09 / M-23 / M-24）：
   - 独立守护线程持续排空 `stdout`/`stderr` 防 OS 管道写满死锁（`vibe-kanban/opencode.rs:366`）；
   - Win32 Job Object + `ManagedProcessRegistry` 三元组登记防崩溃留孤儿；
   - 永久保留 `execute="allow"`，热切只读锁调用 `PATCH /api/session/{id}`；
   - `session.interrupt` 严格等待终态落盘/SSE `idle` 才放行下一拍；
   - 监听 `retry` 状态超 90s / 5 次主动 `interrupt` 转全局冷却槽，破除 OpenCode 无限重试死等；
   - 45s SSE 空闲自动重连并异步通过 `GET /api/session/{id}` 对账终态。
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import secrets
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from ..daemon.process_supervisor import ManagedProcessRegistry, Win32JobHandle
from .hardening import (
    SleepAwareDeadline,
    atomic_write_text_retry,
    build_hardened_env,
    redact_sensitive_text,
    terminate_process_tree,
)
from .sanitizers import OPENCODE_DENIED_PERMISSIONS, probe_harness_installation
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
from ._opencode_http import (
    OpenCodeHttpClient as _OpenCodeHttpClient,
    SSE_IDLE_RECONNECT_SEC as _SSE_IDLE_RECONNECT_SEC,
    build_config_permission_map as _build_config_permission_map,
    build_permission_rules as _build_permission_rules,
    pick_free_port as _pick_free_port,
    split_provider_model as _split_provider_model,
)
from .session_store import RuntimeSessionStore
from .trace_projection import FactLogEdgeRecorder

_MAX_RETRY_STREAK = 5
_MAX_RETRY_WINDOW_SEC = 90.0


class OpenCodeServeDriver(HarnessSessionDriver):
    """OpenCode V2 (`v2.5.1+`) 原生 `opencode serve` 会话驱动。"""

    harness_name = "opencode"

    def __init__(
        self,
        *,
        session_store: RuntimeSessionStore | None = None,
        process_registry: ManagedProcessRegistry | None = None,
        binary_override: str | None = None,
        startup_timeout_sec: float = 30.0,
    ) -> None:
        self._store = session_store
        self._proc_registry = process_registry
        self._binary_override = binary_override
        self._startup_timeout_sec = float(startup_timeout_sec)
        self._lock = threading.RLock()
        self._live: dict[str, dict[str, Any]] = {}

    def _resolve_binary(self) -> str:
        if self._binary_override:
            return self._binary_override
        probe = probe_harness_installation("opencode")
        if not probe.get("cli_binary"):
            raise RuntimeError(f"未检测到 opencode CLI: {probe.get('install_hint')}")
        return str(probe["cli_binary"])

    def _spawn_dedicated_server(self, spec: SessionSpec, *, clean_dir: Path, mcp_url: str) -> dict[str, Any]:
        bin_path = self._resolve_binary()
        cfg_dir = clean_dir / "config"
        state_dir = clean_dir / "state"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        state_dir.mkdir(parents=True, exist_ok=True)

        perm_map = _build_config_permission_map(
            readonly=spec.readonly,
            zero_local=spec.zero_local_tools,
            allow_web=spec.allow_web_search,
        )
        mcp_cfg: dict[str, Any] = {}
        if mcp_url:
            mcp_cfg["greatwall"] = {"type": "remote", "url": mcp_url, "enabled": True}
        for ext in spec.extra_mcp_servers or []:
            if isinstance(ext, dict) and ext.get("name"):
                name = str(ext["name"])
                if ext.get("url"):
                    mcp_cfg[name] = {"type": "remote", "url": str(ext["url"]), "enabled": True}
                elif ext.get("command"):
                    cmd_list = [str(ext["command"]), *[str(a) for a in (ext.get("args") or [])]]
                    mcp_cfg[name] = {"type": "local", "command": cmd_list, "enabled": True}

        oc_cfg: dict[str, Any] = {
            "$schema": "https://opencode.ai/config.json",
            "permission": perm_map,
            "mcp": mcp_cfg,
        }
        full_sys = (spec.system_prompt_md or "").strip()
        if full_sys:
            full_sys += build_harness_mcp_namespace_hint("opencode")
            prompt_file = cfg_dir / "gw_role_prompt.md"
            atomic_write_text_retry(prompt_file, full_sys)
            oc_cfg["instructions"] = [str(prompt_file)]
        if spec.model:
            oc_cfg["model"] = spec.model

        atomic_write_text_retry(cfg_dir / "opencode.json", json.dumps(oc_cfg, ensure_ascii=False, indent=2))
        # M-09：写 port=0 防止撞死用户桌面端 28894 默认端口
        atomic_write_text_retry(cfg_dir / "opencode" / "service.json", json.dumps({"port": 0}, indent=2))

        port = _pick_free_port()
        password = secrets.token_hex(16)
        # 保留 XDG_DATA_HOME 共享 opencode.db 复用登录态并支持跨进程原生 fork
        env = build_hardened_env(
            overrides={
                "OPENCODE_CONFIG_DIR": str(cfg_dir),
                "XDG_CONFIG_HOME": str(cfg_dir),
                "XDG_STATE_HOME": str(state_dir),
                "OPENCODE_SERVER_PASSWORD": password,
            }
        )
        cmd = [bin_path, "serve", "--hostname", "127.0.0.1", "--port", str(port)]
        popen_kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "cwd": str(Path(os.path.realpath(spec.cwd))),
            "env": env,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(cmd, **popen_kwargs)
        job = Win32JobHandle(proc.pid)
        proc_rec_id = ""
        if self._proc_registry is not None:
            proc_rec_id = self._proc_registry.register(
                pid=proc.pid, owner_harness="opencode", kind="serve", command=cmd, meta={"logical_sid": spec.logical_sid}
            )

        # M-23：持续后台排空 stdout/stderr 管道，杜绝长跑数小时写满 OS 管道死锁
        stderr_tail: list[str] = []

        def _drain(pipe: Any, capture: bool) -> None:
            if pipe is None:
                return
            try:
                for raw in pipe:
                    if capture:
                        ln = redact_sensitive_text(raw.decode("utf-8", errors="replace").rstrip())
                        if ln:
                            stderr_tail.append(ln)
                            if len(stderr_tail) > 25:
                                stderr_tail.pop(0)
            except Exception:
                pass

        threading.Thread(target=_drain, args=(proc.stdout, False), daemon=True).start()
        threading.Thread(target=_drain, args=(proc.stderr, True), daemon=True).start()

        client = _OpenCodeHttpClient("127.0.0.1", port, password)
        deadline = time.monotonic() + self._startup_timeout_sec
        ready = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                job.terminate_and_close()
                if self._proc_registry and proc_rec_id:
                    self._proc_registry.unregister(proc_rec_id)
                raise RuntimeError(f"opencode serve 启动早退 (rc={proc.returncode}): {' | '.join(stderr_tail[-6:])}")
            try:
                client.request_json("GET", "/api/info", timeout_sec=1.5)
                ready = True
                break
            except Exception:
                time.sleep(0.2)
        if not ready:
            terminate_process_tree(proc)
            job.terminate_and_close()
            if self._proc_registry and proc_rec_id:
                self._proc_registry.unregister(proc_rec_id)
            raise TimeoutError(f"opencode serve 启动超时 ({self._startup_timeout_sec}s): {' | '.join(stderr_tail[-6:])}")

        return {
            "proc": proc,
            "job": job,
            "proc_rec_id": proc_rec_id,
            "client": client,
            "port": port,
            "stderr_tail": stderr_tail,
            "clean_dir": clean_dir,
        }

    def open_session(self, spec: SessionSpec) -> SessionHandle:
        eff_cwd = str(Path(os.path.realpath(spec.cwd)))
        clean_root = Path(spec.clean_root or (Path(spec.workspace_root) / ".greatwall_runtime" / "oc_homes" / spec.logical_sid))
        clean_dir = clean_root / "clean_opencode"
        srv = self._spawn_dedicated_server(spec, clean_dir=clean_dir, mcp_url=spec.mcp_url)
        client: _OpenCodeHttpClient = srv["client"]
        perms = _build_permission_rules(
            readonly=spec.readonly, zero_local=spec.zero_local_tools, allow_web=spec.allow_web_search
        )
        try:
            if spec.resume_ref and spec.resume_ref.native_session_id and not spec.resume_ref.broken:
                native_sid = spec.resume_ref.native_session_id
                client.request_json("GET", f"/api/session/{urllib.parse.quote(native_sid)}")
                client.request_json("PATCH", f"/api/session/{urllib.parse.quote(native_sid)}", {"permissions": perms})
            else:
                create_body: dict[str, Any] = {
                    "title": f"gw:{spec.role}:{spec.node_id or spec.logical_sid}",
                    "location": {"directory": eff_cwd},
                    "permissions": perms,
                }
                mref = _split_provider_model(spec.model)
                if mref:
                    create_body["model"] = mref
                res = client.request_json("POST", "/api/session", create_body)
                data = res.get("data") if isinstance(res, dict) and isinstance(res.get("data"), dict) else res
                native_sid = str((data or {}).get("id") or "")
                if not native_sid:
                    raise RuntimeError(f"OpenCode session.create 未返回 id: {res}")
            # 注意：绝不可调用 PUT /api/session/{id}/environment 传局部字典！
            # 实机血泪教训（OpenCode v2.5.1）：该 PUT 接口为全量替换语义，局部传 NO_PROXY/OMP_NUM_THREADS 会把
            # Windows 子 Shell 的 PATH / SystemRoot / SystemDrive / WINDIR 全量抹空，导致 python 不可运行并在 cwd 下
            # 产生字面量 `%SystemDrive%\ProgramData\...` 脏目录；所需加固变量已由 _spawn_dedicated_server 的 build_hardened_env() 完整继承。
        except Exception:
            self._shutdown_server(srv)
            raise

        ref = PersistedSessionRef(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=eff_cwd,
            role=spec.role,
            node_id=spec.node_id,
            model=spec.model,
            clean_home_dir=str(clean_dir),
            trace_jsonl_path=spec.trace_jsonl_path,
            resumable=True,
        )
        if self._store is not None:
            self._store.upsert(ref)

        handle = SessionHandle(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=eff_cwd,
            role=spec.role,
            model=spec.model,
            readonly=spec.readonly,
            clean_home_dir=str(clean_dir),
            trace_jsonl_path=spec.trace_jsonl_path,
            ref=ref,
        )
        fact_rec = FactLogEdgeRecorder(
            workspace_root=spec.workspace_root,
            role=spec.role,
            session_id=spec.logical_sid,
            node_id=spec.node_id,
        )
        with self._lock:
            self._live[spec.logical_sid] = {
                "srv": srv,
                "spec": spec,
                "handle": handle,
                "fact_rec": fact_rec,
                "permission_denied_flag": False,
            }
        return handle

    def _query_context_usage(self, client: _OpenCodeHttpClient, native_sid: str) -> UsageSnapshot | None:
        try:
            res = client.request_json(
                "GET", f"/api/experimental/session/{urllib.parse.quote(native_sid)}/context/usage", timeout_sec=5.0
            )
            data = res.get("data") if isinstance(res, dict) and isinstance(res.get("data"), dict) else res
            if not isinstance(data, dict):
                return None
            # 严格对齐 opencode/packages/schema/src/session-context-usage.ts:30-38 -> window.{measured, limit}
            win_obj = data.get("window") if isinstance(data.get("window"), dict) else data
            used = int(win_obj.get("measured") or win_obj.get("used") or win_obj.get("total") or 0)
            limit = int(win_obj.get("limit") or win_obj.get("contextWindow") or win_obj.get("max") or 0)
            cache_obj = (data.get("cache") or {}).get("last") if isinstance(data.get("cache"), dict) else {}
            return UsageSnapshot(
                context_used_tokens=used,
                context_window_size=limit,
                input_tokens=int((cache_obj or {}).get("input") or 0),
                cached_read_tokens=int((cache_obj or {}).get("cacheRead") or 0),
                output_tokens=int(win_obj.get("lastOutput") or 0),
                reasoning_tokens=int(win_obj.get("lastReasoning") or 0),
                source="exact",
            )
        except Exception:
            return None

    def _is_session_idle(self, client: _OpenCodeHttpClient, native_sid: str) -> tuple[bool, dict[str, Any]]:
        """M-24：按 OpenCode V2 契约查询 `/api/session/active` 与 `/api/session/{id}` 对账终态。"""
        try:
            active = client.request_json("GET", "/api/session/active", timeout_sec=5.0)
            active_data = active.get("data") if isinstance(active, dict) and isinstance(active.get("data"), dict) else active
            is_running = isinstance(active_data, dict) and native_sid in active_data
            info_res = client.request_json("GET", f"/api/session/{urllib.parse.quote(native_sid)}", timeout_sec=5.0)
            info = info_res.get("data") if isinstance(info_res, dict) and isinstance(info_res.get("data"), dict) else info_res
            return (not is_running), (info if isinstance(info, dict) else {})
        except Exception:
            return False, {}

    def _fetch_latest_assistant_reply(self, client: _OpenCodeHttpClient, native_sid: str) -> tuple[str, UsageSnapshot]:
        text_parts: list[str] = []
        snap = UsageSnapshot(source="exact")
        try:
            res = client.request_json("GET", f"/api/session/{urllib.parse.quote(native_sid)}/message?limit=10", timeout_sec=10.0)
            rows = res.get("data") if isinstance(res, dict) and isinstance(res.get("data"), list) else (res if isinstance(res, list) else [])
            for msg in reversed(rows):
                if not isinstance(msg, dict):
                    continue
                role = str(msg.get("role") or (msg.get("info") or {}).get("role") or "")
                if role != "assistant":
                    continue
                parts = msg.get("parts") or []
                for pt in parts:
                    if isinstance(pt, dict) and pt.get("type") == "text" and isinstance(pt.get("text"), str):
                        text_parts.append(pt["text"])
                tokens = msg.get("tokens") or (msg.get("info") or {}).get("tokens") or {}
                if isinstance(tokens, dict):
                    snap.input_tokens = int(tokens.get("input") or 0)
                    snap.output_tokens = int(tokens.get("output") or 0)
                    snap.reasoning_tokens = int(tokens.get("reasoning") or 0)
                    cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
                    snap.cached_read_tokens = int(cache.get("read") or 0)
                    snap.context_used_tokens = snap.input_tokens + snap.cached_read_tokens + snap.output_tokens
                break
        except Exception:
            pass
        return "\n".join(text_parts).strip(), snap

    def _wait_until_idle(self, client: _OpenCodeHttpClient, native_sid: str, *, timeout_sec: float = 15.0) -> None:
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            idle, _ = self._is_session_idle(client, native_sid)
            if idle:
                return
            time.sleep(0.25)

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
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            raise RuntimeError(f"OpenCode 会话未打开: {handle.logical_sid}")
        srv = ctx["srv"]
        client: _OpenCodeHttpClient = srv["client"]
        proc: subprocess.Popen[Any] = srv["proc"]
        fact_rec: FactLogEdgeRecorder = ctx["fact_rec"]
        native_sid = handle.native_session_id
        t0 = time.time()

        # M-08：确保前序 abort/turn 已彻底归于 idle 再派发新一轮
        self._wait_until_idle(client, native_sid, timeout_sec=10.0)

        done_ev = threading.Event()
        state: dict[str, Any] = {
            "chunks": [],
            "ended_texts": [],
            "tool_names": {},
            "tool_inputs": {},
            "tool_events": [],
            "denied": [],
            "usage": UsageSnapshot(source="exact"),
            "stop_reason": "end_turn",
            "error_message": "",
            "error_code": "",
            "retryable": False,
            "watermark_trigger": "",
            "retry_count": 0,
            "retry_first_ts": 0.0,
            "in_flight_tools": set(),
            "last_activity": time.monotonic(),
        }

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

        def _sse_loop() -> None:
            while not done_ev.is_set() and proc.poll() is None:
                conn: http.client.HTTPConnection | None = None
                try:
                    conn, resp = client.open_sse("/api/event", timeout_sec=_SSE_IDLE_RECONNECT_SEC)
                    buf = b""
                    while not done_ev.is_set():
                        line = resp.readline()
                        if not line:
                            break
                        if line.startswith(b"data:"):
                            buf += line[5:].strip()
                        elif line in (b"\r\n", b"\n") and buf:
                            raw_s = buf.decode("utf-8", errors="replace")
                            buf = b""
                            try:
                                ev = json.loads(raw_s)
                            except Exception:
                                continue
                            if not isinstance(ev, dict):
                                continue
                            self._handle_sse_event(ev, handle, client, fact_rec, state, done_ev, on_event, should_stop_on_step, _append_trace)
                except Exception:
                    if done_ev.is_set():
                        break
                    # M-24：SSE 超时或断线后异步对账 SessionInfo 终态，绝不死等漏掉的终态事件
                    idle, info = self._is_session_idle(client, native_sid)
                    if idle and (time.time() - t0) > 1.5:
                        outcome_info = info.get("outcome") if isinstance(info.get("outcome"), dict) else {}
                        if outcome_info.get("type") == "failed":
                            state["stop_reason"] = "error"
                            state["error_message"] = str(outcome_info.get("message") or "OpenCode 执行失败")
                        done_ev.set()
                        break
                    time.sleep(0.5)
                finally:
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass

        sse_thread = threading.Thread(target=_sse_loop, daemon=True)
        sse_thread.start()
        time.sleep(0.15)  # 让 SSE 先挂上再发 prompt，避免首帧竞态

        try:
            client.request_json(
                "POST",
                f"/api/session/{urllib.parse.quote(native_sid)}/prompt",
                {"text": prompt_text},
                timeout_sec=30.0,
            )
        except Exception as exc:
            done_ev.set()
            return UnifiedTurnResult(
                session_id=handle.logical_sid,
                ok=False,
                stop_reason="error",
                error_message=redact_sensitive_text(exc),
                duration_sec=time.time() - t0,
            )

        hard_dl = SleepAwareDeadline(timeout_sec)
        idle_dl = SleepAwareDeadline(min(idle_timeout_sec, timeout_sec))
        last_seen = state["last_activity"]
        while not done_ev.is_set():
            if proc.poll() is not None:
                state["stop_reason"] = "error"
                state["error_message"] = f"opencode serve 进程崩溃 (rc={proc.returncode})"
                done_ev.set()
                break
            if state["in_flight_tools"] or state["last_activity"] != last_seen:
                last_seen = state["last_activity"]
                idle_dl = SleepAwareDeadline(min(idle_timeout_sec, timeout_sec))
            if hard_dl.expired() or idle_dl.expired():
                self.cancel(handle, reason="timeout")
                state["stop_reason"] = "timeout"
                state["error_message"] = f"OpenCode 回合超时 (hard={timeout_sec}s, idle={idle_timeout_sec}s)"
                done_ev.set()
                break
            done_ev.wait(timeout=0.5)

        sse_thread.join(timeout=2.0)
        # 补读最终消息与精确上下文水位（防止 SSE 漏掉文本片段）
        fetched_text, msg_usage = self._fetch_latest_assistant_reply(client, native_sid)
        ctx_usage = self._query_context_usage(client, native_sid)
        final_usage: UsageSnapshot = state["usage"]
        if ctx_usage and ctx_usage.context_used_tokens > 0:
            final_usage.context_used_tokens = ctx_usage.context_used_tokens
            if ctx_usage.context_window_size > 0:
                final_usage.context_window_size = ctx_usage.context_window_size
        elif msg_usage.context_used_tokens > final_usage.context_used_tokens:
            final_usage.context_used_tokens = msg_usage.context_used_tokens
        final_usage.input_tokens = max(final_usage.input_tokens, msg_usage.input_tokens)
        final_usage.output_tokens = max(final_usage.output_tokens, msg_usage.output_tokens)
        final_usage.cached_read_tokens = max(final_usage.cached_read_tokens, msg_usage.cached_read_tokens)

        final_text = "".join(state["chunks"]).strip() or "\n".join(state["ended_texts"]).strip() or fetched_text
        ok = state["stop_reason"] in ("end_turn", "watermark_stop")
        _append_trace("turn/end", {
            "ok": ok,
            "stop_reason": state["stop_reason"],
            "context_used_tokens": final_usage.context_used_tokens,
            "assistant_text": final_text[:16000],
            "denied_tool_attempts": list(state["denied"]),
        })
        return UnifiedTurnResult(
            session_id=handle.logical_sid,
            ok=ok,
            assistant_text=final_text,
            stop_reason=state["stop_reason"],
            watermark_trigger=state["watermark_trigger"],
            error_message=state["error_message"],
            error_code=state["error_code"],
            retryable=bool(state["retryable"]),
            usage=final_usage,
            denied_tool_attempts=list(state["denied"]),
            tool_events=list(state["tool_events"]),
            duration_sec=time.time() - t0,
        )

    def _handle_sse_event(
        self,
        ev: dict[str, Any],
        handle: SessionHandle,
        client: _OpenCodeHttpClient,
        fact_rec: FactLogEdgeRecorder,
        state: dict[str, Any],
        done_ev: threading.Event,
        on_event: EventCallback | None,
        should_stop_on_step: StepStopCallback | None,
        append_trace: Any,
    ) -> None:
        etype = str(ev.get("type") or "")
        data = ev.get("data") if isinstance(ev.get("data"), dict) else (ev.get("payload") if isinstance(ev.get("payload"), dict) else (ev.get("properties") if isinstance(ev.get("properties"), dict) else ev))
        sid = str(data.get("sessionID") or (data.get("info") or {}).get("sessionID") or "")
        if sid and sid != handle.native_session_id:
            return
        state["last_activity"] = time.monotonic()

        if etype in ("session.execution.succeeded", "session.execution.idle", "session.idle"):
            done_ev.set()
            return
        if etype == "session.execution.failed":
            if not state["watermark_trigger"]:
                err = data.get("error") if isinstance(data.get("error"), dict) else data
                emsg = redact_sensitive_text(err.get("message") or err)
                state["stop_reason"] = "usage_limit" if ("429" in emsg or "rate" in emsg.lower() or "quota" in emsg.lower()) else "error"
                state["error_code"] = "RATE_LIMITED" if state["stop_reason"] == "usage_limit" else "OPENCODE_EXEC_FAILED"
                state["error_message"] = emsg
                state["retryable"] = state["stop_reason"] == "usage_limit"
            done_ev.set()
            return
        if etype == "session.execution.interrupted":
            if not state["watermark_trigger"]:
                state["stop_reason"] = "cancelled"
            done_ev.set()
            return
        if etype in ("session.retry.scheduled", "session.status", "session.execution.retry"):
            status_obj = data.get("status") if isinstance(data.get("status"), dict) else data
            if etype != "session.status" or str(status_obj.get("type") or "") == "retry":
                # M-23：破除 OpenCode 永不放弃无限退避死等陷阱
                now_m = time.monotonic()
                if state["retry_first_ts"] == 0.0:
                    state["retry_first_ts"] = now_m
                state["retry_count"] += 1
                if state["retry_count"] >= _MAX_RETRY_STREAK or (now_m - state["retry_first_ts"]) >= _MAX_RETRY_WINDOW_SEC:
                    state["stop_reason"] = "usage_limit"
                    state["error_code"] = "OPENCODE_RETRY_EXHAUSTED"
                    state["error_message"] = f"OpenCode 上游持续重试超限 ({state['retry_count']} 次)，已主动中止并转冷却槽"
                    state["retryable"] = True
                    try:
                        client.request_json("POST", f"/api/session/{urllib.parse.quote(handle.native_session_id)}/interrupt", {}, timeout_sec=5.0)
                    except Exception:
                        pass
                    done_ev.set()
            return
        if etype in ("permission.asked", "session.permission.asked"):
            req_id = str(data.get("id") or data.get("requestID") or "")
            action_name = str(data.get("action") or data.get("permission") or "").lower()
            is_write = action_name in ("write", "edit", "patch", "bash", "shell", "code_execution")
            decision = "reject" if (handle.readonly and is_write) else "once"
            if decision == "reject":
                state["denied"].append(f"readonly:{action_name}")
            if req_id:
                try:
                    client.request_json(
                        "POST",
                        f"/api/session/{urllib.parse.quote(handle.native_session_id)}/permission/{urllib.parse.quote(req_id)}/reply",
                        {"decision": decision},
                        timeout_sec=5.0,
                    )
                except Exception:
                    pass
            return
        if etype == "session.text.delta":
            delta = str(data.get("delta") or "")
            if delta:
                state["chunks"].append(delta)
            return
        if etype == "session.text.ended":
            txt = str(data.get("text") or "").strip()
            if txt:
                state["ended_texts"].append(txt)
            return
        if etype == "session.reasoning.ended":
            th = str(data.get("text") or "").strip()
            if th:
                append_trace("agent_thought", {"text": redact_sensitive_text(th)[:6000]})
            return
        if etype == "session.tool.input.started":
            cid = str(data.get("id") or "")
            tname = str(data.get("name") or "")
            if cid:
                state["tool_names"][cid] = tname
                state["in_flight_tools"].add(cid)
            return
        if etype == "session.tool.called":
            cid = str(data.get("id") or "")
            if cid:
                state["in_flight_tools"].add(cid)
                if isinstance(data.get("input"), dict):
                    state["tool_inputs"][cid] = data["input"]
            return
        if etype in ("session.tool.success", "session.tool.failed"):
            cid = str(data.get("id") or "")
            state["in_flight_tools"].discard(cid)
            tname = str(state["tool_names"].get(cid) or data.get("name") or "tool")
            t_in = state["tool_inputs"].get(cid) or {}
            is_err = etype == "session.tool.failed"
            raw_content = data.get("error") if is_err else data.get("content")
            t_out = json.dumps(raw_content, ensure_ascii=False) if not isinstance(raw_content, str) else raw_content
            fact_rec.record_native_tool_completion(tool_name=tname, tool_input=t_in, is_error=is_err)
            rec = {"kind": "tool_call_update", "toolCallId": cid, "title": tname, "status": "error" if is_err else "completed", "rawInput": json.dumps(t_in, ensure_ascii=False)[:2400], "outputText": redact_sensitive_text(t_out)[:4500]}
            state["tool_events"].append(rec)
            append_trace("tool_call_update", rec)
            if callable(on_event):
                try:
                    on_event(StreamEvent(kind="tool_end", session_id=handle.logical_sid, tool_call_id=cid, tool_name=tname, tool_input=t_in, tool_output=t_out, status=rec["status"]))
                except Exception:
                    pass
            return
        if etype == "session.step.ended":
            tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else {}
            if tokens:
                u: UsageSnapshot = state["usage"]
                u.input_tokens = int(tokens.get("input") or u.input_tokens)
                u.output_tokens = int(tokens.get("output") or u.output_tokens)
                u.reasoning_tokens = int(tokens.get("reasoning") or u.reasoning_tokens)
                cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
                u.cached_read_tokens = int(cache.get("read") or u.cached_read_tokens)
                u.context_used_tokens = u.input_tokens + u.cached_read_tokens + u.output_tokens
            ctx_u = self._query_context_usage(client, handle.native_session_id)
            if ctx_u and ctx_u.context_used_tokens > 0:
                state["usage"].context_used_tokens = ctx_u.context_used_tokens
                if ctx_u.context_window_size > 0:
                    state["usage"].context_window_size = ctx_u.context_window_size
            if callable(should_stop_on_step) and not state["watermark_trigger"] and not state["in_flight_tools"]:
                trig = should_stop_on_step(state["usage"])
                if trig:
                    state["watermark_trigger"] = str(trig)
                    state["stop_reason"] = "watermark_stop"
                    try:
                        client.request_json("POST", f"/api/session/{urllib.parse.quote(handle.native_session_id)}/interrupt", {}, timeout_sec=5.0)
                    except Exception:
                        pass

    def steer(self, handle: SessionHandle, message_text: str) -> bool:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            return False
        client: _OpenCodeHttpClient = ctx["srv"]["client"]
        try:
            client.request_json(
                "POST",
                f"/api/session/{urllib.parse.quote(handle.native_session_id)}/prompt",
                {"text": str(message_text), "delivery": "steer"},
                timeout_sec=10.0,
            )
            return True
        except Exception:
            return False

    def cancel(self, handle: SessionHandle, *, reason: str = "cancelled") -> None:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            return
        client: _OpenCodeHttpClient = ctx["srv"]["client"]
        try:
            client.request_json("POST", f"/api/session/{urllib.parse.quote(handle.native_session_id)}/interrupt", {}, timeout_sec=5.0)
        except Exception:
            pass
        # M-08：强制阻塞等待服务端确认归于 idle，防旧 abort 落地误杀下一拍
        self._wait_until_idle(client, handle.native_session_id, timeout_sec=12.0)

    def set_readonly(self, handle: SessionHandle, readonly: bool, *, phase: str = "") -> None:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            return
        handle.readonly = bool(readonly)
        spec: SessionSpec = ctx["spec"]
        perms = _build_permission_rules(
            readonly=bool(readonly), zero_local=spec.zero_local_tools, allow_web=spec.allow_web_search
        )
        client: _OpenCodeHttpClient = ctx["srv"]["client"]
        client.request_json("PATCH", f"/api/session/{urllib.parse.quote(handle.native_session_id)}", {"permissions": perms})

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
        """跨进程跨重启原生 `POST /api/session/{parent_id}/fork`（共享 opencode.db WAL，支持 S1/S2 二次独立 Fork）。"""
        eff_cwd = str(Path(os.path.realpath(new_cwd)))
        c_root = Path(clean_root or (Path(eff_cwd) / ".greatwall_runtime" / "oc_forks" / new_logical_sid))
        spec = SessionSpec(
            logical_sid=new_logical_sid,
            role=parent_ref.role or "explorer",
            cwd=eff_cwd,
            workspace_root=eff_cwd,
            mcp_url=new_mcp_url,
            model=parent_ref.model,
            system_prompt_md=extra_system_prompt,
            node_id=parent_ref.node_id,
            readonly=bool(readonly),
            clean_root=str(c_root),
            trace_jsonl_path=trace_jsonl_path,
        )
        srv = self._spawn_dedicated_server(spec, clean_dir=c_root / "clean_opencode", mcp_url=new_mcp_url)
        client: _OpenCodeHttpClient = srv["client"]
        perms = _build_permission_rules(readonly=bool(readonly), zero_local=False, allow_web=False)
        try:
            res = client.request_json("POST", f"/api/session/{urllib.parse.quote(parent_ref.native_session_id)}/fork", {})
            data = res.get("data") if isinstance(res, dict) and isinstance(res.get("data"), dict) else res
            fork_sid = str((data or {}).get("id") or "")
            if not fork_sid:
                raise RuntimeError(f"OpenCode session.fork 未返回 id: {res}")
            client.request_json("PATCH", f"/api/session/{urllib.parse.quote(fork_sid)}", {"permissions": perms})
        except Exception:
            self._shutdown_server(srv)
            raise

        ref = PersistedSessionRef(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id=fork_sid,
            cwd=eff_cwd,
            role=spec.role,
            node_id=spec.node_id,
            model=spec.model,
            clean_home_dir=str(c_root / "clean_opencode"),
            trace_jsonl_path=trace_jsonl_path,
            resumable=True,
            extra={"forked_from": parent_ref.native_session_id},
        )
        if self._store is not None:
            self._store.upsert(ref)
        handle = SessionHandle(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id=fork_sid,
            cwd=eff_cwd,
            role=spec.role,
            model=spec.model,
            readonly=bool(readonly),
            clean_home_dir=str(c_root / "clean_opencode"),
            trace_jsonl_path=trace_jsonl_path,
            ref=ref,
        )
        with self._lock:
            self._live[new_logical_sid] = {
                "srv": srv,
                "spec": spec,
                "handle": handle,
                "fact_rec": FactLogEdgeRecorder(workspace_root=eff_cwd, role=spec.role, session_id=new_logical_sid, node_id=spec.node_id),
            }
        return handle

    def _shutdown_server(self, srv: dict[str, Any]) -> None:
        proc = srv.get("proc")
        job = srv.get("job")
        rec_id = srv.get("proc_rec_id")
        if proc is not None:
            terminate_process_tree(proc)
        if job is not None:
            job.terminate_and_close()
        if self._proc_registry and rec_id:
            self._proc_registry.unregister(rec_id)

    def close_session(self, handle: SessionHandle, *, archive: bool = False) -> None:
        with self._lock:
            ctx = self._live.pop(handle.logical_sid, None)
        if not ctx:
            return
        self._shutdown_server(ctx["srv"])

    def close(self) -> None:
        with self._lock:
            items = list(self._live.values())
            self._live.clear()
        for ctx in items:
            self._shutdown_server(ctx["srv"])
