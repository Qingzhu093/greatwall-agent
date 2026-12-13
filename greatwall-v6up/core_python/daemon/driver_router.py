"""GreatWall v0.5 多 Harness 统一驱动路由器（`daemon/driver_router.py`）。

职责：
1. 统一托管御三家第一梯队主力驱动（`AntigravityDriver` / `OpenCodeServeDriver` / 全院单常驻 `CodexAppServerDriver`），
   确保全院 Codex 永久仅 1 个进程与 1 份 387MB 沙箱；
2. 对接 `ProviderCooldownManager` 冷却状态与 `pick_deterministic_model` 确定性路由：
   遇到某模型/Provider 限流冷却或 403 验证暂停时自动优先路由池中其他健康异构模型；
3. 自动原汁原味加载 `core_python/agents/<role>.md` 宪章正文（严禁修改原文）并绑定 `SessionMcpGateway` 与 `RuntimeSessionStore`。
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from ..mcp_server.control_plane.shared_policies import (
    ModelCandidate,
    parse_model_candidates,
    pick_deterministic_model,
)
from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from ..runtime.antigravity_driver import AntigravityDriver
from ..runtime.claude_sdk_driver import ClaudeSdkDriver
from ..runtime.codex_appserver_driver import CodexAppServerDriver
from ..runtime.opencode_serve_driver import OpenCodeServeDriver
from ..runtime.sanitizers import probe_harness_installation
from ..runtime.session_interface import (
    HarnessSessionDriver,
    PersistedSessionRef,
    SessionHandle,
    SessionSpec,
)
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


class MultiHarnessRouter:
    """御三家主力驱动池管理器与异构模型路由器。"""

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
        self._default_pool = list(default_pool) if default_pool else self._discover_default_pool()
        self._role_overrides = {k: list(v) for k, v in (role_overrides or {}).items()}

    def _discover_default_pool(self) -> list[ModelCandidate]:
        """自动探测本机就绪的官方驱动（Antigravity G3 / OpenCode V2 / Codex / 显式 API-Key Claude）构建默认异构池。"""
        pool: list[ModelCandidate] = []
        for h in ("antigravity", "opencode", "codex", "claude"):
            try:
                info = probe_harness_installation(h)
                if info.get("ready_for_native"):
                    pool.append(ModelCandidate(harness=h, model="", weight=1.0, label=f"auto:{h}"))
            except Exception:
                continue
        return pool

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
            self._drivers[h] = drv
            return drv

    def select_candidate(
        self,
        *,
        role: str,
        seed_key: str,
        avoid_models: set[tuple[str, str]] | None = None,
        explicit_candidates: list[ModelCandidate] | None = None,
    ) -> ModelCandidate:
        """基于角色池 + 冷却状态 + 确定性种子，选出最佳健康异构候选。"""
        raw_pool = explicit_candidates or self._role_overrides.get(role) or self._default_pool
        if not raw_pool:
            raise RuntimeError("模型路由池为空：请至少确保 antigravity / opencode / codex 之一就绪")
        healthy = [c for c in raw_pool if self._cooldowns.is_available(c.harness, c.model)[0]]
        eff_pool = healthy if healthy else raw_pool
        chosen = pick_deterministic_model(eff_pool, seed_key=seed_key, avoid_models=avoid_models)
        assert chosen is not None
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
        phase: str = "NORMAL",
        readonly: bool = False,
        mcp_readonly: bool | None = None,
        zero_local_tools: bool = False,
        allow_web_search: bool = False,
        static_holiday_declaration: bool = False,
        include_phase0_external_tools: bool = True,
        avoid_models: set[tuple[str, str]] | None = None,
        explicit_candidate: ModelCandidate | None = None,
        resume_ref: PersistedSessionRef | None = None,
        extra_system_prompt: str = "",
    ) -> tuple[HarnessSessionDriver, SessionHandle, dict[str, Any]]:
        """一站式签发 Per-Session MCP 网关、选择异构驱动并启动受管会话。"""
        mcp_role = resolve_canonical_mcp_role(role)
        # 本地文件只读 != MCP 写数据库工具只读：治理/参谋角色需本地只读但放行各自落库工具；仅探索者只读冷却拍锁 MCP 写工具
        eff_mcp_readonly = (
            bool(mcp_readonly)
            if mcp_readonly is not None
            else (mcp_role == "explorer" and bool(readonly) and str(phase).upper() != "CONFERENCE_FORK")
        )
        if resume_ref and resume_ref.harness and not resume_ref.broken:
            cand = ModelCandidate(harness=resume_ref.harness, model=resume_ref.model)
        elif explicit_candidate is not None:
            cand = explicit_candidate
        else:
            cand = self.select_candidate(role=role, seed_key=seed_key, avoid_models=avoid_models)

        gw_reg = self._gw.register_session(
            session_id=logical_sid,
            workspace_root=str(self._ws),
            role=mcp_role,
            node_id=node_id,
            review_id=review_id,
            conference_id=conference_id,
            phase=phase,
            readonly=eff_mcp_readonly,
            static_holiday_declaration=static_holiday_declaration,
            include_phase0_external_tools=include_phase0_external_tools,
        )
        base_prompt = load_role_prompt_md(role, variant=prompt_variant)
        full_prompt = f"{base_prompt}\n\n{extra_system_prompt}".strip() if extra_system_prompt else base_prompt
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
                    system_prompt_md=full_prompt,
                    node_id=node_id,
                    review_id=review_id,
                    conference_id=conference_id,
                    readonly=readonly,
                    zero_local_tools=zero_local_tools,
                    allow_web_search=allow_web_search,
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
        extra_system_prompt: str = "",
    ) -> tuple[HarnessSessionDriver, SessionHandle, dict[str, Any], str]:
        """为双场无主席海报会（S1/S2）跨进程无损分叉已封存探索者本体；失败时诚实标注降级原因。"""
        logical_sid = f"conf_{conference_id}_s{session_num}_{node_id}"
        gw_reg = self._gw.register_session(
            session_id=logical_sid,
            workspace_root=str(self._ws),
            role="explorer",
            node_id=node_id,
            conference_id=conference_id,
            phase="CONFERENCE_FORK",
            readonly=True,
            include_phase0_external_tools=False,
        )
        parent_ref = self._store.find_latest_for_node(node_id, role="explorer")
        trace_path = str(self._ws / ".greatwall_runtime" / "traces" / f"{logical_sid}.jsonl")
        clean_root = str(self._ws / ".greatwall_runtime" / "conf_forks" / logical_sid)

        if parent_ref and parent_ref.native_session_id and parent_ref.resumable and not parent_ref.broken:
            drv = self.get_driver(parent_ref.harness)
            try:
                handle = drv.fork_session(
                    parent_ref,
                    new_logical_sid=logical_sid,
                    new_cwd=str(seat_sandbox_dir),
                    new_mcp_url=gw_reg["url"],
                    readonly=True,
                    extra_system_prompt=extra_system_prompt,
                    clean_root=clean_root,
                    trace_jsonl_path=trace_path,
                )
                return drv, handle, gw_reg, f"NATIVE_OR_CLONE_FORK:{parent_ref.harness}"
            except Exception as exc:
                # 绝不偷偷静默降级谎称零影响，明确返回降级原因码供遥测与日志审计
                fallback_tag = f"FORK_FALLBACK_COLD:{parent_ref.harness}:{type(exc).__name__}"
        else:
            fallback_tag = "FORK_FALLBACK_NO_PARENT_REF"

        # 诚实降级路径：以只读新会话挂载海报会 5 工具 MCP（仍受只读物理隔离保护）
        cand = self.select_candidate(role="conference_participant", seed_key=logical_sid)
        drv = self.get_driver(cand.harness)
        part_prompt = load_role_prompt_md("conference_participant")
        if extra_system_prompt:
            part_prompt = f"{part_prompt}\n\n{extra_system_prompt}".strip()
        try:
            handle = drv.open_session(
                SessionSpec(
                    logical_sid=logical_sid,
                    role="explorer",
                    cwd=str(seat_sandbox_dir),
                    workspace_root=str(self._ws),
                    mcp_url=gw_reg["url"],
                    model=cand.model,
                    system_prompt_md=part_prompt,
                    node_id=node_id,
                    conference_id=conference_id,
                    readonly=True,
                    trace_jsonl_path=trace_path,
                    clean_root=clean_root,
                )
            )
            return drv, handle, gw_reg, fallback_tag
        except Exception:
            self._gw.unregister_session(logical_sid)
            raise

    def get_resumable_ref(self, logical_sid: str) -> PersistedSessionRef | None:
        """查询已持久化且可安全复用的原生会话引用（支撑伴随跨阶段 resume 保 KV Cache）。"""
        ref = self._store.get(str(logical_sid or ""))
        if ref and ref.native_session_id and ref.resumable and not ref.broken:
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
