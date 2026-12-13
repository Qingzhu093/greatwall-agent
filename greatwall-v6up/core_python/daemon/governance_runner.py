"""GreatWall v0.5 中观治理执行引擎（`daemon/governance_runner.py`）。

1:1 忠实移植全部中观学术治理与支撑角色闭环：
1. **颠倒双盲审 Stage 1（`library_verifier_s1`）**：
   - 物理零沙箱、零本地文件/Shell 工具（`zero_local_tools=True`），严禁触碰代码仓库；
   - 异构模型避让（自动避开投稿作者探索节点的 `(harness, model)`），做纯学术品味横评并签发 `CLAIMS_TO_VERIFY.md`；
2. **颠倒双盲审 Stage 2（`library_verifier_s2`）**：
   - 调 `control_plane/stage_blind_sandbox` 创建全新空白双区沙箱（`submission/` 只读 + 独立验算区），红队独立实跑打假；
   - **M-15 根治**：当稿件走退修短槽（`reviser`）直通 Stage 2 时，保留原沙箱并校验/刷新最新 `CLAIMS_TO_VERIFY.md`；终裁后 `finally` 物理 `cleanup_blind_sandbox`；
3. **`external_surveyor`（全院唯一联网采编员）**：`zero_local_tools=True` + `allow_web_search=True`，严禁读院内代码；
4. **`works_engineer`（极简克制仪器工程师）**：物理限定在 `works_bench/` 处理激活/工单/熔断抢修；
5. **`library_chronicler`（动态综述与 Stage 3 编年官）**：零外网、零本地文件，强校验 `turn_signals` 确认调用 `publish_topic_survey` 才算成功！
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from ..mcp_server.control_plane_dispatch import dispatch_control_call, run_readonly_query
from ..mcp_server.db_schema import resolve_storage_paths
from ..mcp_server.session_mcp_gateway import SessionMcpGateway
from ..runtime.hardening import redact_sensitive_text
from .driver_router import MultiHarnessRouter


class GovernanceRunner:
    """中观治理全闭环执行器（颠倒双盲审 S1/S2、退修、外藏采编、仪器工单、动态综述）。"""

    def __init__(
        self,
        *,
        workspace_root: str | Path,
        router: MultiHarnessRouter,
        gateway: SessionMcpGateway,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self._ws = Path(workspace_root).resolve()
        self._router = router
        self._gw = gateway
        self._log = on_log or (lambda _m: None)

    def _cp(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        res = dispatch_control_call(method, {"workspace_root": str(self._ws), **params})
        return res if isinstance(res, dict) else {"ok": False, "error": str(res)}

    def _author_avoid_set(self, review_id: str, author_node_id: str = "") -> set[tuple[str, str]]:
        """查询作者节点所绑定的 (harness, model)，让盲审红队尽可能采用异构模型。"""
        avoid: set[tuple[str, str]] = set()
        if not author_node_id and not review_id:
            return avoid
        rc = self._cp("control_plane/get_model_routing_context", {"node_id": author_node_id, "review_id": review_id})
        data = rc.get("data") if isinstance(rc.get("data"), dict) else {}
        binding = data.get("author_binding") or data.get("node_binding")
        if isinstance(binding, dict):
            h = str(binding.get("harness") or "").strip().lower()
            m = str(binding.get("model") or "").strip().lower()
            if h:
                avoid.add((h, m))
        return avoid

    def run_stage1_triage(self, item: dict[str, Any]) -> dict[str, Any]:
        """颠倒双盲审 Stage 1：零本地文件、纯文字品味横评与主张清单签发。"""
        review_id = str(item.get("review_id") or "")
        author_node = str(item.get("author_node_id") or item.get("node_id") or "")
        avoid = self._author_avoid_set(review_id, author_node)
        sid = f"blind_s1_{review_id}_{int(time.time())}"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_verifier",
            prompt_variant="library_verifier_s1",
            cwd=neutral_cwd,
            seed_key=f"s1:{review_id}",
            review_id=review_id,
            phase="NORMAL",
            readonly=True,
            zero_local_tools=True,
            allow_web_search=False,
            include_phase0_external_tools=False,
            avoid_models=avoid,
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"【颠倒双盲审 · Stage 1 编辑部价值横评】待审稿件 `review_id={review_id}`。\n"
                "请立即调用 `get_triage_manuscript_and_peers` 阅读匿名来稿与图书馆同类条目，"
                "从学术原创性、实质增量与论证严密性出发做出客观裁决，并通过 `submit_stage1_triage_decision` 落盘"
                "（放行进入 Stage 2 时务必附上可证伪的 `CLAIMS_TO_VERIFY` 核验清单）。"
            )
            res = drv.run_turn(handle, prompt, timeout_sec=480.0, idle_timeout_sec=240.0)
            sigs = self._gw.drain_turn_signals(sid)
            submitted = any(s.get("tool") == "submit_stage1_triage_decision" and s.get("ok") for s in sigs)
            if not submitted and res.ok:
                drv.run_turn(
                    handle,
                    "系统尚未收到成功的 `submit_stage1_triage_decision` 提交，请立即调用该工具完成 Stage 1 裁决落盘。",
                    timeout_sec=240.0,
                    idle_timeout_sec=150.0,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                submitted = any(s.get("tool") == "submit_stage1_triage_decision" and s.get("ok") for s in sigs2)
            return {"ok": submitted, "review_id": review_id, "harness": handle.harness, "reply": res.assistant_text[:600]}
        finally:
            self._router.close_role_session(drv, handle)

    def run_stage2_blind_verify(self, item: dict[str, Any]) -> dict[str, Any]:
        """颠倒双盲审 Stage 2：空白双区盲化沙箱实跑打假（支持退修复验保沙箱 + 刷新主张单 M-15）。"""
        review_id = str(item.get("review_id") or "")
        author_node = str(item.get("author_node_id") or item.get("node_id") or "")
        avoid = self._author_avoid_set(review_id, author_node)
        staged = self._cp("control_plane/stage_blind_sandbox", {"review_id": review_id})
        if not staged.get("ok"):
            return {"ok": False, "review_id": review_id, "error": str(staged.get("error") or "stage_blind_sandbox_failed")}
        sdata = staged.get("data") if isinstance(staged.get("data"), dict) else staged
        sandbox_dir = Path(str(sdata.get("sandbox_dir") or sdata.get("sandbox_abs_path") or ""))
        if not sandbox_dir.is_dir():
            return {"ok": False, "review_id": review_id, "error": f"无效盲审沙箱路径: {sandbox_dir}"}

        # M-15 根治：若本次为退修后重返 Stage 2 且稿件更新了主张单，强制同步刷新沙箱内 CLAIMS_TO_VERIFY.md
        claims_md = str(item.get("claims_to_verify_md") or sdata.get("claims_to_verify_md") or "").strip()
        if claims_md:
            try:
                (sandbox_dir / "CLAIMS_TO_VERIFY.md").write_text(claims_md, encoding="utf-8")
            except OSError:
                pass

        sid = f"blind_s2_{review_id}_{int(time.time())}"
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_verifier",
            prompt_variant="library_verifier_s2",
            cwd=sandbox_dir,
            seed_key=f"s2:{review_id}",
            review_id=review_id,
            phase="NORMAL",
            readonly=False,  # 沙箱验算区可写可跑脚本，submission/ 只读
            zero_local_tools=False,
            allow_web_search=False,
            include_phase0_external_tools=True,
            avoid_models=avoid,
        )
        verdict_decision = ""
        keep_for_resume = bool(item.get("keep_sandbox_on_revision", False))
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"【颠倒双盲审 · Stage 2 独立红队实证复验】`review_id={review_id}`。\n"
                "你位于完全隔离的盲化双区沙箱中。请先调用 `get_blind_verify_sandbox` 获取来稿与 `CLAIMS_TO_VERIFY.md`，"
                "在沙箱中独立运行复现、极端边界与反例攻击代码，随后必须调用 `submit_stage2_verify_verdict` 给出最终实证裁决！"
            )
            res = drv.run_turn(handle, prompt, timeout_sec=720.0, idle_timeout_sec=300.0)
            sigs = self._gw.drain_turn_signals(sid)
            submitted = any(s.get("tool") == "submit_stage2_verify_verdict" and s.get("ok") for s in sigs)
            if not submitted and res.ok:
                drv.run_turn(
                    handle,
                    "系统尚未收到成功的 `submit_stage2_verify_verdict` 裁决提交，请立即调用该工具完成 Stage 2 裁决！",
                    timeout_sec=240.0,
                    idle_timeout_sec=150.0,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                submitted = any(s.get("tool") == "submit_stage2_verify_verdict" and s.get("ok") for s in sigs2)
            # 若遇瞬态断线/未完成提交，保留盲审沙箱以支撑重启断点续跑，不丢红队已写脚本
            if not submitted and not res.ok:
                keep_for_resume = True
            verdict_decision = "submitted" if submitted else "incomplete"
            return {"ok": submitted, "review_id": review_id, "harness": handle.harness, "verdict": verdict_decision}
        except Exception:
            keep_for_resume = True
            raise
        finally:
            self._router.close_role_session(drv, handle)
            if not keep_for_resume:
                # 提交后复查一次 DB 最新状态：若仍在 STAGE2_BLIND_VERIFY（未落盘终裁）则保留沙箱防误删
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
        """全院唯一联网采编员：零院内文件工具，仅允许外网权威检索 + 外藏建卡。"""
        task_id = str(task.get("request_id") or task.get("id") or int(time.time()))
        sid = f"ext_surv_{task_id}"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="external_surveyor",
            cwd=neutral_cwd,
            seed_key=f"surveyor:{task_id}",
            phase="NORMAL",
            readonly=True,
            zero_local_tools=True,
            allow_web_search=True,
            include_phase0_external_tools=False,
        )
        try:
            prompt = (
                f"【外藏学术采编任务 · id={task_id}】\n"
                f"检索主题与诉求：{task.get('query_md') or task.get('topic') or task}\n\n"
                "请优先使用 `query_academic_sources` 检索真实权威学术文献，严守课题时间红线，"
                "精选 2–3 篇最具代表性的权威文献，逐篇调用 `publish_external_literature_card` 入库即可快速结案（若确无权威来源请走 UNAVAILABLE_REPORT 诚实结案）。"
            )
            res = drv.run_turn(handle, prompt, timeout_sec=420.0, idle_timeout_sec=200.0)
            return {"ok": res.ok, "task_id": task_id, "reply": res.assistant_text[:600]}
        finally:
            self._router.close_role_session(drv, handle)

    def run_works_engineer(self, ticket: dict[str, Any]) -> dict[str, Any]:
        """仪器工程师（极简克制）：物理限定在 works_bench/ 处理 Stage 1 激活或工单抢修。"""
        tid = str(ticket.get("ticket_id") or ticket.get("id") or int(time.time()))
        bench = self._ws / "works_bench"
        bench.mkdir(parents=True, exist_ok=True)
        sid = f"works_{tid}"
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="works_engineer",
            cwd=bench,
            seed_key=f"works:{tid}",
            phase="NORMAL",
            readonly=False,
            zero_local_tools=False,
            allow_web_search=False,
            include_phase0_external_tools=True,
        )
        try:
            prompt = (
                f"【仪器科工单处理 · ticket={tid}】\n"
                f"工单详情：{redact_sensitive_text(ticket)[:2500]}\n\n"
                "请在 `works_bench/` 内以最小必要改动完成仪器验证/修复（严禁触碰 `worktrees/`），完成后调用仪器科工具结单。"
            )
            res = drv.run_turn(handle, prompt, timeout_sec=540.0, idle_timeout_sec=240.0)
            return {"ok": res.ok, "ticket_id": tid, "reply": res.assistant_text[:600]}
        finally:
            self._router.close_role_session(drv, handle)

    def run_topic_survey_chronicler(self, req: dict[str, Any]) -> dict[str, Any]:
        """动态综述编年官（零外网零本地文件），强校验 turn_signals 确认调用 publish_topic_survey 防空跑假成功。"""
        survey_key = str(req.get("survey_key") or req.get("question_id") or int(time.time()))
        sid = f"chronicler_{survey_key}_{int(time.time())}"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_chronicler",
            cwd=neutral_cwd,
            seed_key=f"chronicler:{survey_key}",
            phase="NORMAL",
            readonly=True,
            zero_local_tools=True,
            allow_web_search=False,
            include_phase0_external_tools=False,
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"【动态全景地形图 / 专题综述编纂 · key={survey_key}】\n"
                f"编纂指令：{req.get('prompt_md') or req.get('topic_md') or '请整合中央图书馆全部已入库条目，绘制跨学派等价字典、可复用积木、成立前提与空白矿脉全景地形图。'}\n\n"
                "完成后**必须**调用 `publish_topic_survey` 正式发布落库！"
            )
            res = drv.run_turn(handle, prompt, timeout_sec=480.0, idle_timeout_sec=240.0)
            sigs = self._gw.drain_turn_signals(sid)
            published = any(s.get("tool") == "publish_topic_survey" and s.get("ok") for s in sigs)
            if not published and res.ok:
                drv.run_turn(
                    handle,
                    "系统尚未收到成功的 `publish_topic_survey` 调用，请立即调用该工具将综述正式发布落库！",
                    timeout_sec=240.0,
                    idle_timeout_sec=150.0,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                published = any(s.get("tool") == "publish_topic_survey" and s.get("ok") for s in sigs2)
            return {"ok": published, "survey_key": survey_key, "reply": res.assistant_text[:600]}
        finally:
            self._router.close_role_session(drv, handle)

    def run_stage3_export(self, *, delivery_mode: str = "FULL", extra_note: str = "") -> dict[str, Any]:
        """Stage 3 终稿冻结五件套导出：由零外网 `library_chronicler` 调 `export_stage3_final_delivery`。"""
        sid = f"stage3_export_{int(time.time())}"
        neutral_cwd = self._ws / ".greatwall_runtime" / "neutral_cwd"
        neutral_cwd.mkdir(parents=True, exist_ok=True)
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_chronicler",
            cwd=neutral_cwd,
            seed_key=f"stage3:export:{delivery_mode}",
            phase="NORMAL",
            readonly=True,
            zero_local_tools=True,
            allow_web_search=False,
            include_phase0_external_tools=False,
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"【Stage 3 终稿外部不可变冻结五件套导出 · delivery_mode={delivery_mode}】\n"
                + (f"退修/补充要求：{extra_note}\n\n" if extra_note else "")
                + f"请先调用 `get_chronicler_snapshot(question_id='ALL')` 对齐全部 L3 精确成立边界与 L2 反例前提，"
                f"然后必须调用 `export_stage3_final_delivery(delivery_mode='{delivery_mode}', ...)` 导出不可变冻结包！"
            )
            res = drv.run_turn(handle, prompt, timeout_sec=600.0, idle_timeout_sec=240.0)
            sigs = self._gw.drain_turn_signals(sid)
            exported = any(s.get("tool") == "export_stage3_final_delivery" and s.get("ok") for s in sigs)
            if not exported and res.ok:
                drv.run_turn(
                    handle,
                    f"系统尚未收到成功的 `export_stage3_final_delivery` 调用，请立即调用该工具导出冻结包（delivery_mode='{delivery_mode}'）！",
                    timeout_sec=240.0,
                    idle_timeout_sec=150.0,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                exported = any(s.get("tool") == "export_stage3_final_delivery" and s.get("ok") for s in sigs2)
            return {"ok": exported, "delivery_mode": delivery_mode, "reply": res.assistant_text[:600]}
        finally:
            self._router.close_role_session(drv, handle)

    def run_stage3_final_audit(self, delivery_id: str) -> dict[str, Any]:
        """Stage 3 冻结包一步终签：复用盲审只读沙箱，签 VERIFIED_FULL 一步原子结项 CLOSED_VERIFIED。"""
        audit_rev_id = f"STAGE3_FINAL_AUDIT:{delivery_id}"
        staged = self._cp("control_plane/stage_blind_sandbox", {"review_id": audit_rev_id})
        if not staged.get("ok"):
            return {"ok": False, "review_id": audit_rev_id, "error": str(staged.get("error") or "stage_blind_sandbox_failed")}
        sdata = staged.get("data") if isinstance(staged.get("data"), dict) else staged
        sandbox_dir = Path(str(sdata.get("sandbox_abs_path") or sdata.get("sandbox_dir") or ""))
        if not sandbox_dir.is_dir():
            return {"ok": False, "review_id": audit_rev_id, "error": f"无效终签沙箱路径: {sandbox_dir}"}

        sid = f"stage3_audit_{delivery_id}_{int(time.time())}"
        drv, handle, _ = self._router.open_role_session(
            logical_sid=sid,
            role="library_verifier",
            prompt_variant="library_verifier_s2",
            cwd=sandbox_dir,
            seed_key=f"stage3:audit:{delivery_id}",
            review_id=audit_rev_id,
            phase="NORMAL",
            readonly=False,
            zero_local_tools=False,
            allow_web_search=False,
            include_phase0_external_tools=True,
        )
        try:
            self._gw.drain_turn_signals(sid)
            prompt = (
                f"【Stage 3 冻结包一步盲审终签】`review_id={audit_rev_id}`（`delivery_id={delivery_id}`）。\n"
                f"请先调用 `get_blind_verify_sandbox(review_id='{audit_rev_id}')`，在隔离沙箱内核对不可变冻结包未夸大任何 L3 范围且复现脚本一致，"
                f"然后必须调用 `submit_stage2_verify_verdict(review_id='{audit_rev_id}', question_id='ALL', verify_verdict='VERIFIED_FULL' 或 'NEEDS_CRITICAL_FIX')`！"
            )
            res = drv.run_turn(handle, prompt, timeout_sec=720.0, idle_timeout_sec=300.0)
            sigs = self._gw.drain_turn_signals(sid)
            submitted = any(s.get("tool") == "submit_stage2_verify_verdict" and s.get("ok") for s in sigs)
            if not submitted and res.ok:
                drv.run_turn(
                    handle,
                    f"系统尚未收到 `submit_stage2_verify_verdict` 提交，请立即调用该工具完成 Stage 3 终签！",
                    timeout_sec=240.0,
                    idle_timeout_sec=150.0,
                )
                sigs2 = self._gw.drain_turn_signals(sid)
                submitted = any(s.get("tool") == "submit_stage2_verify_verdict" and s.get("ok") for s in sigs2)
            return {"ok": submitted, "review_id": audit_rev_id, "delivery_id": delivery_id}
        finally:
            self._router.close_role_session(drv, handle)
            try:
                self._cp("control_plane/cleanup_blind_sandbox", {"review_id": audit_rev_id})
            except Exception:
                pass
