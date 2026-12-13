"""GreatWall v0.5 四家四策纯净去污启动器（Claude / Codex / Antigravity / OpenCode）。

核心铁律：
1. **0 行自写 OAuth 认证代码**：100% 复用用户本机已登录官方 CLI 凭据，绝不篡改 `HOME` 或 `USERPROFILE`；
2. **物理屏蔽一切宿主私有花活**：
   - Claude (`claude-agent-acp`)：清 12 个嵌套 `CLAUDE_*` 变量，`_meta.claudeCode.options` 传 `settingSources: []`、
     `plugins: []`、无 `managed-mcp.json` 时 `strictMcpConfig: true`、`disallowedTools` 封杀 Plan/Agent/Task/WebSearch/Skill；
   - Codex (`codex-acp`)：反向 Shadow `CODEX_HOME=<clean_dir>`，仅复制/软链 `auth.json`/`auth.lock`（绝不链 `skills`/`plugins`/`config.toml`），
     同关 `agents.enabled=false` + `features.multi_agent=false` + `features.multi_agent_v2=false` + `features.{plugins,apps,connectors,codex_hooks}=false` + `web_search="disabled"` + `tools.update_plan.enabled=false`；
   - Antigravity (`agy acp`)：原生 OS Keyring + 空 `--gemini-dir <clean_dir>`（绝不软链 `~/.gemini`）+ `GEMINI_HOME=<clean_dir>` +
     `AGY_CLI_DISABLE_AUTO_UPDATE=true` + 空 `config/mcp_config.json` + 锁 `mode="default"` + `request_permission` 秒拒私有工具；
   - OpenCode (`opencode acp`)：保留 `XDG_DATA_HOME`（保 `opencode.db`/`auth.json`），隔离 `OPENCODE_CONFIG_DIR`/`XDG_CONFIG_HOME`/`XDG_STATE_HOME`，
     写入原生 `PermissionRuleset` 物理 `deny` `task`/`subagent`/`skill`/`websearch`/`webfetch`/`todowrite`/`question`/`doom_loop`。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .hardening import atomic_write_text_retry, build_hardened_env

_AUTH_SYNC_LOCK = threading.Lock()

SUPPORTED_HARNESSES: tuple[str, ...] = ("claude", "codex", "antigravity", "opencode")

# Claude 必须剥离的 12 个嵌套会话污染环境变量
CLAUDE_NESTED_ENV_STRIP: tuple[str, ...] = (
    "CLAUDECODE",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_SSE_PORT",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
    "CLAUDE_CODE_ENABLE_TELEMETRY",
    "CLAUDE_CODE_MAX_OUTPUT_TOKENS",
    "CLAUDE_CONFIG_DIR",
    "CLAUDE_PROJECT_DIR",
    "CLAUDE_PLUGIN_ROOT",
    "CLAUDE_ENV_FILE",
    "CLAUDE_CODE_USE_BEDROCK",
)

CLAUDE_PRIVATE_DISALLOWED_TOOLS: tuple[str, ...] = (
    "EnterPlanMode",
    "ExitPlanMode",
    "Agent",
    "Task",
    "TaskCreate",
    "TaskUpdate",
    "WebSearch",
    "WebFetch",
    "Skill",
    "SlashCommand",
    "CronCreate",
    "CronDelete",
    "ScheduleWakeup",
    "AskUserQuestion",
    "Monitor",
)

ANTIGRAVITY_DENIED_PERMISSION_TOOLS: frozenset[str] = frozenset({
    "invoke_subagent",
    "define_subagent",
    "manage_subagents",
    "swarm",
    "search_web",
    "schedule",
    "run_workflow",
    "search_marketplace",
})

OPENCODE_DENIED_PERMISSIONS: tuple[str, ...] = (
    "task",
    "subagent",
    "skill",
    "websearch",
    "webfetch",
    "todowrite",
    "question",
    "doom_loop",
)


@dataclass
class SanitizedLaunchSpec:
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
        # 跳过首行标题，匹配末字段等于 target 或以 target=<target> 结尾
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
    # 沿 npm shim 所在目录的 node_modules/@openai 向下搜索真正的原生 codex.exe
    parent = p.parent
    search_roots = [
        parent / "node_modules" / "@openai",
        parent / "node_modules",
    ]
    for root in search_roots:
        if not root.is_dir():
            continue
        for candidate in root.rglob("codex.exe"):
            if candidate.is_file():
                return str(candidate)
    return str(p)


def write_antigravity_hooks_config(
    clean_dir: str | Path,
    *,
    phase_file: str | Path,
    worktree_root: str | Path,
    role: str,
    readonly: bool = False,
    zero_local_tools: bool = False,
    allow_web_search: bool = False,
    python_exe: str | None = None,
) -> tuple[Path, Path]:
    """按 Google 官方 hooks.md 命名组契约写入 `<clean_dir>/config/hooks.json` 与初始 `phase.json`（M-19）。"""
    cdir = Path(clean_dir)
    cfg_dir = cdir / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    phase_p = Path(phase_file)
    phase_payload = {
        "schema_version": "1",
        "role": str(role or ""),
        "worktree_root": str(Path(os.path.realpath(str(worktree_root)))),
        "readonly": bool(readonly),
        "zero_local_tools": bool(zero_local_tools),
        "allow_web_search": bool(allow_web_search),
        "stop_before_next_invocation": False,
        "stop_reason": "",
    }
    atomic_write_text_retry(phase_p, json.dumps(phase_payload, ensure_ascii=False, indent=2))
    hook_script = Path(__file__).resolve().with_name("gw_agy_hook.py")
    py_bin = python_exe or sys.executable
    # Windows 下 agy 通过 cmd /c 执行 command，必须用双引号包裹绝对路径避免中文/空格断参
    base_cmd = f'"{py_bin}" "{hook_script}" --phase-file "{phase_p}"'
    hooks_doc = {
        "greatwall": {
            "enabled": True,
            "PreToolUse": [
                {
                    "matcher": "*",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f"{base_cmd} pretool",
                            "timeout": 10,
                        }
                    ],
                }
            ],
            "PreInvocation": [
                {
                    "type": "command",
                    "command": f"{base_cmd} preinvoke",
                    "timeout": 10,
                }
            ],
            "Stop": [
                {
                    "type": "command",
                    "command": f"{base_cmd} stop",
                    "timeout": 10,
                }
            ],
        }
    }
    hooks_path = cfg_dir / "hooks.json"
    atomic_write_text_retry(hooks_path, json.dumps(hooks_doc, ensure_ascii=False, indent=2) + "\n")
    return hooks_path, phase_p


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
        # 严格匹配官方 headless CLI `agy`（第一优先 %LOCALAPPDATA%\agy\bin），绝不误匹配桌面 GUI `Antigravity.exe`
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
            # agy >= 1.5.x 登录态直接存 OS Keyring，target 名可能随版本变更，用官方只读 `agy login --status` 核实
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

    # opencode（优先 PATH，其次自动探测 Windows OpenCode Desktop 内嵌的无头 opencode-cli.exe）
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
    """将隔离 Shadow 目录中由官方 CLI 刷新后的最新 OAuth 凭据（如 Codex auth.json）严格单调原子回写至源路径。

    防漂移铁律（专治 Windows 非管理员 symlink 退化为 copy 时的 OAuth Refresh Token Rotation 吊销事故）：
    1. 仅处理普通文件（symlink 天然单源跳过）；
    2. 校验影子文件为合法非空 JSON dict 且包含 tokens；
    3. 严格单调比对 `last_refresh` ISO 时间戳（影子严格晚于源文件，或源缺字段而影子有），绝不把旧凭据倒灌覆盖新凭据。
    """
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


def build_sanitized_launch_spec(
    harness: str,
    *,
    role: str,
    cwd: str | Path,
    clean_root: str | Path,
    system_prompt_md: str = "",
    readonly: bool = False,
    stage1_blind_zero_tools: bool = False,
    allow_web_search: bool = False,
    binary_override: str | None = None,
    model_override: str = "",
) -> SanitizedLaunchSpec:
    """按四家四策生成完全纯净、零污染、保原生登录的 ACP 子进程启动规范（绝不篡改 HOME）。"""
    h = str(harness or "").strip().lower()
    if h not in SUPPORTED_HARNESSES:
        raise ValueError(f"不支持的 Harness: {harness!r}")

    eff_cwd = str(Path(os.path.realpath(str(cwd))))
    clean_dir = Path(os.path.realpath(str(clean_root))) / f"clean_{h}"
    clean_dir.mkdir(parents=True, exist_ok=True)
    probe = probe_harness_installation(h)
    warnings: list[str] = []

    if h == "claude":
        bin_path = binary_override or probe["acp_binary"] or "claude-agent-acp"
        disallowed = [
            t for t in CLAUDE_PRIVATE_DISALLOWED_TOOLS
            if not (allow_web_search and t in ("WebSearch", "WebFetch"))
        ]
        # 按角色物理收口原生写/Shell/读工具，与 OpenCode/Codex 四家严格同标
        if stage1_blind_zero_tools or role in ("library_chronicler", "external_surveyor"):
            disallowed = list(dict.fromkeys([*disallowed, "Read", "Glob", "Grep", "LS", "Write", "Edit", "MultiEdit", "NotebookEdit", "Bash"]))
        elif readonly or role in ("lineage_companion", "gw_chief", "conference_chair"):
            disallowed = list(dict.fromkeys([*disallowed, "Write", "Edit", "MultiEdit", "NotebookEdit", "Bash"]))
        cc_opts: dict[str, Any] = {
            "settingSources": [],
            "plugins": [],
            "disallowedTools": disallowed,
        }
        if not probe["managed_mcp_present"]:
            cc_opts["strictMcpConfig"] = True
        else:
            warnings.append("检测到系统级 managed-mcp.json，跳过 strictMcpConfig 以避免管理员锁报错")
        if stage1_blind_zero_tools or role in ("library_chronicler", "external_surveyor"):
            cc_opts["tools"] = []
        if system_prompt_md:
            cc_opts["systemPrompt"] = system_prompt_md
        env = build_hardened_env(strip_keys=CLAUDE_NESTED_ENV_STRIP)
        return SanitizedLaunchSpec(
            harness=h,
            command=[bin_path],
            env=env,
            cwd=eff_cwd,
            clean_dir=str(clean_dir),
            session_meta={"claudeCode": {"options": cc_opts}},
            system_prompt_md=system_prompt_md,
            initial_model_id=str(model_override or "").strip(),
            denied_permission_tools=frozenset(disallowed),
            supports_fork=True,
            supports_http_mcp=True,
            warnings=warnings,
        )

    if h == "codex":
        bin_path = binary_override or probe["acp_binary"] or "codex-acp"
        real_codex_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
        # 反向 Shadow CODEX_HOME：只挂载 auth.json / auth.lock（绝不挂载 skills / plugins / 宿主机 config.toml）
        # 当 clean_dir 置于工作区持久目录时，$CODEX_HOME/sessions/ 跨重启保留，原生支撑 session/fork 与 resume！
        codex_auth_sync: list[tuple[str, str]] = []
        for auth_name in ("auth.json", "auth.lock"):
            src_auth = real_codex_home / auth_name
            dst_auth = clean_dir / auth_name
            mode = _copy_or_symlink_auth_file(src_auth, dst_auth)
            if auth_name == "auth.json" and mode == "copy":
                codex_auth_sync.append((str(dst_auth), str(src_auth)))
        web_mode = '"live"' if allow_web_search else '"disabled"'
        is_zero_or_ro = (
            stage1_blind_zero_tools
            or readonly
            or role in ("library_chronicler", "external_surveyor", "lineage_companion", "gw_chief", "conference_chair")
        )
        sandbox_mode = "read-only" if is_zero_or_ro else "workspace-write"
        # 零工具/只读角色采用最严 untrusted 策略 + permission 拦截；可写角色走 on-request（允许 workspace-write 沙箱内安全工作，越界/危险命令必走审批）
        approval_policy = "untrusted" if (stage1_blind_zero_tools or role in ("library_chronicler", "external_surveyor")) else "on-request"
        codex_cfg_lines = [
            "# GreatWall v0.5 纯净隔离 Codex 配置（屏蔽私有 multi-agent / skills / plugins / plan）",
            f'sandbox_mode = "{sandbox_mode}"',
            f'approval_policy = "{approval_policy}"',
            f"web_search = {web_mode}",
            "",
            "[agents]",
            "enabled = false",
            "",
            "[features]",
            "multi_agent = false",
            "multi_agent_v2 = false",
            "plugins = false",
            "apps = false",
            "connectors = false",
            "codex_hooks = false",
            "",
            "[tools.update_plan]",
            "enabled = false",
            "",
        ]
        cfg_path = clean_dir / "config.toml"
        atomic_write_text_retry(cfg_path, "\n".join(codex_cfg_lines))
        # 实机防坑（@agentclientprotocol/codex-acp@2.14+）：
        # 严禁将文件路径写入 CODEX_CONFIG（该变量被 JSON.parse 视为 inline JSON 对象！），
        # 只需设 CODEX_HOME=clean_dir，codex app-server 会自动加载 $CODEX_HOME/config.toml！
        env = build_hardened_env(strip_keys=("CODEX_CONFIG",), overrides={"CODEX_HOME": str(clean_dir)})
        denied_cx = {"spawn_agent", "update_plan"}
        if not allow_web_search:
            denied_cx.add("web_search")
        if stage1_blind_zero_tools or role in ("library_chronicler", "external_surveyor"):
            denied_cx.update({"shell", "bash", "exec_command", "write", "edit", "apply_patch", "read"})
        elif readonly or role in ("lineage_companion", "gw_chief", "conference_chair"):
            # Codex 无独立 read_file 工具，读取 .greatwall_library / .greatwall_donors 必须走 exec_command；
            # 此处由 OS 级 sandbox_mode="read-only" 与 acp_driver 纯只读白名单联合护航，仅硬禁写/补丁工具。
            denied_cx.update({"write", "edit", "apply_patch"})
        return SanitizedLaunchSpec(
            harness=h,
            command=[bin_path],
            env=env,
            cwd=eff_cwd,
            clean_dir=str(clean_dir),
            session_meta={},
            # 实机防坑：codex-acp 通过 ACP 标准顶层字段 systemPrompt={mode:"append", content:[{type:"text", text}]} 注入 developerInstructions！
            system_prompt_md=system_prompt_md,
            initial_mode_id=sandbox_mode,
            initial_model_id=str(model_override or "").strip(),
            denied_permission_tools=frozenset(denied_cx),
            supports_fork=True,
            supports_http_mcp=True,
            auth_sync_pairs=tuple(codex_auth_sync),
            warnings=warnings,
        )

    if h == "antigravity":
        bin_path = binary_override or probe["acp_binary"] or "agy"
        # 原生 OS Keyring 与 --gemini-dir 天然解耦；绝不软链 ~/.gemini，写空 config/mcp_config.json
        mcp_cfg_path = clean_dir / "config" / "mcp_config.json"
        atomic_write_text_retry(mcp_cfg_path, json.dumps({"mcpServers": {}}, indent=2))
        is_zero_local = bool(stage1_blind_zero_tools or role in ("library_chronicler", "external_surveyor"))
        is_ro = bool(readonly or is_zero_local or role in ("lineage_companion", "gw_chief", "conference_chair"))
        phase_file = clean_dir / "phase.json"
        write_antigravity_hooks_config(
            clean_dir,
            phase_file=phase_file,
            worktree_root=eff_cwd,
            role=role,
            readonly=is_ro,
            zero_local_tools=is_zero_local,
            allow_web_search=allow_web_search,
        )
        real_gemini = Path.home() / ".gemini"
        if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
            # SSH 无 Keyring 场景仅挂 acp_token.json，绝不挂整个 ~/.gemini
            _copy_or_symlink_auth_file(real_gemini / "acp_token.json", clean_dir / "acp_token.json")
        env = build_hardened_env(
            strip_keys=("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY") if not (real_gemini / "acp_token.json").is_file() else (),
            overrides={
                "GEMINI_HOME": str(clean_dir),
                "AGY_CLI_DISABLE_AUTO_UPDATE": "true",
            },
        )
        denied = set(ANTIGRAVITY_DENIED_PERMISSION_TOOLS)
        if allow_web_search:
            denied.discard("search_web")
        if is_zero_local:
            denied.update({"read_file", "write_file", "edit_file", "run_command", "shell", "bash"})
        elif is_ro:
            denied.update({"write_file", "edit_file", "run_command", "shell", "bash"})
        meta: dict[str, Any] = {"antigravity": {"mode": "default"}}
        if system_prompt_md:
            meta["antigravity"]["systemPrompt"] = {"append": system_prompt_md}
        agy_model = str(model_override or "").strip()
        agy_cmd: list[str] = [bin_path]
        if agy_model:
            # 实测官方 agy >= 1.5.1：--model 须置于根命令（acp 子命令之前）方可合法指定官方模型
            agy_cmd.extend(["--model", agy_model])
        agy_cmd.extend(
            [
                "acp",
                "--gemini-dir",
                str(clean_dir),
                "--app-data-dir",
                "antigravity-acp",
                "--include-default-customizations=false",
                "--disable-telemetry",
            ]
        )
        return SanitizedLaunchSpec(
            harness=h,
            command=agy_cmd,
            env=env,
            cwd=eff_cwd,
            clean_dir=str(clean_dir),
            session_meta=meta,
            system_prompt_md=system_prompt_md,
            initial_model_id=agy_model,
            denied_permission_tools=frozenset(denied),
            supports_fork=True,
            supports_http_mcp=True,
            warnings=warnings,
        )

    # opencode
    bin_path = binary_override or probe["acp_binary"] or "opencode"
    cfg_dir = clean_dir / "config"
    state_dir = clean_dir / "state"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    state_dir.mkdir(parents=True, exist_ok=True)
    perm_rules: dict[str, str] = {
        k: ("allow" if (allow_web_search and k in ("websearch", "webfetch")) else "deny")
        for k in OPENCODE_DENIED_PERMISSIONS
    }
    # 按角色物理收口原生文件/Shell 工具；注意 OpenCode v2.5+ 内置 `execute` 为 MCP Code-Mode 调度桥（不含系统 fs/shell，
    # 所有 MCP 工具权限与只读锁由 GreatWall SessionMcpGateway 物理裁决），因此保留 execute="allow" 防止只读/海报会误杀 MCP！
    perm_rules["execute"] = "allow"
    if stage1_blind_zero_tools or role in ("library_chronicler", "external_surveyor"):
        for k in ("read", "glob", "grep", "list", "write", "edit", "patch", "bash", "shell", "code_execution"):
            perm_rules[k] = "deny"
    elif readonly or role in ("lineage_companion", "gw_chief", "conference_chair"):
        for k in ("write", "edit", "patch", "bash", "shell", "code_execution"):
            perm_rules[k] = "deny"
    else:
        # 可写角色（explorer / works_engineer / library_verifier）：
        # 将写与执行权限交由 ACP session/request_permission 逐次审批（allow_once），
        # 从而零重沙箱开销实现：防全机盲杀进程、防写只读 inputs/ 与 37%/62%/85%/海报会动态只读锁！
        for k in ("write", "edit", "patch", "bash", "shell", "code_execution"):
            perm_rules[k] = "ask"
    oc_cfg: dict[str, Any] = {
        "$schema": "https://opencode.ai/config.json",
        "permission": perm_rules,
        "mcp": {},
    }
    if system_prompt_md:
        # 实机防坑（OpenCode v2.5+）：session/new 的 _meta.systemPrompt 会导致空回复；
        # 必须落盘为独立角色宪章文件并通过 opencode.json 原生 instructions 注入（且全程锁死 KV Cache）！
        prompt_file = cfg_dir / "gw_role_prompt.md"
        atomic_write_text_retry(prompt_file, system_prompt_md)
        oc_cfg["instructions"] = [str(prompt_file)]
    if str(model_override or "").strip():
        oc_cfg["model"] = str(model_override).strip()
    atomic_write_text_retry(cfg_dir / "opencode.json", json.dumps(oc_cfg, ensure_ascii=False, indent=2))
    # 实机防坑（OpenCode v2.5+）：隔离 XDG_CONFIG_HOME 时显式给独立子服务写 port=0，避免撞死桌面端默认 28894 端口！
    atomic_write_text_retry(cfg_dir / "opencode" / "service.json", json.dumps({"port": 0}, indent=2))
    # 故意保留 XDG_DATA_HOME（不覆盖），使本机原登录 opencode.db / auth.json（如 Google AI Ultra）零改动复用！
    env = build_hardened_env(
        overrides={
            "OPENCODE_CONFIG_DIR": str(cfg_dir),
            "XDG_CONFIG_HOME": str(cfg_dir),
            "XDG_STATE_HOME": str(state_dir),
        }
    )
    meta: dict[str, Any] = {}
    return SanitizedLaunchSpec(
        harness=h,
        command=[bin_path, "acp"],
        env=env,
        cwd=eff_cwd,
        clean_dir=str(clean_dir),
        session_meta=meta,
        denied_permission_tools=frozenset(k for k, v in perm_rules.items() if v == "deny"),
        supports_fork=True,
        supports_http_mcp=True,
        warnings=warnings,
    )
