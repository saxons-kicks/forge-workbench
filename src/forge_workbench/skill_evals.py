"""Opt-in behavioral regression evals for canonical skills, expressed as a promptfoo config.

Nothing here runs a model or third-party code. Cases live in an optional
``evals.yaml`` beside each ``SKILL.md``; this module validates them and renders a
promptfoo configuration that the user may run explicitly (default provider: local Ollama).
"""
import os
from pathlib import Path

import yaml

from .workbench import registry

EVALS_FILE = 'evals.yaml'
DEFAULT_PROVIDER = 'ollama:chat:llama3.1'
PROVIDER_ENV = 'AIWH_EVAL_PROVIDER'
# The skill body is embedded with nunjucks' `dump` filter so quotes and newlines stay valid JSON.
PROMPT_TEMPLATE = ('[{"role": "system", "content": {{ skill | dump }}}, '
                   '{"role": "user", "content": {{ task | dump }}}]')
_CASE_KEYS = {'description', 'prompt', 'assert'}
_VALUELESS = {'is-json', 'contains-json'}


def resolve_provider(provider=None, env=None):
    """Argument wins, then AIWH_EVAL_PROVIDER, then the local Ollama default."""
    env = os.environ if env is None else env
    return (provider or '').strip() or env.get(PROVIDER_ENV, '').strip() or DEFAULT_PROVIDER


def _skill_body(skill_md):
    lines = skill_md.read_text(encoding='utf-8').splitlines()
    end = lines.index('---', 1)  # registry() already guarantees the delimiters exist
    return '\n'.join(lines[end + 1:]).strip() + '\n'


def validate_evals(data, source='evals.yaml'):
    """Return the validated case list or raise ValueError naming the source and field."""
    if not isinstance(data, list) or not data:
        raise ValueError(f'Invalid evals {source}: top level must be a non-empty list of cases')
    seen = set()
    for index, case in enumerate(data, 1):
        where = f'Invalid evals {source}: case {index}'
        if not isinstance(case, dict):
            raise ValueError(f'{where} must be a mapping')
        unknown = sorted(set(case) - _CASE_KEYS)
        if unknown:
            raise ValueError(f'{where} has unknown keys: {", ".join(map(str, unknown))}')
        for key in ('description', 'prompt'):
            if not isinstance(case.get(key), str) or not case[key].strip():
                raise ValueError(f'{where}: {key} must be a non-empty string')
        if case['description'] in seen:
            raise ValueError(f'{where}: duplicate description {case["description"]!r}')
        seen.add(case['description'])
        checks = case.get('assert')
        if not isinstance(checks, list) or not checks:
            raise ValueError(f'{where}: assert must be a non-empty list')
        for number, check in enumerate(checks, 1):
            if (not isinstance(check, dict) or not isinstance(check.get('type'), str)
                    or not check['type'].strip()):
                raise ValueError(f'{where}: assert {number} must be a mapping with a string type')
            bare = check['type'].removeprefix('not-')
            if bare not in _VALUELESS and (check.get('value') in (None, '')):
                raise ValueError(f'{where}: assert {number} ({check["type"]}) requires a value')
    return data


def load_evals(skill_dir):
    """Cases for one skill directory, or None when it has no evals.yaml."""
    path = Path(skill_dir) / EVALS_FILE
    if not path.is_file():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, yaml.YAMLError) as error:
        raise ValueError(f'Invalid evals {path}: {error}') from error
    return validate_evals(data, str(path))


def eval_coverage(skills=None):
    """Names of skills with and without evals.yaml (cases are not validated here)."""
    available = registry()['skills']
    names = _select(available, skills)
    with_evals = [n for n in names if (available[n] / EVALS_FILE).is_file()]
    return {'with_evals': with_evals, 'without': [n for n in names if n not in with_evals]}


def _select(available, skills):
    if not skills:
        return sorted(available)
    unknown = sorted(set(skills) - set(available))
    if unknown:
        raise ValueError(f'Unknown skill(s): {", ".join(unknown)}')
    return sorted(set(skills))


def build_promptfoo_config(skills=None, provider=None):
    """Build the promptfoo config dict. Skills without evals are skipped and listed in
    ``config['metadata']['aiwh_skills_skipped']``."""
    available = registry()['skills']
    names = _select(available, skills)
    tests, covered, skipped = [], [], []
    for name in names:
        cases = load_evals(available[name])
        if cases is None:
            skipped.append(name)
            continue
        covered.append(name)
        body = _skill_body(available[name] / 'SKILL.md')
        for case in cases:
            tests.append({'description': f'{name}: {case["description"]}',
                          'vars': {'skill': body, 'task': case['prompt']},
                          'assert': case['assert']})
    return {
        'description': 'Forge Workbench skill behavioral evals (opt-in)',
        'prompts': [PROMPT_TEMPLATE],
        'providers': [resolve_provider(provider)],
        'tests': tests,
        'metadata': {'aiwh_skills_with_evals': covered, 'aiwh_skills_skipped': skipped},
    }


def write_promptfoo_config(path, skills=None, provider=None):
    """Write the config as YAML with LF endings; returns the config dict."""
    config = build_promptfoo_config(skills, provider)
    text = yaml.safe_dump(config, sort_keys=False, allow_unicode=True, width=100)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(text)
    return config


def score_skills(skills=None):
    """Deterministic 0-100 quality scorecard across metadata, conciseness, hygiene and eval coverage.

    Inspired by gepa-ai/gepa and zou-group/textgrad: gives a reproducible local signal for
    prioritizing skill improvements without calling an external LLM.
    """
    from .skilltools import (DEFAULT_BUDGET_BYTES, GENERIC_DESCRIPTION, HYPE_PHRASES,
                             _budget_override, _frontmatter_and_body, estimate_tokens, lint_skills)

    available = registry()['skills']
    names = _select(available, skills)
    selected_map = {n: available[n] for n in names}
    lint_res = lint_skills(selected_map)
    findings_by_skill = {}
    for finding in lint_res['findings']:
        for item in finding['skill'].split(', '):
            findings_by_skill.setdefault(item.strip(), []).append(finding['rule'])

    entries = []
    with_evals = 0
    for name in names:
        skill_dir = Path(selected_map[name])
        skill_md = skill_dir / 'SKILL.md'
        desc, body = _frontmatter_and_body(skill_md)
        raw_bytes = skill_md.stat().st_size
        budget = _budget_override(skill_md) or DEFAULT_BUDGET_BYTES
        tokens = estimate_tokens(body)
        lint_rules = findings_by_skill.get(name, [])

        # 1. Metadata clarity (0-25)
        meta_score = 0
        if 40 <= len(desc) <= 300:
            meta_score += 15
        elif len(desc) >= 40:
            meta_score += 10
        elif len(desc) >= 20:
            meta_score += 5
        if not GENERIC_DESCRIPTION.search(desc):
            meta_score += 5
        if any(tok in desc.lower() for tok in ('use when', 'when ', 'for ', 'audit', 'review', 'debug', 'build')):
            meta_score += 5

        # 2. Conciseness & budget discipline (0-25)
        concise_score = 0
        if raw_bytes <= budget:
            concise_score += 10
        if tokens <= 1200:
            concise_score += 10
        elif tokens <= 2500:
            concise_score += 5
        if not HYPE_PHRASES.search(body):
            concise_score += 5

        # 3. Lint hygiene (0-25)
        hygiene_score = max(0, 25 - 10 * len(lint_rules))

        # 4. Behavioral eval coverage (0-25)
        eval_score = 0
        eval_cases = 0
        eval_types = 0
        try:
            cases = load_evals(skill_dir)
        except ValueError:
            cases = None
        if cases:
            with_evals += 1
            eval_cases = len(cases)
            eval_types = len({chk['type'] for c in cases for chk in c.get('assert', []) if isinstance(chk, dict)})
            eval_score += 15
            if eval_cases >= 3:
                eval_score += 5
            if eval_types >= 2:
                eval_score += 5

        total = meta_score + concise_score + hygiene_score + eval_score
        suggestions = []
        if not cases:
            suggestions.append('add evals.yaml regression cases')
        elif eval_cases < 3:
            suggestions.append('expand evals.yaml to >=3 cases')
        if raw_bytes > budget or tokens > 1200:
            suggestions.append('trim body or move details to references/')
        if lint_rules:
            suggestions.append('resolve lint findings: ' + ', '.join(sorted(set(lint_rules))))
        if meta_score < 25:
            suggestions.append('sharpen trigger phrasing in description')

        entries.append({
            'skill': name,
            'score': total,
            'breakdown': {
                'metadata': meta_score,
                'conciseness': concise_score,
                'hygiene': hygiene_score,
                'evals': eval_score,
            },
            'tokens': tokens,
            'eval_cases': eval_cases,
            'lint_findings': len(lint_rules),
            'suggestions': suggestions,
        })

    entries.sort(key=lambda e: (e['score'], e['skill']))
    avg = round(sum(e['score'] for e in entries) / len(entries), 1) if entries else 0.0
    return {
        'skills': len(entries),
        'average_score': avg,
        'with_evals': with_evals,
        'lowest': [{'skill': e['skill'], 'score': e['score'], 'suggestions': e['suggestions']} for e in entries[:5]],
        'entries': entries,
    }


def score_markdown(report):
    lines = [
        f'# Forge Workbench — Skill Quality Scorecard (avg {report["average_score"]}/100)',
        '',
        f'Skills scored: {report["skills"]} | With evals.yaml: {report["with_evals"]}/{report["skills"]}',
        '',
        '| Skill | Score | Meta | Concise | Hygiene | Evals | Tokens | Next improvement |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |',
    ]
    for e in report['entries']:
        b = e['breakdown']
        nxt = e['suggestions'][0] if e['suggestions'] else 'none'
        lines.append(
            f'| `{e["skill"]}` | {e["score"]} | {b["metadata"]} | {b["conciseness"]} | '
            f'{b["hygiene"]} | {b["evals"]} | {e["tokens"]} | {nxt} |'
        )
    return '\n'.join(lines) + '\n'
