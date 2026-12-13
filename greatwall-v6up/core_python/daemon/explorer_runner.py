"""GreatWall v0.5 微观探索者全生命周期执行引擎（`daemon/explorer_runner.py`）。

1:1 忠实移植 `dsh_plugin/lib/pair_lifecycle.js` + `host/reflect_dialogue.js` + `host/context_holiday.js`：
1. `PRE_SPAWN` 伴随整备（非根节点先由 `lineage_companion` 只读梳理父代遗嘱与谱系脉络）；
2. 探索主循环 + 精确水位安全间隙刹停（0.37 / 0.62 / 0.85）+ `control_plane/sync_pressure` 实时落库；
3. 37% 1–3 轮苏格拉底元反思（切只读锁 → 导出 `.greatwall_trace/` → 伴随与探索者交替对话 → 解除只读继续探索）；
4. 62% 双拍夜科学（Turn 1 `HOLIDAY_BUFFER` 只读静默发散 → Turn 2 `HOLIDAY_52` 网关解锁 `submit_holiday_bet` + `turn_signals` 验收）；
5. 85% 隐形 Git 快照（`create_hidden_git_snapshot`）+ 双拍传灯交班（Turn 1 只读终生自省 → Turn 2 放开 `HANDOFF_SEAL` 提交 `handoff_to_next_generation` → 伴随终盘交接）；
6. 工业级稳健兜底：遇 `usage_limit` / `validation_required` 记入全局冷却槽不把节点判死；遇 `session_broken` 标记并走交班抢救；每回合间强制核销待投递人类便签（M-16）。
"""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from ..mcp_server.control_plane.shared_policies import DEFAULT_WATERMARKS, WatermarkThresholds
from ..mcp_server.control_plane_dispatch import dispatch_control_call, run_readonly_query
from ..mcp_server.db_schema import resolve_storage_paths
from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from ..runtime.hardening import create_hidden_git_snapshot, redact_sensitive_text
from ..runtime.session_interface import (
    HarnessSessionDriver,
    SessionHandle,
    UnifiedTurnResult,
    UsageSnapshot,
)
from ..runtime.trace_projection import export_acp_trace_to_worktree
from .driver_router import MultiHarnessRouter
from .usage_cooldown import ProviderCooldownManager


class LiveExplorerRegistry:
    """登记当前正在运行的活跃探索者会话，供 Outbox 快泳道热注入 `driver.steer()` 或安全中止。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active: dict[str, tuple[HarnessSessionDriver, SessionHandle]] = {}

    def register(self, node_id: str, driver: HarnessSessionDriver, handle: SessionHandle) -> None:
        with self._lock:
            self._active[str(node_id)] = (driver, handle)

    def unregister(self, node_id: str) -> None:
        with self._lock:
            self._active.pop(str(node_id), None)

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
    """单探索节点完整生命周期控制器（支持御三家任意异构组合：探索者与伴随助手可分属不同 Harness）。"""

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
                              is_revise_leaf, revision_mode
                       FROM lineage_nodes WHERE node_id = ?""",
                    (str(node_id),),
                ).fetchone()
                return dict(row) if row else {}

            return run_readonly_query(paths["db_path"], _q)
        except Exception:
            return {}

    def _drain_pending_advisor_notes(self, node_id: str) -> str:
        """M-16：开局与每回合间读取并核销待投递的人类导师/总控便签，避免滞留 DB 黑洞。"""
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
        return "\n\n【人类导师 / 总控实时指导便签（请立即在当前研究中遵照执行）】\n" + "\n".join(lines) + "\n"

    def _open_companion_session(
        self,
        *,
        node_id: str,
        wt: Path,
        seed_key: str,
        phase: str = "NORMAL",
    ) -> tuple[HarnessSessionDriver, SessionHandle, str]:
        """按确定性 ID `gw-comp-<node_id>` 原生 resume 复用伴随会话（跨 PRE_SPAWN / 37% / 85% 守护 KV Cache）。"""
        comp_sid = f"gw-comp-{node_id}"
        resume_ref = self._router.get_resumable_ref(comp_sid)
        try:
            drv, handle, _ = self._router.open_role_session(
                logical_sid=comp_sid,
                role="lineage_companion",
                cwd=wt,
                seed_key=seed_key,
                node_id=node_id,
                phase=phase,
                readonly=True,
                mcp_readonly=False,
                include_phase0_external_tools=False,
                resume_ref=resume_ref,
            )
            return drv, handle, comp_sid
        except Exception:
            if resume_ref is None:
                raise
            # 原生 resume 异常时自动退回同 ID 新建会话（保证稳健不卡死）
            drv, handle, _ = self._router.open_role_session(
                logical_sid=comp_sid,
                role="lineage_companion",
                cwd=wt,
                seed_key=seed_key,
                node_id=node_id,
                phase=phase,
                readonly=True,
                mcp_readonly=False,
                include_phase0_external_tools=False,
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

    def run_pre_spawn_briefing(self, node: dict[str, Any], *, force: bool = False) -> str:
        """节点启程前由 `lineage_companion` 只读梳理战略聚焦，并调用 `save_spawn_guidance` 落盘。"""
        node_id = str(node.get("node_id") or "")
        branch_id = str(node.get("branch_id") or "")
        parent_id = str(node.get("parent_node_id") or "").strip()
        if not force and not parent_id and str(node.get("spawn_guidance_md") or "").strip():
            return str(node.get("spawn_guidance_md") or "").strip()
        if not force and not parent_id:
            return ""
        wt = self._resolve_worktree_dir(node)
        drv, handle, sid = self._open_companion_session(
            node_id=node_id, wt=wt, seed_key=f"prespawn:{node_id}", phase="NORMAL"
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"【PRE_SPAWN 伴随整备】节点 `node_id={node_id}`（`branch_id={branch_id}`，父代 `{parent_id or 'ROOT'}`）即将启程。\n"
                f"请先调用 `get_companion_context(branch_id='{branch_id}', node_id='{node_id}', mode='PRE_SPAWN')` 查清本树脉络与死胡同，"
                f"然后必须调用 `save_spawn_guidance(branch_id='{branch_id}', node_id='{node_id}', focus_guidance_md=...)` 落盘 <=600 字的精炼启程寄语。"
            )
            res = drv.run_turn(handle, prompt, timeout_sec=300.0, idle_timeout_sec=180.0)
            sigs = self._gw.drain_turn_signals(sid)
            if not any(s.get("tool") == "save_spawn_guidance" and s.get("ok") for s in sigs) and res.ok:
                drv.run_turn(handle, "系统尚未收到 `save_spawn_guidance` 成功回执，请立即调用该工具落盘启程寄语。", timeout_sec=180.0, idle_timeout_sec=120.0)
            return (res.assistant_text or "").strip()
        finally:
            self._router.close_role_session(drv, handle)

    def run_handoff_with_companion(
        self,
        node: dict[str, Any],
        *,
        mode: str = "HANDOFF_SEAL",
        explorer_summary_md: str = "",
        interrupt_reason: str = "",
        extra_instruction: str = "",
    ) -> dict[str, Any]:
        """由伴随助手在 85% 交班或崩溃抢救后完成微仓库 Git Push 封存与按需送审（`submit_node_handoff`）。"""
        node_id = str(node.get("node_id") or "")
        branch_id = str(node.get("branch_id") or "")
        question_id = str(node.get("question_id") or "Q1")
        wt = self._resolve_worktree_dir(node)
        drv, handle, sid = self._open_companion_session(
            node_id=node_id, wt=wt, seed_key=f"handoff:{node_id}:{mode}", phase="NORMAL"
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"【伴随终盘交接与微仓库封存 · mode={mode}】\n"
                f"- `node_id`: `{node_id}` | `branch_id`: `{branch_id}` | `question_id`: `{question_id}`\n"
                f"- 触发原因：{interrupt_reason or '正常水位传灯封存'}\n"
                f"- 探索者亲笔摘要：\n{(explorer_summary_md or '（未提供亲笔摘要，请结合工作树与 .greatwall_trace/INDEX.md 整理）')[:3500]}\n\n"
                f"请严格按两步完成封存：\n"
                f"1. 先调用 `get_companion_context(branch_id='{branch_id}', node_id='{node_id}', mode='{mode}')` 获取工作树清单与谱系上下文，必要时只读抽查关键脚本/手稿；\n"
                f"2. 必须调用 `submit_node_handoff` 完成微仓库 Git Push 封存（核定 `curated_packages`、撰写清晰 `readme_md`、记录死胡同与下代前沿线索；若存在值得入库的完整实证成果，一并填入 `manuscript_submissions` 送交中央图书馆双盲审）。\n"
                + (f"\n补充说明：{extra_instruction}\n" if extra_instruction else "")
            )
            res = drv.run_turn(handle, prompt, timeout_sec=420.0, idle_timeout_sec=240.0)
            signals = self._gw.drain_turn_signals(sid)
            sealed = any(s.get("tool") == "submit_node_handoff" and s.get("ok") for s in signals)
            if not sealed and res.ok:
                drv.run_turn(
                    handle,
                    "系统尚未收到成功的 `submit_node_handoff` 封存回执，请核对必填字段后立即重新调用 `submit_node_handoff` 完成封存！",
                    timeout_sec=240.0,
                    idle_timeout_sec=150.0,
                )
                signals2 = self._gw.drain_turn_signals(sid)
                signals.extend(signals2)
                sealed = any(s.get("tool") == "submit_node_handoff" and s.get("ok") for s in signals2)
            return {"ok": sealed, "sealed": sealed, "reply": res.assistant_text[:1000], "signals": signals}
        finally:
            self._router.close_role_session(drv, handle)

    def _run_reflect_37(
        self,
        node: dict[str, Any],
        exp_drv: HarnessSessionDriver,
        exp_handle: SessionHandle,
        wt: Path,
        *,
        max_rounds: int = 3,
    ) -> None:
        """37% 苏格拉底元反思（1–3 轮）：Round 1 网关物理锁死解锁工具防自问自答，Round 2+ 放开按需即时解锁。"""
        node_id = str(node.get("node_id") or "")
        self._log(f"[explorer:{node_id}] 触及 37% 反思水位，切换只读锁启动苏格拉底元反思")
        self._gw.set_session_phase(exp_handle.logical_sid, phase="REFLECT_37", readonly=True)
        exp_drv.set_readonly(exp_handle, True, phase="REFLECT_37")

        index_md = ""
        if exp_handle.trace_jsonl_path and Path(exp_handle.trace_jsonl_path).is_file():
            proj = export_acp_trace_to_worktree(exp_handle.trace_jsonl_path, wt, stage="REFLECT_37", session_id=exp_handle.logical_sid)
            index_md = str(proj.get("indexMarkdown") or "")

        branch_id = str(node.get("branch_id") or "")
        # Round 1 物理切相位 REFLECT_37_ASK：静态保留 Schema 守护 KV Cache，仅在执行层禁调 record_reflection_and_unlock_pull
        comp_drv, comp_handle, comp_sid = self._open_companion_session(
            node_id=node_id, wt=wt, seed_key=f"reflect37:{node_id}", phase="REFLECT_37_ASK"
        )
        transcript_turns: list[dict[str, str]] = []
        unlocked = False
        try:
            self._gw.drain_turn_signals(comp_sid)
            comp_prompt = (
                f"【37% 苏格拉底元反思 · 第 1 问】探索节点 `node_id={node_id}`（`branch_id={branch_id}`）已运行至 37% 上下文水位。\n"
                f"以下是探索者完整轨迹目录（`.greatwall_trace/INDEX.md`）：\n{index_md[:2800]}\n\n"
                f"可先调用 `get_companion_context(branch_id='{branch_id}', node_id='{node_id}', mode='REFLECT_37')` 或用只读工具抽查轨迹关键拐点，"
                "然后直接输出 1–2 个直击隐含假设、实验漏洞或潜在路灯效应的苏格拉底式尖锐追问（本轮暂未开放解锁工具，等待探索者本人回答）。"
            )
            c_res = comp_drv.run_turn(comp_handle, comp_prompt, timeout_sec=300.0, idle_timeout_sec=180.0)
            question = (c_res.assistant_text or "").strip()
            if not question:
                c_retry = comp_drv.run_turn(
                    comp_handle,
                    "你尚未向探索者输出问题，请立即提出 1–2 个直击隐含假设要害的启发式问题。",
                    timeout_sec=180.0,
                    idle_timeout_sec=120.0,
                )
                question = (c_retry.assistant_text or "").strip()

            # 第 1 问发出后放开伴随完整工具集（允许 Round 2 起达成共识即刻解锁）
            self._gw.set_session_phase(comp_sid, phase="NORMAL", readonly=False)
            for rd in range(1, max(1, int(max_rounds)) + 1):
                if not question:
                    break
                e_res = exp_drv.run_turn(
                    exp_handle,
                    (
                        f"【37% 苏格拉底元反思 · 只读对话第 {rd} 轮】\n"
                        f"你的伴随科研助手向你发问：\n{question}\n\n"
                        "当前处于只读思考阶段（禁止修改文件或运行命令），请诚实直面问题、暴露你尚未验证的隐含假设，并明确下一阶段最关键的证伪实验。"
                    ),
                    timeout_sec=300.0,
                    idle_timeout_sec=180.0,
                )
                answer = (e_res.assistant_text or "").strip()
                transcript_turns.append({"round": str(rd), "question": question[:1500], "answer": answer[:2500]})
                is_final = rd >= max_rounds or not answer
                self._gw.drain_turn_signals(comp_sid)
                follow_prompt = (
                    (
                        f"【37% 元反思第 {rd} 轮收口落盘与解锁馆藏】探索者最终回应：\n{answer[:2500]}\n\n"
                        f"本轮已达讨论硬顶，请立即调用 `record_reflection_and_unlock_pull(node_id='{node_id}', turns=..., verdict_3state=..., diagnosis_summary_md=...)` 正式落盘并解锁 37%+ 跨树馆藏！"
                    )
                    if is_final
                    else (
                        f"【37% 苏格拉底元反思 · 第 {rd} 轮审阅】探索者回应：\n{answer[:2500]}\n\n"
                        f"若已达成清晰共识，请直接调用 `record_reflection_and_unlock_pull(node_id='{node_id}', turns=..., verdict_3state=..., diagnosis_summary_md=...)` 落盘解锁；"
                        "若仍暴露重大盲区需要深挖 1 轮，请暂不解锁，直接输出 1 个更尖锐的追问。"
                    )
                )
                c_next = comp_drv.run_turn(comp_handle, follow_prompt, timeout_sec=300.0, idle_timeout_sec=180.0)
                sigs = self._gw.drain_turn_signals(comp_sid)
                if any(s.get("tool") == "record_reflection_and_unlock_pull" and s.get("ok") for s in sigs):
                    unlocked = True
                    break
                if is_final:
                    break
                question = (c_next.assistant_text or "").strip()

            if transcript_turns and not unlocked:
                st = self._read_node_runtime_state(node_id)
                if not bool(st.get("first_reflection_unlocked")):
                    comp_drv.run_turn(
                        comp_handle,
                        f"系统尚未检测到 `record_reflection_and_unlock_pull` 成功回执，请立即调用该工具将本次诊断落盘并解锁节点 `{node_id}`！",
                        timeout_sec=240.0,
                        idle_timeout_sec=150.0,
                    )
        finally:
            self._router.close_role_session(comp_drv, comp_handle)
            # 恢复探索期正常可写态
            self._gw.set_session_phase(exp_handle.logical_sid, phase="NORMAL", readonly=False)
            exp_drv.set_readonly(exp_handle, False, phase="NORMAL")

    def _run_holiday_62(
        self,
        node: dict[str, Any],
        exp_drv: HarnessSessionDriver,
        exp_handle: SessionHandle,
    ) -> dict[str, Any]:
        """62% 双拍夜科学（支持按内核 turns_completed 断电幂等续跑，绝不重复跑 Turn 1）。"""
        node_id = str(node.get("node_id") or "")
        self._log(f"[explorer:{node_id}] 触及 62% 夜科学水位，进入双拍夜科学休假")
        b_res = self._cp("control_plane/begin_context_holiday", {"node_id": node_id, "threshold": float(self._wm.holiday_ratio)})
        b_data = b_res.get("data") if isinstance(b_res.get("data"), dict) else {}
        if bool(b_data.get("holiday_completed")):
            return {"ok": True, "already_completed": True, "holiday_prompt_id": str(b_data.get("holiday_prompt_id") or "")}
        card_prompt = str(b_data.get("prompt") or "").strip()
        card_id = str(b_data.get("holiday_prompt_id") or "")
        turns_done = max(0, int(b_data.get("turns_completed") or 0))
        sigs: list[dict[str, Any]] = []
        bet_ok = False
        try:
            for turn in range(turns_done + 1, 3):
                if turn == 1:
                    self._gw.set_session_phase(exp_handle.logical_sid, phase="HOLIDAY_BUFFER", readonly=True, mount_holiday_bet=False)
                    exp_drv.set_readonly(exp_handle, True, phase="HOLIDAY_BUFFER")
                    t1_prompt = (
                        "【62% 夜科学 · 第一拍：纯直觉发散（只读缓冲，尚未开放落盘）】\n"
                        + (f"本代专属夜科学启发卡（`{card_id}`）：\n{card_prompt}\n\n" if card_prompt else "")
                        + "请暂时放下眼前繁琐的调试细节，跳出当前局部极小值：如果推翻你目前最习以为常的一个前提，"
                        "有哪些看似疯狂、反直觉但可能直指问题本质的新猜想或跨领域类比？请只做高信息密度的纯思维发散。"
                    )
                    exp_drv.run_turn(exp_handle, t1_prompt, timeout_sec=300.0, idle_timeout_sec=180.0)
                    self._cp("control_plane/advance_context_holiday", {"node_id": node_id, "completed_turn": 1})
                else:
                    self._gw.set_session_phase(exp_handle.logical_sid, phase="HOLIDAY_52", readonly=True, mount_holiday_bet=True)
                    self._gw.drain_turn_signals(exp_handle.logical_sid)
                    exp_drv.run_turn(
                        exp_handle,
                        (
                            "【62% 夜科学 · 第二拍：落盘夜科学赌注】\n"
                            "现在网关已解锁 `submit_holiday_bet`。请把你刚才最锐利、最具反直觉价值的一个赌注通过 `submit_holiday_bet` 正式记录下来"
                            "（须填写 `anomaly_or_analogy_md`、`testable_hypothesis_md`、`falsification_experiment_md`，该赌注将被带入后续跨学派研讨会接受同行讨论）。"
                        ),
                        timeout_sec=300.0,
                        idle_timeout_sec=180.0,
                    )
                    sigs = self._gw.drain_turn_signals(exp_handle.logical_sid)
                    bet_ok = any(s.get("tool") == "submit_holiday_bet" and s.get("ok") for s in sigs)
                    if not bet_ok:
                        exp_drv.run_turn(
                            exp_handle,
                            "系统尚未收到成功的 `submit_holiday_bet` 回执，请立即调用 `submit_holiday_bet` 完成夜科学赌注落盘！",
                            timeout_sec=180.0,
                            idle_timeout_sec=120.0,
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
        reason_label: str,
    ) -> str:
        """温和退场 / 人类授权提前交班 / 退修自然结束的单拍只读交班摘要。"""
        node_id = str(node.get("node_id") or "")
        create_hidden_git_snapshot(wt, node_id, label="pre_single_handoff")
        self._gw.set_session_phase(exp_handle.logical_sid, phase="HANDOFF_SEAL", readonly=True)
        exp_drv.set_readonly(exp_handle, True, phase="HANDOFF_SEAL")
        r = exp_drv.run_turn(
            exp_handle,
            (
                f"【单拍清醒交班总结（只读 · {reason_label}）】\n"
                "本节点即将交由伴随助手整理微仓库封存。请简明客观总结：\n"
                "1. 本次已完成的核心实证进展、闭环清单与关键文件；\n"
                "2. 尚未闭环或证实无效的死胡同；\n"
                "3. 给后续接力者的最关键提醒。"
            ),
            timeout_sec=300.0,
            idle_timeout_sec=180.0,
        )
        if exp_handle.trace_jsonl_path and Path(exp_handle.trace_jsonl_path).is_file():
            export_acp_trace_to_worktree(exp_handle.trace_jsonl_path, wt, stage="HANDOFF_85", session_id=exp_handle.logical_sid)
        return (r.assistant_text or "").strip()

    def _run_handoff_85(
        self,
        node: dict[str, Any],
        exp_drv: HarnessSessionDriver,
        exp_handle: SessionHandle,
        wt: Path,
    ) -> tuple[bool, str]:
        """85% 隐形 Git 快照 + 双拍传灯交班（Turn 1 只读终生自省 → Turn 2 清理整理工作树 → 移交伴随 submit_node_handoff 封存）。"""
        node_id = str(node.get("node_id") or "")
        self._log(f"[explorer:{node_id}] 触及 85% 传灯水位，创建隐形 Git 快照并启动双拍传灯交班")
        create_hidden_git_snapshot(wt, node_id, label="pre_handoff_85")

        # Turn 1：只读终生自省（沉淀 explorer_summary_md 传给伴随助手）
        self._gw.set_session_phase(exp_handle.logical_sid, phase="HANDOFF_SEAL", readonly=True)
        exp_drv.set_readonly(exp_handle, True, phase="HANDOFF_SEAL")
        r_self = exp_drv.run_turn(
            exp_handle,
            (
                "【85% 传灯交班 · 第一拍：终生自省（只读）】\n"
                "你的上下文窗口已达 85%，即将把火炬交给伴随助手整理封存并传给下一代。请以只读视角做一次冷峻的终生自省：\n"
                "1. 本代最扎实的实证进展、关键数值与已证实的死胡同分别是什么？\n"
                "2. 工作树中哪些脚本/数据/手稿值得打包入库或送审，哪些临时垃圾必须清理？\n"
                "3. 给下一代探索者最关键的一条避坑忠告与下一步切入点是什么？"
            ),
            timeout_sec=360.0,
            idle_timeout_sec=200.0,
        )
        summary_md = (r_self.assistant_text or "").strip()

        # Turn 2：短暂恢复写权限清理临时垃圾，确保工作树洁净后把封存权完整交给伴随助手
        self._gw.set_session_phase(exp_handle.logical_sid, phase="NORMAL", readonly=False)
        exp_drv.set_readonly(exp_handle, False, phase="HANDOFF_SEAL_WRITE")
        exp_drv.run_turn(
            exp_handle,
            (
                "【85% 传灯交班 · 第二拍：整理洁净工作树】\n"
                "现在已短暂恢复工作树写权限。请清理临时垃圾文件，确保要交给伴随助手打包入库/送审的脚本、结果与手稿都在工作树内就绪并可复现，"
                "整理完毕后简明列出最终保留的核心文件路径即可（随后的 Git Push 封存与中央图书馆投稿将由伴随助手接管）。"
            ),
            timeout_sec=360.0,
            idle_timeout_sec=180.0,
        )

        if exp_handle.trace_jsonl_path and Path(exp_handle.trace_jsonl_path).is_file():
            export_acp_trace_to_worktree(exp_handle.trace_jsonl_path, wt, stage="HANDOFF_85", session_id=exp_handle.logical_sid)
        # 按长城三层分离制度：探索者退出后始终由伴随助手调 submit_node_handoff 完成微仓库封存
        return False, summary_md

    def _sync_pressure_to_db(self, node_id: str, question_id: str, usage: UsageSnapshot, prev_used: int) -> int:
        cur = int(usage.context_used_tokens or 0)
        if cur <= 0:
            return prev_used
        delta = max(0, cur - prev_used)
        raw_win = int(usage.context_window_size or 0)
        eff_win = self._wm.effective_window(raw_win)
        self._cp(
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
        return cur

    def run_explorer_node(
        self,
        node: dict[str, Any],
        *,
        stop_event: threading.Event,
        max_explore_turns: int = 40,
        turn_timeout_sec: float = 1200.0,
    ) -> dict[str, Any]:
        """运行单个探索节点的完整生命周期（含槽位准入/退修短槽/人类接管防误杀/瞬态重试/便签核销）。"""
        node_id = str(node.get("node_id") or "")
        wt = self._resolve_worktree_dir(node)
        db_state = self._read_node_runtime_state(node_id)
        is_revise_slot = bool(
            node.get("is_revise_leaf")
            or db_state.get("is_revise_leaf")
            or str(node.get("node_status") or db_state.get("node_status") or "") == "ACTIVE_REVISING"
            or str(node.get("claimed_lead_kind") or "") == "REVISE_MANUSCRIPT"
        )
        revision_mode = str(node.get("revision_mode") or db_state.get("revision_mode") or "FIX").strip().upper()

        # 槽位准入台账（仅守护进程传入 owner_id 时生效，兼容单节点专项测试直调）
        launch_id = f"launch-{uuid.uuid4().hex[:8]}"
        slot_admitted = False
        if self._owner_id:
            ctrl_gen = int(node.get("control_generation") or db_state.get("control_generation") or 0)
            slot_tier = "revise_short" if is_revise_slot else ("human_reserve" if (node.get("is_human_reserve") or node.get("operator_named")) else "normal")
            admit = self._cp(
                "control_plane/operator_slot_admit",
                {
                    "node_id": node_id,
                    "owner_id": self._owner_id,
                    "launch_id": launch_id,
                    "control_generation": ctrl_gen,
                    "slot_tier": slot_tier,
                    "slot_cap": self._slot_cap,
                },
            )
            if not bool(((admit.get("data") or {}) if isinstance(admit.get("data"), dict) else admit).get("admitted")):
                return {"ok": False, "node_id": node_id, "status": "slot_not_admitted"}
            slot_admitted = True

        pre_brief = str(node.get("spawn_guidance_md") or "").strip()
        if not is_revise_slot and not pre_brief:
            try:
                pre_brief = self.run_pre_spawn_briefing(node)
            except Exception as exc:
                self._log(f"[explorer:{node_id}] PRE_SPAWN 伴随简报异常（继续启程）: {redact_sensitive_text(exc)}")

        logical_sid = f"gw-exp-{node_id}"
        resume_ref = self._router.get_resumable_ref(logical_sid)
        try:
            exp_drv, exp_handle, _ = self._router.open_role_session(
                logical_sid=logical_sid,
                role="reviser" if is_revise_slot else "explorer",
                prompt_variant="reviser" if is_revise_slot else "explorer",
                cwd=wt,
                seed_key=f"explorer:{node_id}",
                node_id=node_id,
                phase="NORMAL",
                readonly=False,
                static_holiday_declaration=not is_revise_slot,
                include_phase0_external_tools=True,
                resume_ref=resume_ref,
            )
        except Exception:
            if slot_admitted:
                self._cp("control_plane/operator_slot_release", {"node_id": node_id, "owner_id": self._owner_id, "launch_id": launch_id})
            raise

        self._live.register(node_id, exp_drv, exp_handle)
        self._cp(
            "control_plane/record_node_model_binding",
            {"node_id": node_id, "role": "explorer", "binding": {"harness": exp_handle.harness, "model": exp_handle.model}},
        )

        reflected_37 = bool(node.get("first_reflection_unlocked") or db_state.get("first_reflection_unlocked") or is_revise_slot)
        holiday_62_done = bool(node.get("holiday_completed") or db_state.get("holiday_completed") or is_revise_slot)
        handoff_85_done = False
        prev_used = 0
        last_summary = ""
        outcome_status = "completed"
        transient_retries = 0

        initial_notes = self._drain_pending_advisor_notes(node_id)
        if is_revise_slot:
            opening_prompt = (
                f"【独立退修短槽 `{node_id}` · 模式 `{revision_mode}` 启程】\n"
                "请立即通读工作区根目录 `REVISION_TASK.md`，聚焦闭环审稿人锁定的核心硬伤与验证清单（跳过 37%/62% 仪式）；"
                "自测闭环或确证不可修通后，输出逐条闭环清单即可结束。"
                + initial_notes
            )
        else:
            active_claim = str(node.get("active_claim_md") or "").strip()
            goal_ctx = str(node.get("_snapshot_goal_md") or "").strip()
            opening_prompt = (
                f"【探索节点 `{node_id}` 正式启程】\n"
                f"- 所属子问题：{node.get('question_id') or 'Q1'} | 学派：`{node.get('family_id') or ''}` | 分支类型：`{node.get('branch_kind') or 'PURE'}`\n"
                + (f"- 课题目标与完成判据：\n{goal_ctx[:1800]}\n" if goal_ctx else "")
                + (f"- 占坑研究声明：{active_claim[:800]}\n" if active_claim else "")
                + (f"\n【伴随助手 PRE_SPAWN 启程简报】\n{pre_brief}\n" if pre_brief else "")
                + "\n建议先调 `get_library_overview` 与 `pull_lineage(mode='tree')` 摸清既有积累，随后立即展开第一手建模、推演与代码实证验证。"
                + initial_notes
            )
        next_prompt = opening_prompt

        try:
            for turn_no in range(1, max(1, int(max_explore_turns)) + 1):
                if stop_event.is_set():
                    outcome_status = "stopped_by_daemon"
                    break

                # 每回合前检查节点控制态，避免与人类接管/提前交班/温和退场冲突
                live_st = self._read_node_runtime_state(node_id)
                ctrl_st = str(live_st.get("control_state") or "AUTO_RUNNING")
                if ctrl_st in ("PAUSE_DRAINING", "HUMAN_ACTIVE"):
                    if ctrl_st == "PAUSE_DRAINING":
                        self._cp("control_plane/mark_node_yielded", {"node_id": node_id, "reason": "YIELDED_BEFORE_TURN"})
                    outcome_status = "yielded_to_human"
                    break
                if ctrl_st == "EARLY_HANDOFF_READY":
                    last_summary = self._run_single_beat_handoff(node, exp_drv, exp_handle, wt, reason_label="人类授权提前交班")
                    outcome_status = "pending_handoff_early"
                    break
                if ctrl_st in ("DRAIN_AFTER_TURN", "DRAIN_AFTER_HANDOFF"):
                    last_summary = self._run_single_beat_handoff(node, exp_drv, exp_handle, wt, reason_label=f"温和退场 {ctrl_st}")
                    outcome_status = "pending_handoff_gentle"
                    break

                if turn_no > 1:
                    notes_md = self._drain_pending_advisor_notes(node_id)
                    if notes_md:
                        next_prompt = next_prompt + notes_md

                def _check_wm(u: UsageSnapshot) -> str | None:
                    return self._wm.next_trigger(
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
                    timeout_sec=turn_timeout_sec,
                    idle_timeout_sec=420.0,
                    should_stop_on_step=_check_wm,
                )
                prev_used = self._sync_pressure_to_db(node_id, str(node.get("question_id") or "Q1"), res.usage, prev_used)
                self._gw.drain_turn_signals(logical_sid)

                # 1. 配额限流 / 403 验证暂停：交全局冷却器休眠或退让，绝不把节点判死
                if res.stop_reason == "validation_required":
                    self._cooldowns.pause_for_human_validation(harness=exp_handle.harness, reason=res.error_message)
                    outcome_status = "paused_for_human_validation"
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
                    break
                if res.session_broken:
                    outcome_status = "session_broken_need_handoff"
                    break
                if not res.ok:
                    # 崩溃前必复核控制态：防止将人类暂停/接管/温和停机误判为 CRASH_RECOVERY！
                    post_st = self._read_node_runtime_state(node_id)
                    post_ctrl = str(post_st.get("control_state") or "AUTO_RUNNING")
                    if stop_event.is_set() or post_ctrl in ("PAUSE_DRAINING", "HUMAN_ACTIVE"):
                        if post_ctrl == "PAUSE_DRAINING":
                            self._cp("control_plane/mark_node_yielded", {"node_id": node_id, "reason": "YIELDED_ON_ABORT"})
                        outcome_status = "yielded_to_human" if post_ctrl in ("PAUSE_DRAINING", "HUMAN_ACTIVE") else "stopped_by_daemon"
                        break
                    # 瞬态网络/流超时原地等 30s 重试最多 2 次，不把偶发抖动直接判崩溃
                    is_transient = res.stop_reason in ("timeout", "idle_timeout", "network_error", "stream_idle_timeout", "transient_error")
                    if is_transient and transient_retries < 2:
                        transient_retries += 1
                        self._log(f"[explorer:{node_id}] 瞬态异常 ({res.stop_reason})，30s 后第 {transient_retries}/2 次原地重试")
                        if stop_event.wait(30.0):
                            outcome_status = "stopped_by_daemon"
                            break
                        next_prompt = "上一回合因网络波动中断，请直接承接中断前状态继续推进当前工作。"
                        continue
                    outcome_status = f"turn_failed:{res.stop_reason}"
                    break

                transient_retries = 0
                self._cooldowns.record_success(harness=exp_handle.harness, model=exp_handle.model)

                # 退修短槽自然完成后直接单拍交班收尾
                if is_revise_slot:
                    trig_rev = res.watermark_trigger or _check_wm(res.usage)
                    if trig_rev == "handoff_85" or turn_no >= 2:
                        last_summary = (res.assistant_text or "").strip() or self._run_single_beat_handoff(
                            node, exp_drv, exp_handle, wt, reason_label=f"退修短槽 {revision_mode} 闭环"
                        )
                        outcome_status = "pending_handoff_revise"
                        break
                    next_prompt = "请确认 `REVISION_TASK.md` 中所有退修项均已实跑复验闭环；若已全部完成请输出最终逐条闭环清单。"
                    continue

                # 2. 正常主线水位节律检查
                trig = res.watermark_trigger or _check_wm(res.usage)
                if trig == "reflect_37":
                    self._run_reflect_37(node, exp_drv, exp_handle, wt)
                    reflected_37 = True
                    next_prompt = "元反思已结束并恢复工作树写权限，请根据刚才达成的共识立即执行最关键的证伪或推进实验。"
                    continue
                if trig == "holiday_62":
                    self._run_holiday_62(node, exp_drv, exp_handle)
                    holiday_62_done = True
                    next_prompt = "夜科学休假已结束并恢复工作树写权限，请继续深入验证你的核心路线并准备向传灯阶段收口。"
                    continue
                if trig == "handoff_85":
                    handed, last_summary = self._run_handoff_85(node, exp_drv, exp_handle, wt)
                    handoff_85_done = handed
                    outcome_status = "handed_off_85" if handed else "pending_handoff_85"
                    break

                # 回合末复查是否刚收到温和退场/提前交班
                end_ctrl = str(self._read_node_runtime_state(node_id).get("control_state") or "AUTO_RUNNING")
                if end_ctrl == "EARLY_HANDOFF_READY":
                    last_summary = self._run_single_beat_handoff(node, exp_drv, exp_handle, wt, reason_label="人类授权提前交班")
                    outcome_status = "pending_handoff_early"
                    break
                if end_ctrl in ("DRAIN_AFTER_TURN", "DRAIN_AFTER_HANDOFF"):
                    last_summary = self._run_single_beat_handoff(node, exp_drv, exp_handle, wt, reason_label=f"温和退场 {end_ctrl}")
                    outcome_status = "pending_handoff_gentle"
                    break

                next_prompt = (
                    "请继续推进本探索节点的深度研究与实证验证；若已有成熟可交付结论，请通过盲审投稿或正式工具落库，"
                    "切忌空谈或停留在表面描述。"
                )

            need_companion_handoff = outcome_status in (
                "pending_handoff_85",
                "pending_handoff_early",
                "pending_handoff_gentle",
                "pending_handoff_revise",
                "session_broken_need_handoff",
            ) or outcome_status.startswith("turn_failed:")
            if need_companion_handoff:
                self._cp(
                    "control_plane/record_pending_handoff",
                    {
                        "node_id": node_id,
                        "mode": "HANDOFF_SEAL" if last_summary else "CRASH_RECOVERY",
                        "explorer_summary_md": last_summary,
                        "reason": outcome_status,
                    },
                )
        finally:
            self._live.unregister(node_id)
            self._router.close_role_session(exp_drv, exp_handle, archive=False)
            if slot_admitted:
                self._cp("control_plane/operator_slot_release", {"node_id": node_id, "owner_id": self._owner_id, "launch_id": launch_id})

        if outcome_status in (
            "pending_handoff_85",
            "pending_handoff_early",
            "pending_handoff_gentle",
            "pending_handoff_revise",
            "session_broken_need_handoff",
        ) or outcome_status.startswith("turn_failed:"):
            self.run_handoff_with_companion(
                node,
                mode="HANDOFF_SEAL" if last_summary else "CRASH_RECOVERY",
                explorer_summary_md=last_summary,
                interrupt_reason=outcome_status,
            )
        return {"ok": outcome_status.startswith("handed_off") or outcome_status in ("completed", "yielded_to_human", "pending_handoff_early", "pending_handoff_gentle", "pending_handoff_revise"), "node_id": node_id, "status": outcome_status}
