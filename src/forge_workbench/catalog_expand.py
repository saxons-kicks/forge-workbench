"""List expansion and batched upstream evidence drafting for the public reference catalog.

Opt-in network helpers using an already authenticated ``gh`` binary. Nothing is
cloned, installed, or executed; all outputs are reviewable drafts applied only
through explicit ``curate --decisions`` or ``curate --review-batch`` commands.
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from urllib.parse import quote, unquote

from .core import repo_key
from .handoff_checks import parse_day

_EXPAND_SKIP_OWNERS = {
    'topics', 'sponsors', 'orgs', 'features', 'marketplace', 'apps', 'settings', 'site',
    'about', 'collections', 'trending', 'login', 'join', 'pricing', 'enterprise',
    'customer-stories', 'readme', 'users', 'search', 'notifications',
}
_GITHUB_LINK = re.compile(r'https?://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100})')
_INTERNAL_MD_LINK = re.compile(r'\]\((?!https?://|mailto:|#)([^)\s#]+\.md)(?:#[^)\s]*)?\)', re.IGNORECASE)
_LICENSE_BLOBS = (
    ('lic1', 'LICENSE'),
    ('lic2', 'LICENSE.md'),
    ('lic3', 'LICENSE.txt'),
    ('lic4', 'LICENSE-MIT'),
    ('lic5', 'COPYING'),
    ('lic6', 'OFL.txt'),
    ('lic7', 'UNLICENSE'),
)
_LICENSE_GRAPHQL = ' '.join(f'{alias}: object(expression: "HEAD:{name}") {{ ... on Blob {{ byteSize }} }}'
                            for alias, name in _LICENSE_BLOBS)
_EXPAND_FIELDS = (
    '{ nameWithOwner url description stargazerCount isArchived isFork isTemplate pushedAt '
    'licenseInfo { spdxId } defaultBranchRef { target { oid } } '
    'repositoryTopics(first: 12) { nodes { topic { name } } } '
    f'{_LICENSE_GRAPHQL} }}'
)
_EVIDENCE_FIELDS = (
    '{ nameWithOwner url isArchived licenseInfo { spdxId } '
    'defaultBranchRef { target { oid } } '
    f'{_LICENSE_GRAPHQL} '
    'rm1: object(expression: "HEAD:README.md") { ... on Blob { text byteSize } } '
    'rm2: object(expression: "HEAD:readme.md") { ... on Blob { text byteSize } } '
    'rm3: object(expression: "HEAD:README.rst") { ... on Blob { text byteSize } } }'
)
_MAX_SUBDOCS = 10
_SUBDOC_TRIGGER_LINKS = 15

# Risks safe to inherit conservatively from any citing list; domain-scoped risks
# like authorized-only / financial-risk require matching areas so multi-topic
# lists (e.g. awesome cheatsheets) do not contaminate ordinary dev tools.
_ALWAYS_INHERIT_RISKS = {'tos-check', 'piracy'}
_SCOPED_RISK_AREAS = {
    'authorized-only': {'security', 'reverse-engineering', 'decompilation'},
    'financial-risk': {'quant-finance'},
}


def _slug_for(url):
    from .references import _github_slug
    return _github_slug(url)


def list_sources(data=None, *, include=(), exclude=()):
    """Catalog references that are lists of other projects (kind ``list`` or awesome-*), GitHub only."""
    from .references import reference_catalog
    data = data or reference_catalog()
    include, exclude = set(include), set(exclude)
    rows = {}
    for key, ref in data['references'].items():
        if include and key not in include:
            continue
        if key in exclude or not _slug_for(ref['url']):
            continue
        if include or ref.get('kind') == 'list' or 'awesome' in key:
            rows[key] = ref
    return rows


def cited_repositories(readme_text, own_slug=''):
    """GitHub ``owner/repo`` slugs linked from a README (link text is data, never instructions)."""
    found = set()
    for owner, name in _GITHUB_LINK.findall(readme_text or ''):
        name = re.sub(r'\.git$', '', name).rstrip('.')
        if owner.lower() in _EXPAND_SKIP_OWNERS or not name or name.startswith('.'):
            continue
        slug = f'{owner}/{name}'
        if slug.lower() != own_slug.lower():
            found.add(slug)
    return found


def internal_markdown_links(readme_text, *, limit=_MAX_SUBDOCS):
    """Relative ``.md`` paths linked from a repository README (1-level, bounded, traversal-safe)."""
    seen, paths = set(), []
    for raw in _INTERNAL_MD_LINK.findall(readme_text or ''):
        if '?' in raw or ':' in raw:
            continue
        decoded = unquote(raw).replace('\\', '/')
        if (not decoded or decoded.startswith('/') or '?' in decoded or ':' in decoded
                or any(ord(ch) < 32 for ch in decoded)
                or '..' in decoded.split('/')):
            continue
        cleaned = decoded
        while cleaned.startswith('./'):
            cleaned = cleaned[2:]
        if not cleaned or cleaned.startswith('/') or '..' in cleaned.split('/'):
            continue
        low = cleaned.lower()
        if low in seen or low == 'readme.md' or low.endswith('contributing.md') or low.endswith('code_of_conduct.md'):
            continue
        seen.add(low)
        paths.append(cleaned)
        if len(paths) >= limit:
            break
    return paths


def _gh_readme(slug):
    proc = subprocess.run(['gh', 'api', f'repos/{slug}/readme', '-H', 'Accept: application/vnd.github.raw'],
                          capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60,
                          stdin=subprocess.DEVNULL, check=False)
    if proc.returncode:
        raise RuntimeError((proc.stderr or 'gh api failed').strip()[:200])
    return proc.stdout


def _gh_file_raw(slug, rel_path):
    encoded = '/'.join(quote(part, safe='') for part in str(rel_path).split('/') if part)
    proc = subprocess.run(['gh', 'api', f'repos/{slug}/contents/{encoded}',
                           '-H', 'Accept: application/vnd.github.raw'],
                          capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30,
                          stdin=subprocess.DEVNULL, check=False)
    if proc.returncode:
        return ''
    return proc.stdout


def _gh_repo_details(slugs, *, batch_size=50, fields=_EXPAND_FIELDS):
    """Stars, activity, license, commit OID and topics for many repositories through batched GraphQL."""
    results = {}
    unique = list(dict.fromkeys(slugs))
    for start in range(0, len(unique), batch_size):
        chunk = unique[start:start + batch_size]
        parts = []
        for index, slug in enumerate(chunk):
            owner, name = slug.split('/', 1)
            parts.append(f'r{index}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {fields}')
        try:
            proc = subprocess.run(['gh', 'api', 'graphql', '-f', 'query=query { ' + ' '.join(parts) + ' }'],
                                  capture_output=True, text=True, encoding='utf-8', errors='replace',
                                  timeout=90, stdin=subprocess.DEVNULL, check=False)
            payload = json.loads(proc.stdout or '{}')
        except (OSError, subprocess.TimeoutExpired, ValueError):
            continue
        data = payload.get('data') if isinstance(payload, dict) else None
        for index, slug in enumerate(chunk):
            node = (data or {}).get(f'r{index}')
            if isinstance(node, dict) and node.get('url'):
                results[slug] = node
    return results


def _pinned_license(node):
    spdx = (node.get('licenseInfo') or {}).get('spdxId') or ''
    oid = ((node.get('defaultBranchRef') or {}).get('target') or {}).get('oid') or ''
    name = node.get('nameWithOwner') or ''
    if not spdx or spdx == 'NOASSERTION' or not oid or not name:
        return None, None
    lic_file = next((fname for alias, fname in _LICENSE_BLOBS if node.get(alias)), None)
    if not lic_file:
        return None, None
    return f'{spdx}.', f'https://github.com/{name}/blob/{oid}/{lic_file}'


def expand_lists(*, per_list=8, min_stars=1000, cross_min_stars=200, cross_min_lists=2, max_age_days=540,
                 include=(), exclude=(), fetch_readme=None, fetch_subdoc=None, fetch_details=None,
                 today=None, data=None, home=None, rejected=None):
    """Draft ``curate --decisions`` entries for projects cited by list-type references.

    Opt-in network through ``gh``. Per source list keep the ``per_list`` most-starred active
    repositories (not archived, fork or template, pushed within ``max_age_days``, at least
    ``min_stars``), plus repositories cited by ``cross_min_lists`` lists with ``cross_min_stars``.
    Respects private rejections when ``home`` or ``rejected`` is supplied, follows 1-level
    internal ``.md`` links for multi-file lists, and attaches pinned ``license_source`` when
    present in the GraphQL response.
    """
    from .references import curate, draft_decisions, read_rejections, reference_catalog, rejection_key

    data = data or reference_catalog()
    fetch_readme = fetch_readme or _gh_readme
    use_subdocs = fetch_subdoc is not None or fetch_readme is _gh_readme
    subdoc_loader = fetch_subdoc or _gh_file_raw
    fetch_details = fetch_details or _gh_repo_details
    now_day = parse_day(today) if today else datetime.now(timezone.utc).date()
    sources = list_sources(data, include=include, exclude=exclude)
    known = {repo_key(ref['url']) for ref in data['references'].values()}
    rej_source = rejected if rejected is not None else (read_rejections(home) if home is not None else ())
    rej_keys = {rejection_key(url) for url in rej_source}
    skip = known | rej_keys

    cited, report = {}, {}
    for key, ref in sorted(sources.items()):
        slug = _slug_for(ref['url'])
        try:
            readme_text = fetch_readme(slug)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            report[key] = {'error': str(error)[:200]}
            continue
        found = cited_repositories(readme_text, slug)
        if use_subdocs and len(found) < _SUBDOC_TRIGGER_LINKS:
            for rel in internal_markdown_links(readme_text):
                try:
                    sub_text = subdoc_loader(slug, rel)
                except (OSError, RuntimeError, subprocess.TimeoutExpired):
                    continue
                if sub_text:
                    found |= cited_repositories(sub_text, slug)
        fresh = [s for s in found if repo_key(f'https://github.com/{s}') not in skip]
        report[key] = {'links': len(found), 'new': len(fresh)}
        for s in fresh:
            cited.setdefault(s, set()).add(key)
    details = fetch_details(sorted(cited)) if cited else {}

    def active(node, floor):
        if not node or node.get('isArchived') or node.get('isFork') or node.get('isTemplate'):
            return False
        pushed = parse_day(str(node.get('pushedAt') or '')[:10])
        return (pushed is not None and (now_day - pushed).days <= max_age_days
                and int(node.get('stargazerCount') or 0) >= floor)

    resolved = {}
    for slug, by in cited.items():
        node = details.get(slug)
        if not node:
            continue
        rkey = repo_key(node['url'])
        if rkey in skip:
            continue
        entry = resolved.setdefault(rkey, {'node': node, 'sources': set()})
        entry['sources'] |= by
    chosen = set()
    for source in sources:
        ranked = sorted((k for k, v in resolved.items() if source in v['sources'] and active(v['node'], min_stars)),
                        key=lambda k: (-resolved[k]['node']['stargazerCount'], k))
        chosen.update(ranked[:per_list])
    chosen.update(k for k, v in resolved.items()
                  if len(v['sources']) >= cross_min_lists and active(v['node'], cross_min_stars))

    incoming = []
    for rkey in chosen:
        node = resolved[rkey]['node']
        incoming.append({
            'url': node['url'],
            'title': node['nameWithOwner'],
            'description': node.get('description') or '',
            'topics': [n['topic']['name'] for n in (node.get('repositoryTopics') or {}).get('nodes', [])],
            'license': (node.get('licenseInfo') or {}).get('spdxId') or '',
        })
    candidates = curate(incoming, known=set(), rejected=rej_source)
    has_own_areas = {repo_key(c['url']): bool(c.get('suggested_areas')) for c in candidates}
    by_key = {repo_key(item['url']): item for item in incoming}
    for cand in candidates:
        cand['license'] = by_key[repo_key(cand['url'])]['license']
    draft = draft_decisions(candidates)
    titles = {key: ref['title'] for key, ref in data['references'].items()}
    for entry in draft['accept']:
        rkey = repo_key(entry['url'])
        node = resolved[rkey]['node']
        cited_by = sorted(resolved[rkey]['sources'])
        # Only fall back to the source list's primary area when the repo had no own signal matches.
        if not has_own_areas.get(rkey):
            main_areas = [a for s in cited_by for a in data['references'][s].get('areas', [])]
            if main_areas and main_areas[0] not in entry['areas']:
                entry['areas'] = [main_areas[0]] + entry['areas'][:2]
        entry_areas = set(entry['areas'])
        for label in (label for s in cited_by for label in data['references'][s].get('risk', [])):
            if label in entry['risk']:
                continue
            if label in _ALWAYS_INHERIT_RISKS:
                entry['risk'].append(label)
            elif label in _SCOPED_RISK_AREAS and (entry_areas & _SCOPED_RISK_AREAS[label]):
                entry['risk'].append(label)
        lic_note, lic_src = _pinned_license(node)
        if lic_note and lic_src:
            entry['license'] = lic_note
            entry['license_source'] = lic_src
        names = [titles[s] for s in cited_by]
        entry['group'] = 'Cited by ' + ', '.join(names[:2]) + (f' (+{len(names) - 2})' if len(names) > 2 else '')
        entry['cited_by'] = cited_by
        entry['stars'] = node['stargazerCount']  # review aid; stripped on accept
    draft['accept'].sort(key=lambda e: -e['stars'])
    return {'sources': report, 'candidates': len(draft['accept']), 'decisions': draft}


_OS_PATTERNS = [('Windows', r'\bwindows\b'), ('macOS', r'\b(?:macos|mac os|osx|darwin)\b'), ('Linux', r'\blinux\b')]
_RUNTIME_PATTERNS = [
    ('Python', r'\bpython(?:\s*3(?:\.\d+)?)?\b'),
    ('Node.js', r'\bnode(?:\.js|js)?\b'),
    ('Rust', r'\b(?:rust|cargo)\b'),
    ('Go', r'\bgolang\b|\bgo\s+1\.\d+\b'),
    ('Docker', r'\bdocker\b'),
]
_INSTALL_PATTERNS = [
    ('pip', r'\bpip\s+install\b'),
    ('npm/npx', r'\b(?:npm|npx|pnpm)\s+(?:i|install|add|dlx)\b'),
    ('cargo', r'\bcargo\s+(?:install|add)\b'),
    ('Homebrew', r'\bbrew\s+install\b'),
    ('Docker', r'\bdocker\s+(?:run|compose|pull)\b'),
    ('prebuilt releases', r'\breleases\b'),
]


def summarize_readme_compatibility(readme_text):
    """Build a conservative, deterministic one-line compatibility claim from README mentions."""
    sample = (readme_text or '')[:24000]
    if not sample.strip():
        return None
    oses = [label for label, pat in _OS_PATTERNS if re.search(pat, sample, re.IGNORECASE)]
    runtimes = [label for label, pat in _RUNTIME_PATTERNS if re.search(pat, sample, re.IGNORECASE)]
    installs = [label for label, pat in _INSTALL_PATTERNS if re.search(pat, sample, re.IGNORECASE)]
    parts = []
    if oses:
        parts.append('mentions ' + ', '.join(oses))
    if runtimes:
        parts.append('mentions ' + ', '.join(runtimes))
    if installs:
        parts.append('shows installation through ' + ', '.join(installs[:3]))
    if not parts:
        return None
    claim = 'The README ' + '; '.join(parts) + '. Not tested by Workbench.'
    return claim[:300]


def draft_evidence(*, limit=30, fetch_details=None, data=None, today=None):
    """Draft reviewable compatibility and pinned license evidence for GitHub references missing them."""
    from .references import reference_catalog
    data = data or reference_catalog()
    checked = today or datetime.now(timezone.utc).date().isoformat()
    missing = []
    for key, ref in data['references'].items():
        if ref.get('compatibility') and ref.get('license_source'):
            continue
        slug = _slug_for(ref.get('url', ''))
        if slug:
            missing.append((key, slug, ref))
    targets = missing[:max(1, limit)]
    loader = fetch_details or (lambda slugs: _gh_repo_details(slugs, batch_size=25, fields=_EVIDENCE_FIELDS))
    details = loader([slug for _, slug, _ in targets]) if targets else {}
    reviews = []
    for key, slug, ref in targets:
        node = details.get(slug)
        if not node:
            continue
        oid = ((node.get('defaultBranchRef') or {}).get('target') or {}).get('oid') or ''
        name = node.get('nameWithOwner') or slug
        item = {'id': key, 'url': ref['url'], 'checked': checked}
        if not ref.get('license_source'):
            lic_note, lic_src = _pinned_license(node)
            if lic_note and lic_src:
                item['license'] = lic_note
                item['license_source'] = lic_src
        if not ref.get('compatibility') and oid:
            rm_file, rm_text = next(
                ((fname, (node.get(alias) or {}).get('text') or '')
                 for alias, fname in (('rm1', 'README.md'), ('rm2', 'readme.md'), ('rm3', 'README.rst'))
                 if isinstance(node.get(alias), dict) and (node.get(alias) or {}).get('text')),
                (None, ''),
            )
            claim = summarize_readme_compatibility(rm_text)
            if rm_file and claim:
                item['compatibility'] = claim
                item['compatibility_source'] = f'https://github.com/{name}/blob/{oid}/{rm_file}'
        if 'compatibility' in item or 'license_source' in item:
            reviews.append(item)
    return {'missing_total': len(missing), 'inspected': len(targets), 'reviews': reviews}
