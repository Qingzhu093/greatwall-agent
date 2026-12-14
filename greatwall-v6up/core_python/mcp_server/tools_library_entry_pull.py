"""GreatWall v0.4.3-alpha.2 图书馆单点多角色差异化 Pull 检出（有沙箱 Clone 落盘 / 无沙箱无损分页文本）。"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from .control_plane.lineage_repo_view import stage_conference_sandbox
from .control_plane.paper_capsule import (
    materialize_library_entry_to_sandbox,
    mount_capsule_to_worktree,
    read_capsule_attachment,
    trim_summary_to_bytes,
)
from .control_plane.tree_frontier import resolve_library_access_tier
from .db_schema import (
    ALLOWED_LIBRARY_DETAIL_LEVELS,
    ERR_AUTH,
    ERR_INVALID_INPUT,
    ERR_LOCKED,
    ERR_NOT_FOUND,
    FailClosedError,
    resolve_storage_paths,
    rw_immediate_tx,
)
from .mcp_core_helpers import (
    build_tool_receipt,
    enforce_role_tool_permission,
    record_fact_edge,
)

_SUMMARY_MAX_BYTES = 3600
_FULL_ENTRY_MAX_BYTES = 38000


def _clip_utf8_head_tail(text: str, max_bytes: int, *, notice: str) -> tuple[str, bool]:
    """按 UTF-8 字节预算做头尾保真裁剪（75% 开头 + 25% 结尾），防止超大条目触发宿主 50 KB Spill。"""
    raw = str(text or "")
    enc = raw.encode("utf-8")
    if len(enc) <= max_bytes:
        return raw, False
    notice_bytes = notice.encode("utf-8")
    avail = max(512, max_bytes - len(notice_bytes))
    head_budget = int(avail * 0.75)
    tail_budget = max(128, avail - head_budget)
    head_str = enc[:head_budget].decode("utf-8", errors="ignore").rstrip()
    tail_str = enc[-tail_budget:].decode("utf-8", errors="ignore").lstrip()
    return f"{head_str}{notice}{tail_str}", True


def _fetch_node_if_needed(conn: sqlite3.Connection, caller_role: str, node_id: str) -> sqlite3.Row | None:
    nid = str(node_id or "").strip()
    if not nid:
        if caller_role in ("conference_chair", "library_verifier"):
            return None
        raise FailClosedError(ERR_INVALID_INPUT, f"角色 {caller_role!r} 调用此工具必须提供有效 node_id")
    node = conn.execute("SELECT * FROM lineage_nodes WHERE node_id = ?", (nid,)).fetchone()
    if node is None:
        if caller_role == "conference_chair":
            return None
        raise FailClosedError(ERR_NOT_FOUND, f"节点 {nid!r} 不存在")
    return node


def _trim_to_bytes(payload: dict[str, Any], limit: int, *, shrink_key: str) -> tuple[dict[str, Any], int]:
    return trim_summary_to_bytes(payload, limit, shrink_key=shrink_key)


def _is_library_entry_token(eid: str) -> bool:
    u = str(eid or "").strip().upper()
    return u.startswith(("L3-", "L2-", "R", "SURVEY-")) and not u.startswith("REV_")


def _resolve_entry_relations(
    conn: sqlite3.Connection,
    entry_id: str,
    *,
    blind_sanitized: bool = False,
) -> dict[str, list[str]]:
    """类 GitHub 1-hop 反向引用与取代关系摘要（供 get_library_entry 原生附带，零额外查询工具）。"""
    aid = str(entry_id or "").strip()
    if not aid:
        return {"cites": [], "cited_by": [], "supersedes": [], "superseded_by": []}
    cites: set[str] = set()
    cited_by: set[str] = set()
    supersedes: set[str] = set()
    superseded_by: set[str] = set()

    for r in conn.execute(
        "SELECT source_id, target_id, edge_type FROM epistemic_edges WHERE edge_track = 'CLAIM_DECLARED' AND (source_id = ? OR target_id = ?)",
        (aid, aid),
    ).fetchall():
        src = str(r["source_id"] or "").strip()
        dst = str(r["target_id"] or "").strip()
        et = str(r["edge_type"] or "").upper()
        if src == aid and dst and dst != aid:
            if blind_sanitized and not _is_library_entry_token(dst):
                continue
            if et == "SUPERSEDES":
                supersedes.add(dst)
            else:
                cites.add(dst)
        elif dst == aid and src and src != aid:
            if blind_sanitized and not _is_library_entry_token(src):
                continue
            if et == "SUPERSEDES":
                superseded_by.add(src)
            else:
                cited_by.add(src)

    for cr in conn.execute(
        "SELECT entry_id, superseded_by_entry_id, supersedes_ids_json, cited_entries_json FROM internal_research_ledger WHERE entry_id = ? OR superseded_by_entry_id = ?",
        (aid, aid),
    ).fetchall():
        eid = str(cr["entry_id"] or "").strip()
        sup_by = str(cr["superseded_by_entry_id"] or "").strip()
        if eid == aid:
            if sup_by and sup_by != aid:
                superseded_by.add(sup_by)
            for raw_json, bucket in ((cr["supersedes_ids_json"], supersedes), (cr["cited_entries_json"], cites)):
                try:
                    for x in json.loads(raw_json or "[]"):
                        xs = str(x or "").strip()
                        if xs and xs != aid and (not blind_sanitized or _is_library_entry_token(xs)):
                            bucket.add(xs)
                except Exception:
                    pass
        elif sup_by == aid and eid:
            supersedes.add(eid)

    return {
        "cites": sorted(cites)[:20],
        "cited_by": sorted(cited_by)[:20],
        "supersedes": sorted(supersedes)[:12],
        "superseded_by": sorted(superseded_by)[:12],
    }


def _capsule_file_list(capsule_manifest: dict[str, Any], limit: int = 24) -> list[str]:
    files = capsule_manifest.get("files") if isinstance(capsule_manifest, dict) else None
    if not isinstance(files, list):
        return []
    return [str(f.get("rel_path") or "") for f in files if isinstance(f, dict)][:limit]


def _slice_lossless_text(text: str, *, offset: int = 0, limit: int = 24000, max_bytes: int = 34000) -> dict[str, Any]:
    """无损分页切片：按字符偏移与 UTF-8 字节硬上限切片，绝不丢弃中间段落。"""
    raw = str(text or "")
    total = len(raw)
    eff_off = max(0, min(total, int(offset or 0)))
    eff_lim = max(1000, min(32000, int(limit or 24000)))
    chunk = raw[eff_off : eff_off + eff_lim]
    while len(chunk.encode("utf-8")) > max_bytes and len(chunk) > 500:
        chunk = chunk[: int(len(chunk) * 0.85)]
    next_off = eff_off + len(chunk)
    return {
        "text": chunk,
        "offset": eff_off,
        "returned_chars": len(chunk),
        "total_chars": total,
        "has_more": next_off < total,
        "next_offset": next_off if next_off < total else None,
    }


def _resolve_pull_sandbox_dir(
    *,
    caller_role: str,
    node: sqlite3.Row | None,
    review_id: str,
    access_tier: str,
    workspace_root: str,
    conference_id: str = "",
    conn: sqlite3.Connection | None = None,
) -> tuple[str | None, bool]:
    """按角色物理沙箱形态解析 Pull 检出目标目录及只读标志 `(sandbox_dir, force_readonly)`。

    - explorer（探索期可写 / 参会只读 Fork TIER_CONF 为只读核真副本）
    - 配对期 lineage_companion: 原工作树（可写副本）
    - conference_chair: `conference_sandboxes/<conf_id>`（只读核真副本）
    - library_verifier (Stage 2 盲审): `blind_sandboxes/blind_sandbox_<rev>`（双盲脱敏只读副本）
    - 无沙箱角色（如 Stage 1 初筛）: `(None, False)`（回退无损分页纯文本视图）
    """
    role = str(caller_role or "").strip()
    if role == "explorer" and node is not None:
        wt = str(node["worktree_abs_path"] or "").strip()
        return (wt, access_tier == "TIER_CONF") if (wt and Path(wt).is_dir()) else (None, False)
    if role == "lineage_companion" and node is not None:
        wt = str(node["worktree_abs_path"] or "").strip()
        return (wt, False) if (wt and Path(wt).is_dir()) else (None, False)
    if role == "conference_chair" and conference_id and workspace_root:
        if conn is not None:
            try:
                staged = stage_conference_sandbox(conn, workspace_root=workspace_root, conference_id=conference_id)
                return (str(staged["sandbox_abs_path"]), True)
            except FailClosedError:
                return (None, False)
        safe_cid = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(conference_id).strip())
        paths = resolve_storage_paths(workspace_root, create_dirs=False)
        sb = paths["conference_sandboxes_dir"] / safe_cid
        return (str(sb), True) if sb.is_dir() else (None, False)
    if role == "library_verifier" and access_tier == "TIER_VERIFIER_BLIND_VERIFY" and review_id and workspace_root:
        safe_rev = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(review_id).strip())
        paths = resolve_storage_paths(workspace_root, create_dirs=False)
        sb = paths["blind_sandboxes_dir"] / f"blind_sandbox_{safe_rev}"
        return (str(sb), True) if sb.is_dir() else (None, False)
    return (None, False)


def _render_ledger_entry_markdown(
    led: sqlite3.Row,
    *,
    observations: list[dict[str, Any]],
    blind_sanitized: bool,
) -> str:
    """将 L3 / L2 内藏条目渲染为完整自包含 Markdown，用于落盘只读检出。"""
    lines: list[str] = [
        f"# {led['entry_id']} · {led['title']}",
        "",
        f"- **馆藏类型**：`{led['ledger_type']}` | **层级**：`{led['entry_tier'] or 'CORE'}` | **口径版本**：`v{int(led['verified_spec_revision'] or 0)}`",
    ]
    if led["l3_entry_kind"]:
        lines.append(f"- **L3 类别**：`{led['l3_entry_kind']}` | **目标覆盖**：`{led['goal_coverage']}`")
    if led["l2_category"]:
        lines.append(f"- **L2 反例类别**：`{led['l2_category']}`")
    if not blind_sanitized and led["author_family_id"]:
        lines.append(f"- **来源学派**：`{led['author_family_id']}`")
    if led["superseded_by_entry_id"]:
        lines.append(f"- **已由新版取代**：`{led['superseded_by_entry_id']}`")
    if str(led["abstract_md"] or "").strip():
        lines.extend(["", "## 摘要", str(led["abstract_md"]).strip()])
    if str(led["exact_verified_scope_md"] or "").strip():
        lines.extend(["", "## 精确成立域", str(led["exact_verified_scope_md"]).strip()])
    if str(led["exact_refuted_scope_md"] or "").strip():
        lines.extend(["", "## 精确证伪/越界边界", str(led["exact_refuted_scope_md"]).strip()])
    if str(led["capsule_api_md"] or "").strip():
        lines.extend(["", "## 接口说明（CAPSULE_API）", str(led["capsule_api_md"]).strip()])
    if str(led["body_proof_or_code_md"] or "").strip():
        lines.extend(["", "## 正文与证明/实证", str(led["body_proof_or_code_md"]).strip()])
    if observations:
        lines.extend(["", "## 绑定正式观测收据"])
        for od in observations:
            lines.append(
                f"- `{od.get('obs_id')}` ({od.get('instrument_id')} v{od.get('instrument_version')}, `{od.get('obs_status')}`): "
                f"`{str(od.get('tracks_json') or '')[:320]}`"
            )
    return "\n".join(lines) + "\n"


def _render_external_card_markdown(ext: sqlite3.Row) -> str:
    cols = set(ext.keys())
    lines: list[str] = [
        f"# {ext['ref_id']} · {ext['title']}",
        "",
        f"- **阅读深度**：`{ext['read_depth']}` | **支撑范围**：`{ext['support_scope']}` | **外部未核验**：`{bool(ext['is_unverified_external'])}`",
    ]
    if "source_citation" in cols and str(ext["source_citation"] or "").strip():
        lines.append(f"- **权威文献出处**：{str(ext['source_citation']).strip()}")
    if str(ext["abstract_md"] or "").strip():
        lines.extend(["", "## 摘要", str(ext["abstract_md"]).strip()])
    if str(ext["exact_preconditions_md"] or "").strip():
        lines.extend(["", "## 精确前提条件", str(ext["exact_preconditions_md"]).strip()])
    if str(ext["formulas_or_operators_md"] or "").strip():
        lines.extend(["", "## 核心定理、公式与算子", str(ext["formulas_or_operators_md"]).strip()])
    return "\n".join(lines) + "\n"


def tool_get_library_entry(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    entry_id: str,
    node_id: str = "",
    review_id: str = "",
    conference_id: str = "",
    detail_level: str = "",
    attachment_rel_path: str = "",
    mount_to_worktree: bool = False,
    body_offset: int = 0,
    body_limit: int = 24000,
    workspace_root: str = "",
) -> dict[str, Any]:
    """多角色差异化 Pull 检出：有沙箱角色默认 Clone 落盘至 `.greatwall_library/<ID>/`（MCP 仅返 <1.5KB 清单与目录大纲）；无沙箱/离树角色自动投影无损分页纯文本视图。"""
    enforce_role_tool_permission(
        conn, caller_role, "get_library_entry", session_id=session_id, node_id=node_id or None
    )
    eid_clean = str(entry_id or "").strip()
    detail = str(detail_level or "").strip().lower()
    if detail and detail not in ALLOWED_LIBRARY_DETAIL_LEVELS:
        raise FailClosedError(
            ERR_INVALID_INPUT,
            f"非法 detail_level={detail_level!r}，仅允许 {sorted(ALLOWED_LIBRARY_DETAIL_LEVELS)} 或空字符串",
        )
    explicit_text_mode = bool(detail == "full" or str(attachment_rel_path or "").strip() or int(body_offset or 0) > 0)

    node = _fetch_node_if_needed(conn, caller_role, node_id)

    if eid_clean.upper().startswith("INST:"):
        inst_id = eid_clean.split(":", 1)[1].strip()
        inst = conn.execute(
            "SELECT * FROM instruments WHERE instrument_id = ? ORDER BY is_active DESC, version DESC LIMIT 1",
            (inst_id,),
        ).fetchone()
        if inst is None:
            raise FailClosedError(ERR_NOT_FOUND, f"科研仪器 {inst_id!r} 不存在")
        try:
            def_spec = json.loads(inst["default_spec_json"] or "{}")
        except Exception:
            def_spec = {}
        active_flag = bool(int(inst["is_active"] or 0))
        access_for_inst = resolve_library_access_tier(
            conn, caller_role=caller_role, node_row=node, conference_id=conference_id, review_id=review_id
        )
        sb_dir, sb_readonly = _resolve_pull_sandbox_dir(
            caller_role=caller_role,
            node=node,
            review_id=review_id,
            access_tier=str(access_for_inst["tier"]),
            workspace_root=workspace_root,
            conference_id=conference_id,
            conn=conn,
        )
        if sb_dir and not explicit_text_mode:
            manual_doc = (
                f"# 科研仪器手册 · INST:{inst_id} (v{inst['version']} · {inst['instrument_role']})\n\n"
                f"- **用途**：{inst['purpose_one_liner'] or ''}\n"
                f"- **状态**：{'活跃' if active_flag else '已退役归档'} ({inst['health_status']})\n"
                f"- **默认规格**：\n```json\n{json.dumps(def_spec, ensure_ascii=False, indent=2)}\n```\n\n"
                f"## 使用手册\n\n{inst['usage_manual_md'] or ''}\n"
            )
            inst_blind = str(access_for_inst["tier"]) == "TIER_VERIFIER_BLIND_VERIFY"
            cloned = materialize_library_entry_to_sandbox(
                sandbox_abs_path=sb_dir,
                entry_id=f"INST_{inst_id}",
                doc_md=manual_doc,
                blind_sanitized=inst_blind,
                readonly=sb_readonly,
                conn=conn,
            )
            mode_note = (
                "（双盲脱敏只读副本）"
                if inst_blind
                else ("（只读核阅副本，远端原件不可变）" if sb_readonly else "（本地副本可自由读写，远端原件不可变）")
            )
            return build_tool_receipt(
                conn=conn,
                tool_name="get_library_entry",
                question_id=str(inst["question_id"]),
                node_id=node_id or None,
                next_step_guidance=(
                    f"已将仪器 INST:{inst_id} v{inst['version']} 手册独立拷贝至 `{cloned['mounted_rel_dir']}/README.md`（绝对路径：`{cloned.get('readme_abs_path') or cloned.get('mounted_abs_dir', '')}`）"
                    + mode_note
                    + "；请使用原生 read / grep 查阅所需章节。"
                ),
                data={
                    "wing": "INSTRUMENT_MANUAL",
                    "view_mode": "DISK_CLONE",
                    "mounted_capsule": cloned,
                    "entry": {
                        "entry_id": f"INST:{inst_id}",
                        "instrument_id": str(inst["instrument_id"]),
                        "version": int(inst["version"]),
                        "instrument_role": str(inst["instrument_role"]),
                        "health_status": str(inst["health_status"]),
                        "is_active": active_flag,
                        "purpose_one_liner": str(inst["purpose_one_liner"] or ""),
                        "default_spec": def_spec,
                    },
                },
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(inst["question_id"]),
            node_id=node_id or None,
            next_step_guidance=(
                f"已拉取仪器 {inst_id} v{inst['version']} ({inst['instrument_role']}"
                + ("" if active_flag else " · 已退役归档")
                + ") 的《仪器使用手册》与默认规格。"
            ),
            data={
                "wing": "INSTRUMENT_MANUAL",
                "view_mode": "TEXT_PROJECTION",
                "entry": {
                    "entry_id": f"INST:{inst_id}",
                    "instrument_id": str(inst["instrument_id"]),
                    "version": int(inst["version"]),
                    "question_id": str(inst["question_id"]),
                    "instrument_role": str(inst["instrument_role"]),
                    "artifact_schema": str(inst["artifact_schema"] or "python_run"),
                    "health_status": str(inst["health_status"]),
                    "is_active": active_flag,
                    "purpose_one_liner": str(inst["purpose_one_liner"] or ""),
                    "usage_manual_md": str(inst["usage_manual_md"] or ""),
                    "default_spec": def_spec,
                },
            },
        )

    access = resolve_library_access_tier(
        conn, caller_role=caller_role, node_row=node, conference_id=conference_id, review_id=review_id
    )
    tier = str(access["tier"])
    blind_mode = tier == "TIER_VERIFIER_BLIND_VERIFY"
    fact_source = str(node_id or review_id or conference_id or session_id or caller_role)
    pull_sandbox_dir, pull_sandbox_readonly = _resolve_pull_sandbox_dir(
        caller_role=caller_role,
        node=node,
        review_id=review_id,
        access_tier=tier,
        workspace_root=workspace_root,
        conference_id=conference_id,
        conn=conn,
    )

    if eid_clean.upper().startswith("SURVEY-"):
        if tier == "TIER_0":
            raise FailClosedError(ERR_LOCKED, f"0–37% 独思期（TIER_0）物理锁定专题综述 {eid_clean!r}，完成 37% 反思后开放")
        from .tools_topic_surveys import fetch_library_survey_entry

        sv = fetch_library_survey_entry(conn, eid_clean.upper())
        if sv is None:
            raise FailClosedError(ERR_NOT_FOUND, f"专题综述 {eid_clean!r} 不存在")
        with rw_immediate_tx(conn):
            record_fact_edge(
                conn,
                source_id=fact_source,
                target_id=str(sv["survey_id"]),
                edge_type="READ",
                session_id=session_id,
                metadata={"role": caller_role, "conference_id": conference_id, "review_id": review_id},
            )
        if pull_sandbox_dir and not explicit_text_mode:
            sv_doc = (
                f"# {sv['survey_id']} · {sv['title']}\n\n"
                f"- **专题标识**：`{sv['topic_slug']}` v{sv['revision']} ({sv['survey_kind']})\n"
                f"- **一句话导览**：{sv.get('one_line_summary') or ''}\n\n"
                f"{sv.get('body_md') or ''}\n"
            )
            cloned = materialize_library_entry_to_sandbox(
                sandbox_abs_path=pull_sandbox_dir,
                entry_id=str(sv["survey_id"]),
                doc_md=sv_doc,
                blind_sanitized=blind_mode,
                readonly=pull_sandbox_readonly,
                conn=conn,
            )
            sv_mode_note = (
                "，双盲脱敏只读副本"
                if blind_mode
                else ("，只读核阅副本" if pull_sandbox_readonly else "，本地副本可自由读写，远端原件不可变")
            )
            return build_tool_receipt(
                conn=conn,
                tool_name="get_library_entry",
                question_id=str(sv["question_id"]),
                node_id=node_id or None,
                next_step_guidance=(
                    f"已将专题综述 {sv['survey_id']} 独立拷贝至 `{cloned['mounted_rel_dir']}/README.md`（绝对路径：`{cloned.get('readme_abs_path') or cloned.get('mounted_abs_dir', '')}`）"
                    f"（共 {len(str(sv.get('body_md') or ''))} 字"
                    + sv_mode_note
                    + "）；请按下方章节大纲用原生 read / grep 精读。"
                ),
                data={
                    "wing": "TOPIC_SURVEY",
                    "access_tier": tier,
                    "view_mode": "DISK_CLONE",
                    "mounted_capsule": cloned,
                    "entry_meta": {
                        "survey_id": sv["survey_id"],
                        "topic_slug": sv["topic_slug"],
                        "survey_kind": sv["survey_kind"],
                        "revision": sv["revision"],
                        "title": sv["title"],
                        "one_line_summary": sv.get("one_line_summary") or "",
                    },
                },
            )
        page = _slice_lossless_text(str(sv.get("body_md") or ""), offset=body_offset, limit=body_limit)
        sv_view = {**sv, "body_md": page["text"]}
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(sv["question_id"]),
            node_id=node_id or None,
            next_step_guidance=(
                f"已返回专题综述 {sv['survey_id']}（`{sv['topic_slug']}` v{sv['revision']} · {page['offset']}..{page['offset']+page['returned_chars']}/{page['total_chars']} 字）"
                + (f"；续读传 body_offset={page['next_offset']}。" if page["has_more"] else "。")
            ),
            data={"wing": "TOPIC_SURVEY", "access_tier": tier, "view_mode": "TEXT_PROJECTION", "entry": sv_view, "pagination": page},
        )

    ext = conn.execute("SELECT * FROM external_literature_cards WHERE ref_id = ?", (eid_clean,)).fetchone()
    if ext is not None:
        with rw_immediate_tx(conn):
            record_fact_edge(
                conn,
                source_id=fact_source,
                target_id=eid_clean,
                edge_type="READ",
                session_id=session_id,
                metadata={"role": caller_role, "conference_id": conference_id, "review_id": review_id},
            )
        rel_entries = _resolve_entry_relations(conn, eid_clean, blind_sanitized=blind_mode)
        if pull_sandbox_dir and not explicit_text_mode:
            cloned = materialize_library_entry_to_sandbox(
                sandbox_abs_path=pull_sandbox_dir,
                entry_id=eid_clean,
                doc_md=_render_external_card_markdown(ext),
                blind_sanitized=blind_mode,
                readonly=pull_sandbox_readonly,
                conn=conn,
            )
            ext_mode_note = (
                "（双盲脱敏只读副本"
                if blind_mode
                else ("（只读核阅副本，远端原件不可变" if pull_sandbox_readonly else "（本地副本可自由读写，远端原件不可变")
            )
            return build_tool_receipt(
                conn=conn,
                tool_name="get_library_entry",
                question_id=str(ext["question_id"]),
                node_id=node_id or None,
                next_step_guidance=(
                    f"已将外藏参考卡 {eid_clean} 独立拷贝至 `{cloned['mounted_rel_dir']}/README.md`（绝对路径：`{cloned.get('readme_abs_path') or cloned.get('mounted_abs_dir', '')}`）"
                    + ext_mode_note
                    + f"；用原生 read 查阅，若 read_depth='abstract_only' 需原文公式，可调 request_literature_survey 传 deepen_ref_id={eid_clean!r}）。"
                ),
                data={
                    "wing": "EXTERNAL_R",
                    "access_tier": tier,
                    "view_mode": "DISK_CLONE",
                    "mounted_capsule": cloned,
                    "entry_meta": {
                        "ref_id": str(ext["ref_id"]),
                        "title": str(ext["title"]),
                        "read_depth": str(ext["read_depth"]),
                        "support_scope": str(ext["support_scope"]),
                    },
                    "related_entries": rel_entries,
                },
            )
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(ext["question_id"]),
            node_id=node_id or None,
            next_step_guidance=(
                f"已拉取外藏参考卡 {eid_clean}（若 read_depth='abstract_only' 需要全文公式，"
                f"可调 request_literature_survey 传 deepen_ref_id={eid_clean!r} 定向深化）。"
            ),
            data={
                "wing": "EXTERNAL_R",
                "access_tier": tier,
                "view_mode": "TEXT_PROJECTION",
                "entry": dict(ext),
                "related_entries": rel_entries,
            },
        )

    led = conn.execute("SELECT * FROM internal_research_ledger WHERE entry_id = ?", (eid_clean,)).fetchone()
    if led is None:
        raise FailClosedError(ERR_NOT_FOUND, f"图书馆条目 {eid_clean!r} 不存在")
    if tier == "TIER_0":
        raise FailClosedError(ERR_LOCKED, f"0–37% 独思期（TIER_0）物理锁定内藏条目 {eid_clean!r}，完成 37% 反思后开放")
    if str(led["ledger_type"]) == "L3_VERIFIED" and not access["allow_all_l3"]:
        is_pos = str(led["l3_entry_kind"] or "POS_THEOREM") == "POS_THEOREM"
        allowed_fams = access["allowed_l3_family_ids"] or set()
        if is_pos and str(led["author_family_id"] or "") not in allowed_fams:
            raise FailClosedError(
                ERR_LOCKED,
                f"查馆隔离拦截（{tier}）：条目 {eid_clean!r} 隶属他树 {led['author_family_id']!r}，"
                f"当前仅允许读取 {sorted(allowed_fams)} 的正向 L3 胶囊与全院 L2 避坑记录！",
            )

    capsule_dir = str(led["capsule_dir_abs_path"] or "").strip()
    capsule_manifest: dict[str, Any] = {}
    if led["capsule_manifest_json"]:
        try:
            capsule_manifest = json.loads(led["capsule_manifest_json"] or "{}")
        except Exception:
            capsule_manifest = {}

    observations = []
    for row in conn.execute(
        "SELECT obs_id, instrument_id, instrument_version, tier, obs_status, tracks_json, details_text FROM observations WHERE obs_id IN (SELECT value FROM json_each(?)) ORDER BY obs_id",
        (led["bound_obs_ids_json"],),
    ):
        od = dict(row)
        dt = str(od.get("details_text") or "")
        if len(dt) > 1200:
            od["details_text"] = dt[:1200] + "…（过长已截断）"
        observations.append(od)

    # 1) 有本地沙箱角色默认走统一 Clone 落盘视图（等价 git clone 至 .greatwall_library/<ID>/，永不触发 50KB Spill）
    if pull_sandbox_dir and (bool(mount_to_worktree) or not explicit_text_mode):
        doc_md = _render_ledger_entry_markdown(led, observations=observations, blind_sanitized=blind_mode)
        cloned = materialize_library_entry_to_sandbox(
            sandbox_abs_path=pull_sandbox_dir,
            entry_id=eid_clean,
            doc_md=doc_md,
            capsule_dir_abs_path=capsule_dir,
            blind_sanitized=blind_mode,
            readonly=pull_sandbox_readonly,
            conn=conn,
        )
        with rw_immediate_tx(conn):
            record_fact_edge(
                conn,
                source_id=fact_source,
                target_id=eid_clean,
                edge_type="READ",
                session_id=session_id,
                metadata={"role": caller_role, "conference_id": conference_id, "review_id": review_id, "view_mode": "DISK_CLONE"},
            )
            if node is not None and cloned.get("has_capsule_dir"):
                record_fact_edge(
                    conn,
                    source_id=str(node["node_id"]),
                    target_id=eid_clean,
                    edge_type="MOUNTED_CAPSULE",
                    session_id=session_id,
                    metadata={"mounted_rel_dir": cloned["mounted_rel_dir"]},
                )
        summary_meta = {
            "entry_id": eid_clean,
            "ledger_type": str(led["ledger_type"]),
            "entry_tier": str(led["entry_tier"] or "CORE"),
            "l3_entry_kind": led["l3_entry_kind"],
            "l2_category": led["l2_category"],
            "goal_coverage": led["goal_coverage"],
            "title": str(led["title"])[:160],
            "exact_verified_scope_md": str(led["exact_verified_scope_md"] or "")[:320],
            "exact_refuted_scope_md": str(led["exact_refuted_scope_md"] or "")[:320],
        }
        cap_desc = (
            "双盲脱敏只读副本，可用于 read / grep / pwsh 核验"
            if blind_mode
            else ("只读核阅副本，请直接用原生 read / glob / grep 核阅证明与代码" if pull_sandbox_readonly else "本地副本完全可写可改，可直接 read / grep / import 或原地实验改造，远端原件不可变")
        )
        doc_only_desc = (
            "（双盲脱敏只读副本，请用原生 read 查阅 README.md）"
            if blind_mode
            else ("（只读核阅副本，请用原生 read 查阅 README.md）" if pull_sandbox_readonly else "（本地副本可自由读写，请用原生 read 查阅 README.md）")
        )
        guidance = (
            f"已将 {led['ledger_type']} 条目 {eid_clean} 独立拷贝（Clone）至 `{cloned['mounted_rel_dir']}/`（绝对路径：`{cloned.get('mounted_abs_dir', '')}`）"
            + (
                f"（含整颗可复用胶囊共 {cloned['file_count']} 个文件，{cap_desc}）"
                if cloned.get("has_capsule_dir")
                else doc_only_desc
            )
            + (f"【注意：本条目已被新版 {led['superseded_by_entry_id']} 取代】" if led["superseded_by_entry_id"] else "")
            + "。"
        )
        return build_tool_receipt(
            conn=conn,
            tool_name="get_library_entry",
            question_id=str(led["question_id"]),
            node_id=node_id or None,
            next_step_guidance=guidance,
            data={
                "wing": str(led["ledger_type"]),
                "access_tier": tier,
                "view_mode": "DISK_CLONE",
                "summary": summary_meta,
                "mounted_capsule": cloned,
                "related_entries": _resolve_entry_relations(conn, eid_clean, blind_sanitized=blind_mode),
            },
        )

    attachment_data: dict[str, Any] | None = None
    if str(attachment_rel_path or "").strip():
        attachment_data = read_capsule_attachment(capsule_dir, attachment_rel_path)

    mount_data: dict[str, Any] | None = None
    if bool(mount_to_worktree):
        if caller_role != "explorer" or node is None:
            raise FailClosedError(ERR_AUTH, "仅 explorer 可使用 mount_to_worktree=True 将胶囊只读挂载至自身工作树")
        mount_data = mount_capsule_to_worktree(capsule_dir, str(node["worktree_abs_path"]), eid_clean)

    with rw_immediate_tx(conn):
        record_fact_edge(
            conn,
            source_id=fact_source,
            target_id=eid_clean,
            edge_type="READ",
            session_id=session_id,
            metadata={
                "role": caller_role,
                "conference_id": conference_id,
                "review_id": review_id,
                "attachment_rel_path": str(attachment_rel_path or ""),
                "detail_level": detail or "paginated",
            },
        )
        if mount_data is not None and node is not None:
            record_fact_edge(
                conn,
                source_id=str(node["node_id"]),
                target_id=eid_clean,
                edge_type="MOUNTED_CAPSULE",
                session_id=session_id,
                metadata={"mounted_rel_dir": mount_data["mounted_rel_dir"]},
            )

    # 2) 无沙箱/离树角色（Stage 1 初筛、参会态伴随、主席等）或显式单读全文/附件：走无损分页纯文本视图
    entry_dict = dict(led)
    entry_dict.pop("capsule_manifest_json", None)
    entry_dict.pop("capsule_api_md", None)
    if blind_mode:
        for _blind_col in ("author_node_id", "author_branch_id", "author_family_id"):
            entry_dict.pop(_blind_col, None)

    cap_api_raw = str(led["capsule_api_md"] or "")
    cap_api_trimmed, _ = _clip_utf8_head_tail(
        cap_api_raw,
        3600,
        notice="\n…（CAPSULE_API 过长已截断）…\n",
    )
    cap_files = _capsule_file_list(capsule_manifest, limit=48)
    raw_body = str(entry_dict.get("body_proof_or_code_md") or "")
    page = _slice_lossless_text(raw_body, offset=body_offset, limit=body_limit, max_bytes=30000)
    entry_dict["body_proof_or_code_md"] = page["text"]

    full_data: dict[str, Any] = {
        "wing": str(led["ledger_type"]),
        "access_tier": tier,
        "view_mode": "TEXT_PROJECTION",
        "detail_level": "full",
        "entry": entry_dict,
        "capsule_api_md": cap_api_trimmed,
        "related_entries": _resolve_entry_relations(conn, eid_clean, blind_sanitized=blind_mode),
        "observations": observations,
        "capsule_manifest_files": cap_files,
        "capsule_files_total": len(capsule_manifest.get("files") or []) if isinstance(capsule_manifest, dict) else 0,
        "attachment": attachment_data,
        "mounted_capsule": mount_data,
        "pagination": page,
        "body_truncated": page["has_more"],
        "body_total_chars": page["total_chars"],
        "body_returned_chars": page["returned_chars"],
    }

    guidance = (
        f"已返回内藏 {led['ledger_type']} 条目 {eid_clean} 无损分页视图"
        f"（{page['offset']}..{page['offset']+page['returned_chars']}/{page['total_chars']} 字，层级 {tier}）"
    )
    if page["has_more"]:
        guidance += f"；继续无损翻页请传 body_offset={page['next_offset']}"
    if led["superseded_by_entry_id"]:
        guidance += f"【注意：本条目已被新版 {led['superseded_by_entry_id']} 取代】"
    if attachment_data is not None:
        guidance += f" 及附件 `{attachment_data['attachment_rel_path']}`"
    return build_tool_receipt(
        conn=conn,
        tool_name="get_library_entry",
        question_id=str(led["question_id"]),
        node_id=node_id or None,
        next_step_guidance=guidance + "。",
        data=full_data,
    )

