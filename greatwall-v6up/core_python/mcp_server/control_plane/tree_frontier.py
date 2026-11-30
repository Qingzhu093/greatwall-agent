"""控制面子域（v0.3.4）：多游标学派谱系树、Top-K 有界前沿池、前置条件硬校验、六级查馆隔离与祖先证伪实时预警。"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import stat
import uuid
from pathlib import Path
from typing import Any

from ..db_schema import (
    ALLOWED_LEAD_KINDS,
    ALLOWED_LEAD_SOURCES,
    ERR_AUTH,
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    rw_immediate_tx,
    utc_now_iso,
)
from ..mcp_core_helpers import load_runtime_config, record_fact_edge
from .effects_outbox import enqueue_runtime_effect
from .subproblem_locks import get_subproblem_active_spec_revision
from .tree_worktree_prep import (
    _copy_dir_clean,
    _set_tree_readonly,
    prepare_node_worktree as _prepare_node_worktree,
    write_published_markers_to_worktree,
)

__all__ = [
    "add_frontier_lead",
    "count_active_chore_shovels_in_family",
    "count_active_shovels_in_family",
    "count_active_shovels_in_question",
    "ensure_parse0_seed_trees",
    "has_active_wave_conference",
    "propagate_ancestor_invalidation_alerts",
    "reconcile_tree_frontier_spawns",
    "resolve_library_access_tier",
    "spawn_node_for_frontier_lead",
    "write_published_markers_to_worktree",
]

_COMPANION_OPEN_LEAD_WINDOW_CAP = 5
_PURE_PACKAGING_RE = re.compile(r"^(?:仅|只)?(?:粘贴|补齐表\s*\d+|重打包|修改摘要措辞|不做新实验|别做新实验)")


def _slugify_id(raw: str, prefix: str = "fam") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(raw or "").strip()).strip("_")
    if not cleaned:
        return f"{prefix}_{uuid.uuid4().hex[:8]}"
    return cleaned[:48]


def add_frontier_lead(
    conn: sqlite3.Connection,
    *,
    question_id: str,
    family_id: str,
    goal_md: str,
    lead_kind: str = "EXTEND",
    created_by_source: str = "companion",
    source_node_id: str | None = None,
    anchor_node_id: str | None = None,
    secondary_node_ids: list[str] | None = None,
    target_review_id: str | None = None,
    requires: list[str] | None = None,
    priority: int = 100,
) -> dict[str, Any]:
    """向学派树 `tree_frontier_leads` 写入待挖前沿；伴随自拟普通前沿实行每树 Top-5 有界滚动窗口。"""
    kind_u = str(lead_kind or "EXTEND").strip().upper()
    if kind_u not in ALLOWED_LEAD_KINDS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 lead_kind={lead_kind!r}，允许值: {sorted(ALLOWED_LEAD_KINDS)}")
    src_l = str(created_by_source or "companion").strip().lower()
    if src_l not in ALLOWED_LEAD_SOURCES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 created_by_source={created_by_source!r}")
    clean_goal = str(goal_md or "").strip()
    if not clean_goal:
        raise FailClosedError(ERR_INVALID_INPUT, "前沿目标 goal_md 不能为空")
    if src_l == "companion" and kind_u != "REVISE_MANUSCRIPT" and _PURE_PACKAGING_RE.search(clean_goal):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            "主线探索前沿禁止提交纯文书粘贴/禁止实验类杂务（退修请显式使用 lead_kind='REVISE_MANUSCRIPT'）",
        )

    sec_ids = [str(x).strip() for x in (secondary_node_ids or []) if str(x).strip()]
    clean_reqs = [str(r).strip() for r in (requires or []) if str(r).strip()]
    if kind_u == "INTRA_MERGE":
        if not anchor_node_id or not sec_ids:
            raise FailClosedError(ERR_INVALID_INPUT, "INTRA_MERGE 必须同时指定 anchor_node_id 与非空 secondary_node_ids")
        for nid in [anchor_node_id, *sec_ids]:
            nrow = conn.execute("SELECT family_id FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
            if nrow is None or str(nrow["family_id"] or "") != str(family_id):
                raise FailClosedError(ERR_AUTH, f"树内融合拦截：节点 {nid!r} 不属于本学派树 {family_id!r}")

    lead_id = f"lead_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO tree_frontier_leads(
            lead_id, question_id, family_id, source_node_id, created_by_source,
            lead_kind, anchor_node_id, secondary_node_ids_json, target_review_id, requires_json,
            goal_md, priority, status, claimed_by_node_id, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', NULL, ?, ?)
        """,
        (
            lead_id,
            str(question_id),
            str(family_id),
            source_node_id,
            src_l,
            kind_u,
            anchor_node_id,
            json.dumps(sec_ids, ensure_ascii=False),
            target_review_id,
            json.dumps(clean_reqs, ensure_ascii=False),
            clean_goal[:4000],
            int(priority),
            now,
            now,
        ),
    )

    # CHG-04：伴随自拟主线前沿执行树级 Top-5 有界滚动窗口，超出自动转 SUPERSEDED（防陈年队列堆积）
    if src_l == "companion" and kind_u != "REVISE_MANUSCRIPT":
        overflow_rows = conn.execute(
            """
            SELECT lead_id FROM tree_frontier_leads
            WHERE family_id = ? AND status = 'OPEN'
              AND created_by_source = 'companion' AND lead_kind != 'REVISE_MANUSCRIPT'
            ORDER BY priority DESC, created_at DESC
            LIMIT -1 OFFSET ?
            """,
            (str(family_id), _COMPANION_OPEN_LEAD_WINDOW_CAP),
        ).fetchall()
        for orow in overflow_rows:
            conn.execute(
                "UPDATE tree_frontier_leads SET status = 'SUPERSEDED', updated_at = ? WHERE lead_id = ?",
                (now, str(orow["lead_id"])),
            )

    return {
        "lead_id": lead_id,
        "question_id": str(question_id),
        "family_id": str(family_id),
        "lead_kind": kind_u,
        "anchor_node_id": anchor_node_id,
        "secondary_node_ids": sec_ids,
        "target_review_id": target_review_id,
        "requires": clean_reqs,
        "priority": int(priority),
        "status": "OPEN",
    }


def spawn_node_for_frontier_lead(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    lead_id: str,
    branch_kind: str | None = None,
    operator_named: bool = False,
    blueprint_md: str = "",
) -> dict[str, Any]:
    """单写者事务内原子预认领指定 `OPEN` 前沿点 -> `CLAIMED`，创建独占节点工作树并入队 `SPAWN_PAIR`。"""
    now = utc_now_iso()
    wt_dir: Path | None = None
    try:
        with rw_immediate_tx(conn):
            lead = conn.execute(
                "SELECT * FROM tree_frontier_leads WHERE lead_id = ? AND status = 'OPEN'",
                (lead_id,),
            ).fetchone()
            if lead is None:
                raise FailClosedError(ERR_CONFLICT, f"前沿任务 {lead_id!r} 不存在或已被其他铲子认领")

            qid = str(lead["question_id"])
            fid = str(lead["family_id"])
            fam = conn.execute("SELECT * FROM method_families WHERE family_id = ?", (fid,)).fetchone()
            if fam is None:
                raise FailClosedError(ERR_NOT_FOUND, f"学派树 {fid!r} 不存在")
            if str(fam["family_status"]) != "ACTIVE":
                raise FailClosedError(ERR_LOCKED, f"学派树 {fid!r} 状态为 {fam['family_status']}，不可认领新铲子")

            anchor_id = str(lead["anchor_node_id"] or "").strip() or None
            anchor_row = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (anchor_id,)).fetchone() if anchor_id else None
            secondary_intra = json.loads(lead["secondary_node_ids_json"] or "[]")
            cross_donors = json.loads(fam["donor_node_ids_json"] or "[]") if "donor_node_ids_json" in fam.keys() else []
            lead_reqs = json.loads(lead["requires_json"] or "[]") if "requires_json" in lead.keys() else []

            next_gen = (int(anchor_row["generation"]) + 1) if anchor_row is not None else 1
            eff_kind = branch_kind
            if not eff_kind:
                if str(lead["created_by_source"]) == "chief_human" and next_gen == 1:
                    eff_kind = "HUMAN_SEEDED"
                elif cross_donors and next_gen == 1:
                    eff_kind = "SYNTHESIS"
                elif anchor_row is not None and str(anchor_row["branch_kind"] or "") == "SYNTHESIS":
                    eff_kind = "SYNTHESIS"
                else:
                    eff_kind = "PURE"

            node_id = f"node_{qid.lower()}_{uuid.uuid4().hex[:8]}"
            if anchor_row is not None and str(lead["lead_kind"]) == "EXTEND":
                branch_id = str(anchor_row["branch_id"])
            else:
                branch_id = f"{fid}:{node_id[-6:]}"

            q_rev = get_subproblem_active_spec_revision(conn, qid)
            comp_sid = f"gw-comp-{node_id}"
            sec_donor_col = cross_donors[1] if len(cross_donors) > 1 else (cross_donors[0] if cross_donors else None)

            rev_reqs_json = "[]"
            target_rev_id = str(lead["target_review_id"] or "").strip()
            if target_rev_id:
                rrow = conn.execute("SELECT revision_requests_json FROM review_queue WHERE review_id = ?", (target_rev_id,)).fetchone()
                if rrow and rrow["revision_requests_json"]:
                    rev_reqs_json = str(rrow["revision_requests_json"])

            wt_dir = _prepare_node_worktree(
                conn,
                workspace_root=workspace_root,
                node_id=node_id,
                question_id=qid,
                family_row=fam,
                anchor_node=anchor_row,
                secondary_intra_ids=secondary_intra,
                cross_donor_ids=cross_donors if next_gen == 1 else [],
                blueprint_md=blueprint_md,
            )

            conn.execute(
                """
                INSERT INTO lineage_nodes(
                    node_id, question_id, branch_id, family_id, parent_node_id, generation,
                    branch_kind, protection_generations_left, companion_session_id,
                    secondary_donor_node_id, node_status, control_state, control_generation,
                    worktree_abs_path, mechanism_summary, evidence_grade,
                    active_claim_md, intra_merge_node_ids_json, requires_json, is_pruned,
                    spec_revision, last_revision_requests_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'EXPLORING', 'AUTO_RUNNING', 1, ?, ?, 'NONE', ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    node_id,
                    qid,
                    branch_id,
                    fid,
                    anchor_id,
                    next_gen,
                    eff_kind,
                    int(fam["protection_waves_left"] or 1) if "protection_waves_left" in fam.keys() else 1,
                    comp_sid,
                    sec_donor_col,
                    str(wt_dir),
                    str(fam["mechanism_signature"] or "")[:200],
                    str(lead["goal_md"] or "")[:2000],
                    json.dumps(secondary_intra, ensure_ascii=False),
                    json.dumps(lead_reqs, ensure_ascii=False),
                    q_rev,
                    rev_reqs_json,
                    now,
                    now,
                ),
            )
            conn.execute(
                "UPDATE tree_frontier_leads SET status = 'CLAIMED', claimed_by_node_id = ?, updated_at = ? WHERE lead_id = ?",
                (node_id, now, lead_id),
            )
            for sid in secondary_intra:
                record_fact_edge(
                    conn,
                    source_id=node_id,
                    target_id=sid,
                    edge_type="INTRA_TREE_MERGE",
                    edge_track="CLAIM_DECLARED",
                    metadata={"family_id": fid, "lead_id": lead_id},
                )
            enqueue_runtime_effect(
                conn,
                effect_key=f"spawn:{node_id}",
                kind="SPAWN_PAIR",
                target_type="NODE",
                target_id=node_id,
                target_generation=1,
                payload={
                    "node_id": node_id,
                    "question_id": qid,
                    "family_id": fid,
                    "branch_id": branch_id,
                    "lead_id": lead_id,
                    "operator_named": bool(operator_named),
                },
            )
    except BaseException:
        if wt_dir is not None and wt_dir.exists():
            shutil.rmtree(
                wt_dir,
                onexc=lambda fn, p, _exc: (os.chmod(p, stat.S_IWRITE), fn(p)),
            )
        raise

    return {
        "node_id": node_id,
        "question_id": qid,
        "family_id": fid,
        "branch_id": branch_id,
        "generation": next_gen,
        "branch_kind": eff_kind,
        "lead_id": lead_id,
        "worktree_abs_path": str(wt_dir),
        "active_claim_md": str(lead["goal_md"] or ""),
    }


def has_active_wave_conference(conn: sqlite3.Connection, question_id: str) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM wave_conferences
        WHERE question_id = ?
          AND status NOT IN ('COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED')
        LIMIT 1
        """,
        (str(question_id),),
    ).fetchone()
    return row is not None


def count_active_chore_shovels_in_family(conn: sqlite3.Connection, family_id: str) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM lineage_nodes n
        WHERE n.family_id = ?
          AND n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED')
          AND COALESCE(n.is_pruned, 0) = 0
          AND EXISTS (
              SELECT 1 FROM tree_frontier_leads l
              WHERE l.claimed_by_node_id = n.node_id AND l.lead_kind = 'REVISE_MANUSCRIPT'
          )
        """,
        (str(family_id),),
    ).fetchone()
    return int(row["cnt"] or 0) if row else 0


def count_active_shovels_in_family(conn: sqlite3.Connection, family_id: str) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM lineage_nodes n
        WHERE n.family_id = ?
          AND n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED')
          AND COALESCE(n.is_pruned, 0) = 0
          AND NOT EXISTS (
              SELECT 1 FROM tree_frontier_leads l
              WHERE l.claimed_by_node_id = n.node_id AND l.lead_kind = 'REVISE_MANUSCRIPT'
          )
        """,
        (str(family_id),),
    ).fetchone()
    return int(row["cnt"] or 0) if row else 0


def count_active_shovels_in_question(conn: sqlite3.Connection, question_id: str) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM lineage_nodes n
        WHERE n.question_id = ?
          AND n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND COALESCE(n.control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED')
          AND COALESCE(n.is_pruned, 0) = 0
          AND NOT EXISTS (
              SELECT 1 FROM tree_frontier_leads l
              WHERE l.claimed_by_node_id = n.node_id AND l.lead_kind = 'REVISE_MANUSCRIPT'
          )
        """,
        (str(question_id),),
    ).fetchone()
    return int(row["cnt"] or 0) if row else 0


def _pick_ready_open_lead(
    conn: sqlite3.Connection,
    family_id: str,
    *,
    revise_only: bool,
) -> str | None:
    """在指定学派树中选择优先级最高且 `requires_json` 前置条件已满足的 `OPEN` 前沿。"""
    from .scheduler_rules import check_branch_requires_satisfied

    op = "=" if revise_only else "!="
    rows = conn.execute(
        f"""
        SELECT lead_id, COALESCE(requires_json, '[]') AS requires_json
        FROM tree_frontier_leads
        WHERE family_id = ? AND status = 'OPEN' AND lead_kind {op} 'REVISE_MANUSCRIPT'
        ORDER BY priority DESC, created_at ASC
        """,
        (str(family_id),),
    ).fetchall()
    for r in rows:
        try:
            reqs = json.loads(r["requires_json"] or "[]")
        except Exception:
            reqs = []
        ok, _ = check_branch_requires_satisfied(conn, reqs)
        if ok:
            return str(r["lead_id"])
    return None


def reconcile_tree_frontier_spawns(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    question_id: str | None = None,
) -> list[dict[str, Any]]:
    """巡检活跃学派树并发配额：校验 requires_json 后原子预认领最高优就绪 `OPEN` 前沿拉起新节点。"""
    p0 = conn.execute("SELECT stage FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    if p0 is None or str(p0["stage"] or "") not in ("STAGE1_PARSE0", "STAGE2_EVOLVE"):
        return []
    closure = conn.execute("SELECT human_stop_requested_at FROM project_closure_state WHERE id = 1").fetchone()
    if closure is not None and str(closure["human_stop_requested_at"] or "").strip():
        return []

    q_filter = str(question_id or "").strip()
    if q_filter:
        q_rows = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (q_filter,)).fetchall()
    else:
        q_rows = conn.execute(
            "SELECT * FROM subproblem_runtime_state ORDER BY priority_weight DESC, question_id ASC"
        ).fetchall()

    from .operator_policy import active_arrangements, effective_policy
    from .scheduler_rules import get_question_order_status

    arrs = active_arrangements(conn)
    order_status = get_question_order_status(conn)
    spawned: list[dict[str, Any]] = []

    for qrow in q_rows:
        qid = str(qrow["question_id"])
        if str(qrow["dispatch_state"] or "DISPATCHING") != "DISPATCHING":
            continue
        if not order_status.get(qid, {}).get("unlocked", True):
            continue
        q_pol = effective_policy(arrs, question_id=qid, base=dict(qrow))
        if str(q_pol.get("dispatch_policy", "NORMAL")) != "NORMAL":
            continue
        if has_active_wave_conference(conn, qid):
            continue

        max_q_shovels = max(1, int(q_pol.get("max_active_branches", qrow["max_active_branches"] or 3)))
        cur_q_shovels = count_active_shovels_in_question(conn, qid)

        active_fams = conn.execute(
            "SELECT * FROM method_families WHERE question_id = ? AND family_status = 'ACTIVE' ORDER BY created_at ASC",
            (qid,),
        ).fetchall()

        # 1) 每棵活跃树按需 +1 退修短槽
        for fam in active_fams:
            fid = str(fam["family_id"])
            if count_active_chore_shovels_in_family(conn, fid) >= 1:
                continue
            rev_lead_id = _pick_ready_open_lead(conn, fid, revise_only=True)
            if rev_lead_id is not None:
                spawned.append(spawn_node_for_frontier_lead(conn, workspace_root=workspace_root, lead_id=rev_lead_id))

        if cur_q_shovels >= max_q_shovels:
            continue

        # 2) 主线研究槽位补齐（严格遵循 sum(k_i) <= M，slot_quota == 0 为可逆休耕不拉新主线铲子）
        for fam in active_fams:
            if cur_q_shovels >= max_q_shovels:
                break
            fid = str(fam["family_id"])
            quota = max(0, int(fam["slot_quota"] or 0))
            if quota <= 0:
                continue
            in_fam = count_active_shovels_in_family(conn, fid)
            while in_fam < quota and cur_q_shovels < max_q_shovels:
                next_lead_id = _pick_ready_open_lead(conn, fid, revise_only=False)
                if next_lead_id is None:
                    break
                spawned.append(spawn_node_for_frontier_lead(conn, workspace_root=workspace_root, lead_id=next_lead_id))
                in_fam += 1
                cur_q_shovels += 1

    return spawned


def ensure_parse0_seed_trees(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
) -> dict[str, Any]:
    """根据 `parse0_contract.seed_families_json` 幂等建立首批正交学派树；当子题上限 M>=4 且未显式指定满配时默认留 1 机动席。"""
    p0 = conn.execute(
        "SELECT subquestions_json, seed_families_json, goal_and_completion_md FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    if p0 is None:
        return {"created_families": [], "spawned_nodes": []}

    subqs = json.loads(p0["subquestions_json"] or "[]")
    default_q = str(subqs[0]) if subqs else "Q1"
    raw_seeds_parsed = json.loads(p0["seed_families_json"] or "[]")
    raw_seeds: list[Any] = []
    if isinstance(raw_seeds_parsed, list):
        raw_seeds = raw_seeds_parsed
    elif isinstance(raw_seeds_parsed, dict):
        for sq, items in raw_seeds_parsed.items():
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        raw_seeds.append({"question_id": sq, **item})
                    elif isinstance(item, str) and item.strip():
                        raw_seeds.append({"question_id": sq, "mechanism_signature": item.strip()})
    if not raw_seeds:
        return {"created_families": [], "spawned_nodes": []}

    from .operator_policy import active_arrangements, effective_policy

    cfg = load_runtime_config()
    arrs = active_arrangements(conn)
    parsed_by_q: dict[str, list[dict[str, Any]]] = {}
    for idx, item in enumerate(raw_seeds):
        if isinstance(item, str):
            sig = item.strip()
            if not sig:
                continue
            qid = default_q
            parsed_by_q.setdefault(qid, []).append(
                {
                    "fid": _slugify_id(f"fam_{qid.lower()}_seed{idx + 1}", "fam"),
                    "sig": sig,
                    "contrast": f"Parse 0 种子正交方向 #{idx + 1}",
                    "explicit_quota": None,
                    "goal_md": f"围绕 Parse 0 种子方向 `{sig}` 开展首代探索与实证验证。",
                }
            )
        elif isinstance(item, dict):
            qid = str(item.get("question_id") or default_q).strip() or default_q
            sig = str(item.get("mechanism_signature") or item.get("signature") or item.get("name") or "").strip()
            if not sig:
                continue
            raw_fid = str(item.get("family_id") or "").strip()
            fid = _slugify_id(raw_fid, "fam") if raw_fid else _slugify_id(f"fam_{qid.lower()}_seed{idx + 1}", "fam")
            contrast = str(item.get("orthogonal_contrast") or item.get("contrast") or f"Parse 0 种子正交方向 #{idx + 1}").strip()
            exp_q = int(item["slot_quota"]) if "slot_quota" in item and item["slot_quota"] is not None else None
            goal_md = str(item.get("seed_goal_md") or item.get("goal_md") or f"围绕学派 `{sig}` 开展首代探索与实证。").strip()
            parsed_by_q.setdefault(qid, []).append(
                {
                    "fid": fid,
                    "sig": sig,
                    "contrast": contrast,
                    "explicit_quota": exp_q,
                    "goal_md": goal_md,
                }
            )

    now = utc_now_iso()
    created_families: list[str] = []
    with rw_immediate_tx(conn):
        for qid, seeds in parsed_by_q.items():
            qrow = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
            q_pol = effective_policy(arrs, question_id=qid, base=dict(qrow) if qrow else None)
            max_m = max(1, int(q_pol.get("max_active_branches") or (qrow["max_active_branches"] if qrow else 0) or cfg.get("max_active_branches_per_question", 4)))
            # CHG-01：当 M >= 4 且未显式传入 slot_quota 时，开局最多激活 M-1 席，天然保留 1 个机动席位供首轮合体/新树零阻力点火
            all_implicit = all(s["explicit_quota"] is None for s in seeds)
            budget = (max_m - 1) if (max_m >= 4 and all_implicit and len(seeds) >= max_m) else max_m
            used = int(
                conn.execute(
                    "SELECT COALESCE(SUM(slot_quota), 0) AS s FROM method_families WHERE question_id = ? AND family_status = 'ACTIVE'",
                    (qid,),
                ).fetchone()["s"]
                or 0
            )
            for s in seeds:
                fid = s["fid"]
                if conn.execute("SELECT 1 FROM method_families WHERE family_id = ?", (fid,)).fetchone() is not None:
                    continue
                wanted = max(0, int(s["explicit_quota"])) if s["explicit_quota"] is not None else 1
                quota = min(wanted, max(0, budget - used))
                used += quota
                conn.execute(
                    """
                    INSERT INTO method_families(
                        family_id, question_id, mechanism_signature, orthogonal_contrast,
                        family_status, slot_quota, protection_waves_left, latest_tree_mandate_md,
                        donor_node_ids_json, created_at
                    ) VALUES (?, ?, ?, ?, 'ACTIVE', ?, 1, '', '[]', ?)
                    """,
                    (fid, qid, s["sig"][:200], s["contrast"][:500], quota, now),
                )
                created_families.append(fid)
                add_frontier_lead(
                    conn,
                    question_id=qid,
                    family_id=fid,
                    goal_md=s["goal_md"],
                    lead_kind="EXTEND",
                    created_by_source="parse0_seed",
                    priority=150,
                )

    spawned = reconcile_tree_frontier_spawns(conn, workspace_root=workspace_root)
    return {"created_families": created_families, "spawned_nodes": spawned}


def propagate_ancestor_invalidation_alerts(
    conn: sqlite3.Connection,
    *,
    family_id: str,
    invalidated_ancestor_node_id: str,
    source_node_id: str,
    reason_md: str,
) -> list[str]:
    """当某节点证伪共同祖先时，实时向同树所有在途后代铲子注入高优预警。"""
    anc = str(invalidated_ancestor_node_id or "").strip()
    if not anc or not family_id:
        return []
    descendants = conn.execute(
        """
        WITH RECURSIVE desc_tree(node_id) AS (
            SELECT node_id FROM lineage_nodes WHERE parent_node_id = ? AND family_id = ?
            UNION
            SELECT n.node_id FROM lineage_nodes n JOIN desc_tree d ON n.parent_node_id = d.node_id
            WHERE n.family_id = ?
        )
        SELECT n.node_id, n.question_id, n.pending_advisor_notes_json, n.control_generation
        FROM lineage_nodes n JOIN desc_tree d ON n.node_id = d.node_id
        WHERE n.node_status IN ('EXPLORING', 'ACTIVE_REVISING')
          AND n.node_id != ?
        """,
        (anc, family_id, family_id, source_node_id),
    ).fetchall()
    now = utc_now_iso()
    notified: list[str] = []
    alert_text = (
        f"⚠️【同树共同祖先证伪实时预警】兄弟节点 `{source_node_id}` 在交班死胡同中实证证伪了祖先节点 `{anc}`："
        f"{reason_md[:400]}。请立即核查你的当前推导是否依赖该祖先假设！"
    )
    for row in descendants:
        nid = str(row["node_id"])
        notes = json.loads(row["pending_advisor_notes_json"] or "[]")
        notes.append({"at": now, "source": "ancestor_invalidation", "note_md": alert_text})
        conn.execute(
            "UPDATE lineage_nodes SET pending_advisor_notes_json = ?, updated_at = ? WHERE node_id = ?",
            (json.dumps(notes, ensure_ascii=False), now, nid),
        )
        conn.execute(
            """
            INSERT INTO node_interventions(
                intervention_id, node_id, question_id, action, actor_source,
                cross_branch_note, details_json, created_at
            ) VALUES (?, ?, ?, 'ANCESTOR_INVALIDATED_ALERT', 'control_plane', ?, ?, ?)
            """,
            (
                f"intv_{uuid.uuid4().hex[:10]}",
                nid,
                str(row["question_id"]),
                alert_text[:500],
                json.dumps({"invalidated_ancestor_node_id": anc, "source_node_id": source_node_id}, ensure_ascii=False),
                now,
            ),
        )
        enqueue_runtime_effect(
            conn,
            effect_key=f"anc_inv:{source_node_id}:{nid}",
            kind="DELIVER_BRANCH_NOTE",
            target_type="NODE",
            target_id=nid,
            target_generation=int(row["control_generation"] or 1),
            payload={"node_id": nid, "note_md": alert_text, "urgent": True},
        )
        notified.append(nid)
    return notified


def resolve_library_access_tier(
    conn: sqlite3.Connection,
    *,
    caller_role: str,
    node_row: sqlite3.Row | None = None,
    conference_id: str = "",
    review_id: str = "",
) -> dict[str, Any]:
    """统一计算 v0.3.4 六级查馆隔离权限矩阵（额外返回 allowed_donor_family_ids 支撑 TIER_2_SYN 双亲谱系 Pull）。"""
    role = str(caller_role or "").strip()

    if role == "conference_chair":
        return {
            "tier": "TIER_CONF",
            "allow_living_survey": True,
            "allow_l2": True,
            "allow_all_l3": True,
            "allowed_l3_family_ids": None,
            "allowed_donor_family_ids": set(),
        }

    if role == "library_verifier":
        rid = str(review_id or "").strip()
        if not rid:
            raise FailClosedError(ERR_LOCKED, "盲审官调用查馆工具必须绑定有效的 review_id，且仅在 Stage 1 锁盘后开放")
        rrow = conn.execute(
            "SELECT review_status, stage1_locked_at FROM review_queue WHERE review_id = ?",
            (rid,),
        ).fetchone()
        if rrow is None:
            raise FailClosedError(ERR_NOT_FOUND, f"绑定的审稿单 {rid!r} 不存在")
        if not str(rrow["stage1_locked_at"] or "").strip():
            raise FailClosedError(
                ERR_LOCKED,
                f"Stage 1 盲态锁盘前物理禁止盲审官读取馆藏（review_id={rid} 尚未锁定 stage1_locked_at）",
            )
        return {
            "tier": "TIER_VERIFIER_STAGE2",
            "allow_living_survey": False,
            "allow_l2": True,
            "allow_all_l3": True,
            "allowed_l3_family_ids": None,
            "allowed_donor_family_ids": set(),
        }

    if node_row is None:
        raise FailClosedError(ERR_INVALID_INPUT, f"角色 {role!r} 查询图书馆必须提供有效 node_id")

    fid = str(node_row["family_id"] or "").strip()
    gen = int(node_row["generation"] or 1)
    branch_kind = str(node_row["branch_kind"] or "PURE").strip().upper()
    unlocked = int(node_row["first_reflection_unlocked"] or 0) == 1
    is_sealed = bool(str(node_row["briefing_sealed_at"] or "").strip())

    # 计算合体树绑定的双亲供体学派集合（供 read_lineage_graph 与 TIER_2_SYN 使用）
    donor_fams: set[str] = set()
    if fid and branch_kind == "SYNTHESIS":
        frow = conn.execute("SELECT donor_node_ids_json FROM method_families WHERE family_id = ?", (fid,)).fetchone()
        donor_ids: list[str] = []
        if frow and "donor_node_ids_json" in frow.keys():
            try:
                donor_ids.extend(json.loads(frow["donor_node_ids_json"] or "[]"))
            except Exception:
                pass
        if node_row["parent_node_id"]:
            donor_ids.append(str(node_row["parent_node_id"]))
        if node_row["secondary_donor_node_id"]:
            donor_ids.append(str(node_row["secondary_donor_node_id"]))
        for did in donor_ids:
            drow = conn.execute("SELECT family_id FROM lineage_nodes WHERE node_id = ?", (str(did),)).fetchone()
            if drow and drow["family_id"]:
                donor_fams.add(str(drow["family_id"]))

    if role == "lineage_companion" and is_sealed:
        conf_id = str(conference_id or "").strip()
        if conf_id:
            crow = conn.execute(
                """
                SELECT participant_nodes_json, status FROM wave_conferences
                WHERE conference_id = ? AND status NOT IN ('COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED')
                """,
                (conf_id,),
            ).fetchone()
        else:
            crow = conn.execute(
                """
                SELECT participant_nodes_json, status FROM wave_conferences
                WHERE question_id = ? AND status NOT IN ('COMPLETED', 'CANCELLED', 'EXPIRED', 'FAILED')
                ORDER BY wave_no DESC LIMIT 1
                """,
                (str(node_row["question_id"]),),
            ).fetchone()
        if crow is not None:
            parts = json.loads(crow["participant_nodes_json"] or "[]")
            part_ids = {str(p.get("node_id") or "") for p in parts if isinstance(p, dict)}
            if str(node_row["node_id"]) in part_ids:
                return {
                    "tier": "TIER_CONF",
                    "allow_living_survey": True,
                    "allow_l2": True,
                    "allow_all_l3": True,
                    "allowed_l3_family_ids": None,
                    "allowed_donor_family_ids": donor_fams,
                }

    if unlocked:
        return {
            "tier": "TIER_2",
            "allow_living_survey": True,
            "allow_l2": True,
            "allow_all_l3": True,
            "allowed_l3_family_ids": None,
            "allowed_donor_family_ids": donor_fams,
        }

    if branch_kind == "SYNTHESIS" and gen == 1:
        allowed_fams = set(donor_fams)
        if fid:
            allowed_fams.add(fid)
        return {
            "tier": "TIER_2_SYN",
            "allow_living_survey": False,
            "allow_l2": True,
            "allow_all_l3": False,
            "allowed_l3_family_ids": allowed_fams,
            "allowed_donor_family_ids": donor_fams,
        }

    if role == "lineage_companion":
        return {
            "tier": "TIER_1",
            "allow_living_survey": False,
            "allow_l2": True,
            "allow_all_l3": False,
            "allowed_l3_family_ids": {fid} if fid else set(),
            "allowed_donor_family_ids": donor_fams,
        }

    return {
        "tier": "TIER_0",
        "allow_living_survey": False,
        "allow_l2": False,
        "allow_all_l3": False,
        "allowed_l3_family_ids": set(),
        "allowed_donor_family_ids": donor_fams,
    }


def build_adaptive_taboo_view(
    conn: sqlite3.Connection,
    *,
    family_id: str,
    branch_id: str = "",
    flat_threshold: int = 8,
) -> dict[str, Any]:
    """自适应二层禁区索引（零容量遗忘）：
    - 当全树结构性死胡同总数 <= flat_threshold (默认 8) 时，单层直展 items；
    - 当 > flat_threshold 时，自动按 cluster_tag 折叠为 <1.5KB 的主题簇目录 clusters，
      二层明细通过 read_lineage_graph(view='dead_ends', cluster_tag=...) 按需展开。
    """
    fid = str(family_id or "").strip()
    bid = str(branch_id or "").strip()
    if fid:
        rows = conn.execute(
            """
            SELECT dead_end_id, node_id, COALESCE(NULLIF(TRIM(cluster_tag), ''), 'general') AS ctag,
                   category, scope_condition_md, failure_mechanism_md, bound_obs_id, created_at
            FROM lineage_dead_ends
            WHERE family_id = ? OR (COALESCE(family_id, '') = '' AND branch_id = ?)
            ORDER BY created_at DESC
            """,
            (fid, bid),
        ).fetchall()
        fam_row = conn.execute("SELECT taboo_clusters_json FROM method_families WHERE family_id = ?", (fid,)).fetchone()
    else:
        rows = conn.execute(
            """
            SELECT dead_end_id, node_id, COALESCE(NULLIF(TRIM(cluster_tag), ''), 'general') AS ctag,
                   category, scope_condition_md, failure_mechanism_md, bound_obs_id, created_at
            FROM lineage_dead_ends
            WHERE branch_id = ?
            ORDER BY created_at DESC
            """,
            (bid,),
        ).fetchall()
        fam_row = None

    total = len(rows)
    if total <= flat_threshold:
        return {
            "mode": "FLAT",
            "total_count": total,
            "items": [
                {
                    "dead_end_id": str(r["dead_end_id"]),
                    "cluster_tag": str(r["ctag"]),
                    "category": str(r["category"]),
                    "scope_condition_md": str(r["scope_condition_md"] or "")[:90],
                    "failure_mechanism_md": str(r["failure_mechanism_md"] or "")[:100],
                    "bound_obs_id": r["bound_obs_id"],
                }
                for r in rows
            ],
        }

    custom_summaries: dict[str, str] = {}
    if fam_row is not None and fam_row["taboo_clusters_json"]:
        try:
            parsed = json.loads(fam_row["taboo_clusters_json"] or "{}")
            if isinstance(parsed, dict):
                custom_summaries = {str(k): str(v) for k, v in parsed.items()}
        except Exception:
            custom_summaries = {}

    grouped: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        grouped.setdefault(str(r["ctag"]), []).append(r)

    clusters: list[dict[str, Any]] = []
    for ctag, items in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        latest = items[0]
        summary = custom_summaries.get(ctag) or f"{str(latest['scope_condition_md'] or '')[:80]} → {str(latest['failure_mechanism_md'] or '')[:95]}"
        clusters.append(
            {
                "cluster_tag": ctag,
                "count": len(items),
                "summary": summary[:200],
                "latest_created_at": str(latest["created_at"]),
            }
        )

    return {
        "mode": "CLUSTERED",
        "total_count": total,
        "clusters": clusters,
        "drilldown_hint": "传 view='dead_ends', cluster_tag='<tag>' 展开指定主题簇下的全部历史死胡同明细。",
    }
