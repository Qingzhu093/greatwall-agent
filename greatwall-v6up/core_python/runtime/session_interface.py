"""GreatWall v0.5 统一多 Harness 会话契约（7 方法极简接口 · 零厂商分支泄露）。

核心设计原则：
1. 上层编排器（`core_python/daemon/`）只依赖本文件定义的 7 个方法与归一化数据结构，
   彻底屏蔽 `agy acp` / `opencode serve` / `codex app-server` / `claude-agent-sdk` 的底层协议差异；
2. 跨进程持久化句柄 `PersistedSessionRef` 完整保存 `(harness, native_session_id, cwd, clean_home_dir, model)`，
   使双场海报会能在探索者封存 3 小时且进程退出/宿主机重启后，仍无损执行 S1/S2 两次本体只读 Fork；
3. 提供四家工具命名空间 3 行导引映射（绝不改动 `core_python/agents/*.md` 原文）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class UsageSnapshot:
    """精确上下文窗口水位快照（四家主力均来自官方精确上报，严禁字节猜测充数）。"""

    context_used_tokens: int = 0
    context_window_size: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_read_tokens: int = 0
    reasoning_tokens: int = 0
    source: str = "exact"  # exact | provider_meta

    @property
    def ratio(self) -> float:
        if self.context_window_size <= 0 or self.context_used_tokens <= 0:
            return 0.0
        return float(self.context_used_tokens) / float(self.context_window_size)


@dataclass
class StreamEvent:
    """四家统一归一化流式事件，供轨迹投影与 `FACT_LOG` 写边统一消费。"""

    kind: str  # thinking | text | tool_start | tool_end | usage_update | step_end | retry | error
    session_id: str = ""
    tool_call_id: str = ""
    tool_name: str = ""
    tool_input: dict[str, Any] = field(default_factory=dict)
    tool_output: str = ""
    status: str = ""  # running | completed | error | denied
    text: str = ""
    usage: UsageSnapshot | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class PersistedSessionRef:
    """跨进程、跨重启持久会话定位引用（支撑封存后 3 小时双场海报会原生/模拟本体 Fork）。"""

    logical_sid: str
    harness: str
    native_session_id: str
    cwd: str
    role: str = ""
    node_id: str = ""
    model: str = ""
    clean_home_dir: str = ""
    trace_jsonl_path: str = ""
    resumable: bool = False  # M-22：Codex 等须确认首 Turn 受理落盘后才置 True
    broken: bool = False  # M-17/M-22：INVALID_THINKING_SIGNATURE / invalid_encrypted_content 标损
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "logical_sid": self.logical_sid,
            "harness": self.harness,
            "native_session_id": self.native_session_id,
            "cwd": self.cwd,
            "role": self.role,
            "node_id": self.node_id,
            "model": self.model,
            "clean_home_dir": self.clean_home_dir,
            "trace_jsonl_path": self.trace_jsonl_path,
            "resumable": bool(self.resumable),
            "broken": bool(self.broken),
            "extra": dict(self.extra),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PersistedSessionRef":
        return cls(
            logical_sid=str(data.get("logical_sid") or ""),
            harness=str(data.get("harness") or ""),
            native_session_id=str(data.get("native_session_id") or ""),
            cwd=str(data.get("cwd") or ""),
            role=str(data.get("role") or ""),
            node_id=str(data.get("node_id") or ""),
            model=str(data.get("model") or ""),
            clean_home_dir=str(data.get("clean_home_dir") or ""),
            trace_jsonl_path=str(data.get("trace_jsonl_path") or ""),
            resumable=bool(data.get("resumable", False)),
            broken=bool(data.get("broken", False)),
            extra=dict(data.get("extra") or {}) if isinstance(data.get("extra"), dict) else {},
        )


@dataclass
class SessionSpec:
    """打开（新建或恢复）一个受管会话的声明式规格。"""

    logical_sid: str
    role: str
    cwd: str
    workspace_root: str
    mcp_url: str
    model: str = ""
    reasoning_effort: str = ""
    system_prompt_md: str = ""
    node_id: str = ""
    review_id: str = ""
    conference_id: str = ""
    readonly: bool = False
    zero_local_tools: bool = False
    allow_web_search: bool = False
    resume_ref: PersistedSessionRef | None = None
    extra_mcp_servers: list[dict[str, Any]] = field(default_factory=list)
    trace_jsonl_path: str = ""
    clean_root: str = ""


@dataclass
class SessionHandle:
    """活会话运行态句柄。"""

    logical_sid: str
    harness: str
    native_session_id: str
    cwd: str
    role: str
    model: str = ""
    readonly: bool = False
    clean_home_dir: str = ""
    trace_jsonl_path: str = ""
    ref: PersistedSessionRef | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class UnifiedTurnResult:
    """单回合执行归一化结论（含配额限流与会话健康度分诊字段）。"""

    session_id: str
    ok: bool
    assistant_text: str = ""
    stop_reason: str = "end_turn"  # end_turn | watermark_stop | cancelled | usage_limit | validation_required | session_broken | timeout | error
    watermark_trigger: str = ""  # reflect_37 | holiday_62 | handoff_85 | ""
    error_message: str = ""
    error_code: str = ""
    retryable: bool = False
    reset_at_iso: str = ""
    session_broken: bool = False
    usage: UsageSnapshot = field(default_factory=UsageSnapshot)
    denied_tool_attempts: list[str] = field(default_factory=list)
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    duration_sec: float = 0.0


EventCallback = Callable[[StreamEvent], None]
StepStopCallback = Callable[[UsageSnapshot], str | None]


def build_harness_mcp_namespace_hint(harness: str) -> str:
    """四家工具名前缀零侵入 3 行开局导引（绝不改动 core_python/agents/*.md 原文）。"""
    h = str(harness or "").strip().lower()
    if h == "opencode":
        prefix_hint = "`tools.greatwall.<工具名>` 或 `greatwall_<工具名>`（例如 `pull_lineage`、`get_library_overview`、`submit_node_handoff`）"
    elif h in ("codex", "claude"):
        prefix_hint = "`mcp__greatwall__<工具名>`（例如 `mcp__greatwall__pull_lineage`、`mcp__greatwall__get_library_overview`）"
    elif h == "antigravity":
        prefix_hint = "`mcp_greatwall_<工具名>` 或通过 `call_mcp_tool(ServerName=\"greatwall\", ToolName=\"<工具名>\")` 调用"
    else:
        prefix_hint = "以当前工具列表中带 `greatwall` 命名空间前缀的实际名称调用"
    return (
        "\n\n---\n"
        "【宿主工具命名空间导引】\n"
        f"- 宪章正文中的长城核心工具名（如 `pull_lineage`、`get_library_overview`、`submit_node_handoff` 等），在当前宿主中映射为：{prefix_hint}。\n"
        "- 请严格以本会话已挂载的工具列表为准调用，禁止尝试使用宿主私有的子代理、计划模式或联网检索工具。"
    )


class HarnessSessionDriver(ABC):
    """长城编排器面向南向异构 Harness 的极简 7 方法统一会话驱动抽象。"""

    harness_name: str = ""

    @abstractmethod
    def open_session(self, spec: SessionSpec) -> SessionHandle:
        """新建或基于 `spec.resume_ref` 跨进程恢复一个会话。"""
        raise NotImplementedError

    @abstractmethod
    def run_turn(
        self,
        handle: SessionHandle,
        prompt_text: str,
        *,
        timeout_sec: float = 1200.0,
        idle_timeout_sec: float = 420.0,
        on_event: EventCallback | None = None,
        should_stop_on_step: StepStopCallback | None = None,
    ) -> UnifiedTurnResult:
        """执行单回合对话并在安全 Step 间隙响应精确水位刹停。"""
        raise NotImplementedError

    @abstractmethod
    def steer(self, handle: SessionHandle, message_text: str) -> bool:
        """向活跃回合无中断注入热消息；不支持原生 Steer 时诚实返回 False。"""
        raise NotImplementedError

    @abstractmethod
    def cancel(self, handle: SessionHandle, *, reason: str = "cancelled") -> None:
        """发送协议级中断并阻塞等待服务端确认终结（awaitIdle）。"""
        raise NotImplementedError

    @abstractmethod
    def set_readonly(self, handle: SessionHandle, readonly: bool, *, phase: str = "") -> None:
        """运行期原子热切换该会话的本地文件与 Shell 只读权限。"""
        raise NotImplementedError

    @abstractmethod
    def fork_session(
        self,
        parent_ref: PersistedSessionRef,
        *,
        new_logical_sid: str,
        new_cwd: str,
        new_mcp_url: str,
        readonly: bool = True,
        extra_system_prompt: str = "",
        clean_root: str = "",
        trace_jsonl_path: str = "",
    ) -> SessionHandle:
        """基于持久化的 `parent_ref` 跨进程/跨重启无损分叉本体会话（支持 S1/S2 两次独立 Fork）。"""
        raise NotImplementedError

    @abstractmethod
    def close_session(self, handle: SessionHandle, *, archive: bool = False) -> None:
        """关闭活会话释放资源，但默认保留底层持久记录以供后续海报会 Fork。"""
        raise NotImplementedError

    def close(self) -> None:
        """可选释放驱动级常驻进程（如单常驻 codex app-server）。"""
        return None
