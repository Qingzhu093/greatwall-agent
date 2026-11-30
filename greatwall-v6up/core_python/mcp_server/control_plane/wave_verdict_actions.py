"""脉冲研讨会《研讨会公报》8 类标准动作、四道 Pre-flight 干跑门禁与原子落地（v0.3.3）。

8 类标准动作：
1. `SET_TREE_SLOTS`：动态调树并发铲子配额（缩编不强杀，多余在途铲子下发温和 `DRAIN_AFTER_TURN`）；
2. `PRUNE_BRANCH_TIP`：标记某枝末端 `is_pruned=1`，清理孤立前沿与可选缺口，在途慢铲子温和收尾；
3. `ARCHIVE_FAMILY`：归档停产学派树（严守保护期与开会后新 L3 防误杀），可选自动捞取最多 2 末端走抢救性盲审；
4. `OPEN_NEW_TREE`：开辟正交新学派树（严禁复活死树），写入 `protection_waves_left=1` 与种子前沿；
5. `SPAWN_SYNTHESIS`：跨树双供体合体建新树（双亲须不同学派），写 `CROSS_TREE_SYNTHESIS` 种子前沿；
6. `DISCRIMINATOR`：向工造司签发判别实验工单；
7. `CONVERGE_SUBPROBLEM`：组合完备核验（`CONVERGE_FULL_COMPOSITE`）或饱和止盈（`CONVERGE_SATURATED`）；
8. `PAUSE_FOR_HUMAN`：挂起子题等待人类拍板。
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
from .effects_outbox import cancel_stale_effects_for_target
from .lifecycle_ops import submit_works_ticket
from .subproblem_locks import evaluate_subproblem_locks, get_subproblem_active_spec_revision, set_subproblem_state
from .tree_frontier import add_frontier_lead


_PHASES = (
    ("ARCHIVE_FAMILY", "PRUNE_BRANCH_TIP", "SET_TREE_SLOTS"),
    ("OPEN_NEW_TREE", "SPAWN_SYNTHESIS"),
    ("DISCRIMINATOR", "CONVERGE_SUBPROBLEM", "PAUSE_FOR_HUMAN"),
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
                f"actions[{idx}] 非法动作类型 {kind!r}，v0.3.3 仅允许 {sorted(ALLOWED_WAVE_VERDICT_ACTIONS)}",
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
            if mode == "CONVERGE_FULL_COMPOSITE" and (len(ids) < 2 or len(set(ids)) != len(ids)):
                raise FailClosedError(ERR_INVALID_INPUT, "CONVERGE_FULL_COMPOSITE 须点名至少两篇不同的核心 L3")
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
    """四道 Pre-flight 数据库干跑硬门禁（提交公报与带补丁批复前均执行，任一违例立刻 Fail-Closed）：
    1. 总铲子守恒：推演执行所有调槽/归档/开树/合体后，活跃树 sum(slot_quota) <= M；
    2. 保护期与防误杀：禁止归档 protection_waves_left > 0 或开会后新出核心 L3 的树，禁止复用 ARCHIVED 死树名；
    3. 真跨树合体与正交签名：SPAWN_SYNTHESIS 双亲必须属于不同学派树；
    4. 收敛排他与实证门槛：CONVERGE_FULL_COMPOSITE 须至少 2 篇当前口径有效核心 L3（rigor>=7）；CONVERGE_SATURATED 须无 OPEN 承重缺口。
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
    violations: list[str] = []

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
                  AND COALESCE(publish_tier, '') != 'MARGINAL_NOTE'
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
            archived_in_plan.add(fid)
            sim_slots.pop(fid, None)

        elif kind == "SET_TREE_SLOTS":
            fid = str(action.get("family_id") or "").strip()
            fam = families.get(fid)
            if fam is None or str(fam.get("family_status")) != "ACTIVE":
                violations.append(f"actions[{idx}] SET_TREE_SLOTS：活跃学派树 {fid!r} 不存在")
                continue
            sim_slots[fid] = int(action["slot_quota"])

        elif kind == "PRUNE_BRANCH_TIP":
            nid = str(action.get("node_id") or action.get("target_node_id") or "").strip()
            row = conn.execute(
                "SELECT node_id FROM lineage_nodes WHERE node_id = ? AND question_id = ?",
                (nid, qid),
            ).fetchone()
            if row is None:
                violations.append(f"actions[{idx}] PRUNE_BRANCH_TIP：子题 {qid} 无节点 {nid!r}")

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
                if fid in created_fids:
                    violations.append(f"actions[{idx}] OPEN_NEW_TREE：同一公报中 family_id={fid!r} 重复")
                created_fids.add(fid)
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
                created_fids.add(tfid)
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
                    SELECT entry_id FROM internal_research_ledger
                    WHERE question_id = ?
                      AND entry_id IN (SELECT value FROM json_each(?))
                      AND ledger_type = 'L3_VERIFIED' AND is_active = 1
                      AND verified_spec_revision >= ?
                      AND rigor_score >= 7
                      AND COALESCE(publish_tier, '') != 'MARGINAL_NOTE'
                      AND COALESCE(entry_tier, 'CORE') = 'CORE'
                    """,
                    (qid, json.dumps(entry_ids), active_rev),
                ).fetchall()
                if len(rows) != len(entry_ids):
                    violations.append(
                        f"actions[{idx}] 组合完备拦截：composite_entry_ids 须全部为当前口径 v{active_rev}、有效且 rigor>=7 的主干 CORE L3"
                    )

        elif kind == "PAUSE_FOR_HUMAN":
            if eff_autonomy == "AUTOPILOT":
                violations.append(
                    f"actions[{idx}] AUTOPILOT 硬契约拦截：全自动无人值守模式下物理禁止 PAUSE_FOR_HUMAN 挂起全院！"
                    "请在当前保守默认口径下给出确定性调度动作，并将需人类事后审阅的口径疑问写入 human_review_notes_md。"
                )

    for fid in archived_in_plan:
        if any(_action_kind(a) == "SET_TREE_SLOTS" and str(a.get("family_id") or "").strip() == fid and int(a.get("slot_quota", 0)) > 0 for a in actions):
            violations.append(f"冲突动作：不能在同一公报中对学派树 {fid!r} 既 ARCHIVE_FAMILY 又分配正 slot_quota")
        sim_slots.pop(fid, None)

    total_after = sum(max(0, int(v)) for v in sim_slots.values())
    if total_after > max_slots:
        violations.append(
            f"总铲子守恒拦截：拟调整后子题 {qid} 活跃树总槽位 sum(slot_quota)={total_after} 超过子题上限 M={max_slots}（请先通过 SET_TREE_SLOTS 缩编或 ARCHIVE_FAMILY 腾槽）"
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


def enqueue_salvage_review(conn: sqlite3.Connection, node: sqlite3.Row, now: str) -> str | None:
    """将具备实证记录的停产/剪枝末端推入非阻塞抢救性盲审（不重复入队）。"""
    if not str(node["column_a_facts_md"] or "").strip():
        return None
    if conn.execute(
        "SELECT 1 FROM review_queue WHERE source_node_id = ? AND review_status NOT IN ('CLOSED_REFUTED', 'CLOSED_REVISE', 'CLOSED_DUPLICATE')",
        (node["node_id"],),
    ).fetchone() is not None:
        return None
    if conn.execute(
        "SELECT 1 FROM internal_research_ledger WHERE author_node_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1",
        (node["node_id"],),
    ).fetchone() is not None:
        return None
    review_id = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
    title = str(node["mechanism_summary"] or f"抢救性引理 {node['node_id']}")[:160]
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
            review_id,
            node["question_id"],
            node["node_id"],
            node["companion_session_id"],
            title,
            int(node["spec_revision"] or 0),
            node["column_a_facts_md"],
            node["bound_obs_ids_json"] or "[]",
            node["candidate_rel_path"],
            node["retained_snapshot_abs_path"],
            f"mlk_salvage_{node['node_id']}",
            now,
            now,
        ),
    )
    return review_id


def _drain_live_nodes(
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
    # 若缩编后配额小于在途铲子数，按创建时间倒序温和 DRAIN 多余铲子，绝不强杀
    live_nodes = conn.execute(
        """
        SELECT * FROM lineage_nodes
        WHERE question_id = ? AND family_id = ?
          AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
          AND control_state NOT IN ('HIBERNATED', 'DRAIN_AFTER_TURN')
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
    conn.execute(
        "UPDATE lineage_nodes SET is_pruned = 1, updated_at = ? WHERE node_id = ?",
        (now, nid),
    )
    # 废弃挂在该枝末端上的未认领前沿
    cur_ab = conn.execute(
        """
        UPDATE tree_frontier_leads
        SET status = 'ABANDONED', updated_at = ?
        WHERE question_id = ? AND status = 'OPEN' AND (anchor_node_id = ? OR source_node_id = ?)
        """,
        (now, qid, nid, nid),
    )
    # 取消指定缺口
    cancelled_gaps: list[str] = []
    for gid in action.get("cancel_gap_ids") or []:
        g_clean = str(gid).strip()
        if not g_clean:
            continue
        cur_g = conn.execute(
            "UPDATE open_lemma_gaps SET status = 'CANCELLED', updated_at = ? WHERE gap_id = ? AND question_id = ? AND status = 'OPEN'",
            (now, g_clean, qid),
        )
        if cur_g.rowcount > 0:
            cancelled_gaps.append(g_clean)
    # 若该节点自身或其直系子代恰有在途慢铲子，温和 DRAIN 并标剪除
    live_children = conn.execute(
        """
        SELECT * FROM lineage_nodes
        WHERE question_id = ?
          AND (node_id = ? OR parent_node_id = ?)
          AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
          AND control_state NOT IN ('HIBERNATED', 'DRAIN_AFTER_TURN')
        """,
        (qid, nid, nid),
    ).fetchall()
    drained_ids = _drain_live_nodes(
        conn, live_children, reason="PRUNED_BY_WAVE_CONFERENCE", now=now, mark_pruned=True
    )
    conn.execute(
        """
        INSERT INTO node_interventions(
            intervention_id, question_id, branch_id, node_id, actor_role, action,
            message_md, status, created_at, consumed_at
        ) VALUES (?, ?, ?, ?, 'conference_chair', 'TIP_PRUNED', ?, 'CONSUMED', ?, ?)
        """,
        (f"int_{uuid.uuid4().hex[:10]}", qid, target["branch_id"], nid, reason[:2000], now, now),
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
    fam = conn.execute(
        "SELECT * FROM method_families WHERE question_id = ? AND family_id = ?",
        (qid, fid),
    ).fetchone()
    if fam is None or str(fam["family_status"]) == "ARCHIVED":
        raise FailClosedError(ERR_LOCKED, f"学派树 {fid!r} 不存在或已归档")
    if int(fam["protection_waves_left"] or 0) > 0:
        raise FailClosedError(ERR_LOCKED, f"学派树 {fid!r} 仍在保护期")
    if conn.execute(
        """
        SELECT 1 FROM internal_research_ledger
        WHERE question_id = ? AND author_family_id = ? AND ledger_type = 'L3_VERIFIED'
          AND is_active = 1 AND COALESCE(publish_tier, '') != 'MARGINAL_NOTE'
          AND COALESCE(entry_tier, 'CORE') = 'CORE' AND created_at >= ?
        """,
        (qid, fid, str(conf["created_at"])),
    ).fetchone() is not None:
        raise FailClosedError(ERR_LOCKED, f"学派树 {fid!r} 开会后已出新主干 CORE L3，跳过永久归档")

    conn.execute(
        "UPDATE method_families SET family_status = 'ARCHIVED', slot_quota = 0 WHERE question_id = ? AND family_id = ?",
        (qid, fid),
    )
    cur_ab = conn.execute(
        """
        UPDATE tree_frontier_leads SET status = 'ABANDONED', updated_at = ?
        WHERE question_id = ? AND family_id = ? AND status = 'OPEN'
        """,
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
            # 自动挑选该树未剪枝末端中有实证记录且未入 L3 的最近最多 2 个代表节点
            target_rows = conn.execute(
                """
                SELECT n.*
                FROM lineage_nodes n
                WHERE n.question_id = ? AND n.family_id = ?
                  AND COALESCE(n.is_pruned, 0) = 0
                  AND COALESCE(n.column_a_facts_md, '') != ''
                  AND NOT EXISTS (
                      SELECT 1 FROM lineage_nodes c
                      WHERE c.parent_node_id = n.node_id AND COALESCE(c.is_pruned, 0) = 0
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
    fid = str(action.get("family_id") or f"fam_{qid.lower()}_{uuid.uuid4().hex[:6]}").strip()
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
        ) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, 1, ?, '[]', '[]', ?)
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
        "protection_waves_left": 1,
        "seed_lead_id": lead["lead_id"],
        "requires": clean_reqs,
    }


def _exec_spawn_synthesis(conn: sqlite3.Connection, conf: sqlite3.Row, action: dict[str, Any], now: str) -> dict[str, Any]:
    qid = str(conf["question_id"])
    primary = _node(conn, qid, str(action["primary_node_id"]).strip())
    secondary = _node(conn, qid, str(action["secondary_node_id"]).strip())
    if str(primary["family_id"] or "") == str(secondary["family_id"] or ""):
        raise FailClosedError(ERR_LOCKED, "SPAWN_SYNTHESIS 双供体必须来自不同学派树")

    fid = str(action.get("target_family_id") or f"fam_{qid.lower()}_syn_{uuid.uuid4().hex[:6]}").strip()
    slot_quota = int(action.get("slot_quota", 1))
    goal = str(action["synthesis_goal_md"]).strip()
    sig = str(action.get("mechanism_signature") or f"跨树合体({primary['family_id']}+{secondary['family_id']}): {goal}").strip()[:200]
    contrast = str(
        action.get("orthogonal_contrast") or f"跨树嫁接主供体 {primary['node_id']} 与副供体 {secondary['node_id']}"
    ).strip()
    clean_reqs = _validate_wave_requires(action.get("requires"))

    existing = conn.execute(
        "SELECT family_status FROM method_families WHERE question_id = ? AND family_id = ?",
        (qid, fid),
    ).fetchone()
    if existing is not None:
        raise FailClosedError(ERR_LOCKED, f"目标合体学派树 {fid!r} 已存在")

    conn.execute(
        """
        INSERT INTO method_families(
            family_id, question_id, mechanism_signature, declared_mechanism_signature_md, orthogonal_contrast,
            family_status, slot_quota, protection_waves_left, latest_tree_mandate_md,
            donor_node_ids_json, donor_family_ids_json, created_at
        ) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, 1, ?, ?, ?, ?)
        """,
        (
            fid,
            qid,
            sig,
            sig,
            contrast,
            slot_quota,
            goal[:4000],
            json.dumps([str(primary["node_id"]), str(secondary["node_id"])], ensure_ascii=False),
            json.dumps([str(primary["family_id"]), str(secondary["family_id"])], ensure_ascii=False),
            now,
        ),
    )
    goal_with_reqs = goal + (f"\n\n[前置条件] {', '.join(clean_reqs)}" if clean_reqs else "")
    lead = add_frontier_lead(
        conn,
        question_id=qid,
        family_id=fid,
        goal_md=goal_with_reqs,
        lead_kind="EXTEND",
        created_by_source="conference_communique",
        anchor_node_id=None,
        secondary_node_ids=[],
        requires=clean_reqs,
        priority=220,
    )
    return {
        "family_id": fid,
        "primary_node_id": str(primary["node_id"]),
        "secondary_node_id": str(secondary["node_id"]),
        "slot_quota": slot_quota,
        "protection_waves_left": 1,
        "seed_lead_id": lead["lead_id"],
        "requires": clean_reqs,
    }


def _exec_converge(conn: sqlite3.Connection, conf: sqlite3.Row, action: dict[str, Any], now: str) -> dict[str, Any]:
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
            SELECT entry_id, bound_obs_ids_json FROM internal_research_ledger
            WHERE question_id = ?
              AND entry_id IN (SELECT value FROM json_each(?))
              AND ledger_type = 'L3_VERIFIED' AND is_active = 1
              AND verified_spec_revision >= ? AND rigor_score >= 7
              AND COALESCE(publish_tier, '') != 'MARGINAL_NOTE'
            """,
            (qid, ids_json, active_rev),
        ).fetchall()
        if len(rows) != len(entry_ids):
            raise FailClosedError(ERR_LOCKED, "组合子篇须为当前口径、有效且 rigor_score >= 7 的核心 L3")
        obs_ids = sorted({obs for row in rows for obs in json.loads(row["bound_obs_ids_json"] or "[]")})
        review_id = next_prefixed_id(conn, "review_queue", "review_id", "rev_")
        mlk = f"mlk_comp_{qid.lower()}_{uuid.uuid4().hex[:8]}"
        conn.execute(
            """
            INSERT INTO review_queue(
                review_id, question_id, source_node_id, source_type, proposer_session_id,
                manuscript_title, spec_revision, column_a_snapshot_md, composite_entry_ids_json,
                declared_citations_json, bound_obs_ids_json, manuscript_lineage_key,
                non_blocking, created_at, updated_at
            ) VALUES (?, ?, '', 'COMPOSITE_FULL_GOAL', ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                review_id,
                qid,
                conf["chair_session_id"],
                f"{qid} 组合完备核验",
                active_rev,
                summary,
                ids_json,
                ids_json,
                json.dumps(obs_ids, ensure_ascii=False),
                mlk,
                now,
                now,
            ),
        )
        data = {"review_id": review_id, "composite_entry_ids": entry_ids, "manuscript_lineage_key": mlk}
    conn.execute("UPDATE wave_conferences SET convergence_mode = ? WHERE conference_id = ?", (mode, conf["conference_id"]))
    return {"convergence_mode": mode, **data}


def execute_wave_phases(
    conn: sqlite3.Connection,
    conf: sqlite3.Row,
    actions: list[dict[str, Any]],
    prepared: dict[int, PreparedBranch] | None = None,
    now: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[str]]:
    """按三阶段顺序原子执行 8 类标准动作；返回 (executed, skipped, newly_created_family_ids)。"""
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
                result = _exec_spawn_synthesis(conn, conf, action, ts)
                newly_created_fids.add(str(result["family_id"]))
            elif kind == "DISCRIMINATOR":
                desc = str(action.get("description") or action.get("probe_requirement_md") or "").strip()
                tgt_nodes = [str(x).strip() for x in (action.get("target_node_ids") or []) if str(x).strip()]
                ticket = submit_works_ticket(
                    conn,
                    question_id=str(conf["question_id"]),
                    ticket_type="DISCRIMINATOR",
                    instrument_id=action.get("instrument_id"),
                    description=desc,
                    source=f"wave_conference:{conf['conference_id']}",
                    target_node_ids=tgt_nodes,
                )
                result = {"ticket_id": ticket["ticket_id"], "description": desc, "target_node_ids": tgt_nodes}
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
