"""GreatWall Agent v0.4 跨范式黄金物料库构造器（纯数学定理证明 Q_MATH + 复杂系统建模 Q_MODEL + 可选只读提取第 6 轮切片）。

严守红线：访问历史第 5/6 轮真实数据库时仅使用 `?mode=ro` 只读 URI 备份至测试临时目录，绝不修改原库。
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from core_python.mcp_server.db import init_database_schema
from core_python.mcp_server.db_schema import open_rw_connection, resolve_storage_paths, utc_now_iso


def seed_dual_paradigm_fixture(workspace_dir: str | Path) -> dict[str, Any]:
    """在指定临时工作区灌入『纯数学定理证明 (Q1) + 量化科学建模 (Q2)』双范式 v0.4 黄金物料。"""
    ws = Path(os.path.realpath(str(workspace_dir)))
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "inputs").mkdir(parents=True, exist_ok=True)
    (ws / "inputs" / "problem_statement.md").write_text(
        "# 双范式科学探索基准课题\n\n- Q1：纯图论结构引理证明\n- Q2：受限观测下的最优序贯定位建模\n",
        encoding="utf-8",
    )

    old_data_env = os.environ.get("GREATWALL_PLUGIN_DATA_DIR")
    os.environ["GREATWALL_PLUGIN_DATA_DIR"] = str(ws / "_gw_plugin_data")
    try:
        paths = resolve_storage_paths(str(ws), create_dirs=True)
    finally:
        if old_data_env is None:
            os.environ.pop("GREATWALL_PLUGIN_DATA_DIR", None)
        else:
            os.environ["GREATWALL_PLUGIN_DATA_DIR"] = old_data_env
    conn = open_rw_connection(paths["db_path"], init_schema=True, force_init=True)
    now = utc_now_iso()

    q1_goal = (
        "【Q1 · 纯数学结构定理证明】研究无桥立方图（Bridgeless Cubic Graphs）在不含 Petersen 子式约束下的 "
        "5-圈双覆盖（5-Cycle Double Cover）结构分解：证明任意最小反例必为圈连通度 >= 4 的 snark，"
        "或给出自包含的局部流-圈对偶约化引理。"
    )
    q2_goal = (
        "【Q2 · 开放式科学建模与极值机制】在噪声方位观测与未知作用半径约束下，建立多假设主动信息搜寻的理论下界与构造性策略，"
        "阐明确定性几何交会与信息熵增益之间的相变边界。"
    )

    with conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO parse0_contract(
                contract_id, goal_and_completion_md, subquestions_json, question_order_json,
                autonomy_mode, human_signed_at, stage, stage1_works_checked, latest_spec_revision,
                created_at, updated_at
            ) VALUES ('active', ?, '["Q1","Q2"]', '["Q1","Q2"]', 'AUTOPILOT', ?, 'STAGE2_EVOLVE', 1, 1, ?, ?)
            """,
            (f"{q1_goal}\n\n{q2_goal}", now, now, now),
        )

        for qid, qgoal, mdir in (("Q1", q1_goal, "QUALITATIVE"), ("Q2", q2_goal, "LOWER_BETTER")):
            conn.execute(
                """
                INSERT OR REPLACE INTO subproblem_runtime_state(
                    question_id, question_goal_md, priority_weight, max_active_branches,
                    dispatch_policy, contract_id, desired_state, dispatch_state,
                    active_spec_revision, metric_direction, started_at, updated_at
                ) VALUES (?, ?, 100, 4, 'NORMAL', 'active', 'ACTIVE', 'DISPATCHING', 1, ?, ?, ?)
                """,
                (qid, qgoal, mdir, now, now),
            )

        # 注册科学仪器（含透明手册）
        for iid, qid, role, one_liner in (
            ("inst_q1_snark_checker", "Q1", "VERDICT", "在小阶无桥立方图与已知 snark 族上独立检验可约构型与圈覆盖相容性"),
            ("inst_q2_active_sim", "Q2", "VERDICT", "多随机种子受控几何交会与后验熵减仿真度量仪"),
        ):
            inst_fp = ws / "evaluators" / f"{iid}.py"
            inst_fp.parent.mkdir(parents=True, exist_ok=True)
            inst_fp.write_text(
                "def evaluate(artifact, spec, tier='official'):\n"
                "    return {'status': 'OK', 'verdict': 'PASS', 'tracks': {'verified_cases': 12}, 'details': 'ok'}\n",
                encoding="utf-8",
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO instruments(
                    instrument_id, version, question_id, instrument_role, instrument_rel_path,
                    instrument_sha256, purpose_one_liner, usage_manual_md, artifact_schema,
                    plugin_protocol_version, health_status, is_active, created_at, updated_at
                ) VALUES (?, 1, ?, ?, ?, 'sha_dummy', ?, '# 手册\n定义 def run(public_input) -> dict。', 'python_run', 'v3', 'HEALTHY', 1, ?, ?)
                """,
                (iid, qid, role, f"evaluators/{iid}.py", one_liner, now, now),
            )

        # 外藏经典文献架 [R001]~[R003]
        ext_cards = [
            (
                "R001",
                "Q1",
                "Seymour Nowhere-Zero 6-Flow Theorem (1981)",
                "证明任意有限无割边图（2-edge-connected graph）均承认处处非零 6-流，即存在 ℤ₂ 流与 ℤ₃ 流的张量积分解使其支撑集之并覆盖全部边集，为圈覆盖的代数配对构造提供了经典基础理论骨架。",
                "图 G 有限且无割边（2-edge-connected）。",
                "∃ (f₁, f₂) ∈ F(G; ℤ₂) × F(G; ℤ₃) s.t. supp(f₁) ∪ supp(f₂) = E(G).",
                "Seymour, P. D. (1981). Nowhere-zero 6-flows. JCTB.",
            ),
            (
                "R002",
                "Q1",
                "Kochol Cyclically 5-Edge-Connected Reduction for 5-CDC",
                "系统建立 5-圈双覆盖猜想（5-CDC）的极小反例约化定理：证明任何极小反例必为无桥、围长至少为 5 且圈边连通度至少为 5 的非三边可着色立方图（snark），彻底排除小阶边割拼合情形。",
                "极小反例无桥立方图。",
                "λ_c(G_min) >= 5, girth(G_min) >= 5.",
                "Kochol, M. (2000). Discrete Mathematics.",
            ),
            (
                "R003",
                "Q2",
                "Chernoff Sequential Hypothesis Testing & Information-Directed Sampling",
                "建立受限噪声观测下主动序贯实验设计的渐近最优准则：通过最大化单位行动代价所获取的后验互信息增益（Information-Directed Sampling），统一平衡全局不确定性消减与局部几何精化。",
                "离散或紧致参数空间上的有界似然比观测族。",
                "J(a) = I(Θ; Y_a | H_t) / Cost(a).",
                "Chernoff (1959) & Russo-Van Roy (2014).",
            ),
        ]
        for rid, qid, title, ab_md, pre_md, form_md, cite in ext_cards:
            conn.execute(
                """
                INSERT OR REPLACE INTO external_literature_cards(
                    ref_id, question_id, title, abstract_md, exact_preconditions_md,
                    formulas_or_operators_md, read_depth, support_scope, source_citation, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'full_text', 'DIRECT_PROOF_OR_EXACT_MEASUREMENT', ?, ?)
                """,
                (rid, qid, title, ab_md, pre_md, form_md, cite, now),
            )

        # Q1 三棵正交纯数学学派树（带 Pinned Axioms）
        q1_fams = [
            (
                "fam_q1_groupflow",
                "非阿贝尔群流与 (ℤ₂)² 偶子图覆盖配对",
                "通过代数群同态与余圈正交性构造覆盖，绝不依赖平面嵌入或局部面着色归纳。",
                ["任何含非平凡 3-边割的立方图均可由归纳假设直接拼合 5-CDC", "偶子图族覆盖每条边恰好两次当且仅当特征向量在 (ℤ₂)^k 中零和且非零"],
            ),
            (
                "fam_q1_discharge",
                "极小反例围长下界与局部可约构型放电法（Discharging）",
                "基于局部子图可约性与电荷守恒导出极小反例的度/圈长矛盾，正交于全局代数群流构造。",
                ["极小反例不含长 <= 4 的圈（围长 >= 5）"],
            ),
            (
                "fam_q1_cutdual",
                "奇偶割空间对偶与 T-join 线性规划松弛极点分析",
                "从多面体组合学与奇割约束极点整性切入，寻找阻碍半整数解分裂的拓扑障碍。",
                ["分数圈双覆盖多面体在无桥立方图上恒非空"],
            ),
        ]
        for fid, sig, contrast, axioms in q1_fams:
            conn.execute(
                """
                INSERT OR REPLACE INTO method_families(
                    family_id, question_id, mechanism_signature, orthogonal_contrast,
                    pinned_axioms_json, family_status, slot_quota, protection_waves_left, created_at
                ) VALUES (?, 'Q1', ?, ?, ?, 'ACTIVE', 1, 0, ?)
                """,
                (fid, sig, contrast, json.dumps(axioms, ensure_ascii=False), now),
            )

        # Q2 学派树（用于构造多叉深树 <4KB 压测）
        conn.execute(
            """
            INSERT OR REPLACE INTO method_families(
                family_id, question_id, mechanism_signature, orthogonal_contrast,
                pinned_axioms_json, family_status, slot_quota, protection_waves_left, created_at
            ) VALUES (
                'fam_q2_geom_info', 'Q2',
                '可行域楔形交集体积收缩率驱动的几何-信息对偶主动定位',
                '直接度量可行多边形最坏直径收缩，不依赖高维粒子滤波近似。',
                ?, 'ACTIVE', 2, 0, ?
            )
            """,
            (json.dumps(["单次无信号观测在未知半径下仅能排除保守内切圆 r_min 区域"], ensure_ascii=False), now),
        )

        # 在 fam_q2_geom_info 下灌入 26 个多叉演化节点，验证大树渲染 < 4KB！
        parent_id = None
        for i in range(1, 27):
            nid = f"node_q2_{i:03d}"
            wt_p = ws / "worktrees" / nid
            wt_p.mkdir(parents=True, exist_ok=True)
            (wt_p / "tools").mkdir(exist_ok=True)
            (wt_p / "tools" / f"wedge_op_{i}.py").write_text("def shrink(poly): return poly\n", encoding="utf-8")
            if i == 1:
                p_id = None
                gen = 1
            elif i <= 10:
                p_id = f"node_q2_{i - 1:03d}"
                gen = i
            else:
                # 制造丰富多叉分枝与剪枝旁系
                branch_anchor = (i % 8) + 1
                p_id = f"node_q2_{branch_anchor:03d}"
                gen = branch_anchor + 1
            is_pruned = 1 if (i > 12 and i % 3 == 0) else 0
            tree_ver = 1 if i in (4, 9) else 0
            status = "EXPLORING" if i == 26 else "SEALED"
            sealed_at = None if i == 26 else now
            conn.execute(
                """
                INSERT OR REPLACE INTO lineage_nodes(
                    node_id, question_id, branch_id, family_id, parent_node_id, generation,
                    branch_kind, briefing_sealed_at, node_status, worktree_abs_path,
                    evidence_grade, spawn_guidance_md, explorer_summary_md, about_md,
                    topics_json, readme_md, headline_summary, packages_json,
                    tree_verified, verifier_receipt_md, active_claim_md, is_pruned,
                    created_at, updated_at
                ) VALUES (?, 'Q2', ?, 'fam_q2_geom_info', ?, ?, 'PURE', ?, ?, ?, 'MEASURED', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    nid,
                    f"fam_q2_geom_info:{nid[-3:]}",
                    p_id,
                    gen,
                    sealed_at,
                    status,
                    str(wt_p),
                    "聚焦验证正交基线测角对狭长可行多边形主轴的二分截断效率。",
                    f"已完成第 {i} 代楔形收缩实验并确认最坏情况界。",
                    f"确立第 {i} 代可行多边形横向测角二分截断准则，消除共线退化盲区。",
                    json.dumps(["wedge-intersection", f"bisection-g{gen}"], ensure_ascii=False),
                    f"# 节点 {nid} 研究手记\n\n通过构造正交基线判据，证明当可行域长宽比 > 4 时横向跨步优于顺向逼近。",
                    "长宽比>4横向跨步定理" if i == 6 else "",
                    json.dumps([f"tools/wedge_op_{i}.py"], ensure_ascii=False),
                    tree_ver,
                    "独立复核确认局部几何不等式无误，归入本树微仓库。" if tree_ver else "",
                    "验证边界未知半径下的保守圆环排除引理" if status == "EXPLORING" else "",
                    is_pruned,
                    now,
                    now,
                ),
            )

        # 在 Q1 灌入 3 个独立学派前线节点 + 1 篇在役 CORE L3 + 1 条 L2 反例 + 1 期《馆藏生态地图》
        q1_nodes = [
            (
                "node_q1_flow_g2",
                "fam_q1_groupflow",
                "构造基于 Seymour 6-流正交 3-流支撑集配对的局部可扩充充分条件。",
                ["nowhere-zero-flow", "2-factor-pairing"],
                "# 群流配对研究手记\n\n我们将 6-流分解为偶子图 C₂ 与 3-流支撑集，证明当奇圈交图无 K₄ 子图时可直接扩充为 5-CDC；但在含交错弦环时遇到奇偶阻塞。",
            ),
            (
                "node_q1_disc_g2",
                "fam_q1_discharge",
                "证明极小反例中任意两个相邻 5-圈不可共享含度3过渡点的对称双耳构型。",
                ["discharging", "reducible-configuration"],
                "# 局部可约构型手记\n\n通过 Kempe 链交换严密排除了双相邻 5-圈共享过渡弦的构型；当前卡在全 6-圈与 7-圈均匀局部曲率零平衡情形。",
            ),
            (
                "node_q1_dual_g1",
                "fam_q1_cutdual",
                "刻画分数圈覆盖多面体半整数极点的奇割紧约束族，排除奇树割平凡退化。",
                ["polyhedral-duality", "odd-cut-lattice"],
                "# 奇割多面体对偶手记\n\n分析 LP 松弛极点发现：半整数极点必然对应某个 4-正则收缩图上的 Euler 奇分拆，正准备与群流支撑集建立同构映射。",
            ),
        ]
        for nid, fid, about, topics, readme in q1_nodes:
            wt_p = ws / "worktrees" / nid
            wt_p.mkdir(parents=True, exist_ok=True)
            conn.execute(
                """
                INSERT OR REPLACE INTO lineage_nodes(
                    node_id, question_id, branch_id, family_id, parent_node_id, generation,
                    branch_kind, briefing_sealed_at, node_status, worktree_abs_path,
                    evidence_grade, about_md, topics_json, readme_md, created_at, updated_at
                ) VALUES (?, 'Q1', ?, ?, NULL, 2, 'PURE', ?, 'SEALED', ?, 'MEASURED', ?, ?, ?, ?, ?)
                """,
                (nid, f"{fid}:tip", fid, now, str(wt_p), about, json.dumps(topics), readme, now, now),
            )

        # 插入已过审 review_queue 以满足 L3 硬触发器 trg_l3_require_verified_review
        conn.execute(
            """
            INSERT OR REPLACE INTO review_queue(
                review_id, question_id, source_node_id, source_type, proposer_session_id,
                review_status, manuscript_title, rigor_score, novelty_score, significance_score,
                stage1_ledger_json, stage1_locked_at, final_locked_at, final_verdict,
                created_at, updated_at
            ) VALUES (
                'rev_q1_001', 'Q1', 'node_q1_disc_g2', 'SNAPSHOT_MANUSCRIPT', 'sess_disc',
                'CLOSED_ACCEPTED', '双相邻 5-圈对称双耳构型的 Kempe 链可约性引理', 9, 8, 8,
                '{"verdict":"PASS"}', ?, ?, 'ACCEPT', ?, ?
            )
            """,
            (now, now, now, now),
        )
        cap_dir = paths["library_capsules_dir"] / "L3-001"
        cap_dir.mkdir(parents=True, exist_ok=True)
        (cap_dir / "paper.md").write_text("# 双相邻 5-圈可约性引理\n\n" + ("严谨组合证明正文段落。\n" * 120), encoding="utf-8")
        (cap_dir / "CAPSULE_API.md").write_text(
            "# CAPSULE_API: `check_twin_pentagon_reducible(graph_adj)`\n- 输入：立方图邻接表\n- 输出：可约构型匹配的边集或 `None`\n",
            encoding="utf-8",
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO internal_research_ledger(
                entry_id, question_id, ledger_type, l3_entry_kind, goal_coverage,
                entry_tier, updates_baseline, capsule_api_md, verified_spec_revision,
                author_node_id, author_branch_id, author_family_id,
                rigor_score, novelty_score, significance_score, overall_score,
                title, abstract_md, exact_verified_scope_md, body_proof_or_code_md,
                capsule_dir_abs_path, capsule_manifest_json, verified_review_id, is_active, created_at
            ) VALUES (
                'L3-001', 'Q1', 'L3_VERIFIED', 'POS_THEOREM', 'PARTIAL_OR_LEMMA',
                'CORE', 1, ?, 1,
                'node_q1_disc_g2', 'fam_q1_discharge:tip', 'fam_q1_discharge',
                9, 8, 8, 8.4,
                '双相邻 5-圈对称双耳构型的 Kempe 链可约性引理',
                '证明极小反例中不可能存在共享过渡弦的双相邻 5-圈构型，并给出线性时间构型检测器。',
                '圈边连通度 >= 5 的无桥立方图极小反例。',
                ?, ?, '{"files":["paper.md","CAPSULE_API.md"]}', 'rev_q1_001', 1, ?
            )
            """,
            (
                (cap_dir / "CAPSULE_API.md").read_text(encoding="utf-8"),
                (cap_dir / "paper.md").read_text(encoding="utf-8"),
                str(cap_dir),
                now,
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO internal_research_ledger(
                entry_id, question_id, ledger_type, entry_tier, l2_category,
                title, abstract_md, exact_refuted_scope_md, body_proof_or_code_md, is_active, created_at
            ) VALUES (
                'L2-001', 'Q1', 'L2_FAILURE_RECORD', '', 'REFUTED',
                '反例：任意 3-流支撑集补图可直接贪心分解为两族不交偶圈的猜想不成立',
                '在 18 阶 Blanuša snark 局部块上构造出唯一强迫冲突环，证伪无回溯贪心配对猜想。',
                '含交错奇弦环的无 3-边着色块。',
                '显式构造 18 阶反例邻接表验证冲突。', 1, ?
            )
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO subproblem_archive_maps(
                map_id, question_id, revision, archive_map_md, cited_entry_ids_json, trigger_reason, created_at
            ) VALUES (
                'amap_q1_r1', 'Q1', 1,
                '### Q1 馆藏生态地图 (Rev 1)\n- **已确立阶梯**：`L3-001` 排除了极小反例中的双相邻 5-圈对称双耳构型；外藏 `R001`/`R002` 提供了 6-流代数基底与圈连通度 >=5 归约。\n- **已证伪禁区**：`L2-001` 证明对 3-流支撑集做朴素贪心配对在 Blanuša 块上必遇奇弦阻塞。\n- **开放空白区**：群流余圈空间与多面体半整数极点（奇割对偶）之间的精确阻塞同构尚未打通。',
                '["L3-001","L2-001","R001","R002"]', 'INITIAL_SEED', ?
            )
            """,
            (now,),
        )

    conn.close()
    return {"workspace_root": str(ws), "db_path": str(paths["db_path"])}


def clone_round6_readonly_to_v04(src_db_path: str | Path, dst_workspace_dir: str | Path) -> dict[str, Any]:
    """以只读 URI (`?mode=ro`) 备份历史第 6 轮数据库至临时目录，并执行 v0.4 净室迁移用于真实规模切片回放。"""
    src = Path(src_db_path)
    if not src.is_file():
        raise FileNotFoundError(f"未找到历史切片数据库: {src}")
    ws = Path(os.path.realpath(str(dst_workspace_dir)))
    old_data_env = os.environ.get("GREATWALL_PLUGIN_DATA_DIR")
    os.environ["GREATWALL_PLUGIN_DATA_DIR"] = str(ws / "_gw_plugin_data")
    try:
        paths = resolve_storage_paths(str(ws), create_dirs=True)
    finally:
        if old_data_env is None:
            os.environ.pop("GREATWALL_PLUGIN_DATA_DIR", None)
        else:
            os.environ["GREATWALL_PLUGIN_DATA_DIR"] = old_data_env
    ro_conn = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(str(paths["db_path"]))
    try:
        ro_conn.backup(dst_conn)
    finally:
        ro_conn.close()
        dst_conn.close()

    rw_conn = open_rw_connection(paths["db_path"], init_schema=True, force_init=True)
    init_database_schema(rw_conn)
    node_count = int(rw_conn.execute("SELECT COUNT(*) FROM lineage_nodes").fetchone()[0])
    rw_conn.close()
    return {
        "workspace_root": str(ws),
        "db_path": str(paths["db_path"]),
        "migrated_node_count": node_count,
    }
