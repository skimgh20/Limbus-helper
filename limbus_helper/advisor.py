"""림버스 컴퍼니 판단 보조 — 거던 에깊 선택 추천, 합성 계산, 이벤트 선택지 추천.

점수 기준 (README·화면에도 그대로 적는다)
- 내 덱 주력 키워드 일치: +100 (최우선)
- 범용 키프트: +30
- 보유 에깊과 합쳐 합성 완성(4티어 이상): +80 + 결과 티어 보너스 → 배지 "★ 합성 재료"
- 합성 재료인데 1개 더 모으면 완성: +40
- 합성 재료(일반): +12
- 티어: I 6 / II 12 / III 24 / IV 36 / V 48 / EX 54
- 이미 보유 중인 에깊: -45
- 이벤트 선택지: 보상 에깊 점수 합산, 전투 필요 -6, 불리 판정 -15, 효과 없음 0

모든 판단은 데이터(limbus_data.json)에 실제로 있는 내용만 근거로 한다.
근거가 없으면 pick=None(미확인)으로 돌려준다.
"""

import re

from . import data, matching

TIER_SCORE = {1: 6, 2: 12, 3: 24, 4: 36, 5: 48, 6: 54}
KEYWORD_MATCH_SCORE = 100.0
UNIVERSAL_SCORE = 30.0
FUSION_COMPLETE_SCORE = 80.0
FUSION_COMPLETE_TIER_BONUS = {4: 30.0, 5: 40.0, 6: 50.0}
FUSION_ONE_LEFT_SCORE = 40.0
FUSION_MATERIAL_SCORE = 12.0
ALREADY_OWNED_PENALTY = -45.0
COMBAT_PENALTY = -6.0
UNFAVORABLE_JUDGMENT_PENALTY = -15.0

BADGE_FUSION_COMPLETE = "★ 합성 재료"
BADGE_FUSION_ONE_LEFT = "합성 재료 (1개 남음)"
BADGE_FUSION_MATERIAL = "합성 재료"
BADGE_KEYWORD = "키워드 일치"


# ---------- 합성 진행도 ----------

def _alt_progress(alt, owned):
    """재료 조합 하나의 진행도. mix면 '묶음 중 N개' 규칙."""
    ingredients = list(alt.get("ingredients") or [])
    if alt.get("mix"):
        choose = int(alt.get("choose") or 0)
        have = [n for n in ingredients if n in owned]
        missing = [n for n in ingredients if n not in owned]
        return {
            "alt": alt,
            "have": have,
            "missing": missing,
            "complete": choose > 0 and len(have) >= choose,
            "one_left": choose > 0 and len(have) == choose - 1,
            "remaining_needed": max(0, choose - len(have)),
        }
    have = [n for n in ingredients if n in owned]
    missing = [n for n in ingredients if n not in owned]
    return {
        "alt": alt,
        "have": have,
        "missing": missing,
        "complete": bool(ingredients) and not missing,
        "one_left": len(missing) == 1,
        "remaining_needed": len(missing),
    }


def alt_label(alt):
    """재료 조합을 사람이 읽는 한 줄로."""
    if alt.get("mix"):
        return alt.get("label") or (
            f"혼합 (아래 중 {alt.get('choose')}개): " + ", ".join(alt.get("ingredients") or [])
        )
    return ", ".join(alt.get("ingredients") or [])


def ingredient_summary(alt):
    """검색 탭·이벤트 표시용 재료 문자열."""
    if alt.get("mix"):
        choose = alt.get("choose")
        return f"아래 {len(alt.get('ingredients') or [])}종 중 {choose}개: " + \
            ", ".join(alt.get("ingredients") or [])
    return ", ".join(alt.get("ingredients") or [])


def craft_status(owned_names):
    """보유 에깊 기준 합성 현황.

    반환: {"can_make": [...], "one_left": [...], "owned_set": set}
    각 항목: {"result", "result_id", "tier", "keyword", "result_owned",
             "alternative_index", "label", "have", "missing"}
    """
    owned = {str(n) for n in (owned_names or ()) if isinstance(n, str)}
    can_make, one_left = [], []
    for recipe in data.RECIPES:
        result = recipe["result"]
        for idx, alt in enumerate(recipe.get("alternatives") or []):
            prog = _alt_progress(alt, owned)
            entry = {
                "result": result,
                "result_id": recipe.get("result_id", ""),
                "tier": recipe.get("tier", ""),
                "keyword": recipe.get("keyword", ""),
                "result_owned": result in owned,
                "alternative_index": idx,
                "label": alt_label(alt),
                "have": prog["have"],
                "missing": prog["missing"],
                "remaining_needed": prog["remaining_needed"],
            }
            if prog["complete"]:
                can_make.append(entry)
            elif prog["one_left"]:
                one_left.append(entry)
    can_make.sort(key=lambda e: (-int(_tier_num(e["tier"])), e["result"]))
    one_left.sort(key=lambda e: (-int(_tier_num(e["tier"])), e["result"]))
    return {"can_make": can_make, "one_left": one_left, "owned_set": owned}


def _tier_num(tier):
    return {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "EX": 6}.get(str(tier).upper(), 0)


def craftable_with(candidate, owned_names):
    """candidate를 얻으면 완성되는 합성 레시피 목록."""
    owned = {str(n) for n in (owned_names or ()) if isinstance(n, str)}
    if candidate in owned:
        return []
    after = owned | {candidate}
    out = []
    for recipe in data.RECIPES:
        if recipe["result"] in owned:
            continue
        for idx, alt in enumerate(recipe.get("alternatives") or []):
            if candidate not in (alt.get("ingredients") or []):
                continue
            before = _alt_progress(alt, owned)
            now = _alt_progress(alt, after)
            if now["complete"] and not before["complete"]:
                out.append({"result": recipe["result"], "result_id": recipe.get("result_id", ""),
                            "tier": recipe.get("tier", ""), "keyword": recipe.get("keyword", ""),
                            "alternative_index": idx, "label": alt_label(alt)})
    out.sort(key=lambda e: (-_tier_num(e["tier"]), e["result"]))
    return out


def one_left_with(candidate, owned_names):
    """candidate를 얻으면 '재료 1개 남음'이 되는 합성 레시피 목록."""
    owned = {str(n) for n in (owned_names or ()) if isinstance(n, str)}
    if candidate in owned:
        return []
    after = owned | {candidate}
    out = []
    for recipe in data.RECIPES:
        if recipe["result"] in owned:
            continue
        for idx, alt in enumerate(recipe.get("alternatives") or []):
            if candidate not in (alt.get("ingredients") or []):
                continue
            before = _alt_progress(alt, owned)
            now = _alt_progress(alt, after)
            if now["one_left"] and not before["complete"] and not before["one_left"]:
                out.append({"result": recipe["result"], "tier": recipe.get("tier", ""),
                            "keyword": recipe.get("keyword", ""),
                            "missing": now["missing"]})
    out.sort(key=lambda e: (-_tier_num(e["tier"]), e["result"]))
    return out


# ---------- 에깊 점수 ----------

def gift_utility(gift_name, deck_keywords=(), owned=()):
    """에깊 하나의 점수·배지·이유. 데이터에 없는 이름이면 known=False."""
    gift = data.GIFT_BY_NAME.get(gift_name)
    if not gift:
        return {"name": gift_name, "known": False, "score": 0.0, "badges": [],
                "reasons": ["데이터에 없는 에깊 이름"]}
    owned_set = {str(n) for n in (owned or ()) if isinstance(n, str)}
    score = 0.0
    badges, reasons = [], []

    keyword = gift.get("keyword", "")
    kw_match, kw_reason = data.gift_keyword_matches(gift, deck_keywords)
    if kw_match:
        score += KEYWORD_MATCH_SCORE
        badges.append(BADGE_KEYWORD)
        reasons.append(f"내 덱 키워드 '{keyword}' 일치 (+{int(KEYWORD_MATCH_SCORE)})")
    elif keyword == data.UNIVERSAL:
        score += UNIVERSAL_SCORE
        reasons.append(f"범용 — 어느 덱에나 무난 (+{int(UNIVERSAL_SCORE)})")
    elif keyword:
        reasons.append(f"'{keyword}' — 내 덱 주력 키워드 아님")

    tier_num = int(gift.get("tier_num") or 0)
    tier_score = TIER_SCORE.get(tier_num, 0)
    if tier_score:
        score += tier_score
        reasons.append(f"{gift.get('tier', '')}티어 (+{tier_score})")

    # 합성: 보유 에깊과 합쳐 완성 / 1개 남음 / 일반 재료
    completes = craftable_with(gift_name, owned_set)
    one_left = one_left_with(gift_name, owned_set)
    material_of = gift.get("material_of") or []
    if completes:
        top = completes[0]
        bonus = FUSION_COMPLETE_SCORE + FUSION_COMPLETE_TIER_BONUS.get(_tier_num(top["tier"]), 0)
        score += bonus
        badges.insert(0, BADGE_FUSION_COMPLETE)
        reasons.insert(0, f"보유 에깊과 합쳐 '{top['result']}'({top['tier']}) 완성 가능 (+{int(bonus)})")
    elif one_left:
        top = one_left[0]
        score += FUSION_ONE_LEFT_SCORE
        badges.append(BADGE_FUSION_ONE_LEFT)
        reasons.insert(0, f"'{top['result']}' 합성 재료 — 1개 더 모으면 완성 (+{int(FUSION_ONE_LEFT_SCORE)})")
    elif material_of:
        score += FUSION_MATERIAL_SCORE
        badges.append(BADGE_FUSION_MATERIAL)
        shown = ", ".join(f"'{n}'" for n in material_of[:3])
        if len(material_of) > 3:
            shown += f" 외 {len(material_of) - 3}개"
        reasons.append(f"{shown} 합성 재료 (+{int(FUSION_MATERIAL_SCORE)})")
    elif gift.get("is_fusion_result"):
        reasons.append(f"합성 결과물 ({gift.get('tier', '')}티어)")

    if gift_name in owned_set:
        score += ALREADY_OWNED_PENALTY
        reasons.append(f"이미 보유 중 ({int(ALREADY_OWNED_PENALTY)})")

    return {
        "name": gift_name,
        "gift_id": gift.get("id", ""),
        "keyword": keyword,
        "tier": gift.get("tier", ""),
        "tier_num": tier_num,
        "sin": gift.get("sin", ""),
        "known": True,
        "score": round(score, 1),
        "badges": badges,
        "reasons": reasons,
    }


def _slot_label(index, total):
    if total == 3:
        return ("왼쪽", "가운데", "오른쪽")[index]
    if total == 2:
        return ("왼쪽", "오른쪽")[index]
    if total == 1:
        return ""
    return f"{index + 1}번째"


def _one_line_reason(choice):
    reasons = choice.get("reasons") or []
    if not reasons:
        return "근거 없음"
    return reasons[0]


def _pick_best(choices, tie_eps=0.001):
    """점수 내림차순 정렬 + 1순위(동점이면 None)."""
    ranked = sorted([c for c in choices if c.get("known")],
                    key=lambda c: (-c.get("score", 0), c.get("name") or ""))
    unknowns = [c for c in choices if not c.get("known")]
    if not ranked:
        return ranked, unknowns, None, "알려진 에깊을 찾지 못했어 (미확인)."
    top = ranked[0]
    if top.get("score", 0) <= 0:
        return ranked, unknowns, None, "찾은 에깊이 전부 점수가 0 이하라 1순위를 정할 수 없어 (미확인)."
    tied = [c for c in ranked if abs(c["score"] - top["score"]) <= tie_eps]
    if len(tied) > 1:
        names = ", ".join(f"{c.get('slot', '')} {c['name']}".strip() for c in tied)
        return ranked, unknowns, None, f"{names} 점수가 같아 하나로 못 정했어. 화면을 보고 골라줘."
    return ranked, unknowns, top, ""


def advise_gifts(text, deck_keywords=(), owned=()):
    """OCR 텍스트에서 거던 에깊 3선택을 찾아 순위를 매긴다."""
    segments = matching.split_choice_segments(text)
    choices = []
    if len(segments) == 1:
        # 칸 구분이 없으면: 텍스트 전체에서 찾은 에깊 마다 항목으로 (보통 1~3개)
        matches = matching.find_names(segments[0], data.GIFT_NAMES)
        if len(matches) == 1:
            segments = [segments[0]]
        else:
            picks = [m for m in matches]
            for i, m in enumerate(picks):
                choice = gift_utility(m["name"], deck_keywords, owned)
                choice.update({
                    "slot": _slot_label(i, len(picks)) or f"{i + 1}번째",
                    "exact": m["exact"],
                    "matched": m["matched"],
                    "similarity": m["similarity"],
                })
                if not m["exact"]:
                    choice["reasons"].append(f"오인식 추정 매칭 ('{m['matched']}')")
                choices.append(choice)
            segments = []
    for i, segment in enumerate(segments):
        slot = _slot_label(i, len(segments))
        matches = matching.find_names(segment, data.GIFT_NAMES)
        if not matches:
            choices.append({
                "slot": slot, "name": None, "known": False, "score": 0.0,
                "badges": [], "reasons": ["이 칸에서 에깊 이름을 못 찾았어 (미확인)"],
                "excerpt": segment[:40],
            })
            continue
        exact_matches = [m for m in matches if m["exact"]]
        pool = exact_matches or matches
        pool_sorted = sorted(pool, key=lambda m: (-len(m["name"]), -m["similarity"], m["pos"]))
        m = pool_sorted[0]
        choice = gift_utility(m["name"], deck_keywords, owned)
        choice.update({
            "slot": slot, "exact": m["exact"], "matched": m["matched"],
            "similarity": m["similarity"],
        })
        if not m["exact"]:
            choice["reasons"].append(f"오인식 추정 매칭 ('{m['matched']}', 유사도 {m['similarity']:.2f})")
        choices.append(choice)

    ranked, unknowns, top, note = _pick_best(choices)
    ordered = ranked + unknowns
    result = {
        "kind": "gift",
        "primary": "gift" if top else "none",
        "choices": ordered,
        "pick": top,
        "note": note,
    }
    if top:
        slot = f"{top['slot']} · " if top.get("slot") else ""
        headline = f"1순위: {slot}{top['name']} ({top.get('keyword', '')} {top.get('tier', '')}티어)"
        result["headline"] = headline
        result["summary"] = _one_line_reason(top)
    else:
        result["headline"] = "1순위 판정 불가 (미확인)"
        result["summary"] = note
    lines = []
    for c in ordered:
        if not c.get("known"):
            name = "(인식 못함)"
            lines.append(f"{c.get('slot', '')} · {name} — {c.get('reasons', [''])[0]}")
            continue
        badges = f" [{', '.join(c['badges'])}]" if c.get("badges") else ""
        lines.append(f"{c.get('slot', '')} · {c['name']} — 점수 {c['score']:g}{badges}")
        for r in c["reasons"]:
            lines.append(f"    · {r}")
    result["lines"] = lines
    return result


# ---------- 이벤트 선택지 ----------

_EFFECT_GAIN_RULES = (
    (r"E\.?G\.?O\s*자원|자원\s*획득|자원\s*\d+\s*개", 6.0, "E.G.O 자원 획득"),
    (r"체력\s*(을|이)?\s*(\d+)?\s*(회복|치유)|최대\s*체력.*회복", 4.0, "체력 회복"),
    (r"정신력\s*(\d+)?\s*(회복|상승|\+)", 4.0, "정신력 회복"),
    (r"코스트|돈|크레딧|이익|이득|보상", 2.0, "이득 효과 (문구 기준)"),
    (r"피해|체력\s*-\s*\d+|감소", -4.0, "체력·효과 손실 (문구 기준)"),
)


def _choice_text_blob(choice):
    parts = [choice.get("headline") or "", " ".join(choice.get("lines") or []),
             choice.get("title") or ""]
    return " ".join(parts)


def _evaluate_event_choice(choice, deck_keywords, owned):
    """이벤트 선택지 하나의 점수·이유."""
    score = 0.0
    reasons, badges = [], []
    rewards = choice.get("rewards") or []
    reward_scores = [gift_utility(r["name"], deck_keywords, owned) for r in rewards]
    reward_scores.sort(key=lambda r: -r["score"])
    if reward_scores:
        best = reward_scores[0]
        score += best["score"]
        extra = sum(max(0.0, r["score"]) for r in reward_scores[1:]) * 0.25
        score += extra
        shown = ", ".join(
            f"{r['name']}({r.get('keyword', '')} {r.get('tier', '')}티어)"
            for r in reward_scores
        )
        reasons.append(f"보상 에깊: {shown}")
        if best.get("badges"):
            badges.extend(best["badges"])
        reasons.extend(best.get("reasons") or [])
        if extra:
            reasons.append(f"보상 여러 개 추가점 (+{extra:.1f})")
    else:
        reasons.append("보상 에깊 없음")

    blob = _choice_text_blob(choice)
    headline = choice.get("headline") or ""

    # '전투 시작 시 버프' 같은 문구가 아니라, 실제로 전투를 치러야 하는 선택지만 깎는다.
    if re.search(r"전투\s*승리|전투\s*패배|환상체\s*전투", headline):
        score += COMBAT_PENALTY
        reasons.append(f"전투 승리 필요 ({int(COMBAT_PENALTY)})")
    if "불리" in headline or "불리" in blob:
        score += UNFAVORABLE_JUDGMENT_PENALTY
        reasons.append(f"불리 판정 ({int(UNFAVORABLE_JUDGMENT_PENALTY)})")
    sins = choice.get("sins") or []
    if sins and "판정" in blob:
        judgment_kind = "유리 판정" if "유리" in blob else "판정"
        reasons.append(f"{judgment_kind} 죄악 속성: {' · '.join(sins)} (인격 속성 확인 필요)")
        badges.append(f"{'·'.join(sins)} 판정")
    if "다음 선택지" in headline or "다음 선택지" in blob:
        reasons.append("다음 선택지 선택에 따라 보상이 갈림")

    if not reward_scores:
        # 보상 에깊이 없는 선택지: 효과 문구에서 이득/손실만 가볍게 본다.
        if re.search(r"(효과\s*없음|별도\s*효과\s*없음|아무\s*일도|통과)", blob):
            reasons.append("효과 없음")
        else:
            matched_rule = False
            for pattern, points, why in _EFFECT_GAIN_RULES:
                if re.search(pattern, blob):
                    score += points
                    reasons.append(f"{why} ({points:+g})")
                    matched_rule = True
            if not matched_rule:
                reasons.append("결과 문구 미확인")

    return {
        "n": choice.get("n"),
        "title": choice.get("title", ""),
        "headline": headline,
        "lines": list(choice.get("lines") or []),
        "rewards": rewards,
        "sins": sins,
        "known": True,
        "score": round(score, 1),
        "badges": badges,
        "reasons": reasons,
    }


def advise_event(event, deck_keywords=(), owned=(), match_info=None):
    """이벤트 하나의 선택지들을 점수화해 1순위를 고른다."""
    choices = []
    for c in event.get("choices") or []:
        choices.append(_evaluate_event_choice(c, deck_keywords, owned))
    ranked, _, top, note = _pick_best(choices)
    result = {
        "kind": "event",
        "primary": "event" if top else "none",
        "event": event.get("name", ""),
        "event_id": event.get("id", ""),
        "choices": ranked,
        "pick": top,
        "note": note,
    }
    if match_info is not None:
        if match_info.get("ambiguous"):
            result["note"] = (result["note"] + " 이벤트 후보가 여러 개라 이름이 확실치 않아.").strip()
        result["match"] = {
            "name_hit": match_info.get("name_hit"),
            "title_hits": match_info.get("title_hits"),
            "desc_sim": match_info.get("desc_sim"),
        }
    if top:
        reason = _one_line_reason(top)
        result["headline"] = f"1순위: {top['n']}번 '{top['title']}'"
        result["summary"] = reason
    else:
        result["headline"] = "1순위 판정 불가 (미확인)"
        result["summary"] = note or "선택지 근거가 부족해 (미확인)."
    lines = []
    if event.get("name"):
        lines.append(f"이벤트: {event['name']}")
    for c in ranked:
        mark = " ← 추천" if top is not None and c is top else ""
        lines.append(f"{c['n']}. {c['title']} — 점수 {c['score']:g}{mark}")
        if c.get("headline"):
            lines.append(f"    결과: {c['headline']}")
        for r in c["reasons"]:
            lines.append(f"    · {r}")
    result["lines"] = lines
    return result


def event_overview_text(event, deck_keywords=(), owned=()):
    """검색 탭에서 이벤트 상세를 보여줄 때 쓰는 줄 목록."""
    advice = advise_event(event, deck_keywords, owned)
    lines = [f"[{event.get('name', '')}] 이벤트 ID {event.get('id', '')}"
             f" · 카드팩 {event.get('pack_count', 0)}개 · 보상: "
             + (", ".join(event.get("reward_names") or []) or "없음")]
    if not event.get("choices"):
        lines.append("선택지 정보가 없어 (미확인).")
        return lines
    top = advice.get("pick")
    for c in advice["choices"]:
        mark = " ★추천" if top is not None and c is top else ""
        lines.append("")
        lines.append(f"{c['n']}. {c['title']}{mark}  (점수 {c['score']:g})")
        if c.get("headline"):
            lines.append(f"   결과: {c['headline']}")
        for ln in c.get("lines", []):
            lines.append(f"   · {ln}")
        if c.get("sins"):
            lines.append(f"   판정 속성: {' · '.join(c['sins'])}")
        for r in c["reasons"]:
            lines.append(f"   - {r}")
    return lines


# ---------- 통합 판단 ----------

def advise(text, deck_keywords=(), owned=()):
    """OCR 텍스트(또는 수동 입력) 하나로 통합 판단."""
    raw = str(text or "").strip()
    if not raw:
        return {"kind": "none", "primary": "none", "headline": "인식한 내용이 없어",
                "summary": "캡처하거나 문구를 입력해줘.", "lines": [], "pick": None}
    match_info = matching.match_event(raw, data.EVENTS)
    if match_info is not None:
        # 선택지 문구 하나만 우연히 겹친 경우, 에깊 이름이 2개 이상 읽혔으면 에깊 화면으로 본다.
        if not match_info["name_hit"] and len(match_info["title_hits"]) < 2:
            exact_gifts = [h for h in matching.find_names(raw, data.GIFT_NAMES) if h["exact"]]
            if len(exact_gifts) >= 2:
                match_info = None
    if match_info is not None:
        ev = match_info["event"]
        result = advise_event(ev, deck_keywords, owned, match_info=match_info)
        result["match"] = {"event": ev.get("name", ""), "score": match_info["score"],
                           "name_hit": match_info["name_hit"],
                           "title_hits": match_info["title_hits"],
                           "desc_sim": match_info["desc_sim"],
                           "ambiguous": match_info["ambiguous"]}
        return result
    gift_result = advise_gifts(raw, deck_keywords, owned)
    if gift_result.get("choices"):
        return gift_result
    return {"kind": "unknown", "primary": "none",
            "headline": "1순위 판정 불가 (미확인)",
            "summary": "알려진 에깊이나 이벤트 문구를 찾지 못했어. 인식 원문을 확인해줘.",
            "lines": [], "pick": None}
