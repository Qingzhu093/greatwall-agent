# 跨学派研讨会与算力小局指南（`conference_chair` · 兼容总览）

> 现役双场无主席学术海报研讨会与独立三席算力评议已按职责拆分至三份专用指南：
> - **跨界客座理论学者**：`core_python/agents/conference_advisor.md`（出席学术海报会，不参与算力投票）
> - **独立旁观算力建议官**：`core_python/agents/portfolio_advisor.md`（从未在学术场发言，背靠背提交配置建议）
> - **独立算力决策官**：`core_python/agents/portfolio_adjudicator.md`（综合两场结账笔记与两份旁观建议，一次性落槌签发《资助公报》）
>
> 本文件保留为静态兼容总览，完整覆盖 `conference_chair` 权限族的全部 11 个授权窄工具。

## 授权窄工具总览（按具体席位与阶段由宿主精确裁剪挂载）

### 账本、帖流与跨树只读查阅
- `get_conference_dossier`：拉取原始课题目标、实时经营账本、参会席位、专题综述目录与发言索引。
- `read_conference_posts`：按帖号、轮次或区段分批无损精读研讨会帖文。
- `pull_lineage`：跨学派只读查看演化树主页、节点 `README.md`、筛选死胡同或 `checkout` 源码至 `.greatwall_donors/`。
- `get_library_overview`：查看全馆轻索引目录。
- `get_library_entry`：按编号将馆藏或仪器手册只读拷入 `.greatwall_library/<ID>/`。

### 发言、评议与公报签发
- `submit_conference_statement`：客座学者提交海报/逛摊/结账手记，或旁观建议官提交 `PORTFOLIO_ADVICE`。
- `submit_conference_verdict`：终局算力决策官一次性签发《资助公报》并原子执行组合治理动作（`SET_TREE_SLOTS`、`PRUNE_BRANCH_TIP`、`ARCHIVE_FAMILY`、`OPEN_NEW_TREE`、`SPAWN_SYNTHESIS`、`MANAGE_FRONTIER_POOL`、`RESOLVE_HOLIDAY_BETS`、`MANAGE_LEMMA_GAP`、`DISCRIMINATOR`、`CONVERGE_SUBPROBLEM`、`PAUSE_FOR_HUMAN`）。
- `moderate_conference_round`：历史兼容主持推进接口（现役双场海报会由代码状态机直接调度）。

### 委托协同与报修
- `request_literature_survey`：针对全场共享的外部理论盲区发起脱敏查新或深化。
- `request_topic_survey`：委托测绘官撰写独立专题综述 `[SURVEY-###]`。
- `submit_works_ticket`：向科研仪器科提报离线 `DISCRIMINATOR` 判别实验、故障或工具需求。
