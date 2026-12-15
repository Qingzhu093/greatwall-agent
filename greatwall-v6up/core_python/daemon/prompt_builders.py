"""GreatWall v0.5 微观探索者与伴随导师提示词构造器（`daemon/prompt_builders.py`）。

1:1 忠实移植原版 `dsh_plugin/lib/host/companion_prompt_loader.js`、`pair_lifecycle.js`、
`host/reflect_dialogue.js` 与 `host/context_holiday.js` 的全部高质量科研交互设计：
1. 正式加载 `core_python/prompts/{companion_pre_spawn,companion_reflect_37,companion_handoff}.md`
   并支持 `<!-- SECTION: MAIN | REVISE | CRASH -->` 精确切片与 `{{var}}` 渲染（保持伴随 System Prompt 全程固定锁死 KV Cache）；
2. 0% 开局高信噪比契约：优先读取 `subproblem_runtime_state[].question_goal_md` 全卷原文（零 `[:1800]` 截断），
   附本子题活跃仪器手册指引、伴随预克隆目录、SYNTHESIS 合体/HUMAN_SEEDED 蓝图/FIX & SALVAGE 退修与中断续跑文案；
3. 37% 苏格拉底元反思：完整注入 `companion_reflect_37.md` + 完整 `.greatwall_trace/INDEX.md` + 多轮累计问答记录；
4. 62% 夜科学绿洲：完整脱锚心理学双拍（忘掉脚本名/变量名/误差表、悬置批判、`Yes, and...` → 单机制翻译、绝不拼缝合怪）；
5. 85% 传灯仪式：全程只读双拍（Turn 1 停笔自省 → Turn 2 导师视角亲笔《传灯遗嘱》，严禁恢复写权）。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_CORE_PYTHON_ROOT = Path(__file__).resolve().parent.parent
_PROMPTS_DIR = _CORE_PYTHON_ROOT / "prompts"
_TEMPLATE_CACHE: dict[str, str] = {}

_COMPANION_FILES: dict[str, str] = {
    "PRE_SPAWN": "companion_pre_spawn.md",
    "REFLECT_37": "companion_reflect_37.md",
    "HANDOFF": "companion_handoff.md",
}

_END_SECTION_RE = re.compile(r"<!--\s*END_SECTION:\s*[A-Za-z0-9_]+\s*-->", re.IGNORECASE)
_SECTION_RE = re.compile(r"<!--\s*SECTION:\s*(MAIN|REVISE|CRASH)\s*-->", re.IGNORECASE)
_VAR_RE = re.compile(r"\{\{([a-zA-Z0-9_]+)\}\}")

DEFAULT_CHAR_BUDGETS: dict[str, int] = {
    "spawn_guidance": 600,
    "handoff": 8000,
    "archive_map": 6000,
}

MAX_REFLECT_TURN_CLIP_CHARS = 3960


def clip_reflect_turn_text(text: str) -> str:
    s = str(text or "").strip()
    if len(s) > MAX_REFLECT_TURN_CLIP_CHARS:
        return f"{s[:MAX_REFLECT_TURN_CLIP_CHARS]}\n…（超上限已安全截略）"
    return s


def render_companion_template(text: str, vars_map: dict[str, Any] | None = None) -> str:
    """渲染伴随任务书模板中的 `{{key}}` 占位符，并剥除内部段落标记 `<!-- END_SECTION: ... -->`。"""
    src = _END_SECTION_RE.sub("", str(text or ""))
    mapping = vars_map if isinstance(vars_map, dict) else {}

    def _repl(m: re.Match[str]) -> str:
        k = m.group(1)
        if k in mapping and mapping[k] is not None:
            return str(mapping[k])
        return m.group(0)

    return _VAR_RE.sub(_repl, src).strip()


def load_companion_phase_template(
    phase_name: str,
    *,
    vars_map: dict[str, Any] | None = None,
    prompts_dir: Path | None = None,
) -> str:
    """加载 `core_python/prompts/companion_{pre_spawn,reflect_37,handoff}.md`。"""
    fname = _COMPANION_FILES.get(str(phase_name or "").strip().upper())
    if not fname:
        return ""
    fp = (prompts_dir or _PROMPTS_DIR) / fname
    key = str(fp).lower()
    raw = _TEMPLATE_CACHE.get(key)
    if raw is None:
        if not fp.is_file():
            return ""
        raw = fp.read_text(encoding="utf-8").strip()
        _TEMPLATE_CACHE[key] = raw
    return render_companion_template(raw, vars_map) if vars_map is not None else raw


def load_companion_handoff_section(
    section_name: str = "MAIN",
    *,
    vars_map: dict[str, Any] | None = None,
    prompts_dir: Path | None = None,
) -> str:
    """从 `companion_handoff.md` 按 `<!-- SECTION: MAIN | REVISE | CRASH -->` 精确抽取对应场景片段并渲染变量。"""
    raw = load_companion_phase_template("HANDOFF", prompts_dir=prompts_dir)
    if not raw:
        return ""
    target = str(section_name or "MAIN").strip().upper()
    matches = list(_SECTION_RE.finditer(raw))
    if not matches:
        return render_companion_template(raw, vars_map or {})
    header_prefix = raw[: matches[0].start()].strip()
    hit_idx = next((i for i, m in enumerate(matches) if m.group(1).upper() == target), -1)
    if hit_idx < 0:
        return render_companion_template(raw, vars_map or {})
    start = matches[hit_idx].end()
    end = matches[hit_idx + 1].start() if (hit_idx + 1) < len(matches) else len(raw)
    body = raw[start:end].strip()
    joined = "\n\n".join(p for p in (header_prefix, body) if p)
    return render_companion_template(joined, vars_map or {})


def scan_pre_cloned_mounts(worktree_abs_path: str | Path) -> list[str]:
    """扫描工作树内伴随预备的 `.greatwall_donors/*` 与 `.greatwall_library/*` 本地可写参考目录。"""
    found: list[str] = []
    wt = Path(worktree_abs_path)
    for dir_name in (".greatwall_donors", ".greatwall_library"):
        d = wt / dir_name
        if not d.is_dir():
            continue
        try:
            for entry in sorted(d.iterdir(), key=lambda p: p.name):
                if entry.is_dir():
                    found.append(f"{dir_name}/{entry.name}")
        except OSError:
            continue
    return found


def format_waterline_banner(
    *,
    reflected_done: bool,
    holiday_due: bool,
    latest_pressure_pct: float,
    reflect_pct: float = 0.37,
    holiday_pct: float = 0.62,
) -> str:
    """轻量阶段说明：绝不提前催促收口或交班，也绝不贴大字报横幅。"""
    if reflected_done and not holiday_due and latest_pressure_pct >= holiday_pct:
        return "（当前阶段：夜科学休假已完成，后半段可继续推进核心研究与验证。）\n"
    if reflected_done:
        return "（当前阶段：全院图书馆已解锁，可继续推进研究与验证。）\n"
    return "（当前阶段：独立深潜期，可继续推进推导、实验与验证。）\n"


def _resolve_question_goal_full_md(qid: str, node: dict[str, Any], snap: dict[str, Any] | None) -> str:
    """优先取子题级 `question_goal_md` 全卷原文（绝不截断），单子题课题回退全卷目标。"""
    if isinstance(snap, dict):
        sub_rt = snap.get("subproblem_runtime_state")
        if isinstance(sub_rt, list):
            for s in sub_rt:
                if isinstance(s, dict) and str(s.get("question_id") or "") == str(qid):
                    txt = str(s.get("question_goal_md") or "").strip()
                    if txt:
                        return txt
        sub_states = snap.get("subproblem_states")
        if isinstance(sub_states, dict):
            row = sub_states.get(qid)
            if isinstance(row, dict) and str(row.get("question_goal_md") or "").strip():
                return str(row["question_goal_md"]).strip()
        req_qs = snap.get("required_questions")
        if isinstance(req_qs, list) and len(req_qs) == 1:
            txt = str(snap.get("goal_and_completion_md") or "").strip()
            if txt:
                return txt
        # 多子题且无分题字段时的安全兜底：仍给全卷原文，绝不硬截
        fallback_full = str(snap.get("goal_and_completion_md") or "").strip()
        if fallback_full:
            return fallback_full
    return str(node.get("_snapshot_goal_md") or "").strip()


def _format_active_instruments_md(qid: str, snap: dict[str, Any] | None) -> str:
    if not isinstance(snap, dict):
        return ""
    raw_insts = snap.get("active_instruments")
    if not isinstance(raw_insts, list):
        return ""
    lines: list[str] = []
    for inst in raw_insts:
        if not isinstance(inst, dict):
            continue
        if str(inst.get("health_status") or "").upper() == "UNHEALTHY":
            continue
        iq = str(inst.get("question_id") or "")
        if iq not in (str(qid), "ALL"):
            continue
        hint = ""
        raw_spec = inst.get("default_spec_json")
        if isinstance(raw_spec, str) and raw_spec.strip():
            try:
                spec_obj = json.loads(raw_spec)
                if isinstance(spec_obj, dict):
                    hint = str(spec_obj.get("interface_hint") or "").strip()
            except Exception:
                hint = ""
        elif isinstance(raw_spec, dict):
            hint = str(raw_spec.get("interface_hint") or "").strip()
        one_liner = str(inst.get("purpose_one_liner") or "").strip() or (f"接口约定: {hint}" if hint else "")
        iid = str(inst.get("instrument_id") or "")
        ver = inst.get("version", 1)
        role = inst.get("instrument_role") or "EVALUATOR"
        schema = inst.get("artifact_schema") or "python_run"
        tail = f": {one_liner}" if one_liner else ""
        lines.append(
            f"- `{iid}` (v{ver}, {role}, schema={schema}){tail} — 完整使用手册调 `get_library_entry(entry_id=\"INST:{iid}\")`"
        )
    return "\n".join(lines)


def build_explorer_opening_prompt(
    node: dict[str, Any],
    *,
    snap: dict[str, Any] | None = None,
    worktree_abs_path: str | Path,
    eff_window: int = 360_000,
    spawn_guidance_md: str = "",
    is_revise_slot: bool = False,
    revision_mode: str = "FIX",
    is_resuming_progress: bool = False,
    initial_advisor_notes: str = "",
    budgets: dict[str, int] | None = None,
) -> str:
    """1:1 还原 `pair_lifecycle.js:256-349` 高信噪比 0% 开局任务契约（零截断全卷子题目标）。"""
    b = budgets or DEFAULT_CHAR_BUDGETS
    nid = str(node.get("node_id") or "")
    bid = str(node.get("branch_id") or "")
    fid = str(node.get("family_id") or "")
    qid = str(node.get("question_id") or "Q1")
    bkind = str(node.get("branch_kind") or "PURE").strip().upper() or "PURE"
    rev_mode = "SALVAGE" if str(revision_mode or "FIX").strip().upper() == "SALVAGE" else "FIX"
    spec_rev = int(node.get("spec_revision") or (snap.get("latest_spec_revision") if isinstance(snap, dict) else 0) or 0)
    wt_str = str(worktree_abs_path)

    pre_cloned = scan_pre_cloned_mounts(wt_str)
    goal_md = _resolve_question_goal_full_md(qid, node, snap)
    instruments_md = _format_active_instruments_md(qid, snap)
    guidance = str(spawn_guidance_md or node.get("spawn_guidance_md") or "").strip()

    if is_revise_slot:
        if rev_mode == "SALVAGE":
            revision_hint = (
                "### 独立退修任务（SALVAGE 打捞）\n"
                "当前为独立打捞短槽：原稿主命题已被证伪，但审稿人指出了可独立成立的局部引理、反例或方法。"
                "请先通读根目录 `REVISION_TASK.md`，将这部分成果从原稿中彻底剥离、补齐独立证明或验证，"
                "整理为边界清晰的新稿件放入 `papers/<slug>/`（不依赖原稿已失效的前提）。核验无误（或确认无法独立成立）后，写出简洁闭环说明并结束回合。"
            )
        else:
            revision_hint = (
                "### 独立退修任务（FIX 定点修复）\n"
                "当前为独立退修短槽：请先通读根目录 `REVISION_TASK.md`，聚焦 Stage 2 锁定的 1–3 条核心硬伤补齐证明、对照或仪器观测，"
                "并同步更新 `papers/<slug>/paper.md`（保留原有样本量、置信区间与成立边界，不另起炉灶扩写无关内容）。"
                "全部闭环（或确认在当前框架下确不可修通）后，写出逐条说明并结束回合。"
            )
    else:
        revision_hint = ""

    mode_desc = (
        f"（独立退修短槽 · {rev_mode}：全馆已解锁，跳过 37%/62% 环节，修完验证后直接结束回合）"
        if is_revise_slot
        else "（节律：37% 导师反思解锁全馆 / 62% 夜科学休假 / 85% 交班封存）"
    )
    parts: list[str] = [
        "## 工作区与任务信息",
        f"- node_id: `{nid}` | branch_id: `{bid}` | family_id: `{fid}` | question_id: `{qid}` (口径 v{spec_rev})",
        f"- branch_kind: `{bkind}` | effective_context_window: `{eff_window}` tokens{mode_desc}",
        f"- worktree_abs_path: `{wt_str}`（除只读 `inputs/` 外均可自由读写，已初始化本地轻量 Git）",
    ]
    if not is_revise_slot:
        parts.append(
            "### 起步入口\n"
            f'- `get_library_overview(question_id="{qid}")`：查看子题目标、活跃仪器与外部文献 `[R###]`。\n'
            '- `pull_lineage(mode="tree")`：查看本学派演化树与历史节点，按需用 `readme` 精读或 `checkout` 拷入 `.greatwall_donors/<nid>/`。'
        )
    if goal_md:
        parts.append(f"### 子题目标与完成判据\n{goal_md}")
    if instruments_md:
        parts.append(f"### 活跃科研仪器\n{instruments_md}")
    if pre_cloned:
        mounts_md = "\n".join(f"- `{d}`" for d in pre_cloned)
        parts.append(f"### 已预备的本地可写参考目录\n{mounts_md}")
    if bkind == "HUMAN_SEEDED":
        parts.append("### 人类研究蓝图\n请先完整阅读 `inputs/human_seed_blueprint.md`。")
    if guidance:
        parts.append(
            f"### 伴随导师开局笔记（用于参考与校准，探索方式由你自主决定）\n{guidance}"
        )
    if revision_hint:
        parts.append(revision_hint)

    if is_resuming_progress:
        if is_revise_slot:
            lead = (
                f'退修短槽（node_id="{nid}"，模式 {rev_mode}，子题 {qid} 口径 v{spec_rev}）已从中断处恢复，原有上下文与工作区均完好。'
                "请接着完成 `REVISION_TASK.md` 中未闭环的修订与核验，完成后汇报逐条说明并结束回合。"
            )
        else:
            lead = (
                f'本节点（node_id="{nid}"，子题 {qid} 口径 v{spec_rev}）已从中断处恢复，上下文、文件与权限均完好。'
                "请直接接着之前的进度继续研究。"
            )
    elif is_revise_slot:
        lead = (
            f'请处理子题 {qid}（node_id="{nid}"，口径 v{spec_rev}）的 {rev_mode} 退修任务：'
            "先读根目录 `REVISION_TASK.md`，完成对应修订与验证（或给出确不可成立的实证依据）后，输出逐条闭环说明并结束回合。"
        )
    elif bkind == "SYNTHESIS":
        lead = (
            f'现在开始子题 {qid}（node_id="{nid}"，口径 v{spec_rev}，跨学派合体分支 SYNTHESIS）的研究。'
            f'可先调 `get_library_overview(question_id="{qid}")` 与 `pull_lineage(mode="tree")` 了解双亲路线与题面；'
            "前 37% 可对称查阅本分支与双亲学派历史仓库及双亲已发表 L3，37% 导师讨论后解锁全馆。"
        )
    else:
        lead = (
            f'现在开始子题 {qid}（node_id="{nid}"，口径 v{spec_rev}）的研究。'
            f'可先调 `get_library_overview(question_id="{qid}")` 与 `pull_lineage(mode="tree")` 了解题面与本学派既有积累；'
            "前 37% 依托本学派谱系、`inputs/` 与外部文献 `[R###]` 独立探索，37% 与伴随导师交流后解锁全馆其他学派资料。"
        )

    return "\n\n".join(parts) + "\n\n---\n\n" + lead + (initial_advisor_notes or "")


def build_companion_pre_spawn_prompt(node: dict[str, Any], *, budgets: dict[str, int] | None = None) -> str:
    b = budgets or DEFAULT_CHAR_BUDGETS
    nid = str(node.get("node_id") or "")
    bid = str(node.get("branch_id") or "")
    fid = str(node.get("family_id") or "")
    qid = str(node.get("question_id") or "Q1")
    bkind = str(node.get("branch_kind") or "PURE")
    tpl = load_companion_phase_template(
        "PRE_SPAWN",
        vars_map={
            "branch_id": bid,
            "node_id": nid,
            "family_id": fid,
            "question_id": qid,
            "spawn_guidance_budget": b["spawn_guidance"],
        },
    )
    return "\n\n".join(
        [
            f'当前阶段：PRE_SPAWN | node_id="{nid}" | branch_id="{bid}" | question_id="{qid}" | branch_kind="{bkind}"',
            tpl or "### 开局定调（PRE_SPAWN）",
        ]
    )


def build_companion_handoff_prompt(
    node: dict[str, Any],
    *,
    mode: str = "HANDOFF_SEAL",
    explorer_summary_md: str = "",
    latest_blackbox: str = "",
    interrupt_reason: str = "",
    extra_instruction: str = "",
) -> str:
    """按 `MAIN / REVISE / CRASH` 精准分段注入 `companion_handoff.md`，去除末尾重复叮嘱。"""
    nid = str(node.get("node_id") or "")
    bid = str(node.get("branch_id") or "")
    fid = str(node.get("family_id") or "")
    qid = str(node.get("question_id") or "Q1")
    is_crash = str(mode or "").strip().upper() == "CRASH_RECOVERY"
    is_revise = bool(
        node.get("is_revise_leaf")
        or str(node.get("node_status") or "").upper() == "ACTIVE_REVISING"
        or str(node.get("claimed_lead_kind") or "").upper() == "REVISE_MANUSCRIPT"
    )
    rev_mode = "SALVAGE" if str(node.get("revision_mode") or "FIX").strip().upper() == "SALVAGE" else "FIX"
    target_rid = str(node.get("target_review_id") or "").strip()
    eff_summary = str(explorer_summary_md or node.get("explorer_summary_md") or "").strip()
    section_key = "CRASH" if is_crash else ("REVISE" if is_revise else "MAIN")

    section_md = load_companion_handoff_section(
        section_key,
        vars_map={
            "branch_id": bid,
            "node_id": nid,
            "family_id": fid,
            "question_id": qid,
            "revision_mode": rev_mode,
            "target_review_id": target_rid or "(见 get_companion_context 返回的 target_review_id)",
            "interrupt_reason": interrupt_reason or "unknown",
        },
    )

    if is_crash:
        parts = [
            f'当前阶段：CRASH_RECOVERY | node_id="{nid}" | branch_id="{bid}" | 中断原因：{interrupt_reason or "unknown"}',
            section_md or "### 异常中断抢救（CRASH_RECOVERY）",
            "---",
            "### 中断前行为时间线摘要",
            latest_blackbox or "（无额外轨迹，请直接依据工作区工件、`.greatwall_trace/INDEX.md` 与正式观测核对）",
        ]
    elif is_revise:
        tail_rule = (
            f'（本次为 `SALVAGE` 打捞：若已整理出独立成立的新小论文，填入 `manuscript_submissions` 且留空 `revises_review_id`；若确无可捞价值则留空并说明原因。）'
            if rev_mode == "SALVAGE"
            else f'（本次为 `FIX` 定点退修：若硬伤已闭环，在 `manuscript_submissions` 中填入 `revises_review_id="{target_rid or "<target_review_id>"}"` 直通 Stage 2 复验；若确认确不可修通则留空并在 `readme_md` 如实说明。）'
        )
        parts = [
            f'当前阶段：HANDOFF_SEAL（退修叶子 · {rev_mode}） | node_id="{nid}" | branch_id="{bid}"'
            + (f' | target_review_id="{target_rid}"' if target_rid else "")
            + (f" | 原因：{interrupt_reason[:72]}" if interrupt_reason else ""),
            section_md or "### 退修叶子收尾（HANDOFF_SEAL · REVISE）",
            "---",
            "### 退修专员交接说明",
            eff_summary or "（请直接对照根目录 `REVISION_TASK.md` 与修订后的 `papers/<slug>/` 核对）",
            tail_rule,
        ]
    else:
        parts = [
            f'当前阶段：HANDOFF_SEAL | node_id="{nid}" | branch_id="{bid}"'
            + (f" | 原因：{interrupt_reason[:72]}" if interrupt_reason else ""),
            section_md or "### 主线清醒交班（HANDOFF_SEAL · MAIN）",
            "---",
            "### 探索者离场交接记录",
            eff_summary or "（请直接依据工作区文件与正式观测记录核对）",
            "### 退场前行为时间线摘要",
            latest_blackbox or "（详见工作区 `.greatwall_trace/INDEX.md`）",
        ]
    if extra_instruction:
        parts.append(f"### 补充说明\n{extra_instruction}")
    return "\n\n".join(parts)


def build_reflect37_ask_prompt(node: dict[str, Any], *, index_markdown: str = "", latest_blackbox: str = "") -> str:
    """37% 伴随导师第 1 轮发问消息：完整注入 `companion_reflect_37.md` 与完整 `INDEX.md`。"""
    nid = str(node.get("node_id") or "")
    bid = str(node.get("branch_id") or "")
    fid = str(node.get("family_id") or "")
    qid = str(node.get("question_id") or "Q1")
    tpl = load_companion_phase_template(
        "REFLECT_37",
        vars_map={"branch_id": bid, "node_id": nid, "family_id": fid, "question_id": qid},
    )
    if index_markdown.strip():
        trace_section = "\n\n".join(
            [
                "### 探索者前段研究轨迹目录（`.greatwall_trace/INDEX.md`）",
                "完整对话与动作轨迹已导出至 `.greatwall_trace/trace.md`，可先扫下方目录再按行号定点抽读关键拐点：",
                index_markdown.strip(),
            ]
        )
    else:
        trace_section = "\n\n".join(
            [
                "### 探索者前段轨迹摘要（兜底）",
                latest_blackbox or "（暂无轨迹，请结合 `get_companion_context` 返回的观测与 `worktree_inventory` 核查）",
            ]
        )
    return "\n\n".join(
        [
            f'当前阶段：REFLECT_37 · 第 1 轮发问（暂未挂载解锁工具） | node_id="{nid}" | branch_id="{bid}" | question_id="{qid}"',
            tpl or "### 37% 同行导师反思",
            "---",
            trace_section,
        ]
    )


def build_reflect37_explorer_prompt(round_idx: int, question: str) -> str:
    if round_idx == 1:
        return (
            "工作区已暂时切为只读，你的伴随导师刚看完你前段的工作，想就下面几个问题和你聊聊"
            "（直接用文字坦诚交流即可，讨论结束后会自动解锁全院图书馆）："
            f"\n\n{question}"
        )
    return (
        f"伴随导师结合你上一轮的回答继续追问（第 {round_idx} 轮，工作区仍为只读，直接文字回应即可）："
        f"\n\n{question}"
    )


def format_reflect37_history_md(dialogue_turns: list[dict[str, str]]) -> str:
    return "\n\n".join(
        f"#### 第 {idx} 轮\n- **导师提问**：\n{t['question']}\n\n- **探索者回答**：\n{t['answer']}"
        for idx, t in enumerate(dialogue_turns, start=1)
    )


def build_reflect37_follow_or_unlock_prompt(
    *,
    node_id: str,
    round_idx: int,
    max_rounds: int,
    dialogue_turns: list[dict[str, str]],
    is_final: bool,
) -> str:
    history_md = format_reflect37_history_md(dialogue_turns)
    if is_final:
        return "\n\n".join(
            [
                f"当前进度：REFLECT_37 第 {round_idx}/{max_rounds} 轮（本轮收口解锁）",
                history_md,
                f'讨论已到最终轮，请基于以上问答调用 `record_reflection_and_unlock_pull(node_id="{node_id}", ...)` 记录诊断纪要并解锁全院图书馆。',
            ]
        )
    return "\n\n".join(
        [
            f"当前进度：REFLECT_37 第 {round_idx}/{max_rounds} 轮回答",
            history_md,
            f'- 如果核心盲区已谈透，直接调用 `record_reflection_and_unlock_pull(node_id="{node_id}", ...)` 落库并解锁全院图书馆。\n'
            f"- 如果仍需顺着他的回答再追问 1 轮（最多至第 {max_rounds} 轮），暂不调用解锁工具，直接输出你的下一轮纯文本提问即可。",
        ]
    )


def build_post_reflect_prompt(
    *,
    waterline_banner: str,
    question_id: str,
    unlocked: bool,
    diagnosis_summary_md: str = "",
    advisor_notes: str = "",
) -> str:
    if unlocked:
        diag_line = f"\n刚才讨论的备忘：{diagnosis_summary_md.strip()}\n" if diagnosis_summary_md.strip() else "\n"
        body = (
            f"{waterline_banner}写权限已恢复，全院公共图书馆现已向你开放"
            f'（可调用 `get_library_overview(question_id="{question_id}")` 浏览其他学派已审结论、反例与专题综述，按需调 `get_library_entry` 拷入本地）。'
            f"{diag_line}"
            "你可以自由决定先看哪些资料，或直接回到你的研究上。"
        )
    else:
        body = f"{waterline_banner}写权限已恢复（全院图书馆暂未完成解锁），请继续基于当前工作区与外部文献推进研究。"
    return body + (advisor_notes or "")


def build_holiday62_turn1_prompt(*, pct_label: str, card_prompt: str) -> str:
    """62% 夜科学第一拍：自然放空与容忍模糊（无工具纯思考回合）。"""
    return "\n\n".join(
        [
            f"现在进入两回合的夜科学休假（当前进度约 {pct_label}）。这一回合工作区为只读，也没有工具需要调用——你可以暂时把眼前的脚本名、报错和指标放到一边，容忍一点模糊和半成品念头，自由漫游一会儿。",
            "今天的启发引子：\n"
            + (card_prompt or "试着把当前困境映射到另一个毫不相干的学科里，看看它对应着什么结构。"),
            "顺着这个引子随便想想：先悬置平时的挑错审查，不用急着判断行不行，也不必非得拉回刚才正在改的代码，看看能不能长出两三个平时在正常工作节奏里会随手过滤掉的大胆设想、跨界类比或反常解释。",
        ]
    )


def build_holiday62_turn2_prompt() -> str:
    """62% 夜科学第二拍：挑出单一干净构想落盘（已开放 submit_holiday_bet）。"""
    return "\n\n".join(
        [
            "这是休假的第二回合，`submit_holiday_bet` 现已开放。",
            "回头看看刚才冒出来的念头，挑出一个你最觉得“如果真是这样就太有意思了”的想法——尽量保持它单一、干净、锋利，不要把五六个技巧硬拼成大杂烩——通过 `submit_holiday_bet` 记下它的灵感源头、可检验猜想与一个廉价的检验思路（它完全可以是留给后来者或跨学派交流的独立火种，不必塞进本代收尾）。",
            "收到提交成功回执后直接结束本回合即可，系统会自动恢复全部工作区权限。",
        ]
    )


def build_post_holiday_continue_prompt(waterline_banner: str) -> str:
    return (
        f"{waterline_banner}休假结束，工作区写权限与终端已恢复。"
        "若之前还没对照全馆最新专题综述或他派结论核对关键边界，可顺手调用 `get_library_overview` 看一眼；随后按你的节奏继续推进研究。"
    )


def build_handoff85_turn1_reflect_prompt() -> str:
    """85% 离场第一拍：只读静心回望。"""
    return "\n\n".join(
        [
            "本会话已接近容量上限，工作区已切为只读，这一代的编码与实验到此告一段落。",
            "在正式写下交接记录之前，先给自己一个安静的回合自由回望：抛开最后几步的琐碎细节，这一代你真正弄明白的底层规律或工作直觉是什么？哪些忙碌事后看来其实是在原地打转？还有哪些半途搁置的线索、尚未验证的念头或令人困惑的反常，如果不亲手说出来就会随着会话关闭而彻底消失？",
        ]
    )


def build_handoff85_turn2_will_prompt() -> str:
    """85% 离场第二拍：写给素未谋面后来者的正式交接记录。"""
    return "\n\n".join(
        [
            "现在请给素未谋面的下一代研究者写下这一代的正式交接记录（你离场后，伴随导师会据此整理微仓库并交接给后来者）。无需套用固定表格，把你最想让后来者知道的事讲透即可：",
            "- **本代立住的认识与工作直觉**：核心进展、关键文件入口与有效 `[Obs-###]`，以及冰冷代码本身表达不出来的结构图像与反常线索；\n"
            "- **失败与搁置方向的真实边界**：哪些尝试被排除或降级了——底层思路确实走不通，还是仅在特定前提或实现下受挫？在什么新条件下值得重新捡起来？\n"
            "- **下一步最值得押注的方向与未竟火种**：如果后来者只有一个完整班次，你最建议他把精力押在什么方向（把具体怎么做的自由留给他），以及本代无暇顾及、值得留给全院开放问题池或研讨会的独立火花（若本支路确已挖透或收敛，也请如实写明）。",
        ]
    )


def build_handoff_empty_retry_prompt() -> str:
    return (
        "上一回合未收到文字交接记录（当前为纯文本只读收尾回合）。"
        "请直接写出留给下一代研究者的交接记录（本代认识与工作直觉、失败边界与复活条件、下一步建议与未竟火种），写完即封存。"
    )


def build_handoff_single_beat_prompt(
    *,
    kind: str,
    reason: str = "",
    revision_mode: str = "FIX",
) -> str:
    rev_mode = "SALVAGE" if str(revision_mode or "FIX").strip().upper() == "SALVAGE" else "FIX"
    if kind == "gentle":
        return (
            f"本节点已进入温和退场（原因：{str(reason)[:72]}），工作区现已切为只读，本代已有成果会完整保留。"
            "请直接用文字总结本代确立的事实、关联观测编号、核心文件路径以及留给下一代的交接建议，随后由伴随导师封存。"
        )
    if kind == "early":
        return (
            "本节点已获人类授权提前交班，工作区现已切为只读。"
            "请直接用文字总结本代成果、失败边界以及留给下一代的交接记录，写完即封存。"
        )
    if kind == "revise":
        target_action = "独立打捞送审" if rev_mode == "SALVAGE" else "重投 Stage 2 复验"
        return (
            f"退修短槽（{rev_mode}）已切入只读收尾，请简洁汇总给伴随导师："
            "(1) 修订或新写的 `papers/<slug>/` 稿件路径与核心改动；"
            "(2) 对照 `REVISION_TASK.md` 每条意见的闭环状态与关联观测编号；"
            f"(3) 是否已满足{target_action}条件（或确认哪条在当前框架下确不可成立）。写完即封存。"
        )
    return build_handoff85_turn2_will_prompt()
