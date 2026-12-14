"""多模型异构路由策略校验、持久化与节点模型绑定上下文查询（v0.4.3-alpha.7）。

支持在 Parse 0 立项声明与运行途中通过 `chief_operate(operation='set_model_routing')` 随时热更新，
为 JS 会话宿主 `model_routing.js` 提供跨会话/跨重启动态异构上下文（探索者、父代、兄弟、作者模型）。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any, Callable

from ..db.enums import ALLOWED_MODEL_ROUTING_STRATEGIES
from ..db_schema import ERR_INVALID_INPUT, ERR_NOT_FOUND, FailClosedError, rw_immediate_tx, utc_now_iso

_ALLOWED_ROUTING_ROLES = frozenset(
    {
        "gw_chief",
        "works_engineer",
        "explorer",
        "lineage_companion",
        "external_surveyor",
        "library_chronicler",
        "library_verifier",
        "conference_chair",
    }
)


def validate_model_routing_policy(raw: Any) -> dict[str, Any]:
    """校验并规范化多模型异构路由策略（支持空对象清空为默认回退模式）。"""
    if raw is None or raw == {}:
        return {}
    if not isinstance(raw, dict):
        raise FailClosedError(ERR_INVALID_INPUT, "model_routing_policy 必须为 JSON 对象")

    out: dict[str, Any] = {}
    out["enabled"] = bool(raw.get("enabled", True))
    default_strategy = str(raw.get("default_strategy") or "FIXED_BY_ROLE").strip().upper()
    if default_strategy not in ALLOWED_MODEL_ROUTING_STRATEGIES:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 default_strategy={default_strategy!r}，仅允许 {sorted(ALLOWED_MODEL_ROUTING_STRATEGIES)}",
        )
    out["default_strategy"] = default_strategy

    if raw.get("seed") is not None:
        out["seed"] = str(raw.get("seed"))

    raw_pool = raw.get("model_pool")
    clean_pool: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    if raw_pool is not None:
        if not isinstance(raw_pool, list):
            raise FailClosedError(ERR_INVALID_INPUT, "model_routing_policy.model_pool 必须为列表")
        for idx, item in enumerate(raw_pool):
            if not isinstance(item, dict):
                raise FailClosedError(ERR_INVALID_INPUT, f"model_pool[{idx}] 必须为对象")
            prov = str(item.get("provider") or item.get("harness") or "").strip()
            mod = str(item.get("model") or "").strip()
            if not prov or not mod:
                raise FailClosedError(ERR_INVALID_INPUT, f"model_pool[{idx}] 缺少必填字段 provider/harness 或 model")
            mid = str(item.get("id") or f"{prov}/{mod}").strip()
            if mid in seen_ids:
                raise FailClosedError(ERR_INVALID_INPUT, f"model_pool 存在重复模型标识 id={mid!r}")
            seen_ids.add(mid)
            weight_raw = item.get("weight", 1.0)
            try:
                weight = float(weight_raw)
            except (TypeError, ValueError) as exc:
                raise FailClosedError(ERR_INVALID_INPUT, f"model_pool[{idx}].weight 须为非负数") from exc
            if weight < 0:
                raise FailClosedError(ERR_INVALID_INPUT, f"model_pool[{idx}].weight 不可为负数")
            entry: dict[str, Any] = {
                "id": mid,
                "provider": prov,
                "model": mod,
                "weight": weight,
                "enabled": bool(item.get("enabled", True)),
            }
            if item.get("physical_window") is not None:
                try:
                    pw = int(item["physical_window"])
                except (TypeError, ValueError) as exc:
                    raise FailClosedError(ERR_INVALID_INPUT, f"model_pool[{idx}].physical_window 须为正整数") from exc
                if pw < 16000:
                    raise FailClosedError(ERR_INVALID_INPUT, f"model_pool[{idx}].physical_window 不得低于 16000")
                entry["physical_window"] = pw
            if item.get("reasoning_effort") or item.get("reasoningEffort"):
                entry["reasoning_effort"] = str(item.get("reasoning_effort") or item.get("reasoningEffort")).strip()
            if isinstance(item.get("tags"), list):
                entry["tags"] = [str(t).strip() for t in item["tags"] if str(t).strip()]
            clean_pool.append(entry)
    out["model_pool"] = clean_pool

    raw_roles = raw.get("role_policies")
    clean_roles: dict[str, dict[str, Any]] = {}
    if raw_roles is not None:
        if not isinstance(raw_roles, dict):
            raise FailClosedError(ERR_INVALID_INPUT, "model_routing_policy.role_policies 必须为对象")
        for role_name, rcfg in raw_roles.items():
            rk = str(role_name or "").strip()
            if rk not in _ALLOWED_ROUTING_ROLES:
                raise FailClosedError(ERR_INVALID_INPUT, f"role_policies 包含未知角色 {rk!r}")
            if not isinstance(rcfg, dict):
                raise FailClosedError(ERR_INVALID_INPUT, f"role_policies[{rk}] 必须为对象")
            r_strat = str(rcfg.get("strategy") or default_strategy).strip().upper()
            if r_strat not in ALLOWED_MODEL_ROUTING_STRATEGIES:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"role_policies[{rk}].strategy={r_strat!r} 非法，仅允许 {sorted(ALLOWED_MODEL_ROUTING_STRATEGIES)}",
                )
            rclean: dict[str, Any] = {"strategy": r_strat}
            if rcfg.get("model_id"):
                rclean["model_id"] = str(rcfg["model_id"]).strip()
            if rcfg.get("provider") and rcfg.get("model"):
                rclean["provider"] = str(rcfg["provider"]).strip()
                rclean["model"] = str(rcfg["model"]).strip()
            if isinstance(rcfg.get("pool_ids"), list):
                rclean["pool_ids"] = [str(x).strip() for x in rcfg["pool_ids"] if str(x).strip()]
            if isinstance(rcfg.get("required_tags"), list):
                rclean["required_tags"] = [str(x).strip() for x in rcfg["required_tags"] if str(x).strip()]
            if isinstance(rcfg.get("weights"), dict):
                wmap: dict[str, float] = {}
                for k, v in rcfg["weights"].items():
                    try:
                        fv = float(v)
                    except (TypeError, ValueError) as exc:
                        raise FailClosedError(ERR_INVALID_INPUT, f"role_policies[{rk}].weights[{k!r}] 须为数字") from exc
                    if fv < 0:
                        raise FailClosedError(ERR_INVALID_INPUT, f"role_policies[{rk}].weights[{k!r}] 不可为负")
                    wmap[str(k).strip()] = fv
                rclean["weights"] = wmap
            if isinstance(rcfg.get("conditions"), dict):
                rclean["conditions"] = {
                    str(ck): bool(cv)
                    for ck, cv in rcfg["conditions"].items()
                    if str(ck).strip()
                }
            if rcfg.get("reasoning_effort") or rcfg.get("reasoningEffort"):
                rclean["reasoning_effort"] = str(rcfg.get("reasoning_effort") or rcfg.get("reasoningEffort")).strip()
            clean_roles[rk] = rclean
    out["role_policies"] = clean_roles

    if isinstance(raw.get("window_safety"), dict):
        ws_in = raw["window_safety"]
        ws_out: dict[str, Any] = {}
        if ws_in.get("min_handoff_reserve_tokens") is not None:
            ws_out["min_handoff_reserve_tokens"] = max(4000, int(ws_in["min_handoff_reserve_tokens"]))
        if ws_in.get("default_cap_tokens") is not None:
            ws_out["default_cap_tokens"] = max(32000, int(ws_in["default_cap_tokens"]))
        if ws_out:
            out["window_safety"] = ws_out

    return out


def set_parse0_model_routing_policy(conn: sqlite3.Connection, policy: dict[str, Any]) -> dict[str, Any]:
    """热更新 parse0_contract.model_routing_json（对之后新启动的会话立即生效，不打断在途会话）。"""
    clean = validate_model_routing_policy(policy)
    p0 = conn.execute("SELECT contract_id FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    if p0 is None:
        raise FailClosedError(ERR_NOT_FOUND, "尚未初始化 Parse 0 契约，请先立项或随 Parse 0 一并传入 model_routing_policy")
    now = utc_now_iso()
    conn.execute(
        "UPDATE parse0_contract SET model_routing_json = ?, updated_at = ? WHERE contract_id = 'active'",
        (json.dumps(clean, ensure_ascii=False), now),
    )
    return clean


def _parse_json_dict(raw: Any) -> dict[str, Any]:
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, dict) else {}
    except Exception:
        return {}


def record_node_model_binding(
    conn: sqlite3.Connection,
    *,
    node_id: str,
    role: str,
    binding: dict[str, Any],
) -> dict[str, Any]:
    """将节点实际分配到的探索者/伴随模型持久化写入 lineage_nodes.assigned_model_json（跨重启与跨审稿官共享）。"""
    nid = str(node_id or "").strip()
    role_k = str(role or "").strip()
    if not nid or not role_k or not isinstance(binding, dict):
        return {"recorded": False}
    row = conn.execute("SELECT assigned_model_json FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
    if row is None:
        return {"recorded": False}
    cur = _parse_json_dict(row["assigned_model_json"])
    eff_win = int(binding.get("effectiveContextWindow") or binding.get("effective_context_window") or 0)
    cur[role_k] = {
        "model_id": str(binding.get("modelId") or binding.get("model_id") or ""),
        "provider": str(binding.get("provider") or binding.get("harness") or ""),
        "model": str(binding.get("model") or ""),
        "effective_context_window": eff_win,
        "routing_reason": str(binding.get("routingReason") or binding.get("routing_reason") or ""),
        "recorded_at": utc_now_iso(),
    }
    with rw_immediate_tx(conn):
        # 仅探索者绑定可刷新节点主时钟 effective_context_window，避免伴随/审稿官落库误改探索者上下文封顶
        if eff_win > 0 and role_k == "explorer":
            conn.execute(
                "UPDATE lineage_nodes SET assigned_model_json = ?, effective_context_window = ? WHERE node_id = ?",
                (json.dumps(cur, ensure_ascii=False), eff_win, nid),
            )
        else:
            conn.execute(
                "UPDATE lineage_nodes SET assigned_model_json = ? WHERE node_id = ?",
                (json.dumps(cur, ensure_ascii=False), nid),
            )
    return {"recorded": True, "node_id": nid, "assigned_model": cur}


def get_model_routing_context(
    conn: sqlite3.Connection,
    *,
    node_id: str = "",
    review_id: str = "",
    question_id: str = "",
) -> dict[str, Any]:
    """只读返回当前生效的异构模型路由策略，以及目标节点/审稿单关联的父代、兄弟、同节点探索者、作者模型上下文。"""
    p0 = conn.execute("SELECT model_routing_json FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    policy = _parse_json_dict(p0["model_routing_json"]) if (p0 is not None and "model_routing_json" in p0.keys()) else {}

    ctx: dict[str, Any] = {
        "policy": policy,
        "family_id": "",
        "node_explorer_model": None,
        "node_companion_model": None,
        "parent_explorer_model": None,
        "active_sibling_models": [],
        "family_primary_models": {},
        "review_author_model": None,
    }

    eff_qid = str(question_id or "").strip()
    nid = str(node_id or "").strip()
    if nid:
        nrow = conn.execute(
            "SELECT node_id, question_id, family_id, parent_node_id, assigned_model_json FROM lineage_nodes WHERE node_id = ?",
            (nid,),
        ).fetchone()
        if nrow is not None:
            fid = str(nrow["family_id"] or "")
            eff_qid = eff_qid or str(nrow["question_id"] or "")
            ctx["family_id"] = fid
            am = _parse_json_dict(nrow["assigned_model_json"])
            if isinstance(am.get("explorer"), dict):
                ctx["node_explorer_model"] = am["explorer"]
            if isinstance(am.get("lineage_companion"), dict):
                ctx["node_companion_model"] = am["lineage_companion"]
            pid = str(nrow["parent_node_id"] or "").strip()
            if pid:
                prow = conn.execute("SELECT assigned_model_json FROM lineage_nodes WHERE node_id = ?", (pid,)).fetchone()
                if prow is not None:
                    pam = _parse_json_dict(prow["assigned_model_json"])
                    if isinstance(pam.get("explorer"), dict):
                        ctx["parent_explorer_model"] = pam["explorer"]
            if fid:
                sibs = conn.execute(
                    """
                    SELECT assigned_model_json FROM lineage_nodes
                    WHERE family_id = ? AND node_id != ?
                      AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
                    """,
                    (fid, nid),
                ).fetchall()
                sib_models = []
                for sr in sibs:
                    sam = _parse_json_dict(sr["assigned_model_json"])
                    if isinstance(sam.get("explorer"), dict) and sam["explorer"].get("model"):
                        sib_models.append(sam["explorer"])
                ctx["active_sibling_models"] = sib_models

    rid = str(review_id or "").strip()
    if rid:
        rrow = conn.execute(
            "SELECT source_node_id, origin_research_node_id, question_id FROM review_queue WHERE review_id = ?",
            (rid,),
        ).fetchone()
        if rrow is not None:
            eff_qid = eff_qid or str(rrow["question_id"] or "")
            author_nid = str(rrow["source_node_id"] or rrow["origin_research_node_id"] or "").strip()
            if author_nid:
                arow = conn.execute("SELECT assigned_model_json FROM lineage_nodes WHERE node_id = ?", (author_nid,)).fetchone()
                if arow is not None:
                    aam = _parse_json_dict(arow["assigned_model_json"])
                    if isinstance(aam.get("explorer"), dict):
                        ctx["review_author_model"] = aam["explorer"]
                    elif aam.get("provider") and aam.get("model"):
                        ctx["review_author_model"] = aam

    # 统计本题各学派最早/主绑定的模型，支持 per_family_sticky 与 avoid_other_families_primary
    if eff_qid:
        f_rows = conn.execute(
            """
            SELECT family_id, assigned_model_json FROM lineage_nodes
            WHERE question_id = ? AND COALESCE(family_id, '') != '' AND assigned_model_json != '{}'
            ORDER BY created_at ASC
            """,
            (eff_qid,),
        ).fetchall()
        fam_primary: dict[str, dict[str, Any]] = {}
        for fr in f_rows:
            ff = str(fr["family_id"])
            if ff in fam_primary:
                continue
            fam_am = _parse_json_dict(fr["assigned_model_json"])
            if isinstance(fam_am.get("explorer"), dict) and fam_am["explorer"].get("model"):
                fam_primary[ff] = fam_am["explorer"]
        ctx["family_primary_models"] = fam_primary

    return ctx


# ============================================================================
# GreatWall 多模型异构路由纯引擎（1:1 忠实对齐 dsh_plugin/lib/host/model_routing.js）
# 支持 6 大正交策略 + 5 重双向对称反同构 + 跨物理窗口安全时钟
# ============================================================================

_SUPPORTED_HARNESS_SET = frozenset({"antigravity", "opencode", "codex", "claude"})

_CANONICAL_ROUTING_ROLE: dict[str, str] = {
    "portfolio_advisor": "conference_chair",
    "portfolio_adjudicator": "conference_chair",
    "conference_advisor": "conference_chair",
    "reviser": "explorer",
    "conference_participant": "explorer",
    "library_verifier_s1": "library_verifier",
    "library_verifier_s2": "library_verifier",
}


def normalize_harness_and_model(raw_provider: str, raw_model: str, raw_harness: str = "") -> tuple[str, str]:
    """将老 DSH provider/model 与 v0.5 harness/model 统一规范化为 `(harness, effective_model)`。"""
    h_explicit = str(raw_harness or "").strip().lower()
    prov = str(raw_provider or "").strip()
    mod = str(raw_model or "").strip()
    if h_explicit in _SUPPORTED_HARNESS_SET:
        if h_explicit == "opencode" and prov and prov.lower() != "opencode" and mod and "/" not in mod:
            return "opencode", f"{prov}/{mod}"
        return h_explicit, mod
    low_prov = prov.lower()
    if low_prov in _SUPPORTED_HARNESS_SET:
        return low_prov, mod
    if prov and mod:
        combined = mod if "/" in mod else f"{prov}/{mod}"
        return "opencode", combined
    return (low_prov or "opencode"), mod


def model_identity_key(m: Any) -> str:
    """规范化模型身份键（兼容 harness/provider 双键与 opencode provider/model 复合写法）。"""
    if not isinstance(m, dict):
        return ""
    raw_h = str(m.get("harness") or "").strip()
    raw_p = str(m.get("provider") or "").strip()
    raw_m = str(m.get("model") or "").strip()
    if not (raw_h or raw_p):
        return ""
    h, eff_m = normalize_harness_and_model(raw_p, raw_m, raw_h)
    return f"{h.lower()}::{eff_m.lower()}"


def _normalize_pool_entry(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    raw_h = str(raw.get("harness") or "").strip()
    raw_p = str(raw.get("provider") or raw_h or "").strip()
    raw_m = str(raw.get("model") or "").strip()
    if not raw_p:
        return None
    harness, eff_model = normalize_harness_and_model(raw_p, raw_m, raw_h)
    mid = str(raw.get("id") or f"{raw_p}/{raw_m}" if raw_m else f"{harness}/default").strip()
    try:
        weight = float(raw.get("weight", 1.0) if raw.get("weight") is not None else 1.0)
    except (TypeError, ValueError):
        weight = 1.0
    if weight < 0:
        weight = 0.0
    pw_raw = raw.get("physical_window") if raw.get("physical_window") is not None else raw.get("physicalWindow", 0)
    try:
        pw = max(0, int(round(float(pw_raw or 0))))
    except (TypeError, ValueError):
        pw = 0
    tags_raw = raw.get("tags")
    tags = [str(t).strip() for t in tags_raw if str(t).strip()] if isinstance(tags_raw, list) else []
    effort = str(raw.get("reasoning_effort") or raw.get("reasoningEffort") or "").strip()
    return {
        "id": mid,
        "provider": raw_p,
        "harness": harness,
        "model": eff_model,
        "raw_model": raw_m,
        "weight": weight,
        "physical_window": pw,
        "reasoning_effort": effort,
        "tags": tags,
        "enabled": raw.get("enabled", True) is not False,
    }


def load_default_model_routing_config() -> tuple[dict[str, Any], float]:
    """从单一真源 `core_python/config.json` 读取默认 `model_routing` 配置与 `context_handoff_pct`。"""
    cfg_path = Path(__file__).resolve().parent.parent.parent / "config.json"
    try:
        if cfg_path.is_file():
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                orch = raw.get("orchestration_and_eval") if isinstance(raw.get("orchestration_and_eval"), dict) else {}
                clock = raw.get("session_context_clock") if isinstance(raw.get("session_context_clock"), dict) else {}
                routing = orch.get("model_routing") if isinstance(orch.get("model_routing"), dict) else {}
                handoff_pct = float(clock.get("context_handoff_pct") or 0.85)
                return routing, handoff_pct
    except Exception:
        pass
    return {}, 0.85


def merge_routing_policies(config_policy: dict[str, Any] | None, db_policy: dict[str, Any] | None) -> dict[str, Any]:
    """合并 `config.json` 默认策略与 DB（Parse 0 / `chief_operate` 热更新）策略；DB 非空配置优先覆盖。"""
    cfg = config_policy if isinstance(config_policy, dict) else {}
    db = db_policy if isinstance(db_policy, dict) else {}
    has_db = bool(db)
    if not has_db:
        return {
            "enabled": bool(cfg.get("enabled", False)),
            "default_strategy": str(cfg.get("default_strategy") or "FIXED_BY_ROLE").strip().upper(),
            "model_pool": list(cfg["model_pool"]) if isinstance(cfg.get("model_pool"), list) else [],
            "role_policies": dict(cfg["role_policies"]) if isinstance(cfg.get("role_policies"), dict) else {},
            "window_safety": dict(cfg["window_safety"]) if isinstance(cfg.get("window_safety"), dict) else {},
            "seed": cfg.get("seed"),
        }
    cfg_roles = cfg.get("role_policies") if isinstance(cfg.get("role_policies"), dict) else {}
    db_roles = db.get("role_policies") if isinstance(db.get("role_policies"), dict) else {}
    cfg_ws = cfg.get("window_safety") if isinstance(cfg.get("window_safety"), dict) else {}
    db_ws = db.get("window_safety") if isinstance(db.get("window_safety"), dict) else {}
    db_pool = db.get("model_pool") if isinstance(db.get("model_pool"), list) and db.get("model_pool") else None
    cfg_pool = cfg.get("model_pool") if isinstance(cfg.get("model_pool"), list) else []
    return {
        "enabled": bool(db["enabled"]) if "enabled" in db and db["enabled"] is not None else True,
        "default_strategy": str(db.get("default_strategy") or cfg.get("default_strategy") or "FIXED_BY_ROLE").strip().upper(),
        "model_pool": list(db_pool) if db_pool is not None else list(cfg_pool),
        "role_policies": {**cfg_roles, **db_roles},
        "window_safety": {**cfg_ws, **db_ws},
        "seed": db.get("seed") if db.get("seed") is not None else cfg.get("seed"),
    }


def compute_safe_window_clock(
    *,
    model_physical_window: int = 0,
    default_cap_tokens: int = 360_000,
    cfg_handoff_pct: float = 0.85,
    min_handoff_reserve_tokens: int = 16_000,
) -> dict[str, Any]:
    """为跨物理窗口模型（128k / 200k / 256k / 360k / 1M）计算单会话安全有效窗口与交班水位。"""
    cap = max(32_000, int(default_cap_tokens or 360_000))
    phys = int(model_physical_window or 0)
    eff_win = min(cap, phys) if phys > 0 else cap
    reserve = max(4_000, int(min_handoff_reserve_tokens or 16_000))
    max_safe_pct = max(0.55, min(0.95, 1.0 - float(reserve) / float(max(eff_win, reserve * 2))))
    base_handoff = float(cfg_handoff_pct) if (0.0 < float(cfg_handoff_pct or 0.0) < 1.0) else 0.85
    safe_pct = round(min(base_handoff, max_safe_pct), 4)
    return {
        "effective_context_window": eff_win,
        "safe_handoff_pct": safe_pct,
    }


def collect_avoid_identity_keys(
    *,
    role: str,
    conditions: dict[str, Any] | None,
    routing_context: dict[str, Any] | None,
    policy: dict[str, Any] | None = None,
) -> set[str]:
    """构建 5 重双向对称反同构避让集合（完全对齐 `dsh_plugin/lib/host/model_routing.js:collectAvoidKeys`）。"""
    avoid: set[str] = set()
    cond = conditions if isinstance(conditions, dict) else {}
    ctx = routing_context if isinstance(routing_context, dict) else {}
    role_policies = (policy.get("role_policies") if isinstance(policy, dict) else None) or {}
    comp_cond = (role_policies.get("lineage_companion") or {}).get("conditions") or {}
    exp_cond = (role_policies.get("explorer") or {}).get("conditions") or {}

    canonical = _CANONICAL_ROUTING_ROLE.get(role, role)
    pair_anti_homophily = bool(
        cond.get("anti_homophily_with_explorer")
        or cond.get("anti_homophily_with_companion")
        or cond.get("anti_homophily_with_pair")
        or comp_cond.get("anti_homophily_with_explorer")
        or comp_cond.get("anti_homophily_with_pair")
        or exp_cond.get("anti_homophily_with_companion")
        or exp_cond.get("anti_homophily_with_pair")
    )

    # 1. 结对反同构（双向对称：伴随避探索者，探索者亦避先于自己 PRE_SPAWN 出生的伴随）
    if pair_anti_homophily and canonical == "lineage_companion":
        k = model_identity_key(ctx.get("node_explorer_model") or ctx.get("nodeExplorerModel"))
        if k:
            avoid.add(k)
    if pair_anti_homophily and canonical == "explorer" and role != "conference_participant":
        k = model_identity_key(ctx.get("node_companion_model") or ctx.get("nodeCompanionModel"))
        if k:
            avoid.add(k)
    # 2. 异模交叉盲审：审稿官避开作者节点所用模型
    if cond.get("avoid_author_model") and canonical == "library_verifier":
        k = model_identity_key(ctx.get("review_author_model") or ctx.get("reviewAuthorModel"))
        if k:
            avoid.add(k)
    # 3. 跨代换脑子：子代探索者避开父代探索者所用模型
    if cond.get("avoid_parent_model") and canonical == "explorer" and role != "conference_participant":
        k = model_identity_key(ctx.get("parent_explorer_model") or ctx.get("parentExplorerModel"))
        if k:
            avoid.add(k)
    # 4. 同树并发异构：避开当前同树在跑兄弟的模型
    if cond.get("avoid_active_family_siblings") and canonical == "explorer" and role != "conference_participant":
        sibs = ctx.get("active_sibling_models") or ctx.get("activeSiblingModels") or []
        if isinstance(sibs, list):
            for sm in sibs:
                k = model_identity_key(sm)
                if k:
                    avoid.add(k)
    # 5. 学派级异质性：避开本题其他学派树的主底模
    if cond.get("avoid_other_families_primary"):
        own_fam = str(ctx.get("family_id") or ctx.get("familyId") or "").strip()
        fam_map = ctx.get("family_primary_models") or ctx.get("familyPrimaryModels") or {}
        if isinstance(fam_map, dict):
            for fid, fm in fam_map.items():
                if own_fam and str(fid) == own_fam:
                    continue
                k = model_identity_key(fm)
                if k:
                    avoid.add(k)
    return avoid


def _deterministic_unit_float(seed_text: str) -> float:
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    return float(int.from_bytes(digest[:8], "big")) / float(1 << 64)


def _pick_weighted_entry(
    candidates: list[dict[str, Any]],
    weights_map: dict[str, Any] | None,
    rng_fn: Callable[[], float],
) -> dict[str, Any] | None:
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    weights: list[float] = []
    for c in candidates:
        if isinstance(weights_map, dict) and c["id"] in weights_map:
            try:
                w = float(weights_map[c["id"]])
            except (TypeError, ValueError):
                w = 0.0
        else:
            w = float(c.get("weight", 1.0))
        weights.append(w if w > 0 else 0.0)
    total = sum(weights)
    if total <= 0:
        idx = min(len(candidates) - 1, max(0, int(rng_fn() * len(candidates))))
        return candidates[idx]
    r = rng_fn() * total
    for c, w in zip(candidates, weights):
        r -= w
        if r <= 0:
            return c
    return candidates[-1]


def resolve_session_model_route(
    *,
    role: str,
    policy: dict[str, Any] | None,
    routing_context: dict[str, Any] | None = None,
    usage_counts_by_model_id: dict[str, int] | None = None,
    extra_avoid_keys: set[str] | None = None,
    healthy_filter: Callable[[dict[str, Any]], bool] | None = None,
    runtime_default_window: int = 360_000,
    cfg_handoff_pct: float = 0.85,
    seed_key: str = "",
    rng: Callable[[], float] | None = None,
) -> dict[str, Any] | None:
    """核心 6 策略 × 5 重对称反同构 × 跨物理窗口模型路由纯决策器（零副作用、100% 确定性可测）。"""
    if not isinstance(policy, dict) or not policy.get("enabled"):
        return None

    raw_pool = policy.get("model_pool")
    if not isinstance(raw_pool, list):
        return None
    available_pool = [e for e in (_normalize_pool_entry(x) for x in raw_pool) if e and e["enabled"]]
    if not available_pool:
        return None

    role_policies = policy.get("role_policies") if isinstance(policy.get("role_policies"), dict) else {}
    canonical = _CANONICAL_ROUTING_ROLE.get(role, role)
    role_cfg = role_policies.get(role) or role_policies.get(canonical) or {}
    if not isinstance(role_cfg, dict):
        role_cfg = {}
    strategy = str(role_cfg.get("strategy") or policy.get("default_strategy") or "FIXED_BY_ROLE").strip().upper()
    by_id = {m["id"]: m for m in available_pool}

    # 1. 按 role_cfg.pool_ids 与 required_tags 筛选角色候选子池（空集时优雅回落，绝不死锁）
    candidates = list(available_pool)
    pool_ids = role_cfg.get("pool_ids")
    if isinstance(pool_ids, list) and pool_ids:
        id_set = {str(x).strip() for x in pool_ids if str(x).strip()}
        filtered = [m for m in available_pool if m["id"] in id_set]
        if filtered:
            candidates = filtered
    req_tags = role_cfg.get("required_tags")
    if isinstance(req_tags, list) and req_tags:
        req_set = [str(t).strip() for t in req_tags if str(t).strip()]
        filtered = [m for m in candidates if all(t in m["tags"] for t in req_set)]
        if filtered:
            candidates = filtered

    # 优先过滤出当前未处于冷却期的健康模型（全冷却时优雅回落全池）
    if callable(healthy_filter):
        healthy = [m for m in candidates if healthy_filter(m)]
        if healthy:
            candidates = healthy

    ctx = routing_context if isinstance(routing_context, dict) else {}
    eff_seed = f"{policy.get('seed') or ''}:{role}:{seed_key or ctx.get('node_id') or ''}"
    _rng_counter = [0]

    def _default_rng() -> float:
        _rng_counter[0] += 1
        return _deterministic_unit_float(f"{eff_seed}#{_rng_counter[0]}")

    rand_fn = rng if callable(rng) else _default_rng

    avoid_keys = collect_avoid_identity_keys(
        role=role,
        conditions=role_cfg.get("conditions"),
        routing_context=ctx,
        policy=policy,
    )
    if extra_avoid_keys:
        avoid_keys.update(extra_avoid_keys)

    picked: dict[str, Any] | None = None
    routing_reason = f"strategy:{strategy}"
    weights_map = role_cfg.get("weights") if isinstance(role_cfg.get("weights"), dict) else None

    if strategy in ("FIXED", "FIXED_BY_ROLE"):
        mid = str(role_cfg.get("model_id") or "").strip()
        if mid and mid in by_id:
            picked = by_id[mid]
            routing_reason = f"fixed:model_id={picked['id']}"
        elif role_cfg.get("provider") or role_cfg.get("harness"):
            target_key = model_identity_key(role_cfg)
            picked = next((m for m in available_pool if model_identity_key(m) == target_key), None) or _normalize_pool_entry(role_cfg)
            if picked:
                routing_reason = f"fixed:provider_model={picked['harness']}/{picked['model']}"
        else:
            return None

    elif strategy == "UNIFORM_RANDOM":
        preferred = [m for m in candidates if model_identity_key(m) not in avoid_keys] if avoid_keys else candidates
        eff_set = preferred if preferred else candidates
        idx = min(len(eff_set) - 1, max(0, int(rand_fn() * len(eff_set))))
        picked = eff_set[idx]
        routing_reason = (
            f"uniform_random+hetero(avoided={len(avoid_keys)},pool={len(eff_set)}/{len(candidates)})"
            if (preferred and avoid_keys)
            else f"uniform_random(pool={len(candidates)})"
        )

    elif strategy == "WEIGHTED_RANDOM":
        preferred = [m for m in candidates if model_identity_key(m) not in avoid_keys] if avoid_keys else candidates
        eff_set = preferred if preferred else candidates
        picked = _pick_weighted_entry(eff_set, weights_map, rand_fn)
        routing_reason = (
            f"weighted_random+hetero(pool={len(eff_set)}/{len(candidates)})"
            if (preferred and avoid_keys)
            else f"weighted_random(pool={len(candidates)})"
        )

    elif strategy == "CONDITIONAL_HETEROGENEOUS":
        preferred = [m for m in candidates if model_identity_key(m) not in avoid_keys] if avoid_keys else candidates
        eff_set = preferred if preferred else candidates
        picked = _pick_weighted_entry(eff_set, weights_map, rand_fn)
        routing_reason = (
            f"conditional_hetero(avoided={len(avoid_keys)},pool={len(eff_set)})"
            if (preferred and avoid_keys)
            else f"conditional_hetero_fallback(pool={len(candidates)})"
        )

    elif strategy == "PER_FAMILY_STICKY":
        fam_id = str(ctx.get("family_id") or ctx.get("familyId") or "").strip()
        fam_map = ctx.get("family_primary_models") or ctx.get("familyPrimaryModels") or {}
        existing = fam_map.get(fam_id) if (fam_id and isinstance(fam_map, dict)) else None
        if existing:
            ex_key = model_identity_key(existing)
            matched = next((m for m in candidates if model_identity_key(m) == ex_key), None)
            if matched:
                picked = matched
                routing_reason = f"per_family_sticky:reuse({fam_id})"
        if picked is None:
            used_other = {
                model_identity_key(fm)
                for fid, fm in (fam_map.items() if isinstance(fam_map, dict) else [])
                if (not fam_id or str(fid) != fam_id) and model_identity_key(fm)
            }
            used_other.update(avoid_keys)
            unused = [m for m in candidates if model_identity_key(m) not in used_other]
            eff_set = unused if unused else candidates
            picked = _pick_weighted_entry(eff_set, weights_map, rand_fn)
            routing_reason = (
                f"per_family_sticky:new_distinct({fam_id or 'global'})"
                if unused
                else f"per_family_sticky:balanced({fam_id or 'global'})"
            )

    elif strategy == "ROUND_ROBIN":
        counts = usage_counts_by_model_id if isinstance(usage_counts_by_model_id, dict) else {}
        preferred = [m for m in candidates if model_identity_key(m) not in avoid_keys] if avoid_keys else candidates
        eff_set = preferred if preferred else candidates
        min_cnt = min(int(counts.get(c["id"], 0) or 0) for c in eff_set)
        tied = [c for c in eff_set if int(counts.get(c["id"], 0) or 0) == min_cnt]
        idx = min(len(tied) - 1, max(0, int(rand_fn() * len(tied))))
        picked = tied[idx]
        routing_reason = f"round_robin(min_count={min_cnt},avoided={len(avoid_keys)})"

    if not picked:
        return None

    ws = policy.get("window_safety") if isinstance(policy.get("window_safety"), dict) else {}
    policy_cap = int(ws.get("default_cap_tokens") or 0)
    runtime_cap = int(runtime_default_window or 0)
    if policy_cap > 0 and runtime_cap > 0:
        eff_cap = min(policy_cap, runtime_cap)
    else:
        eff_cap = runtime_cap or policy_cap or 360_000
    clock = compute_safe_window_clock(
        model_physical_window=int(picked.get("physical_window") or 0),
        default_cap_tokens=eff_cap,
        cfg_handoff_pct=cfg_handoff_pct,
        min_handoff_reserve_tokens=int(ws.get("min_handoff_reserve_tokens") or 16_000),
    )

    return {
        "model_id": picked["id"],
        "provider": picked["provider"],
        "harness": picked["harness"],
        "model": picked["model"],
        "reasoning_effort": str(role_cfg.get("reasoning_effort") or picked.get("reasoning_effort") or "").strip(),
        "physical_window": int(picked.get("physical_window") or 0),
        "effective_context_window": clock["effective_context_window"],
        "safe_handoff_pct": clock["safe_handoff_pct"],
        "tags": tuple(picked.get("tags") or ()),
        "strategy": strategy,
        "routing_reason": routing_reason,
    }
