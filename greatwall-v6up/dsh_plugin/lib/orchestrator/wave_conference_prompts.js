/**
 * GreatWall v0.4.3 双大区真自由研讨会动态提示词构造器（瘦身去重版）。
 *
 * 设计原则：
 * - 完整世界观、辩论/主持品味与工具实操手册已统一沉淀在静态模板 `companion_conference.md` 与 `conference_chair.md`；
 * - 每轮动态 User Message 严禁重复贴大字报口号，只精准投递当轮态势、席位名单、最新动态变化与完整学术纪要（绝不截断）；
 * - 同大区 R2+ 不再诱导代表重复调用 `get_companion_context`，避免上下文白白滚胖。
 * @module dsh-greatwall-v6up/orchestrator/wave_conference_prompts
 */
import { loadCompanionPhaseTemplate } from '../host/companion_prompt_loader.js'

export function describeParticipantRole(p) {
  const bk = String(p?.branch_kind || 'PURE').toUpperCase()
  const isHr = Boolean(p?.is_human_reserve) || bk === 'HUMAN_SEEDED'
  const isSlow = Boolean(p?.slow_branch_snapshot)
  const donors = Array.isArray(p?.donor_family_ids) ? p.donor_family_ids.filter(Boolean) : []
  const borrowed = p?.borrowed_slot_from ? `，借槽自 ${p.borrowed_slot_from}` : ''
  const tags = []
  if (isHr) {
    tags.push('人类研究线代表(HUMAN_RESERVE · 占独立预备槽)')
  } else if (bk === 'SYNTHESIS' || donors.length > 0) {
    tags.push(`跨树合体代表(SYNTHESIS: ${donors.join('+') || '跨树双亲'}${borrowed})`)
  } else {
    tags.push(`独立学派代表(${bk})`)
  }
  if (isSlow) {
    const genStr = p?.in_flight_generation ? `G${p.in_flight_generation}` : '子代'
    tags.push(`慢分支父代代表(${genStr}仍在途探索，发言请区分已封存实证与在途未知)`)
  }
  return tags.join(' · ')
}

export function formatParticipantRoster(participants) {
  return (Array.isArray(participants) ? participants : [])
    .map((p) => `- \`${p.node_id}\`（学派 \`${p.family_id || 'unknown'}\` · G${p.generation || 1}）：${describeParticipantRole(p)}`)
    .join('\n')
}

export function buildPersonalFocusPrompt(nid, boardState) {
  const topics = Array.isArray(boardState?.focus_topics) ? boardState.focus_topics : []
  const mine = topics.filter(
    (t) => t && Array.isArray(t.target_node_ids) && t.target_node_ids.includes(nid) && String(t.topic_md || '').trim(),
  )
  if (mine.length > 0) {
    return mine.map((t, idx) => `- **焦点 ${idx + 1}**（同题受询：${t.target_node_ids.join(', ')}）：${t.topic_md}`).join('\n')
  }
  return String(boardState?.current_focus_md || '请围绕主席点名的核心问题给出清晰依据与边界判断。')
}

export function buildAcademicR1Prompt({ cid, qid, waveNo, p, participants, agendaText, corePythonRoot = '' }) {
  const nid = p.node_id
  const bid = p.branch_id
  const confGuide = loadCompanionPhaseTemplate('CONFERENCE', {
    corePythonRoot,
    vars: {
      family_id: p.family_id || 'unknown',
      node_id: nid || '',
      branch_id: bid || '',
      conference_id: cid || '',
      question_id: qid || '',
    },
  })
  return [
    `【研讨会 Wave ${waveNo} · 第一大区：学术区（ACADEMIC）第 1 轮（独立首轮发言）】`,
    `你代表 \`${nid}\`（学派 \`${p.family_id || 'unknown'}\` · **${describeParticipantRole(p)}**）出席本波跨学派研讨会（\`conference_id="${cid}"\`，子题 \`${qid}\`）。`,
    confGuide || '',
    `### 本波参会席位（共 ${participants.length} 位，首轮收齐前互不可见）\n${formatParticipantRoster(participants)}`,
    agendaText ? `### 本波学术区议题与系统提示\n${agendaText}` : '',
    `### 第 1 轮行动步骤`,
    `1. 调用 \`get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT")\` 与 \`get_library_overview(question_id="${qid}")\` 核对最高题面目标、最新人类裁决与全馆进展（若有他派活跃 L3/L2，发首帖前请至少调 \`get_library_entry\` 精读 1 篇异树馆藏）。`,
    `2. 调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=1, speech_act="PROPOSE_AND_SELF_AUDIT", target_node_ids=[], statement_md="...", unverified_ideas=[...])\`，围绕三件事直白发言：① 本代最扎实的机制推进、精确失败边界以及探索者留下的“工作直觉（Working Intuition）”；② 坦诚审视本派独特思路是否真正落地实测；③ **破局火种贡献**：结合未探外藏 \`[R###]\`、待决夜科学假说、探索者未竟 Open 种子或对主流隐含前提的质疑，亮出至少 1 条能改变下一波格局的新构造线索或互斥竞争解释。`,
  ].filter(Boolean).join('\n\n')
}

export function buildAcademicFreePrompt({
  cid, waveNo, p, curRound, sectionRound, sectionMaxRounds, peerIds, isWoken, readyNodes, agendaText,
}) {
  const nid = p.node_id
  const isMandatoryR2 = sectionRound === 2
  const isNearCap = sectionRound >= sectionMaxRounds
  return [
    `【研讨会 Wave ${waveNo} · 学术区（ACADEMIC）第 ${sectionRound} 轮（全局 R${curRound} / 上限 ${sectionMaxRounds}）】`,
    `你的身份：**${describeParticipantRole(p)}**（\`${nid}\` · 学派 \`${p.family_id || 'unknown'}\`）。`,
    isWoken ? `> **[被同行质疑唤醒]** 上一轮有同行对你提出了实质质疑，你已从静坐态唤醒。若质疑涉及具体代码、公式或已发表条目，请先调 \`pull_lineage(mode="checkout")\` 或 \`get_library_entry\` 亲眼核实源码后再回应。` : '',
    (!isMandatoryR2 && readyNodes.length > 0) ? `- 当前已静坐旁听的同行：${readyNodes.join(', ')}（仅当你需正面质疑某人时才将其填入 \`target_node_ids\`）。` : '',
    agendaText ? `### 学术区议题提醒（本区只谈科学推进与分歧，暂不分槽）\n${agendaText}` : '',
    `### 本轮行动步骤`,
    `1. 调用 \`read_conference_posts(conference_id="${cid}", section="ACADEMIC", round_no=${curRound - 1}, limit=6)\`（按 \`has_more\` 翻页）精读上一轮发言（无需重复调用 \`get_companion_context\`）。`,
    `2. 若某项核心指控或关键结论涉及具体源码/论文细节，先用 \`pull_lineage(mode="checkout", target_node_id=...)\` 或 \`get_library_entry\` 落盘到 \`.greatwall_donors/\` 或 \`.greatwall_library/\` 用 \`read / grep\` 核真，再开口交锋。`,
    isMandatoryR2
      ? `3. 本轮为学术区第 2 轮全员交锋：用钢人原则直奔真正改变认知版图的结构性张力、隐性同构、跨派机制共振或高潜破局火种展开直率辩论（填 \`reply_to_post_nos\`；仅对需下轮回应的同行填 \`target_node_ids\`）。遇到纯事实、公式或实现差异，核清原件后一帖钉死或提议 \`DISCRIMINATOR\` 离线裁决，把圆桌时间留给大问题。若已回应完所有分歧且愿静坐旁听可置 \`ready_to_converge=true\`。`
      : `3. 本轮为自由争鸣阶段：只贡献有增量的事实核验、反例质疑或建设性视角；已达成一致且无未答质疑时将 \`ready_to_converge\` 设为 \`true\` 静坐收口。${isNearCap ? `（本轮已达上限 ${sectionRound}/${sectionMaxRounds}，发完交棒主席。）` : ''}`,
    `调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, reply_to_post_nos=[...], target_node_ids=[可选：${peerIds.join(', ')}], speech_act="CRITIQUE_SEAM|WARN_STREETLIGHT|ENDORSE_AND_OFFER|CONFIRM_TAKEAWAY", ready_to_converge=false/true, statement_md="...")\`。`,
  ].filter(Boolean).join('\n\n')
}

export function buildAcademicChairModerationPrompt({ cid, waveNo, used, participants, agendaText, contextGuardTriggered }) {
  return [
    `【研讨会 Wave ${waveNo} · 学术区主席主持（CHAIR_MODERATION · 已追辩 ${used}/2 轮）】`,
    contextGuardTriggered ? `> **[上下文保护阀已触发]** 部分代表会话已临近高水位，请优先沉淀现有扎实共识与关键分歧，谨慎决定是否仅向低水位代表简短追问或直接切入算力区。` : '',
    `### 参会代表席位\n${formatParticipantRoster(participants)}`,
    agendaText ? `### 本波学术区议题与系统信号\n${agendaText}` : '',
    `### 行动步骤`,
    `1. 调用 \`get_conference_dossier(conference_id="${cid}")\` 与 \`read_conference_posts(conference_id="${cid}", section="ACADEMIC", offset=0, limit=6)\`（按 \`has_more\` 翻页）完整读完学术区全部发言；对影响方向或动摇在役 L3 的关键源码/公式争议，按需用 \`pull_lineage(mode="checkout")\` / \`get_library_entry\` 在沙箱中抽查核实。`,
    used < 2
      ? `2. 做出本阶段主持决策（此阶段不可跳过算力区直接签发公报）：\n   - 若有未辩透的大方向分歧、被遗漏的空白外藏或共享盲点（剩 ${2 - used} 轮追辩）：调 \`moderate_conference_round(conference_id="${cid}", decision="CONTINUE_DEBATE", focus_topics=[{"topic_md": "...", "target_node_ids": ["..."]}])\` 抛 1–3 个开放启发式问题；\n   - 若讨论已充分：调 \`moderate_conference_round(conference_id="${cid}", decision="ADVANCE_TO_PORTFOLIO", minutes_md="...")\` 沉淀完整《学术区纪要》（涵盖共识推进、核心分歧与同构诊断、破局火种及对照 \`question_goal_md\` 的完成度判断）并切入算力区。`
      : `2. 学术区追辩已达 2/2 轮上限，请立即调用 \`moderate_conference_round(conference_id="${cid}", decision="ADVANCE_TO_PORTFOLIO", minutes_md="...")\` 沉淀完整《学术区纪要》并切入算力区。`,
  ].filter(Boolean).join('\n\n')
}

export function buildPortfolioDiscussionPrompt({
  cid, waveNo, p, curRound, sectionRound, sectionMaxRounds, peerIds, isWoken, readyNodes, academicMinutes, portfolioAgendaText, participants,
}) {
  const nid = p.node_id
  const bid = p.branch_id
  const isR1 = sectionRound === 1
  const isMandatoryR2 = sectionRound === 2
  const isNearCap = sectionRound >= sectionMaxRounds
  return [
    `【研讨会 Wave ${waveNo} · 第二大区：算力区（PORTFOLIO）第 ${sectionRound} 轮（全局 R${curRound} / 上限 ${sectionMaxRounds}）】`,
    `你的身份：**${describeParticipantRole(p)}**（\`${nid}\` · 学派 \`${p.family_id || 'unknown'}\`）。`,
    isWoken ? `> **[被同行质疑唤醒]** 上一轮有同行对你的算力配置或收敛建议提出异议，请直面回应机会成本与原始题面依据。` : '',
    (!isR1 && !isMandatoryR2 && readyNodes.length > 0) ? `- 当前已静坐旁听的同行：${readyNodes.join(', ')}（仅需正面反驳时再填入 \`target_node_ids\`）。` : '',
    academicMinutes ? `### 已锁定的完整《学术区纪要》\n${academicMinutes}` : '',
    portfolioAgendaText ? `### 本波算力区议题\n${portfolioAgendaText}` : '',
    `### 参会席位（人类研究线与退修纯叶子均不占主线槽）\n${formatParticipantRoster(participants)}`,
    `### 本轮行动步骤`,
    isR1
      ? [
          `1. 调用 \`get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT")\` 刷新最新账本与最高题面判据，并按需用 \`pull_lineage(mode="tree", family_id=...)\` 核对相关学派的 \`OPEN\` 工单池与待决夜科学假说。`,
          `2. 顺着《学术区纪要》，聚焦三项宏观取舍提交独立提案：① 方向押注与槽位配置（含可逆休耕 \`0\`、归档、新开正交树或成熟合体）；② 工单、夜科学假说与承重悬赏精简（给一线留足自主空间，纯数值分歧提报 <=2 张 \`DISCRIMINATOR\`）；③ 对照 \`question_goal_md\` 与 \`latest_ruling_summary_md\` 评估是否应提请 \`CONVERGE_SUBPROBLEM\`。`,
          `3. 调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, speech_act="PROPOSE_AND_SELF_AUDIT|ENDORSE_AND_OFFER|CRITIQUE_SEAM|WARN_STREETLIGHT|CONFIRM_TAKEAWAY", target_node_ids=[], statement_md="...")\`。`,
        ].join('\n')
      : [
          `1. 调用 \`read_conference_posts(conference_id="${cid}", section="PORTFOLIO", round_no=${curRound - 1}, limit=6)\`（按 \`has_more\` 翻页）精读上一轮提案（无需重复调用 \`get_companion_context\`），按需用 \`pull_lineage(mode="tree", family_id=...)\` 核对精确 \`lead_id\`。`,
          `2. 聚焦关键的槽位取舍、路线分歧与收敛判断做有增量的回应；已对齐共识且无未答质疑时置 \`ready_to_converge=true\` 静坐收口。${isNearCap ? `（本轮已达上限 ${sectionRound}/${sectionMaxRounds}，发完交棒主席。）` : ''}`,
          `3. 调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, reply_to_post_nos=[...], target_node_ids=[可选：${peerIds.join(', ')}], speech_act="CRITIQUE_SEAM|WARN_STREETLIGHT|ENDORSE_AND_OFFER|CONFIRM_TAKEAWAY", ready_to_converge=false/true, statement_md="...")\`。`,
        ].join('\n'),
  ].filter(Boolean).join('\n\n')
}

export function buildPortfolioChairModerationPrompt({ cid, waveNo, used, participants, portfolioAgendaText, contextGuardTriggered }) {
  return [
    `【研讨会 Wave ${waveNo} · 算力区主席主持（PORTFOLIO_MODERATION · 已追辩 ${used}/1 轮）】`,
    contextGuardTriggered ? `> **[上下文保护阀已触发]** 活跃代表已临近高水位，请直接汇总算力共识进入公报裁决。` : '',
    `### 参会代表席位\n${formatParticipantRoster(participants)}`,
    portfolioAgendaText ? `### 本波算力区议题\n${portfolioAgendaText}` : '',
    `### 行动步骤（本阶段暂未挂载 submit_conference_verdict，请先调 moderate_conference_round 切入终局）`,
    `1. 调用 \`get_conference_dossier(conference_id="${cid}")\` 与 \`read_conference_posts(conference_id="${cid}", section="PORTFOLIO", offset=0, limit=6)\`（按 \`has_more\` 翻页）完整读完算力区提案；`,
    `2. 对拟调槽、剪枝或清理池子的活跃树调用 \`pull_lineage(conference_id="${cid}", mode="tree", family_id="...")\` 核清精确 \`lead_id\` 与夜科学 \`node_id\`；`,
    used < 1
      ? `3. 仅当存在重大槽位冲突或收敛判断未拍齐时，发起 1 轮对齐追问（\`decision="CONTINUE_DEBATE"\`）；共识明确即调 \`moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...")\` 进入 \`ADJUDICATING\` 签发公报。`
      : `3. 算力区追辩已达 1/1 轮上限，请立即调用 \`moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...")\` 进入 \`ADJUDICATING\` 签发公报。`,
  ].filter(Boolean).join('\n\n')
}

export function buildFollowupPrompt({ cid, waveNo, nid, curRound, section, personalFocus, liveBanner = '', humanAgendaBanner = '' }) {
  const secLabel = section === 'PORTFOLIO' ? '算力区（PORTFOLIO）' : '学术区（ACADEMIC）'
  return [
    `【研讨会 Wave ${waveNo} · ${secLabel} 主席点名追辩（全局 R${curRound}）】`,
    humanAgendaBanner || '',
    liveBanner || '',
    `主席请你围绕以下**专属焦点**展开回应（独立判断，不必迎合他人）：`,
    personalFocus,
    `请按需调用 \`read_conference_posts(conference_id="${cid}", section="${section}", ...)\`、\`pull_lineage(mode="checkout"|"tree", ...)\` 或 \`get_library_entry\` 核清事实与源码，再调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, speech_act="CRITIQUE_SEAM|WARN_STREETLIGHT|ENDORSE_AND_OFFER|CONFIRM_TAKEAWAY", reply_to_post_nos=[...], statement_md="...")\`。`,
  ].filter(Boolean).join('\n\n')
}

export function buildAdjudicatingPrompt({ cid, waveNo, agendaText, portfolioAgendaText }) {
  return [
    `【研讨会 Wave ${waveNo} · 终局签发《研讨会公报》（ADJUDICATING）】`,
    agendaText ? `### 本波学术区议题与系统信号\n${agendaText}` : '',
    portfolioAgendaText ? `### 本波算力区议题\n${portfolioAgendaText}` : '',
    `请调用 \`get_conference_dossier(conference_id="${cid}")\`（并按需用 \`pull_lineage(mode="tree", family_id=...)\` 复核精确 ID），再调用 \`submit_conference_verdict\` 顺着共同体共识签发精干、留白、高杠杆的《研讨会公报》。`,
    `重点核对三件事：① \`tree_mandates\` 与新种子单只定战略科学问题与正交边界，不代写微观实现；② 生效后仍为 \`ACTIVE\` 且 \`slot_quota > 0\` 的树须有在途主线或 \`>= 1\` 条 \`OPEN\` 工单（签发 \`CONVERGE_SUBPROBLEM\` 时豁免），宁可休耕 \`0\` 也不硬凑满槽；③ 严格对照 \`question_goal_md\` 与 \`latest_ruling_summary_md\` 做诚实的收敛评估。`,
  ].filter(Boolean).join('\n\n')
}
