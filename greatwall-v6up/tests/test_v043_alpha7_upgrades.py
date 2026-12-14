"""GreatWall v0.4.3-alpha.7 全面升级与止血专项回归测试。

覆盖：
1. 盲审与投稿数据格式 6 连雷拆弹（deliverables/code & logs 镜像、.jsonl 白名单、.json/.yaml/.csv 安全脱敏、obs_snapshots 脱敏、120k 放宽、无顶层 tools/ 冗余）；
2. 研讨会主席工作区树投影（.greatwall_lineage/<fid>_tree.md 无损落盘、10KB 预算下永不截断 OPEN 工单与待决夜科学、card1 含 open_leads 与 slot_summary、refresh 含 agenda/human_agenda_md）；
3. Git 路线 B+ 基础卫生（.gitignore 含 tools/ & .greatwall_lineage/、单份只读 inputs/instruments/ 不再双拷 tools/shared_probes/、SHA-256 跨路径标注 UNCHANGED_COPY_OF、Post-Seal GC 保源码删 runs/）；
4. 一次性停用仪器（is_active=0）可直接 calibrate 升版重激活；
5. MEASURED 交班允许无当前有效官方 Obs 正常封存，且 37% 反思支持 PIVOT_CONSTRUCTIVE_BET；
6. 多模型异构路由策略校验、Parse 0 立项声明、chief_operate(set_model_routing) 运行期热修改与节点模型绑定上下文查询。
"""

from __future__ import annotations

import json
import os
from contextlib import closing
from pathlib import Path

from core_python.mcp_server.control_plane.blind_sandbox import stage_blind_review_sandbox
from core_python.mcp_server.control_plane.blind_sanitize import sanitize_blind_structured_text
from core_python.mcp_server.control_plane.conference_sandbox import stage_conference_sandbox
from core_python.mcp_server.control_plane.lifecycle_ops import init_parse0_contract
from core_python.mcp_server.control_plane.lineage_repo_view import execute_pull_lineage, render_family_tree_markdown
from core_python.mcp_server.control_plane.local_git_ops import _WORKTREE_GITIGNORE
from core_python.mcp_server.control_plane.model_routing import (
    get_model_routing_context,
    record_node_model_binding,
    validate_model_routing_policy,
)
from core_python.mcp_server.control_plane.operator_ops import operator_command
from core_python.mcp_server.control_plane.paper_capsule import collect_paper_dir_submission
from core_python.mcp_server.control_plane.tree_frontier import add_frontier_lead, spawn_node_for_frontier_lead
from core_python.mcp_server.control_plane.wave_board_reader import compact_hard_ledger
from core_python.mcp_server.control_plane.wave_engine import check_and_open_wave_conference
from core_python.mcp_server.control_plane.wave_ledger import build_wave_hard_ledger, refresh_conference_live_snapshot
from core_python.mcp_server.control_plane.workspace_sync import (
    cleanup_worktree_post_seal,
    sync_public_instruments_and_skills_to_worktree,
)
from core_python.mcp_server.control_plane.worktree_inventory import summarize_worktree_inventory
from core_python.mcp_server.db.enums import ALLOWED_VERDICT_3STATE
from core_python.mcp_server.db_schema import open_rw_connection, resolve_storage_paths, rw_immediate_tx, utc_now_iso
from core_python.mcp_server.tools_companion import tool_record_reflection_and_unlock_pull
from core_python.mcp_server.tools_companion_handoff import tool_submit_node_handoff
from core_python.mcp_server.tools_works import (
    tool_register_question_instrument,
    tool_upgrade_instrument_with_calibration,
)


def _setup_workspace_and_db(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    data_dir = tmp_path / "plugin_data"
    os.environ["GREATWALL_PLUGIN_DATA_DIR"] = str(data_dir)
    paths = resolve_storage_paths(str(ws), create_dirs=True)
    conn = open_rw_connection(paths["db_path"], init_schema=True)
    init_parse0_contract(
        conn,
        goal_and_completion_md="# 测试科学课题\n验证 v0.4.3-alpha.7 七大核心升级。",
        subquestions=["Q1"],
        stage="STAGE2_EVOLVE",
        autonomy_mode="AUTOPILOT",
        max_concurrent_workers=4,
    )
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conn.execute(
            """
            INSERT INTO method_families(
                family_id, question_id, mechanism_signature, orthogonal_contrast,
                family_status, slot_quota, protection_waves_left, created_at
            ) VALUES ('fam_q1_alpha', 'Q1', '几何构造', '区别于纯数值优化', 'ACTIVE', 2, 1, ?)
            """,
            (now,),
        )
    return ws, conn


def test_1_blind_sandbox_6_fixes_and_structured_sanitize(tmp_path: Path) -> None:
    ws, conn = _setup_workspace_and_db(tmp_path)
    with closing(conn):
        lead = add_frontier_lead(conn, question_id="Q1", family_id="fam_q1_alpha", goal_md="推进几何构造", lead_kind="EXTEND")
        node = spawn_node_for_frontier_lead(conn, workspace_root=str(ws), lead_id=lead["lead_id"])
        wt = Path(node["worktree_abs_path"])
        nid = node["node_id"]

        # 构造 70,000 字长文（原 60k 拦截，现 120k 放行）+ supporting/*.jsonl + 同级 deliverables/code & logs + 含系统 ID 的 JSON/YAML/CSV
        pdir = wt / "papers" / "long_geo"
        (pdir / "supporting").mkdir(parents=True, exist_ok=True)
        (pdir / "paper.md").write_text("# 长篇证明\n\n" + ("严谨推导内容。" * 10000), encoding="utf-8")
        (pdir / "supporting" / "trace.jsonl").write_text(
            json.dumps({"step": 1, "note": "ok", "node_id": nid, "family_id": "fam_q1_alpha"}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        (pdir / "supporting" / "meta.json").write_text(
            json.dumps({"author": nid, "family": "fam_q1_alpha", "score": 0.99}, ensure_ascii=False),
            encoding="utf-8",
        )
        (wt / "deliverables" / "code").mkdir(parents=True, exist_ok=True)
        (wt / "deliverables" / "code" / "solver.py").write_text("def solve():\n    return 42\n", encoding="utf-8")
        (wt / "deliverables" / "logs").mkdir(parents=True, exist_ok=True)
        (wt / "deliverables" / "logs" / "summary.csv").write_text(f"node,val\n{nid},1.23\n", encoding="utf-8")
        (wt / "tools").mkdir(parents=True, exist_ok=True)
        (wt / "tools" / "legacy.py").write_text("# legacy\n", encoding="utf-8")

        sub = collect_paper_dir_submission(str(wt), "papers/long_geo")
        assert "supporting/trace.jsonl" in sub["supporting_rel_paths"]

        # 构造带系统 ID 的 obs_snapshot
        paths = resolve_storage_paths(str(ws), create_dirs=True)
        obs_snap = paths["eval_artifacts_dir"] / "snap_obs1"
        obs_snap.mkdir(parents=True, exist_ok=True)
        (obs_snap / "notes.yaml").write_text(f"origin: {nid}\nfamily: fam_q1_alpha\n", encoding="utf-8")

        now = utc_now_iso()
        with rw_immediate_tx(conn):
            conn.execute(
                """
                INSERT INTO observations(
                    obs_id, question_id, branch_id, node_id, instrument_id, instrument_version, tier,
                    candidate_entry_sha256, tools_dir_sha256, spec_sha256, instrument_sha256,
                    cache_key, frozen_code_snapshot_path, obs_status, tracks_json, details_text, created_at, updated_at
                ) VALUES ('Obs-001','Q1',?,?,'inst_a',1,'official','a','b','c','d','k1',?,'VALID_PASS','{}','ok',?,?)
                """,
                (node["branch_id"], nid, str(obs_snap), now, now),
            )
            conn.execute(
                """
                INSERT INTO review_queue(
                    review_id, question_id, source_node_id, source_type, proposer_session_id,
                    review_status, manuscript_title, column_a_snapshot_md, bound_obs_ids_json,
                    manuscript_dir_rel_path, artifact_snapshot_abs_path, created_at, updated_at
                ) VALUES ('rev_001','Q1',?,'LEVEL1_MANUSCRIPT','gw-comp','STAGE2_BLIND_VERIFY',
                          '长篇证明','正文内容','["Obs-001"]','papers/long_geo',?,?,?)
                """,
                (nid, str(wt), now, now),
            )

        staged = stage_blind_review_sandbox(conn, workspace_root=str(ws), review_id="rev_001")
        sb = Path(staged["sandbox_abs_path"])
        # 1) 同级 deliverables/code 与 deliverables/logs 镜像入沙箱
        assert (sb / "submission" / "appendix" / "deliverables" / "code" / "solver.py").is_file()
        assert (sb / "submission" / "supporting" / "deliverables" / "logs" / "summary.csv").is_file()
        # 2) .json / .jsonl / .csv / obs_snapshots .yaml 均已精准脱敏且保留合法结构
        meta_loaded = json.loads((sb / "submission" / "supporting" / "meta.json").read_text(encoding="utf-8"))
        assert meta_loaded["author"] == "<REDACTED_ID>" and meta_loaded["family"] == "<REDACTED_ID>" and meta_loaded["score"] == 0.99
        jsonl_loaded = json.loads((sb / "submission" / "supporting" / "trace.jsonl").read_text(encoding="utf-8").strip())
        assert jsonl_loaded["node_id"] == "<REDACTED_ID>" and jsonl_loaded["family_id"] == "<REDACTED_ID>" and jsonl_loaded["step"] == 1
        csv_txt = (sb / "submission" / "supporting" / "deliverables" / "logs" / "summary.csv").read_text(encoding="utf-8")
        assert nid not in csv_txt and "1.23" in csv_txt
        yaml_txt = (sb / "submission" / "obs_snapshots" / "Obs-001" / "notes.yaml").read_text(encoding="utf-8")
        assert nid not in yaml_txt and "fam_q1_alpha" not in yaml_txt
        # 3) 沙箱顶层不再出现冗余旧 tools/ 硬链接
        assert not (sb / "tools").exists()

        # 独立单测 structured sanitize
        s_json, hits = sanitize_blind_structured_text('{"k": "fam_q1_alpha", "n": 3}', ".json")
        assert hits == 1 and json.loads(s_json)["k"] == "<REDACTED_ID>"


def test_2_chair_lineage_projection_and_never_truncate_open_leads(tmp_path: Path) -> None:
    ws, conn = _setup_workspace_and_db(tmp_path)
    with closing(conn):
        # 造 25 个历史长节点 + 5 条 OPEN 前沿 + 1 条未测夜科学，逼爆 10KB 预算
        now = utc_now_iso()
        prev_nid = None
        for i in range(25):
            nid = f"node_q1_{i:08x}"
            hb = json.dumps({"testable_hypothesis_md": "跨界热力学对偶假说验证", "outcome": "UNTESTED"}, ensure_ascii=False) if i == 24 else "{}"
            with rw_immediate_tx(conn):
                conn.execute(
                    """
                    INSERT INTO lineage_nodes(
                        node_id, question_id, branch_id, family_id, parent_node_id, generation,
                        node_status, worktree_abs_path, about_md, headline_summary, holiday_bet_json,
                        briefing_sealed_at, created_at, updated_at
                    ) VALUES (?, 'Q1', 'fam_q1_alpha:root', 'fam_q1_alpha', ?, ?, 'SEALED', ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        nid,
                        prev_nid,
                        i + 1,
                        str(ws / "worktrees" / nid),
                        f"第 {i+1} 代详细机制推导与边界刻画：" + ("超长摘要文字用于测试预算折叠。" * 10),
                        f"G{i+1} 里程碑摘要",
                        hb,
                        now,
                        now,
                        now,
                    ),
                )
            prev_nid = nid
        lead_ids = []
        for j in range(5):
            ld = add_frontier_lead(
                conn, question_id="Q1", family_id="fam_q1_alpha", goal_md=f"高优待挖前沿方向 #{j+1}", lead_kind="EXTEND", priority=70 + j
            )
            lead_ids.append(ld["lead_id"])

        # 验证 10KB 预算下仍然 100% 保留所有 lead_id 和待决夜科学！
        tree = render_family_tree_markdown(conn, family_id="fam_q1_alpha", max_bytes=3500)
        for lid in lead_ids:
            assert lid in tree["tree_markdown"], f"OPEN lead_id {lid} 绝不可被截断丢弃！"
        assert "跨界热力学对偶假说验证" in tree["tree_markdown"]

        # 建会 + 主席沙箱自动落盘完整无损 .greatwall_lineage/fam_q1_alpha_tree.md + card1 带 open_leads 与 slot_summary
        conf = check_and_open_wave_conference(conn, question_id="Q1", force=True, human_agenda_md="请重点评估热力学对偶假说")
        assert conf is not None
        staged = stage_conference_sandbox(conn, workspace_root=str(ws), conference_id=conf["conference_id"])
        assert ".greatwall_lineage/fam_q1_alpha_tree.md" in staged["staged_tree_files"]
        full_file = Path(staged["sandbox_abs_path"]) / ".greatwall_lineage" / "fam_q1_alpha_tree.md"
        assert full_file.is_file() and "node_q1_00000000" in full_file.read_text(encoding="utf-8")

        pull_res = execute_pull_lineage(
            conn,
            workspace_root=str(ws),
            caller_role="conference_chair",
            conference_id=conf["conference_id"],
            mode="tree",
            family_id="fam_q1_alpha",
        )
        assert pull_res["tree_file_rel_path"] == ".greatwall_lineage/fam_q1_alpha_tree.md"

        ledger = build_wave_hard_ledger(conn, "Q1")
        compact = compact_hard_ledger(ledger)
        c1 = compact["three_cards"]["card1_tree_evolution_and_signatures"]
        assert "slot_summary" in c1 and c1["slot_summary"]["max_slots"] >= 1
        fam_entry = c1["families"][0]
        assert len(fam_entry["open_leads"]) == 5
        assert {x["lead_id"] for x in fam_entry["open_leads"]} == set(lead_ids)

        ref = refresh_conference_live_snapshot(conn, conference_id=conf["conference_id"])
        assert ref["human_agenda_md"] == "请重点评估热力学对偶假说"
        assert isinstance(ref["agenda"], dict)


def test_3_git_route_b_plus_inventory_sha_and_post_seal_gc(tmp_path: Path) -> None:
    ws, conn = _setup_workspace_and_db(tmp_path)
    with closing(conn):
        assert "tools/" in _WORKTREE_GITIGNORE and ".greatwall_lineage/" in _WORKTREE_GITIGNORE

        # 注册一台 PROBE 仪器并同步工作树：只应落盘 inputs/instruments/，不再双份拷贝到 tools/shared_probes/
        inst_file = ws / "evaluators" / "probe_demo.py"
        inst_file.parent.mkdir(parents=True, exist_ok=True)
        inst_file.write_text("print('probe')\n", encoding="utf-8")
        tool_register_question_instrument(
            conn,
            workspace_root=str(ws),
            caller_role="works_engineer",
            session_id="gw-works",
            question_id="Q1",
            instrument_id="inst_probe_demo",
            instrument_role="PROBE",
            instrument_rel_path="evaluators/probe_demo.py",
            purpose_one_liner="演示探针仪器",
            usage_manual_md="# 演示探针使用手册\n\n运行 python inputs/instruments/probe_demo.py 即可查看诊断结果与边界指标。",
        )
        wt = tmp_path / "wt_probe"
        wt.mkdir(parents=True, exist_ok=True)
        sync_public_instruments_and_skills_to_worktree(conn, str(ws), wt)
        assert (wt / "inputs" / "instruments" / "probe_demo.py").is_file()
        assert not (wt / "tools" / "shared_probes").exists()

        # SHA-256 跨路径未改原样拷贝标注 UNCHANGED_COPY_OF
        parent_snap = tmp_path / "parent_snap"
        (parent_snap / "src").mkdir(parents=True, exist_ok=True)
        (parent_snap / "src" / "core.py").write_text("def kernel(x):\n    return x * 2\n", encoding="utf-8")
        child_wt = tmp_path / "child_wt"
        (child_wt / "copied").mkdir(parents=True, exist_ok=True)
        (child_wt / "copied" / "core_clone.py").write_text("def kernel(x):\n    return x * 2\n", encoding="utf-8")
        (child_wt / "runs").mkdir(parents=True, exist_ok=True)
        (child_wt / "runs" / "huge.log").write_text("log", encoding="utf-8")
        (child_wt / "inputs").mkdir(parents=True, exist_ok=True)
        (child_wt / "inputs" / "problem.md").write_text("# problem", encoding="utf-8")

        inv = summarize_worktree_inventory(child_wt, parent_snapshot_abs_path=parent_snap)
        copied_dir = next(d for d in inv["authored_subdirs"] if d["dir"] == "copied")
        assert copied_dir["files"][0]["delta"] == "UNCHANGED_COPY_OF:src/core.py"

        # Post-Seal GC：清理 runs/ 但保留核心源码与 inputs/
        gc = cleanup_worktree_post_seal(child_wt)
        assert "runs" in gc["cleaned_dirs"]
        assert not (child_wt / "runs").exists()
        assert (child_wt / "copied" / "core_clone.py").is_file()
        assert (child_wt / "inputs" / "problem.md").is_file()


def test_4_inactive_instrument_upgrade_and_measured_without_obs_and_pivot_verdict(tmp_path: Path) -> None:
    ws, conn = _setup_workspace_and_db(tmp_path)
    with closing(conn):
        assert "PIVOT_CONSTRUCTIVE_BET" in ALLOWED_VERDICT_3STATE

        # 一次性仪器停用（is_active=0）后，仍允许直接校准升版重新激活，不再撞注册/升版死锁
        inst_file = ws / "evaluators" / "disc_tool.py"
        cal_file = ws / "evaluators" / "disc_cal.json"
        inst_file.parent.mkdir(parents=True, exist_ok=True)
        inst_file.write_text(
            "def evaluate(artifact, spec, tier='probe'):\n"
            "    return {'status': 'OK', 'verdict': None, 'tracks': {'score': 1.0}, 'details': 'ok'}\n",
            encoding="utf-8",
        )
        cal_file.write_text(
            json.dumps([{"case_id": "c1", "candidate_code": "x=1\n", "expected_status": "OK", "expected_verdict": None}]),
            encoding="utf-8",
        )
        tool_register_question_instrument(
            conn,
            workspace_root=str(ws),
            caller_role="works_engineer",
            session_id="gw-works",
            question_id="Q1",
            instrument_id="inst_disc_once",
            instrument_role="PROBE",
            instrument_rel_path="evaluators/disc_tool.py",
            purpose_one_liner="一次性判别仪",
            usage_manual_md="# 一次性判别仪使用手册\n\n用于在离线环境下对照两个冻结节点的差异并输出标准 JSON 指标。",
        )
        with rw_immediate_tx(conn):
            conn.execute("UPDATE instruments SET is_active = 0 WHERE instrument_id = 'inst_disc_once'")

        up = tool_upgrade_instrument_with_calibration(
            conn,
            workspace_root=str(ws),
            caller_role="works_engineer",
            session_id="gw-works",
            question_id="Q1",
            instrument_id="inst_disc_once",
            new_instrument_rel_path="evaluators/disc_tool.py",
            calibration_suite_rel_path="evaluators/disc_cal.json",
            purpose_one_liner="判别仪 v2",
            usage_manual_md="# 一次性判别仪 v2 手册\n\n重新激活并升级后的判别仪接口，用于复验两个候选构造的精确性能差异。",
        )
        assert up["ok"] is True and (up["data"].get("new_version") or up["data"].get("version")) == 2

        # 37% 反思支持 PIVOT_CONSTRUCTIVE_BET + MEASURED 交班允许不绑定官方 Obs 正常封存
        lead = add_frontier_lead(conn, question_id="Q1", family_id="fam_q1_alpha", goal_md="理论实证推进", lead_kind="EXTEND")
        node = spawn_node_for_frontier_lead(conn, workspace_root=str(ws), lead_id=lead["lead_id"])
        with rw_immediate_tx(conn):
            conn.execute("UPDATE lineage_nodes SET pressure_tokens = 150000 WHERE node_id = ?", (node["node_id"],))
        ref = tool_record_reflection_and_unlock_pull(
            conn,
            caller_role="lineage_companion",
            session_id="gw-comp",
            node_id=node["node_id"],
            turns=[{"question": "是否应跳出局部修补？", "answer": "是的，我准备同时松弛两个默认假设。"}],
            verdict_3state="PIVOT_CONSTRUCTIVE_BET",
            diagnosis_summary_md="转向高杠杆新构造赌注。",
        )
        assert ref["ok"] is True and ref["data"]["verdict_3state"] == "PIVOT_CONSTRUCTIVE_BET"

        ho = tool_submit_node_handoff(
            conn,
            workspace_root=str(ws),
            caller_role="lineage_companion",
            session_id="gw-comp",
            node_id=node["node_id"],
            branch_id=node["branch_id"],
            question_id="Q1",
            about_md="完成独立解析构造与本地无仪器自证验证，确立关键不等式边界。",
            topics=["analytic_bound", "constructive_bet"],
            readme_md="# 研究笔记\n\n" + ("完整记录本代工作直觉、失败复活条件与核心推导证明细节。" * 15),
            evidence_grade="MEASURED",
            obs_ids=[],
        )
        assert ho["ok"] is True and ho["data"]["node_status"] == "SEALED"


def test_5_heterogeneous_model_routing_parse0_and_hot_update(tmp_path: Path) -> None:
    ws, conn = _setup_workspace_and_db(tmp_path)
    with closing(conn):
        policy = {
            "enabled": True,
            "default_strategy": "WEIGHTED_RANDOM",
            "model_pool": [
                {"id": "dsf", "provider": "deepseek-thesis", "model": "deepseek-v4.1-flash", "physical_window": 1000000, "weight": 0.7},
                {"id": "step5", "provider": "stepfun-thesis", "model": "step-5", "physical_window": 256000, "weight": 0.3},
            ],
            "role_policies": {
                "explorer": {"strategy": "WEIGHTED_RANDOM", "pool_ids": ["dsf", "step5"], "weights": {"dsf": 0.7, "step5": 0.3}},
                "lineage_companion": {"strategy": "CONDITIONAL_HETEROGENEOUS", "conditions": {"anti_homophily_with_explorer": True}},
                "library_verifier": {"strategy": "CONDITIONAL_HETEROGENEOUS", "conditions": {"avoid_author_model": True}},
            },
        }
        cleaned = validate_model_routing_policy(policy)
        assert cleaned["enabled"] is True and len(cleaned["model_pool"]) == 2

        # 运行期热更新模型路由策略
        res = operator_command(
            conn,
            operation="set_model_routing",
            actor_source="gw_chief_human",
            details={"model_routing_policy": policy},
            workspace_root=str(ws),
        )
        assert res["status"] == "SETTLED" and res["model_routing_policy"]["default_strategy"] == "WEIGHTED_RANDOM"

        # 绑定节点探索者模型后，路由上下文精确返回给伴随与盲审官做反同构判定
        lead = add_frontier_lead(conn, question_id="Q1", family_id="fam_q1_alpha", goal_md="异构测试", lead_kind="EXTEND")
        node = spawn_node_for_frontier_lead(conn, workspace_root=str(ws), lead_id=lead["lead_id"])
        record_node_model_binding(
            conn,
            node_id=node["node_id"],
            role="explorer",
            binding={"modelId": "dsf", "provider": "deepseek-thesis", "model": "deepseek-v4.1-flash", "effectiveContextWindow": 360000},
        )
        ctx = get_model_routing_context(conn, node_id=node["node_id"], question_id="Q1")
        assert ctx["policy"]["enabled"] is True
        assert ctx["node_explorer_model"]["model"] == "deepseek-v4.1-flash"
        assert ctx["family_primary_models"]["fam_q1_alpha"]["model"] == "deepseek-v4.1-flash"


def test_6_stage2_peer_review_ledger_and_pdf_oa_and_agenda_idempotency(tmp_path: Path, monkeypatch) -> None:
    from core_python.mcp_server import academic_search_engine as ase
    from core_python.mcp_server.tools_verifier_stage2 import tool_submit_stage2_verify_verdict

    ws, conn = _setup_workspace_and_db(tmp_path)
    with closing(conn):
        # 1) 端到端验证 Stage 2 终审写入的 stage2_ledger_json 能完整渲染到 L3-001/PEER_REVIEW.md（非（无条目））
        lead = add_frontier_lead(conn, question_id="Q1", family_id="fam_q1_alpha", goal_md="账本渲染回归测试", lead_kind="EXTEND")
        node = spawn_node_for_frontier_lead(conn, workspace_root=str(ws), lead_id=lead["lead_id"])
        snap = tmp_path / "snap_ledger"
        (snap / "manuscript").mkdir(parents=True, exist_ok=True)
        (snap / "manuscript" / "paper.md").write_text("# 回归测试论文\n\n" + ("这是完整的定理证明与独立验算结果。" * 25), encoding="utf-8")
        now = utc_now_iso()
        rid = "rev_ledger_reg"
        with rw_immediate_tx(conn):
            conn.execute(
                "UPDATE lineage_nodes SET node_status='SEALED', retained_snapshot_abs_path=?, briefing_sealed_at=? WHERE node_id=?",
                (str(snap), now, node["node_id"]),
            )
            conn.execute(
                """
                INSERT INTO review_queue(
                    review_id, question_id, source_node_id, origin_research_node_id, source_type,
                    proposer_session_id, review_status, candidate_tier, spec_revision, stage1_ledger_json, stage1_locked_at,
                    manuscript_title, manuscript_dir_rel_path, artifact_snapshot_abs_path,
                    manuscript_lineage_key, created_at, updated_at
                ) VALUES (?, 'Q1', ?, ?, 'LEVEL1_MANUSCRIPT', 'gw-comp-x', 'STAGE2_BLIND_VERIFY', 'CORE_L3', 0, ?, ?, ?, 'manuscript', ?, ?, ?, ?)
                """,
                (
                    rid,
                    node["node_id"],
                    node["node_id"],
                    json.dumps({"triage_tier": "CORE_L3", "goal_coverage": "STEP_ONLY", "novelty_score": 7, "significance_score": 8, "claims_to_verify": [{"claim_id": "C1"}]}),
                    now,
                    "回归测试论文",
                    str(snap),
                    rid,
                    now,
                    now,
                ),
            )
        import pytest
        from core_python.mcp_server.db_schema import FailClosedError
        for item, reason in (({"claim_id": "C2", "is_verified": True}, "缺少待验主张"),
                             ({"claim_id": "C1"}, "is_verified")):
            with pytest.raises(FailClosedError, match=reason):
                tool_submit_stage2_verify_verdict(
                    conn, workspace_root=str(ws), caller_role="library_verifier", session_id="gw_ver_ledger_111111",
                    review_id=rid, question_id="Q1", verify_verdict="VERIFIED_FULL", rigor_score=9,
                    reviewer_comment_md="检查不完整账本能否误签全通过。",
                    ledger_items=[{**item, "claim": "主定理", "evidence_location_and_quote": "第 3 节"}],
                )
        s2 = tool_submit_stage2_verify_verdict(
            conn,
            workspace_root=str(ws),
            caller_role="library_verifier",
            session_id="gw_ver_ledger_111111",
            review_id=rid,
            question_id="Q1",
            verify_verdict="VERIFIED_FULL",
            rigor_score=9,
            abstract_md="验证 Stage 2 独立红队核验的证据账本可完整无损冻结并渲染至 PEER_REVIEW.md 档案中。",
            exact_verified_scope_md="有限构型精确检验：全量核验 C1 核心定理并独立脚本复现。",
            reviewer_comment_md="Stage 2 核验全部通过。",
            ledger_items=[{"claim": "C1 核心定理精确成立", "verdict": "VERIFIED", "evidence_location_and_quote": "独立重跑脚本 100% 复现"}],
        )
        assert s2["ok"] is True
        entry_id = s2["data"].get("created_l3_id")
        assert entry_id == "L3-001", f"unexpected stage2 data: {s2['data']}"
        pr_md = (Path(s2["data"]["capsule_dir_abs_path"]) / "PEER_REVIEW.md").read_text(encoding="utf-8")
        assert "（无条目）" not in pr_md
        assert "C1 核心定理精确成立" in pr_md and "独立重跑脚本 100% 复现" in pr_md

        # 2) academic_search_engine 遇 PDF 二进制流绝不输出 %PDF- 乱码
        monkeypatch.setattr(
            ase,
            "_http_get_bytes",
            lambda url, **kw: (b"%PDF-1.5\n\xe2\xe3\xcf\xd3binary_garbage_stream", "application/pdf", "utf-8"),
        )
        monkeypatch.setattr(ase, "_extract_pdf_text_best_effort", lambda raw, **kw: ("", ""))
        qres = ase.tool_query_academic_sources(
            conn,
            caller_role="external_surveyor",
            session_id="gw-surv",
            oa_url="https://example.org/paper.pdf",
        )
        assert qres["ok"] is True
        oa_ex = qres["data"]["oa_excerpt"]
        assert oa_ex["read_depth_hint"] == "pdf_binary_unavailable"
        assert "%PDF-" not in oa_ex["excerpt"]

        # 3) inject_conference_agenda 重复注入同一段文字幂等去重，不叠字也不重发帖
        conf = check_and_open_wave_conference(conn, question_id="Q1", force=True)
        assert conf is not None
        cid = conf["conference_id"]
        r1 = operator_command(
            conn,
            operation="inject_conference_agenda",
            actor_source="gw_chief_human",
            details={"conference_id": cid, "human_agenda_md": "请重点核查新界限。"},
            workspace_root=str(ws),
        )
        r2 = operator_command(
            conn,
            operation="inject_conference_agenda",
            actor_source="gw_chief_human",
            details={"conference_id": cid, "human_agenda_md": "请重点核查新界限。"},
            workspace_root=str(ws),
        )
        assert r1["posted_to_board"] is True and r2["posted_to_board"] is False and r2["deduplicated"] is True
        row = conn.execute("SELECT human_agenda_md, board_state_json FROM wave_conferences WHERE conference_id=?", (cid,)).fetchone()
        assert row["human_agenda_md"].count("请重点核查新界限。") == 1
        posts = json.loads(row["board_state_json"] or "{}").get("posts") or []
        assert sum(1 for p in posts if p.get("speech_act") == "HUMAN_AGENDA_INJECTION") == 1

        # 4) submit_node_handoff 收到 JSON null (None) 的 evidence_grade 时自动归一化为 NONE，不陷入死循环
        lead_none = add_frontier_lead(conn, question_id="Q1", family_id="fam_q1_alpha", goal_md="纯理论空值回归", lead_kind="EXTEND")
        node_none = spawn_node_for_frontier_lead(conn, workspace_root=str(ws), lead_id=lead_none["lead_id"])
        ho_none = tool_submit_node_handoff(
            conn,
            workspace_root=str(ws),
            caller_role="lineage_companion",
            session_id="gw-comp-none",
            node_id=node_none["node_id"],
            branch_id=node_none["branch_id"],
            question_id="Q1",
            about_md="纯理论分析节点，无代码工件与仪器观测，仅交接清晰边界。",
            topics=["pure_theory"],
            readme_md="# 纯理论笔记\n\n" + ("完整记录推演边界、反例与下一代最小判别建议。" * 15),
            evidence_grade=None,  # type: ignore[arg-type]
            obs_ids=[],
        )
        assert ho_none["ok"] is True
        g_row = conn.execute("SELECT evidence_grade FROM lineage_nodes WHERE node_id=?", (node_none["node_id"],)).fetchone()
        assert g_row["evidence_grade"] == "NONE"

        # 5) resolve_effective_context_window 读取 model_routing_json.window_safety.default_cap_tokens
        from core_python.mcp_server.mcp_core_helpers import resolve_effective_context_window
        operator_command(
            conn,
            operation="set_model_routing",
            actor_source="gw_chief_human",
            details={
                "model_routing_policy": {
                    "enabled": True,
                    "default_strategy": "UNIFORM_RANDOM",
                    "model_pool": [{"id": "m1", "provider": "p1", "model": "mod1", "physical_window": 1000000}],
                    "window_safety": {"default_cap_tokens": 80000, "min_handoff_reserve_tokens": 10000},
                }
            },
            workspace_root=str(ws),
        )
        assert resolve_effective_context_window(conn) == 80000


def test_r6_ops_hotfixes_bundle(tmp_path: Path):
    """覆盖 R6 实盘扫雷揪出的 5 项 Python 侧真 Bug 回归：
    1) DISCRIMINATOR 0/N 全失败拒绝假结案且不退役仪器；
    2) isolated_runner 注入 GREATWALL_* 路径契约 + raw_file Stage B 超时判 CANDIDATE_ERROR；
    3) blind_sandbox 重写 instruments_readonly/ 宿主机绝对路径至 submission/ 既脱敏又保可执行；
    4) paper_capsule 回退读 stage1_ledger_json.claims_to_verify 不再丢字段；
    5) submit_node_handoff 封存同步更新工作树 README.md 根治退修叶残留母节点 ID。
    """
    import pytest

    from core_python.evaluators.isolated_runner import run_isolated_instrument
    from core_python.mcp_server.control_plane.paper_capsule import freeze_l3_paper_capsule
    from core_python.mcp_server.db_schema import FailClosedError
    from core_python.mcp_server.tools_works import tool_resolve_works_ticket

    ws = tmp_path / "ws_r6_secret_round6"
    (ws / "inputs").mkdir(parents=True, exist_ok=True)
    (ws / "inputs" / "public_data.txt").write_text("42", encoding="utf-8")
    (ws / "evaluators").mkdir(parents=True, exist_ok=True)
    (ws / "evaluators" / "_hidden_calibrations").mkdir(parents=True, exist_ok=True)
    data_dir = tmp_path / "plugin_data_r6"
    os.environ["GREATWALL_PLUGIN_DATA_DIR"] = str(data_dir)
    paths = resolve_storage_paths(str(ws), create_dirs=True)
    conn = open_rw_connection(paths["db_path"], init_schema=True)
    with closing(conn):
        init_parse0_contract(
            conn,
            goal_and_completion_md="# R6 回归测试课题",
            subquestions=["Q1"],
            stage="STAGE2_EVOLVE",
            autonomy_mode="AUTOPILOT",
            max_concurrent_workers=4,
            shared_inputs_rel_paths=["inputs/public_data.txt"],
        )
        now0 = utc_now_iso()
        with rw_immediate_tx(conn):
            conn.execute(
                """
                INSERT INTO method_families(
                    family_id, question_id, mechanism_signature, orthogonal_contrast,
                    family_status, slot_quota, protection_waves_left, created_at
                ) VALUES ('fam_q1_alpha', 'Q1', '几何构造', '正交对照', 'ACTIVE', 2, 1, ?)
                """,
                (now0,),
            )
        lead = add_frontier_lead(conn, question_id="Q1", family_id="fam_q1_alpha", goal_md="R6 回归", lead_kind="EXTEND")
        node = spawn_node_for_frontier_lead(conn, workspace_root=str(ws), lead_id=lead["lead_id"])
        wt = Path(node["worktree_abs_path"])
        (wt / "README.md").write_text("# 旧母节点残留 README node_old_parent\n", encoding="utf-8")
        (wt / "strat.py").write_text("import time\ndef act():\n    time.sleep(5)\n", encoding="utf-8")

        # 5) submit_node_handoff 封存同步覆盖工作树 README.md
        ho = tool_submit_node_handoff(
            conn,
            workspace_root=str(ws),
            caller_role="lineage_companion",
            session_id="gw-comp-r6",
            node_id=node["node_id"],
            branch_id=node["branch_id"],
            question_id="Q1",
            about_md="R6 工作树 README 同步回归节点。",
            topics=["r6_hotfix"],
            readme_md="# 新子节点研究笔记\n\n" + ("这是当前节点的完整交接内容，确认覆盖母节点残留。" * 12),
            evidence_grade="NONE",
            obs_ids=[],
        )
        assert ho["ok"] is True
        wt_readme = (wt / "README.md").read_text(encoding="utf-8")
        assert node["node_id"] in wt_readme and "node_old_parent" not in wt_readme

        # 2) isolated_runner 注入 GREATWALL_* 路径契约 & raw_file 超时归因 CANDIDATE_ERROR
        env_inst = ws / "evaluators" / "env_contract_probe.py"
        env_inst.write_text(
            "import os, pathlib, importlib.util\n"
            "def evaluate(artifact, spec, tier='official'):\n"
            "    inp = os.environ.get('GREATWALL_INPUTS_DIR', '')\n"
            "    val = int((pathlib.Path(inp) / 'public_data.txt').read_text(encoding='utf-8').strip())\n"
            "    if spec.get('run_candidate'):\n"
            "        sp = importlib.util.spec_from_file_location('cand_mod', artifact['artifact_path'])\n"
            "        mod = importlib.util.module_from_spec(sp)\n"
            "        sp.loader.exec_module(mod)\n"
            "        mod.act()\n"
            "    return {'status': 'OK', 'verdict': None, 'tracks': {'public_val': float(val)}, 'details': 'ok'}\n",
            encoding="utf-8",
        )
        ok_env = run_isolated_instrument(
            instrument_path=env_inst,
            instrument_role="PROBE",
            artifact_path=wt / "strat.py",
            spec={"timeout_sec": 10.0, "run_candidate": False},
            artifact_schema="raw_file",
            worktree_root=str(wt),
        )
        assert ok_env["status"] == "OK" and ok_env["tracks"]["public_val"] == 42.0

        to_raw = run_isolated_instrument(
            instrument_path=env_inst,
            instrument_role="PROBE",
            artifact_path=wt / "strat.py",
            spec={"timeout_sec": 1.0, "run_candidate": True},
            artifact_schema="raw_file",
            worktree_root=str(wt),
        )
        assert to_raw["status"] == "CANDIDATE_ERROR", f"raw_file 策略超时应判 CANDIDATE_ERROR，实得 {to_raw}"

        # 1) DISCRIMINATOR 0/N 全失败拒绝假结案且不退役仪器
        broken_disc = ws / "evaluators" / "broken_disc.py"
        broken_disc.write_text(
            "def evaluate(artifact, spec, tier='official'):\n"
            "    if spec.get('cal_ok'):\n"
            "        return {'status': 'OK', 'verdict': None, 'tracks': {'x': 1.0}, 'details': 'cal ok'}\n"
            "    raise FileNotFoundError('missing runtime helper')\n",
            encoding="utf-8",
        )
        cal_fp = ws / "evaluators" / "_hidden_calibrations" / "broken_disc_cal.json"
        cal_fp.write_text(
            json.dumps([{"case_id": "c1", "artifact": {"k": 1}, "spec": {"cal_ok": True}, "expected_status": "OK", "expected_verdict": None}]),
            encoding="utf-8",
        )
        reg_d = tool_register_question_instrument(
            conn,
            workspace_root=str(ws),
            caller_role="works_engineer",
            session_id="gw-works-1",
            question_id="Q1",
            instrument_id="inst_disc_fail",
            instrument_rel_path="evaluators/broken_disc.py",
            purpose_one_liner="判别器回归测试",
            usage_manual_md="# 判别器手册\n\n本仪器仅用于回归测试 0/N 全失败拒结案门禁，输入输出遵循标准 Stage B 契约。",
            instrument_role="PROBE",
            calibration_suite_rel_path="evaluators/_hidden_calibrations/broken_disc_cal.json",
        )
        assert reg_d["ok"] is True
        now = utc_now_iso()
        with rw_immediate_tx(conn):
            conn.execute(
                """
                INSERT INTO works_engineering_queue(
                    ticket_id, question_id, ticket_type, target_node_ids_json, payload_json, status, created_at, updated_at
                ) VALUES ('tkt_disc_zero', 'Q1', 'DISCRIMINATOR', ?, '{"title":"D1 判别"}', 'OPEN', ?, ?)
                """,
                (json.dumps([node["node_id"]]), now, now),
            )
        with pytest.raises(FailClosedError, match="拒绝假结案"):
            tool_resolve_works_ticket(
                conn,
                workspace_root=str(ws),
                caller_role="works_engineer",
                session_id="gw-works-1",
                ticket_id="tkt_disc_zero",
                resolution="RESOLVED",
                resolution_note="尝试按损坏判别器直接结案",
                instrument_id="inst_disc_fail",
                target_node_ids=[node["node_id"]],
            )
        t_row = conn.execute("SELECT status FROM works_engineering_queue WHERE ticket_id='tkt_disc_zero'").fetchone()
        i_row = conn.execute("SELECT is_active FROM instruments WHERE instrument_id='inst_disc_fail'").fetchone()
        assert t_row["status"] == "OPEN" and int(i_row["is_active"]) == 1

        # 3) blind_sandbox 重写 instruments_readonly/ 硬编码宿主机 workspace_root 绝对路径
        leaky_inst = ws / "evaluators" / "leaky_host_path_inst.py"
        leaky_inst.write_text(
            f"HOST_DATA = r'{ws / 'inputs' / 'public_data.txt'}'\n"
            "def evaluate(artifact, spec, tier='official'):\n"
            "    return {'status': 'OK', 'verdict': None, 'tracks': {'v': float(open(HOST_DATA).read().strip())}, 'details': 'ok'}\n",
            encoding="utf-8",
        )
        cal_fp2 = ws / "evaluators" / "_hidden_calibrations" / "leaky_cal.json"
        cal_fp2.write_text(
            json.dumps([{"case_id": "c1", "artifact": {"k": 1}, "expected_status": "OK", "expected_verdict": None}]),
            encoding="utf-8",
        )
        reg_l = tool_register_question_instrument(
            conn,
            workspace_root=str(ws),
            caller_role="works_engineer",
            session_id="gw-works-1",
            question_id="Q1",
            instrument_id="inst_leaky_path",
            instrument_rel_path="evaluators/leaky_host_path_inst.py",
            purpose_one_liner="路径脱敏测试",
            usage_manual_md="# 路径脱敏测试手册\n\n本仪器用于验证盲审沙箱对宿主机绝对路径的安全重写与可执行性。",
            instrument_role="PROBE",
            calibration_suite_rel_path="evaluators/_hidden_calibrations/leaky_cal.json",
        )
        assert reg_l["ok"] is True

        snap = tmp_path / "snap_s1_fallback"
        (snap / "manuscript").mkdir(parents=True, exist_ok=True)
        (snap / "manuscript" / "paper.md").write_text("# 脱敏与账本回退测试\n\n" + ("这是完整的盲审沙箱与回退账本测试文本。" * 20), encoding="utf-8")
        rid = "rev_r6_bundle"
        with rw_immediate_tx(conn):
            conn.execute(
                """
                INSERT INTO review_queue(
                    review_id, question_id, source_node_id, origin_research_node_id, source_type,
                    proposer_session_id, review_status, candidate_tier, spec_revision, stage1_ledger_json, stage1_locked_at,
                    manuscript_title, manuscript_dir_rel_path, artifact_snapshot_abs_path,
                    manuscript_lineage_key, created_at, updated_at
                ) VALUES (?, 'Q1', ?, ?, 'LEVEL1_MANUSCRIPT', 'gw-comp-r6', 'STAGE2_BLIND_VERIFY', 'CORE_L3', 0, ?, ?, ?, 'manuscript', ?, ?, ?, ?)
                """,
                (
                    rid,
                    node["node_id"],
                    node["node_id"],
                    json.dumps(
                        {
                            "claims_to_verify": [
                                {
                                    "statement_md": "S1 关键声明 C1 成立",
                                    "falsification_check_md": "反例脚本复测 0 违例",
                                    "is_verified": True,
                                }
                            ]
                        },
                        ensure_ascii=False,
                    ),
                    now,
                    "脱敏与账本回退测试",
                    str(snap),
                    rid,
                    now,
                    now,
                ),
            )
        sb = stage_blind_review_sandbox(conn, workspace_root=str(ws), review_id=rid, reuse_if_ready=False)
        sb_insts = list((Path(sb["submission_abs_path"]) / "instruments_readonly").glob("*inst_leaky_path*.py"))
        assert len(sb_insts) == 1
        sb_inst_txt = sb_insts[0].read_text(encoding="utf-8")
        assert "ws_r6_secret_round6" not in sb_inst_txt
        # 确认重写后的仪器在盲审沙箱内依然真正可执行！
        ns: dict[str, Any] = {}
        exec(compile(sb_inst_txt, str(sb_insts[0]), "exec"), ns)
        assert ns["evaluate"]({}, {}, "official")["tracks"]["v"] == 42.0

        # 4) paper_capsule 回退读取 stage1_ledger_json.claims_to_verify
        rev_row = conn.execute("SELECT * FROM review_queue WHERE review_id=?", (rid,)).fetchone()
        cap_dir, _manifest = freeze_l3_paper_capsule(
            conn,
            workspace_root=str(ws),
            entry_id="L3-999",
            review_row=rev_row,
            title="脱敏与账本回退测试",
            abstract_md="验证回退账本渲染完整性。",
            exact_verified_scope_md="有限样本全量核验。",
            body_proof_or_code_md="正文略。",
            reviewer_comment_md="回退账本渲染测试评语。",
            rigor_score=8,
            novelty_score=7,
            significance_score=8,
            overall_score=8,
            sandbox_dir=sb["sandbox_abs_path"],
        )
        pr_txt = (Path(cap_dir) / "PEER_REVIEW.md").read_text(encoding="utf-8")
        assert "S1 关键声明 C1 成立" in pr_txt and "反例脚本复测 0 违例" in pr_txt and "[VERIFIED]" in pr_txt

        # 6) family_manage(mode="set_mandate") 在外键开启下不因虚拟 family:<fid> 炸 IntegrityError
        res_mandate = operator_command(
            conn,
            operation="family_manage",
            actor_source="gw_chief_human",
            details={"family_id": "fam_q1_alpha", "mode": "set_mandate", "mandate_md": "全力下压打造 SOTA 算法"},
            workspace_root=str(ws),
        )
        assert res_mandate["status"] == "SETTLED" and res_mandate["mandate_updated"] is True
        m_row = conn.execute("SELECT latest_tree_mandate_md FROM method_families WHERE family_id='fam_q1_alpha'").fetchone()
        assert "SOTA" in str(m_row["latest_tree_mandate_md"])
