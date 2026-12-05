"""GreatWall Agent v0.4.3-alpha.5 学派多叉演化树图与节点微仓库检出引擎（`pull_lineage` + 研讨会只读工作区）。

设计原则（全院统一类 Git 两层视图：View + 本地 Clone）：
1. 第一层 `mode="tree"`（严格 < 10 KB）：展示学派核心机制签名、不可变立树边界 `orthogonal_contrast`、
   缩进式多叉演化树图、完整 `OPEN` 前沿工单池（最多 20 条）与本树待决 `UNTESTED` 夜科学假说；
2. 第二层 `mode="readme"`：干净投影单节点微仓库主页，100% 物理剥离数据库运维列；
3. `mode="filter"`：按机制 `topic` 或关键词跨分叉检索全树（或授权外树）相关节点与失败记录；
4. `mode="checkout"`：探索者与配对期伴随拷贝至本工作树 `.greatwall_donors/<nid>/`（本地可写，远端不可变）；
   参会态伴随与研讨会主席享全院跨树只读视野，落盘只读副本至各自只读工作区 `.greatwall_donors/<nid>/`。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from ..db_schema import (
    ALLOWED_PULL_LINEAGE_MODES,
    ERR_AUTH,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    resolve_storage_paths,
)
from .subproblem_locks import get_subproblem_active_spec_revision
from .tree_frontier import resolve_library_access_tier
from .workspace_sync import (
    _force_remove_tree,
    _safe_copy_file,
    copy_tree_clean,
    list_snapshot_repo_files,
    sync_approved_public_inputs,
)

_SKIP_CHECKOUT_DIRS = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        "inputs",
        ".greatwall_donors",
        ".greatwall_library",
    }
)
_MAX_TREE_UTF8_BYTES = 10000


def _loads_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def scan_node_packages(
    snapshot_or_worktree_abs_path: str,
    candidate_rel_path: str | None = None,
    max_items: int = 32,
    *,
    curated_packages: list[str] | None = None,
) -> list[str]:
    """列出节点微仓库实际收录的文件清单（彻底取消只扫 *.py / 跳过 _*.py 的二次阉割）。"""
    _ = (candidate_rel_path, curated_packages)
    return list_snapshot_repo_files(snapshot_or_worktree_abs_path, max_items=max_items)


def resolve_node_badge(
    node_row: sqlite3.Row | dict[str, Any],
    *,
    core_l3_map: dict[str, list[str]],
    dead_end_counts: dict[str, int],
) -> str:
    """按客观实证证据计算节点在演化树图上的唯一主徽章。"""
    nid = str(node_row["node_id"])
    status = str(node_row["node_status"] or "")
    l3_ids = core_l3_map.get(nid) or []
    if l3_ids:
        return f"[🏆 CORE {', '.join(l3_ids)}]"
    if int(node_row["tree_verified"] or 0) == 1:
        return "[✅ Tree-Verified]"
    if status in ("EXPLORING", "ACTIVE_REVISING"):
        claim = str(node_row["active_claim_md"] or "").strip().replace("\n", " ")[:48]
        return f"[🚧 EXPLORING: {claim}]" if claim else "[🚧 EXPLORING]"
    headline = str(node_row["headline_summary"] or "").strip().replace("\n", " ")[:64]
    if headline:
        return f"[📌 {headline}]"
    de_cnt = dead_end_counts.get(nid, 0)
    if de_cnt > 0 and str(node_row["evidence_grade"] or "NONE") != "MEASURED":
        return f"[❌ Scoped-Failure ×{de_cnt}]"
    if de_cnt > 0 and status == "CLOSED":
        return f"[❌ Scoped-Failure ×{de_cnt}]"
    if int(node_row["is_pruned"] or 0) == 1:
        return "[✂️ PRUNED]"
    return "[📦 SEALED]"


def _fetch_family_core_l3_map(conn: sqlite3.Connection, family_id: str) -> dict[str, list[str]]:
    rows = conn.execute(
        """
        SELECT author_node_id, entry_id
        FROM internal_research_ledger
        WHERE author_family_id = ? AND ledger_type = 'L3_VERIFIED'
          AND is_active = 1 AND COALESCE(entry_tier, 'CORE') = 'CORE'
        ORDER BY created_at ASC
        """,
        (family_id,),
    ).fetchall()
    out: dict[str, list[str]] = {}
    for r in rows:
        nid = str(r["author_node_id"] or "")
        if nid:
            out.setdefault(nid, []).append(str(r["entry_id"]))
    return out


def _fetch_family_dead_end_counts(conn: sqlite3.Connection, family_id: str) -> dict[str, int]:
    rows = conn.execute(
        """
        SELECT node_id, COUNT(*) AS cnt
        FROM lineage_dead_ends
        WHERE family_id = ?
        GROUP BY node_id
        """,
        (family_id,),
    ).fetchall()
    return {str(r["node_id"]): int(r["cnt"] or 0) for r in rows}


def _chmod_tree_readonly(root: Path) -> None:
    """将研讨会只读工作区检出副本或 inputs 设为只读权限，物理防止误写。"""
    for fp in root.rglob("*"):
        if fp.is_file():
            try:
                os.chmod(fp, 0o444)
            except OSError:
                pass


def stage_conference_sandbox(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    conference_id: str,
    refresh_inputs: bool = False,
) -> dict[str, Any]:
    """为研讨会主席幂等装配专属只读工作区 `$PLUGIN_DATA/workspaces/<ws_hash>/conference_sandboxes/<conf_id>/`（含只读公开 inputs/）。"""
    cid = str(conference_id or "").strip()
    if not cid:
        raise FailClosedError(ERR_INVALID_INPUT, "conference_id 不能为空")
    conf = conn.execute(
        "SELECT conference_id, question_id FROM wave_conferences WHERE conference_id = ?",
        (cid,),
    ).fetchone()
    if conf is None:
        raise FailClosedError(ERR_NOT_FOUND, f"研讨会 {cid!r} 不存在")
    qid = str(conf["question_id"] or "").strip()
    safe_cid = re.sub(r"[^a-zA-Z0-9_.-]+", "_", cid) or "conf"
    paths = resolve_storage_paths(workspace_root, create_dirs=True)
    sb_dir = paths["conference_sandboxes_dir"] / safe_cid
    sb_dir.mkdir(parents=True, exist_ok=True)

    p0_row = conn.execute("SELECT shared_inputs_json FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    shared_rels = _loads_list(p0_row["shared_inputs_json"]) if p0_row else []
    q_rev = get_subproblem_active_spec_revision(conn, qid) if qid else 0
    mounted_inputs: list[str] = []
    if workspace_root and Path(workspace_root).is_dir():
        inputs_dir = sb_dir / "inputs"
        if refresh_inputs or not inputs_dir.is_dir():
            if inputs_dir.exists():
                _force_remove_tree(inputs_dir)
            mounted_inputs = sync_approved_public_inputs(
                workspace_root,
                sb_dir,
                [str(x) for x in shared_rels if str(x).strip()],
                spec_revision=q_rev,
                question_id=qid or None,
            )
            if inputs_dir.is_dir():
                _chmod_tree_readonly(inputs_dir)
        else:
            mounted_inputs = sorted(
                fp.relative_to(sb_dir).as_posix()
                for fp in inputs_dir.rglob("*")
                if fp.is_file()
            )
    return {
        "conference_id": cid,
        "question_id": qid,
        "sandbox_abs_path": str(Path(os.path.realpath(str(sb_dir)))),
        "mounted_inputs_count": len(mounted_inputs),
    }


def render_family_tree_markdown(
    conn: sqlite3.Connection,
    *,
    family_id: str,
    focus_node_id: str = "",
    max_bytes: int = _MAX_TREE_UTF8_BYTES,
) -> dict[str, Any]:
    """构建 < 10 KB 的类 GitHub 缩进式多叉演化树图、完整 OPEN 工单池（<=20）与待决夜科学假说。"""
    fam = conn.execute("SELECT * FROM method_families WHERE family_id = ?", (family_id,)).fetchone()
    if fam is None:
        raise FailClosedError(ERR_NOT_FOUND, f"学派谱系树 {family_id!r} 不存在")

    nodes = conn.execute(
        """
        SELECT node_id, parent_node_id, secondary_donor_node_id, generation, branch_kind,
               node_status, evidence_grade, about_md, topics_json, headline_summary,
               packages_json, tree_verified, active_claim_md, intra_merge_node_ids_json,
               is_pruned, holiday_bet_json, created_at
        FROM lineage_nodes
        WHERE family_id = ?
        ORDER BY generation ASC, created_at ASC
        """,
        (family_id,),
    ).fetchall()

    open_leads = conn.execute(
        """
        SELECT lead_id, lead_kind, anchor_node_id, goal_md, priority
        FROM tree_frontier_leads
        WHERE family_id = ? AND status = 'OPEN'
        ORDER BY priority DESC, created_at ASC LIMIT 20
        """,
        (family_id,),
    ).fetchall()

    untested_bets: list[dict[str, str]] = []
    for r in reversed(nodes):
        raw_hb = str(r["holiday_bet_json"] or "").strip()
        if not raw_hb or raw_hb == "{}":
            continue
        try:
            hb = json.loads(raw_hb)
        except Exception:
            hb = {}
        if isinstance(hb, dict) and hb.get("testable_hypothesis_md") and str(hb.get("outcome") or "UNTESTED") == "UNTESTED":
            untested_bets.append(
                {
                    "node_id": str(r["node_id"]),
                    "hypothesis": " ".join(str(hb.get("testable_hypothesis_md") or "").split())[:140],
                }
            )
            if len(untested_bets) >= 8:
                break

    core_l3_map = _fetch_family_core_l3_map(conn, family_id)
    de_counts = _fetch_family_dead_end_counts(conn, family_id)

    sig = str(fam["mechanism_signature"] or "").strip()
    contrast = str(fam["orthogonal_contrast"] or "").strip()
    mandate = str(fam["latest_tree_mandate_md"] or "").strip()

    header_lines: list[str] = [
        f"# 学派演化仓库 `{family_id}` ({fam['family_status']})",
        f"- **核心机制签名**：{sig}",
        f"- **正交思想边界**：{contrast}",
    ]
    if mandate:
        one_line_mandate = " ".join(mandate.split())[:220]
        header_lines.append(f"- **当前战略聚焦**：{one_line_mandate}")

    # 构建父子邻接表与焦点祖先集
    by_id = {str(r["node_id"]): r for r in nodes}
    children_map: dict[str | None, list[sqlite3.Row]] = {}
    for r in nodes:
        pid = str(r["parent_node_id"] or "").strip() or None
        if pid not in by_id:
            pid = None
        children_map.setdefault(pid, []).append(r)

    focus_ancestors: set[str] = set()
    cur_f = str(focus_node_id or "").strip()
    while cur_f and cur_f in by_id and cur_f not in focus_ancestors:
        focus_ancestors.add(cur_f)
        cur_f = str(by_id[cur_f]["parent_node_id"] or "").strip()

    def _format_node_lines(r: sqlite3.Row, prefix: str, connector: str, compact: bool = False) -> list[str]:
        nid = str(r["node_id"])
        badge = resolve_node_badge(r, core_l3_map=core_l3_map, dead_end_counts=de_counts)
        you_mark = " 👈(当前)" if nid == focus_node_id else ""
        topics = [str(t) for t in _loads_list(r["topics_json"]) if str(t)][:4]
        topic_str = f" `{'` `'.join(topics)}`" if topics else ""
        merges = [str(m) for m in _loads_list(r["intra_merge_node_ids_json"]) if str(m)]
        merge_str = f" (⇄ 融合 {','.join(merges)})" if merges else ""
        line1 = f"{prefix}{connector}`{nid}` (G{r['generation']}) {badge}{topic_str}{merge_str}{you_mark}"
        if compact:
            return [line1]
        sub_indent = prefix + ("    " if connector in ("└── ", "") else "│   ")
        out = [line1]
        about = str(r["about_md"] or "").strip().replace("\n", " ")
        if about:
            out.append(f"{sub_indent}About: {about}")
        pkgs = [str(p) for p in _loads_list(r["packages_json"]) if str(p)][:4]
        if pkgs:
            out.append(f"{sub_indent}Packages: {', '.join(pkgs)}")
        return out

    def _render_all(compact_non_key: bool) -> str:
        body: list[str] = ["", "## 多叉演化树图 (Evolution Tree)"]
        if not nodes:
            body.append("- （尚无历史节点）")
        else:
            roots = children_map.get(None, [])

            def _walk(node_list: list[sqlite3.Row], prefix: str, is_root: bool = False) -> None:
                for idx, row in enumerate(node_list):
                    is_last = idx == len(node_list) - 1
                    conn_sym = "" if is_root else ("└── " if is_last else "├── ")
                    nid = str(row["node_id"])
                    is_key = (
                        nid in focus_ancestors
                        or nid in core_l3_map
                        or int(row["tree_verified"] or 0) == 1
                        or bool(str(row["headline_summary"] or "").strip())
                        or str(row["node_status"]) in ("EXPLORING", "ACTIVE_REVISING")
                    )
                    use_compact = compact_non_key and not is_key
                    body.extend(_format_node_lines(row, prefix, conn_sym, compact=use_compact))
                    kids = children_map.get(nid, [])
                    if kids:
                        next_prefix = prefix + ("" if is_root else ("    " if is_last else "│   "))
                        _walk(kids, next_prefix, False)

            _walk(roots, "", True)

        if open_leads:
            body.append("")
            body.append(f"## 待挖前沿池 (Open Frontier Leads, {len(open_leads)})")
            for ld in open_leads:
                goal_one = " ".join(str(ld["goal_md"] or "").split())[:130]
                anc = f" @ `{ld['anchor_node_id']}`" if ld["anchor_node_id"] else ""
                body.append(f"- `{ld['lead_id']}` [{ld['lead_kind']}{anc}] (P={ld['priority']}): {goal_one}")

        if untested_bets:
            body.append("")
            body.append(f"## 本树待决夜科学假说 (Untested Holiday Bets, {len(untested_bets)})")
            for hb in untested_bets:
                body.append(f"- `{hb['node_id']}`: {hb['hypothesis']}")

        return "\n".join(header_lines + body)

    tree_md = _render_all(compact_non_key=False)
    if len(tree_md.encode("utf-8")) > max_bytes:
        tree_md = _render_all(compact_non_key=True)
    if len(tree_md.encode("utf-8")) > max_bytes:
        # 极端超大树保底保留头信息 + 关键活跃/徽章节点摘要，确保活跃末端永不被切丢且 < 10KB
        pinned_tail = [
            f"- `{r['node_id']}` (G{r['generation']}) {resolve_node_badge(r, core_l3_map=core_l3_map, dead_end_counts=de_counts)}"
            for r in nodes
            if str(r["node_status"]) in ("EXPLORING", "ACTIVE_REVISING") or str(r["node_id"]) == focus_node_id
        ]
        tail_block = ("\n## 当前活跃前线\n" + "\n".join(pinned_tail)) if pinned_tail else ""
        budget = max(500, max_bytes - len(tail_block.encode("utf-8")) - 130)
        encoded = tree_md.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
        tree_md = encoded.rsplit("\n", 1)[0] + "\n...（历史次要节点已按 <10KB 预算折叠，可用 mode='filter'|'readme' 精查）" + tail_block

    return {
        "family_id": family_id,
        "family_status": str(fam["family_status"]),
        "node_count": len(nodes),
        "open_leads_count": len(open_leads),
        "untested_holiday_bets_count": len(untested_bets),
        "tree_markdown": tree_md,
    }


def _check_lineage_access(
    conn: sqlite3.Connection,
    *,
    caller_role: str,
    caller_node: sqlite3.Row | None,
    target_family_id: str,
    conference_id: str = "",
) -> tuple[bool, bool]:
    """校验调用方是否有权访问目标 `target_family_id`，返回 `(is_cross_donor, is_conference_readonly)`。"""
    role = str(caller_role or "").strip()
    if role == "conference_chair":
        cid = str(conference_id or "").strip()
        if not cid or conn.execute("SELECT 1 FROM wave_conferences WHERE conference_id = ?", (cid,)).fetchone() is None:
            raise FailClosedError(ERR_AUTH, "研讨会主席调用 pull_lineage 必须绑定有效的 conference_id")
        return True, True
    if caller_node is None:
        raise FailClosedError(ERR_INVALID_INPUT, f"角色 {role!r} 调用 pull_lineage 必须提供有效 node_id")
    tier_info = resolve_library_access_tier(
        conn, caller_role=role, node_row=caller_node, conference_id=conference_id
    )
    own_fid = str(caller_node["family_id"] or "").strip()
    req_fid = str(target_family_id or own_fid).strip()
    if str(tier_info.get("tier")) == "TIER_CONF":
        # 参会态伴随导师享全院跨树只读视野（远端快照不可变，本地 checkout 落盘只读副本）
        return (req_fid != own_fid), True
    if req_fid == own_fid:
        return False, False
    allowed_donors: set[str] = set(tier_info.get("allowed_donor_family_ids") or set())
    if req_fid in allowed_donors:
        return True, False
    raise FailClosedError(
        ERR_AUTH,
        f"谱系隔离拦截：节点 {caller_node['node_id']} (family={own_fid}) 无权访问外树 {req_fid!r}（探索期仅本树及 SYNTHESIS 双亲学派树可访；参会期伴随才开放全院只读跨树视图）",
    )


def execute_pull_lineage(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    caller_role: str,
    node_id: str = "",
    conference_id: str = "",
    mode: str = "tree",
    family_id: str = "",
    target_node_id: str | None = None,
    topic: str = "",
    rel_paths: list[str] | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """统一执行 `pull_lineage` 的 `tree / readme / filter / checkout` 四种模式（全院统一 View + 本地 Clone）。"""
    mode_l = str(mode or "tree").strip().lower()
    if mode_l not in ALLOWED_PULL_LINEAGE_MODES:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 pull_lineage mode={mode!r}，仅支持 {sorted(ALLOWED_PULL_LINEAGE_MODES)}",
        )

    role = str(caller_role or "").strip()
    nid_clean = str(node_id or "").strip()
    cid_clean = str(conference_id or "").strip()
    caller_node: sqlite3.Row | None = None
    if role == "conference_chair":
        if not cid_clean:
            raise FailClosedError(ERR_INVALID_INPUT, "conference_chair 调用 pull_lineage 必须绑定有效的 conference_id")
        conf_row = conn.execute("SELECT conference_id, question_id FROM wave_conferences WHERE conference_id = ?", (cid_clean,)).fetchone()
        if conf_row is None:
            raise FailClosedError(ERR_NOT_FOUND, f"研讨会 {cid_clean!r} 不存在")
        conf_qid = str(conf_row["question_id"] or "")
    else:
        if not nid_clean:
            raise FailClosedError(ERR_INVALID_INPUT, f"角色 {role!r} 调用 pull_lineage 必须提供有效 node_id")
        caller_node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (nid_clean,)).fetchone()
        if caller_node is None:
            raise FailClosedError(ERR_NOT_FOUND, f"调用节点 {nid_clean!r} 不存在")
        conf_qid = str(caller_node["question_id"] or "")

    own_fid = str(caller_node["family_id"] or "").strip() if caller_node is not None else ""
    eff_fid = str(family_id or own_fid).strip()

    if mode_l in ("tree", "filter"):
        if not eff_fid:
            fams = [
                str(r["family_id"])
                for r in conn.execute(
                    "SELECT family_id FROM method_families WHERE question_id = ? ORDER BY created_at ASC",
                    (conf_qid,),
                ).fetchall()
            ]
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"conference_chair 调用 mode={mode_l!r} 必须指定 family_id（本题可选学派：{fams}）",
            )
        is_cross_donor, is_conf_ro = _check_lineage_access(
            conn,
            caller_role=role,
            caller_node=caller_node,
            target_family_id=eff_fid,
            conference_id=cid_clean,
        )
        if mode_l == "tree":
            tree_res = render_family_tree_markdown(
                conn,
                family_id=eff_fid,
                focus_node_id="" if (is_cross_donor or caller_node is None) else str(caller_node["node_id"]),
            )
            return {
                "mode": "tree",
                "is_cross_donor": is_cross_donor,
                "conference_readonly": is_conf_ro,
                **tree_res,
            }
        q_kw = str(topic or "").strip().lower()
        cap = max(1, min(int(limit or 20), 50))
        core_l3_map = _fetch_family_core_l3_map(conn, eff_fid)
        de_counts = _fetch_family_dead_end_counts(conn, eff_fid)

        all_nodes = conn.execute(
            """
            SELECT node_id, generation, node_status, evidence_grade, about_md, topics_json,
                   headline_summary, readme_md, packages_json, tree_verified, active_claim_md, is_pruned
            FROM lineage_nodes
            WHERE family_id = ?
            ORDER BY generation DESC, created_at DESC
            """,
            (eff_fid,),
        ).fetchall()
        matched_nodes: list[dict[str, Any]] = []
        for r in all_nodes:
            topics_l = [str(t) for t in _loads_list(r["topics_json"])]
            haystack = " ".join([*topics_l, str(r["about_md"] or ""), str(r["headline_summary"] or ""), str(r["readme_md"] or "")]).lower()
            if not q_kw or q_kw in haystack:
                matched_nodes.append(
                    {
                        "node_id": str(r["node_id"]),
                        "generation": int(r["generation"]),
                        "badge": resolve_node_badge(r, core_l3_map=core_l3_map, dead_end_counts=de_counts),
                        "topics": topics_l,
                        "about_md": str(r["about_md"] or ""),
                        "packages": _loads_list(r["packages_json"]),
                    }
                )
                if len(matched_nodes) >= cap:
                    break

        all_des = conn.execute(
            """
            SELECT dead_end_id, node_id, category, topics_json, scope_condition_md, failure_mechanism_md, bound_obs_id
            FROM lineage_dead_ends
            WHERE family_id = ?
            ORDER BY created_at DESC
            """,
            (eff_fid,),
        ).fetchall()
        matched_des: list[dict[str, Any]] = []
        for d in all_des:
            d_topics = [str(t) for t in _loads_list(d["topics_json"])]
            dhay = " ".join([*d_topics, str(d["scope_condition_md"] or ""), str(d["failure_mechanism_md"] or "")]).lower()
            if not q_kw or q_kw in dhay:
                matched_des.append(
                    {
                        "dead_end_id": str(d["dead_end_id"]),
                        "node_id": str(d["node_id"]),
                        "category": str(d["category"]),
                        "topics": d_topics,
                        "scope_condition_md": str(d["scope_condition_md"]),
                        "failure_mechanism_md": str(d["failure_mechanism_md"]),
                        "bound_obs_id": d["bound_obs_id"],
                    }
                )
                if len(matched_des) >= cap:
                    break

        return {
            "mode": "filter",
            "family_id": eff_fid,
            "topic_query": topic,
            "conference_readonly": is_conf_ro,
            "matched_nodes": matched_nodes,
            "matched_dead_ends": matched_des,
        }

    if mode_l == "readme":
        tgt_id = str(target_node_id or nid_clean).strip()
        if not tgt_id:
            raise FailClosedError(ERR_INVALID_INPUT, "mode='readme' 必须指定 target_node_id")
        trow = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (tgt_id,)).fetchone()
        if trow is None:
            raise FailClosedError(ERR_NOT_FOUND, f"目标节点 {tgt_id!r} 不存在")
        tgt_fid = str(trow["family_id"] or "").strip()
        is_cross, is_conf_ro = _check_lineage_access(
            conn,
            caller_role=role,
            caller_node=caller_node,
            target_family_id=tgt_fid,
            conference_id=cid_clean,
        )
        core_l3_map = _fetch_family_core_l3_map(conn, tgt_fid) if tgt_fid else {}
        de_counts = _fetch_family_dead_end_counts(conn, tgt_fid) if tgt_fid else {}
        badge = resolve_node_badge(trow, core_l3_map=core_l3_map, dead_end_counts=de_counts)

        bound_ids = [str(x) for x in _loads_list(trow["bound_obs_ids_json"]) if str(x)]
        obs_list: list[dict[str, Any]] = []
        if bound_ids:
            ph = ",".join("?" for _ in bound_ids)
            for orow in conn.execute(
                f"SELECT obs_id, instrument_id, instrument_version, obs_status, tracks_json FROM observations WHERE obs_id IN ({ph})",
                tuple(bound_ids),
            ).fetchall():
                obs_list.append(
                    {
                        "obs_id": str(orow["obs_id"]),
                        "instrument": f"{orow['instrument_id']}@v{orow['instrument_version']}",
                        "obs_status": str(orow["obs_status"]),
                        "tracks": json.loads(orow["tracks_json"] or "{}"),
                    }
                )

        de_rows = conn.execute(
            """
            SELECT dead_end_id, category, topics_json, scope_condition_md, failure_mechanism_md, bound_obs_id
            FROM lineage_dead_ends
            WHERE node_id = ?
            ORDER BY created_at ASC
            """,
            (tgt_id,),
        ).fetchall()
        dead_ends_clean = [
            {
                "dead_end_id": str(d["dead_end_id"]),
                "category": str(d["category"]),
                "topics": _loads_list(d["topics_json"]),
                "scope_condition_md": str(d["scope_condition_md"]),
                "failure_mechanism_md": str(d["failure_mechanism_md"]),
                "bound_obs_id": d["bound_obs_id"],
            }
            for d in de_rows
        ]

        # 100% 物理剥离数据库运维列，仅投影干净学术微仓库视图
        return {
            "mode": "readme",
            "is_cross_donor": is_cross,
            "conference_readonly": is_conf_ro,
            "repository": {
                "node_id": tgt_id,
                "family_id": tgt_fid,
                "parent_node_id": trow["parent_node_id"],
                "generation": int(trow["generation"]),
                "branch_kind": str(trow["branch_kind"]),
                "badge": badge,
                "about_md": str(trow["about_md"] or ""),
                "topics": _loads_list(trow["topics_json"]),
                "headline_summary": str(trow["headline_summary"] or ""),
                "spawn_guidance_md": str(trow["spawn_guidance_md"] or ""),
                "readme_md": str(trow["readme_md"] or ""),
                "explorer_summary_md": str(trow["explorer_summary_md"] or ""),
                "tree_verified": bool(int(trow["tree_verified"] or 0)),
                "verifier_receipt_md": str(trow["verifier_receipt_md"] or ""),
                "verified_review_id": trow["verified_review_id"],
                "packages": _loads_list(trow["packages_json"]),
                "formal_observations": obs_list,
                "scoped_dead_ends": dead_ends_clean,
            },
        }

    # mode == "checkout"：
    # - explorer / 未封存配对期伴随 -> 本工作树 .greatwall_donors/<tgt>/ 可写拷贝 (readonly=False)
    # - 参会态伴随 (TIER_CONF) -> 原工作树 .greatwall_donors/<tgt>/ 全院只读拷贝 (readonly=True)
    # - conference_chair -> conference_sandboxes/<conf_id>/.greatwall_donors/<tgt>/ 全院只读拷贝 (readonly=True)
    if role not in ("explorer", "lineage_companion", "conference_chair"):
        raise FailClosedError(ERR_AUTH, "mode='checkout' 仅限 explorer、lineage_companion 或 conference_chair 执行")
    tgt_id = str(target_node_id or "").strip()
    if not tgt_id:
        raise FailClosedError(ERR_INVALID_INPUT, "mode='checkout' 必须指定 target_node_id")
    if caller_node is not None and tgt_id == str(caller_node["node_id"]):
        raise FailClosedError(ERR_INVALID_INPUT, "无需检出当前节点自身")

    trow = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (tgt_id,)).fetchone()
    if trow is None:
        raise FailClosedError(ERR_NOT_FOUND, f"目标节点 {tgt_id!r} 不存在")
    tgt_fid = str(trow["family_id"] or "").strip()
    is_cross, is_conf_ro = _check_lineage_access(
        conn,
        caller_role=role,
        caller_node=caller_node,
        target_family_id=tgt_fid,
        conference_id=cid_clean,
    )

    if role == "lineage_companion" and caller_node is not None and str(caller_node["briefing_sealed_at"] or "").strip() and not is_conf_ro:
        raise FailClosedError(ERR_LOCKED, "已封存伴随导师当前未处于活跃研讨会参会席中，禁止调用 mode='checkout'")

    src_snap = str(trow["retained_snapshot_abs_path"] or "").strip()
    src_wt = str(trow["worktree_abs_path"] or "").strip()
    src_root = (
        Path(os.path.realpath(src_snap))
        if (src_snap and Path(src_snap).is_dir())
        else (Path(os.path.realpath(src_wt)) if (src_wt and Path(src_wt).is_dir()) else None)
    )
    if src_root is None:
        raise FailClosedError(ERR_NOT_FOUND, f"目标节点 {tgt_id!r} 未找到可用的物理快照或工作树目录")

    if role == "conference_chair":
        staged = stage_conference_sandbox(conn, workspace_root=workspace_root, conference_id=cid_clean)
        caller_wt = Path(os.path.realpath(str(staged["sandbox_abs_path"])))
    else:
        assert caller_node is not None
        caller_wt = Path(os.path.realpath(str(caller_node["worktree_abs_path"])))
        if not caller_wt.is_dir():
            raise FailClosedError(ERR_NOT_FOUND, f"当前节点工作树不存在: {caller_wt}")

    # 若原工作树目录在封存时被设为只读，先确保其顶层可创建 `.greatwall_donors` 抽屉
    donors_parent = caller_wt / ".greatwall_donors"
    for p_dir in (caller_wt, donors_parent):
        if p_dir.exists():
            try:
                os.chmod(p_dir, 0o755)
            except OSError:
                pass
    drawer_root = donors_parent / tgt_id
    req_rels = [str(p).strip().replace("\\", "/").strip("/") for p in (rel_paths or []) if str(p).strip()]
    if not req_rels:
        if drawer_root.exists():
            _force_remove_tree(drawer_root)
        drawer_root.mkdir(parents=True, exist_ok=True)
        copy_tree_clean(src_root, drawer_root, readonly=is_conf_ro, skip_names=_SKIP_CHECKOUT_DIRS)
    else:
        drawer_root.mkdir(parents=True, exist_ok=True)
        for rel in req_rels:
            if ".." in Path(rel).parts:
                raise FailClosedError(ERR_AUTH, f"非法相对路径越界: {rel!r}")
            cand = Path(os.path.realpath(src_root / rel))
            try:
                cand.relative_to(src_root)
            except ValueError as exc:
                raise FailClosedError(ERR_AUTH, f"检出路径越出源快照边界: {rel!r}") from exc
            if cand.is_file():
                _safe_copy_file(cand, drawer_root / rel)
            elif cand.is_dir():
                sub_dst = drawer_root / rel
                if sub_dst.exists():
                    _force_remove_tree(sub_dst)
                copy_tree_clean(cand, sub_dst, readonly=is_conf_ro, skip_names=_SKIP_CHECKOUT_DIRS)

    # 保持唯一完整 README.md（微仓库已原装落盘 README.md 时绝不覆盖）
    readme_fp = drawer_root / "README.md"
    if not readme_fp.is_file():
        try:
            readme_fp.write_text(
                f"# 节点微仓库 `{tgt_id}` ({tgt_fid})\n\n"
                f"- **About**：{trow['about_md'] or ''}\n"
                f"- **Topics**：{', '.join(str(x) for x in _loads_list(trow['topics_json']))}\n\n"
                f"{trow['readme_md'] or ''}\n",
                encoding="utf-8",
            )
        except OSError:
            pass
    if is_conf_ro:
        _chmod_tree_readonly(drawer_root)

    checked_out = sorted(
        fp.relative_to(caller_wt).as_posix()
        for fp in drawer_root.rglob("*")
        if fp.is_file() and "__pycache__" not in fp.parts and fp.suffix.lower() != ".pyc"
    )
    return {
        "mode": "checkout",
        "target_node_id": tgt_id,
        "target_family_id": tgt_fid,
        "is_cross_donor": is_cross,
        "conference_readonly": is_conf_ro,
        "mount_dir_rel": drawer_root.relative_to(caller_wt).as_posix(),
        "local_writable": not is_conf_ro,
        "checked_out_files": checked_out,
    }
