/**
 * GreatWall v0.4.4-alpha.1 已封存探索者会话物理只读 Fork 工具。
 *
 * 工程红线：
 * 1. 绝不修改原封存会话 `gw-exp-<node_id>/session.v4.jsonl.zstd` 的哪怕 1 个字节；
 * 2. DSH 的 `session.v4.jsonl.zstd` 为多帧拼接 zstd（第 1 帧为 header，后续帧为增量事件）；
 *    Node 24 的 `zlib.zstdDecompressSync` 仅解压首帧，故此处精准定位第 2 帧魔数偏移，
 *    仅重写第 1 帧 header（改 `id`、`cwd`、`agentPreset` 并移除 `archivedAt`），
 *    第 2 帧至末尾逐字节原样拼接，100% 无损且耗时 < 2ms！
 * 3. 目标克隆会话若已存在则幂等复用（原生支持中断后断点续跑）；源会话缺失时平滑回退 `forked: false`。
 * @module dsh-greatwall-v6up/host/session_fork
 */
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import zlib from 'node:zlib'

const ZSTD_MAGIC = Buffer.from([0x28, 0xb5, 0x2f, 0xfd])

/** 将工作区路径编码为 DSH `sessions/<slug>` 目录名（与 DSH Desktop 编码规则逐字符一致）。 */
export function encodeDshSessionCwdSlug(cwdPath) {
  const abs = path.resolve(String(cwdPath || ''))
  let out = ''
  for (let i = 0; i < abs.length; i += 1) {
    const ch = abs[i]
    const code = abs.charCodeAt(i)
    if (i === 1 && ch === ':') continue
    if (ch === '\\' || ch === '/') {
      out += '-'
    } else if (/^[A-Za-z0-9._-]$/.test(ch)) {
      out += ch
    } else {
      out += `~${code.toString(16).toUpperCase().padStart(4, '0')}`
    }
  }
  return `--${out}--`
}

function findSecondZstdFrameOffset(buf) {
  if (!Buffer.isBuffer(buf) || buf.length < 8) return -1
  let idx = buf.indexOf(ZSTD_MAGIC, 4)
  while (idx !== -1) {
    try {
      const f1 = zlib.zstdDecompressSync(buf.subarray(0, idx)).toString('utf8')
      const f2 = zlib.zstdDecompressSync(buf.subarray(idx)).toString('utf8')
      if (f1.trim().startsWith('{') && f2.trim().startsWith('{')) {
        return idx
      }
    } catch {}
    idx = buf.indexOf(ZSTD_MAGIC, idx + 1)
  }
  return -1
}

/** 仅重写第 1 帧 session header，第 2 帧起逐字节无损拼接（亦兼容单帧多行文件）。 */
export function cloneZstdSessionBuffer(srcBuf, { targetSessionId, targetCwd = '', targetPreset = '' }) {
  const secOff = findSecondZstdFrameOffset(srcBuf)
  const firstFrameText = (secOff > 0
    ? zlib.zstdDecompressSync(srcBuf.subarray(0, secOff))
    : zlib.zstdDecompressSync(srcBuf)
  ).toString('utf8')
  const nlIdx = firstFrameText.indexOf('\n')
  const firstLine = nlIdx >= 0 ? firstFrameText.slice(0, nlIdx) : firstFrameText
  const restInFrame1 = nlIdx >= 0 ? firstFrameText.slice(nlIdx + 1) : ''

  const header = JSON.parse(firstLine)
  header.id = String(targetSessionId)
  if (targetCwd) header.cwd = path.resolve(String(targetCwd))
  if (targetPreset) header.agentPreset = String(targetPreset)
  if (typeof header.createdAt === 'number') header.createdAt = Date.now()
  delete header.archivedAt
  delete header.deletedAt

  const rebuiltFrame1Text = `${JSON.stringify(header)}\n${restInFrame1}`
  const newFrame1 = zlib.zstdCompressSync(Buffer.from(rebuiltFrame1Text, 'utf8'))
  return secOff > 0 ? Buffer.concat([newFrame1, srcBuf.subarray(secOff)]) : newFrame1
}

function locateSourceSessionFile(sessionsRoot, workspaceRoot, sourceSessionId, worktreeAbsPath = '') {
  const candidates = []
  if (workspaceRoot) {
    candidates.push(path.join(sessionsRoot, encodeDshSessionCwdSlug(workspaceRoot), sourceSessionId, 'session.v4.jsonl.zstd'))
  }
  if (worktreeAbsPath) {
    candidates.push(path.join(sessionsRoot, encodeDshSessionCwdSlug(worktreeAbsPath), sourceSessionId, 'session.v4.jsonl.zstd'))
  }
  for (const cand of candidates) {
    if (fs.existsSync(cand)) return cand
  }
  // 兜底扫一层 `<sessionsRoot>/*/<sourceSessionId>/session.v4.jsonl.zstd`（兼容大小写或旧版本 cwd 目录）
  try {
    for (const entry of fs.readdirSync(sessionsRoot, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue
      const probe = path.join(sessionsRoot, entry.name, sourceSessionId, 'session.v4.jsonl.zstd')
      if (fs.existsSync(probe)) return probe
    }
  } catch {}
  return ''
}

/**
 * 为已封存一线探索者只读克隆研讨会专属临时会话。
 * - 目标已存在：幂等复用（支持断点续跑）；
 * - 源会话存在：只读克隆 header.id -> targetSessionId，原文件零改动；
 * - 源会话不存在：平滑返回 `{ forked: false }`，交由调用方回退新建会话。
 */
export function forkSealedExplorerSessionForConference({
  workspaceRoot,
  sourceSessionId,
  targetSessionId,
  worktreeAbsPath = '',
  targetPreset = 'greatwall-explorer',
  dshHome = '',
}) {
  const srcSid = String(sourceSessionId || '').trim()
  const dstSid = String(targetSessionId || '').trim()
  const ws = String(workspaceRoot || '').trim()
  if (!srcSid || !dstSid || !ws) {
    return { forked: false, existed: false, sessionId: dstSid, reason: 'missing_args' }
  }
  const resolvedDshHome = String(dshHome || process.env.DSH_HOME || path.join(os.homedir(), '.dsh')).trim()
  const sessionsRoot = path.join(resolvedDshHome, 'sessions')
  if (!fs.existsSync(sessionsRoot)) {
    return { forked: false, existed: false, sessionId: dstSid, reason: 'sessions_root_missing' }
  }

  const dstSlug = encodeDshSessionCwdSlug(ws)
  const dstDir = path.join(sessionsRoot, dstSlug, dstSid)
  const dstFile = path.join(dstDir, 'session.v4.jsonl.zstd')
  if (fs.existsSync(dstFile)) {
    return { forked: true, existed: true, sessionId: dstSid, path: dstFile }
  }

  const srcFile = locateSourceSessionFile(sessionsRoot, ws, srcSid, worktreeAbsPath)
  if (!srcFile) {
    return { forked: false, existed: false, sessionId: dstSid, reason: 'source_session_not_found' }
  }

  try {
    const srcBuf = fs.readFileSync(srcFile)
    const clonedBuf = cloneZstdSessionBuffer(srcBuf, {
      targetSessionId: dstSid,
      targetCwd: ws,
      targetPreset,
    })
    fs.mkdirSync(dstDir, { recursive: true })
    const tmpFile = `${dstFile}.tmp.${process.pid}.${Date.now()}`
    fs.writeFileSync(tmpFile, clonedBuf)
    fs.renameSync(tmpFile, dstFile)
    return { forked: true, existed: false, sessionId: dstSid, sourcePath: srcFile, path: dstFile }
  } catch (err) {
    return {
      forked: false,
      existed: false,
      sessionId: dstSid,
      reason: `clone_failed:${String(err?.message || err)}`,
    }
  }
}
