"""림버스 컴퍼니 데이터 — limbus_helper/data/limbus_data.json에서 불러온다.

출처(조회일 2026-12-29, 데이터 2026-12-24 패치 기준)
- https://limbus.haneuk.com/  (단테의 달의기억) — 거울 던전 에고기프트 490개, 합성 레시피, 거울던전 이벤트 180개
- https://limbustrack.com/ko/fusion  (림버스 거울 수첩) — 합성 기프트 레시피 60개 대조

데이터는 JSON 한 파일에 모여 있고, JSON이 없거나 못 읽으면 data_bundle.py에
심어 둔 같은 내용으로 폴백해 시작이 죽지 않게 한다.
"""

import json
import os
import sys

from . import data_bundle, validation

DATA_FILENAME = "limbus_data.json"
DATA_SUBDIR = "data"


def resolve_data_path():
    """번들(또는 PyInstaller _MEIPASS) 안의 limbus_data.json 경로."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        frozen_path = os.path.join(
            sys._MEIPASS, "limbus_helper", DATA_SUBDIR, DATA_FILENAME
        )
        if os.path.isfile(frozen_path):
            return frozen_path
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        DATA_SUBDIR, DATA_FILENAME)


BUNDLED_DATA_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), DATA_SUBDIR, DATA_FILENAME
)


def _embedded_payload():
    payload = json.loads(data_bundle.DATA_JSON)
    if not isinstance(payload, dict):
        raise ValueError("data_bundle.py 최상위 값이 객체가 아니야.")
    return payload


def load_payload(path=None):
    """JSON 파일을 읽어 dict로 돌려준다.

    기본 경로의 JSON이 없거나 문법·인코딩·권한 오류로 못 읽거나
    스키마 검사를 통과하지 못하면 data_bundle.py의 같은 내용으로 폴백한다.
    경로를 직접 준 경우에는 오류를 그대로 던진다(검증 스크립트·테스트용).
    """
    target = path or resolve_data_path()
    try:
        with open(target, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        if path is not None:
            raise
        return _embedded_payload()
    if not isinstance(payload, dict):
        if path is not None:
            raise ValueError("limbus_data.json 최상위 값이 객체가 아니야.")
        return _embedded_payload()
    if path is None and validation.validate_payload(payload):
        return _embedded_payload()
    return payload


GAME_DATA = load_payload()

# ---------- 메타 ----------
SCHEMA_VERSION = GAME_DATA.get("schema_version", 1)
DATA_DATE = GAME_DATA.get("data_date", "")
COLLECTED_AT = GAME_DATA.get("collected_at", "")
SOURCES = list(GAME_DATA.get("sources", []))
UNVERIFIED = list(GAME_DATA.get("unverified", []))
STATS = dict(GAME_DATA.get("stats", {}))

# ---------- 키워드·속성 ----------
KEYWORDS = list(GAME_DATA.get("keywords", []))
SINS = list(GAME_DATA.get("sins", []))
UNIVERSAL = "범용"

# ---------- 에고기프트 ----------
GIFTS = [dict(g) for g in GAME_DATA.get("gifts", [])]
GIFT_BY_NAME = {g["name"]: g for g in GIFTS}
GIFT_BY_ID = {g["id"]: g for g in GIFTS}
GIFT_NAMES = [g["name"] for g in GIFTS]

# ---------- 합성 레시피 ----------
RECIPES = [dict(r) for r in GAME_DATA.get("recipes", [])]
RECIPE_BY_RESULT = {r["result"]: r for r in RECIPES}

# ---------- 이벤트 ----------
EVENTS = [dict(e) for e in GAME_DATA.get("events", [])]
EVENT_BY_ID = {e["id"]: e for e in EVENTS}
EVENT_NAMES = [e["name"] for e in EVENTS]


def gift_keyword_matches(gift, deck_keywords):
    """기프트가 내 덱 주력 키워드에 맞는지. 반환: (bool, 표시이유 or \"\")."""
    deck = set(deck_keywords or ())
    keyword = (gift or {}).get("keyword", "")
    if keyword in deck:
        return True, f"{keyword} 키워드 일치"
    if keyword == UNIVERSAL:
        return False, "범용 (어느 덱에나 무난)"
    if keyword:
        return False, f"{keyword} (내 덱 키워드 아님)"
    return False, "키워드 미확인"


def recipes_using(gift_name):
    """이 기프트가 재료로 들어가는 합성 레시피 결과 이름 목록."""
    gift = GIFT_BY_NAME.get(gift_name)
    if gift:
        return list(gift.get("material_of", []))
    return []
