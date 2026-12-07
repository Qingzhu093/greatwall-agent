import test from 'node:test'
import assert from 'node:assert/strict'
import EventEmitter from 'node:events'

import { installLiveClockObservers } from '../lib/clock_and_turn_gap.js'
import { extractDeltaTurnMetrics } from '../lib/host/model_binding.js'
import { driveExplorerCompanionPair, runReflect37SocraticDialogue } from '../lib/pair_lifecycle.js'
import { WaveConferenceRunner } from '../lib/orchestrator/wave_conference_runner.js'

test('alpha.4-1: 只读相位（HANDOFF_SEAL 遗嘱回合）物理豁免时钟看门狗，绝不误杀 willTurn', async () => {
  const emitter = new EventEmitter()
  let preStepHandler = null
  const agentCtx = {
    on(evt, fn) {
      if (evt === 'agent/pre-step') preStepHandler = fn
      emitter.on(evt, fn)
      return () => emitter.off(evt, fn)
    },
  }
  let readonlyFlag = false
  let readonlyPhase = ''
  const emitted = []
  const dispose = installLiveClockObservers({
    rootCtx: {
      sessionProjections: {
        snapshot: () => ({ values: { contextPressure: { projectedTokens: 310000, contextWindow: 360000 } } }),
      },
    },
    agentCtx,
    agent: { session: {} },
    bridge: {
      async control() {
        return {
          data: {
            node_status: 'EXPLORING',
            first_reflection_unlocked: 1,
            holiday_completed: true,
            pressure_tokens: 310000,
            effective_context_window: 360000,
            control_state: 'AUTO_RUNNING',
          },
        }
      },
    },
    workspaceRoot: 'D:/fake',
    nodeId: 'node_q3_ant2',
    role: 'explorer',
    onNativeThresholdHit: (ev) => emitted.push(ev),
    isReadonlyPhase: () => readonlyFlag,
    getReadonlyPhase: () => readonlyPhase,
  })

  try {
    // 场景 A：已切入 HANDOFF_SEAL 只读遗嘱回合，即使水位已 >=85% 且此前未发过 HANDOFF_SEAL，看门狗也绝不发射 cancel
    readonlyFlag = true
    readonlyPhase = 'HANDOFF_SEAL'
    let nextCalled = false
    await preStepHandler({}, () => { nextCalled = true; return 'ok' })
    assert.equal(nextCalled, true)
    assert.equal(emitted.length, 0, '只读遗嘱阶段绝不允许发射 HANDOFF_SEAL 中断钩子')

    // 场景 B：解除只读后，常规探索阶段应照常触发 HANDOFF_SEAL
    readonlyFlag = false
    readonlyPhase = ''
    await preStepHandler({}, () => 'ok')
    assert.equal(emitted.length, 1)
    assert.equal(emitted[0].trigger, 'HANDOFF_SEAL')
  } finally {
    dispose()
  }
})

test('alpha.4-2: extractDeltaTurnMetrics 仅取本轮新增消息，绝不捞上一轮 23 字文本充数', () => {
  const history = [
    { role: 'user', content: [{ type: 'text', text: '续推' }] },
    { role: 'assistant', content: [{ type: 'text', text: '收到，静待交班（23字旧废话）' }] },
  ]
  // 情况 1：本轮无新增 assistant 回复（例如被中断或空回复）
  const noReply = extractDeltaTurnMetrics(history, 2)
  assert.equal(noReply.hasNewAssistantReply, false)
  assert.equal(noReply.lastAssistantText, '')
  assert.equal(noReply.turnToolCallCount, 0)

  // 情况 2：本轮有新增工具调用与四栏遗嘱
  const after = [
    ...history,
    { role: 'user', content: [{ type: 'text', text: '请写四栏遗嘱' }] },
    { role: 'assistant', content: [{ type: 'tool_use', name: 'read' }, { type: 'text', text: '一、核心洞见...四、技术债' }] },
    { role: 'tool', content: [{ type: 'text', text: 'ok' }] },
  ]
  const withReply = extractDeltaTurnMetrics(after, 2)
  assert.equal(withReply.hasNewAssistantReply, true)
  assert.equal(withReply.lastAssistantText, '一、核心洞见...四、技术债')
  assert.equal(withReply.turnToolCallCount, 1)
})

test('alpha.4-3: 82%+ 临近交班带连续 2 轮零工具空转和平切入遗嘱，且横幅不含精确小数催命', async () => {
  const sentPrompts = []
  let recordedHandoff = null
  const recordedEvents = []
  let pressureTokens = 298000 // 82.8%（已过 37% 与 62%，未到 85%）

  const orch = {
    workspaceRoot: 'D:/fake',
    ctx: {
      sessionProjections: {
        snapshot: () => ({ values: { contextPressure: { projectedTokens: pressureTokens, contextWindow: 360000 } } }),
      },
    },
    getEffectiveContextWindow: () => 360000,
    getContextReflectPct: () => 0.37,
    getContextHolidayPct: () => 0.62,
    getContextHandoffPct: () => 0.85,
    recordEvent: (kind, payload) => recordedEvents.push({ kind, payload }),
    setSessionReadonly: () => {},
    async control(method, params) {
      if (method === 'control_plane/sync_pressure') {
        return {
          data: {
            node_status: 'EXPLORING',
            control_state: 'AUTO_RUNNING',
            first_reflection_unlocked: 1,
            holiday_completed: true,
            pressure_tokens: pressureTokens,
            effective_context_window: 360000,
          },
        }
      }
      if (method === 'control_plane/record_pending_handoff') {
        recordedHandoff = params
        return { ok: true }
      }
      return { ok: true, data: {} }
    },
    async resumeOrSpawnAgent(opts) {
      if (opts.role === 'explorer') {
        return {
          handle: { agent: { session: {} } },
          blackboxSummary: '',
          turnSignals: [],
          nativeThresholds: [],
          isAbnormalEnd: false,
          dispose: async () => {},
        }
      }
      return { lastAssistantText: 'sealed', turnSignals: [] }
    },
    async continueAliveAgent(_sid, prompt) {
      sentPrompts.push(prompt)
      if (prompt.includes('85% 终局第一拍')) {
        return {
          lastAssistantText: '第一拍终生自省：看透底层瓶颈...',
          hasNewAssistantReply: true,
          turnToolCallCount: 0,
          turnSignals: [],
          nativeThresholds: [],
          isAbnormalEnd: false,
        }
      }
      if (prompt.includes('85% 终局第二拍') || prompt.includes('85% HANDOFF_SEAL 清醒交班')) {
        return {
          lastAssistantText: '（1）工作直觉与真知...（2）失败解剖...（3）Top-1 主杠杆构造性赌注...（4）未竟火种...（5）临别品味嘱托',
          hasNewAssistantReply: true,
          turnToolCallCount: 0,
          turnSignals: [],
          nativeThresholds: [],
          isAbnormalEnd: false,
        }
      }
      pressureTokens = 307000
      return {
        lastAssistantText: '本代实验已结束',
        hasNewAssistantReply: true,
        turnToolCallCount: 0,
        turnSignals: [],
        nativeThresholds: [{ trigger: 'HANDOFF_SEAL', pressurePct: 0.853, sourceHook: 'db_sync' }],
        isAbnormalEnd: false,
      }
    },
  }

  await driveExplorerCompanionPair(
    orch,
    {
      node_id: 'node_q3_idle',
      branch_id: 'fam_1:b1',
      family_id: 'fam_1',
      question_id: 'Q3',
      worktree_abs_path: 'D:/fake/wt',
      first_reflection_unlocked: 1,
      pressure_tokens: pressureTokens,
      effective_context_window: 360000,
    },
    { active_instruments: [] },
    'gw-exp-node_q3_idle',
    { maxExploreTurns: 10 },
  )

  // 废除 82% 复杂安全阀后，凭粗相位提示推进并在 85% HANDOFF_SEAL 自然切入遗嘱
  assert.equal(recordedHandoff?.reason, 'HANDOFF_SEAL')
  assert.ok(recordedHandoff?.explorer_summary_md.includes('Top-1 主杠杆'))
  // 续推横幅绝不能出现精确小数催命（如 82.8% / 剩余 2.2%）
  for (const p of sentPrompts) {
    assert.ok(!/剩余\s*\d+\.\d+%/.test(p), `不应再出现小数剩余催命横幅: ${p.slice(0, 80)}`)
  }
})

test('alpha.4-4: 37% 问诊第 2 拍完整透传 1500 字答辩（不截断在 480 字）且不再诱导重选 S01–S11', async () => {
  const longAnswer = '探索者完整技术答辩：' + '反例与边界推导完整论述。'.repeat(110) + 'TAIL_MARKER_1500'
  const compPrompts = []
  const orch = {
    setSessionReadonly: () => {},
    async resumeOrSpawnAgent(opts) {
      compPrompts.push(opts.prompt)
      if (compPrompts.length === 1) {
        return { lastAssistantText: '外部专家问题：请给出你的核心反例边界？' }
      }
      return {
        turnSignals: [{ toolName: 'record_reflection_and_unlock_pull', receipt: { ok: true, data: { verdict_3state: 'MINIMAL_EXPERIMENT_NEXT' } } }],
      }
    },
    async continueAliveAgent() {
      return { lastAssistantText: longAnswer }
    },
  }
  const res = await runReflect37SocraticDialogue(
    orch,
    { node_id: 'node_q1_r37', branch_id: 'fam_1:b1', question_id: 'Q1', worktree_abs_path: 'D:/fake/wt' },
    'gw-exp-node_q1_r37',
    'blackbox',
    null,
  )
  assert.equal(res.unlocked, true)
  assert.ok(compPrompts[0].includes('博导反思视角'))
  assert.ok(!compPrompts[1].includes('S01–S11'), '第 2 拍不再诱导伴随从 S01–S11 重选维度')
  assert.ok(compPrompts[1].includes('固定抽中'), '第 2 拍明确提示由系统自动绑定本节点固定抽中的 2 维')
  assert.ok(compPrompts[1].includes('TAIL_MARKER_1500'), '探索者 1500 字真实答辩必须完整透传给伴随第 2 拍')
})

test('alpha.4-5: WaveConferenceRunner 主席两幕显式注入默认议题，且 R1 要求诚实交代本派思路与瓶颈', async () => {
  const captured = {}
  const runner = new WaveConferenceRunner({
    async resumeOrSpawnAgent(opts) {
      captured[opts.uiLabel] = opts.prompt
      return { isAbnormalEnd: false }
    },
  })
  const baseConf = {
    conference_id: 'wc_q3_w1',
    question_id: 'Q3',
    wave_no: 1,
    participant_nodes_json: JSON.stringify([{ node_id: 'n1', branch_id: 'b1', family_id: 'fam_bayes_info' }]),
    agenda_json: JSON.stringify({
      questions: ['议题一：机制增量', '议题二：反吸引子与隐性同构', '议题三：延迟交叉授粉与算力治理'],
    }),
    board_state_json: JSON.stringify({ posts: [], followup_rounds_used: 0 }),
  }

  await runner.advanceConference({ ...baseConf, status: 'ROUND_1_OPEN_POSTS' })
  await runner.advanceConference({ ...baseConf, status: 'CHAIR_MODERATION' })
  await runner.advanceConference({ ...baseConf, status: 'ADJUDICATING' })

  const r1Prompt = Object.entries(captured).find(([k]) => k.includes('学术W1R1') || k.includes('研讨W1R1'))?.[1] || ''
  const modPrompt = captured['[研讨会主席] Q3 Wave 1 学术控场'] || captured['[研讨会主席] Q3 Wave 1 研判控场'] || ''
  const adjPrompt = captured['[研讨会主席] Q3 Wave 1 签发公报'] || ''

  assert.ok(r1Prompt.includes('本派独特思路') && r1Prompt.includes('破局火种'), 'R1 必须要求诚实审视本派思路并贡献破局火种')
  assert.ok(modPrompt.includes('议题二：反吸引子与隐性同构'), 'CHAIR_MODERATION 必须显式注入 agendaText')
  assert.ok(modPrompt.includes('pull_lineage(mode="checkout")'), 'CHAIR_MODERATION 必须提示按需抽查源码核实')
  assert.ok(adjPrompt.includes('议题三：延迟交叉授粉与算力治理'), 'ADJUDICATING 必须显式注入 agendaText')
  assert.ok(adjPrompt.includes('宁可休耕'), 'ADJUDICATING 必须强调宁可休耕不硬凑满槽')
})
