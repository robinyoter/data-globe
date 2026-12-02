"""Build public/data/stadiums.json: the 500 largest stadiums by seats, at their city.

List:   en.wikipedia "List of stadiums by capacity" - every stadium of 40,000 seats or more, in
        tables by capacity band: name, capacity, city, country, tenants and sports. The 500 with
        the most seats are kept (ties at the cut go in table order).
Places: the city the table links, looked up in batches on Wikipedia/Wikidata and rolled up to the
        city like the other sections (scripts/people_places.py: Wembley is London). A town that is
        a city of its own stays itself (Foxborough, Ann Arbor, Saint-Denis).

Usage (from the project root):
    python -I scripts/build_stadiums.py            # uses cached answers in data-raw/stadiums/
    python -I scripts/build_stadiums.py --refresh  # re-download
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
from geo_common import cached, page_items, plain_text, wp  # noqa: E402
from city_links import parse_wikitable  # noqa: E402
from people_places import Birthplaces, PlaceIndex  # noqa: E402
from build_metro import clean  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "stadiums"
OUT = ROOT / "public" / "data" / "stadiums.json"
PAGE = "List of stadiums by capacity"
TOP = 500
LINK = re.compile(r"\[\[(?!(?:File|Image):)([^\]|#]+)(?:\|([^\]]*))?\]\]")
COUNTY = re.compile(r"\bCounty\b")
# The roll-up moves a town into a bigger place it is not part of: Chōfu is its own city next to
# Tokyo, the New Administrative Capital is 45 km from Cairo, Thurles is not "North Tipperary".
KEEP_OWN = {"Chōfu", "The New Capital", "Thurles"}
# Sports the filter knows; a stadium can have several.
SPORTS = [
    ("f", re.compile(r"association football|\bsoccer\b|^football$", re.I)),
    ("a", re.compile(r"american football|canadian football|gridiron", re.I)),
    ("b", re.compile(r"baseball", re.I)),
    ("c", re.compile(r"cricket", re.I)),
    ("r", re.compile(r"rugby", re.I)),
]


def capacity(cell: str) -> int | None:
    m = re.search(r"\d{1,3}(?:,\d{3})+|\d{5,6}", plain_text(cell))
    return int(m.group().replace(",", "")) if m else None


def links(cell: str) -> list[tuple[str, str]]:
    return [(m.group(1).strip(), (m.group(2) or m.group(1)).strip()) for m in LINK.finditer(cell)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page = cached(RAW / "list.json", args.refresh,
                  lambda: {"fetched": time.strftime("%Y-%m-%d"),
                           "wikitext": wp({"action": "parse", "page": PAGE, "prop": "wikitext"})["parse"]["wikitext"]})
    text = clean(page["wikitext"])
    rows, label_title = [], {}
    for tab in re.findall(r"\{\|.*?\n\|\}", text, re.S):
        for c in parse_wikitable(tab):
            if len(c) < 7 or capacity(c[1]) is None or not links(c[0]):
                continue
            for title, label in links(c[2]):
                label_title.setdefault(label, title)
                label_title.setdefault(title, title)
            rows.append(c)
    print(f"{len(rows)} stadiums of 40,000+ seats")
    rows.sort(key=lambda c: -capacity(c[1]))  # stable: ties keep table order
    rows = rows[:TOP]

    recs = []
    for n, c in enumerate(rows, 1):
        city_links = links(c[2])
        town = plain_text(c[2]).strip()
        if len(city_links) > 1 and COUNTY.search(city_links[0][0]):
            city_links = city_links[1:]  # "Albemarle County (postal address Charlottesville)": the town
        flag = re.search(r"\{\{\s*flag\s*\|([^|}]+)", c[2], re.I)  # Hong Kong
        if city_links:
            title = city_links[0][0]
        elif flag:
            title = flag.group(1).strip()
        else:
            title = label_title.get(town, label_title.get(town.split(",")[0].strip(), town))
        sports_text = [s.strip(" |") for s in re.split(r",|<br\s*/?>|\n", plain_text(c[6])) if s.strip(" |")]
        tenants = []
        for t, label in links(c[5]):
            if label not in tenants:
                tenants.append(label)
        recs.append({
            "r": n, "n": re.sub(r" \([^)]*\)$", "", links(c[0])[0][1]), "w": links(c[0])[0][0], "cap": capacity(c[1]),
            "sp": "".join(code for code, pat in SPORTS if any(pat.search(s) for s in sports_text)),
            "sports": ", ".join(dict.fromkeys(s[0].upper() + s[1:] for s in sports_text)),
            "t": tenants[:4], "town": town, "title": title,
        })

    # ---- places --------------------------------------------------------------------------
    pages = page_items([r["title"] for r in recs], RAW / "pages.json", args.refresh)
    bp = Birthplaces(RAW, args.refresh)
    bp.cities.load({q for q in pages.values() if q})
    places = PlaceIndex()
    out, missing = [], []
    for r in recs:
        q = pages.get(r["title"])
        city = bp.settle(q)
        if city and r["title"] in KEEP_OWN:
            nd = bp.cities.nodes[q]
            city = {"key": q, "name": nd["name"], "country": city["country"], "ll": nd["ll"]}
        rec = {k: r[k] for k in ("r", "n", "w", "cap", "sp", "sports")}
        if r["t"]:
            rec["t"] = r["t"]
        rec["p"] = places.add(city) if city else None
        if not city:
            missing.append((r["n"], r["title"]))
        out.append(rec)

    OUT.write_text(json.dumps({"source": "en.wikipedia List of stadiums by capacity",
                               "generated": page["fetched"], "places": places.places, "stadiums": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} stadiums ({out[-1]['cap']:,}+ seats), {len(places.places)} places")
    for r, x in zip(recs, out):
        if x["p"] is not None:
            pl = places.places[x["p"]]
            if pl["n"] != r["town"].split(",")[0].strip():
                print(f"  {r['n']}: {r['town']} -> {pl['n']}, {pl['c']}")
    print("Sports:", collections.Counter(ch for x in out for ch in x["sp"]), "none:", sum(1 for x in out if not x["sp"]))
    print("Top places:", collections.Counter(places.places[x["p"]]["n"] for x in out if x["p"] is not None).most_common(12))
    print("Countries:", collections.Counter(places.places[x["p"]]["c"] for x in out if x["p"] is not None).most_common(10))
    print("Not located:", missing)


if __name__ == "__main__":
    main()
