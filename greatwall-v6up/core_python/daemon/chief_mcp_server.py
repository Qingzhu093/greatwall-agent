"""GreatWall v0.5 独立首席科学家对话入口（`gw mcp-chief`，标准零依赖 stdio MCP Server）。

设计定位：
1. 允许人类首席科学家直接在 Antigravity IDE / Antigravity 2.0 / OpenCode / Codex 聊天窗挂载本 stdio MCP Server，
   无需启动 DSH 桌面端即可与 `gw_chief` 对话指挥整座科研院；
2. 暴露 `ALLOWED_TOOLS_BY_ROLE["gw_chief"]` 全部合法首席工具，并额外提供两项只读运行态检阅工具：
   - `get_chief_live_anchor_card`：实时生成 <=2400 字弹性全院现况锚点卡；
   - `chief_get_node_recent_activity`：直读 `.greatwall_runtime/traces/` 尾部 5–8 步脱敏黑盒事件摘要（还原原版实时脉搏感知）；
3. 严守安全铁律：通过命名参数 kwargs 向 `dispatch_tool_call` 传递 `workspace_root` 与 `caller_role="gw_chief"`，
   严禁塞入 `arguments` 被剥离（根治 #36），且物理拒绝一切 `control_plane/*` 内部原语。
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
from ..runtime.hardening import redact_sensitive_text
from .telemetry import build_chief_anchor_card

_CHIEF_ALLOWED = set(ALLOWED_TOOLS_BY_ROLE.get("gw_chief", frozenset()))
_CHIEF_TOOL_DEFS = [d for d in TOOL_DEFINITIONS if d.get("name") in _CHIEF_ALLOWED]
_ANCHOR_TOOL_NAME = "get_chief_live_anchor_card"
_ACTIVITY_TOOL_NAME = "chief_get_node_recent_activity"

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

_ACTIVITY_TOOL_DEF: dict[str, Any] = {
    "name": _ACTIVITY_TOOL_NAME,
    "description": "只读检阅指定探索节点最近 5–8 步脱敏黑盒活动摘要（源自 .greatwall_runtime/traces/，不暴露原始长日志）。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "node_id": {"type": "string", "description": "目标探索节点 node_id"},
            "limit": {"type": "integer", "description": "返回尾部事件条数，默认 8（上限 20）"},
        },
        "required": ["node_id"],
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

    def _get_node_recent_activity(self, node_id: str, limit: int = 8) -> dict[str, Any]:
        """读取指定节点最新轨迹尾部 5–8 步脱敏黑盒摘要（绝不外泄密钥或完整长文件）。"""
        nid = str(node_id or "").strip()
        if not nid:
            return {"ok": False, "error": "node_id 不能为空"}
        cap = max(1, min(20, int(limit or 8)))
        traces_dir = Path(self._ws) / ".greatwall_runtime" / "traces"
        candidates: list[Path] = []
        if traces_dir.is_dir():
            for fp in traces_dir.glob(f"*{nid}*.jsonl"):
                if fp.is_file():
                    candidates.append(fp)
        if not candidates:
            return {"ok": True, "node_id": nid, "trace_found": False, "events": []}
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        chosen = candidates[0]
        raw_lines: list[str] = []
        try:
            with chosen.open("r", encoding="utf-8", errors="replace") as fh:
                for ln in fh:
                    s = ln.strip()
                    if s:
                        raw_lines.append(s)
                        if len(raw_lines) > cap * 4:
                            raw_lines.pop(0)
        except OSError as exc:
            return {"ok": False, "node_id": nid, "error": f"读取轨迹失败: {redact_sensitive_text(exc)}"}

        events: list[dict[str, Any]] = []
        for ln in raw_lines[-cap:]:
            try:
                rec = json.loads(ln)
            except Exception:
                continue
            if not isinstance(rec, dict):
                continue
            ev_type = str(rec.get("type") or "")
            data = rec.get("data") if isinstance(rec.get("data"), dict) else {}
            preview = ""
            for key in ("assistant_text", "thought_preview", "text", "tool", "title", "stop_reason", "error", "prompt_preview"):
                val = data.get(key)
                if val:
                    preview = redact_sensitive_text(val)[:260]
                    break
            events.append(
                {
                    "time_ms": rec.get("time"),
                    "type": ev_type,
                    "tool": str(data.get("tool") or data.get("title") or ""),
                    "status": str(data.get("status") or data.get("stop_reason") or ""),
                    "summary": preview,
                }
            )
        return {
            "ok": True,
            "node_id": nid,
            "trace_found": True,
            "trace_file": chosen.name,
            "events": events,
        }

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
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": [_ANCHOR_TOOL_DEF, _ACTIVITY_TOOL_DEF, *_CHIEF_TOOL_DEFS]},
            }
        if method == "tools/call":
            t_name = str(params.get("name") or "").strip()
            t_args = dict(params.get("arguments") if isinstance(params.get("arguments"), dict) else {})
            if t_name == _ANCHOR_TOOL_NAME:
                res = self._build_anchor_card(max_chars=int(t_args.get("max_chars") or 2400))
            elif t_name == _ACTIVITY_TOOL_NAME:
                res = self._get_node_recent_activity(
                    node_id=str(t_args.get("node_id") or ""),
                    limit=int(t_args.get("limit") or 8),
                )
            elif t_name in _CHIEF_ALLOWED:
                # 根治 #36：严格通过命名 kwargs 传递可信宿主身份，绝不塞进 arguments 被防伪造层 pop 掉！
                res = dispatch_tool_call(
                    t_name,
                    t_args,
                    workspace_root=self._ws,
                    caller_role="gw_chief",
                    session_id=self._sid,
                )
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
