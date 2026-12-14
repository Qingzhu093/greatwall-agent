"""GreatWall v0.5 Outbox `runtime_effects` 快慢双泳道 60s 租约消费者（`daemon/effects_consumer.py`）。

1:1 忠实移植 `dsh_plugin/lib/runtime/effects_consumer.js`：
1. 快泳道（`FAST_KINDS` 随时消费）：`NOTIFY_CHIEF`、`CANCEL_NODE_SESSION`、`NOTIFY_POLICY_CHANGED`（在线走 `driver.steer()` 热注入！）、
   `WAKE_BLOCKED_BRANCH`、`SPAWN_PAIR`、`DELIVER_BRANCH_NOTE`、`DELIVER_HANDBACK_RECEIPT`；
2. 慢泳道（`SLOW_KINDS`）：控制类 `DRAIN_AND_STOP_NODE` 暂停态照常消费；重任务类 `REFRESH_ARCHIVE_MAP` / `RUN_TOPIC_SURVEY` /
   `RUN_WAVE_CONFERENCE` 在全局暂停态暂停领取；
3. 后台每 20s 续约 60s 租约，失败按 `15s * attempts` 退避重试，断电重启租约过期自动无损接管。
"""

from __future__ import annotations

import concurrent.futures
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from ..mcp_server.control_plane_dispatch import dispatch_control_call
from ..runtime.hardening import redact_sensitive_text
from .conference_runner import WaveConferenceRunner
from .explorer_runner import LiveExplorerRegistry
from .governance_runner import GovernanceRunner

FAST_KINDS: tuple[str, ...] = (
    "NOTIFY_CHIEF",
    "CANCEL_NODE_SESSION",
    "NOTIFY_POLICY_CHANGED",
    "WAKE_BLOCKED_BRANCH",
    "SPAWN_PAIR",
    "DELIVER_BRANCH_NOTE",
    "DELIVER_HANDBACK_RECEIPT",
)
SLOW_CONTROL_KINDS: tuple[str, ...] = ("DRAIN_AND_STOP_NODE",)
SLOW_HEAVY_KINDS: tuple[str, ...] = (
    "REFRESH_ARCHIVE_MAP",
    "RUN_TOPIC_SURVEY",
    "RUN_WAVE_CONFERENCE",
)


class OutboxEffectsConsumer:
    """事务后 Outbox `runtime_effects` 双泳道消费者。"""

    def __init__(
        self,
        *,
        workspace_root: str | Path,
        owner_instance_id: str,
        live_registry: LiveExplorerRegistry,
        governance: GovernanceRunner,
        conference: WaveConferenceRunner,
        on_chief_notify: Callable[[dict[str, Any]], None] | None = None,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self._ws = Path(workspace_root).resolve()
        self._owner = str(owner_instance_id)
        self._live = live_registry
        self._gov = governance
        self._conf = conference
        self._on_chief = on_chief_notify or (lambda _e: None)
        self._log = on_log or (lambda _m: None)
        self._inbox: list[dict[str, Any]] = []
        self._inbox_lock = threading.Lock()
        self._node_ctrl_locks: dict[str, threading.Lock] = {}
        self._meta_lock = threading.Lock()
        self._inflight_seqs: set[int] = set()
        self._heavy_pool = concurrent.futures.ThreadPoolExecutor(max_workers=3, thread_name_prefix="gw-eff")

    def _cp(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        res = dispatch_control_call(method, {"workspace_root": str(self._ws), **params})
        return res if isinstance(res, dict) else {"ok": False, "error": str(res)}

    def _node_lock(self, node_id: str) -> threading.Lock:
        with self._meta_lock:
            lk = self._node_ctrl_locks.get(node_id)
            if lk is None:
                lk = threading.Lock()
                self._node_ctrl_locks[node_id] = lk
            return lk

    def get_chief_inbox(self, *, limit: int = 20) -> list[dict[str, Any]]:
        with self._inbox_lock:
            return list(self._inbox[-limit:])

    def _claim(self, kinds: tuple[str, ...], limit: int = 8) -> list[dict[str, Any]]:
        res = self._cp(
            "control_plane/claim_runtime_effects",
            {
                "kinds": list(kinds),
                "lease_owner": self._owner,
                "owner_instance_id": self._owner,
                "lease_sec": 60,
                "limit": int(limit),
            },
        )
        data = res.get("data") if isinstance(res.get("data"), dict) else res
        items = (data or {}).get("effects") or (data or {}).get("items") or []
        return [e for e in items if isinstance(e, dict)]

    def _run_with_lease_renewal(self, effect: dict[str, Any], fn: Callable[[], None]) -> bool:
        eff_id = effect.get("effect_id") or effect.get("seq") or effect.get("id")
        seq = effect.get("seq")
        attempts = int(effect.get("attempts") or effect.get("claim_attempt") or 1)
        fence: dict[str, Any] = {}
        if effect.get("effect_key"):
            fence = {
                "effect_key": str(effect["effect_key"]),
                "target_generation": int(effect.get("target_generation") or 0),
                "claim_attempt": attempts,
            }
        done = threading.Event()

        def _renewer() -> None:
            while not done.wait(20.0):
                try:
                    self._cp(
                        "control_plane/renew_runtime_effect_lease",
                        {
                            "effect_id": eff_id,
                            "seq": seq,
                            "owner_instance_id": self._owner,
                            "lease_sec": 60,
                        },
                    )
                except Exception:
                    pass

        t = threading.Thread(target=_renewer, daemon=True)
        t.start()
        try:
            fn()
            self._cp(
                "control_plane/complete_runtime_effect",
                {
                    "effect_id": eff_id,
                    "seq": seq,
                    "owner_instance_id": self._owner,
                    "status": "DONE",
                    **fence,
                },
            )
            return True
        except Exception as exc:
            err_s = redact_sensitive_text(exc)[:400]
            self._log(f"[outbox] effect={eff_id} kind={effect.get('kind')} 失败: {err_s}")
            # 内核 complete_runtime_effect 重试状态必须为 PENDING（配合 retry_delay_sec > 0）而非非法 'RETRY'！
            should_retry = attempts < 3
            self._cp(
                "control_plane/complete_runtime_effect",
                {
                    "effect_id": eff_id,
                    "seq": seq,
                    "owner_instance_id": self._owner,
                    "status": "PENDING" if should_retry else "FAILED",
                    "last_error": err_s,
                    "retry_delay_sec": (15 * attempts) if should_retry else 0,
                    **fence,
                },
            )
            return False
        finally:
            done.set()
            t.join(timeout=1.0)
            if seq is not None:
                with self._meta_lock:
                    self._inflight_seqs.discard(int(seq))

    def _parse_payload(self, eff: dict[str, Any]) -> dict[str, Any]:
        raw = eff.get("payload") or eff.get("payload_json")
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str) and raw.strip():
            try:
                obj = json.loads(raw)
                return obj if isinstance(obj, dict) else {}
            except Exception:
                return {}
        return {}

    def _dispatch_effect(self, eff: dict[str, Any]) -> None:
        kind = str(eff.get("kind") or "").strip().upper()
        p = self._parse_payload(eff)
        # 严格优先读 runtime_effects.target_id（原内核权威目标 ID），杜绝落空或误全院广播！
        target_id = str(eff.get("target_id") or p.get("node_id") or eff.get("node_id") or "").strip()
        target_type = str(eff.get("target_type") or "").strip().upper()
        node_id = target_id if (not target_type or target_type == "NODE") else str(p.get("node_id") or "").strip()

        if kind == "NOTIFY_CHIEF":
            rec = {"time": time.time(), "kind": kind, "target_id": target_id, **p}
            with self._inbox_lock:
                self._inbox.append(rec)
                if len(self._inbox) > 100:
                    del self._inbox[:-100]
            self._on_chief(rec)
            return

        if kind == "CANCEL_NODE_SESSION":
            if node_id:
                with self._node_lock(node_id):
                    self._live.cancel_node(node_id, reason=str(p.get("reason") or kind))
            return

        if kind == "DRAIN_AND_STOP_NODE":
            if node_id:
                reason_s = str(p.get("reason") or "").strip()
                with self._node_lock(node_id):
                    # 温和退场严禁粗暴掐断在途回合：仅登记温和退场标记，让探索者在当前回合自然落袋后切只读遗嘱并封存
                    from ..mcp_server.tools_companion_handoff_helpers import _GENTLE_EXIT_PREFIXES

                    is_gentle = bool(reason_s) and any(reason_s.upper().startswith(px) for px in _GENTLE_EXIT_PREFIXES)
                    if is_gentle or not reason_s:
                        marked = self._live.request_gentle_drain(node_id, reason=reason_s or "DRAIN_AND_STOP_NODE")
                        self._log(f"[outbox] {kind} 温和退场登记 -> node={node_id} active={marked} reason={reason_s or 'DB_STATE'}")
                    else:
                        self._live.cancel_node(node_id, reason=reason_s)
            return

        if kind in ("DELIVER_BRANCH_NOTE", "DELIVER_HANDBACK_RECEIPT"):
            note_id = str(p.get("note_id") or eff.get("effect_key") or f"eff-{eff.get('seq') or int(time.time())}")
            note_md = str(p.get("note_md") or p.get("message") or p.get("message_md") or p.get("summary_md") or "").strip()
            if node_id and note_md:
                steered = self._live.steer_node(node_id, f"【系统热指令 · {kind}】\n{note_md}")
                if not steered:
                    # 节点当前离线：立即回退写入节点待读便签队列（绝不静默丢弃！）
                    qres = self._cp(
                        "control_plane/operator_queue_note",
                        {"node_id": node_id, "note": {"id": note_id, "note_md": note_md, "text": note_md}},
                    )
                    if not qres.get("ok"):
                        raise RuntimeError(f"离线便签入队失败 ({node_id}): {qres.get('error')}")
                self._log(f"[outbox] {kind} -> node={node_id} steer={steered}")
            return

        if kind == "NOTIFY_POLICY_CHANGED":
            spec_rev = p.get("new_spec_revision") or "?"
            qid_s = str(p.get("question_id") or "")
            summary = str(p.get("summary_md") or p.get("note_md") or p.get("message_md") or json.dumps(p, ensure_ascii=False))
            ruling_file = str(p.get("ruling_file") or "rulings/")
            notice = (
                f"[新公开裁决口径 v{spec_rev}] 人类已修订子题 {qid_s} 口径：{summary}（详见 {ruling_file}）。"
                "你当前在途思路仍可自然收尾，但若需达最新 FULL_GOAL 请对齐新口径。"
            )
            if node_id:
                steered = self._live.steer_node(node_id, notice)
                self._log(f"[outbox] {kind} -> node={node_id} steer={steered}")
            else:
                for nid in self._live.list_node_ids():
                    self._live.steer_node(nid, notice)
            return

        if kind in ("WAKE_BLOCKED_BRANCH", "SPAWN_PAIR", "RUN_WAVE_CONFERENCE"):
            # 主调度循环在下一 tick 从 schedule_snapshot / active_wave_conferences 统一带熔断派发，严禁在此阻塞或双跑
            self._log(f"[outbox] {kind} 已确认唤醒信号 (target={target_id})")
            return

        if kind in ("REFRESH_ARCHIVE_MAP", "RUN_TOPIC_SURVEY"):
            # 1:1 透传双路径综述全部参数（question_id / topic_slug / survey_kind / conference_id / request_id / focus_md / seed_entry_ids，清 #29）
            req_payload: dict[str, Any] = {
                **p,
                "question_id": str(p.get("question_id") or target_id or "Q1").strip(),
                "topic_slug": str(p.get("topic_slug") or "global_landscape").strip() or "global_landscape",
                "survey_kind": str(
                    p.get("survey_kind") or ("ON_DEMAND_TOPIC" if p.get("request_id") else "POST_CONFERENCE_SYNTHESIS")
                ).strip().upper(),
                "trigger_reason": str(p.get("trigger_reason") or p.get("reason") or "WAVE_ADJUDICATED"),
            }
            res = self._gov.run_topic_survey_chronicler(req_payload)
            if not res.get("ok"):
                raise RuntimeError(f"{kind} ({req_payload['question_id']}/{req_payload['topic_slug']}) 未完成 publish_topic_survey 验收")
            return

    def close(self) -> None:
        self._heavy_pool.shutdown(wait=False, cancel_futures=True)

    def pump_once(self, *, paused: bool = False) -> int:
        """执行一轮快+慢双泳道消费（重型 LLM 综述任务交异步线程池，绝不阻塞主循环）。"""
        handled = 0
        # 1. 快泳道：任何时候都消费
        for eff in self._claim(FAST_KINDS, limit=8):
            self._run_with_lease_renewal(eff, lambda e=eff: self._dispatch_effect(e))
            handled += 1
        # 2. 慢泳道控制类：暂停态也照常消费（确保人工接管 DRAIN_AND_STOP_NODE 不被阻塞）
        for eff in self._claim(SLOW_CONTROL_KINDS, limit=4):
            self._run_with_lease_renewal(eff, lambda e=eff: self._dispatch_effect(e))
            handled += 1
        # 3. 慢泳道重任务：全局暂停态暂不领取；领取后提交异步线程池执行，不阻塞主调度循环
        if not paused:
            for eff in self._claim(SLOW_HEAVY_KINDS, limit=2):
                seq_i = int(eff.get("seq") or 0)
                with self._meta_lock:
                    if seq_i and seq_i in self._inflight_seqs:
                        continue
                    if seq_i:
                        self._inflight_seqs.add(seq_i)
                self._heavy_pool.submit(self._run_with_lease_renewal, eff, lambda e=eff: self._dispatch_effect(e))
                handled += 1
        return handled
