"""脉冲研讨会双大区（ACADEMIC × PORTFOLIO）真自由讨论状态机与 78% 上下文保护阀。

核心规则（v0.4.3-alpha.5）：
1. 双大区同构流转：
   - 学术区（ACADEMIC）：`ROUND_1_OPEN_POSTS`（全员盲发）-> `FREE_DISCUSSION`（第 2 轮全员强制开麦；第 3 轮起真自由讨论：免陪跑静坐 + 被点名反驳自动唤醒 + 绝不机械掐断双人深辩）-> `CHAIR_MODERATION`（`CONTINUE_DEBATE <= 2` 轮入 `FOLLOWUP_DEBATE`，或 `ADVANCE_TO_PORTFOLIO` 落盘学术纪要切入算力区）；
   - 算力区（PORTFOLIO）：`PORTFOLIO_DISCUSSION`（第 1 轮全员独立提案；第 2 轮全员强制回应；第 3 轮起同构真自由讨论）-> `PORTFOLIO_MODERATION`（`CONTINUE_DEBATE <= 1` 轮入 `PORTFOLIO_FOLLOWUP`，或 `CONVERGE_TO_COMMUNIQUE` 切入 `ADJUDICATING`）。
2. 两区自然收束：仅当区内已完成至少 2 轮强制全员发言，且全场代表均标 `ready_to_converge=True` 同时本轮无任何新的点名挑战/反驳唤醒时自然收束；
3. 宽松物理防爆兜底：单区达 `section_max_rounds`（默认 10 轮）或活跃待发言伴随上下文占比触及 `78%`（`force_conference_section_to_moderation`）时安全交棒主席。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db.enums import ALLOWED_CONFERENCE_SPEECH_ACTS
from ..db_schema import ERR_INVALID_INPUT, ERR_LOCKED, ERR_NOT_FOUND, FailClosedError, rw_immediate_tx, utc_now_iso

_WAKE_SPEECH_ACTS = frozenset(
    {
        "CRITIQUE_SEAM",
        "WARN_STREETLIGHT",
    }
)

ACADEMIC_AGENDA_QUESTIONS: tuple[str, ...] = (
    "【核心推进与最大破局口】对照原始目标（question_goal_md），各学派本波最扎实的机制推进或边界发现是什么？当前卡住全局突破的最大瓶颈在哪，未开采外藏 [R###]、待决夜科学假说或跨学科新思路里，最值得大胆押注的破局火种是什么？",
    "【共享盲点与路线多样性】各活跃路线是否真正守住了立树正交基因（还是滑向隐性同构），全体是否共享着某个未经检验的隐含前提？哪些投入正在滑入“看似严谨却不推进原题”的局部微调、重复否定或元审计内卷？",
    "【关键分歧速断】对真正影响下一波研究方向的概念、边界或核心结论分歧，直接摆明证据当场辩透（存疑处可按需只读查阅原代码或馆藏）；纯数值、口径或参数归因分歧不打口水仗，明确标出留待离线判别实验（DISCRIMINATOR）裁决。",
)

PORTFOLIO_AGENDA_QUESTIONS: tuple[str, ...] = (
    "【方向押注与槽位配置】顺着学术区共识，下一波该重押哪几个高杠杆方向？哪些树该保槽/增槽、哪些该可逆休耕（SET_TREE_SLOTS(0)）腾槽或留空省算力，是否需要开辟概念正交新树（OPEN_NEW_TREE）或借槽跨树合体（SPAWN_SYNTHESIS）？",
    "【三池精简与战略留白】聚焦少数真正改变走向的调整：前沿池仅清理明显过时/走偏的废单并按需补足高质量方向种子（只定科学问题与边界，把具体做法留给一线），待决夜科学假说明确转正或否决，全院悬赏仅保留真正卡死多条主干的硬引理。",
    "【对照原题判据评估收敛】严格以 question_goal_md 原始完成判据为准：现有在役 CORE L3（单篇 FULL_GOAL 或多篇拼装）是否已实质回答原题核心要求、适合提请 CONVERGE_SUBPROBLEM 交人类 PI 终批？若尚未闭环，明确指出缺失的是哪一条原始要求，不自造题外死门。",
)


def init_conference_board_state(
    *,
    participant_node_ids: list[str],
    section_max_rounds: int = 10,
) -> dict[str, Any]:
    """构造双大区研讨会初始 `board_state`（从学术区第 1 轮开始）。"""
    all_ids = [str(x) for x in participant_node_ids if str(x)]
    eff_cap = max(2, min(16, int(section_max_rounds or 10)))
    return {
        "current_section": "ACADEMIC",
        "section_round": 1,
        "current_round_no": 1,
        "section_max_rounds": eff_cap,
        "max_discussion_rounds": eff_cap,
        "mandatory_rounds_per_section": 2,
        "active_speakers": list(all_ids),
        "ready_nodes": [],
        "woken_targets": [],
        "followup_rounds_used": 0,
        "portfolio_followup_rounds_used": 0,
        "academic_minutes_md": "",
        "context_guard_triggered": False,
        "context_guard_notes": [],
        "posts": [],
        "pending_followup_targets": [],
        "responded_followup_targets": [],
        "focus_topics": [],
        "moderation_history": [],
    }


def _infer_section_for_status(status: str, board_state: dict[str, Any]) -> str:
    if status in ("PORTFOLIO_DISCUSSION", "PORTFOLIO_MODERATION", "PORTFOLIO_FOLLOWUP"):
        return "PORTFOLIO"
    if status in ("ROUND_1_OPEN_POSTS", "ROUND_1_CRITIQUE", "FREE_DISCUSSION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL", "CHAIR_MODERATION", "FOLLOWUP_DEBATE"):
        return "ACADEMIC"
    return str(board_state.get("current_section") or "ACADEMIC").upper()


def get_expected_speakers_for_status(
    status: str,
    board_state: dict[str, Any],
    all_participant_ids: list[str],
) -> list[str]:
    """返回当前状态下本轮应发言的活跃代表名单（第 3 轮起仅含未收束或被反驳唤醒者，实现免陪跑）。"""
    valid_order = [str(x) for x in all_participant_ids if str(x)]
    valid_set = set(valid_order)
    if status in ("FOLLOWUP_DEBATE", "PORTFOLIO_FOLLOWUP"):
        pending = [str(x) for x in (board_state.get("pending_followup_targets") or []) if str(x) in valid_set]
        responded = {str(x) for x in (board_state.get("responded_followup_targets") or [])}
        return [nid for nid in pending if nid not in responded]
    if status in ("ROUND_1_OPEN_POSTS", "ROUND_1_CRITIQUE"):
        return list(valid_order)
    if status in ("FREE_DISCUSSION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL", "PORTFOLIO_DISCUSSION"):
        sec_round = int(board_state.get("section_round") or 0)
        if sec_round <= 2:
            return list(valid_order)
        raw_active = [str(x) for x in (board_state.get("active_speakers") or []) if str(x) in valid_set]
        return raw_active if raw_active else list(valid_order)
    return []


def validate_statement_admission(
    *,
    cur_status: str,
    round_no: int,
    node_id: str,
    speech_act: str,
    valid: set[str],
    board_state: dict[str, Any],
) -> tuple[str, int]:
    """校验当前状态、轮次与发言动作是否准入，返回 `(section, section_round)`。"""
    if type(round_no) is not int or not 1 <= round_no <= 32:
        raise FailClosedError(ERR_INVALID_INPUT, "研讨会轮次 round_no 须为 1–32 的整数")
    if speech_act not in ALLOWED_CONFERENCE_SPEECH_ACTS:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 speech_act={speech_act!r}")

    section = _infer_section_for_status(cur_status, board_state)
    sec_round = int(board_state.get("section_round") or 0)

    if cur_status in ("ROUND_1_OPEN_POSTS", "ROUND_1_CRITIQUE"):
        if round_no != 1:
            raise FailClosedError(ERR_LOCKED, f"会议当前处于学术区首轮盲发（{cur_status}），仅接受 round_no=1")
        if speech_act != "PROPOSE_AND_SELF_AUDIT":
            raise FailClosedError(ERR_INVALID_INPUT, "学术区第 1 轮首帖须使用 speech_act='PROPOSE_AND_SELF_AUDIT'")
        return "ACADEMIC", 1

    if cur_status in ("FREE_DISCUSSION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL"):
        expected = int(board_state.get("current_round_no") or 2)
        if round_no != expected:
            raise FailClosedError(ERR_LOCKED, f"会议当前处于学术区自由讨论第 {expected} 轮（{cur_status}），实收 round_no={round_no}")
        if speech_act == "PROPOSE_AND_SELF_AUDIT":
            raise FailClosedError(ERR_INVALID_INPUT, f"学术区第 {round_no} 轮交锋不可使用 PROPOSE_AND_SELF_AUDIT")
        eff_sr = sec_round if sec_round >= 2 else expected
        return "ACADEMIC", eff_sr

    if cur_status == "PORTFOLIO_DISCUSSION":
        expected = int(board_state.get("current_round_no") or 1)
        if round_no != expected:
            raise FailClosedError(ERR_LOCKED, f"会议当前处于算力区讨论 round_no={expected}，实收 round_no={round_no}")
        eff_sr = sec_round if sec_round >= 1 else 1
        if eff_sr >= 2 and speech_act == "PROPOSE_AND_SELF_AUDIT":
            raise FailClosedError(ERR_INVALID_INPUT, "算力区第 2 轮起同行回应不可使用 PROPOSE_AND_SELF_AUDIT")
        return "PORTFOLIO", eff_sr

    if cur_status in ("FOLLOWUP_DEBATE", "PORTFOLIO_FOLLOWUP"):
        expected = int(board_state.get("current_round_no") or 2)
        if round_no != expected:
            raise FailClosedError(ERR_LOCKED, f"当前战略质询追辩轮次为 round_no={expected}，实收 {round_no}")
        if speech_act == "PROPOSE_AND_SELF_AUDIT":
            raise FailClosedError(ERR_INVALID_INPUT, "追辩回应不可使用 PROPOSE_AND_SELF_AUDIT")
        pending_targets = [str(x) for x in (board_state.get("pending_followup_targets") or [])]
        if node_id not in pending_targets:
            raise FailClosedError(ERR_LOCKED, f"节点 {node_id!r} 未在本轮战略质询点名名单 {pending_targets} 中")
        return section, max(1, sec_round)

    raise FailClosedError(ERR_LOCKED, f"会议当前状态为 {cur_status}，不接受末端发言")


def advance_board_after_statement(
    *,
    cur_status: str,
    round_no: int,
    section: str,
    section_round: int,
    node_id: str,
    valid_order: list[str],
    ledger: list[dict[str, Any]],
    board_state: dict[str, Any],
) -> str:
    """在一条新发言入账后推进双大区状态机（强制 2 轮 -> 免陪跑 + 被反驳自动唤醒 -> 自然收束或宽松上限交棒）。"""
    valid = set(valid_order)
    sec_cap = max(
        2,
        min(
            16,
            int(board_state.get("section_max_rounds") or board_state.get("max_discussion_rounds") or 10),
        ),
    )
    mandatory = max(2, int(board_state.get("mandatory_rounds_per_section") or 2))

    if cur_status in ("ROUND_1_OPEN_POSTS", "ROUND_1_CRITIQUE"):
        r1_speakers = {str(item["node_id"]) for item in ledger if int(item.get("round", 0)) == 1}
        if valid <= r1_speakers:
            board_state["current_section"] = "ACADEMIC"
            board_state["current_round_no"] = 2
            board_state["section_round"] = 2
            board_state["active_speakers"] = list(valid_order)
            board_state["ready_nodes"] = []
            board_state["woken_targets"] = []
            return "FREE_DISCUSSION"
        return cur_status

    if cur_status in ("FREE_DISCUSSION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL", "PORTFOLIO_DISCUSSION"):
        cur_round_items = [item for item in ledger if int(item.get("round", 0)) == round_no]
        cur_speakers = {str(item["node_id"]) for item in cur_round_items}

        # 计算本轮必须发言完毕的集合
        if section_round <= mandatory:
            required_set = set(valid)
        else:
            raw_act = [str(x) for x in (board_state.get("active_speakers") or []) if str(x) in valid]
            required_set = set(raw_act) if raw_act else set(valid)

        if not (required_set <= cur_speakers):
            return cur_status

        # 算力区第 1 轮发完 -> 强制进入算力区第 2 轮全员互评
        if cur_status == "PORTFOLIO_DISCUSSION" and section_round < mandatory:
            board_state["current_section"] = "PORTFOLIO"
            board_state["current_round_no"] = round_no + 1
            board_state["section_round"] = section_round + 1
            board_state["active_speakers"] = list(valid_order)
            board_state["ready_nodes"] = []
            board_state["woken_targets"] = []
            return "PORTFOLIO_DISCUSSION"

        # 区内第 >= 2 轮发完：立即受理 ready_to_converge 与实质质疑唤醒（严格保持前 2 轮强制全员，绝不强凑第 3 轮全员）
        if section_round < mandatory:
            board_state["current_section"] = section
            board_state["current_round_no"] = round_no + 1
            board_state["section_round"] = section_round + 1
            board_state["active_speakers"] = list(valid_order)
            board_state["ready_nodes"] = []
            board_state["woken_targets"] = []
            return "PORTFOLIO_DISCUSSION" if section == "PORTFOLIO" else "FREE_DISCUSSION"

        ready_set = {str(x) for x in (board_state.get("ready_nodes") or []) if str(x) in valid}
        for item in cur_round_items:
            sp = str(item.get("node_id") or "")
            if sp not in valid:
                continue
            if bool(item.get("ready_to_converge", False)):
                ready_set.add(sp)
            else:
                ready_set.discard(sp)

        challenged: set[str] = set()
        for item in cur_round_items:
            sp = str(item.get("node_id") or "")
            act = str(item.get("speech_act") or "")
            # 只要发言为实质质疑/反驳（CRITIQUE_SEAM / WARN_STREETLIGHT）且显式点名了 target_node_ids，
            # 不论发帖人是否顺手勾了 ready，被点名同行均须被唤醒回应（杜绝单边甩批收敛，且绝不因 reply_to_post_nos 误炸静坐代表）
            if act in _WAKE_SPEECH_ACTS:
                for tgt in item.get("target_node_ids") or []:
                    t_s = str(tgt or "").strip()
                    if t_s in valid and t_s != sp:
                        challenged.add(t_s)
        # 仅真正原本处于静坐就绪态（含同轮刚标 ready=True）但被点名反驳者才记为 woken 并移出静坐集
        woken = ready_set & challenged
        ready_set -= woken
        next_active = [nid for nid in valid_order if (nid not in ready_set) or (nid in woken)]

        board_state["ready_nodes"] = [nid for nid in valid_order if nid in ready_set]
        board_state["woken_targets"] = [nid for nid in valid_order if nid in woken]

        next_mod_status = "PORTFOLIO_MODERATION" if section == "PORTFOLIO" else "CHAIR_MODERATION"
        if not next_active:
            board_state["active_speakers"] = []
            board_state[f"{section.lower()}_converge_reason"] = "NATURAL_CONSENSUS"
            return next_mod_status
        if section_round >= sec_cap:
            board_state["active_speakers"] = []
            board_state[f"{section.lower()}_converge_reason"] = "MAX_ROUNDS_CAP"
            return next_mod_status

        board_state["current_section"] = section
        board_state["current_round_no"] = round_no + 1
        board_state["section_round"] = section_round + 1
        board_state["active_speakers"] = next_active
        return "PORTFOLIO_DISCUSSION" if section == "PORTFOLIO" else "FREE_DISCUSSION"

    if cur_status in ("FOLLOWUP_DEBATE", "PORTFOLIO_FOLLOWUP"):
        responded = list(board_state.get("responded_followup_targets") or [])
        if node_id not in responded:
            responded.append(node_id)
        board_state["responded_followup_targets"] = responded
        pending_set = {str(x) for x in (board_state.get("pending_followup_targets") or [])}
        if pending_set <= set(responded):
            return "PORTFOLIO_MODERATION" if cur_status == "PORTFOLIO_FOLLOWUP" else "CHAIR_MODERATION"
        return cur_status

    return cur_status


def transition_academic_to_portfolio(
    board_state: dict[str, Any],
    *,
    academic_minutes_md: str,
    valid_order: list[str],
    now: str,
) -> int:
    """学术区 `CHAIR_MODERATION` 执行 `ADVANCE_TO_PORTFOLIO`：锁存学术纪要并初始化算力区第 1 轮。"""
    cur_r = int(board_state.get("current_round_no") or 2)
    next_r = cur_r + 1
    board_state["academic_minutes_md"] = academic_minutes_md
    board_state["academic_completed_at"] = now
    board_state["current_section"] = "PORTFOLIO"
    board_state["section_round"] = 1
    board_state["current_round_no"] = next_r
    board_state["active_speakers"] = list(valid_order)
    board_state["ready_nodes"] = []
    board_state["woken_targets"] = []
    board_state["pending_followup_targets"] = []
    board_state["responded_followup_targets"] = []
    board_state["focus_topics"] = []
    board_state["current_focus_md"] = ""
    history = list(board_state.get("moderation_history") or [])
    history.append(
        {
            "section": "ACADEMIC",
            "round_no": cur_r,
            "decision": "ADVANCE_TO_PORTFOLIO",
            "minutes_md": academic_minutes_md,
            "at": now,
        }
    )
    board_state["moderation_history"] = history
    return next_r


def force_conference_section_to_moderation(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    reason: str = "COMPANION_CONTEXT_GUARD_78PCT",
    triggered_nodes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """78% 伴随上下文保护阀：安全将当前自由讨论区交棒主席主持态（绝不丢已发帖，不强杀会话）。"""
    cid = str(conference_id or "").strip()
    if not cid:
        raise FailClosedError(ERR_INVALID_INPUT, "conference_id 不能为空")
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {cid!r} 不存在")
        cur_status = str(conf["status"] or "")
        if cur_status in ("ROUND_1_OPEN_POSTS", "FREE_DISCUSSION", "FOLLOWUP_DEBATE", "ROUND_1_CRITIQUE", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL"):
            target_status = "CHAIR_MODERATION"
            sec = "ACADEMIC"
        elif cur_status in ("PORTFOLIO_DISCUSSION", "PORTFOLIO_FOLLOWUP"):
            target_status = "PORTFOLIO_MODERATION"
            sec = "PORTFOLIO"
        else:
            return {"conference_id": cid, "status": cur_status, "transitioned": False}

        board_state = json.loads(conf["board_state_json"] or "{}")
        if not isinstance(board_state, dict):
            board_state = {}
        board_state["context_guard_triggered"] = True
        notes = list(board_state.get("context_guard_notes") or [])
        notes.append(
            {
                "section": sec,
                "from_status": cur_status,
                "to_status": target_status,
                "reason": str(reason or "COMPANION_CONTEXT_GUARD_78PCT")[:300],
                "triggered_nodes": list(triggered_nodes or [])[:8],
                "at": now,
            }
        )
        board_state["context_guard_notes"] = notes
        board_state["active_speakers"] = []
        board_state[f"{sec.lower()}_converge_reason"] = "CONTEXT_GUARD_78PCT"
        conn.execute(
            "UPDATE wave_conferences SET status = ?, board_state_json = ? WHERE conference_id = ?",
            (target_status, json.dumps(board_state, ensure_ascii=False), cid),
        )
    return {
        "conference_id": cid,
        "from_status": cur_status,
        "status": target_status,
        "section": sec,
        "transitioned": True,
        "reason": reason,
    }


def _loads_list_local(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        v = json.loads(str(raw))
        return v if isinstance(v, list) else []
    except Exception:
        return []


def moderate_conference_round_impl(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    decision: str,
    target_node_ids: list[str] | None = None,
    focus_md: str = "",
    focus_topics: list[dict[str, Any]] | None = None,
    minutes_md: str = "",
) -> dict[str, Any]:
    """双大区研讨会主席主持推进核心状态机实现（返回 `{question_id, guidance, data}`）。"""
    dec = str(decision or "").strip().upper()
    if dec not in ("CONTINUE_DEBATE", "ADVANCE_TO_PORTFOLIO", "CONVERGE_TO_COMMUNIQUE"):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 decision={decision!r}，须为 CONTINUE_DEBATE、ADVANCE_TO_PORTFOLIO 或 CONVERGE_TO_COMMUNIQUE",
        )
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (conference_id,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")
        cur_status = str(conf["status"] or "")
        is_academic_mod = cur_status in ("CHAIR_MODERATION", "FREE_DISCUSSION", "ROUND_2_PEER_REPLIES", "ROUND_2_REBUTTAL")
        is_portfolio_mod = cur_status in ("PORTFOLIO_MODERATION", "PORTFOLIO_DISCUSSION")
        if not is_academic_mod and not is_portfolio_mod:
            raise FailClosedError(ERR_LOCKED, f"会议 {conference_id!r} 当前状态为 {cur_status}，不可调用 moderate_conference_round")
        if is_academic_mod and dec == "CONVERGE_TO_COMMUNIQUE":
            raise FailClosedError(
                ERR_LOCKED,
                "当前处于学术区 CHAIR_MODERATION，不可跳过算力区直接公报！请先调用 moderate_conference_round(decision='ADVANCE_TO_PORTFOLIO', minutes_md=学术纪要) 切入算力区 PORTFOLIO_DISCUSSION。",
            )
        if is_portfolio_mod and dec == "ADVANCE_TO_PORTFOLIO":
            raise FailClosedError(
                ERR_LOCKED,
                "当前已在算力区 PORTFOLIO_MODERATION，无需重复 ADVANCE_TO_PORTFOLIO；请选 CONTINUE_DEBATE（上限 1 轮）或 CONVERGE_TO_COMMUNIQUE 进入 ADJUDICATING。",
            )

        participants = _loads_list_local(conf["participant_nodes_json"])
        valid_order = [str(p.get("node_id") or "") for p in participants if isinstance(p, dict) and p.get("node_id")]
        valid_node_ids = set(valid_order)
        board_state = json.loads(conf["board_state_json"] or "{}")
        if not isinstance(board_state, dict):
            board_state = {}
        qid = str(conf["question_id"])

        if dec == "CONTINUE_DEBATE":
            if is_portfolio_mod:
                used = int(board_state.get("portfolio_followup_rounds_used", 0) or 0)
                cap, next_followup_status, sec_name = 1, "PORTFOLIO_FOLLOWUP", "PORTFOLIO"
            else:
                used = int(board_state.get("followup_rounds_used", 0) or 0)
                cap, next_followup_status, sec_name = 2, "FOLLOWUP_DEBATE", "ACADEMIC"
            if used >= cap:
                nxt_hint = "CONVERGE_TO_COMMUNIQUE 进入 ADJUDICATING" if is_portfolio_mod else "ADVANCE_TO_PORTFOLIO 进入算力区 PORTFOLIO_DISCUSSION"
                raise FailClosedError(ERR_LOCKED, f"{sec_name} 区定向质询已达上限 {cap} 轮，请改用 {nxt_hint}")

            normalized_topics: list[dict[str, Any]] = []
            if isinstance(focus_topics, list) and len(focus_topics) > 0:
                if len(focus_topics) > 3:
                    raise FailClosedError(ERR_INVALID_INPUT, "focus_topics 每次至多指定 3 个独立战略焦点")
                for idx, ft in enumerate(focus_topics):
                    if not isinstance(ft, dict):
                        raise FailClosedError(ERR_INVALID_INPUT, f"focus_topics[{idx}] 必须为对象")
                    t_md = str(ft.get("topic_md") or "").strip()
                    t_nodes = list(dict.fromkeys(str(x).strip() for x in (ft.get("target_node_ids") or []) if str(x).strip()))
                    if len(t_md) < 10:
                        raise FailClosedError(ERR_INVALID_INPUT, f"focus_topics[{idx}].topic_md 须 >=10 字")
                    if not 1 <= len(t_nodes) <= 3:
                        raise FailClosedError(ERR_INVALID_INPUT, f"focus_topics[{idx}].target_node_ids 须点名 1–3 名参会代表")
                    bad = [n for n in t_nodes if n not in valid_node_ids]
                    if bad:
                        raise FailClosedError(ERR_INVALID_INPUT, f"focus_topics[{idx}] 点名节点不在参会席中: {bad}")
                    normalized_topics.append({"topic_md": t_md, "target_node_ids": t_nodes})
            else:
                targets_legacy = list(dict.fromkeys(str(x).strip() for x in (target_node_ids or []) if str(x).strip()))
                clean_focus = str(focus_md or "").strip()
                if not 1 <= len(targets_legacy) <= 3:
                    raise FailClosedError(ERR_INVALID_INPUT, "CONTINUE_DEBATE 必须提供 focus_topics（1–3 组）或 target_node_ids（1–3 名参会代表）")
                bad = [t for t in targets_legacy if t not in valid_node_ids]
                if bad:
                    raise FailClosedError(ERR_INVALID_INPUT, f"点名追辩节点不在本场参会席中: {bad}")
                if len(clean_focus) < 10:
                    raise FailClosedError(ERR_INVALID_INPUT, "CONTINUE_DEBATE 必须提供 >=10 字的具体核验焦点 focus_md")
                normalized_topics.append({"topic_md": clean_focus, "target_node_ids": targets_legacy})

            all_targets: list[str] = []
            for ft in normalized_topics:
                for nid in ft["target_node_ids"]:
                    if nid not in all_targets:
                        all_targets.append(nid)
            merged_focus_md = "\n".join(
                f"[议题 {i + 1}]（点名 {', '.join(ft['target_node_ids'])}）：{ft['topic_md']}"
                for i, ft in enumerate(normalized_topics)
            )
            cur_r = int(board_state.get("current_round_no", 2) or 2)
            next_round_no = cur_r + 1
            if is_portfolio_mod:
                board_state["portfolio_followup_rounds_used"] = used + 1
            else:
                board_state["followup_rounds_used"] = used + 1
            board_state["current_section"] = sec_name
            board_state["current_round_no"] = next_round_no
            board_state["pending_followup_targets"] = all_targets
            board_state["responded_followup_targets"] = []
            board_state["focus_topics"] = normalized_topics
            board_state["current_focus_md"] = merged_focus_md
            clean_mid_min = str(minutes_md or "").strip()
            history = list(board_state.get("moderation_history") or [])
            hist_entry: dict[str, Any] = {
                "section": sec_name,
                "round_no": next_round_no,
                "decision": dec,
                "targets": all_targets,
                "focus_topics": normalized_topics,
                "focus_md": merged_focus_md,
                "at": utc_now_iso(),
            }
            if clean_mid_min:
                hist_entry["minutes_md"] = clean_mid_min
            history.append(hist_entry)
            board_state["moderation_history"] = history
            if clean_mid_min:
                conn.execute(
                    "UPDATE wave_conferences SET status = ?, board_state_json = ?, minutes_md = ? WHERE conference_id = ?",
                    (next_followup_status, json.dumps(board_state, ensure_ascii=False), clean_mid_min, conference_id),
                )
            else:
                conn.execute(
                    "UPDATE wave_conferences SET status = ?, board_state_json = ? WHERE conference_id = ?",
                    (next_followup_status, json.dumps(board_state, ensure_ascii=False), conference_id),
                )
            return {
                "question_id": qid,
                "guidance": (
                    f"已开启 {sec_name} 区第 {used + 1}/{cap} 轮多焦点战略质询（round={next_round_no}，共 {len(normalized_topics)} 个议题、点名 {all_targets}）；"
                    f"各代表回应完毕后将自动返回 {'PORTFOLIO_MODERATION' if is_portfolio_mod else 'CHAIR_MODERATION'}。"
                ),
                "data": {
                    "conference_id": str(conference_id),
                    "section": sec_name,
                    "status": next_followup_status,
                    "round_no": next_round_no,
                    "current_round_no": next_round_no,
                    "targets": all_targets,
                    "focus_topics": normalized_topics,
                },
            }

        if dec == "ADVANCE_TO_PORTFOLIO":
            clean_acad_min = str(minutes_md or "").strip()
            if len(clean_acad_min) < 20:
                raise FailClosedError(ERR_INVALID_INPUT, "ADVANCE_TO_PORTFOLIO 必须提供 >=20 字的学术区共识与分歧纪要 minutes_md")
            next_r = transition_academic_to_portfolio(
                board_state,
                academic_minutes_md=clean_acad_min,
                valid_order=valid_order,
                now=utc_now_iso(),
            )
            conn.execute(
                "UPDATE wave_conferences SET minutes_md = ?, board_state_json = ?, status = 'PORTFOLIO_DISCUSSION' WHERE conference_id = ?",
                (clean_acad_min, json.dumps(board_state, ensure_ascii=False), conference_id),
            )
            return {
                "question_id": qid,
                "guidance": (
                    f"学术区纪要已锁存，研讨会正式切入算力区 PORTFOLIO_DISCUSSION（round_no={next_r}，算力区第 1 轮全员开麦）；"
                    "全员完成算力与三池治理讨论后将返回 PORTFOLIO_MODERATION 由您主持收口。"
                ),
                "data": {
                    "conference_id": str(conference_id),
                    "section": "PORTFOLIO",
                    "status": "PORTFOLIO_DISCUSSION",
                    "round_no": next_r,
                    "current_round_no": next_r,
                },
            }

        clean_min = str(minutes_md or "").strip()
        if len(clean_min) < 20:
            raise FailClosedError(ERR_INVALID_INPUT, "CONVERGE_TO_COMMUNIQUE 必须提供 >=20 字的综合会议纪要 minutes_md（无上限）")
        acad_min = str(board_state.get("academic_minutes_md") or "").strip()
        merged_minutes = (
            f"## 学术区纪要\n\n{acad_min}\n\n## 算力区综合纪要\n\n{clean_min}"
            if acad_min and acad_min not in clean_min
            else clean_min
        )
        takeaways: dict[str, list[dict[str, Any]]] = {nid: [] for nid in valid_node_ids if nid}
        all_stmts = _loads_list_local(conf["critiques_ledger_json"])
        author_by_post = {
            int(s.get("post_no") or 0): str(s.get("node_id") or "").strip()
            for s in all_stmts
            if isinstance(s, dict) and s.get("post_no")
        }
        for stmt in all_stmts:
            if int(stmt.get("round", 0) or 0) < 2:
                continue
            matched_targets: set[str] = set()
            for tid in stmt.get("target_node_ids") or []:
                if tid in takeaways:
                    matched_targets.add(str(tid))
            for pno in stmt.get("reply_to_post_nos") or []:
                auth = author_by_post.get(int(pno or 0), "")
                if auth in takeaways and auth != str(stmt.get("node_id") or ""):
                    matched_targets.add(auth)
            for tid in matched_targets:
                takeaways[tid].append(stmt)
            if stmt.get("speech_act") == "CONFIRM_TAKEAWAY" and stmt.get("node_id") in takeaways:
                takeaways[stmt["node_id"]].append(stmt)
        board_state["converged_at"] = utc_now_iso()
        history = list(board_state.get("moderation_history") or [])
        history.append(
            {
                "section": "PORTFOLIO",
                "round_no": int(board_state.get("current_round_no", 1) or 1),
                "decision": dec,
                "minutes_md": clean_min,
                "at": utc_now_iso(),
            }
        )
        board_state["moderation_history"] = history
        conn.execute(
            """
            UPDATE wave_conferences
            SET minutes_md = ?, peer_takeaways_json = ?, board_state_json = ?, status = 'ADJUDICATING'
            WHERE conference_id = ?
            """,
            (merged_minutes, json.dumps(takeaways, ensure_ascii=False), json.dumps(board_state, ensure_ascii=False), conference_id),
        )
        return {
            "question_id": qid,
            "guidance": "双大区讨论均已收口并切至 ADJUDICATING，请在下一拍调用 submit_conference_verdict 签发 11 类正交动作《研讨会公报》。",
            "data": {"conference_id": str(conference_id), "status": "ADJUDICATING"},
        }


def has_pending_review_or_revise_pipeline(conn: sqlite3.Connection, question_id: str) -> bool:
    """检查子题是否仍有在途盲审队列或待消化/在跑退修纯叶子（防止全树自然休耕抢在最后一张稿件盲审落定前过早开会）。"""
    qid = str(question_id)
    rev = conn.execute(
        """
        SELECT 1 FROM review_queue
        WHERE question_id = ?
          AND review_status NOT IN (
            'CLOSED_ACCEPTED', 'CLOSED_TREE_VERIFIED', 'CLOSED_REFUTED',
            'CLOSED_REVISE', 'CLOSED_LOW_VALUE', 'CLOSED_DUPLICATE'
          )
        LIMIT 1
        """,
        (qid,),
    ).fetchone()
    if rev is not None:
        return True
    rev_leaf = conn.execute(
        """
        SELECT 1 FROM lineage_nodes
        WHERE question_id = ?
          AND COALESCE(is_revise_leaf, 0) = 1
          AND node_status IN ('EXPLORING', 'ACTIVE_REVISING', 'AWAITING_TRIAGE')
        LIMIT 1
        """,
        (qid,),
    ).fetchone()
    if rev_leaf is not None:
        return True
    rev_lead = conn.execute(
        """
        SELECT 1 FROM tree_frontier_leads
        WHERE question_id = ? AND status = 'OPEN' AND COALESCE(lead_kind, '') = 'REVISE_MANUSCRIPT'
        LIMIT 1
        """,
        (qid,),
    ).fetchone()
    return rev_lead is not None


def fallow_already_met_without_new_progress(conn: sqlite3.Connection, question_id: str) -> bool:
    """防全树休耕/人类驳回 CANCELLED 后零产出连环重开空会：仅当已有已结束会议且会后 0 新节点/0 正槽/0 新审稿/0 新工单时返回 True。"""
    qid = str(question_id)
    last = conn.execute(
        "SELECT status, created_at, completed_at FROM wave_conferences "
        "WHERE question_id = ? AND status IN ('COMPLETED', 'CANCELLED', 'FAILED', 'EXPIRED') "
        "ORDER BY wave_no DESC LIMIT 1",
        (qid,),
    ).fetchone()
    if last is None:
        return False
    qrow = conn.execute(
        "SELECT completed_nodes_since_last_conference FROM subproblem_runtime_state WHERE question_id = ?", (qid,)
    ).fetchone()
    if qrow is not None and int(qrow["completed_nodes_since_last_conference"] or 0) > 0:
        return False
    slot_sum = int(
        conn.execute(
            "SELECT COALESCE(SUM(slot_quota), 0) AS s FROM method_families WHERE question_id = ? AND family_status = 'ACTIVE'",
            (qid,),
        ).fetchone()["s"]
        or 0
    )
    if slot_sum > 0 or has_pending_review_or_revise_pipeline(conn, qid):
        return False
    since = str(last["completed_at"] or last["created_at"] or "")
    if since:
        if conn.execute("SELECT 1 FROM review_queue WHERE question_id = ? AND updated_at > ? LIMIT 1", (qid, since)).fetchone():
            return False
        if conn.execute("SELECT 1 FROM tree_frontier_leads WHERE question_id = ? AND status = 'OPEN' AND created_at > ? LIMIT 1", (qid, since)).fetchone():
            return False
    return True
