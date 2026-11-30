"""Build public/data/chess.json: chess grandmasters (and the world champions) at the city where
they were born.

List:   en.wikipedia "List of chess grandmasters" - every FIDE grandmaster since 1950 with FIDE ID,
        birth date, birthplace (mostly from the player's FIDE title application), title year,
        federation and sex. World champions (open and women's) are tagged from CHAMPIONS; the
        early champions who never held the GM title (Steinitz ... Alekhine, Menchik ...) are added.
Places: the list's Birthplace cell (the linked place, rolled up to its city via Wikidata);
        where it is empty or only names a country: Wikidata place of birth (P19, found through the
        player's article or FIDE ID), then the article infobox birth_place. Nobody is placed at a
        country: a player with no known birthplace is only counted.

Usage (from the project root):
    python -I scripts/build_chess.py            # uses cached answers in data-raw/chess/
    python -I scripts/build_chess.py --refresh  # re-download everything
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
    Cities, batched, cached, fold_nearby, infobox_fields, km, linked_places, plain_text, qid, sparql, wp,
)
from city_links import parse_wikitable  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "chess"
OUT = ROOT / "public" / "data" / "chess.json"
PAGE = "List of chess grandmasters"
LINK = re.compile(r"\[\[([^\]|#]+)(?:\|([^\]]*))?\]\]")

# World champions: article title -> (kind, years). "w" = World Chess Champion (with the FIDE
# champions of the 1993-2006 split), "ww" = Women's World Chess Champion. en.wikipedia
# "World Chess Championship" / "Women's World Chess Championship"; as of December 2026
# (Gukesh - Sindarov and Ju Wenjun - Vaishali matches not yet decided).
CHAMPIONS: dict[str, tuple[str, str]] = {
    "Wilhelm Steinitz": ("w", "1886–1894"),
    "Emanuel Lasker": ("w", "1894–1921"),
    "José Raúl Capablanca": ("w", "1921–1927"),
    "Alexander Alekhine": ("w", "1927–1935, 1937–1946"),
    "Max Euwe": ("w", "1935–1937"),
    "Mikhail Botvinnik": ("w", "1948–1957, 1958–1960, 1961–1963"),
    "Vasily Smyslov": ("w", "1957–1958"),
    "Mikhail Tal": ("w", "1960–1961"),
    "Tigran Petrosian": ("w", "1963–1969"),
    "Boris Spassky": ("w", "1969–1972"),
    "Bobby Fischer": ("w", "1972–1975"),
    "Anatoly Karpov": ("w", "1975–1985; FIDE 1993–1999"),
    "Garry Kasparov": ("w", "1985–2000"),
    "Alexander Khalifman": ("w", "FIDE 1999–2000"),
    "Viswanathan Anand": ("w", "FIDE 2000–2002; 2007–2013"),
    "Vladimir Kramnik": ("w", "2000–2007"),
    "Ruslan Ponomariov": ("w", "FIDE 2002–2004"),
    "Rustam Kasimdzhanov": ("w", "FIDE 2004–2005"),
    "Veselin Topalov": ("w", "FIDE 2005–2006"),
    "Magnus Carlsen": ("w", "2013–2023"),
    "Ding Liren": ("w", "2023–2024"),
    "Gukesh Dommaraju": ("w", "since 2024"),
    "Vera Menchik": ("ww", "1927–1944"),
    "Lyudmila Rudenko": ("ww", "1950–1953"),
    "Elisaveta Bykova": ("ww", "1953–1956, 1958–1962"),
    "Olga Rubtsova": ("ww", "1956–1958"),
    "Nona Gaprindashvili": ("ww", "1962–1978"),
    "Maia Chiburdanidze": ("ww", "1978–1991"),
    "Xie Jun": ("ww", "1991–1996, 1999–2001"),
    "Susan Polgar": ("ww", "1996–1999"),
    "Zhu Chen": ("ww", "2001–2004"),
    "Antoaneta Stefanova": ("ww", "2004–2006"),
    "Xu Yuhua": ("ww", "2006–2008"),
    "Alexandra Kosteniuk": ("ww", "2008–2010"),
    "Hou Yifan": ("ww", "2010–2012, 2013–2015, 2016–2017"),
    "Anna Ushenina": ("ww", "2012–2013"),
    "Mariya Muzychuk": ("ww", "2015–2016"),
    "Tan Zhongyi": ("ww", "2017–2018"),
    "Ju Wenjun": ("ww", "since 2018"),
}

# The roll-up overshoots a village or town to its district or municipality: keep the place itself.
OVERSHOOT = re.compile(r"\b(District|Municipality|Governorate|Raion|Rayon|Urban)$|^(Amt|Metropolis of) ")
# Manual birthplaces: name -> (town, country, lat, lon) or None (no reliable birthplace). Each with its source.
PERSON_FIX: dict[str, tuple[str, str, float, float] | None] = {
    # The list has Helsinki, where he died; en.wikipedia and Wikidata: born in Narva.
    "Paul Keres": ("Narva", "Estonia", 59.3758, 28.1961),
    # The list names the district; infobox: "[[Mitha Tiwana]], Punjab (today Khushab District)" -
    # Wikidata Q6881574 for the coordinates (the article has none).
    "Sultan Khan": ("Mitha Tiwana", "Pakistan", 32.25, 72.1167),
}
# Regions by name, for those Wikidata does not file under a region class: districts, provinces,
# Soviet and Yugoslav republics, former countries, an island territory.
REGION_NAME = re.compile(r"\b(District|Province|Oblast|Region|County|Governorate|Prefecture|Voivodeship|Krai|Okrug|"
                         r"Raion|Rayon|Uyezd)$|Socialist Republic|^(Guam|Czechoslovakia|Soviet Union|Yugoslavia)$")
# Display names: a municipality or parish named after its town is shown as the town.
NAME_FIX = [(re.compile(r" (Municipality|Parish|Partido)$"), ""), (re.compile(r"^City of "), ""),
            (re.compile(r"^Brussels-Capital Region$"), "Brussels")]

PEOPLE_QUERY = """
SELECT ?item ?bp ?img ?born ?sex ?fide WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item wdt:P19 ?bp }}
  OPTIONAL {{ ?item wdt:P18 ?img }}
  OPTIONAL {{ ?item wdt:P569 ?born }}
  OPTIONAL {{ ?item wdt:P21 ?sex }}
  OPTIONAL {{ ?item wdt:P1440 ?fide }}
}}
"""
# Countries and the regions under them (states, provinces, oblasts, counties, districts): a birthplace
# cell or P19 that names one of these is not a city. (Not "is it a city": Wikidata gives Madrid,
# Shiraz or Chelyabinsk only "municipality of Spain" and the like, which are not subclasses of city.)
REGION_QUERY = """
SELECT DISTINCT ?c WHERE {
  VALUES ?top { wd:Q6256 wd:Q3624078 wd:Q10864048 wd:Q13220204 wd:Q28575 wd:Q34876 }
  ?c wdt:P279* ?top
}
"""
COUNTRY_QUERY = "SELECT DISTINCT ?c WHERE { VALUES ?top { wd:Q6256 wd:Q3624078 } ?c wdt:P279* ?top }"
# Cities that Wikidata files as a region: Philadelphia (a consolidated city-county), Brussels (the
# article's item is the Brussels-Capital Region).
CITY_ANYWAY = {"Q1345", "Q240"}
FIDE_QUERY = """
SELECT ?item ?fide WHERE {{
  VALUES ?fide {{ {values} }}
  ?item wdt:P1440 ?fide .
}}
"""


def parse(wikitext: str) -> list[dict]:
    i = wikitext.index('{| class="wikitable sortable mw-datatable')
    table = wikitext[i: wikitext.index("\n|}", i)]
    rows = []
    for c in parse_wikitable(table):
        if len(c) < 9:
            continue
        link = LINK.search(c[0])
        if not link:
            continue
        title = link.group(1).strip()
        shown = plain_text(c[0])
        last, _, first = shown.partition(", ")
        born = re.match(r"(\d{4})", plain_text(c[2]))
        ty = re.search(r"(19|20)\d\d", plain_text(c[5]))
        fide = re.search(r"\b(\d{4,9})\b", plain_text(c[1]))
        rows.append({
            "title": title,
            "name": f"{first} {last}".strip() if first else shown,
            "fide": fide.group(1) if fide else None,
            "born": int(born.group(1)) if born else None,
            "bp_cell": c[3].strip(),
            "title_year": int(ty.group()) if ty else None,
            "fed": plain_text(c[6]),
            "sex": "f" if plain_text(c[7]).strip().upper().startswith("F") else "m",
            # The row cites the player's FIDE title application, a form with the place of birth.
            "app": "title application" in " ".join(c[8:]),
        })
    return rows


def page_info(titles: list[str], path: Path, refresh: bool) -> dict[str, dict]:
    """Wikipedia title -> {'title', 'qid', 'll', 'disambig', 'missing'} (redirects followed), cached."""
    info: dict[str, dict] = json.loads(path.read_text(encoding="utf-8")) if path.exists() and not refresh else {}
    todo = sorted(set(titles) - set(info))
    for n in range(0, len(todo), 50):
        batch = todo[n: n + 50]
        res = wp({"action": "query", "titles": "|".join(batch), "redirects": 1, "prop": "pageprops|coordinates",
                  "ppprop": "wikibase_item|disambiguation", "colimit": "max", "coprimary": "primary"}).get("query", {})
        nrm = {x["from"]: x["to"] for x in res.get("normalized", [])}
        red = {x["from"]: x["to"] for x in res.get("redirects", [])}
        pages = {p["title"]: p for p in res.get("pages", [])}
        for t in batch:
            t2 = red.get(nrm.get(t, t), nrm.get(t, t))
            pg = pages.get(t2, {})
            pp = pg.get("pageprops", {})
            co = (pg.get("coordinates") or [None])[0]
            info[t] = {"title": t2, "qid": pp.get("wikibase_item"), "disambig": "disambiguation" in pp,
                       "missing": bool(pg.get("missing")) or not pg, "ll": [co["lat"], co["lon"]] if co else None}
        path.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        print(f"  pages {n + len(batch)}/{len(todo)}")
    return info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page = cached(RAW / "list.json", args.refresh,
                  lambda: {"wikitext": wp({"action": "parse", "page": PAGE, "prop": "wikitext"})["parse"]["wikitext"]})
    rows = parse(page["wikitext"])
    print(f"{len(rows)} grandmasters; birthplace cell filled for {sum(bool(plain_text(r['bp_cell'])) for r in rows)}")

    # ---- articles and the birthplace cells' links -> Wikidata items -------------------------
    bp_links = {m.group(1).strip() for r in rows for m in [LINK.search(r["bp_cell"])] if m}
    bp_plain = {plain_text(r["bp_cell"]).split(",")[0].strip() for r in rows if r["bp_cell"] and not LINK.search(r["bp_cell"])}
    pages = page_info([r["title"] for r in rows] + list(CHAMPIONS) + sorted(bp_links | bp_plain), RAW / "pages.json", args.refresh)

    def item(title: str) -> str | None:
        p = pages.get(title, {})
        return None if p.get("missing") or p.get("disambig") else p.get("qid")

    # Champions who never held the GM title (before 1950, or women champions of the 1950s).
    gm_items = {item(r["title"]) for r in rows}
    extra = [t for t in CHAMPIONS if item(t) not in gm_items]
    print("Champions added (no GM title):", extra)
    for t in extra:
        rows.append({"title": t, "name": t, "fide": None, "born": None, "bp_cell": "", "title_year": None,
                     "fed": "", "sex": "f" if CHAMPIONS[t][0] == "ww" else "m", "gm": False, "app": False})
    champ_by_item = {item(t): v for t, v in CHAMPIONS.items()}

    # Red-linked players: their Wikidata item through the FIDE ID.
    no_item = [r["fide"] for r in rows if not item(r["title"]) and r["fide"]]
    by_fide = {x["fide"]["value"]: qid(x["item"]["value"])
               for x in cached(RAW / "wd_fide.json", args.refresh, lambda: batched(FIDE_QUERY, no_item, 150, "FIDE IDs", quote=True))}
    for r in rows:
        r["qid"] = item(r["title"]) or by_fide.get(r["fide"] or "")
    print(f"Wikidata items: {sum(bool(r['qid']) for r in rows)} of {len(rows)} ({len(by_fide)} through the FIDE ID)")

    qids = sorted({r["qid"] for r in rows if r["qid"]})
    info: dict[str, dict] = {}
    for x in cached(RAW / "wd_people.json", args.refresh, lambda: batched(PEOPLE_QUERY, qids, 150, "people")):
        it = info.setdefault(qid(x["item"]["value"]), {"bp": None, "img": None, "born": None, "sex": None})
        if "bp" in x and not it["bp"]:
            it["bp"] = qid(x["bp"]["value"])
        if "img" in x and not it["img"]:
            it["img"] = x["img"]["value"].replace("http://", "https://", 1) + "?width=160"
        y = re.match(r"\d+", x.get("born", {}).get("value", "").lstrip("+"))
        if y and not it["born"]:
            it["born"] = int(y.group())
        if "sex" in x and not it["sex"]:
            it["sex"] = {"Q6581072": "f", "Q6581097": "m"}.get(qid(x["sex"]["value"]))

    cities = Cities(RAW, args.refresh)
    regions = set(cached(RAW / "region_classes.json", args.refresh,
                         lambda: [qid(x["c"]["value"]) for x in sparql(REGION_QUERY)])) - cities.city_classes
    list_items = {item(t) for t in bp_links | bp_plain} - {None}
    cities.load(list_items | {it["bp"] for it in info.values() if it["bp"]})

    countries = set(cached(RAW / "country_classes.json", args.refresh,
                           lambda: [qid(x["c"]["value"]) for x in sparql(COUNTRY_QUERY)])) - cities.city_classes

    def is_region(q: str) -> bool:
        """A country, or a region with 300,000+ people (a Russian "town of oblast significance" is
        an administrative unit too, but a small one)."""
        if q in CITY_ANYWAY:
            return False
        nd = cities.nodes.get(q, {})
        types = set(nd.get("types", []))
        return bool(types & countries) or bool(types & regions and nd.get("pop", 0) >= 300_000)

    def settle(start: str | None) -> dict | None:
        """A place item -> its city, or None when it is a country or a region."""
        if not start or start not in cities.nodes:
            return None
        got = cities.city(start)
        if not got:
            return None
        if "Q23306" in cities.chain(start):  # anywhere in Greater London is London
            return {**got, "key": "london", "name": "London", "ll": [51.5072, -0.1276], "is_city": True}
        nd = cities.nodes[start]
        if got["is_city"]:
            if (OVERSHOOT.search(got["name"]) or REGION_NAME.search(got["name"])) and nd["ll"]:
                if REGION_NAME.search(nd["name"]):
                    return None
                return {**got, "key": start, "name": nd["name"], "ll": nd["ll"]}
            return got
        if is_region(start) or (REGION_NAME.search(nd["name"]) and start not in CITY_ANYWAY):
            return None  # "Russia", "California", "Shandong", "Hertfordshire", "Ararat Province"
        if is_region(got["key"]) or OVERSHOOT.search(got["name"]) or REGION_NAME.search(got["name"]):
            # a village rolled up to its district
            return {**got, "key": start, "name": nd["name"], "ll": nd["ll"]} if nd["ll"] else None
        return got

    # ---- the list's birthplace --------------------------------------------------------------
    from_list: dict[int, dict] = {}
    rejected = []
    for i, r in enumerate(rows):
        cell = r["bp_cell"]
        if not plain_text(cell):
            continue
        m = LINK.search(cell)
        city = settle(item(m.group(1).strip()) if m else item(plain_text(cell).split(",")[0].strip()))
        if city:
            from_list[i] = city
        else:
            rejected.append((r["name"], plain_text(cell)))
    print(f"List birthplace -> city for {len(from_list)}; not a city ({len(rejected)}):", rejected)

    # ---- Wikidata P19, and agreement with the list where both are known ----------------------
    from_wd: dict[int, dict] = {}
    for i, r in enumerate(rows):
        bp = info.get(r["qid"] or "", {}).get("bp")
        city = settle(bp)
        if city:
            from_wd[i] = city
    both = [i for i in from_list if i in from_wd]
    same = [i for i in both if from_list[i]["key"] == from_wd[i]["key"] or km(from_list[i]["ll"], from_wd[i]["ll"]) < 25]
    same_set = set(same)
    print(f"List vs Wikidata: both known for {len(both)}, same city for {len(same)} ({100 * len(same) / max(1, len(both)):.1f}%)")
    for i in both:
        if i not in same:
            print(f"  differ{' [FIDE application: list]' if rows[i]['app'] else ' [Wikidata]'}: {rows[i]['name']}:"
                  f" list {from_list[i]['name']} / Wikidata {from_wd[i]['name']}"
                  f" ({km(from_list[i]['ll'], from_wd[i]['ll']):.0f} km)")

    # ---- infobox for the rest ----------------------------------------------------------------
    wiki_path = RAW / "wiki_places.json"
    wiki: dict[str, dict] = json.loads(wiki_path.read_text(encoding="utf-8")) if wiki_path.exists() and not args.refresh else {}
    # Where the list (without a FIDE application behind it) and Wikidata disagree, the article
    # infobox is the third vote.
    disputed = {i for i in both if i not in same_set and not rows[i]["app"]}
    need = [r for i, r in enumerate(rows)
            if item(r["title"]) and ((i not in from_list and i not in from_wd) or i in disputed)]
    print(f"Wikipedia infobox for {len(need)} players (no birthplace yet, or list and Wikidata disagree) ...")
    for r in need:
        if r["title"] in wiki:
            continue
        pg = wp({"action": "parse", "page": pages[r["title"]]["title"], "prop": "wikitext", "section": 0, "redirects": 1})
        raw = infobox_fields(pg.get("parse", {}).get("wikitext", "")).get("birth_place", "")
        wiki[r["title"]] = {"raw": raw[:200], "cands": linked_places(raw, set()) if raw else []}
        wiki_path.write_text(json.dumps(wiki, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(0.2)
    cities.load({c["qid"] for r in need for c in wiki.get(r["title"], {}).get("cands", [])[:1] if c.get("qid")})

    # ---- records -------------------------------------------------------------------------------
    places: list[dict] = []
    place_idx: dict[str, int] = {}

    def add_place(city: dict) -> int:
        if city["key"] not in place_idx:
            place_idx[city["key"]] = len(places)
            n = re.sub(r",.*$", "", city["name"])
            for pat, rep in NAME_FIX:
                n = pat.sub(rep, n)
            places.append({"n": n, "c": city["country"],
                           "lat": round(city["ll"][0], 4), "lon": round(city["ll"][1], 4)})
        return place_idx[city["key"]]

    people, missing = [], []
    source = collections.Counter()
    for i, r in enumerate(rows):
        it = info.get(r["qid"] or "", {})
        title = pages.get(r["title"], {}).get("title") or r["title"]
        name = re.sub(r"\s*\(.*\)$", "", title) if item(r["title"]) else r["name"]
        rec = {"n": name, "b": r["born"] or it.get("born"), "t": r["title_year"], "f": r["fed"],
               "g": r["sex"] if r.get("gm", True) else (it.get("sex") or r["sex"]), "p": None}
        if not r.get("gm", True):
            rec["ng"] = 1  # never held the GM title
        ch = champ_by_item.get(r["qid"])
        if ch:
            rec["ch"], rec["cy"] = ch
        if item(r["title"]):
            rec["w"] = "https://en.wikipedia.org/wiki/" + title.replace(" ", "_")
        if r["fide"]:
            rec["fid"] = r["fide"]
        if it.get("img"):
            rec["img"] = it["img"]

        # Where the two disagree, the list wins when it cites the FIDE title application; otherwise
        # the one the infobox agrees with (the list has Paul Keres born in Helsinki, where he died;
        # Wikidata has Eugenio Torre born in Metro Manila - Iloilo City).
        city, how = from_list.get(i), "list"
        if i in disputed:
            cand = (wiki.get(r["title"], {}).get("cands") or [None])[0]
            ib = settle(cand["qid"]) if cand and cand.get("qid") else None
            near = lambda a, b: a["key"] == b["key"] or km(a["ll"], b["ll"]) < 25  # noqa: E731
            if ib and near(ib, from_wd[i]) and not near(ib, city):
                city, how = from_wd[i], "wikidata"
            print(f"  vote: {name}: list {from_list[i]['name']} / Wikidata {from_wd[i]['name']} /"
                  f" infobox {ib['name'] if ib else '-'} -> {city['name']}")
        if not city:
            city, how = from_wd.get(i), "wikidata"
        if not city:
            cand = (wiki.get(r["title"], {}).get("cands") or [None])[0]
            city, how = settle(cand["qid"]) if cand and cand.get("qid") else None, "infobox"
        if name in PERSON_FIX:
            fix = PERSON_FIX[name]
            city, how = fix and {"key": f"fix:{fix[0]}", "name": fix[0], "country": fix[1], "ll": [fix[2], fix[3]]}, "fix"
        if city:
            rec["p"] = add_place(city)
            source[how] += 1
        else:
            missing.append(name)
        people.append(rec)

    places = fold_nearby(places, people)
    people.sort(key=lambda x: (x["b"] or 9999, x["n"]))
    OUT.write_text(json.dumps({"source": "en.wikipedia List of chess grandmasters; birthplaces from that list, Wikidata",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "people": people},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(people)} players, {len(places)} places; birthplace from {dict(source)}")
    print("Top places:", collections.Counter(places[x["p"]]["n"] for x in people if x["p"] is not None).most_common(15))
    print(f"Not located ({len(missing)}):", missing)


if __name__ == "__main__":
    main()
