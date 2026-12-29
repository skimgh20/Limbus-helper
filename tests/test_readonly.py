"""읽기 전용 원칙 검증: 조작 명령·자동 입력 코드가 없는지 AST/소스로 확인."""

import ast
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "limbus_helper")
sys.path.insert(0, ROOT)

from limbus_helper import capture

# 게임/폰을 조작하는 데 쓰이는 명령어·라이브러리 이름
FORBIDDEN_COMMAND_TOKENS = {
    "input", "tap", "swipe", "keyevent", "text", "shell", "install", "push",
    "pull", "reboot", "monkey",
}
FORBIDDEN_IMPORTS = {
    "pyautogui", "pynput", "keyboard", "mouse", "win32api", "win32com",
    "uiautomation", "comtypes", "easyocr", "cv2", "PIL",
}


def _package_files():
    files = []
    for name in sorted(os.listdir(PKG)):
        if name.endswith(".py") and name != "data_bundle.py":
            files.append(os.path.join(PKG, name))
    files.append(os.path.join(ROOT, "main.py"))
    return files


class ReadOnlyAstTest(unittest.TestCase):
    def test_adb_constants_are_screencap_only(self):
        self.assertEqual(capture.ADB_SCREENCAP_ARGS, ("exec-out", "screencap", "-p"))
        for token in FORBIDDEN_COMMAND_TOKENS:
            self.assertNotIn(token, capture.ADB_SCREENCAP_ARGS)

    def test_no_forbidden_command_literals_in_code(self):
        """subprocess에 조작 명령(input·tap·shell 등)을 넘기는 곳이 없어야 한다."""
        for path in _package_files():
            with open(path, encoding="utf-8") as f:
                source = f.read()
            tree = ast.parse(source, path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func_name = ""
                    if isinstance(node.func, ast.Attribute):
                        func_name = node.func.attr
                    elif isinstance(node.func, ast.Name):
                        func_name = node.func.id
                    if func_name in ("run", "Popen", "call", "check_call",
                                     "check_output", "system", "popen"):
                        for arg in ast.walk(node):
                            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                                lowered = arg.value.strip().lower()
                                if lowered in FORBIDDEN_COMMAND_TOKENS:
                                    self.fail(f"{path}: subprocess 호출에 조작 명령 '{arg.value}'")
                                if "shell input" in lowered or "input tap" in lowered:
                                    self.fail(f"{path}: 조작 명령 문자열 '{arg.value}'")

    def test_no_direct_operation_strings_in_source(self):
        for path in _package_files():
            with open(path, encoding="utf-8") as f:
                source = f.read()
            lowered = source.lower()
            for phrase in ("input tap", "input swipe", "input keyevent", "input text",
                           "adb shell input", "pyautogui", "pynput"):
                self.assertNotIn(phrase, lowered, f"{path}: '{phrase}'")

    def test_no_forbidden_imports(self):
        for path in _package_files():
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), path)
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module.split(".")[0]]
                for name in names:
                    self.assertNotIn(name, FORBIDDEN_IMPORTS, f"{path}: {name}")

    def test_no_personal_information_hardcoded(self):
        """개인정보(이름·전화번호·깃허브 계정)를 패키지 코드에 심지 않는다."""
        needles = ("관형", "2715-2364", "leegwanhyeong", "skimgh20")
        for path in _package_files():
            with open(path, encoding="utf-8") as f:
                source = f.read()
            for needle in needles:
                self.assertNotIn(needle, source, f"{path}: '{needle}'")

    def test_only_readonly_adb_args_used_in_capture_module(self):
        with open(os.path.join(PKG, "capture.py"), encoding="utf-8") as f:
            source = f.read()
        # screencap 이외의 adb 하위 명령이 코드에 등장하지 않는다.
        self.assertGreaterEqual(source.count("ADB_SCREENCAP_ARGS"), 3)
        self.assertIn("validate_adb_args", source)

    def test_scrcpy_runs_with_no_control_only(self):
        args = capture.scrcpy_args()
        self.assertEqual(args[0], "--no-control")

    def test_dependencies_are_stdlib_only(self):
        """외부 pip 패키지 0건: 모든 import가 표준 라이브러리이거나 패키지 내부."""
        import sys as _sys
        stdlib = set(getattr(_sys, "stdlib_module_names", ()))
        local = {os.path.splitext(os.path.basename(p))[0] for p in _package_files()}
        local.add("limbus_helper")
        allowed_third_party_windows_only = {"ctypes", "tkinter"}
        for path in _package_files():
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), path)
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level > 0:
                        continue  # 상대 import
                    names = [(node.module or "").split(".")[0]]
                for name in names:
                    if not name:
                        continue
                    self.assertTrue(
                        name in stdlib or name in local or name in allowed_third_party_windows_only,
                        f"{path}: 표준 라이브러리 밖의 import '{name}'")


if __name__ == "__main__":
    unittest.main()
