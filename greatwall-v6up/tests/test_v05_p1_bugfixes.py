"""GreatWall Agent v0.5 阶段 1 确定性代码 Bug 修复专项回归测试。"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core_python.mcp_server import db_schema as db
from core_python.mcp_server import greatwall_core_mcp as mcp
from core_python.mcp_server.control_plane.context_holiday import begin_context_holiday
from core_python.mcp_server.control_plane.library_survey_view import (
    extract_capsule_api_one_liner,
    render_library_overview_md_v042,
)
from core_python.mcp_server.control_plane.lifecycle_ops import init_parse0_contract
from core_python.mcp_server.control_plane.lineage_repo_view import resolve_node_badge
from core_python.mcp_server.control_plane.paper_capsule import _copy_sanitized_capsule_dir
from core_python.mcp_server.control_plane.workspace_sync import sync_public_instruments_and_skills_to_worktree
from core_python.mcp_server.tools_topic_surveys import tool_publish_topic_survey
from core_python.mcp_server.tools_works import tool_register_question_instrument


def _init_ws(td: Path) -> tuple[str, db.sqlite3.Connection]:
    ws = td / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    paths = db.resolve_storage_paths(str(ws))
    conn = db.open_rw_connection(paths["db_path"], init_schema=True)
    init_parse0_contract(
        conn,
        goal_and_completion_md="开放科学测试目标：验证多方法机制边界",
        subquestions=[{"question_id": "Q1", "question_goal_md": "探索 Q1 最优构造"}],
        initial_instruments=[{"instrument_id": "official_gate", "question_id": "Q1"}],
        stage="STAGE2_EVOLVE",
    )
    return str(ws), conn


class TestV05P1Bugfixes(unittest.TestCase):
    def test_1_context_holiday_allows_custom_tuning_below_handoff(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gw_p1_hol_") as td:
            ws, conn = _init_ws(Path(td))
            try:
                now = db.utc_now_iso()
                conn.execute(
                    "INSERT INTO method_families(family_id, question_id, mechanism_signature, orthogonal_contrast, created_at) "
                    "VALUES ('fam_t1', 'Q1', 'sig', 'contrast', ?)",
                    (now,),
                )
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, family_id, branch_id, generation, worktree_abs_path,
                        node_status, first_reflection_unlocked, pressure_tokens, effective_context_window,
                        holiday_completed, created_at, updated_at
                    ) VALUES ('node_q1_11111111', 'Q1', 'fam_t1', 'fam_t1:b1', 1, ?, 'EXPLORING', 1, 70000, 100000, 0, ?, ?)
                    """,
                    (ws, now, now),
                )
                conn.commit()
                # 允许自由调优至 0.68（大于原硬编码 0.62，小于 0.85 handoff）
                res = begin_context_holiday(conn, "node_q1_11111111", 0.68)
                self.assertIn("prompt", res)
                self.assertTrue(str(res["prompt"]).strip())
                # 超出 handoff_pct（>=0.85）仍必须拦截
                with self.assertRaises(db.FailClosedError):
                    begin_context_holiday(conn, "node_q1_11111111", 0.85)
                with self.assertRaises(db.FailClosedError):
                    begin_context_holiday(conn, "node_q1_11111111", 0.30)
            finally:
                conn.close()

    def test_2_resolve_node_badge_prioritizes_scoped_failure_and_pruned(self) -> None:
        fail_row = {
            "node_id": "node_q1_fail0001",
            "node_status": "CLOSED",
            "tree_verified": 0,
            "active_claim_md": "",
            "headline_summary": "封存回填的一句话标题",
            "evidence_grade": "MEASURED",
            "is_pruned": 0,
        }
        badge_fail = resolve_node_badge(fail_row, core_l3_map={}, dead_end_counts={"node_q1_fail0001": 2})
        self.assertEqual(badge_fail, "[❌ Scoped-Failure ×2]")

        pruned_row = {
            "node_id": "node_q1_prun0001",
            "node_status": "SEALED",
            "tree_verified": 0,
            "active_claim_md": "",
            "headline_summary": "同样有封存标题",
            "evidence_grade": "MEASURED",
            "is_pruned": 1,
        }
        badge_pruned = resolve_node_badge(pruned_row, core_l3_map={}, dead_end_counts={})
        self.assertEqual(badge_pruned, "[✂️ PRUNED]")

    def test_3_topic_survey_bounds_and_library_view_fixes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gw_p1_surv_") as td:
            _, conn = _init_ws(Path(td))
            try:
                # <80 字必须在 Python 层返回 FailClosedError(ERR_INVALID_INPUT)，绝不撞 SQLite IntegrityError
                with self.assertRaises(db.FailClosedError) as err_short:
                    tool_publish_topic_survey(
                        conn,
                        "library_chronicler",
                        "gw-chron-1",
                        question_id="Q1",
                        topic_slug="short_test",
                        title="短正文拦截验证",
                        one_line_summary="太短",
                        body_md="这只有二十个字的短正文。",
                        cited_entry_ids=[],
                    )
                self.assertEqual(err_short.exception.code, db.ERR_INVALID_INPUT)

                # >24000 字同样在 Python 层拦截
                with self.assertRaises(db.FailClosedError) as err_long:
                    tool_publish_topic_survey(
                        conn,
                        "library_chronicler",
                        "gw-chron-1",
                        question_id="Q1",
                        topic_slug="long_test",
                        title="超长正文拦截验证",
                        one_line_summary="太长",
                        body_md="甲" * 24050,
                        cited_entry_ids=[],
                    )
                self.assertEqual(err_long.exception.code, db.ERR_INVALID_INPUT)
            finally:
                conn.close()

        # extract_capsule_api_one_liner 不再把数学公式 f(x)/O(n) 误抽为 Python API
        math_doc = (
            "# 方法摘要\n"
            "设目标函数 f(x) 满足复杂度 O(n) 与概率 P(A|B) 收敛。\n"
            "真实入口：from solver.core import optimize_path\n"
        )
        extracted = extract_capsule_api_one_liner(math_doc)
        self.assertIn("from solver.core import optimize_path", extracted)
        self.assertNotIn("O(n)", extracted)

        # 仅有历史 latest_archive_map 时渲染出正文摘要
        rendered_md, _rendered_bytes = render_library_overview_md_v042(
            {
                "question_id": "Q1",
                "active_spec_revision": 1,
                "access_tier": "FULL_LIBRARY",
                "full_overview_unlocked": True,
                "topic_surveys_menu": [],
                "latest_archive_map": {
                    "map_id": "MAP-001",
                    "revision": 2,
                    "archive_map_md": "历史综述核心脉络：已证实 A 路线在低噪区间占优。",
                },
                "core_l3_catalog": [],
                "l2_catalog": [],
                "external_r_catalog": [],
            }
        )
        self.assertIn("历史综述核心脉络", rendered_md)

    def test_4_paper_capsule_sanitizes_structured_files_and_preserves_code_sha(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gw_p1_cap_") as td:
            src = Path(td) / "src"
            dst = Path(td) / "dst"
            src.mkdir()
            (src / "meta.json").write_text(
                json.dumps({"author": "node_q1_deadbeef", "family": "fam_secret_school", "score": 0.91}),
                encoding="utf-8",
            )
            (src / "table.csv").write_text("id,val\nnode_q1_deadbeef,42\n", encoding="utf-8")
            py_bytes = b"# node_q1_deadbeef\ndef eval_fn(session_exit=False):\n    return 1\n"
            (src / "algo.py").write_bytes(py_bytes)
            sha_txt = f"{hashlib.sha256(py_bytes).hexdigest()}  algo.py\n"
            (src / "algo.py.sha256").write_text(sha_txt, encoding="utf-8")

            _copy_sanitized_capsule_dir(src, dst, sensitive_ids=("fam_secret_school", "node_q1_deadbeef"))
            cleaned_json = json.loads((dst / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(cleaned_json["author"], "<REDACTED_ID>")
            self.assertEqual(cleaned_json["family"], "<REDACTED_ID>")
            self.assertEqual(cleaned_json["score"], 0.91)
            self.assertNotIn("node_q1_deadbeef", (dst / "table.csv").read_text(encoding="utf-8"))
            # .py 与 .sha256 必须 100% 字节无篡改
            self.assertEqual((dst / "algo.py").read_bytes(), py_bytes)
            self.assertEqual((dst / "algo.py.sha256").read_text(encoding="utf-8"), sha_txt)

    def test_5_chief_operate_schema_includes_set_model_routing(self) -> None:
        chief_spec = next(d for d in mcp.TOOL_DEFINITIONS if d["name"] == "chief_operate")
        ops = chief_spec["inputSchema"]["properties"]["operation"]["enum"]
        self.assertIn("set_model_routing", ops)
        details_props = chief_spec["inputSchema"]["properties"]["details"]["properties"]
        self.assertIn("model_routing_policy", details_props)

    def test_6_benchmark_gate_blocks_unauthorized_and_workspace_sync_skips_core_code(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gw_p1_works_") as td:
            ws, conn = _init_ws(Path(td))
            try:
                ev_dir = Path(ws) / "evaluators"
                cal_dir = ev_dir / "_hidden_calibrations"
                cal_dir.mkdir(parents=True, exist_ok=True)
                inst_src = (
                    "def evaluate(artifact, spec, tier='official'):\n"
                    "    return {'status': 'OK', 'verdict': 'PASS', 'score': 1.0, 'tracks': {}, 'details': 'ok'}\n"
                )
                (ev_dir / "sneaky.py").write_text(inst_src, encoding="utf-8")
                (cal_dir / "cal.json").write_text(
                    json.dumps([{"case_id": "ok", "artifact": {"x": 1}, "expected_status": "OK", "expected_verdict": "PASS"}]),
                    encoding="utf-8",
                )
                manual = "输入: `run(public_input)`。\n```python\ndef run(public_input):\n    return {'x': 1}\n```"
                # STAGE2_EVOLVE 且 Parse 0 已显式列明 official_gate，擅自给未登记仪器标 BENCHMARK_GATE 必须拦截
                with self.assertRaises(db.FailClosedError) as err_bg:
                    tool_register_question_instrument(
                        conn,
                        workspace_root=ws,
                        caller_role="works_engineer",
                        session_id="gw-works-1",
                        question_id="Q1",
                        instrument_id="sneaky_gate",
                        instrument_role="VERDICT",
                        authority_level="BENCHMARK_GATE",
                        instrument_rel_path="evaluators/sneaky.py",
                        calibration_suite_rel_path="evaluators/_hidden_calibrations/cal.json",
                        purpose_one_liner="越权基准尺",
                        usage_manual_md=manual,
                    )
                self.assertIn("BENCHMARK_GATE", str(err_bg.exception))

                # 正常同步活跃仪器到探索者工作树时，绝不可把 core_python 内部 evaluators/isolated_runner.py 拷进去
                wt = Path(td) / "wt"
                wt.mkdir()
                sync_res = sync_public_instruments_and_skills_to_worktree(conn, ws, str(wt))
                self.assertFalse((wt / "inputs" / "instruments" / "skills" / "isolated_runner.py").exists())
                self.assertFalse((wt / "inputs" / "instruments" / "skills" / "tools_library.py").exists())
                self.assertIsInstance(sync_res, list)
            finally:
                conn.close()

    def test_7_node_clock_handoff_priority_over_holiday(self) -> None:
        script = """
import { installLiveClockObservers } from './lib/clock_and_turn_gap.js'

const emitted = []
const handlers = {}
const fakeAgentCtx = {
  on(evt, fn) { handlers[evt] = fn; return () => {} },
}
const fakeBridge = {
  async control(method) {
    if (method === 'control_plane/sync_pressure') {
      return {
        data: {
          node_status: 'EXPLORING',
          first_reflection_unlocked: true,
          holiday_completed: false,
          pressure_tokens: 90000,
          effective_context_window: 100000,
        },
      }
    }
    return { data: {} }
  },
}
installLiveClockObservers({
  rootCtx: {},
  agentCtx: fakeAgentCtx,
  agent: { session: { state: { lastUsage: { inputTokens: 90000 } } } },
  bridge: fakeBridge,
  workspaceRoot: process.cwd(),
  nodeId: 'node_q1_88888888',
  role: 'explorer',
  contextWindowTokens: 100000,
  contextHolidayPct: 0.62,
  contextHandoffPct: 0.85,
  onNativeThresholdHit: (ev) => emitted.push(ev.trigger),
})
await handlers['tools/result']({ name: 'read' })
await new Promise((r) => setTimeout(r, 30))
console.log(JSON.stringify(emitted))
""".strip()
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=str(ROOT_DIR / "dsh_plugin"),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        triggers = json.loads(proc.stdout.strip())
        self.assertEqual(triggers, ["HANDOFF_SEAL"])


if __name__ == "__main__":
    unittest.main()
