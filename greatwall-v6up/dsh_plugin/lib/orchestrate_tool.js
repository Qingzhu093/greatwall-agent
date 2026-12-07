/**
 * GreatWall v0.3 极简主控薄入口工具 `greatwall_orchestrate`（裁决 1）。
 *
 * 仅保留 `init / start / status / stop` 4 个薄动作供 CLI Headless 自动化测试与冷启动拉起使用；
 * 日常人机协同、改题、停单题、审批圆桌与 45% 人工接管统一走 `gw_chief` 独立 Preset + 人类显式落签。
 * @module dsh-greatwall-v6up/orchestrate_tool
 */

export const ORCHESTRATE_TOOL_SCHEMA = Object.freeze({
  type: 'object',
  properties: {
    action: {
      type: 'string',
      enum: ['init', 'start', 'status', 'stop'],
      description: 'init=签署 Parse 0 启动契约; start=锁定显式模型并拉起异步事件池; status=只读查询实时全院态势骨架; stop=停止事件池并释放子进程',
    },
    workspace_root: {
      type: 'string',
      description: '科研工作区根目录绝对路径',
    },
    provider: { type: 'string', description: '可选：显式锁定模型提供商 ID' },
    model: { type: 'string', description: '可选：显式锁定模型 ID' },
    effective_context_window: {
      type: 'integer',
      description: '可选：单班岗有效上下文窗口上限（tokens）。留空自动按 min(360000, 模型物理窗口) 计算（受插件配置 maxEffectiveContextWindow 默认 360000 约束）。',
    },
    goal_and_completion_md: { type: 'string', description: 'Parse 0 课题总目标与完成判据（init 时必填）' },
    goal_md: { type: 'string', description: 'goal_and_completion_md 兼容字段' },
    subquestions: { type: 'array', items: { type: 'string' }, description: '必答子题列表，如 ["Q1","Q2"]' },
    required_questions: { type: 'array', items: { type: 'string' }, description: 'subquestions 兼容字段' },
    question_goals_by_id: {
      type: 'object',
      additionalProperties: { type: 'string' },
      description: '可选：各子题独立完成判据映射（如 {"Q1":"...","Q2":"..."}），覆盖总目标并精确注入各子题 question_goal_md',
    },
    question_order: { type: 'array', items: { type: 'string' }, description: '可选：跨题推进顺序' },
    initial_instruments: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          instrument_id: { type: 'string', description: '仪器唯一编号，如 inst_q1' },
          question_id: { type: 'string', description: '所属子题 ID 或 ALL' },
          instrument_role: { type: 'string', description: 'VERDICT / PROBE / ENV' },
          instrument_type: { type: 'string', description: 'instrument_role 兼容别名（VERDICT / PROBE / ENV）' },
          script_rel_path: { type: 'string', description: '可选：工作区已有外部脚本/模拟器相对路径（交由 Stage 1 科研仪器科清洗接入）' },
          description: { type: 'string', description: '仪器锻造/清洗接入需求与自检口径说明（无需在 Parse 0 预先手写封装）' },
        },
        additionalProperties: true,
      },
      description: '可选：交给 Stage 1 科研仪器科的初始仪器锻造或外部工具清洗接入需求清单（无明确需求可传 []）',
    },
    seed_families: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          family_id: { type: 'string', description: '学派唯一编号' },
          question_id: { type: 'string', description: '所属子题 ID' },
          mechanism_signature: { type: 'string', description: '核心方法学派简述' },
          orthogonal_contrast: { type: 'string', description: '可选：与其他学派的正交差异说明' },
          slot_quota: { type: 'integer', description: '可选：该学派树初始并发槽位配额（默认 1）' },
          seed_prompt: { type: 'string', description: '可选：首代开枝蓝图与初始方向' },
        },
        additionalProperties: true,
      },
      description: '强烈建议传入每道子题的 1~3 个初始正交学派树；传 [] 时将由 Stage 2 冷启动研讨会或 gw_chief 补种',
    },
    total_budget: {
      type: 'object',
      properties: {
        max_total_handoffs: { type: 'integer', description: '可选：全院总交班班次上限（整数，留空或 <=0 表示不设限）' },
        max_official_evals: { type: 'integer', description: '可选：全院正式评测次数上限（整数，留空或 <=0 表示不设限）' },
        max_total_tokens: { type: 'integer', description: '可选：全院累计 Token 预算上限（整数，单位 tokens，如 30000000；留空或 <=0 表示不设限）' },
        max_wall_clock_sec: { type: 'integer', description: '可选：全院最长墙钟运行时长上限（整数，单位秒；留空或 <=0 表示不设限）' },
        question_token_budget: { type: 'integer', description: '可选：单道子题默认 Token 停派上限（整数，单位 tokens；留空或 0 表示不设限）' },
        max_waves: { type: 'integer', description: '可选：单道子题最大研讨波次上限（整数；留空或 0 表示不设限）' },
      },
      additionalProperties: true,
      description: '可选：总预算约束。所有子项默认均不设限（留空或传 {} 即不设硬上限）；仅在人类明确要求限额时填写，严禁自行编造数字。',
    },
    min_commitment_window_sec: { type: 'integer', description: '可选：最短投入时间窗（整数，单位秒，默认 0 表示不强锁）' },
    delivery_spec_md: { type: 'string', description: '可选：最终交付规范' },
    shared_inputs_rel_paths: { type: 'array', items: { type: 'string' }, description: '可选：公开输入相对路径' },
    autonomy_mode: { type: 'string', enum: ['AUTOPILOT', 'WAVE_CONFIRM'], description: '可选：自主档位（默认 AUTOPILOT 自动签发研讨会公报适合长期无人值守，也可切为 WAVE_CONFIRM 逐波人工签字）' },
    max_concurrent_workers: { type: 'integer', description: '可选：全局并发探索者普通主线槽位数（init 落库且 start 沿用；默认 6，硬上限 10，不含人类保留槽与退修短槽）' },
    max_active_branches_per_question: { type: 'integer', description: '可选：单道子题的默认正常主线并发上限 M（1–10；未传时若 seed_families 显式指定了 slot_quota 之和，自动至少覆盖该总和，绝不静默截断）' },
    max_active_branches_by_question: {
      type: 'object',
      additionalProperties: { type: 'integer' },
      description: '可选：按子题 ID 分别指定单题正常主线并发上限 M（如 {"Q3": 7}，优先级高于 max_active_branches_per_question）',
    },
    max_revise_per_family: { type: 'integer', description: '可选：每棵活跃学派树并发按需退修短槽上限（0–5，默认 1；独立短槽桶，不挤占主线槽）' },
    human_reserve_slots: { type: 'integer', description: '可选：总预备队保留槽配额（默认 1；独立保留桶，保障人类新开支线或人工介入即时启动）' },
    model_routing_policy: {
      type: 'object',
      additionalProperties: true,
      description: '可选：Parse 0 多模型异构路由策略（enabled / default_strategy [FIXED_BY_ROLE|UNIFORM_RANDOM|WEIGHTED_RANDOM|CONDITIONAL_HETEROGENEOUS|PER_FAMILY_STICKY|ROUND_ROBIN] / model_pool / role_policies / window_safety）。可在运行期通过 chief_operate(set_model_routing) 随时热更新。',
    },
  },
  required: ['action', 'workspace_root'],
})

function buildNextStepGuidance(action, raw = {}) {
  const st = raw.status && typeof raw.status === 'object' ? raw.status : raw
  if (raw.blocked === 'NEED_PARSE0_SIGNATURE') {
    return '尚未签署 Parse 0：请先调用 greatwall_orchestrate(action="init", workspace_root=..., goal_and_completion_md=..., subquestions=...) 落盘后再调用 start。'
  }
  if (raw.blocked) {
    return `启动受阻 (${raw.blocked})：${String(raw.error || st.lastError || '').slice(0, 240)}`
  }
  if (!raw.ok && raw.error) {
    return `操作未成功：${String(raw.error).slice(0, 240)}`
  }
  if (action === 'init') {
    return 'Parse 0 契约已落盘。请立即调用 greatwall_orchestrate(action="start", workspace_root=...) 启动后台科研事件池。'
  }
  if (action === 'start') {
    const warnPrefix = Array.isArray(raw.warnings) && raw.warnings.length > 0
      ? `【环境警告】${raw.warnings.join('；')} `
      : ''
    return `${warnPrefix}后台科研事件池已非阻塞启动。请向人类简报绑定模型与阶段，并提醒后续可在右侧长城面板或「长城 · 科研总控 (gw-chief)」对话中查账、审批提案与暂停接管；启动总控无需死等轮询。`
  }
  if (action === 'stop') {
    return '后台事件池已停止并释放活跃子会话与实例锁。'
  }
  if (st.closureStatus === 'CLOSED_VERIFIED' || st.stage === 'CLOSED_VERIFIED') {
    return '课题已通过终局核签 (CLOSED_VERIFIED)，最终交付物位于工作区 final_delivery/。'
  }
  if (Number(st.pendingProposalsCount || 0) > 0) {
    return `当前有 ${st.pendingProposalsCount} 条待人类拍板提案，请提醒人类在右侧长城面板或 gw-chief 确认。`
  }
  return '后台运行状态已返回；深度溯源或提案决策请通过右侧长城面板或 gw-chief 进行。'
}

/**
 * 面向大模型工具出口的 Inline & Spill 轻量骨架投影：
 * 彻底剔除仅供内部调度与 UI 使用的巨型 `snapshot` 与全量 `telemetry.sessions`，
 * 完整保留每道子题核心状态行（零子题信息丢失），从源头避免触发 DSH 8,192 字符截断。
 * @param {object} rawRes
 */
export function projectOrchestrateResultForAgent(rawRes = {}) {
  const raw = rawRes && typeof rawRes === 'object' ? rawRes : {}
  const action = String(raw.action || '')
  // 兼容两种返回形状：`init/start/stop` 将状态放在 `raw.status`，`status` 动作则将字段平铺在 `raw` 顶层
  const st = raw.status && typeof raw.status === 'object' ? raw.status : raw
  const subList = Array.isArray(st.subproblemStates) ? st.subproblemStates : []

  const compactSubproblems = subList.map((q) => ({
    question_id: String(q?.question_id || ''),
    desired_state: String(q?.desired_state || 'ACTIVE'),
    dispatch_state: String(q?.dispatch_state || 'DISPATCHING'),
    active_spec_revision: Number(q?.active_spec_revision || 0),
    completed_waves: Number(q?.completed_waves || 0),
    spent_tokens: Number(q?.spent_tokens || 0),
    ...(q?.solved_entry_id ? { solved_entry_id: String(q.solved_entry_id) } : {}),
    ...(q?.block_reason_code ? { block_reason_code: String(q.block_reason_code) } : {}),
  }))

  const binding = raw.modelBinding || st.modelBinding || null
  const compactBinding = binding
    ? {
        ok: Boolean(binding.ok),
        provider: binding.provider || null,
        model: binding.model || null,
        ...(st.effectiveContextWindow ? { effectiveContextWindow: Number(st.effectiveContextWindow) } : {}),
      }
    : null

  const out = {
    ok: Boolean(raw.ok),
    action,
    ...(raw.started !== undefined ? { started: Boolean(raw.started) } : {}),
    ...(raw.alreadyRunning !== undefined ? { alreadyRunning: Boolean(raw.alreadyRunning) } : {}),
    ...(raw.resumed !== undefined ? { resumed: Boolean(raw.resumed) } : {}),
    ...(raw.stopped !== undefined ? { stopped: Boolean(raw.stopped) } : {}),
    ...(raw.blocked ? { blocked: String(raw.blocked) } : {}),
    ...(raw.error ? { error: String(raw.error).slice(0, 600) } : {}),
    poolState: st.poolState ?? raw.state ?? null,
    kernelAlive: st.kernelAlive ?? null,
    initialized: st.initialized ?? null,
    stage: st.stage ?? null,
    autonomyMode: st.autonomyMode ?? 'WAVE_CONFIRM',
    closureStatus: st.closureStatus ?? 'OPEN',
    humanStopActive: Boolean(st.humanStopActive),
    latestSpecRevision: Number(st.latestSpecRevision || 0),
    runningExplorersCount: Number(st.runningExplorersCount || 0),
    runningExplorers: Array.isArray(st.runningExplorers)
      ? st.runningExplorers.map((e) => ({ nodeId: e.nodeId, questionId: e.questionId }))
      : [],
    runningGovernanceTasks: Array.isArray(st.runningGovernanceTasks) ? st.runningGovernanceTasks : [],
    pendingReviewsCount: Array.isArray(st.snapshot?.pending_reviews) ? st.snapshot.pending_reviews.length : 0,
    ...(Array.isArray(st.snapshot?.pending_reviews) && st.snapshot.pending_reviews.length > 0
      ? {
          pendingReviews: st.snapshot.pending_reviews.slice(0, 12).map((r) => ({
            reviewId: String(r?.review_id || ''),
            questionId: String(r?.question_id || ''),
            status: String(r?.review_status || ''),
            ...(r?.candidate_tier ? { candidateTier: String(r.candidate_tier) } : {}),
          })),
        }
      : {}),
    ...(Array.isArray(raw.warnings) && raw.warnings.length > 0 ? { warnings: raw.warnings } : {}),
    ...(Array.isArray(st.circuitBrokenItems) && st.circuitBrokenItems.length > 0 ? { circuitBrokenItems: st.circuitBrokenItems } : {}),
    ...(st.stage === 'STAGE1_PARSE0' && st.snapshot
      ? {
          stage1Diagnostics: {
            parse0Signed: Boolean(st.snapshot.parse0_signed),
            stage1WorksChecked: Boolean(st.snapshot.stage1_works_checked),
            missingInitialInstrumentsCount: (st.snapshot.missing_initial_instruments || []).length,
            externalLiteratureCount: Number(st.snapshot.external_literature_count || 0),
          },
        }
      : {}),
    pendingProposalsCount: Number(st.pendingProposalsCount || 0),
    pendingHandoffNodes: Array.isArray(st.pendingHandoffNodes) ? st.pendingHandoffNodes : [],
    closureAllowed: Boolean(st.closureAllowed),
    subproblemStates: compactSubproblems,
    ...(compactBinding ? { modelBinding: compactBinding } : {}),
    ...(st.lastError ? { lastError: String(st.lastError).slice(0, 600) } : {}),
    next_step_guidance: buildNextStepGuidance(action, raw),
  }

  return out
}

export function registerOrchestrateTool(ctx, controlService) {
  if (!ctx?.tools || typeof ctx.tools.register !== 'function') {
    return () => {}
  }
  const dispose = ctx.tools.register({
    name: 'greatwall_orchestrate',
    description:
      'GreatWall v0.4.3 极简编排器冷启动与 Headless 薄入口：仅提供 init / start / status / stop 4 个基础动作；日常科研调度与人机协同请使用右侧长城面板或「长城 · 科研总控 (gw-chief)」。',
    parameters: ORCHESTRATE_TOOL_SCHEMA,
    output: {
      schema: { type: 'object', additionalProperties: true },
      render(_args, value) {
        return [{ type: 'text', text: JSON.stringify(value) }]
      },
    },
    async execute(args, exec) {
      const rawRes = await controlService.execute({
        caller: 'agent_tool',
        action: String(args.action || ''),
        workspaceRoot: String(args.workspace_root || ''),
        payload: args,
        callerAgent: exec?.agent || null,
      })
      return projectOrchestrateResultForAgent(rawRes)
    },
  })
  return typeof dispose === 'function' ? dispose : () => {}
}
