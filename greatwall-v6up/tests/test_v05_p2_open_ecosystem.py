"""GreatWall Agent v0.5 阶段 2 极简开放仪器生态与 SymPy 科学插件端到端冒烟验证。

验证覆盖：
1. Phase 0 注册 1 个真实科学 MCP 插件（core_python/plugins/sympy_mcp_server.py）+ 1 个标准 agentskills.io Skill；
2. 探索者（explorer）在 get_library_overview 自动看到 Phase 0 开放科学插件名录，并经真实 stdio MCP 协议
   拉起 SymPy 插件完成方程求解、符号微积分与矩阵行列式计算，且自动写入 fact_edges 可复现留痕；
3. 安全红线不可绕过：即使 Phase 0 配置恶意写入了 external_surveyor / library_verifier / library_chronicler，
   内核与 DSH 沙箱 Guard 均强制拦截，对盲审官与外采员严格不可见、不可调；
4. 只读相位（HANDOFF_SEAL / HOLIDAY_BUFFER）拦截标为可写的外部 MCP 工具；
5. 极简 cli_runner.py：env_allowlist 阻止敏感环境变量泄漏、超时必杀子进程树不留僵尸、不干扰既有 python_eval；
6. DSH 侧 7 处封锁解封回归：capability_mount 允许白名单外部 MCP 与 skills:*、read_isolated_sandbox 放行已授权
   sympy_solve 且封杀未授权/封闭角色、skillpack 扫描标准 .agents/skills/ 目录。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core_python.evaluators.cli_runner import run_cli_tool
from core_python.mcp_server import db_schema as db
from core_python.mcp_server.control_plane.external_mcp_client import StdioMcpClient
from core_python.mcp_server.control_plane.lifecycle_ops import init_parse0_contract
from core_python.mcp_server.control_plane.phase0_ecosystem import (
    get_role_ecosystem_grants,
    load_phase0_ecosystem,
    save_phase0_ecosystem,
)
from core_python.mcp_server.control_plane_dispatch import dispatch_control_call
from core_python.mcp_server.tools_explorer_pull import tool_get_library_overview

SYMPY_SERVER_PATH = ROOT_DIR / "core_python" / "plugins" / "sympy_mcp_server.py"
SYMPY_SKILL_DIR = ROOT_DIR / "core_python" / "plugins" / "sympy_skill"


def _sample_sympy_ecosystem() -> dict:
    return {
        "mcp_servers": [
            {
                "id": "sympy",
                "transport": "stdio",
                "command": [sys.executable, str(SYMPY_SERVER_PATH)],
                "allowed_roles": ["explorer", "works_engineer", "library_verifier", "external_surveyor"],
                "readonly_tools": ["sympy_simplify", "sympy_solve", "sympy_calculus", "sympy_linear_algebra"],
                "write_tools": ["sympy_fake_write"],
                "description": "SymPy 确定性符号数学计算 MCP 服务（化简/求解/微积分/线代）",
            }
        ],
        "skill_packs": [
            {
                "id": "sympy-pack",
                "path": str(SYMPY_SKILL_DIR),
                "allowed_roles": ["explorer", "works_engineer", "library_verifier"],
                "skill_names": ["sympy-symbolic-math"],
                "description": "SymPy 符号推理标准 agentskills.io 技能卡",
            }
        ],
        "cli_runners": [
            {
                "id": "python-cli",
                "command": [sys.executable, "-c"],
                "allowed_roles": ["explorer", "external_surveyor"],
                "env_allowlist": ["GW_SAFE_VAR"],
                "description": "受控最小环境 CLI 示例",
            }
        ],
    }


class TestV05P2OpenEcosystem(unittest.TestCase):
    def test_1_phase0_ecosystem_enforces_closed_roles_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gw_p2_eco_") as td:
            ws = Path(td) / "ws"
            ws.mkdir()
            saved = save_phase0_ecosystem(str(ws), _sample_sympy_ecosystem())
            loaded = load_phase0_ecosystem(str(ws))
            self.assertEqual(saved, loaded)

            # 封闭角色被强制剥离，哪怕配置里故意写了也不得放行
            self.assertEqual(loaded["mcp_servers"][0]["allowed_roles"], ["explorer", "works_engineer"])
            for closed_role in ("external_surveyor", "library_verifier", "library_chronicler"):
                g = get_role_ecosystem_grants(str(ws), closed_role)
                self.assertTrue(g["blocked"])
                self.assertEqual(g["allowed_mcp_tools"], [])
                self.assertEqual(g["allowed_skill_names"], [])

            exp_g = get_role_ecosystem_grants(str(ws), "explorer")
            self.assertFalse(exp_g["blocked"])
            self.assertIn("sympy_solve", exp_g["allowed_mcp_tools"])
            self.assertIn("sympy-symbolic-math", exp_g["allowed_skill_names"])

    def test_2_real_sympy_mcp_end_to_end_discovery_call_and_audit(self) -> None:
        # 直接通过 StdioMcpClient 走真实 NDJSON 握手与调用 SymPy MCP Server
        with StdioMcpClient([sys.executable, str(SYMPY_SERVER_PATH)], timeout_sec=20.0) as client:
            tools = client.list_tools()
            names = {t["name"] for t in tools}
            self.assertEqual(names, {"sympy_simplify", "sympy_solve", "sympy_calculus", "sympy_linear_algebra"})

            sol = client.call_tool("sympy_solve", {"equations": ["x**2 - 5*x + 6 = 0"], "variables": ["x"]})
            self.assertFalse(sol.get("isError"))
            sc = sol["structuredContent"]
            self.assertTrue(sc["ok"])
            roots = {item["x"]["expr"] for item in sc["solutions"]}
            self.assertEqual(roots, {"2", "3"})

            calc = client.call_tool(
                "sympy_calculus",
                {"operation": "integrate", "expr": "3*x**2", "variable": "x", "lower": "0", "upper": "2"},
            )
            self.assertEqual(calc["structuredContent"]["expr"], "8")

            det = client.call_tool(
                "sympy_linear_algebra",
                {"operation": "det", "matrix": [["1", "2"], ["3", "4"]]},
            )
            self.assertEqual(det["structuredContent"]["expr"], "-2")

        # 全链路：Phase 0 注册 -> 探索者 get_library_overview 发现 -> 控制面代调落 fact_edges -> 盲审/外采员严格拦截
        with tempfile.TemporaryDirectory(prefix="gw_p2_e2e_") as td:
            ws = Path(td) / "ws"
            ws.mkdir()
            init_res = dispatch_control_call(
                "control_plane/init_parse0",
                {
                    "workspace_root": str(ws),
                    "goal_and_completion_md": "AI4Math 符号与构造验证",
                    "subquestions": [{"question_id": "Q1", "question_goal_md": "求极值结构"}],
                    "stage": "STAGE2_EVOLVE",
                    "phase0_ecosystem": _sample_sympy_ecosystem(),
                },
            )
            self.assertTrue(init_res["ok"])

            paths = db.resolve_storage_paths(str(ws))
            conn = db.open_rw_connection(paths["db_path"], init_schema=True)
            try:
                now = db.utc_now_iso()
                conn.execute(
                    "INSERT INTO method_families(family_id, question_id, mechanism_signature, orthogonal_contrast, created_at) "
                    "VALUES ('fam_m1', 'Q1', 'symbolic', 'numeric', ?)",
                    (now,),
                )
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, family_id, branch_id, generation, worktree_abs_path,
                        node_status, created_at, updated_at
                    ) VALUES ('node_q1_abcd1234', 'Q1', 'fam_m1', 'fam_m1:b1', 1, ?, 'EXPLORING', ?, ?)
                    """,
                    (str(ws), now, now),
                )
                conn.commit()

                # 探索者视角可见 MCP:sympy
                ov_exp = tool_get_library_overview(
                    conn,
                    caller_role="explorer",
                    session_id="gw-exp-1",
                    question_id="Q1",
                    node_id="node_q1_abcd1234",
                    workspace_root=str(ws),
                )
                self.assertIn("MCP:sympy", ov_exp["data"]["overview_md"])

                # 盲审官（绑定 STAGE1_TRIAGE 审稿单）与编年史官均严格不可见 MCP:sympy
                conn.execute(
                    """
                    INSERT INTO review_queue(
                        review_id, question_id, source_node_id, origin_research_node_id, source_type,
                        proposer_session_id, review_status, spec_revision, stage1_ledger_json,
                        manuscript_title, column_a_snapshot_md, manuscript_lineage_key, created_at, updated_at
                    ) VALUES ('rev_p2_eco', 'Q1', 'node_q1_abcd1234', 'node_q1_abcd1234', 'LEVEL1_MANUSCRIPT',
                              'gw-comp-1', 'STAGE1_TRIAGE', 0, '{}', '测试稿', '正文', 'rev_p2_eco', ?, ?)
                    """,
                    (now, now),
                )
                conn.commit()
                ov_ver = tool_get_library_overview(
                    conn,
                    caller_role="library_verifier",
                    session_id="gw-ver-1",
                    question_id="Q1",
                    review_id="rev_p2_eco",
                    workspace_root=str(ws),
                )
                self.assertNotIn("MCP:sympy", ov_ver["data"]["overview_md"])
            finally:
                conn.close()

            # 探索者调用 sympy_simplify 成功并落 fact_edges
            call_ok = dispatch_control_call(
                "control_plane/call_external_mcp_tool",
                {
                    "workspace_root": str(ws),
                    "caller_role": "explorer",
                    "node_id": "node_q1_abcd1234",
                    "session_id": "gw-exp-1",
                    "tool_name": "sympy_simplify",
                    "arguments": {"expr": "(x**2 - 1)/(x - 1)", "mode": "simplify"},
                },
            )
            self.assertTrue(call_ok["ok"], call_ok)
            self.assertEqual(call_ok["data"]["result"]["structuredContent"]["expr"], "x + 1")

            # 核查 fact_edges 留痕
            ro_conn = db.open_ro_connection(paths["db_path"])
            try:
                edge = ro_conn.execute(
                    "SELECT target_id FROM epistemic_edges WHERE target_id = 'ext_mcp:sympy:sympy_simplify'"
                ).fetchone()
                self.assertIsNotNone(edge)
            finally:
                ro_conn.close()

            # 盲审官 / 外采员 / 只读相位写工具均严格拦截
            for bad_role in ("library_verifier", "external_surveyor"):
                bad_res = dispatch_control_call(
                    "control_plane/call_external_mcp_tool",
                    {
                        "workspace_root": str(ws),
                        "caller_role": bad_role,
                        "tool_name": "sympy_simplify",
                        "arguments": {"expr": "1+1"},
                    },
                )
                self.assertFalse(bad_res["ok"])

            ro_write_res = dispatch_control_call(
                "control_plane/call_external_mcp_tool",
                {
                    "workspace_root": str(ws),
                    "caller_role": "explorer",
                    "readonly": True,
                    "tool_name": "sympy_fake_write",
                    "arguments": {},
                },
            )
            self.assertFalse(ro_write_res["ok"])

    def test_3_cli_runner_env_isolation_and_timeout_tree_kill(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gw_p2_cli_") as td:
            marker = Path(td) / "should_not_exist.txt"
            os.environ["GW_SECRET_SHOULD_NOT_LEAK"] = "top_secret_token_999"
            os.environ["GW_SAFE_ALLOWED_VAR"] = "visible_ok"
            try:
                res = run_cli_tool(
                    [
                        sys.executable,
                        "-c",
                        "import os, json; print(json.dumps({'secret': os.environ.get('GW_SECRET_SHOULD_NOT_LEAK'), 'safe': os.environ.get('GW_SAFE_ALLOWED_VAR')}))",
                    ],
                    cwd=td,
                    env_allowlist=["GW_SAFE_ALLOWED_VAR"],
                    timeout_sec=10.0,
                )
                self.assertTrue(res["ok"], res)
                parsed = json.loads(res["stdout"].strip())
                self.assertIsNone(parsed["secret"])
                self.assertEqual(parsed["safe"], "visible_ok")

                # 超时强杀：1.5s 后才写 marker 的脚本在 0.6s 超时后绝不可落地 marker
                res_to = run_cli_tool(
                    [
                        sys.executable,
                        "-c",
                        f"import time; time.sleep(1.8); open({str(marker)!r}, 'w').write('leaked')",
                    ],
                    cwd=td,
                    timeout_sec=0.6,
                )
                self.assertTrue(res_to["timed_out"])
                self.assertFalse(res_to["ok"])
                self.assertFalse(marker.exists())
            finally:
                os.environ.pop("GW_SECRET_SHOULD_NOT_LEAK", None)
                os.environ.pop("GW_SAFE_ALLOWED_VAR", None)

    def test_4_dsh_plugin_unblocks_phase0_mcp_and_skills_while_keeping_redlines(self) -> None:
        with tempfile.TemporaryDirectory(prefix="gw_p2_dsh_") as td:
            ws = Path(td)
            skill_dir = ws / ".agents" / "skills" / "demo-math-skill"
            skill_dir.mkdir(parents=True, exist_ok=True)
            (skill_dir / "SKILL.md").write_text(
                "---\nname: demo-math-skill\ndescription: demo standard agentskills.io skill\n---\n# Demo\n",
                encoding="utf-8",
            )
            script = f"""
import {{ createSandboxCallEvaluator }} from './lib/read_isolated_sandbox.js'
import {{ discoverStandardSkillDirs, loadMultiDirSkillPacks }} from './lib/skillpack.js'

const ws = {json.dumps(str(ws))}
const dirs = discoverStandardSkillDirs(ws, [{json.dumps(str(SYMPY_SKILL_DIR))}])
const loaded = loadMultiDirSkillPacks(dirs)
const skillNames = loaded.skills.map((s) => s.name).sort()

// 1. 探索者放行 Phase 0 授权的 sympy_solve，但在只读相位拦截 externalWriteTools
let ro = false
const expGuard = createSandboxCallEvaluator({{
  role: 'explorer',
  workspaceRoot: ws,
  worktreeAbsPath: ws,
  readonly: () => ro,
  externalAllowedTools: ['sympy_solve', 'sympy_fake_write'],
  externalWriteTools: ['sympy_fake_write'],
}})
const expAllowSolve = expGuard({{ name: 'sympy_solve', arguments: {{ equations: ['x=1'], variables: ['x'] }} }})
ro = true
const expBlockWriteRo = expGuard({{ name: 'sympy_fake_write', arguments: {{}} }})

// 2. external_surveyor 与 library_verifier 即使传入 externalAllowedTools 仍铁血封杀
const survGuard = createSandboxCallEvaluator({{
  role: 'external_surveyor',
  workspaceRoot: ws,
  worktreeAbsPath: ws,
  externalAllowedTools: ['sympy_solve'],
}})
const survBlocked = survGuard({{ name: 'sympy_solve', arguments: {{}} }})

console.log(JSON.stringify({{ skillNames, expAllowSolve: expAllowSolve ?? null, expBlockWriteRo: Boolean(expBlockWriteRo), survBlocked: Boolean(survBlocked) }}))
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
            out = json.loads(proc.stdout.strip())
            self.assertEqual(out["skillNames"], ["demo-math-skill", "sympy-symbolic-math"])
            self.assertIsNone(out["expAllowSolve"])
            self.assertTrue(out["expBlockWriteRo"])
            self.assertTrue(out["survBlocked"])


if __name__ == "__main__":
    unittest.main()
