# GreatWall Agent

**English** | [简体中文](./README.md)

> **An open-source multi-agent experimental testbed for long-horizon, multi-school concurrent autonomous scientific discovery**  
> **Current Version**: `v0.4.4-alpha.1` (8 physically isolated standard roles × 42 narrow MCP tools · Four Core Engineering Pillars · Parse 0 Heterogeneous Model Routing · Two-Beat Cognitive Rhythm & Night Science · Reversed Two-Stage Blind Review · Chairless Dual-Session Poster Conferences × Dual Minutes × 3-Seat Independent Portfolio Council · Open-Plugin 3-Layer Instrumentation Bedrock · GitHub-Style Node Micro-Repos; actively iterated research testbed, not a turnkey production tool)  
> **License**: [Apache License 2.0](./LICENSE) + [DCO 1.1](./CONTRIBUTING.md#三许可证与-dcodeveloper-certificate-of-origin签署要求) ｜ **Runtime Stack**: [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) `>= 0.2.2-rc.3` (recommended `0.2.2-rc.5`) × Python `3.11+` × [MCP](https://modelcontextprotocol.io)

---

> ⚠️ **Candid Upfront Notice**  
> GreatWall Agent is an actively iterated open experimental testbed. Following multiple multi-hour Desktop/CLI stress campaigns, controlled macro-governance ablations, and clean-room overhauls, `v0.4.4-alpha.1` delivers a hardened single-writer SQLite state kernel, heterogeneous model routing, chairless dual-session poster conferences with a 3-seat portfolio council, lossless idempotent migrations, and full-stack automated contract & regression suites (including strict `< 900`-line modular file guards, Python regressions, 94 Node orchestrator/sandbox tests, and `doctor` 8/8 health checks).  
> We remain candid about our boundaries: controlled iso-budget ablations comparing this multi-agent research institute against bare single-agent baselines across diverse domains remain ahead; Desktop execution currently uses an application-level soft sandbox (Docker/WSL2 kernel-level container isolation is P0 on the roadmap); and gradient-free non-scalar scientific discovery remains a fundamental open challenge.  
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

## 2. System Overview & Four Core Pillars (`v0.4.4-alpha.1`)

![GreatWall Agent System Architecture](./docs/assets/greatwall_architecture.svg)

```mermaid
flowchart LR
    H["Human PI"] <-->|"Interactive scoping / Calm dashboard / Convergence sign-off"| SA["Human Gateway\nPersistent read-only gw_chief (Full code audit · Direct ops)\n+ Read-only Workbench (3-Question Signals · Surveys · Micro-Repos)"]
    SA -.->|"Init / Slots / Reserve-slot leads / Communiqué"| CORE
    subgraph CORE["Concurrent Autonomous Research Institute (8 Isolated Roles × 42 Narrow Tools)"]
        direction LR
        M1["1. Approach Trees & Micro-Repos\nClean blank desk × Companion Push/Clone × Git B+\n0% Solo -> 37% 11-Dim Reflection -> 62% Two-Beat Night Science -> 85% Two-Beat Seal\nPure-leaf short-slots for manuscript revision · Heterogeneous Routing"] --> M2["2. Reversed Blind Review & Pure 3-Shelf Library\nStage 1 Zero-Sandbox Triage -> Stage 2 True Blind Red-Team Sandbox\nCORE L3 / Tree-Verified / FIX / SALVAGE\nLightweight Index + Dual-Path Topic Surveys"]
        M2 --> M3["3. Chairless Dual-Session Poster Conference × 3-Seat Portfolio Council\nRead-only Forks of Sealed Explorers + 2 Async Guest Advisors\nSession 1 (R1 Poster -> R2 Micro-Batch Visits -> R3 Checkout) -> Dual Minutes -> Session 2\n2 Independent Portfolio Advisors + 1 Adjudicator · Local Checkout Projection"]
        M3 -.->|"Slots · Reversible Fallow · New Trees (2-Wave Shield) · Synthesis · Pool Pruning"| M1
    end
```

The architecture converges into **four orthogonal engineering pillars** across **8 physically privilege-separated standard roles × 42 narrow MCP tools**:

| Engineering Pillar | Core Mission | Key Mechanisms (`v0.4.4`) |
| :--- | :--- | :--- |
| **1. Infrastructure**<br>(Runtime Bedrock & Gateway) | **Deterministic single-writer bedrock + calm PI command center** | Thin Node.js DSH plugin × dual-pool single-writer Python/SQLite WAL kernel (34 clean business tables + 2 views + 5 tamper-proof triggers), transactional Outbox, `host.lock`, `epoch_id`, Parse 0 6-strategy heterogeneous model routing, and bidirectional `fs.realpathSync` sandbox guards. Enforces Structured JSON Write × Clean Markdown Read, cleanly separates host 50 KB physical limits from elastic plugin budgets, runs **three-channel scheduling** (mainline slots, unrestricted Reserve Slots for human/ad-hoc leads, and per-tree revision short-slots) with graceful draining, and pairs read-only **`gw_chief`** with a zero-dependency workbench UI. |
| **2. Instrumentation Science**<br>(Open Tooling Bedrock) | **3-layer orthogonal experimental lab for open community plugins** | Unified tool registry + mandatory Usage Manuals + four native adapters (`python_eval`, `cli_runner`, `mcp_plugin`, `toolkit_lib`) supporting custom scripts, Lean 4, C++/Rust/Julia, external simulators, and community scientific plugins. **Orthogonally decouples tool function from acceptance authority** (tools default to `RESEARCH_TOOL`; only explicit `Parse 0` entries act as `BENCHMARK_GATE`, enabling zero-verdict pure theory starts). Enforces four-state error isolation ("unable to measure ≠ scientific failure") and instant frozen code snapshots, keeping `works_engineer` focused on cross-wave reusable scientific infrastructure. |
| **3. Logistics & Lineage**<br>(Trees & Micro-Repos) | **Append-only approach trees × GitHub-style node micro-repos** | Decouples append-only approach DAGs from dynamic concurrency quotas (supporting reversible fallow `slot_quota=0`). Abstracts every node into a GitHub-style micro-repo (`about / topics / README / packages`) under institute-wide View + Clone. Every new node starts on a clean blank desk where its companion `Clone`s needed donors at spawn, reads lossless ancestor conference checkout notes projected locally to `.greatwall_donors/_wave_<W>_checkout_notes.md`, and autonomously `Push`es curated snapshots at handoff via a `git status`-like inventory. Runs a balanced rhythm (**`0% solo dive → 37% 11-dimension dual-lens expert reflection & paradigm check → 62% two-beat Night Science → 85% two-beat handoff & zero-padding frontier queue`**), while isolating `REVISE_MANUSCRIPT` into pure-leaf short-slots (never restricting Reserve Slots). |
| **4. Library & Peer Review**<br>(Archive, Blind Review & Macro Governance) | **Lightweight index + topic surveys × reversed blind review × chairless dual-session poster conferences & 3-seat portfolio council** | Physically separated governance: `external_surveyor` (sole internet access, single-source classic cards `[R###]`), `library_chronicler` (offline, produces dual-path independent topic surveys `SURVEY-###`, a two-step same-session dual-minutes handoff between conference sessions—a full archive memo plus a concise ~750-word Session 2 signpost—and Stage 3 frozen five-piece delivery), `library_verifier` (**reversed two-stage blind review**: Stage 1 zero-sandbox Assume-True editorial triage → Stage 2 fresh blank dual-zone sandbox blinding author/lineage/Stage-1 scores while granting read-only access to sanitized published archive & tool manuals, deterministically routing into three clean exits: `CORE L3 / VERIFIED_IN_TREE`, `FIX`, or `SALVAGE`), and **Chairless Dual-Session Poster Conferences × 3-Seat Independent Portfolio Council** (scientific discourse is strictly decoupled from slot allocation: read-only forks of sealed frontline explorers plus 2 async cross-disciplinary guest advisors run two sessions of R1 blind posters → R2 micro-batch visits with neutral crowding feedback → R3 self-contained checkout notes; afterward, 2 independent bystander portfolio advisors write blind resource proposals and 1 stateless adjudicator commits 10 orthogonal communiqué actions with mandatory human sign-off on any subproblem convergence). |

---

## 3. Documentation Map

> **Note**: Detailed engineering whitepapers and literature study notes are authored in Simplified Chinese.

| Document | Scope |
| :--- | :--- |
| **[`ARCHITECTURE.md`](./ARCHITECTURE.md)** | **`v0.4.4` Master System Architecture (Start Here)**: Design philosophy, open-source ethos, *Engineering Cybernetics* tensions, role isolation & plain-language deep dive into all four pillars |
| **[`ROADMAP.md`](./ROADMAP.md)** | **Problem Ledger & Open Research Agenda (`v0.4.4`)**: Full `v0.1 → v0.4.4` ledger, P0–P3 roadmap (container sandboxes, iso-budget ablations, *Harness²* dual-track KB, ACP & heterogeneous LLM swarms) |
| **[`docs/agent_kb_v0_3/`](./docs/agent_kb_v0_3/README.md)** | **Authoritative Four-Pillar Whitepapers & SQLite DDL (`v0.4.4`)**: Zero-prerequisite subsystem papers, state machines, migrations & 42-tool specifications |
| **[`greatwall-v6up/MODULE_MAP.md`](./greatwall-v6up/MODULE_MAP.md)** | **`v0.4.4` One-Page Code Map**: Module boundaries, `< 900`-line file redlines & verification commands |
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

### 3. Local Full-Stack Verification

```powershell
# 1. Full Python regression suite (chairless dual-session poster conferences, 3-seat portfolio council, reversed blind review, 3-channel slots, <900-line contracts & lossless hot migration)
pwsh -NoProfile -Command "Set-Location greatwall-v6up; uv run --with pytest python -m pytest -q --ignore=tests/legacy_v03 --ignore=tests/test_v031_operator_plane.py"

# 2. Cross-layer contract sync, frontend build, full Node test suite & Doctor health checks
pwsh -NoProfile -Command "Set-Location greatwall-v6up/dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```

---

## 5. Repository Structure

```text
greatwall-agent/
├── README.md                       # Chinese overview (v0.4.4-alpha.1)
├── README_EN.md                    # English overview (this file · v0.4.4-alpha.1)
├── ARCHITECTURE.md                 # v0.4.4 master architecture guide (philosophy + four-pillar deep dive)
├── ROADMAP.md                      # Problem ledger & open research roadmap
├── REFERENCES.md                   # Complete academic & engineering bibliography
├── CONTRIBUTING.md                 # Contribution guidelines & DCO 1.1 sign-off
├── LICENSE & NOTICE                # Apache License 2.0 & third-party notices
├── greatwall-v6up/                 # v0.4.4 modular runnable codebase (every source file < 900 lines)
│   ├── MODULE_MAP.md               # One-page module map & verification commands
│   ├── core_python/                # Python Single-Writer kernel (34 clean tables + 2 views, 8 standard roles / 42 tools, 11-dim reflection & scientific charters)
│   ├── dsh_plugin/                 # DSH Cordis plugin (8 Presets, runtime/, sessions/, host/, orchestrator/, client_src/)
│   └── tests/                      # Python architecture contracts, clean-room migrations & full regression suite
└── docs/
    ├── agent_kb_v0_3/              # Authoritative four-pillar architecture papers & SQLite DDL (synced to v0.4.4-alpha.1)
    ├── dsh_development_handbook.md # DSH plugin engineering handbook
    ├── paper_study/                # 37+ frontier literature reviews
    ├── assets/                     # Architecture diagram assets
    └── archive/                    # Post-OSS history & pre-OSS archives
```

---

## 6. Contributing & License

Issues, discussions, and PRs are warmly welcome—from long-horizon cross-domain soak tests and Docker/WSL2 container sandboxes to Lean 4 / domain MCP scientific plugins, workbench UI polish, and controlled iso-budget empirical ablations. Please read [`CONTRIBUTING.md`](./CONTRIBUTING.md) and sign commits with `git commit -s` (DCO 1.1).

Licensed under **[Apache License 2.0](./LICENSE)**. Third-party attributions are listed in **[`NOTICE`](./NOTICE)**.
