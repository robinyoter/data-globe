"""Build public/data/michelin.json: restaurants holding three Michelin stars, by city.

List:   en.wikipedia "List of Michelin 3-star restaurants" - one table per country:
        restaurant, chef(s), location, year the third star was awarded.
Places: the Location cell's link -> Wikipedia coordinates, rolled up to the city via Wikidata.

Usage (from the project root):
    python -I scripts/build_michelin.py            # uses cached answers in data-raw/michelin/
    python -I scripts/build_michelin.py --refresh  # re-download
"""

from __future__ import annotations

import argparse
import collections
import html
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import cached, plain_text, wp  # noqa: E402
from city_links import CityLinks, parse_wikitable  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "michelin"
OUT = ROOT / "public" / "data" / "michelin.json"
PAGE = "List of Michelin 3-star restaurants"
LINK = re.compile(r"\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]")
# The table names only the region: the town the restaurant is in (its MICHELIN Guide page:
# Il Boscareto Resort, Serralunga d'Alba).
LOCATION_FIX = {"La Rei Natura by Michelangelo Mammoliti": "[[Serralunga d'Alba]]"}


def parse(wikitext: str) -> list[dict]:
    body = wikitext[wikitext.index("==List of Michelin 3-star restaurants by country=="):]
    body = body[: body.index("== See also ==")]
    rows = []
    parts = re.split(r"\n===([^=\n]+)===\s*\n", body)
    for section, text in zip(parts[1::2], parts[2::2]):
        i = text.find("{|")
        if i < 0:
            continue
        table = text[i: text.index("\n|}", i)]
        for cells in parse_wikitable(table):
            if len(cells) < 4 or not re.search(r"\d{4}", cells[3]) or not cells[0].strip():
                continue
            name = LINK.search(cells[0])
            year = re.search(r"(19|20)\d\d", plain_text(cells[3]))
            rows.append({
                "name": html.unescape(plain_text(cells[0]).strip(" '")),
                "article": name.group(1).strip() if name else None,
                "chef": html.unescape(plain_text(cells[1]).strip()),
                "loc_cell": cells[2],
                "section": section.strip(),
                "year": int(year.group()) if year else None,
            })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page = cached(RAW / "list.json", args.refresh,
                  lambda: {"wikitext": wp({"action": "parse", "page": PAGE, "prop": "wikitext"})["parse"]["wikitext"]})
    rows = parse(page["wikitext"])
    print(f"{len(rows)} restaurants: {dict(collections.Counter(r['section'] for r in rows))}")

    geo = CityLinks(RAW, args.refresh)
    places: list[dict] = []
    idx: dict[str, int] = {}
    out, missing = [], []
    for r in rows:
        section_country = r["section"].split(" & ")[0]
        city = geo.city(LOCATION_FIX.get(r["name"], r["loc_cell"]), section_country)
        rec = {"n": r["name"], "ch": r["chef"], "y": r["year"], "p": None}
        if r["article"]:
            rec["w"] = "https://en.wikipedia.org/wiki/" + r["article"].replace(" ", "_")
        if city:
            if city["key"] not in idx:
                idx[city["key"]] = len(places)
                places.append({"n": city["name"], "c": city["country"] or section_country,
                               "lat": round(city["ll"][0], 4), "lon": round(city["ll"][1], 4)})
            rec["p"] = idx[city["key"]]
        else:
            missing.append((r["name"], plain_text(r["loc_cell"])))
        out.append(rec)
    geo.save()

    OUT.write_text(json.dumps({"source": "en.wikipedia List of Michelin 3-star restaurants",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "restaurants": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} restaurants, {len(places)} places")
    print("by city:", collections.Counter(places[x["p"]]["n"] for x in out if x["p"] is not None).most_common(12))
    print("countries:", collections.Counter(p["c"] for p in places).most_common())
    print("Not located:", missing)


if __name__ == "__main__":
    main()
