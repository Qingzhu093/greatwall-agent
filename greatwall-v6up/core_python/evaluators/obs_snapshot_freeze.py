"""观测候选代码与 tools/ 物理冻结快照辅助模块（防大文件爆炸、防符号链接越界）。"""

from __future__ import annotations

import shutil
from pathlib import Path

_OBS_CODE_SNAPSHOT_LIMIT = 10 * 1024 * 1024
_OBS_CODE_SNAPSHOT_IGNORE = shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".pytest_cache")


def _resolve_custom_cand_dir(artifact: Path, worktree: Path) -> tuple[Path, Path] | None:
    """若候选脚本位于工作树内自由组织的源码子目录（非根目录/tools/inputs/.greatwall_*），返回 (包根目录绝对路径, 相对路径)。"""
    try:
        wt_real = worktree.resolve()
        art_real = artifact.resolve()
        cand_dir = art_real.parent if art_real.is_file() else art_real
        if cand_dir == wt_real:
            return None
        rel_dir = cand_dir.relative_to(wt_real)
    except Exception:
        return None
    if not rel_dir.parts:
        return None
    top = rel_dir.parts[0]
    if top in ("tools", "inputs", ".git", "__pycache__") or top.startswith(".greatwall_"):
        return None
    # 论文目录 papers/<slug>/... 仅冻结该篇论文子目录；普通自由包目录如 my_solver/sub/kernel.py 冻结顶层包目录 my_solver/ 保留包内相对导入
    if top == "papers" and len(rel_dir.parts) >= 2:
        pkg_rel = Path(top) / rel_dir.parts[1]
    else:
        pkg_rel = Path(top)
    pkg_dir = wt_real / pkg_rel
    if pkg_dir.is_dir() and not pkg_dir.is_symlink():
        return pkg_dir, pkg_rel
    return None


def _freeze_obs_code_snapshot(artifact: Path, worktree: Path, destination: Path) -> None:
    """冻结待运行的入口、所属本地源码子目录与 tools/，观测持久化只需重命名暂存目录。"""
    from ..mcp_server.db.enums import ERR_INVALID_INPUT, FailClosedError

    total_bytes = 0

    def copy_code(source: str | Path, target: str | Path) -> str:
        nonlocal total_bytes
        file = Path(source)
        if file.is_symlink() or not file.is_file():
            raise FailClosedError(ERR_INVALID_INPUT, f"观测快照只接受常规文件：{file.name}")
        with file.open("rb") as src:
            contents = src.read(_OBS_CODE_SNAPSHOT_LIMIT - total_bytes + 1)
        total_bytes += len(contents)
        if total_bytes > _OBS_CODE_SNAPSHOT_LIMIT:
            try:
                rel_offender = file.resolve().relative_to(worktree.resolve()).as_posix()
            except Exception:
                rel_offender = file.name
            raise FailClosedError(
                ERR_INVALID_INPUT,
                f"观测入口与相关源码快照超过 10 MB（触线文件：{rel_offender}，当前累计 > {_OBS_CODE_SNAPSHOT_LIMIT // (1024 * 1024)} MB）；请清理源码子目录/tools 内的大体积数据文件后重试",
            )
        Path(target).write_bytes(contents)
        return str(target)

    def ignore_links(directory: str, names: list[str]) -> set[str]:
        ignored = _OBS_CODE_SNAPSHOT_IGNORE(directory, names)
        return ignored | {name for name in names if (Path(directory) / name).is_symlink()}

    destination.mkdir(parents=True, exist_ok=True)
    if artifact.is_file():
        copy_code(artifact, destination / artifact.name)
    custom_pkg = _resolve_custom_cand_dir(artifact, worktree)
    if custom_pkg is not None:
        src_pkg, rel_pkg = custom_pkg
        shutil.copytree(src_pkg, destination / rel_pkg, ignore=ignore_links, copy_function=copy_code, dirs_exist_ok=True)
    tools = worktree / "tools"
    if tools.is_dir() and not tools.is_symlink():
        shutil.copytree(tools, destination / "tools", ignore=ignore_links, copy_function=copy_code)
