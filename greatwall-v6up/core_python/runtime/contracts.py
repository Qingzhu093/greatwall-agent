"""GreatWall v0.5 唯一视图真相源（RoleViewSpec）与多 Harness 统一会话契约（contracts.py）。

核心软件工程铁律（防腐架构单一真相源）：
1. 上层编排器（`core_python/daemon/`）、`SessionMcpGateway` 与四家防腐适配器
   （`core_python/runtime/adapters/{antigravity,opencode,codex,claude}/`）全部唯一消费本模块的
   `RoleViewSpec` 与 `HarnessSessionDriver`，彻底消灭各处零散布尔开关与双轨 `driver.py`；
2. 精确区分「本地文件/Shell 视图档位（`LocalAccessLevel`）」与「MCP 写库阻断（`block_mcp_writes`）」，
   防止只读工作区角色（如 `portfolio_adjudicator`、`library_verifier(S1)`、`lineage_companion`）
   误被当作“探索者停码思考态”而封锁其合法的 MCP 落库工具；
3. 物理锁死关键治理边界：
   - 颠倒双盲审 Stage 1（`NONE` + 5 个初筛工具）与 Stage 2 / Stage 3（`WORKSPACE_RW` + 5 个红队工具）物理互斥；
   - 三席算力局中旁观建议官（禁 `submit_conference_verdict`）与终局决策官（禁 `submit_conference_statement`）物理互斥；
   - 伴随导师（`lineage_companion`）全年 0 会议工具（老版 `CONFERENCE_PARTICIPANT` 已物理退役），
     37% Round 1（`REFLECT_37_ASK`）静态保留 Schema 守护 KV Cache 并在网关执行期物理拦截 `record_reflection_and_unlock_pull`。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from ..mcp_server.tool_registry import ALLOWED_TOOLS_BY_ROLE, ROLE_TOOL_ORDER
from .liveness import DEFAULT_CANCEL_SETTLE_SEC, DEFAULT_IDLE_TIMEOUT_SEC, TurnLivenessPolicy


class LocalAccessLevel(str, Enum):
    """会话对本地文件系统与 Shell 终端的确定性视图档位。"""

    NONE = "NONE"                  # 0 本地文件、0 终端（Stage 1 盲审、综述测绘官、对外采编官）
    READONLY = "READONLY"          # 仅只读检阅（伴随、探索者停码反思/夜科学/遗嘱、海报会与算力局、总控）
    WORKSPACE_RW = "WORKSPACE_RW"  # 工作树读写与终端（探索者正常期、退修专员、Stage 2 盲审、仪器科）


class WebAccessLevel(str, Enum):
    """会话对外部互联网的访问权限档位。"""

    DENY = "DENY"                    # 全院绝大多数角色物理禁外网
    ACADEMIC_ONLY = "ACADEMIC_ONLY"  # 仅对外学术文献采编官（external_surveyor）允许公开学术检索


# 四家宿主黑名单净化项：屏蔽内置私有子代理、群聊、计划模式、市场与未授权联网工具
DEFAULT_DISABLED_HARNESS_FEATURES: tuple[str, ...] = (
    "subagent",
    "swarm",
    "plan_mode",
    "marketplace",
    "workflow",
    "schedule",
    "skill_autoload",
    "external_directory",
    "question_prompt",
    "todo_write",
    "doom_loop",
)

# ============================================================================
# 精确角色 × 阶段 MCP 工具子集（全部源自单一权威 42 工具集）
# ============================================================================
EXPLORER_NORMAL_MCP_TOOLS: tuple[str, ...] = tuple(
    t
    for t in ROLE_TOOL_ORDER["explorer"]
    if t not in ("submit_conference_statement", "read_conference_posts")
)

REVISER_MCP_TOOLS: tuple[str, ...] = (
    "run_isolated_eval",
    "get_library_overview",
    "get_library_entry",
    "pull_lineage",
    "request_literature_survey",
    "submit_works_ticket",
    "handback_to_chief",
)

POSTER_PARTICIPANT_MCP_TOOLS: tuple[str, ...] = (
    "pull_lineage",
    "get_library_overview",
    "get_library_entry",
    "read_conference_posts",
    "submit_conference_statement",
)

POSTER_ADVISOR_MCP_TOOLS: tuple[str, ...] = (
    "pull_lineage",
    "get_library_overview",
    "get_library_entry",
    "read_conference_posts",
    "submit_conference_statement",
)

PORTFOLIO_ADVISOR_MCP_TOOLS: tuple[str, ...] = (
    "get_conference_dossier",
    "read_conference_posts",
    "pull_lineage",
    "get_library_overview",
    "get_library_entry",
    "submit_conference_statement",
)

PORTFOLIO_ADJUDICATOR_MCP_TOOLS: tuple[str, ...] = (
    "get_conference_dossier",
    "read_conference_posts",
    "pull_lineage",
    "get_library_overview",
    "get_library_entry",
    "request_literature_survey",
    "request_topic_survey",
    "submit_works_ticket",
    "submit_conference_verdict",
)

VERIFIER_STAGE1_MCP_TOOLS: tuple[str, ...] = (
    "get_triage_manuscript_and_peers",
    "submit_stage1_triage_decision",
    "get_library_overview",
    "get_library_entry",
    "submit_works_ticket",
)

VERIFIER_STAGE2_MCP_TOOLS: tuple[str, ...] = (
    "get_blind_verify_sandbox",
    "submit_stage2_verify_verdict",
    "get_library_overview",
    "get_library_entry",
    "submit_works_ticket",
)


@dataclass(frozen=True)
class RoleViewSpec:
    """全系统唯一的「角色 × 相位 × 阶段」确定性视图与权限契约。"""

    logical_role: str
    canonical_role: str
    phase: str = "NORMAL"
    stage: str = ""
    local_access: LocalAccessLevel = LocalAccessLevel.READONLY
    web_access: WebAccessLevel = WebAccessLevel.DENY
    mcp_tools: tuple[str, ...] = ()
    declared_only_mcp_tools: tuple[str, ...] = ()
    block_mcp_writes: bool = False
    include_phase0_external_tools: bool = False
    static_holiday_declaration: bool = False
    disabled_harness_features: tuple[str, ...] = DEFAULT_DISABLED_HARNESS_FEATURES

    @property
    def readonly(self) -> bool:
        return self.local_access != LocalAccessLevel.WORKSPACE_RW

    @property
    def zero_local_tools(self) -> bool:
        return self.local_access == LocalAccessLevel.NONE

    @property
    def allow_web_search(self) -> bool:
        return self.web_access == WebAccessLevel.ACADEMIC_ONLY

    @property
    def callable_mcp_tools(self) -> tuple[str, ...]:
        locked = set(self.declared_only_mcp_tools)
        return tuple(t for t in self.mcp_tools if t not in locked)


def resolve_role_view(
    role: str,
    *,
    phase: str = "NORMAL",
    stage: str = "",
) -> RoleViewSpec:
    """根据 `(role, phase, stage)` 解析唯一权威 `RoleViewSpec`。

    支持所有逻辑角色名（包括 `reviser`、`library_verifier_s1/s2`、`conference_participant`、
    `conference_advisor`、`portfolio_advisor`、`portfolio_adjudicator`）以及 8 大标准角色。
    """
    r = str(role or "").strip().lower()
    p = str(phase or "NORMAL").strip().upper()
    st = str(stage or "").strip().upper()

    # 1. 一线探索者（含海报会只读 Fork 与 37/62/85 停码相位）
    if r == "conference_participant" or (r == "explorer" and p == "CONFERENCE_FORK"):
        return RoleViewSpec(
            logical_role="conference_participant",
            canonical_role="explorer",
            phase="CONFERENCE_FORK",
            stage=st,
            local_access=LocalAccessLevel.READONLY,
            web_access=WebAccessLevel.DENY,
            mcp_tools=POSTER_PARTICIPANT_MCP_TOOLS,
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    if r == "reviser":
        return RoleViewSpec(
            logical_role="reviser",
            canonical_role="explorer",
            phase="NORMAL",
            stage=st,
            local_access=LocalAccessLevel.WORKSPACE_RW,
            web_access=WebAccessLevel.DENY,
            mcp_tools=REVISER_MCP_TOOLS,
            block_mcp_writes=False,
            include_phase0_external_tools=True,
        )

    if r == "explorer":
        is_stop_think = p in ("REFLECT_37", "HOLIDAY_BUFFER", "HANDOFF_SEAL")
        is_holiday_bet = p == "HOLIDAY_52"
        # 静态声明 submit_holiday_bet 守护全四家 KV Cache，但非 HOLIDAY_52 时服务端物理拦截
        declared_only = () if is_holiday_bet else ("submit_holiday_bet",)
        return RoleViewSpec(
            logical_role="explorer",
            canonical_role="explorer",
            phase=p,
            stage=st,
            local_access=LocalAccessLevel.READONLY if (is_stop_think or is_holiday_bet) else LocalAccessLevel.WORKSPACE_RW,
            web_access=WebAccessLevel.DENY,
            mcp_tools=EXPLORER_NORMAL_MCP_TOOLS,
            declared_only_mcp_tools=declared_only,
            block_mcp_writes=(is_stop_think or is_holiday_bet),
            include_phase0_external_tools=(not is_stop_think and not is_holiday_bet),
            static_holiday_declaration=True,
        )

    # 2. 学派伴随导师（全年 0 会议工具；37% R1 锁死解锁工具防未问先判）
    if r == "lineage_companion":
        comp_tools = tuple(ROLE_TOOL_ORDER["lineage_companion"])
        declared_only = ("record_reflection_and_unlock_pull",) if p == "REFLECT_37_ASK" else ()
        return RoleViewSpec(
            logical_role="lineage_companion",
            canonical_role="lineage_companion",
            phase=p,
            stage=st,
            local_access=LocalAccessLevel.READONLY,
            web_access=WebAccessLevel.DENY,
            mcp_tools=comp_tools,
            declared_only_mcp_tools=declared_only,
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    # 3. 颠倒双盲审（Stage 1 初筛 vs Stage 2/3 红队验证物理互斥）
    if r in ("library_verifier_s1", "verifier_s1") or (r == "library_verifier" and st in ("S1", "STAGE1", "TRIAGE")):
        return RoleViewSpec(
            logical_role="library_verifier_s1",
            canonical_role="library_verifier",
            phase=p,
            stage="S1",
            local_access=LocalAccessLevel.NONE,
            web_access=WebAccessLevel.DENY,
            mcp_tools=VERIFIER_STAGE1_MCP_TOOLS,
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    if r in ("library_verifier_s2", "verifier_s2", "library_verifier"):
        return RoleViewSpec(
            logical_role="library_verifier_s2",
            canonical_role="library_verifier",
            phase=p,
            stage=st or "S2",
            local_access=LocalAccessLevel.WORKSPACE_RW,
            web_access=WebAccessLevel.DENY,
            mcp_tools=VERIFIER_STAGE2_MCP_TOOLS,
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    # 4. 宏观双场海报会 × 三席算力局
    if r == "conference_advisor":
        return RoleViewSpec(
            logical_role="conference_advisor",
            canonical_role="conference_chair",
            phase="CONFERENCE_FORK",
            stage=st,
            local_access=LocalAccessLevel.READONLY,
            web_access=WebAccessLevel.DENY,
            mcp_tools=POSTER_ADVISOR_MCP_TOOLS,
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    if r == "portfolio_advisor":
        return RoleViewSpec(
            logical_role="portfolio_advisor",
            canonical_role="conference_chair",
            phase="PORTFOLIO_COUNCIL",
            stage=st,
            local_access=LocalAccessLevel.READONLY,
            web_access=WebAccessLevel.DENY,
            mcp_tools=PORTFOLIO_ADVISOR_MCP_TOOLS,
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    if r in ("portfolio_adjudicator", "conference_chair"):
        if r == "portfolio_adjudicator" or st == "ADJUDICATING":
            tools = PORTFOLIO_ADJUDICATOR_MCP_TOOLS
        else:
            tools = tuple(ROLE_TOOL_ORDER["conference_chair"])
        return RoleViewSpec(
            logical_role="portfolio_adjudicator" if (r == "portfolio_adjudicator" or st == "ADJUDICATING") else "conference_chair",
            canonical_role="conference_chair",
            phase=p,
            stage=st,
            local_access=LocalAccessLevel.READONLY,
            web_access=WebAccessLevel.DENY,
            mcp_tools=tools,
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    # 5. 知识测绘与终稿编纂官（物理 0 本地文件、0 终端、0 联网）
    if r == "library_chronicler":
        return RoleViewSpec(
            logical_role="library_chronicler",
            canonical_role="library_chronicler",
            phase=p,
            stage=st,
            local_access=LocalAccessLevel.NONE,
            web_access=WebAccessLevel.DENY,
            mcp_tools=tuple(ROLE_TOOL_ORDER["library_chronicler"]),
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    # 6. 对外学术文献采编官（全院唯一联网，物理 0 本地文件、0 终端）
    if r == "external_surveyor":
        return RoleViewSpec(
            logical_role="external_surveyor",
            canonical_role="external_surveyor",
            phase=p,
            stage=st,
            local_access=LocalAccessLevel.NONE,
            web_access=WebAccessLevel.ACADEMIC_ONLY,
            mcp_tools=tuple(ROLE_TOOL_ORDER["external_surveyor"]),
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    # 7. 科研软件与工具工程师（工作区可写 + Phase 0 外部工具兼容）
    if r == "works_engineer":
        return RoleViewSpec(
            logical_role="works_engineer",
            canonical_role="works_engineer",
            phase=p,
            stage=st,
            local_access=LocalAccessLevel.WORKSPACE_RW,
            web_access=WebAccessLevel.DENY,
            mcp_tools=tuple(ROLE_TOOL_ORDER["works_engineer"]),
            block_mcp_writes=False,
            include_phase0_external_tools=True,
        )

    # 8. 首席科研参谋（只读总控）
    if r == "gw_chief":
        return RoleViewSpec(
            logical_role="gw_chief",
            canonical_role="gw_chief",
            phase=p,
            stage=st,
            local_access=LocalAccessLevel.READONLY,
            web_access=WebAccessLevel.DENY,
            mcp_tools=tuple(ROLE_TOOL_ORDER["gw_chief"]),
            block_mcp_writes=False,
            include_phase0_external_tools=False,
        )

    # 兜底：未知角色保守退回只读且仅查授权表
    fallback_tools = tuple(sorted(ALLOWED_TOOLS_BY_ROLE.get(r, frozenset())))
    return RoleViewSpec(
        logical_role=r or "unknown",
        canonical_role=r or "unknown",
        phase=p,
        stage=st,
        local_access=LocalAccessLevel.READONLY,
        web_access=WebAccessLevel.DENY,
        mcp_tools=fallback_tools,
        block_mcp_writes=False,
        include_phase0_external_tools=False,
    )


# ============================================================================
# 统一多 Harness 会话数据结构与 7 方法驱动接口（原 session_interface.py 唯一收口）
# ============================================================================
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
    """跨进程、跨重启持久会话定位引用（支撑封存后数小时双场海报会原生/模拟本体 Fork）。"""

    logical_sid: str
    harness: str
    native_session_id: str
    cwd: str
    role: str = ""
    node_id: str = ""
    model: str = ""
    clean_home_dir: str = ""
    trace_jsonl_path: str = ""
    workspace_root: str = ""
    resumable: bool = False
    broken: bool = False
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
            "workspace_root": self.workspace_root,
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
            workspace_root=str(data.get("workspace_root") or ""),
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
    phase: str = "NORMAL"
    stage: str = ""
    view: RoleViewSpec | None = None
    # 以下三个属性仅作向后兼容构造参数；统一通过 `effective_view()` 归一读取
    readonly: bool | None = None
    zero_local_tools: bool | None = None
    allow_web_search: bool | None = None
    resume_ref: PersistedSessionRef | None = None
    extra_mcp_servers: list[dict[str, Any]] = field(default_factory=list)
    trace_jsonl_path: str = ""
    clean_root: str = ""

    def effective_view(self) -> RoleViewSpec:
        """返回权威 `RoleViewSpec`（显式传入优先，否则按 `(role, phase, stage)` 自动解析）。"""
        if self.view is not None:
            return self.view
        base = resolve_role_view(self.role, phase=self.phase, stage=self.stage)
        local_acc = base.local_access
        if self.zero_local_tools is True:
            local_acc = LocalAccessLevel.NONE
        elif self.readonly is True and local_acc == LocalAccessLevel.WORKSPACE_RW:
            local_acc = LocalAccessLevel.READONLY
        elif self.readonly is False and self.zero_local_tools is not True:
            local_acc = LocalAccessLevel.WORKSPACE_RW
        web_acc = WebAccessLevel.ACADEMIC_ONLY if self.allow_web_search is True else base.web_access
        if local_acc == base.local_access and web_acc == base.web_access:
            return base
        return RoleViewSpec(
            logical_role=base.logical_role,
            canonical_role=base.canonical_role,
            phase=base.phase,
            stage=base.stage,
            local_access=local_acc,
            web_access=web_acc,
            mcp_tools=base.mcp_tools,
            declared_only_mcp_tools=base.declared_only_mcp_tools,
            block_mcp_writes=base.block_mcp_writes,
            include_phase0_external_tools=base.include_phase0_external_tools,
            static_holiday_declaration=base.static_holiday_declaration,
            disabled_harness_features=base.disabled_harness_features,
        )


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
    view: RoleViewSpec | None = None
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
        idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC,
        liveness: TurnLivenessPolicy | None = None,
        on_event: EventCallback | None = None,
        should_stop_on_step: StepStopCallback | None = None,
    ) -> UnifiedTurnResult:
        """执行单回合对话：由统一静止看门狗守护活跃度，并在无在途工具间隙响应精确水位刹停。"""
        raise NotImplementedError

    @abstractmethod
    def steer(self, handle: SessionHandle, message_text: str) -> bool:
        """向活跃回合无中断注入热消息；不支持原生 Steer 时诚实返回 False。"""
        raise NotImplementedError

    @abstractmethod
    def cancel(
        self,
        handle: SessionHandle,
        *,
        reason: str = "cancelled",
        wait_settled_sec: float = DEFAULT_CANCEL_SETTLE_SEC,
    ) -> None:
        """发送协议级中断并阻塞等待底层会话进入终态后再返回。"""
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
        workspace_root: str = "",
        conference_id: str = "",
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
