/**
 * GreatWall Agent 十大角色契约与平台感知原生工具白名单。
 * 权威单一契约源位于 `core_python/mcp_server/tool_registry.py`，由跨层架构测试与 doctor 强制校验 100% 同步。
 * @module dsh-greatwall-v6up/prompts
 */
import fs from 'node:fs'
import path from 'node:path'

const contracts = JSON.parse(fs.readFileSync(new URL('./contracts.generated.json', import.meta.url), 'utf8'))
export const CONTRACTS_SCHEMA_VERSION = contracts.schema_version
export const CANONICAL_ROLES = Object.freeze(contracts.canonical_roles)
export const READONLY_BLOCKED_MCP_TOOLS = Object.freeze(new Set(contracts.readonly_blocked_mcp_tools))
export const LONG_RUNNING_MCP_TOOLS = Object.freeze(new Set(contracts.long_running_mcp_tools))

export const ROLE_EFFORT_MAP = Object.freeze({
  gw_chief: 'medium',
  explorer: 'high',
  library_verifier: 'high',
  library_chronicler: 'high',
  conference_chair: 'high',
  external_surveyor: 'medium',
  lineage_companion: 'medium',
  works_engineer: 'medium',
})

export const ROLE_MCP_TOOLS = Object.freeze(Object.fromEntries(
  Object.entries(contracts.role_mcp_tools).map(([role, tools]) => [role, Object.freeze(tools)]),
))

/** 已封存伴随助手进入研讨会参会态时的只读窄工具子集（物理卸载全部档案写工具，允许分批读帖）。 */
export const SEALED_COMPANION_CONFERENCE_TOOLS = Object.freeze([
  'get_companion_context',
  'pull_lineage',
  'get_library_overview',
  'get_library_entry',
  'read_conference_posts',
  'submit_conference_statement',
])

/** 研讨会主席在 CHAIR_MODERATION / PORTFOLIO_MODERATION 阶段的工具子集（物理卸载 submit_conference_verdict 杜绝提前抢跑）。 */
export const CHAIR_MODERATION_MCP_TOOLS = Object.freeze(
  (ROLE_MCP_TOOLS.conference_chair || []).filter((t) => t !== 'submit_conference_verdict'),
)

/** v0.4.4-alpha.1 双场无主席研讨会：一线封存代表（只读 Fork）窄工具子集。 */
export const POSTER_PARTICIPANT_MCP_TOOLS = Object.freeze([
  'pull_lineage',
  'get_library_overview',
  'get_library_entry',
  'read_conference_posts',
  'submit_conference_statement',
])

/** v0.4.4-alpha.1 双场无主席研讨会：跨界客座理论学者（一等平等无状态席位）窄工具子集。 */
export const POSTER_ADVISOR_MCP_TOOLS = Object.freeze([
  'pull_lineage',
  'get_library_overview',
  'get_library_entry',
  'read_conference_posts',
  'submit_conference_statement',
])

/** v0.4.4-alpha.1 三席算力制衡前两席：独立旁观算力建议官窄工具子集（物理卸载 submit_conference_verdict）。 */
export const PORTFOLIO_ADVISOR_MCP_TOOLS = Object.freeze([
  'get_conference_dossier',
  'read_conference_posts',
  'pull_lineage',
  'get_library_overview',
  'get_library_entry',
  'submit_conference_statement',
])

/** v0.4.4-alpha.1 三席算力制衡第三席：无状态算力终局决策官窄工具子集。 */
export const PORTFOLIO_ADJUDICATOR_MCP_TOOLS = Object.freeze([
  'get_conference_dossier',
  'read_conference_posts',
  'pull_lineage',
  'get_library_overview',
  'get_library_entry',
  'submit_conference_verdict',
])

/** 37% 苏格拉底问诊第 1 拍伴随提问工具子集（物理卸载 record_reflection_and_unlock_pull，杜绝未问先判自问自答）。 */
export const COMPANION_REFLECT_ASK_TOOLS = Object.freeze([
  'get_companion_context',
  'pull_lineage',
  'get_library_overview',
  'get_library_entry',
  'request_literature_survey',
])

/**
 * 阶段白名单（v0.4 纯净契约）：37% 反思问诊 / 62% 夜科学漫游 / 85% HANDOFF_SEAL 清醒交班封存。
 * 触发水位由 core_python/config.json 的 session_context_clock 驱动：
 * context_reflect_hint_pct=0.37 / context_holiday_pct=0.62 / context_handoff_pct=0.85。
 * 严禁在代码内硬编码任何旧 70% 水位。
 */
export const CONTEXT_CLOCK_STAGES = Object.freeze({
  REFLECT: 'REFLECT_37',
  HOLIDAY: 'HOLIDAY_52',
  HANDOFF: 'HANDOFF_SEAL',
  TERMINATED: 'NODE_TERMINATED',
})


export const ALL_MCP_TOOLS = Object.freeze(new Set(Object.values(ROLE_MCP_TOOLS).flat()))
export const ALL_31_MCP_TOOLS = ALL_MCP_TOOLS

export function resolvePlatformShellTool(platform = process.platform) {
  return platform === 'win32' ? 'pwsh' : 'bash'
}

/**
 * 平台感知的 8 角色原生 DSH 工具允许清单：
 * - `explorer` / `works_engineer`: 读写 fs + search + 平台 Shell
 * - `library_verifier`: 只读 submission/ + 受限可写 reviewer_scratch/ + 平台 Shell
 * - `lineage_companion` / `gw_chief` / `conference_chair`: 只读 fs + search（零写、零 Shell）
 * - `external_surveyor`: 仅 web_search / web_fetch（唯一联网，零本地 fs 防院内泄露）
 * - `library_chronicler`: `[]`（物理 0 原生工具；MCP 侧授权 get_chronicler_snapshot 与 publish_topic_survey 等馆藏窄工具）
 */
export function resolvePlatformAllowedTools(role, platform = process.platform) {
  const shell = resolvePlatformShellTool(platform)
  switch (role) {
    case 'explorer':
    case 'works_engineer':
      return ['read', 'write', 'edit', 'read_image', 'glob', 'grep', shell]
    case 'library_verifier':
      return ['read', 'write', 'edit', 'glob', 'grep', shell]
    case 'lineage_companion':
    case 'gw_chief':
    case 'conference_chair':
      return ['read', 'glob', 'grep']
    case 'external_surveyor':
      return ['web_search', 'web_fetch']
    case 'library_chronicler':
    default:
      return []
  }
}

export const ROLE_NATIVE_ALLOW_TOOLS = Object.freeze(
  Object.fromEntries(CANONICAL_ROLES.map((r) => [r, Object.freeze(resolvePlatformAllowedTools(r, process.platform))])),
)

export const ROLE_SHORT_LABELS = Object.freeze({
  gw_chief: '科研总控',
  explorer: '探索',
  lineage_companion: '伴随',
  external_surveyor: '对外采编',
  library_chronicler: '综述终稿官',
  conference_chair: '研讨会主席',
  library_verifier: '图书馆盲审',
  works_engineer: '科研仪器科',
})

export function formatNodeSessionTitle(role, { questionId = '', branchId = '', nodeId = '', suffix = '' } = {}) {
  const base = ROLE_SHORT_LABELS[role] || role
  let head = `[${base}]`
  if (role === 'explorer') {
    const tag = [questionId, '探索'].filter(Boolean).join('-')
    head = `[${tag || base}]`
  } else if (role === 'lineage_companion') {
    const tag = ['伴随', questionId].filter(Boolean).join('-')
    head = `[${tag}]`
  }
  const tail = [nodeId || branchId, suffix].filter(Boolean).join(' ')
  return tail ? `${head} ${tail}` : head
}

/** 触发回合优雅收尾（exec.concludeTurn）的工具集合（与 Python tool_registry.py 同步）。 */
export const TURN_CONCLUDING_TOOLS = Object.freeze(new Set(contracts.turn_concluding_tools))

export function loadCoreRuntimeConfig(corePythonRoot) {
  const cfgPath = path.join(corePythonRoot, 'config.json')
  if (!fs.existsSync(cfgPath)) {
    throw new Error(`找不到核心运行时配置文件: ${cfgPath}`)
  }
  return JSON.parse(fs.readFileSync(cfgPath, 'utf8'))
}

const EXTRA_PROMPT_KEYS = Object.freeze([
  'reviser',
  'library_verifier_s1',
  'library_verifier_s2',
  'conference_participant',
  'conference_advisor',
  'portfolio_advisor',
  'portfolio_adjudicator',
])

export function loadRolePrompts(corePythonRoot) {
  const agentsDir = path.join(corePythonRoot, 'agents')
  /** @type {Record<string, string>} */
  const prompts = {}
  for (const role of [...CANONICAL_ROLES, ...EXTRA_PROMPT_KEYS]) {
    const fp = path.join(agentsDir, `${role}.md`)
    if (fs.existsSync(fp)) {
      prompts[role] = fs.readFileSync(fp, 'utf8')
    }
  }
  return prompts
}
