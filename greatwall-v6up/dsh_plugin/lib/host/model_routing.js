/**
 * GreatWall v0.4.3-alpha.7 多模型异构路由引擎（纯函数 + 跨窗口自适应时钟）。
 *
 * 支持 6 种正交模型分配策略（可在 Parse 0 立项声明，也可运行途中通过 `chief_operate(set_model_routing)` 随时热修改）：
 * 1. `FIXED` / `FIXED_BY_ROLE`：按角色固定指定模型（100% 向后兼容 `role_model_overrides`）；
 * 2. `UNIFORM_RANDOM`：从可用候选池等概率彻底随机抽取；
 * 3. `WEIGHTED_RANDOM`：按权重比例随机抽样（例如 `dsf: 0.65, step5: 0.35`）；
 * 4. `CONDITIONAL_HETEROGENEOUS`：有条件异构随机（结对伴随避开同节点探索者、盲审官避开作者、子代避开父代、同树并发兄弟尽量异构、不同学派分散底模；单模型池时优雅降级）；
 * 5. `PER_FAMILY_STICKY`：按学派固定底模且尽量跨学派异构（适合对比学派×模型交互）；
 * 6. `ROUND_ROBIN`：按历史已分配次数最少优先轮转，确保小样本也严格均衡异构。
 *
 * 面向未来的多物理窗口安全保护：兼容 128k / 200k / 256k / 360k / 1M（如 `dsf`、`step-5`、未来 `codex` / `agy`），
 * 自动为每个会话计算独立 `effectiveContextWindow` 与安全交班水位 `safeHandoffPct`。
 * @module dsh-greatwall-v6up/host/model_routing
 */
import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const ALLOWED_ROUTING_STRATEGIES = Object.freeze([
  'FIXED',
  'FIXED_BY_ROLE',
  'UNIFORM_RANDOM',
  'WEIGHTED_RANDOM',
  'CONDITIONAL_HETEROGENEOUS',
  'PER_FAMILY_STICKY',
  'ROUND_ROBIN',
])

function modelIdentityKey(m) {
  if (!m || typeof m !== 'object') return ''
  const p = String(m.provider || '').trim().toLowerCase()
  const mod = String(m.model || '').trim().toLowerCase()
  return p && mod ? `${p}::${mod}` : ''
}

function normalizePoolEntry(raw) {
  if (!raw || typeof raw !== 'object') return null
  const provider = String(raw.provider || '').trim()
  const model = String(raw.model || '').trim()
  if (!provider || !model) return null
  const id = String(raw.id || `${provider}/${model}`).trim()
  const weight = Number(raw.weight ?? 1)
  const physicalWindow = Number(raw.physical_window ?? raw.physicalWindow ?? 0)
  return {
    id,
    provider,
    model,
    weight: Number.isFinite(weight) && weight >= 0 ? weight : 1,
    physicalWindow: Number.isFinite(physicalWindow) && physicalWindow > 0 ? Math.round(physicalWindow) : 0,
    reasoningEffort: String(raw.reasoning_effort || raw.reasoningEffort || '').trim() || undefined,
    tags: Array.isArray(raw.tags) ? raw.tags.map((t) => String(t).trim()).filter(Boolean) : [],
    enabled: raw.enabled !== false,
  }
}

/** 合并 config.json 默认策略与 DB（Parse 0 / chief_operate 热更新）策略；DB 非空配置优先覆盖。 */
export function mergeRoutingPolicies(configPolicy, dbPolicy) {
  const cfg = configPolicy && typeof configPolicy === 'object' ? configPolicy : {}
  const db = dbPolicy && typeof dbPolicy === 'object' ? dbPolicy : {}
  const hasDbPolicy = Object.keys(db).length > 0
  if (!hasDbPolicy) {
    return {
      enabled: Boolean(cfg.enabled),
      default_strategy: String(cfg.default_strategy || 'FIXED_BY_ROLE').toUpperCase(),
      model_pool: Array.isArray(cfg.model_pool) ? cfg.model_pool : [],
      role_policies: cfg.role_policies && typeof cfg.role_policies === 'object' ? cfg.role_policies : {},
      window_safety: cfg.window_safety && typeof cfg.window_safety === 'object' ? cfg.window_safety : {},
      seed: cfg.seed,
    }
  }
  return {
    enabled: db.enabled !== undefined ? Boolean(db.enabled) : true,
    default_strategy: String(db.default_strategy || cfg.default_strategy || 'FIXED_BY_ROLE').toUpperCase(),
    model_pool: Array.isArray(db.model_pool) && db.model_pool.length > 0
      ? db.model_pool
      : (Array.isArray(cfg.model_pool) ? cfg.model_pool : []),
    role_policies: {
      ...(cfg.role_policies && typeof cfg.role_policies === 'object' ? cfg.role_policies : {}),
      ...(db.role_policies && typeof db.role_policies === 'object' ? db.role_policies : {}),
    },
    window_safety: {
      ...(cfg.window_safety && typeof cfg.window_safety === 'object' ? cfg.window_safety : {}),
      ...(db.window_safety && typeof db.window_safety === 'object' ? db.window_safety : {}),
    },
    seed: db.seed ?? cfg.seed,
  }
}

/** 过滤出当前 Profile 实际已注册且启用的候选模型池。 */
export function filterAvailablePool(rawPool, availableCatalog = null) {
  const normalized = (Array.isArray(rawPool) ? rawPool : [])
    .map(normalizePoolEntry)
    .filter((m) => m && m.enabled)

  if (!Array.isArray(availableCatalog) || availableCatalog.length === 0) {
    return normalized
  }
  const catalogKeys = new Set(
    availableCatalog
      .map((m) => `${String(m?.provider || '').trim().toLowerCase()}::${String(m?.id || m?.model || '').trim().toLowerCase()}`)
      .filter((k) => !k.startsWith('::') && !k.endsWith('::')),
  )
  const catalogModelOnly = new Set(
    availableCatalog
      .map((m) => String(m?.id || m?.model || '').trim().toLowerCase())
      .filter(Boolean),
  )
  return normalized.filter((entry) => {
    const key = modelIdentityKey(entry)
    return catalogKeys.has(key) || (catalogKeys.size === 0 && catalogModelOnly.has(entry.model.toLowerCase()))
  })
}

function defaultRandomFloat(seedKey = '') {
  if (seedKey) {
    const digest = crypto.createHash('sha256').update(String(seedKey)).digest()
    const num = digest.readUInt32BE(0)
    return num / 0x100000000
  }
  const buf = crypto.randomBytes(4)
  return buf.readUInt32BE(0) / 0x100000000
}

function pickWeighted(candidates, weightsMap, rngFn) {
  if (!candidates.length) return null
  if (candidates.length === 1) return candidates[0]
  const weights = candidates.map((c) => {
    const wOverride = weightsMap && Object.prototype.hasOwnProperty.call(weightsMap, c.id)
      ? Number(weightsMap[c.id])
      : c.weight
    return Number.isFinite(wOverride) && wOverride > 0 ? wOverride : 0
  })
  const total = weights.reduce((a, b) => a + b, 0)
  if (total <= 0) {
    const idx = Math.min(candidates.length - 1, Math.floor(rngFn() * candidates.length))
    return candidates[idx]
  }
  let r = rngFn() * total
  for (let i = 0; i < candidates.length; i++) {
    r -= weights[i]
    if (r <= 0) return candidates[i]
  }
  return candidates[candidates.length - 1]
}

function collectAvoidKeys(role, conditions, routingContext, policy = null) {
  const avoid = new Set()
  const cond = conditions && typeof conditions === 'object' ? conditions : {}
  const ctx = routingContext && typeof routingContext === 'object' ? routingContext : {}
  const compCond = policy?.role_policies?.lineage_companion?.conditions || {}
  const expCond = policy?.role_policies?.explorer?.conditions || {}
  const pairAntiHomophily = Boolean(
    cond.anti_homophily_with_explorer ||
    cond.anti_homophily_with_companion ||
    cond.anti_homophily_with_pair ||
    compCond.anti_homophily_with_explorer ||
    compCond.anti_homophily_with_pair ||
    expCond.anti_homophily_with_companion ||
    expCond.anti_homophily_with_pair
  )

  // 1. 结对反同构（双向对称，兼容伴随 PRE_SPAWN 先于探索者出生的真实时序）
  if (pairAntiHomophily && role === 'lineage_companion') {
    const k = modelIdentityKey(ctx.node_explorer_model || ctx.nodeExplorerModel)
    if (k) avoid.add(k)
  }
  if (pairAntiHomophily && role === 'explorer') {
    const k = modelIdentityKey(ctx.node_companion_model || ctx.nodeCompanionModel)
    if (k) avoid.add(k)
  }
  // 2. 异模交叉盲审：审稿官避开作者节点所用模型
  if (cond.avoid_author_model && role === 'library_verifier') {
    const k = modelIdentityKey(ctx.review_author_model || ctx.reviewAuthorModel)
    if (k) avoid.add(k)
  }
  // 3. 跨代换脑子：子代探索者避开父代探索者所用模型
  if (cond.avoid_parent_model && role === 'explorer') {
    const k = modelIdentityKey(ctx.parent_explorer_model || ctx.parentExplorerModel)
    if (k) avoid.add(k)
  }
  // 4. 同树并发异构：避开当前同树在跑兄弟的模型
  if (cond.avoid_active_family_siblings && role === 'explorer') {
    const sibs = ctx.active_sibling_models || ctx.activeSiblingModels || []
    for (const sm of Array.isArray(sibs) ? sibs : []) {
      const k = modelIdentityKey(sm)
      if (k) avoid.add(k)
    }
  }
  // 5. 学派级异质性：避开本题其他学派树的主底模
  if (cond.avoid_other_families_primary) {
    const ownFam = String(ctx.family_id || ctx.familyId || '').trim()
    const famMap = ctx.family_primary_models || ctx.familyPrimaryModels || {}
    for (const [fid, fm] of Object.entries(famMap)) {
      if (ownFam && fid === ownFam) continue
      const k = modelIdentityKey(fm)
      if (k) avoid.add(k)
    }
  }
  return avoid
}

/**
 * 为跨物理窗口模型（128k / 200k / 256k / 360k / 1M）计算单会话安全有效窗口与交班水位。
 */
export function computeSafeWindowClock({
  modelPhysicalWindow = 0,
  defaultCapTokens = 360_000,
  cfgHandoffPct = 0.85,
  minHandoffReserveTokens = 16_000,
} = {}) {
  const cap = Math.max(32_000, Number(defaultCapTokens || 360_000))
  const phys = Number(modelPhysicalWindow || 0)
  const effectiveContextWindow = Number.isFinite(phys) && phys > 0 ? Math.min(cap, Math.round(phys)) : cap
  const reserve = Math.max(4_000, Number(minHandoffReserveTokens || 16_000))
  const maxSafePct = Math.max(0.55, Math.min(0.95, 1 - reserve / Math.max(effectiveContextWindow, reserve * 2)))
  const baseHandoff = Number.isFinite(Number(cfgHandoffPct)) && Number(cfgHandoffPct) > 0 && Number(cfgHandoffPct) < 1
    ? Number(cfgHandoffPct)
    : 0.85
  const safeHandoffPct = Number(Math.min(baseHandoff, maxSafePct).toFixed(4))
  return {
    effectiveContextWindow,
    safeHandoffPct,
  }
}

/**
 * 核心多模型异构路由决策器（纯函数，无副作用，便于单测）。
 *
 * @param {object} params
 * @param {string} params.role 规范角色名
 * @param {object} params.policy 已合并的路由策略
 * @param {object} [params.routingContext] DB 返回的父代/兄弟/作者/学派上下文
 * @param {Array<object>|null} [params.availableCatalog] 当前 Profile 可用模型目录（null 表示跳过目录过滤）
 * @param {Record<string, number>} [params.usageCountsByModelId] ROUND_ROBIN 历史使用次数统计
 * @param {number} [params.runtimeDefaultWindow=360000]
 * @param {number} [params.cfgHandoffPct=0.85]
 * @param {() => number} [params.rng] 可注入随机数生成器（单测确定性校验用）
 */
export function resolveSessionModelRoute({
  role,
  policy,
  routingContext = {},
  availableCatalog = null,
  usageCountsByModelId = {},
  runtimeDefaultWindow = 360_000,
  cfgHandoffPct = 0.85,
  rng = null,
} = {}) {
  if (!policy || !policy.enabled) return null

  const availablePool = filterAvailablePool(policy.model_pool, availableCatalog)
  if (availablePool.length === 0) return null

  const roleCfg = (policy.role_policies && policy.role_policies[role]) || {}
  const strategy = String(roleCfg.strategy || policy.default_strategy || 'FIXED_BY_ROLE').trim().toUpperCase()
  const byId = new Map(availablePool.map((m) => [m.id, m]))

  // 1. 先按 roleCfg.pool_ids 与 required_tags 筛选该角色的合法候选池
  let candidates = availablePool
  if (Array.isArray(roleCfg.pool_ids) && roleCfg.pool_ids.length > 0) {
    const idSet = new Set(roleCfg.pool_ids)
    const filtered = availablePool.filter((m) => idSet.has(m.id))
    if (filtered.length > 0) candidates = filtered
  }
  if (Array.isArray(roleCfg.required_tags) && roleCfg.required_tags.length > 0) {
    const filtered = candidates.filter((m) => roleCfg.required_tags.every((t) => m.tags.includes(t)))
    if (filtered.length > 0) candidates = filtered
  }

  const randFn = typeof rng === 'function'
    ? rng
    : () => defaultRandomFloat(policy.seed ? `${policy.seed}:${role}:${routingContext?.node_id || ''}:${Math.random()}` : '')

  let picked = null
  let routingReason = `strategy:${strategy}`

  if (strategy === 'FIXED' || strategy === 'FIXED_BY_ROLE') {
    if (roleCfg.model_id && byId.has(roleCfg.model_id)) {
      picked = byId.get(roleCfg.model_id)
      routingReason = `fixed:model_id=${picked.id}`
    } else if (roleCfg.provider && roleCfg.model) {
      const targetKey = modelIdentityKey(roleCfg)
      picked = availablePool.find((m) => modelIdentityKey(m) === targetKey) || normalizePoolEntry(roleCfg)
      routingReason = `fixed:provider_model=${picked?.provider}/${picked?.model}`
    } else {
      // 未配置该角色的固定项时，交回外层 role_model_overrides / defaultAgentOptions 兼容链路
      return null
    }
  } else if (strategy === 'UNIFORM_RANDOM') {
    const avoidKeys = collectAvoidKeys(role, roleCfg.conditions, routingContext, policy)
    const preferred = avoidKeys.size > 0 ? candidates.filter((m) => !avoidKeys.has(modelIdentityKey(m))) : candidates
    const effectiveSet = preferred.length > 0 ? preferred : candidates
    const idx = Math.min(effectiveSet.length - 1, Math.floor(randFn() * effectiveSet.length))
    picked = effectiveSet[idx]
    routingReason = preferred.length > 0 && avoidKeys.size > 0
      ? `uniform_random+hetero(avoided=${avoidKeys.size},pool=${effectiveSet.length}/${candidates.length})`
      : `uniform_random(pool=${candidates.length})`
  } else if (strategy === 'WEIGHTED_RANDOM') {
    // 若同时附带可选软条件（如 avoid_active_family_siblings / pair 反同构），优先在异构子池中按权重抽样，空则优雅降级
    const avoidKeys = collectAvoidKeys(role, roleCfg.conditions, routingContext, policy)
    const preferred = avoidKeys.size > 0 ? candidates.filter((m) => !avoidKeys.has(modelIdentityKey(m))) : candidates
    const effectiveSet = preferred.length > 0 ? preferred : candidates
    picked = pickWeighted(effectiveSet, roleCfg.weights, randFn)
    routingReason = preferred.length > 0 && avoidKeys.size > 0
      ? `weighted_random+hetero(pool=${effectiveSet.length}/${candidates.length})`
      : `weighted_random(pool=${candidates.length})`
  } else if (strategy === 'CONDITIONAL_HETEROGENEOUS') {
    const avoidKeys = collectAvoidKeys(role, roleCfg.conditions, routingContext, policy)
    const heteroCandidates = avoidKeys.size > 0
      ? candidates.filter((m) => !avoidKeys.has(modelIdentityKey(m)))
      : candidates
    const effectiveSet = heteroCandidates.length > 0 ? heteroCandidates : candidates
    picked = pickWeighted(effectiveSet, roleCfg.weights, randFn)
    routingReason = heteroCandidates.length > 0 && avoidKeys.size > 0
      ? `conditional_hetero(avoided=${avoidKeys.size},pool=${effectiveSet.length})`
      : `conditional_hetero_fallback(pool=${candidates.length})`
  } else if (strategy === 'PER_FAMILY_STICKY') {
    const famId = String(routingContext?.family_id || routingContext?.familyId || '').trim()
    const famMap = routingContext?.family_primary_models || routingContext?.familyPrimaryModels || {}
    const existingFamModel = famId && famMap[famId] ? famMap[famId] : null
    if (existingFamModel) {
      const exKey = modelIdentityKey(existingFamModel)
      const matched = candidates.find((m) => modelIdentityKey(m) === exKey)
      if (matched) {
        picked = matched
        routingReason = `per_family_sticky:reuse(${famId})`
      }
    }
    if (!picked) {
      const usedByOtherFams = new Set(
        Object.entries(famMap)
          .filter(([fid]) => !famId || fid !== famId)
          .map(([, fm]) => modelIdentityKey(fm))
          .filter(Boolean),
      )
      const unused = candidates.filter((m) => !usedByOtherFams.has(modelIdentityKey(m)))
      const effectiveSet = unused.length > 0 ? unused : candidates
      picked = pickWeighted(effectiveSet, roleCfg.weights, randFn)
      routingReason = unused.length > 0
        ? `per_family_sticky:new_distinct(${famId || 'global'})`
        : `per_family_sticky:balanced(${famId || 'global'})`
    }
  } else if (strategy === 'ROUND_ROBIN') {
    const counts = usageCountsByModelId && typeof usageCountsByModelId === 'object' ? usageCountsByModelId : {}
    let minCnt = Infinity
    for (const c of candidates) {
      const cnt = Number(counts[c.id] || 0)
      if (cnt < minCnt) minCnt = cnt
    }
    const tied = candidates.filter((c) => Number(counts[c.id] || 0) === minCnt)
    const idx = Math.min(tied.length - 1, Math.floor(randFn() * tied.length))
    picked = tied[idx]
    routingReason = `round_robin(min_count=${minCnt})`
  }

  if (!picked) return null

  const ws = policy.window_safety || {}
  const policyCap = Number(ws.default_cap_tokens || 0)
  const runtimeCap = Number(runtimeDefaultWindow || 0)
  const effectiveCap = policyCap > 0 && runtimeCap > 0
    ? Math.min(policyCap, runtimeCap)
    : (runtimeCap > 0 ? runtimeCap : (policyCap > 0 ? policyCap : 360_000))
  const clock = computeSafeWindowClock({
    modelPhysicalWindow: picked.physicalWindow,
    defaultCapTokens: effectiveCap,
    cfgHandoffPct,
    minHandoffReserveTokens: ws.min_handoff_reserve_tokens || 16_000,
  })

  return {
    modelId: picked.id,
    provider: picked.provider,
    model: picked.model,
    reasoningEffort: roleCfg.reasoning_effort || picked.reasoningEffort || undefined,
    physicalWindow: picked.physicalWindow || null,
    effectiveContextWindow: clock.effectiveContextWindow,
    safeHandoffPct: clock.safeHandoffPct,
    strategy,
    routingReason,
  }
}

function loadCoreConfigJsonSafe() {
  try {
    const cfgPath = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'core_python', 'config.json')
    if (!fs.existsSync(cfgPath)) return null
    return JSON.parse(fs.readFileSync(cfgPath, 'utf8'))
  } catch {
    return null
  }
}

/**
 * 宿主级会话模型与有效窗口解析入口（确定性 resume 锁定 -> 异构路由引擎 -> legacy role_model_overrides 回退）。
 */
export async function resolveHostSessionModelAndWindow(host, {
  role,
  sessionId = '',
  nodeId = '',
  reviewId = '',
  questionId = '',
  preferResume = false,
} = {}) {
  const knownSess = sessionId ? host?.telemetry?.state?.sessions?.[sessionId] : null
  if (preferResume && knownSess?.assignedModel?.provider && knownSess?.assignedModel?.model) {
    const prevReason = String(knownSess.assignedModel.routingReason || 'persisted')
    return {
      ...knownSess.assignedModel,
      routingReason: prevReason.startsWith('resume_locked:') ? prevReason : `resume_locked:${prevReason}`,
    }
  }

  try {
    const parsed = loadCoreConfigJsonSafe() || {}
    const cfgRouting = parsed?.orchestration_and_eval?.model_routing || null
    const cfgHandoffPct = Number(parsed?.session_context_clock?.context_handoff_pct || 0.85)
    let dbRoutingCtx = {}
    if (typeof host?.bridge?.control === 'function') {
      const res = await host.bridge.control('control_plane/get_model_routing_context', {
        workspace_root: host.workspaceRoot,
        node_id: nodeId || '',
        review_id: reviewId || '',
        question_id: questionId || '',
      }).catch(() => null)
      if (res?.ok && res?.data && typeof res.data === 'object') {
        dbRoutingCtx = res.data
      }
    }
    const mergedPolicy = mergeRoutingPolicies(cfgRouting, dbRoutingCtx.policy || {})
    if (mergedPolicy.enabled) {
      const llmSvc = typeof host?.ctx?.get === 'function' ? host.ctx.get('llm') : host?.ctx?.llm
      const catalog = typeof llmSvc?.listModels === 'function'
        ? await llmSvc.listModels().catch(() => null)
        : null
      const usageCounts = {}
      const allSess = host?.telemetry?.state?.sessions || {}
      for (const s of Object.values(allSess)) {
        const mid = s?.assignedModel?.modelId
        if (mid && s?.role === role) usageCounts[mid] = (usageCounts[mid] || 0) + 1
      }
      const routed = resolveSessionModelRoute({
        role,
        policy: mergedPolicy,
        routingContext: { ...dbRoutingCtx, node_id: nodeId },
        availableCatalog: Array.isArray(catalog) && catalog.length > 0 ? catalog : null,
        usageCountsByModelId: usageCounts,
        runtimeDefaultWindow: host?.effectiveContextWindow || 360_000,
        cfgHandoffPct,
      })
      if (routed) {
        host?.telemetry?.recordEvent?.('model_routed_heterogeneous', {
          sessionId,
          role,
          nodeId,
          reviewId,
          modelId: routed.modelId,
          provider: routed.provider,
          model: routed.model,
          strategy: routed.strategy,
          routingReason: routed.routingReason,
          effectiveContextWindow: routed.effectiveContextWindow,
        })
        return routed
      }
    }
  } catch {}

  const legacy = await host?._resolveRoleModelOverride?.(role)
  if (legacy) {
    return {
      modelId: `${legacy.provider}/${legacy.model}`,
      provider: legacy.provider,
      model: legacy.model,
      ...(legacy.reasoningEffort ? { reasoningEffort: legacy.reasoningEffort } : {}),
      effectiveContextWindow: host?.effectiveContextWindow,
      routingReason: 'legacy_role_model_override',
    }
  }
  return null
}
