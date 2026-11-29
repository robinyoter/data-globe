"""Build public/data/unicorns.json: the most valuable private startups ("unicorns",
valued at $1B+) at their headquarters city.

List:   CB Insights "The Complete List Of Unicorn Companies"
        (instapage.cbinsights.com/research-unicorn-companies): company, valuation ($B),
        date joined, country, city, industry, select investors. Top N by valuation.
Places: the city CB Insights names, located via Wikidata (the most populous place of
        that name in that country).

Usage (from the project root):
    python -I scripts/build_unicorns.py            # uses cached answers in data-raw/unicorns/
    python -I scripts/build_unicorns.py --refresh  # re-download everything
    python -I scripts/build_unicorns.py --top 500
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import (  # noqa: E402
    COUNTRY_ALIASES, TERRITORIES, USER_AGENT, WD_API, Cities, cached, http_json, point, qid, sparql,
)

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "unicorns"
OUT = ROOT / "public" / "data" / "unicorns.json"
PAGE_URL = "https://instapage.cbinsights.com/research-unicorn-companies"

# Fixes to the source table, each explained.
ROW_FIXES = {
    # Columns shifted in the source: "San Francisco" sits in City and "West Palm Beach" in
    # Industry. Vultr is headquartered in West Palm Beach, Florida; it is a cloud provider.
    "Vultr": {"city": "West Palm Beach", "industry": "Enterprise Tech"},
    # CB Insights gives the Delaware registration address for these; the map shows the
    # operating headquarters instead.
    "SumUp": {"city": "London", "country": "United Kingdom"},  # en.wikipedia: hq_location_city London
    "MoonPay": {"city": "Miami"},  # en.wikipedia: hq_location_city Miami (CB: Dover, DE)
    "Valar Atomics": {"city": "El Segundo"},  # NEI Magazine 2025: corporate HQ in El Segundo (CB: 1007 N Orange St, Wilmington, DE)
}

# Namesakes the "most populous place of that name" rule gets wrong, settled by the
# company that sits there. (city, country) -> Wikidata item, or (lat, lon) when the
# right place wasn't among the search hits.
CITY_FIXES: dict[tuple[str, str], str | tuple[float, float]] = {
    ("Beverly Hills", "United States"): "Q127856",  # California, not the Florida CDP
    ("Lehi", "United States"): "Q1010595",  # Lehi, Utah (Podium), not Lehigh County, PA
    ("Alameda", "United States"): "Q490744",  # the city of Alameda (Sila), not the county
    ("Glendale", "United States"): "Q485716",  # Glendale, California (Age of Learning / ABCmouse)
    ("Chatham", "United States"): (40.7409, -74.3838),  # Chatham, New Jersey (DriveWealth)
}
# Districts and suburbs to their city, as on the other layers; spelling CB drops.
CITY_ALIASES = {
    ("Haidian District", "China"): "Beijing",
    ("Brooklyn", "United States"): "New York",
    ("Etobicoke", "Canada"): "Toronto",
    ("Surry Hills", "Australia"): "Sydney",
    ("St Leonards", "Australia"): "Launceston",  # firmus: St Leonards, a Launceston suburb (Tasmania)
    ("Mahe", "Seychelles"): "Victoria",  # Mahé is the island; Victoria is the city on it
    ("Munchen", "Germany"): "Munich",
    ("Sao Paulo", "Brazil"): "São Paulo",
    ("Saint Mande", "France"): "Saint-Mandé",
}
# City-states: CB Insights leaves the city blank for some of these.
CITY_STATES = {"Singapore", "Hong Kong", "Monaco", "Luxembourg"}
INDUSTRY_ALIASES = {"Industrial": "Industrials"}

CANDIDATES_QUERY = """
SELECT ?item ?coord ?pop ?ccl ?type WHERE {{
  VALUES ?item {{ {values} }}
  ?item wdt:P625 ?coord .
  OPTIONAL {{ ?item wdt:P1082 ?pop }}
  OPTIONAL {{ ?item wdt:P17 ?cc . ?cc rdfs:label ?ccl FILTER(lang(?ccl) = "en") }}
  OPTIONAL {{ ?item wdt:P31 ?type }}
}}
"""


def parse_table(page: str) -> list[dict]:
    """One record per company link; the source drops a few </tr><tr>, so rows are
    not trusted - each company is its link plus the six cells after it."""
    rows = []
    cell = r"\s*<td[^>]*>(.*?)</td>"
    pattern = re.compile(
        r'<td><a href="https://www\.cbinsights\.com/company/([^"]+)">(.*?)</a></td>' + cell * 6, re.S
    )
    for order, m in enumerate(pattern.finditer(page)):
        slug, name, val, joined, country, city, industry, investors = (html.unescape(re.sub(r"<[^>]+>", "", g)).strip()
                                                                        for g in m.groups())
        y = re.search(r"/(\d{4}|\d{2})$", joined)
        year = None
        if y:
            year = int(y.group(1)) if len(y.group(1)) == 4 else 2000 + int(y.group(1))
        rec = {
            "order": order,
            "slug": slug,
            "name": name,
            "valuation": float(val.replace("$", "").replace(",", "") or 0),
            "year": year,
            "country": country,
            "city": city,
            "industry": INDUSTRY_ALIASES.get(industry, industry),
            "investors": investors,
        }
        rec.update(ROW_FIXES.get(name, {}))
        rec["city"] = CITY_ALIASES.get((rec["city"], rec["country"]), rec["city"])
        if not rec["city"] and rec["country"] in CITY_STATES:
            rec["city"] = rec["country"]
        rows.append(rec)
    return rows


def search(name: str) -> list[str]:
    params = urllib.parse.urlencode({"action": "wbsearchentities", "search": name, "language": "en",
                                     "type": "item", "limit": 10, "format": "json"})
    req = urllib.request.Request(f"{WD_API}?{params}", headers={"User-Agent": USER_AGENT})
    res = http_json(req, 60)
    time.sleep(0.5)
    return [r["id"] for r in res.get("search", [])]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--top", type=int, default=500)
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page_path = RAW / "page.html"
    if args.refresh or not page_path.exists():
        req = urllib.request.Request(PAGE_URL, headers={"User-Agent": USER_AGENT})
        page_path.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    rows = parse_table(page_path.read_text(encoding="utf-8", errors="replace"))
    print(f"CB Insights: {len(rows)} unicorns")
    # Highest valuation first; ties keep the table's order.
    rows.sort(key=lambda r: (-r["valuation"], r["order"]))
    rows = rows[: args.top]
    print(f"  top {len(rows)}: {rows[0]['name']} ${rows[0]['valuation']}B .. {rows[-1]['name']} ${rows[-1]['valuation']}B")

    # ---- locate each (city, country) via Wikidata ------------------------------------
    pairs = sorted({(r["city"], r["country"]) for r in rows if r["city"]})
    search_path = RAW / "wd_search.json"
    found: dict[str, list[str]] = json.loads(search_path.read_text(encoding="utf-8")) if search_path.exists() and not args.refresh else {}
    for city, country in pairs:
        if city not in found:
            found[city] = search(city)
            search_path.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
        # A common name ("Victoria") may hide the right one past the first hits: add "City, Country".
        key = f"{city}, {country}"
        if key not in found:
            found[key] = search(key)
            search_path.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    cand_ids = sorted({q for city, country in pairs for q in found.get(city, []) + found.get(f"{city}, {country}", [])})
    cand_path = RAW / "wd_candidates.json"
    cands: dict[str, dict] = json.loads(cand_path.read_text(encoding="utf-8")) if cand_path.exists() and not args.refresh else {}
    todo = [q for q in cand_ids if q not in cands]
    for n in range(0, len(todo), 150):
        for r in sparql(CANDIDATES_QUERY.format(values=" ".join(f"wd:{q}" for q in todo[n : n + 150]))):
            c = cands.setdefault(qid(r["item"]["value"]), {"ll": point(r["coord"]["value"]), "pop": 0, "cc": [], "types": []})
            if "pop" in r:
                c["pop"] = max(c["pop"], float(r["pop"]["value"] or 0))
            if "ccl" in r:
                cc = COUNTRY_ALIASES.get(r["ccl"]["value"], r["ccl"]["value"])
                if cc not in c["cc"]:
                    c["cc"].append(cc)
            if "type" in r and qid(r["type"]["value"]) not in c["types"]:
                c["types"].append(qid(r["type"]["value"]))
        time.sleep(1)
    for q in todo:
        cands.setdefault(q, {"ll": None, "pop": 0, "cc": [], "types": []})
    cand_path.write_text(json.dumps(cands, ensure_ascii=False), encoding="utf-8")

    cities = Cities(RAW, args.refresh)  # for the city classes
    territory_names = set(TERRITORIES.values())

    def locate(city: str, country: str) -> dict | None:
        fix = CITY_FIXES.get((city, country))
        if isinstance(fix, tuple):
            return {"key": f"fix:{city}|{country}", "ll": list(fix)}
        if fix and cands.get(fix, {}).get("ll"):
            return {"key": fix, "ll": cands[fix]["ll"]}
        ok_cc = {country} | ({"China"} if country in territory_names else set())
        hits = list(dict.fromkeys(found.get(city, []) + found.get(f"{city}, {country}", [])))
        good = [q for q in hits if cands.get(q, {}).get("ll") and set(cands[q]["cc"]) & ok_cc]
        if not good:
            return None
        # A city-classed place with people beats a namesake building or region.
        best = max(good, key=lambda q: (bool(set(cands[q]["types"]) & cities.city_classes), cands[q]["pop"] > 0, cands[q]["pop"]))
        return {"key": best, "ll": cands[best]["ll"]}

    places: list[dict] = []
    place_idx: dict[str, int] = {}
    unicorns, missing = [], []
    for rank, r in enumerate(rows, 1):
        rec = {
            "r": rank,
            "n": r["name"],
            "u": r["slug"],
            "v": r["valuation"],
            "y": r["year"],
            "ind": r["industry"],
            "inv": r["investors"],
            "p": None,
        }
        loc = locate(r["city"], r["country"]) if r["city"] else None
        if loc:
            if loc["key"] not in place_idx:
                place_idx[loc["key"]] = len(places)
                places.append({"n": r["city"], "c": r["country"],
                               "lat": round(loc["ll"][0], 4), "lon": round(loc["ll"][1], 4)})
            rec["p"] = place_idx[loc["key"]]
        else:
            missing.append((r["name"], r["city"], r["country"]))
        unicorns.append(rec)

    result = {
        "source": "CB Insights, The Complete List of Unicorn Companies; city coordinates from Wikidata",
        "generated": time.strftime("%Y-%m-%d"),
        "places": places,
        "unicorns": unicorns,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(unicorns)} unicorns, {len(places)} cities")
    print("Not located:", missing)


if __name__ == "__main__":
    main()
