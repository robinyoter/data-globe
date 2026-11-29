"""Build public/data/oscars.json: Academy Award winners for acting and directing, at the
city where they were born.

List:   the winners tables of the five English Wikipedia articles "Academy Award for Best
        Actor / Actress / Supporting Actor / Supporting Actress / Director" (winner rows are
        shaded #FAEB86); checked against Wikidata's "award received" (P166) statements.
Places: Wikidata place of birth (P19), rolled up its "located in" (P131) chain to the city;
        fallback: the Wikipedia infobox birth_place.

Usage (from the project root):
    python -I scripts/build_oscars.py            # uses cached answers in data-raw/oscars/
    python -I scripts/build_oscars.py --refresh  # re-download everything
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
from geo_common import (  # noqa: E402
    Cities, batched, cached, fold_nearby, infobox_fields, linked_places, qid, sparql, wp,
)

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "oscars"
OUT = ROOT / "public" / "data" / "oscars.json"

# category id -> (Wikipedia article, Wikidata award items)
CATEGORIES = {
    "actor": ("Academy Award for Best Actor", ["Q103916"]),
    "actress": ("Academy Award for Best Actress", ["Q103618"]),
    "sactor": ("Academy Award for Best Supporting Actor", ["Q106291"]),
    "sactress": ("Academy Award for Best Supporting Actress", ["Q106301"]),
    "director": ("Academy Award for Best Director", ["Q103360", "Q3451157", "Q21995338"]),
}
# Directing duos credited through one article.
DUOS = {"Coen brothers": ["Joel Coen", "Ethan Coen"], "Daniels (directors)": ["Daniel Kwan", "Daniel Scheinert"]}
# Their Wikipedia titles redirect to the duo's article; the people have their own items.
ITEM = {"Daniel Kwan": "Q28746830", "Daniel Scheinert": "Q28746848"}
# Where the roll-up lands on a county, district or council area rather than a town:
# "self" keeps the birthplace itself (Chabua, not Dibrugarh district), a tuple names the city.
LONDON = ("London", 51.5072, -0.1276)
ROLLUP_FIX = {
    "City of Ekurhuleni Metropolitan Municipality": "self",  # Benoni
    "Dibrugarh district": "self",  # Chabua
    "Jasper County": "self",  # Hunt City, Illinois
    "Whitley County": "self",  # Packard, Kentucky
    "Anglesey": "self",  # Marian-glas
    "Hurstpierpoint and Sayers Common": "self",  # Hurstpierpoint
    "County Cork": ("Cork", 51.8985, -8.4756),  # Douglas, a suburb of Cork
    "City of Edinburgh": ("Edinburgh", 55.9533, -3.1883),
    "City of Westminster": LONDON,
    "Studio City": ("Los Angeles", 34.0522, -118.2437),  # a Los Angeles neighbourhood
    "Hollywood": ("Los Angeles", 34.0522, -118.2437),
    "Arlington County": ("Arlington", 38.8803, -77.1083),
    # Wikidata gives a parish or a hospital; the city it is in:
    "Hedvig Eleonora parish": ("Stockholm", 59.3293, 18.0686),  # Ingrid Bergman
    "Johannebergs församling": ("Gothenburg", 57.7089, 11.9746),  # Alicia Vikander
    "UCSF Health Saint Francis Hospital": ("San Francisco", 37.7749, -122.4194),  # Clint Eastwood
}
# Wikidata has only the colony (French Indochina). en.wikipedia: born in "Samrong Yong, a Cambodian
# village in the present-day Bati district of Takéo province" - placed at Bati district.
PERSON_FIX = {"Haing S. Ngor": ("Samrong Yong", "Cambodia", 11.2431, 104.8119)}
LONDON_BOROUGH = re.compile(r"^(London Borough of|Royal Borough of) ")
COUNTRY_WORDS = {
    "U.S.", "US", "USA", "United States", "United States of America", "UK", "U.K.", "United Kingdom", "England",
    "Scotland", "Wales", "Northern Ireland", "Ireland", "Canada", "Australia", "New Zealand", "France", "Germany",
    "Austria", "Italy", "Spain", "Mexico", "Russia", "Russian Empire", "Soviet Union", "Japan", "South Korea",
    "India", "South Africa", "Hungary", "Poland", "Sweden", "Netherlands", "Belgium", "Switzerland", "Greece",
    "Czechoslovakia", "Austria-Hungary", "German Empire", "British India", "Taiwan", "China", "Cambodia",
}

LINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]")
CEREMONY = re.compile(r"\[\[(\d+)(?:st|nd|rd|th) Academy Awards")
# A film cell: the link is in italics ('' or the bold-italic '''''), possibly inside {{sort|..|..}}.
FILM = re.compile(r"(?:(?<!')''|''''')(?:\{\{sort\|[^|]*\|)?\[\[")

PEOPLE_QUERY = """
SELECT ?item ?bp ?img ?born ?sex WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item wdt:P19 ?bp }}
  OPTIONAL {{ ?item wdt:P18 ?img }}
  OPTIONAL {{ ?item wdt:P569 ?born }}
  OPTIONAL {{ ?item wdt:P21 ?sex }}
}}
"""
AWARDS_QUERY = """
SELECT ?p ?award ?cer WHERE {{
  VALUES ?award {{ {values} }}
  ?p p:P166 ?st . ?st ps:P166 ?award . ?p wdt:P31 wd:Q5 .
  ?st pq:P805 ?cer .
}}
"""
CEREMONY_QUERY = """
SELECT ?cer ?label WHERE {{
  VALUES ?cer {{ {values} }}
  ?cer rdfs:label ?label FILTER(lang(?label) = "en")
}}
"""


def ceremony_year(n: int) -> int:
    """1st (May 1929) .. 5th (Nov 1932); none in 1933; from the 6th (1934) one a year."""
    return {1: 1929, 2: 1930, 3: 1930, 4: 1931, 5: 1932}.get(n, 1928 + n)


def parse(text: str, acting: bool) -> list[dict]:
    """Winner rows of one article's tables: [{'cer', 'people': [(title, text)], 'film': (text, title)}]."""
    wins: list[dict] = []
    cer, last = None, None
    for line in text.splitlines():
        if line.startswith("!"):
            m = CEREMONY.search(line)
            if m:
                cer = int(m.group(1))
            continue
        if line.startswith("|-"):
            last = None
            continue
        if cer is None or "faeb86" not in line.lower():
            continue
        m = re.search(r"FAEB86;?\"?\s*\|\s*(.*)$", line, re.I)
        content = m.group(1).strip() if m else ""
        if FILM.search(content):
            f = LINK.search(content)
            if last is not None and last["film"] is None and f:
                last["film"] = ((f.group(2) or f.group(1)).strip(), f.group(1).strip())
            continue
        # Acting tables mark the winner's name with ‡ (or † when posthumous); roles are bold too.
        if "[[" in content and (not acting or re.search(r"dagger|†|§", content, re.I)):
            people = []
            for t, x in LINK.findall(content):
                if t.startswith(("List of", "File:")):
                    continue
                people += [(n, n) for n in DUOS[t]] if t in DUOS else [(t.strip(), (x or t).strip())]
            last = {"cer": cer, "people": people, "film": None}
            wins.append(last)
    return wins


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    texts = cached(RAW / "wikitext.json", args.refresh, lambda: {
        art: wp({"action": "parse", "page": art, "prop": "wikitext", "redirects": 1})["parse"]["wikitext"]
        for art, _ in CATEGORIES.values()})

    # ---- winners from the Wikipedia tables ----------------------------------------------
    wins: list[dict] = []  # {'cat', 'cer', 'title', 'name', 'film'}
    for cat, (art, _) in CATEGORIES.items():
        rows = parse(texts[art], acting=cat != "director")
        per = collections.Counter(r["cer"] for r in rows)
        first = 1 if cat in ("actor", "actress", "director") else 9  # supporting awards from the 9th
        gaps = [n for n in range(first, max(per) + 1) if n not in per]
        print(f"{cat}: {len(rows)} winning rows, ceremonies {first}-{max(per)}, gaps {gaps}")
        if gaps:
            sys.exit(f"  {art}: no winner parsed for ceremonies {gaps}")
        for r in rows:
            for title, name in r["people"]:
                wins.append({"cat": cat, "cer": r["cer"], "title": title, "name": name,
                             "film": r["film"][0] if r["film"] else None})
    print(f"{len(wins)} wins")

    # ---- Wikipedia title -> Wikidata item -----------------------------------------------
    t_path = RAW / "titles.json"
    tq: dict[str, dict] = json.loads(t_path.read_text(encoding="utf-8")) if t_path.exists() and not args.refresh else {}
    todo = sorted({w["title"] for w in wins} - set(tq))
    for n in range(0, len(todo), 50):
        batch = todo[n: n + 50]
        res = wp({"action": "query", "titles": "|".join(batch), "redirects": 1, "prop": "pageprops",
                  "ppprop": "wikibase_item"}).get("query", {})
        norm = {x["from"]: x["to"] for x in res.get("normalized", [])}
        redir = {x["from"]: x["to"] for x in res.get("redirects", [])}
        pages = {p["title"]: p for p in res.get("pages", [])}
        for t in batch:
            t2 = redir.get(norm.get(t, t), norm.get(t, t))
            pg = pages.get(t2, {})
            tq[t] = {"title": t2, "qid": pg.get("pageprops", {}).get("wikibase_item")}
    t_path.write_text(json.dumps(tq, ensure_ascii=False), encoding="utf-8")
    for t, q in ITEM.items():
        tq[t] = {"title": t, "qid": q}
    no_item = sorted({w["title"] for w in wins if not tq[w["title"]]["qid"]})
    if no_item:
        sys.exit(f"No Wikidata item for: {no_item}")

    # ---- cross-check with Wikidata P166 --------------------------------------------------
    award_cat = {a: c for c, (_, items) in CATEGORIES.items() for a in items}
    wd = cached(RAW / "wd_awards.json", args.refresh,
                lambda: batched(AWARDS_QUERY, list(award_cat), 10, "awards"))
    cer_ids = sorted({qid(r["cer"]["value"]) for r in wd})
    cer_lbl = {qid(r["cer"]["value"]): r["label"]["value"]
               for r in cached(RAW / "wd_ceremonies.json", args.refresh,
                               lambda: batched(CEREMONY_QUERY, cer_ids, 150, "ceremonies"))}
    wd_set = set()
    for r in wd:
        m = re.match(r"(\d+)", cer_lbl.get(qid(r["cer"]["value"]), ""))
        if m:
            wd_set.add((award_cat[qid(r["award"]["value"])], int(m.group(1)), qid(r["p"]["value"])))
    wp_set = {(w["cat"], w["cer"], tq[w["title"]]["qid"]) for w in wins}
    print(f"Wikidata check: {len(wp_set & wd_set)} agree, {len(wp_set - wd_set)} only in Wikipedia, "
          f"{len(wd_set - wp_set)} only in Wikidata")
    for x in sorted(wp_set - wd_set):
        print("  only Wikipedia:", x, next(w["name"] for w in wins if tq[w["title"]]["qid"] == x[2]))
    for x in sorted(wd_set - wp_set):
        print("  only Wikidata: ", x)

    # ---- people: birthplace, portrait, birth year, sex -----------------------------------
    qids = sorted({tq[w["title"]]["qid"] for w in wins})
    info: dict[str, dict] = {}
    for r in cached(RAW / "wd_people.json", args.refresh, lambda: batched(PEOPLE_QUERY, qids, 120, "people")):
        it = info.setdefault(qid(r["item"]["value"]), {"bp": None, "img": None, "born": None, "sex": None})
        if "bp" in r and not it["bp"]:
            it["bp"] = qid(r["bp"]["value"])
        if "img" in r and not it["img"]:
            it["img"] = r["img"]["value"].replace("http://", "https://", 1) + "?width=160"
        y = r.get("born", {}).get("value", "")[:4]
        if y.isdigit() and not it["born"]:
            it["born"] = int(y)
        if "sex" in r and not it["sex"]:
            it["sex"] = {"Q6581072": "f", "Q6581097": "m"}.get(qid(r["sex"]["value"]))

    cities = Cities(RAW, args.refresh)
    cities.load({it["bp"] for it in info.values() if it["bp"]})

    # Wikipedia infobox for whoever Wikidata can't place.
    wiki_path = RAW / "wiki_places.json"
    wiki: dict[str, dict] = json.loads(wiki_path.read_text(encoding="utf-8")) if wiki_path.exists() and not args.refresh else {}
    title_of = {tq[w["title"]]["qid"]: tq[w["title"]]["title"] for w in wins}
    need = [q for q in qids if not (info.get(q, {}).get("bp") and cities.city(info[q]["bp"]))]
    for q in need:
        if q in wiki:
            continue
        page = wp({"action": "parse", "page": title_of[q], "prop": "wikitext", "section": 0, "redirects": 1})
        f = infobox_fields(page.get("parse", {}).get("wikitext", ""))
        raw = f.get("birth_place", "")
        wiki[q] = {"raw": raw[:200], "cands": linked_places(raw, COUNTRY_WORDS) if raw else []}
        wiki_path.write_text(json.dumps(wiki, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(0.3)
    cities.load({c["qid"] for q in need for c in wiki.get(q, {}).get("cands", [])[:1] if c.get("qid")})

    places: list[dict] = []
    place_idx: dict[str, int] = {}

    def add_place(key: str, name: str, country: str, ll) -> int:
        if key not in place_idx:
            place_idx[key] = len(places)
            places.append({"n": re.sub(r",.*$", "", name), "c": country, "lat": round(ll[0], 4), "lon": round(ll[1], 4)})
        return place_idx[key]

    people, missing = [], []
    by_q: dict[str, list[dict]] = collections.defaultdict(list)
    for w in wins:
        by_q[tq[w["title"]]["qid"]].append(w)
    for q, ws in by_q.items():
        it = info.get(q, {})
        ws.sort(key=lambda w: w["cer"])
        rec = {
            "n": ws[0]["name"],
            "g": it.get("sex") or ("f" if ws[0]["cat"] in ("actress", "sactress") else "m"),
            "b": it.get("born"),
            "p": None,
            "aw": [{"c": w["cat"], "y": ceremony_year(w["cer"]), "f": w["film"]} for w in ws],
            "w": "https://en.wikipedia.org/wiki/" + title_of[q].replace(" ", "_"),
        }
        if it.get("img"):
            rec["img"] = it["img"]
        start = it.get("bp")
        city = cities.city(start) if start else None
        if not city:
            cand = (wiki.get(q, {}).get("cands") or [None])[0]
            start = cand["qid"] if cand and cand.get("qid") else None
            city = cities.city(start) if start else None
        in_london = start and "Q23306" in cities.chain(start)  # Greater London: Croydon, Putney, Bow ...
        fix = city and (LONDON if in_london or LONDON_BOROUGH.match(city["name"]) else ROLLUP_FIX.get(city["name"]))
        if fix == "self":
            nd = cities.nodes[start]
            city = {**city, "key": start, "name": nd["name"], "ll": nd["ll"]}
        elif fix:
            city = {**city, "key": f"fix:{fix[0]}", "name": fix[0], "ll": list(fix[1:])}
        if rec["n"] in PERSON_FIX:
            name, country, lat, lon = PERSON_FIX[rec["n"]]
            city = {"key": f"fix:{name}", "name": name, "country": country, "ll": [lat, lon]}
        if city:
            rec["p"] = add_place(city["key"], city["name"], city["country"], city["ll"])
        else:
            missing.append((rec["n"], wiki.get(q, {}).get("raw", "")))
        people.append(rec)

    places = fold_nearby(places, people)
    people.sort(key=lambda r: (r["aw"][0]["y"], r["n"]))
    OUT.write_text(json.dumps({"source": "en.wikipedia Academy Award winners tables; birthplaces from Wikidata",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "people": people},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(people)} people, {sum(len(p['aw']) for p in people)} wins, "
          f"{len(places)} places")
    print("Not located:", missing)


if __name__ == "__main__":
    main()
