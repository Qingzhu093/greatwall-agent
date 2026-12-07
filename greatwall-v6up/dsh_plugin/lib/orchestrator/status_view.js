/**
 * 编排器实时控制面只读状态视图构造器（从 orchestrator.js 独立拆出以守住单文件模块化红线）。
 * @module dsh-greatwall-v6up/orchestrator/status_view
 */
export async function buildOrchestratorControlStatus({
  bridge,
  workspaceRoot,
  poolState,
  lastError,
  telemetry,
  slotAllocator,
  modelBinding,
  effectiveContextWindow,
  runningExplorers,
  runningGov,
  itemBreaker,
  liveSessions,
}) {
  let snapData = null
  let kernelAlive = false
  let statusError = lastError || null
  try {
    const res = await bridge.control('control_plane/schedule_snapshot', { workspace_root: workspaceRoot })
    if (res?.ok && res?.data) {
      snapData = res.data
      kernelAlive = true
    } else {
      statusError = String(res?.error || 'schedule_snapshot 返回失败')
    }
  } catch (err) {
    statusError = String(err?.message || err)
  }

  return {
    poolState,
    state: poolState,
    kernelAlive,
    lastError: statusError,
    initialized: snapData ? Boolean(snapData.initialized ?? true) : false,
    stage: snapData?.stage || telemetry.state.stage,
    autonomyMode: snapData?.autonomy_mode || 'WAVE_CONFIRM',
    closureStatus: snapData?.closure_state?.status || 'OPEN',
    humanStopActive: Boolean(snapData?.human_stop_active),
    slotAllocation: slotAllocator.snapshot(),
    modelBinding,
    effectiveContextWindow,
    latestSpecRevision: Number(snapData?.latest_spec_revision || 0),
    runningExplorersCount: runningExplorers.size,
    runningExplorers: [...runningExplorers.values()].map((e) => ({
      nodeId: e.node.node_id,
      questionId: e.node.question_id,
      sessionId: e.sessionId,
      startedAt: e.startedAt || null,
    })),
    runningGovernanceTasks: [...runningGov.keys()],
    circuitBrokenItems: itemBreaker.getBrokenItems(),
    activeSessions: [...liveSessions.entries()].map(([sid, s]) => ({
      sessionId: sid,
      role: s.role,
      questionId: s.questionId,
      nodeId: s.nodeId,
      label: s.uiLabel,
      startedAt: s.startedAt,
    })),
    pendingHandoffNodes: (snapData?.pending_handoff_nodes || []).map((n) => n.node_id),
    pendingProposalsCount: (snapData?.pending_proposals || []).length,
    subproblemStates: Array.isArray(snapData?.subproblem_runtime_state)
      ? snapData.subproblem_runtime_state
      : Object.values(snapData?.subproblem_states || {}),
    closureAllowed: Boolean(snapData?.closure_gate?.closure_allowed),
    snapshot: snapData,
    telemetry: telemetry.getSummary(),
  }
}
