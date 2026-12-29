"""캡처: 스팀 게임 창(scrcpy 아님) 선택, scrcpy 미러링 창 선택, ADB 모킹, 읽기 전용."""

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from limbus_helper import capture, imaging


def png_of(w=4, h=3):
    rgb = bytes((i * 17) % 256 for i in range(w * h * 3))
    return imaging.PixelImage(w, h, rgb).to_png()


def fake_image(w=4, h=3):
    return imaging.PixelImage(w, h, bytes([1, 2, 3] * (w * h)))


class WindowPickTest(unittest.TestCase):
    def test_steam_game_window(self):
        windows = [
            (1, "LimbusCompany", "UnityWndClass", 1920, 1080, False),
            (2, "scrcpy - 림버스 미러링", "SDL_app", 400, 800, False),
            (3, "Chrome", "Chrome_WidgetWin_1", 1200, 900, False),
        ]
        info = capture.pick_target_window_info(windows, capture.TARGET_STEAM)
        self.assertEqual(info["hwnd"], 1)
        self.assertEqual(info["width"] if "width" in info else 1920, 1920)

    def test_scrcpy_window_used_for_phone_target(self):
        windows = [
            (1, "LimbusCompany", "UnityWndClass", 1920, 1080, False),
            (2, "SM-S942N", "SDL_app", 400, 800, False),
        ]
        info = capture.pick_target_window_info(windows, capture.TARGET_SCRCPY)
        self.assertEqual(info["hwnd"], 2)

    def test_steam_title_variants(self):
        for title in ("Limbus Company", "림버스 컴퍼니", "LimbusCompany"):
            self.assertTrue(capture.is_game_title(title), title)
        for title in ("Google Chrome", "메모장", "scrcpy - 림버스 미러링"):
            self.assertFalse(capture.is_game_title(title), title)

    def test_browser_tab_titled_limbus_is_ignored(self):
        windows = [
            (9, "Limbus Company 위키 - Chrome", "Chrome_WidgetWin_1", 1200, 900, False),
        ]
        self.assertIsNone(capture.pick_game_window_info(windows))

    def test_iconic_preferred_last(self):
        windows = [
            (1, "LimbusCompany", "UnityWndClass", 1920, 1080, True),
            (2, "LimbusCompany", "UnityWndClass", 800, 450, False),
        ]
        info = capture.pick_game_window_info(windows)
        self.assertEqual(info["hwnd"], 2)
        self.assertFalse(info["iconic"])

    def test_mirror_window_excludes_console(self):
        windows = [(1, "scrcpy", "ConsoleWindowClass", 80, 30, False)]
        self.assertIsNone(capture.pick_mirror_window_info(windows))

    def test_no_window_returns_none(self):
        self.assertIsNone(capture.pick_game_window_info([]))
        self.assertIsNone(capture.pick_mirror_window_info([(1, "메모장", "Notepad", 100, 100, False)]))


class CaptureTargetTest(unittest.TestCase):
    def test_full_target(self):
        img = fake_image()
        out, label = capture.capture_target(
            capture.TARGET_FULL, full_capture=lambda: img)
        self.assertIs(out, img)
        self.assertEqual(label, "전체 화면")

    def test_steam_target_uses_game_capture(self):
        img = fake_image()
        out, label = capture.capture_target(
            capture.TARGET_STEAM, game_capture=lambda: img)
        self.assertIs(out, img)
        self.assertEqual(label, "스팀 게임 창")

    def test_steam_target_propagates_error(self):
        def boom():
            raise capture.CaptureError("스팀 PC 게임 창을 못 찾았어.")
        with self.assertRaises(capture.CaptureError):
            capture.capture_target(capture.TARGET_STEAM, game_capture=boom)

    def test_scrcpy_target_uses_mirror_smart(self):
        img = fake_image()
        out, label = capture.capture_target(
            capture.TARGET_SCRCPY, windows=[(1, "scrcpy - 림버스 미러링", "SDL_app", 400, 800, False)],
            mirror_capture=lambda: img)
        self.assertIs(out, img)
        self.assertEqual(label, "미러링 창")


class AdbTest(unittest.TestCase):
    def setUp(self):
        fd, self.adb = tempfile.mkstemp(suffix="adb")
        os.close(fd)

    def tearDown(self):
        os.unlink(self.adb)

    def test_validate_adb_args_only_allows_screencap(self):
        self.assertEqual(capture.validate_adb_args(("exec-out", "screencap", "-p")),
                         ("exec-out", "screencap", "-p"))
        for bad in (("shell", "input", "tap", "1", "2"),
                    ("shell", "input", "keyevent", "3"),
                    ("shell", "input", "text", "hello"),
                    ("shell", "screencap", "-p"),
                    ("exec-out", "screencap"),
                    ("devices",)):
            with self.assertRaises(ValueError, msg=str(bad)):
                capture.validate_adb_args(bad)

    def test_build_adb_command(self):
        cmd = capture.build_adb_command(self.adb)
        self.assertEqual(cmd, [self.adb, "exec-out", "screencap", "-p"])

    def test_capture_via_adb_success(self):
        fake = mock.Mock(returncode=0, stdout=png_of(5, 4), stderr=b"")
        with mock.patch.object(subprocess, "run", return_value=fake) as run:
            img = capture.capture_via_adb(self.adb)
        self.assertEqual((img.width, img.height), (5, 4))
        called = run.call_args[0][0]
        self.assertEqual(called[1:], ["exec-out", "screencap", "-p"])

    def test_capture_via_adb_rejects_control_args_before_running(self):
        with mock.patch.object(subprocess, "run") as run:
            with self.assertRaises(capture.CaptureError):
                capture.capture_via_adb(self.adb, args=("shell", "input", "tap", "1", "1"))
        run.assert_not_called()

    def test_capture_via_adb_missing_file(self):
        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_via_adb("/no/such/adb")
        self.assertIn("ADB를 못 찾았어", str(ctx.exception))

    def test_capture_via_adb_not_png(self):
        fake = mock.Mock(returncode=0, stdout=b"garbage", stderr=b"")
        with mock.patch.object(subprocess, "run", return_value=fake):
            with self.assertRaises(capture.CaptureError):
                capture.capture_via_adb(self.adb)

    def test_capture_via_adb_error_messages(self):
        cases = {
            b"error: no devices/emulators found": "기기가 없어",
            b"error: device unauthorized": "USB 디버깅 허용",
            b"error: device offline": "offline",
            b"error: more than one device/emulator": "여러 대",
        }
        for stderr, expect in cases.items():
            fake = mock.Mock(returncode=1, stdout=b"", stderr=stderr)
            with mock.patch.object(subprocess, "run", return_value=fake):
                with self.assertRaises(capture.CaptureError) as ctx:
                    capture.capture_via_adb(self.adb)
            self.assertIn(expect, str(ctx.exception))

    def test_capture_via_adb_timeout(self):
        with mock.patch.object(subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("adb", 6)):
            with self.assertRaises(capture.CaptureError) as ctx:
                capture.capture_via_adb(self.adb)
        self.assertIn("초 안에 끝나지 않았어", str(ctx.exception))


class MirrorSmartTest(unittest.TestCase):
    def test_iconic_uses_adb_first(self):
        img = fake_image(2, 2)
        windows = [(1, "SM-S942N", "SDL_app", 400, 800, True)]
        out, label = capture.capture_mirror_smart(
            windows=windows, allow_adb=True,
            window_capture=lambda: (_ for _ in ()).throw(AssertionError("창 캡처하면 안 됨")),
            adb_capture=lambda path: img,
            find_adb=lambda path: "/adb")
        self.assertIs(out, img)
        self.assertIn("ADB", label)

    def test_iconic_without_adb_gives_guidance(self):
        windows = [(1, "SM-S942N", "SDL_app", 400, 800, True)]
        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_mirror_smart(windows=windows, allow_adb=True,
                                         adb_capture=lambda p: fake_image(),
                                         find_adb=lambda p: "")
        self.assertIn("최소화", str(ctx.exception))

    def test_window_capture_failure_falls_back_to_adb(self):
        img = fake_image(2, 2)
        windows = [(1, "scrcpy - 림버스 미러링", "SDL_app", 400, 800, False)]

        def fail():
            raise capture.CaptureError("창 캡처 실패")

        out, label = capture.capture_mirror_smart(
            windows=windows, allow_adb=True, window_capture=fail,
            adb_capture=lambda p: img, find_adb=lambda p: "/adb")
        self.assertIs(out, img)
        self.assertIn("ADB", label)

    def test_adb_disabled_keeps_window_only(self):
        img = fake_image(2, 2)
        windows = [(1, "SM-S942N", "SDL_app", 400, 800, True)]
        # ADB가 꺼져 있으면 최소화(iconic) 창이라도 ADB로 넘어가지 않는다.
        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_mirror_smart(
                windows=windows, allow_adb=False,
                window_capture=lambda: (_ for _ in ()).throw(
                    capture.CaptureError("창이 최소화돼 있어.")),
                adb_capture=lambda p: img, find_adb=lambda p: "/adb")
        self.assertIn("최소화", str(ctx.exception))

    def test_no_fallback_when_both_fail(self):
        windows = [(1, "scrcpy - 림버스 미러링", "SDL_app", 400, 800, False)]

        def fail():
            raise capture.CaptureError("창 캡처 실패")

        def adb_fail(path):
            raise capture.CaptureError("ADB 실패")

        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_mirror_smart(windows=windows, allow_adb=True,
                                         window_capture=fail, adb_capture=adb_fail,
                                         find_adb=lambda p: "/adb")
        self.assertIn("ADB", str(ctx.exception))


class ScrcpyPathTest(unittest.TestCase):
    def test_only_scrcpy_exe_allowed(self):
        tmp = tempfile.TemporaryDirectory()
        safe = os.path.join(tmp.name, "scrcpy.exe")
        other = os.path.join(tmp.name, "notepad.exe")
        for p in (safe, other):
            with open(p, "wb") as f:
                f.write(b"x")
        try:
            self.assertTrue(capture.is_scrcpy_path(safe))
            self.assertFalse(capture.is_scrcpy_path(other))
            self.assertFalse(capture.is_scrcpy_path(""))
        finally:
            tmp.cleanup()

    def test_scrcpy_args_readonly(self):
        args = capture.scrcpy_args()
        self.assertIn("--no-control", args)
        self.assertEqual(args[args.index("--window-title") + 1],
                         capture.MIRROR_WINDOW_TITLE)


if __name__ == "__main__":
    unittest.main()
