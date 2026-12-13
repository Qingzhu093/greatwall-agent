"""GreatWall v0.5 Windows 后代计算进程树防蓝屏内存护栏（M-02 · 1:1 迁入自 `dsh_plugin/lib/host/memory_guard.js`）。

职责：
1. 仅巡检当前 Daemon 进程树下的后代计算进程（`python.exe` / `node.exe` / `julia.exe` / `Rscript.exe` 等），
   绝不触碰用户桌面端或无关系统进程，也绝不误杀核心 Harness 宿主进程（如 `agy.exe` / `opencode-cli.exe` / `codex.exe`）；
2. 单计算进程或整棵后代计算树 RSS 超限（默认 4096 MB，支持环境变量 `GREATWALL_MEMORY_GUARD_LIMIT_MB` 覆写）时，
   立即精准终止占用最高的失控计算子进程并记录事件，杜绝野脚本吃光内存拖垮 Windows。
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

_COMPUTE_NAMES = frozenset({
    "python.exe", "python3.exe", "pypy3.exe", "julia.exe", "rscript.exe",
    "matlab.exe", "octave-cli.exe", "gurobi_cl.exe", "cbc.exe", "glpsol.exe",
})
_PROTECTED_HARNESS_NAMES = frozenset({
    "agy.exe", "antigravity.exe", "opencode.exe", "opencode-cli.exe",
    "codex.exe", "claude.exe", "greatwall.exe", "git.exe",
})


class ManagedMemoryGuard:
    """周期巡检受管后代计算进程树内存占用的轻量防蓝屏护栏。"""

    def __init__(
        self,
        *,
        root_pid: int | None = None,
        limit_mb: int | None = None,
        interval_sec: float = 10.0,
        on_kill: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._root_pid = int(root_pid or os.getpid())
        env_lim = int(os.environ.get("GREATWALL_MEMORY_GUARD_LIMIT_MB") or "4096")
        self._limit_mb = max(512, int(limit_mb if limit_mb is not None else env_lim))
        self._interval_sec = max(2.0, float(interval_sec))
        self._on_kill = on_kill
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.kill_history: list[dict[str, Any]] = []

    def start(self) -> None:
        if os.name != "nt":
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="gw-memory-guard", daemon=True)
        self._thread.start()

    def stop(self, timeout_sec: float = 2.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout_sec)

    def _run(self) -> None:
        while not self._stop.wait(self._interval_sec):
            try:
                self.sweep_once()
            except Exception:
                pass

    def sweep_once(self) -> list[dict[str, Any]]:
        """执行一次后代计算进程内存巡检，返回本次被精准止损的进程记录列表。"""
        if os.name != "nt":
            return []
        procs = self._snapshot_windows_processes()
        if not procs:
            return []
        # BFS 找出仅属于本 Daemon 进程树的全部后代 PID（绝不越出本进程树！）
        children_by_ppid: dict[int, list[dict[str, Any]]] = {}
        for p in procs:
            children_by_ppid.setdefault(int(p.get("ppid") or 0), []).append(p)
        descendants: list[dict[str, Any]] = []
        frontier = [self._root_pid]
        seen = {self._root_pid}
        while frontier:
            cur = frontier.pop(0)
            for child in children_by_ppid.get(cur, ()):
                cpid = int(child.get("pid") or 0)
                if cpid > 0 and cpid not in seen:
                    seen.add(cpid)
                    descendants.append(child)
                    frontier.append(cpid)

        compute_procs: list[dict[str, Any]] = []
        for d in descendants:
            name_l = str(d.get("name") or "").strip().lower()
            if name_l in _PROTECTED_HARNESS_NAMES:
                continue
            if name_l in _COMPUTE_NAMES:
                compute_procs.append(d)
        if not compute_procs:
            return []

        total_mb = sum(float(p.get("rss_mb") or 0.0) for p in compute_procs)
        if total_mb <= self._limit_mb:
            return []

        # 按内存从高到低精准止损，直到计算树总内存回落至阈值 80% 以下
        compute_procs.sort(key=lambda x: float(x.get("rss_mb") or 0.0), reverse=True)
        killed: list[dict[str, Any]] = []
        for victim in compute_procs:
            if total_mb <= self._limit_mb * 0.8:
                break
            vpid = int(victim["pid"])
            rss = float(victim.get("rss_mb") or 0.0)
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(vpid), "/T", "/F"],
                    capture_output=True,
                    timeout=5.0,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception:
                continue
            total_mb = max(0.0, total_mb - rss)
            ev = {
                "pid": vpid,
                "name": victim.get("name", ""),
                "rss_mb": round(rss, 1),
                "limit_mb": self._limit_mb,
                "time": time.time(),
            }
            killed.append(ev)
            self.kill_history.append(ev)
            if callable(self._on_kill):
                try:
                    self._on_kill(ev)
                except Exception:
                    pass
        return killed

    @staticmethod
    def _snapshot_windows_processes() -> list[dict[str, Any]]:
        sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
        ps_bin = Path(sys_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        exe = str(ps_bin) if ps_bin.is_file() else "powershell.exe"
        script = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Get-CimInstance Win32_Process | ForEach-Object { "
            "[PSCustomObject]@{pid=$_.ProcessId; ppid=$_.ParentProcessId; name=$_.Name; "
            "rss_mb=[math]::Round($_.WorkingSetSize/1MB,1)} } | ConvertTo-Json -Compress"
        )
        try:
            res = subprocess.run(
                [exe, "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                timeout=8.0,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            raw_b = res.stdout or b""
            try:
                raw = raw_b.decode("utf-8").strip()
            except UnicodeDecodeError:
                raw = raw_b.decode("gbk", errors="replace").strip()
            if not raw:
                return []
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return [parsed]
            return [x for x in parsed if isinstance(x, dict)] if isinstance(parsed, list) else []
        except Exception:
            return []
