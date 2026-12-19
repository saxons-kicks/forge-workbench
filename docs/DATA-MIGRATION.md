# Private data migration

## Private user home (`~/.forge-workbench`)

Forge Workbench uses `~/.forge-workbench` for new private catalogs. On the first use of the private home, if that directory is absent and the legacy `~/.ai-workbench-hub` exists, it copies the legacy directory to the new location. The old directory is retained. Repeating the operation leaves the new directory unchanged. If both directories already exist, Forge Workbench uses the new one and does not merge or overwrite either. A link or junction inside the legacy directory stops the copy before creating the new home.

`FORGE_WORKBENCH_HOME` selects a private directory explicitly. `AIWH_HOME` remains accepted when the new variable is unset; `--home PATH` selects the directory for a single command. Explicit locations are not migrated automatically.

## Per-project state (`.forge-workbench/` and legacy `.ai-workbench/`)

- **New projects** create `.forge-workbench/`, generate `FORGE-WORKBENCH.md`, add `.forge-workbench/` to `.gitignore`, and use `<!-- FORGE-WORKBENCH:BEGIN --> ... <!-- FORGE-WORKBENCH:END -->` managed instruction markers.
- **Legacy projects** that already contain `.ai-workbench/` (and do not yet have `.forge-workbench/`) continue operating in `.ai-workbench/` automatically, keeping `AI-WORKBENCH.md`, `AIWH` markers, existing `managed-files.json` hashes, and interrupted transaction recovery intact without silent moves.
- **Explicit migration (`forge-workbench migrate [PATH] [--dry-run]`):** previews or migrates a legacy `.ai-workbench/` project to `.forge-workbench/`. It refuses symlinks/junctions, pending transactions, or projects where both directories already exist; moves `.ai-workbench/` to `.forge-workbench/`; rewrites manifest paths and managed-dirs records; migrates hash-verified `AI-WORKBENCH.md` to `FORGE-WORKBENCH.md`; upgrades hash-verified `AIWH` instruction blocks to `FORGE-WORKBENCH` markers; and ensures `.forge-workbench/` is ignored in `.gitignore` while leaving user-edited files untouched.
- Wire-format schema identifiers (`aiwh-handoff/1`, `aiwh-plan/1`, `aiwh-map/1`) remain stable across `1.x` for parser compatibility.

## Rollback

To roll back the private user home, use the prior CLI with `AIWH_HOME` pointing to `~/.forge-workbench` for the current copied data, or unset it to read the untouched legacy directory. Changes made after the copy do not automatically sync back to the legacy home. Legacy `.ai-workbench/` projects remain readable by both old and new CLIs until you explicitly run `forge-workbench migrate`.
