"""GreatWall v0.5 多 Harness 统一驱动路由器（`daemon/driver_router.py`）。

职责：
1. 统一托管四家防腐驱动（`AntigravityDriver` / `OpenCodeServeDriver` / 全院单常驻 `CodexAppServerDriver` / `ClaudeSdkDriver`），
   确保全院 Codex 永久仅 1 个进程与 1 份共享沙箱；
2. 唯一消费 `core_python/runtime/contracts.py` 的 `RoleViewSpec`，彻底消灭散落布尔开关与视图漂移；
3. 实时读取 DB `parse0_contract.model_routing_json` 与 `control_plane/get_model_routing_context`，
   支持 Parse 0 / `chief_operate(set_model_routing)` 热更与全院对称反同构避让（伴随避探索者、子代避父代、同树避兄弟、盲审避作者）；
4. 跨进程海报会只读 Fork 保持已封存原探索者的 `worktree_abs_path` 与 `workspace_root`，兑现 Antigravity G3 零 Protobuf 改写 S1/S2 双次无损本体 Fork。
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from ..mcp_server.control_plane.model_routing import (
    compute_safe_window_clock,
    load_default_model_routing_config,
    merge_routing_policies,
    model_identity_key,
    normalize_harness_and_model,
    resolve_session_model_route,
)
from ..mcp_server.control_plane.shared_policies import (
    ModelCandidate,
    WatermarkThresholds,
    pick_deterministic_model,
)
from ..mcp_server.control_plane_dispatch import dispatch_control_call
from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from ..runtime.antigravity_driver import AntigravityDriver
from ..runtime.claude_sdk_driver import ClaudeSdkDriver
from ..runtime.codex_appserver_driver import CodexAppServerDriver
from ..runtime.contracts import (
    HarnessSessionDriver,
    PersistedSessionRef,
    RoleViewSpec,
    SessionHandle,
    SessionSpec,
    resolve_role_view,
)
from ..runtime.opencode_serve_driver import OpenCodeServeDriver
from ..runtime.sanitizers import probe_harness_installation
from ..runtime.session_store import RuntimeSessionStore
from .process_supervisor import ManagedProcessRegistry
from .usage_cooldown import ProviderCooldownManager

_AGENTS_DIR = Path(__file__).resolve().parent.parent / "agents"

_ROLE_PROMPT_MAP: dict[str, str] = {
    "explorer": "explorer.md",
    "lineage_companion": "lineage_companion.md",
    "library_verifier": "library_verifier.md",
    "library_verifier_s1": "library_verifier_s1.md",
    "library_verifier_s2": "library_verifier_s2.md",
    "library_chronicler": "library_chronicler.md",
    "external_surveyor": "external_surveyor.md",
    "works_engineer": "works_engineer.md",
    "conference_participant": "conference_participant.md",
    "conference_chair": "conference_chair.md",
    "conference_advisor": "conference_advisor.md",
    "portfolio_adjudicator": "portfolio_adjudicator.md",
    "portfolio_advisor": "portfolio_advisor.md",
    "reviser": "reviser.md",
    "gw_chief": "gw_chief.md",
}

# 将细分逻辑角色映射至 tool_registry.CANONICAL_ROLES（8 规范 MCP 角色），避免 RBAC 拒授工具
_CANONICAL_MCP_ROLE: dict[str, str] = {
    "portfolio_advisor": "conference_chair",
    "portfolio_adjudicator": "conference_chair",
    "conference_advisor": "conference_chair",
    "reviser": "explorer",
    "conference_participant": "explorer",
    "library_verifier_s1": "library_verifier",
    "library_verifier_s2": "library_verifier",
}

_SUPPORTED_HARNESS_SET = frozenset({"antigravity", "opencode", "codex", "claude"})


def resolve_canonical_mcp_role(role: str) -> str:
    r = str(role or "").strip()
    return _CANONICAL_MCP_ROLE.get(r, r)


def load_role_prompt_md(role: str, *, variant: str = "") -> str:
    """原汁原味读取 `core_python/agents/<role>.md`（绝不改动原宪章文本）。"""
    key = str(variant or role or "").strip()
    fname = _ROLE_PROMPT_MAP.get(key) or _ROLE_PROMPT_MAP.get(role) or ""
    if not fname:
        return ""
    fp = _AGENTS_DIR / fname
    if not fp.is_file():
        return ""
    return fp.read_text(encoding="utf-8")


def _binding_pair(binding: Any) -> tuple[str, str] | None:
    """将 DB `assigned_model_json` 中单条绑定规范化为 `(harness, model)` 二元组，兼容 provider/harness 双键。"""
    if not isinstance(binding, dict):
        return None
    raw_h = str(binding.get("harness") or "").strip()
    raw_p = str(binding.get("provider") or "").strip()
    raw_m = str(binding.get("model") or "").strip()
    if not (raw_h or raw_p):
        return None
    h, eff_m = normalize_harness_and_model(raw_p, raw_m, raw_h)
    return (h.lower(), eff_m.lower())


def _normalize_harness_from_pool_entry(raw_provider: str, raw_model: str) -> tuple[str, str]:
    """兼容 Parse 0 `model_pool` 中 provider 字段既可写 harness 名也可写 opencode 复合 provider/model 的情况。"""
    return normalize_harness_and_model(raw_provider, raw_model)


class _CooldownObservingDriver:
    """极薄驱动代理：在全院所有角色/四家平台共享的唯一 `run_turn()` 出口自动向 `ProviderCooldownManager` 上报限流与恢复。"""

    def __init__(self, inner: HarnessSessionDriver, cooldowns: ProviderCooldownManager) -> None:
        self._inner = inner
        self._cooldowns = cooldowns

    def run_turn(self, handle: SessionHandle, *args: Any, **kwargs: Any) -> Any:
        res = self._inner.run_turn(handle, *args, **kwargs)
        sr = str(getattr(res, "stop_reason", "") or "")
        if sr == "validation_required":
            self._cooldowns.pause_for_human_validation(
                harness=handle.harness,
                reason=str(getattr(res, "error_message", "") or ""),
            )
        elif sr == "usage_limit":
            self._cooldowns.record_usage_limit(
                harness=handle.harness,
                model=handle.model,
                reset_at_iso=str(getattr(res, "reset_at_iso", "") or ""),
                code=str(getattr(res, "error_code", "") or "QUOTA_EXHAUSTED"),
                reason=str(getattr(res, "error_message", "") or ""),
            )
        elif getattr(res, "ok", False):
            self._cooldowns.record_success(harness=handle.harness, model=handle.model)
        return res

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class MultiHarnessRouter:
    """四家主力驱动池管理器与实时 DB 异构模型路由器。"""

    def __init__(
        self,
        *,
        workspace_root: str | Path,
        gateway: SessionMcpGateway,
        session_store: RuntimeSessionStore,
        cooldowns: ProviderCooldownManager,
        process_registry: ManagedProcessRegistry | None = None,
        default_pool: list[ModelCandidate] | None = None,
        role_overrides: dict[str, list[ModelCandidate]] | None = None,
    ) -> None:
        self._ws = Path(workspace_root).resolve()
        self._gw = gateway
        self._store = session_store
        self._cooldowns = cooldowns
        self._proc_reg = process_registry
        self._lock = threading.RLock()
        self._drivers: dict[str, HarnessSessionDriver] = {}
        self._role_usage_counts: dict[str, dict[str, int]] = {}
        self._default_pool = list(default_pool) if default_pool else self._discover_default_pool()
        self._role_overrides = {k: list(v) for k, v in (role_overrides or {}).items()}

    def _discover_default_pool(self) -> list[ModelCandidate]:
        """自动探测本机就绪的官方驱动构建默认异构池。"""
        pool: list[ModelCandidate] = []
        for h in ("antigravity", "opencode", "codex", "claude"):
            try:
                info = probe_harness_installation(h)
                if info.get("ready_for_native"):
                    pool.append(ModelCandidate(harness=h, model="", weight=1.0, label=f"auto:{h}"))
            except Exception:
                continue
        return pool

    def _query_routing_context(
        self,
        *,
        node_id: str = "",
        review_id: str = "",
        question_id: str = "",
    ) -> dict[str, Any]:
        """实时只读拉取 DB 异构路由上下文（含 Parse 0 / `set_model_routing` 热更策略与亲属/作者绑定）。"""
        try:
            res = dispatch_control_call(
                "control_plane/get_model_routing_context",
                {
                    "workspace_root": str(self._ws),
                    "node_id": str(node_id or ""),
                    "review_id": str(review_id or ""),
                    "question_id": str(question_id or ""),
                },
            )
            if isinstance(res, dict) and res.get("ok") and isinstance(res.get("data"), dict):
                return res["data"]
        except Exception:
            pass
        return {}

    def _candidates_from_db_policy(
        self,
        policy: dict[str, Any],
        *,
        role: str,
    ) -> list[ModelCandidate]:
        """将 DB `parse0_contract.model_routing_json` 转换为 `ModelCandidate` 列表，实时尊重热更。"""
        if not isinstance(policy, dict) or not policy or policy.get("enabled") is False:
            return []
        raw_pool = policy.get("model_pool")
        if not isinstance(raw_pool, list) or not raw_pool:
            return []

        by_id: dict[str, ModelCandidate] = {}
        enabled_all: list[ModelCandidate] = []
        for item in raw_pool:
            if not isinstance(item, dict) or item.get("enabled") is False:
                continue
            weight = float(item.get("weight", 1.0) or 0.0)
            if weight <= 0:
                continue
            raw_prov = str(item.get("harness") or item.get("provider") or "").strip()
            raw_mod = str(item.get("model") or "").strip()
            if not raw_prov:
                continue
            harness, eff_model = _normalize_harness_from_pool_entry(raw_prov, raw_mod)
            if harness not in _SUPPORTED_HARNESS_SET:
                continue
            cid = str(item.get("id") or f"{raw_prov}/{raw_mod}").strip()
            cand = ModelCandidate(
                harness=harness,
                model=eff_model,
                weight=weight,
                label=cid,
                reasoning_effort=str(item.get("reasoning_effort") or item.get("reasoningEffort") or "").strip(),
            )
            by_id[cid] = cand
            enabled_all.append(cand)

        if not enabled_all:
            return []

        role_policies = policy.get("role_policies") if isinstance(policy.get("role_policies"), dict) else {}
        canonical = resolve_canonical_mcp_role(role)
        rcfg = role_policies.get(role) or role_policies.get(canonical)
        if not isinstance(rcfg, dict):
            return enabled_all

        # 支持角色级显式单模型绑定
        if rcfg.get("model_id") and str(rcfg["model_id"]).strip() in by_id:
            return [by_id[str(rcfg["model_id"]).strip()]]
        if rcfg.get("provider") and rcfg.get("model"):
            h, m = _normalize_harness_from_pool_entry(str(rcfg["provider"]), str(rcfg["model"]))
            if h in _SUPPORTED_HARNESS_SET:
                return [
                    ModelCandidate(
                        harness=h,
                        model=m,
                        weight=1.0,
                        label=f"role:{role}",
                        reasoning_effort=str(rcfg.get("reasoning_effort") or "").strip(),
                    )
                ]

        # 支持角色级子池与权重覆盖
        pool_ids = rcfg.get("pool_ids") if isinstance(rcfg.get("pool_ids"), list) else []
        sub = [by_id[pid] for pid in pool_ids if str(pid) in by_id] if pool_ids else list(enabled_all)
        weights_map = rcfg.get("weights") if isinstance(rcfg.get("weights"), dict) else {}
        role_effort = str(rcfg.get("reasoning_effort") or "").strip()
        if weights_map or role_effort:
            adjusted: list[ModelCandidate] = []
            for c in sub:
                w = float(weights_map.get(c.label, c.weight)) if c.label in weights_map else c.weight
                if w <= 0:
                    continue
                adjusted.append(
                    ModelCandidate(
                        harness=c.harness,
                        model=c.model,
                        weight=w,
                        label=c.label,
                        reasoning_effort=role_effort or c.reasoning_effort,
                    )
                )
            if adjusted:
                return adjusted
        return sub or enabled_all

    def get_distinct_model_pool(self, question_id: str = "") -> list[ModelCandidate]:
        """返回去重后的健康异构模型列表（优先剔除正处于限流冷却中的模型，供双场海报会与算力局安全错开选模）。"""
        rctx = self._query_routing_context(question_id=question_id)
        db_pool = self._candidates_from_db_policy(rctx.get("policy") or {}, role="conference_chair")
        src = db_pool or self._default_pool
        seen: set[tuple[str, str]] = set()
        all_distinct: list[ModelCandidate] = []
        for c in src:
            if c.weight <= 0:
                continue
            key = (c.harness.lower(), c.model.lower())
            if key in seen:
                continue
            seen.add(key)
            all_distinct.append(c)
        healthy = [c for c in all_distinct if self._cooldowns.is_available(c.harness, c.model)[0]]
        return healthy if healthy else all_distinct

    def _collect_anti_isomorphism_avoid(
        self,
        *,
        role: str,
        rctx: dict[str, Any],
    ) -> set[tuple[str, str]]:
        """自动构建全院双向对称反同构避让集合（伴随↔探索者双向避让、子代避父代、同树避兄弟、盲审避作者）。"""
        avoid: set[tuple[str, str]] = set()
        if not rctx:
            return avoid
        canonical = resolve_canonical_mcp_role(role)
        if canonical == "lineage_companion":
            p = _binding_pair(rctx.get("node_explorer_model"))
            if p:
                avoid.add(p)
        elif canonical == "library_verifier":
            p = _binding_pair(rctx.get("review_author_model"))
            if p:
                avoid.add(p)
        elif canonical == "explorer" and role not in ("conference_participant",):
            # 关键（#36）：伴随在 PRE_SPAWN 阶段先于探索者出生，探索者必须反向避让已落库的伴随模型！
            cp = _binding_pair(rctx.get("node_companion_model"))
            if cp:
                avoid.add(cp)
            p = _binding_pair(rctx.get("parent_explorer_model"))
            if p:
                avoid.add(p)
            for sib in rctx.get("active_sibling_models") or []:
                sp = _binding_pair(sib)
                if sp:
                    avoid.add(sp)
        return avoid

    def get_driver(self, harness: str) -> HarnessSessionDriver:
        h = str(harness or "").strip().lower()
        with self._lock:
            drv = self._drivers.get(h)
            if drv is not None:
                return drv
            if h == "antigravity":
                drv = AntigravityDriver(session_store=self._store, process_registry=self._proc_reg)
            elif h == "opencode":
                drv = OpenCodeServeDriver(session_store=self._store, process_registry=self._proc_reg)
            elif h == "codex":
                shared_home = self._ws / ".greatwall_runtime" / "shared_codex_home"
                drv = CodexAppServerDriver(
                    shared_codex_home=shared_home,
                    session_store=self._store,
                    process_registry=self._proc_reg,
                )
            elif h == "claude":
                drv = ClaudeSdkDriver(session_store=self._store, process_registry=self._proc_reg)
            else:
                raise ValueError(f"不支持的 Harness: {harness!r}（已认证: antigravity / opencode / codex / claude）")
            wrapped = _CooldownObservingDriver(drv, self._cooldowns)
            self._drivers[h] = wrapped  # type: ignore[assignment]
            return wrapped  # type: ignore[return-value]

    def _record_role_usage(self, role: str, model_id: str) -> None:
        mid = str(model_id or "").strip()
        if not mid:
            return
        with self._lock:
            bucket = self._role_usage_counts.setdefault(role, {})
            bucket[mid] = bucket.get(mid, 0) + 1

    def select_candidate(
        self,
        *,
        role: str,
        seed_key: str,
        avoid_models: set[tuple[str, str]] | None = None,
        explicit_candidates: list[ModelCandidate] | None = None,
        node_id: str = "",
        review_id: str = "",
        question_id: str = "",
    ) -> ModelCandidate:
        """基于 6 策略 × 5 重双向对称反同构 × 跨物理窗口安全时钟 + 冷却状态，选出最佳健康异构候选。"""
        rctx = self._query_routing_context(node_id=node_id, review_id=review_id, question_id=question_id)

        # 优先走完整 6 策略路由引擎（config.json 默认配置与 DB Parse 0 / chief_operate 热更合流）
        if not explicit_candidates:
            cfg_policy, cfg_handoff_pct = load_default_model_routing_config()
            merged_policy = merge_routing_policies(cfg_policy, rctx.get("policy") or {})
            if merged_policy.get("enabled"):
                extra_avoid_keys = {
                    f"{str(h).strip().lower()}::{str(m).strip().lower()}"
                    for (h, m) in (avoid_models or set())
                    if str(h).strip()
                }
                with self._lock:
                    usage_snapshot = dict(self._role_usage_counts.get(role) or {})
                wm_cfg = WatermarkThresholds.from_runtime_config()
                routed = resolve_session_model_route(
                    role=role,
                    policy=merged_policy,
                    routing_context={**rctx, "node_id": node_id},
                    usage_counts_by_model_id=usage_snapshot,
                    extra_avoid_keys=extra_avoid_keys or None,
                    healthy_filter=lambda entry: (
                        entry.get("harness") in _SUPPORTED_HARNESS_SET
                        and self._cooldowns.is_available(entry["harness"], entry["model"])[0]
                    ),
                    runtime_default_window=wm_cfg.window_cap_tokens,
                    cfg_handoff_pct=cfg_handoff_pct,
                    seed_key=seed_key,
                )
                if routed and routed.get("harness") in _SUPPORTED_HARNESS_SET:
                    self._record_role_usage(role, str(routed.get("model_id") or ""))
                    return ModelCandidate(
                        harness=str(routed["harness"]),
                        model=str(routed.get("model") or ""),
                        weight=1.0,
                        label=str(routed.get("model_id") or ""),
                        reasoning_effort=str(routed.get("reasoning_effort") or ""),
                        physical_window=int(routed.get("physical_window") or 0),
                        tags=tuple(routed.get("tags") or ()),
                        effective_context_window=int(routed.get("effective_context_window") or 0),
                        safe_handoff_pct=float(routed.get("safe_handoff_pct") or 0.0),
                        routing_strategy=str(routed.get("strategy") or ""),
                        routing_reason=str(routed.get("routing_reason") or ""),
                    )

        # 未启用显式 DB/config 路由策略或 FIXED_BY_ROLE 未指定该角色时，走默认异构池 + 双向对称反同构兜底
        db_pool = self._candidates_from_db_policy(rctx.get("policy") or {}, role=role)
        raw_pool = (
            explicit_candidates
            or db_pool
            or self._role_overrides.get(role)
            or self._role_overrides.get(resolve_canonical_mcp_role(role))
            or self._default_pool
        )
        if not raw_pool:
            raise RuntimeError("模型路由池为空：请至少确保 antigravity / opencode / codex 之一就绪")
        raw_pool = [c for c in raw_pool if c.weight > 0]
        if not raw_pool:
            raise ValueError(f"角色 {role} 没有正权重模型")
        healthy = [c for c in raw_pool if self._cooldowns.is_available(c.harness, c.model)[0]]
        eff_pool = healthy if healthy else raw_pool
        merged_avoid = set(avoid_models or set())
        merged_avoid.update(self._collect_anti_isomorphism_avoid(role=role, rctx=rctx))
        chosen = pick_deterministic_model(eff_pool, seed_key=seed_key, avoid_models=merged_avoid or None)
        assert chosen is not None
        self._record_role_usage(role, chosen.label or f"{chosen.harness}/{chosen.model}")
        return chosen

    def open_role_session(
        self,
        *,
        logical_sid: str,
        role: str,
        cwd: str | Path,
        seed_key: str,
        prompt_variant: str = "",
        node_id: str = "",
        review_id: str = "",
        conference_id: str = "",
        question_id: str = "",
        phase: str = "NORMAL",
        stage: str = "",
        view: RoleViewSpec | None = None,
        avoid_models: set[tuple[str, str]] | None = None,
        explicit_candidate: ModelCandidate | None = None,
        resume_ref: PersistedSessionRef | None = None,
        extra_system_prompt: str = "",
        # 以下旧布尔参数仅为历史测试兼容保留，统一由 RoleViewSpec 主导
        readonly: bool | None = None,
        mcp_readonly: bool | None = None,
        zero_local_tools: bool | None = None,
        allow_web_search: bool | None = None,
        static_holiday_declaration: bool | None = None,
        include_phase0_external_tools: bool | None = None,
    ) -> tuple[HarnessSessionDriver, SessionHandle, dict[str, Any]]:
        """一站式消费唯一 `RoleViewSpec` 签发 Per-Session MCP 网关、选择异构驱动并启动受管会话。"""
        eff_role_key = str(prompt_variant or role or "").strip()
        resolved_view = view or resolve_role_view(eff_role_key, phase=phase, stage=stage)
        mcp_role = resolved_view.canonical_role

        if resume_ref and resume_ref.harness and not resume_ref.broken:
            # 根治 #43：resume 锁定模型时仍须读取最新 window_safety.default_cap_tokens / physical_window，
            # 绝不让 effective_context_window 归零导致重启后退回 360k！
            rctx_res = self._query_routing_context(node_id=node_id, review_id=review_id, question_id=question_id)
            cfg_p, cfg_hp = load_default_model_routing_config()
            merged_p = merge_routing_policies(cfg_p, rctx_res.get("policy") or {})
            ws_cfg = merged_p.get("window_safety") if isinstance(merged_p.get("window_safety"), dict) else {}
            wm_base = WatermarkThresholds.from_runtime_config()
            pol_cap = int(ws_cfg.get("default_cap_tokens") or 0)
            eff_cap = min(pol_cap, wm_base.window_cap_tokens) if pol_cap > 0 else wm_base.window_cap_tokens
            # 查找该模型在池中的 physical_window（若未声明则为 0，直接使用 eff_cap）
            res_key = model_identity_key({"harness": resume_ref.harness, "model": resume_ref.model})
            phys_win = 0
            for item in (merged_p.get("model_pool") or []):
                if isinstance(item, dict) and model_identity_key(item) == res_key:
                    phys_win = int(item.get("physical_window") or item.get("physicalWindow") or 0)
                    break
            clk = compute_safe_window_clock(
                model_physical_window=phys_win,
                default_cap_tokens=eff_cap,
                cfg_handoff_pct=cfg_hp,
                min_handoff_reserve_tokens=int(ws_cfg.get("min_handoff_reserve_tokens") or 16_000),
            )
            cand = ModelCandidate(
                harness=resume_ref.harness,
                model=resume_ref.model,
                reasoning_effort=str(resume_ref.extra.get("reasoning_effort") or ""),
                physical_window=phys_win,
                effective_context_window=clk["effective_context_window"],
                safe_handoff_pct=clk["safe_handoff_pct"],
                routing_reason="resume_locked",
            )
        elif explicit_candidate is not None:
            cand = explicit_candidate
        else:
            cand = self.select_candidate(
                role=role,
                seed_key=seed_key,
                avoid_models=avoid_models,
                node_id=node_id,
                review_id=review_id,
                question_id=question_id,
            )

        gw_reg = self._gw.register_session_from_view(
            session_id=logical_sid,
            workspace_root=str(self._ws),
            view=resolved_view,
            node_id=node_id,
            review_id=review_id,
            conference_id=conference_id,
        )
        gw_reg["model_route"] = {
            "model_id": cand.label or f"{cand.harness}/{cand.model}",
            "harness": cand.harness,
            "model": cand.model,
            "reasoning_effort": cand.reasoning_effort,
            "physical_window": cand.physical_window,
            "effective_context_window": cand.effective_context_window,
            "safe_handoff_pct": cand.safe_handoff_pct,
            "routing_strategy": cand.routing_strategy,
            "routing_reason": cand.routing_reason,
        }
        base_prompt = load_role_prompt_md(role, variant=prompt_variant)
        prompt_parts = [p for p in (base_prompt, extra_system_prompt) if p]
        # 还原 ARCH_PAPER_02 §2.1：为非封闭角色透传 Phase 0 已授权 agentskills.io SKILL.md 技能摘要（封闭角色物理剔除）
        if resolved_view.include_phase0_external_tools:
            try:
                from ..mcp_server.control_plane.phase0_ecosystem import get_role_ecosystem_grants

                grants = get_role_ecosystem_grants(str(self._ws), mcp_role)
                if not grants.get("blocked") and grants.get("skill_packs"):
                    sk_lines = ["### Phase 0 已授权开放科学技能包（agentskills.io `SKILL.md`）"]
                    for sk in grants["skill_packs"]:
                        sk_id = str(sk.get("id") or "")
                        sk_dir = str(sk.get("dir") or sk.get("path") or "")
                        sk_desc = str(sk.get("description") or "").strip()
                        sk_names = ", ".join(str(x) for x in (sk.get("skill_names") or []) if str(x))
                        detail = f"（技能: {sk_names}）" if sk_names else ""
                        loc = f" | 目录: `{sk_dir}`" if sk_dir else ""
                        sk_lines.append(f"- `SKILL:{sk_id}`: {sk_desc}{detail}{loc}")
                    prompt_parts.append("\n".join(sk_lines))
            except Exception:
                pass
        full_prompt = "\n\n".join(prompt_parts).strip()
        trace_path = str(self._ws / ".greatwall_runtime" / "traces" / f"{logical_sid}.jsonl")
        clean_root = str(self._ws / ".greatwall_runtime" / "homes" / f"{cand.harness}_{logical_sid}")

        drv = self.get_driver(cand.harness)
        try:
            handle = drv.open_session(
                SessionSpec(
                    logical_sid=logical_sid,
                    role=mcp_role,
                    cwd=str(cwd),
                    workspace_root=str(self._ws),
                    mcp_url=gw_reg["url"],
                    model=cand.model,
                    reasoning_effort=cand.reasoning_effort,
                    system_prompt_md=full_prompt,
                    node_id=node_id,
                    review_id=review_id,
                    conference_id=conference_id,
                    view=resolved_view,
                    readonly=resolved_view.readonly if readonly is None else bool(readonly),
                    zero_local_tools=resolved_view.zero_local_tools if zero_local_tools is None else bool(zero_local_tools),
                    allow_web_search=resolved_view.allow_web_search if allow_web_search is None else bool(allow_web_search),
                    resume_ref=resume_ref,
                    trace_jsonl_path=trace_path,
                    clean_root=clean_root,
                )
            )
            return drv, handle, gw_reg
        except Exception:
            self._gw.unregister_session(logical_sid)
            raise

    def fork_explorer_for_conference(
        self,
        *,
        node_id: str,
        conference_id: str,
        session_num: int,
        seat_sandbox_dir: str | Path,
        worktree_abs_path: str | Path | None = None,
        extra_system_prompt: str = "",
    ) -> tuple[HarnessSessionDriver, SessionHandle, dict[str, Any], str]:
        """为双场无主席海报会（S1/S2）跨进程无损分叉已封存探索者本体（保持原工作树 cwd 实现零 Protobuf 改写）。"""
        logical_sid = f"conf_{conference_id}_s{session_num}_{node_id}"
        conf_view = resolve_role_view("conference_participant", phase="CONFERENCE_FORK")
        gw_reg = self._gw.register_session_from_view(
            session_id=logical_sid,
            workspace_root=str(self._ws),
            view=conf_view,
            node_id=node_id,
            conference_id=conference_id,
        )
        # 优先精准锁定原始封存探索者本体（gw-exp-<node_id>），避免被 S1 临时分叉或退修会话污染指针
        parent_ref = self._store.get(f"gw-exp-{node_id}")
        if not (parent_ref and parent_ref.native_session_id and parent_ref.resumable and not parent_ref.broken):
            parent_ref = self._store.find_latest_for_node(node_id, role="explorer", exclude_conference_forks=True)
        trace_path = str(self._ws / ".greatwall_runtime" / "traces" / f"{logical_sid}.jsonl")
        clean_root = str(self._ws / ".greatwall_runtime" / "conf_forks" / logical_sid)

        # 关键（#13 / #31）：优先复用已封存原探索者 worktree_abs_path 作为只读 Fork cwd，
        # 既兑现 Antigravity G3 同 cwd 零 Protobuf 改写双次本体只读 Fork，也让探索者能只读查本代代码与轨迹！
        eff_fork_cwd = ""
        for cand_cwd in (
            str(worktree_abs_path or "").strip(),
            str(parent_ref.cwd if parent_ref else "").strip(),
            str(seat_sandbox_dir or "").strip(),
        ):
            if cand_cwd and Path(cand_cwd).is_dir():
                eff_fork_cwd = cand_cwd
                break
        if not eff_fork_cwd:
            eff_fork_cwd = str(seat_sandbox_dir)
            Path(eff_fork_cwd).mkdir(parents=True, exist_ok=True)

        if parent_ref and parent_ref.native_session_id and parent_ref.resumable and not parent_ref.broken:
            parent_avail, _ = self._cooldowns.is_available(parent_ref.harness, parent_ref.model)
            if not parent_avail:
                # 原探索者绑定的模型正处于限流冷却：诚实走只读降级路径挂载原封存工作树参会，不因单家限流拖死整场海报会
                fallback_tag = f"FORK_FALLBACK_COOLDOWN:{parent_ref.harness}"
            else:
                drv = self.get_driver(parent_ref.harness)
                eff_extra = extra_system_prompt or load_role_prompt_md("conference_participant")
                try:
                    handle = drv.fork_session(
                        parent_ref,
                        new_logical_sid=logical_sid,
                        new_cwd=eff_fork_cwd,
                        new_mcp_url=gw_reg["url"],
                        readonly=True,
                        extra_system_prompt=eff_extra,
                        clean_root=clean_root,
                        trace_jsonl_path=trace_path,
                        workspace_root=str(self._ws),
                        conference_id=conference_id,
                    )
                    return drv, handle, gw_reg, f"NATIVE_OR_CLONE_FORK:{parent_ref.harness}"
                except Exception as exc:
                    # 绝不偷偷静默降级谎称零影响，明确返回降级原因码供遥测与日志审计
                    fallback_tag = f"FORK_FALLBACK_COLD:{parent_ref.harness}:{type(exc).__name__}"
        else:
            fallback_tag = "FORK_FALLBACK_NO_PARENT_REF"

        # 诚实降级路径：以只读新会话挂载原工作树（或席位目录）与海报会 5 工具 MCP
        cand = self.select_candidate(role="conference_participant", seed_key=logical_sid, node_id=node_id)
        drv = self.get_driver(cand.harness)
        part_prompt = load_role_prompt_md("conference_participant")
        if extra_system_prompt:
            part_prompt = f"{part_prompt}\n\n{extra_system_prompt}".strip()
        try:
            handle = drv.open_session(
                SessionSpec(
                    logical_sid=logical_sid,
                    role="explorer",
                    cwd=eff_fork_cwd,
                    workspace_root=str(self._ws),
                    mcp_url=gw_reg["url"],
                    model=cand.model,
                    reasoning_effort=cand.reasoning_effort,
                    system_prompt_md=part_prompt,
                    node_id=node_id,
                    conference_id=conference_id,
                    view=conf_view,
                    readonly=True,
                    trace_jsonl_path=trace_path,
                    clean_root=clean_root,
                )
            )
            return drv, handle, gw_reg, fallback_tag
        except Exception:
            self._gw.unregister_session(logical_sid)
            raise

    def get_resumable_ref(self, logical_sid: str, *, skip_if_cooling: bool = False) -> PersistedSessionRef | None:
        """查询已持久化且可安全复用的原生会话引用（skip_if_cooling=True 时自动跳过正处于限流冷却中的旧会话）。"""
        ref = self._store.get(str(logical_sid or ""))
        if ref and ref.native_session_id and ref.resumable and not ref.broken:
            if skip_if_cooling and ref.harness and not self._cooldowns.is_available(ref.harness, ref.model)[0]:
                return None
            return ref
        return None

    def close_role_session(self, driver: HarnessSessionDriver, handle: SessionHandle, *, archive: bool = False) -> None:
        try:
            driver.close_session(handle, archive=archive)
        finally:
            self._gw.unregister_session(handle.logical_sid)

    def close_all(self) -> None:
        with self._lock:
            drivers = list(self._drivers.values())
            self._drivers.clear()
        for d in drivers:
            try:
                d.close()
            except Exception:
                pass
