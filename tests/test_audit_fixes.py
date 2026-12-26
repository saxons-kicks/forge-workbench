"""Regression tests for the 17 code-review & security-audit fixes."""
from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))


class TestAuditFixes(unittest.TestCase):
    def test_html_report_single_pass_prevents_placeholder_injection(self):
        from forge_workbench.html_report import catalog_html

        items = [{
            'id': 'abc123',
            'title': 'benign" onmouseover="alert(1)',
            'url': 'https://example.com/a',
            'categories': ['__DATA__'],
            'sources': ['__RISKS__'],
            'first_seen': '2026-01-01T00:00:00+00:00',
        }]
        rendered = catalog_html(items, generated='2026-12-26')
        self.assertIn('<option value="__DATA__">__DATA__ (1)</option>', rendered)
        self.assertIn('<option value="__RISKS__">__RISKS__ (1)</option>', rendered)
        self.assertNotIn('<option value="[{"id":', rendered)
        self.assertIn('<script id="data" type="application/json">[{"id": "abc123"', rendered)

    def test_export_local_references_preserves_cited_by_readability(self):
        from forge_workbench.references import export_local_references, read_local_references

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            home = tmp_path / 'home'
            cat_path = tmp_path / 'catalog.json'
            sample_catalog = {
                'schema_version': 1,
                'risk_labels': {'tos-check': 'Check ToS'},
                'categories': {'agent-tooling': {'label': 'Agent Tooling', 'areas': ['ai-automation']}},
                'references': {
                    'awesome-parent': {
                        'title': 'Awesome Parent',
                        'url': 'https://github.com/example/awesome-parent',
                        'category': 'agent-tooling',
                        'kind': 'list',
                        'areas': ['ai-automation'],
                        'risk': [],
                    },
                    'child-tool': {
                        'title': 'Child Tool',
                        'url': 'https://github.com/example/child-tool',
                        'category': 'agent-tooling',
                        'kind': 'repository',
                        'areas': ['ai-automation'],
                        'risk': ['tos-check'],
                        'cited_by': ['awesome-parent'],
                    },
                },
            }
            cat_path.write_text(json.dumps(sample_catalog), encoding='utf-8')
            res = export_local_references(home, risk='tos-check', prune=False, catalog_path=cat_path)
            self.assertEqual(res['moved'], 1)
            loaded = read_local_references(home, catalog=sample_catalog)
            self.assertIn('child-tool', loaded)

    def test_project_map_edges_above_200_and_js_dotted_and_cross_language(self):
        from forge_workbench.project_map import impact_analysis, map_project

        # 1. JS/TS dotted filenames + TS ESM .js specifier
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'src').mkdir()
            (root / 'src' / 'auth.service.ts').write_text('export function login() { return true; }\n', encoding='utf-8')
            (root / 'src' / 'user.helper.ts').write_text('export const ok = 1;\n', encoding='utf-8')
            (root / 'src' / 'app.ts').write_text(
                "import { login } from './auth.service';\nimport { ok } from './user.helper.js';\n",
                encoding='utf-8',
            )
            mapping = map_project(root)
            targets = {(e['from'], e['to']) for e in mapping['edges']}
            self.assertIn(('src/app.ts', 'src/auth.service.ts'), targets)
            self.assertIn(('src/app.ts', 'src/user.helper.ts'), targets)

        # 2. Cross-language false edges prevented
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pkg').mkdir()
            (root / 'pkg' / 'util.ts').write_text('export const x = 1;\n', encoding='utf-8')
            (root / 'main.py').write_text('import util\n', encoding='utf-8')
            mapping = map_project(root)
            self.assertEqual(mapping['edges'], [])

        # 3. >200 edges preserved without silent truncation
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'core.py').write_text('def f(): return 1\n', encoding='utf-8')
            for idx in range(215):
                (root / f'mod_{idx:03d}.py').write_text('import core\n', encoding='utf-8')
            mapping = map_project(root)
            self.assertEqual(len(mapping['edges']), 215)
            self.assertFalse(mapping['edges_truncated'])
            imp = impact_analysis(mapping, 'core.py')
            self.assertEqual(len(imp['direct_dependents']), 215)

    def test_validate_and_verify_reject_dirty_reverted_and_null_head(self):
        from forge_workbench.handoff_plan import verify_handoff
        from forge_workbench.validate import evaluate_evidence
        from forge_workbench.workbench import resume

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
            subprocess.run(['git', 'config', 'user.email', 'test@example.com'], cwd=root, check=True)
            subprocess.run(['git', 'config', 'user.name', 'Test'], cwd=root, check=True)
            (root / 'a.txt').write_text('v1\n', encoding='utf-8')
            (root / '.gitignore').write_text('.forge-workbench/\n', encoding='utf-8')
            subprocess.run(['git', 'add', '.'], cwd=root, check=True)
            subprocess.run(['git', 'commit', '-q', '-m', 'init'], cwd=root, check=True)
            head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()

            ev_dirty = evaluate_evidence(root, {'status': 'passed', 'head_commit': head, 'working_tree_dirty': True})
            self.assertTrue(ev_dirty['stale'])
            self.assertEqual(ev_dirty['effective_status'], 'stale')

            ev_null = evaluate_evidence(root, {'status': 'passed', 'head_commit': None, 'working_tree_dirty': False})
            self.assertTrue(ev_null['stale'])
            self.assertEqual(ev_null['effective_status'], 'stale')

            resume(root, dry_run=False)
            state_path = root / '.forge-workbench' / 'state.json'
            state = json.loads(state_path.read_text(encoding='utf-8'))
            state['validation'] = {
                'command': 'pytest', 'status': 'passed', 'exit_code': 0,
                'head_commit': None, 'working_tree_dirty': False,
            }
            state_path.write_text(json.dumps(state), encoding='utf-8')
            ver = verify_handoff(root)
            val_check = next(c for c in ver['checks'] if c['name'] == 'validation_evidence')
            self.assertEqual(val_check['status'], 'warn')

    def test_validate_split_windows_trailing_double_backslash(self):
        from forge_workbench.validate import _split_windows

        self.assertEqual(_split_windows(r'pytest "C:\my dir\\"'), ['pytest', 'C:\\my dir\\'])
        self.assertEqual(_split_windows(r'python -c "print(\"ok\")"'), ['python', '-c', 'print("ok")'])

    def test_security_audit_flags_oversized_file_and_parent_link(self):
        from forge_workbench.security_audit import MAX_AUDIT_BYTES, security_audit

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'AGENTS.md').write_text('x' * (MAX_AUDIT_BYTES + 100), encoding='utf-8')
            res = security_audit(root)
            self.assertFalse(res['ok'])
            self.assertTrue(any(f['rule'] == 'oversized-file' for f in res['findings']))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.agents' / 'skills').mkdir(parents=True)
            agents_dir = (root / '.agents').resolve()
            with mock.patch('forge_workbench.manifest._is_link_like',
                            side_effect=lambda p: Path(p).resolve() == agents_dir):
                res = security_audit(root)
            self.assertFalse(res['ok'])
            self.assertTrue(any(f['rule'] == 'symlink-risk' and f['path'] == '.agents' for f in res['findings']))

    def test_skilltools_import_legacy_gitignore_and_non_utf8_conflict(self):
        from forge_workbench.skilltools import import_skills

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / 'src_skills' / 'demo-skill'
            src.mkdir(parents=True)
            (src / 'SKILL.md').write_text(
                '---\nname: demo-skill\ndescription: Demo skill for legacy project import testing.\n---\n\nBody.\n',
                encoding='utf-8',
            )

            legacy = tmp_path / 'legacy'
            (legacy / '.ai-workbench').mkdir(parents=True)
            (legacy / '.gitignore').write_text('*.pyc\n', encoding='utf-8')
            import_skills(src.parent, legacy, agent='claude', dry_run=False)
            gi = (legacy / '.gitignore').read_text(encoding='utf-8')
            self.assertIn('.ai-workbench/', gi)
            self.assertNotIn('.forge-workbench/', gi)

            non_utf8 = tmp_path / 'non_utf8'
            non_utf8.mkdir()
            (non_utf8 / '.gitignore').write_bytes(b'\xff\xfe invalid utf8')
            res = import_skills(src.parent, non_utf8, agent='claude', dry_run=False)
            self.assertIn('.gitignore', res['managed_files']['conflicting'])
            self.assertFalse((non_utf8 / '.forge-workbench' / 'managed-files.transaction').exists())

    def test_skilltools_yaml_multiline_description(self):
        from forge_workbench.skilltools import _frontmatter_and_body, lint_skills

        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / 'yaml-multiline'
            sdir.mkdir()
            sfile = sdir / 'SKILL.md'
            sfile.write_text(
                '---\nname: yaml-multiline\ndescription: >\n'
                '  Use when auditing native binaries for memory safety and ABI drift across builds.\n'
                '---\n\n# Steps\n\n1. Verify symbols and offsets against the real build.\n',
                encoding='utf-8',
            )
            desc, _ = _frontmatter_and_body(sfile)
            self.assertIn('auditing native binaries', desc)
            lint = lint_skills({'yaml-multiline': sdir})
            self.assertFalse(any(f['rule'] == 'vague-description' for f in lint['findings']))

    def test_cli_catalog_mixed_accept_reject_regenerates_docs(self):
        from forge_workbench.cli import get_parser
        from forge_workbench.cli_catalog import run_curate

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            home = tmp_path / 'home'
            home.mkdir()
            dec = tmp_path / 'decisions.json'
            dec.write_text(json.dumps({
                'accept': [{'url': 'https://github.com/example/good-tool', 'category': 'other', 'areas': ['devops']}],
                'reject': [{'url': 'https://accounts.google.com/signin', 'reason': 'sensitive'}],
            }), encoding='utf-8')
            args = get_parser().parse_args(['curate', '--decisions', str(dec)])
            write_doc_called = False

            def fake_write():
                nonlocal write_doc_called
                write_doc_called = True
                return 'docs/REFERENCES.md'

            with (
                mock.patch('forge_workbench.references.accept_references',
                           return_value={'accepted': ['example-good-tool'], 'errors': []}),
                mock.patch('forge_workbench.references.write_document', side_effect=fake_write),
                mock.patch('forge_workbench.references.write_readme_counts', return_value=False),
                mock.patch('sys.stdout', new_callable=io.StringIO),
                mock.patch('sys.stderr', new_callable=io.StringIO),
            ):
                rc = run_curate(args, home, load_github=lambda: [], refresh_report=lambda h: None)
            self.assertEqual(rc, 1)
            self.assertTrue(write_doc_called)

    def test_cli_sync_catches_sqlite3_error_after_saving_catalog(self):
        from forge_workbench.cli import get_parser
        from forge_workbench.cli_sync import run_sync

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            home = tmp_path / 'home'
            home.mkdir()
            stars = tmp_path / 'stars.json'
            stars.write_text(json.dumps([{'html_url': 'https://github.com/a/b', 'full_name': 'a/b'}]), encoding='utf-8')
            args = get_parser().parse_args(['sync', '--stars-json', str(stars)])
            with (
                mock.patch('forge_workbench.semantic.refresh_existing_index',
                           side_effect=sqlite3.OperationalError('database is locked')),
                mock.patch('sys.stdout', new_callable=io.StringIO),
                mock.patch('sys.stderr', new_callable=io.StringIO),
            ):
                rc = run_sync(args, home, detect_browsers=lambda: [], load_github=lambda: [],
                              refresh_report=lambda h: None)
            self.assertEqual(rc, 0)
            self.assertTrue((home / 'catalog.json').is_file())

    def test_catalog_expand_rejects_encoded_traversal_query_and_scheme(self):
        from forge_workbench.catalog_expand import internal_markdown_links

        md = (
            '[a](%2e%2e/%2e%2e/other/repo/contents/secret.md) '
            '[b](docs/guide.md?ref=evil&x=.md) '
            '[c](file:etc/passwd.md) '
            '[ok](docs/sub/valid.md)'
        )
        self.assertEqual(internal_markdown_links(md), ['docs/sub/valid.md'])

    def test_proc_batch_rejects_newlines_and_prevents_percent_expansion(self):
        from forge_workbench.proc import _quote_cmd_arg, run_command

        with self.assertRaises(ValueError):
            _quote_cmd_arg('ok\necho injected')
        with self.assertRaises(ValueError):
            _quote_cmd_arg('hello %OS% world')
        self.assertEqual(_quote_cmd_arg('%OS%'), '^%OS^%')
        if os.name == 'nt':
            with tempfile.TemporaryDirectory() as tmp:
                bat = Path(tmp) / 'echo_arg.bat'
                bat.write_text('@echo off\necho ARG=%~1\n', encoding='utf-8')
                res = run_command([str(bat), '%OS%'], cwd=tmp, timeout=10)
                self.assertEqual(res['stdout'].strip(), 'ARG=%OS%')

    def test_semantic_does_not_leak_handoffs_when_project_omitted(self):
        from forge_workbench.handoff_plan import record_decision
        from forge_workbench.semantic import search_index
        from forge_workbench.workbench import resume

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            home = tmp_path / 'home'
            home.mkdir()
            proj = tmp_path / 'proj_secret'
            proj.mkdir()
            resume(proj, dry_run=False)
            record_decision(proj, 'DEC-999', text='XylophoneQuantumSecretProjectAlpha', rationale='Private')
            r_with = search_index('XylophoneQuantumSecretProjectAlpha', home=home, source='all', project=proj)
            self.assertEqual(len(r_with['results']), 1)
            r_without = search_index('XylophoneQuantumSecretProjectAlpha', home=home, source='all', project=None)
            self.assertEqual(r_without['results'], [])

    def test_handoff_export_quotes_yaml_scalars_and_refuses_symlinks(self):
        from forge_workbench.handoff_export import export_handoff

        with tempfile.TemporaryDirectory() as tmp:
            for dirname in ('[my-app]', '[unclosed'):
                proj = Path(tmp) / dirname
                proj.mkdir()
                res = export_handoff(proj, 'memory')
                fm = res['files']['MEMORY_INDEX.md'].split('---', 2)[1]
                parsed = yaml.safe_load(fm)
                self.assertEqual(parsed['project'], dirname)
                self.assertIsInstance(parsed['project'], str)

            out_dir = Path(tmp) / 'out'
            out_dir.mkdir()
            with mock.patch('forge_workbench.manifest._is_link_like', return_value=True):
                with self.assertRaises(ValueError):
                    export_handoff(Path(tmp) / '[my-app]', 'memory', output=out_dir)

    def test_toon_empty_dict_in_heterogeneous_list(self):
        from forge_workbench.toon import dumps

        out = dumps({'items': [{}, {'a': 1}]})
        self.assertIn('  - {}\n', out)
        self.assertNotIn('  - "{}"', out)

    def test_core_attach_respects_equivalent_gitignore_and_rejects_latin1(self):
        from forge_workbench.core import attach

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.gitignore').write_text('/.forge-workbench/\n', encoding='utf-8')
            attach(root, [], dry_run=False)
            gi = (root / '.gitignore').read_text(encoding='utf-8')
            self.assertEqual(gi, '/.forge-workbench/\n')
            self.assertTrue((root / '.forge-workbench' / '.gitignore').is_file())

            root2 = Path(tmp) / 'latin1'
            root2.mkdir()
            (root2 / 'AGENTS.md').write_bytes(b'# Instru\xe7\xf5es\n')
            with self.assertRaises(ValueError):
                attach(root2, [], dry_run=False)

    def test_doc_index_bounds_docx_stream_and_skips_links(self):
        from forge_workbench.doc_index import _extract_docx, _iter_files

        with tempfile.TemporaryDirectory() as tmp:
            docx = Path(tmp) / 'big.docx'
            xml = (
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body><w:p><w:r><w:t>' + ('A' * 2000) + '</w:t></w:r></w:p></w:body></w:document>'
            ).encode('utf-8')
            with zipfile.ZipFile(docx, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr('word/document.xml', xml)
            # Even if file_size header is spoofed low, the bounded stream read enforces the limit.
            with (
                mock.patch.object(zipfile.ZipFile, 'getinfo', return_value=mock.Mock(file_size=10)),
                mock.patch.object(zipfile.ZipFile, 'open', return_value=io.BytesIO(xml)),
            ):
                with self.assertRaisesRegex(ValueError, 'document.xml too large'):
                    _extract_docx(docx, max_bytes=100)

            d = Path(tmp) / 'docs'
            d.mkdir()
            f = d / 'note.txt'
            f.write_text('hi', encoding='utf-8')
            with mock.patch('forge_workbench.manifest._is_link_like', side_effect=lambda p: Path(p) == f):
                self.assertEqual(list(_iter_files(d)), [])

    def test_project_migrate_rolls_back_on_mid_write_failure(self):
        from forge_workbench.manifest import migrate_project
        from forge_workbench.workbench import bootstrap

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.ai-workbench').mkdir()
            bootstrap(root, agent='claude', dry_run=False)
            self.assertTrue((root / '.ai-workbench').is_dir())
            self.assertTrue((root / 'AI-WORKBENCH.md').is_file())

            from forge_workbench import project_migrate as pm
            real_write = pm._write_atomic
            calls = {'n': 0}

            def fail_on_second(path, data):
                calls['n'] += 1
                if calls['n'] == 2:
                    raise PermissionError('simulated lock on CLAUDE.md')
                return real_write(path, data)

            with mock.patch.object(pm, '_write_atomic', side_effect=fail_on_second):
                with self.assertRaises(PermissionError):
                    migrate_project(root, dry_run=False)
            # Rollback restored .ai-workbench/ and AI-WORKBENCH.md, and cleaned FORGE-WORKBENCH.md.
            self.assertTrue((root / '.ai-workbench').is_dir())
            self.assertFalse((root / '.forge-workbench').exists())
            self.assertTrue((root / 'AI-WORKBENCH.md').is_file())
            self.assertFalse((root / 'FORGE-WORKBENCH.md').exists())

    def test_handoff_gate_detects_link_like_transaction_dir(self):
        from forge_workbench.handoff_plan import handoff_gate
        from forge_workbench.workbench import resume

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resume(root, dry_run=False)
            tx = (root / '.forge-workbench' / 'managed-files.transaction').resolve()
            with mock.patch('forge_workbench.manifest._is_link_like',
                            side_effect=lambda p: Path(p).resolve() == tx):
                gate = handoff_gate(root)
            tx_check = next(c for c in gate['checks'] if c['name'] == 'managed_transaction')
            self.assertEqual(tx_check['status'], 'fail')


if __name__ == '__main__':
    unittest.main()
