"""Build public/data/private.json: the world's largest privately held (non-state) companies,
at their headquarters city - every one with revenue of $10 billion or more.

List:   en.wikipedia "List of largest private non-governmental companies by revenue" (the
        world, revenue >= $10B, mixed years). US companies are refreshed from Forbes "America's
        Largest Private Companies" 2025 (revenue, HQ city), and the Forbes companies of
        $10B+ that the Wikipedia list lacks are added.
Places: US - the Forbes city ("Minneapolis, Minnesota" as a Wikipedia article). Elsewhere -
        Wikidata headquarters (P159) rolled up to the city; fallback: the Wikipedia infobox.

Usage (from the project root):
    python -I scripts/build_private.py            # uses cached answers in data-raw/private/
    python -I scripts/build_private.py --refresh  # re-download everything
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import (  # noqa: E402
    USER_AGENT, Cities, batched, cached, fold_nearby, http_json, infobox_fields, linked_places, plain_text, qid, wp,
)

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "private"
OUT = ROOT / "public" / "data" / "private.json"
PAGE = "List of largest private non-governmental companies by revenue"
FORBES_URL = "https://www.forbes.com/forbesapi/org/largest-private-companies/2025/position/true.json?limit=300"
MIN_REVENUE = 10.0  # $B

COUNTRY = {"UK": "United Kingdom", "USA": "United States", "US": "United States", "Brasil": "Brazil"}
# Wikipedia name -> Forbes uri where the two lists name the company differently.
FORBES_ALIAS = {
    "H-E-B": "h-e-b", "Enterprise Holdings": "enterprise-mobility", "Wegmans": "wegmans-food-markets",
    "Graybar": "graybar-electric", "S. C. Johnson & Son": "sc-johnson-son", "Jones Financial (Edward Jones)": "edward-jones",
}
# Company (as named in the list) -> the Wikipedia article of its headquarters city, where the
# list links no article (or a missing one) and so neither Wikidata nor an infobox can give it.
HQ_FIX = {
    "Zenkyoren": "Tokyo",  # JA Kyosai federation, Hirakawacho, Chiyoda
    "Andel Group": "Svinninge, Holbæk",  # andel.dk: head office in Svinninge
    "Aéma Groupe": "Paris",  # Wikidata P159
    "VGZ": "Arnhem",  # Cooperatie VGZ, Arnhem
    "Debeka": "Koblenz",  # Wikidata P159
    "CZ Group": "Tilburg",  # CZ health insurer, Tilburg
    "In Vivo": "Paris",  # InVivo group, Wikidata P159 (16th arrondissement)
    "Menzis": "Wageningen",  # Wikidata P159
    "Copersugar": "São Paulo",  # Copersucar, Wikidata P159
    # Wikidata / the infobox give a building, a canton or the US member firm:
    "Nationwide": "Columbus, Ohio",  # One Nationwide Plaza, Columbus
    "The Guardian Life Insurance Company of America": "New York City",  # infobox: "New York City, U.S." unlinked
    "Coop Group": "Basel",  # P159 is the canton of Basel-Stadt
    "Deloitte": "London",  # Deloitte Touche Tohmatsu Ltd, London (P159 lists Deloitte US in New York)
    "SpaceX": "Starbase, Texas",  # moved its headquarters from Hawthorne to Starbase in 2024
    "Ineos": "London",  # head office in Knightsbridge, London (P159 gives the Luxembourg holding)
    "Mercadona": "Valencia",  # Tavernes Blanques, Valencia (P159 also lists its Portuguese arm in Gaia)
}
# Spelling slips in the list.
NAME_FIX = {"Zheijiang Geely Holding Group": "Zhejiang Geely Holding Group", "Copersugar": "Copersucar"}
# Listed by Wikipedia but not (or no longer) privately held.
NOT_PRIVATE = {
    "Ingram Micro": "listed on the NYSE since its IPO in October 2024",
    "Tech Data": "merged into the listed TD Synnex in 2021",
    "Pilot Flying J": "wholly owned by Berkshire Hathaway since January 2024",
    "Groupe Casino": "Casino Guichard-Perrachon is listed on Euronext Paris",
}
COUNTRY_WORDS = {
    "U.S.", "US", "USA", "United States", "UK", "U.K.", "United Kingdom", "England", "Scotland", "Germany",
    "France", "Switzerland", "Netherlands", "The Netherlands", "Italy", "Spain", "Sweden", "Finland", "Denmark",
    "Norway", "Belgium", "Austria", "Luxembourg", "Ireland", "China", "People's Republic of China", "Japan",
    "South Korea", "India", "Singapore", "Hong Kong", "Canada", "Brazil", "Mexico", "Australia", "Russia",
    "Taiwan", "Indonesia", "Thailand", "Malaysia", "Philippines", "Turkey", "United Arab Emirates", "Chile",
}
STOP = {"inc", "co", "company", "corp", "corporation", "group", "holdings", "holding", "the", "llc", "lp", "ltd",
        "enterprises", "companies", "of", "and", "international"}

HQ_QUERY = """
SELECT ?item ?hq WHERE {{
  VALUES ?item {{ {values} }}
  ?item wdt:P159 ?hq .
}}
"""


def norm(name: str) -> str:
    name = re.sub(r"\(.*?\)", " ", name.lower()).replace("&", " ")
    return " ".join(w for w in re.sub(r"[^a-z0-9 ]+", " ", name).split() if w not in STOP)


def parse_wikipedia(wikitext: str) -> list[dict]:
    i = wikitext.index("{|")
    table = wikitext[i: wikitext.index("\n|}", i)]
    rows = []
    for chunk in table.split("\n|-")[1:]:
        cells: list[str] = []
        for line in chunk.split("\n"):
            if line.startswith("|") and not line.startswith(("|}", "|+")):
                cells += line[1:].split("||")
        if len(cells) < 4:
            continue
        link = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", cells[1])
        rev = plain_text(cells[2])
        m = re.match(r"\s*([\d.,]+)\s*(?:\((\d{4}(?:/\d{2,4})?))?", rev)
        value = float(m.group(1).replace(",", ".")) if m else None
        country = plain_text(cells[3]).strip()
        founded = re.search(r"\d{4}", plain_text(cells[4])) if len(cells) > 4 else None
        rows.append({
            "name": (link.group(2) or link.group(1)).strip() if link else plain_text(cells[1]).strip(),
            "article": link.group(1).strip() if link else None,
            "rev": value,
            "year": m.group(2) if m and m.group(2) else None,
            "country": COUNTRY.get(country, country),
            "founded": int(founded.group()) if founded else None,
        })
    return rows


def fetch_forbes() -> dict:
    return http_json(urllib.request.Request(FORBES_URL, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    wiki = cached(RAW / "wikipedia_list.json", args.refresh,
                  lambda: {"wikitext": wp({"action": "parse", "page": PAGE, "prop": "wikitext"})["parse"]["wikitext"]})
    rows = parse_wikipedia(wiki["wikitext"])
    forbes = cached(RAW / "forbes_us_2025.json", args.refresh, fetch_forbes)["organizationList"]["organizationsLists"]
    print(f"Wikipedia: {len(rows)} companies; Forbes US: {len(forbes)}")
    print("  not private any more, dropped:", [r["name"] for r in rows if r["name"] in NOT_PRIVATE])
    rows = [r for r in rows if r["name"] not in NOT_PRIVATE]

    # ---- refresh US rows from Forbes 2025, add the $10B+ Forbes companies Wikipedia lacks --
    f_by = {norm(f["organizationName"]): f for f in forbes}
    used = set()
    for r in rows:
        if r["country"] != "United States":
            continue
        f = (next((x for x in forbes if x["uri"] == FORBES_ALIAS.get(r["name"])), None)
             or f_by.get(norm(r["name"])) or (f_by.get(norm(r["article"])) if r["article"] else None))
        if f:
            used.add(f["uri"])
            r.update(rev=round(f["revenue"] / 1000, 2), year="2025", forbes=f["uri"], city=f.get("city"), state=f.get("state"))
    print(f"  US rows matched to Forbes: {len(used)} of {sum(r['country'] == 'United States' for r in rows)}")
    print("  unmatched US rows:", [r["name"] for r in rows if r["country"] == "United States" and "forbes" not in r])
    for f in forbes:
        if f["uri"] not in used and f.get("revenue") and f["revenue"] / 1000 >= MIN_REVENUE:
            rows.append({"name": f["organizationName"].strip(), "article": None, "rev": round(f["revenue"] / 1000, 2),
                         "year": "2025", "country": "United States", "founded": None, "forbes": f["uri"],
                         "city": f.get("city"), "state": f.get("state")})
            print("  added from Forbes:", f["organizationName"].strip(), f["revenue"] / 1000)
    dropped = [(r["name"], r["rev"]) for r in rows if (r["rev"] or 0) < MIN_REVENUE]
    rows = sorted((r for r in rows if (r["rev"] or 0) >= MIN_REVENUE), key=lambda r: -r["rev"])
    print(f"  below ${MIN_REVENUE:.0f}B after the Forbes refresh, dropped: {dropped}")
    print(f"{len(rows)} companies with revenue >= ${MIN_REVENUE:.0f}B")

    # ---- US: Forbes city as a Wikipedia article -----------------------------------------
    t_path = RAW / "titles.json"
    titles: dict[str, dict | None] = json.loads(t_path.read_text(encoding="utf-8")) if t_path.exists() and not args.refresh else {}
    def resolve(want: set[str]) -> None:
        todo = sorted(t for t in want if t and t not in titles)
        for n in range(0, len(todo), 50):
            batch = todo[n: n + 50]
            res = wp({"action": "query", "titles": "|".join(batch), "redirects": 1, "prop": "coordinates|pageprops",
                      "ppprop": "wikibase_item|disambiguation", "coprimary": "primary", "colimit": "max"}).get("query", {})
            nrm = {x["from"]: x["to"] for x in res.get("normalized", [])}
            red = {x["from"]: x["to"] for x in res.get("redirects", [])}
            pages = {p["title"]: p for p in res.get("pages", [])}
            for t in batch:
                t2 = red.get(nrm.get(t, t), nrm.get(t, t))
                pg = pages.get(t2)
                co = (pg or {}).get("coordinates", [None])[0]
                pp = (pg or {}).get("pageprops", {})
                titles[t] = None if not pg or pg.get("missing") or "disambiguation" in pp else {
                    "page": t2, "qid": pp.get("wikibase_item"), "ll": [co["lat"], co["lon"]] if co else None}
        t_path.write_text(json.dumps(titles, ensure_ascii=False), encoding="utf-8")

    resolve({f"{r['city']}, {r['state']}" for r in rows if r.get("city") and r.get("state")}
            | {r["article"] for r in rows if r["article"]})

    # The Wikipedia list names some companies twice (MassMutual under two titles).
    seen: set[str] = set()
    deduped = []
    for r in rows:
        key = (titles.get(r["article"]) or {}).get("page") if r["article"] else None
        key = key or norm(r["name"])
        if key in seen:
            print("  duplicate dropped:", r["name"], r["rev"])
            continue
        seen.add(key)
        deduped.append(r)
    rows = deduped

    # ---- elsewhere: Wikidata headquarters -> city; fallback the infobox ------------------
    comp_q = {r["article"]: (titles.get(r["article"]) or {}).get("qid") for r in rows if r["article"] and not r.get("city")}
    hq_rows = cached(RAW / "wd_hq.json", args.refresh,
                     lambda: batched(HQ_QUERY, sorted({q for q in comp_q.values() if q}), 100, "headquarters"))
    hq: dict[str, list[str]] = {}
    for x in hq_rows:
        hq.setdefault(qid(x["item"]["value"]), []).append(qid(x["hq"]["value"]))
    cities = Cities(RAW, args.refresh)
    cities.load({h for hs in hq.values() for h in hs})

    box_path = RAW / "infobox.json"
    box: dict[str, dict] = json.loads(box_path.read_text(encoding="utf-8")) if box_path.exists() and not args.refresh else {}
    need = [a for a, q in comp_q.items() if not any(cities.city(h) for h in hq.get(q or "", []))]
    for a in need:
        if a in box:
            continue
        page = wp({"action": "parse", "page": titles[a]["page"] if titles.get(a) else a, "prop": "wikitext",
                   "section": 0, "redirects": 1})
        f = infobox_fields(page.get("parse", {}).get("wikitext", ""))
        raw = next((f[k] for k in ("hq_location_city", "hq_location", "headquarters", "location_city", "location")
                    if plain_text(f.get(k, "")).strip()), "")
        box[a] = {"raw": raw[:200], "cands": linked_places(raw, COUNTRY_WORDS) if raw else []}
        box_path.write_text(json.dumps(box, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(0.3)
    cities.load({c["qid"] for a in need for c in box.get(a, {}).get("cands", [])[:1] if c.get("qid")})

    # Infobox with the city as plain text ("Tianjin", "Utrecht, Netherlands"): look it up as an article.
    country_of = {r["article"]: r["country"] for r in rows if r["article"]}

    def text_titles(a: str) -> list[str]:
        if box.get(a, {}).get("cands"):
            return []
        town = plain_text(box.get(a, {}).get("raw", "")).split(",")[0].strip()
        return [f"{town}, {country_of[a]}", town] if town else []

    resolve({t for a in need for t in text_titles(a)} | set(HQ_FIX.values()))
    cities.load({titles[t]["qid"] for t in {t for a in need for t in text_titles(a)} | set(HQ_FIX.values())
                 if titles.get(t) and titles[t]["qid"]})

    def text_city(a: str) -> dict | None:
        for t in text_titles(a):
            hit = titles.get(t)
            c = cities.city(hit["qid"]) if hit and hit["qid"] else None
            if c and c["country"] in (country_of[a], ""):
                return c
        return None

    places: list[dict] = []
    idx: dict[str, int] = {}

    def add_place(key: str, name: str, country: str, ll) -> int:
        if key not in idx:
            idx[key] = len(places)
            places.append({"n": re.sub(r",.*$", "", name), "c": country, "lat": round(ll[0], 4), "lon": round(ll[1], 4)})
        return idx[key]

    out, missing = [], []
    for rank, r in enumerate(rows, 1):
        rec = {"r": rank, "n": NAME_FIX.get(r["name"], r["name"]), "rev": r["rev"], "y": r["year"], "c": r["country"], "f": r["founded"],
               "p": None}
        if r["article"]:
            rec["w"] = "https://en.wikipedia.org/wiki/" + (titles.get(r["article"]) or {"page": r["article"]})["page"].replace(" ", "_")
        if r.get("forbes"):
            rec["fb"] = r["forbes"]
        if r["name"] in HQ_FIX:  # the named town itself, not rolled up (Svinninge, not its municipality)
            t = titles[HQ_FIX[r["name"]]]
            ll = t["ll"] or cities.nodes.get(t["qid"], {}).get("ll")
            rec["p"] = add_place(t["qid"] or t["page"], t["page"], r["country"], ll)
        elif r.get("city"):
            t = titles.get(f"{r['city']}, {r['state']}")
            if t and t["ll"]:
                rec["p"] = add_place(t["qid"] or t["page"], r["city"], r["country"], t["ll"])
        else:
            q = comp_q.get(r["article"])
            city = next((c for h in hq.get(q or "", []) if (c := cities.city(h))), None)
            if not city:
                cand = (box.get(r["article"] or "", {}).get("cands") or [None])[0]
                city = cities.city(cand["qid"]) if cand and cand.get("qid") else None
            if not city and r["article"]:
                city = text_city(r["article"])
            if city:
                rec["p"] = add_place(city["key"], city["name"], city["country"] or r["country"], city["ll"])
        if rec["p"] is None:
            missing.append((r["name"], r["country"], r.get("city"), box.get(r["article"] or "", {}).get("raw", "")[:60]))
        out.append(rec)

    print("Not located:", missing)
    places = fold_nearby(places, out)
    OUT.write_text(json.dumps({"source": "en.wikipedia List of largest private non-governmental companies by revenue; "
                                         "Forbes America's Largest Private Companies 2025",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "companies": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} companies, {len(places)} cities")


if __name__ == "__main__":
    main()
