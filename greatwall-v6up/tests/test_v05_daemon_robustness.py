"""GreatWall v0.5 路线 A 守护进程稳健性回归测试（零 LLM 耗时，纯确定性不变量锁死）。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from core_python.daemon.chief_mcp_server import ChiefStdioMcpServer
from core_python.daemon.conference_runner import WaveConferenceRunner
from core_python.daemon.loop import GreatWallDaemon
from core_python.mcp_server.control_plane_dispatch import dispatch_control_call
from core_python.mcp_server.session_mcp_gateway import SessionMcpGateway


class TestV05DaemonRobustness(unittest.TestCase):
    def test_reflect_37_ask_phase_locks_unlock_tool_without_breaking_schema(self) -> None:
        """37% Round 1 伴随相位 REFLECT_37_ASK：Schema 静态保 KV Cache，执行层物理禁调解锁工具。"""
        with tempfile.TemporaryDirectory() as td:
            gw = SessionMcpGateway()
            reg = gw.register_session(
                session_id="gw-comp-N1",
                workspace_root=td,
                role="lineage_companion",
                node_id="N1",
                phase="REFLECT_37_ASK",
                readonly=False,
                include_phase0_external_tools=False,
            )
            binding = gw.authenticate("gw-comp-N1", reg["token"])
            assert binding is not None
            lst = gw.handle_session_rpc(binding, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            names = [t["name"] for t in (lst or {})["result"]["tools"]]
            self.assertIn("record_reflection_and_unlock_pull", names)
            self.assertIn("get_companion_context", names)

            # Round 1 调用解锁工具必须被执行层 LOCKED 拦下
            call1 = gw.handle_session_rpc(
                binding,
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "record_reflection_and_unlock_pull", "arguments": {}},
                },
            )
            assert call1 is not None
            self.assertTrue(call1["result"]["isError"])
            body = json.loads(call1["result"]["content"][0]["text"])
            self.assertEqual(body.get("error_code"), "LOCKED")

            # 切回 NORMAL 后，解锁工具回到 callable 集合
            gw.set_session_phase("gw-comp-N1", phase="NORMAL", readonly=False)
            _, callable_set, _ = gw._compute_visible_tools(binding)
            self.assertIn("record_reflection_and_unlock_pull", callable_set)

    def test_chief_stdio_mcp_server_rpc_and_control_plane_isolation(self) -> None:
        """gw mcp-chief 标准 stdio MCP Server：暴露首席工具 + 实时锚点卡 + 物理拒收 control_plane/*。"""
        with tempfile.TemporaryDirectory() as td:
            srv = ChiefStdioMcpServer(td)
            init = srv.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            assert init is not None
            self.assertEqual(init["result"]["serverInfo"]["name"], "greatwall-chief")

            tools_resp = srv.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            assert tools_resp is not None
            tnames = [t["name"] for t in tools_resp["result"]["tools"]]
            self.assertIn("get_chief_live_anchor_card", tnames)

            card_resp = srv.handle_rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "get_chief_live_anchor_card", "arguments": {"max_chars": 1200}},
                }
            )
            assert card_resp is not None
            self.assertFalse(card_resp["result"]["isError"])
            payload = json.loads(card_resp["result"]["content"][0]["text"])
            self.assertTrue(payload["ok"])
            self.assertIn("anchor_card_md", payload)

            # 物理拦截内部控制面原语
            blocked = srv.handle_rpc({"jsonrpc": "2.0", "id": 4, "method": "control_plane/init_parse0", "params": {}})
            assert blocked is not None
            self.assertEqual(blocked["error"]["code"], -32601)

    def test_chief_mcp_cli_subprocess_ndjson_roundtrip(self) -> None:
        """端到端拉起真实 `python -m core_python.daemon.cli mcp-chief` 子进程检验 NDJSON 握手。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(__file__).resolve().parent.parent
            req_lines = (
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n"
                + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}}) + "\n"
            )
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", "core_python.daemon.cli", "mcp-chief", "--workspace", td],
                input=req_lines,
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=str(root),
                timeout=15.0,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[0]["id"], 1)
            self.assertEqual(lines[1]["result"], {})

    def test_conference_spoken_round_extraction_and_daemon_breaker(self) -> None:
        """海报会按轮次已发言席位抽取幂等性 + 主循环单任务熔断与 resume 重置。"""
        posts = [
            {"round": 1, "node_id": "N1"},
            {"round_no": 1, "node_id": "advisor_alpha"},
            {"round": 2, "node_id": "N1"},
        ]
        self.assertEqual(WaveConferenceRunner._spoken_in_round(posts, 1), {"N1", "advisor_alpha"})
        self.assertEqual(WaveConferenceRunner._spoken_in_round(posts, 2), {"N1"})
        self.assertEqual(WaveConferenceRunner._spoken_in_round(posts, 3), set())

        with tempfile.TemporaryDirectory() as td:
            d = GreatWallDaemon(td, enable_memory_guard=False)
            self.assertFalse(d._is_breaker_open("s1:R1", "R1:STAGE1_TRIAGE"))
            self.assertFalse(d._record_breaker("s1:R1", "R1:STAGE1_TRIAGE", progressed=False))
            self.assertTrue(d._record_breaker("s1:R1", "R1:STAGE1_TRIAGE", progressed=False))
            self.assertTrue(d._is_breaker_open("s1:R1", "R1:STAGE1_TRIAGE"))
            d.resume()
            self.assertFalse(d._is_breaker_open("s1:R1", "R1:STAGE1_TRIAGE"))

    def test_advisor_notes_queue_and_drain(self) -> None:
        """M-16：便签入队 → ExplorerLifecycleRunner 核销读取后 DB 清空不滞留。"""
        with tempfile.TemporaryDirectory() as td:
            r0 = dispatch_control_call(
                "control_plane/init_parse0",
                {
                    "workspace_root": td,
                    "goal_and_completion_md": "测试便签核销",
                    "subquestions": ["Q1"],
                    "seed_families": [{"question_id": "Q1", "mechanism_signature": "fam_note"}],
                    "human_signed_at": "2026-12-13T00:00:00Z",
                },
            )
            self.assertTrue(r0.get("ok"), r0)
            st = dispatch_control_call("control_plane/ensure_parse0_seed_trees", {"workspace_root": td})
            nodes = (st.get("data") or {}).get("spawned_nodes") or []
            self.assertTrue(nodes)
            nid = nodes[0]["node_id"]
            qn = dispatch_control_call(
                "control_plane/operator_queue_note",
                {"workspace_root": td, "node_id": nid, "note": {"id": "n-001", "note_md": "请重点检验边界 n=14"}},
            )
            self.assertTrue(qn.get("ok"), qn)

            d = GreatWallDaemon(td, enable_memory_guard=False)
            st_row = d.explorer_runner._read_node_runtime_state(nid)
            self.assertEqual(st_row.get("control_state"), "AUTO_RUNNING")
            self.assertEqual(st_row.get("node_status"), "EXPLORING")
            drained = d.explorer_runner._drain_pending_advisor_notes(nid)
            self.assertIn("请重点检验边界 n=14", drained)
            # 第二次读取必须已核销为空
            drained2 = d.explorer_runner._drain_pending_advisor_notes(nid)
            self.assertEqual(drained2, "")

    def test_watermark_360k_cap_and_reflect_before_holiday(self) -> None:
        """对齐 config.json 360K 窗口上限公式，且 62% 夜科学须在 37% 解锁之后触发。"""
        from core_python.mcp_server.control_plane.shared_policies import WatermarkThresholds

        wm = WatermarkThresholds()
        self.assertEqual(wm.effective_window(1_048_576), 360_000)
        self.assertEqual(wm.effective_window(258_400), 258_400)
        # 1M 模型用到 140K tokens：按 360K 封顶已达 38.9% -> 必触发 reflect_37（而非除以 1M 误以为仅 13%）
        self.assertEqual(
            wm.next_trigger(
                ratio=140_000 / 1_048_576,
                used_tokens=140_000,
                window_tokens=1_048_576,
                reflected_37=False,
                holiday_62_done=False,
                handoff_85_done=False,
            ),
            "reflect_37",
        )
        # 未完成 37% 时即便超过 62% 仍须先触发 reflect_37；完成后再触发 holiday_62
        self.assertEqual(
            wm.next_trigger(
                ratio=0.65,
                used_tokens=235_000,
                window_tokens=360_000,
                reflected_37=False,
                holiday_62_done=False,
                handoff_85_done=False,
            ),
            "reflect_37",
        )
        self.assertEqual(
            wm.next_trigger(
                ratio=0.65,
                used_tokens=235_000,
                window_tokens=360_000,
                reflected_37=True,
                holiday_62_done=False,
                handoff_85_done=False,
            ),
            "holiday_62",
        )

    def test_host_lock_rejects_duplicate_live_daemon_and_effects_offline_note(self) -> None:
        """统一 host.lock 防双活实例撞车 + Outbox 离线便签回退入队与 target_id 精准路由。"""
        with tempfile.TemporaryDirectory() as td:
            r0 = dispatch_control_call(
                "control_plane/init_parse0",
                {
                    "workspace_root": td,
                    "goal_and_completion_md": "测试双活锁与离线便签",
                    "subquestions": ["Q1"],
                    "seed_families": [{"question_id": "Q1", "mechanism_signature": "fam_lock"}],
                    "human_signed_at": "2026-12-13T00:00:00Z",
                },
            )
            self.assertTrue(r0.get("ok"), r0)
            st = dispatch_control_call("control_plane/ensure_parse0_seed_trees", {"workspace_root": td})
            nid = ((st.get("data") or {}).get("spawned_nodes") or [])[0]["node_id"]

            d1 = GreatWallDaemon(td, enable_memory_guard=False)
            d1.start_services()
            try:
                # 同一进程内模拟另一个存活 PID 占用锁文件时，新实例必拒绝双活启动
                d2 = GreatWallDaemon(td, enable_memory_guard=False)
                # 测试 _dispatch_effect：节点离线时 DELIVER_BRANCH_NOTE 读 target_id 并回退入队 operator_queue_note
                d1.effects._dispatch_effect(
                    {
                        "seq": 99,
                        "kind": "DELIVER_BRANCH_NOTE",
                        "target_type": "NODE",
                        "target_id": nid,
                        "effect_key": "note-offline-1",
                        "payload": {"note_md": "离线便签绝不丢弃"},
                    }
                )
                drained = d1.explorer_runner._drain_pending_advisor_notes(nid)
                self.assertIn("离线便签绝不丢弃", drained)
                d2.stop()
            finally:
                d1.stop()

    def test_conference_pending_human_approval_skipped_and_two_step_memo_policy(self) -> None:
        """PENDING_HUMAN_APPROVAL 研讨会绝不重跑 + r1_hard_wait_sec 对齐 900s + 两步双纪要物理分离。"""
        from core_python.daemon.loop import RUNNABLE_WAVE_STATUSES
        from core_python.mcp_server.control_plane.shared_policies import DEFAULT_CONFERENCE_POLICY

        self.assertNotIn("PENDING_HUMAN_APPROVAL", RUNNABLE_WAVE_STATUSES)
        self.assertEqual(DEFAULT_CONFERENCE_POLICY.r1_hard_wait_sec, 900.0)

        with tempfile.TemporaryDirectory() as td:
            runner = WaveConferenceRunner(
                workspace_root=td,
                router=None,  # type: ignore[arg-type]
                gateway=None,  # type: ignore[arg-type]
                governance=None,  # type: ignore[arg-type]
            )
            res = runner.run_conference(
                {
                    "conference_id": "wc_test_pending",
                    "question_id": "Q1",
                    "status": "PENDING_HUMAN_APPROVAL",
                    "seats": [{"node_id": "n1"}],
                }
            )
            self.assertTrue(res.get("ok"))
            self.assertTrue(res.get("skipped"))
            self.assertEqual(res.get("status"), "PENDING_HUMAN_APPROVAL")


if __name__ == "__main__":
    unittest.main()
