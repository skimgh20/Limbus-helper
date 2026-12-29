"""데이터 검증: 스키마·중복·참조 무결성·번들 일치·폴백."""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from limbus_helper import data, data_bundle, validation


class DataPayloadTest(unittest.TestCase):
    def test_bundled_payload_is_valid(self):
        self.assertEqual(validation.validate_payload(data.GAME_DATA), [])

    def test_required_sections_present(self):
        for key in ("schema_version", "data_date", "collected_at", "sources",
                    "keywords", "sins", "gifts", "recipes", "events"):
            self.assertIn(key, data.GAME_DATA)
        self.assertEqual(data.DATA_DATE, "2026-12-24")
        self.assertEqual(data.COLLECTED_AT, "2026-12-29")

    def test_counts_match_collected_facts(self):
        # 2026-12-29 수집 기준 실제 개수
        self.assertEqual(len(data.GIFTS), 490)
        self.assertEqual(len(data.RECIPES), 61)
        self.assertEqual(len(data.EVENTS), 180)
        self.assertEqual(len(data.KEYWORDS), 10)
        self.assertEqual(len(data.SINS), 7)
        self.assertEqual(sum(len(e["choices"]) for e in data.EVENTS), 416)

    def test_keywords_are_the_ten_deck_keywords(self):
        self.assertEqual(data.KEYWORDS,
                         ["화상", "출혈", "진동", "파열", "침잠", "호흡", "충전",
                          "참격", "관통", "타격"])

    def test_gift_names_and_ids_unique(self):
        names = [g["name"] for g in data.GIFTS]
        ids = [g["id"] for g in data.GIFTS]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(ids), len(set(ids)))

    def test_all_gifts_have_effect_text(self):
        self.assertTrue(all(g["effect"].strip() for g in data.GIFTS))
        self.assertTrue(all(g["tier"] in validation.VALID_TIERS for g in data.GIFTS))

    def test_fusion_flags_match_recipe_counts(self):
        flagged = [g for g in data.GIFTS if g["recipe_flag"] == "합성으로 얻음"]
        materials = [g for g in data.GIFTS if g["recipe_flag"] == "합성 재료"]
        self.assertEqual(len(flagged), 61)
        self.assertEqual(len(materials), 136)

    def test_recipe_ingredients_exist_in_gifts(self):
        names = set(data.GIFT_NAMES)
        for recipe in data.RECIPES:
            for alt in recipe["alternatives"]:
                self.assertTrue(alt["ingredients"], recipe["result"])
                for ing in alt["ingredients"]:
                    self.assertIn(ing, names, f"{recipe['result']} ← {ing}")

    def test_special_miyoung_recipe_present(self):
        # 한끼 더: haneuk에만 있는 특수 혼합 레시피 '달의 기억'
        self.assertIn("달의 기억", {r["result"] for r in data.RECIPES})

    def test_limbustrack_60_recipes_all_present(self):
        # limbustrack 60개 결과 이름이 모두 레시피 목록에 있어야 한다.
        # .scrape/ 는 .gitignore 대상인 수집 캐시라 CI 체크아웃에는 없다 → 그때는 건너뛴다.
        path = os.path.join(ROOT, ".scrape", "raw", "fusion_list.json")
        if not os.path.exists(path):
            self.skipTest("수집 캐시 .scrape/raw/fusion_list.json 없음 (저장소에 커밋하지 않는 파일)")
        with open(path, encoding="utf-8") as f:
            fusion = json.load(f)
        results = {r["result"] for r in data.RECIPES}
        for item in fusion:
            self.assertIn(item["name"], results)
        self.assertIn("달의 기억", results)

    def test_miyoung_mix_recipe_has_pool(self):
        recipe = data.RECIPE_BY_RESULT["달의 기억"]
        mixes = [a for a in recipe["alternatives"] if a.get("mix")]
        self.assertEqual(len(mixes), 2)
        self.assertEqual(mixes[0]["choose"], 2)
        self.assertEqual(len(mixes[0]["ingredients"]), 7)
        self.assertEqual(mixes[1]["choose"], 3)
        self.assertEqual(len(mixes[1]["ingredients"]), 3)

    def test_material_of_is_reverse_index(self):
        self.assertIn("진혼", data.GIFT_BY_NAME["재에서 재로"]["material_of"])
        self.assertIn("진혼", data.GIFT_BY_NAME["요리 비법 전서"]["material_of"])

    def test_event_choices_have_rewards_referencing_gifts(self):
        with_rewards = 0
        with_judgment = 0
        for event in data.EVENTS:
            self.assertTrue(event["choices"], event["name"])
            for c in event["choices"]:
                self.assertTrue(c["title"].strip())
                for r in c["rewards"]:
                    self.assertIn(r["name"], data.GIFT_BY_NAME)
                if c["rewards"]:
                    with_rewards += 1
                if c["sins"] and "판정" in (c["headline"] or ""):
                    with_judgment += 1
        self.assertGreater(with_rewards, 200)
        self.assertGreater(with_judgment, 100)

    def test_validation_catches_broken_data(self):
        broken = json.loads(json.dumps(data.GAME_DATA))
        broken["gifts"][1]["name"] = broken["gifts"][0]["name"]
        self.assertTrue(any("중복" in e for e in validation.validate_payload(broken)))

        broken = json.loads(json.dumps(data.GAME_DATA))
        broken["recipes"][0]["alternatives"][0]["ingredients"].append("없는 에깊")
        self.assertTrue(any("없는 에깊" in e for e in validation.validate_payload(broken)))

        broken = json.loads(json.dumps(data.GAME_DATA))
        broken["gifts"][0]["tier"] = "VII"
        self.assertTrue(validation.validate_payload(broken))

        broken = json.loads(json.dumps(data.GAME_DATA))
        broken["events"][0]["choices"][0]["rewards"].append(
            {"id": "x", "name": "없는 보상"})
        self.assertTrue(validation.validate_payload(broken))

        broken = json.loads(json.dumps(data.GAME_DATA))
        del broken["events"]
        self.assertTrue(validation.validate_payload(broken))

    def test_bundle_matches_json_file(self):
        with open(data.BUNDLED_DATA_PATH, encoding="utf-8") as f:
            on_disk = json.load(f)
        self.assertEqual(json.loads(data_bundle.DATA_JSON), on_disk)


class LoadPayloadFallbackTest(unittest.TestCase):
    def test_missing_json_falls_back_to_bundle(self):
        missing = os.path.join(tempfile.gettempdir(), "limbus-no-such-file.json")
        with mock.patch.object(data, "resolve_data_path", return_value=missing):
            payload = data.load_payload()
        self.assertEqual(payload["stats"]["gifts_total"], 490)

    def test_explicit_path_raises_on_missing(self):
        missing = os.path.join(tempfile.gettempdir(), "limbus-no-such-file.json")
        with self.assertRaises(OSError):
            data.load_payload(missing)

    def test_invalid_schema_falls_back(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as f:
            json.dump({"gifts": []}, f)
            path = f.name
        try:
            with mock.patch.object(data, "resolve_data_path", return_value=path):
                payload = data.load_payload()
            self.assertEqual(len(payload["gifts"]), 490)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
