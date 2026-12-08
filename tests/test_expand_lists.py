import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from forge_workbench.references import (CATALOG_PATH, cited_repositories, expand_lists,  # noqa: E402
                                        list_sources, validate_references)


def _node(slug, stars, *, pushed='2026-11-01', url=None, **flags):
    return {'nameWithOwner': slug, 'url': url or f'https://github.com/{slug}', 'description': f'{slug} tool',
            'stargazerCount': stars, 'pushedAt': pushed + 'T00:00:00Z', 'licenseInfo': {'spdxId': 'MIT'},
            'repositoryTopics': {'nodes': []}, **flags}


def _data():
    return {'references': {
        'alpha-awesome-x': {'url': 'https://github.com/alpha/awesome-x', 'title': 'Awesome X', 'kind': 'list',
                            'areas': ['backend'], 'risk': []},
        'beta-awesome-y': {'url': 'https://github.com/beta/awesome-y', 'title': 'Awesome Y', 'kind': 'list',
                           'areas': ['data-analytics'], 'risk': ['tos-check']},
        'known-tool': {'url': 'https://github.com/known/tool', 'title': 'Known', 'kind': 'tool',
                       'areas': ['backend']},
    }}


class ExpandListsTest(unittest.TestCase):
    def test_cited_repositories_skips_github_pages_and_self(self):
        text = ('[a](https://github.com/foo/bar) [b](https://github.com/topics/cli) '
                '[c](https://github.com/alpha/awesome-x) [d](https://github.com/foo/baz.git)')
        self.assertEqual(cited_repositories(text, 'alpha/awesome-x'), {'foo/bar', 'foo/baz'})

    def test_list_sources_honours_kind_include_and_exclude(self):
        data = _data()
        self.assertEqual(set(list_sources(data)), {'alpha-awesome-x', 'beta-awesome-y'})
        self.assertEqual(set(list_sources(data, exclude=['beta-awesome-y'])), {'alpha-awesome-x'})
        self.assertEqual(set(list_sources(data, include=['known-tool'])), {'known-tool'})

    def test_expand_ranks_filters_dedups_and_records_provenance(self):
        readmes = {
            'alpha/awesome-x': ' '.join(f'https://github.com/{s}' for s in (
                'p/big', 'p/mid', 'p/small', 'p/archived', 'p/old', 'p/fork', 'known/tool', 'p/shared', 'p/renamed')),
            'beta/awesome-y': 'https://github.com/p/shared https://github.com/p/new-name',
        }
        details = {
            'p/big': _node('p/big', 9000), 'p/mid': _node('p/mid', 5000), 'p/small': _node('p/small', 1500),
            'p/archived': _node('p/archived', 99999, isArchived=True),
            'p/old': _node('p/old', 50000, pushed='2020-01-01'),
            'p/fork': _node('p/fork', 80000, isFork=True),
            'p/shared': _node('p/shared', 300),
            # Old slug and new slug resolve to one repository.
            'p/renamed': _node('p/new-name', 2000, url='https://github.com/p/new-name'),
            'p/new-name': _node('p/new-name', 2000),
        }
        calls = []

        def fetch_details(slugs):
            calls.append(slugs)
            return {s: details[s] for s in slugs if s in details}

        result = expand_lists(per_list=2, data=_data(), today='2026-12-01',
                              fetch_readme=lambda slug: readmes[slug], fetch_details=fetch_details)
        accepted = {e['url']: e for e in result['decisions']['accept']}
        self.assertNotIn('known/tool', ' '.join(calls[0]))
        self.assertEqual(set(accepted), {'https://github.com/p/big', 'https://github.com/p/mid',
                                         'https://github.com/p/new-name', 'https://github.com/p/shared'})
        self.assertEqual(result['candidates'], 4)
        renamed = accepted['https://github.com/p/new-name']
        self.assertEqual(renamed['cited_by'], ['alpha-awesome-x', 'beta-awesome-y'])
        self.assertIn('tos-check', renamed['risk'])
        self.assertEqual(renamed['group'], 'Cited by Awesome X, Awesome Y')
        self.assertEqual(accepted['https://github.com/p/big']['areas'][0], 'backend')
        self.assertEqual([e['stars'] for e in result['decisions']['accept']], [9000, 5000, 2000, 300])
        self.assertEqual(result['sources']['beta-awesome-y'], {'links': 2, 'new': 2})

    def test_readme_errors_are_reported_per_source(self):
        def fetch_readme(slug):
            if slug == 'beta/awesome-y':
                raise RuntimeError('HTTP 404')
            return 'https://github.com/p/big'

        result = expand_lists(data=_data(), today='2026-12-01', fetch_readme=fetch_readme,
                              fetch_details=lambda slugs: {'p/big': _node('p/big', 9000)})
        self.assertEqual(result['sources']['beta-awesome-y'], {'error': 'HTTP 404'})
        self.assertEqual(result['candidates'], 1)


class CitedByValidationTest(unittest.TestCase):
    def _catalog(self):
        return json.loads(CATALOG_PATH.read_text(encoding='utf-8'))

    def test_cited_by_must_reference_other_keys(self):
        data = self._catalog()
        first, second = list(data['references'])[:2]
        data['references'][first]['cited_by'] = [second]
        validate_references(data)
        for bad in ([], [first], ['missing-key'], [second, second], 'text'):
            data['references'][first]['cited_by'] = bad
            with self.assertRaisesRegex(ValueError, 'cited_by'):
                validate_references(data)


class CitedByRankingTest(unittest.TestCase):
    def test_more_cited_reference_wins_ties_only(self):
        from unittest import mock
        from forge_workbench import references as refs
        data = {'references': {
            'a-plain': {'url': 'https://example.com/a', 'title': 'A plain', 'kind': 'tool', 'areas': ['backend']},
            'b-cited': {'url': 'https://example.com/b', 'title': 'B cited', 'kind': 'tool', 'areas': ['backend'],
                        'cited_by': ['a-plain', 'c-risky']},
            'c-risky': {'url': 'https://example.com/c', 'title': 'C risky', 'kind': 'tool', 'areas': ['backend'],
                        'risk': ['tos-check'], 'cited_by': ['a-plain', 'b-cited']},
        }}
        with mock.patch.object(refs, 'reference_catalog', return_value=data):
            order = [row['id'] for row in refs.references_for(['backend'])]
        self.assertEqual(order, ['b-cited', 'a-plain', 'c-risky'])


class FreshnessMarkdownTest(unittest.TestCase):
    def test_lists_only_actionable_rows_and_counts_them(self):
        from forge_workbench.references import freshness_markdown
        report = [
            {'id': 'ok-one', 'url': 'https://github.com/a/b', 'status': 'ok', 'renamed_to': None},
            {'id': 'moved', 'url': 'https://github.com/a/c', 'status': 'ok', 'renamed_to': 'https://github.com/z/c'},
            {'id': 'gone', 'url': 'https://github.com/a/d', 'status': 'missing', 'reason': 'HTTP 404'},
            {'id': 'old', 'url': 'https://github.com/a/e', 'status': 'stale', 'renamed_to': None},
        ]
        body = freshness_markdown(report, acknowledged=set())
        self.assertTrue(body.startswith('<!-- actionable: 2 -->'))
        self.assertIn('| renamed | moved to https://github.com/z/c |', body)
        self.assertIn('| missing | HTTP 404 |', body)
        self.assertNotIn('ok-one', body)
        self.assertNotIn('[old]', body)
        self.assertTrue(freshness_markdown(report[:1], acknowledged=set()).startswith('<!-- actionable: 0 -->'))


if __name__ == '__main__':
    unittest.main()
