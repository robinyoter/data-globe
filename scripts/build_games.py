"""Build public/data/games.json: the largest video game companies by revenue, at the
headquarters city the table links to.

List:   en.wikipedia "List of largest video game companies by revenue".
Places: the Headquarters cell links the city ([[Shenzhen]], [[Minami-ku, Kyoto]]);
        its article gives coordinates and its Wikidata item rolls districts up to the city.

Usage (from the project root):
    python -I scripts/build_games.py            # uses the cached page in data-raw/games/
    python -I scripts/build_games.py --refresh  # re-download
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import Cities, cached, linked_places, plain_text, wp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "games"
OUT = ROOT / "public" / "data" / "games.json"
PAGE = "List_of_largest_video_game_companies_by_revenue"
COUNTRY_CODES = {"CHN": "China", "USA": "United States", "JPN": "Japan", "KOR": "South Korea", "FRA": "France",
                 "SWE": "Sweden", "GBR": "United Kingdom", "UK": "United Kingdom", "DEU": "Germany", "GER": "Germany",
                 "CAN": "Canada", "POL": "Poland", "FIN": "Finland", "SGP": "Singapore", "ISR": "Israel",
                 "NLD": "Netherlands", "NED": "Netherlands", "AUS": "Australia", "TWN": "Taiwan", "HKG": "Hong Kong",
                 "VNM": "Vietnam", "RUS": "Russia", "DNK": "Denmark", "IND": "India", "SAU": "Saudi Arabia",
                 "TUR": "Turkey", "CYP": "Cyprus", "MLT": "Malta", "IRL": "Ireland", "BRA": "Brazil"}
CITY_STATES = {"Singapore": (1.2903, 103.8519), "Hong Kong": (22.2793, 114.1628)}

# Where the linked place is a district/suburb or the link lands on the state:
# company -> (city, lat, lon), the city named in its own table cell.
FIXES = {
    "Nintendo": ("Kyoto", 35.0116, 135.7681),  # [[Minami-ku, Kyoto]]
    "Wizards of the Coast": ("Renton", 47.4829, -122.2171),  # [[Renton, Washington|Renton]]
    "Keywords Studios": ("Dublin", 53.3498, -6.2603),  # [[Leopardstown]], a Dublin suburb
    "NC": ("Seongnam", 37.4200, 127.1265),  # [[Pangyo, Seongnam|Pangyo]]
    "Smilegate": ("Seongnam", 37.4200, 127.1265),  # [[Pangyo, Seongnam|Pangyo]]
}


def parse(wikitext: str) -> list[dict]:
    start = wikitext.index("{|")
    table = wikitext[start: wikitext.index("\n|}", start)]
    rows = []
    for chunk in table.split("\n|-")[1:]:
        cells: list[str] = []
        for line in chunk.split("\n"):
            if line.startswith("|") and not line.startswith(("|-", "|}")):
                cells += line[1:].split("||")
        if len(cells) < 4:
            continue
        name = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", cells[1])
        flag = re.search(r"\{\{flag(?:icon)?\|([^}|]+)", cells[2])
        rev = re.search(r"\$\s*([\d.,]+)\s*(billion|million)", cells[3])
        value = float(rev.group(1).replace(",", "")) * (1 if rev.group(2) == "billion" else 0.001) if rev else None
        rows.append({
            "rank": int(re.sub(r"\D", "", cells[0]) or 0),
            "name": (name.group(2) or name.group(1)).strip() if name else plain_text(cells[1]),
            "article": name.group(1).split("#")[0].strip() if name else None,
            "hq": cells[2],
            "country": COUNTRY_CODES.get(flag.group(1).strip(), flag.group(1).strip()) if flag else "",
            "revenue": value,  # $B, as displayed
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)

    page = cached(RAW / "list.json", args.refresh, lambda: wp({"action": "parse", "page": PAGE, "prop": "wikitext"}))
    rows = parse(page["parse"]["wikitext"])
    print(f"{len(rows)} companies")

    hq_path = RAW / "hq_links.json"
    hq: dict[str, list] = json.loads(hq_path.read_text(encoding="utf-8")) if hq_path.exists() and not args.refresh else {}
    for r in rows:
        if r["hq"] not in hq:
            hq[r["hq"]] = linked_places(r["hq"], set(COUNTRY_CODES.values()))
            hq_path.write_text(json.dumps(hq, ensure_ascii=False), encoding="utf-8")
            time.sleep(0.3)

    cities = Cities(RAW, args.refresh)
    cities.load({c["qid"] for cs in hq.values() for c in cs[:1] if c.get("qid")})

    places: list[dict] = []
    idx: dict[str, int] = {}
    out, missing = [], []
    for r in rows:
        rec = {"r": r["rank"], "n": r["name"], "rev": r["revenue"], "c": r["country"], "p": None}
        if r["article"]:
            rec["w"] = "https://en.wikipedia.org/wiki/" + r["article"].replace(" ", "_")
        cand = (hq.get(r["hq"]) or [None])[0]
        fix = FIXES.get(r["name"]) or ((r["country"], *CITY_STATES[r["country"]]) if r["country"] in CITY_STATES and not cand else None)
        if fix:
            name, lat, lon = fix
            key = next((k for k, i in idx.items() if places[i]["n"] == name and places[i]["c"] == r["country"]), f"fix:{name}")
            if key not in idx:
                idx[key] = len(places)
                places.append({"n": name, "c": r["country"], "lat": lat, "lon": lon})
            rec["p"] = idx[key]
        elif cand:
            city = cities.city(cand["qid"]) if cand.get("qid") else None
            key, name, ll = (city["key"], city["name"], city["ll"]) if city else (cand["title"], cand["text"], cand["ll"])
            if key not in idx:
                idx[key] = len(places)
                places.append({"n": re.sub(r",.*$", "", name), "c": r["country"] or (city or {}).get("country", ""),
                               "lat": round(ll[0], 4), "lon": round(ll[1], 4)})
            rec["p"] = idx[key]
        else:
            missing.append((r["name"], plain_text(r["hq"])))
        out.append(rec)

    OUT.write_text(json.dumps({"source": "en.wikipedia List of largest video game companies by revenue",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "companies": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} companies, {len(places)} cities")
    print("Not located:", missing)


if __name__ == "__main__":
    main()
