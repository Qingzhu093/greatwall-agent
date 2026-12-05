import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

import { WorkerSlotAllocator, isReviseShortNode } from '../lib/runtime/worker_slots.js'
import { selectDispatchableExplorers } from '../lib/orchestrator/circuit_breaker.js'
import { createSandboxCallEvaluator } from '../lib/read_isolated_sandbox.js'
import { mountCapabilitiesOnAgentSession } from '../lib/host/capability_mount.js'
import { normalizeInitParse0Payload } from '../lib/control_service.js'
import { ORCHESTRATE_TOOL_SCHEMA } from '../lib/orchestrate_tool.js'

test('v0.4.3-alpha.2-1: WorkerSlotAllocator 真三桶（normal 满载仍允每树独立 revise_short + 无全局硬锁 + human_reserve 独立槽）', () => {
  const alloc = new WorkerSlotAllocator(2, 1, 1)
  assert.equal(alloc.acquire({ node_id: 'n_norm_1', family_id: 'fam_a', slot_tier: 'normal' }), 'normal')
  assert.equal(alloc.acquire({ node_id: 'n_norm_2', family_id: 'fam_b', slot_tier: 'normal' }), 'normal')
  assert.equal(alloc.acquire({ node_id: 'n_norm_3', family_id: 'fam_c', slot_tier: 'normal' }), null, 'normal 满 2 后应拒收第 3 个主线槽')

  // 多棵活跃树各开 1 个退修短槽（无全局上限，仅按单树 maxRevisePerFamily=1）
  assert.equal(alloc.acquire({ node_id: 'n_rev_a1', family_id: 'fam_a', is_revise_leaf: 1, slot_tier: 'revise_short' }), 'revise_short')
  assert.equal(alloc.acquire({ node_id: 'n_rev_b1', family_id: 'fam_b', is_revise_leaf: 1, slot_tier: 'revise_short' }), 'revise_short')
  assert.equal(alloc.acquire({ node_id: 'n_rev_c1', family_id: 'fam_c', is_revise_leaf: 1, slot_tier: 'revise_short' }), 'revise_short')
  assert.equal(alloc.acquire({ node_id: 'n_rev_a2', family_id: 'fam_a', is_revise_leaf: 1, slot_tier: 'revise_short' }), null, '同一棵树 fam_a 超过单树上限应被拦截')

  // 总预备队独立保留槽不受主线与退修影响
  assert.equal(alloc.acquire({ node_id: 'n_hr_1', family_id: 'fam_h', is_human_reserve: 1, slot_tier: 'human_reserve' }), 'human_reserve')
  assert.equal(alloc.acquire({ node_id: 'n_hr_2', family_id: 'fam_h', is_human_reserve: 1, slot_tier: 'human_reserve' }), null)

  // 动态调节三类配额（Parse 0 / 运行期可调）
  alloc.setLimits({ maxRevisePerFamily: 2, humanReserveSlots: 2 })
  assert.equal(alloc.acquire({ node_id: 'n_rev_a2', family_id: 'fam_a', is_revise_leaf: 1, slot_tier: 'revise_short' }), 'revise_short')
  assert.equal(alloc.acquire({ node_id: 'n_hr_2', family_id: 'fam_h', is_human_reserve: 1, slot_tier: 'human_reserve' }), 'human_reserve')

  const snap = alloc.snapshot()
  assert.equal(snap.normalActive, 2)
  assert.equal(snap.reviseShortActive, 4)
  assert.equal(snap.humanReserveActive, 2)
  assert.equal(isReviseShortNode({ is_revise_leaf: 1 }), true)
  assert.equal(isReviseShortNode({ is_revise_leaf: 0, node_status: 'EXPLORING' }), false)
})

test('v0.4.3-alpha.2-2: selectDispatchableExplorers 三桶分派（normal 满载时仍放行 revise_short 与 human_reserve）', () => {
  const ready = [
    { node_id: 'n_norm_2', family_id: 'fam_a', slot_tier: 'normal', node_status: 'EXPLORING' },
    { node_id: 'n_rev_a', family_id: 'fam_a', is_revise_leaf: 1, slot_tier: 'revise_short', node_status: 'ACTIVE_REVISING' },
    { node_id: 'n_rev_a2', family_id: 'fam_a', is_revise_leaf: 1, slot_tier: 'revise_short', node_status: 'ACTIVE_REVISING' },
    { node_id: 'n_hr_1', family_id: 'fam_b', is_human_reserve: 1, slot_tier: 'human_reserve', node_status: 'EXPLORING' },
  ]
  const picked = selectDispatchableExplorers(
    {
      stage: 'STAGE2_EVOLVE',
      explorers_ready_to_run: ready,
      max_revise_per_family: 1,
      human_reserve_slots: 1,
    },
    new Set(['n_norm_1']),
    1,
    { slotMetaByNodeId: new Map([['n_norm_1', { tier: 'normal', familyId: 'fam_a' }]]) },
  )
  const ids = picked.map((n) => n.node_id)
  assert.ok(ids.includes('n_hr_1'), '总预备队应获分派')
  assert.ok(ids.includes('n_rev_a'), '主线满载时 fam_a 的 1 个退修短槽仍应独立分派')
  assert.ok(!ids.includes('n_rev_a2'), '同树第 2 个退修短槽超过单树上限=1 应排队')
  assert.ok(!ids.includes('n_norm_2'), '主线已满 1 槽不应再分派 normal')
})

test('v0.4.3-alpha.2-3: 沙箱回退 #3（works_engineer pwsh 禁碰 worktrees/ 但原生 read 放行）与 submit_holiday_bet 62% 动态挂载', () => {
  const ws = fs.mkdtempSync(path.join(os.tmpdir(), 'gw-v043a2-'))
  const wt = path.join(ws, 'worktrees', 'node_q1_1')
  fs.mkdirSync(path.join(wt, 'tools'), { recursive: true })
  fs.writeFileSync(path.join(wt, 'tools', 'solver.py'), 'x = 1\n', 'utf-8')
  try {
    // 1) works_engineer：pwsh 禁碰 worktrees/，但原生 read 放行
    const worksGuard = createSandboxCallEvaluator({ role: 'works_engineer', workspaceRoot: ws })
    const shellDeny = worksGuard({ name: 'pwsh', arguments: { command: 'Get-Content worktrees/node_q1_1/tools/solver.py' } })
    assert.ok(String(shellDeny || '').includes('SANDBOX_VIOLATION'), 'works_engineer 的 pwsh 必须拦截 worktrees/')
    const readAllow = worksGuard({ name: 'read', arguments: { file_path: path.join(wt, 'tools', 'solver.py') } })
    assert.equal(readAllow, undefined, 'works_engineer 原生只读 read 访问 worktrees/ 必须放行')

    // 2) explorer：非 HOLIDAY_52 调 submit_holiday_bet 被守卫拦截，HOLIDAY_52 期间放行
    let readonly = false
    let phase = ''
    const expGuard = createSandboxCallEvaluator({
      role: 'explorer',
      workspaceRoot: ws,
      worktreeAbsPath: wt,
      readonly: () => readonly,
      readonlyPhase: () => phase,
    })
    const earlyDeny = expGuard({ name: 'submit_holiday_bet', arguments: { node_id: 'node_q1_1' } })
    assert.ok(String(earlyDeny || '').includes('SANDBOX_VIOLATION'), '0%-62% 非夜科学期必须拦截 submit_holiday_bet')
    readonly = true
    phase = 'HOLIDAY_52'
    assert.equal(expGuard({ name: 'submit_holiday_bet', arguments: { node_id: 'node_q1_1' } }), undefined, '62% HOLIDAY_52 期间必须放行 submit_holiday_bet')

    // 3) capability_mount 动态挂载验证：初始隐藏 submit_holiday_bet，切入 HOLIDAY_52 挂载，退出卸载
    const registered = new Set()
    let holidayCtrl = null
    const agentCtx = {
      tools: {
        schemas: () => [],
        guard: () => () => {},
        register: (def) => {
          registered.add(def.name)
          return () => { registered.delete(def.name) }
        },
      },
      on: () => () => {},
      systemPrompt: { section: () => () => {}, context: () => () => {} },
    }
    const cleanupFns = []
    mountCapabilitiesOnAgentSession(
      {
        rootCtx: {},
        bridge: { resolveToolTimeoutMs: () => 5000 },
        workspaceRoot: ws,
        rolePrompts: { explorer: '# explorer' },
        protectedDirs: [],
        sharedInputPaths: [],
        effectiveContextWindow: 360000,
        contextHolidayPct: 0.62,
        setSessionReadonly: () => {},
        isSessionReadonly: () => false,
        getSessionReadonlyPhase: () => '',
        registerHolidayToolController: (_sid, ctrl) => { holidayCtrl = ctrl },
        unregisterHolidayToolController: () => { holidayCtrl = null },
      },
      agentCtx,
      { id: 'gw-exp-node_q1_1', session: { id: 'gw-exp-node_q1_1' } },
      {
        role: 'explorer',
        nodeId: 'node_q1_1',
        cwd: wt,
        toolSchemas: [
          { name: 'get_library_overview', inputSchema: { type: 'object', properties: {} } },
          { name: 'submit_holiday_bet', inputSchema: { type: 'object', properties: {} } },
        ],
        cleanupFns,
      },
    )
    assert.ok(registered.has('get_library_overview'))
    assert.equal(registered.has('submit_holiday_bet'), false, '探索者开局 0%-62% 不得暴露 submit_holiday_bet')
    assert.ok(holidayCtrl, '必须注册动态夜科学工具控制器')
    holidayCtrl.mount()
    assert.equal(registered.has('submit_holiday_bet'), true, '进入 62% HOLIDAY_52 应动态挂载 submit_holiday_bet')
    holidayCtrl.unmount()
    assert.equal(registered.has('submit_holiday_bet'), false, '退出 62% HOLIDAY_52 应自动卸载 submit_holiday_bet')
    for (const fn of cleanupFns) fn()
  } finally {
    fs.rmSync(ws, { recursive: true, force: true })
  }
})

test('v0.4.3-alpha.2-6: normalizeInitParse0Payload 与 ORCHESTRATE_TOOL_SCHEMA 兼容 Parse 0 扩展字段', () => {
  for (const key of ['question_goals_by_id', 'max_revise_per_family', 'human_reserve_slots']) {
    assert.ok(ORCHESTRATE_TOOL_SCHEMA.properties[key], `ORCHESTRATE_TOOL_SCHEMA 缺少字段 ${key}`)
  }
  const n1 = normalizeInitParse0Payload({
    goal_and_completion_md: '目标',
    subquestions: ['Q1', 'Q2'],
    question_goals_by_id: { Q1: '判据1' },
    max_revise_per_family: 3,
    human_reserve_slots: 2,
  })
  assert.deepEqual(n1.questionGoalsById, { Q1: '判据1' })
  assert.equal(n1.maxRevisePerFamily, 3)
  assert.equal(n1.humanReserveSlots, 2)
  const n2 = normalizeInitParse0Payload(n1)
  assert.deepEqual(n2.questionGoalsById, { Q1: '判据1' })
  assert.equal(n2.maxRevisePerFamily, 3)
  assert.equal(n2.humanReserveSlots, 2)
})
