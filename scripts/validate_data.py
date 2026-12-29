"""limbus_data.json 스키마·중복·참조 무결성 검증 스크립트.

    python scripts/validate_data.py [경로]

통과하면 0, 오류가 있으면 1로 끝난다.
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from limbus_helper import validation  # noqa: E402

DEFAULT_PATH = os.path.join(ROOT, "limbus_helper", "data", "limbus_data.json")


def _force_utf8_stdio():
    """출력을 파이프/파일로 넘길 때(영문 윈도우의 cp1252 등) 한글 print 가 깨지지 않게 한다."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def main(argv=None):
    _force_utf8_stdio()
    argv = sys.argv[1:] if argv is None else argv
    path = argv[0] if argv else DEFAULT_PATH
    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError) as exc:
        print(f"[실패] 데이터 파일을 못 읽었어: {exc}")
        return 1
    errors = validation.validate_payload(payload)
    if errors:
        print(f"[실패] 무결성 오류 {len(errors)}건:")
        for e in errors[:50]:
            print("  -", e)
        return 1
    stats = payload.get("stats", {})
    print("[통과] limbus_data.json 무결성 OK")
    print(f"  데이터 기준일: {payload.get('data_date')} · 조회일: {payload.get('collected_at')}")
    print(f"  에고기프트: {len(payload['gifts'])}개"
          f" (효과 문구 {stats.get('gifts_with_effect', '?')}개)")
    print(f"  합성 레시피: {len(payload['recipes'])}종"
          f" (재료 조합 {stats.get('recipe_alternatives_total', '?')}개)")
    print(f"  거울던전 이벤트: {len(payload['events'])}개"
          f" (선택지 {stats.get('event_choices_total', '?')}개)")
    # data_bundle.py와 같은 내용인지도 확인한다.
    try:
        from limbus_helper import data_bundle
        bundled = json.loads(data_bundle.DATA_JSON)
        if bundled != payload:
            print("[경고] data_bundle.py가 limbus_data.json과 달라. "
                  "scripts/fetch_data.py --stage build로 다시 만들어줘.")
            return 1
    except Exception as exc:  # 번들이 없으면 경고만
        print(f"[경고] data_bundle 확인 못 함: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
