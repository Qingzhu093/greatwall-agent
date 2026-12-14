"""控制面子域 2（v0.3.3）：双区空白盲审沙箱的现建装填、四项权限补齐、单区只读锁定与审毕清理。

双区结构：
- `submission/`（递归 0o444 只读）：paper.md、appendix/、supporting/、obs_snapshots/、observations.json、
  cited_premises_blind.json（脱敏引用前提）、instruments_readonly/（公开仪器只读副本）、
  composite_capsules/（组合终核子篇胶囊）、public_inputs/（绑定口径公开题面与裁决）；
- `reviewer_scratch/`（0o755 可写）：供盲审官编写独立复验脚本与极端反例并断网运行。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from ..db_schema import (
    ERR_NOT_FOUND,
    FailClosedError,
    resolve_storage_paths,
)
from .blind_sanitize import (
    BLIND_DOC_SANITIZE_EXTS as _TEXT_SANITIZE_EXTS,
    BLIND_STRUCTURED_SANITIZE_EXTS as _STRUCTURED_SANITIZE_EXTS,
    collect_db_sensitive_ids,
    sanitize_blind_str,
    sanitize_blind_structured_text,
    sanitize_blind_text,
)
from .workspace_sync import sync_approved_public_inputs

_AUTO_OMIT_LARGE_DATA_EXTS = frozenset({".json", ".jsonl", ".csv", ".tsv", ".log", ".out", ".err", ".ndjson", ".npz", ".npy", ".parquet", ".h5", ".hdf5", ".pkl", ".pt", ".pth", ".bin"})
_SANDBOX_LARGE_DATA_LIMIT_BYTES = 2 * 1024 * 1024
_FALLBACK_RUNS_MAX_FILES = 200


def _hardlink_or_copy_tree_exact(src: Path, dst: Path) -> None:
    """同沙箱内同卷极速硬链接兼容视图（零重复正则/零重复字节拷贝，跨卷自动回退 copy2）。"""
    if not src.is_dir():
        return
    dst.mkdir(parents=True, exist_ok=True)
    for root, _dirs, files in os.walk(src):
        rel_root = Path(root).relative_to(src)
        out_root = dst / rel_root
        out_root.mkdir(parents=True, exist_ok=True)
        for fname in files:
            s_fp = Path(root) / fname
            d_fp = out_root / fname
            if d_fp.exists():
                try:
                    os.chmod(d_fp, 0o666)
                    d_fp.unlink()
                except OSError:
                    pass
            try:
                os.link(s_fp, d_fp)
            except OSError:
                shutil.copy2(s_fp, d_fp)


def _copy_sanitized_tree(
    src: Path,
    dst: Path,
    *,
    sandbox_root: Path,
    staged_files: list[str],
    omitted_large_data: list[dict[str, Any]] | None = None,
    rel_prefix: str = "",
    max_files: int | None = None,
    skip_dirs: frozenset[str] = frozenset(),
    skip_root_files: frozenset[str] = frozenset(),
    sensitive_ids: tuple[str, ...] = (),
) -> None:
    if not src.is_dir():
        return
    copied = 0
    for tf in sorted(src.rglob("*")):
        if not tf.is_file() or "__pycache__" in tf.parts or ".git" in tf.parts or tf.suffix.lower() == ".pyc":
            continue
        if tf.name.startswith("PUBLISHED_AS_"):
            continue
        rel_sub = tf.relative_to(src)
        if skip_root_files and len(rel_sub.parts) == 1 and tf.name in skip_root_files:
            continue
        if skip_dirs and any(part in skip_dirs for part in rel_sub.parts[:-1]):
            continue
        if max_files is not None and copied >= max_files:
            if omitted_large_data is not None:
                rel_key = f"{rel_prefix.rstrip('/')}/{rel_sub.as_posix()}" if rel_prefix else rel_sub.as_posix()
                omitted_large_data.append(
                    {
                        "rel_path": rel_key,
                        "size_bytes": 0,
                        "reason": f"exceeds_fallback_runs_file_cap_{max_files}",
                        "source_location": "保留在源节点归档快照（retained_snapshot_abs_path）同相对路径下",
                    }
                )
            break
        # v0.4.2-alpha.2：沙箱与胶囊 100% 口径一致——超过 2MB 的纯数据/日志文件不硬链接也不打入沙箱（防破盲与膨胀），仅记录位置指引
        try:
            fsize = tf.stat().st_size
        except OSError:
            fsize = 0
        if tf.suffix.lower() in _AUTO_OMIT_LARGE_DATA_EXTS and fsize > _SANDBOX_LARGE_DATA_LIMIT_BYTES:
            if omitted_large_data is not None:
                rel_key = f"{rel_prefix.rstrip('/')}/{rel_sub.as_posix()}" if rel_prefix else rel_sub.as_posix()
                omitted_large_data.append(
                    {
                        "rel_path": rel_key,
                        "size_bytes": fsize,
                        "reason": "exceeds_appendix_file_limit_2MB",
                        "source_location": "保留在源节点归档快照（retained_snapshot_abs_path）同相对路径下",
                    }
                )
            continue
        out_fp = dst / rel_sub
        out_fp.parent.mkdir(parents=True, exist_ok=True)
        # 叙述文档（.md/.txt）与结构化数据（.json/.yaml/.csv）做精准系统 ID 脱敏；可执行代码与 .sha256 100% 二进制原样拷贝！
        ext_l = tf.suffix.lower()
        if ext_l in _TEXT_SANITIZE_EXTS and not tf.name.lower().endswith(".sha256"):
            out_fp.write_text(
                sanitize_blind_str(tf.read_text(encoding="utf-8", errors="replace"), extra_ids=sensitive_ids),
                encoding="utf-8",
            )
        elif ext_l in _STRUCTURED_SANITIZE_EXTS and not tf.name.lower().endswith(".sha256"):
            cleaned_s, _ = sanitize_blind_structured_text(
                tf.read_text(encoding="utf-8", errors="replace"), ext_l, extra_ids=sensitive_ids
            )
            out_fp.write_text(cleaned_s, encoding="utf-8")
        else:
            shutil.copy2(tf, out_fp)
        staged_files.append(out_fp.relative_to(sandbox_root).as_posix())
        copied += 1


def _stage_cited_premises_blind(
    conn: sqlite3.Connection,
    rev: sqlite3.Row,
    submission_dir: Path,
    sandbox_dir: Path,
    staged_files: list[str],
) -> None:
    """【补齐 1】装填脱敏引用前提 `cited_premises_blind.json`（含 declared_citations 与挂载胶囊边）。"""
    declared = []
    try:
        declared = json.loads(rev["declared_citations_json"] or "[]")
    except Exception:
        declared = []
    mounted = [
        str(r["target_id"])
        for r in conn.execute(
            "SELECT DISTINCT target_id FROM epistemic_edges WHERE source_id = ? AND edge_type = 'MOUNTED_CAPSULE'",
            (str(rev["source_node_id"] or ""),),
        ).fetchall()
    ]
    all_ids = list(dict.fromkeys([str(x).strip() for x in [*declared, *mounted] if str(x).strip()]))

    sensitive_ids = collect_db_sensitive_ids(conn)
    premises: list[dict[str, Any]] = []
    for ref_id in all_ids:
        led = conn.execute(
            """
            SELECT entry_id, ledger_type, l3_entry_kind, goal_coverage, title, abstract_md,
                   exact_verified_scope_md, exact_refuted_scope_md, is_active
            FROM internal_research_ledger WHERE entry_id = ?
            """,
            (ref_id,),
        ).fetchone()
        if led is not None:
            premises.append(
                {
                    "ref_id": str(led["entry_id"]),
                    "source": str(led["ledger_type"]),
                    "kind": led["l3_entry_kind"],
                    "is_active": bool(led["is_active"]),
                    "title": sanitize_blind_str(str(led["title"] or ""), extra_ids=sensitive_ids),
                    "abstract_md": sanitize_blind_str(str(led["abstract_md"] or ""), extra_ids=sensitive_ids),
                    "exact_verified_scope_md": sanitize_blind_str(str(led["exact_verified_scope_md"] or ""), extra_ids=sensitive_ids),
                    "exact_refuted_scope_md": sanitize_blind_str(str(led["exact_refuted_scope_md"] or ""), extra_ids=sensitive_ids),
                }
            )
            continue
        ext = conn.execute(
            """
            SELECT ref_id, title, abstract_md, exact_preconditions_md, read_depth, support_scope
            FROM external_literature_cards WHERE ref_id = ?
            """,
            (ref_id,),
        ).fetchone()
        if ext is not None:
            premises.append(
                {
                    "ref_id": str(ext["ref_id"]),
                    "source": "EXTERNAL_R",
                    "read_depth": str(ext["read_depth"]),
                    "support_scope": str(ext["support_scope"]),
                    "title": str(ext["title"] or ""),
                    "abstract_md": str(ext["abstract_md"] or ""),
                    "exact_preconditions_md": str(ext["exact_preconditions_md"] or ""),
                }
            )
        else:
            premises.append({"ref_id": ref_id, "source": "MISSING_OR_UNKNOWN", "warning": "引用编号未在馆藏中找到"})

    fp = submission_dir / "cited_premises_blind.json"
    fp.write_text(json.dumps(premises, ensure_ascii=False, indent=2), encoding="utf-8")
    staged_files.append(fp.relative_to(sandbox_dir).as_posix())


def _rewrite_host_ws_paths(text: str, workspace_root: str, submission_dir: Path) -> str:
    """将只读仪器副本中误硬编码的宿主机 workspace_root 绝对路径安全映射至盲审沙箱 submission/，防泄密且保可执行。"""
    if not text or not workspace_root:
        return text
    sub_posix = submission_dir.as_posix().rstrip("/")
    variants: list[str] = []
    for raw_ws in {str(workspace_root), str(Path(os.path.realpath(workspace_root)))}:
        s = raw_ws.rstrip("\\/")
        if len(s) < 4:
            continue
        variants.extend([s.replace("\\", "\\\\"), s, s.replace("\\", "/")])
    out = text
    for v in sorted(set(variants), key=len, reverse=True):
        out = re.sub(re.escape(v), lambda _m: sub_posix, out, flags=re.IGNORECASE)
    return out


def _stage_readonly_instruments(
    conn: sqlite3.Connection,
    workspace_root: str,
    question_id: str,
    submission_dir: Path,
    sandbox_dir: Path,
    staged_files: list[str],
) -> None:
    """【补齐 2】装填本题活跃公开仪器只读副本（物理绝对隔离 _hidden_calibrations）。"""
    ws = Path(os.path.realpath(workspace_root or ""))
    core_root = Path(__file__).resolve().parent.parent
    inst_dir = submission_dir / "instruments_readonly"
    inst_dir.mkdir(parents=True, exist_ok=True)
    rows = conn.execute(
        """
        SELECT instrument_id, version, question_id, instrument_role, instrument_rel_path,
               frozen_snapshot_path, artifact_schema, health_status, default_spec_json
        FROM instruments
        WHERE is_active = 1 AND (question_id = ? OR question_id = 'ALL')
        ORDER BY instrument_id, version DESC
        """,
        (question_id,),
    ).fetchall()
    catalog: list[dict[str, Any]] = []
    for r in rows:
        iid = str(r["instrument_id"])
        rel_p = str(r["instrument_rel_path"] or "").strip()
        frozen_p = str(r["frozen_snapshot_path"] or "").strip()
        src_fp: Path | None = None
        if frozen_p and Path(frozen_p).is_file() and "_hidden" not in frozen_p.lower():
            src_fp = Path(frozen_p)
        elif ws.is_dir() and rel_p and (ws / rel_p).is_file() and "_hidden" not in (ws / rel_p).as_posix().lower():
            src_fp = ws / rel_p
        elif rel_p and (core_root / rel_p).is_file() and "_hidden" not in (core_root / rel_p).as_posix().lower():
            src_fp = core_root / rel_p

        local_rel = None
        if src_fp is not None:
            ver_prefix = f"{iid}_v{r['version']}_"
            dst_name = src_fp.name if src_fp.name.startswith(ver_prefix) else f"{ver_prefix}{src_fp.name}"
            dst = inst_dir / dst_name
            shutil.copy2(src_fp, dst)
            if dst.suffix.lower() in (".py", ".json", ".md", ".txt", ".toml", ".yml", ".yaml"):
                try:
                    raw_inst = dst.read_text(encoding="utf-8", errors="replace")
                    rewritten = _rewrite_host_ws_paths(raw_inst, workspace_root, submission_dir)
                    if rewritten != raw_inst:
                        dst.write_text(rewritten, encoding="utf-8")
                except OSError:
                    pass
            local_rel = dst.relative_to(sandbox_dir).as_posix()
            staged_files.append(local_rel)

        catalog.append(
            {
                "instrument_id": iid,
                "version": int(r["version"]),
                "instrument_role": str(r["instrument_role"]),
                "artifact_schema": str(r["artifact_schema"] or "python_run"),
                "health_status": str(r["health_status"]),
                "default_spec": json.loads(r["default_spec_json"] or "{}"),
                "sandbox_rel_path": local_rel,
            }
        )
    cat_fp = inst_dir / "INSTRUMENT_CATALOG.json"
    cat_text = _rewrite_host_ws_paths(json.dumps(catalog, ensure_ascii=False, indent=2), workspace_root, submission_dir)
    cat_fp.write_text(cat_text, encoding="utf-8")
    staged_files.append(cat_fp.relative_to(sandbox_dir).as_posix())


def _stage_parent_baseline_and_diff(
    conn: sqlite3.Connection,
    rev: sqlite3.Row,
    submission_dir: Path,
    sandbox_dir: Path,
    staged_files: list[str],
) -> None:
    """对替代旧版（SUPERSEDES）或退修重投（revises_review_id）手稿，只读挂载母本并生成精确 Diff 摘要。"""
    import difflib

    sup_ids: list[str] = []
    if "declared_supersedes_json" in rev.keys() and rev["declared_supersedes_json"]:
        try:
            sup_ids = [str(x).strip() for x in json.loads(rev["declared_supersedes_json"] or "[]") if str(x).strip()]
        except Exception:
            sup_ids = []
    revises_rid = str(rev["revises_review_id"] or "").strip() if "revises_review_id" in rev.keys() else ""

    sensitive_ids = collect_db_sensitive_ids(conn)
    anchor_eid = sup_ids[0] if sup_ids else ""
    baseline_title = ""
    baseline_text = ""
    baseline_dir: Path | None = None
    baseline_paper_rel = ""

    if anchor_eid:
        prow = conn.execute(
            "SELECT entry_id, title, body_proof_or_code_md, capsule_dir_abs_path FROM internal_research_ledger WHERE entry_id = ?",
            (anchor_eid,),
        ).fetchone()
        if prow is not None:
            baseline_title = f"母本馆藏 {prow['entry_id']}: {sanitize_blind_str(str(prow['title'] or ''), extra_ids=sensitive_ids)}"
            baseline_text = sanitize_blind_str(str(prow["body_proof_or_code_md"] or ""), extra_ids=sensitive_ids)
            cpath = str(prow["capsule_dir_abs_path"] or "").strip()
            if cpath and Path(cpath).is_dir():
                baseline_dir = Path(cpath)
    elif revises_rid:
        rrow = conn.execute(
            "SELECT review_id, manuscript_title, column_a_snapshot_md, artifact_snapshot_abs_path, manuscript_dir_rel_path FROM review_queue WHERE review_id = ?",
            (revises_rid,),
        ).fetchone()
        if rrow is not None:
            baseline_title = f"前序退修审稿单 {rrow['review_id']}: {sanitize_blind_str(str(rrow['manuscript_title'] or ''), extra_ids=sensitive_ids)}"
            baseline_text = sanitize_blind_str(str(rrow["column_a_snapshot_md"] or ""), extra_ids=sensitive_ids)
            baseline_paper_rel = str(rrow["manuscript_dir_rel_path"] or "").strip()
            spath = str(rrow["artifact_snapshot_abs_path"] or "").strip()
            if spath and Path(spath).is_dir():
                baseline_dir = Path(spath)
    else:
        # v0.4.3-alpha.6 同树迭代 Diff 快车道：匹配 COALESCE(NULLIF(origin_research_node_id,''), source_node_id)，彻底打通退修转正稿基线！
        cur_nid = str(rev["source_node_id"] or "").strip()
        src_row = (
            conn.execute("SELECT parent_node_id, family_id, origin_research_node_id FROM lineage_nodes WHERE node_id = ?", (cur_nid,)).fetchone()
            if cur_nid
            else None
        )
        src_fam = str(src_row["family_id"] or "") if src_row is not None else ""
        anc_id = str(src_row["parent_node_id"] or "").strip() if src_row is not None else ""
        for _ in range(5):
            if not anc_id:
                break
            prev_rev = conn.execute(
                """
                SELECT review_id, manuscript_title, column_a_snapshot_md, artifact_snapshot_abs_path, manuscript_dir_rel_path
                FROM review_queue
                WHERE COALESCE(NULLIF(origin_research_node_id, ''), source_node_id) = ? AND review_id != ?
                  AND review_status IN ('CLOSED_ACCEPTED', 'CLOSED_TREE_VERIFIED')
                ORDER BY created_at DESC LIMIT 1
                """,
                (anc_id, str(rev["review_id"])),
            ).fetchone()
            if prev_rev is not None:
                baseline_title = f"同树前序已审基线（已脱敏）: {sanitize_blind_str(str(prev_rev['manuscript_title'] or ''), extra_ids=sensitive_ids)}"
                baseline_text = sanitize_blind_str(str(prev_rev["column_a_snapshot_md"] or ""), extra_ids=sensitive_ids)
                baseline_paper_rel = str(prev_rev["manuscript_dir_rel_path"] or "").strip()
                spath = str(prev_rev["artifact_snapshot_abs_path"] or "").strip()
                if spath and Path(spath).is_dir():
                    baseline_dir = Path(spath)
                break
            arow = conn.execute("SELECT parent_node_id, family_id FROM lineage_nodes WHERE node_id = ?", (anc_id,)).fetchone()
            if arow is None or (src_fam and str(arow["family_id"] or "") != src_fam):
                break
            anc_id = str(arow["parent_node_id"] or "").strip()

    if not baseline_title and not baseline_text:
        return

    parent_dst = submission_dir / "parent_baseline_readonly"
    parent_dst.mkdir(parents=True, exist_ok=True)
    if baseline_dir is not None:
        # 堵死泄密暗道：优先仅挂母稿论文目录，并物理排除节点微仓库内部 README.md（含 node_xxx / fam_xxx）！
        mount_src = (baseline_dir / baseline_paper_rel) if (baseline_paper_rel and (baseline_dir / baseline_paper_rel).is_dir()) else baseline_dir
        _copy_sanitized_tree(
            mount_src,
            parent_dst,
            sandbox_root=sandbox_dir,
            staged_files=staged_files,
            skip_dirs=frozenset({"runs", "inputs", ".parent_archive", ".greatwall_donors", ".greatwall_intra_donors", ".greatwall_library", ".greatwall_trace"}),
            skip_root_files=frozenset({"README.md", "OMITTED_LARGE_DATA.md"}),
            sensitive_ids=sensitive_ids,
        )
    else:
        bfp = parent_dst / "baseline_paper.md"
        bfp.write_text(baseline_text, encoding="utf-8")
        staged_files.append(bfp.relative_to(sandbox_dir).as_posix())

    cur_text = sanitize_blind_str(str(rev["column_a_snapshot_md"] or ""), extra_ids=sensitive_ids)
    diff_lines = list(
        difflib.unified_diff(
            baseline_text.splitlines(),
            cur_text.splitlines(),
            fromfile="parent_baseline/paper.md",
            tofile="submission/paper.md",
            lineterm="",
            n=2,
        )
    )
    diff_preview = "\n".join(diff_lines[:220])
    if len(diff_lines) > 220:
        diff_preview += f"\n... (共 {len(diff_lines)} 行差异，已截断前 220 行)"
    code_diff = str(rev["sanitized_code_diff_md"] or "").strip() if "sanitized_code_diff_md" in rev.keys() else ""
    code_diff_snip = code_diff[:3000]
    if code_diff_snip.count("```") % 2 == 1:
        code_diff_snip += "\n```"
    inc_md = (
        f"# 增量审稿对照摘要 (INCREMENTAL_DIFF)\n\n"
        f"- **对照基线**: {baseline_title}\n"
        f"- **声明取代旧条目 (`supersedes`)**: `{sup_ids}`\n"
        f"- **审稿指引**: 对照基线已在馆审定或处于前序退修记录，本次请重点核验下方增量修改段与新增实验声称，无需重复重审未改部分。\n\n"
        f"## 论文正文 Unified Diff\n\n```diff\n{diff_preview or '(正文无行级差异)'}\n```\n"
        + (f"\n## 代码快照增量 Diff\n\n{code_diff_snip}\n" if code_diff_snip else "")
    )
    diff_fp = submission_dir / "INCREMENTAL_DIFF.md"
    diff_fp.write_text(inc_md, encoding="utf-8")
    staged_files.append(diff_fp.relative_to(sandbox_dir).as_posix())


def stage_blind_review_sandbox(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    review_id: str,
    reuse_if_ready: bool = False,
) -> dict[str, Any]:
    """为 `library_verifier` 现建双区空白盲审沙箱 `blind_sandbox_<review_id>/{submission/, reviewer_scratch/}`。"""
    paths = resolve_storage_paths(workspace_root)
    safe_rev = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(review_id))
    sandbox_dir = paths["blind_sandboxes_dir"] / f"blind_sandbox_{safe_rev}"
    submission_dir = sandbox_dir / "submission"
    scratch_dir = sandbox_dir / "reviewer_scratch"
    ready_marker = sandbox_dir / ".sandbox_ready.json"
    rev = None
    stamp = ""
    if not review_id.startswith("STAGE3_FINAL_AUDIT:"):
        rev = conn.execute("SELECT * FROM review_queue WHERE review_id = ?", (review_id,)).fetchone()
        if rev is None:
            raise FailClosedError(ERR_NOT_FOUND, f"盲审单 {review_id!r} 不存在")
        # Do not discard scratch work on a retry of the same frozen submission.
        fields = ("column_a_snapshot_md", "stage1_ledger_json", "spec_revision", "artifact_snapshot_abs_path",
                  "bound_obs_ids_json", "chief_audit_focus_md", "manuscript_title", "source_node_id",
                  "artifact_rel_path", "manuscript_dir_rel_path", "declared_citations_json", "declared_supersedes_json",
                  "composite_entry_ids_json", "revises_review_id", "sanitized_code_diff_md", "source_type", "question_id")
        payload = [rev[k] for k in fields if k in rev.keys()]
        stamp = hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()
    if reuse_if_ready and stamp and ready_marker.is_file() and submission_dir.is_dir() and scratch_dir.is_dir():
        try:
            meta = json.loads(ready_marker.read_text(encoding="utf-8"))
            ready = (submission_dir / "paper.md").is_file()
            if "submission/CLAIMS_TO_VERIFY.md" in meta.get("staged_files", []):
                ready = ready and (submission_dir / "CLAIMS_TO_VERIFY.md").is_file()
            if ready and meta.get("review_id") == review_id and meta.get("stamp") == stamp:
                return {
                    "sandbox_abs_path": str(sandbox_dir),
                    "submission_abs_path": str(submission_dir),
                    "reviewer_scratch_abs_path": str(scratch_dir),
                    "staged_files": list(meta.get("staged_files") or []),
                    "reused": True,
                }
        except Exception:
            pass
    if sandbox_dir.exists():
        _rmtree_force(sandbox_dir)
    sandbox_dir.mkdir(parents=True, exist_ok=True)
    submission_dir.mkdir(parents=True, exist_ok=True)
    scratch_dir.mkdir(parents=True, exist_ok=True)
    (scratch_dir / "README.txt").write_text(
        "本目录为盲审官受限可写区 reviewer_scratch/：可在此编写独立验证脚本与反例测试并断网运行；submission/ 严格只读禁止修改。\n",
        encoding="utf-8",
    )

    staged_files: list[str] = []

    if str(review_id).startswith("STAGE3_FINAL_AUDIT:"):
        closure = conn.execute("SELECT frozen_delivery_dir_abs_path FROM project_closure_state WHERE id = 1").fetchone()
        frozen_raw = str(closure["frozen_delivery_dir_abs_path"] or "").strip() if closure else ""
        src_delivery = Path(frozen_raw) if (frozen_raw and Path(frozen_raw).is_dir()) else None
        if src_delivery is None:
            raise FailClosedError(
                ERR_NOT_FOUND,
                f"Stage 3 不可变冻结目录不存在 ({frozen_raw!r})，拒绝回退读取可变工作区目录！",
            )
        dst = submission_dir / "final_delivery"
        shutil.copytree(src_delivery, dst, dirs_exist_ok=True)
        # 保留顶层兼容链接/拷贝供既有脚本读取
        compat_dst = sandbox_dir / "final_delivery"
        shutil.copytree(src_delivery, compat_dst, dirs_exist_ok=True)
        for fp in sorted(dst.rglob("*")):
            if fp.is_file():
                staged_files.append(fp.relative_to(sandbox_dir).as_posix())
        l3_rows = conn.execute(
            """
            SELECT entry_id, question_id, l3_entry_kind, goal_coverage, verified_spec_revision,
                   title, exact_verified_scope_md, exact_refuted_scope_md
            FROM internal_research_ledger
            WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1
            ORDER BY question_id, entry_id
            """
        ).fetchall()
        scope_json = json.dumps([dict(r) for r in l3_rows], ensure_ascii=False, indent=2)
        (submission_dir / "verified_l3_scopes.json").write_text(scope_json, encoding="utf-8")
        (sandbox_dir / "verified_l3_scopes.json").write_text(scope_json, encoding="utf-8")
        staged_files.append("submission/verified_l3_scopes.json")
        _set_tree_readonly(submission_dir, True)
        _set_tree_readonly(compat_dst, True)
        return {
            "sandbox_abs_path": str(sandbox_dir),
            "submission_abs_path": str(submission_dir),
            "reviewer_scratch_abs_path": str(scratch_dir),
            "staged_files": staged_files,
            "frozen_source_dir": str(src_delivery),
        }

    sensitive_ids = collect_db_sensitive_ids(conn)
    # 1. 写入脱敏论文正文 submission/paper.md（若含总控复审焦点 chief_audit_focus_md 则置顶提示）
    col_a = sanitize_blind_str(str(rev["column_a_snapshot_md"] or ""), extra_ids=sensitive_ids)
    focus_md = str(rev["chief_audit_focus_md"] or "").strip() if "chief_audit_focus_md" in rev.keys() else ""
    focus_banner = f"> **[总控独立复审核查焦点]**\n> {focus_md}\n\n" if focus_md else ""
    safe_title = sanitize_blind_str(str(rev["manuscript_title"] or ""), extra_ids=sensitive_ids)
    paper_content = f"# {safe_title}\n\n{focus_banner}{col_a}\n"
    (submission_dir / "paper.md").write_text(paper_content, encoding="utf-8")
    staged_files.append("submission/paper.md")

    # 2. 拷入脱敏论文包 appendix/ + supporting/（或兜底拷入入口脚本 + tools/ + runs/；修复无单文件入口漏拷 tools/ Bug！）
    node = conn.execute(
        "SELECT worktree_abs_path, retained_snapshot_abs_path, candidate_rel_path FROM lineage_nodes WHERE node_id = ?",
        (rev["source_node_id"],),
    ).fetchone()
    art_rel = str(rev["artifact_rel_path"] or (node["candidate_rel_path"] if node else "") or "").strip()
    paper_dir_rel = str(rev["manuscript_dir_rel_path"] or "").strip() if "manuscript_dir_rel_path" in rev.keys() else ""
    rev_snap_raw = str(rev["artifact_snapshot_abs_path"] or "").strip() if "artifact_snapshot_abs_path" in rev.keys() else ""
    snap_raw = str(node["retained_snapshot_abs_path"] or "").strip() if node is not None else ""
    wt_raw = str(node["worktree_abs_path"] or "").strip() if node is not None else ""
    src_base: Path | None = None
    for cand in (rev_snap_raw, snap_raw, wt_raw):
        if cand and Path(cand).is_dir():
            src_base = Path(cand)
            break

    omitted_large_data: list[dict[str, Any]] = []
    if src_base is not None:
        pdir_src = (src_base / paper_dir_rel) if paper_dir_rel else None
        if pdir_src is not None and pdir_src.is_dir():
            _copy_sanitized_tree(
                pdir_src / "appendix",
                submission_dir / "appendix",
                sandbox_root=sandbox_dir,
                staged_files=staged_files,
                omitted_large_data=omitted_large_data,
                rel_prefix="appendix",
                sensitive_ids=sensitive_ids,
            )
            _copy_sanitized_tree(
                pdir_src / "supporting",
                submission_dir / "supporting",
                sandbox_root=sandbox_dir,
                staged_files=staged_files,
                omitted_large_data=omitted_large_data,
                rel_prefix="supporting",
                sensitive_ids=sensitive_ids,
            )
        # v0.4.3-alpha.7：同步镜像快照内同级 deliverables/code、deliverables/logs、dev 等真实代码与日志目录（防盲审官漏看同级代码）
        for sibling_rel, dst_sub_dir in (
            ("deliverables/code", submission_dir / "appendix" / "deliverables" / "code"),
            ("deliverables/logs", submission_dir / "supporting" / "deliverables" / "logs"),
            ("dev", submission_dir / "appendix" / "dev"),
        ):
            sib_src = src_base / sibling_rel
            if sib_src.is_dir():
                _copy_sanitized_tree(
                    sib_src,
                    dst_sub_dir,
                    sandbox_root=sandbox_dir,
                    staged_files=staged_files,
                    omitted_large_data=omitted_large_data,
                    rel_prefix=sibling_rel,
                    sensitive_ids=sensitive_ids,
                )
        # 若未通过论文包 appendix/ 拷入独立入口脚本，则原样二进制补拷到 submission/appendix/（源码 100% 字节不可变！）
        if art_rel and (src_base / art_rel).is_file():
            art_src_real = (src_base / art_rel).resolve()
            already_in_pdir_appendix = False
            if pdir_src is not None and (pdir_src / "appendix").is_dir():
                try:
                    art_src_real.relative_to((pdir_src / "appendix").resolve())
                    already_in_pdir_appendix = True
                except ValueError:
                    already_in_pdir_appendix = False
            if not already_in_pdir_appendix:
                dst_art = submission_dir / "appendix" / Path(art_rel)
                dst_art.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_base / art_rel, dst_art)
                staged_files.append(dst_art.relative_to(sandbox_dir).as_posix())
        if (src_base / "tools").is_dir():
            _copy_sanitized_tree(
                src_base / "tools",
                submission_dir / "appendix" / "tools",
                sandbox_root=sandbox_dir,
                staged_files=staged_files,
                sensitive_ids=sensitive_ids,
            )
        # v0.4.3-alpha.7：不再把快照旧 tools/ 硬链接到盲审沙箱顶层（防与官方 instruments_readonly/ 冲突混淆）

    if omitted_large_data:
        omit_lines = [
            "# 已省略的超大纯数据/日志文件位置指引 (OMITTED_LARGE_DATA)",
            "",
            "> 以下派生原始明细数据超过单文件 2 MB 上限；为与冻结胶囊口径一致且不破盲，未打包入盲审沙箱。",
            "> 红队请直接运行 `submission/appendix/` 中的复现代码或核对论文摘要表。",
            "",
        ]
        for item in omitted_large_data:
            omit_lines.append(
                f"- `{item['rel_path']}` ({item['size_bytes']} bytes, reason=`{item['reason']}`): {item['source_location']}"
            )
        omit_fp = submission_dir / "OMITTED_LARGE_DATA.md"
        omit_fp.write_text("\n".join(omit_lines) + "\n", encoding="utf-8")
        staged_files.append("submission/OMITTED_LARGE_DATA.md")

    # 2b. 写入纯客观的 Stage 1 待验靶点 CLAIMS_TO_VERIFY.md（物理隔离 N/S/candidate_tier/family_id！）
    try:
        s1_obj = json.loads(rev["stage1_ledger_json"] or "{}")
    except Exception:
        s1_obj = {}
    claims_list = s1_obj.get("claims_to_verify") if isinstance(s1_obj, dict) else None
    if isinstance(claims_list, list) and claims_list:
        c_lines = ["# 本次定向盲审核心待验主张 (CLAIMS_TO_VERIFY)", ""]
        if str(rev["revises_review_id"] or "").strip():
            c_lines.extend([
                "> **退修复审说明**：本清单由系统继承自首审 Stage 1 锁定快照，**并非作者可编辑文件**；若前轮退修意见曾要求更正其中某项表述或指标口径，请以修订后的 `submission/paper.md` 与 `INCREMENTAL_DIFF.md` 为准，勿因本继承清单字面未变而重复退修。",
                "",
            ])
        for idx, c in enumerate(claims_list, 1):
            if not isinstance(c, dict):
                continue
            cid = str(c.get("claim_id") or f"C{idx}")
            stmt = sanitize_blind_str(str(c.get("statement_md") or ""), extra_ids=sensitive_ids)
            chk = sanitize_blind_str(str(c.get("falsification_check_md") or ""), extra_ids=sensitive_ids)
            c_lines.append(f"## {cid}")
            c_lines.append(f"- **待验主张**: {stmt}")
            if chk:
                c_lines.append(f"- **建议核验抓手**: {chk}")
            c_lines.append("")
        claims_fp = submission_dir / "CLAIMS_TO_VERIFY.md"
        claims_fp.write_text("\n".join(c_lines), encoding="utf-8")
        staged_files.append("submission/CLAIMS_TO_VERIFY.md")

    # 3. 拷入绑定 [Obs###] 脱敏客观收据 JSON 与冻结代码快照
    obs_ids = json.loads(rev["bound_obs_ids_json"] or "[]")
    obs_records: list[dict[str, Any]] = []
    if obs_ids:
        ph = ",".join("?" for _ in obs_ids)
        rows = conn.execute(
            f"""
            SELECT obs_id, question_id, instrument_id, instrument_version, tier, obs_status, tracks_json,
                   details_text, created_at, frozen_code_snapshot_path
            FROM observations
            WHERE obs_id IN ({ph})
            ORDER BY obs_id
            """,
            tuple(obs_ids),
        ).fetchall()
        for r in rows:
            code_snapshot = None
            if r["frozen_code_snapshot_path"]:
                src = Path(r["frozen_code_snapshot_path"]).resolve()
                if not src.is_dir() or not src.is_relative_to(paths["eval_artifacts_dir"].resolve()):
                    raise FailClosedError(ERR_NOT_FOUND, f"观测 {r['obs_id']} 的冻结代码快照缺失或越界")
                code_snapshot = f"submission/obs_snapshots/{r['obs_id']}"
                dst = sandbox_dir / code_snapshot
                _copy_sanitized_tree(
                    src,
                    dst,
                    sandbox_root=sandbox_dir,
                    staged_files=staged_files,
                    omitted_large_data=omitted_large_data,
                    rel_prefix=code_snapshot,
                    sensitive_ids=sensitive_ids,
                )
            obs_records.append(
                {
                    "obs_id": str(r["obs_id"]),
                    "question_id": str(r["question_id"]),
                    "instrument_id": str(r["instrument_id"]),
                    "instrument_version": int(r["instrument_version"]),
                    "tier": str(r["tier"]),
                    "obs_status": str(r["obs_status"]),
                    "tracks": json.loads(r["tracks_json"] or "{}"),
                    "details": sanitize_blind_str(str(r["details_text"] or ""), extra_ids=sensitive_ids),
                    "created_at": str(r["created_at"]),
                    "code_snapshot_rel_path": code_snapshot,
                }
            )
    obs_json_text = json.dumps(obs_records, ensure_ascii=False, indent=2)
    (submission_dir / "observations.json").write_text(obs_json_text, encoding="utf-8")
    (sandbox_dir / "observations.json").write_text(obs_json_text, encoding="utf-8")
    staged_files.append("submission/observations.json")

    # 4. 【补齐 1】脱敏引用前提 cited_premises_blind.json
    _stage_cited_premises_blind(conn, rev, submission_dir, sandbox_dir, staged_files)

    # 5. 【补齐 2】本题活跃公开仪器只读副本 instruments_readonly/（附带 usage_manual_md 使用手册）
    _stage_readonly_instruments(conn, workspace_root, str(rev["question_id"]), submission_dir, sandbox_dir, staged_files)

    # 5b. 【增量审稿提速】若存在声明取代的旧版 L3（declared_supersedes）或退修前序审稿单（revises_review_id），
    # 自动只读挂载基线至 submission/parent_baseline_readonly/ 并生成 INCREMENTAL_DIFF.md！
    _stage_parent_baseline_and_diff(conn, rev, submission_dir, sandbox_dir, staged_files)

    # 6. 【补齐 3】COMPOSITE_FULL_GOAL 挂载全部子篇完整不可变胶囊
    if rev["source_type"] == "COMPOSITE_FULL_GOAL":
        ids = json.loads(rev["composite_entry_ids_json"] or "[]")
        entries = conn.execute(
            """
            SELECT entry_id, title, exact_verified_scope_md, body_proof_or_code_md, capsule_dir_abs_path
            FROM internal_research_ledger WHERE entry_id IN (SELECT value FROM json_each(?))
            ORDER BY entry_id
            """,
            (rev["composite_entry_ids_json"],),
        ).fetchall()
        if len(entries) != len(ids):
            raise FailClosedError(ERR_NOT_FOUND, "组合完备核验的子论文缺失")
        comp_rows = [
            {k: v for k, v in dict(r).items() if k != "capsule_dir_abs_path"}
            for r in entries
        ]
        comp_json = sanitize_blind_str(json.dumps(comp_rows, ensure_ascii=False), extra_ids=sensitive_ids)
        (submission_dir / "composite_entries.json").write_text(comp_json, encoding="utf-8")
        (sandbox_dir / "composite_entries.json").write_text(comp_json, encoding="utf-8")
        staged_files.append("submission/composite_entries.json")
        caps_dst = submission_dir / "composite_capsules"
        for ent in entries:
            cpath = str(ent["capsule_dir_abs_path"] or "").strip()
            if cpath and Path(cpath).is_dir():
                _copy_sanitized_tree(Path(cpath), caps_dst / str(ent["entry_id"]), sandbox_root=sandbox_dir, staged_files=staged_files, sensitive_ids=sensitive_ids)

    # 7. 只读拷入公开题面与手稿绑定 spec_revision 的裁决文档
    try:
        p0 = conn.execute("SELECT shared_inputs_json FROM parse0_contract WHERE contract_id = 'active'").fetchone()
        shared_rels = json.loads(p0["shared_inputs_json"] or "[]") if p0 else []
    except Exception:
        shared_rels = []
    rev_spec = int(rev["spec_revision"] or 0) if "spec_revision" in rev.keys() else 0
    mounted_inputs = sync_approved_public_inputs(
        workspace_root,
        submission_dir,
        shared_rels,
        spec_revision=rev_spec,
        question_id=str(rev["question_id"] or "") or None,
    )
    for rel_m in mounted_inputs:
        staged_files.append(f"submission/{rel_m}")
    # 同步兼容顶层 inputs/ 只读视图（同卷零拷贝硬链接 submission/inputs，避免 870+ 文件双倍写入与二次 chmod）
    if (submission_dir / "inputs").is_dir():
        _hardlink_or_copy_tree_exact(submission_dir / "inputs", sandbox_dir / "inputs")
    else:
        sync_approved_public_inputs(
            workspace_root,
            sandbox_dir,
            shared_rels,
            spec_revision=rev_spec,
            question_id=str(rev["question_id"] or "") or None,
        )

    # 单一出口收口：锁只读前对 submission/ 下全部非公开输入/仪器的叙述文档（.md / .txt，绝不动代码与 .sha256）
    # 以及 3 类结构化元信息 JSON（obs_snapshots/*.json、logs/*.json、cited_premises_blind.json）统一复洗，封死路径/学派泄露
    def _sanitize_json_obj(val: Any) -> Any:
        if isinstance(val, str):
            return sanitize_blind_str(val, extra_ids=sensitive_ids)
        if isinstance(val, list):
            return [_sanitize_json_obj(x) for x in val]
        if isinstance(val, dict):
            return {
                (sanitize_blind_str(k, extra_ids=sensitive_ids) if isinstance(k, str) else k): _sanitize_json_obj(v)
                for k, v in val.items()
            }
        return val

    for doc_fp in sorted(submission_dir.rglob("*")):
        if not doc_fp.is_file():
            continue
        rel_parts = doc_fp.relative_to(submission_dir).parts
        if rel_parts and rel_parts[0] in ("inputs", "instruments_readonly"):
            continue
        if doc_fp.name.lower().endswith(".sha256"):
            continue
        suf = doc_fp.suffix.lower()
        if suf in _TEXT_SANITIZE_EXTS:
            try:
                raw_doc = doc_fp.read_text(encoding="utf-8", errors="replace")
                clean_doc, hits = sanitize_blind_text(raw_doc, extra_ids=sensitive_ids)
                if hits > 0:
                    doc_fp.write_text(clean_doc, encoding="utf-8")
            except OSError:
                pass
        elif suf == ".json" and (
            (rel_parts and rel_parts[0] == "obs_snapshots")
            or ("logs" in rel_parts)
            or (doc_fp.name in ("cited_premises_blind.json", "observations.json"))
        ):
            try:
                raw_j = doc_fp.read_text(encoding="utf-8", errors="replace")
                parsed_j = json.loads(raw_j)
                cleaned_j = _sanitize_json_obj(parsed_j)
                new_j = json.dumps(cleaned_j, ensure_ascii=False, indent=2)
                if new_j != raw_j:
                    doc_fp.write_text(new_j, encoding="utf-8")
            except (OSError, ValueError):
                pass

    # 仅锁死 submission/ 与顶层兼容文件为只读，保持 reviewer_scratch/ 可写（跳过已锁的 submission/ 防二次全树 chmod）
    _set_tree_readonly(submission_dir, True)
    for top_item in sandbox_dir.iterdir():
        if top_item.name in ("reviewer_scratch", "submission"):
            continue
        if top_item.is_file():
            try:
                os.chmod(top_item, 0o444)
            except OSError:
                pass
        elif top_item.is_dir():
            _set_tree_readonly(top_item, True)

    final_staged = sorted(set(staged_files))
    try:
        if ready_marker.exists():
            os.chmod(ready_marker, 0o666)
        ready_marker.write_text(
            json.dumps({"review_id": str(review_id), "stamp": stamp, "staged_files": final_staged}, ensure_ascii=False),
            encoding="utf-8",
        )
        os.chmod(ready_marker, 0o444)
    except OSError:
        pass
    return {
        "sandbox_abs_path": str(sandbox_dir),
        "submission_abs_path": str(submission_dir),
        "reviewer_scratch_abs_path": str(scratch_dir),
        "staged_files": final_staged,
    }


def _set_tree_readonly(root: Path, readonly: bool) -> None:
    if not root.exists():
        return
    mode = 0o444 if readonly else 0o666
    for fp in root.rglob("*"):
        if fp.is_file():
            try:
                os.chmod(fp, mode)
            except OSError:
                pass


def _rmtree_force(root: Path) -> None:
    if not root.exists():
        return
    _set_tree_readonly(root, False)
    def _onexc(fn: Any, p: str, _exc: BaseException) -> None:
        try:
            os.chmod(p, 0o700)
            fn(p)
        except OSError:
            pass
    shutil.rmtree(root, onexc=_onexc)


def cleanup_blind_review_sandbox(workspace_root: str, review_id: str) -> dict[str, Any]:
    """审毕彻底销毁临时空白盲审沙箱目录。"""
    paths = resolve_storage_paths(workspace_root)
    safe_rev = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(review_id))
    sandbox_dir = paths["blind_sandboxes_dir"] / f"blind_sandbox_{safe_rev}"
    existed = sandbox_dir.exists()
    if existed:
        _rmtree_force(sandbox_dir)
    return {"cleaned": existed, "removed": existed and not sandbox_dir.exists(), "sandbox_abs_path": str(sandbox_dir)}
