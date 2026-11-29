# GreatWall Agent 仪器科学工程架构说明（Instrument Science Engineering）

> **适用版本**：GreatWall Agent `v0.3.3`  
> **文档定位**：本文从零前提视角全面介绍 GreatWall Agent 的**仪器科学工程（Instrument Science Engineering，亦称“工造司”）**——即负责科学测量、隔离执行、可观测性探针、防作弊校准与观测代码快照冻结的核心子系统。

---

## 1. 仪器科学工程要解决哪些实际问题？

1. **把评测脚本自身的 Bug 误判为“科学猜想失败”**：评测器缺依赖、漏处理边界或底座超时若直接记为探索者失败，会冤杀正确的科学路线。
2. **在底座硬编码单一标量打分**：纯解析定理证明（开局可能 0 判定器）、构造性反例或多目标物理守恒律仿真根本不存在单一标量分数。
3. **调试与正式提交入口割裂**：平时看终端打印、正式交卷换另一套正则抓分，会白耗大量算力排查格式错位。
4. **目录哈希连坐导致“实验白跑、交班拒绑”**：若要求 70% 交班时的 `tools/` 哈希与几小时前跑正式实验时完全相同，探索者事后多写一个画图或分析脚本就会导致历史正式观测全部失效。
5. **盲审缺乏公开仪器只读复跑手段 & 升版静默批量关单**：若盲审官看不到公开仪器代码，就难以在独立沙箱内重现和揪出钻空子作弊（Reward Hacking）；若仪器升级时无备注批量关闭全部工单，前线便无从知晓具体需求是否已解决。

**仪器科学工程的定位是实验室里的“仪器与测量部门”，而非硬造分数的裁判。**

---

## 2. 核心设计公理与统一仪器插件协议

1. **极薄通用执行容器，学科逻辑全部插件化**：[`isolated_runner.py`](../../greatwall-v6up/core_python/evaluators/isolated_runner.py) 零学科硬编码，支持纯理论题在 `Parse 0` 声明 **0 个判定器** 开局。
2. **优先建设高分辨率诊断探针（`PROBE`）**：除产出 `PASS / FAIL / UNDECIDED` 的正式判定器（`VERDICT`）和仿真环境（`ENV`）外，鼓励通过 `PROBE` 输出多维误差分布、守恒残差阶数与耗时剖面。
3. **平台仪器故障对探索者绝对零处罚**：`INSTRUMENT_ERROR` 与 `INFRA_ERROR` 不扣探索者预算、不进缓存、不记死胡同，同事务自动向 `works_engineer` 派修；同一仪器连续报错 **3 次** 自动熔断置 `UNHEALTHY`。

所有仪器遵循唯一 Python 签名（经 [`base_instrument.py`](../../greatwall-v6up/core_python/evaluators/base_instrument.py) 强类型校验）：

```python
def evaluate(artifact: Any, spec: dict, tier: str) -> dict:
    # 必须通过 base_instrument.get_public_input(spec) 安全读取公开平台数据
    return {
        "status":  "OK" | "CANDIDATE_ERROR" | "INSTRUMENT_ERROR" | "INFRA_ERROR",
        "verdict": "PASS" | "FAIL" | "UNDECIDED" | None,        # PROBE 与非 OK 恒为 None
        "tracks":  dict[str, float | int | str | bool | None],  # 0..N 维非标量结构化观测
        "details": str,                                         # 结构化诊断说明
    }
```

---

## 3. 三档同码评测、四元复合缓存与观测瞬间代码快照

### 3.1 同一份候选代码的三种调用档位（`run_isolated_eval`）
- **`probe`（快速诊断档）**：高频调试，仅写 `probe_diagnostic_logs`，不污染正式 `observations`。
- **`official`（正式凭证档）**：运行受控测试集，调用前必填 `>=5` 字可证伪事前预期 `linguistic_prediction`，正常完成签发不可覆写的 `[Obs-###]`。
- **`heavy`（异步重计算档）**：提交瞬间冻结代码与当前仪器版本入队 `async_eval_jobs`，立即返回 `job_id`，支持崩溃重启续跑与幂等取回。

### 3.2 四元复合缓存与观测瞬间代码快照解耦
- **严格防脏缓存**：`cache_key = sha256(candidate_entry_sha256 + recursive_tools_dir_sha256 + spec_sha256(tier + data_slice_sha256) + instrument_sha256)`。
- **观测瞬间冻结快照（`frozen_code_snapshot_path`）**：每次 `official / heavy` 正常落库前，将当次入口文件与 `tools/` 目录原子冻结至 `$PLUGIN_DATA/workspaces/<ws_hash>/eval_artifacts/<obs_id>/code_snapshot/`。探索者此后在工作树继续增写分析脚本、画图工具或起草 `papers/<slug>/` 论文包，**完全不影响该 `[Obs-###]` 在交班与投稿中的合法绑定**。
- **与双区盲审沙箱的无缝衔接（`v0.3.3` 增强）**：盲审拉取手稿时，内核同时将绑定观测的冻结快照只读挂载至 `submission/obs_snapshots/<obs_id>/`，并将本题活跃公开仪器源码（物理剥离外部 `_hidden_calibrations/` 隐藏校准集）只读挂载至 **`submission/instruments_readonly/`**——盲审官既能逐字节核对“论文附录代码 vs 当时实跑代码”，又能在可写的 `reviewer_scratch/` 中无副作用地导入公开仪器构造极端输入排查刷分作弊！

---

## 4. 自声明校准集回归、版本域重评与精确工单闭环

1. **自声明正/负校准集 100% 回归门禁**：任何 `VERDICT` 判定器注册或升版（`upgrade_instrument_with_calibration`），必须附带存放在 `_hidden_calibrations/` 的校准集 JSON（涵盖坏样本 `CANDIDATE_ERROR`、已知作弊毒样本 `OK + FAIL` 与合法金样本 `OK + PASS`），独立子进程逐条实跑 **100% 匹配声明预期** 方可上线。
2. **版本域隔离与诚实 Stage B 重评**：每条 `[Obs-###]` 永久绑定 `(instrument_id, instrument_version)`；仪器升版时同事务将旧有效观测置 `PENDING_REVALIDATION` 并入队（受触发器 `trg_obs_pending_reval_require_queue` 保护），由 `recompute_stage_b_only` 消费留存的 Stage A 输出重评（旧单置 `SUPERSEDED_REVALIDATED` 永不覆盖，字段不兼容则诚实标 `INCOMPATIBLE`）。
3. **防洪报修与精确结案纪律**：全院共享 `submit_works_ticket`（支持 `INSTRUMENT_ERROR / PAIN_POINT / DUPLICATE_TOOL / EXPLOIT / DISCRIMINATOR` 五类工单，同键合并、单会话限 2 单）；升级仪器时仅允许结案 `resolved_ticket_ids` 显式点名的工单，其余工单须逐条调用 `resolve_works_ticket` 填写非空 `resolution_note` 精确结案；公共复现脚本由 `update_skill_ledger` 核验实存后收编。

---

## 5. 核心表与窄工具清单

- **核心 SQLite 表（6 张）**：`instruments`、`observations`、`probe_diagnostic_logs`、`async_eval_jobs`、`pending_revalidation_queue`、`works_engineering_queue`；硬触发器：`trg_obs_pending_reval_require_queue`。
- **角色窄工具**：`works_engineer` 独占 6 个（`get_works_engineering_queue`, `register_question_instrument`, `upgrade_instrument_with_calibration`, `recompute_stage_b_only`, `update_skill_ledger`, `resolve_works_ticket`）；`explorer` 独占 `run_isolated_eval`；全院共享 `submit_works_ticket`。
