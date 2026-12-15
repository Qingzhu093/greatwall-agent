"""GreatWall Agent v0.5 双模 Per-Session 动态 MCP 网关（零外部依赖 · Streamable HTTP + 轻量 stdio 代理桥）。

核心职责：
1. 标准 MCP 身份鉴权（无需 DSH 私有 params._meta）：
   每个子会话分配独立端点 `/mcp/s/<session_id>?tok=<hmac_token>`（亦支持 Bearer / X-GreatWall-Token 头），
   服务端直接按已签发会话上下文注入 `workspace_root / caller_role / session_id / node_id / review_id / conference_id`；
2. 管理面与 LLM 工具面物理隔离：
   本网关仅暴露当前角色被授权的 LLM `tools/*`（与可选 Phase 0 外部科学 MCP 工具），
   对一切 `control_plane/*` 内部原语一律返回 JSON-RPC -32601 拒绝；
3. 动态工具面与 `notifications/tools/list_changed`：
   - 62% 夜科学前隐藏 `submit_holiday_bet`，切入 `HOLIDAY_52` 时热挂载并广播 `notifications/tools/list_changed`；
   - 只读相位（`REFLECT_37` / `HOLIDAY_BUFFER` / `HANDOFF_SEAL`）自动屏蔽并硬拦截所有 `READONLY_BLOCKED_MCP_TOOLS`；
   - 双场海报会只读分叉（`CONFERENCE_FORK`）仅暴露 `read_conference_posts` 与 `submit_conference_statement`；
4. 轻量 stdio 透明代理桥：
   `python -m core_python.mcp_server.session_mcp_gateway --bridge-url <url>`，
   面向仅支持 stdio MCP Server 的外部 Harness 自动降级零改动接入。
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import queue
import secrets
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .control_plane.phase0_ecosystem import FORBIDDEN_ECOSYSTEM_ROLES, get_role_ecosystem_grants
from .control_plane_dispatch import dispatch_control_call
from .greatwall_core_mcp import (
    PROTOCOL_VERSION,
    SERVER_INFO,
    TOOL_DEFINITIONS,
    _sanitize_lossless_json,
    dispatch_tool_call,
)
from .tool_registry import ALLOWED_TOOLS_BY_ROLE, READONLY_BLOCKED_MCP_TOOLS

_TOOL_DEF_BY_NAME: dict[str, dict[str, Any]] = {d["name"]: d for d in TOOL_DEFINITIONS}
# M-04 修正：严格与 dsh_plugin/lib/prompts.js 对齐，海报会只读席位暴露全部 5 个协作与调阅工具
_CONFERENCE_FORK_TOOLS: tuple[str, ...] = (
    "pull_lineage",
    "get_library_overview",
    "get_library_entry",
    "read_conference_posts",
    "submit_conference_statement",
)
_HOLIDAY_TOOL = "submit_holiday_bet"
_MAX_HTTP_BODY_BYTES = 8 * 1024 * 1024
_KEEPALIVE_SOCKET_TIMEOUT_SEC = 60.0


@dataclass
class SessionMcpBinding:
    session_id: str
    token: str
    workspace_root: str
    role: str
    node_id: str = ""
    review_id: str = ""
    conference_id: str = ""
    session_epoch_id: int = 1
    phase: str = "NORMAL"  # NORMAL | REFLECT_37 | REFLECT_37_ASK | HOLIDAY_BUFFER | HOLIDAY_52 | HANDOFF_SEAL | CONFERENCE_FORK | PORTFOLIO_COUNCIL
    readonly: bool = False
    block_mcp_writes: bool | None = None  # None 时按兼容相位自动推导（仅探索者停码反思/夜科学缓冲/遗嘱期封 MCP 写）
    holiday_bet_mounted: bool = False
    static_holiday_declaration: bool = False
    allowed_tools_override: list[str] | None = None
    declared_only_tools: set[str] = field(default_factory=set)
    include_phase0_external_tools: bool = True
    tools_revision: int = 1
    notification_queues: list[queue.Queue[dict[str, Any]]] = field(default_factory=list)
    # 真实工具调用信号台账：供编排器零幻觉验收（含精简回执 data 供 37% diagnosis_summary_md 等零查库复用）
    turn_signals: list[dict[str, Any]] = field(default_factory=list)


class SessionMcpGateway:
    """本地 127.0.0.1 双模 Per-Session 动态 MCP 网关。"""

    def __init__(self, *, host: str = "127.0.0.1", port: int = 0) -> None:
        self._host = host
        self._port = port
        self._secret = secrets.token_bytes(32)
        self._lock = threading.RLock()
        self._sessions: dict[str, SessionMcpBinding] = {}
        self._ext_schema_cache: dict[str, dict[str, dict[str, Any]]] = {}
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        if self._server is None:
            return self._port
        return int(self._server.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://{self._host}:{self.port}"

    def start(self) -> str:
        if self._server is not None:
            return self.base_url
        gw = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self) -> None:
                super().setup()
                # M-05：给 Keep-Alive 连接设 60s 读超时，防止异常断线连接永久占住工作线程泄漏
                try:
                    self.connection.settimeout(_KEEPALIVE_SOCKET_TIMEOUT_SEC)
                except OSError:
                    pass

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _read_request_body(self) -> tuple[bytes | None, str]:
                """同时支持 Content-Length 与 Transfer-Encoding: chunked 的安全请求体读取（M-05）。"""
                te = str(self.headers.get("Transfer-Encoding") or "").lower()
                if "chunked" in te:
                    chunks: list[bytes] = []
                    total = 0
                    while True:
                        size_line = self.rfile.readline(1024)
                        if not size_line:
                            return None, "Unexpected EOF in chunked body"
                        size_token = size_line.split(b";", 1)[0].strip()
                        try:
                            chunk_len = int(size_token, 16)
                        except ValueError:
                            return None, "Invalid chunk size"
                        if chunk_len < 0:
                            return None, "Negative chunk size"
                        if chunk_len == 0:
                            # 读完 trailer 直到空行
                            while True:
                                trailer = self.rfile.readline(4096)
                                if not trailer or trailer in (b"\r\n", b"\n"):
                                    break
                            return b"".join(chunks), ""
                        if total + chunk_len > _MAX_HTTP_BODY_BYTES:
                            return None, "Chunked body exceeds 8 MiB limit"
                        data = self.rfile.read(chunk_len)
                        if len(data) != chunk_len:
                            return None, "Truncated chunk data"
                        chunks.append(data)
                        total += chunk_len
                        crlf = self.rfile.read(2)
                        if crlf not in (b"\r\n", b"\n"):
                            # 兼容单 \n 行尾
                            if not crlf.startswith(b"\n"):
                                return None, "Malformed chunk terminator"
                raw_len = str(self.headers.get("Content-Length") or "").strip()
                try:
                    length = int(raw_len or "0")
                except ValueError:
                    return None, "Invalid Content-Length"
                if length <= 0 or length > _MAX_HTTP_BODY_BYTES:
                    return None, "Invalid Content-Length"
                data = self.rfile.read(length)
                if len(data) != length:
                    return None, "Incomplete request body"
                return data, ""

            def _resolve_session(self) -> tuple[SessionMcpBinding | None, str]:
                parsed = urllib.parse.urlsplit(self.path)
                parts = [p for p in parsed.path.split("/") if p]
                if len(parts) != 3 or parts[0] != "mcp" or parts[1] != "s":
                    return None, "invalid_path"
                sid = urllib.parse.unquote(parts[2])
                qs = urllib.parse.parse_qs(parsed.query)
                tok = (qs.get("tok") or [""])[0]
                if not tok:
                    auth = str(self.headers.get("Authorization") or "")
                    if auth.lower().startswith("bearer "):
                        tok = auth[7:].strip()
                if not tok:
                    tok = str(self.headers.get("X-GreatWall-Token") or "").strip()
                binding = gw.authenticate(sid, tok)
                if binding is None:
                    return None, "unauthorized"
                return binding, ""

            def _send_json(self, status: int, payload: dict[str, Any], extra_headers: dict[str, str] | None = None) -> None:
                body = json.dumps(_sanitize_lossless_json(payload), ensure_ascii=False, allow_nan=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for hk, hv in (extra_headers or {}).items():
                    self.send_header(hk, hv)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                binding, err = self._resolve_session()
                if binding is None:
                    self._send_json(401 if err == "unauthorized" else 404, {"ok": False, "error": err})
                    return
                # 支持标准 MCP SSE 通知订阅（接收 notifications/tools/list_changed）
                try:
                    self.connection.settimeout(None)
                except OSError:
                    pass
                q: queue.Queue[dict[str, Any]] = queue.Queue()
                with gw._lock:
                    binding.notification_queues.append(q)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    self.wfile.write(b": connected\n\n")
                    self.wfile.flush()
                    # 持续保活订阅，直到客户端断开或会话被注销，确保随时即时收到 notifications/tools/list_changed
                    idle_ticks = 0
                    while gw._server is not None and binding.session_id in gw._sessions:
                        try:
                            evt = q.get(timeout=1.5)
                            if evt is None:
                                break
                            line = f"event: message\ndata: {json.dumps(evt, ensure_ascii=False)}\n\n".encode("utf-8")
                            self.wfile.write(line)
                            self.wfile.flush()
                            idle_ticks = 0
                        except queue.Empty:
                            idle_ticks += 1
                            if idle_ticks >= 10:
                                self.wfile.write(b": keepalive\n\n")
                                self.wfile.flush()
                                idle_ticks = 0
                except OSError:
                    pass
                finally:
                    with gw._lock:
                        if q in binding.notification_queues:
                            binding.notification_queues.remove(q)

            def do_POST(self) -> None:
                binding, err = self._resolve_session()
                if binding is None:
                    # Windows TCP/IP 防 RST：返回 401/404 前先排空小体积 POST body，避免客户端收到 WinError 10053
                    try:
                        raw_len = int(self.headers.get("Content-Length") or "0")
                        if 0 < raw_len <= 65536:
                            self.rfile.read(raw_len)
                    except Exception:
                        pass
                    self.close_connection = True
                    self._send_json(401 if err == "unauthorized" else 404, {"ok": False, "error": err})
                    return
                raw, body_err = self._read_request_body()
                if raw is None:
                    self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": body_err}})
                    return
                try:
                    msg = json.loads(raw.decode("utf-8"))
                except Exception as exc:
                    self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}})
                    return
                if not isinstance(msg, dict):
                    self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}})
                    return
                resp = gw.handle_session_rpc(binding, msg)
                if resp is None:
                    self.send_response(202)
                    self.send_header("Mcp-Session-Id", binding.session_id)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._send_json(200, resp, extra_headers={"Mcp-Session-Id": binding.session_id})

        class _QuietThreadingHTTPServer(ThreadingHTTPServer):
            def handle_error(self, request: Any, client_address: Any) -> None:
                exc_type = sys.exc_info()[0]
                if exc_type is not None and issubclass(exc_type, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)):
                    return
                super().handle_error(request, client_address)

        self._server = _QuietThreadingHTTPServer((self._host, self._port), _Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        with self._lock:
            for b in self._sessions.values():
                for q in list(b.notification_queues):
                    try:
                        q.put_nowait(None)  # type: ignore[arg-type]
                    except Exception:
                        pass
            self._sessions.clear()
        srv = self._server
        self._server = None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass

    def _mint_token(self, session_id: str) -> str:
        # 根治 #46：单 Daemon 进程内基于 256-bit 进程随机密钥确定性 HMAC 派生令牌：
        # 既保证 127.0.0.1 外密码学不可伪造且会话注销即失效（404），也确保伴随跨阶段（PRE_SPAWN -> 37% -> 85%）
        # 注销重登后维持一致令牌，彻底消灭常驻 Codex app-server 复用线程缓存 MCP 连接报 HTTP 401！
        sig = hmac.new(self._secret, f"gw-mcp-v1:{session_id}".encode("utf-8"), hashlib.sha256).hexdigest()[:36]
        return f"gw1.{sig}"

    def register_session(
        self,
        *,
        session_id: str,
        workspace_root: str,
        role: str,
        node_id: str = "",
        review_id: str = "",
        conference_id: str = "",
        session_epoch_id: int = 1,
        phase: str = "NORMAL",
        readonly: bool = False,
        block_mcp_writes: bool | None = None,
        static_holiday_declaration: bool = False,
        allowed_tools_override: list[str] | None = None,
        declared_only_tools: list[str] | tuple[str, ...] | set[str] | None = None,
        include_phase0_external_tools: bool = True,
    ) -> dict[str, Any]:
        sid = str(session_id or "").strip()
        if not sid:
            raise ValueError("session_id 不能为空")
        tok = self._mint_token(sid)
        phase_u = str(phase or "NORMAL").strip().upper()
        eff_ro = bool(readonly or phase_u in ("REFLECT_37", "HOLIDAY_BUFFER", "HANDOFF_SEAL"))
        binding = SessionMcpBinding(
            session_id=sid,
            token=tok,
            workspace_root=str(workspace_root or ""),
            role=str(role or "").strip(),
            node_id=str(node_id or "").strip(),
            review_id=str(review_id or "").strip(),
            conference_id=str(conference_id or "").strip(),
            session_epoch_id=int(session_epoch_id or 1),
            phase=phase_u,
            readonly=eff_ro,
            block_mcp_writes=block_mcp_writes,
            holiday_bet_mounted=(phase_u == "HOLIDAY_52"),
            static_holiday_declaration=bool(static_holiday_declaration),
            allowed_tools_override=list(allowed_tools_override) if allowed_tools_override is not None else None,
            declared_only_tools=set(declared_only_tools or ()),
            include_phase0_external_tools=bool(include_phase0_external_tools),
        )
        with self._lock:
            self._sessions[sid] = binding
        url = f"{self.base_url}/mcp/s/{urllib.parse.quote(sid, safe='')}?tok={tok}"
        return {"session_id": sid, "token": tok, "url": url, "stdio_bridge_argv": [sys.executable, "-m", "core_python.mcp_server.session_mcp_gateway", "--bridge-url", url]}

    def register_session_from_view(
        self,
        *,
        session_id: str,
        workspace_root: str,
        view: Any,
        node_id: str = "",
        review_id: str = "",
        conference_id: str = "",
        session_epoch_id: int = 1,
    ) -> dict[str, Any]:
        """直接消费唯一真相源 `RoleViewSpec` 注册 Per-Session MCP 端点（零重复手写布尔开关）。"""
        return self.register_session(
            session_id=session_id,
            workspace_root=workspace_root,
            role=str(view.canonical_role),
            node_id=node_id,
            review_id=review_id,
            conference_id=conference_id,
            session_epoch_id=session_epoch_id,
            phase=str(view.phase or "NORMAL"),
            readonly=bool(view.readonly),
            block_mcp_writes=bool(view.block_mcp_writes),
            static_holiday_declaration=bool(view.static_holiday_declaration),
            allowed_tools_override=list(view.mcp_tools),
            declared_only_tools=list(view.declared_only_mcp_tools),
            include_phase0_external_tools=bool(view.include_phase0_external_tools),
        )

    def drain_turn_signals(self, session_id: str) -> list[dict[str, Any]]:
        """取出并清空该会话自上次排空以来的全部真实 MCP 工具调用信号（供编排器零幻觉验收）。"""
        with self._lock:
            b = self._sessions.get(str(session_id or ""))
            if b is None:
                return []
            out = list(b.turn_signals)
            b.turn_signals.clear()
            return out

    def peek_turn_signals(self, session_id: str) -> list[dict[str, Any]]:
        """只读查看当前会话已记录的 MCP 工具调用信号。"""
        with self._lock:
            b = self._sessions.get(str(session_id or ""))
            return list(b.turn_signals) if b is not None else []

    def unregister_session(self, session_id: str) -> None:
        with self._lock:
            b = self._sessions.pop(str(session_id or ""), None)
            if b is not None:
                for q in list(b.notification_queues):
                    try:
                        q.put_nowait(None)  # type: ignore[arg-type]
                    except Exception:
                        pass

    def authenticate(self, session_id: str, token: str) -> SessionMcpBinding | None:
        with self._lock:
            binding = self._sessions.get(session_id)
            if binding is None or not token:
                return None
            if not hmac.compare_digest(binding.token, token):
                return None
            return binding

    def set_session_phase(
        self,
        session_id: str,
        *,
        phase: str | None = None,
        readonly: bool | None = None,
        mount_holiday_bet: bool | None = None,
    ) -> dict[str, Any]:
        """动态切换会话相位与工具集合，并广播标准 MCP `notifications/tools/list_changed`。"""
        with self._lock:
            binding = self._sessions.get(session_id)
            if binding is None:
                raise KeyError(f"未注册的 MCP 会话: {session_id!r}")
            if phase is not None:
                binding.phase = str(phase).strip().upper()
            if readonly is not None:
                binding.readonly = bool(readonly)
            elif phase is not None:
                binding.readonly = binding.phase in ("REFLECT_37", "HOLIDAY_BUFFER", "HANDOFF_SEAL")
            if binding.role == "explorer":
                if phase is not None:
                    binding.block_mcp_writes = binding.phase in ("REFLECT_37", "HOLIDAY_BUFFER", "HOLIDAY_52", "HANDOFF_SEAL") or bool(binding.readonly)
                elif readonly is not None and binding.phase != "CONFERENCE_FORK":
                    binding.block_mcp_writes = bool(readonly)
            if binding.role == "lineage_companion" and phase is not None:
                if binding.phase == "REFLECT_37_ASK":
                    binding.declared_only_tools.add("record_reflection_and_unlock_pull")
                else:
                    binding.declared_only_tools.discard("record_reflection_and_unlock_pull")
            if mount_holiday_bet is not None:
                binding.holiday_bet_mounted = bool(mount_holiday_bet)
            elif phase is not None:
                binding.holiday_bet_mounted = (binding.phase == "HOLIDAY_52")
            if binding.role == "explorer":
                if binding.holiday_bet_mounted and binding.phase == "HOLIDAY_52":
                    binding.declared_only_tools.discard(_HOLIDAY_TOOL)
                elif binding.static_holiday_declaration:
                    binding.declared_only_tools.add(_HOLIDAY_TOOL)
            binding.tools_revision += 1
            notif = {"jsonrpc": "2.0", "method": "notifications/tools/list_changed", "params": {"revision": binding.tools_revision}}
            for q in list(binding.notification_queues):
                try:
                    q.put_nowait(notif)
                except Exception:
                    pass
            return {
                "session_id": binding.session_id,
                "phase": binding.phase,
                "readonly": binding.readonly,
                "holiday_bet_mounted": binding.holiday_bet_mounted,
                "tools_revision": binding.tools_revision,
            }

    @staticmethod
    def _adapt_tool_schema_for_binding(tool_def: dict[str, Any], binding: SessionMcpBinding) -> dict[str, Any]:
        """按会话已绑定上下文从 inputSchema.required 中剔除自动注入字段，与 tools/call 自动补全及 DSH capability_mount.js 对齐。"""
        schema = tool_def.get("inputSchema")
        if not isinstance(schema, dict):
            return tool_def
        req = schema.get("required")
        if not isinstance(req, list) or not req:
            return tool_def
        auto_keys: set[str] = set()
        if binding.node_id:
            auto_keys.add("node_id")
        if binding.review_id:
            auto_keys.add("review_id")
        if binding.conference_id:
            auto_keys.add("conference_id")
        if not auto_keys or not any(k in auto_keys for k in req):
            return tool_def
        new_schema = dict(schema)
        new_schema["required"] = [k for k in req if k not in auto_keys]
        adapted = dict(tool_def)
        adapted["inputSchema"] = new_schema
        return adapted

    def _compute_visible_tools(self, binding: SessionMcpBinding) -> tuple[list[dict[str, Any]], set[str], set[str]]:
        if binding.allowed_tools_override is not None:
            core_names = list(binding.allowed_tools_override)
        elif binding.phase == "CONFERENCE_FORK":
            core_names = list(_CONFERENCE_FORK_TOOLS)
        else:
            core_names = sorted(ALLOWED_TOOLS_BY_ROLE.get(binding.role, frozenset()))

        declared_core: list[str] = []
        callable_core: list[str] = []
        # 区分「本地工作区只读」与「停码思考态阻断 MCP 写库」：
        # 仅当 block_mcp_writes 显式为 True，或旧调用方未传 block_mcp_writes 且 readonly=True 时拦截写库 MCP
        eff_block_mcp_writes = (
            bool(binding.block_mcp_writes)
            if binding.block_mcp_writes is not None
            else bool(binding.readonly)
        )
        for tname in core_names:
            if tname not in _TOOL_DEF_BY_NAME:
                continue
            if binding.role == "lineage_companion" and binding.phase == "REFLECT_37_ASK" and tname == "record_reflection_and_unlock_pull":
                # 37% Round 1 物理禁调解锁工具（保留 Schema 声明守护伴随 KV Cache），杜绝未问探索者即自问自答解锁
                declared_core.append(tname)
                continue
            if binding.role == "explorer" and tname == _HOLIDAY_TOOL:
                if not binding.holiday_bet_mounted or binding.phase != "HOLIDAY_52":
                    # 对静态 MCP 宿主保持 tools/list 声明以守护 KV Cache，但从 callable_core 剔除，服务端物理 LOCKED 拦截
                    if binding.static_holiday_declaration and binding.phase != "CONFERENCE_FORK":
                        declared_core.append(tname)
                    continue
            if tname in binding.declared_only_tools:
                declared_core.append(tname)
                continue
            if eff_block_mcp_writes and tname in READONLY_BLOCKED_MCP_TOOLS:
                if not (
                    (binding.phase == "HOLIDAY_52" and tname == _HOLIDAY_TOOL)
                    or (binding.phase == "CONFERENCE_FORK" and tname in _CONFERENCE_FORK_TOOLS)
                ):
                    # 静态工具表模式（#68）：只读相位保持 Schema 声明守护 KV Cache 且防客户端缓存抹除 run_isolated_eval，
                    # 仅从 callable_core 剔除，由服务端物理返回 LOCKED 拦截调用！
                    if binding.static_holiday_declaration and binding.phase != "CONFERENCE_FORK":
                        declared_core.append(tname)
                    continue
            declared_core.append(tname)
            callable_core.append(tname)

        defs: list[dict[str, Any]] = [self._adapt_tool_schema_for_binding(_TOOL_DEF_BY_NAME[n], binding) for n in declared_core]
        ext_allowed: set[str] = set()
        if binding.include_phase0_external_tools and binding.phase != "CONFERENCE_FORK" and binding.role not in FORBIDDEN_ECOSYSTEM_ROLES:
            grants = get_role_ecosystem_grants(binding.workspace_root, binding.role)
            if not grants["blocked"]:
                write_set = set(grants["write_mcp_tools"])
                srv_by_tool: dict[str, dict[str, Any]] = {}
                for srv in grants["mcp_servers"]:
                    for tn in [*srv.get("readonly_tools", []), *srv.get("write_tools", [])]:
                        srv_by_tool.setdefault(tn, srv)
                for tname in grants["allowed_mcp_tools"]:
                    if binding.readonly and tname in write_set:
                        continue
                    ext_allowed.add(tname)
                    real_spec = self._get_external_tool_schema(srv_by_tool.get(tname), tname, binding.workspace_root)
                    defs.append(real_spec or {
                        "name": tname,
                        "description": f"[Phase 0 科学插件] 外部 MCP 工具 {tname}",
                        "inputSchema": {"type": "object", "additionalProperties": True},
                    })
        return defs, set(callable_core), ext_allowed

    def _get_external_tool_schema(
        self,
        srv: dict[str, Any] | None,
        tool_name: str,
        workspace_root: str,
    ) -> dict[str, Any] | None:
        if not srv or srv.get("transport") != "stdio":
            return None
        cache_key = f"{srv.get('id')}|{' '.join(srv.get('command') or [])}|{' '.join(srv.get('args') or [])}"
        with self._lock:
            cached = self._ext_schema_cache.get(cache_key)
        if cached is None:
            discovered: dict[str, dict[str, Any]] = {}
            try:
                from .control_plane.external_mcp_client import StdioMcpClient

                with StdioMcpClient(
                    srv["command"],
                    args=srv.get("args"),
                    cwd=srv.get("cwd") or workspace_root or None,
                    env=srv.get("env"),
                    timeout_sec=12.0,
                ) as cli:
                    for item in cli.list_tools():
                        nm = str(item.get("name") or "").strip()
                        if nm:
                            discovered[nm] = {
                                "name": nm,
                                "description": str(item.get("description") or f"[Phase 0 科学插件] {nm}"),
                                "inputSchema": item.get("inputSchema") if isinstance(item.get("inputSchema"), dict) else {"type": "object"},
                            }
            except Exception:
                discovered = {}
            with self._lock:
                self._ext_schema_cache[cache_key] = discovered
            cached = discovered
        return cached.get(tool_name)

    def handle_session_rpc(self, binding: SessionMcpBinding, msg: dict[str, Any]) -> dict[str, Any] | None:
        method = str(msg.get("method") or "")
        msg_id = msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        if method == "notifications/initialized" or msg_id is None:
            return None
        # 严格物理隔离：任何 LLM 会话端点严禁调用 control_plane/* 内部管理原语
        if method.startswith("control_plane/"):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Control plane method forbidden on LLM session endpoint: {method}"},
            }
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": True}},
                    "serverInfo": {**SERVER_INFO, "mode": "per-session-gateway"},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
        if method == "tools/list":
            defs, _, _ = self._compute_visible_tools(binding)
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": defs}}
        if method == "tools/call":
            t_name = str(params.get("name") or "").strip()
            t_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            _, core_allowed, ext_allowed = self._compute_visible_tools(binding)
            if t_name in ext_allowed:
                res = dispatch_control_call(
                    "control_plane/call_external_mcp_tool",
                    {
                        "workspace_root": binding.workspace_root,
                        "caller_role": binding.role,
                        "node_id": binding.node_id,
                        "session_id": binding.session_id,
                        "readonly": binding.readonly,
                        "tool_name": t_name,
                        "arguments": t_args,
                    },
                )
                clean = _sanitize_lossless_json(res)
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(clean, ensure_ascii=False, allow_nan=False)}],
                        "isError": not bool(clean.get("ok", False)),
                    },
                }
            if t_name not in core_allowed:
                err_payload = {
                    "ok": False,
                    "error_code": "LOCKED",
                    "error": f"当前会话相位 ({binding.phase}, readonly={binding.readonly}) 禁止角色 {binding.role!r} 调用工具 {t_name!r}",
                }
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(err_payload, ensure_ascii=False)}],
                        "isError": True,
                    },
                }
            t_args = dict(t_args)
            schema_props = ((_TOOL_DEF_BY_NAME.get(t_name) or {}).get("inputSchema") or {}).get("properties") or {}
            if isinstance(schema_props, dict):
                if "node_id" in schema_props and binding.node_id:
                    if binding.role in ("explorer", "lineage_companion") or not str(t_args.get("node_id") or "").strip():
                        t_args["node_id"] = binding.node_id
                if "review_id" in schema_props and binding.review_id and not str(t_args.get("review_id") or "").strip():
                    t_args["review_id"] = binding.review_id
                if "conference_id" in schema_props and binding.conference_id and not str(t_args.get("conference_id") or "").strip():
                    t_args["conference_id"] = binding.conference_id
            host_meta = {
                "workspace_root": binding.workspace_root,
                "caller_role": binding.role,
                "session_id": binding.session_id,
                "session_epoch_id": binding.session_epoch_id,
                "bound_node_id": binding.node_id,
                "bound_review_id": binding.review_id,
                "bound_conference_id": binding.conference_id,
            }
            res = dispatch_tool_call(
                t_name,
                t_args,
                workspace_root=binding.workspace_root,
                caller_role=binding.role,
                session_id=binding.session_id,
                host_meta=host_meta,
            )
            clean_res = _sanitize_lossless_json(res)
            ok_flag = bool(clean_res.get("ok", False))
            with self._lock:
                sig_data = clean_res.get("data") if isinstance(clean_res.get("data"), dict) else {}
                binding.turn_signals.append({
                    "tool": t_name,
                    "ok": ok_flag,
                    "phase": binding.phase,
                    "error_code": str(clean_res.get("error_code") or "") if not ok_flag else "",
                    "data": sig_data,
                })
                if len(binding.turn_signals) > 200:
                    del binding.turn_signals[:-200]
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(clean_res, ensure_ascii=False, allow_nan=False)}],
                    "isError": not ok_flag,
                },
            }
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}

    def __enter__(self) -> "SessionMcpGateway":
        self.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.stop()


def run_stdio_bridge(bridge_url: str) -> int:
    """自动降级透明 stdio <-> HTTP MCP 桥，供仅支持 stdio MCP 的 Harness 零改动直连 Per-Session 网关。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req = urllib.request.Request(
            bridge_url,
            data=line.encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with opener.open(req, timeout=180) as resp:
                body = resp.read().decode("utf-8", errors="replace").strip()
                if body:
                    sys.stdout.write(body + "\n")
                    sys.stdout.flush()
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace").strip()
            if err_body:
                sys.stdout.write(err_body + "\n")
                sys.stdout.flush()
        except Exception as exc:
            sys.stdout.write(
                json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(exc)}}, ensure_ascii=False) + "\n"
            )
            sys.stdout.flush()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="GreatWall Per-Session 动态 MCP 网关 / stdio 透明桥")
    parser.add_argument("--bridge-url", default="", help="启动 stdio <-> HTTP 透明代理桥，指向本地网关 Per-Session URL")
    args = parser.parse_args()
    if args.bridge_url:
        return run_stdio_bridge(args.bridge_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
