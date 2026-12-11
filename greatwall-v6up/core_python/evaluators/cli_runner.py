"""极简兼容 CLI / 可选 Docker 执行器（与现有 python_eval 并行共存，零破坏）。

核心能力：
1. 复用 `win32_job_guard` 硬件级内存上限与进程树必杀（超时绝不留僵尸子进程）；
2. 最小环境变量白名单（`env_allowlist`），阻止宿主机 API Key/代理凭据泄露给外部工具；
3. 支持可选单条 `docker run --rm --network=none` 容器隔离（需要时开启，不依赖任何常驻自托管沙箱服务）。
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from .win32_job_guard import win32_job_guard

_BASE_SAFE_ENV_KEYS = (
    "PATH",
    "SYSTEMROOT",
    "COMSPEC",
    "WINDIR",
    "PATHEXT",
    "TEMP",
    "TMP",
    "LANG",
    "LC_ALL",
)


def _build_filtered_env(env_allowlist: list[str] | None, extra_env: dict[str, str] | None) -> dict[str, str]:
    allowed = {k.upper() for k in _BASE_SAFE_ENV_KEYS}
    for k in env_allowlist or []:
        s = str(k or "").strip()
        if s:
            allowed.add(s.upper())
    out: dict[str, str] = {}
    for k, v in os.environ.items():
        if k.upper() in allowed:
            out[k] = v
    out["PYTHONIOENCODING"] = "utf-8"
    out["PYTHONUTF8"] = "1"
    if os.name == "nt":
        out["NoDefaultCurrentDirectoryInExePath"] = "1"
    for k, v in (extra_env or {}).items():
        if str(k).strip():
            out[str(k)] = str(v)
    return out


def _terminate_tree(proc: subprocess.Popen[str]) -> None:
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


def run_cli_tool(
    command: list[str],
    *,
    cwd: str | Path,
    timeout_sec: float = 60.0,
    env_allowlist: list[str] | None = None,
    extra_env: dict[str, str] | None = None,
    docker_image: str = "",
    stdin_text: str | None = None,
    max_output_chars: int = 32000,
) -> dict[str, Any]:
    """受控执行外部科研 CLI 或可选单条只断网 Docker 容器命令。"""
    if not command or not isinstance(command, list):
        raise ValueError("command 必须为非空字符串列表")
    eff_cwd = Path(os.path.realpath(str(cwd)))
    if not eff_cwd.is_dir():
        raise FileNotFoundError(f"执行目录不存在: {cwd}")

    argv = [str(x) for x in command]
    if str(docker_image or "").strip():
        argv = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "-v",
            f"{eff_cwd}:/work:rw",
            "-w",
            "/work",
            str(docker_image).strip(),
            *argv,
        ]

    env = _build_filtered_env(env_allowlist, extra_env)
    t0 = time.monotonic()
    popen_kwargs: dict[str, Any] = {
        "cwd": str(eff_cwd),
        "env": env,
        "stdin": subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    proc = subprocess.Popen(argv, **popen_kwargs)
    timed_out = False
    stdout = ""
    stderr = ""
    with win32_job_guard(proc.pid):
        try:
            stdout, stderr = proc.communicate(input=stdin_text, timeout=max(0.5, float(timeout_sec)))
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate_tree(proc)
            try:
                stdout, stderr = proc.communicate(timeout=3)
            except Exception:
                stdout, stderr = "", ""

    return {
        "ok": (not timed_out) and (proc.returncode == 0),
        "timed_out": timed_out,
        "returncode": proc.returncode,
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "stdout": stdout[:max_output_chars],
        "stderr": stderr[:max_output_chars],
        "argv": argv,
    }
