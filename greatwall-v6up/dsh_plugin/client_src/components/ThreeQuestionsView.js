/** GreatWall v0.4 领域总览视图：一屏直答「正在做什么 / 卡在哪里与待拍板卡 / 已证实基线」。 */
/** v0.4 馆藏分层正名：entry_tier（CORE / SUPERSEDED）与 tree_verified 客观徽章。 */
function gwLedgerTier(item) {
  return String(item?.entry_tier || "").toUpperCase() === "SUPERSEDED" ? "SUPERSEDED" : "CORE";
}

function gwLedgerTreeVerified(item) {
  return Boolean(Number(item?.tree_verified || 0));
}

function ThreeQuestionsView({ data, busy, onControl, getUiWorkspace }) {
  const status = data?.status || {};
  const insp = data?.inspector || {};
  const poolState = String(status.poolState || "idle").toLowerCase();
  const isPoolRunning = poolState === "running";
  const isClosed = String(status.stage || "").toUpperCase() === "CLOSED_VERIFIED" || String(status.closureStatus || "").toUpperCase() === "CLOSED_VERIFIED";
  const humanStopActive = Boolean(status.humanStopActive);
  const rawSubs = insp.subproblem_runtime_state || status.subproblemStates || insp.subproblem_states || [];
  const subproblems = Array.isArray(rawSubs) ? rawSubs : Object.values(rawSubs || {});
  const proposals = insp.pending_proposals || [];
  const l3List = (insp.internal_ledger || []).filter((x) => x.ledger_type === "L3_VERIFIED" && Number(x.is_active ?? 1) === 1);
  const coreL3Count = l3List.filter((x) => gwLedgerTier(x) === "CORE").length;
  const autonomyMode = status.autonomyMode || insp.snapshot?.autonomy_mode || "WAVE_CONFIRM";

  const emptyProposalHint = isClosed
    ? "课题已验收结题，全部成果已冻结交付。"
    : (humanStopActive
        ? "已触发人类收工，正在推进 Stage 3 终稿打包与核验。"
        : (isPoolRunning
            ? "当前无待拍板提案，系统正按授权全面托管推进中。"
            : (poolState === "paused"
                ? "当前无待拍板提案；系统处于「等待人类接管」态，点击顶部「全面托管」恢复推进。"
                : `当前无待拍板提案；编排器当前未运行（${typeof readablePoolState === "function" ? readablePoolState(poolState) : poolState}），点击顶部「恢复托管」即可继续推进。`)));

  return jsxs("div", {
    style: { display: "flex", flexDirection: "column", gap: "9px" },
    children: [
      // 1. 正在做什么 + 自主档位与单子题启停
      jsxs("div", {
        className: "gw-card",
        children: [
          jsxs("div", {
            className: "gw-card-hd",
            children: [
              jsx("span", { children: "① 正在做什么（子题运行态）" }),
              jsxs("div", {
                className: "gw-actions",
                children: [
                  jsx("button", {
                    className: autonomyMode === "WAVE_CONFIRM" ? "gw-btn gw-btn-pri" : "gw-btn",
                    disabled: busy,
                    onClick: () => onControl("set_autonomy_mode", { autonomy_mode: autonomyMode === "WAVE_CONFIRM" ? "AUTOPILOT" : "WAVE_CONFIRM" }),
                    children: autonomyMode === "WAVE_CONFIRM" ? "档位: 逐波确认" : "档位: 自主续航"
                  }),
                  jsx("button", {
                    className: "gw-btn gw-btn-pri",
                    disabled: busy,
                    onClick: () => onControl("open_chief", {}),
                    children: "唤起 gw-chief"
                  })
                ]
              })
            ]
          }),
          subproblems.length === 0
            ? jsx("div", { className: "gw-muted", children: "尚未初始化 Parse 0 子题。" })
            : subproblems.map((s) =>
                jsxs("div", {
                  className: "gw-item",
                  children: [
                    jsxs("div", {
                      className: "gw-row",
                      children: [
                        jsxs("strong", { children: [`${s.question_id} · 口径 v${s.active_spec_revision || 0}`] }),
                        jsx("span", {
                          className: !isPoolRunning && s.dispatch_state === "DISPATCHING"
                            ? (poolState === "paused" ? "gw-badge gw-b-warn" : "gw-badge gw-b-info")
                            : stateBadgeClass(s.dispatch_state),
                          title: `${s.dispatch_state} (pool=${poolState})`,
                          children: !isPoolRunning && s.dispatch_state === "DISPATCHING"
                            ? (poolState === "paused" ? "总池已暂停" : "待恢复(未运行)")
                            : (typeof readableDispatchState === "function" ? readableDispatchState(s.dispatch_state) : s.dispatch_state)
                        })
                      ]
                    }),
                    jsxs("div", {
                      className: "gw-row gw-muted",
                      children: [
                        jsx("span", { children: `波次 W${s.completed_waves || 0} · 基线 ${s.baseline_entry_id || "暂无"} · 通关 ${s.solved_entry_id || "未通关"}` }),
                        s.dispatch_state !== "CLOSED" && s.dispatch_state !== "STOPPED_SOLVED"
                          ? jsx("button", {
                              className: "gw-btn",
                              disabled: busy,
                              onClick: () => onControl("set_subproblem_state", {
                                question_id: s.question_id,
                                desired_state: s.desired_state === "PAUSED" ? "ACTIVE" : "PAUSED"
                              }),
                              children: s.desired_state === "PAUSED" ? "恢复该题" : "暂停该题"
                            })
                          : null
                      ]
                    }),
                    s.block_reason_code ? jsx("div", { className: "gw-muted", children: `阻塞原因: ${s.block_reason_code}` }) : null,
                    s.streetlight_warning === "STREETLIGHT_WARNING"
                      ? jsx("div", { className: "gw-muted", children: "连续两篇边缘注记，等待圆桌核对承重进展" })
                      : null
                  ]
                }, s.question_id)
              )
        ]
      }),

      // 2. 卡在哪里与人类待拍板提案卡（双端乐观锁幂等）
      jsxs("div", {
        className: "gw-card",
        children: [
          jsxs("div", {
            className: "gw-card-hd",
            children: [
              jsx("span", { children: `② 卡在哪里与待拍板提案 (${proposals.length})` }),
              proposals.length > 0 ? jsx("span", { className: "gw-badge gw-b-warn", children: "需人类签字" }) : null
            ]
          }),
          proposals.length === 0
            ? jsx("div", { className: "gw-muted", children: emptyProposalHint })
            : proposals.map((p) => {
                const actionLabelMap = {
                  APPROVE_WAVE_VERDICT: "研讨会公报批复",
                  AMEND_RULING_DRAFT: "改题升版裁定",
                  AUTHORIZE_PARTIAL_DELIVERY: "授权部分结题",
                  ADVANCE_EPOCH: "推进新纪元归档",
                };
                const titleZh = actionLabelMap[p.action_type] || p.action_type;
                let waveActions = [];
                let execDiffMd = "";
                try {
                  const parsed = typeof p.payload_json === "string" ? JSON.parse(p.payload_json || "{}") : (p.payload || {});
                  if (Array.isArray(parsed?.actions)) waveActions = parsed.actions;
                  if (parsed?.executive_diff_md) execDiffMd = String(parsed.executive_diff_md);
                } catch {}
                return jsxs("div", {
                  className: "gw-item",
                  children: [
                    jsxs("div", {
                      className: "gw-row",
                      children: [
                        jsx("strong", { children: `${titleZh} · ${p.target_id}` }),
                        jsx("span", { className: "gw-badge gw-b-warn", children: p.proposal_id })
                      ]
                    }),
                    execDiffMd
                      ? jsx("div", { className: "gw-summary", style: { fontWeight: 600, marginTop: "4px" }, children: execDiffMd })
                      : null,
                    waveActions.length > 0
                      ? jsx("ul", {
                          style: { margin: "4px 0 6px 16px", padding: 0 },
                          children: waveActions.map((act, idx) => {
                            const kind = act.type || act.action_type || act.action || "ACTION";
                            const targetTag = act.family_id
                              ? ` · ${act.family_id}${act.slot_quota != null ? `(槽${act.slot_quota})` : ""}`
                              : (act.node_id || act.target_node_id
                                  ? ` · ${act.node_id || act.target_node_id}`
                                  : (act.primary_node_id && act.secondary_node_id
                                      ? ` · ${act.primary_node_id}+${act.secondary_node_id}`
                                      : (act.mode || act.convergence_mode ? ` · ${act.mode || act.convergence_mode}` : "")));
                            const detailTxt = act.synthesis_goal_md || act.seed_goal_md || act.description || act.summary_md || act.reason || act.rationale_md || act.mechanism_signature || "";
                            return jsx("li", {
                              children: `${kind}${targetTag}${detailTxt ? `：${String(detailTxt).slice(0, 120)}` : ""}`
                            }, `${p.proposal_id}-act-${idx}`);
                          })
                        })
                      : null,
                    jsx("div", { className: "gw-muted", children: String(p.rationale_md || "(无说明)").slice(0, 260) }),
                    jsxs("div", {
                      className: "gw-actions",
                      children: [
                        jsx("button", {
                          className: "gw-btn gw-btn-ok",
                          disabled: busy,
                          onClick: () => onControl("approve_proposal", { proposal_id: p.proposal_id, decision: "APPROVE", approved_by_source: "human_ui" }),
                          children: "批准并执行"
                        }),
                        jsx("button", {
                          className: "gw-btn gw-btn-danger",
                          disabled: busy,
                          onClick: () => onControl("approve_proposal", { proposal_id: p.proposal_id, decision: "REJECT", approved_by_source: "human_ui" }),
                          children: "驳回"
                        })
                      ]
                    })
                  ]
                }, p.proposal_id);
              })
        ]
      }),

      // 3. 已证实基线 (L3_VERIFIED)
      jsxs("div", {
        className: "gw-card",
        children: [
          jsxs("div", {
            className: "gw-card-hd",
            children: [
              jsx("span", { children: `③ 已证实知识基线 L3（在役 CORE ${coreL3Count} / 共 ${l3List.length}）` }),
              jsx("span", { className: "gw-muted", children: `全局口径 v${status.latestSpecRevision || 0}` })
            ]
          }),
          l3List.length === 0
            ? jsx("div", { className: "gw-muted", children: "尚无通过两阶段独立盲审的 L3 条目。" })
            : l3List.slice(0, 8).map((item) => {
                let capCount = 0;
                try {
                  const man = typeof item.capsule_manifest_json === "string" ? JSON.parse(item.capsule_manifest_json || "{}") : (item.capsule_manifest || {});
                  if (Array.isArray(man?.files)) capCount = man.files.length;
                } catch {}
                return jsxs("div", {
                  className: "gw-item",
                  children: [
                    jsxs("div", {
                      className: "gw-row",
                      children: [
                        jsx("strong", { className: "gw-mono", children: `${item.entry_id} (${item.question_id}/v${item.verified_spec_revision || 0}${item.author_family_id ? ` · ${item.author_family_id}` : ""})` }),
                        jsxs("div", {
                          className: "gw-actions",
                          children: [
                            item.capsule_dir_abs_path
                              ? jsx("span", { className: "gw-badge gw-b-ok", title: item.capsule_dir_abs_path, children: `胶囊(${capCount || "已固化"})` })
                              : null,
                            jsx("span", {
                              className: stateBadgeClass(gwLedgerTier(item) === "CORE" ? "STOPPED_SOLVED" : "INFO"),
                              title: `entry_tier=${gwLedgerTier(item)} · tree_verified=${gwLedgerTreeVerified(item) ? "1" : "0"}`,
                              children: `🏆 ${gwLedgerTier(item)}${gwLedgerTreeVerified(item) ? " · Tree-Verified" : ""}`
                            })
                          ]
                        })
                      ]
                    }),
                    jsx("div", { children: item.title }),
                    jsx("div", { className: "gw-muted", children: String(item.exact_verified_scope_md || item.abstract_md || "").slice(0, 180) })
                  ]
                }, item.entry_id);
              })
        ]
      })
    ]
  });
}
