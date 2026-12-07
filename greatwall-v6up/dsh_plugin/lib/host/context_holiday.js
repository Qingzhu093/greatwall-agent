/**
 * 62% 双拍脱锚夜科学绿洲驱动器（v0.4.3-alpha.7）：
 * - Turn 1（`HOLIDAY_BUFFER`）：纯只读放空与脱锚漫游，物理不挂载 `submit_holiday_bet`，彻底消除“为了交表敷衍应付”的冲动；
 * - Turn 2（`HOLIDAY_52`）：动态挂载 `submit_holiday_bet`，完成“夜科学 → 日科学”的单机制翻译与赌注结晶。
 */
export async function runContextHoliday(port, nodeId, sessionId, threshold, signal) {
  const identity = { workspace_root: port.workspaceRoot, node_id: nodeId }
  port.setSessionReadonly(sessionId, true, 'HOLIDAY_BUFFER')
  try {
    const start = await port.control('control_plane/begin_context_holiday', { ...identity, threshold }, { signal })
    if (!start.ok) throw new Error(start.error)
    if (start.data.holiday_completed) return null
    let lastReply = null
    const pctLabel = `${Math.round((Number(threshold) || 0.62) * 100)}%`
    for (let turn = start.data.turns_completed + 1; turn <= 2; turn++) {
      if (turn === 1) {
        // 第一拍物理锁在 HOLIDAY_BUFFER：不挂载 submit_holiday_bet
        port.setSessionReadonly(sessionId, true, 'HOLIDAY_BUFFER')
      } else {
        // 第二拍动态切至 HOLIDAY_52：自动解锁 submit_holiday_bet
        port.setSessionReadonly(sessionId, true, 'HOLIDAY_52')
      }
      const prompt = turn === 1
        ? [
            `【${pctLabel} 夜科学绿洲 · 第一拍：彻底放空与脱锚漫游（无工具纯思考回合）】`,
            '你现在进入了一段与日常实验彻底隔开的“夜科学绿洲”。本阶段暂停写码、终端、评测，也暂不提交任何表单或工具——此刻没有任何分数压力、没有严谨性审查，也没有收官催促。所有半成品念头和听起来荒诞的猜想在这里都绝对安全。',
            '',
            '请先做一个刻意的“脱锚动作”：**暂时忘掉工作台里的脚本文件名、变量名、参数常数以及最近那几张误差表格**。把你眼前卡住的科研困境剥离到最干净的抽象骨架，像给一位外行朋友讲故事或做跨学科类比那样重新看待它。',
            '',
            '### 本次夜科学启发卡',
            start.data.prompt,
            '',
            '### 第一拍漫游指引（只发散，不评判）',
            '顺着上面的启发卡，用“是的，而且……”（Yes, and...）的即兴心态，自由放出 **2–3 个互相不同、甚至听起来有些大胆荒诞的新设想、隐喻或异学科机制移植**。本回合请刻意悬置你平时挑刺挑错的“日科学批判大脑”，别急着证明它们行不行、也别急着把它们拉回当前正在修的代码——先让念头自由长出来。',
          ].join('\n')
        : [
            '【夜科学绿洲 · 第二拍：机制翻译与赌注结晶（已解锁 `submit_holiday_bet`）】',
            '现在请回头欣赏你在第一拍放出来的那几个野想法，像把梦境翻译成实验草图一样，完成一次干净的“夜科学 → 日科学”翻译：',
            '1. 从中挑出 **1 个最违背当前群体默认前提、也最让你自己觉得“如果成立就太有意思了”的核心设想**（宁可只移植一个干净锋利的底层机制，绝不把五六个技巧硬拼成缝合怪）；',
            '2. 调用 `submit_holiday_bet(anomaly_or_analogy_md, testable_hypothesis_md, falsification_experiment_md)`，清晰写下它的跨界类比或反常源头、精确的可检验科学猜想，以及一个廉价透明的最小检验思路；',
            '3. **请彻底放松心态**：这个夜科学赌注完全可以是留给下一代或跨学派研讨会的独立火种（不一定非要塞进本代收尾），哪怕未来被证伪也是高价值的探索资产。提交完成后将自动收起该工具，恢复正常研究权限。',
          ].join('\n')
      lastReply = await port.continueAliveAgent(sessionId, prompt, { signal })
      if (lastReply.isAbnormalEnd) return lastReply
      const progress = await port.control(
        'control_plane/advance_context_holiday', { ...identity, completed_turn: turn }, { signal },
      )
      if (!progress.ok) throw new Error(progress.error)
      if (progress.data.holiday_completed) break
    }
    return lastReply
  } finally {
    port.setSessionReadonly(sessionId, false)
  }
}
