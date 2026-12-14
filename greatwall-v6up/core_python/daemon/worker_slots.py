"""GreatWall v0.5 三类动态探索槽位、治理单项指数退避熔断与节点冷却器（`daemon/worker_slots.py`）。

1:1 忠实移植原版 `dsh_plugin/lib/runtime/worker_slots.js` 与 `orchestrator/circuit_breaker.js`：
1. 三桶独立算力配额：
   - `normal`（主线探索槽，上限 `max_workers`，实时同步 `snap.slot_cap`）；
   - `revise_short`（独立退修短槽，按单树上限 `max_revise_per_family` 运行，绝不挤占主线槽）；
   - `human_reserve`（总预备队保留槽，上限 `human_reserve_slots`，专供人类种树/点拨优先启程）；
2. 单项治理熔断器（`GovernanceItemCircuitBreaker`）：
   - 支持 10 分钟起指数退避半开恢复（上限 60 分钟，同指纹最多熔断 4 次封顶）、指纹变更立即重置、瞬态断网豁免；
3. 研讨会真实状态指纹（`build_wave_conference_fingerprint`）：
   - 完整解析 `board_state_json`（`session_no / r2_current_batch_idx / current_round_no / posts / followups / session1_minutes_survey_id`），彻底消灭误杀正常会议的假指纹缺陷（清 #18）；
4. 节点级错误指数退避冷却（`ExplorerNodeCooldowns`）：3s → 6s → 12s → 24s → 48s → 60s 封顶。
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from typing import Any


def is_revise_short_node(node: dict[str, Any] | None) -> bool:
    if not isinstance(node, dict):
        return False
    return bool(
        int(node.get("is_revise_leaf") or 0) == 1
        or str(node.get("slot_tier") or "").strip() == "revise_short"
        or str(node.get("node_status") or "").strip().upper() == "ACTIVE_REVISING"
        or str(node.get("claimed_lead_kind") or "").strip().upper() == "REVISE_MANUSCRIPT"
    )


def is_human_priority_node(node: dict[str, Any] | None) -> bool:
    if not isinstance(node, dict):
        return False
    if int(node.get("is_human_reserve") or 0) == 1:
        return True
    if "operator_named" in node:
        return node.get("operator_named") is True
    return bool(
        str(node.get("branch_kind") or "").strip().upper() == "HUMAN_SEEDED"
        or int(node.get("human_modified") or 0) == 1
        or bool(node.get("resumed_after_human"))
    )


class WorkerSlotAllocator:
    """线程安全的探索者三桶算力槽位分配器（`normal` / `revise_short` / `human_reserve`）。"""

    def __init__(
        self,
        max_workers: int = 6,
        human_reserve_slots: int = 1,
        max_revise_per_family: int = 1,
    ) -> None:
        self._lock = threading.RLock()
        self.max_workers = max(1, int(max_workers or 6))
        self.human_reserve_slots = max(0, int(human_reserve_slots if human_reserve_slots is not None else 1))
        self.max_revise_per_family = max(0, int(max_revise_per_family if max_revise_per_family is not None else 1))
        self._active: dict[str, dict[str, Any]] = {}

    def set_limits(
        self,
        *,
        max_workers: int | None = None,
        human_reserve_slots: int | None = None,
        max_revise_per_family: int | None = None,
    ) -> None:
        with self._lock:
            if max_workers is not None and int(max_workers) >= 1:
                self.max_workers = max(1, int(max_workers))
            if human_reserve_slots is not None and int(human_reserve_slots) >= 0:
                self.human_reserve_slots = max(0, int(human_reserve_slots))
            if max_revise_per_family is not None and int(max_revise_per_family) >= 0:
                self.max_revise_per_family = max(0, int(max_revise_per_family))

    def has(self, node_id: str) -> bool:
        with self._lock:
            return str(node_id) in self._active

    def _count_tier(self, tier: str) -> int:
        return sum(1 for v in self._active.values() if v["priority"] == tier)

    def _revise_count_in_family(self, family_id: str) -> int:
        fid = str(family_id or "")
        if not fid:
            return 0
        return sum(1 for v in self._active.values() if v["priority"] == "revise_short" and v["family_id"] == fid)

    def available_tier(self, node: dict[str, Any]) -> str | None:
        with self._lock:
            if is_revise_short_node(node):
                if self.max_revise_per_family <= 0:
                    return None
                fid = str(node.get("family_id") or "")
                if fid and self._revise_count_in_family(fid) >= self.max_revise_per_family:
                    return None
                return "revise_short"
            if (
                str(node.get("slot_tier") or "") != "normal"
                and is_human_priority_node(node)
                and self._count_tier("human_reserve") < self.human_reserve_slots
            ):
                return "human_reserve"
            if str(node.get("slot_tier") or "") != "human_reserve" and self._count_tier("normal") < self.max_workers:
                return "normal"
            return None

    def can_acquire(self, node: dict[str, Any]) -> bool:
        nid = str((node or {}).get("node_id") or "")
        if not nid:
            return False
        with self._lock:
            return (nid not in self._active) and (self.available_tier(node) is not None)

    def acquire(self, node: dict[str, Any]) -> str | None:
        nid = str((node or {}).get("node_id") or "")
        if not nid:
            return None
        with self._lock:
            cur = self._active.get(nid)
            if cur is not None:
                return str(cur["priority"])
            tier = self.available_tier(node)
            if tier is not None:
                self._active[nid] = {
                    "priority": tier,
                    "family_id": str(node.get("family_id") or ""),
                    "acquired_at": time.monotonic(),
                }
            return tier

    def release(self, node_id: str) -> None:
        with self._lock:
            self._active.pop(str(node_id), None)

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            n_act = self._count_tier("normal")
            h_act = self._count_tier("human_reserve")
            r_act = self._count_tier("revise_short")
            return {
                "max_workers": self.max_workers,
                "human_reserve_slots": self.human_reserve_slots,
                "max_revise_per_family": self.max_revise_per_family,
                "active_total": len(self._active),
                "normal_active": n_act,
                "human_reserve_active": h_act,
                "revise_short_active": r_act,
                "free_normal_slots": max(0, self.max_workers - n_act),
                "free_human_reserve_slots": max(0, self.human_reserve_slots - h_act),
            }


def select_dispatchable_explorers(
    snap: dict[str, Any],
    *,
    running_ids: set[str],
    slot_allocator: WorkerSlotAllocator,
    cooling_node_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """1:1 还原 `circuit_breaker.js:selectDispatchableExplorers`：人类优先 → 退修短槽 → 主线探索。"""
    if not isinstance(snap, dict):
        return []
    if snap.get("human_stop_active") or (snap.get("closure_gate") or {}).get("closure_allowed"):
        return []

    locked_branches = {str(b) for b in (snap.get("triage_locked_branches") or []) if b}
    raw_subs = snap.get("subproblem_runtime_state")
    if not isinstance(raw_subs, list):
        raw_subs = list((snap.get("subproblem_states") or {}).values()) if isinstance(snap.get("subproblem_states"), dict) else []
    sub_states = {
        str(s["question_id"]): str(s.get("dispatch_state") or "")
        for s in raw_subs
        if isinstance(s, dict) and s.get("question_id")
    }
    cooling = cooling_node_ids or set()
    blocked_ctrl = {"PAUSE_DRAINING", "HUMAN_ACTIVE", "HIBERNATED", "DRAIN_AFTER_TURN", "DRAIN_AFTER_HANDOFF"}

    raw_ready: list[dict[str, Any]] = []
    for node in snap.get("explorers_ready_to_run") or []:
        if not isinstance(node, dict) or not node.get("node_id"):
            continue
        nid = str(node["node_id"])
        if nid in running_ids or nid in cooling:
            continue
        bid = str(node.get("branch_id") or "")
        if bid and bid in locked_branches:
            continue
        cs = str(node.get("control_state") or "AUTO_RUNNING").strip().upper()
        if cs in blocked_ctrl:
            continue
        q_state = sub_states.get(str(node.get("question_id") or ""))
        if q_state and q_state != "DISPATCHING":
            continue
        raw_ready.append(node)

    raw_ready.sort(
        key=lambda n: (
            0 if is_human_priority_node(n) else 1,
            0 if is_revise_short_node(n) else 1,
        )
    )
    return [n for n in raw_ready if slot_allocator.can_acquire(n)]


@dataclass
class _BreakerRec:
    last_fingerprint: str = ""
    stalled_count: int = 0
    broken: bool = False
    broken_at_mono: float = 0.0
    trip_count: int = 0


class GovernanceItemCircuitBreaker:
    """1:1 移植原版单项熔断器：10 分钟指数退避半开试探（上限 60 分钟，同指纹 4 次封顶）+ 瞬态断网豁免。"""

    def __init__(
        self,
        max_stalled_runs: int = 2,
        cooldown_sec: float = 600.0,
        *,
        max_trips_per_fingerprint: int = 4,
        max_cooldown_sec: float = 3600.0,
    ) -> None:
        self.max_stalled_runs = max(1, int(max_stalled_runs or 2))
        self.cooldown_sec = max(0.0, float(cooldown_sec))
        self.max_trips_per_fingerprint = max(1, int(max_trips_per_fingerprint or 4))
        self.max_cooldown_sec = max(self.cooldown_sec, float(max_cooldown_sec or 3600.0))
        self._lock = threading.RLock()
        self._items: dict[str, _BreakerRec] = {}

    def _effective_cooldown(self, trip_count: int) -> float:
        if self.cooldown_sec <= 0:
            return 0.0
        exp = max(0, int(trip_count or 1) - 1)
        return min(self.max_cooldown_sec, self.cooldown_sec * (2**exp))

    def is_broken(self, key: str, current_fingerprint: str) -> bool:
        with self._lock:
            rec = self._items.get(key)
            if rec is None:
                return False
            if rec.last_fingerprint and current_fingerprint and rec.last_fingerprint != current_fingerprint:
                self._items.pop(key, None)
                return False
            if not rec.broken:
                return False
            if rec.trip_count >= self.max_trips_per_fingerprint:
                return True
            eff_cd = self._effective_cooldown(rec.trip_count)
            if eff_cd > 0 and rec.broken_at_mono > 0 and (time.monotonic() - rec.broken_at_mono) >= eff_cd:
                # 保留同指纹 trip_count，允许半开试探一次
                rec.broken = False
                rec.stalled_count = 0
                rec.broken_at_mono = 0.0
                return False
            return True

    def is_permanently_tripped(self, key: str, current_fingerprint: str) -> bool:
        with self._lock:
            rec = self._items.get(key)
            if rec is None or not rec.broken:
                return False
            if rec.last_fingerprint and current_fingerprint and rec.last_fingerprint != current_fingerprint:
                return False
            return rec.trip_count >= self.max_trips_per_fingerprint

    def record(
        self,
        key: str,
        fingerprint: str,
        *,
        progressed: bool,
        skip_on_transient_network: bool = False,
    ) -> dict[str, Any]:
        """记录一次治理任务执行结果，返回 `newly_broken` 与 `permanently_tripped`。"""
        if skip_on_transient_network:
            return {"newly_broken": False, "permanently_tripped": False, "stalled_count": 0}
        with self._lock:
            if progressed:
                self._items.pop(key, None)
                return {"newly_broken": False, "permanently_tripped": False, "stalled_count": 0}
            prev = self._items.get(key)
            same_fp = bool(prev and prev.last_fingerprint == fingerprint)
            next_cnt = (prev.stalled_count if same_fp else 0) + 1
            was_broken = bool(same_fp and prev.broken)
            now_broken = next_cnt >= self.max_stalled_runs
            prev_trips = prev.trip_count if same_fp else 0
            next_trips = (prev_trips + 1) if (now_broken and not was_broken) else prev_trips
            rec = _BreakerRec(
                last_fingerprint=fingerprint,
                stalled_count=next_cnt,
                broken=now_broken,
                broken_at_mono=(prev.broken_at_mono if (now_broken and was_broken) else (time.monotonic() if now_broken else 0.0)),
                trip_count=next_trips,
            )
            self._items[key] = rec
            return {
                "newly_broken": bool(now_broken and not was_broken),
                "permanently_tripped": bool(now_broken and next_trips >= self.max_trips_per_fingerprint),
                "stalled_count": next_cnt,
                "trip_count": next_trips,
            }

    def reset_all(self) -> None:
        with self._lock:
            self._items.clear()


class ExplorerNodeCooldowns:
    """节点级异常指数退避冷却器（3s → 6s → 12s → 24s → 48s → 60s 封顶）。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._streaks: dict[str, int] = {}
        self._until: dict[str, float] = {}

    def record_failure(self, node_id: str) -> float:
        nid = str(node_id or "")
        if not nid:
            return 0.0
        with self._lock:
            streak = self._streaks.get(nid, 0) + 1
            self._streaks[nid] = streak
            delay = min(60.0, 3.0 * (2 ** min(streak - 1, 5)))
            self._until[nid] = time.monotonic() + delay
            return delay

    def record_success(self, node_id: str) -> None:
        nid = str(node_id or "")
        with self._lock:
            self._streaks.pop(nid, None)
            self._until.pop(nid, None)

    def cooling_node_ids(self) -> set[str]:
        now = time.monotonic()
        with self._lock:
            expired = [nid for nid, until in self._until.items() if until <= now]
            for nid in expired:
                self._until.pop(nid, None)
            return set(self._until.keys())

    def has_any_cooling(self) -> bool:
        return bool(self.cooling_node_ids())

    def reset_all(self) -> None:
        with self._lock:
            self._streaks.clear()
            self._until.clear()


def build_wave_conference_fingerprint(conf: dict[str, Any]) -> str:
    """1:1 还原 `circuit_breaker.js:buildWaveConferenceFingerprints`（清 #18：精确读 `board_state_json`）。"""
    cid = str(conf.get("conference_id") or "")
    status = str(conf.get("status") or "")
    bs_raw = conf.get("board_state") or conf.get("board_state_json")
    bs: dict[str, Any] = {}
    if isinstance(bs_raw, dict):
        bs = bs_raw
    elif isinstance(bs_raw, str) and bs_raw.strip():
        try:
            parsed = json.loads(bs_raw)
            if isinstance(parsed, dict):
                bs = parsed
        except Exception:
            bs = {}
    posts_len = len(bs.get("posts") or []) if isinstance(bs.get("posts"), list) else len(conf.get("posts") or [])
    followups = int(bs.get("followup_rounds_used") or 0)
    p_followups = int(bs.get("portfolio_followup_rounds_used") or 0)
    cur_round = int(bs.get("current_round_no") or 0)
    session_no = int(bs.get("session_no") or 0)
    r2_batch_idx = int(bs.get("r2_current_batch_idx") or 0)
    s1_min_id = str(bs.get("session1_minutes_survey_id") or "")
    return f"wave:{cid}:{status}:s={session_no}:b={r2_batch_idx}:r={cur_round}:p={posts_len}:f={followups}:pf={p_followups}:m={s1_min_id}"
