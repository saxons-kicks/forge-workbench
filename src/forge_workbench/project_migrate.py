"""Explicit migration of legacy ``.ai-workbench/`` project state to ``.forge-workbench/``."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .manifest import (
    APPENDED,
    BEGIN,
    END,
    IGNORE_FILE,
    INSTRUCTION_FILES,
    LEGACY_APPENDED,
    LEGACY_BEGIN,
    LEGACY_END,
    LEGACY_PROJECT_GUIDE,
    LEGACY_STATE_DIR,
    PROJECT_GUIDE,
    STATE_DIR,
    ManagedFilePlan,
    Operation,
    ProjectLock,
    _find_block,
    _is_link_like,
    _owned,
    _ownership_digest,
    _write_atomic,
    has_ignore_rule,
    managed_ignore_text,
)


def _migrate_instruction_block(text):
    """Upgrade a single legacy AIWH instruction block to FORGE-WORKBENCH markers and paths."""
    found = _find_block(text)
    if found is None:
        return None
    start, end, begin_marker, _, _ = found
    block = text[start:end]
    updated = block
    if begin_marker == LEGACY_BEGIN:
        updated = updated.replace(LEGACY_BEGIN, BEGIN, 1)
        updated = updated.replace(LEGACY_APPENDED, APPENDED, 1)
        updated = updated.replace(LEGACY_END, END, 1)
    updated = updated.replace(f'`{LEGACY_PROJECT_GUIDE}`', f'`{PROJECT_GUIDE}`')
    updated = updated.replace(f'{LEGACY_STATE_DIR}/', f'{STATE_DIR}/')
    return text[:start] + updated + text[end:]


def migrate_project(project, *, dry_run=False):
    """Explicitly migrate a legacy ``.ai-workbench/`` project to ``.forge-workbench/``.

    Refuses symlinks/junctions, pending transactions, or projects that already contain both
    directories. Updates manifest paths, ``FORGE-WORKBENCH.md``, hash-verified instruction
    blocks, and ``.gitignore`` without touching user-edited content.
    """
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f'Project not found: {root}')

    legacy_dir = root / LEGACY_STATE_DIR
    new_dir = root / STATE_DIR
    if _is_link_like(legacy_dir) or _is_link_like(new_dir):
        raise ValueError('Refusing symlinked or junctioned Forge Workbench state directory')
    if new_dir.exists() and legacy_dir.exists():
        raise ValueError(
            f'Both {STATE_DIR}/ and {LEGACY_STATE_DIR}/ exist in {root}; resolve manually before migrating'
        )
    if new_dir.exists():
        return {'project': str(root), 'status': 'already_migrated', 'from': LEGACY_STATE_DIR,
                'to': STATE_DIR, 'dry_run': dry_run, 'operations': [], 'conflicts': []}
    if not legacy_dir.exists():
        return {'project': str(root), 'status': 'not_needed', 'from': LEGACY_STATE_DIR,
                'to': STATE_DIR, 'dry_run': dry_run, 'operations': [], 'conflicts': []}
    if not legacy_dir.is_dir():
        raise ValueError(f'Legacy path is not a directory: {legacy_dir}')

    # Fail closed if a lock is held or an interrupted transaction exists.
    legacy_lock = ProjectLock(root, state_dirname=LEGACY_STATE_DIR)
    legacy_lock.check()
    tx_dir = legacy_dir / 'managed-files.transaction'
    if tx_dir.exists() or _is_link_like(tx_dir):
        raise ValueError(
            f'Pending managed-file transaction in {LEGACY_STATE_DIR}/; '
            'run `forge-workbench managed recover` before migrating'
        )

    # Refuse any symlink or junction inside the legacy state folder.
    for current, dirnames, filenames in os.walk(legacy_dir, followlinks=False):
        here = Path(current)
        for name in sorted(dirnames) + sorted(filenames):
            entry = here / name
            if _is_link_like(entry):
                raise ValueError(f'Refusing symlink or junction inside {LEGACY_STATE_DIR}/: {entry}')

    # Validate manifest and managed-dirs schemas if present (dry-run safe).
    plan_check = ManagedFilePlan(root, dry_run=True)
    previous_manifest = dict(plan_check.previous)
    previous_dirs = set(plan_check.previous_dirs)
    manifest_present = plan_check.manifest_present
    plan_check.close()

    operations = []
    conflicts = []
    next_manifest = {}
    for name, digest in previous_manifest.items():
        if name.startswith(f'{LEGACY_STATE_DIR}/'):
            next_manifest[f'{STATE_DIR}/' + name[len(LEGACY_STATE_DIR) + 1:]] = digest
        else:
            next_manifest[name] = digest

    next_dirs = set()
    for name in previous_dirs:
        if name == LEGACY_STATE_DIR:
            next_dirs.add(STATE_DIR)
        elif name.startswith(f'{LEGACY_STATE_DIR}/'):
            next_dirs.add(f'{STATE_DIR}/' + name[len(LEGACY_STATE_DIR) + 1:])
        else:
            next_dirs.add(name)

    operations.append(Operation('rename', f'{legacy_dir} -> {new_dir}',
                                'Move private project state directory'))

    # Plan guide migration: AI-WORKBENCH.md -> FORGE-WORKBENCH.md (only when hash-owned).
    guide_write = None
    old_guide = root / LEGACY_PROJECT_GUIDE
    new_guide = root / PROJECT_GUIDE
    if old_guide.exists() or _is_link_like(old_guide):
        if _is_link_like(old_guide) or _is_link_like(new_guide):
            conflicts.append(LEGACY_PROJECT_GUIDE)
            operations.append(Operation('skip-conflict', str(old_guide), 'Symlinked guide file'))
        elif new_guide.exists():
            conflicts.append(LEGACY_PROJECT_GUIDE)
            operations.append(Operation('skip-conflict', str(old_guide),
                                        f'{PROJECT_GUIDE} already exists'))
        elif old_guide.is_file():
            raw = old_guide.read_bytes()
            stored = previous_manifest.get(LEGACY_PROJECT_GUIDE)
            if stored is not None and _owned(LEGACY_PROJECT_GUIDE, raw, stored):
                try:
                    text = raw.decode('utf-8')
                except UnicodeDecodeError:
                    conflicts.append(LEGACY_PROJECT_GUIDE)
                    operations.append(Operation('skip-conflict', str(old_guide), 'Non-UTF-8 guide file'))
                else:
                    updated_text = text.replace(f'{LEGACY_STATE_DIR}/', f'{STATE_DIR}/')
                    updated_bytes = updated_text.encode('utf-8')
                    guide_write = (old_guide, new_guide, updated_bytes)
                    next_manifest.pop(LEGACY_PROJECT_GUIDE, None)
                    next_manifest[PROJECT_GUIDE] = _ownership_digest(PROJECT_GUIDE, updated_bytes)
                    operations.append(Operation('rename', f'{old_guide} -> {new_guide}',
                                                'Migrate hash-verified project guide'))
            else:
                conflicts.append(LEGACY_PROJECT_GUIDE)
                operations.append(Operation('skip-conflict', str(old_guide),
                                            'Guide is unmanaged or modified by user'))

    # Plan managed instruction block migration (AGENTS.md, CLAUDE.md).
    instruction_writes = []
    for filename in INSTRUCTION_FILES:
        path = root / filename
        if not path.exists() or _is_link_like(path) or not path.is_file():
            continue
        stored = previous_manifest.get(filename)
        if stored is None:
            continue
        raw = path.read_bytes()
        if not _owned(filename, raw, stored):
            conflicts.append(filename)
            operations.append(Operation('skip-conflict', str(path),
                                        'Managed instruction block modified by user'))
            continue
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError:
            conflicts.append(filename)
            operations.append(Operation('skip-conflict', str(path), 'Non-UTF-8 instruction file'))
            continue
        migrated = _migrate_instruction_block(text)
        if migrated is None:
            conflicts.append(filename)
            operations.append(Operation('skip-conflict', str(path),
                                        'Managed instruction markers missing or ambiguous'))
            continue
        if migrated != text:
            encoded = migrated.encode('utf-8')
            instruction_writes.append((path, encoded))
            next_manifest[filename] = _ownership_digest(filename, encoded)
            operations.append(Operation('update', str(path),
                                        'Upgrade managed instruction block to FORGE-WORKBENCH markers'))

    # Plan root .gitignore update when root .gitignore exists and tracks/mentions .ai-workbench/.
    gitignore_write = None
    ignore_path = root / IGNORE_FILE
    if ignore_path.is_file() and not _is_link_like(ignore_path):
        try:
            old_ignore = ignore_path.read_bytes().decode('utf-8')
        except UnicodeDecodeError:
            conflicts.append(IGNORE_FILE)
            operations.append(Operation('skip-conflict', str(ignore_path), 'Non-UTF-8 .gitignore'))
        else:
            needs_rule = (
                not has_ignore_rule(old_ignore, STATE_DIR)
                and (IGNORE_FILE in previous_manifest or has_ignore_rule(old_ignore, LEGACY_STATE_DIR))
            )
            if needs_rule:
                updated_ignore = managed_ignore_text(old_ignore, STATE_DIR).encode('utf-8')
                gitignore_write = (ignore_path, updated_ignore)
                if IGNORE_FILE in next_manifest:
                    next_manifest[IGNORE_FILE] = _ownership_digest(IGNORE_FILE, updated_ignore)
                operations.append(Operation('update', str(ignore_path),
                                            f'Add {STATE_DIR}/ ignore rule'))

    if manifest_present:
        operations.append(Operation('update', str(new_dir / 'managed-files.json'),
                                    'Update manifest paths and hashes for .forge-workbench/'))
    if previous_dirs:
        operations.append(Operation('update', str(new_dir / 'managed-dirs.json'),
                                    'Update managed-dirs paths for .forge-workbench/'))

    if dry_run:
        return {'project': str(root), 'status': 'preview', 'from': LEGACY_STATE_DIR,
                'to': STATE_DIR, 'dry_run': True,
                'operations': [vars(op) for op in operations], 'conflicts': conflicts}

    # Acquire lock on legacy dir briefly to ensure exclusive access, release to allow rename
    # on Windows without sharing violations, then rename (with brief retry for transient AV/indexer handles)
    # and lock the new dir.
    legacy_lock.acquire()
    legacy_lock.release()
    for delay in (0.05, 0.1, 0.2, 0.4, None):
        try:
            os.rename(legacy_dir, new_dir)
            break
        except PermissionError as exc:
            if delay is None:
                raise ValueError(
                    f'Cannot rename {legacy_dir} to {new_dir}: another process holds an open handle '
                    f'({exc}). Close editors/terminals inspecting {LEGACY_STATE_DIR}/ and retry; '
                    f'legacy {LEGACY_STATE_DIR}/ compatibility remains active in the meantime.'
                ) from exc
            time.sleep(delay)

    # Snapshot original root/manifest bytes before mutating so a mid-migration error rolls back cleanly.
    backups = []
    created_paths = []
    if guide_write is not None:
        old_g, new_g, _ = guide_write
        backups.append((old_g, old_g.read_bytes()))
        created_paths.append(new_g)
    for path, _ in instruction_writes:
        backups.append((path, path.read_bytes()))
    if gitignore_write is not None:
        path, _ = gitignore_write
        backups.append((path, path.read_bytes()))
    if manifest_present:
        backups.append((new_dir / 'managed-files.json', (new_dir / 'managed-files.json').read_bytes()))
    if previous_dirs:
        backups.append((new_dir / 'managed-dirs.json', (new_dir / 'managed-dirs.json').read_bytes()))

    new_lock = ProjectLock(root, state_dirname=STATE_DIR)
    new_lock.acquire()
    try:
        if guide_write is not None:
            old_g, new_g, data = guide_write
            _write_atomic(new_g, data)
            old_g.unlink()
        for path, data in instruction_writes:
            _write_atomic(path, data)
        if gitignore_write is not None:
            path, data = gitignore_write
            _write_atomic(path, data)
        if manifest_present:
            payload = {'schema_version': ManagedFilePlan.SCHEMA_VERSION,
                       'files': dict(sorted(next_manifest.items()))}
            _write_atomic(new_dir / 'managed-files.json',
                          (json.dumps(payload, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))
        if previous_dirs:
            payload = {'schema_version': 1, 'directories': sorted(next_dirs)}
            _write_atomic(new_dir / 'managed-dirs.json',
                          (json.dumps(payload, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))
    except BaseException:
        for path, original in reversed(backups):
            try:
                _write_atomic(path, original)
            except OSError:
                pass
        for path in reversed(created_paths):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        new_lock.release()
        try:
            os.rename(new_dir, legacy_dir)
        except OSError:
            pass
        raise
    else:
        new_lock.release()

    return {'project': str(root), 'status': 'migrated', 'from': LEGACY_STATE_DIR,
            'to': STATE_DIR, 'dry_run': False,
            'operations': [vars(op) for op in operations], 'conflicts': conflicts}
