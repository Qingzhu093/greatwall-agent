"""GreatWall v0.5 微观探索者全生命周期执行引擎（`daemon/explorer_runner.py`）。

1:1 零缩水还原原版 `dsh_plugin/lib/pair_lifecycle.js` + `host/reflect_dialogue.js` + `host/context_holiday.js`：
1. `PRE_SPAWN` 伴随整备：覆盖非根节点与 `SYNTHESIS` 跨树合体初代（清 #25），正式渲染 `companion_pre_spawn.md`（清 #2）；
2. 0% 高信噪比开局契约：子题全卷 `question_goal_md` 零截断 + 活跃仪器手册 + 预克隆目录 + 粗粒度节律条（清 #5）；
3. 37% 1–3 轮苏格拉底元反思：先与内核同步权威压力防 `ERR_LOCKED`（清 #24）→ 切只读锁 → 导出 `.greatwall_trace/` →
   完整 `companion_reflect_37.md` + 完整 `INDEX.md` + Round 1 网关锁解锁工具 + 累计多轮问答 + 解锁诊断回喂探索者（清 #2, #3）；
4. 62% 双拍脱锚夜科学绿洲：Turn 1 `HOLIDAY_BUFFER` 脱锚发散 → Turn 2 `HOLIDAY_52` 单机制翻译落盘 → 复工首拍提醒对拍全馆（清 #4）；
5. 85% 全程只读双拍传灯仪式：隐形 Git 快照 → Turn 1 终生自省 → Turn 2 导师亲笔《传灯遗嘱》 + 空回复补发 1 次 + Turn 1 保底回退，绝不擅自恢复写权（清 #1）；
6. 退修短槽首轮自然退场（清 #6）、续推文案零误导（清 #26）、规范落库 `provider+harness+model+effective_context_window`（清 #27）；
7. 严格收尾顺序：先导出轨迹（含崩溃路径）→ 伴随封存 → 最后释放槽位并按需收口 `operator_finish_node_jobs`（清 #23）；
8. 全院唯一 420s 流式静止看门狗（`TurnLivenessPolicy`），彻底废除整轮短墙钟硬杀。
"""

from __future__ import annotations

import threading
import uuid
from pathlib import Path
from typing import Any, Callable

from ..mcp_server.control_plane.shared_policies import DEFAULT_WATERMARKS, WatermarkThresholds
from ..mcp_server.control_plane_dispatch import dispatch_control_call, run_readonly_query
from ..mcp_server.db_schema import resolve_storage_paths
from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from ..runtime.contracts import (
    HarnessSessionDriver,
    SessionHandle,
    UnifiedTurnResult,
    UsageSnapshot,
    resolve_role_view,
)
from ..runtime.hardening import create_hidden_git_snapshot, redact_sensitive_text
from ..runtime.liveness import DEFAULT_IDLE_TIMEOUT_SEC, TurnLivenessPolicy
from ..runtime.trace_projection import export_acp_trace_to_worktree
from .driver_router import MultiHarnessRouter
from .prompt_builders import (
    build_companion_handoff_prompt,
    build_companion_pre_spawn_prompt,
    build_explorer_opening_prompt,
    build_handoff85_turn1_reflect_prompt,
    build_handoff85_turn2_will_prompt,
    build_handoff_empty_retry_prompt,
    build_handoff_single_beat_prompt,
    build_holiday62_turn1_prompt,
    build_holiday62_turn2_prompt,
    build_post_holiday_continue_prompt,
    build_post_reflect_prompt,
    build_reflect37_ask_prompt,
    build_reflect37_explorer_prompt,
    build_reflect37_follow_or_unlock_prompt,
    clip_reflect_turn_text,
    format_reflect37_history_md,
    format_waterline_banner,
)
from ..mcp_server.tools_companion_handoff_helpers import _GENTLE_EXIT_PREFIXES
from .usage_cooldown import ProviderCooldownManager


def _is_gentle_exit_reason(reason: Any) -> bool:
    s = str(reason or "").strip().upper()
    if not s:
        return False
    return any(s.startswith(p) for p in _GENTLE_EXIT_PREFIXES)


class LiveExplorerRegistry:
    """登记当前正在运行的活跃探索者会话，供 Outbox 快泳道热注入 `driver.steer()`、温和退场或安全中止。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active: dict[str, tuple[HarnessSessionDriver, SessionHandle]] = {}
        self._gentle_drains: dict[str, str] = {}

    def register(self, node_id: str, driver: HarnessSessionDriver, handle: SessionHandle) -> None:
        with self._lock:
            self._active[str(node_id)] = (driver, handle)

    def unregister(self, node_id: str) -> None:
        with self._lock:
            self._active.pop(str(node_id), None)
            self._gentle_drains.pop(str(node_id), None)

    def request_gentle_drain(self, node_id: str, reason: str = "") -> bool:
        """标记温和退场请求：不粗暴掐断在途回合，等当前回合自然落袋后切只读遗嘱并封存。"""
        nid = str(node_id or "").strip()
        if not nid:
            return False
        with self._lock:
            if nid not in self._active:
                return False
            self._gentle_drains[nid] = str(reason or "DRAIN_AND_STOP_NODE")
            return True

    def pop_gentle_drain(self, node_id: str) -> str:
        with self._lock:
            return self._gentle_drains.pop(str(node_id), "")

    def get(self, node_id: str) -> tuple[HarnessSessionDriver, SessionHandle] | None:
        with self._lock:
            return self._active.get(str(node_id))

    def is_running(self, node_id: str) -> bool:
        with self._lock:
            return str(node_id) in self._active

    def list_node_ids(self) -> list[str]:
        with self._lock:
            return list(self._active.keys())

    def steer_node(self, node_id: str, message_text: str) -> bool:
        pair = self.get(node_id)
        if not pair:
            return False
        drv, handle = pair
        return drv.steer(handle, message_text)

    def cancel_node(self, node_id: str, *, reason: str = "cancelled") -> bool:
        pair = self.get(node_id)
        if not pair:
            return False
        drv, handle = pair
        drv.cancel(handle, reason=reason)
        return True


class ExplorerLifecycleRunner:
    """单探索节点完整生命周期控制器（支持四家任意异构组合：探索者与伴随导师可分属不同 Harness）。"""

    def __init__(
        self,
        *,
        workspace_root: str | Path,
        router: MultiHarnessRouter,
        gateway: SessionMcpGateway,
        cooldowns: ProviderCooldownManager,
        live_registry: LiveExplorerRegistry,
        watermarks: WatermarkThresholds = DEFAULT_WATERMARKS,
        owner_id: str = "",
        slot_cap: int = 6,
        idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self._ws = Path(workspace_root).resolve()
        self._router = router
        self._gw = gateway
        self._cooldowns = cooldowns
        self._live = live_registry
        self._wm = watermarks
        self._owner_id = str(owner_id or "").strip()
        self._slot_cap = max(1, int(slot_cap or 6))
        self._liveness = TurnLivenessPolicy(idle_timeout_sec=float(idle_timeout_sec or DEFAULT_IDLE_TIMEOUT_SEC))
        self._log = on_log or (lambda _m: None)

    def _cp(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        payload = {"workspace_root": str(self._ws), **params}
        res = dispatch_control_call(method, payload)
        return res if isinstance(res, dict) else {"ok": False, "error": str(res)}

    def _read_node_runtime_state(self, node_id: str) -> dict[str, Any]:
        """只读读取单节点最新控制态与节律标记（零写锁，防将人类接管误判为崩溃）。"""
        paths = resolve_storage_paths(str(self._ws), create_dirs=False)
        if not paths["db_path"].is_file():
            return {}
        try:
            def _q(conn: Any) -> dict[str, Any]:
                row = conn.execute(
                    """SELECT node_status, control_state, control_generation,
                              first_reflection_unlocked, holiday_completed,
                              is_revise_leaf, revision_mode, pressure_tokens,
                              effective_context_window, pending_handoff_reason
                       FROM lineage_nodes WHERE node_id = ?""",
                    (str(node_id),),
                ).fetchone()
                return dict(row) if row else {}

            return run_readonly_query(paths["db_path"], _q)
        except Exception:
            return {}

    def _drain_pending_advisor_notes(self, node_id: str) -> str:
        """开局与每回合间读取并核销待投递的人类导师/总控便签，避免滞留 DB 黑洞。"""
        res = self._cp("control_plane/operator_notes", {"node_id": node_id})
        notes = ((res.get("data") or {}) if isinstance(res.get("data"), dict) else res).get("notes") or []
        if not isinstance(notes, list) or not notes:
            return ""
        lines: list[str] = []
        for item in notes:
            if not isinstance(item, dict):
                continue
            body = str(item.get("note_md") or item.get("message") or item.get("text") or "").strip()
            nid = str(item.get("id") or item.get("note_id") or "").strip()
            if body:
                lines.append(f"- {body}")
            if nid:
                self._cp("control_plane/operator_ack_note", {"node_id": node_id, "note": {"id": nid}})
        if not lines:
            return ""
        return "\n\n### 来自人类研究者的实时便签\n" + "\n".join(lines) + "\n"

    def _observe_turn_limit(self, handle: SessionHandle, res: UnifiedTurnResult) -> bool:
        """统一向全院 ProviderCooldownManager 登记伴随回合触发的限流或人机验证，避免静默撞墙。"""
        if res.stop_reason == "validation_required":
            self._cooldowns.pause_for_human_validation(harness=handle.harness, reason=res.error_message)
            return True
        if res.stop_reason == "usage_limit":
            self._cooldowns.record_usage_limit(
                harness=handle.harness,
                model=handle.model,
                reset_at_iso=res.reset_at_iso,
                code=res.error_code or "QUOTA_EXHAUSTED",
                reason=res.error_message,
            )
            return True
        if res.ok:
            self._cooldowns.record_success(harness=handle.harness, model=handle.model)
        return False

    def _open_companion_session(
        self,
        *,
        node_id: str,
        question_id: str,
        wt: Path,
        seed_key: str,
        phase: str = "NORMAL",
        force_fresh: bool = False,
    ) -> tuple[HarnessSessionDriver, SessionHandle, str]:
        """按确定性 ID `gw-comp-<node_id>` 原生 resume 复用伴随会话；若原伴随模型正在限流冷却，自动切换池中健康异构模型防死锁。"""
        comp_sid = f"gw-comp-{node_id}"
        resume_ref = None if force_fresh else self._router.get_resumable_ref(comp_sid)
        if resume_ref is not None:
            avail, reason = self._cooldowns.is_available(resume_ref.harness, resume_ref.model)
            if not avail:
                self._log(
                    f"[companion:{node_id}] 原伴随模型 {resume_ref.harness}/{resume_ref.model} 冷却中 ({reason})，自动热切健康异构模型"
                )
                resume_ref = None
        view = resolve_role_view("lineage_companion", phase=phase)
        try:
            drv, handle, gw_reg = self._router.open_role_session(
                logical_sid=comp_sid,
                role="lineage_companion",
                cwd=wt,
                seed_key=seed_key,
                node_id=node_id,
                question_id=question_id,
                phase=phase,
                view=view,
                resume_ref=resume_ref,
            )
        except Exception:
            if resume_ref is None:
                raise
            # 原生 resume 异常时自动退回同 ID 新建会话（稳健不卡死）
            drv, handle, gw_reg = self._router.open_role_session(
                logical_sid=comp_sid,
                role="lineage_companion",
                cwd=wt,
                seed_key=seed_key,
                node_id=node_id,
                question_id=question_id,
                phase=phase,
                view=view,
            )
        # 根治 #36：伴随模型一旦选定立即落库 assigned_model_json["lineage_companion"]，
        # 保证 PRE_SPAWN 先于探索者出生时，探索者能 100% 看到并双向对称反同构避开伴随模型！
        route_meta = gw_reg.get("model_route") if isinstance(gw_reg, dict) else {}
        self._cp(
            "control_plane/record_node_model_binding",
            {
                "node_id": node_id,
                "role": "lineage_companion",
                "binding": {
                    "model_id": str((route_meta or {}).get("model_id") or f"{handle.harness}/{handle.model}"),
                    "provider": handle.harness,
                    "harness": handle.harness,
                    "model": handle.model,
                    "routing_reason": str((route_meta or {}).get("routing_reason") or ""),
                },
            },
        )
        return drv, handle, comp_sid

    def _resolve_worktree_dir(self, node: dict[str, Any]) -> Path:
        raw = str(node.get("worktree_abs_path") or node.get("worktree_path") or "").strip()
        if raw:
            p = Path(raw)
            if not p.is_absolute():
                p = self._ws / p
            p.mkdir(parents=True, exist_ok=True)
            return p
        p = self._ws / "worktrees" / str(node.get("node_id") or "node")
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _export_trace_if_exists(self, exp_handle: SessionHandle, wt: Path, *, stage: str) -> str:
        if exp_handle.trace_jsonl_path and Path(exp_handle.trace_jsonl_path).is_file():
            try:
                proj = export_acp_trace_to_worktree(
                    exp_handle.trace_jsonl_path, wt, stage=stage, session_id=exp_handle.logical_sid
                )
                return str(proj.get("indexMarkdown") or "")
            except Exception:
                return ""
        return ""

    def run_pre_spawn_briefing(self, node: dict[str, Any], *, force: bool = False) -> str:
        """节点启程前由 `lineage_companion` 只读梳理战略聚焦并调 `save_spawn_guidance`（覆盖 SYNTHESIS 初代 #25）。"""
        node_id = str(node.get("node_id") or "")
        question_id = str(node.get("question_id") or "Q1")
        parent_id = str(node.get("parent_node_id") or "").strip()
        branch_kind = str(node.get("branch_kind") or "PURE").strip().upper()
        existing_guidance = str(node.get("spawn_guidance_md") or "").strip()
        if not force and existing_guidance:
            return existing_guidance
        # 根治 #25：SYNTHESIS 跨树合体初代虽无单 parent_node_id，但必须经过伴随 PRE_SPAWN 融合双亲上下文！
        if not force and not parent_id and branch_kind != "SYNTHESIS":
            return ""
        wt = self._resolve_worktree_dir(node)
        drv, handle, sid = self._open_companion_session(
            node_id=node_id, question_id=question_id, wt=wt, seed_key=f"prespawn:{node_id}", phase="NORMAL"
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = build_companion_pre_spawn_prompt(node)
            res = drv.run_turn(handle, prompt, liveness=self._liveness)
            sigs = self._gw.drain_turn_signals(sid)
            saved = any(s.get("tool") == "save_spawn_guidance" and s.get("ok") for s in sigs)
            if not saved and res.ok:
                drv.run_turn(
                    handle,
                    "尚未收到 `save_spawn_guidance` 成功回执，请调用该工具保存开局笔记与占坑声明。",
                    liveness=self._liveness,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                saved = any(s.get("tool") == "save_spawn_guidance" and s.get("ok") for s in sigs2)
            # 优先从 DB 回读落盘后的真实 spawn_guidance_md（回退 assistant_text）
            if saved:
                paths = resolve_storage_paths(str(self._ws), create_dirs=False)
                if paths["db_path"].is_file():
                    try:
                        def _q_g(conn: Any) -> str:
                            row = conn.execute("SELECT spawn_guidance_md FROM lineage_nodes WHERE node_id=?", (node_id,)).fetchone()
                            return str(row["spawn_guidance_md"] or "") if row else ""
                        db_g = run_readonly_query(paths["db_path"], _q_g).strip()
                        if db_g:
                            return db_g
                    except Exception:
                        pass
            return (res.assistant_text or "").strip()
        finally:
            self._router.close_role_session(drv, handle)

    def run_handoff_with_companion(
        self,
        node: dict[str, Any],
        *,
        mode: str = "HANDOFF_SEAL",
        explorer_summary_md: str = "",
        latest_blackbox: str = "",
        interrupt_reason: str = "",
        extra_instruction: str = "",
    ) -> dict[str, Any]:
        """由伴随导师在 85% 交班、退修收尾或崩溃抢救后完成微仓库 Git Push 封存与按需送审（遇单家限流自动热切健康异构模型完成封存）。"""
        node_id = str(node.get("node_id") or "")
        question_id = str(node.get("question_id") or "Q1")
        wt = self._resolve_worktree_dir(node)
        prompt = build_companion_handoff_prompt(
            node,
            mode=mode,
            explorer_summary_md=explorer_summary_md,
            latest_blackbox=latest_blackbox,
            interrupt_reason=interrupt_reason,
            extra_instruction=extra_instruction,
        )
        last_reply = ""
        last_signals: list[dict[str, Any]] = []
        for attempt in range(2):
            drv, handle, sid = self._open_companion_session(
                node_id=node_id,
                question_id=question_id,
                wt=wt,
                seed_key=f"handoff:{node_id}:{mode}:a{attempt}",
                phase="NORMAL",
                force_fresh=(attempt > 0),
            )
            hit_limit = False
            try:
                self._gw.drain_turn_signals(sid)
                res = drv.run_turn(handle, prompt, liveness=self._liveness)
                hit_limit = self._observe_turn_limit(handle, res)
                signals = self._gw.drain_turn_signals(sid)
                sealed = any(s.get("tool") == "submit_node_handoff" and s.get("ok") for s in signals)
                if not sealed and res.ok:
                    res2 = drv.run_turn(
                        handle,
                        "尚未收到 `submit_node_handoff` 成功回执，请核对必填参数后重新调用以完成封存。",
                        liveness=self._liveness,
                    )
                    hit_limit = hit_limit or self._observe_turn_limit(handle, res2)
                    signals2 = self._gw.drain_turn_signals(sid)
                    signals.extend(signals2)
                    sealed = any(s.get("tool") == "submit_node_handoff" and s.get("ok") for s in signals2)
                last_reply = (res.assistant_text or "")[:1000]
                last_signals = signals
                if sealed:
                    return {"ok": True, "sealed": True, "reply": last_reply, "signals": last_signals}
            finally:
                self._router.close_role_session(drv, handle, archive=(not hit_limit))
            if not hit_limit:
                break
            self._log(f"[companion:{node_id}] 交班封存遭遇限流，已登记冷却，自动切换池中健康异构伴随重试 (attempt={attempt + 2}/2)")
        return {"ok": False, "sealed": False, "reply": last_reply, "signals": last_signals}

    def _run_reflect_37(
        self,
        node: dict[str, Any],
        exp_drv: HarnessSessionDriver,
        exp_handle: SessionHandle,
        wt: Path,
        *,
        usage: UsageSnapshot | None = None,
        wm: WatermarkThresholds | None = None,
        max_rounds: int = 3,
    ) -> dict[str, Any]:
        """1:1 还原 37% 科研导师同行研讨（1–3 轮）：同步 DB 水位防锁死 + 完整模板 + 完整 INDEX.md + 解锁诊断回喂。"""
        node_id = str(node.get("node_id") or "")
        question_id = str(node.get("question_id") or "Q1")
        self._log(f"[explorer:{node_id}] 触及 37% 反思水位，同步 DB 水位并切换只读锁启动 37% 导师研讨")

        # 根治 #24 / #45：切入 REFLECT_37 前使用本节点专属 node_wm 有效窗口同步落库压力，绝不回弹 360k
        if usage is not None and usage.context_used_tokens > 0:
            eff_win = (wm or self._wm).effective_window(int(usage.context_window_size or 0))
            self._cp(
                "control_plane/sync_pressure",
                {
                    "node_id": node_id,
                    "pressure_tokens": int(usage.context_used_tokens),
                    "context_window_tokens": int(usage.context_window_size or 0) or None,
                    "effective_context_window": eff_win,
                },
            )

        self._gw.set_session_phase(exp_handle.logical_sid, phase="REFLECT_37", readonly=True)
        exp_drv.set_readonly(exp_handle, True, phase="REFLECT_37")

        index_md = self._export_trace_if_exists(exp_handle, wt, stage="REFLECT_37")

        # Round 1 物理切相位 REFLECT_37_ASK：静态保留 Schema 守护 KV Cache，执行层物理禁调 record_reflection_and_unlock_pull
        comp_drv, comp_handle, comp_sid = self._open_companion_session(
            node_id=node_id, question_id=question_id, wt=wt, seed_key=f"reflect37:{node_id}", phase="REFLECT_37_ASK"
        )
        dialogue_turns: list[dict[str, str]] = []
        unlocked = False
        diagnosis_summary_md = ""
        verdict_3state = ""
        try:
            self._gw.drain_turn_signals(comp_sid)
            ask_prompt = build_reflect37_ask_prompt(node, index_markdown=index_md)
            c_res = comp_drv.run_turn(comp_handle, ask_prompt, liveness=self._liveness)
            question = (c_res.assistant_text or "").strip()
            if not question:
                c_retry = comp_drv.run_turn(
                    comp_handle,
                    "你已读完上下文但尚未向探索者发出提问，请直接用文字提出 1–2 个针对前段工作的启发问题。",
                    liveness=self._liveness,
                )
                question = (c_retry.assistant_text or "").strip()

            # 第 1 问发出后放开伴随完整工具集（允许 Round 2 起达成共识即刻解锁）
            self._gw.set_session_phase(comp_sid, phase="NORMAL", readonly=False)
            for rd in range(1, max(1, int(max_rounds)) + 1):
                if not question:
                    break
                exp_prompt = build_reflect37_explorer_prompt(rd, question)
                e_res = exp_drv.run_turn(exp_handle, exp_prompt, liveness=self._liveness)
                answer = (e_res.assistant_text or "").strip()
                dialogue_turns.append(
                    {
                        "question": clip_reflect_turn_text(question),
                        "answer": clip_reflect_turn_text(answer or "(探索者未返回文本，按已有轨迹与工件客观诊断)"),
                    }
                )
                is_final = rd >= max_rounds or not answer
                self._gw.drain_turn_signals(comp_sid)
                follow_prompt = build_reflect37_follow_or_unlock_prompt(
                    node_id=node_id,
                    round_idx=rd,
                    max_rounds=max_rounds,
                    dialogue_turns=dialogue_turns,
                    is_final=is_final,
                )
                c_next = comp_drv.run_turn(comp_handle, follow_prompt, liveness=self._liveness)
                sigs = self._gw.drain_turn_signals(comp_sid)
                hit = next((s for s in sigs if s.get("tool") == "record_reflection_and_unlock_pull" and s.get("ok")), None)
                if hit is not None:
                    unlocked = True
                    sig_data = hit.get("data") if isinstance(hit.get("data"), dict) else {}
                    diagnosis_summary_md = str(sig_data.get("diagnosis_summary_md") or "").strip()
                    verdict_3state = str(sig_data.get("verdict_3state") or "").strip()
                    break
                if is_final:
                    break
                question = (c_next.assistant_text or "").strip()

            # 兜底强制收口：无论对话进行了 0 轮还是 1–3 轮，只要结束时尚未落库解锁，带完整历史收口
            if not unlocked:
                st = self._read_node_runtime_state(node_id)
                if bool(st.get("first_reflection_unlocked")):
                    unlocked = True
                else:
                    final_hist = (
                        format_reflect37_history_md(dialogue_turns)
                        if dialogue_turns
                        else "（探索者在只读研讨回合未返回有效文本，请直接依据前 37% 轨迹与工作台工件做客观诊断）"
                    )
                    self._gw.drain_turn_signals(comp_sid)
                    comp_drv.run_turn(
                        comp_handle,
                        f'反思对话已结束，但尚未收到解锁回执。请基于以下对话调用 `record_reflection_and_unlock_pull(node_id="{node_id}", ...)` 完成落库解锁：\n\n{final_hist}',
                        liveness=self._liveness,
                    )
                    sigs_fb = self._gw.drain_turn_signals(comp_sid)
                    hit_fb = next(
                        (s for s in sigs_fb if s.get("tool") == "record_reflection_and_unlock_pull" and s.get("ok")), None
                    )
                    if hit_fb is not None:
                        unlocked = True
                        sig_data = hit_fb.get("data") if isinstance(hit_fb.get("data"), dict) else {}
                        diagnosis_summary_md = str(sig_data.get("diagnosis_summary_md") or "").strip()
                        verdict_3state = str(sig_data.get("verdict_3state") or "").strip()
                    else:
                        unlocked = bool(self._read_node_runtime_state(node_id).get("first_reflection_unlocked"))
        finally:
            self._router.close_role_session(comp_drv, comp_handle)
            self._gw.set_session_phase(exp_handle.logical_sid, phase="NORMAL", readonly=False)
            exp_drv.set_readonly(exp_handle, False, phase="NORMAL")

        # 若信号未带出诊断正文，尝试只读从 DB lineage_nodes.reflections_json 捞取最新反思诊断文本
        if unlocked and not diagnosis_summary_md:
            paths = resolve_storage_paths(str(self._ws), create_dirs=False)
            if paths["db_path"].is_file():
                try:
                    def _q_diag(conn: Any) -> str:
                        row = conn.execute(
                            "SELECT reflections_json FROM lineage_nodes WHERE node_id = ?",
                            (node_id,),
                        ).fetchone()
                        if not row or not row["reflections_json"]:
                            return ""
                        items = json.loads(str(row["reflections_json"]) or "[]")
                        if isinstance(items, list) and items:
                            last = items[-1]
                            if isinstance(last, dict):
                                return str(last.get("diagnosis_summary_md") or "")
                        return ""
                    diagnosis_summary_md = run_readonly_query(paths["db_path"], _q_diag).strip()
                except Exception:
                    pass

        return {
            "unlocked": unlocked,
            "rounds_completed": len(dialogue_turns),
            "verdict_3state": verdict_3state,
            "diagnosis_summary_md": diagnosis_summary_md,
        }

    def _run_holiday_62(
        self,
        node: dict[str, Any],
        exp_drv: HarnessSessionDriver,
        exp_handle: SessionHandle,
    ) -> dict[str, Any]:
        """1:1 还原 62% 双拍脱锚夜科学绿洲（支持按内核 turns_completed 断电幂等续跑）。"""
        node_id = str(node.get("node_id") or "")
        self._log(f"[explorer:{node_id}] 触及 62% 夜科学水位，进入双拍脱锚夜科学绿洲")
        b_res = self._cp("control_plane/begin_context_holiday", {"node_id": node_id, "threshold": float(self._wm.holiday_ratio)})
        b_data = b_res.get("data") if isinstance(b_res.get("data"), dict) else {}
        if bool(b_data.get("holiday_completed")):
            return {"ok": True, "already_completed": True, "holiday_prompt_id": str(b_data.get("holiday_prompt_id") or "")}
        card_prompt = str(b_data.get("prompt") or "").strip()
        card_id = str(b_data.get("holiday_prompt_id") or "")
        turns_done = max(0, int(b_data.get("turns_completed") or 0))
        pct_label = f"{round(float(self._wm.holiday_ratio or 0.62) * 100)}%"
        sigs: list[dict[str, Any]] = []
        bet_ok = False
        try:
            for turn in range(turns_done + 1, 3):
                if turn == 1:
                    self._gw.set_session_phase(exp_handle.logical_sid, phase="HOLIDAY_BUFFER", readonly=True, mount_holiday_bet=False)
                    exp_drv.set_readonly(exp_handle, True, phase="HOLIDAY_BUFFER")
                    t1_prompt = build_holiday62_turn1_prompt(pct_label=pct_label, card_prompt=card_prompt)
                    r1 = exp_drv.run_turn(exp_handle, t1_prompt, liveness=self._liveness)
                    if not r1.ok:
                        return {"ok": False, "holiday_prompt_id": card_id, "turn_result": r1}
                    self._cp("control_plane/advance_context_holiday", {"node_id": node_id, "completed_turn": 1})
                else:
                    self._gw.set_session_phase(exp_handle.logical_sid, phase="HOLIDAY_52", readonly=True, mount_holiday_bet=True)
                    exp_drv.set_readonly(exp_handle, True, phase="HOLIDAY_52")
                    self._gw.drain_turn_signals(exp_handle.logical_sid)

                    # 确定性边界收口：一旦 submit_holiday_bet 已成功落盘，下一拍安全间隙自动收束只读 Turn 2，
                    # 避免模型在尚未离开只读 Turn 2 时直接尝试写码/跑终端白烧上下文窗口！
                    def _stop_after_bet(_u: UsageSnapshot) -> str | None:
                        cur_sigs = self._gw.peek_turn_signals(exp_handle.logical_sid)
                        if any(s.get("tool") == "submit_holiday_bet" and s.get("ok") for s in cur_sigs):
                            return "holiday_bet_submitted"
                        return None

                    r2 = exp_drv.run_turn(
                        exp_handle,
                        build_holiday62_turn2_prompt(),
                        liveness=self._liveness,
                        should_stop_on_step=_stop_after_bet,
                    )
                    sigs = self._gw.drain_turn_signals(exp_handle.logical_sid)
                    bet_ok = any(s.get("tool") == "submit_holiday_bet" and s.get("ok") for s in sigs)
                    if not bet_ok and r2.ok:
                        exp_drv.run_turn(
                            exp_handle,
                            "尚未收到 `submit_holiday_bet` 成功回执，请调用该工具记录本次构想，提交成功后结束本回合即可。",
                            liveness=self._liveness,
                            should_stop_on_step=_stop_after_bet,
                        )
                        sigs2 = self._gw.drain_turn_signals(exp_handle.logical_sid)
                        sigs.extend(sigs2)
                        bet_ok = any(s.get("tool") == "submit_holiday_bet" and s.get("ok") for s in sigs2)
                    self._cp("control_plane/advance_context_holiday", {"node_id": node_id, "completed_turn": 2})
        finally:
            self._gw.set_session_phase(exp_handle.logical_sid, phase="NORMAL", readonly=False, mount_holiday_bet=False)
            exp_drv.set_readonly(exp_handle, False, phase="NORMAL")
        return {"ok": bet_ok, "holiday_prompt_id": card_id, "begin_ok": bool(b_res.get("ok")), "signals": sigs}

    def _run_single_beat_handoff(
        self,
        node: dict[str, Any],
        exp_drv: HarnessSessionDriver,
        exp_handle: SessionHandle,
        wt: Path,
        *,
        kind: str,
        reason: str = "",
        revision_mode: str = "FIX",
    ) -> str:
        """温和退场 / 人类授权提前交班 / 退修自然结束的单拍只读交班摘要。"""
        node_id = str(node.get("node_id") or "")
        create_hidden_git_snapshot(wt, node_id, label="pre_single_handoff")
        self._gw.set_session_phase(exp_handle.logical_sid, phase="HANDOFF_SEAL", readonly=True)
        exp_drv.set_readonly(exp_handle, True, phase="HANDOFF_SEAL")
        prompt = build_handoff_single_beat_prompt(kind=kind, reason=reason, revision_mode=revision_mode)
        r = exp_drv.run_turn(exp_handle, prompt, liveness=self._liveness)
        summary = (r.assistant_text or "").strip()
        if not summary:
            r2 = exp_drv.run_turn(exp_handle, build_handoff_empty_retry_prompt(), liveness=self._liveness)
            summary = (r2.assistant_text or "").strip()
        return summary

    def _run_handoff_85(
        self,
        node: dict[str, Any],
        exp_drv: HarnessSessionDriver,
        exp_handle: SessionHandle,
        wt: Path,
    ) -> tuple[bool, str]:
        """1:1 还原 85% 全程只读双拍传灯仪式（清 #1：Turn 1 停笔自省 → Turn 2 导师落墨《传灯遗嘱》，绝不恢复写权）。"""
        node_id = str(node.get("node_id") or "")
        self._log(f"[explorer:{node_id}] 触及 85% 传灯水位，创建隐形 Git 快照并启动全程只读双拍传灯仪式")
        create_hidden_git_snapshot(wt, node_id, label="pre_handoff_85")

        # 全程锁死 HANDOFF_SEAL 只读态（Turn 1 + Turn 2 绝不恢复写权）
        self._gw.set_session_phase(exp_handle.logical_sid, phase="HANDOFF_SEAL", readonly=True)
        exp_drv.set_readonly(exp_handle, True, phase="HANDOFF_SEAL")

        # Turn 1：停笔自省沉淀“工作直觉”
        r1 = exp_drv.run_turn(exp_handle, build_handoff85_turn1_reflect_prompt(), liveness=self._liveness)
        reflect_t1_text = (r1.assistant_text or "").strip()

        # Turn 2：导师视角亲笔落墨《传灯遗嘱》
        r2 = exp_drv.run_turn(exp_handle, build_handoff85_turn2_will_prompt(), liveness=self._liveness)
        will_text = (r2.assistant_text or "").strip()

        # 双保险：空回复干净补发 1 次，二次仍空则保底回退至 Turn 1 自省不丢洞见
        if not will_text:
            r2_retry = exp_drv.run_turn(exp_handle, build_handoff_empty_retry_prompt(), liveness=self._liveness)
            will_text = (r2_retry.assistant_text or "").strip()
        if not will_text and reflect_t1_text:
            will_text = reflect_t1_text
        if not will_text:
            will_text = "（已达交班水位，请伴随导师直接依据工作树最新工件与正式观测完成清醒交班封存）"

        # 按长城三层分离制度：探索者退出后由伴随导师调 submit_node_handoff 完成微仓库封存
        return False, will_text

    def _sync_pressure_to_db(
        self,
        node_id: str,
        question_id: str,
        usage: UsageSnapshot,
        prev_used: int,
        *,
        wm: WatermarkThresholds | None = None,
    ) -> tuple[int, dict[str, Any]]:
        cur = int(usage.context_used_tokens or 0)
        raw_win = int(usage.context_window_size or 0)
        eff_win = (wm or self._wm).effective_window(raw_win)
        if cur <= 0:
            return prev_used, {}
        delta = max(0, cur - prev_used)
        sync_res = self._cp(
            "control_plane/sync_pressure",
            {
                "node_id": node_id,
                "pressure_tokens": cur,
                "context_window_tokens": raw_win or None,
                "effective_context_window": eff_win,
            },
        )
        if delta > 0 and question_id:
            self._cp("control_plane/record_subproblem_tokens", {"question_id": question_id, "delta_tokens": delta})
        row_data = sync_res.get("data") if isinstance(sync_res.get("data"), dict) else {}
        return cur, row_data

    def run_explorer_node(
        self,
        node: dict[str, Any],
        *,
        stop_event: threading.Event,
        snap: dict[str, Any] | None = None,
        slot_cap: int | None = None,
        max_explore_turns: int | None = None,
    ) -> dict[str, Any]:
        """运行单个探索节点的完整生命周期（1:1 零缩水还原，先伴随封存再释放槽位）。"""
        node_id = str(node.get("node_id") or "")
        qid = str(node.get("question_id") or "Q1")
        wt = self._resolve_worktree_dir(node)
        db_state = self._read_node_runtime_state(node_id)
        is_revise_slot = bool(
            node.get("is_revise_leaf")
            or db_state.get("is_revise_leaf")
            or str(node.get("node_status") or db_state.get("node_status") or "").upper() == "ACTIVE_REVISING"
            or str(node.get("claimed_lead_kind") or "").upper() == "REVISE_MANUSCRIPT"
        )
        revision_mode = str(node.get("revision_mode") or db_state.get("revision_mode") or "FIX").strip().upper()
        eff_slot_cap = max(1, int(slot_cap or (snap.get("slot_cap") if isinstance(snap, dict) else 0) or self._slot_cap))

        # 槽位准入台账（仅守护进程传入 owner_id 时生效，兼容单节点专项测试直调）
        launch_id = f"launch-{uuid.uuid4().hex[:8]}"
        slot_admitted = False
        if self._owner_id:
            ctrl_gen = int(node.get("control_generation") or db_state.get("control_generation") or 0)
            slot_tier = (
                "revise_short"
                if is_revise_slot
                else ("human_reserve" if (node.get("is_human_reserve") or node.get("operator_named")) else "normal")
            )
            admit = self._cp(
                "control_plane/operator_slot_admit",
                {
                    "node_id": node_id,
                    "owner_id": self._owner_id,
                    "launch_id": launch_id,
                    "control_generation": ctrl_gen,
                    "slot_tier": slot_tier,
                    "slot_cap": eff_slot_cap,
                },
            )
            if not bool(((admit.get("data") or {}) if isinstance(admit.get("data"), dict) else admit).get("admitted")):
                return {"ok": False, "node_id": node_id, "status": "slot_not_admitted"}
            slot_admitted = True

        # 整条链路放进外层 try/finally：确保无论成败，一定先伴随封存，最后才释放控制面槽位（清 #23）！
        try:
            pre_brief = str(node.get("spawn_guidance_md") or "").strip()
            if not is_revise_slot and not pre_brief:
                try:
                    pre_brief = self.run_pre_spawn_briefing(node)
                except Exception as exc:
                    self._log(f"[explorer:{node_id}] PRE_SPAWN 伴随简报异常（继续启程）: {redact_sensitive_text(exc)}")

            logical_sid = f"gw-exp-{node_id}"
            resume_ref = self._router.get_resumable_ref(logical_sid)
            role_key = "reviser" if is_revise_slot else "explorer"
            view = resolve_role_view(role_key, phase="NORMAL")
            exp_drv, exp_handle, exp_gw_reg = self._router.open_role_session(
                logical_sid=logical_sid,
                role=role_key,
                prompt_variant=role_key,
                cwd=wt,
                seed_key=f"explorer:{node_id}",
                node_id=node_id,
                question_id=qid,
                phase="NORMAL",
                view=view,
                resume_ref=resume_ref,
            )

            exp_route_meta = exp_gw_reg.get("model_route") if isinstance(exp_gw_reg, dict) else {}
            routed_eff_win = int((exp_route_meta or {}).get("effective_context_window") or 0)
            routed_safe_handoff = float((exp_route_meta or {}).get("safe_handoff_pct") or 0.0)
            raw_node_win = int(node.get("effective_context_window") or db_state.get("effective_context_window") or 0)
            eff_window = self._wm.effective_window(routed_eff_win or raw_node_win)
            if routed_eff_win > 0:
                eff_window = min(eff_window, routed_eff_win)
            node_wm = WatermarkThresholds(
                reflect_ratio=self._wm.reflect_ratio,
                holiday_ratio=self._wm.holiday_ratio,
                handoff_ratio=(
                    min(self._wm.handoff_ratio, routed_safe_handoff)
                    if (0.55 <= routed_safe_handoff < 1.0)
                    else self._wm.handoff_ratio
                ),
                window_cap_tokens=eff_window,
                min_measured_tokens=self._wm.min_measured_tokens,
            )
            # 根治 #27 / #36：规范落库 model_id + provider + harness + model + effective_context_window + routing_reason
            self._cp(
                "control_plane/record_node_model_binding",
                {
                    "node_id": node_id,
                    "role": "explorer",
                    "binding": {
                        "model_id": str((exp_route_meta or {}).get("model_id") or f"{exp_handle.harness}/{exp_handle.model}"),
                        "provider": exp_handle.harness,
                        "harness": exp_handle.harness,
                        "model": exp_handle.model,
                        "effective_context_window": eff_window,
                        "routing_reason": str((exp_route_meta or {}).get("routing_reason") or ""),
                    },
                },
            )
            self._live.register(node_id, exp_drv, exp_handle)

            reflected_37 = bool(node.get("first_reflection_unlocked") or db_state.get("first_reflection_unlocked") or is_revise_slot)
            holiday_62_done = bool(node.get("holiday_completed") or db_state.get("holiday_completed") or is_revise_slot)
            handoff_85_done = False
            prev_used = max(0, int(node.get("pressure_tokens") or db_state.get("pressure_tokens") or 0))
            latest_pressure_pct = prev_used / float(max(1, eff_window))
            zero_tool_short_streak = 0
            reflect_37_attempts = 0
            revise_zero_edit_nudged = False
            last_summary = ""
            latest_blackbox = ""
            outcome_status = "completed"
            transient_retries = 0
            keep_unarchived = False
            need_companion_handoff = False

            initial_notes = self._drain_pending_advisor_notes(node_id)
            next_prompt = build_explorer_opening_prompt(
                node,
                snap=snap,
                worktree_abs_path=wt,
                eff_window=eff_window,
                spawn_guidance_md=pre_brief,
                is_revise_slot=is_revise_slot,
                revision_mode=revision_mode,
                is_resuming_progress=(prev_used > 0),
                initial_advisor_notes=initial_notes,
            )

            try:
                turn_no = 0
                while max_explore_turns is None or turn_no < max(1, int(max_explore_turns)):
                    turn_no += 1
                    if stop_event.is_set():
                        outcome_status = "stopped_by_daemon"
                        keep_unarchived = True
                        break

                    live_st = self._read_node_runtime_state(node_id)
                    ctrl_st = str(live_st.get("control_state") or "AUTO_RUNNING")
                    pend_reason = str(live_st.get("pending_handoff_reason") or "")
                    if ctrl_st in ("PAUSE_DRAINING", "HUMAN_ACTIVE"):
                        if ctrl_st == "PAUSE_DRAINING":
                            self._cp("control_plane/mark_node_yielded", {"node_id": node_id, "reason": "YIELDED_BEFORE_TURN"})
                        outcome_status = "yielded_to_human"
                        keep_unarchived = True
                        break
                    if ctrl_st == "EARLY_HANDOFF_READY":
                        last_summary = self._run_single_beat_handoff(
                            node, exp_drv, exp_handle, wt, kind="early", reason="EARLY_HANDOFF_AUTHORIZED"
                        )
                        outcome_status = "pending_handoff_early"
                        break
                    if ctrl_st in ("DRAIN_AFTER_TURN", "DRAIN_AFTER_HANDOFF"):
                        if _is_gentle_exit_reason(pend_reason) or ctrl_st == "DRAIN_AFTER_HANDOFF":
                            last_summary = self._run_single_beat_handoff(
                                node, exp_drv, exp_handle, wt, kind="gentle", reason=pend_reason or ctrl_st
                            )
                            outcome_status = "pending_handoff_gentle"
                        else:
                            outcome_status = "paused_by_host"
                            keep_unarchived = True
                        break

                    if turn_no > 1:
                        notes_md = self._drain_pending_advisor_notes(node_id)
                        if notes_md:
                            next_prompt = next_prompt + notes_md

                    def _check_wm(u: UsageSnapshot) -> str | None:
                        if is_revise_slot:
                            # 退修短槽跳过 37%/62%，仅受 85%（或小窗安全交班水位）强上限保护
                            return node_wm.next_trigger(
                                ratio=u.ratio,
                                used_tokens=u.context_used_tokens,
                                window_tokens=u.context_window_size,
                                reflected_37=True,
                                holiday_62_done=True,
                                handoff_85_done=handoff_85_done,
                            )
                        return node_wm.next_trigger(
                            ratio=u.ratio,
                            used_tokens=u.context_used_tokens,
                            window_tokens=u.context_window_size,
                            reflected_37=reflected_37,
                            holiday_62_done=holiday_62_done,
                            handoff_85_done=handoff_85_done,
                        )

                    res: UnifiedTurnResult = exp_drv.run_turn(
                        exp_handle,
                        next_prompt,
                        liveness=self._liveness,
                        should_stop_on_step=_check_wm,
                    )
                    prev_used, synced_row = self._sync_pressure_to_db(node_id, qid, res.usage, prev_used, wm=node_wm)
                    synced_win = max(1, int(synced_row.get("effective_context_window") or eff_window or 360_000))
                    latest_pressure_pct = max(latest_pressure_pct, prev_used / float(synced_win))
                    if synced_row.get("first_reflection_unlocked"):
                        reflected_37 = True
                    if synced_row.get("holiday_completed"):
                        holiday_62_done = True
                    self._gw.drain_turn_signals(logical_sid)

                    if res.stop_reason == "validation_required":
                        self._cooldowns.pause_for_human_validation(harness=exp_handle.harness, reason=res.error_message)
                        outcome_status = "paused_for_human_validation"
                        keep_unarchived = True
                        break
                    if res.stop_reason == "usage_limit":
                        self._cooldowns.record_usage_limit(
                            harness=exp_handle.harness,
                            model=exp_handle.model,
                            reset_at_iso=res.reset_at_iso,
                            code=res.error_code or "QUOTA_EXHAUSTED",
                            reason=res.error_message,
                        )
                        outcome_status = "cooling_usage_limit"
                        keep_unarchived = True
                        break
                    if res.session_broken:
                        outcome_status = "session_broken_need_handoff"
                        break
                    if not res.ok:
                        post_st = self._read_node_runtime_state(node_id)
                        post_ctrl = str(post_st.get("control_state") or "AUTO_RUNNING")
                        post_reason = str(post_st.get("pending_handoff_reason") or "") or self._live.pop_gentle_drain(node_id)
                        if post_ctrl in ("DRAIN_AFTER_TURN", "DRAIN_AFTER_HANDOFF") and (
                            _is_gentle_exit_reason(post_reason) or post_ctrl == "DRAIN_AFTER_HANDOFF"
                        ):
                            last_summary = self._run_single_beat_handoff(
                                node, exp_drv, exp_handle, wt, kind="gentle", reason=post_reason or post_ctrl
                            )
                            outcome_status = "pending_handoff_gentle"
                            break
                        if stop_event.is_set() or post_ctrl in ("PAUSE_DRAINING", "HUMAN_ACTIVE"):
                            if post_ctrl == "PAUSE_DRAINING":
                                self._cp("control_plane/mark_node_yielded", {"node_id": node_id, "reason": "YIELDED_ON_ABORT"})
                            outcome_status = "yielded_to_human" if post_ctrl in ("PAUSE_DRAINING", "HUMAN_ACTIVE") else "stopped_by_daemon"
                            keep_unarchived = True
                            break
                        is_transient = res.stop_reason in ("timeout", "idle_timeout", "network_error", "stream_idle_timeout", "transient_error")
                        if is_transient and transient_retries < 2:
                            transient_retries += 1
                            self._log(f"[explorer:{node_id}] 瞬态异常 ({res.stop_reason})，30s 后第 {transient_retries}/2 次原地重试")
                            if stop_event.wait(30.0):
                                outcome_status = "stopped_by_daemon"
                                keep_unarchived = True
                                break
                            next_prompt = "上一回合因网络抖动中断，现已重连，工作区文件与上下文均完好，请接着之前的进度继续。"
                            continue
                        outcome_status = f"turn_failed:{res.stop_reason}"
                        break

                    transient_retries = 0
                    self._cooldowns.record_success(harness=exp_handle.harness, model=exp_handle.model)

                    # 根治 #6 / #44：独立退修短槽首轮零改码时允许 1 次无人值守路径自明纠偏（防便宜模型盲找 submission/ 停笔），
                    # 已有改码或纠偏后结束回合直接单拍只读交班收尾！
                    if is_revise_slot:
                        trig_rev = res.watermark_trigger or _check_wm(res.usage)
                        if trig_rev in ("reflect_37", "holiday_62"):
                            banner = format_waterline_banner(
                                reflected_done=True,
                                holiday_due=False,
                                latest_pressure_pct=latest_pressure_pct,
                                reflect_pct=node_wm.reflect_ratio,
                                holiday_pct=node_wm.holiday_ratio,
                            )
                            next_prompt = (
                                f"{banner}当前为独立退修短槽，不受 37%/62% 环节打断，请继续完成 `REVISION_TASK.md` 中未闭环的复验与 `papers/<slug>/` 修订；完成后总结修改清单并结束回合。"
                            )
                            continue
                        if not revise_zero_edit_nudged and trig_rev != "handoff_85":
                            # 确定性检测本工作树是否有实质文件改动（排除 REVISION_TASK.md / .greatwall_trace）
                            has_worktree_edit = False
                            try:
                                import subprocess as _sp
                                gp = _sp.run(
                                    ["git", "status", "--porcelain"],
                                    cwd=str(wt),
                                    capture_output=True,
                                    text=True,
                                    encoding="utf-8",
                                    errors="replace",
                                    timeout=5,
                                )
                                for gl in (gp.stdout or "").splitlines():
                                    fname = gl[3:].strip().replace("\\", "/")
                                    if fname and fname != "REVISION_TASK.md" and not fname.startswith(".greatwall_trace"):
                                        has_worktree_edit = True
                                        break
                            except Exception:
                                has_worktree_edit = True
                            if not has_worktree_edit:
                                revise_zero_edit_nudged = True
                                top_entries = []
                                try:
                                    for ch in sorted(wt.iterdir(), key=lambda p: p.name.lower()):
                                        if ch.name not in (".git", ".gitignore", ".greatwall_trace"):
                                            top_entries.append(ch.name + ("/" if ch.is_dir() else ""))
                                except OSError:
                                    pass
                                next_prompt = (
                                    "工作区里的论文与脚本目前尚未改动（无需等待人类回复）。"
                                    "注：审稿意见中的 `submission/inputs/...` 与 `submission/obs_snapshots/Obs-###/...` 是盲审沙箱路径，"
                                    "在本工作区对应根目录的 `./inputs/`、`./artifacts/`、`./scripts/` 与 `./papers/`（`inputs/` 在 `.gitignore` 中，`rg/glob` 默认忽略，可直接 `ls inputs/` 或按路径读取）。\n"
                                    f"当前根目录实存入口：{', '.join(top_entries) or '(请用 ls 查看)'}。\n"
                                    "请直接复算核验并修订 `papers/<slug>/paper.md`（若经实证确认某条确不可成立，如实说明后结束回合即可）。"
                                )
                                continue
                        last_summary = self._run_single_beat_handoff(
                            node, exp_drv, exp_handle, wt, kind="revise", revision_mode=revision_mode
                        )
                        outcome_status = "pending_handoff_revise"
                        break

                    # 主线水位节律检查（85% 严格高于 62% 与 37%）
                    trig = res.watermark_trigger or _check_wm(res.usage)
                    if trig == "handoff_85":
                        handed, last_summary = self._run_handoff_85(node, exp_drv, exp_handle, wt)
                        handoff_85_done = handed
                        outcome_status = "handed_off_85" if handed else "pending_handoff_85"
                        break
                    if trig == "holiday_62":
                        self._run_holiday_62(node, exp_drv, exp_handle)
                        holiday_62_done = True
                        zero_tool_short_streak = 0
                        banner = format_waterline_banner(
                            reflected_done=reflected_37,
                            holiday_due=False,
                            latest_pressure_pct=latest_pressure_pct,
                            reflect_pct=self._wm.reflect_ratio,
                            holiday_pct=self._wm.holiday_ratio,
                        )
                        next_prompt = build_post_holiday_continue_prompt(banner)
                        continue
                    if trig == "reflect_37" and not reflected_37 and reflect_37_attempts < 2:
                        reflect_37_attempts += 1
                        ref_res = self._run_reflect_37(node, exp_drv, exp_handle, wt, usage=res.usage, wm=node_wm)
                        zero_tool_short_streak = 0
                        if ref_res.get("unlocked"):
                            reflected_37 = True
                            # 37% 对话结束后若水位已跨入 [62%, 85%) 且尚未完成夜科学，当场衔接补跑 62% 夜科学，避免放出去单轮破 85% 丢失夜科学
                            post_ref_st = self._read_node_runtime_state(node_id)
                            post_ref_tokens = int(post_ref_st.get("pressure_tokens") or prev_used)
                            post_ref_win = max(1, int(post_ref_st.get("effective_context_window") or eff_window or 360_000))
                            latest_pressure_pct = max(latest_pressure_pct, post_ref_tokens / float(post_ref_win))
                            if post_ref_st.get("holiday_completed"):
                                holiday_62_done = True
                            if (
                                not holiday_62_done
                                and latest_pressure_pct >= node_wm.holiday_ratio
                                and latest_pressure_pct < node_wm.handoff_ratio
                            ):
                                self._run_holiday_62(node, exp_drv, exp_handle)
                                holiday_62_done = True
                                banner_h = format_waterline_banner(
                                    reflected_done=True,
                                    holiday_due=False,
                                    latest_pressure_pct=latest_pressure_pct,
                                    reflect_pct=node_wm.reflect_ratio,
                                    holiday_pct=node_wm.holiday_ratio,
                                )
                                next_prompt = build_post_holiday_continue_prompt(banner_h)
                                continue
                        elif reflect_37_attempts >= 2:
                            self._log(f"[explorer:{node_id}] 37% 反思连续 {reflect_37_attempts} 次未解锁，停止重入以防烧干上下文")
                        banner = format_waterline_banner(
                            reflected_done=reflected_37,
                            holiday_due=(reflected_37 and not holiday_62_done and latest_pressure_pct >= node_wm.holiday_ratio),
                            latest_pressure_pct=latest_pressure_pct,
                            reflect_pct=node_wm.reflect_ratio,
                            holiday_pct=node_wm.holiday_ratio,
                        )
                        post_notes = self._drain_pending_advisor_notes(node_id)
                        next_prompt = build_post_reflect_prompt(
                            waterline_banner=banner,
                            question_id=qid,
                            unlocked=reflected_37,
                            diagnosis_summary_md=str(ref_res.get("diagnosis_summary_md") or ""),
                            advisor_notes=post_notes,
                        )
                        continue

                    end_st = self._read_node_runtime_state(node_id)
                    end_ctrl = str(end_st.get("control_state") or "AUTO_RUNNING")
                    end_reason = str(end_st.get("pending_handoff_reason") or "") or self._live.pop_gentle_drain(node_id)
                    if end_ctrl == "EARLY_HANDOFF_READY":
                        last_summary = self._run_single_beat_handoff(
                            node, exp_drv, exp_handle, wt, kind="early", reason="EARLY_HANDOFF_AUTHORIZED"
                        )
                        outcome_status = "pending_handoff_early"
                        break
                    if end_ctrl in ("DRAIN_AFTER_TURN", "DRAIN_AFTER_HANDOFF") or _is_gentle_exit_reason(end_reason):
                        if _is_gentle_exit_reason(end_reason) or end_ctrl == "DRAIN_AFTER_HANDOFF":
                            last_summary = self._run_single_beat_handoff(
                                node, exp_drv, exp_handle, wt, kind="gentle", reason=end_reason or end_ctrl
                            )
                            outcome_status = "pending_handoff_gentle"
                        else:
                            outcome_status = "paused_by_host"
                            keep_unarchived = True
                        break

                    # 根治 #37 / #42：极克制空转阻尼——仅对连续无工具极短复读（<260 字，排除长篇纯理论推导）生效：
                    # 连续 2 轮发一次实质科研唤醒；唤醒后仍连续 4 轮空转则平滑转入 62% 夜科学或 85% 双拍交班，杜绝百轮空烧 API！
                    assistant_reply_stripped = str(res.assistant_text or "").strip()
                    if not (res.tool_events or []) and len(assistant_reply_stripped) < 260:
                        zero_tool_short_streak += 1
                    else:
                        zero_tool_short_streak = 0

                    if zero_tool_short_streak >= 4:
                        self._log(
                            f"[explorer:{node_id}] 连续 {zero_tool_short_streak} 轮无工具极短复读，停止无效续推并平滑推进节律"
                        )
                        if reflected_37 and not holiday_62_done:
                            self._run_holiday_62(node, exp_drv, exp_handle)
                            holiday_62_done = True
                            zero_tool_short_streak = 0
                            banner = format_waterline_banner(
                                reflected_done=reflected_37,
                                holiday_due=False,
                                latest_pressure_pct=latest_pressure_pct,
                                reflect_pct=self._wm.reflect_ratio,
                                holiday_pct=self._wm.holiday_ratio,
                            )
                            next_prompt = build_post_holiday_continue_prompt(banner)
                            continue
                        handed, last_summary = self._run_handoff_85(node, exp_drv, exp_handle, wt)
                        handoff_85_done = handed
                        outcome_status = "handed_off_85" if handed else "pending_handoff_85"
                        break

                    # 根治 #26：1:1 还原 pair_lifecycle.js:640-647 节律续推文案，绝不误导探索者自己调用盲审投稿！
                    banner = format_waterline_banner(
                        reflected_done=reflected_37,
                        holiday_due=(reflected_37 and not holiday_62_done and latest_pressure_pct >= self._wm.holiday_ratio),
                        latest_pressure_pct=latest_pressure_pct,
                        reflect_pct=self._wm.reflect_ratio,
                        holiday_pct=self._wm.holiday_ratio,
                    )
                    if zero_tool_short_streak == 2:
                        next_prompt = (
                            f"{banner}当前距离交班仍有充裕空间，你不必停笔等待。如果眼下方向已告一段落，"
                            "可以借这段余量深入检验最核心的薄弱前提、追查尚未解释的反常，或者尝试一个一直想试但没动手的构想。"
                        )
                    elif reflected_37:
                        next_prompt = (
                            f"{banner}本阶段上下文仍充裕，你可以继续推进当前研究（到达交班水位时宿主会自动切入只读交接回合）。"
                        )
                    else:
                        next_prompt = (
                            f"{banner}本阶段上下文仍充裕，你可以继续推进推导、实验或仪器验证（到达 37% 水位时宿主会自动拉起伴随导师反思）。"
                        )

                need_companion_handoff = outcome_status in (
                    "pending_handoff_85",
                    "pending_handoff_early",
                    "pending_handoff_gentle",
                    "pending_handoff_revise",
                    "session_broken_need_handoff",
                ) or outcome_status.startswith("turn_failed:")

                if need_companion_handoff:
                    handoff_mode = "HANDOFF_SEAL" if last_summary else "CRASH_RECOVERY"
                    # 崩溃与正常交班路径均在封存前把完整轨迹投影进 .greatwall_trace/（清 #23）
                    latest_blackbox = self._export_trace_if_exists(
                        exp_handle, wt, stage="CRASH_RECOVERY" if handoff_mode == "CRASH_RECOVERY" else "HANDOFF_SEAL"
                    )
                    self._cp(
                        "control_plane/record_pending_handoff",
                        {
                            "node_id": node_id,
                            "mode": handoff_mode,
                            "explorer_summary_md": last_summary,
                            "reason": outcome_status,
                        },
                    )
            finally:
                self._live.unregister(node_id)
                should_archive = bool(handoff_85_done or need_companion_handoff) and not keep_unarchived
                self._router.close_role_session(exp_drv, exp_handle, archive=should_archive)

            if outcome_status in (
                "pending_handoff_85",
                "pending_handoff_early",
                "pending_handoff_gentle",
                "pending_handoff_revise",
                "session_broken_need_handoff",
            ) or outcome_status.startswith("turn_failed:"):
                handoff_mode = "HANDOFF_SEAL" if last_summary else "CRASH_RECOVERY"
                self.run_handoff_with_companion(
                    node,
                    mode=handoff_mode,
                    explorer_summary_md=last_summary,
                    latest_blackbox=latest_blackbox,
                    interrupt_reason=outcome_status,
                )

            ok_final = outcome_status.startswith("handed_off") or outcome_status in (
                "completed",
                "yielded_to_human",
                "paused_by_host",
                "pending_handoff_early",
                "pending_handoff_gentle",
                "pending_handoff_revise",
                "pending_handoff_85",
            )
            return {"ok": ok_final, "node_id": node_id, "status": outcome_status}
        finally:
            # 根治 #23：务必在伴随完成 submit_node_handoff 封存之后再释放槽位，且收口 pending_quiescence！
            if slot_admitted:
                rel = self._cp(
                    "control_plane/operator_slot_release",
                    {
                        "node_id": node_id,
                        "owner_id": self._owner_id,
                        "launch_id": launch_id,
                    },
                )
                rel_data = rel.get("data") if isinstance(rel.get("data"), dict) else {}
                if bool(rel_data.get("pending_quiescence")):
                    self._cp(
                        "control_plane/operator_finish_node_jobs",
                        {
                            "node_id": node_id,
                        },
                    )
