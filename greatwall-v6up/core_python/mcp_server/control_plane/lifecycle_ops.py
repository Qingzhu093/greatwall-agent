"""控制面子域 3：Parse 0 立项、初始仪器核查、上下文压力同步、节点中止、人工叫停与工单提交。"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from ..db_schema import (
    ALLOWED_AUTONOMY_MODES,
    ALLOWED_WORKS_TICKET_TYPES,
    ERR_INVALID_INPUT,
    ERR_NOT_FOUND,
    FailClosedError,
    rw_immediate_tx,
    utc_now_iso,
)
from ..mcp_core_helpers import (
    compute_clock_signal,
    load_runtime_config,
    resolve_effective_context_window,
)
from .subproblem_locks import ensure_subproblem_rows

_ALLOWED_WORKS_TICKET_TYPES = set(ALLOWED_WORKS_TICKET_TYPES)
_NON_SCIENTIFIC_TICKET_RE = re.compile(
    r"(论文排版|排版字数|字数检查|字数统计|格式检查|manifest.*打包|打包脚本|打包检查|排版检查)",
    re.IGNORECASE,
)


def _canonical_instrument_key(iid: str) -> str:
    """将仪器 ID 归一化（去空白、小写、剥离常见 `inst_` 前缀），避免 Parse 0 声明 `foo` 而工造司注册 `inst_foo` 导致假缺失。"""
    s = str(iid or "").strip().lower()
    if s.startswith("inst_"):
        s = s[5:]
    return s


def compute_missing_initial_instruments(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """对比 Parse 0 `initial_instruments_json` 与 `instruments` 活跃表，返回尚未注册激活的初始仪器清单。"""
    p0 = conn.execute("SELECT initial_instruments_json FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    if p0 is None:
        return []
    try:
        items = json.loads(p0["initial_instruments_json"] or "[]")
    except Exception:
        items = []
    if not isinstance(items, list) or not items:
        return []
    active_rows = conn.execute(
        "SELECT instrument_id, question_id, instrument_role FROM instruments WHERE is_active = 1"
    ).fetchall()
    active_ids = {str(r["instrument_id"]) for r in active_rows}
    active_canonical = {_canonical_instrument_key(str(r["instrument_id"])) for r in active_rows}

    def _is_registered(target_id: str) -> bool:
        if not target_id:
            return False
        if target_id in active_ids:
            return True
        canon = _canonical_instrument_key(target_id)
        return bool(canon and canon in active_canonical)

    missing: list[dict[str, Any]] = []
    for raw in items:
        if isinstance(raw, str):
            iid = raw.strip()
            if iid and not _is_registered(iid):
                missing.append({"instrument_id": iid})
        elif isinstance(raw, dict):
            iid = str(raw.get("instrument_id") or raw.get("id") or "").strip()
            if iid:
                if not _is_registered(iid):
                    missing.append(raw)
            else:
                # 未指定 ID 时，要求该子题至少存在 1 台活跃仪器（兼容 instrument_role 与 instrument_type 两种键名）
                qid = str(raw.get("question_id") or "Q1").strip()
                role = str(raw.get("instrument_role") or raw.get("instrument_type") or "").strip().upper()
                matched = any(
                    str(r["question_id"]) in (qid, "ALL") and (not role or str(r["instrument_role"]) == role)
                    for r in active_rows
                )
                if not matched:
                    missing.append(raw)
    return missing


def mark_stage1_works_checked(conn: sqlite3.Connection) -> dict[str, Any]:
    """核验 Stage 1 初始仪器客观就绪状态（全部已激活或初始清单为空）后，原子落标 `stage1_works_checked = 1`。"""
    p0 = conn.execute("SELECT contract_id, stage1_works_checked FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    if p0 is None:
        raise FailClosedError(ERR_NOT_FOUND, "尚未初始化 Parse 0 契约，无法标记 Stage 1 工造司核查完成")
    missing = compute_missing_initial_instruments(conn)
    if missing:
        return {
            "stage1_works_checked": False,
            "missing_initial_instruments": missing,
        }
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conn.execute(
            "UPDATE parse0_contract SET stage1_works_checked = 1, updated_at = ? WHERE contract_id = 'active'",
            (now,),
        )
    return {
        "stage1_works_checked": True,
        "missing_initial_instruments": [],
    }


def _parse_iso_utc(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        clean = ts.replace("Z", "+00:00")
        return datetime.fromisoformat(clean)
    except Exception:
        return None


def init_parse0_contract(
    conn: sqlite3.Connection,
    *,
    goal_and_completion_md: str = "",
    subquestions: list[Any] | None = None,
    question_order: list[str] | None = None,
    question_goals_by_id: dict[str, str] | None = None,
    initial_instruments: list[dict[str, Any]] | None = None,
    seed_families: list[dict[str, Any]] | None = None,
    total_budget: dict[str, Any] | None = None,
    min_commitment_window_sec: int = 0,
    delivery_spec_md: str = "",
    shared_inputs_rel_paths: list[str] | None = None,
    stage: str | None = None,
    epoch_id: int = 1,
    human_signed_at: str | None = None,
    autonomy_mode: str = "AUTOPILOT",
    max_concurrent_workers: int | None = None,
    max_revise_per_family: int | None = None,
    human_reserve_slots: int | None = None,
    max_active_branches_per_question: int | None = None,
    max_active_branches_by_question: dict[str, int] | None = None,
    model_routing_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """写入或更新 active Parse 0 六项启动契约表单（同事务自动初始化 subproblem_runtime_state）。"""
    clean_goal = str(goal_and_completion_md or "").strip()
    if not clean_goal:
        raise FailClosedError(ERR_INVALID_INPUT, "Parse 0 第 1 项 goal_and_completion_md 不可为空")
    qs: list[str] = []
    extracted_goals: dict[str, str] = {}
    if isinstance(question_goals_by_id, dict):
        for k, v in question_goals_by_id.items():
            if str(k).strip() and str(v or "").strip():
                extracted_goals[str(k).strip()] = str(v).strip()
    for q in (subquestions or ["Q1"]):
        val = (q.get("question_id") or q.get("id") or "") if isinstance(q, dict) else q
        s = str(val).strip()
        if s and s not in qs:
            qs.append(s)
        if isinstance(q, dict) and s:
            q_goal = str(q.get("question_goal_md") or q.get("goal_md") or q.get("description") or "").strip()
            if q_goal and s not in extracted_goals:
                extracted_goals[s] = q_goal
    if not qs:
        raise FailClosedError(ERR_INVALID_INPUT, "Parse 0 第 2 项 subquestions 至少须包含 1 个非空子题标识")
    order_list = [str(q).strip() for q in (question_order or []) if str(q).strip()]
    clean_shared_inputs = [str(p).strip().replace("\\", "/") for p in (shared_inputs_rel_paths or []) if str(p).strip()]
    eff_autonomy = str(autonomy_mode or "AUTOPILOT").strip().upper()
    if eff_autonomy not in ALLOWED_AUTONOMY_MODES:
        eff_autonomy = "AUTOPILOT"
    cfg_rt = load_runtime_config()
    hard_cap = max(1, int(cfg_rt.get("max_concurrent_workers_hard_cap", 10) or 10))
    # v0.4.3-alpha.6 支柱 4：全显式三桶算力纯数学守恒 Fail-Closed 校验（绝不暗扣机动席、绝不静默砍槽、绝不隐式抬槽！）
    if max_revise_per_family is not None:
        if isinstance(max_revise_per_family, bool) or not isinstance(max_revise_per_family, int) or not (0 <= max_revise_per_family <= 5):
            raise FailClosedError(ERR_INVALID_INPUT, f"max_revise_per_family 须为 0..5 的整数（实收 {max_revise_per_family!r}）")
        eff_max_revise = max_revise_per_family
    else:
        eff_max_revise = max(0, min(5, int(cfg_rt.get("max_revise_per_family", 1))))

    if human_reserve_slots is not None:
        if isinstance(human_reserve_slots, bool) or not isinstance(human_reserve_slots, int) or not (0 <= human_reserve_slots <= 5):
            raise FailClosedError(ERR_INVALID_INPUT, f"human_reserve_slots 须为 0..5 的整数（实收 {human_reserve_slots!r}）")
        eff_human_reserve = human_reserve_slots
    else:
        eff_human_reserve = max(0, min(5, int(cfg_rt.get("human_priority_reserved_slots", 1))))

    if max_concurrent_workers is not None:
        if isinstance(max_concurrent_workers, bool) or not isinstance(max_concurrent_workers, int) or not (1 <= max_concurrent_workers <= hard_cap):
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"三桶算力守恒拦截：max_concurrent_workers 须满足 1 <= max_concurrent_workers <= hard_cap({hard_cap})（实收 {max_concurrent_workers!r}）",
            )
        eff_max_workers = max_concurrent_workers
    else:
        eff_max_workers = max(1, min(hard_cap, int(cfg_rt.get("max_concurrent_workers", 6))))

    # 统计每道子题的种子学派 slot_quota 之和，校验纯数学守恒不等式：0 <= sum(slot_quota) <= max_active_branches[q] <= max_concurrent_workers <= hard_cap
    seed_sum_by_q: dict[str, int] = {q: 0 for q in qs}
    default_q = qs[0]
    raw_seed_items: list[Any] = []
    if isinstance(seed_families, list):
        raw_seed_items = seed_families
    elif isinstance(seed_families, dict):
        for sq, items in seed_families.items():
            if isinstance(items, list):
                for it in items:
                    raw_seed_items.append({"question_id": sq, **(it if isinstance(it, dict) else {"mechanism_signature": str(it)})})
    for sf in raw_seed_items:
        if isinstance(sf, dict):
            sq_qid = str(sf.get("question_id") or default_q).strip() or default_q
            raw_sq = sf.get("slot_quota")
            if raw_sq is None:
                sq_val = 1
            else:
                if isinstance(raw_sq, bool) or not isinstance(raw_sq, int) or raw_sq < 0:
                    raise FailClosedError(ERR_INVALID_INPUT, f"seed_families[{sq_qid}] 含非法 slot_quota={raw_sq!r}（须为非负整数）")
                sq_val = raw_sq
            seed_sum_by_q[sq_qid] = seed_sum_by_q.get(sq_qid, 0) + sq_val
        elif isinstance(sf, str) and sf.strip():
            seed_sum_by_q[default_q] = seed_sum_by_q.get(default_q, 0) + 1

    by_q_map = max_active_branches_by_question if isinstance(max_active_branches_by_question, dict) else {}
    resolved_m_by_q: dict[str, int] = {}
    for qid in qs:
        explicit_m = by_q_map.get(qid)
        if explicit_m is None:
            explicit_m = max_active_branches_per_question
        seed_sum = seed_sum_by_q.get(qid, 0)
        if explicit_m is not None:
            if isinstance(explicit_m, bool) or not isinstance(explicit_m, int) or explicit_m < 1:
                raise FailClosedError(ERR_INVALID_INPUT, f"子题 {qid} 的 max_active_branches 须为 >= 1 的整数（实收 {explicit_m!r}）")
            if explicit_m > eff_max_workers:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"三桶算力守恒拦截：子题 {qid} 的 max_active_branches({explicit_m}) 超过全局并发上限 max_concurrent_workers({eff_max_workers})！",
                )
            if seed_sum > explicit_m:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"三桶算力守恒拦截：子题 {qid} 种子学派 slot_quota 之和 ({seed_sum}) 超过单题上限 max_active_branches({explicit_m})，请显式调整配额而非依赖隐式改槽！",
                )
            resolved_m_by_q[qid] = explicit_m
        else:
            default_m = min(eff_max_workers, max(3, seed_sum))
            if seed_sum > eff_max_workers:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"三桶算力守恒拦截：子题 {qid} 种子学派 slot_quota 之和 ({seed_sum}) 超过全局并发上限 max_concurrent_workers({eff_max_workers})！",
                )
            resolved_m_by_q[qid] = default_m

    from .model_routing import validate_model_routing_policy

    clean_model_routing = validate_model_routing_policy(model_routing_policy) if model_routing_policy is not None else None
    model_routing_update_sql = "model_routing_json = excluded.model_routing_json," if clean_model_routing is not None else ""
    model_routing_json_val = json.dumps(clean_model_routing or {}, ensure_ascii=False)

    now = utc_now_iso()
    signed_ts = str(human_signed_at or now)
    explicit_stage = stage if stage in ("STAGE1_PARSE0", "STAGE2_EVOLVE", "STAGE3_CONSOLIDATE", "CLOSED_VERIFIED") else None
    insert_stage = explicit_stage or "STAGE1_PARSE0"
    stage_update_sql = "stage = excluded.stage," if explicit_stage is not None else ""

    with rw_immediate_tx(conn):
        conn.execute(
            f"""
            INSERT INTO parse0_contract(
                contract_id, goal_and_completion_md, subquestions_json, question_order_json,
                initial_instruments_json, seed_families_json, total_budget_json,
                min_commitment_window_sec, max_concurrent_workers, delivery_spec_md, shared_inputs_json, autonomy_mode,
                max_revise_per_family, human_reserve_slots, model_routing_json,
                human_signed_at, stage, consecutive_non_l1_handoffs, epoch_id, created_at, updated_at
            ) VALUES ('active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
            ON CONFLICT(contract_id) DO UPDATE SET
                goal_and_completion_md = excluded.goal_and_completion_md,
                subquestions_json = excluded.subquestions_json,
                question_order_json = excluded.question_order_json,
                initial_instruments_json = excluded.initial_instruments_json,
                seed_families_json = excluded.seed_families_json,
                total_budget_json = excluded.total_budget_json,
                min_commitment_window_sec = excluded.min_commitment_window_sec,
                max_concurrent_workers = excluded.max_concurrent_workers,
                delivery_spec_md = excluded.delivery_spec_md,
                shared_inputs_json = excluded.shared_inputs_json,
                autonomy_mode = excluded.autonomy_mode,
                max_revise_per_family = excluded.max_revise_per_family,
                human_reserve_slots = excluded.human_reserve_slots,
                {model_routing_update_sql}
                human_signed_at = excluded.human_signed_at,
                {stage_update_sql}
                epoch_id = excluded.epoch_id,
                updated_at = excluded.updated_at
            """,
            (
                str(goal_and_completion_md or ""),
                json.dumps(qs, ensure_ascii=False),
                json.dumps(order_list, ensure_ascii=False),
                json.dumps(initial_instruments or [], ensure_ascii=False),
                json.dumps(seed_families or [], ensure_ascii=False),
                json.dumps(total_budget or {}, ensure_ascii=False),
                max(0, int(min_commitment_window_sec or 0)),
                eff_max_workers,
                str(delivery_spec_md or ""),
                json.dumps(clean_shared_inputs, ensure_ascii=False),
                eff_autonomy,
                eff_max_revise,
                eff_human_reserve,
                model_routing_json_val,
                signed_ts,
                insert_stage,
                int(epoch_id or 1),
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO project_closure_state(id, status, verifier_final_audit_passed, updated_at)
            VALUES (1, 'OPEN', 0, ?)
            """,
            (now,),
        )
        cur_row = conn.execute("SELECT stage, latest_spec_revision FROM parse0_contract WHERE contract_id = 'active'").fetchone()
        eff_stage = str(cur_row["stage"]) if cur_row else insert_stage
        cur_rev = int(cur_row["latest_spec_revision"] or 0) if cur_row else 0
        ensure_subproblem_rows(
            conn,
            qs,
            min_commitment_sec=max(0, int(min_commitment_window_sec or 0)),
            total_budget=total_budget,
            active_spec_revision=cur_rev,
            started_at=signed_ts,
        )
        for qid, target_m in resolved_m_by_q.items():
            conn.execute(
                "UPDATE subproblem_runtime_state SET max_active_branches = ?, updated_at = ? WHERE question_id = ?",
                (target_m, now, qid),
            )
        for qid, q_goal_md in extracted_goals.items():
            if qid in qs and q_goal_md:
                conn.execute(
                    "UPDATE subproblem_runtime_state SET question_goal_md = ?, updated_at = ? WHERE question_id = ?",
                    (q_goal_md[:4000], now, qid),
                )

    return {
        "contract_id": "active",
        "subquestions": qs,
        "question_order": order_list,
        "shared_inputs_rel_paths": clean_shared_inputs,
        "min_commitment_window_sec": max(0, int(min_commitment_window_sec or 0)),
        "max_concurrent_workers": eff_max_workers,
        "max_active_branches_by_question": resolved_m_by_q,
        "max_revise_per_family": eff_max_revise,
        "human_reserve_slots": eff_human_reserve,
        "autonomy_mode": eff_autonomy,
        "stage": eff_stage,
        "human_signed_at": signed_ts,
        "epoch_id": int(epoch_id or 1),
    }


def record_human_stop(conn: sqlite3.Connection, *, note: str = "HUMAN_UI_OR_CLI_STOP") -> dict[str, Any]:
    """控制面唯一合法入口：由人类通过 UI/CLI 触发，写入不可伪造的 `human_stop_requested_at`。"""
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conn.execute(
            """
            INSERT INTO project_closure_state(id, status, verifier_final_audit_passed, human_stop_requested_at, updated_at)
            VALUES (1, 'OPEN', 0, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                human_stop_requested_at = COALESCE(project_closure_state.human_stop_requested_at, excluded.human_stop_requested_at),
                updated_at = excluded.updated_at
            """,
            (now, now),
        )
        aid = f"ca_{uuid.uuid4().hex[:10]}"
        conn.execute(
            """
            INSERT INTO compliance_alerts(alert_id, stage, status, blocking_questions_json, notes, created_at)
            VALUES (?, 'CLOSURE_GATE', 'ALERT', '[]', ?, ?)
            """,
            (aid, f"控制面记录人类紧急叫停: {note}", now),
        )
    row = conn.execute("SELECT human_stop_requested_at, status FROM project_closure_state WHERE id = 1").fetchone()
    return {
        "human_stop_requested_at": str(row["human_stop_requested_at"]),
        "closure_status": str(row["status"]),
    }


def record_pending_handoff(
    conn: sqlite3.Connection,
    *,
    node_id: str,
    mode: str,
    explorer_summary_md: str = "",
    reason: str = "",
) -> dict[str, Any]:
    """持久化探索者亲笔研究小结（explorer_summary_md）与待伴随交接/抢救标记，确保宿主重启后从 SQLite 无损接续。"""
    mode_u = str(mode or "HANDOFF_SEAL").strip().upper()
    if mode_u not in ("HANDOFF_SEAL", "CRASH_RECOVERY"):
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 pending_handoff_mode={mode!r}")
    node = conn.execute("SELECT node_id FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在")
    now = utc_now_iso()
    summary_text = str(explorer_summary_md or "")
    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE lineage_nodes
            SET explorer_summary_md = CASE WHEN ? != '' THEN ? ELSE explorer_summary_md END,
                pending_handoff_mode = ?,
                pending_handoff_reason = ?,
                updated_at = ?
            WHERE node_id = ?
            """,
            (summary_text, summary_text, mode_u, str(reason or "")[:500], now, node_id),
        )
    return {
        "node_id": node_id,
        "pending_handoff_mode": mode_u,
        "explorer_summary_chars": len(summary_text),
    }


def sync_session_pressure(
    conn: sqlite3.Connection,
    *,
    node_id: str,
    pressure_tokens: int,
    effective_context_window: int | None = None,
    context_window_tokens: int | None = None,
) -> dict[str, Any]:
    """将宿主 DSH TokenMeter 采样的真实压力水位与模型有效窗口 W = min(360k, model_window) 同步至 SQLite，并返回实时 node_status 与 control_state。"""
    row = conn.execute(
        """
        SELECT node_id, question_id, node_status, control_state, control_generation, pressure_tokens,
               personal_turn_active, human_modified, artifact_dirty_since_last_obs,
               first_reflection_unlocked, effective_context_window, pending_handoff_reason, holiday_completed
        FROM lineage_nodes
        WHERE node_id = ?
        """,
        (node_id,),
    ).fetchone()
    if row is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在，无法同步 pressure_tokens")
    pt = max(0, int(pressure_tokens))
    raw_explicit = effective_context_window if effective_context_window is not None else context_window_tokens
    explicit_win = int(raw_explicit) if (raw_explicit and int(raw_explicit) > 0) else None
    eff_win = resolve_effective_context_window(
        conn,
        node_window=row["effective_context_window"],
        explicit_window=explicit_win,
    )
    if row["pressure_tokens"] != pt or (explicit_win is not None and row["effective_context_window"] != eff_win):
        with rw_immediate_tx(conn):
            conn.execute(
                """UPDATE lineage_nodes SET pressure_tokens=?, effective_context_window=COALESCE(?,effective_context_window),
                   updated_at=? WHERE node_id=?""",
                (pt, eff_win if explicit_win is not None else None, utc_now_iso(), node_id),
            )
    qrow = conn.execute(
        "SELECT dispatch_state, desired_state FROM subproblem_runtime_state WHERE question_id = ?",
        (str(row["question_id"]),),
    ).fetchone()
    p0_stop = conn.execute(
        "SELECT human_stop_requested_at FROM project_closure_state WHERE id = 1"
    ).fetchone()
    sig = compute_clock_signal(pt, int(row["first_reflection_unlocked"] or 0), effective_context_window=eff_win)
    return {
        "node_id": node_id,
        "question_id": str(row["question_id"]),
        "node_status": str(row["node_status"]),
        "control_state": str(row["control_state"] or "AUTO_RUNNING"),
        "pending_handoff_reason": row["pending_handoff_reason"],
        "holiday_completed": bool(row["holiday_completed"]),
        "control_generation": int(row["control_generation"] or 1),
        "personal_turn_active": bool(int(row["personal_turn_active"] or 0)),
        "human_modified": bool(int(row["human_modified"] or 0)),
        "artifact_dirty_since_last_obs": bool(int(row["artifact_dirty_since_last_obs"] or 0)),
        "subproblem_dispatch_state": str(qrow["dispatch_state"]) if qrow else "DISPATCHING",
        "human_stop_active": bool(p0_stop and str(p0_stop["human_stop_requested_at"] or "").strip()),
        **sig,
    }


def abort_lineage_node(
    conn: sqlite3.Connection,
    *,
    node_id: str,
    reason: str = "ABORTED_BY_CONTROLLER",
) -> dict[str, Any]:
    """控制面精准中止指定探索节点：原子落库为 CLOSED 并清空待交接标记，释放槽位且杜绝重派。"""
    row = conn.execute(
        "SELECT node_id, question_id, branch_id, node_status, scratch_log_json FROM lineage_nodes WHERE node_id = ?",
        (node_id,),
    ).fetchone()
    if row is None:
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {node_id!r} 不存在，无法中止")
    prev_status = str(row["node_status"])
    now = utc_now_iso()
    clean_reason = str(reason or "ABORTED_BY_CONTROLLER").strip()[:400]
    try:
        scratch = json.loads(row["scratch_log_json"] or "[]")
        if not isinstance(scratch, list):
            scratch = []
    except Exception:
        scratch = []
    scratch.append({"at": now, "kind": "ABORT_NODE", "prev_status": prev_status, "reason": clean_reason})
    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE lineage_nodes
            SET node_status = 'CLOSED',
                pending_handoff_mode = NULL,
                pending_handoff_reason = ?,
                scratch_log_json = ?,
                updated_at = ?
            WHERE node_id = ?
            """,
            (f"ABORTED_BY_CONTROLLER: {clean_reason}", json.dumps(scratch, ensure_ascii=False), now, node_id),
        )
    return {
        "node_id": node_id,
        "question_id": str(row["question_id"]),
        "branch_id": str(row["branch_id"]),
        "prev_status": prev_status,
        "node_status": "CLOSED",
        "reason": clean_reason,
    }


def submit_works_ticket(
    conn: sqlite3.Connection,
    *,
    question_id: str = "ALL",
    ticket_type: str = "INSTRUMENT_ERROR",
    instrument_id: str | None = None,
    description: str = "",
    source: str = "main_controller",
    reporter_session_id: str = "",
    target_node_ids: list[str] | None = None,
) -> dict[str, Any]:
    """向科研仪器科（works_engineering_queue）签发正式 OPEN 工单，内置三道防洪阀：

    1. **同键 OPEN 幂等合并**：同 (question_id, ticket_type, instrument_id) 已有 OPEN 工单时直接合并附加报告，绝不重复刷单；
    2. **单会话限额**：非人类/非总控角色每会话最多新开 2 张工单，防止单个探索者刷爆队列；
    3. **全院 OPEN 队列软上限**：OPEN 总数 >= 8 时拦截非总控/非人类的低优工单（PAIN_POINT / DUPLICATE_TOOL）。
    """
    desc = str(description or "").strip()
    if len(desc) < 8:
        raise FailClosedError(ERR_INVALID_INPUT, "工单描述 description 至少需要 8 个有效字符，请写清复现现象、影响范围或期望能力")
    if _NON_SCIENTIFIC_TICKET_RE.search(desc):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            "工造司仅负责科学评测仪器、定理校验器与计算探针，不受理论文排版、字数检查或 MANIFEST 打包等行政文书脚本需求。",
        )
    qid = str(question_id or "ALL").strip() or "ALL"
    ttype = str(ticket_type or "INSTRUMENT_ERROR").strip().upper()
    if ttype not in _ALLOWED_WORKS_TICKET_TYPES:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"不支持的工单类型 {ttype!r}，允许值: {sorted(_ALLOWED_WORKS_TICKET_TYPES)}",
        )
    iid = str(instrument_id).strip() if instrument_id else None
    src = str(source or "main_controller").strip() or "main_controller"
    sid = str(reporter_session_id or "").strip()
    clean_targets = list(dict.fromkeys(str(n).strip() for n in (target_node_ids or []) if str(n).strip()))
    is_privileged = (
        src in ("main_controller", "human_ui", "gw_chief_human", "branch_handback", "chief_direct", "wave_conference_verdict")
        or src.startswith("wave_conference:")
    )
    if ttype == "DISCRIMINATOR":
        if src == "external_surveyor" or sid.startswith("gw_external_surveyor"):
            raise FailClosedError(
                ERR_INVALID_INPUT,
                "外藏文献采编官（external_surveyor）与院内分支物理隔离，禁止发起面向院内节点的 DISCRIMINATOR 工单；如需建议全院公共工具请改用 ticket_type='PAIN_POINT' 并将 target_node_ids 留空。",
            )
        if clean_targets:
            placeholders = ",".join("?" for _ in clean_targets)
            found = {
                str(r["node_id"])
                for r in conn.execute(
                    f"SELECT node_id FROM lineage_nodes WHERE node_id IN ({placeholders})",
                    tuple(clean_targets),
                ).fetchall()
            }
            missing = [n for n in clean_targets if n not in found]
            if missing:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"DISCRIMINATOR 工单的 target_node_ids 包含不存在的节点 ID: {missing}（请填写真实 node_id，切勿填入子题名如 'Q1'）",
                )
    now = utc_now_iso()

    with rw_immediate_tx(conn):
        # 防洪阀 1：同键 OPEN 幂等合并（DISCRIMINATOR 在未指定仪器时按精确描述+目标去重，避免多条独立判别实验被误压进同一工单）
        existing = None
        if ttype == "DISCRIMINATOR" and not iid:
            candidates = conn.execute(
                """
                SELECT ticket_id, payload_json, target_node_ids_json, created_at
                FROM works_engineering_queue
                WHERE status = 'OPEN'
                  AND question_id = ?
                  AND ticket_type = 'DISCRIMINATOR'
                  AND COALESCE(instrument_id, '') = ''
                ORDER BY created_at ASC
                """,
                (qid,),
            ).fetchall()
            target_set = set(clean_targets)
            for cand in candidates:
                try:
                    cp = json.loads(cand["payload_json"] or "{}")
                    ct = set(str(x) for x in (json.loads(cand["target_node_ids_json"] or "[]") or []) if str(x))
                except Exception:
                    continue
                if str(cp.get("description") or "").strip() == desc and ct == target_set:
                    existing = cand
                    break
        else:
            existing = conn.execute(
                """
                SELECT ticket_id, payload_json, target_node_ids_json, created_at
                FROM works_engineering_queue
                WHERE status = 'OPEN'
                  AND question_id = ?
                  AND ticket_type = ?
                  AND COALESCE(instrument_id, '') = COALESCE(?, '')
                ORDER BY created_at ASC LIMIT 1
                """,
                (qid, ttype, iid),
            ).fetchone()
        if existing is not None:
            try:
                old_payload = json.loads(existing["payload_json"] or "{}")
            except Exception:
                old_payload = {}
            try:
                old_targets = json.loads(existing["target_node_ids_json"] or "[]")
                if not isinstance(old_targets, list):
                    old_targets = []
            except Exception:
                old_targets = []
            merged_targets = list(dict.fromkeys([*(str(x) for x in old_targets if str(x)), *clean_targets]))
            extras = list(old_payload.get("additional_reports") or [])
            # 完整保留每一条补充报修正文（绝不截断），前端/展示层再按需折叠，确保工造司可按原描述完整复现
            if len(extras) < 20:
                extras.append({"source": src, "session_id": sid, "description": desc, "at": now})
            old_payload["additional_reports"] = extras
            old_payload["report_count"] = int(old_payload.get("report_count") or 1) + 1
            if merged_targets:
                old_payload["target_node_ids"] = merged_targets
            conn.execute(
                "UPDATE works_engineering_queue SET payload_json = ?, target_node_ids_json = ?, updated_at = ? WHERE ticket_id = ?",
                (json.dumps(old_payload, ensure_ascii=False), json.dumps(merged_targets, ensure_ascii=False), now, existing["ticket_id"]),
            )
            return {
                "ticket_id": str(existing["ticket_id"]),
                "question_id": qid,
                "ticket_type": ttype,
                "instrument_id": iid,
                "target_node_ids": merged_targets,
                "status": "OPEN",
                "source": src,
                "description": desc,
                "deduplicated": True,
                "report_count": old_payload["report_count"],
                "created_at": str(existing["created_at"]),
            }

        if not is_privileged:
            # 防洪阀 2：按在途未结案（status='OPEN'）做背压——每会话最多 2 张在途工单，结案即自动释放
            if sid:
                open_mine = [
                    str(r["ticket_id"])
                    for r in conn.execute(
                        """
                        SELECT ticket_id FROM works_engineering_queue
                        WHERE status = 'OPEN'
                          AND json_extract(payload_json, '$.reporter_session_id') = ?
                        ORDER BY created_at ASC
                        """,
                        (sid,),
                    ).fetchall()
                ]
                if len(open_mine) >= 2:
                    raise FailClosedError(
                        ERR_INVALID_INPUT,
                        f"你提交的工单（{', '.join(open_mine)}）正在由工造司处理中，请耐心等待结案后再提新单；当前请先在本地继续推进（补充同类问题可直接传相同 instrument_id 合并附加说明）。",
                    )
            # 防洪阀 3：全院 OPEN 队列 >= 8 时拦截非高优工单
            open_cnt = conn.execute(
                "SELECT COUNT(*) FROM works_engineering_queue WHERE status = 'OPEN'"
            ).fetchone()[0]
            if int(open_cnt or 0) >= 8 and ttype not in ("EXPLOIT", "INSTRUMENT_ERROR", "DISCRIMINATOR"):
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"工造司当前队列较忙（待处理 {open_cnt} 张），请耐心等待现有工单消化后再提低优 {ttype} 工单；紧急缺陷请标 INSTRUMENT_ERROR 或上报 gw_chief。",
                )

        tid = f"tkt_{uuid.uuid4().hex[:10]}"
        payload = {
            "source": src,
            "reporter_session_id": sid,
            "description": desc,
            "instrument_id": iid,
            "target_node_ids": clean_targets,
            "report_count": 1,
            "submitted_at": now,
        }
        conn.execute(
            """
            INSERT INTO works_engineering_queue(
                ticket_id, question_id, ticket_type, instrument_id,
                target_node_ids_json, payload_json, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)
            """,
            (
                tid,
                qid,
                ttype,
                iid,
                json.dumps(clean_targets, ensure_ascii=False),
                json.dumps(payload, ensure_ascii=False),
                now,
                now,
            ),
        )
    return {
        "ticket_id": tid,
        "question_id": qid,
        "ticket_type": ttype,
        "instrument_id": iid,
        "target_node_ids": clean_targets,
        "status": "OPEN",
        "source": src,
        "description": desc,
        "deduplicated": False,
        "report_count": 1,
        "created_at": now,
    }


def cancel_works_ticket(
    conn: sqlite3.Connection,
    *,
    ticket_id: str,
    reason: str = "",
    actor: str = "gw_chief_human",
) -> dict[str, Any]:
    """撤回/取消尚未结案的 OPEN 工单（置为 WONTFIX 并留痕），供总控或人类在误派时及时止损。"""
    tid = str(ticket_id or "").strip()
    if not tid:
        raise FailClosedError(ERR_INVALID_INPUT, "ticket_id 不能为空")
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        row = conn.execute(
            "SELECT ticket_id, status, payload_json FROM works_engineering_queue WHERE ticket_id = ?",
            (tid,),
        ).fetchone()
        if row is None:
            raise FailClosedError(ERR_NOT_FOUND, f"工单 {tid!r} 不存在")
        if str(row["status"]) != "OPEN":
            raise FailClosedError(ERR_INVALID_INPUT, f"工单 {tid!r} 当前状态为 {row['status']}，仅 OPEN 工单可撤回")
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except Exception:
            payload = {}
        payload["resolution"] = "WONTFIX"
        payload["cancelled_by"] = actor
        payload["cancel_reason"] = str(reason or "人类/总控主动撤单").strip()
        payload["cancelled_at"] = now
        conn.execute(
            "UPDATE works_engineering_queue SET status = 'RESOLVED', payload_json = ?, updated_at = ? WHERE ticket_id = ?",
            (json.dumps(payload, ensure_ascii=False), now, tid),
        )
    return {"ticket_id": tid, "status": "RESOLVED", "resolution": "WONTFIX", "cancel_reason": payload["cancel_reason"]}


def pass_stage1_parse0_gate(conn: sqlite3.Connection) -> dict[str, Any]:
    """v0.3.3 确定性 Stage 1 -> Stage 2 放行门禁（彻底替代原 supervisory_committee 与 logistics_coordinator 开局环节）。

    校验 Parse 0 契约已签且初始仪器已核查 (`stage1_works_checked=1`)；
    若声明了 `seed_families` 且已建树，或未声明 `seed_families`（进入 Stage 2 后由 0 末端冷启动研讨会开拓首批正交树），
    均在单写者事务内毫秒级推进至 `STAGE2_EVOLVE` 并落盘 `compliance_alerts` 审计留痕。
    """
    p0 = conn.execute(
        "SELECT stage, human_signed_at, goal_and_completion_md, stage1_works_checked, seed_families_json FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    if p0 is None:
        return {"passed": False, "stage": "STAGE1_PARSE0", "reason": "parse0_not_initialized"}
    if str(p0["stage"] or "") != "STAGE1_PARSE0":
        return {"passed": True, "stage": str(p0["stage"]), "already_advanced": True}
    if not str(p0["human_signed_at"] or "").strip() or not str(p0["goal_and_completion_md"] or "").strip():
        return {"passed": False, "stage": "STAGE1_PARSE0", "reason": "parse0_unsigned_or_empty_goal"}
    if int(p0["stage1_works_checked"] or 0) != 1:
        return {"passed": False, "stage": "STAGE1_PARSE0", "reason": "stage1_works_not_checked"}
    try:
        seed_fams = json.loads(p0["seed_families_json"] or "[]")
    except Exception:
        seed_fams = []
    if isinstance(seed_fams, list) and len(seed_fams) > 0:
        branch_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM lineage_nodes").fetchone()
        if int(branch_cnt["cnt"] or 0) <= 0:
            return {"passed": False, "stage": "STAGE1_PARSE0", "reason": "no_initial_branch_spawned"}

    now = utc_now_iso()
    aid = f"ca_{uuid.uuid4().hex[:10]}"
    with rw_immediate_tx(conn):
        conn.execute(
            "UPDATE parse0_contract SET stage = 'STAGE2_EVOLVE', updated_at = ? WHERE contract_id = 'active' AND stage = 'STAGE1_PARSE0'",
            (now,),
        )
        conn.execute(
            """
            INSERT INTO compliance_alerts(alert_id, stage, status, blocking_questions_json, notes, created_at)
            VALUES (?, 'PARSE0_GATE', 'PASSED', '[]', ?, ?)
            """,
            (aid, "确定性门禁放行：Parse 0 已签、初始仪器已核查，推进至 STAGE2_EVOLVE。", now),
        )
    return {
        "passed": True,
        "stage": "STAGE2_EVOLVE",
        "alert_id": aid,
        "deterministic": True,
    }

