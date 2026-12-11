---
name: sympy-symbolic-math
description: 使用 Phase 0 挂载的 SymPy 标准 MCP 符号计算工具验证代数化简、方程求解、微积分极限与矩阵特征值，避免手算代数失误。
---

# SymPy 符号计算工具使用指南

当本课题在 Phase 0 注册了 `sympy` MCP 插件时，探索者与科研仪器工程师可直接调用以下 4 个纯只读确定性符号工具：

1. `sympy_simplify(expr, mode="simplify"|"expand"|"factor"|"together"|"apart")`：化简或因式分解复杂表达式；
2. `sympy_solve(equations, variables)`：求解精确符号方程/方程组，核对不动点、临界值与反例参数；
3. `sympy_calculus(operation="diff"|"integrate"|"limit"|"series", expr, variable="x", order=1, lower="", upper="")`：精确验证导数、积分、渐近极限与泰勒展开；
4. `sympy_linear_algebra(operation="det"|"inv"|"rank"|"eigenvals"|"rref", matrix)`：验证精确符号矩阵可逆性、秩与特征值。

> 注意：符号计算结果用于辅助推导与交叉核对；正式跨代验收凭证仍须通过 `run_isolated_eval(tier="official")` 签发 `[Obs-###]`。
