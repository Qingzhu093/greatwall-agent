/**
 * GreatWall v0.3 瞬态网络/限流故障原地指数退避分类器（15s -> 30s -> 60s，最多 3 次）。
 *
 * 仅对确凿的瞬态错误（408 / 429 / 5xx / ECONNRESET / ETIMEDOUT / fetch failed）执行原地退避重试，
 * 避免一次 429 抖动就把活生生的探索节点误判为 CRASH_RECOVERY 提前销毁！
 * 严禁对 400 / 401 / 403 / CONTENT_REFUSED / ABORTED 做无意义重试。
 * @module dsh-greatwall-v6up/runtime/transient_retry
 */

export const DEFAULT_TRANSIENT_DELAYS_MS = Object.freeze([10_000, 20_000, 40_000, 60_000])

const TRANSIENT_STATUS_RE = /\b(?:408|429|500|502|503|504|522|524)\b/
const NETWORK_TRANSPORT_RE = /(?:econnreset|econnrefused|etimedout|epipe|eai_again|enotfound|enetunreach|ehostunreach|socket\s*hang\s*up|network\s*error|connection\s*error|connection\s*reset|\btransport\b|fetch\s*failed|tls|ssl|handshake|premature\s*close|und_err|stream.*closed|connect.*timeout|stream_stall_timeout)/i
const TRANSIENT_MSG_RE = new RegExp(`(?:rate\\s*limit|too\\s*many\\s*requests|overloaded|timeout|timed\\s*out|temporarily\\s*unavailable|bad\\s*gateway|service\\s*unavailable|${NETWORK_TRANSPORT_RE.source})`, 'i')
const NON_TRANSIENT_RE = /(?:CONTENT_REFUSED|GREATWALL_RUN_ABORTED|invalid_api_key|authentication_error|permission_denied|GoUsageLimitError|usage\s*limit\s*reached|insufficient_quota|quota_exceeded|"code"\s*:\s*"QUOTA"|\b(?:http|status(?:\s+code)?)\s*[:=]?\s*(?:400|401|403)\b|"status"\s*:\s*(?:400|401|403)\b)/i

function hasNonTransientStatus(errOrReason) {
  if (!errOrReason || typeof errOrReason !== 'object') return false
  const st = Number(errOrReason.status ?? errOrReason.error?.status ?? 0)
  return st === 400 || st === 401 || st === 403
}

export function isNetworkTransportError(errOrReason) {
  if (!errOrReason || hasNonTransientStatus(errOrReason)) return false
  const text = typeof errOrReason === 'string'
    ? errOrReason
    : `${errOrReason?.code || ''} ${errOrReason?.status || ''} ${errOrReason?.message || ''} ${JSON.stringify(errOrReason?.error || errOrReason || '')}`
  if (NON_TRANSIENT_RE.test(text)) return false
  return NETWORK_TRANSPORT_RE.test(text)
}

const MALFORMED_TOOL_RE = /(?:MALFORMED_RESPONSE|Expected\s+['",}\]]|Unterminated\s+string\s+in\s+JSON|Unexpected\s+(?:end\s+of\s+JSON|token.*in\s+JSON))/i

export function isMalformedToolCallError(errOrReason) {
  if (!errOrReason || hasNonTransientStatus(errOrReason)) return false
  const text = typeof errOrReason === 'string'
    ? errOrReason
    : `${errOrReason?.code || ''} ${errOrReason?.message || ''} ${JSON.stringify(errOrReason?.error || '')}`
  if (NON_TRANSIENT_RE.test(text)) return false
  return MALFORMED_TOOL_RE.test(text)
}

export function isTransientProviderError(errOrReason) {
  if (!errOrReason || hasNonTransientStatus(errOrReason)) return false
  const text = typeof errOrReason === 'string'
    ? errOrReason
    : `${errOrReason?.code || ''} ${errOrReason?.status || ''} ${errOrReason?.message || ''} ${JSON.stringify(errOrReason?.error || errOrReason || '')}`
  if (NON_TRANSIENT_RE.test(text)) return false
  return TRANSIENT_STATUS_RE.test(text) || TRANSIENT_MSG_RE.test(text) || MALFORMED_TOOL_RE.test(text)
}

export async function waitWithAbort(ms, signal = null) {
  if (ms <= 0) return
  if (signal?.aborted) {
    const err = new Error('GREATWALL_RUN_ABORTED')
    err.code = 'GREATWALL_RUN_ABORTED'
    throw err
  }
  await new Promise((resolve, reject) => {
    const onAbort = () => {
      clearTimeout(timer)
      const err = new Error('GREATWALL_RUN_ABORTED')
      err.code = 'GREATWALL_RUN_ABORTED'
      reject(err)
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener?.('abort', onAbort)
      resolve()
    }, ms)
    signal?.addEventListener?.('abort', onAbort, { once: true })
  })
}

/**
 * 对单次可恢复调用执行上限 3 次的指数退避重试。
 * @template T
 * @param {() => Promise<T>} fn
 * @param {{ delaysMs?: readonly number[], signal?: AbortSignal | null, onRetry?: (info: { attempt: number, delayMs: number, error: string }) => void }} [opts]
 * @returns {Promise<T>}
 */
export async function runWithTransientRetry(fn, { delaysMs = DEFAULT_TRANSIENT_DELAYS_MS, signal = null, onRetry = null } = {}) {
  let attempt = 0
  while (true) {
    try {
      return await fn()
    } catch (err) {
      if (signal?.aborted || !isTransientProviderError(err) || attempt >= delaysMs.length) {
        throw err
      }
      const isMalformed = isMalformedToolCallError(err)
      if (isMalformed && attempt >= 2) throw err
      const delayMs = isMalformed ? 1_500 : Number(delaysMs[attempt] || 15_000)
      attempt += 1
      onRetry?.({ attempt, delayMs, error: String(err?.message || err), malformedToolCall: isMalformed })
      await waitWithAbort(delayMs, signal)
    }
  }
}

/**
 * 判断当前会话是否正在执行外部工具调用（最后一条 tool/call 尚无对应 tool/result）。
 * 执行长工具（如模拟器/编译/回放脚本）期间绝不误判为 LLM 流式黑洞僵死！
 */
function hasInFlightToolCall(events) {
  if (!Array.isArray(events) || events.length === 0) return false
  const pending = new Set()
  for (let i = Math.max(0, events.length - 40); i < events.length; i += 1) {
    const ev = events[i]
    const t = ev?.type
    const d = ev?.data || {}
    if (t === 'tool/call' && d.callId) {
      pending.add(String(d.callId))
    } else if (t === 'tool/result') {
      const cid = d?.message?.toolCallId || d?.callId
      if (cid) pending.delete(String(cid))
    } else if (t === 'turn/end') {
      pending.clear()
    }
  }
  return pending.size > 0
}

/**
 * 包裹 `handle.agent.whenIdle()` 的 LLM 流式黑洞静止看门狗：
 * - 只要会话不断产出新事件，或正处于在途工具调用（tool/call 未返回），重置活跃计时，绝不误杀慢推理或长脚本；
 * - 因 DSH `snapshotEvents()` 仅在整条 `assistant/message` 落盘后递增，默认 `stallTimeoutMs = 420_000`（7 分钟）
 *   为高强度深度推理留足充裕空间，同时能在夜间 7 分钟内自动取消并由 `runWithTransientRetry` 退避重连上游 HTTPS 黑洞。
 */
export async function waitIdleWithStallWatchdog(
  handle,
  { signal = null, stallTimeoutMs = 420_000, pollMs = 15_000, onStall = null } = {},
) {
  const idlePromise = handle.agent.whenIdle()
  if (!Number.isFinite(stallTimeoutMs) || stallTimeoutMs <= 0 || typeof handle?.agent?.session?.snapshotEvents !== 'function') {
    return idlePromise
  }
  const snapInit = () => {
    try { return handle.agent.session.snapshotEvents() || [] } catch { return [] }
  }
  let lastCount = snapInit().length
  let lastActivityAt = Date.now()
  let settled = false
  let timer = null

  return new Promise((resolve, reject) => {
    const cleanup = () => {
      settled = true
      if (timer) { clearInterval(timer); timer = null }
      signal?.removeEventListener?.('abort', onAbort)
    }
    const onAbort = () => {
      if (settled) return
      cleanup()
      resolve()
    }
    if (signal?.aborted) { cleanup(); resolve(); return }
    signal?.addEventListener?.('abort', onAbort, { once: true })

    idlePromise.then(
      (v) => { if (!settled) { cleanup(); resolve(v) } },
      (e) => { if (!settled) { cleanup(); reject(e) } },
    )

    const effPoll = Math.max(20, Math.min(pollMs, Math.floor(stallTimeoutMs / 3) || 20))
    timer = setInterval(() => {
      if (settled) return
      const evs = snapInit()
      if (evs.length !== lastCount) {
        lastCount = evs.length
        lastActivityAt = Date.now()
        return
      }
      if (hasInFlightToolCall(evs)) {
        lastActivityAt = Date.now()
        return
      }
      const idleMs = Date.now() - lastActivityAt
      if (idleMs >= stallTimeoutMs) {
        cleanup()
        const msg = `STREAM_STALL_TIMEOUT: 上游 LLM 请求连续 ${Math.round(idleMs / 1000)}s 零新事件响应，触发断流重连`
        try { onStall?.({ idleMs, eventCount: lastCount, message: msg }) } catch {}
        try { handle.agent.cancel?.({ kind: 'error', error: { code: 'STREAM_STALL_TIMEOUT', message: msg } }) } catch {}
        const err = new Error(msg)
        err.code = 'STREAM_STALL_TIMEOUT'
        Promise.race([
          idlePromise.catch(() => {}),
          new Promise((r) => setTimeout(r, 8_000)),
        ]).finally(() => reject(err))
      }
    }, effPoll)
  })
}
