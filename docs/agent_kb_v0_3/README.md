# GreatWall Agent (`v0.5.0`) 子系统架构与运行机制详述知识库（`agent_kb_v0_3`）

> **版本与路径说明**：本知识库是 **GreatWall Agent `v0.5.0`**（当前基线 `v0.5.0-alpha.4`）的零前提、完整、可直接用于架构评审与工程施工的权威详述手册体系（覆盖宿主无关单写者内核、8 类标准角色 × 42 窄工具、**双模运行底座：DSH Cordis 插件 × Per-Session 动态 HTTP/SSE MCP 网关与按厂商分家的四家防腐无头驱动栈 `core_python/runtime/adapters/`**、**Phase 0 极简开放科学工具生态（零新表、外部标准科学 MCP / `agentskills.io` `SKILL.md` / `cli_runner` 及内置只读 `SymPy` MCP 样板）**、Parse 0 全显式三桶算力与 6 策略多模型异构路由、正线演化树与独立退修轨分离、Git 路线 B+ 与 Post-Seal GC、62%/85% 双拍节律与 27+3 全中文夜科学、颠倒双盲审极简三出口与结构化安全脱敏、**双场无主席海报学术会 × 同会话两步接力双纪要 × 三席独立旁观算力制衡局 × 本地只读文件无损反哺到树**，以及全仓「上篇朴素学术品味 × 下篇物理环境与工具指引」二分提示词体系）。为保持仓库跨文档引用与 Git 演进追踪零断链，继续沿用稳定的目录路径 `docs/agent_kb_v0_3/`。全套文档坚持清晰、平实的自然语言，不预设任何过往对话背景，完整讲透每项机制的“第一性原理动机 → 状态机与流程图 → 契约与阈值 → 源码锚点与对齐清单”。

---

## 文档导航与按场景查证地图

1. **总纲导航与全量数据/工具参考手册**
   - [总纲导航：设计基石、8 角色窄工具总表、双层门禁规范与全盘索引 (`00_INDEX`)](./agent_kb_v0_3_00_INDEX_总导航_三层职责分离与里程碑路线.md)
   - [全量数据模型与工具契约参考手册：业务表列级结构、视图、防篡改触发器、工具全量签名与幂等热迁移 (`04_数据模型`)](./agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)
2. **四大子系统独立详述白皮书（零前提完整机理）**
   - [设施工程详述白皮书 (`ARCH_PAPER_01`)](./ARCH_PAPER_01_设施工程_Infrastructure_Engineering.md) — **双模物理架构与单写者底座（DSH 插件 × Per-Session 动态 HTTP/SSE MCP 网关 + 四家去污无头 ACP v2/v1 驱动栈、流式静止看门狗、权限回调轻沙箱、Win32 Job Object 零孤儿、统一 `.greatwall_trace/` 轨迹投影与诚实认证三档）**、宿主物理门禁 vs 插件业务门禁二分与单一配置源、**主线槽 × 总预备队槽（自由突发科研）× 退修短槽三通道算力调度**、温和退场四前缀、双向目录沙箱、Outbox 与孤儿槽位回收、`gw_chief` 权限边界与只读指挥舱
   - [仪器科学工程详述白皮书 (`ARCH_PAPER_02`)](./ARCH_PAPER_02_仪器科学工程_Instrument_Science_Engineering.md) — **Phase 0 极简开放科学工具生态（零新表 `phase0_ecosystem.json`、外部标准科学 MCP 与随仓内置只读 `SymPy` 插件、标准 `agentskills.io` `SKILL.md`、`cli_runner` 通用命令行适配器、开放角色白名单分发与封闭审稿/测绘角色物理剔除）**、工具用途与官方验收门槛解耦、不可变实验记录本 `[Obs-###]`、四态防错隔离、Win32 3GB/4GB 防蓝屏护栏、观测瞬间冻结快照与 Stage B 诚实重评
   - [后勤与谱系工程详述白皮书 (`ARCH_PAPER_03`)](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md) — 学派谱系树 DAG 与学派独立性四根承重柱（下线 `pinned_axioms`）、类 GitHub 节点微仓库与四模式 `pull_lineage`、统一空白工作台与伴随自主 Push/Clone 对称交融模型、**前辈会议《结账手记》本地只读投影（`.greatwall_donors/_wave_<W>_checkout_notes.md`）**、可逆借槽与归档权不下放、`0%→37%→62% 双拍→85% 双拍` 匀称认知节律与 `S01–S11` 反思题库、伴随 `0..2` 零凑数与弹性前沿池、**`REVISE_MANUSCRIPT` 盲审退修纯叶子生命周期与三暗道隔离**、交班正交双决定、开放悬赏备忘池与全院跨树隔离真值表
   - [图书馆与评审工程详述白皮书 (`ARCH_PAPER_04`)](./ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md) — **全院统一只读工作区 `View + Clone`、类 GitHub 实时轻索引 `get_library_overview` + 双路径多篇独立专题综述 `[SURVEY-###]`**、纯净三书架与自愈胶囊、外部学术采编引擎、**颠倒双盲审（Stage 1 零沙箱价值横评 → Stage 2 回归学术真双盲语义的沙箱红队验真，极简三出口与 `FULL_GOAL` 纯学术标签）**、**双场无主席海报学术会 × 同会话两步接力双纪要（《第一场详尽备忘录》+《第二场轻导引》）× 三席独立旁观算力制衡局（2 位独立算力顾问背靠背出谋 + 1 位无状态终裁官落槌 10 类正交动作，新树/合体 2 波幼苗保护期，含收敛硬需人类审批 `PENDING_HUMAN_APPROVAL`）**，以及 Stage 3 冻结终签
3. **顶层总纲、源码地图与宿主开发手册**
   - [顶层系统架构白皮书 (`ARCHITECTURE.md`)](../../ARCHITECTURE.md) · [演进路线图 (`ROADMAP.md`)](../../ROADMAP.md) · [学术与工程参考文献全索引 (`REFERENCES.md`)](../../REFERENCES.md)
   - [源码模块单源地图 (`greatwall-v6up/MODULE_MAP.md`)](../../greatwall-v6up/MODULE_MAP.md) · [DSH 插件开发手册 (`docs/dsh_development_handbook.md`)](../dsh_development_handbook.md) · [DSH 会话轨迹与数据库联合排查指南 (`docs/dsh_session_and_trace_inspection_guide.md`)](../dsh_session_and_trace_inspection_guide.md)
   - *(历史演进档案，仅供参考)* [`docs/releases/`](../releases/) · [`v0.3.2` 历史归档手册](../archive/v0.3.2_manual/greatwall_v0_3_2_architecture_and_engineering_manual.md)


## 如何跟踪一条研究结论

从数据手册找到节点、观测与审稿编号。再读后勤卷，核对当时研究者能看到哪些材料，哪些文件随交班冻结。仪器卷说明哪些输出可作为正式实验凭据。图书馆卷解释稿件为什么进入某个书架，以及其他学派何时有机会读到它。遇到中断、超时、重复派发或工具缺失，再按设施卷核对宿主、会话和事务后任务。

复核时可使用[三种宿主的专项测试方法](../reports/cross_harness_notes/cups_method.md)，长程跨平台实测与问题复盘见[`v0.5.0` R1 实验报告（PDF）](../reports/v0.5.0_r1/GreatWall_v050_R1_Empirical_Report.pdf)。历史试验中的宿主名、版本和样本数只描述原实验。新部署需要重新观察授权、实际调用、回执和下一步使用情况。底层表结构沿用历史契约号，目录中的 v0_3 也保留为稳定链接。
