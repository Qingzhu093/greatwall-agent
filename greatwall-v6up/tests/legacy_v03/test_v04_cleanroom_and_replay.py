"""GreatWall Agent v0.4 Level 1 (3秒级 0-Token) 全栈净室架构、体量预算、性能与状态机回归门禁。"""

from __future__ import annotations

import json
import os
import pathlib
import tempfile
import time
import unittest

from core_python.mcp_server.control_plane.lineage_repo_view import execute_pull_lineage
from core_python.mcp_server.control_plane.scheduler_rules import check_stage2_closure_gate_data
from core_python.mcp_server.control_plane.tree_worktree_prep import prepare_node_worktree
from core_python.mcp_server.control_plane.wave_engine import check_and_open_wave_conference
from core_python.mcp_server.control_plane.workspace_sync import backup_retained_candidate_snapshot
from core_python.mcp_server.db_schema import FailClosedError, open_rw_connection, utc_now_iso
from core_python.mcp_server.tool_registry import ALLOWED_TOOLS_BY_ROLE, CANONICAL_ROLES, TOOL_SPECS
from tests.replay_v04.seed_v04_fixture import clone_round6_readonly_to_v04, seed_dual_paradigm_fixture


class TestV04CleanroomAndReplayGates(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="gw_v04_l1_")
        self.ws_root = self._tmp.name
        self._old_env = os.environ.get("GREATWALL_PLUGIN_DATA_DIR")
        os.environ["GREATWALL_PLUGIN_DATA_DIR"] = str(pathlib.Path(self.ws_root) / "_gw_plugin_data")
        seeded = seed_dual_paradigm_fixture(self.ws_root)
        self.db_path = seeded["db_path"]
        self.conn = open_rw_connection(self.db_path, init_schema=False)

    def tearDown(self) -> None:
        try:
            self.conn.close()
        finally:
            if self._old_env is None:
                os.environ.pop("GREATWALL_PLUGIN_DATA_DIR", None)
            else:
                os.environ["GREATWALL_PLUGIN_DATA_DIR"] = self._old_env
            self._tmp.cleanup()

    def test_01_cleanroom_schema_and_44_contracts_invariants(self) -> None:
        """验证 v0.4.2 物理表零旧包袱、44 工具精确对齐以及 8 份角色宪章零过拟合。"""
        self.assertEqual(len(TOOL_SPECS), 44)
        tables = {
            str(r["name"])
            for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        self.assertIn("subproblem_archive_maps", tables)
        self.assertNotIn("lineage_briefings", tables)
        self.assertNotIn("subproblem_living_surveys", tables)

        node_cols = {str(r["name"]) for r in self.conn.execute("PRAGMA table_info(lineage_nodes)")}
        for obsolete in ("column_a_facts_md", "column_b_hypothesis_md", "will_md", "explorer_will_md", "mechanism_summary"):
            self.assertNotIn(obsolete, node_cols)
        for required in ("spawn_guidance_md", "explorer_summary_md", "about_md", "topics_json", "readme_md", "tree_verified", "verifier_receipt_md"):
            self.assertIn(required, node_cols)

        ledger_cols = {str(r["name"]) for r in self.conn.execute("PRAGMA table_info(internal_research_ledger)")}
        self.assertNotIn("publish_tier", ledger_cols)
        self.assertNotIn("parent_entry_id", ledger_cols)
        self.assertIn("updates_baseline", ledger_cols)

        agents_dir = pathlib.Path(__file__).resolve().parent.parent / "core_python" / "agents"
        for role in CANONICAL_ROLES:
            md_text = (agents_dir / f"{role}.md").read_text(encoding="utf-8")
            for tool_name in ALLOWED_TOOLS_BY_ROLE[role]:
                self.assertIn(tool_name, md_text, f"{role}.md 漏写授权窄工具 {tool_name}")
            for legacy in ("save_lineage_briefing", "read_lineage_graph", "get_living_survey", "HANDOFF_70"):
                self.assertNotIn(legacy, md_text, f"{role}.md 残留废弃符号 {legacy}")

    def test_02_pull_lineage_four_modes_and_4kb_budget(self) -> None:
        """验证 26 节点多叉演化树 <4KB 硬预算、readme 零运维脏列、topic 检索与旁系/双亲检出。"""
        tree_res = execute_pull_lineage(
            self.conn,
            workspace_root=self.ws_root,
            caller_role="explorer",
            node_id="node_q2_026",
            mode="tree",
        )
        tree_bytes = len(tree_res["tree_markdown"].encode("utf-8"))
        self.assertLess(tree_bytes, 4096, f"演化树图超 4KB 预算: {tree_bytes}B")
        self.assertIn("[✅ Tree-Verified]", tree_res["tree_markdown"])
        self.assertIn("[📌 长宽比>4横向跨步定理]", tree_res["tree_markdown"])
        self.assertIn("[🚧 EXPLORING", tree_res["tree_markdown"])

        readme_res = execute_pull_lineage(
            self.conn,
            workspace_root=self.ws_root,
            caller_role="explorer",
            node_id="node_q2_026",
            mode="readme",
            target_node_id="node_q2_004",
        )
        repo = readme_res["repository"]
        self.assertTrue(repo["tree_verified"])
        for dirty_col in ("pressure_tokens", "companion_session_id", "control_generation", "last_reconciled_candidate_sha256"):
            self.assertNotIn(dirty_col, repo)

        filt_res = execute_pull_lineage(
            self.conn,
            workspace_root=self.ws_root,
            caller_role="explorer",
            node_id="node_q2_026",
            mode="filter",
            topic="bisection-g4",
        )
        self.assertGreaterEqual(len(filt_res["matched_nodes"]), 1)

        co_res = execute_pull_lineage(
            self.conn,
            workspace_root=self.ws_root,
            caller_role="explorer",
            node_id="node_q2_026",
            mode="checkout",
            target_node_id="node_q2_004",
            copy_to_local_tools=True,
        )
        self.assertIn("tools/wedge_op_4.py", co_res["copied_to_local_tools"])
        self.assertTrue((pathlib.Path(self.ws_root) / "worktrees" / "node_q2_026" / ".greatwall_donors" / "node_q2_004" / "NODE_README.md").is_file())

    def test_03_1800_files_worktree_hygiene_and_subsecond_handoff(self) -> None:
        """验证 B-05 与 B-08：1,800 个历史文件下桌面保洁 + 硬链接只读抽屉 + 单次轻量快照 <1.5s，且硬拒 'general' 标签。"""
        from core_python.mcp_server.tools_companion_handoff import tool_submit_node_handoff

        # 构造含 1,800 个历史实验文件的父节点快照
        heavy_wt = pathlib.Path(self.ws_root) / "worktrees" / "node_q1_flow_g2"
        (heavy_wt / "tools").mkdir(parents=True, exist_ok=True)
        (heavy_wt / "tools" / "flow_basis.py").write_text("def basis(): return [1, 2]\n", encoding="utf-8")
        hist_dir = heavy_wt / "legacy_sweeps"
        hist_dir.mkdir(parents=True, exist_ok=True)
        for idx in range(1800):
            sub = hist_dir / f"batch_{idx // 100:02d}"
            sub.mkdir(exist_ok=True)
            (sub / f"trial_{idx:04d}.txt").write_text(f"data={idx}\n", encoding="utf-8")

        parent_snap = backup_retained_candidate_snapshot(
            workspace_root=self.ws_root,
            branch_id="node_q1_flow_g2",
            worktree_abs_path=str(heavy_wt),
        )
        with self.conn:
            self.conn.execute(
                "UPDATE lineage_nodes SET retained_snapshot_abs_path = ? WHERE node_id = 'node_q1_flow_g2'",
                (parent_snap,),
            )

        fam_row = self.conn.execute("SELECT * FROM method_families WHERE family_id = 'fam_q1_groupflow'").fetchone()
        anc_row = self.conn.execute("SELECT * FROM lineage_nodes WHERE node_id = 'node_q1_flow_g2'").fetchone()

        t0 = time.perf_counter()
        child_wt = prepare_node_worktree(
            self.conn,
            workspace_root=self.ws_root,
            node_id="node_q1_flow_g3",
            question_id="Q1",
            family_row=fam_row,
            anchor_node=anc_row,
            secondary_intra_ids=[],
            cross_donor_ids=[],
            lead_kind="EXTEND",
        )
        prep_elapsed = time.perf_counter() - t0
        self.assertLess(prep_elapsed, 2.0, f"1800 文件工作树准备过慢: {prep_elapsed:.2f}s")
        # 桌面不应拷贝 legacy_sweeps 目录，但 .parent_archive/legacy_sweeps 应完整可读且只读
        self.assertFalse((child_wt / "legacy_sweeps").exists())
        archived_sample = child_wt / ".parent_archive" / "legacy_sweeps" / "batch_00" / "trial_0001.txt"
        self.assertTrue(archived_sample.is_file())

        now = utc_now_iso()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO lineage_nodes(
                    node_id, question_id, branch_id, family_id, parent_node_id, generation,
                    branch_kind, node_status, worktree_abs_path, evidence_grade, created_at, updated_at
                ) VALUES ('node_q1_flow_g3', 'Q1', 'fam_q1_groupflow:tip', 'fam_q1_groupflow', 'node_q1_flow_g2', 3, 'PURE', 'EXPLORING', ?, 'NONE', ?, ?)
                """,
                (str(child_wt), now, now),
            )

        # 验证 B-08：硬拒泛化标签 'general'
        with self.assertRaises(FailClosedError):
            tool_submit_node_handoff(
                self.conn,
                workspace_root=self.ws_root,
                caller_role="lineage_companion",
                session_id="gw-comp-node_q1_flow_g3",
                node_id="node_q1_flow_g3",
                branch_id="fam_q1_groupflow:tip",
                question_id="Q1",
                about_md="测试泛化标签拦截的一句话微仓库定位描述。",
                topics=["general"],
                readme_md="# 研究笔记\n" + ("有效学术推导内容段落。" * 15),
                evidence_grade="ARTIFACT_ONLY",
                obs_ids=[],
                dead_ends=[],
                is_empty_crash=False,
            )

        # 准备含 2MB 支撑日志的论文包，验证 10MB 放宽配额 + 极速单次快照交班
        paper_dir = child_wt / "papers" / "flow_extension"
        (paper_dir / "supporting").mkdir(parents=True, exist_ok=True)
        (paper_dir / "paper.md").write_text("# 群流奇偶阻塞消解引理\n\n" + ("严密证明步骤与构造细节。\n" * 20), encoding="utf-8")
        (paper_dir / "supporting" / "large_trace.log").write_text("trace_line\n" * 180_000, encoding="utf-8")

        t1 = time.perf_counter()
        res = tool_submit_node_handoff(
            self.conn,
            workspace_root=self.ws_root,
            caller_role="lineage_companion",
            session_id="gw-comp-node_q1_flow_g3",
            node_id="node_q1_flow_g3",
            branch_id="fam_q1_groupflow:tip",
            question_id="Q1",
            about_md="确立含交错弦块上的群流局部换向消解引理，并归档 18 阶验证轨迹。",
            topics=["nowhere-zero-flow", "chord-switching"],
            readme_md=(
                "# 群流局部换向研究手记\n\n"
                "本代围绕含交错弦块的 3-正则桥less图，引入 (ℤ₂)² 余圈局部换向算子，消除了此前 G2 中发现的局部奇偶阻塞。"
                "在 18 阶全量 Snark 构型上验证了所有双耳交错情形均可约，并精确界定剩余开放边界为全 6/7-圈均匀曲率构型。"
            ),
            headline_summary="交错弦群流换向引理",
            evidence_grade="ARTIFACT_ONLY",
            obs_ids=[],
            dead_ends=[],
            is_empty_crash=False,
            manuscript_submissions=[{"title": "交错弦块上的群流换向引理", "paper_dir": "papers/flow_extension"}],
        )
        handoff_elapsed = time.perf_counter() - t1
        self.assertTrue(res["ok"])
        self.assertLess(handoff_elapsed, 1.5, f"交班快照耗时超标: {handoff_elapsed:.2f}s")
        # 新快照绝不套娃包含 .parent_archive
        child_row = self.conn.execute("SELECT retained_snapshot_abs_path FROM lineage_nodes WHERE node_id = 'node_q1_flow_g3'").fetchone()
        self.assertFalse((pathlib.Path(child_row["retained_snapshot_abs_path"]) / ".parent_archive").exists())

    def test_04_library_three_shelves_and_lightweight_mount(self) -> None:
        """验证 0-37% 无报错裁剪、37%+ 三书架+生态地图 <6KB，以及挂载默认 summary_and_api <4KB。"""
        from core_python.mcp_server.tools_explorer import tool_get_library_entry, tool_get_library_overview

        now = utc_now_iso()
        wt_un = pathlib.Path(self.ws_root) / "worktrees" / "node_q1_fresh"
        wt_un.mkdir(parents=True, exist_ok=True)
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO lineage_nodes(
                    node_id, question_id, branch_id, family_id, generation, branch_kind,
                    node_status, worktree_abs_path, first_reflection_unlocked, created_at, updated_at
                ) VALUES ('node_q1_fresh', 'Q1', 'fam_q1_cutdual:fresh', 'fam_q1_cutdual', 1, 'PURE', 'EXPLORING', ?, 0, ?, ?)
                """,
                (str(wt_un), now, now),
            )

        # 0-37% 调 get_library_overview 不报错，仅含判据+仪器+R###，不含 L3-001
        ov_0 = tool_get_library_overview(
            self.conn, caller_role="explorer", session_id="s1", question_id="Q1", node_id="node_q1_fresh"
        )
        self.assertTrue(ov_0["ok"])
        ov_0_str = json.dumps(ov_0["data"], ensure_ascii=False)
        self.assertIn("R001", ov_0_str)
        self.assertNotIn("L3-001", ov_0_str)

        # 解锁 37% 后返回完整三书架 + archive_map_md，且 <6KB
        with self.conn:
            self.conn.execute("UPDATE lineage_nodes SET first_reflection_unlocked = 1 WHERE node_id = 'node_q1_fresh'")
        ov_37 = tool_get_library_overview(
            self.conn, caller_role="explorer", session_id="s1", question_id="Q1", node_id="node_q1_fresh"
        )
        ov_37_bytes = len(json.dumps(ov_37["data"], ensure_ascii=False).encode("utf-8"))
        self.assertLess(ov_37_bytes, 6144, f"馆藏概览超 6KB: {ov_37_bytes}B")
        self.assertIn("L3-001", json.dumps(ov_37["data"], ensure_ascii=False))
        self.assertIn("馆藏生态地图", json.dumps(ov_37["data"], ensure_ascii=False))

        # 挂载 L3-001 默认走 summary_and_api < 4KB，不倾倒长正文
        mounted = tool_get_library_entry(
            self.conn,
            workspace_root=self.ws_root,
            caller_role="explorer",
            session_id="s1",
            entry_id="L3-001",
            node_id="node_q1_fresh",
            mount_to_worktree=True,
        )
        mounted_bytes = len(json.dumps(mounted["data"], ensure_ascii=False).encode("utf-8"))
        self.assertLess(mounted_bytes, 4096, f"轻量挂载返回体超 4KB: {mounted_bytes}B")
        self.assertIn("check_twin_pentagon_reducible", json.dumps(mounted["data"], ensure_ascii=False))

    def test_05_four_outlet_blind_review_and_tree_verified_badge(self) -> None:
        """验证 B-06 霸王锁清除、PARTIAL_PASS -> VERIFIED_IN_TREE 原子回写已封存源节点徽章，以及 CORE L3 折叠旧版。"""
        from core_python.mcp_server.tools_verifier import (
            tool_submit_stage1_blind_ledger,
            tool_submit_stage2_unblind_verdict,
        )

        now = utc_now_iso()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO review_queue(
                    review_id, question_id, source_node_id, source_type, proposer_session_id,
                    review_status, manuscript_title, spec_revision, column_a_snapshot_md, column_b_snapshot_md,
                    manuscript_lineage_key, created_at, updated_at
                ) VALUES (
                    'rev_tree_ver_1', 'Q1', 'node_q1_flow_g2', 'SNAPSHOT_MANUSCRIPT', 'sess_flow',
                    'STAGE1_BLIND', '特定参数下的群流局部验证记录', 1, '局部推导严密成立。', '仅限无弦子集。',
                    'rev_tree_ver_1', ?, ?
                )
                """,
                (now, now),
            )
            self.conn.execute("UPDATE subproblem_runtime_state SET completed_nodes_since_last_l3 = 3 WHERE question_id = 'Q1'")

        s1 = tool_submit_stage1_blind_ledger(
            self.conn,
            caller_role="library_verifier",
            session_id="ver_s1",
            review_id="rev_tree_ver_1",
            question_id="Q1",
            ledger_items=[
                {"claim": "无弦子集成立", "evidence_location_and_quote": "Sec 2", "sandbox_check_cmd_or_note": "ok", "is_verified": True},
                {"claim": "任意图成立", "evidence_location_and_quote": "Sec 3", "sandbox_check_cmd_or_note": "overclaim", "is_verified": False},
            ],
            stage1_verdict="PARTIAL_PASS",
            rigor_score=8,
            exact_refuted_scope_md="含奇弦块时不适用。",
        )
        self.assertTrue(s1["ok"])

        # Stage 1 PARTIAL_PASS 后判 VERIFIED_IN_TREE 不再受霸王锁拦截，且可成功回写已封存节点 node_q1_flow_g2！
        s2 = tool_submit_stage2_unblind_verdict(
            self.conn,
            workspace_root=self.ws_root,
            caller_role="library_verifier",
            session_id="ver_s2",
            review_id="rev_tree_ver_1",
            final_verdict="VERIFIED_IN_TREE",
            novelty_score=5,
            significance_score=5,
            reviewer_comment_md="局部计算无误，属本树常规推进，授予 Tree-Verified 回写微仓库。",
        )
        self.assertTrue(s2["ok"])

        n_after = self.conn.execute(
            "SELECT tree_verified, verifier_receipt_md, verified_review_id FROM lineage_nodes WHERE node_id = 'node_q1_flow_g2'"
        ).fetchone()
        self.assertEqual(int(n_after["tree_verified"]), 1)
        self.assertIn("Tree-Verified", str(n_after["verifier_receipt_md"]))
        # VERIFIED_IN_TREE 不重置停滞计数
        st_cnt = self.conn.execute(
            "SELECT completed_nodes_since_last_l3 FROM subproblem_runtime_state WHERE question_id = 'Q1'"
        ).fetchone()[0]
        self.assertEqual(int(st_cnt), 3)

    def test_06_conference_ancestry_dedup_top_card_and_saturated_closure(self) -> None:
        """验证 B-01(三卡置顶)、B-04(参会父子去重)、B-11(剪枝/归档零 SQL 报错) 与 B-12(饱和结题直通 Stage 3)。"""
        from core_python.mcp_server.tools_library_roles import (
            tool_export_stage3_final_delivery,
            tool_get_conference_dossier,
            tool_submit_conference_verdict,
        )

        now = utc_now_iso()
        # 在 fam_q1_groupflow 下加一个已封存子节点，验证开会时自动剔除父节点 node_q1_flow_g2
        wt_c = pathlib.Path(self.ws_root) / "worktrees" / "node_q1_flow_child"
        wt_c.mkdir(parents=True, exist_ok=True)
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO lineage_nodes(
                    node_id, question_id, branch_id, family_id, parent_node_id, generation,
                    branch_kind, briefing_sealed_at, node_status, worktree_abs_path,
                    evidence_grade, about_md, topics_json, readme_md, created_at, updated_at
                ) VALUES (
                    'node_q1_flow_child', 'Q1', 'fam_q1_groupflow:tip', 'fam_q1_groupflow', 'node_q1_flow_g2', 3,
                    'PURE', ?, 'SEALED', ?, 'MEASURED',
                    '子代深化群流余圈配对边界条件。', '["flow"]', '# 子代手记\n实质推进。', ?, ?
                )
                """,
                (now, str(wt_c), now, now),
            )
            self.conn.execute("UPDATE subproblem_runtime_state SET completed_nodes_since_last_conference = 10 WHERE question_id = 'Q1'")

        conf = check_and_open_wave_conference(self.conn, question_id="Q1")
        self.assertIsNotNone(conf)
        cid = conf["conference_id"]
        part_row = self.conn.execute("SELECT participant_nodes_json FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()
        part_ids = [p["node_id"] for p in json.loads(part_row["participant_nodes_json"])]
        self.assertIn("node_q1_flow_child", part_ids)
        self.assertNotIn("node_q1_flow_g2", part_ids, "B-04 违例：已有子代出席的父节点不应重复参会")

        dossier = tool_get_conference_dossier(
            self.conn, caller_role="conference_chair", session_id=f"gw-chair-{cid}", conference_id=cid
        )
        first_key = next(iter(dossier["data"].keys()))
        self.assertEqual(first_key, "hard_ledger", f"B-01 违例：hard_ledger 必须置顶为第 1 键，实测为 {first_key}")

        # 推进至 ADJUDICATING 并测试 PRUNE_BRANCH_TIP + ARCHIVE_FAMILY(salvage) + CONVERGE_SATURATED 零 SQL 错误
        with self.conn:
            self.conn.execute("UPDATE wave_conferences SET status = 'ADJUDICATING' WHERE conference_id = ?", (cid,))
            # 让 Q2 也有 1 篇 FULL_GOAL CORE L3，使全卷只差 Q1 (PAUSED_SATURATED) 测试 B-12 终局门禁
            self.conn.execute(
                """
                INSERT INTO review_queue(
                    review_id, question_id, source_node_id, source_type, proposer_session_id,
                    review_status, manuscript_title, rigor_score, novelty_score, significance_score,
                    stage1_ledger_json, stage1_locked_at, final_locked_at, final_verdict, created_at, updated_at
                ) VALUES ('rev_q2_full', 'Q2', 'node_q2_004', 'SNAPSHOT_MANUSCRIPT', 's_q2', 'CLOSED_ACCEPTED', 'Q2 最优交会定理', 9, 8, 9, '{}', ?, ?, 'ACCEPT', ?, ?)
                """,
                (now, now, now, now),
            )
            self.conn.execute(
                """
                INSERT INTO internal_research_ledger(
                    entry_id, question_id, ledger_type, l3_entry_kind, goal_coverage, entry_tier,
                    verified_spec_revision, author_node_id, author_family_id,
                    rigor_score, novelty_score, significance_score, overall_score,
                    title, abstract_md, exact_verified_scope_md, body_proof_or_code_md,
                    verified_review_id, is_active, created_at
                ) VALUES (
                    'L3-002', 'Q2', 'L3_VERIFIED', 'POS_THEOREM', 'FULL_GOAL', 'CORE',
                    1, 'node_q2_004', 'fam_q2_geom_info', 9, 8, 9, 8.75,
                    'Q2 几何-信息对偶最优序贯交会定理', '完整解决 Q2 序贯定位下界与构造。', '全参数空间。', '严密证明。',
                    'rev_q2_full', 1, ?
                )
                """,
                (now,),
            )
            self.conn.execute(
                "UPDATE subproblem_runtime_state SET dispatch_state = 'STOPPED_SOLVED', solved_entry_id = 'L3-002', solved_at_spec_revision = 1 WHERE question_id = 'Q2'"
            )

        verdict_res = tool_submit_conference_verdict(
            self.conn,
            workspace_root=self.ws_root,
            caller_role="conference_chair",
            session_id=f"gw-chair-{cid}",
            conference_id=cid,
            communique_public_md="### Wave 1 学术共同体公报\nQ1 已确立核心可约构型引理 L3-001，各异构流派触及等价归约边界，按饱和止盈结项。",
            rationale_md="多流派交叉核验已确立核心局部引理并厘清开放边界。",
            actions=[
                {"type": "CONVERGE_SUBPROBLEM", "mode": "CONVERGE_SATURATED", "summary_md": "已确立 L3-001 主体引理，开放边界清晰。"},
            ],
        )
        self.assertTrue(verdict_res["ok"])

        gate = check_stage2_closure_gate_data(self.conn, delivery_mode="FULL")
        self.assertTrue(gate["closure_gate_passed"], f"B-12 违例：PAUSED_SATURATED + CORE L3 应放行终局门禁，实测: {gate}")

        with self.conn:
            self.conn.execute("UPDATE parse0_contract SET stage = 'STAGE3_CONSOLIDATE' WHERE contract_id = 'active'")

        exp_res = tool_export_stage3_final_delivery(
            self.conn,
            workspace_root=self.ws_root,
            caller_role="library_chronicler",
            session_id="gw-chronicler-final",
            delivery_mode="FULL",
            formal_paper_md="# 最终研究总报告\n\n## Q1 已证范围与开放边界\n依托 L3-001 严密确立双耳可约引理。\n\n## Q2 完备解答\n依托 L3-002 完整解决。\n",
            selected_l3_ids_by_question={"Q1": ["L3-001"], "Q2": ["L3-002"]},
            remaining_gaps_by_question={"Q1": "全 6/7-圈均匀曲率构型仍属开放问题。", "Q2": ""},
            reproduction_candidate_nodes=["node_q1_disc_g2", "node_q2_004"],
        )
        self.assertTrue(exp_res["ok"])

    def test_07_works_scientific_boundary_and_round6_slice_replay(self) -> None:
        """验证科研仪器科纯科学边界门禁，以及第六轮真实数据库只读克隆净室回放。"""
        from core_python.mcp_server.tools_works import (
            tool_submit_works_ticket,
            tool_upgrade_instrument_with_calibration,
        )

        # 拦截文书排版/打包检查伪工单
        with self.assertRaises(FailClosedError):
            tool_submit_works_ticket(
                self.conn,
                caller_role="explorer",
                session_id="s1",
                question_id="Q1",
                ticket_type="PAIN_POINT",
                description="请编写一个检查论文排版字数与 MANIFEST 打包脚本的工具",
            )

        # STAGE2_EVOLVE 下健康 VERDICT 无真实故障/漏洞工单禁止随意升版
        with self.assertRaises(FailClosedError):
            tool_upgrade_instrument_with_calibration(
                self.conn,
                workspace_root=self.ws_root,
                caller_role="works_engineer",
                session_id="gw-works",
                question_id="Q1",
                instrument_id="inst_q1_snark_checker",
                new_instrument_rel_path="evaluators/inst_q1_snark_checker.py",
                calibration_suite_rel_path="evaluators/_hidden_calibrations/dummy.json",
                usage_manual_md="# 新手册",
                resolved_ticket_ids=[],
            )

        r6_db = pathlib.Path(r"C:\Users\wangy\.dsh\greatwall-v6up\workspaces\ca39f9725f3e2993\greatwall.db")
        if r6_db.is_file():
            with tempfile.TemporaryDirectory(prefix="gw_r6_ro_") as r6_tmp:
                info = clone_round6_readonly_to_v04(r6_db, r6_tmp)
                self.assertGreaterEqual(info["migrated_node_count"], 50)
                r6_conn = open_rw_connection(info["db_path"], init_schema=False)
                try:
                    sample_node = r6_conn.execute(
                        "SELECT node_id FROM lineage_nodes WHERE family_id IS NOT NULL ORDER BY generation DESC LIMIT 1"
                    ).fetchone()
                    if sample_node:
                        pull_out = execute_pull_lineage(
                            r6_conn,
                            workspace_root=r6_tmp,
                            caller_role="explorer",
                            node_id=str(sample_node["node_id"]),
                            mode="tree",
                        )
                        self.assertLess(len(pull_out["tree_markdown"].encode("utf-8")), 4096)
                finally:
                    r6_conn.close()

    def test_08_reflection_s01_s09_and_conclude_revise_protection(self) -> None:
        """永久回归护城河：锁死 M-16（S01-S09 题库解析与随机抽卡非空）与 M-18（CONCLUDE 有在审稿不早死）。"""
        from core_python.mcp_server.mcp_core_helpers import load_meta_reflection_categories, sample_expert_lenses
        from core_python.mcp_server.tools_companion import tool_submit_node_handoff
        from core_python.mcp_server.tools_verifier import (
            tool_submit_stage1_blind_ledger,
            tool_submit_stage2_unblind_verdict,
        )

        cats = load_meta_reflection_categories()
        self.assertEqual(len(cats), 10, f"S01-S10 外部专家镜头题库解析异常: {sorted(cats.keys())}")
        self.assertTrue(all(k.startswith(("S0", "S1")) for k in cats))
        lenses = sample_expert_lenses(2)
        self.assertEqual(len(lenses), 2)
        self.assertNotEqual(lenses[0]["category"], lenses[1]["category"])

        # M-18：在活跃树上投稿并选 CONCLUDE，因存在在审稿件不得提前置 ARCHIVED，盲审判 REVISE 后必须生成 REVISE_MANUSCRIPT 前沿点
        wt = pathlib.Path(self.ws_root) / "worktrees" / "node_q1_conclude_rev"
        (wt / "papers" / "p_rev").mkdir(parents=True, exist_ok=True)
        (wt / "papers" / "p_rev" / "paper.md").write_text("# 退修保护测试稿\n\n本稿验证 CONCLUDE 伴随在审稿件时不被提前归档。\n", encoding="utf-8")
        now = utc_now_iso()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO method_families(family_id, question_id, mechanism_signature, orthogonal_contrast, slot_quota, family_status, created_at)
                VALUES ('fam_q1_revguard', 'Q1', '退修保护路线', '对照路线', 1, 'ACTIVE', ?)
                """,
                (now,),
            )
            self.conn.execute(
                """
                INSERT INTO lineage_nodes(
                    node_id, question_id, branch_id, family_id, generation, branch_kind,
                    node_status, worktree_abs_path, evidence_grade, created_at, updated_at
                ) VALUES ('node_q1_conclude_rev', 'Q1', 'fam_q1_revguard:main', 'fam_q1_revguard', 1, 'PURE', 'EXPLORING', ?, 'ARTIFACT_ONLY', ?, ?)
                """,
                (str(wt), now, now),
            )
        ho = tool_submit_node_handoff(
            self.conn, self.ws_root, "lineage_companion", "c_revguard",
            node_id="node_q1_conclude_rev", branch_id="fam_q1_revguard:main", question_id="Q1",
            about_md="提交成熟论文并选择 CONCLUDE 验证在审保护逻辑。",
            topics=["revise-guard", "conclude"],
            readme_md="这是一份超过八十字的自然学术散文研究手记，用于验证节点在收官投稿时选择 CONCLUDE 后，只要本树仍有在审稿件，学派树就不会被提前标为 ARCHIVED 并清零槽位，确保后续被盲审退修时退修短槽能够无缝认领并自动装配任务单。",
            evidence_grade="ARTIFACT_ONLY",
            tree_next_action="CONCLUDE",
            manuscript_submissions=[{"title": "退修保护测试稿", "paper_dir": "papers/p_rev", "declared_citations": []}],
        )
        self.assertTrue(ho["ok"])
        fam_st = self.conn.execute("SELECT family_status, slot_quota FROM method_families WHERE family_id = 'fam_q1_revguard'").fetchone()
        self.assertEqual(fam_st["family_status"], "ACTIVE")
        self.assertEqual(int(fam_st["slot_quota"]), 1)

        rev_id = ho["data"]["created_review_ids"][0]
        s1 = tool_submit_stage1_blind_ledger(
            self.conn, "library_verifier", "v_revguard",
            review_id=rev_id, question_id="Q1",
            ledger_items=[{"claim": "边界条件待补", "evidence_location_and_quote": "paper.md", "is_verified": False}],
            stage1_verdict="NEEDS_FIX", rigor_score=5,
            revision_or_refutation_reason="请补齐退化情形证明并重投。",
        )
        self.assertTrue(s1["ok"])
        self.assertEqual(s1["data"]["review_status"], "STAGE2_UNBLIND")
        s2 = tool_submit_stage2_unblind_verdict(
            self.conn, "library_verifier", "v_revguard",
            review_id=rev_id, final_verdict="REVISE",
            novelty_score=7, significance_score=7,
            revision_requests=["请补齐退化情形证明并重投。"],
            reviewer_comment_md="思路具备高学术价值，按 Stage 1 缺口补齐退化情形证明后重投。",
        )
        self.assertTrue(s2["ok"])
        lead_cnt = self.conn.execute(
            "SELECT COUNT(*) FROM tree_frontier_leads WHERE family_id = 'fam_q1_revguard' AND lead_kind = 'REVISE_MANUSCRIPT' AND status = 'OPEN'"
        ).fetchone()[0]
        self.assertEqual(int(lead_cnt), 1, "M-18 回归失败：Stage 2 REVISE 后必须成功写入 OPEN 的 REVISE_MANUSCRIPT 前沿点")

    def test_09_m19_m20_markdown_overview_and_dossier_guards(self) -> None:
        """永久回归护城河：锁死 M-19（中文大库零死循环 + 绝不阉割题面与生态地图）与 M-20（主席与探路者 agenda 零 hard_ledger 污染且首屏 <6KB）。"""
        import time

        from core_python.mcp_server.control_plane.paper_capsule import (
            render_library_overview_md,
            trim_summary_to_bytes,
        )
        from core_python.mcp_server.control_plane.wave_engine import check_and_open_wave_conference
        from core_python.mcp_server.tools_companion import tool_get_companion_context
        from core_python.mcp_server.tools_library_roles import tool_get_conference_dossier

        # 1) M-19 压测：超大中文生态地图 + 15 篇 L3 + 15 篇 L2 + 12 张外藏 + 9 台仪器 -> <50ms 渲染且题面与生态地图一字不砍
        big_goal = "【完整子题目标锚点】" + ("必须严格满足全覆盖几何与边界鲁棒约束条件。" * 45)
        big_map = "【完整生态地图尾部锚点】" + ("当前各学派在覆盖证书与动力学边界上呈现明显正交互补特征。" * 80) + "【MAP_TAIL_OK】"
        big_overview = {
            "question_id": "Q3",
            "active_spec_revision": 1,
            "access_tier": "TIER_2",
            "dispatch_state": "DISPATCHING",
            "full_overview_unlocked": True,
            "question_goal_md": big_goal,
            "active_instruments": [
                {
                    "instrument_id": f"sim_inst_{i}" if i < 3 else f"q3_disc_{i}_discriminator",
                    "version": i + 1,
                    "instrument_role": "ENV" if i == 0 else "VERDICT",
                    "purpose_one_liner": "超长版本日志说明" * 18,
                }
                for i in range(9)
            ],
            "external_classics_menu": [
                {"entry_id": f"R{i:03d}", "title": f"外藏经典文献标题 {i} " + ("测度几何" * 12), "support_scope": "BACKGROUND_REFERENCE", "read_depth": "abstract_only"}
                for i in range(1, 13)
            ],
            "core_l3_catalog": [
                {
                    "entry_id": f"L3-{i:03d}",
                    "l3_entry_kind": "POS_THEOREM",
                    "goal_coverage": "FULL_GOAL",
                    "author_family_id": "fam_a",
                    "verified_spec_revision": 1,
                    "overall_score": 7.5,
                    "has_capsule_api": True,
                    "title": f"核心定理条目 {i} " + ("全向扫掠边界分析" * 10),
                }
                for i in range(1, 16)
            ],
            "superseded_folded_count": 13,
            "l2_counterexample_catalog": [
                {"entry_id": f"L2-{i:03d}", "l2_category": "REFUTED", "title": f"反例证伪记录 {i} " + ("越界失灵区间" * 10)}
                for i in range(1, 16)
            ],
            "latest_archive_map": {"map_id": "map_big", "revision": 2, "archive_map_md": big_map},
            "open_lemma_gaps": [{"gap_id": "gap_1", "blocked_family_id": "fam_a", "formal_statement_md": "待补齐统一界"}],
        }
        t0 = time.perf_counter()
        md, md_bytes = render_library_overview_md(big_overview, max_bytes=16000)
        self.assertLess(time.perf_counter() - t0, 0.2, "render_library_overview_md 耗时过长")
        self.assertIn(big_goal, md, "绝不得腰斩完整子题目标原文")
        self.assertIn("【MAP_TAIL_OK】", md, "绝不得截断完整《馆藏生态地图》")
        self.assertIn("专项判别器", md)
        self.assertGreater(md_bytes, 4000)

        # M-19 胶囊多附件长摘要压测：绝不死循环且收敛至 <=3600B
        t1 = time.perf_counter()
        heavy_entry = {
            "entry_id": "L3-HEAVY",
            "abstract_md": "很长的中文摘要内容。" * 200,
            "exact_verified_scope_md": "很长的中文成立域说明。" * 150,
            "capsule_api_md": "很长的中文接口手册文档。" * 250,
            "capsule_files": [f"supporting/raw_logs/file_{i:02d}_long_name_artifact.json" for i in range(44)],
        }
        _, trimmed_bytes = trim_summary_to_bytes(heavy_entry, 3600)
        self.assertLess(time.perf_counter() - t1, 0.2, "trim_summary_to_bytes 疑似死循环或性能异常")
        self.assertLessEqual(trimmed_bytes, 3600)

        # 2) M-20：研讨会 agenda 绝不嵌套未压缩 hard_ledger，主席首屏 <6KB 且探路者无污染
        conf = check_and_open_wave_conference(self.conn, question_id="Q1", force=True, human_agenda_md="验证 M-20 首屏")
        self.assertIsNotNone(conf)
        cid = conf["conference_id"]
        dossier = tool_get_conference_dossier(self.conn, "conference_chair", f"gw-chair-{cid}", cid)["data"]
        self.assertEqual(list(dossier.keys())[0], "hard_ledger")
        self.assertNotIn("hard_ledger", dossier["conference_meta"].get("agenda") or {})
        self.assertLess(dossier["conference_meta"]["first_screen_bytes"], 6144)

        parts = dossier.get("participants_compact") or []
        if parts:
            p0 = parts[0]
            ctx = tool_get_companion_context(
                self.conn, "lineage_companion", f"gw-comp-{p0['node_id']}", p0["branch_id"], p0["node_id"], "CONFERENCE_PARTICIPANT"
            )["data"]
            self.assertNotIn("hard_ledger", (ctx.get("active_conference") or {}).get("agenda") or {})


if __name__ == "__main__":
    unittest.main()
