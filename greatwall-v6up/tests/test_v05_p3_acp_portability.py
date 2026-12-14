"""GreatWall Agent v0.5 阶段 3 多 Harness 纯净移植底座回归测试。

覆盖验证：
1. 双模 Per-Session 动态 MCP 网关：HMAC 令牌鉴权、物理屏蔽 control_plane/*、62% submit_holiday_bet 热挂载与
   SSE notifications/tools/list_changed、只读相位拦截、CONFERENCE_FORK 工具收口、Phase 0 SymPy 透传、stdio 透明代理桥；
2. 四家四策纯净去污启动器（Claude / Codex / Antigravity / OpenCode）：0 行 OAuth、绝不改 HOME、私有功能物理封杀；
3. 纯 Python ACP v2 + v1 双栈真实子进程验证：v2 非阻塞流 + permission 秒拒私有工具 + session/fork KV 保留策略 +
   Antigravity 假 end_turn 捕获 + 子进程崩溃合成取消态；
4. 8 条核心稳健防线：OS 休眠顺延、隐藏 Git Ref 85% 预快照零污染 HEAD、UTF-8 跨分片字节缓冲、密钥脱敏、Win 防劫持；
5. 本机 `python -m core_python.runtime.cli_doctor --harness all --json` 真机环境诊断。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core_python.mcp_server.control_plane.external_mcp_client import StdioMcpClient
from core_python.mcp_server.control_plane.phase0_ecosystem import save_phase0_ecosystem
from core_python.mcp_server.control_plane_dispatch import dispatch_control_call
from core_python.mcp_server.session_mcp_gateway import SessionMcpGateway
from core_python.runtime.acp_driver import AcpSessionDriver, SessionRequest
from core_python.runtime.cli_doctor import inspect_harness
from core_python.runtime.contracts import LocalAccessLevel, resolve_role_view
from core_python.runtime.hardening import (
    IncrementalJsonLineBuffer,
    OrphanProcessLedger,
    SleepAwareDeadline,
    build_hardened_env,
    create_hidden_git_snapshot,
    redact_sensitive_text,
    resolve_safe_realpath,
)
from core_python.runtime.sanitizers import (
    CLAUDE_NESTED_ENV_STRIP,
    SUPPORTED_HARNESSES,
    SanitizedLaunchSpec,
    build_sanitized_launch_spec,
)
from core_python.runtime.trace_projection import AcpSessionRegistry, export_acp_trace_to_worktree

SYMPY_SERVER_PATH = ROOT_DIR / "core_python" / "plugins" / "sympy_mcp_server.py"

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _NO_PROXY_OPENER.open(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        finally:
            exc.close()


class TestV05P3AcpPortability(unittest.TestCase):
    def test_1_session_mcp_gateway_auth_isolation_dynamic_mount_and_stdio_bridge(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gw_p3_gw_") as td:
            ws = Path(td) / "ws"
            ws.mkdir()
            dispatch_control_call(
                "control_plane/init_parse0",
                {
                    "workspace_root": str(ws),
                    "goal_and_completion_md": "测试 Per-Session 网关与多 Harness 移植",
                    "subquestions": [{"question_id": "Q1", "question_goal_md": "探索 Q1"}],
                    "stage": "STAGE2_EVOLVE",
                },
            )
            save_phase0_ecosystem(
                str(ws),
                {
                    "mcp_servers": [
                        {
                            "id": "sympy",
                            "transport": "stdio",
                            "command": [sys.executable, str(SYMPY_SERVER_PATH)],
                            "allowed_roles": ["explorer"],
                            "readonly_tools": ["sympy_simplify"],
                        }
                    ]
                },
            )

            with SessionMcpGateway() as gw:
                reg = gw.register_session(
                    session_id="gw-exp-p3",
                    workspace_root=str(ws),
                    role="explorer",
                    node_id="node_q1_aaaa1111",
                    phase="NORMAL",
                )
                url = reg["url"]
                bad_url = url.split("?")[0] + "?tok=wrong.token"

                # 1. 错误令牌返回 401
                code_401, _ = _post_json(bad_url, {"jsonrpc": "2.0", "id": 1, "method": "ping"})
                self.assertEqual(code_401, 401)

                # 2. initialize 返回 listChanged=True
                code_init, init_resp = _post_json(url, {"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {}})
                self.assertEqual(code_init, 200)
                self.assertTrue(init_resp["result"]["capabilities"]["tools"]["listChanged"])

                # 3. 物理屏蔽 control_plane/* 内部管理原语
                code_cp, cp_resp = _post_json(url, {"jsonrpc": "2.0", "id": 3, "method": "control_plane/schedule_snapshot", "params": {}})
                self.assertEqual(code_cp, 200)
                self.assertIn("error", cp_resp)
                self.assertEqual(cp_resp["error"]["code"], -32601)

                # 4. NORMAL 阶段隐藏 submit_holiday_bet，但可见 Phase 0 授权的 sympy_simplify（且携带真实精确 Schema）
                _, list_normal = _post_json(url, {"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
                by_name_normal = {t["name"]: t for t in list_normal["result"]["tools"]}
                names_normal = set(by_name_normal.keys())
                self.assertNotIn("submit_holiday_bet", names_normal)
                self.assertIn("sympy_simplify", names_normal)
                self.assertIn("expr", by_name_normal["sympy_simplify"]["inputSchema"]["properties"])
                self.assertIn("run_isolated_eval", names_normal)

                # 5. 通过网关直接调 Phase 0 外部 SymPy 工具（零 _meta，自动按 token 鉴权）
                _, sympy_resp = _post_json(
                    url,
                    {
                        "jsonrpc": "2.0",
                        "id": 5,
                        "method": "tools/call",
                        "params": {"name": "sympy_simplify", "arguments": {"expr": "(x**2 - 9)/(x - 3)"}},
                    },
                )
                self.assertFalse(sympy_resp["result"]["isError"])
                sympy_data = json.loads(sympy_resp["result"]["content"][0]["text"])
                self.assertEqual(sympy_data["data"]["result"]["structuredContent"]["expr"], "x + 3")

                # 6. 订阅 SSE 通知，随后切入 HOLIDAY_52 触发 notifications/tools/list_changed 并热挂载 submit_holiday_bet
                sse_received: list[str] = []

                def _listen_sse() -> None:
                    try:
                        with _NO_PROXY_OPENER.open(url, timeout=5) as resp:
                            for raw in resp:
                                line = raw.decode("utf-8", errors="replace")
                                sse_received.append(line)
                                if "notifications/tools/list_changed" in line:
                                    break
                    except Exception:
                        pass

                t_sse = threading.Thread(target=_listen_sse, daemon=True)
                t_sse.start()
                import time

                time.sleep(0.15)
                gw.set_session_phase("gw-exp-p3", phase="HOLIDAY_52", readonly=True, mount_holiday_bet=True)
                t_sse.join(timeout=3.0)
                self.assertTrue(any("notifications/tools/list_changed" in s for s in sse_received), sse_received)

                _, list_hol = _post_json(url, {"jsonrpc": "2.0", "id": 6, "method": "tools/list"})
                names_hol = {t["name"] for t in list_hol["result"]["tools"]}
                self.assertIn("submit_holiday_bet", names_hol)
                self.assertNotIn("run_isolated_eval", names_hol)  # 只读期已屏蔽

                # 7. 只读相位硬拦截 run_isolated_eval
                _, blocked_eval = _post_json(
                    url,
                    {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "run_isolated_eval", "arguments": {}}},
                )
                self.assertTrue(blocked_eval["result"]["isError"])

                # 8. CONFERENCE_FORK 仅暴露 read_conference_posts 与 submit_conference_statement
                gw.set_session_phase("gw-exp-p3", phase="CONFERENCE_FORK", readonly=True)
                _, list_conf = _post_json(url, {"jsonrpc": "2.0", "id": 8, "method": "tools/list"})
                names_conf = {t["name"] for t in list_conf["result"]["tools"]}
                self.assertEqual(
                    names_conf,
                    {"pull_lineage", "get_library_overview", "get_library_entry", "read_conference_posts", "submit_conference_statement"},
                )

                # 9. 自动降级轻量 stdio 代理桥 (--bridge-url) 直连同一 Per-Session 端点
                with StdioMcpClient(reg["stdio_bridge_argv"], cwd=str(ROOT_DIR), timeout_sec=15.0) as bridge_client:
                    b_tools = {t["name"] for t in bridge_client.list_tools()}
                    self.assertEqual(
                    b_tools,
                    {"pull_lineage", "get_library_overview", "get_library_entry", "read_conference_posts", "submit_conference_statement"},
                )

                # 10. 静态 MCP 宿主兼容模式 (static_holiday_declaration=True，如 Codex):
                #     NORMAL 与 HOLIDAY_BUFFER 在 tools/list 静态可见(护 KV Cache)但 tools/call 物理 LOCKED 拦截，
                #     切入 HOLIDAY_52 后无需宿主刷新 tools/list 即可放行（到达后端业务逻辑校验）
                reg_static = gw.register_session(
                    session_id="gw-exp-static",
                    workspace_root=str(ws),
                    role="explorer",
                    node_id="node_q1_aaaa1111",
                    phase="NORMAL",
                    static_holiday_declaration=True,
                )
                s_url = reg_static["url"]
                _, s_list_norm = _post_json(s_url, {"jsonrpc": "2.0", "id": 10, "method": "tools/list"})
                self.assertIn("submit_holiday_bet", {t["name"] for t in s_list_norm["result"]["tools"]})
                _, s_call_norm = _post_json(
                    s_url,
                    {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "submit_holiday_bet", "arguments": {}}},
                )
                self.assertTrue(s_call_norm["result"]["isError"])
                self.assertIn("LOCKED", s_call_norm["result"]["content"][0]["text"])
                gw.set_session_phase("gw-exp-static", phase="HOLIDAY_BUFFER", readonly=True, mount_holiday_bet=False)
                _, s_call_buf = _post_json(
                    s_url,
                    {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "submit_holiday_bet", "arguments": {}}},
                )
                self.assertTrue(s_call_buf["result"]["isError"])
                self.assertIn("LOCKED", s_call_buf["result"]["content"][0]["text"])

    def test_2_four_harness_sanitizers_preserve_home_and_block_private_features(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gw_p3_san_") as td:
            td_p = Path(td)
            ws = td_p / "ws"
            ws.mkdir()
            clean_root = td_p / "clean"
            fake_codex_home = td_p / "real_codex"
            (fake_codex_home / "skills" / "dirty-skill").mkdir(parents=True)
            (fake_codex_home / "plugins").mkdir(parents=True)
            (fake_codex_home / "auth.json").write_text('{"access_token":"real_user_token"}', encoding="utf-8")
            (fake_codex_home / "config.toml").write_text("multi_agent = true\n", encoding="utf-8")

            orig_home = os.environ.get("HOME")
            orig_userprofile = os.environ.get("USERPROFILE")
            orig_codex_home = os.environ.get("CODEX_HOME")
            orig_xdg_data = os.environ.get("XDG_DATA_HOME")
            os.environ["CODEX_HOME"] = str(fake_codex_home)
            os.environ["CLAUDECODE"] = "nested_dirty"
            os.environ["CLAUDE_CODE_SESSION_ID"] = "dirty_sid"
            os.environ["XDG_DATA_HOME"] = str(td_p / "real_xdg_data")
            try:
                # 1. Claude 去污
                c_spec = build_sanitized_launch_spec(
                    "claude",
                    role="library_verifier",
                    cwd=ws,
                    clean_root=clean_root,
                    system_prompt_md="# Blind Verifier",
                    stage1_blind_zero_tools=True,
                )
                for k in CLAUDE_NESTED_ENV_STRIP:
                    self.assertNotIn(k, c_spec.env)
                cc_opts = c_spec.session_meta["claudeCode"]["options"]
                self.assertEqual(cc_opts["settingSources"], [])
                self.assertEqual(cc_opts["plugins"], [])
                self.assertEqual(cc_opts["tools"], [])
                self.assertIn("EnterPlanMode", cc_opts["disallowedTools"])
                self.assertIn("Agent", cc_opts["disallowedTools"])
                self.assertEqual(c_spec.env.get("HOME"), orig_home)
                self.assertEqual(c_spec.env.get("USERPROFILE"), orig_userprofile)

                # 2. Codex 反向 Shadow CODEX_HOME
                x_spec = build_sanitized_launch_spec("codex", role="explorer", cwd=ws, clean_root=clean_root)
                shadow = Path(x_spec.env["CODEX_HOME"])
                self.assertTrue((shadow / "auth.json").exists())
                self.assertFalse((shadow / "skills").exists())
                self.assertFalse((shadow / "plugins").exists())
                cfg_txt = (shadow / "config.toml").read_text(encoding="utf-8")
                self.assertIn("enabled = false", cfg_txt)
                self.assertIn("multi_agent = false", cfg_txt)
                self.assertIn("multi_agent_v2 = false", cfg_txt)
                self.assertIn('web_search = "disabled"', cfg_txt)
                self.assertEqual(x_spec.env.get("HOME"), orig_home)

                # 3. Antigravity 空 --gemini-dir + 空 mcp_config.json
                a_spec = build_sanitized_launch_spec("antigravity", role="explorer", cwd=ws, clean_root=clean_root, system_prompt_md="# Exp")
                self.assertIn("--gemini-dir", a_spec.command)
                self.assertEqual(a_spec.env["AGY_CLI_DISABLE_AUTO_UPDATE"], "true")
                self.assertEqual(a_spec.session_meta["antigravity"]["mode"], "default")
                self.assertEqual(a_spec.session_meta["antigravity"]["systemPrompt"]["append"], "# Exp")
                mcp_empty = json.loads((Path(a_spec.clean_dir) / "config" / "mcp_config.json").read_text(encoding="utf-8"))
                self.assertEqual(mcp_empty, {"mcpServers": {}})
                self.assertIn("swarm", a_spec.denied_permission_tools)
                self.assertIn("invoke_subagent", a_spec.denied_permission_tools)

                # 4. OpenCode 保 XDG_DATA_HOME、隔离 CONFIG/STATE、原生 PermissionRuleset deny
                o_spec = build_sanitized_launch_spec("opencode", role="explorer", cwd=ws, clean_root=clean_root)
                self.assertEqual(o_spec.env["XDG_DATA_HOME"], str(td_p / "real_xdg_data"))
                self.assertNotEqual(o_spec.env["XDG_CONFIG_HOME"], o_spec.env["XDG_DATA_HOME"])
                oc_json = json.loads((Path(o_spec.env["OPENCODE_CONFIG_DIR"]) / "opencode.json").read_text(encoding="utf-8"))
                self.assertEqual(oc_json["permission"]["subagent"], "deny")
                self.assertEqual(oc_json["permission"]["websearch"], "deny")
                self.assertEqual(oc_json["permission"]["doom_loop"], "deny")
                self.assertEqual(oc_json["permission"]["execute"], "allow")
                self.assertEqual(oc_json["permission"]["bash"], "ask")
                o_ro = build_sanitized_launch_spec("opencode", role="conference_chair", cwd=ws, clean_root=clean_root / "ro_oc")
                oc_ro_json = json.loads((Path(o_ro.env["OPENCODE_CONFIG_DIR"]) / "opencode.json").read_text(encoding="utf-8"))
                self.assertEqual(oc_ro_json["permission"]["execute"], "allow")
                self.assertEqual(oc_ro_json["permission"]["shell"], "deny")
                self.assertEqual(oc_ro_json["permission"]["bash"], "deny")
                self.assertEqual(oc_ro_json["permission"]["write"], "deny")
                # 实机防坑锁死：必须写入 port=0 避免撞死 OpenCode Desktop 默认 28894 端口
                svc_json = json.loads((Path(o_spec.env["OPENCODE_CONFIG_DIR"]) / "opencode" / "service.json").read_text(encoding="utf-8"))
                self.assertEqual(svc_json.get("port"), 0)

                # 5. 正交 readonly=True 标志（如海报会冷启只读 explorer）：四家同标物理收口写与执行工具
                for h_name in ("claude", "codex", "antigravity", "opencode"):
                    ro_spec = build_sanitized_launch_spec(
                        h_name,
                        role="explorer",
                        cwd=ws,
                        clean_root=clean_root / f"ro_{h_name}",
                        readonly=True,
                    )
                    if h_name == "opencode":
                        ro_oc = json.loads((Path(ro_spec.env["OPENCODE_CONFIG_DIR"]) / "opencode.json").read_text(encoding="utf-8"))
                        for k in ("write", "edit", "patch", "bash", "shell", "code_execution"):
                            self.assertEqual(ro_oc["permission"][k], "deny")
                        self.assertEqual(ro_oc["permission"]["execute"], "allow")
                    elif h_name == "codex":
                        self.assertEqual(ro_spec.initial_mode_id, "read-only")
                        self.assertTrue({"write", "edit", "apply_patch"}.issubset(ro_spec.denied_permission_tools))
                    elif h_name == "claude":
                        self.assertIn("Write", ro_spec.denied_permission_tools)
                        self.assertIn("Bash", ro_spec.denied_permission_tools)
                    else:
                        self.assertIn("write_file", ro_spec.denied_permission_tools)
                        self.assertIn("run_command", ro_spec.denied_permission_tools)
            finally:
                for k, old in (
                    ("CODEX_HOME", orig_codex_home),
                    ("XDG_DATA_HOME", orig_xdg_data),
                ):
                    if old is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = old
                os.environ.pop("CLAUDECODE", None)
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)

    def test_3_acp_driver_v2_permission_deny_fork_agy_fake_end_and_crash_synthesis(self) -> None:
        fake_acp_script = r"""
import json, sys
mode = sys.argv[1]
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    m = msg.get("method")
    mid = msg.get("id")
    if m == "initialize":
        pv = 2 if mode == "v2" else 1
        out = {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": pv, "agentCapabilities": {"fork": True, "usageReporting": True}}}
        sys.stdout.write(json.dumps(out) + "\n"); sys.stdout.flush()
    elif m == "session/new":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "acp-s1"}}) + "\n"); sys.stdout.flush()
    elif m == "session/fork":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "acp-s1-fork"}}) + "\n"); sys.stdout.flush()
    elif m == "session/close":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {}}) + "\n"); sys.stdout.flush()
    elif m == "session/prompt":
        if mode == "v2":
            # 非阻塞立即返回 messageId
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"messageId": "m1"}}) + "\n"); sys.stdout.flush()
            # 试图调私有工具 swarm，验证驱动立刻秒拒
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0", "id": 9001, "method": "session/request_permission",
                "params": {"toolCall": {"title": "swarm"}, "options": [{"optionId": "deny_opt", "kind": "reject_always"}, {"optionId": "ok_opt", "kind": "allow_once"}]}
            }) + "\n"); sys.stdout.flush()
            perm_resp = json.loads(sys.stdin.readline())
            chosen = perm_resp["result"]["outcome"]["optionId"]
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0", "method": "session/update",
                "params": {"update": {"sessionUpdate": "usage_update", "used": 45678, "size": 200000}}
            }) + "\n"); sys.stdout.flush()
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0", "method": "session/update",
                "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": f"中文测试🧪 perm={chosen}"}, "usage": {"totalTokens": 12345, "inputTokens": 3210}}}
            }) + "\n"); sys.stdout.flush()
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0", "method": "session/update",
                "params": {"update": {"sessionUpdate": "state_update", "state": "idle", "stopReason": "end_turn", "background": [{"id": "bg1", "kind": "terminal"}]}}
            }) + "\n"); sys.stdout.flush()
        elif mode == "agy_err":
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0", "method": "session/update",
                "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "半截输出\n⚠ agent executor error: rate limit"}}}
            }) + "\n"); sys.stdout.flush()
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}}) + "\n"); sys.stdout.flush()
        elif mode == "crash":
            sys.exit(2)
""".strip()

        with tempfile.TemporaryDirectory(prefix="gw_p3_acp_") as td:
            td_p = Path(td)
            agent_py = td_p / "fake_acp.py"
            agent_py.write_text(fake_acp_script, encoding="utf-8")
            ledger = OrphanProcessLedger(td_p / "orphans.json")

            # 1) ACP v2 全流程（非阻塞流、秒拒私有 swarm、usage 采集、background 追踪、session/fork、session/close）
            spec_v2 = SanitizedLaunchSpec(
                harness="codex",
                command=[sys.executable, str(agent_py), "v2"],
                env=build_hardened_env(),
                cwd=str(td_p),
                clean_dir=str(td_p),
                denied_permission_tools=frozenset({"swarm"}),
                supports_fork=True,
            )
            with AcpSessionDriver(spec_v2, orphan_ledger=ledger) as drv:
                self.assertTrue(drv.capabilities.supports_acp_v2)
                self.assertTrue(drv.capabilities.supports_fork)
                sid = drv.open_session(SessionRequest(session_id="exp-1", role="explorer", cwd=str(td_p), workspace_root=str(td_p)))
                self.assertEqual(sid, "acp-s1")
                # 回归锁死：只读相位下绝不误杀 Codex 携带 is_mcp_tool_approval=True 的 MCP 工具审批，仍硬拦原生写入命令
                drv._readonly_acp_sids.add("acp-s1")
                denied_mcp, _ = drv._is_permission_denied({
                    "sessionId": "acp-s1",
                    "title": "Run MCP tool?",
                    "subject": {"toolCall": {"kind": "execute", "title": "greatwall: submit_holiday_bet"}},
                    "_meta": {"is_mcp_tool_approval": True},
                })
                self.assertFalse(denied_mcp)
                denied_shell, _ = drv._is_permission_denied({
                    "sessionId": "acp-s1",
                    "title": "Set-Content -Path x.txt",
                    "subject": {"toolCall": {"kind": "execute", "title": "Set-Content -Path x.txt"}},
                })
                self.assertTrue(denied_shell)
                drv._readonly_acp_sids.discard("acp-s1")
                out = drv.run_turn("exp-1", "hi")
                self.assertTrue(out.ok)
                self.assertEqual(out.protocol_version, "v2")
                self.assertIn("中文测试🧪 perm=deny_opt", out.assistant_text)
                self.assertEqual(out.denied_tool_attempts, ["swarm"])
                self.assertEqual(out.context_used_tokens, 45678)
                self.assertEqual(out.usage_tokens, 45678)
                self.assertEqual(out.input_tokens, 3210)
                self.assertEqual(len(out.background_tasks), 1)
                fork_sid = drv.open_session(
                    SessionRequest(session_id="exp-1-conf", role="explorer", cwd=str(td_p), workspace_root=str(td_p), fork_from_session_id="exp-1")
                )
                self.assertEqual(fork_sid, "acp-s1-fork")
                drv.close_session("exp-1-conf")
            self.assertEqual(ledger.list_entries(), [])

            # 2) Antigravity 假 end_turn 捕获
            spec_agy = SanitizedLaunchSpec(
                harness="antigravity",
                command=[sys.executable, str(agent_py), "agy_err"],
                env=build_hardened_env(),
                cwd=str(td_p),
                clean_dir=str(td_p),
                supports_fork=False,
            )
            with AcpSessionDriver(spec_agy) as drv_agy:
                drv_agy.open_session(SessionRequest(session_id="agy-1", role="explorer", cwd=str(td_p), workspace_root=str(td_p)))
                out_agy = drv_agy.run_turn("agy-1", "hi")
                self.assertFalse(out_agy.ok)
                self.assertEqual(out_agy.stop_reason, "agy_executor_error")

            # 3) 崩溃合成取消态（绝不永久挂起）
            spec_crash = SanitizedLaunchSpec(
                harness="claude",
                command=[sys.executable, str(agent_py), "crash"],
                env=build_hardened_env(),
                cwd=str(td_p),
                clean_dir=str(td_p),
            )
            with AcpSessionDriver(spec_crash) as drv_c:
                drv_c.open_session(SessionRequest(session_id="cr-1", role="explorer", cwd=str(td_p), workspace_root=str(td_p)))
                out_c = drv_c.run_turn("cr-1", "boom", timeout_sec=5.0)
                self.assertFalse(out_c.ok)
                self.assertTrue(out_c.stop_reason.startswith("cancelled"))

        # 4) 唯一视图真相源 RoleViewSpec：海报会只读 Fork 与 S1/S2 盲审工具互斥
        part_view = resolve_role_view("conference_participant")
        self.assertEqual(part_view.canonical_role, "explorer")
        self.assertEqual(part_view.local_access, LocalAccessLevel.READONLY)
        self.assertIn("submit_conference_statement", part_view.mcp_tools)
        self.assertNotIn("run_isolated_eval", part_view.mcp_tools)
        s1_view = resolve_role_view("library_verifier", stage="S1")
        s2_view = resolve_role_view("library_verifier", stage="S2")
        self.assertEqual(s1_view.local_access, LocalAccessLevel.NONE)
        self.assertEqual(s2_view.local_access, LocalAccessLevel.WORKSPACE_RW)
        self.assertIn("submit_stage1_triage_decision", s1_view.mcp_tools)
        self.assertNotIn("submit_stage2_verify_verdict", s1_view.mcp_tools)
        self.assertIn("submit_stage2_verify_verdict", s2_view.mcp_tools)
        self.assertNotIn("submit_stage1_triage_decision", s2_view.mcp_tools)

    def test_4_hardening_defenses_sleep_git_snap_utf8_redaction_and_doctor(self) -> None:
        # 1. OS 合盖休眠顺延超时（wall 跳跃 120s 而 monotonic 仅走 1s）
        fake_mono = [100.0]
        fake_wall = [1000.0]
        dl = SleepAwareDeadline(30.0, mono_fn=lambda: fake_mono[0], wall_fn=lambda: fake_wall[0])
        fake_mono[0] += 1.0
        fake_wall[0] += 121.0  # 漂移 120s > 15s
        rem = dl.remaining_sec()
        self.assertGreater(dl.total_sleep_extended_sec, 110.0)
        self.assertGreater(rem, 140.0)

        # 2. 原始字节增量缓冲：中文 + Emoji 跨 3 字节边界劈裂后 100% 完整还原
        buf = IncrementalJsonLineBuffer()
        wire = (json.dumps({"text": "长城科研引擎🚀无损UTF8解析"}, ensure_ascii=False) + "\n").encode("utf-8")
        collected: list[dict] = []
        for i in range(0, len(wire), 2):  # 故意每 2 字节切断 3/4 字节字符
            collected.extend(buf.feed(wire[i : i + 2]))
        self.assertEqual(len(collected), 1)
        self.assertEqual(collected[0]["text"], "长城科研引擎🚀无损UTF8解析")

        # 3. 密钥与令牌脱敏
        dirty = "Authorization: Bearer abcdef1234567890 url=http://127.0.0.1:9999/mcp/s/1?tok=secret.sig key=sk-proj1234567890abcdef"
        clean = redact_sensitive_text(dirty)
        self.assertNotIn("abcdef1234567890", clean)
        self.assertNotIn("secret.sig", clean)
        self.assertNotIn("sk-proj1234567890abcdef", clean)
        self.assertIn("[REDACTED]", clean)

        # 4. 禁止篡改 HOME；Windows 必设 NoDefaultCurrentDirectoryInExePath=1
        with self.assertRaises(ValueError):
            build_hardened_env(overrides={"HOME": "/tmp/fake"})
        env = build_hardened_env()
        if os.name == "nt":
            self.assertEqual(env.get("NoDefaultCurrentDirectoryInExePath"), "1")

        # 5. 隐藏 Git Ref 85% 预快照零污染 HEAD
        with tempfile.TemporaryDirectory(prefix="gw_p3_git_") as td:
            wt = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=str(wt), check=True)
            subprocess.run(["git", "config", "user.email", "test@greatwall.local"], cwd=str(wt), check=True)
            subprocess.run(["git", "config", "user.name", "GreatWall"], cwd=str(wt), check=True)
            (wt / "base.txt").write_text("v1\n", encoding="utf-8")
            subprocess.run(["git", "add", "base.txt"], cwd=str(wt), check=True)
            subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=str(wt), check=True)
            head_before = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(wt), text=True).strip()

            (wt / "untracked_exp.py").write_text("x = 42\n", encoding="utf-8")
            snap = create_hidden_git_snapshot(wt, "node_q1_99999999", label="handoff85")
            self.assertTrue(snap["ok"], snap)
            self.assertTrue(snap["ref"].startswith("refs/greatwall/snap/node_q1_99999999/"))
            head_after = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(wt), text=True).strip()
            self.assertEqual(head_before, head_after)
            # 快照确实保存了未跟踪的新实验文件
            files_in_snap = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", snap["ref"]], cwd=str(wt), text=True)
            self.assertIn("untracked_exp.py", files_in_snap)

            # 路径逃逸检测
            _, inside = resolve_safe_realpath(wt / "nested" / "new_file.py", root_dir=wt)
            _, outside = resolve_safe_realpath(wt.parent / "outside.txt", root_dir=wt)
            self.assertTrue(inside)
            self.assertFalse(outside)

        # 6. 四家 cli_doctor 只读体检全绿
        for h in SUPPORTED_HARNESSES:
            info = inspect_harness(h, live_canary=False)
            self.assertEqual(info["harness"], h)
            self.assertTrue(info["home_preserved"])

    def test_5_trace_projection_content_extraction_idle_watchdog_and_session_registry(self) -> None:
        """验证：活跃思考流不被短静止看门狗误杀、tool_call_update.content 正文无损采集、.greatwall_trace/ 投影与持久化索引。"""
        fake_stream_script = r"""
import json, sys, time
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    m = msg.get("method")
    mid = msg.get("id")
    if m == "initialize":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": 1, "agentCapabilities": {"fork": True}}}) + "\n")
        sys.stdout.flush()
    elif m == "session/new":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "acp-stream-99"}}) + "\n")
        sys.stdout.flush()
    elif m == "session/prompt":
        # 持续每 0.25s 吐思考块共 1.0s（超过 idle_timeout=0.6s 但每次都刷新看门狗，绝不能误杀！）
        for i in range(4):
            time.sleep(0.25)
            sys.stdout.write(json.dumps({
                "jsonrpc": "2.0", "method": "session/update",
                "params": {"update": {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": f"深度推演段落{i}: 验证二步邻域约束。"}}}
            }) + "\n")
            sys.stdout.flush()
        # 模拟 OpenCode 风格：rawOutput 仅 metadata 空壳，真实 stdout 在 content 数组里
        sys.stdout.write(json.dumps({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"update": {
                "sessionUpdate": "tool_call_update", "toolCallId": "tc_1", "title": "python verify.py", "status": "completed",
                "rawInput": {"command": "python verify.py"},
                "rawOutput": {"metadata": {"truncated": False}},
                "content": [{"type": "content", "content": {"type": "text", "text": "EXACT_STDOUT_RESULT: n=19 m=38 C3=0 C4=0 PASS"}}],
            }}
        }) + "\n")
        sys.stdout.flush()
        sys.stdout.write(json.dumps({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "验证全部通过。"}}}
        }) + "\n")
        sys.stdout.flush()
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}}) + "\n")
        sys.stdout.flush()
""".strip()

        with tempfile.TemporaryDirectory(prefix="gw_p3_trace_") as td:
            td_p = Path(td)
            wt = td_p / "wt"
            wt.mkdir()
            agent_py = td_p / "fake_stream.py"
            agent_py.write_text(fake_stream_script, encoding="utf-8")
            trace_jsonl = td_p / "traces" / "s1.jsonl"
            spec = SanitizedLaunchSpec(
                harness="opencode",
                command=[sys.executable, str(agent_py)],
                env=build_hardened_env(),
                cwd=str(wt),
                clean_dir=str(td_p),
            )
            with AcpSessionDriver(spec) as drv:
                acp_sid = drv.open_session(SessionRequest(session_id="exp-stream", role="explorer", cwd=str(wt), workspace_root=str(wt)))
                self.assertEqual(acp_sid, "acp-stream-99")
                self.assertEqual(drv.get_acp_session_id("exp-stream"), "acp-stream-99")
                # idle_timeout_sec=0.6 < 总耗时 1.0s，因思考流活跃刷新看门狗必须成功不误杀！
                out = drv.run_turn("exp-stream", "深度思考测试", timeout_sec=5.0, idle_timeout_sec=0.6, trace_jsonl_path=trace_jsonl)
                self.assertTrue(out.ok, out.error_message)
                self.assertIn("验证全部通过", out.assistant_text)

            # 导出 .greatwall_trace/INDEX.md + trace.md，验证思考流与 content 正文 100% 完整保留
            proj = export_acp_trace_to_worktree(trace_jsonl, wt, stage="REFLECT_37", session_id="exp-stream")
            self.assertTrue(proj["ok"], proj)
            trace_md = (wt / ".greatwall_trace" / "trace.md").read_text(encoding="utf-8")
            index_md = (wt / ".greatwall_trace" / "INDEX.md").read_text(encoding="utf-8")
            self.assertIn("### Thinking", trace_md)
            self.assertIn("深度推演段落3", trace_md)
            self.assertIn("EXACT_STDOUT_RESULT: n=19 m=38 C3=0 C4=0 PASS", trace_md)
            self.assertIn("L", index_md)

            # 持久化会话注册表跨重启读写验证
            reg = AcpSessionRegistry(td_p / "acp_sessions.json")
            reg.upsert("exp-stream", harness="opencode", acp_session_id="acp-stream-99", role="explorer", model_id="dsf", cwd=str(wt))
            reloaded = AcpSessionRegistry(td_p / "acp_sessions.json").get("exp-stream")
            self.assertIsNotNone(reloaded)
            self.assertEqual(reloaded["acp_session_id"], "acp-stream-99")

    def test_6_codex_shadow_auth_monotonic_sync_prevents_rotation_drift(self) -> None:
        """验证非管理员 Windows 回退 copy 模式下，Codex 刷新后的新 OAuth auth.json 单调回写且绝不倒灌旧凭据。"""
        from core_python.runtime.sanitizers import sync_refreshed_auth_back

        with tempfile.TemporaryDirectory(prefix="gw_p3_authsync_") as td:
            td_p = Path(td)
            src = td_p / "home_auth.json"
            sh = td_p / "shadow_auth.json"
            src.write_text(
                json.dumps({"tokens": {"access_token": "old_tok"}, "last_refresh": "2026-11-26T10:00:00Z"}),
                encoding="utf-8",
            )
            sh.write_text(
                json.dumps({"tokens": {"access_token": "new_tok"}, "last_refresh": "2026-12-12T03:00:00Z"}),
                encoding="utf-8",
            )
            # 1. 新时间戳单调推进回写成功
            self.assertEqual(sync_refreshed_auth_back([(str(sh), str(src))]), 1)
            self.assertEqual(json.loads(src.read_text(encoding="utf-8"))["tokens"]["access_token"], "new_tok")

            # 2. 旧影子绝不倒灌覆盖新源
            sh.write_text(
                json.dumps({"tokens": {"access_token": "stale_tok"}, "last_refresh": "2026-11-26T10:00:00Z"}),
                encoding="utf-8",
            )
            self.assertEqual(sync_refreshed_auth_back([(str(sh), str(src))]), 0)
            self.assertEqual(json.loads(src.read_text(encoding="utf-8"))["tokens"]["access_token"], "new_tok")

            # 3. 损坏 JSON 影子绝不破坏源文件
            sh.write_text("{broken json", encoding="utf-8")
            self.assertEqual(sync_refreshed_auth_back([(str(sh), str(src))]), 0)
            self.assertEqual(json.loads(src.read_text(encoding="utf-8"))["tokens"]["access_token"], "new_tok")

    def test_7_hardening_guards_claude_api_key_and_gateway_bound_schema_strip(self) -> None:
        """验证 M-01/M-02 环境加固、M-18 Claude 显式 API-Key 防封阻断与 SessionMcpGateway 绑定字段 Schema 剥离。"""
        from core_python.mcp_server.session_mcp_gateway import SessionMcpGateway, _TOOL_DEF_BY_NAME
        from core_python.runtime.claude_sdk_driver import ClaudeApiKeyRequiredError, ClaudeSdkDriver
        from core_python.runtime.hardening import build_hardened_env
        from core_python.runtime.contracts import SessionSpec

        env = build_hardened_env(base_env={"HTTP_PROXY": "http://127.0.0.1:7890"})
        self.assertIn("127.0.0.1", env["NO_PROXY"])
        self.assertIn("localhost", env["no_proxy"])
        self.assertEqual(env["OMP_NUM_THREADS"], "2")
        self.assertEqual(env["OPENBLAS_NUM_THREADS"], "2")

        old_key = os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            with self.assertRaises(ClaudeApiKeyRequiredError):
                ClaudeSdkDriver().open_session(
                    SessionSpec(logical_sid="t_block", role="explorer", cwd=".", workspace_root=".", mcp_url="http://127.0.0.1:1/mcp")
                )
        finally:
            if old_key is not None:
                os.environ["ANTHROPIC_API_KEY"] = old_key

        with tempfile.TemporaryDirectory(prefix="gw_p3_schema_") as td:
            gw = SessionMcpGateway()
            gw.start()
            try:
                gw.register_session(
                    session_id="exp-schema-1",
                    workspace_root=td,
                    role="explorer",
                    node_id="node_q1_abc",
                    conference_id="wc_1",
                )
                binding = gw._sessions["exp-schema-1"]
                defs, _, _ = gw._compute_visible_tools(binding)
                by_name = {d["name"]: d for d in defs}
                self.assertIn("run_isolated_eval", by_name)
                self.assertNotIn("node_id", by_name["run_isolated_eval"]["inputSchema"].get("required", []))
                # 确认绝未污染全局单例
                self.assertIn("node_id", _TOOL_DEF_BY_NAME["run_isolated_eval"]["inputSchema"].get("required", []))
            finally:
                gw.stop()


if __name__ == "__main__":
    unittest.main()
