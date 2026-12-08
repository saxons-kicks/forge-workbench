# Agent compatibility and sources

## Evidence levels

Workbench implements file adapters. Runtime discovery and instruction precedence are tracked separately from file-level verification.

| Agent | Implemented skill path | Detected CLI / Version (2026-11-28) | Synthetic path contract | Real-runtime discovery/workflow |
| --- | --- | --- | --- | --- |
| Codex | `.agents/skills/` | `codex-cli 0.172.0` | Covered by `test_native_paths` | Hosted response followed `AGENTS.md` and used a discovered skill |
| Claude Code | `.claude/skills/` | `2.1.332 (Claude Code)` | Covered by `test_native_paths` | Native discovery and instruction loading observed. Hosted response was blocked by the usage limit |
| Google Antigravity | `.agents/skills/` | Not probed by CLI | Covered by `test_native_paths` | Unverified |
| Hermes Agent | `.agents/skills/` | `Hermes Agent v0.23.1 (2026.9.24)` | Covered by `test_native_paths` | Unverified |
| OpenClaude | `.openclaude/skills/` | Not probed by CLI | Covered by `test_native_paths` | Unverified |

`test_preserves_custom_agents_and_can_run_twice` checks generated files and idempotence for the three distinct directories through `--agent all`; it does not launch any agent. `test_opt_in_global_activation_is_reversible` exercises the global managed block with a temporary Codex home, not every runtime's configuration.

On 2026-11-28, the Workbench CLI passed init, resume, profile update and managed removal for all five adapters on two disposable Windows projects with spaces and Unicode in their paths. The frontend fixture used `package.json` and `npm test`. The backend fixture used `pyproject.toml` and `python -m unittest discover -s tests`. For each scenario, adapters recorded the same test command, test indicators and pending task. Removal preserved the original `AGENTS.md`, `CLAUDE.md` and `.gitignore` bytes and retained the private handoff. These checks exercised the Workbench CLI under Python 3.10.22.

On 2026-12-08, a scripted rehearsal ran `init --agent all --auto-areas` twice, then `resume` for Claude and Codex, then `handoff decide` and `managed remove`. It covered three disposable Windows Git projects: a React project with a CRLF `AGENTS.md`, a Python CLI under a path with spaces and accented characters and an existing `CLAUDE.md`, and a .NET project without instructions. The first run found that a second `--auto-areas` init read the `AGENTS.md` written by the first and added the `ai-automation` area. Area detection now ignores manifest-tracked files whose content is only Workbench output. After the fix, all three projects passed:
- a dry run changes nothing;
- re-init changes nothing;
- both agents see the same recorded decision;
- removal restores user files byte for byte. `.gitignore` keeps only the documented rule that ignores `.ai-workbench/`.

Also on 2026-12-08, the same lifecycle ran on clones of four of the user's own Windows projects: Python, Go, Node and Rust. Two of them were already managed by Workbench, and their private `.ai-workbench/` state was copied into the clones. The original folders were not modified. All checks passed:
- a dry run changes nothing;
- init and update write only manifest-owned files;
- text outside the managed block in `AGENTS.md` and `CLAUDE.md` is preserved;
- re-init changes nothing;
- Claude and Codex resume with the same recorded decision;
- removal keeps user-owned files and the private handoff.

In both previously managed projects, agents or the user had since edited managed files: an `AGENTS.md` rewritten without the block, a `CLAUDE.md` block without `@AGENTS.md`, and several skill files. Workbench reported them as conflicts and left them untouched.

### Hosted Claude Code check on 2026-12-08

Claude Code `2.1.337` ran in print mode with a hosted model (`--model haiku`) in a disposable Git project prepared by `init --agent claude`. The project's own `AGENTS.md` required every answer to end with a marker line. `CLAUDE.md` contained only the managed block, which imports `@AGENTS.md`. The answer to an unrelated question ended with the marker. After `skills import` added a synthetic skill, a request for the "project receipt" returned the code that appears only in the skill body. A control project with the same rule and no skill did not return that code. This confirms instruction adherence through the `@AGENTS.md` import and skill use with this model and version. Other models and versions remain unverified.

### Windows runtime checks on 2026-11-28

Workbench initialized separate temporary Git repositories for each agent and installed a synthetic skill through `aiwh skills import`. The project rule and skill body contained different markers absent from the prompts.

- **Codex.** An authenticated `codex exec` turn returned the answer format specified in `AGENTS.md`. A second turn returned the receipt from the runtime-listed skill using the project-scoped `workspace-write` sandbox. A separate project without the skill returned `SKILL_UNAVAILABLE`. The initial read-only run honored the project rule but blocked the shell read needed for the skill body.
- **Claude Code.** Startup output in regular print mode listed the project skill and its slash command. The hosted account was at its usage limit. With an isolated Claude config and a loopback test endpoint, the real CLI invoked its native skill tool and included the receipt from the skill body in the next request. The first request originally contained only `CLAUDE.md`. After applying the Workbench update, it contained both `CLAUDE.md` and the shared `AGENTS.md` import. The loopback response was scripted. It verifies prompt assembly and skill loading, while hosted adherence to the project rules remains pending.

`forge-workbench doctor` reports executable detection for Git, GitHub CLI, Codex, Claude, Hermes, REA, Node and Java, and whether `GHIDRA_INSTALL_DIR` and `JAVA_HOME` are set. It neither launches those agents nor checks their versions, discovery, trust settings or instruction precedence. It does not probe Antigravity or OpenClaude executables.

Real-runtime verification is tracked in RM-016/RM-017 in [the roadmap](ROADMAP.md). When performed, record runtime version, date, scenario and observed result; leave unavailable runtimes explicitly unverified.

## Adapter behavior

`init --agent` accepts `codex`, `claude`, `antigravity`, `hermes`, `openclaude` and `all`. The `all` option writes the three distinct skill paths above. The Claude managed block imports the shared file with `@AGENTS.md` and keeps existing Claude-specific instructions in place. Rerun `forge-workbench init . --agent claude --dry-run` to preview this update on an existing managed project. See [Claude Code’s shared instructions guidance](https://code.claude.com/docs/en/memory#share-one-file-with-other-coding-tools).

`global-integration` is implemented only for Codex, Claude and Antigravity. It previews by default; `--apply` writes the managed instruction block and `--disable --apply` removes it. This is an instruction adapter, not an automatic native execution hook. Workbench does not install Antigravity rules or grant Hermes repository trust.

## Reference sources

These references informed the existing mappings. They were not revalidated against current vendor documentation during RM-001; reconfirm paths and runtime requirements before claiming compatibility after an upgrade:

- Codex: `AGENTS.md` and `.agents/skills/<skill>/SKILL.md`; [VS Code Agent Skills](https://code.visualstudio.com/docs/agent-customization/agent-skills).
- Claude Code: `CLAUDE.md` and `.claude/skills/<skill>/SKILL.md`; [Anthropic Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview).
- Google Antigravity: `AGENTS.md`, `.agents/skills/`, `.agents/rules/` with YAML triggers for rules; [Antigravity Rules](https://antigravity.google/docs/rules/). Forge Workbench does not install rules yet.
- Hermes Agent: `.agents/skills/`, project discovery and `hermes skills trust` in the project; [Hermes Skills](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills).
- OpenClaude: `.openclaude/skills/` and optional shared `~/.agents/skills` support; [OpenClaude Skills](https://github.com/Twigpine/openclaude/blob/main/docs/skills.md).

Codex, Claude and other agents may discover different subsets. Forge Workbench does not claim that role templates are native subagents; adapters for native subagent definitions are future scope.
