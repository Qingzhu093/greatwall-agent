/**
 * GreatWall v0.4.4-alpha.1 双场无主席海报研讨会与三席独立旁观算力制衡驱动器。
 *
 * 状态流转：
 * - `SESSION1_R1_POSTERS`：全并发（封存探索者物理只读 Fork + 2 位异构客座理论学者）；支持单席宽裕超时 & >=80% 优雅推进；
 * - `SESSION1_R2_VISITING`：微批次自然拥挤度逛摊（仅唤醒当前批次未发言席位，零行政拦截）；
 * - `SESSION1_R3_CHECKOUT`：全员并发提交无上下文自包含结账笔记，结束后自动归档该场临时 Fork；
 * - `SESSION1_MINUTES`：唤醒 `library_chronicler` 精读第一场并发布 1,200–2,500 字《第一场讨论纪要》（自动推入第二场）；
 * - `SESSION2_R1_POSTERS` -> `SESSION2_R2_VISITING` -> `SESSION2_R3_CHECKOUT`（重新只读 Fork，绕开第一场脉络）；
 * - `PORTFOLIO_COUNCIL`：2 位从未在学术场发言的异构独立旁观官背靠背提交 `PORTFOLIO_ADVICE`；
 * - `ADJUDICATING`（双场模式）：第 3 位无状态终局决策官等权审阅两场结账与两份建议，一次性落槌。
 * @module dsh-greatwall-v6up/orchestrator/wave_poster_runner
 */
import {
  PORTFOLIO_ADJUDICATOR_MCP_TOOLS,
  PORTFOLIO_ADVISOR_MCP_TOOLS,
  POSTER_ADVISOR_MCP_TOOLS,
  POSTER_PARTICIPANT_MCP_TOOLS,
  formatNodeSessionTitle,
} from '../prompts.js'
import { forkSealedExplorerSessionForConference } from '../host/session_fork.js'
import {
  buildPortfolioAdjudicatorMessage,
  buildPortfolioAdvisorMessage,
  buildPosterR1Message,
  buildPosterR2Message,
  buildPosterR3Message,
  buildSession1MinutesChroniclerPrompt,
  buildSession2BriefChroniclerPrompt,
} from './wave_poster_prompts.js'

export const DUAL_POSTER_STATUSES = Object.freeze(new Set([
  'SESSION1_R1_POSTERS',
  'SESSION1_R2_VISITING',
  'SESSION1_R3_CHECKOUT',
  'SESSION1_MINUTES',
  'SESSION2_R1_POSTERS',
  'SESSION2_R2_VISITING',
  'SESSION2_R3_CHECKOUT',
  'PORTFOLIO_COUNCIL',
]))

export function isDualPosterConference(status, boardState) {
  if (DUAL_POSTER_STATUSES.has(String(status || ''))) return true
  return String(boardState?.conference_mode || '') === 'dual_poster_council'
}

function getAllPosts(boardState, ledger) {
  return Array.isArray(boardState?.posts) && boardState.posts.length > 0
    ? boardState.posts
    : (Array.isArray(ledger) ? ledger : [])
}

function collectPostsByRound(posts, roundNo) {
  return posts.filter((p) => Number(p?.round) === Number(roundNo))
}

function createSeatTimeoutSignal(parentSignal, timeoutMs) {
  const ctrl = new AbortController()
  let timer = null
  const onParentAbort = () => {
    try { ctrl.abort(parentSignal?.reason || new Error('PARENT_ABORTED')) } catch {}
  }
  if (parentSignal) {
    if (parentSignal.aborted) onParentAbort()
    else parentSignal.addEventListener('abort', onParentAbort, { once: true })
  }
  if (Number.isFinite(timeoutMs) && timeoutMs > 0) {
    timer = setTimeout(() => {
      try { ctrl.abort(new Error('SEAT_R1_TIMEOUT')) } catch {}
    }, timeoutMs)
  }
  return {
    signal: ctrl.signal,
    isTimedOut: () => ctrl.signal.aborted && !parentSignal?.aborted,
    cleanup: () => {
      if (timer) clearTimeout(timer)
      if (parentSignal) parentSignal.removeEventListener('abort', onParentAbort)
    },
  }
}

/** 从 parse0 模型池读取去重后的可用异构模型列表，用于为两位客座学者与两位旁观建议官错开模型。 */
async function resolveDistinctModelPool(port, qid) {
  if (typeof port?.control !== 'function') return []
  try {
    const res = await port.control('control_plane/get_model_routing_context', {
      workspace_root: port.workspaceRoot,
      question_id: qid,
    })
    const pool = res?.data?.policy?.model_pool || res?.data?.model_pool || []
    if (!Array.isArray(pool)) return []
    const out = []
    const seen = new Set()
    for (const item of pool) {
      if (!item || item.enabled === false) continue
      const prov = String(item.provider || '').trim()
      const mod = String(item.model || '').trim()
      if (!prov || !mod) continue
      const key = `${prov}/${mod}`
      if (seen.has(key)) continue
      seen.add(key)
      out.push({
        provider: prov,
        model: mod,
        ...(item.reasoning_effort ? { reasoningEffort: String(item.reasoning_effort) } : {}),
      })
    }
    return out
  } catch {
    return []
  }
}

function pickHeterogeneousAgentOptions(distinctModels, seatIdx, explicitOverride = null) {
  if (explicitOverride && typeof explicitOverride === 'object' && explicitOverride.provider && explicitOverride.model) {
    return { ...explicitOverride }
  }
  if (!Array.isArray(distinctModels) || distinctModels.length < 2) return {}
  return { ...distinctModels[seatIdx % distinctModels.length] }
}

/** 单席瞬时异常原位重试 1 次；空白新会话首次崩（如上游流断）自动换 `-clean1` 防坏历史自强化。 */
async function runSeatWithOneRetry(label, isBlankSession, runnerFn, port) {
  let res = null
  try {
    res = await runnerFn(0)
  } catch (err) {
    res = { isAbnormalEnd: true, error: String(err?.message || err) }
  }
  if (res?.isAbnormalEnd && !res?.timedOut) {
    port?.recordEvent?.('wave_poster_seat_retry', { label, reason: res?.error || res?.turnEndReason?.kind || 'abnormal' })
    await new Promise((r) => setTimeout(r, 1200))
    try {
      res = await runnerFn(isBlankSession ? 1 : 0)
    } catch (err) {
      res = { isAbnormalEnd: true, error: String(err?.message || err) }
    }
  }
  return res
}

function buildSeatRoster(participants, boardState, sessionNo) {
  const absentKey = sessionNo === 1 ? 'session1_absent_nodes' : 'session2_absent_nodes'
  const absentSet = new Set(Array.isArray(boardState?.[absentKey]) ? boardState[absentKey] : [])
  const frontiers = (Array.isArray(participants) ? participants : [])
    .filter((p) => p?.node_id)
    .map((p) => ({ ...p, isAdvisor: false }))
  const advisors = (Array.isArray(boardState?.academic_advisors) ? boardState.academic_advisors : [])
    .filter((a) => a?.node_id)
    .map((a, idx) => ({ ...a, isAdvisor: true, advisorIndex: idx }))
  const all = [...frontiers, ...advisors]
  return {
    all,
    present: all.filter((s) => !absentSet.has(s.node_id)),
    absentSet,
  }
}

export async function advanceDualPosterConference({
  port,
  conf,
  participants,
  agenda,
  ledger,
  boardState,
  liveBanner,
  resolveParticipantWorktree,
  ensureChairSandbox,
  signal = null,
}) {
  const cid = String(conf.conference_id)
  const qid = String(conf.question_id || '')
  const waveNo = Number(conf.wave_no || 1)
  const status = String(conf.status || '')
  const posts = getAllPosts(boardState, ledger)
  const humanAgenda = String(agenda?.human_agenda_md || conf.human_agenda_md || '').trim()
  const openQuestions = Array.isArray(agenda?.questions) ? agenda.questions : []
  const s1MemoMd = String(boardState?.session1_memo_md || boardState?.session1_minutes_md || '').trim()
  const s2BriefMd = String(boardState?.session2_brief_md || boardState?.session1_minutes_md || '').trim()

  const r1AdvisorTimeoutSec = Math.max(
    60,
    Number(port?.runtimeConfig?.orchestration_and_eval?.wave_conference_r1_advisor_timeout_sec ?? 900),
  )

  const launchAcademicSeat = async ({
    seat,
    sessionNo,
    stageTag,
    prompt,
    chairSandbox,
    distinctModels,
    seatSignal,
    attempt = 0,
    archiveOnComplete = false,
  }) => {
    const nid = String(seat.node_id)
    if (seat.isAdvisor) {
      const baseSid = `gw-adv-${cid}-s${sessionNo}-${nid}`
      const effSid = attempt > 0 ? `${baseSid}-clean${attempt}` : baseSid
      const agentOptions = pickHeterogeneousAgentOptions(distinctModels, seat.advisorIndex || 0, seat.advisor_agent_options)
      return port.resumeOrSpawnAgent({
        role: 'conference_chair',
        promptKey: 'conference_advisor',
        sessionId: effSid,
        nodeId: nid,
        questionId: qid,
        conferenceId: cid,
        sandboxAbsPath: chairSandbox,
        allowedMcpOverride: POSTER_ADVISOR_MCP_TOOLS,
        agentOptions,
        uiLabel: `[客座学者] ${qid} W${waveNo}S${sessionNo}${stageTag} ${nid}`,
        shortTransaction: true,
        archiveOnComplete,
        signal: seatSignal,
        prompt,
      })
    }

    const worktreePath = resolveParticipantWorktree(seat)
    const forkSid = `gw-conf-${cid}-s${sessionNo}-${nid}`
    const sourceSid = `gw-exp-${nid}`
    const forkRes = forkSealedExplorerSessionForConference({
      workspaceRoot: port.workspaceRoot,
      sourceSessionId: sourceSid,
      targetSessionId: forkSid,
      worktreeAbsPath: worktreePath,
      targetPreset: 'greatwall-explorer',
    })
    port?.recordEvent?.('wave_poster_session_fork', {
      conferenceId: cid,
      sessionNo,
      nodeId: nid,
      forked: Boolean(forkRes.forked),
      existed: Boolean(forkRes.existed),
      reason: forkRes.reason || null,
    })
    return port.resumeOrSpawnAgent({
      role: 'explorer',
      promptKey: 'conference_participant',
      sessionId: forkSid,
      nodeId: nid,
      branchId: seat.branch_id || '',
      questionId: qid,
      conferenceId: cid,
      cwd: worktreePath,
      allowedNativeOverride: ['read', 'glob', 'grep'],
      allowedMcpOverride: POSTER_PARTICIPANT_MCP_TOOLS,
      uiLabel: formatNodeSessionTitle('explorer', { questionId: qid, nodeId: nid, suffix: `会W${waveNo}S${sessionNo}${stageTag}` }),
      shortTransaction: true,
      archiveOnComplete,
      signal: seatSignal,
      prompt,
    })
  }

  // ========================================================================
  // 1. SESSION{1|2}_R1_POSTERS：全员异步背靠背挂海报（支持 >=80% 长尾宽裕推进）
  // ========================================================================
  if (status === 'SESSION1_R1_POSTERS' || status === 'SESSION2_R1_POSTERS') {
    const sessionNo = status === 'SESSION1_R1_POSTERS' ? 1 : 2
    const roundNo = sessionNo === 1 ? 1 : 4
    const { all: roster } = buildSeatRoster(participants, boardState, sessionNo)
    const spoken = new Set(collectPostsByRound(posts, roundNo).map((p) => String(p.node_id || '')))
    const pending = roster.filter((s) => !spoken.has(s.node_id))
    if (pending.length === 0) {
      return { advanced: true, nextExpectedStatus: sessionNo === 1 ? 'SESSION1_R2_VISITING' : 'SESSION2_R2_VISITING' }
    }

    const chairSandbox = await ensureChairSandbox(cid)
    const distinctModels = await resolveDistinctModelPool(port, qid)

    const settled = await Promise.allSettled(pending.map(async (seat) => {
      const prompt = buildPosterR1Message({
        cid,
        qid,
        waveNo,
        sessionNo,
        seat,
        isAdvisor: seat.isAdvisor,
        roundNo,
        questions: openQuestions,
        humanAgenda,
        liveBanner,
        session1MinutesMd: sessionNo === 2 ? s2BriefMd : '',
      })
      const seatTimer = seat.isAdvisor
        ? createSeatTimeoutSignal(signal, r1AdvisorTimeoutSec * 1000)
        : { signal, isTimedOut: () => false, cleanup: () => {} }
      try {
        const res = await runSeatWithOneRetry(
          `${seat.node_id}@S${sessionNo}R1`,
          Boolean(seat.isAdvisor),
          async (attempt) => {
            try {
              return await launchAcademicSeat({
                seat,
                sessionNo,
                stageTag: 'R1',
                prompt,
                chairSandbox,
                distinctModels,
                seatSignal: seatTimer.signal,
                attempt,
                archiveOnComplete: false,
              })
            } catch (err) {
              if (seatTimer.isTimedOut()) return { isAbnormalEnd: true, timedOut: true, error: 'SEAT_R1_TIMEOUT' }
              throw err
            }
          },
          port,
        )
        return { nodeId: seat.node_id, res, timedOut: seatTimer.isTimedOut() || Boolean(res?.timedOut) }
      } finally {
        seatTimer.cleanup()
      }
    }))

    // 若存在个别席位超时或异常，检查是否满足 >=80% 长尾宽裕推进条件
    const failedSeats = settled
      .map((item, idx) => ({ item, seat: pending[idx] }))
      .filter(({ item }) => item.status === 'rejected' || item.value?.res?.isAbnormalEnd || item.value?.timedOut)
      .map(({ seat }) => seat.node_id)

    if (failedSeats.length > 0 && typeof port?.control === 'function') {
      const graceRes = await port.control('control_plane/finalize_r1_posters_timeout', {
        workspace_root: port.workspaceRoot,
        conference_id: cid,
        absent_node_ids: failedSeats,
      }).catch(() => null)
      if (graceRes?.ok && graceRes?.data?.transitioned) {
        port?.recordEvent?.('wave_poster_r1_graceful_timeout', {
          conferenceId: cid,
          sessionNo,
          absentNodes: graceRes.data.absent_nodes,
          presentCount: graceRes.data.present_count,
        })
        return { advanced: true, nextExpectedStatus: graceRes.data.status, gracefulTimeout: true }
      }
      return { advanced: false, reason: `s${sessionNo}_r1_partial_failure`, failedSeats }
    }
    return { advanced: true, nextExpectedStatus: sessionNo === 1 ? 'SESSION1_R2_VISITING' : 'SESSION2_R2_VISITING' }
  }

  // ========================================================================
  // 2. SESSION{1|2}_R2_VISITING：微批次自然拥挤度逛摊（仅唤醒当前微批次）
  // ========================================================================
  if (status === 'SESSION1_R2_VISITING' || status === 'SESSION2_R2_VISITING') {
    const sessionNo = status === 'SESSION1_R2_VISITING' ? 1 : 2
    const r1Round = sessionNo === 1 ? 1 : 4
    const roundNo = sessionNo === 1 ? 2 : 5
    const { present } = buildSeatRoster(participants, boardState, sessionNo)
    const seatById = new Map(present.map((s) => [s.node_id, s]))
    const batches = Array.isArray(boardState?.r2_batches) && boardState.r2_batches.length > 0
      ? boardState.r2_batches
      : [present.map((s) => s.node_id)]
    const batchIdx = Math.max(0, Math.min(batches.length - 1, Number(boardState?.r2_current_batch_idx || 0)))
    const curBatchIds = (Array.isArray(batches[batchIdx]) ? batches[batchIdx] : []).map((x) => String(x))
    const spoken = new Set(collectPostsByRound(posts, roundNo).map((p) => String(p.node_id || '')))
    const pending = curBatchIds.filter((nid) => !spoken.has(nid) && seatById.has(nid)).map((nid) => seatById.get(nid))
    if (pending.length === 0) {
      return { advanced: true, nextExpectedStatus: batchIdx + 1 < batches.length ? status : (sessionNo === 1 ? 'SESSION1_R3_CHECKOUT' : 'SESSION2_R3_CHECKOUT') }
    }

    const r1Posts = collectPostsByRound(posts, r1Round)
    const visitCounts = boardState?.r2_visit_counts || {}
    const chairSandbox = await ensureChairSandbox(cid)
    const distinctModels = await resolveDistinctModelPool(port, qid)

    const results = await Promise.all(pending.map((seat) => {
      const prompt = buildPosterR2Message({
        cid,
        waveNo,
        sessionNo,
        seat,
        roundNo,
        r1Posts,
        visitCounts,
        batchIdx,
        batchCount: batches.length,
        humanAgenda,
        liveBanner,
      })
      return runSeatWithOneRetry(
        `${seat.node_id}@S${sessionNo}R2B${batchIdx + 1}`,
        false,
        () => launchAcademicSeat({
          seat,
          sessionNo,
          stageTag: 'R2',
          prompt,
          chairSandbox,
          distinctModels,
          seatSignal: signal,
          archiveOnComplete: false,
        }),
        port,
      )
    }))
    if (results.some((r) => r?.isAbnormalEnd)) {
      return { advanced: false, reason: `s${sessionNo}_r2_b${batchIdx + 1}_abnormal_end` }
    }
    return {
      advanced: true,
      nextExpectedStatus: batchIdx + 1 < batches.length ? status : (sessionNo === 1 ? 'SESSION1_R3_CHECKOUT' : 'SESSION2_R3_CHECKOUT'),
    }
  }

  // ========================================================================
  // 3. SESSION{1|2}_R3_CHECKOUT：全员并发提交反共识结账笔记 + 场后归档临时 Fork
  // ========================================================================
  if (status === 'SESSION1_R3_CHECKOUT' || status === 'SESSION2_R3_CHECKOUT') {
    const sessionNo = status === 'SESSION1_R3_CHECKOUT' ? 1 : 2
    const r1Round = sessionNo === 1 ? 1 : 4
    const r2Round = sessionNo === 1 ? 2 : 5
    const roundNo = sessionNo === 1 ? 3 : 6
    const { present } = buildSeatRoster(participants, boardState, sessionNo)
    const spoken = new Set(collectPostsByRound(posts, roundNo).map((p) => String(p.node_id || '')))
    const pending = present.filter((s) => !spoken.has(s.node_id))

    const r1Posts = collectPostsByRound(posts, r1Round)
    const r2Posts = collectPostsByRound(posts, r2Round)
    const r1NoByNode = new Map(r1Posts.map((p) => [String(p.node_id || ''), Number(p.post_no || 0)]))
    const nodeByR1No = new Map(r1Posts.map((p) => [Number(p.post_no || 0), String(p.node_id || '')]))

    const chairSandbox = await ensureChairSandbox(cid)
    const distinctModels = await resolveDistinctModelPool(port, qid)

    const results = await Promise.all(pending.map((seat) => {
      const nid = seat.node_id
      const myR1No = r1NoByNode.get(nid) || 0
      const incomingR2Nos = r2Posts
        .filter((p) => (
          (Array.isArray(p.target_node_ids) && p.target_node_ids.includes(nid))
          || (myR1No > 0 && Array.isArray(p.reply_to_post_nos) && p.reply_to_post_nos.includes(myR1No))
        ))
        .map((p) => Number(p.post_no))
      const myR2 = r2Posts.find((p) => String(p.node_id || '') === nid)
      const visitedHosts = new Set()
      if (myR2) {
        for (const t of myR2.target_node_ids || []) visitedHosts.add(String(t))
        for (const rno of myR2.reply_to_post_nos || []) {
          const host = nodeByR1No.get(Number(rno))
          if (host) visitedHosts.add(host)
        }
      }
      const visitedBoothR2Nos = r2Posts
        .filter((p) => String(p.node_id || '') !== nid && visitedHosts.has(String(p.node_id || '')))
        .map((p) => Number(p.post_no))

      const prompt = buildPosterR3Message({
        cid,
        waveNo,
        sessionNo,
        seat,
        isAdvisor: seat.isAdvisor,
        roundNo,
        incomingR2Nos,
        visitedBoothR2Nos,
        humanAgenda,
        liveBanner,
      })
      return runSeatWithOneRetry(
        `${nid}@S${sessionNo}R3`,
        false,
        () => launchAcademicSeat({
          seat,
          sessionNo,
          stageTag: 'R3',
          prompt,
          chairSandbox,
          distinctModels,
          seatSignal: signal,
          archiveOnComplete: true,
        }),
        port,
      )
    }))
    if (results.some((r) => r?.isAbnormalEnd)) {
      return { advanced: false, reason: `s${sessionNo}_r3_abnormal_end` }
    }
    return {
      advanced: true,
      nextExpectedStatus: sessionNo === 1 ? 'SESSION1_MINUTES' : 'PORTFOLIO_COUNCIL',
    }
  }

  // ========================================================================
  // 4. SESSION1_MINUTES：library_chronicler 同会话两步接力写双纪要：
  //    ① 第一份《第一场详尽备忘录》（归档 + 专供独立算力小局）；
  //    ② 第二份 ~750 字《第二场互补轻导引》（专供第二场学术大厅，发布后自动切 S2）
  // ========================================================================
  if (status === 'SESSION1_MINUTES') {
    const chronSid = `gw-chron-${cid}-s1min`
    const hasMemo = Boolean(String(boardState?.session1_memo_md || '').trim())
    if (!hasMemo) {
      const r1Nos = collectPostsByRound(posts, 1).map((p) => Number(p.post_no))
      const r2Nos = collectPostsByRound(posts, 2).map((p) => Number(p.post_no))
      const r3Nos = collectPostsByRound(posts, 3).map((p) => Number(p.post_no))
      const memoPrompt = buildSession1MinutesChroniclerPrompt({ cid, qid, waveNo, r1Nos, r2Nos, r3Nos })
      const memoRes = await port.resumeOrSpawnAgent({
        role: 'library_chronicler',
        sessionId: chronSid,
        questionId: qid,
        conferenceId: cid,
        uiLabel: `[综述终稿官] ${qid} W${waveNo} 第一场备忘录`,
        shortTransaction: true,
        archiveOnComplete: false,
        signal,
        prompt: memoPrompt,
      })
      if (memoRes?.isAbnormalEnd) {
        return { advanced: false, reason: 'session1_memo_chronicler_abnormal_end', transientNetworkFailure: Boolean(memoRes.transientNetworkFailure) }
      }
    }

    // 紧接着复用同一会话（命中 KV Cache，无需重读 18 帖）生成约 750 字《第二场互补轻导引》
    const briefPrompt = buildSession2BriefChroniclerPrompt({ cid, qid, waveNo })
    const briefRes = await port.resumeOrSpawnAgent({
      role: 'library_chronicler',
      sessionId: chronSid,
      questionId: qid,
      conferenceId: cid,
      uiLabel: `[综述终稿官] ${qid} W${waveNo} 第二场轻导引`,
      shortTransaction: true,
      archiveOnComplete: true,
      signal,
      prompt: briefPrompt,
    })
    if (briefRes?.isAbnormalEnd) {
      return { advanced: false, reason: 'session2_brief_chronicler_abnormal_end', transientNetworkFailure: Boolean(briefRes.transientNetworkFailure) }
    }
    return { advanced: true, nextExpectedStatus: 'SESSION2_R1_POSTERS' }
  }

  // ========================================================================
  // 5. PORTFOLIO_COUNCIL：2 位从未在学术场发言的异构独立旁观建议官背靠背出谋划策
  // ========================================================================
  if (status === 'PORTFOLIO_COUNCIL') {
    const councils = (Array.isArray(boardState?.portfolio_advisors) ? boardState.portfolio_advisors : []).filter((c) => c?.node_id)
    const spoken = new Set(collectPostsByRound(posts, 7).map((p) => String(p.node_id || '')))
    const pending = councils.filter((c) => !spoken.has(c.node_id))
    if (pending.length === 0) {
      return { advanced: true, nextExpectedStatus: 'ADJUDICATING' }
    }
    const s1R3Nos = collectPostsByRound(posts, 3).map((p) => Number(p.post_no))
    const s2R3Nos = collectPostsByRound(posts, 6).map((p) => Number(p.post_no))
    const chairSandbox = await ensureChairSandbox(cid)
    const distinctModels = await resolveDistinctModelPool(port, qid)

    const results = await Promise.all(pending.map((seat, idx) => {
      const nid = String(seat.node_id)
      const prompt = buildPortfolioAdvisorMessage({
        cid,
        qid,
        waveNo,
        seat,
        s1R3Nos,
        s2R3Nos,
        session1MinutesMd: s1MemoMd,
        humanAgenda,
        liveBanner,
      })
      // 与学术场客座学者错开顺位，最大化异构制衡视角
      const agentOptions = pickHeterogeneousAgentOptions(distinctModels, idx + 1, seat.advisor_agent_options)
      return runSeatWithOneRetry(
        `${nid}@PORTFOLIO_COUNCIL`,
        true,
        (attempt) => port.resumeOrSpawnAgent({
          role: 'conference_chair',
          promptKey: 'portfolio_advisor',
          sessionId: attempt > 0 ? `gw-council-${cid}-${nid}-clean${attempt}` : `gw-council-${cid}-${nid}`,
          nodeId: nid,
          questionId: qid,
          conferenceId: cid,
          sandboxAbsPath: chairSandbox,
          allowedMcpOverride: PORTFOLIO_ADVISOR_MCP_TOOLS,
          agentOptions,
          uiLabel: `[算力旁观官] ${qid} W${waveNo} ${nid}`,
          shortTransaction: true,
          archiveOnComplete: true,
          signal,
          prompt,
        }),
        port,
      )
    }))
    if (results.some((r) => r?.isAbnormalEnd)) {
      return { advanced: false, reason: 'portfolio_council_abnormal_end' }
    }
    return { advanced: true, nextExpectedStatus: 'ADJUDICATING' }
  }

  // ========================================================================
  // 6. ADJUDICATING（双场三席制衡模式）：第 3 位无状态算力终局决策官一次性落槌
  // ========================================================================
  if (status === 'ADJUDICATING') {
    const s1R3Nos = collectPostsByRound(posts, 3).map((p) => Number(p.post_no))
    const s2R3Nos = collectPostsByRound(posts, 6).map((p) => Number(p.post_no))
    const adviceNos = collectPostsByRound(posts, 7).map((p) => Number(p.post_no))
    const chairSandbox = await ensureChairSandbox(cid)
    const prompt = buildPortfolioAdjudicatorMessage({
      cid,
      qid,
      waveNo,
      s1R3Nos,
      s2R3Nos,
      adviceNos,
      session1MinutesMd: s1MemoMd,
      humanAgenda,
      liveBanner,
    })
    const adjRes = await port.resumeOrSpawnAgent({
      role: 'conference_chair',
      promptKey: 'portfolio_adjudicator',
      sessionId: `gw-chair-${cid}-adjudicator`,
      questionId: qid,
      conferenceId: cid,
      sandboxAbsPath: chairSandbox,
      allowedMcpOverride: PORTFOLIO_ADJUDICATOR_MCP_TOOLS,
      uiLabel: `[算力决策官] ${qid} Wave ${waveNo} 终局落槌`,
      shortTransaction: true,
      archiveOnComplete: true,
      signal,
      prompt,
    })
    if (adjRes?.isAbnormalEnd) {
      return {
        advanced: false,
        reason: 'portfolio_adjudicator_abnormal_end',
        transientNetworkFailure: Boolean(adjRes.transientNetworkFailure),
      }
    }
    return { advanced: true, nextExpectedStatus: 'COMPLETED_OR_PENDING_HUMAN' }
  }

  return { advanced: false, reason: `dual_poster_status_${status}_no_action` }
}
