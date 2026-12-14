/**
 * GreatWall v0.4.4-alpha.1 双场无主席海报研讨会与三席算力制衡动态轮次消息构造器。
 *
 * 写作红线：
 * 1. 静态身份与科学品味全部沉淀在 `core_python/agents/{conference_participant,conference_advisor,portfolio_advisor,portfolio_adjudicator}.md`；
 * 2. 动态消息保持 10–25 行清爽直接，绝不复读宪章、绝不贴黑话大字报；
 * 3. 严守盲对称原则：第一场完全不透露后续是否存在第二场。
 * @module dsh-greatwall-v6up/orchestrator/wave_poster_prompts
 */
import crypto from 'node:crypto'

function deterministicRank(seed, key) {
  return crypto.createHash('sha256').update(`${seed}:${key}`).digest('hex')
}

function extractSelfContainedLead(statementMd, maxChars = 220) {
  const lines = String(statementMd || '')
    .split(/\r?\n/)
    .map((ln) => ln.replace(/^#+\s*/, '').trim())
    .filter(Boolean)
  const joined = lines.slice(0, 3).join(' / ')
  if (joined.length <= maxChars) return joined
  return `${joined.slice(0, maxChars - 1)}…`
}

function formatOpenQuestions(questions) {
  const list = Array.isArray(questions) ? questions.filter(Boolean) : []
  if (list.length === 0) return ''
  return list.map((q, i) => `${i + 1}. ${q}`).join('\n')
}

export function buildPosterR1Message({
  cid,
  qid,
  waveNo,
  sessionNo,
  seat,
  isAdvisor,
  roundNo,
  questions,
  humanAgenda = '',
  liveBanner = '',
  session1MinutesMd = '',
}) {
  const nid = String(seat?.node_id || '')
  const fam = String(seat?.family_id || '')
  const header = sessionNo === 1
    ? `现在开始 **${qid} 第 ${waveNo} 波学术研讨会 · 第 1 轮（海报张贴）**。`
    : `现在开始 **${qid} 第 ${waveNo} 波第二场互补学术研讨会 · 第 1 轮（海报张贴）**。`
  const roleLine = isAdvisor
    ? `你的参会席位是 \`${nid}\`（跨界客座理论学者）。请先用 \`get_library_overview\`、\`get_library_entry\` 与 \`pull_lineage(mode="tree")\` 按需翻阅当前公开馆藏、外藏 \`[R###]\` 与各树前沿，再背靠背张贴你的独立理论海报。`
    : `你的参会席位是 \`${nid}\`（所属学派树 \`${fam || '独立分支'}\`，已由原封存态只读克隆入场）。请基于你刚结束的亲手推演与实验经历，背靠背张贴你的独立海报；如需核对细节可只读查卷或查本树代码。`

  const parts = [header, roleLine]
  if (humanAgenda) {
    parts.push(`**人类研究者 / 总控特别关心的问题（请务必正视回应）**：\n${humanAgenda}`)
  }
  if (liveBanner) parts.push(liveBanner)
  if (sessionNo === 2 && session1MinutesMd) {
    const minutesBody = String(session1MinutesMd)
    const truncated = minutesBody.length > 24000
    parts.push(
      '### 第一场研讨会轻导引（请彻底绕开以下已充分讨论的方向，开辟全新空间）\n'
      + '第一场已经充分展开的大类脉络均已由详尽备忘录归档交算力小局统筹，请不要在下面这些方向里重复打转、重新对账或续修局部悬案；请借这一场干净窗口，把全部精力投向真正能动手落成**新在线算法、新状态/时间表示或新动作集原型**的构造构想、尚未开采的外藏 `[R###]` 与沉睡的夜科学/开放线索：\n\n'
      + (truncated ? `${minutesBody.slice(0, 24000)}\n\n（正文超长，仅保留前 24,000 字）` : minutesBody),
    )
  }
  const qBlock = formatOpenQuestions(questions)
  if (qBlock) parts.push(`### 本波开放思考题\n${qBlock}`)
  parts.push(
    `完成后，请调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${roundNo}, speech_act="POSTER", statement_md=..., unverified_ideas=[...])\` 落盘海报（写得自包含、让没看过你工作区的同仁一眼就能读懂）。`,
  )
  return parts.join('\n\n')
}

export function buildPosterR2Message({
  cid,
  waveNo,
  sessionNo,
  seat,
  roundNo,
  r1Posts,
  visitCounts = {},
  batchIdx = 0,
  batchCount = 1,
  humanAgenda = '',
  liveBanner = '',
}) {
  const nid = String(seat?.node_id || '')
  const peers = (Array.isArray(r1Posts) ? r1Posts : []).filter((p) => String(p?.node_id || '') !== nid)
  const seed = `${cid}:s${sessionNo}:${nid}`
  const shuffled = [...peers].sort((a, b) => deterministicRank(seed, a.post_no).localeCompare(deterministicRank(seed, b.post_no)))

  const catalogLines = shuffled.map((p) => {
    const pno = Number(p.post_no || 0)
    const cnt = Number(visitCounts?.[String(pno)] ?? 0)
    const countTag = batchIdx > 0 ? `（当前已有 ${cnt} 位同仁到访）` : ''
    const lead = extractSelfContainedLead(p.statement_md)
    return `- 帖 \`#${pno}\`｜席位 \`${p.node_id}\`${countTag}：${lead}`
  })

  const parts = [
    `现在进入 **第 ${waveNo} 波${sessionNo === 2 ? '第二场' : ''}学术研讨会 · 第 2 轮（逛摊与深度交谈${batchCount > 1 ? ` · 第 ${batchIdx + 1}/${batchCount} 批` : ''}）**。`,
    `你的席位是 \`${nid}\`。下面是大厅里其他同仁刚挂出的海报目录（已为你独立随机排布，去除头衔光环）：`,
    catalogLines.length > 0 ? catalogLines.join('\n') : '（暂未发现其他摊位海报）',
  ]
  if (humanAgenda) parts.push(`**人类研究者特别关注**：${humanAgenda}`)
  if (liveBanner) parts.push(liveBanner)
  parts.push(
    `请挑出 **2 到 3 个**最触动你、和你经验形成尖锐张力、或者你直觉被忽视的摊位，先调用 \`read_conference_posts(conference_id="${cid}", post_nos=[...], caller_node_id="${nid}")\` 完整精读海报（必要时可查相关馆藏或他树只读摘要），再一次性调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${roundNo}, speech_act="VISIT_NOTE", reply_to_post_nos=[...], target_node_ids=[...], statement_md=...)\` 写下你的逛摊笔记。`,
  )
  return parts.join('\n\n')
}

export function buildPosterR3Message({
  cid,
  waveNo,
  sessionNo,
  seat,
  isAdvisor,
  roundNo,
  incomingR2Nos = [],
  visitedBoothR2Nos = [],
  humanAgenda = '',
  liveBanner = '',
}) {
  const nid = String(seat?.node_id || '')
  const fam = String(seat?.family_id || '')
  const readHint = []
  if (incomingR2Nos.length > 0) {
    readHint.push(`- 到访你摊位并留评的 R2 帖号：\`${JSON.stringify(incomingR2Nos)}\``)
  } else {
    readHint.push('- 本场 R2 暂无人直接点名到访你的摊位（可顺手翻看你刚逛过摊位的后续讨论）。')
  }
  if (visitedBoothR2Nos.length > 0) {
    readHint.push(`- 你 R2 曾深访摊主及其相关回应的帖号：\`${JSON.stringify(visitedBoothR2Nos)}\``)
  }

  const parts = [
    `现在进入 **第 ${waveNo} 波${sessionNo === 2 ? '第二场' : ''}学术研讨会 · 第 3 轮（反共识结账笔记）**。`,
    `你的席位是 \`${nid}\`${fam ? `（学派树 \`${fam}\`）` : ''}。在动笔结账前，请先调用 \`read_conference_posts(conference_id="${cid}", post_nos=[...], caller_node_id="${nid}")\` 读完与你相关的 R2 交流帖：\n${readHint.join('\n')}`,
  ]
  if (humanAgenda) parts.push(`**人类研究者特别关注**：${humanAgenda}`)
  if (liveBanner) parts.push(liveBanner)
  const poolReminder = isAdvisor
    ? '如你在翻阅馆藏时发现了沉睡高价值夜科学假说、被忽视的外藏 `[R###]` 或明显过时的 `OPEN` 旧单，请在结账笔记中顺手写清具体编号与专业建议。'
    : '请务必在结账笔记里留下你对本树积压待决夜科学假说（该转正还是证否）与本树 `OPEN` 池过期/新建线索的一线专业建议——这些结账笔记会直接置顶在学派树主页供后代继承，并由算力席位审阅。'
  parts.push(
    `${poolReminder}\n\n随后调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=${roundNo}, speech_act="CHECKOUT", reply_to_post_nos=[...], statement_md=..., unverified_ideas=[...])\` 提交一份**无需上下文即可读懂**的独立结账笔记（不要为了礼貌撤回未经实证推翻的真分歧）。`,
  )
  return parts.join('\n\n')
}

export function buildSession1MinutesChroniclerPrompt({
  cid,
  qid,
  waveNo,
  r1Nos = [],
  r2Nos = [],
  r3Nos = [],
}) {
  return [
    `**${qid} 第 ${waveNo} 波第一场学术研讨会（\`${cid}\`）**已全部完成 R1 海报、R2 逛摊与 R3 反共识结账。`,
    `请作为零立场测绘官，先调用 \`read_conference_posts(conference_id="${cid}", section="ACADEMIC", offset=0, limit=6)\` 分批无损精读第一场全部帖文（R1 帖号 \`${JSON.stringify(r1Nos)}\`、R2 帖号 \`${JSON.stringify(r2Nos)}\`、R3 帖号 \`${JSON.stringify(r3Nos)}\`）。`,
    `接下来你需要分两步完成两份面向不同读者的文稿。**本轮先写第一份：《第一场研讨会详尽备忘录》**（面向全院图书馆永久档案与稍后落槌的独立算力小局）：请按你宪章第 4 节，放心把第一场沉淀下来的核心机制分解、互斥竞争解释、具体实测边界与反常悬案、跨派火花，以及一线对夜科学/\`OPEN\` 池的体检意见一五一十记全，确保算力小局不遗漏任何硬事实（严禁替双方裁判或劝和）。`,
    `完成后，请调用 \`publish_topic_survey(question_id="${qid}", topic_slug="wave_${waveNo}_session1_memo", title="第 ${waveNo} 波第一场学术研讨会详尽备忘录", one_line_summary=..., body_md=..., cited_entry_ids=[...], survey_kind="POST_CONFERENCE_SYNTHESIS", conference_id="${cid}")\` 归档第一份备忘录（\`cited_entry_ids\` 仅填真实馆藏编号或 \`[]\`）。落盘后我将立刻请你接着撰写第二份精简轻导引。`,
  ].join('\n\n')
}

export function buildSession2BriefChroniclerPrompt({
  cid,
  qid,
  waveNo,
}) {
  return [
    `第一份《第一场研讨会详尽备忘录》已安全归档并留给独立算力小局审阅。现在请彻底放下保留细节的顾虑，为即将走进**第 ${waveNo} 波第二场互补学术研讨会**的一线与客座学者单写**第二份文稿：《第二场互补交流轻导引》**（约 **750 字**，干净克制、无上下文可读懂）。`,
    `写作请严格遵循「前简后阔」两段结构：\n`
    + `1. **第一场已充分讨论并已归档的大类方向（约 350 字）**：用 4–5 条高度凝练的一两句话点清大类方向即可——**刻意不贴公式、不写局部数字、不列具体反常悬案细节或争论原话**（那些已全部留在备忘录里；在第二场重提细碎悬案会把学者重新吸回旧账修补）；\n`
    + `2. **尚未触碰的空白空间与未动外藏轮廓（约 400 字）**：简明点出书架上零阅读的外藏 \`[R###]\` 编号与核心大意、第一场几乎没碰过的底层维度（如时间/状态表示/动作集合/全局结构等）以及沉睡的夜科学方向轮廓，绝不替第二场指定题目，把干净开阔的舞台留给第二场去造全新的在线算法原型。`,
    `完成后，请调用 \`publish_topic_survey(question_id="${qid}", topic_slug="wave_${waveNo}_session1_brief", title="第 ${waveNo} 波第二场互补交流轻导引", one_line_summary=..., body_md=..., cited_entry_ids=[...], survey_kind="POST_CONFERENCE_SYNTHESIS", conference_id="${cid}")\` 落盘；入库后系统将自动开启第二场互补研讨会。`,
  ].join('\n\n')
}

export function buildPortfolioAdvisorMessage({
  cid,
  qid,
  waveNo,
  seat,
  s1R3Nos = [],
  s2R3Nos = [],
  session1MinutesMd = '',
  humanAgenda = '',
  liveBanner = '',
}) {
  const nid = String(seat?.node_id || '')
  const parts = [
    `现在进入 **${qid} 第 ${waveNo} 波独立旁观算力建议环节（\`${cid}\`）**。`,
    `你的席位是 \`${nid}\`（独立旁观建议官，从未在学术场发过言，与另一位旁观建议官背靠背独立起草建议）。`,
    `请先调用 \`get_conference_dossier(conference_id="${cid}")\` 查看全院硬账本与槽位上限，再调用 \`read_conference_posts(conference_id="${cid}", post_nos=...)\` 等权精读两场学术会的全部 R3 结账笔记：\n`
    + `- 第一场 R3 结账帖号：\`${JSON.stringify(s1R3Nos)}\`\n`
    + `- 第二场 R3 结账帖号：\`${JSON.stringify(s2R3Nos)}\`\n`
    + '（如需深究某条具体争论，可按需追查对应 R1/R2 帖或用 `pull_lineage(mode="tree")`、`get_library_entry` 核实源码、夜科学与 `OPEN` 工单。）',
  ]
  if (session1MinutesMd) {
    const minStr = String(session1MinutesMd)
    parts.push(`### 第一场研讨会讨论纪要参考\n${minStr.length > 24000 ? `${minStr.slice(0, 24000)}\n\n（已保留前 24,000 字）` : minStr}`)
  }
  if (humanAgenda) parts.push(`**人类研究者 / 总控特别议题**：\n${humanAgenda}`)
  if (liveBanner) parts.push(liveBanner)
  parts.push(
    `完成后，调用 \`submit_conference_statement(conference_id="${cid}", node_id="${nid}", round_no=7, speech_act="PORTFOLIO_ADVICE", statement_md=...)\` 提交你的一页纸独立算力配置与池子核销建议（记住：本次无需签发公报，公报由第三位终局决策官落槌）。`,
  )
  return parts.join('\n\n')
}

export function buildPortfolioAdjudicatorMessage({
  cid,
  qid,
  waveNo,
  s1R3Nos = [],
  s2R3Nos = [],
  adviceNos = [],
  session1MinutesMd = '',
  humanAgenda = '',
  liveBanner = '',
}) {
  const parts = [
    `现在进入 **${qid} 第 ${waveNo} 波算力终局裁决环节（\`${cid}\`）**。`,
    '你是三席算力制衡中的第三位无状态终局决策官。两场无主席学术海报会与两位独立旁观建议官的背靠背报告均已落盘：',
    `- 第一场 R3 结账帖号：\`${JSON.stringify(s1R3Nos)}\`\n`
    + `- 第二场 R3 结账帖号：\`${JSON.stringify(s2R3Nos)}\`\n`
    + `- 两位独立旁观建议官的 \`PORTFOLIO_ADVICE\` 帖号：\`${JSON.stringify(adviceNos)}\``,
    `请先调用 \`get_conference_dossier(conference_id="${cid}")\` 查看当前全院硬账本、各学派配额与保护期，再调用 \`read_conference_posts\` 等权精读两场 R3 结账笔记与两位旁观建议官报告；并用 \`pull_lineage(mode="tree")\` 核对拿槽学派树的 \`OPEN\` 工单池与待决夜科学假说。`,
  ]
  if (session1MinutesMd) {
    const minStr = String(session1MinutesMd)
    parts.push(`### 第一场研讨会讨论纪要参考\n${minStr.length > 24000 ? `${minStr.slice(0, 24000)}\n\n（已保留前 24,000 字）` : minStr}`)
  }
  if (humanAgenda) parts.push(`**人类研究者 / 总控特别议题**：\n${humanAgenda}`)
  if (liveBanner) parts.push(liveBanner)
  parts.push(
    `核对完毕后，一次性调用 \`submit_conference_verdict(conference_id="${cid}", actions=[...], communique_public_md=..., rationale_md=..., tree_mandates={...}, node_takeaways={...}, human_review_notes_md=...)\` 正式签发《资助公报》（严格满足总槽位守恒、两波幼苗保护期内禁止永久归档、可调至零槽休耕与有槽必有单；若人类修订了目标或本波调整了各树方向，请务必在 \`tree_mandates\` 中同步刷新对应保留树的战略委任状以防旧章程残留；凡含 \`CONVERGE_SUBPROBLEM\` 将自动挂起待人类研究者审批）。`,
  )
  return parts.join('\n\n')
}
