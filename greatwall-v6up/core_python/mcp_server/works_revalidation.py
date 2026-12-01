"""工造司 Stage B 诚实重评子模块（从 tools_works.py 拆出，严守单文件 < 900 行红线）。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from ..evaluators.isolated_runner import (
    RequestCancelledError,
    run_stage_b_revaluation,
    sha256_file,
)
from .db_schema import (
    ERR_INVALID_INPUT,
    ERR_INVARIANT,
    ERR_NOT_FOUND,
    FailClosedError,
    rw_immediate_tx,
    utc_now_iso,
)
from .mcp_core_helpers import build_tool_receipt, next_prefixed_id
from .works_discriminator_eval import resolve_ws_or_core_file as _resolve_ws_or_core_file


def execute_recompute_stage_b_only(
    conn: sqlite3.Connection,
    workspace_root: str,
    obs_id: str,
    question_id: str,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """诚实重评核心实现：永久保留旧 [Obs###] 不覆盖，生成绑定新版的新 [Obs###]；缺字段诚实标 INCOMPATIBLE。"""
    obs = conn.execute("SELECT * FROM observations WHERE obs_id = ?", (obs_id,)).fetchone()
    if obs is None:
        raise FailClosedError(ERR_NOT_FOUND, f"观测 {obs_id!r} 不存在")
    if str(obs["question_id"]) != str(question_id):
        raise FailClosedError(ERR_INVALID_INPUT, f"观测 {obs_id!r} 不属于子题 {question_id!r}")

    inst_id = str(obs["instrument_id"])
    pending_q = conn.execute(
        """
        SELECT queue_id, target_instrument_id, target_version
        FROM pending_revalidation_queue
        WHERE obs_id = ? AND status = 'PENDING'
        ORDER BY created_at ASC LIMIT 1
        """,
        (obs_id,),
    ).fetchone()
    if pending_q is not None:
        target_inst_id = str(pending_q["target_instrument_id"] or inst_id)
        target_ver = int(pending_q["target_version"])
        new_inst = conn.execute(
            "SELECT * FROM instruments WHERE instrument_id = ? AND version = ?",
            (target_inst_id, target_ver),
        ).fetchone()
        inst_id = target_inst_id
    else:
        new_inst = conn.execute(
            "SELECT * FROM instruments WHERE instrument_id = ? AND is_active = 1 ORDER BY version DESC LIMIT 1",
            (inst_id,),
        ).fetchone()
    if new_inst is None:
        raise FailClosedError(ERR_NOT_FOUND, f"仪器 {inst_id!r} 缺少目标版本")

    stage_a_path = str(obs["stage_a_artifact_path"] or "").strip()
    if not stage_a_path or not Path(stage_a_path).is_file():
        snap_candidate = Path(str(obs["frozen_code_snapshot_path"] or "")).parent / "stage_a_output.json"
        if str(obs["frozen_code_snapshot_path"] or "").strip() and snap_candidate.is_file():
            stage_a_path = str(snap_candidate)
        else:
            now_incomp = utc_now_iso()
            target_queue_id_incomp = str(pending_q["queue_id"]) if pending_q is not None else None
            run_ver_incomp = int(new_inst["version"])
            with rw_immediate_tx(conn):
                if target_queue_id_incomp:
                    conn.execute(
                        "UPDATE pending_revalidation_queue SET status = 'INCOMPATIBLE', updated_at = ? WHERE queue_id = ? AND status = 'PENDING'",
                        (now_incomp, target_queue_id_incomp),
                    )
                else:
                    conn.execute(
                        "UPDATE pending_revalidation_queue SET status = 'INCOMPATIBLE', updated_at = ? WHERE obs_id = ? AND status = 'PENDING'",
                        (now_incomp, obs_id),
                    )
                conn.execute(
                    "UPDATE observations SET obs_status = 'INCOMPATIBLE', details_text = ?, updated_at = ? WHERE obs_id = ?",
                    ("[INCOMPATIBLE] 旧观测缺少持久化 stage_a_output.json，已诚实归档不兼容并结案重评队列", now_incomp, obs_id),
                )
            return build_tool_receipt(
                conn=conn,
                tool_name="recompute_stage_b_only",
                question_id=question_id,
                next_step_guidance=f"旧观测 {obs_id} 无持久化 Stage A 产物，已诚实标记为 INCOMPATIBLE 并结案对应重评队列（无需重复调用）。",
                data={
                    "old_obs_id": obs_id,
                    "new_obs_id": None,
                    "status": "INCOMPATIBLE",
                    "target_version": run_ver_incomp,
                    "details": "missing stage_a_output.json",
                },
            )

    frozen_snap_raw = str(new_inst["frozen_snapshot_path"] or "").strip() if "frozen_snapshot_path" in new_inst.keys() else ""
    inst_abs: Path | None = Path(frozen_snap_raw) if (frozen_snap_raw and Path(frozen_snap_raw).is_file()) else None
    if inst_abs is None:
        inst_abs = _resolve_ws_or_core_file(workspace_root, str(new_inst["instrument_rel_path"]))
    expected_sha = str(new_inst["instrument_sha256"] or "").strip()
    actual_sha = sha256_file(inst_abs)
    if expected_sha and actual_sha != expected_sha:
        raise FailClosedError(
            ERR_INVARIANT,
            f"仪器 {inst_id} v{new_inst['version']} 源码哈希校验失败（预期 {expected_sha[:12]}，实际 {actual_sha[:12]}）：目标路径已被其他版本覆写，拒绝产出版本失真的重评收据！",
        )
    spec = json.loads(obs["spec_json"] or "{}")
    if not isinstance(spec, dict):
        spec = {}
    run_ver = int(new_inst["version"])
    spec["instrument_version"] = run_ver

    reval = run_stage_b_revaluation(
        instrument_path=inst_abs,
        instrument_role=str(new_inst["instrument_role"]),
        stage_a_output_path=stage_a_path,
        code_snapshot_path=obs["frozen_code_snapshot_path"],
        spec=spec,
        tier=str(obs["tier"]),
        cancel_event=cancel_event,
    )
    now = utc_now_iso()
    target_queue_id = str(pending_q["queue_id"]) if pending_q is not None else None

    if reval.get("incompatible"):
        superseded_by_newer = False
        with rw_immediate_tx(conn):
            if cancel_event is not None and cancel_event.is_set():
                raise RequestCancelledError(f"Stage B 重评 {obs_id!r} 已取消，拒绝落库")
            active_inst = conn.execute(
                "SELECT version FROM instruments WHERE instrument_id = ? AND is_active = 1 ORDER BY version DESC LIMIT 1",
                (inst_id,),
            ).fetchone()
            active_ver = int(active_inst["version"]) if active_inst is not None else run_ver
            if target_queue_id:
                cur_q = conn.execute(
                    """
                    UPDATE pending_revalidation_queue
                    SET status = 'INCOMPATIBLE', updated_at = ?
                    WHERE queue_id = ? AND target_version = ? AND status = 'PENDING'
                    """,
                    (now, target_queue_id, run_ver),
                )
                superseded_by_newer = cur_q.rowcount == 0 and active_ver > run_ver
            else:
                conn.execute(
                    "UPDATE pending_revalidation_queue SET status = 'INCOMPATIBLE', updated_at = ? WHERE obs_id = ? AND target_version = ? AND status = 'PENDING'",
                    (now, obs_id, run_ver),
                )
                superseded_by_newer = active_ver > run_ver
            if not superseded_by_newer:
                conn.execute(
                    "UPDATE observations SET obs_status = 'INCOMPATIBLE', details_text = ?, updated_at = ? WHERE obs_id = ?",
                    (f"[INCOMPATIBLE] {reval.get('details', '')}", now, obs_id),
                )
        return build_tool_receipt(
            conn=conn,
            tool_name="recompute_stage_b_only",
            question_id=question_id,
            next_step_guidance=(
                f"重评期间仪器 {inst_id} 已升版至更高版本，旧 v{run_ver} 不兼容结果未误关新版待重评队列。"
                if superseded_by_newer
                else f"旧观测 {obs_id} 缺少新版仪器 {inst_id} v{run_ver} 所需字段，已诚实标记为 INCOMPATIBLE 并结案对应重评队列。"
            ),
            data={
                "old_obs_id": obs_id,
                "new_obs_id": None,
                "status": "SUPERSEDED_BY_NEWER_INSTRUMENT" if superseded_by_newer else "INCOMPATIBLE",
                "target_version": run_ver,
                "details": str(reval.get("details") or ""),
            },
        )

    if reval.get("status") in ("INSTRUMENT_ERROR", "INFRA_ERROR"):
        return build_tool_receipt(
            conn=conn,
            tool_name="recompute_stage_b_only",
            question_id=question_id,
            next_step_guidance=f"新版仪器 {inst_id} v{run_ver} 自身运行时故障（{reval.get('status')}），未误判旧观测 {obs_id} 为 INCOMPATIBLE，请先修复仪器后重试重评。",
            data={
                "old_obs_id": obs_id,
                "new_obs_id": None,
                "status": str(reval.get("status")),
                "target_version": run_ver,
                "details": str(reval.get("details") or ""),
            },
        )

    raw_new_obs_status = str(reval["obs_status"])
    stale_due_to_upgrade = False
    active_ver = run_ver
    with rw_immediate_tx(conn):
        if cancel_event is not None and cancel_event.is_set():
            raise RequestCancelledError(f"Stage B 重评 {obs_id!r} 已取消，拒绝入库")
        active_inst = conn.execute(
            "SELECT version FROM instruments WHERE instrument_id = ? AND is_active = 1 ORDER BY version DESC LIMIT 1",
            (inst_id,),
        ).fetchone()
        active_ver = int(active_inst["version"]) if active_inst is not None else run_ver
        stale_due_to_upgrade = active_ver > run_ver and raw_new_obs_status in (
            "VALID_PASS",
            "MEASURED_REJECTION",
            "VALID_UNDECIDED",
        )
        still_pending = (
            conn.execute(
                """
                SELECT 1 FROM pending_revalidation_queue
                WHERE obs_id = ? AND target_instrument_id = ? AND target_version = ? AND status = 'PENDING'
                LIMIT 1
                """,
                (obs_id, inst_id, active_ver),
            ).fetchone()
            if stale_due_to_upgrade
            else None
        )
        if stale_due_to_upgrade:
            new_obs_status = "SUPERSEDED_REVALIDATED" if still_pending is not None else "PENDING_REVALIDATION"
        else:
            new_obs_status = raw_new_obs_status
        new_obs_id = next_prefixed_id(conn, "observations", "obs_id", "Obs-")
        conn.execute(
            """
            INSERT INTO observations(
                obs_id, question_id, branch_id, node_id, instrument_id, instrument_version, tier,
                candidate_entry_sha256, tools_dir_sha256, spec_sha256, instrument_sha256, cache_key,
                frozen_code_snapshot_path, stage_a_artifact_path, revalidated_from_obs_id, obs_status, tracks_json,
                details_text, linguistic_prediction, spec_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_obs_id,
                question_id,
                str(obs["branch_id"]),
                str(obs["node_id"]),
                inst_id,
                run_ver,
                str(obs["tier"]),
                str(obs["candidate_entry_sha256"]),
                str(obs["tools_dir_sha256"]),
                str(obs["spec_sha256"]),
                str(new_inst["instrument_sha256"]),
                obs["frozen_code_snapshot_path"],
                stage_a_path,
                obs_id,
                new_obs_status,
                json.dumps(reval.get("tracks") or {}, ensure_ascii=False),
                str(reval.get("details") or ""),
                str(obs["linguistic_prediction"] or ""),
                json.dumps(spec, ensure_ascii=False),
                now,
                now,
            ),
        )
        if target_queue_id:
            conn.execute(
                """
                UPDATE pending_revalidation_queue
                SET status = 'DONE', updated_at = ?
                WHERE queue_id = ? AND target_version = ? AND status = 'PENDING'
                """,
                (now, target_queue_id, run_ver),
            )
        else:
            conn.execute(
                """
                UPDATE pending_revalidation_queue
                SET status = 'DONE', updated_at = ?
                WHERE obs_id = ? AND target_version = ? AND status = 'PENDING'
                """,
                (now, obs_id, run_ver),
            )

        if not stale_due_to_upgrade:
            conn.execute(
                "UPDATE observations SET obs_status = 'SUPERSEDED_REVALIDATED', updated_at = ? WHERE obs_id = ?",
                (now, obs_id),
            )
        elif still_pending is None:
            conn.execute(
                """
                INSERT INTO pending_revalidation_queue(
                    queue_id, obs_id, question_id, target_instrument_id, target_version, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'PENDING', ?, ?)
                """,
                (f"reval_{uuid.uuid4().hex[:10]}", new_obs_id, question_id, inst_id, active_ver, now, now),
            )

    return build_tool_receipt(
        conn=conn,
        tool_name="recompute_stage_b_only",
        question_id=question_id,
        next_step_guidance=(
            f"重评期间仪器 {inst_id} 已升至 v{active_ver}：已记录绑定 v{run_ver} 的历史收据 {new_obs_id} (PENDING_REVALIDATION)，并保留指向 v{active_ver} 的待重评队列。"
            if stale_due_to_upgrade
            else f"已免重跑 Stage A 完成重评：旧收据 {obs_id} 保留为 SUPERSEDED_REVALIDATED，已生成绑定 v{run_ver} 的新收据 {new_obs_id} ({new_obs_status})。"
        ),
        data={
            "old_obs_id": obs_id,
            "old_obs_status": str(obs["obs_status"]) if stale_due_to_upgrade else "SUPERSEDED_REVALIDATED",
            "new_obs_id": new_obs_id,
            "new_obs_status": new_obs_status,
            "instrument_id": inst_id,
            "instrument_version": run_ver,
            "active_instrument_version": active_ver,
            "stale_due_to_upgrade": stale_due_to_upgrade,
            "tracks": reval.get("tracks") or {},
            "details": str(reval.get("details") or ""),
        },
    )
