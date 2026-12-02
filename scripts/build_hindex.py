"""Build public/data/hindex.json: the 1,000 universities with the highest h-index, by city.

List:   OpenAlex (openalex.org, CC0) institutions of type "education", sorted by
        summary_stats.h_index: name, h-index, works and citations counted, homepage, the
        institution's city (a GeoNames city with its coordinates) and its relations to other
        institutions (parent, successor).
        Two kinds of entries are not universities in their own right and are left out:
          - systems and federations (University of California System, SUNY, University of London):
            their h-index counts again the papers of campuses that are listed themselves;
          - schools, institutes and centres inside a listed university (UCL Queen Square Institute
            of Neurology, Weill Cornell Medicine, the Center for Astrophysics at Harvard).
        The list is filled up to 1,000 from the next ranks. Universities since merged into another
        (Pierre-et-Marie-Curie -> Sorbonne Université) stay, with the successor named.
Places: that GeoNames city (one point per city; Harvard and MIT share Cambridge, MA).

Usage (from the project root):
    python -I scripts/build_hindex.py            # uses the cached answers in data-raw/hindex/
    python -I scripts/build_hindex.py --refresh  # download again (7 requests)
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "hindex"
OUT = ROOT / "public" / "data" / "hindex.json"
API = "https://api.openalex.org/institutions"
TOP = 1000
PAGES = 7  # 1,400 rows: room to fill up to 1,000 after the exclusions
FIELDS = "id,display_name,homepage_url,geo,summary_stats,works_count,cited_by_count,associated_institutions"

# Systems and federations: an umbrella over campuses or colleges listed on their own.
UMBRELLA = re.compile(r"\bSystem$|^State University of New York$|^City University of New York$|^University of London$|"
                      r"^National University of Ireland$|^Indiana University$|^Université de Lyon$|^Université du Québec$")
# A school, institute or centre whose parent university is in the list (by its name, so that member
# universities and grandes écoles of a federation - UVSQ, AgroParisTech, ENS Lyon - stay).
# (Not "...Medicine" alone: the London School of Hygiene & Tropical Medicine is a university of its own.)
SUBUNIT = re.compile(r"School of Medicine|Medical School|Medical College of|^Weill Cornell|\bHealth( System)?$|"
                     r"Institute of Neurology|Institute of Infectious|Laborator|Centre$|^Center for|Graduate School|"
                     r"College of (Agriculture|Veterinary)|^Courant Institute|^Blizard Institute|Division of", re.I)


def download() -> list[dict]:
    rows: list[dict] = []
    for page in range(1, PAGES + 1):
        q = urllib.parse.urlencode({"filter": "type:education", "sort": "summary_stats.h_index:desc",
                                    "per-page": 200, "page": page, "select": FIELDS})
        req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "data-globe build script"})
        rows += json.loads(urllib.request.urlopen(req, timeout=60).read())["results"]
        time.sleep(1)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    path = RAW / "institutions.json"
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if args.refresh or len(cache.get("rows", [])) < PAGES * 200:
        cache = {"fetched": time.strftime("%Y-%m-%d"), "rows": download()}
        path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    rows = cache["rows"]
    listed = {r["id"] for r in rows}

    kept, dropped = [], []
    for r in rows:
        parents = [a for a in r.get("associated_institutions") or []
                   if a["relationship"] in ("parent", "related") and a["type"] == "education" and a["id"] in listed]
        if UMBRELLA.search(r["display_name"]):
            dropped.append(("system", r["display_name"]))
        elif parents and SUBUNIT.search(r["display_name"]):
            dropped.append(("part of " + parents[0]["display_name"], r["display_name"]))
        else:
            kept.append(r)
    rows = kept[:TOP]
    print(f"Left out within the top {TOP}: {[d for d in dropped if True][:60]}")
    print(f"{len(rows)} universities, h-index {rows[0]['summary_stats']['h_index']} .. {rows[-1]['summary_stats']['h_index']}")

    places: list[dict] = []
    idx: dict[str, int] = {}
    out, missing = [], []
    for rank, r in enumerate(rows, 1):
        g = r.get("geo") or {}
        rec = {"r": rank, "n": r["display_name"], "h": r["summary_stats"]["h_index"],
               "wc": r["works_count"], "cc": r["cited_by_count"], "oa": r["id"].rsplit("/", 1)[-1], "p": None}
        if r.get("homepage_url"):
            rec["u"] = r["homepage_url"]
        now = [a["display_name"] for a in r.get("associated_institutions") or [] if a["relationship"] == "successor"]
        if now:
            rec["now"] = now[0]  # merged into
        key = g.get("geonames_city_id")
        if key and g.get("latitude") is not None:
            if key not in idx:
                idx[key] = len(places)
                country = {"The Netherlands": "Netherlands", "Türkiye": "Turkey", "Czechia": "Czech Republic"}.get(g["country"], g["country"])
                places.append({"n": g["city"], "c": country, "lat": round(g["latitude"], 4), "lon": round(g["longitude"], 4)})
            rec["p"] = idx[key]
        else:
            missing.append((rank, r["display_name"], g))
        out.append(rec)

    OUT.write_text(json.dumps({"source": "OpenAlex institutions (type education), by h-index",
                               "generated": cache["fetched"], "places": places, "universities": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} universities, {len(places)} cities;"
          f" {sum('now' in x for x in out)} since merged into another")
    print("Top cities:", collections.Counter(places[x["p"]]["n"] for x in out if x["p"] is not None).most_common(15))
    print("Countries:", collections.Counter(places[x["p"]]["c"] for x in out if x["p"] is not None).most_common(12))
    print("Not located:", missing)


if __name__ == "__main__":
    main()
