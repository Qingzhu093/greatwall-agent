"""长城 V6-Up (v3.0) 通用跨进程隔离仪器容器与校准集回归引擎（零第三方依赖 · 内置 Win32 Job Object 内存护栏）。"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .obs_snapshot_freeze import (
    _OBS_CODE_SNAPSHOT_IGNORE,  # noqa: F401
    _OBS_CODE_SNAPSHOT_LIMIT,  # noqa: F401
    _freeze_obs_code_snapshot,
    _resolve_custom_cand_dir,  # noqa: F401
)
from .win32_job_guard import win32_job_guard


class RequestCancelledError(RuntimeError):
    """请求已被上游显式取消，子进程树已终止且严禁继续落库。"""


def _terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        pass
    try:
        if proc.poll() is None:
            proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=2)
    except Exception:
        pass


def _run_subprocess_cancellable(
    cmd: list[str],
    *,
    cwd: str,
    env: dict[str, str],
    timeout_sec: float,
    cancel_event: Any = None,
) -> subprocess.CompletedProcess[str]:
    """跨平台可取消子进程执行器：支持超时与 `cancel_event` 实时终止整棵子进程树。"""
    if cancel_event is not None and cancel_event.is_set():
        raise RequestCancelledError("请求在启动子进程前已取消")

    popen_kwargs: dict[str, Any] = {
        "cwd": cwd,
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if os.name == "nt":
        # 脱离父进程（如 DSH MCP Bridge）的隐藏 conhost 并独立进程组，避免 Windows 子进程继承管道/控制台死锁
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)
    deadline = time.monotonic() + max(0.5, float(timeout_sec))
    with win32_job_guard(proc.pid):
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    _terminate_process_tree(proc)
                    raise RequestCancelledError("请求已取消，已强制终止隔离评测子进程树")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    _terminate_process_tree(proc)
                    raise subprocess.TimeoutExpired(cmd=cmd, timeout=timeout_sec)
                slice_sec = min(0.05, remaining) if cancel_event is not None else remaining
                try:
                    stdout_txt, stderr_txt = proc.communicate(timeout=slice_sec)
                    return subprocess.CompletedProcess(cmd, proc.returncode, stdout_txt, stderr_txt)
                except subprocess.TimeoutExpired:
                    if cancel_event is None:
                        _terminate_process_tree(proc)
                        raise
        except Exception:
            _terminate_process_tree(proc)
            raise

from .base_instrument import (
    ALLOWED_INSTRUMENT_TIERS,
    map_instrument_result_to_obs_status,
    validate_instrument_result,
)

_CLEAN_ENV_ALLOWLIST = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP")
_CORE_PYTHON_DIR = str(Path(__file__).resolve().parent.parent)
_PROJECT_ROOT_DIR = str(Path(__file__).resolve().parent.parent.parent)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(raw)


def compute_recursive_dir_sha256(dir_path: str | Path | None) -> str:
    """递归计算 `<worktree>/tools/` 下全部非缓存文件的复合 SHA-256。"""
    if not dir_path:
        return sha256_bytes(b"EMPTY_TOOLS_DIR")
    root = Path(dir_path)
    if not root.is_dir():
        return sha256_bytes(b"EMPTY_TOOLS_DIR")
    h = hashlib.sha256()
    files: list[Path] = []
    for p in root.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc"):
            files.append(p)
    files.sort(key=lambda p: p.relative_to(root).as_posix())
    if not files:
        return sha256_bytes(b"EMPTY_TOOLS_DIR")
    for fp in files:
        rel = fp.relative_to(root).as_posix().encode("utf-8")
        h.update(rel + b"\x00")
        h.update(sha256_file(fp).encode("ascii") + b"\n")
    return h.hexdigest()


def compute_eval_cache_key(
    *,
    candidate_entry_sha256: str,
    tools_dir_sha256: str,
    spec_sha256: str,
    instrument_sha256: str,
) -> str:
    """四元复合幂等缓存指纹（任一维度变动均强制失效重算）。"""
    joined = "|".join([candidate_entry_sha256, tools_dir_sha256, spec_sha256, instrument_sha256])
    return sha256_bytes(joined.encode("utf-8"))


def compute_spec_sha256(spec: dict[str, Any], tier: str) -> str:
    """将 tier、public_input 与 data_slice_sha256 一并纳入 spec 指纹，严防跨档串用缓存。"""
    payload = {
        "tier": str(tier),
        "spec": spec,
    }
    return sha256_json(payload)


def _build_clean_env(extra_pythonpath: list[str] | None = None) -> dict[str, str]:
    env: dict[str, str] = {}
    for k in _CLEAN_ENV_ALLOWLIST:
        v = os.environ.get(k)
        if v is not None:
            env[k] = v
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    for th_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        env[th_k] = "2"
    if extra_pythonpath:
        env["PYTHONPATH"] = os.pathsep.join(extra_pythonpath)
    return env


def _copy_branch_tools_into_sandbox(cand_src: Path, sandbox: Path, worktree_root: str = "") -> Path | None:
    """安全复制分支 `<worktree>/tools/` 供候选脚本在隔离 Stage A 中导入。"""
    candidates_tools: list[Path] = []
    if worktree_root:
        candidates_tools.append(Path(worktree_root) / "tools")
    elif cand_src.parent.name in ("src", "scripts", "solutions", "proofs"):
        candidates_tools.append(cand_src.parent.parent / "tools")
    else:
        candidates_tools.append(cand_src.parent / "tools")

    for src_tools in candidates_tools:
        if src_tools.is_dir():
            dst_tools = sandbox / "tools"
            shutil.copytree(
                src_tools,
                dst_tools,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"),
                dirs_exist_ok=True,
            )
            return src_tools
    return None


def _copy_branch_inputs_into_sandbox(cand_src: Path, sandbox: Path, worktree_root: str = "") -> Path | None:
    """将分支工作树中已批准挂载的只读公开输入目录 `<worktree>/inputs/` 同步进 Stage A 沙箱。"""
    candidates_inputs: list[Path] = []
    if worktree_root:
        candidates_inputs.append(Path(worktree_root) / "inputs")
    elif cand_src.parent.name in ("src", "scripts", "solutions", "proofs"):
        candidates_inputs.append(cand_src.parent.parent / "inputs")
    else:
        candidates_inputs.append(cand_src.parent / "inputs")

    for src_inputs in candidates_inputs:
        if src_inputs.is_dir():
            dst_inputs = sandbox / "inputs"
            shutil.copytree(
                src_inputs,
                dst_inputs,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"),
                dirs_exist_ok=True,
            )
            return src_inputs
    return None


def _is_python_run_artifact(artifact_path: Path, artifact_schema: str) -> bool:
    schema_l = str(artifact_schema or "").strip().lower()
    if schema_l in ("raw_file", "raw_artifact", "lean", "lean4", "json", "text", "markdown", "counterexample_json"):
        return False
    return artifact_path.suffix.lower() == ".py"


def _candidate_py_exports_run(cand_file: Path) -> bool:
    """AST 静态检查 `.py` 候选是否定义了顶层 `run(...)` 函数（有语法错误时交由 Stage A 报 CANDIDATE_ERROR）。"""
    import ast as _ast

    try:
        src = cand_file.read_text(encoding="utf-8", errors="replace")
        tree = _ast.parse(src, filename=str(cand_file))
    except SyntaxError:
        return True
    except OSError:
        return False
    for node in tree.body:
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)) and node.name == "run":
            return True
    return False


def _instrument_calls_get_public_input(inst_file: Path) -> bool:
    """检查仪器脚本是否显式依赖 `get_public_input`（若不依赖且 spec 未配 public_input，支持直通 Stage B）。"""
    try:
        src = inst_file.read_text(encoding="utf-8", errors="replace")
        return "get_public_input" in src
    except OSError:
        return False


_STAGE_A_CHILD_SCRIPT = r"""
import json, pathlib, runpy, sys, traceback

cand_path = sys.argv[1]
public_input_path = sys.argv[2]
out_path = sys.argv[3]
err_path = sys.argv[4]
extra_paths = sys.argv[5:]

try:
    for _p in reversed([str(pathlib.Path(cand_path).parent), *extra_paths]):
        if _p and _p not in sys.path:
            sys.path.insert(0, _p)
    pub_in = json.loads(pathlib.Path(public_input_path).read_text(encoding="utf-8"))
    ns = runpy.run_path(cand_path, run_name="_gw_candidate")
    run_fn = ns.get("run")
    if not callable(run_fn):
        raise AttributeError("候选 Python 模块缺少可调用入口 run(public_input)")
    res = run_fn(pub_in)
    if not isinstance(res, dict):
        raise TypeError(f"候选 run(public_input) 必须返回 dict，实收 {type(res).__name__}")
    encoded = json.dumps(res, ensure_ascii=False, allow_nan=False)
    pathlib.Path(out_path).write_text(encoded, encoding="utf-8")
except Exception as exc:
    tb = traceback.format_exc(limit=6)
    pathlib.Path(err_path).write_text(
        json.dumps({"error_type": type(exc).__name__, "message": str(exc), "traceback": tb}, ensure_ascii=False),
        encoding="utf-8",
    )
    sys.exit(2)
"""


_STAGE_B_CHILD_SCRIPT = r"""
import importlib.util, inspect, json, pathlib, sys, traceback

inst_path = sys.argv[1]
artifact_json_path = sys.argv[2]
spec_json_path = sys.argv[3]
tier = sys.argv[4]
inst_role = sys.argv[5]
out_path = sys.argv[6]

sys.path.insert(0, sys.argv[7])
if len(sys.argv) > 8 and sys.argv[8]:
    sys.path.insert(0, sys.argv[8])
from evaluators import base_instrument as _gw_base_inst
sys.modules.setdefault("core_python.evaluators.base_instrument", _gw_base_inst)
InstrumentInputError = _gw_base_inst.InstrumentInputError
validate_instrument_result = _gw_base_inst.validate_instrument_result

def write_out(payload):
    pathlib.Path(out_path).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

try:
    artifact = json.loads(pathlib.Path(artifact_json_path).read_text(encoding="utf-8"))
    spec = json.loads(pathlib.Path(spec_json_path).read_text(encoding="utf-8"))

    mod_spec = importlib.util.spec_from_file_location("_gw_instrument_mod", inst_path)
    if mod_spec is None or mod_spec.loader is None:
        write_out({
            "status": "INSTRUMENT_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"无法加载仪器模块: {inst_path}",
        })
        sys.exit(0)
    mod = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(mod)

    eval_fn = getattr(mod, "evaluate", None)
    if not callable(eval_fn):
        write_out({
            "status": "INSTRUMENT_ERROR",
            "verdict": None,
            "tracks": {},
            "details": "仪器缺少必需的可调用入口 evaluate(artifact, spec, tier)",
        })
        sys.exit(0)

    try:
        inspect.signature(eval_fn).bind(artifact, spec, tier)
    except TypeError as sig_exc:
        write_out({
            "status": "INSTRUMENT_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"仪器 evaluate 签名不兼容 (artifact, spec, tier): {sig_exc}",
        })
        sys.exit(0)

    raw_res = eval_fn(artifact, spec, tier)
    ok, norm, err_msg = validate_instrument_result(raw_res, instrument_role=inst_role)
    if not ok:
        write_out({
            "status": "INSTRUMENT_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"仪器返回协议违约: {err_msg}",
        })
        sys.exit(0)
    write_out(norm)
except InstrumentInputError as ierr:
    write_out({
        "status": "INSTRUMENT_ERROR",
        "verdict": None,
        "tracks": {},
        "details": f"仪器取数错误 (InstrumentInputError): {ierr}",
    })
except KeyError as kerr:
    tb_frames = traceback.extract_tb(kerr.__traceback__)
    last_line = str(tb_frames[-1].line or "") if tb_frames else ""
    missing_k = kerr.args[0] if kerr.args else None
    is_artifact_missing = (
        isinstance(artifact, dict)
        and missing_k is not None
        and missing_k not in artifact
        and ("artifact" in last_line or "cand" in last_line or "data" in last_line)
    )
    write_out({
        "status": "INSTRUMENT_ERROR",
        "verdict": None,
        "tracks": {"missing_key": str(kerr), "incompatible_schema": bool(is_artifact_missing)},
        "details": f"仪器读取字段缺失 KeyError: {kerr}",
    })
except Exception as exc:
    if type(exc).__name__ == "InstrumentInputError":
        write_out({
            "status": "INSTRUMENT_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"仪器取数错误 (InstrumentInputError): {exc}",
        })
    else:
        tb = traceback.format_exc(limit=6)
        write_out({
            "status": "INSTRUMENT_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"仪器内部异常 ({type(exc).__name__}): {exc}\n{tb}",
        })
"""


def _run_stage_a_python(
    cand_file: Path,
    public_input: dict[str, Any],
    worktree_root: str,
    timeout_sec: float,
    persist_stage_a_path: str | None = None,
    cancel_event: Any = None,
    code_snapshot_path: Path | None = None,
    orig_cand_file: Path | None = None,
) -> tuple[bool, dict[str, Any], str]:
    """在独立临时沙箱子进程运行 Python 候选 `run(public_input)` 并可选持久化产物。"""
    with tempfile.TemporaryDirectory(prefix="gw_stage_a_") as tmp:
        sandbox = Path(tmp)
        _copy_branch_tools_into_sandbox(
            cand_file, sandbox, worktree_root=str(code_snapshot_path) if code_snapshot_path else worktree_root,
        )
        _copy_branch_inputs_into_sandbox(cand_file, sandbox, worktree_root=worktree_root)

        extra_pp = [str(sandbox)]
        cand_dst = sandbox / cand_file.name
        ref_art = orig_cand_file if orig_cand_file is not None else cand_file
        if worktree_root:
            custom_pkg = _resolve_custom_cand_dir(ref_art, Path(worktree_root))
            if custom_pkg is not None:
                src_pkg, rel_pkg = custom_pkg
                snap_pkg = (code_snapshot_path / rel_pkg) if code_snapshot_path else None
                pkg_src = snap_pkg if (snap_pkg is not None and snap_pkg.is_dir()) else src_pkg
                dst_pkg = sandbox / rel_pkg
                shutil.copytree(
                    pkg_src,
                    dst_pkg,
                    ignore=_OBS_CODE_SNAPSHOT_IGNORE,
                    dirs_exist_ok=True,
                )
                cand_dst = dst_pkg / cand_file.name
                extra_pp.append(str(dst_pkg))
                if dst_pkg.parent != sandbox:
                    extra_pp.append(str(dst_pkg.parent))
        if not cand_dst.is_file():
            cand_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cand_file, cand_dst)

        pub_in_file = sandbox / "_public_input.json"
        out_file = sandbox / "_stage_a_output.json"
        err_file = sandbox / "_stage_a_error.json"
        pub_in_file.write_text(json.dumps(public_input, ensure_ascii=False), encoding="utf-8")

        env = _build_clean_env(extra_pp)
        try:
            proc = _run_subprocess_cancellable(
                [sys.executable, "-I", "-c", _STAGE_A_CHILD_SCRIPT, str(cand_dst), str(pub_in_file), str(out_file), str(err_file), *extra_pp],
                cwd=str(sandbox),
                env=env,
                timeout_sec=timeout_sec,
                cancel_event=cancel_event,
            )
        except RequestCancelledError:
            raise
        except subprocess.TimeoutExpired:
            return False, {"_infra_error": True}, f"Stage A 执行超时（>{timeout_sec:.1f}s），按基础设施错误处理"
        except Exception as exc:
            return False, {"_infra_error": True}, f"Stage A 容器启动异常: {exc}"

        if proc.returncode != 0 or not out_file.is_file():
            err_detail = f"候选进程退出码 {proc.returncode}"
            if err_file.is_file():
                try:
                    info = json.loads(err_file.read_text(encoding="utf-8"))
                    err_detail = f"{info.get('error_type')}: {info.get('message')}"
                except Exception:
                    pass
            elif proc.stderr.strip():
                err_detail = proc.stderr.strip()[-400:]
            return False, {}, err_detail

        try:
            stage_a_data = json.loads(out_file.read_text(encoding="utf-8"))
        except Exception as exc:
            return False, {}, f"Stage A 输出 JSON 解析失败: {exc}"

        if persist_stage_a_path:
            dst = Path(persist_stage_a_path)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(json.dumps(stage_a_data, ensure_ascii=False), encoding="utf-8")

        return True, stage_a_data, ""


def _derive_stage_b_env_paths(instrument_file: Path, artifact_payload: Any) -> dict[str, str]:
    """为隔离 Stage B 仪器推导只读公共目录环境变量，消除硬编码宿主机绝对路径的诱因。"""
    resolved = instrument_file.resolve()
    eval_dir = resolved.parent
    ws_root = eval_dir.parent
    for anc in (resolved.parent, *resolved.parents):
        if anc.name == "evaluators":
            eval_dir = anc
            ws_root = anc.parent
            break
    out: dict[str, str] = {
        "GREATWALL_WORKSPACE_ROOT": str(ws_root),
        "GREATWALL_EVALUATORS_DIR": str(eval_dir),
    }
    cand_inputs = [ws_root / "inputs", eval_dir / "inputs"]
    if isinstance(artifact_payload, dict):
        snap_raw = str(artifact_payload.get("snapshot_dir") or "").strip()
        if snap_raw:
            cand_inputs.append(Path(snap_raw) / "inputs")
    for inp in cand_inputs:
        if inp.is_dir():
            out["GREATWALL_INPUTS_DIR"] = str(inp)
            break
    return out


def _run_stage_b_instrument(
    instrument_file: Path,
    instrument_role: str,
    artifact_payload: Any,
    spec: dict[str, Any],
    tier: str,
    timeout_sec: float,
    cancel_event: Any = None,
    raw_file_candidate_exec: bool = False,
) -> dict[str, Any]:
    """在独立子进程中执行仪器 `evaluate(artifact, spec, tier)` 并完成协议校验。"""
    with tempfile.TemporaryDirectory(prefix="gw_stage_b_") as tmp:
        sandbox = Path(tmp)
        art_file = sandbox / "_artifact.json"
        spec_file = sandbox / "_spec.json"
        out_file = sandbox / "_stage_b_result.json"
        art_file.write_text(json.dumps(artifact_payload, ensure_ascii=False), encoding="utf-8")
        spec_file.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

        stage_b_pp = [_CORE_PYTHON_DIR, _PROJECT_ROOT_DIR, str(instrument_file.parent)]
        if isinstance(artifact_payload, dict):
            ap_raw = str(artifact_payload.get("artifact_path") or artifact_payload.get("module_path") or "").strip()
            if ap_raw:
                ap_parent = Path(ap_raw).parent
                if ap_parent.is_dir():
                    stage_b_pp.append(str(ap_parent))
            snap_raw = str(artifact_payload.get("snapshot_dir") or "").strip()
            if snap_raw and Path(snap_raw).is_dir():
                stage_b_pp.append(snap_raw)
                snap_tools = Path(snap_raw) / "tools"
                if snap_tools.is_dir():
                    stage_b_pp.append(str(snap_tools))
        env = _build_clean_env(list(dict.fromkeys(stage_b_pp)))
        env.update(_derive_stage_b_env_paths(instrument_file, artifact_payload))
        try:
            proc = _run_subprocess_cancellable(
                [
                    sys.executable,
                    "-c",
                    _STAGE_B_CHILD_SCRIPT,
                    str(instrument_file),
                    str(art_file),
                    str(spec_file),
                    str(tier),
                    str(instrument_role),
                    str(out_file),
                    _CORE_PYTHON_DIR,
                    _PROJECT_ROOT_DIR,
                ],
                cwd=str(sandbox),
                env=env,
                timeout_sec=timeout_sec,
                cancel_event=cancel_event,
            )
        except RequestCancelledError:
            raise
        except subprocess.TimeoutExpired:
            if raw_file_candidate_exec:
                return {
                    "status": "CANDIDATE_ERROR",
                    "verdict": None,
                    "tracks": {},
                    "details": f"候选策略在 Stage B 闭环评测中超时（>{timeout_sec:.1f}s）；若确认为仪器性能瓶颈请提交工单",
                }
            return {
                "status": "INFRA_ERROR",
                "verdict": None,
                "tracks": {},
                "details": f"Stage B 仪器子进程超时（>{timeout_sec:.1f}s）",
            }
        except Exception as exc:
            return {
                "status": "INFRA_ERROR",
                "verdict": None,
                "tracks": {},
                "details": f"Stage B 容器启动失败: {exc}",
            }

        if not out_file.is_file():
            stderr_tail = (proc.stderr or "").strip()[-400:]
            return {
                "status": "INSTRUMENT_ERROR" if proc.returncode != 0 else "INFRA_ERROR",
                "verdict": None,
                "tracks": {},
                "details": f"仪器未输出协议结果 (rc={proc.returncode}): {stderr_tail}",
            }

        try:
            raw_res = json.loads(out_file.read_text(encoding="utf-8"))
        except Exception as exc:
            return {
                "status": "INSTRUMENT_ERROR",
                "verdict": None,
                "tracks": {},
                "details": f"仪器结果 JSON 解析失败: {exc}",
            }

        ok, norm, err_msg = validate_instrument_result(raw_res, instrument_role=instrument_role)
        if not ok:
            return {
                "status": "INSTRUMENT_ERROR",
                "verdict": None,
                "tracks": {},
                "details": f"仪器返回协议违约: {err_msg}",
            }
        return norm


def run_isolated_instrument(
    *,
    instrument_path: str | Path,
    instrument_role: str,
    artifact_path: str | Path,
    spec: dict[str, Any],
    tier: str = "official",
    artifact_schema: str = "python_run",
    worktree_root: str = "",
    persist_stage_a_path: str | None = None,
    cancel_event: Any = None,
    code_snapshot_path: Path | None = None,
) -> dict[str, Any]:
    """统一跨进程隔离仪器执行入口（支持三档同码、四态隔离与外部持久化）。"""
    tier_l = str(tier or "official").strip().lower()
    if tier_l not in ALLOWED_INSTRUMENT_TIERS:
        return {
            "status": "INSTRUMENT_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"非法调用档位 tier={tier!r}，仅允许 {sorted(ALLOWED_INSTRUMENT_TIERS)}",
            "obs_status": "INSTRUMENT_ERROR",
        }

    inst_file = Path(instrument_path)
    if not inst_file.is_file():
        return {
            "status": "INSTRUMENT_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"仪器脚本不存在: {inst_file}",
            "obs_status": "INSTRUMENT_ERROR",
        }

    art_file = Path(artifact_path)
    if not art_file.exists():
        return {
            "status": "CANDIDATE_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"候选产物不存在: {art_file}",
            "obs_status": "CANDIDATE_ERROR",
        }

    orig_art_file = art_file
    frozen_rel_posix = ""
    if code_snapshot_path is not None:
        _freeze_obs_code_snapshot(art_file, Path(worktree_root), code_snapshot_path)
        if art_file.is_file():
            try:
                rel_from_wt = orig_art_file.resolve().relative_to(Path(worktree_root).resolve())
                nested_cand = code_snapshot_path / rel_from_wt
                if nested_cand.is_file():
                    art_file = nested_cand
                    frozen_rel_posix = rel_from_wt.as_posix()
                else:
                    art_file = code_snapshot_path / art_file.name
            except Exception:
                art_file = code_snapshot_path / art_file.name

    eff_spec = dict(spec) if isinstance(spec, dict) else {}
    timeout_sec = max(1.0, min(600.0, float(eff_spec.get("timeout_sec", 60.0))))

    # Stage A：对任何显式导出 `run(public_input)` 的 Python 模块隔离执行并持久化；
    # 若仪器未显式依赖 `get_public_input` 且未配置 `spec['public_input']`，自动透传 `eff_spec` 作为 `public_input`，避免绕过 Stage A 直把源码文本传进 Stage B。
    has_pub_dict = "public_input" in eff_spec and isinstance(eff_spec["public_input"], dict)
    is_py_cand = art_file.is_file() and _is_python_run_artifact(art_file, artifact_schema)
    cand_has_run = _candidate_py_exports_run(art_file) if is_py_cand else False
    inst_needs_pub = _instrument_calls_get_public_input(inst_file) if is_py_cand else False

    if is_py_cand and cand_has_run:
        if not has_pub_dict and inst_needs_pub:
            # 平台缺失 public_input 归属仪器/规格配置错误，绝不判候选失败！
            return {
                "status": "INSTRUMENT_ERROR",
                "verdict": None,
                "tracks": {},
                "details": "evaluator_spec 缺少合法字典键 'public_input'（无法驱动 Python 候选 run(public_input)）",
                "obs_status": "INSTRUMENT_ERROR",
            }
        stage_a_pub = eff_spec["public_input"] if has_pub_dict else eff_spec
        ok_a, stage_a_data, err_a = _run_stage_a_python(
            cand_file=art_file,
            public_input=stage_a_pub,
            worktree_root=worktree_root,
            timeout_sec=timeout_sec,
            persist_stage_a_path=persist_stage_a_path,
            cancel_event=cancel_event,
            code_snapshot_path=code_snapshot_path,
            orig_cand_file=orig_art_file,
        )
        if not ok_a:
            is_infra = bool(stage_a_data.get("_infra_error"))
            st = "INFRA_ERROR" if is_infra else "CANDIDATE_ERROR"
            return {
                "status": st,
                "verdict": None,
                "tracks": {},
                "details": err_a,
                "obs_status": st,
            }
        artifact_payload: Any = stage_a_data
    else:
        # 非 Stage-A `run(public_input)` 产物（JSON 反例 / 导出 solve() 的 .py 脚本 / .lean 文件 / 文本 / 目录）
        if art_file.is_file() and art_file.suffix.lower() == ".json":
            try:
                artifact_payload = json.loads(art_file.read_text(encoding="utf-8"))
            except Exception as exc:
                return {
                    "status": "CANDIDATE_ERROR",
                    "verdict": None,
                    "tracks": {},
                    "details": f"JSON 候选产物解析失败: {exc}",
                    "obs_status": "CANDIDATE_ERROR",
                }
        elif art_file.is_file():
            txt = art_file.read_text(encoding="utf-8", errors="replace")
            artifact_payload = {
                "artifact_path": str(art_file),
                "path": str(art_file),
                "module_path": str(art_file),
                "artifact_name": art_file.name,
                "artifact_rel_path": frozen_rel_posix or art_file.name,
                "snapshot_dir": str(code_snapshot_path) if code_snapshot_path is not None else "",
                "artifact_text": txt,
            }
        else:
            artifact_payload = {
                "artifact_dir": str(art_file),
                "artifact_path": str(art_file),
                "path": str(art_file),
            }

        if persist_stage_a_path:
            dst = Path(persist_stage_a_path)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(json.dumps(artifact_payload, ensure_ascii=False), encoding="utf-8")

    # Stage B：独立子进程执行仪器 evaluate(artifact, spec, tier)
    raw_file_py_exec = (not (is_py_cand and cand_has_run)) and art_file.is_file() and art_file.suffix.lower() == ".py"
    res_b = _run_stage_b_instrument(
        instrument_file=inst_file,
        instrument_role=instrument_role,
        artifact_payload=artifact_payload,
        spec=eff_spec,
        tier=tier_l,
        timeout_sec=timeout_sec,
        cancel_event=cancel_event,
        raw_file_candidate_exec=raw_file_py_exec,
    )
    res_b["obs_status"] = map_instrument_result_to_obs_status(res_b["status"], res_b["verdict"])
    return res_b


def run_stage_b_revaluation(
    *,
    instrument_path: str | Path,
    instrument_role: str,
    stage_a_output_path: str | Path,
    spec: dict[str, Any],
    tier: str = "official",
    cancel_event: Any = None,
    code_snapshot_path: str = "",
) -> dict[str, Any]:
    """读取持久化 `stage_a_output.json` 交新版仪器免重跑 Stage B 重算。"""
    if cancel_event is not None and cancel_event.is_set():
        raise RequestCancelledError("Stage B 重评在启动前已取消")
    p = Path(stage_a_output_path)
    if not p.is_file():
        return {
            "status": "INFRA_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"持久化 Stage A 产物不存在: {p}",
            "obs_status": "INFRA_ERROR",
            "incompatible": False,
        }
    try:
        artifact_payload = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "status": "INFRA_ERROR",
            "verdict": None,
            "tracks": {},
            "details": f"持久化 Stage A 产物损坏: {exc}",
            "obs_status": "INFRA_ERROR",
            "incompatible": False,
        }

    if code_snapshot_path and isinstance(artifact_payload, dict) and ("artifact_rel_path" in artifact_payload or "artifact_name" in artifact_payload):
        snap_root = Path(code_snapshot_path)
        rel_entry = str(artifact_payload.get("artifact_rel_path") or "").strip()
        cand_rel = (snap_root / rel_entry) if rel_entry else None
        if cand_rel is not None and cand_rel.is_file():
            frozen_entry = str(cand_rel)
        else:
            frozen_entry = str(snap_root / str(artifact_payload.get("artifact_name") or ""))
        for key in ("artifact_path", "path", "module_path"):
            artifact_payload[key] = frozen_entry
        artifact_payload["snapshot_dir"] = str(snap_root)

    eff_spec = dict(spec) if isinstance(spec, dict) else {}
    timeout_sec = max(1.0, min(600.0, float(eff_spec.get("timeout_sec", 60.0))))
    raw_file_py_exec = (
        isinstance(artifact_payload, dict)
        and bool(str(artifact_payload.get("artifact_path") or "").strip())
        and str(artifact_payload.get("artifact_name") or "").lower().endswith(".py")
    )
    res_b = _run_stage_b_instrument(
        instrument_file=Path(instrument_path),
        instrument_role=instrument_role,
        artifact_payload=artifact_payload,
        spec=eff_spec,
        tier=str(tier or "official"),
        timeout_sec=timeout_sec,
        cancel_event=cancel_event,
        raw_file_candidate_exec=raw_file_py_exec,
    )
    res_b["obs_status"] = map_instrument_result_to_obs_status(res_b["status"], res_b["verdict"])
    tracks = res_b.get("tracks") or {}
    details_l = str(res_b.get("details") or "").lower()
    res_b["incompatible"] = bool(
        tracks.get("incompatible_schema")
        or tracks.get("incompatible")
        or "incompatible" in details_l
    )
    return res_b


from .calibration_runner import run_calibration_suite  # noqa: E402,F401
