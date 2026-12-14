/**
 * GreatWall v0.4.3-alpha.6 DSH 插件层专项回归测试：
 * - 0%→37% 配对行为时间线（blackbox_projection <= 12 KB）
 * - 37% 多轮科研导师研讨（1–3 轮对话、零 450 字截断、未达共识续问、达上限强制收口解锁）
 * - 伴随分阶段任务书加载（PRE_SPAWN / REFLECT_37 / HANDOFF 三段切分 / CONFERENCE）
 * - 研讨会推进前动态调用 refresh_conference_snapshot 注入实时看板
 * - LaTeX 双反斜杠精确放行 vs 真 UNC 路径硬拦截
 * - 瞬时断网/TLS 重置原地重连不误杀高进度探索者
 */
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

import { buildBlackboxTrajectorySummary } from '../lib/blackbox_projection.js'
import { loadCompanionHandoffSection, loadCompanionPhaseTemplate } from '../lib/host/companion_prompt_loader.js'
import { runReflect37SocraticDialogue } from '../lib/host/reflect_dialogue.js'
import { WaveConferenceRunner } from '../lib/orchestrator/wave_conference_runner.js'
import { createSandboxCallEvaluator } from '../lib/read_isolated_sandbox.js'
import { isNetworkTransportError, isTransientProviderError } from '../lib/runtime/transient_retry.js'
import { normalizeInitParse0Payload } from '../lib/control_service.js'
import { ManagedMemoryGuard } from '../lib/host/memory_guard.js'

test('alpha.6-1: blackbox_projection 0%→37% 完整配对时间线含精简思考与动作结果且严守 <= 12 KB', async () => {
  const msgs = []
  for (let i = 1; i <= 40; i += 1) {
    msgs.push({
      role: 'assistant',
      content: [
        { type: 'thinking', text: `第 ${i} 步思考：检验构造假设并对比同范式基线的能量上界与边界条件。` },
        { type: 'tool-call', id: `tc_${i}`, name: 'run_isolated_eval', input: { instrument_id: 'env_1', tier: 'probe', step: i } },
      ],
    })
    msgs.push({
      role: 'tool',
      content: [
        { type: 'tool-result', toolCallId: `tc_${i}`, content: `{"ok":true,"step":${i},"score":${(0.5 + i * 0.01).toFixed(3)}}` },
      ],
    })
  }
  const fakeSession = { deriveMessages: () => msgs }
  const proj = await buildBlackboxTrajectorySummary({}, 'gw-exp-test', 12000, fakeSession)
  assert.ok(proj.length <= 12000, `时间线字符数超限: ${proj.length}`)
  assert.ok(proj.includes('[Think]'), '必须保留精简思考链 [Think]')
  assert.ok(proj.includes('第 1 步思考'), '必须覆盖 0% 开局头段')
  assert.ok(proj.includes('第 40 步思考'), '必须覆盖临近 37% 尾段')
  assert.ok(proj.includes('run_isolated_eval'), '必须包含动作名与实测结果配对')
})

test('alpha.6-2: 37% 科研导师研讨支持 2 轮追问并自然收口解锁（零 450 字限制）', async () => {
  const compPrompts = []
  const expPrompts = []
  const orch = {
    setSessionReadonly: () => {},
    async resumeOrSpawnAgent(opts) {
      compPrompts.push(opts.prompt)
      if (compPrompts.length === 1) {
        return { lastAssistantText: '问题一：你的核心假设在非均匀边界上是否仍成立？' }
      }
      if (compPrompts.length === 2) {
        // 第 1 轮答完后不调解锁工具，抛出第 2 轮追问
        return { lastAssistantText: '追问：你提到的反例边界有没有用单变量对照实测过？', turnSignals: [] }
      }
      // 第 2 轮答完后达成共识，调用解锁工具
      return {
        lastAssistantText: '共识已达成，解锁全馆。',
        turnSignals: [{
          toolName: 'record_reflection_and_unlock_pull',
          receipt: { ok: true, data: { verdict_3state: 'MINIMAL_EXPERIMENT_NEXT', diagnosis_summary_md: '需补单变量对照' } },
        }],
      }
    },
    async continueAliveAgent(_sid, prompt) {
      expPrompts.push(prompt)
      return { lastAssistantText: `第 ${expPrompts.length} 轮坦诚详细回答：` + '推导依据与边界说明。'.repeat(50) }
    },
  }
  const res = await runReflect37SocraticDialogue(
    orch,
    { node_id: 'node_q1_multi', branch_id: 'fam_1:b1', question_id: 'Q1', worktree_abs_path: 'D:/fake/wt' },
    'gw-exp-node_q1_multi',
    '### Timeline\n1. [Think] 初始构思',
    null,
  )
  assert.equal(res.unlocked, true)
  assert.equal(res.roundsCompleted, 2)
  assert.equal(expPrompts.length, 2)
  assert.equal(compPrompts.length, 3)
  assert.ok(compPrompts[2].includes('第 2 轮'), '第 2 轮完整历史问答必须完整透传给伴随')
  assert.ok(!expPrompts[0].includes('450'), '探索者答辩提示不得再含 450 字硬截断催促')
})

test('alpha.6-3: 伴随分阶段任务书与 HANDOFF 三段（MAIN/REVISE/CRASH）精准加载（且老版 CONFERENCE 已物理退役）', () => {
  for (const phase of ['PRE_SPAWN', 'REFLECT_37']) {
    const md = loadCompanionPhaseTemplate(phase)
    assert.ok(md.length >= 200, `${phase} 模板为空或过短`)
  }
  assert.equal(loadCompanionPhaseTemplate('CONFERENCE'), '', '老版伴随参会模板必须已物理退役')
  const mainSec = loadCompanionHandoffSection('MAIN')
  const revSec = loadCompanionHandoffSection('REVISE')
  const crashSec = loadCompanionHandoffSection('CRASH')
  assert.ok(mainSec.includes('curated_packages') && !mainSec.includes('is_empty_crash=true'))
  assert.ok(revSec.includes('SALVAGE') && revSec.includes('revises_review_id'))
  assert.ok(crashSec.includes('is_empty_crash'))
})

test('alpha.6-4: WaveConferenceRunner 推进前调用 refresh_conference_snapshot 并注入实时动态看板', async () => {
  const captured = []
  let refreshedCid = ''
  const runner = new WaveConferenceRunner({
    workspaceRoot: 'D:/fake_ws',
    async control(method, params) {
      if (method === 'control_plane/refresh_conference_snapshot') {
        refreshedCid = params.conference_id
        return {
          ok: true,
          data: {
            live_summary: {
              core_l3_count: 6,
              core_l3_ids: ['L3-001', 'L3-LIVE-6'],
              l2_count: 4,
              in_flight_stage2_core: 1,
              families: [{ family_id: 'fam_a', slot_quota: 2, open_leads: 3, core_l3: 2 }],
            },
          },
        }
      }
      return { ok: true, data: {} }
    },
    async resumeOrSpawnAgent(opts) {
      captured.push(opts.prompt)
      return { isAbnormalEnd: false }
    },
  })
  await runner.advanceConference({
    conference_id: 'wc_live_1',
    question_id: 'Q3',
    wave_no: 1,
    status: 'ROUND_1_OPEN_POSTS',
    participant_nodes_json: JSON.stringify([{ node_id: 'n1', branch_id: 'b1', family_id: 'fam_a' }]),
    agenda_json: JSON.stringify({ academic_agenda: ['议题一'] }),
    board_state_json: JSON.stringify({ posts: [] }),
  })
  assert.equal(refreshedCid, 'wc_live_1')
  assert.equal(captured.length, 1)
  assert.ok(captured[0].includes('实时动态看板'))
  assert.ok(captured[0].includes('L3-LIVE-6'))
})

test('alpha.6-5: LaTeX 双反斜杠零误杀 vs 真 UNC 路径拦截 + 断网错误分类 + Parse0 max_concurrent_workers 透传 + MemoryGuard', () => {
  const tmpWs = fs.mkdtempSync(path.join(os.tmpdir(), 'gw_a6_unc_'))
  const wt = path.join(tmpWs, 'worktrees', 'n1')
  fs.mkdirSync(wt, { recursive: true })
  try {
    const ev = createSandboxCallEvaluator({
      role: 'explorer',
      workspaceRoot: tmpWs,
      worktreeAbsPath: wt,
      protectedDirs: [],
    })
    // LaTeX 双反斜杠矩阵换行与命令绝不可被误判为 UNC 路径！（evaluator 返回 undefined 表示放行）
    const latexRes = ev({
      name: 'pwsh',
      arguments: { command: 'python -c "print(r\'\\\\hat\\\\r \\\\rho\\\\n\')"' },
    })
    assert.equal(latexRes, undefined, `LaTeX 双反斜杠不应被拦截: ${JSON.stringify(latexRes)}`)

    // 真实 UNC 共享路径必须继续硬拦截！（返回 SANDBOX_VIOLATION 错误字符串）
    const uncBad = ev({
      name: 'pwsh',
      arguments: { command: 'type \\\\192.168.1.10\\share\\secret.txt' },
    })
    assert.equal(typeof uncBad, 'string', `真实 UNC 路径必须被硬拦截: ${JSON.stringify(uncBad)}`)
    assert.ok(uncBad.includes('SANDBOX_VIOLATION'))
  } finally {
    fs.rmSync(tmpWs, { recursive: true, force: true })
  }

  assert.equal(isTransientProviderError({ kind: 'error', error: { message: 'TLS connection reset by peer' } }), true)
  assert.equal(isNetworkTransportError('socket hang up ECONNRESET'), true)
  assert.equal(isTransientProviderError({ kind: 'error', error: { status: 401, message: 'Unauthorized' } }), false)

  const norm = normalizeInitParse0Payload({ goal_and_completion_md: '# G', max_concurrent_workers: 8 })
  assert.equal(norm.maxConcurrentWorkers, 8)

  const guard = new ManagedMemoryGuard({ workspaceRoot: 'D:/fake_ws' })
  guard.start()
  guard.stop()
})

test('alpha.6-6: 跨层接缝回归（模板零{{}}泄露 + DSH Schema 放宽 node_id + 真实 v4 ToolResult 黑匣子 + 400ms 不误判）', async () => {
  const { loadCompanionPhaseTemplate, loadCompanionHandoffSection } = await import('../lib/host/companion_prompt_loader.js')
  const { registerScopedMcpTools } = await import('../lib/clock_and_turn_gap.js')

  // 1) 全部 3 阶段伴随模板（PRE_SPAWN / REFLECT_37 / HANDOFF 三段）渲染后硬断言零 {{...}} 与零 <!-- END_SECTION -->
  const vars = {
    branch_id: 'fam_spec:root',
    node_id: 'node_abc_1',
    family_id: 'fam_spec',
    question_id: 'Q1',
    spawn_guidance_budget: 600,
    revision_mode: 'FIX',
    target_review_id: 'rev_007',
    interrupt_reason: 'provider_timeout',
  }
  const renderedAll = [
    loadCompanionPhaseTemplate('PRE_SPAWN', { vars }),
    loadCompanionPhaseTemplate('REFLECT_37', { vars }),
    loadCompanionHandoffSection('MAIN', { vars }),
    loadCompanionHandoffSection('REVISE', { vars }),
    loadCompanionHandoffSection('CRASH', { vars }),
  ]
  for (const txt of renderedAll) {
    assert.ok(txt.length > 100)
    assert.ok(!/\{\{[^}]+\}\}/.test(txt), `发现未渲染占位符: ${txt.match(/\{\{[^}]+\}\}/g)}`)
    assert.ok(!/<!--\s*END_SECTION/i.test(txt), '残留 END_SECTION 注释标记')
  }
  assert.ok(renderedAll[3].includes('revises_review_id="rev_007"'))

  // 2) 绑定 nodeId 时，注册给 DSH 的工具 Schema required 必须剔除 node_id
  const registered = []
  const fakeAgentCtx = {
    tools: {
      register(def) {
        registered.push(def)
        return () => {}
      },
    },
  }
  registerScopedMcpTools({
    rootCtx: {},
    agentCtx: fakeAgentCtx,
    agent: { id: 'exp_1', session: {} },
    role: 'explorer',
    nodeId: 'node_abc_1',
    allowedToolNames: ['run_isolated_eval'],
    toolSchemas: [{
      name: 'run_isolated_eval',
      description: 'eval',
      inputSchema: {
        type: 'object',
        properties: { node_id: { type: 'string' }, instrument_id: { type: 'string' } },
        required: ['node_id', 'instrument_id'],
      },
    }],
    bridge: { callTool: async () => ({ ok: true }) },
    workspaceRoot: 'D:/fake',
  })
  assert.equal(registered.length, 1)
  assert.ok(!registered[0].parameters.required.includes('node_id'), '绑定 nodeId 后 required 仍强制要求 node_id')
  assert.ok(registered[0].parameters.required.includes('instrument_id'))

  // 3) 真实 DSH v4 消息结构（thinking + 长 text + 驼峰 toolCall + 顶层 role==='tool'）：三要素全部保全且保留 0% 头段
  const v4Msgs = [
    {
      role: 'assistant',
      content: [
        { type: 'thinking', text: 'STEP0_ORIGIN_MARKER: first derive path Laplacian' },
        { type: 'text', text: 'A'.repeat(700) },
        { type: 'toolCall', name: 'pwsh', arguments: '{"command":"python proto.py"}' },
      ],
    },
    {
      role: 'tool',
      toolCallId: 'call_1',
      toolName: 'pwsh',
      isError: false,
      content: [{ type: 'text', text: 'tr_min(3) = 5/3 EXACT_RESULT_OK' }],
    },
  ]
  const bb = await buildBlackboxTrajectorySummary({}, 'exp_v4', 4000, { deriveMessages: () => v4Msgs })
  assert.ok(bb.includes('[Think]'), '丢失 [Think]')
  assert.ok(bb.includes('[ToolCall pwsh('), '长 text 把 [ToolCall] 切没了')
  assert.ok(bb.includes('[ToolResult pwsh:') && bb.includes('EXACT_RESULT_OK'), 'DSH v4 role=tool 结果未投影')
  assert.ok(bb.includes('STEP0_ORIGIN_MARKER'), '丢失 0% 头段')

  // 4) transient_retry 不应将含 400ms 的瞬态超时错误误判为 HTTP 400
  assert.equal(isTransientProviderError('request timed out after 400ms while connecting'), true)
  assert.equal(isTransientProviderError({ status: 400, message: 'Bad Request' }), false)
})
