"""GreatWall v0.5 独立无头命令行入口（`python -m core_python.daemon.cli`）。

支持命令：
- `doctor`：探测御三家（Antigravity G3 / OpenCode V2 / Codex）及 Claude API Key 就绪态与版本；
- `start --workspace <dir> [--pool antigravity,opencode,codex]`：脱离 DSH 启动独立多 Harness 编排守护进程与本地控制面；
- `status / pause / resume / stop / approve / reject / takeover / handback`：向运行中的本地控制面发送鉴权指令。
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

from ..mcp_server.control_plane.shared_policies import parse_model_candidates
from ..mcp_server.control_plane_dispatch import dispatch_control_call
from ..runtime.auth_manager import run_official_login, verify_all_harnesses, verify_harness_auth
from ..runtime.sanitizers import probe_harness_installation
from .chief_mcp_server import ChiefStdioMcpServer
from .control_api import LocalControlApiServer
from .loop import GreatWallDaemon


def _call_local_api(workspace: str, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    meta_file = Path(workspace).resolve() / ".greatwall_runtime" / "control_api.json"
    if not meta_file.is_file():
        return {"ok": False, "error": f"未检测到运行中的 GreatWall Daemon ({meta_file} 不存在)"}
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    url = str(meta["url"]) + path
    tok = str(meta["token"])
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Authorization": f"Bearer {tok}", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with opener.open(req, timeout=15.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def cmd_doctor(*, include_models: bool = False) -> int:
    install = {h: probe_harness_installation(h) for h in ("antigravity", "opencode", "codex", "claude")}
    auth = verify_all_harnesses(include_models=include_models)
    report = {h: {**install[h], "auth_verification": auth[h]} for h in install}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gw", description="GreatWall v0.5 脱离 DSH 的独立多 Harness 科研编排 CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor", help="探测本机四家 Harness 安装版本与官方合规登录态")
    p_doc.add_argument("--models", action="store_true", help="同时单次查询各家实时线上可用模型清单（0 Token 元数据查询）")

    p_auth = sub.add_parser("auth", help="官方合规登录验证与原厂交互式登录引导（零拦截、零抽提 Token）")
    auth_sub = p_auth.add_subparsers(dest="auth_cmd", required=True)
    p_as = auth_sub.add_parser("status", help="单次验证四家真实官方登录态、套餐档位与可选模型清单")
    p_as.add_argument("--harness", default="", help="可选仅检查单家：antigravity / opencode / codex / claude")
    p_as.add_argument("--models", action="store_true", help="同时查询实时线上可用模型清单")
    p_al = auth_sub.add_parser("login", help="前台直通唤起原厂官方交互登录（完成后自动复验状态）")
    p_al.add_argument("harness", choices=["antigravity", "opencode", "codex", "claude"])
    p_al.add_argument("--no-browser", action="store_true", help="无头终端模式（打印授权链接/设备码）")

    p_start = sub.add_parser("start", help="启动脱离 DSH 的独立 Python 无头多波编排器")
    p_start.add_argument("--workspace", required=True, help="课题工作区根目录")
    p_start.add_argument("--pool", default="", help="逗号分隔候选池，如 codex:gpt-6-luna#low,antigravity:gemini-4-neon-low,opencode:provider/model#high")
    p_start.add_argument("--max-idle-streak", type=int, default=0, help=">0 时连续空闲超限自动退场")

    for name in ("status", "pause", "resume", "stop"):
        ps = sub.add_parser(name)
        ps.add_argument("--workspace", required=True)

    for name in ("approve", "reject"):
        pa = sub.add_parser(name)
        pa.add_argument("--workspace", required=True)
        pa.add_argument("proposal_id")

    pt = sub.add_parser("takeover", help="人工接管指定探索节点")
    pt.add_argument("--workspace", required=True)
    pt.add_argument("node_id")
    pt.add_argument("--reason", default="human_takeover")

    ph = sub.add_parser("handback", help="归还人工接管节点进入优先续跑槽")
    ph.add_argument("--workspace", required=True)
    ph.add_argument("node_id")
    ph.add_argument("--note", default="")

    p_mc = sub.add_parser("mcp-chief", help="启动标准 stdio MCP Server，供任意 IDE/CLI 对话窗挂载 gw_chief")
    p_mc.add_argument("--workspace", required=True)

    p_init = sub.add_parser("init", help="从 JSON 契约文件初始化 Parse 0 课题工作区")
    p_init.add_argument("--workspace", required=True)
    p_init.add_argument("--contract", required=True, help="Parse 0 JSON 契约文件路径")

    p_pn = sub.add_parser("pin-note", help="向指定探索节点投递人类导师/总控便签（回合间自动核销）")
    p_pn.add_argument("--workspace", required=True)
    p_pn.add_argument("node_id")
    p_pn.add_argument("note_md")

    p_ia = sub.add_parser("inject-agenda", help="向指定子题注入人类议题并触发/附加波次海报会")
    p_ia.add_argument("--workspace", required=True)
    p_ia.add_argument("question_id")
    p_ia.add_argument("agenda_md")

    p_ar = sub.add_parser("amend-ruling", help="同步公开裁决口径并可选刷新活跃工作树")
    p_ar.add_argument("--workspace", required=True)
    p_ar.add_argument("--no-refresh", action="store_true")

    p_eh = sub.add_parser("early-handoff", help="人类显式授权指定节点提前进入单拍清醒交班")
    p_eh.add_argument("--workspace", required=True)
    p_eh.add_argument("node_id")
    p_eh.add_argument("--reason", default="HUMAN_EARLY_HANDOFF")

    p_hs = sub.add_parser("human-stop", help="记录人类收工指令并停止派发新探索")
    p_hs.add_argument("--workspace", required=True)
    p_hs.add_argument("--reason", default="HUMAN_CLI_STOP")

    p_ae = sub.add_parser("advance-epoch", help="人类签署切入新纪元（ADVANCE_EPOCH）")
    p_ae.add_argument("--workspace", required=True)
    p_ae.add_argument("--rationale", default="人类 CLI 签署切入新纪元")

    args = parser.parse_args(argv)
    if args.cmd == "doctor":
        return cmd_doctor(include_models=bool(args.models))

    if args.cmd == "auth":
        if args.auth_cmd == "status":
            if args.harness:
                data: Any = verify_harness_auth(args.harness, include_models=bool(args.models))
            else:
                data = verify_all_harnesses(include_models=bool(args.models))
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        if args.auth_cmd == "login":
            res = run_official_login(args.harness, no_browser=bool(args.no_browser))
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok") else 1

    if args.cmd == "start":
        ws_resolved = Path(args.workspace).resolve()
        repo_root = Path(__file__).resolve().parents[2]
        if ws_resolved == repo_root or repo_root in ws_resolved.parents:
            print(
                f"[gw][WARNING] 工作区 {ws_resolved} 位于 GreatWall 源码仓库子树 ({repo_root}) 内，"
                "建议将课题/实测工作区放在独立外部目录以避免污染源码 Git 工作树！",
                file=sys.stderr,
                flush=True,
            )
        pool = parse_model_candidates([x.strip() for x in args.pool.split(",") if x.strip()]) if args.pool else None
        daemon = GreatWallDaemon(args.workspace, model_pool=pool)
        api = LocalControlApiServer(daemon)
        daemon.start_services()
        api_url = api.start()
        print(f"[gw] control_api={api_url} mcp_gateway={daemon.gateway.base_url}", flush=True)
        try:
            daemon.run_forever(max_idle_streak=args.max_idle_streak)
        except KeyboardInterrupt:
            pass
        finally:
            api.stop()
            daemon.stop()
        return 0

    if args.cmd == "status":
        print(json.dumps(_call_local_api(args.workspace, "GET", "/status"), ensure_ascii=False, indent=2))
        return 0
    if args.cmd in ("pause", "resume", "stop"):
        print(json.dumps(_call_local_api(args.workspace, "POST", f"/{args.cmd}", {}), ensure_ascii=False, indent=2))
        return 0
    if args.cmd in ("approve", "reject"):
        print(json.dumps(_call_local_api(args.workspace, "POST", f"/{args.cmd}", {"proposal_id": args.proposal_id}), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "takeover":
        print(json.dumps(_call_local_api(args.workspace, "POST", "/takeover", {"node_id": args.node_id, "reason": args.reason}), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "handback":
        print(json.dumps(_call_local_api(args.workspace, "POST", "/handback", {"node_id": args.node_id, "note": args.note}), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "mcp-chief":
        return ChiefStdioMcpServer(args.workspace).serve_stdio()
    if args.cmd == "init":
        contract = json.loads(Path(args.contract).read_text(encoding="utf-8"))
        if not isinstance(contract, dict):
            raise SystemExit("契约文件必须为 JSON 对象")
        res = dispatch_control_call("control_plane/init_parse0", {"workspace_root": str(Path(args.workspace).resolve()), **contract})
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if args.cmd == "pin-note":
        print(json.dumps(_call_local_api(args.workspace, "POST", "/pin_note", {"node_id": args.node_id, "note_md": args.note_md}), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "inject-agenda":
        print(json.dumps(_call_local_api(args.workspace, "POST", "/inject_agenda", {"question_id": args.question_id, "agenda_md": args.agenda_md}), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "amend-ruling":
        print(json.dumps(_call_local_api(args.workspace, "POST", "/amend_ruling", {"refresh_active_worktrees": not args.no_refresh}), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "early-handoff":
        print(json.dumps(_call_local_api(args.workspace, "POST", "/early_handoff", {"node_id": args.node_id, "reason": args.reason}), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "human-stop":
        print(json.dumps(_call_local_api(args.workspace, "POST", "/human_stop", {"reason": args.reason}), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "advance-epoch":
        print(json.dumps(_call_local_api(args.workspace, "POST", "/advance_epoch", {"rationale_md": args.rationale}), ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
