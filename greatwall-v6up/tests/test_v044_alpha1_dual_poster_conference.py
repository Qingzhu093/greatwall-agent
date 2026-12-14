"""GreatWall Agent v0.4.4-alpha.1 宏观治理升级全链路回归测试。

覆盖五大核心不变量：
1. 双场无主席学术海报研讨会完整状态机流转 + R2 微批次自然拥挤度隔离与纯事实 visit_count 累加；
2. 第一场结账后 library_chronicler 发布《第一场讨论纪要》同事务自动推进至第二场；
3. 三席独立旁观算力制衡（学术参会者严禁兼任算力建议官 + 背靠背盲发隔离 + 第 3 席终局落槌）；
4. R1 异步长尾 >=80% 宽裕推进与 <80% 拒绝推进；
5. 一等无状态客座/旁观席位零假行只读查馆查树 + 按 family_id 结账笔记置顶树主页与后代继承 + 简单粗暴脉冲触发。
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from core_python.mcp_server.control_plane.tree_frontier import add_frontier_lead
from core_python.mcp_server.control_plane.wave_engine import (
    check_and_open_wave_conference,
    submit_wave_verdict_decision,
)
from core_python.mcp_server.control_plane.wave_poster_state import finalize_r1_posters_graceful_timeout
from core_python.mcp_server.control_plane_service import init_parse0_contract
from core_python.mcp_server.db_schema import FailClosedError, open_rw_connection, utc_now_iso
from core_python.mcp_server.tools_companion import tool_get_companion_context
from core_python.mcp_server.tools_explorer_pull import tool_get_library_overview, tool_pull_lineage
from core_python.mcp_server.tools_library_roles import (
    tool_get_conference_dossier,
    tool_read_conference_posts,
    tool_submit_conference_statement,
)
from core_python.mcp_server.tools_topic_surveys import tool_publish_topic_survey


def _seed_sealed_family(
    conn: sqlite3.Connection,
    ws: Path,
    *,
    qid: str,
    family_id: str,
    node_id: str,
    slot_quota: int = 1,
) -> None:
    now = utc_now_iso()
    wt = ws / "worktrees" / node_id
    wt.mkdir(parents=True, exist_ok=True)
    with conn:
        conn.execute(
            """
            INSERT INTO method_families(
                family_id, question_id, mechanism_signature, declared_mechanism_signature_md,
                orthogonal_contrast, family_status, slot_quota, protection_waves_left,
                latest_tree_mandate_md, donor_node_ids_json, donor_family_ids_json, created_at
            ) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, 0, '', '[]', '[]', ?)
            """,
            (
                family_id,
                qid,
                f"{family_id} 核心机制",
                f"{family_id} 核心机制",
                f"与他树正交的 {family_id} 构造",
                slot_quota,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO lineage_nodes(
                node_id, question_id, branch_id, family_id, parent_node_id, generation,
                branch_kind, companion_session_id, briefing_sealed_at, node_status,
                worktree_abs_path, evidence_grade, about_md, topics_json, readme_md,
                headline_summary, created_at, updated_at
            ) VALUES (?, ?, ?, ?, NULL, 1, 'PURE', ?, ?, 'SEALED', ?, 'MEASURED', ?, '[]', ?, ?, ?, ?)
            """,
            (
                node_id,
                qid,
                f"{family_id}:root",
                family_id,
                f"gw-comp-{node_id}",
                now,
                str(wt),
                f"{family_id} 简述",
                f"# {family_id}\n实证推进报告",
                f"{family_id} 进展摘要",
                now,
                now,
            ),
        )
    add_frontier_lead(
        conn,
        question_id=qid,
        family_id=family_id,
        source_node_id=node_id,
        anchor_node_id=node_id,
        goal_md=f"{family_id} 的下一个高价值检验方向",
        priority=5,
    )


class TestV044Alpha1DualPosterConference(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name)
        self.db_path = self.ws / "greatwall.db"
        self.conn = open_rw_connection(self.db_path, init_schema=True)
        init_parse0_contract(
            self.conn,
            goal_and_completion_md="开放科学测试题：追求机制突破与严格边界。",
            subquestions=["Q1"],
            autonomy_mode="AUTOPILOT",
            max_active_branches_per_question=6,
        )

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_1_full_dual_poster_microbatch_chronicler_council_and_family_inheritance(self) -> None:
        # 造 8 棵封存学派树 + 2 位默认客座理论学者 = 10 位学术席位 -> R2 自动切分 2 个微批次（5+5）
        for i in range(1, 9):
            _seed_sealed_family(
                self.conn,
                self.ws,
                qid="Q1",
                family_id=f"fam_{i}",
                node_id=f"node_q1_{i}",
                slot_quota=1 if i <= 4 else 0,
            )

        conf = check_and_open_wave_conference(self.conn, question_id="Q1", force=True)
        assert conf is not None
        cid = conf["conference_id"]
        self.assertEqual(conf["status"], "SESSION1_R1_POSTERS")

        # 确认一等客座学者与旁观建议官零假行：lineage_nodes 依然只有 8 个真实节点
        node_cnt = self.conn.execute("SELECT COUNT(*) AS c FROM lineage_nodes").fetchone()["c"]
        self.assertEqual(node_cnt, 8)

        # 验证一等无状态客座学者可直接调用 pull_lineage(mode="tree") 与 get_library_overview 零报错
        tree_res = tool_pull_lineage(
            self.conn,
            str(self.ws),
            "conference_chair",
            "gw-adv-alpha",
            node_id="advisor_alpha",
            conference_id=cid,
            mode="tree",
            family_id="fam_1",
        )
        self.assertTrue(tree_res["ok"])
        ov_res = tool_get_library_overview(
            self.conn,
            "conference_chair",
            "gw-adv-alpha",
            question_id="Q1",
            node_id="advisor_alpha",
        )
        self.assertTrue(ov_res["ok"])

        academic_seats = [*(f"node_q1_{i}" for i in range(1, 9)), "advisor_alpha", "advisor_beta"]

        # === SESSION 1 · R1（背靠背盲挂海报）===
        s1_r1_post_by_seat: dict[str, int] = {}
        for idx, nid in enumerate(academic_seats):
            role = "conference_chair" if nid.startswith("advisor_") else "explorer"
            res = tool_submit_conference_statement(
                self.conn,
                role,
                f"sid-s1-{nid}",
                conference_id=cid,
                node_id=nid,
                round_no=1,
                speech_act="POSTER",
                statement_md=f"{nid} 第一场独立海报：展示本路线最出乎意料的反常现象与结构边界说明。",
            )
            s1_r1_post_by_seat[nid] = int(res["data"]["post_no"])
            if idx < len(academic_seats) - 1:
                self.assertEqual(res["data"]["status"], "SESSION1_R1_POSTERS")
                # 同轮盲发隔离：未结束前读不到他人 R1 海报
                peek = tool_read_conference_posts(
                    self.conn, role, f"sid-s1-{nid}", conference_id=cid, round_no=1, caller_node_id=nid
                )
                self.assertEqual([p["node_id"] for p in peek["data"]["posts"]], [nid])
            else:
                self.assertEqual(res["data"]["status"], "SESSION1_R2_VISITING")

        # === SESSION 1 · R2（10 席切 2 个微批次，每批 5 人；验证后批看 visit_count 但物理屏蔽前批评论全文）===
        dossier_r2 = tool_get_conference_dossier(self.conn, "conference_chair", "sid-obs", cid)["data"]
        r2_batches = dossier_r2["board_posts"]["r2_batches"]
        self.assertEqual(len(r2_batches), 2)
        self.assertEqual(sum(len(b) for b in r2_batches), 10)

        # 试图由第 2 批席位抢跑发言必须被锁定拒绝
        b2_first = r2_batches[1][0]
        with self.assertRaises(FailClosedError):
            tool_submit_conference_statement(
                self.conn,
                "conference_chair" if b2_first.startswith("advisor_") else "explorer",
                f"sid-s1-{b2_first}",
                conference_id=cid,
                node_id=b2_first,
                round_no=2,
                speech_act="VISIT_NOTE",
                statement_md="第 2 批抢跑测试发言，应当被微批次状态机拦截。",
            )

        # 第 1 批全部交卷：全部到访 node_q1_1 的海报（r1_post_no）
        target_pno = s1_r1_post_by_seat["node_q1_1"]
        for nid in r2_batches[0]:
            role = "conference_chair" if nid.startswith("advisor_") else "explorer"
            target_pick = s1_r1_post_by_seat["node_q1_2"] if nid == "node_q1_1" else target_pno
            res = tool_submit_conference_statement(
                self.conn,
                role,
                f"sid-s1-{nid}",
                conference_id=cid,
                node_id=nid,
                round_no=2,
                speech_act="VISIT_NOTE",
                reply_to_post_nos=[target_pick],
                statement_md=f"{nid} 第 1 批逛摊笔记：指出关键假设分歧并给出最小构造检验。",
            )
            self.assertEqual(res["data"]["status"], "SESSION1_R2_VISITING")

        # 第 1 批交齐后进入第 2 批：核验纯事实 visit_counts 累加且第 2 批调 read_conference_posts 物理看不到第 1 批 R2 评论！
        dossier_b2 = tool_get_conference_dossier(self.conn, "conference_chair", "sid-obs", cid)["data"]
        self.assertEqual(dossier_b2["board_posts"]["r2_current_batch_idx"], 1)
        self.assertGreaterEqual(dossier_b2["board_posts"]["r2_visit_counts"][str(target_pno)], 4)
        b2_peek = tool_read_conference_posts(
            self.conn,
            "conference_chair" if b2_first.startswith("advisor_") else "explorer",
            f"sid-s1-{b2_first}",
            conference_id=cid,
            round_no=2,
            caller_node_id=b2_first,
        )
        self.assertEqual(b2_peek["data"]["posts"], [])

        # 第 2 批全部交卷 -> 自动推进 SESSION1_R3_CHECKOUT
        last_b2_res = None
        for nid in r2_batches[1]:
            role = "conference_chair" if nid.startswith("advisor_") else "explorer"
            target_pick = s1_r1_post_by_seat["advisor_alpha"] if nid != "advisor_alpha" else s1_r1_post_by_seat["node_q1_3"]
            last_b2_res = tool_submit_conference_statement(
                self.conn,
                role,
                f"sid-s1-{nid}",
                conference_id=cid,
                node_id=nid,
                round_no=2,
                speech_act="VISIT_NOTE",
                reply_to_post_nos=[target_pick],
                statement_md=f"{nid} 第 2 批逛摊笔记：从冷门摊位挖到跨域映射机会。",
            )
        assert last_b2_res is not None
        self.assertEqual(last_b2_res["data"]["status"], "SESSION1_R3_CHECKOUT")

        # === SESSION 1 · R3（结账笔记）-> SESSION1_MINUTES ===
        last_r3 = None
        for nid in academic_seats:
            role = "conference_chair" if nid.startswith("advisor_") else "explorer"
            last_r3 = tool_submit_conference_statement(
                self.conn,
                role,
                f"sid-s1-{nid}",
                conference_id=cid,
                node_id=nid,
                round_no=3,
                speech_act="CHECKOUT",
                statement_md=f"{nid} 第一场反共识结账笔记：保留核心分歧并明确本树夜科学和 OPEN 池处置建议。",
            )
        assert last_r3 is not None
        self.assertEqual(last_r3["data"]["status"], "SESSION1_MINUTES")

        # === SESSION1_MINUTES：library_chronicler 两步接力发布双纪要（第一份详尽备忘录不推进，第二份 750 字轻导引自动切 S2）===
        memo_res = tool_publish_topic_survey(
            self.conn,
            "library_chronicler",
            "gw-chron-s1min",
            question_id="Q1",
            topic_slug="wave_1_session1_memo",
            title="第 1 波第一场学术研讨会详尽备忘录",
            one_line_summary="第一场详尽备忘录：完整留存所有数据、悬案与夜科学及 OPEN 池体检供算力小局。",
            body_md="第一场详尽备忘录正文：" + ("完整留存两派核心分歧、实测边界、局部反常与夜科学及 OPEN 池建议。" * 10),
            cited_entry_ids=[],
            survey_kind="POST_CONFERENCE_SYNTHESIS",
            conference_id=cid,
        )
        self.assertTrue(memo_res["ok"])
        self.assertTrue(memo_res["data"]["session1_memo_saved"])
        self.assertFalse(memo_res["data"]["session1_minutes_advanced"])
        self.assertEqual(
            self.conn.execute("SELECT status FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()["status"],
            "SESSION1_MINUTES",
        )

        surv_res = tool_publish_topic_survey(
            self.conn,
            "library_chronicler",
            "gw-chron-s1min",
            question_id="Q1",
            topic_slug="wave_1_session1_brief",
            title="第 1 波第二场互补交流轻导引",
            one_line_summary="约 750 字轻导引：点明第一场已充分讨论的大类方向与未触碰空白轮廓。",
            body_md="第二场互补轻导引正文：" + ("请彻底绕开第一场已归档大类方向，将第二场留给全新原型构想与未动外藏。" * 6),
            cited_entry_ids=[],
            survey_kind="POST_CONFERENCE_SYNTHESIS",
            conference_id=cid,
        )
        self.assertTrue(surv_res["ok"])
        self.assertTrue(surv_res["data"]["session1_minutes_advanced"])
        row_after_brief = self.conn.execute(
            "SELECT status, board_state_json FROM wave_conferences WHERE conference_id = ?", (cid,)
        ).fetchone()
        self.assertEqual(row_after_brief["status"], "SESSION2_R1_POSTERS")
        bs_after_brief = json.loads(row_after_brief["board_state_json"])
        self.assertIn("第一场详尽备忘录正文", bs_after_brief["session1_memo_md"])
        self.assertIn("第一场详尽备忘录正文", bs_after_brief["session1_minutes_md"])
        self.assertIn("第二场互补轻导引正文", bs_after_brief["session2_brief_md"])

        # === SESSION 2 · R1 -> R2(2批) -> R3 -> PORTFOLIO_COUNCIL ===
        for nid in academic_seats:
            role = "conference_chair" if nid.startswith("advisor_") else "explorer"
            tool_submit_conference_statement(
                self.conn, role, f"sid-s2-{nid}", conference_id=cid, node_id=nid, round_no=4, speech_act="POSTER",
                statement_md=f"{nid} 第二场互补海报：绕开第一场脉络，深挖被忽视的新构造与外藏线索。",
            )
        s2_batches = tool_get_conference_dossier(self.conn, "conference_chair", "sid-obs", cid)["data"]["board_posts"]["r2_batches"]
        for batch in s2_batches:
            for nid in batch:
                role = "conference_chair" if nid.startswith("advisor_") else "explorer"
                tool_submit_conference_statement(
                    self.conn, role, f"sid-s2-{nid}", conference_id=cid, node_id=nid, round_no=5, speech_act="VISIT_NOTE",
                    statement_md=f"{nid} 第二场逛摊笔记：指出新构造的核心临界条件。",
                )
        last_s2_r3 = None
        for nid in academic_seats:
            role = "conference_chair" if nid.startswith("advisor_") else "explorer"
            last_s2_r3 = tool_submit_conference_statement(
                self.conn, role, f"sid-s2-{nid}", conference_id=cid, node_id=nid, round_no=6, speech_act="CHECKOUT",
                statement_md=f"{nid} 第二场反共识结账笔记：补充新发现的跨派火花与待清理旧单。",
            )
        assert last_s2_r3 is not None
        self.assertEqual(last_s2_r3["data"]["status"], "PORTFOLIO_COUNCIL")

        # === PORTFOLIO_COUNCIL：严禁学术参会者/客座学者兼任；2 位独立旁观官背靠背隔离提交 ===
        with self.assertRaises(FailClosedError):
            tool_submit_conference_statement(
                self.conn,
                "conference_chair",
                "sid-adv-alpha",
                conference_id=cid,
                node_id="advisor_alpha",
                round_no=7,
                speech_act="PORTFOLIO_ADVICE",
                statement_md="学术客座学者试图越权兼任算力裁判，必须拦截！",
            )

        c1 = tool_submit_conference_statement(
            self.conn,
            "conference_chair",
            "gw-council-alpha",
            conference_id=cid,
            node_id="council_alpha",
            round_no=7,
            speech_act="PORTFOLIO_ADVICE",
            statement_md="旁观建议官 α 独立算力建议：优先给 fam_1 和 fam_2 集中配额，其余休耕观察。",
        )
        self.assertEqual(c1["data"]["status"], "PORTFOLIO_COUNCIL")
        # 背靠背隔离：council_beta 在提交前读不到 council_alpha 的第 7 轮建议
        c2_peek = tool_read_conference_posts(
            self.conn, "conference_chair", "gw-council-beta", conference_id=cid, round_no=7, caller_node_id="council_beta"
        )
        self.assertEqual(c2_peek["data"]["posts"], [])

        c2 = tool_submit_conference_statement(
            self.conn,
            "conference_chair",
            "gw-council-beta",
            conference_id=cid,
            node_id="council_beta",
            round_no=7,
            speech_act="PORTFOLIO_ADVICE",
            statement_md="旁观建议官 β 独立算力建议：支持聚焦 fam_1 与 fam_3，并清理低优废单。",
        )
        self.assertEqual(c2["data"]["status"], "ADJUDICATING")

        # === ADJUDICATING：第 3 席终局落槌 & 按 family_id 结账传承验证 ===
        verdict_res = submit_wave_verdict_decision(
            self.conn,
            workspace_root=str(self.ws),
            conference_id=cid,
            verdict_payload={
                "actions": [{"type": "SET_TREE_SLOTS", "family_id": "fam_1", "slot_quota": 2}],
                "communique_public_md": "第 1 波资助公报：集中押注 fam_1 并保持其余路线轻载。",
                "tree_mandates": {"fam_1": "直接沿两场结账笔记中的最简检验情景展开对照实验。"},
            },
            rationale_md="综合两场无主席学术会结账与两位独立旁观建议官意见落槌。",
        )
        self.assertEqual(verdict_res["status"], "COMPLETED")

        # 核验 1：pull_lineage(mode="tree") 学派树主页顶部已直接置顶 fam_1 两场结账笔记！
        tree_after = tool_pull_lineage(
            self.conn, str(self.ws), "explorer", "sid-exp", node_id="node_q1_1", mode="tree", family_id="fam_1"
        )
        tree_md = tree_after["data"]["tree_markdown"]
        self.assertIn("会议前辈结账手记", tree_md)
        self.assertIn("node_q1_1 第一场反共识结账笔记", tree_md)
        self.assertIn("node_q1_1 第二场反共识结账笔记", tree_md)

        # 核验 2：落槌自动点火的新后代节点（EXPLORING + briefing_ready=0）通过 get_companion_context 自动按 family_id 拿到结账传承（零断层！）
        spawned_child = self.conn.execute(
            "SELECT node_id, branch_id FROM lineage_nodes WHERE family_id = 'fam_1' AND node_id != 'node_q1_1' ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        assert spawned_child is not None
        ctx_res = tool_get_companion_context(
            self.conn,
            "lineage_companion",
            "sid-comp-child",
            node_id=str(spawned_child["node_id"]),
            branch_id=str(spawned_child["branch_id"]),
            mode="PRE_SPAWN",
        )
        wtake = ctx_res["data"]["latest_wave_takeaways"]
        self.assertEqual(len(wtake["family_checkout_notes"]), 2)
        rel_ck = wtake["checkout_notes_rel_path"]
        self.assertEqual(rel_ck, ".greatwall_donors/_wave_1_checkout_notes.md")
        child_wt = Path(
            self.conn.execute(
                "SELECT worktree_abs_path FROM lineage_nodes WHERE node_id = ?", (str(spawned_child["node_id"]),)
            ).fetchone()["worktree_abs_path"]
        )
        ck_file = child_wt / rel_ck
        self.assertTrue(ck_file.is_file())
        ck_txt = ck_file.read_text(encoding="utf-8")
        # 索引页极轻且列出每份独立小文件路径；完整手记正文存放在独立小文件中永不触发 50 KB 静默截断
        self.assertIn("_wave_1_checkout_notes/", ck_txt)
        all_item_texts: list[str] = []
        for entry in wtake["family_checkout_notes"]:
            item_rel = entry["rel_path"]
            self.assertIn(item_rel, ck_txt)
            item_path = child_wt / item_rel
            self.assertTrue(item_path.is_file())
            all_item_texts.append(item_path.read_text(encoding="utf-8"))
        joined_items = "\n".join(all_item_texts)
        self.assertIn("node_q1_1 第一场反共识结账笔记", joined_items)
        self.assertIn("node_q1_1 第二场反共识结账笔记", joined_items)
        # 核验 3：备忘录以 ACTIVE 留在图书馆，轻导引 ARCHIVED 且两者均不覆写 subproblem_archive_maps
        memo_st = self.conn.execute("SELECT status FROM library_surveys WHERE topic_slug = 'wave_1_session1_memo'").fetchone()["status"]
        brief_st = self.conn.execute("SELECT status FROM library_surveys WHERE topic_slug = 'wave_1_session1_brief'").fetchone()["status"]
        self.assertEqual(memo_st, "ACTIVE")
        self.assertEqual(brief_st, "SUPERSEDED")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM subproblem_archive_maps WHERE question_id = 'Q1'").fetchone()[0], 0)

    def test_2_r1_graceful_timeout_at_80_percent_quorum(self) -> None:
        # 3 个封存节点 + 2 位客座学者 = 5 席；4/5 = 80% 应允许优雅推进，3/5 = 60% 拒绝提前推进
        for i in range(1, 4):
            _seed_sealed_family(self.conn, self.ws, qid="Q1", family_id=f"fam_{i}", node_id=f"node_q1_{i}")
        conf = check_and_open_wave_conference(self.conn, question_id="Q1", force=True)
        assert conf is not None
        cid = conf["conference_id"]

        for nid in ("node_q1_1", "node_q1_2", "node_q1_3"):
            tool_submit_conference_statement(
                self.conn, "explorer", f"sid-{nid}", conference_id=cid, node_id=nid, round_no=1, speech_act="POSTER",
                statement_md=f"{nid} 海报正文：实测数据与核心机制说明。",
            )
        # 仅 3/5 = 60% -> 拒绝提前推进
        too_early = finalize_r1_posters_graceful_timeout(self.conn, conference_id=cid, absent_node_ids=["advisor_alpha", "advisor_beta"])
        self.assertFalse(too_early["transitioned"])

        # 第 4 席落盘 -> 4/5 = 80% -> 优雅记缺席并切 R2
        tool_submit_conference_statement(
            self.conn, "conference_chair", "sid-adv-a", conference_id=cid, node_id="advisor_alpha", round_no=1, speech_act="POSTER",
            statement_md="advisor_alpha 客座理论海报：从跨域理论视角提出竞争假说。",
        )
        ok_res = finalize_r1_posters_graceful_timeout(self.conn, conference_id=cid, absent_node_ids=["advisor_beta"])
        self.assertTrue(ok_res["transitioned"])
        self.assertEqual(ok_res["status"], "SESSION1_R2_VISITING")
        self.assertEqual(ok_res["absent_nodes"], ["advisor_beta"])

        # 缺席的 advisor_beta 不得参与本场 R2
        with self.assertRaises(FailClosedError):
            tool_submit_conference_statement(
                self.conn, "conference_chair", "sid-adv-b", conference_id=cid, node_id="advisor_beta", round_no=2, speech_act="VISIT_NOTE",
                statement_md="缺席席位不应被允许继续在 R2 发帖。",
            )

    def test_3_simple_pulse_trigger_follows_active_main_slots(self) -> None:
        # 2 棵树活跃配额合计 3 槽，默认乘数 2 -> 触发门槛 = 6；5 个完成节点不触发，第 6 个触发
        _seed_sealed_family(self.conn, self.ws, qid="Q1", family_id="fam_1", node_id="node_q1_1", slot_quota=2)
        _seed_sealed_family(self.conn, self.ws, qid="Q1", family_id="fam_2", node_id="node_q1_2", slot_quota=1)
        with self.conn:
            self.conn.execute(
                "UPDATE subproblem_runtime_state SET completed_nodes_since_last_conference = 5 WHERE question_id = 'Q1'"
            )
        self.assertIsNone(check_and_open_wave_conference(self.conn, question_id="Q1", force=False))

        with self.conn:
            self.conn.execute(
                "UPDATE subproblem_runtime_state SET completed_nodes_since_last_conference = 6 WHERE question_id = 'Q1'"
            )
        opened = check_and_open_wave_conference(self.conn, question_id="Q1", force=False)
        assert opened is not None
        self.assertEqual(opened["status"], "SESSION1_R1_POSTERS")

    def test_4_protection_waves_blocks_archive_but_allows_fallow(self) -> None:
        # 同一棵幼苗树不能永久归档，但可以保留身份并归还槽位。
        _seed_sealed_family(self.conn, self.ws, qid="Q1", family_id="fam_old", node_id="node_q1_old", slot_quota=2)
        _seed_sealed_family(self.conn, self.ws, qid="Q1", family_id="fam_young", node_id="node_q1_young", slot_quota=1)
        with self.conn:
            self.conn.execute("UPDATE method_families SET protection_waves_left = 1 WHERE family_id = 'fam_young'")
        conf = check_and_open_wave_conference(self.conn, question_id="Q1", force=True)
        assert conf is not None
        cid = conf["conference_id"]
        with self.conn:
            self.conn.execute("UPDATE wave_conferences SET status = 'ADJUDICATING' WHERE conference_id = ?", (cid,))

        with self.assertRaises(FailClosedError) as err:
            submit_wave_verdict_decision(
                self.conn,
                workspace_root=str(self.ws),
                conference_id=cid,
                verdict_payload={
                    "actions": [{"type": "ARCHIVE_FAMILY", "family_id": "fam_young", "reason_md": "拟永久归档"}],
                    "communique_public_md": "试图在保护期内归档幼苗树。",
                },
                rationale_md="测试保护期硬拦截 ARCHIVE_FAMILY。",
            )
        self.assertIn("保护期拦截", str(err.exception))

        ok = submit_wave_verdict_decision(
            self.conn,
            workspace_root=str(self.ws),
            conference_id=cid,
            verdict_payload={
                "actions": [{"type": "SET_TREE_SLOTS", "family_id": "fam_young", "slot_quota": 0}],
                "communique_public_md": "保护期内允许可逆休耕。",
                "tree_mandates": {"fam_old": "维持主线推进。"},
            },
            rationale_md="保留身份，归还主线槽位。",
        )
        self.assertEqual(ok["status"], "COMPLETED")
        row = self.conn.execute(
            "SELECT family_status, slot_quota FROM method_families WHERE family_id='fam_young'"
        ).fetchone()
        self.assertEqual(tuple(row), ("ACTIVE", 0))

    def test_5_paper_capsule_auto_omits_large_archive_attachments(self) -> None:
        from core_python.mcp_server.control_plane.paper_capsule import collect_paper_dir_submission

        wt = self.ws / "worktrees" / "node_zip_test"
        pdir = wt / "papers" / "big_evidence"
        (pdir / "appendix").mkdir(parents=True, exist_ok=True)
        (pdir / "paper.md").write_text("# 验证报告\n\n本稿包含大样本实证结果与自包含推导正文。\n", encoding="utf-8")
        (pdir / "appendix" / "solver.py").write_text("def solve():\n    return 42\n", encoding="utf-8")
        # 写入超过 2 MB 的 .zip 压缩包，必须安全省略而不触发 FailClosedError 卡死交班
        (pdir / "appendix" / "evidence.zip").write_bytes(b"PK\x03\x04" + b"\x00" * (2 * 1024 * 1024 + 512))

        sub = collect_paper_dir_submission(str(wt), "papers/big_evidence")
        self.assertIn("appendix/solver.py", sub["appendix_rel_paths"])
        omitted_paths = [x["rel_path"] for x in sub["omitted_large_data_files"]]
        self.assertIn("appendix/evidence.zip", omitted_paths)

    def test_6_local_git_diff_stat_tracks_vs_base_after_explorer_commits(self) -> None:
        import subprocess
        from core_python.mcp_server.control_plane.local_git_ops import (
            build_directory_code_diff_md,
            init_local_worktree_git,
        )

        wt = self.ws / "worktrees" / "node_git_base_test"
        wt.mkdir(parents=True, exist_ok=True)
        init_res = init_local_worktree_git(wt, base_message="base")
        if not init_res.get("enabled"):
            self.skipTest("git not available")

        # 模拟探索者新建核心代码并多次自行 git commit 推进 HEAD
        (wt / "solver_v1.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "solver_v1.py"], cwd=wt, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "feat: add solver v1"], cwd=wt, check=True, capture_output=True)

        (wt / "solver_v2.py").write_text("def run():\n    return 2\n", encoding="utf-8")
        subprocess.run(["git", "add", "solver_v2.py"], cwd=wt, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "feat: add solver v2"], cwd=wt, check=True, capture_output=True)

        # 模拟伴随导师封存时写入根目录 README.md
        (wt / "README.md").write_text("# Node Archive\n", encoding="utf-8")

        diff_md = build_directory_code_diff_md(wt)
        self.assertIn("### Local Git Diff Stat (vs base)", diff_md)
        self.assertIn("solver_v1.py", diff_md)
        self.assertIn("solver_v2.py", diff_md)
        stat_section = diff_md.split("### Local Git Diff Stat (vs base)", 1)[1].split("### ", 1)[0]
        self.assertNotIn("README.md", stat_section)


if __name__ == "__main__":
    unittest.main()
