# GreatWall Agent (`v0.4.0`) 子系统架构知识库（`agent_kb_v0_3`）

> **版本与目录路径说明**：本知识库已全量同步升级至 **`v0.4.0` 净室权威版本**；为保证开源仓库跨文档引用与 Git 演进追踪（`git diff`）零断链，沿用稳定的目录路径 `docs/agent_kb_v0_3/`。全套文档坚持平实、清晰、严谨的自然语言表达，拒绝自造黑话与含糊缩写，不预设任何历史对话背景。

---

## 系统架构速览（`v0.4.0`）

全系统精确固化为 **8 个权限物理隔离的标准角色 × 46 个内核窄 MCP 工具**（`CONTRACTS_SCHEMA_VERSION = "0.4.0"`），遵循 **「JSON 严进（SQLite 事实源）× Python 确定性渲染 Markdown 给模型雅出」** 原则，正交落位于四大核心工程：

1. **设施工程（Infrastructure Engineering）**：Node.js 薄插件编排层 + Python 快慢双池单写者 SQLite 净室底座（33 业务表 + 2 FTS5 + 2 视图 + 4 条防篡改硬触发器 + 1 条纪元触发器、60 秒租约并发 Outbox 含真实派发 `REFRESH_ARCHIVE_MAP`、双向 `fs.realpathSync` 沙箱守卫、`try/finally` Windows 强制只读清理），配合常驻总控 **`gw_chief`**（全景只读审码含外置胶囊/快照、六大当面直执权、先议后行与 `AUTOPILOT` 硬契约）及右侧「三问信号灯 · 馆藏生态地图与公报 · 类 GitHub 节点微仓库」只读指挥舱。
2. **仪器科学工程（Instrument Science Engineering）**：零学科硬编码的通用隔离测量容器，统一支持 `VERDICT / PROBE / ENV` 三类插件与 `probe / official / heavy` 三档调用（纯理论题允许 0 判定器开局）；强制交付《仪器使用手册》（`purpose_one_liner` + `usage_manual_md`）；观测瞬间冻结代码快照；`v0.4.0` 新增**纯粹科学边界门禁（硬拒非科学文书伪工单）**、**运行期主仪器稳定性契约**，以及**一次性 `DISCRIMINATOR` 判别器直测冻结快照结案后自动退役**（历史手册仍可凭 `INST:<id>` 溯源查阅）。
3. **后勤与谱系工程（Logistics & Lineage Engineering）**：将只追加学派谱系树（DAG，含 `pinned_axioms <= 5`）与动态并发铲子配额（`slot_quota`，唯一无债守恒 $\sum k_i \le M$ + 可逆休耕 `slot_quota=0`）彻底解耦；废除 8,000 字五段式 `lineage_briefings` 与 A/B 八股交班，确立**类 GitHub 节点微仓库**（`spawn_guidance_md <= 600字`、`about_md`、`topics` 禁填 `'general'`、`readme_md`、`headline_summary`、`packages`）与 **`pull_lineage`（`tree < 4 KB / readme 零脏列 / filter / checkout`）**；落地 `.parent_archive/` 同卷硬链接保洁 + 锁外单次轻量快照（`1,800` 文件交班 `< 1s`）、**`0% (<3.5KB 单题聚焦) → 37% (Station 9 维外部专家双镜头 · 1,500 字/轮) → 62% (夜科学漫游) → 85% (HANDOFF_SEAL)`** 匀称节律、**独立退修短槽免强刷水位**与温和退场四前缀防木乃伊。
4. **图书馆与评审工程（Library & Peer-Review Engineering）**：彻底清零 `publish_tier / ADDENDUM / MARGINAL_NOTE / parent_entry_id` 与旧四栏表，确立**纯净三书架**（`[L3]` 唯留 `CORE / SUPERSEDED`、`[L2]` 反例架、`[R###]` 外藏单卡单源）；**`get_library_overview`** 返回外 JSON 元数据壳 + 内纯净 `overview_md`（0–37% 温和裁剪不报错，37%+ 完整保留题面原文与 `publish_archive_map` 撰写的客观《馆藏生态地图》）；`get_library_entry(summary_and_api)` `< 4 KB` 与 `10 MB / 64 文件` 自愈胶囊包；双区空白沙箱实行**四出口盲审与决策改变试金石**（`CORE L3`、`VERIFIED_IN_TREE` 原子回写本树徽章、`REVISE` 独立短槽含自动 `REVISION_TASK.md` + `INCREMENTAL_DIFF.md`、`REFUTED` + 沉船打捞）；脉冲研讨会采用**递归 CTE 祖先去重** + **置顶 `< 6 KB` 极简三卡首屏** + **R1 NGT 背靠背物理盲发** + 通用科学共同体交锋 + 三段式《研讨会公报》（支持 `PAUSED_SATURATED` 合法直通 Stage 3 终签）。

---

## 文档导航

1. **四大子系统独立架构白皮书（推荐按需精读）**
   - [设施工程架构说明：净室底座、双向沙箱、温和退场与 `gw_chief` 全景总控 (`ARCH_PAPER_01`)](./ARCH_PAPER_01_设施工程_Infrastructure_Engineering.md)
   - [仪器科学工程架构说明：纯粹科学边界、手册门禁、观测快照与一次性判别器自动退役 (`ARCH_PAPER_02`)](./ARCH_PAPER_02_仪器科学工程_Instrument_Science_Engineering.md)
   - [后勤与谱系工程架构说明：类 GitHub 节点微仓库、硬链接保洁与 `0%→37%→62%→85%` 节律 (`ARCH_PAPER_03`)](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md)
   - [图书馆与评审工程架构说明：纯净三书架、Markdown 概览、四出口盲审与 NGT 研讨会 (`ARCH_PAPER_04`)](./ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md)
2. **总纲导航与精确数据库/工具契约**
   - [总纲导航：三层运行画面、8 角色 × 46 窄工具总表与演进里程碑 (`00_INDEX`)](./agent_kb_v0_3_00_INDEX_总导航_三层职责分离与里程碑路线.md)
   - [数据模型与旧库迁移：精确 `v0.4.0` SQLite DDL、触发器豁免与 46 工具契约 (`04_数据模型`)](./agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)
3. **底层宿主开发手册与源码地图**
   - [DSH 0.2.2-rc.5 插件开发手册 (`dsh_development_handbook.md`)](../dsh_development_handbook.md)
   - [源码模块单源地图 (`greatwall-v6up/MODULE_MAP.md`)](../../greatwall-v6up/MODULE_MAP.md)
