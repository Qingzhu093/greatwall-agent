# GreatWall Agent

**English** | [简体中文](./README.md)

> **An open-source multi-agent experimental testbed for long-horizon, multi-school concurrent autonomous scientific discovery**  
> **Current Version**: `v0.5.0-alpha.4` (Host-Agnostic Python Single-Writer Kernel · 8 Physically Isolated Standard Roles × 42 Narrow MCP Tools · Dual-Mode Runtime: DSH Cordis Plugin × Standalone Headless Python Orchestrator Daemon `core_python/daemon/`, Per-Session Dynamic HTTP/SSE MCP Gateway & Anti-Corruption Native 4-Harness Adapters `core_python/runtime/adapters/` · Minimalist Phase 0 Open Science Tooling with Built-In SymPy MCP · Overhauled Taste-vs-Tooling Prompts & 27+3 Night Science Bank · Reversed Two-Stage Blind Review · Chairless Dual-Session Poster Conferences × Dual Minutes × 3-Seat Independent Portfolio Council · GitHub-Style Node Micro-Repos; actively iterated research testbed, not a turnkey production tool)<br>
> **License**: [Apache License 2.0](./LICENSE) + [DCO 1.1](./CONTRIBUTING.md#三许可证与-dcodeveloper-certificate-of-origin签署要求) ｜ **Runtime Stack**: Standalone Python Daemon (`core_python/daemon/` driving Antigravity G3 / OpenCode V2 / Codex / Claude) or [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) `>= 0.2.2-rc.3` × Python `3.11+` × [MCP](https://modelcontextprotocol.io) / [ACP](https://agentclientprotocol.com)

---

> ⚠️ **Candid Upfront Notice**  
> GreatWall Agent is an actively iterated open experimental testbed. `v0.5.0-alpha.4` delivers a host-agnostic single-writer SQLite state kernel, a standalone zero-DSH Python orchestrator daemon (`core_python/daemon/` + `LocalControlApiServer` + standard stdio `gw mcp-chief` server), a Per-Session dynamic HTTP/SSE MCP gateway and vendor-isolated anti-corruption native protocol adapters across four harnesses under a unified 7-method `HarnessSessionDriver` contract, single `RoleViewSpec` source of truth, and single 420s streaming idle watchdog, a minimalist Phase 0 open science tool ecosystem (verified end-to-end with external stdio AI4Math MCP servers logging `FACT_LOG` `USED_TOOL` edges alongside a built-in read-only `SymPy` MCP server), a repository-wide 4-layer prompt overhaul separating plain scientific taste from factual tooling guidance, chairless dual-session poster conferences with a 3-seat portfolio council, lossless idempotent migrations, and full-stack automated regression suites (**109 Python + 95 Node tests**)—validated live via an **11.5-hour R1 four-model cross-platform campaign across Antigravity × OpenCode × Codex** (full empirical report with 7 publication figures: [`GreatWall_v050_R1_Empirical_Report.pdf`](./docs/reports/v0.5.0_r1/GreatWall_v050_R1_Empirical_Report.pdf); report archive index: [`docs/reports/README.md`](./docs/reports/README.md)).  
> We remain candid about certification tiers and boundaries: **Tier-1 (live cross-harness deep-verified)** covers **DSH**, **Antigravity G3 (`agy 1.5.30` official `agy acp` + 6 official hooks)**, **OpenCode V2 (`opencode 2.5.1` dedicated `opencode serve` REST/SSE + cross-process native Fork)**, and **Codex (`codex-cli 0.177.4` institute-wide singleton `codex app-server` + OS-level `readOnly`/AST read guard + cross-restart native `thread/fork` & auto-unarchive)**; **Tier-2 (native adapter & strict M-18 `ANTHROPIC_API_KEY` anti-ban enforcement ready, pending live long runs by API-key holders)** covers **Claude (`adapters/claude/`)**. Iso-budget ablations against single-agent baselines remain ahead, local execution uses light/OS-readonly sandboxing rather than kernel containers, and gradient-free non-scalar discovery remains an open challenge.  
> Open-sourced under **Apache 2.0 + DCO** so researchers and engineers can inspect, adapt, stress-test, and evolve frontier AI-for-Science multi-agent architectures together.

---

## 1. Why GreatWall Agent?

Recent breakthroughs—from OpenAI's large-scale multi-agent exploration of the Cycle Double Cover conjecture and Navier-Stokes singularities to Google DeepMind's *Cogentic* (automated theorem proving) and *Quantum Swarm* (quantum algorithm discovery), alongside open academic works like *The Station*—have shown the promise of long-horizon multi-agent science. Yet most capable systems remain closed-source, while running general LLMs or generic coding-agent swarms for 10+ hours on math proofs, algorithm discovery, or open mechanistic problems quickly hits five structural walls:

1. **Long-Context Degradation & Local Attractor Traps**: Past hundreds of thousands of tokens, models anchor on early hacks, spin inside marginal local optima, and rationalize stopping with polished academic prose.
2. **Diversity Collapse Under Concurrency**: Sharing unverified drafts early—or letting the first speaker anchor everyone in a discussion—collapses expensive parallel compute into groupthink.
3. **Streetlight Effect, Archive Pollution & Overclaiming**: Models gravitate toward easy marginal patches or extrapolate finite failed checks into universal impossibility theorems; mixing routine tweaks with genuine breakthroughs floods the shared archive.
4. **Closed Tooling & Engineering Friction Crowding Out Science**: Hard-coding evaluators as single-domain Python scorers, mistaking broken scripts for scientific failure, or burning context on rigid clerical forms prevents expansion into pure theory or open community scientific tools.
5. **Convergence Deadlocks & Human Attention Collapse**: Without objective saturation/convergence pathways and a calm governance gateway, the human Principal Investigator (PI) quickly degrades into a fatigued message router.

**GreatWall Agent takes a grounded stance**: treat frontier LLMs as high-bandwidth yet taste-fragile junior researchers, and build an **academic community around frontline explorers**—pushing concurrency isolation, state integrity, and lightweight indexing down into deterministic code while freeing all 8 role prompts into domain-agnostic scientific charters across **four orthogonal engineering pillars**.

---

## 2. System Overview & Four Core Pillars (`v0.5.0`)

![GreatWall Agent System Architecture](./docs/assets/greatwall_architecture.svg)

```mermaid
flowchart LR
    H["Human PI"] <-->|"Interactive scoping / Calm dashboard / Convergence sign-off"| SA["Human Gateway\nPersistent read-only gw_chief (Full code audit · Direct ops)\n+ DSH Read-only Workbench / Headless ACP Multi-Harness Runtime"]
    SA -.->|"Init / Slots / Reserve-slot leads / Communiqué"| CORE
    subgraph CORE["Host-Agnostic Concurrent Research Institute (8 Isolated Roles × 42 Narrow Tools · Phase 0 Open Science MCP/Skill/CLI)"]
        direction LR
        M1["1. Approach Trees & Micro-Repos\nClean blank desk × Companion Push/Clone × Git B+\n0% Solo -> 37% 11-Dim Reflection (.greatwall_trace) -> 62% Two-Beat Night Science -> 85% Two-Beat Seal\nPure-leaf short-slots for manuscript revision · Cross-Model / Cross-Harness"] --> M2["2. Reversed Blind Review & Pure 3-Shelf Library\nStage 1 Zero-Sandbox Triage -> Stage 2 True Blind Red-Team Sandbox\nCORE L3 / Tree-Verified / FIX / SALVAGE\nLightweight Index + Dual-Path Topic Surveys"]
        M2 --> M3["3. Chairless Dual-Session Poster Conference × 3-Seat Portfolio Council\nRead-only Forks of Sealed Explorers + 2 Async Guest Advisors\nSession 1 (R1 Poster -> R2 Micro-Batch Visits -> R3 Checkout) -> Dual Minutes -> Session 2\n2 Independent Portfolio Advisors + 1 Adjudicator · Local Checkout Projection"]
        M3 -.->|"Slots · Reversible Fallow · New Trees (2-Wave Shield) · Synthesis · Pool Pruning"| M1
    end
```

The architecture converges into **four orthogonal engineering pillars** across **8 physically privilege-separated standard roles × 42 narrow MCP tools**:

| Engineering Pillar | Core Mission | Key Mechanisms (`v0.5.0`) |
| :--- | :--- | :--- |
| **1. Infrastructure**<br>(Dual-Mode Bedrock & Gateway) | **Deterministic single-writer kernel + multi-harness ACP layer + calm PI command center** | Host-agnostic dual-pool single-writer Python/SQLite WAL kernel (34 clean business tables + 2 views + 5 tamper-proof triggers) running in **two modes**: (a) Thin Node.js DSH plugin (`runtime_port.js`, stdio JSON-RPC, bidirectional `fs.realpathSync` guards, read-only workbench UI); (b) **Per-Session Dynamic HTTP/SSE MCP Gateway** (per-session random Bearer token, binding-aware `tools/list` required-field stripping, dynamic `notifications/tools/list_changed` hot-mounting plus `static_holiday_declaration` dual-locking for static-MCP clients, RPC audit log) + **`core_python/runtime/` 4-harness sanitized ACP v2/v1 drivers** (zero custom OAuth code, monotonic Codex OAuth write-back against refresh-token drift, streaming idle watchdog, OS-readonly + unwrapped shell read whitelist + single-retry rejection recovery, Win32 Job Object zero-orphan cleanup, unified `.greatwall_trace/` projection & `acp_sessions.json` registry enabling cross-restart native `session/fork`). Paired with 3-channel scheduling and read-only `gw_chief`. |
| **2. Instrumentation Science**<br>(Minimalist Open Tooling) | **Phase 0 open science plugins + immutable experimental logbook** | Rejects heavy bureaucratic tool taxonomies and extra SQLite tables in favor of a lightweight `phase0_ecosystem.json` manifest registering standard external science **MCP servers** (bundled with a read-only `SymPy` symbolic algebra server `core_python/plugins/sympy_mcp_server.py`), **`agentskills.io` `SKILL.md` packs**, and the generic **`cli_runner`** adapter (Lean 4, C++/Rust/Julia, simulators, Conda/uv). Open roles receive whitelisted tools while sealed referee/chronicler roles have external plugins physically stripped. Preserves authority decoupling (zero-verdict pure theory starts), four-state error isolation ("unable to measure ≠ scientific failure"), Win32 3 GB/4 GB memory guardrails, and immutable `[Obs-###]` records. |
| **3. Logistics & Lineage**<br>(Trees & Micro-Repos) | **Append-only approach trees × GitHub-style node micro-repos** | Decouples append-only approach DAGs from dynamic concurrency quotas (supporting reversible fallow `slot_quota=0`). Abstracts every node into a GitHub-style micro-repo (`about / topics / README / packages`) under institute-wide View + Clone. Every new node starts on a clean blank desk where its companion `Clone`s needed donors at spawn, reads lossless ancestor conference checkout notes projected locally to `.greatwall_donors/_wave_<W>_checkout_notes.md` and full explorer traces projected to `.greatwall_trace/{INDEX.md, trace.md}`, and autonomously `Push`es curated snapshots at handoff. Runs a balanced rhythm (**`0% solo dive → 37% 11-dimension dual-lens expert reflection → 62% two-beat Night Science with dynamic tool hot-mounting → 85% two-beat handoff & zero-padding frontier queue`**), while isolating `REVISE_MANUSCRIPT` into pure-leaf short-slots. |
| **4. Library & Peer Review**<br>(Archive, Blind Review & Macro Governance) | **Lightweight index + topic surveys × reversed blind review × chairless dual-session poster conferences & 3-seat portfolio council** | Physically separated governance: `external_surveyor` (sole internet access, single-source classic cards `[R###]`), `library_chronicler` (offline, produces dual-path independent topic surveys `SURVEY-###`, a two-step same-session dual-minutes handoff between conference sessions—a full archive memo plus a concise ~750-word Session 2 signpost—and Stage 3 frozen five-piece delivery), `library_verifier` (**reversed two-stage blind review**: Stage 1 zero-sandbox Assume-True editorial triage → Stage 2 fresh blank dual-zone sandbox blinding author/lineage/Stage-1 scores, physically excluding external science plugins while granting read-only access to sanitized published archive & tool manuals, deterministically routing into three clean exits: `CORE L3 / VERIFIED_IN_TREE`, `FIX`, or `SALVAGE`), and **Chairless Dual-Session Poster Conferences × 3-Seat Independent Portfolio Council** (scientific discourse strictly decoupled from slot allocation, with mandatory human sign-off on any subproblem convergence). |

---

## 3. Documentation Map

> **Note**: Detailed engineering whitepapers and literature study notes are authored in Simplified Chinese.

| Document | Scope |
| :--- | :--- |
| **[`ARCHITECTURE.md`](./ARCHITECTURE.md)** | **`v0.5.0` Master System Architecture (Start Here)**: Design philosophy, dual-mode & multi-harness ACP boundaries, role isolation & plain-language deep dive into all four pillars |
| **[`ROADMAP.md`](./ROADMAP.md)** | **Problem Ledger & Open Research Agenda (`v0.5.0`)**: Full `v0.1 → v0.5.0` ledger, P0–P3 roadmap (standalone Python daemon, multi-harness live certification, iso-budget ablations, container sandboxes) |
| **[`docs/agent_kb_v0_3/`](./docs/agent_kb_v0_3/README.md)** | **Authoritative Four-Pillar Whitepapers & SQLite DDL (`v0.5.0`)**: Zero-prerequisite subsystem papers, state machines, migrations & 42-tool specifications |
| **[`greatwall-v6up/MODULE_MAP.md`](./greatwall-v6up/MODULE_MAP.md)** | **`v0.5.0` One-Page Code Map**: Module boundaries, `< 900`-line file redlines & verification commands |
| **[`docs/dsh_development_handbook.md`](./docs/dsh_development_handbook.md)** | **DSH Plugin Engineering Handbook**: Cordis bundles, Presets, Schema, session hosting & Windows pitfalls |
| **[`docs/paper_study/README.md`](./docs/paper_study/README.md)** | **Frontier Literature Archive**: 37+ in-depth Chinese reviews of autonomous-discovery papers and engineering posts |
| **[`docs/archive/README.md`](./docs/archive/README.md)** | **Historical Design & Audit Archive**: Post-OSS release history and pre-OSS design manuscripts/audits |
| **[`REFERENCES.md`](./REFERENCES.md)** & **[`CONTRIBUTING.md`](./CONTRIBUTING.md)** | Complete bibliography and contribution guide (Apache 2.0 + DCO 1.1) |

---

## 4. Quick Start & Local Verification

### 1. Prerequisites
- **DeepSeek Harness (DSH)**: `>= 0.2.2-rc.3 < 0.3.0-0` (recommended `0.2.2-rc.5`)
- **Node.js**: `>= 22.19.0` or `>= 24.0.0`
- **Python**: `>= 3.11` (control plane uses standard library only; install `numpy` / `scipy` / `sympy` / `lean` per domain task)

### 2. Clone and Mount into a DSH Profile

```bash
git clone https://github.com/Qingzhu093/greatwall-agent.git
```

Link `greatwall-v6up/dsh_plugin` inside `~/.dsh/profiles/desktop/package.json` (or your Web / CLI Profile) and add it to `dsh.profile.bundles`:

```json
{
  "dependencies": {
    "dsh-greatwall-v6up": "link:/path/to/greatwall-agent/greatwall-v6up/dsh_plugin"
  },
  "dsh": {
    "profile": {
      "bundles": ["...other bundles...", "dsh-greatwall-v6up"]
    }
  }
}
```

Select the **`长城 · 科研总控 (gw-chief)`** preset in DSH to start interactive research scoping (or use the minimalist `greatwall_orchestrate` tool for headless CLI orchestration), and open the right-hand research workbench panel.

### 3. Local Full-Stack Verification & Multi-Harness Doctor

```powershell
# 1. Full Python regression suite (open science ecosystem, ACP multi-harness sanitizers & gateway, chairless dual-session poster conferences, reversed blind review, <900-line contracts & lossless hot migration)
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m unittest discover -s tests -p 'test_*.py'"

# 2. Official multi-harness auth & live model inventory probe (0-token metadata query)
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m core_python.daemon.cli auth status --models"

# 3. Standalone zero-DSH workspace init, daemon start, and optional stdio gw_chief MCP bridge
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m core_python.daemon.cli init --workspace /path/to/research_ws --contract /path/to/parse0_contract.json"
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m core_python.daemon.cli start --workspace /path/to/research_ws"
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m core_python.daemon.cli mcp-chief --workspace /path/to/research_ws"

# 4. Cross-layer contract sync, frontend build, full Node test suite & Doctor health checks
pwsh -NoProfile -Command "Set-Location greatwall-v6up/dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```

---

## 5. Repository Structure

```text
greatwall-agent/
├── README.md                       # Chinese overview (v0.5.0)
├── README_EN.md                    # English overview (this file · v0.5.0)
├── ARCHITECTURE.md                 # v0.5.0 master architecture guide (philosophy + dual-mode ACP + four-pillar deep dive)
├── ROADMAP.md                      # Problem ledger & open research roadmap
├── REFERENCES.md                   # Complete academic & engineering bibliography
├── CONTRIBUTING.md                 # Contribution guidelines & DCO 1.1 sign-off
├── LICENSE & NOTICE                # Apache License 2.0 & third-party notices
├── greatwall-v6up/                 # v0.5.0 modular runnable codebase (every source file < 900 lines)
│   ├── MODULE_MAP.md               # One-page module map & verification commands
│   ├── core_python/                # Host-agnostic Python Single-Writer kernel (34 clean tables + 2 views, Per-Session MCP gateway, 4-harness ACP runtime, Phase 0 open ecosystem + SymPy plugin, 8 standard roles / 42 tools)
│   ├── dsh_plugin/                 # DSH Cordis plugin (8 Presets, runtime_port.js, sessions/, host/, orchestrator/, client_src/)
│   └── tests/                      # Python architecture contracts, clean-room migrations, open ecosystem & ACP portability regression suite
└── docs/
    ├── agent_kb_v0_3/              # Authoritative four-pillar architecture papers & SQLite DDL (synced to v0.5.0)
    ├── dsh_development_handbook.md # DSH plugin engineering handbook
    ├── paper_study/                # 37+ frontier literature reviews
    ├── reports/                    # Empirical experiment reports (v0.5.0 R1 & v0.4.4 R1 PDF/TeX/figures, cross-harness notes)
    ├── assets/                     # Architecture diagram assets
    └── archive/                    # Post-OSS history & pre-OSS archives
```

---

## 6. Contributing & License

Issues, discussions, and PRs are warmly welcome—from long-horizon cross-domain soak tests and Docker/WSL2 container sandboxes to Lean 4 / domain MCP scientific plugins, workbench UI polish, and controlled iso-budget empirical ablations. Please read [`CONTRIBUTING.md`](./CONTRIBUTING.md) and sign commits with `git commit -s` (DCO 1.1).

Licensed under **[Apache License 2.0](./LICENSE)**. Third-party attributions are listed in **[`NOTICE`](./NOTICE)**.
