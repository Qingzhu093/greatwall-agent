"""类 `git status` 分层工作台清洁清单（`summarize_worktree_inventory`）。

跨学科通用、无后缀黑名单：自动折叠官方只读 `inputs/`、上游克隆仓库、运行时缓存与大批量运行产物目录（>25 文件），
源码/论文/核心配置优先排序，总输出稳控在 < 4 KB。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
from pathlib import Path
from typing import Any

from .local_git_ops import get_local_git_status_summary

_OMITTABLE_DATA_EXTS = frozenset(
    {
        ".log",
        ".csv",
        ".tsv",
        ".json",
        ".jsonl",
        ".npy",
        ".npz",
        ".pkl",
        ".pickle",
        ".pt",
        ".pth",
        ".ckpt",
        ".bin",
        ".dat",
        ".h5",
        ".hdf5",
        ".parquet",
        ".arrow",
        ".feather",
        ".tar",
        ".gz",
        ".zip",
        ".zst",
        ".zstd",
    }
)

_EXTERNAL_DIR_ROLES: dict[str, tuple[str, str]] = {
    "inputs": ("official_readonly_inputs", "系统自带官方只读输入，Push 时自动排除"),
    ".greatwall_donors": (
        "cloned_ancestor_repos",
        "上游微仓库远端已有永久归档；仅当本代在此目录内原地改出了新成果时才需精准指定改动文件",
    ),
    ".greatwall_library": ("cloned_library_entries", "中央馆藏远端已有永久归档，勿重复打包"),
    ".greatwall_trace": ("exported_session_trace", "宿主导出的探索者只读轨迹抽屉，供伴随按需查阅，Push 时自动排除"),
    ".greatwall_lineage": ("projected_lineage_trees", "系统投影的完整演化树图只读目录，Push 时自动排除"),
}

_RUNTIME_CACHE_DIRS = frozenset(
    {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".venv",
        "venv",
        "node_modules",
        ".ipynb_checkpoints",
    }
)


def _file_sha256_fast(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _build_parent_hash_index(parent_root: Path | None) -> dict[str, str]:
    """构建父快照内容 SHA-256 -> 相对路径索引，用于零硬门禁识别跨路径未改原样拷贝。"""
    if parent_root is None or not parent_root.is_dir():
        return {}
    index: dict[str, str] = {}
    for root, dirs, files in os.walk(parent_root):
        dirs[:] = [d for d in dirs if d.lower() not in _RUNTIME_CACHE_DIRS]
        for fname in sorted(files):
            if fname in ("README.md", "OMITTED_LARGE_DATA.md") or fname.endswith(".pyc"):
                continue
            fp = Path(root) / fname
            try:
                if fp.stat().st_size <= 0:
                    continue
            except OSError:
                continue
            digest = _file_sha256_fast(fp)
            if digest and digest not in index:
                index[digest] = fp.relative_to(parent_root).as_posix()
    return index


def _classify_delta(
    fp: Path,
    rel_posix: str,
    parent_root: Path | None,
    parent_hash_index: dict[str, str] | None = None,
) -> str | None:
    if parent_root is None:
        return None
    pf = parent_root / rel_posix
    if pf.is_file():
        try:
            if pf.stat().st_size != fp.stat().st_size:
                return "MODIFIED"
        except OSError:
            return "MODIFIED"
        return "UNCHANGED" if _file_sha256_fast(fp) == _file_sha256_fast(pf) else "MODIFIED"
    if parent_hash_index:
        try:
            if fp.stat().st_size > 0:
                digest = _file_sha256_fast(fp)
                matched_parent = parent_hash_index.get(digest)
                if matched_parent:
                    return f"UNCHANGED_COPY_OF:{matched_parent}"
        except OSError:
            pass
    return "NEW"


def summarize_worktree_inventory(
    worktree_abs_path: str | Path,
    *,
    parent_snapshot_abs_path: str | Path | None = None,
    max_entries_per_dir: int = 25,
    max_top_files: int = 40,
    max_subdirs: int = 30,
    max_bytes: int = 4000,
) -> dict[str, Any]:
    """生成类 `git status` 的分层工作台清洁清单（含父子 SHA-256 [NEW/MODIFIED/UNCHANGED] 增量标注与本地 git status，稳控 < 4 KB）。"""
    wt = Path(os.path.realpath(str(worktree_abs_path or "")))
    if not wt.is_dir():
        return {
            "authored_top_level_files": [],
            "authored_subdirs": [],
            "external_and_system_dirs": [],
        }
    parent_root: Path | None = None
    if parent_snapshot_abs_path:
        cand_p = Path(os.path.realpath(str(parent_snapshot_abs_path)))
        if cand_p.is_dir():
            parent_root = cand_p
    parent_hash_index = _build_parent_hash_index(parent_root)

    top_files: list[tuple[int, str, int]] = []
    authored_subdirs: list[dict[str, Any]] = []
    external_dirs: list[dict[str, Any]] = []

    try:
        entries = sorted(wt.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        entries = []

    for child in entries:
        name = child.name
        low = name.lower()
        if child.is_file():
            if child.suffix.lower() == ".pyc" or low == ".gitignore":
                continue
            try:
                sz = child.stat().st_size
            except OSError:
                sz = 0
            is_data = 1 if child.suffix.lower() in _OMITTABLE_DATA_EXTS else 0
            top_files.append((is_data, name, sz))
            continue

        if not child.is_dir():
            continue

        if low in _EXTERNAL_DIR_ROLES:
            role_name, note = _EXTERNAL_DIR_ROLES[low]
            if low in (".greatwall_donors", ".greatwall_library"):
                try:
                    sub_names = sorted(d.name for d in child.iterdir() if d.is_dir())[:20]
                except OSError:
                    sub_names = []
                external_dirs.append({"dir": name, "role": role_name, "subdirs": sub_names, "note": note})
            else:
                fcnt = sum(len(fs) for _r, _ds, fs in os.walk(child))
                external_dirs.append({"dir": name, "role": role_name, "file_count": fcnt, "note": note})
            continue

        if low in _RUNTIME_CACHE_DIRS:
            fcnt = sum(len(fs) for _r, _ds, fs in os.walk(child))
            external_dirs.append(
                {"dir": name, "role": "runtime_cache", "file_count": fcnt, "note": "运行时缓存目录，Push 时自动跳过"}
            )
            continue

        file_items: list[tuple[int, str, int]] = []
        ext_counts: dict[str, int] = {}
        total_bytes = 0
        for root, dirs, files in os.walk(child):
            dirs[:] = [d for d in dirs if d.lower() not in _RUNTIME_CACHE_DIRS]
            for fname in files:
                if fname.endswith(".pyc"):
                    continue
                fp = Path(root) / fname
                try:
                    sz = fp.stat().st_size
                except OSError:
                    sz = 0
                rel_p = fp.relative_to(wt).as_posix()
                ext = fp.suffix.lower() or "(no_ext)"
                ext_counts[ext] = ext_counts.get(ext, 0) + 1
                total_bytes += sz
                is_data = 1 if fp.suffix.lower() in _OMITTABLE_DATA_EXTS else 0
                file_items.append((is_data, rel_p, sz))

        file_items.sort(key=lambda it: (it[0], it[1]))
        fcnt = len(file_items)
        if fcnt > max_entries_per_dir:
            top_exts = dict(sorted(ext_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:6])
            authored_subdirs.append(
                {
                    "dir": name,
                    "file_count": fcnt,
                    "total_bytes": total_bytes,
                    "collapsed": True,
                    "top_exts": top_exts,
                    "sample_files": [rel for _, rel, _ in file_items[:6]],
                    "hint": f"大批量产物目录（{fcnt} 个文件）；通常无需整包 Push，若含关键汇总表请仅精准指定单个汇总文件路径",
                }
            )
        else:
            files_entry = []
            for _, rel, sz in file_items:
                item_obj: dict[str, Any] = {"rel_path": rel, "bytes": sz}
                dtag = _classify_delta(wt / rel, rel, parent_root, parent_hash_index)
                if dtag:
                    item_obj["delta"] = dtag
                files_entry.append(item_obj)
            authored_subdirs.append(
                {
                    "dir": name,
                    "file_count": fcnt,
                    "total_bytes": total_bytes,
                    "collapsed": False,
                    "files": files_entry,
                }
            )

    top_files.sort(key=lambda it: (it[0], it[1]))
    top_entries: list[dict[str, Any]] = []
    for _, rel, sz in top_files[:max_top_files]:
        item_obj = {"rel_path": rel, "bytes": sz}
        dtag = _classify_delta(wt / rel, rel, parent_root, parent_hash_index)
        if dtag:
            item_obj["delta"] = dtag
        top_entries.append(item_obj)
    res: dict[str, Any] = {
        "authored_top_level_files": top_entries,
        "authored_subdirs": authored_subdirs[:max_subdirs],
        "external_and_system_dirs": external_dirs,
    }
    git_lines = get_local_git_status_summary(wt, max_lines=12)
    if git_lines:
        res["git_status_short"] = git_lines
    if len(top_files) > max_top_files:
        res["omitted_top_level_files_count"] = len(top_files) - max_top_files
    if len(authored_subdirs) > max_subdirs:
        res["omitted_subdirs_count"] = len(authored_subdirs) - max_subdirs

    # 总 UTF-8 字节预算硬护栏（默认 < 4 KB）：逐级优雅折叠而非截断 JSON
    def _size(obj: dict[str, Any]) -> int:
        return len(json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    if _size(res) > max_bytes and "git_status_short" in res:
        res["git_status_short"] = res["git_status_short"][:5]
        if _size(res) > max_bytes:
            res.pop("git_status_short", None)
    if _size(res) > max_bytes:
        # 1 级：按文件数从大到小折叠展开的子目录（保留 sample_files 前 3 个）
        for sd in sorted(res["authored_subdirs"], key=lambda x: -int(x.get("file_count") or 0)):
            if _size(res) <= max_bytes:
                break
            if not sd.get("collapsed") and isinstance(sd.get("files"), list):
                files_list = sd.pop("files")
                sd["collapsed"] = True
                sd["sample_files"] = [str(f.get("rel_path") or "") for f in files_list[:3]]
                sd["hint"] = f"已按 <4KB 预算折叠（共 {sd.get('file_count', len(files_list))} 个文件），如需细看请定向 glob 该子目录"
    if _size(res) > max_bytes and len(res["authored_top_level_files"]) > 12:
        omitted = len(res["authored_top_level_files"]) - 12
        res["authored_top_level_files"] = res["authored_top_level_files"][:12]
        res["omitted_top_level_files_count"] = int(res.get("omitted_top_level_files_count") or 0) + omitted
    if _size(res) > max_bytes and len(res["authored_subdirs"]) > 10:
        omitted_sd = len(res["authored_subdirs"]) - 10
        res["authored_subdirs"] = res["authored_subdirs"][:10]
        res["omitted_subdirs_count"] = int(res.get("omitted_subdirs_count") or 0) + omitted_sd
    if _size(res) > max_bytes:
        # 3 级：收紧已折叠子目录的 sample_files 与提示文案，确保极端长路径仍严格 <= max_bytes
        for sd in res["authored_subdirs"]:
            if _size(res) <= max_bytes:
                break
            if isinstance(sd.get("sample_files"), list) and len(sd["sample_files"]) > 1:
                sd["sample_files"] = sd["sample_files"][:1]
            if sd.get("hint"):
                sd["hint"] = "按预算折叠"
        while _size(res) > max_bytes and len(res["authored_subdirs"]) > 3:
            res["authored_subdirs"].pop()
            res["omitted_subdirs_count"] = int(res.get("omitted_subdirs_count") or 0) + 1
    return res


_POST_SEAL_GC_DIRS = (
    "runs",
    "runs_tmp",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".greatwall_trace",
    ".greatwall_donors",
    ".greatwall_library",
)


def _gc_force_remove_tree(target_dir: Path) -> None:
    if not target_dir.exists():
        return

    def _onexc(func: Any, path_str: str, _exc: Any) -> None:
        try:
            os.chmod(path_str, stat.S_IWRITE | stat.S_IREAD)
            func(path_str)
        except OSError:
            pass

    shutil.rmtree(target_dir, onexc=_onexc)


def cleanup_worktree_post_seal(worktree_abs_path: str | Path) -> dict[str, Any]:
    """封存后安全瘦身 GC：清理重型中间产物与可重建抽屉，完整保留核心源码、论文与零体积硬链接 inputs/ 供参会伴随秒查。"""
    wt = Path(os.path.realpath(str(worktree_abs_path or "")))
    if not wt.is_dir():
        return {"cleaned_dirs": [], "removed_pycache_count": 0}
    cleaned_dirs: list[str] = []
    for dname in _POST_SEAL_GC_DIRS:
        target = wt / dname
        if target.is_dir():
            try:
                _gc_force_remove_tree(target)
                cleaned_dirs.append(dname)
            except OSError:
                pass
    legacy_probes = wt / "tools" / "shared_probes"
    if legacy_probes.is_dir():
        try:
            _gc_force_remove_tree(legacy_probes)
            cleaned_dirs.append("tools/shared_probes")
        except OSError:
            pass
    removed_pycache = 0
    for root, dirs, files in os.walk(wt):
        if "inputs" in Path(root).relative_to(wt).parts:
            dirs[:] = []
            continue
        for d in list(dirs):
            if d == "__pycache__":
                try:
                    _gc_force_remove_tree(Path(root) / d)
                    removed_pycache += 1
                except OSError:
                    pass
                dirs.remove(d)
        for fname in files:
            if fname.endswith(".pyc") or fname.endswith(".pyo"):
                try:
                    (Path(root) / fname).unlink()
                except OSError:
                    pass
    return {"cleaned_dirs": cleaned_dirs, "removed_pycache_count": removed_pycache}
