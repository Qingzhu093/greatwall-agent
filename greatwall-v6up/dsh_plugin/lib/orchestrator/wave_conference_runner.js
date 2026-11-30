/**
 * GreatWall v0.3.3 脉冲研讨会确定性驱动器（WaveConferenceRunner）。
 *
 * 新状态机（彻底取消旧 `SURVEY_REFRESHING` 中场综述拍，全程支持宿主重启断点续跑）：
 * 1. `ROUND_1_OPEN_POSTS`（兼容旧 `ROUND_1_CRITIQUE`）：唤醒所有尚未发首帖的参会已封存伴随
 *    （挂载 `SEALED_COMPANION_CONFERENCE_TOOLS` 只读 6 工具 + `conferenceId`），先跨树查馆再自由挂帖（<=6000 字）；
 * 2. `ROUND_2_PEER_REPLIES`（兼容旧 `ROUND_2_REBUTTAL`）：全员自由跟帖互评（`reply_to_post_nos`）；
 * 3. `CHAIR_MODERATION`：唤醒 `conference_chair`（传 `conferenceId`）审阅共享看板并调用 `moderate_conference_round`；
 * 4. `FOLLOWUP_DEBATE`：仅唤醒 `board_state.pending_followup_targets` 中被点名末端围绕 `current_focus_md` 答辩，答毕自动回弹 `CHAIR_MODERATION`；
 * 5. `ADJUDICATING`：原地 `resume` 同一 `gw-chair-<conference_id>` 对照硬账本三大件与讨论看板直接签发三段式《研讨会公报》（`submit_conference_verdict`）。
 * @module dsh-greatwall-v6up/orchestrator/wave_conference_runner
 */
import { SEALED_COMPANION_CONFERENCE_TOOLS, formatNodeSessionTitle } from '../prompts.js'

function safeJsonParse(raw, fallback) {
  if (raw && typeof raw === 'object') return raw
  try {
    return JSON.parse(String(raw || ''))
  } catch {
    return fallback
  }
}

export class WaveConferenceRunner {
  constructor(port) {
    this.port = port
  }

  /**
   * 根据脉冲研讨会当前状态推进一步（幂等可重入，支持重启后从任意一拍续跑）。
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
    const agenda = safeJsonParse(conf.agenda_json, {})
    const ledger = safeJsonParse(conf.critiques_ledger_json, [])
    const boardState = safeJsonParse(conf.board_state_json, {})
    const agendaText = [
      ...(agenda.questions ?? []),
      agenda.human_agenda_md,
      agenda.streetlight_warning,
      agenda.saturation_signal,
    ].filter(Boolean).join('\n')

    // 1) Round 1：全员跨树查馆后自由挂首帖（<=6000 字）
    if (status === 'ROUND_1_OPEN_POSTS' || status === 'ROUND_1_CRITIQUE') {
      const alreadySpoken = new Set(ledger.filter((item) => Number(item.round) === 1).map((item) => item.node_id))
      const pending = participants.filter((p) => !alreadySpoken.has(p.node_id))
      const results = await Promise.all(pending.map((p) => {
        const nid = p.node_id
        const bid = p.branch_id
        // 物理隔离每场研讨会的参会会话 ID（避免继承探索期数十 KB PRE_SPAWN/HANDOFF 历史包袱，彻底杜绝 Wave 3+ 打满 360k 窗口）
        const compSid = `gw-comp-${nid}-${cid}`
        return this.port.resumeOrSpawnAgent({
          role: 'lineage_companion',
          sessionId: compSid,
          nodeId: nid,
          branchId: bid,
          questionId: qid,
          conferenceId: cid,
          uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: qid, nodeId: nid, suffix: `研讨W${waveNo}R1` }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: [
            `【脉冲研讨会 Wave ${waveNo} · 第 1 轮自由挂帖（ROUND_1_OPEN_POSTS）】`,
            agendaText,
            `你以封存前线末端 ${nid}（学派树 ${p.family_id || 'unknown'}）代表参会（本场全部参会末端席位：${JSON.stringify(participants.map((x) => x.node_id))}）。`,
            `1) 先调 get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT") 与 query_library_catalog(question_id="${qid}", node_id="${nid}")；若本子题存在他树 L3/L2 馆藏，必须先调用 get_library_entry 查阅至少 1 篇他树馆藏（注意：正文已直接包含在 get_library_entry 返回体中，如需读胶囊附件仅传 capsule_files 中列出的真实文件路径，勿传 SQL 列名）；`,
            `2) 随后调用 submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=1, speech_act="PROPOSE_AND_SELF_AUDIT", target_node_ids=[仅限本场其他参会末端ID], statement_md="...", unverified_ideas=[...]) 发布首帖（<=6000 字）：交代实证底座、核心瓶颈、自查失效边界，并把未经验证的构想放入 unverified_ideas。`,
          ].join('\n'),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: 'round_1_abnormal_end' }
      }
      return { advanced: true, nextExpectedStatus: 'ROUND_2_PEER_REPLIES' }
    }

    // 2) Round 2：全员同行自由跟帖互评（reply_to_post_nos）
    if (status === 'ROUND_2_PEER_REPLIES' || status === 'ROUND_2_REBUTTAL') {
      const alreadySpoken = new Set(ledger.filter((item) => Number(item.round) === 2).map((item) => item.node_id))
      const pending = participants.filter((p) => !alreadySpoken.has(p.node_id))
      const results = await Promise.all(pending.map((p) => {
        const nid = p.node_id
        const bid = p.branch_id
        // 物理隔离每场研讨会的参会会话 ID（避免继承探索期数十 KB PRE_SPAWN/HANDOFF 历史包袱，彻底杜绝 Wave 3+ 打满 360k 窗口）
        const compSid = `gw-comp-${nid}-${cid}`
        return this.port.resumeOrSpawnAgent({
          role: 'lineage_companion',
          sessionId: compSid,
          nodeId: nid,
          branchId: bid,
          questionId: qid,
          conferenceId: cid,
          uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: qid, nodeId: nid, suffix: `研讨W${waveNo}R2` }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: [
            `【脉冲研讨会 Wave ${waveNo} · 第 2 轮同行自由跟帖（ROUND_2_PEER_REPLIES）】`,
            agendaText,
            `请调用 get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT") 阅读全部第 1 轮挂帖（含帖号 #post_no），并按需查馆交叉核对。`,
            `随后调用 submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=2, reply_to_post_nos=[...], target_node_ids=[仅填本场其他参会末端ID：${participants.filter((x) => x.node_id !== nid).map((x) => x.node_id).join(', ')}], speech_act="CRITIQUE_SEAM|ENDORSE_AND_OFFER|WARN_STREETLIGHT|CONFIRM_TAKEAWAY", statement_md="...") 提交 <=6000 字跟帖，直击接口缝隙、跨树嫁接机会或反路灯警示。`,
          ].join('\n'),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: 'round_2_abnormal_end' }
      }
      return { advanced: true, nextExpectedStatus: 'CHAIR_MODERATION' }
    }

    // 3) 主持人中段调度：定向点名 1–3 名末端追辩（<=3 轮）或收敛直入 ADJUDICATING
    if (status === 'CHAIR_MODERATION') {
      const used = Number(boardState.followup_rounds_used || 0)
      await this.port.resumeOrSpawnAgent({
        role: 'conference_chair',
        sessionId: chairSid,
        questionId: qid,
        conferenceId: cid,
        uiLabel: `[研讨会主持] ${qid} Wave ${waveNo} 调度`,
        shortTransaction: false,
        archiveOnComplete: false,
        signal,
        prompt: [
          `【脉冲研讨会 Wave ${waveNo} · 主持人中段调度（CHAIR_MODERATION，已追辩 ${used}/3 轮）】`,
          `请调用 get_conference_dossier(conference_id="${cid}") 审阅硬账本三大件、确定性状态盘与共享看板全部帖子。`,
          used < 3
            ? `若关键接口冲突或跨树嫁接细节尚未厘清，调用 moderate_conference_round(conference_id="${cid}", decision="CONTINUE_DEBATE", target_node_ids=[1~3个末端], focus_md="...") 点名定向追辩；若信息已充分，调用 moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...") 直接收敛进入 ADJUDICATING。`
            : `追辩轮次已达上限 3/3，请直接调用 moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...") 收敛进入 ADJUDICATING 签发公报。`,
        ].join('\n'),
      })
      return { advanced: true, nextExpectedStatus: 'FOLLOWUP_OR_ADJUDICATING' }
    }

    // 4) 定向追辩轮次：仅唤醒被点名的 1–3 名末端围绕 focus_md 答辩
    if (status === 'FOLLOWUP_DEBATE') {
      const curRound = Number(boardState.current_round_no || 3)
      const pendingTargets = Array.isArray(boardState.pending_followup_targets) ? boardState.pending_followup_targets : []
      const respondedSet = new Set(Array.isArray(boardState.responded_followup_targets) ? boardState.responded_followup_targets : [])
      const focusMd = String(boardState.current_focus_md || '请围绕主持人点名焦点给出实证回应。')
      const partByNode = new Map(participants.map((p) => [p.node_id, p]))
      const todo = pendingTargets.filter((nid) => !respondedSet.has(nid) && partByNode.has(nid))

      const results = await Promise.all(todo.map((nid) => {
        const p = partByNode.get(nid)
        const bid = p.branch_id
        const compSid = `gw-comp-${nid}-${cid}`
        return this.port.resumeOrSpawnAgent({
          role: 'lineage_companion',
          sessionId: compSid,
          nodeId: nid,
          branchId: bid,
          questionId: qid,
          conferenceId: cid,
          uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: qid, nodeId: nid, suffix: `追辩W${waveNo}R${curRound}` }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: [
            `【脉冲研讨会 Wave ${waveNo} · 定向追辩第 ${curRound} 轮（FOLLOWUP_DEBATE）】`,
            `主持人点名焦点：\n${focusMd}`,
            `请调用 get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT") 查看最新讨论看板，再调用 submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, speech_act="CRITIQUE_SEAM|ENDORSE_AND_OFFER|WARN_STREETLIGHT|CONFIRM_TAKEAWAY", reply_to_post_nos=[...], statement_md="...") 精准回应（<=6000 字）。`,
          ].join('\n'),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: `followup_${curRound}_abnormal_end` }
      }
      return { advanced: true, nextExpectedStatus: 'CHAIR_MODERATION' }
    }

    // 5) 最终拍板：原地 resume 同一 gw-chair-<conference_id> 签发三段式《研讨会公报》
    if (status === 'ADJUDICATING') {
      await this.port.resumeOrSpawnAgent({
        role: 'conference_chair',
        sessionId: chairSid,
        questionId: qid,
        conferenceId: cid,
        uiLabel: `[研讨会主持] ${qid} Wave ${waveNo} 签发公报`,
        shortTransaction: true,
        archiveOnComplete: true,
        signal,
        prompt: [
          `【脉冲研讨会 Wave ${waveNo} · 签发三段式《研讨会公报》（ADJUDICATING）】`,
          `请先调用 get_conference_dossier(conference_id="${cid}") 核对三大硬账本件（原始判据对照卡、方法树槽位矩阵、饱和与路灯信号灯）与确定性状态盘，再调用 submit_conference_verdict(conference_id="${cid}", communique_public_md="...", tree_mandates={...}, node_takeaways={...}, actions=[...], rationale_md="...") 签发公报。`,
          `严守四道 Pre-flight 硬门禁：总槽位 sum(slot_quota) <= M、保护期内与开会后新出 L3 树禁归档、禁复活 ARCHIVED 死树、真跨树合体双亲不同树、饱和收敛排他。`,
        ].join('\n'),
      })
      return { advanced: true, nextExpectedStatus: 'COMPLETED_OR_PENDING_HUMAN' }
    }

    return { advanced: false, reason: `status_${status}_no_action` }
  }
}
