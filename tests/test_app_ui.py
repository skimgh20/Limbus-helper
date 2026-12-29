"""화면(tkinter) 안내 테스트. 디스플레이/tkinter가 없으면 건너뛴다."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import tkinter as tk
    from limbus_helper import app as app_module
    _UI_IMPORT_ERROR = None
except Exception as _exc:  # ImportError, OSError(libtk 없음) 등
    tk = None
    app_module = None
    _UI_IMPORT_ERROR = _exc

from limbus_helper import capture


class AppUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if app_module is None:
            raise unittest.SkipTest(f"tkinter 사용 불가: {_UI_IMPORT_ERROR}")
        cls.tmp = tempfile.TemporaryDirectory()
        cls._orig_settings_path = app_module.settings_path
        cls.settings_file = os.path.join(cls.tmp.name, "settings.json")
        app_module.settings_path = lambda: cls.settings_file
        try:
            cls.app = app_module.LimbusHelper()
        except tk.TclError:
            app_module.settings_path = cls._orig_settings_path
            raise unittest.SkipTest("디스플레이 없음")
        cls.app.update_idletasks()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "app"):
            cls.app.destroy()
        app_module.settings_path = cls._orig_settings_path
        cls.tmp.cleanup()

    def test_three_tabs(self):
        self.assertEqual(self.app.notebook.index("end"), 3)

    def test_capture_guidance_when_no_window(self):
        if capture.is_windows():
            self.skipTest("윈도우에서는 실제 창 상태에 따라 달라짐")
        self.app._capture()
        self.assertIn("윈도우", self.app.capture_status.cget("text"))

    def test_ocr_without_image_shows_guidance(self):
        self.app.capture_image = None
        self.app._run_ocr()
        self.assertIn("먼저 캡처", self.app.capture_status.cget("text"))

    def test_save_without_capture(self):
        self.app.capture_image = None
        self.app._save_capture()
        self.assertIn("저장할 캡처가 없어", self.app.capture_status.cget("text"))

    def test_deck_add_owned_and_craft_status(self):
        self.app.deck_keywords = {"화상"}
        self.app.keyword_vars["화상"].set(True)
        for name in ("재에서 재로", "먼지에서 먼지로", "요리 비법 전서"):
            self.app._add_owned(name)
        text = self.app.craft_text.get("1.0", "end")
        self.assertIn("지금 바로 만들 수 있는 합성 기프트", text)
        self.assertIn("진혼", text)
        self.app.owned.clear()
        self.app.refresh_deck()

    def test_manual_rank_gift_screen(self):
        self.app.deck_keywords = {"화상"}
        self.app.manual_var.set("불빛꽃 지옥나비의 꿈")
        self.app._manual_rank()
        self.assertIn("1순위", self.app.pick_label.cget("text"))

    def test_manual_rank_event_screen(self):
        self.app.deck_keywords = {"화상"}
        self.app.manual_var.set("손을 뻗는다. 등을 돌린다. 아지랑이 속으로 들어간다.")
        self.app._manual_rank()
        self.assertIn("아지랑이 속으로 들어간다", self.app.pick_label.cget("text"))

    def test_mini_mode_updates(self):
        self.app._enter_mini()
        self.app.manual_var.set("진혼")
        self.app._manual_rank()
        self.assertIn("진혼", self.app.mini_pick.cget("text"))
        self.app._exit_mini()

    def test_search_tab_finds(self):
        self.app.query_var.set("진혼")
        self.app.run_search()
        self.assertGreater(len(self.app.search_results), 0)
        self.assertIn("결과", self.app.search_count_label.cget("text"))
        detail = self.app.search_detail.get("1.0", "end")
        self.assertIn("진혼", detail)


if __name__ == "__main__":
    unittest.main()
