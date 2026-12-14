"""GreatWall v0.5 Antigravity G3 官方 Hook CLI 入口（转发至 `adapters/antigravity/hook_entry.py`）。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

# 支持独立子进程 `python ".../gw_agy_hook.py" --phase-file ... pretool` 零包路径直接运行
_HOOK_IMPL_PATH = Path(__file__).resolve().parent / "adapters" / "antigravity" / "hook_entry.py"
_SPEC = importlib.util.spec_from_file_location("_gw_agy_hook_entry", _HOOK_IMPL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

handle_pretool = _MOD.handle_pretool
handle_preinvoke = _MOD.handle_preinvoke
handle_stop = _MOD.handle_stop
main = _MOD.main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
