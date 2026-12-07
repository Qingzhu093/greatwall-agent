/**
 * 伴随助手阶段任务书模板加载器（按需加载 core_python/prompts/companion_*.md 作为 User Message 注入）。
 * 保持伴随 System Prompt（lineage_companion.md）全程固定不变以锁死 95%+ KV Cache。
 * @module dsh-greatwall-v6up/host/companion_prompt_loader
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const DEFAULT_CORE_PYTHON_ROOT = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  '..',
  '..',
  '..',
  'core_python',
)

const _cache = new Map()

function resolvePromptsDir(corePythonRoot = '') {
  const base = corePythonRoot ? path.resolve(corePythonRoot) : DEFAULT_CORE_PYTHON_ROOT
  return path.join(base, 'prompts')
}

/**
 * 渲染伴随任务书模板中的 `{{key}}` 占位符，并剥除内部段落标记 `<!-- END_SECTION: ... -->`。
 */
export function renderCompanionTemplate(text, vars = {}) {
  const src = String(text || '').replace(/<!--\s*END_SECTION:\s*[A-Za-z0-9_]+\s*-->/gi, '')
  const map = vars && typeof vars === 'object' ? vars : {}
  return src.replace(/\{\{([a-zA-Z0-9_]+)\}\}/g, (match, key) => {
    if (Object.prototype.hasOwnProperty.call(map, key) && map[key] !== undefined && map[key] !== null) {
      return String(map[key])
    }
    return match
  }).trim()
}

export function loadCompanionPhaseTemplate(phaseName, corePythonRootOrOpts = '') {
  const isOpts = corePythonRootOrOpts && typeof corePythonRootOrOpts === 'object'
  const corePythonRoot = isOpts ? String(corePythonRootOrOpts.corePythonRoot || '') : String(corePythonRootOrOpts || '')
  const vars = isOpts ? corePythonRootOrOpts.vars : null
  const promptsDir = resolvePromptsDir(corePythonRoot)
  const fileMap = {
    PRE_SPAWN: 'companion_pre_spawn.md',
    REFLECT_37: 'companion_reflect_37.md',
    HANDOFF: 'companion_handoff.md',
    CONFERENCE: 'companion_conference.md',
  }
  const fname = fileMap[String(phaseName || '').toUpperCase()]
  if (!fname) return ''
  const fp = path.join(promptsDir, fname)
  const key = fp.toLowerCase()
  let raw = ''
  if (_cache.has(key)) {
    raw = _cache.get(key)
  } else {
    try {
      if (!fs.existsSync(fp)) return ''
      raw = fs.readFileSync(fp, 'utf8').trim()
      _cache.set(key, raw)
    } catch {
      return ''
    }
  }
  return vars ? renderCompanionTemplate(raw, vars) : raw
}

/**
 * 从 `companion_handoff.md` 按 `<!-- SECTION: MAIN | REVISE | CRASH -->` 精确抽取对应场景片段并按需渲染变量。
 */
export function loadCompanionHandoffSection(sectionName = 'MAIN', corePythonRootOrOpts = '') {
  const isOpts = corePythonRootOrOpts && typeof corePythonRootOrOpts === 'object'
  const corePythonRoot = isOpts ? String(corePythonRootOrOpts.corePythonRoot || '') : String(corePythonRootOrOpts || '')
  const vars = isOpts ? corePythonRootOrOpts.vars : null
  const raw = loadCompanionPhaseTemplate('HANDOFF', corePythonRoot)
  if (!raw) return ''
  const target = String(sectionName || 'MAIN').trim().toUpperCase()
  const markerRe = /<!--\s*SECTION:\s*(MAIN|REVISE|CRASH)\s*-->/gi
  const matches = []
  let m
  while ((m = markerRe.exec(raw)) !== null) {
    matches.push({ name: m[1].toUpperCase(), index: m.index, end: m.index + m[0].length })
  }
  if (!matches.length) return renderCompanionTemplate(raw, vars || {})
  const headerPrefix = raw.slice(0, matches[0].index).trim()
  const hitIdx = matches.findIndex((x) => x.name === target)
  if (hitIdx < 0) return renderCompanionTemplate(raw, vars || {})
  const start = matches[hitIdx].end
  const end = hitIdx + 1 < matches.length ? matches[hitIdx + 1].index : raw.length
  const body = raw.slice(start, end).trim()
  const joined = [headerPrefix, body].filter(Boolean).join('\n\n')
  return renderCompanionTemplate(joined, vars || {})
}
