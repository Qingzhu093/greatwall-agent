"""脉冲研讨会《研讨会公报》11 类正交动作、Pre-flight 干跑门禁（含「有槽必有单」守恒）与原子落地（v0.4.3-alpha.5）。

11 类正交动作：
1. `SET_TREE_SLOTS`：动态调树并发铲子配额（缩编不强杀，物理豁免退修纯叶子与人类总预备队）；
2. `PRUNE_BRANCH_TIP`：标记某枝末端 `is_pruned=1`，精准清理 `anchor_node_id=nid` 孤立前沿（零株连），在途慢铲子温和收尾；
3. `ARCHIVE_FAMILY`：归档停产学派树（严守保护期与开会后新 CORE L3 防误杀），可选捞取最多 2 末端走抢救性盲审；
4. `OPEN_NEW_TREE`：开辟正交新学派树（严禁复活死树），写入 `protection_waves_left=2` 与种子前沿；
5. `SPAWN_SYNTHESIS`：跨树双供体合体建新树（双亲须不同学派），写 `SYNTHESIS_MERGE` 种子前沿；
6. `MANAGE_FRONTIER_POOL`：前沿工单池治理（`DROP / REPRIORITIZE / SEED`）；
7. `RESOLVE_HOLIDAY_BETS`：待决夜科学假说池清算（`PROMOTE_TO_LEAD / DISMISSED`）；
8. `DISCRIMINATOR`：向工造司签发判别实验工单；
9. `MANAGE_LEMMA_GAP`：悬赏池治理（`CREATE / PROMOTE_LOAD_BEARING / DEMOTE_NON_BLOCKING / CANCEL`）；
10. `CONVERGE_SUBPROBLEM`：组合完备核验（`CONVERGE_FULL_COMPOSITE`，兼容单篇 `FULL_GOAL` 与多篇拼接）或饱和止盈（`CONVERGE_SATURATED`），一律触发方案 ② 人类硬审批；
11. `PAUSE_FOR_HUMAN`：挂起子题等待人类拍板（`AUTOPILOT` 物理禁用）。
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import sqlite3
import uuid
from typing import Any, Iterator

from ..db.enums import ALLOWED_CONVERGENCE_MODES, ALLOWED_WAVE_VERDICT_ACTIONS
from ..db_schema import ERR_INVALID_INPUT, ERR_LOCKED, ERR_NOT_FOUND, FailClosedError, utc_now_iso
from ..mcp_core_helpers import load_runtime_config, next_prefixed_id
from .effects_outbox import cancel_stale_effects_for_target, enqueue_runtime_effect
from .lifecycle_ops import submit_works_ticket
from .subproblem_locks import evaluate_subproblem_locks, get_subproblem_active_spec_revision, set_subproblem_state
from .tree_frontier import add_frontier_lead
from .wave_verdict_gap_actions import (
    exec_manage_lemma_gap_action,
    exec_spawn_synthesis_action,
    validate_manage_lemma_gap_action,
)
from .wave_verdict_pool_actions import (
    check_slot_supply_conservation,
    drain_live_nodes as _drain_live_nodes,
    enqueue_salvage_review,
    exec_converge_subproblem_action as _exec_converge,
    exec_manage_frontier_pool_action,
    exec_resolve_holiday_bets_action,
    preflight_validate_pool_and_bet_action,
    validate_manage_frontier_pool_static,
    validate_resolve_holiday_bets_static,
)


_PHASES = (
    ("ARCHIVE_FAMILY", "PRUNE_BRANCH_TIP", "SET_TREE_SLOTS"),
    ("OPEN_NEW_TREE", "SPAWN_SYNTHESIS"),
    ("MANAGE_FRONTIER_POOL", "RESOLVE_HOLIDAY_BETS"),
    ("DISCRIMINATOR", "MANAGE_LEMMA_GAP", "CONVERGE_SUBPROBLEM", "PAUSE_FOR_HUMAN"),
)
_PHASE_BY_ACTION = {action: phase for phase, actions in enumerate(_PHASES) for action in actions}


def _action_kind(action: dict[str, Any]) -> str:
    return str(action.get("type") or action.get("action_type") or "").strip().upper()


def _action_reason(action: dict[str, Any], default: str = "") -> str:
    return str(action.get("reason") or action.get("reason_md") or action.get("rationale_md") or default).strip()


def _validate_wave_requires(requires: Any) -> list[str]:
    if requires is None:
        return []
    if not isinstance(requires, list):
        raise FailClosedError(ERR_INVALID_INPUT, "requires 必须为前置 ID 字符串数组")
    out: list[str] = []
    for raw in requires:
        req = str(raw or "").strip()
        if not req:
            continue
        if req.startswith("L3-") or (req.startswith("OBS:") and req.endswith(":PASS") and len(req) > len("OBS::PASS")):
            if req not in out:
                out.append(req)
        else:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"非法 requires 条目 {req!r}：仅支持 'L3-###' 或 'OBS:<instrument_id>:PASS'",
            )
    return out


def validate_wave_actions(actions: list[dict[str, Any]]) -> None:
    """静态结构校验：检查动作枚举、必填字段与排他规则。"""
    if not isinstance(actions, list):
        raise FailClosedError(ERR_INVALID_INPUT, "《研讨会公报》actions 必须为动作数组")

    converge_modes: list[str] = []
    has_new_tree_growth = False

    for idx, action in enumerate(actions):
        if not isinstance(action, dict):
            raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] 必须为对象")
        kind = _action_kind(action)
        if kind not in ALLOWED_WAVE_VERDICT_ACTIONS:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"actions[{idx}] 非法动作类型 {kind!r}，仅允许 11 类正交动作 {sorted(ALLOWED_WAVE_VERDICT_ACTIONS)}",
            )

        if kind == "SET_TREE_SLOTS":
            if not str(action.get("family_id") or "").strip():
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] SET_TREE_SLOTS 必须提供 family_id")
            sq = action.get("slot_quota")
            if type(sq) is not int or sq < 0:
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] SET_TREE_SLOTS 的 slot_quota 须为 >=0 整数")

        elif kind == "PRUNE_BRANCH_TIP":
            nid = str(action.get("node_id") or action.get("target_node_id") or "").strip()
            if not nid:
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] PRUNE_BRANCH_TIP 必须提供 node_id")
            if not _action_reason(action):
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] PRUNE_BRANCH_TIP 必须提供 reason")
            cancel_gaps = action.get("cancel_gap_ids")
            if cancel_gaps is not None and (not isinstance(cancel_gaps, list) or any(not isinstance(g, str) for g in cancel_gaps)):
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] cancel_gap_ids 必须为字符串数组")

        elif kind == "ARCHIVE_FAMILY":
            if not str(action.get("family_id") or "").strip():
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] ARCHIVE_FAMILY 必须提供 family_id")
            if not _action_reason(action):
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] ARCHIVE_FAMILY 必须提供 reason")
            snids = action.get("salvage_node_ids")
            if snids is not None and (not isinstance(snids, list) or any(not isinstance(x, str) for x in snids)):
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] salvage_node_ids 必须为节点 ID 数组")

        elif kind == "OPEN_NEW_TREE":
            has_new_tree_growth = True
            sig = str(action.get("mechanism_signature") or "").strip()
            if not sig or len(sig) > 200:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"actions[{idx}] OPEN_NEW_TREE 必须提供 1–200 字的 mechanism_signature（实收 {len(sig)} 字）",
                )
            if not str(action.get("orthogonal_contrast") or "").strip():
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] OPEN_NEW_TREE 必须填写 orthogonal_contrast 正交声明")
            sq = action.get("slot_quota", 1)
            if type(sq) is not int or sq < 1:
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] OPEN_NEW_TREE 的 slot_quota 须为 >=1 整数")
            if "requires" in action:
                _validate_wave_requires(action.get("requires"))

        elif kind == "SPAWN_SYNTHESIS":
            has_new_tree_growth = True
            for key in ("primary_node_id", "secondary_node_id", "synthesis_goal_md"):
                if not str(action.get(key) or "").strip():
                    raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] SPAWN_SYNTHESIS 必须填写非空 {key}")
            sq = action.get("slot_quota", 1)
            if type(sq) is not int or sq < 1:
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] SPAWN_SYNTHESIS 的 slot_quota 须为 >=1 整数")
            if "requires" in action:
                _validate_wave_requires(action.get("requires"))

        elif kind == "DISCRIMINATOR":
            desc = str(action.get("description") or action.get("probe_requirement_md") or "").strip()
            if not desc:
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] DISCRIMINATOR 必须提供 description")

        elif kind == "MANAGE_LEMMA_GAP":
            pass

        elif kind == "MANAGE_FRONTIER_POOL":
            validate_manage_frontier_pool_static(action, idx)

        elif kind == "RESOLVE_HOLIDAY_BETS":
            validate_resolve_holiday_bets_static(action, idx)

        elif kind == "CONVERGE_SUBPROBLEM":
            mode = str(action.get("mode") or action.get("convergence_mode") or "").strip().upper()
            if mode not in ALLOWED_CONVERGENCE_MODES:
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] 非法收敛模式 mode={mode!r}")
            summary = str(action.get("summary_md") or action.get("rationale_md") or "").strip()
            if not summary:
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] CONVERGE_SUBPROBLEM 必须提供 summary_md")
            ids = action.get("composite_entry_ids") or []
            if not isinstance(ids, list) or any(not isinstance(e, str) or not e.strip() for e in ids):
                raise FailClosedError(ERR_INVALID_INPUT, f"actions[{idx}] composite_entry_ids 必须为馆藏编号数组")
            if mode == "CONVERGE_FULL_COMPOSITE" and (len(ids) < 1 or len(set(ids)) != len(ids)):
                raise FailClosedError(ERR_INVALID_INPUT, "CONVERGE_FULL_COMPOSITE 须点名至少 1 篇不同的核心 L3（单篇须为 FULL_GOAL，多篇须组合覆盖完整目标）")
            converge_modes.append(mode)

        elif kind == "PAUSE_FOR_HUMAN":
            pass

    if len(converge_modes) > 1:
        raise FailClosedError(ERR_INVALID_INPUT, "每份《研讨会公报》至多只能包含一条 CONVERGE_SUBPROBLEM 动作")
    if "CONVERGE_SATURATED" in converge_modes and has_new_tree_growth:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            "收敛排他硬锁：宣布 CONVERGE_SATURATED（饱和止盈）时不可同时夹带 OPEN_NEW_TREE 或 SPAWN_SYNTHESIS",
        )


def _node(conn: sqlite3.Connection, question_id: str, node_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
        (node_id, question_id),
    ).fetchone()
    if row is None:
        raise FailClosedError(ERR_NOT_FOUND, f"子题 {question_id} 无节点 {node_id!r}")
    return row


def preflight_validate_wave_actions(
    conn: sqlite3.Connection,
    conf: sqlite3.Row,
    actions: list[dict[str, Any]],
) -> dict[str, Any]:
    """五道 Pre-flight 数据库干跑硬门禁（提交公报与带补丁批复前均执行，任一违例立刻 Fail-Closed）：
    1. 总铲子守恒：推演执行所有调槽/归档/开树/合体后，活跃树 sum(slot_quota) <= M；
    2. 保护期与防误杀：禁止归档 protection_waves_left > 0 或开会后新出核心 L3 的树，禁止复用 ARCHIVED 死树名；
    3. 真跨树合体与正交签名：SPAWN_SYNTHESIS 双亲必须属于不同学派树；
    4. 收敛排他与实证门槛：CONVERGE_FULL_COMPOSITE 须至少 1 篇当前口径有效核心 L3（rigor>=7；单篇须为 FULL_GOAL）；CONVERGE_SATURATED 须无 OPEN 承重缺口；
    5. 有槽必有单守恒：每棵预演后 slot_quota > 0 的已有活跃树必须有在跑主线节点或 >=1 条可用 OPEN 主线工单（结题/挂起豁免）。
    """
    validate_wave_actions(actions)
    qid = str(conf["question_id"])
    qrow = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
    if qrow is None:
        raise FailClosedError(ERR_NOT_FOUND, f"子题 {qid!r} 不存在")
    cfg = load_runtime_config()
    from .operator_policy import active_arrangements, effective_policy
    arrs_now = active_arrangements(conn)
    q_pol = effective_policy(arrs_now, question_id=qid, base=dict(qrow))
    proj_pol = effective_policy(arrs_now)
    p0_row = conn.execute("SELECT autonomy_mode FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    eff_autonomy = str(proj_pol.get("autonomy_mode") or (p0_row["autonomy_mode"] if p0_row else "") or "AUTOPILOT").upper()
    max_slots = int(q_pol.get("max_active_branches") or qrow["max_active_branches"] or cfg.get("max_active_branches_per_question", 4))
    active_rev = get_subproblem_active_spec_revision(conn, qid)

    families = {
        str(r["family_id"]): dict(r)
        for r in conn.execute("SELECT * FROM method_families WHERE question_id = ?", (qid,)).fetchall()
    }
    sim_slots: dict[str, int] = {
        fid: int(f.get("slot_quota") or 0)
        for fid, f in families.items()
        if str(f.get("family_status") or "ACTIVE") == "ACTIVE"
    }
    archived_in_plan: set[str] = set()
    created_fids: set[str] = set()
    pruned_node_ids: set[str] = set()
    dropped_lead_ids: set[str] = set()
    seeded_leads_by_family: dict[str, int] = {}
    violations: list[str] = []

    # 预先登记本公报计划归档、剪枝与新建的学派树，供同公报 MANAGE_FRONTIER_POOL / RESOLVE_HOLIDAY_BETS 精确引用
    pruned_in_plan: set[str] = set()
    for a in actions:
        ak = _action_kind(a)
        if ak == "ARCHIVE_FAMILY":
            afid = str(a.get("family_id") or "").strip()
            if afid:
                archived_in_plan.add(afid)
        elif ak == "PRUNE_BRANCH_TIP":
            pnid = str(a.get("node_id") or a.get("target_node_id") or "").strip()
            if pnid:
                pruned_in_plan.add(pnid)
        elif ak == "OPEN_NEW_TREE":
            nfid = str(a.get("family_id") or a.get("target_family_id") or "").strip()
            if nfid:
                created_fids.add(nfid)
        elif ak == "SPAWN_SYNTHESIS":
            tfid = str(a.get("target_family_id") or "").strip()
            if tfid:
                created_fids.add(tfid)
    archived_in_plan_seen: set[str] = set()
    created_fids_seen: set[str] = set()

    for idx, action in enumerate(actions):
        kind = _action_kind(action)

        if kind == "ARCHIVE_FAMILY":
            fid = str(action.get("family_id") or "").strip()
            fam = families.get(fid)
            if fam is None:
                violations.append(f"actions[{idx}] ARCHIVE_FAMILY：学派树 {fid!r} 不存在")
                continue
            if str(fam.get("family_status")) == "ARCHIVED":
                violations.append(f"actions[{idx}] ARCHIVE_FAMILY：学派树 {fid!r} 已处于 ARCHIVED 状态")
                continue
            prot = int(fam.get("protection_waves_left") or 0)
            if prot > 0:
                violations.append(
                    f"actions[{idx}] 保护期拦截：学派树 {fid!r} 尚余 {prot} 波保护期，严禁 ARCHIVE_FAMILY"
                )
            new_l3 = conn.execute(
                """
                SELECT entry_id FROM internal_research_ledger
                WHERE question_id = ? AND author_family_id = ?
                  AND ledger_type = 'L3_VERIFIED' AND is_active = 1
                  AND COALESCE(entry_tier, 'CORE') = 'CORE'
                  AND created_at >= ?
                LIMIT 1
                """,
                (qid, fid, str(conf["created_at"])),
            ).fetchone()
            if new_l3 is not None:
                violations.append(
                    f"actions[{idx}] 防误杀拦截：学派树 {fid!r} 在开会后已产出新主干 CORE L3（{new_l3['entry_id']}），禁止永久归档（如需腾槽请使用 SET_TREE_SLOTS 将 slot_quota 置为 0 可逆休耕）"
                )
            archived_in_plan_seen.add(fid)
            sim_slots.pop(fid, None)

        elif kind == "SET_TREE_SLOTS":
            fid = str(action.get("family_id") or "").strip()
            fam = families.get(fid)
            if fam is None or str(fam.get("family_status")) != "ACTIVE":
                violations.append(f"actions[{idx}] SET_TREE_SLOTS：活跃学派树 {fid!r} 不存在")
                continue
            new_q = int(action["slot_quota"])
            sim_slots[fid] = new_q

        elif kind == "PRUNE_BRANCH_TIP":
            nid = str(action.get("node_id") or action.get("target_node_id") or "").strip()
            row = conn.execute(
                "SELECT node_id FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
                (nid, qid),
            ).fetchone()
            if row is None:
                violations.append(f"actions[{idx}] PRUNE_BRANCH_TIP：子题 {qid} 无节点 {nid!r}")
            else:
                pruned_node_ids.add(nid)

        elif kind == "MANAGE_LEMMA_GAP":
            try:
                validate_manage_lemma_gap_action(conn, qid, action, idx)
            except FailClosedError as exc:
                violations.append(exc.message)

        elif kind in ("MANAGE_FRONTIER_POOL", "RESOLVE_HOLIDAY_BETS"):
            preflight_validate_pool_and_bet_action(
                conn,
                qid=qid,
                kind=kind,
                action=action,
                idx=idx,
                families=families,
                created_fids=created_fids,
                archived_in_plan=archived_in_plan,
                pruned_in_plan=pruned_in_plan,
                violations=violations,
                dropped_lead_ids=dropped_lead_ids,
                seeded_leads_by_family=seeded_leads_by_family,
            )

        elif kind == "OPEN_NEW_TREE":
            fid = str(action.get("family_id") or "").strip()
            if fid:
                existing = families.get(fid)
                if existing is not None:
                    if str(existing.get("family_status")) == "ARCHIVED":
                        violations.append(
                            f"actions[{idx}] 防复活死树拦截：学派树 {fid!r} 已归档（ARCHIVED），严禁通过 OPEN_NEW_TREE 复用或复活"
                        )
                    else:
                        violations.append(f"actions[{idx}] OPEN_NEW_TREE：学派树 {fid!r} 已存在，请用 SET_TREE_SLOTS")
                if fid in created_fids_seen:
                    violations.append(f"actions[{idx}] OPEN_NEW_TREE：同一公报中 family_id={fid!r} 重复")
                created_fids_seen.add(fid)
            key = fid or f"__new_tree_{idx}"
            sim_slots[key] = int(action.get("slot_quota", 1))

        elif kind == "SPAWN_SYNTHESIS":
            p_id = str(action.get("primary_node_id") or "").strip()
            s_id = str(action.get("secondary_node_id") or "").strip()
            p_row = conn.execute(
                "SELECT node_id, family_id FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
                (p_id, qid),
            ).fetchone()
            s_row = conn.execute(
                "SELECT node_id, family_id FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
                (s_id, qid),
            ).fetchone()
            if p_row is None or s_row is None:
                violations.append(f"actions[{idx}] SPAWN_SYNTHESIS：双供体节点 {p_id!r} / {s_id!r} 不全属于子题 {qid}")
            elif str(p_row["family_id"] or "") == str(s_row["family_id"] or ""):
                violations.append(
                    f"actions[{idx}] 真跨树合体拦截：primary={p_id} 与 secondary={s_id} 属于同一学派树 {p_row['family_id']!r}（同树合并请走树内 INTRA_TREE_MERGE）"
                )
            tfid = str(action.get("target_family_id") or "").strip()
            if tfid:
                existing = families.get(tfid)
                if existing is not None and str(existing.get("family_status")) == "ARCHIVED":
                    violations.append(f"actions[{idx}] SPAWN_SYNTHESIS：不可复用已归档学派名 {tfid!r}")
                elif tfid in created_fids_seen:
                    violations.append(f"actions[{idx}] SPAWN_SYNTHESIS：同一公报中 target_family_id={tfid!r} 与其他新建树重名")
                created_fids_seen.add(tfid)
            key = tfid or f"__syn_tree_{idx}"
            sim_slots[key] = int(action.get("slot_quota", 1))

        elif kind == "CONVERGE_SUBPROBLEM":
            mode = str(action.get("mode") or action.get("convergence_mode") or "").strip().upper()
            if mode == "CONVERGE_SATURATED":
                open_gap = conn.execute(
                    "SELECT gap_id FROM open_lemma_gaps WHERE question_id = ? AND status = 'OPEN' AND gap_tier = 'LOAD_BEARING' LIMIT 1",
                    (qid,),
                ).fetchone()
                if open_gap is not None:
                    violations.append(
                        f"actions[{idx}] 饱和止盈拦截：子题 {qid} 仍有未决承重缺口 {open_gap['gap_id']}，不可 CONVERGE_SATURATED"
                    )
            elif mode == "CONVERGE_FULL_COMPOSITE":
                entry_ids = [str(e).strip() for e in (action.get("composite_entry_ids") or [])]
                rows = conn.execute(
                    """
                    SELECT entry_id, goal_coverage FROM internal_research_ledger
                    WHERE question_id = ?
                      AND entry_id IN (SELECT value FROM json_each(?))
                      AND ledger_type = 'L3_VERIFIED' AND is_active = 1
                      AND verified_spec_revision >= ?
                      AND rigor_score >= 7
                      AND COALESCE(entry_tier, 'CORE') = 'CORE'
                    """,
                    (qid, json.dumps(entry_ids), active_rev),
                ).fetchall()
                if len(rows) != len(entry_ids):
                    violations.append(
                        f"actions[{idx}] 收敛核验拦截：composite_entry_ids 须全部为当前口径 v{active_rev}、有效且 rigor>=7 的主干 CORE L3"
                    )
                elif len(rows) == 1 and str(rows[0]["goal_coverage"] or "") != "FULL_GOAL":
                    violations.append(
                        f"actions[{idx}] 单篇收敛拦截：仅点名 1 篇 {rows[0]['entry_id']} 时，该篇必须经盲审标为 goal_coverage='FULL_GOAL'（部分引理须至少 2 篇组合拼接）"
                    )

        elif kind == "PAUSE_FOR_HUMAN":
            if eff_autonomy == "AUTOPILOT":
                violations.append(
                    f"actions[{idx}] AUTOPILOT 硬契约拦截：全自动无人值守模式下物理禁止 PAUSE_FOR_HUMAN 挂起全院！"
                    "请在当前保守默认口径下给出确定性调度动作，并将需人类事后审阅的口径疑问写入 human_review_notes_md。"
                )

    for fid in archived_in_plan_seen:
        if any(_action_kind(a) == "SET_TREE_SLOTS" and str(a.get("family_id") or "").strip() == fid and int(a.get("slot_quota", 0)) > 0 for a in actions):
            violations.append(f"冲突动作：不能在同一公报中对学派树 {fid!r} 既 ARCHIVE_FAMILY 又分配正 slot_quota")
        sim_slots.pop(fid, None)

    total_after = sum(max(0, int(v)) for v in sim_slots.values())
    if total_after > max_slots:
        violations.append(
            f"总铲子守恒拦截：拟调整后子题 {qid} 活跃树总槽位 sum(slot_quota)={total_after} 超过子题上限 M={max_slots}（请先通过 SET_TREE_SLOTS 缩编或 ARCHIVE_FAMILY 腾槽）"
        )

    check_slot_supply_conservation(
        conn,
        qid=qid,
        actions=actions,
        sim_slots=sim_slots,
        created_fids=created_fids,
        pruned_node_ids=pruned_node_ids,
        dropped_lead_ids=dropped_lead_ids,
        seeded_leads_by_family=seeded_leads_by_family,
        violations=violations,
    )

    if violations:
        raise FailClosedError(ERR_LOCKED, "Pre-flight 公报干跑门禁拦截：\n- " + "\n- ".join(violations))

    return {
        "question_id": qid,
        "max_slots": max_slots,
        "simulated_slots_by_family": sim_slots,
        "total_slots_after": total_after,
    }


@dataclass(frozen=True)
class PreparedBranch:
    """兼容旧调用签名保留的数据类；v0.3.3 统一由 reconcile_tree_frontier_spawns 在解开会锁后原子拉起工作树。"""
    node_id: str = ""
    branch_id: str = ""


@contextmanager
def prepare_wave_growth(
    conn: sqlite3.Connection, workspace_root: str, conference_id: str | None,
) -> Iterator[dict[int, PreparedBranch]]:
    """兼容旧控制面调用的空上下文管理器（v0.3.3 改为原子落库前沿池 + 解除开会锁后 reconcile 统一拉树）。"""
    yield {}


def _exec_set_tree_slots(conn: sqlite3.Connection, conf: sqlite3.Row, action: dict[str, Any], now: str) -> dict[str, Any]:
    qid = str(conf["question_id"])
    fid = str(action["family_id"]).strip()
    new_quota = int(action["slot_quota"])
    fam = conn.execute(
        "SELECT * FROM method_families WHERE question_id = ? AND family_id = ? AND family_status = 'ACTIVE'",
        (qid, fid),
    ).fetchone()
    if fam is None:
        raise FailClosedError(ERR_LOCKED, f"活跃学派树 {fid!r} 不存在")
    old_quota = int(fam["slot_quota"] or 0)
    conn.execute(
        "UPDATE method_families SET slot_quota = ? WHERE question_id = ? AND family_id = ?",
        (new_quota, qid, fid),
    )
    # 若缩编后配额小于在途主线铲子数，按创建时间倒序温和 DRAIN 多余主线铲子；物理豁免退修纯叶子与人类总预备队
    live_nodes = conn.execute(
        """
        SELECT * FROM lineage_nodes
        WHERE question_id = ? AND family_id = ?
          AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
          AND control_state NOT IN ('HIBERNATED', 'DRAIN_AFTER_TURN')
          AND COALESCE(is_revise_leaf, 0) = 0
          AND COALESCE(is_human_reserve, 0) = 0
        ORDER BY created_at DESC, generation DESC
        """,
        (qid, fid),
    ).fetchall()
    drained_ids: list[str] = []
    if len(live_nodes) > new_quota:
        excess = live_nodes[: len(live_nodes) - new_quota]
        drained_ids = _drain_live_nodes(conn, excess, reason="DRAINED_BY_SLOT_REDUCTION", now=now)
    return {
        "family_id": fid,
        "old_slot_quota": old_quota,
        "new_slot_quota": new_quota,
        "drained_node_ids": drained_ids,
    }


def _exec_prune_branch_tip(conn: sqlite3.Connection, conf: sqlite3.Row, action: dict[str, Any], now: str) -> dict[str, Any]:
    qid = str(conf["question_id"])
    nid = str(action.get("node_id") or action.get("target_node_id") or "").strip()
    reason = _action_reason(action, "PRUNED_BY_WAVE_CONFERENCE")
    target = _node(conn, qid, nid)
    conn.execute("UPDATE lineage_nodes SET is_pruned = 1, updated_at = ? WHERE node_id = ?", (now, nid))
    # 精准零株连：清理以被剪末端为直接锚点或 INTRA_MERGE 副供体的未认领 OPEN 工单，绝不株连整棵树或兄弟支线
    cur_ab = conn.execute(
        """
        UPDATE tree_frontier_leads SET status = 'DROPPED', updated_at = ?
        WHERE question_id = ? AND status = 'OPEN'
          AND (
              anchor_node_id = ?
              OR EXISTS (SELECT 1 FROM json_each(COALESCE(secondary_node_ids_json, '[]')) WHERE value = ?)
          )
        """,
        (now, qid, nid, nid),
    )
    cancelled_gaps: list[str] = []
    for gid in action.get("cancel_gap_ids") or []:
        g_clean = str(gid).strip()
        if not g_clean:
            continue
        cur_g = conn.execute(
            "UPDATE open_lemma_gaps SET status = 'CANCELLED' WHERE gap_id = ? AND question_id = ? AND status = 'OPEN'",
            (g_clean, qid),
        )
        if cur_g.rowcount > 0:
            cancelled_gaps.append(g_clean)
    live_target = conn.execute(
        """
        SELECT * FROM lineage_nodes
        WHERE question_id = ? AND node_id = ?
          AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
          AND control_state NOT IN ('HIBERNATED', 'DRAIN_AFTER_TURN')
        """,
        (qid, nid),
    ).fetchall()
    drained_ids = _drain_live_nodes(conn, live_target, reason="PRUNED_BY_WAVE_CONFERENCE", now=now, mark_pruned=True)
    conn.execute(
        """
        INSERT INTO node_interventions(
            intervention_id, node_id, question_id, action, actor_source, cross_branch_note, details_json, created_at
        ) VALUES (?, ?, ?, 'TIP_PRUNED', 'control_plane', ?, ?, ?)
        """,
        (
            f"int_{uuid.uuid4().hex[:10]}", nid, qid, reason[:2000],
            json.dumps({"conference_id": str(conf["conference_id"]), "branch_id": str(target["branch_id"])}, ensure_ascii=False),
            now,
        ),
    )
    return {
        "node_id": nid,
        "family_id": target["family_id"],
        "abandoned_leads_count": int(cur_ab.rowcount or 0),
        "cancelled_gap_ids": cancelled_gaps,
        "drained_node_ids": drained_ids,
    }


def _exec_archive_family(conn: sqlite3.Connection, conf: sqlite3.Row, action: dict[str, Any], now: str) -> dict[str, Any]:
    qid = str(conf["question_id"])
    fid = str(action["family_id"]).strip()
    fam = conn.execute("SELECT * FROM method_families WHERE question_id = ? AND family_id = ?", (qid, fid)).fetchone()
    if fam is None or str(fam["family_status"]) == "ARCHIVED":
        raise FailClosedError(ERR_LOCKED, f"学派树 {fid!r} 不存在或已归档")
    if int(fam["protection_waves_left"] or 0) > 0:
        raise FailClosedError(ERR_LOCKED, f"学派树 {fid!r} 仍在保护期")
    if conn.execute(
        """
        SELECT 1 FROM internal_research_ledger
        WHERE question_id = ? AND author_family_id = ? AND ledger_type = 'L3_VERIFIED'
          AND is_active = 1 AND COALESCE(entry_tier, 'CORE') = 'CORE' AND created_at >= ?
        """,
        (qid, fid, str(conf["created_at"])),
    ).fetchone() is not None:
        raise FailClosedError(ERR_LOCKED, f"学派树 {fid!r} 开会后已出新主干 CORE L3，跳过永久归档")

    conn.execute("UPDATE method_families SET family_status = 'ARCHIVED', slot_quota = 0 WHERE question_id = ? AND family_id = ?", (qid, fid))
    cur_ab = conn.execute(
        "UPDATE tree_frontier_leads SET status = 'DROPPED', updated_at = ? WHERE question_id = ? AND family_id = ? AND status = 'OPEN'",
        (now, qid, fid),
    )
    live_nodes = conn.execute(
        """
        SELECT * FROM lineage_nodes
        WHERE question_id = ? AND family_id = ?
          AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
          AND control_state NOT IN ('HIBERNATED', 'DRAIN_AFTER_TURN')
        """,
        (qid, fid),
    ).fetchall()
    drained_ids = _drain_live_nodes(conn, live_nodes, reason="ARCHIVED_BY_WAVE_CONFERENCE", now=now)

    salvage_review_ids: list[str] = []
    if bool(action.get("salvage_audit", False)):
        explicit_ids = [str(x).strip() for x in (action.get("salvage_node_ids") or []) if str(x).strip()]
        target_rows: list[sqlite3.Row] = []
        if explicit_ids:
            for snid in explicit_ids:
                r = conn.execute(
                    "SELECT * FROM lineage_nodes WHERE question_id = ? AND family_id = ? AND node_id = ?",
                    (qid, fid, snid),
                ).fetchone()
                if r is not None:
                    target_rows.append(r)
        else:
            target_rows = conn.execute(
                """
                SELECT n.*
                FROM lineage_nodes n
                WHERE n.question_id = ? AND n.family_id = ?
                  AND COALESCE(n.is_pruned, 0) = 0
                  AND COALESCE(n.is_revise_leaf, 0) = 0
                  AND (COALESCE(n.readme_md, '') != '' OR COALESCE(n.about_md, '') != '')
                  AND n.evidence_grade IN ('MEASURED', 'ARTIFACT_ONLY')
                  AND NOT EXISTS (
                      SELECT 1 FROM lineage_nodes c
                      WHERE c.parent_node_id = n.node_id
                        AND COALESCE(c.is_pruned, 0) = 0
                        AND COALESCE(c.is_revise_leaf, 0) = 0
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM internal_research_ledger l
                      WHERE l.author_node_id = n.node_id AND l.ledger_type = 'L3_VERIFIED' AND l.is_active = 1
                  )
                ORDER BY COALESCE(n.briefing_sealed_at, n.updated_at) DESC
                LIMIT 2
                """,
                (qid, fid),
            ).fetchall()
        for row in target_rows:
            rid = enqueue_salvage_review(conn, row, now)
            if rid:
                salvage_review_ids.append(rid)

    return {
        "family_id": fid,
        "abandoned_leads_count": int(cur_ab.rowcount or 0),
        "drained_node_ids": drained_ids,
        "salvage_review_ids": salvage_review_ids,
    }


def _exec_open_new_tree(conn: sqlite3.Connection, conf: sqlite3.Row, action: dict[str, Any], now: str) -> dict[str, Any]:
    qid = str(conf["question_id"])
    fid = str(action.get("family_id") or action.get("target_family_id") or f"fam_{qid.lower()}_{uuid.uuid4().hex[:6]}").strip()
    sig = str(action["mechanism_signature"]).strip()[:200]
    contrast = str(action.get("orthogonal_contrast") or "").strip()
    slot_quota = int(action.get("slot_quota", 1))
    seed_goal = str(action.get("seed_goal_md") or action.get("gap_directive_md") or sig).strip()
    clean_reqs = _validate_wave_requires(action.get("requires"))

    existing = conn.execute(
        "SELECT family_status FROM method_families WHERE question_id = ? AND family_id = ?",
        (qid, fid),
    ).fetchone()
    if existing is not None:
        raise FailClosedError(ERR_LOCKED, f"学派树 {fid!r} 已存在（状态 {existing['family_status']}），无法重复新建")

    conn.execute(
        """
        INSERT INTO method_families(
            family_id, question_id, mechanism_signature, declared_mechanism_signature_md, orthogonal_contrast,
            family_status, slot_quota, protection_waves_left, latest_tree_mandate_md,
            donor_node_ids_json, donor_family_ids_json, created_at
        ) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, 2, ?, '[]', '[]', ?)
        """,
        (fid, qid, sig, sig, contrast, slot_quota, seed_goal[:4000], now),
    )
    goal_with_reqs = seed_goal + (f"\n\n[前置条件] {', '.join(clean_reqs)}" if clean_reqs else "")
    lead = add_frontier_lead(
        conn,
        question_id=qid,
        family_id=fid,
        goal_md=goal_with_reqs,
        lead_kind="EXTEND",
        created_by_source="conference_communique",
        requires=clean_reqs,
        priority=200,
    )
    return {
        "family_id": fid,
        "slot_quota": slot_quota,
        "protection_waves_left": 2,
        "seed_lead_id": lead["lead_id"],
        "requires": clean_reqs,
    }


def _exec_spawn_synthesis(
    conn: sqlite3.Connection,
    conf: sqlite3.Row,
    action: dict[str, Any],
    now: str,
    *,
    all_actions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return exec_spawn_synthesis_action(
        conn,
        conf,
        action,
        now,
        all_actions=all_actions or [],
        clean_reqs=_validate_wave_requires(action.get("requires")),
    )


def execute_wave_phases(
    conn: sqlite3.Connection,
    conf: sqlite3.Row,
    actions: list[dict[str, Any]],
    prepared: dict[int, PreparedBranch] | None = None,
    now: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[str]]:
    """按三阶段拓扑序原子执行 11 类正交动作；返回 (executed, skipped, newly_created_family_ids)。"""
    ts = now or utc_now_iso()
    executed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    newly_created_fids: set[str] = set()

    ordered = sorted(enumerate(actions), key=lambda pair: _PHASE_BY_ACTION[_action_kind(pair[1])])
    for _index, action in ordered:
        kind = _action_kind(action)
        try:
            if kind == "ARCHIVE_FAMILY":
                result = _exec_archive_family(conn, conf, action, ts)
            elif kind == "PRUNE_BRANCH_TIP":
                result = _exec_prune_branch_tip(conn, conf, action, ts)
            elif kind == "SET_TREE_SLOTS":
                result = _exec_set_tree_slots(conn, conf, action, ts)
            elif kind == "OPEN_NEW_TREE":
                result = _exec_open_new_tree(conn, conf, action, ts)
                newly_created_fids.add(str(result["family_id"]))
            elif kind == "SPAWN_SYNTHESIS":
                result = _exec_spawn_synthesis(conn, conf, action, ts, all_actions=actions)
                newly_created_fids.add(str(result["family_id"]))
            elif kind == "MANAGE_FRONTIER_POOL":
                result = exec_manage_frontier_pool_action(
                    conn, conf, action, ts, validate_requires_fn=_validate_wave_requires
                )
            elif kind == "RESOLVE_HOLIDAY_BETS":
                result = exec_resolve_holiday_bets_action(conn, conf, action, ts)
            elif kind == "MANAGE_LEMMA_GAP":
                result = exec_manage_lemma_gap_action(conn, conf, action, ts)
            elif kind == "DISCRIMINATOR":
                desc = str(action.get("description") or action.get("probe_requirement_md") or "").strip()
                tgt_nodes = [str(x).strip() for x in (action.get("target_node_ids") or []) if str(x).strip()]
                missing_artifact_nodes: list[str] = []
                for tnid in tgt_nodes:
                    nrow = conn.execute(
                        "SELECT retained_snapshot_abs_path, candidate_rel_path FROM lineage_nodes WHERE node_id = ?",
                        (tnid,),
                    ).fetchone()
                    has_obs_snap = (
                        conn.execute(
                            "SELECT 1 FROM observations WHERE node_id = ? AND COALESCE(frozen_code_snapshot_path, '') != '' LIMIT 1",
                            (tnid,),
                        ).fetchone()
                        is not None
                    )
                    snap_ok = bool(nrow and str(nrow["retained_snapshot_abs_path"] or "").strip())
                    cand_ok = bool(nrow and str(nrow["candidate_rel_path"] or "").strip())
                    if not (has_obs_snap or snap_ok or cand_ok):
                        missing_artifact_nodes.append(tnid)
                eff_desc = desc
                if missing_artifact_nodes:
                    eff_desc = (
                        f"{desc}\n\n[内核前置提示] 节点 {', '.join(missing_artifact_nodes)} 未检出已封存可测快照（可能为纯理论节点）；"
                        "若无法直接对目标节点快照跑对比，请作为通用分析仪器注册并附带标准对照组校准后清晰说明结案。"
                    )
                ticket = submit_works_ticket(
                    conn,
                    question_id=str(conf["question_id"]),
                    ticket_type="DISCRIMINATOR",
                    instrument_id=action.get("instrument_id"),
                    description=eff_desc,
                    source=f"wave_conference:{conf['conference_id']}",
                    target_node_ids=tgt_nodes,
                )
                result = {
                    "ticket_id": ticket["ticket_id"],
                    "description": desc,
                    "target_node_ids": tgt_nodes,
                    **({"missing_artifact_nodes": missing_artifact_nodes} if missing_artifact_nodes else {}),
                }
            elif kind == "PAUSE_FOR_HUMAN":
                reason = _action_reason(action, json.loads(conf["verdict_json"] or "{}").get("rationale_md", ""))
                result = set_subproblem_state(
                    conn,
                    question_id=str(conf["question_id"]),
                    desired_state="PAUSED",
                    actor_source="chief_approved",
                    reason=reason or "PAUSE_FOR_HUMAN",
                )
            else:
                result = _exec_converge(conn, conf, action, ts)
        except FailClosedError as exc:
            if exc.code != ERR_LOCKED:
                raise
            skipped.append({"action": kind, "reason": exc.message})
        else:
            executed.append({"action": kind, **result})
    return executed, skipped, newly_created_fids
