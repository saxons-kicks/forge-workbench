# Compatibility, Schema, and Migration Contract

## CLI & Python Floor
- **Python:** `>=3.10` (CI configured for Windows and Ubuntu across Python 3.10, 3.12, and 3.14).
- **Mandatory runtime dependency:** `PyYAML>=6.0.3,<7`.
- **Optional extras:**
  - `forge-workbench[semantic]` (`sqlite-vec`, `fastembed`): local hybrid vector + BM25 RRF search; falls back to stdlib SQLite FTS5 when absent.
  - `forge-workbench[docs]` (`docling`), `forge-workbench[docs-lite]` (`pypdf`), and `forge-workbench[ingest]` (`markitdown[pdf,docx,pptx,xlsx]`): optional local document text extraction for `forge-workbench docs` + `search`.
- **Private home:** `~/.forge-workbench` by default; existing data under `~/.ai-workbench-hub` is copied on first use when the new home is absent. `FORGE_WORKBENCH_HOME`, legacy `AIWH_HOME`, and `--home` select an explicit location without automatic copying. See [data migration](DATA-MIGRATION.md).

## Distribution & Verification Evidence

- **Current candidate (`forge-workbench 0.4.0rc2`):** Published as a pre-release with hosted CI and packaging checks recorded in [PUBLISHING.md](PUBLISHING.md) and adapter runtime checks in [AGENTS.md](AGENTS.md).
- **Historical Windows baseline (`ai-workbench 0.4.0rc1`, 2026-11-28):** Verified offline on Windows 11 x64 (build 26300) across Python `3.10.22`, `3.12.10`, and `3.14.6` with PyYAML `6.0.4` (238 tests passed on each interpreter, offline wheel/sdist payload checks and installed managed-lifecycle smoke passed). Archived migration reports live in [archive/FORGE-MIGRATION-REPORT.md](archive/FORGE-MIGRATION-REPORT.md) and [archive/PHASE1-REPORT.md](archive/PHASE1-REPORT.md).

## Private State Schema (`.forge-workbench/state.json` / legacy `.ai-workbench/state.json`)
- **Current version:** `schema_version: 2`.
- **Backward migration:** Unversioned legacy state files migrate non-destructively into `legacy_observation`; `schema_version: 1` migrates to `2` preserving `tasks`, `decisions`, `resources`, and `rejections`.
- **Forward safety:** Corrupt JSON, symlinked state files, or unsupported future `schema_version` values fail closed before overwriting `state.json` or `CONTEXT.md`.
- **Bounded history:** `history` retains at most 10 snapshots; `validation_history` retains at most 10 runs.
- Resource records accept an optional non-empty `goal` for comparing recommendation tasks. Existing records without `goal` remain valid and can influence tasks that match the saved resource. The ranking reads only current records.

## Managed-File Manifest (`.forge-workbench/managed-files.json` / legacy `.ai-workbench/managed-files.json`)
- **Current version:** `schema_version: 1`.
- **Ownership & rollback:** Every `init` and `managed remove` operation is journaled in `.forge-workbench/managed-files.transaction` (or `.ai-workbench/managed-files.transaction` for legacy projects) with preimage backups. Modified user files and conflicting unmanifested files are preserved, never overwritten or deleted.

## Legacy Aliases & Deprecation Policy
- **Retained through `1.x` (planned removal no earlier than `2.0`):**
  - `aiwh` CLI entry point and `import aiwh` module alias (`src/aiwh/`).
  - `AIWH_HOME` and `AIWH_TAXONOMY` environment variable fallbacks.
  - First-use migration copy from `~/.ai-workbench-hub` to `~/.forge-workbench`.
  - Automatic read/write fallback for legacy project-local `.ai-workbench/` directories, `AI-WORKBENCH.md`, and `<!-- AIWH:BEGIN --> ... <!-- AIWH:END -->` managed markers (explicit migration to `.forge-workbench/` via `forge-workbench migrate`).
- **Stable across `1.x`:** wire-format schema identifiers (`aiwh-handoff/1`, `aiwh-plan/1`, `aiwh-map/1`) remain stable so external parsers continue working.
- **Versioning rules:** Pre-1.0 (`0.x.y`) additive CLI flags and optional schema fields remain backward compatible; post-1.0 incompatible CLI, schema, or manifest changes require a major version increment.
