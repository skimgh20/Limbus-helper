"""OCR 텍스트에서 에고기프트·이벤트 이름을 찾는 퍼지 매칭.

원칙: 근거가 없으면 미확인이라고 표시한다. 지어내지 않는다.

- 공백·구두점을 지운 문자열에서 정확히 들어 있는 이름을 먼저 찾는다.
- 못 찾은 나머지는 문자 bigram(2글자 묶음) 유사도 + 레벤슈타인 거리로
  OCR 오타(1~2글자)를 보정해 찾는다. 짧은 이름(3글자 미만)은 오탐이 커서
  정확 일치만 인정한다.
"""

import re
import unicodedata

CHOICE_SEPARATOR = "---선택지---"

_PUNCT = re.compile(
    r"[\s·・:：/\\|()\[\]{}<>\"'`~!@#$%^&*+=,.;?_\-\u2010-\u2015\u2026\u201c\u201d\u2018\u2019]+"
)
_SUFFIX_AFTER_SHORT = re.compile(r"(의|을|를|이|가|은|는|에|와|과|도|만|로|으로)(?![가-힣])")


def normalize(text):
    """공백·구두점을 지우고 NFKC 정규화한 비교용 문자열."""
    s = unicodedata.normalize("NFKC", str(text or ""))
    return _PUNCT.sub("", s).lower()


def bigrams(s):
    """문자 2-gram 집합. 1글자면 자기 자신 하나."""
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def bigram_similarity(a, b):
    """Dice 계수(0~1). bigram 또는 이미 정규화된 문자열을 받는다."""
    if not a or not b:
        return 0.0
    return 2.0 * len(a & b) / float(len(a) + len(b))


def similarity(a, b):
    """정규화 문자열 두 개의 종합 유사도(0~1)."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    dice = bigram_similarity(bigrams(a), bigrams(b))
    dist = edit_distance(a, b, limit=max(len(a), len(b)))
    edit_sim = 1.0 - dist / float(max(len(a), len(b)))
    return max(dice, edit_sim)


def edit_distance(a, b, limit=2):
    """레벤슈타인 거리. limit를 넘으면 limit+1을 돌려준다(조기 종료)."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        best = cur[0]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            best = min(best, cur[-1])
        if best > limit:
            return limit + 1
        prev = cur
    return prev[-1]


def allowed_edits(needle_len):
    """이름 길이에 따라 허용할 OCR 오타 수."""
    if needle_len < 3:
        return 0
    if needle_len <= 4:
        return 1
    if needle_len <= 7:
        return 1
    return 2


def _bigram_index(names):
    """bigram -> [정규화 이름 인덱스] 인덱스(캐시)."""
    cache = _bigram_index.__dict__.setdefault("cache", {})
    key = tuple(names)
    cached = cache.get(key)
    if cached is not None:
        return cached
    by_bigram = {}
    normalized = []
    for idx, name in enumerate(names):
        needle = normalize(name)
        normalized.append(needle)
        for bg in bigrams(needle):
            by_bigram.setdefault(bg, set()).add(idx)
    result = (normalized, by_bigram)
    if len(cache) > 8:
        cache.clear()
    cache[key] = result
    return result


def find_names(text, names, fuzzy=True, max_matches=30):
    """텍스트에서 이름들을 찾는다.

    반환: [{"name", "matched", "exact", "pos", "similarity"}] 위치순.
    - 정확 일치를 먼저(긴 이름부터) 찾고, 겹치는 구간은 한 번만 쓴다.
    - 3글자 이상 이름은 OCR 오타를 bigram 유사도 + 편집 거리로 보정한다.
    """
    haystack = normalize(text)
    if not haystack:
        return []
    raw = str(text or "")
    normalized, by_bigram = _bigram_index(names)
    order = sorted(range(len(names)), key=lambda i: len(normalized[i]), reverse=True)
    occupied = []
    seen = set()
    results = []

    def overlaps(start, end):
        return any(start < o_end and o_start < end for o_start, o_end in occupied)

    # 1) 정확 일치
    for idx in order:
        needle = normalized[idx]
        if not needle or names[idx] in seen:
            continue
        if len(needle) <= 2:
            # 짧은 이름은 단어 경계에서만 ('귀로' 같은 일반 단어와 섞이지 않게)
            match = None
            for m in re.finditer(r"(?<![가-힣])" + re.escape(needle) + r"(?![가-힣])", raw):
                rest = raw[m.end():].lstrip()
                if _SUFFIX_AFTER_SHORT.match(rest):
                    continue
                start = len(normalize(raw[:m.start()]))
                if not overlaps(start, start + len(needle)):
                    match = start
                    break
            pos = match if match is not None else -1
        else:
            pos = haystack.find(needle)
            while pos >= 0 and overlaps(pos, pos + len(needle)):
                pos = haystack.find(needle, pos + 1)
        if pos >= 0:
            results.append({"name": names[idx], "matched": needle, "exact": True,
                            "pos": pos, "similarity": 1.0})
            occupied.append((pos, pos + len(needle)))
            seen.add(names[idx])

    # 2) OCR 오타 보정 (bigram 인덱스로 후보를 좁힌다)
    if fuzzy:
        for start in range(len(haystack)):
            if len(results) >= max_matches:
                break
            bg = haystack[start:start + 2]
            candidates = by_bigram.get(bg)
            if not candidates:
                continue
            for idx in candidates:
                needle = normalized[idx]
                name = names[idx]
                if name in seen or len(needle) < 3:
                    continue
                end = start + len(needle)
                if end > len(haystack) or overlaps(start, end):
                    continue
                window = haystack[start:end]
                limit = allowed_edits(len(needle))
                if edit_distance(window, needle, limit=limit) <= limit:
                    sim = bigram_similarity(bigrams(window), bigrams(needle))
                    if sim < 0.55:
                        continue
                    results.append({"name": name, "matched": window, "exact": False,
                                    "pos": start, "similarity": round(sim, 3)})
                    occupied.append((start, end))
                    seen.add(name)
    results.sort(key=lambda r: (r["pos"], -len(r["name"])))
    return results


def split_choice_segments(text):
    """OCR 텍스트를 선택지 단위로 나눈다.

    3칸 분할 OCR은 CHOICE_SEPARATOR로 칸을 구분해 넘긴다. 구분자가 없으면
    빈 줄 기준으로, 그것도 없으면 전체를 한 선택지로 본다.
    """
    raw = str(text or "")
    if CHOICE_SEPARATOR in raw:
        parts = raw.split(CHOICE_SEPARATOR)
    elif "\n\n" in raw:
        parts = raw.split("\n\n")
    else:
        parts = [raw]
    return [p.strip() for p in parts if p and p.strip()]


def match_event(text, events):
    """OCR 텍스트에 맞는 이벤트를 찾는다. 없으면 None.

    반환: {"event": 이벤트dict, "score": 점수, "name_hit": bool,
           "title_hits": [맞은 선택지 문구], "desc_sim": float, "ambiguous": bool}
    """
    haystack = normalize(text)
    if not haystack:
        return None
    best = None
    scored = []
    for ev in events:
        name_norm = normalize(ev.get("name", ""))
        name_hit = bool(name_norm) and len(name_norm) >= 2 and name_norm in haystack
        title_hits = []
        for c in ev.get("choices", []):
            title_norm = normalize(c.get("title", ""))
            if len(title_norm) >= 3 and title_norm in haystack and c["title"] not in title_hits:
                title_hits.append(c["title"])
        desc = normalize(ev.get("search_text") or "")
        desc_sim = bigram_similarity(bigrams(haystack), bigrams(desc)) if desc else 0.0
        if not (name_hit or title_hits or desc_sim >= 0.45):
            continue
        score = 0.0
        if name_hit:
            score += 70.0 + min(len(name_norm), 10)
        score += 22.0 * len(title_hits)
        score += desc_sim * 60.0
        entry = {"event": ev, "score": round(score, 2), "name_hit": name_hit,
                 "title_hits": title_hits, "desc_sim": round(desc_sim, 3)}
        scored.append(entry)
    if not scored:
        return None
    scored.sort(key=lambda e: -e["score"])
    best = scored[0]
    # 이름도 제목도 확실히 안 맞고 설명 유사도만 애매하게 높은 경우는 제외
    if not best["name_hit"] and not best["title_hits"] and best["desc_sim"] < 0.5:
        return None
    if not best["name_hit"] and len(best["title_hits"]) == 0:
        return None
    if not best["name_hit"] and len(best["title_hits"]) == 1:
        # 한 가지 선택지 문구만 맞았으면 다른 이벤트에도 같은 문구가 있는지 확인하고,
        # 화면에 이벤트 설명 문구가 함께 읽혔는지도 본다(에깊 선택 화면과 구분).
        same = [e for e in scored if len(e["title_hits"]) >= 1
                and best["title_hits"][0] in e["title_hits"]]
        if len(same) > 1 and best["desc_sim"] < 0.3:
            return None
        if best["desc_sim"] < 0.2:
            return None
    best["ambiguous"] = (len(scored) > 1 and scored[1]["score"] >= best["score"] - 4.0)
    return best
