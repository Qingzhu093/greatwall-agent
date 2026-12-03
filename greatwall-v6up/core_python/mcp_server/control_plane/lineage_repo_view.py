"""GreatWall Agent v0.4 学派多叉演化树图与节点微仓库检出引擎（`pull_lineage` 核心实现）。

设计原则（类 GitHub 演化仓库）：
1. 第一层 `mode="tree"`（严格 < 4 KB）：展示学派核心思想边界 `orthogonal_contrast`、<=5 条全树置顶公理 `Pinned Axioms`、
   以及带客观硬徽章（[🏆 CORE L3-###] / [✅ Tree-Verified] / [📌 进展摘要] / [❌ Scoped-Failure] / [🚧 EXPLORING]）、
   `topics`、完整一句话 `About` 与可检出 `Packages` 的缩进式多叉演化树图；
2. 第二层 `mode="readme"`：干净投影单节点微仓库主页（动机、推导/实验发现、精确边界死胡同、正式观测、盲审回执、Packages），
   100% 物理剥离全部数据库运维列；
3. `mode="filter"`：按机制 `topic` 或关键词跨分叉检索全树（或 SYNTHESIS 双亲树）相关节点与失败记录；
4. `mode="checkout"`：一键检出同树旁系/远祖节点的干净资产至 `.greatwall_intra_donors/<nid>/`（可选拷入本地 `tools/`），
   跨树合体初代（`SYNTHESIS`）特许检出双亲任意历史节点资产至 `.greatwall_donors/<nid>/`。
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import stat
from pathlib import Path
from typing import Any

from ..db_schema import (
    ALLOWED_PULL_LINEAGE_MODES,
    ERR_AUTH,
    ERR_INVALID_INPUT,
    ERR_NOT_FOUND,
    FailClosedError,
)
from .tree_frontier import resolve_library_access_tier

_SKIP_SCAN_DIRS = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        "inputs",
        ".parent_archive",
        ".greatwall_donors",
        ".greatwall_intra_donors",
        ".greatwall_library",
        "runs",
    }
)
_CLEAN_ASSET_EXTS = frozenset(
    {".py", ".json", ".csv", ".tsv", ".md", ".txt", ".yaml", ".yml", ".tex", ".lean", ".sql"}
)
_MAX_TREE_UTF8_BYTES = 3850


def _loads_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        val = json.loads(str(raw))
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _set_readonly_recursive(root: Path) -> None:
    if not root.exists():
        return
    for p in root.rglob("*"):
        try:
            if p.is_file():
                os.chmod(p, 0o444)
        except OSError:
            pass


def _link_or_copy_file(src: Path, dst: Path, *, readonly: bool = True) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        try:
            os.chmod(dst, stat.S_IWRITE | stat.S_IREAD)
            dst.unlink()
        except OSError:
            pass
    linked = False
    try:
        os.link(src, dst)
        linked = True
    except OSError:
        shutil.copy2(src, dst)
    if readonly and not linked:
        try:
            os.chmod(dst, 0o444)
        except OSError:
            pass
    elif readonly and linked:
        # 注意：os.link 共享 inode，仅当源在不可变快照目录或需要只读时设 0o444
        try:
            os.chmod(dst, 0o444)
        except OSError:
            pass


def scan_node_packages(
    worktree_abs_path: str,
    candidate_rel_path: str | None = None,
    max_items: int = 16,
) -> list[str]:
    """扫描节点工作树内干净可复用的代码模块、论文主稿与顶层汇总产物，供写入 `lineage_nodes.packages_json`。"""
    wt = Path(os.path.realpath(worktree_abs_path or ""))
    if not wt.is_dir():
        return []
    pkgs: list[str] = []
    seen: set[str] = set()

    def _add(rel_posix: str) -> None:
        norm = rel_posix.strip().strip("/")
        if not norm or norm in seen or len(pkgs) >= max_items:
            return
        seen.add(norm)
        pkgs.append(norm)

    if candidate_rel_path:
        c_rel = str(candidate_rel_path).strip().replace("\\", "/").strip("/")
        if c_rel and (wt / c_rel).is_file():
            _add(c_rel)

    tools_dir = wt / "tools"
    if tools_dir.is_dir():
        for fp in sorted(tools_dir.rglob("*.py")):
            if "__pycache__" in fp.parts or "shared_probes" in fp.parts or fp.name.startswith("_"):
                continue
            _add(fp.relative_to(wt).as_posix())

    papers_dir = wt / "papers"
    if papers_dir.is_dir():
        for slug_dir in sorted(papers_dir.iterdir()):
            if not slug_dir.is_dir():
                continue
            paper_md = slug_dir / "paper.md"
            if paper_md.is_file():
                _add(paper_md.relative_to(wt).as_posix())

    for child in sorted(wt.iterdir()):
        if not child.is_file() or child.name.startswith("."):
            continue
        if child.suffix.lower() in _CLEAN_ASSET_EXTS and child.stat().st_size <= 512 * 1024:
            _add(child.name)

    return pkgs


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


def render_family_tree_markdown(
    conn: sqlite3.Connection,
    *,
    family_id: str,
    focus_node_id: str = "",
    max_bytes: int = _MAX_TREE_UTF8_BYTES,
) -> dict[str, Any]:
    """构建 < 4 KB 的类 GitHub 缩进式多叉演化树图与学派置顶头信息。"""
    fam = conn.execute("SELECT * FROM method_families WHERE family_id = ?", (family_id,)).fetchone()
    if fam is None:
        raise FailClosedError(ERR_NOT_FOUND, f"学派谱系树 {family_id!r} 不存在")

    nodes = conn.execute(
        """
        SELECT node_id, parent_node_id, secondary_donor_node_id, generation, branch_kind,
               node_status, evidence_grade, about_md, topics_json, headline_summary,
               packages_json, tree_verified, active_claim_md, intra_merge_node_ids_json,
               is_pruned, created_at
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
        ORDER BY priority DESC, created_at ASC LIMIT 5
        """,
        (family_id,),
    ).fetchall()

    core_l3_map = _fetch_family_core_l3_map(conn, family_id)
    de_counts = _fetch_family_dead_end_counts(conn, family_id)

    axioms = [str(x).strip() for x in _loads_list(fam["pinned_axioms_json"]) if str(x).strip()][:5]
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
    if axioms:
        header_lines.append("- **置顶公理 (Pinned Axioms)**：")
        for idx, ax in enumerate(axioms, 1):
            header_lines.append(f"  {idx}. {ax[:160]}")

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
            body.append("## 待挖前沿池 (Open Frontier Leads)")
            for ld in open_leads:
                goal_one = " ".join(str(ld["goal_md"] or "").split())[:110]
                anc = f" @ `{ld['anchor_node_id']}`" if ld["anchor_node_id"] else ""
                body.append(f"- `{ld['lead_id']}` [{ld['lead_kind']}{anc}] (P={ld['priority']}): {goal_one}")

        return "\n".join(header_lines + body)

    tree_md = _render_all(compact_non_key=False)
    if len(tree_md.encode("utf-8")) > max_bytes:
        tree_md = _render_all(compact_non_key=True)
    if len(tree_md.encode("utf-8")) > max_bytes:
        # 极端超大树保底保留头信息 + 关键活跃/徽章节点摘要，确保活跃末端永不被切丢且 < 4KB
        pinned_tail = [
            f"- `{r['node_id']}` (G{r['generation']}) {resolve_node_badge(r, core_l3_map=core_l3_map, dead_end_counts=de_counts)}"
            for r in nodes
            if str(r["node_status"]) in ("EXPLORING", "ACTIVE_REVISING") or str(r["node_id"]) == focus_node_id
        ]
        tail_block = ("\n## 当前活跃前线\n" + "\n".join(pinned_tail)) if pinned_tail else ""
        budget = max(500, max_bytes - len(tail_block.encode("utf-8")) - 130)
        encoded = tree_md.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
        tree_md = encoded.rsplit("\n", 1)[0] + "\n...（历史次要节点已按 <4KB 预算折叠，可用 mode='filter'|'readme' 精查）" + tail_block

    return {
        "family_id": family_id,
        "family_status": str(fam["family_status"]),
        "node_count": len(nodes),
        "pinned_axioms": axioms,
        "open_leads_count": len(open_leads),
        "tree_markdown": tree_md,
    }


def _check_lineage_access(
    conn: sqlite3.Connection,
    *,
    caller_role: str,
    caller_node: sqlite3.Row,
    target_family_id: str,
) -> bool:
    """校验调用节点是否有权访问目标 `target_family_id`，返回 `is_cross_donor`（是否为跨树合体双亲访问）。"""
    own_fid = str(caller_node["family_id"] or "").strip()
    req_fid = str(target_family_id or own_fid).strip()
    if req_fid == own_fid:
        return False
    tier_info = resolve_library_access_tier(conn, caller_role=caller_role, node_row=caller_node)
    allowed_donors: set[str] = set(tier_info.get("allowed_donor_family_ids") or set())
    if req_fid in allowed_donors:
        return True
    raise FailClosedError(
        ERR_AUTH,
        f"谱系隔离拦截：节点 {caller_node['node_id']} (family={own_fid}) 无权访问外树 {req_fid!r}（仅 SYNTHESIS 合体树特许访问双亲学派树）",
    )


def execute_pull_lineage(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    caller_role: str,
    node_id: str,
    mode: str = "tree",
    family_id: str = "",
    target_node_id: str | None = None,
    topic: str = "",
    rel_paths: list[str] | None = None,
    copy_to_local_tools: bool = False,
    limit: int = 20,
) -> dict[str, Any]:
    """统一执行 `pull_lineage` 的 `tree / readme / filter / checkout` 四种模式。"""
    mode_l = str(mode or "tree").strip().lower()
    if mode_l not in ALLOWED_PULL_LINEAGE_MODES:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 pull_lineage mode={mode!r}，仅支持 {sorted(ALLOWED_PULL_LINEAGE_MODES)}",
        )

    caller_node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (node_id,)).fetchone()
    if caller_node is None:
        raise FailClosedError(ERR_NOT_FOUND, f"调用节点 {node_id!r} 不存在")

    own_fid = str(caller_node["family_id"] or "").strip()
    eff_fid = str(family_id or own_fid).strip()
    is_cross_donor = _check_lineage_access(
        conn, caller_role=caller_role, caller_node=caller_node, target_family_id=eff_fid
    )

    if mode_l == "tree":
        tree_res = render_family_tree_markdown(
            conn,
            family_id=eff_fid,
            focus_node_id="" if is_cross_donor else str(caller_node["node_id"]),
        )
        return {
            "mode": "tree",
            "is_cross_donor": is_cross_donor,
            **tree_res,
        }

    if mode_l == "readme":
        tgt_id = str(target_node_id or node_id).strip()
        trow = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (tgt_id,)).fetchone()
        if trow is None:
            raise FailClosedError(ERR_NOT_FOUND, f"目标节点 {tgt_id!r} 不存在")
        tgt_fid = str(trow["family_id"] or "").strip()
        is_cross = _check_lineage_access(
            conn, caller_role=caller_role, caller_node=caller_node, target_family_id=tgt_fid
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

    if mode_l == "filter":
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
            "matched_nodes": matched_nodes,
            "matched_dead_ends": matched_des,
        }

    # mode == "checkout"
    if caller_role != "explorer":
        raise FailClosedError(ERR_AUTH, "mode='checkout' 物理检出文件仅限 explorer 角色在自身工作树内执行")
    tgt_id = str(target_node_id or "").strip()
    if not tgt_id:
        raise FailClosedError(ERR_INVALID_INPUT, "mode='checkout' 必须指定 target_node_id")
    if tgt_id == str(caller_node["node_id"]):
        raise FailClosedError(ERR_INVALID_INPUT, "无需检出当前节点自身")

    trow = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (tgt_id,)).fetchone()
    if trow is None:
        raise FailClosedError(ERR_NOT_FOUND, f"目标节点 {tgt_id!r} 不存在")
    tgt_fid = str(trow["family_id"] or "").strip()
    is_cross = _check_lineage_access(
        conn, caller_role=caller_role, caller_node=caller_node, target_family_id=tgt_fid
    )

    src_snap = str(trow["retained_snapshot_abs_path"] or "").strip()
    src_wt = str(trow["worktree_abs_path"] or "").strip()
    src_root = (
        Path(os.path.realpath(src_snap))
        if (src_snap and Path(src_snap).is_dir())
        else (Path(os.path.realpath(src_wt)) if (src_wt and Path(src_wt).is_dir()) else None)
    )
    if src_root is None:
        raise FailClosedError(ERR_NOT_FOUND, f"目标节点 {tgt_id!r} 未找到可用的物理快照或工作树目录")

    caller_wt = Path(os.path.realpath(str(caller_node["worktree_abs_path"])))
    if not caller_wt.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"当前节点工作树不存在: {caller_wt}")

    # v0.4.2：同树检出与跨树双亲检出统一落盘至 .greatwall_donors/<target_node_id>/（消除两套目录命名分裂）
    drawer_root = caller_wt / ".greatwall_donors" / tgt_id
    drawer_root.mkdir(parents=True, exist_ok=True)

    req_rels = [str(p).strip().replace("\\", "/").strip("/") for p in (rel_paths or []) if str(p).strip()]
    if not req_rels:
        pkg_rels = [str(p) for p in _loads_list(trow["packages_json"]) if str(p)]
        if not pkg_rels:
            pkg_rels = scan_node_packages(str(src_root), trow["candidate_rel_path"], max_items=32)
        req_rels = pkg_rels

    checked_out: list[str] = []
    copied_to_tools: list[str] = []
    for rel in req_rels:
        if ".." in Path(rel).parts:
            raise FailClosedError(ERR_AUTH, f"非法相对路径越界: {rel!r}")
        cand = Path(os.path.realpath(src_root / rel))
        try:
            cand.relative_to(src_root)
        except ValueError as exc:
            raise FailClosedError(ERR_AUTH, f"检出路径越出源快照边界: {rel!r}") from exc
        if not cand.is_file():
            continue
        dst_ro = drawer_root / rel
        _link_or_copy_file(cand, dst_ro, readonly=True)
        checked_out.append(dst_ro.relative_to(caller_wt).as_posix())

        if copy_to_local_tools and rel.startswith("tools/") and rel.endswith(".py"):
            local_dst = caller_wt / rel
            local_dst.parent.mkdir(parents=True, exist_ok=True)
            if not local_dst.exists():
                shutil.copy2(cand, local_dst)
                try:
                    os.chmod(local_dst, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
                copied_to_tools.append(rel)

    readme_preview = drawer_root / "NODE_README.md"
    try:
        if readme_preview.exists():
            os.chmod(readme_preview, stat.S_IWRITE | stat.S_IREAD)
        readme_preview.write_text(
            f"# 检出节点 `{tgt_id}` ({tgt_fid})\n\n"
            f"- **About**: {trow['about_md'] or ''}\n"
            f"- **Topics**: {', '.join(str(x) for x in _loads_list(trow['topics_json']))}\n\n"
            f"{trow['readme_md'] or ''}\n",
            encoding="utf-8",
        )
        os.chmod(readme_preview, 0o444)
    except OSError:
        pass
    _set_readonly_recursive(drawer_root)

    return {
        "mode": "checkout",
        "target_node_id": tgt_id,
        "target_family_id": tgt_fid,
        "is_cross_donor": is_cross,
        "mount_dir_rel": drawer_root.relative_to(caller_wt).as_posix(),
        "checked_out_files": checked_out,
        "copied_to_local_tools": copied_to_tools,
    }
