"""Build public/data/ph.json: the most-viewed performers on Pornhub, at the city where they were born.

List:   data-src/ph_most_viewed.tsv - the first six pages of Pornhub's performer ranking sorted by
        video views (351 names, 4.2 billion down to 285 million), copied by hand from the site on
        2026-12-03: name, number of videos, views as the site shows them ("4.2B").
Places: the performer's Wikidata item (found by name among people whose occupation is pornographic
        actor),
        place of birth rolled up to the city like the other sections (scripts/people_places.py);
        else the birthplace the performer has made public, found by a web search, with its source
        in WEB below. Couples, studios and anonymous channels have no birthplace and drop out, as
        does anyone known only by country. The first KEEP located performers are kept, and "listed" is
        how far down the ranking they reach.

Usage (from the project root):
    python -I scripts/build_ph.py            # uses cached answers in data-raw/ph/
    python -I scripts/build_ph.py --refresh  # re-download
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import batched, cached, page_items, qid, sparql  # noqa: E402
from people_places import Birthplaces, PlaceIndex  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data-src" / "ph_most_viewed.tsv"
RAW = ROOT / "data-raw" / "ph"
OUT = ROOT / "public" / "data" / "ph.json"
LISTED = "2026-12-03"
KEEP = 200

# Everyone whose occupation is pornographic actor or a kind of it, by English (or any-language) name.
NAMES_QUERY = """
SELECT ?p ?name WHERE {
  ?p wdt:P106/wdt:P279* wd:Q488111 ; rdfs:label|skos:altLabel ?name .
  FILTER(LANG(?name) IN ("en", "mul"))
}
"""
ITEMS_QUERY = """
SELECT ?p ?label ?title ?links ?bp WHERE {{
  VALUES ?p {{ {values} }}
  ?p wikibase:sitelinks ?links .
  OPTIONAL {{ ?p rdfs:label ?label FILTER(lang(?label) = "en") }}
  OPTIONAL {{ ?p wdt:P19 ?bp }}
  OPTIONAL {{ ?a schema:about ?p ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?title }}
}}
"""

# Performers Wikidata has no birthplace for: the town they say they were born in (an en.wikipedia
# title), their sex, and where they said it.
# A city from a biography site counts only where IMDb or Wikipedia agrees on the state or country.
WEB: dict[str, tuple[str, str, str]] = {
    "Tyler Nixon": ("Redondo Beach, California", "m", "https://m.imdb.com/name/nm5351527"),
    "Jason Luv": ("Lafayette, Louisiana", "m", "https://www.legit.ng/ask-legit/biographies/1462314-jason-luvs-biography-age-height-zodiac-sign-girlfriend-net-worth/"),  # IMDb: Louisiana
    "Mark Rockwell": ("San Francisco", "m", "https://m.imdb.com/it/name/nm2953651/bio"),
    "Kenzie Reeves": ("Concord, New Hampshire", "f", "https://m.imdb.com/es/name/nm8973633/trivia"),  # "from Concord"; born in New Hampshire
    "Lexi Luna": ("Indianapolis", "f", "https://m.imdb.com/name/nm8423791"),
    "Alexis Crystal": ("Prague", "f", "https://www.thecityceleb.com/biography/celebrity/actress/alexis-crystal-biography-movies-tv-series-age-instagram-net-worth-height-nationality/"),  # IMDb: Czech Republic
    "Stacy Cruz": ("Frýdek-Místek", "f", "https://www.thecityceleb.com/biography/celebrity/actress/stacy-cruz-biography-age-height-net-worth-parents-adult-films-boyfriend-modelling-career/"),  # TMDB: Czech Republic
    "Lily Phillips": ("Denby", "f", "https://thetab.com/2025/01/08/inside-lily-phillipss-surprising-normal-life-before-she-got-famous-on-onlyfans"),  # Wikipedia: Derbyshire
}
SEX_FIX = {"Lulu Chu": "f", "Kristen Scott": "f"}  # Wikidata has no sex for them


def load_json(path: Path, refresh: bool) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() and not refresh else {}


def fold(name: str) -> str:
    """Names compared without case or accents: 'Jordi El Nino Polla' is 'Jordi El Niño Polla'."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", name.lower().strip()) if not unicodedata.combining(ch))


def shown(name: str) -> str:
    """'ANGELA WHITE' -> 'Angela White'; other names as the site writes them."""
    return name.title() if name.isupper() and " " in name else name


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    with SRC.open(encoding="utf-8") as f:
        rows = [{"pos": int(r["pos"]), "name": r["name"], "videos": int(r["videos"]), "views": int(r["views"])}
                for r in csv.DictReader(f, delimiter="\t")]
    print(f"{len(rows)} performers: {rows[0]['name']} {rows[0]['views']:,} .. {rows[-1]['name']} {rows[-1]['views']:,}")

    # ---- Wikidata items: people in adult film, matched by name ---------------------------------
    adult = cached(RAW / "adult_names.json", args.refresh,
                   lambda: [[qid(x["p"]["value"]), x["name"]["value"]] for x in sparql(NAMES_QUERY)])
    by_name: dict[str, list[str]] = {}
    for q, n in adult:
        by_name.setdefault(fold(n), [])
        if q not in by_name[fold(n)]:
            by_name[fold(n)].append(q)
    cands = sorted({q for r in rows for q in by_name.get(fold(r["name"]), [])})
    path = RAW / "items.json"
    items = load_json(path, args.refresh)
    todo = [q for q in cands if q not in items]
    if todo:
        for x in batched(ITEMS_QUERY, todo, 200, "performers"):
            it = items.setdefault(qid(x["p"]["value"]), {"label": None, "title": None, "links": 0, "bp": False})
            it["label"] = it["label"] or x.get("label", {}).get("value")
            it["title"] = it["title"] or x.get("title", {}).get("value")
            it["links"] = max(it["links"], int(x["links"]["value"]))
            it["bp"] = it["bp"] or "bp" in x
        path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    match: dict[str, str] = {}
    for r in rows:  # one item per performer; a name that is someone's main label wins over an alias
        qs = [q for q in by_name.get(fold(r["name"]), []) if q in items and q not in match.values()]
        if qs:  # namesakes: the one with a birthplace, then the better-known one
            match[r["name"]] = max(qs, key=lambda q: (fold(items[q]["label"] or "") == fold(r["name"]),
                                                      items[q]["bp"], items[q]["title"] is not None, items[q]["links"]))
    print(f"Wikidata: {len(match)} of {len(rows)} matched")

    bp = Birthplaces(RAW, args.refresh)
    bp.load([], items={n: (n, q, items[q]["title"]) for n, q in match.items()})
    towns = page_items([t for t, _, _ in WEB.values()], RAW / "towns.json", args.refresh)
    bp.cities.load({q for q in towns.values() if q})

    places = PlaceIndex()
    out, missing = [], []
    for r in rows:
        name, q = r["name"], match.get(r["name"])
        city, sex, how = None, None, None
        if q:
            city, sex, how = bp.city(name), bp.info.get(q, {}).get("sex") or SEX_FIX.get(name), "wikidata"
            if not city:
                b = bp.info.get(q, {}).get("bp")
                print(f"  #{r['pos']} {name} ({q}): Wikidata birthplace {bp.cities.nodes.get(b, {}).get('name', b)}")
        if not city and name in WEB:
            town, sex, _src = WEB[name]
            tq = towns.get(town)
            city = bp.settle(tq)
            if city and city["key"] != tq and tq in bp.cities.nodes and bp.cities.nodes[tq]["ll"]:
                nd = bp.cities.nodes[tq]  # the town itself, not the city it rolls up to
                city = {"key": tq, "name": nd["name"], "country": city["country"], "ll": nd["ll"]}
            how = "web"
        if not city:
            missing.append((r["pos"], name))
            continue
        if len(out) == KEEP:
            continue
        rec = {"r": r["pos"], "n": shown(name),
               "v": r["views"], "vd": r["videos"], "p": places.add(city)}
        if q and items[q]["title"]:
            rec["w"] = items[q]["title"]
        if sex:
            rec["s"] = sex
        rec["how"] = how
        out.append(rec)

    for rec in out:
        rec.pop("how")
    OUT.write_text(json.dumps({"source": "Pornhub performer ranking by video views", "generated": LISTED,
                               "listed": out[-1]["r"], "places": places.places, "performers": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} performers (down to #{out[-1]['r']}), {len(places.places)} places")
    print("Sex:", collections.Counter(x.get("s") for x in out))
    print("Top places:", collections.Counter(places.places[x["p"]]["n"] for x in out).most_common(12))
    print("Countries:", collections.Counter(places.places[x["p"]]["c"] for x in out).most_common(12))
    print(f"Not located ({len(missing)}):", missing)


if __name__ == "__main__":
    main()
