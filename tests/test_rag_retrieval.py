"""
RAG 检索层单元测试（不依赖 MySQL / Milvus / 网络）

覆盖：
1. 语料完整性
2. 中英文分词
3. BM25 排序与城市过滤
4. RRF 融合
5. 评测指标

运行方式：
    cd SmartVoyage
    .venv\\Scripts\\python.exe -m unittest tests.test_rag_retrieval -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from domain.rag.metrics import mrr_at_k, ndcg_at_k, recall_at_k  # noqa: E402
from domain.rag.retrieval import (  # noqa: E402
    BM25Index,
    _row_from_group,
    _rrf_fuse,
    search_tour_groups,
    tokenize,
)
from domain.rag.tour_catalog import TOUR_GROUPS, tour_embedding_text  # noqa: E402


class TestTourCatalog(unittest.TestCase):
    def test_catalog_size_and_unique_ids(self):
        self.assertEqual(len(TOUR_GROUPS), 21)
        ids = [group["tour_id"] for group in TOUR_GROUPS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_embedding_text_contains_city_and_highlights(self):
        group = TOUR_GROUPS[0]
        text = tour_embedding_text(group)
        self.assertIn(group["city"], text)
        self.assertIn(group["highlights"], text)


class TestTokenizer(unittest.TestCase):
    def test_chinese_unigram_and_bigram(self):
        tokens = tokenize("亲子游")
        self.assertIn("亲", tokens)
        self.assertIn("亲子", tokens)
        self.assertIn("子游", tokens)

    def test_ascii_words_are_kept(self):
        tokens = tokenize("SUV 5天")
        self.assertIn("suv", tokens)
        self.assertIn("5", tokens)

    def test_empty_text(self):
        self.assertEqual(tokenize(""), [])


class TestBM25(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = BM25Index()

    def test_specific_poi_ranks_expected_tour_first(self):
        rows = self.index.search("想看兵马俑", limit=5)
        self.assertEqual(rows[0]["tour_id"], "XA001")

    def test_city_filter(self):
        rows = self.index.search("亲子游", city="北京", limit=10)
        self.assertTrue(rows)
        self.assertTrue(all(row["city"] == "北京" for row in rows))

    def test_no_match_returns_empty(self):
        rows = self.index.search("zzzzzz", limit=5)
        self.assertEqual(rows, [])

    def test_rows_contain_all_public_fields(self):
        row = self.index.search("兵马俑", limit=1)[0]
        for field in ("tour_name", "days", "price", "remaining_seats",
                      "departure_dates", "highlights", "score"):
            self.assertIn(field, row)


class TestRowNormalization(unittest.TestCase):
    def test_departure_dates_json_string_becomes_list(self):
        row = _row_from_group({
            "tour_id": "YN001",
            "departure_dates": '["2026-04-25", "2026-05-01"]',
        })
        self.assertEqual(row["departure_dates"], ["2026-04-25", "2026-05-01"])


class TestRRF(unittest.TestCase):
    def test_both_lists_are_considered(self):
        vector_rows = [{"tour_id": "YN001"}, {"tour_id": "YN002"}]
        bm25_rows = [{"tour_id": "YN002"}, {"tour_id": "YN001"}]
        fused = _rrf_fuse([(vector_rows, 1.0), (bm25_rows, 1.0)], limit=2)
        self.assertEqual([row["tour_id"] for row in fused], ["YN001", "YN002"])

    def test_document_in_single_list_is_kept(self):
        fused = _rrf_fuse(
            [([{"tour_id": "YN001"}], 1.0),
             ([{"tour_id": "YN002"}, {"tour_id": "YN001"}], 1.0)],
            limit=2,
        )
        self.assertEqual([row["tour_id"] for row in fused], ["YN001", "YN002"])


class TestMetrics(unittest.TestCase):
    def test_recall_at_k(self):
        self.assertEqual(recall_at_k(["A", "B"], {"A"}, k=5), 1.0)
        self.assertEqual(recall_at_k(["A", "B"], {"A", "C"}, k=5), 0.5)
        self.assertEqual(recall_at_k(["B"], {"A"}, k=5), 0.0)

    def test_mrr_at_k(self):
        self.assertEqual(mrr_at_k(["A"], {"A"}, k=10), 1.0)
        self.assertEqual(mrr_at_k(["B", "A"], {"A"}, k=10), 0.5)
        self.assertEqual(mrr_at_k(["B"], {"A"}, k=10), 0.0)

    def test_ndcg_at_k(self):
        self.assertAlmostEqual(ndcg_at_k(["A"], {"A"}, k=5), 1.0)
        self.assertAlmostEqual(
            ndcg_at_k(["B", "A"], {"A"}, k=5),
            1.0 / 1.584962500721156,
            places=6,
        )
        self.assertEqual(ndcg_at_k(["B"], {"A"}, k=5), 0.0)


class TestSearchEntry(unittest.TestCase):
    def test_unknown_mode_raises(self):
        with self.assertRaises(ValueError):
            search_tour_groups("兵马俑", mode="unknown")

    def test_zero_limit_returns_empty(self):
        self.assertEqual(search_tour_groups("兵马俑", mode="bm25", limit=0), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)