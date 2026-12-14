"""向后兼容薄门面（实际实现位于 `adapters/antigravity/acp_transport.py`）。"""

from .adapters.antigravity.acp_transport import (
    AcpCapabilities,
    AcpSessionDriver,
    AcpSessionRequest,
    AcpTurnOutcome,
    DriverCapabilities,
    SessionRequest,
    TurnOutcome,
)

__all__ = [
    "AcpCapabilities",
    "AcpSessionDriver",
    "AcpSessionRequest",
    "AcpTurnOutcome",
    "DriverCapabilities",
    "SessionRequest",
    "TurnOutcome",
]
