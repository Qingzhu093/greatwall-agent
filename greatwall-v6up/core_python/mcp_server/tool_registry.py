"""GreatWall Agent v0.4.3 全系统 8 角色 × 42 窄 MCP 工具单一契约注册表（Single Source of Truth）。

职责边界：
- 汇总 `tool_specs_governance.py` 与 `tool_specs_research.py` 的唯一权威元数据；
- 自动派生 RBAC 白名单、只读拦截表、长耗时表、回合收尾表与 `control_plane/describe_contracts` 握手快照；
- 严禁反向 import `tools_*.py` 或 `control_plane/*`。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .db_schema import CORE_ERROR_CODES
from .mcp_schema_docs import enrich_tool_definitions
from .tool_specs_common import CANONICAL_ROLES, _ARRANGEMENT_SCHEMA, _CHIEF_OPERATIONS, _SCOPE_SCHEMA, _schema, _spec  # noqa: F401
from .tool_specs_governance import GOVERNANCE_TOOL_SPECS
from .tool_specs_research import RESEARCH_TOOL_SPECS

CONTRACTS_SCHEMA_VERSION = "0.4.3"
EXPECTED_TOOL_COUNT = 42

ERROR_CODES: tuple[str, ...] = tuple(sorted(CORE_ERROR_CODES))

_RAW_TOOL_SPECS: tuple[dict[str, Any], ...] = (
    *GOVERNANCE_TOOL_SPECS[:8],     # gw_chief (8)
    *RESEARCH_TOOL_SPECS[:8],       # explorer & shared pull + request_topic_survey (8)
    *RESEARCH_TOOL_SPECS[8:13],     # lineage_companion (5)
    *GOVERNANCE_TOOL_SPECS[8:11],   # external_surveyor (3)
    *GOVERNANCE_TOOL_SPECS[11:15],  # library_chronicler · 双路径专题综述与终稿 (4)
    *GOVERNANCE_TOOL_SPECS[15:19],  # conference_chair · 四幕研讨会与分批读帖 (4)
    *RESEARCH_TOOL_SPECS[13:17],    # library_verifier (4)
    *GOVERNANCE_TOOL_SPECS[19:25],  # submit_works_ticket (1) + works_engineer (5)
)

if len(_RAW_TOOL_SPECS) != len(GOVERNANCE_TOOL_SPECS) + len(RESEARCH_TOOL_SPECS) or len(_RAW_TOOL_SPECS) != EXPECTED_TOOL_COUNT:
    raise RuntimeError(
        f"tool_registry 切片拼装长度失配: got={len(_RAW_TOOL_SPECS)}, "
        f"governance={len(GOVERNANCE_TOOL_SPECS)}, research={len(RESEARCH_TOOL_SPECS)}, expected={EXPECTED_TOOL_COUNT}"
    )

TOOL_SPECS: tuple[dict[str, Any], ...] = tuple(
    {
        **raw,
        "inputSchema": enriched["inputSchema"],
    }
    for raw, enriched in zip(
        _RAW_TOOL_SPECS,
        enrich_tool_definitions(
            [{"name": s["name"], "description": s["description"], "inputSchema": s["inputSchema"]} for s in _RAW_TOOL_SPECS]
        ),
        strict=True,
    )
)

TOOL_SPEC_BY_NAME: dict[str, dict[str, Any]] = {s["name"]: s for s in TOOL_SPECS}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {"name": s["name"], "description": s["description"], "inputSchema": deepcopy(s["inputSchema"])}
    for s in TOOL_SPECS
]

ALLOWED_TOOLS_BY_ROLE: dict[str, frozenset[str]] = {
    role: frozenset(s["name"] for s in TOOL_SPECS if role in s["roles"])
    for role in CANONICAL_ROLES
}

ROLE_TOOL_ORDER: dict[str, tuple[str, ...]] = {
    role: tuple(s["name"] for s in TOOL_SPECS if role in s["roles"])
    for role in CANONICAL_ROLES
}

ALL_TOOL_NAMES: frozenset[str] = frozenset(s["name"] for s in TOOL_SPECS)
ALL_31_TOOL_NAMES: frozenset[str] = ALL_TOOL_NAMES

READONLY_BLOCKED_MCP_TOOLS: frozenset[str] = frozenset(
    s["name"] for s in TOOL_SPECS if s["access"] == "write"
)
LONG_RUNNING_MCP_TOOLS: frozenset[str] = frozenset(
    s["name"] for s in TOOL_SPECS if s["long_running"]
)
TURN_CONCLUDING_TOOLS: frozenset[str] = frozenset(
    s["name"] for s in TOOL_SPECS if s["concludes_turn"]
)


def export_contracts_snapshot() -> dict[str, Any]:
    """导出机器可读的单源契约快照，供 Node 插件握手校验与静态架构门禁使用。"""
    return {
        "schema_version": CONTRACTS_SCHEMA_VERSION,
        "tool_count": len(TOOL_SPECS),
        "canonical_roles": list(CANONICAL_ROLES),
        "role_mcp_tools": {role: list(ROLE_TOOL_ORDER[role]) for role in CANONICAL_ROLES},
        "readonly_blocked_mcp_tools": sorted(READONLY_BLOCKED_MCP_TOOLS),
        "long_running_mcp_tools": sorted(LONG_RUNNING_MCP_TOOLS),
        "turn_concluding_tools": sorted(TURN_CONCLUDING_TOOLS),
        "error_codes": list(ERROR_CODES),
    }
