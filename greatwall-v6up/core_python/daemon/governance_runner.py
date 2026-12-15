"""GreatWall v0.5 中观治理执行引擎（`daemon/governance_runner.py`）。

1:1 零缩水还原原版 `dsh_plugin/lib/orchestrator/{dispatch_stage1,dispatch_stage2,dispatch_stage3}.js`
与 `runtime/effects_consumer.js` 的全部中观治理闭环：
1. 颠倒双盲审 Stage 1（`library_verifier_s1`）：唯一消费 `RoleViewSpec(stage="S1")`（`NONE` + 5 个初筛工具互斥），
   Assume-True 价值横评 + 分页读全来稿 + 对照馆藏（清 #15）；
2. 颠倒双盲审 Stage 2（`library_verifier_s2`）：唯一消费 `RoleViewSpec(stage="S2")`（`WORKSPACE_RW` + 5 个红队工具互斥），
   确定性会话 ID `gw_ver_<wsTag>_<reviewId>` 支持断线 resume，含退修核对 `previous_revision_requests` /
   `submission/INCREMENTAL_DIFF.md` 与 `REFUTED + salvage_target_md` 零破盲打捞（清 #15）；
3. 异构避让（`_author_avoid_set`）：正确读 `source_node_id / author_node_id / node_id` 与
   `review_author_model / node_explorer_model` 且兼容 `provider / harness`（清 #27）；
4. `external_surveyor`：区分 Stage 1 开局多流派建卡（零截断全卷目标 + 经典界 + >=3 正交现代流派）与
   Stage 2 查新单响应（正确读 `req_id / topic_query / reason / deepen_ref_id`，清 #15, #19）；
5. `works_engineer`：区分 Stage 1 初始仪器锻造与 Stage 2 熔断/工单/重评，强校验工具回执（清 #30）；
6. `library_chronicler`：完整还原会后全景地形图（四要素、严禁流水账）vs 按需专题综述双路径，透传全部字段（清 #14, #29）；
7. 全院统一 420s 流式静止看门狗（`TurnLivenessPolicy`），彻底消灭硬编码整轮短墙钟。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from ..mcp_server.control_plane_dispatch import dispatch_control_call, run_readonly_query
from ..mcp_server.db_schema import resolve_storage_paths
from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from ..runtime.contracts import resolve_role_view
from ..runtime.hardening import redact_sensitive_text
from ..runtime.liveness import DEFAULT_IDLE_TIMEOUT_SEC, TurnLivenessPolicy
from .driver_router import MultiHarnessRouter


class GovernanceRunner:
    """中观治理全闭环执行器（颠倒双盲审 S1/S2、外藏采编、仪器科、双路径综述与 Stage 3 终签）。"""

    def __init__(
        self,
        *,
        workspace_root: str | Path,
        router: MultiHarnessRouter,
        gateway: SessionMcpGateway,
        idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self._ws = Path(workspace_root).resolve()
        self._ws_tag = hashlib.sha256(str(self._ws).encode("utf-8")).hexdigest()[:8]
        self._router = router
        self._gw = gateway
        self._liveness = TurnLivenessPolicy(idle_timeout_sec=float(idle_timeout_sec or DEFAULT_IDLE_TIMEOUT_SEC))
        self._log = on_log or (lambda _m: None)

    def _cp(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        res = dispatch_control_call(method, {"workspace_root": str(self._ws), **params})
        return res if isinstance(res, dict) else {"ok": False, "error": str(res)}

    def _author_avoid_set(self, review_id: str, author_node_id: str = "") -> set[tuple[str, str]]:
        """查询投稿作者节点绑定的 (harness, model)，让盲审红队尽可能采用异构模型（清 #27）。"""
        avoid: set[tuple[str, str]] = set()
        if not author_node_id and not review_id:
            return avoid
        rc = self._cp("control_plane/get_model_routing_context", {"node_id": author_node_id, "review_id": review_id})
        data = rc.get("data") if isinstance(rc.get("data"), dict) else {}
        for key in ("review_author_model", "node_explorer_model", "author_binding", "node_binding"):
            binding = data.get(key)
            if isinstance(binding, dict):
                h = str(binding.get("harness") or binding.get("provider") or "").strip().lower()
                m = str(binding.get("model") or "").strip().lower()
                if h:
                    avoid.add((h, m))
        return avoid

    def run_stage1_triage(self, item: dict[str, Any]) -> dict[str, Any]:
        """颠倒双盲审 Stage 1：零沙箱、零本地工具、纯 MCP 分页编辑部价值横评（清 #15, #27）。"""
        review_id = str(item.get("review_id") or "")
        qid = str(item.get("question_id") or "")
        author_node = str(item.get("source_node_id") or item.get("author_node_id") or item.get("node_id") or "")
        avoid = self._author_avoid_set(review_id, author_node)
        sid = f"gw_tri_{review_id}_{int(time.time())}"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        view = resolve_role_view("library_verifier_s1", stage="S1")

        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_verifier",
            prompt_variant="library_verifier_s1",
            cwd=neutral_cwd,
            seed_key=f"s1:{review_id}",
            review_id=review_id,
            question_id=qid,
            stage="S1",
            view=view,
            avoid_models=avoid,
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"请执行审稿单 `{review_id}`（子题 `{qid}`）的 Stage 1 编辑部价值横评：\n"
                f'1. 调用 `get_triage_manuscript_and_peers(review_id="{review_id}")` 读全来稿（若 `paper_has_more=true` 按 `next_paper_offset` 翻页）并对照同题现有馆藏；必要时用 `get_library_overview / get_library_entry` 核实查重。\n'
                "2. 完成价值与增量判断后，调用 `submit_stage1_triage_decision` 提交裁决并结束本会话。"
            )
            res = drv.run_turn(handle, prompt, liveness=self._liveness)
            sigs = self._gw.drain_turn_signals(sid)
            submitted = any(s.get("tool") == "submit_stage1_triage_decision" and s.get("ok") for s in sigs)
            if not submitted and res.ok:
                drv.run_turn(
                    handle,
                    "当前还未收到 `submit_stage1_triage_decision` 的成功回执，请调用该工具完成 Stage 1 裁决落盘。",
                    liveness=self._liveness,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                submitted = any(s.get("tool") == "submit_stage1_triage_decision" and s.get("ok") for s in sigs2)
            return {
                "ok": submitted,
                "review_id": review_id,
                "harness": handle.harness,
                "reply": (res.assistant_text or "")[:600],
                "transient_network": res.stop_reason in ("timeout", "idle_timeout", "network_error", "stream_idle_timeout", "transient_error"),
            }
        finally:
            self._router.close_role_session(drv, handle, archive=True)

    def run_stage2_blind_verify(self, item: dict[str, Any]) -> dict[str, Any]:
        """颠倒双盲审 Stage 2：空白双区盲化沙箱实跑打假（确定性会话 ID 支持断线 resume，清 #15, #27）。"""
        review_id = str(item.get("review_id") or "")
        qid = str(item.get("question_id") or "")
        author_node = str(item.get("source_node_id") or item.get("author_node_id") or item.get("node_id") or "")
        avoid = self._author_avoid_set(review_id, author_node)
        staged = self._cp("control_plane/stage_blind_sandbox", {"review_id": review_id, "reuse_if_ready": True})
        if not staged.get("ok"):
            return {"ok": False, "review_id": review_id, "error": str(staged.get("error") or "stage_blind_sandbox_failed")}
        sdata = staged.get("data") if isinstance(staged.get("data"), dict) else staged
        path = str(sdata.get("sandbox_dir") or sdata.get("sandbox_abs_path") or "").strip()
        sandbox_dir = Path(path)
        if not path or not sandbox_dir.is_absolute() or not sandbox_dir.is_dir():
            return {"ok": False, "review_id": review_id, "error": f"无效盲审沙箱路径: {path}"}

        # 确定性会话 ID `gw_ver_<wsTag>_<reviewId>`：遇断线或重启可原生 resume 保红队验算上下文
        sid = f"gw_ver_{self._ws_tag}_{review_id}"
        resume_ref = self._router.get_resumable_ref(sid)
        view = resolve_role_view("library_verifier_s2", stage="S2")
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_verifier",
            prompt_variant="library_verifier_s2",
            cwd=sandbox_dir,
            seed_key=f"s2:{review_id}",
            review_id=review_id,
            question_id=qid,
            stage="S2",
            view=view,
            avoid_models=avoid,
            resume_ref=resume_ref,
        )
        keep_for_resume = bool(item.get("keep_sandbox_on_revision", False))
        transient_net = False
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"请对审稿单 `{review_id}`（子题 `{qid}`）执行 Stage 2 双盲沙箱实证验真（沙箱路径：`{sandbox_dir}`）：\n"
                f'1. 调用 `get_blind_verify_sandbox(review_id="{review_id}")` 获取待验命题与上下文，在当前双盲沙箱内独立复算核查（如需核验稿件引用的前置馆藏，用脱敏 `get_library_overview / get_library_entry` 查阅）。\n'
                "2. 核验完成后，调用 `submit_stage2_verify_verdict` 提交证据账本与最终裁决。"
            )
            res = drv.run_turn(handle, prompt, liveness=self._liveness)
            transient_net = res.stop_reason in ("timeout", "idle_timeout", "network_error", "stream_idle_timeout", "transient_error")
            sigs = self._gw.drain_turn_signals(sid)
            submitted = any(s.get("tool") == "submit_stage2_verify_verdict" and s.get("ok") for s in sigs)
            if not submitted and res.ok:
                drv.run_turn(
                    handle,
                    "当前还未收到 `submit_stage2_verify_verdict` 的成功回执，请调用该工具完成 Stage 2 裁决落盘。",
                    liveness=self._liveness,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                submitted = any(s.get("tool") == "submit_stage2_verify_verdict" and s.get("ok") for s in sigs2)
            if not submitted:
                keep_for_resume = True
            return {
                "ok": submitted,
                "review_id": review_id,
                "harness": handle.harness,
                "verdict": "submitted" if submitted else "incomplete",
                "transient_network": transient_net,
            }
        except Exception:
            keep_for_resume = True
            raise
        finally:
            self._router.close_role_session(drv, handle, archive=(not keep_for_resume))
            if not keep_for_resume:
                try:
                    paths = resolve_storage_paths(str(self._ws), create_dirs=False)
                    if paths["db_path"].is_file():
                        def _q_rev(c: Any) -> str:
                            row = c.execute("SELECT review_status FROM review_queue WHERE review_id=?", (review_id,)).fetchone()
                            return str(row["review_status"]) if row else ""
                        cur_st = run_readonly_query(paths["db_path"], _q_rev)
                        if cur_st in ("STAGE2_BLIND_VERIFY", "STAGE2_UNBLIND"):
                            keep_for_resume = True
                except Exception:
                    pass
            if not keep_for_resume:
                try:
                    self._cp("control_plane/cleanup_blind_sandbox", {"review_id": review_id})
                except Exception:
                    pass

    def run_external_surveyor(self, task: dict[str, Any]) -> dict[str, Any]:
        """全院唯一联网采编员：零院内文件工具，区分 Stage 1 开局多流派建卡与 Stage 2 查新响应（清 #15, #19）。"""
        req_id = str(task.get("req_id") or task.get("request_id") or task.get("id") or int(time.time()))
        is_stage1_init = bool(task.get("is_stage1_init")) or req_id == "stage1_init"
        sid = f"ext_surv_{req_id}_{int(time.time())}"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        view = resolve_role_view("external_surveyor", phase="NORMAL")

        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="external_surveyor",
            cwd=neutral_cwd,
            seed_key=f"surveyor:{req_id}",
            view=view,
        )
        try:
            self._gw.drain_turn_signals(sid)
            if is_stage1_init:
                req_qs = task.get("required_questions") or []
                full_goal = str(task.get("goal_and_completion_md") or task.get("query_md") or "").strip()
                prompt = (
                    f"### 公开研究课题背景\n{full_goal}\n\n"
                    f"本次为 Stage 1 开局外藏建设，目标子题为 `{json.dumps(req_qs, ensure_ascii=False)}`。"
                    '请先调用 `get_survey_requests(question_id="ALL")` 核对最新裁决与时间线边界，'
                    "再使用 `query_academic_sources` 检索一手权威文献（覆盖经典基础界限及至少三条彼此正交的代表性学术流派），"
                    "调用 `publish_external_literature_card` 逐张建卡入库。"
                )
            else:
                req_ids = task.get("req_ids") if isinstance(task.get("req_ids"), list) else [req_id]
                topic_q = str(task.get("topic_query") or task.get("query_md") or task.get("topic") or "").strip()
                reason = str(task.get("reason") or "").strip()
                deepen = str(task.get("deepen_ref_id") or "").strip()
                detail_lines = [f"- 待办查新单：`{json.dumps(req_ids, ensure_ascii=False)}`"]
                if topic_q:
                    detail_lines.append(f"- 检索主题：{topic_q}")
                if reason:
                    detail_lines.append(f"- 查新动因：{reason}")
                if deepen:
                    detail_lines.append(f"- 深化已有文献卡：`{deepen}`")
                prompt = (
                    "### 外部文献查新任务\n"
                    + "\n".join(detail_lines)
                    + '\n\n请先调用 `get_survey_requests(question_id="ALL")` 核对详情与时间线红线，再检索一手权威来源并通过 '
                    "`publish_external_literature_card` 逐张发布文献卡（如确无公开文献或越界则提交 `UNAVAILABLE_REPORT` 结案）。"
                )
            res = drv.run_turn(handle, prompt, liveness=self._liveness)
            sigs = self._gw.drain_turn_signals(sid)
            published = any(s.get("tool") == "publish_external_literature_card" and s.get("ok") for s in sigs)
            if not published and res.ok:
                drv.run_turn(
                    handle,
                    "当前还未收到 `publish_external_literature_card` 的成功回执，请调用该工具发布文献卡或提交 `UNAVAILABLE_REPORT` 结案。",
                    liveness=self._liveness,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                published = any(s.get("tool") == "publish_external_literature_card" and s.get("ok") for s in sigs2)
            return {"ok": published, "task_id": req_id, "reply": (res.assistant_text or "")[:600]}
        finally:
            self._router.close_role_session(drv, handle, archive=True)

    @staticmethod
    def _sync_readonly_inputs_into_bench(ws_root: Path, bench_dir: Path) -> bool:
        """将工作区公开只读 `inputs/` 投影进 `works_bench/inputs/`，消除跨目录拦截与壳绕路编码乱码（#40）。"""
        src_inputs = ws_root / "inputs"
        if not src_inputs.is_dir():
            return False
        dst_inputs = bench_dir / "inputs"
        try:
            shutil.copytree(
                src_inputs,
                dst_inputs,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"),
                dirs_exist_ok=True,
            )
            return True
        except Exception:
            return False

    def run_works_engineer(self, ticket: dict[str, Any]) -> dict[str, Any]:
        """仪器工程师：物理限定在 `works_bench/`，区分 Stage 1 锻造与 Stage 2 工单/熔断/重评（清 #30, #40）。"""
        tid = str(ticket.get("ticket_id") or ticket.get("id") or int(time.time()))
        is_stage1 = bool(ticket.get("is_stage1_init")) or tid == "stage1_init"
        bench = self._ws / "works_bench"
        bench.mkdir(parents=True, exist_ok=True)
        has_bench_inputs = self._sync_readonly_inputs_into_bench(self._ws, bench)
        inputs_hint = (
            "（课题公开输入文件已只读投影至当前目录 `inputs/` 下，请直接读取 `./inputs/...`，勿访问上级目录或 `worktrees/`）"
            if has_bench_inputs
            else "（严禁触碰 `worktrees/` 或访问工作台外路径）"
        )
        sid = f"works_{tid}_{int(time.time())}"
        view = resolve_role_view("works_engineer", phase="NORMAL")

        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="works_engineer",
            cwd=bench,
            seed_key=f"works:{tid}",
            view=view,
        )
        try:
            self._gw.drain_turn_signals(sid)
            if is_stage1:
                missing_insts = ticket.get("missing_initial_instruments") or []
                goal_md = str(ticket.get("goal_and_completion_md") or "").strip()
                if missing_insts:
                    prompt = (
                        f"### Parse 0 课题目标\n{goal_md}\n\n"
                        f"### 待就绪初始仪器清单\n```json\n{json.dumps(missing_insts, ensure_ascii=False, indent=2)}\n```\n\n"
                        f"Stage 1 初始仪器锻造：请先调 `get_works_engineering_queue(question_id=\"ALL\")`，"
                        "在 `works_bench/` 为声明的初始仪器逐一编写脚本、校准集以及结构化《仪器使用手册》"
                        "（`purpose_one_liner` + `usage_manual_md` 含接口契约、最小可跑样例与 `tracks` 指标词典），"
                        f"调用 `register_question_instrument` 完成激活{inputs_hint}。"
                    )
                else:
                    prompt = f"Stage 1 初始仪器核查：请调 `get_works_engineering_queue(question_id=\"ALL\")` 确认就绪后返回{inputs_hint}。"
            else:
                unhealthy = ticket.get("unhealthy_instruments") or []
                open_tkts = ticket.get("open_works_tickets") or []
                reval = ticket.get("pending_revalidation") or []
                ctx_parts: list[str] = []
                if unhealthy:
                    ctx_parts.append(f"### 连续报错熔断仪器\n```json\n{json.dumps(unhealthy, ensure_ascii=False, indent=2)[:2400]}\n```")
                if open_tkts:
                    brief_tkts = [{"ticket_id": t.get("ticket_id"), "type": t.get("ticket_type"), "instrument_id": t.get("instrument_id")} for t in open_tkts if isinstance(t, dict)]
                    ctx_parts.append(f"### 需处置工单列表\n```json\n{json.dumps(brief_tkts, ensure_ascii=False, indent=2)[:2000]}\n```")
                if reval:
                    ctx_parts.append(f"### Stage B 离线重评队列\n共 {len(reval)} 条待重评观测。")
                if not ctx_parts:
                    ctx_parts.append(f"### 工单详情\n{redact_sensitive_text(ticket)[:2500]}")
                prompt = (
                    "\n\n".join(ctx_parts)
                    + "\n\n请先调 `get_works_engineering_queue(question_id=\"ALL\")` 处理熔断仪器、"
                    "`EXPLOIT / DISCRIMINATOR / PAIN_POINT` 工单与 `pending_revalidation` 队列；"
                    f"仅在 `works_bench/` 以最小必要改动完成验证/升级{inputs_hint}；"
                    "每条处理完毕的工单须显式调用 `resolve_works_ticket` 结案。"
                )

            res = drv.run_turn(handle, prompt, liveness=self._liveness)
            sigs = self._gw.drain_turn_signals(sid)
            works_action_tools = {
                "register_question_instrument",
                "upgrade_instrument_with_calibration",
                "resolve_works_ticket",
                "recompute_stage_b_only",
            }
            acted = any(s.get("tool") in works_action_tools and s.get("ok") for s in sigs)
            return {"ok": bool(res.ok and (acted or not is_stage1)), "acted": acted, "ticket_id": tid, "reply": (res.assistant_text or "")[:600]}
        finally:
            self._router.close_role_session(drv, handle, archive=True)

    def run_topic_survey_chronicler(self, req: dict[str, Any]) -> dict[str, Any]:
        """1:1 还原动态综述双路径编年官（会后全景四要素禁流水账 vs 按需专题，清 #14, #29）。"""
        qid = str(req.get("question_id") or req.get("target_id") or "Q1").strip() or "Q1"
        req_id = str(req.get("request_id") or "").strip()
        conf_id = str(req.get("conference_id") or "").strip()
        survey_kind = str(
            req.get("survey_kind") or ("ON_DEMAND_TOPIC" if req_id else "POST_CONFERENCE_SYNTHESIS")
        ).strip().upper()
        topic_slug = str(req.get("topic_slug") or req.get("survey_key") or "global_landscape").strip() or "global_landscape"
        trigger = str(req.get("trigger_reason") or req.get("reason") or "WAVE_ADJUDICATED").strip()
        focus_md = str(req.get("focus_md") or req.get("prompt_md") or req.get("topic_md") or "").strip()
        seed_entries = req.get("seed_entry_ids") if isinstance(req.get("seed_entry_ids"), list) else []

        sid = f"gw-chron-{qid}-{topic_slug}-{int(time.time())}"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        view = resolve_role_view("library_chronicler", phase="NORMAL")

        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_chronicler",
            cwd=neutral_cwd,
            seed_key=f"chronicler:{qid}:{topic_slug}",
            conference_id=conf_id,
            question_id=qid,
            view=view,
        )
        try:
            self._gw.drain_turn_signals(sid)
            conf_arg = f', conference_id="{conf_id}"' if conf_id else ""
            req_arg = f', request_id="{req_id}"' if req_id else ""
            is_on_demand = survey_kind == "ON_DEMAND_TOPIC"

            if is_on_demand:
                seed_hint = f"；建议重点精读种子条目：`{json.dumps(seed_entries, ensure_ascii=False)}`" if seed_entries else ""
                writing_guidance = (
                    f"本次任务为**按需专题综述**（焦点：{focus_md or topic_slug}{seed_hint}）。"
                    "请围绕该科学子问题精读相关馆藏、外藏与已有综述，梳理不同路线的精确成立边界、等价关联与未闭合缺口。"
                )
            else:
                writing_guidance = (
                    "本次任务为**会后全景机理地形图**（写给刚解锁全馆的一线探索者，不写成给管理层看的会议流水账）。"
                    "请重点写透单篇目录看不出来的四块内容：跨学派概念翻译与等价对应、已确立可直接复用的底座与代码接口、"
                    "`[L2]` 反例的精确失效边界，以及对照原始题面尚缺的关键拼图与未探外藏线索。"
                )
                if focus_md:
                    writing_guidance += f"\n补充焦点：{focus_md}"

            prompt = (
                f"{writing_guidance}\n\n"
                f'请先调用 `get_chronicler_snapshot(question_id="{qid}"{conf_arg})` 拉取全局底图，再调用 `read_chronicler_items`（必要时配合 `read_conference_posts`）分批精读原文，'
                f'完成后调用 `publish_topic_survey(question_id="{qid}", topic_slug="{topic_slug}", survey_kind="{survey_kind}", ...{conf_arg}{req_arg}, trigger_reason="{trigger}")` 发布本篇综述。'
            )
            res = drv.run_turn(handle, prompt, liveness=self._liveness)
            sigs = self._gw.drain_turn_signals(sid)
            published = any(s.get("tool") in ("publish_topic_survey", "publish_archive_map") and s.get("ok") for s in sigs)
            if not published and res.ok:
                drv.run_turn(
                    handle,
                    f'当前还未收到 `publish_topic_survey(question_id="{qid}", topic_slug="{topic_slug}", ...)` 的成功回执，请调用该工具将综述发布落库。',
                    liveness=self._liveness,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                published = any(s.get("tool") in ("publish_topic_survey", "publish_archive_map") and s.get("ok") for s in sigs2)
            return {"ok": published, "survey_key": topic_slug, "question_id": qid, "reply": (res.assistant_text or "")[:600]}
        finally:
            self._router.close_role_session(drv, handle, archive=True)

    def run_stage3_export(self, *, delivery_mode: str = "FULL", extra_note: str = "") -> dict[str, Any]:
        """Stage 3 终稿冻结五件套导出：由零外网 `library_chronicler` 调 `export_stage3_final_delivery`。"""
        sid = f"stage3_export_{int(time.time())}"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        view = resolve_role_view("library_chronicler", phase="NORMAL")

        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_chronicler",
            cwd=neutral_cwd,
            seed_key=f"stage3:export:{delivery_mode}",
            view=view,
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"### Stage 3 终稿冻结交付包导出（`delivery_mode={delivery_mode}`）\n"
                + (f"### 盲审终核退修意见\n{extra_note}\n\n" if extra_note else "")
                + '请先调用 `get_chronicler_snapshot(question_id="ALL")` 与 `read_chronicler_items` 核对全部入选 L3 的精确成立边界与 L2 反例前提，'
                f'完成总报告后调用 `export_stage3_final_delivery(delivery_mode="{delivery_mode}", ...)` 导出不可变冻结包。'
            )
            res = drv.run_turn(handle, prompt, liveness=self._liveness)
            sigs = self._gw.drain_turn_signals(sid)
            exported = any(s.get("tool") == "export_stage3_final_delivery" and s.get("ok") for s in sigs)
            if not exported and res.ok:
                drv.run_turn(
                    handle,
                    f'当前还未收到 `export_stage3_final_delivery` 的成功回执，请调用该工具导出冻结包（delivery_mode="{delivery_mode}"）。',
                    liveness=self._liveness,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                exported = any(s.get("tool") == "export_stage3_final_delivery" and s.get("ok") for s in sigs2)
            return {"ok": exported, "delivery_mode": delivery_mode, "reply": (res.assistant_text or "")[:600]}
        finally:
            self._router.close_role_session(drv, handle, archive=True)

    def run_stage3_final_audit(self, delivery_id: str) -> dict[str, Any]:
        """Stage 3 冻结包一步终签：复用盲审沙箱与 `library_verifier_s2` 视图，签 VERIFIED_FULL 一步原子结项。"""
        audit_rev_id = f"STAGE3_FINAL_AUDIT:{delivery_id}"
        staged = self._cp("control_plane/stage_blind_sandbox", {"review_id": audit_rev_id})
        if not staged.get("ok"):
            return {"ok": False, "review_id": audit_rev_id, "error": str(staged.get("error") or "stage_blind_sandbox_failed")}
        sdata = staged.get("data") if isinstance(staged.get("data"), dict) else staged
        sandbox_dir = Path(str(sdata.get("sandbox_abs_path") or sdata.get("sandbox_dir") or ""))
        if not sandbox_dir.is_absolute() or not sandbox_dir.is_dir():
            return {"ok": False, "review_id": audit_rev_id, "error": f"无效终签沙箱路径: {sandbox_dir}"}

        sid = f"gw_ver_s3_{self._ws_tag}_{delivery_id}"
        view = resolve_role_view("library_verifier_s2", stage="S3")
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_verifier",
            prompt_variant="library_verifier_s2",
            cwd=sandbox_dir,
            seed_key=f"stage3:audit:{delivery_id}",
            review_id=audit_rev_id,
            stage="S3",
            view=view,
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"### Stage 3 冻结交付包终核（沙箱路径：`{sandbox_dir}`）\n"
                f'请先调用 `get_blind_verify_sandbox(review_id="{audit_rev_id}")`，'
                f"在隔离沙箱内核验冻结包（`{delivery_id}`）是否忠实于各入选 L3 边界且复现脚本一致，"
                f'完成后调用 `submit_stage2_verify_verdict(review_id="{audit_rev_id}", question_id="ALL", verify_verdict="VERIFIED_FULL" 或 "NEEDS_CRITICAL_FIX")` 提交终签。'
            )
            res = drv.run_turn(handle, prompt, liveness=self._liveness)
            sigs = self._gw.drain_turn_signals(sid)
            submitted = any(s.get("tool") == "submit_stage2_verify_verdict" and s.get("ok") for s in sigs)
            if not submitted and res.ok:
                drv.run_turn(
                    handle,
                    "当前还未收到 `submit_stage2_verify_verdict` 的成功回执，请调用该工具完成 Stage 3 终签。",
                    liveness=self._liveness,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                submitted = any(s.get("tool") == "submit_stage2_verify_verdict" and s.get("ok") for s in sigs2)
            return {"ok": submitted, "review_id": audit_rev_id, "delivery_id": delivery_id}
        finally:
            self._router.close_role_session(drv, handle, archive=True)
            try:
                self._cp("control_plane/cleanup_blind_sandbox", {"review_id": audit_rev_id})
            except Exception:
                pass
