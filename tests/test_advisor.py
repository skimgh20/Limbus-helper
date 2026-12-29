"""판단 로직: 키워드 우선, 합성 재료 배지, 합성 현황 계산, 이벤트 추천."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from limbus_helper import advisor, data, matching


class CraftStatusTest(unittest.TestCase):
    def test_can_make_now(self):
        owned = {"재에서 재로", "먼지에서 먼지로", "요리 비법 전서"}
        status = advisor.craft_status(owned)
        results = [e["result"] for e in status["can_make"]]
        self.assertIn("진혼", results)
        entry = next(e for e in status["can_make"] if e["result"] == "진혼")
        self.assertEqual(entry["tier"], "IV")
        self.assertEqual(entry["keyword"], "화상")
        self.assertFalse(entry["result_owned"])

    def test_one_left_lists_missing_ingredient(self):
        owned = {"재에서 재로", "먼지에서 먼지로"}
        status = advisor.craft_status(owned)
        entry = next(e for e in status["one_left"] if e["result"] == "진혼")
        self.assertEqual(entry["missing"], ["요리 비법 전서"])

    def test_owned_result_is_marked(self):
        owned = {"재에서 재로", "먼지에서 먼지로", "요리 비법 전서", "진혼"}
        status = advisor.craft_status(owned)
        entry = next(e for e in status["can_make"] if e["result"] == "진혼")
        self.assertTrue(entry["result_owned"])

    def test_mix_recipe_counts_owned_pool(self):
        pool = data.RECIPE_BY_RESULT["달의 기억"]["alternatives"][0]["ingredients"]
        self.assertEqual(len(pool), 7)
        # 1개만 있으면 '1개 남음' (2개 중 1개 보유)
        status = advisor.craft_status({pool[0]})
        entry = next(e for e in status["one_left"] if e["result"] == "달의 기억")
        self.assertEqual(entry["remaining_needed"], 1)
        # 2개 가지면 완성
        status2 = advisor.craft_status({pool[0], pool[1]})
        self.assertIn("달의 기억", [e["result"] for e in status2["can_make"]])

    def test_empty_owned_makes_nothing(self):
        status = advisor.craft_status(set())
        self.assertEqual(status["can_make"], [])
        self.assertEqual(status["one_left"], [])

    def test_craftable_with_candidate(self):
        owned = {"재에서 재로", "먼지에서 먼지로"}
        self.assertEqual(advisor.craftable_with("요리 비법 전서", owned)[0]["result"], "진혼")
        # 이미 보유 중인 후보는 새로 완성되지 않는다
        self.assertEqual(advisor.craftable_with("요리 비법 전서", owned | {"요리 비법 전서"}), [])

    def test_one_left_with_candidate(self):
        owned = {"재에서 재로"}
        out = advisor.one_left_with("먼지에서 먼지로", owned)
        self.assertIn("진혼", [e["result"] for e in out])


class GiftUtilityTest(unittest.TestCase):
    def test_keyword_match_is_top_priority(self):
        # 키워드 일치(II)가 키워드 불일치(IV)보다 우선
        matched = advisor.gift_utility("불빛꽃", deck_keywords={"화상"}, owned={"진혼"})
        unmatched = advisor.gift_utility("진혼", deck_keywords={"출혈"}, owned={"진혼"})
        self.assertIn(advisor.BADGE_KEYWORD, matched["badges"])
        self.assertGreater(matched["score"], unmatched["score"])

    def test_fusion_complete_badge_and_score(self):
        owned = {"재에서 재로", "먼지에서 먼지로"}
        util = advisor.gift_utility("요리 비법 전서", deck_keywords={"화상"}, owned=owned)
        self.assertEqual(util["badges"][0], advisor.BADGE_FUSION_COMPLETE)
        self.assertTrue(any("진혼" in r for r in util["reasons"]))
        # 키워드 +100 + III 24 + 완성 80 + IV 보너스 30 = 234
        self.assertEqual(util["score"], 234.0)

    def test_one_left_badge(self):
        owned = {"재에서 재로"}
        util = advisor.gift_utility("먼지에서 먼지로", deck_keywords={"화상"}, owned=owned)
        self.assertIn(advisor.BADGE_FUSION_ONE_LEFT, util["badges"])

    def test_plain_material_badge(self):
        util = advisor.gift_utility("재에서 재로", deck_keywords={"화상"}, owned=set())
        self.assertIn(advisor.BADGE_FUSION_MATERIAL, util["badges"])

    def test_already_owned_penalty(self):
        fresh = advisor.gift_utility("불빛꽃", deck_keywords={"화상"}, owned=set())
        own = advisor.gift_utility("불빛꽃", deck_keywords={"화상"}, owned={"불빛꽃"})
        self.assertEqual(fresh["score"] - own["score"], 45.0)
        self.assertTrue(any("이미 보유" in r for r in own["reasons"]))

    def test_universal_gift_gets_small_bonus(self):
        util = advisor.gift_utility("달의 기억", deck_keywords={"화상"}, owned=set())
        self.assertEqual(util["keyword"], "범용")
        self.assertGreaterEqual(util["score"], advisor.UNIVERSAL_SCORE)

    def test_unknown_gift(self):
        util = advisor.gift_utility("존재하지 않는 에깊", deck_keywords={"화상"})
        self.assertFalse(util["known"])
        self.assertEqual(util["score"], 0.0)

    def test_tier_order(self):
        # 같은 키워드·합성 재료 없음 기준으로 티어만 다를 때
        tiers = {}
        for tier in ("I", "II", "III", "IV", "V"):
            matches = [g for g in data.GIFTS
                       if g["tier"] == tier and g["keyword"] == "출혈"
                       and not g.get("material_of") and not g.get("is_fusion_result")]
            if not matches:
                continue
            tiers[tier] = advisor.gift_utility(matches[0]["name"],
                                               deck_keywords=set(), owned=set())["score"]
        self.assertGreaterEqual(len(tiers), 4)
        ordered = [tiers[t] for t in ("I", "II", "III", "IV", "V") if t in tiers]
        for a, b in zip(ordered, ordered[1:]):
            self.assertLess(a, b)


class AdviseGiftsTest(unittest.TestCase):
    def test_three_slot_pick_with_fusion_material(self):
        text = "\n".join([
            "불빛꽃\n화상 III",
            matching.CHOICE_SEPARATOR,
            "지옥나비의 꿈\n화상 II",
            matching.CHOICE_SEPARATOR,
            "요리 비법 전서\n화상 III\n합성 재료",
        ])
        res = advisor.advise_gifts(text, deck_keywords={"화상"},
                                   owned={"재에서 재로", "먼지에서 먼지로"})
        self.assertEqual(res["kind"], "gift")
        self.assertEqual(res["pick"]["name"], "요리 비법 전서")
        self.assertEqual(res["pick"]["slot"], "오른쪽")
        self.assertIn(advisor.BADGE_FUSION_COMPLETE, res["pick"]["badges"])
        self.assertIn("1순위: 오른쪽", res["headline"])
        self.assertIn("진혼", res["summary"])

    def test_unmatched_slots_are_unknown(self):
        text = ("알 수 없는 글자\n" + matching.CHOICE_SEPARATOR
                + "\n진혼\n" + matching.CHOICE_SEPARATOR + "\n???")
        res = advisor.advise_gifts(text, deck_keywords={"화상"}, owned=set())
        self.assertEqual(res["pick"]["name"], "진혼")
        unknowns = [c for c in res["choices"] if not c.get("known")]
        self.assertEqual(len(unknowns), 2)

    def test_no_gift_found_returns_none_pick(self):
        res = advisor.advise_gifts("그냥 아무 글자", deck_keywords={"화상"})
        self.assertIsNone(res["pick"])
        self.assertEqual(res["headline"], "1순위 판정 불가 (미확인)")

    def test_tie_returns_no_pick(self):
        candidates = [g for g in data.GIFTS
                      if g["keyword"] == "화상" and g["tier"] == "II"
                      and not g.get("material_of") and not g.get("is_fusion_result")]
        self.assertGreaterEqual(len(candidates), 2)
        a, b = candidates[0]["name"], candidates[1]["name"]
        text = f"{a}\n{matching.CHOICE_SEPARATOR}\n{b}"
        res = advisor.advise_gifts(text, deck_keywords={"화상"}, owned=set())
        self.assertIsNone(res["pick"])
        self.assertIn("점수가 같아", res["note"])

    def test_ocr_typo_in_slot(self):
        text = f"지옥나비의 꼼\n{matching.CHOICE_SEPARATOR}\n불빛꽃"
        res = advisor.advise_gifts(text, deck_keywords={"화상"}, owned=set())
        self.assertEqual(res["pick"]["name"], "불빛꽃")  # III > II
        fuzzy = next(c for c in res["choices"] if c["name"] == "지옥나비의 꿈")
        self.assertFalse(fuzzy["exact"])
        self.assertTrue(any("오인식" in r for r in fuzzy["reasons"]))


class EventAdviceTest(unittest.TestCase):
    def test_event_choice_ranking(self):
        event = data.EVENT_BY_ID["901001"]  # 홍염나방
        res = advisor.advise_event(event, deck_keywords={"화상"}, owned=set())
        self.assertEqual(res["kind"], "event")
        self.assertEqual(res["pick"]["n"], 3)
        self.assertIn("전투 승리 필요", " ".join(res["pick"]["reasons"]))
        noop = next(c for c in res["choices"] if c["n"] == 2)
        self.assertEqual(noop["score"], 0.0)
        self.assertIn("효과 없음", " ".join(noop["reasons"]))

    def test_combat_penalty_only_on_real_battle(self):
        # 1번 선택지는 '전투 시작 시 버프' 문구가 있지만 전투가 아니다
        event = data.EVENT_BY_ID["901001"]
        res = advisor.advise_event(event, deck_keywords={"화상"}, owned=set())
        choice1 = next(c for c in res["choices"] if c["n"] == 1)
        self.assertFalse(any("전투 승리 필요" in r for r in choice1["reasons"]))

    def test_unmatched_deck_prefers_higher_tier_reward(self):
        event = data.EVENT_BY_ID["901001"]
        res = advisor.advise_event(event, deck_keywords={"출혈"}, owned=set())
        # 화상 키워드 불일치라도 III티어 2종 보상(3번)이 II티어 1종(1번)보다 앞
        self.assertEqual(res["pick"]["n"], 3)

    def test_judgment_sins_shown(self):
        event = data.EVENT_BY_ID["901013"]  # 누구도울지않도록
        res = advisor.advise_event(event, deck_keywords={"호흡"}, owned=set())
        choice2 = next(c for c in res["choices"] if c["n"] == 2)
        self.assertEqual(choice2["sins"], ["나태", "분노"])
        self.assertTrue(any("판정" in r for r in choice2["reasons"]))

    def test_advise_detects_event_from_screen_text(self):
        screen = ("아롱거리며 떠다니는 주홍빛 동그라미들이 보인다.\n"
                  "손을 뻗는다.\n등을 돌린다.\n아지랑이 속으로 들어간다.")
        res = advisor.advise(screen, deck_keywords={"화상"}, owned=set())
        self.assertEqual(res["kind"], "event")
        self.assertEqual(res["event"], "홍염나방")
        self.assertEqual(res["pick"]["n"], 3)

    def test_advise_detects_gift_screen(self):
        text = f"불빛꽃\n{matching.CHOICE_SEPARATOR}\n진혼"
        res = advisor.advise(text, deck_keywords={"화상"}, owned=set())
        self.assertEqual(res["kind"], "gift")
        self.assertEqual(res["pick"]["name"], "진혼")

    def test_advise_unknown_text(self):
        res = advisor.advise("아무것도 아닌 글자 123", deck_keywords={"화상"})
        self.assertEqual(res["kind"], "unknown")
        self.assertIsNone(res["pick"])

    def test_advise_empty(self):
        res = advisor.advise("   ")
        self.assertEqual(res["kind"], "none")

    def test_event_overview_text_has_numbers(self):
        lines = advisor.event_overview_text(data.EVENT_BY_ID["901001"], {"화상"}, set())
        joined = "\n".join(lines)
        self.assertIn("홍염나방", joined)
        self.assertIn("3. 아지랑이 속으로 들어간다.", joined)
        self.assertIn("★추천", joined)


if __name__ == "__main__":
    unittest.main()
