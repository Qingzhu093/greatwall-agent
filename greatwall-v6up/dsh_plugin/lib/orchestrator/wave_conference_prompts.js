/**
 * GreatWall v0.4.3-alpha.5 双大区真自由研讨会提示词构造器。
 *
 * 设计原则（吸收 OpenAI CDC × Cogentic × The Station）：
 * - 简练直给、零焦虑禁令、紧扣原始目标 `question_goal_md`；
 * - 探索优先、严谨在后（Exploratory first, rigor later）：讨论聚焦改方向的核心推进与破局火种，拒绝严苛剧场；
 * - 主席回归「吹哨人 + 共识汇聚者 + 克制的宏观组合投资人」：追辩只抛开放启发式问题、裁决只定方向与正交边界、尊重三权分立。
 * @module dsh-greatwall-v6up/orchestrator/wave_conference_prompts
 */

export function describeParticipantRole(p) {
  const bk = String(p?.branch_kind || 'PURE').toUpperCase()
  const isHr = Boolean(p?.is_human_reserve) || bk === 'HUMAN_SEEDED'
  const isSlow = Boolean(p?.slow_branch_snapshot)
  const donors = Array.isArray(p?.donor_family_ids) ? p.donor_family_ids.filter(Boolean) : []
  const borrowed = p?.borrowed_slot_from ? `，借槽自 ${p.borrowed_slot_from}` : ''
  const tags = []
  if (isHr) {
    tags.push('人类总预备队代表(HUMAN_RESERVE · 占人类保留槽、不挤占主线槽)')
  } else if (bk === 'SYNTHESIS' || donors.length > 0) {
    tags.push(`跨树合体代表(SYNTHESIS: ${donors.join('+') || '跨树双亲'}${borrowed})`)
  } else {
    tags.push(`主线攻关代表(${bk})`)
  }
  if (isSlow) {
    const genStr = p?.in_flight_generation ? `G${p.in_flight_generation}` : '子代'
    tags.push(`慢分支代父出征(${genStr}仍在途探索，发言请区分已封存实证与在途未知)`)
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

export function buildAcademicR1Prompt({ cid, qid, waveNo, p, participants, agendaText }) {
  const nid = p.node_id
  const bid = p.branch_id
  return [
    `【研讨会 Wave ${waveNo} · 学术区（ACADEMIC）第 1 轮：背靠背独立亮牌】`,
    `你代表 \`${nid}\`（学派 \`${p.family_id || 'unknown'}\` · **${describeParticipantRole(p)}**）出席本波学术讨论。`,
    `- **本区边界**：只谈科学推进、共享盲点与破局方向，暂不分槽与清池（留待第二大区算力区）。`,
    `- **只读工作区能力**：你停留在只读锁定的原工作树内（原生 \`read / glob / grep\`），按需可用 \`pull_lineage(node_id="${nid}", conference_id="${cid}", ...)\` 或 \`get_library_entry\` 只读查阅他树代码与馆藏。`,
    `- **盲发席位（共 ${participants.length} 位，收齐前互不可见）**：\n${formatParticipantRoster(participants)}`,
    agendaText ? `### 本波学术区议题\n${agendaText}` : '',
    `### 行动步骤`,
    `1. 先调 \`get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT")\` 与 \`get_library_overview(question_id="${qid}", node_id="${nid}", conference_id="${cid}")\` 对照全馆进展（若存在他树活跃 L3/L2，发首帖前请至少调 \`get_library_entry\` 精读 1 篇异树馆藏）。`,
    `2. 调 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=1, speech_act="PROPOSE_AND_SELF_AUDIT", target_node_ids=[], statement_md="...", unverified_ideas=[...])\`（硬约束：R1 固定 \`speech_act="PROPOSE_AND_SELF_AUDIT"\`），以亲历学者的视角直奔三件事（拒绝流水账与检讨八股）：`,
    `   - **核心推进与破局主张**：对照原题目标，本代最扎实的机制进展、定理/构造或边界发现是什么？你认为当前最值得大胆押注的破局口（含可复用阶梯、待决夜科学假说或空白外藏 \`[R###]\`）在哪里？（高潜未测构想同步写入 \`unverified_ideas\`）`,
    `   - **范式忠实度与真实瓶颈**：简明交代本树不可变立树基因（\`orthogonal_contrast\`）是否已落地实测（纯树如有偏离直报「范式偏离」，37%+ 复用他派 CORE L3 当引理属合法借用；\`SYNTHESIS\` 合体树直报是否产生超越单边母树的耦合增益）；指出真正卡住进展的结构性瓶颈，区分“局部实现受挫”与“底层路线受阻”。`,
    `   - **路灯自检（实事求是）**：直说本线是在向高杠杆新机制推进，还是有滑入局部微调、重复否定或元审计内卷的苗头。`,
  ].filter(Boolean).join('\n')
}

export function buildAcademicFreePrompt({
  cid, waveNo, p, curRound, sectionRound, sectionMaxRounds, peerIds, isWoken, readyNodes, agendaText,
}) {
  const nid = p.node_id
  const bid = p.branch_id
  const isMandatoryR2 = sectionRound === 2
  const isNearCap = sectionRound >= sectionMaxRounds
  return [
    `【研讨会 Wave ${waveNo} · 学术区（ACADEMIC）第 ${sectionRound} 轮（全局 R${curRound} / 上限 ${sectionMaxRounds}）】`,
    `你的身份：**${describeParticipantRole(p)}**（\`${nid}\` · 学派 \`${p.family_id || 'unknown'}\`）。`,
    isWoken ? `> **[被点名反驳唤醒]** 上一轮有同行点名质疑/追问了你，你已从静坐态唤醒，请直面核心分歧给出清晰证据或边界回应。` : '',
    (!isMandatoryR2 && readyNodes.length > 0) ? `- 已静坐免陪跑代表：${readyNodes.join(', ')}（仅在你需正面质疑某人时将其填入 \`target_node_ids\` 唤醒）。` : '',
    agendaText ? `### 学术区议题提醒（本区只谈科学推进与分歧，暂不分槽）\n${agendaText}` : '',
    `### 1. 读帖与按需查证`,
    `- 调 \`get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT")\` 与 \`read_conference_posts(conference_id="${cid}", section="ACADEMIC", round_no=${curRound - 1}, limit=6)\`（按 \`has_more\` 翻页）精读上一轮发言；`,
    `- 对影响核心结论的关键证明或代码存疑时，按需用 \`pull_lineage(node_id="${nid}", conference_id="${cid}", ...)\` 或 \`get_library_entry\` 只读核实，再发言交锋。`,
    `### 2. 本轮讨论重心（探索优先、严谨在后）`,
    isMandatoryR2
      ? [
          `- **学术区第 2 轮（全员解封互评）**：挑出最值得交锋、最可疑或最具破局潜力的 1–3 帖直接回复（填 \`reply_to_post_nos\` 与 \`target_node_ids\`）：`,
          `  1. **拆共享盲点与隐性同构**：哪几条路线其实困在同一隐含前提下，哪些讨论正在滑入“严谨却不推进原题”的统计仪式、日志格式或微调内卷？`,
          `  2. **辨明高杠杆破局火种**：未测夜科学假说、空白外藏 \`[R###]\` 或跨线互补思路中，哪一两条最可能打破僵局？`,
          `  3. **分流大争议与小口径**：改方向的大分歧当场辩透；纯数值/脚本口径分歧直接标出留待离线 \`DISCRIMINATOR\` 实测。`,
        ].join('\n')
      : [
          `- **学术区第 ${sectionRound} 轮（真自由讨论：免陪跑 + 反驳自动唤醒）**：只对指向你的质疑、新发现的核心漏洞或尚未辩透的大方向分歧做**有增量的回应**，不复读前轮、不在边角细节上表演严苛。`,
          isNearCap ? `- 本轮已达学术区轮次上限（${sectionRound}/${sectionMaxRounds}），发完后交棒主席。` : '',
        ].filter(Boolean).join('\n'),
    `### 3. \`ready_to_converge\` 与精准点名`,
    `- \`ready_to_converge\` 默认 \`false\`；仅当你已回应所有针对你的质疑、无新增实质异议且愿静坐免陪跑时才填 \`true\`。`,
    `- \`target_node_ids\` **仅填你正在质疑或要求下轮回应的同行**，对已达成一致者切勿顺手全选，以免不必要地唤醒静坐同伴。`,
    `调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, reply_to_post_nos=[...], target_node_ids=[可选：${peerIds.join(', ')}], speech_act="CRITIQUE_SEAM|WARN_STREETLIGHT|ENDORSE_AND_OFFER|CONFIRM_TAKEAWAY", ready_to_converge=false/true, statement_md="...")\`。`,
  ].filter(Boolean).join('\n')
}

export function buildAcademicChairModerationPrompt({ cid, waveNo, used, participants, agendaText, contextGuardTriggered }) {
  return [
    `【研讨会 Wave ${waveNo} · 学术区主席主持（CHAIR_MODERATION · 已质询 ${used}/2 轮）】`,
    contextGuardTriggered ? `> **[78% 上下文保护阀已触发]** 部分伴随已临近上下文水位，请优先沉淀已有扎实共识与核心分歧，谨慎决定是否仅向低水位代表做简短追问或直接切入算力区。` : '',
    `### 参会代表席位\n${formatParticipantRoster(participants)}`,
    agendaText ? `### 本波学术区议题与系统信号\n${agendaText}` : '',
    `### 1. 读帖、吹哨与按需抽查`,
    `- 调 \`get_conference_dossier(conference_id="${cid}")\` 与 \`read_conference_posts(conference_id="${cid}", section="ACADEMIC", offset=0, limit=6)\`（按 \`has_more\` 翻页）完整读完学术区全部发言；`,
    `- 对关键争议、名实疑点或待收敛的 \`FULL_GOAL\` 候选，可按需调 \`pull_lineage(conference_id="${cid}", ...)\` / \`get_library_entry\` 只读 Clone 抽查核真（不必逐行审码）；`,
    `- **吹哨检查**：逐棵核对名实照妖（\`card1\` 立树基因 vs 实干进展），留意大家是否漏掉了某个重要议题、空白外藏或共享隐含前提，或陷入“严谨却不推进原题”的元审计/微调内卷、一团和气的温室附和。`,
    `### 2. 主持决策（不可跳过算力区直接公报）`,
    used < 2
      ? [
          `- **有未拆透的大方向分歧或被遗漏的关键议题（\`CONTINUE_DEBATE\`，剩 ${2 - used} 轮）**：抛出 **1–3 个开放、启发式的问题**（\`focus_topics\`）请相关代表交锋，**绝不自带预设立场替一线设计实验或指定结论**；纯数值口径分歧留待 \`DISCRIMINATOR\`。调 \`moderate_conference_round(conference_id="${cid}", decision="CONTINUE_DEBATE", focus_topics=[{"topic_md": "...", "target_node_ids": ["..."]}])\`。`,
          `- **讨论已充分 -> 切入算力区（\`ADVANCE_TO_PORTFOLIO\`）**：调 \`moderate_conference_round(conference_id="${cid}", decision="ADVANCE_TO_PORTFOLIO", minutes_md="...")\`，简明沉淀：① 学术区共识与核心推进；② 仍存分歧、盲点或隐性同构诊断；③ 最值得押注的破局火种；④ 对照 \`question_goal_md\` 的阶段完成度判断。`,
        ].join('\n')
      : `- 学术区追辩已达 2/2 轮上限，请立即调用 \`moderate_conference_round(conference_id="${cid}", decision="ADVANCE_TO_PORTFOLIO", minutes_md="...")\` 沉淀学术纪要并切入算力区 \`PORTFOLIO_DISCUSSION\`。`,
  ].filter(Boolean).join('\n')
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
    `【研讨会 Wave ${waveNo} · 算力区（PORTFOLIO）第 ${sectionRound} 轮（全局 R${curRound} / 上限 ${sectionMaxRounds}）】`,
    `你的身份：**${describeParticipantRole(p)}**（\`${nid}\` · 学派 \`${p.family_id || 'unknown'}\`）。`,
    isWoken ? `> **[被点名反驳唤醒]** 上一轮有同行对你的算力或组合提案提出异议，请直面回应机会成本或调整建议。` : '',
    (!isR1 && !isMandatoryR2 && readyNodes.length > 0) ? `- 已静坐免陪跑代表：${readyNodes.join(', ')}（需反驳时再填入 \`target_node_ids\` 唤醒）。` : '',
    academicMinutes ? `### 已锁定的学术区纪要\n${academicMinutes.slice(0, 2600)}` : '',
    portfolioAgendaText ? `### 本波算力区议题\n${portfolioAgendaText}` : '',
    `### 参会席位（人类总预备队与退修纯叶子均不占主线槽）\n${formatParticipantRoster(participants)}`,
    `### 1. 核对账本与关键树池`,
    `- 调 \`get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT")\` 获取最新状态；`,
    isR1
      ? `- **算力区第 1 轮（独立提案 · 同轮盲发）**：按需用 \`pull_lineage(node_id="${nid}", conference_id="${cid}", mode="tree", family_id=...)\` 查阅相关树的 \`OPEN\` 工单池与待决夜科学假说，提出精干的宏观组合建议。`
      : `- 调 \`read_conference_posts(conference_id="${cid}", section="PORTFOLIO", round_no=${curRound - 1}, limit=6)\`（按 \`has_more\` 翻页）读完上一轮提案，按需用 \`pull_lineage(mode="tree")\` 核对关键 ID。`,
    `### 2. 本区聚焦三项宏观取舍（克制聚焦，拒绝会计盘点式微操）`,
    `1. **方向押注与槽位配置（\`sum(slot_quota) <= M\` 是上限而非必须占满的 KPI）**：下一波该保/增哪几棵树、哪些应 \`SET_TREE_SLOTS(0)\` 可逆休耕留空（绝不把主线树异化为审计/复算工具人）或 \`ARCHIVE_FAMILY\`？是否需要 \`OPEN_NEW_TREE\` 开正交新树、\`SPAWN_SYNTHESIS\` 借槽合体或 \`PRUNE_BRANCH_TIP\` 精准剪枝？`,
    `2. **三池精简与战略留白**：仅针对改变走向的要点表态——清理明显废单并按需补足高质量方向种子（只定科学问题与边界，把具体做法留给一线）、对本波 \`UNTESTED\` 夜科学假说明确建议 \`PROMOTE_TO_LEAD / DISMISSED\`、全院悬赏仅保留真正卡主干的硬引理（不把纯日志/审计元工程立为承重悬赏）；如有纯数值分歧可建议 <= 2 张 \`DISCRIMINATOR\`。`,
    `3. **对照 \`question_goal_md\` 原始判据评估收敛**：现有在役 CORE L3（单篇 \`FULL_GOAL\` 或多篇拼装）是否已实质满足原题要求、应提请 \`CONVERGE_SUBPROBLEM\` 交人类 PI 终批？若未闭环，指明缺失的是哪一条原始要求，不自造题外死门。`,
    isR1
      ? `### 3. 提交算力区首轮提案\n本轮为第 1 轮强制提案（\`ready_to_converge\` 自动按 \`false\` 处理）。调 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, speech_act="PROPOSE_AND_SELF_AUDIT|ENDORSE_AND_OFFER|CRITIQUE_SEAM|WARN_STREETLIGHT|CONFIRM_TAKEAWAY", target_node_ids=[], statement_md="...")\`。`
      : [
          `### 3. 提交发言与 \`ready_to_converge\``,
          `- 仅当你确认核心算力配置与收敛态度已对齐、无未回复质疑且不再反驳他人时填 \`ready_to_converge=true\`；\`target_node_ids\` 仅填需下轮回应的同行。`,
          isNearCap ? `- 本轮已达算力区上限（${sectionRound}/${sectionMaxRounds}），发完交棒主席。` : '',
          `调 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, reply_to_post_nos=[...], target_node_ids=[可选：${peerIds.join(', ')}], speech_act="CRITIQUE_SEAM|WARN_STREETLIGHT|ENDORSE_AND_OFFER|CONFIRM_TAKEAWAY", ready_to_converge=false/true, statement_md="...")\`。`,
        ].filter(Boolean).join('\n'),
  ].filter(Boolean).join('\n')
}

export function buildPortfolioChairModerationPrompt({ cid, waveNo, used, participants, portfolioAgendaText, contextGuardTriggered }) {
  return [
    `【研讨会 Wave ${waveNo} · 算力区主席主持（PORTFOLIO_MODERATION · 已质询 ${used}/1 轮）】`,
    contextGuardTriggered ? `> **[78% 上下文保护阀已触发]** 活跃伴随已临近上下文水位，请直接汇总各方算力共识进入公报裁决。` : '',
    `### 参会代表席位\n${formatParticipantRoster(participants)}`,
    portfolioAgendaText ? `### 本波算力区议题\n${portfolioAgendaText}` : '',
    `### 行动步骤`,
    `1. 调 \`get_conference_dossier(conference_id="${cid}")\` 与 \`read_conference_posts(conference_id="${cid}", section="PORTFOLIO", offset=0, limit=6)\`（按 \`has_more\` 翻页）读完全部算力区提案；`,
    `2. 对拟调槽、剪枝或清理池子的活跃树调 \`pull_lineage(conference_id="${cid}", mode="tree", family_id="...")\` 核清精确 \`lead_id\` 与夜科学 \`node_id\`；`,
    used < 1
      ? `3. 仅在存在重大槽位冲突或收敛分歧未拍齐时，发 <=1 轮开放式对齐追问（\`CONTINUE_DEBATE\`）；共识明确即调 \`moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...")\` 进入 \`ADJUDICATING\` 签发公报。`
      : `3. 算力区追辩已达 1/1 轮上限，请立即调 \`moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...")\` 进入 \`ADJUDICATING\` 签发公报。`,
  ].filter(Boolean).join('\n')
}

export function buildFollowupPrompt({ cid, waveNo, nid, bid, curRound, section, personalFocus }) {
  const secLabel = section === 'PORTFOLIO' ? '算力区（PORTFOLIO）' : '学术区（ACADEMIC）'
  return [
    `【研讨会 Wave ${waveNo} · ${secLabel} 主席点名追辩（全局 R${curRound}）】`,
    `主席请你围绕以下**专属焦点**展开回应（独立思考，不必迎合他人）：`,
    personalFocus,
    `请按需调 \`get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT")\`、\`read_conference_posts(conference_id="${cid}", section="${section}", ...)\` 或 \`pull_lineage(node_id="${nid}", conference_id="${cid}", ...)\` 核对关键事实，直击问题给出清晰依据与坦诚边界，再调 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, speech_act="CRITIQUE_SEAM|WARN_STREETLIGHT|ENDORSE_AND_OFFER|CONFIRM_TAKEAWAY", reply_to_post_nos=[...], statement_md="...")\`。`,
  ].join('\n')
}

export function buildAdjudicatingPrompt({ cid, waveNo, agendaText, portfolioAgendaText }) {
  return [
    `【研讨会 Wave ${waveNo} · 签发《研讨会公报》（ADJUDICATING）】`,
    agendaText ? `### 本波学术区议题与系统信号\n${agendaText}` : '',
    portfolioAgendaText ? `### 本波算力区议题\n${portfolioAgendaText}` : '',
    `请调 \`get_conference_dossier(conference_id="${cid}")\`（并按需用 \`pull_lineage(conference_id="${cid}", mode="tree", family_id=...)\` 核准精确 ID），调用 \`submit_conference_verdict\` 顺着共同体共识签发精干有力的《研讨会公报》：`,
    `### 裁决准则（克制、留白、探索优先、三权分立）`,
    `1. **只下高杠杆宏观动作，给一线留足自主权**：\`tree_mandates\` 与新种子单只写清战略科学问题与正交边界，不代写具体算法、统计检验、超参数或执行 SOP；不把凑满槽位或堆满动作数当业绩，绝不把主线树异化为“全职审计/复算工具人”，宁可 \`SET_TREE_SLOTS(0)\` 休耕留空。`,
    `2. **探索优先、尊重三权分立**：不自创审稿门禁/验收法典（如 K1–K3、S1–S5），不把纯日志/元数据审计立为 \`LOAD_BEARING\` 承重悬赏；不越权给已过盲审的 \`CORE L3\` 挂私人降格条文（确有实质硬伤则派单攻关重铸走正规盲审 \`supersede\`）；不命令主线树停探索去退修或 \`doc-check\`；对未实测路线或空白外藏不凭脑算枪毙。`,
    `3. **物理守恒与人类收敛硬审批**：生效后仍为 \`ACTIVE\` 且 \`slot_quota > 0\` 的树须有在途主线或 >=1 条 \`OPEN\` 工单（否则补 \`SEED\` / 转正夜科学，或改 \`SET_TREE_SLOTS(0)\` 休耕；签发 \`CONVERGE_SUBPROBLEM\` 时豁免）；\`AUTOPILOT\` 禁用 \`PAUSE_FOR_HUMAN\`。收敛评估严格对照 \`question_goal_md\` 原始判据，不自造题外死门；凡签发 \`CONVERGE_SUBPROBLEM\` 无论何档位均强制挂起 \`PENDING_HUMAN_APPROVAL\` 等人类 PI 终批，请如实写明已确立结论、对应 \`CORE L3\` 编号与残余边界。`,
    `### 11 类正交动作四阶段自动拓扑序`,
    `- **Phase 0（清旧腾槽）**：\`ARCHIVE_FAMILY\`、\`PRUNE_BRANCH_TIP\`（零株连）、\`SET_TREE_SLOTS\`（休耕 \`0\` 不受保护期限制，物理豁免退修叶与人类总预备队）；`,
    `- **Phase 1a（开树合体）**：\`OPEN_NEW_TREE\`、\`SPAWN_SYNTHESIS\`（必填 \`borrowed_slot_from\`）；`,
    `- **Phase 1b（三池精简）**：\`MANAGE_FRONTIER_POOL\`（\`DROP | REPRIORITIZE | SEED\`）、\`RESOLVE_HOLIDAY_BETS\`（\`PROMOTE_TO_LEAD | DISMISSED\`）；`,
    `- **Phase 2（协同与终局）**：\`DISCRIMINATOR\`（仅指已有真实代码快照的节点，<=2 张）、\`MANAGE_LEMMA_GAP\`、\`CONVERGE_SUBPROBLEM\`（\`CONVERGE_FULL_COMPOSITE | CONVERGE_SATURATED\`）、\`PAUSE_FOR_HUMAN\`。`,
  ].filter(Boolean).join('\n')
}
