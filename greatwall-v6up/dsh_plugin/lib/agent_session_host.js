/**
 * GreatWall v0.3 独立会话托管宿主机（AgentSessionHost）。
 *
 * v0.3 升级：
 * 1. 支持 DSH 0.2.2-rc.5 原生 `ctx.agents.resume(options)` 按确定性 sessionId 从磁盘恢复历史会话
 *    （用于 `gw-comp-<node_id>`、`gw-chair-<conference_id>`、`gw-chief-<ws_hash>`），无历史时平滑回退 `create`；
 * 2. 严守 7 条工程红线：保留 `_inheritParentPermissionState`（防 Windows 0xC0000142）、先 `handle.dispose()` 再 `archiveSession()`、
 *    探索者禁开 pruner；只读态相位统一为 37% `REFLECT_37` / 52% `HOLIDAY_52` / 85% `HANDOFF_SEAL`；
 * 3. 集成 `runWithTransientRetry` 瞬态 429/5xx 原地退避与 `humanTakeover` 人类发言监测、温和 `injectPolicyChange`。
 * @module dsh-greatwall-v6up/agent_session_host
 */
import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { CANONICAL_ROLES, ROLE_EFFORT_MAP, formatNodeSessionTitle } from './prompts.js'
import { ROLE_TO_PRESET } from './presets.js'
import { measureSessionContextPct, sampleAgentContextPressure, syncLivePressureToDb } from './clock_and_turn_gap.js'
import { buildBlackboxTrajectorySummary } from './blackbox_projection.js'
import { mountCapabilitiesOnAgentSession } from './host/capability_mount.js'
import {
  archiveSessionOp,
  attachAndNameSessionOp,
  canonicalizeForWorkspaceMatch,
  inheritParentPermissionStateOp,
  isCrossWorkspaceCwd,
  unarchiveSessionOp,
} from './host/session_registry_ops.js'
import { isTransientProviderError, runWithTransientRetry, waitIdleWithStallWatchdog } from './runtime/transient_retry.js'
import {
  assertRequiredNativeTools,
  createAbortGraceRace,
  createUserTextMessage,
  extractDeltaTurnMetrics,
  extractLastAssistantText,
  extractModelBindingFromEvents,
  resolveAuthoritativeModelBinding,
  resolveEffectiveContextWindow,
} from './host/model_binding.js'
import { resolveHostSessionModelAndWindow } from './host/model_routing.js'

export {
  assertRequiredNativeTools,
  createAbortGraceRace,
  createUserTextMessage,
  extractLastAssistantText,
  extractModelBindingFromEvents,
  resolveAuthoritativeModelBinding,
  resolveEffectiveContextWindow,
}

export class AgentSessionHost {
  constructor({
    ctx,
    bridge,
    workspaceRoot,
    rolePrompts,
    parentAgent = null,
    protectedDirs = [],
    sharedInputPaths = [],
    defaultAgentOptions = {},
    effectiveContextWindow = 360_000,
    contextHolidayPct = 0.62,
    autoArchiveShortTx = true,
    humanTakeover = null,
    telemetry,
  }) {
    this.ctx = ctx
    this.bridge = bridge
    this.workspaceRoot = path.resolve(workspaceRoot)
    this.rolePrompts = rolePrompts
    this.parentAgent = parentAgent
    this.protectedDirs = protectedDirs
    this.sharedInputPaths = Array.isArray(sharedInputPaths) ? sharedInputPaths : []
    this.defaultAgentOptions = defaultAgentOptions
    this.effectiveContextWindow = Math.max(1, Number(effectiveContextWindow || 360_000))
    this.contextHolidayPct = contextHolidayPct
    this.autoArchiveShortTx = Boolean(autoArchiveShortTx)
    this.humanTakeover = humanTakeover
    this.telemetry = telemetry

    this.liveSessions = new Map()
    this._sessionReadonlyFlags = new Map()
    this._sessionHolidayControllers = new Map()
    this._setupHandledAgentIds = new Set()
    this._latestGovernanceSessions = new Map()
    this._resumeListenerDisposer = this._installResumeAutoRemountListener()
  }

  registerHolidayToolController(sessionId, controller) {
    if (!sessionId || !controller) return
    this._sessionHolidayControllers.set(sessionId, controller)
  }

  unregisterHolidayToolController(sessionId) {
    if (!sessionId) return
    this._sessionHolidayControllers.delete(sessionId)
  }

  setSessionReadonly(sessionId, isReadonly, phase = 'HANDOFF_SEAL') {
    if (!sessionId) return
    if (isReadonly) this._sessionReadonlyFlags.set(sessionId, phase)
    else this._sessionReadonlyFlags.delete(sessionId)
    const holidayCtrl = this._sessionHolidayControllers.get(sessionId)
    if (holidayCtrl) {
      try {
        if (isReadonly && phase === 'HOLIDAY_52') holidayCtrl.mount?.()
        else holidayCtrl.unmount?.()
      } catch {}
    }
  }

  isSessionReadonly(sessionId) {
    return Boolean(this._sessionReadonlyFlags.get(sessionId))
  }

  getSessionReadonlyPhase(sessionId) { return this._sessionReadonlyFlags.get(sessionId) }

  /** 向在线探索会话温和热注入新口径裁决通知（绝不强杀在途旧口径分支）。 */
  injectPolicyChange(sessionId, noticeText) {
    const entry = this.liveSessions.get(sessionId)
    if (!entry?.handle?.agent) return { injected: false, reason: 'session_not_live' }
    const msg = createUserTextMessage(noticeText, 'user')
    if (typeof entry.handle.agent.inject === 'function') {
      entry.handle.agent.inject(msg)
      return { injected: true, method: 'inject' }
    }
    return { injected: false, reason: 'agent_inject_unavailable' }
  }

  _installResumeAutoRemountListener() {
    if (!this.ctx?.on) return () => {}
    return this.ctx.on('agent/created', async ({ agent }) => {
      const ident = this._readGreatwallIdentityFromSession(agent.session)
      if (!ident || ident.role === 'gw_chief' || this.hasSessionSetup(agent)) return
      if (ident.workspaceRoot && this._isCrossCwd(ident.workspaceRoot)) return
      const sessionEpochId = Number(ident.sessionEpochId ?? 1)
      const epoch = await this.readSessionEpoch()
      if (this.hasSessionSetup(agent)) return
      const readonly = this._isSessionSettled(agent.session) || sessionEpochId !== epoch
      const toolSchemas = readonly ? [] : await this.bridge.listTools()
      if (this.hasSessionSetup(agent)) return
      this._setupHandledAgentIds.add(agent.id)
      if (agent.session?.id) this._setupHandledAgentIds.add(agent.session.id)
      this.mountCapabilitiesOnAgent(agent.ctx, agent, {
        role: ident.role,
        promptKey: ident.promptKey || '',
        nodeId: ident.nodeId,
        cwd: ident.worktreeAbsPath || this.workspaceRoot,
        sandboxAbsPath: ident.sandboxAbsPath,
        toolSchemas,
        readonly,
        sessionEpochId,
        taskContextText: readonly ? '该会话为只读档案。' : '',
      })
    })
  }

  hasSessionSetup(agent) {
    if (!agent) return false
    return this._setupHandledAgentIds.has(agent.id)
      || Boolean(agent.session?.id && this._setupHandledAgentIds.has(agent.session.id))
  }

  async readSessionEpoch() {
    const result = await this.bridge.control('control_plane/session_epoch', { workspace_root: this.workspaceRoot })
    if (result?.ok === false) throw new Error(result.error)
    return Number(result?.data?.epoch_id ?? 1)
  }

  async adoptChief(agent, { epochId, readonly, extraContextProvider, onBeforeStep, onDispose }) {
    const sid = agent.session.id
    if (this.hasSessionSetup(agent)) return false
    this._setupHandledAgentIds.add(agent.id)
    const cleanupFns = []
    try {
      this.mountCapabilitiesOnAgent(agent.ctx, agent, {
        role: 'gw_chief', toolSchemas: readonly ? [] : await this.bridge.listTools(), sessionEpochId: epochId,
        readonly, extraContextProvider, onBeforeStep, cleanupFns,
        taskContextText: readonly ? '此科研总控属于已归档的纪元。' : '',
      })
      const entry = {
        handle: { agent }, role: 'gw_chief', adopted: true, sessionEpochId: epochId,
        handleDispose: () => {
          if (this.liveSessions.get(sid) !== entry) return
          this.liveSessions.delete(sid)
          this._setupHandledAgentIds.delete(agent.id)
          this._sessionReadonlyFlags.delete(sid)
          for (const clean of cleanupFns.splice(0)) { try { clean() } catch {} }
          onDispose?.()
        },
      }
      this.liveSessions.set(sid, entry)
      agent.ctx.effect?.(() => entry.handleDispose, 'greatwall:adopted-chief-cleanup')
      if (!readonly) {
        this.telemetry.recordSessionStart({
          sessionId: sid, role: 'gw_chief', workspaceRoot: this.workspaceRoot,
          sessionEpochId: epochId, shortTransaction: false, title: '[科研总控] gw-chief',
        })
      }
      return true
    } catch (error) {
      this._setupHandledAgentIds.delete(agent.id)
      for (const clean of cleanupFns.splice(0)) { try { clean() } catch {} }
      throw error
    }
  }

  async archiveAdoptedChiefs(currentEpoch) {
    for (const entry of [...this.liveSessions.values()]) {
      if (!entry.adopted || entry.sessionEpochId === currentEpoch || this.isSessionReadonly(entry.handle.agent.id)) continue
      entry.handleDispose()
      await this.adoptChief(entry.handle.agent, { epochId: entry.sessionEpochId, readonly: true })
    }
  }

  _readGreatwallIdentityFromSession(session) {
    return this.telemetry?.getSessionIdentity?.(session?.id) || null
  }

  _isSessionSettled(session) {
    const ident = this.telemetry?.getSessionIdentity?.(session?.id)
    return Boolean(ident && (ident.readonly === true || (ident.shortTransaction === true && ident.archived === true)))
  }

  _canonicalizeForWorkspaceMatch(targetPath) { return canonicalizeForWorkspaceMatch(targetPath) }

  _isCrossCwd(sessionCwd) { return isCrossWorkspaceCwd(this.workspaceRoot, sessionCwd) }

  async attachAndNameSession(session, title, { crossCwd = null } = {}) {
    return attachAndNameSessionOp({ ctx: this.ctx, telemetry: this.telemetry, workspaceRoot: this.workspaceRoot, session, title, crossCwd })
  }

  async unarchiveSession(sessionId) {
    return unarchiveSessionOp({ ctx: this.ctx, telemetry: this.telemetry, sessionId })
  }

  async archiveSession(sessionId) {
    return archiveSessionOp({ ctx: this.ctx, telemetry: this.telemetry, autoArchiveShortTx: this.autoArchiveShortTx, sessionId })
  }

  mountCapabilitiesOnAgent(agentCtx, agent, mountOpts) {
    const cleanupFns = mountOpts.cleanupFns ?? []
    agentCtx.effect?.(() => async () => {
      await Promise.allSettled(cleanupFns.splice(0).map(async (dispose) => dispose?.()))
      this._setupHandledAgentIds.delete(agent.id)
      if (agent.session?.id) this._setupHandledAgentIds.delete(agent.session.id)
      this._sessionReadonlyFlags.delete(agent.id)
    }, 'greatwall:session-capabilities')
    return mountCapabilitiesOnAgentSession(
      {
        rootCtx: this.ctx,
        bridge: this.bridge,
        workspaceRoot: this.workspaceRoot,
        rolePrompts: this.rolePrompts,
        protectedDirs: this.protectedDirs,
        sharedInputPaths: this.sharedInputPaths,
        effectiveContextWindow: this.effectiveContextWindow,
        contextHolidayPct: this.contextHolidayPct,
        liveSessions: this.liveSessions,
        onOperatorReceipt: this.onOperatorReceipt,
        humanTakeover: this.humanTakeover,
        setSessionReadonly: (sid, flag, phase) => this.setSessionReadonly(sid, flag, phase),
        isSessionReadonly: (sid) => this.isSessionReadonly(sid),
        getSessionReadonlyPhase: (sid) => this.getSessionReadonlyPhase(sid),
        registerHolidayToolController: (sid, ctrl) => this.registerHolidayToolController(sid, ctrl),
        unregisterHolidayToolController: (sid) => this.unregisterHolidayToolController(sid),
      },
      agentCtx,
      agent,
      { ...mountOpts, cleanupFns },
    )
  }

  async _resolveSafeReasoningEffort(targetEffort, provider, model) {
    if (!targetEffort) return undefined
    const llmSvc = this.ctx?.get?.('llm')
    if (!llmSvc || typeof llmSvc.resolveModelInfo !== 'function' || !provider || !model) return targetEffort
    try {
      const info = await llmSvc.resolveModelInfo(provider, model)
      const efforts = info?.reasoning?.efforts
      if (!Array.isArray(efforts) || efforts.length === 0) return undefined
      const ids = efforts.map((e) => String(e?.id || '')).filter(Boolean)
      if (ids.includes(targetEffort)) return targetEffort
      if (targetEffort === 'medium') return ids.includes('high') ? 'high' : (ids.includes('low') ? 'low' : ids[0])
      if (targetEffort === 'high') return ids[ids.length - 1]
      return ids[0]
    } catch {
      return targetEffort
    }
  }

  async inspectLastTurnEndReason(sessionId, session = null) {
    try {
      const liveSess = session || (typeof this.ctx?.get === 'function' ? this.ctx.get('sessions') : this.ctx?.sessions)?.get?.(sessionId)
      let events = typeof liveSess?.snapshotEvents === 'function' ? liveSess.snapshotEvents() : null
      if (!Array.isArray(events) && typeof this.ctx?.sessionQuery?.listEvents === 'function') {
        events = await this.ctx.sessionQuery.listEvents(sessionId)
      }
      if (!Array.isArray(events)) return null
      for (let i = events.length - 1; i >= 0; i--) {
        if (events[i]?.type === 'turn/end') return events[i]?.data?.reason || events[i]?.payload?.reason || { kind: 'stop' }
      }
    } catch {}
    return null
  }

  async _readSessionMessages(sessionId, session = null) {
    try {
      const liveSess = session || (typeof this.ctx?.get === 'function' ? this.ctx.get('sessions') : this.ctx?.sessions)?.get?.(sessionId)
      if (typeof liveSess?.deriveMessages === 'function') {
        const msgs = liveSess.deriveMessages()
        if (Array.isArray(msgs)) return msgs
      }
      const surf = await this.ctx?.sessionQuery?.readSurface?.(sessionId)
      const msgs = surf?.surface?.messages || surf?.messages
      if (Array.isArray(msgs)) return msgs
    } catch {}
    return null
  }

  async _readLastAssistantText(sessionId, session = null) {
    try {
      const liveSess = session || (typeof this.ctx?.get === 'function' ? this.ctx.get('sessions') : this.ctx?.sessions)?.get?.(sessionId)
      if (typeof liveSess?.deriveMessages === 'function') {
        const txt = extractLastAssistantText({ messages: liveSess.deriveMessages() })
        if (txt) return txt
      }
      const surf = await this.ctx?.sessionQuery?.readSurface?.(sessionId)
      return extractLastAssistantText(surf)
    } catch {}
    return ''
  }

  _recordContentRefusal(sessionId, role, turnEndReason) {
    if (turnEndReason?.kind !== 'error' || turnEndReason.error?.code !== 'CONTENT_REFUSED') return
    this.telemetry.recordEvent('model_content_refused', { sessionId, role, code: turnEndReason.error.code })
  }

  _inheritParentPermissionState(childSession) {
    inheritParentPermissionStateOp(this.ctx, this.parentAgent, childSession)
  }

  async _resolveRoleModelOverride(role) {
    try {
      const cfgPath = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'core_python', 'config.json')
      if (!fs.existsSync(cfgPath)) return null
      const parsed = JSON.parse(fs.readFileSync(cfgPath, 'utf8'))
      const map = parsed?.orchestration_and_eval?.role_model_overrides
      const ov = map && typeof map === 'object' ? map[role] : null
      if (!ov || typeof ov !== 'object') return null
      const prov = String(ov.provider || '').trim()
      const mod = String(ov.model || '').trim()
      if (!prov || !mod) return null
      const llmSvc = typeof this.ctx?.get === 'function' ? this.ctx.get('llm') : this.ctx?.llm
      const catalog = typeof llmSvc?.listModels === 'function'
        ? await llmSvc.listModels(prov).catch(() => llmSvc.listModels().catch(() => null))
        : null
      if (Array.isArray(catalog) && catalog.length > 0) {
        const exists = catalog.some((m) => String(m?.provider || prov) === prov && String(m?.id || m?.model || '') === mod)
        if (!exists) {
          this.telemetry?.recordEvent?.('role_model_override_skipped', { role, provider: prov, model: mod, reason: 'model_not_registered_in_profile' })
          return null
        }
      }
      return { provider: prov, model: mod, ...(ov.reasoningEffort ? { reasoningEffort: String(ov.reasoningEffort) } : {}) }
    } catch {
      return null
    }
  }

  /**
   * 优先通过 DSH RC5 原生 `ctx.agents.resume(sessionId)` 从磁盘恢复确定性会话；
   * 若会话尚未落盘或宿主无 `resume`，自动透明回退到 `spawnAndRunAgent`。
   */
  async resumeOrSpawnAgent(opts) {
    const sid = String(opts?.sessionId || '').trim()
    if (sid && this.liveSessions.has(sid) && !opts.allowedMcpOverride) {
      const live = this.liveSessions.get(sid)
      if (!opts.prompt) return { sessionId: sid, role: live.role, nodeId: live.nodeId, handle: live.handle }
      return this.continueAliveAgent(sid, opts.prompt, { signal: opts.signal })
    }
    return this.spawnAndRunAgent({ ...opts, preferResume: Boolean(sid) })
  }

  async spawnAndRunAgent({
    role,
    promptKey = '',
    prompt,
    sessionId = '',
    nodeId = '',
    branchId = '',
    questionId = '',
    reviewId = '',
    conferenceId = '',
    deliveryId = '',
    cwd = '',
    sandboxAbsPath = '',
    taskContextText = '',
    extraContextProvider = null,
    onBeforeStep = null,
    allowedMcpOverride = null,
    allowedNativeOverride = null,
    agentOptions = {},
    keepAliveAfterIdle = false,
    uiLabel = '',
    shortTransaction = true,
    archiveOnComplete = null,
    preferResume = false,
    signal = null,
  }) {
    if (!CANONICAL_ROLES.includes(role)) throw new Error(`非法角色名: ${role}`)
    if (!this.ctx?.agents || typeof this.ctx.agents.create !== 'function') throw new Error('DSH ctx.agents.create 不可用')
    if (signal?.aborted) {
      const err = new Error('GREATWALL_RUN_ABORTED')
      err.code = 'GREATWALL_RUN_ABORTED'
      throw err
    }

    const effSid = sessionId || `gw_${role}_${crypto.randomUUID().slice(0, 8)}`
    const effWorktree = (role === 'explorer' || role === 'lineage_companion') && cwd ? path.resolve(cwd) : this.workspaceRoot
    const effSandbox = (role === 'library_verifier' || role === 'conference_chair') && sandboxAbsPath ? path.resolve(sandboxAbsPath) : ''
    const isZeroNativeTriage = role === 'library_verifier' && Array.isArray(allowedNativeOverride) && allowedNativeOverride.length === 0
    if (role === 'library_verifier' && !effSandbox && !isZeroNativeTriage) {
      throw new Error('BLIND_SANDBOX_REQUIRED: library_verifier 必须挂载独立空白盲审沙箱 sandboxAbsPath！')
    }
    const epochId = await this.readSessionEpoch()
    const knownSession = this.telemetry.getSessionIdentity?.(effSid)
    const sessionEpochId = knownSession ? Number(knownSession.sessionEpochId ?? 1) : epochId
    const readonly = sessionEpochId !== epochId
    const toolSchemas = readonly ? [] : await this.bridge.listTools()
    // 裁决二 & 三：探索者与伴随的 header.cwd 归入主工作区根目录（确保显示在主工作区左侧栏且可直接点开历史伴随对话），
    // 创建后立刻通过 DSH 原生 workingDirectory.set(agent, effWorktree) 切入隔离 Worktree，并继续叠加沙箱 Guard 物理锁死！
    const metaCwd = (role === 'library_verifier' && effSandbox) ? effSandbox : this.workspaceRoot

    const sessionTitle = uiLabel || formatNodeSessionTitle(role, { questionId, branchId, nodeId })
    const turnSignals = []
    const nativeThresholds = []
    const cleanupFns = []
    let liveHandleRef = null
    let thresholdCancelled = false

    const routedModel = await resolveHostSessionModelAndWindow(this, {
      role,
      sessionId: effSid,
      nodeId,
      reviewId,
      questionId,
      preferResume,
    })
    const roleOverride = routedModel
      ? {
          provider: routedModel.provider,
          model: routedModel.model,
          ...(routedModel.reasoningEffort ? { reasoningEffort: routedModel.reasoningEffort } : {}),
        }
      : null
    const sessionEffectiveWindow = Number(routedModel?.effectiveContextWindow || 0) > 0
      ? Number(routedModel.effectiveContextWindow)
      : this.effectiveContextWindow
    const mergedAgentOptions = { ...this.defaultAgentOptions, ...(roleOverride || {}), ...agentOptions }
    delete mergedAgentOptions.contextWindowTokens
    delete mergedAgentOptions.effectiveContextWindow
    const effEffort = await this._resolveSafeReasoningEffort(
      agentOptions?.reasoningEffort || routedModel?.reasoningEffort || ROLE_EFFORT_MAP[role],
      mergedAgentOptions.provider,
      mergedAgentOptions.model,
    )
    if (effEffort) mergedAgentOptions.reasoningEffort = effEffort
    else delete mergedAgentOptions.reasoningEffort

    const agentPresetsSvc = (typeof this.ctx?.get === 'function' ? this.ctx.get('agentPresets') : null)
      || (typeof this.ctx?.root?.get === 'function' ? this.ctx.root.get('agentPresets') : null)
    const targetPreset = ROLE_TO_PRESET[role]
    let resolvedPresetId = null
    if (agentPresetsSvc && targetPreset) {
      let resolved = null
      try { resolved = await agentPresetsSvc.resolve(targetPreset) } catch {}
      if (!resolved) throw new Error(`角色 ${role} 所需的 Agent Preset "${targetPreset}" 无法在 agentPresets 中解析。`)
      if (resolved.broken) throw new Error(`角色 ${role} 所需的 Agent Preset "${targetPreset}" 损坏 (${resolved.broken})。`)
      resolvedPresetId = targetPreset
    }

    const setupFn = async (agentCtx, agent) => {
      this._setupHandledAgentIds.add(effSid)
      this._setupHandledAgentIds.add(agent.id)
      if (agent.session?.id) this._setupHandledAgentIds.add(agent.session.id)
      const scopedPresets = (typeof agentCtx?.get === 'function' ? agentCtx.get('agentPresets') : null) || agentPresetsSvc
      if (resolvedPresetId && scopedPresets && typeof scopedPresets.mount === 'function') {
        await scopedPresets.mount(agentCtx, resolvedPresetId)
      }
      this.mountCapabilitiesOnAgent(agentCtx, agent, {
        role,
        promptKey,
        nodeId,
        reviewId,
        conferenceId,
        cwd: effWorktree,
        sandboxAbsPath: effSandbox,
        sessionEpochId,
        readonly,
        toolSchemas,
        taskContextText,
        extraContextProvider,
        onBeforeStep,
        allowedMcpOverride,
        allowedNativeOverride,
        cleanupFns,
        turnSignals,
        sessionEffectiveContextWindow: sessionEffectiveWindow,
        onNativeThresholdHit: (ev) => {
          // v0.4.3-alpha.4 蚁穴 #2 双保险：只读相位（37% 问诊 / 62% 夜科学 / 85% 只读遗嘱）绝不被时钟钩子误杀
          if (ev.trigger !== 'NODE_TERMINATED' && this.isSessionReadonly(effSid)) return
          nativeThresholds.push(ev)
          if (ev.trigger === 'HOLIDAY_52') this.setSessionReadonly(effSid, true, 'HOLIDAY_BUFFER')
          if (['REFLECT_37', 'HOLIDAY_52', 'HANDOFF_SEAL', 'NODE_TERMINATED'].includes(ev.trigger)) {
            thresholdCancelled = true
            try { liveHandleRef?.agent?.cancel?.({ kind: 'hook', reason: ev.trigger }) } catch {}
          }
        },
      })
      if (resolvedPresetId && !readonly && !Array.isArray(allowedNativeOverride)) {
        const mountedNames = (agentCtx.tools?.schemas?.(agent) || []).map((s) => s.name)
        assertRequiredNativeTools(role, mountedNames, process.platform)
      }
    }

    const commonOpts = {
      sessionId: effSid,
      meta: { cwd: metaCwd, ...(resolvedPresetId ? { agentPreset: resolvedPresetId } : {}) },
      agentOptions: mergedAgentOptions,
      setup: setupFn,
    }

    let handle = null
    let resumedFromDisk = false
    // 若自家进程内仍残留同 effSid 的旧写句柄，先强制 dispose 防止撞 DSH active write handle 锁
    const staleEntry = this.liveSessions.get(effSid)
    if (staleEntry?.handleDispose) {
      await staleEntry.handleDispose('superseded_before_resume').catch(() => {})
    }
    // 无论走 resume 还是 create，提前登记 effSid 阻止全局 agent/created 自动重挂监听器抢跑导致 prompt section 重复注册
    this._setupHandledAgentIds.add(effSid)
    try {
      const diskCwd = (typeof this.ctx?.get === 'function' ? this.ctx.get('sessions') : this.ctx?.sessions)?.get?.(effSid)?.header?.cwd
      const crossWsResume = Boolean(diskCwd && !knownSession && path.resolve(String(diskCwd)).toLowerCase() !== path.resolve(metaCwd).toLowerCase() && path.resolve(String(diskCwd)).toLowerCase() !== path.resolve(this.workspaceRoot).toLowerCase())
      if (preferResume && !crossWsResume && typeof this.ctx.agents.resume === 'function') {
        if (!readonly) await this.unarchiveSession(effSid)
        try {
          // DSH RC5 `ctx.agents.resume` 权威字段名为 `resumeSessionId`（同时保留 sessionId 兼容测试 mock）
          const resumeOpts = {
            resumeSessionId: effSid,
            sessionId: effSid,
            agentOptions: mergedAgentOptions,
            signal: signal || undefined,
            setup: setupFn,
          }
          handle = await this.ctx.agents.resume(resumeOpts)
          resumedFromDisk = true
        } catch (resumeErr) {
          const msg = String(resumeErr?.message || resumeErr)
          // 首次建会时磁盘尚无会话属预期常态（not found / enoent），静默回退 create（保留 effSid 占坑，防 create 时竞态重挂）
          if (!/(?:not\s*found|enoent|does\s*not\s*exist|no\s*such|unknown session)/i.test(msg)) throw resumeErr
        }
      }
      if (!handle) {
        handle = await this.ctx.agents.create(commonOpts)
      }
    } catch (spawnErr) {
      this._setupHandledAgentIds.delete(effSid)
      throw spawnErr
    }

    liveHandleRef = handle
    this._inheritParentPermissionState(handle?.agent?.session)
    // 裁决二：explorer / lineage_companion 切入隔离 Worktree；conference_chair 切入专属只读研讨会沙箱
    const targetWorkingDir = role === 'conference_chair'
      ? effSandbox
      : ((role === 'explorer' || role === 'lineage_companion') && effWorktree && effWorktree !== this.workspaceRoot ? effWorktree : '')
    if (targetWorkingDir) {
      try {
        const wdSvc = typeof this.ctx?.get === 'function' ? this.ctx.get('workingDirectory') : this.ctx?.workingDirectory
        if (wdSvc && typeof wdSvc.set === 'function' && handle?.agent) {
          await wdSvc.set(handle.agent, targetWorkingDir, signal || undefined)
        }
      } catch (err) {
        this.telemetry?.recordEvent?.('working_directory_switch_warn', { sessionId: effSid, worktree: targetWorkingDir, error: String(err?.message || err) })
      }
    }
    const crossCwd = this._isCrossCwd(metaCwd)
    const assignedModelSnapshot = mergedAgentOptions.provider && mergedAgentOptions.model
      ? {
          modelId: routedModel?.modelId || `${mergedAgentOptions.provider}/${mergedAgentOptions.model}`,
          provider: String(mergedAgentOptions.provider),
          model: String(mergedAgentOptions.model),
          effectiveContextWindow: sessionEffectiveWindow,
          routingReason: routedModel?.routingReason || 'default_binding',
          strategy: routedModel?.strategy || 'DEFAULT',
        }
      : null
    this.telemetry.recordSessionStart({
      sessionId: effSid,
      role,
      promptKey: promptKey || '',
      questionId,
      nodeId,
      branchId,
      reviewId,
      deliveryId,
      worktreeAbsPath: effWorktree,
      sandboxAbsPath: effSandbox,
      workspaceRoot: this.workspaceRoot,
      crossCwd,
      sessionEpochId,
      shortTransaction,
      resumedFromDisk,
      title: sessionTitle,
    })
    if (assignedModelSnapshot && this.telemetry?.state?.sessions?.[effSid]) {
      Object.assign(this.telemetry.state.sessions[effSid], { assignedModel: assignedModelSnapshot, provider: assignedModelSnapshot.provider, model: assignedModelSnapshot.model, effectiveContextWindow: assignedModelSnapshot.effectiveContextWindow || null })
      this.telemetry.flush?.()
    }
    const isConfFork = role === 'explorer' && promptKey === 'conference_participant'
    if (assignedModelSnapshot && nodeId && !isConfFork && (role === 'explorer' || role === 'lineage_companion') && typeof this.bridge?.control === 'function') {
      await this.bridge.control('control_plane/record_node_model_binding', {
        workspace_root: this.workspaceRoot, node_id: nodeId, role, binding: assignedModelSnapshot,
      }).catch(() => {})
    }

    await this.attachAndNameSession(handle.agent.session, sessionTitle, { crossCwd })

    if (!shortTransaction && ['logistics_coordinator', 'works_engineer', 'external_surveyor', 'library_chronicler', 'supervisory_committee'].includes(role)) {
      const prevSid = this._latestGovernanceSessions.get(role)
      if (prevSid && prevSid !== effSid && !this.liveSessions.has(prevSid)) {
        await this.archiveSession(prevSid)
      }
      this._latestGovernanceSessions.set(role, effSid)
    }

    let disposed = false
    const defaultShouldArchive = archiveOnComplete ?? shortTransaction
    const disposeAll = async (statusLabel = 'completed', reasonObj = null, { archive = null } = {}) => {
      if (disposed) return
      disposed = true
      this.liveSessions.delete(effSid)
      this._sessionReadonlyFlags.delete(effSid)
      this._setupHandledAgentIds.delete(effSid)
      // 严格先 dispose() 再 archiveSession()
      try { await handle.dispose() } catch {}
      for (const fn of cleanupFns.splice(0)) {
        try { await fn() } catch {}
      }
      const wantArchive = archive !== null ? Boolean(archive) : Boolean(defaultShouldArchive)
      let archRes = { archived: false, error: null }
      if (wantArchive) archRes = await this.archiveSession(effSid)
      this.telemetry.recordSessionEnd({
        sessionId: effSid,
        status: statusLabel,
        turnEndReason: reasonObj,
        archived: Boolean(archRes?.archived),
        archiveError: archRes?.error || null,
      })
    }

    this.liveSessions.set(effSid, {
      handle,
      role,
      nodeId,
      questionId,
      uiLabel: sessionTitle,
      effectiveContextWindow: sessionEffectiveWindow,
      startedAt: Date.now(),
      turnSignals,
      nativeThresholds,
      consumeThresholdCancel: () => {
        const hit = thresholdCancelled
        thresholdCancelled = false
        return hit
      },
      handleDispose: disposeAll,
    })

    try {
      let beforeCount = null
      if (resumedFromDisk && prompt && !readonly) {
        const beforeMsgs = await this._readSessionMessages(effSid, handle?.agent?.session)
        if (Array.isArray(beforeMsgs)) beforeCount = beforeMsgs.length
      }
      let followupMeta = { transientNetworkFailure: false }
      if (prompt && !readonly) {
        followupMeta = await this._runFollowupTurn(effSid, handle, prompt, signal, isConfFork ? 'conference_chair' : role)
      }

      if (signal?.aborted) {
        await disposeAll('aborted', { kind: 'aborted' })
        const err = new Error('GREATWALL_RUN_ABORTED')
        err.code = 'GREATWALL_RUN_ABORTED'
        throw err
      }

      const turnEndReason = await this.inspectLastTurnEndReason(effSid, handle?.agent?.session)
      this._recordContentRefusal(effSid, role, turnEndReason)
      const isAbnormalEnd = Boolean(!thresholdCancelled && turnEndReason && (turnEndReason.kind === 'error' || turnEndReason.kind === 'aborted'))
      thresholdCancelled = false

      if (role === 'explorer' && nodeId && !isConfFork) {
        await syncLivePressureToDb(this.ctx, handle.agent, this.bridge, this.workspaceRoot, nodeId, sessionEffectiveWindow)
      }

      const blackboxSummary = role === 'explorer' && !isConfFork ? await buildBlackboxTrajectorySummary(this.ctx, effSid, 12000, handle?.agent?.session) : ''
      let lastAssistantText = ''
      if (beforeCount !== null) {
        const afterMsgs = await this._readSessionMessages(effSid, handle?.agent?.session)
        lastAssistantText = extractDeltaTurnMetrics(afterMsgs, beforeCount).lastAssistantText
      } else {
        lastAssistantText = await this._readLastAssistantText(effSid, handle?.agent?.session)
      }

      if (!keepAliveAfterIdle) {
        await disposeAll(isAbnormalEnd ? 'interrupted_unclaimed' : 'completed', turnEndReason)
      }

      const transientNetFail = Boolean(followupMeta?.transientNetworkFailure || (isAbnormalEnd && isTransientProviderError(turnEndReason)))
      return {
        sessionId: effSid,
        role,
        nodeId,
        resumedFromDisk,
        turnSignals,
        nativeThresholds,
        turnEndReason,
        isAbnormalEnd: Boolean(isAbnormalEnd),
        transientNetworkFailure: transientNetFail,
        blackboxSummary,
        lastAssistantText,
        handle: keepAliveAfterIdle ? handle : null,
        dispose: (st, rs, opts) => disposeAll(st, rs, opts),
      }
    } catch (runErr) {
      // 任何异常路径都必须释放 DSH active write handle，杜绝跨回合永久死锁
      await disposeAll(
        runErr?.code === 'GREATWALL_RUN_ABORTED' ? 'aborted' : 'error',
        { kind: runErr?.code === 'GREATWALL_RUN_ABORTED' ? 'aborted' : 'error', error: { message: String(runErr?.message || runErr) } },
      ).catch(() => {})
      throw runErr
    }
  }

  async _runFollowupTurn(sessionId, handle, promptText, signal, role) {
    const live = this.liveSessions.get(sessionId)
    let notes = []
    if (role === 'explorer' && live?.nodeId && typeof this.bridge.control === 'function') {
      const queued = await this.bridge.control('control_plane/operator_notes', { workspace_root: this.workspaceRoot, node_id: live.nodeId }).catch(() => null)
      notes = (queued?.data?.notes || []).filter((n) => n && typeof n === 'object')
      promptText += notes.map((n) => { const b = String(n.note_md || n.message || n.text || '').trim(); return b ? `\n\n[分支通知 ${n.id || n.note_id || ''}]\n${b}` : '' }).join('')
    }
    const onAbortSignal = () => {
      try { handle.agent.cancel?.({ kind: 'parent' }) } catch {}
    }
    if (signal) {
      if (signal.aborted) onAbortSignal()
      else signal.addEventListener('abort', onAbortSignal, { once: true })
    }
    let transientNetworkFailure = false
    try {
      let sentPromptOnce = false
      let lastRetryMalformed = false
      await runWithTransientRetry(
        async () => {
          if (signal?.aborted) return
          const retryHint = lastRetryMalformed
            ? '上一回合工具参数 JSON 出现截断或转义错误（MALFORMED_RESPONSE），请确保引号与反斜杠正确转义后重试该工具调用。'
            : '上一回合因瞬时网络/限流抖动中断，请继续完成上一条指令。'
          const msgToSend = sentPromptOnce ? retryHint : promptText
          sentPromptOnce = true
          lastRetryMalformed = false
          handle.agent.followup(createUserTextMessage(msgToSend, 'user'))
          await createAbortGraceRace(signal, waitIdleWithStallWatchdog(handle, {
            signal,
            onStall: ({ idleMs, eventCount }) => {
              this.telemetry?.recordEvent?.('llm_stream_stall_timeout', { sessionId, role, idleMs, eventCount })
            },
          }))
          const reason = await this.inspectLastTurnEndReason(sessionId, handle?.agent?.session)
          if (!signal?.aborted && reason?.kind !== 'aborted' && reason?.kind !== 'error' && notes.length) {
            await Promise.allSettled(notes.map((note) => this.bridge.control('control_plane/operator_ack_note', {
              workspace_root: this.workspaceRoot, node_id: live.nodeId, note: { id: note.id },
            })))
          }
          if (reason?.kind === 'blocked') {
            this.telemetry?.recordEvent?.('followup_turn_blocked', { sessionId, role })
          }
          if (reason?.kind === 'error' && reason?.error) {
            const err = new Error(String(reason.error.message || reason.error.code || 'turn_error'))
            err.code = reason.error.code
            err.status = reason.error.status
            throw err
          }
        },
        {
          signal,
          onRetry: ({ attempt, delayMs, error, malformedToolCall }) => {
            lastRetryMalformed = Boolean(malformedToolCall)
            this.telemetry?.recordEvent?.('transient_provider_retry', { sessionId, role, attempt, delayMs, malformedToolCall: Boolean(malformedToolCall), error })
          },
        },
      ).catch((err) => {
        if (isTransientProviderError(err)) transientNetworkFailure = true
        if (err?.code !== 'CONTENT_REFUSED') {
          this.telemetry?.recordEvent?.('followup_turn_error', {
            sessionId,
            role,
            transientNetworkFailure,
            error: String(err?.message || err),
          })
        }
      })
    } finally {
      if (signal) signal.removeEventListener('abort', onAbortSignal)
    }
    return { transientNetworkFailure }
  }

  /** 查询指定会话的当前上下文占用比例（0..1），供研讨会 78% 伴随保护阀使用。 */
  async getSessionContextPct(sessionId) {
    return measureSessionContextPct(this.ctx, this.liveSessions, sessionId, this.effectiveContextWindow)
  }

  async continueAliveAgent(sessionId, promptText, { signal = null } = {}) {
    const entry = this.liveSessions.get(sessionId)
    if (!entry) throw new Error(`会话 ${sessionId} 未处于保活状态`)
    if (signal?.aborted) {
      const err = new Error('GREATWALL_RUN_ABORTED')
      err.code = 'GREATWALL_RUN_ABORTED'
      throw err
    }
    const beforeMsgs = await this._readSessionMessages(sessionId, entry.handle?.agent?.session)
    const beforeCount = Array.isArray(beforeMsgs) ? beforeMsgs.length : null
    const followupMeta = await this._runFollowupTurn(sessionId, entry.handle, promptText, signal, entry.role)
    if (signal?.aborted) {
      const err = new Error('GREATWALL_RUN_ABORTED')
      err.code = 'GREATWALL_RUN_ABORTED'
      throw err
    }
    let pressurePct = null
    const entryWindow = Number(entry.effectiveContextWindow || 0) || this.effectiveContextWindow
    if (entry.role === 'explorer' && entry.nodeId) {
      const syncRes = await syncLivePressureToDb(this.ctx, entry.handle.agent, this.bridge, this.workspaceRoot, entry.nodeId, entryWindow)
      const rowData = syncRes?.data ?? syncRes ?? {}
      if (typeof rowData.pressure_pct === 'number' && Number.isFinite(rowData.pressure_pct)) {
        pressurePct = rowData.pressure_pct
      } else {
        const s = sampleAgentContextPressure(this.ctx, entry.handle.agent, entryWindow)
        if (s.pressureTokens > 0) pressurePct = s.pressureTokens / Math.max(1, s.contextWindow || entryWindow)
      }
    }
    const turnEndReason = await this.inspectLastTurnEndReason(sessionId, entry.handle?.agent?.session)
    this._recordContentRefusal(sessionId, entry.role, turnEndReason)
    const wasThresholdCancel = Boolean(entry.consumeThresholdCancel?.())
    const blackbox = entry.role === 'explorer' ? await buildBlackboxTrajectorySummary(this.ctx, sessionId, 12000, entry.handle?.agent?.session) : ''
    let lastAssistantText = ''
    let hasNewAssistantReply = false
    let turnToolCallCount = null
    if (beforeCount !== null) {
      const afterMsgs = await this._readSessionMessages(sessionId, entry.handle?.agent?.session)
      const delta = extractDeltaTurnMetrics(afterMsgs, beforeCount)
      lastAssistantText = delta.lastAssistantText
      hasNewAssistantReply = delta.hasNewAssistantReply
      turnToolCallCount = delta.turnToolCallCount
    } else {
      lastAssistantText = await this._readLastAssistantText(sessionId, entry.handle?.agent?.session)
      hasNewAssistantReply = Boolean(lastAssistantText)
    }
    return {
      blackboxSummary: blackbox,
      lastAssistantText,
      hasNewAssistantReply,
      turnToolCallCount,
      pressurePct,
      turnSignals: entry.turnSignals || [],
      nativeThresholds: entry.nativeThresholds || [],
      turnEndReason,
      isAbnormalEnd: Boolean(!wasThresholdCancel && turnEndReason && (turnEndReason.kind === 'error' || turnEndReason.kind === 'aborted')),
      transientNetworkFailure: Boolean(followupMeta?.transientNetworkFailure || isTransientProviderError(turnEndReason)),
    }
  }

  async disposeAllSessions() {
    try { this._resumeListenerDisposer?.() } catch {}
    const entries = [...this.liveSessions.values()]
    if (entries.length > 0) {
      await Promise.allSettled(entries.map((entry) => entry.handleDispose('disposed')))
    }
    this._sessionReadonlyFlags.clear()
  }
}
