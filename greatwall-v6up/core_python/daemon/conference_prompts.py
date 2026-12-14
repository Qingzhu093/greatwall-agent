"""GreatWall v0.5 双场无主席海报研讨会与三席算力制衡动态轮次消息构造器（`daemon/conference_prompts.py`）。

1:1 忠实移植原版 `dsh_plugin/lib/orchestrator/wave_poster_prompts.js`：
1. 严守盲对称原则：第一场完全不透露后续是否存在第二场；
2. R1 透传 `open_questions`、`human_agenda`、`live_banner`，S2 透传完整 24K `session2_brief_md`，彻底删除 `<=400字` 阉割；
3. R2 为每位参会者用确定性 SHA-256 种子随机洗牌海报目录去除头衔光环，并在第 2 批起展示实时 `visit_counts` 自然拥挤度分流；
4. R3 精确引导回读 `incoming_r2_nos` 与 `visited_booth_r2_nos`，附一线/客座夜科学与 OPEN 池体检提醒；
5. `SESSION1_MINUTES` 还原编年官同会话两步 `publish_topic_survey`（详尽备忘录 `wave_<W>_session1_memo` + ~750 字「前简后阔」轻导引 `wave_<W>_session1_brief`）；
6. `PORTFOLIO_COUNCIL` 与 `ADJUDICATING` 精确透传 `s1_r3_nos / s2_r3_nos / advice_nos`、完整 24K 备忘录与 `tree_mandates` 刷新提醒。
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any


def _deterministic_rank(seed: str, key: Any) -> str:
    return hashlib.sha256(f"{seed}:{key}".encode("utf-8")).hexdigest()


def _extract_self_contained_lead(statement_md: Any, max_chars: int = 220) -> str:
    lines = [
        re.sub(r"^#+\s*", "", ln).strip()
        for ln in str(statement_md or "").splitlines()
        if ln.strip()
    ]
    joined = " / ".join(lines[:3])
    if len(joined) <= max_chars:
        return joined
    return f"{joined[: max_chars - 1]}…"


def _format_open_questions(questions: Any) -> str:
    items = [str(q).strip() for q in (questions or []) if str(q or "").strip()]
    if not items:
        return ""
    return "\n".join(f"{idx}. {q}" for idx, q in enumerate(items, start=1))


def build_poster_r1_message(
    *,
    cid: str,
    qid: str,
    wave_no: int,
    session_no: int,
    seat: dict[str, Any],
    is_advisor: bool,
    round_no: int,
    questions: list[str] | None = None,
    human_agenda: str = "",
    session1_minutes_md: str = "",
) -> str:
    nid = str(seat.get("node_id") or "")
    fam = str(seat.get("family_id") or "")
    header = (
        f"现在开始 **{qid} 第 {wave_no} 波学术研讨会 · 第 1 轮（海报张贴）**。"
        if session_no == 1
        else f"现在开始 **{qid} 第 {wave_no} 波第二场互补学术研讨会 · 第 1 轮（海报张贴）**。"
    )
    role_line = (
        f'你的参会席位是 `{nid}`（跨界客座理论学者）。请先用 `get_library_overview(question_id="{qid}")`、`get_library_entry` 与 `pull_lineage(mode="tree", family_id="<学派ID>")`（`family_id` 见馆藏索引中各学派 ID）按需翻阅当前公开馆藏、外藏 `[R###]` 与各树前沿，再背靠背张贴你的独立理论海报。'
        if is_advisor
        else f"你的参会席位是 `{nid}`（所属学派树 `{fam or '独立分支'}`，已由原封存态只读克隆入场）。请基于你刚结束的亲手推演与实验经历，背靠背张贴你的独立海报；如需核对细节可只读查卷或查本树代码。"
    )
    parts = [header, role_line]
    if human_agenda.strip():
        parts.append(f"**人类研究者 / 总控特别关心的问题（请务必正视回应）**：\n{human_agenda.strip()}")
    if session_no == 2 and session1_minutes_md.strip():
        body = session1_minutes_md.strip()
        if len(body) > 24000:
            body = f"{body[:24000]}\n\n（正文超长，仅保留前 24,000 字）"
        parts.append(
            "### 第一场研讨会轻导引（请彻底绕开以下已充分讨论的方向，开辟全新空间）\n"
            "第一场已经充分展开的大类脉络均已由详尽备忘录归档交算力小局统筹，请不要在下面这些方向里重复打转、重新对账或续修局部悬案；"
            "请借这一场干净窗口，把全部精力投向真正能动手落成**新在线算法、新状态/时间表示或新动作集原型**的构造构想、尚未开采的外藏 `[R###]` 与沉睡的夜科学/开放线索：\n\n"
            + body
        )
    q_block = _format_open_questions(questions)
    if q_block:
        parts.append(f"### 本波开放思考题\n{q_block}")
    parts.append(
        f'完成后，请调用 `submit_conference_statement(conference_id="{cid}", node_id="{nid}", round_no={round_no}, speech_act="POSTER", statement_md=..., unverified_ideas=[...])` 落盘海报（写得自包含、让没看过你工作区的同仁一眼就能读懂）。'
    )
    return "\n\n".join(parts)


def build_poster_r2_message(
    *,
    cid: str,
    wave_no: int,
    session_no: int,
    seat: dict[str, Any],
    round_no: int,
    r1_posts: list[dict[str, Any]],
    visit_counts: dict[str, Any] | None = None,
    batch_idx: int = 0,
    batch_count: int = 1,
    human_agenda: str = "",
) -> str:
    nid = str(seat.get("node_id") or "")
    peers = [p for p in (r1_posts or []) if str(p.get("node_id") or "") != nid]
    seed = f"{cid}:s{session_no}:{nid}"
    shuffled = sorted(peers, key=lambda p: _deterministic_rank(seed, p.get("post_no") or 0))
    vc = visit_counts if isinstance(visit_counts, dict) else {}

    catalog_lines: list[str] = []
    for p in shuffled:
        pno = int(p.get("post_no") or 0)
        cnt = int(vc.get(str(pno), vc.get(pno, 0)) or 0)
        count_tag = f"（当前已有 {cnt} 位同仁到访）" if batch_idx > 0 else ""
        lead = _extract_self_contained_lead(p.get("statement_md") or "")
        catalog_lines.append(f"- 帖 `#{pno}`｜席位 `{p.get('node_id')}`{count_tag}：{lead}")

    batch_suffix = f" · 第 {batch_idx + 1}/{batch_count} 批" if batch_count > 1 else ""
    parts = [
        f"现在进入 **第 {wave_no} 波{'第二场' if session_no == 2 else ''}学术研讨会 · 第 2 轮（逛摊与深度交谈{batch_suffix}）**。",
        f"你的席位是 `{nid}`。下面是大厅里其他同仁刚挂出的海报目录（已为你独立随机排布，去除头衔光环）：",
        "\n".join(catalog_lines) if catalog_lines else "（暂未发现其他摊位海报）",
    ]
    if human_agenda.strip():
        parts.append(f"**人类研究者特别关注**：{human_agenda.strip()}")
    parts.append(
        f'请挑出 **2 到 3 个**最触动你、和你经验形成尖锐张力、或者你直觉被忽视的摊位，先调用 `read_conference_posts(conference_id="{cid}", post_nos=[...], caller_node_id="{nid}")` 完整精读海报（必要时可查相关馆藏或他树只读摘要），再一次性调用 `submit_conference_statement(conference_id="{cid}", node_id="{nid}", round_no={round_no}, speech_act="VISIT_NOTE", reply_to_post_nos=[...], target_node_ids=[...], statement_md=...)` 写下你的逛摊笔记。'
    )
    return "\n\n".join(parts)


def build_poster_r3_message(
    *,
    cid: str,
    wave_no: int,
    session_no: int,
    seat: dict[str, Any],
    is_advisor: bool,
    round_no: int,
    incoming_r2_nos: list[int] | None = None,
    visited_booth_r2_nos: list[int] | None = None,
    human_agenda: str = "",
) -> str:
    nid = str(seat.get("node_id") or "")
    fam = str(seat.get("family_id") or "")
    inc = list(incoming_r2_nos or [])
    vis = list(visited_booth_r2_nos or [])
    read_hint: list[str] = []
    if inc:
        read_hint.append(f"- 到访你摊位并留评的 R2 帖号：`{json.dumps(inc)}`")
    else:
        read_hint.append("- 本场 R2 暂无人直接点名到访你的摊位（可顺手翻看你刚逛过摊位的后续讨论）。")
    if vis:
        read_hint.append(f"- 你 R2 曾深访摊主及其相关回应的帖号：`{json.dumps(vis)}`")

    fam_tag = f"（学派树 `{fam}`）" if fam else ""
    parts = [
        f"现在进入 **第 {wave_no} 波{'第二场' if session_no == 2 else ''}学术研讨会 · 第 3 轮（反共识结账笔记）**。",
        f'你的席位是 `{nid}`{fam_tag}。在动笔结账前，请先调用 `read_conference_posts(conference_id="{cid}", post_nos=[...], caller_node_id="{nid}")` 读完与你相关的 R2 交流帖：\n'
        + "\n".join(read_hint),
    ]
    if human_agenda.strip():
        parts.append(f"**人类研究者特别关注**：{human_agenda.strip()}")
    pool_reminder = (
        "如你在翻阅馆藏时发现了沉睡高价值夜科学假说、被忽视的外藏 `[R###]` 或明显过时的 `OPEN` 旧单，请在结账笔记中顺手写清具体编号与专业建议。"
        if is_advisor
        else "请务必在结账笔记里留下你对本树积压待决夜科学假说（该转正还是证否）与本树 `OPEN` 池过期/新建线索的一线专业建议——这些结账笔记会直接置顶在学派树主页供后代继承，并由算力席位审阅。"
    )
    parts.append(
        f'{pool_reminder}\n\n随后调用 `submit_conference_statement(conference_id="{cid}", node_id="{nid}", round_no={round_no}, speech_act="CHECKOUT", reply_to_post_nos=[...], statement_md=..., unverified_ideas=[...])` 提交一份**无需上下文即可读懂**的独立结账笔记（不要为了礼貌撤回未经实证推翻的真分歧）。'
    )
    return "\n\n".join(parts)


def build_session1_memo_chronicler_prompt(
    *,
    cid: str,
    qid: str,
    wave_no: int,
    r1_nos: list[int] | None = None,
    r2_nos: list[int] | None = None,
    r3_nos: list[int] | None = None,
) -> str:
    return "\n\n".join(
        [
            f"**{qid} 第 {wave_no} 波第一场学术研讨会（`{cid}`）**已全部完成 R1 海报、R2 逛摊与 R3 反共识结账。",
            f'请作为零立场测绘官，先调用 `read_conference_posts(conference_id="{cid}", section="ACADEMIC", offset=0, limit=6)` 分批无损精读第一场全部帖文（R1 帖号 `{json.dumps(list(r1_nos or []))}`、R2 帖号 `{json.dumps(list(r2_nos or []))}`、R3 帖号 `{json.dumps(list(r3_nos or []))}`）。',
            "接下来你需要分两步完成两份面向不同读者的文稿。**本轮先写第一份：《第一场研讨会详尽备忘录》**（面向全院图书馆永久档案与稍后落槌的独立算力小局）：请按你宪章第 4 节，放心把第一场沉淀下来的核心机制分解、互斥竞争解释、具体实测边界与反常悬案、跨派火花，以及一线对夜科学/`OPEN` 池的体检意见一五一十记全，确保算力小局不遗漏任何硬事实（严禁替双方裁判或劝和；篇幅倡导精炼凝实控制在 **3,000–6,000 字**、避免超过 8,000 字造成后续探索者读卷上下文拥挤）。",
            f'完成后，请调用 `publish_topic_survey(question_id="{qid}", topic_slug="wave_{wave_no}_session1_memo", title="第 {wave_no} 波第一场学术研讨会详尽备忘录", one_line_summary=..., body_md=..., cited_entry_ids=[...], survey_kind="POST_CONFERENCE_SYNTHESIS", conference_id="{cid}")` 归档第一份备忘录（`cited_entry_ids` 仅填真实馆藏编号或 `[]`）。落盘后我将立刻请你接着撰写第二份精简轻导引。',
        ]
    )


def build_session2_brief_chronicler_prompt(*, cid: str, qid: str, wave_no: int) -> str:
    return "\n\n".join(
        [
            f"第一份《第一场研讨会详尽备忘录》已安全归档并留给独立算力小局审阅。现在请彻底放下保留细节的顾虑，为即将走进**第 {wave_no} 波第二场互补学术研讨会**的一线与客座学者单写**第二份文稿：《第二场互补交流轻导引》**（约 **750 字**，干净克制、无上下文可读懂）。",
            "写作请严格遵循「前简后阔」两段结构：\n"
            "1. **第一场已充分讨论并已归档的大类方向（约 350 字）**：用 4–5 条高度凝练的一两句话点清大类方向即可——**刻意不贴公式、不写局部数字、不列具体反常悬案细节或争论原话**（那些已全部留在备忘录里；在第二场重提细碎悬案会把学者重新吸回旧账修补）；\n"
            "2. **尚未触碰的空白空间与未动外藏轮廓（约 400 字）**：简明点出书架上零阅读的外藏 `[R###]` 编号与核心大意、第一场几乎没碰过的底层维度（如时间/状态表示/动作集合/全局结构等）以及沉睡的夜科学方向轮廓，绝不替第二场指定题目，把干净开阔的舞台留给第二场去造全新的在线算法原型。",
            f'完成后，请调用 `publish_topic_survey(question_id="{qid}", topic_slug="wave_{wave_no}_session1_brief", title="第 {wave_no} 波第二场互补交流轻导引", one_line_summary=..., body_md=..., cited_entry_ids=[...], survey_kind="POST_CONFERENCE_SYNTHESIS", conference_id="{cid}")` 落盘；入库后系统将自动开启第二场互补研讨会。',
        ]
    )


def build_portfolio_advisor_message(
    *,
    cid: str,
    qid: str,
    wave_no: int,
    seat: dict[str, Any],
    s1_r3_nos: list[int] | None = None,
    s2_r3_nos: list[int] | None = None,
    session1_memo_md: str = "",
    human_agenda: str = "",
) -> str:
    nid = str(seat.get("node_id") or "")
    parts = [
        f"现在进入 **{qid} 第 {wave_no} 波独立旁观算力建议环节（`{cid}`）**。",
        f"你的席位是 `{nid}`（独立旁观建议官，从未在学术场发过言，与另一位旁观建议官背靠背独立起草建议）。",
        f'请先调用 `get_conference_dossier(conference_id="{cid}")` 查看全院硬账本与槽位上限，再调用 `read_conference_posts(conference_id="{cid}", post_nos=...)` 等权精读两场学术会的全部 R3 结账笔记：\n'
        f"- 第一场 R3 结账帖号：`{json.dumps(list(s1_r3_nos or []))}`\n"
        f"- 第二场 R3 结账帖号：`{json.dumps(list(s2_r3_nos or []))}`\n"
        '（如需深究某条具体争论，可按需追查对应 R1/R2 帖或用 `pull_lineage(mode="tree", family_id="<学派ID>")`、`get_library_entry` 核实源码、夜科学与 `OPEN` 工单。）',
    ]
    if session1_memo_md.strip():
        body = session1_memo_md.strip()
        parts.append(
            "### 第一场研讨会讨论纪要参考\n"
            + (f"{body[:24000]}\n\n（已保留前 24,000 字）" if len(body) > 24000 else body)
        )
    if human_agenda.strip():
        parts.append(f"**人类研究者 / 总控特别议题**：\n{human_agenda.strip()}")
    parts.append(
        f'完成后，调用 `submit_conference_statement(conference_id="{cid}", node_id="{nid}", round_no=7, speech_act="PORTFOLIO_ADVICE", statement_md=...)` 提交你的一页纸独立算力配置与池子核销建议（记住：本次无需签发公报，公报由第三位终局决策官落槌）。'
    )
    return "\n\n".join(parts)


def build_portfolio_adjudicator_message(
    *,
    cid: str,
    qid: str,
    wave_no: int,
    s1_r3_nos: list[int] | None = None,
    s2_r3_nos: list[int] | None = None,
    advice_nos: list[int] | None = None,
    session1_memo_md: str = "",
    human_agenda: str = "",
) -> str:
    parts = [
        f"现在进入 **{qid} 第 {wave_no} 波算力终局裁决环节（`{cid}`）**。",
        "你是三席算力制衡中的第三位无状态终局决策官。两场无主席学术海报会与两位独立旁观建议官的背靠背报告均已落盘：",
        f"- 第一场 R3 结账帖号：`{json.dumps(list(s1_r3_nos or []))}`\n"
        f"- 第二场 R3 结账帖号：`{json.dumps(list(s2_r3_nos or []))}`\n"
        f"- 两位独立旁观建议官的 `PORTFOLIO_ADVICE` 帖号：`{json.dumps(list(advice_nos or []))}`",
        f'请先调用 `get_conference_dossier(conference_id="{cid}")` 查看当前全院硬账本、各学派配额与保护期，再调用 `read_conference_posts` 等权精读两场 R3 结账笔记与两位旁观建议官报告；并用 `pull_lineage(mode="tree", family_id="<学派ID>")`（`family_id` 见硬账本 `family_tree_matrix`）核对拿槽学派树的 `OPEN` 工单池与待决夜科学假说。',
    ]
    if session1_memo_md.strip():
        body = session1_memo_md.strip()
        parts.append(
            "### 第一场研讨会讨论纪要参考\n"
            + (f"{body[:24000]}\n\n（已保留前 24,000 字）" if len(body) > 24000 else body)
        )
    if human_agenda.strip():
        parts.append(f"**人类研究者 / 总控特别议题**：\n{human_agenda.strip()}")
    parts.append(
        f'核对完毕后，一次性调用 `submit_conference_verdict(conference_id="{cid}", actions=[...], communique_public_md=..., rationale_md=..., tree_mandates={{...}}, node_takeaways={{...}}, human_review_notes_md=...)` 正式签发《资助公报》（严格满足总槽位守恒、两波幼苗保护期内禁止永久归档、可调至零槽休耕与有槽必有单；若人类修订了目标或本波调整了各树方向，请务必在 `tree_mandates` 中同步刷新对应保留树的战略委任状以防旧章程残留；凡含 `CONVERGE_SUBPROBLEM` 将自动挂起待人类研究者审批）。\n'
        '【工具契约要点】所有算力调槽（`SET_TREE_SLOTS`）、开树/合体、前沿注入（`MANAGE_FRONTIER_POOL`）与夜科学赌注裁决（`RESOLVE_HOLIDAY_BETS`）**必须作为结构化对象写入 `actions` 数组才会物理生效**（仅写在 `communique_public_md` 文本中不会改变数据库）；且公报一次签发即锁定终态，须将精炼完整公报正文与 `actions` 一次性提交，严禁用“见下”等占位符分两次调用。'
    )
    return "\n\n".join(parts)
