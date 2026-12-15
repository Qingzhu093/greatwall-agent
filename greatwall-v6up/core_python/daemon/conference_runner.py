"""GreatWall v0.5 宏观双场无主席海报会与三席算力制衡局执行引擎（`daemon/conference_runner.py`）。

1:1 零缩水还原原版 `dsh_plugin/lib/orchestrator/wave_poster_runner.js` 与 `wave_poster_prompts.js`：
1. 单幕推进 + 每幕重读权威 DB 快照（清 #34），绝不拿着陈旧内存 snapshot 盲跑后续幕次；
2. 零/单末端冷启动直入 `ADJUDICATING`（清 #32），彻底删除空席位提前返回失败的死锁；
3. 严苛 `turn_signals` 真实工具落盘验收（清 #33），彻底废除 `if posted or res.ok:` 与 `ok: verdict_ok or res.ok` 假成功放水；
4. 一线封存探索者 Fork 保持原 `worktree_abs_path`（清 #13, #31），兑现 Antigravity G3 零 Protobuf 改写双次无损本体只读 Fork；
5. R1 仅对外聘客座学者施加原版 900s 长尾宽裕推进护栏（`ADVISOR_R1_GRACE_WAIT_SEC`），一线探索者仅受全院统一 420s 静止看门狗约束（清 #34）；
6. R2 每席按确定性 SHA-256 种子随机洗牌去光环 + 实时 `r2_visit_counts` 拥挤度分流（清 #8）；R3 定向回读 `incoming_r2_nos / visited_booth_r2_nos` + 夜科学/OPEN 池体检（清 #9）；
7. `SESSION1_MINUTES` 还原 `library_chronicler` 同会话两步调用 `publish_topic_survey`（`wave_<W>_session1_memo` → ~750 字 `wave_<W>_session1_brief`），由内核原子切入第二场（清 #10）；
8. `PORTFOLIO_COUNCIL` 两席旁观建议官真并发背靠背执行 + 异构模型顺位错开，经 `RoleViewSpec` 保证与 `ADJUDICATING` 物理工具互斥（清 #11, #12, #35）。
"""

from __future__ import annotations

import concurrent.futures
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable

from ..mcp_server.control_plane.shared_policies import (
    ConferencePolicy,
    DEFAULT_CONFERENCE_POLICY,
    ModelCandidate,
)
from ..mcp_server.control_plane_dispatch import dispatch_control_call
from ..mcp_server.db_schema import resolve_storage_paths
from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from ..runtime.contracts import resolve_role_view
from ..runtime.hardening import redact_sensitive_text
from ..runtime.liveness import (
    ADVISOR_R1_GRACE_WAIT_SEC,
    DEFAULT_IDLE_TIMEOUT_SEC,
    TurnLivenessPolicy,
)
from .conference_prompts import (
    build_portfolio_adjudicator_message,
    build_portfolio_advisor_message,
    build_poster_r1_message,
    build_poster_r2_message,
    build_poster_r3_message,
    build_session1_memo_chronicler_prompt,
    build_session2_brief_chronicler_prompt,
)
from .driver_router import MultiHarnessRouter, load_role_prompt_md
from .governance_runner import GovernanceRunner

EXECUTABLE_CONFERENCE_STATUSES: frozenset[str] = frozenset(
    {
        "SESSION1_R1_POSTERS",
        "SESSION1_R2_VISITING",
        "SESSION1_R3_CHECKOUT",
        "SESSION1_MINUTES",
        "SESSION2_R1_POSTERS",
        "SESSION2_R2_VISITING",
        "SESSION2_R3_CHECKOUT",
        "PORTFOLIO_COUNCIL",
        "ADJUDICATING",
    }
)


class WaveConferenceRunner:
    """宏观大外环：双场无主席海报会（单幕权威推进 + S1/S2 独立本体 Fork）+ 三席算力制衡局。"""

    def __init__(
        self,
        *,
        workspace_root: str | Path,
        router: MultiHarnessRouter,
        gateway: SessionMcpGateway,
        governance: GovernanceRunner,
        policy: ConferencePolicy = DEFAULT_CONFERENCE_POLICY,
        idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC,
        stop_event: threading.Event | None = None,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self._ws = Path(workspace_root).resolve()
        self._router = router
        self._gw = gateway
        self._gov = governance
        self._policy = policy
        self._liveness = TurnLivenessPolicy(idle_timeout_sec=float(idle_timeout_sec or DEFAULT_IDLE_TIMEOUT_SEC))
        self._stop_ev = stop_event
        self._log = on_log or (lambda _m: None)

    def _is_stopping(self) -> bool:
        return bool(self._stop_ev is not None and self._stop_ev.is_set())

    def _cp(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        res = dispatch_control_call(method, {"workspace_root": str(self._ws), **params})
        return res if isinstance(res, dict) else {"ok": False, "error": str(res)}

    def _stage_conf_sandbox(self, conference_id: str) -> Path:
        staged = self._cp("control_plane/stage_conference_sandbox", {"conference_id": conference_id})
        sdata = staged.get("data") if isinstance(staged.get("data"), dict) else {}
        sb_raw = str(sdata.get("sandbox_abs_path") or sdata.get("sandbox_dir") or "").strip()
        p = Path(sb_raw) if sb_raw and Path(sb_raw).is_dir() else (self._ws / ".greatwall_runtime" / "neutral_cwd")
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _read_conference_row(self, conference_id: str) -> dict[str, Any]:
        """只读拉取 `wave_conferences` 最新权威行（含 `status / board_state_json / participant_nodes_json / agenda_json`）。"""
        db_path = Path(resolve_storage_paths(str(self._ws), create_dirs=False)["db_path"])
        if not db_path.is_file():
            return {}
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT * FROM wave_conferences WHERE conference_id = ?", (conference_id,)
            ).fetchone()
            return dict(row) if row else {}
        except Exception:
            return {}
        finally:
            conn.close()

    def _read_board_state(self, conference_id: str) -> dict[str, Any]:
        row = self._read_conference_row(conference_id)
        raw = row.get("board_state_json")
        if isinstance(raw, str) and raw.strip():
            try:
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}
        return {}

    def _resolve_node_worktree(self, seat: dict[str, Any]) -> str:
        """解析封存探索者原工作树路径（优先 seat 字段，回退只读查 lineage_nodes）。"""
        for k in ("worktree_abs_path", "worktree_path"):
            v = str(seat.get(k) or "").strip()
            if v and Path(v).is_dir():
                return v
        nid = str(seat.get("node_id") or "").strip()
        if not nid:
            return ""
        db_path = Path(resolve_storage_paths(str(self._ws), create_dirs=False)["db_path"])
        if db_path.is_file():
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute("SELECT worktree_abs_path FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
                if row and row["worktree_abs_path"]:
                    p = Path(str(row["worktree_abs_path"]))
                    if not p.is_absolute():
                        p = self._ws / p
                    if p.is_dir():
                        return str(p)
            except Exception:
                pass
            finally:
                conn.close()
        cand = self._ws / "worktrees" / nid
        return str(cand) if cand.is_dir() else ""

    @staticmethod
    def _parse_json_obj(raw: Any, default: Any) -> Any:
        if isinstance(raw, type(default)):
            return raw
        if isinstance(raw, str) and raw.strip():
            try:
                val = json.loads(raw)
                if isinstance(val, type(default)):
                    return val
            except Exception:
                pass
        return default

    @staticmethod
    def _extract_posts(conf: dict[str, Any], board_st: dict[str, Any]) -> list[dict[str, Any]]:
        for src in (board_st.get("posts"), conf.get("posts"), conf.get("ledger")):
            if isinstance(src, list) and src:
                return [p for p in src if isinstance(p, dict)]
        return []

    @staticmethod
    def _posts_in_round(posts: list[dict[str, Any]], round_no: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for p in posts:
            try:
                rno = int(p.get("round") or p.get("round_no") or 0)
            except Exception:
                rno = 0
            if rno == int(round_no):
                out.append(p)
        return out

    @staticmethod
    def _spoken_in_round(posts: list[dict[str, Any]], round_no: int) -> set[str]:
        return {
            str(p.get("node_id") or "").strip()
            for p in WaveConferenceRunner._posts_in_round(posts, round_no)
            if str(p.get("node_id") or "").strip()
        }

    def _build_roster(self, conf: dict[str, Any], board_st: dict[str, Any], session_no: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        raw_parts = conf.get("seats") or conf.get("participants")
        if not raw_parts:
            raw_parts = self._parse_json_obj(conf.get("participant_nodes_json"), [])
        frontiers: list[dict[str, Any]] = []
        seen: set[str] = set()
        for p in raw_parts or []:
            if isinstance(p, dict) and p.get("node_id"):
                nid = str(p["node_id"])
                if nid in seen:
                    continue
                seen.add(nid)
                is_adv = bool(p.get("is_external_advisor") or p.get("isAdvisor")) or nid.startswith("advisor_")
                frontiers.append({**p, "node_id": nid, "is_advisor": is_adv})

        advisors: list[dict[str, Any]] = []
        for idx, a in enumerate(board_st.get("academic_advisors") or []):
            if isinstance(a, dict) and a.get("node_id"):
                nid = str(a["node_id"])
                if nid in seen:
                    continue
                seen.add(nid)
                advisors.append({**a, "node_id": nid, "is_advisor": True, "advisor_index": idx})

        # 补标 advisor_index 供异构错峰选模
        adv_idx = 0
        all_seats: list[dict[str, Any]] = []
        for s in frontiers + advisors:
            if s.get("is_advisor"):
                s = {**s, "advisor_index": int(s.get("advisor_index", adv_idx))}
                adv_idx += 1
            all_seats.append(s)

        absent_key = "session1_absent_nodes" if session_no == 1 else "session2_absent_nodes"
        absent_set = {str(x) for x in (board_st.get(absent_key) or [])}
        present = [s for s in all_seats if s["node_id"] not in absent_set]
        return all_seats, present

    def _pick_distinct_candidate(
        self,
        distinct_pool: list[ModelCandidate],
        seat_idx: int,
    ) -> ModelCandidate | None:
        if len(distinct_pool) < 2:
            return None
        return distinct_pool[seat_idx % len(distinct_pool)]

    def _open_or_resume_seat(
        self,
        *,
        cid: str,
        qid: str,
        session_no: int,
        seat: dict[str, Any],
        chair_sandbox: Path,
        distinct_pool: list[ModelCandidate],
        attempt: int = 0,
    ) -> tuple[Any, Any, str]:
        """每场单席按确定性 `logical_sid` 开启或复用会话（R1→R2→R3 保 KV Cache）；一线探索者保持原 worktree_abs_path 只读 Fork。"""
        nid = str(seat["node_id"])
        is_advisor = bool(seat.get("is_advisor"))
        if is_advisor:
            base_sid = f"conf_{cid}_s{session_no}_{nid}"
            logical_sid = f"{base_sid}_clean{attempt}" if attempt > 0 else base_sid
            resume_ref = None if attempt > 0 else self._router.get_resumable_ref(logical_sid, skip_if_cooling=True)
            cand = self._pick_distinct_candidate(distinct_pool, int(seat.get("advisor_index", 0)))
            view = resolve_role_view("conference_advisor", phase="CONFERENCE_FORK")
            drv, handle, _ = self._router.open_role_session(
                logical_sid=logical_sid,
                role="conference_advisor",
                prompt_variant="conference_advisor",
                cwd=chair_sandbox,
                seed_key=f"{cid}:s{session_no}:{nid}",
                node_id=nid,
                conference_id=cid,
                question_id=qid,
                phase="CONFERENCE_FORK",
                view=view,
                explicit_candidate=cand if resume_ref is None else None,
                resume_ref=resume_ref,
            )
            return drv, handle, f"EXTERNAL_ADVISOR:{handle.harness}"

        logical_sid = f"conf_{cid}_s{session_no}_{nid}"
        wt_path = self._resolve_node_worktree(seat)
        conf_root = Path(resolve_storage_paths(str(self._ws))["conference_sandboxes_dir"])
        fallback_sb = conf_root / cid / f"s{session_no}_{nid}"
        fallback_sb.mkdir(parents=True, exist_ok=True)

        # 若本场 R1 已 Fork 并落盘且模型健康，R2/R3 直接 resume 该场临时会话保 KV Cache；若原模型冷却则走健康降级
        existing_ref = self._router.get_resumable_ref(logical_sid, skip_if_cooling=True)
        if existing_ref is not None:
            view = resolve_role_view("conference_participant", phase="CONFERENCE_FORK")
            try:
                drv, handle, _ = self._router.open_role_session(
                    logical_sid=logical_sid,
                    role="conference_participant",
                    prompt_variant="conference_participant",
                    cwd=wt_path or fallback_sb,
                    seed_key=f"{cid}:s{session_no}:{nid}",
                    node_id=nid,
                    conference_id=cid,
                    question_id=qid,
                    phase="CONFERENCE_FORK",
                    view=view,
                    resume_ref=existing_ref,
                )
                return drv, handle, f"RESUMED_FORK:{handle.harness}"
            except Exception:
                pass

        part_charter = load_role_prompt_md("conference_participant")
        drv, handle, _, fork_mode = self._router.fork_explorer_for_conference(
            node_id=nid,
            conference_id=cid,
            session_num=session_no,
            seat_sandbox_dir=fallback_sb,
            worktree_abs_path=wt_path or None,
            extra_system_prompt=part_charter,
        )
        return drv, handle, fork_mode

    def _run_seat_single_beat(
        self,
        *,
        cid: str,
        qid: str,
        session_no: int,
        seat: dict[str, Any],
        round_label: str,
        prompt_text: str,
        chair_sandbox: Path,
        distinct_pool: list[ModelCandidate],
        liveness: TurnLivenessPolicy,
        archive_on_complete: bool = False,
    ) -> dict[str, Any]:
        """执行单席一拍发言：严格通过 `turn_signals` 验收 `submit_conference_statement` 成功落盘（清 #33）。"""
        nid = str(seat["node_id"])
        is_advisor = bool(seat.get("is_advisor"))
        last_err = ""
        fork_mode = ""
        max_attempts = max(1, int(self._policy.max_seat_retries) + 1)

        for attempt in range(max_attempts):
            if self._is_stopping():
                return {"ok": False, "posted": False, "timed_out": False, "node_id": nid, "round": round_label, "fork_mode": fork_mode, "error": "daemon_shutdown"}
            drv = None
            handle = None
            try:
                drv, handle, fork_mode = self._open_or_resume_seat(
                    cid=cid,
                    qid=qid,
                    session_no=session_no,
                    seat=seat,
                    chair_sandbox=chair_sandbox,
                    distinct_pool=distinct_pool,
                    attempt=attempt if is_advisor else 0,
                )
                self._gw.drain_turn_signals(handle.logical_sid)
                eff_prompt = prompt_text
                # 真只读 Fork 复用已封存探索者原会话时，部分 Harness 不支持运行期改写原系统提示词；
                # 仅在 R1 首轮前一次性挂载 conference_participant.md 参会宪章（R2/R3 复用会话不重复，守护 KV Cache）。
                if (
                    not is_advisor
                    and round_label.endswith("_R1")
                    and fork_mode.startswith("NATIVE_OR_CLONE_FORK:")
                ):
                    part_charter = load_role_prompt_md("conference_participant")
                    if part_charter and part_charter not in eff_prompt:
                        eff_prompt = f"### 学术海报研讨会指南（只读分叉席位）\n{part_charter}\n\n---\n\n{eff_prompt}"
                res = drv.run_turn(handle, eff_prompt, liveness=liveness)
                sigs = self._gw.drain_turn_signals(handle.logical_sid)
                posted = any(s.get("tool") == "submit_conference_statement" and s.get("ok") for s in sigs)
                if not posted and res.ok and not self._is_stopping():
                    drv.run_turn(
                        handle,
                        "当前还未收到成功的 `submit_conference_statement` 提交回执，请确认 `round_no` 与 `speech_act` 后调用该工具完成本轮发言落库。",
                        liveness=liveness,
                    )
                    sigs2 = self._gw.drain_turn_signals(handle.logical_sid)
                    posted = any(s.get("tool") == "submit_conference_statement" and s.get("ok") for s in sigs2)
                if posted:
                    return {
                        "ok": True,
                        "posted": True,
                        "node_id": nid,
                        "round": round_label,
                        "harness": handle.harness,
                        "fork_mode": fork_mode,
                        "reply": (res.assistant_text or "")[:500],
                    }
                last_err = res.error_message or res.stop_reason or "statement_not_submitted"
                # 明确触发外聘客座 R1 软截止超时则不再重试（兼容各驱动 stop_reason / error_code 口径）
                if res.stop_reason in ("timeout_cancelled", "soft_deadline") or str(res.error_code or "").upper() == "SOFT_DEADLINE":
                    return {
                        "ok": False,
                        "posted": False,
                        "timed_out": True,
                        "node_id": nid,
                        "round": round_label,
                        "fork_mode": fork_mode,
                        "error": last_err,
                    }
            except Exception as exc:
                last_err = redact_sensitive_text(exc)
            finally:
                if drv is not None and handle is not None:
                    try:
                        self._router.close_role_session(drv, handle, archive=archive_on_complete)
                    except Exception:
                        pass
            if attempt + 1 < max_attempts:
                if self._is_stopping():
                    break
                time.sleep(float(self._policy.transient_fast_retry_delay_sec))

        return {
            "ok": False,
            "posted": False,
            "timed_out": False,
            "node_id": nid,
            "round": round_label,
            "fork_mode": fork_mode,
            "error": last_err,
        }

    def advance_conference(self, conf: dict[str, Any]) -> dict[str, Any]:
        """单幕权威推进双场无主席海报会 / 三席算力局（每幕先从 DB 重读权威快照，清 #32/#33/#34）。"""
        cid = str(conf.get("conference_id") or "").strip()
        if not cid:
            return {"ok": False, "advanced": False, "conference_id": "", "error": "缺少 conference_id"}

        # 优先重读 DB 最新权威行，确保不拿着陈旧内存快照推进（无 DB 时回退入参供离线单测兼容）
        db_row = self._read_conference_row(cid)
        eff_conf = {**conf, **db_row} if db_row else dict(conf)
        qid = str(eff_conf.get("question_id") or "Q1")
        wave_no = int(eff_conf.get("wave_no") or 1)
        status = str(eff_conf.get("status") or "SESSION1_R1_POSTERS").strip().upper()

        if status not in EXECUTABLE_CONFERENCE_STATUSES:
            self._log(f"[conference:{cid}] 状态 {status} 非可执行海报会阶段，安全跳过")
            return {"ok": True, "skipped": True, "advanced": False, "conference_id": cid, "status": status}

        board_st = self._parse_json_obj(eff_conf.get("board_state") or eff_conf.get("board_state_json"), {})
        agenda = self._parse_json_obj(eff_conf.get("agenda") or eff_conf.get("agenda_json"), {})
        posts = self._extract_posts(eff_conf, board_st)
        human_agenda = str(agenda.get("human_agenda_md") or eff_conf.get("human_agenda_md") or "").strip()
        open_questions = [str(q) for q in (agenda.get("questions") or []) if str(q or "").strip()]
        s1_memo_md = str(board_st.get("session1_memo_md") or board_st.get("session1_minutes_md") or "").strip()
        s2_brief_md = str(board_st.get("session2_brief_md") or board_st.get("session1_minutes_md") or "").strip()

        # ====================================================================
        # 1. SESSION{1|2}_R1_POSTERS：全并发背靠背张贴海报
        #    仅对外聘客座学者保留原版 900s 宽裕护栏；一线探索者仅受 420s 静止看门狗约束（清 #34）
        # ====================================================================
        if status in ("SESSION1_R1_POSTERS", "SESSION2_R1_POSTERS"):
            session_no = 1 if status == "SESSION1_R1_POSTERS" else 2
            round_no = 1 if session_no == 1 else 4
            roster, _ = self._build_roster(eff_conf, board_st, session_no)
            if not roster:
                return {"ok": False, "advanced": False, "conference_id": cid, "status": status, "error": "R1 参会席位列表为空"}
            spoken = self._spoken_in_round(posts, round_no)
            pending = [s for s in roster if s["node_id"] not in spoken]
            if not pending:
                return {"ok": True, "advanced": True, "conference_id": cid, "status": status, "results": []}

            chair_sb = self._stage_conf_sandbox(cid)
            distinct_pool = self._router.get_distinct_model_pool(qid)
            advisor_wait_sec = max(60.0, float(self._policy.r1_hard_wait_sec or ADVISOR_R1_GRACE_WAIT_SEC))
            self._log(f"[conference:{cid}] 进入 S{session_no}_R1 (round={round_no})，待发 {len(pending)}/{len(roster)}")

            r1_results: list[dict[str, Any]] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(pending)))) as pool:
                futs = []
                for seat in pending:
                    is_adv = bool(seat.get("is_advisor"))
                    seat_liveness = (
                        TurnLivenessPolicy(
                            idle_timeout_sec=self._liveness.idle_timeout_sec,
                            soft_deadline_sec=advisor_wait_sec,
                        )
                        if is_adv
                        else self._liveness
                    )
                    prompt = build_poster_r1_message(
                        cid=cid,
                        qid=qid,
                        wave_no=wave_no,
                        session_no=session_no,
                        seat=seat,
                        is_advisor=is_adv,
                        round_no=round_no,
                        questions=open_questions,
                        human_agenda=human_agenda,
                        session1_minutes_md=s2_brief_md if session_no == 2 else "",
                    )
                    futs.append(
                        pool.submit(
                            self._run_seat_single_beat,
                            cid=cid,
                            qid=qid,
                            session_no=session_no,
                            seat=seat,
                            round_label=f"S{session_no}_R1",
                            prompt_text=prompt,
                            chair_sandbox=chair_sb,
                            distinct_pool=distinct_pool,
                            liveness=seat_liveness,
                            archive_on_complete=False,
                        )
                    )
                for f in futs:
                    r1_results.append(f.result())

            failed_ids = [r["node_id"] for r in r1_results if not r.get("posted")]
            if failed_ids:
                grace = self._cp(
                    "control_plane/finalize_r1_posters_timeout",
                    {"conference_id": cid, "absent_node_ids": failed_ids},
                )
                gdata = grace.get("data") if isinstance(grace.get("data"), dict) else {}
                if grace.get("ok") and gdata.get("transitioned"):
                    self._log(f"[conference:{cid}] S{session_no}_R1 >=80% 长尾宽裕推进，缺席 {failed_ids}")
                    return {"ok": True, "advanced": True, "graceful_timeout": True, "conference_id": cid, "status": status, "results": r1_results}
                return {"ok": False, "advanced": False, "conference_id": cid, "status": status, "failed_seats": failed_ids, "results": r1_results}
            return {"ok": True, "advanced": True, "conference_id": cid, "status": status, "results": r1_results}

        # ====================================================================
        # 2. SESSION{1|2}_R2_VISITING：微批次自然拥挤度逛摊（确定性洗牌 + 实时访问数，清 #8）
        # ====================================================================
        if status in ("SESSION1_R2_VISITING", "SESSION2_R2_VISITING"):
            session_no = 1 if status == "SESSION1_R2_VISITING" else 2
            r1_round = 1 if session_no == 1 else 4
            round_no = 2 if session_no == 1 else 5
            _, present = self._build_roster(eff_conf, board_st, session_no)
            seat_by_id = {s["node_id"]: s for s in present}
            raw_batches = board_st.get("r2_batches") if isinstance(board_st.get("r2_batches"), list) and board_st.get("r2_batches") else [[s["node_id"] for s in present]]
            batch_idx = max(0, min(len(raw_batches) - 1, int(board_st.get("r2_current_batch_idx") or 0)))
            cur_batch_ids = [str(x) for x in (raw_batches[batch_idx] or [])]
            spoken = self._spoken_in_round(posts, round_no)
            pending = [seat_by_id[nid] for nid in cur_batch_ids if nid not in spoken and nid in seat_by_id]
            if not pending:
                return {"ok": True, "advanced": True, "conference_id": cid, "status": status, "results": []}

            r1_posts = self._posts_in_round(posts, r1_round)
            visit_counts = board_st.get("r2_visit_counts") if isinstance(board_st.get("r2_visit_counts"), dict) else {}
            chair_sb = self._stage_conf_sandbox(cid)
            distinct_pool = self._router.get_distinct_model_pool(qid)
            self._log(f"[conference:{cid}] 进入 S{session_no}_R2 批次 {batch_idx + 1}/{len(raw_batches)}，待发 {len(pending)}")

            r2_results: list[dict[str, Any]] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(pending))) as pool:
                futs = []
                for seat in pending:
                    prompt = build_poster_r2_message(
                        cid=cid,
                        wave_no=wave_no,
                        session_no=session_no,
                        seat=seat,
                        round_no=round_no,
                        r1_posts=r1_posts,
                        visit_counts=visit_counts,
                        batch_idx=batch_idx,
                        batch_count=len(raw_batches),
                        human_agenda=human_agenda,
                    )
                    futs.append(
                        pool.submit(
                            self._run_seat_single_beat,
                            cid=cid,
                            qid=qid,
                            session_no=session_no,
                            seat=seat,
                            round_label=f"S{session_no}_R2",
                            prompt_text=prompt,
                            chair_sandbox=chair_sb,
                            distinct_pool=distinct_pool,
                            liveness=self._liveness,
                            archive_on_complete=False,
                        )
                    )
                for f in futs:
                    r2_results.append(f.result())

            all_ok = all(r.get("posted") for r in r2_results)
            return {"ok": all_ok, "advanced": all_ok, "conference_id": cid, "status": status, "results": r2_results}

        # ====================================================================
        # 3. SESSION{1|2}_R3_CHECKOUT：定向回读 R2 + 夜科学/OPEN 池体检 + 场后归档临时 Fork（清 #9）
        # ====================================================================
        if status in ("SESSION1_R3_CHECKOUT", "SESSION2_R3_CHECKOUT"):
            session_no = 1 if status == "SESSION1_R3_CHECKOUT" else 2
            r1_round = 1 if session_no == 1 else 4
            r2_round = 2 if session_no == 1 else 5
            round_no = 3 if session_no == 1 else 6
            _, present = self._build_roster(eff_conf, board_st, session_no)
            spoken = self._spoken_in_round(posts, round_no)
            pending = [s for s in present if s["node_id"] not in spoken]
            if not pending:
                return {"ok": True, "advanced": True, "conference_id": cid, "status": status, "results": []}

            r1_posts = self._posts_in_round(posts, r1_round)
            r2_posts = self._posts_in_round(posts, r2_round)
            r1_no_by_node = {str(p.get("node_id") or ""): int(p.get("post_no") or 0) for p in r1_posts}
            node_by_r1_no = {int(p.get("post_no") or 0): str(p.get("node_id") or "") for p in r1_posts}
            chair_sb = self._stage_conf_sandbox(cid)
            distinct_pool = self._router.get_distinct_model_pool(qid)
            self._log(f"[conference:{cid}] 进入 S{session_no}_R3 (CHECKOUT)，待发 {len(pending)}")

            r3_results: list[dict[str, Any]] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(pending)))) as pool:
                futs = []
                for seat in pending:
                    nid = seat["node_id"]
                    is_adv = bool(seat.get("is_advisor"))
                    my_r1_no = r1_no_by_node.get(nid, 0)
                    incoming_r2_nos = [
                        int(p.get("post_no") or 0)
                        for p in r2_posts
                        if nid in (p.get("target_node_ids") or [])
                        or (my_r1_no > 0 and my_r1_no in [int(x) for x in (p.get("reply_to_post_nos") or [])])
                    ]
                    my_r2 = next((p for p in r2_posts if str(p.get("node_id") or "") == nid), None)
                    visited_hosts: set[str] = set()
                    if isinstance(my_r2, dict):
                        for t in my_r2.get("target_node_ids") or []:
                            visited_hosts.add(str(t))
                        for rno in my_r2.get("reply_to_post_nos") or []:
                            host = node_by_r1_no.get(int(rno))
                            if host:
                                visited_hosts.add(host)
                    visited_booth_r2_nos = [
                        int(p.get("post_no") or 0)
                        for p in r2_posts
                        if str(p.get("node_id") or "") != nid and str(p.get("node_id") or "") in visited_hosts
                    ]
                    prompt = build_poster_r3_message(
                        cid=cid,
                        wave_no=wave_no,
                        session_no=session_no,
                        seat=seat,
                        is_advisor=is_adv,
                        round_no=round_no,
                        incoming_r2_nos=incoming_r2_nos,
                        visited_booth_r2_nos=visited_booth_r2_nos,
                        human_agenda=human_agenda,
                    )
                    futs.append(
                        pool.submit(
                            self._run_seat_single_beat,
                            cid=cid,
                            qid=qid,
                            session_no=session_no,
                            seat=seat,
                            round_label=f"S{session_no}_R3",
                            prompt_text=prompt,
                            chair_sandbox=chair_sb,
                            distinct_pool=distinct_pool,
                            liveness=self._liveness,
                            archive_on_complete=True,
                        )
                    )
                for f in futs:
                    r3_results.append(f.result())

            all_ok = all(r.get("posted") for r in r3_results)
            return {"ok": all_ok, "advanced": all_ok, "conference_id": cid, "status": status, "results": r3_results}

        # ====================================================================
        # 4. SESSION1_MINUTES：library_chronicler 同会话两步调用 publish_topic_survey（清 #10）
        #    ① wave_<W>_session1_memo（详尽备忘录归档 + 供算力小局）
        #    ② wave_<W>_session1_brief（~750 字前简后阔轻导引，内核原子切入 SESSION2_R1_POSTERS）
        # ====================================================================
        if status == "SESSION1_MINUTES":
            return self._run_session1_minutes_two_step(cid=cid, qid=qid, wave_no=wave_no, posts=posts, has_memo=bool(s1_memo_md))

        # ====================================================================
        # 5. PORTFOLIO_COUNCIL：2 位从未在学术场发言的异构旁观建议官真并发背靠背执行（清 #11, #35）
        # ====================================================================
        if status == "PORTFOLIO_COUNCIL":
            return self._run_portfolio_council(
                cid=cid,
                qid=qid,
                wave_no=wave_no,
                board_st=board_st,
                posts=posts,
                s1_memo_md=s1_memo_md,
                human_agenda=human_agenda,
            )

        # ====================================================================
        # 6. ADJUDICATING：支持 0/1 末端冷启动 + 终局算力决策官一次性落槌（清 #12, #32, #33, #35）
        # ====================================================================
        if status == "ADJUDICATING":
            return self._run_adjudicating(
                cid=cid,
                qid=qid,
                wave_no=wave_no,
                posts=posts,
                s1_memo_md=s1_memo_md,
                human_agenda=human_agenda,
            )

        return {"ok": False, "advanced": False, "conference_id": cid, "status": status, "error": f"未处理状态 {status}"}

    def _run_session1_minutes_two_step(
        self,
        *,
        cid: str,
        qid: str,
        wave_no: int,
        posts: list[dict[str, Any]],
        has_memo: bool,
    ) -> dict[str, Any]:
        sid = f"gw-chron-{cid}-s1min"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        resume_ref = self._router.get_resumable_ref(sid) if has_memo else None
        view = resolve_role_view("library_chronicler", phase="NORMAL")
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_chronicler",
            cwd=neutral_cwd,
            seed_key=f"minutes:{cid}",
            conference_id=cid,
            question_id=qid,
            phase="NORMAL",
            view=view,
            resume_ref=resume_ref,
        )
        memo_ok = has_memo
        brief_ok = False
        try:
            if not memo_ok:
                r1_nos = [int(p.get("post_no") or 0) for p in self._posts_in_round(posts, 1)]
                r2_nos = [int(p.get("post_no") or 0) for p in self._posts_in_round(posts, 2)]
                r3_nos = [int(p.get("post_no") or 0) for p in self._posts_in_round(posts, 3)]
                self._gw.drain_turn_signals(sid)
                p_memo = build_session1_memo_chronicler_prompt(cid=cid, qid=qid, wave_no=wave_no, r1_nos=r1_nos, r2_nos=r2_nos, r3_nos=r3_nos)
                r1 = drv.run_turn(handle, p_memo, liveness=self._liveness)
                sigs1 = self._gw.drain_turn_signals(sid)
                memo_ok = any(s.get("tool") == "publish_topic_survey" and s.get("ok") for s in sigs1)
                if not memo_ok and r1.ok:
                    drv.run_turn(
                        handle,
                        f'当前还未收到第一份备忘录 `publish_topic_survey(topic_slug="wave_{wave_no}_session1_memo", ...)` 的成功回执，请调用该工具归档第一份备忘录。',
                        liveness=self._liveness,
                    )
                    sigs1b = self._gw.drain_turn_signals(sid)
                    memo_ok = any(s.get("tool") == "publish_topic_survey" and s.get("ok") for s in sigs1b)
                if not memo_ok:
                    return {"ok": False, "advanced": False, "conference_id": cid, "status": "SESSION1_MINUTES", "error": "session1_memo_not_published"}

            # 同会话续写第二份 ~750 字《第二场互补交流轻导引》（命中 KV Cache，无需重读全部帖文）
            self._gw.drain_turn_signals(sid)
            p_brief = build_session2_brief_chronicler_prompt(cid=cid, qid=qid, wave_no=wave_no)
            r2 = drv.run_turn(handle, p_brief, liveness=self._liveness)
            sigs2 = self._gw.drain_turn_signals(sid)
            brief_ok = any(s.get("tool") == "publish_topic_survey" and s.get("ok") for s in sigs2)
            if not brief_ok and r2.ok:
                drv.run_turn(
                    handle,
                    f'当前还未收到第二份轻导引 `publish_topic_survey(topic_slug="wave_{wave_no}_session1_brief", ...)` 的成功回执，请调用该工具完成归档并开启第二场。',
                    liveness=self._liveness,
                )
                sigs2b = self._gw.drain_turn_signals(sid)
                brief_ok = any(s.get("tool") == "publish_topic_survey" and s.get("ok") for s in sigs2b)
            return {
                "ok": bool(memo_ok and brief_ok),
                "advanced": bool(memo_ok and brief_ok),
                "conference_id": cid,
                "status": "SESSION1_MINUTES",
                "memo_published": memo_ok,
                "brief_published": brief_ok,
            }
        finally:
            self._router.close_role_session(drv, handle, archive=bool(memo_ok and brief_ok))

    def _run_portfolio_council(
        self,
        *,
        cid: str,
        qid: str,
        wave_no: int,
        board_st: dict[str, Any],
        posts: list[dict[str, Any]],
        s1_memo_md: str,
        human_agenda: str,
    ) -> dict[str, Any]:
        """两席独立旁观建议官真并发背靠背执行，经 `RoleViewSpec` 物理禁调 `submit_conference_verdict`（清 #11, #35）。"""
        raw_councils = board_st.get("portfolio_advisors")
        councils = (
            [c for c in raw_councils if isinstance(c, dict) and c.get("node_id")]
            if isinstance(raw_councils, list) and raw_councils
            else [{"node_id": "council_alpha"}, {"node_id": "council_beta"}]
        )
        spoken_r7 = self._spoken_in_round(posts, 7)
        pending = [(idx, c) for idx, c in enumerate(councils) if str(c["node_id"]) not in spoken_r7]
        if not pending:
            return {"ok": True, "advanced": True, "conference_id": cid, "status": "PORTFOLIO_COUNCIL", "advisors": []}

        s1_r3_nos = [int(p.get("post_no") or 0) for p in self._posts_in_round(posts, 3)]
        s2_r3_nos = [int(p.get("post_no") or 0) for p in self._posts_in_round(posts, 6)]
        bureau_cwd = self._stage_conf_sandbox(cid)
        distinct_pool = self._router.get_distinct_model_pool(qid)
        view = resolve_role_view("portfolio_advisor", phase="PORTFOLIO_COUNCIL")

        def _exec_advisor(idx: int, seat: dict[str, Any]) -> dict[str, Any]:
            nid = str(seat["node_id"])
            # 与学术场客座学者错开顺位，最大化异构制衡视角
            cand = self._pick_distinct_candidate(distinct_pool, idx + 1)
            prompt = build_portfolio_advisor_message(
                cid=cid,
                qid=qid,
                wave_no=wave_no,
                seat=seat,
                s1_r3_nos=s1_r3_nos,
                s2_r3_nos=s2_r3_nos,
                session1_memo_md=s1_memo_md,
                human_agenda=human_agenda,
            )
            last_err = ""
            for attempt in range(2):
                sid = f"gw-council-{cid}-{nid}" + (f"-clean{attempt}" if attempt > 0 else "")
                drv = None
                handle = None
                try:
                    drv, handle, _ = self._router.open_role_session(
                        logical_sid=sid,
                        role="portfolio_advisor",
                        prompt_variant="portfolio_advisor",
                        cwd=bureau_cwd,
                        seed_key=f"portfolio_advisor:{cid}:{nid}",
                        node_id=nid,
                        conference_id=cid,
                        question_id=qid,
                        phase="PORTFOLIO_COUNCIL",
                        view=view,
                        explicit_candidate=cand,
                    )
                    self._gw.drain_turn_signals(sid)
                    res = drv.run_turn(handle, prompt, liveness=self._liveness)
                    sigs = self._gw.drain_turn_signals(sid)
                    submitted = any(s.get("tool") == "submit_conference_statement" and s.get("ok") for s in sigs)
                    if not submitted and res.ok:
                        drv.run_turn(
                            handle,
                            f'当前还未收到 `submit_conference_statement(conference_id="{cid}", node_id="{nid}", round_no=7, speech_act="PORTFOLIO_ADVICE", ...)` 的成功回执，请调用该工具提交你的独立算力建议。',
                            liveness=self._liveness,
                        )
                        sigs2 = self._gw.drain_turn_signals(sid)
                        submitted = any(s.get("tool") == "submit_conference_statement" and s.get("ok") for s in sigs2)
                    if submitted:
                        return {"ok": True, "node_id": nid, "harness": handle.harness, "model": handle.model}
                    last_err = res.error_message or res.stop_reason or "advice_not_submitted"
                except Exception as exc:
                    last_err = redact_sensitive_text(exc)
                finally:
                    if drv is not None and handle is not None:
                        try:
                            self._router.close_role_session(drv, handle, archive=True)
                        except Exception:
                            pass
            return {"ok": False, "node_id": nid, "error": last_err}

        results: list[dict[str, Any]] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(pending)) as pool:
            futs = [pool.submit(_exec_advisor, idx, seat) for idx, seat in pending]
            for f in futs:
                results.append(f.result())

        all_ok = all(r.get("ok") for r in results)
        return {"ok": all_ok, "advanced": all_ok, "conference_id": cid, "status": "PORTFOLIO_COUNCIL", "advisors": results}

    def _run_adjudicating(
        self,
        *,
        cid: str,
        qid: str,
        wave_no: int,
        posts: list[dict[str, Any]],
        s1_memo_md: str,
        human_agenda: str,
    ) -> dict[str, Any]:
        """终局算力决策官一次性落槌（清 #12, #32, #33, #35：支持 0 末端冷启动，强校验 `submit_conference_verdict` 落盘）。"""
        s1_r3_nos = [int(p.get("post_no") or 0) for p in self._posts_in_round(posts, 3)]
        s2_r3_nos = [int(p.get("post_no") or 0) for p in self._posts_in_round(posts, 6)]
        advice_nos = [int(p.get("post_no") or 0) for p in self._posts_in_round(posts, 7)]
        bureau_cwd = self._stage_conf_sandbox(cid)
        sid = f"gw-chair-{cid}-adjudicator"
        view = resolve_role_view("portfolio_adjudicator", stage="ADJUDICATING")

        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="portfolio_adjudicator",
            prompt_variant="portfolio_adjudicator",
            cwd=bureau_cwd,
            seed_key=f"portfolio_adjudicator:{cid}",
            conference_id=cid,
            question_id=qid,
            stage="ADJUDICATING",
            view=view,
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = build_portfolio_adjudicator_message(
                cid=cid,
                qid=qid,
                wave_no=wave_no,
                s1_r3_nos=s1_r3_nos,
                s2_r3_nos=s2_r3_nos,
                advice_nos=advice_nos,
                session1_memo_md=s1_memo_md,
                human_agenda=human_agenda,
            )
            res = drv.run_turn(handle, prompt, liveness=self._liveness)
            sigs = self._gw.drain_turn_signals(sid)
            verdict_ok = any(s.get("tool") == "submit_conference_verdict" and s.get("ok") for s in sigs)
            if not verdict_ok and res.ok:
                drv.run_turn(
                    handle,
                    f'当前还未收到 `submit_conference_verdict(conference_id="{cid}", ...)` 的成功回执，请调用该工具签发《资助公报》完成落库。',
                    liveness=self._liveness,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                verdict_ok = any(s.get("tool") == "submit_conference_verdict" and s.get("ok") for s in sigs2)
            # 绝不放水 `verdict_ok or res.ok`（清 #33）
            return {
                "ok": verdict_ok,
                "advanced": verdict_ok,
                "verdict_submitted": verdict_ok,
                "conference_id": cid,
                "status": "ADJUDICATING",
                "adjudicator": handle.harness,
                "reply": (res.assistant_text or "")[:800],
            }
        finally:
            self._router.close_role_session(drv, handle, archive=True)

    def run_conference(self, conf: dict[str, Any], *, max_steps: int = 24) -> dict[str, Any]:
        """按幕循环推进完整双场海报会：每推进一幕强制重读 DB 权威快照，单幕无进展即诚实返回（清 #34）。"""
        cid = str(conf.get("conference_id") or "").strip()
        if not cid:
            return {"ok": False, "conference_id": "", "error": "缺少 conference_id"}

        steps_log: list[dict[str, Any]] = []
        current_conf = dict(conf)
        for _ in range(max(1, int(max_steps))):
            db_row = self._read_conference_row(cid)
            if db_row:
                current_conf = {**current_conf, **db_row}
            st = str(current_conf.get("status") or "").strip().upper()
            if st not in EXECUTABLE_CONFERENCE_STATUSES:
                if not steps_log:
                    return {"ok": True, "skipped": True, "conference_id": cid, "status": st}
                return {
                    "ok": st in ("COMPLETED", "PENDING_HUMAN_APPROVAL"),
                    "conference_id": cid,
                    "final_status": st,
                    "steps": steps_log,
                }
            step_res = self.advance_conference(current_conf)
            steps_log.append(step_res)
            if step_res.get("skipped"):
                return step_res
            if not step_res.get("ok") or not step_res.get("advanced"):
                return {
                    "ok": False,
                    "conference_id": cid,
                    "final_status": st,
                    "steps": steps_log,
                    "error": step_res.get("error") or f"幕次 {st} 未推进",
                }
            # 若无真实 DB 落库推进（例如纯内存 mock），避免空转直接单幕返回
            next_row = self._read_conference_row(cid)
            if not next_row:
                return {"ok": True, "conference_id": cid, "final_status": st, "steps": steps_log}
            next_st = str(next_row.get("status") or "").strip().upper()
            if next_st in ("COMPLETED", "PENDING_HUMAN_APPROVAL"):
                return {"ok": True, "conference_id": cid, "final_status": next_st, "steps": steps_log}
            current_conf = {**current_conf, **next_row}
        return {"ok": False, "conference_id": cid, "error": "超过单次最大幕次推进步数", "steps": steps_log}
