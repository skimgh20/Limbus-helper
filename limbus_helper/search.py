"""빠른 검색 — 에깊·합성 레시피·이벤트를 이름/효과/키워드로 찾는다."""

from . import advisor, data, matching

KIND_ALL = "전체"
KIND_GIFT = "에깊"
KIND_RECIPE = "합성 레시피"
KIND_EVENT = "이벤트"
KINDS = (KIND_ALL, KIND_GIFT, KIND_RECIPE, KIND_EVENT)


def _gift_haystack(gift):
    parts = [gift.get("name", ""), gift.get("effect", ""), gift.get("keyword", ""),
             gift.get("sin", ""), " ".join(gift.get("tags") or []),
             " ".join(gift.get("search_tags") or [])]
    return matching.normalize(" ".join(parts))


def _gift_sub(gift):
    bits = [gift.get("tier", ""), gift.get("keyword", ""), gift.get("sin", "")]
    flag = gift.get("recipe_flag")
    if flag:
        bits.append(flag)
    if gift.get("material_of"):
        bits.append("재료:" + ",".join(gift["material_of"][:2]))
    return " · ".join(b for b in bits if b)


def _recipe_haystack(recipe):
    parts = [recipe.get("result", ""), recipe.get("keyword", ""),
             recipe.get("limbustrack_effect", "")]
    for alt in recipe.get("alternatives") or []:
        parts.extend(alt.get("ingredients") or [])
    return matching.normalize(" ".join(parts))


def _event_haystack(event):
    parts = [event.get("name", ""), event.get("search_text", ""),
             " ".join(event.get("reward_names") or [])]
    for c in event.get("choices") or []:
        parts.append(c.get("title", ""))
        parts.append(c.get("headline", ""))
        parts.extend(c.get("lines") or [])
        for r in c.get("rewards") or []:
            parts.append(r.get("name", ""))
    return matching.normalize(" ".join(parts))


def _event_keywords(event):
    kws = set()
    for c in event.get("choices") or []:
        for r in c.get("rewards") or []:
            if r.get("keyword"):
                kws.add(r["keyword"])
    return kws


def _event_tiers(event):
    return {r.get("tier") for c in event.get("choices") or [] for r in c.get("rewards") or []}


def _score(query_norm, name, haystack):
    """이름 정확 → 이름 시작 → 이름 포함 → 본문 포함 순 점수."""
    name_norm = matching.normalize(name)
    if not query_norm:
        return 1
    if name_norm == query_norm:
        return 100
    if name_norm.startswith(query_norm):
        return 80
    if query_norm in name_norm:
        return 60
    if query_norm in haystack:
        return 30
    return 0


def search_all(query="", kind=KIND_ALL, keyword="", tier="", only_fusion=False,
               limit=200):
    """검색 결과 목록. 각 항목: {"kind", "name", "sub", "score", "obj"}"""
    query_norm = matching.normalize(query)
    results = []

    if kind in (KIND_ALL, KIND_GIFT):
        for gift in data.GIFTS:
            if keyword and gift.get("keyword") != keyword:
                continue
            if tier and gift.get("tier") != tier:
                continue
            if only_fusion and gift.get("recipe_flag") not in ("합성으로 얻음", "합성 재료"):
                continue
            hay = _gift_haystack(gift)
            score = _score(query_norm, gift.get("name", ""), hay)
            if score:
                results.append({"kind": KIND_GIFT, "name": gift["name"],
                                "sub": _gift_sub(gift), "score": score, "obj": gift})

    if kind in (KIND_ALL, KIND_RECIPE):
        for recipe in data.RECIPES:
            if keyword and recipe.get("keyword") != keyword:
                continue
            if tier and recipe.get("tier") != tier:
                continue
            hay = _recipe_haystack(recipe)
            score = _score(query_norm, recipe.get("result", ""), hay)
            if score:
                results.append({"kind": KIND_RECIPE, "name": recipe["result"],
                                "sub": f"{recipe.get('tier', '')} · {recipe.get('keyword', '')}"
                                       f" · 합성 레시피 {len(recipe.get('alternatives') or [])}개",
                                "score": score + 2, "obj": recipe})

    if kind in (KIND_ALL, KIND_EVENT):
        for event in data.EVENTS:
            if keyword and keyword not in _event_keywords(event):
                continue
            if tier and tier not in _event_tiers(event):
                continue
            if only_fusion and not any(c.get("rewards") for c in event.get("choices") or []):
                continue
            hay = _event_haystack(event)
            score = _score(query_norm, event.get("name", ""), hay)
            if score:
                results.append({"kind": KIND_EVENT, "name": event["name"],
                                "sub": f"이벤트 · 선택지 {len(event.get('choices') or [])}개"
                                       f" · 보상 {', '.join(event.get('reward_names') or []) or '없음'}",
                                "score": score, "obj": event})

    order = {KIND_GIFT: 0, KIND_RECIPE: 1, KIND_EVENT: 2}
    results.sort(key=lambda r: (-r["score"], order.get(r["kind"], 9), r["name"]))
    return results[:limit]


def detail_text(result, deck_keywords=(), owned=()):
    """검색 결과 하나의 상세 설명 줄 목록."""
    kind, obj = result["kind"], result["obj"]
    lines = []
    if kind == KIND_GIFT:
        gift = obj
        lines.append(f"[에깊] {gift['name']}  (ID {gift.get('id', '')})")
        lines.append(f"티어 {gift.get('tier', '?')} · 키워드 {gift.get('keyword', '?')}"
                     f" · 속성 {gift.get('sin', '?')} · 합성 {gift.get('recipe_flag') or '일반'}")
        if gift.get("parts"):
            lines.append("등장 난이도: " + ", ".join(gift["parts"]))
        if gift.get("tags"):
            lines.append("태그: " + ", ".join(gift["tags"]))
        lines.append("")
        lines.append("[효과]")
        lines.append(gift.get("effect") or "(효과 문구 미확인)")
        if gift.get("material_of"):
            lines.append("")
            lines.append("합성 재료로 쓰임 → " + ", ".join(gift["material_of"]))
        recipe = data.RECIPE_BY_RESULT.get(gift["name"])
        if recipe:
            lines.append("")
            lines.append("[합성으로 얻기]")
            for i, alt in enumerate(recipe.get("alternatives") or [], 1):
                lines.append(f"  {i}) {advisor.ingredient_summary(alt)}")
        util = advisor.gift_utility(gift["name"], deck_keywords, owned)
        lines.append("")
        lines.append(f"[내 덱 기준] 점수 {util['score']:g}"
                     + (f" · 배지 {', '.join(util['badges'])}" if util.get("badges") else ""))
        for r in util.get("reasons") or []:
            lines.append(f"  · {r}")
    elif kind == KIND_RECIPE:
        recipe = obj
        lines.append(f"[합성 레시피] {recipe['result']} → {recipe.get('tier', '')}티어"
                     f" · {recipe.get('keyword', '')}")
        for i, alt in enumerate(recipe.get("alternatives") or [], 1):
            lines.append(f"  조합 {i}: {advisor.ingredient_summary(alt)}")
        lines.append("")
        lines.append("[효과]")
        lines.append(recipe.get("limbustrack_effect") or
                     (data.GIFT_BY_NAME.get(recipe["result"], {}).get("effect", "") or "(효과 미확인)"))
    elif kind == KIND_EVENT:
        lines.extend(advisor.event_overview_text(obj, deck_keywords, owned))
    return lines
