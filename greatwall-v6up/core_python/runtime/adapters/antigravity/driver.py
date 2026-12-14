"""GreatWall v0.5 Antigravity G3 满血防腐驱动（未修改官方 `agy acp` · 100% 合规长期主力）。

本版核心升级：
1. 消费唯一真相源 `RoleViewSpec` 与全院唯一静止看门狗 `TurnLivenessPolicy`；
2. 底层 `AcpSessionDriver.set_model` 已内置 `-32602` 3 次退避重试且绝不静默降级；
3. 修复 `fork_session` 错将 `new_cwd` 当作 `workspace_root` 的传参缺陷，保持已封存原 `parent_ref.cwd`
   不变实现 100% 零 Protobuf 改写 S1/S2 双次无损本体只读 Fork；
4. `set_readonly()` 同步更新 `phase.json` 的 `local_access` 与 `readonly` 实现 0ms Hook 动态只读锁。
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ...contracts import (
    EventCallback,
    HarnessSessionDriver,
    LocalAccessLevel,
    PersistedSessionRef,
    RoleViewSpec,
    SessionHandle,
    SessionSpec,
    StepStopCallback,
    StreamEvent,
    UnifiedTurnResult,
    UsageSnapshot,
    build_harness_mcp_namespace_hint,
)
from ...env_probe import probe_harness_installation
from ...hardening import atomic_write_text_retry, redact_sensitive_text
from ...liveness import DEFAULT_CANCEL_SETTLE_SEC, DEFAULT_IDLE_TIMEOUT_SEC, TurnLivenessPolicy
from ...sanitizers import build_sanitized_launch_spec
from ...session_store import RuntimeSessionStore
from ...trace_projection import FactLogEdgeRecorder, import_antigravity_transcript_to_trace
from .acp_transport import AcpSessionDriver, AcpSessionRequest

_ERROR_STEP_TYPE = 9  # CORTEX_STEP_TYPE_ERROR_MESSAGE
_QUOTA_RE = re.compile(r"(?i)(QUOTA_EXHAUSTED|RESOURCE_EXHAUSTED|quota\s+exhausted|\b429\b)")
_INVALID_SIG_RE = re.compile(r"(?i)INVALID_THINKING_SIGNATURE|invalid\s+thinking\s+signature")
_VALIDATION_RE = re.compile(r"(?i)VALIDATION_REQUIRED|validation_url")
_TRANSIENT_RE = re.compile(r"(?i)(stream\s+idle\s+timeout|unexpected\s+eof|network\s+issue|connection\s+reset|503|502|504)")
_RESET_ISO_RE = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2}))")
_RESET_DELAY_RE = re.compile(r"(?i)(?:quotaResetDelay|retryDelay|resets?\s+in)\s*[:=\"']?\s*([0-9hms\.]+)")
_GO_DUR_PART_RE = re.compile(r"(\d+(?:\.\d+)?)(h|m|s)")


def _parse_reset_at_iso(text: str) -> str:
    m_iso = _RESET_ISO_RE.search(text)
    if m_iso:
        return m_iso.group(1)
    m_del = _RESET_DELAY_RE.search(text)
    if not m_del:
        return ""
    total_sec = 0.0
    for amt, unit in _GO_DUR_PART_RE.findall(m_del.group(1).lower()):
        v = float(amt)
        total_sec += v * (3600.0 if unit == "h" else (60.0 if unit == "m" else 1.0))
    if total_sec <= 0:
        return ""
    target = datetime.now(timezone.utc) + timedelta(seconds=total_sec)
    return target.isoformat().replace("+00:00", "Z")


def _read_agy_db_last_step_idx(db_path: Path) -> int:
    if not db_path.is_file():
        return -1
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
        conn.execute("PRAGMA busy_timeout = 100")
        row = conn.execute("SELECT MAX(idx) FROM steps").fetchone()
        return int(row[0]) if row and row[0] is not None else -1
    except Exception:
        return -1
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _inspect_agy_db_error_after(db_path: Path, start_idx: int) -> dict[str, Any] | None:
    if not db_path.is_file():
        return None
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
        conn.execute("PRAGMA busy_timeout = 150")
        row = conn.execute(
            "SELECT idx, step_type, step_payload FROM steps WHERE idx > ? ORDER BY idx DESC LIMIT 1",
            (int(start_idx),),
        ).fetchone()
        if not row:
            return None
        step_idx, step_type, payload = row[0], row[1], row[2]
        raw_text = ""
        if isinstance(payload, (bytes, bytearray)):
            raw_text = bytes(payload).decode("utf-8", errors="ignore")
        elif isinstance(payload, str):
            raw_text = payload
        is_err_step = (step_type == _ERROR_STEP_TYPE) or ("ERROR" in str(step_type).upper())
        if not is_err_step and not _QUOTA_RE.search(raw_text) and not _VALIDATION_RE.search(raw_text):
            return None
        if _VALIDATION_RE.search(raw_text):
            return {
                "stop_reason": "validation_required",
                "error_code": "VALIDATION_REQUIRED",
                "retryable": False,
                "session_broken": False,
                "reset_at_iso": "",
                "message": "Antigravity 返回 403 VALIDATION_REQUIRED，请人类在官方界面完成 Google 账号验证后继续。",
            }
        if _INVALID_SIG_RE.search(raw_text):
            return {
                "stop_reason": "session_broken",
                "error_code": "INVALID_THINKING_SIGNATURE",
                "retryable": True,
                "session_broken": True,
                "reset_at_iso": "",
                "message": "Antigravity 会话 thinking 签名已失效（旧会话永久损坏），需拉新会话带摘要续跑。",
            }
        if _QUOTA_RE.search(raw_text):
            return {
                "stop_reason": "usage_limit",
                "error_code": "QUOTA_EXHAUSTED",
                "retryable": True,
                "session_broken": False,
                "reset_at_iso": _parse_reset_at_iso(raw_text),
                "message": "Antigravity 触发配额限流（QUOTA_EXHAUSTED），已按重置时间进入冷却槽。",
            }
        if _TRANSIENT_RE.search(raw_text):
            return {
                "stop_reason": "error",
                "error_code": "TRANSIENT_NETWORK",
                "retryable": True,
                "session_broken": False,
                "reset_at_iso": "",
                "message": "Antigravity 上游流式连接瞬态中断，可温和重试。",
            }
        if is_err_step:
            return {
                "stop_reason": "error",
                "error_code": "AGY_STEP_ERROR",
                "retryable": False,
                "session_broken": False,
                "reset_at_iso": "",
                "message": f"Antigravity step #{step_idx} 报错: {redact_sensitive_text(raw_text)[:240]}",
            }
        return None
    except Exception:
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


class AntigravityDriver(HarnessSessionDriver):
    """Antigravity G3（未修改官方 `agy acp`）满血生产级会话驱动。"""

    harness_name = "antigravity"

    def __init__(
        self,
        *,
        session_store: RuntimeSessionStore | None = None,
        process_registry: Any | None = None,
        binary_override: str | None = None,
        init_timeout_sec: float = 35.0,
    ) -> None:
        self._store = session_store
        self._proc_reg = process_registry
        self._binary_override = binary_override
        self._init_timeout_sec = float(init_timeout_sec)
        self._lock = threading.RLock()
        self._live: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _build_mcp_entries(mcp_url: str, extra_mcp_servers: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        if mcp_url:
            entries.append({"name": "greatwall", "type": "http", "url": mcp_url, "headers": []})
        for item in extra_mcp_servers or []:
            if isinstance(item, dict) and item.get("name"):
                entries.append(dict(item))
        return entries

    @staticmethod
    def _update_phase_file(phase_file: Path, updates: dict[str, Any]) -> None:
        cur: dict[str, Any] = {}
        if phase_file.is_file():
            try:
                raw = json.loads(phase_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    cur = raw
            except Exception:
                cur = {}
        cur.update(updates)
        atomic_write_text_retry(phase_file, json.dumps(cur, ensure_ascii=False, indent=2))

    @staticmethod
    def _conversation_db_path(clean_dir: Path, native_sid: str) -> Path:
        return clean_dir / "antigravity-acp" / "conversations" / f"{native_sid}.db"

    @staticmethod
    def _transcript_path(clean_dir: Path, native_sid: str) -> Path:
        return clean_dir / "antigravity-acp" / "brain" / native_sid / ".system_generated" / "logs" / "transcript.jsonl"

    def _ensure_binary_ready(self) -> str:
        if self._binary_override:
            return self._binary_override
        probe = probe_harness_installation("antigravity")
        if not probe.get("acp_binary"):
            raise RuntimeError(f"未检测到官方 agy CLI：{probe.get('install_hint')}")
        if not probe.get("version_ok"):
            raise RuntimeError(f"agy 版本过低 ({probe.get('cli_version')})，必须 >= 1.5.1")
        return str(probe["acp_binary"])

    def open_session(self, spec: SessionSpec) -> SessionHandle:
        bin_path = self._ensure_binary_ready()
        view: RoleViewSpec = spec.effective_view()
        clean_root = Path(spec.clean_root or (Path(spec.workspace_root) / ".greatwall_runtime" / "agy_homes" / spec.logical_sid))
        resume_native = ""
        if spec.resume_ref and spec.resume_ref.native_session_id and not spec.resume_ref.broken:
            resume_native = spec.resume_ref.native_session_id
            if spec.resume_ref.clean_home_dir and Path(spec.resume_ref.clean_home_dir).is_dir():
                clean_root = Path(spec.resume_ref.clean_home_dir).parent

        full_sys = (spec.system_prompt_md or "").strip()
        if full_sys:
            full_sys += build_harness_mcp_namespace_hint("antigravity")

        launch = build_sanitized_launch_spec(
            "antigravity",
            role=view.logical_role,
            cwd=spec.cwd,
            clean_root=clean_root,
            system_prompt_md=full_sys,
            view=view,
            binary_override=bin_path,
            model_override=spec.model,
        )
        clean_dir = Path(launch.clean_dir)
        phase_file = clean_dir / "phase.json"

        acp = AcpSessionDriver(launch, init_timeout_sec=self._init_timeout_sec)
        acp.start()
        proc_rec_id = ""
        if self._proc_reg is not None and getattr(acp, "_proc", None) is not None and acp._proc.pid:
            try:
                proc_rec_id = self._proc_reg.register(
                    pid=int(acp._proc.pid),
                    owner_harness="antigravity",
                    kind="acp_session",
                    command=list(launch.command),
                    meta={"logical_sid": spec.logical_sid, "role": view.canonical_role},
                )
            except Exception:
                proc_rec_id = ""
        mcp_entries = self._build_mcp_entries(spec.mcp_url, spec.extra_mcp_servers)
        try:
            if resume_native:
                try:
                    acp._send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": resume_native}})
                except Exception:
                    pass
            req = AcpSessionRequest(
                session_id=spec.logical_sid,
                role=view.canonical_role,
                cwd=launch.cwd,
                workspace_root=spec.workspace_root,
                system_prompt_md=full_sys,
                mcp_servers=mcp_entries,
                node_id=spec.node_id,
                review_id=spec.review_id,
                conference_id=spec.conference_id,
                stage1_blind_zero_tools=view.zero_local_tools,
                allow_web_search=view.allow_web_search,
                resume_session_id=resume_native,
            )
            native_sid = acp.open_session(req)
            if view.readonly:
                acp.set_session_readonly(spec.logical_sid, True)
            if spec.model and resume_native:
                acp.set_model(spec.logical_sid, spec.model)
        except Exception:
            acp.close()
            raise

        ref = PersistedSessionRef(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=launch.cwd,
            role="conference_participant" if view.logical_role == "conference_participant" else view.canonical_role,
            node_id=spec.node_id,
            model=spec.model,
            clean_home_dir=str(clean_dir),
            trace_jsonl_path=spec.trace_jsonl_path,
            workspace_root=spec.workspace_root,
            resumable=True,
            extra={
                "logical_role": view.logical_role,
                **({"conference_id": spec.conference_id} if spec.conference_id else {}),
            },
        )
        if self._store is not None:
            self._store.upsert(ref)

        fact_rec = FactLogEdgeRecorder(
            workspace_root=spec.workspace_root,
            role=view.canonical_role,
            session_id=spec.logical_sid,
            node_id=spec.node_id,
        )
        handle = SessionHandle(
            logical_sid=spec.logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=launch.cwd,
            role=view.canonical_role,
            model=spec.model,
            readonly=view.readonly,
            clean_home_dir=str(clean_dir),
            trace_jsonl_path=spec.trace_jsonl_path,
            view=view,
            ref=ref,
        )
        with self._lock:
            self._live[spec.logical_sid] = {
                "acp": acp,
                "spec": spec,
                "view": view,
                "launch": launch,
                "phase_file": phase_file,
                "proc_rec_id": proc_rec_id,
                "clean_dir": clean_dir,
                "mcp_entries": mcp_entries,
                "fact_rec": fact_rec,
                "handle": handle,
                "needs_restart_after_cancel": False,
            }
        return handle

    def _restart_runtime_and_resume(self, logical_sid: str) -> None:
        with self._lock:
            ctx = self._live.get(logical_sid)
        if not ctx:
            return
        old_acp: AcpSessionDriver = ctx["acp"]
        old_acp.close()
        handle: SessionHandle = ctx["handle"]
        spec: SessionSpec = ctx["spec"]
        launch = ctx["launch"]
        new_acp = AcpSessionDriver(launch, init_timeout_sec=self._init_timeout_sec)
        new_acp.start()
        try:
            new_acp._send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": handle.native_session_id}})
        except Exception:
            pass
        try:
            new_acp.open_session(
                AcpSessionRequest(
                    session_id=logical_sid,
                    role=handle.role,
                    cwd=handle.cwd,
                    workspace_root=spec.workspace_root,
                    mcp_servers=ctx["mcp_entries"],
                    resume_session_id=handle.native_session_id,
                )
            )
            if spec.model:
                new_acp.set_model(logical_sid, spec.model)
            if handle.readonly:
                new_acp.set_session_readonly(logical_sid, True)
        except Exception:
            new_acp.close()
            raise
        with self._lock:
            ctx["acp"] = new_acp
            ctx["needs_restart_after_cancel"] = False

    def run_turn(
        self,
        handle: SessionHandle,
        prompt_text: str,
        *,
        idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC,
        liveness: TurnLivenessPolicy | None = None,
        on_event: EventCallback | None = None,
        should_stop_on_step: StepStopCallback | None = None,
        timeout_sec: float | None = None,
    ) -> UnifiedTurnResult:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            raise RuntimeError(f"Antigravity 会话未打开或已关闭: {handle.logical_sid}")
        if ctx.get("needs_restart_after_cancel"):
            self._restart_runtime_and_resume(handle.logical_sid)
            with self._lock:
                ctx = self._live[handle.logical_sid]

        acp: AcpSessionDriver = ctx["acp"]
        phase_file: Path = ctx["phase_file"]
        clean_dir: Path = ctx["clean_dir"]
        fact_rec: FactLogEdgeRecorder = ctx["fact_rec"]

        self._update_phase_file(phase_file, {"stop_before_next_invocation": False, "stop_reason": ""})
        db_path = self._conversation_db_path(clean_dir, handle.native_session_id)
        start_step_idx = _read_agy_db_last_step_idx(db_path)

        latest_usage = UsageSnapshot(source="exact")
        watermark_trigger = ""
        in_flight_tools: set[str] = set()
        t0 = time.time()

        def _on_usage(used: int, size: int) -> None:
            nonlocal watermark_trigger
            latest_usage.context_used_tokens = int(used or 0)
            if size > 0:
                latest_usage.context_window_size = int(size)
            if callable(on_event):
                try:
                    on_event(StreamEvent(kind="usage_update", session_id=handle.logical_sid, usage=latest_usage))
                except Exception:
                    pass
            if callable(should_stop_on_step) and not watermark_trigger and not in_flight_tools:
                trig = should_stop_on_step(latest_usage)
                if trig:
                    watermark_trigger = str(trig)
                    self._update_phase_file(
                        phase_file,
                        {"stop_before_next_invocation": True, "stop_reason": f"触及认知节律水位 {watermark_trigger}"},
                    )

        def _on_acp_event(raw_ev: dict[str, Any]) -> None:
            data = raw_ev.get("data") if isinstance(raw_ev.get("data"), dict) else {}
            status_l = str(data.get("status") or "").lower()
            cid = str(data.get("toolCallId") or "")
            is_done = status_l in ("completed", "error", "failed", "cancelled")
            if cid:
                (in_flight_tools.discard if is_done else in_flight_tools.add)(cid)
            title = str(data.get("title") or "")
            raw_in_s = str(data.get("rawInput") or "")
            parsed_in: dict[str, Any] = {}
            if raw_in_s.startswith("{"):
                try:
                    obj = json.loads(raw_in_s)
                    if isinstance(obj, dict):
                        parsed_in = obj
                except Exception:
                    pass
            if status_l in ("completed", "error", "failed"):
                fact_rec.record_native_tool_completion(
                    tool_name=title,
                    tool_input=parsed_in,
                    is_error=(status_l in ("error", "failed")),
                )
            if callable(on_event):
                try:
                    on_event(
                        StreamEvent(
                            kind="tool_end" if is_done else "tool_start",
                            session_id=handle.logical_sid,
                            tool_call_id=cid,
                            tool_name=title,
                            tool_input=parsed_in,
                            tool_output=str(data.get("outputText") or ""),
                            status=status_l,
                            raw=data,
                        )
                    )
                except Exception:
                    pass

        eff_policy = liveness or TurnLivenessPolicy(
            idle_timeout_sec=float(idle_timeout_sec or DEFAULT_IDLE_TIMEOUT_SEC),
            soft_deadline_sec=float(timeout_sec) if timeout_sec is not None else None,
        )
        outcome = acp.run_turn(
            handle.logical_sid,
            prompt_text,
            liveness=eff_policy,
            on_usage_update=_on_usage,
            on_event=_on_acp_event,
            trace_jsonl_path=handle.trace_jsonl_path or None,
        )
        if watermark_trigger:
            self._update_phase_file(phase_file, {"stop_before_next_invocation": False, "stop_reason": ""})

        # #47：记录本轮结束时是否仍有未闭合的后台工具（如长耗时 run_command 被 PreInvocation 刹停留在了 agy 后台）；
        # 若此时发生水位刹停，立即取消并标记下轮前重启 ACP 进程 + resume，防止后续只读反思/遗嘱被残留后台命令拖满 420s 看门狗。
        has_dangling_tools = bool(in_flight_tools)
        with self._lock:
            ctx["has_dangling_tools"] = has_dangling_tools
        if watermark_trigger and has_dangling_tools:
            try:
                acp.cancel_session(handle.logical_sid)
            except Exception:
                pass
            with self._lock:
                ctx["needs_restart_after_cancel"] = True
                ctx["has_dangling_tools"] = False

        if outcome.context_used_tokens > 0:
            latest_usage.context_used_tokens = outcome.context_used_tokens
        if outcome.context_window_size > 0:
            latest_usage.context_window_size = outcome.context_window_size
        latest_usage.input_tokens = max(latest_usage.input_tokens, outcome.input_tokens)
        latest_usage.output_tokens = max(latest_usage.output_tokens, outcome.output_tokens)
        latest_usage.cached_read_tokens = max(latest_usage.cached_read_tokens, outcome.cached_read_tokens)

        dur = time.time() - t0
        if watermark_trigger:
            return UnifiedTurnResult(
                session_id=handle.logical_sid,
                ok=True,
                assistant_text=outcome.assistant_text,
                stop_reason="watermark_stop",
                watermark_trigger=watermark_trigger,
                usage=latest_usage,
                denied_tool_attempts=list(outcome.denied_tool_attempts),
                tool_events=list(outcome.tool_events),
                duration_sec=dur,
            )

        db_diag = _inspect_agy_db_error_after(db_path, start_step_idx)
        if db_diag is not None:
            if db_diag["session_broken"] and self._store is not None:
                self._store.mark_broken(handle.logical_sid, reason=db_diag["error_code"])
            return UnifiedTurnResult(
                session_id=handle.logical_sid,
                ok=False,
                assistant_text=outcome.assistant_text,
                stop_reason=db_diag["stop_reason"],
                error_message=db_diag["message"],
                error_code=db_diag["error_code"],
                retryable=bool(db_diag["retryable"]),
                reset_at_iso=str(db_diag.get("reset_at_iso") or ""),
                session_broken=bool(db_diag["session_broken"]),
                usage=latest_usage,
                denied_tool_attempts=list(outcome.denied_tool_attempts),
                tool_events=list(outcome.tool_events),
                duration_sec=dur,
            )

        if outcome.stop_reason == "refusal":
            return UnifiedTurnResult(
                session_id=handle.logical_sid,
                ok=False,
                assistant_text=outcome.assistant_text,
                stop_reason="usage_limit",
                error_code="QUOTA_EXHAUSTED",
                error_message="Antigravity 返回 refusal（配额耗尽）",
                retryable=True,
                usage=latest_usage,
                denied_tool_attempts=list(outcome.denied_tool_attempts),
                tool_events=list(outcome.tool_events),
                duration_sec=dur,
            )

        if outcome.stop_reason == "timeout_cancelled":
            with self._lock:
                ctx["needs_restart_after_cancel"] = True

        if handle.trace_jsonl_path and not Path(handle.trace_jsonl_path).is_file():
            tp = self._transcript_path(clean_dir, handle.native_session_id)
            if tp.is_file():
                import_antigravity_transcript_to_trace(tp, handle.trace_jsonl_path, session_id=handle.logical_sid)

        return UnifiedTurnResult(
            session_id=handle.logical_sid,
            ok=outcome.ok,
            assistant_text=outcome.assistant_text,
            stop_reason="timeout" if outcome.stop_reason == "timeout_cancelled" else outcome.stop_reason,
            error_message=outcome.error_message,
            usage=latest_usage,
            denied_tool_attempts=list(outcome.denied_tool_attempts),
            tool_events=list(outcome.tool_events),
            duration_sec=dur,
        )

    def steer(self, handle: SessionHandle, message_text: str) -> bool:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            return False
        return ctx["acp"].steer(handle.logical_sid, message_text)

    def cancel(
        self,
        handle: SessionHandle,
        *,
        reason: str = "cancelled",
        wait_settled_sec: float = DEFAULT_CANCEL_SETTLE_SEC,
    ) -> None:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            return
        self._update_phase_file(ctx["phase_file"], {"stop_before_next_invocation": True, "stop_reason": reason})
        ctx["acp"].cancel_session(handle.logical_sid)
        with self._lock:
            ctx["needs_restart_after_cancel"] = True

    def set_readonly(self, handle: SessionHandle, readonly: bool, *, phase: str = "") -> None:
        with self._lock:
            ctx = self._live.get(handle.logical_sid)
        if not ctx:
            return
        handle.readonly = bool(readonly)
        view: RoleViewSpec = ctx["view"]
        eff_access = (
            LocalAccessLevel.NONE.value
            if view.local_access == LocalAccessLevel.NONE
            else (LocalAccessLevel.READONLY.value if readonly else LocalAccessLevel.WORKSPACE_RW.value)
        )
        self._update_phase_file(
            ctx["phase_file"],
            {
                "local_access": eff_access,
                "readonly": bool(eff_access != LocalAccessLevel.WORKSPACE_RW.value),
                "phase": str(phase or ""),
            },
        )
        ctx["acp"].set_session_readonly(handle.logical_sid, bool(eff_access != LocalAccessLevel.WORKSPACE_RW.value))
        # #47：切入只读态（37%/62%/85%）时，若上一轮遗留有未闭合后台命令，立即清理并标记下轮前重启 ACP+resume
        if bool(eff_access != LocalAccessLevel.WORKSPACE_RW.value) and ctx.get("has_dangling_tools"):
            try:
                ctx["acp"].cancel_session(handle.logical_sid)
            except Exception:
                pass
            with self._lock:
                ctx["needs_restart_after_cancel"] = True
                ctx["has_dangling_tools"] = False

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
        """G3 同 cwd 零 Protobuf 改写器深拷贝 `.db` 模拟本体只读 Fork（支持 S1/S2 两次独立 Fork）。"""
        src_clean = Path(parent_ref.clean_home_dir)
        native_sid = str(parent_ref.native_session_id or "").strip()
        src_conv_dir = src_clean / "antigravity-acp" / "conversations"
        src_db = src_conv_dir / f"{native_sid}.db"
        if not native_sid or not src_db.is_file():
            raise RuntimeError(f"AGY_FORK_FALLBACK_COLD_SESSION: 源会话数据库不存在 ({src_db})")

        eff_ws = str(workspace_root or parent_ref.workspace_root or parent_ref.cwd or new_cwd)
        dst_root = Path(clean_root or (Path(eff_ws) / ".greatwall_runtime" / "agy_forks" / new_logical_sid))
        dst_clean = dst_root / "clean_antigravity"
        dst_conv_dir = dst_clean / "antigravity-acp" / "conversations"
        dst_conv_dir.mkdir(parents=True, exist_ok=True)
        for suffix in (".db", ".db-wal", ".db-shm", ".meta"):
            sf = src_conv_dir / f"{native_sid}{suffix}"
            if sf.is_file():
                shutil.copy2(sf, dst_conv_dir / f"{native_sid}{suffix}")
        src_brain = src_clean / "antigravity-acp" / "brain" / native_sid
        dst_brain = dst_clean / "antigravity-acp" / "brain" / native_sid
        if src_brain.is_dir():
            shutil.copytree(src_brain, dst_brain, dirs_exist_ok=True)

        # 保持已封存原 parent_ref.cwd 不变（零 Protobuf 改写！），同时准确传入真实 workspace_root
        fork_ref = PersistedSessionRef(
            logical_sid=new_logical_sid,
            harness=self.harness_name,
            native_session_id=native_sid,
            cwd=parent_ref.cwd,
            role="conference_participant" if (conference_id or readonly) else (parent_ref.role or "explorer"),
            node_id=parent_ref.node_id,
            model=parent_ref.model,
            clean_home_dir=str(dst_clean),
            trace_jsonl_path=trace_jsonl_path,
            workspace_root=eff_ws,
            resumable=True,
            extra={"forked_from": native_sid, **({"conference_id": conference_id} if conference_id else {})},
        )
        return self.open_session(
            SessionSpec(
                logical_sid=new_logical_sid,
                role="conference_participant" if readonly else (parent_ref.role or "explorer"),
                cwd=parent_ref.cwd,
                workspace_root=eff_ws,
                mcp_url=new_mcp_url,
                model=parent_ref.model,
                system_prompt_md=extra_system_prompt,
                node_id=parent_ref.node_id,
                conference_id=conference_id,
                phase="CONFERENCE_FORK" if readonly else "NORMAL",
                readonly=bool(readonly),
                resume_ref=fork_ref,
                clean_root=str(dst_root),
                trace_jsonl_path=trace_jsonl_path,
            )
        )

    def close_session(self, handle: SessionHandle, *, archive: bool = False) -> None:
        with self._lock:
            ctx = self._live.pop(handle.logical_sid, None)
        if not ctx:
            return
        try:
            ctx["acp"].close_session(handle.logical_sid)
        except Exception:
            pass
        try:
            ctx["acp"].close()
        except Exception:
            pass
        if self._proc_reg is not None and ctx.get("proc_rec_id"):
            try:
                self._proc_reg.unregister(str(ctx["proc_rec_id"]))
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            sids = list(self._live.keys())
        for sid in sids:
            with self._lock:
                ctx = self._live.pop(sid, None)
            if ctx:
                try:
                    ctx["acp"].close()
                except Exception:
                    pass
