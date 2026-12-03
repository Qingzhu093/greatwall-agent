"""脉冲研讨会引擎（v0.3.3）：硬账本三大件 -> 自由挂帖/跟帖 -> 主持人动态追辩 -> 三段式《研讨会公报》落地。

核心状态机（彻底取消旧 `SURVEY_REFRESHING` 中场综述拍）：
- 参会最前线已封存末端 `>= 2`：`ROUND_1_OPEN_POSTS` -> `ROUND_2_PEER_REPLIES` -> `CHAIR_MODERATION`
  -> (`FOLLOWUP_DEBATE` <-> `CHAIR_MODERATION`, 至多 3 轮定向追辩) -> `ADJUDICATING` -> (`PENDING_HUMAN_APPROVAL` ->) `COMPLETED`；
- 参会最前线已封存末端 `< 2`（含 0 末端冷启动）：直接跳过自由讨论进入 `ADJUDICATING` 签发公报！
- 会议 `COMPLETED` 解除开会锁后，立即调用 `reconcile_tree_frontier_spawns` 按最新 `slot_quota` 原子点火新树/合体树与空槽前沿！
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..db.enums import ALLOWED_CONFERENCE_SPEECH_ACTS
from ..db_schema import (
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    rw_immediate_tx,
    utc_now_iso,
)
from ..mcp_core_helpers import load_runtime_config
from .effects_outbox import enqueue_runtime_effect
from .operator_policy import active_arrangements, effective_policy
from .proposals import create_control_proposal
from .snapshot_queries import fetch_streetlight_warning_questions
from .subproblem_locks import evaluate_subproblem_locks
from .tree_frontier import reconcile_tree_frontier_spawns
from .wave_verdict_actions import (
    PreparedBranch,
    _action_kind,
    execute_wave_phases,
    preflight_validate_wave_actions,
    validate_wave_actions,
)


_WORKSHOP_QUESTIONS = (
    "底层科学机制与实质认知增量：各学派分支相比前代确立了哪些新定理、构造或因果事实，阻挡进展的核心理论/机制瓶颈与精确失效范围是什么？",
    "反吸引子自省与群体共享盲点：哪些分支已滑入低价值局部吸引子（机械微调、换皮变体、元工作内卷）或陷入隐性同构与共享未证假设？",
    "延迟交叉授粉与算力组合治理：哪些成熟路线具备互补嫁接或最小判别实验条件，哪些停滞/冗余分支应剪枝或休耕让槽，是否应开辟新正交学派或评估结题/饱和止盈？",
)


def _normalize_unverified_idea(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    while s.upper().startswith("[UNVERIFIED]"):
        s = s[len("[UNVERIFIED]") :].strip()
    return f"[UNVERIFIED] {s}" if s else ""

from .wave_ledger import _collect_sealed_conference_participants, build_wave_hard_ledger  # noqa: F401


def check_and_open_wave_conference(
    conn: sqlite3.Connection,
    *,
    question_id: str,
    force: bool = False,
    human_agenda_md: str = "",
    discussion_rounds: int | None = None,
) -> dict[str, Any] | None:
    """检查子题是否达到脉冲研讨会触发节拍；达标则原子建会：
    - 参会末端 >= 2：置 `ROUND_1_OPEN_POSTS`；
    - 参会末端 < 2（含 0 末端冷启动）：直入 `ADJUDICATING`（不再走旧中场综述）。
    """
    qid = str(question_id)
    qrow = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
    if qrow is None:
        return None
    dstate = str(qrow["dispatch_state"])
    if not force and dstate != "DISPATCHING":
        return None
    if force and dstate in ("CLOSED", "STOPPED_SOLVED"):
        return None

    in_flight = conn.execute(
        """
        SELECT conference_id, status FROM wave_conferences
        WHERE question_id = ? AND status NOT IN ('COMPLETED','CANCELLED','EXPIRED','FAILED')
        LIMIT 1
        """,
        (qid,),
    ).fetchone()
    if in_flight is not None:
        return None

    cfg = load_runtime_config()
    mult = int(cfg.get("wave_conference_branch_multiplier", 2))
    min_nodes = int(cfg.get("wave_conference_min_completed_nodes", 2))
    raw_rounds = cfg.get("wave_conference_discussion_rounds", 3) if discussion_rounds is None else discussion_rounds
    try:
        max_rounds = int(raw_rounds)
    except (TypeError, ValueError) as exc:
        raise FailClosedError(ERR_INVALID_INPUT, f"discussion_rounds 须为 2–5 的整数，实收 {raw_rounds!r}") from exc
    if not 2 <= max_rounds <= 5:
        raise FailClosedError(ERR_INVALID_INPUT, f"discussion_rounds 须在 2–5 轮之间，实收 {max_rounds}")

    slot_sum = int(
        conn.execute(
            "SELECT COALESCE(SUM(slot_quota), 0) AS s FROM method_families WHERE question_id = ? AND family_status = 'ACTIVE'",
            (qid,),
        ).fetchone()["s"]
        or 0
    )
    from .tree_frontier import count_active_shovels_in_question
    active_node_cnt = count_active_shovels_in_question(conn, qid)
    effective_slots = max(slot_sum, active_node_cnt)
    threshold = max(min_nodes, effective_slots * max(1, mult))
    completed_since = int(qrow["completed_nodes_since_last_conference"] or 0)
    if not force and completed_since < threshold:
        return None

    participants = _collect_sealed_conference_participants(conn, qid)
    init_status = "ROUND_1_OPEN_POSTS" if len(participants) >= 2 else "ADJUDICATING"
    max_seq_row = conn.execute(
        "SELECT COALESCE(MAX(wave_no), 0) AS max_no FROM wave_conferences WHERE question_id = ?",
        (qid,),
    ).fetchone()
    wave_no = max(int(qrow["completed_waves"] or 0), int(max_seq_row["max_no"] or 0)) + 1
    conf_id = f"wc_{qid.lower()}_w{wave_no}_{uuid.uuid4().hex[:6]}"
    chair_sid = f"gw-chair-{conf_id}"
    now = utc_now_iso()

    hard_ledger = build_wave_hard_ledger(conn, qid)
    agenda = {
        "questions": list(_WORKSHOP_QUESTIONS),
        "human_agenda_md": str(human_agenda_md or "").strip(),
        "discussion_rounds": max_rounds,
        "streetlight_warning": hard_ledger["streetlight_warning"],
        "saturation_signal": hard_ledger["increment_and_saturation_signals"]["saturation_signal"],
    }
    board_state = {
        "current_round_no": 1,
        "max_discussion_rounds": max_rounds,
        "followup_rounds_used": 0,
        "posts": [],
        "pending_followup_targets": [],
        "responded_followup_targets": [],
        "focus_topics": [],
        "moderation_history": [],
    }
    init_minutes = (
        ""
        if init_status == "ROUND_1_OPEN_POSTS"
        else f"（本波已封存前线末端共 {len(participants)} 个，跳过自由讨论直入 ADJUDICATING 签发三段式《研讨会公报》）"
    )
    with rw_immediate_tx(conn):
        if conn.execute(
            """
            SELECT 1 FROM wave_conferences WHERE question_id = ?
              AND status NOT IN ('COMPLETED','CANCELLED','EXPIRED','FAILED') LIMIT 1
            """,
            (qid,),
        ).fetchone() is not None:
            return None
        conn.execute(
            """
            INSERT INTO wave_conferences(
                conference_id, question_id, wave_no, status, participant_nodes_json,
                agenda_json, human_agenda_md, critiques_ledger_json, minutes_md,
                board_state_json, communique_public_md, communique_json,
                chair_session_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, '', '{}', ?, ?)
            """,
            (
                conf_id,
                qid,
                wave_no,
                init_status,
                json.dumps(participants, ensure_ascii=False),
                json.dumps(agenda, ensure_ascii=False),
                str(human_agenda_md or "").strip(),
                init_minutes,
                json.dumps(board_state, ensure_ascii=False),
                chair_sid,
                now,
            ),
        )
        conn.execute(
            "UPDATE subproblem_runtime_state SET completed_nodes_since_last_conference = 0, updated_at = ? WHERE question_id = ?",
            (now, qid),
        )
        enqueue_runtime_effect(
            conn,
            effect_key=f"wave:{conf_id}",
            kind="RUN_WAVE_CONFERENCE",
            target_type="QUESTION",
            target_id=qid,
            target_generation=int(qrow["dispatch_generation"] or 1),
            external_handle_id=chair_sid,
            payload={"conference_id": conf_id, "wave_no": wave_no, "initial_status": init_status},
        )

    return {
        "opened": True,
        "conference_id": conf_id,
        "question_id": qid,
        "wave_no": wave_no,
        "status": init_status,
        "participant_count": len(participants),
        "discussion_rounds": max_rounds,
        "chair_session_id": chair_sid,
    }


def _check_cross_tree_library_read_gate(
    conn: sqlite3.Connection,
    *,
    conf: sqlite3.Row,
    node_id: str,
    speaker_family_id: str,
) -> None:
    """ROUND_1_OPEN_POSTS 跨树查卷硬门禁：
    若本子题存在其他学派树的活跃 L3/L2 馆藏，参会末端在发首帖前须通过只读查馆阅读至少 1 篇他树馆藏。
    """
    qid = str(conf["question_id"])
    other_entries = conn.execute(
        """
        SELECT entry_id FROM internal_research_ledger
        WHERE question_id = ?
          AND ledger_type IN ('L3_VERIFIED', 'L2_FAILURE_RECORD')
          AND is_active = 1
          AND COALESCE(author_family_id, '') != ''
          AND author_family_id != ?
        """,
        (qid, speaker_family_id),
    ).fetchall()
    if not other_entries:
        return
    other_ids = {str(r["entry_id"]) for r in other_entries}
    read_rows = conn.execute(
        """
        SELECT target_id FROM epistemic_edges
        WHERE edge_track = 'FACT_LOG'
          AND source_id = ?
          AND edge_type IN ('READ', 'RETRIEVED', 'MOUNTED_CAPSULE')
          AND created_at >= ?
        """,
        (node_id, str(conf["created_at"])),
    ).fetchall()
    if not any(str(r["target_id"]) in other_ids for r in read_rows):
        sample = sorted(other_ids)[:5]
        raise FailClosedError(
            ERR_LOCKED,
            f"跨树查卷门禁：本子题存在他树馆藏（如 {sample}），请先在参会态调用 get_library_overview / get_library_entry 查阅至少 1 篇异树 L3/L2 后再发首帖！",
        )


def append_conference_statement(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    node_id: str,
    round_no: int,
    statement_md: str,
    target_node_ids: list[str] | None = None,
    reply_to_post_nos: list[int] | None = None,
    speech_act: str = "PROPOSE_AND_SELF_AUDIT",
    unverified_ideas: list[str] | None = None,
    ready_to_converge: bool = False,
) -> dict[str, Any]:
    """参会末端发言写入共享讨论看板（单帖 <=6000 字），支持 R1 盲发 + R2..Rk 多轮自由交流自然收口。"""
    clean_stmt = str(statement_md or "").strip()
    ideas = [norm for raw in (unverified_ideas or []) if (norm := _normalize_unverified_idea(raw))]
    total_chars = len(clean_stmt) + sum(len(x) for x in ideas)
    cfg = load_runtime_config()
    post_soft = int(cfg.get("conference_post_soft_chars", 4000) or 4000)
    post_hard = max(6000, int(cfg.get("conference_post_hard_chars", 12000) or 12000))
    if len(clean_stmt) < 20 or total_chars > post_hard:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"研讨会发言当前 {total_chars} 字，正文至少 20 字、硬上限 {post_hard} 字（倡导 <= {post_soft} 字）",
        )
    if type(round_no) is not int or not 1 <= round_no <= 8:
        raise FailClosedError(ERR_INVALID_INPUT, "研讨会轮次 round_no 须为 1–8 的整数")
    if speech_act not in ALLOWED_CONFERENCE_SPEECH_ACTS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 speech_act={speech_act!r}")
    if round_no == 1 and speech_act != "PROPOSE_AND_SELF_AUDIT":
        raise FailClosedError(ERR_INVALID_INPUT, "第 1 轮首帖须使用 speech_act='PROPOSE_AND_SELF_AUDIT'")
    if round_no >= 2 and speech_act == "PROPOSE_AND_SELF_AUDIT":
        raise FailClosedError(ERR_INVALID_INPUT, f"第 {round_no} 轮跟帖/追辩不可使用 PROPOSE_AND_SELF_AUDIT")

    targets = list(dict.fromkeys(str(x).strip() for x in (target_node_ids or []) if str(x).strip()))
    reply_nos: list[int] = []
    for rno in reply_to_post_nos or []:
        if type(rno) is not int or rno < 1:
            raise FailClosedError(ERR_INVALID_INPUT, f"reply_to_post_nos 须为正整数帖号，实收 {rno!r}")
        if rno not in reply_nos:
            reply_nos.append(rno)

    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (conference_id,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
        cur_status = str(conf["status"])
        participants = json.loads(conf["participant_nodes_json"] or "[]")
        part_by_node = {str(p["node_id"]): p for p in participants if isinstance(p, dict) and p.get("node_id")}
        valid = set(part_by_node.keys())
        if node_id not in valid:
            raise FailClosedError(ERR_LOCKED, f"节点 {node_id!r} 不在本次研讨会参会席中")

        board_state = json.loads(conf["board_state_json"] or "{}") if "board_state_json" in conf.keys() else {}
        if not isinstance(board_state, dict):
            board_state = {}
        posts = list(board_state.get("posts") or [])
        ledger = json.loads(conf["critiques_ledger_json"] or "[]")

        # 状态机准入判定（真正消费 agenda.discussion_rounds，支持 FREE_DISCUSSION 多轮自由交流）
        agenda_obj = json.loads(conf["agenda_json"] or "{}") if "agenda_json" in conf.keys() else {}
        max_disc_rounds = int(
            board_state.get("max_discussion_rounds")
            or (agenda_obj.get("discussion_rounds") if isinstance(agenda_obj, dict) else 0)
            or 3
        )
        max_disc_rounds = max(2, min(5, max_disc_rounds))
        if cur_status in ("ROUND_1_OPEN_POSTS", "ROUND_1_CRITIQUE"):
            if round_no != 1:
                raise FailClosedError(ERR_LOCKED, f"会议当前处于 {cur_status}，仅接受第 1 轮首帖")
            _check_cross_tree_library_read_gate(
                conn,
                conf=conf,
                node_id=node_id,
                speaker_family_id=str(part_by_node[node_id].get("family_id") or ""),
            )
        elif cur_status in ("FREE_DISCUSSION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL"):
            expected_free = int(board_state.get("current_round_no") or 2)
            if round_no != expected_free:
                raise FailClosedError(ERR_LOCKED, f"会议当前处于自由交流第 {expected_free} 轮（{cur_status}），实收 round_no={round_no}")
        elif cur_status == "FOLLOWUP_DEBATE":
            expected_round = int(board_state.get("current_round_no") or (max_disc_rounds + 1))
            if round_no != expected_round:
                raise FailClosedError(ERR_LOCKED, f"当前战略质询追辩轮次为 round_no={expected_round}，实收 {round_no}")
            pending_targets = [str(x) for x in (board_state.get("pending_followup_targets") or [])]
            if node_id not in pending_targets:
                raise FailClosedError(ERR_LOCKED, f"节点 {node_id!r} 未在本轮战略质询点名名单 {pending_targets} 中")
        else:
            raise FailClosedError(ERR_LOCKED, f"会议当前状态为 {cur_status}，不接受末端发言")

        if set(targets) - (valid - {node_id}):
            raise FailClosedError(ERR_INVALID_INPUT, "研讨会只能点名回应其他参会末端节点")
        existing_post_nos = {int(p.get("post_no") or 0) for p in posts}
        if reply_nos:
            missing_nos = [n for n in reply_nos if n not in existing_post_nos]
            if missing_nos:
                raise FailClosedError(ERR_INVALID_INPUT, f"reply_to_post_nos 引用了不存在的帖号: {missing_nos}")
            # 从引用的帖子自动补充 target_node_ids（仅纳入合法参会末端节点 valid，忽略系统议程帖或总控帖作者，防误拦 ERR_INVALID_INPUT）
            for p in posts:
                if int(p.get("post_no") or 0) in reply_nos:
                    author = str(p.get("node_id") or "")
                    if author and author != node_id and author in valid and author not in targets:
                        targets.append(author)
        if round_no == 2 and len(valid) >= 2 and not targets and not reply_nos:
            raise FailClosedError(ERR_INVALID_INPUT, "第 2 轮同行跟帖须提供 reply_to_post_nos 或 target_node_ids")

        if any(int(item.get("round", 0)) == round_no and str(item.get("node_id")) == node_id for item in ledger):
            raise FailClosedError(ERR_LOCKED, f"节点 {node_id!r} 在第 {round_no} 轮已提交过发言")

        next_post_no = max(existing_post_nos, default=0) + 1
        entry = {
            "post_no": next_post_no,
            "round": round_no,
            "node_id": node_id,
            "family_id": str(part_by_node[node_id].get("family_id") or ""),
            "target_node_ids": targets,
            "reply_to_post_nos": reply_nos,
            "speech_act": speech_act,
            "statement_md": clean_stmt,
            "unverified_ideas": ideas,
            "ready_to_converge": bool(ready_to_converge),
            "at": now,
        }
        posts.append(entry)
        ledger.append(entry)
        board_state["posts"] = posts

        next_status = cur_status
        if cur_status in ("ROUND_1_OPEN_POSTS", "ROUND_1_CRITIQUE"):
            r1_speakers = {str(item["node_id"]) for item in ledger if int(item.get("round", 0)) == 1}
            if valid <= r1_speakers:
                next_status = "FREE_DISCUSSION"
                board_state["current_round_no"] = 2
                board_state["max_discussion_rounds"] = max_disc_rounds
        elif cur_status in ("FREE_DISCUSSION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL"):
            cur_round_items = [item for item in ledger if int(item.get("round", 0)) == round_no]
            cur_speakers = {str(item["node_id"]) for item in cur_round_items}
            if valid <= cur_speakers:
                ready_cnt = sum(1 for item in cur_round_items if bool(item.get("ready_to_converge", False)))
                quorum_ready = len(cur_round_items) > 0 and (ready_cnt * 3 >= len(cur_round_items) * 2)
                if round_no >= max_disc_rounds or quorum_ready:
                    next_status = "CHAIR_MODERATION"
                else:
                    next_status = "FREE_DISCUSSION"
                    board_state["current_round_no"] = round_no + 1
        elif cur_status == "FOLLOWUP_DEBATE":
            responded = list(board_state.get("responded_followup_targets") or [])
            if node_id not in responded:
                responded.append(node_id)
            board_state["responded_followup_targets"] = responded
            pending_set = set(str(x) for x in (board_state.get("pending_followup_targets") or []))
            if pending_set <= set(responded):
                next_status = "CHAIR_MODERATION"

        conn.execute(
            """
            UPDATE wave_conferences
            SET critiques_ledger_json = ?, board_state_json = ?, status = ?
            WHERE conference_id = ?
            """,
            (
                json.dumps(ledger, ensure_ascii=False),
                json.dumps(board_state, ensure_ascii=False),
                next_status,
                conference_id,
            ),
        )
    return {
        "conference_id": conference_id,
        "post_no": next_post_no,
        "round": round_no,
        "status": next_status,
        "total_statements": len(ledger),
    }


def build_executive_diff_md(
    conf: sqlite3.Row,
    actions: list[dict[str, Any]],
    preflight: dict[str, Any],
) -> str:
    """生成审批卡顶部 <=300 字的 Executive Diff 摘要（树配额变化、增删动作与收敛意向）。"""
    parts: list[str] = [
        f"【{conf['question_id']} Wave {conf['wave_no']}】拟执行 {len(actions)} 项动作，调整后总槽位 {preflight['total_slots_after']}/{preflight['max_slots']}："
    ]
    for idx, a in enumerate(actions):
        kind = _action_kind(a)
        if kind == "SET_TREE_SLOTS":
            parts.append(f"[{idx}]调槽 {a.get('family_id')}->{a.get('slot_quota')}")
        elif kind == "PRUNE_BRANCH_TIP":
            parts.append(f"[{idx}]剪枝 {a.get('node_id') or a.get('target_node_id')}")
        elif kind == "ARCHIVE_FAMILY":
            parts.append(f"[{idx}]归档树 {a.get('family_id')}{'(含抢救审)' if a.get('salvage_audit') else ''}")
        elif kind == "OPEN_NEW_TREE":
            parts.append(f"[{idx}]新开树 {a.get('family_id') or 'auto'}(槽{a.get('slot_quota', 1)})")
        elif kind == "SPAWN_SYNTHESIS":
            parts.append(f"[{idx}]跨树合体 {a.get('primary_node_id')}+{a.get('secondary_node_id')}")
        elif kind == "DISCRIMINATOR":
            parts.append(f"[{idx}]判别工单 {a.get('instrument_id') or 'NEW'}")
        elif kind == "MANAGE_LEMMA_GAP":
            parts.append(f"[{idx}]悬赏治理 {a.get('op') or a.get('gap_op')} {a.get('gap_id') or 'NEW'}")
        elif kind == "CONVERGE_SUBPROBLEM":
            parts.append(f"[{idx}]收敛 {a.get('mode') or a.get('convergence_mode')}")
        elif kind == "PAUSE_FOR_HUMAN":
            parts.append(f"[{idx}]挂起待人类拍板")
    diff = "；".join(parts)
    return diff[:298] + "……" if len(diff) > 300 else diff


def apply_wave_verdict_overrides(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    overrides: dict[str, Any],
) -> dict[str, Any]:
    """对处于 PENDING_HUMAN_APPROVAL 的公报应用人类/总控补丁并重跑四道 Pre-flight 门禁。

    支持字段：
    - `drop_action_indices`: list[int]
    - `patch_actions`: list[dict]（含 `index` 覆盖对应位，否则追加到末尾）
    - `extra_tree_mandates`: dict[str, str]
    - `extra_communique_note_md`: str
    """
    if not isinstance(overrides, dict):
        raise FailClosedError(ERR_INVALID_INPUT, "overrides 必须为对象")
    conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
    if str(conf["status"]) != "PENDING_HUMAN_APPROVAL":
        raise FailClosedError(ERR_LOCKED, f"仅 PENDING_HUMAN_APPROVAL 状态可应用公报补丁（当前 {conf['status']}）")

    verdict = json.loads(conf["verdict_json"] or "{}")
    actions = list(verdict.get("actions") or [])
    drop_set = {int(i) for i in (overrides.get("drop_action_indices") or []) if isinstance(i, int)}
    patched_actions = [a for idx, a in enumerate(actions) if idx not in drop_set]
    for patch in overrides.get("patch_actions") or []:
        if not isinstance(patch, dict):
            raise FailClosedError(ERR_INVALID_INPUT, "patch_actions 每项须为动作对象")
        copy_p = dict(patch)
        idx = copy_p.pop("index", None)
        if isinstance(idx, int) and 0 <= idx < len(patched_actions):
            patched_actions[idx] = copy_p
        else:
            patched_actions.append(copy_p)

    preflight = preflight_validate_wave_actions(conn, conf, patched_actions)

    tree_mandates = dict(verdict.get("tree_mandates") or {})
    for fid, note in (overrides.get("extra_tree_mandates") or {}).items():
        if str(fid).strip() and str(note or "").strip():
            prev = str(tree_mandates.get(str(fid).strip()) or "").strip()
            tree_mandates[str(fid).strip()] = (prev + "\n\n[总控批注] " + str(note).strip()).strip() if prev else str(note).strip()

    extra_note = str(overrides.get("extra_communique_note_md") or "").strip()
    comm_md = str(verdict.get("communique_public_md") or conf["communique_public_md"] or "").strip()
    if extra_note:
        comm_md = (comm_md + "\n\n## 总控批复附注\n\n" + extra_note).strip()

    verdict["actions"] = patched_actions
    verdict["tree_mandates"] = tree_mandates
    verdict["communique_public_md"] = comm_md
    verdict["human_overrides_applied"] = overrides
    comm_json = {
        "tree_mandates": tree_mandates,
        "node_takeaways": verdict.get("node_takeaways") or {},
        "actions": patched_actions,
        "executive_diff_md": build_executive_diff_md(conf, patched_actions, preflight),
    }

    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE wave_conferences
            SET verdict_json = ?, communique_public_md = ?, communique_json = ?
            WHERE conference_id = ?
            """,
            (
                json.dumps(verdict, ensure_ascii=False),
                comm_md,
                json.dumps(comm_json, ensure_ascii=False),
                str(conference_id),
            ),
        )
    return {
        "conference_id": str(conference_id),
        "actions_count": len(patched_actions),
        "executive_diff_md": comm_json["executive_diff_md"],
        "preflight": preflight,
    }


def _apply_communique_mandates_and_takeaways(
    conn: sqlite3.Connection,
    *,
    qid: str,
    verdict: dict[str, Any],
    newly_created_fids: set[str],
    now: str,
) -> dict[str, int]:
    """会议落地时：
    1. 已有活跃树（非本次新开）protection_waves_left = MAX(0, protection_waves_left - 1)；
    2. 写入各学派树 `latest_tree_mandate_md`；
    3. 写入点名节点的 `peer_takeaways_json`。
    """
    if newly_created_fids:
        placeholders = ",".join("?" for _ in newly_created_fids)
        conn.execute(
            f"""
            UPDATE method_families
            SET protection_waves_left = MAX(0, COALESCE(protection_waves_left, 0) - 1)
            WHERE question_id = ? AND family_status = 'ACTIVE' AND family_id NOT IN ({placeholders})
            """,
            (qid, *sorted(newly_created_fids)),
        )
    else:
        conn.execute(
            """
            UPDATE method_families
            SET protection_waves_left = MAX(0, COALESCE(protection_waves_left, 0) - 1)
            WHERE question_id = ? AND family_status = 'ACTIVE'
            """,
            (qid,),
        )

    mandates_updated = 0
    tree_mandates = verdict.get("tree_mandates") if isinstance(verdict.get("tree_mandates"), dict) else {}
    for fid, mandate_val in tree_mandates.items():
        fid_s = str(fid).strip()
        if not fid_s:
            continue
        mandate_text = (
            json.dumps(mandate_val, ensure_ascii=False)
            if isinstance(mandate_val, (dict, list))
            else str(mandate_val or "").strip()
        )
        if not mandate_text:
            continue
        cur = conn.execute(
            "UPDATE method_families SET latest_tree_mandate_md = ? WHERE question_id = ? AND family_id = ?",
            (mandate_text[:8000], qid, fid_s),
        )
        if cur.rowcount > 0:
            mandates_updated += 1

    takeaways_updated = 0
    node_takeaways = verdict.get("node_takeaways") if isinstance(verdict.get("node_takeaways"), dict) else {}
    for target_key, payload_val in node_takeaways.items():
        tk = str(target_key).strip()
        if not tk:
            continue
        payload_list = payload_val if isinstance(payload_val, list) else [payload_val]
        payload_json = json.dumps(payload_list, ensure_ascii=False)
        cur = conn.execute(
            "UPDATE lineage_nodes SET peer_takeaways_json = ?, updated_at = ? WHERE question_id = ? AND node_id = ?",
            (payload_json, now, qid, tk),
        )
        if cur.rowcount > 0:
            takeaways_updated += 1
        else:
            # 兼容按 branch_id 索引
            cur2 = conn.execute(
                """
                UPDATE lineage_nodes SET peer_takeaways_json = ?, updated_at = ?
                WHERE node_id = (
                    SELECT node_id FROM lineage_nodes WHERE question_id = ? AND branch_id = ?
                    ORDER BY generation DESC LIMIT 1
                )
                """,
                (payload_json, now, qid, tk),
            )
            if cur2.rowcount > 0:
                takeaways_updated += 1

    return {"mandates_updated": mandates_updated, "takeaways_updated": takeaways_updated}


def execute_approved_wave_verdict(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    conference_id: str,
    prepared_growth: dict[int, PreparedBranch] | None = None,
) -> dict[str, Any]:
    """执行已核准的《研讨会公报》，解除开会锁后立即原子点火新树/合体树与空槽前沿！"""
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (conference_id,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
        if str(conf["status"]) not in ("ADJUDICATING", "PENDING_HUMAN_APPROVAL"):
            raise FailClosedError(ERR_CONFLICT, f"会议 {conference_id!r} 当前状态为 {conf['status']}，无法执行公报")
        qid = str(conf["question_id"])
        verdict = json.loads(conf["verdict_json"] or "{}")
        actions = list(verdict.get("actions") or [])
        preflight_validate_wave_actions(conn, conf, actions)
        executed, skipped, newly_created_fids = execute_wave_phases(conn, conf, actions, prepared_growth, now)
        delivery_stats = _apply_communique_mandates_and_takeaways(
            conn, qid=qid, verdict=verdict, newly_created_fids=newly_created_fids, now=now
        )
        conn.execute(
            "UPDATE wave_conferences SET status = 'COMPLETED', completed_at = ? WHERE conference_id = ?",
            (now, str(conference_id)),
        )
        conn.execute(
            "UPDATE subproblem_runtime_state SET completed_waves = completed_waves + 1, updated_at = ? WHERE question_id = ?",
            (now, qid),
        )
        enqueue_runtime_effect(
            conn,
            effect_key=f"chief:wave_done:{conference_id}",
            kind="NOTIFY_CHIEF",
            target_type="QUESTION",
            target_id=qid,
            payload={
                "event_category": "MILESTONE",
                "conference_id": str(conference_id),
                "question_id": qid,
                "executed_count": len(executed),
                "skipped_count": len(skipped),
            },
        )
        # v0.4.2 按波次定期增量维护《领域知识综述》：每波研讨会落槌后统一刷新一次
        enqueue_runtime_effect(
            conn,
            effect_key=f"topic_survey:{qid}:wave:{conference_id}",
            kind="RUN_TOPIC_SURVEY",
            target_type="QUESTION",
            target_id=qid,
            payload={
                "question_id": qid,
                "conference_id": str(conference_id),
                "wave_no": int(conf["wave_no"]),
                "topic_slug": "wave_overview",
                "survey_kind": "POST_CONFERENCE_SYNTHESIS",
                "trigger_reason": "WAVE_PERIODIC_SURVEY",
            },
        )

    # 递增 completed_waves 后结算停工锁，并因开会锁已解除立即按最新配额原子点火所有待挖前沿！
    lock_eval = evaluate_subproblem_locks(conn, question_id=qid)
    reconcile_res = reconcile_tree_frontier_spawns(conn, workspace_root=workspace_root, question_id=qid)
    return {
        "conference_id": str(conference_id),
        "question_id": qid,
        "status": "COMPLETED",
        "executed": executed,
        "skipped": skipped,
        "mandates_updated": delivery_stats["mandates_updated"],
        "takeaways_updated": delivery_stats["takeaways_updated"],
        "subproblem_lock_eval": lock_eval,
        "reconcile_spawns": reconcile_res,
    }


def mark_wave_conference_failed(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    reason: str = "CIRCUIT_BREAKER_STALLED",
) -> dict[str, Any]:
    """将无进展/熔断的研讨会标记为 FAILED 并释放子题开会锁，同时通知 gw_chief。"""
    conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
    cur_status = str(conf["status"])
    if cur_status in ("COMPLETED", "CANCELLED", "EXPIRED", "FAILED"):
        return {"conference_id": str(conference_id), "status": cur_status, "already_terminal": True}
    now = utc_now_iso()
    qid = str(conf["question_id"])
    note = str(reason or "CIRCUIT_BREAKER_STALLED")
    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE wave_conferences
            SET status = 'FAILED', completed_at = ?
            WHERE conference_id = ? AND status NOT IN ('COMPLETED','CANCELLED','EXPIRED','FAILED')
            """,
            (now, str(conference_id)),
        )
        enqueue_runtime_effect(
            conn,
            effect_key=f"chief:wave_fail:{conference_id}",
            kind="NOTIFY_CHIEF",
            target_type="QUESTION",
            target_id=qid,
            payload={
                "event_category": "BLOCK_ALERT",
                "conference_id": str(conference_id),
                "question_id": qid,
                "reason": "WAVE_CONFERENCE_FAILED",
                "detail": note,
            },
        )
    return {"conference_id": str(conference_id), "question_id": qid, "status": "FAILED", "reason": note}


def submit_wave_verdict_decision(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    conference_id: str,
    verdict_payload: dict[str, Any],
    rationale_md: str,
) -> dict[str, Any]:
    """签发三段式《研讨会公报》：
    1. 过四道 Pre-flight 数据库干跑硬门禁；
    2. 写入 communique_public_md / communique_json / verdict_json；
    3. WAVE_CONFIRM 或含 PAUSE_FOR_HUMAN 挂 PENDING_HUMAN_APPROVAL（附 <=300 字 Executive Diff）；AUTOPILOT 自动落地。
    """
    conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
    if str(conf["status"]) != "ADJUDICATING":
        raise FailClosedError(ERR_LOCKED, f"会议 {conference_id!r} 状态为 {conf['status']}，仅 ADJUDICATING 可签发公报")

    actions = verdict_payload.get("actions") if isinstance(verdict_payload, dict) else None
    preflight = preflight_validate_wave_actions(conn, conf, actions)

    comm_public = str(verdict_payload.get("communique_public_md") or "").strip() or str(rationale_md or "").strip()
    tree_mandates = verdict_payload.get("tree_mandates") if isinstance(verdict_payload.get("tree_mandates"), dict) else {}
    node_takeaways = verdict_payload.get("node_takeaways") if isinstance(verdict_payload.get("node_takeaways"), dict) else {}
    ambiguous_alert = str(verdict_payload.get("ambiguous_spec_alert_md") or "").strip()
    human_review_notes = str(verdict_payload.get("human_review_notes_md") or "").strip()
    exec_diff_md = build_executive_diff_md(conf, actions, preflight)

    comm_json = {
        "tree_mandates": tree_mandates,
        "node_takeaways": node_takeaways,
        "actions": actions,
        "human_review_notes_md": human_review_notes,
        "executive_diff_md": exec_diff_md,
    }
    full_verdict = {
        "actions": actions,
        "rationale_md": str(rationale_md or "").strip(),
        "communique_public_md": comm_public,
        "tree_mandates": tree_mandates,
        "node_takeaways": node_takeaways,
        "ambiguous_spec_alert_md": ambiguous_alert,
        "human_review_notes_md": human_review_notes,
        "executive_diff_md": exec_diff_md,
    }

    p0 = conn.execute("SELECT autonomy_mode FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    baseline_autonomy = str(p0["autonomy_mode"] or "AUTOPILOT") if p0 else "AUTOPILOT"
    autonomy = effective_policy(active_arrangements(conn)).get("autonomy_mode", baseline_autonomy)
    has_high_risk_pause = any(_action_kind(a) == "PAUSE_FOR_HUMAN" for a in actions)
    need_human = autonomy != "AUTOPILOT" or has_high_risk_pause

    with rw_immediate_tx(conn):
        conn.execute(
            """
            UPDATE wave_conferences
            SET verdict_json = ?, communique_public_md = ?, communique_json = ?, human_review_notes_md = ?
            WHERE conference_id = ?
            """,
            (
                json.dumps(full_verdict, ensure_ascii=False),
                comm_public,
                json.dumps(comm_json, ensure_ascii=False),
                human_review_notes,
                str(conference_id),
            ),
        )
        if human_review_notes:
            enqueue_runtime_effect(
                conn,
                effect_key=f"chief:human_notes:{conference_id}",
                kind="NOTIFY_CHIEF",
                target_type="QUESTION",
                target_id=str(conf["question_id"]),
                payload={
                    "event_category": "HUMAN_REVIEW_NOTES",
                    "conference_id": str(conference_id),
                    "question_id": str(conf["question_id"]),
                    "human_review_notes_md": human_review_notes[:1500],
                },
            )
        if ambiguous_alert:
            enqueue_runtime_effect(
                conn,
                effect_key=f"chief:ambig_spec:{conference_id}",
                kind="NOTIFY_CHIEF",
                target_type="QUESTION",
                target_id=str(conf["question_id"]),
                payload={
                    "event_category": "AMBIGUOUS_SPEC_ALERT",
                    "source_role": "conference_chair",
                    "conference_id": str(conference_id),
                    "alert_md": ambiguous_alert[:1500],
                },
            )
        if need_human:
            conn.execute(
                "UPDATE wave_conferences SET status = 'PENDING_HUMAN_APPROVAL' WHERE conference_id = ?",
                (str(conference_id),),
            )
            prop = create_control_proposal(
                conn,
                proposed_by="conference_chair",
                action_type="APPROVE_WAVE_VERDICT",
                target_id=str(conference_id),
                payload={
                    "conference_id": str(conference_id),
                    "question_id": str(conf["question_id"]),
                    "executive_diff_md": exec_diff_md,
                    "actions": actions,
                },
                rationale_md=f"{exec_diff_md}\n\n{(rationale_md or comm_public)[:1200]}",
            )
            enqueue_runtime_effect(
                conn,
                effect_key=f"chief:wave_approval:{conference_id}",
                kind="NOTIFY_CHIEF",
                target_type="QUESTION",
                target_id=str(conf["question_id"]),
                payload={
                    "event_category": "MILESTONE",
                    "conference_id": str(conference_id),
                    "proposal_id": prop["proposal_id"],
                    "executive_diff_md": exec_diff_md,
                    "requires_human_approval": True,
                },
            )
            return {
                "conference_id": str(conference_id),
                "question_id": str(conf["question_id"]),
                "status": "PENDING_HUMAN_APPROVAL",
                "proposal_id": prop["proposal_id"],
                "executive_diff_md": exec_diff_md,
                "autonomy_mode": autonomy,
            }

    return execute_approved_wave_verdict(conn, workspace_root=workspace_root, conference_id=str(conference_id))
