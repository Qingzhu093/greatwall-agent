"""GreatWall v0.5 宏观双场无主席海报会与三席算力制衡局执行引擎（`daemon/conference_runner.py`）。

1:1 忠实对齐 `control_plane/wave_poster_state.py` 的 7 幕 `dual_poster_council` 状态机并根治 M-14 ②/③：
1. **Session 1（全盲对称三拍）**：
   - `SESSION1_R1_POSTERS`（`round_no=1, POSTER`）：一线探索者跨进程本体只读 Fork + 2 位跨界客座理论学者（`advisor_alpha/beta`）背靠背张贴海报，支持 `>=80%` 宽裕推进（`finalize_r1_posters_timeout`）；
   - `SESSION1_R2_VISITING`（`round_no=2, VISIT_NOTE`）：按微批次并发逛摊互辩；
   - `SESSION1_R3_CHECKOUT`（`round_no=3, CHECKOUT`）：全员独立提交《反共识结账笔记》；
2. **两步双纪要（`SESSION1_MINUTES`，M-14 ③ 根治）**：
   - 先由 `library_chronicler` 撰写《第一场公报纪要》并原子调用 `control_plane/record_session1_minutes` 落库切入第二场，再刷新专题综述全景地形图，彻底消灭跨重启失忆；
3. **Session 2（二次独立本体 Fork 三拍）**：
   - `SESSION2_R1_POSTERS (round_no=4)` → `SESSION2_R2_VISITING (round_no=5)` → `SESSION2_R3_CHECKOUT (round_no=6)`；
4. **三席算力制衡局**：
   - `PORTFOLIO_COUNCIL`：2 位异构独立旁观建议官（`council_alpha`、`council_beta`）背靠背提交 `PORTFOLIO_ADVICE`；
   - `ADJUDICATING`：1 位终局算力决策官（`portfolio_adjudicator`）签发 `submit_conference_verdict` 原子落库。
"""

from __future__ import annotations

import concurrent.futures
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable

from ..mcp_server.control_plane.shared_policies import ConferencePolicy, DEFAULT_CONFERENCE_POLICY
from ..mcp_server.control_plane_dispatch import dispatch_control_call
from ..mcp_server.db_schema import resolve_storage_paths
from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from ..runtime.hardening import redact_sensitive_text
from .driver_router import MultiHarnessRouter
from .governance_runner import GovernanceRunner


class WaveConferenceRunner:
    """宏观大外环：双场无主席海报会（7 幕状态机 + S1/S2 独立本体 Fork）+ 三席算力制衡局。"""

    def __init__(
        self,
        *,
        workspace_root: str | Path,
        router: MultiHarnessRouter,
        gateway: SessionMcpGateway,
        governance: GovernanceRunner,
        policy: ConferencePolicy = DEFAULT_CONFERENCE_POLICY,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self._ws = Path(workspace_root).resolve()
        self._router = router
        self._gw = gateway
        self._gov = governance
        self._policy = policy
        self._log = on_log or (lambda _m: None)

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

    def _read_board_state(self, conference_id: str) -> dict[str, Any]:
        """只读拉取研讨会最新 `board_state_json`（对齐内核洗牌后的权威 `r2_batches` 与 `r2_current_batch_idx`）。"""
        db_path = Path(resolve_storage_paths(str(self._ws), create_dirs=False)["db_path"])
        if not db_path.is_file():
            return {}
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            row = conn.execute("SELECT board_state_json FROM wave_conferences WHERE conference_id = ?", (conference_id,)).fetchone()
            if not row or not row[0]:
                return {}
            parsed = json.loads(row[0])
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
        finally:
            conn.close()

    def _open_seat_session(
        self,
        *,
        conference_id: str,
        session_num: int,
        seat: dict[str, Any],
    ) -> tuple[Any, Any, str]:
        """每场仅分叉/开启一次席位会话（S1 一次独立 Fork、S2 二次独立 Fork），场内连贯完成 R1→R2→R3。"""
        node_id = str(seat.get("node_id") or "")
        is_advisor = bool(seat.get("is_external_advisor")) or node_id.startswith("advisor_")
        conf_root = Path(resolve_storage_paths(str(self._ws))["conference_sandboxes_dir"])
        sandbox = conf_root / conference_id / f"s{session_num}_{node_id}"
        sandbox.mkdir(parents=True, exist_ok=True)
        if is_advisor:
            adv_sid = f"conf_{conference_id}_s{session_num}_{node_id}"
            conf_sb = self._stage_conf_sandbox(conference_id)
            drv, handle, _ = self._router.open_role_session(
                logical_sid=adv_sid,
                role="conference_advisor",
                cwd=conf_sb,
                seed_key=f"{conference_id}:{session_num}:{node_id}",
                node_id=node_id,
                conference_id=conference_id,
                phase="CONFERENCE_FORK",
                readonly=True,
                mcp_readonly=False,
                zero_local_tools=False,
                include_phase0_external_tools=False,
            )
            return drv, handle, f"EXTERNAL_ADVISOR:{handle.harness}"
        drv, handle, _, fork_mode = self._router.fork_explorer_for_conference(
            node_id=node_id,
            conference_id=conference_id,
            session_num=session_num,
            seat_sandbox_dir=sandbox,
        )
        return drv, handle, fork_mode

    def _run_seat_beat(
        self,
        *,
        drv: Any,
        handle: Any,
        node_id: str,
        round_label: str,
        fork_mode: str,
        prompt_text: str,
    ) -> dict[str, Any]:
        last_err = ""
        for attempt in range(1, self._policy.max_seat_retries + 2):
            try:
                self._gw.drain_turn_signals(handle.logical_sid)
                res = drv.run_turn(handle, prompt_text, timeout_sec=360.0, idle_timeout_sec=180.0)
                sigs = self._gw.drain_turn_signals(handle.logical_sid)
                posted = any(s.get("tool") == "submit_conference_statement" and s.get("ok") for s in sigs)
                if not posted and res.ok:
                    drv.run_turn(
                        handle,
                        "系统尚未检测到成功的 `submit_conference_statement` 发言记录，请检查 `round_no` 与 `speech_act` 后立即重新调用该工具完成本拍发言落库！",
                        timeout_sec=180.0,
                        idle_timeout_sec=120.0,
                    )
                    sigs2 = self._gw.drain_turn_signals(handle.logical_sid)
                    posted = any(s.get("tool") == "submit_conference_statement" and s.get("ok") for s in sigs2)
                if posted or res.ok:
                    return {
                        "ok": True,
                        "posted": posted,
                        "node_id": node_id,
                        "round": round_label,
                        "harness": handle.harness,
                        "fork_mode": fork_mode,
                        "reply": res.assistant_text[:500],
                    }
                last_err = res.error_message or res.stop_reason
            except Exception as exc:
                last_err = redact_sensitive_text(exc)
            if attempt <= self._policy.max_seat_retries:
                time.sleep(self._policy.transient_fast_retry_delay_sec)
        return {"ok": False, "posted": False, "node_id": node_id, "round": round_label, "fork_mode": fork_mode, "error": last_err}

    @staticmethod
    def _extract_posts(conf: dict[str, Any], board_st: dict[str, Any]) -> list[dict[str, Any]]:
        for src in (board_st.get("posts"), conf.get("posts"), conf.get("ledger")):
            if isinstance(src, list) and src:
                return [p for p in src if isinstance(p, dict)]
        return []

    @staticmethod
    def _spoken_in_round(posts: list[dict[str, Any]], round_no: int) -> set[str]:
        out: set[str] = set()
        for p in posts:
            try:
                rno = int(p.get("round") or p.get("round_no") or 0)
            except Exception:
                rno = 0
            if rno == int(round_no):
                nid = str(p.get("node_id") or "").strip()
                if nid:
                    out.add(nid)
        return out

    def _run_three_beat_session(
        self,
        *,
        cid: str,
        session_num: int,
        seats: list[dict[str, Any]],
        agenda: str,
        s1_minutes_md: str = "",
        existing_posts: list[dict[str, Any]] | None = None,
        start_beat: int = 1,
    ) -> dict[str, list[dict[str, Any]]]:
        """执行单场海报会三拍（断点幂等：自动跳过已在 DB 落盘发过帖的席位与已完成节拍）。"""
        base_round = 1 if session_num == 1 else 4
        tag = f"S{session_num}"
        posts = list(existing_posts or [])
        total_seats = max(1, len(seats))
        live_seats: dict[str, tuple[Any, Any, str]] = {}
        try:
            for s in seats:
                nid = str(s["node_id"])
                try:
                    live_seats[nid] = self._open_seat_session(conference_id=cid, session_num=session_num, seat=s)
                except Exception as exc:
                    self._log(f"[conference:{cid}] {tag} 席位 {nid} 开启失败: {redact_sensitive_text(exc)}")

            # Beat 1: R1 POSTERS（盲对称背靠背挂海报 + 断点跳过已发帖席位 + >=80% 长尾宽裕推进）
            r1_results: list[dict[str, Any]] = []
            spoken_r1 = self._spoken_in_round(posts, base_round)
            pending_r1 = [nid for nid in live_seats if nid not in spoken_r1]
            if start_beat <= 1 and pending_r1:
                self._log(f"[conference:{cid}] 进入 {tag}_R1 (POSTER, round_no={base_round})，待发言 {len(pending_r1)}/{len(live_seats)}")
                pool = concurrent.futures.ThreadPoolExecutor(max_workers=min(4, max(1, len(pending_r1))))
                try:
                    futs = {}
                    for nid in pending_r1:
                        drv, h, fm = live_seats[nid]
                        p1 = (
                            f"【跨学派双场海报会 · 第 {session_num} 场 Round 1（张贴海报）· conference_id={cid} · 你的席位 node_id={nid}】\n"
                            + (f"人类首席科学家议题聚焦：\n{agenda}\n\n" if agenda else "")
                            + (f"第一场互补轻导引：\n{s1_minutes_md[:1800]}\n\n" if s1_minutes_md else "")
                            + f"请直接调用 `submit_conference_statement(conference_id='{cid}', node_id='{nid}', round_no={base_round}, speech_act='POSTER', statement_md=...)` "
                            "张贴你的简明硬核研究海报（可证伪主张、关键数值与核心瓶颈，<=400字）。"
                        )
                        futs[pool.submit(self._run_seat_beat, drv=drv, handle=h, node_id=nid, round_label=f"{tag}_R1", fork_mode=fm, prompt_text=p1)] = nid
                    done_futs, not_done = concurrent.futures.wait(futs.keys(), timeout=self._policy.r1_hard_wait_sec)
                    for f in done_futs:
                        r1_results.append(f.result())
                    timed_out_nids = [futs[f] for f in not_done]
                    for tn in timed_out_nids:
                        if tn in live_seats:
                            drv_t, h_t, _ = live_seats[tn]
                            try:
                                drv_t.cancel(h_t, reason="r1_hard_wait_timeout")
                            except Exception:
                                pass
                    failed_r1 = timed_out_nids + [r["node_id"] for r in r1_results if not r.get("posted")]
                    # >=80%（且 >=2 席）长尾宽裕推进：与内核 wave_poster_state.py 100% 同构判定
                    present_ok = len(spoken_r1) + sum(1 for r in r1_results if r.get("posted"))
                    if failed_r1 and present_ok >= 2 and (present_ok / float(total_seats)) >= self._policy.r1_min_ratio:
                        self._cp("control_plane/finalize_r1_posters_timeout", {"conference_id": cid, "absent_node_ids": failed_r1})
                        for fn in failed_r1:
                            live_seats.pop(fn, None)
                finally:
                    # 严禁用 `with ThreadPoolExecutor` 隐式 shutdown(wait=True) 死等已超时的长尾席位！
                    pool.shutdown(wait=False, cancel_futures=True)

            # Beat 2: R2 VISITING（严格按内核洗牌后的 board_state["r2_batches"] 逐批并发逛摊 + 断点跳过已发帖席位）
            r2_results: list[dict[str, Any]] = []
            fresh_bs = self._read_board_state(cid)
            fresh_posts = self._extract_posts({}, fresh_bs) or posts
            spoken_r2 = self._spoken_in_round(fresh_posts, base_round + 1)
            raw_batches = fresh_bs.get("r2_batches") if isinstance(fresh_bs.get("r2_batches"), list) else []
            bidx = max(0, int(fresh_bs.get("r2_current_batch_idx") or 0))
            bs = min(2, max(1, self._policy.r2_microbatch_size))
            if raw_batches:
                r2_plan = [
                    [str(nid) for nid in b if str(nid) in live_seats and str(nid) not in spoken_r2]
                    for b in raw_batches[bidx:]
                ]
                r2_plan = [b for b in r2_plan if b]
            else:
                pending_r2 = [nid for nid in live_seats if nid not in spoken_r2]
                r2_plan = [pending_r2[i : i + bs] for i in range(0, len(pending_r2), bs)]
            if start_beat <= 2 and r2_plan:
                total_pending_r2 = sum(len(b) for b in r2_plan)
                self._log(f"[conference:{cid}] 进入 {tag}_R2 (VISIT_NOTE, round_no={base_round + 1})，待发言 {total_pending_r2}/{len(live_seats)}（分 {len(r2_plan)} 批）")
                for batch_ids in r2_plan:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=len(batch_ids)) as pool:
                        futs2 = []
                        for nid in batch_ids:
                            drv, h, fm = live_seats[nid]
                            p2 = (
                                f"【跨学派双场海报会 · 第 {session_num} 场 Round 2（逛摊互辩）· conference_id={cid} · node_id={nid}】\n"
                                f"请先调用 `read_conference_posts(conference_id='{cid}', round_no={base_round})` 浏览其他学派刚张贴的海报，"
                                f"然后调用 `submit_conference_statement(conference_id='{cid}', node_id='{nid}', round_no={base_round + 1}, speech_act='VISIT_NOTE', statement_md=...)` 发表简明逛摊互辩笔记（<=400字）！"
                            )
                            futs2.append(pool.submit(self._run_seat_beat, drv=drv, handle=h, node_id=nid, round_label=f"{tag}_R2", fork_mode=fm, prompt_text=p2))
                        for f in futs2:
                            r2_results.append(f.result())

            # Beat 3: R3 CHECKOUT（独立提交反共识结账笔记 + 断点跳过已发帖席位）
            r3_results: list[dict[str, Any]] = []
            spoken_r3 = self._spoken_in_round(posts, base_round + 2)
            pending_r3 = [nid for nid in live_seats if nid not in spoken_r3]
            if start_beat <= 3 and pending_r3:
                self._log(f"[conference:{cid}] 进入 {tag}_R3 (CHECKOUT, round_no={base_round + 2})，待发言 {len(pending_r3)}/{len(live_seats)}")
                for i in range(0, len(pending_r3), bs):
                    batch_ids = pending_r3[i : i + bs]
                    with concurrent.futures.ThreadPoolExecutor(max_workers=len(batch_ids)) as pool:
                        futs3 = []
                        for nid in batch_ids:
                            drv, h, fm = live_seats[nid]
                            p3 = (
                                f"【跨学派双场海报会 · 第 {session_num} 场 Round 3（反共识结账）· conference_id={cid} · node_id={nid}】\n"
                                f"请调用 `submit_conference_statement(conference_id='{cid}', node_id='{nid}', round_no={base_round + 2}, speech_act='CHECKOUT', statement_md=...)` "
                                "提交自包含《反共识结账笔记》（总结本场最意外的发现、需清理的死胡同与下一波最值得押注的新路线，<=400字）。"
                            )
                            futs3.append(pool.submit(self._run_seat_beat, drv=drv, handle=h, node_id=nid, round_label=f"{tag}_R3", fork_mode=fm, prompt_text=p3))
                        for f in futs3:
                            r3_results.append(f.result())

            return {"r1": r1_results, "r2": r2_results, "r3": r3_results}
        finally:
            for drv, h, _ in live_seats.values():
                try:
                    self._router.close_role_session(drv, h)
                except Exception:
                    pass

    def run_conference(self, conf: dict[str, Any]) -> dict[str, Any]:
        """执行完整双场无主席海报会（支持按 conf['status'] 与已发帖账本断电幂等续跑）。"""
        cid = str(conf.get("conference_id") or "")
        qid = str(conf.get("question_id") or "Q1")
        status = str(conf.get("status") or "SESSION1_R1_POSTERS").strip().upper()
        seats = [s for s in (conf.get("seats") or conf.get("participants") or []) if isinstance(s, dict) and s.get("node_id")]
        if not seats and isinstance(conf.get("participant_nodes_json"), str):
            try:
                parsed = json.loads(conf["participant_nodes_json"])
                if isinstance(parsed, list):
                    seats = [s for s in parsed if isinstance(s, dict) and s.get("node_id")]
            except Exception:
                pass
        board_st = conf.get("board_state")
        if not isinstance(board_st, dict) and isinstance(conf.get("board_state_json"), str):
            try:
                board_st = json.loads(conf["board_state_json"])
            except Exception:
                board_st = {}
        if not isinstance(board_st, dict):
            board_st = {}
        if board_st:
            seen_ids = {str(s.get("node_id")) for s in seats}
            for adv in board_st.get("academic_advisors") or []:
                if isinstance(adv, dict) and adv.get("node_id") and str(adv["node_id"]) not in seen_ids:
                    seats.append(adv)
                    seen_ids.add(str(adv["node_id"]))
        if not cid or not seats:
            return {"ok": False, "conference_id": cid, "error": "缺少 conference_id 或参会席位列表"}

        existing_posts = self._extract_posts(conf, board_st)
        self._log(f"[conference:{cid}] 推进 status={status}，共 {len(seats)} 席代表，已有帖文 {len(existing_posts)} 条")
        agenda = str(conf.get("human_agenda_md") or "").strip()

        stage_order = {
            "SESSION1_R1_POSTERS": 1,
            "SESSION1_R2_VISITING": 2,
            "SESSION1_R3_CHECKOUT": 3,
            "SESSION1_MINUTES": 4,
            "SESSION2_R1_POSTERS": 5,
            "SESSION2_R2_VISITING": 6,
            "SESSION2_R3_CHECKOUT": 7,
            "PORTFOLIO_COUNCIL": 8,
            "ADJUDICATING": 9,
        }
        cur_ord = stage_order.get(status)
        if cur_ord is None:
            self._log(f"[conference:{cid}] 状态 {status} 非可执行海报会阶段，安全跳过")
            return {"ok": True, "skipped": True, "conference_id": cid, "status": status}

        s1: dict[str, list[dict[str, Any]]] = {"r1": [], "r2": [], "r3": []}
        if cur_ord <= 3:
            s1 = self._run_three_beat_session(
                cid=cid,
                session_num=1,
                seats=seats,
                agenda=agenda,
                existing_posts=existing_posts,
                start_beat=cur_ord,
            )

        existing_memo = str(board_st.get("session1_memo_md") or board_st.get("session1_minutes_md") or "").strip()
        existing_brief = str(board_st.get("session2_brief_md") or "").strip()
        minutes_md = existing_memo
        brief_md = existing_brief or existing_memo

        if cur_ord <= 4:
            self._log(f"[conference:{cid}] 进入 SESSION1_MINUTES 同会话两步双纪要（has_memo={bool(existing_memo)}）")
            minutes_md, brief_md = self._generate_session1_two_step_minutes(
                cid, s1["r1"] + s1["r2"] + s1["r3"], existing_memo_md=existing_memo
            )
            if not existing_memo and len(minutes_md.strip()) >= 80:
                self._cp("control_plane/record_session1_memo", {"conference_id": cid, "memo_md": minutes_md})
            brief_payload = brief_md if len(brief_md.strip()) >= 80 else minutes_md
            rec_m = self._cp(
                "control_plane/record_session1_minutes",
                {"conference_id": cid, "minutes_md": brief_payload, "is_session2_brief": True},
            )
            self._log(f"[conference:{cid}] record_session1_minutes ok={rec_m.get('ok')} -> {(rec_m.get('data') or {}).get('status')}")
            self._gov.run_topic_survey_chronicler(
                {
                    "question_id": qid,
                    "survey_key": f"conf_{cid}_s1_map",
                    "prompt_md": f"请结合第一场海报会纪要与全馆条目，调用 `publish_topic_survey(question_id='{qid}', topic_slug='conf_{cid}_s1_map', ...)` 刷新全景地形图。\n\n纪要摘要：\n{minutes_md[:2200]}",
                }
            )

        s2: dict[str, list[dict[str, Any]]] = {"r1": [], "r2": [], "r3": []}
        if cur_ord <= 7:
            s2 = self._run_three_beat_session(
                cid=cid,
                session_num=2,
                seats=seats,
                agenda=agenda,
                s1_minutes_md=brief_md or minutes_md,
                existing_posts=existing_posts,
                start_beat=max(1, cur_ord - 4),
            )

        self._log(f"[conference:{cid}] 进入 PORTFOLIO_COUNCIL -> ADJUDICATING 三席算力制衡局")
        adjudication = self.run_three_seat_portfolio_bureau(
            cid,
            minutes_md,
            existing_posts=existing_posts,
            skip_advisors=(cur_ord >= 9),
        )
        all_res = s1["r1"] + s1["r2"] + s1["r3"] + s2["r1"] + s2["r2"] + s2["r3"]
        return {
            "ok": bool(adjudication.get("ok")),
            "conference_id": cid,
            "resumed_from_status": status,
            "s1_counts": [sum(1 for x in s1[k] if x.get("ok")) for k in ("r1", "r2", "r3")],
            "s2_counts": [sum(1 for x in s2[k] if x.get("ok")) for k in ("r1", "r2", "r3")],
            "fork_modes": sorted({str(x.get("fork_mode") or "") for x in all_res if x.get("fork_mode")}),
            "adjudication": adjudication,
        }

    def _generate_session1_two_step_minutes(
        self,
        conference_id: str,
        seat_results: list[dict[str, Any]],
        *,
        existing_memo_md: str = "",
    ) -> tuple[str, str]:
        """M-14 ③ 同会话两步双纪要：先写详尽备忘录，同会话命中 KV Cache 续写 ~750 字第二场互补轻导引。"""
        sid = f"gw-chron-{conference_id}-s1min"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        resume_ref = self._router.get_resumable_ref(sid) if existing_memo_md else None
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_chronicler",
            cwd=neutral_cwd,
            seed_key=f"minutes:{conference_id}",
            conference_id=conference_id,
            phase="NORMAL",
            readonly=True,
            mcp_readonly=False,
            zero_local_tools=True,
            include_phase0_external_tools=False,
            resume_ref=resume_ref,
        )
        try:
            brief = "\n".join(
                f"- `{r.get('node_id')}` ({r.get('round')}, {r.get('harness')}, {r.get('fork_mode')}): {str(r.get('reply') or '')[:180]}"
                for r in seat_results[:16]
            )
            memo_md = existing_memo_md.strip()
            if not memo_md:
                p_memo = (
                    f"【第一场海报会详尽备忘录 · conference_id={conference_id}】\n"
                    f"请先调用 `read_conference_posts(conference_id='{conference_id}')` 精读第一场全部帖文，撰写《第一场详尽备忘录》（1200–2500字，忠实保留各方分歧、反例与实证边界，专供后续独立算力局审阅）：\n{brief}"
                )
                r1 = drv.run_turn(handle, p_memo, timeout_sec=300.0, idle_timeout_sec=180.0)
                memo_md = (r1.assistant_text or brief or "（第一场备忘录生成为空）").strip()

            p_brief = (
                "【同会话续写 · 第二场互补轻导引（~750字）】\n"
                + (f"已知第一场备忘录摘要：\n{memo_md[:2400]}\n\n" if existing_memo_md else "")
                + "请在不制造从众共识的前提下，提炼一份约 750 字的《第二场互补轻导引》：列出第一场尚未触及的空白盲区、最尖锐的未解对峙与值得第二场反方向深挖的切入点。"
            )
            r2 = drv.run_turn(handle, p_brief, timeout_sec=240.0, idle_timeout_sec=150.0)
            s2_brief = (r2.assistant_text or memo_md[:900]).strip()
            return memo_md, s2_brief
        finally:
            self._router.close_role_session(drv, handle)

    def run_three_seat_portfolio_bureau(
        self,
        conference_id: str,
        minutes_md: str,
        *,
        council_ids: tuple[str, ...] = ("council_alpha", "council_beta"),
        existing_posts: list[dict[str, Any]] | None = None,
        skip_advisors: bool = False,
    ) -> dict[str, Any]:
        """三席算力制衡局（支持断电幂等跳过已交卷的旁观建议官）。"""
        bureau_cwd = self._stage_conf_sandbox(conference_id)
        spoken_r7 = self._spoken_in_round(list(existing_posts or []), 7)

        def _run_advisor(cid_seat: str, idx: int, avoid: set[tuple[str, str]]) -> tuple[str, tuple[str, str], bool]:
            sid = f"port_adv_{conference_id}_{cid_seat}_{int(time.time())}"
            drv, handle, _ = self._router.open_role_session(
                logical_sid=sid,
                role="portfolio_advisor",
                cwd=bureau_cwd,
                seed_key=f"portfolio_advisor:{conference_id}:{cid_seat}",
                node_id=cid_seat,
                conference_id=conference_id,
                phase="NORMAL",
                readonly=True,
                mcp_readonly=False,
                zero_local_tools=False,
                include_phase0_external_tools=False,
                avoid_models=avoid,
            )
            try:
                self._gw.drain_turn_signals(sid)
                prompt = (
                    f"【三席算力制衡局 · 独立旁观建议官 `{cid_seat}`（#{idx}）· conference_id={conference_id}】\n"
                    f"第一场纪要参考：\n{minutes_md[:2500]}\n\n"
                    f"请先调用 `get_conference_dossier(conference_id='{conference_id}')` 与 `read_conference_posts(conference_id='{conference_id}')` 审阅全场账本与结账笔记，"
                    f"然后调用 `submit_conference_statement(conference_id='{conference_id}', node_id='{cid_seat}', round_no=7, speech_act='PORTFOLIO_ADVICE', ready_to_converge=True或False, statement_md=...)` 提交背靠背独立算力配置建议（请按实际研究成熟度自主判断 `ready_to_converge`）！"
                )
                res = drv.run_turn(handle, prompt, timeout_sec=300.0, idle_timeout_sec=180.0)
                sigs = self._gw.drain_turn_signals(sid)
                submitted = any(s.get("tool") == "submit_conference_statement" and s.get("ok") for s in sigs)
                return (res.assistant_text or "").strip(), (handle.harness, handle.model), submitted
            finally:
                self._router.close_role_session(drv, handle)

        adv_texts: list[str] = []
        adv_used: list[tuple[str, str]] = []
        adv_ok_flags: list[bool] = []
        avoid_set: set[tuple[str, str]] = set()
        for idx, cid_seat in enumerate(council_ids, start=1):
            if skip_advisors or cid_seat in spoken_r7:
                adv_texts.append(f"（`{cid_seat}` 已在重启前交卷，详见 `read_conference_posts(round_no=7)`）")
                adv_used.append(("resumed", ""))
                adv_ok_flags.append(True)
                continue
            txt, used, ok_f = _run_advisor(cid_seat, idx, avoid_set)
            adv_texts.append(txt)
            adv_used.append(used)
            adv_ok_flags.append(ok_f)
            avoid_set.add(used)

        adj_sid = f"port_adj_{conference_id}_{int(time.time())}"
        drv, handle, _ = self._router.open_role_session(
            logical_sid=adj_sid,
            role="portfolio_adjudicator",
            cwd=bureau_cwd,
            seed_key=f"portfolio_adjudicator:{conference_id}",
            conference_id=conference_id,
            phase="NORMAL",
            readonly=True,
            mcp_readonly=False,
            zero_local_tools=False,
            include_phase0_external_tools=False,
            avoid_models={adv_used[0]} if adv_used else None,
        )
        try:
            self._gw.drain_turn_signals(adj_sid)
            adv_summary = "\n\n".join(f"【匿名建议官 {cid_s}】\n{t[:1400]}" for cid_s, t in zip(council_ids, adv_texts))
            prompt = (
                f"【三席算力制衡局 · 终局算力决策官 · conference_id={conference_id}】\n"
                f"一、海报会纪要：\n{minutes_md[:2000]}\n\n{adv_summary}\n\n"
                f"请先调用 `get_conference_dossier(conference_id='{conference_id}')` 与 `read_conference_posts(conference_id='{conference_id}')` 核准精确 `family_id` 与 `lead_id`，"
                "随后务必调用 `submit_conference_verdict` 一次性签发《资助公报》落库！"
            )
            res = drv.run_turn(handle, prompt, timeout_sec=420.0, idle_timeout_sec=200.0)
            sigs = self._gw.drain_turn_signals(adj_sid)
            verdict_ok = any(s.get("tool") == "submit_conference_verdict" and s.get("ok") for s in sigs)
            if not verdict_ok and res.ok:
                drv.run_turn(
                    handle,
                    "系统尚未收到成功的 `submit_conference_verdict` 回执，若会议已处可裁决态请立即调用 `submit_conference_verdict` 完成落库。",
                    timeout_sec=240.0,
                    idle_timeout_sec=150.0,
                )
                sigs2 = self._gw.drain_turn_signals(adj_sid)
                verdict_ok = any(s.get("tool") == "submit_conference_verdict" and s.get("ok") for s in sigs2)
            return {
                "ok": verdict_ok or res.ok,
                "verdict_submitted": verdict_ok,
                "advisors_submitted": adv_ok_flags,
                "advisors": [u[0] for u in adv_used],
                "adjudicator": handle.harness,
                "reply": res.assistant_text[:800],
            }
        finally:
            self._router.close_role_session(drv, handle)
