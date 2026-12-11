/**
 * 37% 科研导师同行研讨对话驱动器（1–2 轮默认，最多 3 轮硬顶，零冷峻审稿人腔、零 450 字截断）。
 *
 * 机制要点：
 * - Round 1：伴随卸除解锁工具（防未问先判自问自答），结合 `companion_reflect_37.md` 与 `0%→37%` 配对时间线提出启发问题；
 * - 探索者锁定只读态正面作答；
 * - Round 2（及可选 Round 3 硬顶）：恢复完整工具集；伴随若认为已达成清晰共识则直接调 `record_reflection_and_unlock_pull` 解锁；
 *   若需深挖 1 轮（输出追问且未调解锁工具）则转发给探索者继续对话，最多至第 3 轮强制收口解锁！
 * @module dsh-greatwall-v6up/host/reflect_dialogue
 */
import { COMPANION_REFLECT_ASK_TOOLS, formatNodeSessionTitle } from '../prompts.js'
import { exportExplorerTraceToWorktree } from '../blackbox_projection.js'
import { loadCompanionPhaseTemplate } from './companion_prompt_loader.js'

const MAX_DIALOGUE_ROUNDS = 3
const MAX_TURN_CLIP_CHARS = 3960

function clipTurnText(txt) {
  const s = String(txt || '').trim()
  return s.length > MAX_TURN_CLIP_CHARS ? `${s.slice(0, MAX_TURN_CLIP_CHARS)}\n…（超上限已安全截略）` : s
}

function resolveCompanionSessionId(node) {
  return String(node?.companion_session_id || `gw-comp-${node?.node_id || 'unknown'}`)
}

async function askExplorerReadonly(orchestrator, expSessionId, promptText, signal) {
  if (typeof orchestrator.setSessionReadonly === 'function') {
    orchestrator.setSessionReadonly(expSessionId, true, 'REFLECT_37')
  }
  try {
    const reply = await orchestrator.continueAliveAgent(expSessionId, promptText, { signal })
    return String(reply?.lastAssistantText || '').trim()
  } finally {
    if (typeof orchestrator.setSessionReadonly === 'function') {
      orchestrator.setSessionReadonly(expSessionId, false)
    }
  }
}

export async function runReflect37SocraticDialogue(
  orchestrator,
  node,
  expSessionId,
  latestBlackbox,
  signal,
  { disposeCompanionFn = null, expSession = null } = {},
) {
  const compSid = resolveCompanionSessionId(node)
  const runner = typeof orchestrator.resumeOrSpawnAgent === 'function'
    ? orchestrator.resumeOrSpawnAgent
    : orchestrator.spawnAndRunAgent
  const templateMd = loadCompanionPhaseTemplate('REFLECT_37', {
    corePythonRoot: orchestrator?.corePythonRoot || '',
    vars: {
      branch_id: node.branch_id || '',
      node_id: node.node_id || '',
      family_id: node.family_id || '',
      question_id: node.question_id || '',
    },
  })

  // 探索者切只读暂停，并将其截至 37% 的完整会话轨迹导出到只读抽屉 `.greatwall_trace/`（INDEX.md + trace.md）
  if (typeof orchestrator.setSessionReadonly === 'function') {
    orchestrator.setSessionReadonly(expSessionId, true, 'REFLECT_37')
  }
  let traceExport = null
  try {
    traceExport = typeof orchestrator?.exportExplorerTrace === 'function'
      ? await orchestrator.exportExplorerTrace(expSessionId, node.worktree_abs_path, { session: expSession, stage: 'REFLECT_37' })
      : await exportExplorerTraceToWorktree(
          orchestrator?.ctx,
          expSessionId,
          node.worktree_abs_path,
          { session: expSession, stage: 'REFLECT_37' },
        )
  } catch {}

  const traceSection = traceExport?.ok && traceExport.indexMarkdown
    ? [
        '### 探索者 0%–37% 研究轨迹目录（`.greatwall_trace/INDEX.md`）',
        '探索者此刻已暂停在只读态，完整无损对话与动作轨迹已导出至当前工作台 `.greatwall_trace/trace.md`（切勿一次性全量读入）。请先浏览下方目录摸清整体脉络，再按行号用原生 `read(file_path=".greatwall_trace/trace.md", offset=..., limit=120)` 或 `grep` 精准精读最关键的推导、反常输出与末段进展：',
        traceExport.indexMarkdown,
      ].join('\n\n')
    : [
        '### 探索者 0%–37% 轨迹摘要（兜底）',
        latestBlackbox || '（暂无轨迹，请直接结合 get_companion_context 返回的观测与 worktree_inventory 诊断）',
      ].join('\n\n')

  // Round 1：伴随仅挂载查卷与提问工具（物理卸载解锁工具，确保先向探索者真实提问）
  const askPrompt = [
    `阶段 REFLECT_37 · 第 1 轮研讨发问（node_id="${node.node_id}" | branch_id="${node.branch_id}" | question_id="${node.question_id}"）`,
    templateMd || '### 阶段任务书：37% 科研同行研讨',
    '---',
    traceSection,
    '---',
    `请先调用 \`get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="REFLECT_37")\` 获取最高题面目标、本树立树方向、工作台增量清单 \`worktree_inventory\` 与 2 维博导反思视角，并按需抽读 \`.greatwall_trace/trace.md\` 关键段落与 1–2 个核心文件。`,
    '本轮为第 1 轮发问（暂未挂载解锁工具）：请以经验丰富、严谨而友善的资深科研导师口吻，直接面向探索者提出 **1–2 个切中隐含假设、核心瓶颈或机制验证要害的启发式问题**（单轮倡导 <=1,500 字，只启发追问不直接下结论），等待探索者本人回答。',
  ].join('\n\n')

  const askRes = await runner({
    role: 'lineage_companion',
    sessionId: compSid,
    nodeId: node.node_id,
    branchId: node.branch_id,
    questionId: node.question_id,
    cwd: node.worktree_abs_path,
    uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id, suffix: '37%研讨R1' }),
    shortTransaction: true,
    keepAliveAfterIdle: false,
    archiveOnComplete: false,
    allowedMcpOverride: COMPANION_REFLECT_ASK_TOOLS,
    signal,
    prompt: askPrompt,
  })

  let curQuestion = String(askRes?.lastAssistantText || '').trim()
  if (!curQuestion) {
    const retryAsk = await runner({
      role: 'lineage_companion',
      sessionId: compSid,
      nodeId: node.node_id,
      branchId: node.branch_id,
      questionId: node.question_id,
      cwd: node.worktree_abs_path,
      uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id, suffix: '37%研讨R1' }),
      shortTransaction: true,
      keepAliveAfterIdle: false,
      archiveOnComplete: false,
      allowedMcpOverride: COMPANION_REFLECT_ASK_TOOLS,
      signal,
      prompt: '你已查阅上下文但尚未向探索者输出问题。请立即用朴实严谨的科研导师口吻向探索者提出 1–2 个直击隐含假设要害的启发式问题。',
    })
    curQuestion = String(retryAsk?.lastAssistantText || '').trim()
  }

  /** @type {Array<{ question: string, answer: string }>} */
  const dialogueTurns = []
  let unlockSignalReceipt = null

  try {
    for (let roundIdx = 1; roundIdx <= MAX_DIALOGUE_ROUNDS; roundIdx += 1) {
      if (!curQuestion) break
      const expPrompt = roundIdx === 1
        ? `【37% 科研同行研讨（第 ${roundIdx} 轮）· 只读纯文本对话】你的科研导师刚审阅了你前 37% 的工作并提出以下启发问题（当前临时锁定只读态，请勿改码或调终端，直接坦诚作答、讲清你的隐含假设、判断依据与不确定处，倡导 <=1,500 字；讨论结束后将自动解锁全馆资料）：\n\n${curQuestion}`
        : `【37% 科研同行研讨（第 ${roundIdx} 轮追问）· 只读纯文本对话】导师结合你上一轮的回答继续追问（当前保持只读纯文本讨论，请继续坦诚深入回应，倡导 <=1,500 字）：\n\n${curQuestion}`

      const answerText = await askExplorerReadonly(orchestrator, expSessionId, expPrompt, signal)
      dialogueTurns.push({
        question: clipTurnText(curQuestion),
        answer: clipTurnText(answerText || '(探索者未返回文本，按已有轨迹与工件客观诊断)'),
      })

      const isFinalRound = roundIdx >= MAX_DIALOGUE_ROUNDS || !answerText
      const historyMd = dialogueTurns
        .map((t, idx) => `#### 第 ${idx + 1} 轮\n- **导师提问**：\n${t.question}\n\n- **探索者回答**：\n${t.answer}`)
        .join('\n\n')

      const followOrUnlockPrompt = isFinalRound
        ? [
            `阶段 REFLECT_37 · 最终收口解锁（已达第 ${roundIdx}/${MAX_DIALOGUE_ROUNDS} 轮对话）：`,
            historyMd,
            `请立即基于以上完整问答与本节点固定抽中的 2 个反思视角，调用 \`record_reflection_and_unlock_pull(node_id="${node.node_id}", turns=[...], verdict_3state="PIVOT_CONSTRUCTIVE_BET|SUFFICIENT_EVIDENCE|MINIMAL_EXPERIMENT_NEXT|NEED_CONTROL_GROUP", diagnosis_summary_md="...")\` 落库并解锁全馆查阅权限（抽中的 2 个反思维度由系统自动固化登记，无需自选）！`,
          ].join('\n\n')
        : [
            `阶段 REFLECT_37 · 审阅第 ${roundIdx} 轮回答（当前进度 ${roundIdx}/${MAX_DIALOGUE_ROUNDS} 轮）：`,
            historyMd,
            `- **若本轮问答已触及本质并达成清晰认知（常见为 1–2 轮）**：请直接调用 \`record_reflection_and_unlock_pull(node_id="${node.node_id}", turns=[...], verdict_3state="...", diagnosis_summary_md="...")\` 落库解锁全馆（本节点固定抽中的 2 个反思维度由系统自动绑定）；`,
            `- **若探索者的回答中暴露出关键盲区、仍需继续深挖 1 轮（最多至第 ${MAX_DIALOGUE_ROUNDS} 轮）**：暂不调用解锁工具，直接输出你的下一轮聚焦追问纯文本（倡导 <=1,500 字），宿主会自动转发给探索者继续对话。`,
          ].join('\n\n')

      const compRes = await runner({
        role: 'lineage_companion',
        sessionId: compSid,
        nodeId: node.node_id,
        branchId: node.branch_id,
        questionId: node.question_id,
        cwd: node.worktree_abs_path,
        uiLabel: formatNodeSessionTitle('lineage_companion', {
          questionId: node.question_id,
          nodeId: node.node_id,
          suffix: isFinalRound ? '37%解锁' : `37%研讨R${roundIdx + 1}`,
        }),
        shortTransaction: true,
        keepAliveAfterIdle: false,
        archiveOnComplete: false,
        signal,
        prompt: followOrUnlockPrompt,
      })

      const hit = (compRes?.turnSignals || []).find(
        (s) => s.toolName === 'record_reflection_and_unlock_pull' && s.receipt?.ok !== false,
      )
      if (hit?.receipt) {
        unlockSignalReceipt = hit.receipt
        break
      }

      const nextQ = String(compRes?.lastAssistantText || '').trim()
      if (isFinalRound || !nextQ) {
        break
      }
      curQuestion = nextQ
    }

    // 兜底：无论对话进行了 0 轮还是 1–3 轮，只要结束时尚未落库解锁，带完整问答记录执行一次强制收口
    if (!unlockSignalReceipt) {
      const finalHistory = dialogueTurns.length > 0
        ? dialogueTurns
            .map((t, idx) => `#### 第 ${idx + 1} 轮\n- **导师提问**：\n${t.question}\n\n- **探索者回答**：\n${t.answer}`)
            .join('\n\n')
        : '（探索者在只读研讨回合未返回有效文本，请直接依据前 37% 轨迹与工作台工件做客观诊断）'
      const compFallback = await runner({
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
        prompt: `研讨对话已结束，但尚未成功解锁全馆。请立即基于以下材料与本节点固定抽中的 2 个反思视角调用 \`record_reflection_and_unlock_pull(node_id="${node.node_id}", turns=[...], verdict_3state="...", diagnosis_summary_md="...")\` 完成落库解锁：\n\n${finalHistory}`,
      })
      const hit = (compFallback?.turnSignals || []).find(
        (s) => s.toolName === 'record_reflection_and_unlock_pull' && s.receipt?.ok !== false,
      )
      if (hit?.receipt) unlockSignalReceipt = hit.receipt
    }
  } finally {
    if (typeof orchestrator.setSessionReadonly === 'function') {
      orchestrator.setSessionReadonly(expSessionId, false)
    }
    if (typeof disposeCompanionFn === 'function') {
      await disposeCompanionFn(orchestrator, node.node_id, 'completed')
    }
  }

  let unlocked = Boolean(unlockSignalReceipt)
  const recData = unlockSignalReceipt?.data || {}
  if (!unlocked) {
    const controlBridge = orchestrator.bridge || (typeof orchestrator.control === 'function' ? { control: orchestrator.control } : null)
    if (controlBridge) {
      try {
        // 严格只读复核 DB 解锁状态，绝不借 sync_pressure 把旧 node.pressure_tokens 写回倒退清零
        const snapRes = await controlBridge.control('control_plane/schedule_snapshot', {
          workspace_root: orchestrator.workspaceRoot,
        })
        const activeNodes = snapRes?.data?.active_nodes || []
        const curNode = activeNodes.find((n) => String(n?.node_id || '') === String(node.node_id))
        if (curNode?.first_reflection_unlocked) unlocked = true
      } catch {}
    }
  }
  return {
    unlocked,
    roundsCompleted: dialogueTurns.length,
    verdict3State: String(recData.verdict_3state || ''),
    diagnosisSummaryMd: String(recData.diagnosis_summary_md || ''),
  }
}
