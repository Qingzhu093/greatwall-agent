"""GreatWall v0.5 示范科学领域标准 MCP 插件：SymPy 符号计算服务（零外部 MCP SDK 依赖）。

遵循标准 MCP JSON-RPC 2.0 (NDJSON over stdio) 协议，可直接由：
- GreatWall 仪器科 `StdioMcpClient` 调用；
- Claude Code / Codex / Antigravity / OpenCode / DSH 等任意标准 MCP Client 直接挂载。

全部 4 个工具均为纯只读、确定性符号数学推理工具（不触碰文件系统与网络）。
"""

from __future__ import annotations

import json
import sys
from typing import Any

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

_TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "sympy_simplify",
        "description": "对符号数学表达式执行化简、展开、因式分解或通分，返回精确表达式与 LaTeX。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "expr": {"type": "string", "description": "SymPy 数学表达式，如 '(x**2 - 1)/(x - 1)' 或 'sin(x)**2 + cos(x)**2'"},
                "mode": {
                    "type": "string",
                    "enum": ["simplify", "expand", "factor", "together", "apart"],
                    "default": "simplify",
                },
            },
            "required": ["expr"],
        },
    },
    {
        "name": "sympy_solve",
        "description": "求解代数/超越方程或方程组（支持单方程或方程列表），返回精确符号解与浮点近似。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "equations": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "方程字符串列表（支持 '='，例如 ['x**2 - 5*x + 6 = 0'] 或 ['x + y = 3', 'x - y = 1']）",
                },
                "variables": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "待求未知量名称列表，如 ['x'] 或 ['x', 'y']",
                },
            },
            "required": ["equations", "variables"],
        },
    },
    {
        "name": "sympy_calculus",
        "description": "执行符号求导、不定/定积分、极限或泰勒级数展开。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "operation": {"type": "string", "enum": ["diff", "integrate", "limit", "series"]},
                "expr": {"type": "string"},
                "variable": {"type": "string", "default": "x"},
                "order": {"type": "integer", "default": 1},
                "lower": {"type": "string", "description": "定积分下限或极限/展开点"},
                "upper": {"type": "string", "description": "定积分上限"},
            },
            "required": ["operation", "expr"],
        },
    },
    {
        "name": "sympy_linear_algebra",
        "description": "对符号或数值矩阵执行行列式、求逆、秩、特征值或线性方程组求解。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "operation": {"type": "string", "enum": ["det", "inv", "rank", "eigenvals", "rref"]},
                "matrix": {
                    "type": "array",
                    "items": {"type": "array", "items": {"type": "string"}},
                    "description": "二维字符串矩阵，例如 [['1', '2'], ['3', '4']]",
                },
            },
            "required": ["operation", "matrix"],
        },
    },
]


def _safe_parse(expr_str: str, local_dict: dict[str, Any] | None = None) -> sp.Expr:
    text = str(expr_str or "").strip()
    if not text or len(text) > 2000:
        raise ValueError("表达式为空或超过 2000 字符安全上限")
    if "__" in text or "import" in text:
        raise ValueError("禁止非数学表达式关键字")
    return parse_expr(text, local_dict=local_dict or {}, transformations=_TRANSFORMS, evaluate=True)


def _format_expr_payload(obj: Any) -> dict[str, Any]:
    return {
        "expr": str(obj),
        "latex": sp.latex(obj),
    }


def dispatch_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "sympy_simplify":
        e = _safe_parse(args.get("expr", ""))
        mode = str(args.get("mode") or "simplify").strip().lower()
        fn_map = {
            "simplify": sp.simplify,
            "expand": sp.expand,
            "factor": sp.factor,
            "together": sp.together,
            "apart": sp.apart,
        }
        if mode not in fn_map:
            raise ValueError(f"不支持的化简模式: {mode!r}")
        res = fn_map[mode](e)
        return {"ok": True, "mode": mode, **_format_expr_payload(res)}

    if name == "sympy_solve":
        eq_strs = args.get("equations") or []
        var_names = args.get("variables") or []
        if not isinstance(eq_strs, list) or not eq_strs:
            raise ValueError("equations 必须为非空列表")
        if not isinstance(var_names, list) or not var_names:
            raise ValueError("variables 必须为非空列表")
        syms = [sp.Symbol(str(v).strip()) for v in var_names if str(v).strip()]
        local_dict = {s.name: s for s in syms}
        eqs = []
        for raw_eq in eq_strs:
            s_eq = str(raw_eq or "").strip()
            if "=" in s_eq and "==" not in s_eq:
                lhs, rhs = s_eq.split("=", 1)
                eqs.append(sp.Eq(_safe_parse(lhs, local_dict), _safe_parse(rhs, local_dict)))
            else:
                eqs.append(_safe_parse(s_eq.replace("==", "-(") + (")" if "==" in s_eq else ""), local_dict))
        sol = sp.solve(eqs if len(eqs) > 1 else eqs[0], syms if len(syms) > 1 else syms[0], dict=True)
        formatted = [
            {str(k): _format_expr_payload(v) for k, v in item.items()}
            for item in (sol if isinstance(sol, list) else [])
        ]
        return {"ok": True, "solutions": formatted, "count": len(formatted)}

    if name == "sympy_calculus":
        op = str(args.get("operation") or "").strip().lower()
        var = sp.Symbol(str(args.get("variable") or "x").strip())
        e = _safe_parse(args.get("expr", ""), {var.name: var})
        order = max(1, min(12, int(args.get("order") or 1)))
        if op == "diff":
            res = sp.diff(e, var, order)
        elif op == "integrate":
            low = str(args.get("lower") or "").strip()
            high = str(args.get("upper") or "").strip()
            if low and high:
                res = sp.integrate(e, (var, _safe_parse(low), _safe_parse(high)))
            else:
                res = sp.integrate(e, var)
        elif op == "limit":
            pt = _safe_parse(str(args.get("lower") or "0"))
            res = sp.limit(e, var, pt)
        elif op == "series":
            pt = _safe_parse(str(args.get("lower") or "0"))
            res = sp.series(e, var, pt, order + 1).removeO()
        else:
            raise ValueError(f"不支持的微积分操作: {op!r}")
        return {"ok": True, "operation": op, **_format_expr_payload(res)}

    if name == "sympy_linear_algebra":
        op = str(args.get("operation") or "").strip().lower()
        raw_m = args.get("matrix") or []
        if not isinstance(raw_m, list) or not raw_m:
            raise ValueError("matrix 必须为非空二维数组")
        mat = sp.Matrix([[_safe_parse(str(cell)) for cell in row] for row in raw_m])
        if op == "det":
            return {"ok": True, "operation": op, **_format_expr_payload(mat.det())}
        if op == "inv":
            return {"ok": True, "operation": op, **_format_expr_payload(mat.inv())}
        if op == "rank":
            return {"ok": True, "operation": op, "rank": int(mat.rank())}
        if op == "eigenvals":
            ev = mat.eigenvals()
            return {"ok": True, "operation": op, "eigenvals": {str(k): int(v) for k, v in ev.items()}}
        if op == "rref":
            rref_mat, pivots = mat.rref()
            return {"ok": True, "operation": op, **_format_expr_payload(rref_mat), "pivots": list(pivots)}
        raise ValueError(f"不支持的线性代数操作: {op!r}")

    raise ValueError(f"未知 SymPy 工具: {name!r}")


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    method = str(msg.get("method") or "")
    msg_id = msg.get("id")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "greatwall-sympy-mcp", "version": "0.5.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        tname = str(params.get("name") or "")
        targs = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            payload = dispatch_tool(tname, targs)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                    "structuredContent": payload,
                    "isError": False,
                },
            }
        except Exception as exc:
            err_payload = {"ok": False, "error": str(exc)}
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(err_payload, ensure_ascii=False)}],
                    "structuredContent": err_payload,
                    "isError": True,
                },
            }
    if msg_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        resp = handle_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
