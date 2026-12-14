"""GreatWall v0.5 同构遥测导出器（`epoch_telemetry_summary.json`）与首席科学家弹性锚点卡。"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ..runtime.hardening import atomic_write_text_retry


def export_epoch_telemetry_summary(
    workspace_root: str | Path,
    *,
    snapshot: dict[str, Any],
    active_explorers: list[str],
    cooldown_snapshot: list[dict[str, Any]],
    paused: bool,
    stage: str,
) -> Path:
    """导出与 DSH 原版同构的 `epoch_telemetry_summary.json`，供任意监控脚本与未来 ADE UI 零成本读取。"""
    ws = Path(workspace_root).resolve()
    out_dir = ws / ".greatwall_runtime"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "epoch_telemetry_summary.json"
    pending_revs = snapshot.get("pending_reviews") or []
    s1_cnt = sum(1 for r in pending_revs if str(r.get("review_status") or "").upper() in ("STAGE1_TRIAGE", "STAGE1_BLIND"))
    s2_cnt = sum(1 for r in pending_revs if str(r.get("review_status") or "").upper() in ("STAGE2_BLIND_VERIFY", "STAGE2_UNBLIND"))
    payload = {
        "schema_version": "0.5.0",
        "updated_at": int(time.time()),
        "stage": stage,
        "paused": bool(paused),
        "active_explorers": list(active_explorers),
        "pending_explorers": len(snapshot.get("explorers_ready_to_run") or []) + len(snapshot.get("explorers_needing_briefing") or []),
        "pending_stage1_reviews": s1_cnt,
        "pending_stage2_reviews": s2_cnt,
        "pending_handoff_nodes": len(snapshot.get("pending_handoff_nodes") or []),
        "pending_proposals": len(snapshot.get("pending_proposals") or []),
        "active_wave_conferences": len(snapshot.get("active_wave_conferences") or []),
        "provider_cooldowns": cooldown_snapshot,
    }
    atomic_write_text_retry(out_path, json.dumps(payload, ensure_ascii=False, indent=2))
    return out_path


def build_chief_anchor_card(
    snapshot: dict[str, Any],
    *,
    active_explorers: list[str],
    cooldown_snapshot: list[dict[str, Any]],
    chief_inbox: list[dict[str, Any]],
    paused: bool,
    max_chars: int = 2400,
) -> str:
    """生成上限 2400 字的弹性全院现况锚点卡（高优待拍板提案/活跃大会/活跃探索槽前置防截断）。"""
    lines: list[str] = [
        f"## GreatWall 全院现况锚点卡（paused={paused} · active_explorers={len(active_explorers)}）",
    ]
    proposals = snapshot.get("pending_proposals") or []
    if proposals:
        lines.append("### [高优] 待拍板控制提案")
        for p in proposals[:6]:
            lines.append(f"- `{p.get('proposal_id')}` [{p.get('action_type') or p.get('kind')}] {str(p.get('rationale_md') or '')[:120]}")
    confs = snapshot.get("active_wave_conferences") or []
    if confs:
        lines.append("### [高优] 活跃双场海报会")
        for c in confs[:4]:
            lines.append(f"- `{c.get('conference_id')}` ({c.get('question_id')}) status={c.get('status')}")
    if active_explorers:
        lines.append(f"### 实时活跃探索槽：{', '.join(active_explorers[:10])}")
    if cooldown_snapshot:
        cooling = [c for c in cooldown_snapshot if c.get("paused_for_human") or int(c.get("remaining_sec") or 0) > 0]
        if cooling:
            lines.append("### Provider 限流/验证状态")
            for c in cooling[:6]:
                tag = "PAUSED_FOR_HUMAN" if c.get("paused_for_human") else f"COOLING {c.get('remaining_sec')}s"
                lines.append(f"- `{c.get('key')}`: {tag} ({c.get('reason')})")
    if chief_inbox:
        lines.append("### 最近首席收件箱通报")
        for item in chief_inbox[-5:]:
            head = str(
                item.get("title")
                or item.get("event_category")
                or item.get("event_type")
                or item.get("kind")
                or "NOTIFY"
            )
            body = str(
                item.get("message")
                or item.get("summary_md")
                or item.get("alert_md")
                or item.get("notes")
                or item.get("human_review_notes_md")
                or item.get("summary")
                or item.get("description")
                or item.get("reason")
                or ""
            ).strip()
            if not body:
                meta_parts = [
                    f"{k}={item[k]}"
                    for k in ("question_id", "conference_id", "review_id", "node_id", "executed_count")
                    if item.get(k) not in (None, "")
                ]
                body = " ".join(meta_parts)
            body = " ".join(body.split())[:120]
            lines.append(f"- {head}: {body}" if body else f"- {head}")
    text = "\n".join(lines)
    return text[:max_chars]
