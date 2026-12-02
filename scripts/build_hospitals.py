"""Build public/data/hospitals.json: Newsweek's World's Best Hospitals 2026 (the global top 250),
by city.

List:   rankings.newsweek.com/worlds-best-hospitals-2026 (Newsweek and Statista): rank, hospital,
        website, country, city, US state. The page's table shows 50 rows; all 250 are in the
        data the page is built from (a Next.js payload), read here.
Places: the city the ranking names, looked up on English Wikipedia as "City, State" (US), "City"
        or "City, Country" - the first whose Wikidata item lies in the ranking's country - and
        rolled up to its city like a birthplace (scripts/people_places.py).

Usage (from the project root):
    python -I scripts/build_hospitals.py            # uses the cached page in data-raw/hospitals/
    python -I scripts/build_hospitals.py --refresh  # download again
"""

from __future__ import annotations

import argparse
import collections
import html
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import wp  # noqa: E402
from people_places import Birthplaces, PlaceIndex  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "hospitals"
OUT = ROOT / "public" / "data" / "hospitals.json"
URL = "https://rankings.newsweek.com/worlds-best-hospitals-2026"
# One row of the payload: ["rank", "website||name", "country", "city", "state", "ribbon image"]
ROW = re.compile(r'\["(\d+)","([^"]*)\|\|([^"]*)","([^"]*)","([^"]*)","([^"]*)","([^"]*)"\]')
# Wikidata's name for a country, where it differs from the ranking's.
SAME_COUNTRY = {"Czechia": "Czech Republic", "Kingdom of the Netherlands": "Netherlands",
                "People's Republic of China": "China", "Republic of Korea": "South Korea",
                "Türkiye": "Turkey", "Republic of China": "Taiwan"}
# The ranking's city, where Wikipedia needs more to find the right one.
CITY_FIX: dict[tuple[str, str], str] = {
    # Suburbs and Tokyo wards whose plain names are ambiguous on Wikipedia.
    ("Chuo", "Japan"): "Chūō, Tokyo",
    ("Minato", "Japan"): "Minato, Tokyo",
    ("Camperdown", "Australia"): "Camperdown, New South Wales",
    ("St. Leonards", "Australia"): "St Leonards, New South Wales",
    ("Parkville", "Australia"): "Parkville, Victoria",
    ("Fitzroy", "Australia"): "Fitzroy, Victoria",
    ("Herston", "Australia"): "Herston, Queensland",
    ("Saint Herblain", "France"): "Saint-Herblain",
}


def download() -> str:
    path = RAW / "page.html"
    # curl, not urllib: this host's certificate chain does not verify with Python's own store here.
    subprocess.run(["curl", "-sS", "-L", "-f", "-o", str(path), "-A", "data-globe build script", URL], check=True)
    time.sleep(1)
    return path.read_text(encoding="utf-8", errors="replace")


def parse(page: str) -> list[dict]:
    rows = {}
    for script in re.findall(r"<script[^>]*>(.*?)</script>", page, re.S):
        m = re.match(r'\s*self\.__next_f\.push\(\[1,(".*")\]\)\s*$', script, re.S)
        if not m:
            continue
        for r in ROW.finditer(json.loads(m.group(1))):
            rank, site, name, country, city, state, ribbon = (html.unescape(g).strip() for g in r.groups())
            rows[int(rank)] = {"rank": int(rank), "name": name, "site": site, "country": country, "city": city,
                               "state": state, "ribbons": int(re.search(r"(\d)ribbon", ribbon).group(1)) if "ribbon" in ribbon else 0}
    return [rows[k] for k in sorted(rows)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page = download() if args.refresh or not (RAW / "page.html").exists() else (RAW / "page.html").read_text(encoding="utf-8")
    rows = parse(page)
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1)), "ranks not 1..N"
    print(f"{len(rows)} hospitals; countries: {dict(collections.Counter(r['country'] for r in rows).most_common())}")

    # Every candidate title in batches of 50: page -> Wikidata item.
    def tries(r: dict) -> list[str]:
        key = (r["city"], r["state"] or r["country"])
        out = [CITY_FIX[key]] if key in CITY_FIX else []
        out += [f"{r['city']}, {r['state']}"] if r["state"] else []
        return out + [r["city"], f"{r['city']}, {r['country']}"]

    pages_path = RAW / "pages.json"
    pages: dict[str, str | None] = json.loads(pages_path.read_text(encoding="utf-8")) if pages_path.exists() and not args.refresh else {}
    todo = sorted({t for r in rows for t in tries(r)} - set(pages))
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
        print(f"  titles {n + len(batch)}/{len(todo)}")

    bp = Birthplaces(RAW, args.refresh)  # its place logic: roll-up to the city, never a region
    bp.cities.load({q for q in pages.values() if q})
    places = PlaceIndex()
    out, missing = [], []
    for r in rows:
        city = None
        for t in tries(r):
            c = bp.settle(pages.get(t))
            if c and SAME_COUNTRY.get(c["country"], c["country"]) == r["country"]:
                city = c
                break
        rec = {"r": r["rank"], "n": r["name"], "p": None}
        if r["site"]:
            rec["u"] = r["site"] if r["site"].startswith("http") else "https://" + r["site"]
        if city:
            rec["p"] = places.add(city)
        else:
            missing.append((r["rank"], r["name"], r["city"], r["state"], r["country"]))
        out.append(rec)

    # No merging of nearby points here: the ranking names each hospital's own city (Tel Aviv and
    # Ramat Gan, 4 km apart, are two places).
    pl = places.places
    OUT.write_text(json.dumps({"source": "Newsweek & Statista, World's Best Hospitals 2026 (top 250)",
                               "generated": time.strftime("%Y-%m-%d"), "places": pl, "hospitals": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} hospitals, {len(pl)} places")
    print("Top places:", collections.Counter(pl[x["p"]]["n"] for x in out if x["p"] is not None).most_common(15))
    # The ranking's city next to the place it became, to check by eye.
    for r, x in zip(rows, out):
        if x["p"] is not None and pl[x["p"]]["n"] != r["city"]:
            print(f"  #{r['rank']} {r['name']}: {r['city']} -> {pl[x['p']]['n']}")
    print("Not located:", missing)


if __name__ == "__main__":
    main()
