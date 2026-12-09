"""GreatWall Agent v0.4.2 研讨会共享看板目录索引、分批无损读帖与多轮自由讨论收口辅助。"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db_schema import ERR_NOT_FOUND, FailClosedError

_MAX_POSTS_BATCH_BYTES = 36000


def _one_line(text: Any, max_chars: int = 120) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= max_chars:
        return s
    return s[: max(10, max_chars - 1)].rstrip(" ，,;；:：") + "…"


def build_posts_index(posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """生成极简楼层目录清单（每帖约 200 B），带大区 section 与区内轮次 section_round。"""
    index: list[dict[str, Any]] = []
    for p in posts or []:
        if not isinstance(p, dict):
            continue
        stmt = str(p.get("statement_md") or "")
        index.append(
            {
                "post_no": int(p.get("post_no") or 0),
                "round": int(p.get("round") or 0),
                "session_no": int(p.get("session_no") or 0),
                "section": str(p.get("section") or "ACADEMIC").upper(),
                "section_round": int(p.get("section_round") or p.get("round") or 0),
                "node_id": str(p.get("node_id") or ""),
                "family_id": str(p.get("family_id") or ""),
                "speech_act": str(p.get("speech_act") or ""),
                "reply_to_post_nos": list(p.get("reply_to_post_nos") or []),
                "ready_to_converge": bool(p.get("ready_to_converge", False)),
                "chars": len(stmt),
                "preview": _one_line(stmt, 120),
            }
        )
    return index


def read_conference_posts_batch(
    conn: sqlite3.Connection,
    *,
    conference_id: str,
    section: str = "ALL",
    post_nos: list[int] | None = None,
    round_no: int | None = None,
    offset: int = 0,
    limit: int = 6,
    caller_role: str = "conference_chair",
    caller_node_id: str = "",
) -> dict[str, Any]:
    """按大区 section、帖号列表或轮次分批无损精读研讨会发言全文（单次硬控 < 36 KB，严守学术区 R1 与算力区 R1 同轮盲发隔离）。"""
    conf = conn.execute("SELECT * FROM wave_conferences WHERE conference_id = ?", (str(conference_id),)).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"脉冲研讨会 {conference_id!r} 不存在")

    status = str(conf["status"] or "")
    board_state = json.loads(conf["board_state_json"] or "{}")
    if not isinstance(board_state, dict):
        board_state = {}
    posts = list(board_state.get("posts") or [])
    if not posts:
        posts = json.loads(conf["critiques_ledger_json"] or "[]")

    # 严守盲发与微批次隔离：
    # 1) 旧版学术区/算力区 R1：同轮盲发隔离；
    # 2) v0.4.4-alpha.1 双场无主席海报 + 三席算力制衡：
    #    - SESSION{1|2}_R1_POSTERS：禁止偷看同场他人 R1 海报；
    #    - SESSION{1|2}_R2_VISITING：仅开放 R1 海报全文，物理屏蔽同场所有其他人的 R2 逛摊笔记（杜绝后批被前批带偏）；
    #    - SESSION{1|2}_R3_CHECKOUT：开放 R1/R2，屏蔽同轮其他人的 R3 结账笔记；
    #    - PORTFOLIO_COUNCIL：开放两场学术区全文，屏蔽另一位独立旁观官同轮提交的 PORTFOLIO_ADVICE。
    cur_round = int(board_state.get("current_round_no") or 1)
    cur_sec_round = int(board_state.get("section_round") or 1)
    viewer_id = str(caller_node_id or "").strip()
    is_poster_blind_status = status in (
        "SESSION1_R1_POSTERS",
        "SESSION1_R2_VISITING",
        "SESSION1_R3_CHECKOUT",
        "SESSION2_R1_POSTERS",
        "SESSION2_R2_VISITING",
        "SESSION2_R3_CHECKOUT",
        "PORTFOLIO_COUNCIL",
    )
    if is_poster_blind_status and caller_role != "library_chronicler":
        # 同轮盲发隔离（涵盖 R1/R2/R3/PORTFOLIO_COUNCIL，确保 R2 后批物理看不到前批评论全文）
        posts = [
            p for p in posts
            if int(p.get("round") or 0) != cur_round
            or (viewer_id and str(p.get("node_id") or "") == viewer_id)
        ]
    elif caller_role in ("lineage_companion", "explorer"):
        if status in ("ROUND_1_OPEN_POSTS", "ROUND_1_CRITIQUE"):
            posts = [
                p for p in posts
                if int(p.get("round") or 0) != 1 or str(p.get("node_id") or "") == viewer_id
            ]
        elif status == "PORTFOLIO_DISCUSSION" and cur_sec_round == 1:
            posts = [
                p for p in posts
                if not (
                    str(p.get("section") or "ACADEMIC").upper() == "PORTFOLIO"
                    and int(p.get("round") or 0) == cur_round
                    and str(p.get("node_id") or "") != viewer_id
                )
            ]

    sec_filter = str(section or "ALL").strip().upper()
    if sec_filter in ("ACADEMIC", "PORTFOLIO"):
        posts = [p for p in posts if str(p.get("section") or "ACADEMIC").upper() == sec_filter]

    wanted_nos = {int(n) for n in (post_nos or []) if isinstance(n, int) and n > 0}
    if wanted_nos:
        filtered = [p for p in posts if int(p.get("post_no") or 0) in wanted_nos]
    elif round_no is not None:
        filtered = [p for p in posts if int(p.get("round") or 0) == int(round_no)]
    else:
        filtered = list(posts)

    eff_offset = max(0, int(offset or 0))
    eff_limit = max(1, min(10, int(limit or 6)))
    window = filtered if wanted_nos else filtered[eff_offset : eff_offset + eff_limit]

    kept: list[dict[str, Any]] = []
    acc_bytes = 0
    for item in window:
        b = len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
        if kept and acc_bytes + b > _MAX_POSTS_BATCH_BYTES:
            break
        kept.append(item)
        acc_bytes += b

    return {
        "conference_id": str(conference_id),
        "question_id": str(conf["question_id"]),
        "status": status,
        "section": sec_filter,
        "total_matching_posts": len(filtered),
        "offset": eff_offset,
        "returned_count": len(kept),
        "has_more": (eff_offset + len(kept) < len(filtered)) if not wanted_nos else (len(kept) < len(window)),
        "next_offset": eff_offset + len(kept),
        "bytes": acc_bytes,
        "posts": kept,
    }


def _loads_list_safe(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _node_core_l3_ids(conn: sqlite3.Connection, question_id: str) -> dict[str, list[str]]:
    rows = conn.execute(
        """
        SELECT author_node_id, entry_id FROM internal_research_ledger
        WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
          AND COALESCE(entry_tier, 'CORE') = 'CORE' AND superseded_by_entry_id IS NULL
        ORDER BY created_at ASC
        """,
        (question_id,),
    ).fetchall()
    out: dict[str, list[str]] = {}
    for r in rows:
        nid = str(r["author_node_id"] or "")
        if nid:
            out.setdefault(nid, []).append(str(r["entry_id"]))
    return out


def _participant_role_label(
    *,
    branch_kind: str,
    is_human_reserve: bool,
    slow_branch_snapshot: bool,
    in_flight_generation: int | None,
    donor_family_ids: list[str],
    borrowed_slot_from: str | None,
) -> str:
    """生成清晰显式的四类合法参会代表身份说明（退修纯叶子物理禁止入席）。"""
    tags: list[str] = []
    bk = str(branch_kind or "PURE").upper()
    if is_human_reserve or bk == "HUMAN_SEEDED":
        tags.append("人类总预备队代表(HUMAN_RESERVE，独立占人类保留槽)")
    elif bk == "SYNTHESIS" or donor_family_ids:
        donors = "+".join(donor_family_ids[:2]) if donor_family_ids else "跨树双亲"
        borrow = f", 借槽自 {borrowed_slot_from}" if borrowed_slot_from else ""
        tags.append(f"跨树合体代表(SYNTHESIS: {donors}{borrow})")
    else:
        tags.append(f"主线攻关代表({bk})")
    if slow_branch_snapshot:
        gen_hint = f"G{in_flight_generation}" if in_flight_generation else "子代"
        tags.append(f"慢分支代父出征({gen_hint}仍在途探索)")
    return " · ".join(tags)


def compact_conference_participants(
    conn: sqlite3.Connection,
    question_id: str,
    participants: list[Any],
) -> list[dict[str, Any]]:
    """参会代表席高信噪比视图：完整保留四类参会代表身份、徽章、短摘要与主题标签。"""
    core_map = _node_core_l3_ids(conn, question_id)
    fam_meta_map: dict[str, dict[str, Any]] = {}
    for fm in conn.execute(
        "SELECT family_id, donor_family_ids_json, borrowed_slot_from FROM method_families WHERE question_id = ?",
        (question_id,),
    ).fetchall():
        fam_meta_map[str(fm["family_id"])] = {
            "donor_family_ids": _loads_list_safe(fm["donor_family_ids_json"]) if "donor_family_ids_json" in fm.keys() else [],
            "borrowed_slot_from": str(fm["borrowed_slot_from"] or "").strip() or None if "borrowed_slot_from" in fm.keys() else None,
        }

    compact: list[dict[str, Any]] = []
    for p in participants:
        if not isinstance(p, dict):
            continue
        nid = str(p.get("node_id") or "").strip()
        if not nid:
            continue
        row = conn.execute(
            """
            SELECT node_id, branch_id, family_id, generation, branch_kind,
                   COALESCE(is_human_reserve, 0) AS is_human_reserve,
                   about_md, topics_json, headline_summary, tree_verified
            FROM lineage_nodes WHERE node_id = ?
            """,
            (nid,),
        ).fetchone()
        if row is None:
            continue
        fid = str(row["family_id"] or "")
        fm_extra = fam_meta_map.get(fid, {})
        bkind = str(row["branch_kind"] or p.get("branch_kind") or "PURE").upper()
        is_hr = bool(int(row["is_human_reserve"] or 0)) or bool(p.get("is_human_reserve")) or bkind == "HUMAN_SEEDED"
        is_slow = bool(p.get("slow_branch_snapshot"))
        in_flight_gen = p.get("in_flight_generation")
        donor_fams = list(p.get("donor_family_ids") or fm_extra.get("donor_family_ids") or [])
        borrowed_from = p.get("borrowed_slot_from") or fm_extra.get("borrowed_slot_from")
        l3_ids = core_map.get(nid) or []
        if l3_ids:
            badge = f"[🏆 CORE {', '.join(l3_ids[:3])}]"
        elif int(row["tree_verified"] or 0) == 1:
            badge = "[✅ Tree-Verified]"
        elif str(row["headline_summary"] or "").strip():
            badge = f"[📌 {' '.join(str(row['headline_summary']).split())[:36]}]"
        elif is_slow:
            badge = "[🐢 Slow-Branch Snapshot]"
        else:
            badge = "[📦 SEALED]"
        item: dict[str, Any] = {
            "node_id": nid,
            "branch_id": str(row["branch_id"] or p.get("branch_id") or ""),
            "family_id": fid,
            "generation": int(row["generation"] or 1),
            "branch_kind": bkind,
            "is_human_reserve": is_hr,
            "slow_branch_snapshot": is_slow,
            "in_flight_generation": in_flight_gen,
            "participant_role_label": _participant_role_label(
                branch_kind=bkind,
                is_human_reserve=is_hr,
                slow_branch_snapshot=is_slow,
                in_flight_generation=in_flight_gen,
                donor_family_ids=donor_fams,
                borrowed_slot_from=borrowed_from,
            ),
            "badge": badge,
            "about_md": " ".join(str(row["about_md"] or "").split())[:96],
            "topics": _loads_list_safe(row["topics_json"])[:3],
        }
        if donor_fams:
            item["donor_family_ids"] = donor_fams
        if borrowed_from:
            item["borrowed_slot_from"] = borrowed_from
        compact.append(item)
    return compact


def compact_hard_ledger(ledger: dict[str, Any], *, max_bytes: int = 18000) -> dict[str, Any]:
    """把硬账本整理为高信噪比三卡（零删减核心治理红线：严禁清空 orthogonal_contrast / latest_about_md）。"""
    cards = ledger.get("three_cards") or {}
    card1 = cards.get("card1_tree_evolution_and_signatures") or {}
    card2 = cards.get("card2_untested_seeds_and_external_priors") or {}
    families = []
    for f in card1.get("families") or []:
        fam_item: dict[str, Any] = {
            "family_id": f.get("family_id"),
            "family_status": f.get("family_status"),
            "status_label": f.get("status_label"),
            "mechanism_signature": " ".join(str(f.get("mechanism_signature") or "").split())[:180],
            "orthogonal_contrast": " ".join(str(f.get("orthogonal_contrast") or "").split())[:260],
            "latest_generation": int(f.get("latest_generation") or 0),
            "latest_about_md": " ".join(str(f.get("latest_about_md") or "").split())[:240],
            "slot_quota": f.get("slot_quota"),
            "in_flight_shovels": f.get("in_flight_shovels"),
            "open_frontier_leads_count": f.get("open_frontier_leads_count"),
            "open_leads": [
                {
                    "lead_id": str(ld.get("lead_id") or ""),
                    "lead_kind": str(ld.get("lead_kind") or "EXTEND"),
                    "priority": int(ld.get("priority") or 0),
                    "goal_preview": " ".join(str(ld.get("goal_preview") or "").split())[:72],
                }
                for ld in (f.get("open_leads") or [])[:8]
            ],
            "open_revise_leads_count": int(f.get("open_revise_leads_count") or 0),
            "core_l3_count": f.get("core_l3_count"),
            "l2_count": f.get("l2_count"),
        }
        if f.get("borrowed_slot_from"):
            fam_item["borrowed_slot_from"] = f.get("borrowed_slot_from")
        if f.get("slot_lent_to"):
            fam_item["slot_lent_to"] = f.get("slot_lent_to")
        families.append(fam_item)
    bets = [
        {
            "node_id": b.get("node_id"),
            "family_id": b.get("family_id"),
            "hypothesis_preview": " ".join(str(b.get("hypothesis_preview") or "").split())[:180],
        }
        for b in (card2.get("untested_holiday_bets") or [])[:8]
    ]
    ext_cards = [
        {
            "ref_id": x.get("ref_id"),
            "title": " ".join(str(x.get("title") or "").split())[:140],
            "support_scope": x.get("support_scope"),
            "obs_mention_count": int(x.get("obs_mention_count") or 0),
        }
        for x in (card2.get("unexplored_external_cards") or [])[:12]
    ]
    open_ideas = [
        {
            "gap_id": i.get("gap_id"),
            "source_node_id": i.get("source_node_id"),
            "statement_preview": " ".join(str(i.get("statement_preview") or "").split())[:160],
        }
        for i in (card2.get("recent_open_ideas") or [])[:6]
    ]
    orig_card = ledger.get("original_completion_card") or {}
    compact_constitution = {
        "question_goal_md": str(orig_card.get("question_goal_md") or orig_card.get("goal_and_completion_md") or "")[:4000],
        "latest_ruling_summary_md": str(orig_card.get("latest_ruling_summary_md") or "")[:2000],
        "active_spec_revision": orig_card.get("active_spec_revision", ledger.get("active_spec_revision")),
    }
    compact = {
        "question_id": ledger.get("question_id"),
        "active_spec_revision": ledger.get("active_spec_revision"),
        "max_active_branches": ledger.get("max_active_branches"),
        "free_maneuver_slots": ledger.get("free_maneuver_slots"),
        "completed_nodes_since_last_l3": ledger.get("completed_nodes_since_last_l3"),
        "original_completion_card": compact_constitution,
        "three_cards": {
            "card1_tree_evolution_and_signatures": {
                "max_slots": card1.get("max_slots"),
                "allocated_slots": card1.get("allocated_slots"),
                "free_slots": card1.get("free_slots"),
                "slot_summary": {
                    "max_slots": card1.get("max_slots"),
                    "allocated_slots": card1.get("allocated_slots"),
                    "free_slots": card1.get("free_slots"),
                    "fallow_families_count": sum(
                        1 for f in (card1.get("families") or [])
                        if str(f.get("family_status") or "") == "ACTIVE" and int(f.get("slot_quota") or 0) == 0
                    ),
                },
                "families": families,
                "discriminator_direct_evals": (card1.get("discriminator_direct_evals") or [])[:4],
            },
            "card2_untested_seeds_and_external_priors": {
                "untested_holiday_bets": bets,
                "unexplored_external_cards": ext_cards,
                "recent_open_ideas": open_ideas,
            },
            "card3_convergence_maturity_summary": (cards.get("card3_convergence_maturity_summary") or {}),
        },
        "increment_and_saturation_signals": ledger.get("increment_and_saturation_signals"),
    }
    if len(json.dumps(compact, ensure_ascii=False).encode("utf-8")) > max_bytes:
        # 最高宪法永不参与超限截断，仅收缩学派摘要与非核心长列表
        for f in families:
            f["mechanism_signature"] = str(f.get("mechanism_signature") or "")[:120]
            f["orthogonal_contrast"] = str(f.get("orthogonal_contrast") or "")[:180]
            f["latest_about_md"] = str(f.get("latest_about_md") or "")[:160]
        compact["three_cards"]["card1_tree_evolution_and_signatures"]["discriminator_direct_evals"] = (
            card1.get("discriminator_direct_evals") or []
        )[:2]
        compact["three_cards"]["card2_untested_seeds_and_external_priors"] = {
            "untested_holiday_bets": bets[:6],
            "unexplored_external_cards": ext_cards[:8],
            "recent_open_ideas": open_ideas[:4],
        }
    return compact


def fit_conference_first_screen(
    hard_ledger: dict[str, Any],
    conference_meta: dict[str, Any],
    participants_compact: list[dict[str, Any]],
    *,
    budget_bytes: int = 24000,
) -> int:
    """温和控制主席置顶首屏体积（<24KB，远低于 50KB Spill 红线），绝不抹空核心治理字段与双大区议题。"""
    def _measure() -> int:
        payload = {
            "hard_ledger": hard_ledger,
            "conference_meta": conference_meta,
            "participants_compact": participants_compact,
        }
        return len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    size = _measure()
    if size <= budget_bytes:
        return size

    cards = hard_ledger.get("three_cards") or {}
    c1 = cards.get("card1_tree_evolution_and_signatures") or {}
    c2 = cards.get("card2_untested_seeds_and_external_priors") or {}
    for f in c1.get("families") or []:
        f["mechanism_signature"] = str(f.get("mechanism_signature") or "")[:120]
        f["orthogonal_contrast"] = str(f.get("orthogonal_contrast") or "")[:180]
        f["latest_about_md"] = str(f.get("latest_about_md") or "")[:160]
    c2["untested_holiday_bets"] = (c2.get("untested_holiday_bets") or [])[:6]
    c2["unexplored_external_cards"] = (c2.get("unexplored_external_cards") or [])[:8]
    c2["recent_open_ideas"] = (c2.get("recent_open_ideas") or [])[:4]
    for p in participants_compact:
        p["about_md"] = str(p.get("about_md") or "")[:120]
        p["topics"] = (p.get("topics") or [])[:3]
    conference_meta["minutes_md"] = str(conference_meta.get("minutes_md") or "")[:800]
    conference_meta["communique_public_md"] = str(conference_meta.get("communique_public_md") or "")[:800]
    size = _measure()
    if size <= budget_bytes:
        return size

    c1["discriminator_direct_evals"] = (c1.get("discriminator_direct_evals") or [])[:1]
    for f in c1.get("families") or []:
        f["latest_about_md"] = str(f.get("latest_about_md") or "")[:100]
    c2["untested_holiday_bets"] = (c2.get("untested_holiday_bets") or [])[:4]
    c2["unexplored_external_cards"] = (c2.get("unexplored_external_cards") or [])[:6]
    c2["recent_open_ideas"] = (c2.get("recent_open_ideas") or [])[:3]
    for p in participants_compact:
        p["about_md"] = str(p.get("about_md") or "")[:80]
    conference_meta["minutes_md"] = str(conference_meta.get("minutes_md") or "")[:400]
    conference_meta["communique_public_md"] = str(conference_meta.get("communique_public_md") or "")[:400]
    return _measure()
