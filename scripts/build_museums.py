"""Build public/data/museums.json: the 100 most-visited art museums, at their city.

List:   en.wikipedia "List of most-visited art museums" - The Art Newspaper's annual survey, the
        100 art museums with the most visitors in 2025 (only those that reported figures; mainland
        China publishes its numbers after the survey).
Places: the city the table gives (a link, or the name of a city linked in an earlier row), looked
        up in batches on Wikipedia/Wikidata like the other sections. Vatican City is a city-state:
        the Vatican Museums stay there, not in Rome.

Usage (from the project root):
    python -I scripts/build_museums.py            # uses cached answers in data-raw/museums/
    python -I scripts/build_museums.py --refresh  # re-download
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
RAW = ROOT / "data-raw" / "museums"
OUT = ROOT / "public" / "data" / "museums.json"
PAGE = "List of most-visited art museums"
LINK = re.compile(r"\[\[(?!(?:File|Image):)([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")  # [[Belvedere, Vienna#Upper Belvedere|...]]
FLAG = re.compile(r"\{\{\s*flag\s*\|([^|}]+)[^}]*\}\}", re.I)
CITY_STATES = {"Vatican City", "Singapore", "Monaco"}
# The table names a county: the town the museum is in. (en.wikipedia redirects Buyeo-eup, the
# county seat, to the county, whose coordinates are the town's.)
TOWN_FIX = {"Buyeo County": {"key": "buyeo", "name": "Buyeo", "country": "South Korea", "ll": [36.2819, 126.9125]}}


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
    i = text.index("== Visitors in")
    j = text.index("{|", i)
    rows, label_title = [], {}
    for c in parse_wikitable(text[j: text.index("\n|}", j)]):
        rank = re.search(r"\d+", plain_text(c[0])) if c else None
        if len(c) < 4 or not rank or not links(c[1]):
            continue
        for title, label in links(c[2]):
            label_title.setdefault(label, title)
        rows.append((int(rank.group()), c))
    rows.sort(key=lambda r: r[0])
    assert [r[0] for r in rows] == list(range(1, len(rows) + 1)), "ranks"

    recs = []
    for rank, c in rows:
        country = FLAG.search(c[2]).group(1).strip()
        city_links = links(c[2])
        town = plain_text(FLAG.sub("", c[2])).strip(" ,")
        if city_links:
            title, town = city_links[0][0], city_links[0][1]
        elif town:
            title = label_title.get(town, town)
        else:
            title = town = country  # a city-state: Vatican City
        visitors = int(re.sub(r"\D", "", re.search(r"[\d,]{5,}", plain_text(c[3])).group()))
        name = re.sub(r" \([^)]*\)$", "", links(c[1])[0][1])  # "National Museum of Anthropology (Mexico)"
        recs.append({"r": rank, "n": name, "w": links(c[1])[0][0], "v": visitors,
                     "town": town, "title": title})
    print(f"{len(recs)} museums: {recs[0]['n']} {recs[0]['v']:,} .. {recs[-1]['n']} {recs[-1]['v']:,}")

    pages = page_items([r["title"] for r in recs], RAW / "pages.json", args.refresh)
    bp = Birthplaces(RAW, args.refresh)
    bp.cities.load({q for q in pages.values() if q})
    places = PlaceIndex()
    out, missing = [], []
    for r in recs:
        q = pages.get(r["title"])
        city = TOWN_FIX.get(r["title"]) or bp.settle(q)
        if not city and r["title"] in CITY_STATES and q in bp.cities.nodes:
            nd = bp.cities.nodes[q]
            city = {"key": q, "name": nd["name"], "country": r["title"], "ll": nd["ll"]}
        rec = {k: r[k] for k in ("r", "n", "w", "v")}
        rec["p"] = places.add(city) if city else None
        if not city:
            missing.append((r["n"], r["title"]))
        out.append(rec)

    OUT.write_text(json.dumps({"source": "en.wikipedia List of most-visited art museums (The Art Newspaper, 2025)",
                               "generated": page["fetched"], "places": places.places, "museums": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} museums, {len(places.places)} places")
    for r, x in zip(recs, out):
        if x["p"] is not None and places.places[x["p"]]["n"] != r["town"]:
            print(f"  {r['n']}: {r['town']} -> {places.places[x['p']]['n']}, {places.places[x['p']]['c']}")
    print("Top places:", collections.Counter(places.places[x["p"]]["n"] for x in out if x["p"] is not None).most_common(10))
    print("Countries:", collections.Counter(places.places[x["p"]]["c"] for x in out if x["p"] is not None).most_common(10))
    print("Not located:", missing)


if __name__ == "__main__":
    main()
