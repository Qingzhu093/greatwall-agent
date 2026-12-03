"""控制面子域辅助：Parse 0 种子学派树幂等建立与公平水填充配额分配。"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Any

from ..db_schema import rw_immediate_tx, utc_now_iso
from ..mcp_core_helpers import load_runtime_config


def _slugify_id(raw: str, prefix: str = "fam") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(raw or "").strip()).strip("_")
    if not cleaned:
        return f"{prefix}_{uuid.uuid4().hex[:8]}"
    return cleaned[:48]


def ensure_parse0_seed_trees(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
) -> dict[str, Any]:
    """根据 `parse0_contract.seed_families_json` 幂等建立首批正交学派树；当子题上限 M>=4 且未显式指定满配时默认留 1 机动席。"""
    from .operator_policy import active_arrangements, effective_policy
    from .tree_frontier import add_frontier_lead, reconcile_tree_frontier_spawns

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
            # 当 M >= 4 且未显式传入 slot_quota 时，开局最多激活 M-1 席，保留 1 机动席供首轮合体/新树零阻力点火
            all_implicit = all(s["explicit_quota"] is None for s in seeds)
            budget = (max_m - 1) if (max_m >= 4 and all_implicit and len(seeds) >= max_m) else max_m
            used = int(
                conn.execute(
                    "SELECT COALESCE(SUM(slot_quota), 0) AS s FROM method_families WHERE question_id = ? AND family_status = 'ACTIVE'",
                    (qid,),
                ).fetchone()["s"]
                or 0
            )
            pending_seeds = [
                s for s in seeds
                if conn.execute("SELECT 1 FROM method_families WHERE family_id = ?", (s["fid"],)).fetchone() is None
            ]
            # 公平水填充配额：当显式 slot_quota 之和超过子题预算时，先给每棵正需求种子树保底 1 席，避免后排学派饿死
            remaining = max(0, budget - used)
            wanted_list = [max(0, int(s["explicit_quota"])) if s["explicit_quota"] is not None else 1 for s in pending_seeds]
            alloc = [0] * len(pending_seeds)
            while remaining > 0:
                progressed = False
                for i, w in enumerate(wanted_list):
                    if alloc[i] < w and remaining > 0:
                        alloc[i] += 1
                        remaining -= 1
                        progressed = True
                if not progressed:
                    break
            for s, quota in zip(pending_seeds, alloc):
                fid = s["fid"]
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
