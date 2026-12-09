"""GreatWall Agent v0.4.4-alpha.1 双场无主席海报研讨会与三席算力制衡状态机。

核心流转（零学术主席 · 盲对称双场 · R2 微批次自然拥挤度 · 三席旁观算力制衡）：
1. `SESSION1_R1_POSTERS`（一线封存 Fork + 2 位平等跨界客座学者，全员异步背靠背挂海报；支持 >=80% 长尾宽裕推进）
2. `SESSION1_R2_VISITING`（按人数随机分 1–3 微批次并发逛摊；后批仅看洗牌去光环目录与纯事实 visit_count，绝不透传前批评论全文）
3. `SESSION1_R3_CHECKOUT`（全员并发独立提交无上下文自包含《反共识结账笔记》）
4. `SESSION1_MINUTES`（`library_chronicler` 精读第一场并撰写 1,200–2,500 字《第一场研讨会讨论纪要》入库，自动切第二场）
5. `SESSION2_R1_POSTERS` -> `SESSION2_R2_VISITING` -> `SESSION2_R3_CHECKOUT`（重新只读 Fork，自然绕开第一场已议脉络）
6. `PORTFOLIO_COUNCIL`（2 位从未参会的异构独立旁观官背靠背提交 `PORTFOLIO_ADVICE`）
7. `ADJUDICATING`（第 3 位无状态算力终局决策官等权审阅两场结账与两份建议，一次性签发《资助公报》落库）
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import random
import sqlite3
from typing import Any

from ..db.enums import ALLOWED_CONFERENCE_SPEECH_ACTS
from ..db_schema import ERR_INVALID_INPUT, ERR_LOCKED, ERR_NOT_FOUND, FailClosedError, rw_immediate_tx, utc_now_iso

DUAL_POSTER_STATUSES = frozenset(
    {
        "SESSION1_R1_POSTERS",
        "SESSION1_R2_VISITING",
        "SESSION1_R3_CHECKOUT",
        "SESSION1_MINUTES",
        "SESSION2_R1_POSTERS",
        "SESSION2_R2_VISITING",
        "SESSION2_R3_CHECKOUT",
        "PORTFOLIO_COUNCIL",
    }
)

# 面向一切开放科学问题通用的高品味常驻开放问题（绝不剧透是否存在第二场）
DEFAULT_POSTER_OPEN_QUESTIONS: tuple[str, ...] = (
    "直视反常与本质：这一波亲手推演或实验下来，什么结果最出乎你的意料——或者哪一个平时容易被顺手归为噪声或例外的细节，最让你隐隐觉得现有解释其实不对劲？剥掉各自的实现细节与术语外壳，我们此刻真正面对的核心困难到底长什么样？",
    "松动共享的隐含前提：退后一步端详全院这几条看似分叉的路线，有没有哪一条大家都默许为理所当然的前提、表征方式或约束，其实从来没有人真正检验过？如果把它松开或拿掉，原题会露出什么不同的结构？",
    "打捞沉睡的火种与清理旧坑：扫一眼各棵树上安静躺着的夜科学猜想、长期悬而未决的开放线索，以及书架上没人动过的外藏文献 [R###]——有哪一条看似粗糙或冷门的念头，和眼下的实证碰在一起值得认真试跑？哪些旧线索其实已经被交叉证死，该体面结案别让后代重踩？",
)

_R1_ALLOWED_ACTS = frozenset({"POSTER", "PROPOSE_AND_SELF_AUDIT"})
_R2_ALLOWED_ACTS = frozenset({"VISIT_NOTE", "ENDORSE_AND_OFFER", "CRITIQUE_SEAM", "WARN_STREETLIGHT", "CONFIRM_TAKEAWAY"})
_R3_ALLOWED_ACTS = frozenset({"CHECKOUT", "CONFIRM_TAKEAWAY", "ENDORSE_AND_OFFER", "CRITIQUE_SEAM", "WARN_STREETLIGHT"})
_PORTFOLIO_ALLOWED_ACTS = frozenset({"PORTFOLIO_ADVICE", "PROPOSE_AND_SELF_AUDIT"})


def is_dual_poster_conference(board_state: dict[str, Any] | None, status: str = "") -> bool:
    """判断当前研讨会是否运行于 v0.4.4-alpha.1 双场无主席海报 + 三席制衡模式。"""
    if str(status or "") in DUAL_POSTER_STATUSES:
        return True
    if isinstance(board_state, dict) and str(board_state.get("conference_mode") or "") == "dual_poster_council":
        return True
    return False


def build_default_academic_advisors(count: int = 2) -> list[dict[str, Any]]:
    """生成一等跨界客座理论学者席位元数据（不向 lineage_nodes 插入任何假节点）。"""
    n = max(0, min(4, int(count or 0)))
    names = ("alpha", "beta", "gamma", "delta")
    labels = ("客座理论学者 α", "客座理论学者 β", "客座理论学者 γ", "客座理论学者 δ")
    return [
        {
            "node_id": f"advisor_{names[i]}",
            "branch_id": f"advisory:{names[i]}",
            "family_id": "",
            "generation": 1,
            "branch_kind": "EXTERNAL_ADVISOR",
            "seat_kind": "ACADEMIC_ADVISOR",
            "is_external_advisor": True,
            "display_label": labels[i],
        }
        for i in range(n)
    ]


def build_default_portfolio_advisors(count: int = 2) -> list[dict[str, Any]]:
    """生成三席算力制衡中的前两席独立旁观建议官（从未在学术场发言，杜绝裁判兼运动员）。"""
    n = max(0, min(3, int(count or 0)))
    names = ("alpha", "beta", "gamma")
    labels = ("独立旁观建议官 α", "独立旁观建议官 β", "独立旁观建议官 γ")
    return [
        {
            "node_id": f"council_{names[i]}",
            "branch_id": f"council:{names[i]}",
            "family_id": "",
            "generation": 1,
            "branch_kind": "PORTFOLIO_ADVISOR",
            "seat_kind": "PORTFOLIO_ADVISOR",
            "is_portfolio_advisor": True,
            "display_label": labels[i],
        }
        for i in range(n)
    ]


def compute_r2_batches(participant_ids: list[str], *, seed_key: str) -> list[list[str]]:
    """按参会规模随机打散切分 R2 微批次：N<=8 -> 1 批；9–18 -> 2 批；>=19 -> 3 批。"""
    ids = [str(x) for x in participant_ids if str(x).strip()]
    n = len(ids)
    if n == 0:
        return []
    batch_count = 1 if n <= 8 else (2 if n <= 18 else 3)
    rng = random.Random(int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:12], 16))
    shuffled = list(ids)
    rng.shuffle(shuffled)
    if batch_count == 1:
        return [shuffled]
    batches: list[list[str]] = [[] for _ in range(batch_count)]
    for idx, nid in enumerate(shuffled):
        batches[idx % batch_count].append(nid)
    return [b for b in batches if b]


def init_dual_poster_board_state(
    *,
    frontier_node_ids: list[str],
    advisor_count: int = 2,
    portfolio_advisor_count: int = 2,
) -> dict[str, Any]:
    """初始化 v0.4.4-alpha.1 双场无主席海报 + 三席算力制衡状态机。"""
    frontiers = [str(x) for x in frontier_node_ids if str(x).strip()]
    advisors = build_default_academic_advisors(advisor_count)
    councils = build_default_portfolio_advisors(portfolio_advisor_count)
    all_academic_ids = [*frontiers, *(a["node_id"] for a in advisors)]
    return {
        "conference_mode": "dual_poster_council",
        "session_no": 1,
        "phase": "R1_POSTERS",
        "current_section": "ACADEMIC",
        "current_round_no": 1,
        "section_round": 1,
        "section_max_rounds": 3,
        "max_discussion_rounds": 3,
        "mandatory_rounds_per_section": 3,
        "frontier_node_ids": frontiers,
        "academic_advisors": advisors,
        "portfolio_advisors": councils,
        "active_speakers": list(all_academic_ids),
        "session1_absent_nodes": [],
        "session2_absent_nodes": [],
        "r2_batches": [],
        "r2_current_batch_idx": 0,
        "r2_visit_counts": {},
        "session1_minutes_md": "",
        "session1_minutes_survey_id": None,
        "posts": [],
        "ready_nodes": [],
        "woken_targets": [],
        "followup_rounds_used": 0,
        "portfolio_followup_rounds_used": 0,
        "context_guard_triggered": False,
        "context_guard_notes": [],
        "pending_followup_targets": [],
        "responded_followup_targets": [],
        "focus_topics": [],
        "moderation_history": [],
    }


def collect_dual_poster_seat_meta(
    participants: list[dict[str, Any]],
    board_state: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """汇总全部合法发言席位（一线封存节点 + 客座理论学者 + 算力旁观建议官）。"""
    out: dict[str, dict[str, Any]] = {}
    for p in participants or []:
        if isinstance(p, dict) and p.get("node_id"):
            out[str(p["node_id"])] = dict(p)
    for adv in board_state.get("academic_advisors") or []:
        if isinstance(adv, dict) and adv.get("node_id"):
            out[str(adv["node_id"])] = dict(adv)
    for c in board_state.get("portfolio_advisors") or []:
        if isinstance(c, dict) and c.get("node_id"):
            out[str(c["node_id"])] = dict(c)
    return out


def _session_academic_roster(participants: list[dict[str, Any]], board_state: dict[str, Any]) -> list[str]:
    frontiers = [str(p["node_id"]) for p in (participants or []) if isinstance(p, dict) and p.get("node_id")]
    advisors = [str(a["node_id"]) for a in (board_state.get("academic_advisors") or []) if isinstance(a, dict) and a.get("node_id")]
    seen: set[str] = set()
    ordered: list[str] = []
    for nid in (*frontiers, *advisors):
        if nid not in seen:
            seen.add(nid)
            ordered.append(nid)
    return ordered


def _expected_round_and_phase(cur_status: str) -> tuple[int, int, str, int]:
    """返回 `(session_no, expected_global_round, section, section_round)`。"""
    mapping = {
        "SESSION1_R1_POSTERS": (1, 1, "ACADEMIC", 1),
        "SESSION1_R2_VISITING": (1, 2, "ACADEMIC", 2),
        "SESSION1_R3_CHECKOUT": (1, 3, "ACADEMIC", 3),
        "SESSION2_R1_POSTERS": (2, 4, "ACADEMIC", 1),
        "SESSION2_R2_VISITING": (2, 5, "ACADEMIC", 2),
        "SESSION2_R3_CHECKOUT": (2, 6, "ACADEMIC", 3),
        "PORTFOLIO_COUNCIL": (0, 7, "PORTFOLIO", 1),
    }
    if cur_status not in mapping:
        raise FailClosedError(ERR_LOCKED, f"会议当前状态为 {cur_status}，此刻不接受发言提交")
    return mapping[cur_status]


def validate_poster_statement_admission(
    *,
    cur_status: str,
    round_no: int,
    node_id: str,
    speech_act: str,
    participants: list[dict[str, Any]],
    board_state: dict[str, Any],
) -> tuple[int, str, int, str]:
    """校验双场海报与三席制衡阶段的发言准入，返回 `(session_no, section, section_round, normalized_act)`。"""
    if type(round_no) is not int or not 1 <= round_no <= 32:
        raise FailClosedError(ERR_INVALID_INPUT, "研讨会轮次 round_no 须为 1–32 的整数")
    session_no, exp_round, section, sec_round = _expected_round_and_phase(cur_status)
    # 兼容第二场若模型按场内轮次传 1/2/3 时自动校验：严格要求全局轮次（或场内轮次不匹配时给出清晰提示）
    if round_no != exp_round:
        raise FailClosedError(
            ERR_LOCKED,
            f"会议当前处于 {cur_status}，本轮全局 round_no 应为 {exp_round}（实收 {round_no}）",
        )

    act_u = str(speech_act or "").strip().upper()
    if cur_status == "PORTFOLIO_COUNCIL":
        council_ids = [
            str(c["node_id"]) for c in (board_state.get("portfolio_advisors") or []) if isinstance(c, dict) and c.get("node_id")
        ]
        if node_id not in council_ids:
            raise FailClosedError(ERR_LOCKED, f"席位 {node_id!r} 不在独立算力旁观建议席 {council_ids} 中（学术参会者不可兼任算力裁判）")
        if not act_u:
            act_u = "PORTFOLIO_ADVICE"
        if act_u not in ALLOWED_CONFERENCE_SPEECH_ACTS or act_u not in _PORTFOLIO_ALLOWED_ACTS:
            raise FailClosedError(ERR_INVALID_INPUT, f"PORTFOLIO_COUNCIL 阶段须使用 speech_act='PORTFOLIO_ADVICE'（实收 {speech_act!r}）")
        return session_no, section, sec_round, act_u

    roster = _session_academic_roster(participants, board_state)
    if node_id not in roster:
        raise FailClosedError(ERR_LOCKED, f"席位 {node_id!r} 不在本场学术研讨会参展名单中")

    absent_key = "session1_absent_nodes" if session_no == 1 else "session2_absent_nodes"
    absent_set = {str(x) for x in (board_state.get(absent_key) or [])}
    if sec_round >= 2 and node_id in absent_set:
        raise FailClosedError(ERR_LOCKED, f"席位 {node_id!r} 在本场第 1 轮已超时缺席，不参与本场后续轮次")

    if sec_round == 1:
        if not act_u:
            act_u = "POSTER"
        if act_u not in ALLOWED_CONFERENCE_SPEECH_ACTS or act_u not in _R1_ALLOWED_ACTS:
            raise FailClosedError(ERR_INVALID_INPUT, f"第 1 轮挂海报须使用 speech_act='POSTER'（实收 {speech_act!r}）")
    elif sec_round == 2:
        batches = board_state.get("r2_batches") or []
        bidx = int(board_state.get("r2_current_batch_idx") or 0)
        if batches and 0 <= bidx < len(batches):
            cur_batch = {str(x) for x in batches[bidx]}
            if node_id not in cur_batch:
                raise FailClosedError(ERR_LOCKED, f"当前处于第 {bidx + 1}/{len(batches)} 逛摊微批次，尚未轮到席位 {node_id!r}")
        if not act_u:
            act_u = "VISIT_NOTE"
        if act_u not in ALLOWED_CONFERENCE_SPEECH_ACTS or act_u not in _R2_ALLOWED_ACTS:
            raise FailClosedError(ERR_INVALID_INPUT, f"第 2 轮逛摊须使用 speech_act='VISIT_NOTE'（实收 {speech_act!r}）")
    else:
        if not act_u:
            act_u = "CHECKOUT"
        if act_u not in ALLOWED_CONFERENCE_SPEECH_ACTS or act_u not in _R3_ALLOWED_ACTS:
            raise FailClosedError(ERR_INVALID_INPUT, f"第 3 轮结账须使用 speech_act='CHECKOUT'（实收 {speech_act!r}）")

    return session_no, section, sec_round, act_u


def _enter_r2_visiting(
    *,
    conference_id: str,
    session_no: int,
    present_ids: list[str],
    r1_posts: list[dict[str, Any]],
    board_state: dict[str, Any],
) -> str:
    """将当前场次切入 R2 微批次逛摊态并初始化 visit_counts。"""
    batches = compute_r2_batches(present_ids, seed_key=f"{conference_id}:s{session_no}")
    next_round = 2 if session_no == 1 else 5
    visit_counts = {str(int(p.get("post_no") or 0)): 0 for p in r1_posts if int(p.get("post_no") or 0) > 0}
    board_state["session_no"] = session_no
    board_state["phase"] = "R2_VISITING"
    board_state["current_section"] = "ACADEMIC"
    board_state["current_round_no"] = next_round
    board_state["section_round"] = 2
    board_state["r2_batches"] = batches
    board_state["r2_current_batch_idx"] = 0
    board_state["r2_visit_counts"] = visit_counts
    board_state["active_speakers"] = list(batches[0]) if batches else list(present_ids)
    return "SESSION1_R2_VISITING" if session_no == 1 else "SESSION2_R2_VISITING"


def advance_poster_board_after_statement(
    *,
    conference_id: str,
    cur_status: str,
    session_no: int,
    round_no: int,
    section_round: int,
    participants: list[dict[str, Any]],
    posts: list[dict[str, Any]],
    board_state: dict[str, Any],
) -> str:
    """单条发言落盘后推进双场无主席海报 + 三席算力制衡状态机。"""
    roster = _session_academic_roster(participants, board_state)
    absent_key = "session1_absent_nodes" if session_no == 1 else "session2_absent_nodes"
    absent_set = {str(x) for x in (board_state.get(absent_key) or [])}
    present_ids = [nid for nid in roster if nid not in absent_set]

    cur_round_posts = [p for p in posts if int(p.get("round") or 0) == round_no]
    cur_speakers = {str(p.get("node_id") or "") for p in cur_round_posts}

    if cur_status in ("SESSION1_R1_POSTERS", "SESSION2_R1_POSTERS"):
        if set(present_ids) <= cur_speakers:
            return _enter_r2_visiting(
                conference_id=conference_id,
                session_no=session_no,
                present_ids=present_ids,
                r1_posts=cur_round_posts,
                board_state=board_state,
            )
        return cur_status

    if cur_status in ("SESSION1_R2_VISITING", "SESSION2_R2_VISITING"):
        batches = list(board_state.get("r2_batches") or [])
        if not batches:
            batches = [present_ids]
            board_state["r2_batches"] = batches
        bidx = int(board_state.get("r2_current_batch_idx") or 0)
        cur_batch = [str(x) for x in batches[bidx]] if 0 <= bidx < len(batches) else present_ids
        if not (set(cur_batch) <= cur_speakers):
            return cur_status

        # 批内全部交齐后，仅按本批帖文的 reply_to_post_nos / target_node_ids 原子累加纯事实 visit_count
        r1_round = 1 if session_no == 1 else 4
        r1_post_by_node = {
            str(p.get("node_id") or ""): str(int(p.get("post_no") or 0))
            for p in posts
            if int(p.get("round") or 0) == r1_round
        }
        r1_post_nos = set(r1_post_by_node.values())
        visit_counts = dict(board_state.get("r2_visit_counts") or {})
        for pno in r1_post_nos:
            visit_counts.setdefault(pno, 0)
        for item in cur_round_posts:
            if str(item.get("node_id") or "") not in set(cur_batch):
                continue
            touched: set[str] = set()
            for rno in item.get("reply_to_post_nos") or []:
                s_rno = str(int(rno))
                if s_rno in r1_post_nos:
                    touched.add(s_rno)
            for tgt in item.get("target_node_ids") or []:
                mapped = r1_post_by_node.get(str(tgt or ""))
                if mapped:
                    touched.add(mapped)
            for pno in touched:
                visit_counts[pno] = int(visit_counts.get(pno, 0)) + 1
        board_state["r2_visit_counts"] = visit_counts

        if bidx + 1 < len(batches):
            board_state["r2_current_batch_idx"] = bidx + 1
            board_state["active_speakers"] = list(batches[bidx + 1])
            return cur_status

        next_round = 3 if session_no == 1 else 6
        board_state["phase"] = "R3_CHECKOUT"
        board_state["current_round_no"] = next_round
        board_state["section_round"] = 3
        board_state["active_speakers"] = list(present_ids)
        return "SESSION1_R3_CHECKOUT" if session_no == 1 else "SESSION2_R3_CHECKOUT"

    if cur_status in ("SESSION1_R3_CHECKOUT", "SESSION2_R3_CHECKOUT"):
        if not (set(present_ids) <= cur_speakers):
            return cur_status
        if session_no == 1:
            board_state["phase"] = "SESSION1_MINUTES"
            board_state["active_speakers"] = []
            return "SESSION1_MINUTES"
        councils = [
            str(c["node_id"]) for c in (board_state.get("portfolio_advisors") or []) if isinstance(c, dict) and c.get("node_id")
        ]
        board_state["session_no"] = 0
        board_state["phase"] = "PORTFOLIO_COUNCIL"
        board_state["current_section"] = "PORTFOLIO"
        board_state["current_round_no"] = 7
        board_state["section_round"] = 1
        board_state["active_speakers"] = list(councils)
        return "PORTFOLIO_COUNCIL" if councils else "ADJUDICATING"

    if cur_status == "PORTFOLIO_COUNCIL":
        councils = [
            str(c["node_id"]) for c in (board_state.get("portfolio_advisors") or []) if isinstance(c, dict) and c.get("node_id")
        ]
        if set(councils) <= cur_speakers:
            board_state["phase"] = "ADJUDICATING"
            board_state["active_speakers"] = []
            return "ADJUDICATING"
        return cur_status

    return cur_status


def finalize_r1_posters_graceful_timeout(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    absent_node_ids: list[str] | None = None,
) -> dict[str, Any]:
    """R1 异步长尾宽裕推进：只要已落盘席位 >= 80%（且 >= 2 位），记录缺席并优雅推进至 R2，避免单席掉线死锁。"""
    cid = str(conference_id or "").strip()
    if not cid:
        raise FailClosedError(ERR_INVALID_INPUT, "conference_id 不能为空")
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {cid!r} 不存在")
        cur_status = str(conf["status"] or "")
        if cur_status not in ("SESSION1_R1_POSTERS", "SESSION2_R1_POSTERS"):
            return {"conference_id": cid, "status": cur_status, "transitioned": False}
        board_state = json.loads(conf["board_state_json"] or "{}")
        participants = json.loads(conf["participant_nodes_json"] or "[]")
        session_no = 1 if cur_status == "SESSION1_R1_POSTERS" else 2
        r1_round = 1 if session_no == 1 else 4
        posts = list(board_state.get("posts") or [])
        r1_posts = [p for p in posts if int(p.get("round") or 0) == r1_round]
        spoken = {str(p.get("node_id") or "") for p in r1_posts}
        roster = _session_academic_roster(participants, board_state)
        missing = [nid for nid in roster if nid not in spoken]
        if absent_node_ids:
            req_abs = {str(x) for x in absent_node_ids}
            missing = [nid for nid in missing if nid in req_abs]
        total = max(1, len(roster))
        if len(spoken) < 2 or (len(spoken) / float(total)) < 0.80:
            return {
                "conference_id": cid,
                "status": cur_status,
                "transitioned": False,
                "reason": f"INSUFFICIENT_QUORUM:{len(spoken)}/{total}",
            }
        absent_key = "session1_absent_nodes" if session_no == 1 else "session2_absent_nodes"
        board_state[absent_key] = missing
        present_ids = [nid for nid in roster if nid in spoken]
        next_status = _enter_r2_visiting(
            conference_id=cid,
            session_no=session_no,
            present_ids=present_ids,
            r1_posts=r1_posts,
            board_state=board_state,
        )
        conn.execute(
            "UPDATE wave_conferences SET status = ?, board_state_json = ? WHERE conference_id = ?",
            (next_status, json.dumps(board_state, ensure_ascii=False), cid),
        )
    return {
        "conference_id": cid,
        "status": next_status,
        "transitioned": True,
        "absent_nodes": missing,
        "present_count": len(present_ids),
    }


def record_session1_memo_only(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    memo_md: str,
    survey_id: str | None = None,
) -> dict[str, Any]:
    """在 `SESSION1_MINUTES` 落盘第一份《第一场详尽备忘录》（专供图书馆与独立算力小局），暂不推进第二场。"""
    cid = str(conference_id or "").strip()
    clean_memo = str(memo_md or "").strip()
    if len(clean_memo) < 80:
        raise FailClosedError(ERR_INVALID_INPUT, f"第一场详尽备忘录过短（实收 {len(clean_memo)} 字），至少需要 80 字")
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {cid!r} 不存在")
        cur_status = str(conf["status"] or "")
        if cur_status != "SESSION1_MINUTES":
            return {"conference_id": cid, "status": cur_status, "memo_recorded": False, "transitioned": False}
        board_state = json.loads(conf["board_state_json"] or "{}")
        board_state["session1_memo_md"] = clean_memo
        board_state["session1_memo_survey_id"] = str(survey_id or "").strip() or None
        board_state["session1_memo_at"] = now
        # 同步保留至 session1_minutes_md 与 minutes_md 供独立算力小局无损审阅
        board_state["session1_minutes_md"] = clean_memo
        board_state["session1_minutes_survey_id"] = str(survey_id or "").strip() or None
        conn.execute(
            "UPDATE wave_conferences SET minutes_md = ?, board_state_json = ? WHERE conference_id = ?",
            (clean_memo, json.dumps(board_state, ensure_ascii=False), cid),
        )
    return {
        "conference_id": cid,
        "status": "SESSION1_MINUTES",
        "memo_recorded": True,
        "transitioned": False,
        "survey_id": board_state["session1_memo_survey_id"],
        "memo_chars": len(clean_memo),
    }


def record_session1_minutes_and_advance(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    minutes_md: str,
    survey_id: str | None = None,
    is_session2_brief: bool = False,
) -> dict[str, Any]:
    """在 `SESSION1_MINUTES` 落盘《第一场讨论纪要》或《第二场轻导引》并原子切入第二场 `SESSION2_R1_POSTERS`。"""
    cid = str(conference_id or "").strip()
    clean_min = str(minutes_md or "").strip()
    if len(clean_min) < 80:
        raise FailClosedError(ERR_INVALID_INPUT, f"第一场讨论纪要/轻导引过短（实收 {len(clean_min)} 字），至少需要 80 字")
    now = utc_now_iso()
    with rw_immediate_tx(conn):
        conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone()
        if conf is None:
            raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {cid!r} 不存在")
        cur_status = str(conf["status"] or "")
        if cur_status != "SESSION1_MINUTES":
            return {"conference_id": cid, "status": cur_status, "transitioned": False}
        board_state = json.loads(conf["board_state_json"] or "{}")
        participants = json.loads(conf["participant_nodes_json"] or "[]")
        roster = _session_academic_roster(participants, board_state)
        sid_clean = str(survey_id or "").strip() or None
        if is_session2_brief:
            board_state["session2_brief_md"] = clean_min
            board_state["session2_brief_survey_id"] = sid_clean
            board_state["session2_brief_at"] = now
            # 若已落盘第一份详尽备忘录，保留其供独立算力小局使用；否则兜底以本篇填充
            if not str(board_state.get("session1_minutes_md") or "").strip():
                board_state["session1_minutes_md"] = clean_min
                board_state["session1_minutes_survey_id"] = sid_clean
        else:
            board_state["session1_minutes_md"] = clean_min
            board_state["session1_minutes_survey_id"] = sid_clean
            board_state["session2_brief_md"] = clean_min
            board_state["session2_brief_survey_id"] = sid_clean
        board_state["session1_minutes_at"] = now
        board_state["session_no"] = 2
        board_state["phase"] = "R1_POSTERS"
        board_state["current_section"] = "ACADEMIC"
        board_state["current_round_no"] = 4
        board_state["section_round"] = 1
        board_state["r2_batches"] = []
        board_state["r2_current_batch_idx"] = 0
        board_state["r2_visit_counts"] = {}
        board_state["session2_absent_nodes"] = []
        board_state["active_speakers"] = list(roster)
        stored_minutes_col = str(board_state.get("session1_memo_md") or board_state.get("session1_minutes_md") or clean_min)
        conn.execute(
            "UPDATE wave_conferences SET status = 'SESSION2_R1_POSTERS', minutes_md = ?, board_state_json = ? WHERE conference_id = ?",
            (stored_minutes_col, json.dumps(board_state, ensure_ascii=False), cid),
        )
    return {
        "conference_id": cid,
        "status": "SESSION2_R1_POSTERS",
        "transitioned": True,
        "is_session2_brief": is_session2_brief,
        "survey_id": sid_clean,
        "minutes_chars": len(clean_min),
    }


def extract_family_checkout_notes(
    board_state: dict[str, Any],
    participants: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """按 family_id 提取两场 R3《反共识结账笔记》，彻底修复封存节点开会 -> 后代跳空传承断层。"""
    fam_by_node = {
        str(p.get("node_id") or ""): str(p.get("family_id") or "").strip()
        for p in (participants or [])
        if isinstance(p, dict) and p.get("node_id")
    }
    out: dict[str, list[dict[str, Any]]] = {}
    for p in board_state.get("posts") or []:
        if not isinstance(p, dict):
            continue
        rno = int(p.get("round") or 0)
        act = str(p.get("speech_act") or "").upper()
        if rno not in (3, 6) and act != "CHECKOUT":
            continue
        nid = str(p.get("node_id") or "")
        fid = str(p.get("family_id") or fam_by_node.get(nid) or "").strip()
        if not fid:
            continue
        stmt = str(p.get("statement_md") or "").strip()
        if not stmt:
            continue
        out.setdefault(fid, []).append(
            {
                "session_no": 1 if rno == 3 else (2 if rno == 6 else int(p.get("session_no") or 1)),
                "node_id": nid,
                "family_id": fid,
                "post_no": int(p.get("post_no") or 0),
                "statement_md": stmt[:12000],
            }
        )
    return out


def project_wave_checkout_notes_to_worktree(
    wt_path: Path,
    *,
    wave_no: int,
    family_id: str,
    fam_notes: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str | None]:
    """回归类 GitHub 小文件按需读取：每位前辈的 R3 结账手记各投影为独立只读小文件（2–6 KB，彻底免疫 50 KB read 静默截断），
    并在 `.greatwall_donors/_wave_<W>_checkout_notes.md` 生成紧凑目录索引页；MCP 仅返回轻量目录。"""
    if not fam_notes:
        return [], None
    w_no = int(wave_no)
    index_rel = f".greatwall_donors/_wave_{w_no}_checkout_notes.md"
    notes_dir_name = f"_wave_{w_no}_checkout_notes"
    written_rel: str | None = None
    index_lines: list[str] = [
        f"# Wave {w_no} 研讨会前辈反共识结账手记目录（学派 `{family_id}` 及双亲传承）",
        "",
        "> 为避免大文件整读触发 50 KB 截断或冷启动灌爆上下文，每位参会前辈的完整无损 R3 手记均已拆分为独立小文件存放在 `.greatwall_donors/"
        + notes_dir_name
        + "/` 下，请按需直接 `read` 对应的独立文件路径。",
        "",
        "| 场次 | 参会前辈节点 | 来源学派 | 帖号 | 字数 | 独立小文件路径（直接 `read`） | 摘要预览 |",
        "|---|---|---|---|---:|---|---|",
    ]
    light_index: list[dict[str, Any]] = []
    file_payloads: list[tuple[str, str]] = []
    used_names: set[str] = set()
    for idx, item in enumerate(fam_notes, start=1):
        if not isinstance(item, dict):
            continue
        stmt = str(item.get("statement_md") or "").strip()
        if not stmt:
            continue
        s_no = int(item.get("session_no") or 1)
        nid = str(item.get("node_id") or f"seat_{idx}").strip()
        src_fid = str(item.get("family_id") or family_id).strip()
        p_no = int(item.get("post_no") or 0)
        safe_nid = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in nid)[:48] or f"seat_{idx}"
        fname = f"s{s_no}_{safe_nid}_p{p_no}.md"
        if fname in used_names:
            fname = f"s{s_no}_{safe_nid}_p{p_no}_{idx}.md"
        used_names.add(fname)
        item_rel = f".greatwall_donors/{notes_dir_name}/{fname}"
        preview = " ".join(stmt.split())[:180].replace("|", "/")
        light_index.append(
            {
                "session_no": s_no,
                "node_id": nid,
                "family_id": src_fid,
                "post_no": p_no,
                "chars": len(stmt),
                "rel_path": item_rel,
                "preview": preview,
            }
        )
        index_lines.append(
            f"| 第 {s_no} 场 | `{nid}` | `{src_fid}` | `#{p_no}` | {len(stmt)} | `{item_rel}` | {preview[:72]} |"
        )
        file_body = "\n".join(
            [
                f"# Wave {w_no} · 第 {s_no} 场反共识结账手记 · `{nid}`",
                "",
                f"- 来源学派：`{src_fid}` | 帖号：`#{p_no}` | 字符数：{len(stmt)}",
                "",
                stmt,
                "",
            ]
        )
        file_payloads.append((fname, file_body))
    if light_index and wt_path.exists():
        try:
            donors_dir = wt_path / ".greatwall_donors"
            notes_dir = donors_dir / notes_dir_name
            notes_dir.mkdir(parents=True, exist_ok=True)
            for fname, fbody in file_payloads:
                (notes_dir / fname).write_text(fbody, encoding="utf-8")
            (donors_dir / f"_wave_{w_no}_checkout_notes.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")
            written_rel = index_rel
        except OSError:
            written_rel = None
    return light_index, written_rel


def append_dual_poster_statement_in_tx(
    conn: sqlite3.Connection,
    *,
    conf: sqlite3.Row,
    conference_id: str,
    node_id: str,
    round_no: int,
    clean_stmt: str,
    targets: list[str],
    reply_nos: list[int],
    speech_act: str,
    ideas: list[str],
    now: str,
) -> dict[str, Any]:
    """在已开启的 IMMEDIATE 事务中写入一条双场海报/三席制衡发言并推进状态机。"""
    cur_status = str(conf["status"] or "")
    participants = json.loads(conf["participant_nodes_json"] or "[]")
    board_state = json.loads(conf["board_state_json"] or "{}") if "board_state_json" in conf.keys() else {}
    if not isinstance(board_state, dict):
        board_state = {}
    posts = list(board_state.get("posts") or [])
    ledger = json.loads(conf["critiques_ledger_json"] or "[]")

    seat_meta = collect_dual_poster_seat_meta(participants, board_state)
    session_no, section, section_round, norm_act = validate_poster_statement_admission(
        cur_status=cur_status,
        round_no=round_no,
        node_id=node_id,
        speech_act=speech_act,
        participants=participants,
        board_state=board_state,
    )

    clean_targets = [t for t in targets if t != node_id]
    valid_seat_ids = set(seat_meta.keys())
    if set(clean_targets) - valid_seat_ids:
        raise FailClosedError(ERR_INVALID_INPUT, "target_node_ids 包含不在本次研讨会席位名单中的节点")

    existing_post_nos = {int(p.get("post_no") or 0) for p in posts}
    if reply_nos:
        missing_nos = [n for n in reply_nos if n not in existing_post_nos]
        if missing_nos:
            raise FailClosedError(ERR_INVALID_INPUT, f"reply_to_post_nos 引用了不存在的帖号: {missing_nos}")

    if any(int(item.get("round", 0)) == round_no and str(item.get("node_id")) == node_id for item in ledger):
        raise FailClosedError(ERR_LOCKED, f"席位 {node_id!r} 在第 {round_no} 轮已提交过发言")

    next_post_no = max(existing_post_nos, default=0) + 1
    meta = seat_meta.get(node_id) or {}
    entry = {
        "post_no": next_post_no,
        "round": round_no,
        "session_no": session_no,
        "section": section,
        "section_round": section_round,
        "node_id": node_id,
        "family_id": str(meta.get("family_id") or ""),
        "seat_kind": str(meta.get("seat_kind") or "FRONTIER"),
        "target_node_ids": clean_targets,
        "reply_to_post_nos": reply_nos,
        "speech_act": norm_act,
        "statement_md": clean_stmt,
        "unverified_ideas": ideas,
        "ready_to_converge": False,
        "at": now,
    }
    posts.append(entry)
    ledger.append(entry)
    board_state["posts"] = posts

    next_status = advance_poster_board_after_statement(
        conference_id=conference_id,
        cur_status=cur_status,
        session_no=session_no,
        round_no=round_no,
        section_round=section_round,
        participants=participants,
        posts=posts,
        board_state=board_state,
    )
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
        "session_no": session_no,
        "section": section,
        "section_round": section_round,
        "status": next_status,
        "active_speakers": list(board_state.get("active_speakers") or []),
        "r2_current_batch_idx": int(board_state.get("r2_current_batch_idx") or 0),
        "r2_batch_count": len(board_state.get("r2_batches") or []),
        "ready_nodes": [],
        "woken_targets": [],
        "total_statements": len(ledger),
    }
