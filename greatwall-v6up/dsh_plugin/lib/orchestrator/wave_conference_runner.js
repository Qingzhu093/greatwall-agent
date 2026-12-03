/**
 * GreatWall v0.4.2 脉冲研讨会四幕驱动器（WaveConferenceRunner）。
 *
 * 四幕演化架构（高解耦模块）：
 * 1. ROUND_1_OPEN_POSTS（NGT 背靠背独立亮牌）：全场代表收齐前物理互不可见，斩断锚定级联；
 * 2. FREE_DISCUSSION（R2..Rk 多轮自由交流，默认 3 轮、2–5 可配）：参会伴随凭亲历会话 resume，
 *    借助 `read_conference_posts` 分批无损精读同侪全文展开真实学术交锋，自然通过 `ready_to_converge` 收束；
 * 3. CHAIR_MODERATION <-> FOLLOWUP_DEBATE（多焦点战略质询，上限 2 轮）：主席分批读完帖文，
 *    实证/口径分歧转离线 DISCRIMINATOR，战略/下界/交融焦点拆为 1–3 组 `focus_topics` 精准点穴；
 * 4. ADJUDICATING（签发《研讨会公报》）：凝聚战役意志、9 类资源与悬赏动作（含 `MANAGE_LEMMA_GAP` 与可逆借槽 `SPAWN_SYNTHESIS`），
 *    结案后由内核统一触发编年史官定期增量修订《领域知识综述》。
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

function collectRoundPosts(boardState, ledger, roundNo) {
  const posts = Array.isArray(boardState?.posts) && boardState.posts.length > 0 ? boardState.posts : ledger
  return (Array.isArray(posts) ? posts : []).filter((item) => Number(item?.round) === Number(roundNo))
}

function buildPersonalFocusPrompt(nid, boardState) {
  const topics = Array.isArray(boardState?.focus_topics) ? boardState.focus_topics : []
  const mine = topics.filter(
    (t) => t && Array.isArray(t.target_node_ids) && t.target_node_ids.includes(nid) && String(t.topic_md || '').trim(),
  )
  if (mine.length > 0) {
    return mine.map((t, idx) => `- **焦点 ${idx + 1}**（同题受询：${t.target_node_ids.join(', ')}）：${t.topic_md}`).join('\n')
  }
  return String(boardState?.current_focus_md || '请围绕主席点名的核心科学争议给出严密依据与边界回应。')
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
    const maxDiscRounds = Math.max(2, Math.min(5, Number(boardState.max_discussion_rounds || 3)))
    const agendaText = [
      ...(agenda.questions ?? []),
      agenda.human_agenda_md,
      agenda.streetlight_warning,
      agenda.saturation_signal,
    ].filter(Boolean).join('\n')

    // 第 1 幕：NGT 背靠背独立学派立论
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
          uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: qid, nodeId: nid, suffix: `研讨W${waveNo}R1` }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: [
            `【科学共同体研讨会 Wave ${waveNo} · 参会态切换（第 1 幕：NGT 背靠背独立亮牌）】`,
            `你刚刚完成了节点 \`${nid}\`（所属学派树 \`${p.family_id || 'unknown'}\`）的 85% 微仓库封存，现在以**本分支亲历科研导师**的身份直接步入 Wave ${waveNo} 圆桌。`,
            `- **权限变化**：本阶段你已切入零写权参会态（仅保留查馆、读帖与发言工具，严禁也无法调用任何交班/改库工具）。你脑中保留着这一代探索从 37% 问诊到 85% 封存的全部第一手细节，不必机械复读日志，直接以一线学者的洞察发声。`,
            `- **盲发纪律**：本场共有 ${participants.length} 位独立末端代表（${JSON.stringify(participants.map((x) => x.node_id))}）。第 1 轮为背靠背盲发，收齐前互不可见，杜绝从众与客套。`,
            agendaText ? `### 本波核心议题与信号\n${agendaText}` : '',
            `### 行动步骤`,
            `1. 先调 \`get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT")\` 与 \`get_library_overview(question_id="${qid}", node_id="${nid}", conference_id="${cid}")\` 对照全馆最新《领域知识综述》、在役 CORE L3、开放悬赏池与本分支微仓库（需要细节时用 \`get_library_entry\` 精读特定条目）。`,
            `2. 随后调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=1, speech_act="PROPOSE_AND_SELF_AUDIT", target_node_ids=[], statement_md="...", unverified_ideas=[...])\`，用干净、直接、高信息密度的学术语言讲清四件事：`,
            `   - **实质认知增量**：本分支底层依托什么数学表征或构造机制？相比前代真正确立了什么新定理、结构事实或反例（不要堆砌工程流水账）？`,
            `   - **核心障碍与精确失效范围**：挡在终极目标前最硬的坎是什么？诚实区分“某个特定参数/简化假设失效”与“整条底层范式受阻”，绝不夸大局部受挫。`,
            `   - **吸引子诚实自检**：近几代是在向新机制纵深推进，还是已经在局部极值里微调打转、换皮重复？`,
            `   - **可借阶梯与悬赏判断**：本分支有哪些可被共同体复用的模块/引理？对现有开放悬赏（或你在探索中冒出的高潜未测想法）有何判断？请把未测高潜想法同步填入 \`unverified_ideas\`。`,
          ].filter(Boolean).join('\n'),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: 'round_1_abnormal_end' }
      }
      return { advanced: true, nextExpectedStatus: 'FREE_DISCUSSION' }
    }

    // 第 2 幕：多轮自由学术交流（R2..Rk，默认 3 轮；自然通过 ready_to_converge 收束）
    if (status === 'FREE_DISCUSSION' || status === 'ROUND_2_PEER_REPLIES' || status === 'ROUND_2_REBUTTAL') {
      const curRound = Math.max(2, Number(boardState.current_round_no || 2))
      const alreadySpoken = new Set(collectRoundPosts(boardState, ledger, curRound).map((item) => item.node_id))
      const pending = participants.filter((p) => !alreadySpoken.has(p.node_id))
      const peerIds = (selfId) => participants.filter((x) => x.node_id !== selfId).map((x) => x.node_id)
      const isOpeningExchange = curRound === 2
      const isFinalFreeRound = curRound >= maxDiscRounds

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
          uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: qid, nodeId: nid, suffix: `自由讨论W${waveNo}R${curRound}` }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: [
            `【科学共同体研讨会 Wave ${waveNo} · 自由学术交流（第 ${curRound}/${maxDiscRounds} 轮 · FREE_DISCUSSION）】`,
            agendaText ? `### 本波议题提醒\n${agendaText}` : '',
            `### 1. 先完整读帖，不盲人摸象`,
            `- 先调 \`get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT")\` 获取完整楼层目录 \`posts_index\`；`,
            `- 再调用 \`read_conference_posts(conference_id="${cid}", round_no=${curRound - 1}, limit=6)\`（若 \`has_more=true\` 继续翻页）无损精读上一轮同侪的完整发言，按需用 \`get_library_entry\` 核对引用的 L3/L2/[R###]。`,
            `### 2. 本轮交流重心（严禁客套赞美与车轱辘复读）`,
            isOpeningExchange
              ? [
                  `- 现在全场第 1 轮亮牌已全部解封！请像真正的科学家在黑板前自由交流那样，挑出最值得正面切磋、最可疑或最具互补潜力的 1–3 个同行帖子直接回复（标注 \`reply_to_post_nos\` 与 \`target_node_ids\`）：`,
                  `  1. **穿透术语拆盲点**：谁和谁其实困在同一个隐性同构或未证假设里？谁把“等价归约”错当成了逼近终局？`,
                  `  2. **重审死路与外藏矿脉**：别人以为堵死的路径，换你的视角或结合某个外藏经典 [R###] 能不能绕开？`,
                  `  3. **真实互补与悬赏评估**：哪些双线已经成熟到值得在公报里申请跨树交融？哪些开放悬赏值得提级为全院承重瓶颈？哪些纯数值/口径分歧该直接提议离线 \`DISCRIMINATOR\` 而不是打口水仗？`,
                ].join('\n')
              : [
                  `- 这是第 ${curRound}/${maxDiscRounds} 轮纵深自由讨论。请针对上一轮（第 ${curRound - 1} 轮）指向你的质疑、新浮现的交叉火花或尚未说清的边界做**有增量的正面回应**，绝不重复你前几轮已经说过的结论！`,
                  isFinalFreeRound
                    ? `- 本轮已是自由交流最后一轮（${curRound}/${maxDiscRounds}），结束后将自动交由主席研判。此时 \`ready_to_converge\` 的真实含义是：**你认为是否已无须主席再拉起定向战略追辩**——若仍有重大未决分歧、跨派合体前提存疑或关键假设未讲透，请**坦诚填 \`false\`**；仅当你确认一切明朗、无须追辩即可直接签公报时才填 \`true\`！`
                    : `- **自然收敛信号（\`ready_to_converge\`）**：仅当你判断本轮发言后核心分歧已彻底聊透、无需再多聊一轮自由交流时填 \`true\`，否则请填 \`false\`。`,
                ].filter(Boolean).join('\n'),
            `### 3. 发言调用`,
            `调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, reply_to_post_nos=[...], target_node_ids=[可选同行ID：${peerIds(nid).join(', ')}], speech_act="CRITIQUE_SEAM|ENDORSE_AND_OFFER|WARN_STREETLIGHT|CONFIRM_TAKEAWAY", ready_to_converge=false/true, statement_md="...")\`（请按上述真实判断填写 \`ready_to_converge\`，严禁机械跟风填 true）。`,
          ].filter(Boolean).join('\n'),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: `free_discussion_r${curRound}_abnormal_end` }
      }
      return { advanced: true, nextExpectedStatus: curRound >= maxDiscRounds ? 'CHAIR_MODERATION' : 'FREE_DISCUSSION' }
    }

    // 第 3 幕：主席全局研判 & 多焦点战略质询（上限 2 轮）
    if (status === 'CHAIR_MODERATION') {
      const used = Number(boardState.followup_rounds_used || 0)
      await this.port.resumeOrSpawnAgent({
        role: 'conference_chair',
        sessionId: chairSid,
        questionId: qid,
        conferenceId: cid,
        uiLabel: `[研讨会主席] ${qid} Wave ${waveNo} 研判控场`,
        shortTransaction: false,
        archiveOnComplete: false,
        signal,
        prompt: [
          `【科学共同体研讨会 Wave ${waveNo} · 主席全局研判（CHAIR_MODERATION，已质询 ${used}/2 轮）】`,
          `### 1. 无损精读全场（严禁只看 120 字预览就盲判！）`,
          `- 先调 \`get_conference_dossier(conference_id="${cid}")\` 审阅置顶极简三卡 \`hard_ledger\`、最新《领域知识综述》与楼层索引 \`posts_index\`；`,
          `- 再按轮次或关键帖号调用 \`read_conference_posts(conference_id="${cid}", offset=0, limit=6)\`（根据 \`has_more\` 翻页）**分批无损精读全场代表发言原文**，确保既不遗漏少数派洞察，也不被单个显眼噪音劫持注意力。`,
          `### 2. 防注意力劫持的分流纪律`,
          `- **主席战略追辩权独立于代表收敛意愿**：即便多数代表在自由轮标了 \`ready_to_converge=true\`，那也只代表自由交流告一段落，绝不代表放弃主席的点穴质询权；凡跨派合体前提存疑、官方基准未跑通或高潜杠杆未压实落地，务必果断拉起 1 轮 \`CONTINUE_DEBATE\`！`,
          `- **纯实证/口径/数值对齐分歧 → 留给离线判别实验，不要用来消耗追辩轮！** 如果两位代表争论的是某个具体脚本输出、数值差或基准口径是否一致，直接在下阶段公报里派发 \`DISCRIMINATOR\` 工单给科研仪器科实测一锤定音，绝不要把全场研讨会绑死在细枝末节的对账上。`,
          used < 2
            ? [
                `- **真正的战略级未知才发起多焦点点穴质询（\`CONTINUE_DEBATE\`，剩余 ${2 - used} 轮）**：若存在 1–3 个互不干扰、直接左右算力押注的核心战略焦点（例如：拟议跨树交融的前提是否真兼容、某条路线的下界/表征假设是否涉嫌循环归约、某条高潜悬赏是否应提级为全院承重瓶颈），请调用 \`moderate_conference_round(conference_id="${cid}", decision="CONTINUE_DEBATE", focus_topics=[{"topic_md": "...", "target_node_ids": ["..."]}, ...])\`（1–3 组独立焦点，每组精准点名 1–3 位相关代表，彼此隔离互不劫持）。`,
                `- **若科学大局已清，果断直入公报**：直接调用 \`moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...")\` 汇总共识、分歧与待裁事项，进入 \`ADJUDICATING\`。`,
              ].join('\n')
            : `- 战略质询已用满 2/2 轮，请立即调用 \`moderate_conference_round(conference_id="${cid}", decision="CONVERGE_TO_COMMUNIQUE", minutes_md="...")\` 沉淀多维会议纪要，直入 \`ADJUDICATING\` 签发公报。`,
        ].join('\n'),
      })
      return { advanced: true, nextExpectedStatus: 'FOLLOWUP_OR_ADJUDICATING' }
    }

    // 第 3.5 幕：多焦点定向点穴追辩（按各自所属焦点精准投递）
    if (status === 'FOLLOWUP_DEBATE') {
      const curRound = Number(boardState.current_round_no || (maxDiscRounds + 1))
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
          uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: qid, nodeId: nid, suffix: `质询W${waveNo}R${curRound}` }),
          shortTransaction: true,
          archiveOnComplete: false,
          allowedMcpOverride: SEALED_COMPANION_CONFERENCE_TOOLS,
          signal,
          prompt: [
            `【科学共同体研讨会 Wave ${waveNo} · 主席多焦点战略质询（第 ${curRound} 轮 · FOLLOWUP_DEBATE）】`,
            `主席点名请你针对以下**专属战略焦点**正面答辩（无需被其他小组的杂音带偏）：`,
            personalFocus,
            `请先按需调用 \`get_companion_context(branch_id="${bid}", node_id="${nid}", mode="CONFERENCE_PARTICIPANT")\` 与 \`read_conference_posts(conference_id="${cid}", ...)\` 回溯相关楼层原文，直击焦点给出严密推导依据、诚实成立前提边界或明确的交融/悬赏意见，再调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${curRound}, speech_act="CRITIQUE_SEAM|ENDORSE_AND_OFFER|WARN_STREETLIGHT|CONFIRM_TAKEAWAY", reply_to_post_nos=[...], statement_md="...")\` 提交答辩。`,
          ].join('\n'),
        })
      }))
      if (results.some((r) => r?.isAbnormalEnd)) {
        return { advanced: false, reason: `followup_${curRound}_abnormal_end` }
      }
      return { advanced: true, nextExpectedStatus: 'CHAIR_MODERATION' }
    }

    // 第 4 幕：签发《研讨会公报》（凝聚战役意志与组合资源治理，零越界微操）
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
          `请先调 \`get_conference_dossier(conference_id="${cid}")\`（必要时用 \`read_conference_posts\` 复核刚结束的质询答辩）核对置顶三卡 \`hard_ledger\`（活跃流派矩阵、合体借槽来源、开放悬赏池、未测种子池与结题/饱和信号），调用 \`submit_conference_verdict\` 签发下一波战役意志：`,
          `- **统筹多线战局，严禁变成“催过审教务主任”**：退修过审由每棵树的独立杂务铲子异步消化，**主线学派树的 \`tree_mandates\` 严禁下达“停探索、专攻 doc-check / 过审交付”的行政命令**；同时检查 \`card3.in_flight_core_pipeline_count\` 与 \`official_bench_obs_by_instrument\`，不被 \`0 CORE L3\` 假警报误导，也绝不纵容主力树陷入只刷边角审计的二级路灯效应。`,
          `- **9 类治理动作精准组合（总槽位严守 \`sum(slot_quota) <= M\`）**：`,
          `  1. 算力流转与多样性：对陷入局部吸引子或重复内卷的路线果断用 \`PRUNE_BRANCH_TIP\`、\`SET_TREE_SLOTS(slot_quota=0)\`（可逆休耕让槽）或 \`ARCHIVE_FAMILY\` 腾槽；投向高潜攻坚、开辟新流派（\`OPEN_NEW_TREE\`）或**仅在双线深度互补成熟时发起跨树交融（\`SPAWN_SYNTHESIS\`，可显式声明 \`borrowed_slot_from\` 休耕母树以便未来合体失败原路退槽）**；`,
          `  2. 全院悬赏池治理（\`MANAGE_LEMMA_GAP\`）：主动升级真正卡死主干的高价值想法为 \`LOAD_BEARING\`（\`op="PROMOTE_LOAD_BEARING"\`），降级过重悬赏（\`op="DEMOTE_NON_BLOCKING"\`），清理陈旧冗余条目（\`op="CANCEL"\`），或新建悬赏（\`op="CREATE"\`）；非 CREATE 传 \`gap_id\`（单条）或 \`gap_ids\`（批量数组）；`,
          `  3. 实证争议与外藏补课：纯数值/口径分歧直接发 \`DISCRIMINATOR\` 交仪器科实测，勿在会上空辩；若发现未开采外藏 [R###] 矿脉或关键理论缺口，可在 \`tree_mandates\` 指引关注或补查；`,
          `  4. 审慎结题止盈：拼齐严密解答发 \`CONVERGE_FULL_COMPOSITE\`；开放课题若主体已坚实且多波触及结构障碍/边际枯竭，参考饱和信号签发 \`CONVERGE_SATURATED\`。`,
          `- **严守一动一静与零越界铁律**：`,
          `  - 静态知识盘点将在你结案后自动交由编年史官增量更新《领域知识综述》，你聚焦**战略研判与资源指令**；`,
          `  - **绝不越界发明任何 K1–K3 评审法典或审批门槛**（审稿权归独立盲审馆），**绝不在 \`tree_mandates\` 里钦定答案、硬塞微观参数或替一线写具体推导步骤**！（AUTOPILOT 下物理禁用 \`PAUSE_FOR_HUMAN\`，需人类留意的战略权衡记入 \`human_review_notes_md\`。）`,
        ].join('\n'),
      })
      return { advanced: true, nextExpectedStatus: 'COMPLETED_OR_PENDING_HUMAN' }
    }

    return { advanced: false, reason: `status_${status}_no_action` }
  }
}
