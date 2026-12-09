/**
 * GreatWall v0.4.4-alpha.1 Node 编排层专项单测：
 * 1. 多帧 zstd 物理只读会话 Fork（逐字节无损、原文件零修改、幂等续跑、DSH 中文路径 slug 编码）；
 * 2. 动态轮次消息盲对称（第一场绝不剧透第二场）与 R2 独立洗牌纯事实 visit_count；
 * 3. WaveConferenceRunner 双场无主席 + 编年官纪要 + 三席异构算力制衡端到端驱动验证。
 */
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import zlib from 'node:zlib'

import {
  cloneZstdSessionBuffer,
  encodeDshSessionCwdSlug,
  forkSealedExplorerSessionForConference,
} from '../lib/host/session_fork.js'
import {
  buildPosterR1Message,
  buildPosterR2Message,
} from '../lib/orchestrator/wave_poster_prompts.js'
import { WaveConferenceRunner } from '../lib/orchestrator/wave_conference_runner.js'
import {
  PORTFOLIO_ADJUDICATOR_MCP_TOOLS,
  PORTFOLIO_ADVISOR_MCP_TOOLS,
  POSTER_ADVISOR_MCP_TOOLS,
  POSTER_PARTICIPANT_MCP_TOOLS,
} from '../lib/prompts.js'
import { isMalformedToolCallError, isTransientProviderError, runWithTransientRetry, waitIdleWithStallWatchdog } from '../lib/runtime/transient_retry.js'

test('v0.4.4 session_fork: encodes DSH cwd slug with Chinese/space and clones multi-frame zstd byte-exact', () => {
  const slug = encodeDshSessionCwdSlug('D:\\Documents\\deepseek harness\\v0.4.3第六轮测试_国赛B题Q3')
  assert.equal(slug, '--D-Documents-deepseek~0020harness-v0.4.3~7B2C~516D~8F6E~6D4B~8BD5_~56FD~8D5BB~9898Q3--')

  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'gw-v044-fork-'))
  try {
    const wsRoot = path.join(tmpRoot, 'ws_demo')
    const dshHome = path.join(tmpRoot, 'dsh_home')
    const wsSlug = encodeDshSessionCwdSlug(wsRoot)
    const srcDir = path.join(dshHome, 'sessions', wsSlug, 'gw-exp-node_a')
    fs.mkdirSync(srcDir, { recursive: true })
    const f1 = zlib.zstdCompressSync(Buffer.from(JSON.stringify({
      type: 'session', version: 4, id: 'gw-exp-node_a', cwd: wsRoot, agentPreset: 'greatwall-explorer', archivedAt: 12345,
    }) + '\n', 'utf8'))
    const f2 = zlib.zstdCompressSync(Buffer.from('{"type":"msg","seq":1,"text":"deep proof step"}\n', 'utf8'))
    const f3 = zlib.zstdCompressSync(Buffer.from('{"type":"msg","seq":2,"text":"experiment result 42"}\n', 'utf8'))
    const origBuf = Buffer.concat([f1, f2, f3])
    const srcFile = path.join(srcDir, 'session.v4.jsonl.zstd')
    fs.writeFileSync(srcFile, origBuf)

    const res1 = forkSealedExplorerSessionForConference({
      workspaceRoot: wsRoot,
      sourceSessionId: 'gw-exp-node_a',
      targetSessionId: 'gw-conf-wc1-s1-node_a',
      targetPreset: 'greatwall-explorer',
      dshHome,
    })
    assert.equal(res1.forked, true)
    assert.equal(res1.existed, false)
    assert.ok(fs.existsSync(res1.path))

    // 原封存会话文件一个字节都不能被改动
    assert.deepEqual(fs.readFileSync(srcFile), origBuf)

    // 克隆体首帧 header.id 已更新、archivedAt 已清除，后续帧字节 100% 逐字节吻合
    const clonedBuf = fs.readFileSync(res1.path)
    const magic = Buffer.from([0x28, 0xb5, 0x2f, 0xfd])
    const secOff = clonedBuf.indexOf(magic, 4)
    assert.ok(secOff > 0)
    const newHeader = JSON.parse(zlib.zstdDecompressSync(clonedBuf.subarray(0, secOff)).toString('utf8').trim())
    assert.equal(newHeader.id, 'gw-conf-wc1-s1-node_a')
    assert.equal('archivedAt' in newHeader, false)
    assert.deepEqual(clonedBuf.subarray(secOff), Buffer.concat([f2, f3]))

    // 二次调用幂等复用（支持断点续跑）
    const res2 = forkSealedExplorerSessionForConference({
      workspaceRoot: wsRoot,
      sourceSessionId: 'gw-exp-node_a',
      targetSessionId: 'gw-conf-wc1-s1-node_a',
      dshHome,
    })
    assert.equal(res2.forked, true)
    assert.equal(res2.existed, true)

    // cloneZstdSessionBuffer 也兼容单帧多行
    const single = zlib.zstdCompressSync(Buffer.from('{"type":"session","id":"old"}\n{"type":"ev","k":1}\n', 'utf8'))
    const clonedSingle = cloneZstdSessionBuffer(single, { targetSessionId: 'new_id' })
    const decodedSingle = zlib.zstdDecompressSync(clonedSingle).toString('utf8').trim().split('\n')
    assert.equal(decodedSingle.length, 2)
    assert.equal(JSON.parse(decodedSingle[0]).id, 'new_id')
    assert.equal(decodedSingle[1], '{"type":"ev","k":1}')
  } finally {
    fs.rmSync(tmpRoot, { recursive: true, force: true })
  }
})

test('v0.4.4 wave_poster_prompts: Session 1 never leaks Session 2 and R2 shows factual visit counts only on later batches', () => {
  const s1Msg = buildPosterR1Message({
    cid: 'wc_q1_w1',
    qid: 'Q1',
    waveNo: 1,
    sessionNo: 1,
    seat: { node_id: 'node_1', family_id: 'fam_1' },
    isAdvisor: false,
    roundNo: 1,
    questions: ['开放思考题 A'],
  })
  assert.equal(s1Msg.includes('第二场'), false)
  assert.equal(s1Msg.includes('第一场'), false)

  const s2Msg = buildPosterR1Message({
    cid: 'wc_q1_w1',
    qid: 'Q1',
    waveNo: 1,
    sessionNo: 2,
    seat: { node_id: 'node_1', family_id: 'fam_1' },
    isAdvisor: false,
    roundNo: 4,
    questions: ['开放思考题 A'],
    session1MinutesMd: '第一场已充分讨论几何下界与离线基准。',
  })
  assert.ok(s2Msg.includes('第一场已充分讨论几何下界与离线基准'))

  const r1Posts = [
    { post_no: 1, node_id: 'node_1', statement_md: '我自己的海报' },
    { post_no: 2, node_id: 'node_2', statement_md: '摊位2导语：发现关键时间漂移反常' },
    { post_no: 3, node_id: 'advisor_alpha', statement_md: '客座摊位导语：跨域对偶构造' },
  ]
  const r2Batch2Msg = buildPosterR2Message({
    cid: 'wc_q1_w1',
    waveNo: 1,
    sessionNo: 1,
    seat: { node_id: 'node_1' },
    roundNo: 2,
    r1Posts,
    visitCounts: { '2': 3, '3': 0 },
    batchIdx: 1,
    batchCount: 2,
  })
  assert.equal(r2Batch2Msg.includes('我自己的海报'), false)
  assert.ok(r2Batch2Msg.includes('已有 3 位同仁到访'))
  assert.ok(r2Batch2Msg.includes('已有 0 位同仁到访'))
})

test('v0.4.4 WaveConferenceRunner: drives dual-poster academic rounds, chronicler minutes, and 3-seat portfolio council', async () => {
  const calls = []
  const fakePort = {
    workspaceRoot: path.join(os.tmpdir(), 'gw-fake-ws-v044'),
    runtimeConfig: { orchestration_and_eval: { wave_conference_r1_advisor_timeout_sec: 120 } },
    control: async (method) => {
      if (method === 'control_plane/stage_conference_sandbox') {
        return { ok: true, data: { sandbox_abs_path: path.join(os.tmpdir(), 'gw-fake-sb') } }
      }
      if (method === 'control_plane/get_model_routing_context') {
        return {
          ok: true,
          data: {
            policy: {
              model_pool: [
                { id: 'm1', provider: 'opencode-go', model: 'deepseek-v4.1-flash', enabled: true },
                { id: 'm2', provider: 'stepfun-thesis', model: 'step-5', enabled: true },
              ],
            },
          },
        }
      }
      if (method === 'control_plane/refresh_conference_snapshot') {
        return { ok: true, data: {} }
      }
      return { ok: true, data: {} }
    },
    resumeOrSpawnAgent: async (opts) => {
      calls.push({ kind: 'resumeOrSpawn', ...opts })
      return { isAbnormalEnd: false }
    },
    spawnAndRunAgent: async (opts) => {
      calls.push({ kind: 'spawn', ...opts })
      return { isAbnormalEnd: false }
    },
    recordEvent: () => {},
  }

  const runner = new WaveConferenceRunner(fakePort)
  const baseParticipants = [
    { node_id: 'n1', branch_id: 'fam_1:root', family_id: 'fam_1' },
    { node_id: 'n2', branch_id: 'fam_2:root', family_id: 'fam_2' },
  ]
  const baseBoard = {
    conference_mode: 'dual_poster_council',
    session_no: 1,
    academic_advisors: [
      { node_id: 'advisor_alpha', seat_kind: 'ACADEMIC_ADVISOR' },
      { node_id: 'advisor_beta', seat_kind: 'ACADEMIC_ADVISOR' },
    ],
    portfolio_advisors: [
      { node_id: 'council_alpha', seat_kind: 'PORTFOLIO_ADVISOR' },
      { node_id: 'council_beta', seat_kind: 'PORTFOLIO_ADVISOR' },
    ],
    posts: [],
  }

  // 1) SESSION1_R1_POSTERS：2 一线只读 Fork + 2 异构客座学者
  const r1 = await runner.advanceConference({
    conference_id: 'wc_test_1',
    question_id: 'Q1',
    wave_no: 1,
    status: 'SESSION1_R1_POSTERS',
    participant_nodes_json: JSON.stringify(baseParticipants),
    agenda_json: JSON.stringify({ questions: ['问题1'] }),
    board_state_json: JSON.stringify(baseBoard),
  })
  assert.equal(r1.advanced, true)
  assert.equal(calls.length, 4)
  const frontiers = calls.filter((c) => c.promptKey === 'conference_participant')
  const advisors = calls.filter((c) => c.promptKey === 'conference_advisor')
  assert.equal(frontiers.length, 2)
  assert.equal(advisors.length, 2)
  assert.deepEqual(frontiers[0].allowedNativeOverride, ['read', 'glob', 'grep'])
  assert.deepEqual(frontiers[0].allowedMcpOverride, POSTER_PARTICIPANT_MCP_TOOLS)
  assert.deepEqual(advisors[0].allowedMcpOverride, POSTER_ADVISOR_MCP_TOOLS)
  // 两位客座学者自动分得不同异构模型
  assert.notEqual(advisors[0].agentOptions.model, advisors[1].agentOptions.model)

  // 2) SESSION1_MINUTES：同会话两步接力唤醒 library_chronicler（先写详尽备忘录，再写 ~750 字轻导引）
  calls.length = 0
  const m1 = await runner.advanceConference({
    conference_id: 'wc_test_1',
    question_id: 'Q1',
    wave_no: 1,
    status: 'SESSION1_MINUTES',
    participant_nodes_json: JSON.stringify(baseParticipants),
    agenda_json: JSON.stringify({}),
    board_state_json: JSON.stringify(baseBoard),
  })
  assert.equal(m1.advanced, true)
  assert.equal(calls.length, 2)
  assert.equal(calls[0].role, 'library_chronicler')
  assert.equal(calls[1].role, 'library_chronicler')
  assert.equal(calls[0].sessionId, calls[1].sessionId)
  assert.ok(calls[0].prompt.includes('wave_1_session1_memo'))
  assert.ok(calls[1].prompt.includes('wave_1_session1_brief'))

  // 验证物理分流：S2 R1 仅收到 session2_brief_md，不收到详尽备忘录
  calls.length = 0
  await runner.advanceConference({
    conference_id: 'wc_test_1',
    question_id: 'Q1',
    wave_no: 1,
    status: 'SESSION2_R1_POSTERS',
    participant_nodes_json: JSON.stringify(baseParticipants),
    agenda_json: JSON.stringify({ questions: ['问题1'] }),
    board_state_json: JSON.stringify({
      ...baseBoard,
      session_no: 2,
      session1_memo_md: '这是专供算力小局的详尽备忘录独有标记_MEMO_ONLY',
      session2_brief_md: '这是专供第二场大厅的750字轻导引独有标记_BRIEF_ONLY',
    }),
  })
  assert.ok(calls.length >= 2)
  assert.ok(calls[0].prompt.includes('BRIEF_ONLY'))
  assert.equal(calls[0].prompt.includes('MEMO_ONLY'), false)

  // 3) PORTFOLIO_COUNCIL：2 位从未参会的异构独立旁观建议官（物理无 submit_conference_verdict）
  calls.length = 0
  const pc = await runner.advanceConference({
    conference_id: 'wc_test_1',
    question_id: 'Q1',
    wave_no: 1,
    status: 'PORTFOLIO_COUNCIL',
    participant_nodes_json: JSON.stringify(baseParticipants),
    agenda_json: JSON.stringify({}),
    board_state_json: JSON.stringify({
      ...baseBoard,
      posts: [
        { post_no: 10, round: 3, node_id: 'n1', statement_md: 'S1 R3' },
        { post_no: 20, round: 6, node_id: 'n1', statement_md: 'S2 R3' },
      ],
    }),
  })
  assert.equal(pc.advanced, true)
  assert.equal(calls.length, 2)
  assert.equal(calls[0].promptKey, 'portfolio_advisor')
  assert.deepEqual(calls[0].allowedMcpOverride, PORTFOLIO_ADVISOR_MCP_TOOLS)
  assert.equal(calls[0].allowedMcpOverride.includes('submit_conference_verdict'), false)
  assert.notEqual(calls[0].agentOptions.model, calls[1].agentOptions.model)

  // 4) ADJUDICATING（双场模式）：第 3 位无状态算力终局决策官
  calls.length = 0
  const adj = await runner.advanceConference({
    conference_id: 'wc_test_1',
    question_id: 'Q1',
    wave_no: 1,
    status: 'ADJUDICATING',
    participant_nodes_json: JSON.stringify(baseParticipants),
    agenda_json: JSON.stringify({}),
    board_state_json: JSON.stringify({
      ...baseBoard,
      posts: [
        { post_no: 10, round: 3, node_id: 'n1', statement_md: 'S1 R3' },
        { post_no: 20, round: 6, node_id: 'n1', statement_md: 'S2 R3' },
        { post_no: 25, round: 7, node_id: 'council_alpha', statement_md: '建议1' },
        { post_no: 26, round: 7, node_id: 'council_beta', statement_md: '建议2' },
      ],
    }),
  })
  assert.deepEqual(adj.advanced, true)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].promptKey, 'portfolio_adjudicator')
  assert.deepEqual(calls[0].allowedMcpOverride, PORTFOLIO_ADJUDICATOR_MCP_TOOLS)
  assert.ok(calls[0].prompt.includes('[25,26]'))
})

test('waitIdleWithStallWatchdog：无在途工具卡死触发可重试 STREAM_STALL_TIMEOUT，有在途 tool/call 绝不误杀', async () => {
  // 1) 无在途工具且连续无新事件 -> 触发 cancel 并抛出可重试错误
  let cancelled = false
  let stallInfo = null
  const hungHandle = {
    agent: {
      whenIdle: () => new Promise(() => {}),
      cancel: () => { cancelled = true },
      session: { snapshotEvents: () => [{ type: 'user/message', data: {} }] },
    },
  }
  await assert.rejects(
    () => waitIdleWithStallWatchdog(hungHandle, {
      stallTimeoutMs: 80,
      pollMs: 20,
      onStall: (info) => { stallInfo = info },
    }),
    (err) => {
      assert.equal(err.code, 'STREAM_STALL_TIMEOUT')
      assert.equal(isTransientProviderError(err), true)
      return true
    },
  )
  assert.equal(cancelled, true)
  assert.ok(stallInfo && stallInfo.idleMs >= 80)

  // 2) 存在未返回的 tool/call 时即使超过 stallTimeoutMs 也绝不误杀，工具结束后正常 resolve
  let resolveIdle = null
  let toolCancelled = false
  const evs = [{ type: 'tool/call', data: { callId: 'c1', name: 'bash' } }]
  const busyHandle = {
    agent: {
      whenIdle: () => new Promise((r) => { resolveIdle = r }),
      cancel: () => { toolCancelled = true },
      session: { snapshotEvents: () => evs },
    },
  }
  const p = waitIdleWithStallWatchdog(busyHandle, { stallTimeoutMs: 70, pollMs: 20 })
  await new Promise((r) => setTimeout(r, 150))
  assert.equal(toolCancelled, false)
  evs.push({ type: 'tool/result', data: { message: { toolCallId: 'c1' } } })
  resolveIdle('done')
  assert.equal(await p, 'done')
  assert.equal(toolCancelled, false)

  // 3) MALFORMED_RESPONSE 工具参数 JSON 截断错误自动快速重试（最多 2 次，1.5s 短退避）
  let malformedCalls = 0
  let retryFlag = false
  const okVal = await runWithTransientRetry(async () => {
    malformedCalls += 1
    if (malformedCalls === 1) {
      const e = new Error('Tool call "submit_conference_statement": Expected \',\' or \'}\' after property value in JSON')
      e.code = 'MALFORMED_RESPONSE'
      throw e
    }
    return 'recovered'
  }, { onRetry: ({ malformedToolCall }) => { retryFlag = malformedToolCall } })
  assert.equal(okVal, 'recovered')
  assert.equal(malformedCalls, 2)
  assert.equal(retryFlag, true)
  assert.equal(isMalformedToolCallError({ code: 'MALFORMED_RESPONSE' }), true)
})
