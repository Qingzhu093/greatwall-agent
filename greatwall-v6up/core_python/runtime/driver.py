"""GreatWall v0.5 极薄能力驱动接口 `SessionRuntimeDriver`（面向多 Harness 无厂商分支编排）。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class DriverCapabilities:
    harness: str
    supports_fork: bool = False
    supports_acp_v2: bool = False
    watermark_source: str = "proxy_bytes"  # exact_usage | proxy_bytes
    supports_compaction: bool = False
    supports_steer: bool = False
    supports_http_mcp: bool = True


@dataclass
class SessionRequest:
    session_id: str
    role: str
    cwd: str
    workspace_root: str
    system_prompt_md: str = ""
    mcp_servers: list[dict[str, Any]] = field(default_factory=list)
    node_id: str = ""
    review_id: str = ""
    conference_id: str = ""
    stage1_blind_zero_tools: bool = False
    allow_web_search: bool = False
    fork_from_session_id: str = ""
    resume_session_id: str = ""


@dataclass
class TurnOutcome:
    session_id: str
    ok: bool
    assistant_text: str = ""
    stop_reason: str = "end_turn"
    error_message: str = ""
    usage_tokens: int = 0
    context_used_tokens: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_read_tokens: int = 0
    context_window_size: int = 0
    background_tasks: list[dict[str, Any]] = field(default_factory=list)
    denied_tool_attempts: list[str] = field(default_factory=list)
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    protocol_version: str = "v1"


def build_conference_fork_strategy(
    caps: DriverCapabilities,
    *,
    parent_session_id: str,
    conference_brief_md: str,
    explorer_summary_md: str = "",
) -> dict[str, Any]:
    """双场海报会只读参会策略：

    - 支持 `session/fork` 的宿主（Claude / Codex / OpenCode）：
      **刻意不修改 `systemPrompt` 以保住 85%+ KV Cache**，通过首条 User Prompt 注入参会任务书，
      并由 Per-Session 动态 MCP 网关把工具面收口为仅 `read_conference_posts` + `submit_conference_statement`；
    - 无 Fork 宿主（如 Antigravity）：降级为结构化遗嘱快照只读短会话，同样享受零写权隔离。
    """
    if caps.supports_fork and parent_session_id:
        return {
            "mode": "NATIVE_FORK_KV_PRESERVED",
            "fork_from_session_id": parent_session_id,
            "preserve_system_prompt": True,
            "initial_prompt_md": (
                "【跨学派双场海报学术研讨会 · 只读分叉参会通知】\n"
                "你此刻是从原探索会话零污染分叉出的只读代表（原写码与评测工具已由网关物理卸载，仅开放研讨会读帖与发言工具）。\n"
                "请带着你亲历探索建立的工作直觉参会：\n\n"
                f"{conference_brief_md.strip()}"
            ),
        }
    return {
        "mode": "SNAPSHOT_DEGRADED_READONLY",
        "fork_from_session_id": "",
        "preserve_system_prompt": False,
        "initial_prompt_md": (
            "【跨学派双场海报学术研讨会 · 只读快照参会通知】\n"
            "以下为你本代封存时亲笔留下的《传灯遗嘱》与工作直觉摘要：\n\n"
            f"{(explorer_summary_md or '（请结合研讨会看板与只读微仓库直觉发言）').strip()}\n\n"
            "---\n"
            f"{conference_brief_md.strip()}"
        ),
    }


class SessionRuntimeDriver(ABC):
    """长城编排控制面向南驱动任意 Harness 的极薄抽象接口。"""

    @property
    @abstractmethod
    def capabilities(self) -> DriverCapabilities:
        raise NotImplementedError

    @abstractmethod
    def start(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def open_session(self, req: SessionRequest) -> str:
        raise NotImplementedError

    @abstractmethod
    def run_turn(self, session_id: str, prompt_text: str, *, timeout_sec: float = 180.0) -> TurnOutcome:
        raise NotImplementedError

    @abstractmethod
    def cancel_session(self, session_id: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def close_session(self, session_id: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError
