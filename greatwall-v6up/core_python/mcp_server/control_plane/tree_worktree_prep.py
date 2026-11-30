"""控制面子域（v0.3.4）：节点独占工作树初始化、已发表 L3 防重投标记与 Pull 驱动跨树合体供体索引。"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from pathlib import Path

from .subproblem_locks import get_subproblem_active_spec_revision
from .workspace_sync import (
    sync_approved_public_inputs,
    sync_public_instruments_and_skills_to_worktree,
)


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
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name in skip_names or item.name in (".git", "__pycache__", ".venv", "venv", "node_modules"):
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
) -> Path:
    """创建物理独占节点工作树 `worktrees/<node_id>/`；跨树合体保持主目录洁净并生成双亲全遗产 L0 索引。"""
    ws = Path(os.path.realpath(workspace_root or os.getcwd()))
    wt_dir = ws / "worktrees" / node_id
    wt_dir.mkdir(parents=True, exist_ok=True)
    (wt_dir / "tools").mkdir(parents=True, exist_ok=True)
    (wt_dir / "papers").mkdir(parents=True, exist_ok=True)
    (wt_dir / "runs").mkdir(parents=True, exist_ok=True)

    # 1. 同树顺延/回溯时继承锚点父快照（跨树合体初代 anchor_node 为 None，保持可写根目录洁净，不被旧主脚本绑架）
    if anchor_node is not None and not cross_donor_ids:
        snap_p = str(anchor_node["retained_snapshot_abs_path"] or "").strip()
        parent_wt = str(anchor_node["worktree_abs_path"] or "").strip()
        src_base = Path(snap_p) if (snap_p and Path(snap_p).is_dir()) else (Path(parent_wt) if (parent_wt and Path(parent_wt).is_dir()) else None)
        if src_base is not None:
            _copy_dir_clean(
                src_base,
                wt_dir,
                skip_names=frozenset({"inputs", ".greatwall_donors", ".greatwall_intra_donors", ".greatwall_library"}),
            )

    # 2. 为本树已过审 L3 的旧论文目录写只读防重投标记
    write_published_markers_to_worktree(conn, str(family_row["family_id"]), wt_dir)

    # 3. 0% 树内融合：只读挂载同树兄弟快照至 .greatwall_intra_donors/<sibling_node_id>/
    if secondary_intra_ids:
        intra_root = wt_dir / ".greatwall_intra_donors"
        intra_root.mkdir(parents=True, exist_ok=True)
        for sid in secondary_intra_ids:
            srow = conn.execute(
                "SELECT node_id, retained_snapshot_abs_path, worktree_abs_path, mechanism_summary, column_a_facts_md FROM lineage_nodes WHERE node_id = ?",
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
                _copy_dir_clean(
                    Path(src_s),
                    dst_s,
                    skip_names=frozenset({"inputs", ".greatwall_donors", ".greatwall_intra_donors", ".greatwall_library"}),
                )
            (dst_s / "SIBLING_SUMMARY.md").write_text(
                f"# 同树兄弟供体 {sid}\n\n## 核心机制\n{srow['mechanism_summary'] or ''}\n\n## A栏事实\n{srow['column_a_facts_md'] or ''}\n",
                encoding="utf-8",
            )
            _set_tree_readonly(dst_s)

    # 4. Pull 驱动跨树合体（SYNTHESIS gen==1）：零删减保留双亲全量快照于 .greatwall_donors/ 并生成 L0 导览索引
    if cross_donor_ids:
        donors_root = wt_dir / ".greatwall_donors"
        donors_root.mkdir(parents=True, exist_ok=True)
        index_lines = [
            "# Pull 驱动跨树合体双亲供体 L0 导览索引 (`DONOR_INDEX.md`)\n",
            "- 主工作目录已保持洁净；双亲完整代码快照、未入胶囊底座与历史谱系 **100% 原样保留**，请按需精准 Pull / 读取嫁接：",
            "  1. 查阅双亲祖先推导链与禁区：`read_lineage_graph(node_id=..., family_id='<donor_family_id>')`；",
            "  2. 挂载双亲已验 L3 胶囊：`get_library_entry(entry_id='<L3-ID>', node_id=..., mount_to_worktree=True)`；",
            "  3. 读取双亲未入胶囊模块：直接按下方索引读取 `.greatwall_donors/<donor_node_id>/...`。\n",
        ]
        for did in cross_donor_ids:
            drow = conn.execute(
                "SELECT node_id, family_id, retained_snapshot_abs_path, worktree_abs_path, mechanism_summary FROM lineage_nodes WHERE node_id = ?",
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
                _copy_dir_clean(
                    Path(src_d),
                    dst_d,
                    skip_names=frozenset({"inputs", ".greatwall_donors", ".greatwall_intra_donors", ".greatwall_library"}),
                )
            files_preview = _list_compact_file_tree(dst_d, max_files=20)
            donor_l3s = conn.execute(
                """
                SELECT entry_id, title, COALESCE(capsule_api_md, '') AS capsule_api_md
                FROM internal_research_ledger
                WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1 AND author_family_id = ?
                  AND COALESCE(entry_tier, 'CORE') = 'CORE'
                ORDER BY created_at DESC LIMIT 4
                """,
                (dfam,),
            ).fetchall()
            index_lines.append(f"## 供体节点 `{did}`（隶属学派树 `{dfam}`）")
            index_lines.append(f"- **核心机制摘要**：{drow['mechanism_summary'] or '（详见节点详情）'}")
            if files_preview:
                index_lines.append(f"- **保留快照文件骨架**（`.greatwall_donors/{did}/`）：`{', '.join(files_preview)}`")
            if donor_l3s:
                l3_briefs = [f"`{r['entry_id']}` ({r['title'][:50]})" for r in donor_l3s]
                index_lines.append(f"- **可挂载主干胶囊**：{'; '.join(l3_briefs)}")
            index_lines.append("")
            _set_tree_readonly(dst_d)
        index_text = "\n".join(index_lines)
        (donors_root / "DONOR_INDEX.md").write_text(index_text, encoding="utf-8")
        (donors_root / "DONOR_MANIFEST.md").write_text(index_text, encoding="utf-8")

    # 5. 同步公开题面/生效裁决与活跃科研仪器（含仪器使用手册）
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
