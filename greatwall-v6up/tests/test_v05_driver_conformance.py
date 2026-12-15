"""GreatWall v0.5.0-alpha.2 全量 36 项缺陷清零与防腐契约合规测试套件。

覆盖核心契约与历史深坑（全部离线确定性验证，零真实模型费用）：
1. 唯一真相源 `RoleViewSpec`、S1/S2 盲审互斥、旁观/终裁互斥、伴随参会物理退役、双轨文件清退；
2. 唯一 420s 流式静止看门狗（在途工具自动续命、显式 soft_deadline 按需生效）；
3. 四家防腐适配器物理摩擦：Codex reasoning 落盘 + NONE/READONLY 严隔离 + set_readonly()、
   Antigravity set_model -32602 重试防静默降级 + 同 cwd 原工作树 Fork；
4. `gw mcp-chief` 宿主身份 kwargs 透传（#36）与 `chief_get_node_recent_activity`（#16）；
5. `MultiHarnessRouter` 实时读取 DB `model_routing_json` 热更（#28）与全院对称反同构避让（#16, #27）；
6. 微观 0% 全卷零截断开局（#5）、伴随三阶段分段模板（#2）、37% 完整 INDEX + 诊断回喂（#3, #24）、
   62% 脱锚双拍（#4）、85% 全程只读双拍（#1）、退修首轮自然退场（#6）、SYNTHESIS 不跳 PRE_SPAWN（#25）、
   续推无盲审误导（#26）、先封存再释槽顺序（#23）；
7. 宏观双场盲对称（#7）、R2 洗牌+拥挤度（#8）、R3 定向回读（#9）、两步双纪要（#10）、三席并发（#11, #35）、
   0 末端冷启动（#32）、零假成功放水（#33）、TIER_CONF 只读（#31）；
8. 中观双路径综述与 Outbox 不误关按需单（#14, #29）、`pending_surveys` 读 `req_id`（#19）、仪器科双阶段（#30）；
9. 主循环三桶算力槽位（#17）、研讨会真实 `board_state_json` 指纹与半开熔断（#18）、`hasPendingHumanWait`（#20）、
   `pause/resume` 控制面联动（#21）与冷启动休耕文案（#22）。
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core_python.daemon.chief_mcp_server import ChiefStdioMcpServer
from core_python.daemon.conference_prompts import (
    build_portfolio_adjudicator_message,
    build_portfolio_advisor_message,
    build_poster_r1_message,
    build_poster_r2_message,
    build_poster_r3_message,
    build_session1_memo_chronicler_prompt,
    build_session2_brief_chronicler_prompt,
)
from core_python.daemon.conference_runner import WaveConferenceRunner
from core_python.daemon.driver_router import MultiHarnessRouter
from core_python.daemon.explorer_runner import ExplorerLifecycleRunner, LiveExplorerRegistry
from core_python.daemon.governance_runner import GovernanceRunner
from core_python.daemon.loop import GreatWallDaemon, has_pending_human_wait
from core_python.daemon.prompt_builders import (
    build_explorer_opening_prompt,
    build_holiday62_turn1_prompt,
    build_holiday62_turn2_prompt,
    build_post_holiday_continue_prompt,
    load_companion_handoff_section,
    load_companion_phase_template,
)
from core_python.daemon.usage_cooldown import ProviderCooldownManager
from core_python.daemon.worker_slots import (
    GovernanceItemCircuitBreaker,
    WorkerSlotAllocator,
    build_wave_conference_fingerprint,
    select_dispatchable_explorers,
)
from core_python.mcp_server.control_plane.shared_policies import ModelCandidate
from core_python.mcp_server.control_plane_dispatch import dispatch_control_call
from core_python.mcp_server.db_schema import resolve_storage_paths, rw_immediate_tx
from core_python.mcp_server.session_mcp_gateway import SessionMcpGateway
from core_python.mcp_server.tool_registry import ALLOWED_TOOLS_BY_ROLE
from core_python.runtime.adapters.antigravity.acp_transport import AcpSessionDriver
from core_python.runtime.adapters.codex.driver import CodexAppServerDriver, _extract_reasoning_text_from_item
from core_python.runtime.contracts import (
    LocalAccessLevel,
    PersistedSessionRef,
    SessionHandle,
    UnifiedTurnResult,
    UsageSnapshot,
    WebAccessLevel,
    resolve_role_view,
)
from core_python.runtime.env_probe import SanitizedLaunchSpec
from core_python.runtime.liveness import TurnLivenessPolicy, TurnLivenessTracker
from core_python.runtime.session_store import RuntimeSessionStore


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, delta: float) -> None:
        self.t += delta


class TestV05DriverAndSoulConformance(unittest.TestCase):
    """覆盖 #1–#36 全量离线确定性回归套件。"""

    def test_01_role_view_spec_exclusivity_companion_retirement_and_legacy_cleanup(self) -> None:
        # 1. 双轨遗留文件与伴随参会模板已物理删除
        self.assertFalse((ROOT / "core_python" / "runtime" / "driver.py").exists())
        self.assertFalse((ROOT / "core_python" / "runtime" / "session_interface.py").exists())
        self.assertFalse((ROOT / "core_python" / "prompts" / "companion_conference.md").exists())

        # 2. 伴随导师全年 0 会议工具（老版参会物理退役）
        comp_tools = set(ALLOWED_TOOLS_BY_ROLE["lineage_companion"])
        self.assertNotIn("submit_conference_statement", comp_tools)
        self.assertNotIn("read_conference_posts", comp_tools)
        v_comp_ask = resolve_role_view("lineage_companion", phase="REFLECT_37_ASK")
        self.assertEqual(v_comp_ask.local_access, LocalAccessLevel.READONLY)
        self.assertIn("record_reflection_and_unlock_pull", v_comp_ask.declared_only_mcp_tools)
        self.assertNotIn("record_reflection_and_unlock_pull", v_comp_ask.callable_mcp_tools)

        # 3. 盲审 Stage 1 vs Stage 2 物理互斥（#15）
        v_s1 = resolve_role_view("library_verifier_s1", stage="S1")
        v_s2 = resolve_role_view("library_verifier_s2", stage="S2")
        self.assertEqual(v_s1.local_access, LocalAccessLevel.NONE)
        self.assertEqual(v_s2.local_access, LocalAccessLevel.WORKSPACE_RW)
        self.assertIn("submit_stage1_triage_decision", v_s1.mcp_tools)
        self.assertNotIn("submit_stage2_verify_verdict", v_s1.mcp_tools)
        self.assertIn("submit_stage2_verify_verdict", v_s2.mcp_tools)
        self.assertNotIn("submit_stage1_triage_decision", v_s2.mcp_tools)

        # 4. 三席算力局旁观建议官 vs 终局决策官物理互斥（#35）
        v_adv = resolve_role_view("portfolio_advisor")
        v_adj = resolve_role_view("portfolio_adjudicator", stage="ADJUDICATING")
        self.assertIn("submit_conference_statement", v_adv.mcp_tools)
        self.assertNotIn("submit_conference_verdict", v_adv.mcp_tools)
        self.assertIn("submit_conference_verdict", v_adj.mcp_tools)
        self.assertNotIn("submit_conference_statement", v_adj.mcp_tools)

        # 5. reviser 7 工具与 external_surveyor 唯一联网
        v_rev = resolve_role_view("reviser")
        self.assertEqual(len(v_rev.mcp_tools), 7)
        v_ext = resolve_role_view("external_surveyor")
        self.assertEqual(v_ext.local_access, LocalAccessLevel.NONE)
        self.assertEqual(v_ext.web_access, WebAccessLevel.ACADEMIC_ONLY)

    def test_02_liveness_watchdog_single_420s_and_in_flight_renewal(self) -> None:
        clk = _FakeClock(1000.0)
        tracker = TurnLivenessTracker(TurnLivenessPolicy(idle_timeout_sec=420.0), clock=clk)
        clk.advance(419.0)
        self.assertEqual(tracker.check_stalled(), (False, ""))
        # 工具在途期间超过 1000s 仍自动续命绝不误杀
        tracker.tool_started("eval_1")
        clk.advance(1500.0)
        self.assertEqual(tracker.check_stalled(), (False, ""))
        tracker.tool_finished("eval_1")
        clk.advance(421.0)
        self.assertEqual(tracker.check_stalled(), (True, "idle_timeout"))

        # 显式 soft_deadline_sec（如外聘客座 R1 900s 护栏）按需生效
        clk2 = _FakeClock(2000.0)
        t2 = TurnLivenessTracker(TurnLivenessPolicy(idle_timeout_sec=420.0, soft_deadline_sec=900.0), clock=clk2)
        t2.tool_started("think")
        clk2.advance(901.0)
        self.assertEqual(t2.check_stalled(), (True, "soft_deadline"))

    def test_03_codex_reasoning_none_readonly_and_antigravity_set_model_retry(self) -> None:
        # 1. Codex reasoning item 文本提取
        txt = _extract_reasoning_text_from_item(
            {"type": "reasoning", "summary": [{"text": "先核对反例界"}], "content": [{"text": "排除常数退化"}]}
        )
        self.assertIn("先核对反例界", txt)
        self.assertIn("排除常数退化", txt)

        # 2. Codex _handle_server_request 对 NONE 硬拒一切命令与文件变更；READONLY 硬拒 fileChange
        with tempfile.TemporaryDirectory() as td:
            drv = CodexAppServerDriver(shared_codex_home=Path(td))
            sent: list[dict[str, Any]] = []
            drv._send = lambda payload: sent.append(payload)  # type: ignore[method-assign]
            h_none = SessionHandle("s_none", "codex", "t_none", "m", td, "library_verifier", readonly=True)
            h_ro = SessionHandle("s_ro", "codex", "t_ro", "m", td, "lineage_companion", readonly=True)
            drv._live["s_none"] = {"handle": h_none, "local_access": LocalAccessLevel.NONE}
            drv._live["s_ro"] = {"handle": h_ro, "local_access": LocalAccessLevel.READONLY}

            drv._handle_server_request(1, "item/commandExecution/requestApproval", {"threadId": "t_none", "command": "ls"})
            drv._handle_server_request(2, "item/fileChange/requestApproval", {"threadId": "t_ro"})
            drv._handle_server_request(
                3,
                "item/commandExecution/requestApproval",
                {
                    "threadId": "t_ro",
                    "command": "cat README.md",
                    "commandActions": [{"type": "read", "command": "cat README.md"}],
                },
            )
            self.assertEqual(sent[0]["result"]["decision"], "decline")
            self.assertEqual(sent[1]["result"]["decision"], "decline")
            self.assertEqual(sent[2]["result"]["decision"], "accept")

            # set_readonly 同步刷新 local_access
            drv.set_readonly(h_ro, False)
            self.assertEqual(drv._live["s_ro"]["local_access"], LocalAccessLevel.WORKSPACE_RW)
            drv.set_readonly(h_ro, True)
            self.assertEqual(drv._live["s_ro"]["local_access"], LocalAccessLevel.READONLY)

        # 3. Antigravity set_model -32602 退避重试，重试成功不抛错；持续失败绝不静默降级
        acp = AcpSessionDriver(SanitizedLaunchSpec("antigravity", [], {}, ".", "."))
        acp._session_map["s1"] = "native-1"
        calls = {"n": 0}

        def flaky_set_opt(*_a: Any, **_kw: Any) -> None:
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError("ACP 错误: -32602 Unknown model ID")

        with patch.object(acp, "set_config_option", side_effect=flaky_set_opt), patch("time.sleep"):
            acp.set_model("s1", "gemini-4-hydrogen", retry_backoffs=(0.01, 0.01, 0.01))
        self.assertEqual(calls["n"], 3)

        with patch.object(acp, "set_config_option", side_effect=RuntimeError("-32602 Unknown model ID")), patch("time.sleep"):
            with self.assertRaises(RuntimeError):
                acp.set_model("s1", "gemini-4-hydrogen", retry_backoffs=(0.01, 0.01))

    def test_04_chief_mcp_server_fixes_role_spoof_pop_and_adds_recent_activity(self) -> None:
        # 清 #36 & #16：验证 gw mcp-chief 通过 kwargs 传递 caller_role='gw_chief' 真能调用总控工具并读取尾部轨迹
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            traces = ws / ".greatwall_runtime" / "traces"
            traces.mkdir(parents=True)
            (traces / "gw-exp-node_q1_abc.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"time": 1001, "type": "turn/start", "data": {"prompt_preview": "启动探索"}}),
                        json.dumps({"time": 1002, "type": "tool_call", "data": {"tool": "run_isolated_eval", "status": "ok"}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            srv = ChiefStdioMcpServer(ws)
            # 1. tools/list 暴露 chief_get_node_recent_activity
            lst = srv.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            names = {t["name"] for t in (lst or {})["result"]["tools"]}
            self.assertIn("chief_get_node_recent_activity", names)
            self.assertIn("chief_get_overview_snapshot", names)

            # 2. 查尾部活动摘要
            act_resp = srv.handle_rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "chief_get_node_recent_activity", "arguments": {"node_id": "node_q1_abc", "limit": 5}},
                }
            )
            act_payload = json.loads((act_resp or {})["result"]["content"][0]["text"])
            self.assertTrue(act_payload["ok"])
            self.assertTrue(act_payload["trace_found"])
            self.assertEqual(len(act_payload["events"]), 2)

            # 3. 关键 #36：chief_get_overview_snapshot 走 dispatch_tool_call kwargs 绝不再报 ERR_ROLE_FORBIDDEN
            ov_resp = srv.handle_rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "chief_get_overview_snapshot", "arguments": {"question_id": "ALL"}},
                }
            )
            ov_payload = json.loads((ov_resp or {})["result"]["content"][0]["text"])
            self.assertNotEqual(ov_payload.get("error_code"), "ERR_ROLE_FORBIDDEN")
            self.assertNotIn("越权", str(ov_payload.get("error") or ""))

    def test_05_router_live_db_routing_anti_isomorphism_and_fork_cwd(self) -> None:
        # 清 #13, #16, #27, #28, #31
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            orig_wt = ws / "worktrees" / "node_1"
            orig_wt.mkdir(parents=True)
            gw = SessionMcpGateway()
            store = RuntimeSessionStore(ws / ".greatwall_runtime" / "sessions.json")
            cd = ProviderCooldownManager()
            router = MultiHarnessRouter(
                workspace_root=ws,
                gateway=gw,
                session_store=store,
                cooldowns=cd,
                default_pool=[ModelCandidate("codex", "gpt-fallback")],
            )
            # 模拟 DB 热更策略 + 同节点探索者绑定在 antigravity/gemini-4-hydrogen
            fake_ctx = {
                "policy": {
                    "enabled": True,
                    "model_pool": [
                        {"id": "agy/h", "provider": "antigravity", "model": "gemini-4-hydrogen", "weight": 1.0, "enabled": True},
                        {"id": "cx/a", "provider": "codex", "model": "gpt-6-astra", "weight": 1.0, "enabled": True},
                    ],
                },
                "node_explorer_model": {"provider": "antigravity", "model": "gemini-4-hydrogen"},
                "review_author_model": {"provider": "codex", "model": "gpt-6-astra"},
            }
            with patch.object(router, "_query_routing_context", return_value=fake_ctx):
                # 结对伴随自动避让探索者 -> 选中 codex
                c_comp = router.select_candidate(role="lineage_companion", seed_key="s", node_id="node_1")
                self.assertEqual((c_comp.harness, c_comp.model), ("codex", "gpt-6-astra"))
                # 盲审自动避让投稿作者 -> 选中 antigravity
                c_ver = router.select_candidate(role="library_verifier", seed_key="s", review_id="rev_1")
                self.assertEqual((c_ver.harness, c_ver.model), ("antigravity", "gemini-4-hydrogen"))

            # 验证 fork_explorer_for_conference 保持已封存原 worktree_abs_path 与透传 workspace_root
            store.upsert(
                PersistedSessionRef(
                    logical_sid="gw-exp-node_1",
                    harness="antigravity",
                    native_session_id="native-uuid-1",
                    role="explorer",
                    cwd=str(orig_wt),
                    model="gemini-4-hydrogen",
                    node_id="node_1",
                    resumable=True,
                )
            )
            captured_fork: dict[str, Any] = {}
            fake_drv = MagicMock()

            def _fake_fork(parent_ref: Any, **kw: Any) -> SessionHandle:
                captured_fork.update(kw)
                return SessionHandle("fork_s", "antigravity", "nat2", "m", kw["new_cwd"], "explorer", readonly=True)

            fake_drv.fork_session.side_effect = _fake_fork
            gw.start()
            try:
                with patch.object(router, "get_driver", return_value=fake_drv):
                    _d, _h, _reg, tag = router.fork_explorer_for_conference(
                        node_id="node_1",
                        conference_id="conf_1",
                        session_num=1,
                        seat_sandbox_dir=ws / "empty_seat_dir",
                        worktree_abs_path=orig_wt,
                    )
                self.assertIn("NATIVE_OR_CLONE_FORK:antigravity", tag)
                self.assertEqual(Path(captured_fork["new_cwd"]).resolve(), orig_wt.resolve())
                self.assertEqual(Path(captured_fork["workspace_root"]).resolve(), ws.resolve())
            finally:
                gw.stop()

    def test_06_micro_prompts_and_handoff85_readonly_two_beat_soul(self) -> None:
        # 清 #1, #2, #4, #5
        # 1. 伴随三阶段模板分段精准抽取
        pre_tpl = load_companion_phase_template("PRE_SPAWN", vars_map={"node_id": "n1", "branch_id": "b1"})
        ref_tpl = load_companion_phase_template("REFLECT_37", vars_map={"node_id": "n1", "branch_id": "b1"})
        ho_main = load_companion_handoff_section("MAIN", vars_map={"node_id": "n1"})
        ho_rev = load_companion_handoff_section("REVISE", vars_map={"node_id": "n1", "revision_mode": "SALVAGE"})
        ho_crash = load_companion_handoff_section("CRASH", vars_map={"node_id": "n1"})
        self.assertTrue(pre_tpl and ref_tpl and ho_main and ho_rev and ho_crash)
        self.assertNotEqual(ho_main, ho_rev)
        self.assertNotEqual(ho_main, ho_crash)

        # 2. 0% 开局契约对 3500 字子题目标零截断
        long_goal = "【完整子题核心证明要求】" + ("X" * 3200) + "【末尾判据哨兵_TAIL_OK】"
        with tempfile.TemporaryDirectory() as td:
            wt = Path(td)
            (wt / ".greatwall_donors" / "n_parent").mkdir(parents=True)
            opening = build_explorer_opening_prompt(
                {"node_id": "n2", "branch_id": "b1", "family_id": "f1", "question_id": "Q1", "branch_kind": "SYNTHESIS"},
                snap={"subproblem_runtime_state": [{"question_id": "Q1", "question_goal_md": long_goal}], "active_instruments": []},
                worktree_abs_path=wt,
            )
        self.assertIn("【末尾判据哨兵_TAIL_OK】", opening)
        self.assertIn(".greatwall_donors/n_parent", opening)
        self.assertIn("SYNTHESIS", opening)

        # 3. 62% 夜科学自然两回合：Turn 1 放空悬置挑错，Turn 2 挑单一干净构想提交 submit_holiday_bet
        h1 = build_holiday62_turn1_prompt(pct_label="62%", card_prompt="启发卡内容")
        h2 = build_holiday62_turn2_prompt()
        h_post = build_post_holiday_continue_prompt("")
        self.assertIn("启发卡内容", h1)
        self.assertIn("只读", h1)
        self.assertIn("悬置", h1)
        self.assertIn("submit_holiday_bet", h2)
        self.assertIn("大杂烩", h2)
        self.assertIn("get_library_overview", h_post)

        # 4. 85% 传灯全程只读双拍（绝不恢复写权）+ Turn 2 空回复保底回退 Turn 1 自省
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            wt = ws / "worktrees" / "n85"
            wt.mkdir(parents=True)
            gw = SessionMcpGateway()
            gw.register_session_from_view(session_id="gw-exp-n85", workspace_root=str(ws), view=resolve_role_view("explorer"), node_id="n85")
            runner = ExplorerLifecycleRunner(
                workspace_root=ws,
                router=MagicMock(),
                gateway=gw,
                cooldowns=ProviderCooldownManager(),
                live_registry=LiveExplorerRegistry(),
            )
            fake_drv = MagicMock()
            readonly_flags: list[bool] = []
            fake_drv.set_readonly.side_effect = lambda _h, flag, **_kw: readonly_flags.append(bool(flag))
            # Turn 1 返回自省文本，Turn 2 与重试均返回空 -> 保底回退 Turn 1
            fake_drv.run_turn.side_effect = [
                UnifiedTurnResult("s", True, "这是极其珍贵的终生工作直觉自省", "end_turn"),
                UnifiedTurnResult("s", True, "", "end_turn"),
                UnifiedTurnResult("s", True, "", "end_turn"),
            ]
            handle = SessionHandle("gw-exp-n85", "codex", "t1", "m", str(wt), "explorer")
            with patch("core_python.daemon.explorer_runner.create_hidden_git_snapshot"):
                handed, summary = runner._run_handoff_85({"node_id": "n85"}, fake_drv, handle, wt)
            self.assertFalse(handed)
            self.assertEqual(readonly_flags, [True])  # 全程未曾恢复写权！
            self.assertIn("终生工作直觉自省", summary)

    def test_07_micro_synthesis_prespawn_revise_exit_and_finally_seal_before_release(self) -> None:
        # 清 #6, #23, #25, #26
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            wt = ws / "worktrees" / "n_rev"
            wt.mkdir(parents=True)
            gw = SessionMcpGateway()
            gw.register_session_from_view(session_id="gw-exp-n_rev", workspace_root=str(ws), view=resolve_role_view("reviser"), node_id="n_rev")
            events_order: list[str] = []

            router = MagicMock()
            exp_drv = MagicMock()
            exp_handle = SessionHandle("gw-exp-n_rev", "codex", "t1", "m", str(wt), "explorer")
            router.get_resumable_ref.return_value = None
            router.open_role_session.return_value = (exp_drv, exp_handle, {"url": "http://127.0.0.1:1/mcp"})
            exp_drv.run_turn.side_effect = [
                UnifiedTurnResult("gw-exp-n_rev", True, "已完成全部定点退修并自测通过", "end_turn", usage=UsageSnapshot(context_used_tokens=1000)),
                UnifiedTurnResult("gw-exp-n_rev", True, "退修交班摘要：已闭环", "end_turn"),
            ]

            runner = ExplorerLifecycleRunner(
                workspace_root=ws,
                router=router,
                gateway=gw,
                cooldowns=ProviderCooldownManager(),
                live_registry=LiveExplorerRegistry(),
                owner_id="owner-1",
                slot_cap=4,
            )

            def _fake_cp(method: str, params: dict[str, Any]) -> dict[str, Any]:
                events_order.append(method)
                if method == "control_plane/operator_slot_admit":
                    return {"ok": True, "data": {"admitted": True}}
                if method == "control_plane/operator_slot_release":
                    return {"ok": True, "data": {"pending_quiescence": True}}
                return {"ok": True, "data": {}}

            def _fake_handoff(*_a: Any, **_kw: Any) -> dict[str, Any]:
                events_order.append("companion_handoff_seal")
                return {"ok": True, "sealed": True}

            with patch.object(runner, "_cp", side_effect=_fake_cp), patch.object(
                runner, "run_handoff_with_companion", side_effect=_fake_handoff
            ), patch("core_python.daemon.explorer_runner.create_hidden_git_snapshot"):
                out = runner.run_explorer_node(
                    {"node_id": "n_rev", "question_id": "Q1", "is_revise_leaf": 1, "revision_mode": "FIX", "worktree_abs_path": str(wt)},
                    stop_event=threading.Event(),
                )
            self.assertTrue(out["ok"])
            # 退修短槽首轮完成即进单拍交班，总共仅跑 2 次 run_turn（探索1轮 + 只读交班摘要1轮，清 #6）
            self.assertEqual(exp_drv.run_turn.call_count, 2)
            # 严格先伴随封存，再 operator_slot_release，再 operator_finish_node_jobs（清 #23）
            idx_seal = events_order.index("companion_handoff_seal")
            idx_rel = events_order.index("control_plane/operator_slot_release")
            idx_fin = events_order.index("control_plane/operator_finish_node_jobs")
            self.assertLess(idx_seal, idx_rel)
            self.assertLess(idx_rel, idx_fin)

            # SYNTHESIS 初代（parent_node_id=''）绝不跳过 PRE_SPAWN（清 #25）
            with patch.object(runner, "_open_companion_session", side_effect=RuntimeError("REACHED_PRESPAWN")):
                with self.assertRaisesRegex(RuntimeError, "REACHED_PRESPAWN"):
                    runner.run_pre_spawn_briefing({"node_id": "n_syn", "branch_id": "b_syn", "branch_kind": "SYNTHESIS", "parent_node_id": ""})

    def test_08_macro_conference_prompts_cold_start_strict_signals_and_parallel_council(self) -> None:
        # 清 #7, #8, #9, #10, #11, #12, #32, #33, #35
        # 1. R1 S1 盲对称（不泄露“第一场”）、无 <=400 字阉割
        m_s1 = build_poster_r1_message(cid="c1", qid="Q1", wave_no=1, session_no=1, seat={"node_id": "n1"}, is_advisor=False, round_no=1, questions=["关键反常为何发生？"])
        self.assertNotIn("第一场", m_s1)
        self.assertNotIn("<=400", m_s1)
        self.assertIn("关键反常为何发生？", m_s1)

        # 2. R2 洗牌去光环 + 批次 >=1 展示拥挤度计数
        m_r2 = build_poster_r2_message(
            cid="c1", wave_no=1, session_no=1, seat={"node_id": "n1"}, round_no=2,
            r1_posts=[{"post_no": 1, "node_id": "n1", "statement_md": "self"}, {"post_no": 2, "node_id": "n2", "statement_md": "peer2"}],
            visit_counts={"2": 3}, batch_idx=1, batch_count=2,
        )
        self.assertIn("当前已有 3 位同仁到访", m_r2)
        self.assertNotIn("席位 `n1`", m_r2)

        # 3. R3 定向回读 + 夜科学/OPEN 池体检
        m_r3 = build_poster_r3_message(cid="c1", wave_no=1, session_no=1, seat={"node_id": "n1", "family_id": "f1"}, is_advisor=False, round_no=3, incoming_r2_nos=[5, 6], visited_booth_r2_nos=[7])
        self.assertIn("[5, 6]", m_r3)
        self.assertIn("夜科学假说", m_r3)

        # 4. 两步双纪要（publish_topic_survey + wave_1_session1_memo / wave_1_session1_brief）
        p_memo = build_session1_memo_chronicler_prompt(cid="c1", qid="Q1", wave_no=1, r1_nos=[1], r2_nos=[2], r3_nos=[3])
        p_brief = build_session2_brief_chronicler_prompt(cid="c1", qid="Q1", wave_no=1)
        self.assertIn("wave_1_session1_memo", p_memo)
        self.assertIn("wave_1_session1_brief", p_brief)
        self.assertIn("前简后阔", p_brief)

        # 5. 三席提示词完整透传帖号与 tree_mandates 提醒
        p_adv = build_portfolio_advisor_message(cid="c1", qid="Q1", wave_no=1, seat={"node_id": "council_alpha"}, s1_r3_nos=[3], s2_r3_nos=[6])
        p_adj = build_portfolio_adjudicator_message(cid="c1", qid="Q1", wave_no=1, s1_r3_nos=[3], s2_r3_nos=[6], advice_nos=[7, 8])
        self.assertIn("[3]", p_adv)
        self.assertIn("[7, 8]", p_adj)
        self.assertIn("tree_mandates", p_adj)

        # 6. 0 末端冷启动直接 ADJUDICATING + 绝不因 res.ok=True 放水假成功（#32, #33）
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            gw = SessionMcpGateway()
            router = MagicMock()
            fake_drv = MagicMock()
            fake_h = SessionHandle("gw-chair-c0-adjudicator", "codex", "t1", "m", str(ws), "conference_chair")
            router.open_role_session.return_value = (fake_drv, fake_h, {"url": "http://127.0.0.1:1/mcp"})
            # 模型只吐纯文本，从未调用 submit_conference_verdict -> 必须返回 ok=False！
            fake_drv.run_turn.return_value = UnifiedTurnResult(fake_h.logical_sid, True, "我口头批准", "end_turn")
            runner = WaveConferenceRunner(workspace_root=ws, router=router, gateway=gw, governance=MagicMock())
            with patch.object(runner, "_stage_conf_sandbox", return_value=ws):
                res = runner.advance_conference({"conference_id": "c0", "question_id": "Q1", "status": "ADJUDICATING", "seats": []})
            self.assertFalse(res["ok"])
            self.assertFalse(res.get("verdict_submitted"))

    def test_09_governance_survey_dual_path_and_outbox_non_interference(self) -> None:
        # 清 #14, #19, #29, #30
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            gw = SessionMcpGateway()
            router = MagicMock()
            fake_drv = MagicMock()
            captured_prompts: list[str] = []

            def _fake_open(**kw: Any) -> tuple[Any, Any, dict[str, Any]]:
                h = SessionHandle(kw["logical_sid"], "codex", "t", "m", str(ws), kw["role"])
                return fake_drv, h, {"url": "http://127.0.0.1:1/mcp"}

            def _fake_turn(h: Any, prompt: str, **_kw: Any) -> UnifiedTurnResult:
                captured_prompts.append(prompt)
                gw._sessions[h.logical_sid] = MagicMock(turn_signals=[{"tool": "publish_topic_survey", "ok": True}])
                return UnifiedTurnResult(h.logical_sid, True, "done", "end_turn")

            router.open_role_session.side_effect = _fake_open
            fake_drv.run_turn.side_effect = _fake_turn
            gov = GovernanceRunner(workspace_root=ws, router=router, gateway=gw)

            # 会后全景地形图四要素（不写管理层流水账）
            res_post = gov.run_topic_survey_chronicler({"question_id": "Q1", "topic_slug": "global_landscape", "conference_id": "conf_1"})
            self.assertTrue(res_post["ok"])
            self.assertIn("跨学派概念翻译", captured_prompts[-1])
            self.assertIn("底座与代码接口", captured_prompts[-1])
            self.assertIn("不写成给管理层看的会议流水账", captured_prompts[-1])

            # 按需专题综述透传 request_id + focus_md + seed_entry_ids
            res_od = gov.run_topic_survey_chronicler(
                {"question_id": "Q1", "topic_slug": "spectral_gap", "request_id": "tsr_01", "focus_md": "谱隙边界", "seed_entry_ids": ["L3-001"]}
            )
            self.assertTrue(res_od["ok"])
            self.assertIn('request_id="tsr_01"', captured_prompts[-1])
            self.assertIn("谱隙边界", captured_prompts[-1])
            self.assertIn("L3-001", captured_prompts[-1])

    def test_10_worker_slots_circuit_breaker_fingerprint_and_human_wait_guard(self) -> None:
        # 清 #17, #18, #20
        # 1. 三桶槽位：退修短槽绝不挤占主线槽
        alloc = WorkerSlotAllocator(max_workers=2, human_reserve_slots=1, max_revise_per_family=1)
        self.assertEqual(alloc.acquire({"node_id": "m1", "family_id": "f1"}), "normal")
        self.assertEqual(alloc.acquire({"node_id": "m2", "family_id": "f2"}), "normal")
        self.assertIsNone(alloc.acquire({"node_id": "m3", "family_id": "f3"}))
        # 主线已满，但退修短槽和总预备队仍能正常启程！
        self.assertEqual(alloc.acquire({"node_id": "r1", "family_id": "f1", "is_revise_leaf": 1}), "revise_short")
        self.assertIsNone(alloc.acquire({"node_id": "r2", "family_id": "f1", "is_revise_leaf": 1}))  # 同树上限 1
        self.assertEqual(alloc.acquire({"node_id": "h1", "family_id": "f3", "is_human_reserve": 1}), "human_reserve")

        # 2. 研讨会真实指纹精确解析 board_state_json（清 #18）
        fp1 = build_wave_conference_fingerprint(
            {"conference_id": "c1", "status": "SESSION1_R2_VISITING", "board_state_json": json.dumps({"session_no": 1, "r2_current_batch_idx": 0, "posts": [{"p": 1}]})}
        )
        fp2 = build_wave_conference_fingerprint(
            {"conference_id": "c1", "status": "SESSION1_R2_VISITING", "board_state_json": json.dumps({"session_no": 1, "r2_current_batch_idx": 1, "posts": [{"p": 1}, {"p": 2}]})}
        )
        self.assertNotEqual(fp1, fp2)

        # 3. 熔断器断网豁免与半开恢复
        br = GovernanceItemCircuitBreaker(max_stalled_runs=2, cooldown_sec=0.05, max_trips_per_fingerprint=3)
        br.record("k", "fp", progressed=False, skip_on_transient_network=True)
        self.assertFalse(br.is_broken("k", "fp"))
        br.record("k", "fp", progressed=False)
        br.record("k", "fp", progressed=False)
        self.assertTrue(br.is_broken("k", "fp"))
        time.sleep(0.06)
        self.assertFalse(br.is_broken("k", "fp"))  # 半开允许试探！

        # 4. has_pending_human_wait 防等人类审批早退（清 #20）
        self.assertFalse(has_pending_human_wait({}))
        self.assertTrue(has_pending_human_wait({"pending_proposals": [{"proposal_id": "P-1"}]}))
        self.assertTrue(has_pending_human_wait({"human_paused_nodes": [{"node_id": "n1"}]}))
        self.assertTrue(has_pending_human_wait({"active_wave_conferences": [{"status": "PENDING_HUMAN_APPROVAL"}]}))

        # 5. select_dispatchable_explorers 人类优先置前、跳过停工子题与暂停节点
        alloc2 = WorkerSlotAllocator(max_workers=2, human_reserve_slots=1, max_revise_per_family=1)
        picked = select_dispatchable_explorers(
            {
                "subproblem_runtime_state": [{"question_id": "Q1", "dispatch_state": "DISPATCHING"}, {"question_id": "Q2", "dispatch_state": "STOPPED_SOLVED"}],
                "explorers_ready_to_run": [
                    {"node_id": "n_norm", "question_id": "Q1", "control_state": "AUTO_RUNNING"},
                    {"node_id": "n_stopped", "question_id": "Q2", "control_state": "AUTO_RUNNING"},
                    {"node_id": "n_human", "question_id": "Q1", "branch_kind": "HUMAN_SEEDED", "control_state": "AUTO_RUNNING"},
                ],
            },
            running_ids=set(),
            slot_allocator=alloc2,
        )
        self.assertEqual([n["node_id"] for n in picked], ["n_human", "n_norm"])

    def test_11_cup1_real_machine_regression_guards(self) -> None:
        """锁死小杯 1 真实三家实测抓出的 4 条底层真 Bug：fork_session 签名、会议 Fork 指针隔离、Codex Windows 只读 AST 拦截与 commentary 思考落盘。"""
        import inspect
        import queue

        from core_python.runtime.adapters.antigravity.driver import AntigravityDriver
        from core_python.runtime.adapters.claude.driver import ClaudeSdkDriver
        from core_python.runtime.adapters.opencode.driver import OpenCodeServeDriver

        # 1. 四家适配器与基类 fork_session 均必须接受 conference_id 参数
        for cls in (AntigravityDriver, OpenCodeServeDriver, CodexAppServerDriver, ClaudeSdkDriver):
            sig = inspect.signature(cls.fork_session)
            self.assertIn("conference_id", sig.parameters, f"{cls.__name__}.fork_session 缺少 conference_id")

        # 2. S1 会议临时会话写入 session_store 绝不能污染 find_latest_for_node 对原探索者本体的定位
        with tempfile.TemporaryDirectory() as td:
            store = RuntimeSessionStore(Path(td) / "sessions.json")
            orig = PersistedSessionRef(
                logical_sid="gw-exp-node_x",
                harness="antigravity",
                native_session_id="agy-orig-uuid",
                cwd=td,
                role="explorer",
                node_id="node_x",
                model="gemini-4-hydrogen-low",
                resumable=True,
            )
            store.upsert(orig)
            # 模拟 S1 会议分叉/降级落盘晚于本体
            time.sleep(0.02)
            s1_fork = PersistedSessionRef(
                logical_sid="conf_c1_s1_node_x",
                harness="codex",
                native_session_id="codex-s1-tid",
                cwd=td,
                role="explorer",  # 哪怕历史旧数据写成了 explorer，conf_ 前缀也必须被排除
                node_id="node_x",
                model="gpt-6.3-astra",
                resumable=True,
            )
            store.upsert(s1_fork)
            found = store.find_latest_for_node("node_x", role="explorer")
            self.assertIsNotNone(found)
            self.assertEqual(found.logical_sid, "gw-exp-node_x")
            self.assertEqual(found.harness, "antigravity")

        # 3. Codex Windows READONLY 档：基于原生 AST commandActions 放行纯读、硬拒写盘；探索者停码思考相位 100% 硬拒 Shell
        with tempfile.TemporaryDirectory() as td:
            drv = CodexAppServerDriver(shared_codex_home=Path(td) / "cx")
            sent: list[dict[str, Any]] = []
            drv._send = lambda payload: sent.append(payload)  # type: ignore[method-assign]
            h = SessionHandle("sid_ro", "codex", "tid_ro", td, "lineage_companion", readonly=True)
            drv._live["sid_ro"] = {
                "handle": h,
                "local_access": LocalAccessLevel.READONLY,
                "phase": "NORMAL",
            }
            # 伴随查卷：Codex AST 判定为 read -> accept
            drv._handle_server_request(
                101,
                "item/commandExecution/requestApproval",
                {
                    "threadId": "tid_ro",
                    "command": 'pwsh.exe -Command "Get-Content -LiteralPath .\\hello.txt -Raw"',
                    "commandActions": [{"type": "read", "command": "Get-Content -LiteralPath .\\hello.txt -Raw"}],
                },
            )
            # 伴随写盘：Codex AST 判定为 unknown -> decline
            drv._handle_server_request(
                102,
                "item/commandExecution/requestApproval",
                {
                    "threadId": "tid_ro",
                    "command": 'pwsh.exe -Command "New-Item -Path .\\bad.txt -ItemType File -Value BAD"',
                    "commandActions": [{"type": "unknown", "command": "New-Item -Path .\\bad.txt -ItemType File -Value BAD"}],
                },
            )
            # 切换至探索者停码思考相位 HANDOFF_SEAL：即使 read 也必须硬拒 decline
            drv.set_readonly(h, True, phase="HANDOFF_SEAL")
            drv._handle_server_request(
                103,
                "item/commandExecution/requestApproval",
                {
                    "threadId": "tid_ro",
                    "command": 'pwsh.exe -Command "Get-Content -LiteralPath .\\hello.txt -Raw"',
                    "commandActions": [{"type": "read", "command": "Get-Content -LiteralPath .\\hello.txt -Raw"}],
                },
            )
            decisions = {m["id"]: m["result"]["decision"] for m in sent}
            self.assertEqual(decisions, {101: "accept", 102: "decline", 103: "decline"})

            # 4. Codex commentary 过程思考同步落盘 agent_thought 且 final_answer 干净独立
            trace_file = Path(td) / "codex_trace.jsonl"
            h_msg = SessionHandle("sid_msg", "codex", "tid_msg", td, "explorer", trace_jsonl_path=str(trace_file))
            drv._live["sid_msg"] = {
                "handle": h_msg,
                "local_access": LocalAccessLevel.WORKSPACE_RW,
                "phase": "NORMAL",
                "fact_rec": MagicMock(),
                "active_turn_id": "",
            }
            tq: queue.Queue[dict[str, Any] | None] = queue.Queue()
            drv._thread_queues["tid_msg"] = tq

            def _fake_turn_start(method: str, params: dict[str, Any], **_kw: Any) -> dict[str, Any]:
                if method == "turn/start":
                    self.assertEqual(params.get("summary"), "auto")
                    tq.put({"method": "item/completed", "params": {"threadId": "tid_msg", "item": {"type": "agentMessage", "phase": "commentary", "text": "先分析奇圈与二部图矛盾。"}}})
                    tq.put({"method": "item/completed", "params": {"threadId": "tid_msg", "item": {"type": "agentMessage", "phase": "final_answer", "text": "因为二分图任意闭合步长为偶数。"}}})
                    tq.put({"method": "turn/completed", "params": {"threadId": "tid_msg", "turn": {"id": "turn_1", "status": "completed"}}})
                return {"turn": {"id": "turn_1"}}

            drv._rpc = _fake_turn_start  # type: ignore[method-assign]
            thoughts: list[str] = []
            res = drv.run_turn(
                h_msg,
                "test",
                liveness=TurnLivenessPolicy(idle_timeout_sec=5.0),
                on_event=lambda ev: thoughts.append(ev.text) if ev.kind == "thinking" else None,
            )
            self.assertTrue(res.ok)
            self.assertEqual(res.assistant_text, "因为二分图任意闭合步长为偶数。")
            self.assertEqual(thoughts, ["先分析奇圈与二部图矛盾。"])
            self.assertIn('"agent_thought"', trace_file.read_text(encoding="utf-8"))

            # 5. Codex WORKSPACE_RW 档使用 approvalPolicy='never' + danger-full-access（#35 消除 Windows 沙箱静默拒写）
            ap_rw, sb_rw, sp_rw = CodexAppServerDriver._approval_and_sandbox_for(LocalAccessLevel.WORKSPACE_RW)
            self.assertEqual(ap_rw, "never")
            self.assertEqual(sb_rw, "danger-full-access")
            self.assertEqual(sp_rw, {"type": "dangerFullAccess"})

            # 6. telemetry.build_chief_anchor_card 正确渲染 NOTIFY_CHIEF 的 event_category / alert_md / notes（#34）
            from core_python.daemon.telemetry import build_chief_anchor_card

            card = build_chief_anchor_card(
                {"pending_proposals": [], "active_wave_conferences": []},
                active_explorers=[],
                cooldown_snapshot=[],
                chief_inbox=[
                    {"kind": "NOTIFY_CHIEF", "event_category": "AMBIGUOUS_SPEC_ALERT", "alert_md": "单边与双边口径需确认"},
                    {"kind": "NOTIFY_CHIEF", "event_type": "AMBIGUOUS_SPEC_ALERT", "notes": "二部图 ±d 口径提示"},
                    {"kind": "NOTIFY_CHIEF", "event_category": "MILESTONE", "question_id": "Q1", "conference_id": "wc_1", "executed_count": 12},
                ],
                paused=False,
            )
            self.assertIn("AMBIGUOUS_SPEC_ALERT: 单边与双边口径需确认", card)
            self.assertIn("AMBIGUOUS_SPEC_ALERT: 二部图 ±d 口径提示", card)
            self.assertIn("MILESTONE: question_id=Q1 conference_id=wc_1 executed_count=12", card)

            # 7. Antigravity hooks.json 严格遵守官方 Flat PreInvocation/Stop 与 Grouped PreToolUse 契约
            from core_python.runtime.adapters.antigravity.sanitizer import write_antigravity_hooks_config

            clean_d = Path(td) / "agy_clean"
            hooks_p, _ = write_antigravity_hooks_config(
                clean_d,
                phase_file=clean_d / "phase.json",
                worktree_root=td,
                role="explorer",
                local_access=LocalAccessLevel.READONLY,
            )
            hdoc = json.loads(hooks_p.read_text(encoding="utf-8"))["greatwall"]
            self.assertIn("matcher", hdoc["PreToolUse"][0])
            self.assertIn("hooks", hdoc["PreToolUse"][0])
            # PreInvocation 与 Stop 必须是 Flat handler 列表，严禁包 matcher/hooks
            self.assertNotIn("matcher", hdoc["PreInvocation"][0])
            self.assertIn("command", hdoc["PreInvocation"][0])
            self.assertNotIn("matcher", hdoc["Stop"][0])
            self.assertIn("command", hdoc["Stop"][0])

    def test_14_forensic_fixes_36_to_40_regressions(self) -> None:
        """深度法医审计 #36–#40 全回归：6 策略路由、Antigravity NONE 白名单、零催收口、42 工具 Schema、works_bench 投影、OpenCode 取消态。"""
        from core_python.daemon.governance_runner import GovernanceRunner
        from core_python.daemon.prompt_builders import format_waterline_banner
        from core_python.mcp_server.control_plane.model_routing import (
            compute_safe_window_clock,
            merge_routing_policies,
            resolve_session_model_route,
        )
        from core_python.mcp_server.mcp_schema_docs import enrich_tool_definitions
        from core_python.mcp_server.tool_specs_governance import GOVERNANCE_TOOL_SPECS
        from core_python.mcp_server.tool_specs_research import RESEARCH_TOOL_SPECS
        from core_python.runtime.adapters.antigravity.hook_entry import handle_pretool
        from core_python.runtime.adapters.antigravity.sanitizer import write_antigravity_hooks_config
        from core_python.runtime.adapters.opencode.driver import OpenCodeServeDriver
        from core_python.runtime.liveness import TurnLivenessPolicy, TurnLivenessTracker

        # 1. (#36) 6 策略模型路由 + 5 重双向对称反同构 + 跨物理窗口安全时钟
        pool = [
            {"id": "agy_h", "provider": "antigravity", "model": "gemini-4-hydrogen-low", "physical_window": 360000, "weight": 0.5, "tags": ["fast", "explorer"]},
            {"id": "oc_s5", "provider": "stepfun-air", "model": "step-5", "physical_window": 256000, "weight": 0.3, "tags": ["reasoning", "verifier"]},
            {"id": "cdx_a", "provider": "codex", "model": "gpt-6.3-astra", "physical_window": 128000, "weight": 0.2, "tags": ["reasoning", "chair"]},
        ]
        policy = merge_routing_policies(
            {"enabled": False, "default_strategy": "FIXED_BY_ROLE"},
            {
                "enabled": True,
                "default_strategy": "CONDITIONAL_HETEROGENEOUS",
                "seed": "unit-seed",
                "model_pool": pool,
                "role_policies": {
                    "explorer": {
                        "strategy": "CONDITIONAL_HETEROGENEOUS",
                        "conditions": {"anti_homophily_with_companion": True, "avoid_parent_model": True},
                    },
                    "lineage_companion": {
                        "strategy": "CONDITIONAL_HETEROGENEOUS",
                        "conditions": {"anti_homophily_with_explorer": True},
                    },
                    "library_verifier": {
                        "strategy": "CONDITIONAL_HETEROGENEOUS",
                        "required_tags": ["reasoning"],
                        "conditions": {"avoid_author_model": True},
                    },
                    "conference_chair": {"strategy": "FIXED", "model_id": "cdx_a"},
                    "library_chronicler": {"strategy": "ROUND_ROBIN"},
                    "external_surveyor": {"strategy": "UNIFORM_RANDOM"},
                    "works_engineer": {"strategy": "PER_FAMILY_STICKY"},
                },
            },
        )
        # 双向对称：伴随先于探索者出生且绑定 agy_h + 父代为 oc_s5 -> 探索者必选 cdx_a，且 128k 窗口自动限窗
        r_exp = resolve_session_model_route(
            role="explorer",
            policy=policy,
            routing_context={
                "node_companion_model": {"harness": "antigravity", "model": "gemini-4-hydrogen-low"},
                "parent_explorer_model": {"provider": "opencode", "model": "stepfun-air/step-5"},
            },
            seed_key="n1",
        )
        self.assertIsNotNone(r_exp)
        assert r_exp is not None
        self.assertEqual((r_exp["harness"], r_exp["model"]), ("codex", "gpt-6.3-astra"))
        self.assertEqual(r_exp["effective_context_window"], 128000)

        # required_tags + avoid_author_model：盲审官只从 reasoning 池选且避开作者 oc_s5 -> 必选 cdx_a
        r_ver = resolve_session_model_route(
            role="library_verifier",
            policy=policy,
            routing_context={"review_author_model": {"provider": "stepfun-air", "model": "step-5"}},
            seed_key="rev1",
        )
        assert r_ver is not None
        self.assertEqual(r_ver["model_id"], "cdx_a")

        # FIXED / ROUND_ROBIN / PER_FAMILY_STICKY / UNIFORM_RANDOM 均可命中
        r_chair = resolve_session_model_route(role="conference_chair", policy=policy, seed_key="c1")
        assert r_chair is not None and r_chair["model_id"] == "cdx_a"
        r_rr = resolve_session_model_route(
            role="library_chronicler",
            policy=policy,
            usage_counts_by_model_id={"agy_h": 3, "oc_s5": 3, "cdx_a": 1},
            seed_key="rr1",
        )
        assert r_rr is not None and r_rr["model_id"] == "cdx_a"
        r_sticky = resolve_session_model_route(
            role="works_engineer",
            policy=policy,
            routing_context={
                "family_id": "fam_a",
                "family_primary_models": {"fam_a": {"harness": "antigravity", "model": "gemini-4-hydrogen-low"}},
            },
            seed_key="st1",
        )
        assert r_sticky is not None and r_sticky["model_id"] == "agy_h"
        r_uni = resolve_session_model_route(role="external_surveyor", policy=policy, seed_key="u1")
        self.assertIsNotNone(r_uni)
        clk = compute_safe_window_clock(model_physical_window=64000, default_cap_tokens=360000, cfg_handoff_pct=0.85, min_handoff_reserve_tokens=16000)
        self.assertEqual(clk["effective_context_window"], 64000)
        self.assertLessEqual(clk["safe_handoff_pct"], 0.75)

        # 2. (#37) 彻底删除无用“临近 37%/62% 催收口”标语
        b35 = format_waterline_banner(reflected_done=False, holiday_due=False, latest_pressure_pct=0.35)
        b58 = format_waterline_banner(reflected_done=True, holiday_due=False, latest_pressure_pct=0.58)
        for b in (b35, b58):
            self.assertNotIn("临近 62%", b)
            self.assertNotIn("临近 37%", b)
            self.assertNotIn("阶段闭环", b)

        # 3. (#37 & #38) Antigravity 禁 update_steps/update_focus + NONE 态精准白名单放行溢流与懒加载 Schema
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "ws"
            clean_d = Path(td) / "clean_agy"
            wt = ws / "worktrees" / "n1"
            wt.mkdir(parents=True, exist_ok=True)
            _, phase_p = write_antigravity_hooks_config(
                clean_d,
                phase_file=clean_d / "phase.json",
                worktree_root=wt,
                role="external_surveyor",
                local_access=LocalAccessLevel.NONE,
            )
            phase = json.loads(phase_p.read_text(encoding="utf-8"))
            self.assertIn("clean_root", phase)
            # 禁 update_steps / update_focus
            self.assertEqual(handle_pretool({"toolCall": {"name": "update_steps", "args": {}}}, phase)["decision"], "deny")
            self.assertEqual(handle_pretool({"toolCall": {"name": "update_focus", "args": {}}}, phase)["decision"], "deny")
            # NONE 态放行自身隔离目录内的溢流输出与 MCP 懒加载 Schema
            spill_p = clean_d / "antigravity-acp" / "brain" / "u1" / ".system_generated" / "steps" / "3" / "output.txt"
            mcp_schema_p = clean_d / "antigravity-acp" / "mcp" / "greatwall" / "query_academic_sources.json"
            self.assertEqual(handle_pretool({"toolCall": {"name": "read_file", "args": {"Path": str(spill_p)}}}, phase)["decision"], "allow")
            self.assertEqual(handle_pretool({"toolCall": {"name": "read_file", "args": {"Path": str(mcp_schema_p)}}}, phase)["decision"], "allow")
            # NONE 态严拒读配置、凭证、工作树与 list_dir
            self.assertEqual(handle_pretool({"toolCall": {"name": "read_file", "args": {"Path": str(clean_d / "config" / "hooks.json")}}}, phase)["decision"], "deny")
            self.assertEqual(handle_pretool({"toolCall": {"name": "read_file", "args": {"Path": str(clean_d / "acp_token.json")}}}, phase)["decision"], "deny")
            self.assertEqual(handle_pretool({"toolCall": {"name": "read_file", "args": {"Path": str(wt / "secret.py")}}}, phase)["decision"], "deny")
            self.assertEqual(handle_pretool({"toolCall": {"name": "list_dir", "args": {"Path": str(clean_d)}}}, phase)["decision"], "deny")

            # 4. (#40) works_bench 只读 inputs/ 投影
            (ws / "inputs").mkdir(parents=True, exist_ok=True)
            (ws / "inputs" / "PROBLEM_BRIEF.md").write_text("# 题面中文不乱码", encoding="utf-8")
            bench = ws / "works_bench"
            bench.mkdir(parents=True, exist_ok=True)
            self.assertTrue(GovernanceRunner._sync_readonly_inputs_into_bench(ws, bench))
            self.assertEqual((bench / "inputs" / "PROBLEM_BRIEF.md").read_text(encoding="utf-8"), "# 题面中文不乱码")

        # 5. (#39) 42 个 MCP 工具 Schema 零裸 object / 零关键枚举缺失
        all_tools = enrich_tool_definitions(list(RESEARCH_TOOL_SPECS) + list(GOVERNANCE_TOOL_SPECS))
        self.assertEqual(len(all_tools), 42)
        schema_issues: list[str] = []

        def _walk(tname: str, node: dict, path: str) -> None:
            if not isinstance(node, dict):
                return
            t = node.get("type")
            types = set(t) if isinstance(t, list) else ({t} if isinstance(t, str) else set())
            if "array" in types and isinstance(node.get("items"), dict):
                _walk(tname, node["items"], path + "[]")
            if "object" in types:
                subp = node.get("properties")
                if not subp and not node.get("additionalProperties"):
                    schema_issues.append(f"{tname}.{path}:bare_object")
                elif isinstance(subp, dict):
                    for sk, sv in subp.items():
                        _walk(tname, sv, f"{path}.{sk}")
            leaf = path.split(".")[-1].replace("[]", "")
            if leaf in ("artifact_schema", "mode", "instrument_role", "tool_kind", "authority_level") and "string" in types:
                if "enum" not in node:
                    schema_issues.append(f"{tname}.{path}:missing_enum")

        for td_spec in all_tools:
            for pk, pv in (td_spec.get("inputSchema") or {}).get("properties", {}).items():
                _walk(td_spec["name"], pv, pk)
        self.assertEqual(schema_issues, [], f"42 个 MCP 工具 Schema 仍有缺口: {schema_issues}")

        # 6. (#40) OpenCode 主动取消状态码精准记 cancelled（不再把 cancel 记成空 error）
        oc_drv = OpenCodeServeDriver()
        fake_h = SessionHandle(logical_sid="oc_cancel_test", harness="opencode", native_session_id="ses_c1", cwd=".", role="explorer", model="stepfun-air/step-5")
        st_box: dict = {
            "chunks": [],
            "ended_texts": [],
            "tool_names": {},
            "tool_inputs": {},
            "tool_events": [],
            "denied": [],
            "ctx": {"cancel_requested_reason": "cancelled", "permission_map": {}},
            "usage": UsageSnapshot(source="exact"),
            "stop_reason": "end_turn",
            "error_message": "",
            "error_code": "",
            "retryable": False,
            "watermark_trigger": "",
            "retry_count": 0,
            "retry_first_ts": 0.0,
            "last_event": "",
        }
        done_e = threading.Event()
        tracker = TurnLivenessTracker(TurnLivenessPolicy(idle_timeout_sec=30.0))
        oc_drv._handle_sse_event(
            {"type": "session.execution.failed", "data": {"sessionID": "ses_c1", "error": {}}},
            fake_h,
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            st_box,
            tracker,
            done_e,
            None,
            None,
            lambda *_a, **_k: None,
        )
        self.assertTrue(done_e.is_set())
        self.assertEqual(st_box["stop_reason"], "cancelled")
        self.assertEqual(st_box["error_code"], "CANCELLED")
        self.assertEqual(st_box["error_message"], "")

    def test_15_cup3_real_world_fixes_41_to_49(self) -> None:
        """三方便宜模型中杯实战抓出的 #41–#49 全部 9 个真 Bug 精准回归。"""
        import inspect
        import sqlite3
        from core_python.daemon.driver_router import MultiHarnessRouter
        from core_python.daemon.explorer_runner import ExplorerLifecycleRunner
        from core_python.mcp_server.control_plane.tree_worktree_prep import _prepare_revision_task_bundle
        from core_python.mcp_server.session_mcp_gateway import SessionMcpGateway
        from core_python.runtime.adapters.opencode.driver import OpenCodeServeDriver
        from core_python.runtime.liveness import TurnLivenessPolicy, TurnLivenessTracker

        # 1. (#41) OpenCode V2 倒序 assistant+content[] 消息解析、终态对账与 session.usage.updated
        oc_drv = OpenCodeServeDriver()

        class _MockOcClient:
            def __init__(self, rows: list[dict]) -> None:
                self._rows = rows

            def request_json(self, method: str, path: str, body: dict | None = None, timeout_sec: float = 5.0) -> dict:
                if path.startswith("/api/session/active"):
                    return {"data": {}}
                if "/message" in path:
                    return {"data": self._rows}
                return {"data": {"id": "ses_v2", "status": "idle"}}

        v2_rows = [
            {"id": "m_idle", "type": "idle", "outcome": "succeeded", "time": {"created": 2600}},
            {
                "id": "m_new",
                "type": "assistant",
                "time": {"created": 2000, "completed": 2500},
                "content": [{"type": "text", "text": "V2 最新回复"}],
                "tokens": {"input": 1200, "output": 80, "reasoning": 40, "cache": {"read": 300}},
            },
            {
                "id": "m_old",
                "type": "assistant",
                "time": {"created": 1000, "completed": 1100},
                "content": [{"type": "text", "text": "旧回复"}],
            },
        ]
        mock_cli = _MockOcClient(v2_rows)
        reply_txt, snap = oc_drv._fetch_latest_assistant_reply(mock_cli, "ses_v2")  # type: ignore[arg-type]
        self.assertEqual(reply_txt, "V2 最新回复")
        self.assertEqual(snap.context_used_tokens, 1580)
        settled, settled_reason = oc_drv._check_turn_settled_via_messages(mock_cli, "ses_v2", prompt_sent_ms=1900)  # type: ignore[arg-type]
        self.assertTrue(settled)
        self.assertEqual(settled_reason, "succeeded")

        # SSE session.usage.updated 事件必须更新 usage
        fake_h = SessionHandle(logical_sid="oc_u1", harness="opencode", native_session_id="ses_v2", cwd=".", role="explorer", model="opencode/deepseek-v4.1-flash-free")
        st_u: dict = {
            "chunks": [], "ended_texts": [], "tool_names": {}, "tool_inputs": {},
            "tool_events": [], "denied": [], "ctx": {"permission_map": {}},
            "usage": UsageSnapshot(source="exact"), "stop_reason": "end_turn",
            "error_message": "", "error_code": "", "retryable": False,
            "watermark_trigger": "", "retry_count": 0, "retry_first_ts": 0.0, "last_event": "",
        }
        oc_drv._handle_sse_event(
            {
                "type": "session.usage.updated",
                "data": {"sessionID": "ses_v2", "tokens": {"input": 35000, "output": 2000, "cache": {"read": 5000}}},
            },
            fake_h,
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            st_u,
            TurnLivenessTracker(TurnLivenessPolicy(idle_timeout_sec=30.0)),
            threading.Event(),
            None,
            None,
            lambda *_a, **_k: None,
        )
        self.assertEqual(st_u["usage"].context_used_tokens, 42000)

        # 2. (#42) explorer_runner 不得误用 res.tool_calls，且 _run_reflect_37 (#45) 必须接收并透传 wm
        exp_src = inspect.getsource(ExplorerLifecycleRunner)
        self.assertNotIn(".tool_calls", exp_src)
        sig_r37 = inspect.signature(ExplorerLifecycleRunner._run_reflect_37)
        self.assertIn("wm", sig_r37.parameters)

        # 3. (#43) driver_router.open_role_session 的 resume_ref 分支消费 window_safety 计算安全窗口
        rt_src = inspect.getsource(MultiHarnessRouter.open_role_session)
        self.assertIn("compute_safe_window_clock", rt_src)
        self.assertIn("resume_locked", rt_src)

        # 4. (#44) 退修短槽 REVISION_TASK.md 包含工作树实存目录清单与 submission/ -> ./ 路径映射提示
        with tempfile.TemporaryDirectory() as td:
            wt = Path(td) / "wt_rev"
            snap_dir = Path(td) / "snap"
            (snap_dir / "papers" / "demo_p").mkdir(parents=True, exist_ok=True)
            (snap_dir / "papers" / "demo_p" / "paper.md").write_text("# Demo", encoding="utf-8")
            (snap_dir / "scripts").mkdir(parents=True, exist_ok=True)
            (snap_dir / "scripts" / "solve.py").write_text("print(1)\n", encoding="utf-8")
            wt.mkdir(parents=True, exist_ok=True)
            (wt / "inputs").mkdir(parents=True, exist_ok=True)
            (wt / "inputs" / "PROBLEM_BRIEF.md").write_text("# Problem", encoding="utf-8")

            conn = sqlite3.connect(":memory:")
            conn.row_factory = sqlite3.Row
            conn.execute(
                """
                CREATE TABLE review_queue (
                    review_id TEXT PRIMARY KEY,
                    source_node_id TEXT,
                    artifact_snapshot_abs_path TEXT,
                    revision_requests_json TEXT,
                    stage1_ledger_json TEXT,
                    stage2_verdict_json TEXT,
                    manuscript_title TEXT,
                    manuscript_dir_rel_path TEXT,
                    stage2_report_md TEXT,
                    reviewer_summary_md TEXT
                )
                """
            )
            conn.execute(
                "INSERT INTO review_queue VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    "rev_t1",
                    "n_orig",
                    str(snap_dir),
                    json.dumps(["修复 submission/scripts/solve.py 的精度误差"], ensure_ascii=False),
                    json.dumps({"claims": [{"claim_id": "C1", "statement": "s1"}]}, ensure_ascii=False),
                    json.dumps({"verdict": "NEEDS_CRITICAL_FIX"}, ensure_ascii=False),
                    "Demo Title",
                    "papers/demo_p",
                    "审稿报告：submission/papers/demo_p/paper.md 缺证书",
                    "需补精确验证",
                ),
            )
            _prepare_revision_task_bundle(conn, target_review_id="rev_t1", wt_dir=wt, revision_mode="FIX")
            conn.close()
            rev_md = (wt / "REVISION_TASK.md").read_text(encoding="utf-8")
            self.assertIn("submission/", rev_md)
            self.assertIn("papers/demo_p", rev_md)
            self.assertIn("scripts/solve.py", rev_md)
            self.assertIn("inputs/", rev_md)

        # 5. (#46) SessionMcpGateway 同进程同 sid 确定性 HMAC 令牌防 Codex 跨阶段 resume HTTP 401
        gw1 = SessionMcpGateway(host="127.0.0.1", port=0)
        gw2 = SessionMcpGateway(host="127.0.0.1", port=0)
        gw1.start()
        gw2.start()
        try:
            r1 = gw1.register_session(session_id="gw-comp-n1", workspace_root=".", role="lineage_companion", node_id="n1")
            tok1 = r1["token"]
            self.assertTrue(tok1.startswith("gw1."))
            self.assertIsNotNone(gw1.authenticate("gw-comp-n1", tok1))
            gw1.unregister_session("gw-comp-n1")
            # 注销后立刻拒绝访问
            self.assertIsNone(gw1.authenticate("gw-comp-n1", tok1))
            # 同一进程内跨阶段重登（REFLECT_37 -> HANDOFF_SEAL）令牌确定性一致，保 Codex 常驻连接零 401
            r2 = gw1.register_session(session_id="gw-comp-n1", workspace_root=".", role="lineage_companion", node_id="n1")
            self.assertEqual(r2["token"], tok1)
            self.assertIsNotNone(gw1.authenticate("gw-comp-n1", tok1))
            # 不同会话、不同网关实例令牌必须不同（独立 256-bit 随机进程密钥）
            r_other_sid = gw1.register_session(session_id="gw-comp-n2", workspace_root=".", role="lineage_companion", node_id="n2")
            r_other_gw = gw2.register_session(session_id="gw-comp-n1", workspace_root=".", role="lineage_companion", node_id="n1")
            self.assertNotEqual(r_other_sid["token"], tok1)
            self.assertNotEqual(r_other_gw["token"], tok1)
        finally:
            gw1.stop()
            gw2.stop()

        # 6. (#47) Antigravity 切入只读态若遗留未闭合后台命令（has_dangling_tools），必触发 cancel + needs_restart_after_cancel
        from core_python.runtime.adapters.antigravity.driver import AntigravityDriver

        with tempfile.TemporaryDirectory() as td:
            agy_drv = AntigravityDriver()
            pf = Path(td) / "phase.json"
            pf.write_text("{}", encoding="utf-8")
            cancel_calls: list[str] = []

            class _MockAcp:
                def set_session_readonly(self, sid: str, ro: bool) -> None:
                    pass

                def cancel_session(self, sid: str) -> None:
                    cancel_calls.append(sid)

            h_agy = SessionHandle(logical_sid="agy_dang_1", harness="antigravity", native_session_id="nat_1", cwd=td, role="explorer", model="gemini-4-hydrogen-low")
            agy_drv._live["agy_dang_1"] = {
                "acp": _MockAcp(),
                "phase_file": pf,
                "view": resolve_role_view("explorer", phase="NORMAL"),
                "has_dangling_tools": True,
                "needs_restart_after_cancel": False,
            }
            agy_drv.set_readonly(h_agy, True, phase="REFLECT_37")
            self.assertEqual(cancel_calls, ["agy_dang_1"])
            self.assertTrue(agy_drv._live["agy_dang_1"]["needs_restart_after_cancel"])
            self.assertFalse(agy_drv._live["agy_dang_1"]["has_dangling_tools"])

        # 7. (#48) WaveConferenceRunner 感知 stop_event 后立即退场，不拉起孤儿重试会话
        from core_python.daemon.conference_runner import WaveConferenceRunner
        stop_ev = threading.Event()
        stop_ev.set()
        cr = WaveConferenceRunner(
            workspace_root=".",
            router=None,  # type: ignore[arg-type]
            gateway=None,  # type: ignore[arg-type]
            governance=None,  # type: ignore[arg-type]
            stop_event=stop_ev,
        )
        res_stop = cr._run_seat_single_beat(
            cid="wc_stop_1",
            qid="Q1",
            session_no=1,
            seat={"node_id": "advisor_alpha", "is_advisor": True},
            prompt_text="hi",
            chair_sandbox=Path("."),
            distinct_pool=[],
            liveness=TurnLivenessPolicy(idle_timeout_sec=30.0),
            round_label="S1_R1",
            archive_on_complete=False,
        )
        self.assertFalse(res_stop["ok"])
        self.assertEqual(res_stop["error"], "daemon_shutdown")

        # 8. (#49) submit_wave_verdict_decision 拒收 <10 字“见下”占位符及“空着槽位+休耕树却传空 actions=[]”白条
        from core_python.mcp_server.control_plane.wave_engine import submit_wave_verdict_decision
        from core_python.mcp_server.control_plane_service import init_parse0_contract
        from core_python.mcp_server.db_schema import FailClosedError, open_rw_connection

        with tempfile.TemporaryDirectory() as td:
            conn_w = open_rw_connection(Path(td) / "gw_test.db", init_schema=True)
            try:
                init_parse0_contract(
                    conn_w,
                    goal_and_completion_md="测试公报空签与占位符校验。",
                    subquestions=["Q1"],
                    autonomy_mode="AUTOPILOT",
                    max_active_branches_per_question=2,
                )
                for fid_i, sq_i in (("fam_a", 1), ("fam_b", 0)):
                    conn_w.execute(
                        """
                        INSERT INTO method_families(
                            family_id, question_id, mechanism_signature, declared_mechanism_signature_md,
                            orthogonal_contrast, family_status, slot_quota, protection_waves_left,
                            latest_tree_mandate_md, donor_node_ids_json, donor_family_ids_json, created_at
                        ) VALUES (?, 'Q1', 'sig', 'sig', 'ort', 'ACTIVE', ?, 0, '', '[]', '[]', '2026-01-01T00:00:00Z')
                        """,
                        (fid_i, sq_i),
                    )
                conn_w.execute(
                    "INSERT INTO tree_frontier_leads(lead_id, question_id, family_id, lead_kind, status, priority, goal_md, created_at, updated_at) VALUES ('lead_1','Q1','fam_a','EXTEND','OPEN',80,'g1','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')"
                )
                conn_w.execute(
                    "INSERT INTO wave_conferences(conference_id, question_id, wave_no, status, participant_nodes_json, agenda_json, critiques_ledger_json, minutes_md, board_state_json, communique_public_md, communique_json, created_at) "
                    "VALUES ('wc_t1','Q1',1,'ADJUDICATING','[]','{}','[]','','{}','','{}','2026-01-01T00:00:00Z')"
                )
                conn_w.commit()

                # 拦截“见下” 2 字符占位符
                with self.assertRaises(FailClosedError) as e_short:
                    submit_wave_verdict_decision(
                        conn_w,
                        workspace_root=td,
                        conference_id="wc_t1",
                        verdict_payload={"actions": [{"type": "SET_TREE_SLOTS", "family_id": "fam_a", "slot_quota": 1}], "communique_public_md": "见下"},
                        rationale_md="见下",
                    )
                self.assertIn("过短", str(e_short.exception))

                # 拦截空 actions=[] 且仅占用 1/2 槽位、存在休耕树 fam_b 的口头白条
                with self.assertRaises(FailClosedError) as e_blank:
                    submit_wave_verdict_decision(
                        conn_w,
                        workspace_root=td,
                        conference_id="wc_t1",
                        verdict_payload={"actions": [], "communique_public_md": "口头宣称恢复 fam_b 为 1 槽位但忘记在 actions 填结构化动作"},
                        rationale_md="同上",
                    )
                self.assertIn("actions 为空", str(e_blank.exception))
            finally:
                conn_w.close()


if __name__ == "__main__":
    unittest.main()
