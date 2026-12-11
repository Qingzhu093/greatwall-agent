"""Phase 0 开放工具生态极简注册表（标准 MCP / agentskills.io Skill / 轻量 CLI）。

设计红线：
1. 极简声明式注册，不引入重型四维分类官僚门禁，不新建知识表，100% 兼容现有 `python_eval` 与 `observations`；
2. Phase 0 一次性登记并在角色白名单内统一向仪器科与运行时分发；
3. 安全底线不可被配置覆盖：`external_surveyor`（全院唯一联网）、`library_verifier`（双盲审隔离）
   与 `library_chronicler`（零外部工具）永远不可被授予任何外部 MCP / Skill / CLI 扩展权限。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..db_schema import ERR_INVALID_INPUT, FailClosedError, resolve_storage_paths

ECOSYSTEM_SCHEMA_VERSION = "0.5.0"

# 物理封闭角色红线：无论 Phase 0 配置如何填写，以下角色绝不允许挂载开放外部 MCP / Skill / CLI
FORBIDDEN_ECOSYSTEM_ROLES: frozenset[str] = frozenset({
    "external_surveyor",
    "library_verifier",
    "library_chronicler",
})

DEFAULT_ECOSYSTEM_ALLOWED_ROLES: tuple[str, ...] = ("explorer", "works_engineer")


def _clean_str_list(items: Any) -> list[str]:
    if not isinstance(items, (list, tuple)):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for x in items:
        s = str(x or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _sanitize_roles(raw_roles: Any) -> list[str]:
    roles = _clean_str_list(raw_roles) or list(DEFAULT_ECOSYSTEM_ALLOWED_ROLES)
    return [r for r in roles if r not in FORBIDDEN_ECOSYSTEM_ROLES]


def normalize_phase0_ecosystem(raw: Any) -> dict[str, Any]:
    """标准化并校验 Phase 0 开放工具生态配置（Fail-Closed，绝不放行封闭角色）。"""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise FailClosedError(ERR_INVALID_INPUT, "phase0_ecosystem 必须为 JSON 对象")

    mcp_servers: list[dict[str, Any]] = []
    seen_mcp: set[str] = set()
    for item in raw.get("mcp_servers") or []:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id") or item.get("name") or "").strip()
        if not sid or sid in seen_mcp:
            continue
        transport = str(item.get("transport") or "stdio").strip().lower()
        if transport not in ("stdio", "http"):
            raise FailClosedError(ERR_INVALID_INPUT, f"MCP Server {sid!r} 不支持的 transport={transport!r}")
        cmd = item.get("command")
        cmd_list = [str(c) for c in cmd] if isinstance(cmd, list) else ([str(cmd)] if isinstance(cmd, str) and cmd.strip() else [])
        args_list = [str(a) for a in (item.get("args") or [])] if isinstance(item.get("args"), list) else []
        url = str(item.get("url") or "").strip()
        if transport == "stdio" and not cmd_list:
            raise FailClosedError(ERR_INVALID_INPUT, f"stdio MCP Server {sid!r} 缺少 command")
        if transport == "http" and not url:
            raise FailClosedError(ERR_INVALID_INPUT, f"http MCP Server {sid!r} 缺少 url")
        env_raw = item.get("env") if isinstance(item.get("env"), dict) else {}
        env_clean = {str(k): str(v) for k, v in env_raw.items() if str(k).strip()}
        seen_mcp.add(sid)
        mcp_servers.append({
            "id": sid,
            "transport": transport,
            "command": cmd_list,
            "args": args_list,
            "url": url,
            "cwd": str(item.get("cwd") or "").strip(),
            "env": env_clean,
            "allowed_roles": _sanitize_roles(item.get("allowed_roles")),
            "readonly_tools": _clean_str_list(item.get("readonly_tools") or item.get("tools")),
            "write_tools": _clean_str_list(item.get("write_tools")),
            "description": str(item.get("description") or "").strip()[:240],
            "timeout_sec": max(5, min(600, int(item.get("timeout_sec") or 60))),
        })

    skill_packs: list[dict[str, Any]] = []
    seen_sk: set[str] = set()
    for item in raw.get("skill_packs") or []:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id") or item.get("name") or "").strip()
        sp = str(item.get("path") or "").strip()
        if not sid or not sp or sid in seen_sk:
            continue
        seen_sk.add(sid)
        skill_packs.append({
            "id": sid,
            "path": sp,
            "allowed_roles": _sanitize_roles(item.get("allowed_roles")),
            "skill_names": _clean_str_list(item.get("skill_names")),
            "description": str(item.get("description") or "").strip()[:240],
        })

    cli_runners: list[dict[str, Any]] = []
    seen_cli: set[str] = set()
    for item in raw.get("cli_runners") or []:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("id") or item.get("name") or "").strip()
        cmd = item.get("command")
        cmd_list = [str(c) for c in cmd] if isinstance(cmd, list) else ([str(cmd)] if isinstance(cmd, str) and cmd.strip() else [])
        if not cid or not cmd_list or cid in seen_cli:
            continue
        seen_cli.add(cid)
        cli_runners.append({
            "id": cid,
            "command": cmd_list,
            "allowed_roles": _sanitize_roles(item.get("allowed_roles")),
            "env_allowlist": _clean_str_list(item.get("env_allowlist")),
            "docker_image": str(item.get("docker_image") or "").strip(),
            "timeout_sec": max(5, min(3600, int(item.get("timeout_sec") or 120))),
            "description": str(item.get("description") or "").strip()[:240],
        })

    return {
        "schema_version": ECOSYSTEM_SCHEMA_VERSION,
        "mcp_servers": mcp_servers,
        "skill_packs": skill_packs,
        "cli_runners": cli_runners,
    }


def _ecosystem_storage_path(workspace_root: str, *, create_dirs: bool = False) -> Path:
    paths = resolve_storage_paths(workspace_root, create_dirs=create_dirs)
    return Path(paths["data_dir"]) / "phase0_ecosystem.json"


def save_phase0_ecosystem(workspace_root: str, spec: dict[str, Any]) -> dict[str, Any]:
    """校验并原子写入工作区 Phase 0 开放工具生态登记表。"""
    normalized = normalize_phase0_ecosystem(spec)
    target = _ecosystem_storage_path(workspace_root, create_dirs=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    return normalized


def load_phase0_ecosystem(workspace_root: str) -> dict[str, Any]:
    """读取 Phase 0 开放工具生态登记表（优先隔离数据区，其次回退工作区根目录 phase0_ecosystem.json）。"""
    ws = Path(os.path.realpath(str(workspace_root or ""))) if workspace_root else None
    candidates: list[Path] = []
    if workspace_root:
        candidates.append(_ecosystem_storage_path(workspace_root, create_dirs=False))
    if ws and ws.is_dir():
        candidates.append(ws / "phase0_ecosystem.json")
    for fp in candidates:
        if fp.is_file():
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                return normalize_phase0_ecosystem(data)
            except Exception:
                continue
    return normalize_phase0_ecosystem({})


def get_role_ecosystem_grants(workspace_root: str, role: str) -> dict[str, Any]:
    """计算指定角色在当前工作区获得的 Phase 0 开放生态授权清单（封闭角色恒返回空授权）。"""
    role_s = str(role or "").strip()
    empty = {
        "role": role_s,
        "blocked": role_s in FORBIDDEN_ECOSYSTEM_ROLES,
        "mcp_servers": [],
        "allowed_mcp_tools": [],
        "readonly_mcp_tools": [],
        "write_mcp_tools": [],
        "skill_packs": [],
        "allowed_skill_names": [],
        "cli_runners": [],
    }
    if not role_s or role_s in FORBIDDEN_ECOSYSTEM_ROLES:
        return empty

    eco = load_phase0_ecosystem(workspace_root)
    mcp_list = [s for s in eco["mcp_servers"] if role_s in s["allowed_roles"]]
    ro_tools: list[str] = []
    wr_tools: list[str] = []
    for srv in mcp_list:
        for t in srv["readonly_tools"]:
            if t not in ro_tools:
                ro_tools.append(t)
        for t in srv["write_tools"]:
            if t not in wr_tools:
                wr_tools.append(t)
    all_tools = list(dict.fromkeys([*ro_tools, *wr_tools]))

    sk_list = [sk for sk in eco["skill_packs"] if role_s in sk["allowed_roles"]]
    sk_names: list[str] = []
    for sk in sk_list:
        for nm in sk["skill_names"]:
            if nm not in sk_names:
                sk_names.append(nm)
    cli_list = [c for c in eco["cli_runners"] if role_s in c["allowed_roles"]]

    return {
        "role": role_s,
        "blocked": False,
        "mcp_servers": mcp_list,
        "allowed_mcp_tools": all_tools,
        "readonly_mcp_tools": ro_tools,
        "write_mcp_tools": wr_tools,
        "skill_packs": sk_list,
        "allowed_skill_names": sk_names,
        "cli_runners": cli_list,
    }


def render_ecosystem_catalog_lines(workspace_root: str, role: str) -> list[str]:
    """将角色可见的 Phase 0 开放科学插件渲染为极简名录行，直接复用既有图书馆仪器视图。"""
    grants = get_role_ecosystem_grants(workspace_root, role)
    if grants["blocked"]:
        return []
    lines: list[str] = []
    for srv in grants["mcp_servers"]:
        tools_preview = ", ".join(srv["readonly_tools"][:6] + srv["write_tools"][:4])
        desc = srv["description"] or "Phase 0 注册标准 MCP 工具"
        suffix = f"（工具: {tools_preview}）" if tools_preview else ""
        lines.append(f"- `MCP:{srv['id']}` [{srv['transport']}]: {desc}{suffix}")
    for sk in grants["skill_packs"]:
        desc = sk["description"] or "Phase 0 注册 agentskills.io 技能包"
        lines.append(f"- `SKILL:{sk['id']}`: {desc}")
    for cli in grants["cli_runners"]:
        desc = cli["description"] or "Phase 0 注册轻量 CLI 执行器"
        lines.append(f"- `CLI:{cli['id']}`: {desc}")
    return lines
