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
    """粗粒度研究节律相位提示：绝不提前催促阶段收口或交班，由宿主在抵达各节律线时自动平滑切入。"""
    if reflected_done and not holiday_due and latest_pressure_pct >= holiday_pct:
        return "【研究节律：中后段深化推进期（已完成 62% 夜科学，请继续扎实推进核心验证、代码迭代或论文打磨）】\n"
    if reflected_done:
        return "【研究节律：全馆解锁深化攻坚期（请继续推进核心推导、实验验证或代码与论文迭代）】\n"
    return "【研究节律：独立深潜期（请专注展开独立推导、实验与验证）】\n"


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
                "### 独立退修任务（SALVAGE 废稿打捞 · 纯叶子短槽）\n"
                "你是独立退修专员（`SALVAGE` 模式）：原稿主结论已被证伪，但审稿人发现了值得抢救的独立局部引理、反例或方法。"
                "请通读根目录 `REVISION_TASK.md`，把这部分真正成立的成果从废稿中完整剥离出来，补全独立自洽的证明或实验验证，"
                "写成一篇边界清晰的独立小论文放在 `papers/<slug>/`（严禁依赖原废稿失效结论）；核验通过后立即汇报闭环清单并结束回合。"
                "若复验发现该局部结论同样站不住脚，坦诚写明原因后直接停手。"
            )
        else:
            revision_hint = (
                "### 独立退修任务（FIX 定点修复 · 纯叶子短槽）\n"
                "你是独立退修专员（`FIX` 模式），而非主线开放探索者。请立刻通读根目录 `REVISION_TASK.md`，"
                "只围绕 Stage 2 红队锁定的 1–3 条核心硬伤补齐证明、对照或仪器观测，并同步更新 `papers/<slug>/paper.md`"
                "（保留原有样本量、置信区间与成立边界，勿借退修另起炉灶或扩写无关新定理）。"
                "全部核验无误（或实证确认某条在当前框架下确不可修通）后，立即汇报逐条闭环清单并自然结束回合，交由伴随重投 Stage 2。"
            )
    else:
        revision_hint = ""

    mode_desc = (
        f"（独立退修纯叶子短槽 · 模式 {rev_mode}：已解锁全馆、跳过 37%/62% 节点，修完自测通过直接结束回合）"
        if is_revise_slot
        else "（上下文水位节律：37% 导师研讨解锁全馆 / 62% 自由探索休假 / 85% 交班封存）"
    )
    parts: list[str] = [
        "## 当前分配工作区与任务契约",
        f"- node_id: `{nid}` | branch_id: `{bid}` | family_id: `{fid}` | question_id: `{qid}` (口径 v{spec_rev})",
        f"- branch_kind: `{bkind}` | effective_context_window: `{eff_window}` tokens{mode_desc}",
        f"- worktree_abs_path: `{wt_str}`（除官方只读 `inputs/` 外，工作台与预拉取的参考目录均可自由读写，并已初始化本地轻 Git 方便你用 `git status / git diff` 自查修改）",
        "- 越界退回守则：若人类在聊天窗提出改题/停他枝/结题等全局诉求，立即调用 `handback_to_chief` 原样退回总控，绝不越权执行。",
    ]
    if not is_revise_slot:
        parts.append(
            "### 0% 开局两步（建议先完成）\n"
            f'1. `get_library_overview(question_id="{qid}")`：一次取回本子题完整目标、活跃仪器名录与可查外部文献 [R###]（前 37% 上下文先保持独立思考，不直接读院内其他学派结论）。\n'
            '2. `pull_lineage(mode="tree")`：查看本学派演化树图、研究方向定位与历史微仓库；需要精读某代用 `mode="readme"`，随时可用 `mode="checkout"` 把历史代码完整拷贝到本地 `.greatwall_donors/<nid>/` 自由修改运行。'
        )
    if goal_md:
        parts.append(f"### 子题目标与完成判据（全卷原文）\n{goal_md}")
    if instruments_md:
        parts.append(f"### 本子题活跃科研仪器（调跑前先查 INST 手册）\n{instruments_md}")
    if pre_cloned:
        mounts_md = "\n".join(f"- `{d}`" for d in pre_cloned)
        parts.append(f"### 伴随已预备的本地可写参考目录（可自由改动运行，不影响上游原件）\n{mounts_md}")
    if bkind == "HUMAN_SEEDED":
        parts.append("### 人类研究蓝图\n请先完整读取 `inputs/human_seed_blueprint.md`，再按当前任务验证其中的推导。")
    if guidance:
        parts.append(
            f"### 导师开局医嘱（{len(guidance)} 字 / 上限 {b['spawn_guidance']} 字；用于校准方向，不是强制路线）\n{guidance}"
        )
    if revision_hint:
        parts.append(revision_hint)

    if is_resuming_progress:
        if is_revise_slot:
            lead = (
                f'本退修短槽（node_id="{nid}"，模式 {rev_mode}，子题 {qid} 口径 v{spec_rev}）已从中断处恢复原有上下文与工作台：'
                "请直接承接中断前进度继续完成 `REVISION_TASK.md` 中未闭环的修订与验证，核验无误后输出逐条闭环清单并结束回合。"
            )
        else:
            lead = (
                f'本节点（node_id="{nid}"，子题 {qid} 口径 v{spec_rev}）已从中断处恢复原有上下文与工作台（历史记录、文件与权限均保留）：'
                "请直接承接中断前的研究、评测或稿件收口继续推进。"
            )
    elif is_revise_slot:
        if rev_mode == "SALVAGE":
            lead = (
                f'本节点（node_id="{nid}"，子题 {qid} 口径 v{spec_rev}）为废稿打捞短槽（SALVAGE）：'
                "请立即通读根目录 `REVISION_TASK.md`，将审稿人指出的独立局部引理/反例/方法从原稿剥离并补足独立证明与验证，"
                "整理为边界自洽的独立小论文放入 `papers/<slug>/`（绝不依赖原废稿失效结论）；核验通过（或确认无法独立成立）后立即汇报清单并结束回合。"
            )
        else:
            lead = (
                f'本节点（node_id="{nid}"，子题 {qid} 口径 v{spec_rev}）为定点退修短槽（FIX）：'
                "请立即通读根目录 `REVISION_TASK.md`，只围绕 Stage 2 锁定的 1–3 条核心硬伤补齐证明/对照/复跑验真并更新 `papers/<slug>/`"
                "（勿另起炉灶或扩写无关新定理）；全部闭环或实证确认无解后，立即汇报逐条修改闭环清单并自然结束回合。"
            )
    elif bkind == "SYNTHESIS":
        lead = (
            f'请面向子题 {qid}（node_id="{nid}"，口径 v{spec_rev} · 跨树合体分支 SYNTHESIS）开展探索：'
            f'先调 `get_library_overview(question_id="{qid}")` 与 `pull_lineage(mode="tree")` 摸清双亲路线与任务边界；'
            "本地预拉取或 `checkout` 的代码目录均可自由修改运行；前 37% 上下文期间你可直接查阅本分支及双亲学派历史仓库与双亲已发表 L3，"
            "请聚焦验证真正超越任一单边母树的新耦合机制，到 37% 水位与导师讨论后解锁全馆资料。"
        )
    else:
        lead = (
            f'请面向子题 {qid}（node_id="{nid}"，口径 v{spec_rev}）开展探索：'
            f'先调 `get_library_overview(question_id="{qid}")` 与 `pull_lineage(mode="tree")` 摸清题目目标与本学派既有积累；'
            "本地预拉取或 `checkout` 的历史仓库均可自由读写，并随时可用 `git status / git diff` 核对改动；"
            "前 37% 上下文依托本学派谱系、`inputs/` 与外部文献 [R###] 独立攻坚，到 37% 与科研导师交流后解锁全馆其他学派的 L2/L3 与专题综述。"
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
            f'阶段 PRE_SPAWN（node_id="{nid}" | branch_id="{bid}" | question_id="{qid}" | branch_kind="{bkind}"）',
            tpl or "### 阶段任务书：开局准备（PRE_SPAWN）",
            "---",
            f'请先调用 `get_companion_context(branch_id="{bid}", node_id="{nid}", mode="PRE_SPAWN")` 查阅本树演化树图、父代微仓库、待融合供体、兄弟在途占坑、审稿反馈与委任状；'
            f'按需使用 `pull_lineage(node_id="{nid}", mode="checkout", target_node_id="...")` 为探索者准备本地可写参考副本（无需硬塞则刻意留白）；'
            f'最后调用 `save_spawn_guidance(branch_id="{bid}", node_id="{nid}", focus_guidance_md="...", active_claim_md="...")` 提交不超过 {b["spawn_guidance"]} 字的清晰科研医嘱与占坑声明。',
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
    """1:1 还原 `pair_lifecycle.js:154-222` 按 `MAIN / REVISE / CRASH` 精准分段注入 `companion_handoff.md`。"""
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
            f'阶段 CRASH_RECOVERY（node_id="{nid}" | branch_id="{bid}" | 中断原因：{interrupt_reason or "unknown"}）',
            section_md or "### 阶段任务书：异常中断抢救（CRASH_RECOVERY）",
            "---",
            "### 中断前行为时间线摘要",
            latest_blackbox or "（无额外轨迹，请直接以工作台工件与 `.greatwall_trace/INDEX.md` 及客观观测为准）",
            f'请调用 `get_companion_context(branch_id="{bid}", node_id="{nid}", mode="CRASH_RECOVERY")` 核查 `worktree_inventory` 与正式观测：'
            "只要存在有价值的推导、实验数据或代码产物即设 `is_empty_crash=false` 抢救封存；确无有效成果才设 `is_empty_crash=true`，最后调 `submit_node_handoff` 落库。",
        ]
    elif is_revise:
        tail_rule = (
            "- **本单为 `SALVAGE` 废稿打捞**：若已抽取出独立成立、自测通过的小论文，将其填入 `manuscript_submissions` 且**留空 `revises_review_id`**"
            "（内核会自动关联 `salvaged_from_review_id`、新开独立稿件谱系并重走 Stage 1）；若经验证确无可抢救的独立价值，留空 `manuscript_submissions` 并在 `readme_md` 写明原因（原稿已入 L2，绝不重复写库）。"
            if rev_mode == "SALVAGE"
            else f'- **本单为 `FIX` 定点退修**：若 Stage 2 硬伤已逐条修完并复跑自测通过，在 `manuscript_submissions` 中填入匹配的 **`revises_review_id="{target_rid or "<target_review_id>"}"`** 重投（系统将跳过 Stage 1 直通 Stage 2 红队复验）；若实证确认硬伤在当前框架下确不可修通，留空 `manuscript_submissions` 并在 `readme_md` 坦诚写明原因。'
        )
        parts = [
            f'阶段 HANDOFF_SEAL【独立退修叶子收尾 · 模式 {rev_mode}】（node_id="{nid}" | branch_id="{bid}"'
            + (f' | target_review_id="{target_rid}"' if target_rid else "")
            + (f" | 原因：{interrupt_reason[:72]}" if interrupt_reason else "")
            + "）",
            section_md or "### 阶段任务书：退修叶子交班（HANDOFF_SEAL · REVISE）",
            "---",
            "### 退修专员交班摘要",
            eff_summary or "（请直接对照工作台根目录 `REVISION_TASK.md` 与修改后的 `papers/<slug>/` 核对）",
            f'请先调用 `get_companion_context(branch_id="{bid}", node_id="{nid}", mode="HANDOFF_SEAL")` 核对 `worktree_inventory` 与 `REVISION_TASK.md`，随后调用 `submit_node_handoff` 极简收尾：',
            tail_rule,
            "- 退修节点是纯叶子：禁止派生主线前沿工单，也不要改动树状态。",
        ]
    else:
        parts = [
            f'阶段 HANDOFF_SEAL（node_id="{nid}" | branch_id="{bid}"'
            + (f" | 原因：{interrupt_reason[:72]}" if interrupt_reason else "")
            + "）",
            section_md or "### 阶段任务书：主线清醒交班（HANDOFF_SEAL · MAIN）",
            "---",
            "### 探索者亲笔科研遗嘱",
            eff_summary or "（请直接依据工作台文件与正式观测记录核对）",
            "### 探索者退场前行为时间线摘要",
            latest_blackbox or "（详见工作区 `.greatwall_trace/INDEX.md`）",
            f'请先调用 `get_companion_context(branch_id="{bid}", node_id="{nid}", mode="HANDOFF_SEAL")`，'
            '先看回执里带父子 `[NEW/MODIFIED/UNCHANGED]` 增量标注与本地 `git_status_short` 的 `worktree_inventory`（勿对根目录盲调 `glob("**/*")`），'
            "按上述任务书筛好 `curated_packages`、写清 `about_md / topics / readme_md`、按宁缺毋滥原则提交 0–2 条高质量 `proposed_frontier_leads` 与按需送审 `manuscript_submissions`，最后调用 `submit_node_handoff` 原子封存落库。",
        ]
    if extra_instruction:
        parts.append(f"### 额外说明\n{extra_instruction}")
    return "\n\n".join(parts)


def build_reflect37_ask_prompt(node: dict[str, Any], *, index_markdown: str = "", latest_blackbox: str = "") -> str:
    """1:1 还原 `reflect_dialogue.js:53-99`：完整 `companion_reflect_37.md` + 完整 `INDEX.md`（零 `[:2800]` 截断）。"""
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
                "### 探索者 0%–37% 研究轨迹目录（`.greatwall_trace/INDEX.md`）",
                '探索者此刻已暂停在只读态，完整无损对话与动作轨迹已导出至当前工作台 `.greatwall_trace/trace.md`（切勿一次性全量读入）。请先浏览下方目录摸清整体脉络，再按行号精准精读最关键的推导、反常输出与末段进展：',
                index_markdown.strip(),
            ]
        )
    else:
        trace_section = "\n\n".join(
            [
                "### 探索者 0%–37% 轨迹摘要（兜底）",
                latest_blackbox or "（暂无轨迹，请直接结合 `get_companion_context` 返回的观测与 `worktree_inventory` 诊断）",
            ]
        )
    return "\n\n".join(
        [
            f'阶段 REFLECT_37 · 第 1 轮研讨发问（node_id="{nid}" | branch_id="{bid}" | question_id="{qid}"）',
            tpl or "### 阶段任务书：37% 科研同行研讨",
            "---",
            trace_section,
            "---",
            f'请先调用 `get_companion_context(branch_id="{bid}", node_id="{nid}", mode="REFLECT_37")` 获取最高题面目标、本树立树方向、工作台增量清单 `worktree_inventory` 与 2 维博导反思视角，并按需抽读 `.greatwall_trace/trace.md` 关键段落与 1–2 个核心文件。',
            "本轮为第 1 轮发问（暂未挂载解锁工具）：请以经验丰富、严谨而友善的资深科研导师口吻，直接面向探索者提出 **1–2 个切中隐含假设、核心瓶颈或机制验证要害的启发式问题**（单轮倡导 <=1,500 字，只启发追问不直接下结论），等待探索者本人回答。",
        ]
    )


def build_reflect37_explorer_prompt(round_idx: int, question: str) -> str:
    if round_idx == 1:
        return (
            f"【37% 科研同行研讨（第 {round_idx} 轮）· 只读纯文本对话】你的科研导师刚审阅了你前 37% 的工作并提出以下启发问题"
            "（当前临时锁定只读态，请勿改码或调终端，直接坦诚作答、讲清你的隐含假设、判断依据与不确定处，倡导 <=1,500 字；讨论结束后将自动解锁全馆资料）："
            f"\n\n{question}"
        )
    return (
        f"【37% 科研同行研讨（第 {round_idx} 轮追问）· 只读纯文本对话】导师结合你上一轮的回答继续追问"
        "（当前保持只读纯文本讨论，请继续坦诚深入回应，倡导 <=1,500 字）："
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
                f"阶段 REFLECT_37 · 最终收口解锁（已达第 {round_idx}/{max_rounds} 轮对话）：",
                history_md,
                f'请立即基于以上完整问答与本节点固定抽中的 2 个反思视角，调用 `record_reflection_and_unlock_pull(node_id="{node_id}", turns=[...], verdict_3state="PIVOT_CONSTRUCTIVE_BET|SUFFICIENT_EVIDENCE|MINIMAL_EXPERIMENT_NEXT|NEED_CONTROL_GROUP", diagnosis_summary_md="...")` 落库并解锁全馆查阅权限（抽中的 2 个反思维度由系统自动固化登记，无需自选）！',
            ]
        )
    return "\n\n".join(
        [
            f"阶段 REFLECT_37 · 审阅第 {round_idx} 轮回答（当前进度 {round_idx}/{max_rounds} 轮）：",
            history_md,
            f'- **若本轮问答已触及本质并达成清晰认知（常见为 1–2 轮）**：请直接调用 `record_reflection_and_unlock_pull(node_id="{node_id}", turns=[...], verdict_3state="...", diagnosis_summary_md="...")` 落库解锁全馆（本节点固定抽中的 2 个反思维度由系统自动绑定）；',
            f"- **若探索者的回答中暴露出关键盲区、仍需继续深挖 1 轮（最多至第 {max_rounds} 轮）**：暂不调用解锁工具，直接输出你的下一轮聚焦追问纯文本（倡导 <=1,500 字），宿主会自动转发给探索者继续对话。",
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
        diag_line = f"- 导师研讨纪要：{diagnosis_summary_md.strip()}\n" if diagnosis_summary_md.strip() else ""
        body = (
            f"{waterline_banner}科研导师已完成 37% 同行研讨，并为你解锁全馆其他学派的 L2/L3 论文与专题综述！\n"
            f"{diag_line}"
            f'请调 `get_library_overview(question_id="{question_id}")` 浏览全馆目录，再按编号调 `get_library_entry` 把需要的条目拷贝到本地可写目录 `.greatwall_library/<ID>/` 直接阅读或做对照实验；'
            '也可用 `pull_lineage(mode="tree"|"readme"|"checkout")` 核对本学派已有进展。\n'
            "借他山之石、守自己主线：善用他派已证引理和反例边界来校准判断，但不盲目放弃本学派的独特路线。"
        )
    else:
        body = f"{waterline_banner}37% 研讨暂未完成服务端全馆解锁，请先基于当前工作区与外部文献继续推进实质研究。"
    return body + (advisor_notes or "")


def build_holiday62_turn1_prompt(*, pct_label: str, card_prompt: str) -> str:
    """1:1 还原 `context_holiday.js:24-35` 夜科学第一拍脱锚心理学提示词。"""
    return "\n".join(
        [
            f"【{pct_label} 夜科学绿洲 · 第一拍：彻底放空与脱锚漫游（无工具纯思考回合）】",
            "你现在进入了一段与日常实验彻底隔开的“夜科学绿洲”。本阶段暂停写码、终端、评测，也暂不提交任何表单或工具——此刻没有任何分数压力、没有严谨性审查，也没有收官催促。所有半成品念头和听起来荒诞的猜想在这里都绝对安全。",
            "",
            "请先做一个刻意的“脱锚动作”：**暂时忘掉工作台里的脚本文件名、变量名、参数常数以及最近那几张误差表格**。把你眼前卡住的科研困境剥离到最干净的抽象骨架，像给一位外行朋友讲故事或做跨学科类比那样重新看待它。",
            "",
            "### 本次夜科学启发卡",
            card_prompt or "（尝试将当前困境映射到另一个毫不相干的物理/生物/经济学机制中，寻找结构同构。）",
            "",
            "### 第一拍漫游指引（只发散，不评判）",
            "顺着上面的启发卡，用“是的，而且……”（Yes, and...）的即兴心态，自由放出 **2–3 个互相不同、甚至听起来有些大胆荒诞的新设想、隐喻或异学科机制移植**。本回合请刻意悬置你平时挑刺挑错的“日科学批判大脑”，别急着证明它们行不行、也别急着把它们拉回当前正在修的代码——先让念头自由长出来。",
        ]
    )


def build_holiday62_turn2_prompt() -> str:
    """1:1 还原 `context_holiday.js:36-42` 夜科学第二拍单机制翻译与赌注结晶提示词。"""
    return "\n".join(
        [
            "【夜科学绿洲 · 第二拍：机制翻译与赌注结晶（已解锁 `submit_holiday_bet`）】",
            "现在请回头欣赏你在第一拍放出来的那几个野想法，像把梦境翻译成实验草图一样，完成一次干净的“夜科学 → 日科学”翻译：",
            "1. 从中挑出 **1 个最违背当前群体默认前提、也最让你自己觉得“如果成立就太有意思了”的核心设想**（宁可只移植一个干净锋利的底层机制，绝不把五六个技巧硬拼成缝合怪）；",
            "2. 调用 `submit_holiday_bet(anomaly_or_analogy_md, testable_hypothesis_md, falsification_experiment_md)`，清晰写下它的跨界类比或反常源头、精确的可检验科学猜想，以及一个廉价透明的最小检验思路；",
            "3. **请彻底放松心态**：这个夜科学赌注完全可以是留给下一代或跨学派研讨会的独立火种（不一定非要塞进本代收尾），哪怕未来被证伪也是高价值的探索资产。**收到 `submit_holiday_bet` 成功回执后请立即简短收束并结束本回合**（切勿在当前只读回合尝试写码或调终端），本回合结束瞬间系统即自动恢复全部工作区写权限与终端并开启正式复工回合。",
        ]
    )


def build_post_holiday_continue_prompt(waterline_banner: str) -> str:
    return (
        f"{waterline_banner}已结束 62% 自由探索休假并恢复写码与评测权限。动手落地前，"
        "若本代尚未对照全馆最新专题综述 `[SURVEY-###]` 或其他学派 `CORE L3 / [L2]` 核对关键前提与已证禁区，"
        "建议顺手调一次 `get_library_overview` 对拍；随后稳步推进后半段核心验证与收口。"
    )


def build_handoff85_turn1_reflect_prompt() -> str:
    """1:1 还原 `pair_lifecycle.js:682-690`：85% 终局第一拍只读停笔自省。"""
    return "\n\n".join(
        [
            "【85% 终局第一拍 · 停笔自省（只读纯思考，本拍暂不写正式遗嘱）】",
            "你的工作台现已切入只读态，这一代的写码与实验到此为止。请先彻底放下最后几步的代码细节、报错和表格，给自己一个安静的停顿，从高处回望你这一代的整个研究历程：",
            "1. 抛开表面进度与分数涨跌，这一代你真正看穿了这个课题哪一块以前不知道的底牌？你脑中那幅尚未完全写进论文、却最宝贵的“工作直觉（Working Intuition）”长什么样？",
            "2. 诚实地照一次镜子：这一代里，哪一段忙碌其实是躲在安全区或路灯下打转？如果给你一次重来的机会，你会果断砍掉哪块投入，转而去赌哪一个更大胆的方向？",
            "3. 还有哪些中途冒出来的野念头、未竟的独立子问题（Open 问题种子）、62% 夜科学的余烬，或者只是差一口气没打通的旧路线，如果今天你不亲手说出来，就会彻底随你消失？",
            "4. 请完成身份切换——从下一拍起，你不再是执行者，而是下一代素未谋面研究者的导师。想想你想把怎样的眼界、火种和研究胆识交到他手里。",
            "请坦诚、自由地写出你对这一代科研生涯的复盘思考（无需套用任何固定表格）。",
        ]
    )


def build_handoff85_turn2_will_prompt() -> str:
    """1:1 还原 `pair_lifecycle.js:691-699`：85% 终局第二拍只读导师落墨《亲笔传灯遗嘱》。"""
    return "\n\n".join(
        [
            "【85% 终局第二拍 · 导师落墨：亲笔《传灯遗嘱》（只读收官回合）】",
            "带着刚才沉淀好的清醒认识，现在请你以**下一代导师**和**本代全部思想资产第一负责人**的身份，为素未谋面的接班人写下正式《传灯遗嘱》（你退场后，伴随导师会直接承接这份遗嘱整理微仓库与交接给下一代）：",
            "1. **工作直觉与本代真知**：概括本代最扎实的推进、核心文件入口与有效 `[Obs-###]`，并把难以写进冰冷代码里的核心工作直觉、结构图像和最值得深挖的反常线索讲透；",
            "2. **失败解剖与“复活条件”**：如实记录本代排除、降级或半途搁置的尝试——写清究竟是底层机制真失效还是当前实现/前提太死，并标明在什么新条件或新视角下值得让它死灰复燃；",
            "3. **给下一代的头号构造性赌注（回答机会成本）**：如果下一代只有一个完整班次，你最建议他**直接构造什么新机制或联合松弛哪些耦合前提**？说清机会成本，把“怎么动手”的自由完整留给后人，不为后代设置“先不改策略只跑归因账本”的保守门槛；",
            "4. **亲手整理的未竟火种库（Open 种子 + 夜科学余烬 + 跨派线索）**：不要全指望伴随或研讨会代劳——亲自列出 1–3 条本代无暇验证但值得挂进全院 Open 池的独立子问题、夜科学延伸火花，或值得跨学派碰撞的新思路（如果本支路确已挖透或收敛，也请在此坦诚说明）；",
            "5. **临别品味嘱托**：用 2–4 句老教授赠言，提醒接班人在这条路上最该警惕哪种“看似严谨实则平庸”的诱惑，以及应当守住怎样的科研胆识与品味。",
        ]
    )


def build_handoff_empty_retry_prompt() -> str:
    return (
        "上一拍未收到你的文字遗嘱（当前为纯文本只读收官回合，不会触发写工具）。"
        "请以导师身份直接输出亲笔《传灯遗嘱》（工作直觉与真知 / 失败解剖与复活条件 / 头号构造性赌注与机会成本 / 未竟火种库 / 临别品味嘱托），写完即封存。"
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
            f"【温和退场 · 只读清醒交班】节点被温和退场（{str(reason)[:72]}）回收，但本代成果绝不作废："
            "请只读列出已完成的客观事实、绑定观测编号、产物路径与一句留给下一代的前沿遗嘱，随后由伴随导师完成 HANDOFF_SEAL 封存。"
        )
    if kind == "early":
        return (
            "【人类授权提前交班 · 只读文本回合】已锁定只读态，请亲笔总结本代客观成果、已证实死胡同与留给下一代的《科研遗嘱》，写完即退场封存。"
        )
    if kind == "revise":
        target_action = "独立打捞送审" if rev_mode == "SALVAGE" else "重投 Stage 2 盲审"
        return (
            f"【退修短槽（{rev_mode}）· 只读交班摘要】已锁定只读态（请勿改码或写文件），请简洁明确地向伴随导师汇总："
            "(1) 已修订或新整理的 `papers/<slug>/` 稿件路径与核心改动；"
            "(2) 对照 `REVISION_TASK.md` 逐条审稿意见的闭环状态与绑定正式观测编号；"
            f"(3) 是否已满足{target_action}条件（或确认哪条在当前框架下确不可成立）。写完即交由伴随封存。"
        )
    return build_handoff85_turn2_will_prompt()
