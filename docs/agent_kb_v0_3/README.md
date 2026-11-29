# GreatWall Agent (`v0.3.3`) 子系统架构知识库（`agent_kb_v0_3`）

> **编写原则**：本目录收录 GreatWall Agent `v0.3.3` 四大核心子系统的独立架构说明书、总纲导航与精确数据模型定义。全套文档坚持平实、清晰、严谨的自然语言表达，拒绝自造黑话与含糊缩写，不预设任何历史对话背景，确保任何开发者或研究者打开任意一篇即可完整读懂问题动机、制度原理、状态流转、人机协同工效、权限边界与源码落点。

---

## 系统架构速览（`v0.3.3`）

全系统精炼为 **8 个权限物理隔离的角色 × 44 个内核窄工具**，正交落位于四大核心工程：

1. **设施工程（Infrastructure Engineering）**：Node.js 薄插件编排层 + Python 快慢双池单写者 SQLite 内核（WAL、外键、4 条防篡改硬触发器 + 1 条纪元继承触发器、60 秒租约并发 Outbox、双向目录沙箱守卫），配合视野与权限全面升级的常驻总控 **`gw_chief`**（支持审阅外置胶囊与节点快照、对话式协同立项、多游标树与前沿池微操、带补丁批复《研讨会公报》、解锁子题与阳光复审）及右侧「树森林 · 论文胶囊 · 公报」只读工作台。
2. **仪器科学工程（Instrument Science Engineering）**：零学科硬编码的通用隔离测量容器，统一支持 `VERDICT / PROBE / ENV` 三类插件与 `probe / official / heavy` 三档调用；四态归因保证平台故障对探索者零处罚；正式观测瞬间冻结代码快照解除后续开发束缚；通过自声明校准集 100% 回归门禁安全升版。
3. **后勤与谱系工程（Logistics & Lineage Engineering）**：将**只追加学派谱系树（Append-Only DAG）**与**动态可调并发铲子配额（`slot_quota`）**解耦，通过单写者原子预认领、按 `parent_node_id` 精确寻址看板、在途占坑声明与祖先证伪实时便签支撑大规模并发无冲突运行；树形两层记忆从 `0%` 起对本树全通，严格切分伴随日常态与封存参会态；每把铲子独占 `worktrees/<node_id>/` 按 `0% → 37% 元反思 → 52% 夜科学绿洲 → 70% 双角色交班` 推进，由探索者战术遗嘱与单树杈级前沿演化优雅完成顺延、回溯分叉、`0%` 树内融合与独立论文投稿。
4. **图书馆与评审工程（Library & Peer-Review Engineering）**：承载外藏 `[R###]`、不可变 `L3` 微型论文胶囊库（`library_capsules/`：正文+代码附录+佐证+审稿附页）与 `L2` 避坑雷达；以纯 SQL 确定性状态盘 + 按需院内专题综述（`library_chronicler` 退出研讨会中场）取代旧式常驻手写大综述；实行双区空白沙箱（只读 `submission/` + 受限可写 `reviewer_scratch/` + 宿主强绑定 `review_id` 下的 Stage 2 查重）通用型两阶段三维同行盲审与沉船打捞；周期性召集各活跃树最前线末端伴随召开脉冲研讨会，由具查卷权的 `conference_chair` 动态点名追辩并签发无电报限制的三段式**《研讨会公报（Wave Conference Communiqué）》**，统筹四通道强制收敛对账、正交新树开拓、反路灯定点剪枝与铲子配额重分配。

---

## 文档导航

1. **四大子系统独立架构说明书（推荐按需精读）**
   - [设施工程架构说明：运行底座、双向沙箱、`gw_chief` 扩权与人机工效 (`ARCH_PAPER_01`)](./ARCH_PAPER_01_设施工程_Infrastructure_Engineering.md)
   - [仪器科学工程架构说明：隔离测量、观测快照与校准升版 (`ARCH_PAPER_02`)](./ARCH_PAPER_02_仪器科学工程_Instrument_Science_Engineering.md)
   - [后勤与谱系工程架构说明：多游标学派树、认知节律与树内自治 (`ARCH_PAPER_03`)](./ARCH_PAPER_03_后勤工程_Logistics_and_Lineage_Engineering.md)
   - [图书馆与评审工程架构说明：论文胶囊、三维盲审与《研讨会公报》 (`ARCH_PAPER_04`)](./ARCH_PAPER_04_图书馆工程_Library_and_PeerReview_Engineering.md)
2. **总纲导航与精确数据库/工具契约**
   - [总纲导航：三层运行画面、8 角色 × 44 窄工具总表与演进里程碑 (`00_INDEX`)](./agent_kb_v0_3_00_INDEX_总导航_三层职责分离与里程碑路线.md)
   - [数据模型与旧库迁移：精确 SQLite DDL、5 表无损升级、触发器与工具契约 (`04_数据模型`)](./agent_kb_v0_3_04_数据模型与旧库迁移_精确SQLite_DDL与工具契约增量.md)
3. **底层宿主开发手册与源码地图**
   - [DSH 0.2.2-rc.5 插件开发手册 (`dsh_development_handbook.md`)](../dsh_development_handbook.md)
   - [源码模块单源地图 (`greatwall-v6up/MODULE_MAP.md`)](../../greatwall-v6up/MODULE_MAP.md)
