"""GreatWall v0.5 Antigravity G3 官方生命周期 Hook 执行器（零第三方依赖 · 严格 protojson 契约）。

严格遵循 Google 官方 `agy-customizations/docs/hooks.md` 与 13 仓实锤避坑红线（M-19）：
1. 所有 JSON 字段严格 camelCase，禁止向 stdout 输出任何未定义字段或调试日志；
2. 任何异常均由顶层 try/except 捕获写入旁路 stderr/日志文件，进程永远以 exit code 0 退出并输出合法 JSON：
   - `pretool`（PreToolUse）：永远输出 `{"decision": "allow"}` 或 `{"decision": "deny", "reason": "..."}`；
     （防范新版用户 Hook 异常时 Fail-Open 放水，以及旧版空 stdout 静默拒权！）
   - `preinvoke`（PreInvocation）：当 `phase.json` 置 `stop_before_next_invocation=true` 时，
     直接输出 `{"terminationBehavior": "terminate"}`，实现 37%/62%/85% 零多余推理、零进程毒化的官方干净刹停；
   - `stop`（Stop）：永远显式输出 `{"decision": "stop"}`（防误续跑）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# Antigravity 原生私有花活工具黑名单（Parse 0 之外由长城统一编排，禁止宿主擅自拉子代理/群体/计划/市场）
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


def handle_pretool(stdin_obj: dict[str, Any], phase: dict[str, Any]) -> dict[str, Any]:
    tool_call = stdin_obj.get("toolCall") if isinstance(stdin_obj.get("toolCall"), dict) else {}
    tool_name = str(tool_call.get("name") or "").strip()
    tool_l = tool_name.lower()
    args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}

    # 1. 长城 MCP 工具放行（其内部细粒度相位/权限由 SessionMcpGateway 物理裁决）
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

    # 3. 零本地工具角色（Stage 1 盲审 / library_chronicler / external_surveyor）硬拒一切本地文件与命令
    if bool(phase.get("zero_local_tools", False)):
        if tool_l in _WRITE_OR_EXEC_TOOLS or tool_l in _READ_LOCAL_TOOLS:
            return {
                "decision": "deny",
                "reason": f"当前角色处于零本地文件/终端隔离态，禁止调用 `{tool_name}`，请仅使用已授权的 GreatWall MCP 工具。",
            }

    # 4. 动态只读相位（37% / 62% / 85% / 海报会只读 Fork）：0ms 硬拒一切写文件、改文件与终端执行
    if bool(phase.get("readonly", False)) and tool_l in _WRITE_OR_EXEC_TOOLS:
        return {
            "decision": "deny",
            "reason": "当前处于 GreatWall 只读思考/海报会相位，严禁修改文件或执行命令；请基于已有证据与 GreatWall MCP 完成本轮发言。",
        }

    # 5. 探索期安全护航：防写受保护只读目录、防越界写工作区外路径、防全机盲杀进程命令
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
            "injectSteps": [
                {"errorMessage": {"userMessage": f"[GreatWall] {reason}"}}
            ],
            "terminationBehavior": "terminate",
        }
    return {}


def handle_stop(stdin_obj: dict[str, Any], phase: dict[str, Any]) -> dict[str, Any]:
    # 严格遵循 emdash/hooks.ts:27：显式返回 stop，绝不意外触发自动续跑循环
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
        if event == "pretool":
            _emit_json(handle_pretool(stdin_obj, phase))
        elif event == "preinvoke":
            _emit_json(handle_preinvoke(stdin_obj, phase))
        elif event == "stop":
            _emit_json(handle_stop(stdin_obj, phase))
        else:
            _emit_json({})
    except Exception as exc:
        # 绝不让异常导致非零退出或污染 stdout；日志仅写 stderr
        try:
            sys.stderr.write(f"[gw_agy_hook] error: {exc}\n")
        except Exception:
            pass
        _emit_json({"decision": "allow"} if (argv and "pretool" in argv) else {})
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
