"""GreatWall v0.5 独立首席科学家对话入口（`gw mcp-chief`，标准零依赖 stdio MCP Server）。

设计定位（蓝图 3.5 入口一）：
1. 允许人类首席科学家直接在 Antigravity IDE / Antigravity 2.0 / OpenCode / Codex 聊天窗挂载本 stdio MCP Server，
   无需启动 DSH 桌面端即可与 `gw_chief` 对话指挥整座科研院；
2. 暴露 `ALLOWED_TOOLS_BY_ROLE["gw_chief"]` 全部合法首席工具，并额外提供只读锚点工具 `get_chief_live_anchor_card`
   （实时生成 <=2400 字弹性全院现况锚点卡，待拍板提案/活跃大会/运行槽前置防截断）；
3. 严守安全铁律：本端点固定绑定 `caller_role="gw_chief"`，严禁调用任何 `control_plane/*` 内部原语或伪造 `human_ui` 审批。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from ..mcp_server.control_plane_dispatch import dispatch_control_call
from ..mcp_server.greatwall_core_mcp import (
    PROTOCOL_VERSION,
    SERVER_INFO,
    TOOL_DEFINITIONS,
    _sanitize_lossless_json,
    dispatch_tool_call,
)
from ..mcp_server.tool_registry import ALLOWED_TOOLS_BY_ROLE
from .telemetry import build_chief_anchor_card

_CHIEF_ALLOWED = set(ALLOWED_TOOLS_BY_ROLE.get("gw_chief", frozenset()))
_CHIEF_TOOL_DEFS = [d for d in TOOL_DEFINITIONS if d.get("name") in _CHIEF_ALLOWED]
_ANCHOR_TOOL_NAME = "get_chief_live_anchor_card"
_ANCHOR_TOOL_DEF: dict[str, Any] = {
    "name": _ANCHOR_TOOL_NAME,
    "description": "实时获取 GreatWall 全院现况弹性锚点卡（<=2400字，前置高优待审批提案、活跃海报会、运行槽位与冷却态）。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "max_chars": {"type": "integer", "description": "最大字数上限，默认 2400"},
        },
        "additionalProperties": False,
    },
}


class ChiefStdioMcpServer:
    """标准 NDJSON stdio MCP Server，专供人类在任意宿主 IDE/CLI 对话窗挂载 `gw_chief`。"""

    def __init__(self, workspace_root: str | Path, *, session_id: str = "gw-chief-stdio") -> None:
        self._ws = str(Path(workspace_root).resolve())
        self._sid = str(session_id or "gw-chief-stdio")

    def _build_anchor_card(self, max_chars: int = 2400) -> dict[str, Any]:
        snap_res = dispatch_control_call("control_plane/schedule_snapshot", {"workspace_root": self._ws})
        snap = snap_res.get("data") if isinstance(snap_res.get("data"), dict) else {}
        active_explorers: list[str] = []
        cooldowns: list[dict[str, Any]] = []
        paused = False
        tel_path = Path(self._ws) / ".greatwall_runtime" / "epoch_telemetry_summary.json"
        if tel_path.is_file():
            try:
                tel = json.loads(tel_path.read_text(encoding="utf-8"))
                if isinstance(tel, dict):
                    active_explorers = [str(x) for x in (tel.get("active_explorers") or [])]
                    cooldowns = [c for c in (tel.get("provider_cooldowns") or []) if isinstance(c, dict)]
                    paused = bool(tel.get("paused", False))
            except Exception:
                pass
        card = build_chief_anchor_card(
            snap,
            active_explorers=active_explorers,
            cooldown_snapshot=cooldowns,
            chief_inbox=[],
            paused=paused,
            max_chars=max(400, int(max_chars or 2400)),
        )
        return {"ok": True, "workspace_root": self._ws, "stage": snap.get("stage"), "anchor_card_md": card}

    def handle_rpc(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        method = str(msg.get("method") or "")
        msg_id = msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        if method == "notifications/initialized" or msg_id is None:
            return None
        if method.startswith("control_plane/"):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Control plane method forbidden on gw mcp-chief: {method}"},
            }
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {**SERVER_INFO, "name": "greatwall-chief", "mode": "stdio-chief"},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": [_ANCHOR_TOOL_DEF, *_CHIEF_TOOL_DEFS]}}
        if method == "tools/call":
            t_name = str(params.get("name") or "").strip()
            t_args = dict(params.get("arguments") if isinstance(params.get("arguments"), dict) else {})
            if t_name == _ANCHOR_TOOL_NAME:
                res = self._build_anchor_card(max_chars=int(t_args.get("max_chars") or 2400))
            elif t_name in _CHIEF_ALLOWED:
                # 强制锁定 workspace_root 与 caller_role='gw_chief'，严禁 LLM 越权伪装 human_ui
                t_args["workspace_root"] = self._ws
                t_args["caller_role"] = "gw_chief"
                t_args.setdefault("session_id", self._sid)
                res = dispatch_tool_call(t_name, t_args)
            else:
                res = {
                    "ok": False,
                    "error_code": "LOCKED",
                    "error": f"gw mcp-chief 仅授权 gw_chief 角色工具，拒绝调用: {t_name!r}",
                }
            clean = _sanitize_lossless_json(res)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(clean, ensure_ascii=False, allow_nan=False)}],
                    "isError": not bool(clean.get("ok", False)),
                },
            }
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}

    def serve_stdio(self) -> int:
        """按标准 MCP NDJSON（每行一条 JSON-RPC 2.0）循环服务 stdin/stdout。"""
        in_buf = sys.stdin.buffer
        out_buf = sys.stdout.buffer
        while True:
            raw_line = in_buf.readline()
            if not raw_line:
                return 0
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception as exc:
                err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
                out_buf.write((json.dumps(err, ensure_ascii=False) + "\n").encode("utf-8"))
                out_buf.flush()
                continue
            if not isinstance(msg, dict):
                continue
            resp = self.handle_rpc(msg)
            if resp is not None:
                out_buf.write((json.dumps(_sanitize_lossless_json(resp), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
                out_buf.flush()
