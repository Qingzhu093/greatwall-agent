# GreatWall Agent 实验报告与实证档案索引（`docs/reports/`）

本目录按版本与专题收录 GreatWall Agent 的正式长周期实验报告、可复现 LaTeX 源码及配套高清插图（所有编译中间产物均不入库，保持目录整洁）。

## 正式长周期实验报告

| 版本与实验编号 | 报告主题 | 正式交付 PDF | LaTeX 源码与插图 |
| :--- | :--- | :--- | :--- |
| **`v0.5.0` · Run R1**（最新） | 多官方编程智能体平台（Antigravity / OpenCode / Codex）四模型全随机 11.5 小时 6 槽自主科研实验报告（含宏观 6 树与两波会议、中观图书馆流向、微观单节点四阶段切片、盲测成绩与六类问题复盘） | [`GreatWall_v050_R1_Empirical_Report.pdf`](./v0.5.0_r1/GreatWall_v050_R1_Empirical_Report.pdf)（19 页） | [`v0.5.0_r1/`](./v0.5.0_r1/)（`.tex` + 7 张 300-DPI 插图） |
| **`v0.4.4` · Run R1** | 早期 DSH 单宿主架构导读与 21.5 小时 R1 长周期实盘技术报告（历史对照归档） | [`GreatWall_v044_R1_Architecture_and_Empirical_Report.pdf`](./v0.4.4_r1/GreatWall_v044_R1_Architecture_and_Empirical_Report.pdf)（21 页） | [`v0.4.4_r1/`](./v0.4.4_r1/)（`.tex` + 10 张 300-DPI 插图） |

## 跨宿主专项测试笔记

| 文档 | 内容说明 |
| :--- | :--- |
| [`cross_harness_notes/cups_method.md`](./cross_harness_notes/cups_method.md) | 三种宿主的专项测试核对方法（会话、数据库、工具回执与产物溯源） |
| [`cross_harness_notes/cups1213.md`](./cross_harness_notes/cups1213.md) | `v0.5` 系列前期小杯横评与中杯盲审、综述及微仓库交接实测记录 |

## 本地复现编译说明

每个正式报告子目录（`v0.5.0_r1/`、`v0.4.4_r1/`）均完全自包含，进入对应子目录后使用 `xelatex` 执行 2--3 轮编译即可复现 PDF（建议将中间产物输出至 `.latex-studio/` 等被 `.gitignore` 忽略的临时目录）。
