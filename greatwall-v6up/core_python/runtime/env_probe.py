"""GreatWall v0.5 多 Harness 环境只读探测与凭证单调回写公共模块（零业务策略污染）。

职责严格收敛为两件事：
1. 只读探测本机四家官方 CLI 的安装路径、版本号与原生登录态（绝不篡改 HOME、绝不弹登录）；
2. 管理非管理员 Windows 场景下影子凭证（如 Codex `auth.json`）的单调原子回写。
四家各自的启动参数、黑名单与权限配置物理隔离于 `core_python/runtime/adapters/<harness>/sanitizer.py`。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .hardening import atomic_write_text_retry, build_hardened_env

_AUTH_SYNC_LOCK = threading.Lock()

SUPPORTED_HARNESSES: tuple[str, ...] = ("claude", "codex", "antigravity", "opencode")


@dataclass
class SanitizedLaunchSpec:
    """纯净去污后的单个 Harness 子进程启动规范。"""

    harness: str
    command: list[str]
    env: dict[str, str]
    cwd: str
    clean_dir: str
    session_meta: dict[str, Any] = field(default_factory=dict)
    system_prompt_md: str = ""
    initial_mode_id: str = ""
    initial_model_id: str = ""
    denied_permission_tools: frozenset[str] = field(default_factory=frozenset)
    supports_fork: bool = True
    supports_http_mcp: bool = True
    auth_sync_pairs: tuple[tuple[str, str], ...] = ()
    warnings: list[str] = field(default_factory=list)


def _find_executable(candidates: list[str], extra_dirs: list[Path] | None = None) -> str | None:
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found
    for d in extra_dirs or []:
        if not d.is_dir():
            continue
        for name in candidates:
            for suffix in ("", ".exe", ".cmd", ".ps1"):
                fp = d / f"{name}{suffix}"
                if fp.is_file():
                    return str(fp)
    return None


def _parse_semver(text: str) -> tuple[int, int, int]:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", str(text or ""))
    if not m:
        return (0, 0, 0)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _decode_win_bytes(raw: bytes | None) -> str:
    if not raw:
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gbk", errors="replace")


def _probe_cli_version(binary_path: str | None, *, timeout_sec: float = 5.0) -> str:
    if not binary_path:
        return ""
    try:
        kwargs: dict[str, Any] = {
            "capture_output": True,
            "timeout": timeout_sec,
            "check": False,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run([binary_path, "--version"], **kwargs)
        out = (_decode_win_bytes(res.stdout) or _decode_win_bytes(res.stderr)).strip()
        return out.splitlines()[0].strip() if out else ""
    except Exception:
        return ""


def _probe_windows_cmdkey_target(target: str) -> bool:
    """只读检查 Windows Credential Manager 目标是否存在（不解密、不弹窗，兼容简体中文 Windows GBK 输出）。"""
    if os.name != "nt":
        return False
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    cmdkey = Path(sys_root) / "System32" / "cmdkey.exe"
    if not cmdkey.is_file():
        return False
    try:
        res = subprocess.run(
            [str(cmdkey), f"/list:{target}"],
            capture_output=True,
            timeout=3.0,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode != 0:
            return False
        lines = [ln.strip() for ln in _decode_win_bytes(res.stdout).splitlines() if ln.strip()]
        for ln in lines[1:]:
            last_tok = ln.split()[-1]
            low = last_tok.lower()
            if "target=" in low:
                low = low.rsplit("target=", 1)[-1]
            if low == target.lower():
                return True
    except Exception:
        pass
    return False


def resolve_windows_native_codex(binary_path: str | None) -> str | None:
    """M-21：解包 Windows npm `codex.CMD` shim，定位底层原生 `codex.exe`，避免杀 .cmd 遗留孤儿进程。"""
    if not binary_path:
        return None
    p = Path(binary_path)
    if os.name != "nt" or p.suffix.lower() not in (".cmd", ".bat"):
        return str(p)
    parent = p.parent
    for root in (parent / "node_modules" / "@openai", parent / "node_modules"):
        if not root.is_dir():
            continue
        for candidate in root.rglob("codex.exe"):
            if candidate.is_file():
                return str(candidate)
    return str(p)


def _has_claude_managed_mcp() -> bool:
    candidates: list[Path] = []
    if os.name == "nt":
        prog_data = os.environ.get("ProgramData") or r"C:\ProgramData"
        candidates.append(Path(prog_data) / "ClaudeCode" / "managed-mcp.json")
    else:
        candidates.extend([
            Path("/Library/Application Support/ClaudeCode/managed-mcp.json"),
            Path("/etc/claude-code/managed-mcp.json"),
        ])
    return any(p.is_file() for p in candidates)


def _copy_or_symlink_auth_file(src: Path, dst: Path) -> str:
    """挂载凭据文件：优先原生 symlink，Windows 非管理员退回 copy2，返回 'symlink' | 'copy' | 'missing'。"""
    if not src.is_file():
        return "missing"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        try:
            dst.unlink()
        except OSError:
            pass
    try:
        os.symlink(src, dst)
        return "symlink"
    except OSError:
        shutil.copy2(src, dst)
        return "copy"


def sync_refreshed_auth_back(auth_sync_pairs: tuple[tuple[str, str], ...] | list[tuple[str, str]]) -> int:
    """将隔离 Shadow 目录中由官方 CLI 刷新后的最新 OAuth 凭据严格单调原子回写至源路径。"""
    synced = 0
    for shadow_raw, source_raw in auth_sync_pairs or ():
        shadow = Path(str(shadow_raw or ""))
        source = Path(str(source_raw or ""))
        if not shadow.is_file() or shadow.is_symlink() or not source_raw:
            continue
        with _AUTH_SYNC_LOCK:
            try:
                shadow_txt = shadow.read_text(encoding="utf-8")
                shadow_obj = json.loads(shadow_txt)
                if not isinstance(shadow_obj, dict) or not shadow_obj.get("tokens"):
                    continue
                sh_ts = str(shadow_obj.get("last_refresh") or "").strip()
                src_ts = ""
                if source.is_file():
                    try:
                        src_obj = json.loads(source.read_text(encoding="utf-8"))
                        if isinstance(src_obj, dict):
                            src_ts = str(src_obj.get("last_refresh") or "").strip()
                    except Exception:
                        src_ts = ""
                if sh_ts and (not src_ts or sh_ts > src_ts):
                    atomic_write_text_retry(source, shadow_txt)
                    synced += 1
            except Exception:
                continue
    return synced


def probe_harness_installation(harness: str) -> dict[str, Any]:
    """只读探测本机四家 Harness CLI 安装路径与已有官方登录态（零写入、零弹登录）。"""
    h = str(harness or "").strip().lower()
    if h not in SUPPORTED_HARNESSES:
        raise ValueError(f"不支持的 Harness: {harness!r}，仅支持 {SUPPORTED_HARNESSES}")
    home = Path.home()
    local_app = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
    appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
    common_node_dirs = [appdata / "npm", home / "nodejs", home / ".local" / "bin"]

    if h == "claude":
        acp_bin = _find_executable(["claude-agent-acp"], common_node_dirs)
        cli_bin = _find_executable(["claude"], [*common_node_dirs, home / ".claude" / "local"])
        auth_dir = home / ".claude"
        api_key_present = bool(str(os.environ.get("ANTHROPIC_API_KEY") or "").strip())
        return {
            "harness": h,
            "acp_binary": acp_bin,
            "cli_binary": cli_bin,
            "auth_dir": str(auth_dir),
            "auth_present": api_key_present,
            "api_key_present": api_key_present,
            "subscription_dir_present": auth_dir.is_dir(),
            "ready_for_acp": bool(acp_bin and api_key_present),
            "ready_for_native": bool(cli_bin and api_key_present),
            "managed_mcp_present": _has_claude_managed_mcp(),
            "install_hint": "设置显式 ANTHROPIC_API_KEY（M-18：严禁通过第三方编排器蹭个人 Claude Pro/Max 订阅 OAuth 防封号）",
        }

    if h == "codex":
        acp_bin = _find_executable(["codex-acp"], common_node_dirs)
        cli_bin = _find_executable(["codex"], common_node_dirs)
        native_cli_bin = resolve_windows_native_codex(cli_bin)
        cli_ver = _probe_cli_version(native_cli_bin or cli_bin)
        codex_home = Path(os.environ.get("CODEX_HOME") or (home / ".codex"))
        auth_file = codex_home / "auth.json"
        return {
            "harness": h,
            "acp_binary": acp_bin,
            "cli_binary": cli_bin,
            "native_cli_binary": native_cli_bin,
            "cli_version": cli_ver,
            "auth_dir": str(codex_home),
            "auth_present": auth_file.is_file() or codex_home.is_dir(),
            "auth_json_present": auth_file.is_file(),
            "ready_for_acp": bool(acp_bin),
            "ready_for_native": bool(native_cli_bin or cli_bin),
            "install_hint": "npm i -g @openai/codex && codex login（原生 app-server 无需额外安装 codex-acp 桥）",
        }

    if h == "antigravity":
        agy_dirs = [local_app / "agy" / "bin", local_app / "Antigravity" / "bin", *common_node_dirs]
        acp_bin = _find_executable(["agy"], agy_dirs)
        desktop_gui = _find_executable(["Antigravity"], [local_app / "Programs" / "Antigravity"])
        cli_ver = _probe_cli_version(acp_bin)
        ver_ok = _parse_semver(cli_ver) >= (1, 5, 1)
        gemini_dir = home / ".gemini"
        adc_ok = bool(
            str(os.environ.get("AGY_ADC_AUTH") or "").strip()
            and (
                not str(os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or "").strip()
                or Path(str(os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or "")).is_file()
            )
        )
        keyring_ok = _probe_windows_cmdkey_target("gemini:antigravity") if os.name == "nt" else gemini_dir.is_dir()
        auth_present = bool(adc_ok or keyring_ok or (gemini_dir / "acp_token.json").is_file())
        if not auth_present and acp_bin and ver_ok:
            try:
                _st = subprocess.run(
                    [acp_bin, "login", "--status"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=5.0,
                    env=build_hardened_env(strip_keys=("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY")),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                _out = f"{_st.stdout or ''} {_st.stderr or ''}".lower()
                if "signed in" in _out and "not signed in" not in _out:
                    auth_present = True
            except Exception:
                pass
        return {
            "harness": h,
            "acp_binary": acp_bin,
            "cli_binary": acp_bin,
            "cli_version": cli_ver,
            "version_ok": ver_ok,
            "desktop_gui_detected": bool(desktop_gui),
            "auth_dir": str(gemini_dir),
            "auth_present": auth_present,
            "ready_for_acp": bool(acp_bin and ver_ok and auth_present),
            "ready_for_native": bool(acp_bin and ver_ok and auth_present),
            "install_hint": "Windows PowerShell 运行: irm https://antigravity.google/cli/install.ps1 | iex && agy login（需 >= 1.5.1）",
        }

    # opencode
    oc_dirs = [
        home / ".opencode" / "bin",
        local_app / "Programs" / "ai.opencode.desktop" / "resources",
        local_app / "Programs" / "OpenCode" / "resources",
        *common_node_dirs,
    ]
    acp_bin = _find_executable(["opencode", "opencode-cli"], oc_dirs)
    cli_ver = _probe_cli_version(acp_bin)
    xdg_data = Path(os.environ.get("XDG_DATA_HOME") or (home / ".local" / "share"))
    oc_data = xdg_data / "opencode"
    auth_ok = oc_data.is_dir() and (
        (oc_data / "opencode.db").is_file() or (oc_data / "auth.json").is_file()
    )
    return {
        "harness": h,
        "acp_binary": acp_bin,
        "cli_binary": acp_bin,
        "cli_version": cli_ver,
        "auth_dir": str(oc_data),
        "auth_present": auth_ok,
        "ready_for_acp": bool(acp_bin),
        "ready_for_native": bool(acp_bin and auth_ok),
        "install_hint": "安装 opencode CLI（或 OpenCode Desktop）并执行 `opencode auth login`",
    }
