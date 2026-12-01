# GreatWall Agent 仪器科学工程架构说明（Instrument Science Engineering）

> **适用版本**：GreatWall Agent `v0.4.0`  
> **文档定位**：本文从零前提视角全面介绍 GreatWall Agent 的**仪器科学工程（Instrument Science Engineering，亦称“工造司”）**——即坚守纯粹科学边界、负责隔离测量、可观测性探针、强制使用手册交付、观测代码快照冻结、校准升版与一次性判别器自动退役的核心子系统。

---

## 1. 仪器科学工程要解决哪些实际问题？

1. **把评测脚本 Bug 误判为科学失败**：平台缺依赖、超时或脚本缺陷绝不能扣探索者预算或记入死胡同。
2. **硬编码单一标量打分**：纯解析证明（允许 0 判定器开局）、构造反例或复杂机理探索没有单一标量分数。
3. **目录哈希连坐导致交班拒绑**：写完正式观测后再写分析脚本或论文，绝不应使历史 `[Obs-###]` 失效。
4. **“僵尸仪器”与“翻源码猜接口”**：缺乏结构化使用手册会导致一线探索者根本不敢调用仪器。
5. **非科学“伪工具癌”与运行期基准漂移（`v0.4.0` 新增根治）**：前六轮实测中，探索者曾发工单要求仪器科编写“论文排版字数/禁词检查器/manifest 打包脚本”，甚至无故频繁升级正常运转的主评测器破坏跨代可比性。
6. **一次性判别器长程熵增（`v0.4.0` 新增根治）**：研讨会临时锻造的专项 `DISCRIMINATOR` 判别器在完成那一次冻结快照对拍后若永不退役，会越积越多，永久塞满后续每代探索者开局名录、`get_library_overview` 与每一个盲审沙箱。

**仪器科学工程的定位是坚守纯粹科学边界的“实验室测量与仪器部门”，绝不做文书打包苦力，也不让一次性判别器无限熵增。**

---

## 2. 核心设计公理、纯粹科学边界与《仪器使用手册》强制交付门禁

1. **极薄通用执行容器，学科逻辑插件化**：[`isolated_runner.py`](../../greatwall-v6up/core_python/evaluators/isolated_runner.py) 零学科硬编码，支持纯理论课题在 `Parse 0` 声明 **0 个判定器** 开局；统一支持 `VERDICT / PROBE / ENV` 三类插件。
2. **纯粹科学边界门禁与运行期主仪器稳定性契约（`v0.4.0` 硬约束）**：
   - **拦截非科学文书伪工单**：[`lifecycle_ops.py`](../../greatwall-v6up/core_python/mcp_server/control_plane/lifecycle_ops.py) 内核直接拦截要求开发“论文排版、字数检查、格式校验、manifest 打包脚本”的非科学工单（胶囊打包与大日志归集已由内核 `paper_capsule.py` 自动自愈）；
   - **运行期主仪器稳定性契约**：进入 `STAGE2_EVOLVE` 后，对已处于 `HEALTHY` 的主判据仪器（`VERDICT / ENV`），唯绑定真实 `INSTRUMENT_ERROR`（环境故障）或 `EXPLOIT`（评测漏洞封堵）工单方可升版，避免无故变动评测基准干扰跨代可比性；新增领域诊断工具一律以独立 `PROBE` 或共享 `SKILL_LEDGER` 提供。
3. **平台仪器故障对探索者绝对零处罚**：`INSTRUMENT_ERROR` 与 `INFRA_ERROR` 不扣预算、不进缓存、不记死胡同，同事务自动向 `works_engineer` 派修；同一仪器连续报错 **3 次** 自动熔断置 `UNHEALTHY`。
4. **工造司交付双硬门禁：校准集 100% 回归 + 《仪器使用手册》必填**：
   - `register_question_instrument` 与 `upgrade_instrument_with_calibration` 必须同时交付 `purpose_one_liner`（一句话简介）与结构化 `usage_manual_md`（候选制品输入契约、最小可复跑 `run_isolated_eval` 样例与 `spec` 说明、`tracks` 字段词典与排障要点），缺手册或传入未展开 Shell 字面量即被 Fail-Closed 拒登。
   - **高信噪比名录与按需精读**：`get_library_overview` 的纯净 `overview_md` 仅展示精炼单行名录（自动区分常驻主仪器与专项判别器）；调用前按需调 `get_library_entry(entry_id="INST:<instrument_id>")` 秒读完整手册（且支持历史已退役仪器手册溯源读取）。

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
- **`official`（正式凭证档）**：运行受控测试集，调用前必填 `>= 5` 字事前可证伪预期 `linguistic_prediction`，正常完成签发不可覆写的 `[Obs-###]`。
- **`heavy`（异步重计算档）**：提交瞬间冻结代码与仪器版本入队 `async_eval_jobs`，立即返回 `job_id`，支持崩溃续跑与幂等取回。

### 3.2 四元复合缓存与观测瞬间代码快照解耦
- **防脏缓存**：`cache_key = sha256(candidate_entry_sha256 + recursive_tools_dir_sha256 + spec_sha256(tier + data_slice_sha256) + instrument_sha256)`。
- **观测瞬间冻结快照（`frozen_code_snapshot_path`）**：每次 `official / heavy` 正常落库前，将当次入口文件与 `tools/` 原子冻结至 `$PLUGIN_DATA/workspaces/<ws_hash>/eval_artifacts/<obs_id>/code_snapshot/`，彻底解除探索者事后写分析脚本或整理论文导致的交班拒绑；盲审拉取手稿时同步将快照挂入 `submission/obs_snapshots/<obs_id>/`，并将活跃公开仪器连同 `usage_manual_md` 只读挂入 `submission/instruments_readonly/`（物理隔离 `_hidden_calibrations/`）。

---

## 4. 校准集回归、Stage B 重评与一次性判别器直测后自动退役

1. **自声明正/负校准集 100% 回归门禁**：任何 `VERDICT` 判定器注册或升版须附带 `_hidden_calibrations/` 中的校准集 JSON（坏样本 `CANDIDATE_ERROR`、已知作弊毒样本 `OK + FAIL`、合法金样本 `OK + PASS`），独立子进程 100% 匹配方可上线；仪器源码同步按版本冻结至 `instrument_snapshots/`。
2. **版本域隔离与诚实 Stage B 重评**：每条 `[Obs-###]` 永久绑定 `(instrument_id, instrument_version)`；升版时同事务将旧有效观测置 `PENDING_REVALIDATION` 并入队（受 `trg_obs_pending_reval_require_queue` 保护），由 `recompute_stage_b_only` 消费留存的 Stage A 输出重评（不兼容则诚实标 `INCOMPATIBLE`）。
3. **一次性 `DISCRIMINATOR` 判别器冻结快照直测与自动退役（`v0.4.0` 强化）**：
   - 研讨会 `DISCRIMINATOR` 工单显式点名 `target_node_ids`；工造司完成注册校准后，在 `resolve_works_ticket(instrument_id=...)` 中由 [`works_discriminator_eval.py`](../../greatwall-v6up/core_python/mcp_server/works_discriminator_eval.py) 直接对目标节点已冻结快照执行隔离对比评测，报告写入 `discriminator_eval_report_json` 直达下波研讨会账本（零伪探索节点、零谱系污染）；
   - **防长程熵增自动退役**：直测报告成功落库的同时，内核同事务将该一次性子题专用判别器自动置为 `is_active = 0` 退役（显式豁免 `question_id = 'ALL'` 或 `instrument_role = 'ENV'` 的通用基础环境），不再永久占据每代探索者开局名录、三书架概览与每个盲审沙箱；但历史手册与冻结源码仍可随时经 `get_library_entry("INST:<instrument_id>")` 溯源查阅！
4. **防洪报修与精确结案**：全院共享 `submit_works_ticket`（`INSTRUMENT_ERROR / PAIN_POINT / DUPLICATE_TOOL / EXPLOIT / DISCRIMINATOR` 五类，单会话限 2 单、同键合并），每单须凭明确 `resolution_note` 精确结案；公共复现脚本经 `update_skill_ledger` 实存校验收编入 `SKILL_LEDGER.json`。

---

## 5. 核心表与窄工具清单

- **核心 SQLite 表（6 张）**：`instruments`、`observations`、`probe_diagnostic_logs`、`async_eval_jobs`、`pending_revalidation_queue`、`works_engineering_queue`；硬触发器：`trg_obs_pending_reval_require_queue`。
- **角色窄工具**：`works_engineer` 独占 6 个（`get_works_engineering_queue`, `register_question_instrument`, `upgrade_instrument_with_calibration`, `recompute_stage_b_only`, `update_skill_ledger`, `resolve_works_ticket`）；`explorer` 独占 `run_isolated_eval`；全院共享 `submit_works_ticket`（全院注册表共 **8 角色 × 46 内核窄工具，`CONTRACTS_SCHEMA_VERSION = "0.4.0"`**）。
