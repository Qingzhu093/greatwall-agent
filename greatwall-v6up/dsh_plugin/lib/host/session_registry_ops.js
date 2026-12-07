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

/**
 * 不可触碰工程红线 1：同步父会话权限预设 / sandbox/mode，防 Windows headless 跑 pwsh 报 0xC0000142。
 */
export function inheritParentPermissionStateOp(ctx, parentAgent, childSession) {
  const parentSession = parentAgent?.session
  if (!parentSession || !childSession || parentSession === childSession) return
  try {
    const permSvc =
      (typeof ctx?.get === 'function' ? ctx.get('permissionPresets') : null) ||
      (typeof ctx?.root?.get === 'function' ? ctx.root.get('permissionPresets') : null)
    if (permSvc && typeof permSvc.current === 'function' && typeof permSvc.set === 'function') {
      const parentPreset = permSvc.current(parentSession)
      const childPreset = permSvc.current(childSession)
      if (parentPreset && parentPreset !== 'custom' && parentPreset !== 'auto' && parentPreset !== childPreset) {
        permSvc.set(childSession, parentPreset)
        return
      }
    }
  } catch {}

  try {
    let parentMode = ''
    const sbSvc =
      (typeof ctx?.get === 'function' ? ctx.get('sandboxPolicy') : null) ||
      (typeof ctx?.root?.get === 'function' ? ctx.root.get('sandboxPolicy') : null)
    if (sbSvc && typeof sbSvc.resolve === 'function') {
      parentMode = String(sbSvc.resolve({ session: parentSession })?.mode || '').trim()
    }
    let parentApproval = ''
    if (typeof parentSession.snapshotEvents === 'function') {
      const evs = parentSession.snapshotEvents() || []
      for (let i = evs.length - 1; i >= 0; i--) {
        const ev = evs[i]
        if (!parentMode && ev?.type === 'sandbox/mode' && ev?.data?.mode) parentMode = String(ev.data.mode).trim()
        if (!parentApproval && ev?.type === 'approval/policy' && ev?.data?.policy) parentApproval = String(ev.data.policy).trim()
        if (parentMode && parentApproval) break
      }
    }
    if (parentMode && typeof childSession.append === 'function') {
      const curMode = sbSvc && typeof sbSvc.resolve === 'function' ? String(sbSvc.resolve({ session: childSession })?.mode || '').trim() : ''
      if (curMode !== parentMode) childSession.append('sandbox/mode', { mode: parentMode })
    }
    if (parentApproval && typeof childSession.append === 'function') {
      childSession.append('approval/policy', { policy: parentApproval })
    }
  } catch {}
}
