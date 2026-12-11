"""极简标准 MCP Stdio 客户端（零第三方 SDK 依赖 · 严格 NDJSON 帧 · 进程树防僵尸）。

核心工程防线（汲取 ARIS-Code / Paseo / Herdr 实战教训）：
1. 严格使用换行分隔的 JSON-RPC 2.0（NDJSON），绝不使用 LSP 风格 Content-Length 帧；
2. 握手严格执行 `initialize` -> 核对响应 -> 发送 `notifications/initialized`；
3. 读取响应时自动跳过无 `id` 的服务端通知（如 `notifications/progress`），按 `id` 精确匹配；
4. Windows 下注入 `NoDefaultCurrentDirectoryInExePath=1` 与 `win32_job_guard` 硬件级进程树强杀，
   绝不留存僵尸子进程。
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from typing import Any

from ...evaluators.win32_job_guard import win32_job_guard

MCP_PROTOCOL_VERSION = "2024-11-05"


def _kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        for _ in range(3):
            if proc.poll() is not None:
                return
            try:
                res = subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
                if res.returncode in (0, 128):
                    break
            except Exception:
                break
            time.sleep(0.15)
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=3)
    except Exception:
        pass


class StdioMcpClient:
    """面向 Phase 0 注册外部科学 MCP Server 的同步安全客户端。"""

    def __init__(
        self,
        command: list[str],
        *,
        args: list[str] | None = None,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: float = 30.0,
    ) -> None:
        self._argv = [str(x) for x in command] + [str(a) for a in (args or [])]
        self._cwd = cwd or None
        self._extra_env = dict(env or {})
        self._timeout_sec = max(2.0, float(timeout_sec or 30.0))
        self._proc: subprocess.Popen[bytes] | None = None
        self._job_ctx: Any = None
        self._next_id = 0
        self._inbox: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._stderr_tail: list[str] = []
        self._reader_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None
        self._closed = False
        self.server_info: dict[str, Any] = {}

    def start(self) -> dict[str, Any]:
        if self._proc is not None:
            return self.server_info
        child_env = os.environ.copy()
        child_env["PYTHONIOENCODING"] = "utf-8"
        child_env["PYTHONUTF8"] = "1"
        if os.name == "nt":
            # Paseo / Windows 防线：阻止系统优先在 cwd 寻找同名伪造可执行文件
            child_env["NoDefaultCurrentDirectoryInExePath"] = "1"
        child_env.update(self._extra_env)

        popen_kwargs: dict[str, Any] = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "cwd": self._cwd,
            "env": child_env,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        self._proc = subprocess.Popen(self._argv, **popen_kwargs)
        self._job_ctx = win32_job_guard(self._proc.pid)
        self._job_ctx.__enter__()

        self._reader_thread = threading.Thread(target=self._stdout_loop, daemon=True)
        self._reader_thread.start()
        self._stderr_thread = threading.Thread(target=self._stderr_loop, daemon=True)
        self._stderr_thread.start()

        try:
            init_res = self._request(
                "initialize",
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "greatwall-v05-mcp-client", "version": "0.5.0"},
                },
                timeout_sec=min(self._timeout_sec, 20.0),
            )
            self.server_info = init_res if isinstance(init_res, dict) else {}
            self._notify("notifications/initialized", {})
            return self.server_info
        except Exception:
            self.close()
            raise

    def _stdout_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        try:
            for raw_line in self._proc.stdout:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    self._inbox.put(msg)
        finally:
            self._inbox.put(None)

    def _stderr_loop(self) -> None:
        assert self._proc is not None and self._proc.stderr is not None
        for raw_line in self._proc.stderr:
            text = raw_line.decode("utf-8", errors="replace").rstrip()
            if text:
                self._stderr_tail.append(text)
                if len(self._stderr_tail) > 25:
                    self._stderr_tail.pop(0)

    def _send(self, payload: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None or self._proc.poll() is not None:
            raise RuntimeError(f"外部 MCP 进程已退出: {' | '.join(self._stderr_tail[-5:])}")
        wire = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self._proc.stdin.write(wire)
        self._proc.stdin.flush()

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def _request(self, method: str, params: dict[str, Any], *, timeout_sec: float | None = None) -> Any:
        self._next_id += 1
        req_id = self._next_id
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        deadline = time.monotonic() + float(timeout_sec or self._timeout_sec)
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError(f"外部 MCP 请求 {method!r} 超时 ({timeout_sec or self._timeout_sec}s)")
            try:
                msg = self._inbox.get(timeout=min(rem, 0.5))
            except queue.Empty:
                if self._proc is not None and self._proc.poll() is not None:
                    raise RuntimeError(f"外部 MCP 进程在等待 {method!r} 时意外退出: {' | '.join(self._stderr_tail[-5:])}")
                continue
            if msg is None:
                raise RuntimeError(f"外部 MCP 通道提前关闭 ({method!r}): {' | '.join(self._stderr_tail[-5:])}")
            if "id" not in msg:
                # 跳过异步通知（如 notifications/progress）
                continue
            if msg.get("id") != req_id:
                continue
            if "error" in msg and msg["error"] is not None:
                err = msg["error"]
                raise RuntimeError(f"外部 MCP 错误 ({method}): {err}")
            return msg.get("result")

    def list_tools(self) -> list[dict[str, Any]]:
        res = self._request("tools/list", {})
        tools = res.get("tools") if isinstance(res, dict) else []
        return [t for t in tools if isinstance(t, dict)] if isinstance(tools, list) else []

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None, *, timeout_sec: float | None = None) -> dict[str, Any]:
        res = self._request(
            "tools/call",
            {"name": str(name), "arguments": dict(arguments or {})},
            timeout_sec=timeout_sec,
        )
        return res if isinstance(res, dict) else {"content": [{"type": "text", "text": str(res)}]}

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        proc = self._proc
        self._proc = None
        if proc is not None:
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass
            _kill_process_tree(proc)
        if self._job_ctx is not None:
            try:
                self._job_ctx.__exit__(None, None, None)
            except Exception:
                pass
            self._job_ctx = None

    def __enter__(self) -> "StdioMcpClient":
        self.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()
