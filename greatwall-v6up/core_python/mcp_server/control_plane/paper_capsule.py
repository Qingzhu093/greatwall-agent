"""控制面子域（v0.3.3）：不可变微型论文胶囊（L3 Mini-Paper Capsule）与纯 SQL 确定性子题状态盘。

核心规范（ARCH_PAPER_04 §3）：
1. 采集 `<worktree>/papers/<slug>/{paper.md(<=60k字/256KB), appendix/(<=2MB,32文件), supporting/(<=10MB,64文件)}`；
2. 拦截未改动已过审旧目录重投（核对 `PUBLISHED_AS_<L3-ID>.json` 的 `paper_md_sha256`）；
3. 过审入馆瞬间冻结至 `$PLUGIN_DATA/workspaces/<ws_hash>/library_capsules/<L3-ID>/` 并生成 `PEER_REVIEW.md` 与 `capsule_manifest.json`；
4. 支持按 `attachment_rel_path` 安全单读附件与 `mount_to_worktree=True` 只读挂载至 `.greatwall_library/<L3-ID>/`；
5. 提供纯净三书架实时馆藏概览 `build_library_overview`（供 `get_library_overview` 与 `chief_read("question/<Q>/dashboard")` 共用）。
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
    ERR_CONFLICT,
    ERR_INVALID_INPUT,
    ERR_NOT_FOUND,
    FailClosedError,
    resolve_storage_paths,
    utc_now_iso,
)
from .subproblem_locks import get_subproblem_active_spec_revision
from .workspace_sync import safe_resolve_in_worktree

_SENSITIVE_ID_RE = re.compile(r"\b(?:branch|node|session|explorer|author)_[a-zA-Z0-9_-]+\b")
_PAPER_MD_MAX_CHARS = 60_000
_PAPER_MD_MAX_BYTES = 256 * 1024
_APPENDIX_MAX_FILE_BYTES = 256 * 1024
_APPENDIX_MAX_TOTAL_BYTES = 2 * 1024 * 1024
_APPENDIX_MAX_FILES = 32
_SUPPORTING_TEXT_EXTS = frozenset({".json", ".csv", ".tsv", ".txt", ".md", ".yaml", ".yml"})
_SUPPORTING_IMAGE_EXTS = frozenset({".png", ".svg", ".pdf", ".jpg", ".jpeg", ".webp"})
_SUPPORTING_LOG_EXTS = frozenset({".log", ".out", ".err", ".ndjson"})
# v0.4：supporting/ 总配额放宽至 10 MB 与 64 个文件（不再按文本/图片分账）
_SUPPORTING_MAX_TOTAL_BYTES = 10 * 1024 * 1024
_SUPPORTING_MAX_FILES = 64
_SUPPORTING_RAW_LOG_THRESHOLD = 1 * 1024 * 1024
_CAPSULE_API_MAX_CHARS = 4000
_VERIFICATION_MAX_TOTAL_BYTES = 64 * 1024
_TEXT_SANITIZE_EXTS = frozenset({".md", ".txt", ".py", ".c", ".cpp", ".h", ".rs", ".jl", ".m", ".r", ".sh", ".ps1", ".json", ".csv", ".tsv", ".yaml", ".yml", ".lean", ".tex"})


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sanitize_text(text: str) -> str:
    return _SENSITIVE_ID_RE.sub("<REDACTED_ID>", str(text or ""))


def _chmod_readonly_tree(root: Path) -> None:
    if not root.exists():
        return
    for p in root.rglob("*"):
        if p.is_file():
            try:
                os.chmod(p, 0o444)
            except OSError:
                pass


def collect_paper_dir_submission(
    worktree_abs_path: str,
    paper_dir_rel: str,
) -> dict[str, Any]:
    """校验并采集 `<worktree>/papers/<slug>/` 微型论文包，同时拦截未改动过审旧目录重投。"""
    clean_rel = str(paper_dir_rel or "").strip().replace("\\", "/").strip("/")
    if not clean_rel:
        raise FailClosedError(ERR_INVALID_INPUT, "paper_dir 不可为空")
    pdir = safe_resolve_in_worktree(worktree_abs_path, clean_rel)
    if not pdir.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"工作树内论文目录 {clean_rel!r} 不存在")

    paper_fp = pdir / "paper.md"
    if not paper_fp.is_file():
        raise FailClosedError(ERR_INVALID_INPUT, f"论文目录 {clean_rel!r} 缺少必选正文文件 paper.md")

    raw_bytes = paper_fp.read_bytes()
    if len(raw_bytes) > _PAPER_MD_MAX_BYTES:
        raise FailClosedError(ERR_INVALID_INPUT, f"{clean_rel}/paper.md 体积超过 256 KB 上限（实际 {len(raw_bytes)} 字节）")
    paper_text = raw_bytes.decode("utf-8", errors="replace").strip()
    if len(paper_text) < 20:
        raise FailClosedError(ERR_INVALID_INPUT, f"{clean_rel}/paper.md 正文过短（至少 20 字）")
    if len(paper_text) > _PAPER_MD_MAX_CHARS:
        raise FailClosedError(ERR_INVALID_INPUT, f"{clean_rel}/paper.md 超过 {_PAPER_MD_MAX_CHARS} 字上限（实际 {len(paper_text)} 字）")

    paper_sha = _sha256_bytes(raw_bytes)
    # 拦截未改动已过审旧目录重复投稿
    for marker_fp in sorted(pdir.glob("PUBLISHED_AS_*.json")):
        try:
            mobj = json.loads(marker_fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        prev_sha = str(mobj.get("paper_md_sha256") or "")
        entry_id = str(mobj.get("entry_id") or marker_fp.stem.removeprefix("PUBLISHED_AS_"))
        if prev_sha and prev_sha == paper_sha:
            raise FailClosedError(
                ERR_CONFLICT,
                f"防重投拦截：目录 {clean_rel!r} 已录用为 {entry_id} 且 paper.md 未发生任何改动！如需发表新成果请新建 papers/<new_slug>/ 目录。",
            )

    capsule_api_md = ""
    api_fp = pdir / "CAPSULE_API.md"
    if api_fp.is_file():
        capsule_api_md = api_fp.read_bytes().decode("utf-8", errors="replace").strip()
        if len(capsule_api_md) > _CAPSULE_API_MAX_CHARS:
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"{clean_rel}/CAPSULE_API.md 超过 {_CAPSULE_API_MAX_CHARS} 字上限（实际 {len(capsule_api_md)} 字）",
            )

    appendix_files: list[str] = []
    has_py_appendix = False
    app_dir = pdir / "appendix"
    if app_dir.is_dir():
        app_total = 0
        for fp in sorted(app_dir.rglob("*")):
            if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix.lower() == ".pyc":
                continue
            if fp.suffix.lower() == ".py":
                has_py_appendix = True
            sz = fp.stat().st_size
            if sz > _APPENDIX_MAX_FILE_BYTES:
                raise FailClosedError(ERR_INVALID_INPUT, f"appendix 附件 {fp.name} 超过 256 KB 上限")
            app_total += sz
            if app_total > _APPENDIX_MAX_TOTAL_BYTES:
                raise FailClosedError(ERR_INVALID_INPUT, "appendix/ 目录总计超过 2 MB 上限")
            appendix_files.append(fp.relative_to(pdir).as_posix())
            if len(appendix_files) > _APPENDIX_MAX_FILES:
                raise FailClosedError(ERR_INVALID_INPUT, f"appendix/ 文件数超过 {_APPENDIX_MAX_FILES} 个上限")

    supporting_files: list[str] = []
    raw_log_files: list[str] = []
    sup_total = 0
    sup_dir = pdir / "supporting"
    if sup_dir.is_dir():
        seen_total = 0
        for fp in sorted(sup_dir.rglob("*")):
            if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix.lower() == ".pyc":
                continue
            rel_to_sup = fp.relative_to(sup_dir)
            in_raw_logs_dir = len(rel_to_sup.parts) >= 2 and rel_to_sup.parts[0] == "raw_logs"
            ext = fp.suffix.lower()
            if ext not in _SUPPORTING_TEXT_EXTS and ext not in _SUPPORTING_IMAGE_EXTS and ext not in _SUPPORTING_LOG_EXTS:
                continue
            sz = fp.stat().st_size
            seen_total += 1
            if seen_total > _SUPPORTING_MAX_FILES:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"supporting/ 文件数超过 {_SUPPORTING_MAX_FILES} 个上限（请裁剪冗余中间产物）",
                )
            sup_total += sz
            if sup_total > _SUPPORTING_MAX_TOTAL_BYTES:
                raise FailClosedError(
                    ERR_INVALID_INPUT,
                    f"supporting/ 目录总计超过 10 MB 上限（当前 {sup_total} 字节）；请压缩或只保留核心图表与数据",
                )
            rel_posix = fp.relative_to(pdir).as_posix()
            if in_raw_logs_dir or ext in _SUPPORTING_LOG_EXTS or sz >= _SUPPORTING_RAW_LOG_THRESHOLD:
                raw_log_files.append(rel_posix)
            else:
                supporting_files.append(rel_posix)

    return {
        "manuscript_dir_rel_path": clean_rel,
        "paper_md": paper_text,
        "paper_md_sha256": paper_sha,
        "capsule_api_md": capsule_api_md,
        "has_py_appendix": has_py_appendix,
        "appendix_rel_paths": appendix_files,
        "supporting_rel_paths": [*supporting_files, *raw_log_files],
        "raw_log_rel_paths": raw_log_files,
        "supporting_total_bytes": sup_total,
        "supporting_quota_bytes": _SUPPORTING_MAX_TOTAL_BYTES,
        "supporting_quota_files": _SUPPORTING_MAX_FILES,
    }


def freeze_l3_paper_capsule(
    conn: sqlite3.Connection,
    *,
    workspace_root: str,
    review_row: sqlite3.Row | dict[str, Any],
    entry_id: str,
    title: str,
    abstract_md: str,
    exact_verified_scope_md: str,
    body_proof_or_code_md: str,
    rigor_score: int | None = None,
    novelty_score: int | None = None,
    significance_score: int | None = None,
    overall_score: float | None = None,
    reviewer_comment_md: str = "",
    sandbox_dir: str | Path | None = None,
) -> tuple[str, dict[str, Any]]:
    """Stage 2 录用瞬间固化不可变 L3 微型论文胶囊至 `library_capsules/<L3-ID>/` 并生成全文件 SHA-256 清单。"""
    paths = resolve_storage_paths(workspace_root)
    capsule_dir = paths["library_capsules_dir"] / str(entry_id)
    if capsule_dir.exists():
        # 先恢复写权限以便幂等重建
        for p in capsule_dir.rglob("*"):
            try:
                os.chmod(p, 0o644 if p.is_file() else 0o755)
            except OSError:
                pass
        shutil.rmtree(capsule_dir, ignore_errors=True)
    capsule_dir.mkdir(parents=True, exist_ok=True)

    # 1. 写入脱敏 paper.md
    paper_body = _sanitize_text(body_proof_or_code_md or "")
    paper_header = (
        f"# {title}\n\n"
        f"- **Entry ID**: `{entry_id}`\n"
        f"- **Question**: `{review_row['question_id']}`\n"
        f"- **Exact Verified Scope**: {exact_verified_scope_md or '（见正文）'}\n\n"
        f"## Abstract\n\n{_sanitize_text(abstract_md)}\n\n"
        f"## Body / Proof / Method\n\n{paper_body}\n"
    )
    (capsule_dir / "paper.md").write_text(paper_header, encoding="utf-8")

    # 2. 从审稿快照拷贝脱敏 appendix/ 与 supporting/
    snap_path_str = str(review_row["artifact_snapshot_abs_path"] or "").strip() if "artifact_snapshot_abs_path" in review_row.keys() else ""
    paper_dir_rel = str(review_row["manuscript_dir_rel_path"] or "").strip() if "manuscript_dir_rel_path" in review_row.keys() else ""
    snap_root = Path(snap_path_str) if (snap_path_str and Path(snap_path_str).is_dir()) else None

    def _copy_sanitized_sub(
        src_sub: Path,
        dst_sub: Path,
        *,
        max_bytes: int,
        max_files: int,
        auto_route_raw_logs: bool = False,
    ) -> None:
        if not src_sub.is_dir():
            return
        total = 0
        count = 0
        for fp in sorted(src_sub.rglob("*")):
            if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix.lower() == ".pyc":
                continue
            if fp.name.startswith("PUBLISHED_AS_"):
                continue
            sz = fp.stat().st_size
            if count >= max_files or total + sz > max_bytes:
                break
            rel = fp.relative_to(src_sub)
            in_raw_logs = len(rel.parts) >= 2 and rel.parts[0] == "raw_logs"
            if auto_route_raw_logs and not in_raw_logs and (fp.suffix.lower() in _SUPPORTING_LOG_EXTS or sz >= _SUPPORTING_RAW_LOG_THRESHOLD):
                out_fp = dst_sub / "raw_logs" / rel
            else:
                out_fp = dst_sub / rel
            out_fp.parent.mkdir(parents=True, exist_ok=True)
            if fp.suffix.lower() in _TEXT_SANITIZE_EXTS:
                txt = _sanitize_text(fp.read_text(encoding="utf-8", errors="replace"))
                out_fp.write_text(txt, encoding="utf-8")
            else:
                shutil.copy2(fp, out_fp)
            total += sz
            count += 1

    if snap_root is not None:
        pdir_in_snap = (snap_root / paper_dir_rel) if paper_dir_rel else None
        if pdir_in_snap is not None and pdir_in_snap.is_dir():
            api_in_snap = pdir_in_snap / "CAPSULE_API.md"
            if api_in_snap.is_file():
                api_txt = _sanitize_text(api_in_snap.read_text(encoding="utf-8", errors="replace"))[:_CAPSULE_API_MAX_CHARS]
                (capsule_dir / "CAPSULE_API.md").write_text(api_txt, encoding="utf-8")
            _copy_sanitized_sub(pdir_in_snap / "appendix", capsule_dir / "appendix", max_bytes=_APPENDIX_MAX_TOTAL_BYTES, max_files=_APPENDIX_MAX_FILES)
            _copy_sanitized_sub(
                pdir_in_snap / "supporting",
                capsule_dir / "supporting",
                max_bytes=_SUPPORTING_MAX_TOTAL_BYTES,
                max_files=_SUPPORTING_MAX_FILES,
                auto_route_raw_logs=True,
            )
        else:
            # 兜底收集旧式投稿的入口脚本与 tools/、runs/
            _copy_sanitized_sub(snap_root / "tools", capsule_dir / "appendix" / "tools", max_bytes=_APPENDIX_MAX_TOTAL_BYTES, max_files=_APPENDIX_MAX_FILES)
            art_rel = str(review_row["artifact_rel_path"] or "").strip() if "artifact_rel_path" in review_row.keys() else ""
            if art_rel and (snap_root / art_rel).is_file():
                dst_art = capsule_dir / "appendix" / Path(art_rel).name
                dst_art.parent.mkdir(parents=True, exist_ok=True)
                raw = (snap_root / art_rel).read_text(encoding="utf-8", errors="replace")
                dst_art.write_text(_sanitize_text(raw), encoding="utf-8")
            _copy_sanitized_sub(
                snap_root / "runs",
                capsule_dir / "supporting" / "raw_logs" / "runs",
                max_bytes=_SUPPORTING_MAX_TOTAL_BYTES,
                max_files=_SUPPORTING_MAX_FILES,
            )

    # 3. 收集盲审官在 reviewer_scratch/ 留存的独立复验脚本（可选 <=64 KB）
    sb_root = Path(str(sandbox_dir)) if sandbox_dir else (paths["blind_sandboxes_dir"] / f"blind_sandbox_{review_row['review_id']}")
    scratch_dir = sb_root / "reviewer_scratch"
    if scratch_dir.is_dir():
        _copy_sanitized_sub(scratch_dir, capsule_dir / "verification", max_bytes=_VERIFICATION_MAX_TOTAL_BYTES, max_files=16)

    # 4. 生成公开审稿附页 PEER_REVIEW.md
    stage1_ledger = []
    try:
        stage1_ledger = json.loads(review_row["stage1_ledger_json"] or "[]")
    except Exception:
        stage1_ledger = []
    ledger_lines = []
    for idx, it in enumerate(stage1_ledger, 1):
        if isinstance(it, dict):
            ledger_lines.append(
                f"{idx}. [{'VERIFIED' if it.get('is_verified') else 'UNVERIFIED'}] {it.get('claim', '')}\n"
                f"   - Evidence: {it.get('evidence_location_and_quote', '')}\n"
                f"   - Check: {it.get('sandbox_check_cmd_or_note', '') or 'N/A'}"
            )
    peer_review_md = (
        f"# Peer Review Report — {entry_id}\n\n"
        f"- **Review ID**: `{review_row['review_id']}`\n"
        f"- **Scores**: Rigor={rigor_score}, Novelty={novelty_score}, Significance={significance_score}, Overall={overall_score}\n"
        f"- **Verified At**: `{utc_now_iso()}`\n\n"
        f"## Reviewer Comment\n\n{_sanitize_text(reviewer_comment_md or '（无额外附页评语）')}\n\n"
        f"## Stage 1 Blind Evidence Ledger\n\n" + ("\n".join(ledger_lines) if ledger_lines else "（无条目）") + "\n"
    )
    (capsule_dir / "PEER_REVIEW.md").write_text(peer_review_md, encoding="utf-8")

    # 5. 生成全文件 SHA-256 清单 capsule_manifest.json
    files_manifest: list[dict[str, Any]] = []
    for fp in sorted(capsule_dir.rglob("*")):
        if not fp.is_file() or fp.name == "capsule_manifest.json":
            continue
        rel = fp.relative_to(capsule_dir).as_posix()
        data = fp.read_bytes()
        files_manifest.append(
            {
                "rel_path": rel,
                "size_bytes": len(data),
                "sha256": _sha256_bytes(data),
            }
        )
    manifest_obj = {
        "schema_version": "0.4.0",
        "entry_id": str(entry_id),
        "review_id": str(review_row["review_id"]),
        "question_id": str(review_row["question_id"]),
        "frozen_at": utc_now_iso(),
        "file_count": len(files_manifest),
        "files": files_manifest,
    }
    (capsule_dir / "capsule_manifest.json").write_text(
        json.dumps(manifest_obj, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    _chmod_readonly_tree(capsule_dir)
    return str(capsule_dir), manifest_obj


def read_capsule_attachment(capsule_dir_abs_path: str, attachment_rel_path: str, *, max_bytes: int = 128 * 1024) -> dict[str, Any]:
    """安全按相对路径单读不可变论文胶囊内的附件文本（禁逃逸）。"""
    cdir = Path(os.path.realpath(str(capsule_dir_abs_path or "")))
    if not cdir.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, "该条目未关联不可变论文胶囊目录")
    rel = str(attachment_rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not rel or "\x00" in rel:
        raise FailClosedError(ERR_INVALID_INPUT, f"非法 attachment_rel_path={attachment_rel_path!r}")
    target = Path(os.path.realpath(cdir / rel))
    try:
        target.relative_to(cdir)
    except ValueError as exc:
        raise FailClosedError(ERR_INVALID_INPUT, f"附件路径逃逸胶囊边界: {attachment_rel_path!r}") from exc
    if not target.is_file():
        raise FailClosedError(ERR_NOT_FOUND, f"胶囊中不存在附件 {rel!r}")
    raw = target.read_bytes()
    truncated = len(raw) > max_bytes
    text = raw[:max_bytes].decode("utf-8", errors="replace")
    return {
        "attachment_rel_path": rel,
        "size_bytes": len(raw),
        "truncated": truncated,
        "content": text,
    }


def mount_capsule_to_worktree(capsule_dir_abs_path: str, worktree_abs_path: str, entry_id: str) -> dict[str, Any]:
    """将不可变 L3 胶囊只读挂载至 `<worktree>/.greatwall_library/<entry_id>/` 供探索者本地直接复用。"""
    cdir = Path(os.path.realpath(str(capsule_dir_abs_path or "")))
    wt = Path(os.path.realpath(str(worktree_abs_path or "")))
    if not cdir.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"条目 {entry_id!r} 尚未固化物理胶囊目录，无法挂载")
    if not wt.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"目标工作树目录不存在: {worktree_abs_path!r}")

    dst = wt / ".greatwall_library" / str(entry_id)
    if dst.exists():
        for p in dst.rglob("*"):
            try:
                os.chmod(p, 0o644 if p.is_file() else 0o755)
            except OSError:
                pass
        shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(cdir, dst)
    _chmod_readonly_tree(dst)
    rel_files = sorted(p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file())
    return {
        "entry_id": str(entry_id),
        "mounted_rel_dir": f".greatwall_library/{entry_id}",
        "file_count": len(rel_files),
        "files": rel_files,
    }


def _active_instrument_roster(conn: sqlite3.Connection, question_id: str) -> list[dict[str, Any]]:
    """活跃科研仪器一句话名录（0% 起全角色可见）。"""
    return [
        {
            "instrument_id": str(r["instrument_id"]),
            "version": int(r["version"]),
            "instrument_role": str(r["instrument_role"]),
            "artifact_schema": str(r["artifact_schema"] or "python_run"),
            "health_status": str(r["health_status"] or "HEALTHY"),
            "purpose_one_liner": str(r["purpose_one_liner"] or "")[:140],
            "manual_entry_id": f"INST:{r['instrument_id']}",
        }
        for r in conn.execute(
            """
            SELECT instrument_id, version, instrument_role, artifact_schema, health_status, purpose_one_liner
            FROM instruments
            WHERE is_active = 1 AND (question_id = ? OR question_id = 'ALL')
            ORDER BY instrument_id, version DESC
            """,
            (question_id,),
        ).fetchall()
    ]


def _external_classics_menu(conn: sqlite3.Connection, question_id: str, limit: int) -> list[dict[str, Any]]:
    """外藏 [R###] 经典文献菜单（物理零院内泄露，0% 起开放）。"""
    return [
        {
            "entry_id": str(r["ref_id"]),
            "title": str(r["title"])[:110],
            "read_depth": str(r["read_depth"]),
            "support_scope": str(r["support_scope"]),
            "abstract_preview": str(r["abstract_md"] or "")[:120],
            "is_unverified_external": bool(r["is_unverified_external"]),
        }
        for r in conn.execute(
            """
            SELECT ref_id, title, abstract_md, read_depth, support_scope, is_unverified_external
            FROM external_literature_cards
            WHERE question_id = ? OR question_id = 'ALL'
            ORDER BY ref_id
            LIMIT ?
            """,
            (question_id, max(1, int(limit))),
        ).fetchall()
    ]


def _core_l3_catalog(
    conn: sqlite3.Connection,
    question_id: str,
    *,
    allowed_l3_family_ids: set[str] | None,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    """在役 CORE L3 目录（严格剔除 SUPERSEDED，按价值排序）。"""
    rows = conn.execute(
        """
        SELECT entry_id, l3_entry_kind, goal_coverage, entry_tier, superseded_by_entry_id,
               verified_spec_revision, author_family_id, title, abstract_md,
               capsule_dir_abs_path, capsule_api_md, rigor_score, novelty_score,
               significance_score, overall_score, created_at
        FROM internal_research_ledger
        WHERE question_id = ? AND ledger_type = 'L3_VERIFIED' AND is_active = 1
        ORDER BY COALESCE(significance_score, 5) DESC, COALESCE(overall_score, 5.0) DESC, created_at DESC
        """,
        (question_id,),
    ).fetchall()
    core: list[dict[str, Any]] = []
    superseded_count = 0
    for r in rows:
        if allowed_l3_family_ids is not None and str(r["author_family_id"] or "") not in allowed_l3_family_ids:
            continue
        if str(r["entry_tier"] or "CORE").upper() == "SUPERSEDED" or str(r["superseded_by_entry_id"] or "").strip():
            superseded_count += 1
            continue
        if len(core) >= limit:
            continue
        core.append(
            {
                "entry_id": str(r["entry_id"]),
                "l3_entry_kind": r["l3_entry_kind"],
                "goal_coverage": r["goal_coverage"],
                "entry_tier": "CORE",
                "verified_spec_revision": int(r["verified_spec_revision"] or 0),
                "author_family_id": r["author_family_id"],
                "title": str(r["title"])[:100],
                "abstract_preview": str(r["abstract_md"] or "")[:140],
                "has_capsule": bool(str(r["capsule_dir_abs_path"] or "").strip()),
                "has_capsule_api": bool(str(r["capsule_api_md"] or "").strip()),
                "overall_score": r["overall_score"],
            }
        )
    return core, superseded_count


def _l2_counterexample_catalog(conn: sqlite3.Connection, question_id: str, limit: int) -> list[dict[str, Any]]:
    """L2 反例/未解异议目录（全院共享避坑）。"""
    return [
        {
            "entry_id": str(r["entry_id"]),
            "l2_category": r["l2_category"],
            "title": str(r["title"])[:100],
            "scope_preview": str(r["exact_refuted_scope_md"] or r["abstract_md"] or "")[:140],
        }
        for r in conn.execute(
            """
            SELECT entry_id, l2_category, title, abstract_md, exact_refuted_scope_md
            FROM internal_research_ledger
            WHERE question_id = ? AND ledger_type = 'L2_FAILURE_RECORD' AND is_active = 1
            ORDER BY created_at DESC LIMIT ?
            """,
            (question_id, max(1, int(limit))),
        ).fetchall()
    ]


def _open_bounties(conn: sqlite3.Connection, question_id: str, limit: int) -> list[dict[str, Any]]:
    return [
        {
            "gap_id": str(r["gap_id"]),
            "blocked_family_id": r["blocked_family_id"],
            "formal_statement_md": str(r["formal_statement_md"] or "")[:160],
        }
        for r in conn.execute(
            """
            SELECT gap_id, blocked_family_id, formal_statement_md
            FROM open_lemma_gaps
            WHERE question_id = ? AND status = 'OPEN' AND gap_tier = 'LOAD_BEARING'
            ORDER BY created_at ASC LIMIT ?
            """,
            (question_id, max(1, int(limit))),
        ).fetchall()
    ]


def _latest_archive_map(conn: sqlite3.Connection, question_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT map_id, revision, archive_map_md, trigger_reason, created_at
        FROM subproblem_archive_maps
        WHERE question_id = ?
        ORDER BY revision DESC LIMIT 1
        """,
        (question_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "map_id": str(row["map_id"]),
        "revision": int(row["revision"]),
        "archive_map_md": str(row["archive_map_md"] or ""),
        "trigger_reason": str(row["trigger_reason"] or ""),
        "created_at": str(row["created_at"]),
    }


def build_library_overview(
    conn: sqlite3.Connection,
    question_id: str,
    *,
    access_tier: str = "TIER_2",
    allow_full_overview: bool = True,
    allowed_l3_family_ids: set[str] | None = None,
    donor_family_ids: set[str] | None = None,
    node_row: sqlite3.Row | None = None,
    limit: int = 12,
) -> dict[str, Any]:
    """纯净三书架实时馆藏概览。

    - 0–37%（TIER_0 / 未解锁跨树 L3 的 TIER_1）：温和裁剪，只给本题判据、活跃仪器一句话名录与全部外藏 [R###] 菜单；
      SYNTHESIS 合体初代额外返回双亲在役 CORE L3（跨树合体特许）；
    - 37%+ / TIER_CONF：完整三书架概览 + 内联最新《馆藏生态地图》（总大小严控 < 6 KB）。
    """
    qid = str(question_id or "").strip()
    eff_limit = max(1, min(20, int(limit or 12)))
    sub = conn.execute("SELECT * FROM subproblem_runtime_state WHERE question_id = ?", (qid,)).fetchone()
    p0 = conn.execute(
        "SELECT goal_and_completion_md, delivery_spec_md, latest_ruling_summary_md FROM parse0_contract WHERE contract_id = 'active'"
    ).fetchone()
    active_rev = get_subproblem_active_spec_revision(conn, qid)

    question_goal_md = str(sub["question_goal_md"] or "").strip() if sub is not None else ""
    if not question_goal_md:
        question_goal_md = str(p0["goal_and_completion_md"] or "").strip() if p0 is not None else ""

    payload: dict[str, Any] = {
        "deterministic": True,
        "question_id": qid,
        "access_tier": access_tier,
        "full_overview_unlocked": bool(allow_full_overview),
        "active_spec_revision": active_rev,
        "question_goal_md": question_goal_md[:1800],
        "dispatch_state": str(sub["dispatch_state"]) if sub is not None else "DISPATCHING",
        "completed_nodes_since_last_l3": int(sub["completed_nodes_since_last_l3"] or 0) if sub is not None else 0,
        "active_instruments": _active_instrument_roster(conn, qid),
        "external_classics_menu": _external_classics_menu(conn, qid, eff_limit),
    }
    if not allow_full_overview:
        payload["trimmed_notice"] = (
            "当前查馆层级 " + str(access_tier) + "：为防过早锚定，暂只返回本题判据、活跃仪器名录与全部外藏 [R###] 菜单；"
            "完成 37% 外部专家镜头反思（或进入研讨会参会态）后立即解锁在役 CORE L3 与 L2 反例书架。"
        )
        if node_row is not None and str(node_row["branch_kind"] or "") == "SYNTHESIS":
            parents = [
                str(x) for x in (node_row["parent_node_id"], node_row["secondary_donor_node_id"]) if x
            ]
            if parents:
                ph = ",".join("?" for _ in parents)
                payload["synthesis_parent_core_l3"] = [
                    {
                        "entry_id": str(r["entry_id"]),
                        "parent_node_id": str(r["author_node_id"] or ""),
                        "title": str(r["title"])[:100],
                        "exact_verified_scope_md": str(r["exact_verified_scope_md"] or "")[:160],
                    }
                    for r in conn.execute(
                        f"""
                        SELECT entry_id, author_node_id, title, exact_verified_scope_md
                        FROM internal_research_ledger
                        WHERE ledger_type = 'L3_VERIFIED' AND is_active = 1
                          AND COALESCE(entry_tier, 'CORE') = 'CORE'
                          AND author_node_id IN ({ph})
                        ORDER BY created_at DESC LIMIT ?
                        """,
                        (*parents, eff_limit),
                    ).fetchall()
                ]
        return payload

    core_l3, superseded_count = _core_l3_catalog(
        conn, qid, allowed_l3_family_ids=allowed_l3_family_ids, limit=eff_limit
    )
    payload["core_l3_catalog"] = core_l3
    payload["superseded_folded_count"] = superseded_count
    payload["l2_counterexample_catalog"] = _l2_counterexample_catalog(conn, qid, eff_limit)
    payload["open_lemma_gaps"] = _open_bounties(conn, qid, 8)
    archive_map = _latest_archive_map(conn, qid)
    payload["latest_archive_map"] = archive_map
    payload["latest_ruling_summary_md"] = str(p0["latest_ruling_summary_md"] or "")[:400] if p0 is not None else ""
    if donor_family_ids:
        payload["synthesis_donor_family_ids"] = sorted(donor_family_ids)
    return payload


def _json_utf8_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False).encode("utf-8"))


def _shrink_text_field_bounded(
    payload: dict[str, Any],
    key: str,
    limit: int,
    *,
    min_chars: int = 80,
    suffix: str = "\n…（已按字节预算裁剪，需全文请用 detail_level='full' 单读）",
) -> int:
    """严格单调递减、有界迭代裁剪单个字符串字段，数学上杜绝任何死循环。"""
    size = _json_utf8_bytes(payload)
    if size <= limit:
        return size
    text = str(payload.get(key) or "")
    for _ in range(12):
        if size <= limit or len(text) <= min_chars:
            break
        next_len = min(len(text) - 1, max(min_chars, int(len(text) * 0.7)))
        if next_len >= len(text):
            break
        text = text[:next_len]
        payload[key] = text + suffix
        size = _json_utf8_bytes(payload)
    return size


def trim_summary_to_bytes(
    payload: dict[str, Any],
    limit: int = 3600,
    *,
    shrink_key: str = "capsule_api_md",
    fallback_keys: tuple[str, ...] = ("abstract_md", "exact_verified_scope_md", "exact_refuted_scope_md"),
) -> tuple[dict[str, Any], int]:
    """有界裁剪胶囊轻量摘要至 limit 字节：主字段 -> 备选文本字段 -> 长文件清单，绝不死循环。"""
    size = _shrink_text_field_bounded(payload, shrink_key, limit, min_chars=80)
    if size <= limit:
        return payload, size
    for fb_key in fallback_keys:
        if fb_key == shrink_key or fb_key not in payload:
            continue
        size = _shrink_text_field_bounded(payload, fb_key, limit, min_chars=60, suffix="…")
        if size <= limit:
            return payload, size
    if size > limit and isinstance(payload.get("capsule_files"), list) and len(payload["capsule_files"]) > 10:
        total_files = len(payload["capsule_files"])
        payload["capsule_files"] = [*payload["capsule_files"][:8], f"…（共 {total_files} 个文件，挂载后在本地目录查阅）"]
        size = _json_utf8_bytes(payload)
    return payload, size


def _compact_one_line(text: Any, max_chars: int) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= max_chars:
        return s
    return s[: max(10, max_chars - 1)].rstrip(" ，,;；:：") + "…"


def render_library_overview_md(overview: dict[str, Any], *, max_bytes: int = 16000) -> tuple[str, int]:
    """将结构化三书架概览渲染为纯净高信噪比 Markdown 阅读视图（严禁阉割题面与生态地图）。"""
    qid = str(overview.get("question_id") or "")
    rev = int(overview.get("active_spec_revision") or 0)
    tier = str(overview.get("access_tier") or "TIER_2")
    dstate = str(overview.get("dispatch_state") or "DISPATCHING")
    full = bool(overview.get("full_overview_unlocked"))

    def _build(
        *,
        l3_cap: int | None,
        l2_cap: int | None,
        ext_cap: int | None,
        inst_chars: int,
        title_chars: int,
    ) -> str:
        lines: list[str] = [
            f"# 图书馆馆藏概览 · {qid}（口径 v{rev} · {tier} · {dstate}）",
        ]
        goal = str(overview.get("question_goal_md") or "").strip()
        if goal:
            lines.extend(["", "## 本题目标与完成判据", goal])

        # 1) 活跃科研仪器一句话名录（自动区分常驻主仪器与专项判别器，完整说明书按需读 INST:<id>）
        insts = overview.get("active_instruments") or []
        if insts:
            primary_insts = [x for x in insts if "discriminator" not in str(x.get("instrument_id") or "").lower()]
            disc_insts = [x for x in insts if "discriminator" in str(x.get("instrument_id") or "").lower()]
            lines.extend(["", f"## 活跃科研仪器名录（共 {len(insts)} 台 · 详细手册调 `get_library_entry(\"INST:<id>\")`）"])
            for it in primary_insts:
                iid = str(it.get("instrument_id") or "")
                role = str(it.get("instrument_role") or "PROBE")
                ver = int(it.get("version") or 1)
                desc = _compact_one_line(it.get("purpose_one_liner"), inst_chars)
                lines.append(f"- `INST:{iid}` (v{ver}, {role}): {desc}")
            if disc_insts:
                lines.append(f"- **专项判别器 ({len(disc_insts)} 台)**：")
                for it in disc_insts:
                    iid = str(it.get("instrument_id") or "")
                    ver = int(it.get("version") or 1)
                    desc = _compact_one_line(it.get("purpose_one_liner"), max(32, inst_chars - 12))
                    lines.append(f"  - `INST:{iid}` (v{ver}): {desc}")

        # 2) 外藏经典文献架 [R###]
        exts = overview.get("external_classics_menu") or []
        shown_exts = exts if ext_cap is None else exts[:ext_cap]
        if shown_exts:
            lines.extend(["", f"## 经典文献架 [R###]（展示 {len(shown_exts)}/{len(exts)}）"])
            for r in shown_exts:
                scope = str(r.get("support_scope") or "").replace("BACKGROUND_REFERENCE", "BG").replace("DIRECT_PRECEDENT", "DIRECT")
                depth = str(r.get("read_depth") or "").replace("abstract_only", "abs").replace("full_text", "full")
                title = _compact_one_line(r.get("title"), title_chars)
                lines.append(f"- `{r.get('entry_id')}` [{scope}|{depth}] {title}")
            if len(exts) > len(shown_exts):
                lines.append(f"- *（另有 {len(exts) - len(shown_exts)} 张外藏卡片未展开，调 `query_library_catalog(scope='EXTERNAL_R')` 检索）*")

        if not full:
            notice = str(overview.get("trimmed_notice") or "").strip()
            if notice:
                lines.extend(["", f"> {notice}"])
            syn_parents = overview.get("synthesis_parent_core_l3") or []
            if syn_parents:
                lines.extend(["", "## 跨树合体双亲在役 CORE L3"])
                for sp in syn_parents:
                    lines.append(
                        f"- `{sp.get('entry_id')}` (parent=`{sp.get('parent_node_id')}`): "
                        f"{_compact_one_line(sp.get('title'), title_chars)}"
                    )
            return "\n".join(lines)

        # 3) 客观《馆藏生态地图》（完整保留，绝不截断！）
        amap = overview.get("latest_archive_map")
        if isinstance(amap, dict) and str(amap.get("archive_map_md") or "").strip():
            lines.extend([
                "",
                f"## 馆藏生态地图（v{amap.get('revision', 1)} · {amap.get('map_id', '')}）",
                str(amap["archive_map_md"]).strip(),
            ])

        # 4) 典藏突破架 [L3]（在役 CORE + 折叠 SUPERSEDED 计数）
        core_l3 = overview.get("core_l3_catalog") or []
        sup_cnt = int(overview.get("superseded_folded_count") or 0)
        shown_l3 = core_l3 if l3_cap is None else core_l3[:l3_cap]
        lines.extend(["", f"## 典藏突破架 [L3]（在役 CORE {len(core_l3)} 篇 · 已折叠 SUPERSEDED {sup_cnt} 篇）"])
        if shown_l3:
            for c in shown_l3:
                tags = [
                    str(c.get("l3_entry_kind") or "L3"),
                    "FULL" if c.get("goal_coverage") == "FULL_GOAL" else "PARTIAL",
                    str(c.get("author_family_id") or "-"),
                    f"v{int(c.get('verified_spec_revision') or 0)}",
                ]
                if c.get("overall_score") is not None:
                    tags.append(f"{float(c['overall_score']):.2f}")
                if c.get("has_capsule_api"):
                    tags.append("API")
                title = _compact_one_line(c.get("title"), title_chars)
                lines.append(f"- `{c.get('entry_id')}` [{'|'.join(tags)}] {title}")
            if len(core_l3) > len(shown_l3):
                lines.append(f"- *（另有 {len(core_l3) - len(shown_l3)} 篇 CORE L3，调 `query_library_catalog(scope='INTERNAL_L3')` 查阅）*")
        else:
            lines.append("- *（暂无在役 CORE L3）*")

        # 5) 跨树反例架 [L2]
        l2s = overview.get("l2_counterexample_catalog") or []
        shown_l2 = l2s if l2_cap is None else l2s[:l2_cap]
        if shown_l2:
            lines.extend(["", f"## 跨树反例架 [L2]（展示 {len(shown_l2)}/{len(l2s)}）"])
            for item in shown_l2:
                cat = str(item.get("l2_category") or "REFUTED")
                title = _compact_one_line(item.get("title"), title_chars)
                lines.append(f"- `{item.get('entry_id')}` [{cat}] {title}")
            if len(l2s) > len(shown_l2):
                lines.append(f"- *（另有 {len(l2s) - len(shown_l2)} 条反例，调 `query_library_catalog(scope='INTERNAL_L2')` 查阅）*")

        # 6) 开放承重缺口 & 最新裁定摘要
        gaps = overview.get("open_lemma_gaps") or []
        if gaps:
            lines.extend(["", f"## 开放承重缺口（OPEN Bounties · {len(gaps)} 条）"])
            for g in gaps:
                fam = str(g.get("blocked_family_id") or "ANY")
                lines.append(f"- `{g.get('gap_id')}` ({fam}): {_compact_one_line(g.get('formal_statement_md'), 120)}")
        ruling = str(overview.get("latest_ruling_summary_md") or "").strip()
        if ruling:
            lines.extend(["", "## 最新裁定摘要", ruling])
        return "\n".join(lines)

    # 3 档严格有界渲染：绝不截断 question_goal_md 与 archive_map_md，仅在极端超量时温和收敛目录行长/条数
    plans = (
        (None, None, None, 65, 88),
        (12, 10, 10, 52, 68),
        (10, 6, 6, 40, 52),
    )
    md = ""
    size = 0
    for l3_c, l2_c, ext_c, inst_ch, tit_ch in plans:
        md = _build(l3_cap=l3_c, l2_cap=l2_c, ext_cap=ext_c, inst_chars=inst_ch, title_chars=tit_ch)
        size = len(md.encode("utf-8"))
        if size <= max_bytes:
            return md, size
    return md, size
