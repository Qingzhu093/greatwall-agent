"""GreatWall v0.5 全院唯一流式静止看门狗（TurnLivenessPolicy / TurnLivenessTracker）。

设计铁律（1:1 回归原版 DSH `transient_retry.js` 极简美学）：
1. 全院仅保留一根统一的流式静止看门狗 `idle_timeout_sec = 420.0`（默认 7 分钟）：
   - 零 240s 轻量短任务分档；
   - 零整轮短墙钟硬杀（长探索依靠 37% / 62% / 85% 认知水位自然收口）；
   - 零 7200s 僵尸天顶硬切。
2. 只要收到任何有效流式事件（思考片段、文本增量、工具启停、心跳进展）或当前存在未闭合的在途工具
   （例如隔离评测、重计算脚本、MCP 长耗时调用），静止计时器自动清零续命，绝不中途误杀正在干活的节点。
3. 唯一受控例外：外部调度器（如双场海报会 R1 针对外聘客座学者的 900s 长尾宽裕推进护栏）可通过
   `soft_deadline_sec` 显式传入，驱动层自身永不自作主张强加整轮短墙钟。
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

DEFAULT_IDLE_TIMEOUT_SEC: float = 420.0
DEFAULT_CANCEL_SETTLE_SEC: float = 10.0
DEFAULT_PROGRESS_LOG_INTERVAL_SEC: float = 60.0
ADVISOR_R1_GRACE_WAIT_SEC: float = 900.0


@dataclass(frozen=True)
class TurnLivenessPolicy:
    """全院统一的回合活跃度与静止看门狗策略。"""

    idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC
    cancel_settle_sec: float = DEFAULT_CANCEL_SETTLE_SEC
    progress_log_interval_sec: float = DEFAULT_PROGRESS_LOG_INTERVAL_SEC
    # 可选外部宽裕护栏（默认 None = 绝不做整轮墙钟硬杀；仅用于外聘客座 R1 900s 宽裕推进等显式场景）
    soft_deadline_sec: float | None = None


DEFAULT_LIVENESS_POLICY = TurnLivenessPolicy()


class TurnLivenessTracker:
    """线程安全的单回合流式活跃度追踪器。

    用法：
    - 收到任何有效文本 / 思考 / 工具 / 用量事件时调用 `mark_activity()`；
    - 工具开始时 `tool_started(call_id)`，工具结束时 `tool_finished(call_id)`；
    - 循环轮询 `check_stalled()`：存在在途工具时静止计时自动挂起续命，永不误杀。
    """

    def __init__(
        self,
        policy: TurnLivenessPolicy | None = None,
        *,
        clock: callable | None = None,
    ) -> None:
        self._policy = policy or DEFAULT_LIVENESS_POLICY
        self._clock = clock or time.monotonic
        now = float(self._clock())
        self._started_at: float = now
        self._last_activity_at: float = now
        self._last_progress_log_at: float = now
        self._in_flight_tools: set[str] = set()
        self._lock = threading.Lock()

    @property
    def policy(self) -> TurnLivenessPolicy:
        return self._policy

    def mark_activity(self) -> None:
        """记录有效流式进展，清零静止计时器。"""
        with self._lock:
            self._last_activity_at = float(self._clock())

    def tool_started(self, call_id: str) -> None:
        """登记一个在途工具调用并续命。"""
        cid = str(call_id or "").strip() or f"anon_{len(self._in_flight_tools)}"
        with self._lock:
            self._in_flight_tools.add(cid)
            self._last_activity_at = float(self._clock())

    def tool_finished(self, call_id: str) -> None:
        """注销已结束的在途工具并重新起算空闲计时。"""
        cid = str(call_id or "").strip()
        with self._lock:
            if cid:
                self._in_flight_tools.discard(cid)
            elif self._in_flight_tools:
                self._in_flight_tools.pop()
            self._last_activity_at = float(self._clock())

    def clear_in_flight_tools(self) -> None:
        """清空在途工具集合（例如收到回合终态或异常中断）。"""
        with self._lock:
            self._in_flight_tools.clear()
            self._last_activity_at = float(self._clock())

    @property
    def has_in_flight_tools(self) -> bool:
        with self._lock:
            return bool(self._in_flight_tools)

    @property
    def in_flight_count(self) -> int:
        with self._lock:
            return len(self._in_flight_tools)

    def elapsed_sec(self) -> float:
        return max(0.0, float(self._clock()) - self._started_at)

    def idle_sec(self) -> float:
        with self._lock:
            if self._in_flight_tools:
                return 0.0
            return max(0.0, float(self._clock()) - self._last_activity_at)

    def check_stalled(self) -> tuple[bool, str]:
        """判断是否触发断流静止超时或显式软护栏超时。

        返回 `(is_stalled, reason_code)`：
        - `(False, "")`：一切正常（或正在执行在途工具）；
        - `(True, "idle_timeout")`：无在途工具且连续无流式活动超过 `idle_timeout_sec`；
        - `(True, "soft_deadline")`：超出调用方显式指定的 `soft_deadline_sec`。
        """
        now = float(self._clock())
        with self._lock:
            soft = self._policy.soft_deadline_sec
            if soft is not None and soft > 0 and (now - self._started_at) >= float(soft):
                return True, "soft_deadline"
            if self._in_flight_tools:
                # 在途工具活跃期间重置活动基准，工具返回后重新享有完整 idle_timeout_sec
                self._last_activity_at = now
                return False, ""
            idle_limit = float(self._policy.idle_timeout_sec or 0.0)
            if idle_limit > 0 and (now - self._last_activity_at) >= idle_limit:
                return True, "idle_timeout"
            return False, ""

    def should_emit_progress_log(self) -> bool:
        """按 `progress_log_interval_sec` 节拍提示上层打印心跳进展日志。"""
        interval = float(self._policy.progress_log_interval_sec or 0.0)
        if interval <= 0:
            return False
        now = float(self._clock())
        with self._lock:
            if (now - self._last_progress_log_at) >= interval:
                self._last_progress_log_at = now
                return True
            return False
