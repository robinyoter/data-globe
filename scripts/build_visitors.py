"""Build public/data/visitors.json: the 100 cities with the most international visitors.

List:   en.wikipedia "List of cities by international visitors" - its full top 100 (Euromonitor
        international arrivals 2018, with Mastercard's 2016 rank and arrivals where it has them),
        plus the 2025 top 10 (Euromonitor) for the cities in it. Euromonitor's full list for later
        years is in its paid report only.
Places: the city the table links, looked up in batches on Wikipedia/Wikidata and rolled up to the
        city like the other sections (scripts/people_places.py; never a country or region).

Usage (from the project root):
    python -I scripts/build_visitors.py            # uses cached answers in data-raw/visitors/
    python -I scripts/build_visitors.py --refresh  # re-download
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
RAW = ROOT / "data-raw" / "visitors"
OUT = ROOT / "public" / "data" / "visitors.json"
PAGE = "List of cities by international visitors"
LINK = re.compile(r"\[\[([^\]|#]+)(?:\|([^\]]*))?\]\]")
# The table links a destination wider than a city (an island, a state): the map point is its main
# town, as with every other place on the globe.
TITLE_FIX: dict[str, str] = {
    "Phuket": "Phuket (city)",  # Phuket Island / Province
    "Penang": "George Town, Penang",  # the state; George Town is its capital
}
# The roll-up overshoots: Ha Long would become Quảng Ninh, its province.
KEEP_OWN = {"Ha Long"}


def number(cell: str) -> float | None:
    t = plain_text(cell).replace(",", "").strip()
    m = re.match(r"\d+(\.\d+)?", t)
    return float(m.group()) if m else None


def section_table(wikitext: str, heading: str) -> str:
    i = wikitext.index(heading)
    j = wikitext.index("{|", i)
    return wikitext[j: wikitext.index("\n|}", j)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page = cached(RAW / "list.json", args.refresh,
                  lambda: {"wikitext": wp({"action": "parse", "page": PAGE, "prop": "wikitext"})["parse"]["wikitext"]})
    text = page["wikitext"]

    rows = []
    for c in parse_wikitable(section_table(text, "== 2016/2018 top 100 rankings ==")):
        if len(c) < 5 or not LINK.search(c[2]) or not number(c[0]):
            continue  # (cities only in Mastercard's top 100 have no Euromonitor rank: left out)
        link = LINK.search(c[2])
        rows.append({"rank": int(number(c[0])), "mc_rank": int(number(c[1])) if number(c[1]) else None,
                     "title": link.group(1).strip(), "name": (link.group(2) or link.group(1)).strip(),
                     "arrivals": number(c[4]), "mc_arrivals": number(c[5]) if len(c) > 5 else None})
    rows.sort(key=lambda r: r["rank"])
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1)), "ranks"
    recent = {}
    for c in parse_wikitable(section_table(text, "== 2025 top 10 ranking ==")):
        link = LINK.search(c[1]) if len(c) > 3 else None
        if link:
            recent[link.group(1).strip()] = {"rank": int(number(c[0])), "arrivals": number(c[3])}  # millions
    print(f"{len(rows)} cities (2018); 2025 top 10: {list(recent)}")

    # ---- places --------------------------------------------------------------------------
    titles = sorted({TITLE_FIX.get(r["title"], r["title"]) for r in rows})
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
        q = pages.get(TITLE_FIX.get(r["title"], r["title"]))
        city = bp.settle(q)
        if city and r["title"] in KEEP_OWN:
            nd = bp.cities.nodes[q]
            city = {"key": q, "name": nd["name"], "country": city["country"], "ll": nd["ll"]}
        rec = {"r": r["rank"], "n": r["name"], "a": r["arrivals"], "p": None}
        if r["mc_rank"]:
            rec["mr"], rec["ma"] = r["mc_rank"], r["mc_arrivals"]
        if r["title"] in recent:
            rec["r25"], rec["a25"] = recent[r["title"]]["rank"], recent[r["title"]]["arrivals"]
        if city:
            rec["p"] = places.add(city)
        else:
            missing.append((r["rank"], r["title"]))
        out.append(rec)

    OUT.write_text(json.dumps({"source": "en.wikipedia List of cities by international visitors (Euromonitor 2018, Mastercard 2016, Euromonitor 2025 top 10)",
                               "generated": time.strftime("%Y-%m-%d"), "places": places.places, "cities": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} cities, {len(places.places)} places")
    for r, x in zip(rows, out):
        if x["p"] is not None and places.places[x["p"]]["n"] != r["name"]:
            print(f"  #{r['rank']} {r['name']} -> {places.places[x['p']]['n']}, {places.places[x['p']]['c']}")
    print("Countries:", collections.Counter(places.places[x["p"]]["c"] for x in out if x["p"] is not None).most_common(12))
    print("Not located:", missing)


if __name__ == "__main__":
    main()
