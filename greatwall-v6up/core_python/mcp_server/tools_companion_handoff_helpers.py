"""lineage_companion 节点微仓库封存校验与投稿装配辅助函数（从 tools_companion_handoff.py 拆出）。"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .control_plane.paper_capsule import collect_paper_dir_submission
from .control_plane.tree_frontier import count_active_shovels_in_family
from .db.enums import ALLOWED_HOLIDAY_OUTCOMES
from .db_schema import ALLOWED_DEAD_END_CATEGORIES, ERR_INVALID_INPUT, ERR_NOT_FOUND, FailClosedError

_GENTLE_EXIT_PREFIXES = (
    "HIBERNATED_BY_WAVE_CONFERENCE",
    "PRUNED_BY_WAVE_CONFERENCE",
    "DRAINED_BY_SLOT_REDUCTION",
    "ARCHIVED_BY_WAVE_CONFERENCE",
)
_GENERIC_TOPIC = "general"
_MAX_TOPICS = 5
_MAX_TOPIC_CHARS = 40
_MAX_TOPIC_TOTAL_CHARS = 240
_MAX_PINNED_AXIOMS = 5
_MAX_PINNED_AXIOM_CHARS = 320
_VALID_FORMAL_OBSERVATIONS = frozenset({"VALID_PASS", "MEASURED_REJECTION", "VALID_UNDECIDED"})


def _loads_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _is_gentle_exit(pending_reason: str, is_pruned: bool) -> bool:
    """温和退场识别：波次休耕/剪枝/降槽/归档四前缀，或已标记剪枝。"""
    reason = str(pending_reason or "").strip()
    return bool(is_pruned) or reason.startswith(_GENTLE_EXIT_PREFIXES)


def _clean_topics(topics: list[Any], *, where: str) -> list[str]:
    """清洗机制 topics：去空去重、禁填 general、1–5 个。"""
    if not isinstance(topics, list):
        raise FailClosedError(ERR_INVALID_INPUT, f"{where}.topics 必须为字符串数组")
    clean: list[str] = []
    seen: set[str] = set()
    for raw in topics:
        if not isinstance(raw, str):
            raise FailClosedError(ERR_INVALID_INPUT, f"{where}.topics 含非法元素类型（仅允许字符串）")
        item = " ".join(raw.split())[:_MAX_TOPIC_CHARS].strip()
        if not item:
            continue
        if item.lower() == _GENERIC_TOPIC:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"{where}.topics 严禁填写泛化占位词 'general'：请写明 2–4 个具体可检索的机制/方法/现象关键词。",
            )
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        clean.append(item)
        if len(clean) >= _MAX_TOPICS:
            break
    if not clean:
        raise FailClosedError(ERR_INVALID_INPUT, f"{where}.topics 不可为空（请给 1–5 个具体机制关键词）")
    if sum(len(t) for t in clean) > _MAX_TOPIC_TOTAL_CHARS:
        raise FailClosedError(ERR_INVALID_INPUT, f"{where}.topics 总字数超限 {_MAX_TOPIC_TOTAL_CHARS}，请精简")
    return clean


def _clean_pinned_axioms(pinned_axioms: list[Any] | None) -> list[str]:
    if not pinned_axioms:
        return []
    if not isinstance(pinned_axioms, list):
        raise FailClosedError(ERR_INVALID_INPUT, "pinned_axioms 必须为字符串数组或 null")
    out: list[str] = []
    seen: set[str] = set()
    for raw in pinned_axioms:
        if not isinstance(raw, str):
            raise FailClosedError(ERR_INVALID_INPUT, "pinned_axioms 含非法元素类型（仅允许字符串）")
        clean = " ".join(raw.split())[:_MAX_PINNED_AXIOM_CHARS].strip()
        if not clean or clean.lower() in seen:
            continue
        seen.add(clean.lower())
        out.append(clean)
        if len(out) >= _MAX_PINNED_AXIOMS:
            break
    return out


def _enqueue_pain_point(conn: sqlite3.Connection, question_id: str, node_id: str, text: str, now: str) -> None:
    tid = f"tkt_{uuid.uuid4().hex[:10]}"
    conn.execute(
        """
        INSERT INTO works_engineering_queue(ticket_id, question_id, ticket_type, instrument_id, payload_json, status, created_at, updated_at)
        VALUES (?, ?, 'PAIN_POINT', NULL, ?, 'OPEN', ?, ?)
        """,
        (tid, question_id, json.dumps({"node_id": node_id, "description": text}, ensure_ascii=False), now, now),
    )


def _find_handoff_observation(conn: sqlite3.Connection, node_id: str, obs_id: str) -> sqlite3.Row:
    obs = conn.execute(
        """
        WITH RECURSIVE ancestry(node_id, parent_node_id) AS (
            SELECT node_id, parent_node_id FROM lineage_nodes WHERE node_id = ?
            UNION
            SELECT n.node_id, n.parent_node_id
            FROM lineage_nodes n JOIN ancestry a ON n.node_id = a.parent_node_id
        )
        SELECT o.* FROM observations o JOIN ancestry a ON a.node_id = o.node_id
        WHERE o.obs_id = ? AND o.tier IN ('official', 'heavy')
          AND o.question_id = (SELECT question_id FROM lineage_nodes WHERE node_id = ?)
        """,
        (node_id, obs_id, node_id),
    ).fetchone()
    if obs is None:
        raise FailClosedError(ERR_NOT_FOUND, f"正式观测 {obs_id!r} 不属于节点 {node_id!r} 的本题谱系")
    return obs


def _handoff_observations(conn: sqlite3.Connection, node_id: str, obs_ids: list[str]) -> list[sqlite3.Row]:
    return [_find_handoff_observation(conn, node_id, obs_id) for obs_id in obs_ids]


def _resolve_mounted_capsule_ids(conn: sqlite3.Connection, node_id: str) -> list[str]:
    """查询本节点通过 mount_to_worktree=True 挂载过的所有 L3 胶囊 ID，用于投稿时自动并入引用审计集。"""
    rows = conn.execute(
        "SELECT DISTINCT target_id FROM epistemic_edges WHERE source_id = ? AND edge_type = 'MOUNTED_CAPSULE' ORDER BY created_at ASC",
        (node_id,),
    ).fetchall()
    return [str(r["target_id"]) for r in rows if str(r["target_id"] or "").strip()]


def _resolve_lineage_key_for_submission(
    conn: sqlite3.Connection,
    *,
    family_id: str,
    revises_review_id: str,
    manuscript_dir_rel_path: str,
) -> tuple[str, str]:
    """精确串联退修链：显式 revises_review_id 或同树同目录未消费 CLOSED_REVISE 单自动继承同一 manuscript_lineage_key。"""
    rev_ref = str(revises_review_id or "").strip()
    if rev_ref:
        prev = conn.execute(
            "SELECT review_id, manuscript_lineage_key FROM review_queue WHERE review_id = ?",
            (rev_ref,),
        ).fetchone()
        if prev is None:
            raise FailClosedError(ERR_NOT_FOUND, f"revises_review_id={rev_ref!r} 对应的历史审稿单不存在")
        return rev_ref, str(prev["manuscript_lineage_key"] or prev["review_id"])

    rel_dir = str(manuscript_dir_rel_path or "").strip()
    if family_id and rel_dir:
        prev = conn.execute(
            """
            SELECT r.review_id, r.manuscript_lineage_key
            FROM review_queue r
            JOIN lineage_nodes n ON n.node_id = r.source_node_id
            WHERE n.family_id = ?
              AND r.manuscript_dir_rel_path = ?
              AND r.review_status = 'CLOSED_REVISE'
              AND r.feedback_consumed_at IS NULL
            ORDER BY r.updated_at DESC LIMIT 1
            """,
            (family_id, rel_dir),
        ).fetchone()
        if prev is not None:
            return str(prev["review_id"]), str(prev["manuscript_lineage_key"] or prev["review_id"])
    return "", ""


def _prepare_manuscripts(
    conn: sqlite3.Connection,
    node: sqlite3.Row,
    manuscripts: list[dict[str, Any]],
    *,
    is_salvage_leaf: bool = False,
    target_revise_rid: str = "",
    default_obs_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """校验并装配投稿项；快照路径由调用方统一复用本节点单次快照（根治 B-05 N+1 全量拷贝）。"""
    prepared: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    mounted_caps = _resolve_mounted_capsule_ids(conn, str(node["node_id"]))
    fid = str(node["family_id"] or "")
    node_id = str(node["node_id"])

    for entry in manuscripts:
        if not isinstance(entry, dict):
            raise FailClosedError(ERR_INVALID_INPUT, "投稿项必须为 JSON 对象")
        title = str(entry.get("title") or "").strip()
        if not title:
            raise FailClosedError(ERR_INVALID_INPUT, "投稿必须提供非空 title")
        norm_title = " ".join(title.lower().split())
        if norm_title in seen_titles:
            continue
        seen_titles.add(norm_title)

        paper_dir_rel = str(entry.get("paper_dir") or "").strip()
        supporting_rels: list[str] = []
        omitted_large_files: list[dict[str, Any]] = []
        capsule_api_md = str(entry.get("capsule_api_md") or "").strip()
        if paper_dir_rel:
            pkg = collect_paper_dir_submission(str(node["worktree_abs_path"]), paper_dir_rel)
            paper_dir_rel = pkg["manuscript_dir_rel_path"]
            supporting_rels = pkg["supporting_rel_paths"]
            omitted_large_files = list(pkg.get("omitted_large_data_files") or [])
            proof = pkg["paper_md"]
            if pkg.get("capsule_api_md"):
                capsule_api_md = str(pkg["capsule_api_md"])
            abstract = str(entry.get("abstract_md") or "").strip() or proof[:400]
            scope = str(entry.get("exact_scope_md") or "").strip() or "（详见论文正文 paper.md 适用边界章节）"
        else:
            proof = str(entry.get("claim_and_proof_md") or "").strip()
            scope = str(entry.get("exact_scope_md") or "").strip()
            abstract = str(entry.get("abstract_md") or "").strip()
            if not (abstract and proof and scope) or len(proof) < 40:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    "未使用 paper_dir 时，投稿须提供 >=40 字完整自包含证明正文、摘要与精确成立域（推荐直接打包至 papers/<slug>/ 作为 paper_dir 投稿）",
                )

        obs_ids = [str(x).strip() for x in (entry.get("bound_obs_ids") or []) if str(x).strip()]
        if not obs_ids and default_obs_ids:
            obs_ids = [str(x).strip() for x in default_obs_ids if str(x).strip()]
        rows = _handoff_observations(conn, node_id, obs_ids)
        if any(row["obs_status"] not in _VALID_FORMAL_OBSERVATIONS for row in rows):
            raise FailClosedError(ERR_INVALID_INPUT, "投稿只允许绑定有效正式观测")

        declared_supersedes = list(
            dict.fromkeys(str(s).strip() for s in (entry.get("supersedes_entry_ids") or []) if str(s).strip())
        )
        raw_citations = [str(c).strip() for c in (entry.get("declared_citations") or []) if str(c).strip()]
        merged_citations = list(dict.fromkeys([*raw_citations, *mounted_caps, *declared_supersedes]))
        tags = [str(t).strip() for t in (entry.get("tags") or []) if str(t).strip()]
        if is_salvage_leaf and target_revise_rid:
            # v0.4.3-alpha.6 SALVAGE 独立打捞隔离：强制绕开同目录自动串联暗门，清空 revises_review_id、新开 lineage_key 并强制进 STAGE1_TRIAGE！
            revises_id = ""
            lineage_key = ""
            salvaged_from_rid = str(target_revise_rid)
            src_type = "SALVAGE"
        else:
            raw_rev_id = str(entry.get("revises_review_id") or "").strip()
            # FIX 退修纯叶子仅交 1 篇稿且未显式填 revises_review_id 时自动回填母单号，避免改目录名导致既判放弃又送 S1 新稿
            if (not raw_rev_id) and target_revise_rid and len(manuscripts) == 1 and bool(int(node["is_revise_leaf"] or 0)):
                raw_rev_id = str(target_revise_rid)
            revises_id, lineage_key = _resolve_lineage_key_for_submission(
                conn,
                family_id=fid,
                revises_review_id=raw_rev_id,
                manuscript_dir_rel_path=paper_dir_rel,
            )
            salvaged_from_rid = ""
            src_type = "SNAPSHOT_MANUSCRIPT"
        prepared.append(
            {
                "title": title,
                "proof": proof,
                "scope": f"摘要：{abstract}\n\n精确成立域：{scope}\n\n标签：{', '.join(tags)}",
                "bound_obs_ids": obs_ids,
                "declared_citations": merged_citations,
                "declared_supersedes": declared_supersedes,
                "capsule_api_md": capsule_api_md[:6000],
                "manuscript_dir_rel_path": paper_dir_rel,
                "supporting_rel_paths": supporting_rels,
                "omitted_large_data_files": omitted_large_files,
                "revises_review_id": revises_id,
                "salvaged_from_review_id": salvaged_from_rid,
                "manuscript_lineage_key": lineage_key,
                "non_blocking": True,
                "source_type": src_type,
            }
        )
    return prepared


def _finalize_revise_leaf_without_resubmit(
    conn: sqlite3.Connection,
    *,
    node: sqlite3.Row,
    target_review_id: str,
    is_passive_interruption: bool,
    is_empty_crash: bool,
    reason_md: str,
    now: str,
    revision_mode: str = "FIX",
) -> dict[str, Any]:
    """退修专员未带重投稿件时的收尾：被动中断最多接盘续修 1 次（保留 revision_mode 与分层优先级）；主动放弃时 FIX 沉 L2(UNRESOLVED_OBJECTION)，SALVAGE 优雅收口绝不重复写 L2。"""
    from .control_plane.tree_frontier import add_frontier_lead
    from .tools_verifier_helpers import archive_to_l2_and_seal

    rid = str(target_review_id or "").strip()
    if not rid:
        return {"outcome": "NO_TARGET_REVIEW"}
    rrow = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (rid,)).fetchone()
    if rrow is None:
        return {"outcome": "TARGET_REVIEW_MISSING"}

    mode_u = str(revision_mode or "FIX").strip().upper()
    if mode_u not in ("FIX", "SALVAGE"):
        mode_u = "FIX"
    tier = str(rrow["candidate_tier"] or "CORE_L3").strip().upper() if "candidate_tier" in rrow.keys() else "CORE_L3"
    base_prio = 300 if mode_u == "SALVAGE" else (400 if tier == "TREE_VERIFIED" else 500)

    consumed_cnt = int(
        conn.execute(
            """
            SELECT COUNT(DISTINCT claimed_by_node_id) AS c
            FROM tree_frontier_leads
            WHERE lead_kind = 'REVISE_MANUSCRIPT' AND target_review_id = ?
              AND claimed_by_node_id IS NOT NULL
            """,
            (rid,),
        ).fetchone()["c"]
        or 0
    )
    fid = str(node["family_id"] or "")
    qid = str(node["question_id"])

    if is_passive_interruption and consumed_cnt < 2 and fid:
        fam = conn.execute("SELECT family_status FROM method_families WHERE family_id = ?", (fid,)).fetchone()
        if fam is not None and str(fam["family_status"]) == "ACTIVE":
            anchor_id = str(rrow["source_node_id"] or node["parent_node_id"] or "") if is_empty_crash else str(node["node_id"])
            nv = int(rrow["novelty_score"] or 7)
            sv = int(rrow["significance_score"] or 7)
            ld = add_frontier_lead(
                conn,
                question_id=qid,
                family_id=fid,
                source_node_id=str(node["node_id"]),
                created_by_source="verifier_revise",
                lead_kind="REVISE_MANUSCRIPT",
                revision_mode=mode_u,
                anchor_node_id=anchor_id or None,
                target_review_id=rid,
                goal_md=f"【中断接盘续修·{mode_u} {rid}】前任退修节点 `{node['node_id']}` 被动中断（未重投），请继承其已修改工作树继续完成 REVISION_TASK.md。",
                priority=base_prio + (nv + sv) * 5,
            )
            return {
                "outcome": "REQUEUED_FOR_RESUME",
                "revision_mode": mode_u,
                "target_review_id": rid,
                "consumed_revise_nodes": consumed_cnt,
                "requeued_lead_id": ld["lead_id"],
                "resume_anchor_node_id": anchor_id,
            }

    # 标母单已消费、撤未认领前沿
    conn.execute(
        "UPDATE review_queue SET feedback_consumed_at = COALESCE(feedback_consumed_at, ?), updated_at = ? WHERE review_id = ?",
        (now, now, rid),
    )
    conn.execute(
        """
        UPDATE tree_frontier_leads SET status = 'DROPPED', updated_at = ?
        WHERE status = 'OPEN' AND lead_kind = 'REVISE_MANUSCRIPT' AND target_review_id = ?
        """,
        (now, rid),
    )
    # SALVAGE 母单在 REFUTED 时已入过 L2，放弃打捞严禁重复写 L2，直接优雅收口！
    if mode_u == "SALVAGE":
        return {
            "outcome": "SALVAGE_ABANDONED_CLEAN",
            "revision_mode": "SALVAGE",
            "target_review_id": rid,
            "consumed_revise_nodes": consumed_cnt,
            "created_l2_id": None,
        }

    clean_reason = str(reason_md or "").strip() or (
        f"退修单 {rid} 连续中断达到上限，自动放弃退修并沉淀未解异议"
        if is_passive_interruption
        else f"退修专员实证确认退修单 {rid} 核心硬伤无解，主动放弃重投"
    )
    l2_id = archive_to_l2_and_seal(
        conn,
        rev=rrow,
        l2_category="UNRESOLVED_OBJECTION",
        title=f"[退修放弃] {rrow['manuscript_title']}",
        abstract_md=clean_reason[:1500],
        refuted_scope=clean_reason[:2000],
        now=now,
        seal_source_node=False,
    )
    return {
        "outcome": "ABANDONED_TO_L2",
        "revision_mode": "FIX",
        "target_review_id": rid,
        "consumed_revise_nodes": consumed_cnt,
        "created_l2_id": l2_id,
    }


def _no_other_active_or_open(conn: sqlite3.Connection, family_id: str) -> bool:
    other_open = int(
        conn.execute(
            """
            SELECT COUNT(*) AS c FROM tree_frontier_leads
            WHERE family_id = ? AND status = 'OPEN'
              AND COALESCE(lead_kind, 'EXTEND') != 'REVISE_MANUSCRIPT'
            """,
            (family_id,),
        ).fetchone()["c"]
        or 0
    )
    return count_active_shovels_in_family(conn, family_id) == 0 and other_open == 0


def _has_pending_family_reviews(conn: sqlite3.Connection, family_id: str) -> bool:
    """检查该学派树是否仍有未决在审稿（防止 CONCLUDE 过早归档导致 REVISE 退修短槽无人认领）。"""
    cnt = int(
        conn.execute(
            """
            SELECT COUNT(*) AS c FROM review_queue r
            JOIN lineage_nodes n ON n.node_id = r.source_node_id
            WHERE n.family_id = ? AND r.review_status IN ('STAGE1_TRIAGE', 'STAGE2_BLIND_VERIFY', 'STAGE1_BLIND', 'STAGE2_UNBLIND')
            """,
            (family_id,),
        ).fetchone()["c"]
        or 0
    )
    return cnt > 0


def _validate_dead_ends_and_holiday_bet(
    *,
    node: sqlite3.Row,
    is_revise_leaf: bool,
    dead_ends: list[dict[str, Any]] | None,
    clean_topics: list[str],
    holiday_bet_outcome: dict[str, Any] | None,
    bound_obs_rows: list[sqlite3.Row],
    now: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """校验并规范化死胡同列表与 62% 夜科学赌注核销（报错均含期望结构与合法枚举）。"""
    clean_dead_ends: list[dict[str, Any]] = []
    transient_env_logs: list[dict[str, Any]] = []
    for idx, de in enumerate(dead_ends or []):
        if not isinstance(de, dict):
            raise FailClosedError(ERR_INVALID_INPUT, f"dead_ends[{idx}] 必须为对象")
        cat = str(de.get("category") or "").strip().upper()
        if cat not in ALLOWED_DEAD_END_CATEGORIES:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"dead_ends[{idx}].category={cat!r} 非法，仅允许 {sorted(ALLOWED_DEAD_END_CATEGORIES)}"
                '（每条须为对象：{"category": "...", "scope_condition_md": "...", "failure_mechanism_md": "..."}）',
            )
        scope_md = str(de.get("scope_condition_md") or "").strip()
        fail_md = str(de.get("failure_mechanism_md") or "").strip()
        if not scope_md or not fail_md:
            raise FailClosedError(ERR_INVALID_INPUT, f"dead_ends[{idx}] 必须包含非空 scope_condition_md 与 failure_mechanism_md")
        raw_topics = de.get("topics") or []
        de_topics = _clean_topics(raw_topics, where=f"dead_ends[{idx}]") if raw_topics else clean_topics[:2]
        if cat == "ENV_FAILURE":
            transient_env_logs.append({"at": now, "kind": "TRANSIENT_ENV_FAILURE", "scope": scope_md[:240], "detail": fail_md[:300]})
            continue
        clean_dead_ends.append(
            {
                "category": cat,
                "topics": de_topics,
                "scope_condition_md": scope_md,
                "failure_mechanism_md": fail_md,
                "bound_obs_id": str(de["bound_obs_id"]).strip() if de.get("bound_obs_id") else None,
                "invalidates_ancestor_node_id": str(de.get("invalidates_ancestor_node_id") or "").strip() or None,
            }
        )

    bet = json.loads(node["holiday_bet_json"] or "{}")
    if (not is_revise_leaf) and "testable_hypothesis_md" in bet:
        raw_hbo_outcome = (
            str(holiday_bet_outcome.get("outcome") or "").strip().upper()
            if isinstance(holiday_bet_outcome, dict)
            else ""
        )
        if not isinstance(holiday_bet_outcome, dict) or raw_hbo_outcome not in ALLOWED_HOLIDAY_OUTCOMES:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                "已登记 62% 夜科学赌注，须传入对象格式 holiday_bet_outcome="
                f'{{"outcome": "{"|".join(sorted(ALLOWED_HOLIDAY_OUTCOMES))}", "note_md": "核销依据或未及验证说明"}}'
                f"（实收 {holiday_bet_outcome!r}；若本代未及验证请填 outcome='UNTESTED' 并写明 note_md，免罚汇入研讨会种子池）",
            )
        note = str(holiday_bet_outcome.get("note_md") or "").strip()
        if not note:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f'夜科学赌注核销必须提供非空 holiday_bet_outcome.note_md（示例：{{"outcome": "{raw_hbo_outcome}", "note_md": "实验核验结果或留待后续验证说明"}}）',
            )
        bet.update(outcome=raw_hbo_outcome, note_md=note)
        if raw_hbo_outcome == "FALSIFIED":
            tested = next((row for row in bound_obs_rows if row["obs_status"] in _VALID_FORMAL_OBSERVATIONS), None)
            clean_dead_ends.append(
                {
                    "category": "SCIENTIFIC_REFUTATION",
                    "topics": ["holiday_bet"],
                    "scope_condition_md": bet["testable_hypothesis_md"],
                    "failure_mechanism_md": note,
                    "bound_obs_id": tested["obs_id"] if tested else None,
                    "invalidates_ancestor_node_id": None,
                }
            )
    elif (not is_revise_leaf) and holiday_bet_outcome is not None:
        raw_out = str(holiday_bet_outcome.get("outcome") or "").strip().upper() if isinstance(holiday_bet_outcome, dict) else ""
        if raw_out not in ("", "UNTESTED"):
            raise FailClosedError(ERR_INVALID_INPUT, "本节点没有待核销的夜科学赌注")

    return clean_dead_ends, transient_env_logs, bet
