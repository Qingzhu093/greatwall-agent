"""向后兼容薄门面（实际实现位于 `adapters/antigravity/driver.py`）。"""

from .adapters.antigravity.driver import AntigravityDriver, _inspect_agy_db_error_after, _parse_reset_at_iso

__all__ = ["AntigravityDriver", "_inspect_agy_db_error_after", "_parse_reset_at_iso"]
