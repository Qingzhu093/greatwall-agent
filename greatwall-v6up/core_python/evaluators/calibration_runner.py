"""GreatWall 仪器校准集独立子进程回归运行器。

从 isolated_runner.py 拆出以保持单文件严格 <900 行，并由 isolated_runner.py 完整 re-export。
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def run_calibration_suite(
    *,
    instrument_path: str | Path,
    instrument_role: str,
    calibration_suite_path: str | Path,
    workspace_root: str | Path,
    artifact_schema: str = "python_run",
    cancel_event: Any = None,
) -> dict[str, Any]:
    """独立子进程实跑全量校准集用例，强校验每条用例自声明 `(expected_status, expected_verdict)` 100% 匹配。"""
    from .isolated_runner import RequestCancelledError, run_isolated_instrument

    if cancel_event is not None and cancel_event.is_set():
        raise RequestCancelledError("校准集回归在启动前已取消")
    suite_file = Path(calibration_suite_path)
    if not suite_file.is_file():
        return {"passed": False, "error": f"校准集文件不存在: {suite_file}", "total": 0, "passed_count": 0, "failed_cases": []}

    try:
        cases = json.loads(suite_file.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"passed": False, "error": f"校准集 JSON 解析失败: {exc}", "total": 0, "passed_count": 0, "failed_cases": []}

    if not isinstance(cases, list) or len(cases) == 0:
        return {"passed": False, "error": "校准集必须为包含 >= 1 条用例的非空 JSON 数组", "total": 0, "passed_count": 0, "failed_cases": []}

    ws_root = Path(os.path.realpath(str(workspace_root)))
    suite_dir = suite_file.parent
    results: list[dict[str, Any]] = []
    failed_cases: list[dict[str, Any]] = []

    for idx, case in enumerate(cases):
        if cancel_event is not None and cancel_event.is_set():
            raise RequestCancelledError(f"校准集回归在第 {idx + 1} 条用例前已取消")
        if not isinstance(case, dict):
            failed_cases.append({"case_id": f"case_{idx}", "error": "校准用例必须为 JSON 对象"})
            continue
        cid = str(case.get("case_id") or f"case_{idx}")
        exp_status = case.get("expected_status")
        exp_verdict = case.get("expected_verdict")
        tier = str(case.get("tier") or "official")
        art_rel = str(case.get("artifact_rel_path") or "").strip()

        # 支持相对工作区根或相对校准集目录解析样本文件，亦支持用例内联 JSON 对象 artifact / artifact_payload
        inline_has_artifact = ("artifact" in case) or ("artifact_payload" in case)
        inline_val = case["artifact_payload"] if "artifact_payload" in case else case.get("artifact")
        tmp_art_dir: tempfile.TemporaryDirectory[str] | None = None
        case_schema = str(case.get("artifact_schema") or artifact_schema)
        if art_rel:
            art_path = ws_root / art_rel
            if not art_path.exists():
                alt = suite_dir / art_rel
                if alt.exists():
                    art_path = alt
        elif inline_has_artifact:
            tmp_art_dir = tempfile.TemporaryDirectory(prefix="gw_cal_art_")
            if (
                str(artifact_schema).strip().lower() == "python_run"
                and isinstance(inline_val, dict)
                and set(inline_val.keys()) <= {"code", "filename"}
                and isinstance(inline_val.get("code"), str)
            ):
                # 防阴阳两张皮：若校准用例提供 {"code": "def run..."} 源码封装，强制走真实 Stage A -> Stage B 全链路！
                art_path = Path(tmp_art_dir.name) / str(inline_val.get("filename") or f"{cid}.py")
                art_path.write_text(inline_val["code"], encoding="utf-8")
                case_schema = "python_run"
            else:
                art_path = Path(tmp_art_dir.name) / f"{cid}.json"
                art_path.write_text(json.dumps(inline_val, ensure_ascii=False), encoding="utf-8")
                case_schema = "json_file"
        else:
            art_path = Path("")

        spec = dict(case.get("spec") or {})
        if "public_input" in case:
            spec["public_input"] = case["public_input"]
        elif "public_input" not in spec:
            spec["public_input"] = {}

        try:
            actual = run_isolated_instrument(
                instrument_path=instrument_path,
                instrument_role=instrument_role,
                artifact_path=art_path,
                spec=spec,
                tier=tier,
                artifact_schema=case_schema,
                worktree_root=str(ws_root),
                cancel_event=cancel_event,
            )
        finally:
            if tmp_art_dir is not None:
                tmp_art_dir.cleanup()
        matched = (actual.get("status") == exp_status) and (actual.get("verdict") == exp_verdict)
        rec = {
            "case_id": cid,
            "expected_status": exp_status,
            "expected_verdict": exp_verdict,
            "actual_status": actual.get("status"),
            "actual_verdict": actual.get("verdict"),
            "matched": matched,
            "details": str(actual.get("details") or "")[:300],
        }
        results.append(rec)
        if not matched:
            failed_cases.append(rec)

    return {
        "passed": len(failed_cases) == 0 and len(results) > 0,
        "total": len(results),
        "passed_count": len(results) - len(failed_cases),
        "failed_cases": failed_cases,
        "results": results,
    }
