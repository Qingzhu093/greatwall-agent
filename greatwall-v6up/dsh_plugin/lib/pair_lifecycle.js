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
import { exportExplorerTraceToWorktree } from './blackbox_projection.js'
import { loadCompanionHandoffSection, loadCompanionPhaseTemplate } from './host/companion_prompt_loader.js'
import { runReflect37SocraticDialogue as runReflect37DialogueImpl } from './host/reflect_dialogue.js'
import { isTransientProviderError, waitWithAbort } from './runtime/transient_retry.js'
import fs from 'node:fs'
import path from 'node:path'
import { isGentleExitReason, sampleAgentContextPressure, syncLivePressureToDb } from './clock_and_turn_gap.js'
import { formatNodeSessionTitle } from './prompts.js'

const ACTIVE_EXPLORE_STATUSES = new Set(['EXPLORING', 'ACTIVE_REVISING'])

/** 字数预算倡导值（优先读 core_python/config.json 软目标，硬上限在后端静默缓冲）。 */
const DEFAULT_CHAR_BUDGETS = Object.freeze({ spawnGuidance: 600, handoff: 8000, archiveMap: 6000 })

export function resolveCharBudgets(orchestrator) {
  const clk = orchestrator?.runtimeConfig?.session_context_clock || {}
  const pick = (value, fallback) => (Number.isFinite(Number(value)) && Number(value) > 0 ? Number(value) : fallback)
  return {
    spawnGuidance: pick(clk.spawn_guidance_soft_chars ?? clk.max_spawn_guidance_chars, DEFAULT_CHAR_BUDGETS.spawnGuidance),
    handoff: pick(clk.max_handoff_chars, DEFAULT_CHAR_BUDGETS.handoff),
    archiveMap: pick(clk.max_archive_map_soft_chars ?? clk.max_archive_map_chars, DEFAULT_CHAR_BUDGETS.archiveMap),
  }
}

/**
 * 持久化待交班封存标记（v0.4 纯净 `HANDOFF_SEAL` 与 `explorer_summary_md`）。
 */
export async function recordPendingHandoff(control, {
  workspaceRoot, nodeId, mode = 'HANDOFF_SEAL', explorerSummaryMd = '', reason = '',
} = {}) {
  if (typeof control !== 'function' || !nodeId) return null
  return control('control_plane/record_pending_handoff', {
    workspace_root: workspaceRoot,
    node_id: nodeId,
    mode,
    explorer_summary_md: String(explorerSummaryMd || ''),
    reason,
  }).catch(() => null)
}

export function scanPreClonedMounts(worktreeAbsPath) {
  const found = []
  for (const dirName of ['.greatwall_donors', '.greatwall_library']) {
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

/** 读取并核销节点待读的人类导师/总控便签与祖先失效预警，避免便签滞留 DB 黑洞。 */
export async function drainPendingAdvisorNotes(controlBridge, workspaceRoot, nodeId) {
  if (!controlBridge || typeof controlBridge.control !== 'function' || !nodeId) return ''
  try {
    const res = await controlBridge.control('control_plane/operator_notes', {
      workspace_root: workspaceRoot,
      node_id: nodeId,
    })
    const notes = res?.data?.notes || res?.notes || []
    if (!Array.isArray(notes) || notes.length === 0) return ''
    const lines = []
    for (const item of notes) {
      if (!item || typeof item !== 'object') continue
      const body = String(item.note_md || item.message || item.text || '').trim()
      const nid = String(item.id || item.note_id || '').trim()
      if (body) lines.push(`- ${body}`)
      if (nid) {
        await controlBridge.control('control_plane/operator_ack_note', {
          workspace_root: workspaceRoot,
          node_id: nodeId,
          note: { id: nid },
        }).catch(() => {})
      }
    }
    if (lines.length === 0) return ''
    return `\n\n【人类导师 / 总控实时指导便签（请立即在当前研究中遵照执行）】\n${lines.join('\n')}\n`
  } catch {
    return ''
  }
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

/** PRE_SPAWN：确定性会话 ID `gw-comp-<node_id>` 写开局科研医嘱，写完即可释句柄（后续阶段原生 resume 唤醒，System Prompt 全程不变锁死 KV Cache）。 */
export async function runPreSpawnBriefingWithCompanion(port, node, { signal = null } = {}) {
  const budgets = resolveCharBudgets(port)
  const compSid = resolveCompanionSessionId(node)
  const runner = typeof port.resumeOrSpawnAgent === 'function' ? port.resumeOrSpawnAgent : port.spawnAndRunAgent
  const preSpawnTemplate = loadCompanionPhaseTemplate('PRE_SPAWN', {
    corePythonRoot: port?.corePythonRoot || '',
    vars: {
      branch_id: node.branch_id || '',
      node_id: node.node_id || '',
      family_id: node.family_id || '',
      question_id: node.question_id || '',
      spawn_guidance_budget: budgets.spawnGuidance,
    },
  })
  const preSpawnPrompt = [
    `阶段 PRE_SPAWN（node_id="${node.node_id}" | branch_id="${node.branch_id}" | question_id="${node.question_id}" | branch_kind="${node.branch_kind || 'PURE'}"）`,
    preSpawnTemplate || '### 阶段任务书：开局准备（PRE_SPAWN）',
    '---',
    `请先调用 \`get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="PRE_SPAWN")\` 查阅本树演化树图、父代微仓库、待融合供体、兄弟在途占坑、审稿反馈与委任状；按需使用 \`pull_lineage(node_id="${node.node_id}", mode="checkout", target_node_id="...")\` 为探索者准备本地可写参考副本（无需硬塞则刻意留白）；最后调用 \`save_spawn_guidance(branch_id="${node.branch_id}", node_id="${node.node_id}", focus_guidance_md="...", active_claim_md="...")\` 提交不超过 ${budgets.spawnGuidance} 字的清晰科研医嘱与占坑声明。`,
  ].join('\n\n')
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
    prompt: preSpawnPrompt,
  })
  return compRes
}

/** REFLECT_37：委派至 host/reflect_dialogue.js 执行 1–2 轮（最多 3 轮硬顶）温和严谨的科研导师同行研讨对话。 */
export async function runReflect37SocraticDialogue(orchestrator, node, expSessionId, latestBlackbox, signal) {
  return runReflect37DialogueImpl(orchestrator, node, expSessionId, latestBlackbox, signal, {
    disposeCompanionFn: disposeNodeCompanion,
  })
}

/** HANDOFF_SEAL / CRASH_RECOVERY：按确定性 `gw-comp-<node_id>` 原生 resume，并按 MAIN / REVISE / CRASH 分段注入任务书封存落库。 */
export async function runHandoffWithCompanion(
  orchestrator,
  node,
  {
    mode = 'HANDOFF_SEAL',
    latestBlackbox = '',
    explorerSummaryText = '',
    interruptReason = '',
    signal = null,
  } = {},
) {
  const isCrash = mode === 'CRASH_RECOVERY'
  const compSid = resolveCompanionSessionId(node)
  const effectiveSummary = String(explorerSummaryText || node?.explorer_summary_md || '').trim()
  const gentleReason = isGentleExitReason(interruptReason) ? interruptReason
    : (isGentleExitReason(node?.pending_handoff_reason) ? node.pending_handoff_reason : '')

  const isReviseLeaf = Boolean(Number(node?.is_revise_leaf || 0))
    || String(node?.node_status || '') === 'ACTIVE_REVISING'
    || String(node?.claimed_lead_kind || '') === 'REVISE_MANUSCRIPT'
  const revisionMode = String(node?.revision_mode || 'FIX').trim().toUpperCase() === 'SALVAGE' ? 'SALVAGE' : 'FIX'
  const targetReviewId = String(node?.target_review_id || '').trim()
  const sectionKey = isCrash ? 'CRASH' : (isReviseLeaf ? 'REVISE' : 'MAIN')
  const sectionMd = loadCompanionHandoffSection(sectionKey, {
    corePythonRoot: orchestrator?.corePythonRoot || '',
    vars: {
      branch_id: node.branch_id || '',
      node_id: node.node_id || '',
      family_id: node.family_id || '',
      question_id: node.question_id || '',
      revision_mode: revisionMode,
      target_review_id: targetReviewId || '(见 get_companion_context 返回的 target_review_id)',
      interrupt_reason: interruptReason || gentleReason || 'unknown',
    },
  })

  const promptBody = isCrash
    ? [
        `阶段 CRASH_RECOVERY（node_id="${node.node_id}" | branch_id="${node.branch_id}" | 中断原因：${interruptReason || 'unknown'}）`,
        sectionMd || '### 阶段任务书：异常中断抢救（CRASH_RECOVERY）',
        '---',
        '### 中断前行为时间线摘要',
        latestBlackbox || '（无额外轨迹，请直接以工作台工件与客观观测为准）',
        `请调用 \`get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="CRASH_RECOVERY")\` 核查 \`worktree_inventory\` 与正式观测：只要存在有价值的推导、实验数据或代码产物即设 \`is_empty_crash=false\` 抢救封存；确无有效成果才设 \`is_empty_crash=true\`，最后调 \`submit_node_handoff\` 落库。`,
      ].join('\n\n')
    : (isReviseLeaf
      ? [
          `阶段 HANDOFF_SEAL【独立退修叶子收尾 · 模式 ${revisionMode}】（node_id="${node.node_id}" | branch_id="${node.branch_id}"${targetReviewId ? ` | target_review_id="${targetReviewId}"` : ''}${gentleReason ? ` | 温和退场原因：${String(gentleReason).slice(0, 72)}` : ''}）`,
          sectionMd || '### 阶段任务书：退修叶子交班（HANDOFF_SEAL · REVISE）',
          '---',
          '### 退修专员交班摘要',
          effectiveSummary || '（请直接对照工作台根目录 REVISION_TASK.md 与修改后的 papers/<slug>/ 核对）',
          `请先调用 \`get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="HANDOFF_SEAL")\` 核对 \`worktree_inventory\` 与 \`REVISION_TASK.md\`，随后调用 \`submit_node_handoff\` 极简收尾：`,
          revisionMode === 'SALVAGE'
            ? '- **本单为 `SALVAGE` 废稿打捞**：若已抽取出独立成立、自测通过的小论文，将其填入 `manuscript_submissions` 且**留空 `revises_review_id`**（内核会自动关联 `salvaged_from_review_id`、新开独立稿件谱系并重走 Stage 1）；若经验证确无可抢救的独立价值，留空 `manuscript_submissions` 并在 `readme_md` 写明原因（原稿已入 L2，绝不重复写库）。'
            : `- **本单为 \`FIX\` 定点退修**：若 Stage 2 硬伤已逐条修完并复跑自测通过，在 \`manuscript_submissions\` 中填入匹配的 **\`revises_review_id="${targetReviewId || '<target_review_id>'}"\`** 重投（系统将跳过 Stage 1 直通 Stage 2 红队复验）；若实证确认硬伤在当前框架下确不可修通，留空 \`manuscript_submissions\` 并在 \`readme_md\` 坦诚写明原因。`,
          '- 退修节点是纯叶子：禁止派生主线前沿工单，也不要改动树状态。',
        ].join('\n\n')
      : [
          `阶段 HANDOFF_SEAL（node_id="${node.node_id}" | branch_id="${node.branch_id}"${gentleReason ? ` | 温和退场原因：${String(gentleReason).slice(0, 72)}` : ''}）`,
          sectionMd || '### 阶段任务书：主线清醒交班（HANDOFF_SEAL · MAIN）',
          '---',
          '### 探索者亲笔科研遗嘱',
          effectiveSummary || '（请直接依据工作台文件与正式观测记录核对）',
          '### 探索者退场前行为时间线摘要',
          latestBlackbox || '（无额外轨迹）',
          `请先调用 \`get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="HANDOFF_SEAL")\`，先看回执里带父子 \`[NEW/MODIFIED/UNCHANGED]\` 增量标注与本地 \`git_status_short\` 的 \`worktree_inventory\`（勿对根目录盲调 \`glob("**/*")\`），按上述任务书筛好 \`curated_packages\`、写清 \`about_md / topics / readme_md\`、按宁缺毋滥原则提交 0–2 条高质量 \`proposed_frontier_leads\` 与按需送审 \`manuscript_submissions\`，最后调用 \`submit_node_handoff\` 原子封存落库。`,
        ].join('\n\n'))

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
        suffix: isCrash ? '崩溃抢救' : (isReviseLeaf ? '退修极简收尾' : '85%清醒交班'),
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
  const preClonedMounts = scanPreClonedMounts(node.worktree_abs_path)
  // v0.4：优先取子题级 question_goal_md（全卷原文，绝不 slice 腰斩）；仅单子题课题回退全卷目标
  const subRuntime = Array.isArray(snap?.subproblem_runtime_state) ? snap.subproblem_runtime_state : []
  const subRow = subRuntime.find((s) => String(s?.question_id || '') === String(qid))
  const goalMd = String(
    subRow?.question_goal_md
      || snap?.subproblem_states?.[qid]?.question_goal_md
      || (Array.isArray(snap?.required_questions) && snap.required_questions.length === 1 ? snap?.goal_and_completion_md : '')
      || '',
  ).trim()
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

  // v0.4 开局上下文（B-14）：废除全卷契约 slice(0,1200) 腰斩与 18KB 五段式看板，改用
  // get_library_overview（全卷目标 + 仪器一句话名录 + 外藏 [R###] 菜单）+ pull_lineage(mode=tree)（<10KB 演化树图与完整 OPEN 池）
  // + 伴随已落库的 <=600 字导师战略寄语 spawn_guidance_md（及 REVISION_TASK.md 退修提示）构成高信噪比开局。
  const budgets = resolveCharBudgets(orchestrator)
  const spawnGuidanceMd = String(node.spawn_guidance_md || '').trim()
  const isReviseShortSlot = Boolean(Number(node.is_revise_leaf || 0))
    || String(node.node_status || '') === 'ACTIVE_REVISING'
    || String(node.claimed_lead_kind || '') === 'REVISE_MANUSCRIPT'
  const revisionMode = String(node.revision_mode || 'FIX').trim().toUpperCase() === 'SALVAGE' ? 'SALVAGE' : 'FIX'
  const revisionTaskHint = isReviseShortSlot
    ? (revisionMode === 'SALVAGE'
        ? '### 独立退修任务（SALVAGE 废稿打捞 · 纯叶子短槽）\n你是独立退修专员（`SALVAGE` 模式）：原稿主结论已被证伪，但审稿人发现了值得抢救的独立局部引理、反例或方法。请通读根目录 `REVISION_TASK.md`，把这部分真正成立的成果从废稿中完整剥离出来，补全独立自洽的证明或实验验证，写成一篇边界清晰的独立小论文放在 `papers/<slug>/`（严禁依赖原废稿失效结论）；核验通过后立即汇报闭环清单并结束回合。若复验发现该局部结论同样站不住脚，坦诚写明原因后直接停手。'
        : '### 独立退修任务（FIX 定点修复 · 纯叶子短槽）\n你是独立退修专员（`FIX` 模式），而非主线开放探索者。请立刻通读根目录 `REVISION_TASK.md`，只围绕 Stage 2 红队锁定的 1–3 条核心硬伤补齐证明、对照或仪器观测，并同步更新 `papers/<slug>/paper.md`（保留原有样本量、置信区间与成立边界，勿借退修另起炉灶或扩写无关新定理）。全部核验无误（或实证确认某条在当前框架下确不可修通）后，立即汇报逐条闭环清单并自然结束回合，交由伴随重投 Stage 2。')
    : ''
  const taskContextParts = [
    '## 当前分配工作区与任务契约',
    `- node_id: \`${node.node_id}\` | branch_id: \`${node.branch_id}\` | family_id: \`${node.family_id || ''}\` | question_id: \`${qid}\` (口径 v${specRev})`,
    `- branch_kind: \`${node.branch_kind || 'PURE'}\` | effective_context_window: \`${effWindow}\` tokens${isReviseShortSlot ? `（独立退修纯叶子短槽 · 模式 ${revisionMode}：已解锁全馆、跳过 37%/62% 节点，修完自测通过直接结束回合）` : '（上下文水位节律：37% 导师研讨解锁全馆 / 62% 自由探索休假 / 85% 交班封存）'}`,
    `- worktree_abs_path: \`${node.worktree_abs_path}\`（除官方只读 \`inputs/\` 外，工作台与预拉取的参考目录均可自由读写，并已初始化本地轻 Git 方便你用 \`git status / git diff\` 自查修改）`,
    '- 越界退回守则：若人类在聊天窗提出改题/停他枝/结题等全局诉求，立即调用 `handback_to_chief` 原样退回总控，绝不越权执行。',
    isReviseShortSlot
      ? ''
      : ('### 0% 开局两步（建议先完成）\n' +
        `1. \`get_library_overview(question_id="${qid}")\`：一次取回本子题完整目标、活跃仪器名录与可查外部文献 [R###]（前 37% 上下文先保持独立思考，不直接读院内其他学派结论）。\n` +
        '2. `pull_lineage(mode="tree")`：查看本学派演化树图、研究方向定位与历史微仓库；需要精读某代用 `mode="readme"`，随时可用 `mode="checkout"` 把历史代码完整拷贝到本地 `.greatwall_donors/<nid>/` 自由修改运行。'),
    goalMd ? `### 子题目标与完成判据（全卷原文）\n${goalMd}` : '',
    instrumentsMd ? `### 本子题活跃科研仪器（调跑前先查 INST 手册）\n${instrumentsMd}` : '',
    preClonedMounts.length ? `### 伴随已预备的本地可写参考目录（可自由改动运行，不影响上游原件）\n${preClonedMounts.map((d) => `- \`${d}\``).join('\n')}` : '',
    node.branch_kind === 'HUMAN_SEEDED' ? '### 人类研究蓝图\n请先完整读取 inputs/human_seed_blueprint.md，再按当前任务验证其中的推导。' : '',
    spawnGuidanceMd ? `### 导师开局医嘱（${spawnGuidanceMd.length} 字 / 上限 ${budgets.spawnGuidance} 字；用于校准方向，不是强制路线）\n${spawnGuidanceMd}` : '',
    revisionTaskHint,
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

  const isResumingProgress = Number(node.pressure_tokens || 0) > 0
  const initialAdvisorNotes = await drainPendingAdvisorNotes(initControlBridge, orchestrator.workspaceRoot, node.node_id)
  const initialExplorerPrompt = (isResumingProgress
    ? (isReviseShortSlot
        ? `本退修短槽（node_id="${node.node_id}"，模式 ${revisionMode}，子题 ${qid} 口径 v${specRev}）已从中断处恢复原有上下文与工作台：请直接承接中断前进度继续完成 \`REVISION_TASK.md\` 中未闭环的修订与验证，核验无误后输出逐条闭环清单并结束回合。`
        : `本节点（node_id="${node.node_id}"，子题 ${qid} 口径 v${specRev}）已从中断处恢复原有上下文与工作台（历史记录、文件与权限均保留）：请直接承接中断前的研究、评测或稿件收口继续推进。`)
    : (isReviseShortSlot
        ? (revisionMode === 'SALVAGE'
            ? `本节点（node_id="${node.node_id}"，子题 ${qid} 口径 v${specRev}）为废稿打捞短槽（SALVAGE）：请立即通读根目录 \`REVISION_TASK.md\`，将审稿人指出的独立局部引理/反例/方法从原稿剥离并补足独立证明与验证，整理为边界自洽的独立小论文放入 \`papers/<slug>/\`（绝不依赖原废稿失效结论）；核验通过（或确认无法独立成立）后立即汇报清单并结束回合。`
            : `本节点（node_id="${node.node_id}"，子题 ${qid} 口径 v${specRev}）为定点退修短槽（FIX）：请立即通读根目录 \`REVISION_TASK.md\`，只围绕 Stage 2 锁定的 1–3 条核心硬伤补齐证明/对照/复跑验真并更新 \`papers/<slug>/\`（勿另起炉灶或扩写无关新定理）；全部闭环或实证确认无解后，立即汇报逐条修改闭环清单并自然结束回合。`)
        : (String(node.branch_kind || '').toUpperCase() === 'SYNTHESIS'
            ? `请面向子题 ${qid}（node_id="${node.node_id}"，口径 v${specRev} · 跨树合体分支 SYNTHESIS）开展探索：先调 get_library_overview(question_id="${qid}") 与 pull_lineage(mode="tree") 摸清双亲路线与任务边界；本地预拉取或 \`checkout\` 的代码目录均可自由修改运行；前 37% 上下文期间你可直接查阅本分支及双亲学派历史仓库与双亲已发表 L3，请聚焦验证真正超越任一单边母树的新耦合机制，到 37% 水位与导师讨论后解锁全馆资料。`
            : `请面向子题 ${qid}（node_id="${node.node_id}"，口径 v${specRev}）开展探索：先调 get_library_overview(question_id="${qid}") 与 pull_lineage(mode="tree") 摸清题目目标与本学派既有积累；本地预拉取或 \`checkout\` 的历史仓库均可自由读写，并随时可用 \`git status / git diff\` 核对改动；前 37% 上下文依托本学派谱系、inputs/ 与外部文献 [R###] 独立攻坚，到 37% 与科研导师交流后解锁全馆其他学派的 L2/L3 与专题综述。`))) + initialAdvisorNotes

  const expRes = await runner({
    role: 'explorer',
    promptKey: isReviseShortSlot ? 'reviser' : 'explorer',
    sessionId: expSessionId,
    nodeId: node.node_id,
    branchId: node.branch_id,
    questionId: qid,
    cwd: node.worktree_abs_path,
    uiLabel: formatNodeSessionTitle('explorer', {
      questionId: qid,
      nodeId: node.node_id,
      suffix: isReviseShortSlot ? (revisionMode === 'SALVAGE' ? '打捞退修' : '定点退修') : '',
    }),
    shortTransaction: false,
    signal,
    taskContextText: taskContextParts.join('\n\n'),
    prompt: initialExplorerPrompt,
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
  let explorerSummaryText = ''
  let reflectedDone = Boolean(node.first_reflection_unlocked)
  const reflectPct = Number(orchestrator.getContextReflectPct?.() ?? 0.37)
  const holidayPct = orchestrator.getContextHolidayPct?.() ?? 0.62
  const handoffPct = Number(orchestrator.getContextHandoffPct?.() ?? 0.85)
  let latestPressurePct = Math.max(0, Number(node.pressure_tokens || 0)) / Math.max(1, Number(effWindow || 360000))
  // 粗粒度研发节律相位提示：不提前暗示“临近交班/收口”，由宿主在抵达 85% 交班线时自动插队切入只读遗嘱回合
  const formatWaterlineBanner = () => {
    if (reflectedDone && !holidayDue && latestPressurePct >= holidayPct) {
      return '【研究节律：中后段深化推进期（已完成 62% 夜科学，请继续扎实推进核心验证、代码迭代或论文打磨）】\n'
    }
    if (reflectedDone) {
      return latestPressurePct >= holidayPct - 0.07
        ? '【研究节律：临近 62% 夜科学漫游（请先将当前关键推导或验证推向阶段闭环）】\n'
        : '【研究节律：全馆解锁深化攻坚期（距 62% 夜科学漫游尚充裕）】\n'
    }
    return latestPressurePct >= reflectPct - 0.07
      ? '【研究节律：临近 37% 科研导师研讨（请把当前核心推导或最小原型推至清晰检查点）】\n'
      : '【研究节律：独立深潜期（早期，距 37% 科研导师研讨尚充裕）】\n'
  }
  let holidayDue = false
  let justFinishedHoliday = false
  let networkReconnectAttempts = 0
  const MAX_NETWORK_RECONNECT_ATTEMPTS = 2
  let currentTurnSignals = expRes.turnSignals || []
  let currentNativeThresholds = expRes.nativeThresholds || []
  // 续跑同一历史会话时，以节点已记账水位作为基线，仅增量累加本次新增 Token
  let lastAccountedTokens = Math.max(0, Number(node.pressure_tokens || 0))

  /** 瞬时断网/TLS 重置原地挂起重连（最多 2 次 × 30s），绝不误杀高进度活跃节点进 CRASH_RECOVERY。 */
  const tryRecoverTransientNetwork = async (reasonObj) => {
    let curReason = reasonObj
    while (networkReconnectAttempts < MAX_NETWORK_RECONNECT_ATTEMPTS) {
      if (signal?.aborted || terminatedExternally || yieldedToHuman || pausedByHost) return false
      if (!expRes.handle?.agent || typeof orchestrator.continueAliveAgent !== 'function') return false
      if (!isTransientProviderError(curReason)) return false
      networkReconnectAttempts += 1
      orchestrator.recordEvent?.('explorer_waiting_network_reconnect', {
        nodeId: node.node_id,
        attempt: networkReconnectAttempts,
        maxAttempts: MAX_NETWORK_RECONNECT_ATTEMPTS,
        reason: String(typeof curReason === 'string' ? curReason : JSON.stringify(curReason || '')).slice(0, 200),
      })
      try {
        await waitWithAbort(30_000, signal)
      } catch {
        return false
      }
      if (signal?.aborted) return false
      const rec = await orchestrator.continueAliveAgent(
        expSessionId,
        '【网络抖动已自动重连】上一回合因瞬时网络中断暂停，你的工作台文件与上下文均完好无损。请直接接着中断前的步骤继续推进。',
        { signal },
      )
      latestBlackbox = rec.blackboxSummary || latestBlackbox
      lastTurnEndReason = rec.turnEndReason ?? lastTurnEndReason
      currentTurnSignals = rec.turnSignals || []
      currentNativeThresholds = rec.nativeThresholds || []
      if (!rec.isAbnormalEnd) {
        interrupted = false
        interruptReason = ''
        networkReconnectAttempts = 0
        return true
      }
      curReason = rec.turnEndReason || 'network_reconnect_failed'
      interruptReason = rec.turnEndReason ? JSON.stringify(rec.turnEndReason) : 'network_reconnect_failed'
    }
    return false
  }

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
      const sample = typeof orchestrator.sampleContextPressure === 'function'
        ? orchestrator.sampleContextPressure(expRes.handle?.agent, effWindow)
        : sampleAgentContextPressure(orchestrator.ctx, expRes.handle?.agent, effWindow)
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

      const syncRes = typeof orchestrator.syncLivePressure === 'function'
        ? await orchestrator.syncLivePressure(expRes.handle?.agent, node.node_id, effWindow)
        : await syncLivePressureToDb(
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
      // B-07：温和退场四前缀（缩编 / 圆桌休眠 / 剪枝 / 归档）一律先走完只读亲笔总结 + HANDOFF_SEAL 封存，
      // 绝不落进下面「普通宿主暂停」分支被当作缩编木乃伊直接丢弃。
      if (ctrlState === 'DRAIN_AFTER_TURN' && isGentleExitReason(rowData.pending_handoff_reason)) {
        waveHibernateReason = String(rowData.pending_handoff_reason)
        finishCurrentTurn = true
        orchestrator.recordEvent?.('explorer_gentle_exit_seal', { nodeId: node.node_id, reason: waveHibernateReason })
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
      const syncedTokens = Number(rowData.pressure_tokens ?? curTokens ?? 0)
      const syncedWin = Math.max(1, Number(rowData.effective_context_window || effWindow || 360000))
      latestPressurePct = Math.max(0, syncedTokens / syncedWin)
      holidayDue = reflectedDone && rowData.holiday_completed === false
        && latestPressurePct >= holidayPct
      if (rowData.trigger === 'HANDOFF_SEAL' && !hasTrigger('HANDOFF_SEAL')) {
        currentNativeThresholds.push({ trigger: 'HANDOFF_SEAL', pressurePct: rowData.pressure_pct, sourceHook: 'db_sync' })
      } else if (rowData.trigger === 'REFLECT_37' && !reflectedDone && !hasTrigger('REFLECT_37')) {
        currentNativeThresholds.push({ trigger: 'REFLECT_37', pressurePct: rowData.pressure_pct, sourceHook: 'db_sync' })
      }
    } catch {}
    return true
  }

  try {
    if (interrupted) {
      await tryRecoverTransientNetwork(lastTurnEndReason)
    }
    let turnsUsed = 1
    while (!interrupted) {
      const stillActive = await checkNodeControlAndStatus()
      if (!stillActive) break
      if (earlyHandoffAuthorized || waveHibernateReason) break
      // 独立退修短槽：专注按 REVISION_TASK.md 修订验真，正常结束回合或达 85% 即可进入 HANDOFF_SEAL 重投；
      // 严禁把意外的 37%/62% 水位钩子中断误判为“退修完成自然退场”，导致未改完正文即被锁只读早退封存！
      if (isReviseShortSlot) {
        const hitEarlyHook = !hasTrigger('HANDOFF_SEAL') && (hasTrigger('REFLECT_37') || hasTrigger('HOLIDAY_52'))
        if (!hitEarlyHook) break
        currentTurnSignals = currentTurnSignals.filter((s) => s.trigger !== 'REFLECT_37' && s.trigger !== 'HOLIDAY_52')
        currentNativeThresholds = currentNativeThresholds.filter((t) => t.trigger !== 'REFLECT_37' && t.trigger !== 'HOLIDAY_52')
        const contRevise = await orchestrator.continueAliveAgent(
          expSessionId,
          `${formatWaterlineBanner()}【退修短槽免中断续推】你当前为独立退修短槽，不受 37% 反思或 62% 夜科学漫游打断（仅受 85.0% 强制上限保护）。请继续完成 \`REVISION_TASK.md\` 中尚未做完的复验与 \`papers/<slug>/\` 正文过账修订；全部核验无误后再总结修改清单并自然结束回合进入重投。`,
          { signal },
        )
        turnsUsed += 1
        latestBlackbox = contRevise.blackboxSummary || latestBlackbox
        lastTurnEndReason = contRevise.turnEndReason ?? lastTurnEndReason
        currentTurnSignals = contRevise.turnSignals || []
        currentNativeThresholds = contRevise.nativeThresholds || []
        if (contRevise.isAbnormalEnd) {
          interrupted = true
          interruptReason = contRevise.turnEndReason ? JSON.stringify(contRevise.turnEndReason) : 'continued_aborted'
          await tryRecoverTransientNetwork(lastTurnEndReason)
        }
        continue
      }
      // 85% HANDOFF_SEAL 严格高于 62% 夜科学，避免单步暴涨跨越双线时先卡进夜科学再交班
      if (hasTrigger('HANDOFF_SEAL')) break
      if (holidayDue) {
        const holidayReply = await runContextHoliday(orchestrator, node.node_id, expSessionId, holidayPct, signal)
        if (holidayReply) {
          justFinishedHoliday = true
          latestBlackbox = holidayReply.blackboxSummary || latestBlackbox
          lastTurnEndReason = holidayReply.turnEndReason ?? lastTurnEndReason
          currentTurnSignals = holidayReply.turnSignals || currentTurnSignals
          currentNativeThresholds = holidayReply.nativeThresholds || currentNativeThresholds
          if (holidayReply.isAbnormalEnd) {
            interrupted = true
            interruptReason = JSON.stringify(holidayReply.turnEndReason)
            await tryRecoverTransientNetwork(lastTurnEndReason)
          }
        }
        continue
      }

      if (hasTrigger('REFLECT_37') && !reflectedDone) {
        const refRes = await runReflect37SocraticDialogue(orchestrator, node, expSessionId, latestBlackbox, signal, {
          expSession: expRes.handle?.session || null,
        })
        if (refRes?.unlocked) reflectedDone = true
        if (!(await checkNodeControlAndStatus())) break
        if (earlyHandoffAuthorized) break
        if (holidayDue) continue

        const diagParts = refRes?.diagnosisSummaryMd
          ? `- 导师研讨纪要：${refRes.diagnosisSummaryMd}`
          : ''

        const postReflectNotes = await drainPendingAdvisorNotes(initControlBridge, orchestrator.workspaceRoot, node.node_id)
        const postReflectPrompt = (reflectedDone
          ? `${formatWaterlineBanner()}科研导师已完成 37% 同行研讨，并为你解锁全馆其他学派的 L2/L3 论文与专题综述！\n${diagParts ? `${diagParts}\n` : ''}` +
            `请调 \`get_library_overview(question_id="${qid}")\` 浏览全馆目录，再按编号调 \`get_library_entry\` 把需要的条目拷贝到本地可写目录 \`.greatwall_library/<ID>/\` 直接阅读或做对照实验；也可用 \`pull_lineage(mode="tree"|"readme"|"checkout")\` 核对本学派已有进展。\n` +
            '借他山之石、守自己主线：善用他派已证引理和反例边界来校准判断，但不盲目放弃本学派的独特路线。'
          : `${formatWaterlineBanner()}37% 研讨暂未完成服务端全馆解锁，请先基于当前工作区与外部文献继续推进实质研究。`) + postReflectNotes
        const cont = await orchestrator.continueAliveAgent(expSessionId, postReflectPrompt, { signal })
        turnsUsed += 1
        latestBlackbox = cont.blackboxSummary || latestBlackbox
        lastTurnEndReason = cont.turnEndReason ?? lastTurnEndReason
        currentTurnSignals = cont.turnSignals || currentTurnSignals
        currentNativeThresholds = cont.nativeThresholds || currentNativeThresholds
        if (cont.isAbnormalEnd) {
          interrupted = true
          interruptReason = cont.turnEndReason ? JSON.stringify(cont.turnEndReason) : 'continued_aborted'
          await tryRecoverTransientNetwork(lastTurnEndReason)
        }
        continue
      }

      if (Number.isFinite(maxExploreTurns) && turnsUsed >= maxExploreTurns) {
        interrupted = true
        interruptReason = `TURN_LIMIT_WITHOUT_HANDOFF_SEAL:${turnsUsed}`
        break
      }
      let contPrompt = ''
      if (justFinishedHoliday) {
        justFinishedHoliday = false
        contPrompt = `${formatWaterlineBanner()}已结束 62% 自由探索休假并恢复写码与评测权限。动手落地前，若本代尚未对照全馆最新专题综述 \`[SURVEY-###]\` 或其他学派 \`CORE L3 / [L2]\` 核对关键前提与已证禁区，建议顺手调一次 \`get_library_overview\` 对拍；随后稳步推进后半段核心验证与收口。`
      } else {
        contPrompt = reflectedDone
          ? `${formatWaterlineBanner()}请继续深化核心验证、补齐边界或推进仪器观测与论文/代码整理（到达交班阶段后宿主会自动切入只读遗嘱回合）。`
          : `${formatWaterlineBanner()}请继续深化推导、构造关键测试或调用科研仪器（到达 37% 上下文水位后宿主会自动拉起科研导师同行研讨）。`
      }
      const turnAdvisorNotes = await drainPendingAdvisorNotes(initControlBridge, orchestrator.workspaceRoot, node.node_id)
      const cont = await orchestrator.continueAliveAgent(expSessionId, contPrompt + turnAdvisorNotes, { signal })
      turnsUsed += 1
      if (typeof cont.pressurePct === 'number' && Number.isFinite(cont.pressurePct)) {
        latestPressurePct = Math.max(latestPressurePct, cont.pressurePct)
      }
      latestBlackbox = cont.blackboxSummary || latestBlackbox
      lastTurnEndReason = cont.turnEndReason ?? lastTurnEndReason
      currentTurnSignals = cont.turnSignals || currentTurnSignals
      currentNativeThresholds = cont.nativeThresholds || currentNativeThresholds
      if (cont.isAbnormalEnd) {
        interrupted = true
        interruptReason = cont.turnEndReason ? JSON.stringify(cont.turnEndReason) : 'continued_aborted'
        await tryRecoverTransientNetwork(lastTurnEndReason)
        continue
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
      orchestrator.setSessionReadonly(expSessionId, true, 'HANDOFF_SEAL')
      const isNaturalMainlineHandoff = !waveHibernateReason && !earlyHandoffAuthorized && !isReviseShortSlot
      const willReflectTurn1Prompt = [
        '【85% 终局第一拍 · 停笔自省（只读纯思考，本拍暂不写正式遗嘱）】',
        '你的工作台现已切入只读态，这一代的写码与实验到此为止。请先彻底放下最后几步的代码细节、报错和表格，给自己一个安静的停顿，从高处回望你这一代的整个研究历程：',
        '1. 抛开表面进度与分数涨跌，这一代你真正看穿了这个课题哪一块以前不知道的底牌？你脑中那幅尚未完全写进论文、却最宝贵的“工作直觉（Working Intuition）”长什么样？',
        '2. 诚实地照一次镜子：这一代里，哪一段忙碌其实是躲在安全区或路灯下打转？如果给你一次重来的机会，你会果断砍掉哪块投入，转而去赌哪一个更大胆的方向？',
        '3. 还有哪些中途冒出来的野念头、未竟的独立子问题（Open 问题种子）、62% 夜科学的余烬，或者只是差一口气没打通的旧路线，如果今天你不亲手说出来，就会彻底随你消失？',
        '4. 请完成身份切换——从下一拍起，你不再是执行者，而是下一代素未谋面研究者的导师。想想你想把怎样的眼界、火种和研究胆识交到他手里。',
        '请坦诚、自由地写出你对这一代科研生涯的复盘思考（无需套用任何固定表格）。',
      ].join('\n\n')
      const willFinalTurn2Prompt = [
        '【85% 终局第二拍 · 导师落墨：亲笔《传灯遗嘱》（只读收官回合）】',
        '带着刚才沉淀好的清醒认识，现在请你以**下一代导师**和**本代全部思想资产第一负责人**的身份，为素未谋面的接班人写下正式《传灯遗嘱》（你退场后，伴随导师会直接承接这份遗嘱整理微仓库与交接给下一代）：',
        '1. **工作直觉与本代真知**：概括本代最扎实的推进、核心文件入口与有效 `[Obs-###]`，并把难以写进冰冷代码里的核心工作直觉、结构图像和最值得深挖的反常线索讲透；',
        '2. **失败解剖与“复活条件”**：如实记录本代排除、降级或半途搁置的尝试——写清究竟是底层机制真失效还是当前实现/前提太死，并标明在什么新条件或新视角下值得让它死灰复燃；',
        '3. **给下一代的头号构造性赌注（回答机会成本）**：如果下一代只有一个完整班次，你最建议他**直接构造什么新机制或联合松弛哪些耦合前提**？说清机会成本，把“怎么动手”的自由完整留给后人，不为后代设置“先不改策略只跑归因账本”的保守门槛；',
        '4. **亲手整理的未竟火种库（Open 种子 + 夜科学余烬 + 跨派线索）**：不要全指望伴随或研讨会代劳——亲自列出 1–3 条本代无暇验证但值得挂进全院 Open 池的独立子问题、夜科学延伸火花，或值得跨学派碰撞的新思路（如果本支路确已挖透或收敛，也请在此坦诚说明）；',
        '5. **临别品味嘱托**：用 2–4 句老教授赠言，提醒接班人在这条路上最该警惕哪种“看似严谨实则平庸”的诱惑，以及应当守住怎样的科研胆识与品味。',
      ].join('\n\n')
      const willPrompt = waveHibernateReason
        ? `【温和退场 · 只读清醒交班】节点被温和退场（${String(waveHibernateReason).slice(0, 72)}）回收，但本代成果绝不作废：请只读列出已完成的客观事实、绑定观测编号、产物路径与一句留给下一代的前沿遗嘱，随后由伴随导师完成 HANDOFF_SEAL 封存。`
        : earlyHandoffAuthorized
        ? '【人类授权提前交班 · 只读文本回合】已锁定只读态，请亲笔总结本代客观成果、已证实死胡同与留给下一代的《科研遗嘱》，写完即退场封存。'
        : isReviseShortSlot
        ? `【退修短槽（${revisionMode}）· 只读交班摘要】已锁定只读态（请勿改码或写文件），请简洁明确地向伴随导师汇总：(1) 已修订或新整理的 \`papers/<slug>/\` 稿件路径与核心改动；(2) 对照 \`REVISION_TASK.md\` 逐条审稿意见的闭环状态与绑定正式观测编号；(3) 是否已满足${revisionMode === 'SALVAGE' ? '独立打捞送审' : '重投 Stage 2 盲审'}条件（或确认哪条在当前框架下确不可成立）。写完即交由伴随封存。`
        : willFinalTurn2Prompt
      try {
        // v0.4.3-alpha.7 主线 85% 双拍传灯仪式：先 Turn 1 终生自省沉淀认知，再 Turn 2 导师视角亲笔落墨《传灯遗嘱》
        let reflectTurn1Text = ''
        if (isNaturalMainlineHandoff && !signal?.aborted) {
          const reflectTurn = await orchestrator.continueAliveAgent(expSessionId, willReflectTurn1Prompt, { signal })
          const gotRefNew = reflectTurn.hasNewAssistantReply !== false
          reflectTurn1Text = gotRefNew ? String(reflectTurn.lastAssistantText || '').trim() : ''
          latestBlackbox = reflectTurn.blackboxSummary || latestBlackbox
          lastTurnEndReason = reflectTurn.turnEndReason ?? lastTurnEndReason
        }
        let willTurn = await orchestrator.continueAliveAgent(expSessionId, willPrompt, { signal })
        const gotNew = willTurn.hasNewAssistantReply !== false
        explorerSummaryText = gotNew ? String(willTurn.lastAssistantText || '').trim() : ''
        latestBlackbox = willTurn.blackboxSummary || latestBlackbox
        lastTurnEndReason = willTurn.turnEndReason ?? lastTurnEndReason
        // 双保险：若遗嘱回合偶发空回复（且绝不拿上一轮历史文本充数），干净补发 1 次
        if (!explorerSummaryText && !signal?.aborted) {
          orchestrator.recordEvent?.('will_turn_empty_retry', { nodeId: node.node_id, gotNew })
          willTurn = await orchestrator.continueAliveAgent(
            expSessionId,
            '上一拍未收到你的文字遗嘱（当前为纯文本只读收官回合，不会触发写工具）。请以导师身份直接输出亲笔《传灯遗嘱》（工作直觉与真知 / 失败解剖与复活条件 / 头号构造性赌注与机会成本 / 未竟火种库 / 临别品味嘱托），写完即封存。',
            { signal },
          )
          const retryNew = willTurn.hasNewAssistantReply !== false
          explorerSummaryText = retryNew ? String(willTurn.lastAssistantText || '').trim() : ''
          latestBlackbox = willTurn.blackboxSummary || latestBlackbox
          lastTurnEndReason = willTurn.turnEndReason ?? lastTurnEndReason
        }
        // 极端兜底：若 Turn 2 二次仍为空但 Turn 1 终生自省有实质文本，保底回退到 Turn 1 自省不白白丢失洞见
        if (!explorerSummaryText && reflectTurn1Text) {
          explorerSummaryText = reflectTurn1Text
        }
      } catch {}
      if (!explorerSummaryText) {
        explorerSummaryText = '（已达交班水位或温和退场，请伴随导师直接依据工作树最新工件与正式观测完成清醒交班封存）'
      }
      if (callControl) {
        await recordPendingHandoff(callControl, {
          workspaceRoot: orchestrator.workspaceRoot,
          nodeId: node.node_id,
          mode: 'HANDOFF_SEAL',
          explorerSummaryMd: explorerSummaryText,
          reason: waveHibernateReason
            || (earlyHandoffAuthorized ? 'EARLY_HANDOFF_AUTHORIZED' : 'HANDOFF_SEAL'),
        })
      }
    } else if (callControl) {
      await recordPendingHandoff(callControl, {
        workspaceRoot: orchestrator.workspaceRoot,
        nodeId: node.node_id,
        mode: 'CRASH_RECOVERY',
        explorerSummaryMd: '',
        reason: interruptReason || 'abnormal_end',
      })
    }
  } finally {
    // 若已让权给人类对话（HUMAN_ACTIVE）或宿主暂停，保留磁盘会话不归档，也不触发崩溃交班
    const keepUnarchived = yieldedToHuman || pausedByHost
    const disposeStatus = yieldedToHuman
      ? 'yielded_to_human'
      : (pausedByHost ? 'paused_by_host' : (terminatedExternally ? 'terminated_external' : (interrupted ? 'interrupted_unclaimed' : 'completed')))
    try {
      if (finishCurrentTurn) await orchestrator.settleSessionJobs(expSessionId, { signal })
      if (!terminatedExternally && !yieldedToHuman && !pausedByHost && node.worktree_abs_path) {
        const traceOpts = { session: expRes.handle?.session || null, stage: interrupted ? 'CRASH_RECOVERY' : 'HANDOFF_SEAL' }
        const tracePromise = typeof orchestrator.exportExplorerTrace === 'function'
          ? orchestrator.exportExplorerTrace(expSessionId, node.worktree_abs_path, traceOpts)
          : exportExplorerTraceToWorktree(orchestrator?.ctx, expSessionId, node.worktree_abs_path, traceOpts)
        await Promise.resolve(tracePromise).catch(() => {})
      }
    } finally {
      await expRes.dispose(disposeStatus, lastTurnEndReason, { archive: keepUnarchived ? false : undefined })
    }
    if (terminatedExternally) {
      await disposeNodeCompanion(orchestrator, node.node_id, 'terminated_external')
    }
  }

  if (terminatedExternally || yieldedToHuman || pausedByHost) return

  await runHandoffWithCompanion(orchestrator, node, {
    mode: interrupted ? 'CRASH_RECOVERY' : 'HANDOFF_SEAL',
    latestBlackbox,
    explorerSummaryText,
    interruptReason: interrupted ? interruptReason : (waveHibernateReason || interruptReason),
    signal,
  })
}
