/** 客观《馆藏生态地图》（Archive Map）与纯净三书架：在役 CORE L3 典藏架 / L2 跨树反例架 / R### 经典文献架。 */
function gwAsArray(raw) {
  if (Array.isArray(raw)) return raw;
  if (raw && typeof raw === "object") return Object.values(raw);
  return [];
}

function gwParseList(raw) {
  if (Array.isArray(raw)) return raw;
  if (typeof raw !== "string" || !raw.trim()) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function gwArchiveMapsOf(data) {
  const insp = data?.inspector || {};
  const primary = insp.archive_maps_list || insp.archive_maps;
  if (primary) return gwAsArray(primary);
  return gwAsArray(insp.living_surveys_list || insp.living_surveys);
}

function gwEntryTier(entry) {
  return String(entry?.entry_tier || "").toUpperCase() === "SUPERSEDED" ? "SUPERSEDED" : "CORE";
}

function LivingSurveyView({ data }) {
  const insp = data?.inspector || {};
  const maps = gwArchiveMapsOf(data);
  const ledger = gwAsArray(insp.internal_ledger);
  const coreShelf = ledger.filter(
    (e) => String(e?.ledger_type || "").toUpperCase() === "L3_VERIFIED" && gwEntryTier(e) === "CORE"
  );
  const counterShelf = ledger.filter((e) => {
    const lt = String(e?.ledger_type || "").toUpperCase();
    return lt === "L2_FAILURE_RECORD" || lt.startsWith("L2") || Boolean(e?.l2_category);
  });
  const classics = gwAsArray(insp.external_literature_cards);

  const shelfItem = (key, heading, badge, body, muted) =>
    jsxs("div", {
      className: "gw-item",
      children: [
        jsxs("div", {
          className: "gw-row",
          children: [
            jsx("strong", { className: "gw-mono", children: heading }),
            badge ? jsx("span", { className: badge.cls, children: badge.text }) : null
          ]
        }),
        body ? jsx("div", { children: body }) : null,
        muted ? jsx("div", { className: "gw-muted", children: String(muted).slice(0, 220) }) : null
      ]
    }, key);

  return jsxs("div", {
    style: { display: "flex", flexDirection: "column", gap: "9px" },
    children: [
      jsxs("div", {
        className: "gw-card",
        children: [
          jsxs("div", {
            className: "gw-card-hd",
            children: [
              jsx("span", { children: `馆藏生态地图 Archive Map（客观事实地图，共 ${maps.length} 份）` }),
              jsx("span", { className: "gw-muted", children: "只陈述已证事实、边界、反例与缺口" })
            ]
          }),
          maps.length === 0
            ? jsx("div", { className: "gw-muted", children: "尚未发布《馆藏生态地图》；圆桌裁定后综述终稿官将发布 <= 2000 字客观地图。" })
            : maps.map((m) => {
                const mapId = m.map_id || m.survey_id || `${m.question_id || "Q"}-r${m.revision || 1}`;
                const bodyMd = String(m.archive_map_md || "");
                const cited = gwParseList(m.cited_entry_ids_json || m.cited_entry_ids);
                return jsxs("div", {
                  className: "gw-item",
                  children: [
                    jsxs("div", {
                      className: "gw-row",
                      children: [
                        jsx("strong", { className: "gw-mono", children: `${m.question_id || "?"} · r${m.revision || 1}` }),
                        jsxs("div", {
                          className: "gw-actions",
                          children: [
                            jsx("span", { className: "gw-badge gw-b-info", children: m.trigger_reason || "MANUAL" }),
                            jsx("span", { className: "gw-badge", children: `${bodyMd.length} 字` }),
                            cited.length ? jsx("span", { className: "gw-badge gw-b-run", children: `引用 ${cited.length} 条` }) : null
                          ]
                        })
                      ]
                    }),
                    bodyMd
                      ? jsx("pre", { className: "gw-pre", children: bodyMd })
                      : jsx("div", { className: "gw-muted", children: "该地图正文缺失，等待综述终稿官重新发布。" }),
                    jsx("div", { className: "gw-muted", children: `map_id: ${mapId}` })
                  ]
                }, mapId);
              })
        ]
      }),
      jsxs("div", {
        className: "gw-card",
        children: [
          jsx("div", { className: "gw-card-hd", children: `在役 CORE L3 典藏架（${coreShelf.length}）` }),
          coreShelf.length === 0
            ? jsx("div", { className: "gw-muted", children: "尚无在役 CORE L3 典藏（经两阶段独立盲审并 tree_verified 的承重结论）。" })
            : coreShelf.map((e) =>
                shelfItem(
                  e.entry_id,
                  `${e.entry_id} (${e.question_id || "?"}/v${e.verified_spec_revision || 0})`,
                  { cls: "gw-badge gw-b-run", text: "🏆 CORE L3" },
                  e.title,
                  e.exact_verified_scope_md || e.abstract_md
                )
              )
        ]
      }),
      jsxs("div", {
        className: "gw-card",
        children: [
          jsx("div", { className: "gw-card-hd", children: `L2 跨树反例架（${counterShelf.length}）` }),
          counterShelf.length === 0
            ? jsx("div", { className: "gw-muted", children: "尚无跨树失败记录（精确适用条件 + 失败机制的反例边界会沉淀于此）。" })
            : counterShelf.map((e) =>
                shelfItem(
                  e.entry_id,
                  `${e.entry_id} (${e.question_id || "?"})`,
                  { cls: "gw-badge gw-b-warn", text: e.l2_category || "L2 反例" },
                  e.title,
                  e.exact_refuted_scope_md || e.abstract_md
                )
              )
        ]
      }),
      jsxs("div", {
        className: "gw-card",
        children: [
          jsx("div", { className: "gw-card-hd", children: `R### 经典文献架（${classics.length}）` }),
          classics.length === 0
            ? jsx("div", { className: "gw-muted", children: "尚无外藏经典文献卡，Stage 1 对外采编完成后自动呈现。" })
            : classics.map((c) =>
                shelfItem(
                  c.ref_id,
                  `${c.ref_id} (${c.question_id || "ALL"})`,
                  c.read_depth ? { cls: "gw-badge gw-b-info", text: c.read_depth } : null,
                  c.title,
                  c.abstract_md
                )
              )
        ]
      })
    ]
  });
}
