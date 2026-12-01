/** GreatWall v0.4 学派演化树与类 GitHub 节点微仓库抽屉（子题 -> 学派 -> 代次 + 人工接管面板）。 */
function formatElapsedLabel(startedAt) {
  if (!startedAt) return "";
  const ms = Date.now() - Date.parse(startedAt);
  if (!Number.isFinite(ms) || ms < 0) return "";
  const sec = Math.floor(ms / 1000);
  if (sec < 60) return `已跑 ${sec}s`;
  const min = Math.floor(sec / 60);
  return `已跑 ${min}m${sec % 60}s`;
}

function readableBranchKind(kind) {
  const k = String(kind || "PURE").toUpperCase();
  if (k === "HUMAN_SEEDED") return "人类种子";
  if (k === "SYNTHESIS") return "双供体合体";
  if (k === "PROTECTED") return "保护支线";
  return "纯血主线";
}

function readableNodeStatus(st) {
  const s = String(st || "").toUpperCase();
  if (s === "EXPLORING") return "攻关中";
  if (s === "ACTIVE_REVISING") return "盲审返工中";
  if (s === "AWAITING_TRIAGE") return "待分诊";
  if (s === "PENDING_REVIEW") return "盲审验真中";
  if (s === "BLOCKED_L4B") return "缺引理挂起";
  if (s === "SEALED") return "已封存";
  if (s === "CLOSED") return "已关闭";
  if (s === "RETIRED") return "已撤编";
  return s || "未知";
}

function gwNodeList(raw) {
  if (Array.isArray(raw)) return raw;
  if (typeof raw !== "string" || !raw.trim()) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function gwRepoSection(title, text, mono) {
  if (!text) return null;
  return jsxs("details", {
    children: [
      jsx("summary", { children: title }),
      mono
        ? jsx("pre", { className: "gw-pre", children: text })
        : jsx("div", { className: "gw-summary", children: text })
    ]
  });
}

function BranchDetailDrawer({ data, busy, onControl, getUiWorkspace }) {
  const [expandedNodes, setExpandedNodes] = React.useState({});
  const [showHistorical, setShowHistorical] = React.useState(false);
  const [feedback, setFeedback] = React.useState("");

  const poolState = String(data?.status?.poolState || "idle").toLowerCase();
  const isPoolRunning = poolState === "running";
  const insp = data?.inspector || {};
  const knownSessions = data?.telemetryState?.sessions || null;
  const nodes = insp.lineage_nodes || [];
  const families = insp.method_families || [];
  const activeSessions = data?.status?.activeSessions || [];
  const runningExplorers = data?.status?.runningExplorers || [];
  const drainingIds = new Set((insp.snapshot?.operator_slot_ledger?.draining || []).map((slot) => slot.node_id));
  const liveByNode = {};
  for (const r of runningExplorers) {
    if (r?.nodeId) liveByNode[r.nodeId] = { nodeId: r.nodeId, sessionId: r.sessionId, startedAt: r.startedAt || null };
  }
  for (const s of activeSessions) {
    if (s?.nodeId && (s.role === "explorer" || s.role === "lineage_companion")) {
      liveByNode[s.nodeId] = { ...(liveByNode[s.nodeId] || {}), ...s };
    }
  }

  const familyMetaMap = {};
  for (const f of families) {
    if (f?.family_id) familyMetaMap[f.family_id] = f;
  }
  const openLeadsByFamily = {};
  for (const lead of insp.tree_frontier_leads || []) {
    if (String(lead.status || "") !== "OPEN") continue;
    const fid = String(lead.family_id || "");
    if (!openLeadsByFamily[fid]) openLeadsByFamily[fid] = [];
    openLeadsByFamily[fid].push(lead);
  }

  const ACTIVE_SET = new Set(["EXPLORING", "ACTIVE_REVISING", "AWAITING_TRIAGE", "PENDING_REVIEW", "BLOCKED_L4B"]);
  const visibleNodes = showHistorical ? nodes : nodes.filter((n) => ACTIVE_SET.has(n.node_status));

  // 按 子题 -> 学派 -> 代次 组织谱系树
  const byQuestion = {};
  for (const n of visibleNodes) {
    const qid = String(n.question_id || "Q1");
    const fid = String(n.family_id || "未归类学派");
    if (!byQuestion[qid]) byQuestion[qid] = {};
    if (!byQuestion[qid][fid]) byQuestion[qid][fid] = [];
    byQuestion[qid][fid].push(n);
  }
  const qKeys = Object.keys(byQuestion).sort();

  const toggleExpand = (nid) => {
    setExpandedNodes((prev) => ({ ...prev, [nid]: !prev[nid] }));
  };

  return jsxs("div", {
    style: { display: "flex", flexDirection: "column", gap: "9px" },
    children: [
      feedback ? jsx("div", { className: "gw-item", style: { borderColor: "rgba(217,119,6,.45)" }, children: feedback }) : null,
      jsxs("div", {
        className: "gw-card",
        children: [
          jsxs("div", {
            className: "gw-card-hd",
            children: [
              jsx("span", { children: `学派演化树 (${visibleNodes.length} / 总计 ${nodes.length} 代)` }),
              jsx("button", {
                className: "gw-btn",
                onClick: () => setShowHistorical((v) => !v),
                children: showHistorical ? "仅看活跃分支" : "展开历史封存代"
              })
            ]
          }),
          qKeys.length === 0
            ? jsx("div", { className: "gw-muted", children: "当前无在研或待处置分支节点。" })
            : qKeys.map((qid) => {
                const famMap = byQuestion[qid];
                const famKeys = Object.keys(famMap).sort();
                return jsxs("div", {
                  className: "gw-tree-q",
                  children: [
                    jsxs("div", {
                      className: "gw-row",
                      children: [
                        jsx("strong", { children: `子题 ${qid}` }),
                        jsx("span", { className: "gw-muted", children: `${famKeys.length} 个方法学派` })
                      ]
                    }),
                    famKeys.map((fid) => {
                      const fNodes = [...famMap[fid]].sort((a, b) => Number(a.generation || 1) - Number(b.generation || 1));
                      const famMeta = familyMetaMap[fid] || {};
                      const famLabel = String(famMeta.mechanism_signature || fid).slice(0, 42);
                      const fLeads = openLeadsByFamily[fid] || [];
                      return jsxs("div", {
                        className: "gw-tree-fam",
                        children: [
                          jsxs("div", {
                            className: "gw-row",
                            children: [
                              jsx("span", { style: { fontWeight: 600 }, children: `├─ ${famLabel}` }),
                              jsx("span", {
                                className: "gw-muted gw-mono",
                                children: `${fid} · 槽${famMeta.in_flight_shovels ?? fNodes.length}/${famMeta.slot_quota ?? 1} · 前沿${fLeads.length} · 保${famMeta.protection_waves_left ?? 0}`
                              })
                            ]
                          }),
                          famMeta.latest_tree_mandate_md
                            ? jsx("div", { className: "gw-muted", style: { marginBottom: "4px" }, children: `树委任状：${String(famMeta.latest_tree_mandate_md).slice(0, 120)}` })
                            : null,
                          fLeads.length > 0
                            ? jsx("div", {
                                className: "gw-muted",
                                style: { marginBottom: "4px" },
                                children: `待挖前沿(${fLeads.length})：${fLeads.slice(0, 2).map((l) => `[${l.lead_kind}] ${String(l.goal_md || "").slice(0, 45)}`).join(" | ")}`
                              })
                            : null,
                          fNodes.map((n) => {
                            const win = Math.max(1, Number(n.effective_context_window || 500000));
                            const pct = Math.min(100, Math.round((Number(n.pressure_tokens || 0) / win) * 100));
                            const ctrlSt = String(n.control_state || "AUTO_RUNNING");
                            const canIntervene = n.node_status === "EXPLORING" || n.node_status === "ACTIVE_REVISING";
                            const expSid = `gw-exp-${n.node_id}`;
                            const compSid = n.companion_session_id || `gw-comp-${n.node_id}`;
                            const liveInfo = liveByNode[n.node_id] || null;
                            const isTrulyRunning = Boolean(liveInfo && ctrlSt === "AUTO_RUNNING" && poolState === "running");
                            const elapsed = isTrulyRunning ? formatElapsedLabel(liveInfo.startedAt) : "";
                            const draining = drainingIds.has(n.node_id);
                            const canResume = canIntervene && ["HUMAN_ACTIVE", "PAUSE_DRAINING", "HIBERNATED"].includes(ctrlSt);
                            const intervene = (mode, extra = {}) => onControl("operator_command", {
                              operation: "node_intervene", node_action: { node_ids: [n.node_id], mode, ...extra },
                            });

                            // 类 GitHub 节点微仓库：客观徽章 + Topics + 一句话 About + 三件套正文 + Packages
                            const aboutMd = String(n.about_md || "").trim();
                            const topics = gwNodeList(n.topics_json || n.topics);
                            const packages = gwNodeList(n.packages_json || n.packages);
                            const spawnGuidanceMd = String(n.spawn_guidance_md || "").trim();
                            const readmeMd = String(n.readme_md || "").trim();
                            const explorerSummaryMd = String(n.explorer_summary_md || "").trim();
                            const verifierReceiptMd = String(n.verifier_receipt_md || "").trim();
                            const treeVerified = Boolean(Number(n.tree_verified || 0));
                            const coreL3Ids = gwNodeList(n.core_l3_entry_ids || n.core_l3_ids);
                            const isExpanded = Boolean(expandedNodes[n.node_id]);

                            const expExists = !knownSessions || Boolean(knownSessions[expSid]) || Boolean(liveInfo);
                            const compExists = !knownSessions || Boolean(knownSessions[compSid]);
                            const badgeStatusKey = isTrulyRunning
                              ? "RUNNING"
                              : (!isPoolRunning && canIntervene && ctrlSt === "AUTO_RUNNING"
                                  ? (poolState === "paused" ? "PAUSED" : "INFO")
                                  : n.node_status);
                            const badgeLabel = isTrulyRunning
                              ? "运行占槽"
                              : (canIntervene && ctrlSt === "AUTO_RUNNING"
                                  ? (isPoolRunning
                                      ? "排队等槽位"
                                      : (poolState === "paused" ? "总池已暂停" : "已停机待续"))
                                  : readableNodeStatus(n.node_status));

                            let obsCount = 0;
                            try {
                              const arr = Array.isArray(n.bound_obs_ids) ? n.bound_obs_ids : JSON.parse(n.bound_obs_ids_json || "[]");
                              obsCount = Array.isArray(arr) ? arr.length : 0;
                            } catch {}

                            return jsxs("div", {
                              className: "gw-tree-node",
                              children: [
                                jsxs("div", {
                                  className: "gw-row",
                                  children: [
                                    jsxs("span", {
                                      style: { fontWeight: 600 },
                                      title: `节点 ID: ${n.node_id}`,
                                      children: [
                                        isTrulyRunning ? jsx("span", { className: "gw-pulse", title: "实时运行中" }) : null,
                                        `第 ${n.generation || 1} 代 · ${readableBranchKind(n.branch_kind)}`,
                                        elapsed ? ` · ${elapsed}` : ""
                                      ]
                                    }),
                                    jsxs("div", {
                                      className: "gw-actions",
                                      children: [
                                        jsx("span", { className: stateBadgeClass(badgeStatusKey), children: badgeLabel }),
                                        draining || (ctrlSt !== "AUTO_RUNNING" && n.node_status !== "RETIRED")
                                          ? jsx("span", { className: stateBadgeClass(draining ? "DRAINING" : ctrlSt), children: draining ? "收尾退场 · 占槽" : readableControlState(ctrlSt) })
                                          : null
                                      ]
                                    })
                                  ]
                                }),
                                jsx("div", {
                                  className: "gw-muted",
                                  title: `内部节点 ID: ${n.node_id}`,
                                  children: `水位 ${pct}% · 收据 ${obsCount} 份${Number(n.is_pruned || 0) ? " · 已剪枝" : ""}${n.active_claim_md ? ` · 占坑: ${String(n.active_claim_md).slice(0, 48)}` : ""}`
                                }),
                                jsx("div", {
                                  className: "gw-bar",
                                  children: jsx("div", { className: "gw-bar-fill", style: { width: `${pct}%` } })
                                }),
                                jsxs("div", {
                                  className: "gw-item",
                                  style: { padding: "6px 7px" },
                                  children: [
                                    jsxs("div", {
                                      className: "gw-row",
                                      children: [
                                        jsx("strong", { children: "📦 节点微仓库" }),
                                        jsxs("div", {
                                          className: "gw-actions",
                                          children: [
                                            coreL3Ids.length
                                              ? jsx("span", { className: "gw-badge gw-b-run", children: `🏆 CORE ${coreL3Ids.slice(0, 2).join(", ")}` })
                                              : null,
                                            treeVerified
                                              ? jsx("span", { className: "gw-badge gw-b-run", children: "✅ Tree-Verified" })
                                              : null,
                                            jsx("span", { className: "gw-badge", children: `${packages.length} packages` })
                                          ]
                                        })
                                      ]
                                    }),
                                    topics.length
                                      ? jsx("div", {
                                          className: "gw-actions",
                                          children: topics.slice(0, 6).map((t) =>
                                            jsx("span", { className: "gw-badge gw-b-info", children: `#${String(t).slice(0, 24)}` }, `${n.node_id}-topic-${t}`)
                                          )
                                        })
                                      : null,
                                    jsx("div", { className: "gw-muted", children: "About" }),
                                    aboutMd
                                      ? jsx("div", { className: "gw-summary", children: aboutMd })
                                      : jsx("div", { className: "gw-muted", children: "该代尚未写入一句话 About（SEALED 时由伴随导师封存）。" }),
                                    packages.length
                                      ? jsx("div", { className: "gw-muted gw-mono", children: `Packages: ${packages.slice(0, 4).join(", ")}${packages.length > 4 ? " …" : ""}` })
                                      : null,
                                    jsx("button", {
                                      className: "gw-link-btn",
                                      onClick: () => toggleExpand(n.node_id),
                                      children: isExpanded ? "收起微仓库正文" : "展开微仓库正文（寄语 / README / 总结 / 回执）"
                                    }),
                                    isExpanded
                                      ? jsxs("div", {
                                          style: { display: "flex", flexDirection: "column", gap: "5px" },
                                          children: [
                                            gwRepoSection(`导师战略寄语（${spawnGuidanceMd.length}/600 字）`, spawnGuidanceMd, false),
                                            gwRepoSection("README.md（动机 → 推导/实测 → 边界死胡同 → 正式观测）", readmeMd, true),
                                            gwRepoSection("探索者总结（本代亲笔）", explorerSummaryMd, false),
                                            gwRepoSection("盲审回执（verifier_receipt_md）", verifierReceiptMd, true),
                                            packages.length
                                              ? jsxs("details", {
                                                  children: [
                                                    jsx("summary", { children: `Packages 资产清单（${packages.length}）` }),
                                                    jsx("ul", {
                                                      style: { margin: "4px 0 4px 16px", padding: 0 },
                                                      children: packages.map((p) =>
                                                        jsx("li", { className: "gw-mono", children: String(p) }, `${n.node_id}-pkg-${p}`)
                                                      )
                                                    })
                                                  ]
                                                })
                                              : null
                                          ]
                                        })
                                      : null
                                  ]
                                }),
                                jsxs("div", {
                                  className: "gw-actions",
                                  children: [
                                    jsx("button", {
                                      className: "gw-btn",
                                      disabled: !expExists,
                                      title: expExists ? `打开 ${expSid}` : "该探索会话尚未创建",
                                      onClick: () => {
                                        setFeedback("");
                                        openNativeSession(getUiWorkspace, expSid, setFeedback);
                                      },
                                      children: "打开探索对话"
                                    }),
                                    jsx("button", {
                                      className: "gw-btn",
                                      disabled: !compExists,
                                      title: compExists ? `打开 ${compSid}` : "该伴随会话尚未创建",
                                      onClick: () => {
                                        setFeedback("");
                                        openNativeSession(getUiWorkspace, compSid, setFeedback);
                                      },
                                      children: "打开伴随对话"
                                    }),
                                    isPoolRunning && canIntervene && ctrlSt === "AUTO_RUNNING"
                                      ? jsx("button", {
                                          className: "gw-btn gw-btn-pri",
                                          disabled: busy,
                                          onClick: () => onControl("pause_node", { node_id: n.node_id, reason: "HUMAN_TAKEOVER_45PCT" }),
                                          children: "暂停接管"
                                        })
                                      : null,
                                    canResume
                                      ? jsx("button", {
                                          className: "gw-btn gw-btn-ok",
                                          disabled: busy,
                                          onClick: () => intervene("resume"),
                                          children: ctrlSt === "HIBERNATED" ? "恢复托管" : "交还托管（SHA 对账）"
                                        })
                                      : null,
                                    canIntervene && ctrlSt === "HUMAN_ACTIVE"
                                      ? jsx("button", {
                                          className: "gw-btn",
                                          disabled: busy,
                                          onClick: () => intervene("early_handoff"),
                                          children: "授权提前交班"
                                        })
                                      : null,
                                    canIntervene && ctrlSt !== "HIBERNATED" && jsx("button", {
                                      className: "gw-btn", disabled: busy, onClick: () => intervene("hibernate"), children: "休眠腾槽",
                                    }),
                                    (canIntervene || n.node_status === "BLOCKED_L4B") && jsx("button", {
                                      className: "gw-btn", disabled: busy, onClick: () => intervene("retire"), children: "撤编归档",
                                    }),
                                    n.node_status === "RETIRED" && jsx("button", {
                                      className: "gw-btn", disabled: busy, onClick: () => intervene("reactivate"), children: "重新激活",
                                    }),
                                  ]
                                })
                              ]
                            }, n.node_id);
                          })
                        ]
                      }, fid);
                    })
                  ]
                }, qid);
              })
        ]
      })
    ]
  });
}
