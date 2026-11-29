"""Build public/data/skyscrapers.json: the world's tallest completed buildings, by city.

List:   en.wikipedia "List of tallest buildings", table "Tallest buildings in the world"
        (CTBUH data, ~100 buildings of 350 m and up): name, height, floors, city, country, year.
Places: the City cell's link -> its Wikipedia coordinates, rolled up to the city via Wikidata
        (the table links districts now and then).

Usage (from the project root):
    python -I scripts/build_skyscrapers.py            # uses cached answers in data-raw/skyscrapers/
    python -I scripts/build_skyscrapers.py --refresh  # re-download
"""

from __future__ import annotations

import argparse
import html
import collections
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import cached, plain_text, wp  # noqa: E402
from city_links import CityLinks, parse_wikitable  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "skyscrapers"
OUT = ROOT / "public" / "data" / "skyscrapers.json"
PAGE = "List of tallest buildings"
LINK = re.compile(r"\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]")


def parse(wikitext: str) -> list[dict]:
    start = wikitext.index("{|", wikitext.index("== Tallest buildings in the world =="))
    start = wikitext.index("{|", start + 2)  # the first table is the colour key
    table = wikitext[start: wikitext.index("\n|}", start)]
    rows = []
    # Usually: rank, name, height, floors, image, city, country, year, comments, refs - but tied
    # rows carry the height as "m" + "{{cvt|..|disp=number}}" (ft), and a few swap city and
    # country. So cells are recognised by what they hold, not by position.
    for cells in parse_wikitable(table):
        if len(cells) < 8 or not re.fullmatch(r"\d+", plain_text(cells[0]).strip()):
            continue
        text = [plain_text(re.sub(r"\{\{\s*(?:left|align\|center)\s*\|?", "", c)).strip(" '}") for c in cells]
        name = LINK.search(cells[1])
        h = next((float(m.group(1)) for c in cells[2:4] if (m := re.search(r"\{\{cvt\|([\d.]+)\|m", c))), None)
        if h is None and re.fullmatch(r"[\d.]+", text[2]):
            h = float(text[2])
        flag_i = next((i for i, c in enumerate(cells) if re.search(r"\{\{\s*flag", c, re.I)), None)
        if flag_i is None or h is None:
            print("  skipped row:", text[:4])
            continue
        country = re.search(r"\{\{\s*flag(?:country|icon)?\|([^}|]+)", cells[flag_i], re.I).group(1).strip()
        # The city: the first text cell after the floors (skipping the image, numbers and the flag).
        city_i = next((i for i in range(3, min(len(cells), flag_i + 3)) if i != flag_i and text[i]
                       and "[[File:" not in cells[i] and "below ground" not in text[i]
                       and not re.fullmatch(r"[\d,.()+ ]+", text[i])), None)
        if city_i is None:
            print("  no city cell:", text[:8])
            continue
        floors = next((int(m.group(1)) for t in text[2:flag_i] if (m := re.match(r"(\d{1,3})(?:\s*\(\+.*)?$", t))
                       and int(m.group(1)) < 200), None)
        year = next((int(t) for t in text[3:] if re.fullmatch(r"(19|20)\d\d", t)), None)
        rows.append({
            "rank": int(text[0]),
            "name": html.unescape((name.group(2) or name.group(1)).strip() if name else text[1]).replace(" ", " "),
            "article": name.group(1).strip() if name else None,
            "height": h,
            "floors": floors,
            "city_cell": cells[city_i],
            "country": country,
            "year": year,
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
    print(f"{len(rows)} buildings, ranks {rows[0]['rank']}..{rows[-1]['rank']}; "
          f"no height: {[r['name'] for r in rows if not r['height']]}; no year: {[r['name'] for r in rows if not r['year']]}")

    geo = CityLinks(RAW, args.refresh)
    places: list[dict] = []
    idx: dict[str, int] = {}
    out, missing = [], []
    for r in rows:
        city = geo.city(r["city_cell"], r["country"])
        rec = {"r": r["rank"], "n": r["name"], "h": r["height"], "fl": r["floors"], "y": r["year"], "p": None}
        if r["article"]:
            rec["w"] = "https://en.wikipedia.org/wiki/" + r["article"].replace(" ", "_")
        if city:
            if city["key"] not in idx:
                idx[city["key"]] = len(places)
                places.append({"n": city["name"], "c": r["country"], "lat": round(city["ll"][0], 4), "lon": round(city["ll"][1], 4)})
            rec["p"] = idx[city["key"]]
        else:
            missing.append((r["name"], plain_text(r["city_cell"])))
        out.append(rec)
    geo.save()

    OUT.write_text(json.dumps({"source": "en.wikipedia List of tallest buildings (CTBUH data)",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "buildings": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} buildings, {len(places)} cities")
    print("by city:", collections.Counter(places[b["p"]]["n"] for b in out if b["p"] is not None).most_common(12))
    print("Not located:", missing)


if __name__ == "__main__":
    main()
