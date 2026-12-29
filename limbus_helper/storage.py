"""설정·보유 목록 저장. 임시 파일에 쓴 뒤 교체하고 백업을 남긴다.

저장 중 프로그램이 죽어도 기존 파일이 깨지지 않고,
본 파일이 깨져 있으면 백업에서 복구한다.
"""

import json
import os
import re

MAX_SETTINGS_BYTES = 4 * 1024 * 1024


def save_json(path, obj):
    """원자적 저장 + .bak 백업. 성공하면 True."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    if os.path.exists(path):
        bak_tmp = path + ".bak.tmp"
        try:
            with open(path, "rb") as src:
                old = src.read(MAX_SETTINGS_BYTES + 1)
            # 깨진 본 파일로 멀쩡한 .bak를 덮지 않는다.
            try:
                parsed_old = json.loads(old.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                parsed_old = None
            if not isinstance(parsed_old, dict) or len(old) > MAX_SETTINGS_BYTES:
                raise ValueError("기존 파일이 깨져 있어 백업을 유지한다")
            with open(bak_tmp, "wb") as dst:
                dst.write(old)
                dst.flush()
                os.fsync(dst.fileno())
            os.replace(bak_tmp, path + ".bak")
        except (OSError, ValueError):
            try:
                os.unlink(bak_tmp)
            except OSError:
                pass
    try:
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True


def load_json(path, default):
    """본 파일 -> 백업 -> 기본값 순으로 읽는다."""
    for candidate in (path, path + ".bak"):
        try:
            with open(candidate, "rb") as f:
                raw = f.read(MAX_SETTINGS_BYTES + 1)
            if len(raw) > MAX_SETTINGS_BYTES:
                continue
            value = json.loads(raw.decode("utf-8"))
            if isinstance(value, dict):
                return value
        except (OSError, ValueError):
            continue
    return dict(default)


def normalize_name_list(values, valid=None, limit=500):
    """저장된 이름 목록 정리: 문자열만, 중복·빈 값 제거, valid가 있으면 그 안의 것만."""
    out, seen = [], set()
    if not isinstance(values, (list, tuple, set)):
        return out
    for value in values:
        if not isinstance(value, str):
            continue
        name = value.strip()
        if not name or name in seen:
            continue
        if valid is not None and name not in valid:
            continue
        seen.add(name)
        out.append(name)
        if len(out) >= limit:
            break
    return out


def normalize_settings(raw, valid_keywords=None, valid_gifts=None):
    """설정 dict를 앱이 기대하는 모양으로 정리한다."""
    raw = raw if isinstance(raw, dict) else {}
    keywords = normalize_name_list(raw.get("deck_keywords"), valid_keywords)
    owned = normalize_name_list(raw.get("owned_gifts"), valid_gifts)
    target = raw.get("target")
    if target not in ("steam", "scrcpy", "full"):
        target = "steam"
    return {
        "deck_keywords": keywords,
        "owned_gifts": owned,
        "target": target,
        "adb_capture": raw.get("adb_capture") is not False,
        "split_three": raw.get("split_three") is not False,
        "topmost": raw.get("topmost") is not False,
        "scrcpy_path": raw.get("scrcpy_path", "") if isinstance(raw.get("scrcpy_path"), str) else "",
        "geometry": sanitize_geometry(raw.get("geometry")),
        "tab": raw.get("tab", 0) if isinstance(raw.get("tab"), int) else 0,
    }


_GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)([+-]\d+[+-]\d+)?$")
DEFAULT_GEOMETRY = "620x760"
MIN_WINDOW_WIDTH = 460
MIN_WINDOW_HEIGHT = 540


def sanitize_geometry(value, default=DEFAULT_GEOMETRY):
    """저장된 창 크기 검사. 미니 모드 크기처럼 너무 작으면 기본값으로."""
    if not isinstance(value, str):
        return default
    match = _GEOMETRY_RE.match(value.strip())
    if not match:
        return default
    width, height = int(match.group(1)), int(match.group(2))
    if width < MIN_WINDOW_WIDTH or height < MIN_WINDOW_HEIGHT:
        return default
    return value.strip()


def geometry_for_save(current, mini_mode=False, normal_geometry=None,
                      previous=None):
    """설정에 저장할 창 크기. 미니 모드 크기는 저장하지 않는다."""
    if mini_mode:
        return sanitize_geometry(normal_geometry or previous)
    return sanitize_geometry(current)
