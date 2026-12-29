"""퍼지 매칭: OCR 오타 보정, 짧은 이름 경계, 이벤트 매칭."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from limbus_helper import data, matching


class NormalizeTest(unittest.TestCase):
    def test_strips_spaces_and_punct(self):
        self.assertEqual(matching.normalize(" 진혼 · IV "), "진혼iv")
        self.assertEqual(matching.normalize("지옥나비의 꿈!"), "지옥나비의꿈")

    def test_bigrams_and_similarity(self):
        self.assertEqual(matching.bigrams("진혼"), {"진혼"})
        self.assertAlmostEqual(
            matching.bigram_similarity(matching.bigrams("재에서재로"), matching.bigrams("재에서재로")), 1.0)
        self.assertGreater(
            matching.bigram_similarity(matching.bigrams("지옥나비의꿈"), matching.bigrams("지옥나비의꼼")),
            0.7)

    def test_edit_distance_limit(self):
        self.assertEqual(matching.edit_distance("진혼", "진혼"), 0)
        self.assertEqual(matching.edit_distance("지옥나비의꿈", "지옥나비의꼼"), 1)
        self.assertEqual(matching.edit_distance("가나다라마", "바사아자차카", limit=2), 3)


class FindNamesTest(unittest.TestCase):
    def test_exact_match_finds_name(self):
        hits = matching.find_names("진혼\n화상 IV티어\n적에게 화상 부여", data.GIFT_NAMES)
        names = [h["name"] for h in hits]
        self.assertIn("진혼", names)
        self.assertTrue(next(h for h in hits if h["name"] == "진혼")["exact"])

    def test_ocr_typo_is_corrected(self):
        # '지옥나비의 꿈' 에서 '꿈'이 '꼼'으로 잘못 읽힌 경우
        hits = matching.find_names("지옥나비의 꼼\n화상 II티어", data.GIFT_NAMES)
        self.assertEqual(hits[0]["name"], "지옥나비의 꿈")
        self.assertFalse(hits[0]["exact"])

    def test_long_name_with_one_char_typo(self):
        # '훔쳐온 불꽃' -> '훔쳐온 불꼿'
        hits = matching.find_names("훔쳐온 불꼿", data.GIFT_NAMES)
        self.assertTrue(any(h["name"] == "훔쳐온 불꽃" for h in hits))

    def test_short_name_needs_word_boundary(self):
        # '귀로'는 일반 단어이기도 하다 — 다른 글자에 붙은 경우는 매칭하지 않는다
        hits = matching.find_names("그는귀로듣는다", data.GIFT_NAMES)
        self.assertFalse(any(h["name"] == "귀로" for h in hits))
        hits2 = matching.find_names("귀로\n출혈 I티어", data.GIFT_NAMES)
        self.assertTrue(any(h["name"] == "귀로" for h in hits2))

    def test_empty_text_returns_empty(self):
        self.assertEqual(matching.find_names("", data.GIFT_NAMES), [])
        self.assertEqual(matching.find_names(None, data.GIFT_NAMES), [])

    def test_multiple_gifts_found_in_order(self):
        hits = matching.find_names(
            "손을 뻗는다\n지옥나비의 꿈\n등을 돌린다\n요리 비법 전서", data.GIFT_NAMES)
        names = [h["name"] for h in hits]
        self.assertIn("지옥나비의 꿈", names)
        self.assertIn("요리 비법 전서", names)
        self.assertLess(names.index("지옥나비의 꿈"), names.index("요리 비법 전서"))


class SegmentTest(unittest.TestCase):
    def test_separator_splits_into_three(self):
        text = f"왼쪽\n지옥나비의 꿈\n{matching.CHOICE_SEPARATOR}\n가운데\n진혼\n{matching.CHOICE_SEPARATOR}\n오른쪽\n불빛꽃"
        segs = matching.split_choice_segments(text)
        self.assertEqual(len(segs), 3)
        self.assertIn("지옥나비의 꿈", segs[0])
        self.assertIn("진혼", segs[1])
        self.assertIn("불빛꽃", segs[2])

    def test_blank_line_split(self):
        segs = matching.split_choice_segments("A\n\nB")
        self.assertEqual(segs, ["A", "B"])


class MatchEventTest(unittest.TestCase):
    def test_event_name_match(self):
        m = matching.match_event("홍염나방", data.EVENTS)
        self.assertIsNotNone(m)
        self.assertEqual(m["event"]["id"], "901001")
        self.assertTrue(m["name_hit"])

    def test_choice_titles_match_without_event_name(self):
        screen = ("아롱거리며 떠다니는 주홍빛 동그라미들이 보인다.\n"
                  "손을 뻗는다.\n등을 돌린다.\n아지랑이 속으로 들어간다.")
        m = matching.match_event(screen, data.EVENTS)
        self.assertIsNotNone(m)
        self.assertEqual(m["event"]["id"], "901001")
        self.assertTrue(m["name_hit"] or len(m["title_hits"]) >= 2)

    def test_gift_screen_is_not_an_event(self):
        text = "지옥나비의 꿈\n화상 II티어\n적에게 화상 위력 3 부여"
        m = matching.match_event(text, data.EVENTS)
        self.assertIsNone(m)

    def test_garbage_text_returns_none(self):
        self.assertIsNone(matching.match_event("asdf qwer 1234", data.EVENTS))
        self.assertIsNone(matching.match_event("", data.EVENTS))


if __name__ == "__main__":
    unittest.main()
