"""GreatWall v0.5 OpenCode V2 (`v2.5.1+`) 原生 `opencode serve` 防腐驱动（零第三方依赖）。

本版核心根治：
1. 唯一真相源 `RoleViewSpec`：权限规则与 `permission_map` 唯一由 `spec.effective_view()` 派生，
   `set_readonly()` 同步更新远端 `PATCH /api/session/{id}` 与本地活态 `permission_map`；
2. 保留单 provider 内存透传 `OPENCODE_CONFIG_CONTENT`（零磁盘泄密、零继承用户无关 MCP/Skills）；
3. 全院唯一 420s 静止看门狗（`TurnLivenessTracker`），彻底废除整轮短墙钟硬杀；
4. `cancel()` 发 `/interrupt` 后等待至 `idle`（最长 `wait_settled_sec`）才返回；
5. `fork_session` 透传正确 `workspace_root`。
"""

from __future__ import annotations

import http.client
import json
import os
import secrets
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

from ....daemon.process_supervisor import ManagedProcessRegistry, Win32JobHandle
from ...contracts import (
    EventCallback,
    HarnessSessionDriver,
    LocalAccessLevel,
    PersistedSessionRef,
    RoleViewSpec,
    SessionHandle,
    SessionSpec,
    StepStopCallback,
    StreamEvent,
    UnifiedTurnResult,
    UsageSnapshot,
    build_harness_mcp_namespace_hint,
)
from ...env_probe import probe_harness_installation
from ...hardening import (
    atomic_write_text_retry,
    build_hardened_env,
    redact_sensitive_text,
    terminate_process_tree,
)
from ...liveness import (
    DEFAULT_CANCEL_SETTLE_SEC,
    DEFAULT_IDLE_TIMEOUT_SEC,
    TurnLivenessPolicy,
    TurnLivenessTracker,
)
from ...session_store import RuntimeSessionStore
from ...trace_projection import FactLogEdgeRecorder
from .http_client import (
    OpenCodeHttpClient as _OpenCodeHttpClient,
    SSE_IDLE_RECONNECT_SEC as _SSE_IDLE_RECONNECT_SEC,
    pick_free_port as _pick_free_port,
    split_provider_model as _split_provider_model,
)
from .sanitizer import (
    OPENCODE_DENIED_PERMISSIONS,
    build_config_permission_map as _build_config_permission_map,
    build_permission_rules as _build_permission_rules,
)

_MAX_RETRY_STREAK = 5
_MAX_RETRY_WINDOW_SEC = 90.0


def _load_user_custom_providers(config_home: Path | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """只读提取本机用户 OpenCode 配置中的自定义 `providers`/`provider` 区块（绝不透传用户的 mcp/skills/plugins）。"""
    home = Path.home()
    root = config_home or Path(os.environ.get("XDG_CONFIG_HOME") or (home / ".config"))
    for fp in (root / "opencode" / "opencode.json",):
        try:
            if not fp.is_file():
                continue
            raw = json.loads(fp.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                continue
            p_v2 = raw.get("providers") if isinstance(raw.get("providers"), dict) else {}
            p_v1 = raw.get("provider") if isinstance(raw.get("provider"), dict) else {}
            if p_v2 or p_v1:
                return dict(p_v2), dict(p_v1)
        except Exception:
            continue
    return {}, {}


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

    def _spawn_dedicated_server(
        self,
        spec: SessionSpec,
        *,
        view: RoleViewSpec,
        clean_dir: Path,
        mcp_url: str,
    ) -> dict[str, Any]:
        bin_path = self._resolve_binary()
        cfg_dir = clean_dir / "config"
        state_dir = clean_dir / "state"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        state_dir.mkdir(parents=True, exist_ok=True)

        perm_map = _build_config_permission_map(view=view)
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
        selected = _split_provider_model(spec.model)
        provider_cfg: dict[str, Any] = {}
        if selected:
            pid = selected["providerID"]
            for key, mapping in zip(("providers", "provider"), _load_user_custom_providers()):
                if isinstance(mapping.get(pid), dict):
                    provider_cfg[key] = {pid: mapping[pid]}

        full_sys = (spec.system_prompt_md or "").strip()
        if full_sys:
            full_sys += build_harness_mcp_namespace_hint("opencode")
            prompt_file = cfg_dir / "gw_role_prompt.md"
            atomic_write_text_retry(prompt_file, full_sys)
            oc_cfg["instructions"] = [str(prompt_file)]
        if spec.model:
            oc_cfg["model"] = spec.model

        atomic_write_text_retry(cfg_dir / "opencode.json", json.dumps(oc_cfg, ensure_ascii=False, indent=2))
        atomic_write_text_retry(cfg_dir / "opencode" / "service.json", json.dumps({"port": 0}, indent=2))

        port = _pick_free_port()
        password = secrets.token_hex(16)
        env = build_hardened_env(
            overrides={
                "OPENCODE_CONFIG_DIR": str(cfg_dir),
                "OPENCODE_CONFIG_CONTENT": json.dumps(provider_cfg, ensure_ascii=False),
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
        view: RoleViewSpec = spec.effective_view()
        eff_cwd = str(Path(os.path.realpath(spec.cwd)))
        clean_root = Path(spec.clean_root or (Path(spec.workspace_root) / ".greatwall_runtime" / "oc_homes" / spec.logical_sid))
        clean_dir = clean_root / "clean_opencode"
        srv = self._spawn_dedicated_server(spec, view=view, clean_dir=clean_dir, mcp_url=spec.mcp_url)
        client: _OpenCodeHttpClient = srv["client"]
        perms = _build_permission_rules(view=view)
        perm_map = _build_config_permission_map(view=view)
        try:
            if spec.resume_ref and spec.resume_ref.native_session_id and not spec.resume_ref.broken:
                native_sid = spec.resume_ref.native_session_id
                client.request_json("GET", f"/api/session/{urllib.parse.quote(native_sid)}")
                client.request_json("PATCH", f"/api/session/{urllib.parse.quote(native_sid)}", {"permissions": perms})
            else:
                create_body: dict[str, Any] = {
                    "title": f"gw:{view.logical_role}:{spec.node_id or spec.logical_sid}",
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
        except Exception:
            self._shutdown_server(srv)
            raise

        ref = PersistedSessionRef(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=eff_cwd,
            role="conference_participant" if view.logical_role == "conference_participant" else view.canonical_role,
            node_id=spec.node_id,
            model=spec.model,
            clean_home_dir=str(clean_dir),
            trace_jsonl_path=spec.trace_jsonl_path,
            workspace_root=spec.workspace_root,
            resumable=True,
            extra={
                "logical_role": view.logical_role,
                **({"conference_id": spec.conference_id} if spec.conference_id else {}),
            },
        )
        if self._store is not None:
            self._store.upsert(ref)

        handle = SessionHandle(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=eff_cwd,
            role=view.canonical_role,
            model=spec.model,
            readonly=view.readonly,
            clean_home_dir=str(clean_dir),
            trace_jsonl_path=spec.trace_jsonl_path,
            view=view,
            ref=ref,
        )
        fact_rec = FactLogEdgeRecorder(
            workspace_root=spec.workspace_root,
            role=view.canonical_role,
            session_id=spec.logical_sid,
            node_id=spec.node_id,
        )
        with self._lock:
            self._live[spec.logical_sid] = {
                "srv": srv,
                "spec": spec,
                "view": view,
                "permission_map": perm_map,
                "handle": handle,
                "fact_rec": fact_rec,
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
            # OpenCode V2 `/message` 默认按时间倒序（最新在前，type="assistant", content=[{type:"text", text:...}]），
            # 老版 V1 为正序（role="assistant", parts=[...]）；统一按 created 时间降序择最新助手消息！
            def _msg_ts(m: Any) -> int:
                if not isinstance(m, dict):
                    return 0
                tm = m.get("time") or (m.get("info") or {}).get("time") or {}
                if isinstance(tm, dict):
                    return int(tm.get("completed") or tm.get("created") or 0)
                return 0

            ordered = sorted([m for m in rows if isinstance(m, dict)], key=_msg_ts, reverse=True)
            for msg in ordered:
                mtype = str(msg.get("type") or "").strip().lower()
                role = str(msg.get("role") or (msg.get("info") or {}).get("role") or "").strip().lower()
                if mtype != "assistant" and role != "assistant":
                    continue
                items = msg.get("content") if isinstance(msg.get("content"), list) else (msg.get("parts") or [])
                for pt in items:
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

    def _check_turn_settled_via_messages(
        self, client: _OpenCodeHttpClient, native_sid: str, prompt_sent_ms: int
    ) -> tuple[bool, str]:
        """对账本轮 prompt 之后是否已产生服务端 idle 终态消息（彻底消除 SSE 建连竞态/丢帧假超时 #41）。"""
        try:
            res = client.request_json("GET", f"/api/session/{urllib.parse.quote(native_sid)}/message?limit=6", timeout_sec=5.0)
            rows = res.get("data") if isinstance(res, dict) and isinstance(res.get("data"), list) else (res if isinstance(res, list) else [])
            for msg in rows:
                if not isinstance(msg, dict):
                    continue
                tm = msg.get("time") if isinstance(msg.get("time"), dict) else {}
                created = int(tm.get("created") or tm.get("completed") or 0)
                if created < (prompt_sent_ms - 500):
                    continue
                mtype = str(msg.get("type") or "").strip().lower()
                if mtype == "idle":
                    return True, str(msg.get("outcome") or "succeeded").strip().lower()
        except Exception:
            pass
        return False, ""

    def _wait_until_idle(self, client: _OpenCodeHttpClient, native_sid: str, *, timeout_sec: float = DEFAULT_CANCEL_SETTLE_SEC) -> None:
        deadline = time.monotonic() + max(0.5, float(timeout_sec))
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
        idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC,
        liveness: TurnLivenessPolicy | None = None,
        on_event: EventCallback | None = None,
        should_stop_on_step: StepStopCallback | None = None,
        timeout_sec: float | None = None,
    ) -> UnifiedTurnResult:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
            if ctx is not None:
                ctx["cancel_requested_reason"] = ""
        if not ctx:
            raise RuntimeError(f"OpenCode 会话未打开: {handle.logical_sid}")
        srv = ctx["srv"]
        client: _OpenCodeHttpClient = srv["client"]
        proc: subprocess.Popen[Any] = srv["proc"]
        fact_rec: FactLogEdgeRecorder = ctx["fact_rec"]
        native_sid = handle.native_session_id
        t0 = time.time()

        eff_policy = liveness or TurnLivenessPolicy(
            idle_timeout_sec=float(idle_timeout_sec or DEFAULT_IDLE_TIMEOUT_SEC),
            soft_deadline_sec=float(timeout_sec) if timeout_sec is not None else None,
        )
        tracker = TurnLivenessTracker(eff_policy)

        self._wait_until_idle(client, native_sid, timeout_sec=eff_policy.cancel_settle_sec)

        done_ev = threading.Event()
        state: dict[str, Any] = {
            "chunks": [],
            "ended_texts": [],
            "tool_names": {},
            "tool_inputs": {},
            "tool_events": [],
            "denied": [],
            "ctx": ctx,
            "usage": UsageSnapshot(source="exact"),
            "stop_reason": "end_turn",
            "error_message": "",
            "error_code": "",
            "retryable": False,
            "watermark_trigger": "",
            "retry_count": 0,
            "retry_first_ts": 0.0,
            "last_event": "",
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

        _append_trace("turn/start", {"model": handle.model, "prompt_chars": len(prompt_text), "prompt_preview": prompt_text[:2000]})
        sse_ready_ev = threading.Event()

        def _sse_loop() -> None:
            while not done_ev.is_set() and proc.poll() is None:
                conn: http.client.HTTPConnection | None = None
                try:
                    conn, resp = client.open_sse("/api/event", timeout_sec=_SSE_IDLE_RECONNECT_SEC)
                    sse_ready_ev.set()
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
                            if isinstance(ev, dict):
                                self._handle_sse_event(
                                    ev, handle, client, fact_rec, state, tracker, done_ev, on_event, should_stop_on_step, _append_trace
                                )
                except Exception:
                    if done_ev.is_set():
                        break
                    idle, info = self._is_session_idle(client, native_sid)
                    if idle and (time.time() - t0) > 1.5:
                        cancel_req = str(ctx.get("cancel_requested_reason") or "").strip()
                        outcome_info = info.get("outcome") if isinstance(info.get("outcome"), dict) else {}
                        otype = str(outcome_info.get("type") or "").strip().lower()
                        if cancel_req and not state["watermark_trigger"]:
                            state["stop_reason"] = "timeout" if cancel_req == "timeout" else "cancelled"
                            state["error_code"] = "IDLE_TIMEOUT" if cancel_req == "timeout" else "CANCELLED"
                        elif otype in ("cancelled", "canceled", "aborted", "interrupted"):
                            state["stop_reason"] = "cancelled"
                            state["error_code"] = "CANCELLED"
                        elif otype == "failed":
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
        sse_ready_ev.wait(timeout=3.0)
        prompt_sent_ms = int(time.time() * 1000)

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

        last_idle_reconcile_ts = time.monotonic()
        while not done_ev.is_set():
            if proc.poll() is not None:
                cancel_req = str(ctx.get("cancel_requested_reason") or "").strip()
                if cancel_req and not state["watermark_trigger"]:
                    state["stop_reason"] = "timeout" if cancel_req == "timeout" else "cancelled"
                    state["error_code"] = "IDLE_TIMEOUT" if cancel_req == "timeout" else "CANCELLED"
                elif not state["watermark_trigger"]:
                    state["stop_reason"] = "error"
                    state["error_message"] = f"opencode serve 进程崩溃 (rc={proc.returncode})"
                done_ev.set()
                break
            now_m = time.monotonic()
            # 低频优雅终态对账（#41）：若偶发 SSE 建连竞态或丢帧导致已完工未醒，6s 静默后主动核对服务端终态，绝不白等 420s 误判超时！
            if (
                not tracker.has_in_flight_tools
                and tracker.idle_sec() >= 6.0
                and (now_m - last_idle_reconcile_ts) >= 5.0
                and (time.time() - t0) >= 2.5
            ):
                last_idle_reconcile_ts = now_m
                idle_now, _ = self._is_session_idle(client, native_sid)
                if idle_now:
                    settled, msg_outcome = self._check_turn_settled_via_messages(client, native_sid, prompt_sent_ms)
                    if settled:
                        cancel_req = str(ctx.get("cancel_requested_reason") or "").strip()
                        if cancel_req and not state["watermark_trigger"]:
                            state["stop_reason"] = "timeout" if cancel_req == "timeout" else "cancelled"
                            state["error_code"] = "IDLE_TIMEOUT" if cancel_req == "timeout" else "CANCELLED"
                        elif msg_outcome in ("cancelled", "canceled", "aborted", "interrupted"):
                            state["stop_reason"] = "cancelled"
                            state["error_code"] = "CANCELLED"
                        elif msg_outcome == "failed" and not state["watermark_trigger"]:
                            state["stop_reason"] = "error"
                            state["error_message"] = state["error_message"] or "OpenCode 回合执行失败"
                        done_ev.set()
                        break
            if tracker.should_emit_progress_log():
                _append_trace(
                    "turn/progress",
                    {
                        "last_event": state.get("last_event", ""),
                        "elapsed_sec": round(tracker.elapsed_sec(), 1),
                        "quiet_sec": round(tracker.idle_sec(), 1),
                        "in_flight": tracker.in_flight_count,
                    },
                )
            stalled, stall_reason = tracker.check_stalled()
            if stalled:
                done_ev.set()
                self.cancel(handle, reason="timeout", wait_settled_sec=eff_policy.cancel_settle_sec)
                state["stop_reason"] = "timeout"
                state["error_code"] = "IDLE_TIMEOUT" if stall_reason == "idle_timeout" else "SOFT_DEADLINE"
                state["error_message"] = f"OpenCode 回合看门狗触发 ({stall_reason}, idle={eff_policy.idle_timeout_sec:.0f}s)"
                break
            done_ev.wait(timeout=0.5)

        sse_thread.join(timeout=2.0)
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
        _append_trace(
            "turn/end",
            {
                "ok": ok,
                "stop_reason": state["stop_reason"],
                "error_code": state["error_code"],
                "context_used_tokens": final_usage.context_used_tokens,
                "assistant_text": final_text[:16000],
                "denied_tool_attempts": list(state["denied"]),
            },
        )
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
        tracker: TurnLivenessTracker,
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
        if etype.startswith(("session.text.", "session.reasoning.", "session.tool.", "session.step.")):
            state["last_event"] = etype
            tracker.mark_activity()

        if etype in ("session.execution.succeeded", "session.execution.idle", "session.idle"):
            tracker.clear_in_flight_tools()
            done_ev.set()
            return
        if etype == "session.execution.failed":
            tracker.clear_in_flight_tools()
            if not state["watermark_trigger"]:
                cancel_req = str((state.get("ctx") or {}).get("cancel_requested_reason") or "").strip()
                err = data.get("error") if isinstance(data.get("error"), dict) else data
                err_name = str(err.get("name") or err.get("type") or err.get("code") or "").strip().lower() if isinstance(err, dict) else ""
                raw_msg = err.get("message") if isinstance(err, dict) else err
                emsg = redact_sensitive_text(raw_msg).strip() if raw_msg not in (None, "", {}) else ""
                is_abort_err = bool(cancel_req and cancel_req != "timeout") or any(
                    tok in err_name or tok in emsg.lower() for tok in ("abort", "cancel", "interrupt")
                )
                if is_abort_err:
                    state["stop_reason"] = "cancelled"
                    state["error_code"] = "CANCELLED"
                    state["error_message"] = ""
                    state["retryable"] = False
                elif cancel_req == "timeout":
                    state["stop_reason"] = "timeout"
                    state["error_code"] = "IDLE_TIMEOUT"
                    state["retryable"] = True
                else:
                    emsg_final = emsg or redact_sensitive_text(err)
                    state["stop_reason"] = "usage_limit" if ("429" in emsg_final or "rate" in emsg_final.lower() or "quota" in emsg_final.lower()) else "error"
                    state["error_code"] = "RATE_LIMITED" if state["stop_reason"] == "usage_limit" else "OPENCODE_EXEC_FAILED"
                    state["error_message"] = emsg_final
                    state["retryable"] = state["stop_reason"] == "usage_limit"
            done_ev.set()
            return
        if etype == "session.execution.interrupted":
            tracker.clear_in_flight_tools()
            if not state["watermark_trigger"]:
                cancel_req = str((state.get("ctx") or {}).get("cancel_requested_reason") or "").strip()
                state["stop_reason"] = "timeout" if cancel_req == "timeout" else "cancelled"
                state["error_code"] = "IDLE_TIMEOUT" if cancel_req == "timeout" else "CANCELLED"
            done_ev.set()
            return
        if etype in ("session.retry.scheduled", "session.status", "session.execution.retry"):
            status_obj = data.get("status") if isinstance(data.get("status"), dict) else data
            if etype != "session.status" or str(status_obj.get("type") or "") == "retry":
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
            perm_map = (state.get("ctx") or {}).get("permission_map") or state.get("permission_map") or {}
            decision = "reject" if perm_map.get(action_name) == "deny" else "once"
            if decision == "reject":
                state["denied"].append(f"policy:{action_name}")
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
                clean_th = redact_sensitive_text(th)[:6000]
                append_trace("agent_thought", {"text": clean_th})
                if callable(on_event):
                    try:
                        on_event(StreamEvent(kind="thinking", session_id=handle.logical_sid, text=clean_th))
                    except Exception:
                        pass
            return
        if etype == "session.tool.input.started":
            cid = str(data.get("id") or "")
            tname = str(data.get("name") or "")
            if cid:
                state["tool_names"][cid] = tname
                tracker.tool_started(cid)
            return
        if etype == "session.tool.called":
            cid = str(data.get("id") or "")
            if cid:
                tracker.tool_started(cid)
                if isinstance(data.get("input"), dict):
                    state["tool_inputs"][cid] = data["input"]
            return
        if etype in ("session.tool.success", "session.tool.failed"):
            cid = str(data.get("id") or "")
            tracker.tool_finished(cid)
            tname = str(state["tool_names"].get(cid) or data.get("name") or "tool")
            t_in = state["tool_inputs"].get(cid) or {}
            is_err = etype == "session.tool.failed"
            raw_content = data.get("error") if is_err else data.get("content")
            t_out = json.dumps(raw_content, ensure_ascii=False) if not isinstance(raw_content, str) else raw_content
            fact_rec.record_native_tool_completion(tool_name=tname, tool_input=t_in, is_error=is_err)
            rec = {
                "kind": "tool_call_update",
                "toolCallId": cid,
                "title": tname,
                "status": "error" if is_err else "completed",
                "rawInput": json.dumps(t_in, ensure_ascii=False)[:2400],
                "outputText": redact_sensitive_text(t_out)[:4500],
            }
            state["tool_events"].append(rec)
            append_trace("tool_call_update", rec)
            if callable(on_event):
                try:
                    on_event(
                        StreamEvent(
                            kind="tool_end",
                            session_id=handle.logical_sid,
                            tool_call_id=cid,
                            tool_name=tname,
                            tool_input=t_in,
                            tool_output=t_out,
                            status=rec["status"],
                        )
                    )
                except Exception:
                    pass
            return
        if etype == "session.usage.updated":
            tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else {}
            if tokens:
                u: UsageSnapshot = state["usage"]
                u.input_tokens = max(u.input_tokens, int(tokens.get("input") or 0))
                u.output_tokens = max(u.output_tokens, int(tokens.get("output") or 0))
                u.reasoning_tokens = max(u.reasoning_tokens, int(tokens.get("reasoning") or 0))
                cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
                u.cached_read_tokens = max(u.cached_read_tokens, int(cache.get("read") or 0))
                u.context_used_tokens = max(u.context_used_tokens, u.input_tokens + u.cached_read_tokens + u.output_tokens)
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
            if callable(should_stop_on_step) and not state["watermark_trigger"] and not tracker.has_in_flight_tools:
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

    def cancel(
        self,
        handle: SessionHandle,
        *,
        reason: str = "cancelled",
        wait_settled_sec: float = DEFAULT_CANCEL_SETTLE_SEC,
    ) -> None:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
            if ctx is not None:
                ctx["cancel_requested_reason"] = str(reason or "cancelled").strip() or "cancelled"
        if not ctx:
            return
        client: _OpenCodeHttpClient = ctx["srv"]["client"]
        try:
            client.request_json("POST", f"/api/session/{urllib.parse.quote(handle.native_session_id)}/interrupt", {}, timeout_sec=5.0)
        except Exception:
            pass
        self._wait_until_idle(client, handle.native_session_id, timeout_sec=wait_settled_sec)

    def set_readonly(self, handle: SessionHandle, readonly: bool, *, phase: str = "") -> None:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            return
        handle.readonly = bool(readonly)
        view: RoleViewSpec = ctx["view"]
        eff_zero = view.local_access == LocalAccessLevel.NONE
        eff_ro = True if eff_zero else bool(readonly)
        perms = _build_permission_rules(readonly=eff_ro, zero_local=eff_zero, allow_web=view.allow_web_search)
        ctx["permission_map"] = _build_config_permission_map(readonly=eff_ro, zero_local=eff_zero, allow_web=view.allow_web_search)
        client: _OpenCodeHttpClient = ctx["srv"]["client"]
        client.request_json("PATCH", f"/api/session/{urllib.parse.quote(handle.native_session_id)}", {"permissions": perms})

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
        """跨进程跨重启原生 `POST /api/session/{parent_id}/fork`（共享 opencode.db WAL，支持 S1/S2 二次独立 Fork）。"""
        eff_cwd = str(Path(os.path.realpath(new_cwd)))
        eff_ws = str(workspace_root or parent_ref.workspace_root or eff_cwd)
        c_root = Path(clean_root or (Path(eff_ws) / ".greatwall_runtime" / "oc_forks" / new_logical_sid))
        spec = SessionSpec(
            logical_sid=new_logical_sid,
            role="conference_participant" if readonly else (parent_ref.role or "explorer"),
            cwd=eff_cwd,
            workspace_root=eff_ws,
            mcp_url=new_mcp_url,
            model=parent_ref.model,
            system_prompt_md=extra_system_prompt,
            node_id=parent_ref.node_id,
            conference_id=conference_id,
            phase="CONFERENCE_FORK" if readonly else "NORMAL",
            readonly=bool(readonly),
            clean_root=str(c_root),
            trace_jsonl_path=trace_jsonl_path,
        )
        view = spec.effective_view()
        srv = self._spawn_dedicated_server(spec, view=view, clean_dir=c_root / "clean_opencode", mcp_url=new_mcp_url)
        client: _OpenCodeHttpClient = srv["client"]
        perms = _build_permission_rules(view=view)
        perm_map = _build_config_permission_map(view=view)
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
            role="conference_participant" if (conference_id or view.logical_role == "conference_participant") else view.canonical_role,
            node_id=spec.node_id,
            model=spec.model,
            clean_home_dir=str(c_root / "clean_opencode"),
            trace_jsonl_path=trace_jsonl_path,
            workspace_root=eff_ws,
            resumable=True,
            extra={
                "forked_from": parent_ref.native_session_id,
                "logical_role": view.logical_role,
                **({"conference_id": conference_id} if conference_id else {}),
            },
        )
        if self._store is not None:
            self._store.upsert(ref)
        handle = SessionHandle(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id=fork_sid,
            cwd=eff_cwd,
            role=view.canonical_role,
            model=spec.model,
            readonly=view.readonly,
            clean_home_dir=str(c_root / "clean_opencode"),
            trace_jsonl_path=trace_jsonl_path,
            view=view,
            ref=ref,
        )
        with self._lock:
            self._live[new_logical_sid] = {
                "srv": srv,
                "spec": spec,
                "view": view,
                "permission_map": perm_map,
                "handle": handle,
                "fact_rec": FactLogEdgeRecorder(workspace_root=eff_ws, role=view.canonical_role, session_id=new_logical_sid, node_id=spec.node_id),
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
