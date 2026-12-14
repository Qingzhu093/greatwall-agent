"""OpenCode 辅助模块向后兼容薄门面（实际实现位于 `adapters/opencode/http_client.py`）。"""

from .adapters.opencode.http_client import (
    OpenCodeHttpClient,
    SSE_IDLE_RECONNECT_SEC,
    build_config_permission_map,
    build_permission_rules,
    pick_free_port,
    split_provider_model,
)

__all__ = [
    "OpenCodeHttpClient",
    "SSE_IDLE_RECONNECT_SEC",
    "build_config_permission_map",
    "build_permission_rules",
    "pick_free_port",
    "split_provider_model",
]
