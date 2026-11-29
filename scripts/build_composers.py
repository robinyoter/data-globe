"""Build public/data/composers.json: classical composers from the Middle Ages to the end of the
Romantic era, at the city where they were born.

List:   en.wikipedia "List of classical music composers by era" - its era timelines
        (Template:Timeline Classical Composers Medieval / Renaissance / Baroque / Classical /
        Romanticism Early / Romanticism Late): composer, life span, era; bold = the best known.
Places: Wikidata place of birth (P19), rolled up its "located in" (P131) chain to the city;
        fallback: the Wikipedia infobox birth_place.

Usage (from the project root):
    python -I scripts/build_composers.py            # uses cached answers in data-raw/composers/
    python -I scripts/build_composers.py --refresh  # re-download everything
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
    Cities, batched, cached, fold_nearby, infobox_fields, linked_places, qid, wp,
)

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "composers"
OUT = ROOT / "public" / "data" / "composers.json"
PAGE = "List of classical music composers by era"
# template -> era id
ERAS = {
    "Timeline Classical Composers Medieval": "medieval",
    "Timeline Classical Composers Renaissance": "renaissance",
    "Timeline Classical Composers Baroque": "baroque",
    "Timeline Classical Composers Classical": "classical",
    "Timeline Classical Composers Romanticism Early": "romantic",
    "Timeline Classical Composers Romanticism Late": "romantic",
}
BAR = re.compile(r"from:\s*(-?\d+)\s+till:\s*(-?\d+|end)\b.*?text:\s*\"?\[\[([^\]|]+)(?:\|([^\]]+))?\]\]\"?(.*)$")
COUNTRY_WORDS = {
    "France", "Kingdom of France", "Italy", "Papal States", "Republic of Venice", "Germany", "Holy Roman Empire",
    "Austria", "Archduchy of Austria", "England", "Kingdom of England", "Spain", "Crown of Castile", "Portugal",
    "Netherlands", "Dutch Republic", "Habsburg Netherlands", "Burgundian Netherlands", "Belgium", "Flanders",
    "Poland", "Polish–Lithuanian Commonwealth", "Bohemia", "Kingdom of Bohemia", "Hungary", "Kingdom of Hungary",
    "Russia", "Russian Empire", "Sweden", "Denmark", "Norway", "Finland", "Scotland", "Ireland", "Wales",
    "United Kingdom", "Switzerland", "Czech Republic", "Austria-Hungary", "Austrian Empire", "Prussia",
    "Kingdom of Prussia", "Electorate of Saxony", "Kingdom of Saxony", "Bavaria", "United States", "U.S.",
    "Brazil", "Mexico", "Ukraine", "Lithuania", "Croatia", "Slovenia", "Romania", "Greece", "Ottoman Empire",
}

# The timeline links a disambiguation page.
TITLE_FIX = {"Antonio Soler": "Antonio Soler (composer)", "António Teixeira": "António Teixeira (composer)",
             "Josef Suk": "Josef Suk (composer)", "Robert Fuchs": "Robert Fuchs (composer)"}
# The roll-up overshoots a village to its district, municipality or governorate (Novospasskoye ->
# Yelninsky District, Semyonovo -> Novgorod Governorate): keep the birthplace itself.
OVERSHOOT = re.compile(r"\b(District|Municipality|Governorate|Urban)$|^(Amt|Metropolis of) |^Bornem$|^Selke-Aue$")

# Birthplace from the en.wikipedia article where Wikidata has none, a region, or a wrong one.
# (name, country, lat, lon), or None: not known.
PERSON_FIX = {
    "Antonio Soler": ("Olot", "Spain", 42.1817, 2.4900),  # infobox: "[[Olot]], Kingdom of Spain"
    "António Teixeira": ("Lisbon", "Portugal", 38.7223, -9.1393),  # "born and died in Lisbon"
    "Diogo Dias Melgás": ("Cuba", "Portugal", 38.15, -7.8833),  # "born in Cuba, Alentejo"
    # "born in their family estate at the village of Semyonovo, near Staraya Russa"
    "Sergei Rachmaninoff": ("Staraya Russa", "Russia", 57.9900, 31.3550),
    "Turlough O'Carolan": ("Nobber", "Ireland", 53.8211, -6.7467),  # infobox: "[[Nobber]], Ireland"; P19: County Meath
    # Wikidata gives where they worked or a whole region; the articles give no birthplace.
    "Gaspar Fernandes": None,  # P19 is Santiago de Guatemala, his cathedral; he was Portuguese
    "Tuotilo": None,  # P19: Alamannia
    "Heriger of Lobbes": None,  # P19: County of Flanders
}
# Wikidata's country for the place is a former state.
COUNTRY_NOW = {"Königsberg": "Russia"}

PEOPLE_QUERY = """
SELECT ?item ?bp ?img ?born ?died ?sex WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item wdt:P19 ?bp }}
  OPTIONAL {{ ?item wdt:P18 ?img }}
  OPTIONAL {{ ?item wdt:P569 ?born }}
  OPTIONAL {{ ?item wdt:P570 ?died }}
  OPTIONAL {{ ?item wdt:P21 ?sex }}
}}
"""


def parse(templates: dict[str, str]) -> list[dict]:
    """One record per composer: the first era it appears in, life span from the bar."""
    out: dict[str, dict] = {}
    for tpl, era in ERAS.items():
        for line in templates[tpl].splitlines():
            m = BAR.search(line)
            if not m:
                continue
            title = m.group(3).strip()
            rec = out.get(title)
            if rec:
                if era not in rec["eras"]:
                    rec["eras"].append(era)
                continue
            out[title] = {"title": title, "name": (m.group(4) or title).strip(), "from": int(m.group(1)),
                          "till": None if m.group(2) == "end" else int(m.group(2)), "eras": [era], "key": "$bold" in m.group(5)}
    return list(out.values())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    templates = cached(RAW / "templates.json", args.refresh, lambda: {
        tpl: wp({"action": "parse", "page": "Template:" + tpl, "prop": "wikitext"})["parse"]["wikitext"] for tpl in ERAS})
    rows = parse(templates)
    for r in rows:
        r["title"] = TITLE_FIX.get(r["title"], r["title"])
    per = collections.Counter(r["eras"][0] for r in rows)
    print(f"{len(rows)} composers: {dict(per)}; {sum(r['key'] for r in rows)} in bold")

    # ---- Wikipedia title -> Wikidata item -----------------------------------------------
    t_path = RAW / "titles.json"
    tq: dict[str, dict] = json.loads(t_path.read_text(encoding="utf-8")) if t_path.exists() and not args.refresh else {}
    todo = sorted({r["title"] for r in rows} - set(tq))
    for n in range(0, len(todo), 50):
        batch = todo[n: n + 50]
        res = wp({"action": "query", "titles": "|".join(batch), "redirects": 1, "prop": "pageprops",
                  "ppprop": "wikibase_item|disambiguation"}).get("query", {})
        nrm = {x["from"]: x["to"] for x in res.get("normalized", [])}
        red = {x["from"]: x["to"] for x in res.get("redirects", [])}
        pages = {p["title"]: p for p in res.get("pages", [])}
        for t in batch:
            t2 = red.get(nrm.get(t, t), nrm.get(t, t))
            pp = pages.get(t2, {}).get("pageprops", {})
            tq[t] = {"title": t2, "qid": pp.get("wikibase_item"), "disambig": "disambiguation" in pp}
    t_path.write_text(json.dumps(tq, ensure_ascii=False), encoding="utf-8")
    bad = sorted(r["title"] for r in rows if not tq[r["title"]]["qid"] or tq[r["title"]]["disambig"])
    if bad:
        print("No item / disambiguation:", bad)
    # One composer under two spellings (John Dunstaple / Dunstable): keep the first, merge eras.
    by_item: dict[str, dict] = {}
    deduped = []
    for r in rows:
        q = tq[r["title"]]["qid"]
        if q and q in by_item:
            by_item[q]["eras"] += [e for e in r["eras"] if e not in by_item[q]["eras"]]
            by_item[q]["key"] |= r["key"]
            print("  same composer twice:", by_item[q]["name"], "/", r["name"])
            continue
        if q:
            by_item[q] = r
        deduped.append(r)
    rows = deduped

    qids = sorted({tq[r["title"]]["qid"] for r in rows if tq[r["title"]]["qid"]})
    info: dict[str, dict] = {}
    for x in cached(RAW / "wd_people.json", args.refresh, lambda: batched(PEOPLE_QUERY, qids, 100, "people")):
        it = info.setdefault(qid(x["item"]["value"]), {"bp": None, "img": None, "born": None, "died": None, "sex": None})
        if "bp" in x and not it["bp"]:
            it["bp"] = qid(x["bp"]["value"])
        if "img" in x and not it["img"]:
            it["img"] = x["img"]["value"].replace("http://", "https://", 1) + "?width=160"
        for k in ("born", "died"):
            y = re.match(r"-?\d+", x.get(k, {}).get("value", "").lstrip("+"))
            if y and not it[k]:
                it[k] = int(y.group())
        if "sex" in x and not it["sex"]:
            it["sex"] = {"Q6581072": "f", "Q6581097": "m"}.get(qid(x["sex"]["value"]))

    cities = Cities(RAW, args.refresh)
    cities.load({it["bp"] for it in info.values() if it["bp"]})

    wiki_path = RAW / "wiki_places.json"
    wiki: dict[str, dict] = json.loads(wiki_path.read_text(encoding="utf-8")) if wiki_path.exists() and not args.refresh else {}
    need = [r for r in rows if tq[r["title"]]["qid"]
            and not (info.get(tq[r["title"]]["qid"], {}).get("bp") and cities.city(info[tq[r["title"]]["qid"]]["bp"]))]
    print(f"Wikipedia infobox for {len(need)} composers without a Wikidata birthplace ...")
    for r in need:
        q = tq[r["title"]]["qid"]
        if q in wiki:
            continue
        page = wp({"action": "parse", "page": tq[r["title"]]["title"], "prop": "wikitext", "section": 0, "redirects": 1})
        raw = infobox_fields(page.get("parse", {}).get("wikitext", "")).get("birth_place", "")
        wiki[q] = {"raw": raw[:200], "cands": linked_places(raw, COUNTRY_WORDS) if raw else []}
        wiki_path.write_text(json.dumps(wiki, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(0.2)
    cities.load({c["qid"] for r in need for c in wiki.get(tq[r["title"]]["qid"], {}).get("cands", [])[:1] if c.get("qid")})

    places: list[dict] = []
    place_idx: dict[str, int] = {}

    def add_place(key: str, name: str, country: str, ll) -> int:
        if key not in place_idx:
            place_idx[key] = len(places)
            places.append({"n": re.sub(r",.*$", "", name), "c": country, "lat": round(ll[0], 4), "lon": round(ll[1], 4)})
        return place_idx[key]

    people, missing, review = [], [], []
    for r in rows:
        q = tq[r["title"]]["qid"]
        it = info.get(q or "", {})
        born = it.get("born") if it.get("born") is not None else r["from"]
        # The article's title reads better than the timeline's short labels ("JP Sweelinck").
        name = re.sub(r"\s*\(.*\)$", "", tq[r["title"]]["title"]) if q else r["name"]
        rec = {
            "n": name,
            "b": born,
            "d": it.get("died") if it.get("died") is not None else r["till"],
            "e": r["eras"],
            "k": 1 if r["key"] else 0,
            "g": it.get("sex") or "m",
            "p": None,
            "w": ("https://en.wikipedia.org/wiki/" + tq[r["title"]]["title"].replace(" ", "_")) if q else None,
        }
        if it.get("img"):
            rec["img"] = it["img"]
        start = it.get("bp")
        city = cities.city(start) if start else None
        if not city and q:
            cand = (wiki.get(q, {}).get("cands") or [None])[0]
            start = cand["qid"] if cand and cand.get("qid") else None
            city = cities.city(start) if start else None
        if city and start and "Q23306" in cities.chain(start):  # Greater London is London
            city = {**city, "key": "london", "name": "London", "ll": [51.5072, -0.1276]}
        elif city and OVERSHOOT.search(city["name"]) and cities.nodes.get(start, {}).get("ll"):
            nd = cities.nodes[start]
            city = {**city, "key": start, "name": nd["name"], "ll": nd["ll"]}
        if name in PERSON_FIX:
            fix = PERSON_FIX[name]
            city = fix and {"key": f"fix:{fix[0]}", "name": fix[0], "country": fix[1], "ll": [fix[2], fix[3]]}
        if city:
            country = COUNTRY_NOW.get(city["name"], city["country"])
            rec["p"] = add_place(city["key"], city["name"], country, city["ll"])
            own = cities.nodes.get(start, {}).get("name")
            if own and own != city["name"]:
                review.append((r["name"], own, "->", city["name"], city.get("is_city")))
        else:
            missing.append((r["name"], wiki.get(q or "", {}).get("raw", "")[:70]))
        people.append(rec)

    for x in sorted(review, key=lambda x: str(x[3])):
        print("  roll-up:", x)
    places = fold_nearby(places, people)
    people.sort(key=lambda r: (r["b"], r["n"]))
    OUT.write_text(json.dumps({"source": "en.wikipedia List of classical music composers by era; birthplaces from Wikidata",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "people": people},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(people)} composers, {len(places)} places")
    print(f"Not located ({len(missing)}):", missing)


if __name__ == "__main__":
    main()
