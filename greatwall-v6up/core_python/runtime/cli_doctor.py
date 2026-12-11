"""GreatWall v0.5 多 Harness 诊断与真机金丝雀 CLI（`gw doctor --harness <name|all>`）。

用法示例：
  python -m core_python.runtime.cli_doctor --harness all
  python -m core_python.runtime.cli_doctor --harness codex --json
  python -m core_python.runtime.cli_doctor --harness claude --live-canary
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from .acp_driver import AcpSessionDriver
from .driver import SessionRequest
from .hardening import redact_sensitive_text
from .sanitizers import SUPPORTED_HARNESSES, build_sanitized_launch_spec, probe_harness_installation


def inspect_harness(harness: str, *, live_canary: bool = False, model_override: str = "") -> dict[str, Any]:
    probe = probe_harness_installation(harness)
    with tempfile.TemporaryDirectory(prefix=f"gw_doctor_{harness}_") as td:
        ws = Path(td) / "ws"
        clean_root = Path(td) / "clean"
        ws.mkdir()
        spec = build_sanitized_launch_spec(
            harness,
            role="explorer",
            cwd=ws,
            clean_root=clean_root,
            system_prompt_md="# GreatWall Canary",
            model_override=model_override,
        )
        item: dict[str, Any] = {
            **probe,
            "sanitized_command": spec.command,
            "home_preserved": "HOME" not in spec.env or spec.env.get("HOME") == os_environ_get("HOME"),
            "denied_private_tools_count": len(spec.denied_permission_tools),
            "supports_fork": spec.supports_fork,
            "warnings": spec.warnings,
            "live_canary": None,
        }
        if live_canary:
            if not probe["ready_for_acp"]:
                item["live_canary"] = {"status": "SKIPPED", "reason": f"本机未安装 {harness} ACP 适配器 ({probe['install_hint']})"}
            else:
                item["live_canary"] = _run_live_canary(spec, str(ws))
        return item


def os_environ_get(key: str) -> str | None:
    import os

    return os.environ.get(key)


def _run_live_canary(spec: Any, workspace_root: str) -> dict[str, Any]:
    try:
        with SessionMcpGateway() as gw:
            reg = gw.register_session(
                session_id=f"gw-canary-{spec.harness}",
                workspace_root=workspace_root,
                role="explorer",
                readonly=True,
                phase="HANDOFF_SEAL",
            )
            mcp_cfg = [{"name": "greatwall", "type": "http", "url": reg["url"], "headers": []}]
            with AcpSessionDriver(spec, init_timeout_sec=25.0) as driver:
                acp_sid = driver.open_session(
                    SessionRequest(
                        session_id=f"gw-canary-{spec.harness}",
                        role="explorer",
                        cwd=workspace_root,
                        workspace_root=workspace_root,
                        mcp_servers=mcp_cfg,
                    )
                )
                outcome = driver.run_turn(
                    f"gw-canary-{spec.harness}",
                    "请仅回复 CANARY_OK，不要调用任何工具。",
                    timeout_sec=60.0,
                )
                driver.close_session(f"gw-canary-{spec.harness}")
                return {
                    "status": "PASS" if outcome.ok else "FAIL",
                    "acp_session_id": acp_sid,
                    "protocol_version": outcome.protocol_version,
                    "stop_reason": outcome.stop_reason,
                    "capabilities": {
                        "supports_fork": driver.capabilities.supports_fork,
                        "supports_steer": driver.capabilities.supports_steer,
                        "supports_http_mcp": driver.capabilities.supports_http_mcp,
                    },
                    "reply_preview": redact_sensitive_text(outcome.assistant_text)[:120],
                    "denied_tool_attempts": outcome.denied_tool_attempts,
                    "error": outcome.error_message,
                }
    except Exception as exc:
        return {"status": "ERROR", "error": redact_sensitive_text(exc)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GreatWall v0.5 多 Harness 诊断与纯净 ACP 金丝雀工具")
    parser.add_argument("--harness", default="all", choices=["all", *SUPPORTED_HARNESSES])
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--live-canary", action="store_true", help="对本机已安装的 ACP Harness 执行真实无 Mock 金丝雀探活")
    parser.add_argument("--model", default="", help="可选：覆盖金丝雀模型（例如 google-ai-plan/gemini-3.5-flash-lite）")
    args = parser.parse_args(argv)

    targets = list(SUPPORTED_HARNESSES) if args.harness == "all" else [args.harness]
    results = [inspect_harness(h, live_canary=args.live_canary, model_override=args.model) for h in targets]
    payload = {"ok": True, "harnesses": results}

    if args.as_json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    else:
        print("GreatWall v0.5 多 Harness 纯净移植诊断 (gw doctor)")
        for r in results:
            tag = "READY" if r["ready_for_acp"] else ("CLI_ONLY" if r["cli_binary"] else "MISSING")
            auth_tag = "AUTH_OK" if r["auth_present"] else "NO_AUTH"
            print(f"- [{tag:8s} | {auth_tag:7s}] {r['harness']:11s} acp={r['acp_binary'] or '-'} cli={r['cli_binary'] or '-'} fork={r['supports_fork']}")
            if not r["ready_for_acp"]:
                print(f"    安装提示: {r['install_hint']}")
            if r["live_canary"]:
                print(f"    金丝雀: {r['live_canary']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
