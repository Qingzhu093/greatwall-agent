"""GreatWall v0.5 跨平台运行稳健防线（内化 Paseo / T3 Code / Herdr 核心血泪经验，零第三方依赖）。

覆盖 8 条核心防线：
1. Windows `NoDefaultCurrentDirectoryInExePath=1`（绝不篡改 HOME/USERPROFILE）；
2. Windows 禁 `detached` + `.cmd` 参数安全转义 + `taskkill /T /F` 遇 exit=1 重试 3 次；
3. `OrphanProcessLedger`：按 `(pid, started_at, cmd_hint)` 核验孤儿进程防 PID 复用误杀；
4. `SleepAwareDeadline`：基于 monotonic vs wall-clock 漂移检测 OS 合盖休眠，自动顺延看门狗超时；
5. `atomic_write_text_retry`：Windows 杀软/索引锁 `PermissionError` 退避重试 `os.replace`；
6. `create_hidden_git_snapshot` + `resolve_safe_realpath`：85% 预快照写入隐藏 Git Ref（零污染 HEAD）+ 逐级防悬空 symlink；
7. `IncrementalJsonLineBuffer`：原始字节流增量缓冲，根治大 JSON 卡死与多字节中文/Emoji 跨分片劈裂；
8. `redact_sensitive_text`：日志与异常中的 Bearer / API Key / tok= 自动脱敏为 `[REDACTED]`。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

_SENSITIVE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[A-Za-z0-9._\-~+/=]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._\-~+/=]{8,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)([?&](?:tok|token|api_key|apikey|key|secret)=)[^&\s\"']+"), r"\1[REDACTED]"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{12,}|AIza[0-9A-Za-z\-_]{20,}|ghp_[A-Za-z0-9]{20,})\b"), "[REDACTED]"),
    (re.compile(r'(?i)("?(?:apiKey|api_key|access_token|refresh_token|authorization|secret)"?\s*[:=]\s*"?)[^"\s,}]{6,}'), r"\1[REDACTED]"),
)

_CMD_META_RE = re.compile(r'([&|<>^%!()"])')


def redact_sensitive_text(text: Any) -> str:
    """脱敏日志、错误回显与诊断输出中的令牌和密钥，避免泄漏到遥测或上游提示词。"""
    out = str(text or "")
    for pat, repl in _SENSITIVE_PATTERNS:
        out = pat.sub(repl, out)
    return out


def quote_win_cmd_arg(arg: str) -> str:
    """对传给 Windows .cmd/.bat 的单个参数做 qntm 风格安全转义，防批处理元字符注入。"""
    s = str(arg)
    if not s:
        return '""'
    if not any(ch in s for ch in ' \t&|<>^%!()"'):
        return s
    escaped = _CMD_META_RE.sub(r"^\1", s)
    return f'"{escaped}"' if any(c in s for c in " \t") else escaped


def build_hardened_env(
    *,
    base_env: dict[str, str] | None = None,
    strip_keys: tuple[str, ...] = (),
    strip_prefixes: tuple[str, ...] = (),
    overrides: dict[str, str] | None = None,
) -> dict[str, str]:
    """构造防劫持、保原生登录的环境变量字典（绝对禁止覆盖 HOME / USERPROFILE）。"""
    env = dict(base_env if base_env is not None else os.environ)
    strip_upper = {k.upper() for k in strip_keys}
    prefix_upper = tuple(p.upper() for p in strip_prefixes)
    for k in list(env.keys()):
        ku = k.upper()
        if ku in strip_upper or (prefix_upper and ku.startswith(prefix_upper)):
            env.pop(k, None)
    if os.name == "nt":
        # 防线 1：禁止 Windows 优先在当前工作目录搜索同名伪造可执行文件
        env["NoDefaultCurrentDirectoryInExePath"] = "1"
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONUTF8", "1")
    for k, v in (overrides or {}).items():
        if str(k).upper() in ("HOME", "USERPROFILE"):
            raise ValueError(f"严禁篡改子进程 {k} 环境变量，请使用宿主专用隔离配置变量")
        env[str(k)] = str(v)
    return env


def terminate_process_tree(proc: subprocess.Popen[Any] | None, *, wait_sec: float = 3.0) -> None:
    """防线 2：跨平台强杀整棵子进程树（Windows taskkill /T /F 遇 exit=1 重试 3 次）。"""
    if proc is None or proc.poll() is not None:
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
        proc.terminate()
    except Exception:
        pass
    try:
        proc.wait(timeout=max(0.2, wait_sec / 2))
        return
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=max(0.2, wait_sec / 2))
    except Exception:
        pass


def atomic_write_text_retry(target: str | Path, content: str, *, retries: int = 5) -> None:
    """防线 5：Windows 杀软/索引临时锁退避重试原子写入。"""
    dst = Path(target)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
    tmp.write_text(content, encoding="utf-8")
    last_err: Exception | None = None
    for attempt in range(max(1, retries)):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.05 * (attempt + 1))
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    if last_err is not None:
        raise last_err


def resolve_safe_realpath(target_path: str | Path, *, root_dir: str | Path | None = None) -> tuple[Path, bool]:
    """防线 6b：逐级解析路径（抓悬空 symlink 逃逸），返回 `(规范化路径, 是否位于 root_dir 之内)`。"""
    raw = Path(target_path)
    abs_p = raw if raw.is_absolute() else (Path(root_dir or os.getcwd()) / raw)
    parts: list[str] = []
    cur = abs_p
    resolved: Path | None = None
    while True:
        if cur.exists() or cur.is_symlink():
            real_cur = Path(os.path.realpath(cur))
            resolved = real_cur.joinpath(*reversed(parts)) if parts else real_cur
            break
        parent = cur.parent
        if parent == cur:
            resolved = Path(os.path.normpath(str(abs_p)))
            break
        parts.append(cur.name)
        cur = parent
    assert resolved is not None
    if root_dir is None:
        return resolved, True
    root_real = Path(os.path.realpath(str(root_dir)))
    try:
        resolved.relative_to(root_real)
        return resolved, True
    except ValueError:
        if os.name == "nt":
            r_s = str(resolved).lower()
            b_s = str(root_real).lower()
            return resolved, (r_s == b_s or r_s.startswith(b_s + os.sep))
        return resolved, False


def create_hidden_git_snapshot(worktree_dir: str | Path, node_id: str, *, label: str = "pre_handoff") -> dict[str, Any]:
    """防线 6a：将工作树完整状态写入隐藏 Git Ref (`refs/greatwall/snap/<node>/<ts>`)，绝不污染 HEAD。"""
    wt = Path(os.path.realpath(str(worktree_dir)))
    if not (wt / ".git").exists():
        return {"ok": False, "skipped": True, "reason": "not_a_git_repo"}
    safe_node = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(node_id or "node"))
    safe_label = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(label or "snap"))
    ref_name = f"refs/greatwall/snap/{safe_node}/{safe_label}_{int(time.time())}"
    tmp_index = wt / ".git" / f"gw_snap_index_{os.getpid()}"
    env = build_hardened_env(overrides={"GIT_INDEX_FILE": str(tmp_index)})
    try:
        # 1. 将全部工作树文件写入临时索引，不改动真实 .git/index 与 HEAD
        r_add = subprocess.run(["git", "add", "-A"], cwd=str(wt), env=env, capture_output=True, text=True, timeout=20, check=False)
        if r_add.returncode != 0:
            return {"ok": False, "reason": f"git_add_failed: {r_add.stderr.strip()}"}
        r_tree = subprocess.run(["git", "write-tree"], cwd=str(wt), env=env, capture_output=True, text=True, timeout=15, check=False)
        if r_tree.returncode != 0 or not r_tree.stdout.strip():
            return {"ok": False, "reason": f"write_tree_failed: {r_tree.stderr.strip()}"}
        tree_sha = r_tree.stdout.strip()
        r_head = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=str(wt), capture_output=True, text=True, timeout=10, check=False)
        commit_cmd = ["git", "commit-tree", tree_sha, "-m", f"greatwall snapshot {safe_node} ({safe_label})"]
        if r_head.returncode == 0 and r_head.stdout.strip():
            commit_cmd.extend(["-p", r_head.stdout.strip()])
        r_commit = subprocess.run(commit_cmd, cwd=str(wt), env=env, capture_output=True, text=True, timeout=15, check=False)
        if r_commit.returncode != 0 or not r_commit.stdout.strip():
            return {"ok": False, "reason": f"commit_tree_failed: {r_commit.stderr.strip()}"}
        commit_sha = r_commit.stdout.strip()
        r_ref = subprocess.run(["git", "update-ref", ref_name, commit_sha], cwd=str(wt), capture_output=True, text=True, timeout=10, check=False)
        if r_ref.returncode != 0:
            return {"ok": False, "reason": f"update_ref_failed: {r_ref.stderr.strip()}"}
        return {"ok": True, "ref": ref_name, "commit_sha": commit_sha, "tree_sha": tree_sha}
    finally:
        try:
            tmp_index.unlink(missing_ok=True)
        except OSError:
            pass


class SleepAwareDeadline:
    """防线 4：OS 合盖休眠漂移检测与超时自动顺延（wall clock 跳跃 > monotonic + 15s 即识别休眠并顺延）。"""

    def __init__(
        self,
        timeout_sec: float,
        *,
        sleep_drift_threshold_sec: float = 15.0,
        mono_fn: Any = time.monotonic,
        wall_fn: Any = time.time,
    ) -> None:
        self._mono = mono_fn
        self._wall = wall_fn
        self._threshold = max(2.0, float(sleep_drift_threshold_sec))
        self._last_mono = float(self._mono())
        self._last_wall = float(self._wall())
        self._deadline_mono = self._last_mono + max(0.1, float(timeout_sec))
        self.total_sleep_extended_sec: float = 0.0

    def remaining_sec(self) -> float:
        now_mono = float(self._mono())
        now_wall = float(self._wall())
        d_mono = max(0.0, now_mono - self._last_mono)
        d_wall = max(0.0, now_wall - self._last_wall)
        drift = d_wall - d_mono
        if drift > self._threshold:
            # 检测到 OS 挂起/合盖休眠，将超时截止线顺延 drift 秒，杜绝误判活跃探索者超时崩溃
            self._deadline_mono += drift
            self.total_sleep_extended_sec += drift
        self._last_mono = now_mono
        self._last_wall = now_wall
        return self._deadline_mono - now_mono

    def expired(self) -> bool:
        return self.remaining_sec() <= 0.0


class IncrementalJsonLineBuffer:
    """防线 7：原始字节级增量 NDJSON 缓冲，防大包阻塞与 UTF-8 多字节汉字/Emoji 跨 chunk 劈裂。"""

    def __init__(self, *, max_line_bytes: int = 16 * 1024 * 1024) -> None:
        self._buf = bytearray()
        self._max_line_bytes = max(4096, int(max_line_bytes))

    def feed(self, chunk: bytes) -> list[dict[str, Any]]:
        if not chunk:
            return []
        self._buf.extend(chunk)
        messages: list[dict[str, Any]] = []
        while True:
            nl = self._buf.find(b"\n")
            if nl < 0:
                if len(self._buf) > self._max_line_bytes:
                    self._buf.clear()
                    raise ValueError(f"单行 JSON-RPC 超过 {self._max_line_bytes} 字节安全上限")
                break
            raw_line = bytes(self._buf[:nl]).strip()
            del self._buf[: nl + 1]
            if not raw_line:
                continue
            text = raw_line.decode("utf-8", errors="replace")
            try:
                parsed = json.loads(text)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                messages.append(parsed)
        return messages


class OrphanProcessLedger:
    """防线 3：持久记录派生子进程 `(pid, started_wall, harness, session_id)`，启动回收前防 PID 复用误杀。"""

    def __init__(self, ledger_path: str | Path) -> None:
        self._path = Path(ledger_path)

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self._path.is_file():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save(self, entries: dict[str, dict[str, Any]]) -> None:
        atomic_write_text_retry(self._path, json.dumps(entries, ensure_ascii=False, indent=2))

    def register(self, *, pid: int, harness: str, session_id: str, cmd_hint: str = "") -> None:
        entries = self._load()
        entries[str(int(pid))] = {
            "pid": int(pid),
            "harness": str(harness),
            "session_id": str(session_id),
            "cmd_hint": redact_sensitive_text(cmd_hint)[:160],
            "started_wall": time.time(),
        }
        self._save(entries)

    def unregister(self, pid: int) -> None:
        entries = self._load()
        if str(int(pid)) in entries:
            entries.pop(str(int(pid)), None)
            self._save(entries)

    def list_entries(self) -> list[dict[str, Any]]:
        return list(self._load().values())


_RO_SHELL_WRAPPER_RE = re.compile(
    r'^(?:["\']?[^"\'\s]*(?:pwsh|powershell)(?:\.exe)?["\']?\s+(?:-(?:noprofile|noninteractive|nologo)\s+)*-(?:command|c)\s+'
    r'|["\']?[^"\'\s]*cmd(?:\.exe)?["\']?\s+/c\s+'
    r'|["\']?[^"\'\s]*(?:bash|sh|zsh)["\']?\s+-(?:l?c)\s+)'
    r'(?P<inner>.+)$',
    re.IGNORECASE | re.DOTALL,
)
_RO_SHELL_META_FORBIDDEN_RE = re.compile(r"(?is)([>]|\$\(|`|&(?![&])|\bsed\s+-i\b|--pre\b|-exec\b|\bgit\s+-c\b)")
_RO_SHELL_ALLOWED_HEAD_RE = re.compile(
    r"(?i)^(?:get-content|gc|cat|type|head|tail|more|get-childitem|gci|ls|dir|select-string|sls|rg|grep|findstr|wc|pwd|get-location|sort|select-object|measure-object|format-table|git\s+(?:status|log|diff|show|branch|rev-parse)|read\s+file|list\s+(?:files|dir|directory)|search\s+files)\b"
)


def _unwrap_shell_launcher(command: str) -> str:
    """剥离 Codex/ACP 包装的 pwsh.exe -Command / cmd /c / bash -lc 外层壳，还原内部真实命令串。"""
    txt = str(command or "").strip()
    m = _RO_SHELL_WRAPPER_RE.match(txt)
    if not m:
        return txt
    inner = m.group("inner").strip()
    if len(inner) >= 2 and inner[0] == inner[-1] and inner[0] in ('"', "'"):
        q = inner[0]
        inner = inner[1:-1]
        if q == '"':
            inner = inner.replace('\\"', '"')
    return inner.strip()


def is_safe_readonly_shell_command(command: str) -> bool:
    """判断命令是否为纯只读本地查阅（供无原生 read_file 工具的 Codex 在 OS 级 read-only 沙箱下安全放行）。"""
    txt = _unwrap_shell_launcher(command)
    if not txt or _RO_SHELL_META_FORBIDDEN_RE.search(txt):
        return False
    # 逐段校验：按分号/换行/管道/&& 拆分，每一段头部必须命中只读白名单命令，绝不放行任何写/执行命令或重定向
    segments = [seg.strip() for seg in re.split(r"(?:[\r\n;]+|&&|\|)", txt) if seg.strip()]
    if not segments:
        return False
    return all(bool(_RO_SHELL_ALLOWED_HEAD_RE.match(seg)) for seg in segments)
