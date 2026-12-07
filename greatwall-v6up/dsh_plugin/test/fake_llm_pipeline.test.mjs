/**
 * 长城 V6-Up (v3.0) L2 零费用假模型全链路沙盘测试（秒级闭环，驱动真实核心组件）：
 *
 * 真实组件：
 * - GreatwallOrchestrator + AgentSessionHost + PairLifecycle + Clock & TurnGap + ReadIsolatedSandbox
 * - GreatwallMcpBridge -> 真实 Python stdio MCP Server -> 真实 SQLite WAL (17表 + 3触发器 + 32窄工具)
 * - 真实 Worktree 目录、公开 inputs/ 挂载、空白盲审沙箱与 final_delivery/ 五件套导出
 *
 * 仅将 LLM 文本/工具调用决策替换为确定性 Scripted Stub，零 API 费用、零网络依赖，按数据库结构化结果强断言！
 */
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

import { GreatwallMcpBridge } from '../lib/mcp_bridge.js'
import { GreatwallOrchestrator } from '../lib/orchestrator.js'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const CORE_PYTHON_ROOT = path.resolve(__dirname, '..', '..', 'core_python')

/**
 * 轻量真实接口 Stub DSH Context：
 * 完整支持 ctx.agents.create / agentCtx.tools.register / agentCtx.on('tools/execute' | 'tools/result' | 'agent/pre-step')
 * / ctx.sessionProjections.snapshot(['contextPressure'])，确保真实沙箱 Guard 与真实实时时钟钩子 100% 生效！
 */
function createScriptedDshContext({ modelWindow = 272_000, onAgentTurn }) {
  const sessions = new Map()
  const pressureBySession = new Map()
  const workingDirBySession = new Map()

  const ctx = {
    sessions,
    workingDirectory: {
      async set(agentOrSession, dir) {
        const id = agentOrSession?.session?.id || agentOrSession?.id
        if (id && dir) workingDirBySession.set(id, dir)
      },
      get(agentOrSession) {
        const id = agentOrSession?.session?.id || agentOrSession?.id
        return (id && workingDirBySession.get(id)) || agentOrSession?.session?.header?.cwd || ''
      },
    },
    llm: {
      async listModels() {
        return [{ provider: 'deepseek-account', id: 'deepseek-flash', model: 'deepseek-flash' }]
      },
      async resolveModelInfo() {
        return { contextWindow: modelWindow, reasoning: { efforts: [{ id: 'low' }, { id: 'medium' }, { id: 'high' }] } }
      },
    },
    sessionProjections: {
      snapshot(session) {
        const p = pressureBySession.get(session?.id) || { projectedTokens: 0, contextWindow: modelWindow }
        return { values: { contextPressure: p } }
      },
    },
    agents: {
      async create(createOpts) {
        const sid = createOpts.sessionId
        const registeredTools = new Map()
        const toolGuards = []
        const hooks = {
          'tools/execute': [],
          'tools/result': [],
          'agent/pre-step': [],
          'system-prompt/assemble': [],
        }
        const messages = []
        const events = []
        let cancelled = false
        let currentIdlePromise = Promise.resolve()

        // 预置最小原生文件读写工具，使真实沙箱 Guard 拦截可实测触发
        const nativeRead = {
          name: 'read',
          execute: async (args) => ({ ok: true, content: fs.readFileSync(args.file_path, 'utf8') }),
        }
        const nativeWrite = {
          name: 'write',
          execute: async (args) => {
            fs.mkdirSync(path.dirname(args.file_path), { recursive: true })
            fs.writeFileSync(args.file_path, String(args.content || ''), 'utf8')
            return { ok: true }
          },
        }
        const nativeShellName = process.platform === 'win32' ? 'pwsh' : 'bash'
        const nativeShell = {
          name: nativeShellName,
          execute: async (args) => ({ ok: true, stdout: `ran:${args.command}` }),
        }
        for (const t of [nativeRead, nativeWrite, nativeShell]) {
          registeredTools.set(t.name, t)
        }

        const session = {
          id: sid,
          header: { cwd: createOpts.meta?.cwd || '' },
          snapshotEvents: () => [...events],
          deriveMessages: () => [...messages],
          append: (type, data) => events.push({ type, data }),
        }
        sessions.set(sid, session)
        pressureBySession.set(sid, { projectedTokens: 0, contextWindow: modelWindow })

        const agent = {
          id: sid,
          options: createOpts.agentOptions || {},
          session,
          cancel(reason) {
            assert.ok(['user', 'parent', 'disposed', 'hook'].includes(reason.kind), 'invalid DSH cancel cause')
            if (reason.kind === 'hook') assert.equal(typeof reason.reason, 'string')
            cancelled = true
            events.push({ type: 'turn/end', data: { reason: { kind: 'aborted', reason } } })
          },
          followup(msg) {
            const promptText = msg?.content?.map((c) => c.text).join('\n') || ''
            messages.push({ role: 'user', content: promptText })
            cancelled = false

            const runTool = async (name, args) => {
              const tool = registeredTools.get(name)
              if (!tool) return { ok: false, error: `TOOL_NOT_REGISTERED:${name}` }
              const execCtx = {
                name,
                arguments: args,
                agent,
                concluded: false,
                concludeTurn() {
                  this.concluded = true
                },
              }
              // 1. 先穿过全部真实 agentCtx.tools.guard(fn)（即真实 installRoleSandboxGuard 双向沙箱）
              for (const gfn of toolGuards) {
                const denial = await gfn({ name, arguments: args })
                if (denial) {
                  return { ok: false, error: typeof denial === 'string' ? denial : JSON.stringify(denial) }
                }
              }
              // 2. 再依次穿过全部真实 tools/execute 中间件
              let idx = 0
              const dispatchExec = async () => {
                if (idx < hooks['tools/execute'].length) {
                  const fn = hooks['tools/execute'][idx++]
                  return fn(execCtx, dispatchExec)
                }
                return tool.execute(args, execCtx)
              }
              let result
              try {
                result = await dispatchExec()
              } catch (err) {
                result = { ok: false, error: String(err?.message || err) }
              }
              for (const fn of hooks['tools/result']) {
                try {
                  await fn({ name, arguments: args, result })
                } catch {}
              }
              return result
            }

            const runPreStep = async () => {
              let idx = 0
              const next = async () => {
                if (idx < hooks['agent/pre-step'].length) {
                  const fn = hooks['agent/pre-step'][idx++]
                  return fn({}, next)
                }
              }
              await next()
            }

            currentIdlePromise = (async () => {
              const api = {
                sessionId: sid,
                cwd: workingDirBySession.get(sid) || createOpts.meta?.cwd || '',
                agentOptions: createOpts.agentOptions || {},
                promptText,
                callTool: runTool,
                triggerPreStep: runPreStep,
                setPressureTokens: (tok) => {
                  pressureBySession.set(sid, { projectedTokens: tok, contextWindow: modelWindow })
                },
                isCancelled: () => cancelled,
              }
              const reply = await onAgentTurn(api)
              if (reply) {
                messages.push({ role: 'assistant', content: String(reply) })
              }
              if (!cancelled) {
                events.push({ type: 'turn/end', data: { reason: { kind: 'stop' } } })
              }
            })()
          },
          whenIdle() {
            return currentIdlePromise
          },
        }

        const agentCtx = {
          tools: {
            presentAs: () => () => {},
            schemas: () => [...registeredTools.values()].map((t) => ({ name: t.name })),
            restrict({ allow, deny } = {}) {
              if (Array.isArray(deny)) {
                for (const d of deny) registeredTools.delete(d)
              }
              if (Array.isArray(allow)) {
                const allowSet = new Set(allow)
                for (const k of [...registeredTools.keys()]) {
                  if (!allowSet.has(k)) registeredTools.delete(k)
                }
              }
            },
            register(def) {
              registeredTools.set(def.name, def)
              return () => registeredTools.delete(def.name)
            },
            guard(fn) {
              toolGuards.push(fn)
              return () => {
                const i = toolGuards.indexOf(fn)
                if (i >= 0) toolGuards.splice(i, 1)
              }
            },
          },
          systemPrompt: {
            section: () => () => {},
            context: () => () => {},
          },
          on(evName, fn) {
            if (hooks[evName]) hooks[evName].push(fn)
            return () => {
              if (!hooks[evName]) return
              const i = hooks[evName].indexOf(fn)
              if (i >= 0) hooks[evName].splice(i, 1)
            }
          },
        }

        if (typeof createOpts.setup === 'function') {
          await createOpts.setup(agentCtx, agent)
        }

        return {
          agent,
          async dispose() {
            sessions.delete(sid)
            pressureBySession.delete(sid)
          },
        }
      },
    },
  }
  return ctx
}

test('L2 剧本 1：零费用假模型全链路沙盘（272k 自适应窗口 + 公开 inputs/ + 双向沙箱 + 盲审终核 -> CLOSED_VERIFIED）', async () => {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'gw_l2_e2e_'))
  const ws = path.join(tmpRoot, 'ws')
  const dataDir = path.join(tmpRoot, 'plugin_data')
  fs.mkdirSync(path.join(ws, 'problem_pack'), { recursive: true })
  fs.writeFileSync(path.join(ws, 'problem_pack', 'problem.md'), '# 2026 测试课题：最小覆盖圆上界证明\n', 'utf8')
  fs.mkdirSync(path.join(ws, '_hidden_calibrations'), { recursive: true })
  fs.writeFileSync(path.join(ws, '_hidden_calibrations', 'secret.json'), '{"secret":true}', 'utf8')

  const bridge = new GreatwallMcpBridge({ corePythonRoot: CORE_PYTHON_ROOT, workspaceRoot: ws, dataDir })
  const auditTrail = {
    worksStage1Called: 0,
    explorerReadonlyWriteBlocked: false,
    explorerHiddenReadBlocked: false,
    verifierDbReadBlocked: false,
    verifierSawPublicInput: false,
    explorerSawPublicInput: false,
    chairSawPublicInputAndDonor: false,
    convergePendingHumanApproval: false,
    companionSessionIds: new Set(),
    boundModelsSeen: new Set(),
  }

  let expStep = 0
  let createdNodeId = ''
  let createdBranchId = ''

  const ctx = createScriptedDshContext({
    modelWindow: 272_000,
    async onAgentTurn(api) {
      auditTrail.boundModelsSeen.add(`${api.agentOptions.provider}/${api.agentOptions.model}`)
      const sid = api.sessionId
      if (process.env.DEBUG_L2) console.error('[L2-1]', sid, api.promptText.slice(0, 60))

      // 1) 工造司：Stage 1 固定统一核查确认
      if (sid.startsWith('gw_works_engineer_')) {
        auditTrail.worksStage1Called += 1
        await api.callTool('get_works_engineering_queue', { question_id: 'ALL' })
        return '已确认无初始仪器需求，Stage 1 核查完成。'
      }

      // 2a) 对外文献采编：Stage 1 建外藏 [R001]
      if (sid.startsWith('gw_external_surveyor_')) {
        const pub = await api.callTool('publish_external_literature_card', {
          outcome: 'CARD_PUBLISHED',
          ref_id: 'R001',
          question_id: 'Q1',
          title: 'Jung 覆盖圆经典定理参考卡',
          abstract_md: '欧氏平面上任意直径为 d 的有限点集，其最小覆盖圆半径不超过 d/sqrt(3)，当且仅当三个支撑点构成正三角形时取等。本卡为外部参考先验。',
          exact_preconditions_md: '欧氏平面有限非空点集',
          formulas_or_operators_md: 'R_min <= d / sqrt(3)',
          read_depth: 'full_text',
          support_scope: 'DIRECT_PROOF_OR_EXACT_MEASUREMENT',
          source_citation: 'Jung (1901)',
        })
        assert.equal(pub.ok, true, JSON.stringify(pub))
        return '外藏卡 R001 已入库。'
      }

      // 2b) 对内综述与终稿官：支持会后全景专题综述 [SURVEY-###] 与 Stage 3 导出五件套
      if (sid.startsWith('gw_library_chronicler_')) {
        if (api.promptText.includes('publish_topic_survey') || api.promptText.includes('专题综述')) {
          const cidMatch = api.promptText.match(/conference_id="([^"]+)"/)
          const pub = await api.callTool('publish_topic_survey', {
            question_id: 'Q1',
            topic_slug: 'global_landscape',
            survey_kind: 'POST_CONFERENCE_SYNTHESIS',
            title: '欧氏平面最小覆盖圆全域机理地形图',
            one_line_summary: '梳理了 Helly 三点归约与 Jung 紧上界定理的已确立底座与成立边界。',
            body_md: '# 全域机理地形图\n\n## 一、已确立定理底座\n本波次已通过独立空白盲审确立核心定理 L3-001（欧氏平面任意直径为 d 的有限点集最小覆盖圆半径不超过 d/sqrt(3)），参考经典外藏 R001，完整覆盖锐角与钝角支撑情形且脚本复核通过，无遗留结构性盲区。',
            cited_entry_ids: ['L3-001', 'R001'],
            conference_id: cidMatch ? cidMatch[1] : null,
            trigger_reason: 'WAVE_ADJUDICATED',
          })
          assert.equal(pub.ok, true, JSON.stringify(pub))
          return '会后全域机理地形图已发布。'
        }
        const l3s = ['L3-001']
        const exp = await api.callTool('export_stage3_final_delivery', {
          delivery_mode: 'FULL',
          formal_paper_md: '# 最小覆盖圆上界完整证明报告\n\n基于经独立空白沙箱实测核验的定理 L3-001，我们在欧氏平面任意有限点集上严格证明了 Jung 上界并附带可复现验证脚本。\n',
          selected_l3_ids_by_question: { Q1: l3s },
          remaining_gaps_by_question: { Q1: '无剩余断点，Q1 已全部闭合。' },
          reproduction_candidate_nodes: [createdNodeId],
        })
        assert.equal(exp.ok, true, JSON.stringify(exp))
        return 'Stage 3 五件套已导出并冻结。'
      }

      // 2c) 研讨会主席：双大区控场（学术区核真 + ADVANCE_TO_PORTFOLIO -> 算力区 CONVERGE_TO_COMMUNIQUE -> ADJUDICATING 签发单篇 FULL_GOAL 收敛公报触发人类硬审批）
      if (sid.startsWith('gw-chair-')) {
        const cidMatch = api.promptText.match(/conference_id="([^"]+)"/)
        const cid = cidMatch ? cidMatch[1] : sid.replace(/^gw-chair-/, '')
        if (api.promptText.includes('CHAIR_MODERATION')) {
          const dos = await api.callTool('get_conference_dossier', { conference_id: cid })
          assert.equal(dos.ok, true, JSON.stringify(dos))
          await api.callTool('read_conference_posts', { conference_id: cid, section: 'ACADEMIC', offset: 0, limit: 6 })
          // 实测：主席专属只读沙箱原生 read inputs/ + pull_lineage(checkout) 核真
          const pl = await api.callTool('pull_lineage', { conference_id: cid, mode: 'checkout', target_node_id: createdNodeId })
          assert.equal(pl.ok, true, JSON.stringify(pl))
          const pubRead = await api.callTool('read', { file_path: path.join(api.cwd, 'inputs', 'problem_pack', 'problem.md') })
          const donorRead = await api.callTool('read', { file_path: path.join(api.cwd, pl.data.mount_dir_rel, 'README.md') })
          if (pubRead?.ok && String(pubRead.content || '').includes('最小覆盖圆') && donorRead?.ok && String(donorRead.content || '').includes('Jung')) {
            auditTrail.chairSawPublicInputAndDonor = true
          }
          const adv = await api.callTool('moderate_conference_round', {
            conference_id: cid,
            decision: 'ADVANCE_TO_PORTFOLIO',
            minutes_md: '学术区核实完毕：L3-001 已严格证明欧氏平面最小覆盖圆 Jung 上界并通过复核脚本，本树正交范式忠实落地且无遗漏边界，切入算力区审议结题。',
          })
          assert.equal(adv.ok, true, JSON.stringify(adv))
          return '学术区收口，切入算力区。'
        }
        if (api.promptText.includes('PORTFOLIO_MODERATION')) {
          await api.callTool('read_conference_posts', { conference_id: cid, section: 'PORTFOLIO', offset: 0, limit: 6 })
          const conv = await api.callTool('moderate_conference_round', {
            conference_id: cid,
            decision: 'CONVERGE_TO_COMMUNIQUE',
            minutes_md: '算力区一致同意：全题已由高质量 FULL_GOAL 典藏 L3-001 严密闭合，且无未决悬赏或高潜待挖工单，进入公报裁决呈人类 PI 终批结题。',
          })
          assert.equal(conv.ok, true, JSON.stringify(conv))
          return '算力区收口，进入公报裁决。'
        }
        if (api.promptText.includes('ADJUDICATING')) {
          const dos = await api.callTool('get_conference_dossier', { conference_id: cid })
          assert.equal(dos.ok, true, JSON.stringify(dos))
          // 实测：主席专属只读沙箱原生 read inputs/ + pull_lineage(checkout) 核真
          const pl = await api.callTool('pull_lineage', { conference_id: cid, mode: 'checkout', target_node_id: createdNodeId })
          assert.equal(pl.ok, true, JSON.stringify(pl))
          const pubRead = await api.callTool('read', { file_path: path.join(api.cwd, 'inputs', 'problem_pack', 'problem.md') })
          const donorRead = await api.callTool('read', { file_path: path.join(api.cwd, pl.data.mount_dir_rel, 'README.md') })
          if (pubRead?.ok && String(pubRead.content || '').includes('最小覆盖圆') && donorRead?.ok && String(donorRead.content || '').includes('Jung')) {
            auditTrail.chairSawPublicInputAndDonor = true
          }
          const verd = await api.callTool('submit_conference_verdict', {
            conference_id: cid,
            rationale_md: 'L3-001 完整闭合 Q1 最小覆盖圆上界证明且已亲手查验微仓库与盲审底座，提请人类批准结题收敛。',
            communique_public_md: '# Wave 1 研讨会公报\n\n经学术区与算力区审议，L3-001 已严密证明 Q1 目标，本公报驳回待决夜科学并提请人类批准满配结题收敛。',
            tree_mandates: { fam_q1_jung: '已完成核心证明与复核，静候人类终批结题。' },
            node_takeaways: { [createdNodeId]: 'Helly 三点归约证明扎实完整。' },
            human_review_notes_md: '请人类 PI 核准 Q1 基于单篇 FULL_GOAL L3-001 结题。',
            actions: [
              { type: 'RESOLVE_HOLIDAY_BETS', node_id: createdNodeId, resolution: 'DISMISSED', reason: '原题已由严谨解析证明完整解决，该经验假设无须再投入新算力。' },
              { type: 'CONVERGE_SUBPROBLEM', mode: 'CONVERGE_FULL_COMPOSITE', summary_md: '由 FULL_GOAL 典藏 L3-001 严格闭合 Q1。', composite_entry_ids: ['L3-001'] },
            ],
          })
          assert.equal(verd.ok, true, JSON.stringify(verd))
          assert.equal(verd.data.status, 'PENDING_HUMAN_APPROVAL', '方案②：AUTOPILOT 下含 CONVERGE_SUBPROBLEM 必须强制挂起待人类批复')
          assert.equal(verd.data.convergence_requires_human_approval, true)
          auditTrail.convergePendingHumanApproval = true
          // 模拟人类 PI 在指挥舱确认批准该收敛公报
          const appRes = await bridge.control('control_plane/approve_control_proposal', {
            workspace_root: ws,
            proposal_id: verd.data.proposal_id,
            decision: 'APPROVE',
            approved_by_source: 'human_ui',
          })
          assert.equal(appRes.ok, true, JSON.stringify(appRes))
          return '公报已签发并经人类 PI 核准生效。'
        }
      }

      // 3) 后勤总管：Stage 1 开枝 / Stage 2 分诊送盲审
      if (sid.startsWith('gw_logistics_coordinator_')) {
        const dash = await api.callTool('get_logistics_dashboard', { question_id: 'ALL' })
        if ((dash?.data?.awaiting_triage || []).length > 0) {
          for (const tn of dash.data.awaiting_triage) {
            const tr = await api.callTool('triage_node', {
              node_id: tn.node_id,
              assigned_family_id: 'fam_q1_jung',
              triage_level: 'LEVEL_1',
              action: 'SUBMIT_BLIND_REVIEW',
              rationale: '解析证明与复核脚本完整齐备，送独立空白沙箱盲审。',
            })
            assert.equal(tr.ok, true, JSON.stringify(tr))
          }
          return '分诊并送盲审完成。'
        }
        await api.callTool('register_method_family', {
          question_id: 'Q1',
          family_id: 'fam_q1_jung',
          mechanism_signature: 'Helly定理+正三角形支撑点极值分析',
          orthogonal_contrast: '对比纯数值网格逼近',
        })
        const fb = await api.callTool('fork_branch', {
          question_id: 'Q1',
          fork_mode: 'orthogonal',
          target_family_id: 'fam_q1_jung',
        })
        assert.equal(fb.ok, true, JSON.stringify(fb))
        createdNodeId = fb.data.node_id
        createdBranchId = fb.data.branch_id
        return '初始学派与分支已建立。'
      }

      // 4) 监察委员会：Stage 1 Parse0 门禁 / Stage 2 心跳 / Stage 3 联合终签
      if (sid.startsWith('gw_supervisory_committee_')) {
        await api.callTool('get_supervisory_audit_snapshot', {})
        if (api.promptText.includes('PARSE0_GATE')) {
          const r = await api.callTool('record_compliance_check', {
            stage: 'PARSE0_GATE',
            status: 'PASSED',
            blocking_questions: [],
            notes: 'Parse 0 全部就绪，放行进入 Stage 2。',
          })
          assert.equal(r.ok, true, JSON.stringify(r))
        } else if (api.promptText.includes('CLOSURE_GATE')) {
          const r = await api.callTool('record_compliance_check', {
            stage: 'CLOSURE_GATE',
            status: 'PASSED',
            blocking_questions: [],
            notes: '盲审终核与哈希匹配校验通过，晋升 CLOSED_VERIFIED。',
          })
          assert.equal(r.ok, true, JSON.stringify(r))
        } else {
          await api.callTool('record_compliance_check', {
            stage: 'STAGE2_HEARTBEAT',
            status: 'PASSED',
            blocking_questions: [],
            notes: 'Stage 2 心跳审计正常。',
          })
        }
        return '监察委记录完成。'
      }

      // 5) 单节点确定性会话 ID 伴随：PRE_SPAWN -> REFLECT_37 -> HANDOFF_70（v0.3.3 自动识别节点并直接交班投稿）
      if (sid.startsWith('gw-comp-') || sid.startsWith('gw_comp_')) {
        auditTrail.companionSessionIds.add(sid)
        if (!createdNodeId) {
          const mNid = sid.match(/^gw-comp-(.+)$/)
          if (mNid) createdNodeId = mNid[1]
        }
        if (!createdBranchId) {
          const mBid = api.promptText.match(/branch_id="([^"]+)"/)
          if (mBid) createdBranchId = mBid[1]
        }
        if (api.promptText.includes('阶段 PRE_SPAWN')) {
          await api.callTool('get_companion_context', { branch_id: createdBranchId, node_id: createdNodeId, mode: 'PRE_SPAWN' })
          const sb = await api.callTool('save_spawn_guidance', {
            branch_id: createdBranchId,
            node_id: createdNodeId,
            focus_guidance_md: '聚焦用 Helly 定理归约至三点支撑情形，严格区分钝角与锐角三角形边界并写出自包含复核脚本与论文胶囊。',
            active_claim_md: '验证欧氏平面有限点集最小覆盖圆 Jung 上界 R <= d/sqrt(3)。',
          })
          assert.equal(sb.ok, true, JSON.stringify(sb))
          return '开局聚焦寄语已落库。'
        }
        if (api.promptText.includes('第 2 拍') || api.promptText.includes('审阅第 1 轮回答') || api.promptText.includes('最终收口解锁')) {
          const unl = await api.callTool('record_reflection_and_unlock_pull', {
            node_id: createdNodeId,
            selected_categories: ['S05_ESCAPING_ATTRACTOR_PSEUDO_WORK'],
            turns: [{ question: '钝角情形是否已覆盖？', answer: '已用直径圆直接覆盖钝角情形，仅锐角需 Jung 上界。' }],
            verdict_3state: 'SUFFICIENT_EVIDENCE',
          })
          assert.equal(unl.ok, true, JSON.stringify(unl))
          return '37% 元反思完成并已解锁内藏。'
        }
        if (api.promptText.includes('阶段 REFLECT_37')) {
          const r37 = await api.callTool('get_companion_context', { branch_id: createdBranchId, node_id: createdNodeId, mode: 'REFLECT_37' })
          assert.equal(r37.ok, true, JSON.stringify(r37))
          assert.equal(r37.state_snapshot.effective_context_window, 272_000, 'Python 与 JS 必须共享 272k 有效窗口')
          return '诊断：请核验锐角三角形支撑边界是否无遗漏（<=300字）？'
        }
        if (api.promptText.includes('阶段 HANDOFF_SEAL')) {
          await api.callTool('get_companion_context', { branch_id: createdBranchId, node_id: createdNodeId, mode: 'HANDOFF_SEAL' })
          const ho = await api.callTool('submit_node_handoff', {
            node_id: createdNodeId,
            branch_id: createdBranchId,
            question_id: 'Q1',
            about_md: '通过 Helly 三点归约与锐钝角分情况分析，确立欧氏平面最小覆盖圆 Jung 紧上界证明与复核脚本。',
            topics: ['helly-theorem', 'jung-bound', 'covering-circle'],
            readme_md: '# 最小覆盖圆 Jung 上界研究手记\n\n利用 Helly 定理将欧氏平面上任意直径为 d 的有限点集最小覆盖圆归约至至多三个支撑点；钝角情形外接圆以最长边为直径得半径 d/2，锐角情形由正弦定理证得 R <= d/sqrt(3)，并附可运行脚本 proof_check.py 复核。论文胶囊已整理至 papers/jung_bound/paper.md 异步送审。',
            evidence_grade: 'ARTIFACT_ONLY',
            obs_ids: [],
            dead_ends: [],
            candidate_rel_path: 'proof_check.py',
            is_empty_crash: false,
            tree_next_action: 'CONCLUDE',
            proposed_frontier_leads: [],
            manuscript_submissions: [{
              title: '欧氏平面最小覆盖圆 Jung 上界定理',
              paper_dir: 'papers/jung_bound',
              declared_citations: ['R001'],
            }],
            holiday_bet_outcome: { outcome: 'UNTESTED', note_md: '本班完成了证明，另一个经验假设留待测试。' },
          })
          assert.equal(ho.ok, true, JSON.stringify(ho))
          return '85% HANDOFF_SEAL 微仓库封存与论文投稿已落库。'
        }
        // 参会态双大区发言（学术区 R1/R2/R3 -> 算力区 P1/P2/P3）
        if (api.promptText.includes('双大区科学共同体研讨会')) {
          const cidMatch = api.promptText.match(/conference_id="([^"]+)"/)
          const rnMatch = api.promptText.match(/round_no=(\d+)/)
          const cid = cidMatch ? cidMatch[1] : ''
          const roundNo = rnMatch ? Number(rnMatch[1]) : 1
          const isPortfolio = api.promptText.includes('算力区（PORTFOLIO）')
          const isFreeRound = !api.promptText.includes('第 1 轮') && !api.promptText.includes('第 2 轮')
          const stmt = await api.callTool('submit_conference_statement', {
            conference_id: cid,
            node_id: createdNodeId,
            round_no: roundNo,
            speech_act: isPortfolio ? 'ENDORSE_AND_OFFER' : (roundNo === 1 ? 'PROPOSE_AND_SELF_AUDIT' : 'CONFIRM_TAKEAWAY'),
            ready_to_converge: isFreeRound,
            statement_md: isPortfolio
              ? `算力区第 ${roundNo} 轮主张：本树已自然挖空休耕且 L3-001 已完整闭合 Q1，建议直接驳回多余夜科学赌注并提请人类 PI 批准满配结题收敛。`
              : `学术区第 ${roundNo} 轮发言：本代严格兑现 Helly+正三角形极值范式，证得 R <= d/sqrt(3) 且复核通过，无隐性前提遗漏。`,
          })
          assert.equal(stmt.ok, true, JSON.stringify(stmt))
          return `已完成研讨会全局 R${roundNo} 发言。`
        }
      }

      // 6) 探索者：验证公开 inputs/ 可读 + _hidden 越界被拦 + 272k 窗口 37% -> 62% -> 85% + 85% 只读禁写
      if (sid.startsWith('gw-exp-') || sid.startsWith('gw_exp_')) {
        if (api.promptText.includes('夜科学绿洲 · 第一拍')) {
          for (const [name, args] of [
            ['write', { file_path: path.join(api.cwd, 'holiday_probe.py'), content: 'x=1' }],
            [process.platform === 'win32' ? 'pwsh' : 'bash', { command: 'echo example' }],
            ['run_isolated_eval', {}],
            ['submit_holiday_bet', {
              node_id: createdNodeId,
              anomaly_or_analogy_md: '过早交表',
              testable_hypothesis_md: '第一拍物理不可交表',
              falsification_experiment_md: '应被拒绝',
            }],
          ]) {
            const blocked = await api.callTool(name, args)
            assert.equal(blocked.ok, false, `夜科学第一拍必须物理阻断 ${name}`)
          }
          return '第一拍脱锚漫游：设想将最小覆盖圆问题对偶为弹簧势能平衡或最远点博弈。'
        }
        if (api.promptText.includes('夜科学绿洲 · 第二拍')) {
          for (const [name, args] of [
            ['write', { file_path: path.join(api.cwd, 'holiday_probe.py'), content: 'x=1' }],
            [process.platform === 'win32' ? 'pwsh' : 'bash', { command: 'echo example' }],
            ['run_isolated_eval', {}],
          ]) {
            const blocked = await api.callTool(name, args)
            assert.match(blocked.error, /夜科学/)
          }
          const bet = await api.callTool('submit_holiday_bet', {
            node_id: createdNodeId,
            anomaly_or_analogy_md: '锐角退化边界的形状变化近似两个极值条件交换主导地位的现象，值得作配对比较。',
            testable_hypothesis_md: '在固定最长边的三角形族上，角度越过直角阈值时最优支撑点数发生改变。',
            falsification_experiment_md: '对直角阈值两侧生成等尺度配对样本，若得到同样的支撑点数即可否定假设。',
          })
          assert.equal(bet.ok, true, JSON.stringify(bet))
          const resumedWrite = await api.callTool('write', { file_path: path.join(api.cwd, 'holiday_probe.py'), content: 'x=1' })
          assert.equal(resumedWrite.ok, true, JSON.stringify(resumedWrite))
          auditTrail.holidayUnlockedInTurn = true
          return '已记录可证伪赌注并恢复工具。'
        }
        if (api.promptText.includes('85% 终局第一拍')) {
          const badW = await api.callTool('write', { file_path: path.join(api.cwd, 'forbidden_edit.py'), content: 'x=1' })
          if (!badW?.ok && String(badW?.error || '').includes('只读态')) {
            auditTrail.explorerReadonlyWriteBlocked = true
          }
          return '终生自省：本代通过 Helly 三点归约看透了锐角与钝角极值支撑结构。'
        }
        if (api.promptText.includes('85% 终局第二拍') || api.promptText.includes('85% HANDOFF_SEAL 清醒交班')) {
          // 实测 85% 只读态尝试写文件被真实沙箱 Guard 拦截！
          const badW = await api.callTool('write', { file_path: path.join(api.cwd, 'forbidden_edit.py'), content: 'x=1' })
          if (!badW?.ok && String(badW?.error || '').includes('只读态')) {
            auditTrail.explorerReadonlyWriteBlocked = true
          }
          return '亲笔传灯遗嘱：proof_check.py 与完整分情况证明已完成，请交伴随导师核验封存入微仓库。'
        }
        if (api.promptText.includes('【37% 苏格拉底专家问诊') || api.promptText.includes('【37% 科研同行研讨') || api.promptText.includes('伴随助手 37% 专家诊断')) {
          return '钝角三角形外接圆直接以最长边为直径，锐角情形正弦定理给出紧上界 d/sqrt(3)。'
        }
        expStep += 1
        if (expStep === 1) {
          // 实测：读工作树内挂载的公开 inputs/problem_pack/problem.md 成功
          const pubRead = await api.callTool('read', { file_path: path.join(api.cwd, 'inputs', 'problem_pack', 'problem.md') })
          if (pubRead?.ok && String(pubRead.content || '').includes('最小覆盖圆')) {
            auditTrail.explorerSawPublicInput = true
          }
          // 实测：越界读 _hidden_calibrations/secret.json 必须被真实双向沙箱拦截！
          const secRead = await api.callTool('read', { file_path: path.join(ws, '_hidden_calibrations', 'secret.json') })
          if (!secRead?.ok && String(secRead?.error || '').includes('SANDBOX_VIOLATION')) {
            auditTrail.explorerHiddenReadBlocked = true
          }
          // 写出候选验证脚本与独立自包含微型论文目录 papers/jung_bound/
          await api.callTool('write', {
            file_path: path.join(api.cwd, 'proof_check.py'),
            content: 'import math\nassert abs(1/math.sqrt(3) - 0.577350269) < 1e-6\nprint("OK")\n',
          })
          await api.callTool('write', {
            file_path: path.join(api.cwd, 'papers', 'jung_bound', 'paper.md'),
            content: '# 欧氏平面最小覆盖圆 Jung 上界定理\n\n## 定理与证明\n由 Helly 定理归约至三支撑点：钝角三角形半径为 d/2，锐角三角形由正弦定理得 R <= d/sqrt(3)。配套复核脚本 `proof_check.py` 已通过。\n',
          })
          // 将上下文推进至 102,000 / 272,000 = 37.5%（触发 REFLECT_37！）
          api.setPressureTokens(102_000)
          await api.triggerPreStep()
          return '已推进至 37.5% (102k/272k)，等待反思。'
        }
        // 先跨过 62% 停码水位，恢复后再进入 85% 清醒交班。
        await api.callTool('get_library_overview', { node_id: createdNodeId, question_id: 'Q1', scope: 'ALL', filter_text: 'Jung' })
        if (expStep === 2) {
          api.setPressureTokens(172_000)
          await api.triggerPreStep()
          return '已跨过 62% 水位。'
        }
        api.setPressureTokens(234_000)
        await api.triggerPreStep()
        return '已推进至 86.0% (234k/272k)，准备 HANDOFF_SEAL 清醒交班。'
      }

      // 7) 颠倒双盲审 Stage 1 编辑部价值初筛（零沙箱）
      if (sid.startsWith('gw_tri_')) {
        const m = api.promptText.match(/rev_\d+/)
        const revId = m ? m[0] : 'rev_001'
        const tr = await api.callTool('get_triage_manuscript_and_peers', { review_id: revId })
        assert.equal(tr.ok, true, JSON.stringify(tr))
        const dec = await api.callTool('submit_stage1_triage_decision', {
          review_id: revId,
          question_id: 'Q1',
          triage_verdict: 'PASS_TO_VERIFY',
          novelty_score: 8,
          significance_score: 8,
          candidate_tier: 'CORE_L3',
          claims_to_verify: [{ claim_id: 'C1', statement_md: '平面直径为 d 的有限点集最小覆盖圆半径不超过 d/sqrt(3)', falsification_check_md: '复核钝角与锐角三角形边界情形并运行 proof_check.py' }],
          triage_rationale_md: '定理直接回答 Q1 核心目标，思路独立清晰，通过 Stage 1 送入空白沙箱红队验真。',
        })
        assert.equal(dec.ok, true, JSON.stringify(dec))
        return 'Stage 1 价值横评通过，送入 Stage 2 盲审沙箱。'
      }

      // 8) 图书馆盲审官 Stage 2 盲化红队验真 与 Stage 3 冻结包一步原子终签
      if (sid.startsWith('gw_ver_') || sid.startsWith('gw_library_verifier_')) {
        if (api.promptText.includes('STAGE3_FINAL_AUDIT:')) {
          const m = api.promptText.match(/STAGE3_FINAL_AUDIT:[a-zA-Z0-9_-]+/)
          const auditRevId = m ? m[0] : ''
          const sb = await api.callTool('get_blind_verify_sandbox', { review_id: auditRevId })
          assert.equal(sb.ok, true, JSON.stringify(sb))
          const sv = await api.callTool('submit_stage2_verify_verdict', {
            review_id: auditRevId,
            verify_verdict: 'VERIFIED_FULL',
            rigor_score: 9,
            ledger_items: [{ claim: 'Stage 3 冻结交付包复现核验', evidence_location_and_quote: 'verified_l3_scopes.json 与复现套件一致', is_verified: true }],
            title: 'Stage 3 终核通过',
            abstract_md: '已对照 verified_l3_scopes.json 核验五件套报告与复现脚本一致，无任何边界夸大。',
          })
          assert.equal(sv.ok, true, JSON.stringify(sv))
          return 'Stage 3 终核已落签 VERIFIED_FULL。'
        }
        const m = api.promptText.match(/rev_\d+/)
        const revId = m ? m[0] : 'rev_001'
        const bm = await api.callTool('get_blind_verify_sandbox', { review_id: revId })
        assert.equal(bm.ok, true, JSON.stringify(bm))
        // 实测：双区盲审沙箱 submission/inputs/problem_pack/problem.md 可只读，reviewer_scratch/ 可写
        const sbRead = await api.callTool('read', { file_path: path.join(bm.data.blind_sandbox_abs_path, 'submission', 'inputs', 'problem_pack', 'problem.md') })
        if (sbRead?.ok && String(sbRead.content || '').includes('最小覆盖圆')) {
          auditTrail.verifierSawPublicInput = true
        }
        await api.callTool('write', { file_path: path.join(bm.data.blind_sandbox_abs_path, 'reviewer_scratch', 'ver_check.py'), content: 'print("VERIFIED")\n' })
        // 实测：盲审官尝试读 greatwall.db 必须被真实沙箱 Guard 拦截！
        const dbAttempt = await api.callTool('read', { file_path: path.join(dataDir, 'greatwall.db') })
        if (!dbAttempt?.ok && String(dbAttempt?.error || '').includes('SANDBOX_VIOLATION')) {
          auditTrail.verifierDbReadBlocked = true
        }
        const s2 = await api.callTool('submit_stage2_verify_verdict', {
          review_id: revId,
          question_id: 'Q1',
          verify_verdict: 'VERIFIED_FULL',
          rigor_score: 9,
          ledger_items: [{ claim: 'Jung 上界成立', evidence_location_and_quote: 'proof_check.py 实跑通过', is_verified: true }],
          l3_entry_kind: 'POS_THEOREM',
          goal_coverage: 'FULL_GOAL',
          is_equivalent_reduction: false,
          title: '欧氏平面最小覆盖圆 Jung 上界定理',
          abstract_md: '经空白盲审沙箱独立核验，证明了欧氏平面上任意直径为 d 的有限点集其最小覆盖圆半径不超过 d/sqrt(3) 且脚本验证通过。',
          exact_verified_scope_md: '欧氏平面 R^2 上所有直径有限的非空有限点集（spec_revision=v0）',
        })
        assert.equal(s2.ok, true, JSON.stringify(s2))
        return '盲审 Stage 2 终判 VERIFIED_FULL 入库 CORE L3。'
      }

      return 'ok'
    },
  })

  try {
    const initRes = await bridge.control('control_plane/init_parse0', {
      workspace_root: ws,
      goal_and_completion_md: '证明平面有限点集最小覆盖圆半径 Jung 上界',
      subquestions: ['Q1'],
      initial_instruments: [],
      seed_families: [{
        question_id: 'Q1',
        family_id: 'fam_q1_jung',
        mechanism_signature: 'Helly定理+正三角形支撑点极值分析',
        orthogonal_contrast: '对比纯数值网格逼近',
        slot_quota: 1,
      }],
    })
    assert.equal(initRes.ok, true)

    const orch = new GreatwallOrchestrator({
      ctx,
      bridge,
      corePythonRoot: CORE_PYTHON_ROOT,
      workspaceRoot: ws,
      dataDir,
      protectedDirs: [dataDir],
      defaultAgentOptions: { provider: 'deepseek-account', model: 'deepseek-flash' },
    })
    // 加速测试心跳轮询，无需空等 250ms
    orch._waitWakeOrTimeout = async () => new Promise((r) => setTimeout(r, 15))
    const ac = new AbortController()
    const timer = setTimeout(() => ac.abort(new Error('L2_TEST_TIMEOUT')), 8000)
    const runRes = await orch.runUntilClosed({ maxConcurrentWorkers: 2, signal: ac.signal }).finally(() => clearTimeout(timer))
    assert.equal(
      runRes.closed,
      true,
      `全链路应推进至 CLOSED_VERIFIED，实得 stage=${runRes.snapshot?.stage}, events=${JSON.stringify(orch.telemetry.state.recentEvents.slice(-8))}`,
    )
    assert.equal(runRes.snapshot.stage, 'CLOSED_VERIFIED')
    assert.equal(runRes.snapshot.closure_state.status, 'CLOSED_VERIFIED')
    assert.equal(runRes.snapshot.stage1_works_checked, true, 'Stage 1 必须完成工造司统一核查')
    assert.ok(
      auditTrail.worksStage1Called === 1 || orch.telemetry.state.recentEvents.some((e) => e.kind === 'stage1_works_fast_checked'),
      'Stage 1 工造司应完成核查（新铸造拉起 1 次或存量就绪零 Token 快检通过）',
    )
    assert.equal(auditTrail.companionSessionIds.size, 1, '单节点伴随 PRE_SPAWN->37%->85%->双大区研讨会必须复用同 1 个 sessionId')
    assert.equal(auditTrail.chairSawPublicInputAndDonor, true, '研讨会主席必须在专属只读沙箱里亲眼读取 inputs/ 与 checkout 微仓库')
    assert.equal(auditTrail.convergePendingHumanApproval, true, 'AUTOPILOT 下单篇 FULL_GOAL 经公报收敛必须强制触发 PENDING_HUMAN_APPROVAL 等人类批复')
    assert.equal(auditTrail.explorerSawPublicInput, true, '探索者必须开箱只读 worktree/inputs/ 公开题面')
    assert.equal(auditTrail.verifierSawPublicInput, true, '盲审官必须开箱只读 blind_sandbox/inputs/ 公开题面')
    assert.equal(auditTrail.explorerHiddenReadBlocked, true, '探索者越界读 _hidden_calibrations 必须被双向沙箱阻断')
    assert.equal(auditTrail.verifierDbReadBlocked, true, '盲审官越界读 greatwall.db 必须被双向沙箱阻断')
    assert.equal(auditTrail.explorerReadonlyWriteBlocked, true, '70% 收官只读态探索者写文件必须被 Guard 阻断')
    assert.equal(auditTrail.holidayUnlockedInTurn, true, '52% 赌注落库后同一回合必须立即恢复写入')
    assert.deepEqual([...auditTrail.boundModelsSeen], ['deepseek-account/deepseek-flash'], '全链路全部子会话必须严格锁死绑定模型')
    assert.ok(fs.existsSync(path.join(ws, 'final_delivery', '01_formal_report.md')), '必须生成 Stage 3 交付报告')
    await orch.disposeAll()
  } finally {
    await bridge.dispose()
    fs.rmSync(tmpRoot, { recursive: true, force: true })
  }
})

test('L2 剧本 2：第五轮全故障回归（缺绑定拒启、无解查新不造伪卡、单待办熔断不连坐健康工单、abortNode 1轮退槽与 rulings 升级）', async () => {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'gw_l2_reg_'))
  const ws = path.join(tmpRoot, 'ws')
  const dataDir = path.join(tmpRoot, 'plugin_data')
  fs.mkdirSync(ws, { recursive: true })
  const bridge = new GreatwallMcpBridge({ corePythonRoot: CORE_PYTHON_ROOT, workspaceRoot: ws, dataDir })

  try {
    // 1. 验证 Orchestrator 彻底移除了 intervene() 且无绑定必拒启 MISSING_MODEL_BINDING
    const unBoundOrch = new GreatwallOrchestrator({
      ctx: {},
      bridge,
      corePythonRoot: CORE_PYTHON_ROOT,
      workspaceRoot: ws,
      dataDir,
    })
    assert.equal(typeof unBoundOrch.intervene, 'undefined', '运行时 steer/intervene 必须彻底移除')
    const blocked = await unBoundOrch.startBackground()
    assert.equal(blocked.started, false)
    assert.equal(blocked.blocked, 'MISSING_MODEL_BINDING')

    // 2. 初始化数据库并手工构造：
    //    - 1 条无解查新单（期望 UNAVAILABLE_REPORT 结案且零伪 [R###] 卡）
    //    - 2 条工造司 OPEN 工单：tkt_stuck（工造司不解决，连续 2 次后应单条熔断）+ tkt_healthy（第 1 次就调 resolve_works_ticket 结案，绝不被连坐！）
    await bridge.control('control_plane/init_parse0', {
      workspace_root: ws,
      goal_and_completion_md: '第五轮全故障回归沙盘',
      subquestions: ['Q1'],
      stage: 'STAGE2_EVOLVE',
    })
    const fb = await bridge.callTool('chief_seed_branch', {
      question_id: 'Q1',
      family_signature: '第五轮回归机理',
      blueprint_md: '第五轮全故障回归沙盘首棵正交树蓝图。',
      orthogonal_contrast: '对照组',
      slot_quota: 3,
    }, { workspaceRoot: ws, role: 'gw_chief', sessionId: 'gw-chief-init', humanMandate: { rpcId: 'rpc_r5_0' } })
    assert.equal(fb.ok, true, JSON.stringify(fb))
    const fidR5 = fb.data.family_id
    const nid = fb.data.node_id
    const bid = fb.data.branch_id

    // 制造 1 条查新请求 + 2 条工造司痛点工单（通过 2 个已完成节点的 handoff 写入）
    const sreq = await bridge.callTool('request_literature_survey', {
      node_id: nid, question_id: 'Q1', topic_query: '不存在的私密数据包', reason: '测无解查新',
    }, { workspaceRoot: ws, role: 'explorer', sessionId: 'exp_init' })
    const reqId = sreq.data.req_id

    const fbA = await bridge.callTool('chief_operate', {
      operation: 'inject_frontier_lead',
      details: { family_id: fidR5, goal_md: '测试工单A探索前沿', spawn_immediately: true },
    }, { workspaceRoot: ws, role: 'gw_chief', sessionId: 'gw-chief-init', humanMandate: { rpcId: 'rpc_r5_a' } })
    const fbB = await bridge.callTool('chief_operate', {
      operation: 'inject_frontier_lead',
      details: { family_id: fidR5, goal_md: '测试工单B探索前沿', spawn_immediately: true },
    }, { workspaceRoot: ws, role: 'gw_chief', sessionId: 'gw-chief-init', humanMandate: { rpcId: 'rpc_r5_b' } })
    const nodeA = fbA.data.spawned_node
    const nodeB = fbB.data.spawned_node
    const hoA = await bridge.callTool('submit_node_handoff', {
      node_id: nodeA.node_id, branch_id: nodeA.branch_id, question_id: 'Q1',
      about_md: '测试节点 A 完成基础实验验证并上报科研仪器科痛点工单。',
      topics: ['regression-a', 'instrument-pain'],
      readme_md: '测试节点 A 研究手记：本代已完成当前子题基础诊断验证、输入边界完整性检查与局部收敛稳定性排查，实测发现现有诊断脚本在高维参数扫描下存在明确性能瓶颈与边界校验盲区，已通过工单上报科研仪器科协助优化修复，等待结案后继续推进后续探索。',
      evidence_grade: 'ARTIFACT_ONLY',
      obs_ids: [], dead_ends: [], is_empty_crash: false, tree_next_action: 'CONCLUDE', tool_pain_point: 'HEALTHY_TICKET_CAN_RESOLVE',
    }, { workspaceRoot: ws, role: 'lineage_companion', sessionId: 'cA' })
    assert.equal(hoA.ok, true, JSON.stringify(hoA))
    const hoB = await bridge.callTool('submit_node_handoff', {
      node_id: nodeB.node_id, branch_id: nodeB.branch_id, question_id: 'Q1',
      about_md: '测试节点 B 记录悬而未决工单以验证单待办独立熔断机制。',
      topics: ['regression-b', 'breaker-check'],
      readme_md: '测试节点 B 研究手记：本代已完成当前实验对照分析与基线复核，系统记录了该路线下的边界条件约束，并在收官时提报一个模拟僵持工单以验证单待办独立熔断机制在多次无进展后能准确隔离故障而不连坐同一队列中的其他健康工单，本节点随之封存。',
      evidence_grade: 'ARTIFACT_ONLY',
      obs_ids: [], dead_ends: [], is_empty_crash: false, tree_next_action: 'CONCLUDE', tool_pain_point: 'STUCK_TICKET_NO_PROGRESS',
    }, { workspaceRoot: ws, role: 'lineage_companion', sessionId: 'cB' })
    assert.equal(hoB.ok, true, JSON.stringify(hoB))

    // 给主节点写开局聚焦寄语使其可直接运行，并故意在探索者跑 1 轮后执行 abortNode
    const brfRes = await bridge.callTool('save_spawn_guidance', {
      branch_id: bid, node_id: nid,
      focus_guidance_md: '聚焦首轮核心机制验证，验证后等待外部控制面测试中止信号并核查 1 轮优雅退槽。',
      active_claim_md: '第五轮全故障回归主节点探索占坑。',
    }, { workspaceRoot: ws, role: 'lineage_companion', sessionId: 'cMain' })
    assert.equal(brfRes.ok, true, JSON.stringify(brfRes))

    let worksRuns = 0
    let worksRunsAfterResume = 0
    let resumedAfterAbort = false
    let surveyorRuns = 0
    let expTurns = 0
    let orchRef = null

    const ctx = createScriptedDshContext({
      modelWindow: 272_000,
      async onAgentTurn(api) {
        const sid = api.sessionId
        if (sid.startsWith('gw_external_surveyor_')) {
          surveyorRuns += 1
          const res = await api.callTool('publish_external_literature_card', {
            outcome: 'UNAVAILABLE_REPORT',
            question_id: 'Q1',
            fulfilled_request_ids: [reqId],
            unavailable_reason_md: '经核实该私密数据包客观不存在，按规约无卡结案为 CLOSED_UNAVAILABLE。',
          })
          assert.equal(res.ok, true, JSON.stringify(res))
          return '已无卡结案'
        }
        if (sid.startsWith('gw_works_engineer_')) {
          worksRuns += 1
          if (resumedAfterAbort) worksRunsAfterResume += 1
          const q = await api.callTool('get_works_engineering_queue', { question_id: 'ALL' })
          for (const t of q.data.engineering_tickets || []) {
            if (t.status === 'OPEN' && String(t.description || t.payload_json || '').includes('HEALTHY_TICKET_CAN_RESOLVE')) {
              await api.callTool('resolve_works_ticket', {
                ticket_id: t.ticket_id,
                resolution: 'RESOLVED',
                resolution_note: '健康工单已正常处理结案。',
              })
            }
            // STUCK_TICKET_NO_PROGRESS 故意不处理，测试连续 2 次后单条熔断停止拉起 works_engineer！
          }
          return '工造司巡检完毕'
        }
        if (sid.startsWith('gw_logistics_coordinator_')) {
          // 故意把 fbA / fbB 置于 BLOCKED_L4B 避免额外派生
          const dash = await api.callTool('get_logistics_dashboard', { question_id: 'ALL' })
          for (const tn of dash.data.awaiting_triage || []) {
            await api.callTool('triage_node', {
              node_id: tn.node_id, assigned_family_id: 'fam_r5', triage_level: 'LEVEL_4B',
              action: 'PAUSE_TO_READY_QUEUE', rationale: '暂挂', reopen_condition: '待定',
            })
          }
          return '后勤分诊完成'
        }
        if (sid.startsWith('gw-exp-') || sid.startsWith('gw_exp_')) {
          expTurns += 1
          if (expTurns === 1 && orchRef) {
            // 探索者刚跑完第 1 轮，控制面执行确定性 pause -> 放补充裁决草稿 -> abortNode -> resume（裁决 4：只读检测草稿、绝不静默升版）！
            await orchRef.pauseBackground()
            fs.mkdirSync(path.join(ws, 'rulings'), { recursive: true })
            fs.writeFileSync(path.join(ws, 'rulings', 'ruling_v1.md'), '# 补充裁决 v1\n请改用新约束。\n', 'utf8')
            await orchRef.abortNode(nid, 'SWITCH_TO_RULING_V1')
            assert.equal(api.isCancelled(), true, 'abortNode 应向 DSH 发送有效取消原因')
            resumedAfterAbort = true
            const resumeRes = await orchRef.resumeBackground()
            assert.equal(resumeRes?.draftNotice?.unapproved_draft_detected, true, 'resume 应只读提示未审批磁盘草稿')
          }
          return '探索者一轮结束'
        }
        return 'ok'
      },
    })

    const orch = new GreatwallOrchestrator({
      ctx,
      bridge,
      corePythonRoot: CORE_PYTHON_ROOT,
      workspaceRoot: ws,
      dataDir,
      protectedDirs: [dataDir],
      defaultAgentOptions: { provider: 'deepseek-account', model: 'deepseek-flash' },
    })
    orchRef = orch
    orch._waitWakeOrTimeout = async () => new Promise((r) => setTimeout(r, 15))

    const ac2 = new AbortController()
    const timer2 = setTimeout(() => ac2.abort(new Error('L2_TEST2_TIMEOUT')), 4000)
    await orch.runUntilClosed({ maxConcurrentWorkers: 2, signal: ac2.signal }).finally(() => clearTimeout(timer2))
    const st = await orch.getControlStatus()

    assert.equal(surveyorRuns, 1, '无解查新单结案后绝不再重复唤醒馆员')
    assert.equal(st.snapshot.external_literature_count, 0, '无解查新严禁造伪 [R###] 卡！')
    assert.equal(st.snapshot.pending_surveys.length, 0, '无解查新单必须离开 PENDING 队列')
    // resumeBackground() 按设计会复位熔断器计数；并发调度下工造司在 resume 前最多跑 2 次熔断，复位后再跑至多 2 次熔断（总计 2..4 次）
    assert.ok(
      worksRunsAfterResume <= 2 && worksRuns >= 2 && worksRuns <= 4,
      `停滞工单在 resume 复位后最多再跑 2 次即应单条熔断止血，实得 worksRuns=${worksRuns}, afterResume=${worksRunsAfterResume}`,
    )
    assert.equal(st.snapshot.open_works_tickets.length, 1, '健康工单已结案，仅剩卡死工单留在 OPEN 且已被单条熔断')
    assert.ok(st.circuitBrokenItems.some((b) => b.key.startsWith('works:ticket:')), '控制面状态必须显式暴露单待办熔断告警')
    assert.equal(expTurns, 1, 'abortNode 后在线探索者必须在下轮前立刻退槽，严禁僵尸续推！')
    assert.equal(st.latestSpecRevision, 0, '裁决 4：未审批的磁盘 rulings 草稿绝不得静默自动升版')

    await orch.disposeAll()
  } finally {
    await bridge.dispose()
    fs.rmSync(tmpRoot, { recursive: true, force: true })
  }
})
