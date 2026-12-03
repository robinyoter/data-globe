"""Build public/data/teams.json: the most valuable sports teams (Forbes), at the city they play in.

List:   two Forbes valuations, both from en.wikipedia:
        - "Forbes list of the most valuable sports teams": the world's 50 most valuable teams,
          December 2025 (NFL, NBA, MLB, Formula One, four soccer clubs);
        - "Forbes list of the most valuable football clubs": the 30 most valuable soccer clubs,
          May 2026. Soccer clubs take this newer value.
Places: the town of the team's current home venue (Wikidata P115, a statement with no end date),
        rolled up to the city like the other sections - the New York Giants play in East Rutherford.
        Formula One teams have no venue: their headquarters (P159), Maranello and Brackley.

Usage (from the project root):
    python -I scripts/build_teams.py            # uses cached answers in data-raw/teams/
    python -I scripts/build_teams.py --refresh  # re-download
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
from geo_common import batched, cached, page_items, plain_text, qid, wp  # noqa: E402
from city_links import parse_wikitable  # noqa: E402
from people_places import Birthplaces, PlaceIndex  # noqa: E402
from build_metro import clean  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "teams"
OUT = ROOT / "public" / "data" / "teams.json"
ALL_PAGE = "Forbes list of the most valuable sports teams"
SOCCER_PAGE = "Forbes list of the most valuable football clubs"
LINK = re.compile(r"\[\[(?!(?:File|Image):)([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
# Where Wikidata's venue town is a district, borough or county, or there is no venue: the town itself.
TEAM_TOWN = {
    "Real Madrid CF": "Madrid",  # the Bernabéu, in the Chamartín district
    "Manchester United F.C.": "Stretford",  # Old Trafford
    "Las Vegas Raiders": "Paradise, Nevada",  # Allegiant Stadium, on the Strip
    "Washington Commanders": "Landover, Maryland",  # Northwest Stadium
    "Everton F.C.": "Liverpool",  # Wikidata files the new stadium under Liverpool, New South Wales
    "Scuderia Ferrari": "Maranello",
    "Mercedes-Benz in Formula One": "Brackley",  # the Mercedes F1 team
}
LEAGUES = {"NFL": "NFL", "NBA": "NBA", "MLB": "MLB", "Formula One": "F1", "F1": "F1"}

VENUE_QUERY = """
SELECT ?team ?venue ?town ?hq WHERE {{
  VALUES ?team {{ {values} }}
  OPTIONAL {{
    ?team p:P115 ?st . ?st ps:P115 ?venue .
    FILTER NOT EXISTS {{ ?st pq:P582 [] }}
    FILTER NOT EXISTS {{ ?st wikibase:rank wikibase:DeprecatedRank }}
    OPTIONAL {{ ?venue wdt:P131 ?town }}
  }}
  OPTIONAL {{ ?team wdt:P159 ?hq }}
}}
"""


def links(cell: str) -> list[tuple[str, str]]:
    return [(m.group(1).strip(), (m.group(2) or m.group(1)).strip()) for m in LINK.finditer(cell)]


def page(name: str, refresh: bool) -> dict:
    slug = re.sub(r"\W+", "_", name.lower())
    return cached(RAW / f"{slug}.json", refresh,
                  lambda: {"fetched": time.strftime("%Y-%m-%d"),
                           "wikitext": wp({"action": "parse", "page": name, "prop": "wikitext"})["parse"]["wikitext"]})


def value(cell: str) -> float:
    return float(re.search(r"\d+(?:\.\d+)?", plain_text(cell).replace(",", "")).group())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    teams: dict[str, dict] = {}
    text = clean(page(SOCCER_PAGE, args.refresh)["wikitext"])
    i = text.index("== 2026 ==")
    j = text.index("{|", i)
    for c in parse_wikitable(text[j: text.index("\n|}", j)]):
        if len(c) < 5 or not links(c[2]):
            continue
        title, name = links(c[2])[0]
        teams[title] = {"n": name, "w": title, "l": "Soccer", "v": value(c[4]), "y": 2026}
    n_soccer = len(teams)

    text = clean(page(ALL_PAGE, args.refresh)["wikitext"])
    i = text.index("{{anchor|2025}}")
    j = text.index("{|", i)
    for c in parse_wikitable(text[j: text.index("\n|}", j)]):
        if len(c) < 5 or not links(c[1]):
            continue
        title, name = links(c[1])[0]
        league = plain_text(c[3]).strip()
        if title in teams or "football" in plain_text(c[2]).lower() and league not in LEAGUES:
            continue  # a soccer club: the newer soccer list has it
        assert league in LEAGUES, (name, league)
        teams[title] = {"n": name, "w": title, "l": LEAGUES[league], "v": value(c[4]), "y": 2025}
    recs = sorted(teams.values(), key=lambda r: -r["v"])
    print(f"{len(recs)} teams ({n_soccer} soccer clubs):", collections.Counter(r["l"] for r in recs))

    items = page_items([r["w"] for r in recs] + list(TEAM_TOWN.values()), RAW / "pages.json", args.refresh)
    rows = cached(RAW / "venues.json", args.refresh,
                  lambda: batched(VENUE_QUERY, sorted({q for q in items.values() if q}), 100, "teams"))
    where: dict[str, dict] = collections.defaultdict(lambda: {"venues": {}, "hq": None})
    for x in rows:
        t = qid(x["team"]["value"])
        if "venue" in x:
            v = where[t]["venues"].setdefault(qid(x["venue"]["value"]), {"town": None})
            v["town"] = v["town"] or (x.get("town") and qid(x["town"]["value"]))
        if "hq" in x:
            where[t]["hq"] = qid(x["hq"]["value"])

    bp = Birthplaces(RAW, args.refresh)
    starts = set()
    for w in where.values():
        starts |= {v["town"] for v in w["venues"].values() if v["town"]} | ({w["hq"]} if w["hq"] else set())
    starts |= {items[t] for t in TEAM_TOWN.values() if items.get(t)}
    bp.cities.load(starts)
    places = PlaceIndex()
    out, missing = [], []
    for r in recs:
        q = items.get(r["w"])
        w = where.get(q, {"venues": {}, "hq": None})
        city = None
        if r["w"] in TEAM_TOWN:
            city = bp.settle(items.get(TEAM_TOWN[r["w"]]))
        for _, v in sorted(w["venues"].items()):
            city = city or bp.settle(v["town"])
        city = city or bp.settle(w["hq"])  # the venue's town is a county or state: the team's home town
        if len(w["venues"]) > 1:
            print(f"  {r['n']}: venues {list(w['venues'])}")
        rec = {"n": r["n"], "w": r["w"], "l": r["l"], "v": r["v"], "y": r["y"], "p": places.add(city) if city else None}
        if not city:
            missing.append((r["n"], q, w))
        out.append(rec)

    fetched = page(ALL_PAGE, False)["fetched"]
    OUT.write_text(json.dumps({"source": "Forbes via en.wikipedia: most valuable sports teams 2025, soccer clubs 2026",
                               "generated": fetched, "places": places.places, "teams": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} teams, {len(places.places)} places")
    for x in out:
        print(f"  {x['l']:6} {x['v']:6} {x['n']:32} {places.places[x['p']]['n'] if x['p'] is not None else '-'}")
    print("Not located:", missing)


if __name__ == "__main__":
    main()
