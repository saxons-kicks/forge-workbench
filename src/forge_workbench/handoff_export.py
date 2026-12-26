"""Export the continuity handoff to portable formats without touching the project.

Formats:
- ``json``: ``aiwh-handoff/1`` document (observation, tasks, decisions, resources, delta).
- ``markdown``: the same text written by ``forge-workbench resume``.
- ``claude-memory``: one Claude Code memory file (frontmatter, ``type: project``)
  plus a ``MEMORY.md`` index line, written to an explicit output directory.
- ``wiki``: plain Markdown pages (overview, pending, decisions, commits, gaps) with
  an ``index.md`` to read first and an append-only ``log.md``, suitable for
  Markdown-based memory stores such as git-backed wikis. Ingestion by a specific
  tool (for example ai-memory) is not verified and stays the user's step.

Nothing is written to the project or to global agent directories unless the user
passes that path explicitly as ``output``.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from .workbench import _continuity_state, continuation_markdown, inspect_project, state_gaps

FORMATS = ('json', 'toon', 'markdown', 'claude-memory', 'memory', 'wiki', 'slides')


_YAML_PLAIN = re.compile(r'^[A-Za-z0-9._/@+()-]+(?:\s+[A-Za-z0-9._/@+()-]+)*$')
_YAML_RESERVED = {'true', 'false', 'null', 'yes', 'no', 'on', 'off', '~'}


def _yaml_scalar(value):
    """YAML-safe scalar: keep simple strings plain, JSON-quote anything YAML could misparse."""
    text = str(value)
    if (text and _YAML_PLAIN.fullmatch(text) and text[0] not in '-?@`'
            and text.lower() not in _YAML_RESERVED
            and not re.fullmatch(r'-?\d+(?:\.\d+)?', text)):
        return text
    return json.dumps(text, ensure_ascii=False)


def _slug(text):
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')[:48] or 'project'


def build_handoff(project):
    from .manifest import project_state_dir
    data = inspect_project(project)
    state_path = project_state_dir(project) / 'state.json'
    state = _continuity_state(data, state_path)  # read-only: nothing is written here
    return data, state


def _pages(data, state):
    name = Path(data['project']).name
    open_tasks = [t for t in state['tasks'] if t.get('status') not in ('completed', 'cancelled')]
    overview = [f'# {name}: overview', '', f'- Snapshot: {data["generated_at"]}',
                f'- Branch: `{data["branch"]}`', f'- Profiles: {", ".join(data["profiles"])}',
                f'- Test/build indicators: {", ".join(data["test_indicators"]) or "not detected"}',
                f'- Working-tree entries: {len(data["working_tree_changes"])}', '',
                'Observations from local Git and documents, not verified test results.']
    pending = [f'# {name}: open work', '']
    pending += [f'- [{t.get("status", "pending")}] {t.get("title", t.get("id"))}'
                + (f' (blockers: {", ".join(t["blockers"])})' if t.get('blockers') else '')
                for t in open_tasks] or ['- No open tasks recorded.']
    decisions = [f'# {name}: decisions', '']
    for d in state['decisions']:
        text = f'{d.get("text") or d.get("title") or d.get("id")}: {d.get("rationale", "")}'
        if d.get('retracted'):
            decisions.append(f'- RETRACTED ({d.get("retraction_reason", "")}): {text}')
        else:
            decisions.append(f'- {text} (source: {d.get("source") or "not recorded"}; '
                             f'last verified: {d.get("last_verified") or "never"})')
    if not state['decisions']:
        decisions.append('- No approved decisions recorded.')
    if state.get('rejections'):
        decisions += ['', '## Rejected findings (do not re-raise)', '']
        decisions += [f'- {r["text"]}: {r["rationale"]}' for r in state['rejections']]
    commits = [f'# {name}: recent commits', '']
    commits += [f'- {c}' for c in data['recent_commits']] or ['- No readable Git history.']
    gaps = [f'# {name}: known gaps', '', 'What this snapshot does not know. Resolve or verify before relying on it.', '']
    gaps += [f'- {gap}' for gap in state_gaps(data, state)] or ['- No gaps detected by the local scan.']
    pages = {'overview.md': overview, 'open-work.md': pending, 'decisions.md': decisions,
             'recent-commits.md': commits, 'gaps.md': gaps}
    summaries = {'overview.md': 'snapshot, branch, profiles and test indicators',
                 'open-work.md': f'{len(open_tasks)} open tasks with blockers',
                 'decisions.md': f'{len(state["decisions"])} approved decisions and rejected findings',
                 'recent-commits.md': 'latest commits read from local Git',
                 'gaps.md': 'what the snapshot does not know',
                 'log.md': 'append-only record of exports'}
    index = [f'# {name}: index', '', 'Read this page first; each line summarizes one page.', '']
    index += [f'- [{page[:-3]}]({page}): {summary}' for page, summary in summaries.items()]
    return {'index.md': index, **pages}


def _log_entry(data, state):
    """One grep-friendly line per export: ``## [timestamp] export | branch | revision | counts``."""
    open_count = sum(t.get('status') not in ('completed', 'cancelled') for t in state['tasks'])
    return (f'## [{data["generated_at"]}] export | branch {data["branch"]} | '
            f'revision {(data.get("head_commit") or "unknown")[:12]} | {open_count} open tasks | '
            f'{len(state["decisions"])} decisions')


def _slides_html(name, data, state):
    open_tasks = [t for t in state['tasks'] if t.get('status') not in ('completed', 'cancelled')]
    decisions = state.get('decisions', [])
    hypotheses = state.get('hypotheses', [])
    gaps = state_gaps(data, state)

    def li(items):
        return ''.join(f'<li>{html.escape(str(x))}</li>' for x in items) or '<li>None recorded.</li>'

    slides = [
        (f'{name} — Project Status', [
            f'Branch: {data["branch"]}',
            f'Revision: {(data.get("head_commit") or "unknown")[:12]}',
            f'Profiles: {", ".join(data["profiles"])}',
            f'Snapshot: {data["generated_at"]}',
        ]),
        (f'Open Work ({len(open_tasks)})', [
            f'[{t.get("status", "pending")}] {t.get("id")}: {t.get("title", "")[:100]}' for t in open_tasks[:8]
        ]),
        (f'Decisions ({len(decisions)}) & Hypotheses ({len(hypotheses)})', [
            f'Decision {d.get("id")}: {d.get("text", "")[:100]}' for d in decisions[:5]
        ] + [
            f'Hypothesis [{h.get("status")}] {h.get("id")}: {h.get("text", "")[:90]}' for h in hypotheses[:4]
        ]),
        (f'Known Gaps ({len(gaps)})', gaps[:8]),
    ]
    sections = ''.join(
        f'<section class="slide"><h2>{html.escape(title)}</h2><ul>{li(items)}</ul></section>'
        for title, items in slides
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<title>{html.escape(name)} — Status Slides</title>'
        '<style>body{margin:0;font:18px/1.6 system-ui,sans-serif;background:#111827;color:#f9fafb}'
        '.deck{max-width:860px;margin:48px auto;padding:32px}.slide{display:none;background:#1f2937;'
        'border-radius:12px;padding:32px;min-height:320px}.slide.active{display:block}'
        'h2{margin-top:0;color:#60a5fa}.nav{display:flex;justify-content:space-between;margin-top:16px}'
        'button{font:inherit;padding:8px 16px;border-radius:8px;border:1px solid #374151;background:#1f2937;color:#f9fafb;cursor:pointer}'
        '</style></head><body><main class="deck">' + sections +
        '<div class="nav"><button id="prev">Prev</button><span id="idx"></span><button id="next">Next</button></div>'
        '</main><script>const s=[...document.querySelectorAll(".slide")];let i=0;'
        'function show(n){i=(n+s.length)%s.length;s.forEach((e,k)=>e.classList.toggle("active",k===i));'
        'document.getElementById("idx").textContent=(i+1)+" / "+s.length;}'
        'document.getElementById("prev").onclick=()=>show(i-1);'
        'document.getElementById("next").onclick=()=>show(i+1);'
        'document.addEventListener("keydown",e=>{if(e.key==="ArrowRight")show(i+1);if(e.key==="ArrowLeft")show(i-1);});'
        'show(0);</script></body></html>\n'
    )


def export_handoff(project, fmt, output=None):
    if fmt not in FORMATS:
        raise ValueError('Unknown format: ' + fmt)
    data, state = build_handoff(project)
    name = Path(data['project']).name
    if fmt in ('json', 'toon'):
        payload = {'schema': 'aiwh-handoff/1', 'project': name, 'generated_at': data['generated_at'],
                   # Never export the absolute local path (it can carry the user name).
                   'observed': {**data, 'project': name}, 'tasks': state['tasks'], 'decisions': state['decisions'],
                   'resources': state['resources'], 'rejections': state['rejections'],
                   'gaps': state_gaps(data, state), 'latest_delta': state['latest_delta']}
        if fmt == 'toon':
            from .toon import dumps as toon_dumps
            files = {'handoff.toon': toon_dumps(payload)}
        else:
            files = {'handoff.json': json.dumps(payload, indent=2, ensure_ascii=False) + '\n'}
    elif fmt == 'markdown':
        files = {'CONTEXT.md': continuation_markdown(data, delta=state['latest_delta'], state=state)}
    elif fmt == 'claude-memory':
        slug = f'{_slug(name)}-continuity'
        pages = _pages(data, state)
        body = '\n'.join(pages['overview.md'][2:] + [''] + pages['open-work.md'][2:])
        desc = f'Continuity snapshot for {name} exported by Forge Workbench on {data["generated_at"][:10]}'
        memory = ('---\n'
                  f'name: {_yaml_scalar(slug)}\n'
                  f'description: {_yaml_scalar(desc)}\n'
                  'metadata:\n  type: project\n'
                  '---\n\n'
                  f'{body}\n\n'
                  '**Why:** carries project state across agent sessions.\n'
                  '**How to apply:** verify against the repository before acting; it may be stale.\n')
        files = {f'{slug}.md': memory,
                 'MEMORY.md': f'- [{name} continuity]({slug}.md) — exported Forge Workbench handoff\n'}
    elif fmt == 'memory':
        # Portable cross-agent Markdown memory pack (inspired by EverMind-AI/EverOS):
        # readable by Codex, Claude Code, Antigravity, Hermes and OpenClaude with zero path leaks.
        rev = data.get('head_commit') or 'unknown'
        front = ('---\n'
                 'schema: aiwh-memory/1\n'
                 f'project: {_yaml_scalar(name)}\n'
                 f'branch: {_yaml_scalar(data["branch"])}\n'
                 f'revision: {_yaml_scalar(rev)}\n'
                 f'generated_at: {_yaml_scalar(data["generated_at"])}\n'
                 'agents: [codex, claude, antigravity, hermes, openclaude]\n'
                 '---\n\n')
        open_tasks = [t for t in state['tasks'] if t.get('status') not in ('completed', 'cancelled')]
        decisions = state.get('decisions', [])
        hypotheses = state.get('hypotheses', [])
        rejections = state.get('rejections', [])
        gaps = state_gaps(data, state)
        files = {
            'MEMORY_INDEX.md': front + '\n'.join([
                f'# {name} — Shared Agent Memory',
                '',
                f'- Profiles: {", ".join(data["profiles"])}',
                f'- Open tasks: {len(open_tasks)} (see [tasks.md](tasks.md))',
                f'- Recorded decisions: {len(decisions)} (see [decisions.md](decisions.md))',
                f'- Hypotheses: {len(hypotheses)} (see [hypotheses.md](hypotheses.md))',
                f'- Rejected findings: {len(rejections)} (see [rejections.md](rejections.md))',
                f'- Known gaps: {len(gaps)} (see [gaps.md](gaps.md))',
                '',
                'Verify every memory entry against the current working tree and Git revision before acting.',
                '',
            ]),
            'tasks.md': front + '\n'.join(
                [f'# {name} — Active Tasks', '']
                + ([
                    f'- `{t["id"]}` [{t["status"]}] {t["title"]}'
                    + (f' (owner: {t["claimed_by"]})' if t.get('claimed_by') else '')
                    + (f' — blocked by: {", ".join(t["blockers"])}' if t.get('blockers') else '')
                    + (f' — depends on: {", ".join(t["depends_on"])}' if t.get('depends_on') else '')
                    for t in open_tasks
                ] or ['- No open tasks recorded.'])
            ) + '\n',
            'decisions.md': front + '\n'.join(
                [f'# {name} — Decisions', '']
                + ([
                    f'- `{d["id"]}` '
                    + ('[RETRACTED] ' if d.get('retracted') else '')
                    + f'{d["text"]} — {d["rationale"]}'
                    + (f' (retracted: {d["retraction_reason"]})' if d.get('retracted') else '')
                    + (f' [confidence: {d["confidence"]}]' if d.get('confidence') else '')
                    for d in decisions
                ] or ['- No approved decisions recorded.'])
            ) + '\n',
            'hypotheses.md': front + '\n'.join(
                [f'# {name} — Investigation Hypotheses', '']
                + ([
                    f'- `{h["id"]}` [{h.get("status", "open")}] {h.get("text", "")}'
                    + (f' — evidence: {h["evidence"]}' if h.get('evidence') else '')
                    for h in hypotheses
                ] or ['- No hypotheses recorded.'])
            ) + '\n',
            'rejections.md': front + '\n'.join(
                [f'# {name} — Rejected Findings', '']
                + ([f'- `{r["id"]}` {r["text"]} — {r["rationale"]}' for r in rejections]
                   or ['- No rejected findings recorded.'])
            ) + '\n',
            'gaps.md': front + '\n'.join(
                [f'# {name} — Known Gaps', '']
                + ([f'- {g}' for g in gaps] or ['- No scan gaps detected.'])
            ) + '\n',
        }
    elif fmt == 'slides':
        files = {'slides.html': _slides_html(name, data, state)}
    else:
        files = {page: '\n'.join(lines) + '\n' for page, lines in _pages(data, state).items()}
        log_entry = _log_entry(data, state) + '\n'
        files['log.md'] = f'# {name}: log\n\nAppend-only; newest entry last.\n\n{log_entry}'
    written = []
    if output is not None:
        from .manifest import _is_link_like
        raw_target = Path(output).expanduser()
        if _is_link_like(raw_target):
            raise ValueError(f'Refusing to write handoff export through symlink or junction: {raw_target}')
        target = raw_target.resolve()
        single_file_target = (
            len(files) == 1
            and not target.is_dir()
            and (target.is_file() or bool(target.suffix))
        )
        if single_file_target:
            target.parent.mkdir(parents=True, exist_ok=True)
            content = next(iter(files.values()))
            target.write_text(content, encoding='utf-8')
            written.append(str(target))
        else:
            if target.is_file():
                raise ValueError(f'Format {fmt!r} writes multiple files; pass a directory instead of file: {target}')
            target.mkdir(parents=True, exist_ok=True)
            for filename, content in files.items():
                path = target / filename
                if _is_link_like(path):
                    raise ValueError(f'Refusing to overwrite symlinked export file: {path}')
                if filename == 'MEMORY.md' and path.exists():
                    existing = path.read_text(encoding='utf-8')
                    if content.strip() in existing:
                        continue
                    content = existing.rstrip('\n') + '\n' + content
                elif fmt == 'wiki' and filename == 'log.md' and path.exists():
                    content = path.read_text(encoding='utf-8').rstrip('\n') + '\n' + log_entry
                path.write_text(content, encoding='utf-8')
                written.append(str(path))
    return {'format': fmt, 'files': files, 'written': written}


def _strip_volatile_memory_header(text):
    return re.sub(r'^generated_at:.*$', 'generated_at: <normalized>', text, flags=re.MULTILINE)


def diff_memory_pack(project, memory_dir):
    """Compare an exported cross-agent ``memory`` pack against live project state (read-only).

    Inspired by EverMind-AI/EverOS: detects stale, missing, or modified memory shards without
    writing anything. Ignores only the ``generated_at`` timestamp in YAML frontmatter.
    """
    target = Path(memory_dir).expanduser().resolve()
    expected = export_handoff(project, 'memory')['files']
    missing, changed, unchanged, extra = [], [], [], []
    if not target.is_dir():
        missing = sorted(expected)
    else:
        for filename, content in sorted(expected.items()):
            path = target / filename
            if not path.is_file():
                missing.append(filename)
                continue
            actual = path.read_text(encoding='utf-8', errors='replace')
            if _strip_volatile_memory_header(actual) == _strip_volatile_memory_header(content):
                unchanged.append(filename)
            else:
                changed.append(filename)
        extra = sorted(p.name for p in target.iterdir()
                       if p.is_file() and p.suffix == '.md' and p.name not in expected)
    return {
        'project': Path(project).expanduser().resolve().name,
        'directory': str(target),
        'current': not missing and not changed,
        'missing': missing,
        'changed': changed,
        'unchanged': unchanged,
        'extra': extra,
    }
