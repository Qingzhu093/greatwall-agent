/**
 * GreatWall v0.4.3-alpha.5 双大区真自由脉冲研讨会驱动器（WaveConferenceRunner）。
 *
 * 双大区同构演进（零妥协只读工作区 × 免陪跑反驳唤醒 × 78% 伴随上下文保护阀）：
 * - 学术区（ACADEMIC）：`ROUND_1_OPEN_POSTS`（NGT 盲发）-> `FREE_DISCUSSION`（第 2 轮强制全员；第 3 轮起免陪跑 + 反驳唤醒，默认上限 10 轮）
 *   -> `CHAIR_MODERATION` <-> `FOLLOWUP_DEBATE`（上限 2 轮）-> `ADVANCE_TO_PORTFOLIO`；
 * - 算力区（PORTFOLIO）：`PORTFOLIO_DISCUSSION`（第 1 轮全员独立提案；第 2 轮强制全员互评；第 3 轮起同构免陪跑 + 反驳唤醒）
 *   -> `PORTFOLIO_MODERATION` <-> `PORTFOLIO_FOLLOWUP`（上限 1 轮）-> `CONVERGE_TO_COMMUNIQUE`；
 * - 终局裁决：`ADJUDICATING`（主席在专属只读工作区签发 11 类正交动作公报；凡含 `CONVERGE_SUBPROBLEM` 无论是否 `AUTOPILOT` 一律挂起 `PENDING_HUMAN_APPROVAL`）。
 * @module dsh-greatwall-v6up/orchestrator/wave_conference_runner
 */
import fs from 'node:fs'
import path from 'node:path'
import { CHAIR_MODERATION_MCP_TOOLS, SEALED_COMPANION_CONFERENCE_TOOLS, formatNodeSessionTitle } from '../prompts.js'
import {
  buildAcademicChairModerationPrompt,
  buildAcademicFreePrompt,
  buildAcademicR1Prompt,
  buildAdjudicatingPrompt,
  buildFollowupPrompt,
  buildPersonalFocusPrompt,
  buildPortfolioChairModerationPrompt,
  buildPortfolioDiscussionPrompt,
} from './wave_conference_prompts.js'
import { advanceDualPosterConference, isDualPosterConference } from './wave_poster_runner.js'

function safeJsonParse(raw, fallback) {
  if (raw && typeof raw === 'object') return raw
  try {
    return JSON.parse(String(raw || ''))
  } catch {
    return fallback
  }
}

function collectRoundPosts(boardState, ledger, roundNo) {
  const posts = Array.isArray(boardState?.posts) && boardState.posts.length > 0 ? boardState.posts : ledger
  return (Array.isArray(posts) ? posts : []).filter((item) => Number(item?.round) === Number(roundNo))
}

function formatLiveConferenceBanner(liveSummary) {
  if (!liveSummary || typeof liveSummary !== 'object') return ''
  const coreIds = Array.isArray(liveSummary.core_l3_ids) ? liveSummary.core_l3_ids : []
  const l2Count = Number(liveSummary.l2_count || 0)
  const inFlight = Number(liveSummary.in_flight_stage2_core || 0)
  const fams = Array.isArray(liveSummary.families) ? liveSummary.families : []
  const famLine = fams.length > 0
    ? fams.map((f) => `${f.family_id}(slots=${f.slot_quota ?? 0}, open_leads=${f.open_frontier_leads_count ?? f.open_leads ?? 0}, revise_leads=${f.open_revise_leads_count ?? 0}, l3=${f.core_l3_count ?? f.core_l3 ?? 0})`).join(' | ')
    : ''
  return [
    '### 实时动态看板（刚于本轮前刷新 · 以此处与最新馆藏查询为准，勿沿用开会前的陈旧数字）',
    `- 当前在役 CORE L3：**${Number(liveSummary.core_l3_count ?? coreIds.length)}** 篇${coreIds.length ? ` (${coreIds.join(', ')})` : ''} | L2 反例库：**${l2Count}** 篇 | 在途 Stage 2 核心审稿：**${inFlight}** 篇`,
    famLine ? `- 各树实时状态：${famLine}` : '',
  ].filter(Boolean).join('\n')
}

export class WaveConferenceRunner {
  constructor(port) {
    this.port = port
  }

  /** 解析参会伴随的原隔离工作树路径（优先 participant.worktree_abs_path，兼容老会议快照兜底查 worktrees/<nid>）。 */
  _resolveParticipantWorktree(p) {
    const direct = String(p?.worktree_abs_path || '').trim()
    if (direct) return direct
    const nid = String(p?.node_id || '').trim()
    const ws = String(this.port?.workspaceRoot || '').trim()
    if (nid && ws) {
      const fallback = path.join(ws, 'worktrees', nid)
      if (fs.existsSync(fallback)) return fallback
    }
    return ''
  }

  /** 为研讨会主席幂等装配专属只读工作区 `$PLUGIN_DATA/workspaces/<ws_hash>/conference_sandboxes/<conf_id>/`。 */
  async _ensureChairSandbox(cid) {
    if (typeof this.port?.control !== 'function') return ''
    try {
      const staged = await this.port.control('control_plane/stage_conference_sandbox', {
        workspace_root: this.port.workspaceRoot,
        conference_id: cid,
      })
      return String(staged?.data?.sandbox_abs_path || '').trim()
    } catch {
      return ''
    }
  }

  /**
   * 78% 伴随上下文保护阀：每轮自由讨论唤醒前检查待发言伴随会话上下文占用占比；
   * 若触及阈值则保护性交棒主席主持态（绝不强杀、不丢已发帖）。
   */
  async _checkContextGuardAndDefer(cid, pendingParticipants, section) {
    if (typeof this.port?.getSessionContextPct !== 'function' || typeof this.port?.control !== 'function') {
      return false
    }
    const guardPct = Number(this.port.getWaveCompanionContextGuardPct?.() ?? 0.78)
    const triggered = []
    for (const p of pendingParticipants) {
      const compSid = String(p.companion_session_id || `gw-comp-${p.node_id}`)
      let pct = 0
      try {
        pct = Number(await this.port.getSessionContextPct(compSid)) || 0
      } catch {
        pct = 0
      }
      if (pct >= guardPct) {
        triggered.push({ node_id: p.node_id, session_id: compSid, context_pct: Number(pct.toFixed(4)) })
      }
    }
    if (triggered.length === 0) return false
    try {
      const res = await this.port.control('control_plane/force_conference_moderation', {
        workspace_root: this.port.workspaceRoot,
        conference_id: cid,
        reason: `COMPANION_CONTEXT_GUARD_${Math.round(guardPct * 100)}PCT`,
        triggered_nodes: triggered,
      })
      this.port.recordEvent?.('wave_companion_context_guard_triggered', {
        conferenceId: cid,
        section,
        guardPct,
        triggered,
        toStatus: res?.data?.status || null,
      })
      return Boolean(res?.ok && res?.data?.transitioned)
    } catch {
      return false
    }
  }

  /**
   * 根据研讨会当前状态幂等推进一步（支持宿主重启后从任意阶段断点续跑）。
   * @param {object} conf wave_conferences 表快照对象
   * @param {AbortSignal | null} signal
   */
  async advanceConference(conf, signal = null) {
    if (!conf?.conference_id) return { advanced: false, reason: 'missing_conference' }
    if (signal?.aborted) return { advanced: false, reason: 'aborted' }

    const cid = String(conf.conference_id)
    const qid = String(conf.question_id || '')
    const waveNo = Number(conf.wave_no || 1)
    const status = String(conf.status || '')
    const chairSid = String(conf.chair_session_id || `gw-chair-${cid}`)

    const participants = Array.isArray(conf.participant_nodes)
      ? conf.participant_nodes
      : safeJsonParse(conf.participant_nodes_json, [])
    let agenda = safeJsonParse(conf.agenda_json, {})
    const ledger = safeJsonParse(conf.critiques_ledger_json, [])
    const boardState = safeJsonParse(conf.board_state_json, {})

    // v0.4.3-alpha.6：每次推进一步前先动态刷新会议实时硬账本（修补会中已有新 L3/L2 过审但代表仍背诵开会前旧快照的 Bug）
    let liveBanner = ''
    if (typeof this.port?.control === 'function' && !new Set(['COMPLETED', 'FAILED', 'CANCELLED']).has(status)) {
      const refRes = await this.port.control('control_plane/refresh_conference_snapshot', {
        workspace_root: this.port.workspaceRoot,
        conference_id: cid,
      }).catch(() => null)
      if (refRes?.ok && refRes?.data) {
        if (refRes.data.agenda && typeof refRes.data.agenda === 'object') {
          agenda = { ...agenda, ...refRes.data.agenda }
        }
        if (typeof refRes.data.human_agenda_md === 'string' && refRes.data.human_agenda_md.trim()) {
          agenda = { ...agenda, human_agenda_md: refRes.data.human_agenda_md.trim() }
        }
        liveBanner = formatLiveConferenceBanner(refRes.data.live_summary)
      }
    }

    // v0.4.4-alpha.1：双场无主席学术海报研讨会 + 三席独立旁观算力制衡统一委托至 wave_poster_runner
    if (isDualPosterConference(status, boardState)) {
      return advanceDualPosterConference({
        port: this.port,
        conf,
        participants,
        agenda,
        ledger,
        boardState,
        liveBanner,
        resolveParticipantWorktree: (p) => this._resolveParticipantWorktree(p),
        ensureChairSandbox: (c) => this._ensureChairSandbox(c),
        signal,
      })
    }

    const sectionMaxRounds = Math.max(
      2,
      Math.min(16, Number(boardState.section_max_rounds || boardState.max_discussion_rounds || agenda.section_max_rounds || 10)),
    )
    const humanAgendaRaw = String(agenda.human_agenda_md || conf.human_agenda_md || '').trim()
    const humanAgendaBanner = humanAgendaRaw
      ? `### ⚠️ 人类研究者 / 总控特别议题（须全员直面回应，勿忽略）\n${humanAgendaRaw}`
      : ''
    const academicAgendaText = [
      humanAgendaBanner,
      liveBanner,
      ...(agenda.academic_agenda ?? agenda.questions ?? []),
      agenda.streetlight_warning,
      agenda.saturation_signal,
    ].filter(Boolean).join('\n\n')
    const portfolioAgendaText = [
      humanAgendaBanner,
      liveBanner,
      ...(agenda.portfolio_agenda ?? []),
      agenda.saturation_signal,
    ].filter(Boolean).join('\n\n')

    // ======================================================================
    // 一、学术区（ACADEMIC）第 1 轮：NGT 背靠背独立亮牌
    // ======================================================================
    if (status === 'ROUND_1_OPEN_POSTS' || status === 'ROUND_1_CRITIQUE') {
      const alreadySpoken = new Set(collectRoundPosts(boardState, ledger, 1).map((item) => item.node_id))
      const pending = participants.filter((p) => !alreadySpoken.has(p.node_id))
      const results = await Promise.all(pending.map((p) => {
        const nid = p.node_id
        const bid = p.branch_id
        const compSid = String(p.companion_session_id || `gw-comp-${nid}`)
        return this.port.resumeOrSpawnAgent({
          role: 'lineage_companion',
          sessionId: compSid,
          nodeId: nid,
          branchId: bid,
          questionId: qid,
          conferenceId: cid,
          cwd: this._resolveParticipantWorktree(p),
          uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: qid, nodeId: nid, suffix: `学术W${waveNo}R1` }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: buildAcademicR1Prompt({
            cid,
            qid,
            waveNo,
            p,
            participants,
            agendaText: academicAgendaText,
            corePythonRoot: this.port?.corePythonRoot || '',
          }),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: 'round_1_abnormal_end' }
      }
      return { advanced: true, nextExpectedStatus: 'FREE_DISCUSSION' }
    }

    // ======================================================================
    // 二、学术区（ACADEMIC）第 2 轮强制全员 + 第 3 轮起真自由讨论（免陪跑 + 反驳唤醒）
    // ======================================================================
    if (status === 'FREE_DISCUSSION' || status === 'ROUND_2_PEER_REPLIES' || status === 'ROUND_2_REBUTTAL') {
      const curRound = Math.max(2, Number(boardState.current_round_no || 2))
      const sectionRound = Math.max(2, Number(boardState.section_round || curRound))
      const alreadySpoken = new Set(collectRoundPosts(boardState, ledger, curRound).map((item) => item.node_id))
      const activeSet = sectionRound <= 2
        ? new Set(participants.map((p) => p.node_id))
        : new Set(
            Array.isArray(boardState.active_speakers) && boardState.active_speakers.length > 0
              ? boardState.active_speakers
              : participants.map((p) => p.node_id),
          )
      const pending = participants.filter((p) => activeSet.has(p.node_id) && !alreadySpoken.has(p.node_id))
      if (sectionRound >= 3 && pending.length > 0 && await this._checkContextGuardAndDefer(cid, pending, 'ACADEMIC')) {
        return { advanced: true, nextExpectedStatus: 'CHAIR_MODERATION', reason: 'context_guard_78pct' }
      }
      const wokenSet = new Set(Array.isArray(boardState.woken_targets) ? boardState.woken_targets : [])
      const readyNodes = Array.isArray(boardState.ready_nodes) ? boardState.ready_nodes : []

      const results = await Promise.all(pending.map((p) => {
        const nid = p.node_id
        const bid = p.branch_id
        const compSid = String(p.companion_session_id || `gw-comp-${nid}`)
        const peerIds = participants.filter((x) => x.node_id !== nid).map((x) => x.node_id)
        return this.port.resumeOrSpawnAgent({
          role: 'lineage_companion',
          sessionId: compSid,
          nodeId: nid,
          branchId: bid,
          questionId: qid,
          conferenceId: cid,
          cwd: this._resolveParticipantWorktree(p),
          uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: qid, nodeId: nid, suffix: `学术W${waveNo}R${sectionRound}` }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: buildAcademicFreePrompt({
            cid,
            waveNo,
            p,
            curRound,
            sectionRound,
            sectionMaxRounds,
            peerIds,
            isWoken: wokenSet.has(nid),
            wokenTargets: [...wokenSet],
            readyNodes,
            agendaText: academicAgendaText,
          }),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: `academic_free_r${curRound}_abnormal_end` }
      }
      return { advanced: true, nextExpectedStatus: sectionRound >= sectionMaxRounds ? 'CHAIR_MODERATION' : 'FREE_DISCUSSION' }
    }

    // ======================================================================
    // 三、学术区主席控场（CHAIR_MODERATION：CONTINUE_DEBATE <=2 轮 或 ADVANCE_TO_PORTFOLIO）
    // ======================================================================
    if (status === 'CHAIR_MODERATION') {
      const used = Number(boardState.followup_rounds_used || 0)
      const chairSandbox = await this._ensureChairSandbox(cid)
      const chairRes = await this.port.resumeOrSpawnAgent({
        role: 'conference_chair',
        sessionId: chairSid,
        questionId: qid,
        conferenceId: cid,
        sandboxAbsPath: chairSandbox,
        allowedMcpOverride: CHAIR_MODERATION_MCP_TOOLS,
        uiLabel: `[研讨会主席] ${qid} Wave ${waveNo} 学术控场`,
        shortTransaction: false,
        archiveOnComplete: false,
        signal,
        prompt: buildAcademicChairModerationPrompt({
          cid,
          waveNo,
          used,
          participants,
          agendaText: academicAgendaText,
          contextGuardTriggered: Boolean(boardState.context_guard_triggered),
        }),
      })
      if (chairRes?.isAbnormalEnd) {
        return { advanced: false, reason: 'chair_academic_moderation_abnormal_end', transientNetworkFailure: Boolean(chairRes.transientNetworkFailure) }
      }
      return { advanced: true, nextExpectedStatus: 'FOLLOWUP_OR_PORTFOLIO' }
    }

    // ======================================================================
    // 四、学术区 / 算力区多焦点定向点穴追辩（FOLLOWUP_DEBATE / PORTFOLIO_FOLLOWUP）
    // ======================================================================
    if (status === 'FOLLOWUP_DEBATE' || status === 'PORTFOLIO_FOLLOWUP') {
      const section = status === 'PORTFOLIO_FOLLOWUP' ? 'PORTFOLIO' : 'ACADEMIC'
      const curRound = Number(boardState.current_round_no || 3)
      const pendingTargets = Array.isArray(boardState.pending_followup_targets) ? boardState.pending_followup_targets : []
      const respondedSet = new Set(Array.isArray(boardState.responded_followup_targets) ? boardState.responded_followup_targets : [])
      const partByNode = new Map(participants.map((p) => [p.node_id, p]))
      const todo = pendingTargets.filter((nid) => !respondedSet.has(nid) && partByNode.has(nid))

      const results = await Promise.all(todo.map((nid) => {
        const p = partByNode.get(nid)
        const bid = p.branch_id
        const compSid = String(p.companion_session_id || `gw-comp-${nid}`)
        const personalFocus = buildPersonalFocusPrompt(nid, boardState)
        return this.port.resumeOrSpawnAgent({
          role: 'lineage_companion',
          sessionId: compSid,
          nodeId: nid,
          branchId: bid,
          questionId: qid,
          conferenceId: cid,
          cwd: this._resolveParticipantWorktree(p),
          uiLabel: formatNodeSessionTitle('lineage_companion', {
            questionId: qid,
            nodeId: nid,
            suffix: `${section === 'PORTFOLIO' ? '算力质询' : '学术质询'}W${waveNo}R${curRound}`,
          }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: buildFollowupPrompt({ cid, waveNo, nid, bid, curRound, section, personalFocus, liveBanner, humanAgendaBanner }),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: `${status.toLowerCase()}_${curRound}_abnormal_end` }
      }
      return {
        advanced: true,
        nextExpectedStatus: section === 'PORTFOLIO' ? 'PORTFOLIO_MODERATION' : 'CHAIR_MODERATION',
      }
    }

    // ======================================================================
    // 五、算力区（PORTFOLIO）第 1-2 轮强制全员 + 第 3 轮起真自由讨论（免陪跑 + 反驳唤醒）
    // ======================================================================
    if (status === 'PORTFOLIO_DISCUSSION') {
      const curRound = Math.max(1, Number(boardState.current_round_no || 3))
      const sectionRound = Math.max(1, Number(boardState.section_round || 1))
      const alreadySpoken = new Set(collectRoundPosts(boardState, ledger, curRound).map((item) => item.node_id))
      const activeSet = sectionRound <= 2
        ? new Set(participants.map((p) => p.node_id))
        : new Set(
            Array.isArray(boardState.active_speakers) && boardState.active_speakers.length > 0
              ? boardState.active_speakers
              : participants.map((p) => p.node_id),
          )
      const pending = participants.filter((p) => activeSet.has(p.node_id) && !alreadySpoken.has(p.node_id))
      if (sectionRound >= 3 && pending.length > 0 && await this._checkContextGuardAndDefer(cid, pending, 'PORTFOLIO')) {
        return { advanced: true, nextExpectedStatus: 'PORTFOLIO_MODERATION', reason: 'context_guard_78pct' }
      }
      const wokenSet = new Set(Array.isArray(boardState.woken_targets) ? boardState.woken_targets : [])
      const readyNodes = Array.isArray(boardState.ready_nodes) ? boardState.ready_nodes : []
      const academicMinutes = String(boardState.academic_minutes_md || conf.minutes_md || '').trim()

      const results = await Promise.all(pending.map((p) => {
        const nid = p.node_id
        const bid = p.branch_id
        const compSid = String(p.companion_session_id || `gw-comp-${nid}`)
        const peerIds = participants.filter((x) => x.node_id !== nid).map((x) => x.node_id)
        return this.port.resumeOrSpawnAgent({
          role: 'lineage_companion',
          sessionId: compSid,
          nodeId: nid,
          branchId: bid,
          questionId: qid,
          conferenceId: cid,
          cwd: this._resolveParticipantWorktree(p),
          uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: qid, nodeId: nid, suffix: `算力W${waveNo}R${sectionRound}` }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: buildPortfolioDiscussionPrompt({
            cid,
            waveNo,
            p,
            curRound,
            sectionRound,
            sectionMaxRounds,
            peerIds,
            isWoken: wokenSet.has(nid),
            readyNodes,
            academicMinutes,
            portfolioAgendaText,
            participants,
          }),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: `portfolio_r${curRound}_abnormal_end` }
      }
      return {
        advanced: true,
        nextExpectedStatus: sectionRound >= sectionMaxRounds ? 'PORTFOLIO_MODERATION' : 'PORTFOLIO_DISCUSSION',
      }
    }

    // ======================================================================
    // 六、算力区主席控场（PORTFOLIO_MODERATION：CONTINUE_DEBATE <=1 轮 或 CONVERGE_TO_COMMUNIQUE）
    // ======================================================================
    if (status === 'PORTFOLIO_MODERATION') {
      const used = Number(boardState.portfolio_followup_rounds_used || 0)
      const chairSandbox = await this._ensureChairSandbox(cid)
      const chairRes = await this.port.resumeOrSpawnAgent({
        role: 'conference_chair',
        sessionId: chairSid,
        questionId: qid,
        conferenceId: cid,
        sandboxAbsPath: chairSandbox,
        allowedMcpOverride: CHAIR_MODERATION_MCP_TOOLS,
        uiLabel: `[研讨会主席] ${qid} Wave ${waveNo} 算力控场`,
        shortTransaction: false,
        archiveOnComplete: false,
        signal,
        prompt: buildPortfolioChairModerationPrompt({
          cid,
          waveNo,
          used,
          participants,
          portfolioAgendaText,
          contextGuardTriggered: Boolean(boardState.context_guard_triggered),
        }),
      })
      if (chairRes?.isAbnormalEnd) {
        return { advanced: false, reason: 'chair_portfolio_moderation_abnormal_end', transientNetworkFailure: Boolean(chairRes.transientNetworkFailure) }
      }
      return { advanced: true, nextExpectedStatus: 'PORTFOLIO_FOLLOWUP_OR_ADJUDICATING' }
    }

    // ======================================================================
    // 七、终局公报签发（ADJUDICATING：11 类正交动作 + 方案 ② 人类收敛硬审批）
    // ======================================================================
    if (status === 'ADJUDICATING') {
      const chairSandbox = await this._ensureChairSandbox(cid)
      const chairRes = await this.port.resumeOrSpawnAgent({
        role: 'conference_chair',
        sessionId: chairSid,
        questionId: qid,
        conferenceId: cid,
        sandboxAbsPath: chairSandbox,
        uiLabel: `[研讨会主席] ${qid} Wave ${waveNo} 签发公报`,
        shortTransaction: true,
        archiveOnComplete: true,
        signal,
        prompt: buildAdjudicatingPrompt({
          cid,
          waveNo,
          agendaText: academicAgendaText,
          portfolioAgendaText,
        }),
      })
      if (chairRes?.isAbnormalEnd) {
        return { advanced: false, reason: 'chair_adjudicating_abnormal_end', transientNetworkFailure: Boolean(chairRes.transientNetworkFailure) }
      }
      return { advanced: true, nextExpectedStatus: 'COMPLETED_OR_PENDING_HUMAN' }
    }

    return { advanced: false, reason: `status_${status}_no_action` }
  }
}
