"""Windows 硬件级 Win32 Job Object 内存与进程树护栏（零第三方依赖 · 跨平台安全降级）。

核心防蓝屏契约：
- 在 Windows 上为每个隔离评测子进程绑定匿名 Win32 Job Object：
  - `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`：父进程关闭句柄时内核自动强杀整棵派生子进程树（零僵尸孤儿进程）；
  - `JOB_OBJECT_LIMIT_PROCESS_MEMORY` / `JOB_OBJECT_LIMIT_JOB_MEMORY`：单进程默认 3 GB、作业总计默认 4 GB，
    野脚本申请巨型矩阵时由 OS 内核直接返回 `MemoryError`，杜绝吃光物理内存拖垮整机蓝屏！
- 非 Windows 或权限受限时静默降级为无操作上下文管理器，绝不误伤正常执行。
"""

from __future__ import annotations

import contextlib
import os
from typing import Iterator

_DEFAULT_PROCESS_MEM_MB = 3072
_DEFAULT_JOB_MEM_MB = 4096


def _read_limit_mb(env_key: str, default_mb: int) -> int:
    try:
        val = int(os.environ.get(env_key, "") or default_mb)
        return max(256, min(65536, val))
    except Exception:
        return default_mb


@contextlib.contextmanager
def win32_job_guard(
    pid: int,
    *,
    process_memory_mb: int | None = None,
    job_memory_mb: int | None = None,
    enforce_memory_limit: bool = True,
) -> Iterator[bool]:
    """在 Windows 下将指定 PID 绑定至受限 Win32 Job Object，退出上下文时原子终止并清理整棵进程树。"""
    if os.name != "nt" or int(pid or 0) <= 0:
        yield False
        return

    h_job = None
    kernel32 = None
    attached = False
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
        JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
        JobObjectExtendedLimitInformation = 9
        PROCESS_SET_QUOTA = 0x0100
        PROCESS_TERMINATE = 0x0001

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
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

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        proc_mb = process_memory_mb if process_memory_mb is not None else _read_limit_mb("GREATWALL_EVAL_PROCESS_MEM_MB", _DEFAULT_PROCESS_MEM_MB)
        job_mb = job_memory_mb if job_memory_mb is not None else _read_limit_mb("GREATWALL_EVAL_JOB_MEM_MB", _DEFAULT_JOB_MEM_MB)
        if job_mb < proc_mb:
            job_mb = proc_mb

        h_job = kernel32.CreateJobObjectW(None, None)
        if h_job:
            info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if enforce_memory_limit:
                flags |= JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_JOB_MEMORY
                info.ProcessMemoryLimit = proc_mb * 1024 * 1024
                info.JobMemoryLimit = job_mb * 1024 * 1024
            info.BasicLimitInformation.LimitFlags = flags
            ok_set = kernel32.SetInformationJobObject(
                h_job,
                JobObjectExtendedLimitInformation,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
            if ok_set:
                h_proc = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, int(pid))
                if h_proc:
                    try:
                        attached = bool(kernel32.AssignProcessToJobObject(h_job, h_proc))
                    finally:
                        kernel32.CloseHandle(h_proc)
    except Exception:
        attached = False
        if h_job and kernel32 is not None:
            try:
                kernel32.CloseHandle(h_job)
            except Exception:
                pass
            h_job = None

    # yield 必须位于 try...except 之外，确保业务异常（TimeoutExpired / RequestCancelledError）原样向上透传
    try:
        yield attached
    finally:
        if h_job and kernel32 is not None:
            try:
                if attached:
                    kernel32.TerminateJobObject(h_job, 1)
            except Exception:
                pass
            try:
                kernel32.CloseHandle(h_job)
            except Exception:
                pass
