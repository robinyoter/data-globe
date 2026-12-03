"""Build public/data/astronauts.json: everyone who has been to space, at the city where they were born.

List:   en.wikipedia "List of space travelers by first flight" - everyone who has crossed 100 km (the FAI
        line), in order of first flight: astronauts, cosmonauts, taikonauts and space tourists,
        orbital and sub-orbital. A later row for someone already listed is skipped.
        Wikidata adds the time in space (P2873) and the number of flights (missions that list
        them as crew, P1029) where it has them.
Places: Wikidata place of birth rolled up to the city, else the article infobox
        (scripts/people_places.py). Tourists who have no article of their own (the list links them
        to their flight) and anyone known only by country or region stay unplaced.

Usage (from the project root):
    python -I scripts/build_astronauts.py            # uses cached answers in data-raw/astronauts/
    python -I scripts/build_astronauts.py --refresh  # re-download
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
from geo_common import cached, fold_nearby, page_items, plain_text, qid, sparql, wp  # noqa: E402
from city_links import parse_wikitable  # noqa: E402
from people_places import Birthplaces, PlaceIndex  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "astronauts"
OUT = ROOT / "public" / "data" / "astronauts.json"
PAGE = "List of space travelers by first flight"
LINK = re.compile(r"\[\[(?!(?:File|Image):)([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")

TIME_QUERY = """
SELECT ?p ?t ?unit WHERE {
  ?p wdt:P31 wd:Q5 ; p:P2873 ?st .
  ?st psv:P2873 [ wikibase:quantityAmount ?t ; wikibase:quantityUnit ?unit ] .
}
"""
FLIGHTS_QUERY = """
SELECT ?p ?m WHERE {
  ?p wdt:P31 wd:Q5 ; wdt:P2873 [] .
  ?m wdt:P1029 ?p .
  { ?m wdt:P619 [] } UNION { ?m wdt:P580 [] }
}
"""
MINUTES = {"Q7727": 1, "Q11574": 1 / 60, "Q25235": 60, "Q573": 1440, "Q199": 1}  # minute, second, hour, day, "1"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page = cached(RAW / "list.json", args.refresh,
                  lambda: {"fetched": time.strftime("%Y-%m-%d"),
                           "wikitext": wp({"action": "parse", "page": PAGE, "prop": "wikitext", "redirects": 1})["parse"]["wikitext"]})
    text = page["wikitext"]
    i = text.index("{|", text.index("===Table==="))
    people, seen = [], set()
    for c in parse_wikitable(text[i: text.index("\n|}", i)])[1:]:
        name_cell, flight = c[1], LINK.search(c[4])
        link = LINK.search(name_cell)
        name = plain_text(name_cell).replace("''", "").strip(" ◉△▲‡†⊗")
        own = link and not (flight and link.group(1).strip() == flight.group(1).strip())
        title = link.group(1).strip() if own else None
        key = title or name
        if key in seen or not link:  # a later flight of someone already listed
            continue
        seen.add(key)
        year = re.search(r"\b(19|20)\d\d\b", plain_text(c[3]))
        people.append({"n": name, "title": title, "f": int(year.group()), "sub": name_cell.lstrip().startswith("''")})
    print(f"{len(people)} space travellers, {people[0]['n']} {people[0]['f']} .. {people[-1]['n']} {people[-1]['f']};"
          f" {sum(1 for p in people if not p['title'])} with no article of their own")

    items = page_items([p["title"] for p in people if p["title"]], RAW / "pages.json", args.refresh)
    minutes: dict[str, float] = {}
    for x in cached(RAW / "time.json", args.refresh, lambda: sparql(TIME_QUERY)):
        q = qid(x["p"]["value"])
        minutes[q] = max(minutes.get(q, 0), float(x["t"]["value"]) * MINUTES.get(qid(x["unit"]["value"]), 1))
    missions: dict[str, set] = collections.defaultdict(set)
    for x in cached(RAW / "missions.json", args.refresh, lambda: sparql(FLIGHTS_QUERY)):
        missions[qid(x["p"]["value"])].add(qid(x["m"]["value"]))

    bp = Birthplaces(RAW, args.refresh)
    bp.load([], {items[p["title"]]: (p["n"], items[p["title"]], p["title"]) for p in people if items.get(p["title"])})

    places = PlaceIndex()
    out, missing, how = [], [], collections.Counter()
    for p in people:
        q = items.get(p["title"]) if p["title"] else None
        city = bp.city(q) if q else None
        rec = {"n": p["n"], "f": p["f"], "p": places.add(city) if city else None}
        if q:
            who = bp.person(q)
            rec["g"] = who["sex"] or "m"
            if who["img"]:
                rec["img"] = who["img"]
            if minutes.get(q, 0) > 0:
                rec["d"] = round(minutes[q] / 1440, 2)
            if missions.get(q):
                rec["k"] = len(missions[q])
            rec["w"] = p["title"]
        if p["sub"]:
            rec["s"] = 1  # first flight sub-orbital
        if city:
            how[city["how"]] += 1
        else:
            missing.append((p["n"], p["f"], bp.birthplace_text(q) if q else "no article"))
        out.append(rec)

    pl = fold_nearby(places.places, out)
    OUT.write_text(json.dumps({"source": "en.wikipedia List of space travelers by first flight; Wikidata birthplaces",
                               "generated": page["fetched"], "places": pl, "astronauts": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    placed = [x for x in out if x["p"] is not None]
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} people, {len(placed)} placed, {len(pl)} places; birthplace from {dict(how)}")
    print("Sex:", collections.Counter(x.get("g") for x in out))
    print("Top places:", collections.Counter(pl[x["p"]]["n"] for x in placed).most_common(15))
    print("Countries:", collections.Counter(pl[x["p"]]["c"] for x in placed).most_common(15))
    print(f"Not located ({len(missing)}):", missing)


if __name__ == "__main__":
    main()
