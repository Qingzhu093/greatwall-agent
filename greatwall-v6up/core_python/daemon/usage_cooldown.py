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

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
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


_MONTH_MAP: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_RE_TRY_AT_MONTH_DATE = re.compile(
    r"\b(?:try\s+again|resets?|available|retry)\s+(?:at|on|after)\s+"
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{4}))?"
    r"(?:\s*,?\s*(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?)?(?:\s*(utc|gmt))?\b",
    re.IGNORECASE,
)
_RE_TRY_AT_ISO_LOCAL = re.compile(
    r"\b(?:try\s+again|resets?|available|retry)\s+(?:at|on|after)\s+"
    r"(\d{4})-(\d{2})-(\d{2})[T\s]+([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?:\s*(utc|gmt|z))?\b",
    re.IGNORECASE,
)
_RE_TRY_AT_12H = re.compile(
    r"\b(?:try\s+again|resets?|available|retry)\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)(?:\s*(utc|gmt))?\b",
    re.IGNORECASE,
)
_RE_TRY_AT_24H = re.compile(
    r"\b(?:try\s+again|resets?|available|retry)\s+at\s+([01]?\d|2[0-3]):([0-5]\d)(?:\s*(utc|gmt))?\b(?!\s*(?:am|pm))",
    re.IGNORECASE,
)
_RE_TRY_IN_DUR = re.compile(
    r"\b(?:try\s+again\s+in|resets?\s+in|retry\s+(?:after|in)|retry-after\s*[:=]\s*)\s*"
    r"(?:(\d+)\s*(?:h|hr|hrs|hour|hours)\s*)?"
    r"(?:(\d+)\s*(?:m|min|mins|minute|minutes)\s*)?"
    r"(?:(\d+)\s*(?:s|sec|secs|second|seconds)?)?\b",
    re.IGNORECASE,
)


def parse_reset_hint_epoch_sec(reason: str, *, now_wall: float | None = None) -> float | None:
    """跨四家平台（Codex/Antigravity/OpenCode/Claude）解析上游自然语言限流恢复时刻（含跨日带日期格式）。"""
    text = str(reason or "").strip()
    if not text:
        return None
    now = float(now_wall if now_wall is not None else time.time())
    local_now = datetime.fromtimestamp(now).astimezone()
    max_horizon = 7 * 86400.0

    # 1. 带英文月份/日期的跨日恢复提示（例如 "try again at Dec 15th, 2026 3:12 AM."）
    m_md = _RE_TRY_AT_MONTH_DATE.search(text)
    if m_md:
        try:
            mon = _MONTH_MAP.get(m_md.group(1).lower(), 0)
            day = int(m_md.group(2))
            year = int(m_md.group(3)) if m_md.group(3) else local_now.year
            hh_s, mm_s, ampm_s, tz_s = m_md.group(4), m_md.group(5), m_md.group(6), m_md.group(7)
            h24, mm = 0, 0
            if hh_s is not None:
                hh = int(hh_s)
                mm = int(mm_s or "0")
                if ampm_s:
                    if not (1 <= hh <= 12 and 0 <= mm <= 59):
                        raise ValueError("invalid 12h")
                    h24 = (hh % 12) + (12 if ampm_s.lower() == "pm" else 0)
                else:
                    if not (0 <= hh <= 23 and 0 <= mm <= 59):
                        raise ValueError("invalid 24h")
                    h24 = hh
            tzinfo = timezone.utc if tz_s else local_now.tzinfo
            cand = datetime(year, mon, day, h24, mm, 0, tzinfo=tzinfo)
            if not m_md.group(3) and cand.timestamp() <= now + 10.0:
                cand = datetime(year + 1, mon, day, h24, mm, 0, tzinfo=tzinfo)
            ts = cand.timestamp()
            if now + 10.0 < ts <= now + max_horizon:
                return ts + 30.0
        except Exception:
            pass

    # 2. YYYY-MM-DD HH:MM 形式
    m_iso = _RE_TRY_AT_ISO_LOCAL.search(text)
    if m_iso:
        try:
            tzinfo = timezone.utc if m_iso.group(7) else local_now.tzinfo
            cand = datetime(
                int(m_iso.group(1)),
                int(m_iso.group(2)),
                int(m_iso.group(3)),
                int(m_iso.group(4)),
                int(m_iso.group(5)),
                int(m_iso.group(6) or "0"),
                tzinfo=tzinfo,
            )
            ts = cand.timestamp()
            if now + 10.0 < ts <= now + max_horizon:
                return ts + 30.0
        except Exception:
            pass

    # 3. 当日/次日 12h 制（例如 "try again at 10:12 PM"）
    m_at = _RE_TRY_AT_12H.search(text)
    if m_at:
        try:
            hh = int(m_at.group(1))
            mm = int(m_at.group(2) or "0")
            ampm = m_at.group(3).lower()
            tz_s = m_at.group(4)
            if 1 <= hh <= 12 and 0 <= mm <= 59:
                h24 = (hh % 12) + (12 if ampm == "pm" else 0)
                base_dt = datetime.fromtimestamp(now, tz=timezone.utc) if tz_s else local_now
                cand = base_dt.replace(hour=h24, minute=mm, second=0, microsecond=0)
                # 若提示时刻就在过去 5 分钟内，属于上游分钟级截断/时钟滞后，交给短退避（返回 None）而非误锁 +24h
                if now - 300.0 <= cand.timestamp() <= now + 10.0:
                    return None
                if cand.timestamp() < now - 300.0:
                    cand = cand + timedelta(days=1)
                ts = cand.timestamp()
                if now + 10.0 < ts <= now + 86400.0:
                    return ts + 90.0
        except Exception:
            pass

    # 4. 当日/次日 24h 制
    m_24 = _RE_TRY_AT_24H.search(text)
    if m_24:
        try:
            h24, mm = int(m_24.group(1)), int(m_24.group(2))
            tz_s = m_24.group(3)
            base_dt = datetime.fromtimestamp(now, tz=timezone.utc) if tz_s else local_now
            cand = base_dt.replace(hour=h24, minute=mm, second=0, microsecond=0)
            if now - 300.0 <= cand.timestamp() <= now + 10.0:
                return None
            if cand.timestamp() < now - 300.0:
                cand = cand + timedelta(days=1)
            ts = cand.timestamp()
            if now + 10.0 < ts <= now + 86400.0:
                return ts + 90.0
        except Exception:
            pass

    # 5. 相对时长（例如 "try again in 2 hours 30 minutes"）
    m_in = _RE_TRY_IN_DUR.search(text)
    if m_in:
        hrs = int(m_in.group(1) or 0)
        mins = int(m_in.group(2) or 0)
        secs = int(m_in.group(3) or 0)
        delta = hrs * 3600 + mins * 60 + secs
        if 10 <= delta <= max_horizon:
            return now + delta + 15.0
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
    """线程安全的全局模型/Provider 限流冷却与验证暂停调度器（支持可选跨重启轻持久化）。"""

    def __init__(
        self,
        *,
        base_backoff_sec: float = 30.0,
        max_backoff_sec: float = 600.0,
        state_file: str | Path | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._entries: dict[str, CooldownEntry] = {}
        self._base_backoff = max(5.0, float(base_backoff_sec))
        self._max_backoff = max(self._base_backoff, float(max_backoff_sec))
        self._dispatched_resume_keys: set[str] = set()
        self._state_file = Path(state_file) if state_file else None
        if self._state_file is not None:
            self._load_state_unlocked()

    def _load_state_unlocked(self) -> None:
        if self._state_file is None or not self._state_file.is_file():
            return
        now = time.time()
        try:
            raw = json.loads(self._state_file.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return
            for item in raw:
                if not isinstance(item, dict) or not item.get("key"):
                    continue
                until_w = float(item.get("until_wall") or 0.0)
                paused = bool(item.get("paused_for_human"))
                if not paused and until_w <= now:
                    continue
                e = CooldownEntry(
                    key=str(item["key"]),
                    until_wall=until_w,
                    consecutive_hits=int(item.get("consecutive_hits") or 0),
                    paused_for_human=paused,
                    reason=str(item.get("reason") or "")[:300],
                    last_code=str(item.get("last_code") or ""),
                    updated_at=float(item.get("updated_at") or now),
                )
                self._entries[e.key] = e
        except Exception:
            return

    def _save_state_unlocked(self) -> None:
        if self._state_file is None:
            return
        now = time.time()
        payload = [
            {
                "key": e.key,
                "until_wall": e.until_wall,
                "consecutive_hits": e.consecutive_hits,
                "paused_for_human": e.paused_for_human,
                "reason": e.reason,
                "last_code": e.last_code,
                "updated_at": e.updated_at,
            }
            for e in self._entries.values()
            if e.paused_for_human or e.until_wall > now
        ]
        try:
            self._state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._state_file.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self._state_file)
        except OSError:
            pass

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
            norm_reason = str(reason or "Provider usage limit reached")[:240]
            # 同一秒内对同一限流回报不重复累加 consecutive_hits（防驱动代理层与上层双记）
            if not (entry.reason == norm_reason and (now - entry.updated_at) < 2.0):
                entry.consecutive_hits += 1
            entry.last_code = str(code or "QUOTA_EXHAUSTED")
            entry.reason = norm_reason
            entry.updated_at = now
            parsed_reset = parse_iso_epoch_sec(reset_at_iso)
            if parsed_reset is None:
                parsed_reset = parse_reset_hint_epoch_sec(reason, now_wall=fail_ts)
            # 防死循环铁律：仅当 reset_at 严格晚于失败时刻且未过分遥远时才采用；否则走指数退避
            if parsed_reset is not None and parsed_reset > fail_ts + 2.0:
                entry.until_wall = max(entry.until_wall, parsed_reset + 2.0)
            else:
                backoff = min(self._max_backoff, self._base_backoff * (2 ** min(entry.consecutive_hits - 1, 5)))
                entry.until_wall = max(entry.until_wall, now + backoff)
            self._entries[key] = entry
            self._save_state_unlocked()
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
            self._save_state_unlocked()
            return entry

    def clear_human_pause(self, harness: str) -> None:
        key = self.make_key(harness)
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                entry.paused_for_human = False
                entry.consecutive_hits = 0
                entry.until_wall = 0.0
                self._save_state_unlocked()

    def record_success(self, *, harness: str, model: str = "") -> None:
        with self._lock:
            changed = False
            for k in (self.make_key(harness, model), self.make_key(harness)):
                e = self._entries.get(k)
                if e is not None and not e.paused_for_human and (e.consecutive_hits or e.until_wall > 0):
                    e.consecutive_hits = 0
                    e.until_wall = 0.0
                    changed = True
            if changed:
                self._save_state_unlocked()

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
