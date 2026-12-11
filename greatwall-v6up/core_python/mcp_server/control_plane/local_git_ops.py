"""路线 B 黄金轻 Git（单节点无 remote 本地 git init）与跨父代目录级代码 Unified Diff 引擎。

设计原则：
1. 严禁设置任何 remote / 不连接任何中央裸仓库：0 跨派泄密面、0 Windows packed-refs.lock 锁竞争；
2. 节点工作树装配完毕即本地 `git init` + Windows 四件套 + `.gitignore` + 初始基线 commit；
3. `.git` 若被探索者误删损坏或环境缺少 `git`，纯 Python 跨目录 `difflib` 依然无缝兜底，绝不卡死交班！
"""

from __future__ import annotations

import difflib
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .blind_sanitize import sanitize_blind_str

_GIT_BIN: str | None = shutil.which("git")
_GIT_SUBPROC_TIMEOUT_SEC = 10
_BASE_TAG_NAME = "gw-base"

_WORKTREE_GITIGNORE = """# GreatWall 节点本地轻 Git 忽略清单（保留 papers/ 与自写源码）
inputs/
tools/
.greatwall_donors/
.greatwall_library/
.greatwall_trace/
.greatwall_lineage/
.parent_archive/
__pycache__/
*.pyc
*.pyo
.pytest_cache/
.mypy_cache/
.ruff_cache/
.venv/
venv/
node_modules/
runs/
runs_tmp/
*.log
*.tmp
*.npy
*.npz
*.pkl
*.pt
*.pth
*.h5
*.parquet
*.bin
"""

_DIFF_SKIP_DIRS = frozenset(
    {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".venv",
        "venv",
        "node_modules",
        "inputs",
        ".greatwall_donors",
        ".greatwall_library",
        ".greatwall_trace",
        ".greatwall_lineage",
        ".parent_archive",
        "runs",
        "runs_tmp",
        "tools",
        "shared_probes",
    }
)
_DIFF_CODE_EXTS = frozenset(
    {
        ".py",
        ".c",
        ".cpp",
        ".h",
        ".hpp",
        ".rs",
        ".jl",
        ".lean",
        ".sh",
        ".ps1",
        ".yaml",
        ".yml",
        ".toml",
        ".json",
        ".md",
        ".txt",
        ".tex",
    }
)
_MAX_SINGLE_DIFF_FILE_BYTES = 512 * 1024


def _run_git(cwd: Path, args: list[str], *, timeout: int = _GIT_SUBPROC_TIMEOUT_SEC) -> subprocess.CompletedProcess[str] | None:
    git_exe = _GIT_BIN or shutil.which("git")
    if not git_exe or not cwd.is_dir():
        return None
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("LC_ALL", "C")
    kwargs: dict[str, Any] = {
        "cwd": str(cwd),
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        return subprocess.run([git_exe, *args], **kwargs)
    except Exception:
        return None


def _clear_git_readonly_bits(git_dir: Path) -> None:
    """清除 Windows 下 git commit 在 `.git/objects/` 生成的只读属性，防止清理工作树时 `shutil.rmtree` 报 WinError 5。"""
    if os.name != "nt" or not git_dir.is_dir():
        return
    obj_dir = git_dir / "objects"
    if not obj_dir.is_dir():
        return
    for root, _dirs, files in os.walk(obj_dir):
        for fname in files:
            try:
                os.chmod(os.path.join(root, fname), 0o666)
            except OSError:
                pass


def init_local_worktree_git(worktree_abs_path: str | Path, *, base_message: str = "base") -> dict[str, Any]:
    """为单个节点工作树初始化绝对无 remote 的本地轻 Git 基线提交（容错永不抛阻断异常）。"""
    wt = Path(os.path.realpath(str(worktree_abs_path or "")))
    if not wt.is_dir():
        return {"enabled": False, "reason": "worktree_missing"}
    if not (_GIT_BIN or shutil.which("git")):
        return {"enabled": False, "reason": "git_not_installed"}

    gitignore_fp = wt / ".gitignore"
    if not gitignore_fp.exists():
        try:
            gitignore_fp.write_text(_WORKTREE_GITIGNORE, encoding="utf-8")
        except OSError:
            pass

    if not (wt / ".git").is_dir():
        init_res = _run_git(wt, ["init", "-q"])
        if init_res is None or init_res.returncode != 0:
            return {"enabled": False, "reason": "git_init_failed"}

    # 配死 Windows 四件套 + 本地无害提交者身份，彻底消除换行符/长路径/中文转义/user.name 摩擦
    for key, val in (
        ("core.autocrlf", "false"),
        ("core.safecrlf", "false"),
        ("core.longpaths", "true"),
        ("core.quotepath", "false"),
        ("user.name", "GreatWall Explorer"),
        ("user.email", "explorer@greatwall.local"),
    ):
        _run_git(wt, ["config", "--local", key, val])

    _run_git(wt, ["add", "-A"])
    head_chk = _run_git(wt, ["rev-parse", "--verify", "HEAD"])
    if head_chk is None or head_chk.returncode != 0:
        _run_git(wt, ["commit", "-q", "--allow-empty", "-m", base_message])
    else:
        st = _run_git(wt, ["status", "--porcelain"])
        if st is not None and st.stdout.strip():
            _run_git(wt, ["commit", "-q", "-m", base_message])
    # 锚定开局基线标签，防止探索者中途多次 git commit 推进 HEAD 后导致 vs-base diff 失明
    _run_git(wt, ["tag", "-f", _BASE_TAG_NAME, "HEAD"])
    _clear_git_readonly_bits(wt / ".git")
    return {"enabled": True, "worktree": str(wt)}


def _resolve_base_commit_ref(wt: Path) -> str:
    """解析开局基线 Commit 引用：优先 gw-base 标签，兼容无标签旧仓回退首个根 Commit，最后降级 HEAD。"""
    tag_chk = _run_git(wt, ["rev-parse", "--verify", "--quiet", f"refs/tags/{_BASE_TAG_NAME}"])
    if tag_chk is not None and tag_chk.returncode == 0 and tag_chk.stdout.strip():
        return _BASE_TAG_NAME
    root_chk = _run_git(wt, ["rev-list", "--max-parents=0", "HEAD"])
    if root_chk is not None and root_chk.returncode == 0:
        roots = [ln.strip() for ln in root_chk.stdout.splitlines() if ln.strip()]
        if roots:
            return roots[0]
    return "HEAD"


def refresh_local_git_base_commit(worktree_abs_path: str | Path, *, message: str = "pre-spawn base") -> bool:
    """PRE_SPAWN 预装配结束后刷新本地基线 Commit，保证探索者开局 git status 洁净。"""
    res = init_local_worktree_git(worktree_abs_path, base_message=message)
    return bool(res.get("enabled"))


def get_local_git_status_summary(worktree_abs_path: str | Path, *, max_lines: int = 20) -> list[str]:
    """返回工作树本地 `git status --short` 精炼行列表（损坏或无 git 时返回空列表）。"""
    wt = Path(os.path.realpath(str(worktree_abs_path or "")))
    if not (wt / ".git").is_dir():
        return []
    res = _run_git(wt, ["status", "--short", "--untracked-files=normal"])
    if res is None or res.returncode != 0:
        return []
    lines = [ln.rstrip() for ln in res.stdout.splitlines() if ln.strip()]
    return lines[:max_lines]


def _collect_text_files(root: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    if not root.is_dir():
        return out
    for cur_dir, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _DIFF_SKIP_DIRS)
        is_root = Path(cur_dir) == root
        for fname in sorted(files):
            if fname in ("OMITTED_LARGE_DATA.md", "REVISION_TASK.md") or fname.startswith("PUBLISHED_AS_"):
                continue
            if is_root and fname == "README.md":
                continue
            fp = Path(cur_dir) / fname
            if fp.suffix.lower() not in _DIFF_CODE_EXTS:
                continue
            try:
                if fp.stat().st_size > _MAX_SINGLE_DIFF_FILE_BYTES:
                    continue
            except OSError:
                continue
            rel = fp.relative_to(root).as_posix()
            out[rel] = fp
    return out


def build_directory_code_diff_md(
    worktree_abs_path: str | Path,
    *,
    previous_snapshot_abs_path: str | None = None,
    candidate_rel_path: str | None = None,
    max_chars: int = 12000,
) -> str:
    """跨父代目录级纯文本代码 Unified Diff（不依赖单文件 candidate_rel_path；优先结合本地 git diff --stat -M，.git 损坏无缝降级纯 Python difflib）。"""
    wt = Path(os.path.realpath(str(worktree_abs_path or "")))
    if not wt.is_dir():
        return ""

    sections: list[str] = []

    # 1. 若工作树具备健康本地 .git，提取本代相对开局初始基线（而非最新 HEAD）的重命名敏感变更与未跟踪文件概览（排除伴随封存写入的根目录 README.md）
    if (wt / ".git").is_dir():
        git_lines: list[str] = []
        base_ref = _resolve_base_commit_ref(wt)
        stat_res = _run_git(wt, ["diff", "--stat", "-M", base_ref, "--", ".", ":(exclude)README.md"])
        if stat_res is not None and stat_res.returncode == 0 and stat_res.stdout.strip():
            git_lines.append(stat_res.stdout.strip()[:1200])
        st_res = _run_git(wt, ["status", "--short", "--untracked-files=normal"])
        if st_res is not None and st_res.returncode == 0:
            untracked = [
                ln.rstrip()
                for ln in st_res.stdout.splitlines()
                if ln.startswith("?? ") and ln.strip() not in ("?? README.md", '?? "README.md"')
            ]
            if untracked:
                git_lines.append("Untracked:\n" + "\n".join(untracked[:20]))
        if git_lines:
            sections.append("### Local Git Diff Stat (vs base)\n```text\n" + "\n".join(git_lines)[:1600] + "\n```")

    cur_files = _collect_text_files(wt)
    prev_root = Path(os.path.realpath(str(previous_snapshot_abs_path))) if (previous_snapshot_abs_path and Path(str(previous_snapshot_abs_path)).is_dir()) else None
    prev_files = _collect_text_files(prev_root) if prev_root is not None else {}

    # 2. 跨目录对比当前工作树与真实父节点快照（单入口 candidate_rel_path 优先置顶）
    all_rels = sorted(set(cur_files) | set(prev_files))
    cand_norm = str(candidate_rel_path or "").strip().replace("\\", "/").lstrip("/")
    if cand_norm and cand_norm in all_rels:
        all_rels.remove(cand_norm)
        all_rels.insert(0, cand_norm)

    changed_blocks: list[str] = []
    added_files: list[str] = []
    deleted_files: list[str] = []
    used_chars = sum(len(s) for s in sections)

    for rel in all_rels:
        in_cur = rel in cur_files
        in_prev = rel in prev_files
        if in_cur and in_prev:
            cur_txt = cur_files[rel].read_text(encoding="utf-8", errors="replace")
            prev_txt = prev_files[rel].read_text(encoding="utf-8", errors="replace")
            if cur_txt == prev_txt:
                continue
            dlines = list(
                difflib.unified_diff(
                    prev_txt.splitlines(),
                    cur_txt.splitlines(),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                    lineterm="",
                    n=2,
                )
            )
            if dlines:
                snippet = "\n".join(dlines[:120])
                if len(dlines) > 120:
                    snippet += f"\n... ({len(dlines)} diff lines total)"
                block = f"### Modified: `{rel}`\n```diff\n{snippet}\n```"
                if used_chars + len(block) <= max_chars:
                    changed_blocks.append(block)
                    used_chars += len(block)
        elif in_cur and not in_prev:
            added_files.append(rel)
            if used_chars < max_chars - 500:
                cur_txt = cur_files[rel].read_text(encoding="utf-8", errors="replace")
                per_file_cap = 2400 if (not prev_files or rel == cand_norm) else 1500
                preview = cur_txt[: min(per_file_cap, max_chars - used_chars - 200)]
                block = f"### New File: `{rel}`\n```\n{preview}\n```"
                changed_blocks.append(block)
                used_chars += len(block)
        elif in_prev and not in_cur:
            deleted_files.append(rel)

    if added_files or deleted_files:
        summary_lines = []
        if added_files:
            summary_lines.append(f"- **Added ({len(added_files)})**: " + ", ".join(f"`{f}`" for f in added_files[:20]))
        if deleted_files:
            summary_lines.append(f"- **Deleted ({len(deleted_files)})**: " + ", ".join(f"`{f}`" for f in deleted_files[:20]))
        sections.append("### Directory Delta vs Parent Snapshot\n" + "\n".join(summary_lines))
    sections.extend(changed_blocks)

    raw_md = "\n\n".join(sections).strip()
    if not raw_md:
        return ""
    return sanitize_blind_str(raw_md[:max_chars])
