"""Antigravity G3 官方生命周期 Hook 核心逻辑（直接消费 RoleViewSpec 三档 local_access）。

严格遵循 Google 官方 `agy-customizations/docs/hooks.md` 契约：
- 零第三方依赖，可被 `gw_agy_hook.py` 直接以独立子进程高速调用；
- 顶层异常永不非零退出、绝不污染 stdout，所有响应严格 camelCase JSON。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

_PRIVATE_DENIED_TOOLS: frozenset[str] = frozenset({
    "invoke_subagent",
    "define_subagent",
    "manage_subagents",
    "swarm",
    "schedule",
    "run_workflow",
    "search_marketplace",
    "ask_question",
    "browser",
    "image-generator",
    "image_generator",
    "update_steps",
    "update_focus",
})

_WRITE_OR_EXEC_TOOLS: frozenset[str] = frozenset({
    "write_file",
    "edit_file",
    "multi_replace_file_content",
    "replace_file_content",
    "write_to_file",
    "run_command",
    "send_command_input",
    "shell",
    "bash",
    "apply_patch",
    "delete_file",
})

_READ_LOCAL_TOOLS: frozenset[str] = frozenset({
    "read_file",
    "view_file",
    "view_file_outline",
    "view_code_item",
    "list_dir",
    "find_by_name",
    "grep_search",
    "read_resource",
    "list_resources",
})

_PROTECTED_PATH_SEGMENTS: tuple[str, ...] = (
    "/inputs/",
    "/.greatwall_trace/",
    "/greatwall.db",
    "/.greatwall_library/",
)

_DANGEROUS_MASS_KILL_RE = re.compile(
    r"(?is)("
    r"get-process\b[^;\n]*\|\s*stop-process\b"
    r"|stop-process\b[^\n]*-name\b"
    r"|taskkill\b[^\n]*/im\b"
    r"|\b(killall|pkill)\b"
    r"|wmic\b[^\n]*process\b[^\n]*delete\b"
    r")"
)


def _emit_json(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _load_phase(phase_file: str) -> dict[str, Any]:
    if not phase_file:
        return {}
    p = Path(phase_file)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _resolve_local_access(phase: dict[str, Any]) -> str:
    raw = str(phase.get("local_access") or "").strip().upper()
    if raw in ("NONE", "READONLY", "WORKSPACE_RW"):
        return raw
    if bool(phase.get("zero_local_tools", False)):
        return "NONE"
    if bool(phase.get("readonly", False)):
        return "READONLY"
    return "WORKSPACE_RW"


def _is_greatwall_mcp(tool_name: str, args: dict[str, Any]) -> bool:
    tl = tool_name.lower()
    if tl.startswith("mcp_greatwall_") or tl.startswith("greatwall_") or tl.startswith("greatwall:"):
        return True
    if tl == "call_mcp_tool":
        srv = str(args.get("ServerName") or args.get("serverName") or args.get("server") or "").strip().lower()
        if srv == "greatwall":
            return True
    return False


def _extract_target_paths(args: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    for k in ("Path", "path", "TargetFile", "targetFile", "file_path", "filePath", "AbsolutePath"):
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            paths.append(v.strip())
    return paths


def _path_outside_or_protected(raw_path: str, worktree_root: str) -> tuple[bool, str]:
    norm = raw_path.replace("\\", "/")
    norm_l = norm.lower()
    for seg in _PROTECTED_PATH_SEGMENTS:
        if seg in norm_l or norm_l.startswith(seg.lstrip("/")):
            return True, f"禁止写入受保护只读路径: {raw_path}"
    if not worktree_root:
        return False, ""
    try:
        wt_real = Path(os.path.realpath(worktree_root))
        p = Path(raw_path)
        abs_p = p if p.is_absolute() else (wt_real / p)
        real_p = Path(os.path.realpath(str(abs_p)))
        try:
            real_p.relative_to(wt_real)
            return False, ""
        except ValueError:
            if os.name == "nt":
                rs, bs = str(real_p).lower(), str(wt_real).lower()
                if rs == bs or rs.startswith(bs + os.sep):
                    return False, ""
            return True, f"禁止越界写入工作区外路径: {raw_path}"
    except Exception:
        return False, ""


def _is_allowed_agy_internal_read(raw_path: str, clean_root: str) -> bool:
    """仅在 NONE 态精准放行 Antigravity 自身隔离目录下的只读溢流输出（/.system_generated/）与懒加载 MCP Schema（/mcp/）。"""
    if not raw_path or not clean_root:
        return False
    try:
        cr_real = Path(os.path.realpath(clean_root))
        p = Path(raw_path)
        if not p.is_absolute():
            return False
        real_p = Path(os.path.realpath(str(p)))
        rel_str = ""
        try:
            rel_str = real_p.relative_to(cr_real).as_posix()
        except ValueError:
            if os.name == "nt":
                rs, cs = str(real_p).lower(), str(cr_real).lower()
                if rs.startswith(cs + os.sep):
                    rel_str = str(real_p)[len(str(cr_real)) + 1 :].replace("\\", "/")
                else:
                    return False
            else:
                return False
        norm_rel = "/" + rel_str.lstrip("/").lower()
        return ("/.system_generated/" in norm_rel) or ("/mcp/" in norm_rel)
    except Exception:
        return False


def handle_pretool(stdin_obj: dict[str, Any], phase: dict[str, Any]) -> dict[str, Any]:
    tool_call = stdin_obj.get("toolCall") if isinstance(stdin_obj.get("toolCall"), dict) else {}
    tool_name = str(tool_call.get("name") or "").strip()
    tool_l = tool_name.lower()
    args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}

    # 1. 长城 MCP 工具放行（内部细粒度相位/权限由 SessionMcpGateway 物理裁决）
    if _is_greatwall_mcp(tool_name, args):
        return {"decision": "allow"}

    # 2. 强制封杀 Antigravity 宿主私有花活工具
    if tool_l in _PRIVATE_DENIED_TOOLS:
        return {
            "decision": "deny",
            "reason": f"GreatWall 编排模式已禁用宿主私有工具 `{tool_name}`，请直接使用工作区文件工具与 GreatWall MCP 工具。",
        }
    if tool_l == "search_web" and not bool(phase.get("allow_web_search", False)):
        return {
            "decision": "deny",
            "reason": "当前角色未授权外网检索（仅 external_surveyor 享有外网检索权限）。",
        }

    # 3. 严格消费 RoleViewSpec 三档 local_access（NONE / READONLY / WORKSPACE_RW）
    local_access = _resolve_local_access(phase)
    if local_access == "NONE":
        if tool_l in ("read_file", "view_file"):
            clean_root = str(phase.get("clean_root") or "").strip()
            target_paths = _extract_target_paths(args)
            if (
                clean_root
                and target_paths
                and all(_is_allowed_agy_internal_read(tp, clean_root) for tp in target_paths)
            ):
                return {"decision": "allow"}
        if tool_l in _WRITE_OR_EXEC_TOOLS or tool_l in _READ_LOCAL_TOOLS:
            return {
                "decision": "deny",
                "reason": f"当前角色处于零本地文件/终端隔离态（NONE），禁止调用 `{tool_name}`，请仅使用已授权的 GreatWall MCP 工具。",
            }

    if local_access == "READONLY" and tool_l in _WRITE_OR_EXEC_TOOLS:
        return {
            "decision": "deny",
            "reason": "当前处于 GreatWall 只读视图态（READONLY），严禁修改文件或执行命令；请基于已有证据与 GreatWall MCP 完成本轮发言。",
        }

    # 4. WORKSPACE_RW 护航：防写受保护只读目录、防越界写工作区外路径、防全机盲杀进程命令
    worktree_root = str(phase.get("worktree_root") or stdin_obj.get("cwd") or "").strip()
    if tool_l in _WRITE_OR_EXEC_TOOLS:
        for tp in _extract_target_paths(args):
            bad, msg = _path_outside_or_protected(tp, worktree_root)
            if bad:
                return {"decision": "deny", "reason": msg}
        cmd = str(args.get("CommandLine") or args.get("command") or "")
        if cmd and _DANGEROUS_MASS_KILL_RE.search(cmd):
            return {
                "decision": "deny",
                "reason": "安全护栏已拦截可能误杀宿主或桌面端进程的全机批量杀进程命令。",
            }

    return {"decision": "allow"}


def handle_preinvoke(stdin_obj: dict[str, Any], phase: dict[str, Any]) -> dict[str, Any]:
    if bool(phase.get("stop_before_next_invocation", False)):
        reason = str(phase.get("stop_reason") or "GreatWall 水位节律安全间隙刹停").strip()
        return {
            "injectSteps": [{"errorMessage": {"userMessage": f"[GreatWall] {reason}"}}],
            "terminationBehavior": "terminate",
        }
    return {}


def handle_stop(stdin_obj: dict[str, Any], phase: dict[str, Any]) -> dict[str, Any]:
    return {"decision": "stop"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--phase-file", default="")
    parser.add_argument("event", nargs="?", default="pretool")
    try:
        ns, _ = parser.parse_known_args(argv)
        event = str(ns.event or "pretool").strip().lower()
        raw_stdin = sys.stdin.read() if not sys.stdin.isatty() else ""
        stdin_obj: dict[str, Any] = {}
        if raw_stdin.strip():
            try:
                parsed = json.loads(raw_stdin)
                if isinstance(parsed, dict):
                    stdin_obj = parsed
            except Exception:
                stdin_obj = {}
        phase = _load_phase(str(ns.phase_file or ""))
        if ns.phase_file and not phase.get("clean_root"):
            try:
                phase["clean_root"] = str(Path(os.path.realpath(str(ns.phase_file))).parent)
            except Exception:
                pass
        if event == "pretool":
            _emit_json(handle_pretool(stdin_obj, phase))
        elif event == "preinvoke":
            _emit_json(handle_preinvoke(stdin_obj, phase))
        elif event == "stop":
            _emit_json(handle_stop(stdin_obj, phase))
        else:
            _emit_json({})
    except Exception as exc:
        try:
            sys.stderr.write(f"[gw_agy_hook] error: {exc}\n")
        except Exception:
            pass
        _emit_json({"decision": "allow"} if (argv and "pretool" in argv) else {})
    return 0
