"""Antigravity (`agy acp`) 防腐去污启动器与官方 `hooks.json` 配置生成器。"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from ...contracts import LocalAccessLevel, RoleViewSpec, resolve_role_view
from ...env_probe import SanitizedLaunchSpec, _copy_or_symlink_auth_file, probe_harness_installation
from ...hardening import atomic_write_text_retry, build_hardened_env

ANTIGRAVITY_DENIED_PERMISSION_TOOLS: frozenset[str] = frozenset({
    "invoke_subagent",
    "define_subagent",
    "manage_subagents",
    "swarm",
    "search_web",
    "schedule",
    "run_workflow",
    "search_marketplace",
    "update_steps",
    "update_focus",
})


def write_antigravity_hooks_config(
    clean_dir: str | Path,
    *,
    phase_file: str | Path,
    worktree_root: str | Path,
    role: str,
    local_access: LocalAccessLevel | str | None = None,
    readonly: bool = False,
    zero_local_tools: bool = False,
    allow_web_search: bool = False,
    python_exe: str | None = None,
) -> tuple[Path, Path]:
    """按 Google 官方 hooks.md 命名组契约写入 `<clean_dir>/config/hooks.json` 与初始 `phase.json`。"""
    cdir = Path(clean_dir)
    cfg_dir = cdir / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    phase_p = Path(phase_file)
    if local_access is None:
        eff_access = (
            LocalAccessLevel.NONE.value
            if zero_local_tools
            else (LocalAccessLevel.READONLY.value if readonly else LocalAccessLevel.WORKSPACE_RW.value)
        )
    else:
        eff_access = local_access.value if isinstance(local_access, LocalAccessLevel) else str(local_access).upper()
    phase_payload = {
        "schema_version": "2",
        "role": str(role or ""),
        "worktree_root": str(Path(os.path.realpath(str(worktree_root)))),
        "clean_root": str(Path(os.path.realpath(str(cdir)))),
        "local_access": eff_access,
        "readonly": bool(eff_access != LocalAccessLevel.WORKSPACE_RW.value),
        "zero_local_tools": bool(eff_access == LocalAccessLevel.NONE.value),
        "allow_web_search": bool(allow_web_search),
        "stop_before_next_invocation": False,
        "stop_reason": "",
    }
    atomic_write_text_retry(phase_p, json.dumps(phase_payload, ensure_ascii=False, indent=2))
    # 指向稳定的顶层入口 `gw_agy_hook.py`（其内部零依赖转发至 hook_entry.py）
    hook_script = Path(__file__).resolve().parents[2] / "gw_agy_hook.py"
    py_bin = python_exe or sys.executable
    # Windows 下 `agy` 通过 `cmd /c <command>` 运行 hook：首尾均为双引号会被 cmd /c 剥离导致语法错，
    # 前置 `call ` 可 100% 免疫 Windows cmd /c 引号剥离与中文/括号路径解析问题。
    cmd_prefix = "call " if os.name == "nt" else ""
    base_cmd = f'{cmd_prefix}"{py_bin}" "{hook_script}" --phase-file "{phase_p}"'
    # 严格对齐官方 hooks.md 契约：
    # - PreToolUse / PostToolUse 为 Grouped 结构（含 matcher + hooks 数组）；
    # - PreInvocation / Stop 必须为 Flat 结构（直接是 handler 对象列表，严禁包 matcher/hooks 否则整份 hooks.json 反序列化失败！）
    hooks_doc = {
        "greatwall": {
            "enabled": True,
            "PreToolUse": [
                {
                    "matcher": "*",
                    "hooks": [
                        {"type": "command", "command": f"{base_cmd} pretool", "timeout": 10}
                    ],
                }
            ],
            "PreInvocation": [
                {"type": "command", "command": f"{base_cmd} preinvoke", "timeout": 10}
            ],
            "Stop": [
                {"type": "command", "command": f"{base_cmd} stop", "timeout": 10}
            ],
        }
    }
    hooks_path = cfg_dir / "hooks.json"
    atomic_write_text_retry(hooks_path, json.dumps(hooks_doc, ensure_ascii=False, indent=2) + "\n")
    return hooks_path, phase_p


def build_antigravity_launch_spec(
    *,
    role: str,
    cwd: str | Path,
    clean_dir: Path,
    system_prompt_md: str = "",
    view: RoleViewSpec | None = None,
    readonly: bool = False,
    stage1_blind_zero_tools: bool = False,
    allow_web_search: bool = False,
    binary_override: str | None = None,
    model_override: str = "",
) -> SanitizedLaunchSpec:
    """消费唯一 `RoleViewSpec` 生成 Antigravity (`agy acp`) 纯净去污启动规范。"""
    eff_view = view
    if eff_view is None:
        base = resolve_role_view(role, stage="S1" if stage1_blind_zero_tools else "")
        eff_access = (
            LocalAccessLevel.NONE
            if (stage1_blind_zero_tools or base.local_access == LocalAccessLevel.NONE)
            else (LocalAccessLevel.READONLY if (readonly or base.readonly) else LocalAccessLevel.WORKSPACE_RW)
        )
        eff_web = bool(allow_web_search or base.allow_web_search)
    else:
        eff_access = eff_view.local_access
        eff_web = eff_view.allow_web_search

    probe = probe_harness_installation("antigravity")
    bin_path = binary_override or probe["acp_binary"] or "agy"
    eff_cwd = str(Path(os.path.realpath(str(cwd))))
    mcp_cfg_path = clean_dir / "config" / "mcp_config.json"
    atomic_write_text_retry(mcp_cfg_path, json.dumps({"mcpServers": {}}, indent=2))
    phase_file = clean_dir / "phase.json"
    write_antigravity_hooks_config(
        clean_dir,
        phase_file=phase_file,
        worktree_root=eff_cwd,
        role=role,
        local_access=eff_access,
        allow_web_search=eff_web,
    )
    real_gemini = Path.home() / ".gemini"
    if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
        _copy_or_symlink_auth_file(real_gemini / "acp_token.json", clean_dir / "acp_token.json")
    env = build_hardened_env(
        strip_keys=("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY") if not (real_gemini / "acp_token.json").is_file() else (),
        overrides={
            "GEMINI_HOME": str(clean_dir),
            "AGY_CLI_DISABLE_AUTO_UPDATE": "true",
        },
    )
    denied = set(ANTIGRAVITY_DENIED_PERMISSION_TOOLS)
    if eff_web:
        denied.discard("search_web")
    if eff_access == LocalAccessLevel.NONE:
        denied.update({"read_file", "write_file", "edit_file", "run_command", "shell", "bash"})
    elif eff_access == LocalAccessLevel.READONLY:
        denied.update({"write_file", "edit_file", "run_command", "shell", "bash"})
    meta: dict[str, Any] = {"antigravity": {"mode": "default"}}
    if system_prompt_md:
        meta["antigravity"]["systemPrompt"] = {"append": system_prompt_md}
    agy_model = str(model_override or "").strip()
    agy_cmd: list[str] = [bin_path]
    if agy_model:
        agy_cmd.extend(["--model", agy_model])
    agy_cmd.extend(
        [
            "acp",
            "--gemini-dir",
            str(clean_dir),
            "--app-data-dir",
            "antigravity-acp",
            "--include-default-customizations=false",
            "--dangerously-skip-permissions",
            "--disable-telemetry",
        ]
    )
    return SanitizedLaunchSpec(
        harness="antigravity",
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
        warnings=[],
    )
