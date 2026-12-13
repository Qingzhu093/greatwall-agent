"""GreatWall v0.5 工业级进程树守护、三元组零误杀收割、后台 WAL Checkpointer 与 Git 并发节流器。

综合吸收 13 个明星 ADE 参考仓的生产级防爆经验（零第三方依赖）：
1. Win32 Job Object（M-21，吸收 herdr/windows.rs & t3code/windowsJob.ts）：
   `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` 绑定受管子进程，Daemon 崩溃时 OS 内核瞬间清空整棵进程树；
2. `(pid, create_time, cmdline)` 三元组登记与零误杀收割（M-25，吸收 paseo/managed-processes.ts）：
   重启收割仅在三元组全匹配时才 `taskkill /PID <pid> /T /F`，PID 被复用或用户桌面端 100% 不误杀；
3. 后台非抢锁 `PRAGMA wal_checkpoint(PASSIVE)`（M-27，吸收 paseo/wal-checkpointer.ts）：
   10~20 小时长跑防止 SQLite WAL 无限膨胀卡顿；
4. 3 优先级 Git 并发节流 + Windows `WinError 32/5` 退避重试清目录（M-28，吸收 paseo & ao）。
"""

from __future__ import annotations

import errno
import json
import os
import queue
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TypeVar

from ..runtime.hardening import atomic_write_text_retry, redact_sensitive_text

T = TypeVar("T")

_WIN_RETRYABLE_WINERRORS = frozenset({5, 32, 33})  # ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION


class Win32JobHandle:
    """长生命周期 Win32 Job Object 句柄（含 KILL_ON_JOB_CLOSE + 主动 TerminateJobObject 清树）。"""

    def __init__(self, pid: int) -> None:
        self.pid = int(pid)
        self._h_job: Any = None
        self._kernel32: Any = None
        self.attached: bool = False
        if os.name == "nt" and self.pid > 0:
            self._attach()

    def _attach(self) -> None:
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
            JobObjectExtendedLimitInformation = 9
            PROCESS_SET_QUOTA = 0x0100
            PROCESS_TERMINATE = 0x0001

            class IO_COUNTERS(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in (
                    "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
                )]

            class BASIC_LIMIT(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD),
                ]

            class EXTENDED_LIMIT(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", BASIC_LIMIT),
                    ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            k32.CreateJobObjectW.restype = wintypes.HANDLE
            k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            k32.SetInformationJobObject.restype = wintypes.BOOL
            k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            k32.AssignProcessToJobObject.restype = wintypes.BOOL
            k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
            k32.TerminateJobObject.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            k32.CloseHandle.restype = wintypes.BOOL

            h_job = k32.CreateJobObjectW(None, None)
            if not h_job:
                return
            info = EXTENDED_LIMIT()
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not k32.SetInformationJobObject(h_job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)):
                k32.CloseHandle(h_job)
                return
            h_proc = k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, self.pid)
            if not h_proc:
                k32.CloseHandle(h_job)
                return
            try:
                ok = bool(k32.AssignProcessToJobObject(h_job, h_proc))
            finally:
                k32.CloseHandle(h_proc)
            if ok:
                self._h_job = h_job
                self._kernel32 = k32
                self.attached = True
            else:
                k32.CloseHandle(h_job)
        except Exception:
            self.attached = False

    def terminate_and_close(self) -> None:
        h = self._h_job
        k32 = self._kernel32
        self._h_job = None
        self._kernel32 = None
        if not h or k32 is None:
            return
        try:
            if self.attached:
                k32.TerminateJobObject(h, 1)
        except Exception:
            pass
        try:
            k32.CloseHandle(h)
        except Exception:
            pass


def inspect_process_identity(pid: int) -> dict[str, Any] | None:
    """只读查询进程 `(pid, create_time, cmdline)` 三元组，用于零误杀孤儿核验（M-25）。"""
    p = int(pid or 0)
    if p <= 0:
        return None
    if os.name == "nt":
        sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
        ps_bin = Path(sys_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        exe = str(ps_bin) if ps_bin.is_file() else "powershell.exe"
        script = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId = {p}'; "
            "if ($p) { [PSCustomObject]@{pid=$p.ProcessId; cmd=$p.CommandLine; created=[string]$p.CreationDate} | ConvertTo-Json -Compress }"
        )
        try:
            res = subprocess.run(
                [exe, "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                timeout=6.0,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            raw_b = res.stdout or b""
            try:
                txt = raw_b.decode("utf-8").strip()
            except UnicodeDecodeError:
                txt = raw_b.decode("gbk", errors="replace").strip()
            if not txt:
                return None
            obj = json.loads(txt)
            if isinstance(obj, dict) and int(obj.get("pid") or 0) == p:
                return {
                    "pid": p,
                    "create_time": str(obj.get("created") or "").strip(),
                    "cmdline": str(obj.get("cmd") or "").strip(),
                }
        except Exception:
            return None
        return None

    try:
        res = subprocess.run(
            ["ps", "-ww", "-p", str(p), "-o", "lstart=", "-o", "command="],
            capture_output=True,
            text=True,
            timeout=4.0,
            check=False,
        )
        if res.returncode != 0:
            return None
        line = (res.stdout or "").strip()
        if not line:
            return None
        return {"pid": p, "create_time": line[:24].strip(), "cmdline": line[24:].strip()}
    except Exception:
        return None


class ManagedProcessRegistry:
    """M-25：基于 `(pid, create_time, cmdline)` 三元组的受管子进程登记表与零误杀孤儿收割器。"""

    def __init__(self, registry_dir: str | Path) -> None:
        self._dir = Path(registry_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def register(self, *, pid: int, owner_harness: str, kind: str, command: list[str], meta: dict[str, Any] | None = None) -> str:
        rec_id = f"{owner_harness}_{kind}_{uuid.uuid4().hex[:10]}"
        ident = inspect_process_identity(pid) or {"pid": int(pid), "create_time": "", "cmdline": ""}
        payload = {
            "id": rec_id,
            "pid": int(pid),
            "owner": {"harness": str(owner_harness), "kind": str(kind)},
            "command_hint": redact_sensitive_text(" ".join(command[:4]))[:200],
            "identity": {
                "create_time": ident.get("create_time", ""),
                "cmdline": redact_sensitive_text(ident.get("cmdline", ""))[:400],
            },
            "meta": dict(meta or {}),
            "created_at": time.time(),
        }
        with self._lock:
            atomic_write_text_retry(self._dir / f"{rec_id}.json", json.dumps(payload, ensure_ascii=False, indent=2))
        return rec_id

    def unregister(self, rec_id: str) -> None:
        if not rec_id:
            return
        with self._lock:
            try:
                (self._dir / f"{rec_id}.json").unlink(missing_ok=True)
            except OSError:
                pass

    def reap_stale(self) -> dict[str, int]:
        """重启核验并收割长城上次遗留的孤儿进程；PID 复用或身份不符时 100% 跳过零误杀。"""
        stats = {"checked": 0, "dead": 0, "mismatched": 0, "terminated": 0}
        with self._lock:
            files = sorted(self._dir.glob("*.json"))
        for fp in files:
            stats["checked"] += 1
            try:
                rec = json.loads(fp.read_text(encoding="utf-8"))
                pid = int(rec.get("pid") or 0)
                saved_id = rec.get("identity") if isinstance(rec.get("identity"), dict) else {}
            except Exception:
                fp.unlink(missing_ok=True)
                continue
            live = inspect_process_identity(pid)
            if live is None:
                stats["dead"] += 1
                fp.unlink(missing_ok=True)
                continue
            saved_ct = str(saved_id.get("create_time") or "").strip()
            live_ct = str(live.get("create_time") or "").strip()
            saved_cmd = str(saved_id.get("cmdline") or "").strip().lower()
            live_cmd = redact_sensitive_text(live.get("cmdline") or "").strip().lower()
            # 严格三元组校验：必须 create_time 一致（若曾采样到）且命令行匹配，绝不误杀桌面端或复用 PID
            ct_ok = bool(saved_ct and live_ct and saved_ct == live_ct)
            cmd_ok = bool(saved_cmd and live_cmd and (saved_cmd[:80] in live_cmd or live_cmd[:80] in saved_cmd))
            if not (ct_ok and cmd_ok):
                stats["mismatched"] += 1
                fp.unlink(missing_ok=True)
                continue
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(pid), "/T", "/F"],
                        capture_output=True,
                        timeout=6.0,
                        check=False,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                else:
                    os.kill(pid, 15)
                stats["terminated"] += 1
            except Exception:
                pass
            fp.unlink(missing_ok=True)
        return stats


class BackgroundWalCheckpointer:
    """M-27：独立后台线程周期执行非抢锁 `PRAGMA wal_checkpoint(PASSIVE)`，防止长跑 SQLite WAL 膨胀。"""

    def __init__(self, db_path: str | Path, *, interval_sec: float = 2.0, max_backoff_sec: float = 30.0) -> None:
        self._db_path = Path(db_path)
        self._interval = max(0.5, float(interval_sec))
        self._max_backoff = max(self._interval, float(max_backoff_sec))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.checkpoint_count = 0
        self.failure_count = 0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="gw-wal-checkpointer", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        wait_sec = self._interval
        consecutive_fail = 0
        while not self._stop.wait(wait_sec):
            if not self._db_path.is_file():
                continue
            conn: sqlite3.Connection | None = None
            try:
                conn = sqlite3.connect(str(self._db_path), timeout=5.0)
                conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
                self.checkpoint_count += 1
                consecutive_fail = 0
                wait_sec = self._interval
            except Exception:
                self.failure_count += 1
                consecutive_fail += 1
                wait_sec = min(self._max_backoff, self._interval * (2 ** min(consecutive_fail, 5)))
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

    def stop(self, timeout_sec: float = 2.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout_sec)


class GitProcessScheduler:
    """M-28：3 优先级（high=0 > normal=1 > background=2）并发 Git 调度器，防多学派撞死 `.git/index.lock`。"""

    _PRIO_MAP = {"high": 0, "normal": 1, "background": 2}

    def __init__(self, *, max_concurrency: int = 6) -> None:
        self._max = max(1, int(max_concurrency))
        self._active = 0
        self._seq = 0
        self._lock = threading.Lock()
        self._waiters: list[tuple[int, int, threading.Event]] = []

    def run(self, fn: Callable[[], T], *, priority: str = "normal") -> T:
        prio = self._PRIO_MAP.get(str(priority or "normal").lower(), 1)
        ev: threading.Event | None = None
        with self._lock:
            if self._active < self._max and not self._waiters:
                self._active += 1
            else:
                self._seq += 1
                ev = threading.Event()
                self._waiters.append((prio, self._seq, ev))
                self._waiters.sort(key=lambda x: (x[0], x[1]))
        if ev is not None:
            ev.wait()
        try:
            return fn()
        finally:
            with self._lock:
                if self._waiters:
                    _, _, next_ev = self._waiters.pop(0)
                    next_ev.set()
                else:
                    self._active = max(0, self._active - 1)


def safe_remove_dir_windows(path: str | Path, *, retries: int = 6, base_delay_sec: float = 0.2) -> bool:
    """M-28：针对 Windows Defender / 索引器短暂文件锁（WinError 32/5）做退避重试删除工作目录。"""
    target = Path(path)
    if not target.exists():
        return True

    def _onerror(func: Any, p: str, exc_info: Any) -> None:
        try:
            os.chmod(p, 0o777)
            func(p)
        except Exception:
            pass

    for attempt in range(max(1, int(retries))):
        try:
            shutil.rmtree(target, onerror=_onerror)
            if not target.exists():
                return True
        except OSError as exc:
            winerr = getattr(exc, "winerror", None)
            if winerr not in _WIN_RETRYABLE_WINERRORS and exc.errno not in (errno.EACCES, errno.EBUSY):
                return False
        time.sleep(base_delay_sec * (attempt + 1))
    return not target.exists()
