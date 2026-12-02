"""Build public/data/metro.json: the world's metro systems, at their city.

List:   en.wikipedia "List of metro systems", its main table: every metro (rapid transit) system
        in service - name, city, country, year opened, year last expanded, stations (stations
        connected by a transfer count once), length and annual ridership.
Places: the city the table links, looked up in batches on Wikipedia/Wikidata like the other
        sections (scripts/people_places.py; never a country). Three Japanese lines name only their
        prefecture: they go to the city most of their stations are in.

Usage (from the project root):
    python -I scripts/build_metro.py            # uses cached answers in data-raw/metro/
    python -I scripts/build_metro.py --refresh  # re-download
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import cached, plain_text, wp  # noqa: E402
from city_links import parse_wikitable  # noqa: E402
from people_places import Birthplaces, PlaceIndex  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "metro"
OUT = ROOT / "public" / "data" / "metro.json"
PAGE = "List of metro systems"
LINK = re.compile(r"\[\[([^\]|#]+)(?:\|([^\]]*))?\]\]")
MILE = 1.609344
# Lines the table places in a prefecture: the city that has most of their stations.
CITY_FIX: dict[str, str] = {
    "Tōyō Rapid Railway Line": "Funabashi",  # 5 of 9 stations in Funabashi, the rest in Yachiyo
    "New Shuttle": "Saitama, Saitama",  # Ōmiya to Ina: all but two stations in Saitama city
    "Saitama Rapid Railway Line": "Kawaguchi, Saitama",  # 6 of 8 stations in Kawaguchi
}
# Cities Wikidata files only as a region (a special municipality of Taiwan): the city itself.
CITY_ITSELF = {"Kaohsiung"}


def drop_templates(s: str, names: list[str]) -> str:
    """Remove {{name|...}} templates, nested braces included."""
    pat = re.compile(r"\{\{\s*(?:" + "|".join(map(re.escape, names)) + r")\s*\|", re.I)
    out, i = [], 0
    while m := pat.search(s, i):
        out.append(s[i:m.start()])
        depth, k = 0, m.start()
        while k < len(s):
            if s.startswith("{{", k):
                depth, k = depth + 1, k + 2
            elif s.startswith("}}", k):
                depth, k = depth - 1, k + 2
                if depth == 0:
                    break
            else:
                k += 1
        i = k
    return "".join(out) + s[i:]


def clean(s: str) -> str:
    """Wikitext without comments, references and footnotes (their line breaks split table cells)."""
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"<ref[^>/]*/>", "", s)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    return drop_templates(s, ["refn", "efn", "efn-ua", "sfn", "dead link", "citation needed", "cn"])


def number(text: str) -> float | None:
    m = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    return float(m.group().replace(",", "")) if m else None


def length_km(cell: str) -> float | None:
    m = re.search(r"\{\{\s*(?:cvt|convert)\s*\|\s*([\d.,]+)\s*\|\s*(km|mi)\b", cell, re.I)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return round(v * MILE if m.group(2) == "mi" else v, 1)


def stations(cell: str) -> int | None:
    cell = re.sub(r"\{\{\s*nts\s*\|\s*([\d,]+)\s*\}\}", r"\1", cell)
    n = number(plain_text(cell))
    return int(n) if n is not None else None


def ridership(cell: str) -> tuple[float | None, int | None]:
    """'3,573.6 (2025)' -> (3573.6, 2025) in millions a year; 'n/a' -> (None, None)."""
    t = plain_text(cell)
    m = re.match(r"\s*([\d,]+(?:\.\d+)?)\s*\((\d{4})\)", t)
    return (float(m.group(1).replace(",", "")), int(m.group(2))) if m else (None, None)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page = cached(RAW / "list.json", args.refresh,
                  lambda: {"fetched": time.strftime("%Y-%m-%d"),
                           "wikitext": wp({"action": "parse", "page": PAGE, "prop": "wikitext"})["parse"]["wikitext"]})
    text = page["wikitext"]
    i = text.index("==List==")
    j = text.index("{|", i)
    rows = []
    for c in parse_wikitable(clean(text[j: text.index("\n|}", j)])):
        if len(c) != 8 or not LINK.search(c[0]) or not LINK.search(c[1]):
            continue
        sys_link, city_link = LINK.search(c[0]), LINK.search(c[1])
        riders, year = ridership(c[7])
        rows.append({
            "name": plain_text(c[0]).strip(),
            "article": sys_link.group(1).strip(),
            "city_title": city_link.group(1).strip(),
            "city": (city_link.group(2) or city_link.group(1)).strip(),
            "country": re.search(r"\{\{\s*flag\s*\|([^|}]+)", c[2], re.I).group(1).strip(),
            "opened": int(number(plain_text(c[3]))),
            "expanded": int(number(plain_text(c[4]))) if number(plain_text(c[4])) else None,
            "stations": stations(c[5]),
            "km": length_km(c[6]),
            "riders": riders,
            "riders_year": year,
        })
    print(f"{len(rows)} systems; no stations: {[r['name'] for r in rows if r['stations'] is None]};"
          f" no length: {[r['name'] for r in rows if r['km'] is None]}")
    assert len(rows) >= 200, "table"

    # ---- places --------------------------------------------------------------------------
    for r in rows:
        r["city_title"] = CITY_FIX.get(r["article"], r["city_title"])
    titles = sorted({r["city_title"] for r in rows})
    pages_path = RAW / "pages.json"
    pages: dict[str, str | None] = json.loads(pages_path.read_text(encoding="utf-8")) if pages_path.exists() and not args.refresh else {}
    todo = [t for t in titles if t not in pages]
    for n in range(0, len(todo), 50):
        batch = todo[n: n + 50]
        res = wp({"action": "query", "titles": "|".join(batch), "redirects": 1, "prop": "pageprops",
                  "ppprop": "wikibase_item|disambiguation"}).get("query", {})
        nrm = {x["from"]: x["to"] for x in res.get("normalized", [])}
        red = {x["from"]: x["to"] for x in res.get("redirects", [])}
        got = {x["title"]: x for x in res.get("pages", [])}
        for t in batch:
            pp = got.get(red.get(nrm.get(t, t), nrm.get(t, t)), {}).get("pageprops", {})
            pages[t] = None if "disambiguation" in pp else pp.get("wikibase_item")
        pages_path.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    bp = Birthplaces(RAW, args.refresh)
    bp.cities.load({q for q in pages.values() if q})

    places = PlaceIndex()
    out, missing = [], []
    for r in rows:
        q = pages.get(r["city_title"])
        city = bp.settle(q)
        if not city and r["city_title"] in CITY_ITSELF:
            nd = bp.cities.nodes[q]
            city = {"key": q, "name": nd["name"], "country": nd["cc"][0], "ll": nd["ll"]}
        if city and q in bp.cities.nodes and city["key"] != q and bp.cities.nodes[q]["ll"]:
            # The table links the city itself: keep it rather than the city it rolls up to
            # (Noida is not Delhi, Kawaguchi is not Saitama).
            nd = bp.cities.nodes[q]
            city = {"key": q, "name": nd["name"], "country": city["country"], "ll": nd["ll"]}
        rec = {"n": r["name"], "w": r["article"], "o": r["opened"], "st": r["stations"], "km": r["km"], "p": None}
        if r["expanded"] and r["expanded"] != r["opened"]:
            rec["x"] = r["expanded"]
        if r["riders"] is not None:
            rec["rd"], rec["ry"] = r["riders"], r["riders_year"]
        if city:
            rec["p"] = places.add(city)
        else:
            missing.append((r["name"], r["city_title"]))
        out.append(rec)

    OUT.write_text(json.dumps({"source": "en.wikipedia List of metro systems",
                               "generated": page["fetched"], "places": places.places, "systems": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} systems, {len(places.places)} places")
    for r, x in zip(rows, out):
        if x["p"] is not None:
            pl = places.places[x["p"]]
            if pl["n"] != r["city"] or pl["c"] != r["country"]:
                print(f"  {r['name']}: {r['city']}, {r['country']} -> {pl['n']}, {pl['c']}")
    print("Countries by stations:", collections.Counter({c: sum(x["st"] or 0 for x in out if x["p"] is not None and places.places[x["p"]]["c"] == c)
                                                         for c in {p["c"] for p in places.places}}).most_common(12))
    print("Not located:", missing)


if __name__ == "__main__":
    main()
