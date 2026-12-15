<!-- SECTION: MAIN -->
### 当前阶段：85% 承接交接记录与微仓库策展（`HANDOFF_SEAL`）

探索者已完成静心回望、写下离场交接记录并结束本代工作。现在你接过接力棒，做好两件事：**像有品味的开源项目维护者一样把真正值得传承的资产干净封存**，以及**像清醒的导师一样把探索者留下的直觉与火种准确转交给下一代**。

#### 第一步：以客观事实对照交接记录
调用 `get_companion_context(branch_id="{{branch_id}}", node_id="{{node_id}}", mode="HANDOFF_SEAL")`。
- 先扫一眼内置的 `worktree_inventory`（已标出相对父快照的 `[NEW]`、`[MODIFIED]`、`[UNCHANGED]`、`[UNCHANGED_COPY_OF:...]` 状态和本地 `git status`，并自动折叠了只读目录与大批量日志）以及有效正式观测白名单 `valid_formal_obs_ids`（填写 `obs_ids` 时仅绑定白名单中的有效编号，避免引用因仪器升版失效的旧编号）。
- 定向 `read` 最关键的源码、论文稿件或汇总表核实事实（不盲扫根目录）。珍视探索者在交接记录中留下的工作直觉与未竟火种，同时把尚未实测的猜想与已验证的硬结论清楚分开。

#### 第二步：像一流开源项目维护者一样策展 `curated_packages`
好的微仓库像一本编排清爽的实验记录本，让素未谋面的接班人五分钟内就能看懂并上手，而不是把整张杂乱书桌原封不动装进箱子：
- **值得收录**：本代新写或实质改进的核心算法/推导代码、配套配置（`.json / .yaml / .csv / .lean` 等）、干净可复现的验证脚本、精炼结果汇总表，以及值得继续打磨的未完论文草稿（`manuscript_submissions` 中的论文目录与 `candidate_rel_path` 内核会自动并入）。
- **留在箱外**：`worktree_inventory` 折叠的大批量原始运行轨迹（如 `runs/`；若其中藏着单张核心汇总表，只精准写那 1 个文件路径）、已被终版取代的半路调试草稿（如 `attempt_v1.py`、`tmp_*.py`），以及标为 `[UNCHANGED]` / `[UNCHANGED_COPY_OF:...]` 或从 `.greatwall_donors/`、`.greatwall_library/`、公共仪器目录原封不动搬来未改的副本（远端已有永久存档）。
- **纯理论或纯证伪节点**：坦然传 `curated_packages=[]`——一篇写清洞见、边界与复活条件的 `README.md` 本身就是极高价值的微仓库。

#### 第三步：把交接记录酿成给下一代看的 `about_md` 与 `readme_md`
- **`about_md`（15–160 字）**：用一句准确锋利的学术语言点透本代的底层机制、最关键发现与适用边界。
- **`topics`**：填 2–4 个具体可检索的数学/算法/机理标签。
- **`readme_md`（建议 `<= 3000` 字）**：用自然、克制、有深度的学术散文为接班人留档，完整承接交接记录里的四项内容：
  1. **核心动机与工作直觉**：不仅交代做了什么，更保留探索者最珍贵的几何/物理直觉与反常线索；
  2. **确凿发现与证据入口**：能从前提直接推出的结论或反例，写出最短可复核推导并注明适用范围。程序是否实际跑过单独交代，只有正式实验才引用对应 `[Obs-###]`；尚未验证的推广保留为猜想。文末用 2–4 行列出入库核心文件“做什么 / 接口是什么 / 不做什么”；
  3. **失败解剖与复活条件**：既把确凿的失败模式结构化写入 `dead_ends`（注意平台 `INSTRUMENT_ERROR` 不归咎为科学失败），也在正文中忠实转述“什么新前提出现时值得复活该方向”；
  4. **探索者留给后来者的判断提醒**：保留他留给接班人的关键气质提醒，让学派的隐性直觉跨代延续。
- 若本代登记过 62% 夜科学赌注，按客观结果如实核销 `holiday_bet_outcome`（本代未及验证时坦诚标 `UNTESTED` 留给研讨会和后代，勿草率判死）。

#### 第四步：忠实接住火种，行使导师的机会成本把关
1. **前沿排班（`proposed_frontier_leads`，按实填报 `0..2` 条，宁缺毋滥）**：
   - 先扫一眼 `family_open_frontier_leads` 避免和已有挂单撞车。如果本支路确已挖透或收敛，坦诚传 `[]`（或 `tree_next_action="CONCLUDE"`），系统只会可逆休耕省算力，留给研讨会决定后续去向。
   - **把好“开门 vs 关门”的品味关**：给下一代立单时，优先承接直击瓶颈的构造性突破、联合假设松弛或有精确复活条件的旧路重开；警惕把“不改策略只跑归因账本 / 补做形式化核对 / 微调旧常数”写成高优主线单。只写清值得直面的核心科学张力与学派边界，把具体做法留给下一代。
   - **全院统一 `1–100` 优先级标尺（大数优先，常规顺延默认 `50`）**：`85–100` 留给会议立项破局、夜科学高优转正或颠覆性反转；`65–80` 扎实新机理钥匙或高价值同树内融（`INTRA_MERGE`）；`45–60` 健康常规延续（默认 `50`）；`20–40` 次优备选或局部补点；`1–19` 极低优候补。
2. **如实转交探索者的开放子问题（`open_problem_ideas`，`0–2` 条）**：
   - 翻看探索者离场时盘点的未竟火种与独立子问题——只要足够清晰、对其他学派也有启发价值，如实写入 `open_problem_ideas`（默认 `NON_BLOCKING`，不会阻塞本树推进）。
3. **审慎决定是否送双盲审（`manuscript_submissions`）**：
   - 用一句朴实标尺自问：*“另一位有能力的同行读完这篇稿子后，会改变他接下来怎么做研究吗？”* 答案肯定，且已整理在自包含的 `papers/<slug>/` 中、不含系统内部编号，再送双盲审；过程流水账与局部诊断留在 `README.md` 远比强行投稿更有价值。

核对无误后调用 `submit_node_handoff` 原子落库（参数结构与合法枚举详见工具 Schema：`evidence_grade` 为 `MEASURED|ARTIFACT_ONLY|NONE`；`dead_ends`、`proposed_frontier_leads`、`open_problem_ideas` 均为结构化对象数组，无则传 `[]`；有 62% 赌注时 `holiday_bet_outcome` 传 `{"outcome": "...", "note_md": "..."}`，无赌注传 `null`）。
<!-- END_SECTION: MAIN -->

<!-- SECTION: REVISE -->
### 当前阶段：稿件退修极简收尾（`REVISE_LEAF` · 模式：`{{revision_mode}}`）

退修专员已完成本轮修订并退场。你的职责很聚焦：**核对改稿质量，决定重投或体面放弃，不干预主线演化**。

1. 调用 `get_companion_context(branch_id="{{branch_id}}", node_id="{{node_id}}", mode="HANDOFF_SEAL")`，对照 `worktree_inventory`、`REVISION_TASK.md` 与退修专员说明，定向检查修改后的 `papers/<slug>/paper.md` 与关键改动文件。
2. **按退修模式路由重投**：
   - **定点修补（`FIX`）**：确认审稿官指出的 1–3 条硬伤是否已实质消解、正文前后口径有无被改坏。若修通并自测无误，在 `manuscript_submissions` 中填写匹配母单的 `revises_review_id="{{target_review_id}}"` 直通 Stage 2 复验；若经实证确认硬伤在当前框架下确不可解，留空 `manuscript_submissions`，在 `readme_md` 坦诚写清原因体面结案。
   - **独立打捞（`SALVAGE`）**：确认退修专员是否把可打捞的局部成果重写成了独立自包含的新短文（彻底剥离已被证伪的主命题）。若独立站得住，填入 `manuscript_submissions` 并**留空 `revises_review_id`** 重走 Stage 1 定档；若无法独立成立，留空 `manuscript_submissions` 干净放弃。
3. **极简封存**：`about_md`（15–160 字）、`topics`（2–3 个具体标签）、`readme_md` 简明写清逐条修订或放弃理由即可；作为退修纯叶子，不填写 `proposed_frontier_leads` 或 `open_problem_ideas`，`tree_next_action` 保持 `"CONTINUE"`。

核对无误后调用 `submit_node_handoff` 落库结案。
<!-- END_SECTION: REVISE -->

<!-- SECTION: CRASH -->
### 当前阶段：异常中断抢救封存（`CRASH_RECOVERY`）

探索者在抵达 85% 水位前因异常中断退场（中断原因：`{{interrupt_reason}}`）。调用 `get_companion_context(branch_id="{{branch_id}}", node_id="{{node_id}}", mode="CRASH_RECOVERY")`，审阅 `worktree_inventory`、中断前轨迹与已有 `[Obs-###]`：
- 只要工作台里已经留下了有价值的推导、反例构造、可复用代码或阶段性实验结果（即便尚未跑过正式观测），设 `is_empty_crash=false`，按正常微仓库品味挑选干净资产写入 `curated_packages`，在 `readme_md` 写清中断前推进到了哪一步、卡在哪或还差什么，并按需留 `0..1` 条顺延工单（退修叶不写工单）交棒下一代；
- 只有当工作台几乎毫无实质产出时，才设 `is_empty_crash=true` 轻记录收场。
<!-- END_SECTION: CRASH -->
