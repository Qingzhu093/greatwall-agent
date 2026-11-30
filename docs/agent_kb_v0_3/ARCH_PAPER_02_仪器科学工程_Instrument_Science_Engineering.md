# GreatWall Agent 仪器科学工程架构说明（Instrument Science Engineering）

> **适用版本**：GreatWall Agent `v0.3.4`  
> **文档定位**：本文从零前提视角全面介绍 GreatWall Agent 的**仪器科学工程（Instrument Science Engineering，亦称“工造司”）**——即负责科学测量、隔离执行、可观测性探针、防作弊校准与观测代码快照冻结的核心子系统。

---

## 1. 仪器科学工程要解决哪些实际问题？

1. **把评测脚本自身的 Bug 误判为“科学猜想失败”**：评测器缺依赖、漏处理边界或底座超时若直接记为探索者失败，会冤杀正确的科学路线。
2. **在底座硬编码单一标量打分**：纯解析定理证明（开局可能 0 判定器）、构造性反例或多目标物理守恒律仿真根本不存在单一标量分数。
3. **调试与正式提交入口割裂**：平时看终端打印、正式交卷换另一套正则抓分，会白耗大量算力排查格式错位。
4. **目录哈希连坐导致“实验白跑、交班拒绑”**：若要求 70% 交班时的 `tools/` 哈希与几小时前跑正式实验时完全相同，探索者事后多写一个画图或分析脚本就会导致历史正式观测全部失效。
5. **盲审缺乏公开仪器只读复跑手段 & 升版静默批量关单**：若盲审官看不到公开仪器代码，就难以在独立沙箱内重现和揪出钻空子作弊（Reward Hacking）；若仪器升级时无备注批量关闭全部工单，前线便无从知晓具体需求是否已解决。
6. **僵尸仪器与“不敢用、不想翻源码猜接口”**：第五轮实测 14 台活跃仪器中 **8 台 `obs = 0`（57% 僵尸仪器）**——探索者既看不到调用说明书，也不愿翻源码猜接口；研讨会点名锻造的 4 台判别器上线后同样无人回跑。**根治方向不是派发 `DISCRIMINATOR_RUN` 探索伪节点**（为跑一次 10 秒判别脚本专门拉起整套 `Explorer + Companion` 走完 `0%→37%→52%→70%`，既白烧十万 Token 又在学派谱系树里生出无科学增量的“跑腿杂务代”），而是把《仪器使用手册》做成硬门禁、把判别直测收归工造司。

**仪器科学工程的定位是实验室里的“仪器与测量部门”，而非硬造分数的裁判。**

---

## 2. 核心设计公理、统一仪器插件协议与《仪器使用手册》强制交付门禁

1. **极薄通用执行容器，学科逻辑全部插件化**：[`isolated_runner.py`](../../greatwall-v6up/core_python/evaluators/isolated_runner.py) 零学科硬编码，支持纯理论题在 `Parse 0` 声明 **0 个判定器** 开局。
2. **优先建设高分辨率诊断探针（`PROBE`）**：除产出 `PASS / FAIL / UNDECIDED` 的正式判定器（`VERDICT`）和仿真环境（`ENV`）外，鼓励通过 `PROBE` 输出多维误差分布、守恒残差阶数与耗时剖面。
3. **平台仪器故障对探索者绝对零处罚**：`INSTRUMENT_ERROR` 与 `INFRA_ERROR` 不扣探索者预算、不进缓存、不记死胡同，同事务自动向 `works_engineer` 派修；同一仪器连续报错 **3 次** 自动熔断置 `UNHEALTHY`。
4. **工造司交付双硬门禁：代码过校准 + 《仪器使用手册》必填（缺手册物理拒登）**：`register_question_instrument` 与 `upgrade_instrument_with_calibration` 的 `purpose_one_liner` 与 `usage_manual_md` 为**必填参数**（校验不通过直接 `ERR_INVALID_INPUT` 拒登），**强制同时交付结构化说明**——
   - **L0 名录层**：`purpose_one_liner`（$\le 120$ 字：测什么物理量/数学性质、适用场景）；
   - **L2 完整手册（`usage_manual_md`）**：① 候选制品输入契约（函数签名 / 文件路径 / JSON 格式）；② 最小可直接复跑的 `run_isolated_eval` 调用样例与 `spec` 参数说明；③ 返回 `tracks` 字段词典与常见 `CANDIDATE_ERROR` 排障要点。
5. **三层 Pull 消费协议**：探索者开局 L0 只见精简仪器一句话名录（随节点 L0 骨架视图下发），调用前按需 L2 Pull 完整手册（`get_library_entry(entry_id="INST:<instrument_id>")` 秒读），即插即用，绝不把源码或全量手册塞进开局上下文。公共复现探针仍由 `update_skill_ledger` 经 No-File 实存校验并登记 `usage_summary` 后收编入 `SKILL_LEDGER.json`。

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
- **与双区盲审沙箱的无缝衔接（`v0.3.4` 强化）**：盲审拉取手稿时，内核同时将绑定观测的冻结快照只读挂载至 `submission/obs_snapshots/<obs_id>/`，并将本题活跃公开仪器源码连同 `purpose_one_liner` 与 `usage_manual_md`（物理剥离外部 `_hidden_calibrations/` 隐藏校准集）只读挂载至 **`submission/instruments_readonly/`**——盲审官既能逐字节核对“论文附录代码 vs 当时实跑代码”，又能在可写的 `reviewer_scratch/` 中无副作用地导入公开仪器构造极端输入排查刷分作弊！

---

## 4. 自声明校准集回归、版本域重评、判别器冻结快照直测与精确工单闭环

1. **自声明正/负校准集 100% 回归门禁**：任何 `VERDICT` 判定器注册或升版（`upgrade_instrument_with_calibration`），必须附带存放在 `_hidden_calibrations/` 的校准集 JSON（涵盖坏样本 `CANDIDATE_ERROR`、已知作弊毒样本 `OK + FAIL` 与合法金样本 `OK + PASS`），独立子进程逐条实跑 **100% 匹配声明预期** 方可上线。
2. **版本域隔离与诚实 Stage B 重评**：每条 `[Obs-###]` 永久绑定 `(instrument_id, instrument_version)`；仪器升版时同事务将旧有效观测置 `PENDING_REVALIDATION` 并入队（受触发器 `trg_obs_pending_reval_require_queue` 保护），由 `recompute_stage_b_only` 消费留存的 Stage A 输出重评（旧单置 `SUPERSEDED_REVALIDATED` 永不覆盖，字段不兼容则诚实标 `INCOMPATIBLE`）。
3. **防洪报修与精确结案纪律**：全院共享 `submit_works_ticket`（支持 `INSTRUMENT_ERROR / PAIN_POINT / DUPLICATE_TOOL / EXPLOIT / DISCRIMINATOR` 五类工单，同键合并、单会话限 2 单）；升级仪器时仅允许结案 `resolved_ticket_ids` 显式点名的工单，其余工单须逐条调用 `resolve_works_ticket` 填写非空 `resolution_note` 精确结案；公共复现脚本由 `update_skill_ledger` 核验实存后收编。
4. **判别器上线即对冻结快照直测（零探索槽占用、零谱系污染）**：
   - 研讨会 `DISCRIMINATOR` 工单支持显式点名待横向鉴别的目标节点列表 `target_node_ids`（其候选代码快照早已冻结在库）；
   - 工造司完成该判别仪器注册与校准的同时（`resolve_works_ticket` 传入 `instrument_id`），直接调用底层 `isolated_runner` 对 `target_node_ids` 的冻结快照（优先取最新有效观测 `frozen_code_snapshot_path`，回退节点 `retained_snapshot_abs_path`）执行一次受控评测，客观对比结果持久化至 `discriminator_eval_report_json` 附入结案回执并直达下波研讨会账本；
   - 对于后续新代码，各树探索者凭《仪器使用手册》在常规主线节点中自然调用，**绝不为此派发探索伪节点**。
   - **仪器源码按版本冻结归档**：升版时同步冻结至不可变快照目录（`instrument_snapshots/`），防止同路径连续升版串版本。

---

## 5. 核心表与窄工具清单

- **核心 SQLite 表（6 张）**：`instruments`、`observations`、`probe_diagnostic_logs`、`async_eval_jobs`、`pending_revalidation_queue`、`works_engineering_queue`；硬触发器：`trg_obs_pending_reval_require_queue`。
- **`v0.3.4` 新增字段**：`instruments.purpose_one_liner` 与 `instruments.usage_manual_md`（`NOT NULL DEFAULT ''`，由 `schema_v034` 无损热迁移注入）；`works_engineering_queue.target_node_ids_json` 与 `works_engineering_queue.discriminator_eval_report_json` 分别承载判别目标清单与直测对比回执；仪器源码按版本冻结归档至 `$PLUGIN_DATA/workspaces/<ws_hash>/instrument_snapshots/`。
- **角色窄工具**：`works_engineer` 独占 6 个（`get_works_engineering_queue`, `register_question_instrument`, `upgrade_instrument_with_calibration`, `recompute_stage_b_only`, `update_skill_ledger`, `resolve_works_ticket`）；`explorer` 独占 `run_isolated_eval`；全院共享 `submit_works_ticket`。全院注册表共 **8 角色 × 45 内核窄工具**（`CONTRACTS_SCHEMA_VERSION = "0.3.4"`），其中 `external_surveyor` 专属的 `query_academic_sources` 为受控学术检索引擎，与本子系统物理隔离。
