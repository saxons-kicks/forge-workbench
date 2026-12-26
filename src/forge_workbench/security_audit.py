"""Non-executing workspace security gate for Forge Workbench artifacts and agent configs."""
from __future__ import annotations

import os
import re
from pathlib import Path

from .secret_scan import scan_text
from .skilltools import RISK_PATTERNS, has_hidden_unicode

MAX_AUDIT_FILES = 200
MAX_AUDIT_BYTES = 512 * 1024
SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', '__pycache__', '.mypy_cache', '.pytest_cache'}


def security_audit(project):
    """Scan Workbench, MCP and agent-skill files for secrets, symlinks and risky patterns."""
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f'Project not found: {root}')

    findings = []
    checked = 0
    truncated = False

    def add(rule, path, detail):
        findings.append({'rule': rule, 'path': str(path), 'detail': detail})

    from .manifest import STATE_DIRS, _is_link_like, has_ignore_rule
    targets = [root / 'AGENTS.md', root / 'CLAUDE.md', root / '.mcp.json']
    for folder in (*STATE_DIRS, '.agents/skills', '.claude/skills', '.openclaude/skills'):
        # Check every path prefix (e.g. .agents and .agents/skills) for symlinks or NTFS junctions.
        parts = Path(folder).parts
        cur = root
        linked_prefix = None
        for part in parts:
            cur = cur / part
            if _is_link_like(cur):
                linked_prefix = cur.relative_to(root).as_posix()
                break
        if linked_prefix is not None:
            add('symlink-risk', linked_prefix, 'Agent/Workbench directory is a symlink or junction.')
            continue
        base = root / folder
        if not base.is_dir():
            continue
        for current, dirnames, filenames in os.walk(base, followlinks=False):
            here = Path(current)
            kept = []
            for name in sorted(dirnames):
                sub = here / name
                if _is_link_like(sub):
                    add('symlink-risk', sub.relative_to(root).as_posix(), 'Symlinked or junctioned directory inside agent directory.')
                elif name not in SKIP_DIRS:
                    kept.append(name)
            dirnames[:] = kept
            for name in sorted(filenames):
                item = here / name
                if _is_link_like(item):
                    add('symlink-risk', item.relative_to(root).as_posix(), 'Symlinked file inside agent directory.')
                    continue
                if len(targets) >= MAX_AUDIT_FILES + 3:
                    truncated = True
                    break
                targets.append(item)
            if truncated:
                break
        if truncated:
            break

    for path in targets:
        if checked >= MAX_AUDIT_FILES:
            truncated = True
            break
        if _is_link_like(path):
            add('symlink-risk', path.relative_to(root).as_posix(), 'Config file is a symlink.')
            continue
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        size = path.stat().st_size
        if size > MAX_AUDIT_BYTES:
            add('oversized-file', rel,
                f'File size ({size} bytes) exceeds MAX_AUDIT_BYTES ({MAX_AUDIT_BYTES}); inspect manually.')
            continue
        checked += 1
        text = path.read_text(encoding='utf-8', errors='replace')
        secrets = scan_text(text)
        if secrets:
            kinds = ', '.join(sorted({hit['rule'] for hit in secrets}))
            lines = ', '.join(str(line) for line in sorted({hit['line'] for hit in secrets})[:5])
            add('secret-exposure', rel,
                f'Potential credential or token literal detected ({kinds}) on line(s) {lines}.')
        if not rel.startswith(tuple(f'{d}/' for d in STATE_DIRS)):
            if has_hidden_unicode(text):
                add('hidden-unicode', rel, 'File contains invisible zero-width or bidirectional control characters.')
            for rule, raw_pat in RISK_PATTERNS.items():
                if re.search(raw_pat, text, re.IGNORECASE):
                    add(f'risky-pattern:{rule}', rel, f'Matched {rule} pattern.')

    gitignore = root / '.gitignore'
    if _is_link_like(gitignore):
        add('symlink-risk', '.gitignore', '.gitignore is a symlink.')
        gitignore_text = ''
    else:
        gitignore_text = gitignore.read_text(encoding='utf-8', errors='replace') if gitignore.is_file() else ''
    for dirname in STATE_DIRS:
        wb_dir = root / dirname
        if wb_dir.is_dir():
            if not has_ignore_rule(gitignore_text, dirname):
                add('unignored-private-state', '.gitignore', f'{dirname}/ exists without a .gitignore entry.')

    return {'project': str(root), 'ok': not findings, 'files_checked': checked,
            'truncated': truncated, 'findings': findings}
