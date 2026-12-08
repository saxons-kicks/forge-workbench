import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from forge_workbench import semantic  # noqa: E402


class FtsQueryTest(unittest.TestCase):
    def test_stopwords_are_dropped_unless_nothing_else_remains(self):
        self.assertEqual(semantic._fts_tokens('detect scene cuts in a video'), ['detect', 'scene', 'cuts', 'video'])
        self.assertEqual(semantic._fts_tokens('ferramentas para o meu jogo'), ['ferramentas', 'jogo'])
        self.assertEqual(semantic._fts_tokens('to be or'), ['to', 'be', 'or'])

    def test_only_the_last_term_is_a_prefix(self):
        self.assertEqual(semantic._fts_query('web app icons'), '"web" AND "app" AND "icons"*')
        self.assertEqual(semantic._fts_query('web app', operator='OR'), '"web" OR "app"*')
        self.assertEqual(semantic._fts_query('   '), '')


class EmbedQueryTest(unittest.TestCase):
    class _Model:
        def __init__(self, name):
            self.model_name = name
            self.seen = []

        def embed(self, texts):
            self.seen.extend(texts)
            return iter([[0.0, 1.0]])

    def test_bge_models_get_the_query_instruction(self):
        model = self._Model('BAAI/bge-small-en-v1.5')
        self.assertEqual(semantic._embed_query(model, 'scene cuts'), [0.0, 1.0])
        self.assertEqual(model.seen, [semantic._BGE_QUERY_INSTRUCTION + 'scene cuts'])

    def test_other_models_embed_the_raw_query(self):
        model = self._Model('sentence-transformers/all-MiniLM-L6-v2')
        semantic._embed_query(model, 'scene cuts')
        self.assertEqual(model.seen, ['scene cuts'])


if __name__ == '__main__':
    unittest.main()
