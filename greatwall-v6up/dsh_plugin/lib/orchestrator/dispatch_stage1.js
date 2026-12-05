/**
 * GreatWall v0.3 Stage 1（Parse 0 启动对齐）派发单元：
 * 1.1 `works_engineer` 初始仪器锻造/核查确认；
 * 1.2 `external_surveyor` 外藏文献预建卡（物理零院内泄露）；
 * 1.3 通过控制面 `ensure_parse0_seed_trees` 按需补全首批正交学派与初始分支；
 * 1.4 `supervisory_committee` 签发 `PARSE0_GATE(PASSED)` 推进至 `STAGE2_EVOLVE`。
 * @module dsh-greatwall-v6up/orchestrator/dispatch_stage1
 */

export async function dispatchStage1Step(port, snap, sig) {
  if (snap.stage !== 'STAGE1_PARSE0') return { handled: false }

  if (!snap.parse0_signed) {
    port.recordEvent('waiting_parse0_signature', {})
    return { handled: true, waitMs: 500 }
  }

  const worksRunning = Boolean(port.isGovTaskRunning?.('stage1:works_check'))
  const surveyorRunning = Boolean(port.isGovTaskRunning?.('stage1:external_surveyor'))
  let launchedInThisTick = false

  // 1.1 科研仪器科初始仪器就绪核查（与 1.2 外藏学术建卡完全正交，支持并行启动！）
  if (!snap.stage1_works_checked && !worksRunning) {
    const missingInsts = snap.missing_initial_instruments || []
    if (missingInsts.length === 0 && typeof port.control === 'function') {
      const quickRes = await port.control('control_plane/mark_stage1_works_checked', { workspace_root: port.workspaceRoot }).catch(() => null)
      if (quickRes?.data?.stage1_works_checked) {
        port.recordEvent('stage1_works_fast_checked', { missingCount: 0 })
        return { handled: true }
      }
    }
    const stage1WorksItems = missingInsts.length > 0
      ? missingInsts.map((m, idx) => ({
          key: `works:stage1:${m.instrument_id || m.id || idx}`,
          beforeFp: `missing:${JSON.stringify(m)}|insts=${JSON.stringify(snap.active_instruments_fingerprint || [])}`,
        }))
      : [{ key: 'works:stage1:empty_check', beforeFp: 'unchecked:empty' }]
    const activeStage1Items = stage1WorksItems.filter((it) => !port.isBreakerOpen(it.key, it.beforeFp))

    if (activeStage1Items.length > 0) {
      port.launchGovTask('stage1:works_check', async () => {
        await port.spawnAndRunAgent({
          role: 'works_engineer',
          uiLabel: missingInsts.length > 0 ? `[科研仪器科] 初始仪器锻造 (${missingInsts.length}项)` : '[科研仪器科] Stage1 核查',
          shortTransaction: false,
          signal: sig,
          taskContextText: `### Parse 0 课题目标\n${snap.goal_and_completion_md || ''}\n### 待就绪初始仪器清单\n${JSON.stringify(missingInsts, null, 2)}`,
          prompt: missingInsts.length > 0
            ? `Stage 1 初始仪器锻造：请调 get_works_engineering_queue(question_id="ALL")，为声明的初始仪器 ${JSON.stringify(missingInsts)} 逐一编写脚本、校准集以及结构化《仪器使用手册》（purpose_one_liner + usage_manual_md 含接口契约、最小可跑样例与 tracks 指标词典），调用 register_question_instrument 完成激活。`
            : 'Stage 1 初始仪器核查：请调 get_works_engineering_queue(question_id="ALL") 确认后返回。',
        })
        const checkRes = await port.control('control_plane/mark_stage1_works_checked', { workspace_root: port.workspaceRoot })
        if (!checkRes?.data?.stage1_works_checked) {
          await port.evaluateBreakerAfterTask('works_engineer', activeStage1Items, (nextSnap) => {
            const m = new Map()
            if (!nextSnap?.stage1_works_checked) {
              const rem = nextSnap?.missing_initial_instruments || []
              if (rem.length > 0) {
                rem.forEach((x, i) => m.set(
                  `works:stage1:${x.instrument_id || x.id || i}`,
                  `missing:${JSON.stringify(x)}|insts=${JSON.stringify(nextSnap.active_instruments_fingerprint || [])}`,
                ))
              } else {
                m.set('works:stage1:empty_check', 'unchecked:empty')
              }
            }
            return m
          })
        }
      })
      launchedInThisTick = true
    }
  }

  // 1.2 对外采编员 external_surveyor 开局多流派学术文献预建卡（与 1.1 并行推进，物理零院内泄露）
  if (Number(snap.external_literature_count || 0) === 0 && !surveyorRunning) {
    const s1Key = 'stage1:external_surveyor'
    const s1Fp = 'ext_count=0'
    if (!port.isBreakerOpen(s1Key, s1Fp)) {
      port.launchGovTask('stage1:external_surveyor', async () => {
        await port.spawnAndRunAgent({
          role: 'external_surveyor',
          uiLabel: '[对外采编] 开局多流派学术建卡',
          shortTransaction: false,
          signal: sig,
          taskContextText: `### 公开研究课题背景\n${snap.goal_and_completion_md || ''}`,
          prompt: `Stage 1 开局外藏多流派建设：请围绕子题 ${JSON.stringify(snap.required_questions || [])} 的公开学术背景，优先调用受控学术检索工具 query_academic_sources（检索 OpenAlex / arXiv / Crossref / Wikipedia 并用 arxiv_id 提取开放全文公式），覆盖「经典基础界/不可能定理 + 至少 3 条互不正交的现代方法流派代表作」。严守『单卡对应单一权威文献、忠实摘录原文前提与算子公式、严禁自编未验证公式』，调用 publish_external_literature_card 逐张发布外藏参考卡（[R001], [R002], ...）。`,
        })
        await port.evaluateBreakerAfterTask('external_surveyor', [{ key: s1Key, beforeFp: s1Fp }], (nextSnap) => {
          const m = new Map()
          if (Number(nextSnap?.external_literature_count || 0) === 0) m.set(s1Key, 'ext_count=0')
          return m
        })
      })
      launchedInThisTick = true
    }
  }

  if (launchedInThisTick || worksRunning || surveyorRunning || port.isGovTaskRunning?.('stage1:logistics_init')) {
    return { handled: true, waitMs: 300 }
  }

  // 1.3 v0.3.3：按 Parse 0 seed_families 幂等建首批正交学派树并拉起首把铲子（彻底退役 logistics_coordinator）
  if (snap.questions_needing_branch?.length > 0 && typeof port.control === 'function') {
    const seedRes = await port.control('control_plane/ensure_parse0_seed_trees', { workspace_root: port.workspaceRoot }).catch(() => null)
    if (seedRes?.ok && ((seedRes.data?.created_families?.length || 0) > 0 || (seedRes.data?.spawned_nodes?.length || 0) > 0)) {
      port.recordEvent('stage1_parse0_seed_trees_created', {
        createdFamilies: seedRes.data.created_families || [],
        spawnedNodes: (seedRes.data.spawned_nodes || []).map((n) => n.node_id),
      })
      return { handled: true }
    }
  }

  // 1.4 裁决五：Python 确定性 PARSE0_GATE 硬门禁放行（取代原 supervisory_committee 空壳 LLM 会话，零 Token 毫秒级晋升 STAGE2_EVOLVE）
  if (typeof port.control === 'function') {
    const gateRes = await port.control('control_plane/pass_stage1_parse0_gate', { workspace_root: port.workspaceRoot }).catch(() => null)
    if (gateRes?.ok && gateRes?.data?.passed) {
      port.recordEvent('stage1_deterministic_gate_passed', {
        stage: gateRes.data.stage || 'STAGE2_EVOLVE',
        alertId: gateRes.data.alert_id || null,
      })
      return { handled: true }
    }
  }

  port.recordEvent('stage1_waiting_or_circuit_broken', {
    stage: snap.stage,
    stage1WorksChecked: Boolean(snap.stage1_works_checked),
    externalLiteratureCount: Number(snap.external_literature_count || 0),
    questionsNeedingBranch: snap.questions_needing_branch || [],
  })
  return { handled: true, waitMs: 500 }
}
