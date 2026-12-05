/**
 * GreatWall 会话工作区挂载、标题命名与归档/解档辅助（从 AgentSessionHost 拆出以保持单文件 < 900 行）。
 * @module dsh-greatwall-v6up/host/session_registry_ops
 */
import fs from 'node:fs'
import path from 'node:path'

export function canonicalizeForWorkspaceMatch(targetPath) {
  if (!targetPath) return ''
  let resolved = path.resolve(String(targetPath))
  try { resolved = fs.realpathSync(resolved) } catch {}
  const norm = path.normalize(resolved)
  return process.platform === 'win32' ? norm.toLowerCase() : norm
}

export function isCrossWorkspaceCwd(workspaceRoot, sessionCwd) {
  if (!sessionCwd) return false
  return canonicalizeForWorkspaceMatch(sessionCwd) !== canonicalizeForWorkspaceMatch(workspaceRoot)
}

export async function attachAndNameSessionOp({ ctx, telemetry, workspaceRoot, session, title, crossCwd = null }) {
  if (!session?.id) return
  const sessionCwd = session?.header?.cwd || ''
  const isCross = crossCwd !== null ? Boolean(crossCwd) : isCrossWorkspaceCwd(workspaceRoot, sessionCwd)
  if (!isCross) {
    try {
      const reg = typeof ctx?.get === 'function' ? ctx.get('workspaceRegistry') : ctx?.workspaceRegistry
      const ws = await reg?.resolveByPath?.(workspaceRoot)
      if (ws && typeof ws.attachSession === 'function') await ws.attachSession(session.id)
    } catch (err) {
      telemetry?.recordEvent?.('session_attach_error', { sessionId: session.id, error: String(err?.message || err) })
    }
  }
  if (title) {
    try {
      const titleSvc = typeof ctx?.get === 'function' ? ctx.get('sessionTitle') : ctx?.sessionTitle
      if (typeof titleSvc?.rename === 'function') {
        await titleSvc.rename(session, title)
      } else if (typeof session.append === 'function') {
        session.append('session/title', { title, messageSeqs: [], source: { kind: 'user' } })
      }
    } catch {}
  }
}

export async function unarchiveSessionOp({ ctx, telemetry, sessionId }) {
  if (!sessionId) return { unarchived: false, skipped: true }
  const reg = typeof ctx?.get === 'function' ? ctx.get('workspaceRegistry') : ctx?.workspaceRegistry
  if (reg && typeof reg.unarchiveSession === 'function') {
    try {
      await reg.unarchiveSession(sessionId)
    } catch (err) {
      telemetry?.recordEvent?.('session_unarchive_warn', { sessionId, error: String(err?.message || err) })
    }
  }
  const rec = telemetry?.state?.sessions?.[sessionId]
  if (rec) {
    rec.archived = false
    rec.readonly = false
  }
  return { unarchived: true }
}

export async function archiveSessionOp({ ctx, telemetry, autoArchiveShortTx, sessionId }) {
  if (!autoArchiveShortTx || !sessionId) return { archived: false, skipped: true }
  const reg = typeof ctx?.get === 'function' ? ctx.get('workspaceRegistry') : ctx?.workspaceRegistry
  if (!reg || typeof reg.archiveSession !== 'function') {
    return { archived: false, skipped: true, reason: 'no_workspace_registry' }
  }
  try {
    await reg.archiveSession(sessionId)
  } catch (err) {
    const msg = String(err?.message || err)
    try {
      telemetry?.markArchiveFailed?.(sessionId, msg)
      telemetry?.recordEvent?.('session_archive_failed', { sessionId, error: msg })
    } catch {}
    return { archived: false, error: msg }
  }
  try {
    telemetry?.markArchived?.(sessionId, { readonly: true })
  } catch {}
  return { archived: true }
}
