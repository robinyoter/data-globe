"""Build public/data/universities.json: the 100 largest university endowments, placed at
the campus city (or, for a university system, the city of its headquarters).

List:   data-src/universities_endowment.csv - the user's table (rank, name, country,
        endowment in $B; US figures from institutional reporting and NACUBO, Oxford /
        Cambridge / NUS from their own disclosures).
Places: Wikidata - the institution (searched by name, see SEARCH_AS for funds and
        systems) -> headquarters (P159) or "located in" (P131), rolled up to the city.

Usage (from the project root):
    python -I scripts/build_universities.py            # uses cached answers in data-raw/universities/
    python -I scripts/build_universities.py --refresh  # re-query Wikidata
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import COUNTRY_ALIASES, USER_AGENT, WD_API, Cities, http_json, km, qid, sparql  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data-src" / "universities_endowment.csv"
RAW = ROOT / "data-raw" / "universities"
OUT = ROOT / "public" / "data" / "universities.json"

COUNTRY = {"USA": "United States", "UK": "United Kingdom"}

# Funds and systems -> the institution to look up. "|hint" must appear in the
# Wikidata description of the right hit (several Trinity Universities exist).
SEARCH_AS = {
    "University of California Regents": "University of California|system",
    "King Abdullah University of Science and Technology (KAUST)": "King Abdullah University of Science and Technology",
    "University of Wisconsin Foundation": "University of Wisconsin–Madison",
    "UCLA Foundation": "University of California, Los Angeles",
    "Indiana University Foundation": "Indiana University Bloomington",
    "University of California San Francisco": "University of California, San Francisco",
    "UC Berkeley Foundation": "University of California, Berkeley",
    "University of Illinois & Foundations": "University of Illinois Urbana-Champaign",
    "University of Colorado Foundation": "University of Colorado Boulder",
    "Tsinghua University Education Foundation": "Tsinghua University",
    "University of Florida Foundation": "University of Florida",
    "University of Kansas Endowment Association": "University of Kansas",
    "University of Sydney Long-Term Fund": "University of Sydney",
    "UT Southwestern Medical Center": "University of Texas Southwestern Medical Center",
    "University System of Maryland Foundation": "University System of Maryland",
    "University of Georgia & Related Foundations": "University of Georgia",
    "University of California San Diego": "University of California, San Diego",
    "Virginia Tech Foundation": "Virginia Tech",
    "University of Iowa & Foundations": "University of Iowa",
    "University of Nebraska": "University of Nebraska system",
    "Trinity University": "Trinity University|San Antonio",
    "Saint Louis University": "Saint Louis University|Missouri",
    "Ohio State University": "Ohio State University|Columbus",
}
# Where the "located in" chain lands on a state, county or the wrong campus, the
# main campus city is set here (Wikidata descriptions / campus articles).
# name -> (city, lat, lon)
PLACE_FIX = {
    "University of California Regents": ("Oakland", 37.8044, -122.2712),  # UC Office of the President
    "University of Notre Dame": ("Notre Dame", 41.7056, -86.2353),  # chain stops at "Indiana"
    "King Abdullah University of Science and Technology (KAUST)": ("Thuwal", 22.3095, 39.1049),  # not Jeddah, ~80 km south
    "Pennsylvania State University": ("State College", 40.7982, -77.8599),  # University Park campus
    "University of Wisconsin Foundation": ("Madison", 43.0731, -89.4012),
    "California Institute of Technology": ("Pasadena", 34.1378, -118.1253),
    "University of Illinois & Foundations": ("Urbana-Champaign", 40.1020, -88.2272),
    "Virginia Commonwealth University": ("Richmond", 37.5407, -77.4360),
    "George Washington University": ("Washington, D.C.", 38.8997, -77.0486),  # Foggy Bottom, not the Loudoun campus
    "Tufts University": ("Medford", 42.4075, -71.1190),
    "Rutgers University": ("New Brunswick", 40.5008, -74.4474),
    "University of Georgia & Related Foundations": ("Athens", 33.9480, -83.3773),
    "Texas State University System": ("Austin", 30.2672, -97.7431),  # system office
}

# Names shown on the map card (the table's own name is kept for funds that are institutions).
DISPLAY = {
    "University of California Regents": "University of California (система)",
    "UCLA Foundation": "UCLA",
    "UC Berkeley Foundation": "UC Berkeley",
}
INSTITUTION = re.compile(r"universit|college|institut|school|academ|system|medical center", re.I)

ITEM_QUERY = """
SELECT ?item ?hq ?in ?coord ?ccl ?inception ?logo ?img ?wiki WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item wdt:P159 ?hq }}
  OPTIONAL {{ ?item wdt:P131 ?in }}
  OPTIONAL {{ ?item wdt:P625 ?coord }}
  OPTIONAL {{ ?item wdt:P17 ?cc . ?cc rdfs:label ?ccl FILTER(lang(?ccl) = "en") }}
  OPTIONAL {{ ?item wdt:P571 ?inception }}
  OPTIONAL {{ ?item wdt:P154 ?logo }}
  OPTIONAL {{ ?item wdt:P18 ?img }}
  OPTIONAL {{ ?wiki schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> }}
}}
"""


def search(name: str) -> list[dict]:
    params = urllib.parse.urlencode({"action": "wbsearchentities", "search": name, "language": "en",
                                     "type": "item", "limit": 10, "format": "json"})
    req = urllib.request.Request(f"{WD_API}?{params}", headers={"User-Agent": USER_AGENT})
    res = http_json(req, 60)
    time.sleep(0.5)
    return [{"id": r["id"], "label": r.get("label", ""), "desc": r.get("description", "")} for r in res.get("search", [])]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    with SRC.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    print(f"Table: {len(rows)} institutions")

    # ---- name -> Wikidata item -------------------------------------------------------
    search_path = RAW / "wd_search.json"
    found: dict[str, list[dict]] = json.loads(search_path.read_text(encoding="utf-8")) if search_path.exists() and not args.refresh else {}
    chosen: dict[str, str] = {}
    for r in rows:
        query, _, hint = SEARCH_AS.get(r["name"], r["name"]).partition("|")
        if query not in found:
            found[query] = search(query)
            search_path.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
        hits = [h for h in found[query] if INSTITUTION.search(h["desc"]) or INSTITUTION.search(h["label"])]
        if hint:
            hits = [h for h in hits if hint.lower() in h["desc"].lower()] or hits
        if hits:
            chosen[r["name"]] = hits[0]["id"]
        else:
            print(f"  no Wikidata item for {r['name']!r}")

    items_path = RAW / "wd_items.json"
    rows_wd = json.loads(items_path.read_text(encoding="utf-8")) if items_path.exists() and not args.refresh else []
    have = {qid(r["item"]["value"]) for r in rows_wd}
    todo = sorted(set(chosen.values()) - have)
    if todo:
        rows_wd += sparql(ITEM_QUERY.format(values=" ".join(f"wd:{q}" for q in todo)))
        items_path.write_text(json.dumps(rows_wd, ensure_ascii=False), encoding="utf-8")
    items: dict[str, dict] = {}
    for r in rows_wd:
        it = items.setdefault(qid(r["item"]["value"]), {"hq": None, "in": None, "cc": [], "year": None, "logo": None, "img": None, "wiki": None})
        for k in ("hq", "in"):
            if k in r and not it[k]:
                it[k] = qid(r[k]["value"])
        if "ccl" in r:
            c = COUNTRY_ALIASES.get(r["ccl"]["value"], r["ccl"]["value"])
            if c not in it["cc"]:
                it["cc"].append(c)
        y = r.get("inception", {}).get("value", "")[:4]
        if y.isdigit():  # several inception dates (refoundings, mergers): keep the earliest
            it["year"] = min(it["year"] or 9999, int(y))
        for k in ("logo", "img"):
            if k in r and not it[k]:
                it[k] = r[k]["value"].replace("http://", "https://", 1) + "?width=160"
        if "wiki" in r:
            it["wiki"] = r["wiki"]["value"]

    cities = Cities(RAW, args.refresh)
    cities.load({q for it in items.values() for q in (it["hq"], it["in"]) if q} | set(items))

    places: list[dict] = []
    place_idx: dict[str, int] = {}
    unis, missing = [], []
    for r in rows:
        country = COUNTRY.get(r["country"], r["country"])
        q = chosen.get(r["name"])
        it = items.get(q, {}) if q else {}
        rec = {
            "r": int(r["rank"]),
            "n": DISPLAY.get(r["name"], r["name"]),
            "e": float(r["endowment_bn_usd"]),
            "c": country,
            "y": it.get("year"),
            "p": None,
        }
        if it.get("logo") or it.get("img"):
            rec["img"] = it.get("logo") or it.get("img")
        if it.get("wiki"):
            rec["w"] = it["wiki"]
        city = None
        for start in (it.get("hq"), it.get("in"), q):
            if start and (city := cities.city(start)):
                break
        if it and it["cc"] and country not in it["cc"]:
            print(f"  country mismatch for {r['name']}: table {country}, Wikidata {it['cc']} - check the match")
        if r["name"] in PLACE_FIX:
            name, lat, lon = PLACE_FIX[r["name"]]
            city = {"key": f"fix:{name}|{country}", "name": name, "ll": [lat, lon]}
        if city:
            # The same city reached two ways (a fix and a Wikidata item) is one point.
            same = next((i for i, pl in enumerate(places) if pl["n"] == city["name"] and pl["c"] == country
                         and km((pl["lat"], pl["lon"]), city["ll"]) < 30), None)
            if city["key"] not in place_idx:
                if same is not None:
                    place_idx[city["key"]] = same
                else:
                    place_idx[city["key"]] = len(places)
                    places.append({"n": city["name"], "c": country,
                                   "lat": round(city["ll"][0], 4), "lon": round(city["ll"][1], 4)})
            rec["p"] = place_idx[city["key"]]
        else:
            missing.append(r["name"])
        unis.append(rec)

    result = {
        "source": "Endowment table supplied by the user (NACUBO / institutional disclosures); locations from Wikidata",
        "generated": time.strftime("%Y-%m-%d"),
        "places": places,
        "universities": unis,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(unis)} institutions, {len(places)} cities")
    print("Not located:", missing)


if __name__ == "__main__":
    main()
