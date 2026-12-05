"""脉冲研讨会公报三池正交清算动作（`MANAGE_FRONTIER_POOL` / `RESOLVE_HOLIDAY_BETS`）与「有槽必有单」守恒预检。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..db_schema import ERR_INVALID_INPUT, ERR_LOCKED, ERR_NOT_FOUND, FailClosedError
from ..mcp_core_helpers import next_prefixed_id
from .effects_outbox import cancel_stale_effects_for_target, enqueue_runtime_effect
from .subproblem_locks import evaluate_subproblem_locks, get_subproblem_active_spec_revision
from .tree_frontier import add_frontier_lead

ALLOWED_POOL_OPS = frozenset({"DROP", "REPRIORITIZE", "SEED"})
_POOL_OP_ALIASES = {
    "CANCEL": "DROP",
    "ABANDON": "DROP",
    "DELETE": "DROP",
    "REMOVE": "DROP",
    "ADD": "SEED",
    "CREATE": "SEED",
    "INJECT": "SEED",
    "SET_PRIORITY": "REPRIORITIZE",
    "PRIORITY": "REPRIORITIZE",
}
_ALLOWED_SEED_LEAD_KINDS = frozenset({"EXTEND", "BACKTRACK_BRANCH", "INTRA_MERGE"})
_SEED_LEAD_KIND_ALIASES = {
    "FORK_ALTERNATIVE": "BACKTRACK_BRANCH",
    "INTRA_TREE_MERGE": "INTRA_MERGE",
}

ALLOWED_BET_RESOLUTIONS = frozenset({"PROMOTE_TO_LEAD", "DISMISSED"})
_BET_RES_ALIASES = {
    "PROMOTE": "PROMOTE_TO_LEAD",
    "PROMOTED": "PROMOTE_TO_LEAD",
    "DISMISS": "DISMISSED",
    "REJECT": "DISMISSED",
    "DROP": "DISMISSED",
}


def normalize_pool_op(action: dict[str, Any]) -> str:
    raw = str(action.get("op") or action.get("pool_op") or "").strip().upper()
    return _POOL_OP_ALIASES.get(raw, raw)


def extract_target_lead_ids(action: dict[str, Any]) -> list[str]:
    out: list[str] = []
    single = str(action.get("lead_id") or "").strip()
    if single:
        out.append(single)
    raw_multi = action.get("lead_ids")
    if isinstance(raw_multi, str):
        for part in raw_multi.split(","):
            lid = part.strip()
            if lid and lid not in out:
                out.append(lid)
    elif isinstance(raw_multi, list):
        for item in raw_multi:
            lid = str(item or "").strip()
            if lid and lid not in out:
                out.append(lid)
    return out


def normalize_holiday_bet_items(action: dict[str, Any]) -> list[dict[str, Any]]:
    """同时兼容单条 `{node_id|bet_node_id, resolution|outcome, ...}` 与批量 `{items: [...]}` 格式。"""
    raw_items = action.get("items")
    if isinstance(raw_items, list) and len(raw_items) > 0:
        out: list[dict[str, Any]] = []
        for it in raw_items:
            if isinstance(it, dict):
                item = dict(it)
                if not str(item.get("node_id") or "").strip() and str(item.get("bet_node_id") or "").strip():
                    item["node_id"] = str(item["bet_node_id"]).strip()
                out.append(item)
        return out
    nid = str(action.get("node_id") or action.get("bet_node_id") or "").strip()
    if nid:
        item = dict(action)
        item["node_id"] = nid
        return [item]
    return []


def normalize_bet_resolution(item: dict[str, Any]) -> str:
    raw = str(
        item.get("resolution")
        or item.get("outcome")
        or item.get("decision")
        or item.get("op")
        or ""
    ).strip().upper()
    return _BET_RES_ALIASES.get(raw, raw)


def extract_seed_merge_anchors(action: dict[str, Any]) -> tuple[str | None, list[str]]:
    """统一解析 SEED(INTRA_MERGE) 的主副供体（同时兼容 anchor_node_id+secondary_node_ids 与 donor_node_ids）。"""
    anc = str(action.get("anchor_node_id") or "").strip() or None
    secs = [str(x).strip() for x in (action.get("secondary_node_ids") or []) if str(x).strip()]
    donors = [str(x).strip() for x in (action.get("donor_node_ids") or []) if str(x).strip()]
    if donors:
        if not anc:
            anc = donors[0]
            secs = list(dict.fromkeys([*secs, *donors[1:]]))
        else:
            secs = list(dict.fromkeys([*secs, *[d for d in donors if d != anc]]))
    secs = [s for s in dict.fromkeys(secs) if s != anc]
    return anc, secs


def validate_manage_frontier_pool_static(action: dict[str, Any], idx: int) -> None:
    op = normalize_pool_op(action)
    if op not in ALLOWED_POOL_OPS:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"actions[{idx}] MANAGE_FRONTIER_POOL 非法 op={op!r}，仅支持 {sorted(ALLOWED_POOL_OPS)}",
        )
    if op == "DROP":
        if not extract_target_lead_ids(action):
            raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] MANAGE_FRONTIER_POOL(DROP) 必须指定 lead_id 或 lead_ids")
    elif op == "REPRIORITIZE":
        if not extract_target_lead_ids(action):
            raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] MANAGE_FRONTIER_POOL(REPRIORITIZE) 必须指定 lead_id 或 lead_ids")
        prio = action.get("priority")
        if type(prio) is not int or not 1 <= prio <= 1000:
            raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] MANAGE_FRONTIER_POOL(REPRIORITIZE) 的 priority 须为 1..1000 整数")
    else:
        if not str(action.get("family_id") or "").strip():
            raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] MANAGE_FRONTIER_POOL(SEED) 必须指定 family_id")
        goal = str(action.get("goal_md") or "").strip()
        if len(goal) < 10:
            raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] MANAGE_FRONTIER_POOL(SEED) 的 goal_md 须 >=10 字")
        lk_raw = str(action.get("lead_kind") or "EXTEND").strip().upper()
        lk = _SEED_LEAD_KIND_ALIASES.get(lk_raw, lk_raw)
        if lk not in _ALLOWED_SEED_LEAD_KINDS:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"actions[{idx}] MANAGE_FRONTIER_POOL(SEED) 非法 lead_kind={lk!r}，仅支持 {sorted(_ALLOWED_SEED_LEAD_KINDS)}",
            )
        if lk == "INTRA_MERGE":
            anc, secs = extract_seed_merge_anchors(action)
            if not anc or not secs:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"actions[{idx}] MANAGE_FRONTIER_POOL(SEED, INTRA_MERGE) 须指定 anchor_node_id+secondary_node_ids 或至少 2 个 donor_node_ids",
                )


def validate_resolve_holiday_bets_static(action: dict[str, Any], idx: int) -> None:
    items = normalize_holiday_bet_items(action)
    if not items:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"actions[{idx}] RESOLVE_HOLIDAY_BETS 必须提供 node_id+resolution 或非空 items 数组",
        )
    for sub_i, it in enumerate(items):
        nid = str(it.get("node_id") or "").strip()
        res = normalize_bet_resolution(it)
        if not nid:
            raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] RESOLVE_HOLIDAY_BETS[{sub_i}] 缺少 node_id")
        if res not in ALLOWED_BET_RESOLUTIONS:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"actions[{idx}] RESOLVE_HOLIDAY_BETS[{sub_i}] 非法 resolution={res!r}，仅支持 {sorted(ALLOWED_BET_RESOLUTIONS)}",
            )


def preflight_validate_pool_and_bet_action(
    conn: sqlite3.Connection,
    *,
    qid: str,
    kind: str,
    action: dict[str, Any],
    idx: int,
    families: dict[str, dict[str, Any]],
    created_fids: set[str],
    archived_in_plan: set[str],
    pruned_in_plan: set[str] | None = None,
    violations: list[str],
    dropped_lead_ids: set[str],
    seeded_leads_by_family: dict[str, int],
) -> None:
    """Pre-flight 数据库校验 `MANAGE_FRONTIER_POOL` 与 `RESOLVE_HOLIDAY_BETS` 并记录前沿增减量。"""
    pruned_set = pruned_in_plan or set()
    if kind == "MANAGE_FRONTIER_POOL":
        op = normalize_pool_op(action)
        if op in ("DROP", "REPRIORITIZE"):
            for lid in extract_target_lead_ids(action):
                row = conn.execute(
                    "SELECT lead_id, status FROM tree_frontier_leads WHERE lead_id = ? AND question_id = ?",
                    (lid, qid),
                ).fetchone()
                if row is None:
                    violations.append(f"actions[{idx}] MANAGE_FRONTIER_POOL({op})：子题 {qid} 无前沿工单 {lid!r}")
                elif str(row["status"]) != "OPEN":
                    violations.append(f"actions[{idx}] MANAGE_FRONTIER_POOL({op})：工单 {lid!r} 当前状态为 {row['status']}（仅 OPEN 可治理）")
                elif op == "DROP":
                    dropped_lead_ids.add(lid)
        else:
            fid = str(action.get("family_id") or "").strip()
            fam = families.get(fid)
            is_valid_active = fam is not None and str(fam.get("family_status")) == "ACTIVE" and fid not in archived_in_plan
            if not is_valid_active and fid not in created_fids:
                violations.append(f"actions[{idx}] MANAGE_FRONTIER_POOL(SEED)：目标活跃学派树 {fid!r} 不存在或即将归档")
                return
            anc, secs = extract_seed_merge_anchors(action)
            for ref_nid in [x for x in [anc, *secs] if x]:
                arow = conn.execute(
                    "SELECT node_id, family_id, COALESCE(is_pruned, 0) AS is_pruned FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
                    (ref_nid, qid),
                ).fetchone()
                if arow is None:
                    violations.append(f"actions[{idx}] MANAGE_FRONTIER_POOL(SEED)：供体节点 {ref_nid!r} 不存在")
                elif str(arow["family_id"] or "") != fid:
                    violations.append(f"actions[{idx}] MANAGE_FRONTIER_POOL(SEED)：供体节点 {ref_nid!r} 属于 {arow['family_id']!r} 而非目标树 {fid!r}")
                elif int(arow["is_pruned"] or 0) == 1 or ref_nid in pruned_set:
                    violations.append(f"actions[{idx}] MANAGE_FRONTIER_POOL(SEED)：供体节点 {ref_nid!r} 已剪枝或正被本公报剪枝，不可挂新工单")
            seeded_leads_by_family[fid] = seeded_leads_by_family.get(fid, 0) + 1
        return

    # RESOLVE_HOLIDAY_BETS
    for sub_i, it in enumerate(normalize_holiday_bet_items(action)):
        nid = str(it.get("node_id") or "").strip()
        res = normalize_bet_resolution(it)
        nrow = conn.execute(
            "SELECT node_id, family_id, holiday_bet_json FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
            (nid, qid),
        ).fetchone()
        if nrow is None:
            violations.append(f"actions[{idx}] RESOLVE_HOLIDAY_BETS[{sub_i}]：节点 {nid!r} 不属于子题 {qid}")
            continue
        try:
            hb = json.loads(nrow["holiday_bet_json"] or "{}")
        except Exception:
            hb = {}
        if not isinstance(hb, dict) or not str(hb.get("testable_hypothesis_md") or "").strip():
            violations.append(f"actions[{idx}] RESOLVE_HOLIDAY_BETS[{sub_i}]：节点 {nid!r} 未登记夜科学假说")
            continue
        cur_out = str(hb.get("outcome") or "UNTESTED").upper()
        if cur_out != "UNTESTED":
            violations.append(f"actions[{idx}] RESOLVE_HOLIDAY_BETS[{sub_i}]：节点 {nid!r} 的夜科学假说已结案为 {cur_out}，无需重复清算")
            continue
        if res == "PROMOTE_TO_LEAD":
            tfid = str(it.get("target_family_id") or it.get("family_id") or nrow["family_id"] or "").strip()
            fam = families.get(tfid)
            is_valid_active = fam is not None and str(fam.get("family_status")) == "ACTIVE" and tfid not in archived_in_plan
            if not is_valid_active and tfid not in created_fids:
                violations.append(
                    f"actions[{idx}] RESOLVE_HOLIDAY_BETS[{sub_i}](PROMOTE_TO_LEAD)：目标学派树 {tfid!r} 非活跃或即将归档"
                )
            else:
                explicit_anc = str(it.get("anchor_node_id") or "").strip()
                if explicit_anc:
                    arow = conn.execute(
                        "SELECT node_id, family_id, COALESCE(is_pruned, 0) AS is_pruned FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
                        (explicit_anc, qid),
                    ).fetchone()
                    if arow is None:
                        violations.append(f"actions[{idx}] RESOLVE_HOLIDAY_BETS[{sub_i}]：anchor_node_id={explicit_anc!r} 不存在")
                    elif str(arow["family_id"] or "") != tfid:
                        violations.append(f"actions[{idx}] RESOLVE_HOLIDAY_BETS[{sub_i}]：anchor_node_id={explicit_anc!r} 不属于目标树 {tfid!r}")
                    elif int(arow["is_pruned"] or 0) == 1 or explicit_anc in pruned_set:
                        violations.append(f"actions[{idx}] RESOLVE_HOLIDAY_BETS[{sub_i}]：anchor_node_id={explicit_anc!r} 已剪枝或正被本公报剪枝")
                seeded_leads_by_family[tfid] = seeded_leads_by_family.get(tfid, 0) + 1


def check_slot_supply_conservation(
    conn: sqlite3.Connection,
    *,
    qid: str,
    actions: list[dict[str, Any]],
    sim_slots: dict[str, int],
    created_fids: set[str],
    pruned_node_ids: set[str],
    dropped_lead_ids: set[str],
    seeded_leads_by_family: dict[str, int],
    violations: list[str],
) -> None:
    """纯物理「有槽必有单」守恒预检：分配正槽位的已有活跃树必须有在跑主线节点或至少 1 条可用 OPEN 主线工单（结题/挂起豁免）。"""
    for a in actions:
        k = str(a.get("type") or a.get("action_type") or "").strip().upper()
        if k in ("CONVERGE_SUBPROBLEM", "PAUSE_FOR_HUMAN"):
            return

    for fid, quota in sim_slots.items():
        if int(quota or 0) <= 0:
            continue
        # 本公报 OPEN_NEW_TREE / SPAWN_SYNTHESIS 新建树自带种子前沿，天然满足守恒
        if fid.startswith("__new_tree_") or fid.startswith("__syn_tree_") or fid in created_fids:
            continue

        live_rows = conn.execute(
            """
            SELECT node_id, parent_node_id FROM lineage_nodes
            WHERE question_id = ? AND family_id = ?
              AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
              AND COALESCE(control_state, 'AUTO_RUNNING') NOT IN ('HIBERNATED', 'HUMAN_ACTIVE', 'DRAIN_AFTER_TURN', 'DRAIN_AFTER_HANDOFF')
              AND COALESCE(is_pruned, 0) = 0
              AND COALESCE(is_revise_leaf, 0) = 0
              AND COALESCE(is_human_reserve, 0) = 0
            """,
            (qid, fid),
        ).fetchall()
        # PRUNE_BRANCH_TIP 零株连：仅排除被直接剪除的节点本身，不误排其合法在跑子代
        remaining_live = [
            r for r in live_rows
            if str(r["node_id"]) not in pruned_node_ids
        ]
        if remaining_live:
            continue

        open_rows = conn.execute(
            """
            SELECT lead_id, anchor_node_id, COALESCE(secondary_node_ids_json, '[]') AS sec_json
            FROM tree_frontier_leads
            WHERE question_id = ? AND family_id = ? AND status = 'OPEN'
              AND COALESCE(lead_kind, 'EXTEND') != 'REVISE_MANUSCRIPT'
            """,
            (qid, fid),
        ).fetchall()
        surviving_leads = []
        for r in open_rows:
            if str(r["lead_id"]) in dropped_lead_ids or str(r["anchor_node_id"] or "") in pruned_node_ids:
                continue
            try:
                sec_list = json.loads(r["sec_json"] or "[]")
            except Exception:
                sec_list = []
            if any(str(s) in pruned_node_ids for s in sec_list):
                continue
            surviving_leads.append(r)
        if len(surviving_leads) + int(seeded_leads_by_family.get(fid, 0)) > 0:
            continue

        violations.append(
            f"有槽必有单守恒拦截：活跃树 {fid!r} 拟配额 slot_quota={quota} > 0，但当前无在跑主线节点且预演后可用 OPEN 前沿工单为 0！"
            "请在同一公报中任选其一补齐：① 用 MANAGE_FRONTIER_POOL(op='SEED') 或 RESOLVE_HOLIDAY_BETS(PROMOTE_TO_LEAD) 注入高价值工单；"
            "② 用 SET_TREE_SLOTS 置 slot_quota=0 可逆休耕；③ 满足保护期条件时用 ARCHIVE_FAMILY 归档。"
        )


def exec_manage_frontier_pool_action(
    conn: sqlite3.Connection,
    conf: sqlite3.Row,
    action: dict[str, Any],
    now: str,
    *,
    validate_requires_fn: Any,
) -> dict[str, Any]:
    """执行 `MANAGE_FRONTIER_POOL`（DROP / REPRIORITIZE / SEED）。"""
    qid = str(conf["question_id"])
    op = normalize_pool_op(action)
    if op == "DROP":
        lids = extract_target_lead_ids(action)
        dropped: list[str] = []
        for lid in lids:
            cur = conn.execute(
                "UPDATE tree_frontier_leads SET status = 'DROPPED', updated_at = ? WHERE lead_id = ? AND question_id = ? AND status = 'OPEN'",
                (now, lid, qid),
            )
            if cur.rowcount > 0:
                dropped.append(lid)
        return {"op": "DROP", "dropped_lead_ids": dropped}

    if op == "REPRIORITIZE":
        lids = extract_target_lead_ids(action)
        prio = int(action["priority"])
        updated: list[str] = []
        for lid in lids:
            cur = conn.execute(
                "UPDATE tree_frontier_leads SET priority = ?, updated_at = ? WHERE lead_id = ? AND question_id = ? AND status = 'OPEN'",
                (prio, now, lid, qid),
            )
            if cur.rowcount > 0:
                updated.append(lid)
        return {"op": "REPRIORITIZE", "lead_ids": updated, "priority": prio}

    fid = str(action["family_id"]).strip()
    fam = conn.execute(
        "SELECT family_status FROM method_families WHERE question_id = ? AND family_id = ?",
        (qid, fid),
    ).fetchone()
    if fam is None or str(fam["family_status"]) != "ACTIVE":
        raise FailClosedError(ERR_LOCKED, f"活跃学派树 {fid!r} 不存在，无法 SEED 前沿工单")
    goal = str(action["goal_md"]).strip()
    lk_raw = str(action.get("lead_kind") or "EXTEND").strip().upper()
    lk = _SEED_LEAD_KIND_ALIASES.get(lk_raw, lk_raw)
    if lk not in _ALLOWED_SEED_LEAD_KINDS:
        lk = "EXTEND"
    anc, secs = extract_seed_merge_anchors(action)
    prio = max(1, min(1000, int(action.get("priority", 150) or 150)))
    clean_slate = bool(action.get("clean_slate", False))
    clean_reqs = validate_requires_fn(action.get("requires")) if action.get("requires") is not None else []
    lead = add_frontier_lead(
        conn,
        question_id=qid,
        family_id=fid,
        goal_md=goal,
        lead_kind=lk,
        created_by_source="conference_communique",
        anchor_node_id=anc,
        secondary_node_ids=secs if lk == "INTRA_MERGE" else [],
        clean_slate=clean_slate,
        requires=clean_reqs,
        priority=prio,
    )
    return {
        "op": "SEED",
        "family_id": fid,
        "lead_id": lead["lead_id"],
        "lead_kind": lk,
        "priority": prio,
    }


def exec_resolve_holiday_bets_action(
    conn: sqlite3.Connection,
    conf: sqlite3.Row,
    action: dict[str, Any],
    now: str,
) -> dict[str, Any]:
    """执行 `RESOLVE_HOLIDAY_BETS`（PROMOTE_TO_LEAD 晋升入池 / DISMISSED 显式否决退出待决区）。"""
    qid = str(conf["question_id"])
    conf_id = str(conf["conference_id"])
    results: list[dict[str, Any]] = []
    for it in normalize_holiday_bet_items(action):
        nid = str(it.get("node_id") or "").strip()
        res = normalize_bet_resolution(it)
        note = str(it.get("note_md") or it.get("reason") or "").strip()[:1000]
        nrow = conn.execute(
            "SELECT node_id, family_id, holiday_bet_json FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
            (nid, qid),
        ).fetchone()
        if nrow is None:
            raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid} 无节点 {nid!r}")
        try:
            hb = json.loads(nrow["holiday_bet_json"] or "{}")
        except Exception:
            hb = {}
        if not isinstance(hb, dict) or not str(hb.get("testable_hypothesis_md") or "").strip():
            raise FailClosedError(ERR_LOCKED, f"节点 {nid!r} 未登记待决夜科学假说")

        if res == "PROMOTE_TO_LEAD":
            tfid = str(it.get("target_family_id") or it.get("family_id") or nrow["family_id"] or "").strip()
            fam = conn.execute(
                "SELECT family_status FROM method_families WHERE question_id = ? AND family_id = ?",
                (qid, tfid),
            ).fetchone()
            if fam is None or str(fam["family_status"]) != "ACTIVE":
                raise FailClosedError(ERR_LOCKED, f"目标学派树 {tfid!r} 非活跃，无法晋升夜科学假说")
            hyp = str(hb.get("testable_hypothesis_md") or "").strip()
            exp = str(hb.get("falsification_experiment_md") or "").strip()
            goal = str(it.get("goal_md") or "").strip() or (
                f"【夜科学晋升】检验假说：{hyp}" + (f"\n证伪实验：{exp}" if exp else "")
            )
            explicit_anc = str(it.get("anchor_node_id") or "").strip()
            if explicit_anc:
                anc = explicit_anc
            elif tfid == str(nrow["family_id"] or ""):
                pr_row = conn.execute("SELECT COALESCE(is_pruned, 0) AS p FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
                anc = None if (pr_row is not None and int(pr_row["p"] or 0) == 1) else nid
            else:
                anc = None
            prio = max(1, min(1000, int(it.get("priority", 180) or 180)))
            lead = add_frontier_lead(
                conn,
                question_id=qid,
                family_id=tfid,
                goal_md=goal[:3000],
                lead_kind="BACKTRACK_BRANCH" if anc else "EXTEND",
                created_by_source="conference_communique",
                source_node_id=nid,
                anchor_node_id=anc,
                priority=prio,
            )
            hb["outcome"] = "PROMOTED"
            hb["resolved_by_conference_id"] = conf_id
            hb["resolution_note_md"] = note or "经研讨会鉴宝晋升为正式前沿工单"
            hb["promoted_lead_id"] = lead["lead_id"]
            hb["resolved_at"] = now
            conn.execute(
                "UPDATE lineage_nodes SET holiday_bet_json = ?, updated_at = ? WHERE node_id = ?",
                (json.dumps(hb, ensure_ascii=False), now, nid),
            )
            results.append(
                {
                    "node_id": nid,
                    "resolution": "PROMOTE_TO_LEAD",
                    "outcome": "PROMOTED",
                    "target_family_id": tfid,
                    "lead_id": lead["lead_id"],
                }
            )
        else:
            hb["outcome"] = "DISMISSED"
            hb["resolved_by_conference_id"] = conf_id
            hb["resolution_note_md"] = note or "经研讨会评估不具进一步投入价值，予以否决归档"
            hb["resolved_at"] = now
            conn.execute(
                "UPDATE lineage_nodes SET holiday_bet_json = ?, updated_at = ? WHERE node_id = ?",
                (json.dumps(hb, ensure_ascii=False), now, nid),
            )
            results.append({"node_id": nid, "resolution": "DISMISSED", "outcome": "DISMISSED"})
    return {"resolved_bets": results, "count": len(results)}


def drain_live_nodes(
    conn: sqlite3.Connection,
    nodes: list[sqlite3.Row],
    *,
    reason: str,
    now: str,
    mark_pruned: bool = False,
) -> list[str]:
    """对在途慢铲子下发温和 DRAIN_AFTER_TURN 收尾（绝不强杀，留档封存）。"""
    drained: list[str] = []
    for node in nodes:
        nid = str(node["node_id"])
        generation = int(node["control_generation"] or 1) + 1
        conn.execute(
            """
            UPDATE lineage_nodes
            SET control_state = 'DRAIN_AFTER_TURN',
                control_generation = ?,
                pending_handoff_reason = ?,
                is_pruned = CASE WHEN ? = 1 THEN 1 ELSE is_pruned END,
                updated_at = ?
            WHERE node_id = ?
            """,
            (generation, reason, 1 if mark_pruned else 0, now, nid),
        )
        cancel_stale_effects_for_target(
            conn,
            target_type="NODE",
            target_id=nid,
            below_generation=generation,
            kinds=("SPAWN_PAIR", "DRAIN_AND_STOP_NODE", "CANCEL_NODE_SESSION"),
        )
        drained.append(nid)
    return drained


def enqueue_salvage_review(conn: sqlite3.Connection, node: sqlite3.Row, now: str) -> str | None:
    """将具备实证记录的停产/剪枝末端推入非阻塞抢救性盲审（不重复入队）。"""
    readme_text = str(node["readme_md"] or "").strip()
    about_text = str(node["about_md"] or "").strip()
    if (not readme_text and not about_text) or str(node["evidence_grade"] or "NONE") not in ("MEASURED", "ARTIFACT_ONLY"):
        return None
    if conn.execute(
        "SELECT 1 FROM review_queue WHERE source_node_id = ? AND review_status NOT IN ('CLOSED_REFUTED', 'CLOSED_REVISE', 'CLOSED_LOW_VALUE', 'CLOSED_DUPLICATE')",
        (node["node_id"],),
    ).fetchone() is not None:
        return None
    if conn.execute(
        "SELECT 1 FROM internal_research_ledger WHERE author_node_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1",
        (node["node_id"],),
    ).fetchone() is not None:
        return None
    review_id = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
    title = (about_text or f"抢救性引理 {node['node_id']}")[:160]
    snapshot_body = f"## About\n{about_text}\n\n## README\n{readme_text}".strip()
    conn.execute(
        """
        INSERT INTO review_queue(
            review_id, question_id, source_node_id, source_type, proposer_session_id,
            non_blocking, manuscript_title, spec_revision, column_a_snapshot_md,
            bound_obs_ids_json, artifact_rel_path, artifact_snapshot_abs_path,
            manuscript_lineage_key, created_at, updated_at
        ) VALUES (?, ?, ?, 'AUDITOR_SALVAGED_LEMMA', ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            review_id, node["question_id"], node["node_id"], node["companion_session_id"],
            title, int(node["spec_revision"] or 0), snapshot_body,
            node["bound_obs_ids_json"] or "[]", node["candidate_rel_path"],
            node["retained_snapshot_abs_path"], f"mlk_salvage_{node['node_id']}", now, now,
        ),
    )
    return review_id


def exec_converge_subproblem_action(
    conn: sqlite3.Connection, conf: sqlite3.Row, action: dict[str, Any], now: str
) -> dict[str, Any]:
    """执行 `CONVERGE_SUBPROBLEM`：兼容单篇 FULL_GOAL 直接置 STOPPED_SOLVED、多篇组合核验与饱和止盈。"""
    qid = str(conf["question_id"])
    mode = str(action.get("mode") or action.get("convergence_mode") or "").strip().upper()
    summary = str(action.get("summary_md") or action.get("rationale_md") or "").strip()
    if mode == "CONVERGE_SATURATED":
        open_gap = conn.execute(
            "SELECT 1 FROM open_lemma_gaps WHERE question_id = ? AND status = 'OPEN' AND gap_tier = 'LOAD_BEARING'",
            (qid,),
        ).fetchone()
        if open_gap is not None:
            raise FailClosedError(ERR_LOCKED, "仍存在未解决的承重缺口")
        res = evaluate_subproblem_locks(
            conn,
            question_id=qid,
            semantic_saturation_requested=True,
            saturation_reason_md=summary,
        )["evaluated"][0]
        if res["dispatch_state"] != "PAUSED_SATURATED":
            raise FailClosedError(ERR_LOCKED, "尚未满足最低投入窗或子题当前不可饱和收敛")
        data: dict[str, Any] = {"dispatch_state": "PAUSED_SATURATED"}
    else:
        entry_ids = [str(e).strip() for e in (action.get("composite_entry_ids") or [])]
        ids_json = json.dumps(entry_ids, ensure_ascii=False)
        active_rev = get_subproblem_active_spec_revision(conn, qid)
        rows = conn.execute(
            """
            SELECT entry_id, goal_coverage, bound_obs_ids_json FROM internal_research_ledger
            WHERE question_id = ?
              AND entry_id IN (SELECT value FROM json_each(?))
              AND ledger_type = 'L3_VERIFIED' AND is_active = 1
              AND verified_spec_revision >= ? AND rigor_score >= 7
              AND COALESCE(entry_tier, 'CORE') = 'CORE'
            """,
            (qid, ids_json, active_rev),
        ).fetchall()
        if len(rows) != len(entry_ids):
            raise FailClosedError(ERR_LOCKED, "收敛核心子篇须为当前口径、有效且 rigor_score >= 7 的核心 L3")
        if len(rows) == 1:
            if str(rows[0]["goal_coverage"] or "") != "FULL_GOAL":
                raise FailClosedError(ERR_LOCKED, f"单篇收敛须经盲审确认 goal_coverage='FULL_GOAL'（{rows[0]['entry_id']} 仅为 {rows[0]['goal_coverage']}）")
            solved_eid = str(rows[0]["entry_id"])
            qrow = conn.execute("SELECT dispatch_generation, drain_grace_sec FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
            new_gen = int((qrow["dispatch_generation"] if qrow else 1) or 1) + 1
            grace_sec = int((qrow["drain_grace_sec"] if qrow else 60) or 60)
            conn.execute(
                """
                UPDATE subproblem_runtime_state
                SET dispatch_state = 'STOPPED_SOLVED',
                    solved_entry_id = ?,
                    solved_at_spec_revision = ?,
                    block_reason_code = '',
                    block_detail_md = '',
                    dispatch_generation = ?,
                    updated_at = ?
                WHERE question_id = ?
                """,
                (solved_eid, active_rev, new_gen, now, qid),
            )
            live_nodes = conn.execute(
                """
                SELECT * FROM lineage_nodes
                WHERE question_id = ?
                  AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
                  AND control_state NOT IN ('HIBERNATED', 'DRAIN_AFTER_TURN')
                """,
                (qid,),
            ).fetchall()
            drained_ids = drain_live_nodes(conn, live_nodes, reason=f"CONVERGED_SOLVED:{solved_eid}", now=now)
            for n in live_nodes:
                enqueue_runtime_effect(
                    conn,
                    effect_key=f"drain:{n['node_id']}:converge:{solved_eid}:g{new_gen}",
                    kind="DRAIN_AND_STOP_NODE",
                    target_type="NODE",
                    target_id=str(n["node_id"]),
                    target_generation=int(n["control_generation"] or 1) + 1,
                    payload={"question_id": qid, "reason": f"STOPPED_SOLVED:{solved_eid}", "grace_sec": grace_sec},
                    supersede_older_kinds=("SPAWN_PAIR",),
                )
            data = {
                "dispatch_state": "STOPPED_SOLVED",
                "solved_entry_id": solved_eid,
                "composite_entry_ids": entry_ids,
                "drained_node_ids": drained_ids,
            }
        else:
            obs_ids = sorted({obs for row in rows for obs in json.loads(row["bound_obs_ids_json"] or "[]")})
            review_id = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
            mlk = f"mlk_comp_{qid.lower()}_{uuid.uuid4().hex[:8]}"
            pre_s1 = json.dumps(
                {
                    "triage_verdict": "PRE_APPROVED_COMPOSITE",
                    "candidate_tier": "CORE_L3",
                    "claims_to_verify": [
                        {
                            "claim_id": "C1",
                            "statement_md": f"组合子篇 {entry_ids} 拼接后覆盖子题 {qid} 完整目标且无胶水缺口",
                            "falsification_check_md": "核查子篇边界前提衔接与完整目标覆盖",
                        }
                    ],
                },
                ensure_ascii=False,
            )
            conn.execute(
                """
                INSERT INTO review_queue(
                    review_id, question_id, source_node_id, source_type, proposer_session_id,
                    review_status, candidate_tier, novelty_score, significance_score,
                    stage1_ledger_json, stage1_locked_at,
                    manuscript_title, spec_revision, column_a_snapshot_md, composite_entry_ids_json,
                    declared_citations_json, bound_obs_ids_json, manuscript_lineage_key,
                    non_blocking, created_at, updated_at
                ) VALUES (?, ?, '', 'COMPOSITE_FULL_GOAL', ?, 'STAGE2_BLIND_VERIFY', 'CORE_L3', 8, 9, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    review_id, qid, conf["chair_session_id"], pre_s1, now,
                    f"{qid} 组合完备核验", active_rev, summary, ids_json, ids_json,
                    json.dumps(obs_ids, ensure_ascii=False), mlk, now, now,
                ),
            )
            data = {"review_id": review_id, "composite_entry_ids": entry_ids, "manuscript_lineage_key": mlk}
    conn.execute("UPDATE wave_conferences SET convergence_mode = ? WHERE conference_id = ?", (mode, conf["conference_id"]))
    return {"convergence_mode": mode, **data}
