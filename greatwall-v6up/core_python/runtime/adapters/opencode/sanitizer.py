"""OpenCode V2 (`v2.5.1+`) 防腐去污启动器与唯一 RoleViewSpec 权限表构造器。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ...contracts import LocalAccessLevel, RoleViewSpec, resolve_role_view
from ...env_probe import SanitizedLaunchSpec, probe_harness_installation
from ...hardening import atomic_write_text_retry, build_hardened_env

OPENCODE_DENIED_PERMISSIONS: tuple[str, ...] = (
    "task",
    "subagent",
    "skill",
    "automation",
    "websearch",
    "webfetch",
    "todowrite",
    "question",
    "doom_loop",
)


def build_permission_rules(
    *,
    view: RoleViewSpec | None = None,
    readonly: bool = False,
    zero_local: bool = False,
    allow_web: bool = False,
) -> list[dict[str, str]]:
    """构造 OpenCode V2 Session Permission.Ruleset（永久保留 execute='allow' 防杀 MCP Code-Mode 桥）。"""
    if view is not None:
        eff_zero = view.local_access == LocalAccessLevel.NONE
        eff_ro = view.local_access == LocalAccessLevel.READONLY
        eff_web = view.allow_web_search
    else:
        eff_zero = bool(zero_local)
        eff_ro = bool(readonly) and not eff_zero
        eff_web = bool(allow_web)

    rules: list[dict[str, str]] = []
    for perm in OPENCODE_DENIED_PERMISSIONS:
        eff = "allow" if (eff_web and perm in ("websearch", "webfetch")) else "deny"
        rules.append({"action": perm, "resource": "*", "effect": eff})
    # 按 ARCH_PAPER_02 §7：works_engineer 需从 works_bench/ 只读查验 inputs/、snapshots/ 与 worktrees/，放行其 external_directory；
    # 其余角色（含盲审官、探索者、伴随）继续保持 external_directory=deny 防破盲与越界。
    allow_ext_dir = bool(view is not None and view.canonical_role == "works_engineer")
    rules.append({"action": "external_directory", "resource": "*", "effect": "allow" if allow_ext_dir else "deny"})
    rules.append({"action": "execute", "resource": "*", "effect": "allow"})
    if eff_zero:
        for perm in ("read", "glob", "grep", "list", "write", "edit", "patch", "bash", "shell", "code_execution"):
            rules.append({"action": perm, "resource": "*", "effect": "deny"})
    elif eff_ro:
        for perm in ("write", "edit", "patch", "bash", "shell", "code_execution"):
            rules.append({"action": perm, "resource": "*", "effect": "deny"})
        for perm in ("read", "glob", "grep", "list"):
            rules.append({"action": perm, "resource": "*", "effect": "allow"})
    else:
        for perm in ("read", "glob", "grep", "list", "write", "edit", "patch", "bash", "shell"):
            rules.append({"action": perm, "resource": "*", "effect": "allow"})
    return rules


def build_config_permission_map(
    *,
    view: RoleViewSpec | None = None,
    readonly: bool = False,
    zero_local: bool = False,
    allow_web: bool = False,
) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in build_permission_rules(view=view, readonly=readonly, zero_local=zero_local, allow_web=allow_web):
        out[item["action"]] = item["effect"]
    return out


def build_opencode_launch_spec(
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
    """消费唯一 `RoleViewSpec` 生成 OpenCode 纯净隔离启动规范。"""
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

    probe = probe_harness_installation("opencode")
    bin_path = binary_override or probe["acp_binary"] or "opencode"
    eff_cwd = str(Path(os.path.realpath(str(cwd))))
    cfg_dir = clean_dir / "config"
    state_dir = clean_dir / "state"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    state_dir.mkdir(parents=True, exist_ok=True)
    perm_rules: dict[str, str] = {
        k: ("allow" if (eff_web and k in ("websearch", "webfetch")) else "deny")
        for k in OPENCODE_DENIED_PERMISSIONS
    }
    eff_canonical = view.canonical_role if view is not None else str(role or "").strip()
    perm_rules["external_directory"] = "allow" if eff_canonical == "works_engineer" else "deny"
    perm_rules["execute"] = "allow"
    if eff_access == LocalAccessLevel.NONE:
        for k in ("read", "glob", "grep", "list", "write", "edit", "patch", "bash", "shell", "code_execution"):
            perm_rules[k] = "deny"
    elif eff_access == LocalAccessLevel.READONLY:
        for k in ("write", "edit", "patch", "bash", "shell", "code_execution"):
            perm_rules[k] = "deny"
    else:
        for k in ("write", "edit", "patch", "bash", "shell", "code_execution"):
            perm_rules[k] = "ask"

    oc_cfg: dict[str, Any] = {
        "$schema": "https://opencode.ai/config.json",
        "permission": perm_rules,
        "mcp": {},
    }
    if system_prompt_md:
        prompt_file = cfg_dir / "gw_role_prompt.md"
        atomic_write_text_retry(prompt_file, system_prompt_md)
        oc_cfg["instructions"] = [str(prompt_file)]
    if str(model_override or "").strip():
        oc_cfg["model"] = str(model_override).strip()
    atomic_write_text_retry(cfg_dir / "opencode.json", json.dumps(oc_cfg, ensure_ascii=False, indent=2))
    atomic_write_text_retry(cfg_dir / "opencode" / "service.json", json.dumps({"port": 0}, indent=2))
    env = build_hardened_env(
        overrides={
            "OPENCODE_CONFIG_DIR": str(cfg_dir),
            "XDG_CONFIG_HOME": str(cfg_dir),
            "XDG_STATE_HOME": str(state_dir),
        }
    )
    return SanitizedLaunchSpec(
        harness="opencode",
        command=[bin_path, "acp"],
        env=env,
        cwd=eff_cwd,
        clean_dir=str(clean_dir),
        session_meta={},
        denied_permission_tools=frozenset(k for k, v in perm_rules.items() if v == "deny"),
        supports_fork=True,
        supports_http_mcp=True,
        warnings=[],
    )
