"""OpenCode V2 (`v2.5.1+`) 轻量 HTTP/SSE 客户端与权限规则构造辅助模块。"""

from __future__ import annotations

import base64
import http.client
import json
import socket
import urllib.error
import urllib.request
from typing import Any

from .hardening import redact_sensitive_text
from .sanitizers import OPENCODE_DENIED_PERMISSIONS

SSE_IDLE_RECONNECT_SEC = 45.0


def pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def split_provider_model(model: str) -> dict[str, str] | None:
    """按 OpenCode V2 `Model.Ref` 契约解析 `providerID/modelID[#variant]` -> `{providerID, id[, variant]}`。"""
    s = str(model or "").strip()
    if "/" not in s:
        return None
    prov, rest = s.split("/", 1)
    prov, rest = prov.strip(), rest.strip()
    if not prov or not rest:
        return None
    variant = ""
    if "#" in rest:
        mod, variant = rest.split("#", 1)
        mod, variant = mod.strip(), variant.strip()
    else:
        mod = rest
    if not mod:
        return None
    out = {"providerID": prov, "id": mod}
    if variant:
        out["variant"] = variant
    return out


def build_permission_rules(*, readonly: bool, zero_local: bool, allow_web: bool) -> list[dict[str, str]]:
    """构造 OpenCode V2 Session Permission.Ruleset（`{action, resource, effect}`，永久保留 execute='allow' 防杀 MCP）。"""
    rules: list[dict[str, str]] = []
    for perm in OPENCODE_DENIED_PERMISSIONS:
        eff = "allow" if (allow_web and perm in ("websearch", "webfetch")) else "deny"
        rules.append({"action": perm, "resource": "*", "effect": eff})
    rules.append({"action": "external_directory", "resource": "*", "effect": "deny"})
    rules.append({"action": "execute", "resource": "*", "effect": "allow"})
    if zero_local:
        for perm in ("read", "glob", "grep", "list", "write", "edit", "patch", "bash", "shell", "code_execution"):
            rules.append({"action": perm, "resource": "*", "effect": "deny"})
    elif readonly:
        for perm in ("write", "edit", "patch", "bash", "shell", "code_execution"):
            rules.append({"action": perm, "resource": "*", "effect": "deny"})
        for perm in ("read", "glob", "grep", "list"):
            rules.append({"action": perm, "resource": "*", "effect": "allow"})
    else:
        for perm in ("read", "glob", "grep", "list", "write", "edit", "patch", "bash", "shell"):
            rules.append({"action": perm, "resource": "*", "effect": "allow"})
    return rules


def build_config_permission_map(*, readonly: bool, zero_local: bool, allow_web: bool) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in build_permission_rules(readonly=readonly, zero_local=zero_local, allow_web=allow_web):
        out[item["action"]] = item["effect"]
    return out


class OpenCodeHttpClient:
    """直连本地 `127.0.0.1` 的零代理 HTTP/SSE 客户端（内置 Basic Auth）。"""

    def __init__(self, host: str, port: int, password: str) -> None:
        self.host = host
        self.port = int(port)
        self.base_url = f"http://{host}:{port}"
        tok = base64.b64encode(f"opencode:{password}".encode("utf-8")).decode("ascii")
        self._auth_header = f"Basic {tok}"
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout_sec: float = 20.0,
    ) -> Any:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {
            "Authorization": self._auth_header,
            "Accept": "application/json",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace").strip()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:400]
            raise RuntimeError(f"OpenCode HTTP {exc.code} {method} {path}: {redact_sensitive_text(body)}") from exc

    def open_sse(
        self,
        path: str = "/api/event",
        *,
        timeout_sec: float = SSE_IDLE_RECONNECT_SEC,
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout_sec)
        conn.request("GET", path, headers={"Authorization": self._auth_header, "Accept": "text/event-stream"})
        resp = conn.getresponse()
        if resp.status != 200:
            body = resp.read().decode("utf-8", errors="replace")[:200]
            conn.close()
            raise RuntimeError(f"OpenCode SSE 建连失败 HTTP {resp.status}: {body}")
        return conn, resp
