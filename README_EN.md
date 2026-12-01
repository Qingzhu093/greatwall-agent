# GreatWall Agent

**English** | [简体中文](./README.md)

> **An open-source multi-agent experimental testbed for long-horizon, multi-school concurrent autonomous scientific discovery**  
> **Release Status**: `v0.4.0` (Clean-Room Full-Stack Upgrade · 8 physically isolated roles × 46 narrow MCP tools, Structured JSON Write × Clean Markdown Read, GitHub-style Node Micro-Repos, Pure 3-Shelf Library & 4-Outlet Blind Review, NGT Blind-Round Conferences & domain-agnostic research taste prompts; verified via deep CLI probes and a 54-node real-world replay fixture, not a turnkey production tool)  
> **License**: [Apache License 2.0](./LICENSE) + [DCO 1.1](./CONTRIBUTING.md#三许可证与-dcodeveloper-certificate-of-origin签署要求) ｜ **Runtime Stack**: [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) `>= 0.2.2-rc.5` × Python `3.11+` × [MCP](https://modelcontextprotocol.io)

---

> ⚠️ **Candid Upfront Notice**  
> GreatWall Agent is an actively iterated research testbed. `v0.4.0` is a zero-compromise clean-room overhaul driven by 14 foundational defects (`B-01 ~ B-14`) uncovered across six real long-horizon Desktop runs plus 20 mid-layer bugs (`M-01 ~ M-20`) caught during full-stack CLI stress testing. The codebase passes the core Python regression suite (**50+ tests / 0 failures**, including `< 900`-line module guards and lossless `v0.2.0` migration), **64/64** Node full-stack & scripted E2E tests, **8/8** Doctor checks, **5/5** deep CLI mechanism probes, and a **6/6** full-stack replay against a real 54-node migrated workspace.  
> At the same time, we state our boundaries candidly: controlled iso-budget ablations comparing this multi-agent institute against bare single-agent baselines across diverse scientific domains remain ahead, and Desktop execution currently relies on an application-level soft sandbox (no Docker/WSL2 kernel container isolation yet).  
> Open-sourced under **Apache 2.0 + DCO** so researchers and engineers can inspect, adapt, test, and evolve frontier AI-for-Science multi-agent architectures together.

---

## 1. Why GreatWall Agent?

When running LLMs for 10+ hours across concurrent mathematical proofs, algorithm design, or open-ended mechanistic discovery, single agents and naive multi-agent swarms quickly hit five structural walls:

1. **Long-Context Degradation & Local Attractor Traps**: Past hundreds of thousands of tokens, models anchor on early hacks and spin inside low-value local optima instead of stepping back to rethink mechanisms.
2. **Diversity Collapse Under Concurrency**: Sharing unverified drafts early—or letting the first speaker anchor everyone in a group discussion—collapses parallel compute into expensive groupthink.
3. **Streetlight Effect, Archive Pollution & Overclaiming**: Models gravitate toward easy marginal patches or extrapolate finite failed searches into universal impossibility claims; mixing routine tweaks with genuine breakthroughs quickly floods the shared archive.
4. **Engineering Friction Crowding Out Science**: Rigid 8,000-character forms, 60-second snapshot timeouts across thousands of nested files, blaming explorers for broken evaluators, and dumping raw nested JSON objects into LLM context turn researchers into clerical workers.
5. **Human Attention Collapse**: Humans can effectively steer only 3–5 active threads at once; exposing dozens of raw worker sessions and verbose ledgers turns the PI into a fatigued message router.

**GreatWall Agent `v0.4.0`** responds by combining **DeepSeek Super-agent**, **The Bitter Lesson**, and **`The Station` / `Cogentic` / `OpenAI CDC`** principles: **push deterministic state machines, isolation, cleanup, and integrity checks down into a clean Python/SQLite kernel, and free all 8 role prompts to focus purely on domain-agnostic scientific taste, first-principles reasoning, and critical peer debate**.

---

## 2. System Overview & Four Core Pillars (`v0.4.0`)

![GreatWall Agent System Architecture](./docs/assets/greatwall_architecture.svg)

`v0.4.0` enforces a clean **CQRS Read/Write Split ("Structured JSON Write, Clean Markdown Read")**: models write validated fields via strict JSON Tool Schemas into SQLite, while high-density reading views (`pull_lineage(tree)` and `get_library_overview`) are deterministically rendered by Python into clean Markdown with zero JSON key-name bloat:

```mermaid
flowchart LR
    H["Human PI"] <-->|"Natural-language steering / Calm read-only dashboard"| SA["Human Gateway\nPersistent gw_chief (Read-only code audit + Direct ops)\n+ Archive Map & Node Micro-Repo Workbench"]
    SA -.->|"Init / Tree slots / Leads / Communiqué / 45% Takeover"| CORE
    subgraph CORE["Concurrent Autonomous Research Institute (8 Roles × 46 Narrow Tools)"]
        direction LR
        M1["1. Node Micro-Repos & Shift Rhythm\n0% Single-Q Focus -> 37% Dual-Lens Reflection\n-> 62% Night Science -> 85% HANDOFF_SEAL\n.parent_archive hardlink hygiene (<1s)"] --> M2["2. 4-Outlet Blind Review & Pure 3-Shelf Library\n10MB auto-cleaned capsules -> Dual-Zone Sandbox\nCORE L3 / VERIFIED_IN_TREE / REVISE / L2\nJSON metadata shell + Clean overview_md"]
        M2 --> M3["3. NGT Pulsed Conference & Communiqué\nRecursive CTE ancestry dedup -> <6KB Top Cards\nR1 NGT Blind Posts -> R2 Blind-Spot Critique\nReversible Fallow / Synthesis / Convergence"]
        M3 -.->|"Reversible Fallow · New Trees · Synthesis · Next Q"| M1
    end
```

The system is organized into **four orthogonal engineering pillars** covering **8 physically privilege-separated roles × 46 narrow MCP tools**:

| Engineering Pillar | Plain-Language Role | Key Mechanisms (`v0.4.0`) |
| :--- | :--- | :--- |
| **1. Infrastructure**<br>(Runtime Bedrock & Gateway) | **Deterministic concurrency bedrock + calm PI command center** | Thin Node DSH plugin + dual-pool single-writer Python/SQLite clean-room kernel (33 business tables + 2 FTS5 + 2 views + 4 tamper-proof triggers + 1 epoch trigger), transactional Outbox (incl. live `REFRESH_ARCHIVE_MAP` dispatch), `host.lock`, `epoch_id`, and `fs.realpathSync` bidirectional sandbox guards. Persistent **`gw_chief`** provides read-only workspace/capsule inspection and 6 direct mandate operations under tree-aware pinned cards, `Executive Diff` approval cards, and strict `AUTOPILOT` contracts. |
| **2. Instrumentation Science**<br>(Works) | **Trustworthy measurement lab with pure scientific boundaries** | Domain-agnostic isolated runner (`VERDICT / PROBE / ENV`; `probe / official / heavy` tiers; zero-verdict start allowed for pure theory); mandatory instrument manuals (`purpose_one_liner` + `usage_manual_md`); instant frozen code snapshots per official observation; direct discriminator evaluation on frozen snapshots; **`v0.4` enforces a pure scientific boundary (rejects clerical/packaging tickets) and runtime stability for healthy primary instruments**. |
| **3. Logistics & Lineage**<br>(Shifts & Micro-Repos) | **GitHub-style node micro-repos × elastic multi-cursor trees** | Decouples append-only approach trees (DAG) from elastic concurrency quotas (`slot_quota`, zero-debt invariant $\sum k_i \le M$ + reversible fallow `slot_quota=0`). Shift rhythm runs **`0% (<3.5KB focused brief) → 37% (Station 9-dimension dual-lens expert reflection) → 62% (Night Science) → 85% (HANDOFF_SEAL)`** (revision short-slots bypass forced watermark grinding). Replaces 8k-char boilerplate forms with `save_spawn_guidance (<=600 chars)`, structured micro-repos (`about_md / topics / readme_md / headline_summary / packages`), **`pull_lineage` (`tree <4KB / readme / filter / checkout`)**, `.parent_archive/` hardlink hygiene (`<1s` handoff), and graceful draining on slot reduction. |
| **4. Library & Peer Review**<br>(Pure 3-Shelf Archive & NGT Conferences) | **Decision-changing archive × 4-outlet blind review × NGT conferences** | 4 physically separated roles: `external_surveyor` (sole internet access via `query_academic_sources`, single-source cards), `library_verifier` (dual-zone blank sandbox with 4 outlets: `CORE L3`, `VERIFIED_IN_TREE` badge writeback to sealed nodes, `REVISE` short-slot with auto `REVISION_TASK.md` & `INCREMENTAL_DIFF.md`, and `L2` counterexamples + wreck salvage), `library_chronicler` (objective `publish_archive_map`, on-demand surveys, Stage 3 frozen delivery supporting `PAUSED_SATURATED` closure), and `conference_chair` (recursive CTE ancestry dedup, `<6KB` top cards, **R1 NGT blind posting**, domain-agnostic cross-school critique, and three-part `Wave Communiqué`). `get_library_overview` renders a clean Markdown overview without truncating subproblem goals or the archive map. |

---

## 3. Documentation Map

> **Note**: Detailed engineering whitepapers and literature study notes are authored in Simplified Chinese.

| Document | Scope |
| :--- | :--- |
| **[`ARCHITECTURE.md`](./ARCHITECTURE.md)** | **`v0.4.0` Master System Architecture (Start Here)**: Philosophy, CQRS JSON-Write / Markdown-Read pattern, 8 roles × 46 tools, four pillars in detail & candid limitations |
| **[`docs/agent_kb_v0_3/`](./docs/agent_kb_v0_3/README.md)** | **Authoritative Four-Pillar Whitepapers & SQLite DDL (upgraded to `v0.4.0`)**: Master index, 4 independent engineering papers, and exact clean-room SQLite DDL & migration spec |
| **[`greatwall-v6up/MODULE_MAP.md`](./greatwall-v6up/MODULE_MAP.md)** | **`v0.4.0` One-Page Code Map**: Module boundaries, `< 900`-line file redlines, and verification commands |
| **[`ROADMAP.md`](./ROADMAP.md)** | **Problem Ledger & Future Roadmap**: Full `v0.3.x → v0.4.0` clean-room ledger and upcoming plans (controlled ablations, container sandboxes, `Harness²`, ACP/heterogeneous swarms) |
| **[`docs/dsh_development_handbook.md`](./docs/dsh_development_handbook.md)** | **DSH `0.2.2-rc.5` Engineering Handbook**: Objective reference for Cordis bundles, Presets, RC5 Schema, session hosting, and Windows pitfalls |
| **[`docs/paper_study/README.md`](./docs/paper_study/README.md)** | **Frontier Literature Archive**: 37+ in-depth Chinese reviews of papers and engineering posts |
| **[`docs/archive/README.md`](./docs/archive/README.md)** | **Historical Design & Audit Archive**: Post-OSS release history and pre-OSS internal archives |
| **[`REFERENCES.md`](./REFERENCES.md)** & **[`CONTRIBUTING.md`](./CONTRIBUTING.md)** | Complete bibliography and contribution guide (Apache 2.0 + DCO 1.1) |

---

## 4. Quick Start & Local Verification

### 1. Prerequisites
- **DeepSeek Harness (DSH)**: `>= 0.2.2-rc.5 < 0.3.0-0`
- **Node.js**: `>= 22.19.0` or `>= 24.0.0`
- **Python**: `>= 3.11` (control plane uses standard library only; install `numpy` / `scipy` / `sympy` / `lean` per domain task)

### 2. Clone and Mount into a DSH Profile

```bash
git clone https://github.com/Qingzhu093/greatwall-agent.git
```

Link `greatwall-v6up/dsh_plugin` inside `~/.dsh/profiles/desktop/package.json` (or your Web Profile) and add it to `dsh.profile.bundles`:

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

Select the **`长城 · 科研总控 (gw-chief)`** preset in DSH to initiate interactive research orchestration (a minimalist 4-action `greatwall_orchestrate` tool is retained for CLI/headless automation).

### 3. Local Full-Stack Verification

```powershell
# 1. Core Python regression suites (v0.4 clean-room gates, M-16~M-20 guards, <900-line contracts, v0.2 lossless migration, concurrency)
pwsh -NoProfile -Command "Set-Location greatwall-v6up; python -m unittest tests/test_v04_cleanroom_and_replay.py tests/test_architecture_contracts.py tests/test_v03_migration_and_infra.py tests/test_phase2_concurrency_and_cancel.py tests/test_v032_upgrade.py tests/test_p1_db_and_runner.py -v"

# 2. Cross-layer contract sync, frontend build, 64 Node tests (incl. dual scripted E2E pipelines) & Doctor 8/8 checks
pwsh -NoProfile -Command "Set-Location greatwall-v6up/dsh_plugin; node tools/build_contracts.mjs; npm run build:client; npm test; npm run doctor"
```

---

## 5. Repository Structure

```text
greatwall-agent/
├── README.md                       # Chinese overview (v0.4.0)
├── README_EN.md                    # English overview (this file · v0.4.0)
├── ARCHITECTURE.md                 # v0.4.0 master architecture guide
├── ROADMAP.md                      # Problem ledger & future evolution roadmap
├── REFERENCES.md                   # Complete academic & engineering bibliography
├── CONTRIBUTING.md                 # Contribution guidelines & DCO 1.1 sign-off
├── LICENSE & NOTICE                # Apache License 2.0 & third-party notices
├── greatwall-v6up/                 # v0.4.0 modular runnable codebase (every source file < 900 lines)
│   ├── MODULE_MAP.md               # One-page module map & verification commands
│   ├── core_python/                # Python Single-Writer kernel (33 business tables + 2 FTS5, 8 roles / 46 tools, Station 9-lens reflection)
│   ├── dsh_plugin/                 # DSH Cordis plugin (8 Presets, runtime/, sessions/, host/, orchestrator/, client_src/)
│   └── tests/                      # Python regression suite & replay_v04 multi-paradigm golden fixtures
└── docs/
    ├── agent_kb_v0_3/              # Authoritative four-pillar architecture papers & SQLite DDL (upgraded to v0.4.0)
    ├── dsh_development_handbook.md # DSH 0.2.2-rc.5 engineering handbook
    ├── paper_study/                # 37+ frontier literature reviews
    ├── assets/                     # Architecture diagram assets
    └── archive/                    # Post-OSS history & pre-OSS archives
```

---

## 6. Contributing & License

Issues, discussions, and PRs are warmly welcome—from live Desktop soak tests and container sandboxes to UI polish, new domain MCP/Skill plugins, and controlled empirical ablations on autonomous scientific discovery. Please read [`CONTRIBUTING.md`](./CONTRIBUTING.md) and sign commits with `git commit -s` (DCO 1.1).

Licensed under **[Apache License 2.0](./LICENSE)**. Third-party attributions are listed in **[`NOTICE`](./NOTICE)**.
