"""GreatWall v0.5 三家归一化 429/Quota 全局冷却与幂等到点恢复器（M-26 / M-17 / M-23）。

吸收 `t3code/UsageLimitRecoveryWorker.ts`、`t3code/AntigravityTurnOutcome.ts`、`t3code/codexUsageLimits.ts`
与 `paseo/opencode-agent.ts` 的核心生产经验：
1. 绝不把 429 / QUOTA_EXHAUSTED 判成探索节点崩溃封存，而是把 `(harness, model)` 精准置入冷却槽，
   优先调度异构模型池中未冷却的其他模型，或休眠等到 `reset_at` 自动恢复；
2. 防死循环铁律（`UsageLimitRecoveryWorker.ts:34-40`）：若上游返回了早于失败时刻的过期 `reset_at`，
   绝不立即复发风暴，强制退回温和指数退避（30s -> 60s -> 120s -> 300s）；
3. 遇 `VALIDATION_REQUIRED`（403 人机验证）立即冻结该 Provider 并通知人类，严禁自动重试或绕过。
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def parse_iso_epoch_sec(ts: str) -> float | None:
    s = str(ts or "").strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


@dataclass
class CooldownEntry:
    key: str  # "<harness>" 或 "<harness>:<model>"
    until_wall: float = 0.0
    consecutive_hits: int = 0
    paused_for_human: bool = False
    reason: str = ""
    last_code: str = ""
    updated_at: float = field(default_factory=time.time)


class ProviderCooldownManager:
    """线程安全的全局模型/Provider 限流冷却与验证暂停调度器。"""

    def __init__(self, *, base_backoff_sec: float = 30.0, max_backoff_sec: float = 600.0) -> None:
        self._lock = threading.RLock()
        self._entries: dict[str, CooldownEntry] = {}
        self._base_backoff = max(5.0, float(base_backoff_sec))
        self._max_backoff = max(self._base_backoff, float(max_backoff_sec))
        self._dispatched_resume_keys: set[str] = set()

    @staticmethod
    def make_key(harness: str, model: str = "") -> str:
        h = str(harness or "").strip().lower()
        m = str(model or "").strip().lower()
        return f"{h}:{m}" if m else h

    def record_usage_limit(
        self,
        *,
        harness: str,
        model: str = "",
        reset_at_iso: str = "",
        failed_at_wall: float | None = None,
        code: str = "QUOTA_EXHAUSTED",
        reason: str = "",
    ) -> CooldownEntry:
        """登记一次配额耗尽/429，严格防守过期 reset_at 重试死循环。"""
        now = time.time()
        fail_ts = float(failed_at_wall if failed_at_wall is not None else now)
        key = self.make_key(harness, model)
        with self._lock:
            entry = self._entries.get(key) or CooldownEntry(key=key)
            entry.consecutive_hits += 1
            entry.last_code = str(code or "QUOTA_EXHAUSTED")
            entry.reason = str(reason or "Provider usage limit reached")[:240]
            entry.updated_at = now
            parsed_reset = parse_iso_epoch_sec(reset_at_iso)
            # 防死循环铁律：仅当 reset_at 严格晚于失败时刻且未过分遥远时才采用；否则走指数退避
            if parsed_reset is not None and parsed_reset > fail_ts + 2.0:
                entry.until_wall = max(entry.until_wall, parsed_reset + 2.0)
            else:
                backoff = min(self._max_backoff, self._base_backoff * (2 ** min(entry.consecutive_hits - 1, 5)))
                entry.until_wall = max(entry.until_wall, now + backoff)
            self._entries[key] = entry
            return entry

    def pause_for_human_validation(self, *, harness: str, reason: str, code: str = "VALIDATION_REQUIRED") -> CooldownEntry:
        """遇 403 VALIDATION_REQUIRED 立刻挂起该 Provider 等待人类完成官方验证，严禁自动重试。"""
        key = self.make_key(harness)
        with self._lock:
            entry = self._entries.get(key) or CooldownEntry(key=key)
            entry.paused_for_human = True
            entry.last_code = str(code or "VALIDATION_REQUIRED")
            entry.reason = str(reason or "需要人类在官方界面完成账号验证")[:300]
            entry.updated_at = time.time()
            self._entries[key] = entry
            return entry

    def clear_human_pause(self, harness: str) -> None:
        key = self.make_key(harness)
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                entry.paused_for_human = False
                entry.consecutive_hits = 0
                entry.until_wall = 0.0

    def record_success(self, *, harness: str, model: str = "") -> None:
        with self._lock:
            for k in (self.make_key(harness, model), self.make_key(harness)):
                e = self._entries.get(k)
                if e is not None and not e.paused_for_human:
                    e.consecutive_hits = 0
                    e.until_wall = 0.0

    def is_available(self, harness: str, model: str = "", *, now_wall: float | None = None) -> tuple[bool, str]:
        now = float(now_wall if now_wall is not None else time.time())
        with self._lock:
            for k in (self.make_key(harness), self.make_key(harness, model)):
                e = self._entries.get(k)
                if e is None:
                    continue
                if e.paused_for_human:
                    return False, f"paused_for_human:{e.reason}"
                if e.until_wall > now:
                    rem = int(e.until_wall - now)
                    return False, f"cooling:{e.last_code}:{rem}s"
            return True, ""

    def has_any_cooling(self, *, now_wall: float | None = None) -> bool:
        """供主调度循环判断 `hasCooling`，彻底修复 DSH `idleStreak` 误早退（M-14）。"""
        now = float(now_wall if now_wall is not None else time.time())
        with self._lock:
            return any(
                (not e.paused_for_human and e.until_wall > now)
                for e in self._entries.values()
            )

    def next_wake_delay_sec(self, *, now_wall: float | None = None) -> float | None:
        now = float(now_wall if now_wall is not None else time.time())
        with self._lock:
            future = [e.until_wall - now for e in self._entries.values() if (not e.paused_for_human and e.until_wall > now)]
            return min(future) if future else None

    def claim_idempotent_resume(self, *, node_id: str, run_id: str, reset_at_iso: str) -> bool:
        """幂等到点恢复令牌（对齐 t3code/UsageLimitRecoveryWorker.ts:64-68），防止同一冷却窗口连发两次续跑。"""
        token = f"limit-resume:{node_id}:{run_id}:{reset_at_iso}"
        with self._lock:
            if token in self._dispatched_resume_keys:
                return False
            self._dispatched_resume_keys.add(token)
            if len(self._dispatched_resume_keys) > 2000:
                self._dispatched_resume_keys.clear()
            return True

    def snapshot(self) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock:
            return [
                {
                    "key": e.key,
                    "paused_for_human": e.paused_for_human,
                    "remaining_sec": max(0, int(e.until_wall - now)),
                    "consecutive_hits": e.consecutive_hits,
                    "last_code": e.last_code,
                    "reason": e.reason,
                }
                for e in self._entries.values()
            ]
