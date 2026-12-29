"""림버스 헬퍼 데이터 수집 스크립트 (재현 가능).

출처
- https://limbus.haneuk.com/  (단테의 달의기억 — 거울 던전 에고기프트 490개, 이벤트 301개 중 거울던전 180개)
- https://limbustrack.com/ko/fusion  (림버스 거울 수첩 — 합성 기프트 레시피 60개)

원칙
- 사이트를 천천히 순차적으로(요청 간 간격, 재시도) 읽는다.
- 못 읽은 페이지는 비워 두고 개수를 정직하게 기록한다.
- 캐시(.scrape/cache)를 두어 중간에 끊겨도 이어서 받는다.

사용법
    python scripts/fetch_data.py --stage lists     # 목록 3종
    python scripts/fetch_data.py --stage gifts     # 합성으로 얻는 기프트 상세(레시피)
    python scripts/fetch_data.py --stage events    # 거울던전 이벤트 상세(선택지)
    python scripts/fetch_data.py --stage build     # limbus_data.json 생성
    python scripts/fetch_data.py --stage all
"""

import argparse
import datetime
import html as html_mod
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, ".scrape", "cache")
RAW_DIR = os.path.join(ROOT, ".scrape", "raw")
OUT_PATH = os.path.join(ROOT, "limbus_helper", "data", "limbus_data.json")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)
COLLECTED_AT = "2026-12-29"
REQUEST_DELAY = 0.7  # 요청 사이 간격(초). 사이트에 부담을 주지 않는다.

HANEUK = "https://limbus.haneuk.com"
FUSION_URL = "https://limbustrack.com/ko/fusion"

KEYWORDS = ["화상", "출혈", "진동", "파열", "침잠", "호흡", "충전", "참격", "관통", "타격"]
SINS = ["분노", "색욕", "나태", "탐식", "우울", "오만", "질투"]


def _sleep():
    time.sleep(REQUEST_DELAY)


def fetch_html(url, cache_name, delay=True):
    """URL을 읽어 캐시에 저장하고 HTML 문자열을 돌려준다."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, cache_name + ".html")
    if os.path.isfile(path) and os.path.getsize(path) > 1000:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    last_error = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "ko-KR,ko;q=0.9",
            })
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = resp.read()
            text = data.decode("utf-8", errors="replace")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            if delay:
                _sleep()
            return text
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"fetch 실패 {url}: {last_error}")


# ---------- 공통 HTML 도우미 ----------

def strip_tags(fragment):
    text = re.sub(r"<script.*?</script>", "", fragment, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_mod.unescape(text)
    text = text.replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def rsc_payload(page_html):
    """Next.js RSC flight 문자열을 합쳐 돌려준다."""
    args = re.findall(r"self\.__next_f\.push\((.*?)\)</script>", page_html, re.S)
    chunks = []
    for arg in args:
        try:
            arr = json.loads(arg)
            if isinstance(arr, list) and len(arr) > 1 and isinstance(arr[1], str):
                chunks.append(arr[1])
        except ValueError:
            continue
    return "".join(chunks)


def _parse_href_items(payload, prefix):
    """RSC payload에서 {"href": prefix...} 객체들을 꺼낸다."""
    fixed = payload.replace('"$undefined"', "null")
    dec = json.JSONDecoder()
    items, pos = [], 0
    needle = '{"href":"' + prefix
    while True:
        i = fixed.find(needle, pos)
        if i < 0:
            break
        obj, end = dec.raw_decode(fixed[i:])
        items.append(obj)
        pos = i + end
    return items


# ---------- 목록 파싱 ----------

def parse_gifts_list(page_html):
    payload = rsc_payload(page_html)
    items = _parse_href_items(payload, "/gifts/")
    gifts = []
    for it in items:
        gid = it["href"].rsplit("/", 1)[-1]
        facets = it.get("facets") or {}
        search = it.get("search") or ""
        effect, tags = split_effect_tags(search)
        tier_list = facets.get("tier") or []
        badge = it.get("badge") or ""
        gifts.append({
            "id": gid,
            "name": it.get("title", ""),
            "keyword": facets.get("keyword") or it.get("sub") or "",
            "keywords": derive_keywords(facets.get("keyword") or ""),
            "tier": badge or tier_to_roman(tier_list),
            "tier_num": tier_to_num(tier_list, badge),
            "sin": facets.get("sin") or it.get("sin") or "",
            "recipe_flag": facets.get("recipe"),
            "parts": list(facets.get("part") or []),
            "tags": list(facets.get("tag") or []),
            "pack_count": len(facets.get("pack") or []),
            "effect": effect,
            "search_tags": tags,
            "source": "limbus.haneuk.com",
        })
    names = [g["name"] for g in gifts]
    dups = sorted({n for n in names if names.count(n) > 1})
    if dups:
        print("  [주의] 이름이 겹치는 기프트:", dups[:10])
    return gifts


def tier_to_roman(tier_list):
    table = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "EX": "EX"}
    for t in tier_list or []:
        if str(t).upper() in ("5", "EX"):
            return "EX" if str(t).upper() == "EX" else "V"
    return table.get(str((tier_list or [""])[0]), "")


def tier_to_num(tier_list, badge=""):
    values = [str(v).upper() for v in (tier_list or [])]
    if "EX" in values:
        return 6
    for v in values:
        if v.isdigit():
            return int(v)
    b = (badge or "").upper()
    return {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "EX": 6}.get(b, 0)


def derive_keywords(keyword):
    """기프트 키워드에서 내 덱 주력 키워드(10종)를 뽑는다."""
    if keyword in KEYWORDS:
        return [keyword]
    if keyword == "참격":
        return ["참격"]
    return []


def split_effect_tags(search_text):
    """리스트 검색 문자열에서 효과 본문과 '#태그' 목록을 분리한다."""
    text = str(search_text or "").strip()
    m = re.search(r"\s#\S", text)
    if not m:
        return text, []
    effect = text[:m.start()].strip()
    tags = [t.strip() for t in text[m.start():].split("#") if t.strip()]
    return effect, tags


def parse_events_list(page_html):
    payload = rsc_payload(page_html)
    items = _parse_href_items(payload, "/events/")
    events = []
    for it in items:
        eid = it["href"].rsplit("/", 1)[-1]
        facets = it.get("facets") or {}
        events.append({
            "id": eid,
            "name": it.get("title", ""),
            "origin": facets.get("origin") or "",
            "sub": it.get("sub") or "",
            "gift_names": list(facets.get("giftName") or []),
            "pack_count": len(facets.get("pack") or []),
            "search": it.get("search") or "",
        })
    return events


def parse_fusion_page(page_html):
    """limbustrack.com/ko/fusion — 합성 기프트 60개 (이름·티어·재료·효과)."""
    recipes = []
    # 각 기프트 행: <tr><td><a href="/ko/gifts#gift_000088">진혼</a></td><td>IV</td><td>재료, 재료</td></tr>
    row_re = re.compile(
        r'<tbody class="lp-gift">\s*<tr><td><a href="/ko/gifts#(gift_\d+)">([^<]+)</a></td>'
        r"<td>([^<]*)</td><td>([^<]*)</td></tr>\s*"
        r'<tr class="lp-effect"><td colspan="3"><div class="lp-effect-body">(.*?)</div></td></tr>',
        re.S,
    )
    for m in row_re.finditer(page_html):
        anchor, name, tier, materials, effect_html = m.groups()
        paragraphs = [
            strip_tags(p) for p in re.findall(r"<p>(.*?)</p>", effect_html, re.S)
        ]
        effect = "\n".join(p for p in paragraphs if p)
        ingredients = [x.strip() for x in materials.split(",") if x.strip()]
        recipes.append({
            "name": html_mod.unescape(name).strip(),
            "anchor": anchor,
            "tier": tier.strip(),
            "ingredients": ingredients,
            "effect": effect,
            "source": "limbustrack.com/ko/fusion",
        })
    return recipes


# ---------- 상세 페이지 파싱 ----------

def parse_gift_detail(page_html):
    """기프트 상세의 '합성으로 얻기' 레시피들. [[{id,name}...], ...]

    반환: {"recipes": [조합,...], "mixes": [{"name", "choose", "pool"}]}
    '혼합 A: 아래 중 2개' 같은 묶음(달의 기억)은 mixes로 따로 꺼낸다.
    """
    marker = page_html.find('data-section="합성으로 얻기"')
    if marker < 0:
        return {"recipes": [], "mixes": []}
    end = page_html.find("</section>", marker)
    section = page_html[marker:end if end > 0 else len(page_html)]
    recipes = []
    for li in section.split("<li ")[1:]:
        links = re.findall(
            r'href="/gifts/(\d+)"[^>]*>.*?group-hover:underline">([^<]+)<',
            li,
            re.S,
        )
        if len(links) >= 2:
            recipes.append([{"id": gid, "name": html_mod.unescape(name).strip()}
                            for gid, name in links])
    mixes = []
    starts = [m.start() for m in re.finditer(r'<div><span class="font-medium">', section)]
    for idx, start in enumerate(starts):
        chunk = section[start:starts[idx + 1] if idx + 1 < len(starts) else len(section)]
        label_m = re.search(r'<span class="font-medium">(.*?)</span>', chunk, re.S)
        rest = strip_tags(chunk[:chunk.find('<div class="mt-2')] if '<div class="mt-2' in chunk else chunk)
        choose_m = re.search(r"(\d+)\s*개", rest)
        if not label_m or not choose_m:
            continue
        pool = [{"id": gid, "name": html_mod.unescape(name).strip()}
                for gid, name in re.findall(
                    r'href="/gifts/(\d+)"[^>]*>.*?group-hover:underline">([^<]+)<',
                    chunk, re.S)]
        mixes.append({"name": strip_tags(label_m.group(1)),
                      "choose": int(choose_m.group(1)), "pool": pool})
    return {"recipes": recipes, "mixes": mixes}


def _sin_list(fragment):
    found = re.findall(r'/ui/sin/[a-z]+\.webp[^>]*/>([^<]+)</span>', fragment)
    out = []
    for name in found:
        name = name.strip()
        if name in SINS and name not in out:
            out.append(name)
    return out


def _reward_chips(fragment):
    chips = []
    pattern = re.compile(
        r'<span class="inline-flex flex-wrap items-center gap-x-1 rounded px-1\.5 py-0\.5 '
        r'bg-emerald-500/10 text-emerald-200">.*?'
        r'<a[^>]*href="/gifts/(\d+)"[^>]*>(?:<img[^>]*/>)?([^<]+)</a>',
        re.S,
    )
    for m in pattern.finditer(fragment):
        gid, name = m.group(1), html_mod.unescape(m.group(2)).strip()
        # 칩 바로 앞의 라벨("획득", "전투 승리 시 획득" 등)을 찾는다.
        before = fragment[max(0, m.start() - 260):m.start()]
        labels = re.findall(r'opacity-80">([^<]+)</span>', before)
        label = html_mod.unescape(labels[-1]).strip() if labels else "획득"
        if not any(c["id"] == gid for c in chips):
            chips.append({"id": gid, "name": name, "label": label})
    return chips


def parse_event_detail(page_html, event_id=""):
    """이벤트 상세의 선택지(제목·결과 문구·보상 기프트·속성)를 꺼낸다."""
    marker = page_html.find('data-section="선택지 (')
    if marker < 0:
        return None
    end = page_html.find("</section>", marker)
    section = page_html[marker:end if end > 0 else len(page_html)]
    blocks = section.split('<div class="flow-head"')[1:]
    choices = []
    for block in blocks:
        # 대사(details)는 효과 문구에서 뺀다.
        no_quote = re.sub(r"<details.*?</details>", "", block, flags=re.S)
        head_m = re.search(r'<div class="font-medium text-zinc-100">(.*?)</div>', no_quote, re.S)
        if not head_m:
            continue
        head_html = head_m.group(1)
        num_m = re.search(r">(\d+)</span>", head_html)
        number = int(num_m.group(1)) if num_m else len(choices) + 1
        head_text = strip_tags(head_html)
        title = head_text[len(str(number)):].strip() if head_text.startswith(str(number)) else head_text
        headline = ""
        sky = re.search(r'<div class="mt-0\.5 text-sky-300">(.*?)</div>', no_quote, re.S)
        if sky:
            headline = strip_tags(sky.group(1))
        # 결과 항목(ul li)
        lines = []
        ul = re.search(r'<ul class="mt-1 space-y-1">(.*?)</ul>', no_quote, re.S)
        if ul:
            for li in ul.group(1).split("<li ")[1:]:
                body = li.split(">", 1)[1] if ">" in li else li
                text = strip_tags(re.sub(r'<details.*?</details>', "", body, flags=re.S))
                if text:
                    lines.append(text)
        data_gifts = ""
        dg = re.search(r'data-gifts="([^"]*)"', no_quote)
        if dg:
            data_gifts = dg.group(1)
        gift_ids = [x for x in data_gifts.split() if x]
        rewards = _reward_chips(no_quote)
        quote_m = re.search(r"<details.*?<p[^>]*>(.*?)</p>", block, re.S)
        quote = strip_tags(quote_m.group(1)) if quote_m else ""
        choices.append({
            "n": number,
            "title": title,
            "headline": headline,
            "lines": lines,
            "reward_gift_ids": gift_ids,
            "rewards": rewards,
            "sins": _sin_list(no_quote),
            "quote": quote[:400],
        })
    return {"id": event_id, "choices": choices}


# ---------- 단계 실행 ----------

def _save_raw(name, obj):
    os.makedirs(RAW_DIR, exist_ok=True)
    with open(os.path.join(RAW_DIR, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def _load_raw(name):
    with open(os.path.join(RAW_DIR, name), encoding="utf-8") as f:
        return json.load(f)


def stage_lists():
    gifts_html = fetch_html(HANEUK + "/gifts", "gifts_list")
    _save_raw("gifts_list.json", parse_gifts_list(gifts_html))
    events_html = fetch_html(HANEUK + "/events", "events_list")
    _save_raw("events_list.json", parse_events_list(events_html))
    fusion_html = fetch_html(FUSION_URL, "fusion")
    _save_raw("fusion_list.json", parse_fusion_page(fusion_html))
    _save_raw("meta.json", {
        "collected_at": COLLECTED_AT,
        "haneuk_home": fetch_meta_date(fetch_html(HANEUK + "/", "home")),
    })
    print("lists:", len(_load_raw("gifts_list.json")), "gifts,",
          len(_load_raw("events_list.json")), "events,",
          len(_load_raw("fusion_list.json")), "fusion recipes")


def fetch_meta_date(page_html):
    m = re.search(r"데이터\s*(\d{8})", strip_tags(page_html))
    return m.group(1) if m else ""


def stage_gifts():
    gifts = _load_raw("gifts_list.json")
    targets = [g for g in gifts if g.get("recipe_flag") == "합성으로 얻음"]
    details, failed, mixes = {}, [], {}
    for i, g in enumerate(targets, 1):
        try:
            page = fetch_html(f"{HANEUK}/gifts/{g['id']}", f"gift_{g['id']}")
            parsed = parse_gift_detail(page)
            details[g["id"]] = parsed["recipes"]
            if parsed["mixes"]:
                mixes[g["id"]] = parsed["mixes"]
            print(f"[{i}/{len(targets)}] {g['name']} 레시피 {len(parsed['recipes'])}개"
                  f"{(' · 혼합 ' + str(len(parsed['mixes']))) if parsed['mixes'] else ''}",
                  flush=True)
        except Exception as exc:  # 한 페이지 실패가 전체를 막지 않게
            failed.append({"id": g["id"], "name": g["name"], "error": str(exc)})
            print(f"[{i}/{len(targets)}] 실패 {g['name']}: {exc}", flush=True)
    _save_raw("gift_recipes_haneuk.json", {"recipes": details, "mixes": mixes, "failed": failed})
    print("gifts detail:", len(details), "ok,", len(failed), "failed")


def stage_events():
    events = _load_raw("events_list.json")
    targets = [e for e in events if e.get("origin") == "거울던전"]
    details, failed = {}, []
    for i, e in enumerate(targets, 1):
        try:
            page = fetch_html(f"{HANEUK}/events/{e['id']}", f"event_{e['id']}")
            parsed = parse_event_detail(page, e["id"])
            if parsed is None:
                failed.append({"id": e["id"], "name": e["name"], "error": "선택지 없음"})
            else:
                details[e["id"]] = parsed
            if i % 10 == 0 or i == len(targets):
                print(f"[{i}/{len(targets)}] 누적 성공 {len(details)} 실패 {len(failed)}", flush=True)
        except Exception as exc:
            failed.append({"id": e["id"], "name": e["name"], "error": str(exc)})
            print(f"[{i}/{len(targets)}] 실패 {e['name']}: {exc}", flush=True)
    _save_raw("event_details.json", {"events": details, "failed": failed})
    print("events detail:", len(details), "ok,", len(failed), "failed")


def stage_build():
    gifts = _load_raw("gifts_list.json")
    events_list = _load_raw("events_list.json")
    fusion = _load_raw("fusion_list.json")
    gift_recipes = _load_raw("gift_recipes_haneuk.json")
    event_details = _load_raw("event_details.json")
    meta = _load_raw("meta.json") if os.path.isfile(os.path.join(RAW_DIR, "meta.json")) else {}

    gift_by_id = {g["id"]: g for g in gifts}
    gift_by_name = {}
    for g in gifts:
        gift_by_name.setdefault(g["name"], g)
    names_found = {g["name"] for g in gifts}

    # ---- 합성 레시피: haneuk 상세(재료 조합 여러 개 가능) + limbustrack 60개 ----
    recipes_by_result = {}
    for gid, alternatives in gift_recipes.get("recipes", {}).items():
        g = gift_by_id.get(gid)
        if not g or not alternatives:
            continue
        for alt in alternatives:
            ingredients = alt[:-1]
            result = alt[-1]
            entry = {
                "result": result["name"],
                "result_id": result["id"],
                "tier": g["tier"],
                "keyword": g["keyword"],
                "ingredients": [x["name"] for x in ingredients],
                "ingredient_ids": [x["id"] for x in ingredients],
                "source": "limbus.haneuk.com",
            }
            recipes_by_result.setdefault(result["name"], {"result": result["name"],
                                                          "result_id": result["id"],
                                                          "tier": g["tier"],
                                                          "keyword": g["keyword"],
                                                          "alternatives": []})
            recipes_by_result[result["name"]]["alternatives"].append({
                "ingredients": entry["ingredients"],
                "ingredient_ids": entry["ingredient_ids"],
            })

    # '혼합 A: 아래 중 2개' 같은 묶음 레시피(달의 기억)
    for gid, mix_list in (gift_recipes.get("mixes") or {}).items():
        g = gift_by_id.get(gid)
        if not g:
            continue
        node = recipes_by_result.setdefault(g["name"], {
            "result": g["name"], "result_id": g["id"], "tier": g["tier"],
            "keyword": g["keyword"], "alternatives": [],
        })
        for mix in mix_list:
            node["alternatives"].append({
                "mix": True,
                "label": f"{mix['name']} (아래 중 {mix['choose']}개)",
                "choose": mix["choose"],
                "ingredients": [x["name"] for x in mix["pool"]],
                "ingredient_ids": [x["id"] for x in mix["pool"]],
                "source": "limbus.haneuk.com",
            })

    # limbustrack 레시피(결과 이름 기준)와 대조한다.
    lt_by_result = {}
    for r in fusion:
        lt_by_result[r["name"]] = r
    for name, r in lt_by_result.items():
        node = recipes_by_result.get(name)
        if node is None:
            g = gift_by_name.get(name)
            node = {
                "result": name,
                "result_id": g["id"] if g else "",
                "tier": (g["tier"] if g else r["tier"]),
                "keyword": (g["keyword"] if g else ""),
                "alternatives": [],
            }
            recipes_by_result[name] = node
        ings = list(r["ingredients"])
        existing = [sorted(a["ingredients"]) for a in node["alternatives"]]
        if sorted(ings) not in existing:
            node["alternatives"].append({
                "ingredients": ings,
                "ingredient_ids": [gift_by_name[n]["id"] if n in gift_by_name else ""
                                   for n in ings],
                "source": "limbustrack.com/ko/fusion",
            })
        node["limbustrack_effect"] = r.get("effect", "")
        node["materials_verified"] = all(
            all(n in names_found for n in alt["ingredients"])
            for alt in node["alternatives"]
        )

    recipes = sorted(recipes_by_result.values(), key=lambda r: (r["tier"], r["result"]))

    # 재료 기프트에 '이 레시피의 재료' 표시용 역참조를 넣는다.
    material_of = {}
    for r in recipes:
        for alt in r["alternatives"]:
            for ings in alt["ingredients"]:
                material_of.setdefault(ings, [])
                if r["result"] not in material_of[ings]:
                    material_of[ings].append(r["result"])
    for g in gifts:
        g["material_of"] = sorted(material_of.get(g["name"], []))
        g["is_fusion_result"] = g["name"] in recipes_by_result
        g["universal"] = (g["keyword"] == "범용")

    # ---- 이벤트 ----
    events = []
    details = event_details.get("events", {})
    for e in events_list:
        if e.get("origin") != "거울던전":
            continue
        detail = details.get(e["id"])
        choices = []
        if detail:
            for c in detail.get("choices", []):
                rewards = []
                for rid in c.get("reward_gift_ids", []):
                    rg = gift_by_id.get(rid)
                    if rg:
                        rewards.append({
                            "id": rg["id"], "name": rg["name"], "tier": rg["tier"],
                            "tier_num": rg["tier_num"], "keyword": rg["keyword"],
                        })
                # 칩에만 있고 data-gifts에 없는 것 보완
                seen = {r["id"] for r in rewards}
                for chip in c.get("rewards", []):
                    if chip["id"] not in seen and chip["id"] in gift_by_id:
                        rg = gift_by_id[chip["id"]]
                        rewards.append({
                            "id": rg["id"], "name": rg["name"], "tier": rg["tier"],
                            "tier_num": rg["tier_num"], "keyword": rg["keyword"],
                        })
                choices.append({
                    "n": c["n"],
                    "title": c["title"],
                    "headline": c["headline"],
                    "lines": c["lines"],
                    "rewards": rewards,
                    "sins": c["sins"],
                    "quote": c.get("quote", ""),
                })
        events.append({
            "id": e["id"],
            "name": e["name"],
            "origin": e["origin"],
            "pack_count": e["pack_count"],
            "reward_names": e["gift_names"],
            "search_text": (e.get("search") or "")[:600],
            "choices": choices,
            "detail_ok": detail is not None,
        })

    payload = {
        "schema_version": 1,
        "game": "림버스 컴퍼니 (Limbus Company)",
        "data_date": "2026-12-24",
        "data_date_label": "단테의 달의기억 데이터 20261224 기준 (2026-12-24 패치)",
        "collected_at": COLLECTED_AT,
        "sources": [
            {
                "name": "단테의 달의기억 (limbus.haneuk.com)",
                "url": "https://limbus.haneuk.com/",
                "pages": ["/gifts", "/gifts/<id> (합성으로 얻는 기프트 상세)",
                          "/events", "/events/<id> (거울던전 이벤트 상세)"],
                "data_date": "2026-12-24",
                "note": "비공식 팬 사이트. 게임 이미지·텍스트 권리는 Project Moon.",
            },
            {
                "name": "림버스 거울 수첩 (limbustrack.com)",
                "url": FUSION_URL,
                "pages": ["/ko/fusion"],
                "note": "합성 기프트 목록 레시피 60개 대조용.",
            },
        ],
        "unverified": [
            "haneuk 이벤트 301개 중 거울던전 출처 180개만 수집. 스토리(64)·기타(57) 이벤트 선택지는 미수집.",
            "합성 레시피는 haneuk 상세 페이지에 표시된 재료 조합을 그대로 옮긴 것. 게임 내 실제 합성 UI와 최종 대조는 미확인.",
            "이벤트 선택지의 '인격 판정' 문구는 페이지에 적힌 속성·조건 텍스트를 그대로 저장한 것이며, 점수 해석은 헬퍼의 규칙(advisor.py).",
        ],
        "keywords": KEYWORDS,
        "sins": SINS,
        "gifts": gifts,
        "recipes": recipes,
        "events": events,
        "stats": {
            "gifts_total": len(gifts),
            "gifts_with_effect": sum(1 for g in gifts if g["effect"]),
            "gifts_fusion_result_flag": sum(1 for g in gifts if g.get("recipe_flag") == "합성으로 얻음"),
            "gifts_fusion_material_flag": sum(1 for g in gifts if g.get("recipe_flag") == "합성 재료"),
            "recipes_total": len(recipes),
            "recipes_limbustrack_total": len(fusion),
            "recipes_with_ingredients": sum(1 for r in recipes if r["alternatives"]),
            "recipe_alternatives_total": sum(len(r["alternatives"]) for r in recipes),
            "events_total_in_source": len(events_list),
            "events_collected": len(events),
            "events_with_choices": sum(1 for e in events if e["choices"]),
            "event_choices_total": sum(len(e["choices"]) for e in events),
            "event_gift_details_failed": len(gift_recipes.get("failed", [])),
            "event_details_failed": len(event_details.get("failed", [])),
        },
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    # PyInstaller EXE에서 --add-data가 빠져도 동작하도록 같은 JSON을 모듈에 심는다.
    bundle_path = os.path.join(os.path.dirname(OUT_PATH), "..", "data_bundle.py")
    bundle_path = os.path.normpath(bundle_path)
    bundled_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    with open(bundle_path, "w", encoding="utf-8") as f:
        f.write('"""limbus_data.json을 그대로 심어 둔 번들 (자동 생성 — scripts/fetch_data.py).\n\n'
                'JSON 파일이 없거나 못 읽을 때의 폴백입니다. 직접 고치지 마세요.\n"""\n\n')
        f.write("import json\n\nDATA_JSON = " + repr(bundled_text) + "\nDATA_JSON\n")
    print("wrote", OUT_PATH, os.path.getsize(OUT_PATH), "bytes")
    print("wrote", bundle_path, os.path.getsize(bundle_path), "bytes")
    print(json.dumps(payload["stats"], ensure_ascii=False, indent=1))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", default="all",
                        choices=["lists", "gifts", "events", "build", "all"])
    args = parser.parse_args()
    stages = ["lists", "gifts", "events", "build"] if args.stage == "all" else [args.stage]
    for stage in stages:
        fn = {"lists": stage_lists, "gifts": stage_gifts,
              "events": stage_events, "build": stage_build}[stage]
        print(f"== stage: {stage} ==", flush=True)
        fn()


if __name__ == "__main__":
    main()
