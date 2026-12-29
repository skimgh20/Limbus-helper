"""limbus_data.json 스키마·중복·참조 무결성 검증.

반환은 오류 메시지 목록(빈 목록이면 통과). data.load_payload와
scripts/validate_data.py, tests/test_data.py가 함께 쓴다.
"""

REQUIRED_KEYS = ("schema_version", "data_date", "collected_at", "sources",
                 "keywords", "sins", "gifts", "recipes", "events")
VALID_TIERS = {"I", "II", "III", "IV", "V", "EX"}
VALID_RECIPE_FLAGS = {None, "합성으로 얻음", "합성 재료"}


def _is_text(value, min_len=1):
    return isinstance(value, str) and len(value.strip()) >= min_len


def validate_payload(payload):
    """검증 오류 목록을 돌려준다. 비어 있으면 통과."""
    errors = []
    if not isinstance(payload, dict):
        return ["최상위 값이 객체가 아니야."]

    for key in REQUIRED_KEYS:
        if key not in payload:
            errors.append(f"필수 키 누락: {key}")
    if errors:
        return errors

    if not isinstance(payload.get("schema_version"), int):
        errors.append("schema_version은 정수여야 해.")
    for key in ("data_date", "collected_at"):
        if not _is_text(payload.get(key)):
            errors.append(f"{key}가 비어 있어.")
    for key in ("keywords", "sins"):
        values = payload.get(key)
        if not isinstance(values, list) or not all(_is_text(v) for v in values):
            errors.append(f"{key}는 문자열 목록이어야 해.")

    keywords = set(payload.get("keywords") or [])
    sins = set(payload.get("sins") or [])

    # ---------- 기프트 ----------
    gifts = payload.get("gifts")
    if not isinstance(gifts, list) or not gifts:
        return errors + ["gifts가 비어 있어."]
    seen_ids, seen_names = set(), set()
    for i, g in enumerate(gifts):
        tag = f"gifts[{i}]"
        if not isinstance(g, dict):
            errors.append(f"{tag}: 객체가 아니야.")
            continue
        name = g.get("name", "")
        gid = g.get("id", "")
        if not _is_text(name):
            errors.append(f"{tag}: 이름이 비어 있어.")
        elif name in seen_names:
            errors.append(f"{tag}: 이름 중복 '{name}'")
        if not _is_text(gid):
            errors.append(f"{tag}: id가 비어 있어.")
        elif gid in seen_ids:
            errors.append(f"{tag}: id 중복 '{gid}'")
        seen_ids.add(gid)
        seen_names.add(name)
        if g.get("tier") not in VALID_TIERS:
            errors.append(f"{tag} '{name}': 티어가 이상해 ({g.get('tier')!r})")
        if not isinstance(g.get("tier_num"), int) or not 0 <= g["tier_num"] <= 6:
            errors.append(f"{tag} '{name}': tier_num 범위 오류")
        keyword = g.get("keyword")
        if keyword and keyword not in keywords and keyword != "범용":
            errors.append(f"{tag} '{name}': 모르는 키워드 {keyword!r}")
        if g.get("sin") and g["sin"] not in sins:
            errors.append(f"{tag} '{name}': 모르는 속성 {g.get('sin')!r}")
        if g.get("recipe_flag") not in VALID_RECIPE_FLAGS:
            errors.append(f"{tag} '{name}': recipe_flag 이상 ({g.get('recipe_flag')!r})")
        if not isinstance(g.get("tags", []), list):
            errors.append(f"{tag} '{name}': tags가 목록이 아니야.")
        if not isinstance(g.get("material_of", []), list):
            errors.append(f"{tag} '{name}': material_of가 목록이 아니야.")

    # ---------- 합성 레시피 ----------
    recipes = payload.get("recipes")
    if not isinstance(recipes, list) or not recipes:
        return errors + ["recipes가 비어 있어."]
    seen_results = set()
    for i, r in enumerate(recipes):
        tag = f"recipes[{i}]"
        if not isinstance(r, dict):
            errors.append(f"{tag}: 객체가 아니야.")
            continue
        result = r.get("result", "")
        if not _is_text(result):
            errors.append(f"{tag}: 결과 이름이 비어 있어.")
        elif result in seen_results:
            errors.append(f"{tag}: 결과 중복 '{result}'")
        seen_results.add(result)
        if result not in seen_names:
            errors.append(f"{tag}: 결과 '{result}'가 기프트 목록에 없어.")
        if r.get("tier") not in VALID_TIERS:
            errors.append(f"{tag} '{result}': 티어가 이상해.")
        alternatives = r.get("alternatives")
        if not isinstance(alternatives, list) or not alternatives:
            errors.append(f"{tag} '{result}': 재료 조합(alternatives)이 비어 있어.")
            continue
        for j, alt in enumerate(alternatives):
            atag = f"{tag} '{result}' 대안{j + 1}"
            if not isinstance(alt, dict):
                errors.append(f"{atag}: 객체가 아니야.")
                continue
            ingredients = alt.get("ingredients")
            ids = alt.get("ingredient_ids")
            if not isinstance(ingredients, list) or not ingredients:
                errors.append(f"{atag}: 재료가 비어 있어.")
                continue
            if not isinstance(ids, list) or len(ids) != len(ingredients):
                errors.append(f"{atag}: 재료 id 개수가 이름 개수와 달라.")
            for name in ingredients:
                if name not in seen_names:
                    errors.append(f"{atag}: 재료 '{name}'가 기프트 목록에 없어.")
                elif name == result:
                    errors.append(f"{atag}: 자기 자신을 재료로 갖고 있어.")
            if len(set(ingredients)) != len(ingredients):
                errors.append(f"{atag}: 재료 중복.")
            if alt.get("mix"):
                choose = alt.get("choose")
                if not isinstance(choose, int) or not 1 <= choose <= len(ingredients):
                    errors.append(f"{atag}: 혼합 개수(choose) 범위 오류.")

    # ---------- 이벤트 ----------
    events = payload.get("events")
    if not isinstance(events, list) or not events:
        return errors + ["events가 비어 있어."]
    seen_event_ids = set()
    for i, e in enumerate(events):
        tag = f"events[{i}]"
        if not isinstance(e, dict):
            errors.append(f"{tag}: 객체가 아니야.")
            continue
        eid = e.get("id", "")
        if not _is_text(eid):
            errors.append(f"{tag}: id가 비어 있어.")
        elif eid in seen_event_ids:
            errors.append(f"{tag}: 이벤트 id 중복 '{eid}'")
        seen_event_ids.add(eid)
        if not _is_text(e.get("name", "")):
            errors.append(f"{tag}: 이름이 비어 있어.")
        choices = e.get("choices")
        if not isinstance(choices, list):
            errors.append(f"{tag}: choices가 목록이 아니야.")
            continue
        seen_n = set()
        for j, c in enumerate(choices):
            ctag = f"{tag} 선택지{j + 1}"
            if not isinstance(c, dict):
                errors.append(f"{ctag}: 객체가 아니야.")
                continue
            if c.get("n") in seen_n:
                errors.append(f"{ctag}: 번호 중복 {c.get('n')}")
            seen_n.add(c.get("n"))
            if not _is_text(c.get("title", "")):
                errors.append(f"{ctag}: 선택지 문구가 비어 있어.")
            for reward in c.get("rewards") or []:
                if reward.get("name") not in seen_names:
                    errors.append(f"{ctag}: 보상 '{reward.get('name')}'가 기프트 목록에 없어.")
            for sin in c.get("sins") or []:
                if sin not in sins:
                    errors.append(f"{ctag}: 모르는 죄악 속성 {sin!r}")
            if not isinstance(c.get("lines", []), list):
                errors.append(f"{ctag}: lines가 목록이 아니야.")

    # ---------- 통계 일치 ----------
    stats = payload.get("stats")
    if isinstance(stats, dict):
        if stats.get("gifts_total") not in (None, len(gifts)):
            errors.append("stats.gifts_total이 실제 개수와 달라.")
        if stats.get("recipes_total") not in (None, len(recipes)):
            errors.append("stats.recipes_total이 실제 개수와 달라.")
        if stats.get("events_collected") not in (None, len(events)):
            errors.append("stats.events_collected가 실제 개수와 달라.")
    return errors
