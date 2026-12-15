"""GreatWall v0.5 Codex 全院单常驻原生 `codex app-server` 防腐驱动（零第三方依赖）。

本版核心根治：
1. 唯一真相源 `RoleViewSpec`：严格区分 `NONE`（硬拒一切 `commandExecution`/`fileChange`）、
   `READONLY`（OS 级 `sandboxPolicy={"type": "readOnly"}` + `approvalPolicy="untrusted"` + 硬拒 `fileChange`，允许在 OS 只读沙箱内读轨迹/馆藏）与 `WORKSPACE_RW`；
2. 补齐 `reasoning` 思考流落盘（#3）：监听 `item/reasoning/summaryTextDelta`、`item/reasoning/textDelta`
   与 `item/completed(type=="reasoning")`，写入 `trace.jsonl` 的 `agent_thought` 并广播 `StreamEvent(kind="thinking")`；
3. 兑现运行期 `set_readonly()`（#4）：同步更新 `handle.readonly` 与 `ctx["local_access"]`，下回合 `turn/start` 立即生效；
4. 全院唯一 420s 静止看门狗（`TurnLivenessTracker`），废除整轮短墙钟硬杀；
5. `cancel()` 发 `turn/interrupt` 后在 `wait_settled_sec` 内阻塞消费至 `turn/completed` 再返回。
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import time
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
from ...env_probe import _copy_or_symlink_auth_file, probe_harness_installation, sync_refreshed_auth_back
from ...hardening import (
    IncrementalJsonLineBuffer,
    SleepAwareDeadline,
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

_DANGEROUS_MASS_KILL_RE = re.compile(
    r"(?is)("
    r"get-process\b[^;\n]*\|\s*stop-process\b"
    r"|stop-process\b[^\n]*-name\b"
    r"|taskkill\b[^\n]*/im\b"
    r"|\b(killall|pkill)\b"
    r"|wmic\b[^\n]*process\b[^\n]*delete\b"
    r")"
)
# Codex app-server 原生 AST 命令分析器 `commandActions[].type` 纯只读白名单（零脆弱正则！）
_READONLY_COMMAND_ACTION_TYPES: frozenset[str] = frozenset({"read", "listFiles", "search"})
# 探索者停码纯思考相位：严禁一切本地 Shell 命令
_THINK_ONLY_PHASES: frozenset[str] = frozenset({"REFLECT_37", "HOLIDAY_BUFFER", "HOLIDAY_52", "HANDOFF_SEAL"})


def _is_codex_readonly_command_actions(params: dict[str, Any]) -> bool:
    """利用 Codex 原生 AST 解析字段 `commandActions` 判定命令是否严格纯只读。"""
    actions = params.get("commandActions")
    if not isinstance(actions, list) or not actions:
        return False
    for act in actions:
        if not isinstance(act, dict):
            return False
        if str(act.get("type") or "") not in _READONLY_COMMAND_ACTION_TYPES:
            return False
    return True


def _extract_reasoning_text_from_item(item: dict[str, Any]) -> str:
    """从 Codex `item/completed(type=="reasoning")` 提取可读推理摘要文本。"""
    parts: list[str] = []
    for key in ("summary", "content", "text"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
        elif isinstance(val, list):
            for elem in val:
                if isinstance(elem, str) and elem.strip():
                    parts.append(elem.strip())
                elif isinstance(elem, dict):
                    t = str(elem.get("text") or elem.get("summary_text") or elem.get("content") or "").strip()
                    if t:
                        parts.append(t)
    # 保序去重
    dedup = list(dict.fromkeys(parts))
    return "\n".join(dedup).strip()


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
            "# GreatWall v0.5 全院单共享纯净 Codex 配置（屏蔽私有 multi-agent/plugins/apps/plan，探索期 0 审批卡顿）",
            'approval_policy = "never"',
            'web_search = "disabled"',
            "",
            "[agents]",
            "enabled = false",
            "",
            "[features]",
            "multi_agent_v2 = false",
            "plugins = false",
            "apps = false",
            "hooks = false",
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
        if "method" not in msg and msg.get("id") is not None:
            with self._pending_lock:
                waiter = self._pending_rpc.pop(msg["id"], None)
            if waiter is not None:
                waiter.put(msg)
            return
        method = str(msg.get("method") or "")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if msg.get("id") is not None:
            self._handle_server_request(msg["id"], method, params)
            return
        if method == "account/rateLimits/updated":
            rl = params.get("rateLimits") if isinstance(params.get("rateLimits"), dict) else params
            if isinstance(rl, dict):
                self._rate_limits.update(rl)
            return
        tid = str(params.get("threadId") or (params.get("thread") or {}).get("id") or "")
        if tid:
            with self._pending_lock:
                tq = self._thread_queues.get(tid)
            if tq is not None:
                tq.put(msg)

    def _handle_server_request(self, req_id: Any, method: str, params: dict[str, Any]) -> None:
        """处理 codex app-server 反向审批请求，严格遵循 RoleViewSpec 三档 local_access。"""
        tid = str(params.get("threadId") or "")
        local_access = LocalAccessLevel.WORKSPACE_RW
        cur_phase = ""
        with self._lifecycle_lock:
            for ctx in self._live.values():
                if ctx["handle"].native_session_id == tid:
                    la = ctx.get("local_access")
                    if isinstance(la, LocalAccessLevel):
                        local_access = la
                    elif ctx["handle"].readonly:
                        local_access = LocalAccessLevel.READONLY
                    cur_phase = str(ctx.get("phase") or "").upper()
                    break

        if "fileChange" in method:
            decision = "accept" if local_access == LocalAccessLevel.WORKSPACE_RW else "decline"
            try:
                self._send({"jsonrpc": "2.0", "id": req_id, "result": {"decision": decision}})
            except Exception:
                pass
            return

        if "commandExecution" in method:
            cmd_text = str(params.get("command") or params.get("parsedCmd") or "")
            if local_access == LocalAccessLevel.NONE:
                # 零本地工具档（Stage 1 盲审 / library_chronicler / external_surveyor）100% 硬拒任何本地命令
                decision = "decline"
            elif cmd_text and _DANGEROUS_MASS_KILL_RE.search(cmd_text):
                decision = "decline"
            elif local_access == LocalAccessLevel.READONLY:
                # Windows 非提权下 readOnly sandboxPolicy 不会物理阻断经 accept 放行的 pwsh 写盘命令：
                # 1) 探索者停码纯思考相位 100% 硬拒 Shell；
                # 2) 只读查卷角色仅当 Codex 原生 AST commandActions 全部属于 read/listFiles/search 时放行，其余一律硬拒。
                if cur_phase in _THINK_ONLY_PHASES:
                    decision = "decline"
                else:
                    decision = "accept" if _is_codex_readonly_command_actions(params) else "decline"
            else:
                decision = "accept"
            try:
                self._send({"jsonrpc": "2.0", "id": req_id, "result": {"decision": decision}})
            except Exception:
                pass
            return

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

    @staticmethod
    def _approval_and_sandbox_for(local_access: LocalAccessLevel) -> tuple[str, str, dict[str, Any]]:
        """将 RoleViewSpec.local_access 映射为 `(approvalPolicy, sandbox_str, sandboxPolicy_dict)`。

        WORKSPACE_RW 探索/退修/红队阶段采用 approvalPolicy='never' + danger-full-access：
        在 Windows 非提权环境下，workspace-write 会因缺少提权沙箱而回退请求审批并被 never 原地秒拒；
        danger-full-access + never 与 Antigravity/Claude/OpenCode 的工作树自由探索语义完全同构（0 弹窗、0 拒写）。
        NONE / READONLY 保留 'untrusted' + 'read-only'，通过原生 AST commandActions 拦截写盘。
        """
        if local_access == LocalAccessLevel.NONE:
            return "untrusted", "read-only", {"type": "readOnly"}
        if local_access == LocalAccessLevel.READONLY:
            return "untrusted", "read-only", {"type": "readOnly"}
        return "never", "danger-full-access", {"type": "dangerFullAccess"}

    def open_session(self, spec: SessionSpec) -> SessionHandle:
        self._ensure_server_started()
        view: RoleViewSpec = spec.effective_view()
        eff_cwd = str(Path(os.path.realpath(spec.cwd)))
        approval_pol, sandbox_str, _ = self._approval_and_sandbox_for(view.local_access)
        full_sys = (spec.system_prompt_md or "").strip()
        if full_sys:
            full_sys += build_harness_mcp_namespace_hint("codex")
        cfg = self._build_thread_config(spec.mcp_url, spec.extra_mcp_servers, allow_web=view.allow_web_search)

        resumed = False
        if spec.resume_ref and spec.resume_ref.native_session_id and spec.resume_ref.resumable and not spec.resume_ref.broken:
            params: dict[str, Any] = {
                "threadId": spec.resume_ref.native_session_id,
                "cwd": eff_cwd,
                "approvalPolicy": approval_pol,
                "sandbox": sandbox_str,
                "config": cfg,
            }
            if spec.model:
                params["model"] = spec.model
            if full_sys:
                params["developerInstructions"] = full_sys
            try:
                res = self._rpc("thread/resume", params, timeout_sec=60.0)
            except RuntimeError as exc:
                if "archived" in str(exc).lower():
                    self._rpc("thread/unarchive", {"threadId": spec.resume_ref.native_session_id}, timeout_sec=15.0)
                    res = self._rpc("thread/resume", params, timeout_sec=60.0)
                else:
                    raise
            thread_obj = (res or {}).get("thread") if isinstance(res, dict) else {}
            tid = str((thread_obj or {}).get("id") or spec.resume_ref.native_session_id)
            resumed = True
        else:
            params = {
                "cwd": eff_cwd,
                "approvalPolicy": approval_pol,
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

        ref = PersistedSessionRef(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=tid,
            cwd=eff_cwd,
            role="conference_participant" if view.logical_role == "conference_participant" else view.canonical_role,
            node_id=spec.node_id,
            model=spec.model,
            clean_home_dir=str(self._shared_home),
            trace_jsonl_path=spec.trace_jsonl_path,
            workspace_root=spec.workspace_root,
            resumable=resumed,
            extra={
                "logical_role": view.logical_role,
                **({"conference_id": spec.conference_id} if spec.conference_id else {}),
                "reasoning_effort": spec.reasoning_effort
                or (spec.resume_ref.extra.get("reasoning_effort", "") if resumed and spec.resume_ref else ""),
            },
        )
        if self._store is not None:
            self._store.upsert(ref)

        handle = SessionHandle(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=tid,
            cwd=eff_cwd,
            role=view.canonical_role,
            model=spec.model,
            readonly=view.readonly,
            clean_home_dir=str(self._shared_home),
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
        with self._lifecycle_lock:
            self._live[spec.logical_sid] = {
                "handle": handle,
                "spec": spec,
                "local_access": view.local_access,
                "phase": str(view.phase or "NORMAL").upper(),
                "fact_rec": fact_rec,
                "active_turn_id": "",
            }
        return handle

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
        with self._lifecycle_lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            raise RuntimeError(f"Codex 会话未打开: {handle.logical_sid}")
        tid = handle.native_session_id
        with self._pending_lock:
            tq = self._thread_queues.setdefault(tid, queue.Queue())
        while True:
            try:
                tq.get_nowait()
            except queue.Empty:
                break

        local_acc = ctx.get("local_access")
        if not isinstance(local_acc, LocalAccessLevel):
            local_acc = LocalAccessLevel.READONLY if handle.readonly else LocalAccessLevel.WORKSPACE_RW
        elif handle.readonly and local_acc == LocalAccessLevel.WORKSPACE_RW:
            local_acc = LocalAccessLevel.READONLY

        approval_pol, _, sandbox_policy = self._approval_and_sandbox_for(local_acc)

        turn_params: dict[str, Any] = {
            "threadId": tid,
            "cwd": handle.cwd,
            "input": [{"type": "text", "text": prompt_text}],
            "sandboxPolicy": sandbox_policy,
            "approvalPolicy": approval_pol,
            "summary": "auto",
        }
        if handle.model:
            turn_params["model"] = handle.model
        effort = handle.ref.extra.get("reasoning_effort") if handle.ref else None
        if effort:
            turn_params["effort"] = effort
        t0 = time.time()

        eff_policy = liveness or TurnLivenessPolicy(
            idle_timeout_sec=float(idle_timeout_sec or DEFAULT_IDLE_TIMEOUT_SEC),
            soft_deadline_sec=float(timeout_sec) if timeout_sec is not None else None,
        )
        tracker = TurnLivenessTracker(eff_policy)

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

        _append_trace(
            "turn/start",
            {
                "model": handle.model,
                "effort": effort,
                "local_access": local_acc.value,
                "prompt_chars": len(prompt_text),
                "prompt_preview": prompt_text[:2000],
            },
        )

        try:
            start_res = self._rpc("turn/start", turn_params, timeout_sec=30.0)
            turn_obj = (start_res or {}).get("turn") if isinstance(start_res, dict) else {}
            active_turn_id = str((turn_obj or {}).get("id") or "")
            with self._lifecycle_lock:
                ctx["active_turn_id"] = active_turn_id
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
        completed_final_texts: list[str] = []
        completed_commentary_texts: list[str] = []
        reasoning_buf: list[str] = []
        tool_events: list[dict[str, Any]] = []
        usage = UsageSnapshot(source="exact")
        stop_reason = "end_turn"
        watermark_trigger = ""
        error_msg = ""
        error_code = ""
        retryable = False
        session_broken = False

        def _flush_reasoning_buf() -> bool:
            if not reasoning_buf:
                return False
            seg = redact_sensitive_text("".join(reasoning_buf)).strip()
            reasoning_buf.clear()
            if not seg:
                return False
            _append_trace("agent_thought", {"text": seg[:6000]})
            if callable(on_event):
                try:
                    on_event(StreamEvent(kind="thinking", session_id=handle.logical_sid, text=seg[:6000]))
                except Exception:
                    pass
            return True

        while True:
            stalled, stall_reason = tracker.check_stalled()
            if stalled:
                self.cancel(handle, reason="timeout", wait_settled_sec=eff_policy.cancel_settle_sec)
                stop_reason = "timeout"
                error_code = "IDLE_TIMEOUT" if stall_reason == "idle_timeout" else "SOFT_DEADLINE"
                error_msg = f"Codex 回合看门狗触发 ({stall_reason}, idle={eff_policy.idle_timeout_sec:.0f}s)"
                break
            if tracker.should_emit_progress_log():
                _append_trace(
                    "turn/progress",
                    {
                        "elapsed_sec": round(tracker.elapsed_sec(), 1),
                        "quiet_sec": round(tracker.idle_sec(), 1),
                        "in_flight": tracker.in_flight_count,
                    },
                )
            try:
                msg = tq.get(timeout=0.5)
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
            tracker.mark_activity()
            method = str(msg.get("method") or "")
            p = msg.get("params") if isinstance(msg.get("params"), dict) else {}

            if method == "turn/started":
                turn_i = p.get("turn") if isinstance(p.get("turn"), dict) else {}
                if turn_i.get("id"):
                    with self._lifecycle_lock:
                        ctx["active_turn_id"] = str(turn_i["id"])
            elif method in ("item/reasoning/summaryTextDelta", "item/reasoning/textDelta"):
                delta = str(p.get("delta") or p.get("text") or "")
                if delta:
                    reasoning_buf.append(delta)
            elif method == "item/reasoning/summaryPartAdded":
                if reasoning_buf and not reasoning_buf[-1].endswith("\n"):
                    reasoning_buf.append("\n")
            elif method == "item/agentMessage/delta":
                _flush_reasoning_buf()
                delta = str(p.get("delta") or "")
                if delta:
                    chunks.append(delta)
            elif method == "item/started":
                item = p.get("item") if isinstance(p.get("item"), dict) else {}
                iid = str(item.get("id") or "")
                itype = str(item.get("type") or "")
                if itype in ("commandExecution", "fileChange", "mcpToolCall"):
                    _flush_reasoning_buf()
                    tracker.tool_started(iid or itype)
            elif method == "item/completed":
                item = p.get("item") if isinstance(p.get("item"), dict) else {}
                iid = str(item.get("id") or "")
                itype = str(item.get("type") or "")
                if itype == "reasoning":
                    flushed = _flush_reasoning_buf()
                    if not flushed:
                        rtxt = _extract_reasoning_text_from_item(item)
                        if rtxt:
                            clean_r = redact_sensitive_text(rtxt)[:6000]
                            _append_trace("agent_thought", {"text": clean_r})
                            if callable(on_event):
                                try:
                                    on_event(StreamEvent(kind="thinking", session_id=handle.logical_sid, text=clean_r))
                                except Exception:
                                    pass
                elif itype == "agentMessage":
                    _flush_reasoning_buf()
                    txt = str(item.get("text") or "").strip()
                    msg_phase = str(item.get("phase") or "").strip().lower()
                    if txt:
                        if msg_phase == "commentary":
                            clean_c = redact_sensitive_text(txt)[:6000]
                            completed_commentary_texts.append(txt)
                            _append_trace("agent_thought", {"text": clean_c, "phase": "commentary"})
                            if callable(on_event):
                                try:
                                    on_event(StreamEvent(kind="thinking", session_id=handle.logical_sid, text=clean_c))
                                except Exception:
                                    pass
                        else:
                            completed_final_texts.append(txt)
                elif itype in ("commandExecution", "fileChange", "mcpToolCall"):
                    tracker.tool_finished(iid)
                    tname = str(item.get("tool") or item.get("command") or itype)
                    if itype == "mcpToolCall" and item.get("server"):
                        tname = f"mcp__{item['server']}__{item.get('tool') or ''}"
                    if itype == "fileChange":
                        raw_changes = item.get("changes") if isinstance(item.get("changes"), list) else []
                        file_paths: list[str] = []
                        diff_parts: list[str] = []
                        for ch in raw_changes:
                            if not isinstance(ch, dict):
                                continue
                            fp = str(ch.get("path") or ch.get("file") or "").strip()
                            ck = str(ch.get("kind") or ch.get("type") or "modify").strip()
                            if fp:
                                file_paths.append(fp)
                            diff_txt = str(ch.get("diff") or ch.get("patch") or ch.get("content") or "").strip()
                            header = f"[{ck}] {fp}" if fp else f"[{ck}]"
                            diff_parts.append(f"{header}\n{diff_txt[:1200]}" if diff_txt else header)
                        t_in = {"files": file_paths[:20], "count": len(raw_changes)}
                        if file_paths:
                            t_in["path"] = file_paths[0]
                        t_out = "\n\n".join(diff_parts) or str(item.get("aggregatedOutput") or item.get("result") or "")
                    else:
                        t_in = item.get("arguments") if isinstance(item.get("arguments"), dict) else {"command": str(item.get("command") or "")}
                        t_out = str(item.get("aggregatedOutput") or item.get("result") or "")
                    raw_status = str(item.get("status") or "").lower()
                    is_denied = raw_status in ("declined", "denied", "rejected")
                    is_err = is_denied or raw_status in ("failed", "error")
                    fact_rec.record_native_tool_completion(tool_name=tname, tool_input=t_in, is_error=is_err)
                    rec = {
                        "kind": "tool_call_update",
                        "toolCallId": iid,
                        "title": tname,
                        "status": "denied" if is_denied else ("error" if is_err else "completed"),
                        "rawInput": json.dumps(t_in, ensure_ascii=False)[:2400],
                        "outputText": t_out[:4500],
                    }
                    tool_events.append(rec)
                    _append_trace("tool_call_update", rec)
                    if callable(on_event):
                        try:
                            on_event(
                                StreamEvent(
                                    kind="tool_end",
                                    session_id=handle.logical_sid,
                                    tool_call_id=iid,
                                    tool_name=tname,
                                    tool_input=t_in,
                                    tool_output=t_out,
                                    status=rec["status"],
                                )
                            )
                        except Exception:
                            pass
            elif method == "thread/tokenUsage/updated":
                tu = p.get("tokenUsage") if isinstance(p.get("tokenUsage"), dict) else {}
                last_b = tu.get("last") if isinstance(tu.get("last"), dict) else {}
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
                if callable(should_stop_on_step) and not watermark_trigger and not tracker.has_in_flight_tools:
                    trig = should_stop_on_step(usage)
                    if trig:
                        watermark_trigger = str(trig)
                        stop_reason = "watermark_stop"
                        try:
                            self._rpc("turn/interrupt", {"threadId": tid, "turnId": ctx.get("active_turn_id") or ""}, timeout_sec=5.0)
                        except Exception:
                            pass
            elif method == "error":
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
                _flush_reasoning_buf()
                tracker.clear_in_flight_tools()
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

        _flush_reasoning_buf()
        with self._lifecycle_lock:
            ctx["active_turn_id"] = ""
        if session_broken and self._store is not None:
            self._store.mark_broken(handle.logical_sid, reason=error_code)
        sync_refreshed_auth_back(self._auth_sync_pairs)

        final_text = (
            ("\n".join(completed_final_texts).strip())
            or ("".join(chunks).strip())
            or ("\n".join(completed_commentary_texts).strip())
        )
        ok = stop_reason in ("end_turn", "watermark_stop")
        _append_trace(
            "turn/end",
            {
                "ok": ok,
                "stop_reason": stop_reason,
                "error_code": error_code,
                "context_used_tokens": usage.context_used_tokens,
                "assistant_text": final_text[:16000],
            },
        )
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

    def cancel(
        self,
        handle: SessionHandle,
        *,
        reason: str = "cancelled",
        wait_settled_sec: float = DEFAULT_CANCEL_SETTLE_SEC,
    ) -> None:
        """发送 `turn/interrupt` 并在 `wait_settled_sec` 内消费队列等待 `turn/completed` 后再清空 `active_turn_id`。"""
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
        with self._pending_lock:
            tq = self._thread_queues.get(handle.native_session_id)
        if tq is not None and wait_settled_sec > 0:
            deadline = time.monotonic() + float(wait_settled_sec)
            while time.monotonic() < deadline:
                rem = max(0.05, deadline - time.monotonic())
                try:
                    ev = tq.get(timeout=min(rem, 0.25))
                except queue.Empty:
                    continue
                if ev is None or str(ev.get("method") or "") == "turn/completed":
                    break
        with self._lifecycle_lock:
            if handle.logical_sid in self._live:
                self._live[handle.logical_sid]["active_turn_id"] = ""

    def set_readonly(self, handle: SessionHandle, readonly: bool, *, phase: str = "") -> None:
        handle.readonly = bool(readonly)
        with self._lifecycle_lock:
            ctx = self._live.get(handle.logical_sid)
            if ctx is not None:
                if ctx.get("local_access") != LocalAccessLevel.NONE:
                    ctx["local_access"] = LocalAccessLevel.READONLY if readonly else LocalAccessLevel.WORKSPACE_RW
                if phase:
                    ctx["phase"] = str(phase).strip().upper()
                elif not readonly:
                    ctx["phase"] = "NORMAL"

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
        """跨重启原生 `thread/fork`（遇 `is archived` 自动先 `thread/unarchive` 再重调）。"""
        self._ensure_server_started()
        eff_cwd = str(Path(os.path.realpath(new_cwd)))
        eff_ws = str(workspace_root or parent_ref.workspace_root or eff_cwd)
        local_acc = LocalAccessLevel.READONLY if readonly else LocalAccessLevel.WORKSPACE_RW
        approval_pol, sandbox_str, _ = self._approval_and_sandbox_for(local_acc)
        cfg = self._build_thread_config(new_mcp_url, allow_web=False)
        fork_params: dict[str, Any] = {
            "threadId": parent_ref.native_session_id,
            "cwd": eff_cwd,
            "approvalPolicy": approval_pol,
            "sandbox": sandbox_str,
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

        logical_role = "conference_participant" if (conference_id or readonly) else (parent_ref.role or "explorer")
        ref = PersistedSessionRef(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id=new_tid,
            cwd=eff_cwd,
            role=logical_role,
            node_id=parent_ref.node_id,
            model=parent_ref.model,
            clean_home_dir=str(self._shared_home),
            trace_jsonl_path=trace_jsonl_path,
            workspace_root=eff_ws,
            resumable=True,
            extra={
                "forked_from": parent_ref.native_session_id,
                "logical_role": logical_role,
                **({"conference_id": conference_id} if conference_id else {}),
                "reasoning_effort": parent_ref.extra.get("reasoning_effort", ""),
            },
        )
        if self._store is not None:
            self._store.upsert(ref)
        handle = SessionHandle(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id=new_tid,
            cwd=eff_cwd,
            role=parent_ref.role or "explorer",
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
                "local_access": local_acc,
                "phase": "CONFERENCE_FORK" if readonly else "NORMAL",
                "fact_rec": FactLogEdgeRecorder(workspace_root=eff_ws, role=handle.role, session_id=new_logical_sid, node_id=ref.node_id),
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
