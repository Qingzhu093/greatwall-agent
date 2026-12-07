"""多模型异构路由策略校验、持久化与节点模型绑定上下文查询（v0.4.3-alpha.7）。

支持在 Parse 0 立项声明与运行途中通过 `chief_operate(operation='set_model_routing')` 随时热更新，
为 JS 会话宿主 `model_routing.js` 提供跨会话/跨重启动态异构上下文（探索者、父代、兄弟、作者模型）。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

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
            prov = str(item.get("provider") or "").strip()
            mod = str(item.get("model") or "").strip()
            if not prov or not mod:
                raise FailClosedError(ERR_INVALID_INPUT, f"model_pool[{idx}] 缺少必填字段 provider 或 model")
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
        "provider": str(binding.get("provider") or ""),
        "model": str(binding.get("model") or ""),
        "effective_context_window": eff_win,
        "routing_reason": str(binding.get("routingReason") or binding.get("routing_reason") or ""),
        "recorded_at": utc_now_iso(),
    }
    with rw_immediate_tx(conn):
        if eff_win > 0:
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
