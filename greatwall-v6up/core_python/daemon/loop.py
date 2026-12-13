"""GreatWall v0.5 脱离 DSH 的独立 Python 无头多波编排主循环（`daemon/loop.py`）。

全同步多线程架构（`threading.Event` + `ThreadPoolExecutor` + 进程内直调控制面）：
1. 启动自愈顺序：获取 `host.lock` → `ManagedProcessRegistry.reap_stale()` 零误杀孤儿收割 →
   启动 `SessionMcpGateway` + `BackgroundWalCheckpointer` + `ManagedMemoryGuard`；
2. 完整推进 Stage 1（Parse 0 门禁与种子树）→ Stage 2（三类并发槽位 + 中观双盲审/外藏/仪器/综述 + Outbox 双泳道）→ Stage 3 终签；
3. 根治 M-14 ①：将 `ProviderCooldownManager.has_any_cooling()` 与节点冷却状态计入 `should_continue_idle_loop`，杜绝 `idleStreak` 误早退；
4. 支持优雅暂停（`pause`）、恢复（`resume`）、人工接管与归还（`takeover` / `handback`）以及全院优雅停机（`stop`）。
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from ..mcp_server.control_plane.shared_policies import (
    DEFAULT_SLOT_QUOTAS,
    DEFAULT_WATERMARKS,
    ModelCandidate,
    SlotQuotas,
    WatermarkThresholds,
    should_continue_idle_loop,
)
from ..mcp_server.control_plane_dispatch import dispatch_control_call
from ..mcp_server.db_schema import resolve_storage_paths
from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from ..runtime.hardening import atomic_write_text_retry, redact_sensitive_text
from ..runtime.session_store import RuntimeSessionStore
from .conference_runner import WaveConferenceRunner
from .driver_router import MultiHarnessRouter
from .effects_consumer import OutboxEffectsConsumer
from .explorer_runner import ExplorerLifecycleRunner, LiveExplorerRegistry
from .governance_runner import GovernanceRunner
from .memory_guard import ManagedMemoryGuard
from .process_supervisor import (
    BackgroundWalCheckpointer,
    GitProcessScheduler,
    ManagedProcessRegistry,
    inspect_process_identity,
)
from .telemetry import build_chief_anchor_card, export_epoch_telemetry_summary
from .usage_cooldown import ProviderCooldownManager


RUNNABLE_WAVE_STATUSES: frozenset[str] = frozenset(
    {
        "SESSION1_R1_POSTERS",
        "SESSION1_R2_VISITING",
        "SESSION1_R3_CHECKOUT",
        "SESSION1_MINUTES",
        "SESSION2_R1_POSTERS",
        "SESSION2_R2_VISITING",
        "SESSION2_R3_CHECKOUT",
        "PORTFOLIO_COUNCIL",
        "ROUND_1_OPEN_POSTS",
        "FREE_DISCUSSION",
        "ROUND_2_PEER_REPLIES",
        "CHAIR_MODERATION",
        "FOLLOWUP_DEBATE",
        "PORTFOLIO_DISCUSSION",
        "PORTFOLIO_MODERATION",
        "PORTFOLIO_FOLLOWUP",
        "ROUND_1_CRITIQUE",
        "ROUND_2_REBUTTAL",
        "SURVEY_REFRESHING",
        "ADJUDICATING",
    }
)


class GreatWallDaemon:
    """独立脱离 DSH 的纯 Python 多 Harness 科研编排守护进程。"""

    def __init__(
        self,
        workspace_root: str | Path,
        *,
        quotas: SlotQuotas = DEFAULT_SLOT_QUOTAS,
        watermarks: WatermarkThresholds | None = None,
        model_pool: list[ModelCandidate] | None = None,
        role_overrides: dict[str, list[ModelCandidate]] | None = None,
        poll_interval_sec: float = 3.0,
        enable_memory_guard: bool = True,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.instance_id = f"gw-py-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self.quotas = quotas
        self.watermarks = watermarks or WatermarkThresholds.from_runtime_config()
        self.poll_interval_sec = max(0.5, float(poll_interval_sec))
        self._enable_mem_guard = bool(enable_memory_guard)
        self._log = on_log or (lambda msg: print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True))

        rt_dir = self.workspace_root / ".greatwall_runtime"
        rt_dir.mkdir(parents=True, exist_ok=True)
        _paths = resolve_storage_paths(str(self.workspace_root), create_dirs=False)
        self._lock_file = Path(_paths["instance_lock_path"])

        self.gateway = SessionMcpGateway()
        self.session_store = RuntimeSessionStore(rt_dir / "runtime_sessions.json")
        self.proc_registry = ManagedProcessRegistry(rt_dir / "managed_processes")
        self.cooldowns = ProviderCooldownManager()
        self.git_scheduler = GitProcessScheduler(max_concurrency=6)
        self.live_explorers = LiveExplorerRegistry()

        self.router = MultiHarnessRouter(
            workspace_root=self.workspace_root,
            gateway=self.gateway,
            session_store=self.session_store,
            cooldowns=self.cooldowns,
            process_registry=self.proc_registry,
            default_pool=model_pool,
            role_overrides=role_overrides,
        )
        self.explorer_runner = ExplorerLifecycleRunner(
            workspace_root=self.workspace_root,
            router=self.router,
            gateway=self.gateway,
            cooldowns=self.cooldowns,
            live_registry=self.live_explorers,
            watermarks=self.watermarks,
            owner_id=self.instance_id,
            slot_cap=self.quotas.exploration,
            on_log=self._log,
        )
        self.governance = GovernanceRunner(
            workspace_root=self.workspace_root,
            router=self.router,
            gateway=self.gateway,
            on_log=self._log,
        )
        self.conference = WaveConferenceRunner(
            workspace_root=self.workspace_root,
            router=self.router,
            gateway=self.gateway,
            governance=self.governance,
            on_log=self._log,
        )
        self.effects = OutboxEffectsConsumer(
            workspace_root=self.workspace_root,
            owner_instance_id=self.instance_id,
            live_registry=self.live_explorers,
            governance=self.governance,
            conference=self.conference,
            on_log=self._log,
        )

        _db_path = resolve_storage_paths(str(self.workspace_root), create_dirs=False)["db_path"]
        self._wal_cp = BackgroundWalCheckpointer(_db_path, interval_sec=2.0)
        self._mem_guard = ManagedMemoryGuard(on_kill=lambda ev: self._log(f"[memory_guard] 精准止损失控计算进程: {ev}"))

        self._stop_ev = threading.Event()
        self._paused_ev = threading.Event()
        self._state_lock = threading.RLock()
        self._running_jobs: dict[str, concurrent.futures.Future[Any]] = {}
        self._explorer_pool: concurrent.futures.ThreadPoolExecutor | None = None
        self._support_pool: concurrent.futures.ThreadPoolExecutor | None = None
        self._last_snapshot: dict[str, Any] = {}
        self._started = False
        self._last_op_tick_at = 0.0
        self._last_slot_reconcile_at = 0.0
        self._last_wave_check_at = 0.0
        # 极简单治理项熔断器：item_key -> (fingerprint, stalled_count)，连续 2 次指纹未推进即熔断跳过
        self._breaker: dict[str, tuple[str, int]] = {}
        self._breaker_limit = 2

    def _cp(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = {"workspace_root": str(self.workspace_root), **(params or {})}
        res = dispatch_control_call(method, payload)
        return res if isinstance(res, dict) else {"ok": False, "error": str(res)}

    def start_services(self) -> None:
        if self._started:
            return
        # 1. 启动前零误杀收割上一代遗留孤儿进程
        reap = self.proc_registry.reap_stale()
        if reap.get("terminated"):
            self._log(f"[supervisor] 启动清理上一代遗留孤儿进程: {reap}")
        # 2. 抢占全院统一 host.lock（校验原 PID 是否存活，严防双活实例撞车抢单！）
        self._lock_file.parent.mkdir(parents=True, exist_ok=True)
        if self._lock_file.is_file():
            try:
                old_lock = json.loads(self._lock_file.read_text(encoding="utf-8"))
                old_pid = int(old_lock.get("pid") or 0)
                if old_pid > 0 and old_pid != os.getpid():
                    alive = inspect_process_identity(old_pid)
                    if alive is not None:
                        raise RuntimeError(
                            f"工作区已被另一个存活的 GreatWall 实例占用 (pid={old_pid}, instance={old_lock.get('instance_id')})"
                        )
            except RuntimeError:
                raise
            except Exception:
                pass
        atomic_write_text_retry(
            self._lock_file,
            json.dumps({"instance_id": self.instance_id, "pid": os.getpid(), "started_at": time.time()}, indent=2),
        )
        self.gateway.start()
        self._wal_cp.start()
        if self._enable_mem_guard:
            self._mem_guard.start()
        self._explorer_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=self.quotas.exploration + self.quotas.human_reserve + 2, thread_name_prefix="gw-exp"
        )
        self._support_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=self.quotas.support, thread_name_prefix="gw-sup"
        )
        # 3. 启动冷恢复：回收断电前卡死的重计算任务与残留孤儿槽位
        try:
            rec_jobs = self._cp("control_plane/recover_heavy_jobs", {})
            rec_slots = self._cp("control_plane/operator_slot_recover", {"owner_id": self.instance_id, "live_node_ids": []})
            self._log(
                f"[daemon] 启动冷恢复完成 recovered_jobs={len((rec_jobs.get('data') or {}).get('recovered_jobs') or [])} "
                f"recovered_slots={(rec_slots.get('data') or {}).get('recovered_slots', 0)}"
            )
        except Exception as exc:
            self._log(f"[daemon] 启动冷恢复跳过（可能尚未初始化 DB）: {redact_sensitive_text(exc)}")
        self._started = True
        self._log(f"[daemon] 已启动 instance={self.instance_id} mcp_gateway={self.gateway.base_url}")

    def stop(self) -> None:
        with self._state_lock:
            if not self._started and self._stop_ev.is_set():
                return
            self._stop_ev.set()
            self._started = False
        for nid in self.live_explorers.list_node_ids():
            self.live_explorers.cancel_node(nid, reason="daemon_shutdown")
        if self._explorer_pool is not None:
            self._explorer_pool.shutdown(wait=False, cancel_futures=True)
        if self._support_pool is not None:
            self._support_pool.shutdown(wait=False, cancel_futures=True)
        self.effects.close()
        self.router.close_all()
        self._mem_guard.stop()
        self._wal_cp.stop()
        self.gateway.stop()
        try:
            self._lock_file.unlink(missing_ok=True)
        except OSError:
            pass
        self._started = False
        self._log(f"[daemon] 已优雅停机 instance={self.instance_id}")

    stop_services = stop

    def pause(self) -> None:
        self._paused_ev.set()
        self._log("[daemon] 全局进入暂停态（快泳道与人工接管控制照常响应）")

    def resume(self) -> None:
        with self._state_lock:
            self._breaker.clear()
        self._paused_ev.clear()
        self._log("[daemon] 全局已恢复调度（并已重置单项熔断计数）")

    def _is_breaker_open(self, key: str, fp: str) -> bool:
        with self._state_lock:
            rec = self._breaker.get(key)
            return bool(rec and rec[0] == fp and rec[1] >= self._breaker_limit)

    def _record_breaker(self, key: str, fp: str, *, progressed: bool) -> bool:
        """记录治理任务执行后的推进情况；返回 True 表示本次刚刚触发熔断。"""
        with self._state_lock:
            if progressed:
                self._breaker.pop(key, None)
                return False
            prev_fp, cnt = self._breaker.get(key, ("", 0))
            new_cnt = (cnt + 1) if prev_fp == fp else 1
            self._breaker[key] = (fp, new_cnt)
            return new_cnt >= self._breaker_limit

    def is_paused(self) -> bool:
        return self._paused_ev.is_set()

    def _active_explorer_job_ids(self) -> list[str]:
        """合并在跑会话与运行中 exp:* 线程（覆盖 PRE_SPAWN 及伴随封存阶段），防误回收槽位与双线程争抢伴随。"""
        ids = set(self.live_explorers.list_node_ids())
        with self._state_lock:
            for k, fut in self._running_jobs.items():
                if k.startswith("exp:") and not fut.done():
                    ids.add(k[4:])
        return sorted(ids)

    def request_human_stop(self, reason: str = "HUMAN_CLI_STOP") -> dict[str, Any]:
        """人类收工指令：记录收工并中止在途探索，但保持 Daemon 运行以自动驱动 Stage 3 冻结包导出与盲审一步终签。"""
        res = self._cp("control_plane/record_human_stop", {"note": str(reason or "HUMAN_CLI_STOP")})
        for nid in self.live_explorers.list_node_ids():
            self.live_explorers.cancel_node(nid, reason="HUMAN_STOP")
        if res.get("ok") and self._paused_ev.is_set():
            self._paused_ev.clear()
        self._log(f"[daemon] 已记录人类收工指令 (reason={reason})，保持调度运行以完成 Stage 3 冻结终签")
        return res

    def _prune_finished_jobs(self) -> None:
        with self._state_lock:
            done_keys = [k for k, fut in self._running_jobs.items() if fut.done()]
            for k in done_keys:
                fut = self._running_jobs.pop(k)
                try:
                    exc = fut.exception()
                    if exc is not None:
                        self._log(f"[daemon] 后台任务 {k} 异常结束: {redact_sensitive_text(exc)}")
                except Exception:
                    pass

    def _submit_unique(self, pool: concurrent.futures.ThreadPoolExecutor, key: str, fn: Callable[[], Any]) -> bool:
        with self._state_lock:
            if key in self._running_jobs:
                return False
            self._running_jobs[key] = pool.submit(fn)
            return True

    def tick_once(self) -> dict[str, Any]:
        """执行单次调度节拍（可供主循环循环调用，也可供中杯测试单步精准驱动）。"""
        self._prune_finished_jobs()
        paused = self._paused_ev.is_set()
        now = time.monotonic()

        # 1. 优先消费 Outbox 双泳道（含在线热注入 Steer 与人工接管 DRAIN_AND_STOP_NODE）
        effects_count = self.effects.pump_once(paused=paused)

        # 1.5 定时推进内核 operator_tick（每 1s）与孤儿槽位对账（每 5s）
        if (now - self._last_op_tick_at) >= 1.0:
            self._last_op_tick_at = now
            self._cp("control_plane/operator_tick", {})
        if (now - self._last_slot_reconcile_at) >= 5.0:
            self._last_slot_reconcile_at = now
            self._cp(
                "control_plane/operator_slot_recover",
                {"owner_id": self.instance_id, "live_node_ids": self._active_explorer_job_ids()},
            )

        # 2. 抓取权威调度快照
        snap_res = self._cp("control_plane/schedule_snapshot", {"max_concurrent_workers": self.quotas.exploration})
        snap = snap_res.get("data") if isinstance(snap_res.get("data"), dict) else snap_res
        if not isinstance(snap, dict):
            snap = {}
        self._last_snapshot = snap
        stage = str(snap.get("stage") or "STAGE2_EVOLVE")
        eff_paused = paused or bool(snap.get("project_paused_all"))

        dispatched = 0
        if not eff_paused and self._explorer_pool is not None and self._support_pool is not None:
            # Stage 1 完整推进：并行仪器核查/锻造 + 外藏预建卡 → 种子树补齐 → 零 Token 确定性门禁放行
            if stage == "STAGE1_PARSE0" and snap.get("parse0_signed"):
                stage1_busy = False
                if not snap.get("stage1_works_checked"):
                    missing_insts = snap.get("missing_initial_instruments") or []
                    if not missing_insts:
                        self._cp("control_plane/mark_stage1_works_checked", {})
                    else:
                        w_fp = json.dumps(missing_insts, ensure_ascii=False, sort_keys=True)
                        if not self._is_breaker_open("stage1:works", w_fp):
                            def _run_s1_works(insts: list[Any] = missing_insts, fp: str = w_fp) -> None:
                                self.governance.run_works_engineer({"ticket_id": "stage1_init", "missing_initial_instruments": insts})
                                chk = self._cp("control_plane/mark_stage1_works_checked", {})
                                ok = bool((chk.get("data") or {}).get("stage1_works_checked"))
                                self._record_breaker("stage1:works", fp, progressed=ok)

                            if self._submit_unique(self._support_pool, "stage1:works", _run_s1_works):
                                dispatched += 1
                            stage1_busy = True
                if int(snap.get("external_literature_count") or 0) == 0:
                    s1_fp = "ext_count=0"
                    if not self._is_breaker_open("stage1:surveyor", s1_fp):
                        def _run_s1_surv(qlist: Any = snap.get("required_questions") or [], goal: str = str(snap.get("goal_and_completion_md") or "")) -> None:
                            self.governance.run_external_surveyor(
                                {"request_id": "stage1_init", "topic": f"子题 {qlist} 开局多流派学术文献预建卡", "query_md": goal[:2000]}
                            )
                            ns = (self._cp("control_plane/schedule_snapshot", {}).get("data") or {})
                            self._record_breaker("stage1:surveyor", s1_fp, progressed=int(ns.get("external_literature_count") or 0) > 0)

                        if self._submit_unique(self._support_pool, "stage1:surveyor", _run_s1_surv):
                            dispatched += 1
                        stage1_busy = True
                if not stage1_busy and "stage1:works" not in self._running_jobs and "stage1:surveyor" not in self._running_jobs:
                    self._cp("control_plane/ensure_parse0_seed_trees", {})
                    gate = self._cp("control_plane/pass_stage1_parse0_gate", {})
                    if (gate.get("data") or {}).get("passed"):
                        snap_res2 = self._cp("control_plane/schedule_snapshot", {"max_concurrent_workers": self.quotas.exploration})
                        if isinstance(snap_res2.get("data"), dict):
                            snap = snap_res2["data"]
                            self._last_snapshot = snap
                            stage = str(snap.get("stage") or stage)

            # Stage 3 终稿退修与一步盲审终签闭环
            if snap.get("stage3_revision_pending"):
                cs = snap.get("closure_state") or {}
                did = str(cs.get("latest_delivery_id") or "")
                dmode = str(cs.get("delivery_mode") or ("PARTIAL_ON_HUMAN_STOP" if snap.get("human_stop_active") else "FULL"))
                rnotes = str(cs.get("verifier_revision_notes") or "请对齐全部 L3 成立边界并重导冻结包")
                fp = f"rev:{did}"
                if not self._is_breaker_open(f"stage3:rev:{did}", fp):
                    def _run_s3_rev(m: str = dmode, nt: str = rnotes, k: str = f"stage3:rev:{did}", f_p: str = fp) -> None:
                        r = self.governance.run_stage3_export(delivery_mode=m, extra_note=nt)
                        self._record_breaker(k, f_p, progressed=bool(r.get("ok")))

                    if self._submit_unique(self._support_pool, f"stage3:rev:{did}", _run_s3_rev):
                        dispatched += 1
            elif snap.get("stage3_final_audit_pending"):
                cs = snap.get("closure_state") or {}
                did = str(cs.get("latest_delivery_id") or "")
                fp = f"audit:{did}"
                if did and not self._is_breaker_open(f"stage3:audit:{did}", fp):
                    def _run_s3_aud(d: str = did, k: str = f"stage3:audit:{did}", f_p: str = fp) -> None:
                        r = self.governance.run_stage3_final_audit(d)
                        self._record_breaker(k, f_p, progressed=bool(r.get("ok")))

                    if self._submit_unique(self._support_pool, f"stage3:audit:{did}", _run_s3_aud):
                        dispatched += 1
            elif stage == "STAGE2_EVOLVE":
                active_exp_jobs = set(self._active_explorer_job_ids())

                # 2.1 崩溃/交班恢复 + 离线人类授权提前交班 (`early_handoff_nodes`)
                for pnode in snap.get("pending_handoff_nodes") or []:
                    nid = str(pnode.get("node_id") or "")
                    if not nid or nid in active_exp_jobs:
                        continue
                    if self._submit_unique(
                        self._support_pool,
                        f"recover:{nid}",
                        lambda n=pnode: self.explorer_runner.run_handoff_with_companion(
                            n,
                            mode=str(n.get("pending_handoff_mode") or "CRASH_RECOVERY"),
                            explorer_summary_md=str(n.get("explorer_summary_md") or ""),
                            interrupt_reason=str(n.get("pending_handoff_reason") or "restart_recovery"),
                        ),
                    ):
                        dispatched += 1

                for enode in snap.get("early_handoff_nodes") or []:
                    nid = str(enode.get("node_id") or "")
                    if not nid or nid in active_exp_jobs:
                        continue
                    def _run_early(n: dict[str, Any] = enode) -> None:
                        sm = str(n.get("explorer_summary_md") or "").strip() or "（人类已显式授权提前交班封存，请以工作树工件与正式观测为准）"
                        self._cp(
                            "control_plane/record_pending_handoff",
                            {"node_id": str(n["node_id"]), "mode": "HANDOFF_SEAL", "explorer_summary_md": sm, "reason": "EARLY_HANDOFF_AUTHORIZED"},
                        )
                        self.explorer_runner.run_handoff_with_companion(
                            n, mode="HANDOFF_SEAL", explorer_summary_md=sm, interrupt_reason="EARLY_HANDOFF_AUTHORIZED"
                        )

                    if self._submit_unique(self._support_pool, f"early:{nid}", _run_early):
                        dispatched += 1

                # 2.15 PRE_SPAWN 伴随整备（单独走 support_pool 落盘 save_spawn_guidance，写完由内核自动推入 explorers_ready_to_run）
                for bnode in snap.get("explorers_needing_briefing") or []:
                    nid = str(bnode.get("node_id") or "")
                    if not nid or nid in active_exp_jobs:
                        continue
                    bfp = f"brief:{nid}:{bnode.get('updated_at') or ''}"
                    if self._is_breaker_open(f"brief:{nid}", bfp):
                        continue
                    def _run_brief(n: dict[str, Any] = bnode, k: str = f"brief:{nid}", f_p: str = bfp) -> None:
                        txt = self.explorer_runner.run_pre_spawn_briefing(n, force=True)
                        self._record_breaker(k, f_p, progressed=bool(txt))

                    if self._submit_unique(self._support_pool, f"brief:{nid}", _run_brief):
                        dispatched += 1

                # 2.2 中观颠倒双盲审：`pending_reviews` 内按 `review_status` 精准分流 Stage 1 初筛 vs Stage 2 盲化实跑
                for item in snap.get("pending_reviews") or []:
                    rid = str(item.get("review_id") or "")
                    rst = str(item.get("review_status") or "").strip().upper()
                    if not rid:
                        continue
                    rfp = f"{rid}:{rst}"
                    if rst in ("STAGE1_TRIAGE", "STAGE1_BLIND") and not self._is_breaker_open(f"s1:{rid}", rfp):
                        def _run_s1(it: dict[str, Any] = item, k: str = f"s1:{rid}", f_p: str = rfp) -> None:
                            r = self.governance.run_stage1_triage(it)
                            self._record_breaker(k, f_p, progressed=bool(r.get("ok")))

                        if self._submit_unique(self._support_pool, f"s1:{rid}", _run_s1):
                            dispatched += 1
                    elif rst in ("STAGE2_BLIND_VERIFY", "STAGE2_UNBLIND") and not self._is_breaker_open(f"s2:{rid}", rfp):
                        def _run_s2(it: dict[str, Any] = item, k: str = f"s2:{rid}", f_p: str = rfp) -> None:
                            r = self.governance.run_stage2_blind_verify(it)
                            self._record_breaker(k, f_p, progressed=bool(r.get("ok")))

                        if self._submit_unique(self._support_pool, f"s2:{rid}", _run_s2):
                            dispatched += 1

                # 2.25 空子题冷启动会 + 非强制波次开会检查 + 宏观双场无主席海报会推进
                for csq in snap.get("questions_needing_cold_start_conference") or []:
                    q_str = str(csq or "").strip()
                    if q_str and not self._is_breaker_open(f"cold_wave:{q_str}", f"cold:{q_str}"):
                        self._cp(
                            "control_plane/open_wave_conference",
                            {"question_id": q_str, "force": True, "human_agenda_md": f"子题 {q_str} 当前无活跃学派树，请作为冷启动研讨会评估开新树/复苏或收敛。"},
                        )
                if not snap.get("human_stop_active") and not (snap.get("active_wave_conferences") or []) and (now - self._last_wave_check_at) >= 15.0:
                    self._last_wave_check_at = now
                    for rq in snap.get("required_questions") or []:
                        self._cp("control_plane/open_wave_conference", {"question_id": str(rq), "force": False})

                runnable_confs = [
                    c for c in (snap.get("active_wave_conferences") or [])
                    if str(c.get("status") or "").strip().upper() in RUNNABLE_WAVE_STATUSES
                ]
                for conf in runnable_confs:
                    cid = str(conf.get("conference_id") or "")
                    cfp = f"{cid}:{conf.get('status')}:{len(conf.get('posts') or [])}"
                    if not cid:
                        continue
                    if self._is_breaker_open(f"conf:{cid}", cfp):
                        self._cp("control_plane/fail_wave_conference", {"conference_id": cid, "reason": "CIRCUIT_BREAKER_STALLED"})
                        continue
                    def _run_conf(c: dict[str, Any] = conf, k: str = f"conf:{cid}", f_p: str = cfp) -> None:
                        r = self.conference.run_conference(c)
                        if self._record_breaker(k, f_p, progressed=bool(r.get("ok"))):
                            self._cp("control_plane/fail_wave_conference", {"conference_id": str(c.get("conference_id") or ""), "reason": "CIRCUIT_BREAKER_STALLED"})

                    if self._submit_unique(self._support_pool, f"conf:{cid}", _run_conf):
                        dispatched += 1

                # 2.3 外藏采编 (`pending_surveys`) 与仪器科（工单 + 熔断抢修 + 待复核队列）
                for req in snap.get("pending_surveys") or []:
                    qid = str(req.get("request_id") or req.get("id") or "")
                    if qid and self._submit_unique(self._support_pool, f"surv:{qid}", lambda r=req: self.governance.run_external_surveyor(r)):
                        dispatched += 1
                works_bundle = {
                    "open_works_tickets": snap.get("open_works_tickets") or [],
                    "unhealthy_instruments": snap.get("unhealthy_instruments") or [],
                    "pending_revalidation": snap.get("pending_revalidation") or [],
                }
                if any(works_bundle.values()):
                    w_fp = json.dumps(
                        [
                            [t.get("ticket_id") for t in works_bundle["open_works_tickets"]],
                            [i.get("instrument_id") for i in works_bundle["unhealthy_instruments"]],
                            len(works_bundle["pending_revalidation"]),
                        ],
                        ensure_ascii=False,
                    )
                    if not self._is_breaker_open("works:queue", w_fp):
                        def _run_wq(wb: dict[str, Any] = works_bundle, f_p: str = w_fp) -> None:
                            r = self.governance.run_works_engineer({"ticket_id": "works_queue", **wb})
                            self._record_breaker("works:queue", f_p, progressed=bool(r.get("ok")))

                        if self._submit_unique(self._support_pool, "works:queue", _run_wq):
                            dispatched += 1

                # 2.35 自动按树配额补槽（`reconcile_tree_spawns`）并检查 Stage 3 结项导出门禁
                if not snap.get("human_stop_active") and int(snap.get("open_frontier_leads_count") or 0) > 0:
                    rec_sp = self._cp("control_plane/reconcile_tree_spawns", {})
                    if (rec_sp.get("data") or {}).get("spawned_nodes"):
                        snap_res3 = self._cp("control_plane/schedule_snapshot", {"max_concurrent_workers": self.quotas.exploration})
                        if isinstance(snap_res3.get("data"), dict):
                            snap = snap_res3["data"]
                            self._last_snapshot = snap

                cgate = snap.get("closure_gate") if isinstance(snap.get("closure_gate"), dict) else {}
                cstate = snap.get("closure_state") if isinstance(snap.get("closure_state"), dict) else {}
                slot_ledger = snap.get("operator_slot_ledger") if isinstance(snap.get("operator_slot_ledger"), dict) else {}
                if (
                    bool(cgate.get("closure_allowed"))
                    and str(cstate.get("status") or "OPEN").upper() == "OPEN"
                    and not self._active_explorer_job_ids()
                    and not (slot_ledger.get("draining") or [])
                    and not (snap.get("pending_handoff_nodes") or [])
                    and not runnable_confs
                ):
                    dmode = str(cgate.get("mode") or ("PARTIAL_ON_HUMAN_STOP" if snap.get("human_stop_active") else "FULL"))
                    if not self._is_breaker_open("stage3:export", dmode):
                        def _run_s3_exp(m: str = dmode) -> None:
                            r = self.governance.run_stage3_export(delivery_mode=m)
                            self._record_breaker("stage3:export", m, progressed=bool(r.get("ok")))

                        if self._submit_unique(self._support_pool, "stage3:export", _run_s3_exp):
                            dispatched += 1

                # 2.4 探索者槽位派发（仅派已完成 PRE_SPAWN 的 explorers_ready_to_run；区分 normal / human_reserve / revise_short）
                active_exp_count = len(self._active_explorer_job_ids())
                for node in snap.get("explorers_ready_to_run") or []:
                    nid = str(node.get("node_id") or "")
                    if not nid or nid in active_exp_jobs:
                        continue
                    is_rev = bool(node.get("is_revise_leaf")) or str(node.get("node_status") or "") == "ACTIVE_REVISING"
                    is_human_prio = bool(node.get("is_human_reserve") or node.get("operator_named"))
                    cap = (self.quotas.exploration + self.quotas.human_reserve + (2 if is_rev else 0)) if (is_human_prio or is_rev) else self.quotas.exploration
                    if active_exp_count >= cap:
                        continue
                    node_with_goal = {**node, "_snapshot_goal_md": str(snap.get("goal_and_completion_md") or "")}
                    if self._submit_unique(
                        self._explorer_pool,
                        f"exp:{nid}",
                        lambda n=node_with_goal: self.explorer_runner.run_explorer_node(n, stop_event=self._stop_ev),
                    ):
                        active_exp_jobs.add(nid)
                        active_exp_count += 1
                        dispatched += 1

        # 3. 导出同构遥测摘要
        export_epoch_telemetry_summary(
            self.workspace_root,
            snapshot=snap,
            active_explorers=self.live_explorers.list_node_ids(),
            cooldown_snapshot=self.cooldowns.snapshot(),
            paused=paused,
            stage=stage,
        )
        return {
            "stage": stage,
            "paused": paused,
            "effects_handled": effects_count,
            "dispatched": dispatched,
            "active_jobs": len(self._running_jobs),
            "active_explorers": self.live_explorers.list_node_ids(),
            "has_cooling": self.cooldowns.has_any_cooling(),
        }

    def run_forever(self, *, max_idle_streak: int = 0) -> None:
        """运行常驻主循环；若 `max_idle_streak > 0` 则连续空闲超限自动优雅退场（测试/批跑模式）。"""
        self.start_services()
        idle_streak = 0
        try:
            while not self._stop_ev.is_set():
                st = self.tick_once()
                if max_idle_streak > 0 and not self._paused_ev.is_set():
                    keep = should_continue_idle_loop(
                        active_workers=st["active_jobs"],
                        pending_jobs=st["dispatched"],
                        pending_effects=st["effects_handled"],
                        has_provider_cooling=st["has_cooling"],
                        has_node_cooling=False,
                        idle_streak=idle_streak,
                        max_idle_streak=max_idle_streak,
                    )
                    if st["active_jobs"] == 0 and st["dispatched"] == 0 and st["effects_handled"] == 0 and not st["has_cooling"]:
                        idle_streak += 1
                    else:
                        idle_streak = 0
                    if not keep:
                        self._log(f"[daemon] 连续 {idle_streak} 拍无待办且无冷却，自然结案退出")
                        break
                self._stop_ev.wait(self.poll_interval_sec)
        finally:
            self.stop()

    def status_report(self) -> dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "workspace_root": str(self.workspace_root),
            "paused": self.is_paused(),
            "mcp_gateway_url": self.gateway.base_url if self._started else "",
            "active_explorers": self.live_explorers.list_node_ids(),
            "active_jobs": sorted(self._running_jobs.keys()),
            "cooldowns": self.cooldowns.snapshot(),
            "anchor_card_md": build_chief_anchor_card(
                self._last_snapshot,
                active_explorers=self.live_explorers.list_node_ids(),
                cooldown_snapshot=self.cooldowns.snapshot(),
                chief_inbox=self.effects.get_chief_inbox(),
                paused=self.is_paused(),
            ),
        }
