/**
 * GreatWall v0.3 单探索节点生命周期驱动（PairLifecycle）。
 *
 * v0.3 核心演进：
 * 1. 伴随会话使用确定性 ID (`gw-comp-<node_id>`) 按需通过 `resumeOrSpawnAgent` 从磁盘唤醒，不再强依赖内存常驻；
 * 2. 45% 人工接管保护：每轮续推前检查 `control_state`（`PAUSE_DRAINING / HUMAN_ACTIVE` 时立即优雅让权退出，绝不抢麦、绝不误报崩溃交班！）；
 * 3. 支持 `EARLY_HANDOFF_READY`（人类显式授权后合法提前进入两步清醒交班）；
 * 4. 注入 `.greatwall_donors/` 只读双供体目录清单（杂交分支 `SYNTHESIS`）与最新口径提示，彻底移除旧五车道。
 * @module dsh-greatwall-v6up/pair_lifecycle
 */
import { runContextHoliday } from './host/context_holiday.js'
import fs from 'node:fs'
import path from 'node:path'
import { sampleAgentContextPressure, syncLivePressureToDb } from './clock_and_turn_gap.js'
import { COMPANION_REFLECT_ASK_TOOLS, formatNodeSessionTitle } from './prompts.js'

const ACTIVE_EXPLORE_STATUSES = new Set(['EXPLORING', 'ACTIVE_REVISING'])

export function scanLocalWorktreeTools(worktreeAbsPath) {
  const toolsDir = path.join(worktreeAbsPath, 'tools')
  if (!fs.existsSync(toolsDir)) return []
  const items = []
  try {
    for (const name of fs.readdirSync(toolsDir)) {
      if (!name.endsWith('.py') || name.startsWith('_')) continue
      const full = path.join(toolsDir, name)
      try {
        const raw = fs.readFileSync(full, 'utf8')
        const firstLine = raw.split(/\r?\n/).find((l) => l.trim().startsWith('def ') || l.trim().startsWith('"""')) || ''
        items.push({ relPath: `tools/${name}`, preview: firstLine.trim() })
      } catch {
        items.push({ relPath: `tools/${name}`, preview: '' })
      }
    }
  } catch {}
  return items
}

export function scanLocalWorktreePublicInputs(worktreeAbsPath) {
  const inputsDir = path.join(worktreeAbsPath, 'inputs')
  if (!fs.existsSync(inputsDir)) return []
  const found = []
  const walk = (dir, prefix = 'inputs') => {
    try {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const rel = `${prefix}/${entry.name}`
        if (entry.isDirectory()) {
          if (found.length < 30) walk(path.join(dir, entry.name), rel)
        } else if (entry.isFile()) {
          found.push(rel)
          if (found.length >= 30) return
        }
      }
    } catch {}
  }
  walk(inputsDir)
  return found
}

export function scanReadonlyDonorMounts(worktreeAbsPath) {
  const found = []
  for (const dirName of ['.greatwall_donors', '.greatwall_intra_donors', '.greatwall_library']) {
    const dir = path.join(worktreeAbsPath, dirName)
    if (!fs.existsSync(dir)) continue
    try {
      for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        if (e.isDirectory()) found.push(`${dirName}/${e.name}`)
      }
    } catch {}
  }
  return found
}

function resolveCompanionSessionId(node) {
  return String(node?.companion_session_id || `gw-comp-${node?.node_id || 'unknown'}`)
}

export async function disposeNodeCompanion(port, nodeId, status = 'completed') {
  if (!port || !nodeId) return
  if (typeof port.disposeCompanion === 'function') {
    await port.disposeCompanion(nodeId, status)
  }
}

/** PRE_SPAWN：确定性会话 ID `gw-comp-<node_id>` 写看板，写完即可释句柄归档（后续阶段原生 resume 唤醒）。 */
export async function runPreSpawnBriefingWithCompanion(port, node, { signal = null } = {}) {
  const compSid = resolveCompanionSessionId(node)
  const runner = typeof port.resumeOrSpawnAgent === 'function' ? port.resumeOrSpawnAgent : port.spawnAndRunAgent
  const compRes = await runner({
    role: 'lineage_companion',
    sessionId: compSid,
    nodeId: node.node_id,
    branchId: node.branch_id,
    questionId: node.question_id,
    cwd: node.worktree_abs_path,
    uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id }),
    shortTransaction: true,
    keepAliveAfterIdle: false,
    archiveOnComplete: false,
    signal,
    prompt: `阶段 PRE_SPAWN（当前处于 TIER_1 防过早锚定保护期，切勿调用 get_living_survey）：请调用 get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="PRE_SPAWN")，消化本树战略委任状、同树兄弟在途占坑图与未消费审稿反馈，并按需读取 inputs/instruments/manuals/ 下的仪器手册；跨树融合节点请先读 .greatwall_donors/DONOR_INDEX.md。自主重写五段看板（合计 <= 8000 字），调用 save_lineage_briefing 确认 active_claim_md 占坑声明。`,
  })
  return compRes
}

/** REFLECT_37：强制两阶段真实 P2P 苏格拉底对抗问诊（首拍卸解锁工具防自问自答 + 探索者只读锁死防写码跑偏 + 诊断结果直注探索者）。 */
export async function runReflect37SocraticDialogue(orchestrator, node, expSessionId, latestBlackbox, signal) {
  const compSid = resolveCompanionSessionId(node)
  const runner = typeof orchestrator.resumeOrSpawnAgent === 'function'
    ? orchestrator.resumeOrSpawnAgent
    : orchestrator.spawnAndRunAgent

  // 第 1 拍：伴随仅挂载查卷与提问工具（物理卸载 record_reflection_and_unlock_pull），必须先向探索者抛出真实诊断问题
  const askPrompt = `阶段 REFLECT_37 · 第 1 拍（真实 P2P 苏格拉底发问，严禁自问自答）！
### Explorer 黑匣子外部轨迹摘要 (去思维链)
${latestBlackbox}

请先调用 get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="REFLECT_37") 获取本树禁区、同题核心馆藏预览与 C01–C11 元反思目录。
本拍请勿调用解锁工具，请直接面向探索者输出 1–2 个直击其隐含假设、边界盲区或机制漏洞的尖锐苏格拉底问题（不超过 450 字），等待探索者本人真实作答！`

  let askRes = await runner({
    role: 'lineage_companion',
    sessionId: compSid,
    nodeId: node.node_id,
    branchId: node.branch_id,
    questionId: node.question_id,
    cwd: node.worktree_abs_path,
    uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id, suffix: '37%发问' }),
    shortTransaction: true,
    keepAliveAfterIdle: false,
    archiveOnComplete: false,
    allowedMcpOverride: COMPANION_REFLECT_ASK_TOOLS,
    signal,
    prompt: askPrompt,
  })

  let questionText = String(askRes?.lastAssistantText || '').trim()
  if (!questionText) {
    // 若第 1 拍只调用了查询工具而未输出文本，补推一拍索要发问文本
    const retryAsk = await runner({
      role: 'lineage_companion',
      sessionId: compSid,
      nodeId: node.node_id,
      branchId: node.branch_id,
      questionId: node.question_id,
      cwd: node.worktree_abs_path,
      uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id, suffix: '37%发问' }),
      shortTransaction: true,
      keepAliveAfterIdle: false,
      archiveOnComplete: false,
      allowedMcpOverride: COMPANION_REFLECT_ASK_TOOLS,
      signal,
      prompt: '你已查阅上下文但尚未输出提问文本。请立即用 <=400 字纯文本向探索者提出 1–2 个尖锐诊断问题！',
    })
    questionText = String(retryAsk?.lastAssistantText || '').trim()
  }

  let answerText = ''
  if (questionText) {
    // 物理只读锁定探索者会话（禁止 pwsh / write / edit / run_isolated_eval），防止探索者在问诊应答回合动手改码跑爆水位！
    if (typeof orchestrator.setSessionReadonly === 'function') {
      orchestrator.setSessionReadonly(expSessionId, true, 'REFLECT_37')
    }
    try {
      const expReply = await orchestrator.continueAliveAgent(
        expSessionId,
        `【37% 苏格拉底专家问诊 · 只读纯文本应答】伴随诊断专家针对你前 37% 的探索提出了以下质询（当前已临时锁定只读态，请勿写码或调终端，直接用不超过 450 字纯文本正面作答，答毕自动解锁内藏与全部研究工具）：\n\n${questionText}`,
        { signal },
      )
      answerText = String(expReply?.lastAssistantText || '').trim()
    } finally {
      if (typeof orchestrator.setSessionReadonly === 'function') {
        orchestrator.setSessionReadonly(expSessionId, false)
      }
    }
  }

  // 第 2 拍：恢复完整伴随工具集（含 record_reflection_and_unlock_pull），基于真实问答判定并解锁 TIER_2
  const unlockPrompt = answerText
    ? `阶段 REFLECT_37 · 第 2 拍（审阅探索者真实回答并解锁 TIER_2）：
### 你提出的诊断问题
${questionText.slice(0, 480)}

### 探索者真实回答
${answerText.slice(0, 480)}

请据此从 C01–C11 选定 1–2 个类别，立即调用 record_reflection_and_unlock_pull(node_id="${node.node_id}", selected_categories=[...], turns=[{"question": ..., "answer": ...}], verdict_3state="SUFFICIENT_EVIDENCE|MINIMAL_EXPERIMENT_NEXT|NEED_CONTROL_GROUP", diagnosis_summary_md="...", recommended_entry_ids=[最多2条馆藏ID]) 完成落库解锁！`
    : `探索者在只读问诊回合未返回有效文本。请根据其前序黑匣子轨迹（问题：${(questionText || '前 37% 核心假设核验').slice(0, 200)}；回答记录为"(探索者未返回文本，按已有轨迹客观诊断)"），调用 record_reflection_and_unlock_pull 完成诊断并解锁内藏。`

  let unlockSignalReceipt = null
  try {
    const compUnlockRes = await runner({
      role: 'lineage_companion',
      sessionId: compSid,
      nodeId: node.node_id,
      branchId: node.branch_id,
      questionId: node.question_id,
      cwd: node.worktree_abs_path,
      uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id, suffix: '37%解锁' }),
      shortTransaction: true,
      keepAliveAfterIdle: false,
      archiveOnComplete: false,
      signal,
      prompt: unlockPrompt,
    })
    const hit = (compUnlockRes?.turnSignals || []).find(
      (s) => s.toolName === 'record_reflection_and_unlock_pull' && s.receipt?.ok !== false,
    )
    if (hit?.receipt) unlockSignalReceipt = hit.receipt
  } finally {
    await disposeNodeCompanion(orchestrator, node.node_id, 'completed')
  }

  let unlocked = Boolean(unlockSignalReceipt)
  const recData = unlockSignalReceipt?.data || {}
  if (!unlocked) {
    const controlBridge = orchestrator.bridge || (typeof orchestrator.control === 'function' ? { control: orchestrator.control } : null)
    if (controlBridge) {
      try {
        const syncRes = await controlBridge.control('control_plane/sync_pressure', {
          workspace_root: orchestrator.workspaceRoot,
          node_id: node.node_id,
          pressure_tokens: Math.max(1, Number(node.pressure_tokens || 1)),
        })
        if (syncRes?.data?.first_reflection_unlocked) unlocked = true
      } catch {}
    }
  }
  return {
    unlocked,
    verdict3State: String(recData.verdict_3state || ''),
    diagnosisSummaryMd: String(recData.diagnosis_summary_md || ''),
    recommendedEntryIds: Array.isArray(recData.recommended_entry_ids) ? recData.recommended_entry_ids : [],
  }
}

/** HANDOFF_70 / CRASH_RECOVERY：按确定性 `gw-comp-<node_id>` 原生 resume 提交封存交班并支持确定性直落。 */
export async function runHandoffWithCompanion(
  orchestrator,
  node,
  {
    mode = 'HANDOFF_70',
    latestBlackbox = '',
    explorerWillText = '',
    interruptReason = '',
    signal = null,
  } = {},
) {
  const isCrash = mode === 'CRASH_RECOVERY'
  const compSid = resolveCompanionSessionId(node)
  const effectiveWill = String(explorerWillText || node?.will_md || node?.explorer_will_md || '').trim()

  const promptBody = isCrash
    ? `阶段 CRASH_RECOVERY（探索者 ${node.node_id} 在 <70% 异常中断：${interruptReason || 'unknown'}）。
### 中断前黑匣子轨迹摘要
${latestBlackbox || '(无额外轨迹，请直接以工作树工件与客观观测为准)'}

请调用 get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="CRASH_RECOVERY")，只要存在有价值的推导或产物即设 is_empty_crash=false 抢救入 DAG，否则设 is_empty_crash=true，调 submit_node_handoff 落库封存。`
    : `阶段 HANDOFF_70（探索者已完成只读亲笔遗嘱收官并退场）。
### 探索者亲笔总结与《科研遗嘱》
${effectiveWill || '(请直接依据工作树与客观观测核对)'}

### 探索者退场前黑匣子轨迹摘要
${latestBlackbox || '(无额外轨迹)'}

请调用 get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="HANDOFF_70")，A/B 双栏和遗嘱合计不超过 8000 字，mechanism_summary 不超过 200 字。有夜科学赌注时用 holiday_bet_outcome 按观测核销。通过 tree_next_action 与 proposed_frontier_leads 管理本树前沿池，成熟论文包（papers/<slug>/）用 manuscript_submissions 异步送审。调用 submit_node_handoff 封存落库。`

  const runner = typeof orchestrator.resumeOrSpawnAgent === 'function'
    ? orchestrator.resumeOrSpawnAgent
    : orchestrator.spawnAndRunAgent
  try {
    await runner({
      role: 'lineage_companion',
      sessionId: compSid,
      nodeId: node.node_id,
      branchId: node.branch_id,
      questionId: node.question_id,
      cwd: node.worktree_abs_path,
      uiLabel: formatNodeSessionTitle('lineage_companion', {
        questionId: node.question_id,
        nodeId: node.node_id,
        suffix: isCrash ? '崩溃抢救' : '70%封存交班',
      }),
      shortTransaction: true,
      archiveOnComplete: true,
      signal,
      prompt: promptBody,
    })
  } finally {
    await disposeNodeCompanion(orchestrator, node.node_id, isCrash ? 'completed_crash_recovery' : 'completed')
  }
}

export async function driveExplorerCompanionPair(
  orchestrator,
  node,
  snap,
  expSessionId,
  { signal = null, maxExploreTurns = Infinity } = {},
) {
  const qid = node.question_id || ''
  const toolsManifest = scanLocalWorktreeTools(node.worktree_abs_path)
  const publicInputsList = scanLocalWorktreePublicInputs(node.worktree_abs_path)
  const donorMounts = scanReadonlyDonorMounts(node.worktree_abs_path)
  const goalMd = snap?.goal_and_completion_md || ''
  const specRev = Number(node.spec_revision ?? snap?.latest_spec_revision ?? 0)
  const effWindow = Number(
    (typeof orchestrator.getEffectiveContextWindow === 'function' ? orchestrator.getEffectiveContextWindow() : 0) ||
      node.effective_context_window ||
      360_000,
  )
  const availableInstruments = (snap?.active_instruments || []).filter(
    (inst) => inst && inst.health_status !== 'UNHEALTHY' && (String(inst.question_id || '') === String(qid) || String(inst.question_id || '') === 'ALL'),
  )
  const instrumentsMd = availableInstruments.length
    ? availableInstruments
        .map((inst) => {
          let hint = ''
          try {
            const specObj = typeof inst.default_spec_json === 'string' ? JSON.parse(inst.default_spec_json || '{}') : (inst.default_spec_json || {})
            hint = String(specObj?.interface_hint || '').trim()
          } catch {}
          const oneLiner = String(inst.purpose_one_liner || '').trim() || (hint ? `接口约定: ${hint}` : '')
          return `- \`${inst.instrument_id}\` (v${inst.version}, ${inst.instrument_role}, schema=${inst.artifact_schema || 'python_run'})${oneLiner ? `: ${oneLiner}` : ''} — 完整使用手册调 \`get_library_entry(entry_id="INST:${inst.instrument_id}")\``
        })
        .join('\n')
    : ''

  // L0 开局任务头瘦身（严控 <= 2KB）：不再全量灌入 30 个公开文件列表与 tools/ JSON，按需用 glob/read 或 Pull 工具查阅
  const taskContextParts = [
    '## 当前分配工作区与任务契约',
    `- node_id: \`${node.node_id}\` | branch_id: \`${node.branch_id}\` | family_id: \`${node.family_id || ''}\` | question_id: \`${qid}\` (口径 v${specRev})`,
    `- branch_kind: \`${node.branch_kind || 'PURE'}\` | effective_context_window: \`${effWindow}\` tokens (37% 问诊解锁 / 52% 赌注 / 70% 清醒交班)`,
    `- worktree_abs_path: \`${node.worktree_abs_path}\`（公开题面与仪器镜像位于 \`inputs/\`，共有 ${publicInputsList.length} 个公开文件，已有本地 \`tools/\` 模块 ${toolsManifest.length} 个，请按需 \`glob/read\`）`,
    '- 越界退回守则：若人类在聊天窗提出改题/停他枝/结题等全局诉求，立即调用 `handback_to_chief` 原样退回总控，绝不越权执行。',
    goalMd ? `### Parse 0 课题目标与完成判据\n${goalMd.slice(0, 1200)}` : '',
    instrumentsMd ? `### 本子题活跃科研仪器目录（调跑前请先查 INST 手册）\n${instrumentsMd}` : '',
    donorMounts.length ? `### 只读供体/胶囊挂载目录（跨树融合可先读 .greatwall_donors/DONOR_INDEX.md）\n${donorMounts.map((d) => `- \`${d}\``).join('\n')}` : '',
    node.branch_kind === 'HUMAN_SEEDED' ? '### 人类研究蓝图\n请先完整读取 inputs/human_seed_blueprint.md，再按当前任务验证其中的推导。' : '',
    node.briefing_snapshot_md ? `### Lineage Briefing 五段看板\n${node.briefing_snapshot_md}` : '',
  ].filter(Boolean)

  const runner = typeof orchestrator.resumeOrSpawnAgent === 'function'
    ? orchestrator.resumeOrSpawnAgent
    : orchestrator.spawnAndRunAgent

  const initControlBridge = orchestrator.bridge || (typeof orchestrator.control === 'function' ? { control: orchestrator.control } : null)
  if (initControlBridge) {
    await initControlBridge.control('control_plane/sync_pressure', {
      workspace_root: orchestrator.workspaceRoot,
      node_id: node.node_id,
      pressure_tokens: Math.max(0, Number(node.pressure_tokens || 0)),
      effective_context_window: effWindow,
    }).catch(() => {})
  }

  const expRes = await runner({
    role: 'explorer',
    sessionId: expSessionId,
    nodeId: node.node_id,
    branchId: node.branch_id,
    questionId: qid,
    cwd: node.worktree_abs_path,
    uiLabel: formatNodeSessionTitle('explorer', { questionId: qid, nodeId: node.node_id }),
    shortTransaction: false,
    signal,
    taskContextText: taskContextParts.join('\n\n'),
    prompt: `请面向子题 ${qid}（node_id="${node.node_id}"，口径 v${specRev}）开展探索（0–37% 可查阅 inputs/ 与外藏 [R###]，37% 元反思后解锁内藏 L2/L3 与《子题全局总览》）。`,
    keepAliveAfterIdle: true,
  })

  let latestBlackbox = expRes.blackboxSummary
  let interrupted = expRes.isAbnormalEnd
  let lastTurnEndReason = expRes.turnEndReason || null
  let interruptReason = expRes.turnEndReason ? JSON.stringify(expRes.turnEndReason) : ''
  let terminatedExternally = false
  let yieldedToHuman = false
  let pausedByHost = false
  let finishCurrentTurn = false
  let waveHibernateReason = ''
  let earlyHandoffAuthorized = false
  let explorerWillText = ''
  let reflectedDone = Boolean(node.first_reflection_unlocked)
  const holidayPct = orchestrator.getContextHolidayPct?.() ?? 0.52
  let holidayDue = false
  let currentTurnSignals = expRes.turnSignals || []
  let currentNativeThresholds = expRes.nativeThresholds || []
  // 续跑同一历史会话时，以节点已记账水位作为基线，仅增量累加本次新增 Token
  let lastAccountedTokens = Math.max(0, Number(node.pressure_tokens || 0))

  const hasTrigger = (name) =>
    currentTurnSignals.some((s) => s.trigger === name) ||
    currentNativeThresholds.some((t) => t.trigger === name)

  const checkNodeControlAndStatus = async () => {
    const isStopped = typeof orchestrator.isPoolStopped === 'function' ? orchestrator.isPoolStopped() : false
    if (signal?.aborted || isStopped || hasTrigger('NODE_TERMINATED')) {
      terminatedExternally = true
      return false
    }
    const isPaused = typeof orchestrator.isPoolPaused === 'function' ? orchestrator.isPoolPaused() : false
    if (isPaused) {
      pausedByHost = true
      orchestrator.recordEvent?.('explorer_paused_by_host', { nodeId: node.node_id, reason: 'pool_paused' })
      return false
    }
    const controlBridge = orchestrator.bridge || (typeof orchestrator.control === 'function' ? { control: orchestrator.control } : null)
    if (!controlBridge) return true
    try {
      const sample = sampleAgentContextPressure(orchestrator.ctx, expRes.handle?.agent, effWindow)
      const curTokens = Math.max(0, Number(sample?.pressureTokens || 0))
      if (qid && curTokens > lastAccountedTokens) {
        const delta = curTokens - lastAccountedTokens
        lastAccountedTokens = curTokens
        await controlBridge.control('control_plane/record_subproblem_tokens', {
          workspace_root: orchestrator.workspaceRoot,
          question_id: qid,
          delta_tokens: delta,
        }).catch(() => {})
      }

      const syncRes = await syncLivePressureToDb(
        orchestrator.ctx,
        expRes.handle?.agent,
        controlBridge,
        orchestrator.workspaceRoot,
        node.node_id,
        effWindow,
      )
      const rowData = syncRes?.data ?? syncRes ?? {}
      const liveStatus = String(rowData.node_status || '')
      if (liveStatus && !ACTIVE_EXPLORE_STATUSES.has(liveStatus)) {
        terminatedExternally = true
        return false
      }
      if (rowData.human_stop_active) {
        pausedByHost = true
        orchestrator.recordEvent?.('explorer_paused_by_host', { nodeId: node.node_id, reason: 'human_stop_active' })
        return false
      }
      const subState = String(rowData.subproblem_dispatch_state || '')
      if (subState && subState !== 'DISPATCHING') {
        pausedByHost = true
        orchestrator.recordEvent?.('explorer_paused_by_host', { nodeId: node.node_id, reason: `subproblem_${subState}` })
        return false
      }
      const ctrlState = String(rowData.control_state || 'AUTO_RUNNING')
      if (ctrlState === 'DRAIN_AFTER_TURN' && rowData.pending_handoff_reason?.startsWith('HIBERNATED_BY_WAVE_CONFERENCE')) {
        waveHibernateReason = rowData.pending_handoff_reason
        finishCurrentTurn = true
        return true
      }
      if (ctrlState === 'PAUSE_DRAINING' || ctrlState === 'HUMAN_ACTIVE') {
        yieldedToHuman = true
        orchestrator.recordEvent?.('explorer_yielded_to_human', { nodeId: node.node_id, controlState: ctrlState })
        return false
      }
      if (ctrlState === 'DRAIN_AFTER_TURN' || ctrlState === 'HIBERNATED') {
        finishCurrentTurn = ctrlState === 'DRAIN_AFTER_TURN'
        pausedByHost = true
        return false
      }
      if (ctrlState === 'EARLY_HANDOFF_READY') {
        earlyHandoffAuthorized = true
        return true
      }
      if (rowData.first_reflection_unlocked) reflectedDone = true
      holidayDue = reflectedDone && rowData.holiday_completed === false
        && rowData.pressure_tokens / rowData.effective_context_window >= holidayPct
      if (rowData.trigger === 'HANDOFF_70' && !hasTrigger('HANDOFF_70')) {
        currentNativeThresholds.push({ trigger: 'HANDOFF_70', pressurePct: rowData.pressure_pct, sourceHook: 'db_sync' })
      } else if (rowData.trigger === 'REFLECT_37' && !reflectedDone && !hasTrigger('REFLECT_37')) {
        currentNativeThresholds.push({ trigger: 'REFLECT_37', pressurePct: rowData.pressure_pct, sourceHook: 'db_sync' })
      }
    } catch {}
    return true
  }

  try {
    let turnsUsed = 1
    while (!interrupted) {
      const stillActive = await checkNodeControlAndStatus()
      if (!stillActive) break
      if (earlyHandoffAuthorized || waveHibernateReason) break
      if (holidayDue) {
        const holidayReply = await runContextHoliday(orchestrator, node.node_id, expSessionId, holidayPct, signal)
        if (holidayReply) {
          latestBlackbox = holidayReply.blackboxSummary || latestBlackbox
          lastTurnEndReason = holidayReply.turnEndReason ?? lastTurnEndReason
          currentTurnSignals = holidayReply.turnSignals || currentTurnSignals
          currentNativeThresholds = holidayReply.nativeThresholds || currentNativeThresholds
          if (holidayReply.isAbnormalEnd) {
            interrupted = true
            interruptReason = JSON.stringify(holidayReply.turnEndReason)
          }
        }
        continue
      }
      if (hasTrigger('HANDOFF_70')) break

      if (hasTrigger('REFLECT_37') && !reflectedDone) {
        const refRes = await runReflect37SocraticDialogue(orchestrator, node, expSessionId, latestBlackbox, signal)
        if (refRes?.unlocked) reflectedDone = true
        if (!(await checkNodeControlAndStatus())) break
        if (earlyHandoffAuthorized) break
        if (holidayDue) continue

        const diagParts = [
          refRes?.verdict3State ? `- 专家诊断判定：\`${refRes.verdict3State}\`` : '',
          refRes?.diagnosisSummaryMd ? `- 核心诊断意见：${refRes.diagnosisSummaryMd}` : '',
          refRes?.recommendedEntryIds?.length ? `- 优先推荐查阅馆藏：${refRes.recommendedEntryIds.map((id) => `\`${id}\``).join(', ')}（可直接调 \`get_library_entry\` 精读）` : '',
        ].filter(Boolean).join('\n')

        const postReflectPrompt = reflectedDone
          ? `伴随助手已完成 37% 专家问诊并为你解锁 TIER_2（全馆 L3/L2 胶囊与《子题全局状态盘》）！\n${diagParts ? `${diagParts}\n` : ''}请按需调用 get_living_survey / query_library_catalog / get_library_entry 推进 37–70% 深度攻坚。`
          : '37% 反思对话暂未完成服务端内藏解锁，请先基于当前工作区与外藏继续推进实质研究。'
        const cont = await orchestrator.continueAliveAgent(expSessionId, postReflectPrompt, { signal })
        turnsUsed += 1
        latestBlackbox = cont.blackboxSummary || latestBlackbox
        lastTurnEndReason = cont.turnEndReason ?? lastTurnEndReason
        currentTurnSignals = cont.turnSignals || currentTurnSignals
        currentNativeThresholds = cont.nativeThresholds || currentNativeThresholds
        if (cont.isAbnormalEnd) {
          interrupted = true
          interruptReason = cont.turnEndReason ? JSON.stringify(cont.turnEndReason) : 'continued_aborted'
        }
        continue
      }

      if (Number.isFinite(maxExploreTurns) && turnsUsed >= maxExploreTurns) {
        interrupted = true
        interruptReason = `TURN_LIMIT_WITHOUT_HANDOFF_70:${turnsUsed}`
        break
      }
      const contPrompt = reflectedDone
        ? '当前上下文尚未达到 70% 交接水位：请继续深化验证、补齐边界或运行高档位仪器观测。'
        : '当前上下文尚未达到 37% 反思水位：请继续深化推导、构造关键测试或调用科研仪器。'
      const cont = await orchestrator.continueAliveAgent(expSessionId, contPrompt, { signal })
      turnsUsed += 1
      latestBlackbox = cont.blackboxSummary || latestBlackbox
      lastTurnEndReason = cont.turnEndReason ?? lastTurnEndReason
      currentTurnSignals = cont.turnSignals || currentTurnSignals
      currentNativeThresholds = cont.nativeThresholds || currentNativeThresholds
      if (cont.isAbnormalEnd) {
        interrupted = true
        interruptReason = cont.turnEndReason ? JSON.stringify(cont.turnEndReason) : 'continued_aborted'
      }
    }

    // 若在途回合被取消/中断，进入崩溃善后前必须复核一次控制态，避免把人类暂停接管误判为 CRASH_RECOVERY
    if (interrupted && !(terminatedExternally || yieldedToHuman || pausedByHost)) {
      await checkNodeControlAndStatus()
    }
    if (terminatedExternally || yieldedToHuman || pausedByHost) return

    const callControl = typeof orchestrator.control === 'function'
      ? (method, params) => orchestrator.control(method, params)
      : null

    if (!interrupted) {
      if (typeof orchestrator.setSessionReadonly !== 'function') {
        throw new Error('RUNTIME_PORT_CONTRACT_ERROR: 缺少必需的 setSessionReadonly 能力')
      }
      orchestrator.setSessionReadonly(expSessionId, true)
      try {
        const willTurn = await orchestrator.continueAliveAgent(
          expSessionId,
          waveHibernateReason
            ? '【圆桌休眠 · 只读交班】请简要列出已完成的客观事实、绑定观测编号及一句科研遗嘱，留给封存伴随。'
            : earlyHandoffAuthorized
            ? '【人类授权提前交班 · 只读文本回合】已锁定只读态，请亲笔总结本代客观成果、死胡同与《科研遗嘱》，写完即退场。'
            : '【70% 清醒收官 · 只读文本回合】已锁定只读态（严禁改码/跑脚本/调写工具），请亲笔总结：(1) 客观进展与工件路径；(2) 已证实死胡同；(3) 留给下代的《科研遗嘱》。',
          { signal },
        )
        explorerWillText = String(willTurn.lastAssistantText || '').trim()
        latestBlackbox = willTurn.blackboxSummary || latestBlackbox
        lastTurnEndReason = willTurn.turnEndReason ?? lastTurnEndReason
      } catch {}
      if (!explorerWillText) {
        explorerWillText = '（已达 70% 水位正常收官，请伴随助手直接依据工作树最新工件与正式观测封存交班）'
      }
      if (callControl) {
        await callControl('control_plane/record_pending_handoff', {
          workspace_root: orchestrator.workspaceRoot,
          node_id: node.node_id,
          mode: 'HANDOFF_70',
          explorer_will_md: explorerWillText,
          reason: waveHibernateReason || (earlyHandoffAuthorized ? 'EARLY_HANDOFF_AUTHORIZED' : 'HANDOFF_70'),
        }).catch(() => {})
      }
    } else if (callControl) {
      await callControl('control_plane/record_pending_handoff', {
        workspace_root: orchestrator.workspaceRoot,
        node_id: node.node_id,
        mode: 'CRASH_RECOVERY',
        explorer_will_md: '',
        reason: interruptReason || 'abnormal_end',
      }).catch(() => {})
    }
  } finally {
    // 若已让权给人类对话（HUMAN_ACTIVE）或宿主暂停，保留磁盘会话不归档，也不触发崩溃交班
    const keepUnarchived = yieldedToHuman || pausedByHost
    const disposeStatus = yieldedToHuman
      ? 'yielded_to_human'
      : (pausedByHost ? 'paused_by_host' : (terminatedExternally ? 'terminated_external' : (interrupted ? 'interrupted_unclaimed' : 'completed')))
    try {
      if (finishCurrentTurn) await orchestrator.settleSessionJobs(expSessionId, { signal })
    } finally {
      await expRes.dispose(disposeStatus, lastTurnEndReason, { archive: keepUnarchived ? false : undefined })
    }
    if (terminatedExternally) {
      await disposeNodeCompanion(orchestrator, node.node_id, 'terminated_external')
    }
  }

  if (terminatedExternally || yieldedToHuman || pausedByHost) return

  await runHandoffWithCompanion(orchestrator, node, {
    mode: interrupted ? 'CRASH_RECOVERY' : 'HANDOFF_70',
    latestBlackbox,
    explorerWillText,
    interruptReason,
    signal,
  })
}
