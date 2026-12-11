"""GreatWall v0.5 纯 Python ACP v2 + v1 双栈驱动（零第三方依赖 · 四家去污集成）。

关键实现亮点：
1. 握手自动识别 ACP v2 Preview 与 ACP v1，自动适配：
   - v2：非阻塞 `session/prompt` 返回 `messageId` + `state_update` (`running/idle/requires_action`) + `background` 追踪 + `session/fork` + `session/close` + `tool_call/cancel`；
   - v1：同步 `session/prompt` 返回 `stopReason` + `session/update` 增量文本流 + `session/cancel`；
2. 原始字节流 `IncrementalJsonLineBuffer` 增量解码，根治大包阻塞与 UTF-8 跨片劈裂；
3. 子进程早退与崩溃合成取消态（绝不永久阻塞死等）；
4. `SleepAwareDeadline` OS 合盖休眠顺延超时 + `win32_job_guard` / `terminate_process_tree` 零僵尸回收；
5. `session/request_permission` 回调内置四家私有工具秒拒守卫（如 Antigravity 的 `invoke_subagent`/`swarm`/`search_web`）；
6. 捕获 Antigravity 特有的文本末尾 `\\n⚠ agent executor error:` 假 `end_turn` 并诚实标记 `ok=False`。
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
from pathlib import Path
from typing import Any

from ..evaluators.win32_job_guard import win32_job_guard
from .driver import DriverCapabilities, SessionRequest, SessionRuntimeDriver, TurnOutcome
from .hardening import (
    IncrementalJsonLineBuffer,
    OrphanProcessLedger,
    SleepAwareDeadline,
    is_safe_readonly_shell_command,
    redact_sensitive_text,
    terminate_process_tree,
)
from .sanitizers import SanitizedLaunchSpec, build_sanitized_launch_spec, sync_refreshed_auth_back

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


def _extract_acp_tool_output(upd: dict[str, Any], *, max_chars: int = 4500) -> str:
    """从 ACP tool_call_update 提取完整工具正文（合并 content 数组与 rawOutput，修复仅存 metadata 丢 stdout 的问题）。"""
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
            # 若已有正文 content 且 rawOutput 只是空 metadata 壳则跳过；否则补充序列化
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


class AcpSessionDriver(SessionRuntimeDriver):
    """面向 Claude / Codex / Antigravity / OpenCode 的纯 Python ACP v2/v1 双栈驱动。"""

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
        self._send_lock = threading.Lock()
        self._events: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._stderr_tail: list[str] = []
        self._closed = False
        self._is_v2 = False
        self._agent_capabilities: dict[str, Any] = {}
        self._server_info: dict[str, Any] = {}
        self._session_map: dict[str, str] = {}  # logical_sid -> acp_sid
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
    def capabilities(self) -> DriverCapabilities:
        ac = self._agent_capabilities
        # 同时兼容 ACP v1 (agentCapabilities.sessionCapabilities/mcpCapabilities) 与 ACP v2 (capabilities.session/session.mcp)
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
        return DriverCapabilities(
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
            # 绝不传 DETACHED_PROCESS，确保受 Job Object 管辖零孤儿
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        self._proc = subprocess.Popen(self._spec.command, **popen_kwargs)
        # ACP 宿主（如 OpenCode/Bun 或 Node）需较大虚拟地址空间，此处仅启用 KILL_ON_JOB_CLOSE + 退出原子清树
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
                # 标准 ACP v2 握手使用 info/capabilities（同步兼容接受 clientInfo/clientCapabilities 的实现）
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
                # 若子进程已异常退出则直接抛真实错误，绝不对已死管道盲发 v1 覆盖 stderr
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
                    self._events.put(msg)
        except Exception as exc:
            self._stderr_tail.append(f"stdout_reader_error: {redact_sensitive_text(exc)}")
        finally:
            self._events.put(None)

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
        """动态切换指定会话的物理只读锁（权限回调拦截 + Codex OS 级 read-only/workspace-write 沙箱联动）。"""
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
        # 兼容 ACP v1 (params.toolCall) 与 ACP v2 (params.subject.toolCall + params.title)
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
        # 实机深水防坑（@agentclientprotocol/codex-acp@2.14+）：
        # Codex 对已挂载 MCP 工具（如 greatwall 的 submit_holiday_bet / submit_conference_statement）发起权限审批时，
        # 会携带 _meta.is_mcp_tool_approval=True 且将 toolCall.kind 标为 execute、title 标为 "Run MCP tool?"。
        # GreatWall 网关侧已对全部 MCP 工具实施严格的相位硬锁（非 HOLIDAY_52 调 submit_holiday_bet 物理返回 LOCKED），
        # 因此只读相位仅拦截宿主原生写/Shell 工具，绝不误杀 MCP 审批流！
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        is_opencode_mcp_exec = self._spec.harness == "opencode" and t_name_l == "execute" and isinstance(raw_in.get("code"), str)
        is_mcp_approval = bool(meta.get("is_mcp_tool_approval")) or top_title.lower() == "run mcp tool?" or t_name_l.startswith("greatwall:") or is_opencode_mcp_exec
        cmd_txt = str(raw_in.get("command") or tool_call.get("title") or top_title)
        if acp_sid in self._readonly_acp_sids and (not is_mcp_approval) and (t_name_l in _WRITE_OR_EXEC_TOOL_NAMES or t_kind in _WRITE_OR_EXEC_KINDS):
            # 允许非零文件角色在只读相位执行纯只读文件查询（Codex 无 read_file 必走 exec_command；同时避免 OpenCode 误敲 ls 触发 reject_once 整回合 cancelled）
            is_safe_read = (
                "read" not in self._spec.denied_permission_tools
                and (t_name_l in ("shell", "bash", "exec_command") or t_kind == "execute")
                and is_safe_readonly_shell_command(cmd_txt)
            )
            if not is_safe_read:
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
        """响应服务端反向发起的 JSON-RPC 请求（主要是 session/request_permission）。"""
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
                # 始终优先选 allow_once 而非 allow_always，保证后续动态切只读锁与危险命令拦截持续生效！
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
        # 当需要拒绝工具调用时，优先选择不中断整回合的非 cancel 选项（如 Codex 的 decline="No, continue without running it"），
        # 避免误选同为 reject_once 的 cancel 选项导致整个 Turn 被宿主直接中止。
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
        """返回逻辑会话对应的底层 ACP sessionId（供持久化会话索引与跨重启 Fork 使用）。"""
        return self._session_map.get(session_id, "")

    def _call_rpc(
        self,
        method: str,
        params: dict[str, Any],
        *,
        timeout_sec: float = 30.0,
        idle_timeout_sec: float | None = None,
        has_in_flight_work: Any = None,
        on_notification: Any = None,
        denied_log: list[str] | None = None,
        cancel_session_id: str | None = None,
    ) -> Any:
        self._next_id += 1
        req_id = self._next_id
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        hard_deadline = SleepAwareDeadline(timeout_sec)
        eff_idle = min(float(idle_timeout_sec), float(timeout_sec)) if idle_timeout_sec is not None else float(timeout_sec)
        idle_deadline = SleepAwareDeadline(eff_idle)
        cancel_sent = False
        while True:
            if idle_timeout_sec is not None and callable(has_in_flight_work) and has_in_flight_work():
                # 与 DSH transient_retry.js 对齐：工具在途执行期间重置静止看门狗，仅受宽松硬上限约束
                idle_deadline = SleepAwareDeadline(eff_idle)
            rem = min(hard_deadline.remaining_sec(), idle_deadline.remaining_sec())
            if rem <= 0:
                if cancel_session_id and not cancel_sent:
                    # ACP v1/v2 协议铁律：超时后必须先发 session/cancel 并等待旧 prompt 响应排空，
                    # 否则服务端仍维持 active prompt，后续一切新 prompt 都会死锁报错 "Session already has an active ACP prompt"！
                    cancel_sent = True
                    self.cancel_session(cancel_session_id)
                    hard_deadline = SleepAwareDeadline(15.0)
                    idle_deadline = SleepAwareDeadline(15.0)
                    continue
                raise TimeoutError(f"ACP RPC {method!r} 超时 (hard={timeout_sec}s, idle={eff_idle}s)")
            try:
                msg = self._events.get(timeout=min(rem, 0.5))
            except queue.Empty:
                if self._proc is not None and self._proc.poll() is not None:
                    raise RuntimeError(f"ACP 子进程早退 ({method!r}, rc={self._proc.returncode}): {' | '.join(self._stderr_tail[-5:])}")
                continue
            if msg is None:
                raise RuntimeError(f"ACP 流提前关闭 ({method!r}): {' | '.join(self._stderr_tail[-5:])}")
            # 收到任何底层协议事件（思考块/文本块/工具更新/权限回调）即重置流式静止看门狗，绝不误杀深度推理
            if not cancel_sent:
                idle_deadline = SleepAwareDeadline(eff_idle)
            # 区分双向请求（既有 id 又有 method）、通知（无 id 有 method）、响应（有 id 无 method）
            if "method" in msg:
                if "id" in msg and msg["id"] is not None:
                    self._handle_incoming_request(msg, denied_log=denied_log)
                elif on_notification is not None:
                    on_notification(msg)
                continue
            if msg.get("id") != req_id:
                continue
            if "error" in msg and msg["error"] is not None:
                raise RuntimeError(f"ACP 错误 ({method}): {redact_sensitive_text(msg['error'])}")
            res = msg.get("result")
            if cancel_sent:
                if isinstance(res, dict):
                    return {**res, "stopReason": "timeout_cancelled"}
                return {"stopReason": "timeout_cancelled"}
            return res

    def open_session(self, req: SessionRequest) -> str:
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
            # ACP v1/v2 标准顶层 systemPrompt（codex-acp -> developerInstructions；claude-agent-acp -> customInstructions）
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
        # 对支持 configOptions 的宿主（如 Codex）建连即落位初始沙箱模式与模型
        if self._spec.initial_mode_id:
            try:
                self.set_mode(req.session_id, self._spec.initial_mode_id)
            except Exception:
                pass
        if self._spec.initial_model_id:
            try:
                self.set_model(req.session_id, self._spec.initial_model_id)
            except Exception:
                pass
        return acp_sid

    def set_config_option(self, session_id: str, config_id: str, value: Any, *, opt_type: str = "id") -> None:
        """统一兼容 ACP v1 与 ACP v2 的 session/set_config_option（v2 须携带 type='id'|'boolean'）。"""
        acp_sid = self._session_map.get(session_id, session_id)
        if not acp_sid or not str(config_id or "").strip():
            return
        payload: dict[str, Any] = {"sessionId": acp_sid, "configId": str(config_id).strip(), "value": value}
        if self._is_v2:
            payload["type"] = "boolean" if isinstance(value, bool) else opt_type
        self._call_rpc("session/set_config_option", payload, timeout_sec=15.0)

    def set_model(self, session_id: str, model_id: str) -> None:
        """通过 ACP 原生 session/set_config_option 动态切换会话模型（支持同进程异构路由）。"""
        if str(model_id or "").strip():
            self.set_config_option(session_id, "model", str(model_id).strip(), opt_type="id")

    def set_mode(self, session_id: str, mode_id: str) -> None:
        """通过 ACP session/set_config_option 动态切换沙箱/审批模式（如 Codex read-only / workspace-write）。"""
        if str(mode_id or "").strip():
            self.set_config_option(session_id, "mode", str(mode_id).strip(), opt_type="id")

    def run_turn(
        self,
        session_id: str,
        prompt_text: str,
        *,
        timeout_sec: float = 1200.0,
        idle_timeout_sec: float = 240.0,
        on_usage_update: Any = None,
        trace_jsonl_path: str | Path | None = None,
    ) -> TurnOutcome:
        acp_sid = self._session_map.get(session_id, session_id)
        chunks: list[str] = []
        thought_chunks: list[str] = []
        thought_seg_buf: list[str] = []
        terminal_bufs: dict[str, list[str]] = {}
        in_flight_tools: set[str] = set()
        bg_tasks: list[dict[str, Any]] = []
        denied_log: list[str] = []
        tool_events: list[dict[str, Any]] = []
        usage_tokens = 0
        context_used_tokens = 0
        input_tokens = 0
        output_tokens = 0
        cached_read_tokens = 0
        context_window_size = 0
        v2_idle = threading.Event()
        v2_stop_reason = "end_turn"
        t_start = time.time()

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

        _append_trace("turn/start", {"prompt_chars": len(prompt_text), "prompt_preview": prompt_text[:2000]})

        def _on_notif(msg: dict[str, Any]) -> None:
            nonlocal usage_tokens, context_used_tokens, input_tokens, output_tokens, cached_read_tokens, context_window_size, v2_stop_reason
            method = str(msg.get("method") or "")
            p = msg.get("params") if isinstance(msg.get("params"), dict) else {}
            if method == "session/update":
                upd = p.get("update") if isinstance(p.get("update"), dict) else p
                kind = str(upd.get("sessionUpdate") or upd.get("type") or "")
                if kind in ("agent_message_chunk", "message_chunk"):
                    content = upd.get("content")
                    if isinstance(content, dict) and content.get("type") == "text":
                        chunks.append(str(content.get("text") or ""))
                    elif isinstance(content, str):
                        chunks.append(content)
                elif kind in ("agent_thought_chunk", "thought_chunk"):
                    content = upd.get("content")
                    if isinstance(content, dict) and content.get("type") == "text":
                        t_part = str(content.get("text") or "")
                        thought_chunks.append(t_part)
                        thought_seg_buf.append(t_part)
                    elif isinstance(content, str):
                        thought_chunks.append(content)
                        thought_seg_buf.append(content)
                elif kind in ("tool_call", "tool_call_update"):
                    _flush_thought_segment()
                    cid = str(upd.get("toolCallId") or upd.get("id") or "")
                    status_s = str(upd.get("status") or "")
                    if cid:
                        if status_s.lower() in ("completed", "error", "failed", "cancelled"):
                            in_flight_tools.discard(cid)
                        else:
                            in_flight_tools.add(cid)
                    out_text = _extract_acp_tool_output(upd)
                    if cid and cid in terminal_bufs and status_s.lower() in ("completed", "error", "failed", "cancelled"):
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
                elif kind in ("terminal_output_chunk", "terminal_update"):
                    tid = str(upd.get("terminalId") or upd.get("toolCallId") or "")
                    chunk_data = upd.get("data")
                    if tid and isinstance(chunk_data, str) and chunk_data:
                        # ACP v2 terminal_output_chunk.data 可为 base64 字节串或纯文本
                        decoded = chunk_data
                        if upd.get("encoding") == "base64" or (kind == "terminal_output_chunk" and len(chunk_data) % 4 == 0 and re.fullmatch(r"[A-Za-z0-9+/=]+", chunk_data)):
                            try:
                                raw_b = base64.b64decode(chunk_data, validate=True)
                                decoded = raw_b.decode("utf-8", errors="replace")
                            except Exception:
                                decoded = chunk_data
                        buf = terminal_bufs.setdefault(tid, [])
                        if sum(len(x) for x in buf) < 12000:
                            buf.append(decoded)
                    if tid and upd.get("exitStatus") is not None:
                        in_flight_tools.discard(tid)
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
                    used = int(upd.get("used") or 0)
                    sz = int(upd.get("size") or 0)
                    if used > 0:
                        context_used_tokens = used
                        usage_tokens = used
                    if sz > 0:
                        context_window_size = sz
                    _append_trace("usage_update", {"used": used, "size": sz})
                    if callable(on_usage_update) and used > 0:
                        try:
                            on_usage_update(used, sz)
                        except Exception:
                            pass
                elif kind == "state_update":
                    state = str(upd.get("state") or "")
                    if isinstance(upd.get("background"), list):
                        bg_tasks.clear()
                        bg_tasks.extend(x for x in upd["background"] if isinstance(x, dict))
                    if state == "idle":
                        v2_stop_reason = str(upd.get("stopReason") or "end_turn")
                        v2_idle.set()
                if isinstance(upd.get("usage"), dict):
                    u = upd["usage"]
                    tot = int(u.get("totalTokens") or u.get("inputTokens") or 0)
                    if context_used_tokens == 0 and tot > usage_tokens:
                        usage_tokens = tot
                    input_tokens = max(input_tokens, int(u.get("inputTokens") or 0))
                    output_tokens = max(output_tokens, int(u.get("outputTokens") or 0))
                    cached_read_tokens = max(cached_read_tokens, int(u.get("cachedReadTokens") or u.get("cacheReadTokens") or 0))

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
        ) -> TurnOutcome:
            return TurnOutcome(
                session_id=session_id,
                ok=ok,
                assistant_text=assistant_text,
                stop_reason=stop_reason,
                error_message=error_message,
                usage_tokens=usage_tokens,
                context_used_tokens=context_used_tokens,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_read_tokens=cached_read_tokens,
                context_window_size=context_window_size,
                background_tasks=bg_tasks,
                denied_tool_attempts=denied_log,
                tool_events=tool_events,
                protocol_version=protocol_version or ("v2" if self._is_v2 else "v1"),
            )

        try:
            eff_idle = min(float(idle_timeout_sec), float(timeout_sec))
            res = self._call_rpc(
                "session/prompt",
                prompt_params,
                timeout_sec=timeout_sec,
                idle_timeout_sec=eff_idle,
                has_in_flight_work=lambda: bool(in_flight_tools),
                on_notification=_on_notif,
                denied_log=denied_log,
                cancel_session_id=session_id,
            )
            if self._is_v2 and isinstance(res, dict) and res.get("messageId") and "stopReason" not in res:
                # ACP v2 非阻塞提交：与 DSH 一致的双层静止+硬上限看门狗，直到 state_update == idle
                hard_deadline = SleepAwareDeadline(timeout_sec)
                idle_deadline = SleepAwareDeadline(eff_idle)
                while not v2_idle.is_set():
                    if in_flight_tools:
                        idle_deadline = SleepAwareDeadline(eff_idle)
                    rem = min(hard_deadline.remaining_sec(), idle_deadline.remaining_sec())
                    if rem <= 0:
                        self.cancel_session(session_id)
                        return _build_outcome(
                            ok=False,
                            assistant_text="".join(chunks),
                            stop_reason="timeout_cancelled",
                            error_message=f"ACP v2 回合超时 (hard={timeout_sec}s, idle={eff_idle}s)",
                            protocol_version="v2",
                        )
                    try:
                        evt = self._events.get(timeout=min(rem, 0.5))
                    except queue.Empty:
                        if self._proc is not None and self._proc.poll() is not None:
                            return _build_outcome(
                                ok=False,
                                assistant_text="".join(chunks),
                                stop_reason="cancelled_process_crash",
                                error_message=f"ACP 子进程崩溃 (rc={self._proc.returncode})",
                                protocol_version="v2",
                            )
                        continue
                    if evt is None:
                        return _build_outcome(
                            ok=False,
                            assistant_text="".join(chunks),
                            stop_reason="cancelled_eof",
                            error_message="ACP 进程通道意外断开（合成取消态）",
                            protocol_version="v2",
                        )
                    idle_deadline = SleepAwareDeadline(eff_idle)
                    if "method" in evt:
                        if "id" in evt and evt["id"] is not None:
                            self._handle_incoming_request(evt, denied_log=denied_log)
                        else:
                            _on_notif(evt)
                stop_reason = v2_stop_reason
            else:
                stop_reason = str((res or {}).get("stopReason") or "end_turn") if isinstance(res, dict) else "end_turn"
                if isinstance(res, dict) and isinstance(res.get("usage"), dict):
                    u = res["usage"]
                    tot = int(u.get("totalTokens") or u.get("inputTokens") or 0)
                    if context_used_tokens == 0 and tot > usage_tokens:
                        usage_tokens = tot
                    input_tokens = max(input_tokens, int(u.get("inputTokens") or 0))
                    output_tokens = max(output_tokens, int(u.get("outputTokens") or 0))
                    cached_read_tokens = max(cached_read_tokens, int(u.get("cachedReadTokens") or u.get("cacheReadTokens") or 0))
        except Exception as exc:
            _flush_thought_segment()
            _append_trace("turn/end", {"ok": False, "stop_reason": "cancelled_error", "error": redact_sensitive_text(exc), "duration_ms": int((time.time() - t_start) * 1000)})
            return _build_outcome(
                ok=False,
                assistant_text="".join(chunks),
                stop_reason="cancelled_error",
                error_message=redact_sensitive_text(exc),
            )

        _flush_thought_segment()
        text = "".join(chunks)
        full_thought = redact_sensitive_text("".join(thought_chunks)).strip()
        _append_trace(
            "turn/end",
            {
                "ok": stop_reason in ("end_turn", "max_tokens", "stop_sequence") and _AGY_FAKE_END_TURN_MARKER not in text,
                "stop_reason": stop_reason,
                "usage_tokens": usage_tokens,
                "context_used_tokens": context_used_tokens,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cached_read_tokens": cached_read_tokens,
                "assistant_text": text[:16000],
                "thought_preview": full_thought[:4000],
                "denied_tool_attempts": list(denied_log),
                "duration_ms": int((time.time() - t_start) * 1000),
            },
        )
        # 捕获 Antigravity 特有的文本末尾假 end_turn 执行器错误
        if _AGY_FAKE_END_TURN_MARKER in text:
            return _build_outcome(
                ok=False,
                assistant_text=text,
                stop_reason="agy_executor_error",
                error_message="检测到 Antigravity 执行器异常尾标（假 end_turn）",
            )

        sync_refreshed_auth_back(self._spec.auth_sync_pairs)
        return _build_outcome(
            ok=stop_reason in ("end_turn", "max_tokens", "stop_sequence"),
            assistant_text=text,
            stop_reason=stop_reason,
        )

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
