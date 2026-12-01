"""v0.3.2 迁移与真实业务入口的验收剧本。"""

from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from core_python.mcp_server import db_schema as db
from core_python.mcp_server.control_plane.context_holiday import advance_context_holiday, begin_context_holiday
from core_python.mcp_server.control_plane.effects_outbox import claim_runtime_effects, complete_runtime_effect
from core_python.mcp_server.control_plane.observation_artifacts import publish_observation_in_tx
from core_python.mcp_server.control_plane.proposals import approve_control_proposal
from core_python.mcp_server.control_plane.scheduler_rules import get_question_order_status, schedule_control_plane_snapshot
from core_python.mcp_server.control_plane.wave_engine import (
    append_conference_statement, build_wave_hard_ledger, check_and_open_wave_conference,
    submit_wave_verdict_decision,
)
from core_python.mcp_server.tools_library_roles import (
    tool_moderate_conference_round, tool_publish_archive_map,
)
from core_python.mcp_server.tools_companion import tool_record_reflection_and_unlock_pull, tool_submit_node_handoff
from core_python.mcp_server.tools_explorer_eval import tool_run_isolated_eval, tool_submit_holiday_bet
from core_python.mcp_server.tools_explorer_pull import tool_query_library_catalog
from core_python.mcp_server.tools_internal_survey import (
    tool_get_internal_survey_report, tool_get_internal_survey_task, tool_publish_internal_survey_report,
    tool_request_internal_survey,
)
from core_python.mcp_server.tools_verifier import (
    tool_get_unblinded_manuscript_and_peers, tool_submit_stage1_blind_ledger, tool_submit_stage2_unblind_verdict,
)
from core_python.mcp_server.tools_works import tool_upgrade_instrument_with_calibration
try:
    from test_phase2_concurrency_and_cancel import _setup_eval_workspace
except ImportError:
    from tests.test_phase2_concurrency_and_cancel import _setup_eval_workspace


class TestV032Upgrade(unittest.TestCase):
    def test_empty_and_legacy_migration_is_idempotent(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "v020_legacy_sample.db"
        for source in (None, fixture):
            with self.subTest(source=source), closing(sqlite3.connect(":memory:")) as clone:
                if source is not None:
                    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original:
                        original.backup(clone)
                self._verify_migration(clone)

    def test_real_experiment_structure_migrates_from_readonly_backup(self) -> None:
        source = os.environ.get("GREATWALL_V032_MIGRATION_FIXTURE")
        if source is None:
            self.skipTest("未指定 GREATWALL_V032_MIGRATION_FIXTURE 实机数据库")
        with tempfile.TemporaryDirectory() as tmp, closing(sqlite3.connect(Path(tmp) / "clone.db")) as clone:
            uri = Path(source).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as original:
                original.backup(clone)
            self._verify_migration(clone)
            author = clone.execute(
                "SELECT author_node_id, author_branch_id, author_family_id FROM internal_research_ledger WHERE entry_id = 'L3-001'"
            ).fetchone()
            self.assertIsNotNone(author)
            self.assertTrue(all(author))

    def _verify_migration(self, conn: sqlite3.Connection) -> None:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        for _ in range(2):
            db.init_database_schema(conn)
            core_count = conn.execute(
                "SELECT COUNT(*) FROM pragma_table_list WHERE schema = 'main' AND type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchone()[0]
            self.assertEqual(core_count, 33)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM v_library_mini_papers_catalog").fetchone()[0],
                             conn.execute("SELECT COUNT(*) FROM internal_research_ledger WHERE is_active = 1").fetchone()[0])

    def test_artifact_publication_rolls_back_when_sqlite_commit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, closing(sqlite3.connect(":memory:", isolation_level=None)) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("CREATE TABLE parent(id INTEGER PRIMARY KEY)")
            conn.execute("CREATE TABLE child(id INTEGER REFERENCES parent(id) DEFERRABLE INITIALLY DEFERRED)")
            staging = Path(tmp) / "_staging" / "request"
            (staging / "code_snapshot").mkdir(parents=True)
            final = Path(tmp) / "Obs-001" / "code_snapshot"
            with self.assertRaises(sqlite3.IntegrityError):
                with publish_observation_in_tx(conn, staging) as publish:
                    self.assertEqual(publish("Obs-001"), (str(final), None))
                    conn.execute("INSERT INTO child VALUES (1)")
            self.assertFalse(final.exists())
            self.assertTrue((staging / "code_snapshot").exists())
            with publish_observation_in_tx(conn, staging) as publish:
                publish("Obs-001")
            self.assertTrue(final.is_dir())

    def test_observation_freezes_tools_and_handoff_continues_after_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            ws, db_path, node_id, _, worktree = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                wt = Path(worktree)
                tools = wt / "tools"
                tools.mkdir(exist_ok=True)
                (tools / "calc.py").write_text("VALUE = 111\n", encoding="utf-8")
                (tools / "__pycache__").mkdir()
                (tools / "__pycache__" / "calc.pyc").write_bytes(b"cache")
                obs = tool_run_isolated_eval(
                    conn, str(ws), "explorer", "explorer_v032", node_id=node_id, question_id="Q1",
                    instrument_id="inst_echo", artifact_rel_path="cand_a.py", tier="official",
                    linguistic_prediction="预期正值通过。",
                )
                self.assertTrue(obs["ok"], obs)
                obs_id = obs["data"]["obs_id"]
                self.assertEqual(obs_id, "Obs-001")
                row = conn.execute("SELECT * FROM observations WHERE obs_id = ?", (obs_id,)).fetchone()
                snapshot = Path(row["frozen_code_snapshot_path"])
                self.assertEqual(snapshot.parts[-2:], (obs_id, "code_snapshot"))
                self.assertEqual((snapshot / "cand_a.py").read_bytes(), (wt / "cand_a.py").read_bytes())
                (tools / "plot_debug.py").write_text("# 后续分析\n", encoding="utf-8")
                (tools / "calc.py").write_text("VALUE = 222\n", encoding="utf-8")
                self.assertEqual((snapshot / "tools" / "calc.py").read_text(encoding="utf-8"), "VALUE = 111\n")
                self.assertFalse((snapshot / "tools" / "__pycache__").exists())
                (wt / "papers" / "pos_lemma").mkdir(parents=True, exist_ok=True)
                (wt / "papers" / "pos_lemma" / "paper.md").write_text(
                    "# 正值引理\n\n通过官方评测观测验证了当前候选脚本满足正值性质，适用范围限于此标准测试用例。\n",
                    encoding="utf-8",
                )
                result = tool_submit_node_handoff(
                    conn, str(ws), "lineage_companion", "comp_v032", node_id, row["branch_id"], "Q1",
                    about_md="实测验证候选构造满足正值性质并提交可复现论文胶囊。",
                    topics=["positivity-lemma", "official-eval"],
                    readme_md="本代通过正式评测观测验证了候选脚本的正值输出性质，明确记录了当前输入边界条件、已知未覆区间与后续推广方向，整理为自包含微型论文目录 papers/pos_lemma 异步送审并继续向下一代推进。",
                    evidence_grade="MEASURED",
                    obs_ids=[obs_id], candidate_rel_path="cand_a.py",
                    tree_next_action="CONTINUE",
                    proposed_frontier_leads=[{"lead_kind": "EXTEND", "anchor_node_id": node_id, "goal_md": "继续核验剩余参数边界", "priority": 100}],
                    manuscript_submissions=[{
                        "title": "正值引理", "paper_dir": "papers/pos_lemma",
                        "bound_obs_ids": [obs_id], "declared_citations": [], "tags": [],
                    }],
                )
                self.assertTrue(result["ok"], result)
                review = conn.execute("SELECT * FROM review_queue WHERE source_node_id = ?", (node_id,)).fetchone()
                self.assertEqual((review["source_type"], review["non_blocking"]), ("SNAPSHOT_MANUSCRIPT", 1))
                next_node = conn.execute("SELECT * FROM lineage_nodes WHERE parent_node_id = ?", (node_id,)).fetchone()
                self.assertEqual((next_node["generation"], next_node["node_status"]),
                                 (2, "EXPLORING"))

    def test_calibration_closes_only_named_tickets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            ws, db_path, _, _, _ = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                with db.rw_immediate_tx(conn):
                    conn.executemany(
                        """INSERT INTO works_engineering_queue(ticket_id, question_id, ticket_type, instrument_id, created_at, updated_at)
                           VALUES (?, 'Q1', 'INSTRUMENT_ERROR', 'inst_echo', 'now', 'now')""",
                        [("named",), ("unnamed",)],
                    )
                upgraded = tool_upgrade_instrument_with_calibration(
                    conn, str(ws), "works_engineer", "works_v032", "Q1", "inst_echo",
                    "evaluators/echo_inst.py", "evaluators/_hidden_calibrations/cal.json",
                    resolved_ticket_ids=["named"], upgrade_summary_md="校准复核通过",
                )
                self.assertTrue(upgraded["ok"], upgraded)
                tickets = conn.execute(
                    "SELECT status, resolution_note, resolved_by_version FROM works_engineering_queue ORDER BY ticket_id"
                ).fetchall()
                self.assertEqual([tuple(row) for row in tickets], [
                    ("RESOLVED", "[Instrument v2 校准通过自动结案] 校准复核通过", 2), ("OPEN", "", None),
                ])

    def test_stage1_scoring_lock_duplicate_and_marginal_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            _, db_path, node_id, _, _ = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                with db.rw_immediate_tx(conn):
                    conn.executemany(
                        """
                        INSERT INTO review_queue(review_id, question_id, source_node_id, source_type,
                            proposer_session_id, created_at, updated_at)
                        VALUES (?, 'Q1', ?, ?, 'author', 'now', 'now')
                        """,
                        [(rid, node_id, kind) for rid, kind in (
                            ("duplicate", "SNAPSHOT_MANUSCRIPT"), ("marginal", "SNAPSHOT_MANUSCRIPT"),
                            ("shorter", "SNAPSHOT_MANUSCRIPT"), ("second-marginal", "SNAPSHOT_MANUSCRIPT"),
                            ("composite", "COMPOSITE_FULL_GOAL"),
                        )],
                    )
                with self.assertRaisesRegex(sqlite3.IntegrityError, "L3_REQUIRES_MATCHING_VERIFIED_REVIEW"):
                    with db.rw_immediate_tx(conn):
                        conn.execute(
                            """
                            INSERT INTO internal_research_ledger(entry_id, question_id, ledger_type, title,
                                abstract_md, body_proof_or_code_md, verified_review_id, goal_coverage, created_at)
                            VALUES ('forged','Q1','L3_VERIFIED','题','摘要','证明','composite','FULL_GOAL','now')
                            """
                        )
                ledger = [{"claim": "局部性质", "evidence_location_and_quote": "独立复算结果", "is_verified": True}]
                with self.assertRaisesRegex(db.FailClosedError, "rigor_score"):
                    tool_submit_stage1_blind_ledger(conn, "library_verifier", "reader", "duplicate", "Q1", ledger, "PASS", 6)
                for rid in ("duplicate", "marginal", "shorter", "second-marginal"):
                    tool_submit_stage1_blind_ledger(conn, "library_verifier", "reader", rid, "Q1", ledger, "PASS", 8)
                with self.assertRaisesRegex(sqlite3.IntegrityError, "STAGE1_LEDGER_IMMUTABLE"):
                    with db.rw_immediate_tx(conn):
                        conn.execute("UPDATE review_queue SET rigor_score = 9 WHERE review_id = 'marginal'")
                duplicate = tool_submit_stage2_unblind_verdict(
                    conn, "library_verifier", "reader", "duplicate", "REJECT_DUPLICATE",
                    is_equivalent_reduction=True, cross_draft_comparison_notes="与馆藏已有命题本质等价且无新机制增量。",
                )
                self.assertEqual(duplicate["data"]["review_status"], "CLOSED_DUPLICATE")
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM internal_research_ledger").fetchone()[0], 0)
                # v0.4 增量局部推进改走 VERIFIED_IN_TREE（不写入 L3、回写源节点徽章）
                marginal = tool_submit_stage2_unblind_verdict(
                    conn, "library_verifier", "reader", "marginal", "VERIFIED_IN_TREE",
                    novelty_score=5, significance_score=5,
                    reviewer_comment_md="局限于已核查的退化条件，属本树常规推进。",
                )
                self.assertEqual(marginal["data"]["review_status"], "CLOSED_TREE_VERIFIED")
                self.assertEqual(int(conn.execute("SELECT tree_verified FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()[0]), 1)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM internal_research_ledger").fetchone()[0], 0)
                with db.rw_immediate_tx(conn):
                    conn.execute("UPDATE subproblem_runtime_state SET completed_nodes_since_last_l3 = 6 WHERE question_id = 'Q1'")
                snap = schedule_control_plane_snapshot(conn)
                self.assertEqual(snap["subproblem_states"]["Q1"]["streetlight_warning"], "STREETLIGHT_WARNING")
                self.assertEqual(build_wave_hard_ledger(conn, "Q1")["streetlight_warning"], "STREETLIGHT_WARNING")
                shorter = tool_submit_stage2_unblind_verdict(
                    conn, "library_verifier", "reader", "shorter", "ACCEPT", l3_entry_kind="POS_THEOREM",
                    goal_coverage="EQUIVALENT_REDUCTION", novelty_score=8, significance_score=8, title="等价精简",
                    abstract_md="明确记录同一等价命题的新证明及等价关系。" * 4, exact_verified_scope_md="既有条件",
                    reviewer_comment_md="核查了两条证明的步骤数量",
                    is_equivalent_reduction=True, cross_draft_comparison_notes="证明从 50 步减为 40 步，给出显著简洁的新机理。",
                )
                self.assertTrue(shorter["data"]["created_l3_id"])
                self.assertEqual(conn.execute("SELECT review_status FROM review_queue WHERE review_id = 'shorter'").fetchone()[0],
                                 "CLOSED_ACCEPTED")
                self.assertIsNone(build_wave_hard_ledger(conn, "Q1")["streetlight_warning"])

    def test_internal_survey_outbox_quota_and_citations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            ws, db_path, node_id, _, _ = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                session_id = f"gw-exp-{node_id}"
                query = "汇总本题现有可复核的正值正式评测记录"
                with self.assertRaisesRegex(db.FailClosedError, "37%"):
                    tool_request_internal_survey(conn, "explorer", session_id, "Q1", query)
                with db.rw_immediate_tx(conn):
                    conn.execute("UPDATE lineage_nodes SET first_reflection_unlocked = 1 WHERE node_id = ?", (node_id,))
                obs = tool_run_isolated_eval(
                    conn, str(ws), "explorer", session_id, node_id=node_id, question_id="Q1",
                    instrument_id="inst_echo", artifact_rel_path="cand_a.py", tier="official",
                    linguistic_prediction="预期正值通过。",
                )
                obs_id = obs["data"]["obs_id"]
                req = tool_request_internal_survey(conn, "explorer", session_id, "Q1", query)["data"]
                self.assertEqual(req, tool_request_internal_survey(conn, "explorer", session_id, "Q1", query)["data"])
                req_id = req["survey_req_id"]
                claimed = claim_runtime_effects(conn, owner_instance_id="host", kinds=["RUN_INTERNAL_SURVEY"])["claimed"]
                self.assertEqual(claimed[0]["survey_status"], "RUNNING")
                task = tool_get_internal_survey_task(conn, "library_chronicler", "survey", req_id)["data"]
                self.assertEqual((task["query_md"], task["observations"][0]["obs_id"]), (query, obs_id))
                report = (
                    f"## 实测证据汇总\n\n"
                    f"| 编号 | 核心观测结论 |\n"
                    f"| --- | --- |\n"
                    f"| [{obs_id}] | 输入条件与正值输出均已通过复核 |\n\n"
                    f"综合来看，[{obs_id}] " + "该正式观测记录了输入条件和正值输出，适用范围限于此评测用例。\n"
                    + "本段跨行继续汇总边界条件与未覆盖假设。" * 45
                )
                with self.assertRaisesRegex(db.FailClosedError, "路线指令"):
                    tool_publish_internal_survey_report(
                        conn, "library_chronicler", "survey", req_id, report + "建议你放弃现有路线", [], [obs_id],
                    )
                with db.rw_immediate_tx(conn):
                    conn.execute(
                        """
                        INSERT INTO external_literature_cards(
                            ref_id, question_id, title, abstract_md, exact_preconditions_md,
                            formulas_or_operators_md, read_depth, support_scope, source_citation, created_at
                        ) VALUES ('R021','Q2','跨题引文',?,'Q2 前提','','abstract_only','BACKGROUND_REFERENCE','公开摘要','now')
                        """,
                        ("该公开摘要只记录了第二道子题的一个研究背景。" * 4,),
                    )
                with self.assertRaisesRegex(db.FailClosedError, "超出子题"):
                    tool_publish_internal_survey_report(conn, "library_chronicler", "survey", req_id,
                                                       report + " [R021]", ["R021"], [obs_id])
                tool_publish_internal_survey_report(conn, "library_chronicler", "survey", req_id, report, [], [obs_id])
                complete_runtime_effect(conn, seq=claimed[0]["seq"], owner_instance_id="host")
                result = tool_get_internal_survey_report(conn, "explorer", session_id, req_id)["data"]
                self.assertEqual((result["status"], result["cited_obs_ids"]), ("FULFILLED", [obs_id]))
                tool_request_internal_survey(conn, "explorer", session_id, "Q1", "继续对照本题其他实验与同题既有成果")
                with self.assertRaisesRegex(db.FailClosedError, "配额"):
                    tool_request_internal_survey(conn, "explorer", session_id, "Q1", "第三次检查同题的输入条件与限定范围")

    def test_wave_releases_full_quota_before_synthesis_and_salvages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            ws, db_path, primary, _, _ = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                for branch in ("donor", "old"):
                    wt = ws / "worktrees" / branch
                    wt.mkdir()
                    (wt / "candidate.py").write_text("x = 1\n", encoding="utf-8")
                with db.rw_immediate_tx(conn):
                    conn.executemany(
                        """
                        INSERT INTO method_families(family_id,question_id,mechanism_signature,orthogonal_contrast,slot_quota,protection_waves_left,created_at)
                        VALUES (?,'Q1',?,?,1,0,'now')
                        """,
                        [("fam_b", "副供体构造", "正交基"), ("fam_old", "待归档旧路线", "已过时正交基")],
                    )
                    conn.executemany(
                        """
                        INSERT INTO lineage_nodes(node_id,question_id,branch_id,family_id,generation,
                            node_status,worktree_abs_path,about_md,topics_json,readme_md,
                            briefing_sealed_at,protection_generations_left,created_at,updated_at)
                        VALUES (?, 'Q1', ?, ?, 1, 'EXPLORING', ?, '机制摘要覆盖可独立核验的局部引理。', '["donor-lemma"]', '可独立核验的局部引理', 'now', 0, 'now', 'now')
                        """,
                        [("donor", "donor", "fam_b", str(ws / "worktrees" / "donor")),
                         ("old", "old", "fam_old", str(ws / "worktrees" / "old"))],
                    )
                    conn.execute("UPDATE lineage_nodes SET briefing_sealed_at = 'now', node_status = 'SEALED' WHERE node_id IN (?, 'donor')", (primary,))
                    conn.execute("UPDATE parse0_contract SET autonomy_mode = 'WAVE_CONFIRM'")
                    conn.execute(
                        "INSERT INTO operator_runtime_slots(node_id,owner_id,launch_id,started_at) VALUES ('old','host','lease','now')"
                    )
                conference = check_and_open_wave_conference(conn, question_id="Q1", force=True, human_agenda_md="核查前提接口")
                cid = conference["conference_id"]
                agenda = json.loads(conn.execute("SELECT agenda_json FROM wave_conferences").fetchone()[0])
                self.assertEqual((len(agenda["questions"]), agenda["human_agenda_md"]), (3, "核查前提接口"))
                for nid in (primary, "donor", "old"):
                    append_conference_statement(conn, conference_id=cid, node_id=nid, round_no=1,
                                                statement_md="说明本脉确证的证据底座以及适用域和失效边界。",
                                                unverified_ideas=["尚待验真的局部算子"])
                with self.assertRaisesRegex(db.FailClosedError, "target_node_ids"):
                    append_conference_statement(conn, conference_id=cid, node_id=primary, round_no=2,
                                                statement_md="给出明确的适用域、接口前提与边界核对建议。",
                                                speech_act="CRITIQUE_SEAM")
                append_conference_statement(conn, conference_id=cid, node_id=primary, round_no=2,
                                            statement_md="给出明确的适用域、接口前提与边界核对建议。",
                                            speech_act="CRITIQUE_SEAM", target_node_ids=["donor"])
                append_conference_statement(conn, conference_id=cid, node_id="donor", round_no=2,
                                            statement_md="同意与主供体开展接口边界核对，并补充提供副供体退化边界条件。",
                                            speech_act="CONFIRM_TAKEAWAY", target_node_ids=[primary])
                append_conference_statement(conn, conference_id=cid, node_id="old", round_no=2,
                                            statement_md="旧脉核心局部引理已整理完毕，可供归档抢救。",
                                            speech_act="CONFIRM_TAKEAWAY", target_node_ids=[primary])
                tool_moderate_conference_round(
                    conn, "conference_chair", "chair_v032", cid,
                    decision="CONVERGE_TO_COMMUNIQUE",
                    minutes_md="本轮两派就接口边界与退化前提达成清晰共识，拟收敛进入公报裁决阶段。",
                )
                actions = [
                    {"type": "ARCHIVE_FAMILY", "family_id": "fam_old", "reason_md": "该旧树核心已封存", "salvage_audit": True},
                    {"type": "SPAWN_SYNTHESIS", "primary_node_id": primary, "secondary_node_id": "donor",
                     "mechanism_signature": "双供体合体学派", "orthogonal_contrast": "融合主副供体构造",
                     "synthesis_goal_md": "核查两条路线最关键的退化边界接口", "slot_quota": 1},
                ]
                pending = submit_wave_verdict_decision(
                    conn, workspace_root=str(ws), conference_id=cid,
                    verdict_payload={"actions": actions, "rationale_md": "归档旧树并开启双供体合体新树"},
                    rationale_md="归档旧树并开启双供体合体新树",
                )
                execution = approve_control_proposal(conn, workspace_root=str(ws), proposal_id=pending["proposal_id"])["execution"]
                self.assertEqual([item["action"] for item in execution["executed"]], ["ARCHIVE_FAMILY", "SPAWN_SYNTHESIS"])
                self.assertEqual(conn.execute("SELECT control_state FROM lineage_nodes WHERE node_id = 'old'").fetchone()[0], "DRAIN_AFTER_TURN")
                branch = conn.execute("SELECT * FROM lineage_nodes WHERE branch_kind = 'SYNTHESIS'").fetchone()
                self.assertIsNotNone(branch)
                idx_md = Path(branch["worktree_abs_path"]) / ".greatwall_donors" / "DONOR_INDEX.md"
                self.assertTrue(idx_md.is_file(), "合体树必须生成 .greatwall_donors/DONOR_INDEX.md")
                self.assertIn("donor", idx_md.read_text(encoding="utf-8"))

    def test_composite_and_saturated_convergence_unlock_next_question(self) -> None:
        for mode in ("CONVERGE_FULL_COMPOSITE", "CONVERGE_SATURATED"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
                ws, db_path, node_id, _, _ = _setup_eval_workspace(tmp)
                with closing(db.open_rw_connection(db_path)) as conn:
                    with db.rw_immediate_tx(conn):
                        conn.execute("UPDATE parse0_contract SET question_order_json = '[\"Q1\",\"Q2\"]', subquestions_json = '[\"Q1\",\"Q2\"]', autonomy_mode = 'AUTOPILOT'")
                        conn.execute("INSERT INTO subproblem_runtime_state(question_id, updated_at) VALUES ('Q2','now')")
                        conn.execute("UPDATE subproblem_runtime_state SET min_commitment_sec=60, started_at='2020-01-01T00:00:00Z' WHERE question_id='Q1'")
                    self.assertFalse(get_question_order_status(conn)["Q2"]["unlocked"])
                    ids = []
                    ledger = [{"claim": "子域完备", "evidence_location_and_quote": "独立核查材料", "is_verified": True}]
                    if mode == "CONVERGE_FULL_COMPOSITE":
                        for index in range(2):
                            rid = f"piece{index}"
                            with db.rw_immediate_tx(conn):
                                conn.execute(
                                    """
                                    INSERT INTO review_queue(review_id, question_id, source_node_id, source_type,
                                        proposer_session_id, column_a_snapshot_md, created_at, updated_at)
                                    VALUES (?, 'Q1', ?, 'SNAPSHOT_MANUSCRIPT', 'author', '证明正文', 'now','now')
                                    """, (rid, node_id),
                                )
                            tool_submit_stage1_blind_ledger(conn, "library_verifier", "reader", rid, "Q1", ledger, "PASS", 8)
                            entry = tool_submit_stage2_unblind_verdict(
                                conn, "library_verifier", "reader", rid, "ACCEPT", l3_entry_kind="POS_THEOREM",
                                goal_coverage="PARTIAL_OR_LEMMA", novelty_score=8, significance_score=8, title=f"互补片段 {index}",
                                abstract_md="独立证据验证其各自覆盖子域与边界。" * 4, exact_verified_scope_md=f"子域 {index}",
                            )["data"]["created_l3_id"]
                            ids.append(entry)
                    cid = check_and_open_wave_conference(conn, question_id="Q1", force=True)["conference_id"]
                    action = {"action_type": "CONVERGE_SUBPROBLEM", "convergence_mode": mode,
                              "rationale_md": "已完成子题目标核对", "composite_entry_ids": ids}
                    applied = submit_wave_verdict_decision(conn, workspace_root=str(ws), conference_id=cid,
                                                           verdict_payload={"actions": [action], "rationale_md": "收敛"}, rationale_md="收敛")
                    if mode == "CONVERGE_FULL_COMPOSITE":
                        self.assertFalse(get_question_order_status(conn)["Q2"]["unlocked"])
                        rid = applied["executed"][0]["review_id"]
                        tool_submit_stage1_blind_ledger(conn, "library_verifier", "reader", rid, "Q1", ledger, "PASS", 9)
                        pack = tool_get_unblinded_manuscript_and_peers(conn, str(ws), "library_verifier", "reader", rid)["data"]
                        self.assertEqual([entry["entry_id"] for entry in pack["composite_entries_full"]], ids)
                        result = tool_submit_stage2_unblind_verdict(
                            conn, "library_verifier", "reader", rid, "ACCEPT", l3_entry_kind="POS_THEOREM",
                            goal_coverage="FULL_GOAL", title="组合完备总成",
                            abstract_md="两个互补子域并集覆盖所有题面完成判据。" * 4,
                            exact_verified_scope_md="题面完整适用域", novelty_score=8, significance_score=9,
                        )
                        total = conn.execute("SELECT cited_entries_json FROM internal_research_ledger WHERE entry_id = ?",
                                             (result["data"]["created_l3_id"],)).fetchone()
                        self.assertEqual(json.loads(total[0]), ids)
                    state = conn.execute("SELECT dispatch_state FROM subproblem_runtime_state WHERE question_id='Q1'").fetchone()[0]
                    self.assertEqual(state, "STOPPED_SOLVED" if ids else "PAUSED_SATURATED")
                    self.assertTrue(get_question_order_status(conn)["Q2"]["unlocked"])

    def test_reflection_category_11_and_holiday_bet_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            ws, db_path, node_id, _, _ = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                with db.rw_immediate_tx(conn):
                    conn.execute("UPDATE lineage_nodes SET pressure_tokens=187200 WHERE node_id=?", (node_id,))
                with self.assertRaisesRegex(db.FailClosedError, "入口"):
                    begin_context_holiday(conn, node_id, 0.52)
                tool_record_reflection_and_unlock_pull(
                    conn, "lineage_companion", "comp", node_id, ["S09_CULTIVATING_RESEARCH_TASTE"],
                    [{"question": "当前研究方向是否真正承重？", "answer": "研究证据" * 125}], "SUFFICIENT_EVIDENCE",
                )
                start = begin_context_holiday(conn, node_id, 0.52)
                self.assertFalse(start["holiday_completed"])
                self.assertEqual(advance_context_holiday(conn, node_id, 1)["turns_completed"], 1)
                self.assertEqual(begin_context_holiday(conn, node_id, 0.52)["turns_completed"], 1)
                response = tool_submit_holiday_bet(
                    conn, "explorer", "exp", node_id, "观察边界上的反常变化并连接到单参数阈值类比。" * 2,
                    "保持其他条件不变时阈值两侧应呈现不同的可复测结果。" * 2,
                    "对阈值的两侧执行配对实验，若结果分布相同即证伪。" * 2,
                )
                self.assertTrue(response["data"]["holiday_completed"])
                self.assertTrue(advance_context_holiday(conn, node_id, 2)["holiday_completed"])
                node = conn.execute("SELECT branch_id FROM lineage_nodes WHERE node_id=?", (node_id,)).fetchone()
                tool_submit_node_handoff(
                    conn, str(ws), "lineage_companion", "comp", node_id, node["branch_id"], "Q1",
                    about_md="完成独立构造并按客观状态登记 52% 夜科学赌注结果。",
                    topics=["night-science-bet", "threshold-analogy"],
                    readme_md="现有独立构造已与题面核心边界对齐，并完整记录了 52% 夜科学暂停编程期间形成的单参数阈值反常类比假设；本代尚余配对对照实验留待下代推进验证，现按 UNTESTED 如实核销入库。",
                    evidence_grade="ARTIFACT_ONLY",
                    tree_next_action="CONCLUDE",
                    holiday_bet_outcome={"outcome": "UNTESTED", "note_md": "尚未完成配对实验"},
                )
                saved = conn.execute("SELECT holiday_bet_json FROM lineage_nodes WHERE node_id=?", (node_id,)).fetchone()
                self.assertEqual(json.loads(saved[0])["outcome"], "UNTESTED")

    def test_holiday_two_turn_timeout_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            _, db_path, node_id, _, _ = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                with db.rw_immediate_tx(conn):
                    conn.execute("UPDATE lineage_nodes SET pressure_tokens=187200, first_reflection_unlocked=1 WHERE node_id=?", (node_id,))
                begin_context_holiday(conn, node_id, 0.52)
                self.assertFalse(advance_context_holiday(conn, node_id, 1)["holiday_completed"])
                result = advance_context_holiday(conn, node_id, 2)
                self.assertEqual(result, {"holiday_completed": True, "turns_completed": 2, "outcome": "SKIPPED_TIMEOUT"})
                self.assertTrue(begin_context_holiday(conn, node_id, 0.52)["holiday_completed"])

    def test_holiday_prompt_random_and_avoids_branch_repeats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            _, db_path, node_id, _, _ = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                with db.rw_immediate_tx(conn):
                    conn.execute(
                        "UPDATE lineage_nodes SET pressure_tokens=187200, first_reflection_unlocked=1 WHERE node_id=?",
                        (node_id,),
                    )
                with patch("core_python.mcp_server.control_plane.context_holiday.random.choice") as mock_choice:
                    mock_choice.side_effect = lambda seq: seq[-1]
                    first = begin_context_holiday(conn, node_id, 0.52)
                    self.assertIn(first["holiday_prompt_id"], mock_choice.call_args[0][0])
                    # 同节点重复调用幂等返回已选卡片，不重新抽卡
                    self.assertEqual(begin_context_holiday(conn, node_id, 0.52)["holiday_prompt_id"], first["holiday_prompt_id"])
                    self.assertEqual(mock_choice.call_count, 1)

    def test_handoff_async_submission_spawns_next_generation_non_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            ws, db_path, node_id, _, wt_str = _setup_eval_workspace(tmp)
            wt = Path(wt_str)
            (wt / "papers" / "main_lemma").mkdir(parents=True, exist_ok=True)
            (wt / "papers" / "main_lemma" / "paper.md").write_text(
                "# 阶段主引理\n\n在标准约束域内给出了紧致上界与可复现验证脚本，完整覆盖主命题前提条件。\n",
                encoding="utf-8",
            )
            with closing(db.open_rw_connection(db_path)) as conn:
                branch_id = conn.execute("SELECT branch_id FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()["branch_id"]
                res = tool_submit_node_handoff(
                    conn, str(ws), "lineage_companion", "comp", node_id, branch_id, "Q1",
                    about_md="完成独立阶段构造并异步投递论文胶囊同时派生后继代。",
                    topics=["upper-bound", "async-submission"],
                    readme_md="完整阶段推导与可运行校验脚本已就绪，核心不等式已通过验证。本代同步把成熟引理目录 papers/main_lemma 异步送交空白沙箱盲审，同时向本树前沿池提交下一代拓展方向。",
                    evidence_grade="ARTIFACT_ONLY",
                    candidate_rel_path="cand_a.py",
                    tree_next_action="CONTINUE",
                    proposed_frontier_leads=[{"lead_kind": "EXTEND", "anchor_node_id": node_id, "goal_md": "下一代先在边界处补充对照组实验", "priority": 100}],
                    manuscript_submissions=[{
                        "title": "阶段主引理",
                        "paper_dir": "papers/main_lemma",
                        "bound_obs_ids": [],
                        "declared_citations": [],
                        "tags": ["上界"],
                    }],
                )["data"]
                self.assertEqual(len(res["created_review_ids"]), 1)
                reviews = conn.execute("SELECT source_type, non_blocking FROM review_queue WHERE source_node_id = ?", (node_id,)).fetchall()
                self.assertEqual([(r["source_type"], r["non_blocking"]) for r in reviews], [("SNAPSHOT_MANUSCRIPT", 1)])
                self.assertEqual(res["node_status"], "SEALED")
                next_node = conn.execute("SELECT node_status FROM lineage_nodes WHERE parent_node_id = ?", (node_id,)).fetchone()
                self.assertEqual(next_node["node_status"], "EXPLORING")

    def test_wave_conference_includes_recently_sealed_branches_and_supports_followup_round(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            ws, db_path, primary, _, _ = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                wt_b = ws / "worktrees" / "branch_b"
                wt_b.mkdir()
                (wt_b / "candidate.py").write_text("x = 2\n", encoding="utf-8")
                with db.rw_immediate_tx(conn):
                    conn.execute(
                        "INSERT INTO method_families(family_id,question_id,mechanism_signature,orthogonal_contrast,created_at) VALUES ('fam_b','Q1','谱分解','正交基','now')"
                    )
                    conn.execute(
                        """
                        INSERT INTO lineage_nodes(node_id,question_id,branch_id,family_id,generation,
                            node_status,worktree_abs_path,about_md,topics_json,readme_md,
                            briefing_sealed_at,protection_generations_left,created_at,updated_at)
                        VALUES ('node_b','Q1','branch_b','fam_b',1,'SEALED',?,'谱分解构造与实证结果验证。','["spectral"]','独立封存实证结果','2026-11-28T10:00:00Z',0,'2026-11-28T09:00:00Z','2026-11-28T10:00:00Z')
                        """,
                        (str(wt_b),),
                    )
                    conn.execute(
                        "UPDATE lineage_nodes SET node_status='SEALED', briefing_sealed_at='2026-11-28T10:05:00Z' WHERE node_id=?",
                        (primary,),
                    )
                conf = check_and_open_wave_conference(conn, question_id="Q1", force=True, discussion_rounds=3)
                self.assertEqual(conf["status"], "ROUND_1_OPEN_POSTS")
                self.assertEqual(conf["participant_count"], 2)
                self.assertEqual(conf["discussion_rounds"], 3)
                cid = conf["conference_id"]
                for nid in (primary, "node_b"):
                    append_conference_statement(
                        conn, conference_id=cid, node_id=nid, round_no=1,
                        statement_md="列出本分支实测证据底座与适用范围以及尚未验证的假设。",
                    )
                append_conference_statement(
                    conn, conference_id=cid, node_id=primary, round_no=2,
                    statement_md="指出对方谱分解假设在退化边界处存在接口缝隙。",
                    speech_act="CRITIQUE_SEAM", target_node_ids=["node_b"],
                )
                append_conference_statement(
                    conn, conference_id=cid, node_id="node_b", round_no=2,
                    statement_md="回应主派关于退化边界的质疑并提出对照补充方案。",
                    speech_act="CONFIRM_TAKEAWAY", target_node_ids=[primary],
                )
                # 主持人定向点名第 3 轮追辩 -> node_b 答辩 -> 收敛进入 ADJUDICATING
                tool_moderate_conference_round(
                    conn, "conference_chair", "chair", cid,
                    decision="CONTINUE_DEBATE", target_node_ids=["node_b"],
                    focus_md="请 node_b 明确给出退化边界处正则项的解析界与复现条件。",
                )
                append_conference_statement(
                    conn, conference_id=cid, node_id="node_b", round_no=3,
                    statement_md="确认退化边界问题并给出补充正则项的修补方案与定量上界。",
                    speech_act="CONFIRM_TAKEAWAY", target_node_ids=[primary],
                )
                tool_moderate_conference_round(
                    conn, "conference_chair", "chair", cid,
                    decision="CONVERGE_TO_COMMUNIQUE",
                    minutes_md="第 1 至 3 轮同行讨论与定向追辩完整纪要，记录了退化边界接口排雷与修补共识。",
                )
                takeaways = json.loads(conn.execute("SELECT peer_takeaways_json FROM wave_conferences WHERE conference_id=?", (cid,)).fetchone()[0])
                self.assertTrue(any(st["round"] == 3 for st in takeaways["node_b"]))

    def test_l2_failure_record_clears_entry_tier_and_wave_growth_uses_config_and_requires(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            ws, db_path, primary, _, _ = _setup_eval_workspace(tmp)
            with closing(db.open_rw_connection(db_path)) as conn:
                with db.rw_immediate_tx(conn):
                    conn.execute("UPDATE parse0_contract SET autonomy_mode = 'AUTOPILOT'")
                    conn.execute(
                        """
                        INSERT INTO review_queue(review_id, question_id, source_node_id, source_type,
                            proposer_session_id, column_a_snapshot_md, created_at, updated_at)
                        VALUES ('rev_l2_chk', 'Q1', ?, 'SNAPSHOT_MANUSCRIPT', 'author', '待审否定命题正文', 'now', 'now')
                        """,
                        (primary,),
                    )
                ledger = [{"claim": "反例证伪", "evidence_location_and_quote": "沙箱反例实测失败", "is_verified": False}]
                refuted = tool_submit_stage1_blind_ledger(
                    conn, "library_verifier", "reader", "rev_l2_chk", "Q1", ledger, "REFUTED", 3,
                    revision_or_refutation_reason="沙箱构造反例直接证伪主结论",
                    exact_refuted_scope_md="参数 k > 1 区域全部失效",
                )["data"]
                l2_row = conn.execute(
                    "SELECT entry_tier FROM internal_research_ledger WHERE entry_id = ?",
                    (refuted["created_l2_id"],),
                ).fetchone()
                self.assertEqual(l2_row["entry_tier"], "")

                cid = check_and_open_wave_conference(conn, question_id="Q1", force=True)["conference_id"]
                tool_publish_archive_map(
                    conn, "library_chronicler", "chronicler", "Q1",
                    archive_map_md="## Q1 客观馆藏生态地图\n\n当前馆藏已记录关键反例条目并明晰参数 k > 1 区域的失效边界；尚无覆盖全题域的 CORE L3 突破，建议在后续探索中参考该排雷边界开拓正交构造方法并补齐对照实证。",
                    cited_entry_ids=[refuted["created_l2_id"]],
                    trigger_reason="WAVE_CONFERENCE",
                )
                verdict = submit_wave_verdict_decision(
                    conn, workspace_root=str(ws), conference_id=cid,
                    verdict_payload={
                        "actions": [{
                            "type": "OPEN_NEW_TREE",
                            "family_id": "fam_req",
                            "mechanism_signature": "带前置依赖的新正交路线",
                            "orthogonal_contrast": "与 fam_a 底层算子互斥",
                            "slot_quota": 1,
                            "goal_md": "检验正交算子在 k<=1 区域的紧界",
                            "requires": ["OBS:inst_q1:PASS"],
                        }],
                        "rationale_md": "按配置保护期开新树并绑定前置观测依赖",
                    },
                    rationale_md="按配置保护期开新树并绑定前置观测依赖",
                )
                new_fam = verdict["executed"][0]["family_id"]
                lead_row = conn.execute(
                    "SELECT status, requires_json FROM tree_frontier_leads WHERE family_id = ? ORDER BY created_at DESC LIMIT 1",
                    (new_fam,),
                ).fetchone()
                self.assertIsNotNone(lead_row)
                self.assertEqual(lead_row["status"], "OPEN", "未满足 requires 前置观测时应留驻 OPEN 队列防偷跑")
                self.assertEqual(json.loads(lead_row["requires_json"]), ["OBS:inst_q1:PASS"])
