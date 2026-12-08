/**
 * GreatWall v0.4.3-alpha.7 专项回归测试：
 * 1. 62% 双拍脱锚绿洲（Turn 1 HOLIDAY_BUFFER 物理不解锁 submit_holiday_bet -> Turn 2 HOLIDAY_52 动态解锁）；
 * 2. 85% HANDOFF_SEAL 优先级高于 62% 夜科学 + 主线双拍传灯仪式（Turn 1 终生自省 -> Turn 2 导师落墨）；
 * 3. NO_MD_DOSSIER_POLICY 精准放行复合命令中纯只读 Get-Content foo_AUDIT.md，同时严拦重定向写过程性 .md；
 * 4. 研讨会热注入 human_agenda_md 置顶横幅高亮；
 * 5. 多模型异构路由引擎 6 种正交策略（FIXED / UNIFORM_RANDOM / WEIGHTED_RANDOM / CONDITIONAL_HETEROGENEOUS 反同构 / PER_FAMILY_STICKY / ROUND_ROBIN）与跨物理窗口安全自适应（128k codex / 256k step5 / 1M dsf）。
 */
import assert from 'node:assert/strict'
import test from 'node:test'

import { measureSessionContextPct } from '../lib/clock_and_turn_gap.js'
import { normalizeInitParse0Payload } from '../lib/control_service.js'
import { runContextHoliday } from '../lib/host/context_holiday.js'
import { computeSafeWindowClock, resolveSessionModelRoute } from '../lib/host/model_routing.js'
import { GovernanceItemCircuitBreaker } from '../lib/orchestrator/circuit_breaker.js'
import { WaveConferenceRunner } from '../lib/orchestrator/wave_conference_runner.js'
import { drainPendingAdvisorNotes } from '../lib/pair_lifecycle.js'
import { evaluateShellCommandGuard } from '../lib/read_isolated_sandbox.js'

test('alpha.7-1: 62% 夜科学物理双拍隔离（Turn 1 HOLIDAY_BUFFER 禁交表 -> Turn 2 HOLIDAY_52 解锁）', async () => {
  const phaseTransitions = []
  const sentPrompts = []
  let turnsDone = 0
  const port = {
    workspaceRoot: 'D:/fake/ws',
    setSessionReadonly(_sid, flag, phase) {
      phaseTransitions.push({ flag, phase })
    },
    async control(method, params) {
      if (method === 'control_plane/begin_context_holiday') {
        return { ok: true, data: { holiday_completed: false, turns_completed: 0, prompt: '【汉明之问】测试启发卡' } }
      }
      if (method === 'control_plane/advance_context_holiday') {
        turnsDone = params.completed_turn
        return { ok: true, data: { holiday_completed: turnsDone >= 2, turns_completed: turnsDone } }
      }
      return { ok: true, data: {} }
    },
    async continueAliveAgent(_sid, prompt) {
      sentPrompts.push(prompt)
      return { isAbnormalEnd: false, lastAssistantText: `reply_${sentPrompts.length}` }
    },
  }

  await runContextHoliday(port, 'node_q1_h1', 'gw-exp-node_q1_h1', 0.62, null)
  assert.equal(sentPrompts.length, 2)
  assert.ok(sentPrompts[0].includes('第一拍：彻底放空与脱锚漫游'))
  assert.ok(!sentPrompts[0].includes('距 85.0%'), 'Turn 1 绝不可再出现 85% 倒计时催命')
  assert.ok(sentPrompts[1].includes('第二拍：机制翻译与赌注结晶'))
  const readonlyPhases = phaseTransitions.filter((x) => x.flag).map((x) => x.phase)
  assert.equal(readonlyPhases[0], 'HOLIDAY_BUFFER')
  assert.ok(readonlyPhases.includes('HOLIDAY_52'))
  assert.equal(phaseTransitions.at(-1)?.flag, false)
})

test('alpha.7-2: NO_MD_DOSSIER_POLICY 精准放行纯只读复合命令，严拦直接写过程性 .md', () => {
  const opts = {
    role: 'explorer',
    readonly: false,
    sandboxCanon: 'd:\\fake\\wt',
    protectedCanons: [],
  }
  // 复合命令：前半段写 .txt，后半段纯只读 Get-Content foo_AUDIT.md -> 必须放行！
  const okCmd = evaluateShellCommandGuard('python run.py > runs/out.txt; Get-Content docs/foo_AUDIT.md', opts)
  assert.equal(okCmd, null, '纯只读 Get-Content foo_AUDIT.md 不得被误杀')

  // 真正重定向写过程性 .md -> 必须拦截！
  const bad1 = evaluateShellCommandGuard('echo "# hi" > HANDOFF_REPORT.md', opts)
  assert.match(String(bad1 || ''), /NO_MD_DOSSIER_POLICY/)

  const bad2 = evaluateShellCommandGuard('Set-Content -Path ./Q1_AUDIT.md -Value "test"', opts)
  assert.match(String(bad2 || ''), /NO_MD_DOSSIER_POLICY/)
})

test('alpha.7-3: 研讨会中途热注入 human_agenda_md 下一轮置顶醒目横幅', async () => {
  let capturedPrompt = ''
  const runner = new WaveConferenceRunner({
    workspaceRoot: 'D:/fake/ws',
    async control(method) {
      if (method === 'control_plane/refresh_conference_snapshot') {
        return {
          ok: true,
          data: {
            agenda: { academic_agenda: ['默认议题1'], human_agenda_md: '人类紧急追问：请验证方案 B 的边界退化！' },
            human_agenda_md: '人类紧急追问：请验证方案 B 的边界退化！',
            live_summary: { core_l3_count: 1, core_l3_ids: ['L3-001'], l2_count: 0, in_flight_stage2_core: 0, families: [] },
          },
        }
      }
      return { ok: true, data: {} }
    },
    async resumeOrSpawnAgent(opts) {
      capturedPrompt = opts.prompt
      return { isAbnormalEnd: false }
    },
  })

  await runner.advanceConference({
    conference_id: 'wc_q1_w2',
    question_id: 'Q1',
    wave_no: 2,
    status: 'FREE_DISCUSSION',
    participant_nodes_json: JSON.stringify([{ node_id: 'n1', branch_id: 'b1', family_id: 'fam_a' }]),
    agenda_json: JSON.stringify({ academic_agenda: ['默认议题1'] }),
    board_state_json: JSON.stringify({ current_round_no: 2, section_round: 2, posts: [] }),
  })
  assert.ok(capturedPrompt.includes('人类研究者 / 总控特别议题'))
  assert.ok(capturedPrompt.includes('人类紧急追问：请验证方案 B 的边界退化！'))
})

test('alpha.7-4: 多模型异构路由 6 种正交策略 + 反同构伴随/异模盲审 + 跨窗口自适应时钟', () => {
  const pool = [
    { id: 'dsf', provider: 'deepseek-thesis', model: 'deepseek-v4.1-flash', physical_window: 1_000_000, weight: 0.7, tags: ['fast'] },
    { id: 'step5', provider: 'stepfun-thesis', model: 'step-5', physical_window: 256_000, weight: 0.3, tags: ['reasoning'] },
    { id: 'codex', provider: 'openai', model: 'codex-mini', physical_window: 128_000, weight: 0.2, tags: ['code'] },
  ]

  // 1) WEIGHTED_RANDOM 按比例抽样（rng=0.1 -> dsf, rng=0.85 -> step5）
  const pWeighted = {
    enabled: true,
    default_strategy: 'WEIGHTED_RANDOM',
    model_pool: pool.slice(0, 2),
    role_policies: { explorer: { strategy: 'WEIGHTED_RANDOM', weights: { dsf: 0.7, step5: 0.3 } } },
  }
  const r1 = resolveSessionModelRoute({ role: 'explorer', policy: pWeighted, rng: () => 0.1 })
  const r2 = resolveSessionModelRoute({ role: 'explorer', policy: pWeighted, rng: () => 0.85 })
  assert.equal(r1.modelId, 'dsf')
  assert.equal(r1.effectiveContextWindow, 360_000)
  assert.equal(r2.modelId, 'step5')
  assert.equal(r2.effectiveContextWindow, 256_000)

  // 2) CONDITIONAL_HETEROGENEOUS：伴随自动避开同节点探索者所用模型（反同构）
  const pAntiHom = {
    enabled: true,
    model_pool: pool.slice(0, 2),
    role_policies: {
      lineage_companion: { strategy: 'CONDITIONAL_HETEROGENEOUS', conditions: { anti_homophily_with_explorer: true } },
      library_verifier: { strategy: 'CONDITIONAL_HETEROGENEOUS', conditions: { avoid_author_model: true } },
    },
  }
  const compPick = resolveSessionModelRoute({
    role: 'lineage_companion',
    policy: pAntiHom,
    routingContext: { node_explorer_model: { provider: 'deepseek-thesis', model: 'deepseek-v4.1-flash' } },
    rng: () => 0.0,
  })
  assert.equal(compPick.modelId, 'step5', '探索者用 dsf 时，反同构伴随必须选 step5')

  const verPick = resolveSessionModelRoute({
    role: 'library_verifier',
    policy: pAntiHom,
    routingContext: { review_author_model: { provider: 'stepfun-thesis', model: 'step-5' } },
    rng: () => 0.0,
  })
  assert.equal(verPick.modelId, 'dsf', '作者用 step5 时，异模盲审官必须选 dsf')

  // 3) 单模型池下反同构优雅降级（绝不崩溃或返回 null）
  const fallbackPick = resolveSessionModelRoute({
    role: 'lineage_companion',
    policy: { ...pAntiHom, model_pool: [pool[0]] },
    routingContext: { node_explorer_model: { provider: 'deepseek-thesis', model: 'deepseek-v4.1-flash' } },
  })
  assert.equal(fallbackPick.modelId, 'dsf')

  // 4) PER_FAMILY_STICKY：同树复用，新树选不同底模
  const pSticky = {
    enabled: true,
    model_pool: pool.slice(0, 2),
    role_policies: { explorer: { strategy: 'PER_FAMILY_STICKY' } },
  }
  const famA = resolveSessionModelRoute({
    role: 'explorer',
    policy: pSticky,
    routingContext: {
      family_id: 'fam_a',
      family_primary_models: { fam_a: { provider: 'deepseek-thesis', model: 'deepseek-v4.1-flash' } },
    },
  })
  const famB = resolveSessionModelRoute({
    role: 'explorer',
    policy: pSticky,
    routingContext: {
      family_id: 'fam_b',
      family_primary_models: { fam_a: { provider: 'deepseek-thesis', model: 'deepseek-v4.1-flash' } },
    },
  })
  assert.equal(famA.modelId, 'dsf')
  assert.equal(famB.modelId, 'step5')

  // 5) ROUND_ROBIN：自动挑选已用次数最少的模型
  const pRR = { enabled: true, model_pool: pool, role_policies: { explorer: { strategy: 'ROUND_ROBIN' } } }
  const rrPick = resolveSessionModelRoute({
    role: 'explorer',
    policy: pRR,
    usageCountsByModelId: { dsf: 3, step5: 2, codex: 1 },
  })
  assert.equal(rrPick.modelId, 'codex')
  assert.equal(rrPick.effectiveContextWindow, 128_000)

  // 6) 小窗口模型（如 64k）自动收紧 safeHandoffPct 保留至少 16k 交班缓冲
  const tinyClock = computeSafeWindowClock({ modelPhysicalWindow: 64_000, cfgHandoffPct: 0.85, minHandoffReserveTokens: 16_000 })
  assert.equal(tinyClock.effectiveContextWindow, 64_000)
  assert.equal(tinyClock.safeHandoffPct, 0.75)

  // 7) Parse 0 normalizeInitParse0Payload 完整透传 model_routing_policy / model_routing
  const normA = normalizeInitParse0Payload({
    goal_and_completion_md: 'demo',
    subquestions: ['Q1'],
    model_routing_policy: { enabled: true, default_strategy: 'UNIFORM_RANDOM', model_pool: pool.slice(0, 2) },
  })
  assert.equal(normA.modelRoutingPolicy?.default_strategy, 'UNIFORM_RANDOM')
  const normB = normalizeInitParse0Payload({
    goal_and_completion_md: 'demo',
    subquestions: ['Q1'],
    model_routing: { enabled: true, default_strategy: 'ROUND_ROBIN', model_pool: pool.slice(0, 2) },
  })
  assert.equal(normB.modelRoutingPolicy?.default_strategy, 'ROUND_ROBIN')

  // 8) 双向结对反同构（伴随 PRE_SPAWN 先出生选 step5，探索者 UNIFORM_RANDOM 出生自动避开 step5 选 dsf）+ runtimeDefaultWindow 夹紧
  const pBiPair = {
    enabled: true,
    model_pool: pool.slice(0, 2),
    window_safety: { default_cap_tokens: 360_000, min_handoff_reserve_tokens: 8_000 },
    role_policies: {
      explorer: { strategy: 'UNIFORM_RANDOM', pool_ids: ['dsf', 'step5'] },
      lineage_companion: { strategy: 'CONDITIONAL_HETEROGENEOUS', pool_ids: ['dsf', 'step5'], conditions: { anti_homophily_with_explorer: true } },
    },
  }
  const expPick = resolveSessionModelRoute({
    role: 'explorer',
    policy: pBiPair,
    routingContext: { node_companion_model: { provider: 'stepfun-thesis', model: 'step-5' } },
    runtimeDefaultWindow: 48_000,
    rng: () => 0.99,
  })
  assert.equal(expPick.modelId, 'dsf')
  assert.equal(expPick.effectiveContextWindow, 48_000)
})

test('alpha.7-6: GovernanceItemCircuitBreaker 同指纹指数退避、次数封顶防死循环与指纹变化自动复位', () => {
  const cb = new GovernanceItemCircuitBreaker(1, 1000, { maxTripsPerFingerprint: 3, maxCooldownMs: 8000 })
  const key = 'review:rev_stuck'
  const origNow = Date.now
  let fakeNow = 10_000
  Date.now = () => fakeNow
  try {
    // Trip 1 (cooldown = 1000ms)
    cb.evaluateBatch([{ key, beforeFp: 'fp_v1' }], new Map([[key, 'fp_v1']]))
    assert.equal(cb.isBroken(key, 'fp_v1'), true)
    fakeNow += 999
    assert.equal(cb.isBroken(key, 'fp_v1'), true)
    fakeNow += 1
    assert.equal(cb.isBroken(key, 'fp_v1'), false, '第 1 次退避 1s 到期应半开试探')

    // Trip 2 (cooldown = 2000ms)
    cb.evaluateBatch([{ key, beforeFp: 'fp_v1' }], new Map([[key, 'fp_v1']]))
    assert.equal(cb.isBroken(key, 'fp_v1'), true)
    fakeNow += 1500
    assert.equal(cb.isBroken(key, 'fp_v1'), true, '第 2 次退避应翻倍至 2s')
    fakeNow += 500
    assert.equal(cb.isBroken(key, 'fp_v1'), false)

    // Trip 3 (达到 maxTripsPerFingerprint=3，同指纹不再无上限复活)
    cb.evaluateBatch([{ key, beforeFp: 'fp_v1' }], new Map([[key, 'fp_v1']]))
    assert.equal(cb.isBroken(key, 'fp_v1'), true)
    fakeNow += 1_000_000
    assert.equal(cb.isBroken(key, 'fp_v1'), true, '达到同指纹封顶次数后应保持熔断不再刷屏')
    assert.equal(cb.getBrokenItems()[0]?.permanentlyTripped, true)

    // 外部状态指纹一旦变化立刻清零彻底复位
    assert.equal(cb.isBroken(key, 'fp_v2_fixed'), false)
    assert.equal(cb.getBrokenItems().length, 0)
  } finally {
    Date.now = origNow
  }
})

test('alpha.7-7: measureSessionContextPct 严格遵循 Cordis ctx.get("sessions") 代理，不触发裸属性异常', async () => {
  const fakeSessions = new Map([
    [
      'gw-comp-test',
      {
        snapshotEvents: () => [{ data: { projectedTokens: 288_000, contextWindow: 360_000 } }],
      },
    ],
  ])
  const strictCordisCtx = new Proxy(
    {
      get(name) {
        if (name === 'sessions') return fakeSessions
        return undefined
      },
    },
    {
      get(target, prop) {
        if (prop === 'sessions') throw new Error('cannot get property "sessions" without inject')
        return target[prop]
      },
    },
  )
  const pct = await measureSessionContextPct(strictCordisCtx, null, 'gw-comp-test', 360_000)
  assert.ok(Math.abs(pct - 0.8) < 1e-6, `期望读到 80% 占用，实得 ${pct}`)
})

test('alpha.7-8: drainPendingAdvisorNotes 实时拉取人类导师便签与祖先失效预警并逐条 ack 核销', async () => {
  let stored = [
    { id: 'n_sota', message: '全力下压打造 SOTA 算法' },
    { id: 'anc_inv_1', note_md: '祖先假设已被证伪' },
  ]
  const acked = []
  const fakeBridge = {
    async control(method, params) {
      if (method === 'control_plane/operator_notes') return { ok: true, data: { notes: [...stored] } }
      if (method === 'control_plane/operator_ack_note') {
        acked.push(params.note.id)
        stored = stored.filter((x) => x.id !== params.note.id)
        return { ok: true, data: { notes: [...stored] } }
      }
      return { ok: true, data: {} }
    },
  }
  const first = await drainPendingAdvisorNotes(fakeBridge, 'D:/ws', 'node_q3_demo')
  assert.ok(first.includes('全力下压打造 SOTA 算法') && first.includes('祖先假设已被证伪'))
  assert.deepEqual(acked, ['n_sota', 'anc_inv_1'])
  const second = await drainPendingAdvisorNotes(fakeBridge, 'D:/ws', 'node_q3_demo')
  assert.equal(second, '', '核销后再次拉取应返回空串，绝不重复刷屏')
})
