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
from .blind_sanitize import (
    BLIND_DOC_SANITIZE_EXTS as _TEXT_SANITIZE_EXTS,
    BLIND_STRUCTURED_SANITIZE_EXTS as _STRUCTURED_SANITIZE_EXTS,
    _SENSITIVE_COMMENT_RE as _SENSITIVE_ID_RE,
    collect_db_sensitive_ids,
    sanitize_blind_str,
    sanitize_blind_structured_text,
)
from .subproblem_locks import get_subproblem_active_spec_revision
from .workspace_sync import (
    _force_remove_tree,
    copy_tree_clean,
    safe_resolve_in_worktree,
)
_PAPER_MD_MAX_CHARS = 120_000
_PAPER_MD_MAX_BYTES = 1024 * 1024
_APPENDIX_MAX_FILE_BYTES = 2 * 1024 * 1024
_APPENDIX_MAX_TOTAL_BYTES = 4 * 1024 * 1024
_APPENDIX_MAX_FILES = 64
_AUTO_OMIT_LARGE_DATA_EXTS = frozenset({
    ".json", ".jsonl", ".csv", ".tsv", ".log", ".out", ".err", ".ndjson",
    ".npz", ".npy", ".parquet", ".h5", ".hdf5", ".pkl", ".pt", ".pth", ".bin",
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z",
})
_SUPPORTING_TEXT_EXTS = frozenset({".json", ".csv", ".tsv", ".txt", ".md", ".yaml", ".yml"})
_SUPPORTING_IMAGE_EXTS = frozenset({".png", ".svg", ".pdf", ".jpg", ".jpeg", ".webp"})
_SUPPORTING_LOG_EXTS = frozenset({".log", ".out", ".err", ".ndjson", ".jsonl"})
# v0.4：supporting/ 总配额放宽至 10 MB 与 64 个文件（不再按文本/图片分账）
_SUPPORTING_MAX_TOTAL_BYTES = 10 * 1024 * 1024
_SUPPORTING_MAX_FILES = 64
_SUPPORTING_RAW_LOG_THRESHOLD = 1 * 1024 * 1024
_CAPSULE_API_SOFT_CHARS = 4000
_CAPSULE_API_MAX_CHARS = 6000
_VERIFICATION_MAX_TOTAL_BYTES = 64 * 1024
_VERIFICATION_SKIP_DIRS = frozenset({"runs_tmp", "__pycache__"})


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
        raise FailClosedError(ERR_INVALID_INPUT, f"{clean_rel}/paper.md 体积超过 1 MB 上限（实际 {len(raw_bytes)} 字节）")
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

    # v0.4.2-alpha.2：CAPSULE_API.md 永不卡死只读交班（<=6000 原样入包，>6000 自动截断前 5940 字附注记）
    capsule_api_md = ""
    capsule_api_truncated = False
    api_fp = pdir / "CAPSULE_API.md"
    if api_fp.is_file():
        capsule_api_md = api_fp.read_bytes().decode("utf-8", errors="replace").strip()
        if len(capsule_api_md) > _CAPSULE_API_MAX_CHARS:
            orig_len = len(capsule_api_md)
            capsule_api_md = capsule_api_md[:5940] + f"\n\n[注：原 CAPSULE_API.md 共 {orig_len} 字，超 6000 字已自动截断]"
            capsule_api_truncated = True

    appendix_files: list[str] = []
    omitted_large_data_files: list[dict[str, Any]] = []
    has_py_appendix = False
    app_dir = pdir / "appendix"
    if app_dir.is_dir():
        app_total = 0
        for fp in sorted(app_dir.rglob("*")):
            if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix.lower() == ".pyc":
                continue
            ext = fp.suffix.lower()
            if ext == ".py":
                has_py_appendix = True
            sz = fp.stat().st_size
            rel_posix = fp.relative_to(pdir).as_posix()
            # 超大或超数量上限的纯数据/日志文件安全省略并记录清晰位置指引（零哈希、不掐死只读交班，与盲审沙箱口径 100% 一致）
            if ext in _AUTO_OMIT_LARGE_DATA_EXTS and (
                sz > _APPENDIX_MAX_FILE_BYTES
                or app_total + sz > _APPENDIX_MAX_TOTAL_BYTES
                or len(appendix_files) >= _APPENDIX_MAX_FILES
            ):
                reason = (
                    "exceeds_appendix_file_limit_2MB"
                    if sz > _APPENDIX_MAX_FILE_BYTES
                    else ("exceeds_appendix_total_limit_4MB" if app_total + sz > _APPENDIX_MAX_TOTAL_BYTES else f"exceeds_appendix_file_count_limit_{_APPENDIX_MAX_FILES}")
                )
                omitted_large_data_files.append(
                    {
                        "rel_path": rel_posix,
                        "size_bytes": sz,
                        "reason": reason,
                        "source_location": "保留在源节点归档快照（retained_snapshot_abs_path）同相对路径下",
                    }
                )
                continue
            if sz > _APPENDIX_MAX_FILE_BYTES:
                raise FailClosedError(ERR_INVALID_INPUT, f"appendix 附件 {fp.name} 超过 2 MB 上限")
            if app_total + sz > _APPENDIX_MAX_TOTAL_BYTES:
                raise FailClosedError(ERR_INVALID_INPUT, "appendix/ 目录总计超过 4 MB 上限")
            app_total += sz
            appendix_files.append(rel_posix)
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
            rel_posix = fp.relative_to(pdir).as_posix()
            if ext in _AUTO_OMIT_LARGE_DATA_EXTS and (
                sz > _APPENDIX_MAX_FILE_BYTES
                or sup_total + sz > _SUPPORTING_MAX_TOTAL_BYTES
                or seen_total >= _SUPPORTING_MAX_FILES
            ):
                reason = (
                    "exceeds_supporting_file_limit_2MB"
                    if sz > _APPENDIX_MAX_FILE_BYTES
                    else ("exceeds_supporting_total_limit_10MB" if sup_total + sz > _SUPPORTING_MAX_TOTAL_BYTES else f"exceeds_supporting_file_count_limit_{_SUPPORTING_MAX_FILES}")
                )
                omitted_large_data_files.append(
                    {
                        "rel_path": rel_posix,
                        "size_bytes": sz,
                        "reason": reason,
                        "source_location": "保留在源节点归档快照（retained_snapshot_abs_path）同相对路径下",
                    }
                )
                continue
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
            if in_raw_logs_dir or ext in _SUPPORTING_LOG_EXTS or sz >= _SUPPORTING_RAW_LOG_THRESHOLD:
                raw_log_files.append(rel_posix)
            else:
                supporting_files.append(rel_posix)

    return {
        "manuscript_dir_rel_path": clean_rel,
        "paper_md": paper_text,
        "paper_md_sha256": paper_sha,
        "capsule_api_md": capsule_api_md,
        "capsule_api_truncated": capsule_api_truncated,
        "has_py_appendix": has_py_appendix,
        "appendix_rel_paths": appendix_files,
        "supporting_rel_paths": [*supporting_files, *raw_log_files],
        "raw_log_rel_paths": raw_log_files,
        "omitted_large_data_files": omitted_large_data_files,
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

    sensitive_ids = collect_db_sensitive_ids(conn)
    # 1. 写入脱敏 paper.md
    paper_body = sanitize_blind_str(body_proof_or_code_md or "", extra_ids=sensitive_ids)
    paper_header = (
        f"# {sanitize_blind_str(title, extra_ids=sensitive_ids)}\n\n"
        f"- **Entry ID**: `{entry_id}`\n"
        f"- **Question**: `{review_row['question_id']}`\n"
        f"- **Exact Verified Scope**: {sanitize_blind_str(exact_verified_scope_md or '（见正文）', extra_ids=sensitive_ids)}\n\n"
        f"## Abstract\n\n{sanitize_blind_str(abstract_md, extra_ids=sensitive_ids)}\n\n"
        f"## Body / Proof / Method\n\n{paper_body}\n"
    )
    (capsule_dir / "paper.md").write_text(paper_header, encoding="utf-8")

    # 2. 从审稿快照拷贝脱敏 appendix/ 与 supporting/
    snap_path_str = str(review_row["artifact_snapshot_abs_path"] or "").strip() if "artifact_snapshot_abs_path" in review_row.keys() else ""
    paper_dir_rel = str(review_row["manuscript_dir_rel_path"] or "").strip() if "manuscript_dir_rel_path" in review_row.keys() else ""
    snap_root = Path(snap_path_str) if (snap_path_str and Path(snap_path_str).is_dir()) else None

    omitted_in_capsule: list[dict[str, Any]] = []

    def _copy_sanitized_sub(
        src_sub: Path,
        dst_sub: Path,
        *,
        max_bytes: int,
        max_files: int,
        auto_route_raw_logs: bool = False,
        rel_prefix: str = "",
        skip_dirs: frozenset[str] = frozenset(),
        skip_exts: frozenset[str] = frozenset(),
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
            rel = fp.relative_to(src_sub)
            if skip_dirs and any(part in skip_dirs for part in rel.parts[:-1]):
                continue
            if skip_exts and fp.suffix.lower() in skip_exts:
                continue
            sz = fp.stat().st_size
            rel_key = f"{rel_prefix.rstrip('/')}/{rel.as_posix()}" if rel_prefix else rel.as_posix()
            if fp.suffix.lower() in _AUTO_OMIT_LARGE_DATA_EXTS and (sz > _APPENDIX_MAX_FILE_BYTES or total + sz > max_bytes):
                omitted_in_capsule.append(
                    {
                        "rel_path": rel_key,
                        "size_bytes": sz,
                        "reason": "exceeds_appendix_file_limit_2MB" if sz > _APPENDIX_MAX_FILE_BYTES else "exceeds_capsule_dir_limit",
                        "source_location": "保留在源节点归档快照（retained_snapshot_abs_path）同相对路径下",
                    }
                )
                continue
            if count >= max_files:
                break
            if total + sz > max_bytes:
                continue
            if fp.name == "README.txt" and dst_sub.name == "verification":
                continue
            in_raw_logs = len(rel.parts) >= 2 and rel.parts[0] == "raw_logs"
            if auto_route_raw_logs and not in_raw_logs and (fp.suffix.lower() in _SUPPORTING_LOG_EXTS or sz >= _SUPPORTING_RAW_LOG_THRESHOLD):
                out_fp = dst_sub / "raw_logs" / rel
            else:
                out_fp = dst_sub / rel
            out_fp.parent.mkdir(parents=True, exist_ok=True)
            # 可执行代码与校验文件 100% 原样二进制拷贝；叙述文档（.md/.txt）与结构化数据（.json/.yaml/.csv）做精准系统 ID 脱敏
            ext_l = fp.suffix.lower()
            if ext_l in _TEXT_SANITIZE_EXTS and not fp.name.lower().endswith(".sha256"):
                txt = sanitize_blind_str(fp.read_text(encoding="utf-8", errors="replace"), extra_ids=sensitive_ids)
                out_fp.write_text(txt, encoding="utf-8")
            elif ext_l in _STRUCTURED_SANITIZE_EXTS and not fp.name.lower().endswith(".sha256"):
                txt, _ = sanitize_blind_structured_text(
                    fp.read_text(encoding="utf-8", errors="replace"), ext_l, extra_ids=sensitive_ids
                )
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
                api_txt = sanitize_blind_str(
                    api_in_snap.read_text(encoding="utf-8", errors="replace"), extra_ids=sensitive_ids
                )[:_CAPSULE_API_MAX_CHARS]
                (capsule_dir / "CAPSULE_API.md").write_text(api_txt, encoding="utf-8")
            _copy_sanitized_sub(
                pdir_in_snap / "appendix",
                capsule_dir / "appendix",
                max_bytes=_APPENDIX_MAX_TOTAL_BYTES,
                max_files=_APPENDIX_MAX_FILES,
                rel_prefix="appendix",
            )
            _copy_sanitized_sub(
                pdir_in_snap / "supporting",
                capsule_dir / "supporting",
                max_bytes=_SUPPORTING_MAX_TOTAL_BYTES,
                max_files=_SUPPORTING_MAX_FILES,
                auto_route_raw_logs=True,
                rel_prefix="supporting",
            )
            # v0.4.3-alpha.7：与盲审沙箱同构镜像——同步收纳快照中同级 deliverables/code、deliverables/logs、dev 等代码与日志目录
            for sibling_rel, dst_sub_dir, is_log_dir in (
                ("deliverables/code", capsule_dir / "appendix" / "deliverables" / "code", False),
                ("deliverables/logs", capsule_dir / "supporting" / "deliverables" / "logs", True),
                ("dev", capsule_dir / "appendix" / "dev", False),
            ):
                sib_src = snap_root / sibling_rel
                if sib_src.is_dir() and not dst_sub_dir.exists():
                    _copy_sanitized_sub(
                        sib_src,
                        dst_sub_dir,
                        max_bytes=_SUPPORTING_MAX_TOTAL_BYTES if is_log_dir else _APPENDIX_MAX_TOTAL_BYTES,
                        max_files=_SUPPORTING_MAX_FILES if is_log_dir else _APPENDIX_MAX_FILES,
                        auto_route_raw_logs=is_log_dir,
                        rel_prefix=sibling_rel,
                    )
        else:
            # 兜底收集旧式投稿的入口脚本与 tools/、runs/
            _copy_sanitized_sub(snap_root / "tools", capsule_dir / "appendix" / "tools", max_bytes=_APPENDIX_MAX_TOTAL_BYTES, max_files=_APPENDIX_MAX_FILES)
            art_rel = str(review_row["artifact_rel_path"] or "").strip() if "artifact_rel_path" in review_row.keys() else ""
            if art_rel and (snap_root / art_rel).is_file():
                dst_art = capsule_dir / "appendix" / Path(art_rel).name
                dst_art.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(snap_root / art_rel, dst_art)
            _copy_sanitized_sub(
                snap_root / "runs",
                capsule_dir / "supporting" / "raw_logs" / "runs",
                max_bytes=_SUPPORTING_MAX_TOTAL_BYTES,
                max_files=_SUPPORTING_MAX_FILES,
            )

    # 3. 收集盲审官在 reviewer_scratch/ 留存的独立复验脚本（跳过 runs_tmp/__pycache__/*.jsonl，可选 <=64 KB）
    sb_root = Path(str(sandbox_dir)) if sandbox_dir else (paths["blind_sandboxes_dir"] / f"blind_sandbox_{review_row['review_id']}")
    scratch_dir = sb_root / "reviewer_scratch"
    if scratch_dir.is_dir():
        _copy_sanitized_sub(
            scratch_dir,
            capsule_dir / "verification",
            max_bytes=_VERIFICATION_MAX_TOTAL_BYTES,
            max_files=16,
            skip_dirs=_VERIFICATION_SKIP_DIRS,
            skip_exts=frozenset({".jsonl"}),
        )

    # 4. 生成公开审稿附页 PEER_REVIEW.md（优先读取新 Stage 2 盲化红队验真账本 stage2_ledger_json）
    verify_items: list[Any] = []
    try:
        raw_s2 = (review_row["stage2_ledger_json"] if "stage2_ledger_json" in review_row.keys() else None) or review_row["stage1_ledger_json"] or "[]"
        parsed_led = json.loads(raw_s2)
        if isinstance(parsed_led, dict):
            if isinstance(parsed_led.get("ledger_items"), list):
                verify_items = parsed_led["ledger_items"]
            elif isinstance(parsed_led.get("claims_to_verify"), list):
                verify_items = parsed_led["claims_to_verify"]
        elif isinstance(parsed_led, list):
            verify_items = parsed_led
    except Exception:
        verify_items = []
    ledger_lines = []
    for idx, it in enumerate(verify_items, 1):
        if isinstance(it, dict):
            claim_txt = str(it.get("claim") or it.get("statement_md") or "").strip()
            verdict_txt = str(it.get("verdict") or ("VERIFIED" if it.get("is_verified") else "UNVERIFIED")).strip()
            ev_txt = str(it.get("evidence_location_and_quote") or it.get("falsification_check_md") or "").strip()
            chk_txt = str(it.get("sandbox_check_cmd_or_note") or it.get("check_note") or "").strip() or "N/A"
            ledger_lines.append(
                f"{idx}. [{verdict_txt}] {claim_txt}\n"
                f"   - Evidence: {ev_txt}\n"
                f"   - Check: {chk_txt}"
            )
    ledger_md = sanitize_blind_str("\n".join(ledger_lines), extra_ids=sensitive_ids) if ledger_lines else "（无条目）"
    peer_review_md = (
        f"# Peer Review Report — {entry_id}\n\n"
        f"- **Review ID**: `{review_row['review_id']}`\n"
        f"- **Scores**: Rigor={rigor_score}, Novelty={novelty_score}, Significance={significance_score}, Overall={overall_score}\n"
        f"- **Verified At**: `{utc_now_iso()}`\n\n"
        f"## Reviewer Comment\n\n{sanitize_blind_str(reviewer_comment_md or '（无额外附页评语）', extra_ids=sensitive_ids)}\n\n"
        f"## Blind Verification Evidence Ledger\n\n{ledger_md}\n"
    )
    (capsule_dir / "PEER_REVIEW.md").write_text(peer_review_md, encoding="utf-8")

    # 5. 生成全文件清单元数据 capsule_manifest.json（含清晰 omitted_large_data_files 位置指引，零冗余哈希指针）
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
        "schema_version": "0.4.3",
        "entry_id": str(entry_id),
        "review_id": str(review_row["review_id"]),
        "question_id": str(review_row["question_id"]),
        "frozen_at": utc_now_iso(),
        "file_count": len(files_manifest),
        "files": files_manifest,
        "omitted_large_data_files": omitted_in_capsule,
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


def extract_markdown_toc(md_text: str, max_items: int = 24) -> list[str]:
    """提取 Markdown 文档的章节标题大纲（# / ## / ###），供 Pull 回执轻索引展示。"""
    toc: list[str] = []
    in_code = False
    for raw in str(md_text or "").splitlines():
        s = raw.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if s.startswith("#"):
            hashes = len(s) - len(s.lstrip("#"))
            if 1 <= hashes <= 3:
                title = s.lstrip("#").strip()
                if title:
                    toc.append(f"{'#' * hashes} {title[:96]}")
                    if len(toc) >= max_items:
                        break
    return toc


def _safe_entry_dirname(entry_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(entry_id or "").strip()) or "entry"


def _copy_sanitized_capsule_dir(
    src_dir: Path,
    dst_dir: Path,
    *,
    sensitive_ids: tuple[str, ...] = (),
) -> list[str]:
    """为 Stage 2 盲审将 L3 胶囊经单一真源脱敏后只读落盘（代码文件 100% 原样二进制拷贝，仅叙述文档脱敏）。"""
    dst_dir.mkdir(parents=True, exist_ok=True)
    rel_files: list[str] = []
    for fp in sorted(src_dir.rglob("*")):
        if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix.lower() == ".pyc":
            continue
        rel = fp.relative_to(src_dir)
        out_fp = dst_dir / rel
        out_fp.parent.mkdir(parents=True, exist_ok=True)
        if fp.suffix.lower() in _TEXT_SANITIZE_EXTS and not fp.name.lower().endswith(".sha256"):
            raw = fp.read_text(encoding="utf-8", errors="replace")
            out_fp.write_text(sanitize_blind_str(raw, extra_ids=sensitive_ids), encoding="utf-8")
        elif fp.suffix.lower() in _STRUCTURED_SANITIZE_EXTS and not fp.name.lower().endswith(".sha256"):
            raw = fp.read_text(encoding="utf-8", errors="replace")
            cleaned, _ = sanitize_blind_structured_text(raw, fp.suffix.lower(), extra_ids=sensitive_ids)
            out_fp.write_text(cleaned, encoding="utf-8")
        else:
            shutil.copy2(fp, out_fp)
        rel_files.append(rel.as_posix())
    _chmod_readonly_tree(dst_dir)
    return rel_files


def materialize_library_entry_to_sandbox(
    *,
    sandbox_abs_path: str,
    entry_id: str,
    doc_md: str = "",
    capsule_dir_abs_path: str = "",
    blind_sanitized: bool = False,
    readonly: bool = False,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """将馆藏条目（L3 胶囊 / L2 / SURVEY / R### / INST）独立拷贝（Copy）至沙箱 `.greatwall_library/<id>/`。

    - 探索者 / 配对期伴随（readonly=False）：独立拷贝且本地完全可写可改，绝不影响中央不可变原件；
    - 研讨会主席 / 参会态伴随（readonly=True, blind_sanitized=False）：无脱敏全院只读副本；
    - Stage 2 盲审（blind_sanitized=True）：经统一脱敏清洗后落盘只读副本。
    """
    sb = Path(os.path.realpath(str(sandbox_abs_path or "")))
    if not sb.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"目标沙箱目录不存在: {sandbox_abs_path!r}")
    eff_readonly = bool(blind_sanitized or readonly)
    safe_dir = _safe_entry_dirname(entry_id)
    lib_root = sb / ".greatwall_library"
    # 若原工作树目录在封存时被设为只读，先确保其顶层可创建 `.greatwall_library` 挂载抽屉
    for p_dir in (sb, lib_root):
        if p_dir.exists():
            try:
                os.chmod(p_dir, 0o755)
            except OSError:
                pass
    dst = lib_root / safe_dir
    if dst.exists():
        _force_remove_tree(dst)
    dst.mkdir(parents=True, exist_ok=True)

    sensitive_ids = collect_db_sensitive_ids(conn) if blind_sanitized else ()
    cdir = Path(os.path.realpath(capsule_dir_abs_path)) if str(capsule_dir_abs_path or "").strip() else None
    has_capsule_dir = bool(cdir is not None and cdir.is_dir())
    if has_capsule_dir and cdir is not None:
        if blind_sanitized:
            _copy_sanitized_capsule_dir(cdir, dst, sensitive_ids=sensitive_ids)
        else:
            copy_tree_clean(cdir, dst, readonly=eff_readonly)

    clean_doc = sanitize_blind_str(doc_md, extra_ids=sensitive_ids) if blind_sanitized else str(doc_md or "")
    toc: list[str] = []
    if clean_doc.strip():
        readme_name = "ENTRY_SUMMARY.md" if (dst / "README.md").is_file() else "README.md"
        readme_fp = dst / readme_name
        readme_fp.write_text(clean_doc.rstrip() + "\n", encoding="utf-8")
        if eff_readonly:
            try:
                os.chmod(readme_fp, 0o444)
            except OSError:
                pass
        toc = extract_markdown_toc(clean_doc)
    elif (dst / "paper.md").is_file():
        try:
            toc = extract_markdown_toc((dst / "paper.md").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            toc = []

    if eff_readonly:
        _chmod_readonly_tree(dst)

    rel_files = sorted(
        f"{p.relative_to(dst).as_posix()} ({p.stat().st_size} B)"
        for p in dst.rglob("*")
        if p.is_file()
    )
    plain_files = sorted(p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file())
    readme_path = dst / "README.md"
    return {
        "entry_id": str(entry_id),
        "mounted_rel_dir": f".greatwall_library/{safe_dir}",
        "mounted_abs_dir": str(dst),
        "readme_abs_path": str(readme_path) if readme_path.is_file() else "",
        "has_capsule_dir": has_capsule_dir,
        "blind_sanitized": bool(blind_sanitized),
        "local_writable": not eff_readonly,
        "file_count": len(plain_files),
        "files": plain_files[:40],
        "files_with_sizes": rel_files[:24],
        "toc": toc,
    }


def mount_capsule_to_worktree(
    capsule_dir_abs_path: str,
    worktree_abs_path: str,
    entry_id: str,
) -> dict[str, Any]:
    """将冻结的中央图书馆 L3 胶囊独立拷贝至探索者工作树 `.greatwall_library/<L3-ID>/`（本地可写，远端原件不可变）。"""
    cdir = Path(os.path.realpath(capsule_dir_abs_path or ""))
    wt = Path(os.path.realpath(worktree_abs_path or ""))
    if not cdir.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"典藏条目 {entry_id!r} 未关联可挂载的物理胶囊目录")
    if not wt.is_dir():
        raise FailClosedError(ERR_NOT_FOUND, f"目标探索者工作树不存在: {worktree_abs_path!r}")
    return materialize_library_entry_to_sandbox(
        sandbox_abs_path=str(wt),
        entry_id=entry_id,
        capsule_dir_abs_path=str(cdir),
        blind_sanitized=False,
    )


from .library_overview_index import (  # noqa: E402, F401
    _active_instrument_roster,
    _core_l3_catalog,
    _external_classics_menu,
    _l2_counterexample_catalog,
    _latest_archive_map,
    _open_bounties,
    build_library_overview,
)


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


def render_library_overview_md(overview: dict[str, Any], *, max_bytes: int = 22000) -> tuple[str, int]:
    """委托 library_survey_view 渲染纯净高信噪比 Markdown 馆藏概览（按学派分组 + 目录直露 API 签名）。"""
    from .library_survey_view import render_library_overview_md_v042

    return render_library_overview_md_v042(overview, max_bytes=max_bytes)
