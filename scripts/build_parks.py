"""Build public/data/parks.json: the most-visited amusement and theme parks, at their town.

List:   en.wikipedia "List of amusement park rankings" - the TEA / AECOM attendance figures: the
        top 25 parks worldwide and the top 20 (Latin America: top 10) of each region, merged into
        one list and ranked by 2024 attendance.
Places: the town the table gives (Disney World's parks are in Bay Lake, Florida), looked up on
        Wikipedia/Wikidata like the other sections.

Usage (from the project root):
    python -I scripts/build_parks.py            # uses cached answers in data-raw/parks/
    python -I scripts/build_parks.py --refresh  # re-download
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
RAW = ROOT / "data-raw" / "parks"
OUT = ROOT / "public" / "data" / "parks.json"
PAGE = "List of amusement park rankings"
YEAR = 2024
# The table names an area, not a town: Disneyland Paris is in Chessy, in the Marne-la-Vallée new town.
TOWN_FIX = {"Marne-la-Vallée": "Chessy, Seine-et-Marne"}
LINK = re.compile(r"\[\[(?!(?:File|Image):)([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")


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
    a, b = text.index("===Amusement parks==="), text.index("===[[Water park]]s===")
    parks: dict[str, dict] = {}
    for m in re.finditer(r"\{\|.*?\n\|\}", text[a:b], re.S):
        table = m.group()
        head = re.search(r"\n!(.*)", table).group(1)
        years = [plain_text(h).strip() for h in head.split("!!")]
        col = years.index(str(YEAR))
        for c in parse_wikitable(table):
            if len(c) <= col or not links(c[1]):
                continue
            value = re.sub(r"\D", "", plain_text(c[col]))
            if not value:
                continue
            title, label = links(c[1])[0]
            loc = links(c[2])
            rec = parks.setdefault(title, {"n": label, "w": title, "v": int(value),
                                           "town": loc[0][1] if loc else plain_text(c[2]).split(",")[0].strip(),
                                           "title": loc[0][0] if loc else plain_text(c[2]).split(",")[0].strip()})
            rec["v"] = max(rec["v"], int(value))
    for r in parks.values():
        r["title"] = TOWN_FIX.get(r["title"], r["title"])
    recs = sorted(parks.values(), key=lambda r: -r["v"])
    for n, r in enumerate(recs, 1):
        r["r"] = n
    print(f"{len(recs)} parks: {recs[0]['n']} {recs[0]['v']:,} .. {recs[-1]['n']} {recs[-1]['v']:,}")

    pages = page_items([r["title"] for r in recs], RAW / "pages.json", args.refresh)
    bp = Birthplaces(RAW, args.refresh)
    bp.cities.load({q for q in pages.values() if q})
    places = PlaceIndex()
    out, missing = [], []
    for r in recs:
        q = pages.get(r["title"])
        city = bp.settle(q)
        if not city and q in bp.cities.nodes and bp.cities.nodes[q]["ll"]:  # Hong Kong
            nd = bp.cities.nodes[q]
            city = {"key": q, "name": nd["name"], "country": nd["name"], "ll": nd["ll"]}
        rec = {k: r[k] for k in ("r", "n", "w", "v")}
        rec["p"] = places.add(city) if city else None
        if not city:
            missing.append((r["n"], r["title"]))
        out.append(rec)

    OUT.write_text(json.dumps({"source": f"en.wikipedia List of amusement park rankings (TEA/AECOM, {YEAR})",
                               "generated": page["fetched"], "year": YEAR, "places": places.places, "parks": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} parks, {len(places.places)} places")
    for r, x in zip(recs, out):
        if x["p"] is not None and places.places[x["p"]]["n"] != r["town"]:
            print(f"  {r['n']}: {r['town']} -> {places.places[x['p']]['n']}, {places.places[x['p']]['c']}")
    print("Top places:", collections.Counter(places.places[x["p"]]["n"] for x in out if x["p"] is not None).most_common(10))
    print("Countries:", collections.Counter(places.places[x["p"]]["c"] for x in out if x["p"] is not None).most_common(10))
    print("Not located:", missing)


if __name__ == "__main__":
    main()
