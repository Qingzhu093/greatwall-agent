/**
 * GreatWall v0.3 单探索节点生命周期驱动（PairLifecycle）。
 *
 * v0.3 核心演进：
 * 1. 伴随会话使用确定性 ID (`gw-comp-<node_id>`) 按需通过 `resumeOrSpawnAgent` 从磁盘唤醒，不再强依赖内存常驻；
 * 2. 45% 人工接管保护：每轮续推前检查 `control_state`（`PAUSE_DRAINING / HUMAN_ACTIVE` 时立即优雅让权退出，绝不抢麦、绝不误报崩溃交班！）；
 * 3. 支持 `EARLY_HANDOFF_READY`（人类显式授权后合法提前进入两步清醒交班）；
 * 4. 注入 `.greatwall_donors/` 只读双供体目录清单（杂交分支 `SYNTHESIS`）与最新口径提示，彻底移除旧五车道。
 * @module dsh-greatwall-v6up/pair_lifecycle
 */
import { runContextHoliday } from './host/context_holiday.js'
import fs from 'node:fs'
import path from 'node:path'
import { isGentleExitReason, sampleAgentContextPressure, syncLivePressureToDb } from './clock_and_turn_gap.js'
import { COMPANION_REFLECT_ASK_TOOLS, formatNodeSessionTitle } from './prompts.js'

const ACTIVE_EXPLORE_STATUSES = new Set(['EXPLORING', 'ACTIVE_REVISING'])

/** 字数预算倡导值（优先读 core_python/config.json 软目标，硬上限在后端静默缓冲）。 */
const DEFAULT_CHAR_BUDGETS = Object.freeze({ spawnGuidance: 600, handoff: 8000, archiveMap: 6000 })

export function resolveCharBudgets(orchestrator) {
  const clk = orchestrator?.runtimeConfig?.session_context_clock || {}
  const pick = (value, fallback) => (Number.isFinite(Number(value)) && Number(value) > 0 ? Number(value) : fallback)
  return {
    spawnGuidance: pick(clk.spawn_guidance_soft_chars ?? clk.max_spawn_guidance_chars, DEFAULT_CHAR_BUDGETS.spawnGuidance),
    handoff: pick(clk.max_handoff_chars, DEFAULT_CHAR_BUDGETS.handoff),
    archiveMap: pick(clk.max_archive_map_soft_chars ?? clk.max_archive_map_chars, DEFAULT_CHAR_BUDGETS.archiveMap),
  }
}

/**
 * 持久化待交班封存标记（v0.4 纯净 `HANDOFF_SEAL` 与 `explorer_summary_md`）。
 */
export async function recordPendingHandoff(control, {
  workspaceRoot, nodeId, mode = 'HANDOFF_SEAL', explorerSummaryMd = '', reason = '',
} = {}) {
  if (typeof control !== 'function' || !nodeId) return null
  return control('control_plane/record_pending_handoff', {
    workspace_root: workspaceRoot,
    node_id: nodeId,
    mode,
    explorer_summary_md: String(explorerSummaryMd || ''),
    reason,
  }).catch(() => null)
}

export function scanPreClonedMounts(worktreeAbsPath) {
  const found = []
  for (const dirName of ['.greatwall_donors', '.greatwall_library']) {
    const dir = path.join(worktreeAbsPath, dirName)
    if (!fs.existsSync(dir)) continue
    try {
      for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        if (e.isDirectory()) found.push(`${dirName}/${e.name}`)
      }
    } catch {}
  }
  return found
}

function resolveCompanionSessionId(node) {
  return String(node?.companion_session_id || `gw-comp-${node?.node_id || 'unknown'}`)
}

export async function disposeNodeCompanion(port, nodeId, status = 'completed') {
  if (!port || !nodeId) return
  if (typeof port.disposeCompanion === 'function') {
    await port.disposeCompanion(nodeId, status)
  }
}

/** PRE_SPAWN：确定性会话 ID `gw-comp-<node_id>` 写看板，写完即可释句柄归档（后续阶段原生 resume 唤醒）。 */
export async function runPreSpawnBriefingWithCompanion(port, node, { signal = null } = {}) {
  const budgets = resolveCharBudgets(port)
  const compSid = resolveCompanionSessionId(node)
  const runner = typeof port.resumeOrSpawnAgent === 'function' ? port.resumeOrSpawnAgent : port.spawnAndRunAgent
  const compRes = await runner({
    role: 'lineage_companion',
    sessionId: compSid,
    nodeId: node.node_id,
    branchId: node.branch_id,
    questionId: node.question_id,
    cwd: node.worktree_abs_path,
    uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id }),
    shortTransaction: true,
    keepAliveAfterIdle: false,
    archiveOnComplete: false,
    signal,
    prompt: `阶段 PRE_SPAWN（全新一代伴随开局准备 · TIER_1 防过早锚定保护期：禁止把非授权全馆内藏提前塞给探索者）。
1. 先调用 get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="PRE_SPAWN")，消化本树演化树图（lineage_tree）、父代微仓库（latest_parent_handoff）、待融合供体摘要（merge_donors，如有）、同树兄弟在途占坑、未消费审稿反馈与最新委任状（跨树合体树享有 TIER_2_SYN，可跨双亲树调 pull_lineage 与查双亲 CORE L3）。
2. 【自主决定开局桌面 Clone】当前新节点工作台是一张干净白纸（仅含只读 inputs/）。请像经验丰富的科研导师一样决定是否需要提前为探索者准备参考代码副本：
   - 顺延（EXTEND）或健康锚点回溯时：若父节点（或更干净的某位祖先）微仓库中有本代直接要接着改的代码/配置/草稿，调用 pull_lineage(node_id="${node.node_id}", mode="checkout", target_node_id="<nid>") 将其原样独立拷贝至本地可写目录 \`.greatwall_donors/<nid>/\`；
   - 同树交融（INTRA_MERGE）或跨树合体（SYNTHESIS_MERGE）时：平等地将核心供体节点的微仓库各自 checkout 进独立的 \`.greatwall_donors/<nid>/\`（跨树合体可按需一并调 get_library_entry 拉取双亲关键 CORE L3 至 \`.greatwall_library/<L3-ID>/\`），绝不偏袒单边；
   - 初代新学派（Gen 1）、或前沿要求 clean_slate 推倒重来、或父代架构已被证伪避免锚定时：刻意留白，不要硬塞旧代码！
3. 【学派承诺期守夜纪律（纯树 × 合体树双态对齐）】
   - 若为纯学派树（PURE / HUMAN_SEEDED）：在初代（Gen 1）或本树尚未真正编码/推导并实测过其登记的核心正交范式（orthogonal_contrast）前，你的寄语必须护航探索者直面本学派核心机制构造最小原型（Toy Model），**严禁命令探索者“先绕去做别的学派的确定性基线、等基线跑通再考虑本学派方法”**，防止开局前 10 步就被推向低阻力局部吸引子（注意：37%+ 合理复用他派 CORE L3 当引理/子工具属「借刀」而非漂移；若真发现需机制级融合，应提议研讨会开 SPAWN_SYNTHESIS 而非在纯树内私下换魂）；
   - 若为跨树合体树（SYNTHESIS）：Gen 1 平等预 Clone 双供体并鼓励对照双单亲基线验证“1+1 > 1”的新耦合机制，**严防退化成只用单边母树的伪合体**；Gen 2+ 以合体树自身已确立的耦合骨架为主干，双亲新节点仅在破解耦合接口障碍时按需回看，切勿沦为单边母树的同步镜像树！
4. 最后调用 save_spawn_guidance(branch_id="${node.branch_id}", node_id="${node.node_id}", focus_guidance_md="...", active_claim_md="...") 提交 <= ${budgets.spawnGuidance} 字导师战略寄语（点明本代独特科学焦点、最关键一步、已验证死胡同边界；若刚才预 Clone 了仓库，用 1–2 句点明本地目录路径与核心入口，并告知本地副本完全可写、可自由改造或另拉其他节点），并确认 active_claim_md 占坑声明。`,
  })
  return compRes
}

/** REFLECT_37：强制两阶段真实 P2P 苏格拉底对抗问诊（首拍卸解锁工具防自问自答 + 探索者只读锁死防写码跑偏 + 诊断结果直注探索者）。 */
export async function runReflect37SocraticDialogue(orchestrator, node, expSessionId, latestBlackbox, signal) {
  const compSid = resolveCompanionSessionId(node)
  const runner = typeof orchestrator.resumeOrSpawnAgent === 'function'
    ? orchestrator.resumeOrSpawnAgent
    : orchestrator.spawnAndRunAgent

  // 第 1 拍：伴随仅挂载查卷与提问工具（物理卸载 record_reflection_and_unlock_pull），必须先向探索者抛出真实诊断问题
  const askPrompt = `阶段 REFLECT_37 · 第 1 拍（真实 P2P 苏格拉底发问，严禁自问自答）！
请以「领域顶尖外部人类学者审稿人」的身份入场：不是同门师兄，而是第一次读到这份稿子、只认证据与推理严格性、语气客观冷峻的独立审稿人。
### 双镜头材料 A · 探索者外部行为轨迹（去思维链）
${latestBlackbox}

### 双镜头材料 B · 客观观测与工作树工件
（运行记录、正式观测编号与产物路径以 get_companion_context 返回的客观回执为准，勿凭叙述推断）

请先调用 get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="REFLECT_37") 获取本树禁区、工作树清洁清单 \`worktree_inventory\`（严禁对根目录盲调无过滤 \`glob("**/*")\`，仅按需定向 read 核心文件）、立树不可变范式基因（family_mechanism_signature 与 family_orthogonal_contrast）以及随机抽出的 2 道 S01–S11 外部专家反思镜头，可再用 pull_lineage(mode="tree") 对照本树多叉演化树图。
本拍请勿调用解锁工具，请同时完成「外部专家镜头穿透」与「学派范式忠实度体检」（检验探索者 0%–37% 是否仍在坚持本学派独立范式，还是已悄悄滑向同框架参数微调或他派局部吸引子），直接面向探索者输出 1–2 个直击隐含假设、边界盲区、范式漂移或机制漏洞的尖锐苏格拉底问题（不超过 450 字），只问不评、不要给方案、不要替其选择路线，等待探索者本人真实作答！`

  let askRes = await runner({
    role: 'lineage_companion',
    sessionId: compSid,
    nodeId: node.node_id,
    branchId: node.branch_id,
    questionId: node.question_id,
    cwd: node.worktree_abs_path,
    uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id, suffix: '37%发问' }),
    shortTransaction: true,
    keepAliveAfterIdle: false,
    archiveOnComplete: false,
    allowedMcpOverride: COMPANION_REFLECT_ASK_TOOLS,
    signal,
    prompt: askPrompt,
  })

  let questionText = String(askRes?.lastAssistantText || '').trim()
  if (!questionText) {
    // 若第 1 拍只调用了查询工具而未输出文本，补推一拍索要发问文本
    const retryAsk = await runner({
      role: 'lineage_companion',
      sessionId: compSid,
      nodeId: node.node_id,
      branchId: node.branch_id,
      questionId: node.question_id,
      cwd: node.worktree_abs_path,
      uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id, suffix: '37%发问' }),
      shortTransaction: true,
      keepAliveAfterIdle: false,
      archiveOnComplete: false,
      allowedMcpOverride: COMPANION_REFLECT_ASK_TOOLS,
      signal,
      prompt: '你已查阅上下文但尚未输出提问文本。请立即以客观冷峻的外部审稿人视角，用 <=400 字纯文本向探索者提出 1–2 个尖锐诊断问题（只问不评）。',
    })
    questionText = String(retryAsk?.lastAssistantText || '').trim()
  }

  let answerText = ''
  if (questionText) {
    // 物理只读锁定探索者会话（禁止 pwsh / write / edit / run_isolated_eval），防止探索者在问诊应答回合动手改码跑爆水位！
    if (typeof orchestrator.setSessionReadonly === 'function') {
      orchestrator.setSessionReadonly(expSessionId, true, 'REFLECT_37')
    }
    try {
      const expReply = await orchestrator.continueAliveAgent(
        expSessionId,
        `【37% 苏格拉底专家问诊 · 只读纯文本应答】一位领域顶尖外部人类学者审稿人，针对你前 37% 的推导与产物提出了以下质询（当前已临时锁定只读态，请勿写码或调终端，直接用不超过 450 字纯文本正面作答：正面回应其假设、边界与证据，不必辩解；答毕自动解锁内藏与全部研究工具）：\n\n${questionText}`,
        { signal },
      )
      answerText = String(expReply?.lastAssistantText || '').trim()
    } finally {
      if (typeof orchestrator.setSessionReadonly === 'function') {
        orchestrator.setSessionReadonly(expSessionId, false)
      }
    }
  }

  // 第 2 拍：恢复完整伴随工具集（含 record_reflection_and_unlock_pull），基于完整真实问答判定并解锁 TIER_2（绝不截断在 480 字！）
  const clipReflectTurn = (txt) => (txt.length > 4000 ? `${txt.slice(0, 3960)}\n…（超 4000 字已按单轮上限安全截略）` : txt)
  const unlockPrompt = answerText
    ? `阶段 REFLECT_37 · 第 2 拍（审阅探索者真实回答并解锁 TIER_2）：
### 你提出的诊断问题
${clipReflectTurn(questionText)}

### 探索者真实回答
${clipReflectTurn(answerText)}

请据此从 S01–S11（优先采用本拍抽中的 2 道外部专家镜头）选定 1–2 个类别，立即调用 record_reflection_and_unlock_pull(node_id="${node.node_id}", selected_categories=[...], turns=[{"question": ..., "answer": ...}], verdict_3state="SUFFICIENT_EVIDENCE|MINIMAL_EXPERIMENT_NEXT|NEED_CONTROL_GROUP", diagnosis_summary_md="...") 完成落库解锁！诊断意见只写客观判据（证据等级、适用边界、缺失对照），不写路线指令。`
    : `探索者在只读问诊回合未返回有效文本。请根据其前序黑匣子轨迹（问题：${(questionText || '前 37% 核心假设核验').slice(0, 200)}；回答记录为"(探索者未返回文本，按已有轨迹客观诊断)"），调用 record_reflection_and_unlock_pull 完成诊断并解锁内藏。`

  let unlockSignalReceipt = null
  try {
    const compUnlockRes = await runner({
      role: 'lineage_companion',
      sessionId: compSid,
      nodeId: node.node_id,
      branchId: node.branch_id,
      questionId: node.question_id,
      cwd: node.worktree_abs_path,
      uiLabel: formatNodeSessionTitle('lineage_companion', { questionId: node.question_id, nodeId: node.node_id, suffix: '37%解锁' }),
      shortTransaction: true,
      keepAliveAfterIdle: false,
      archiveOnComplete: false,
      signal,
      prompt: unlockPrompt,
    })
    const hit = (compUnlockRes?.turnSignals || []).find(
      (s) => s.toolName === 'record_reflection_and_unlock_pull' && s.receipt?.ok !== false,
    )
    if (hit?.receipt) unlockSignalReceipt = hit.receipt
  } finally {
    await disposeNodeCompanion(orchestrator, node.node_id, 'completed')
  }

  let unlocked = Boolean(unlockSignalReceipt)
  const recData = unlockSignalReceipt?.data || {}
  if (!unlocked) {
    const controlBridge = orchestrator.bridge || (typeof orchestrator.control === 'function' ? { control: orchestrator.control } : null)
    if (controlBridge) {
      try {
        const syncRes = await controlBridge.control('control_plane/sync_pressure', {
          workspace_root: orchestrator.workspaceRoot,
          node_id: node.node_id,
          pressure_tokens: Math.max(1, Number(node.pressure_tokens || 1)),
        })
        if (syncRes?.data?.first_reflection_unlocked) unlocked = true
      } catch {}
    }
  }
  return {
    unlocked,
    verdict3State: String(recData.verdict_3state || ''),
    diagnosisSummaryMd: String(recData.diagnosis_summary_md || ''),
  }
}

/** HANDOFF_SEAL / CRASH_RECOVERY：按确定性 `gw-comp-<node_id>` 原生 resume 提交清醒交班封存并支持确定性直落。 */
export async function runHandoffWithCompanion(
  orchestrator,
  node,
  {
    mode = 'HANDOFF_SEAL',
    latestBlackbox = '',
    explorerSummaryText = '',
    interruptReason = '',
    signal = null,
  } = {},
) {
  const isCrash = mode === 'CRASH_RECOVERY'
  const budgets = resolveCharBudgets(orchestrator)
  const compSid = resolveCompanionSessionId(node)
  const effectiveSummary = String(explorerSummaryText || node?.explorer_summary_md || '').trim()
  const gentleReason = isGentleExitReason(interruptReason) ? interruptReason
    : (isGentleExitReason(node?.pending_handoff_reason) ? node.pending_handoff_reason : '')

  const isReviseLeaf = Boolean(Number(node?.is_revise_leaf || 0))
    || String(node?.node_status || '') === 'ACTIVE_REVISING'
    || String(node?.claimed_lead_kind || '') === 'REVISE_MANUSCRIPT'

  const promptBody = isCrash
    ? `阶段 CRASH_RECOVERY（探索者 ${node.node_id} 在未达 85% 水位时异常中断：${interruptReason || 'unknown'}）。
### 中断前黑匣子轨迹摘要
${latestBlackbox || '(无额外轨迹，请直接以工作树工件与客观观测为准)'}

请调用 get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="CRASH_RECOVERY")，只要存在有价值的推导或产物即设 is_empty_crash=false 抢救入 DAG，否则设 is_empty_crash=true，调 submit_node_handoff 封存落库。`
    : (isReviseLeaf
      ? `阶段 HANDOFF_SEAL【独立退修杂务铲子专属极简收尾】（探索者已完成修订并退场${gentleReason ? `；本轮为被动温和退场 ${String(gentleReason).slice(0, 72)}` : ''}）。
### 杂务铲子退修总结
${effectiveSummary || '(请直接对照根目录 REVISION_TASK.md 与修改后的 papers/<slug>/ 核对)'}

请调用 get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="HANDOFF_SEAL")，先审阅回执内置的 \`worktree_inventory\`（勿对根目录盲调 \`glob("**/*")\`），核对改稿结果后调用 submit_node_handoff：
1. 只需简明填写 about_md（15–160 字）、topics（2–3 个具体标签）、readme_md（简要记录针对 REVISION_TASK.md 各条硬伤与审稿人批注的闭环或无解原因，无需长篇大论）；
2. **核心动作**：若硬伤已修完并自测通过，务必在 \`manuscript_submissions\` 中传入匹配原单号的 \`revises_review_id\` 重投（内核将跳过 Stage 1 直通 Stage 2 红队复验！）；若经实证确认硬伤无解放弃重投，留空 \`manuscript_submissions\` 并在 readme_md 写清原因；
3. **纯叶子边界**：杂务铲子禁止派生主线前沿、禁止改树状态（内核将自动锁定 tree_next_action="CONTINUE" 并忽略主线写权）。`
      : `阶段 HANDOFF_SEAL（探索者已完成只读亲笔总结并退场${gentleReason ? `；本轮为温和退场 ${String(gentleReason).slice(0, 72)}，同样必须完成清醒交班封存，绝不留空壳节点` : ''}）。
### 探索者亲笔总结
${effectiveSummary || '(请直接依据工作树与客观观测核对)'}

### 探索者退场前黑匣子轨迹摘要
${latestBlackbox || '(无额外轨迹)'}

请先调用 get_companion_context(branch_id="${node.branch_id}", node_id="${node.node_id}", mode="HANDOFF_SEAL")，**第一步直接审阅回执中内置的类 git status 分层清洁清单 \`worktree_inventory\`**（已自动折叠 \`inputs/\`、\`.greatwall_donors/\`、\`.greatwall_library/\` 与超 25 文件的大批量运行产物目录）；仅对需要核验代码细节的具体目录使用定向 \`glob("tools/*")\` / \`read\`，**严禁对根目录盲调无过滤的 \`glob("**/*")\`**！你是本节点微仓库唯一的 Maintainer：
1. 【自主 Push 入库清单 \`curated_packages\`】系统不再替你盲扫 tools/*.py，微仓库收录什么完全由你在 \`curated_packages\` 中显式决定（不限目录名与文件后缀）：
   - 应当收录：本代新写或实质改进的可复用算法代码、配套参数/配置文件（.json/.yaml/.csv/.lean 等）、复现脚本、有独立价值的精炼汇总表与未完论文草稿（本次送审论文目录与 candidate_rel_path 内核自动并入，不漏也不怕重）；
   - 避免收录：\`worktree_inventory\` 中标为 \`collapsed: true\` 的大批量运行产物/日志目录（切勿把 \`runs/\`、\`logs/\` 等整个目录塞进去，若含关键汇总表请仅精准指定单个汇总文件路径）、废弃临时脚本，以及从上游 Clone 下来但本代未做实质改造的 \`.greatwall_donors/\` 或 \`.greatwall_library/\` 目录；
   - 纯理论推演或纯证伪无代码资产时，诚实传 \`curated_packages=[]\` 即可。
2. 【微仓库主页】写齐 about_md（倡导 <=160 字，一句话界定本代唯一贡献与适用边界）、topics（2–4 个具体底层机制标签，禁填 general）、readme_md（倡导 <=3000 字，动机—推导/实验发现—精确适用条件与死胡同—正式观测编号，末尾用 2–4 行简列入库核心文件入口方便下一代伴随一键判断是否 Clone）。有夜科学赌注时用 holiday_bet_outcome 按客观观测核销。
3. 【前沿排班品味红线（0..2 条，宁缺毋滥）】提交 \`proposed_frontier_leads\` 时请按实填报 **0 至 2 条**真正值得投入下一班次的扎实方向：
   - **宁缺毋滥（0 条合法）**：若本树当前方向已达自然阶段终点或暂无真正高杠杆新猜想，**请直接传 \`proposed_frontier_leads=[]\` 绝不硬凑低质水单**！当本树无剩余在跑主线且无剩余 OPEN 前沿时，内核仅自动降槽休耕 \`slot_quota=0\` 省算力（绝不自动归档，归档权严守归研讨会/人类 PI）；
   - **导师品味校正**：对照原始科学目标行使品味校正权——绝不盲目照抄探索者的局部洁癖排序；若本代刚证明/发现高杠杆新机理却尚未验证端到端目标收益，必须将其提拔为最高优先级（防过早换向）；严格使用大数优先的 1–100 整数标尺（85–100 仅限直击原题核心瓶颈或乘胜兑现刚握住的机理钥匙，严禁授予元审计/局部细节；60–84 承重引理/内融/真实退修；35–59 次要边界收紧与局部失配归因；1–34 备选支线；严禁用 1/2/3 表示最高优！REVISE_MANUSCRIPT 必须绑定真实 target_review_id）。仅当成果直接推进原始科学目标且达跨学派决策改变标准或扎实本树推进时，用 manuscript_submissions 异步送审。最后调用 submit_node_handoff 原子 Push 封存，落库成功即本班结束。`)

  const runner = typeof orchestrator.resumeOrSpawnAgent === 'function'
    ? orchestrator.resumeOrSpawnAgent
    : orchestrator.spawnAndRunAgent
  try {
    await runner({
      role: 'lineage_companion',
      sessionId: compSid,
      nodeId: node.node_id,
      branchId: node.branch_id,
      questionId: node.question_id,
      cwd: node.worktree_abs_path,
      uiLabel: formatNodeSessionTitle('lineage_companion', {
        questionId: node.question_id,
        nodeId: node.node_id,
        suffix: isCrash ? '崩溃抢救' : (isReviseLeaf ? '退修极简收尾' : '85%清醒交班'),
      }),
      shortTransaction: true,
      archiveOnComplete: true,
      signal,
      prompt: promptBody,
    })
  } finally {
    await disposeNodeCompanion(orchestrator, node.node_id, isCrash ? 'completed_crash_recovery' : 'completed')
  }
}

export async function driveExplorerCompanionPair(
  orchestrator,
  node,
  snap,
  expSessionId,
  { signal = null, maxExploreTurns = Infinity } = {},
) {
  const qid = node.question_id || ''
  const preClonedMounts = scanPreClonedMounts(node.worktree_abs_path)
  // v0.4：优先取子题级 question_goal_md（全卷原文，绝不 slice 腰斩）；仅单子题课题回退全卷目标
  const subRuntime = Array.isArray(snap?.subproblem_runtime_state) ? snap.subproblem_runtime_state : []
  const subRow = subRuntime.find((s) => String(s?.question_id || '') === String(qid))
  const goalMd = String(
    subRow?.question_goal_md
      || snap?.subproblem_states?.[qid]?.question_goal_md
      || (Array.isArray(snap?.required_questions) && snap.required_questions.length === 1 ? snap?.goal_and_completion_md : '')
      || '',
  ).trim()
  const specRev = Number(node.spec_revision ?? snap?.latest_spec_revision ?? 0)
  const effWindow = Number(
    (typeof orchestrator.getEffectiveContextWindow === 'function' ? orchestrator.getEffectiveContextWindow() : 0) ||
      node.effective_context_window ||
      360_000,
  )
  const availableInstruments = (snap?.active_instruments || []).filter(
    (inst) => inst && inst.health_status !== 'UNHEALTHY' && (String(inst.question_id || '') === String(qid) || String(inst.question_id || '') === 'ALL'),
  )
  const instrumentsMd = availableInstruments.length
    ? availableInstruments
        .map((inst) => {
          let hint = ''
          try {
            const specObj = typeof inst.default_spec_json === 'string' ? JSON.parse(inst.default_spec_json || '{}') : (inst.default_spec_json || {})
            hint = String(specObj?.interface_hint || '').trim()
          } catch {}
          const oneLiner = String(inst.purpose_one_liner || '').trim() || (hint ? `接口约定: ${hint}` : '')
          return `- \`${inst.instrument_id}\` (v${inst.version}, ${inst.instrument_role}, schema=${inst.artifact_schema || 'python_run'})${oneLiner ? `: ${oneLiner}` : ''} — 完整使用手册调 \`get_library_entry(entry_id="INST:${inst.instrument_id}")\``
        })
        .join('\n')
    : ''

  // v0.4 开局上下文（B-14）：废除全卷契约 slice(0,1200) 腰斩与 18KB 五段式看板，改用
  // get_library_overview（全卷目标 + 仪器一句话名录 + 外藏 [R###] 菜单）+ pull_lineage(mode=tree)（<10KB 演化树图与完整 OPEN 池）
  // + 伴随已落库的 <=600 字导师战略寄语 spawn_guidance_md（及 REVISION_TASK.md 退修提示）构成高信噪比开局。
  const budgets = resolveCharBudgets(orchestrator)
  const spawnGuidanceMd = String(node.spawn_guidance_md || '').trim()
  // v0.4.3-alpha.2：优先认数据库固化布尔列 is_revise_leaf，严禁磁盘猜身份！
  const isReviseShortSlot = Boolean(Number(node.is_revise_leaf || 0))
    || String(node.node_status || '') === 'ACTIVE_REVISING'
    || String(node.claimed_lead_kind || '') === 'REVISE_MANUSCRIPT'
  const revisionTaskHint = isReviseShortSlot
    ? '### 退修专员职责画像（REVISION_TASK.md · 精准外科手术式退修纯叶子）\n你是独立退修短槽专员，而非主线开放探索者。请立刻通读根目录 `REVISION_TASK.md`，聚焦消解 Stage 2 红队锁定的 1–3 条核心硬伤（或以最小实证确认某条在当前框架下确不可修通并坦诚停手）：\n- **最小闭环纪律**：严禁借退修另起炉灶、扩张无关新定理或反复重构已通过部分；补齐硬伤对应证明/对照/仪器观测、同步更新 `papers/<slug>/paper.md`（切勿删丢样本量、置信区间与成立边界）并核验无误后，**立即汇报逐条闭环清单并自然结束回合**交由伴随以 `revises_review_id` 直通 Stage 2 重投，无需强刷上下文水位。'
    : ''
  const taskContextParts = [
    '## 当前分配工作区与任务契约',
    `- node_id: \`${node.node_id}\` | branch_id: \`${node.branch_id}\` | family_id: \`${node.family_id || ''}\` | question_id: \`${qid}\` (口径 v${specRev})`,
    `- branch_kind: \`${node.branch_kind || 'PURE'}\` | effective_context_window: \`${effWindow}\` tokens${isReviseShortSlot ? '（独立退修纯叶子短槽：已解锁全馆、跳过 37%/62% 强推，修完自测通过直接汇报闭环清单并结束回合）' : '（37% 苏格拉底问诊解锁 / 62% 夜科学漫游 / 85% HANDOFF_SEAL 清醒交班）'}`,
    `- worktree_abs_path: \`${node.worktree_abs_path}\`（除官方只读 \`inputs/\` 外，整个工作台及预 Clone 目录均完全自由可写，按需 \`glob/read\`）`,
    '- 越界退回守则：若人类在聊天窗提出改题/停他枝/结题等全局诉求，立即调用 `handback_to_chief` 原样退回总控，绝不越权执行。',
    isReviseShortSlot
      ? ''
      : ('### 0% 开局两步（高信噪比入口，请先完成）\n' +
        `1. \`get_library_overview(question_id="${qid}")\`：一次性取回本子题完整目标与完成判据、活跃仪器一句话名录与可外借经典文献 [R###] 菜单（0% 阶段仅外藏，不含内藏结论）。\n` +
        '2. `pull_lineage(mode="tree")`：读出本学派 <10KB 多叉演化树图、立树正交思想边界、完整 OPEN 工单池（<=20 条）、待决夜科学假说与全树客观徽章；需要精读某代微仓库用 `mode="readme"`，随时可用 `mode="checkout"` 将任意本树（或合体双亲树）历史微仓库完整独立拷贝到本地 `.greatwall_donors/<nid>/` 自由运行和修改。'),
    goalMd ? `### 子题目标与完成判据（全卷原文）\n${goalMd}` : '',
    instrumentsMd ? `### 本子题活跃科研仪器（调跑前先查 INST 手册）\n${instrumentsMd}` : '',
    preClonedMounts.length ? `### 伴随已预备的本地可写 Clone 仓库（完全可写可改，绝不影响远端原件）\n${preClonedMounts.map((d) => `- \`${d}\``).join('\n')}` : '',
    node.branch_kind === 'HUMAN_SEEDED' ? '### 人类研究蓝图\n请先完整读取 inputs/human_seed_blueprint.md，再按当前任务验证其中的推导。' : '',
    spawnGuidanceMd ? `### 导师战略寄语（${spawnGuidanceMd.length} 字 / 上限 ${budgets.spawnGuidance} 字；用于校准方向，不是强制路线）\n${spawnGuidanceMd}` : '',
    revisionTaskHint,
  ].filter(Boolean)

  const runner = typeof orchestrator.resumeOrSpawnAgent === 'function'
    ? orchestrator.resumeOrSpawnAgent
    : orchestrator.spawnAndRunAgent

  const initControlBridge = orchestrator.bridge || (typeof orchestrator.control === 'function' ? { control: orchestrator.control } : null)
  if (initControlBridge) {
    await initControlBridge.control('control_plane/sync_pressure', {
      workspace_root: orchestrator.workspaceRoot,
      node_id: node.node_id,
      pressure_tokens: Math.max(0, Number(node.pressure_tokens || 0)),
      effective_context_window: effWindow,
    }).catch(() => {})
  }

  const expRes = await runner({
    role: 'explorer',
    sessionId: expSessionId,
    nodeId: node.node_id,
    branchId: node.branch_id,
    questionId: qid,
    cwd: node.worktree_abs_path,
    uiLabel: formatNodeSessionTitle('explorer', { questionId: qid, nodeId: node.node_id }),
    shortTransaction: false,
    signal,
    taskContextText: taskContextParts.join('\n\n'),
    prompt: isReviseShortSlot
      ? `本节点（node_id="${node.node_id}"，子题 ${qid} 口径 v${specRev}）为精准外科手术式退修短槽：请立即通读根目录 \`REVISION_TASK.md\`，只围绕 Stage 2 锁定的 1–3 条核心硬伤补齐证明/对照/复跑验真并更新 \`papers/<slug>/\`（严禁另起炉灶或扩写无关新定理）；全部闭环或实证确认无解后，立刻输出逐条修改闭环清单并自然结束回合进入交班重投。`
      : (String(node.branch_kind || '').toUpperCase() === 'SYNTHESIS'
          ? `请面向子题 ${qid}（node_id="${node.node_id}"，口径 v${specRev} · 跨树合体树 SYNTHESIS）开展探索：先调 get_library_overview(question_id="${qid}") 与 pull_lineage(mode="tree") 建立双亲耦合坐标；工作台已备妥或自行 pull_lineage(mode="checkout") 拉取的历史仓库均位于本地可写目录（可自由修改运行）；0–37% 你合法享有 TIER_2_SYN 权限，可对称查阅/Clone 本树及双亲学派微仓库与双亲 CORE L3（对非双亲的第三方学派仍保持隔离，37% 苏格拉底问诊与伪合体体检后解锁全馆），请聚焦兑现超越任一单边母树的深层耦合机制！`
          : `请面向子题 ${qid}（node_id="${node.node_id}"，口径 v${specRev}）开展探索：先调 get_library_overview(question_id="${qid}") 与 pull_lineage(mode="tree") 建立选题边界与学派坐标；工作台已备妥或自行 pull_lineage(mode="checkout") 拉取的历史仓库均位于本地可写目录（可自由修改运行）；0–37% 依据本树谱系、inputs/ 与外藏 [R###] 独立推进，37% 与导师完成真实苏格拉底问诊后解锁全馆 L2/L3 胶囊与专题综述（调 get_library_entry 自动独立拷贝至本地可写 .greatwall_library/<ID>/）。`),
    keepAliveAfterIdle: true,
  })

  let latestBlackbox = expRes.blackboxSummary
  let interrupted = expRes.isAbnormalEnd
  let lastTurnEndReason = expRes.turnEndReason || null
  let interruptReason = expRes.turnEndReason ? JSON.stringify(expRes.turnEndReason) : ''
  let terminatedExternally = false
  let yieldedToHuman = false
  let pausedByHost = false
  let finishCurrentTurn = false
  let waveHibernateReason = ''
  let earlyHandoffAuthorized = false
  let explorerSummaryText = ''
  let reflectedDone = Boolean(node.first_reflection_unlocked)
  const reflectPct = Number(orchestrator.getContextReflectPct?.() ?? 0.37)
  const holidayPct = orchestrator.getContextHolidayPct?.() ?? 0.62
  const handoffPct = Number(orchestrator.getContextHandoffPct?.() ?? 0.85)
  let latestPressurePct = Math.max(0, Number(node.pressure_tokens || 0)) / Math.max(1, Number(effWindow || 360000))
  // v0.4.3-alpha.4 蚁穴 #2 根治：废除 84.8%（剩余 0.2%）精确小数催命横幅，改用粗粒度研发节律相位提示
  const formatWaterlineBanner = () => {
    if (latestPressurePct >= handoffPct - 0.09) {
      return '【研究节律：收官推进期（临近 85% 清醒交班线，请自然收尾当前关键实证与稿件/代码落盘，无需为凑水位空转）】\n'
    }
    if (reflectedDone && !holidayDue && latestPressurePct >= holidayPct) {
      return '【研究节律：中后段推进期（已完成 62% 夜科学，请扎实兑现核心验证或论文整理）】\n'
    }
    if (reflectedDone) {
      return latestPressurePct >= holidayPct - 0.07
        ? '【研究节律：临近 62% 夜科学漫游（请先将当前关键推导或验证推向阶段闭环）】\n'
        : '【研究节律：全馆解锁深化攻坚期（距 62% 夜科学漫游尚充裕）】\n'
    }
    return latestPressurePct >= reflectPct - 0.07
      ? '【研究节律：临近 37% 外部专家问诊（请把当前核心推导或最小原型推至清晰检查点）】\n'
      : '【研究节律：独立深潜期（早期，距 37% 外部专家问诊尚充裕）】\n'
  }
  let holidayDue = false
  let justFinishedHoliday = false
  let nearHandoffNaturalFinish = false
  let consecutiveNoToolTurns = 0
  let currentTurnSignals = expRes.turnSignals || []
  let currentNativeThresholds = expRes.nativeThresholds || []
  // 续跑同一历史会话时，以节点已记账水位作为基线，仅增量累加本次新增 Token
  let lastAccountedTokens = Math.max(0, Number(node.pressure_tokens || 0))

  const hasTrigger = (name) =>
    currentTurnSignals.some((s) => s.trigger === name) ||
    currentNativeThresholds.some((t) => t.trigger === name)

  const checkNodeControlAndStatus = async () => {
    const isStopped = typeof orchestrator.isPoolStopped === 'function' ? orchestrator.isPoolStopped() : false
    if (signal?.aborted || isStopped || hasTrigger('NODE_TERMINATED')) {
      terminatedExternally = true
      return false
    }
    const isPaused = typeof orchestrator.isPoolPaused === 'function' ? orchestrator.isPoolPaused() : false
    if (isPaused) {
      pausedByHost = true
      orchestrator.recordEvent?.('explorer_paused_by_host', { nodeId: node.node_id, reason: 'pool_paused' })
      return false
    }
    const controlBridge = orchestrator.bridge || (typeof orchestrator.control === 'function' ? { control: orchestrator.control } : null)
    if (!controlBridge) return true
    try {
      const sample = sampleAgentContextPressure(orchestrator.ctx, expRes.handle?.agent, effWindow)
      const curTokens = Math.max(0, Number(sample?.pressureTokens || 0))
      if (qid && curTokens > lastAccountedTokens) {
        const delta = curTokens - lastAccountedTokens
        lastAccountedTokens = curTokens
        await controlBridge.control('control_plane/record_subproblem_tokens', {
          workspace_root: orchestrator.workspaceRoot,
          question_id: qid,
          delta_tokens: delta,
        }).catch(() => {})
      }

      const syncRes = await syncLivePressureToDb(
        orchestrator.ctx,
        expRes.handle?.agent,
        controlBridge,
        orchestrator.workspaceRoot,
        node.node_id,
        effWindow,
      )
      const rowData = syncRes?.data ?? syncRes ?? {}
      const liveStatus = String(rowData.node_status || '')
      if (liveStatus && !ACTIVE_EXPLORE_STATUSES.has(liveStatus)) {
        terminatedExternally = true
        return false
      }
      if (rowData.human_stop_active) {
        pausedByHost = true
        orchestrator.recordEvent?.('explorer_paused_by_host', { nodeId: node.node_id, reason: 'human_stop_active' })
        return false
      }
      const subState = String(rowData.subproblem_dispatch_state || '')
      if (subState && subState !== 'DISPATCHING') {
        pausedByHost = true
        orchestrator.recordEvent?.('explorer_paused_by_host', { nodeId: node.node_id, reason: `subproblem_${subState}` })
        return false
      }
      const ctrlState = String(rowData.control_state || 'AUTO_RUNNING')
      // B-07：温和退场四前缀（缩编 / 圆桌休眠 / 剪枝 / 归档）一律先走完只读亲笔总结 + HANDOFF_SEAL 封存，
      // 绝不落进下面「普通宿主暂停」分支被当作缩编木乃伊直接丢弃。
      if (ctrlState === 'DRAIN_AFTER_TURN' && isGentleExitReason(rowData.pending_handoff_reason)) {
        waveHibernateReason = String(rowData.pending_handoff_reason)
        finishCurrentTurn = true
        orchestrator.recordEvent?.('explorer_gentle_exit_seal', { nodeId: node.node_id, reason: waveHibernateReason })
        return true
      }
      if (ctrlState === 'PAUSE_DRAINING' || ctrlState === 'HUMAN_ACTIVE') {
        yieldedToHuman = true
        orchestrator.recordEvent?.('explorer_yielded_to_human', { nodeId: node.node_id, controlState: ctrlState })
        return false
      }
      if (ctrlState === 'DRAIN_AFTER_TURN' || ctrlState === 'HIBERNATED') {
        finishCurrentTurn = ctrlState === 'DRAIN_AFTER_TURN'
        pausedByHost = true
        return false
      }
      if (ctrlState === 'EARLY_HANDOFF_READY') {
        earlyHandoffAuthorized = true
        return true
      }
      if (rowData.first_reflection_unlocked) reflectedDone = true
      const syncedTokens = Number(rowData.pressure_tokens ?? curTokens ?? 0)
      const syncedWin = Math.max(1, Number(rowData.effective_context_window || effWindow || 360000))
      latestPressurePct = Math.max(0, syncedTokens / syncedWin)
      holidayDue = reflectedDone && rowData.holiday_completed === false
        && latestPressurePct >= holidayPct
      if (rowData.trigger === 'HANDOFF_SEAL' && !hasTrigger('HANDOFF_SEAL')) {
        currentNativeThresholds.push({ trigger: 'HANDOFF_SEAL', pressurePct: rowData.pressure_pct, sourceHook: 'db_sync' })
      } else if (rowData.trigger === 'REFLECT_37' && !reflectedDone && !hasTrigger('REFLECT_37')) {
        currentNativeThresholds.push({ trigger: 'REFLECT_37', pressurePct: rowData.pressure_pct, sourceHook: 'db_sync' })
      }
    } catch {}
    return true
  }

  try {
    let turnsUsed = 1
    while (!interrupted) {
      const stillActive = await checkNodeControlAndStatus()
      if (!stillActive) break
      if (earlyHandoffAuthorized || waveHibernateReason) break
      // 独立退修短槽：专注按 REVISION_TASK.md 修订验真，正常结束回合或达 85% 即可进入 HANDOFF_SEAL 重投；
      // 严禁把意外的 37%/62% 水位钩子中断误判为“退修完成自然退场”，导致未改完正文即被锁只读早退封存！
      if (isReviseShortSlot) {
        const hitEarlyHook = !hasTrigger('HANDOFF_SEAL') && (hasTrigger('REFLECT_37') || hasTrigger('HOLIDAY_52'))
        if (!hitEarlyHook) break
        currentTurnSignals = currentTurnSignals.filter((s) => s.trigger !== 'REFLECT_37' && s.trigger !== 'HOLIDAY_52')
        currentNativeThresholds = currentNativeThresholds.filter((t) => t.trigger !== 'REFLECT_37' && t.trigger !== 'HOLIDAY_52')
        const contRevise = await orchestrator.continueAliveAgent(
          expSessionId,
          `${formatWaterlineBanner()}【退修短槽免中断续推】你当前为独立退修短槽，不受 37% 反思或 62% 夜科学漫游打断（仅受 85.0% 强制上限保护）。请继续完成 \`REVISION_TASK.md\` 中尚未做完的复验与 \`papers/<slug>/\` 正文过账修订；全部核验无误后再总结修改清单并自然结束回合进入重投。`,
          { signal },
        )
        turnsUsed += 1
        latestBlackbox = contRevise.blackboxSummary || latestBlackbox
        lastTurnEndReason = contRevise.turnEndReason ?? lastTurnEndReason
        currentTurnSignals = contRevise.turnSignals || []
        currentNativeThresholds = contRevise.nativeThresholds || []
        if (contRevise.isAbnormalEnd) {
          interrupted = true
          interruptReason = contRevise.turnEndReason ? JSON.stringify(contRevise.turnEndReason) : 'continued_aborted'
        }
        continue
      }
      if (holidayDue) {
        const holidayReply = await runContextHoliday(orchestrator, node.node_id, expSessionId, holidayPct, signal)
        consecutiveNoToolTurns = 0
        if (holidayReply) {
          justFinishedHoliday = true
          latestBlackbox = holidayReply.blackboxSummary || latestBlackbox
          lastTurnEndReason = holidayReply.turnEndReason ?? lastTurnEndReason
          currentTurnSignals = holidayReply.turnSignals || currentTurnSignals
          currentNativeThresholds = holidayReply.nativeThresholds || currentNativeThresholds
          if (holidayReply.isAbnormalEnd) {
            interrupted = true
            interruptReason = JSON.stringify(holidayReply.turnEndReason)
          }
        }
        continue
      }
      if (hasTrigger('HANDOFF_SEAL')) break

      if (hasTrigger('REFLECT_37') && !reflectedDone) {
        const refRes = await runReflect37SocraticDialogue(orchestrator, node, expSessionId, latestBlackbox, signal)
        if (refRes?.unlocked) reflectedDone = true
        if (!(await checkNodeControlAndStatus())) break
        if (earlyHandoffAuthorized) break
        if (holidayDue) continue

        const diagParts = [
          refRes?.verdict3State ? `- 专家诊断判定：\`${refRes.verdict3State}\`` : '',
          refRes?.diagnosisSummaryMd ? `- 核心诊断意见：${refRes.diagnosisSummaryMd}` : '',
        ].filter(Boolean).join('\n')

        const postReflectPrompt = reflectedDone
          ? `${formatWaterlineBanner()}伴随导师已完成 37% 苏格拉底问诊，并为你解锁 TIER_2（全馆 L2/L3 胶囊与多篇专题综述轻索引）！\n${diagParts ? `${diagParts}\n` : ''}` +
            `请调 get_library_overview(question_id="${qid}") 获取类 GitHub 轻索引目录，再按编号调 get_library_entry 将目标条目独立拷贝至本地可写目录 \`.greatwall_library/<ID>/\` 并用原生 \`read / grep / import\` 按需取用或改造实验；亦可用 pull_lineage(mode="tree"|"readme"|"checkout") 核对本树与双亲已证结论边界，推进 37%–85% 深度攻坚。\n` +
            '校准而非跟风（Calibration, Not Herding）：善用他树已证引理与反例边界，坚守本学派独特理论路线，切勿盲目克隆他派方案。'
          : `${formatWaterlineBanner()}37% 反思对话暂未完成服务端内藏解锁，请先基于当前工作区与外藏继续推进实质研究。`
        const cont = await orchestrator.continueAliveAgent(expSessionId, postReflectPrompt, { signal })
        turnsUsed += 1
        latestBlackbox = cont.blackboxSummary || latestBlackbox
        lastTurnEndReason = cont.turnEndReason ?? lastTurnEndReason
        currentTurnSignals = cont.turnSignals || currentTurnSignals
        currentNativeThresholds = cont.nativeThresholds || currentNativeThresholds
        if (cont.isAbnormalEnd) {
          interrupted = true
          interruptReason = cont.turnEndReason ? JSON.stringify(cont.turnEndReason) : 'continued_aborted'
        }
        continue
      }

      if (Number.isFinite(maxExploreTurns) && turnsUsed >= maxExploreTurns) {
        interrupted = true
        interruptReason = `TURN_LIMIT_WITHOUT_HANDOFF_SEAL:${turnsUsed}`
        break
      }
      let contPrompt = ''
      if (justFinishedHoliday) {
        justFinishedHoliday = false
        contPrompt = `${formatWaterlineBanner()}已结束 62% 夜科学并恢复写码与评测权限。动手落地前，若本代尚未对照全馆最新专题综述 \`[SURVEY-###]\` 或异树 \`CORE L3 / [L2]\` 核对关键前提与已证禁区，建议顺手调一次 \`get_library_overview\` 对拍，避免重复造轮子或撞上他派已确立的硬边界；随后请稳步推进后半段核心验证与收口。`
      } else {
        contPrompt = reflectedDone
          ? `${formatWaterlineBanner()}请继续深化核心验证、补齐边界或推进高档位仪器观测与论文/代码整理（到达交班阶段后宿主会自动切入只读遗嘱回合）。`
          : `${formatWaterlineBanner()}请继续深化推导、构造关键测试或调用科研仪器（到达 37% 后宿主会自动拉起外部专家问诊）。`
      }
      const cont = await orchestrator.continueAliveAgent(expSessionId, contPrompt, { signal })
      turnsUsed += 1
      if (typeof cont.pressurePct === 'number' && Number.isFinite(cont.pressurePct)) {
        latestPressurePct = Math.max(latestPressurePct, cont.pressurePct)
      }
      latestBlackbox = cont.blackboxSummary || latestBlackbox
      lastTurnEndReason = cont.turnEndReason ?? lastTurnEndReason
      currentTurnSignals = cont.turnSignals || currentTurnSignals
      currentNativeThresholds = cont.nativeThresholds || currentNativeThresholds
      if (cont.isAbnormalEnd) {
        interrupted = true
        interruptReason = cont.turnEndReason ? JSON.stringify(cont.turnEndReason) : 'continued_aborted'
        continue
      }
      // v0.4.3-alpha.4 临近交班带防空转安全阀：仅当水位已达 >=82%（完成 96.5%+ 有效窗口）且探索者连续 2 轮零工具纯文本输出，
      // 才和平切入只读遗嘱回合，彻底杜绝 84.x% 干等交班空转，同时绝不放松 0%–81% 的深耕纪律。
      if (cont.turnToolCallCount === 0) {
        consecutiveNoToolTurns += 1
      } else if (typeof cont.turnToolCallCount === 'number' && cont.turnToolCallCount > 0) {
        consecutiveNoToolTurns = 0
      }
      if (reflectedDone && !holidayDue && latestPressurePct >= handoffPct - 0.03 && consecutiveNoToolTurns >= 2) {
        nearHandoffNaturalFinish = true
        orchestrator.recordEvent?.('near_handoff_idle_seal', {
          nodeId: node.node_id,
          pressurePct: Number(latestPressurePct.toFixed(4)),
          consecutiveNoToolTurns,
        })
        break
      }
    }

    // 若在途回合被取消/中断，进入崩溃善后前必须复核一次控制态，避免把人类暂停接管误判为 CRASH_RECOVERY
    if (interrupted && !(terminatedExternally || yieldedToHuman || pausedByHost)) {
      await checkNodeControlAndStatus()
    }
    if (terminatedExternally || yieldedToHuman || pausedByHost) return

    const callControl = typeof orchestrator.control === 'function'
      ? (method, params) => orchestrator.control(method, params)
      : null

    if (!interrupted) {
      if (typeof orchestrator.setSessionReadonly !== 'function') {
        throw new Error('RUNTIME_PORT_CONTRACT_ERROR: 缺少必需的 setSessionReadonly 能力')
      }
      orchestrator.setSessionReadonly(expSessionId, true, 'HANDOFF_SEAL')
      const willPrompt = waveHibernateReason
        ? `【温和退场 · 只读清醒交班】节点被温和退场（${String(waveHibernateReason).slice(0, 72)}）回收，但本代成果绝不作废：请只读列出已完成的客观事实、绑定观测编号、产物路径与一句留给下一代的前沿遗嘱，随后由伴随导师完成 HANDOFF_SEAL 封存。`
        : earlyHandoffAuthorized
        ? '【人类授权提前交班 · 只读文本回合】已锁定只读态，请亲笔总结本代客观成果、已证实死胡同与留给下一代的《科研遗嘱》，写完即退场封存。'
        : isReviseShortSlot
        ? '【退修短槽 · 只读交班摘要】已锁定只读态（严禁改码/写文件），请简洁明确地向伴随导师汇总：(1) 已修订并过账的 `papers/<slug>/` 稿件路径与核心改动；(2) 对照 `REVISION_TASK.md` 逐条审稿意见的闭环状态与绑定正式观测编号；(3) 是否已满足重投盲审条件（或仍有哪条未闭环）。写完即由伴随导师封存并重投盲审。'
        : '【85% HANDOFF_SEAL 清醒交班 · 只读文本回合】已锁定只读态（严禁改码/跑脚本/调写工具），请严格按以下四栏亲笔撰写高品味科研遗嘱：(1) 本代核心洞见、已握钥匙与工件/观测路径；(2) 已证实死胡同与精确适用边界；(3) 下一代唯一最高杠杆主攻建议（Top-1 Main Bet）：必须锚定原始科学目标，显式回答机会成本考题——若下代只有一个班次，为何必须先做此项（尤其当你刚证明高杠杆新机理却尚未验证端到端收益时，必须触发乘胜追击承诺、优先做最小判别/兑现实验），而不是先去查局部失配或收紧次要常数？；(4) 降级备选的局部修补与技术债（明确标注次要，不得喧宾夺主）。'
      try {
        let willTurn = await orchestrator.continueAliveAgent(expSessionId, willPrompt, { signal })
        const gotNew = willTurn.hasNewAssistantReply !== false
        explorerSummaryText = gotNew ? String(willTurn.lastAssistantText || '').trim() : ''
        latestBlackbox = willTurn.blackboxSummary || latestBlackbox
        lastTurnEndReason = willTurn.turnEndReason ?? lastTurnEndReason
        // 双保险：若首拍遗嘱偶发空回复（且绝不拿上一轮历史文本充数），干净补发 1 次
        if (!explorerSummaryText && !signal?.aborted) {
          orchestrator.recordEvent?.('will_turn_empty_retry', { nodeId: node.node_id, gotNew })
          willTurn = await orchestrator.continueAliveAgent(
            expSessionId,
            '上一拍未收到你的文字遗嘱（当前为纯文本只读收官回合，不会触发写工具）。请直接输出四栏科研遗嘱（核心洞见/死胡同与边界/Top-1 主杠杆与机会成本/次要技术债），写完即封存。',
            { signal },
          )
          const retryNew = willTurn.hasNewAssistantReply !== false
          explorerSummaryText = retryNew ? String(willTurn.lastAssistantText || '').trim() : ''
          latestBlackbox = willTurn.blackboxSummary || latestBlackbox
          lastTurnEndReason = willTurn.turnEndReason ?? lastTurnEndReason
        }
      } catch {}
      if (!explorerSummaryText) {
        explorerSummaryText = '（已达交班水位或温和退场，请伴随导师直接依据工作树最新工件与正式观测完成清醒交班封存）'
      }
      if (callControl) {
        await recordPendingHandoff(callControl, {
          workspaceRoot: orchestrator.workspaceRoot,
          nodeId: node.node_id,
          mode: 'HANDOFF_SEAL',
          explorerSummaryMd: explorerSummaryText,
          reason: waveHibernateReason
            || (earlyHandoffAuthorized ? 'EARLY_HANDOFF_AUTHORIZED' : (nearHandoffNaturalFinish ? 'NEAR_HANDOFF_NATURAL_FINISH' : 'HANDOFF_SEAL')),
        })
      }
    } else if (callControl) {
      await recordPendingHandoff(callControl, {
        workspaceRoot: orchestrator.workspaceRoot,
        nodeId: node.node_id,
        mode: 'CRASH_RECOVERY',
        explorerSummaryMd: '',
        reason: interruptReason || 'abnormal_end',
      })
    }
  } finally {
    // 若已让权给人类对话（HUMAN_ACTIVE）或宿主暂停，保留磁盘会话不归档，也不触发崩溃交班
    const keepUnarchived = yieldedToHuman || pausedByHost
    const disposeStatus = yieldedToHuman
      ? 'yielded_to_human'
      : (pausedByHost ? 'paused_by_host' : (terminatedExternally ? 'terminated_external' : (interrupted ? 'interrupted_unclaimed' : 'completed')))
    try {
      if (finishCurrentTurn) await orchestrator.settleSessionJobs(expSessionId, { signal })
    } finally {
      await expRes.dispose(disposeStatus, lastTurnEndReason, { archive: keepUnarchived ? false : undefined })
    }
    if (terminatedExternally) {
      await disposeNodeCompanion(orchestrator, node.node_id, 'terminated_external')
    }
  }

  if (terminatedExternally || yieldedToHuman || pausedByHost) return

  await runHandoffWithCompanion(orchestrator, node, {
    mode: interrupted ? 'CRASH_RECOVERY' : 'HANDOFF_SEAL',
    latestBlackbox,
    explorerSummaryText,
    interruptReason: interrupted ? interruptReason : (waveHibernateReason || interruptReason),
    signal,
  })
}
