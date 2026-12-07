/**
 * 探索轨迹配对时间线投影（覆盖 0%→37% / 全程，总预算硬控 <= 12 KB）。
 *
 * v0.4.3-alpha.6 升级：
 * - 废除旧版“强删全部 thinking + 硬切末尾 28 条”缺陷；
 * - 逐条保留精简思考意图（`<= 220` 字 `[Think]`）+ 工具动作 `[ToolCall]` + 实测结果 `[ToolResult]` 配对；
 * - 超长轨迹采用「前段起点 20% + 中段均匀采样 + 尾段最新 50%」三段保真压缩，绝不撑爆伴随上下文。
 * @module dsh-greatwall-v6up/blackbox_projection
 */

import fs from 'node:fs'
import path from 'node:path'

const THINKING_SLICE_CHARS = 220
const MAX_SINGLE_TRACE_BLOCK_CHARS = 6000

function cleanProgressNoiseAndSlice(raw, maxLen = 600, headLen = 220, tailLen = 340) {
  const normalized = String(raw ?? '')
    .split('\n')
    .map((line) => {
      if (!line.includes('\r')) return line
      const segs = line.split('\r').filter((s) => s.trim().length > 0)
      return segs.length ? segs[segs.length - 1] : ''
    })
    .join('\n')
    .trim()
  if (normalized.length <= maxLen) return normalized
  return `${normalized.slice(0, headLen)}…[省${normalized.length - headLen - tailLen}字]…${normalized.slice(normalized.length - tailLen)}`
}

function summarizeThinking(raw) {
  const oneLine = String(raw ?? '').replace(/\s+/g, ' ').trim()
  if (!oneLine) return ''
  return oneLine.length <= THINKING_SLICE_CHARS
    ? oneLine
    : `${oneLine.slice(0, THINKING_SLICE_CHARS - 1)}…`
}

function formatBlocksPaired(blocks) {
  if (!Array.isArray(blocks)) {
    return typeof blocks === 'string' ? cleanProgressNoiseAndSlice(blocks, 560, 220, 300) : ''
  }
  const parts = []
  for (const blk of blocks) {
    if (!blk || typeof blk !== 'object') continue
    const bt = String(blk.type || '')
    if (bt === 'thinking' || bt === 'reasoning') {
      const th = summarizeThinking(blk.thinking ?? blk.reasoning ?? blk.text ?? '')
      if (th) parts.push(`[Think] ${th}`)
    } else if ((bt === 'text' || bt === 'input_text' || bt === 'output_text') && typeof blk.text === 'string') {
      const txt = cleanProgressNoiseAndSlice(blk.text, 480, 200, 240)
      if (txt) parts.push(txt)
    } else if (bt === 'tool-call' || bt === 'tool_use' || bt === 'toolCall' || bt === 'tool_call') {
      const argRaw = blk.arguments ?? blk.input ?? {}
      const argText = typeof argRaw === 'string' ? argRaw : JSON.stringify(argRaw)
      parts.push(`[ToolCall ${blk.name || 'tool'}(${cleanProgressNoiseAndSlice(argText, 300, 140, 140)})]`)
    } else if (bt === 'tool-result' || bt === 'tool_result' || bt === 'toolResult') {
      const rawContent = typeof blk.content === 'string'
        ? blk.content
        : (Array.isArray(blk.content)
            ? blk.content.map((c) => (typeof c === 'string' ? c : String(c?.text ?? ''))).filter(Boolean).join('\n')
            : JSON.stringify(blk.content ?? ''))
      const errTag = blk.isError ? ' ERR' : ''
      parts.push(`[ToolResult${errTag} ${String(blk.name ?? blk.toolCallId ?? blk.tool_use_id ?? '')}: ${cleanProgressNoiseAndSlice(rawContent, 420, 180, 200)}]`)
    }
  }
  return parts.join('\n')
}

function formatMessageEntry(m, idx) {
  if (!m || typeof m !== 'object') return ''
  const role = String(m.role || 'unknown')
  // 兼容 DSH v4 真实顶层 role==='tool'（含 toolCallId / isError / content）
  if (role === 'tool' || role === 'toolResult') {
    const rawContent = typeof m.content === 'string'
      ? m.content
      : (Array.isArray(m.content)
          ? m.content.map((c) => (typeof c === 'string' ? c : String(c?.text ?? c?.content ?? ''))).filter(Boolean).join('\n')
          : JSON.stringify(m.content ?? ''))
    const errTag = m.isError ? ' ERR' : ''
    const label = String(m.toolName || m.name || m.toolCallId || 'tool')
    const snip = cleanProgressNoiseAndSlice(rawContent, 420, 180, 200)
    return snip ? `#${idx + 1} [tool] [ToolResult${errTag} ${label}: ${snip}]` : ''
  }

  const parts = []
  const body = formatBlocksPaired(m.content).trim()
  if (body) parts.push(body)
  // 兼容顶层 toolCalls / tool_calls 数组
  const topCalls = Array.isArray(m.toolCalls) ? m.toolCalls : (Array.isArray(m.tool_calls) ? m.tool_calls : [])
  for (const tc of topCalls) {
    if (!tc || typeof tc !== 'object') continue
    const fnName = tc.name || tc.function?.name || 'tool'
    const argRaw = tc.arguments ?? tc.input ?? tc.function?.arguments ?? {}
    const argText = typeof argRaw === 'string' ? argRaw : JSON.stringify(argRaw)
    parts.push(`[ToolCall ${fnName}(${cleanProgressNoiseAndSlice(argText, 300, 140, 140)})]`)
  }
  const combined = parts.join('\n').trim()
  if (!combined) return ''
  // 各块已自带独立预算，此处仅设宽松上限防止超多并行 toolCalls 单条爆表，绝不切掉单条配对的 [ToolCall]
  return `#${idx + 1} [${role}] ${combined.length > 1600 ? `${combined.slice(0, 1598)}…` : combined}`
}

function sampleFullTimeline(items, maxChars) {
  const joined = items.join('\n')
  if (joined.length <= maxChars) return joined
  if (items.length <= 6) return joined.slice(0, maxChars)

  // 三段保真压缩：头 22% 起点定位 + 中段均匀采样 + 尾 50% 最新进展
  const headBudget = Math.floor(maxChars * 0.22)
  const tailBudget = Math.floor(maxChars * 0.50)
  const midBudget = Math.max(400, maxChars - headBudget - tailBudget - 120)

  const headLines = []
  let headUsed = 0
  let headEndIdx = 0
  for (let i = 0; i < items.length; i += 1) {
    if (headUsed + items[i].length + 1 > headBudget && headLines.length > 0) break
    headLines.push(items[i])
    headUsed += items[i].length + 1
    headEndIdx = i + 1
  }

  const tailLines = []
  let tailUsed = 0
  let tailStartIdx = items.length
  for (let i = items.length - 1; i >= headEndIdx; i -= 1) {
    if (tailUsed + items[i].length + 1 > tailBudget && tailLines.length > 0) break
    tailLines.unshift(items[i])
    tailUsed += items[i].length + 1
    tailStartIdx = i
  }

  const midPool = items.slice(headEndIdx, tailStartIdx)
  const midLines = []
  if (midPool.length > 0) {
    const step = Math.max(1, Math.ceil(midPool.length / 8))
    let midUsed = 0
    for (let i = 0; i < midPool.length; i += step) {
      const seg = midPool[i].length > 360 ? `${midPool[i].slice(0, 358)}…` : midPool[i]
      if (midUsed + seg.length + 1 > midBudget) break
      midLines.push(seg)
      midUsed += seg.length + 1
    }
  }

  const blocks = [
    ...headLines,
    ...(midPool.length > 0
      ? [`--- [中段压缩采样：原 ${midPool.length} 步中抽取 ${midLines.length} 步] ---`, ...midLines, '--- [近期完整进展] ---']
      : []),
    ...tailLines,
  ]
  let finalOut = blocks.join('\n')
  if (finalOut.length <= maxChars) return finalOut
  // 兜底硬裁时严格保住 0% 头段与最新尾段，绝不切毁头段
  const keepHead = Math.min(headBudget, Math.floor(maxChars * 0.25))
  const keepTail = Math.max(200, maxChars - keepHead - 32)
  finalOut = `${finalOut.slice(0, keepHead)}\n…[预算硬裁]…\n${finalOut.slice(finalOut.length - keepTail)}`
  return finalOut.slice(0, maxChars)
}

/**
 * 提取覆盖全程的精简思考 + 动作 + 实测结果配对时间线（默认硬控 <= 12 KB）。
 * @param {object} ctx DSH Cordis Context
 * @param {string} sessionId
 * @param {number} [maxChars=12000]
 */
export async function buildBlackboxTrajectorySummary(ctx, sessionId, maxChars = 12000, session = null) {
  if (!sessionId && !session) {
    return '(无可用 sessionId 轨迹投影)'
  }

  const lines = []
  try {
    const sessStore = typeof ctx?.get === 'function' ? ctx.get('sessions') : ctx?.sessions
    const liveSess = session || sessStore?.get?.(sessionId)
    let msgs = typeof liveSess?.deriveMessages === 'function' ? liveSess.deriveMessages() : null
    if (!Array.isArray(msgs) && typeof ctx?.sessionQuery?.readSurface === 'function') {
      const surfaceSnap = await ctx.sessionQuery.readSurface(sessionId)
      msgs = surfaceSnap?.surface?.messages || surfaceSnap?.messages || []
    }
    const allMsgs = Array.isArray(msgs) ? msgs : []
    for (let idx = 0; idx < allMsgs.length; idx += 1) {
      const formatted = formatMessageEntry(allMsgs[idx], idx)
      if (formatted) lines.push(formatted)
    }
  } catch {}

  if (!lines.length) {
    try {
      const sessStore = typeof ctx?.get === 'function' ? ctx.get('sessions') : ctx?.sessions
      const liveSess = session || sessStore?.get?.(sessionId)
      let events = typeof liveSess?.snapshotEvents === 'function' ? liveSess.snapshotEvents() : null
      if (!Array.isArray(events) && typeof ctx?.sessionQuery?.listEvents === 'function') {
        events = await ctx.sessionQuery.listEvents(sessionId)
      }
      const allEvents = Array.isArray(events) ? events : []
      const callNames = new Map()
      for (const ev of allEvents) {
        if (!ev || typeof ev !== 'object') continue
        const t = String(ev.type || ev.kind || '')
        const d = ev.data || ev.payload || {}
        if (t === 'assistant/message' || t === 'user/message') {
          const formatted = formatMessageEntry(d.message || d, lines.length)
          if (formatted) lines.push(formatted)
        } else if (t === 'tool/call') {
          const nm = String(d.name || 'tool')
          if (d.callId) callNames.set(d.callId, nm)
          const argText = typeof d.arguments === 'string' ? d.arguments : JSON.stringify(d.arguments ?? {})
          lines.push(`[ToolCall ${nm}(${cleanProgressNoiseAndSlice(argText, 300, 140, 140)})]`)
        } else if (t === 'tool/result') {
          const msg = d.message || d
          const cid = msg.toolCallId || d.callId || ''
          const nm = callNames.get(cid) || msg.name || cid || 'tool'
          const formatted = formatMessageEntry({ role: 'tool', name: nm, isError: msg.isError, content: msg.content }, lines.length)
          if (formatted) lines.push(formatted)
        }
      }
    } catch {}
  }

  if (!lines.length) {
    return '(该探索节点暂无可提取对话轨迹)'
  }

  return sampleFullTimeline(lines, Math.max(1000, Number(maxChars) || 12000))
}

function normalizeProgressText(raw, maxLen = MAX_SINGLE_TRACE_BLOCK_CHARS) {
  const normalized = String(raw ?? '')
    .split('\n')
    .map((line) => {
      if (!line.includes('\r')) return line
      const segs = line.split('\r').filter((s) => s.trim().length > 0)
      return segs.length ? segs[segs.length - 1] : ''
    })
    .join('\n')
    .trim()
  if (normalized.length <= maxLen) return normalized
  const head = Math.floor(maxLen * 0.42)
  const tail = Math.floor(maxLen * 0.52)
  return `${normalized.slice(0, head)}\n…[本块过长，已安全省略中间 ${normalized.length - head - tail} 字]…\n${normalized.slice(normalized.length - tail)}`
}

function extractRawMessages(ctx, sessionId, session = null) {
  const sessStore = typeof ctx?.get === 'function' ? ctx.get('sessions') : ctx?.sessions
  const liveSess = session || sessStore?.get?.(sessionId)
  if (typeof liveSess?.deriveMessages === 'function') {
    const msgs = liveSess.deriveMessages()
    if (Array.isArray(msgs) && msgs.length) return { liveSess, msgs }
  }
  return { liveSess, msgs: null }
}

function renderTraceMessageRich(m, stepNo) {
  if (!m || typeof m !== 'object') return null
  const role = String(m.role || 'unknown')
  if (role === 'system') return null

  const sections = []
  const toolNames = []
  let previewText = ''

  if (role === 'tool' || role === 'toolResult') {
    const rawContent = typeof m.content === 'string'
      ? m.content
      : (Array.isArray(m.content)
          ? m.content.map((c) => (typeof c === 'string' ? c : String(c?.text ?? c?.content ?? ''))).filter(Boolean).join('\n')
          : JSON.stringify(m.content ?? ''))
    const errTag = m.isError ? ' [ERROR]' : ''
    const label = String(m.toolName || m.name || m.toolCallId || 'tool')
    const body = normalizeProgressText(rawContent, 4200)
    if (!body) return null
    toolNames.push(`${label}${errTag}`)
    previewText = body.replace(/\s+/g, ' ').slice(0, 120)
    sections.push(`### ToolResult: ${label}${errTag}\n${body}`)
  } else {
    const blocks = Array.isArray(m.content) ? m.content : (typeof m.content === 'string' ? [{ type: 'text', text: m.content }] : [])
    for (const blk of blocks) {
      if (!blk || typeof blk !== 'object') continue
      const bt = String(blk.type || '')
      if (bt === 'thinking' || bt === 'reasoning') {
        const th = normalizeProgressText(blk.thinking ?? blk.reasoning ?? blk.text ?? '', 4000)
        if (th) {
          sections.push(`### Thinking\n${th}`)
          if (!previewText) previewText = th.replace(/\s+/g, ' ').slice(0, 120)
        }
      } else if ((bt === 'text' || bt === 'input_text' || bt === 'output_text') && typeof blk.text === 'string') {
        const rawTxt = blk.text.trim()
        // 跳过开局超长宿主任务契约重复回显，避免把索引头段淹没在系统模板里
        if (role === 'user' && stepNo === 1 && rawTxt.length > 2400 && rawTxt.includes('当前分配工作区与任务契约')) {
          sections.push(`### Opening Prompt (trimmed)\n${rawTxt.slice(0, 480)}\n…[开局任务契约已折叠，共 ${rawTxt.length} 字]`)
          previewText = '开局任务契约与起跑引导'
        } else {
          const txt = normalizeProgressText(rawTxt, 5600)
          if (txt) {
            sections.push(`### Text\n${txt}`)
            if (!previewText) previewText = txt.replace(/\s+/g, ' ').slice(0, 120)
          }
        }
      } else if (bt === 'tool-call' || bt === 'tool_use' || bt === 'toolCall' || bt === 'tool_call') {
        const nm = String(blk.name || 'tool')
        toolNames.push(nm)
        const argRaw = blk.arguments ?? blk.input ?? {}
        const argText = typeof argRaw === 'string' ? argRaw : JSON.stringify(argRaw)
        sections.push(`### ToolCall: ${nm}\n${normalizeProgressText(argText, 2400)}`)
      } else if (bt === 'tool-result' || bt === 'tool_result' || bt === 'toolResult') {
        const nm = String(blk.name ?? blk.toolCallId ?? blk.tool_use_id ?? 'tool')
        const rawContent = typeof blk.content === 'string'
          ? blk.content
          : (Array.isArray(blk.content)
              ? blk.content.map((c) => (typeof c === 'string' ? c : String(c?.text ?? ''))).filter(Boolean).join('\n')
              : JSON.stringify(blk.content ?? ''))
        const errTag = blk.isError ? ' [ERROR]' : ''
        toolNames.push(`${nm}${errTag}`)
        sections.push(`### ToolResult: ${nm}${errTag}\n${normalizeProgressText(rawContent, 4200)}`)
      }
    }
    const topCalls = Array.isArray(m.toolCalls) ? m.toolCalls : (Array.isArray(m.tool_calls) ? m.tool_calls : [])
    for (const tc of topCalls) {
      if (!tc || typeof tc !== 'object') continue
      const nm = String(tc.name || tc.function?.name || 'tool')
      toolNames.push(nm)
      const argRaw = tc.arguments ?? tc.input ?? tc.function?.arguments ?? {}
      const argText = typeof argRaw === 'string' ? argRaw : JSON.stringify(argRaw)
      sections.push(`### ToolCall: ${nm}\n${normalizeProgressText(argText, 2400)}`)
    }
  }

  if (!sections.length) return null
  const body = `## Step #${stepNo} [${role}]\n${sections.join('\n\n')}\n`
  const toolsSummary = toolNames.length ? `[${[...new Set(toolNames)].slice(0, 4).join(', ')}] ` : ''
  const oneLine = `${toolsSummary}${previewText || '(工具交互)'}`.replace(/\|/g, '/').trim().slice(0, 150)
  return { stepNo, role, body, oneLine }
}

/**
 * 将探索者截至当前的完整会话轨迹导出到工作树只读抽屉 `.greatwall_trace/`：
 * - `.greatwall_trace/trace.md`：无损干净纯文本轨迹（保留思考意图、推导、工具调用与实测结果，绝不误砍末轮关键结论）；
 * - `.greatwall_trace/INDEX.md`：约 2–4 KB 目录索引（含每步在 trace.md 中的精确起止行号 Lstart-Lend），供伴随用 read(offset, limit) / grep 优雅按需查阅。
 */
export async function exportExplorerTraceToWorktree(
  ctx,
  sessionId,
  worktreeAbsPath,
  { session = null, stage = 'REFLECT_37' } = {},
) {
  if (!worktreeAbsPath || (!sessionId && !session)) {
    return { ok: false, reason: 'missing_worktree_or_session', indexMarkdown: '', totalSteps: 0, totalLines: 0 }
  }
  let allMsgs = []
  try {
    const { liveSess, msgs } = extractRawMessages(ctx, sessionId, session)
    if (Array.isArray(msgs)) {
      allMsgs = msgs
    } else if (typeof ctx?.sessionQuery?.readSurface === 'function' && sessionId) {
      const surfaceSnap = await ctx.sessionQuery.readSurface(sessionId)
      allMsgs = surfaceSnap?.surface?.messages || surfaceSnap?.messages || []
    }
    if (!allMsgs.length && (typeof liveSess?.snapshotEvents === 'function' || typeof ctx?.sessionQuery?.listEvents === 'function')) {
      const events = typeof liveSess?.snapshotEvents === 'function'
        ? liveSess.snapshotEvents()
        : await ctx.sessionQuery.listEvents(sessionId)
      const callNames = new Map()
      for (const ev of Array.isArray(events) ? events : []) {
        if (!ev || typeof ev !== 'object') continue
        const t = String(ev.type || ev.kind || '')
        const d = ev.data || ev.payload || {}
        if (t === 'assistant/message' || t === 'user/message') {
          allMsgs.push(d.message || d)
        } else if (t === 'tool/call') {
          const nm = String(d.name || 'tool')
          if (d.callId) callNames.set(d.callId, nm)
          allMsgs.push({ role: 'assistant', toolCalls: [{ name: nm, arguments: d.arguments ?? {} }] })
        } else if (t === 'tool/result') {
          const msg = d.message || d
          const cid = msg.toolCallId || d.callId || ''
          const nm = callNames.get(cid) || msg.name || cid || 'tool'
          allMsgs.push({ role: 'tool', name: nm, isError: msg.isError, content: msg.content })
        }
      }
    }
  } catch {}

  const rendered = []
  for (let i = 0; i < allMsgs.length; i += 1) {
    const item = renderTraceMessageRich(allMsgs[i], rendered.length + 1)
    if (item) rendered.push(item)
  }

  const traceDir = path.join(worktreeAbsPath, '.greatwall_trace')
  fs.mkdirSync(traceDir, { recursive: true })
  const tracePath = path.join(traceDir, 'trace.md')
  const indexPath = path.join(traceDir, 'INDEX.md')

  const traceHeader = [
    `# 探索者完整研究轨迹快照（${stage} · session=${sessionId || 'live'}）`,
    `> 共 ${rendered.length} 步。请配合 INDEX.md 使用 \`read(file_path=".greatwall_trace/trace.md", offset=..., limit=...)\` 或 \`grep\` 按需查阅关键步段，切勿一次性全量读入撑爆上下文。`,
    '',
  ]
  const traceLines = [...traceHeader]
  const indexEntries = []
  for (const item of rendered) {
    const startLine = traceLines.length + 1
    const blockLines = item.body.split('\n')
    traceLines.push(...blockLines)
    const endLine = traceLines.length
    indexEntries.push({ ...item, startLine, endLine })
  }

  // 控制 INDEX.md 体积清爽（<= 4 KB）：若步数极多则完整保留前 8 步、中段每 N 步里程碑与最后 14 步
  const maxIndexRows = 36
  let shownEntries = indexEntries
  let omittedMid = 0
  if (indexEntries.length > maxIndexRows) {
    const headN = 8
    const tailN = 16
    const midBudget = maxIndexRows - headN - tailN
    const midPool = indexEntries.slice(headN, indexEntries.length - tailN)
    const step = Math.max(1, Math.ceil(midPool.length / Math.max(1, midBudget)))
    const midSample = []
    for (let i = 0; i < midPool.length; i += step) midSample.push(midPool[i])
    omittedMid = midPool.length - midSample.length
    shownEntries = [
      ...indexEntries.slice(0, headN),
      { divider: true, text: `- ...（中段共省略 ${omittedMid} 条索引行；如需检索中段细节，请直接对 \`.greatwall_trace/trace.md\` 使用 \`grep\`）` },
      ...midSample,
      ...indexEntries.slice(indexEntries.length - tailN),
    ]
  }

  const indexMdLines = [
    `# 探索者轨迹目录（${stage} · 共 ${rendered.length} 步 / ${traceLines.length} 行）`,
    `- 完整无损轨迹文件：\`.greatwall_trace/trace.md\``,
    `- 优雅查法：先扫本目录定位关键拐点与末段进展，再用 \`read(file_path=".greatwall_trace/trace.md", offset=<行号>, limit=120)\` 或 \`grep\` 精准精读；**严禁一次性整本读入**。`,
    '',
    ...shownEntries.map((e) => (
      e.divider
        ? e.text
        : `- **Step #${e.stepNo}** (L${e.startLine}–L${e.endLine}) [${e.role}]: ${e.oneLine}`
    )),
  ]
  const indexMarkdown = indexMdLines.join('\n')
  try {
    fs.writeFileSync(tracePath, traceLines.join('\n'), 'utf8')
    fs.writeFileSync(indexPath, indexMarkdown, 'utf8')
  } catch (err) {
    return { ok: false, reason: String(err?.message || err), indexMarkdown: '', totalSteps: 0, totalLines: 0 }
  }
  return {
    ok: true,
    traceDir,
    indexRelPath: '.greatwall_trace/INDEX.md',
    traceRelPath: '.greatwall_trace/trace.md',
    indexMarkdown,
    totalSteps: rendered.length,
    totalLines: traceLines.length,
  }
}
