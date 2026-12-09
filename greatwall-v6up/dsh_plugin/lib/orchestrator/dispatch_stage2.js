/**
 * GreatWall v0.3 Stage 2 并发探索与科研工程调度派发单元：
 * - 彻底移除原五车道停滞重排与 supervisory_committee 周期性心跳审计（裁决 3 / 裁决 6）；
 * - 接入宏观大外环四拍脉冲 `WaveConferenceRunner`（裁决 5）；
 * - 外藏查新派发给 `external_surveyor`，Stage 3 导出派发给零外网 `library_chronicler`；
 * - 探索者派发支持 `maxWorkers` 普通槽 + `+1` 人类优先保留槽。
 * @module dsh-greatwall-v6up/orchestrator/dispatch_stage2
 */
import {
  buildReviewItemFingerprints,
  buildSurveyItemFingerprints,
  buildTriageItemFingerprints,
  buildWaveConferenceFingerprints,
  buildWorksItemFingerprints,
  selectDispatchableExplorers,
} from './circuit_breaker.js'
import {
  recordPendingHandoff,
  runHandoffWithCompanion,
  runPreSpawnBriefingWithCompanion,
} from '../pair_lifecycle.js'
import { assertValidBlindSandboxResult } from './runtime_port.js'
import { computeWorkspaceHash } from '../telemetry.js'

export function dispatchPendingHandoffRecoveries(port, snap, sig) {
  let dispatchedSomething = false
  for (const pnode of snap.pending_handoff_nodes || []) {
    if (port.isExplorerRunning(pnode.node_id)) continue
    const recKey = `recover:${pnode.node_id}`
    const recFp = `${pnode.pending_handoff_mode}:${pnode.updated_at || ''}`
    if (port.isBreakerOpen(recKey, recFp)) continue
    const persistedSummary = String(pnode.explorer_summary_md || '').trim()
    const pendingMode = String(pnode.pending_handoff_mode || '').toUpperCase()
    const isSealMode = pendingMode === 'HANDOFF_SEAL'
    const effMode = isSealMode && persistedSummary ? 'HANDOFF_SEAL' : 'CRASH_RECOVERY'
    const effReason = isSealMode && !persistedSummary
      ? 'host_restart_before_summary_persisted'
      : (pnode.pending_handoff_reason || 'host_restart_recovery')

    if (port.launchGovTask(`recover_handoff:${pnode.node_id}`, async () => {
      await runHandoffWithCompanion(port, pnode, {
        mode: effMode,
        explorerSummaryText: persistedSummary,
        interruptReason: effReason,
        signal: sig,
      })
      await port.evaluateBreakerAfterTask(
        'lineage_companion',
        [{ key: recKey, beforeFp: recFp }],
        (nextSnap) => new Map(
          (nextSnap?.pending_handoff_nodes || []).map((n) => [
            `recover:${n.node_id}`,
            `${n.pending_handoff_mode}:${n.updated_at || ''}`,
          ]),
        ),
      )
    })) {
      dispatchedSomething = true
    }
  }

  // 人类显式授权提前交班且已退出探索循环的节点（EARLY_HANDOFF_READY）：直接由伴随助手走 HANDOFF_SEAL 封存收口
  for (const enode of snap.early_handoff_nodes || []) {
    if (!enode?.node_id || port.isExplorerRunning(enode.node_id)) continue
    const ehKey = `early_handoff:${enode.node_id}`
    const ehFp = `early:${enode.node_id}:${enode.control_generation || 1}:${enode.updated_at || ''}`
    if (port.isBreakerOpen(ehKey, ehFp)) continue
    if (port.launchGovTask(ehKey, async () => {
      const persistedSummary = String(enode.explorer_summary_md || '').trim()
      const summaryMd = persistedSummary || '（人类已从暂停接管态显式授权提前交班封存，请以工作树工件与最新正式观测收据为准）'
      await recordPendingHandoff((method, params) => port.control(method, params), {
        workspaceRoot: port.workspaceRoot,
        nodeId: enode.node_id,
        mode: 'HANDOFF_SEAL',
        explorerSummaryMd: summaryMd,
        reason: 'EARLY_HANDOFF_AUTHORIZED',
      })
      await runHandoffWithCompanion(port, enode, {
        mode: 'HANDOFF_SEAL',
        explorerSummaryText: summaryMd,
        interruptReason: 'EARLY_HANDOFF_AUTHORIZED',
        signal: sig,
      })
      await port.evaluateBreakerAfterTask(
        'lineage_companion',
        [{ key: ehKey, beforeFp: ehFp }],
        (nextSnap) => new Map(
          (nextSnap?.early_handoff_nodes || []).map((n) => [
            `early_handoff:${n.node_id}`,
            `early:${n.node_id}:${n.control_generation || 1}:${n.updated_at || ''}`,
          ]),
        ),
      )
    })) {
      dispatchedSomething = true
    }
  }
  return dispatchedSomething
}

const _STAGE1_TRIAGE_MCP_TOOLS = [
  'get_triage_manuscript_and_peers',
  'get_library_overview',
  'get_library_entry',
  'submit_stage1_triage_decision',
  'submit_works_ticket',
]
export const STAGE2_VERIFY_MCP_TOOLS = [
  'get_blind_verify_sandbox',
  'get_library_overview',
  'get_library_entry',
  'submit_stage2_verify_verdict',
  'submit_works_ticket',
]
const _STAGE2_VERIFY_MCP_TOOLS = STAGE2_VERIFY_MCP_TOOLS

/**
 * 颠倒双盲审物理异会话调度（v0.4.2-alpha.2）：
 * - `STAGE1_TRIAGE`：零沙箱、零原生工具（`allowedNativeOverride: []`）、纯 MCP 分页编辑部价值横评，锁盘即结束会话；
 * - `STAGE2_BLIND_VERIFY`：全新空白盲化异会话 + 双区沙箱独立红队复验，无论成败都在 `finally` 物理清理沙箱。
 */
export async function runBlindReviewWithSandbox(port, rev, sig, reviewFp = '') {
  const reviewId = String(rev?.review_id || '')
  const status = String(rev?.review_status || '').toUpperCase()
  const key = `review:${reviewId}`
  const beforeFp = reviewFp || `rev:${reviewId}:${status}`
  const items = [{ key, beforeFp }]

  if (status === 'STAGE1_TRIAGE') {
    let s1Res = null
    try {
      const triageSid = `gw_tri_${reviewId}_${Math.random().toString(16).slice(2, 8)}`
      s1Res = await port.spawnAndRunAgent({
        role: 'library_verifier',
        promptKey: 'library_verifier_s1',
        sessionId: triageSid,
        questionId: rev.question_id,
        reviewId,
        allowedNativeOverride: [],
        allowedMcpOverride: _STAGE1_TRIAGE_MCP_TOOLS,
        uiLabel: `[编辑部价值横评] ${rev.question_id || ''} ${reviewId}`.trim(),
        shortTransaction: true,
        signal: sig,
        taskContextText: `### Stage 1 编辑部价值横评（零沙箱 · 零原生工具 · 纯 MCP 分页）\n- review_id: \`${reviewId}\` | question_id: \`${rev.question_id || ''}\``,
        prompt: `请执行审稿单 ${reviewId} (${rev.question_id}) 的 Stage 1 编辑部价值横评：先调 get_triage_manuscript_and_peers(review_id="${reviewId}")（若 paper_has_more=true 请按 next_paper_offset 翻页读全；同时对照 peer_core_l3_catalog / peer_l2_catalog / peer_surveys，如需展开精读请调 get_library_overview / get_library_entry）。按 Assume-True 原则暂假设文内数据与计算无误，专注评估科学价值与增量——若确有实质突破送核心审（CORE_L3），若属扎实的本树阶段性推进或重要反例送树级审（TREE_VERIFIED），若即便数字全真也只是复述已知、边角微调或自我审计则果断退稿（REJECT_LOW_VALUE / REJECT_DUPLICATE）；最后调 submit_stage1_triage_decision 锁定裁决。`,
      })
    } finally {
      await port.evaluateBreakerAfterTask('library_verifier', items, buildReviewItemFingerprints, {
        skipOnTransientNetwork: Boolean(s1Res?.transientNetworkFailure),
      }).catch(() => {})
    }
    return
  }

  let s2Res = null
  let keepSandboxForResume = false
  try {
    const staged = await port.control('control_plane/stage_blind_sandbox', {
      workspace_root: port.workspaceRoot, review_id: reviewId,
    })
    const sandboxPath = assertValidBlindSandboxResult(staged, reviewId, port.workspaceRoot)
    const wsTag = port.workspaceRoot ? computeWorkspaceHash(port.workspaceRoot).slice(0, 8) : 'ws'
    const detVerifierSid = `gw_ver_${wsTag}_${reviewId}`
    const runner = typeof port.resumeOrSpawnAgent === 'function' ? port.resumeOrSpawnAgent : port.spawnAndRunAgent
    s2Res = await runner({
      role: 'library_verifier',
      promptKey: 'library_verifier_s2',
      sessionId: detVerifierSid,
      questionId: rev.question_id,
      reviewId,
      sandboxAbsPath: sandboxPath,
      allowedMcpOverride: _STAGE2_VERIFY_MCP_TOOLS,
      uiLabel: `[盲化红队验真] ${rev.question_id || ''} ${reviewId}`.trim(),
      shortTransaction: true,
      archiveOnComplete: false,
      signal: sig,
      taskContextText: `### Stage 2 独立空白真双盲沙箱目录（作者/学派/源树与 Stage 1 评分分档已物理盲化；允许只读查脱敏已发表馆藏与工具手册）\n- sandbox_abs_path: \`${sandboxPath}\``,
      prompt: `请对审稿单 ${reviewId} (${rev.question_id}) 执行 Stage 2 真双盲沙箱实证验真：先调 get_blind_verify_sandbox(review_id="${reviewId}")，逐条核验 claims_to_verify（退修重投请重点核对 previous_revision_requests 与 submission/INCREMENTAL_DIFF.md；若稿件引用了已发表 L3/L2/R### 前置定理，可调 get_library_overview / get_library_entry 只读核查其成立域是否被越界使用）。独立复跑校验完毕后，调 submit_stage2_verify_verdict 给出实证裁决：VERIFIED_FULL / VERIFIED_NARROWED（直接过审）、NEEDS_CRITICAL_FIX（指出 1–3 条硬伤退回定向修补）、或 REFUTED（主结论证伪入 L2；若废稿中确含独立严密且有单独价值的局部引理/反例/方法，直接把打捞目标写进 \`salvage_target_md\` 字段，系统会自动派独立打捞单，无需再调其他工具）。`,
    })
    keepSandboxForResume = Boolean(s2Res?.transientNetworkFailure || sig?.aborted)
  } finally {
    if (!keepSandboxForResume) {
      await port.control('control_plane/cleanup_blind_sandbox', {
        workspace_root: port.workspaceRoot, review_id: reviewId,
      }).catch(() => {})
    }
    await port.evaluateBreakerAfterTask('library_verifier', items, buildReviewItemFingerprints, {
      skipOnTransientNetwork: Boolean(s2Res?.transientNetworkFailure),
    }).catch(() => {})
  }
}

export async function dispatchStage2Step(port, snap, sig, maxConcurrentWorkers = null) {
  let dispatchedSomething = false
  const closureSt = snap?.closure_state?.status || 'OPEN'

  // 1) PRE_SPAWN 同节点确定性伴随写看板
  let availBriefSlots = port.getAvailableBriefSlots(snap, maxConcurrentWorkers)
  for (const node of snap.explorers_needing_briefing || []) {
    if (availBriefSlots <= 0) break
    const bKey = `brief:${node.node_id}`
    const bFp = `brief:${node.node_id}:${node.updated_at || ''}`
    if (port.isBreakerOpen(bKey, bFp)) continue
    if (port.launchGovTask(bKey, async () => {
      await runPreSpawnBriefingWithCompanion(port, node, { signal: sig })
      await port.evaluateBreakerAfterTask('lineage_companion', [{ key: bKey, beforeFp: bFp }], (nextSnap) =>
        new Map((nextSnap?.explorers_needing_briefing || []).map((n) => [`brief:${n.node_id}`, `brief:${n.node_id}:${n.updated_at || ''}`])),
      )
    })) {
      dispatchedSomething = true
      availBriefSlots -= 1
    }
  }

  // 2) 对外文献查新请求响应（external_surveyor，物理零院内泄露）
  const surveyFpMap = buildSurveyItemFingerprints(snap)
  const activeSurveyItems = []
  for (const [k, fp] of surveyFpMap.entries()) {
    if (!port.isBreakerOpen(k, fp)) activeSurveyItems.push({ key: k, beforeFp: fp, reqId: k.slice('survey:'.length) })
  }
  if (activeSurveyItems.length > 0) {
    const reqIds = activeSurveyItems.map((it) => it.reqId)
    if (port.launchGovTask('survey:pending', async () => {
      await port.spawnAndRunAgent({
        role: 'external_surveyor',
        uiLabel: `[对外采编] 响应查新 (${reqIds.length}单)`,
        shortTransaction: false,
        signal: sig,
        prompt: `待采编外部查新单 ${JSON.stringify(reqIds)} 已就绪，请先调 get_survey_requests(question_id="ALL")：找到真实来源则调 publish_external_literature_card(outcome="CARD_PUBLISHED", ...) 入库 [R###]；客观无解则调 outcome="UNAVAILABLE_REPORT" 诚实结案，严禁造伪卡。`,
      })
      await port.evaluateBreakerAfterTask('external_surveyor', activeSurveyItems, buildSurveyItemFingerprints)
    })) {
      dispatchedSomething = true
    }
  }

  // 3) 科研仪器科：熔断修复 / 痛点 / 反作弊 EXPLOIT / 鉴别仪器 DISCRIMINATOR / Stage B 离线重评
  const worksFpMap = buildWorksItemFingerprints(snap)
  const activeWorksItems = []
  for (const [k, fp] of worksFpMap.entries()) {
    if (!port.isBreakerOpen(k, fp)) activeWorksItems.push({ key: k, beforeFp: fp })
  }
  if (activeWorksItems.length > 0) {
    const unhealthyInsts = (snap.unhealthy_instruments || []).filter(
      (i) => !port.isBreakerOpen(`works:inst:${i.instrument_id}`, worksFpMap.get(`works:inst:${i.instrument_id}`) || ''),
    )
    const activeTickets = (snap.open_works_tickets || []).filter(
      (t) => !port.isBreakerOpen(`works:ticket:${t.ticket_id}`, worksFpMap.get(`works:ticket:${t.ticket_id}`) || ''),
    )
    if (port.launchGovTask('works:queue', async () => {
      await port.spawnAndRunAgent({
        role: 'works_engineer',
        uiLabel: unhealthyInsts.length > 0
          ? `[科研仪器科] 熔断抢修 (${unhealthyInsts.map((i) => i.instrument_id).join(',')})`
          : `[科研仪器科] 工单与重评 (${activeWorksItems.length}项)`,
        shortTransaction: false,
        signal: sig,
        taskContextText: [
          unhealthyInsts.length > 0 ? `### 连续报错熔断仪器\n${JSON.stringify(unhealthyInsts, null, 2)}` : '',
          activeTickets.length > 0 ? `### 需处置工单列表\n${JSON.stringify(activeTickets.map((t) => ({ ticket_id: t.ticket_id, type: t.ticket_type })))}` : '',
        ].filter(Boolean).join('\n\n'),
        prompt: '请调 get_works_engineering_queue(question_id="ALL") 处理熔断仪器、EXPLOIT/DISCRIMINATOR/PAIN_POINT 工单与 pending_revalidation 队列；每条处理完毕的工单须显式调用 resolve_works_ticket 结案。',
      })
      await port.evaluateBreakerAfterTask('works_engineer', activeWorksItems, buildWorksItemFingerprints)
    })) {
      dispatchedSomething = true
    }
  }

  // 4) v0.3.3 多游标学派树前沿池自动补槽 + 空子题 0 末端冷启动脉冲研讨会（彻底退役 logistics_coordinator）
  if (Number(snap.open_frontier_leads_count || 0) > 0 && typeof port.control === 'function') {
    const recRes = await port.control('control_plane/reconcile_tree_spawns', { workspace_root: port.workspaceRoot }).catch(() => null)
    if (recRes?.ok && (recRes.data?.spawned_nodes?.length || 0) > 0) {
      port.recordEvent('stage2_tree_frontier_reconciled', {
        spawned: recRes.data.spawned_nodes.map((n) => n.node_id),
      })
      dispatchedSomething = true
    }
  }
  const coldStartQs = snap.questions_needing_cold_start_conference || []
  const allFamilies = Array.isArray(snap.method_families) ? snap.method_families : []
  for (const qid of coldStartQs) {
    const csKey = `cold_start_wave:${qid}`
    const csFp = `cold:${qid}`
    if (port.isBreakerOpen(csKey, csFp) || typeof port.control !== 'function') continue
    const dormantFams = allFamilies.filter((f) => String(f?.question_id || '') === String(qid) && String(f?.family_status || 'ACTIVE') === 'ACTIVE')
    const agendaText = dormantFams.length > 0
      ? `子题 ${qid} 当前所有既有学派树（${dormantFams.map((f) => f.family_id).join(', ')}）均处于休耕状态（活跃槽位为 0），请按研讨会流程评估是否恢复既有树槽位（SET_TREE_SLOTS）、开辟新正交树（OPEN_NEW_TREE）或优雅止盈收敛（CONVERGE_SUBPROBLEM）。`
      : `子题 ${qid} 当前尚无活跃学派树，请作为 0 末端冷启动脉冲研讨会直入 ADJUDICATING 开拓首批 2–3 棵正交学派树（OPEN_NEW_TREE）。`
    if (port.launchGovTask(csKey, async () => {
      await port.control('control_plane/open_wave_conference', {
        workspace_root: port.workspaceRoot,
        question_id: qid,
        force: true,
        human_agenda_md: agendaText,
      }).catch(() => {})
      await port.evaluateBreakerAfterTask('conference_chair', [{ key: csKey, beforeFp: csFp }], (nextSnap) =>
        new Map((nextSnap?.questions_needing_cold_start_conference || []).map((q) => [`cold_start_wave:${q}`, `cold:${q}`])),
      )
    })) {
      dispatchedSomething = true
    }
  }

  // 5) 独立空白沙箱两阶段盲审（含 LOCAL_LEMMA_SUBMISSION 一次性盲审）
  const reviewFpMap = buildReviewItemFingerprints(snap)
  for (const rev of snap.pending_reviews || []) {
    const rKey = `review:${rev.review_id}`
    const rFp = reviewFpMap.get(rKey) || `rev:${rev.review_id}:${rev.review_status}`
    if (port.isBreakerOpen(rKey, rFp)) continue
    if (port.launchGovTask(rKey, async () => {
      // B-10：沙箱清理与熔断评估已严格包裹在 runBlindReviewWithSandbox 的 try/finally 内
      await runBlindReviewWithSandbox(port, rev, sig, rFp)
    })) {
      dispatchedSomething = true
    }
  }

  // 6) v0.4.3-alpha.5 双大区脉冲研讨会推进（学术区 ROUND_1_OPEN_POSTS -> FREE_DISCUSSION -> CHAIR_MODERATION <-> FOLLOWUP_DEBATE -> 算力区 PORTFOLIO_DISCUSSION -> PORTFOLIO_MODERATION <-> PORTFOLIO_FOLLOWUP -> ADJUDICATING）
  const waveFpMap = buildWaveConferenceFingerprints(snap)
  const activeWaves = Array.isArray(snap.active_wave_conferences)
    ? snap.active_wave_conferences
    : (Array.isArray(snap.active_conferences) ? snap.active_conferences : [])
  const runnableWaveStatuses = new Set([
    'SESSION1_R1_POSTERS', 'SESSION1_R2_VISITING', 'SESSION1_R3_CHECKOUT', 'SESSION1_MINUTES',
    'SESSION2_R1_POSTERS', 'SESSION2_R2_VISITING', 'SESSION2_R3_CHECKOUT', 'PORTFOLIO_COUNCIL',
    'ROUND_1_OPEN_POSTS', 'FREE_DISCUSSION', 'ROUND_2_PEER_REPLIES', 'CHAIR_MODERATION', 'FOLLOWUP_DEBATE',
    'PORTFOLIO_DISCUSSION', 'PORTFOLIO_MODERATION', 'PORTFOLIO_FOLLOWUP',
    'ROUND_1_CRITIQUE', 'ROUND_2_REBUTTAL', 'SURVEY_REFRESHING', 'ADJUDICATING',
  ])
  for (const conf of activeWaves) {
    if (!conf?.conference_id) continue
    if (!runnableWaveStatuses.has(String(conf.status || ''))) {
      continue
    }
    const wKey = `wave:${conf.conference_id}`
    const wFp = waveFpMap.get(wKey) || `wave:${conf.conference_id}:${conf.status}`
    if (port.isBreakerOpen(wKey, wFp)) continue
    if (port.launchGovTask(wKey, async () => {
      await port.advanceWaveConference(conf, sig)
      const evals = await port.evaluateBreakerAfterTask('conference_chair', [{ key: wKey, beforeFp: wFp }], buildWaveConferenceFingerprints)
      if (Array.isArray(evals) && evals.some((ev) => ev?.key === wKey && ev?.newlyBroken)) {
        await port.control('control_plane/fail_wave_conference', {
          workspace_root: port.workspaceRoot,
          conference_id: conf.conference_id,
          reason: `WAVE_STALLED_CIRCUIT_BROKEN:${conf.status}`,
        }).catch(() => {})
      }
    })) {
      dispatchedSomething = true
    }
  }

  // 7) Stage 2 结题门禁放行 -> 零外网 library_chronicler 导出并锁定 Stage 3 冻结五件套
  if (
    snap.closure_gate?.closure_allowed &&
    snap.stage === 'STAGE2_EVOLVE' &&
    closureSt === 'OPEN' &&
    port.getRunningExplorerCount() === 0 &&
    !(snap.operator_slot_ledger?.draining?.length || 0) &&
    !port.isGovTaskRunning('stage3:export')
  ) {
    const deliveryMode = snap.closure_gate?.mode || (snap.human_stop_active ? 'PARTIAL_ON_HUMAN_STOP' : 'FULL')
    const expKey = `stage3:export:${deliveryMode}`
    const expFp = `export:${deliveryMode}:OPEN`
    if (!port.isBreakerOpen(expKey, expFp)) {
      dispatchedSomething = true
      port.launchGovTask('stage3:export', async () => {
        await port.spawnAndRunAgent({
          role: 'library_chronicler',
          uiLabel: `[综述终稿官] Stage3 冻结五件套导出 (${deliveryMode})`,
          shortTransaction: false,
          signal: sig,
          prompt: `Stage 2 结题门禁已放行 (delivery_mode="${deliveryMode}")！请调用 get_chronicler_snapshot(question_id="ALL") 获取全卷已审 L3_VERIFIED 列表与复现节点，严格在各 L3 exact_verified_scope_md 范围内撰写正式总报告，调用 export_stage3_final_delivery(delivery_mode="${deliveryMode}", ...) 导出并锁定外部不可变冻结包。`,
        })
        await port.evaluateBreakerAfterTask('library_chronicler', [{ key: expKey, beforeFp: expFp }], (nextSnap) => {
          const m = new Map()
          if ((nextSnap?.closure_state?.status || 'OPEN') === 'OPEN' && nextSnap?.stage === 'STAGE2_EVOLVE') m.set(expKey, expFp)
          return m
        })
      })
      return { dispatched: true, continueImmediate: true }
    }
  }

  // 8) 探索者并发槽位派发（maxWorkers 普通槽 + 1 个固定人类优先保留槽）
  const dispatchable = selectDispatchableExplorers(snap, port.getRunningExplorerIds(), maxConcurrentWorkers, {
    slotAllocator: port.slotAllocator,
  })
  for (const node of dispatchable) {
    port.launchExplorer(node, snap, sig)
    dispatchedSomething = true
  }

  return { dispatched: dispatchedSomething }
}
