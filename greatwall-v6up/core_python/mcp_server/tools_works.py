"""长城 V6-Up (v3.0) works_engineer（工造司 · 科研仪器科）5 个单一职责窄工具。"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from ..evaluators.isolated_runner import (
    RequestCancelledError,
    run_calibration_suite,
    sha256_file,
)

from .control_plane_service import sync_public_instruments_to_all_active_worktrees
from .db_schema import (
    ALLOWED_ADAPTER_TYPES,
    ALLOWED_AUTHORITY_LEVELS,
    ALLOWED_INSTRUMENT_ROLES,
    ALLOWED_SOURCE_ORIGINS,
    ALLOWED_TICKET_RESOLUTIONS,
    ALLOWED_TOOL_KINDS,
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_INVARIANT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    propagate_dependency_recheck,
    resolve_storage_paths,
    rw_immediate_tx,
    utc_now_iso,
)
from .mcp_core_helpers import (
    build_tool_receipt,
    core_python_root,
    enforce_role_tool_permission,
    load_subproblem_constitution,
)
from .works_revalidation import execute_recompute_stage_b_only
from .works_discriminator_eval import (
    freeze_instrument_snapshot as _freeze_instrument_snapshot,
    norm_rel_path as _norm_rel_path,
    normalize_and_validate_manual as _normalize_and_validate_manual,
    resolve_ws_or_core_file as _resolve_ws_or_core_file,
)

_SKILL_ID_RE = re.compile(r"^[a-z0-9_]+$")


def tool_get_works_engineering_queue(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str = "ALL",
    include_resolved: bool = False,
    limit: int = 20,
    ticket_id: str = "",
) -> dict[str, Any]:
    """类 GitHub 索引/详情分离视图：不传 ticket_id 返回纯轻索引（永不 Spill）；传 ticket_id 返回单张工单完整无截断详情。"""
    enforce_role_tool_permission(conn, caller_role, "get_works_engineering_queue", session_id=session_id)
    tid_clean = str(ticket_id or "").strip()
    if tid_clean:
        trow = conn.execute(
            "SELECT * FROM works_engineering_queue WHERE ticket_id = ?",
            (tid_clean,),
        ).fetchone()
        if trow is None:
            raise FailClosedError(ERR_NOT_FOUND, f"工程工单 {tid_clean!r} 不存在")
        td = dict(trow)
        try:
            pl = json.loads(td.pop("payload_json", "") or "{}")
        except Exception:
            pl = {}
        try:
            t_nodes = json.loads(td.pop("target_node_ids_json", "") or "[]")
        except Exception:
            t_nodes = []
        try:
            disc_rpt = json.loads(td.pop("discriminator_eval_report_json", "") or "{}")
        except Exception:
            disc_rpt = {}
        target_snapshots: list[dict[str, Any]] = []
        for nid in t_nodes:
            nr = conn.execute(
                "SELECT node_id, family_id, retained_snapshot_abs_path, worktree_abs_path, candidate_rel_path FROM lineage_nodes WHERE node_id = ?",
                (str(nid),),
            ).fetchone()
            if nr:
                target_snapshots.append(dict(nr))
        td["description"] = str(pl.get("description") or "").strip()
        td["report_count"] = int(pl.get("report_count") or 1)
        td["payload"] = {k: v for k, v in pl.items() if k != "description"}
        td["target_node_ids"] = t_nodes
        if target_snapshots:
            td["target_node_snapshots"] = target_snapshots
        if disc_rpt:
            td["discriminator_eval_report"] = disc_rpt
        return build_tool_receipt(
            conn=conn,
            tool_name="get_works_engineering_queue",
            question_id=str(td.get("question_id") or "ALL"),
            next_step_guidance=f"已返回工单 {tid_clean} ({td.get('ticket_type')} · {td.get('status')}) 的完整无截断详情。",
            data={"view_mode": "TICKET_DETAIL", "ticket": td},
        )

    qf = str(question_id or "ALL").strip()
    eff_limit = max(1, min(50, int(limit or 20)))
    ticket_status_sql = "" if include_resolved else " AND status IN ('OPEN', 'IN_PROGRESS')"

    obs_counts = {
        str(r["instrument_id"]): int(r["cnt"] or 0)
        for r in conn.execute(
            "SELECT instrument_id, COUNT(*) AS cnt FROM observations GROUP BY instrument_id"
        ).fetchall()
    }

    inst_cols = (
        "instrument_id, version, question_id, instrument_role, instrument_rel_path, "
        "artifact_schema, health_status, consecutive_error_count, is_active, purpose_one_liner, updated_at"
    )
    if qf.upper() == "ALL":
        raw_insts = conn.execute(
            f"SELECT {inst_cols} FROM instruments WHERE is_active = 1 ORDER BY question_id, instrument_id",
        ).fetchall()
        raw_tickets = conn.execute(
            f"SELECT ticket_id, question_id, ticket_type, instrument_id, target_node_ids_json, payload_json, status, resolution_note, created_at FROM works_engineering_queue WHERE 1=1{ticket_status_sql} ORDER BY created_at ASC LIMIT ?",
            (eff_limit,),
        ).fetchall()
        revals = [
            dict(r)
            for r in conn.execute(
                "SELECT queue_id, obs_id, question_id, target_instrument_id, target_version, status, created_at FROM pending_revalidation_queue WHERE status = 'PENDING' ORDER BY created_at ASC LIMIT ?",
                (eff_limit,),
            ).fetchall()
        ]
    else:
        raw_insts = conn.execute(
            f"SELECT {inst_cols} FROM instruments WHERE question_id = ? AND is_active = 1 ORDER BY instrument_id",
            (qf,),
        ).fetchall()
        raw_tickets = conn.execute(
            f"SELECT ticket_id, question_id, ticket_type, instrument_id, target_node_ids_json, payload_json, status, resolution_note, created_at FROM works_engineering_queue WHERE question_id = ?{ticket_status_sql} ORDER BY created_at ASC LIMIT ?",
            (qf, eff_limit),
        ).fetchall()
        revals = [
            dict(r)
            for r in conn.execute(
                "SELECT queue_id, obs_id, question_id, target_instrument_id, target_version, status, created_at FROM pending_revalidation_queue WHERE question_id = ? AND status = 'PENDING' ORDER BY created_at ASC LIMIT ?",
                (qf, eff_limit),
            ).fetchall()
        ]

    insts: list[dict[str, Any]] = []
    for r in raw_insts:
        d = dict(r)
        d["obs_count"] = obs_counts.get(str(d["instrument_id"]), 0)
        insts.append(d)

    tickets: list[dict[str, Any]] = []
    for r in raw_tickets:
        d = dict(r)
        try:
            pl = json.loads(d.pop("payload_json", "") or "{}")
        except Exception:
            pl = {}
        try:
            t_nodes = json.loads(d.pop("target_node_ids_json", "") or "[]")
        except Exception:
            t_nodes = []
        raw_desc = str(pl.get("description") or "").strip()
        if not raw_desc:
            parts = [
                f"{k}={str(pl[k]).strip()[:260]}"
                for k in ("summary", "exploit_summary", "exploit_type", "reason", "issue", "details", "repro_steps", "evidence", "fix_suggestion")
                if pl.get(k) not in (None, "", [], {})
            ]
            raw_desc = "; ".join(parts) if parts else json.dumps(
                {k: v for k, v in pl.items() if k not in ("reporter_session_id", "report_count", "submitted_at")},
                ensure_ascii=False,
            )
        is_open_tkt = str(d.get("status") or "").upper() in ("OPEN", "IN_PROGRESS")
        first_line = " ".join(raw_desc.split())
        preview_cap = 140 if is_open_tkt else 80
        d["description"] = first_line[:preview_cap] + ("…" if len(first_line) > preview_cap else "")
        if d.get("resolution_note"):
            rn = " ".join(str(d["resolution_note"]).split())
            d["resolution_note"] = rn[:80] + ("…" if len(rn) > 80 else "")
        d["report_count"] = int(pl.get("report_count") or 1)
        if t_nodes:
            d["target_node_ids"] = t_nodes
        tickets.append(d)

    unhealthy = [i for i in insts if str(i.get("health_status")) == "UNHEALTHY"]
    constitution = load_subproblem_constitution(conn, qf, max_goal_chars=2400, max_ruling_chars=1800)
    return build_tool_receipt(
        conn=conn,
        tool_name="get_works_engineering_queue",
        question_id=qf,
        next_step_guidance=(
            f"已返回轻索引：现有 {len(insts)} 台活跃仪器（熔断 {len(unhealthy)} 台）、{len(tickets)} 张{'全部' if include_resolved else '待办'}工单、{len(revals)} 条待重评观测。"
            "请以 question_goal_md 与 latest_ruling_summary_md 为仪器口径最高准则；查阅单张工单完整正文与关联快照请传 ticket_id='<tkt_...>'；"
            + ("存在待重评队列，请逐条调 recompute_stage_b_only 重算。" if revals else "处置完每单后请调 resolve_works_ticket 结案。")
        ),
        data={
            "view_mode": "INDEX",
            "question_goal_md": constitution["question_goal_md"],
            "latest_ruling_summary_md": constitution["latest_ruling_summary_md"],
            "instruments": insts,
            "unhealthy_instruments": unhealthy,
            "engineering_tickets": tickets,
            "pending_revalidation": revals,
        },
    )


def _resolve_tool_kind_and_role(
    instrument_role: str | None, tool_kind: str | None
) -> tuple[str, str]:
    """双向兼容映射历史 instrument_role (VERDICT/PROBE/ENV) 与 v0.4.3 tool_kind (VERIFIER/ANALYZER/ENV/TOOLKIT)。"""
    role_raw = str(instrument_role or "").strip().upper()
    kind_raw = str(tool_kind or "").strip().upper()
    role_to_kind = {"VERDICT": "VERIFIER", "PROBE": "ANALYZER", "ENV": "ENV"}
    kind_to_role = {"VERIFIER": "VERDICT", "ANALYZER": "PROBE", "ENV": "ENV", "TOOLKIT": "PROBE"}
    if kind_raw and not role_raw:
        if kind_raw not in ALLOWED_TOOL_KINDS:
            raise FailClosedError(ERR_INVALID_INPUT, f"非法 tool_kind={tool_kind!r}，仅允许 {sorted(ALLOWED_TOOL_KINDS)}")
        return kind_to_role[kind_raw], kind_raw
    if role_raw:
        if role_raw not in ALLOWED_INSTRUMENT_ROLES:
            raise FailClosedError(ERR_INVALID_INPUT, f"非法 instrument_role={instrument_role!r}，仅允许 {sorted(ALLOWED_INSTRUMENT_ROLES)}")
        eff_kind = kind_raw if kind_raw in ALLOWED_TOOL_KINDS else role_to_kind[role_raw]
        return role_raw, eff_kind
    raise FailClosedError(ERR_INVALID_INPUT, "注册工具须提供 instrument_role 或 tool_kind")


def tool_register_question_instrument(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    question_id: str,
    instrument_id: str,
    instrument_role: str = "",
    instrument_rel_path: str = "",
    calibration_suite_rel_path: str | None = None,
    artifact_schema: str = "python_run",
    plugin_protocol_version: str = "v3",
    default_spec: dict[str, Any] | None = None,
    purpose_one_liner: str = "",
    usage_manual_md: str = "",
    tool_kind: str = "",
    adapter_type: str = "python_eval",
    source_origin: str = "WORKS_BUILT",
    authority_level: str = "RESEARCH_TOOL",
    env_allowlist: list[str] | None = None,
    cancel_event: Any = None,
    _enforce_manual: bool = False,
) -> dict[str, Any]:
    """注册新科研工具或插件适配：默认 authority_level='RESEARCH_TOOL'，强制同步交付结构化《工具使用手册》。"""
    enforce_role_tool_permission(conn, caller_role, "register_question_instrument", session_id=session_id)
    iid = str(instrument_id or "").strip()
    if not iid:
        raise FailClosedError(ERR_INVALID_INPUT, "instrument_id 不能为空")
    role_u, kind_u = _resolve_tool_kind_and_role(instrument_role, tool_kind)
    adapter_l = str(adapter_type or "python_eval").strip().lower()
    if adapter_l not in ALLOWED_ADAPTER_TYPES:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 adapter_type={adapter_type!r}，仅允许 {sorted(ALLOWED_ADAPTER_TYPES)}")
    origin_u = str(source_origin or "WORKS_BUILT").strip().upper()
    if origin_u not in ALLOWED_SOURCE_ORIGINS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 source_origin={source_origin!r}，仅允许 {sorted(ALLOWED_SOURCE_ORIGINS)}")
    auth_u = str(authority_level or "RESEARCH_TOOL").strip().upper()
    if auth_u not in ALLOWED_AUTHORITY_LEVELS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 authority_level={authority_level!r}，仅允许 {sorted(ALLOWED_AUTHORITY_LEVELS)}")
    if auth_u == "BENCHMARK_GATE" and str(caller_role or "").strip() != "gw_chief":
        p0_row = conn.execute(
            "SELECT stage, initial_instruments_json FROM parse0_contract WHERE contract_id = 'active'"
        ).fetchone()
        if p0_row is not None and str(p0_row["stage"] or "") == "STAGE2_EVOLVE":
            try:
                p0_insts = json.loads(p0_row["initial_instruments_json"] or "[]")
            except Exception:
                p0_insts = []
            allowed_gate_ids = {
                str(it.get("instrument_id") or it.get("id") or "").strip()
                for it in (p0_insts if isinstance(p0_insts, list) else [])
                if isinstance(it, dict) and str(it.get("instrument_id") or it.get("id") or "").strip()
            }
            if allowed_gate_ids and iid not in allowed_gate_ids:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"STAGE2_EVOLVE 禁止擅自将未在 Parse 0 登记的仪器 {iid!r} 标为 BENCHMARK_GATE（允许清单: {sorted(allowed_gate_ids)}），请改用 RESEARCH_TOOL",
                )
    env_allow_json = json.dumps([str(x).strip() for x in (env_allowlist or []) if str(x).strip()], ensure_ascii=False)

    eff_one_liner, eff_manual = _normalize_and_validate_manual(
        instrument_id=iid,
        instrument_role=role_u,
        artifact_schema=str(artifact_schema or "python_run"),
        default_spec=default_spec if isinstance(default_spec, dict) else None,
        purpose_one_liner=purpose_one_liner,
        usage_manual_md=usage_manual_md,
        enforce_strict=bool(_enforce_manual or purpose_one_liner or usage_manual_md),
    )

    existing = conn.execute("SELECT 1 FROM instruments WHERE instrument_id = ? LIMIT 1", (iid,)).fetchone()
    if existing is not None:
        raise FailClosedError(ERR_CONFLICT, f"仪器 {iid!r} 已注册，请走 upgrade_instrument_with_calibration 校准升版")

    inst_abs = _resolve_ws_or_core_file(workspace_root, instrument_rel_path)
    norm_inst_rel = _norm_rel_path(workspace_root, inst_abs, instrument_rel_path)
    inst_sha = sha256_file(inst_abs)

    cal_rel: str | None = None
    cal_report: dict[str, Any] | None = None
    if role_u == "VERDICT":
        if not str(calibration_suite_rel_path or "").strip():
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"VERDICT 判定器 {iid!r} 必须附带 >= 1 条独立校准用例 calibration_suite_rel_path（PROBE/ENV 可传 null）",
            )
    if str(calibration_suite_rel_path or "").strip():
        cal_abs = _resolve_ws_or_core_file(workspace_root, str(calibration_suite_rel_path))
        cal_rel = _norm_rel_path(workspace_root, cal_abs, str(calibration_suite_rel_path))
        cal_report = run_calibration_suite(
            instrument_path=inst_abs,
            instrument_role=role_u,
            calibration_suite_path=cal_abs,
            workspace_root=workspace_root,
            artifact_schema=artifact_schema,
            cancel_event=cancel_event,
        )
        if not cal_report.get("passed"):
            raise FailClosedError(
                ERR_INVARIANT,
                f"校准集回归拦截：仪器 {iid!r} 未 100% 匹配校准用例自声明预期（通过 {cal_report.get('passed_count')}/{cal_report.get('total')}，失败明细：{cal_report.get('failed_cases') or cal_report.get('error')}）",
            )

    now = utc_now_iso()
    spec_json = json.dumps(default_spec if isinstance(default_spec, dict) else {}, ensure_ascii=False)
    with rw_immediate_tx(conn):
        if cancel_event is not None and cancel_event.is_set():
            raise RequestCancelledError(f"仪器注册 {iid!r} 已取消，拒绝入库")
        if conn.execute("SELECT 1 FROM instruments WHERE instrument_id = ? LIMIT 1", (iid,)).fetchone() is not None:
            raise FailClosedError(ERR_CONFLICT, f"仪器 {iid!r} 已被并发注册，请走 upgrade_instrument_with_calibration")
        frozen_snap = _freeze_instrument_snapshot(workspace_root, iid, 1, inst_abs, inst_sha)
        conn.execute(
            """
            INSERT INTO instruments(
                instrument_id, version, question_id, instrument_role, tool_kind, adapter_type,
                source_origin, authority_level, env_allowlist_json, instrument_rel_path,
                frozen_snapshot_path, instrument_sha256, calibration_suite_rel_path, artifact_schema,
                plugin_protocol_version, health_status, consecutive_error_count, is_active,
                default_spec_json, purpose_one_liner, usage_manual_md, created_at, updated_at
            ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'HEALTHY', 0, 1, ?, ?, ?, ?, ?)
            """,
            (
                iid,
                question_id,
                role_u,
                kind_u,
                adapter_l,
                origin_u,
                auth_u,
                env_allow_json,
                norm_inst_rel,
                frozen_snap,
                inst_sha,
                cal_rel,
                str(artifact_schema or "python_run").strip(),
                str(plugin_protocol_version or "v3").strip(),
                spec_json,
                eff_one_liner,
                eff_manual,
                now,
                now,
            ),
        )

    sync_public_instruments_to_all_active_worktrees(conn, workspace_root)

    return build_tool_receipt(
        conn=conn,
        tool_name="register_question_instrument",
        question_id=question_id,
        next_step_guidance=f"仪器 {iid} v1 ({role_u}) 及使用手册已通过校准激活（SHA={inst_sha[:12]}，探索者可通过 get_library_entry('INST:{iid}') 查阅手册）。",
        data={
            "question_id": question_id,
            "instrument_id": iid,
            "version": 1,
            "instrument_role": role_u,
            "purpose_one_liner": eff_one_liner,
            "instrument_sha256": inst_sha,
            "calibration_report": cal_report,
        },
    )


def tool_upgrade_instrument_with_calibration(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    question_id: str,
    instrument_id: str,
    new_instrument_rel_path: str,
    calibration_suite_rel_path: str,
    artifact_schema: str | None = None,
    default_spec: dict[str, Any] | None = None,
    purpose_one_liner: str = "",
    usage_manual_md: str = "",
    cancel_event: Any = None,
    resolved_ticket_ids: list[str] | None = None,
    upgrade_summary_md: str = "",
    _enforce_manual: bool = False,
) -> dict[str, Any]:
    """校准集回归驱动仪器升版（100% 过校准即直接升版，同步刷新《仪器使用手册》，仅局部将该仪器旧观测入待重评队列）。"""
    enforce_role_tool_permission(conn, caller_role, "upgrade_instrument_with_calibration", session_id=session_id)
    cur = conn.execute(
        "SELECT * FROM instruments WHERE instrument_id = ? AND is_active = 1 ORDER BY version DESC LIMIT 1",
        (instrument_id,),
    ).fetchone()
    if cur is None:
        # v0.4.3-alpha.7：支持对已停用（is_active=0，如一次性 DISCRIMINATOR）历史仪器直接校准升版并重新激活，消灭注册/升版死锁
        cur = conn.execute(
            "SELECT * FROM instruments WHERE instrument_id = ? ORDER BY version DESC LIMIT 1",
            (instrument_id,),
        ).fetchone()
    if cur is None:
        raise FailClosedError(ERR_NOT_FOUND, f"仪器 {instrument_id!r} 尚未注册，请先调 register_question_instrument")
    if str(cur["question_id"]) != str(question_id):
        raise FailClosedError(ERR_INVALID_INPUT, f"仪器 {instrument_id!r} 归属 {cur['question_id']!r} 而非 {question_id!r}")

    role_u = str(cur["instrument_role"]).upper()
    ticket_ids = list(dict.fromkeys(str(t).strip() for t in (resolved_ticket_ids or []) if str(t).strip()))

    # v0.4.3-alpha.2 对齐 ARCH_PAPER_02：仅对 STAGE2_EVOLVE 下健康 BENCHMARK_GATE 官方基准尺锁死无故障升版，
    # 普通 RESEARCH_TOOL 可响应 PAIN_POINT 正常升版，不再误杀研究辅助仪器。
    p0_row = conn.execute("SELECT stage FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    cur_stage = str(p0_row["stage"] or "") if p0_row is not None else ""
    cur_health = str(cur["health_status"] or "HEALTHY").upper()
    cur_authority = str(cur["authority_level"] or "RESEARCH_TOOL").upper() if "authority_level" in cur.keys() else "RESEARCH_TOOL"
    if cur_stage == "STAGE2_EVOLVE" and cur_authority == "BENCHMARK_GATE" and cur_health == "HEALTHY":
        has_valid_trigger_ticket = False
        for tid in ticket_ids:
            trow = conn.execute(
                """
                SELECT ticket_id FROM works_engineering_queue
                WHERE ticket_id = ? AND status = 'OPEN'
                  AND ticket_type IN ('INSTRUMENT_ERROR', 'EXPLOIT')
                  AND (? = 'ALL' OR question_id = ? OR question_id = 'ALL')
                  AND (instrument_id = ? OR instrument_id IS NULL)
                LIMIT 1
                """,
                (tid, question_id, question_id, instrument_id),
            ).fetchone()
            if trow is not None:
                has_valid_trigger_ticket = True
                break
        if not has_valid_trigger_ticket:
            raise FailClosedError(
                ERR_LOCKED,
                f"STAGE2_EVOLVE 仪器运行期稳定性门禁：健康官方基准尺 BENCHMARK_GATE 仪器 {instrument_id!r} 禁止无故升版重评；"
                "必须绑定至少 1 张 OPEN 状态的 INSTRUMENT_ERROR 或 EXPLOIT 真实工单（普通 RESEARCH_TOOL 可正常响应 PAIN_POINT 升版，新增诊断亦可注册独立 RESEARCH_TOOL）。",
            )

    art_schema = str(artifact_schema).strip() if (artifact_schema and str(artifact_schema).strip()) else str(cur["artifact_schema"])
    prev_one_liner = str(cur["purpose_one_liner"] or "") if "purpose_one_liner" in cur.keys() else ""
    prev_manual = str(cur["usage_manual_md"] or "") if "usage_manual_md" in cur.keys() else ""
    eff_one_liner, eff_manual = _normalize_and_validate_manual(
        instrument_id=instrument_id,
        instrument_role=role_u,
        artifact_schema=art_schema,
        default_spec=default_spec if isinstance(default_spec, dict) else None,
        purpose_one_liner=purpose_one_liner or prev_one_liner or f"{role_u} 仪器 ({art_schema})",
        usage_manual_md=usage_manual_md,
        enforce_strict=bool(_enforce_manual or usage_manual_md),
        fallback_one_liner=prev_one_liner,
        fallback_manual=prev_manual,
    )

    summary = upgrade_summary_md.strip()
    if ticket_ids and not summary:
        raise FailClosedError(ERR_INVALID_INPUT, "结案 resolved_ticket_ids 时必须提供非空 upgrade_summary_md")

    new_abs = _resolve_ws_or_core_file(workspace_root, new_instrument_rel_path)
    norm_new_rel = _norm_rel_path(workspace_root, new_abs, new_instrument_rel_path)
    cal_abs = _resolve_ws_or_core_file(workspace_root, calibration_suite_rel_path)
    norm_cal_rel = _norm_rel_path(workspace_root, cal_abs, calibration_suite_rel_path)

    eff_default_spec_json = (
        json.dumps(default_spec, ensure_ascii=False)
        if isinstance(default_spec, dict)
        else str(cur["default_spec_json"] or "{}")
    )
    cal_report = run_calibration_suite(
        instrument_path=new_abs,
        instrument_role=role_u,
        calibration_suite_path=cal_abs,
        workspace_root=workspace_root,
        artifact_schema=art_schema,
        cancel_event=cancel_event,
    )
    if not cal_report.get("passed"):
        raise FailClosedError(
            ERR_INVARIANT,
            f"校准集升版阻断：新仪器 {norm_new_rel} 未 100% 匹配校准预期（通过 {cal_report.get('passed_count')}/{cal_report.get('total')}，失败：{cal_report.get('failed_cases') or cal_report.get('error')}）",
        )

    new_sha = sha256_file(new_abs)
    now = utc_now_iso()
    queued_obs: list[str] = []

    with rw_immediate_tx(conn):
        if cancel_event is not None and cancel_event.is_set():
            raise RequestCancelledError(f"仪器升版 {instrument_id!r} 已取消，拒绝升版入库")
        max_row = conn.execute(
            "SELECT MAX(version) AS max_ver FROM instruments WHERE instrument_id = ?",
            (instrument_id,),
        ).fetchone()
        new_ver = int(max_row["max_ver"] or cur["version"]) + 1
        frozen_snap = _freeze_instrument_snapshot(workspace_root, instrument_id, new_ver, new_abs, new_sha)
        conn.execute(
            "UPDATE instruments SET is_active = 0, updated_at = ? WHERE instrument_id = ? AND is_active = 1",
            (now, instrument_id),
        )
        cur_keys = set(cur.keys())
        cur_kind = str(cur["tool_kind"] or "") if "tool_kind" in cur_keys else ""
        if not cur_kind:
            _, cur_kind = _resolve_tool_kind_and_role(role_u, "")
        cur_adapter = str(cur["adapter_type"] or "python_eval") if "adapter_type" in cur_keys else "python_eval"
        cur_origin = str(cur["source_origin"] or "WORKS_BUILT") if "source_origin" in cur_keys else "WORKS_BUILT"
        cur_auth = str(cur["authority_level"] or "RESEARCH_TOOL") if "authority_level" in cur_keys else "RESEARCH_TOOL"
        cur_env_allow = str(cur["env_allowlist_json"] or "[]") if "env_allowlist_json" in cur_keys else "[]"
        conn.execute(
            """
            INSERT INTO instruments(
                instrument_id, version, question_id, instrument_role, tool_kind, adapter_type,
                source_origin, authority_level, env_allowlist_json, instrument_rel_path,
                frozen_snapshot_path, instrument_sha256, calibration_suite_rel_path, artifact_schema,
                plugin_protocol_version, health_status, consecutive_error_count, is_active,
                default_spec_json, purpose_one_liner, usage_manual_md, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'HEALTHY', 0, 1, ?, ?, ?, ?, ?)
            """,
            (
                instrument_id,
                new_ver,
                question_id,
                role_u,
                cur_kind,
                cur_adapter,
                cur_origin,
                cur_auth,
                cur_env_allow,
                norm_new_rel,
                frozen_snap,
                new_sha,
                norm_cal_rel,
                art_schema,
                str(cur["plugin_protocol_version"]),
                eff_default_spec_json,
                eff_one_liner,
                eff_manual,
                now,
                now,
            ),
        )
        # 1) 连续升版收敛：若此前已有指向旧版本的 PENDING 待重评单，直接将其目标版本提升至最新版 new_ver（绝不漏评新版！）
        existing_pending = conn.execute(
            """
            SELECT queue_id, obs_id FROM pending_revalidation_queue
            WHERE question_id = ? AND target_instrument_id = ? AND status = 'PENDING' AND target_version < ?
            """,
            (question_id, instrument_id, new_ver),
        ).fetchall()
        for erow in existing_pending:
            conn.execute(
                "UPDATE pending_revalidation_queue SET target_version = ?, updated_at = ? WHERE queue_id = ?",
                (new_ver, now, str(erow["queue_id"])),
            )
            queued_obs.append(str(erow["obs_id"]))

        # 2) 仅选择性将本仪器旧版本的有效观测转入 pending_revalidation_queue（绝不波及其他子题或其他仪器！）
        affected = conn.execute(
            """
            SELECT obs_id FROM observations
            WHERE question_id = ? AND instrument_id = ? AND instrument_version < ?
              AND obs_status IN ('VALID_PASS', 'MEASURED_REJECTION', 'VALID_UNDECIDED')
            """,
            (question_id, instrument_id, new_ver),
        ).fetchall()
        for row in affected:
            oid = str(row["obs_id"])
            qid_row = f"reval_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO pending_revalidation_queue(queue_id, obs_id, question_id, target_instrument_id, target_version, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'PENDING', ?, ?)
                """,
                (qid_row, oid, question_id, instrument_id, new_ver, now, now),
            )
            conn.execute(
                "UPDATE observations SET obs_status = 'PENDING_REVALIDATION', updated_at = ? WHERE obs_id = ?",
                (now, oid),
            )
            queued_obs.append(oid)
        if queued_obs:
            propagate_dependency_recheck(conn, queued_obs)

        for ticket_id in ticket_ids:
            updated = conn.execute(
                """
                UPDATE works_engineering_queue
                SET status = 'RESOLVED', resolution_note = ?, resolved_by_version = ?, updated_at = ?
                WHERE ticket_id = ? AND (? = 'ALL' OR question_id = ? OR question_id = 'ALL') AND (instrument_id = ? OR instrument_id IS NULL) AND status = 'OPEN'
                """,
                (f"[Instrument v{new_ver} 校准通过自动结案] {summary}", new_ver, now,
                 ticket_id, question_id, question_id, instrument_id),
            )
            if updated.rowcount != 1:
                raise FailClosedError(ERR_INVALID_INPUT, f"工单 {ticket_id!r} 必须属于本子题、仪器且处于 OPEN")

    sync_public_instruments_to_all_active_worktrees(conn, workspace_root)

    return build_tool_receipt(
        conn=conn,
        tool_name="upgrade_instrument_with_calibration",
        question_id=question_id,
        next_step_guidance=(
            f"仪器 {instrument_id} 已通过 100% 校准回归并升版至 v{new_ver}（未波及其他子题）。"
            f" 共 {len(queued_obs)} 条旧观测已入 pending_revalidation_queue，请调 recompute_stage_b_only 重评。"
        ),
        data={
            "question_id": question_id,
            "instrument_id": instrument_id,
            "new_version": new_ver,
            "new_instrument_sha256": new_sha,
            "calibration_report": cal_report,
            "pending_revalidation_obs_ids": queued_obs,
            "resolved_ticket_ids": ticket_ids,
        },
    )


def tool_recompute_stage_b_only(
    conn: sqlite3.Connection,
    workspace_root: str,
    caller_role: str,
    session_id: str,
    obs_id: str,
    question_id: str,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """诚实重评：永久保留旧 [Obs###] 不覆盖，成功则生成绑定新版的新 [Obs###] 并按精确 target_version 结案队列；缺字段诚实标 INCOMPATIBLE。"""
    enforce_role_tool_permission(conn, caller_role, "recompute_stage_b_only", session_id=session_id)
    return execute_recompute_stage_b_only(
        conn,
        workspace_root=workspace_root,
        obs_id=obs_id,
        question_id=question_id,
        cancel_event=cancel_event,
    )


def tool_resolve_works_ticket(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    ticket_id: str,
    resolution: str,
    resolution_note: str,
    workspace_root: str = "",
    instrument_id: str | None = None,
    target_node_ids: list[str] | None = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """显式结案工造司工单；若为带 target_node_ids 的 DISCRIMINATOR 工单且关联活跃仪器，自动对冻结节点快照直测生成客观对比报告。"""
    enforce_role_tool_permission(conn, caller_role, "resolve_works_ticket", session_id=session_id)
    tid = str(ticket_id or "").strip()
    if not tid:
        raise FailClosedError(ERR_INVALID_INPUT, "ticket_id 不能为空")
    res_u = str(resolution or "").strip().upper()
    if res_u not in ALLOWED_TICKET_RESOLUTIONS:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 resolution={resolution!r}，仅允许 {sorted(ALLOWED_TICKET_RESOLUTIONS)}",
        )
    note = str(resolution_note or "").strip()
    if len(note) < 5:
        raise FailClosedError(ERR_INVALID_INPUT, "resolution_note 须至少 5 个字符，清楚写明核查结果或处理依据")

    row_pre = conn.execute("SELECT * FROM works_engineering_queue WHERE ticket_id = ?", (tid,)).fetchone()
    if row_pre is None:
        raise FailClosedError(ERR_NOT_FOUND, f"工单 {tid!r} 不存在")
    if row_pre["status"] != "OPEN":
        return build_tool_receipt(
            conn=conn,
            tool_name="resolve_works_ticket",
            question_id=row_pre["question_id"],
            next_step_guidance=f"工单 {tid} 已结案为 {row_pre['status']}。",
            data={
                "ticket_id": tid,
                "status": row_pre["status"],
                "resolution_note": row_pre["resolution_note"],
                "idempotent_skip": True,
            },
        )

    eff_inst_id = str(instrument_id or row_pre["instrument_id"] or "").strip() or None
    try:
        stored_targets = json.loads(row_pre["target_node_ids_json"] or "[]") if "target_node_ids_json" in row_pre.keys() else []
    except Exception:
        stored_targets = []
    eff_targets = list(
        dict.fromkeys([*(str(x).strip() for x in (target_node_ids or []) if str(x).strip()), *(str(x).strip() for x in stored_targets if str(x).strip())])
    )

    disc_report: dict[str, Any] | None = None
    if str(row_pre["ticket_type"]).upper() == "DISCRIMINATOR" and res_u == "RESOLVED" and eff_inst_id and eff_targets:
        from .works_discriminator_eval import run_discriminator_on_frozen_nodes

        disc_report = run_discriminator_on_frozen_nodes(
            conn,
            workspace_root=workspace_root,
            instrument_id=eff_inst_id,
            target_node_ids=eff_targets,
            cancel_event=cancel_event,
        )
        disc_results = disc_report.get("results") or []
        ok_cnt = sum(1 for r in disc_results if str(r.get("status") or "").upper() == "OK")
        if disc_results and ok_cnt == 0:
            err_preview = "; ".join(
                f"{r.get('node_id')}:{r.get('status')}({str(r.get('details') or '')[:120]})"
                for r in disc_results[:3]
            )
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"判别器 {eff_inst_id} 对全部 {len(disc_results)} 个冻结目标节点直测均未返回 OK（0/{len(disc_results)}），"
                f"拒绝假结案并保留该仪器活跃以便原地修复后重试 resolve_works_ticket。报错摘要：{err_preview}",
            )

    now = utc_now_iso()
    with rw_immediate_tx(conn):
        row = conn.execute("SELECT * FROM works_engineering_queue WHERE ticket_id = ?", (tid,)).fetchone()
        if row is None:
            raise FailClosedError(ERR_NOT_FOUND, f"工单 {tid!r} 不存在")
        if row["status"] != "OPEN":
            return build_tool_receipt(
                conn=conn,
                tool_name="resolve_works_ticket",
                question_id=row["question_id"],
                next_step_guidance=f"工单 {tid} 已结案为 {row['status']}。",
                data={"ticket_id": tid, "status": row["status"], "resolution_note": row["resolution_note"], "idempotent_skip": True},
            )
        conn.execute(
            """
            UPDATE works_engineering_queue
            SET status = ?, resolution_note = ?, instrument_id = COALESCE(?, instrument_id),
                target_node_ids_json = ?, discriminator_eval_report_json = ?, updated_at = ?
            WHERE ticket_id = ?
            """,
            (
                res_u,
                note,
                eff_inst_id,
                json.dumps(eff_targets, ensure_ascii=False),
                json.dumps(disc_report, ensure_ascii=False) if disc_report is not None else (row["discriminator_eval_report_json"] if "discriminator_eval_report_json" in row.keys() else None),
                now,
                tid,
            ),
        )
        # 一次性判别器防熵增：DISCRIMINATOR 工单结案即自动退役关联的专属 PROBE 仪器（不误退 ENV / VERDICT / ALL 通用仪器）
        retired_discriminator = False
        if (
            str(row["ticket_type"]).upper() == "DISCRIMINATOR"
            and res_u == "RESOLVED"
            and eff_inst_id
        ):
            cur_ret = conn.execute(
                """
                UPDATE instruments SET is_active = 0, updated_at = ?
                WHERE instrument_id = ? AND is_active = 1
                  AND question_id != 'ALL' AND instrument_role IN ('PROBE', 'VERDICT')
                """,
                (now, eff_inst_id),
            )
            retired_discriminator = int(cur_ret.rowcount or 0) > 0

    return build_tool_receipt(
        conn=conn,
        tool_name="resolve_works_ticket",
        question_id=str(row["question_id"]),
        next_step_guidance=f"工单 {tid} ({row['ticket_type']}) 已结案（{res_u}）"
        + (
            f"，已完成对 {len(disc_report.get('results') or [])} 个冻结节点的判别直测对比"
            + ("，并已自动退役该一次性判别器（手册仍可凭 INST:<id> 溯源）。" if retired_discriminator else "。")
            if disc_report and disc_report.get("executed")
            else "。"
        ),
        data={
            "ticket_id": tid,
            "ticket_type": str(row["ticket_type"]),
            "question_id": str(row["question_id"]),
            "status": res_u,
            "resolution": res_u,
            "resolution_note": note,
            "discriminator_eval_report": disc_report,
            "discriminator_retired": retired_discriminator,
        },
    )


def tool_submit_works_ticket(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    question_id: str = "ALL",
    ticket_type: str = "PAIN_POINT",
    description: str = "",
    instrument_id: str | None = None,
    target_node_ids: list[str] | None = None,
) -> dict[str, Any]:
    """全院共享的工造司报修/公共工具需求入口（内置同键 OPEN 幂等合并、单会话限 2 单与全院队列软上限防洪阀）。"""
    enforce_role_tool_permission(conn, caller_role, "submit_works_ticket", session_id=session_id)
    from .control_plane.lifecycle_ops import submit_works_ticket

    res = submit_works_ticket(
        conn,
        question_id=question_id,
        ticket_type=ticket_type,
        instrument_id=instrument_id,
        description=description,
        source=f"role:{caller_role}",
        reporter_session_id=str(session_id or ""),
        target_node_ids=target_node_ids,
    )
    msg = (
        f"同类工单 {res['ticket_id']} 正在由工造司处理中，已将你的补充说明合并附入（累计 {res.get('report_count', 1)} 条），请耐心等待，无需重复刷单。"
        if res.get("deduplicated")
        else f"工单 {res['ticket_id']} ({res['ticket_type']}) 已进入工造司队列等待处理，请耐心等待并继续推进当前任务。"
    )
    return build_tool_receipt(
        conn=conn,
        tool_name="submit_works_ticket",
        question_id=str(res["question_id"]),
        next_step_guidance=msg,
        data=res,
    )
