"""GreatWall Agent v0.3.4 单源工具契约公共构造函数与基础 Schema 片段（纯数据定义，零上层导入）。"""

from __future__ import annotations

from typing import Any

CANONICAL_ROLES: tuple[str, ...] = (
    "gw_chief",
    "works_engineer",
    "explorer",
    "lineage_companion",
    "external_surveyor",
    "library_chronicler",
    "library_verifier",
    "conference_chair",
)


def _schema(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required}


def _spec(
    *,
    name: str,
    roles: str | tuple[str, ...],
    access: str,
    description: str,
    input_schema: dict[str, Any],
    needs_workspace_root: bool = False,
    long_running: bool = False,
    concludes_turn: bool = False,
) -> dict[str, Any]:
    role_tuple = (roles,) if isinstance(roles, str) else tuple(roles)
    if not role_tuple:
        raise ValueError(f"工具 {name!r} 缺少授权角色")
    for r in role_tuple:
        if r not in CANONICAL_ROLES:
            raise ValueError(f"非法角色: {r!r}")
    if access not in ("read", "write"):
        raise ValueError(f"非法读写属性: {access!r}")
    return {
        "name": name,
        "role": role_tuple[0],
        "roles": role_tuple,
        "access": access,
        "needs_workspace_root": needs_workspace_root,
        "long_running": long_running,
        "concludes_turn": concludes_turn,
        "description": description,
        "inputSchema": input_schema,
    }


_SCOPE_SCHEMA = {
    "scope_type": {"type": "string", "enum": ["PROJECT", "QUESTION", "NODE"]},
    "target_id": {"type": "string"},
}

_ARRANGEMENT_SCHEMA = _schema(
    {
        **_SCOPE_SCHEMA,
        "priority_weight": {"type": "integer"},
        "max_active_branches": {"type": "integer"},
        "max_concurrent_workers": {"type": "integer"},
        "max_revise_per_family": {"type": "integer"},
        "human_reserve_slots": {"type": "integer"},
        "autonomy_mode": {"type": "string", "enum": ["AUTOPILOT", "WAVE_CONFIRM"]},
        "dispatch_policy": {"type": "string", "enum": ["NORMAL", "NO_NEW_DISPATCH", "PAUSED_ALL"]},
        "inflight_drain_mode": {"type": "string", "enum": ["FINISH_CURRENT_TURN", "FINISH_CURRENT_HANDOFF", "IMMEDIATE_YIELD"]},
        "ends_on_kind": {"type": "string", "enum": ["MANUAL", "AT_TIME", "AFTER_INFLIGHT_BATCH"]},
        "expires_at": {"type": ["string", "null"]},
        "summary_md": {"type": "string"},
        "watch_batch_scope": {**_schema(_SCOPE_SCHEMA, list(_SCOPE_SCHEMA)), "type": ["object", "null"]},
    },
    list(_SCOPE_SCHEMA),
)

_CHIEF_OPERATIONS: list[str] = [
    "init_or_update_parse0",
    "apply_arrangement",
    "revoke_arrangement",
    "node_intervene",
    "family_manage",
    "prune_tip",
    "inject_frontier_lead",
    "spawn_synthesis_tree",
    "open_wave_conference",
    "inject_conference_agenda",
    "approve_wave_verdict",
    "subproblem_govern",
    "review_remedy",
    "submit_ticket",
    "cancel_ticket",
    "request_survey",
    "set_model_routing",
    "recover_queue",
    "pin_note",
]
