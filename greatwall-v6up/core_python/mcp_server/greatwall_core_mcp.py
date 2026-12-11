"""GreatWall Agent v0.3 核心 stdio JSON-RPC 2.0 MCP 服务端入口（零第三方依赖）。

完整挂载 10 大角色共 47 个去重单一职责窄工具（单一契约源见 `tool_registry.py`）
+ Single-Writer 控制面内部原语（`control_plane_dispatch.py`）：
- 双线程池隔离派发（`fast_pool` 快路径 vs `compute_pool` 慢计算池）；
- 纯只读查询使用真正只读连接 `open_ro_connection` + `ro_consistent_tx` 一致快照；
- 支持标准 JSON-RPC `$/cancelRequest` 端到端真取消。
"""

from __future__ import annotations

import inspect
import json
import math
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    _PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
    if _PROJECT_ROOT not in sys.path:
        sys.path.insert(0, _PROJECT_ROOT)
    __package__ = "core_python.mcp_server"

from ..evaluators.isolated_runner import RequestCancelledError  # noqa: E402
from .control_plane_dispatch import dispatch_control_call, run_readonly_query  # noqa: E402
from .db_schema import (  # noqa: E402
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    FailClosedError,
    open_rw_connection,
    resolve_storage_paths,
)
from .tool_registry import (  # noqa: E402
    LONG_RUNNING_MCP_TOOLS,
    TOOL_DEFINITIONS,
    TOOL_SPEC_BY_NAME,
)
from .tools_chief import (  # noqa: E402
    tool_chief_get_overview_snapshot,
    tool_chief_preview_impact,
    tool_chief_propose_control_action,
    tool_chief_trace_entity,
)
from .tools_companion import (  # noqa: E402
    tool_get_companion_context,
    tool_record_reflection_and_unlock_pull,
    tool_save_spawn_guidance,
    tool_submit_node_handoff,
)
from .tools_explorer import (  # noqa: E402
    tool_get_library_entry,
    tool_get_library_overview,
    tool_handback_to_chief,
    tool_pull_lineage,
    tool_request_literature_survey,
    tool_run_isolated_eval,
)
from .tools_explorer_eval import tool_submit_holiday_bet  # noqa: E402
from .academic_search_engine import tool_query_academic_sources  # noqa: E402
from .tools_library_roles import (  # noqa: E402
    tool_export_stage3_final_delivery,
    tool_get_chronicler_snapshot,
    tool_get_conference_dossier,
    tool_get_survey_requests,
    tool_moderate_conference_round,
    tool_publish_external_literature_card,
    tool_read_chronicler_items,
    tool_read_conference_posts,
    tool_submit_conference_statement,
    tool_submit_conference_verdict,
)
from .tools_topic_surveys import (  # noqa: E402
    tool_publish_topic_survey,
    tool_request_topic_survey,
)
from .tools_operator import (  # noqa: E402
    tool_chief_operate,
    tool_chief_read,
    tool_chief_seed_branch,
    tool_chief_send_branch_note,
)
from .tools_verifier import (  # noqa: E402
    tool_get_blind_verify_sandbox,
    tool_get_triage_manuscript_and_peers,
    tool_submit_stage1_triage_decision,
    tool_submit_stage2_verify_verdict,
)
from .tools_works import (  # noqa: E402
    tool_get_works_engineering_queue,
    tool_recompute_stage_b_only,
    tool_register_question_instrument,
    tool_resolve_works_ticket,
    tool_submit_works_ticket,
    tool_upgrade_instrument_with_calibration,
)

SERVER_INFO = {"name": "greatwall-v6up-core", "version": "0.5.0"}
PROTOCOL_VERSION = "2024-11-05"

# 纯只读且无任何写库副作用的窄工具集合（Stage 1 零沙箱 get_triage_manuscript_and_peers 可走快池只读连接）
_PURE_READONLY_TOOLS: frozenset[str] = frozenset(
    {
        "chief_get_overview_snapshot",
        "chief_trace_entity",
        "chief_read",
        "chief_preview_impact",
        "get_library_overview",
        "get_companion_context",
        "get_survey_requests",
        "query_academic_sources",
        "get_chronicler_snapshot",
        "read_chronicler_items",
        "get_conference_dossier",
        "read_conference_posts",
        "get_triage_manuscript_and_peers",
        "get_works_engineering_queue",
    }
)

_COMPUTE_CONTROL_METHODS: frozenset[str] = frozenset(
    {
        "control_plane/recover_heavy_jobs",
        "control_plane/operator_finish_node_jobs",
        "control_plane/stage_blind_sandbox",
        "control_plane/cleanup_blind_sandbox",
    }
)

_TOOL_HANDLERS: dict[str, Any] = {
    # gw_chief (8)
    "chief_get_overview_snapshot": tool_chief_get_overview_snapshot,
    "chief_trace_entity": tool_chief_trace_entity,
    "chief_read": tool_chief_read,
    "chief_operate": tool_chief_operate,
    "chief_send_branch_note": tool_chief_send_branch_note,
    "chief_seed_branch": tool_chief_seed_branch,
    "chief_preview_impact": tool_chief_preview_impact,
    "chief_propose_control_action": tool_chief_propose_control_action,
    # explorer & 共享 Pull (8)
    "run_isolated_eval": tool_run_isolated_eval,
    "submit_holiday_bet": tool_submit_holiday_bet,
    "get_library_overview": tool_get_library_overview,
    "get_library_entry": tool_get_library_entry,
    "request_literature_survey": tool_request_literature_survey,
    "request_topic_survey": tool_request_topic_survey,
    "pull_lineage": tool_pull_lineage,
    "handback_to_chief": tool_handback_to_chief,
    # lineage_companion (5)
    "get_companion_context": tool_get_companion_context,
    "save_spawn_guidance": tool_save_spawn_guidance,
    "record_reflection_and_unlock_pull": tool_record_reflection_and_unlock_pull,
    "submit_node_handoff": tool_submit_node_handoff,
    "submit_conference_statement": tool_submit_conference_statement,
    # external_surveyor (3)
    "get_survey_requests": tool_get_survey_requests,
    "query_academic_sources": tool_query_academic_sources,
    "publish_external_literature_card": tool_publish_external_literature_card,
    # library_chronicler · 双路径专题综述与终稿 (4)
    "get_chronicler_snapshot": tool_get_chronicler_snapshot,
    "read_chronicler_items": tool_read_chronicler_items,
    "publish_topic_survey": tool_publish_topic_survey,
    "export_stage3_final_delivery": tool_export_stage3_final_delivery,
    # conference_chair · 四幕研讨会与分批读帖 (4)
    "get_conference_dossier": tool_get_conference_dossier,
    "read_conference_posts": tool_read_conference_posts,
    "moderate_conference_round": tool_moderate_conference_round,
    "submit_conference_verdict": tool_submit_conference_verdict,
    # 全院共享报修 (1)
    "submit_works_ticket": tool_submit_works_ticket,
    # library_verifier (4)
    "get_triage_manuscript_and_peers": tool_get_triage_manuscript_and_peers,
    "submit_stage1_triage_decision": tool_submit_stage1_triage_decision,
    "get_blind_verify_sandbox": tool_get_blind_verify_sandbox,
    "submit_stage2_verify_verdict": tool_submit_stage2_verify_verdict,
    # works_engineer (5)
    "get_works_engineering_queue": tool_get_works_engineering_queue,
    "register_question_instrument": tool_register_question_instrument,
    "upgrade_instrument_with_calibration": tool_upgrade_instrument_with_calibration,
    "recompute_stage_b_only": tool_recompute_stage_b_only,
    "resolve_works_ticket": tool_resolve_works_ticket,
}
# 由 tool_registry.py 自动派生 (handler, needs_workspace_root, accepts_cancel_event) 映射
_TOOL_REGISTRY: dict[str, tuple[Any, bool, bool]] = {
    name: (
        _TOOL_HANDLERS[name],
        bool(spec["needs_workspace_root"]),
        "cancel_event" in inspect.signature(_TOOL_HANDLERS[name]).parameters,
    )
    for name, spec in TOOL_SPEC_BY_NAME.items()
}


class CancelRegistry:
    """按 JSON-RPC 请求 ID 跟踪取消信号的线程安全注册表。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[Any, threading.Event] = {}
        self._early_cancelled: set[Any] = set()

    def register(self, req_id: Any) -> threading.Event:
        with self._lock:
            ev = threading.Event()
            if req_id in self._early_cancelled:
                self._early_cancelled.discard(req_id)
                ev.set()
            self._events[req_id] = ev
            return ev

    def cancel(self, req_id: Any) -> bool:
        with self._lock:
            ev = self._events.get(req_id)
            if ev is not None:
                ev.set()
                return True
            if len(self._early_cancelled) < 256:
                self._early_cancelled.add(req_id)
            return False

    def unregister(self, req_id: Any) -> None:
        with self._lock:
            self._events.pop(req_id, None)
            self._early_cancelled.discard(req_id)

    def cancel_all(self) -> None:
        with self._lock:
            for ev in self._events.values():
                ev.set()


def _coerce_value_by_schema(val: Any, schema: dict[str, Any] | None) -> Any:
    """温和按 JSON Schema 还原异构模型（如 StepFun / OpenAI-compat 网关）字符串化的标量与容器参数。"""
    if val is None or not isinstance(schema, dict):
        return val
    raw_type = schema.get("type")
    types = [raw_type] if isinstance(raw_type, str) else ([str(t) for t in raw_type] if isinstance(raw_type, list) else [])
    if "integer" in types and not isinstance(val, bool):
        if isinstance(val, str):
            s = val.strip()
            if s and (s.isdigit() or (s[0] in "+-" and s[1:].isdigit())):
                return int(s)
        elif isinstance(val, float) and math.isfinite(val) and val.is_integer():
            return int(val)
    elif "number" in types and not isinstance(val, bool):
        if isinstance(val, str):
            try:
                f = float(val.strip())
                if math.isfinite(f):
                    return f
            except ValueError:
                pass
    elif "boolean" in types:
        if isinstance(val, str):
            low = val.strip().lower()
            if low == "true":
                return True
            if low == "false":
                return False
    elif "object" in types:
        if isinstance(val, str):
            try:
                parsed = json.loads(val)
                if isinstance(parsed, dict):
                    val = parsed
            except Exception:
                pass
        if isinstance(val, dict):
            props = schema.get("properties")
            if isinstance(props, dict):
                return {k: _coerce_value_by_schema(v, props.get(k)) for k, v in val.items()}
    elif "array" in types:
        if isinstance(val, str):
            try:
                parsed = json.loads(val)
                if isinstance(parsed, list):
                    val = parsed
            except Exception:
                pass
        if isinstance(val, list):
            item_schema = schema.get("items")
            if isinstance(item_schema, dict):
                return [_coerce_value_by_schema(x, item_schema) for x in val]
    return val


def _coerce_args_by_schema(tool_name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
    spec = TOOL_SPEC_BY_NAME.get(tool_name)
    props = ((spec or {}).get("inputSchema") or {}).get("properties") if isinstance(spec, dict) else None
    if not isinstance(props, dict) or not props:
        return raw_args
    return {k: _coerce_value_by_schema(v, props.get(k)) for k, v in raw_args.items()}


def dispatch_tool_call(
    name: str,
    arguments: dict[str, Any] | None,
    *,
    workspace_root: str = "",
    caller_role: str = "",
    session_id: str = "",
    host_meta: dict[str, Any] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """统一执行全部窄工具入口：剥离模型伪造身份，注入可信宿主 _meta 并处理 FailClosedError 与取消信号。"""
    if cancel_event is not None and cancel_event.is_set():
        return FailClosedError(ERR_LOCKED, f"请求已取消 ({name})").to_dict()

    entry = _TOOL_REGISTRY.get(name)
    if entry is None:
        return FailClosedError(ERR_INVALID_INPUT, f"未知工具: {name!r}").to_dict()
    if arguments is not None and not isinstance(arguments, dict):
        return FailClosedError(ERR_INVALID_INPUT, "tool arguments 必须为 JSON 对象").to_dict()

    raw_args = dict(arguments or {})
    meta = raw_args.pop("_meta", None)
    if not isinstance(meta, dict):
        meta = {}

    for spoof_k in ("workspace_root", "caller_role", "role", "session_id", "caller_node_id", "human_rpc_id", "human_message", "session_epoch_id", "bound_node_id", "bound_review_id", "bound_conference_id", "_enforce_manual"):
        raw_args.pop(spoof_k, None)
    raw_args = _coerce_args_by_schema(name, raw_args)

    if host_meta is not None:
        meta = {}
    eff_ws = str(workspace_root or meta.get("workspace_root", "") or os.environ.get("GREATWALL_WORKSPACE_ROOT", "")).strip()
    eff_role = str(caller_role or meta.get("caller_role", "") or meta.get("role", "")).strip()
    eff_sid = str(session_id or meta.get("session_id", "")).strip()

    fn, needs_ws, accepts_cancel = entry
    conn = None
    try:
        base_kwargs: dict[str, Any] = {
            "caller_role": eff_role,
            "session_id": eff_sid,
            **raw_args,
        }
        if name in ("register_question_instrument", "upgrade_instrument_with_calibration"):
            base_kwargs["_enforce_manual"] = True
        if name in ("chief_operate", "chief_send_branch_note", "chief_seed_branch", "handback_to_chief"):
            base_kwargs["human_rpc_id"] = str((host_meta or {}).get("human_rpc_id") or "")
        if name == "handback_to_chief":
            base_kwargs["human_message"] = str((host_meta or {}).get("human_message") or "")
        if name == "read_conference_posts":
            base_kwargs["caller_node_id"] = str((host_meta or {}).get("bound_node_id") or "")
        if name in ("get_library_entry", "get_library_overview") and eff_role == "library_verifier":
            bound_rev = str((host_meta or {}).get("bound_review_id") or "").strip()
            if bound_rev:
                base_kwargs["review_id"] = bound_rev
        if name in ("get_library_overview", "get_library_entry", "pull_lineage") and eff_role in ("conference_chair", "lineage_companion"):
            bound_conf = str((host_meta or {}).get("bound_conference_id") or "").strip()
            if bound_conf and not str(base_kwargs.get("conference_id") or "").strip():
                base_kwargs["conference_id"] = bound_conf
        if accepts_cancel:
            base_kwargs["cancel_event"] = cancel_event

        if name in _PURE_READONLY_TOOLS:
            probe_paths = resolve_storage_paths(eff_ws, create_dirs=False)
            if probe_paths["db_path"].is_file():
                if needs_ws:
                    base_kwargs["workspace_root"] = eff_ws or str(probe_paths["data_dir"])
                try:
                    inspect.signature(fn).bind(conn=None, **base_kwargs)
                except TypeError as sig_exc:
                    return FailClosedError(ERR_INVALID_INPUT, f"参数签名不匹配 ({name}): {sig_exc}").to_dict()
                return run_readonly_query(probe_paths["db_path"], lambda ro_conn: fn(conn=ro_conn, **base_kwargs))

        paths = resolve_storage_paths(eff_ws)
        conn = open_rw_connection(paths["db_path"], init_schema=True)
        if host_meta is not None and name not in _PURE_READONLY_TOOLS:
            from .control_plane.operator_policy import epoch_id
            from .db.enums import ERR_STALE_EPOCH
            received = int(host_meta.get("session_epoch_id") or 1)
            if received != epoch_id(conn):
                raise FailClosedError(ERR_STALE_EPOCH, "此会话属于旧纪元，请打开当前纪元的会话")
        if needs_ws:
            base_kwargs["workspace_root"] = eff_ws or str(paths["data_dir"])
        try:
            inspect.signature(fn).bind(conn=conn, **base_kwargs)
        except TypeError as sig_exc:
            return FailClosedError(ERR_INVALID_INPUT, f"参数签名不匹配 ({name}): {sig_exc}").to_dict()
        return fn(conn=conn, **base_kwargs)
    except RequestCancelledError as exc:
        return FailClosedError(ERR_LOCKED, f"请求已取消 ({name}): {exc}").to_dict()
    except FailClosedError as exc:
        return exc.to_dict()
    except Exception as exc:
        return FailClosedError(ERR_INVALID_INPUT, f"执行异常 ({name}): {type(exc).__name__}: {exc}").to_dict()
    finally:
        if conn is not None:
            conn.close()


def _read_next_message(stdin_buf: Any) -> tuple[dict[str, Any] | None, str]:
    while True:
        raw_line = stdin_buf.readline()
        if not raw_line:
            return None, ""
        stripped = raw_line.strip()
        if not stripped:
            continue
        lower = stripped.lower()
        if lower.startswith(b"content-length:") or lower.startswith(b"content-type:"):
            content_length = 0
            header_line = stripped
            while True:
                if header_line.lower().startswith(b"content-length:"):
                    content_length = int(header_line.split(b":", 1)[1].strip().decode("ascii"))
                nxt = stdin_buf.readline()
                if not nxt or nxt in (b"\r\n", b"\n"):
                    break
                header_line = nxt.strip()
            body = stdin_buf.read(content_length)
            return json.loads(body.decode("utf-8")), "lsp"
        return json.loads(stripped.decode("utf-8")), "ndjson"


def _sanitize_lossless_json(obj: Any) -> Any:
    """将 IEEE 754 负零 (-0.0) 归一化为 +0.0，并将非有限浮点 (NaN/±Inf) 转为 None，防止 DSH 宿主报 value is not lossless JSON。"""
    if isinstance(obj, float):
        if not math.isfinite(obj):
            return None
        return 0.0 if obj == 0.0 else obj
    if isinstance(obj, dict):
        return {k: _sanitize_lossless_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_lossless_json(v) for v in obj]
    return obj


def _write_message(
    stdout_buf: Any,
    payload: dict[str, Any],
    framing_mode: str,
    write_lock: threading.Lock | None = None,
) -> None:
    encoded = json.dumps(_sanitize_lossless_json(payload), ensure_ascii=False, allow_nan=False).encode("utf-8")
    frame = (
        f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii") + encoded
        if framing_mode == "lsp"
        else encoded + b"\n"
    )
    if write_lock is not None:
        with write_lock:
            stdout_buf.write(frame)
            stdout_buf.flush()
    else:
        stdout_buf.write(frame)
        stdout_buf.flush()


def _is_compute_request(msg: dict[str, Any]) -> bool:
    method = str(msg.get("method", ""))
    if method == "tools/call":
        params = msg.get("params") or {}
        return str(params.get("name", "")) in LONG_RUNNING_MCP_TOOLS
    return method in _COMPUTE_CONTROL_METHODS


def handle_jsonrpc_message(
    msg: dict[str, Any],
    *,
    cancel_event: threading.Event | None = None,
    allow_control_plane: bool = True,
) -> dict[str, Any] | None:
    method = msg.get("method", "")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if method in ("notifications/initialized", "$/cancelRequest") or msg_id is None:
        return None
    if cancel_event is not None and cancel_event.is_set():
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32800, "message": f"Request cancelled before execution: {method}"},
        }
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOL_DEFINITIONS}}
    if method == "tools/call":
        t_name = str(params.get("name", ""))
        t_args = params.get("arguments", {})
        top_meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        res = dispatch_tool_call(
            t_name,
            t_args,
            workspace_root=str(top_meta.get("workspace_root", "") or ""),
            caller_role=str(top_meta.get("caller_role", "") or top_meta.get("role", "") or ""),
            session_id=str(top_meta.get("session_id", "") or ""),
            host_meta=top_meta,
            cancel_event=cancel_event,
        )
        clean_res = _sanitize_lossless_json(res)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(clean_res, ensure_ascii=False, allow_nan=False)}],
                "isError": not bool(clean_res.get("ok", False)),
            },
        }
    if isinstance(method, str) and method.startswith("control_plane/"):
        if not allow_control_plane:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Control plane method disabled in llm-only mode: {method}"},
            }
        res = dispatch_control_call(method, params, cancel_event=cancel_event)
        return {"jsonrpc": "2.0", "id": msg_id, "result": res}
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(
    *,
    fast_workers: int | None = None,
    compute_workers: int | None = None,
) -> int:
    stdin_buf = sys.stdin.buffer
    stdout_buf = sys.stdout.buffer
    stdout_lock = threading.Lock()
    cancel_registry = CancelRegistry()

    eff_fast = max(2, int(fast_workers or os.environ.get("GREATWALL_FAST_WORKERS", "4") or 4))
    eff_compute = max(2, int(compute_workers or os.environ.get("GREATWALL_COMPUTE_WORKERS", "6") or 6))

    fast_pool = ThreadPoolExecutor(max_workers=eff_fast, thread_name_prefix="gw-fast")
    compute_pool = ThreadPoolExecutor(max_workers=eff_compute, thread_name_prefix="gw-compute")

    def _run_and_reply(req_msg: dict[str, Any], req_framing: str, req_id: Any, ev: threading.Event) -> None:
        try:
            resp = handle_jsonrpc_message(req_msg, cancel_event=ev)
            if resp is not None:
                _write_message(stdout_buf, resp, req_framing or "ndjson", stdout_lock)
        except Exception as exc:
            if req_id is not None:
                _write_message(
                    stdout_buf,
                    {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32603, "message": f"Internal error: {exc}"}},
                    req_framing or "ndjson",
                    stdout_lock,
                )
        finally:
            if req_id is not None:
                cancel_registry.unregister(req_id)

    try:
        while True:
            try:
                msg, framing = _read_next_message(stdin_buf)
            except Exception as exc:
                _write_message(
                    stdout_buf,
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                    "ndjson",
                    stdout_lock,
                )
                continue
            if msg is None:
                return 0

            method = msg.get("method", "")
            if method == "$/cancelRequest":
                target_id = (msg.get("params") or {}).get("id")
                if target_id is not None:
                    cancel_registry.cancel(target_id)
                continue

            msg_id = msg.get("id")
            if method == "notifications/initialized" or msg_id is None:
                continue

            if method in ("initialize", "ping", "tools/list"):
                resp = handle_jsonrpc_message(msg)
                if resp is not None:
                    _write_message(stdout_buf, resp, framing or "ndjson", stdout_lock)
                continue

            ev = cancel_registry.register(msg_id)
            pool = compute_pool if _is_compute_request(msg) else fast_pool
            pool.submit(_run_and_reply, msg, framing, msg_id, ev)
    finally:
        cancel_registry.cancel_all()
        fast_pool.shutdown(wait=True, cancel_futures=True)
        compute_pool.shutdown(wait=True, cancel_futures=True)


if __name__ == "__main__":
    raise SystemExit(serve_stdio())