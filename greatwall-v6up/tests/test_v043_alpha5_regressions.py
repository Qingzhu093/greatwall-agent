"""GreatWall v0.4.3-alpha.5 核心升级全覆盖回归测试。

覆盖三大架构支柱与工程债清零：
1. 全院统一只读工作区 + 类 Git 两层视图（conference_chair 专属沙箱 Clone、参会伴随跨树只读 Clone、探索期物理单树锁不变、pull_lineage(tree) 移除置顶公理并展示 20 条 OPEN 池与待决夜科学）；
2. 双大区真自由研讨会（ACADEMIC 强制 2 轮 -> R3+ 免陪跑/被反驳唤醒/绝不掐断双人深辩 -> 拦截学术区直接公报 -> ADVANCE_TO_PORTFOLIO -> PORTFOLIO 强制 2 轮 -> 78% 保护阀安全交棒 -> ADJUDICATING）；
3. 11 类正交公报动作（PRUNE_BRANCH_TIP 零株连、SET_TREE_SLOTS 豁免退修叶与总预备队、MANAGE_FRONTIER_POOL、RESOLVE_HOLIDAY_BETS、有槽必有单守恒预检与结题豁免）；
4. 拔除单篇 FULL_GOAL 秒切 + 方案 ② 人类收敛硬审批门禁（AUTOPILOT 下强制 PENDING_HUMAN_APPROVAL）+ 人类批复后置 STOPPED_SOLVED 并解锁终局；
5. 0..2 按实排班 + 单树自然挖空仅休耕不归档 + 全树休耕等在途审稿落盘后自动开正常研讨会 + 弹性池 max(12, slot_quota*6)；
6. 叶子/总预备队 5 处修复 + worktree_inventory < 4KB 预算护栏 + heavy 档自由子目录保留与 10MB 超限路径提示 + 旧库 wave_conferences 热迁移。
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core_python.mcp_server.control_plane import (
    approve_control_proposal,
    check_and_open_wave_conference,
    evaluate_subproblem_locks,
    force_conference_section_to_moderation,
    lifecycle_ops,
    stage_conference_sandbox,
    submit_wave_verdict_decision,
)
from core_python.mcp_server.control_plane.scheduler_rules import (
    check_stage2_closure_gate_data,
    schedule_control_plane_snapshot,
)
from core_python.mcp_server.control_plane.tree_frontier import (
    add_frontier_lead,
    count_active_shovels_in_family,
    count_active_shovels_in_question,
    reconcile_tree_frontier_spawns,
)
from core_python.mcp_server.control_plane.wave_board_reader import compact_conference_participants
from core_python.mcp_server.control_plane.wave_ledger import build_wave_hard_ledger
from core_python.mcp_server.control_plane.worktree_inventory import summarize_worktree_inventory
from core_python.mcp_server.db.migrations_v043 import migrate_v043_schema
from core_python.mcp_server.db_schema import (
    FailClosedError,
    open_rw_connection,
    reset_initialized_db_cache,
    resolve_storage_paths,
    utc_now_iso,
)
from core_python.evaluators.isolated_runner import _freeze_obs_code_snapshot
from core_python.mcp_server.tools_companion import tool_save_spawn_guidance
from core_python.mcp_server.tools_companion_handoff import tool_submit_node_handoff
from core_python.mcp_server.tools_explorer_pull import tool_pull_lineage
from core_python.mcp_server.tools_library_entry_pull import tool_get_library_entry
from core_python.mcp_server.tools_library_roles import (
    tool_get_conference_dossier,
    tool_moderate_conference_round,
    tool_read_conference_posts,
    tool_submit_conference_statement,
)
from core_python.mcp_server.tools_verifier import tool_submit_stage1_triage_decision
from core_python.mcp_server.tools_verifier_stage2 import tool_submit_stage2_verify_verdict


def _make_sealed_node(
    conn: sqlite3.Connection,
    ws: Path,
    *,
    node_id: str,
    family_id: str,
    branch_id: str,
    question_id: str = "Q1",
    generation: int = 1,
    about_md: str = "本代确立核心机理与复现脚本。",
    readme_md: str = "# 节点微仓库\n\n核心代码与证明已落盘。\n",
    is_human_reserve: int = 0,
    is_revise_leaf: int = 0,
    node_status: str = "SEALED",
    holiday_bet: dict | None = None,
    extra_files: dict[str, str] | None = None,
) -> Path:
    now = utc_now_iso()
    wt = ws / "worktrees" / node_id
    wt.mkdir(parents=True, exist_ok=True)
    snap = Path(resolve_storage_paths(ws)["snapshots_dir"]) / node_id
    snap.mkdir(parents=True, exist_ok=True)
    (snap / "README.md").write_text(readme_md, encoding="utf-8")
    (wt / "README.md").write_text(readme_md, encoding="utf-8")
    for rel, content in (extra_files or {}).items():
        for root in (snap, wt):
            fp = root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
    conn.execute(
        """
        INSERT INTO lineage_nodes(
            node_id, question_id, family_id, branch_id, generation,
            companion_session_id, worktree_abs_path,
            node_status, control_state, about_md, topics_json, readme_md,
            evidence_grade, retained_snapshot_abs_path,
            holiday_bet_json, is_human_reserve, is_revise_leaf,
            briefing_sealed_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'AUTO_RUNNING', ?, '["spectral-bound"]', ?, 'ARTIFACT_ONLY', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            node_id,
            question_id,
            family_id,
            branch_id,
            generation,
            f"gw-comp-{node_id}",
            str(wt),
            node_status,
            about_md,
            readme_md,
            str(snap),
            json.dumps(holiday_bet or {}, ensure_ascii=False),
            int(is_human_reserve),
            int(is_revise_leaf),
            now if node_status == "SEALED" else None,
            now,
            now,
        ),
    )
    conn.commit()
    return wt


class TestV043Alpha5Regressions(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="gw_alpha5_", ignore_cleanup_errors=True)
        self.tmp_root = Path(self._tmp.name)
        self.ws = self.tmp_root / "ws"
        self.data_dir = self.tmp_root / "plugin_data"
        (self.ws / "problem_pack").mkdir(parents=True, exist_ok=True)
        (self.ws / "problem_pack" / "problem.md").write_text("# Alpha5 测试原题\n证明紧界并构造反例。\n", encoding="utf-8")
        self._old_env = os.environ.get("GREATWALL_DATA_DIR")
        os.environ["GREATWALL_DATA_DIR"] = str(self.data_dir)
        paths = resolve_storage_paths(str(self.ws), create_dirs=True)
        reset_initialized_db_cache(paths["db_path"])
        self.conn = open_rw_connection(paths["db_path"], init_schema=True, force_init=True)
        lifecycle_ops.init_parse0_contract(
            self.conn,
            goal_and_completion_md="验证 Alpha.5 全院统一视图、双大区研讨会与人类收敛门禁",
            subquestions=["Q1"],
            shared_inputs_rel_paths=["problem_pack"],
        )
        now = utc_now_iso()
        self.conn.execute(
            "UPDATE subproblem_runtime_state SET dispatch_state = 'DISPATCHING', max_active_branches = 4 WHERE question_id = 'Q1'"
        )
        for fid, sig, con in (
            ("fam_a", "谱几何特征值下界框架", "区别于组合局部搜索，从拉普拉斯谱隙推导全局下界"),
            ("fam_b", "凸对偶半定规划松弛", "区别于谱几何，直接构造对偶可行证书"),
            ("fam_c", "概率方法与随机极值构造", "区别于确定性松弛，通过概率集中性寻找构造反例"),
        ):
            self.conn.execute(
                """
                INSERT OR IGNORE INTO method_families(
                    family_id, question_id, mechanism_signature, orthogonal_contrast,
                    family_status, slot_quota, protection_waves_left, created_at
                ) VALUES (?, 'Q1', ?, ?, 'ACTIVE', 1, 0, ?)
                """,
                (fid, sig, con, now),
            )
        self.conn.commit()

    def tearDown(self) -> None:
        try:
            self.conn.close()
        finally:
            if self._old_env is None:
                os.environ.pop("GREATWALL_DATA_DIR", None)
            else:
                os.environ["GREATWALL_DATA_DIR"] = self._old_env
            self._tmp.cleanup()

    def test_1_unified_readonly_workspace_clone_and_explorer_isolation(self) -> None:
        """大柱 ①：主席专属只读沙箱 Clone、参会伴随跨树只读 Clone、探索期单树物理隔离不放松、tree 视图 20 条 OPEN + 夜科学且无置顶公理。"""
        _make_sealed_node(
            self.conn,
            self.ws,
            node_id="node_a1",
            family_id="fam_a",
            branch_id="fam_a:root",
            extra_files={"src/spectral_core.py": "def spectral_gap(): return 42\n"},
            holiday_bet={
                "testable_hypothesis_md": "当图围长 >= 6 时谱隙存在紧下界 2*sqrt(d-1)",
                "falsification_experiment_md": "构造 6-正则高围长图对比特征值",
                "outcome": "UNTESTED",
            },
        )
        wt_b1 = _make_sealed_node(
            self.conn,
            self.ws,
            node_id="node_b1",
            family_id="fam_b",
            branch_id="fam_b:root",
            extra_files={"sdp/dual_cert.py": "def dual_obj(): return 3.14159\n"},
        )
        # 在 fam_a 写入 14 条 OPEN 前沿单（超过旧 LIMIT 5）
        for i in range(14):
            add_frontier_lead(
                self.conn,
                question_id="Q1",
                family_id="fam_a",
                goal_md=f"谱隙高阶收紧任务 #{i + 1:02d}：核验不同正则度边界",
                lead_kind="EXTEND",
                created_by_source="companion",
                anchor_node_id="node_a1",
                priority=50 + i,
            )

        # 写一条公开 CORE L3 胶囊供主席与参会伴随 Clone（满足 L3_REQUIRES_MATCHING_VERIFIED_REVIEW 触发器）
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT INTO review_queue(
                review_id, question_id, source_node_id, source_type, proposer_session_id,
                review_status, spec_revision, stage1_ledger_json, stage1_locked_at,
                final_locked_at, final_verdict, rigor_score, created_at, updated_at
            ) VALUES ('rev_l3_1', 'Q1', 'node_a1', 'LEVEL1_MANUSCRIPT', 'gw-comp-node_a1', 'CLOSED_ACCEPTED', 0, '[]', ?, ?, 'ACCEPT', 8, ?, ?)
            """,
            (now, now, now, now),
        )
        self.conn.execute(
            """
            INSERT INTO internal_research_ledger(
                entry_id, question_id, ledger_type, entry_tier, l3_entry_kind, goal_coverage,
                verified_spec_revision, rigor_score, title, abstract_md, exact_verified_scope_md,
                body_proof_or_code_md, verified_review_id, is_active, created_at
            ) VALUES (
                'L3-001', 'Q1', 'L3_VERIFIED', 'CORE', 'POS_THEOREM', 'PARTIAL_OR_LEMMA',
                0, 8, '谱隙局部下界引理', '已验证正则图局部谱隙下界。', 'd>=3 有限图',
                '# L3-001 完整证明\n严格证得谱隙下界。\n', 'rev_l3_1', 1, ?
            )
            """,
            (now,),
        )
        self.conn.commit()

        # 建会并装配主席专属只读沙箱
        conf = check_and_open_wave_conference(
            self.conn, question_id="Q1", force=True, conference_mode="legacy_chair"
        )
        assert conf is not None
        cid = conf["conference_id"]
        sb_info = stage_conference_sandbox(self.conn, workspace_root=str(self.ws), conference_id=cid)
        chair_sb = Path(sb_info["sandbox_abs_path"])
        self.assertTrue((chair_sb / "inputs" / "problem_pack" / "problem.md").is_file())

        # 1) 主席跨树 pull_lineage(mode="tree")：无置顶公理、展示 >= 14 条 OPEN 工单与待决夜科学
        t_res = tool_pull_lineage(
            self.conn,
            str(self.ws),
            "conference_chair",
            f"gw-chair-{cid}",
            node_id="",
            conference_id=cid,
            mode="tree",
            family_id="fam_a",
        )
        tree_md = t_res["data"]["tree_markdown"]
        self.assertNotIn("Pinned Axioms", tree_md)
        self.assertNotIn("置顶公理", tree_md)
        self.assertIn("谱隙高阶收紧任务 #14", tree_md)
        self.assertIn("图围长 >= 6", tree_md)

        # 2) 主席跨树 pull_lineage(mode="checkout") + get_library_entry 落盘专属沙箱只读副本
        co_chair = tool_pull_lineage(
            self.conn,
            str(self.ws),
            "conference_chair",
            f"gw-chair-{cid}",
            node_id="",
            conference_id=cid,
            mode="checkout",
            target_node_id="node_a1",
        )
        self.assertTrue(co_chair["data"]["conference_readonly"])
        self.assertFalse(co_chair["data"]["local_writable"])
        donor_py = chair_sb / co_chair["data"]["mount_dir_rel"] / "src" / "spectral_core.py"
        self.assertTrue(donor_py.is_file())
        self.assertIn("spectral_gap", donor_py.read_text(encoding="utf-8"))

        lib_chair = tool_get_library_entry(
            self.conn,
            "conference_chair",
            f"gw-chair-{cid}",
            entry_id="L3-001",
            conference_id=cid,
            workspace_root=str(self.ws),
        )
        self.assertEqual(lib_chair["data"]["view_mode"], "DISK_CLONE")
        self.assertTrue((chair_sb / ".greatwall_library" / "L3-001").is_dir())

        # 3) 参会态封存探索者（fam_b 的 node_b1）传 conference_id 可跨树只读 Clone fam_a 的 node_a1 与 L3-001；
        #    同时验证已物理退役参会权的 lineage_companion 在封存后调用 checkout 被 Fail-Closed 拦截！
        with self.assertRaises(FailClosedError):
            tool_pull_lineage(
                self.conn,
                str(self.ws),
                "lineage_companion",
                "gw-comp-node_b1",
                node_id="node_b1",
                conference_id=cid,
                mode="checkout",
                target_node_id="node_a1",
            )
        co_exp = tool_pull_lineage(
            self.conn,
            str(self.ws),
            "explorer",
            "gw-exp-node_b1",
            node_id="node_b1",
            conference_id=cid,
            mode="checkout",
            target_node_id="node_a1",
        )
        self.assertTrue(co_exp["data"]["conference_readonly"])
        self.assertTrue((wt_b1 / co_exp["data"]["mount_dir_rel"] / "src" / "spectral_core.py").is_file())

        lib_exp = tool_get_library_entry(
            self.conn,
            "explorer",
            "gw-exp-node_b1",
            entry_id="L3-001",
            node_id="node_b1",
            conference_id=cid,
            workspace_root=str(self.ws),
        )
        self.assertEqual(lib_exp["data"]["view_mode"], "DISK_CLONE")
        self.assertTrue((wt_b1 / ".greatwall_library" / "L3-001").is_dir())

        # 4) 探索期（0%-85% EXPLORING）普通分支依然严守单树物理隔离，跨树 pull_lineage 必须被拒！
        _make_sealed_node(
            self.conn,
            self.ws,
            node_id="node_b_live",
            family_id="fam_b",
            branch_id="fam_b:live",
            node_status="EXPLORING",
        )
        with self.assertRaises(FailClosedError):
            tool_pull_lineage(
                self.conn,
                str(self.ws),
                "explorer",
                "gw-exp-node_b_live",
                node_id="node_b_live",
                mode="checkout",
                target_node_id="node_a1",
            )

    def test_2_dual_section_free_debate_reopen_wakeup_and_context_guard(self) -> None:
        """大柱 ②：学术区强制 2 轮 -> R3+ 免陪跑 + 被点名反驳自动唤醒 + 不掐断双人深辩 -> 拦截学术区直接公报 -> 算力区 + 78% 保护阀。"""
        for nid, fid in (("node_a1", "fam_a"), ("node_b1", "fam_b"), ("node_c1", "fam_c")):
            _make_sealed_node(self.conn, self.ws, node_id=nid, family_id=fid, branch_id=f"{fid}:root")

        conf = check_and_open_wave_conference(
            self.conn, question_id="Q1", force=True, conference_mode="legacy_chair"
        )
        assert conf is not None
        cid = conf["conference_id"]
        self.assertEqual(conf["status"], "ROUND_1_OPEN_POSTS")

        # 学术区 R1（盲发；伴随参会已退役，统一由封存探索者参会）
        for nid in ("node_a1", "node_b1", "node_c1"):
            r1 = tool_submit_conference_statement(
                self.conn,
                "explorer",
                f"gw-exp-{nid}",
                conference_id=cid,
                node_id=nid,
                round_no=1,
                speech_act="PROPOSE_AND_SELF_AUDIT",
                statement_md=f"{nid} 学术区 R1 独立立论：严格兑现本学派立树基因并报告核心机制与边界。",
                ready_to_converge=True,  # R1 强制忽略
            )
            # R1 未齐前同轮严守盲发隔离（不暴露他帖）
            if nid == "node_a1":
                rd = tool_read_conference_posts(
                    self.conn, "explorer", "gw-exp-node_a1", conference_id=cid, section="ACADEMIC", caller_node_id="node_a1"
                )
                self.assertLessEqual(len(rd["data"]["posts"]), 1)
                for po in rd["data"]["posts"]:
                    self.assertEqual(po["node_id"], "node_a1")

        row = self.conn.execute("SELECT status, board_state_json FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()
        self.assertEqual(row["status"], "FREE_DISCUSSION")

        # 学术区 R2（全员强制互评：即便全员传 ready_to_converge=True 也严禁跳出自由讨论，必进 R3）
        for nid, tgt in (("node_a1", "node_b1"), ("node_b1", "node_c1"), ("node_c1", "node_a1")):
            tool_submit_conference_statement(
                self.conn,
                "explorer",
                f"gw-exp-{nid}",
                conference_id=cid,
                node_id=nid,
                round_no=2,
                speech_act="CRITIQUE_SEAM",
                target_node_ids=[tgt],
                statement_md=f"{nid} 学术区 R2 强制互评：对照三派核心假设取交集，拆解潜在隐性同构。",
                ready_to_converge=True,
            )
        row = self.conn.execute("SELECT status, board_state_json FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()
        bs = json.loads(row["board_state_json"])
        self.assertEqual(row["status"], "FREE_DISCUSSION", "R2 为强制全员互评，物理禁止提前收敛")
        self.assertEqual(bs["section_round"], 3)
        self.assertEqual(sorted(bs["active_speakers"]), ["node_a1", "node_b1", "node_c1"])

        # 学术区 R3：A 宣告静坐免陪跑 (ready=True)，B 与 C 围绕真分歧互怼 (ready=False) -> R4 仅唤醒 B/C（A 免陪跑）
        tool_submit_conference_statement(
            self.conn, "explorer", "gw-exp-node_a1", conference_id=cid, node_id="node_a1", round_no=3,
            speech_act="CONFIRM_TAKEAWAY", statement_md="A 已充分回应本线质疑且无新增学术异议，愿静坐旁听。", ready_to_converge=True,
        )
        tool_submit_conference_statement(
            self.conn, "explorer", "gw-exp-node_b1", conference_id=cid, node_id="node_b1", round_no=3,
            speech_act="CRITIQUE_SEAM", target_node_ids=["node_c1"],
            statement_md="B 质疑 C 的概率构造在 d=4 退化边界上缺少集中度证明。", ready_to_converge=False,
        )
        tool_submit_conference_statement(
            self.conn, "explorer", "gw-exp-node_c1", conference_id=cid, node_id="node_c1", round_no=3,
            speech_act="CRITIQUE_SEAM", target_node_ids=["node_b1"],
            statement_md="C 反驳 B：我们用 Talagrand 集中不等式替代了 Azuma，可覆盖 d=4。", ready_to_converge=False,
        )
        bs = json.loads(self.conn.execute("SELECT board_state_json FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()["board_state_json"])
        self.assertEqual(bs["section_round"], 4)
        self.assertEqual(sorted(bs["active_speakers"]), ["node_b1", "node_c1"], "A 应进入静坐免陪跑")
        self.assertIn("node_a1", bs["ready_nodes"])

        # 学术区 R4：B 和 C 持续双人深辩（不掐断），且 B 点名反驳静坐中的 A -> R5 必须自动重新唤醒 A！
        tool_submit_conference_statement(
            self.conn, "explorer", "gw-exp-node_b1", conference_id=cid, node_id="node_b1", round_no=4,
            speech_act="WARN_STREETLIGHT", target_node_ids=["node_a1", "node_c1"],
            statement_md="B 追辩 C，并点名质疑静坐中的 node_a1：你的谱隙下界是否隐含了正则性假设？", ready_to_converge=False,
        )
        tool_submit_conference_statement(
            self.conn, "explorer", "gw-exp-node_c1", conference_id=cid, node_id="node_c1", round_no=4,
            speech_act="CRITIQUE_SEAM", target_node_ids=["node_b1"],
            statement_md="C 补充给出 d=4 下的显式常数估计，继续与 B 对齐。", ready_to_converge=True,
        )
        bs = json.loads(self.conn.execute("SELECT board_state_json FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()["board_state_json"])
        self.assertEqual(bs["section_round"], 5)
        self.assertIn("node_a1", bs["active_speakers"], "被点名质疑的静坐代表 A 必须在下一轮自动重新唤醒")
        self.assertIn("node_a1", bs["woken_targets"])

        # 学术区 R5：活跃名单全员答复完毕并 ready_to_converge=True -> 自然交棒主席 CHAIR_MODERATION
        for nid in list(bs["active_speakers"]):
            tool_submit_conference_statement(
                self.conn, "explorer", f"gw-exp-{nid}", conference_id=cid, node_id=nid, round_no=5,
                speech_act="CONFIRM_TAKEAWAY", statement_md=f"{nid} 已补充澄清全部边界并确认学术分歧已辩透。", ready_to_converge=True,
            )
        status = self.conn.execute("SELECT status FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()["status"]
        self.assertEqual(status, "CHAIR_MODERATION")

        # 学术区 CHAIR_MODERATION 物理禁止跳过算力区直接 CONVERGE_TO_COMMUNIQUE！
        with self.assertRaises(FailClosedError) as ctx_err:
            tool_moderate_conference_round(
                self.conn, "conference_chair", f"gw-chair-{cid}", conference_id=cid,
                decision="CONVERGE_TO_COMMUNIQUE", minutes_md="试图跳过算力区直接公报，应被内核强硬拦截。",
            )
        self.assertIn("ADVANCE_TO_PORTFOLIO", str(ctx_err.exception))

        # 合法 ADVANCE_TO_PORTFOLIO 切入算力区 PORTFOLIO_DISCUSSION（全局 round_no 延续至 6，section_round=1）
        adv = tool_moderate_conference_round(
            self.conn, "conference_chair", f"gw-chair-{cid}", conference_id=cid,
            decision="ADVANCE_TO_PORTFOLIO",
            minutes_md="学术区共识纪要：三派各自立论扎实，A 的正则前提已澄清，B/C 互补明显，正式切入算力区审议资源配置与清池。",
        )
        self.assertEqual(adv["data"]["status"], "PORTFOLIO_DISCUSSION")

        # 算力区 P1（全局 R6，同轮盲发）
        for idx, nid in enumerate(("node_a1", "node_b1", "node_c1")):
            tool_submit_conference_statement(
                self.conn, "explorer", f"gw-exp-{nid}", conference_id=cid, node_id=nid, round_no=6,
                speech_act="ENDORSE_AND_OFFER",
                statement_md=f"{nid} 算力区 P1 独立提案：建议保持三派平衡并清理冗余工单。",
                ready_to_converge=True,
            )
            if idx == 0:
                rd_p = tool_read_conference_posts(
                    self.conn, "explorer", "gw-exp-node_a1", conference_id=cid, section="PORTFOLIO", caller_node_id="node_a1"
                )
                self.assertLessEqual(len(rd_p["data"]["posts"]), 1, "算力区 P1 必须严守盲发隔离")
                for po in rd_p["data"]["posts"]:
                    self.assertEqual(po["node_id"], "node_a1")

        # 算力区 P2（全局 R7，强制全员互评；因 node_b1 质疑槽位并 ready=False -> 自然进入 P3 全局 R8）
        for nid, tgt, rdy in (("node_a1", "node_b1", True), ("node_b1", "node_c1", False), ("node_c1", "node_a1", True)):
            tool_submit_conference_statement(
                self.conn, "explorer", f"gw-exp-{nid}", conference_id=cid, node_id=nid, round_no=7,
                speech_act="CRITIQUE_SEAM" if not rdy else "CONFIRM_TAKEAWAY", target_node_ids=[tgt],
                statement_md=f"{nid} 算力区 P2 互评对齐三池清单。", ready_to_converge=rdy,
            )
        row = self.conn.execute("SELECT status, board_state_json FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()
        self.assertEqual(row["status"], "PORTFOLIO_DISCUSSION")
        self.assertEqual(json.loads(row["board_state_json"])["section_round"], 3)

        # 验证 78% 上下文保护阀：直接保护性切至 PORTFOLIO_MODERATION，再由主席 CONVERGE_TO_COMMUNIQUE 进 ADJUDICATING
        guard_res = force_conference_section_to_moderation(
            self.conn, conference_id=cid, reason="companion_context_78pct_guard", triggered_nodes=[{"node_id": "node_b1", "context_pct": 0.81}]
        )
        self.assertEqual(guard_res["status"], "PORTFOLIO_MODERATION")
        self.assertTrue(guard_res["transitioned"])

        conv = tool_moderate_conference_round(
            self.conn, "conference_chair", f"gw-chair-{cid}", conference_id=cid,
            decision="CONVERGE_TO_COMMUNIQUE",
            minutes_md="算力区共识纪要：各树配额与三池清算清单已全部拍齐，切入 ADJUDICATING 签发三段式公报。",
        )
        self.assertEqual(conv["data"]["status"], "ADJUDICATING")

    def test_3_orthogonal_pool_actions_zero_collateral_prune_and_slot_conservation(self) -> None:
        """大柱 ②：PRUNE 零株连、SET_TREE_SLOTS 豁免退修叶与总预备队、MANAGE_FRONTIER_POOL、RESOLVE_HOLIDAY_BETS、有槽必有单守恒。"""
        _make_sealed_node(
            self.conn, self.ws, node_id="node_a1", family_id="fam_a", branch_id="fam_a:root",
            holiday_bet={
                "testable_hypothesis_md": "引入非对称权重可把谱隙提升至常数倍",
                "falsification_experiment_md": "在 100 节点图上测非对称拉普拉斯特征值",
                "outcome": "UNTESTED",
            },
        )
        _make_sealed_node(
            self.conn, self.ws, node_id="node_a2", family_id="fam_a", branch_id="fam_a:root", generation=2,
            holiday_bet={
                "testable_hypothesis_md": "暴力枚举小规模特例可推广到全阶",
                "falsification_experiment_md": "对 n=20 检验是否衰减",
                "outcome": "UNTESTED",
            },
        )
        # 在 fam_a 放两条同 branch_id 不同 anchor 的 OPEN 工单 + 1 个在途退修叶 + 1 个在途人类总预备队
        l_bad = add_frontier_lead(
            self.conn, question_id="Q1", family_id="fam_a", goal_md="锚定坏节点 node_a2 的待剪枝工单",
            lead_kind="EXTEND", created_by_source="companion", anchor_node_id="node_a2", priority=80,
        )["lead_id"]
        l_keep = add_frontier_lead(
            self.conn, question_id="Q1", family_id="fam_a", goal_md="锚定健康祖先 node_a1 的保留主线工单",
            lead_kind="EXTEND", created_by_source="companion", anchor_node_id="node_a1", priority=60,
        )["lead_id"]
        l_drop = add_frontier_lead(
            self.conn, question_id="Q1", family_id="fam_b", goal_md="fam_b 的过时低价值待丢弃工单",
            lead_kind="EXTEND", created_by_source="companion", anchor_node_id=None, priority=40,
        )["lead_id"]
        _make_sealed_node(
            self.conn, self.ws, node_id="node_rev_leaf", family_id="fam_a", branch_id="fam_a:rev",
            node_status="ACTIVE_REVISING", is_revise_leaf=1,
        )
        _make_sealed_node(
            self.conn, self.ws, node_id="node_hr_live", family_id="fam_a", branch_id="fam_a:hr",
            node_status="EXPLORING", is_human_reserve=1,
        )

        # fam_c 设为 0 槽休耕方便聚焦测试
        self.conn.execute("UPDATE method_families SET slot_quota = 0 WHERE family_id = 'fam_c'")
        self.conn.commit()

        conf = check_and_open_wave_conference(
            self.conn, question_id="Q1", force=True, conference_mode="legacy_chair"
        )
        assert conf is not None
        cid = conf["conference_id"]
        self.conn.execute("UPDATE wave_conferences SET status = 'ADJUDICATING' WHERE conference_id = ?", (cid,))
        self.conn.commit()

        # 1) 测试纯物理「有槽必有单」守恒拦截：fam_b 唯一 OPEN 单被 DROP 且仍保持 slot_quota=1（无在途主线）-> 必须拦截！
        with self.assertRaises(FailClosedError) as err_cons:
            submit_wave_verdict_decision(
                self.conn,
                workspace_root=str(self.ws),
                conference_id=cid,
                rationale_md="测试空池留正槽被有槽必有单拦截。",
                verdict_payload={
                    "communique_public_md": "测试公报",
                    "actions": [
                        {"type": "MANAGE_FRONTIER_POOL", "op": "DROP", "lead_ids": [l_drop], "reason": "丢弃过时单"},
                    ],
                },
            )
        self.assertIn("有槽必有单守恒拦截", str(err_cons.exception))

        # 2) 同一公报补上 SEED + 完整组合执行：PRUNE node_a2（零株连 l_keep）、SET_TREE_SLOTS(fam_a, 0)（豁免退修叶与总预备队）、REPRIORITIZE l_keep、RESOLVE 两条夜科学
        res = submit_wave_verdict_decision(
            self.conn,
            workspace_root=str(self.ws),
            conference_id=cid,
            rationale_md="执行三池正交清算、零株连剪枝与精准休耕。",
            verdict_payload={
                "communique_public_md": "Wave 1 完整正交清算公报。",
                "actions": [
                    {"type": "PRUNE_BRANCH_TIP", "node_id": "node_a2", "reason": "node_a2 假设已失效"},
                    {"type": "SET_TREE_SLOTS", "family_id": "fam_a", "slot_quota": 0},
                    {"type": "MANAGE_FRONTIER_POOL", "op": "DROP", "lead_ids": [l_drop], "reason": "清理过时工单"},
                    {"type": "MANAGE_FRONTIER_POOL", "op": "REPRIORITIZE", "lead_id": l_keep, "priority": 95},
                    {
                        "type": "MANAGE_FRONTIER_POOL",
                        "op": "SEED",
                        "family_id": "fam_b",
                        "goal_md": "基于新对偶核构造半定松弛紧证书并校验极值点",
                        "priority": 90,
                    },
                    {
                        "type": "RESOLVE_HOLIDAY_BETS",
                        "node_id": "node_a1",
                        "resolution": "PROMOTE_TO_LEAD",
                        "target_family_id": "fam_b",
                        "priority": 88,
                    },
                    {
                        "type": "RESOLVE_HOLIDAY_BETS",
                        "node_id": "node_a2",
                        "resolution": "DISMISSED",
                        "reason": "枚举路线缺乏泛化前景",
                    },
                ],
            },
        )
        self.assertEqual(res["status"], "COMPLETED")

        # 校验 PRUNE 零株连：l_bad 被 DROPPED，同树同 branch_id 的 l_keep 仍为 OPEN 且 priority 已升至 95！
        st_bad = self.conn.execute("SELECT status FROM tree_frontier_leads WHERE lead_id = ?", (l_bad,)).fetchone()["status"]
        st_keep = self.conn.execute("SELECT status, priority FROM tree_frontier_leads WHERE lead_id = ?", (l_keep,)).fetchone()
        self.assertEqual(st_bad, "DROPPED")
        self.assertEqual(st_keep["status"], "OPEN")
        self.assertEqual(int(st_keep["priority"]), 95)

        # 校验 SET_TREE_SLOTS(0) 物理豁免退修叶与总预备队：两者均未被 DRAIN！
        for protected_nid in ("node_rev_leaf", "node_hr_live"):
            cs = self.conn.execute("SELECT control_state FROM lineage_nodes WHERE node_id = ?", (protected_nid,)).fetchone()["control_state"]
            self.assertEqual(cs, "AUTO_RUNNING", f"{protected_nid} 必须被 SET_TREE_SLOTS 物理豁免")

        # 校验夜科学四态闭环：node_a1 -> PROMOTED（且在 fam_b 写入新工单），node_a2 -> DISMISSED
        hb1 = json.loads(self.conn.execute("SELECT holiday_bet_json FROM lineage_nodes WHERE node_id = 'node_a1'").fetchone()["holiday_bet_json"])
        hb2 = json.loads(self.conn.execute("SELECT holiday_bet_json FROM lineage_nodes WHERE node_id = 'node_a2'").fetchone()["holiday_bet_json"])
        self.assertEqual(hb1["outcome"], "PROMOTED")
        self.assertTrue(hb1.get("promoted_lead_id"))
        self.assertEqual(hb2["outcome"], "DISMISSED")

    def test_4_single_full_goal_no_bypass_and_human_convergence_hard_gate(self) -> None:
        """大柱 ②：单篇 FULL_GOAL 不再绕过研讨会秒停；AUTOPILOT 下含 CONVERGE_SUBPROBLEM 强制挂起 PENDING_HUMAN_APPROVAL；人类批复后才 STOPPED_SOLVED 并过终局门禁。"""
        _make_sealed_node(self.conn, self.ws, node_id="node_a1", family_id="fam_a", branch_id="fam_a:root")
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT INTO review_queue(
                review_id, question_id, source_node_id, source_type, proposer_session_id,
                review_status, spec_revision, stage1_ledger_json, stage1_locked_at,
                final_locked_at, final_verdict, rigor_score, created_at, updated_at
            ) VALUES
                ('rev_full', 'Q1', 'node_a1', 'LEVEL1_MANUSCRIPT', 'gw-comp-node_a1', 'CLOSED_ACCEPTED', 0, '[]', ?, ?, 'ACCEPT', 9, ?, ?),
                ('rev_part', 'Q1', 'node_a1', 'LEVEL1_MANUSCRIPT', 'gw-comp-node_a1', 'CLOSED_ACCEPTED', 0, '[]', ?, ?, 'ACCEPT', 9, ?, ?)
            """,
            (now, now, now, now, now, now, now, now),
        )
        self.conn.execute(
            """
            INSERT INTO internal_research_ledger(
                entry_id, question_id, ledger_type, entry_tier, l3_entry_kind, goal_coverage,
                verified_spec_revision, rigor_score, title, abstract_md, exact_verified_scope_md,
                body_proof_or_code_md, verified_review_id, is_active, created_at
            ) VALUES
                ('L3-FULL', 'Q1', 'L3_VERIFIED', 'CORE', 'POS_THEOREM', 'FULL_GOAL', 0, 9, '完整主定理', '完整解答 Q1。', '全域成立', '# Proof', 'rev_full', 1, ?),
                ('L3-PART', 'Q1', 'L3_VERIFIED', 'CORE', 'POS_THEOREM', 'PARTIAL_OR_LEMMA', 0, 9, '局部引理', '部分解答 Q1。', '局部成立', '# Sub', 'rev_part', 1, ?)
            """,
            (now, now),
        )
        self.conn.commit()

        # 1) evaluate_subproblem_locks 不再因单篇 FULL_GOAL 秒切 STOPPED_SOLVED
        evaluate_subproblem_locks(self.conn, question_id="Q1")
        dstate = self.conn.execute("SELECT dispatch_state FROM subproblem_runtime_state WHERE question_id = 'Q1'").fetchone()["dispatch_state"]
        self.assertEqual(dstate, "DISPATCHING")
        gate_before = check_stage2_closure_gate_data(self.conn, delivery_mode="FULL")
        self.assertFalse(gate_before["closure_allowed"], "未经研讨会+人类收敛核准，单篇 FULL_GOAL 绝不可直接放行 FULL 终局门禁")

        # 2) card3.full_goal_core_l3_ids 透出 L3-FULL
        ledger = build_wave_hard_ledger(self.conn, "Q1")
        self.assertIn("L3-FULL", ledger["three_cards"]["card3_convergence_maturity_summary"]["full_goal_core_l3_ids"])

        conf = check_and_open_wave_conference(
            self.conn, question_id="Q1", force=True, conference_mode="legacy_chair"
        )
        assert conf is not None
        cid = conf["conference_id"]
        self.conn.execute("UPDATE wave_conferences SET status = 'ADJUDICATING' WHERE conference_id = ?", (cid,))
        self.conn.commit()

        # 3) 单篇非 FULL_GOAL（L3-PART）走 CONVERGE_FULL_COMPOSITE 必须被 Pre-flight 拦截
        with self.assertRaises(FailClosedError) as err_part:
            submit_wave_verdict_decision(
                self.conn,
                workspace_root=str(self.ws),
                conference_id=cid,
                rationale_md="试图用单篇 PARTIAL_SUBLEMMA 收敛",
                verdict_payload={
                    "communique_public_md": "公报",
                    "actions": [{"type": "CONVERGE_SUBPROBLEM", "mode": "CONVERGE_FULL_COMPOSITE", "summary_md": "尝试单篇局部收敛", "composite_entry_ids": ["L3-PART"]}],
                },
            )
        self.assertIn("FULL_GOAL", str(err_part.exception))

        # 4) 单篇 FULL_GOAL 合法走 CONVERGE_FULL_COMPOSITE -> 在 AUTOPILOT 下强制挂起 PENDING_HUMAN_APPROVAL！
        verd = submit_wave_verdict_decision(
            self.conn,
            workspace_root=str(self.ws),
            conference_id=cid,
            rationale_md="经全院审阅确认 L3-FULL 完整覆盖原题硬约束，呈人类 PI 终批。",
            verdict_payload={
                "communique_public_md": "Wave 1 结题公报",
                "actions": [{"type": "CONVERGE_SUBPROBLEM", "mode": "CONVERGE_FULL_COMPOSITE", "summary_md": "由 L3-FULL 完整收敛 Q1。", "composite_entry_ids": ["L3-FULL"]}],
            },
        )
        self.assertEqual(verd["status"], "PENDING_HUMAN_APPROVAL")
        self.assertTrue(verd["convergence_requires_human_approval"])
        self.assertTrue(verd.get("proposal_id"))
        # 批准前仍未置 STOPPED_SOLVED
        dstate_wait = self.conn.execute("SELECT dispatch_state FROM subproblem_runtime_state WHERE question_id = 'Q1'").fetchone()["dispatch_state"]
        self.assertEqual(dstate_wait, "DISPATCHING")

        # 5) 人类 PI 一键批复 -> 原子置 STOPPED_SOLVED 并解锁 FULL 终局门禁
        ap = approve_control_proposal(
            self.conn,
            workspace_root=str(self.ws),
            proposal_id=verd["proposal_id"],
            decision="APPROVE",
            approved_by_source="human_ui",
        )
        self.assertFalse(ap["already_resolved"])
        dstate_done = self.conn.execute("SELECT dispatch_state, solved_entry_id FROM subproblem_runtime_state WHERE question_id = 'Q1'").fetchone()
        self.assertEqual(dstate_done["dispatch_state"], "STOPPED_SOLVED")
        self.assertEqual(dstate_done["solved_entry_id"], "L3-FULL")
        gate_after = check_stage2_closure_gate_data(self.conn, delivery_mode="FULL")
        self.assertTrue(gate_after["closure_allowed"], f"人类核准收敛后应放行终局门禁：{gate_after}")

    def test_5_zero_to_two_leads_fallow_no_auto_archive_and_elastic_cap(self) -> None:
        """大柱 ③：0..2 显式空单不硬凑、单树挖空仅降槽休耕不归档、全树休耕等在途审稿落定后自然开会、弹性池 max(12, slot_quota*6)。"""
        # 仅保留 fam_a 1 棵活跃树，检验自然挖空休耕与等审稿落定后自然建会
        self.conn.execute("UPDATE method_families SET family_status = 'ARCHIVED', slot_quota = 0 WHERE family_id IN ('fam_b', 'fam_c')")
        self.conn.commit()
        wt = _make_sealed_node(self.conn, self.ws, node_id="node_a1", family_id="fam_a", branch_id="fam_a:root", node_status="EXPLORING")
        (wt / "papers" / "p_last").mkdir(parents=True, exist_ok=True)
        (wt / "papers" / "p_last" / "paper.md").write_text(
            "# 最终谱隙定理证明\n\n本文通过拉普拉斯算子谱分解严格证明了任意 d-正则高围长图的谱隙紧下界，并附带完整边界验证。\n",
            encoding="utf-8",
        )

        # 测试弹性缓冲：在 fam_a 写 12 条 OPEN 工单（均应保留，不被旧 Top-5 截断）
        for i in range(12):
            add_frontier_lead(
                self.conn, question_id="Q1", family_id="fam_a", goal_md=f"弹性池验证工单 #{i + 1:02d}",
                lead_kind="EXTEND", created_by_source="companion", priority=50 + i,
            )
        open_cnt = self.conn.execute("SELECT COUNT(*) AS c FROM tree_frontier_leads WHERE family_id = 'fam_a' AND status = 'OPEN'").fetchone()["c"]
        self.assertEqual(open_cnt, 12, "slot_quota=1 时弹性缓冲上限 max(12, 6)=12 必须完整保留 12 条")
        # 清空这些测试工单再测交班自然休耕
        self.conn.execute("DELETE FROM tree_frontier_leads WHERE family_id = 'fam_a'")
        self.conn.commit()

        # save_spawn_guidance 兼容旧 pinned_axioms 入参且不崩、不写入新置顶公理
        sg = tool_save_spawn_guidance(
            self.conn, "lineage_companion", "gw-comp-node_a1",
            branch_id="fam_a:root", node_id="node_a1",
            focus_guidance_md="直面谱几何核心机制构造最小原型并核验下界。",
            pinned_axioms=["旧版传参应被静默忽略"],
        )
        self.assertTrue(sg["ok"])

        # 交班：显式传 proposed_frontier_leads=[] 且附一篇送审论文
        ho = tool_submit_node_handoff(
            self.conn,
            str(self.ws),
            "lineage_companion",
            "gw-comp-node_a1",
            node_id="node_a1",
            branch_id="fam_a:root",
            question_id="Q1",
            about_md="完成本学派最终核心证明并整理送审论文，本支路已自然走完。",
            topics=["spectral-gap"],
            readme_md=(
                "# 最终谱隙定理总结\n\n"
                "本支路已完成拉普拉斯谱隙特征值下界的全部解析推导、极值点核验与边界反例排查，相关结论与可复现验证脚本已完整整理入 papers/p_last 异步送审。"
                "鉴于本学派核心问题已收敛完毕，本代显式留空后续前沿工单，绝不为凑数硬塞边角修补任务，留待脉冲研讨会统筹全局算力。\n"
            ),
            evidence_grade="ARTIFACT_ONLY",
            curated_packages=[],
            tree_next_action="CONTINUE",
            proposed_frontier_leads=[],
            manuscript_submissions=[{"title": "最终谱隙定理", "paper_dir": "papers/p_last"}],
        )
        self.assertTrue(ho["ok"])
        self.assertEqual(ho["data"]["created_frontier_leads"], [], "显式传 [] 绝不可硬塞兜底工单")

        # 校验归档权不下放：fam_a 仍为 ACTIVE，仅自动降槽休耕 slot_quota=0！
        fam = self.conn.execute("SELECT family_status, slot_quota FROM method_families WHERE family_id = 'fam_a'").fetchone()
        self.assertEqual(fam["family_status"], "ACTIVE", "单节点交班绝不可越权永久归档整棵树")
        self.assertEqual(int(fam["slot_quota"]), 0, "空池自然挖空后应自动降槽休耕")

        # 此时仍有 1 篇在途审稿 -> 不抢跑开空会
        conf_cnt = self.conn.execute("SELECT COUNT(*) AS c FROM wave_conferences WHERE question_id = 'Q1'").fetchone()["c"]
        self.assertEqual(conf_cnt, 0, "仍有在途审稿时全树休耕应等待审稿落定再自然建会")

        # Stage 1 轻结案审稿单后，阅卷室清空 -> 立即自动召开正常研讨会！
        rev_id = ho["data"]["created_review_ids"][0]
        tool_submit_stage1_triage_decision(
            self.conn, "library_verifier", f"gw_tri_{rev_id}",
            review_id=rev_id, question_id="Q1", triage_verdict="REJECT_LOW_VALUE",
            novelty_score=3, significance_score=3, triage_rationale_md="经编辑部评估属于常规推论，轻结案测试自动开会闭环。",
        )
        conf_after = self.conn.execute("SELECT conference_id, agenda_json FROM wave_conferences WHERE question_id = 'Q1'").fetchone()
        self.assertIsNotNone(conf_after, "在途审稿落盘且全树自然休耕后，必须立即自动召开正常研讨会")
        self.assertTrue(json.loads(conf_after["agenda_json"]).get("triggered_by_all_fallow"))

    def test_6_leaf_reserve_five_fixes_inventory_heavy_and_migration(self) -> None:
        """大柱 ③ + 工程债：叶子/总预备队 5 处修复、inventory <4KB 预算、heavy 保留子目录与 10MB 路径提示、旧库热迁移。"""
        # 1) 总预备队不挤占普通主线槽统计
        _make_sealed_node(self.conn, self.ws, node_id="node_hr1", family_id="fam_a", branch_id="fam_a:hr", node_status="EXPLORING", is_human_reserve=1)
        self.assertEqual(count_active_shovels_in_family(self.conn, "fam_a"), 0)
        self.assertEqual(count_active_shovels_in_question(self.conn, "Q1"), 0)

        # 2) Stage 2 退修保留 reviewer_comment_md 并渲染进 REVISION_TASK.md + 附学派 latest_tree_mandate_md 摘录
        self.conn.execute("UPDATE method_families SET latest_tree_mandate_md = '【学派委任】坚持谱几何方法，严守正则图边界假设。' WHERE family_id = 'fam_a'")
        wt_src = _make_sealed_node(self.conn, self.ws, node_id="node_src", family_id="fam_a", branch_id="fam_a:root")
        (wt_src / "papers" / "p_rev").mkdir(parents=True, exist_ok=True)
        (wt_src / "papers" / "p_rev" / "paper.md").write_text("# 退修草稿\n初稿证明。\n", encoding="utf-8")
        snap_src = Path(resolve_storage_paths(self.ws)["snapshots_dir"]) / "node_src"
        (snap_src / "papers" / "p_rev").mkdir(parents=True, exist_ok=True)
        (snap_src / "papers" / "p_rev" / "paper.md").write_text("# 退修草稿\n初稿证明。\n", encoding="utf-8")
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT INTO review_queue(
                review_id, question_id, source_node_id, source_type, proposer_session_id,
                review_status, candidate_tier, novelty_score, significance_score,
                stage1_ledger_json, stage1_locked_at, manuscript_title, spec_revision,
                column_a_snapshot_md, artifact_rel_path, artifact_snapshot_abs_path,
                manuscript_lineage_key, created_at, updated_at
            ) VALUES (
                'rev_009', 'Q1', 'node_src', 'LEVEL1_MANUSCRIPT', 'gw-comp-node_src',
                'STAGE2_BLIND_VERIFY', 'CORE_L3', 8, 8,
                '{"triage_verdict":"PASS_TO_VERIFY","candidate_tier":"CORE_L3","claims_to_verify":[{"claim_id":"C1","statement_md":"谱隙上界引理成立"}]}',
                ?, '退修测试稿', 0, '# 退修草稿', 'papers/p_rev', ?, 'mlk_rev9', ?, ?
            )
            """,
            (now, str(snap_src), now, now),
        )
        self.conn.commit()
        tool_submit_stage2_verify_verdict(
            self.conn,
            "library_verifier",
            "gw_ver_rev_009",
            review_id="rev_009",
            verify_verdict="NEEDS_CRITICAL_FIX",
            rigor_score=5,
            ledger_items=[{"claim": "引理 2 边界", "evidence_location_and_quote": "第 3 节缺少 n=3 退化核验", "is_verified": False}],
            revision_requests=["请补充 n=3 退化情形的显式反例排除与数值复核脚本"],
            reviewer_comment_md="【盲审综合评语】核心思路极有价值，但第 3 节边界处理偏草率，请逐项补足小规模边界证明。",
            workspace_root=str(self.ws),
        )
        rev_lead = self.conn.execute("SELECT lead_id FROM tree_frontier_leads WHERE target_review_id = 'rev_009'").fetchone()
        self.assertIsNotNone(rev_lead)
        reconcile_tree_frontier_spawns(self.conn, workspace_root=str(self.ws), question_id="Q1")
        rev_node = self.conn.execute(
            "SELECT node_id, worktree_abs_path, spawn_guidance_md FROM lineage_nodes WHERE is_revise_leaf = 1 ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        self.assertIsNotNone(rev_node)
        rev_wt = Path(rev_node["worktree_abs_path"])
        rev_task_md = (rev_wt / "REVISION_TASK.md").read_text(encoding="utf-8")
        self.assertIn("【盲审综合评语】核心思路极有价值", rev_task_md)
        sg_md = str(rev_node["spawn_guidance_md"] or "")
        self.assertIn("坚持谱几何方法", sg_md)

        # 3) compact_conference_participants 完整透出四类代表身份标签（以 DB 真实列为权威来源）
        _make_sealed_node(self.conn, self.ws, node_id="n_syn", family_id="fam_b", branch_id="fam_b:syn", generation=2)
        _make_sealed_node(self.conn, self.ws, node_id="n_hr", family_id="fam_c", branch_id="fam_c:hr", generation=1, is_human_reserve=1)
        self.conn.execute("UPDATE lineage_nodes SET branch_kind = 'SYNTHESIS' WHERE node_id = 'n_syn'")
        self.conn.execute("UPDATE lineage_nodes SET branch_kind = 'HUMAN_SEEDED' WHERE node_id = 'n_hr'")
        self.conn.execute("UPDATE method_families SET donor_family_ids_json = '[\"fam_a\",\"fam_b\"]', borrowed_slot_from = 'fam_a' WHERE family_id = 'fam_b'")
        self.conn.commit()
        comp_parts = compact_conference_participants(
            self.conn,
            "Q1",
            [
                {
                    "node_id": "n_syn", "family_id": "fam_b", "branch_id": "fam_b:syn", "generation": 2,
                    "branch_kind": "SYNTHESIS", "donor_family_ids": ["fam_a", "fam_b"], "borrowed_slot_from": "fam_a",
                },
                {
                    "node_id": "n_hr", "family_id": "fam_c", "branch_id": "fam_c:hr", "generation": 1,
                    "branch_kind": "HUMAN_SEEDED", "is_human_reserve": True, "slow_branch_snapshot": True, "in_flight_generation": 2,
                },
            ],
        )
        self.assertEqual(comp_parts[0]["branch_kind"], "SYNTHESIS")
        self.assertEqual(comp_parts[0]["borrowed_slot_from"], "fam_a")
        self.assertTrue(comp_parts[1]["is_human_reserve"])
        self.assertTrue(comp_parts[1]["slow_branch_snapshot"])
        self.assertEqual(comp_parts[1]["in_flight_generation"], 2)

        # 4) worktree_inventory 极端目录数下仍严守 < 4KB UTF-8 预算
        big_wt = self.tmp_root / "big_wt"
        for d in range(30):
            sub = big_wt / f"module_long_directory_name_{d:02d}"
            sub.mkdir(parents=True, exist_ok=True)
            for f in range(15):
                (sub / f"solver_variant_long_filename_{f:02d}.py").write_text("x = 1\n", encoding="utf-8")
        inv = summarize_worktree_inventory(big_wt)
        self.assertLessEqual(len(json.dumps(inv, ensure_ascii=False).encode("utf-8")), 4000)

        # 5) _freeze_obs_code_snapshot 保留自由子目录且超 10MB 时报错附具体相对路径
        wt_heavy = self.tmp_root / "wt_heavy"
        (wt_heavy / "my_solver" / "sub").mkdir(parents=True, exist_ok=True)
        (wt_heavy / "my_solver" / "sub" / "kernel.py").write_text("VAL = 7\n", encoding="utf-8")
        dst_ok = self.tmp_root / "freeze_ok"
        _freeze_obs_code_snapshot(wt_heavy / "my_solver" / "sub" / "kernel.py", wt_heavy, dst_ok)
        self.assertTrue((dst_ok / "my_solver" / "sub" / "kernel.py").is_file())
        (wt_heavy / "my_solver" / "giant_blob.py").write_bytes(b"#" * (11 * 1024 * 1024))
        with self.assertRaises(Exception) as err_sz:
            _freeze_obs_code_snapshot(wt_heavy / "my_solver" / "sub" / "kernel.py", wt_heavy, self.tmp_root / "freeze_fail")
        self.assertIn("my_solver/giant_blob.py", str(err_sz.exception))

        # 6) 旧版 wave_conferences CHECK 约束表热迁移支持 PORTFOLIO_DISCUSSION（含 convergence_mode='' 历史脏值归一化）
        legacy_db = self.tmp_root / "legacy.db"
        reset_initialized_db_cache(legacy_db)
        lconn = open_rw_connection(legacy_db, init_schema=True, force_init=True)
        lifecycle_ops.init_parse0_contract(
            lconn,
            goal_and_completion_md="legacy migration test",
            subquestions=["Q1"],
            shared_inputs_rel_paths=[],
            stage="STAGE2_EVOLVE",
            human_signed_at=now,
        )
        lconn.execute("PRAGMA foreign_keys = OFF")
        lconn.execute("DROP TABLE wave_conferences")
        lconn.execute(
            """
            CREATE TABLE wave_conferences (
                conference_id TEXT PRIMARY KEY,
                question_id TEXT NOT NULL,
                wave_no INTEGER NOT NULL DEFAULT 1,
                chair_session_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'ROUND_1_OPEN_POSTS'
                    CHECK (status IN ('ROUND_1_OPEN_POSTS','FREE_DISCUSSION','CHAIR_MODERATION','FOLLOWUP_DEBATE','ADJUDICATING','PENDING_HUMAN_APPROVAL','COMPLETED','CANCELLED','EXPIRED','FAILED')),
                participant_nodes_json TEXT NOT NULL DEFAULT '[]',
                agenda_json TEXT NOT NULL DEFAULT '{}',
                board_state_json TEXT NOT NULL DEFAULT '{}',
                minutes_md TEXT NOT NULL DEFAULT '',
                communique_public_md TEXT NOT NULL DEFAULT '',
                communique_json TEXT NOT NULL DEFAULT '{}',
                verdict_json TEXT NOT NULL DEFAULT '{}',
                human_review_notes_md TEXT NOT NULL DEFAULT '',
                peer_takeaways_json TEXT NOT NULL DEFAULT '{}',
                convergence_mode TEXT NOT NULL DEFAULT '',
                linked_archive_map_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
            """
        )
        lconn.execute(
            "INSERT INTO wave_conferences(conference_id, question_id, chair_session_id, status, created_at) VALUES ('wc_old', 'Q1', 'gw-chair-old', 'CHAIR_MODERATION', ?)",
            (now,),
        )
        lconn.commit()
        lconn.close()
        reset_initialized_db_cache()
        lconn = open_rw_connection(legacy_db)
        lconn.execute("UPDATE wave_conferences SET status = 'PORTFOLIO_DISCUSSION' WHERE conference_id = 'wc_old'")
        lconn.commit()
        migrated_st = lconn.execute("SELECT status FROM wave_conferences WHERE conference_id = 'wc_old'").fetchone()["status"]
        lconn.close()
        self.assertEqual(migrated_st, "PORTFOLIO_DISCUSSION")

    def test_7_tail_patches_phase_order_fallow_guard_and_hidden_limits(self) -> None:
        """尾声 3 项精准修补回归：同公报先清池后建树、全树休耕/驳回防连环重开、隐蔽硬上限与静默放行。"""
        now = utc_now_iso()
        # 1) 同公报 MANAGE_FRONTIER_POOL(SEED) 故意排在 OPEN_NEW_TREE 之前，仍顺序先建树再入池，零 skipped
        _make_sealed_node(self.conn, self.ws, node_id="node_a1", family_id="fam_a", branch_id="fam_a:root")
        conf = check_and_open_wave_conference(
            self.conn, question_id="Q1", force=True, conference_mode="legacy_chair"
        )
        assert conf is not None
        cid = conf["conference_id"]
        self.conn.execute("UPDATE wave_conferences SET status = 'ADJUDICATING' WHERE conference_id = ?", (cid,))
        self.conn.commit()
        new_fid = "fam_q1_new_ortho"
        verdict = submit_wave_verdict_decision(
            self.conn,
            workspace_root=str(self.ws),
            conference_id=cid,
            rationale_md="验证先写 SEED 后写 OPEN_NEW_TREE 的分相执行顺序。",
            verdict_payload={
                "communique_public_md": "Wave 1 测试公报：先写 SEED 后写 OPEN_NEW_TREE 验证拆相执行序。",
                "tree_mandates": {"fam_a": "休耕让槽", new_fid: "探索全新正交方向"},
                "actions": [
                    {"type": "SET_TREE_SLOTS", "family_id": "fam_a", "slot_quota": 0},
                    {"type": "SET_TREE_SLOTS", "family_id": "fam_b", "slot_quota": 0},
                    {"type": "SET_TREE_SLOTS", "family_id": "fam_c", "slot_quota": 0},
                    {
                        "type": "MANAGE_FRONTIER_POOL",
                        "op": "SEED",
                        "family_id": new_fid,
                        "goal_md": "作为先写动作向同公报新建树注入高优首条前沿任务",
                        "priority": 95,
                    },
                    {
                        "type": "OPEN_NEW_TREE",
                        "family_id": new_fid,
                        "mechanism_signature": "全新的正交机制方向",
                        "orthogonal_contrast": "与已有三树底层结构完全正交",
                        "slot_quota": 1,
                    },
                ],
            },
        )
        self.assertEqual(verdict["status"], "COMPLETED")
        self.assertEqual(verdict.get("skipped_actions") or [], [], f"不应跳过任何动作: {verdict}")
        seeded_lead = self.conn.execute(
            "SELECT lead_id FROM tree_frontier_leads WHERE family_id = ? AND goal_md LIKE '%同公报新建树%'",
            (new_fid,),
        ).fetchone()
        self.assertIsNotNone(seeded_lead, "先写的 MANAGE_FRONTIER_POOL(SEED) 必须成功写入同公报新建树")

        # 2) 全树休耕开会后若人类驳回 APPROVE_WAVE_VERDICT（CANCELLED），自动调度不再连环空转重开
        self.conn.execute("UPDATE lineage_nodes SET node_status = 'SEALED', briefing_sealed_at = ? WHERE node_status != 'SEALED'", (now,))
        self.conn.execute("UPDATE tree_frontier_leads SET status = 'DROPPED' WHERE status = 'OPEN'")
        self.conn.execute("UPDATE method_families SET slot_quota = 0 WHERE question_id = 'Q1'")
        self.conn.execute("UPDATE subproblem_runtime_state SET completed_nodes_since_last_conference = 0 WHERE question_id = 'Q1'")
        self.conn.commit()
        conf2 = check_and_open_wave_conference(self.conn, question_id="Q1", force=True)
        assert conf2 is not None
        cid2 = conf2["conference_id"]
        self.conn.execute("UPDATE wave_conferences SET status = 'ADJUDICATING' WHERE conference_id = ?", (cid2,))
        self.conn.commit()
        v2 = submit_wave_verdict_decision(
            self.conn,
            workspace_root=str(self.ws),
            conference_id=cid2,
            rationale_md="休耕后尝试饱和收敛待人类拍板。",
            verdict_payload={
                "communique_public_md": "休耕后尝试饱和收敛待人类拍板。",
                "tree_mandates": {},
                "actions": [{"type": "CONVERGE_SUBPROBLEM", "mode": "CONVERGE_SATURATED", "summary_md": "已达饱和，呈人类审批。"}],
            },
        )
        self.assertEqual(v2["status"], "PENDING_HUMAN_APPROVAL")
        prop_id = v2["proposal_id"]
        approve_control_proposal(
            self.conn,
            workspace_root=str(self.ws),
            proposal_id=prop_id,
            decision="REJECT",
            approved_by_source="human_ui",
        )
        self.assertEqual(
            self.conn.execute("SELECT status FROM wave_conferences WHERE conference_id = ?", (cid2,)).fetchone()["status"],
            "CANCELLED",
        )
        self.assertIsNone(
            check_and_open_wave_conference(self.conn, question_id="Q1", force=False),
            "全树休耕且人类驳回 CANCELLED 后无新产出，不得自动连环重开空会",
        )
        snap = schedule_control_plane_snapshot(self.conn, workspace_root=str(self.ws))
        self.assertNotIn(
            "Q1",
            snap.get("questions_needing_cold_start_conference") or [],
            "questions_needing_cold_start_conference 不得对已开过休耕会且无新进展的子题连环触发 force=true",
        )

        # 3) 只报倡导值 X、静默留足冗余 Y、绝不泄露真上限（Schema + Prompt + 后端静默放行与报错）
        from core_python.mcp_server import tool_registry as mcp_reg

        for spec in mcp_reg.TOOL_DEFINITIONS:
            tname = spec["name"]
            self.assertNotIn("宽松熔断", spec["description"], f"{tname} description 泄露宽松熔断")
            self.assertNotIn("硬上限", spec["description"], f"{tname} description 泄露硬上限")
            props = (spec.get("inputSchema") or {}).get("properties") or {}
            for pname, pdef in props.items():
                desc = str(pdef.get("description") or "")
                self.assertNotIn("宽松熔断", desc, f"{tname}.{pname} 泄露宽松熔断")
                if pname not in ("body_limit", "paper_limit"):
                    self.assertNotIn("硬上限", desc, f"{tname}.{pname} 泄露硬上限")
                if not (tname == "publish_external_literature_card" and pname == "abstract_md"):
                    self.assertNotIn("maxLength", pdef, f"{tname}.{pname} 不应向模型暴露 maxLength")
        for agent_fn in ("explorer.md", "lineage_companion.md", "library_chronicler.md", "library_verifier.md"):
            txt = (ROOT_DIR / "core_python" / "agents" / agent_fn).read_text(encoding="utf-8")
            self.assertNotIn("宽松熔断", txt, f"{agent_fn} 不应泄露宽松熔断")
            self.assertNotIn("硬上限", txt, f"{agent_fn} 不应泄露硬上限")

        # 后端静默放行（700 字 > 倡导 600 字）且不输出弹性放行提示；超 2400 字报错不泄密 2400
        self.conn.execute(
            "INSERT INTO lineage_nodes(node_id, question_id, branch_id, family_id, generation, branch_kind, node_status, worktree_abs_path, created_at, updated_at) "
            "VALUES ('node_soft_t', 'Q1', 'fam_a:soft', 'fam_a', 2, 'PURE', 'EXPLORING', ?, ?, ?)",
            (str(self.ws), now, now),
        )
        self.conn.commit()
        r_ok = tool_save_spawn_guidance(
            self.conn, "lineage_companion", "gw-comp-soft", node_id="node_soft_t", branch_id="fam_a:soft",
            focus_guidance_md="核心科学聚焦" * 120,
        )
        self.assertNotIn("弹性放行", r_ok["next_step_guidance"])
        self.assertNotIn("2400", r_ok["next_step_guidance"])
        with self.assertRaises(FailClosedError) as err_over:
            tool_save_spawn_guidance(
                self.conn, "lineage_companion", "gw-comp-soft", node_id="node_soft_t", branch_id="fam_a:soft",
                focus_guidance_md="长" * 2600,
            )
        self.assertNotIn("2400", str(err_over.exception))
        self.assertIn("内容过长", str(err_over.exception))

    def test_8_parse0_per_question_max_active_branches_and_seed_prompt(self) -> None:
        """Hotfix #R4-1/2：Parse 0 支持显式单题上限且按 seed_families slot_quota 之和自动撑开不静默砍槽，同时兼容 seed_prompt。"""
        from core_python.mcp_server.control_plane import init_parse0_contract
        from core_python.mcp_server.control_plane.tree_frontier import ensure_parse0_seed_trees

        # 1) 不传 max_active_branches_per_question，但显式给 3 棵树 2/2/2（总和 6）-> 自动撑开单题上限至 6，不静默砍成 1/1/1
        with tempfile.TemporaryDirectory(prefix="gw_a5_p0_slots_") as td:
            ws = Path(td)
            c = open_rw_connection(ws / "gw.db", init_schema=True)
            try:
                init_parse0_contract(
                    c,
                    goal_and_completion_md="# Q3 Goal",
                    subquestions=["Q3"],
                    seed_families=[
                        {"family_id": "fam_a", "question_id": "Q3", "mechanism_signature": "A", "slot_quota": 2, "seed_prompt": "蓝图A专属内容"},
                        {"family_id": "fam_b", "question_id": "Q3", "mechanism_signature": "B", "slot_quota": 2, "seed_prompt": "蓝图B专属内容"},
                        {"family_id": "fam_c", "question_id": "Q3", "mechanism_signature": "C", "slot_quota": 2, "seed_prompt": "蓝图C专属内容"},
                    ],
                )
                m_auto = int(c.execute("SELECT max_active_branches FROM subproblem_runtime_state WHERE question_id='Q3'").fetchone()["max_active_branches"])
                self.assertEqual(m_auto, 6, "显式 2/2/2 不得被默认上限 3 静默砍成 1/1/1")

                # 2) alpha.6 支柱 4 严格数学守恒：默认 max_concurrent_workers=6 时单题配 7 必须 Fail-Closed 拦截；
                #    显式声明 max_concurrent_workers=7 后才精确生效 7（2/2/2 + 1 机动槽）
                with self.assertRaises(FailClosedError):
                    init_parse0_contract(
                        c,
                        goal_and_completion_md="# Q3 Goal",
                        subquestions=["Q3"],
                        max_active_branches_by_question={"Q3": 7},
                        seed_families=[
                            {"family_id": "fam_a", "question_id": "Q3", "mechanism_signature": "A", "slot_quota": 2, "seed_prompt": "蓝图A专属内容"},
                            {"family_id": "fam_b", "question_id": "Q3", "mechanism_signature": "B", "slot_quota": 2, "seed_prompt": "蓝图B专属内容"},
                            {"family_id": "fam_c", "question_id": "Q3", "mechanism_signature": "C", "slot_quota": 2, "seed_prompt": "蓝图C专属内容"},
                        ],
                    )
                init_parse0_contract(
                    c,
                    goal_and_completion_md="# Q3 Goal",
                    subquestions=["Q3"],
                    max_concurrent_workers=7,
                    max_active_branches_by_question={"Q3": 7},
                    seed_families=[
                        {"family_id": "fam_a", "question_id": "Q3", "mechanism_signature": "A", "slot_quota": 2, "seed_prompt": "蓝图A专属内容"},
                        {"family_id": "fam_b", "question_id": "Q3", "mechanism_signature": "B", "slot_quota": 2, "seed_prompt": "蓝图B专属内容"},
                        {"family_id": "fam_c", "question_id": "Q3", "mechanism_signature": "C", "slot_quota": 2, "seed_prompt": "蓝图C专属内容"},
                    ],
                )
                m_exp = int(c.execute("SELECT max_active_branches FROM subproblem_runtime_state WHERE question_id='Q3'").fetchone()["max_active_branches"])
                self.assertEqual(m_exp, 7)

                ensure_parse0_seed_trees(c, workspace_root=str(ws))
                quotas = {
                    r["family_id"]: int(r["slot_quota"])
                    for r in c.execute("SELECT family_id, slot_quota FROM method_families WHERE question_id='Q3'").fetchall()
                }
                self.assertEqual(quotas, {"fam_a": 2, "fam_b": 2, "fam_c": 2})
                lead_goals = [r["goal_md"] for r in c.execute("SELECT goal_md FROM tree_frontier_leads WHERE question_id='Q3'").fetchall()]
                self.assertTrue(any("蓝图A专属内容" in g for g in lead_goals), "seed_prompt 必须正确透传写入首代工单")
            finally:
                c.close()

    def test_9_raw_file_closed_loop_policy_snapshot_and_reval(self) -> None:
        """Hotfix #R4-3：多文件子目录闭环策略（raw_file）冻结快照保留相对路径与同包导入，且支持 Stage B 重评。"""
        from core_python.evaluators.isolated_runner import run_isolated_instrument, run_stage_b_revaluation

        with tempfile.TemporaryDirectory(prefix="gw_a5_raw_loop_") as td:
            root = Path(td)
            wt = root / "wt"
            (wt / "code").mkdir(parents=True, exist_ok=True)
            (wt / "code" / "helper.py").write_text("FACTOR = 21\n", encoding="utf-8")
            (wt / "code" / "policy.py").write_text(
                "import helper\n"
                "class Policy:\n"
                "    def step(self, obs):\n"
                "        return helper.FACTOR * obs['x']\n",
                encoding="utf-8",
            )
            inst = root / "env_inst.py"
            inst.write_text(
                "import importlib.util\n"
                "def evaluate(artifact, spec, tier='official'):\n"
                "    p = artifact['artifact_path']\n"
                "    ms = importlib.util.spec_from_file_location('_cand_pol', p)\n"
                "    mod = importlib.util.module_from_spec(ms)\n"
                "    ms.loader.exec_module(mod)\n"
                "    val = mod.Policy().step({'x': 2})\n"
                "    return {'status': 'OK', 'verdict': None, 'score': float(val), 'tracks': {'val': float(val)}, 'details': 'ok'}\n",
                encoding="utf-8",
            )
            snap_dir = root / "snap"
            stage_a_json = root / "stage_a.json"
            res = run_isolated_instrument(
                instrument_path=inst,
                instrument_role="ENV",
                artifact_path=wt / "code" / "policy.py",
                spec={},
                tier="official",
                artifact_schema="raw_file",
                worktree_root=str(wt),
                persist_stage_a_path=str(stage_a_json),
                code_snapshot_path=snap_dir,
            )
            self.assertEqual(res["status"], "OK", f"冻结多文件闭环策略应正常导入同目录模块: {res}")
            self.assertEqual(res["tracks"]["val"], 42.0)

            # 验证基于持久化 stage_a.json + snap_dir 的 Stage B 重评同样命中 code/policy.py 且可导入 helper
            res2 = run_stage_b_revaluation(
                instrument_path=inst,
                instrument_role="ENV",
                stage_a_output_path=stage_a_json,
                spec={},
                tier="official",
                code_snapshot_path=str(snap_dir),
            )
            self.assertEqual(res2["status"], "OK", f"Stage B 重评应正常恢复子目录路径与同包导入: {res2}")
            self.assertEqual(res2["tracks"]["val"], 42.0)


if __name__ == "__main__":
    unittest.main()
