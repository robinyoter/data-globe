"""Build public/data/billionaires.json: Forbes' World's Billionaires at the city they live in.

List:   Forbes "The World's Billionaires" (forbes.com/billionaires), from the JSON the list
        page loads: rank, net worth, source of wealth, city / state / country of residence.
Places: the residence city Forbes names, found as a Wikipedia article ("Palm Beach, Florida",
        "Kunshan, China", "Kunshan") with its coordinates; Wikidata confirms the country.
        Billionaires without a city - Forbes leaves it blank or names only a region
        ("Hertfordshire", "Moscow region") - stay off the map and out of the file.

Usage (from the project root):
    python -I scripts/build_billionaires.py            # uses the cache in data-raw/billionaires/
    python -I scripts/build_billionaires.py --refresh  # re-download
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import (  # noqa: E402
    COUNTRY_ALIASES, USER_AGENT, batched, fold_nearby, http_json, point, qid, wp,
)

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "billionaires"
OUT = ROOT / "public" / "data" / "billionaires.json"
YEAR = 2026
FORBES_URL = (f"https://www.forbes.com/forbesapi/person/billionaires/{YEAR}/position/true.json?limit=5000"
              "&fields=rank,uri,personName,finalWorth,city,state,country,countryOfCitizenship,source,"
              "industries,gender,age,selfMade")

# Forbes names a region, an island or a whole territory here, not a city: no city, so not on the map.
NOT_A_CITY = {
    "Gloucestershire", "Hertfordshire", "Lower-Saxony", "Merseyside", "Nottinghamshire", "New South Wales",
    "Selangor", "Thurgau", "Kanton Schwyz", "Moscow region", "Marin County", "Hokkaido", "Gran Canaria",
    "Isle of Man", "Turks and Caicos Islands", "Grand Cayman", "Kauai", "San Juan Islands", "Chang Hwa County",
    "Yunlin", ("Kent", "United Kingdom"), ("Surrey", "United Kingdom"), ("Rutland", "United Kingdom"),
    ("Victoria", "Australia"), ("St. John", "United States"),  # the island in the U.S. Virgin Islands
    # No such place in California / two of that name there: the city is not known.
    ("Mount View", "United States"), ("Monte Vista", "United States"),
}
# Forbes spelling -> the Wikipedia article (or Wikidata item): misspellings, namesakes, stray
# qualifiers. Namesakes are settled by where the family business is.
TITLE = {
    ("Allendorf", "Germany"): "Allendorf (Eder)",  # Viessmann
    ("Battenberg", "Germany"): "Battenberg (Eder)",  # Viessmann, next to Allendorf
    ("Bedford", "United States"): "Bedford (town), New York",
    ("Blomberg", "Germany"): "Blomberg, North Rhine-Westphalia",  # Phoenix Contact
    ("Braine L'Alleud", "Belgium"): "Braine-l'Alleud",
    ("Casette D'Ete", "Italy"): "Q3661732",  # frazione of Sant'Elpidio a Mare (Tod's)
    ("Castellon", "Spain"): "Castellón de la Plana",
    ("Cataguazes, MG", "Brazil"): "Cataguases",
    ("Ceský Sternberk", "Czech Republic"): "Český Šternberk",
    ("Chesereux", "Switzerland"): "Chéserex",
    ("Chiba", "Japan"): "Chiba (city)",  # "Chiba, Japan" is the prefecture
    ("Chihuahua", "Mexico"): "Chihuahua, Chihuahua",
    ("Fukuoka", "Japan"): "Fukuoka",  # "Fukuoka, Japan" is the prefecture
    ("Luxembourg", "Luxembourg"): "Luxembourg City",
    ("Ras Al Khaimah", "United Arab Emirates"): "Ras Al Khaimah (city)",  # not the emirate
    ("Dalkeith", "Australia"): "Dalkeith, Western Australia",
    ("Erdos", "China"): "Ordos City",
    ("Grijo", "Portugal"): "Grijó (Vila Nova de Gaia)",
    ("Gruenwald", "Germany"): "Grünwald, Bavaria",
    ("Herzliya Pituach", "Israel"): "Herzliya Pituah",
    ("Heshan", "China"): "Heshan, Guangdong",
    ("Ihara City", "Japan"): "Ibara, Okayama",  # Rorze founder; Rorze is in Fukuyama, next to Ibara
    ("Jeju", "South Korea"): "Jeju City",
    ("Jinjiang", "China"): "Jinjiang, Fujian",
    ("Klaugi", "Latvia"): "Lazdona Parish",  # Klaugi manor is in Lazdona parish
    ("Kverva", "Norway"): "Q19378559",  # settlement in Frøya (SalMar)
    ("Landsberg", "Germany"): "Landsberg am Lech",  # Rational AG, as the other Meisters
    ("Laval", "France"): "Laval, Mayenne",  # Lactalis
    ("Lin'an", "China"): "Lin'an, Hangzhou",
    ("Little Jackson Hole", "United States"): "Bondurant, Wyoming",  # Ricketts' name for Bondurant
    ("London, Suffolk", "United Kingdom"): "London",
    ("Luzerne", "Switzerland"): "Lucerne",
    ("Nanyang", "China"): "Nanyang, Henan",  # Muyuan Foods
    ("Necker Island", "British Virgin Islands"): "Necker Island (British Virgin Islands)",
    ("Neustadt", "Germany"): "Neustadt (Wied)",  # Wirtgen, next to Windhagen
    ("Newmarket", "United Kingdom"): "Newmarket, Suffolk",
    ("Portolo Valley", "United States"): "Portola Valley, California",
    ("Pujols", "France"): "Pujols, Lot-et-Garonne",  # GiFi, Villeneuve-sur-Lot
    ("Qidong", "China"): "Qidong, Jiangsu",  # Jiejie Microelectronics
    ("Rechterfeld", "Germany"): "Q1388359",  # PHW, a village of Visbek
    ("Saint-Denis-Bovesse", "Belgium"): "La Bruyère, Belgium",  # Saint-Denis and Bovesse are its villages
    ("Schwanau", "Germany"): "Schwanau, Baden-Württemberg",  # Herrenknecht
    ("Selters", "Germany"): "Selters (Westerwald)",  # Schütz
    ("St. Brelade, Jersey", "United Kingdom"): "St Brelade",
    ("Taizhou", "China"): "Taizhou, Zhejiang",  # Huahai Pharmaceutical
    ("Tawau, Sabah", "Malaysia"): "Tawau",
    ("Verkhniaya Pyshma", "Russia"): "Verkhnyaya Pyshma",
    ("Vinderhout", "Belgium"): "Q1841810",  # Vinderhoute
    ("Windsor", "Canada"): "Windsor, Ontario",  # Zekelman
    ("Yichun", "China"): "Yichun, Jiangxi",  # Wanguo Gold, Yifeng county
    ("Zhaoyuan", "China"): "Zhaoyuan, Shandong",  # Linglong Tire
}
# Forbes country -> the country names Wikidata may give (P17) for a place there.
COUNTRY_EQ = {
    "Hong Kong": {"Hong Kong", "China"},
    "Macau": {"Macau", "China"},
    "Czechia": {"Czechia", "Czech Republic"},
    "Bahamas": {"The Bahamas", "Bahamas"},
    "Guernsey": {"Guernsey", "United Kingdom"},
    "Jersey": {"Jersey", "United Kingdom"},
    "Cayman Islands": {"Cayman Islands", "United Kingdom"},
    "British Virgin Islands": {"British Virgin Islands", "United Kingdom"},
    "Bermuda": {"Bermuda", "United Kingdom"},
    "Eswatini (Swaziland)": {"Eswatini"},
    "United Kingdom": {"United Kingdom", "Jersey", "Guernsey"},
}
CITY_STATES = {"Singapore", "Hong Kong", "Monaco", "Macau", "Luxembourg"}
COUNTRY_NAME = {"Eswatini (Swaziland)": "Eswatini"}
US_TERRITORIES = {"Puerto Rico", "U.S. Virgin Islands", "Guam"}
# Article title -> the name on the map.
DISPLAY = {"Arlington County": "Arlington", "Ordos City": "Ordos", "Jeju City": "Jeju", "Lazdona Parish": "Lazdona",
           "Luxembourg City": "Luxembourg", "New York City": "New York"}
SETTLEMENT = re.compile(r"city|town|village|municipal|borough|settlement|census|hamlet|commun|comune|capital|"
                        r"community|metropolis|suburb|neighbo|locality|urban|place|frazione|parish|quarter|"
                        r"section|seat|Ortsteil|council|mukim|business district", re.I)

WD_QUERY = """
SELECT ?item ?coord ?pop ?ccl ?tl ?label WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item rdfs:label ?label FILTER(lang(?label) = "en") }}
  OPTIONAL {{ ?item wdt:P625 ?coord }}
  OPTIONAL {{ ?item wdt:P1082 ?pop }}
  OPTIONAL {{ ?item wdt:P17 ?cc . ?cc rdfs:label ?ccl FILTER(lang(?ccl) = "en") }}
  OPTIONAL {{ ?item wdt:P31 ?t . ?t rdfs:label ?tl FILTER(lang(?tl) = "en") }}
}}
"""


def fetch_forbes() -> list[dict]:
    req = urllib.request.Request(FORBES_URL, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    return http_json(req)


def clean_city(city: str) -> str:
    c = " ".join(city.split()).strip(" ,")
    return c.title() if c.islower() else c


def is_qid(t: str) -> bool:
    return bool(re.fullmatch(r"Q\d+", t))


def no_city(city: str, country: str) -> bool:
    return not city or city in NOT_A_CITY or (city, country) in NOT_A_CITY


def titles_for(city: str, state: str, country: str) -> list[str]:
    if (city, country) in TITLE:
        return [TITLE[(city, country)]]
    if country == "United States" and state:
        return [f"{city}, {state}", city]
    if country in CITY_STATES:
        return [city]
    return [f"{city}, {country}", city]


def resolve_titles(titles: list[str], cache: dict) -> None:
    """Wikipedia: title -> {'page', 'll', 'qid', 'disambig'}; redirects followed."""
    todo = [t for t in titles if t not in cache and not is_qid(t)]
    for n in range(0, len(todo), 50):
        batch = todo[n: n + 50]
        print(f"  wikipedia {n + len(batch)}/{len(todo)}")
        res = wp({"action": "query", "titles": "|".join(batch), "redirects": 1, "prop": "coordinates|pageprops",
                  "ppprop": "wikibase_item|disambiguation", "coprimary": "primary"})
        q = res.get("query", {})
        normalized = {x["from"]: x["to"] for x in q.get("normalized", [])}
        redirects = {x["from"]: x["to"] for x in q.get("redirects", [])}
        pages = {p["title"]: p for p in q.get("pages", [])}
        for t in batch:
            t2 = normalized.get(t, t)
            t2 = redirects.get(t2, t2)
            pg = pages.get(t2, {})
            if not pg or pg.get("missing") or pg.get("invalid"):
                cache[t] = None
                continue
            pp = pg.get("pageprops", {})
            co = (pg.get("coordinates") or [None])[0]
            cache[t] = {"page": pg["title"], "ll": [co["lat"], co["lon"]] if co else None,
                        "qid": pp.get("wikibase_item"), "disambig": "disambiguation" in pp}


def load_items(qids: list[str], cache: dict) -> None:
    todo = sorted(set(qids) - set(cache))
    if not todo:
        return
    for r in batched(WD_QUERY, todo, 150, "wikidata"):
        it = cache.setdefault(qid(r["item"]["value"]), {"ll": None, "pop": 0, "cc": [], "types": []})
        if "label" in r:
            it["name"] = r["label"]["value"]
        if "coord" in r and not it["ll"]:
            it["ll"] = point(r["coord"]["value"])
        if "pop" in r:
            try:
                it["pop"] = max(it["pop"], float(r["pop"]["value"]))
            except ValueError:
                pass
        if "ccl" in r:
            c = COUNTRY_ALIASES.get(r["ccl"]["value"], r["ccl"]["value"])
            if c not in it["cc"]:
                it["cc"].append(c)
        if "tl" in r and r["tl"]["value"] not in it["types"]:
            it["types"].append(r["tl"]["value"])
    for q in todo:
        cache.setdefault(q, {"ll": None, "pop": 0, "cc": [], "types": []})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)

    src = RAW / f"forbes_{YEAR}.json"
    if args.refresh or not src.exists():
        src.write_text(json.dumps(fetch_forbes(), ensure_ascii=False), encoding="utf-8")
    people = json.loads(src.read_text(encoding="utf-8"))["personList"]["personsLists"]
    people.sort(key=lambda p: (p["rank"], -p["finalWorth"], p["personName"]))
    print(f"Forbes {YEAR}: {len(people)} billionaires")

    for p in people:
        p["_city"] = clean_city(p.get("city") or "")
    with_city = [p for p in people if not no_city(p["_city"], p.get("country") or "")]
    blank = [p for p in people if not p["_city"]]
    print(f"  {len(blank)} with no city, {len(people) - len(with_city) - len(blank)} with a region or an unknown place")

    keys = sorted({(p["_city"], p.get("state") or "", p.get("country") or "") for p in with_city})
    wp_path = RAW / "wp_titles.json"
    titles = json.loads(wp_path.read_text(encoding="utf-8")) if wp_path.exists() and not args.refresh else {}
    resolve_titles(sorted({t for k in keys for t in titles_for(*k)}), titles)
    wp_path.write_text(json.dumps(titles, ensure_ascii=False), encoding="utf-8")

    wd_path = RAW / "wd_items.json"
    items = json.loads(wd_path.read_text(encoding="utf-8")) if wd_path.exists() and not args.refresh else {}
    load_items([v["qid"] for v in titles.values() if v and v.get("qid")] + [t for t in TITLE.values() if is_qid(t)], items)
    wd_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    def locate(city: str, state: str, country: str) -> dict | None:
        want = COUNTRY_EQ.get(country, {country})
        for t in titles_for(city, state, country):
            hit = {"page": "", "ll": None, "qid": t, "disambig": False} if is_qid(t) else titles.get(t)
            if not hit or hit["disambig"]:
                continue
            it = items.get(hit.get("qid") or "", {})
            ll = hit["ll"] or it.get("ll")
            if ll and set(it.get("cc", [])) & want:
                return {"key": hit.get("qid") or hit["page"], "page": hit["page"] or it.get("name") or city,
                        "ll": ll, "types": it.get("types", [])}
        return None

    places: list[dict] = []
    idx: dict[str, int] = {}
    loc_of: dict[tuple, dict | None] = {k: locate(*k) for k in keys}
    out, missing = [], []
    for p in with_city:
        k = (p["_city"], p.get("state") or "", p.get("country") or "")
        loc = loc_of[k]
        if not loc:
            missing.append(k)
            continue
        if loc["key"] not in idx:
            idx[loc["key"]] = len(places)
            name = re.sub(r"\s*\(.*\)$", "", loc["page"].split(",")[0]).strip()
            country = p.get("country") or ""
            if country == "United States" and p.get("state") in US_TERRITORIES:  # as on the other layers
                country = p["state"]
            places.append({"n": DISPLAY.get(name, name), "c": COUNTRY_NAME.get(country, country),
                           "lat": round(loc["ll"][0], 4), "lon": round(loc["ll"][1], 4)})
        out.append({
            "r": p["rank"],
            "n": p["personName"].strip(),
            "u": p["uri"],
            "w": round(p["finalWorth"] / 1000, 2),  # $B
            "s": (p.get("source") or "").strip(),
            "a": p.get("age"),
            "sm": 1 if p.get("selfMade") else 0,
            "p": idx[loc["key"]],
        })

    # For review: matches whose Wikidata classes name no kind of settlement (a county, a region,
    # an island). The ones kept on purpose: Brussels, Ezulwini Valley, Necker and Paradise Island.
    for k, loc in sorted((k, v) for k, v in loc_of.items() if v):
        if not any(SETTLEMENT.search(t) for t in loc["types"]):
            print("  check:", k, "->", loc["page"], loc["types"][:4])

    if missing:
        print(f"NOT LOCATED ({len(set(missing))} cities):")
        for k in sorted(set(missing)):
            print("  ", k, "->", [(t, titles.get(t)) for t in titles_for(*k)])
        sys.exit(1)

    # Neighbours closer than 10 km become one point (Atherton into Palo Alto); each person
    # keeps the town Forbes gives when it is not the point's name.
    own = [places[r["p"]]["n"] for r in out]
    places = fold_nearby(places, out)
    for r, name in zip(out, own):
        if places[r["p"]]["n"] != name:
            r["ct"] = name
    OUT.write_text(json.dumps({"source": f"Forbes, The World's Billionaires {YEAR}; city coordinates from Wikipedia",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "people": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} billionaires, {len(places)} cities")


if __name__ == "__main__":
    main()
