"""설정 저장: 원자적 저장, 백업 복구, 설정 정리, 창 크기 검사."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from limbus_helper import data, storage


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "settings.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_and_load(self):
        storage.save_json(self.path, {"owned_gifts": ["진혼"], "deck_keywords": ["화상"]})
        loaded = storage.load_json(self.path, {})
        self.assertEqual(loaded["owned_gifts"], ["진혼"])

    def test_backup_created_and_used_when_main_broken(self):
        storage.save_json(self.path, {"a": 1})
        storage.save_json(self.path, {"a": 2})
        self.assertTrue(os.path.isfile(self.path + ".bak"))
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{broken json")
        loaded = storage.load_json(self.path, {})
        self.assertEqual(loaded, {"a": 1})

    def test_default_when_missing(self):
        self.assertEqual(storage.load_json(self.path, {"x": 1}), {"x": 1})

    def test_normalize_settings_filters_unknown(self):
        raw = {
            "deck_keywords": ["화상", "화상", "없는키워드", 3],
            "owned_gifts": ["진혼", "없는에깊", "진혼", None],
            "target": "weird",
            "adb_capture": False,
            "split_three": "no",
            "geometry": "100x100",
            "tab": "x",
        }
        out = storage.normalize_settings(raw, set(data.KEYWORDS), set(data.GIFT_NAMES))
        self.assertEqual(out["deck_keywords"], ["화상"])
        self.assertEqual(out["owned_gifts"], ["진혼"])
        self.assertEqual(out["target"], "steam")
        self.assertFalse(out["adb_capture"])
        self.assertTrue(out["split_three"])  # False가 아니면 기본 True
        self.assertEqual(out["geometry"], storage.DEFAULT_GEOMETRY)
        self.assertEqual(out["tab"], 0)

    def test_defaults(self):
        out = storage.normalize_settings({}, set(data.KEYWORDS), set(data.GIFT_NAMES))
        self.assertTrue(out["adb_capture"])
        self.assertTrue(out["split_three"])
        self.assertTrue(out["topmost"])
        self.assertEqual(out["target"], "steam")

    def test_geometry_validation(self):
        self.assertEqual(storage.sanitize_geometry("800x900+10+10"), "800x900+10+10")
        self.assertEqual(storage.sanitize_geometry("300x200"), storage.DEFAULT_GEOMETRY)
        self.assertEqual(storage.sanitize_geometry("bad"), storage.DEFAULT_GEOMETRY)
        self.assertEqual(storage.sanitize_geometry(None), storage.DEFAULT_GEOMETRY)

    def test_mini_mode_geometry_not_saved(self):
        self.assertEqual(
            storage.geometry_for_save("440x160", mini_mode=True, normal_geometry="700x800"),
            "700x800")
        self.assertEqual(
            storage.geometry_for_save("700x800", mini_mode=False), "700x800")

    def test_normalize_name_list(self):
        self.assertEqual(storage.normalize_name_list(["a", "a", "", 1, "b"]), ["a", "b"])
        self.assertEqual(storage.normalize_name_list("not a list"), [])


if __name__ == "__main__":
    unittest.main()
