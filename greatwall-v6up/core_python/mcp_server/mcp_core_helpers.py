"""长城 V6-Up (v3.0) MCP 公共核心辅助：配置加载、32 窄工具 RBAC、统一 JSON 回执、时钟信号与夜科学题库解析。"""

from __future__ import annotations

import json
import os
import random
import re
import sqlite3
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from .db_schema import (
    ALLOWED_CLAIMED_EDGE_TYPES,
    ALLOWED_FACT_EDGE_TYPES,
    ERR_AUTH,
    ERR_INVALID_INPUT,
    FailClosedError,
    reject_null_bytes,
    rw_immediate_tx,
    utc_now_iso,
)
from .tool_registry import (
    ALL_31_TOOL_NAMES,
    ALL_TOOL_NAMES,
    ALLOWED_TOOLS_BY_ROLE,
)

_SQL_WRITE_FORBIDDEN_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|PRAGMA|VACUUM|REINDEX)\b",
    re.IGNORECASE,
)


def core_python_root() -> Path:
    return Path(__file__).resolve().parent.parent


@lru_cache(maxsize=2)
def load_raw_config() -> dict[str, Any]:
    cfg_path = core_python_root() / "config.json"
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def load_runtime_config() -> dict[str, Any]:
    """返回扁平化合并的运行时配置（同时兼容两段嵌套结构）。"""
    raw = load_raw_config()
    flat: dict[str, Any] = {}
    for section in ("session_context_clock", "orchestration_and_eval"):
        sub = raw.get(section)
        if isinstance(sub, dict):
            flat.update(sub)
    configured_cap = os.environ.get("GREATWALL_CONTEXT_WINDOW_CAP")
    if configured_cap is not None:
        flat["context_window_cap_tokens"] = int(configured_cap)
    flat["_raw"] = raw
    return flat


@lru_cache(maxsize=1)
def load_holiday_prompts() -> list[dict[str, Any]]:
    """解析 `core_python/prompts/holiday_prompts.yaml`（纯标准库解析，零 PyYAML 依赖）。"""
    yaml_path = core_python_root() / "prompts" / "holiday_prompts.yaml"
    if not yaml_path.is_file():
        return []
    items: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for raw_line in yaml_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line == "prompts:":
            continue
        m_id = re.match(r"^-\s+id:\s*(\d+)\s*$", line)
        if m_id:
            if cur is not None:
                items.append(cur)
            cur = {"id": int(m_id.group(1)), "scope": "holiday_52", "text": ""}
            continue
        if cur is None:
            continue
        m_scope = re.match(r"^scope:\s*(\S+)\s*$", line)
        if m_scope:
            cur["scope"] = m_scope.group(1)
            continue
        m_text = re.match(r'^text:\s*"(.*)"\s*$', line)
        if m_text:
            cur["text"] = m_text.group(1).replace('\\"', '"')
    if cur is not None:
        items.append(cur)
    return items


def _parse_yaml_scalar(raw: str) -> str:
    """把带引号或裸标量的 YAML 值统一还原为字符串（纯标准库，零 PyYAML 依赖）。"""
    item = str(raw or "").strip()
    if len(item) >= 2 and item[0] == item[-1] and item[0] in ("'", '"'):
        try:
            return str(json.loads(item)) if item[0] == '"' else item[1:-1].replace("''", "'")
        except Exception:
            return item[1:-1]
    return item


@lru_cache(maxsize=1)
def load_meta_reflection_categories() -> dict[str, str]:
    """加载 meta_reflection_categories.yaml（优先 yaml.safe_load，零依赖降级完整支持 `|` / `>` 多行块标量）。"""
    resource = core_python_root() / "prompts" / "meta_reflection_categories.yaml"
    if not resource.is_file():
        return {}
    raw_text = resource.read_text(encoding="utf-8")

    # 1. 优先使用标准 PyYAML，彻底避免手写解析器偏离标准 YAML 语法
    try:
        import yaml  # type: ignore

        loaded = yaml.safe_load(raw_text)
        if isinstance(loaded, dict):
            mapping = loaded.get("categories") or loaded.get("lenses") or loaded.get("dimensions") or loaded
            if isinstance(mapping, dict):
                out = {
                    str(k).strip(): str(v).strip()
                    for k, v in mapping.items()
                    if str(k).strip() and isinstance(v, str) and str(v).strip()
                }
                if out:
                    return out
    except Exception:
        pass

    # 2. 零第三方依赖降级：精准支持映射 + 标准 YAML 块标量（| / |- / |+ / > / >- / >+）
    items: dict[str, str] = {}
    lines = raw_text.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        raw_line = lines[i]
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or stripped in ("categories:", "lenses:", "dimensions:"):
            i += 1
            continue
        m_pair = re.match(r"^(\s*)([A-Za-z0-9_]+)\s*:\s*(.*)$", raw_line)
        if not m_pair:
            i += 1
            continue
        key_indent = len(m_pair.group(1))
        key = m_pair.group(2).strip()
        val_raw = m_pair.group(3).strip()
        if val_raw in ("|", "|-", "|+", ">", ">-", ">+"):
            is_folded = val_raw.startswith(">")
            block_lines: list[str] = []
            block_indent: int | None = None
            i += 1
            while i < n:
                cur = lines[i]
                if not cur.strip():
                    block_lines.append("")
                    i += 1
                    continue
                cur_indent = len(cur) - len(cur.lstrip(" "))
                if cur_indent <= key_indent:
                    break
                if block_indent is None:
                    block_indent = cur_indent
                block_lines.append(cur[min(cur_indent, block_indent):])
                i += 1
            text = ("\n".join(block_lines) if not is_folded else " ".join(ln.strip() for ln in block_lines)).strip()
            if key and text:
                items[key] = text
            continue
        val = _parse_yaml_scalar(val_raw)
        if key and val:
            items[key] = val
        i += 1
    return items


def sample_expert_lenses(count: int = 2) -> list[dict[str, str]]:
    """从外部专家反思题库随机抽取 count 道不同维度的镜头题（SystemRandom 防可预测）。"""
    cats = load_meta_reflection_categories()
    keys = sorted(cats)
    if not keys:
        return []
    want = max(1, min(int(count or 2), len(keys)))
    picked = random.SystemRandom().sample(keys, want)
    return [{"category": k, "lens_md": cats[k]} for k in picked]


def next_prefixed_id(conn: sqlite3.Connection, table: str, id_col: str, prefix: str, width: int = 3) -> str:
    """基于现有最大数字后缀生成单调递增人类可读 ID（如 Obs-001, L3-001, rev_001）。"""
    rows = conn.execute(f"SELECT {id_col} FROM {table} WHERE {id_col} LIKE ?", (f"{prefix}%",)).fetchall()
    max_num = 0
    for r in rows:
        val = str(r[id_col] or "")
        tail = val[len(prefix):]
        if tail.isdigit():
            max_num = max(max_num, int(tail))
    return f"{prefix}{max_num + 1:0{width}d}"


def enforce_role_tool_permission(
    conn: sqlite3.Connection,
    caller_role: str,
    tool_name: str,
    *,
    session_id: str = "",
    node_id: str = "",
) -> None:
    """服务端强 RBAC 白名单校验：越权调工具立刻拒绝。"""
    role = str(caller_role or "").strip()
    allowed = ALLOWED_TOOLS_BY_ROLE.get(role, frozenset())
    if tool_name not in allowed:
        raise FailClosedError(
            ERR_AUTH,
            f"RBAC 越权拦截：角色 {role!r} 无权调用工具 {tool_name!r}（仅授权 {sorted(allowed)}）",
        )
    if session_id:
        reject_null_bytes(session_id, "session_id")
    if node_id:
        reject_null_bytes(node_id, "node_id")


def record_fact_edge(
    conn: sqlite3.Connection,
    *,
    source_id: str,
    target_id: str,
    edge_type: str,
    edge_track: str = "FACT_LOG",
    session_id: str = "",
    metadata: dict[str, Any] | None = None,
) -> str:
    """写入 `epistemic_edges` 边（默认 `FACT_LOG` 事实边，或显式 `CLAIM_DECLARED` 声明边如 `INTRA_TREE_MERGE`）。"""
    track = str(edge_track or "FACT_LOG").strip().upper()
    if track == "CLAIM_DECLARED":
        et = str(edge_type or "MOTIVATING_REF").strip().upper()
        if et not in ALLOWED_CLAIMED_EDGE_TYPES:
            et = "MOTIVATING_REF"
    else:
        track = "FACT_LOG"
        et = str(edge_type or "USED_TOOL").strip().upper()
        if et not in ALLOWED_FACT_EDGE_TYPES:
            et = "USED_TOOL"
    eid_prefix = "ce" if track == "CLAIM_DECLARED" else "fe"
    eid = f"{eid_prefix}_{uuid.uuid4().hex[:12]}"
    conn.execute(
        """
        INSERT INTO epistemic_edges(edge_id, source_id, target_id, edge_track, edge_type, session_id, metadata_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (eid, str(source_id), str(target_id), track, et, str(session_id or ""), json.dumps(metadata or {}, ensure_ascii=False), utc_now_iso()),
    )
    return eid


def record_declared_refs(
    conn: sqlite3.Connection,
    *,
    source_id: str,
    declared_refs: list[str] | None,
    session_id: str = "",
    default_edge_type: str = "MOTIVATING_REF",
) -> list[str]:
    """将作者声明引用写入 `epistemic_edges(CLAIM_DECLARED)`，v3.0 默认 `MOTIVATING_REF`（不触发连坐撤回）。"""
    if declared_refs is None:
        return []
    if not isinstance(declared_refs, list):
        raise FailClosedError(ERR_INVALID_INPUT, "declared_refs 必须为字符串数组 list[str]")
    et = str(default_edge_type or "MOTIVATING_REF").strip().upper()
    if et not in ALLOWED_CLAIMED_EDGE_TYPES:
        et = "MOTIVATING_REF"
    recorded: list[str] = []
    now = utc_now_iso()
    for item in declared_refs:
        if not isinstance(item, str):
            raise FailClosedError(ERR_INVALID_INPUT, f"declared_refs 包含非法元素类型: {type(item).__name__}")
        ref = item.strip()
        if not ref:
            raise FailClosedError(ERR_INVALID_INPUT, "declared_refs 不得包含空字符串")
        eid = f"ce_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO epistemic_edges(edge_id, source_id, target_id, edge_track, edge_type, session_id, metadata_json, created_at)
            VALUES (?, ?, ?, 'CLAIM_DECLARED', ?, ?, '{}', ?)
            """,
            (eid, str(source_id), ref, et, str(session_id or ""), now),
        )
        recorded.append(ref)
    return recorded


def resolve_effective_context_window(
    conn: sqlite3.Connection | None = None,
    *,
    node_window: int | None = None,
    explicit_window: int | None = None,
    cfg: dict[str, Any] | None = None,
) -> int:
    """解析节点有效上下文窗口 W = min(360,000, model_physical_window)（显式传入 > 节点实测窗口 > Parse0 合同窗口 > cap 360,000）。"""
    c = cfg or load_runtime_config()
    cap = max(1, int(c.get("context_window_cap_tokens", c.get("context_window_tokens", 360000))))
    for cand in (explicit_window, node_window):
        if cand is not None:
            try:
                iv = int(cand)
                if iv > 0:
                    return min(cap, iv)
            except (TypeError, ValueError):
                pass
    if conn is not None:
        try:
            p0 = conn.execute(
                "SELECT total_budget_json, model_routing_json FROM parse0_contract WHERE contract_id = 'active'"
            ).fetchone()
            if p0:
                best: int | None = None
                if p0["total_budget_json"]:
                    tb = json.loads(p0["total_budget_json"] or "{}")
                    if isinstance(tb, dict):
                        raw_w = tb.get("effective_context_window") or tb.get("context_window_tokens")
                        if raw_w and int(raw_w) > 0:
                            best = int(raw_w)
                if "model_routing_json" in p0.keys() and p0["model_routing_json"]:
                    mr = json.loads(p0["model_routing_json"] or "{}")
                    ws_cap = ((mr.get("window_safety") or {}) if isinstance(mr, dict) else {}).get("default_cap_tokens")
                    if ws_cap and int(ws_cap) > 0:
                        best = min(best, int(ws_cap)) if best is not None else int(ws_cap)
                if best is not None and best > 0:
                    return min(cap, best)
        except Exception:
            pass
    return cap


def compute_clock_signal(
    pressure_tokens: int,
    first_reflection_unlocked: int,
    cfg: dict[str, Any] | None = None,
    *,
    effective_context_window: int | None = None,
    context_window_tokens: int | None = None,
) -> dict[str, Any]:
    """基于节点真实有效上下文窗口 W = min(360,000, model_window) 计算回合间隙信号（v3.0 彻底废除 `eval_count >= 1` 前置门槛）。"""
    c = cfg or load_runtime_config()
    cap = max(1, int(c.get("context_window_cap_tokens", c.get("context_window_tokens", 360000))))
    raw_win = effective_context_window if effective_context_window is not None else context_window_tokens
    window = min(cap, int(raw_win)) if raw_win and int(raw_win) > 0 else cap
    reflect_pct = float(c.get("context_reflect_hint_pct", 0.37))
    handoff_pct = float(c.get("context_handoff_pct", 0.85))
    pct = float(pressure_tokens) / float(max(1, window))

    trigger = None
    if pct >= handoff_pct:
        trigger = "HANDOFF_SEAL"
    elif pct >= reflect_pct and int(first_reflection_unlocked or 0) == 0:
        trigger = "REFLECT_37"

    return {
        "pressure_tokens": int(pressure_tokens),
        "effective_context_window": window,
        "pressure_pct": round(pct, 4),
        "first_reflection_unlocked": int(first_reflection_unlocked or 0),
        "trigger": trigger,
    }


def _resolve_clock_band(pct: float, *, reflect_pct: float, holiday_pct: float, handoff_pct: float, unlocked: int) -> str:
    """将上下文压力映射为粗粒度节律相位，避免精确小数剩余量诱导探索者在 84.x% 空转。"""
    if pct >= handoff_pct - 0.09:
        return "NEAR_HANDOFF"
    if pct >= holiday_pct and unlocked:
        return "POST_HOLIDAY"
    if unlocked:
        return "PRE_HOLIDAY" if pct >= holiday_pct - 0.07 else "POST_REFLECT"
    return "PRE_REFLECT" if pct >= reflect_pct - 0.07 else "EARLY"


def build_state_snapshot(conn: sqlite3.Connection, *, node_id: str = "", question_id: str = "") -> dict[str, Any]:
    cfg = load_runtime_config()
    reflect_pct = float(cfg.get("context_reflect_hint_pct", 0.37))
    holiday_pct = float(cfg.get("context_holiday_pct", 0.62))
    handoff_pct = float(cfg.get("context_handoff_pct", 0.85))
    if node_id:
        row = conn.execute(
            "SELECT question_id, branch_id, node_id, node_status, pressure_tokens, effective_context_window, first_reflection_unlocked FROM lineage_nodes WHERE node_id = ?",
            (node_id,),
        ).fetchone()
        if row is not None:
            pt = int(row["pressure_tokens"] or 0)
            window = resolve_effective_context_window(conn, node_window=row["effective_context_window"], cfg=cfg)
            pct = pt / float(max(1, window))
            unlocked = int(row["first_reflection_unlocked"] or 0)
            return {
                "question_id": str(row["question_id"]),
                "branch_id": str(row["branch_id"]),
                "node_id": str(row["node_id"]),
                "node_status": str(row["node_status"]),
                "pressure_tokens": pt,
                "effective_context_window": window,
                "pressure_pct": round(pct, 2),
                "handoff_pct": round(handoff_pct, 2),
                "clock_band": _resolve_clock_band(
                    pct,
                    reflect_pct=reflect_pct,
                    holiday_pct=holiday_pct,
                    handoff_pct=handoff_pct,
                    unlocked=unlocked,
                ),
                "first_reflection_unlocked": unlocked,
            }
    window = resolve_effective_context_window(conn, cfg=cfg)
    return {
        "question_id": str(question_id or "ALL"),
        "branch_id": "",
        "node_id": str(node_id or ""),
        "node_status": "",
        "pressure_tokens": 0,
        "effective_context_window": window,
        "pressure_pct": 0.0,
        "handoff_pct": round(handoff_pct, 2),
        "clock_band": "EARLY",
        "first_reflection_unlocked": 0,
    }


def load_subproblem_constitution(
    conn: sqlite3.Connection,
    question_id: str = "ALL",
    *,
    max_goal_chars: int = 4000,
    max_ruling_chars: int = 2400,
) -> dict[str, Any]:
    """单一数据源读取子题最高宪法（question_goal_md + latest_ruling_summary_md），面向全院 9 角色统一供给。"""
    qid = str(question_id or "ALL").strip() or "ALL"
    p0 = conn.execute(
        "SELECT goal_and_completion_md, latest_ruling_summary_md, latest_spec_revision FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    ruling_md = str(p0["latest_ruling_summary_md"] or "").strip() if p0 is not None else ""
    global_goal = str(p0["goal_and_completion_md"] or "").strip() if p0 is not None else ""
    active_rev = int(p0["latest_spec_revision"] or 0) if p0 is not None else 0

    goal_md = ""
    if qid.upper() != "ALL":
        sub = conn.execute(
            "SELECT question_goal_md, active_spec_revision FROM subproblem_runtime_state WHERE question_id = ?",
            (qid,),
        ).fetchone()
        if sub is not None:
            goal_md = str(sub["question_goal_md"] or "").strip()
            if sub["active_spec_revision"] is not None:
                active_rev = max(active_rev, int(sub["active_spec_revision"] or 0))
        if not goal_md:
            goal_md = global_goal
    else:
        rows = conn.execute(
            "SELECT question_id, question_goal_md FROM subproblem_runtime_state ORDER BY question_id ASC"
        ).fetchall()
        blocks = [
            f"### {r['question_id']}\n{str(r['question_goal_md'] or '').strip()}"
            for r in rows
            if str(r["question_goal_md"] or "").strip()
        ]
        goal_md = "\n\n".join(blocks) if blocks else global_goal

    if max_goal_chars > 0 and len(goal_md) > max_goal_chars:
        goal_md = goal_md[: max_goal_chars - 1] + "…"
    if max_ruling_chars > 0 and len(ruling_md) > max_ruling_chars:
        ruling_md = ruling_md[: max_ruling_chars - 1] + "…"

    return {
        "question_id": qid,
        "active_spec_revision": active_rev,
        "question_goal_md": goal_md,
        "latest_ruling_summary_md": ruling_md,
    }


def build_tool_receipt(
    *,
    conn: sqlite3.Connection,
    tool_name: str,
    question_id: str = "ALL",
    node_id: str = "",
    next_step_guidance: str = "",
    data: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """统一 31 工具标准 JSON 回执外壳（对齐 agent_kb/05 §0.1 与 09 §5.1）。"""
    guidance = next_step_guidance.strip()
    if guidance and not guidance.startswith("[JIT-Guidance]"):
        guidance = f"[JIT-Guidance] {guidance}"
    return {
        "ok": True,
        "tool": tool_name,
        "state_snapshot": build_state_snapshot(conn, node_id=node_id, question_id=question_id),
        "data": data if data is not None else {},
        "warnings": list(warnings or []),
        "next_step_guidance": guidance,
    }
