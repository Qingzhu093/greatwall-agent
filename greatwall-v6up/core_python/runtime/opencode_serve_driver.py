"""向后兼容薄门面（实际实现位于 `adapters/opencode/driver.py`）。"""

from .adapters.opencode.driver import OpenCodeServeDriver, _load_user_custom_providers
from .adapters.opencode.sanitizer import build_config_permission_map as _build_config_permission_map

__all__ = ["OpenCodeServeDriver", "_build_config_permission_map", "_load_user_custom_providers"]
