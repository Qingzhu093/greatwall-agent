"""GreatWall v0.5 四家去污启动聚合门面（实现已物理分家至 `env_probe.py` 与 `adapters/<harness>/sanitizer.py`）。"""

from __future__ import annotations

import os
from pathlib import Path

from .adapters.antigravity.sanitizer import (
    ANTIGRAVITY_DENIED_PERMISSION_TOOLS,
    build_antigravity_launch_spec,
    write_antigravity_hooks_config,
)
from .adapters.claude.sanitizer import (
    CLAUDE_NESTED_ENV_STRIP,
    CLAUDE_PRIVATE_DISALLOWED_TOOLS,
    build_claude_launch_spec,
)
from .adapters.codex.sanitizer import build_codex_launch_spec
from .adapters.opencode.sanitizer import OPENCODE_DENIED_PERMISSIONS, build_opencode_launch_spec
from .contracts import RoleViewSpec
from .env_probe import (
    SUPPORTED_HARNESSES,
    SanitizedLaunchSpec,
    _copy_or_symlink_auth_file,
    _decode_win_bytes,
    _find_executable,
    _has_claude_managed_mcp,
    _parse_semver,
    _probe_cli_version,
    _probe_windows_cmdkey_target,
    probe_harness_installation,
    resolve_windows_native_codex,
    sync_refreshed_auth_back,
)


def build_sanitized_launch_spec(
    harness: str,
    *,
    role: str,
    cwd: str | Path,
    clean_root: str | Path,
    system_prompt_md: str = "",
    view: RoleViewSpec | None = None,
    readonly: bool = False,
    stage1_blind_zero_tools: bool = False,
    allow_web_search: bool = False,
    binary_override: str | None = None,
    model_override: str = "",
) -> SanitizedLaunchSpec:
    """按厂商分发至独立防腐启动器，生成零污染、保原生登录的启动规范。"""
    h = str(harness or "").strip().lower()
    if h not in SUPPORTED_HARNESSES:
        raise ValueError(f"不支持的 Harness: {harness!r}")
    clean_dir = Path(os.path.realpath(str(clean_root))) / f"clean_{h}"
    clean_dir.mkdir(parents=True, exist_ok=True)
    common = dict(
        role=role,
        cwd=cwd,
        clean_dir=clean_dir,
        system_prompt_md=system_prompt_md,
        view=view,
        readonly=readonly,
        stage1_blind_zero_tools=stage1_blind_zero_tools,
        allow_web_search=allow_web_search,
        binary_override=binary_override,
        model_override=model_override,
    )
    if h == "claude":
        return build_claude_launch_spec(**common)
    if h == "codex":
        return build_codex_launch_spec(**common)
    if h == "antigravity":
        return build_antigravity_launch_spec(**common)
    return build_opencode_launch_spec(**common)


__all__ = [
    "ANTIGRAVITY_DENIED_PERMISSION_TOOLS",
    "CLAUDE_NESTED_ENV_STRIP",
    "CLAUDE_PRIVATE_DISALLOWED_TOOLS",
    "OPENCODE_DENIED_PERMISSIONS",
    "SUPPORTED_HARNESSES",
    "SanitizedLaunchSpec",
    "_copy_or_symlink_auth_file",
    "_decode_win_bytes",
    "_find_executable",
    "_has_claude_managed_mcp",
    "_parse_semver",
    "_probe_cli_version",
    "_probe_windows_cmdkey_target",
    "build_sanitized_launch_spec",
    "probe_harness_installation",
    "resolve_windows_native_codex",
    "sync_refreshed_auth_back",
    "write_antigravity_hooks_config",
]
