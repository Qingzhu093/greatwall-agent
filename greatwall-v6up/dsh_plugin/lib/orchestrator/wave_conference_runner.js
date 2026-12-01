/**
 * GreatWall v0.4 通用科学共同体研讨会驱动器（WaveConferenceRunner）。
 *
 * 设计哲学（深度融合 The Station × Cogentic × OpenAI CDC × ACL Diversity Collapse）：
 * 1. 任务无关的科学认识论议题：剥离对任何特定学科或标量分数的预设，同等优雅地驾驭纯数学定理证明、开放机理探索与算法极值建模；
 * 2. 第 1 轮严格执行 NGT 背靠背独立立论（全场代表收齐前互不可见他人本轮发言，斩断先发言锚定级联与客套附和）；
 * 3. 第 2 轮聚焦横向共享盲点侦测、穿透术语识破隐性同构与成熟的跨学派思想嫁接；
 * 4. 主席遵循 No Domain Prejudice 原则：按底层思想流派治理研究组合，严禁低层技术微操。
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
    const agenda = safeJsonParse(conf.agenda_json, {})
    const ledger = safeJsonParse(conf.critiques_ledger_json, [])
    const boardState = safeJsonParse(conf.board_state_json, {})
    const agendaText = [
      ...(agenda.questions ?? []),
      agenda.human_agenda_md,
      agenda.streetlight_warning,
      agenda.saturation_signal,
    ].filter(Boolean).join('\n')

    // 1) Round 1：NGT 背靠背独立学派立论（机制、精确失效范围与反吸引子诚实自省）
    if (status === 'ROUND_1_OPEN_POSTS' || status === 'ROUND_1_CRITIQUE') {
      const alreadySpoken = new Set(ledger.filter((item) => Number(item.round) === 1).map((item) => item.node_id))
      const pending = participants.filter((p) => !alreadySpoken.has(p.node_id))
      const results = await Promise.all(pending.map((p) => {
        const nid = p.node_id
        const bid = p.branch_id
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
            `【科学共同体研讨会 Wave ${waveNo} · 第 1 轮独立学派立论（ROUND_1_OPEN_POSTS · NGT 背靠背盲发）】`,
            agendaText,
            `你代表学派树 ${p.family_id || 'unknown'} 的独立活跃分支 ${nid} 出席研讨会（本场参会代表席位：${JSON.stringify(participants.map((x) => x.node_id))}；本轮为背靠背独立亮牌阶段，全场收齐前互不可见本轮发言）。`,
            `请先调用 get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT") 与 get_library_overview(question_id="${qid}", node_id="${nid}", conference_id="${cid}") 审阅本分支微仓库、三书架馆藏与《馆藏生态地图》（若馆内已有他树 CORE L3 或 L2 反例，请用 get_library_entry 查阅相关条目）。`,
            `随后调用 submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=1, speech_act="PROPOSE_AND_SELF_AUDIT", target_node_ids=[], statement_md="...", unverified_ideas=[...])，以简洁清晰的学术语言独立阐述以下四点（切忌空泛进度汇报或堆砌底层工程细节）：`,
            `- **核心科学对象与实质认知增量**：本分支依托怎样的底层概念框架、数学表征或构造机制（而非表面术语包装）？相比前代，究竟确立了什么新的定理、规律、构造或实验事实？`,
            `- **真实障碍与精确失效范围（Scoped Obstructions）**：当前阻挡本路线通往终极目标的最核心理论或机制瓶颈是什么？（若遭遇失败，请严格区分：该证据究竟是证伪了整条学派，还是仅关闭了某一特定参数、简化假设或表征子集？严禁将有限范围内的受挫夸大为全局不可能！）`,
            `- **吸引子诚实自检（Attractor Self-Audit）**：审视近几代轨迹——本分支是否仍在向可能产生新机制的方向纵深推进？还是已经滑入了低价值局部吸引子（如在同一局部极值内微调、做换汤不换药的变体、无休止堆砌局部诊断、或重复认证已知死路）？`,
            `- **可复用阶梯与未测高潜构想**：本分支有哪些可供共同体借用的中间引理、正例构造或工具模块？有哪些在微观探索中浮现但尚未及验证的大胆假说（同步填入 unverified_ideas）？`,
          ].join('\n'),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: 'round_1_abnormal_end' }
      }
      return { advanced: true, nextExpectedStatus: 'ROUND_2_PEER_REPLIES' }
    }

    // 2) Round 2：横向盲点解剖、建设性学术交锋与延迟交叉授粉
    if (status === 'ROUND_2_PEER_REPLIES' || status === 'ROUND_2_REBUTTAL') {
      const alreadySpoken = new Set(ledger.filter((item) => Number(item.round) === 2).map((item) => item.node_id))
      const pending = participants.filter((p) => !alreadySpoken.has(p.node_id))
      const peerIds = (selfId) => participants.filter((x) => x.node_id !== selfId).map((x) => x.node_id)
      const results = await Promise.all(pending.map((p) => {
        const nid = p.node_id
        const bid = p.branch_id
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
            `【科学共同体研讨会 Wave ${waveNo} · 第 2 轮横向盲点交锋与交叉授粉（ROUND_2_PEER_REPLIES）】`,
            agendaText,
            `请调用 get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT") 并排审视全场各分支的第 1 轮独立立论（含帖号 #post_no），按需查阅馆藏交叉核实。`,
            `严禁客套附和或泛泛赞美，只做高信息密度的学术交锋！请调用 submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=2, reply_to_post_nos=[...], target_node_ids=[仅填本场其他参会代表ID：${peerIds(nid).join(', ')}], speech_act="CRITIQUE_SEAM|ENDORSE_AND_OFFER|WARN_STREETLIGHT|CONFIRM_TAKEAWAY", statement_md="...") 重点剖析：`,
            `- **穿透术语识破隐性同构与群体共享盲点**：是否有看似不同名的分支，实则在操作同一个底层数学/科学对象或困在同一套隐含未证假设里？全场是否把某一条“看似优雅但停留在等价未证难题上的归约”误当成了接近终局？`,
            `- **重审过早判死的方向与外部视野连接**：某分支报告的障碍，是否只是其特定表征带来的人为限制？结合馆内尚未充分探索的人类经典文献 [R###]，是否存在另一套理论视角能自然绕开该障碍？`,
            `- **成熟的跨学派思想嫁接（Cross-Pollination）**：仅当两条独立路线均已深入到暴露出真实的互补优势与缺口时，指出如何将 A 路线的理论准则/不变量与 B 路线的构造框架实质结合，或指出哪两项分歧主张亟需一个最小判别实验（DISCRIMINATOR）一锤定音。`,
          ].join('\n'),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: 'round_2_abnormal_end' }
      }
      return { advanced: true, nextExpectedStatus: 'CHAIR_MODERATION' }
    }

    // 3) 主席焦点追问（<=3 轮）或直接收敛签发公报
    if (status === 'CHAIR_MODERATION') {
      const used = Number(boardState.followup_rounds_used || 0)
      await this.port.resumeOrSpawnAgent({
        role: 'conference_chair',
        sessionId: chairSid,
        questionId: qid,
        conferenceId: cid,
        uiLabel: `[研讨会主席] ${qid} Wave ${waveNo} 控场`,
        shortTransaction: false,
        archiveOnComplete: false,
        signal,
        prompt: [
          `【科学共同体研讨会 Wave ${waveNo} · 主席焦点研判（CHAIR_MODERATION，已追问 ${used}/3 轮）】`,
          `请调用 get_conference_dossier(conference_id="${cid}") 审阅置顶极简三卡 hard_ledger、《馆藏生态地图》与全场第 1、2 轮学术交锋。`,
          used < 3
            ? `仅当存在影响资源组合裁决的关键科学争议（如两分支结论直接矛盾、某核心命题涉嫌循环论证或等价归约、拟议跨派合体的前置假设相容性存疑）时，调用 moderate_conference_round(conference_id="${cid}", decision="CONTINUE_DEBATE", target_node_ids=[1~3位代表ID], focus_md="单一具体质询问题") 发起焦点追问；若科学图景已明朗，立即调用 moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...") 收敛进入公报裁决。`
            : `焦点追问已达上限 3/3 轮，请立即调用 moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...") 汇总核心共识与分歧，进入 ADJUDICATING 签发公报。`,
        ].join('\n'),
      })
      return { advanced: true, nextExpectedStatus: 'FOLLOWUP_OR_ADJUDICATING' }
    }

    // 4) 定向焦点追辩：仅唤醒被点名的 1–3 位代表针对单一争议正面回应
    if (status === 'FOLLOWUP_DEBATE') {
      const curRound = Number(boardState.current_round_no || 3)
      const pendingTargets = Array.isArray(boardState.pending_followup_targets) ? boardState.pending_followup_targets : []
      const respondedSet = new Set(Array.isArray(boardState.responded_followup_targets) ? boardState.responded_followup_targets : [])
      const focusMd = String(boardState.current_focus_md || '请围绕主席点名的核心科学争议给出严密依据与边界回应。')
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
            `【科学共同体研讨会 Wave ${waveNo} · 焦点追辩第 ${curRound} 轮（FOLLOWUP_DEBATE）】`,
            `主席点名质询焦点：\n${focusMd}`,
            `请调用 get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT") 查看最新看板上下文，直面争议焦点给出推理依据、实证证据或诚实承认成立前提边界，调用 submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, speech_act="CRITIQUE_SEAM|ENDORSE_AND_OFFER|WARN_STREETLIGHT|CONFIRM_TAKEAWAY", reply_to_post_nos=[...], statement_md="...") 提交回应。`,
          ].join('\n'),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: `followup_${curRound}_abnormal_end` }
      }
      return { advanced: true, nextExpectedStatus: 'CHAIR_MODERATION' }
    }

    // 5) 签发《研讨会公报》：生态组合治理与零技术微操铁律
    if (status === 'ADJUDICATING') {
      await this.port.resumeOrSpawnAgent({
        role: 'conference_chair',
        sessionId: chairSid,
        questionId: qid,
        conferenceId: cid,
        uiLabel: `[研讨会主席] ${qid} Wave ${waveNo} 签发公报`,
        shortTransaction: true,
        archiveOnComplete: true,
        signal,
        prompt: [
          `【科学共同体研讨会 Wave ${waveNo} · 签发《研讨会公报》（ADJUDICATING）】`,
          `请先调用 get_conference_dossier(conference_id="${cid}") 核对置顶极简三卡 hard_ledger（活跃流派矩阵与空余槽位、未测高潜种子池、结题成熟度与饱和/路灯参考信号），秉持 No Domain Prejudice 原则签发 submit_conference_verdict：`,
          `- **按底层思想流派管理研究组合（Portfolio Diversity）**：穿透表面术语审视活跃树矩阵。若多棵树已收敛至同一吸引盆地或陷入低价值吸引子内卷，果断通过 PRUNE_BRANCH_TIP、SET_TREE_SLOTS(slot_quota=0)（可逆休耕让槽）或 ARCHIVE_FAMILY 腾出算力，投向有实质机制潜力的瓶颈攻坚、真正异构的跨派融合（SPAWN_SYNTHESIS）或全新概念流派的开辟（OPEN_NEW_TREE）；严格遵守总槽位守恒 sum(slot_quota) <= M。`,
          `- **保护深耕定力，拒绝浅尝辄止**：对于立论独特、尚在合理探索周期内正面攻坚核心难题的路线，切勿仅因短期未产出表观高指标或遭遇初步摩擦就草率扼杀。`,
          `- **审慎把关结题与饱和（Task-Adaptive Convergence）**：对照原始判据审视全馆在役 CORE L3——若多篇典藏已拼齐严密完备解答则发起 CONVERGE_FULL_COMPOSITE；若开放探索/极值课题已确立坚实的理论与实证主体，且全院异构流派连续多波均触及明确结构障碍或边际收益枯竭（参考 SATURATION_CANDIDATE），果断签发 CONVERGE_SATURATED 优雅止盈。`,
          `- **严禁低层技术微操**：在 tree_mandates 中只界定战略目标、待攻克的核心科学问题与学派正交思想边界，绝不凭主观臆测钦定最终答案、强行指定微观参数或替一线探索者编写具体推导步骤！（AUTOPILOT 下物理禁用 PAUSE_FOR_HUMAN，战略权衡请记入 human_review_notes_md。）`,
        ].join('\n'),
      })
      return { advanced: true, nextExpectedStatus: 'COMPLETED_OR_PENDING_HUMAN' }
    }

    return { advanced: false, reason: `status_${status}_no_action` }
  }
}
