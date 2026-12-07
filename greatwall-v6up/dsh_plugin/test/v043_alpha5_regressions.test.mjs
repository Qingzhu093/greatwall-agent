/**
 * GreatWall v0.4.3-alpha.5 Node 编排层核心升级回归单测。
 *
 * 覆盖：
 * 1. conference_chair 专属只读研讨会工作区沙箱 Guard（放行自有沙箱与 spill，拦截 write/edit/pwsh/DB/_hidden/他会沙箱/宿主机）；
 * 2. WaveConferenceRunner 双大区（ACADEMIC × PORTFOLIO）推进、R3+ 免陪跑活跃集、被点名反驳唤醒提示、四类代表身份透传与 78% 上下文保护阀；
 * 3. pair_lifecycle 消费实时 pressurePct 零滞后（82%+ 和平切入遗嘱）、退修纯叶子 UI 标题「退修极简收尾」与 37% 范式忠实度体检。
 */
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

import { createSandboxCallEvaluator } from '../lib/read_isolated_sandbox.js'
import { WaveConferenceRunner } from '../lib/orchestrator/wave_conference_runner.js'
import { dispatchStage2Step } from '../lib/orchestrator/dispatch_stage2.js'
import { buildWaveConferenceFingerprints } from '../lib/orchestrator/circuit_breaker.js'
import { driveExplorerCompanionPair } from '../lib/pair_lifecycle.js'

test('alpha.5-1: conference_chair 专属只读工作区 Guard 放行自有沙箱与 Clone，严拦截写/终端/DB/越界', () => {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'gw_a5_chair_guard_'))
  try {
    const ws = path.join(tmpRoot, 'ws')
    const pluginData = path.join(tmpRoot, 'greatwall-v6up', 'workspaces', 'ws_hash_1')
    const ownSb = path.join(pluginData, 'conference_sandboxes', 'wc_q1_w1_abc')
    const otherSb = path.join(pluginData, 'conference_sandboxes', 'wc_q1_w2_other')
    const blindSb = path.join(pluginData, 'blind_sandboxes', 'rev_001')
    fs.mkdirSync(path.join(ownSb, 'inputs'), { recursive: true })
    fs.mkdirSync(path.join(ownSb, '.greatwall_donors', 'node_a1'), { recursive: true })
    fs.mkdirSync(path.join(ownSb, '.greatwall_library', 'L3-001'), { recursive: true })
    fs.mkdirSync(otherSb, { recursive: true })
    fs.mkdirSync(blindSb, { recursive: true })
    fs.mkdirSync(path.join(ws, 'worktrees', 'node_a1'), { recursive: true })

    const guard = createSandboxCallEvaluator({
      role: 'conference_chair',
      workspaceRoot: ws,
      sandboxAbsPath: ownSb,
      protectedDirs: [pluginData],
    })

    // 合法只读：自有沙箱 inputs/、.greatwall_donors/、.greatwall_library/ 与 glob/grep
    assert.equal(guard({ name: 'read', arguments: { file_path: path.join(ownSb, 'inputs', 'problem.md') } }), undefined)
    assert.equal(guard({ name: 'read', arguments: { file_path: path.join(ownSb, '.greatwall_donors', 'node_a1', 'README.md') } }), undefined)
    assert.equal(guard({ name: 'glob', arguments: { pattern: '**/*.py', path: path.join(ownSb, '.greatwall_donors') } }), undefined)
    assert.equal(guard({ name: 'grep', arguments: { pattern: 'theorem', path: path.join(ownSb, '.greatwall_library', 'L3-001') } }), undefined)

    // 严禁写与终端
    assert.match(String(guard({ name: 'write', arguments: { file_path: path.join(ownSb, 'hack.py') } })), /SANDBOX_VIOLATION/)
    assert.match(String(guard({ name: 'edit', arguments: { file_path: path.join(ownSb, 'inputs', 'problem.md') } })), /SANDBOX_VIOLATION/)
    assert.match(String(guard({ name: 'pwsh', arguments: { command: 'ls' } })), /SANDBOX_VIOLATION/)

    // 严禁跨会沙箱、盲审沙箱、DB 与主工作区探索目录
    assert.match(String(guard({ name: 'read', arguments: { file_path: path.join(otherSb, 'x.md') } })), /SANDBOX_VIOLATION/)
    assert.match(String(guard({ name: 'read', arguments: { file_path: path.join(blindSb, 'paper.md') } })), /SANDBOX_VIOLATION/)
    assert.match(String(guard({ name: 'read', arguments: { file_path: path.join(pluginData, 'greatwall.db') } })), /SANDBOX_VIOLATION/)
    assert.match(String(guard({ name: 'read', arguments: { file_path: path.join(ws, 'worktrees', 'node_a1', 'a.py') } })), /SANDBOX_VIOLATION/)
  } finally {
    fs.rmSync(tmpRoot, { recursive: true, force: true })
  }
})

test('alpha.5-2: WaveConferenceRunner 双大区推进、免陪跑活跃集、被反驳唤醒、四类代表身份与 78% 保护阀', async () => {
  const calls = []
  const controlCalls = []
  let pctMap = { 'gw-comp-n1': 0.42, 'gw-comp-n2': 0.55, 'gw-comp-n3': 0.49 }

  const port = {
    workspaceRoot: '/tmp/ws_a5',
    async control(method, payload) {
      controlCalls.push({ method, payload })
      if (method === 'control_plane/stage_conference_sandbox') {
        return { ok: true, data: { sandbox_abs_path: '/tmp/ws_a5/conference_sandboxes/wc_a5' } }
      }
      return { ok: true, data: { status: 'PORTFOLIO_MODERATION', transitioned: true } }
    },
    async getSessionContextPct(sid) {
      return pctMap[sid] ?? 0.3
    },
    getWaveCompanionContextGuardPct() {
      return 0.78
    },
    async resumeOrSpawnAgent(opts) {
      calls.push({ role: opts.role, sessionId: opts.sessionId, nodeId: opts.nodeId, sandboxAbsPath: opts.sandboxAbsPath, allowedMcpOverride: opts.allowedMcpOverride, prompt: opts.prompt })
      return { isAbnormalEnd: false }
    },
  }

  const runner = new WaveConferenceRunner(port)
  const participants = [
    { node_id: 'n1', branch_id: 'b1', family_id: 'fam_a', branch_kind: 'PURE', generation: 2 },
    { node_id: 'n2', branch_id: 'b2', family_id: 'fam_syn', branch_kind: 'SYNTHESIS', donor_family_ids: ['fam_a', 'fam_b'], borrowed_slot_from: 'fam_a', generation: 1 },
    { node_id: 'n3', branch_id: 'b3', family_id: 'fam_hr', branch_kind: 'HUMAN_SEEDED', is_human_reserve: true, slow_branch_snapshot: true, in_flight_generation: 3, generation: 2 },
  ]
  const base = {
    conference_id: 'wc_a5',
    question_id: 'Q1',
    wave_no: 2,
    chair_session_id: 'gw-chair-wc_a5',
    participant_nodes: participants,
    agenda_json: JSON.stringify({
      academic_agenda: ['议题 A1：反宏观路灯'],
      portfolio_agenda: ['议题 P1：三池正交清算'],
      section_max_rounds: 10,
    }),
  }

  // 1) 学术区 R3：仅唤醒 active_speakers=['n2','n3']（跳过静坐 n1），且 n3 注入 [被点名反驳唤醒] + 四类代表身份标签
  const r3 = await runner.advanceConference({
    ...base,
    status: 'FREE_DISCUSSION',
    board_state_json: JSON.stringify({
      current_round_no: 3,
      section_round: 3,
      active_speakers: ['n2', 'n3'],
      ready_nodes: ['n1'],
      woken_targets: ['n3'],
      posts: [],
    }),
  })
  assert.equal(r3.advanced, true)
  assert.deepEqual(calls.map((c) => c.nodeId).sort(), ['n2', 'n3'], 'R3 必须跳过已静坐免陪跑的 n1')
  const n3Call = calls.find((c) => c.nodeId === 'n3')
  assert.ok(n3Call.prompt.includes('被同行质疑唤醒'), '被点名反驳的代表必须收到显式唤醒提示')
  assert.ok(n3Call.prompt.includes('人类研究线代表'), '必须显式标注人类研究线身份')
  assert.ok(n3Call.prompt.includes('慢分支父代代表'), '必须显式标注慢分支父代身份')

  // 2) 算力区 P3 触发 78% 伴随上下文保护阀 -> 不唤醒伴随，直接调 control_plane/force_conference_moderation 交棒主席
  calls.length = 0
  pctMap['gw-comp-n2'] = 0.81
  const p3Guard = await runner.advanceConference({
    ...base,
    status: 'PORTFOLIO_DISCUSSION',
    board_state_json: JSON.stringify({
      current_round_no: 8,
      section_round: 3,
      active_speakers: ['n2'],
      ready_nodes: ['n1', 'n3'],
      posts: [],
    }),
  })
  assert.equal(p3Guard.nextExpectedStatus, 'PORTFOLIO_MODERATION')
  assert.equal(p3Guard.reason, 'context_guard_78pct')
  assert.equal(calls.length, 0, '触发 78% 保护阀后绝不再拉起超水位伴随')
  assert.ok(controlCalls.some((x) => x.method === 'control_plane/force_conference_moderation'))

  // 3) PORTFOLIO_MODERATION 为主席装配专属沙箱并传入 sandboxAbsPath
  const pm = await runner.advanceConference({
    ...base,
    status: 'PORTFOLIO_MODERATION',
    board_state_json: JSON.stringify({ portfolio_followup_rounds_used: 0, context_guard_triggered: true, posts: [] }),
  })
  assert.equal(pm.nextExpectedStatus, 'PORTFOLIO_FOLLOWUP_OR_ADJUDICATING')
  assert.equal(calls[0].role, 'conference_chair')
  assert.equal(calls[0].sandboxAbsPath, '/tmp/ws_a5/conference_sandboxes/wc_a5')
  assert.ok(calls[0].prompt.includes('上下文保护阀已触发'))
  assert.ok(Array.isArray(calls[0].allowedMcpOverride) && !calls[0].allowedMcpOverride.includes('submit_conference_verdict'), 'PORTFOLIO_MODERATION 必须物理卸载 submit_conference_verdict 防抢跑')
})

test('alpha.5-3: pair_lifecycle 实时消费 pressurePct 零滞后 + 退修纯叶子标题「退修极简收尾」', async () => {
  const companionCalls = []
  let contIdx = 0
  const nodeState = {
    node_id: 'node_rev_01',
    branch_id: 'fam_a:rev1',
    family_id: 'fam_a',
    question_id: 'Q1',
    generation: 2,
    is_revise_leaf: 1,
    node_status: 'ACTIVE_REVISING',
    worktree_abs_path: '/tmp/wt_rev',
    spawn_guidance_md: '已预置退修指引',
  }
  const fakeOrch = {
    workspaceRoot: '/tmp/ws_rev',
    effectiveContextWindow: 100_000,
    runtimeConfig: {
      session_context_clock: {
        first_reflection_pct: 0.37,
        holiday_pct: 0.62,
        handoff_pct: 0.85,
      },
    },
    setSessionReadonly() {},
    async control(method) {
      if (method === 'control_plane/sync_pressure') {
        // DB 故意滞后报 0.40（40_000/100_000），验证 pair_lifecycle 立即消费 cont.pressurePct=0.835！
        return {
          ok: true,
          data: {
            node_status: nodeState.node_status,
            control_state: 'AUTO_RUNNING',
            first_reflection_unlocked: 1,
            holiday_completed: true,
            pressure_tokens: 40_000,
            effective_context_window: 100_000,
          },
        }
      }
      return { ok: true, data: {} }
    },
    async resumeOrSpawnAgent(opts) {
      if (opts.role === 'explorer') {
        return {
          sessionId: 'gw-exp-node_rev_01',
          handle: { agent: { session: {} } },
          blackboxSummary: '',
          turnSignals: [],
          nativeThresholds: [],
          turnToolCallCount: 1,
          hasNewAssistantReply: true,
          lastAssistantText: '开始退修',
          isAbnormalEnd: false,
          dispose: async () => {},
        }
      }
      companionCalls.push(opts)
      nodeState.node_status = 'SEALED'
      return { sessionId: opts.sessionId, lastAssistantText: 'sealed', turnSignals: [], isAbnormalEnd: false }
    },
    async continueAliveAgent(_sid, prompt) {
      if (prompt.includes('85% HANDOFF_SEAL 清醒交班')) {
        return {
          pressurePct: 0.85,
          turnSignals: [],
          nativeThresholds: [],
          turnToolCallCount: 0,
          hasNewAssistantReply: true,
          lastAssistantText: '已完成所有退修闭环核验，准备重投。',
          isAbnormalEnd: false,
        }
      }
      contIdx += 1
      return {
        pressurePct: 0.835,
        turnSignals: [],
        nativeThresholds: [],
        turnToolCallCount: 0,
        hasNewAssistantReply: true,
        lastAssistantText: '已完成所有退修闭环核验，准备重投。',
        isAbnormalEnd: false,
      }
    },
  }

  await driveExplorerCompanionPair(fakeOrch, nodeState, { activeTools: [], goalText: '测试退修', signal: null })
  assert.equal(companionCalls.length, 1, '退修纯叶子应跳过 PRE_SPAWN/37%/62% 仅在收尾唤醒一次伴随')
  assert.ok(companionCalls[0].uiLabel.includes('退修极简收尾'), `UI 标题应为退修极简收尾，实得: ${companionCalls[0].uiLabel}`)
  assert.ok(companionCalls[0].prompt.includes('worktree_inventory'), '退修收尾提示词必须引导先审 worktree_inventory')
  assert.ok(contIdx <= 2, `实时消费 pressurePct=0.835 应在 <=2 轮零工具文本后立即和平收口，实得 ${contIdx}`)
})

test('alpha.5-4: dispatchStage2Step 完整覆盖双大区 PORTFOLIO_* 状态且熔断指纹区分 pf 追辩计数', async () => {
  const states = [
    'CHAIR_MODERATION',
    'PORTFOLIO_DISCUSSION',
    'PORTFOLIO_MODERATION',
    'PORTFOLIO_FOLLOWUP',
    'ADJUDICATING',
  ]
  const dispatchedStatuses = []
  for (const st of states) {
    const conf = {
      conference_id: 'wc_q1_w1_dual',
      question_id: 'Q1',
      status: st,
      board_state_json: JSON.stringify({
        current_round_no: 4,
        posts: [{ round: 1 }, { round: 2 }],
        followup_rounds_used: 1,
        portfolio_followup_rounds_used: st === 'PORTFOLIO_FOLLOWUP' ? 1 : 0,
      }),
    }
    const snap = {
      stage: 'STAGE2_EVOLVE',
      closure_state: { status: 'OPEN' },
      active_wave_conferences: [conf],
    }
    const pendingTasks = []
    const port = {
      workspaceRoot: '/tmp/ws_dual',
      slotAllocator: { canAcquire: () => false },
      getAvailableBriefSlots: () => 0,
      isBreakerOpen: () => false,
      getRunningExplorerCount: () => 0,
      getRunningExplorerIds: () => new Set(),
      isGovTaskRunning: () => false,
      launchGovTask(_key, runner) {
        pendingTasks.push(runner())
        return true
      },
      async advanceWaveConference(c) {
        dispatchedStatuses.push(c.status)
      },
      async evaluateBreakerAfterTask() {
        return []
      },
      async control() {
        return { ok: true, data: {} }
      },
      recordEvent() {},
    }
    const res = await dispatchStage2Step(port, snap, null, 3)
    await Promise.all(pendingTasks)
    assert.equal(res.dispatched, true, `状态 ${st} 必须被 dispatchStage2Step 正常派发`)
  }
  assert.deepEqual(dispatchedStatuses, states)

  // 验证 buildWaveConferenceFingerprints 区分 portfolio_followup_rounds_used (pf)
  const fp0 = buildWaveConferenceFingerprints({
    active_wave_conferences: [{
      conference_id: 'wc_pf',
      status: 'PORTFOLIO_MODERATION',
      board_state_json: JSON.stringify({ current_round_no: 6, posts: [], followup_rounds_used: 0, portfolio_followup_rounds_used: 0 }),
    }],
  }).get('wave:wc_pf')
  const fp1 = buildWaveConferenceFingerprints({
    active_wave_conferences: [{
      conference_id: 'wc_pf',
      status: 'PORTFOLIO_MODERATION',
      board_state_json: JSON.stringify({ current_round_no: 6, posts: [], followup_rounds_used: 0, portfolio_followup_rounds_used: 1 }),
    }],
  }).get('wave:wc_pf')
  assert.notEqual(fp0, fp1, 'portfolio_followup_rounds_used 递增必须产出不同熔断指纹')
  assert.ok(fp1.includes(':pf=1'), `指纹应含 :pf=1，实得 ${fp1}`)
})

test('alpha.5-5: 重塑后研讨会提示词去黑话瘦身且完整保留学术纪要、核源码与原题判据', async () => {
  const {
    buildAcademicFreePrompt,
    buildAcademicChairModerationPrompt,
    buildPortfolioDiscussionPrompt,
    buildAdjudicatingPrompt,
  } = await import('../lib/orchestrator/wave_conference_prompts.js')

  const p = { node_id: 'n1', branch_id: 'b1', family_id: 'fam_a', branch_kind: 'PURE', generation: 2 }
  const freePrompt = buildAcademicFreePrompt({
    cid: 'wc_1', waveNo: 2, p, curRound: 2, sectionRound: 2, sectionMaxRounds: 10,
    peerIds: ['n2'], isWoken: false, readyNodes: [], agendaText: '',
  })
  assert.ok(freePrompt.includes('pull_lineage(mode="checkout"'), '学术自由讨论必须引导按需核查源码')
  assert.ok(freePrompt.includes('无需重复调用 `get_companion_context`'), 'R2+ 不得诱发重复拉取上下文')

  const modPrompt = buildAcademicChairModerationPrompt({
    cid: 'wc_1', waveNo: 2, used: 0, participants: [p], agendaText: '', contextGuardTriggered: false,
  })
  assert.ok(modPrompt.includes('开放启发式问题'), '主席学术追辩必须要求抛开放启发式问题')

  const longMinutes = '学术纪要前段。' + '核心论证与破局火种。'.repeat(300) + 'TAIL_MINUTE_MARKER_4000'
  const portPrompt = buildPortfolioDiscussionPrompt({
    cid: 'wc_1', waveNo: 2, p, curRound: 4, sectionRound: 1, sectionMaxRounds: 10,
    peerIds: ['n2'], isWoken: false, readyNodes: [], academicMinutes: longMinutes, portfolioAgendaText: '', participants: [p],
  })
  assert.ok(portPrompt.includes('TAIL_MINUTE_MARKER_4000'), '算力区必须完整收到学术纪要，绝不截断在 2600 字')
  assert.ok(portPrompt.includes('question_goal_md') && portPrompt.includes('latest_ruling_summary_md'), '算力区收敛评估必须紧扣最高题面与人类裁决')

  const adjPrompt = buildAdjudicatingPrompt({
    cid: 'wc_1', waveNo: 2, agendaText: '', portfolioAgendaText: '',
  })
  assert.ok(adjPrompt.includes('不代写微观实现') && adjPrompt.includes('宁可休耕'), '公报裁决必须守住权界留白与宁可休耕')
})
