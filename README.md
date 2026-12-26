<div align="center">

<img src="docs/assets/banner.svg" alt="Forge Workbench — Local-first bootstrap, continuity, and capability intelligence for coding agents" width="100%">

<br/>

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-22c55e?style=flat-square)](LICENSE)
[![Local-First](https://img.shields.io/badge/mode-local--first%20%7C%20offline-f97316?style=flat-square)](docs/ARCHITECTURE.md)
[![Agents](https://img.shields.io/badge/agents-Codex%20%7C%20Claude%20%7C%20Antigravity%20%7C%20Hermes%20%7C%20OpenClaude-0ea5e9?style=flat-square)](docs/AGENTS.md)
[![Dependencies](https://img.shields.io/badge/core%20deps-PyYAML%20only-64748b?style=flat-square)](pyproject.toml)

<p><strong>Local-first project bootstrap, zero-trust session continuity, and capability intelligence for coding agents.</strong></p>

<p>
  <a href="#why-forge-workbench">Why Forge Workbench</a> ·
  <a href="#30-second-quick-start">Quick Start</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#core-capabilities">Capabilities</a> ·
  <a href="#supported-agent-adapters">Agents</a> ·
  <a href="#cli-reference">CLI Reference</a> ·
  <a href="#documentation-hub">Docs</a>
</p>

</div>

---

**Forge Workbench** is an independent, offline-capable CLI and curated capability library (`forge-workbench`, import `forge_workbench`). It equips any repository with portable skills, role templates, polyglot impact maps, revision-bound handoffs, supervised validation evidence, and a private local resource hub — **with zero mandatory paid providers, zero background daemons, and zero automatic execution of third-party code.**

---

## Why Forge Workbench?

| Pain point in multi-agent coding | Without Forge Workbench | With Forge Workbench |
| --- | --- | --- |
| **Session amnesia & drift** | Next agent trusts stale verbal summaries after `HEAD` moved | `resume`, `handoff check`, `handoff verify` and `handoff gate` cross-check Git `HEAD`, working tree, validation freshness, lint and security |
| **Overwritten instructions** | Templates clobber hand-written `AGENTS.md` / `CLAUDE.md` | SHA-256 block-scoped ownership manifest with preimage rollback journal (`init`, `managed remove`, `migrate`) |
| **Agent lock-in** | Rules and skills duplicated manually across IDEs/CLIs | Native adapters for **Codex**, **Claude Code**, **Antigravity**, **Hermes**, and **OpenClaude** + cross-agent `memory` export |
| **Blind dependency edits** | Editing core modules breaks unseen tests or entrypoints | `map --impact FILE` traces direct/transitive dependents, communities, hubs, and affected tests offline |
| **Scattered stars & bookmarks** | Hundreds of saved repos forgotten in GitHub/browsers | Private `~/.forge-workbench` catalog + offline **SQLite FTS5 / Hybrid RRF** search + task-aware ranking with project feedback |
| **Unsafe auto-execution** | Tools silently run unreviewed scripts or leak tokens | Strictly non-executing by default; `validate --approve` redacts secrets and terminates timed-out process trees |

---

## 30-Second Quick Start

Requirements: **Python 3.10+**, `PyYAML>=6.0.3,<7`. Optional: `git`, `gh` CLI (GitHub stars & catalog maintenance), and local Ollama.

```powershell
# 1. Install core CLI (local-first, PyYAML only)
py -m pip install -e .

# Optional extras:
# py -m pip install -e ".[semantic]"  # Hybrid vector + BM25 RRF search (sqlite-vec + FastEmbed ONNX)
# py -m pip install -e ".[ingest]"    # PDF/Office/HTML extraction for local docs search (markitdown)

# 2. Verify catalogs, tools, and local hardware/Ollama tiers
forge-workbench doctor --hardware

# 3. Preview and bootstrap portable skills + managed instructions into a project
forge-workbench init . --agent all --area frontend --area qa-testing --dry-run
forge-workbench init . --agent all --area frontend --area qa-testing

# 4. Generate continuity handoff, check pre-flight readiness, and map blast radius
forge-workbench resume .
forge-workbench handoff gate .
forge-workbench map . --impact src/app.py
```

### What it looks like in your terminal

```text
$ forge-workbench handoff gate .
# Forge Workbench — Harness Pre-Flight Gate (PASS, 100/100)

Project: `my-service` | Ready: **yes**

- [PASS] **revision_drift**: HEAD matches baseline 2d5e2c9a1b04.
- [PASS] **validation_evidence**: Validation passed at HEAD 2d5e2c9a1b04 (clean tree).
- [PASS] **handoff_lint**: 0 findings across 4 tasks and 3 decisions.
- [PASS] **security_audit**: 0 security findings across 18 checked files.
- [PASS] **managed_transaction**: No pending managed-file transactions.
- [PASS] **task_blockers**: No blocked tasks recorded.
- [PASS] **open_hypotheses**: No open investigation hypotheses.
```

> **Legacy projects & private home:** Existing catalogs in `~/.ai-workbench-hub` are copied once to `~/.forge-workbench` (leaving the old folder intact for rollback). New projects store private state in `.forge-workbench/` with `FORGE-WORKBENCH.md`; legacy `.ai-workbench/` projects remain supported automatically and can upgrade explicitly via `forge-workbench migrate`. See [docs/DATA-MIGRATION.md](docs/DATA-MIGRATION.md).

---

## Architecture

```mermaid
flowchart LR
    subgraph Registry["Canonical Library (versioned in repo)"]
        SK["55 Skills + 25 Eval Suites"]
        PR["29 Profiles · 27 Areas · 21 Roles"]
        RC["Curated Public References"]
    end

    subgraph Project["Your Project Repository"]
        PUB["Portable: AGENTS.md · CLAUDE.md · FORGE-WORKBENCH.md · skills/"]
        PRIV["Private (gitignored): .forge-workbench/ state.json · CONTEXT.md · managed-files.json"]
    end

    subgraph Home["Private Local Home (~/.forge-workbench)"]
        CAT["catalog.json (GitHub stars + browser bookmarks)"]
        DB["catalog.db (SQLite FTS5 / Hybrid RRF)"]
        FAV["favorites.json + local-references.json"]
    end

    subgraph Agents["Coding Agents (Native Adapters + Read-Only MCP)"]
        AG["Codex · Claude Code · Antigravity · Hermes · OpenClaude"]
    end

    Registry -->|"init (SHA-256 transactional)"| Project
    Project -->|"resume · verify · gate · map"| PRIV
    Home -->|"recommend --goal · search · report --html"| Project
    Project -->|"read-only context & skills"| Agents
    Home -->|"mcp serve (11 read-only tools)"| Agents
```

---

## Core Capabilities

### 1. Transactional Bootstrap & Safe Ownership
`forge-workbench init`, `managed remove`, `migrate`
- Composes explicit `--area` / `--profile` / `--preset` (`minimal`, `standard`, `cleanroom`) selections or auto-detects project stacks.
- Wraps only its own `<!-- FORGE-WORKBENCH:BEGIN --> ... <!-- FORGE-WORKBENCH:END -->` block in `AGENTS.md` / `CLAUDE.md`, preserving every user edit outside the markers.
- Tracks every owned file in `.forge-workbench/managed-files.json` (SHA-256 + preimage rollback journal in `managed-files.transaction`) and supports atomic rollback on failure.

### 2. Zero-Trust Continuity, Validation & Harness Gate
`forge-workbench resume`, `validate --approve`, `handoff plan | verify | gate | check | lint | claim | decide | reject | hypothesis | export`
- Scans local Git state, recent commits, test indicators, and up to 60 documented pending items **without executing project code**.
- Maintains `.forge-workbench/state.json` (schema v2, up to 10 snapshots with session deltas), `depends_on` task graphs, single-owner claims, hypotheses, and approved/retracted decisions.
- `validate` previews command, cwd, timeout, and revision; executes only with `--approve`, redacts secrets, terminates process trees on timeout, and marks evidence `stale` when `HEAD` moves or the working tree changes.
- Exports portable handoffs as `json`, compact `toon`, `markdown`, `claude-memory`, cross-agent `memory` (with `--check DIR` drift diff), `wiki`, and offline HTML `slides`.

### 3. Polyglot Project Map & Blast-Radius Impact Analysis
`forge-workbench map [--impact FILE] [--save] [--graph]`
- Deterministic offline AST/regex mapper across **Python, JavaScript/TypeScript, Go, and Rust**.
- Detects architectural communities, hubs, orphan modules, entrypoints, and reverse-dependency blast radius (`--impact`) including affected tests and entrypoints.
- Exports Graphify-compatible node-link JSON (`--graph`).

### 4. Curated References, Private Resource Hub & Offline Search
`forge-workbench sync`, `curate`, `references`, `catalog stats | check | expand | evidence`, `search`, `report --html`, `favorite`, `recommend`
- Routes across **27** capability areas, ranks saved resources for your `--goal` with project feedback, and includes **1335** curated public references with risk labels, upstream compatibility evidence, and pinned license sources.
- Indexes GitHub stars (`gh` CLI), Chromium bookmarks, Netscape HTML exports, local registered docs (`docs add`), skills, and handoffs in **SQLite FTS5** (upgradable to hybrid vector + BM25 RRF via `.[semantic]`).
- Generates a self-contained offline HTML catalog explorer (`report --html`) and manages personal shortcuts (`favorite add | list | open`) independent of public GitHub stars.

### 5. Skill Quality, Evals & Read-Only MCP Server
`forge-workbench skills lint | score | eval | import`, `mcp plan | serve`, `audit --security`
- Validates **55** canonical skills (passing `skills lint --strict` with 0 findings, including adversarial prompt and hidden Unicode checks), scores quality 0–100 (`skills score`), generates Promptfoo evals (`25/55` skills covered), and imports local skills with provenance tracking.
- Runs a zero-dependency stdlib **read-only MCP stdio server** (`forge-workbench mcp serve`) exposing **11 tools** (`workbench_search`, `workbench_recommend`, `workbench_references`, `workbench_handoff_plan`, `workbench_handoff_verify`, `workbench_handoff_gate`, `workbench_resume_preview`, `workbench_map`, `workbench_favorites_list`, `workbench_security_audit`, `workbench_skills_score`).

### 6. Clean-Room Reverse Engineering & Game Porting Triage
`forge-workbench inspect`, `spec check`, `cleanroom init`, `game-port`
- Inspects bounded file headers for native PE/ELF/Mach-O, .NET, Java, Android APK/AAB/DEX, Electron ASAR, HAR/PCAP, WASM, and **16** game platforms.
- Checks behavior-only specifications for address/decompiler/assembly leaks (`spec check`) and scaffolds two-room (`lab/` + `clean/`) clean-room workspaces with firewalled devcontainer templates.

---

## Supported Agent Adapters

| Agent | Instruction File | Skill Directory | MCP Integration | Verification Status |
| --- | --- | --- | --- | --- |
| **Codex** | `AGENTS.md` | `.agents/skills/` | `mcp plan --agent codex` (preview) | File checks + hosted Windows end-to-end test |
| **Claude Code** | `CLAUDE.md` (+ `@AGENTS.md`) | `.claude/skills/` | `mcp plan --apply` (manifest-owned `.mcp.json`) | File checks + local discovery & prompt verification |
| **Google Antigravity** | `AGENTS.md` | `.agents/skills/` | `mcp serve` (read-only stdio) | File checks + live workspace usage |
| **Hermes Agent** | `AGENTS.md` | `.agents/skills/` | `mcp plan --agent hermes` (preview) | File checks (requires explicit repo trust) |
| **OpenClaude** | `AGENTS.md` | `.openclaude/skills/` | `mcp plan --agent generic` (preview) | File checks (role templates remain reference-only) |

> See [docs/AGENTS.md](docs/AGENTS.md#evidence-levels) for exact adapter versions, evidence levels, and remaining runtime checks.

---

## CLI Reference

Global option: `--home PATH` (overrides `~/.forge-workbench`) precedes any subcommand.

<details>
<summary><strong>Expand full CLI command table (24 command groups)</strong></summary>

| Command | Purpose |
| --- | --- |
| `init` | Install/update selected skills and managed instructions (`--dry-run`, `--area`, `--auto-areas`, `--exclude-skill`, `--preset`) |
| `managed remove \| recover` | Remove only hash-verified Workbench-owned files/blocks (`--dry-run`), or recover/abandon interrupted transactions |
| `migrate` | Explicitly migrate a legacy `.ai-workbench/` directory, guide, and markers to `.forge-workbench/` (`--dry-run`, `--json`) |
| `resume` | Refresh `.forge-workbench/CONTEXT.md` (or legacy `.ai-workbench/CONTEXT.md`) and bounded `state.json` v2 history (`--dry-run`, `--max-tokens`) |
| `audit` | Print observed local project state as JSON, or run non-executing security gate (`--security [--strict]`) |
| `validate` | Preview or (`--approve`) execute a validation command with secret redaction and revision-bound evidence |
| `map` | Build deterministic polyglot AST/manifest map (`--impact FILE`, `--save`, `--graph [PATH]`, `--json`) |
| `handoff plan \| verify \| gate \| check \| lint \| claim \| export` | Execution plans (`depends_on`-aware), zero-trust verification (`verify`), 0–100 pre-flight harness gate (`gate [--strict]`), HEAD drift checks, state lint, task claims, and exports (`json`, `toon`, `markdown`, `claude-memory`, `memory` with `--check DIR`, `wiki`, `slides`) |
| `handoff decide \| reject \| feedback \| task \| hypothesis` | Record approved/retracted decisions, rejected findings, resource feedback, task status/blockers/dependencies, and investigation hypotheses |
| `areas` / `profiles` / `capabilities` | List the 27 composable areas, 29 technical profiles, 55 skills, and 21 agent role templates |
| `recommend` | Explainable project plan, curated shortlist, MCP Advisor, and `--goal` private catalog ranking with project feedback (`--no-feedback`, `--json`) |
| `search` | Offline SQLite FTS5 (`unicode61` diacritics-insensitive, auto-reindexing, URL deduplication; or hybrid `sqlite-vec` + `fastembed` RRF) across catalog, references, skills, docs, and handoffs |
| `docs add \| list \| remove` | Register explicit local files/directories for offline indexing in `search --source docs` |
| `sync` / `curate` / `attach` / `report` | Read-only ingestion (`gh` stars, Chromium/HTML bookmarks with `last_seen`/`active_sources` tracking), candidate triage (`--draft-decisions`/`--accept`/`--reject`/`--decisions`), project attachment, and offline HTML view (`report --html`) |
| `favorite add \| remove \| list \| open` | Manage private shortcuts for projects, resources, and capabilities, separate from public GitHub stars |
| `references` / `catalog` | Filter 1335 curated public references (`--area`, `--category`, `--risk`, `--unreviewed`, `--include-local`), export/prune high-risk entries to private `~/.forge-workbench/local-references.json` (`--export-local [--prune]`), regenerate `docs/REFERENCES.md` (`--write`/`--check`), inspect catalog analytics (`catalog stats`), run batched GraphQL freshness checks (`catalog check [--markdown] [--apply-renames]`), expand lists (`catalog expand`), or draft evidence (`catalog evidence`) |
| `skills lint \| eval \| score \| import` | Lint skills (`--strict`), generate Promptfoo evals, compute 0–100 quality scorecard (`score`), or import local skills with provenance |
| `mcp plan \| serve` | Preview per-agent MCP config (`--apply` writes manifest-owned Claude `.mcp.json`), or run the 11-tool local read-only MCP stdio server |
| `inspect` / `spec check` / `cleanroom init` | Binary/app identification, behavior-only spec leak detection, and two-room clean-room scaffolding |
| `game-port` | Read-only console/binary and porting workflow triage (`--binary`, `--platform`, `--track`, `--save`) |
| `global-integration` | Opt-in managed global instruction block for `codex`, `claude`, or `antigravity` (`--apply`, `--disable`) |
| `doctor` | Validate all catalogs, detect local tools (`git`, `gh`, `codex`, `claude`, `hermes`, `rea`, `java`, `Ghidra`), probe `--hardware`, and compare Claude Code token usage vs. installed skill cost (`--usage`) |

</details>

<details>
<summary><strong>Workflows: Task feedback ranking & refreshing the private catalog</strong></summary>

#### Improve task recommendations with project feedback

```powershell
# Ensure private project state exists
forge-workbench resume .

# Rank saved catalog items for your task, then record usefulness feedback
forge-workbench recommend . --goal "Compare Playwright screenshots" --json
forge-workbench handoff feedback . --id RESOURCE_ID --selection selected --usefulness useful --rationale "Helped isolate screenshot differences" --goal "Compare Playwright screenshots"

# Compare feedback-aware vs. relevance-only rankings
forge-workbench recommend . --goal "Investigate Playwright screenshot differences"
forge-workbench recommend . --goal "Investigate Playwright screenshot differences" --no-feedback
```

Useful feedback adds a 20% score bonus for similar tasks (PT/EN screenshot terms share a scoring key). Re-record the same resource ID as `not_useful` to remove the bonus.

#### Refresh the private resource catalog & curate references

```powershell
forge-workbench sync --github --browser-auto --dry-run
forge-workbench sync --github --browser-auto --show-new
forge-workbench sync --status
forge-workbench curate --last-new
forge-workbench report --html
```

- `--browser-auto` inspects standard Chrome, Edge, and Brave profiles on Windows (or pass `--html PATH` / `--browser-json PATH`).
- Account-specific and credential-bearing URLs are automatically dropped or redacted before storage.
- `forge-workbench references --missing-evidence` lists entries missing upstream compatibility or pinned license sources; maintainers update them via `curate --review` / `curate --review-batch` and verify with `references --check`.

</details>

<details>
<summary><strong>Safety, Privacy & Core Module Map</strong></summary>

- **Private by default:** `.forge-workbench/` (or legacy `.ai-workbench/`) is gitignored by `init`/`attach`; personal catalogs (`~/.forge-workbench/catalog.json`, `catalog.db`, `favorites.json`, `local-references.json`) never enter repositories.
- **Untrusted external data:** Bookmarks, starred repositories, and imported skills are treated strictly as data — never cloned, installed, or executed automatically.
- **Transactional ownership:** `init`, `managed remove`, `skills import`, `cleanroom init`, `mcp plan --apply`, and `migrate` verify ownership hashes and roll back cleanly on failure.
- **Core modules:** [cli.py](src/forge_workbench/cli.py) + [cli_sync.py](src/forge_workbench/cli_sync.py) / [cli_catalog.py](src/forge_workbench/cli_catalog.py) / [cli_handoff.py](src/forge_workbench/cli_handoff.py) / [cli_project.py](src/forge_workbench/cli_project.py), [workbench.py](src/forge_workbench/workbench.py), [manifest.py](src/forge_workbench/manifest.py) / [project_migrate.py](src/forge_workbench/project_migrate.py), [continuity.py](src/forge_workbench/continuity.py), [handoff_plan.py](src/forge_workbench/handoff_plan.py) / [handoff_checks.py](src/forge_workbench/handoff_checks.py) / [handoff_export.py](src/forge_workbench/handoff_export.py), [project_map.py](src/forge_workbench/project_map.py), [validate.py](src/forge_workbench/validate.py) / [proc.py](src/forge_workbench/proc.py) / [secret_scan.py](src/forge_workbench/secret_scan.py) / [security_audit.py](src/forge_workbench/security_audit.py), [areas.py](src/forge_workbench/areas.py), [core.py](src/forge_workbench/core.py), [references.py](src/forge_workbench/references.py) / [catalog_expand.py](src/forge_workbench/catalog_expand.py) / [enrich.py](src/forge_workbench/enrich.py), [semantic.py](src/forge_workbench/semantic.py) / [doc_index.py](src/forge_workbench/doc_index.py), [runtime_probe.py](src/forge_workbench/runtime_probe.py) / [usage.py](src/forge_workbench/usage.py), [skilltools.py](src/forge_workbench/skilltools.py) / [skill_evals.py](src/forge_workbench/skill_evals.py), [mcp_plan.py](src/forge_workbench/mcp_plan.py) / [mcp_server.py](src/forge_workbench/mcp_server.py), [cleanroom.py](src/forge_workbench/cleanroom.py) / [artifact.py](src/forge_workbench/artifact.py) / [game_porting.py](src/forge_workbench/game_porting.py), [favorites.py](src/forge_workbench/favorites.py), [html_report.py](src/forge_workbench/html_report.py), and [toon.py](src/forge_workbench/toon.py).

</details>

---

## Validation & Quality Gates

```powershell
# Run the full stdlib test suite
python -m unittest discover -s tests -v

# Strict hygiene, catalog, security & continuity checks
forge-workbench skills lint --strict
forge-workbench references --check
forge-workbench audit . --security --strict
forge-workbench handoff gate .
```

To build and verify the wheel and source distribution offline, follow [docs/PUBLISHING.md](docs/PUBLISHING.md#prepare-a-local-review-bundle).

---

## Documentation Hub

| Document | What it covers |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Modules, registry validation, data flow, transactional conflict policy, and storage model |
| [docs/AGENTS.md](docs/AGENTS.md) | Adapter paths, verification evidence levels, and cross-agent contract notes |
| [docs/REFERENCES.md](docs/REFERENCES.md) | Generated catalog of curated public references, risk labels, and upstream compatibility evidence |
| [docs/AREAS.md](docs/AREAS.md) | Composable capability areas and how recommendations are scored |
| [docs/DATA-MIGRATION.md](docs/DATA-MIGRATION.md) | Home migration (`~/.ai-workbench-hub` → `~/.forge-workbench`) and `.ai-workbench/` → `.forge-workbench/` |
| [docs/SKILL-EVALS.md](docs/SKILL-EVALS.md) | Opt-in behavioral regression evals with Promptfoo and local Ollama |
| [docs/GAME_PORTING.md](docs/GAME_PORTING.md) | Evidence-first binary triage and game porting workflow routing |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | Python / OS support matrix and dated CI verification records |
| [docs/PUBLISHING.md](docs/PUBLISHING.md) | Offline wheelhouse verification and release bundle checklist |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Milestones, completed rounds, and upcoming work |
| [SECURITY.md](SECURITY.md) · [CONTRIBUTING.md](CONTRIBUTING.md) | Security disclosure policy and contribution workflow |
