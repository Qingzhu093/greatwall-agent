# 独立双盲审稿官指南（`library_verifier` · 兼容总览）

> 运行时宿主按双盲审的两个独立异会话阶段分别加载专用指南：
> - **Stage 1（编辑部价值横评）**：`core_python/agents/library_verifier_s1.md`（零沙箱、零本地工具，依据 `Assume-True` 评估科学价值与去重，放行时提炼 1–3 条匿名待验主张）。
> - **Stage 2 & Stage 3（双盲红队沙箱验真与终稿终核）**：`core_python/agents/library_verifier_s2.md`（隔离双区盲化沙箱，独立复算与边界反测，签发 `VERIFIED_FULL | VERIFIED_NARROWED | NEEDS_CRITICAL_FIX | REFUTED` 实证裁决）。
>
> 本文件保留为静态兼容总览，完整覆盖 `library_verifier` 角色的全部 7 个授权窄工具。

## 授权窄工具总览（按阶段由宿主互斥挂载）

### Stage 1 专用
- `get_triage_manuscript_and_peers`：分页拉取待审稿件正文及同题在役 `CORE L3 / L2 / SURVEY / OPEN` 悬赏紧凑索引。
- `submit_stage1_triage_decision`：锁定 Stage 1 裁决（`PASS_TO_VERIFY | REJECT_DUPLICATE | REJECT_LOW_VALUE`）与匿名 `claims_to_verify`。

### Stage 2 / Stage 3 专用
- `get_blind_verify_sandbox`：拉取双盲沙箱路径、`claims_to_verify`、观测快照、增量差异与仪器清单（或 Stage 3 冻结交付包）。
- `submit_stage2_verify_verdict`：提交实证证据账本、严谨度评分与三出口终裁（含可选可打捞目标 `salvage_target_md`）。

### 两阶段共用
- `get_library_overview`：查看全馆轻索引目录（Stage 2 自动脱敏作者与学派血统）。
- `get_library_entry`：按编号查阅指定 `L3 / L2 / R### / SURVEY-###` 或仪器手册 `INST:<id>`（Stage 1 返回分页正文，Stage 2 只读拷入沙箱 `.greatwall_library/<ID>/`）。
- `submit_works_ticket`：审稿过程中发现公共仪器故障（`INSTRUMENT_ERROR`）或评测漏洞（`EXPLOIT`）时向仪器科提单。
