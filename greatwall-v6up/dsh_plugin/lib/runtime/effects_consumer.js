/**
 * GreatWall v0.4 Outbox (`runtime_effects`) 租约消费者。
 *
 * 核心不变量：
 * 1. 按 `ownerInstanceId` 批量领取 PENDING 或租约已过期的崩溃残留 RUNNING 副作用；
 * 2. 消费期间维持租约续租（默认每 20s 续 60s），严禁并发双执行；
 * 3. `NOTIFY_POLICY_CHANGED` 通过 `agent.inject()` 温和热注入在途探索者，绝不强杀旧口径在途分支；
 * 4. `DRAIN_AND_STOP_NODE` / `CANCEL_NODE_SESSION` 与 `humanTakeover` 联动安全让权；
 * 5. `NOTIFY_CHIEF` 路由至 `ChiefRuntime` 高信噪比事件收件箱；
 * 6. `REFRESH_ARCHIVE_MAP` 不再空转，真实拉起一次无状态 `library_chronicler` 会话重算并发布客观《馆藏生态地图》。
 * @module dsh-greatwall-v6up/runtime/effects_consumer
 */

const CONTROL_SLOW_KINDS = ['DRAIN_AND_STOP_NODE']
const WORK_SLOW_KINDS = ['REFRESH_ARCHIVE_MAP', 'RUN_TOPIC_SURVEY', 'RUN_WAVE_CONFERENCE']
const SLOW_KINDS = [...CONTROL_SLOW_KINDS, ...WORK_SLOW_KINDS]
const FAST_KINDS = [
  'NOTIFY_CHIEF', 'CANCEL_NODE_SESSION', 'NOTIFY_POLICY_CHANGED',
  'WAKE_BLOCKED_BRANCH', 'SPAWN_PAIR', 'DELIVER_BRANCH_NOTE', 'DELIVER_HANDBACK_RECEIPT',
]

export class RuntimeEffectsConsumer {
  constructor({
    bridge,
    workspaceRoot,
    ownerInstanceId,
    handlers = {},
    leaseSec = 60,
    renewIntervalMs = 20_000,
    telemetry = null,
  }) {
    this.bridge = bridge
    this.workspaceRoot = workspaceRoot
    this.ownerInstanceId = ownerInstanceId
    this.handlers = handlers
    this.leaseSec = Math.max(15, Number(leaseSec) || 60)
    this.renewIntervalMs = Math.max(5_000, Number(renewIntervalMs) || 20_000)
    this.telemetry = telemetry
    this._draining = false
    this._inflight = new Map()
  }

  /** 拉取并处理一批到期或崩溃过期的 Outbox 副作用。暂停态下仅消费快控制与撤回类副作用，不新拉重型 LLM 任务。 */
  async drainOnce({ limit = 12, signal = null, paused = false } = {}) {
    if (this._draining || signal?.aborted) return { claimedCount: 0 }
    this._draining = true
    try {
      const slowKinds = paused ? CONTROL_SLOW_KINDS : SLOW_KINDS
      const [fast, slow] = await Promise.all([
        this._claimLane(FAST_KINDS, limit, signal),
        this._claimLane(slowKinds, 6, signal),
      ])
      return { claimedCount: fast + slow }
    } finally {
      this._draining = false
    }
  }

  async _claimLane(kinds, limit, signal) {
    const running = [...this._inflight.values()].filter((e) => kinds.includes(e.kind)).length
    if (running >= limit) return 0
    const response = await this.bridge.control('control_plane/claim_runtime_effects', {
      workspace_root: this.workspaceRoot, owner_instance_id: this.ownerInstanceId,
      lease_sec: this.leaseSec, limit: limit - running, kinds,
    })
    const items = response?.data?.claimed || []
    for (const effect of items) {
      if (this._inflight.has(effect.seq)) continue
      const prior = [...this._inflight.values()].filter((e) => e.target === effect.target_id && e.type === effect.target_type && [
        'DRAIN_AND_STOP_NODE', 'CANCEL_NODE_SESSION',
      ].includes(e.kind) && ['DRAIN_AND_STOP_NODE', 'CANCEL_NODE_SESSION'].includes(effect.kind))
      const task = Promise.allSettled(prior.map((e) => e.task))
        .then(() => this._executeSingleEffect(effect, signal))
        .finally(() => this._inflight.delete(effect.seq))
      this._inflight.set(effect.seq, { kind: effect.kind, type: effect.target_type, target: effect.target_id, task })
    }
    return items.length
  }

  async whenIdle() {
    await Promise.allSettled([...this._inflight.values()].map((e) => e.task))
  }

  async _executeSingleEffect(eff, signal) {
    const seq = Number(eff.seq)
    const kind = String(eff.kind || '').toUpperCase()
    const fence = eff.effect_key ? {
      effect_key: eff.effect_key, target_generation: eff.target_generation, claim_attempt: eff.attempts,
    } : {}
    const payload = eff.payload && typeof eff.payload === 'object' ? eff.payload : {}
    let renewTimer = setInterval(() => {
      void this.bridge
        .control('control_plane/renew_runtime_effect_lease', {
          workspace_root: this.workspaceRoot,
          seq,
          owner_instance_id: this.ownerInstanceId,
          lease_sec: this.leaseSec,
        })
        .catch(() => {})
    }, this.renewIntervalMs)
    if (typeof renewTimer?.unref === 'function') renewTimer.unref()

    try {
      const handler = this.handlers[kind]
      let externalHandleId = eff.external_handle_id || ''
      if (typeof handler === 'function') {
        const res = await handler(eff, payload, { signal })
        if (res?.externalHandleId) externalHandleId = String(res.externalHandleId)
        if (res?.retryDelaySec > 0) {
          await this.bridge.control('control_plane/complete_runtime_effect', {
            workspace_root: this.workspaceRoot,
            seq,
            owner_instance_id: this.ownerInstanceId,
            ...fence,
            status: 'PENDING',
            retry_delay_sec: Number(res.retryDelaySec),
            last_error: String(res.reason || 'deferred_retry'),
            external_handle_id: externalHandleId,
          })
          return
        }
      }
      await this.bridge.control('control_plane/complete_runtime_effect', {
        workspace_root: this.workspaceRoot,
        seq,
        owner_instance_id: this.ownerInstanceId,
        ...fence,
        status: 'DONE',
        external_handle_id: externalHandleId,
      })
      this.telemetry?.recordEvent?.('runtime_effect_done', { seq, kind, targetId: eff.target_id })
    } catch (err) {
      const msg = String(err?.message || err)
      const attempts = Number(eff.attempts || 1)
      const shouldRetry = !signal?.aborted && attempts < 3
      await this.bridge
        .control('control_plane/complete_runtime_effect', {
          workspace_root: this.workspaceRoot,
          seq,
          owner_instance_id: this.ownerInstanceId,
          ...fence,
          status: shouldRetry ? 'PENDING' : 'FAILED',
          retry_delay_sec: shouldRetry ? 15 * attempts : 0,
          last_error: msg.slice(0, 600),
        })
        .catch(() => {})
      this.telemetry?.recordEvent?.('runtime_effect_error', { seq, kind, targetId: eff.target_id, error: msg })
    } finally {
      clearInterval(renewTimer)
      renewTimer = null
    }
  }
}

/** `DELIVER_BRANCH_NOTE` / `DELIVER_HANDBACK_RECEIPT`：在线即温和热注入，离线则落库排队等下次唤醒。 */
export async function deliverBranchNote({ host, bridge, workspaceRoot, runningSessionId, effect, payload = {} }) {
  const nodeId = String(effect?.target_id || '')
  const noteId = String(payload.note_id || effect?.effect_key || '')
  // B-09：跨层字段错位根治，统一走 note_md → message 兼容链
  const text = String(payload.note_md || payload.message || '')
  const sessionId = runningSessionId || `gw-exp-${nodeId}`
  if (host?.injectPolicyChange?.(sessionId, `[${noteId}] ${text}`)?.injected) return
  const queued = await bridge.control('control_plane/operator_queue_note', {
    workspace_root: workspaceRoot, node_id: nodeId, note: { id: noteId, text },
  })
  if (!queued?.ok) throw new Error(queued?.error || '便签入队失败')
}

/** `RUN_TOPIC_SURVEY` / `REFRESH_ARCHIVE_MAP`：双路径（按需专题 / 研讨会后汇流）拉起无状态 `library_chronicler` 发布独立专题综述 `SURVEY-###`。 */
export async function runArchiveMapRefresh(spawnAndRunAgent, effect, payload = {}, { signal } = {}) {
  const targetId = String(payload.question_id || effect?.target_id || '').trim()
  if (!targetId) throw new Error('RUN_TOPIC_SURVEY 缺少目标子题 target_id')
  const surveyKind = String(payload.survey_kind || (payload.request_id ? 'ON_DEMAND_TOPIC' : 'POST_CONFERENCE_SYNTHESIS')).toUpperCase()
  const topicSlug = String(payload.topic_slug || 'wave_overview').trim() || 'wave_overview'
  const trigger = String(payload.trigger_reason || payload.reason || 'WAVE_ADJUDICATED')
  const confId = String(payload.conference_id || '').trim()
  const reqId = String(payload.request_id || '').trim()
  const focusMd = String(payload.focus_md || '').trim()
  const confArg = confId ? `, conference_id="${confId}"` : ''
  const reqArg = reqId ? `, request_id="${reqId}"` : ''
  const labelPrefix = surveyKind === 'ON_DEMAND_TOPIC' ? `[按需专题综述:${topicSlug}]` : `[会后汇流综述:${topicSlug}]`
  const focusHint = focusMd ? `本次按需专题焦点：${focusMd}。` : ''
  const result = await spawnAndRunAgent({
    role: 'library_chronicler',
    questionId: targetId,
    uiLabel: `${labelPrefix} ${targetId}`,
    shortTransaction: true, archiveOnComplete: true, signal,
    prompt: `请先调用 get_chronicler_snapshot(question_id="${targetId}"${confArg}) 获取已发布专题综述目录、待办按需请求、本波 Delta、全量无截断紧凑索引与外藏 [R###] 覆盖度矩阵；${focusHint}` +
      `随后按需调用 read_chronicler_items(question_id="${targetId}", kind="L3"|"L2"|"R"|"SURVEY"|"POSTS", ids=[...]) 分批精读关键条目全文。` +
      `最后调用 publish_topic_survey(question_id="${targetId}", topic_slug="${topicSlug}", survey_kind="${surveyKind}", title="...", one_line_summary="...", body_md="...", cited_entry_ids=[...]${confArg}${reqArg}, trigger_reason="${trigger}") 发布本篇独立专题综述（倡导 1500–8000 字，宽松熔断 24000 字；同子题允许并存多篇不同专题，互不覆盖；标题与一句话摘要将自动进入图书馆轻索引）：` +
      '清晰呈现已确立定理/构造底座、跨学派机理对比与 L2 证伪禁区、外藏 [R###] 覆盖度与未探空白矿脉；逐条标注真实条目编号，严守纯客观测绘、零路线指令。',
  })
  const published = (result?.turnSignals || []).some(
    ({ toolName, receipt }) => (toolName === 'publish_topic_survey' || toolName === 'publish_archive_map') && receipt?.ok !== false,
  )
  if (!published) throw new Error(`专题综述 ${targetId}/${topicSlug} 会话结束时未调用 publish_topic_survey`)
  return { externalHandleId: result?.sessionId || `gw-chron-${targetId}-${topicSlug}` }
}
