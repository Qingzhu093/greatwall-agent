"""GreatWall v0.5 跨进程/跨重启持久会话映射账本（`runtime/session_store.py` · M-10）。

职责：
1. 原子落盘 `logical_sid -> PersistedSessionRef`，持久化保存 `(harness, native_session_id, cwd, model, clean_home_dir, resumable, broken)`；
2. 同时支持按 `node_id` 反查该探索节点的最新会话引用，支撑封存数小时且宿主机重启后的 Wave S1/S2 双场海报会原生/模拟本体 Fork；
3. 零 SQLite 新表、线程安全、Windows 抗锁重试原子写入。
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from .hardening import atomic_write_text_retry
from .contracts import PersistedSessionRef


class RuntimeSessionStore:
    """线程安全、零 SQLite 新表的跨重启持久会话定位账本。"""

    def __init__(self, store_path: str | Path) -> None:
        self._path = Path(store_path)
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        return self._path

    def _load_unlocked(self) -> dict[str, dict[str, Any]]:
        if not self._path.is_file():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("sessions"), dict):
                return raw["sessions"]
        except Exception:
            pass
        return {}

    def _save_unlocked(self, sessions: dict[str, dict[str, Any]]) -> None:
        payload = {
            "schema_version": "0.5.0",
            "updated_at": int(time.time()),
            "sessions": sessions,
        }
        atomic_write_text_retry(self._path, json.dumps(payload, ensure_ascii=False, indent=2))

    def upsert(self, ref: PersistedSessionRef) -> PersistedSessionRef:
        if not ref.logical_sid:
            raise ValueError("PersistedSessionRef.logical_sid 不能为空")
        rec = ref.to_dict()
        rec["updated_at"] = int(time.time())
        with self._lock:
            sessions = self._load_unlocked()
            sessions[ref.logical_sid] = rec
            self._save_unlocked(sessions)
        return ref

    def mark_resumable(self, logical_sid: str, *, native_session_id: str = "") -> PersistedSessionRef | None:
        """M-22：确认首 Turn 被 Provider 受理落盘后才标记为可安全 resume/fork。"""
        with self._lock:
            sessions = self._load_unlocked()
            rec = sessions.get(str(logical_sid))
            if not isinstance(rec, dict):
                return None
            rec["resumable"] = True
            if native_session_id:
                rec["native_session_id"] = str(native_session_id)
            rec["updated_at"] = int(time.time())
            self._save_unlocked(sessions)
            return PersistedSessionRef.from_dict(rec)

    def mark_broken(self, logical_sid: str, *, reason: str = "") -> PersistedSessionRef | None:
        """M-17/M-22：遇 INVALID_THINKING_SIGNATURE / invalid_encrypted_content 标记会话永久损坏。"""
        with self._lock:
            sessions = self._load_unlocked()
            rec = sessions.get(str(logical_sid))
            if not isinstance(rec, dict):
                return None
            rec["broken"] = True
            rec["resumable"] = False
            extra = dict(rec.get("extra") or {})
            if reason:
                extra["broken_reason"] = str(reason)[:240]
            rec["extra"] = extra
            rec["updated_at"] = int(time.time())
            self._save_unlocked(sessions)
            return PersistedSessionRef.from_dict(rec)

    def get(self, logical_sid: str) -> PersistedSessionRef | None:
        with self._lock:
            rec = self._load_unlocked().get(str(logical_sid))
            if not isinstance(rec, dict):
                return None
            return PersistedSessionRef.from_dict(rec)

    def find_latest_for_node(
        self,
        node_id: str,
        *,
        role: str = "explorer",
        exclude_conference_forks: bool = True,
    ) -> PersistedSessionRef | None:
        """按 node_id 与 role 反查最新持久化会话引用（海报会 Fork 首选入口，默认排除会议临时分叉会话）。"""
        want_node = str(node_id or "").strip()
        want_role = str(role or "").strip()
        if not want_node:
            return None
        with self._lock:
            sessions = self._load_unlocked()
            matched: list[tuple[int, dict[str, Any]]] = []
            for rec in sessions.values():
                if not isinstance(rec, dict):
                    continue
                if str(rec.get("node_id") or "").strip() != want_node:
                    continue
                if exclude_conference_forks:
                    lsid = str(rec.get("logical_sid") or "").strip()
                    extra = rec.get("extra") if isinstance(rec.get("extra"), dict) else {}
                    if lsid.startswith("conf_") or bool(extra.get("conference_id")) or str(extra.get("logical_role") or "") == "conference_participant":
                        continue
                if want_role and str(rec.get("role") or "").strip() != want_role:
                    continue
                matched.append((int(rec.get("updated_at") or 0), rec))
            if not matched:
                return None
            matched.sort(key=lambda pair: pair[0], reverse=True)
            return PersistedSessionRef.from_dict(matched[0][1])

    def list_all(self) -> list[PersistedSessionRef]:
        with self._lock:
            return [
                PersistedSessionRef.from_dict(rec)
                for rec in self._load_unlocked().values()
                if isinstance(rec, dict)
            ]

    def delete(self, logical_sid: str) -> bool:
        with self._lock:
            sessions = self._load_unlocked()
            if str(logical_sid) not in sessions:
                return False
            sessions.pop(str(logical_sid), None)
            self._save_unlocked(sessions)
            return True
