"""GreatWall Agent v0.4 SQLite WAL 持久化底座薄门面与公共辅助。

底层枚举、纯净 v0.4 表结构与净室迁移位于 `mcp_server/db/`，连接与单写者锁位于 `db_runtime.py`。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import (  # noqa: F401
    ALLOWED_ADAPTER_TYPES,
    ALLOWED_AUTHORITY_LEVELS,
    ALLOWED_AUTONOMY_MODES,
    ALLOWED_BRANCH_KINDS,
    ALLOWED_CANDIDATE_TIERS,
    ALLOWED_CLAIMED_EDGE_TYPES,
    ALLOWED_COMPANION_MODES,
    ALLOWED_COMPLIANCE_STAGES,
    ALLOWED_COMPLIANCE_STATUSES,
    ALLOWED_DEAD_END_CATEGORIES,
    ALLOWED_DELIVERY_MODES,
    ALLOWED_ENTRY_TIERS,
    ALLOWED_EVIDENCE_GRADES,
    ALLOWED_FACT_EDGE_TYPES,
    ALLOWED_FINAL_VERDICTS,
    ALLOWED_FORK_MODES,
    ALLOWED_GOAL_COVERAGES,
    ALLOWED_INSTRUMENT_ROLES,
    ALLOWED_INSTRUMENT_STATUSES,
    ALLOWED_INSTRUMENT_TIERS,
    ALLOWED_INTERVENTION_ACTIONS,
    ALLOWED_INTERVENTION_ACTORS,
    ALLOWED_L2_CATEGORIES,
    ALLOWED_L3_ENTRY_KINDS,
    ALLOWED_LEAD_KINDS,
    ALLOWED_LEAD_SOURCES,
    ALLOWED_LEAD_STATUSES,
    ALLOWED_LEMMA_GAP_SOURCES,
    ALLOWED_LEMMA_GAP_STATUSES,
    ALLOWED_LIBRARY_DETAIL_LEVELS,
    ALLOWED_METRIC_DIRECTIONS,
    ALLOWED_MODERATE_DECISIONS,
    ALLOWED_NODE_CONTROL_STATES,
    ALLOWED_NODE_STATUSES,
    ALLOWED_OBS_STATUSES,
    ALLOWED_PROPOSAL_ACTIONS,
    ALLOWED_PROPOSAL_STATUSES,
    ALLOWED_PULL_LINEAGE_MODES,
    ALLOWED_READ_DEPTHS,
    ALLOWED_REVIEW_SOURCE_TYPES,
    ALLOWED_REVIEW_STATUSES,
    ALLOWED_RUNTIME_EFFECT_KINDS,
    ALLOWED_RUNTIME_EFFECT_STATUSES,
    ALLOWED_RUNTIME_EFFECT_TARGETS,
    ALLOWED_SOURCE_ORIGINS,
    ALLOWED_STAGE1_VERDICTS,
    ALLOWED_SUBPROBLEM_DESIRED_STATES,
    ALLOWED_SUBPROBLEM_DISPATCH_STATES,
    ALLOWED_SUPPORT_SCOPES,
    ALLOWED_SURVEY_KINDS,
    ALLOWED_SURVEY_OUTCOMES,
    ALLOWED_SURVEY_STATUSES,
    ALLOWED_TICKET_RESOLUTIONS,
    ALLOWED_TOOL_KINDS,
    ALLOWED_TOPIC_SURVEY_REQUEST_STATUSES,
    ALLOWED_TREE_NEXT_ACTIONS,
    ALLOWED_TRIAGE_ACTIONS,
    ALLOWED_TRIAGE_LEVELS,
    ALLOWED_TRIAGE_VERDICTS,
    ALLOWED_VERDICT_3STATE,
    ALLOWED_VERDICTS,
    ALLOWED_VERIFY_VERDICTS,
    ALLOWED_WAVE_STATUSES,
    ALLOWED_WAVE_VERDICT_ACTIONS,
    ALLOWED_WORKS_TICKET_TYPES,
    BASE_SCHEMA_SQL,
    CORE_ERROR_CODES,
    ERR_AUTH,
    ERR_CONFLICT,
    ERR_EXECUTION,
    ERR_HUMAN_STOP_NOT_RECORDED,
    ERR_INVALID_INPUT,
    ERR_INVARIANT,
    ERR_LOCKED,
    ERR_MISSING_MODEL_BINDING,
    ERR_NOT_FOUND,
    ERR_STALE_EPOCH,
    ERR_STORAGE,
    SCHEMA_SQL,
    SEALED_HANDOFF_TRIGGER_SQL,
    V03_SCHEMA_SQL,
    FailClosedError,
    init_database_schema,
)
from .db_runtime import (  # noqa: F401
    open_ro_connection,
    open_rw_connection_with_init,
    reset_initialized_db_cache,
    ro_consistent_tx,
    rw_immediate_tx,
)

_FTS5_META_RE = re.compile(r"[:*(){}^+\-.,;!?/\\|=<>&~@#$%\[\]\"']+")
_FTS5_RESERVED_WORDS = frozenset({"AND", "OR", "NOT", "NEAR"})


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def reject_null_bytes(value: Any, field_name: str = "input") -> None:
    if isinstance(value, str) and "\x00" in value:
        raise FailClosedError(ERR_INVALID_INPUT, f"{field_name} 包含非法空字节 \\x00")


def compute_workspace_hash(workspace_root: str) -> str:
    norm = os.path.realpath(workspace_root or os.getcwd())
    if os.name == "nt":
        norm = norm.lower()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def resolve_storage_paths(workspace_root: str = "", *, create_dirs: bool = True) -> dict[str, Path]:
    """解析并按需准备 `$PLUGIN_DATA/workspaces/<ws_hash>/` 全套物理隔离受控目录。"""
    base_data = (
        os.environ.get("GREATWALL_PLUGIN_DATA_DIR")
        or os.environ.get("PLUGIN_DATA")
        or os.environ.get("GREATWALL_DATA_DIR")
        or str(Path(os.environ.get("DSH_HOME") or (Path.home() / ".dsh")) / "greatwall-v6up")
    )
    ws_hash = compute_workspace_hash(workspace_root)
    data_dir = Path(os.path.realpath(base_data)) / "workspaces" / ws_hash
    eval_artifacts_dir = data_dir / "eval_artifacts"
    job_inputs_dir = data_dir / "job_inputs"
    snapshots_dir = data_dir / "snapshots"
    hidden_calibrations_dir = data_dir / "_hidden_calibrations"
    blind_sandboxes_dir = data_dir / "blind_sandboxes"
    instrument_snapshots_dir = data_dir / "instrument_snapshots"
    skills_dir = data_dir / "skills"
    ruling_revisions_dir = data_dir / "ruling_revisions"
    frozen_deliveries_dir = data_dir / "frozen_deliveries"
    library_capsules_dir = data_dir / "library_capsules"
    conference_sandboxes_dir = data_dir / "conference_sandboxes"

    if create_dirs:
        for d in (
            data_dir,
            eval_artifacts_dir,
            job_inputs_dir,
            snapshots_dir,
            hidden_calibrations_dir,
            blind_sandboxes_dir,
            instrument_snapshots_dir,
            skills_dir,
            ruling_revisions_dir,
            frozen_deliveries_dir,
            library_capsules_dir,
            conference_sandboxes_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    return {
        "data_dir": data_dir,
        "db_path": data_dir / "greatwall.db",
        "instance_lock_path": data_dir / "host.lock",
        "eval_artifacts_dir": eval_artifacts_dir,
        "job_inputs_dir": job_inputs_dir,
        "snapshots_dir": snapshots_dir,
        "hidden_calibrations_dir": hidden_calibrations_dir,
        "blind_sandboxes_dir": blind_sandboxes_dir,
        "instrument_snapshots_dir": instrument_snapshots_dir,
        "skills_ledger_path": skills_dir / "SKILL_LEDGER.json",
        "ruling_revisions_dir": ruling_revisions_dir,
        "frozen_deliveries_dir": frozen_deliveries_dir,
        "library_capsules_dir": library_capsules_dir,
        "conference_sandboxes_dir": conference_sandboxes_dir,
    }


def open_rw_connection(db_path: str | Path, *, init_schema: bool = True, force_init: bool = False) -> sqlite3.Connection:
    return open_rw_connection_with_init(
        db_path,
        init_fn=init_database_schema,
        init_schema=init_schema,
        force_init=force_init,
    )


def sanitize_fts5_query(raw_query: str) -> str:
    """兼容辅助函数：净化中英文混合与标点查询词。"""
    cleaned = _FTS5_META_RE.sub(" ", str(raw_query or "")).strip()
    if not cleaned:
        return ""
    tokens: list[str] = []
    for tok in cleaned.split():
        if not tok or tok.upper() in _FTS5_RESERVED_WORDS:
            continue
        safe = tok.replace('"', "")
        if safe:
            tokens.append(f'"{safe}"')
    return " OR ".join(tokens)


def score_multitoken_match(raw_query: str, *fields: Any) -> int:
    """中英与数学公式通用多词子串相关性打分（零第三方依赖，首字段权重最高）。

    - 支持 1 字/2 字/多字中文、英文词根与数学符号（如 `2n+1`、`(n+1)^2`）原样匹配；
    - 完整短语命中加权最高，其次按命中词数叠加（标题等靠前字段权重更高）；
    - 无命中返回 0；空查询返回 1（全量通过）。
    """
    q = str(raw_query or "").strip().lower()
    if not q:
        return 1
    tokens = [t for t in re.split(r"[\s,，;；、/|]+", q) if t]
    if not tokens:
        return 1
    norm_fields = [str(f or "").lower() for f in fields]
    joined = " ".join(norm_fields)
    score = 0
    if q in joined:
        score += 20
    matched_tokens = 0
    for tok in tokens:
        best_w = 0
        for idx, text in enumerate(norm_fields):
            if tok in text:
                w = 6 if idx == 0 else (3 if idx == 1 else 2)
                if w > best_w:
                    best_w = w
        if best_w > 0:
            matched_tokens += 1
            score += best_w
    if matched_tokens == 0:
        return 0
    if matched_tokens == len(tokens) and len(tokens) > 1:
        score += 10
    return score


def propagate_dependency_recheck(conn: sqlite3.Connection, revoked_ids: list[str]) -> dict[str, list[str]]:
    """仅沿 Stage 2 显式认证的 `REQUIRED_PREMISE` 边精准传播依赖重审；`MOTIVATING_REF` 绝不连坐。"""
    raw_list = [revoked_ids] if isinstance(revoked_ids, str) else list(revoked_ids or [])
    clean_ids = [str(x).strip() for x in raw_list if str(x).strip()]
    if not clean_ids:
        return {
            "recheck_triggered_entries": [],
            "premise_revoked_branches": [],
            "motivating_or_independent_unaffected": [],
        }

    placeholders = ",".join("?" for _ in clean_ids)
    edges = conn.execute(
        f"""
        SELECT source_id, target_id, edge_type
        FROM epistemic_edges
        WHERE edge_track = 'CLAIM_DECLARED' AND target_id IN ({placeholders})
        """,
        tuple(clean_ids),
    ).fetchall()

    recheck_entries: set[str] = set()
    unaffected: set[str] = set()
    for e in edges:
        src = str(e["source_id"])
        if str(e["edge_type"]) == "REQUIRED_PREMISE":
            recheck_entries.add(src)
        else:
            unaffected.add(src)

    if recheck_entries:
        ph = ",".join("?" for _ in recheck_entries)
        conn.execute(
            f"UPDATE internal_research_ledger SET recheck_required = 1 WHERE entry_id IN ({ph})",
            tuple(sorted(recheck_entries)),
        )

    revoked_set = set(clean_ids)
    revoked_branches: set[str] = set()
    rows = conn.execute(
        "SELECT node_id, branch_id, requires_json FROM lineage_nodes WHERE node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')"
    ).fetchall()
    for r in rows:
        reqs = json.loads(r["requires_json"] or "[]")
        if any(str(req) in revoked_set for req in reqs):
            conn.execute("UPDATE lineage_nodes SET premise_revoked = 1 WHERE node_id = ?", (r["node_id"],))
            revoked_branches.add(str(r["branch_id"]))

    return {
        "recheck_triggered_entries": sorted(recheck_entries),
        "premise_revoked_branches": sorted(revoked_branches),
        "motivating_or_independent_unaffected": sorted(unaffected - recheck_entries),
    }
