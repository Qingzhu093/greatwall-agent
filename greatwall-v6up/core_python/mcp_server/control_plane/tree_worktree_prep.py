"""控制面子域（v0.4）：5+1 类分支独占工作树检出规则、`.parent_archive/` 同卷硬链接只读抽屉与退修任务单装配。"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import stat
from pathlib import Path

from .subproblem_locks import get_subproblem_active_spec_revision
from .workspace_sync import (
    hardlink_or_copy_readonly_tree,
    sync_approved_public_inputs,
    sync_public_instruments_and_skills_to_worktree,
)

_SKIP_MOUNT_NAMES = frozenset(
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
    }
)
_CLEAN_TOP_EXTS = frozenset({".py", ".json", ".csv", ".tsv", ".md", ".txt", ".yaml", ".yml", ".tex", ".lean"})
_MAX_CLEAN_TOP_BYTES = 512 * 1024


def _set_tree_readonly(root: Path) -> None:
    if not root.exists():
        return
    for p in root.rglob("*"):
        try:
            if p.is_file():
                os.chmod(p, 0o444)
        except OSError:
            pass


def _copy_dir_clean(src: Path, dst: Path, *, skip_names: frozenset[str] = frozenset()) -> None:
    if not src.is_dir():
        return
    merged_skip = _SKIP_MOUNT_NAMES | skip_names
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name in merged_skip:
            continue
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(
                item,
                target,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"),
                dirs_exist_ok=True,
            )
        elif item.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            try:
                os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass


def _copy_curated_clean_desktop(src_base: Path, wt_dir: Path, candidate_rel_path: str | None = None) -> None:
    """顺延/回溯时的桌面自动保洁：仅继承干净 `tools/*.py`、`papers/` 与轻量顶层入口工件，杜绝千文件雪球。"""
    tools_src = src_base / "tools"
    if tools_src.is_dir():
        for py_fp in sorted(tools_src.rglob("*.py")):
            if "__pycache__" in py_fp.parts or "shared_probes" in py_fp.parts:
                continue
            rel = py_fp.relative_to(src_base)
            dst_fp = wt_dir / rel
            dst_fp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(py_fp, dst_fp)
            try:
                os.chmod(dst_fp, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass

    papers_src = src_base / "papers"
    if papers_src.is_dir():
        _copy_dir_clean(papers_src, wt_dir / "papers")

    if candidate_rel_path:
        c_rel = str(candidate_rel_path).strip().replace("\\", "/").strip("/")
        if c_rel and ".." not in Path(c_rel).parts:
            c_fp = src_base / c_rel
            if c_fp.is_file():
                dst_c = wt_dir / c_rel
                dst_c.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(c_fp, dst_c)
                try:
                    os.chmod(dst_c, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass

    _EPHEMERAL_TASK_FILES = frozenset({"REVISION_TASK.md", "MERGE_BRIEF.md"})
    for child in sorted(src_base.iterdir()):
        if not child.is_file() or child.name.startswith("."):
            continue
        if child.name in _EPHEMERAL_TASK_FILES:
            continue
        if child.suffix.lower() not in _CLEAN_TOP_EXTS:
            continue
        try:
            if child.stat().st_size > _MAX_CLEAN_TOP_BYTES:
                continue
        except OSError:
            continue
        dst_top = wt_dir / child.name
        if not dst_top.exists():
            shutil.copy2(child, dst_top)
            try:
                os.chmod(dst_top, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass


def _list_compact_file_tree(root: Path, max_files: int = 24) -> list[str]:
    if not root.is_dir():
        return []
    rels: list[str] = []
    for fp in sorted(root.rglob("*")):
        if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix.lower() == ".pyc":
            continue
        rels.append(fp.relative_to(root).as_posix())
        if len(rels) >= max_files:
            break
    return rels


def write_published_markers_to_worktree(
    conn: sqlite3.Connection,
    family_id: str,
    worktree_path: Path,
) -> list[str]:
    """为本树历史上已录用 L3 的 `papers/<slug>/` 写入只读标记 `PUBLISHED_AS_<L3-ID>.json`，拦截未改动重投。"""
    if not family_id or not worktree_path.is_dir():
        return []
    rows = conn.execute(
        """
        SELECT l.entry_id, l.verified_review_id, r.manuscript_dir_rel_path, r.manuscript_title
        FROM internal_research_ledger l
        JOIN review_queue r ON r.review_id = l.verified_review_id
        WHERE l.ledger_type = 'L3_VERIFIED'
          AND l.is_active = 1
          AND l.author_family_id = ?
          AND COALESCE(r.manuscript_dir_rel_path, '') != ''
        """,
        (family_id,),
    ).fetchall()
    written: list[str] = []
    for r in rows:
        rel_dir = str(r["manuscript_dir_rel_path"] or "").strip().strip("/").replace("\\", "/")
        if not rel_dir:
            continue
        target_dir = worktree_path / rel_dir
        if not target_dir.is_dir():
            continue
        paper_fp = target_dir / "paper.md"
        paper_sha = hashlib.sha256(paper_fp.read_bytes()).hexdigest() if paper_fp.is_file() else ""
        marker_name = f"PUBLISHED_AS_{r['entry_id']}.json"
        marker_fp = target_dir / marker_name
        try:
            if marker_fp.exists():
                os.chmod(marker_fp, 0o644)
            marker_fp.write_text(
                json.dumps(
                    {
                        "entry_id": str(r["entry_id"]),
                        "review_id": str(r["verified_review_id"] or ""),
                        "title": str(r["manuscript_title"] or ""),
                        "manuscript_dir_rel_path": rel_dir,
                        "paper_md_sha256": paper_sha,
                        "note": "该论文目录已通过盲审录用为 L3；严禁未实质修改即重复投稿，发表新成果请新建 papers/<new_slug>/。",
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            os.chmod(marker_fp, 0o444)
            written.append(f"{rel_dir}/{marker_name}")
        except OSError:
            continue
    return written


def _prepare_revision_task_bundle(
    conn: sqlite3.Connection,
    *,
    target_review_id: str,
    wt_dir: Path,
    anchor_node: sqlite3.Row | None = None,
) -> None:
    """`REVISE_MANUSCRIPT` 专属装配：首次退修恢复母稿快照；中断接盘续修优先继承前任杂务已改一半的代码与正文，并生成 `REVISION_TASK.md`。"""
    rrow = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (target_review_id,)).fetchone()
    if rrow is None:
        return

    # 暗雷 1 修复：若为中断接盘续修（anchor_node 不是原始母稿源节点），严禁用旧母稿快照覆写前任杂务已修改的工作树！
    is_resuming_interrupted = (
        anchor_node is not None and str(anchor_node["node_id"] or "") != str(rrow["source_node_id"] or "")
    )
    copied_source = False
    if is_resuming_interrupted and anchor_node is not None:
        anc_snap = str(anchor_node["retained_snapshot_abs_path"] or "").strip()
        anc_wt = str(anchor_node["worktree_abs_path"] or "").strip()
        src_cand = Path(anc_snap) if (anc_snap and Path(anc_snap).is_dir()) else (Path(anc_wt) if (anc_wt and Path(anc_wt).is_dir()) else None)
        if src_cand is not None:
            _copy_curated_clean_desktop(src_cand, wt_dir, anchor_node["candidate_rel_path"] or rrow["artifact_rel_path"])
            copied_source = True
    if not copied_source:
        snap_p = str(rrow["artifact_snapshot_abs_path"] or "").strip()
        if snap_p and Path(snap_p).is_dir():
            _copy_curated_clean_desktop(Path(snap_p), wt_dir, rrow["artifact_rel_path"])

    rev_reqs = []
    try:
        rev_reqs = json.loads(rrow["revision_requests_json"] or "[]")
    except Exception:
        rev_reqs = []

    # 暗雷 2 修复：新架构中红队验真账本位于 stage2_ledger_json（兼容旧库回退 stage1_ledger_json），并同步附上 Stage 1 锁定的 claims_to_verify
    claims_md = ""
    try:
        s1_obj = json.loads(rrow["stage1_ledger_json"] or "{}")
        if isinstance(s1_obj, dict) and isinstance(s1_obj.get("claims_to_verify"), list):
            c_lines = []
            for idx, c in enumerate(s1_obj["claims_to_verify"], 1):
                if isinstance(c, dict) and str(c.get("statement_md") or "").strip():
                    c_lines.append(f"- **{c.get('claim_id') or f'C{idx}'}**: {c['statement_md']}")
            claims_md = "\n".join(c_lines)
    except Exception:
        claims_md = ""

    ledger_md = ""
    try:
        raw_s2 = (rrow["stage2_ledger_json"] if "stage2_ledger_json" in rrow.keys() else None) or rrow["stage1_ledger_json"] or "{}"
        l_obj = json.loads(raw_s2)
        if isinstance(l_obj, dict):
            items = l_obj.get("ledger_items") or []
            lines = []
            for it in items[:10]:
                if isinstance(it, dict):
                    mark = "✅" if it.get("is_verified") else "❌"
                    lines.append(f"  - {mark} {it.get('claim', '')}: {it.get('sandbox_check_cmd_or_note') or it.get('evidence_location_and_quote') or ''}")
            ledger_md = "\n".join(lines)
    except Exception:
        ledger_md = ""

    req_bullets = "\n".join(f"{i}. {req}" for i, req in enumerate(rev_reqs, 1)) or "（请对照下方红队验真账本消除核心硬伤）"
    dir_hint = str(rrow["manuscript_dir_rel_path"] or "").strip() or "papers/<slug>"
    resume_note = (
        f"- **续修接盘提示**：本工作树已继承前任中断杂务节点 `{anchor_node['node_id']}` 的在研代码与正文修改，请先核查现有进度再补齐剩余硬伤。\n"
        if is_resuming_interrupted and anchor_node is not None
        else ""
    )
    task_md = (
        f"# 异步盲审退修任务单 (`{target_review_id}`)\n\n"
        f"- **原稿标题**：{rrow['manuscript_title']}\n"
        f"- **原稿目录**：`{dir_hint}`\n"
        f"{resume_note}"
        f"- **重投契约**：请严格围绕原锁定待验主张补齐下方 1–3 条核心硬伤（严禁偷换为无关新命题），自测通过后直接总结修改清单并结束回合，由伴随通过 `manuscript_submissions` 传入 `revises_review_id='{target_review_id}'` 直通 Stage 2 重投。\n\n"
        + (f"## 原锁定核心待验主张 (claims_to_verify)\n{claims_md}\n\n" if claims_md else "")
        + f"## 红队硬伤修改要求 (1–3 条)\n{req_bullets}\n\n"
        f"## Stage 2 红队验真账本摘要\n{ledger_md or '（无附加账本明细）'}\n"
    )
    (wt_dir / "REVISION_TASK.md").write_text(task_md, encoding="utf-8")


def prepare_node_worktree(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    node_id: str,
    question_id: str,
    family_row: sqlite3.Row,
    anchor_node: sqlite3.Row | None,
    secondary_intra_ids: list[str],
    cross_donor_ids: list[str],
    blueprint_md: str = "",
    lead_kind: str = "EXTEND",
    clean_slate: bool = False,
    target_review_id: str | None = None,
) -> Path:
    """按 v0.4 5+1 类分支工作树规则装配独占节点工作树 `worktrees/<node_id>/`。"""
    ws = Path(os.path.realpath(workspace_root or os.getcwd()))
    wt_dir = ws / "worktrees" / node_id
    wt_dir.mkdir(parents=True, exist_ok=True)
    (wt_dir / "tools").mkdir(parents=True, exist_ok=True)
    (wt_dir / "papers").mkdir(parents=True, exist_ok=True)
    (wt_dir / "runs").mkdir(parents=True, exist_ok=True)

    kind_u = str(lead_kind or "EXTEND").strip().upper()
    is_symmetric_merge = kind_u in ("INTRA_MERGE", "SYNTHESIS_MERGE") or bool(cross_donor_ids) or bool(secondary_intra_ids)

    # 1. 异步退修短槽（REVISE_MANUSCRIPT）优先恢复送审快照（或接盘续修继承前任杂务修改）并生成 REVISION_TASK.md
    if kind_u == "REVISE_MANUSCRIPT" and target_review_id:
        _prepare_revision_task_bundle(conn, target_review_id=str(target_review_id), wt_dir=wt_dir, anchor_node=anchor_node)
    elif anchor_node is not None and not is_symmetric_merge:
        # 2. 单亲顺延深挖（EXTEND）/ 单亲回溯分叉（BACKTRACK_BRANCH）
        snap_p = str(anchor_node["retained_snapshot_abs_path"] or "").strip()
        parent_wt = str(anchor_node["worktree_abs_path"] or "").strip()
        src_base = (
            Path(os.path.realpath(snap_p))
            if (snap_p and Path(snap_p).is_dir())
            else (Path(os.path.realpath(parent_wt)) if (parent_wt and Path(parent_wt).is_dir()) else None)
        )
        if src_base is not None:
            # 无论是否 clean_slate，均将父快照全量历史文件通过同卷硬链接 + 0o444 只读收纳进 .parent_archive/
            parent_archive_dir = wt_dir / ".parent_archive"
            hardlink_or_copy_readonly_tree(src_base, parent_archive_dir, skip_names=_SKIP_MOUNT_NAMES)
            if not (kind_u == "BACKTRACK_BRANCH" and clean_slate):
                _copy_curated_clean_desktop(src_base, wt_dir, anchor_node["candidate_rel_path"])

    # 3. 为本树已过审 L3 的旧论文目录写只读防重投标记
    write_published_markers_to_worktree(conn, str(family_row["family_id"]), wt_dir)

    # 4. 统一多亲对称交融工作台（树内 INTRA_MERGE 与跨树 SYNTHESIS_MERGE 100% 同构）：
    #    主桌面 tools/ 与 papers/ 保持中立空白（绝不偏袒任一亲本），全部供体平等只读挂载至 .greatwall_donors/<nid>/
    merge_donor_ids: list[str] = []
    if is_symmetric_merge:
        raw_donors: list[str] = []
        if cross_donor_ids:
            raw_donors.extend(str(x).strip() for x in cross_donor_ids if str(x).strip())
        else:
            if anchor_node is not None:
                raw_donors.append(str(anchor_node["node_id"]))
            raw_donors.extend(str(x).strip() for x in secondary_intra_ids if str(x).strip())
        merge_donor_ids = list(dict.fromkeys(raw_donors))

    if merge_donor_ids:
        is_cross_merge = bool(cross_donor_ids) or kind_u == "SYNTHESIS_MERGE"
        donors_root = wt_dir / ".greatwall_donors"
        donors_root.mkdir(parents=True, exist_ok=True)
        merge_title = "跨树合体双亲交融导览" if is_cross_merge else "同树多枝对称交融导览"
        index_lines = [
            f"# {merge_title} (`MERGE_BRIEF.md`)\n",
            "- 主工作目录 `tools/` 与 `papers/` 已保持中立空白（防止先入为主偏袒任一供体）；全部供体快照平等挂载于 `.greatwall_donors/<node_id>/`：",
            "  1. 浏览供体完整演化树图：`pull_lineage(node_id=..., mode='tree', family_id='<donor_family_id>')`；",
            "  2. 按需检出任意历史节点模块：`pull_lineage(node_id=..., mode='checkout', target_node_id='<nid>', copy_to_local_tools=True)`；",
            "  3. 如需复用公开馆藏定理胶囊：`get_library_entry(entry_id='<L3-ID>', node_id=..., mount_to_worktree=True)`。\n",
        ]
        for did in merge_donor_ids:
            drow = conn.execute(
                """
                SELECT node_id, family_id, retained_snapshot_abs_path, worktree_abs_path,
                       about_md, topics_json, packages_json, readme_md
                FROM lineage_nodes WHERE node_id = ?
                """,
                (did,),
            ).fetchone()
            if drow is None:
                continue
            dfam = str(drow["family_id"] or "")
            src_d = str(drow["retained_snapshot_abs_path"] or "").strip()
            if not src_d or not Path(src_d).is_dir():
                src_d = str(drow["worktree_abs_path"] or "").strip()
            dst_d = donors_root / did
            dst_d.mkdir(parents=True, exist_ok=True)
            if src_d and Path(src_d).is_dir():
                hardlink_or_copy_readonly_tree(Path(src_d), dst_d, skip_names=_SKIP_MOUNT_NAMES)
            files_preview = _list_compact_file_tree(dst_d, max_files=20)
            topics_str = ", ".join(str(x) for x in json.loads(drow["topics_json"] or "[]"))
            pkgs_str = ", ".join(str(x) for x in json.loads(drow["packages_json"] or "[]"))
            donor_l3s = conn.execute(
                """
                SELECT entry_id, title
                FROM internal_research_ledger
                WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1 AND author_family_id = ?
                  AND COALESCE(entry_tier, 'CORE') = 'CORE' AND superseded_by_entry_id IS NULL
                ORDER BY created_at DESC LIMIT 4
                """,
                (dfam,),
            ).fetchall()
            donor_des = conn.execute(
                """
                SELECT category, scope_condition_md, failure_mechanism_md
                FROM lineage_dead_ends WHERE node_id = ? ORDER BY created_at DESC LIMIT 3
                """,
                (did,),
            ).fetchall()
            index_lines.append(f"## 供体节点 `{did}`（隶属学派树 `{dfam}`）")
            index_lines.append(f"- **About**：{drow['about_md'] or '（详见节点 README）'}")
            if topics_str:
                index_lines.append(f"- **Topics**：{topics_str}")
            if pkgs_str:
                index_lines.append(f"- **Packages**：`{pkgs_str}`")
            if files_preview:
                index_lines.append(f"- **只读快照路径**（`.greatwall_donors/{did}/`）：`{', '.join(files_preview)}`")
            if donor_l3s:
                l3_briefs = [f"`{r['entry_id']}` ({r['title'][:50]})" for r in donor_l3s]
                index_lines.append(f"- **所属家族在役 CORE L3**：{'; '.join(l3_briefs)}")
            if donor_des:
                de_briefs = [f"[{d['category']}] {str(d['scope_condition_md'])[:60]} -> {str(d['failure_mechanism_md'])[:80]}" for d in donor_des]
                index_lines.append(f"- **已知死胡同**：{' | '.join(de_briefs)}")
            readme_excerpt = str(drow["readme_md"] or "").strip()[:900]
            if readme_excerpt:
                index_lines.append(f"\n### 供体 `{did}` README 摘录\n{readme_excerpt}")
            index_lines.append("")
            _set_tree_readonly(dst_d)
        index_text = "\n".join(index_lines)
        (donors_root / "MERGE_BRIEF.md").write_text(index_text, encoding="utf-8")
        (donors_root / "DONOR_INDEX.md").write_text(index_text, encoding="utf-8")
        _set_tree_readonly(donors_root)

    # 6. 同步公开题面/生效裁决与活跃科研仪器
    p0 = conn.execute("SELECT shared_inputs_json FROM parse0_contract WHERE contract_id = 'active'").fetchone()
    shared_rels = json.loads(p0["shared_inputs_json"] or "[]") if p0 else []
    q_rev = get_subproblem_active_spec_revision(conn, question_id)
    sync_approved_public_inputs(str(ws), wt_dir, shared_rels, spec_revision=q_rev, question_id=question_id)
    sync_public_instruments_and_skills_to_worktree(conn, str(ws), wt_dir)

    if blueprint_md.strip():
        inputs_dir = wt_dir / "inputs"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        (inputs_dir / "human_seed_blueprint.md").write_text(blueprint_md.strip(), encoding="utf-8")

    return wt_dir
