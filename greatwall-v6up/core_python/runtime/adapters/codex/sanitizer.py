"""Codex (`codex app-server` / `codex-acp`) 防腐去污启动器。"""

from __future__ import annotations

import os
from pathlib import Path

from ...contracts import LocalAccessLevel, RoleViewSpec, resolve_role_view
from ...env_probe import SanitizedLaunchSpec, _copy_or_symlink_auth_file, probe_harness_installation
from ...hardening import atomic_write_text_retry, build_hardened_env


def build_codex_launch_spec(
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
    """消费唯一 `RoleViewSpec` 生成 Codex 纯净隔离启动规范（反向 Shadow `CODEX_HOME`）。"""
    if view is None:
        base = resolve_role_view(role, stage="S1" if stage1_blind_zero_tools else "")
        eff_access = (
            LocalAccessLevel.NONE
            if (stage1_blind_zero_tools or base.local_access == LocalAccessLevel.NONE)
            else (LocalAccessLevel.READONLY if (readonly or base.readonly) else LocalAccessLevel.WORKSPACE_RW)
        )
        eff_web = bool(allow_web_search or base.allow_web_search)
    else:
        eff_access = view.local_access
        eff_web = view.allow_web_search

    probe = probe_harness_installation("codex")
    bin_path = binary_override or probe["acp_binary"] or "codex-acp"
    eff_cwd = str(Path(os.path.realpath(str(cwd))))
    real_codex_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
    codex_auth_sync: list[tuple[str, str]] = []
    for auth_name in ("auth.json", "auth.lock"):
        src_auth = real_codex_home / auth_name
        dst_auth = clean_dir / auth_name
        mode = _copy_or_symlink_auth_file(src_auth, dst_auth)
        if auth_name == "auth.json" and mode == "copy":
            codex_auth_sync.append((str(dst_auth), str(src_auth)))

    web_mode = '"live"' if eff_web else '"disabled"'
    sandbox_mode = "read-only" if eff_access != LocalAccessLevel.WORKSPACE_RW else "workspace-write"
    approval_policy = "untrusted" if eff_access != LocalAccessLevel.WORKSPACE_RW else "on-request"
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
    atomic_write_text_retry(clean_dir / "config.toml", "\n".join(codex_cfg_lines))
    env = build_hardened_env(strip_keys=("CODEX_CONFIG",), overrides={"CODEX_HOME": str(clean_dir)})
    denied_cx = {"spawn_agent", "update_plan"}
    if not eff_web:
        denied_cx.add("web_search")
    if eff_access == LocalAccessLevel.NONE:
        denied_cx.update({"shell", "bash", "exec_command", "write", "edit", "apply_patch", "read"})
    elif eff_access == LocalAccessLevel.READONLY:
        denied_cx.update({"write", "edit", "apply_patch"})
    return SanitizedLaunchSpec(
        harness="codex",
        command=[bin_path],
        env=env,
        cwd=eff_cwd,
        clean_dir=str(clean_dir),
        session_meta={},
        system_prompt_md=system_prompt_md,
        initial_mode_id=sandbox_mode,
        initial_model_id=str(model_override or "").strip(),
        denied_permission_tools=frozenset(denied_cx),
        supports_fork=True,
        supports_http_mcp=True,
        auth_sync_pairs=tuple(codex_auth_sync),
        warnings=[],
    )
