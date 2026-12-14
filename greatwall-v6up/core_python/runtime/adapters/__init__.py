"""GreatWall v0.5 防腐隔离适配器包（按厂商物理分家，零跨厂串味）。

目录结构：
- `adapters/antigravity/`：官方 `agy acp` + `PreToolUse/PreInvocation/Stop` Hook + 同 `cwd` 深拷贝模拟 Fork；
- `adapters/opencode/`：官方 `opencode serve` HTTP+SSE + 单 provider 内存透传 + `PermissionRule` 联动；
- `adapters/codex/`：全院单常驻 `codex app-server` + `reasoning` 思考流 + `NONE/READONLY` 真封锁 + 等终态取消；
- `adapters/claude/`：官方 Claude CLI `stream-json` + 强制 `ANTHROPIC_API_KEY` 防封校验。
"""

from .antigravity import AntigravityDriver
from .claude import ClaudeApiKeyRequiredError, ClaudeSdkDriver
from .codex import CodexAppServerDriver
from .opencode import OpenCodeServeDriver

__all__ = [
    "AntigravityDriver",
    "ClaudeApiKeyRequiredError",
    "ClaudeSdkDriver",
    "CodexAppServerDriver",
    "OpenCodeServeDriver",
]
