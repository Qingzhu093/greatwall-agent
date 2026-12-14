"""GreatWall Agent v0.4.3-alpha.4 精准防回归单元测试套件（Python 内核层）。"""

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

from core_python.mcp_server.control_plane import lifecycle_ops
from core_python.mcp_server.control_plane.library_survey_view import build_chronicler_compact_snapshot
from core_python.mcp_server.control_plane.wave_ledger import build_wave_hard_ledger
from core_python.mcp_server.control_plane.workspace_sync import (
    list_snapshot_repo_files,
    summarize_worktree_inventory,
)
from core_python.mcp_server.db_schema import (
    open_rw_connection,
    reset_initialized_db_cache,
    resolve_storage_paths,
    utc_now_iso,
)
from core_python.mcp_server.mcp_core_helpers import build_state_snapshot
from core_python.mcp_server.tools_companion import tool_get_companion_context
from core_python.mcp_server.tools_companion_handoff_helpers import _clean_pinned_axioms
from core_python.mcp_server.tools_library_roles import tool_get_conference_dossier
from core_python.mcp_server.tools_verifier import (
    tool_get_triage_manuscript_and_peers,
    tool_submit_stage1_triage_decision,
)


class TestV043Alpha4Regressions(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.ws = Path(self._tmp.name) / "ws"
        self.data_dir = Path(self._tmp.name) / "data"
        self.ws.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._old_data_dir = os.environ.get("GREATWALL_DATA_DIR")
        os.environ["GREATWALL_DATA_DIR"] = str(self.data_dir)
        paths = resolve_storage_paths(str(self.ws), create_dirs=True)
        reset_initialized_db_cache(paths["db_path"])
        self.conn = open_rw_connection(paths["db_path"], init_schema=True, force_init=True)
        self.now = utc_now_iso()
        long_goal = (
            "原始科学目标完整全文："
            + "在半径 R=1800 的二维闭合区域内设计严格可证的完备搜索与定位理论边界与在线决策策略，"
            * 45
            + "END_MARKER_MUST_NEVER_BE_TRUNCATED"
        )
        self.long_goal = long_goal
        lifecycle_ops.init_parse0_contract(
            self.conn,
            goal_and_completion_md=long_goal,
            subquestions=["Q1"],
        )
        self.conn.execute(
            "UPDATE subproblem_runtime_state SET question_goal_md = ?, dispatch_state = 'DISPATCHING', max_active_branches = 5 WHERE question_id = 'Q1'",
            (long_goal,),
        )
        self.conn.commit()

    def tearDown(self) -> None:
        try:
            self.conn.close()
        finally:
            if self._old_data_dir is None:
                os.environ.pop("GREATWALL_DATA_DIR", None)
            else:
                os.environ["GREATWALL_DATA_DIR"] = self._old_data_dir
            self._tmp.cleanup()

    def test_1_conference_dossier_zero_wipe_and_unexplored_external_sql(self) -> None:
        # 构造 5 棵带完整长 orthogonal_contrast + 5 条 220 字数学 pinned_axioms 的学派树
        for idx in range(1, 6):
            fid = f"fam_school_{idx}"
            nid = f"node_q1_s{idx}"
            contrast = f"学派 {idx} 的核心正交誓言：显式构建第 {idx} 类概率信息增益与反事实结构，与静态确定性覆盖方案严格正交对照（标识 ORTHO_KEEP_{idx}）。"
            axioms = [
                f"公理 {idx}.{k}：在有界误差下必须满足完备前提条件与精确边界不变量，单条公理长度超过两百字也绝不应在半句话被腰斩（AXIOM_{idx}_{k}_END）。"
                for k in range(1, 6)
            ]
            self.conn.execute(
                """
                INSERT INTO method_families(
                    family_id, question_id, mechanism_signature, orthogonal_contrast,
                    pinned_axioms_json, family_status, slot_quota, protection_waves_left, created_at
                )
                VALUES (?, 'Q1', ?, ?, ?, 'ACTIVE', 1, 1, ?)
                """,
                (fid, f"机制签名 {idx}：独立理论框架", contrast, json.dumps(axioms, ensure_ascii=False), self.now),
            )
            wt = self.ws / "worktrees" / nid
            wt.mkdir(parents=True, exist_ok=True)
            self.conn.execute(
                """
                INSERT INTO lineage_nodes(
                    node_id, branch_id, question_id, family_id, generation, node_status,
                    worktree_abs_path, about_md, topics_json, readme_md, briefing_sealed_at, created_at, updated_at
                )
                VALUES (?, ?, 'Q1', ?, 2, 'SEALED', ?, ?, '["bayesian","info_gain"]', 'readme body', ?, ?, ?)
                """,
                (nid, f"{fid}:b1", fid, str(wt), f"本代实干摘要 {idx}：实际滑向静态圆盘覆盖（ABOUT_LIVE_{idx}）", self.now, self.now, self.now),
            )

        # 插入 R005（仅被 Obs-002 随手挂边，从未进入 L3/L2）与 R008（被在役 L3-001 实质引用）
        for rid, title in [("R005", "自适应次模性与信息增益最优策略"), ("R008", "经典圆盘覆盖下界定理")]:
            self.conn.execute(
                """
                INSERT INTO external_literature_cards(
                    ref_id, question_id, title, abstract_md, exact_preconditions_md,
                    formulas_or_operators_md, read_depth, support_scope, source_citation, created_at
                )
                VALUES (?, 'Q1', ?, ?, 'pre', 'form', 'full_text', 'DIRECT_PROOF_OR_EXACT_MEASUREMENT', 'cite', ?)
                """,
                (rid, title, "外部经典文献高密度摘要与核心定理说明：" + title * 8, self.now),
            )
        self.conn.execute(
            """
            INSERT INTO observations(
                obs_id, question_id, branch_id, node_id, instrument_id, instrument_version, tier,
                candidate_entry_sha256, tools_dir_sha256, spec_sha256, instrument_sha256,
                obs_status, tracks_json, created_at, updated_at
            )
            VALUES ('Obs-002', 'Q1', 'fam_school_1:b1', 'node_q1_s1', 'sim_env', 1, 'official',
                    'c1', 't1', 's1', 'i1', 'VALID_PASS', '{}', ?, ?)
            """,
            (self.now, self.now),
        )
        self.conn.execute(
            """
            INSERT INTO review_queue(
                review_id, question_id, source_type, source_node_id, proposer_session_id,
                manuscript_title, column_a_snapshot_md, review_status, rigor_score,
                novelty_score, significance_score, final_verdict, stage1_locked_at, final_locked_at, created_at, updated_at
            )
            VALUES ('rev_l3_seed', 'Q1', 'LEVEL1_MANUSCRIPT', 'node_q1_s1', 'gw-comp-node_q1_s1',
                    'L3 title', 'body', 'CLOSED_ACCEPTED', 8, 8, 8, 'ACCEPT', ?, ?, ?, ?)
            """,
            (self.now, self.now, self.now, self.now),
        )
        self.conn.execute(
            """
            INSERT INTO internal_research_ledger(
                entry_id, question_id, ledger_type, l3_entry_kind, goal_coverage, entry_tier,
                title, abstract_md, body_proof_or_code_md, author_node_id, author_family_id,
                verified_review_id, is_active, created_at
            )
            VALUES ('L3-001', 'Q1', 'L3_VERIFIED', 'POS_THEOREM', 'PARTIAL_OR_LEMMA', 'CORE',
                    'L3 title', 'abs', 'body', 'node_q1_s1', 'fam_school_1', 'rev_l3_seed', 1, ?)
            """,
            (self.now,),
        )
        self.conn.execute(
            "INSERT INTO epistemic_edges(edge_id, source_id, edge_track, edge_type, target_id, created_at) VALUES ('e1', 'Obs-002', 'CLAIM_DECLARED', 'MOTIVATING_REF', 'R005', ?)",
            (self.now,),
        )
        self.conn.execute(
            "INSERT INTO epistemic_edges(edge_id, source_id, edge_track, edge_type, target_id, created_at) VALUES ('e2', 'L3-001', 'CLAIM_DECLARED', 'REQUIRED_PREMISE', 'R008', ?)",
            (self.now,),
        )

        # 建立研讨会并调用 get_conference_dossier
        agenda_obj = {
            "questions": [
                "议题1：底层科学机制与实质认知增量是什么？",
                "议题2：反吸引子自省与群体隐性同构？",
                "议题3：延迟交叉授粉与算力组合治理？",
            ],
            "discussion_rounds": 3,
        }
        participants = [{"node_id": f"node_q1_s{i}", "branch_id": f"fam_school_{i}:b1"} for i in range(1, 6)]
        self.conn.execute(
            """
            INSERT INTO wave_conferences(
                conference_id, question_id, wave_no, status, participant_nodes_json,
                agenda_json, board_state_json, created_at
            )
            VALUES ('wc_q1_w1_test', 'Q1', 1, 'ADJUDICATING', ?, ?, '{"posts":[]}', ?)
            """,
            (json.dumps(participants), json.dumps(agenda_obj, ensure_ascii=False), self.now),
        )
        self.conn.commit()

        ledger = build_wave_hard_ledger(self.conn, "Q1")
        unexp = ledger["three_cards"]["card2_untested_seeds_and_external_priors"]["unexplored_external_cards"]
        unexp_map = {x["ref_id"]: x for x in unexp}
        self.assertIn("R005", unexp_map, "仅被 Obs 随手提及的 R005 必须保留在未实质开采外藏中")
        self.assertEqual(unexp_map["R005"]["obs_mention_count"], 1)
        self.assertNotIn("R008", unexp_map, "已被在役 L3 实质引用的 R008 不应再算未开采")

        res = tool_get_conference_dossier(self.conn, "conference_chair", "gw-chair-test", "wc_q1_w1_test")
        data = res["data"]
        self.assertLessEqual(data["conference_meta"]["first_screen_bytes"], 24000)
        self.assertEqual(len(data["conference_meta"]["agenda"]["questions"]), 3, "agenda.questions 永不允许被删空")
        fams = data["hard_ledger"]["three_cards"]["card1_tree_evolution_and_signatures"]["families"]
        self.assertEqual(len(fams), 5)
        for idx, fam in enumerate(fams, 1):
            self.assertIn(f"ORTHO_KEEP_{idx}", fam["orthogonal_contrast"], "orthogonal_contrast 绝不可被压缩清空")
            self.assertIn(f"ABOUT_LIVE_{idx}", fam["latest_about_md"], "card1 必须并排呈现 latest_about_md")
            self.assertNotIn("pinned_axioms", fam, "v0.4.3-alpha.5 已彻底移除 pinned_axioms 暴露")
            self.assertIn("可正常休耕调槽", fam["status_label"])

    def test_2_worktree_inventory_git_status_and_source_first_sort(self) -> None:
        wt = self.ws / "worktrees" / "node_q1_inv"
        (wt / "tools").mkdir(parents=True)
        (wt / "tools" / "core_solver.py").write_text("def solve(): return 1\n", encoding="utf-8")
        (wt / "tools" / "raw_dump.json").write_text("{}", encoding="utf-8")
        (wt / "papers" / "p1").mkdir(parents=True)
        (wt / "papers" / "p1" / "paper.md").write_text("# paper\n", encoding="utf-8")
        (wt / "inputs").mkdir(parents=True)
        (wt / "inputs" / "spec.md").write_text("spec", encoding="utf-8")
        (wt / ".greatwall_donors" / "node_q1_old").mkdir(parents=True)
        (wt / ".greatwall_donors" / "node_q1_old" / "old.py").write_text("x=1", encoding="utf-8")
        (wt / "__pycache__").mkdir(parents=True)
        (wt / "__pycache__" / "core_solver.cpython-312.pyc").write_bytes(b"pyc")
        (wt / "runs").mkdir(parents=True)
        for i in range(60):
            (wt / "runs" / f"seed_{i:03d}.json").write_text('{"ok":true}', encoding="utf-8")

        inv = summarize_worktree_inventory(wt)
        self.assertLess(len(json.dumps(inv, ensure_ascii=False).encode("utf-8")), 4000)
        ext_map = {e["dir"]: e for e in inv["external_and_system_dirs"]}
        self.assertEqual(ext_map["inputs"]["role"], "official_readonly_inputs")
        self.assertEqual(ext_map[".greatwall_donors"]["subdirs"], ["node_q1_old"])
        self.assertEqual(ext_map["__pycache__"]["role"], "runtime_cache")

        sub_map = {d["dir"]: d for d in inv["authored_subdirs"]}
        self.assertFalse(sub_map["tools"]["collapsed"])
        self.assertEqual(sub_map["tools"]["files"][0]["rel_path"], "tools/core_solver.py", "源码必须排在纯数据前")
        self.assertTrue(sub_map["runs"]["collapsed"])
        self.assertEqual(sub_map["runs"]["file_count"], 60)

        # 验证 list_snapshot_repo_files 同样源码优先
        snap_dir = self.ws / "snap_sort"
        snap_dir.mkdir()
        (snap_dir / "aaa_data.json").write_text("{}", encoding="utf-8")
        (snap_dir / "zzz_solver.py").write_text("x=1", encoding="utf-8")
        files_sorted = list_snapshot_repo_files(snap_dir)
        self.assertEqual(files_sorted[0], "zzz_solver.py")

        # 验证 get_companion_context(HANDOFF_SEAL) 内置 worktree_inventory
        self.conn.execute(
            """
            INSERT INTO lineage_nodes(
                node_id, branch_id, question_id, family_id, generation, node_status,
                worktree_abs_path, created_at, updated_at
            )
            VALUES ('node_q1_inv', 'fam_1:b1', 'Q1', 'fam_1', 1, 'EXPLORING', ?, ?, ?)
            """,
            (str(wt), self.now, self.now),
        )
        self.conn.commit()
        ctx_res = tool_get_companion_context(
            self.conn, "lineage_companion", "gw-comp-node_q1_inv", "fam_1:b1", "node_q1_inv", "HANDOFF_SEAL"
        )
        self.assertIn("worktree_inventory", ctx_res["data"])
        self.assertEqual(
            {d["dir"]: d["collapsed"] for d in ctx_res["data"]["worktree_inventory"]["authored_subdirs"]}["runs"],
            True,
        )

    def test_3_chronicler_snapshot_never_truncates_goal_and_state_snapshot_band(self) -> None:
        snap = build_chronicler_compact_snapshot(self.conn, "Q1")
        self.assertIn("END_MARKER_MUST_NEVER_BE_TRUNCATED", snap["question_goal_md"])
        self.assertLessEqual(len(json.dumps(snap, ensure_ascii=False).encode("utf-8")), 28000)

        # 验证 state_snapshot 移除 remaining_to_handoff_pct 改用粗粒度 clock_band
        wt = self.ws / "worktrees" / "node_q1_clk"
        wt.mkdir(parents=True)
        self.conn.execute(
            """
            INSERT INTO lineage_nodes(
                node_id, branch_id, question_id, family_id, generation, node_status,
                worktree_abs_path, pressure_tokens, effective_context_window, first_reflection_unlocked,
                created_at, updated_at
            )
            VALUES ('node_q1_clk', 'fam_1:b1', 'Q1', 'fam_1', 1, 'EXPLORING', ?, 300000, 360000, 1, ?, ?)
            """,
            (str(wt), self.now, self.now),
        )
        self.conn.commit()
        st = build_state_snapshot(self.conn, node_id="node_q1_clk")
        self.assertNotIn("remaining_to_handoff_pct", st)
        self.assertEqual(st["clock_band"], "NEAR_HANDOFF")

        # 验证 pinned_axioms 支持 260 字数学公理不断句
        long_ax = "定理边界条件：" + ("α_max 在 ρ*=sqrt(R²−ρ_min²) 取极值且必须保留全部验证约束；" * 6)
        cleaned = _clean_pinned_axioms([long_ax])
        self.assertEqual(cleaned[0], long_ax)

    def test_4_stage1_triage_peer_surveys_and_duplicate_against_l2(self) -> None:
        wt = self.ws / "worktrees" / "node_q1_rev"
        wt.mkdir(parents=True)
        self.conn.execute(
            """
            INSERT INTO lineage_nodes(
                node_id, branch_id, question_id, family_id, generation, node_status,
                worktree_abs_path, created_at, updated_at
            )
            VALUES ('node_q1_rev', 'fam_1:b1', 'Q1', 'fam_1', 2, 'PENDING_REVIEW', ?, ?, ?)
            """,
            (str(wt), self.now, self.now),
        )
        self.conn.execute(
            """
            INSERT INTO library_surveys(
                survey_id, question_id, topic_slug, survey_kind, revision, title,
                one_line_summary, body_md, cited_entry_ids_json, created_at
            )
            VALUES ('SURVEY-001', 'Q1', 'global_landscape', 'POST_CONFERENCE_SYNTHESIS', 1,
                    'Q1 全域机理地形图', '已证伪单目标贪心与旧界', ?, '[]', ?)
            """,
            ("全域机理地形图正文内容：" + "已证伪全部序列贪心单目标覆盖与旧启发式边界。" * 6, self.now),
        )
        self.conn.execute(
            """
            INSERT INTO internal_research_ledger(
                entry_id, question_id, ledger_type, l2_category, title, abstract_md,
                body_proof_or_code_md, exact_refuted_scope_md, author_node_id, author_family_id,
                is_active, created_at
            )
            VALUES ('L2-001', 'Q1', 'L2_FAILURE_RECORD', 'REFUTED', '单目标贪心覆盖失败', 'abs',
                    'body', '全部序列贪心均失效', 'node_q1_rev', 'fam_1', 1, ?)
            """,
            (self.now,),
        )
        self.conn.execute(
            """
            INSERT INTO review_queue(
                review_id, question_id, source_type, source_node_id, proposer_session_id,
                manuscript_title, column_a_snapshot_md, review_status, created_at, updated_at
            )
            VALUES ('rev_001', 'Q1', 'LEVEL1_MANUSCRIPT', 'node_q1_rev', 'gw-comp-node_q1_rev',
                    '复述已被证伪的贪心覆盖', '# 正文\n重跑了一遍 L2-001', 'STAGE1_TRIAGE', ?, ?)
            """,
            (self.now, self.now),
        )
        self.conn.commit()

        # A fresh governance attempt can reuse scratch only for an unchanged review.
        from core_python.mcp_server.control_plane.blind_sandbox import stage_blind_review_sandbox
        args = dict(workspace_root=str(self.ws), review_id="rev_001", reuse_if_ready=True)
        first = stage_blind_review_sandbox(self.conn, **args)
        note = Path(first["reviewer_scratch_abs_path"]) / "check.txt"
        note.write_text("partial", encoding="utf8")
        self.assertTrue(stage_blind_review_sandbox(self.conn, **args)["reused"])
        self.assertEqual(note.read_text("utf8"), "partial")
        self.conn.execute("UPDATE review_queue SET column_a_snapshot_md='新稿正文' WHERE review_id='rev_001'")
        self.conn.commit()
        new = stage_blind_review_sandbox(self.conn, **args)
        self.assertFalse(note.exists())
        self.assertIn("新稿正文", (Path(new["submission_abs_path"]) / "paper.md").read_text("utf8"))
        self.conn.execute("UPDATE review_queue SET column_a_snapshot_md=? WHERE review_id='rev_001'", ("# 正文\n重跑了一遍 L2-001",))
        self.conn.commit()

        triage_ctx = tool_get_triage_manuscript_and_peers(self.conn, "library_verifier", "gw-tri-1", "rev_001")
        surveys = triage_ctx["data"].get("peer_surveys") or []
        self.assertEqual(len(surveys), 1)
        self.assertEqual(surveys[0]["survey_id"], "SURVEY-001")

        # 确认 REJECT_DUPLICATE 允许合法指向在役 L2-001
        dec = tool_submit_stage1_triage_decision(
            self.conn,
            "library_verifier",
            "gw-tri-1",
            review_id="rev_001",
            question_id="Q1",
            triage_verdict="REJECT_DUPLICATE",
            novelty_score=2,
            significance_score=2,
            triage_rationale_md="该稿件仅重复 L2-001 已证伪范围且无新有效边界，按重复稿轻结案。",
            duplicate_of_entry_id="L2-001",
        )
        self.assertEqual(dec["data"]["review_status"], "CLOSED_DUPLICATE")
        self.assertEqual(dec["data"]["duplicate_of_entry_id"], "L2-001")


if __name__ == "__main__":
    unittest.main()
