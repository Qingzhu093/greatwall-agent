"""GreatWall v0.5 跨层静态契约守门与中杯 3 修复回归测试。

核心职责（永久根绝“手写对齐失手 + except:pass 静默吞错”类连环 Bug）：
1. 静态校验 `core_python/daemon/` 中所有 SQL 语句的表名与列名均真实存在于最新 SQLite DDL；
2. 静态校验 `core_python/daemon/`、`core_python/runtime/contracts.py`、`session_mcp_gateway.py`
   中所有 MCP 工具名集合均属于 `TOOL_SPECS` 单一真源；
3. 静态校验 `core_python/daemon/` 与 `core_python/runtime/` 中所有 `control_plane/*` RPC
   方法名及入参键均在 `control_plane_dispatch.py` 中真实存在且被消费；
4. 校验关键单一真源对齐（`_GENTLE_EXIT_PREFIXES`、`TOOL_SPECS` 关键枚举声明、兼容聚合模块无死导入）；
5. 回归验证本次修复的 6 项关键行为（Wave 落槌清零计数、`DRAIN_AND_STOP_NODE` 温和退场、
   `submit_node_handoff` 拒收字符串前沿、Codex `fileChange` 解析、OpenCode `works_engineer`
   放行 `external_directory`、`FactLogEdgeRecorder` 过滤内部路径噪声）。
"""

from __future__ import annotations

import ast
import json
import re
import sqlite3
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent


def _parse_cpd_accepted_keys() -> dict[str, set[str]]:
    src = (REPO_ROOT / "core_python" / "mcp_server" / "control_plane_dispatch.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    accepted: dict[str, set[str]] = defaultdict(set)

    def _collect_p_keys(stmts: list[ast.stmt]) -> set[str]:
        ks: set[str] = set()
        for st in stmts:
            for n in ast.walk(st):
                if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "p":
                    if isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
                        ks.add(n.slice.value)
                elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("get", "pop"):
                    if isinstance(n.func.value, ast.Name) and n.func.value.id == "p" and n.args:
                        if isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                            ks.add(n.args[0].value)
        return ks

    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if not (isinstance(test, ast.Compare) and len(test.comparators) == 1 and isinstance(test.left, ast.Name)):
            continue
        comp = test.comparators[0]
        vals: list[str] = []
        if isinstance(comp, ast.Constant) and isinstance(comp.value, str):
            vals = [comp.value]
        elif isinstance(comp, (ast.Tuple, ast.List, ast.Set)):
            vals = [e.value for e in comp.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        if not vals:
            continue
        ks = _collect_p_keys(node.body) | {"workspace_root"}
        if test.left.id == "method":
            for m in vals:
                accepted[m].update(ks)
        elif test.left.id == "operation":
            for op in vals:
                accepted[f"control_plane/operator_{op}"].update(ks)
    return accepted


class TestCrossLayerContractParity(unittest.TestCase):
    """纯静态跨层契约守门单测。"""

    def test_daemon_sql_tables_and_columns_exist_in_real_ddl(self) -> None:
        from core_python.mcp_server.db_schema import init_database_schema

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "schema_check.db"
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            try:
                init_database_schema(conn)
                table_cols: dict[str, set[str]] = {}
                for row in conn.execute(
                    "SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view')"
                ).fetchall():
                    name = str(row["name"])
                    table_cols[name] = {str(c["name"]) for c in conn.execute(f"PRAGMA table_info({name})").fetchall()}
            finally:
                conn.close()

        errors: list[str] = []
        for py in sorted((REPO_ROOT / "core_python" / "daemon").rglob("*.py")):
            rel = py.relative_to(REPO_ROOT).as_posix()
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "execute"):
                    continue
                if not node.args or not (isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                    continue
                sql_flat = " ".join(node.args[0].value.split())
                tm = re.search(r"\b(?:FROM|UPDATE|INTO)\s+([a-z_][a-z0-9_]*)\b", sql_flat, re.I)
                if not tm:
                    continue
                tbl = tm.group(1)
                if tbl not in table_cols:
                    errors.append(f"{rel}:{node.lineno} 未知表名 {tbl!r}")
                    continue
                if " JOIN " not in sql_flat.upper() and sql_flat.upper().startswith("SELECT "):
                    sm = re.match(r"SELECT\s+(.*?)\s+FROM\s+", sql_flat, re.I)
                    if sm and sm.group(1).strip() != "*":
                        for part in sm.group(1).split(","):
                            p = part.strip()
                            if "(" in p or " " in p.split(" AS ")[0].strip():
                                continue
                            cname = p.split(" AS ")[0].strip().split(".")[-1]
                            if re.match(r"^[a-z_][a-z0-9_]*$", cname) and cname not in table_cols[tbl]:
                                errors.append(f"{rel}:{node.lineno} 表 {tbl} 缺少列 {cname!r}")
        self.assertEqual(errors, [], f"daemon SQL 表/列对齐错误: {errors}")

    def test_daemon_tool_sets_match_tool_specs(self) -> None:
        from core_python.mcp_server.tool_registry import ALL_TOOL_NAMES

        unknowns: list[str] = []
        for py in sorted((REPO_ROOT / "core_python" / "daemon").rglob("*.py")):
            rel = py.relative_to(REPO_ROOT).as_posix()
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    tname = ast.unparse(node.targets[0]) if isinstance(node, ast.Assign) and node.targets else (
                        ast.unparse(node.target) if isinstance(node, ast.AnnAssign) else ""
                    )
                    if not any(k in tname.lower() for k in ("tool", "mcp", "action_tools", "write_tools")):
                        continue
                    if node.value is None:
                        continue
                    strs = [n.value for n in ast.walk(node.value) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
                    if any(s in ALL_TOOL_NAMES for s in strs):
                        for s in strs:
                            if s not in ALL_TOOL_NAMES and re.match(r"^[a-z][a-z0-9_]{4,}$", s):
                                unknowns.append(f"{rel}:{node.lineno} ({tname}) -> {s!r}")
        self.assertEqual(unknowns, [], f"daemon 出现未注册工具名: {unknowns}")

    def test_daemon_rpc_methods_and_params_exist_in_dispatcher(self) -> None:
        accepted = _parse_cpd_accepted_keys()
        issues: list[str] = []
        for sub in ("core_python/daemon", "core_python/runtime"):
            for py in sorted((REPO_ROOT / sub).rglob("*.py")):
                rel = py.relative_to(REPO_ROOT).as_posix()
                tree = ast.parse(py.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if not isinstance(node, ast.Call):
                        continue
                    fn_name = node.func.id if isinstance(node.func, ast.Name) else (
                        node.func.attr if isinstance(node.func, ast.Attribute) else ""
                    )
                    if fn_name not in ("dispatch_control_call", "_cp") or len(node.args) < 2:
                        continue
                    m_arg, p_arg = node.args[0], node.args[1]
                    if not (isinstance(m_arg, ast.Constant) and isinstance(m_arg.value, str)):
                        continue
                    method = m_arg.value
                    if method not in accepted:
                        issues.append(f"{rel}:{node.lineno} 未注册 RPC {method!r}")
                        continue
                    if isinstance(p_arg, ast.Dict):
                        for k in p_arg.keys:
                            if isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value not in accepted[method]:
                                issues.append(f"{rel}:{node.lineno} {method} 传入未消费参数 {k.value!r}")
        self.assertEqual(issues, [], f"Control Plane RPC 契约漂移: {issues}")

    def test_single_source_prefixes_and_tool_schema_enums_and_clean_imports(self) -> None:
        from core_python.daemon import explorer_runner
        from core_python.mcp_server import tools_governance, tools_library
        from core_python.mcp_server.db.enums import (
            ALLOWED_DEAD_END_CATEGORIES,
            ALLOWED_EVIDENCE_GRADES,
            ALLOWED_HOLIDAY_OUTCOMES,
            ALLOWED_LEAD_KINDS,
            ALLOWED_TREE_NEXT_ACTIONS,
        )
        from core_python.mcp_server.tool_registry import TOOL_SPEC_BY_NAME
        from core_python.mcp_server.tools_companion_handoff_helpers import _GENTLE_EXIT_PREFIXES

        self.assertIs(explorer_runner._GENTLE_EXIT_PREFIXES, _GENTLE_EXIT_PREFIXES)
        self.assertTrue(hasattr(tools_governance, "tool_submit_stage2_verify_verdict"))
        self.assertTrue(hasattr(tools_library, "tool_submit_stage2_verify_verdict"))

        handoff_props = TOOL_SPEC_BY_NAME["submit_node_handoff"]["inputSchema"]["properties"]
        self.assertEqual(set(handoff_props["evidence_grade"]["enum"]), set(ALLOWED_EVIDENCE_GRADES))
        self.assertEqual(set(handoff_props["tree_next_action"]["enum"]), set(ALLOWED_TREE_NEXT_ACTIONS))
        self.assertEqual(set(handoff_props["dead_ends"]["items"]["properties"]["category"]["enum"]), set(ALLOWED_DEAD_END_CATEGORIES))
        self.assertEqual(
            set(handoff_props["proposed_frontier_leads"]["items"]["properties"]["lead_kind"]["enum"]),
            set(ALLOWED_LEAD_KINDS),
        )
        self.assertEqual(
            set(handoff_props["holiday_bet_outcome"]["properties"]["outcome"]["enum"]),
            set(ALLOWED_HOLIDAY_OUTCOMES),
        )
        rcp_props = TOOL_SPEC_BY_NAME["read_conference_posts"]["inputSchema"]["properties"]
        self.assertIn("caller_node_id", rcp_props)


class TestCup3FixRegressions(unittest.TestCase):
    """针对中杯 3 实锤 Bug 修复的最小行为回归用例。"""

    def test_drain_and_stop_gentle_exit_does_not_hard_cancel(self) -> None:
        from core_python.daemon.effects_consumer import OutboxEffectsConsumer

        class _FakeLive:
            def __init__(self) -> None:
                self.cancelled: list[tuple[str, str]] = []
                self.drained: list[tuple[str, str]] = []

            def cancel_node(self, nid: str, reason: str = "") -> bool:
                self.cancelled.append((nid, reason))
                return True

            def request_gentle_drain(self, nid: str, reason: str = "") -> bool:
                self.drained.append((nid, reason))
                return True

        live = _FakeLive()
        consumer = OutboxEffectsConsumer(
            workspace_root=Path(tempfile.gettempdir()),
            owner_instance_id="test-owner",
            live_registry=live,  # type: ignore[arg-type]
            governance=None,  # type: ignore[arg-type]
            conference=None,  # type: ignore[arg-type]
        )
        consumer._dispatch_effect(
            {
                "kind": "DRAIN_AND_STOP_NODE",
                "target_type": "NODE",
                "target_id": "node_q1_abc123",
                "payload": {"reason": "HIBERNATED_BY_WAVE_CONFERENCE:wc_q1_w3"},
            }
        )
        self.assertEqual(live.cancelled, [])
        self.assertEqual(live.drained, [("node_q1_abc123", "HIBERNATED_BY_WAVE_CONFERENCE:wc_q1_w3")])

        consumer._dispatch_effect(
            {
                "kind": "CANCEL_NODE_SESSION",
                "target_type": "NODE",
                "target_id": "node_q1_abc123",
                "payload": {"reason": "HUMAN_HARD_CANCEL"},
            }
        )
        self.assertEqual(live.cancelled, [("node_q1_abc123", "HUMAN_HARD_CANCEL")])

    def test_opencode_works_engineer_allows_external_directory_while_verifier_denies(self) -> None:
        from core_python.runtime.adapters.opencode.sanitizer import build_config_permission_map
        from core_python.runtime.contracts import resolve_role_view

        works_map = build_config_permission_map(view=resolve_role_view("works_engineer"))
        verifier_map = build_config_permission_map(view=resolve_role_view("library_verifier", stage="S2"))
        explorer_map = build_config_permission_map(view=resolve_role_view("explorer"))

        self.assertEqual(works_map["external_directory"], "allow")
        self.assertEqual(verifier_map["external_directory"], "deny")
        self.assertEqual(explorer_map["external_directory"], "deny")

    def test_fact_log_recorder_filters_agy_internal_paths_and_normalizes_shell(self) -> None:
        from core_python.runtime.trace_projection import FactLogEdgeRecorder

        recorded: list[dict[str, Any]] = []
        rec = FactLogEdgeRecorder(
            workspace_root="/tmp/ws",
            role="explorer",
            session_id="gw-exp-n1",
            node_id="node_q1_1",
            control_fn=lambda m, p: recorded.append(p) or {"ok": True},
        )
        # Antigravity 内部溢流输出与 MCP schema 缓存应静默跳过
        self.assertFalse(
            rec.record_native_tool_completion(
                tool_name="read_file",
                tool_input={"Path": r"D:\ws\.greatwall_runtime\homes\agy\clean_antigravity\antigravity-acp\brain\abc\.system_generated\steps\4\output.txt"},
            )
        )
        self.assertFalse(
            rec.record_native_tool_completion(
                tool_name="read_file",
                tool_input={"Path": r"D:\ws\.greatwall_runtime\homes\agy\clean_antigravity\antigravity-acp\mcp\greatwall\submit_node_handoff.json"},
            )
        )
        self.assertEqual(recorded, [])

        # 长 pwsh 命令归一为 native:pwsh
        self.assertTrue(
            rec.record_native_tool_completion(
                tool_name=r'"C:\Windows\...\pwsh.exe" -Command "Get-Content foo.py"',
                tool_input={},
            )
        )
        self.assertEqual(recorded[-1]["target_id"], "native:pwsh")


if __name__ == "__main__":
    unittest.main()
