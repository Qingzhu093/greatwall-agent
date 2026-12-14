"""Claude Code 防腐去污启动器（严格 API-Key 合规与 12 嵌套变量剥离）。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from ...contracts import LocalAccessLevel, RoleViewSpec, resolve_role_view
from ...env_probe import SanitizedLaunchSpec, probe_harness_installation
from ...hardening import build_hardened_env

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


def build_claude_launch_spec(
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
    """消费唯一 `RoleViewSpec` 生成 Claude Code 纯净去污启动规范。"""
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

    probe = probe_harness_installation("claude")
    bin_path = binary_override or probe["acp_binary"] or "claude-agent-acp"
    eff_cwd = str(Path(os.path.realpath(str(cwd))))
    warnings: list[str] = []
    disallowed = [
        t for t in CLAUDE_PRIVATE_DISALLOWED_TOOLS
        if not (eff_web and t in ("WebSearch", "WebFetch"))
    ]
    if eff_access == LocalAccessLevel.NONE:
        disallowed = list(dict.fromkeys([*disallowed, "Read", "Glob", "Grep", "LS", "Write", "Edit", "MultiEdit", "NotebookEdit", "Bash"]))
    elif eff_access == LocalAccessLevel.READONLY:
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
    if eff_access == LocalAccessLevel.NONE:
        cc_opts["tools"] = []
    if system_prompt_md:
        cc_opts["systemPrompt"] = system_prompt_md
    env = build_hardened_env(strip_keys=CLAUDE_NESTED_ENV_STRIP)
    return SanitizedLaunchSpec(
        harness="claude",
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
