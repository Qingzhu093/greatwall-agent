"""GreatWall v0.4.3-alpha.2 核心第一性原理重构回归测试套件。

覆盖：
1. 三类槽位全栈对齐（is_revise_leaf / is_human_reserve 固化、Parse 0 单树上限调节、normal 满载仍派 revise_short、缩槽豁免退修）；
2. 洁净节点微仓库 Push（自动落盘 README.md、过滤 runs/ 与 scratch/ 与 tmp_*）与子代洁净继承；
3. 全院多角色差异化 Pull 视图（有沙箱 Clone 落盘 + Stage 2 双盲脱敏 Clone + 无沙箱无损分页纯文本）；
4. 工单轻索引防 Spill 与按 ticket_id 单查、BENCHMARK_GATE 精确升版锁、研讨会卡 2 新增 NON_BLOCKING 构想与 global_landscape 双轨综述。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core_python.mcp_server import db_schema as db
from core_python.mcp_server.control_plane import lifecycle_ops, operator_ops
from core_python.mcp_server.control_plane.scheduler_rules import schedule_control_plane_snapshot
from core_python.mcp_server.control_plane.tree_frontier import (
    add_frontier_lead,
    ensure_parse0_seed_trees,
    reconcile_tree_frontier_spawns,
)
from core_python.mcp_server.control_plane.tree_worktree_prep import prepare_node_worktree
from core_python.mcp_server.control_plane.wave_ledger import build_wave_hard_ledger, compact_hard_ledger
from core_python.mcp_server.control_plane.workspace_sync import backup_retained_candidate_snapshot
from core_python.mcp_server.tools_companion import tool_get_companion_context, tool_record_reflection_and_unlock_pull
from core_python.mcp_server.tools_explorer_pull import tool_get_library_entry
from core_python.mcp_server.tools_works import (
    tool_get_works_engineering_queue,
    tool_register_question_instrument,
    tool_upgrade_instrument_with_calibration,
)


def _setup_ws(tmp: Path) -> tuple[str, db.sqlite3.Connection]:
    ws = tmp / "ws"
    data_dir = tmp / "data"
    ws.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ["GREATWALL_DATA_DIR"] = str(data_dir)
    paths = db.resolve_storage_paths(str(ws), create_dirs=True)
    db.reset_initialized_db_cache(paths["db_path"])
    conn = db.open_rw_connection(paths["db_path"], init_schema=True, force_init=True)
    try:
        lifecycle_ops.init_parse0_contract(
            conn,
            goal_and_completion_md="证明核心结构边界并给出可复现构造。",
            subquestions=["Q1"],
            max_revise_per_family=1,
            human_reserve_slots=1,
            seed_families=[
                {
                    "question_id": "Q1",
                    "family_id": "fam_alpha",
                    "mechanism_signature": "几何不变量学派",
                    "orthogonal_contrast": "纯几何构造",
                    "slot_quota": 1,
                }
            ],
        )
        operator_ops.operator_command(
            conn,
            operation="apply_arrangement",
            actor_source="human_ui",
            workspace_root=str(ws),
            arrangement={
                "scope_type": "PROJECT",
                "target_id": "ALL",
                "max_concurrent_workers": 1,
                "max_revise_per_family": 1,
                "human_reserve_slots": 1,
            },
        )
        conn.execute("UPDATE parse0_contract SET stage = 'STAGE2_EVOLVE' WHERE contract_id = 'active'")
        conn.commit()
        ensure_parse0_seed_trees(conn, workspace_root=str(ws))
    except Exception:
        conn.close()
        raise
    return str(ws), conn


class TestV043Alpha2Core(unittest.TestCase):
    def tearDown(self) -> None:
        os.environ.pop("GREATWALL_DATA_DIR", None)

    def test_1_three_bucket_slots_and_parse0_tunable_limits(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws, conn = _setup_ws(Path(td))
            try:
                p0 = conn.execute(
                    "SELECT max_revise_per_family, human_reserve_slots FROM parse0_contract WHERE contract_id = 'active'"
                ).fetchone()
                self.assertEqual(int(p0["max_revise_per_family"]), 1)
                self.assertEqual(int(p0["human_reserve_slots"]), 1)

                # ensure_parse0_seed_trees 已按 slot_quota=1 建好首把主线铲子，占满 normal=1
                norm_node = conn.execute(
                    "SELECT node_id, is_revise_leaf, is_human_reserve FROM lineage_nodes WHERE family_id = 'fam_alpha' ORDER BY created_at ASC LIMIT 1"
                ).fetchone()
                self.assertIsNotNone(norm_node)
                self.assertEqual(int(norm_node["is_revise_leaf"]), 0)
                self.assertEqual(int(norm_node["is_human_reserve"]), 0)
                # 补齐主线首代开局寄语，使其进入 explorers_ready_to_run
                conn.execute(
                    "UPDATE lineage_nodes SET spawn_guidance_md = '聚焦几何不变量核心界限。' WHERE node_id = ?",
                    (norm_node["node_id"],),
                )
                conn.commit()

                # 再给同一棵树加一个 REVISE_MANUSCRIPT 退修前沿，即使 normal 槽已满也应独立拉起退修短槽
                now = db.utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO review_queue(
                        review_id, question_id, source_node_id, source_type, proposer_session_id,
                        review_status, spec_revision, created_at, updated_at
                    ) VALUES ('rev_001', 'Q1', ?, 'LEVEL1_MANUSCRIPT', 'p1', 'CLOSED_REVISE', 0, ?, ?)
                    """,
                    (norm_node["node_id"], now, now),
                )
                conn.commit()
                lead_rev = add_frontier_lead(
                    conn,
                    question_id="Q1",
                    family_id="fam_alpha",
                    lead_kind="REVISE_MANUSCRIPT",
                    anchor_node_id=str(norm_node["node_id"]),
                    target_review_id="rev_001",
                    goal_md="定向修复盲审硬伤",
                    priority=220,
                )
                reconcile_tree_frontier_spawns(conn, workspace_root=ws, question_id="Q1")
                rev_node = conn.execute(
                    "SELECT node_id, is_revise_leaf, node_status FROM lineage_nodes WHERE family_id = 'fam_alpha' AND is_revise_leaf = 1 ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
                self.assertIsNotNone(rev_node)
                self.assertEqual(int(rev_node["is_revise_leaf"]), 1)
                self.assertEqual(str(rev_node["node_status"]), "ACTIVE_REVISING")

                # 调度快照中：主线与退修同时在 ready 列表，退修标为 revise_short，且不挤占 normal 槽
                snap = schedule_control_plane_snapshot(conn, workspace_root=ws)
                self.assertEqual(snap["max_revise_per_family"], 1)
                self.assertEqual(snap["human_reserve_slots"], 1)
                tiers = {n["node_id"]: n["slot_tier"] for n in snap["explorers_ready_to_run"]}
                self.assertEqual(tiers.get(norm_node["node_id"]), "normal")
                self.assertEqual(tiers.get(rev_node["node_id"]), "revise_short")

                # 学派缩槽 set_slots(0) 排空主线节点，但豁免在途退修短槽！
                operator_ops.operator_command(
                    conn,
                    operation="family_manage",
                    actor_source="human_ui",
                    workspace_root=ws,
                    details={"family_id": "fam_alpha", "mode": "set_slots", "slot_quota": 0},
                )
                rev_after = conn.execute(
                    "SELECT control_state FROM lineage_nodes WHERE node_id = ?",
                    (rev_node["node_id"],),
                ).fetchone()
                norm_after = conn.execute(
                    "SELECT control_state FROM lineage_nodes WHERE node_id = ?",
                    (norm_node["node_id"],),
                ).fetchone()
                self.assertEqual(str(rev_after["control_state"]), "AUTO_RUNNING")
                self.assertIn(str(norm_after["control_state"]), ("DRAIN_AFTER_TURN", "DRAIN_AFTER_HANDOFF"))
            finally:
                conn.close()

    def test_2_clean_micro_repo_push_and_clean_child_inheritance(self) -> None:
        from core_python.mcp_server.tools_explorer_pull import tool_pull_lineage

        with tempfile.TemporaryDirectory() as td:
            ws, conn = _setup_ws(Path(td))
            try:
                wt_parent = Path(ws) / "worktrees" / "node_p1"
                (wt_parent / "tools").mkdir(parents=True, exist_ok=True)
                (wt_parent / "solvers").mkdir(parents=True, exist_ok=True)
                (wt_parent / "runs").mkdir(parents=True, exist_ok=True)
                (wt_parent / "papers" / "main_result").mkdir(parents=True, exist_ok=True)
                (wt_parent / "tools" / "kernel.py").write_text("def solve():\n    return 42\n", encoding="utf-8")
                (wt_parent / "tools" / "params.json").write_text('{"k": 42}\n', encoding="utf-8")
                (wt_parent / "solvers" / "custom.py").write_text("X = 7\n", encoding="utf-8")
                (wt_parent / "runs" / "trial_001.json").write_text('{"ok": true}\n', encoding="utf-8")
                (wt_parent / "root_junk.py").write_text("x = 1\n", encoding="utf-8")
                (wt_parent / "papers" / "main_result" / "paper.md").write_text("# 核心定理\n正文\n", encoding="utf-8")

                # alpha.3：Push 收录完全遵从伴随自主核定的 curated_packages + 送审论文目录，不再自动盲扫
                snap_path = backup_retained_candidate_snapshot(
                    workspace_root=ws,
                    branch_id="fam_alpha:root",
                    worktree_abs_path=str(wt_parent),
                    curated_packages=["tools/kernel.py", "tools/params.json", "solvers/custom.py"],
                    submitted_paper_dirs=["papers/main_result"],
                    repo_readme_md="# node_p1\n\n干净微仓库 README。\n",
                )
                self.assertTrue(snap_path)
                sp = Path(snap_path)
                self.assertTrue((sp / "README.md").is_file(), "封存快照必须自动落盘 README.md")
                self.assertTrue((sp / "tools" / "kernel.py").is_file(), "伴随选入的代码必须保留")
                self.assertTrue((sp / "tools" / "params.json").is_file(), "伴随选入的非 .py 配置必须保留")
                self.assertTrue((sp / "solvers" / "custom.py").is_file(), "伴随选入的非 tools/ 模块必须保留")
                self.assertTrue((sp / "papers" / "main_result" / "paper.md").is_file(), "本代论文包必须保留")
                self.assertFalse((sp / "runs").exists(), "未选入的 runs/ 不得自动混入")
                self.assertFalse((sp / "root_junk.py").exists(), "未选入的根目录杂物不得自动混入")

                # alpha.3：顺延子代从干净空白工作台起步（无 .parent_archive/，无系统硬塞 tools/）
                now = db.utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, family_id, branch_id, generation, worktree_abs_path,
                        node_status, retained_snapshot_abs_path, created_at, updated_at
                    ) VALUES ('node_p1', 'Q1', 'fam_alpha', 'fam_alpha:root', 1, ?, 'SEALED', ?, ?, ?)
                    """,
                    (str(wt_parent), snap_path, now, now),
                )
                conn.commit()
                fam_row = conn.execute("SELECT * FROM method_families WHERE family_id = 'fam_alpha'").fetchone()
                anc_row = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = 'node_p1'").fetchone()
                wt_child = prepare_node_worktree(
                    conn,
                    workspace_root=ws,
                    node_id="node_c1",
                    question_id="Q1",
                    family_row=fam_row,
                    anchor_node=anc_row,
                    secondary_intra_ids=[],
                    cross_donor_ids=[],
                    lead_kind="EXTEND",
                )
                self.assertTrue(wt_child.is_dir())
                self.assertFalse((wt_child / ".parent_archive").exists(), "alpha.3 已彻底废除 .parent_archive/")
                self.assertFalse((wt_child / "tools" / "kernel.py").exists(), "开局桌面保持洁净空白，由新一代伴随按需预 Clone")

                # 新一代伴随（PRE_SPAWN）调用 pull_lineage(checkout) 完整克隆父微仓库至本地可写目录，本地改写绝不伤远端原件
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, family_id, branch_id, parent_node_id, generation, worktree_abs_path,
                        node_status, created_at, updated_at
                    ) VALUES ('node_c1', 'Q1', 'fam_alpha', 'fam_alpha:root', 'node_p1', 2, ?, 'EXPLORING', ?, ?)
                    """,
                    (str(wt_child), now, now),
                )
                conn.commit()
                co = tool_pull_lineage(
                    conn,
                    workspace_root=ws,
                    caller_role="lineage_companion",
                    session_id="gw-comp-node_c1",
                    node_id="node_c1",
                    mode="checkout",
                    target_node_id="node_p1",
                )
                self.assertTrue(co["ok"])
                cloned_dir = wt_child / ".greatwall_donors" / "node_p1"
                self.assertTrue((cloned_dir / "README.md").is_file())
                self.assertFalse((cloned_dir / "NODE_README.md").exists(), "禁止制造双 README 分裂")
                self.assertTrue((cloned_dir / "tools" / "params.json").is_file())
                self.assertTrue((cloned_dir / "solvers" / "custom.py").is_file())
                # 本地副本完全可写，且改写绝不污染远端不可变快照原件
                (cloned_dir / "tools" / "kernel.py").write_text("def solve():\n    return 999\n", encoding="utf-8")
                self.assertIn("return 42", (sp / "tools" / "kernel.py").read_text(encoding="utf-8"))
            finally:
                conn.close()

    def test_3_role_specific_pull_views_clone_blind_and_paginated(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws, conn = _setup_ws(Path(td))
            try:
                now = db.utc_now_iso()
                wt_exp = Path(ws) / "worktrees" / "node_exp"
                wt_exp.mkdir(parents=True, exist_ok=True)
                wt_author = Path(ws) / "worktrees" / "node_author"
                (wt_author / "papers" / "p1" / "appendix").mkdir(parents=True, exist_ok=True)
                (wt_author / "papers" / "p1" / "paper.md").write_text(
                    "# 定理一\n\n## 引言\n参考 node_author 与 fam_alpha 内部笔记。\n\n## 主证明\n" + ("严谨推导段落。" * 300),
                    encoding="utf-8",
                )
                (wt_author / "papers" / "p1" / "CAPSULE_API.md").write_text(
                    "```python\ndef compute_bound(n: int) -> float: ...\n```\n",
                    encoding="utf-8",
                )
                (wt_author / "papers" / "p1" / "appendix" / "solver.py").write_text(
                    "# author: fam_alpha node_author\ndef compute_bound(n: int) -> float:\n    return 1.0 / max(1, n)\n",
                    encoding="utf-8",
                )
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, family_id, branch_id, generation, worktree_abs_path,
                        node_status, first_reflection_unlocked, pressure_tokens, effective_context_window,
                        created_at, updated_at
                    ) VALUES ('node_exp', 'Q1', 'fam_alpha', 'fam_alpha:root', 1, ?, 'EXPLORING', 1, 160000, 360000, ?, ?),
                             ('node_conf', 'Q1', 'fam_alpha', 'fam_alpha:root', 1, ?, 'SEALED', 1, 310000, 360000, ?, ?)
                    """,
                    (str(wt_exp), now, now, str(wt_author), now, now),
                )
                conn.execute("UPDATE lineage_nodes SET briefing_sealed_at = ? WHERE node_id = 'node_conf'", (now,))
                conn.execute(
                    """
                    INSERT INTO review_queue(
                        review_id, question_id, source_node_id, source_type, proposer_session_id,
                        review_status, spec_revision, stage1_ledger_json, stage1_locked_at,
                        final_locked_at, final_verdict, rigor_score, created_at, updated_at
                    ) VALUES ('rev_acc', 'Q1', 'node_conf', 'LEVEL1_MANUSCRIPT', 'p1', 'CLOSED_ACCEPTED', 0, '[]', ?, ?, 'ACCEPT', 9, ?, ?),
                             ('rev_s1', 'Q1', 'node_conf', 'LEVEL1_MANUSCRIPT', 'p2', 'STAGE1_TRIAGE', 0, '[]', NULL, NULL, NULL, NULL, ?, ?),
                             ('rev_s2', 'Q1', 'node_conf', 'LEVEL1_MANUSCRIPT', 'p3', 'STAGE2_BLIND_VERIFY', 0, '[]', ?, NULL, NULL, NULL, ?, ?)
                    """,
                    (now, now, now, now, now, now, now, now, now),
                )
                paths = db.resolve_storage_paths(ws, create_dirs=True)
                cap_dir = paths["library_capsules_dir"] / "L3-001"
                (cap_dir / "appendix").mkdir(parents=True, exist_ok=True)
                paper_raw = (wt_author / "papers" / "p1" / "paper.md").read_text(encoding="utf-8")
                api_raw = (wt_author / "papers" / "p1" / "CAPSULE_API.md").read_text(encoding="utf-8")
                (cap_dir / "paper.md").write_text(paper_raw, encoding="utf-8")
                (cap_dir / "CAPSULE_API.md").write_text(api_raw, encoding="utf-8")
                (cap_dir / "appendix" / "solver.py").write_text(
                    (wt_author / "papers" / "p1" / "appendix" / "solver.py").read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                manifest = {
                    "files": [
                        {"rel_path": "paper.md", "size_bytes": len(paper_raw.encode("utf-8"))},
                        {"rel_path": "CAPSULE_API.md", "size_bytes": len(api_raw.encode("utf-8"))},
                        {"rel_path": "appendix/solver.py", "size_bytes": 120},
                    ]
                }
                conn.execute(
                    """
                    INSERT INTO internal_research_ledger(
                        entry_id, question_id, ledger_type, entry_tier, l3_entry_kind, goal_coverage,
                        verified_spec_revision, author_family_id, author_node_id, title, abstract_md,
                        exact_verified_scope_md, body_proof_or_code_md, capsule_dir_abs_path,
                        capsule_manifest_json, capsule_api_md, verified_review_id, is_active, created_at
                    ) VALUES (
                        'L3-001', 'Q1', 'L3_VERIFIED', 'CORE', 'POS_THEOREM', 'PARTIAL_OR_LEMMA',
                        0, 'fam_alpha', 'node_author', '主定理', '严格证明了核心边界。', '适用于所有正整数 n。',
                        ?, ?, ?, ?, 'rev_acc', 1, ?
                    )
                    """,
                    (
                        paper_raw,
                        str(cap_dir),
                        json.dumps(manifest, ensure_ascii=False),
                        api_raw,
                        now,
                    ),
                )
                conn.commit()

                # 1) 有沙箱 explorer -> Clone 落盘至 .greatwall_library/L3-001/，MCP 回执轻量含 toc
                r_exp = tool_get_library_entry(
                    conn,
                    caller_role="explorer",
                    session_id="gw-exp-node_exp",
                    entry_id="L3-001",
                    node_id="node_exp",
                    workspace_root=ws,
                )
                self.assertEqual(r_exp["data"]["view_mode"], "DISK_CLONE")
                self.assertTrue((wt_exp / ".greatwall_library" / "L3-001" / "paper.md").is_file())
                self.assertTrue((wt_exp / ".greatwall_library" / "L3-001" / "appendix" / "solver.py").is_file())
                mc_exp = r_exp["data"]["mounted_capsule"]
                self.assertTrue(len(mc_exp.get("toc") or []) >= 2)
                self.assertLess(len(json.dumps(r_exp["data"], ensure_ascii=False).encode("utf-8")), 4500)

                # 2) Stage 2 红队盲审 -> 双盲脱敏副本 Clone 至 blind_sandbox_rev_s2/.greatwall_library/L3-001/
                sb2 = paths["blind_sandboxes_dir"] / "blind_sandbox_rev_s2"
                sb2.mkdir(parents=True, exist_ok=True)
                r_s2 = tool_get_library_entry(
                    conn,
                    caller_role="library_verifier",
                    session_id="gw-ver-s2",
                    entry_id="L3-001",
                    review_id="rev_s2",
                    workspace_root=ws,
                )
                self.assertEqual(r_s2["data"]["view_mode"], "DISK_CLONE")
                self.assertTrue(r_s2["data"]["mounted_capsule"]["blind_sanitized"])
                sanitized_paper = (sb2 / ".greatwall_library" / "L3-001" / "paper.md").read_text(encoding="utf-8")
                sanitized_code = (sb2 / ".greatwall_library" / "L3-001" / "appendix" / "solver.py").read_text(encoding="utf-8")
                self.assertNotIn("fam_alpha", sanitized_paper)
                self.assertNotIn("node_author", sanitized_paper)
                # alpha.6 支柱 3：可执行代码文件 100% 二进制原样拷贝零篡改（仅叙述文档脱敏）
                self.assertEqual(sanitized_code, (cap_dir / "appendix" / "solver.py").read_text(encoding="utf-8"))

                # 3) 无沙箱 Stage 1 初筛员 -> 自动投射无损分页纯文本视图
                r_s1_p1 = tool_get_library_entry(
                    conn,
                    caller_role="library_verifier",
                    session_id="gw-ver-s1",
                    entry_id="L3-001",
                    review_id="rev_s1",
                    body_offset=0,
                    body_limit=1000,
                    workspace_root=ws,
                )
                self.assertEqual(r_s1_p1["data"]["view_mode"], "TEXT_PROJECTION")
                self.assertTrue(r_s1_p1["data"]["pagination"]["has_more"])
                nxt = r_s1_p1["data"]["pagination"]["next_offset"]
                r_s1_p2 = tool_get_library_entry(
                    conn,
                    caller_role="library_verifier",
                    session_id="gw-ver-s1",
                    entry_id="L3-001",
                    review_id="rev_s1",
                    body_offset=nxt,
                    body_limit=5000,
                    workspace_root=ws,
                )
                combined = r_s1_p1["data"]["entry"]["body_proof_or_code_md"] + r_s1_p2["data"]["entry"]["body_proof_or_code_md"]
                self.assertEqual(combined, (wt_author / "papers" / "p1" / "paper.md").read_text(encoding="utf-8"))

                # 4) 37% 伴随上下文不再投喂 recommended_entry_ids 或 catalog preview
                ctx_ref = tool_get_companion_context(
                    conn,
                    caller_role="lineage_companion",
                    session_id="gw-comp-node_exp",
                    branch_id="fam_alpha:root",
                    node_id="node_exp",
                    mode="REFLECT_37",
                )
                self.assertNotIn("central_library_l3_l2_catalog_preview", ctx_ref["data"])
                self.assertNotIn("available_category_keys", ctx_ref["data"])
                sampled_keys = ctx_ref["data"]["sampled_category_keys"]
                self.assertEqual(len(sampled_keys), 2)
                rec = tool_record_reflection_and_unlock_pull(
                    conn,
                    caller_role="lineage_companion",
                    session_id="gw-comp-node_exp",
                    node_id="node_exp",
                    turns=[{"question": "核心假设是什么？", "answer": "仅依赖凸性假设。"}],
                    verdict_3state="SUFFICIENT_EVIDENCE",
                    diagnosis_summary_md="假设清晰。",
                )
                self.assertNotIn("recommended_entry_ids", rec["data"])
                self.assertEqual(rec["data"]["selected_categories"], sampled_keys)
            finally:
                conn.close()

    def test_4_works_light_index_benchmark_gate_lock_and_wave_open_ideas(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws, conn = _setup_ws(Path(td))
            try:
                now = db.utc_now_iso()
                # 准备仪器与校准集
                ev_dir = Path(ws) / "evaluators"
                cal_dir = ev_dir / "_hidden_calibrations"
                cal_dir.mkdir(parents=True, exist_ok=True)
                inst_src = (
                    "def evaluate(artifact, spec, tier='official'):\n"
                    "    v = artifact.get('val')\n"
                    "    if v is None:\n"
                    "        return {'status': 'CANDIDATE_ERROR', 'verdict': None, 'score': None, 'tracks': {}, 'details': 'missing val'}\n"
                    "    ok = float(v) >= 1.0\n"
                    "    return {'status': 'OK', 'verdict': 'PASS' if ok else 'FAIL', 'score': float(v), 'tracks': {'v': float(v)}, 'details': 'ok'}\n"
                )
                (ev_dir / "inst_rt.py").write_text(inst_src, encoding="utf-8")
                (ev_dir / "inst_bg.py").write_text(inst_src, encoding="utf-8")
                cal_data = [
                    {"case_id": "pass", "artifact": {"val": 2.0}, "expected_status": "OK", "expected_verdict": "PASS"},
                    {"case_id": "fail", "artifact": {"val": 0.5}, "expected_status": "OK", "expected_verdict": "FAIL"},
                    {"case_id": "bad", "artifact": {}, "expected_status": "CANDIDATE_ERROR", "expected_verdict": None},
                ]
                (cal_dir / "cal.json").write_text(json.dumps(cal_data), encoding="utf-8")
                manual = "输入: `run(public_input)` 返回 `{'val': float}`。\n```python\ndef run(public_input):\n    return {'val': 1.0}\n```\n输出 tracks['v']。"

                tool_register_question_instrument(
                    conn,
                    workspace_root=ws,
                    caller_role="works_engineer",
                    session_id="gw-works-1",
                    question_id="Q1",
                    instrument_id="inst_rt",
                    instrument_role="VERDICT",
                    authority_level="RESEARCH_TOOL",
                    instrument_rel_path="evaluators/inst_rt.py",
                    calibration_suite_rel_path="evaluators/_hidden_calibrations/cal.json",
                    purpose_one_liner="研究辅助核验器",
                    usage_manual_md=manual,
                )
                tool_register_question_instrument(
                    conn,
                    workspace_root=ws,
                    caller_role="works_engineer",
                    session_id="gw-works-1",
                    question_id="Q1",
                    instrument_id="inst_bg",
                    instrument_role="VERDICT",
                    authority_level="BENCHMARK_GATE",
                    instrument_rel_path="evaluators/inst_bg.py",
                    calibration_suite_rel_path="evaluators/_hidden_calibrations/cal.json",
                    purpose_one_liner="官方必过基准尺",
                    usage_manual_md=manual,
                )

                # STAGE2_EVOLVE 下：普通 RESEARCH_TOOL 允许无故障工单升版；BENCHMARK_GATE 必须拦截！
                up_rt = tool_upgrade_instrument_with_calibration(
                    conn,
                    workspace_root=ws,
                    caller_role="works_engineer",
                    session_id="gw-works-2",
                    question_id="Q1",
                    instrument_id="inst_rt",
                    new_instrument_rel_path="evaluators/inst_rt.py",
                    calibration_suite_rel_path="evaluators/_hidden_calibrations/cal.json",
                    usage_manual_md=manual,
                )
                self.assertEqual(up_rt["data"]["new_version"], 2)

                with self.assertRaises(db.FailClosedError) as ctx_err:
                    tool_upgrade_instrument_with_calibration(
                        conn,
                        workspace_root=ws,
                        caller_role="works_engineer",
                        session_id="gw-works-2",
                        question_id="Q1",
                        instrument_id="inst_bg",
                        new_instrument_rel_path="evaluators/inst_bg.py",
                        calibration_suite_rel_path="evaluators/_hidden_calibrations/cal.json",
                        usage_manual_md=manual,
                    )
                self.assertIn("BENCHMARK_GATE", str(ctx_err.exception))

                # 工单轻索引防 Spill + ticket_id 单查无截断
                long_desc = "【详细故障背景】" + ("边界误差诊断细节。" * 400)
                conn.execute(
                    """
                    INSERT INTO works_engineering_queue(
                        ticket_id, question_id, ticket_type, instrument_id, payload_json,
                        status, created_at, updated_at
                    ) VALUES ('tkt_long_1', 'Q1', 'PAIN_POINT', 'inst_rt', ?, 'OPEN', ?, ?)
                    """,
                    (json.dumps({"description": long_desc, "report_count": 1}, ensure_ascii=False), now, now),
                )
                q_idx = tool_get_works_engineering_queue(
                    conn, caller_role="works_engineer", session_id="gw-works-3", question_id="Q1"
                )
                self.assertEqual(q_idx["data"]["view_mode"], "INDEX")
                t_summary = q_idx["data"]["engineering_tickets"][0]
                self.assertLessEqual(len(t_summary["description"]), 145)

                q_detail = tool_get_works_engineering_queue(
                    conn, caller_role="works_engineer", session_id="gw-works-3", question_id="Q1", ticket_id="tkt_long_1"
                )
                self.assertEqual(q_detail["data"]["view_mode"], "TICKET_DETAIL")
                self.assertEqual(q_detail["data"]["ticket"]["description"], long_desc)

                # 研讨会卡 2 呈现新增 NON_BLOCKING 开放构想
                conn.execute(
                    """
                    INSERT INTO open_lemma_gaps(
                        gap_id, question_id, created_by_source, formal_statement_md, gap_tier, status, created_at
                    ) VALUES ('gap_idea_1', 'Q1', 'companion', '能否通过谱对偶把下界进一步收紧到 O(1/n)？', 'NON_BLOCKING', 'OPEN', ?)
                    """,
                    (now,),
                )
                conn.commit()
                ledger = build_wave_hard_ledger(conn, "Q1")
                c2 = ledger["three_cards"]["card2_untested_seeds_and_external_priors"]
                self.assertEqual(len(c2["recent_open_ideas"]), 1)
                self.assertEqual(c2["recent_open_ideas"][0]["gap_id"], "gap_idea_1")
                comp = compact_hard_ledger(ledger)
                self.assertEqual(
                    comp["three_cards"]["card2_untested_seeds_and_external_priors"]["recent_open_ideas"][0]["gap_id"],
                    "gap_idea_1",
                )
            finally:
                conn.close()

    def test_10_init_parse0_forwarding_and_mark_yielded(self) -> None:
        """验证 control_plane/init_parse0 透传配额/分题判据及 mark_node_yielded 兼容字段。"""
        from core_python.mcp_server import control_plane_dispatch

        with tempfile.TemporaryDirectory() as td:
            res_init = control_plane_dispatch.dispatch_control_call(
                "control_plane/init_parse0",
                {
                    "workspace_root": td,
                    "goal_and_completion_md": "总目标",
                    "subquestions": ["Q1", "Q2"],
                    "question_goals_by_id": {"Q1": "Q1 专属判据", "Q2": "Q2 专属判据"},
                    "max_revise_per_family": 3,
                    "human_reserve_slots": 2,
                    "stage": "STAGE2_EVOLVE",
                },
            )
            self.assertTrue(res_init["ok"])
            snap = control_plane_dispatch.dispatch_control_call(
                "control_plane/schedule_snapshot", {"workspace_root": td}
            )
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["data"]["max_revise_per_family"], 3)
            self.assertEqual(snap["data"]["human_reserve_slots"], 2)
            self.assertEqual(snap["data"]["subproblem_states"]["Q1"]["question_goal_md"], "Q1 专属判据")
            self.assertEqual(snap["data"]["subproblem_states"]["Q2"]["question_goal_md"], "Q2 专属判据")

            p = db.resolve_storage_paths(td, create_dirs=False)
            conn = db.open_rw_connection(p["db_path"])
            try:
                conn.execute(
                    "INSERT INTO method_families(family_id, question_id, mechanism_signature, orthogonal_contrast, slot_quota, family_status, created_at) "
                    "VALUES ('f1', 'Q1', 'sig', 'orth', 1, 'ACTIVE', ?)",
                    (db.utc_now_iso(),),
                )
                conn.execute(
                    "INSERT INTO lineage_nodes(node_id, question_id, family_id, branch_id, generation, worktree_abs_path, node_status, control_state, created_at, updated_at) "
                    "VALUES ('n_yield', 'Q1', 'f1', 'f1:b1', 1, ?, 'EXPLORING', 'PAUSE_DRAINING', ?, ?)",
                    (td, db.utc_now_iso(), db.utc_now_iso()),
                )
                conn.commit()
            finally:
                conn.close()
            res_y = control_plane_dispatch.dispatch_control_call(
                "control_plane/mark_node_yielded",
                {"workspace_root": td, "node_id": "n_yield", "yield_reason": "GLOBAL_PAUSE_QUEUED_NODE"},
            )
            self.assertTrue(res_y["ok"])

    def test_11_blind_salvage_via_source_review_id_and_r_pull(self) -> None:
        """验证 Stage 2 极简三出口（REFUTED + salvage_target_md 零破盲挂 SALVAGE 退修单）及有沙箱 R### Pull 零崩溃。"""
        from core_python.mcp_server.tools_library_entry_pull import tool_get_library_entry
        from core_python.mcp_server.tools_verifier_stage2 import tool_submit_stage2_verify_verdict

        with tempfile.TemporaryDirectory() as td:
            ws, conn = _setup_ws(Path(td))
            try:
                now = db.utc_now_iso()
                wt = Path(ws) / "worktrees" / "node_secret_99"
                snap = Path(td) / "snap_secret_99"
                wt.mkdir(parents=True, exist_ok=True)
                snap.mkdir(parents=True, exist_ok=True)
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, family_id, branch_id, generation, worktree_abs_path,
                        retained_snapshot_abs_path, node_status, briefing_sealed_at, created_at, updated_at
                    ) VALUES ('node_secret_99', 'Q1', 'fam_alpha', 'fam_alpha:root', 1, ?, ?, 'SEALED', ?, ?, ?)
                    """,
                    (str(wt), str(snap), now, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO review_queue(
                        review_id, question_id, source_node_id, origin_research_node_id, source_type, proposer_session_id,
                        review_status, spec_revision, stage1_ledger_json, stage1_locked_at,
                        manuscript_title, artifact_rel_path, artifact_snapshot_abs_path,
                        manuscript_lineage_key, created_at, updated_at
                    ) VALUES ('rev_s2_blind', 'Q1', 'node_secret_99', 'node_secret_99', 'LEVEL1_MANUSCRIPT', 'gw-comp-node_secret_99',
                        'STAGE2_BLIND_VERIFY', 0, '{"triage_tier": "CORE_L3", "goal_coverage": "STEP_ONLY"}', ?, '错误主定理', 'tools/x.py', ?, 'rev_s2_blind', ?, ?)
                    """,
                    (now, str(snap), now, now),
                )
                conn.execute(
                    """
                    INSERT INTO external_literature_cards(
                        ref_id, question_id, title, abstract_md, exact_preconditions_md, formulas_or_operators_md,
                        read_depth, support_scope, source_citation, is_unverified_external, created_at
                    ) VALUES ('R001', 'Q1', '经典谱引理', '系统阐述加权路径图拉普拉斯算子在最大特征值不超过 1 约束下的边权和上界，以及三对角对称双随机半正定矩阵在奇偶阶上的精确最小迹公式与取等结构。', '对称三对角。', 'M = I - L',
                        'full_text', 'CONDITIONALLY_VERIFIED', 'arXiv:2201.00001', 1, ?)
                    """,
                    (now,),
                )
                conn.commit()

                # 1. Stage 2 极简三出口：REFUTED + salvage_target_md -> 先沉 L2，再自动挂 1 条 SALVAGE 退修单，回执零破盲
                salv = tool_submit_stage2_verify_verdict(
                    conn,
                    workspace_root=ws,
                    caller_role="library_verifier",
                    session_id="gw_ver_rev_s2_blind_111111",
                    review_id="rev_s2_blind",
                    question_id="Q1",
                    verify_verdict="REFUTED",
                    rigor_score=3,
                    exact_verified_scope_md="仅偶数阶 2x2 分块构造引理独立严密成立。",
                    exact_refuted_scope_md="主定理在奇数阶 n=5 上构造反例证伪。",
                    reviewer_comment_md="主结论被奇数阶反例直接推翻，但附录中的偶数阶 2x2 均匀块构造与最小迹下界引理完全独立成立。",
                    salvage_target_md="剥离并独立验证偶数阶 n=2k 的 k 个 2x2 均匀块双随机 PSD 构造及其精确迹 n/2 引理。",
                    ledger_items=[{"claim_id": "C1", "claim": "主定理对任意 n 成立", "verdict": "REFUTED", "evidence_location_and_quote": "n=5 反例失败"}],
                )
                self.assertTrue(salv["ok"])
                self.assertNotIn("node_secret_99", json.dumps(salv, ensure_ascii=False))
                salv_lead = conn.execute(
                    "SELECT lead_kind, revision_mode, target_review_id, anchor_node_id, priority FROM tree_frontier_leads WHERE target_review_id = 'rev_s2_blind'"
                ).fetchone()
                self.assertIsNotNone(salv_lead)
                self.assertEqual(salv_lead["lead_kind"], "REVISE_MANUSCRIPT")
                self.assertEqual(salv_lead["revision_mode"], "SALVAGE")
                self.assertEqual(salv_lead["anchor_node_id"], "node_secret_99")
                self.assertGreaterEqual(int(salv_lead["priority"]), 300)
                l2_cnt = int(conn.execute("SELECT COUNT(*) FROM internal_research_ledger WHERE ledger_type = 'L2_FAILURE_RECORD'").fetchone()[0])
                self.assertEqual(l2_cnt, 1)

                # 2. 有沙箱探索者 0% 拉取 R001 不崩且本地落盘可写
                r_pull = tool_get_library_entry(
                    conn,
                    workspace_root=ws,
                    caller_role="explorer",
                    session_id="gw-exp-node_secret_99",
                    entry_id="R001",
                    node_id="node_secret_99",
                )
                self.assertTrue(r_pull["ok"])
                r_md = wt / ".greatwall_library" / "R001" / "README.md"
                self.assertTrue(r_md.is_file())
                self.assertIn("arXiv:2201.00001", r_md.read_text(encoding="utf-8"))
                r_md.write_text(r_md.read_text(encoding="utf-8") + "\n# local note\n", encoding="utf-8")
            finally:
                conn.close()

    def test_12_stage_a_free_subdir_imports_and_spec_passthrough(self) -> None:
        """验证自由子目录（非 tools/）多文件模块在 Stage A 正常导入、缓存随变刷新，且无 spec['public_input'] 时自动透传 spec 给 def run()。"""
        from core_python.evaluators.isolated_runner import sha256_file
        from core_python.mcp_server.tools_explorer_eval import tool_run_isolated_eval

        with tempfile.TemporaryDirectory() as td:
            ws, conn = _setup_ws(Path(td))
            try:
                now = db.utc_now_iso()
                inst_dir = Path(ws) / "evaluators"
                inst_dir.mkdir(parents=True, exist_ok=True)
                inst_py = inst_dir / "env_plain.py"
                inst_py.write_text(
                    "def evaluate(artifact, spec=None, tier='official'):\n"
                    "    if not isinstance(artifact, dict) or 'val' not in artifact:\n"
                    "        return {'status': 'CANDIDATE_ERROR', 'verdict': None, 'tracks': {}, 'details': 'missing val'}\n"
                    "    return {'status': 'OK', 'verdict': None, 'tracks': {'val': float(artifact['val'])}, 'details': 'ok'}\n",
                    encoding="utf-8",
                )
                inst_cal = inst_dir / "cal_plain.json"
                inst_cal.write_text("[]", encoding="utf-8")
                conn.execute(
                    """
                    INSERT INTO instruments(
                        instrument_id, version, question_id, instrument_role, tool_kind, adapter_type, source_origin,
                        authority_level, instrument_rel_path, calibration_suite_rel_path, instrument_sha256,
                        artifact_schema, purpose_one_liner, usage_manual_md, default_spec_json, health_status, is_active, created_at, updated_at
                    ) VALUES ('env_plain', 1, 'Q1', 'ENV', 'ENV', 'python_eval', 'WORKS_BUILT',
                        'RESEARCH_TOOL', 'evaluators/env_plain.py', 'evaluators/cal_plain.json', ?,
                        'python_run', '通用环境评测', '要求 run(public_input) 返回 val', '{"mult": 3}', 'HEALTHY', 1, ?, ?)
                    """,
                    (sha256_file(inst_py), now, now),
                )

                wt = Path(ws) / "worktrees" / "node_free"
                (wt / "q3work").mkdir(parents=True, exist_ok=True)
                (wt / "q3work" / "helper.py").write_text("BASE = 10\n", encoding="utf-8")
                (wt / "q3work" / "driver.py").write_text(
                    "import helper\n"
                    "def run(public_input):\n"
                    "    return {'val': helper.BASE * int(public_input.get('mult', 1))}\n",
                    encoding="utf-8",
                )
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, family_id, branch_id, generation, worktree_abs_path,
                        node_status, created_at, updated_at
                    ) VALUES ('node_free', 'Q1', 'fam_alpha', 'fam_alpha:root', 1, ?, 'EXPLORING', ?, ?)
                    """,
                    (str(wt), now, now),
                )
                conn.commit()

                r1 = tool_run_isolated_eval(
                    conn,
                    workspace_root=ws,
                    caller_role="explorer",
                    session_id="gw-exp-node_free",
                    node_id="node_free",
                    question_id="Q1",
                    instrument_id="env_plain",
                    tier="official",
                    artifact_rel_path="q3work/driver.py",
                    linguistic_prediction="预期 10 * 3 = 30.0",
                )
                self.assertEqual(r1["data"]["obs_status"], "VALID_UNDECIDED")
                self.assertEqual(r1["data"]["tracks"]["val"], 30.0)

                # 修改非 tools/ 的依赖模块 q3work/helper.py，缓存指纹必须自动失效重跑得新值 60.0
                (wt / "q3work" / "helper.py").write_text("BASE = 20\n", encoding="utf-8")
                r2 = tool_run_isolated_eval(
                    conn,
                    workspace_root=ws,
                    caller_role="explorer",
                    session_id="gw-exp-node_free",
                    node_id="node_free",
                    question_id="Q1",
                    instrument_id="env_plain",
                    tier="official",
                    artifact_rel_path="q3work/driver.py",
                    linguistic_prediction="依赖模块已改为 20，预期 20 * 3 = 60.0",
                )
                self.assertEqual(r2["data"]["obs_status"], "VALID_UNDECIDED")
                self.assertEqual(r2["data"]["tracks"]["val"], 60.0)
                self.assertNotEqual(r1["data"]["obs_id"], r2["data"]["obs_id"])
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
