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

    for child in sorted(src_base.iterdir()):
        if not child.is_file() or child.name.startswith("."):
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
) -> None:
    """`REVISE_MANUSCRIPT` 专属装配：从送审冻结快照恢复 `papers/<slug>/` 与 `tools/`，并生成 `REVISION_TASK.md`。"""
    rrow = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (target_review_id,)).fetchone()
    if rrow is None:
        return
    snap_p = str(rrow["artifact_snapshot_abs_path"] or "").strip()
    if snap_p and Path(snap_p).is_dir():
        _copy_curated_clean_desktop(Path(snap_p), wt_dir, rrow["artifact_rel_path"])

    rev_reqs = []
    try:
        rev_reqs = json.loads(rrow["revision_requests_json"] or "[]")
    except Exception:
        rev_reqs = []
    ledger_md = ""
    try:
        l_obj = json.loads(rrow["stage1_ledger_json"] or "{}")
        if isinstance(l_obj, dict):
            reason = str(l_obj.get("revision_or_refutation_reason") or "").strip()
            items = l_obj.get("ledger_items") or []
            lines = []
            if reason:
                lines.append(f"- **Stage 1 退修核心原因**：{reason}")
            for it in items[:10]:
                if isinstance(it, dict):
                    mark = "✅" if it.get("is_verified") else "❌"
                    lines.append(f"  - {mark} {it.get('claim', '')}: {it.get('sandbox_check_cmd_or_note') or ''}")
            ledger_md = "\n".join(lines)
    except Exception:
        ledger_md = ""

    req_bullets = "\n".join(f"{i}. {req}" for i, req in enumerate(rev_reqs, 1)) or "（请对照下方 Stage 1 账本消除推导跳步或补齐关键对照实验）"
    dir_hint = str(rrow["manuscript_dir_rel_path"] or "").strip() or "papers/<slug>"
    task_md = (
        f"# 异步盲审退修任务单 (`{target_review_id}`)\n\n"
        f"- **原稿标题**：{rrow['manuscript_title']}\n"
        f"- **原稿目录**：`{dir_hint}`\n"
        f"- **重投契约**：请在修复全部硬伤并通过沙箱自测后，于交班时通过 `manuscript_submissions` 传入 `revises_review_id='{target_review_id}'` 重投。\n\n"
        f"## 审稿人具体修改要求\n{req_bullets}\n\n"
        f"## Stage 1 验真账本摘要\n{ledger_md or '（无附加账本明细）'}\n"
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

    # 1. 异步退修短槽（REVISE_MANUSCRIPT）优先恢复送审快照并生成 REVISION_TASK.md
    if kind_u == "REVISE_MANUSCRIPT" and target_review_id:
        _prepare_revision_task_bundle(conn, target_review_id=str(target_review_id), wt_dir=wt_dir)
    elif anchor_node is not None and not cross_donor_ids:
        # 2. 顺延深挖（EXTEND）/ 回溯分叉（BACKTRACK_BRANCH）/ 同树内融主锚点（INTRA_MERGE）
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

    # 4. 同树内融（INTRA_MERGE）：副供体只读挂载至 .greatwall_intra_donors/<sibling_node_id>/ 并渲染微仓库 SIBLING_SUMMARY.md
    if secondary_intra_ids:
        intra_root = wt_dir / ".greatwall_intra_donors"
        intra_root.mkdir(parents=True, exist_ok=True)
        for sid in secondary_intra_ids:
            srow = conn.execute(
                """
                SELECT node_id, retained_snapshot_abs_path, worktree_abs_path,
                       about_md, topics_json, packages_json, readme_md
                FROM lineage_nodes WHERE node_id = ?
                """,
                (sid,),
            ).fetchone()
            if srow is None:
                continue
            src_s = str(srow["retained_snapshot_abs_path"] or "").strip()
            if not src_s or not Path(src_s).is_dir():
                src_s = str(srow["worktree_abs_path"] or "").strip()
            dst_s = intra_root / sid
            dst_s.mkdir(parents=True, exist_ok=True)
            if src_s and Path(src_s).is_dir():
                hardlink_or_copy_readonly_tree(Path(src_s), dst_s, skip_names=_SKIP_MOUNT_NAMES)
            topics_str = ", ".join(str(x) for x in json.loads(srow["topics_json"] or "[]"))
            pkgs_str = ", ".join(str(x) for x in json.loads(srow["packages_json"] or "[]"))
            summary_fp = dst_s / "SIBLING_SUMMARY.md"
            if summary_fp.exists():
                try:
                    os.chmod(summary_fp, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
            summary_fp.write_text(
                f"# 同树融合副供体微仓库 `{sid}`\n\n"
                f"- **About**：{srow['about_md'] or ''}\n"
                f"- **Topics**：{topics_str or '（无）'}\n"
                f"- **Packages**：{pkgs_str or '（无）'}\n\n"
                f"## README\n{srow['readme_md'] or ''}\n",
                encoding="utf-8",
            )
            _set_tree_readonly(dst_s)

    # 5. 跨树合体初代（SYNTHESIS Gen 1）：根 tools/ 保持中立空白，双亲只读挂载至 .greatwall_donors/<nid>/
    if cross_donor_ids:
        donors_root = wt_dir / ".greatwall_donors"
        donors_root.mkdir(parents=True, exist_ok=True)
        index_lines = [
            "# 跨树合体双亲供体微仓库导览 (`DONOR_INDEX.md`)\n",
            "- 主工作目录已保持中立空白（防止先入为主偏袒单方路线）；双亲快照与全树历史微仓库完整开放：",
            "  1. 浏览双亲完整演化树图：`pull_lineage(node_id=..., mode='tree', family_id='<donor_family_id>')`；",
            "  2. 检出双亲任意历史节点干净资产：`pull_lineage(node_id=..., mode='checkout', family_id='<donor_family_id>', target_node_id='<nid>')`；",
            "  3. 挂载双亲在役 CORE L3 胶囊：`get_library_entry(entry_id='<L3-ID>', node_id=..., mount_to_worktree=True)`。\n",
        ]
        for did in cross_donor_ids:
            drow = conn.execute(
                """
                SELECT node_id, family_id, retained_snapshot_abs_path, worktree_abs_path,
                       about_md, topics_json, readme_md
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
            donor_l3s = conn.execute(
                """
                SELECT entry_id, title
                FROM internal_research_ledger
                WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1 AND author_family_id = ?
                  AND COALESCE(entry_tier, 'CORE') = 'CORE'
                ORDER BY created_at DESC LIMIT 4
                """,
                (dfam,),
            ).fetchall()
            index_lines.append(f"## 供体节点 `{did}`（隶属学派树 `{dfam}`）")
            index_lines.append(f"- **About**：{drow['about_md'] or '（详见节点 README）'}")
            if files_preview:
                index_lines.append(f"- **快照文件清单**（`.greatwall_donors/{did}/`）：`{', '.join(files_preview)}`")
            if donor_l3s:
                l3_briefs = [f"`{r['entry_id']}` ({r['title'][:50]})" for r in donor_l3s]
                index_lines.append(f"- **在役 CORE L3 胶囊**：{'; '.join(l3_briefs)}")
            index_lines.append("")
            _set_tree_readonly(dst_d)
        index_text = "\n".join(index_lines)
        (donors_root / "DONOR_INDEX.md").write_text(index_text, encoding="utf-8")
        (donors_root / "DONOR_MANIFEST.md").write_text(index_text, encoding="utf-8")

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
