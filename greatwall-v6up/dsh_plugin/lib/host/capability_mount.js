/**
 * GreatWall v0.3 子会话能力挂载单元（工具裁剪、沙箱 Guard、FactLog、物理时钟、动态锚点与窄 MCP 工具）。
 * @module dsh-greatwall-v6up/host/capability_mount
 */
import path from 'node:path'
import { ROLE_MCP_TOOLS, resolvePlatformAllowedTools } from '../prompts.js'
import { installRoleSandboxGuard } from '../read_isolated_sandbox.js'
import { installFactLogMiddleware } from '../fact_log_middleware.js'
import { installLiveClockObservers, registerScopedMcpTools } from '../clock_and_turn_gap.js'
import { buildBlackboxTrajectorySummary } from '../blackbox_projection.js'

const READONLY_NATIVE_TOOLS = new Set(['read', 'glob', 'grep'])
const FORBIDDEN_ECOSYSTEM_ROLES = new Set(['external_surveyor', 'library_verifier', 'library_chronicler'])
const MOUNTED_AGENT_CTXS = new WeakSet()

export function mountCapabilitiesOnAgentSession(
  hostDeps,
  agentCtx,
  agent,
  {
    role,
    promptKey = '',
    nodeId = '',
    reviewId = '',
    conferenceId = '',
    cwd = '',
    sandboxAbsPath = '',
    toolSchemas = [],
    taskContextText = '',
    extraContextProvider = null,
    onBeforeStep = null,
    allowedMcpOverride = null,
    allowedNativeOverride = null,
    readonly = false,
    cleanupFns = [],
    turnSignals = [],
    onNativeThresholdHit = null,
    sessionEpochId = 1,
    sessionEffectiveContextWindow = 0,
  },
) {
  if (agentCtx && typeof agentCtx === 'object') {
    if (MOUNTED_AGENT_CTXS.has(agentCtx)) return
    MOUNTED_AGENT_CTXS.add(agentCtx)
    cleanupFns.push(() => { MOUNTED_AGENT_CTXS.delete(agentCtx) })
  }
  const nativeTools = resolvePlatformAllowedTools(role, process.platform)
  const allowNative = readonly
    ? nativeTools.filter((name) => READONLY_NATIVE_TOOLS.has(name))
    : (Array.isArray(allowedNativeOverride) ? allowedNativeOverride : nativeTools)

  const mcpToolNames = readonly
    ? []
    : (Array.isArray(allowedMcpOverride) ? allowedMcpOverride : (ROLE_MCP_TOOLS[role] || []))

  const ecosystemGrant = (!readonly && !FORBIDDEN_ECOSYSTEM_ROLES.has(role) && typeof hostDeps.getRoleEcosystemGrants === 'function')
    ? (hostDeps.getRoleEcosystemGrants(role) || {})
    : {}
  const extAllowedTools = Array.isArray(ecosystemGrant.allowed_mcp_tools) ? ecosystemGrant.allowed_mcp_tools : []
  const extWriteTools = Array.isArray(ecosystemGrant.write_mcp_tools) ? ecosystemGrant.write_mcp_tools : []
  const extAllowedSkills = new Set(Array.isArray(ecosystemGrant.allowed_skill_names) ? ecosystemGrant.allowed_skill_names : [])

  const inherited = agentCtx.tools?.schemas?.(agent)?.map((s) => s.name) || []
  if (inherited.length > 0 && typeof agentCtx.tools?.restrict === 'function') {
    let restrictDispose = null
    const combinedAllow = [...allowNative, ...extAllowedTools]
    if (combinedAllow.length === 0) {
      restrictDispose = agentCtx.tools.restrict({ deny: inherited })
    } else {
      const allowSet = new Set(combinedAllow)
      const matchedAllow = inherited.filter((n) => allowSet.has(n))
      restrictDispose = matchedAllow.length > 0
        ? agentCtx.tools.restrict({ allow: matchedAllow })
        : agentCtx.tools.restrict({ deny: inherited })
    }
    if (typeof restrictDispose === 'function') cleanupFns.push(restrictDispose)
  }

  const effWorktree = (role === 'explorer' || role === 'lineage_companion') && cwd
    ? path.resolve(cwd)
    : hostDeps.workspaceRoot
  const effSandbox = (role === 'library_verifier' || role === 'conference_chair') && sandboxAbsPath
    ? path.resolve(sandboxAbsPath)
    : ''
  const sessionKey = agent.session?.id || agent.id
  hostDeps.setSessionReadonly(sessionKey, Boolean(readonly), 'ARCHIVED')

  cleanupFns.push(
    installRoleSandboxGuard(agentCtx, {
      role,
      sessionId: agent.id,
      nodeId,
      workspaceRoot: hostDeps.workspaceRoot,
      worktreeAbsPath: effWorktree,
      sandboxAbsPath: effSandbox,
      protectedDirs: hostDeps.protectedDirs,
      sharedInputPaths: hostDeps.sharedInputPaths,
      readonly: () => Boolean(readonly) || hostDeps.isSessionReadonly(sessionKey),
      readonlyPhase: () => hostDeps.getSessionReadonlyPhase?.(sessionKey),
      externalAllowedTools: extAllowedTools,
      externalWriteTools: extWriteTools,
      bridge: hostDeps.bridge,
    }),
  )

  const isConferenceFork = role === 'explorer' && promptKey === 'conference_participant'
  const effContextWindow = Number(sessionEffectiveContextWindow || 0) > 0
    ? Number(sessionEffectiveContextWindow)
    : hostDeps.effectiveContextWindow
  if (!readonly) {
    cleanupFns.push(
      installFactLogMiddleware(agentCtx, {
        workspaceRoot: hostDeps.workspaceRoot, role, sessionId: agent.id, nodeId, bridge: hostDeps.bridge,
      }),
    )
    // v0.4.4-alpha.1：封存探索者只读 Fork 参会态绝不挂 37%/62%/85% 时钟取消钩子，防止 85% 封存上下文触发误杀
    if (!isConferenceFork) {
      cleanupFns.push(
        installLiveClockObservers({
          rootCtx: hostDeps.rootCtx, agentCtx, agent, bridge: hostDeps.bridge, workspaceRoot: hostDeps.workspaceRoot,
          nodeId, role, contextWindowTokens: effContextWindow, onNativeThresholdHit,
          contextHolidayPct: hostDeps.contextHolidayPct,
          isReadonlyPhase: () => hostDeps.isSessionReadonly(sessionKey),
          getReadonlyPhase: () => hostDeps.getSessionReadonlyPhase?.(sessionKey),
        }),
      )
    }
  }

  const rolePromptText = (promptKey && hostDeps.rolePrompts?.[promptKey]) || hostDeps.rolePrompts?.[role] || `# Role: ${role}`
  cleanupFns.push(
    agentCtx.systemPrompt.section({
      name: `greatwall:contract:${promptKey || role}`,
      order: 10,
      text: rolePromptText,
      interpolate: false,
    }),
  )

  if (taskContextText) {
    cleanupFns.push(
      agentCtx.systemPrompt.context({
        name: `greatwall:task:${agent.id}`,
        order: 20,
        text: taskContextText,
        required: true,
        interpolate: false,
      }),
    )
  }

  // 支持 gw_chief 每次对话动态注入弹性字数「全院现况锚点卡」（防压缩断链）与每步前实时刷新
  if (typeof onBeforeStep === 'function' && typeof agentCtx.on === 'function') {
    try {
      const disposePreStep = agentCtx.on('agent/pre-step', async (payload, next) => {
        try {
          await onBeforeStep(agent, payload)
        } catch {}
        return typeof next === 'function' ? next() : undefined
      })
      if (typeof disposePreStep === 'function') cleanupFns.push(disposePreStep)
    } catch {}
  }

  if (typeof extraContextProvider === 'function' && typeof agentCtx.systemPrompt?.context === 'function') {
    cleanupFns.push(
      agentCtx.systemPrompt.context({
        name: `greatwall:anchor:${role}`,
        order: 15,
        text: () => extraContextProvider(agent),
        required: true,
        interpolate: false,
      }),
    )
  }

  cleanupFns.push(
    agentCtx.on('system-prompt/assemble', async (assembly, _assembleCtx, next) => {
      const out = await next()
      if (Array.isArray(out?.sections)) {
        out.sections = out.sections.filter((sec) => {
          const nm = String(sec?.name || '')
          if (nm === 'tool-fs:guidance') return false
          if (nm.startsWith('skills:')) {
            if (FORBIDDEN_ECOSYSTEM_ROLES.has(role) || extAllowedSkills.size === 0) return false
            const skName = nm.slice('skills:'.length)
            return extAllowedSkills.has(skName) || extAllowedSkills.has('*')
          }
          return nm === 'harness:identity' || nm.startsWith('greatwall:') || nm.startsWith('tool-')
        })
      }
      return out
    }),
  )

  if (mcpToolNames.length > 0 && toolSchemas.length > 0) {
    // v0.4.3-alpha.2：explorer 的 submit_holiday_bet 在 0%–62% 物理隐藏，仅进入 HOLIDAY_52 夜科学回合时动态挂载
    const deferHolidayBet = role === 'explorer' && !readonly && !isConferenceFork && mcpToolNames.includes('submit_holiday_bet')
    const baseMcpTools = deferHolidayBet
      ? mcpToolNames.filter((n) => n !== 'submit_holiday_bet')
      : mcpToolNames
    const commonMcpOpts = {
      rootCtx: hostDeps.rootCtx,
      agentCtx,
      agent,
      bridge: hostDeps.bridge,
      toolSchemas,
      role,
      workspaceRoot: hostDeps.workspaceRoot,
      nodeId,
      reviewId,
      conferenceId,
      contextWindowTokens: effContextWindow,
      onHolidayCompleted: () => {
        if (hostDeps.getSessionReadonlyPhase?.(sessionKey) === 'HOLIDAY_52') hostDeps.setSessionReadonly(sessionKey, false)
      },
      onTurnSignal: (sig) => turnSignals.push(sig),
      sessionEpochId,
      onOperatorReceipt: hostDeps.onOperatorReceipt,
      skipPressureSync: isConferenceFork,
      onHumanMessage: role === 'explorer' && !isConferenceFork && nodeId && hostDeps.humanTakeover
        ? ({ text }) => {
            void hostDeps.humanTakeover.recordHumanChat(nodeId, agent.id, text).catch((error) =>
              hostDeps.humanTakeover.telemetry?.recordEvent('human_chat_error', { nodeId, error: String(error) }))
          }
        : undefined,
    }
    if (baseMcpTools.length > 0) {
      cleanupFns.push(registerScopedMcpTools({ ...commonMcpOpts, allowedToolNames: baseMcpTools }))
    }
    if (deferHolidayBet) {
      let disposeHolidayTool = null
      const holidayCtrl = {
        mount() {
          if (disposeHolidayTool) return
          disposeHolidayTool = registerScopedMcpTools({
            ...commonMcpOpts,
            allowedToolNames: ['submit_holiday_bet'],
          })
        },
        unmount() {
          if (!disposeHolidayTool) return
          const d = disposeHolidayTool
          disposeHolidayTool = null
          try { d() } catch {}
        },
      }
      hostDeps.registerHolidayToolController?.(sessionKey, holidayCtrl)
      if (hostDeps.getSessionReadonlyPhase?.(sessionKey) === 'HOLIDAY_52') {
        holidayCtrl.mount()
      }
      cleanupFns.push(() => {
        holidayCtrl.unmount()
        hostDeps.unregisterHolidayToolController?.(sessionKey)
      })
    }
  }

  // 裁决一：为 gw_chief 挂载只读 Watchdog 实时轨迹工具（Inline & Spill，默认 <=3200 字，杜绝盲判在跑探索者为卡死）
  if (role === 'gw_chief' && !readonly && typeof agentCtx.tools?.register === 'function') {
    const disposeActivityTool = agentCtx.tools.register({
      name: 'chief_get_node_recent_activity',
      description: '只读 Watchdog 工具：查看某个在跑或历史探索者/伴随会话最近 5-8 步黑盒行动摘要（最近调用的工具、耗时与实时活跃状态），遵循 Inline & Spill 绝不灌爆主窗。',
      parameters: {
        type: 'object',
        properties: {
          session_id: { type: 'string', description: '目标会话 ID（如 gw-exp-node_q1_xxx），可从锚点卡或 chief_trace_entity 获取' },
          node_id: { type: 'string', description: '可选：目标节点 ID（若未填 session_id，自动拼接 gw-exp-<node_id>）' },
          max_chars: { type: 'integer', description: '可选：摘要最大字符数（默认 3200，上限 6000）' },
        },
        additionalProperties: false,
      },
      output: {
        schema: { type: 'object', additionalProperties: true },
        render(_a, val) {
          return [{ type: 'text', text: JSON.stringify(val) }]
        },
      },
      async execute(args) {
        const sid = String(args?.session_id || (args?.node_id ? `gw-exp-${String(args.node_id).trim()}` : '')).trim()
        if (!sid) return { ok: false, error: '必须提供 session_id 或 node_id' }
        const maxChars = Math.min(6000, Math.max(800, Number(args?.max_chars || 3200)))
        const liveEntry = hostDeps.liveSessions?.get?.(sid) || null
        let summary = ''
        try {
          summary = await buildBlackboxTrajectorySummary(hostDeps.rootCtx, sid, maxChars)
        } catch (err) {
          summary = `(提取轨迹异常: ${String(err?.message || err)})`
        }
        return {
          ok: true,
          session_id: sid,
          is_live_running: Boolean(liveEntry),
          elapsed_sec: liveEntry ? Math.max(0, Math.round((Date.now() - Number(liveEntry.startedAt || Date.now())) / 1000)) : null,
          role: liveEntry?.role || null,
          recent_activity_summary: summary || '(该会话暂无已落盘轨迹事件)',
        }
      },
    })
    if (typeof disposeActivityTool === 'function') cleanupFns.push(disposeActivityTool)
  }
}
