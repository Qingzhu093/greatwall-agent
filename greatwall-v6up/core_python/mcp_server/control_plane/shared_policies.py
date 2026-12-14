"""GreatWall v0.5 共享纯策略模块（`control_plane/shared_policies.py`）。

下沉 5 项前后端/多宿主共享纯策略（零副作用、100% 确定性）：
1. 三类并发槽位配额（exploration / support / human_reserve）；
2. 匀称认知节律水位阈值（0.37 反思 / 0.62 夜科学 / 0.85 传灯，允许课题配置覆写）；
3. 确定性种子模型抽签（彻底根治 M-14 ④ DSH 有 seed 混用 Math.random() 的暗坑）；
4. 海浪大会推进与重试节律（R1 >= 80% 宽裕推进 / R2 微批次 / 1.5s 瞬态快重试）；
5. 冷却与停机续跑安全判定（彻底根治 M-14 ① idleStreak 误早退）。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SlotQuotas:
    exploration: int = 4
    support: int = 4
    human_reserve: int = 2

    @property
    def total(self) -> int:
        return self.exploration + self.support + self.human_reserve


@dataclass(frozen=True)
class WatermarkThresholds:
    reflect_ratio: float = 0.37
    holiday_ratio: float = 0.62
    handoff_ratio: float = 0.85
    window_cap_tokens: int = 360_000
    min_measured_tokens: int = 1024

    @classmethod
    def from_runtime_config(cls) -> "WatermarkThresholds":
        """从单一配置真源 `core_python/config.json` 读取节律比例与窗口封顶，杜绝 Daemon 与内核门禁口径分裂。"""
        from ..mcp_core_helpers import load_runtime_config

        cfg = load_runtime_config()
        return cls(
            reflect_ratio=float(cfg.get("context_reflect_hint_pct", 0.37)),
            holiday_ratio=float(cfg.get("context_holiday_pct", 0.62)),
            handoff_ratio=float(cfg.get("context_handoff_pct", 0.85)),
            window_cap_tokens=int(cfg.get("context_window_cap_tokens", 360_000)),
        )

    def effective_window(self, raw_window_tokens: int) -> int:
        """严格对齐 config.json 公式：effective_window = min(window_cap_tokens, model_physical_window)。"""
        raw = int(raw_window_tokens or 0)
        cap = int(self.window_cap_tokens or 0)
        if raw > 0 and cap > 0:
            return min(raw, cap)
        return raw if raw > 0 else (cap if cap > 0 else 360_000)

    def effective_ratio(self, used_tokens: int, raw_window_tokens: int, fallback_ratio: float = 0.0) -> float:
        used = int(used_tokens or 0)
        if used <= 0:
            return float(fallback_ratio or 0.0)
        eff = self.effective_window(raw_window_tokens)
        return (float(used) / float(eff)) if eff > 0 else float(fallback_ratio or 0.0)

    def next_trigger(
        self,
        *,
        ratio: float,
        used_tokens: int,
        reflected_37: bool,
        holiday_62_done: bool,
        handoff_85_done: bool,
        window_tokens: int = 0,
    ) -> str | None:
        """基于封顶后精确上下文占用比判定下一个认知节律门槛（85% 最高优，62% 须在 37% 解锁后）。"""
        if used_tokens < self.min_measured_tokens:
            return None
        eff_ratio = self.effective_ratio(used_tokens, window_tokens, fallback_ratio=ratio) if window_tokens > 0 else float(ratio or 0.0)
        if eff_ratio <= 0.0:
            return None
        if not handoff_85_done and eff_ratio >= self.handoff_ratio:
            return "handoff_85"
        if reflected_37 and not holiday_62_done and eff_ratio >= self.holiday_ratio:
            return "holiday_62"
        if not reflected_37 and eff_ratio >= self.reflect_ratio:
            return "reflect_37"
        return None


@dataclass(frozen=True)
class ConferencePolicy:
    r1_min_ratio: float = 0.80
    r1_hard_wait_sec: float = 900.0
    r2_microbatch_size: int = 3
    transient_fast_retry_delay_sec: float = 1.5
    max_seat_retries: int = 2


@dataclass(frozen=True)
class ModelCandidate:
    harness: str  # antigravity | opencode | codex | claude
    model: str = ""
    weight: float = 1.0
    label: str = ""
    reasoning_effort: str = ""
    physical_window: int = 0
    tags: tuple[str, ...] = ()
    effective_context_window: int = 0
    safe_handoff_pct: float = 0.0
    routing_strategy: str = ""
    routing_reason: str = ""


DEFAULT_SLOT_QUOTAS = SlotQuotas()
DEFAULT_WATERMARKS = WatermarkThresholds()
DEFAULT_CONFERENCE_POLICY = ConferencePolicy()


def _stable_unit_float(seed_text: str) -> float:
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    val = int.from_bytes(digest[:8], "big")
    return float(val) / float(1 << 64)


def pick_deterministic_model(
    candidates: list[ModelCandidate],
    *,
    seed_key: str,
    avoid_models: set[tuple[str, str]] | None = None,
) -> ModelCandidate | None:
    """M-14 ④ 根治：基于 SHA-256 的 100% 确定性加权抽签，支持跨角色/盲审异构避让。"""
    pool = [c for c in candidates if c.weight > 0]
    if not pool:
        return None
    avoid = avoid_models or set()
    preferred = [c for c in pool if (c.harness.lower(), c.model.lower()) not in avoid]
    eff_pool = preferred if preferred else pool
    total_w = sum(c.weight for c in eff_pool)
    if total_w <= 0:
        return eff_pool[0]
    u = _stable_unit_float(seed_key) * total_w
    acc = 0.0
    for c in eff_pool:
        acc += c.weight
        if u <= acc:
            return c
    return eff_pool[-1]


def parse_model_candidates(raw_list: Any) -> list[ModelCandidate]:
    """解析课题配置或路由列表中的模型候选条目（兼容 dict 或 'harness:model' 字符串）。"""
    out: list[ModelCandidate] = []
    if not isinstance(raw_list, (list, tuple)):
        return out
    for item in raw_list:
        if isinstance(item, ModelCandidate):
            out.append(item)
        elif isinstance(item, dict):
            h = str(item.get("harness") or "").strip().lower()
            if not h:
                continue
            out.append(
                ModelCandidate(
                    harness=h,
                    model=str(item.get("model") or "").strip(),
                    weight=float(item["weight"] if item.get("weight") not in (None, "") else 1.0),
                    reasoning_effort=str(item.get("reasoning_effort") or "").strip() if h == "codex" else "",
                    label=str(item.get("label") or ""),
                )
            )
        elif isinstance(item, str) and item.strip():
            s = item.strip()
            if ":" in s:
                h, m = s.split(":", 1)
                h, m = h.strip().lower(), m.strip()
                if h == "codex" and "#" in m:
                    model, effort = m.rsplit("#", 1)
                    out.append(ModelCandidate(harness=h, model=model, reasoning_effort=effort))
                else:
                    out.append(ModelCandidate(harness=h, model=m))
            else:
                out.append(ModelCandidate(harness=s.lower(), model=""))
    return out


def should_continue_idle_loop(
    *,
    active_workers: int,
    pending_jobs: int,
    pending_effects: int,
    has_provider_cooling: bool,
    has_node_cooling: bool,
    idle_streak: int,
    max_idle_streak: int = 3,
) -> bool:
    """M-14 ① 根治：探索者冷却或 Provider 配额冷却期间永不计入 idleStreak 误早退。"""
    if active_workers > 0 or pending_jobs > 0 or pending_effects > 0:
        return True
    if has_provider_cooling or has_node_cooling:
        return True
    return idle_streak < max(1, int(max_idle_streak))
