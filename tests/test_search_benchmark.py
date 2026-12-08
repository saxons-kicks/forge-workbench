import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from forge_workbench import semantic  # noqa: E402

BENCHMARK = json.loads((Path(__file__).with_name('search_benchmark.json')).read_text(encoding='utf-8'))
# Measured 0.81 in FTS mode on 2026-12-08 (0.89 in hybrid mode with sqlite-vec + fastembed).
FTS_FLOOR = 0.75


class SearchBenchmarkTest(unittest.TestCase):
    def test_fts_precision_at_k_on_labeled_reference_queries(self):
        k = BENCHMARK['k']
        fts_only = {'fts5': True, 'sqlite_vec': False, 'fastembed': False, 'hybrid_ready': False}
        hits, misses = 0, []
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.object(semantic, 'semantic_capabilities', return_value=fts_only):
            for index, case in enumerate(BENCHMARK['cases']):
                result = semantic.search_index(case['query'], home=Path(home), source='references',
                                               limit=k, reindex=index == 0)
                self.assertEqual(result['mode'], 'fts5')
                relevant = sum(bool(set(case['areas']) & set(row['tags'])) for row in result['results'])
                hits += relevant
                if relevant < 2:
                    misses.append(case['query'])
        precision = hits / (k * len(BENCHMARK['cases']))
        self.assertGreaterEqual(precision, FTS_FLOOR, f'precision@{k}={precision:.3f}; weak queries: {misses}')


if __name__ == '__main__':
    unittest.main()
