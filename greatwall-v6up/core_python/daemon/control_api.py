"""GreatWall v0.5 本地 `127.0.0.1` 轻量 HTTP 控制面（`daemon/control_api.py`）。

提供与 `dsh_plugin/lib/control_service.js` 对等的本地人类控制动作（严格校验本地随机 Bearer Token）：
- 只读查询：`GET /status`、`GET /anchor`
- 生命周期：`POST /pause`、`POST /resume`、`POST /stop`、`POST /human_stop`
- 审批与热指令：`POST /approve`、`POST /reject`、`POST /takeover`、`POST /handback`、`POST /clear_human_pause`、`POST /steer`
"""

from __future__ import annotations

import hmac
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ..mcp_server.control_plane_dispatch import dispatch_control_call
from ..runtime.hardening import atomic_write_text_retry
from .loop import GreatWallDaemon


class LocalControlApiServer:
    """仅监听 127.0.0.1 的本地人类控制面（将端口与鉴权令牌原子落盘至 `.greatwall_runtime/control_api.json`）。"""

    def __init__(self, daemon: GreatWallDaemon, *, host: str = "127.0.0.1", port: int = 0) -> None:
        self._daemon = daemon
        self._host = host
        self._port = int(port)
        self._token = secrets.token_hex(24)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._meta_file = Path(daemon.workspace_root) / ".greatwall_runtime" / "control_api.json"

    @property
    def port(self) -> int:
        return int(self._server.server_address[1]) if self._server else self._port

    @property
    def url(self) -> str:
        return f"http://{self._host}:{self.port}"

    def start(self) -> str:
        if self._server is not None:
            return self.url
        api = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _check_auth(self) -> bool:
                auth = str(self.headers.get("Authorization") or "")
                tok = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
                return bool(tok) and hmac.compare_digest(tok, api._token)

            def _send(self, code: int, obj: dict[str, Any]) -> None:
                raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _read_json(self) -> dict[str, Any]:
                n = int(self.headers.get("Content-Length") or "0")
                if n <= 0 or n > 1024 * 1024:
                    return {}
                try:
                    data = json.loads(self.rfile.read(n).decode("utf-8"))
                    return data if isinstance(data, dict) else {}
                except Exception:
                    return {}

            def do_GET(self) -> None:
                if not self._check_auth():
                    self._send(401, {"ok": False, "error": "unauthorized"})
                    return
                if self.path == "/status":
                    self._send(200, {"ok": True, "data": api._daemon.status_report()})
                    return
                if self.path == "/anchor":
                    rep = api._daemon.status_report()
                    self._send(200, {"ok": True, "anchor_card_md": rep.get("anchor_card_md", "")})
                    return
                self._send(404, {"ok": False, "error": "not_found"})

            def do_POST(self) -> None:
                if not self._check_auth():
                    self._send(401, {"ok": False, "error": "unauthorized"})
                    return
                body = self._read_json()
                ws = str(api._daemon.workspace_root)
                if self.path == "/pause":
                    api._daemon.pause()
                    self._send(200, {"ok": True, "paused": True})
                    return
                if self.path == "/resume":
                    api._daemon.resume()
                    self._send(200, {"ok": True, "paused": False})
                    return
                if self.path == "/stop":
                    threading.Thread(target=api._daemon.stop, daemon=True).start()
                    self._send(200, {"ok": True, "stopping": True})
                    return
                if self.path == "/human_stop":
                    res = api._daemon.request_human_stop(str(body.get("reason") or "human_cli_stop"))
                    self._send(200, {"ok": bool(res.get("ok")), "control": res, "stage3_draining": True})
                    return
                if self.path in ("/approve", "/reject"):
                    dec = "APPROVED" if self.path == "/approve" else "REJECTED"
                    res = dispatch_control_call(
                        "control_plane/approve_control_proposal",
                        {
                            "workspace_root": ws,
                            "proposal_id": str(body.get("proposal_id") or ""),
                            "decision": dec,
                            "caller": "human_ui",
                            "approved_by_source": "human_cli",
                        },
                    )
                    self._send(200, res)
                    return
                if self.path == "/takeover":
                    nid = str(body.get("node_id") or "")
                    api._daemon.live_explorers.cancel_node(nid, reason="human_takeover")
                    res = dispatch_control_call(
                        "control_plane/pause_node",
                        {"workspace_root": ws, "node_id": nid, "actor_source": "human_ui", "reason": str(body.get("reason") or "human_takeover")},
                    )
                    self._send(200, res)
                    return
                if self.path == "/handback":
                    nid = str(body.get("node_id") or "")
                    res = dispatch_control_call(
                        "control_plane/resume_node",
                        {
                            "workspace_root": ws,
                            "node_id": nid,
                            "actor_source": "human_ui",
                            "human_note_md": str(body.get("note") or ""),
                            "reason": "human_handback",
                        },
                    )
                    self._send(200, res)
                    return
                if self.path == "/steer":
                    nid = str(body.get("node_id") or "")
                    msg = str(body.get("message") or "")
                    ok = api._daemon.live_explorers.steer_node(nid, msg)
                    self._send(200, {"ok": ok, "node_id": nid})
                    return
                if self.path == "/clear_human_pause":
                    api._daemon.cooldowns.clear_human_pause(str(body.get("harness") or ""))
                    self._send(200, {"ok": True})
                    return
                if self.path == "/pin_note":
                    nid = str(body.get("node_id") or "")
                    text = str(body.get("note_md") or body.get("message") or "").strip()
                    res = dispatch_control_call(
                        "control_plane/operator_queue_note",
                        {"workspace_root": ws, "node_id": nid, "note": {"id": f"note-{secrets.token_hex(4)}", "note_md": text}},
                    )
                    self._send(200, res)
                    return
                if self.path == "/early_handoff":
                    nid = str(body.get("node_id") or "")
                    res = dispatch_control_call(
                        "control_plane/authorize_early_handoff",
                        {"workspace_root": ws, "node_id": nid, "actor_source": "human_ui", "reason": str(body.get("reason") or "HUMAN_EARLY_HANDOFF")},
                    )
                    self._send(200, res)
                    return
                if self.path == "/inject_agenda":
                    res = dispatch_control_call(
                        "control_plane/open_wave_conference",
                        {
                            "workspace_root": ws,
                            "question_id": str(body.get("question_id") or "Q1"),
                            "force": bool(body.get("force", True)),
                            "human_agenda_md": str(body.get("agenda_md") or ""),
                        },
                    )
                    self._send(200, res)
                    return
                if self.path == "/amend_ruling":
                    res = dispatch_control_call(
                        "control_plane/sync_public_rulings",
                        {"workspace_root": ws, "refresh_active_worktrees": bool(body.get("refresh_active_worktrees", True))},
                    )
                    self._send(200, res)
                    return
                if self.path == "/advance_epoch":
                    prop = dispatch_control_call(
                        "control_plane/create_control_proposal",
                        {
                            "workspace_root": ws,
                            "action_type": "ADVANCE_EPOCH",
                            "target_id": "PROJECT",
                            "payload": body.get("payload") if isinstance(body.get("payload"), dict) else {},
                            "rationale_md": str(body.get("rationale_md") or "人类 CLI 签署切入新纪元"),
                            "proposed_by": "human_cli",
                        },
                    )
                    pid = str(((prop.get("data") or {}) if isinstance(prop.get("data"), dict) else {}).get("proposal_id") or "")
                    if pid and bool(body.get("auto_approve", True)):
                        app = dispatch_control_call(
                            "control_plane/approve_control_proposal",
                            {"workspace_root": ws, "proposal_id": pid, "decision": "APPROVE", "caller": "human_ui", "approved_by_source": "human_cli"},
                        )
                        self._send(200, {"ok": bool(app.get("ok")), "proposal": prop, "approval": app})
                    else:
                        self._send(200, prop)
                    return
                self._send(404, {"ok": False, "error": "not_found"})

        self._server = ThreadingHTTPServer((self._host, self._port), _Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        self._thread.start()
        atomic_write_text_retry(
            self._meta_file,
            json.dumps({"url": self.url, "token": self._token, "instance_id": self._daemon.instance_id}, indent=2),
        )
        return self.url

    def stop(self) -> None:
        srv = self._server
        self._server = None
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        try:
            self._meta_file.unlink(missing_ok=True)
        except OSError:
            pass
