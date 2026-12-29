"""검색: 이름/효과/키워드 1초 검색·필터·상세 문구."""

import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from limbus_helper import search


class SearchTest(unittest.TestCase):
    def test_name_search_ranks_exact_first(self):
        results = search.search_all("진혼")
        self.assertGreaterEqual(len(results), 2)
        self.assertEqual(results[0]["name"], "진혼")
        kinds = [r["kind"] for r in results[:2]]
        self.assertIn(search.KIND_RECIPE, kinds)
        self.assertIn(search.KIND_GIFT, kinds)
        self.assertGreaterEqual(results[0]["score"], 100)

    def test_effect_text_search(self):
        results = search.search_all("화상 횟수가 6 증가")
        names = [r["name"] for r in results]
        self.assertIn("진혼", names)

    def test_keyword_filter(self):
        results = search.search_all("", kind=search.KIND_RECIPE, keyword="출혈", limit=100)
        self.assertTrue(results)
        self.assertTrue(all(r["obj"]["keyword"] == "출혈" for r in results))
        self.assertEqual(len(results), 9)

    def test_tier_filter(self):
        results = search.search_all("", kind=search.KIND_GIFT, tier="EX", limit=100)
        self.assertTrue(results)
        self.assertTrue(all(r["obj"]["tier"] == "EX" for r in results))

    def test_only_fusion_filter(self):
        results = search.search_all("", kind=search.KIND_GIFT, only_fusion=True, limit=400)
        self.assertGreaterEqual(len(results), 61)
        for r in results:
            self.assertIn(r["obj"]["recipe_flag"], ("합성으로 얻음", "합성 재료"))

    def test_event_search_by_choice_text(self):
        results = search.search_all("아지랑이 속으로", kind=search.KIND_EVENT)
        self.assertTrue(any(r["name"] == "홍염나방" for r in results))

    def test_event_search_by_reward_gift(self):
        results = search.search_all("불빛꽃", kind=search.KIND_EVENT)
        self.assertTrue(any(r["name"] == "홍염나방" for r in results))

    def test_detail_text_gift(self):
        results = search.search_all("진혼", kind=search.KIND_GIFT)
        lines = search.detail_text(results[0], deck_keywords={"화상"}, owned=set())
        text = "\n".join(lines)
        self.assertIn("[에깊] 진혼", text)
        self.assertIn("[효과]", text)
        self.assertIn("[합성으로 얻기]", text)
        self.assertIn("내 덱 키워드 '화상' 일치", text)

    def test_detail_text_recipe_lists_ingredients(self):
        results = search.search_all("진혼", kind=search.KIND_RECIPE)
        text = "\n".join(search.detail_text(results[0]))
        self.assertIn("재에서 재로", text)
        self.assertIn("요리 비법 전서", text)

    def test_detail_text_event(self):
        results = search.search_all("홍염나방", kind=search.KIND_EVENT)
        text = "\n".join(search.detail_text(results[0], deck_keywords={"화상"}, owned=set()))
        self.assertIn("★추천", text)
        self.assertIn("아지랑이 속으로 들어간다", text)

    def test_empty_query_lists_everything_within_limit(self):
        gifts = search.search_all("", kind=search.KIND_GIFT, limit=1000)
        self.assertEqual(len(gifts), 490)
        events = search.search_all("", kind=search.KIND_EVENT, limit=1000)
        self.assertEqual(len(events), 180)
        recipes = search.search_all("", kind=search.KIND_RECIPE, limit=1000)
        self.assertEqual(len(recipes), 61)

    def test_search_is_fast(self):
        start = time.perf_counter()
        search.search_all("화상")
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 1.0, f"검색이 {elapsed:.2f}초 걸림")

    def test_no_result(self):
        self.assertEqual(search.search_all("zzzz없는검색어zzzz"), [])


if __name__ == "__main__":
    unittest.main()
