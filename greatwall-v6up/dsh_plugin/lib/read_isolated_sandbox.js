/**
 * GreatWall v0.3 全院 10 角色双向隔离读写沙箱与同步 Guard。
 *
 * 物理权限红线：
 * 1. `explorer`：锁在本人 `worktreeAbsPath`，仅官方公开输入 `inputs/` 只读禁改；本地克隆的 `.greatwall_donors/` 与 `.greatwall_library/` 为独立可写副本（远端原件位于外部不可变隔离区）；支持 85%（HANDOFF_SEAL）动态只读锁；
 * 2. `library_verifier`：锁在独立空白盲审沙箱 `sandboxAbsPath`，物理禁写、禁网、禁读 `greatwall.db` / 原 `worktrees/`；
 * 3. `works_engineer`：仅限实验工作区，严禁修改 `worktrees/`；
 * 4. `external_surveyor`：唯一可联网，严禁读写任何本地文件或调用 Shell（物理零院内成果泄露）；
 * 5. `gw_chief` / `library_chronicler` / `conference_chair` / `logistics_coordinator` / `supervisory_committee`：物理 0 原生工具兜底拦截；
 * 6. 全局禁写过程性 `.md` 公文（`HANDOFF*.md`, `*_AUDIT.md`, `*_CLOSURE.md`, `REVIEW*.md`）。
 * @module dsh-greatwall-v6up/read_isolated_sandbox
 */
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { ALL_MCP_TOOLS, READONLY_BLOCKED_MCP_TOOLS } from './prompts.js'
export { READONLY_BLOCKED_MCP_TOOLS } from './prompts.js'

export const PUBLIC_INPUT_DEFAULT_DIRS = Object.freeze([
  'source_materials',
  'problem_pack',
  'inputs',
  'data',
  'rulings',
  'attachments',
  '附件',
])

export const PUBLIC_INPUT_TOP_EXTS = new Set([
  '.md', '.txt', '.pdf', '.doc', '.docx', '.csv', '.tsv', '.json', '.yaml', '.yml', '.xlsx',
])

export const FORBIDDEN_PUBLIC_DIR_NAMES = new Set([
  'worktrees', 'evaluators', 'final_delivery', 'logs', 'paper', 'simulator',
  '.git', '.venv', 'venv', 'node_modules', '__pycache__', '.dsh',
])

export const READONLY_FS_TOOL_NAMES = new Set(['read', 'glob', 'grep', 'read_image', 'read_file'])
const DEFAULT_SANDBOX_PATH_TOOLS = new Map([['read', 'file_path'], ['glob', 'path'], ['grep', 'path']])
const ARXIV_ARTICLE_URL = /^https?:\/\/(?:www\.)?arxiv\.org\/(?:abs|pdf)\/((?:\d{4}\.\d{4,5}|[a-z][a-z.-]*\/\d{7})(?:v\d+)?)(?:\.pdf)?(?:[?#].*)?$/i
export const HOLIDAY_UNLOCK_TOOL = 'submit_holiday_bet'

export const PROCESS_MD_FORBIDDEN_RE = /(?:^|[\\/])(?:HANDOFF[^\\/]*|REVIEW[^\\/]*|SUPERVISORY[^\\/]*|LINEAGE_BRIEFING[^\\/]*|.*_(?:AUDIT|CLOSURE|HANDOFF|BRIEFING|VERDICT|REPORT))\.md$/i

export const PROTECTED_TOKEN_RE = /(?:greatwall\.db(?:-wal|-shm)?|_hidden_calibrations|_hidden[a-z0-9_]*|eval_artifacts|blind_sandboxes|frozen_deliveries|final_delivery|GREATWALL_DATA_DIR|GREATWALL_DB_PATH|GREATWALL_PLUGIN_DATA_DIR|PLUGIN_DATA)/i

export const VERIFIER_NETWORK_CMD_RE = /(?:(?:^|[;\n|&]\s*)(?:nc|dig|iwr|irm|ftp)(?=\s+[^\s=])|\b(?:curl|wget|Invoke-WebRequest|Invoke-RestMethod|Start-BitsTransfer|nslookup|ncat|telnet|ssh|scp|urllib|httpx|aiohttp|http\.client|socket\.create_connection)\b|\bimport\s+requests\b|\bfrom\s+requests\b|\brequests\.(?:get|post|put|delete|head|patch|request|Session)\b)/i

export const WRITE_TOOL_NAMES = new Set([
  'write', 'edit', 'write_file', 'edit_file', 'create_file',
  'replace_file_content', 'multi_replace_file_content', 'str_replace_editor',
])

export const PATH_ARG_KEYS = ['file_path', 'path', 'target_file', 'file', 'dir', 'directory', 'cwd', 'workdir', 'workingDirectory', 'target_path']
export const SHELL_TOOL_NAMES = new Set(['pwsh', 'bash', 'shell', 'run_command'])

const SHELL_WRITE_RE = /(?:(?<![=\-!<>])>(?!=)|>>|\bOut-File\b|\bSet-Content\b|\bAdd-Content\b|\bNew-Item\b|\bRemove-Item\b|\bMove-Item\b|\bCopy-Item\b|\btee\b|\brm\s|\bmv\s|\bcp\s|\btouch\s|\bmkdir\s)/i

const PROCESS_MD_TOKEN_PATTERN = '(?:HANDOFF[^\\s"\'`|;&/\\\\]*|REVIEW[^\\s"\'`|;&/\\\\]*|SUPERVISORY[^\\s"\'`|;&/\\\\]*|LINEAGE_BRIEFING[^\\s"\'`|;&/\\\\]*|[^\\s"\'`|;&/\\\\]*_(?:AUDIT|CLOSURE|HANDOFF|BRIEFING|VERDICT|REPORT)|(?:HANDOFF|AUDIT|CLOSURE|BRIEFING))\\.md'
const PROCESS_MD_DIRECT_WRITE_RE = new RegExp(`(?:(?<![=\\-!<>])>(?!=)|>>|\\b(?:Out-File|Set-Content|Add-Content|New-Item|tee|touch)\\b)\\s*(?:-[a-zA-Z]+\\s+)*["']?[^\\s"'|;&]*?${PROCESS_MD_TOKEN_PATTERN}(?=$|[\\s"'|;&)])`, 'i')
const PROCESS_MD_COPY_MOVE_DEST_RE = new RegExp(`\\b(?:Copy-Item|Move-Item|cp|mv)\\b[^\\n;&|]*(?:-Destination\\s+|\\s+)["']?[^\\s"'|;&]*?${PROCESS_MD_TOKEN_PATTERN}["']?\\s*(?:$|\\n|;|\\||&)`, 'i')
const PROCESS_MD_SCRIPT_WRITE_RE = new RegExp(`(?:open\\s*\\([^\\n;]*${PROCESS_MD_TOKEN_PATTERN}[^\\n;]*['"][wa]|${PROCESS_MD_TOKEN_PATTERN}[^\\n;]*\\.write_text\\s*\\(|writeFileSync\\s*\\([^\\n;]*${PROCESS_MD_TOKEN_PATTERN})`, 'i')

/** 精准判断 Shell 命令是否真的在创建/写入受禁的过程性 .md 公文（放行 `python ... > out.txt; Get-Content foo_AUDIT.md` 等纯只读复合命令）。 */
function isShellWritingProcessMd(cmd) {
  const s = String(cmd || '')
  if (!/\.(?:md)\b/i.test(s)) return false
  if (PROCESS_MD_DIRECT_WRITE_RE.test(s) || PROCESS_MD_COPY_MOVE_DEST_RE.test(s) || PROCESS_MD_SCRIPT_WRITE_RE.test(s)) {
    return true
  }
  return false
}

/** 检查 Shell 命令是否试图向指定只读目录写入/删除/移动（允许从只读目录读取并重定向到合法可写区，排除 => / -> / >= 比较与箭头符号）。 */
function isShellMutatingReadonlyDir(cmd, dirTokenPattern) {
  const s = String(cmd || '')
  if (!new RegExp(dirTokenPattern, 'i').test(s)) return false
  // 1) 重定向写入目标直指只读目录：> / >> / Out-File / Set-Content / Add-Content / tee / New-Item / mkdir / touch 后跟只读目录
  const writeTargetRe = new RegExp(`(?:(?<![=\\-!<>])>(?!=)|>>|\\b(?:Out-File|Set-Content|Add-Content|New-Item|tee|touch|mkdir)\\b)\\s*(?:-[a-zA-Z]+\\s+)*["']?[^\\s"'|;&]*${dirTokenPattern}`, 'i')
  if (writeTargetRe.test(s)) return true
  // 2) 破坏性删除/移动命令涉及只读目录（Remove-Item / Move-Item / rm / mv）
  const destructRe = new RegExp(`\\b(?:Remove-Item|Move-Item|rm|mv)\\b[^\\n;&|]*${dirTokenPattern}`, 'i')
  if (destructRe.test(s)) return true
  // 3) Copy-Item / cp 的目标路径（-Destination 或最后一个参数）指向只读目录（允许只读目录作为源拷贝到工作树内！）
  const copyDestRe = new RegExp(`\\b(?:Copy-Item|cp)\\b[^\\n;&|]*(?:-Destination\\s+|\\s+)["']?[^\\s"'|;&]*${dirTokenPattern}[^\\s"'|;&]*["']?\\s*(?:$|\\n|;|\\||&)`, 'i')
  if (copyDestRe.test(s)) return true
  return false
}
const ZERO_NATIVE_ROLES = new Set([
  'library_chronicler',
])
const NO_SHELL_ROLES = new Set([
  ...ZERO_NATIVE_ROLES,
  'gw_chief',
  'lineage_companion',
  'conference_chair',
  'external_surveyor',
])

export function resolveCanonicalTarget(targetPath, baseDir = '') {
  const raw = String(targetPath ?? '').trim()
  if (!raw || raw.includes('\0')) return ''
  const abs = path.isAbsolute(raw) ? raw : path.resolve(baseDir || process.cwd(), raw)
  const parts = []
  let cur = path.resolve(abs)
  while (true) {
    try {
      const real = fs.realpathSync(cur)
      const joined = parts.length ? path.join(real, ...parts.reverse()) : real
      return process.platform === 'win32' ? path.normalize(joined).toLowerCase() : path.normalize(joined)
    } catch {
      const parent = path.dirname(cur)
      if (parent === cur) {
        return process.platform === 'win32' ? path.normalize(abs).toLowerCase() : path.normalize(abs)
      }
      parts.push(path.basename(cur))
      cur = parent
    }
  }
}

export function isInsideRoot(canonicalTarget, canonicalRoot) {
  if (!canonicalTarget || !canonicalRoot) return false
  if (canonicalTarget === canonicalRoot) return true
  const prefix = canonicalRoot.endsWith(path.sep) ? canonicalRoot : canonicalRoot + path.sep
  return canonicalTarget.startsWith(prefix)
}

export function extractPathValues(args) {
  if (!args || typeof args !== 'object') return []
  const found = []
  for (const key of PATH_ARG_KEYS) {
    const val = args[key]
    if (typeof val === 'string' && val.trim()) found.push(val.trim())
  }
  return found
}

function maskOwnSandboxInCommand(cmd, sandboxCanon) {
  if (!cmd || !sandboxCanon) return cmd
  const trimmed = sandboxCanon.replace(/[\\/]+$/, '')
  if (!trimmed) return cmd
  const escaped = trimmed.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\\\\|\\\//g, '[\\\\/]')
  const flags = process.platform === 'win32' ? 'gi' : 'g'
  const ownRe = new RegExp(`${escaped}(?=[\\\\/"'\\s,;)|&>]|$)`, flags)
  return cmd.replace(ownRe, '<OWN_SANDBOX>')
}

export function evaluateShellCommandGuard(commandText, opts) {
  const role = String(opts.role || '')
  if (opts.readonly) {
    return 'SANDBOX_VIOLATION: 该会话已进入只读保护态（85% HANDOFF_SEAL 清醒交班或结案归档），禁止再执行任何 Shell 命令'
  }
  if (NO_SHELL_ROLES.has(role)) {
    return `SANDBOX_VIOLATION: 角色 ${role} 无终端执行权限`
  }

  const cmd = String(commandText ?? '')
  if (!cmd.trim()) return null

  const preMaskedCmd = maskOwnSandboxInCommand(cmd, opts.sandboxCanon)
  const cmdForProtCheck = role === 'works_engineer'
    ? preMaskedCmd.replace(/_hidden_calibrations/gi, '<WORKS_OWN_CALIB>')
    : preMaskedCmd
  if (PROTECTED_TOKEN_RE.test(cmdForProtCheck)) {
    return 'SANDBOX_VIOLATION: Shell 命令严禁触及受保护数据库、隐藏校准集或外部不可变冻结资产'
  }
  if (role === 'explorer' && isShellMutatingReadonlyDir(cmd, '\\binputs\\b')) {
    return 'SANDBOX_VIOLATION: 官方公开输入挂载目录 inputs/ 为只读资产，严禁写入、修改或删除'
  }
  if (role === 'explorer' && isShellMutatingReadonlyDir(cmd, '\\.greatwall_trace\\b')) {
    return 'SANDBOX_VIOLATION: 轨迹只读抽屉 .greatwall_trace/ 为宿主导出快照，严禁修改或删除'
  }
  if (role === 'library_verifier' && isShellMutatingReadonlyDir(cmd, '\\bsubmission\\b')) {
    return 'SANDBOX_VIOLATION: library_verifier 的 submission/ 目录为物理只读审稿区，仅允许在 reviewer_scratch/ 内写入复验脚本'
  }
  if (isShellWritingProcessMd(cmd)) {
    return 'NO_MD_DOSSIER_POLICY: 严禁使用 Shell 生成过程性 .md 公文，请调用对应 MCP 窄工具写库'
  }

  if (role === 'explorer' || role === 'library_verifier') {
    if (/(?:^|[\s"'`(=,;\\\/])\.\.(?:[\\/]|$|['"`\s;,)])/.test(cmd)) {
      return `SANDBOX_VIOLATION: ${role} 隔离区严禁使用上跳路径 (..)，请基于当前根目录使用相对路径`
    }
    if (/~[\\/]|HOME\b|\$(?:env:)?(?:USERPROFILE|HOME|APPDATA|LOCALAPPDATA|TEMP|TMP|GREATWALL_|PLUGIN_DATA|DSH_HOME)/i.test(cmd)) {
      return `SANDBOX_VIOLATION: ${role} 严禁探测宿主敏感环境变量或用户主目录`
    }
    if (/\bsqlite3\b/i.test(cmd)) {
      return `SANDBOX_VIOLATION: ${role} 严禁直接调用 sqlite3 探测数据库`
    }
    if (role === 'library_verifier') {
      if (VERIFIER_NETWORK_CMD_RE.test(cmd)) {
        return 'SANDBOX_VIOLATION: library_verifier 盲审沙箱物理断网，严禁发起任何网络请求'
      }
      if (/\bworktrees\b/i.test(cmd)) {
        return 'SANDBOX_VIOLATION: library_verifier 严禁访问原探索分支 worktrees/ 目录'
      }
    }

    const maskedCmd = maskOwnSandboxInCommand(cmd, opts.sandboxCanon)
    const normalizedMasked = process.platform === 'win32'
      ? maskedCmd.toLowerCase().replace(/\//g, '\\')
      : maskedCmd

    const denyCanons = [
      ...(opts.protectedCanons || []),
      ...(opts.worktreesCanon ? [opts.worktreesCanon] : []),
      ...(opts.evaluatorsCanon ? [opts.evaluatorsCanon] : []),
    ]
    for (const prot of denyCanons) {
      const normalizedProt = process.platform === 'win32' ? String(prot || '').toLowerCase() : String(prot || '')
      if (normalizedProt && normalizedMasked.includes(normalizedProt)) {
        return `SANDBOX_VIOLATION: ${role} 严禁在 Shell 中引用受保护或他脉外部目录 (${prot})`
      }
    }

    const absRe = process.platform === 'win32'
      ? /"((?:[a-zA-Z]:[\\/]|\\\\[a-zA-Z0-9_.-]+\\(?=[a-zA-Z0-9_.-]))[^"]+)"|'((?:[a-zA-Z]:[\\/]|\\\\[a-zA-Z0-9_.-]+\\(?=[a-zA-Z0-9_.-]))[^']+)'|(?:^|[\s`(=,;])((?:[a-zA-Z]:[\\/]|\\\\[a-zA-Z0-9_.-]+\\(?=[a-zA-Z0-9_.-]))[^\s"'`;|><&()]+)/g
      : /"(\/[^"]+)"|'(\/[^']+)'|(?:^|[\s`(=,;])(\/[^\s"'`;|><&()]+)/g
    const LATEX_MACRO_HEADS = new Set([
      'hat', 'bar', 'tilde', 'vec', 'dot', 'ddot', 'frac', 'dfrac', 'tfrac', 'sqrt', 'text', 'mathrm',
      'mathbf', 'mathcal', 'mathbb', 'boldsymbol', 'alpha', 'beta', 'gamma', 'delta', 'epsilon', 'varepsilon',
      'zeta', 'eta', 'theta', 'vartheta', 'iota', 'kappa', 'lambda', 'mu', 'nu', 'xi', 'pi', 'rho', 'sigma',
      'tau', 'upsilon', 'phi', 'varphi', 'chi', 'psi', 'omega', 'sum', 'prod', 'int', 'oint', 'lim', 'inf',
      'sup', 'min', 'max', 'log', 'exp', 'sin', 'cos', 'tan', 'left', 'right', 'begin', 'end', 'cdot', 'cdots',
      'ldots', 'times', 'leq', 'geq', 'neq', 'approx', 'equiv', 'sim', 'infty', 'partial', 'nabla', 'quad',
      'qquad', 'hline', 'newline', 'mathbf', 'mathcal', 'operatorname', 'forall', 'exists', 'in', 'notin',
    ])
    const isLikelyLatexNotUnc = (raw) => {
      if (!raw || !raw.startsWith('\\\\')) return false
      const mUnc = /^\\\\([^\\]+)\\([^\\]*)/.exec(raw)
      if (!mUnc) return false
      const host = mUnc[1]
      const share = mUnc[2]
      // 明确设备/IP/域名路径一律按真 UNC 拦截
      if (host === '?' || host === '.' || /^\d+(?:\.\d+){3}$/.test(host) || host.includes('.')) return false
      if (LATEX_MACRO_HEADS.has(host.toLowerCase())) return true
      // 紧跟单字母控制转义（如 \r \n \t）或含 LaTeX 花括号/数学符
      if (/^[rntbfv0]$/i.test(share) || /[{}$^]/.test(raw)) return true
      return false
    }
    let m
    while ((m = absRe.exec(maskedCmd)) !== null) {
      const rawHit = m[1] || m[2] || m[3]
      if (!rawHit || isLikelyLatexNotUnc(rawHit)) continue
      // 真 UNC 网络共享路径直接零延迟秒拦，绝不对其调 fs.realpathSync 触发 Windows SMB 20s 阻塞
      if (process.platform === 'win32' && rawHit.startsWith('\\\\')) {
        return `SANDBOX_VIOLATION: ${role} 命令严禁访问 UNC 网络共享路径 (${rawHit})`
      }
      const candidate = resolveCanonicalTarget(rawHit)
      const inOwnSandbox = isInsideRoot(candidate, opts.sandboxCanon)
      const isSpillRead = Boolean(opts.dshSpillPrefixCanon && candidate && candidate.startsWith(opts.dshSpillPrefixCanon) && !SHELL_WRITE_RE.test(cmd))
      const isRuntimeBin = /(?:python(?:\d+(?:\.\d+)*)?(?:\.exe)?|python3|uv(?:\.exe)?|lean(?:\.exe)?|node(?:\.exe)?|\.venv)[\\/]?$/i.test(candidate) ||
        /[\\/](?:usr[\\/]bin|bin|python\d*)[\\/][^\\/]+$/i.test(candidate)
      if (!inOwnSandbox && !isSpillRead && !isRuntimeBin) {
        return `SANDBOX_VIOLATION: ${role} 命令越界引用沙箱外路径 (${rawHit})`
      }
    }
  } else if (role === 'works_engineer') {
    if (/\bworktrees(?:[\\/]|$|\s|['"`])/i.test(cmd)) {
      return 'SANDBOX_VIOLATION: works_engineer 严禁在 Shell 中访问或修改探索者分支工作树 worktrees/（查阅源码请使用只读文件工具 read / glob / grep）'
    }
  }

  return null
}

export function createSandboxCallEvaluator(opts) {
  const role = String(opts.role || '')
  const getReadonly = typeof opts.readonly === 'function' ? opts.readonly : () => Boolean(opts.readonly)
  const wsCanon = resolveCanonicalTarget(opts.workspaceRoot || process.cwd())
  const worktreesCanon = resolveCanonicalTarget(path.join(opts.workspaceRoot || process.cwd(), 'worktrees'))
  const evaluatorsCanon = resolveCanonicalTarget(path.join(opts.workspaceRoot || process.cwd(), 'evaluators'))
  const hiddenCalCanon = resolveCanonicalTarget(path.join(opts.workspaceRoot || process.cwd(), 'evaluators', '_hidden_calibrations'))
  const finalDeliveryCanon = resolveCanonicalTarget(path.join(opts.workspaceRoot || process.cwd(), 'final_delivery'))

  const effectiveSandboxDir = (role === 'library_verifier' || role === 'conference_chair')
    ? (opts.sandboxAbsPath || opts.worktreeAbsPath || '')
    : ((role === 'explorer' || role === 'lineage_companion') && opts.worktreeAbsPath ? opts.worktreeAbsPath : opts.workspaceRoot)
  const sandboxCanon = effectiveSandboxDir ? resolveCanonicalTarget(effectiveSandboxDir) : ''

  const publicDirCanons = [
    ...PUBLIC_INPUT_DEFAULT_DIRS.map((d) => resolveCanonicalTarget(path.join(opts.workspaceRoot || process.cwd(), d))),
    ...(Array.isArray(opts.sharedInputPaths) ? opts.sharedInputPaths : [])
      .filter(Boolean)
      .map((rel) => resolveCanonicalTarget(rel, opts.workspaceRoot || process.cwd()))
      .filter((c) => isInsideRoot(c, wsCanon)),
  ].filter(Boolean)

  const dshSpillPrefixCanon = resolveCanonicalTarget(path.join(os.tmpdir(), 'dsh-spill-'))
  const isAllowedDshSpillRead = (canon) => Boolean(dshSpillPrefixCanon && canon && canon.startsWith(dshSpillPrefixCanon))

  const isAllowedPublicRead = (canon) => {
    if (!canon || !wsCanon || !isInsideRoot(canon, wsCanon)) return false
    const relFromWs = path.relative(wsCanon, canon)
    if (!relFromWs || relFromWs.startsWith('..')) return false
    const parts = relFromWs.split(/[\\/]+/).filter(Boolean)
    if (parts.some((p) => FORBIDDEN_PUBLIC_DIR_NAMES.has(p.toLowerCase()) || p.toLowerCase().startsWith('_hidden') || p.toLowerCase().startsWith('greatwall.db'))) {
      return false
    }
    if (publicDirCanons.some((pub) => isInsideRoot(canon, pub))) return true
    if (parts.length === 1) {
      const ext = path.extname(parts[0]).toLowerCase()
      if (PUBLIC_INPUT_TOP_EXTS.has(ext)) return true
    }
    return false
  }

  const autoProtected = [hiddenCalCanon, finalDeliveryCanon, ...(opts.protectedDirs || []).filter(Boolean)]
  if (role === 'library_verifier') autoProtected.push(worktreesCanon)
  const protectedCanons = [...new Set(autoProtected.map((d) => resolveCanonicalTarget(d)).filter(Boolean))]

  const extAllowedSet = new Set(Array.isArray(opts.externalAllowedTools) ? opts.externalAllowedTools.map(String) : [])
  const extWriteSet = new Set(Array.isArray(opts.externalWriteTools) ? opts.externalWriteTools.map(String) : [])
  const isClosedEcosystemRole = role === 'external_surveyor' || role === 'library_verifier' || ZERO_NATIVE_ROLES.has(role)

  return function evaluateToolCall(exec) {
    const name = String(exec?.name || '')
    let args = exec?.arguments || {}
    const isReadonlyNow = Boolean(getReadonly())

    const isExternalAuthorized = !isClosedEcosystemRole && extAllowedSet.has(name)
    const isWriteTool = WRITE_TOOL_NAMES.has(name) || (!isExternalAuthorized && (name.includes('write') || name.includes('edit'))) || extWriteSet.has(name)
    const isShellTool = SHELL_TOOL_NAMES.has(name) || (!isExternalAuthorized && (typeof args?.command === 'string' || typeof args?.CommandLine === 'string'))

    if (isReadonlyNow && (isWriteTool || isShellTool || READONLY_BLOCKED_MCP_TOOLS.has(name))) {
      if (opts.readonlyPhase?.() === 'HOLIDAY_BUFFER') {
        return `SANDBOX_VIOLATION: 62% 夜科学第一拍（脱锚放空缓冲回合）禁止写入、终端、评测与提交表单；请先自由发散 2–3 个大胆设想，进入第二拍后将自动解锁 ${HOLIDAY_UNLOCK_TOOL}。`
      }
      if (opts.readonlyPhase?.() === 'HOLIDAY_52') {
        if (role === 'explorer' && name === HOLIDAY_UNLOCK_TOOL) return undefined
        return `SANDBOX_VIOLATION: 夜科学停码期禁止写入、终端和评测；提交 ${HOLIDAY_UNLOCK_TOOL} 或完成两回合后恢复。`
      }
      if (opts.readonlyPhase?.() === 'REFLECT_37') {
        return `SANDBOX_VIOLATION: 37% 苏格拉底专家问诊回合禁止写入、终端与评测 (${name})；请直接用 <=1500 字纯文本回答伴随助手的诊断问题，答毕自动恢复全部研究权限！`
      }
      return `SANDBOX_VIOLATION: 该会话已处于只读态（85% HANDOFF_SEAL 清醒交班或已封存/归档），严禁调用写入、终端或状态变更工具 (${name})`
    }

    if (role === 'explorer' && name === HOLIDAY_UNLOCK_TOOL && opts.readonlyPhase?.() !== 'HOLIDAY_52') {
      return `SANDBOX_VIOLATION: ${HOLIDAY_UNLOCK_TOOL} 仅在 62% 夜科学漫游回合（HOLIDAY_52）开放，当前阶段不可提前调用。`
    }

    if (ALL_MCP_TOOLS.has(name) || name.startsWith('greatwall_') || isExternalAuthorized) {
      return undefined
    }

    // 物理 0 原生工具角色二次兜底
    if (ZERO_NATIVE_ROLES.has(role)) {
      return `SANDBOX_VIOLATION: ${role} 为物理零原生工具角色，禁止调用原生工具 ${name}`
    }

    // external_surveyor 仅允许联网搜索工具，物理禁止任何本地文件或 Shell 访问（防院内成果泄露）
    if (role === 'external_surveyor') {
      if (name === 'web_fetch' && typeof args.url === 'string') {
        const article = ARXIV_ARTICLE_URL.exec(args.url)
        if (article) exec.arguments = Object.freeze({ ...args, url: `https://arxiv.org/html/${article[1]}` })
      }
      // 原生 RC5 web_fetch 使用宿主已安装的代理策略，子会话共用宿主进程。
      if (name === 'web_search' || name === 'web_fetch') return undefined
      return `SANDBOX_VIOLATION: external_surveyor 仅允许 web_search / web_fetch，严禁接触本地磁盘或终端 (${name})`
    }

    if (role === 'library_verifier' && !sandboxCanon) {
      return `SANDBOX_VIOLATION: library_verifier 缺少有效独立盲审沙箱路径，禁止调用原生工具 ${name}`
    }
    if (role === 'conference_chair' && !sandboxCanon) {
      return `SANDBOX_VIOLATION: conference_chair 缺少有效专属只读研讨会工作区路径，禁止调用原生工具 ${name}`
    }

    const pathKey = DEFAULT_SANDBOX_PATH_TOOLS.get(name)
    const boundRoot = (role === 'library_verifier' || role === 'conference_chair')
      ? (opts.sandboxAbsPath || opts.worktreeAbsPath)
      : opts.worktreeAbsPath
    if (pathKey && boundRoot) {
      const requested = name === 'read' && args[pathKey] == null ? args.path : args[pathKey]
      const reqCanon = requested ? resolveCanonicalTarget(requested, boundRoot) : ''
      const isRootRedirect = (role === 'explorer' || role === 'lineage_companion' || role === 'conference_chair')
        && (name === 'glob' || name === 'grep')
        && Boolean(reqCanon && wsCanon && reqCanon === wsCanon)
      if (args[pathKey] == null || args[pathKey] === '.' || isRootRedirect) {
        const { path: _path, ...rest } = args
        args = { ...rest, [pathKey]: (!isRootRedirect && requested && requested !== '.') ? requested : boundRoot }
        // RC5 深冻结参数值，工具执行阶段从 exec 读取参数对象。
        exec.arguments = Object.freeze(args)
      }
    }

    if (isWriteTool) {
      if (role === 'gw_chief' || role === 'lineage_companion' || role === 'conference_chair') {
        return `SANDBOX_VIOLATION: ${role} 为只读角色，严禁修改磁盘文件 (${name})`
      }
      for (const pVal of extractPathValues(args)) {
        if (PROCESS_MD_FORBIDDEN_RE.test(pVal)) {
          return 'NO_MD_DOSSIER_POLICY: 严禁在磁盘撰写过程性 .md 公文（如 HANDOFF.md / *_AUDIT.md / *_CLOSURE.md），请直接写 SQLite 窄工具！'
        }
      }
    }

    const baseForRel = effectiveSandboxDir || opts.workspaceRoot
    const verifierScratchCanon = (role === 'library_verifier' && sandboxCanon)
      ? resolveCanonicalTarget(path.join(effectiveSandboxDir, 'reviewer_scratch'))
      : ''
    const pathVals = extractPathValues(args)
    for (const pVal of pathVals) {
      if (pVal.split(/[\\/]+/).some((segment) => segment === '..')) {
        return `SANDBOX_VIOLATION: 文件路径不得包含上级目录段 (${pVal})`
      }
      const canon = resolveCanonicalTarget(pVal, baseForRel)
      const isVerifierOwnSandbox = role === 'library_verifier' && Boolean(sandboxCanon) && isInsideRoot(canon, sandboxCanon)
      const isChairOwnSandbox = role === 'conference_chair' && Boolean(sandboxCanon) && isInsideRoot(canon, sandboxCanon)
      const isChiefAllowedExternalRead = role === 'gw_chief'
        && !isWriteTool
        && /(?:library_capsules|snapshots|eval_artifacts|frozen_deliveries)/i.test(pVal)
        && !/(?:greatwall\.db(?:-wal|-shm)?|_hidden_calibrations|blind_sandboxes)/i.test(pVal)
      if (PROTECTED_TOKEN_RE.test(pVal)) {
        const isCalForWorks = role === 'works_engineer' && /_hidden_calibrations/i.test(pVal) && !/greatwall\.db/i.test(pVal)
        const isFinalDeliveryForChief = role === 'gw_chief' && /final_delivery/i.test(pVal) && !/(?:greatwall\.db|_hidden|blind_sandboxes)/i.test(pVal)
        const isDbOrHidden = /(?:greatwall\.db(?:-wal|-shm)?|_hidden_calibrations|blind_sandboxes|frozen_deliveries|GREATWALL_DATA_DIR|GREATWALL_DB_PATH|GREATWALL_PLUGIN_DATA_DIR)/i.test(pVal)
        const isVerifierDbOrHidden = /(?:greatwall\.db(?:-wal|-shm)?|_hidden_calibrations|frozen_deliveries|GREATWALL_DATA_DIR|GREATWALL_DB_PATH|GREATWALL_PLUGIN_DATA_DIR)/i.test(pVal)
        if (!isCalForWorks && !isFinalDeliveryForChief && !isChiefAllowedExternalRead && !(isVerifierOwnSandbox && !isVerifierDbOrHidden) && !(isChairOwnSandbox && !isDbOrHidden)) {
          return `SANDBOX_VIOLATION: 角色 ${role} 严禁访问受保护资产 (${pVal})`
        }
      }
      if (role !== 'works_engineer') {
        for (const prot of protectedCanons) {
          if (isVerifierOwnSandbox || isChairOwnSandbox) continue
          if (role === 'gw_chief' && (prot === finalDeliveryCanon || isChiefAllowedExternalRead)) continue
          if (isInsideRoot(canon, prot)) {
            return `SANDBOX_VIOLATION: 禁止访问受保护外部数据区或隐藏资产 (${pVal})`
          }
        }
      }

      const isPureReadTool = !isWriteTool && !isShellTool && READONLY_FS_TOOL_NAMES.has(name)
      const isPublicOrSpillRead = isPureReadTool && (isAllowedPublicRead(canon) || isAllowedDshSpillRead(canon))
      const isSpillOnlyRead = isPureReadTool && isAllowedDshSpillRead(canon)
      const worktreeInputsCanon = sandboxCanon ? path.join(sandboxCanon, 'inputs') : ''
      const worktreeTraceCanon = sandboxCanon ? path.join(sandboxCanon, '.greatwall_trace') : ''

      if (role === 'gw_chief') {
        // v0.3.3：允许 gw_chief 只读工作区、分支 worktrees/、final_delivery/ 及外置 library_capsules/snapshots/eval_artifacts/frozen_deliveries，铁血屏蔽 DB/_hidden/blind_sandboxes
        if (!isInsideRoot(canon, wsCanon) && !isSpillOnlyRead && !isChiefAllowedExternalRead) {
          return `SANDBOX_VIOLATION: gw_chief 仅限只读访问当前科研工作区 (${opts.workspaceRoot}) 与授权外置科研资产，禁止越界 ${pVal}`
        }
      } else if (role === 'conference_chair') {
        if ((!sandboxCanon || !isInsideRoot(canon, sandboxCanon)) && !isSpillOnlyRead) {
          return `SANDBOX_VIOLATION: conference_chair 仅限在专属只读研讨会沙箱 (${effectiveSandboxDir}) 内只读浏览 inputs/、.greatwall_donors/ 与 .greatwall_library/，禁止越界 ${pVal}`
        }
      } else if (role === 'explorer' || role === 'lineage_companion') {
        if (isWriteTool && worktreeInputsCanon && isInsideRoot(canon, worktreeInputsCanon)) {
          return `SANDBOX_VIOLATION: ${role} 严禁修改只读公开输入挂载目录 (${pVal})`
        }
        if (isWriteTool && worktreeTraceCanon && isInsideRoot(canon, worktreeTraceCanon)) {
          return `SANDBOX_VIOLATION: ${role} 严禁修改只读轨迹抽屉 (${pVal})`
        }
        if ((!sandboxCanon || !isInsideRoot(canon, sandboxCanon)) && !isPublicOrSpillRead) {
          return `SANDBOX_VIOLATION: ${role} 仅限在配对隔离工作树 (${effectiveSandboxDir}) 与公开只读输入区内访问，禁止越界 ${pVal}`
        }
      } else if (role === 'library_verifier') {
        if (isWriteTool) {
          if (!verifierScratchCanon || !isInsideRoot(canon, verifierScratchCanon)) {
            return `SANDBOX_VIOLATION: library_verifier 仅允许在 reviewer_scratch/ 内写入复验脚本，严禁修改 submission/ 或外部文件 (${pVal})`
          }
        } else if ((!sandboxCanon || !isInsideRoot(canon, sandboxCanon)) && !isSpillOnlyRead) {
          return `SANDBOX_VIOLATION: library_verifier 仅限在独立双区盲审沙箱 (${effectiveSandboxDir}) 内跑证，禁止越界 ${pVal}`
        }
      } else if (role === 'works_engineer') {
        if (!isInsideRoot(canon, wsCanon) && !isPublicOrSpillRead) {
          return `SANDBOX_VIOLATION: works_engineer 仅限在实验工作区内访问，禁止越界 ${pVal}`
        }
        if (isWriteTool && isInsideRoot(canon, worktreesCanon)) {
          return `SANDBOX_VIOLATION: works_engineer 严禁修改探索者分支工作树 (${pVal})`
        }
      }
    }

    if (isShellTool) {
      const cmdStr = String(args?.command ?? args?.CommandLine ?? args?.script ?? '')
      const shellErr = evaluateShellCommandGuard(cmdStr, {
        role,
        readonly: isReadonlyNow,
        sandboxCanon,
        workspaceCanon: wsCanon,
        worktreesCanon,
        evaluatorsCanon,
        dshSpillPrefixCanon,
        protectedCanons: role === 'library_verifier'
          ? protectedCanons.filter((p) => !isInsideRoot(sandboxCanon, p))
          : protectedCanons,
      })
      if (shellErr) return shellErr
    }

    return undefined
  }
}

export function installRoleSandboxGuard(agentCtx, opts) {
  const role = String(opts.role || '')
  const checkCall = createSandboxCallEvaluator(opts)

  const reportUnauthorized = (toolName, reason, args) => {
    if (!opts.bridge) return
    void opts.bridge
      .control('control_plane/fact_edge', {
        workspace_root: opts.workspaceRoot,
        source_id: opts.nodeId || opts.sessionId || role,
        target_id: `guard:${toolName}`,
        edge_type: 'USED_TOOL',
        session_id: opts.sessionId,
        metadata: {
          unauthorized: true,
          role,
          reason: String(reason).slice(0, 200),
          args_preview: JSON.stringify(args ?? {}).slice(0, 300),
        },
      })
      .catch(() => {})
  }

  const disposeGuard = agentCtx.tools.guard((exec) => {
    const reason = checkCall(exec)
    if (reason) {
      reportUnauthorized(exec?.name || 'unknown', reason, exec?.arguments)
      return reason
    }
    return undefined
  })

  return () => {
    try { disposeGuard() } catch {}
  }
}
