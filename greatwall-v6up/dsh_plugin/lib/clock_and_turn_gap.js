/**
 * DSH 原生 TokenMeter 360k 物理时钟与 `concludeTurn()` 回合间隙控制流（v3.0）。
 *
 * 核心升级（对齐 09 §5.2 & agent_kb/05）：
 * 1. 彻底废除 `evalCount >= 1` 反思锁：`pct >= 0.37 && !unlocked` 立即触发 `REFLECT_37`，
 *    保障纯数学推导与零仪器探索节点同样准时获得 37% 诊断反思与内藏解锁；
 * 2. `pct >= 0.85` 触发 `HANDOFF_SEAL`，进入探索者只读亲笔总结 + 伴随单写清醒交班封存两步闭环；
 *    水位全部由 core_python/config.json 的 `context_reflect_hint_pct / context_holiday_pct / context_handoff_pct`
 *    经 `configureClockThresholds()` 显式透传，严禁任何硬编码 0.70 覆盖配置；
 * 3. `submit_stage1_blind_ledger` 在 `REVISE` 或 `REFUTED` 时立刻 `exec.concludeTurn()`，
 *    `PASS` 或 `PARTIAL_PASS` 时保留回合继续解盲执行 Stage 2。
 * @module dsh-greatwall-v6up/clock_and_turn_gap
 */
import { TURN_CONCLUDING_TOOLS } from './prompts.js'
import { normalizeSchemaForDsh } from './bridge/dsh_schema_adapter.js'
import { watchHumanMandate } from './sessions/human_mandate.js'
import { readChiefTranscript } from './sessions/chief_transcript.js'

const DIRECT_CHIEF_TOOLS = new Set(['chief_operate', 'chief_send_branch_note', 'chief_seed_branch'])
const pendingPressureSyncs = new WeakMap()

/** 温和退场四前缀（缩编/圆桌休眠/剪枝/归档）：绝不当普通宿主暂停丢弃，必须推进 HANDOFF_SEAL 清醒交班封存。 */
export const GENTLE_EXIT_PREFIXES = Object.freeze([
  'HIBERNATED_BY_WAVE_CONFERENCE',
  'DRAINED_BY_SLOT_REDUCTION',
  'PRUNED_BY_WAVE_CONFERENCE',
  'ARCHIVED_BY_WAVE_CONFERENCE',
])

/** 判定 pending_handoff_reason 是否为温和退场（缩编木乃伊根治 B-07）。 */
export function isGentleExitReason(reason) {
  const text = String(reason || '').trim()
  return Boolean(text) && GENTLE_EXIT_PREFIXES.some((prefix) => text.startsWith(prefix))
}

/** 上下文时钟权威默认水位（与 core_python/config.json 同步，任何调用处都必须显式透传配置值）。 */
export const DEFAULT_CLOCK_THRESHOLDS = Object.freeze({
  reflectPct: 0.37,
  holidayPct: 0.62,
  handoffPct: 0.85,
})

let clockThresholds = { ...DEFAULT_CLOCK_THRESHOLDS }

function normalizePct(value, fallback) {
  const num = Number(value)
  return Number.isFinite(num) && num > 0 && num < 1 ? num : fallback
}

/** 由编排器在启动时注入 core_python/config.json 的真实水位，彻底消除硬编码覆盖配置。 */
export function configureClockThresholds(patch = {}) {
  clockThresholds = {
    reflectPct: normalizePct(patch.reflectPct, clockThresholds.reflectPct),
    holidayPct: normalizePct(patch.holidayPct, clockThresholds.holidayPct),
    handoffPct: normalizePct(patch.handoffPct, clockThresholds.handoffPct),
  }
  return { ...clockThresholds }
}

export function getClockThresholds() {
  return { ...clockThresholds }
}

/**
 * 采样指定 Agent Session 当前上下文 Token 压力水位。
 * @param {object} ctx DSH Cordis Context
 * @param {object} agent DSH Live Agent（含 `agent.session`）
 * @param {number} [defaultWindow=360000]
 * @returns {{ pressureTokens: number, contextWindow: number, source: string }}
 */
export function sampleAgentContextPressure(ctx, agent, defaultWindow = 360_000) {
  let pressureTokens = 0
  let contextWindow = defaultWindow
  let source = 'none'

  const session = agent?.session
  if (!session) {
    return { pressureTokens, contextWindow, source }
  }

  try {
    const snap = ctx?.sessionProjections?.snapshot?.(session, ['contextPressure'])
    const cp = snap?.values?.contextPressure
    if (cp && typeof cp === 'object') {
      const cand = cp.projectedTokens ?? cp.pressureTokens
      if (typeof cand === 'number' && Number.isFinite(cand) && cand >= 0) {
        pressureTokens = Math.round(cand)
        source = 'sessionProjections.contextPressure'
      }
      if (typeof cp.contextWindow === 'number' && Number.isFinite(cp.contextWindow) && cp.contextWindow > 0) {
        const measured = Math.round(cp.contextWindow)
        // 取真实模型窗口与显式安全上限的较小值，绝不用 360k 覆盖 272k 模型真实窗口
        contextWindow = defaultWindow > 0 ? Math.min(defaultWindow, measured) : measured
      }
    }
  } catch {}

  if (pressureTokens === 0 && typeof ctx?.tokenMeter?.measure === 'function') {
    try {
      const m = ctx.tokenMeter.measure(session)
      const total = Number(m?.totalTokens ?? m?.inputTokens ?? 0)
      if (Number.isFinite(total) && total > 0) {
        pressureTokens = Math.round(total)
        source = 'tokenMeter.measure'
      }
    } catch {}
  }

  return { pressureTokens, contextWindow, source }
}

/** 测量内存中或历史落盘会话的当前上下文占用比例（0..1），供研讨会 78% 伴随上下文保护阀使用。 */
export async function measureSessionContextPct(ctx, liveSessions, sessionId, defaultWindow = 360_000) {
  const sid = String(sessionId || '').trim()
  if (!sid) return 0
  const effDefault = Math.max(1, Number(defaultWindow || 360_000))
  const live = liveSessions?.get?.(sid)
  if (live?.handle?.agent) {
    const s = sampleAgentContextPressure(ctx, live.handle.agent, effDefault)
    if (s.pressureTokens > 0) return Math.min(1, s.pressureTokens / Math.max(1, s.contextWindow || effDefault))
  }
  try {
    const sess = (typeof ctx?.get === 'function' ? ctx.get('sessions') : ctx?.sessions)?.get?.(sid)
    let events = typeof sess?.snapshotEvents === 'function' ? sess.snapshotEvents() : null
    if (!Array.isArray(events) && typeof ctx?.sessionQuery?.listEvents === 'function') {
      events = await ctx.sessionQuery.listEvents(sid)
    }
    if (Array.isArray(events)) {
      for (let i = events.length - 1; i >= 0; i--) {
        const d = events[i]?.data || events[i]?.payload || {}
        const tok = Number(
          d?.projectedTokens ?? d?.pressureTokens ?? d?.usage?.inputTokens ?? d?.usage?.promptTokens ?? d?.inputTokens ?? 0,
        )
        if (Number.isFinite(tok) && tok > 0) {
          const win = Number(d?.contextWindow || 0)
          const effWin = win > 0 ? Math.min(effDefault, win) : effDefault
          return Math.min(1, tok / Math.max(1, effWin))
        }
      }
    }
  } catch {}
  return 0
}

/**
 * 纯函数计算当前上下文水位触发器（无 `evalCount >= 1` 限制）。
 * 默认水位来自模块级配置（`configureClockThresholds`），所有调用处显式透传 ref/handoff 配置。
 * @param {{ pressureTokens: number, contextWindow?: number, firstReflectionUnlocked?: boolean, reflectPct?: number, handoffPct?: number }} params
 * @returns {{ pressurePct: number, trigger: 'HANDOFF_SEAL' | 'REFLECT_37' | null }}
 */
export function evaluateContextClockTrigger({
  pressureTokens,
  contextWindow = 360_000,
  firstReflectionUnlocked = false,
  reflectPct = clockThresholds.reflectPct,
  handoffPct = clockThresholds.handoffPct,
}) {
  const denom = Math.max(1, Number(contextWindow) || 360_000)
  const pct = Math.max(0, Number(pressureTokens) || 0) / denom
  const effHandoff = normalizePct(handoffPct, clockThresholds.handoffPct)
  const effReflect = normalizePct(reflectPct, clockThresholds.reflectPct)
  if (pct >= effHandoff) {
    return { pressurePct: pct, trigger: 'HANDOFF_SEAL' }
  }
  if (pct >= effReflect && !firstReflectionUnlocked) {
    return { pressurePct: pct, trigger: 'REFLECT_37' }
  }
  return { pressurePct: pct, trigger: null }
}

/**
 * 将当前压力水位与真实有效上下文窗口同步到 Python SQLite 单一真相时钟字段，并带回实时 node_status。
 */
export async function syncLivePressureToDb(
  ctx,
  agent,
  bridge,
  workspaceRoot,
  nodeId,
  defaultWindow = 360_000,
  { signal = null } = {},
) {
  if (!nodeId || !bridge) return null
  if (signal?.aborted) return null
  const sample = sampleAgentContextPressure(ctx, agent, defaultWindow)
  const session = agent.session ?? agent
  // 工具回调和探针回合都能写水位，按采样顺序提交，避免旧水位覆盖已触发的门槛。
  const prior = pendingPressureSyncs.get(session)
  const pending = (prior ?? Promise.resolve()).catch(() => {}).then(() => {
    if (signal?.aborted) return null
    return bridge.control(
      'control_plane/sync_pressure',
      {
        workspace_root: workspaceRoot,
        node_id: nodeId,
        pressure_tokens: sample.pressureTokens,
        effective_context_window: sample.contextWindow,
      },
      { signal },
    )
  })
  pendingPressureSyncs.set(session, pending)
  try {
    return await pending
  } catch (err) {
    if (signal?.aborted || err?.name === 'AbortError' || err?.code === 'ABORT_ERR') {
      throw err
    }
    return null
  } finally {
    if (pendingPressureSyncs.get(session) === pending) pendingPressureSyncs.delete(session)
  }
}

/**
 * 实时追帧观测器：在探索者连续调用原生工具（`read`/`edit`/`pwsh`）期间同步动态真实上下文时钟，
 * 并在纯推导/零仪器场景下照常准时触发 37% 反思、70% 交接或外部终态中止收束。
 */
export function installLiveClockObservers({
  rootCtx,
  agentCtx,
  agent,
  bridge,
  workspaceRoot,
  nodeId = '',
  role,
  contextWindowTokens = 360_000,
  contextHolidayPct = clockThresholds.holidayPct,
  reflectPct = clockThresholds.reflectPct,
  handoffPct = clockThresholds.handoffPct,
  onNativeThresholdHit,
  isReadonlyPhase = null,
  getReadonlyPhase = null,
}) {
  if (role !== 'explorer' || !nodeId || !bridge) {
    return () => {}
  }
  const disposers = []
  let lastTriggerEmitted = ''
  let holidayTriggered = false
  let lastSyncAtMs = 0
  const THROTTLE_MS = 15_000
  // B-13：三档水位一律显式透传配置值（默认 0.37 / 0.52 / 0.85），绝不硬编码覆盖
  const effReflectPct = normalizePct(reflectPct, clockThresholds.reflectPct)
  const effHolidayPct = normalizePct(contextHolidayPct, clockThresholds.holidayPct)
  const effHandoffPct = normalizePct(handoffPct, clockThresholds.handoffPct)
  const emitOnce = (trigger, pressurePct, sourceHook) => {
    if (lastTriggerEmitted === trigger) return
    lastTriggerEmitted = trigger
    onNativeThresholdHit?.({ trigger, pressurePct, sourceHook })
  }

  const checkAndSync = async (sourceHook, { force = false } = {}) => {
    const nowMs = Date.now()
    const sample = sampleAgentContextPressure(rootCtx, agent, contextWindowTokens)
    const estPct = sample.pressureTokens / Math.max(1, sample.contextWindow || contextWindowTokens || 360_000)
    // 每步工具调用间隙按 >=15s 节流写库（跨 37% 反思阈值或 force 时立即写），避免争抢单写者锁同时消除长回合盲区
    if (!force && nowMs - lastSyncAtMs < THROTTLE_MS && estPct < effReflectPct) {
      return
    }
    lastSyncAtMs = nowMs
    const syncRes = await syncLivePressureToDb(rootCtx, agent, bridge, workspaceRoot, nodeId, contextWindowTokens)
    const rowData = syncRes?.data ?? syncRes ?? {}
    const nodeStatus = String(rowData.node_status || '')
    const gentleExit = isGentleExitReason(rowData.pending_handoff_reason)
    if (nodeStatus && nodeStatus !== 'EXPLORING' && nodeStatus !== 'ACTIVE_REVISING' && !gentleExit) {
      if (lastTriggerEmitted !== 'NODE_TERMINATED') {
        lastTriggerEmitted = 'NODE_TERMINATED'
        onNativeThresholdHit?.({ trigger: 'NODE_TERMINATED', nodeStatus, sourceHook })
      }
      return
    }
    // v0.4.3-alpha.4 蚁穴 #2 根治：只读回合（37% 问诊应答 / 62% 夜科学 / 85% 只读遗嘱 / 归档）属于宿主持有的受控子状态，
    // 仅允许同步最新压力水位与检测 NODE_TERMINATED，严禁再向当前只读回合发射时钟 cancel 中断！
    if (typeof isReadonlyPhase === 'function' && isReadonlyPhase()) {
      return rowData
    }
    const isReviseSlot = nodeStatus === 'ACTIVE_REVISING'
    const unlocked = isReviseSlot || Boolean(rowData.first_reflection_unlocked)
    const effWindow = Number(rowData.effective_context_window || rowData.context_window_tokens || sample.contextWindow || contextWindowTokens || 360_000)

    const { pressurePct, trigger } = evaluateContextClockTrigger({
      pressureTokens: rowData.pressure_tokens ?? sample.pressureTokens,
      contextWindow: effWindow,
      firstReflectionUnlocked: unlocked,
      reflectPct: effReflectPct,
      handoffPct: effHandoffPct,
    })

    // B-07：温和退场（缩编/圆桌休眠/剪枝/归档）必须推进 HANDOFF_SEAL 清醒交班封存，绝不当作普通暂停丢弃
    if (gentleExit) {
      emitOnce('HANDOFF_SEAL', pressurePct, `${sourceHook}:gentle_exit:${String(rowData.pending_handoff_reason).slice(0, 48)}`)
      return rowData
    }
    // 85% HANDOFF_SEAL 严格高于 62% 夜科学，避免单步跨越双线时误锁进 HOLIDAY_BUFFER
    if (trigger === 'HANDOFF_SEAL') {
      emitOnce('HANDOFF_SEAL', pressurePct, sourceHook)
      return rowData
    }
    if (!isReviseSlot && unlocked && rowData.holiday_completed === false && pressurePct >= effHolidayPct) {
      if (!holidayTriggered) {
        holidayTriggered = true
        emitOnce('HOLIDAY_52', pressurePct, sourceHook)
      }
      return rowData
    }
    if (trigger === 'REFLECT_37' && !isReviseSlot && !lastTriggerEmitted) {
      emitOnce('REFLECT_37', pressurePct, sourceHook)
    }
    return rowData
  }

  try {
    const dResult = agentCtx.on('tools/result', (exec) => {
      const tname = String(exec?.name || '')
      if (tname && tname !== 'run_isolated_eval') {
        void checkAndSync(`tools/result:${tname}`, { force: false })
      }
    })
    if (typeof dResult === 'function') disposers.push(dResult)
  } catch {}

  try {
    const dStep = agentCtx.on('agent/pre-step', async (_payload, next) => {
      const node = await checkAndSync('agent/pre-step', { force: true })
      const roPhase = typeof getReadonlyPhase === 'function' ? String(getReadonlyPhase() || '') : ''
      if (roPhase === 'HANDOFF_SEAL') {
        return next()
      }
      // B-07：温和退场四前缀一律放行，让探索者先完成只读亲笔总结再进入 HANDOFF_SEAL 封存；
      // 仅对真正的宿主暂停 / 缩编收尾态才拒绝新回合（DRAIN_AFTER_TURN 非温和退场）。
      if (node?.control_state === 'DRAIN_AFTER_TURN' && !isGentleExitReason(node.pending_handoff_reason)) {
        return { kind: 'reject' }
      }
      return next()
    })
    if (typeof dStep === 'function') disposers.push(dStep)
  } catch {}

  return () => {
    for (const d of disposers) {
      try {
        d()
      } catch {}
    }
  }
}

/**
 * 判断某个窄工具成功返回后是否应当在当前 Turn 边界优雅收尾 (`exec.concludeTurn()`)。
 * @param {string} toolName
 * @param {any} res
 */
export function shouldConcludeTurnAfterTool(toolName, res) {
  if (!res?.ok) return false
  if (toolName === 'run_isolated_eval') {
    const trigger = res?.data?.clock_signal?.trigger
    return trigger === 'REFLECT_37' || trigger === 'HANDOFF_SEAL'
  }
  if (!TURN_CONCLUDING_TOOLS.has(toolName)) return false
  return true
}

/**
 * 为指定角色的 DSH Agent 注册其专属 3–5 个 MCP 窄工具。
 */
export function registerScopedMcpTools({
  rootCtx,
  agentCtx,
  agent,
  bridge,
  toolSchemas,
  allowedToolNames,
  role,
  workspaceRoot,
  nodeId = '',
  reviewId = '',
  conferenceId = '',
  contextWindowTokens = 360_000,
  onTurnSignal,
  sessionEpochId = 1,
  onOperatorReceipt = null,
  onHolidayCompleted = null,
  onHumanMessage,
  skipPressureSync = false,
}) {
  const disposers = []
  const gate = ['explorer', 'gw_chief'].includes(role) ? watchHumanMandate(rootCtx, agent.session, onHumanMessage) : null
  if (gate) disposers.push(() => gate.dispose())
  if (role === 'gw_chief' && typeof agentCtx.tools?.guard === 'function') {
    disposers.push(agentCtx.tools.guard((call) => {
      if (!DIRECT_CHIEF_TOOLS.has(call?.name) || gate.current()) return undefined
      const handback = call.arguments?.handback_id
      if (call.name === 'chief_operate' && typeof handback === 'string' && handback.trim()) return undefined
      return 'ERR_AUTH: 请由人在科研总控会话直接下令，或提供待核销的分支转办单。'
    }))
  }
  const allowedSet = new Set(allowedToolNames || [])
  const schemaByName = new Map((toolSchemas || []).map((t) => [t.name, t]))

  for (const toolName of allowedSet) {
    const schemaDef = schemaByName.get(toolName)
    if (!schemaDef) continue

    const normalizedParams = normalizeSchemaForDsh(
      schemaDef.inputSchema || { type: 'object', properties: {} },
      { toolName },
    )
    // 宿主 execute() 对已绑定 nodeId / conferenceId 的工具自动补注参数，同步放宽 DSH Schema required 防止省略被前置拦截
    if (nodeId && Array.isArray(normalizedParams.required) && normalizedParams.required.includes('node_id')) {
      normalizedParams.required = normalizedParams.required.filter((k) => k !== 'node_id')
    }
    if (conferenceId && Array.isArray(normalizedParams.required) && normalizedParams.required.includes('conference_id')) {
      normalizedParams.required = normalizedParams.required.filter((k) => k !== 'conference_id')
    }
    // DSH 工具定义级协作超时 >= 内层 bridge 分级最大合法超时，避免外层误杀合法 official/heavy 计算
    const declaredTimeoutMs = typeof bridge?.resolveToolTimeoutMs === 'function'
      ? bridge.resolveToolTimeoutMs(toolName, { tier: 'heavy' })
      : 60_000

    const disposeTool = agentCtx.tools.register({
      name: toolName,
      description: String(schemaDef.description || `Greatwall MCP tool: ${toolName}`),
      parameters: normalizedParams,
      timeoutMs: declaredTimeoutMs,
      output: {
        schema: { type: 'object', additionalProperties: true },
        render(_args, value) {
          return [{ type: 'text', text: JSON.stringify(value) }]
        },
      },
      async execute(args, exec) {
        const execSignal = exec?.signal || null
        if (role === 'explorer' && nodeId && !skipPressureSync) {
          await syncLivePressureToDb(rootCtx, agent, bridge, workspaceRoot, nodeId, contextWindowTokens, {
            signal: execSignal,
          })
        }

        // 宿主自动补注：对 Schema 声明了 node_id / caller_node_id / conference_id 的工具缺省自动填入绑定值，消除高频 ACI 缺参摩擦；submit_holiday_bet 强制覆写 node_id 防伪造
        const schemaProps = schemaDef?.inputSchema?.properties || {}
        const schemaHasNodeId = Boolean(schemaProps.node_id)
        const schemaHasCallerNodeId = Boolean(schemaProps.caller_node_id)
        const schemaHasConferenceId = Boolean(schemaProps.conference_id)
        const needsForceNodeId = toolName === 'submit_holiday_bet'
        const hasExplicitNodeId = typeof args?.node_id === 'string' && args.node_id.trim().length > 0
        const hasExplicitCallerNodeId = typeof args?.caller_node_id === 'string' && args.caller_node_id.trim().length > 0
        const hasExplicitConfId = typeof args?.conference_id === 'string' && args.conference_id.trim().length > 0
        let toolArgs = args
        if (nodeId && (needsForceNodeId || (schemaHasNodeId && !hasExplicitNodeId))) {
          toolArgs = { ...(toolArgs || {}), node_id: nodeId }
        }
        if (nodeId && schemaHasCallerNodeId && !hasExplicitCallerNodeId) {
          toolArgs = { ...(toolArgs || {}), caller_node_id: nodeId }
        }
        if (conferenceId && schemaHasConferenceId && !hasExplicitConfId) {
          toolArgs = { ...(toolArgs || {}), conference_id: conferenceId }
        }
        let res = await bridge.callTool(toolName, toolArgs, {
          workspaceRoot,
          role,
          sessionId: agent.id,
          nodeId,
          reviewId,
          conferenceId,
          sessionEpochId,
          humanMandate: gate?.current(),
          signal: execSignal,
        })

        if (toolName === 'chief_read' && res?.data?.session_id) {
          res = await readChiefTranscript(rootCtx, res.data.session_id, args)
        }

        if (!res || typeof res !== 'object') {
          throw new Error(`MCP 工具 ${toolName} 返回非法非对象响应`)
        }

        if (res.ok && (DIRECT_CHIEF_TOOLS.has(toolName) || toolName === 'handback_to_chief')) {
          onOperatorReceipt?.(toolName)
        }
        if (toolName === 'submit_holiday_bet' && res.ok && res.data.holiday_completed) {
          onHolidayCompleted?.()
          exec.concludeTurn()
          onTurnSignal?.({ role, nodeId, sessionId: agent.id, toolName, trigger: 'HOLIDAY_COMPLETE', receipt: res })
        }

        if (role === 'explorer' && toolName === 'run_isolated_eval' && res?.ok) {
          if (nodeId) {
            await syncLivePressureToDb(rootCtx, agent, bridge, workspaceRoot, nodeId, contextWindowTokens, {
              signal: execSignal,
            })
          }
          const trigger = res?.data?.clock_signal?.trigger
          const isReviseStatus = String(res?.state_snapshot?.node_status || '') === 'ACTIVE_REVISING'
          if (trigger === 'HANDOFF_SEAL' || (trigger === 'REFLECT_37' && !isReviseStatus)) {
            exec.concludeTurn()
            if (typeof onTurnSignal === 'function') {
              onTurnSignal({ role, nodeId, sessionId: agent.id, toolName, trigger, receipt: res })
            }
          }
        } else if (shouldConcludeTurnAfterTool(toolName, res)) {
          exec.concludeTurn()
          if (typeof onTurnSignal === 'function') {
            onTurnSignal({ role, nodeId, sessionId: agent.id, toolName, trigger: 'ROLE_TASK_DONE', receipt: res })
          }
        }

        return res
      },
    })
    disposers.push(disposeTool)
  }

  return () => {
    for (const d of disposers) {
      try {
        d()
      } catch {}
    }
  }
}
