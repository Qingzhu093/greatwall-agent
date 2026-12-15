"""GreatWall v0.5 脱离 DSH 的独立 Python 无头多波编排主循环（`daemon/loop.py`）。

1:1 零缩水对齐原版 `dsh_plugin/lib/orchestrator.js` + `dispatch_stage{1,2,3}.js` + `worker_slots.js`：
1. 三桶动态算力流转（`WorkerSlotAllocator`）：独立区分 `normal` / `revise_short` / `human_reserve`，
   每拍实时对齐 `snap.slot_cap / human_reserve_slots / max_revise_per_family`，并对 `PRE_SPAWN` 按空闲槽位节流（清 #17）；
2. 单项指数退避熔断（`GovernanceItemCircuitBreaker`，10 分钟半开 + 断网豁免）与精确研讨会 `board_state_json` 指纹，
   叠加 pending handoff 无遗嘱降级 `CRASH_RECOVERY`（清 #18）；
3. `pending_surveys` 正确读取 `req_id`（清 #19）、空子题冷启动区分“全树休耕 vs 0 棵树”并纳入熔断（清 #22）；
4. `run_forever` 完整纳入 `hasPendingHumanWait` 与 `ExplorerNodeCooldowns`（清 #20）；
5. `pause() / resume()` 完整联动控制面 `pause_node / mark_node_yielded / resume_node / inspect_rulings_draft`（清 #21）；
6. 探索者开局与 Stage 1 外藏采编透传完整 `snap` 与全卷目标（零 `[:1800]/[:2000]` 截断，清 #5）。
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
from .worker_slots import (
    ExplorerNodeCooldowns,
    GovernanceItemCircuitBreaker,
    WorkerSlotAllocator,
    build_wave_conference_fingerprint,
    select_dispatchable_explorers,
)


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


def has_pending_human_wait(snap: dict[str, Any] | None) -> bool:
    """1:1 还原 `orchestrator.js:818-827` 人类审批/人工接管/休眠等待判据（清 #20）。"""
    if not isinstance(snap, dict) or not snap:
        return False
    active_confs = snap.get("active_wave_conferences") or snap.get("active_conferences") or []
    slot_ledger = snap.get("operator_slot_ledger") if isinstance(snap.get("operator_slot_ledger"), dict) else {}
    return bool(
        snap.get("project_paused_all")
        or (snap.get("pending_proposals") or [])
        or any(str((a or {}).get("ends_on_kind") or "") != "MANUAL" for a in (snap.get("active_arrangements") or []) if isinstance(a, dict))
        or int(snap.get("pending_effects_count") or 0) > 0
        or any(str((op or {}).get("status") or "").upper() == "DRAINING" for op in (snap.get("operation_receipts") or []) if isinstance(op, dict))
        or (slot_ledger.get("draining") or [])
        or (slot_ledger.get("hibernated_or_human") or [])
        or (snap.get("human_paused_nodes") or [])
        or any(str((c or {}).get("status") or "").upper() == "PENDING_HUMAN_APPROVAL" for c in active_confs if isinstance(c, dict))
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
        self.cooldowns = ProviderCooldownManager(state_file=rt_dir / "provider_cooldowns.json")
        self.node_cooldowns = ExplorerNodeCooldowns()
        self.slot_allocator = WorkerSlotAllocator(
            max_workers=self.quotas.exploration,
            human_reserve_slots=self.quotas.human_reserve,
            max_revise_per_family=1,
        )
        self.item_breaker = GovernanceItemCircuitBreaker(max_stalled_runs=2, cooldown_sec=600.0)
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
        self._stop_ev = threading.Event()
        self._paused_ev = threading.Event()
        self.conference = WaveConferenceRunner(
            workspace_root=self.workspace_root,
            router=self.router,
            gateway=self.gateway,
            governance=self.governance,
            stop_event=self._stop_ev,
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

        self._state_lock = threading.RLock()
        self._running_jobs: dict[str, concurrent.futures.Future[Any]] = {}
        self._explorer_pool: concurrent.futures.ThreadPoolExecutor | None = None
        self._support_pool: concurrent.futures.ThreadPoolExecutor | None = None
        self._last_snapshot: dict[str, Any] = {}
        self._started = False
        self._last_op_tick_at = 0.0
        self._last_slot_reconcile_at = 0.0
        self._last_wave_check_at = 0.0

    def _cp(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = {"workspace_root": str(self.workspace_root), **(params or {})}
        res = dispatch_control_call(method, payload)
        return res if isinstance(res, dict) else {"ok": False, "error": str(res)}

    def start_services(self) -> None:
        if self._started:
            return
        reap = self.proc_registry.reap_stale()
        if reap.get("terminated"):
            self._log(f"[supervisor] 启动清理上一代遗留孤儿进程: {reap}")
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
        # 线程池留足余量承载 normal + human_reserve + 多树并发 revise_short
        self._explorer_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(8, self.quotas.exploration + self.quotas.human_reserve + 6),
            thread_name_prefix="gw-exp",
        )
        self._support_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(4, self.quotas.support),
            thread_name_prefix="gw-sup",
        )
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

    def pause(self) -> dict[str, Any]:
        """1:1 还原 `orchestrator.js:pauseBackground`：暂停调度并联动控制面切入人类接管态（清 #21）。"""
        self._paused_ev.set()
        target_ids = set(self._active_explorer_job_ids())
        snap_res = self._cp("control_plane/schedule_snapshot", {})
        snap = snap_res.get("data") if isinstance(snap_res.get("data"), dict) else {}
        for n in snap.get("explorers_ready_to_run") or []:
            if isinstance(n, dict) and n.get("node_id"):
                target_ids.add(str(n["node_id"]))
        paused_ids: list[str] = []
        running_live = set(self.live_explorers.list_node_ids())
        for nid in sorted(target_ids):
            res = self._cp(
                "control_plane/pause_node",
                {"node_id": nid, "actor_source": "human_ui", "reason": "GLOBAL_PAUSE_HUMAN_TAKEOVER"},
            )
            if not res.get("ok"):
                continue
            paused_ids.append(nid)
            if nid not in running_live:
                self._cp(
                    "control_plane/mark_node_yielded",
                    {"node_id": nid, "details": {"reason": "GLOBAL_PAUSE_QUEUED_NODE"}},
                )
        self._log(f"[daemon] 全局进入暂停态（已联动控制面暂停 {len(paused_ids)} 个节点，快泳道照常响应）")
        return {"paused": True, "paused_node_ids": paused_ids}

    def resume(self) -> dict[str, Any]:
        """1:1 还原 `orchestrator.js:resumeBackground`：逐个恢复暂停节点做 SHA 对账并只读检阅裁决草稿（清 #21）。"""
        resumed_ids: list[str] = []
        snap_res = self._cp("control_plane/schedule_snapshot", {})
        snap = snap_res.get("data") if isinstance(snap_res.get("data"), dict) else {}
        for n in snap.get("human_paused_nodes") or []:
            nid = str((n or {}).get("node_id") or "").strip() if isinstance(n, dict) else ""
            if not nid:
                continue
            r = self._cp(
                "control_plane/resume_node",
                {"node_id": nid, "actor_source": "human_ui", "cross_branch_note": "GLOBAL_RESUME_FULL_AUTOPILOT"},
            )
            if r.get("ok"):
                resumed_ids.append(nid)
        draft_res = self._cp("control_plane/inspect_rulings_draft", {})
        draft_notice = draft_res.get("data") if isinstance(draft_res.get("data"), dict) else None
        self.item_breaker.reset_all()
        self.node_cooldowns.reset_all()
        self._paused_ev.clear()
        self._log(f"[daemon] 全局已恢复调度（并已重置单项熔断计数，SHA 对账恢复 {len(resumed_ids)} 个节点）")
        return {"resumed": True, "resumed_node_ids": resumed_ids, "draft_notice": draft_notice}

    def _is_breaker_open(self, key: str, fp: str) -> bool:
        return self.item_breaker.is_broken(key, fp)

    def _record_breaker(self, key: str, fp: str, *, progressed: bool, skip_on_transient_network: bool = False) -> bool:
        res = self.item_breaker.record(
            key,
            fp,
            progressed=progressed,
            skip_on_transient_network=skip_on_transient_network,
        )
        return bool(res.get("newly_broken"))

    def is_paused(self) -> bool:
        return self._paused_ev.is_set()

    def _active_explorer_job_ids(self) -> list[str]:
        ids = set(self.live_explorers.list_node_ids())
        with self._state_lock:
            for k, fut in self._running_jobs.items():
                if k.startswith("exp:") and not fut.done():
                    ids.add(k[4:])
        return sorted(ids)

    def _available_brief_slots(self, snap: dict[str, Any]) -> int:
        """1:1 还原 `orchestrator.js:getAvailableBriefSlots` 对 `PRE_SPAWN` 按空闲槽节流（清 #17）。"""
        with self._state_lock:
            running_briefings = sum(1 for k, f in self._running_jobs.items() if k.startswith("brief:") and not f.done())
        active_set = set(self._active_explorer_job_ids())
        ready_waiting_normal = sum(
            1
            for n in (snap.get("explorers_ready_to_run") or [])
            if isinstance(n, dict)
            and str(n.get("slot_tier") or "") not in ("human_reserve", "revise_short")
            and str(n.get("node_id") or "") not in active_set
        )
        util = snap.get("slot_utilization") if isinstance(snap.get("slot_utilization"), dict) else {}
        if snap.get("operator_plane") and "free_slots" in util:
            free = int(util.get("free_slots") or 0)
        else:
            free = int(self.slot_allocator.snapshot()["free_normal_slots"])
        return max(0, free - running_briefings - ready_waiting_normal)

    def request_human_stop(self, reason: str = "HUMAN_CLI_STOP") -> dict[str, Any]:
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
        """执行单次调度节拍（三桶动态槽位 + 精确熔断指纹 + 完整微/中/宏观编排）。"""
        self._prune_finished_jobs()
        paused = self._paused_ev.is_set()
        now = time.monotonic()

        effects_count = self.effects.pump_once(paused=paused)

        if (now - self._last_op_tick_at) >= 1.0:
            self._last_op_tick_at = now
            self._cp("control_plane/operator_tick", {})
        if (now - self._last_slot_reconcile_at) >= 5.0:
            self._last_slot_reconcile_at = now
            self._cp(
                "control_plane/operator_slot_recover",
                {"owner_id": self.instance_id, "live_node_ids": self._active_explorer_job_ids()},
            )

        snap_res = self._cp("control_plane/schedule_snapshot", {"max_concurrent_workers": self.quotas.exploration})
        snap = snap_res.get("data") if isinstance(snap_res.get("data"), dict) else snap_res
        if not isinstance(snap, dict):
            snap = {}
        self._last_snapshot = snap

        # 动态同步三桶算力配额（Parse 0 / 运行期热更新立即生效，清 #17）
        if snap.get("operator_plane") or snap.get("slot_cap") is not None:
            self.slot_allocator.set_limits(
                max_workers=int(snap["slot_cap"]) if snap.get("slot_cap") else None,
                human_reserve_slots=int(snap["human_reserve_slots"]) if snap.get("human_reserve_slots") is not None else None,
                max_revise_per_family=int(snap["max_revise_per_family"]) if snap.get("max_revise_per_family") is not None else None,
            )

        stage = str(snap.get("stage") or "STAGE2_EVOLVE")
        eff_paused = paused or bool(snap.get("project_paused_all"))

        dispatched = 0
        if not eff_paused and self._explorer_pool is not None and self._support_pool is not None:
            # Stage 1 完整推进：并行仪器锻造 + 外藏全卷多流派预建卡 → 种子树补齐 → 零 Token 门禁放行
            if stage == "STAGE1_PARSE0" and snap.get("parse0_signed"):
                stage1_busy = False
                if not snap.get("stage1_works_checked"):
                    missing_insts = snap.get("missing_initial_instruments") or []
                    if not missing_insts:
                        self._cp("control_plane/mark_stage1_works_checked", {})
                    else:
                        w_fp = json.dumps(missing_insts, ensure_ascii=False, sort_keys=True)
                        if not self._is_breaker_open("stage1:works", w_fp):
                            goal_full = str(snap.get("goal_and_completion_md") or "")
                            def _run_s1_works(insts: list[Any] = missing_insts, fp: str = w_fp, g: str = goal_full) -> None:
                                self.governance.run_works_engineer(
                                    {
                                        "ticket_id": "stage1_init",
                                        "is_stage1_init": True,
                                        "missing_initial_instruments": insts,
                                        "goal_and_completion_md": g,
                                    }
                                )
                                chk = self._cp("control_plane/mark_stage1_works_checked", {})
                                ok = bool((chk.get("data") or {}).get("stage1_works_checked"))
                                self._record_breaker("stage1:works", fp, progressed=ok)

                            if self._submit_unique(self._support_pool, "stage1:works", _run_s1_works):
                                dispatched += 1
                            stage1_busy = True
                if int(snap.get("external_literature_count") or 0) == 0:
                    s1_fp = "ext_count=0"
                    if not self._is_breaker_open("stage1:surveyor", s1_fp):
                        req_qs = snap.get("required_questions") or []
                        goal_full = str(snap.get("goal_and_completion_md") or "")
                        def _run_s1_surv(qlist: Any = req_qs, goal: str = goal_full) -> None:
                            self.governance.run_external_surveyor(
                                {
                                    "req_id": "stage1_init",
                                    "is_stage1_init": True,
                                    "required_questions": qlist,
                                    "goal_and_completion_md": goal,
                                }
                            )
                            ns = self._cp("control_plane/schedule_snapshot", {}).get("data") or {}
                            self._record_breaker("stage1:surveyor", s1_fp, progressed=int(ns.get("external_literature_count") or 0) > 0)

                        if self._submit_unique(self._support_pool, "stage1:surveyor", _run_s1_surv):
                            dispatched += 1
                        stage1_busy = True
                if not stage1_busy and "stage1:works" not in self._running_jobs and "stage1:surveyor" not in self._running_jobs:
                    self._cp("control_plane/ensure_parse0_seed_trees", {})
                    gate = self._cp("control_plane/pass_stage1_parse0_gate", {})
                    if (gate.get("data") or {}).get("passed"):
                        snap_res2 = self._cp("control_plane/schedule_snapshot", {"max_concurrent_workers": self.slot_allocator.max_workers})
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

                # 2.1 崩溃/交班恢复（清 #18：无遗嘱降级 CRASH_RECOVERY + 熔断保护）+ 离线提前交班
                for pnode in snap.get("pending_handoff_nodes") or []:
                    nid = str(pnode.get("node_id") or "")
                    if not nid or nid in active_exp_jobs:
                        continue
                    rfp = f"{pnode.get('pending_handoff_mode')}:{pnode.get('updated_at') or ''}"
                    if self._is_breaker_open(f"recover:{nid}", rfp):
                        continue
                    persisted_sum = str(pnode.get("explorer_summary_md") or "").strip()
                    p_mode = str(pnode.get("pending_handoff_mode") or "").strip().upper()
                    eff_mode = "HANDOFF_SEAL" if (p_mode == "HANDOFF_SEAL" and persisted_sum) else "CRASH_RECOVERY"
                    eff_reason = (
                        "host_restart_before_summary_persisted"
                        if (p_mode == "HANDOFF_SEAL" and not persisted_sum)
                        else str(pnode.get("pending_handoff_reason") or "host_restart_recovery")
                    )
                    def _run_rec(
                        n: dict[str, Any] = pnode,
                        m: str = eff_mode,
                        sm: str = persisted_sum,
                        rs: str = eff_reason,
                        k: str = f"recover:{nid}",
                        f_p: str = rfp,
                    ) -> None:
                        r = self.explorer_runner.run_handoff_with_companion(
                            n, mode=m, explorer_summary_md=sm, interrupt_reason=rs
                        )
                        self._record_breaker(k, f_p, progressed=bool(r.get("ok")))

                    if self._submit_unique(self._support_pool, f"recover:{nid}", _run_rec):
                        dispatched += 1

                for enode in snap.get("early_handoff_nodes") or []:
                    nid = str(enode.get("node_id") or "")
                    if not nid or nid in active_exp_jobs:
                        continue
                    efp = f"early:{nid}:{enode.get('control_generation') or 1}:{enode.get('updated_at') or ''}"
                    if self._is_breaker_open(f"early:{nid}", efp):
                        continue
                    def _run_early(n: dict[str, Any] = enode, k: str = f"early:{nid}", f_p: str = efp) -> None:
                        sm = str(n.get("explorer_summary_md") or "").strip() or "（人类已从暂停接管态显式授权提前交班封存，请以工作树工件与最新正式观测收据为准）"
                        self._cp(
                            "control_plane/record_pending_handoff",
                            {"node_id": str(n["node_id"]), "mode": "HANDOFF_SEAL", "explorer_summary_md": sm, "reason": "EARLY_HANDOFF_AUTHORIZED"},
                        )
                        r = self.explorer_runner.run_handoff_with_companion(
                            n, mode="HANDOFF_SEAL", explorer_summary_md=sm, interrupt_reason="EARLY_HANDOFF_AUTHORIZED"
                        )
                        self._record_breaker(k, f_p, progressed=bool(r.get("ok")))

                    if self._submit_unique(self._support_pool, f"early:{nid}", _run_early):
                        dispatched += 1

                # 2.15 PRE_SPAWN 伴随整备（清 #17：按空闲槽位节流，避免无谓抢跑排队节点）
                avail_brief_slots = self._available_brief_slots(snap)
                for bnode in snap.get("explorers_needing_briefing") or []:
                    if avail_brief_slots <= 0:
                        break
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
                        avail_brief_slots -= 1

                # 2.2 中观颠倒双盲审（Stage 1 初筛 vs Stage 2 盲化实跑，瞬态断网豁免熔断）
                for item in snap.get("pending_reviews") or []:
                    rid = str(item.get("review_id") or "")
                    rst = str(item.get("review_status") or "").strip().upper()
                    if not rid:
                        continue
                    rfp = f"{rid}:{rst}"
                    if rst in ("STAGE1_TRIAGE", "STAGE1_BLIND") and not self._is_breaker_open(f"s1:{rid}", rfp):
                        def _run_s1(it: dict[str, Any] = item, k: str = f"s1:{rid}", f_p: str = rfp) -> None:
                            r = self.governance.run_stage1_triage(it)
                            self._record_breaker(
                                k, f_p, progressed=bool(r.get("ok")), skip_on_transient_network=bool(r.get("transient_network"))
                            )

                        if self._submit_unique(self._support_pool, f"s1:{rid}", _run_s1):
                            dispatched += 1
                    elif rst in ("STAGE2_BLIND_VERIFY", "STAGE2_UNBLIND") and not self._is_breaker_open(f"s2:{rid}", rfp):
                        def _run_s2(it: dict[str, Any] = item, k: str = f"s2:{rid}", f_p: str = rfp) -> None:
                            r = self.governance.run_stage2_blind_verify(it)
                            self._record_breaker(
                                k, f_p, progressed=bool(r.get("ok")), skip_on_transient_network=bool(r.get("transient_network"))
                            )

                        if self._submit_unique(self._support_pool, f"s2:{rid}", _run_s2):
                            dispatched += 1

                # 2.25 空子题冷启动会（清 #22：区分全树休耕 vs 0 棵树 + 纳入熔断保护）+ 宏观双场海报会
                all_fams = snap.get("method_families") if isinstance(snap.get("method_families"), list) else []
                for csq in snap.get("questions_needing_cold_start_conference") or []:
                    q_str = str(csq or "").strip()
                    cs_key = f"cold_wave:{q_str}"
                    cs_fp = f"cold:{q_str}"
                    if not q_str or self._is_breaker_open(cs_key, cs_fp):
                        continue
                    dormant = [
                        f for f in all_fams
                        if isinstance(f, dict)
                        and str(f.get("question_id") or "") == q_str
                        and str(f.get("family_status") or "ACTIVE").upper() == "ACTIVE"
                    ]
                    if dormant:
                        fam_names = ", ".join(str(f.get("family_id") or "") for f in dormant)
                        agenda_txt = (
                            f"子题 {q_str} 当前所有既有学派树（{fam_names}）均处于休耕状态（活跃槽位为 0），"
                            "请按研讨会流程评估是否恢复既有树槽位（SET_TREE_SLOTS）、开辟新正交树（OPEN_NEW_TREE）或优雅止盈收敛（CONVERGE_SUBPROBLEM）。"
                        )
                    else:
                        agenda_txt = f"子题 {q_str} 当前尚无活跃学派树，请作为 0 末端冷启动脉冲研讨会直入 ADJUDICATING 开拓首批 2–3 棵正交学派树（OPEN_NEW_TREE）。"
                    res_cold = self._cp(
                        "control_plane/open_wave_conference",
                        {"question_id": q_str, "force": True, "human_agenda_md": agenda_txt},
                    )
                    opened = bool(res_cold.get("ok") and (res_cold.get("data") or {}).get("conference_id"))
                    self._record_breaker(cs_key, cs_fp, progressed=opened)

                if not snap.get("human_stop_active") and not (snap.get("active_wave_conferences") or []) and (now - self._last_wave_check_at) >= 15.0:
                    self._last_wave_check_at = now
                    for rq in snap.get("required_questions") or []:
                        self._cp("control_plane/open_wave_conference", {"question_id": str(rq), "force": False})

                runnable_confs = [
                    c for c in (snap.get("active_wave_conferences") or [])
                    if isinstance(c, dict) and str(c.get("status") or "").strip().upper() in RUNNABLE_WAVE_STATUSES
                ]
                for conf in runnable_confs:
                    cid = str(conf.get("conference_id") or "")
                    if not cid:
                        continue
                    # 清 #18：精确解析 board_state_json 完整指纹，并仅在永久熔断时才中止会议
                    cfp = build_wave_conference_fingerprint(conf)
                    ckey = f"conf:{cid}"
                    if self.item_breaker.is_permanently_tripped(ckey, cfp):
                        self._cp("control_plane/fail_wave_conference", {"conference_id": cid, "reason": "CIRCUIT_BREAKER_STALLED"})
                        continue
                    if self._is_breaker_open(ckey, cfp):
                        continue

                    def _run_conf(c: dict[str, Any] = conf, k: str = ckey, f_p: str = cfp) -> None:
                        r = self.conference.advance_conference(c)
                        after_row = self.conference._read_conference_row(str(c.get("conference_id") or ""))
                        after_fp = build_wave_conference_fingerprint(after_row) if after_row else f_p
                        progressed = bool(r.get("ok")) or (after_fp != f_p)
                        rec_info = self.item_breaker.record(k, f_p, progressed=progressed)
                        if rec_info.get("permanently_tripped"):
                            self._cp("control_plane/fail_wave_conference", {"conference_id": str(c.get("conference_id") or ""), "reason": "CIRCUIT_BREAKER_STALLED"})

                    if self._submit_unique(self._support_pool, ckey, _run_conf):
                        dispatched += 1

                # 2.3 外藏采编（清 #19：正确读取 req_id）与仪器科队列
                pending_surveys = [r for r in (snap.get("pending_surveys") or []) if isinstance(r, dict)]
                active_surv_reqs: list[tuple[str, str, dict[str, Any]]] = []
                for req in pending_surveys:
                    rid = str(req.get("req_id") or req.get("request_id") or req.get("id") or "").strip()
                    if not rid:
                        continue
                    sfp = f"req:{rid}:{req.get('status') or 'PENDING'}"
                    if not self._is_breaker_open(f"survey:{rid}", sfp):
                        active_surv_reqs.append((rid, sfp, req))
                if active_surv_reqs:
                    req_ids = [x[0] for x in active_surv_reqs]
                    first_req = active_surv_reqs[0][2]
                    def _run_surv_batch(
                        rids: list[str] = req_ids,
                        sample: dict[str, Any] = first_req,
                        tracked: list[tuple[str, str, dict[str, Any]]] = active_surv_reqs,
                    ) -> None:
                        res = self.governance.run_external_surveyor(
                            {
                                **sample,
                                "req_id": rids[0],
                                "req_ids": rids,
                            }
                        )
                        ns = self._cp("control_plane/schedule_snapshot", {}).get("data") or {}
                        still_ids = {
                            str(x.get("req_id") or x.get("request_id") or x.get("id") or "")
                            for x in (ns.get("pending_surveys") or [])
                            if isinstance(x, dict)
                        }
                        for r_id, s_fp, _ in tracked:
                            self._record_breaker(f"survey:{r_id}", s_fp, progressed=(r_id not in still_ids or bool(res.get("ok"))))

                    if self._submit_unique(self._support_pool, "survey:pending", _run_surv_batch):
                        dispatched += 1

                works_bundle = {
                    "open_works_tickets": snap.get("open_works_tickets") or [],
                    "unhealthy_instruments": snap.get("unhealthy_instruments") or [],
                    "pending_revalidation": snap.get("pending_revalidation") or [],
                }
                if any(works_bundle.values()):
                    w_fp = json.dumps(
                        [
                            [t.get("ticket_id") for t in works_bundle["open_works_tickets"] if isinstance(t, dict)],
                            [i.get("instrument_id") for i in works_bundle["unhealthy_instruments"] if isinstance(i, dict)],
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

                # 2.35 自动按树配额补槽与 Stage 3 导出门禁
                if not snap.get("human_stop_active") and int(snap.get("open_frontier_leads_count") or 0) > 0:
                    rec_sp = self._cp("control_plane/reconcile_tree_spawns", {})
                    if (rec_sp.get("data") or {}).get("spawned_nodes"):
                        snap_res3 = self._cp("control_plane/schedule_snapshot", {"max_concurrent_workers": self.slot_allocator.max_workers})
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

                # 2.4 三桶独立探索槽位派发（清 #17, #5, #64：派发前拦截已绑定模型正处于全局冷却的节点，杜绝反复轰炸限流 API！）
                provider_cooling_nids: set[str] = set()
                for cand_node in snap.get("explorers_ready_to_run") or []:
                    if not isinstance(cand_node, dict):
                        continue
                    cnid = str(cand_node.get("node_id") or "")
                    if not cnid:
                        continue
                    ref = self.router.get_resumable_ref(f"gw-exp-{cnid}")
                    if ref is not None and ref.harness:
                        avail, _ = self.cooldowns.is_available(ref.harness, ref.model)
                        if not avail:
                            provider_cooling_nids.add(cnid)
                dispatchable = select_dispatchable_explorers(
                    snap,
                    running_ids=active_exp_jobs,
                    slot_allocator=self.slot_allocator,
                    cooling_node_ids=set(self.node_cooldowns.cooling_node_ids()) | provider_cooling_nids,
                )
                eff_cap = self.slot_allocator.max_workers
                snap_copy = dict(snap)
                for node in dispatchable:
                    nid = str(node.get("node_id") or "")
                    if not nid or nid in active_exp_jobs:
                        continue
                    with self._state_lock:
                        brief_fut = self._running_jobs.get(f"brief:{nid}")
                        if brief_fut is not None and not brief_fut.done():
                            continue
                    tier = self.slot_allocator.acquire(node)
                    if not tier:
                        continue

                    def _run_explorer_worker(
                        n: dict[str, Any] = node,
                        s_ref: dict[str, Any] = snap_copy,
                        cap_v: int = eff_cap,
                        node_id_v: str = nid,
                    ) -> dict[str, Any]:
                        try:
                            res = self.explorer_runner.run_explorer_node(
                                n, stop_event=self._stop_ev, snap=s_ref, slot_cap=cap_v
                            )
                            if res.get("ok") or res.get("status") in ("cooling_usage_limit", "paused_for_human_validation"):
                                self.node_cooldowns.record_success(node_id_v)
                            else:
                                self.node_cooldowns.record_failure(node_id_v)
                            return res
                        except Exception:
                            self.node_cooldowns.record_failure(node_id_v)
                            raise
                        finally:
                            self.slot_allocator.release(node_id_v)

                    if self._submit_unique(self._explorer_pool, f"exp:{nid}", _run_explorer_worker):
                        active_exp_jobs.add(nid)
                        dispatched += 1
                    else:
                        self.slot_allocator.release(nid)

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
            "has_node_cooling": self.node_cooldowns.has_any_cooling(),
            "has_pending_human_wait": has_pending_human_wait(snap),
            "slots": self.slot_allocator.snapshot(),
        }

    def run_forever(self, *, max_idle_streak: int = 0) -> None:
        """运行常驻主循环（清 #20：将 `hasPendingHumanWait` 与 `has_node_cooling` 纳入防早退判断）。"""
        self.start_services()
        idle_streak = 0
        try:
            while not self._stop_ev.is_set():
                st = self.tick_once()
                if st["stage"] == "CLOSED_VERIFIED":
                    self._log("[daemon] 课题已达到 CLOSED_VERIFIED，优雅结案退出")
                    break
                if max_idle_streak > 0 and not self._paused_ev.is_set():
                    if st["has_pending_human_wait"]:
                        idle_streak = 0
                    else:
                        keep = should_continue_idle_loop(
                            active_workers=st["active_jobs"],
                            pending_jobs=st["dispatched"],
                            pending_effects=st["effects_handled"],
                            has_provider_cooling=st["has_cooling"],
                            has_node_cooling=st["has_node_cooling"],
                            idle_streak=idle_streak,
                            max_idle_streak=max_idle_streak,
                        )
                        if (
                            st["active_jobs"] == 0
                            and st["dispatched"] == 0
                            and st["effects_handled"] == 0
                            and not st["has_cooling"]
                            and not st["has_node_cooling"]
                        ):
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
            "slots": self.slot_allocator.snapshot(),
            "cooldowns": self.cooldowns.snapshot(),
            "anchor_card_md": build_chief_anchor_card(
                self._last_snapshot,
                active_explorers=self.live_explorers.list_node_ids(),
                cooldown_snapshot=self.cooldowns.snapshot(),
                chief_inbox=self.effects.get_chief_inbox(),
                paused=self.is_paused(),
            ),
        }
