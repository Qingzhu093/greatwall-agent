#!/usr/bin/env node
/**
 * GreatWall Agent v0.4 Level 2 跨范式切片品鉴与提示词零过拟合实验台（run_live_slice.mjs）。
 *
 * 用法：
 *   node tests/replay_v04/run_live_slice.mjs --dry-run
 *     执行 0-Token 跨范式黄金切片装配、研讨会四阶段 Prompt 渲染与角色宪章「零过拟合/零旧包袱」静态审计。
 */
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { WaveConferenceRunner } from '../../dsh_plugin/lib/orchestrator/wave_conference_runner.js'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(__dirname, '../..')

const FORBIDDEN_OVERFIT_TERMS = [
  'BIT_IDENTICAL',
  '30/30',
  '算子嫁接',
  '成本分解',
  '无线电',
  '示向度',
]

const FORBIDDEN_LEGACY_SYMBOLS = [
  'save_lineage_briefing',
  'read_lineage_graph',
  'get_living_survey',
  'HANDOFF_70',
  'column_a_facts_md',
  'column_b_hypothesis_md',
  'publish_tier',
  'ADDENDUM',
  'MARGINAL_NOTE',
  'taboo_clusters',
]

function auditPromptsAndCategories() {
  const agentsDir = path.join(repoRoot, 'core_python', 'agents')
  const agentFiles = fs.readdirSync(agentsDir).filter((f) => f.endsWith('.md'))
  const metaYaml = path.join(repoRoot, 'core_python', 'prompts', 'meta_reflection_categories.yaml')
  const runnerJs = path.join(repoRoot, 'dsh_plugin', 'lib', 'orchestrator', 'wave_conference_runner.js')

  const targets = [
    ...agentFiles.map((f) => path.join(agentsDir, f)),
    metaYaml,
    runnerJs,
  ]

  for (const fp of targets) {
    const content = fs.readFileSync(fp, 'utf8')
    const rel = path.relative(repoRoot, fp)
    for (const term of FORBIDDEN_OVERFIT_TERMS) {
      if (content.includes(term)) {
        throw new Error(`[品味红线违例] ${rel} 包含过拟合或打地鼠术语: ${term}`)
      }
    }
    for (const legacy of FORBIDDEN_LEGACY_SYMBOLS) {
      if (content.includes(legacy)) {
        throw new Error(`[净室红线违例] ${rel} 残留 v0.3 废弃符号: ${legacy}`)
      }
    }
  }
  return { checkedFiles: targets.length }
}

async function verifyConferenceRunnerPrompts() {
  const capturedCalls = []
  const fakePort = {
    async resumeOrSpawnAgent(req) {
      capturedCalls.push(req)
      return { isAbnormalEnd: false }
    },
  }
  const runner = new WaveConferenceRunner(fakePort)
  const mathConf = {
    conference_id: 'wc_q1_math_w1',
    question_id: 'Q1',
    wave_no: 1,
    participant_nodes: [
      { node_id: 'node_q1_flow_g2', branch_id: 'fam_q1_groupflow:tip', family_id: 'fam_q1_groupflow' },
      { node_id: 'node_q1_disc_g2', branch_id: 'fam_q1_discharge:tip', family_id: 'fam_q1_discharge' },
      { node_id: 'node_q1_dual_g1', branch_id: 'fam_q1_cutdual:tip', family_id: 'fam_q1_cutdual' },
    ],
    agenda_json: JSON.stringify({ questions: ['审视群流配对、局部放电与奇割对偶三条正交路线的阻塞同构性。'] }),
    critiques_ledger_json: '[]',
    board_state_json: '{}',
  }

  for (const st of ['ROUND_1_OPEN_POSTS', 'ROUND_2_PEER_REPLIES', 'CHAIR_MODERATION', 'ADJUDICATING']) {
    await runner.advanceConference({ ...mathConf, status: st })
  }
  if (capturedCalls.length !== 8) {
    throw new Error(`预期捕获 8 次参会/主持调度（3 R1 + 3 R2 + 1 Mod + 1 Adj），实测 ${capturedCalls.length}`)
  }
  return { capturedPrompts: capturedCalls.length }
}

async function main() {
  const auditRes = auditPromptsAndCategories()
  const runnerRes = await verifyConferenceRunnerPrompts()

  const tmpWs = fs.mkdtempSync(path.join(os.tmpdir(), 'gw-v04-slice-'))
  try {
    const pyCode = [
      'import json, sys',
      `sys.path.insert(0, ${JSON.stringify(repoRoot)})`,
      'from tests.replay_v04.seed_v04_fixture import seed_dual_paradigm_fixture',
      `res = seed_dual_paradigm_fixture(${JSON.stringify(tmpWs)})`,
      'print(json.dumps(res))',
    ].join('\n')
    const out = execFileSync(process.env.GREATWALL_PYTHON || 'python', ['-c', pyCode], {
      cwd: repoRoot,
      encoding: 'utf8',
    }).trim()
    const seeded = JSON.parse(out)
    console.log(JSON.stringify({
      ok: true,
      mode: process.argv.includes('--live') ? 'live_ready' : 'dry_run_verified',
      promptAudit: auditRes,
      conferenceRunnerCheck: runnerRes,
      seededFixture: seeded,
    }, null, 2))
  } finally {
    fs.rmSync(tmpWs, { recursive: true, force: true })
  }
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
