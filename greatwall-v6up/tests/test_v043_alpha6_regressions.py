"""GreatWall v0.4.3-alpha.6 六大支柱全链路离线回归测试套件。"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core_python.mcp_server import db_schema as db
from core_python.mcp_server.db_schema import FailClosedError, init_database_schema, open_rw_connection


def _init_basic_ws(tmp: Path, *, max_workers: int = 6, seed_families: list[dict] | None = None):
    from core_python.mcp_server.control_plane import init_parse0_contract

    ws = tmp / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    db_path = db.resolve_storage_paths(str(ws), create_dirs=True)["db_path"]
    conn = open_rw_connection(db_path, init_schema=True)
    init_parse0_contract(
        conn,
        goal_and_completion_md="# Q1 核心科学目标\n求证并实测核心边界。",
        subquestions=["Q1"],
        max_concurrent_workers=max_workers,
        seed_families=seed_families
        or [
            {
                "family_id": "fam_alpha",
                "question_id": "Q1",
                "mechanism_signature": "解析构造",
                "orthogonal_contrast": "对比纯启发式",
                "slot_quota": 1,
                "seed_prompt": "验证主构造",
            }
        ],
    )
    return str(ws), conn


class TestV043Alpha6Regressions(unittest.TestCase):
    def test_1_zero_rebuild_8col_hot_migration_and_two_legacy_bugs(self) -> None:
        """支柱 0：旧库 4 表 +8 列零表重建热迁移、历史退修叶回溯 origin_research_node_id 及 2 处历史暗病修复。"""
        with tempfile.TemporaryDirectory(prefix="gw_a6_mig_") as td:
            db_path = Path(td) / "legacy.db"
            c = sqlite3.connect(str(db_path))
            c.row_factory = sqlite3.Row
            try:
                # 构造模拟老库数据：先写入空 origin/revision_mode 再幂等执行迁移回填
                init_database_schema(c)
                now = db.utc_now_iso()
                c.execute(
                    "INSERT INTO method_families(family_id, question_id, mechanism_signature, orthogonal_contrast, slot_quota, created_at) "
                    "VALUES ('fam_m', 'Q1', 'sig', 'ort', 2, ?)",
                    (now,),
                )
                c.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, family_id, branch_id, parent_node_id, generation, worktree_abs_path,
                        node_status, is_revise_leaf, origin_research_node_id, revision_round, revision_mode,
                        created_at, updated_at
                    ) VALUES
                        ('node_q1_aaaa1111', 'Q1', 'fam_m', 'fam_m:b1', NULL, 1, ?, 'SEALED', 0, '', 0, '', ?, ?),
                        ('node_q1_bbbb2222', 'Q1', 'fam_m', 'fam_m:b1', 'node_q1_aaaa1111', 2, ?, 'SEALED', 1, '', 0, '', ?, ?)
                    """,
                    (td, now, now, td, now, now),
                )
                c.execute(
                    """
                    INSERT INTO review_queue(
                        review_id, question_id, source_node_id, origin_research_node_id, source_type,
                        proposer_session_id, review_status, spec_revision, created_at, updated_at
                    ) VALUES ('rev_old', 'Q1', 'node_q1_bbbb2222', '', 'LEVEL1_MANUSCRIPT',
                              'gw-comp-node_q1_bbbb2222', 'CLOSED_ACCEPTED', 0, ?, ?)
                    """,
                    (now, now),
                )
                c.execute("UPDATE project_closure_state SET status = 'DELIVERY_EXPORTED' WHERE id = 1")
                c.commit()

                # 再次幂等执行全量迁移
                init_database_schema(c)

                # 核对 8 列存在
                cols_p0 = {r[1] for r in c.execute("PRAGMA table_info(parse0_contract)").fetchall()}
                cols_ln = {r[1] for r in c.execute("PRAGMA table_info(lineage_nodes)").fetchall()}
                cols_rq = {r[1] for r in c.execute("PRAGMA table_info(review_queue)").fetchall()}
                cols_fl = {r[1] for r in c.execute("PRAGMA table_info(tree_frontier_leads)").fetchall()}
                self.assertIn("max_concurrent_workers", cols_p0)
                self.assertTrue({"origin_research_node_id", "revision_round", "revision_mode"}.issubset(cols_ln))
                self.assertTrue({"origin_research_node_id", "salvaged_from_review_id", "salvage_target_md"}.issubset(cols_rq))
                self.assertIn("revision_mode", cols_fl)

                # 核对回填精确性：正线 origin=自身，退修叶回溯至最近非退修祖先 + revision_round=1 + revision_mode='FIX'
                main_row = c.execute("SELECT origin_research_node_id, revision_round, revision_mode FROM lineage_nodes WHERE node_id='node_q1_aaaa1111'").fetchone()
                rev_row = c.execute("SELECT origin_research_node_id, revision_round, revision_mode FROM lineage_nodes WHERE node_id='node_q1_bbbb2222'").fetchone()
                rq_row = c.execute("SELECT origin_research_node_id FROM review_queue WHERE review_id='rev_old'").fetchone()
                self.assertEqual(main_row["origin_research_node_id"], "node_q1_aaaa1111")
                self.assertEqual(rev_row["origin_research_node_id"], "node_q1_aaaa1111")
                self.assertEqual(int(rev_row["revision_round"]), 1)
                self.assertEqual(rev_row["revision_mode"], "FIX")
                self.assertEqual(rq_row["origin_research_node_id"], "node_q1_aaaa1111")
            finally:
                c.close()

    def test_2_revise_track_separation_three_exits_and_salvage_flow(self) -> None:
        """支柱 1+2：退修叶与主树分离、TREE_VERIFIED 退修不丢弃、REFUTED+salvage_target_md 挂 SALVAGE、优先级 500>400>300、多稿回执追加、禁引用退修叶。"""
        from core_python.mcp_server.control_plane.lineage_repo_view import execute_pull_lineage, render_family_tree_markdown
        from core_python.mcp_server.control_plane.tree_frontier import add_frontier_lead, ensure_parse0_seed_trees, reconcile_tree_frontier_spawns
        from core_python.mcp_server.tools_verifier_stage2 import tool_submit_stage2_verify_verdict

        with tempfile.TemporaryDirectory(prefix="gw_a6_rev_") as td:
            ws, conn = _init_basic_ws(Path(td))
            try:
                ensure_parse0_seed_trees(conn, workspace_root=ws)
                n1 = conn.execute("SELECT * FROM lineage_nodes LIMIT 1").fetchone()
                nid1 = str(n1["node_id"])
                snap1 = Path(td) / "snap_n1"
                (snap1 / "papers" / "p_main").mkdir(parents=True, exist_ok=True)
                (snap1 / "papers" / "p_main" / "paper.md").write_text("# 论文正文\n主证明完整段落。", encoding="utf-8")
                now = db.utc_now_iso()
                conn.execute(
                    "UPDATE lineage_nodes SET node_status = 'SEALED', retained_snapshot_abs_path = ?, briefing_sealed_at = ? WHERE node_id = ?",
                    (str(snap1), now, nid1),
                )
                # 插入 3 份审稿单：CORE_L3 FIX / TREE_VERIFIED FIX / REFUTED SALVAGE
                for rid, tier in (("rev_core", "CORE_L3"), ("rev_tree", "TREE_VERIFIED"), ("rev_salv", "CORE_L3")):
                    conn.execute(
                        """
                        INSERT INTO review_queue(
                            review_id, question_id, source_node_id, origin_research_node_id, source_type,
                            proposer_session_id, review_status, candidate_tier, spec_revision, stage1_ledger_json, stage1_locked_at,
                            manuscript_title, manuscript_dir_rel_path, artifact_snapshot_abs_path,
                            manuscript_lineage_key, created_at, updated_at
                        ) VALUES (?, 'Q1', ?, ?, 'LEVEL1_MANUSCRIPT', 'gw-comp-x', 'STAGE2_BLIND_VERIFY', ?, 0, ?, ?, ?, 'papers/p_main', ?, ?, ?, ?)
                        """,
                        (
                            rid,
                            nid1,
                            nid1,
                            tier,
                            json.dumps({"triage_tier": tier, "goal_coverage": "STEP_ONLY"}),
                            now,
                            f"标题-{rid}",
                            str(snap1),
                            rid,
                            now,
                            now,
                        ),
                    )
                conn.commit()

                # 1) CORE_L3 + NEEDS_CRITICAL_FIX -> 挂 FIX 退修（priority >= 500）
                r_core = tool_submit_stage2_verify_verdict(
                    conn, workspace_root=ws, caller_role="library_verifier", session_id="gw_ver_rev_core_111111",
                    review_id="rev_core", question_id="Q1", verify_verdict="NEEDS_CRITICAL_FIX", rigor_score=5,
                    exact_verified_scope_md="边界待补", reviewer_comment_md="请补齐 C1 反例排查",
                    revision_requests=[{"issue": "补齐 C1 边界证明", "acceptance_criteria": "覆盖 n=2 情形"}],
                    ledger_items=[{"claim": "C1 主上界", "verdict": "NEEDS_FIX", "evidence_location_and_quote": "paper.md: 缺少 n=2 验证"}],
                )
                self.assertTrue(r_core["ok"])

                # 2) TREE_VERIFIED + NEEDS_CRITICAL_FIX -> 不再转 CLOSED_LOW_VALUE，而是挂 1 轮 FIX 退修（priority 400..499）
                r_tree = tool_submit_stage2_verify_verdict(
                    conn, workspace_root=ws, caller_role="library_verifier", session_id="gw_ver_rev_tree_222222",
                    review_id="rev_tree", question_id="Q1", verify_verdict="NEEDS_CRITICAL_FIX", rigor_score=5,
                    exact_verified_scope_md="树级边界待补", reviewer_comment_md="补齐树级对照",
                    revision_requests=[{"issue": "补齐同范式对照", "acceptance_criteria": "加 1 组对照"}],
                    ledger_items=[{"claim": "C1 局部加速", "verdict": "NEEDS_FIX", "evidence_location_and_quote": "paper.md: 缺对照"}],
                )
                self.assertTrue(r_tree["ok"])
                tree_rq = conn.execute("SELECT review_status FROM review_queue WHERE review_id='rev_tree'").fetchone()
                self.assertEqual(tree_rq["review_status"], "CLOSED_REVISE")

                # 3) REFUTED + salvage_target_md -> 先沉 L2 再挂 1 轮 SALVAGE 退修（priority 300..399）
                r_salv = tool_submit_stage2_verify_verdict(
                    conn, workspace_root=ws, caller_role="library_verifier", session_id="gw_ver_rev_salv_333333",
                    review_id="rev_salv", question_id="Q1", verify_verdict="REFUTED", rigor_score=3,
                    exact_verified_scope_md="偶数阶引理成立", exact_refuted_scope_md="主定理在 n=5 存在直接反例证伪",
                    reviewer_comment_md="局部引理可抢救",
                    salvage_target_md="抽离并证明偶数阶分块引理",
                    ledger_items=[{"claim": "主定理", "verdict": "REFUTED", "evidence_location_and_quote": "paper.md: 反例"}],
                )
                self.assertTrue(r_salv["ok"])

                # 验证三档优先级严格 500 > 400 > 300
                leads = {
                    r["target_review_id"]: (int(r["priority"]), str(r["revision_mode"]))
                    for r in conn.execute("SELECT target_review_id, priority, revision_mode FROM tree_frontier_leads WHERE lead_kind='REVISE_MANUSCRIPT'").fetchall()
                }
                self.assertGreaterEqual(leads["rev_core"][0], 500)
                self.assertEqual(leads["rev_core"][1], "FIX")
                self.assertTrue(400 <= leads["rev_tree"][0] < 500)
                self.assertEqual(leads["rev_tree"][1], "FIX")
                self.assertTrue(300 <= leads["rev_salv"][0] < 400)
                self.assertEqual(leads["rev_salv"][1], "SALVAGE")

                # 验证派发出的退修叶继承原正线 generation（绝不递增）、写 origin_research_node_id、且主树图完全隐藏退修叶
                reconcile_tree_frontier_spawns(conn, workspace_root=ws)
                rev_leaf = conn.execute("SELECT * FROM lineage_nodes WHERE is_revise_leaf = 1 LIMIT 1").fetchone()
                self.assertIsNotNone(rev_leaf)
                self.assertEqual(int(rev_leaf["generation"]), int(n1["generation"]))
                self.assertEqual(rev_leaf["origin_research_node_id"], nid1)
                self.assertEqual(int(rev_leaf["revision_round"]), 1)
                self.assertIn("[C1]", (Path(rev_leaf["worktree_abs_path"]) / "REVISION_TASK.md").read_text(encoding="utf-8"))

                # 硬拦非退修工单引用退修叶作为锚点或供体
                with self.assertRaises(FailClosedError):
                    add_frontier_lead(
                        conn,
                        family_id="fam_alpha",
                        question_id="Q1",
                        lead_kind="EXTEND",
                        anchor_node_id=str(rev_leaf["node_id"]),
                        goal_md="试图把退修叶当新主线父节点",
                    )

                # 主演化树图隐藏退修叶，单列「稿件退修轨」
                tree_md = render_family_tree_markdown(conn, family_id="fam_alpha")["tree_markdown"]
                self.assertNotIn(str(rev_leaf["node_id"]), tree_md.split("## 稿件退修轨")[0])
                self.assertIn("## 稿件退修轨", tree_md)

                # 多篇稿件回执追加聚合（验证 readme 视图能看到 verified_reviews）
                rm = execute_pull_lineage(
                    conn,
                    workspace_root=ws,
                    caller_role="lineage_companion",
                    node_id=nid1,
                    mode="readme",
                    target_node_id=nid1,
                )
                self.assertIn("verified_reviews", rm["repository"])
            finally:
                conn.close()

    def test_3_blind_zero_code_mutation_and_sha256_integrity(self) -> None:
        """支柱 3：双盲沙箱 100% 零代码篡改（含 session_exit 与 .sha256），仅 .md/.txt 与 observations.json 精准脱敏。"""
        from core_python.mcp_server.control_plane.blind_sandbox import stage_blind_review_sandbox

        with tempfile.TemporaryDirectory(prefix="gw_a6_blind_") as td:
            ws, conn = _init_basic_ws(Path(td))
            try:
                now = db.utc_now_iso()
                snap = Path(td) / "snap_code"
                pdir = snap / "papers" / "p_sha"
                (pdir / "appendix").mkdir(parents=True, exist_ok=True)
                (pdir / "verification" / "runs_tmp").mkdir(parents=True, exist_ok=True)
                py_src = (
                    "# node_q1_deadbeef fam_alpha\n"
                    "def run(session_exit=False, author_id=1):\n"
                    "    return 0 if session_exit else author_id\n"
                )
                py_path = pdir / "appendix" / "core_algo.py"
                py_path.write_text(py_src, encoding="utf-8")
                py_sha = hashlib.sha256(py_path.read_bytes()).hexdigest()
                (pdir / "appendix" / "core_algo.py.sha256").write_text(f"{py_sha}  core_algo.py\n", encoding="utf-8")
                (pdir / "paper.md").write_text("# 证明\n来源 node_q1_deadbeef 属于 fam_alpha，代码变量 session_exit。\n", encoding="utf-8")
                (pdir / "verification" / "runs_tmp" / "huge.jsonl").write_text('{"x":1}\n' * 200, encoding="utf-8")
                (snap / "README.md").write_text("秘密微仓库母稿 README fam_alpha 内部笔记", encoding="utf-8")

                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, family_id, branch_id, generation, worktree_abs_path,
                        retained_snapshot_abs_path, node_status, briefing_sealed_at, created_at, updated_at
                    ) VALUES ('node_q1_deadbeef', 'Q1', 'fam_alpha', 'fam_alpha:b1', 1, ?, ?, 'SEALED', ?, ?, ?)
                    """,
                    (str(snap), str(snap), now, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO review_queue(
                        review_id, question_id, source_node_id, origin_research_node_id, source_type,
                        proposer_session_id, review_status, spec_revision, stage1_ledger_json, stage1_locked_at,
                        manuscript_title, column_a_snapshot_md, manuscript_dir_rel_path, artifact_snapshot_abs_path,
                        manuscript_lineage_key, created_at, updated_at
                    ) VALUES ('rev_sha', 'Q1', 'node_q1_deadbeef', 'node_q1_deadbeef', 'LEVEL1_MANUSCRIPT',
                              'gw-comp-node_q1_deadbeef', 'STAGE2_BLIND_VERIFY', 0, '{}', ?, '测试零篡改',
                              ?, 'papers/p_sha', ?, 'rev_sha', ?, ?)
                    """,
                    (now, (pdir / "paper.md").read_text(encoding="utf-8"), str(snap), now, now),
                )
                conn.commit()

                staged = stage_blind_review_sandbox(conn, workspace_root=ws, review_id="rev_sha")
                sb = Path(staged["sandbox_abs_path"])
                staged_py = sb / "submission" / "appendix" / "core_algo.py"
                staged_sha = sb / "submission" / "appendix" / "core_algo.py.sha256"
                staged_md = sb / "submission" / "paper.md"

                # 1) .py 与 .sha256 100% 字节完全一致，session_exit 绝不被误杀！
                self.assertEqual(hashlib.sha256(staged_py.read_bytes()).hexdigest(), py_sha)
                self.assertIn("session_exit", staged_py.read_text(encoding="utf-8"))
                self.assertEqual(staged_sha.read_text(encoding="utf-8"), f"{py_sha}  core_algo.py\n")

                # 2) paper.md 精准脱敏系统 ID 但保留 session_exit
                md_txt = staged_md.read_text(encoding="utf-8")
                self.assertNotIn("node_q1_deadbeef", md_txt)
                self.assertNotIn("fam_alpha", md_txt)
                self.assertIn("session_exit", md_txt)

                # 3) 微仓库 README.md 不应泄露进沙箱提交根
                self.assertFalse((sb / "submission" / "README.md").exists())
            finally:
                conn.close()

    def test_4_route_b_local_git_parent_delta_diff_and_fallback(self) -> None:
        """支柱 5：路线 B 本地轻 Git（无 remote、干净 base、父子 [NEW/MODIFIED/UNCHANGED]、跨父代目录 Diff 与 .git 损坏降级 difflib）。"""
        from core_python.mcp_server.control_plane.local_git_ops import (
            build_directory_code_diff_md,
            get_local_git_status_summary,
            init_local_worktree_git,
        )
        from core_python.mcp_server.control_plane.worktree_inventory import summarize_worktree_inventory

        with tempfile.TemporaryDirectory(prefix="gw_a6_git_") as td:
            root = Path(td)
            parent_snap = root / "parent_snap"
            wt = root / "wt"
            (parent_snap / "src").mkdir(parents=True)
            (wt / "src").mkdir(parents=True)
            (parent_snap / "src" / "keep.py").write_text("X = 1\n", encoding="utf-8")
            (parent_snap / "src" / "algo.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")

            (wt / "src" / "keep.py").write_text("X = 1\n", encoding="utf-8")
            (wt / "src" / "algo.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")
            res = init_local_worktree_git(wt)
            self.assertTrue(res["enabled"])
            self.assertEqual(get_local_git_status_summary(wt), [])

            # 探索者修改旧文件并新建模块
            (wt / "src" / "algo.py").write_text("def f(x):\n    return x * 2\n", encoding="utf-8")
            (wt / "src" / "new_mod.py").write_text("Y = 42\n", encoding="utf-8")
            self.assertTrue(len(get_local_git_status_summary(wt)) >= 2)

            inv = summarize_worktree_inventory(str(wt), parent_snapshot_abs_path=str(parent_snap))
            src_dir = next(d for d in inv["authored_subdirs"] if d["dir"] == "src")
            by_path = {it["rel_path"]: it.get("delta") for it in src_dir["files"]}
            self.assertEqual(by_path.get("src/keep.py"), "UNCHANGED")
            self.assertEqual(by_path.get("src/algo.py"), "MODIFIED")
            self.assertEqual(by_path.get("src/new_mod.py"), "NEW")
            self.assertTrue(len(inv.get("git_status_short") or []) >= 2)

            diff1 = build_directory_code_diff_md(wt, previous_snapshot_abs_path=str(parent_snap))
            self.assertIn("-    return x + 1", diff1)
            self.assertIn("+    return x * 2", diff1)
            self.assertIn("src/new_mod.py", diff1)

            # 即使 .git 被破坏删除，纯 Python difflib 仍无缝产出完整目录级 Diff
            shutil.rmtree(wt / ".git")
            diff2 = build_directory_code_diff_md(wt, previous_snapshot_abs_path=str(parent_snap))
            self.assertIn("+    return x * 2", diff2)

    def test_5_conference_live_refresh_auto_ref_id_and_win32_job_guard(self) -> None:
        """支柱 6：研讨会会中动态刷新快照 + 外藏省略 ref_id 自动顺排 R### + open_lemma_gaps Top-15 截断 + Win32 Job 冒烟。"""
        from core_python.evaluators.win32_job_guard import win32_job_guard
        from core_python.mcp_server.control_plane.library_survey_view import build_chronicler_compact_snapshot
        from core_python.mcp_server.control_plane.tree_frontier import ensure_parse0_seed_trees
        from core_python.mcp_server.control_plane_service import check_and_open_wave_conference
        from core_python.mcp_server.control_plane.wave_ledger import refresh_conference_live_snapshot
        from core_python.mcp_server.tools_library_roles import tool_publish_external_literature_card

        with tempfile.TemporaryDirectory(prefix="gw_a6_misc_") as td:
            ws, conn = _init_basic_ws(Path(td))
            try:
                # 1) 外藏省略 ref_id 自动顺排 R001 / R002
                r1 = tool_publish_external_literature_card(
                    conn,
                    caller_role="external_surveyor",
                    session_id="gw_surv_1",
                    outcome="CARD_PUBLISHED",
                    question_id="Q1",
                    title="外藏经典文献一",
                    abstract_md="这是一篇关于对称半正定矩阵迹下界与图拉普拉斯谱隙关系的经典论文摘要，系统阐述了精确取等条件、奇偶分块构造以及任意规模下的严格推导分析。",
                    exact_preconditions_md="有限对称矩阵",
                    formulas_or_operators_md="tr(M) >= n/2",
                    read_depth="full_text",
                    support_scope="DIRECT_PROOF_OR_EXACT_MEASUREMENT",
                    source_citation="Classic (2020)",
                )
                r2 = tool_publish_external_literature_card(
                    conn,
                    caller_role="external_surveyor",
                    session_id="gw_surv_1",
                    outcome="CARD_PUBLISHED",
                    question_id="Q1",
                    title="外藏经典文献二",
                    abstract_md="这是第二篇关于紧致覆盖圆上界与 Helly 组合归约定理的经典文献摘要，包含任意维欧氏空间内的最优半径公式与正则单纯形极值证明。",
                    exact_preconditions_md="欧氏空间有限点集",
                    formulas_or_operators_md="R <= d * sqrt(k/(2k+2))",
                    read_depth="full_text",
                    support_scope="DIRECT_PROOF_OR_EXACT_MEASUREMENT",
                    source_citation="Classic (2021)",
                )
                self.assertEqual(r1["data"]["ref_id"], "R001")
                self.assertEqual(r2["data"]["ref_id"], "R002")

                # 2) open_lemma_gaps: 全部 LOAD_BEARING + 最近 Top-15 NON_BLOCKING
                now = db.utc_now_iso()
                ensure_parse0_seed_trees(conn, workspace_root=ws)
                n1 = conn.execute("SELECT node_id FROM lineage_nodes LIMIT 1").fetchone()["node_id"]
                for i in range(20):
                    conn.execute(
                        "INSERT INTO open_lemma_gaps(gap_id, question_id, blocked_node_id, blocked_family_id, formal_statement_md, status, gap_tier, created_at) "
                        "VALUES (?, 'Q1', ?, 'fam_alpha', ?, 'OPEN', 'NON_BLOCKING', ?)",
                        (f"GAP_NB_{i:02d}", n1, f"非阻塞悬赏 {i}", now),
                    )
                conn.execute(
                    "INSERT INTO open_lemma_gaps(gap_id, question_id, blocked_node_id, blocked_family_id, formal_statement_md, status, gap_tier, created_at) "
                    "VALUES ('GAP_LB_01', 'Q1', ?, 'fam_alpha', '承重硬引理', 'OPEN', 'LOAD_BEARING', ?)",
                    (n1, now),
                )
                conn.commit()
                snap = build_chronicler_compact_snapshot(conn, question_id="Q1")
                gaps = snap["open_lemma_gaps"]
                self.assertEqual(len(gaps), 16)
                self.assertEqual(gaps[0]["gap_id"], "GAP_LB_01")

                # 3) 研讨会会中动态刷新快照：开会后新增 1 篇 CORE L3，刷新后立即体现
                conn.execute("UPDATE lineage_nodes SET node_status='SEALED', briefing_sealed_at=? WHERE node_id=?", (now, n1))
                conn.commit()
                conf = check_and_open_wave_conference(conn, question_id="Q1", force=True)
                cid = conf["conference_id"]
                conn.execute(
                    """
                    INSERT INTO review_queue(
                        review_id, question_id, source_node_id, origin_research_node_id, source_type,
                        proposer_session_id, review_status, candidate_tier, spec_revision,
                        stage1_locked_at, final_locked_at, final_verdict, rigor_score, created_at, updated_at
                    ) VALUES ('rev_live_1', 'Q1', ?, ?, 'LEVEL1_MANUSCRIPT', 'gw-comp-x', 'CLOSED_ACCEPTED',
                              'CORE_L3', 0, ?, ?, 'ACCEPT', 9, ?, ?)
                    """,
                    (n1, n1, now, now, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO internal_research_ledger(
                        entry_id, question_id, ledger_type, entry_tier, l3_entry_kind, goal_coverage,
                        verified_spec_revision, author_family_id, author_node_id, title, abstract_md,
                        exact_verified_scope_md, body_proof_or_code_md, verified_review_id, is_active, created_at
                    ) VALUES ('L3-LIVE-1', 'Q1', 'L3_VERIFIED', 'CORE', 'POS_THEOREM', 'PARTIAL_OR_LEMMA',
                              0, 'fam_alpha', ?, '会中新过审核心定理', '摘要', '边界', '正文', 'rev_live_1', 1, ?)
                    """,
                    (n1, now),
                )
                conn.commit()
                ref = refresh_conference_live_snapshot(conn, conference_id=cid)
                self.assertEqual(ref["live_summary"]["core_l3_count"], 1)
                self.assertIn("L3-LIVE-1", ref["live_summary"]["core_l3_ids"])

                # 4) Win32 Job Object 护栏冒烟（pid=0 安全降级为 False 且绝不抛异常）
                with win32_job_guard(0) as attached:
                    self.assertFalse(attached)
            finally:
                conn.close()

    def test_06_seam_win32_timeout_yaml_policy_snapshot_and_diff(self) -> None:
        """跨层真接缝回归：真实子进程超时透传、11 维 YAML 全文解析、Parse0 配额单源生效、活跃节点退修字段透传、跨父代新增源码 Diff。"""
        import subprocess
        import sys
        from core_python.evaluators.win32_job_guard import win32_job_guard
        from core_python.mcp_server.control_plane.local_git_ops import build_directory_code_diff_md
        from core_python.mcp_server.control_plane.operator_policy import load_effective_question_policy
        from core_python.mcp_server.control_plane.snapshot_queries import fetch_snapshot_queues_and_tables
        from core_python.mcp_server.mcp_core_helpers import load_meta_reflection_categories

        # 1) 真实子进程绑定 win32_job_guard 后抛出 TimeoutExpired 必须原样透传（严禁炸成 RuntimeError）
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
        try:
            with self.assertRaises(subprocess.TimeoutExpired):
                with win32_job_guard(proc.pid):
                    proc.communicate(timeout=0.15)
        finally:
            try:
                proc.kill()
                proc.wait(timeout=3)
            except Exception:
                pass

        # 2) 11 维 meta_reflection_categories.yaml 全文完整解析（绝不允许被劈成 "|" 残片）
        load_meta_reflection_categories.cache_clear()
        cats = load_meta_reflection_categories()
        self.assertEqual(len(cats), 11)
        for key, body in cats.items():
            self.assertFalse(body.startswith("|"), f"{key} 块标量解析失败: {body[:40]!r}")
            self.assertGreater(len(body), 400, f"{key} 解析内容过短 ({len(body)} chars)")

        # 3) Parse 0 自定义 max_revise_per_family=2 / human_reserve_slots=2 不被 DEFAULT_POLICY 覆盖 + snapshot 透传退修字段
        with tempfile.TemporaryDirectory() as tmp:
            from core_python.mcp_server.control_plane.tree_frontier import ensure_parse0_seed_trees

            ws_str, conn = _init_basic_ws(Path(tmp))
            ws = Path(ws_str)
            try:
                ensure_parse0_seed_trees(conn, workspace_root=ws_str)
                conn.execute(
                    "UPDATE parse0_contract SET max_revise_per_family = 2, human_reserve_slots = 2 WHERE contract_id = 'active'"
                )
                pol = load_effective_question_policy(conn, "Q1")
                self.assertEqual(pol["max_revise_per_family"], 2)
                self.assertEqual(pol["human_reserve_slots"], 2)

                now = db.utc_now_iso()
                wt_rev = ws / "worktrees" / "node_salv_1"
                wt_rev.mkdir(parents=True)
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, branch_id, family_id, generation, branch_kind,
                        node_status, control_state, worktree_abs_path, is_revise_leaf, is_human_reserve,
                        origin_research_node_id, revision_round, revision_mode, created_at, updated_at
                    ) VALUES ('node_orig_1', 'Q1', 'fam_alpha:root', 'fam_alpha', 1, 'PURE',
                              'SEALED', 'AUTO_RUNNING', ?, 0, 0, 'node_orig_1', 0, '', ?, ?)
                    """,
                    (str(wt_rev), now, now),
                )
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, branch_id, family_id, generation, branch_kind,
                        node_status, control_state, worktree_abs_path, is_revise_leaf, is_human_reserve,
                        origin_research_node_id, revision_round, revision_mode, created_at, updated_at
                    ) VALUES ('node_salv_1', 'Q1', 'fam_alpha:rev_1', 'fam_alpha', 1, 'PURE',
                              'ACTIVE_REVISING', 'AUTO_RUNNING', ?, 1, 0, 'node_orig_1', 1, 'SALVAGE', ?, ?)
                    """,
                    (str(wt_rev), now, now),
                )
                conn.execute(
                    """
                    INSERT INTO review_queue(
                        review_id, question_id, source_node_id, origin_research_node_id, source_type,
                        proposer_session_id, review_status, spec_revision, created_at, updated_at
                    ) VALUES ('rev_dead_99', 'Q1', 'node_orig_1', 'node_orig_1', 'LEVEL1_MANUSCRIPT',
                              'gw-comp-orig', 'CLOSED_REFUTED', 0, ?, ?)
                    """,
                    (now, now),
                )
                conn.execute(
                    """
                    INSERT INTO tree_frontier_leads(
                        lead_id, question_id, family_id, anchor_node_id, lead_kind, revision_mode,
                        target_review_id, goal_md, priority, status, claimed_by_node_id, created_at, updated_at
                    ) VALUES ('lead_salv_1', 'Q1', 'fam_alpha', 'node_orig_1', 'REVISE_MANUSCRIPT', 'SALVAGE',
                              'rev_dead_99', '打捞局部引理', 300, 'CLAIMED', 'node_salv_1', ?, ?)
                    """,
                    (now, now),
                )
                conn.commit()
                snap = fetch_snapshot_queues_and_tables(conn)
                salv = next((n for n in snap["active_nodes"] if n["node_id"] == "node_salv_1"), None)
                self.assertIsNotNone(salv)
                self.assertEqual(salv["is_revise_leaf"], 1)
                self.assertEqual(salv["revision_mode"], "SALVAGE")
                self.assertEqual(salv["target_review_id"], "rev_dead_99")
                self.assertEqual(salv["origin_research_node_id"], "node_orig_1")

                # 4) 跨父代 Diff：父快照非空时，子代新建独立模块必须展示源码，且排除 shared_probes
                parent_snap = ws / "parent_snap"
                (parent_snap / "src").mkdir(parents=True)
                (parent_snap / "src" / "old.py").write_text("x = 1\n", encoding="utf-8")
                child_wt = ws / "child_wt"
                (child_wt / "src").mkdir(parents=True)
                (child_wt / "src" / "old.py").write_text("x = 1\n", encoding="utf-8")
                (child_wt / "src" / "new_lemma.py").write_text("def proof_helper():\n    return 42\n", encoding="utf-8")
                (child_wt / "tools" / "shared_probes").mkdir(parents=True)
                (child_wt / "tools" / "shared_probes" / "sys_probe.py").write_text("SYS = True\n", encoding="utf-8")
                diff_md = build_directory_code_diff_md(child_wt, previous_snapshot_abs_path=str(parent_snap))
                self.assertIn("new_lemma.py", diff_md)
                self.assertIn("def proof_helper", diff_md)
                self.assertNotIn("sys_probe.py", diff_md)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
