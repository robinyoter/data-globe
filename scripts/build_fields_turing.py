"""Build public/data/fields_turing.json: Fields Medal and Turing Award laureates at the city
where they were born.

List:   the laureates tables of the English Wikipedia articles "Fields Medal" and "Turing
        Award" (year, laureate, citation); checked against Wikidata's "award received" (P166).
Places: Wikidata place of birth (P19), rolled up its "located in" (P131) chain to the city;
        fallback: the Wikipedia infobox birth_place.

Usage (from the project root):
    python -I scripts/build_fields_turing.py            # uses cached answers in data-raw/fields_turing/
    python -I scripts/build_fields_turing.py --refresh  # re-download everything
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
    Cities, batched, cached, fold_nearby, infobox_fields, linked_places, plain_text, qid, wp,
)

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "fields_turing"
OUT = ROOT / "public" / "data" / "fields_turing.json"

# prize id -> (Wikipedia article, text inside the laureates table, Wikidata award item)
PRIZES = {
    "fields": ("Fields Medal", '{| class="wikitable sortable" style="margin', "Q28835"),
    "turing": ("Turing Award", "Recipients of the ACM Turing award", "Q185667"),
}
COUNTRY_WORDS = {
    "U.S.", "US", "USA", "United States", "UK", "United Kingdom", "England", "Scotland", "Wales", "Canada",
    "France", "Germany", "Italy", "Russia", "Russian SFSR", "Soviet Union", "Ukrainian SSR", "Japan", "China",
    "India", "Israel", "Iran", "Australia", "Belgium", "Netherlands", "Norway", "Sweden", "Finland", "Denmark",
    "Austria", "Hungary", "Poland", "Switzerland", "New Zealand", "South Africa", "Vietnam", "Brazil", "Mexico",
}
# The roll-up leaves the town for a municipality, district or prefecture far from it
# (Langesund -> Bamble, Katur -> Chittoor district, Shazi -> Guilin, 90 km): keep the birthplace.
KEEP_BIRTHPLACE = {"Atle Selberg", "Raj Reddy", "Hong Wang"}
# Birthplace without coordinates in Wikidata. en.wikipedia: "born ... in Katur village of Chittoor
# district"; its infobox links Katur to Buchinaidu Kandriga mandal - placed at the mandal.
COORD_FIX = {"Katur": (13.7118, 79.8535)}
# Wikidata's birthplace is a county; en.wikipedia's infobox names the town.
PERSON_FIX = {"Timothy Gowers": ("Marlborough", "United Kingdom", 51.42, -1.73)}  # "Marlborough, Wiltshire"
SORTNAME = re.compile(r"\{\{\s*sortname\s*\|([^|}]*)\|([^|}]*)(?:\|([^|}]*))?[^}]*\}\}", re.I)
LINK = re.compile(r"^\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]$")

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
SELECT ?p ?award WHERE {{
  VALUES ?award {{ {values} }}
  ?p wdt:P166 ?award . ?p wdt:P31 wd:Q5 .
}}
"""


def laureates_table(text: str, marker: str) -> str:
    i = text.find(marker)
    j = text.rfind("{|", 0, i + 2)
    return text[j: text.find("\n|}", j)]


def cell_text(cell: str) -> str:
    """A cell without its attributes ('rowspan=2 | x' -> 'x')."""
    return re.sub(r"^\s*(?:(?:scope|rowspan|colspan|style|class)=\"?[^|\"]*\"?\s*)+\|", "", cell).strip()


def parse(table: str) -> list[dict]:
    """[{'year', 'title', 'name', 'why'}]; years and shared citations span rows."""
    out: list[dict] = []
    year, reason, reason_left = None, None, 0
    for row in table.split("\n|-")[1:]:
        cells: list[str] = []
        for line in row.split("\n"):
            if line.startswith(("|", "!")) and not line.startswith(("|}", "|+")):
                cells += re.split(r"\|\||!!", line[1:])
            elif cells and line.strip():  # a cell continued on the next line
                cells[-1] += "\n" + line
        people, why, texts = [], None, []
        for i, c in enumerate(cells):
            body = cell_text(c)
            t = plain_text(body).strip()
            if re.fullmatch(r"\d{4}", t):
                year = int(t)
            elif "[[File:" in body:
                continue
            elif SORTNAME.search(body):
                for m in SORTNAME.finditer(body):
                    name = f"{m.group(1)} {m.group(2)}".strip()
                    third = (m.group(3) or "").strip()
                    # {{sortname|First|Last|Link}} or {{sortname|First|Last|dab=physicist}}
                    title = f"{name} ({third[4:]})" if third.startswith("dab=") else (third or name)
                    people.append((title, name))
            elif i > 0 and "[[File:" in cells[i - 1] and LINK.match(body):  # plain link after the portrait
                m = LINK.match(body)
                people.append((m.group(1).strip(), (m.group(2) or m.group(1)).strip()))
            elif len(t) > 40:  # the citation is the long text cell; affiliations are short
                texts.append((len(t), t, c))
        if texts:
            _, t, c = max(texts)
            why = t.replace('"', "").strip()
            rs = re.search(r"rowspan=\"?(\d+)", c.split("|")[0] if "|" in c else "")
            reason_left = int(rs.group(1)) if rs else 1
        if why:
            reason = why
        elif reason_left <= 0:
            reason = None
        for title, name in people:
            out.append({"year": year, "title": title, "name": name, "why": reason})
        reason_left -= 1
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    texts = cached(RAW / "wikitext.json", args.refresh, lambda: {
        art: wp({"action": "parse", "page": art, "prop": "wikitext", "redirects": 1})["parse"]["wikitext"]
        for art, _, _ in PRIZES.values()})

    awards: list[dict] = []  # {'prize', 'year', 'title', 'name', 'why'}
    for prize, (art, marker, _) in PRIZES.items():
        rows = parse(laureates_table(texts[art], marker))
        per = collections.Counter(r["year"] for r in rows)
        print(f"{prize}: {len(rows)} laureates, {min(per)}-{max(per)}; per year {dict(sorted(per.items()))}")
        awards += [{"prize": prize, **r} for r in rows]

    # ---- Wikipedia title -> Wikidata item -----------------------------------------------
    t_path = RAW / "titles.json"
    tq: dict[str, dict] = json.loads(t_path.read_text(encoding="utf-8")) if t_path.exists() and not args.refresh else {}
    todo = sorted({a["title"] for a in awards} - set(tq))
    for n in range(0, len(todo), 50):
        batch = todo[n: n + 50]
        res = wp({"action": "query", "titles": "|".join(batch), "redirects": 1, "prop": "pageprops",
                  "ppprop": "wikibase_item"}).get("query", {})
        norm = {x["from"]: x["to"] for x in res.get("normalized", [])}
        redir = {x["from"]: x["to"] for x in res.get("redirects", [])}
        pages = {p["title"]: p for p in res.get("pages", [])}
        for t in batch:
            t2 = redir.get(norm.get(t, t), norm.get(t, t))
            tq[t] = {"title": t2, "qid": pages.get(t2, {}).get("pageprops", {}).get("wikibase_item")}
    t_path.write_text(json.dumps(tq, ensure_ascii=False), encoding="utf-8")
    no_item = sorted({a["title"] for a in awards if not tq[a["title"]]["qid"]})
    if no_item:
        sys.exit(f"No Wikidata item for: {no_item}")

    # ---- cross-check with Wikidata P166 --------------------------------------------------
    prize_of = {item: p for p, (_, _, item) in PRIZES.items()}
    wd = cached(RAW / "wd_awards.json", args.refresh, lambda: batched(AWARDS_QUERY, list(prize_of), 10, "awards"))
    wd_set = {(prize_of[qid(r["award"]["value"])], qid(r["p"]["value"])) for r in wd}
    wp_set = {(a["prize"], tq[a["title"]]["qid"]) for a in awards}
    print(f"Wikidata check: {len(wp_set & wd_set)} agree, {len(wp_set - wd_set)} only in Wikipedia, "
          f"{len(wd_set - wp_set)} only in Wikidata")
    for x in sorted(wp_set - wd_set):
        print("  only Wikipedia:", x, next(a["name"] for a in awards if tq[a["title"]]["qid"] == x[1]))
    for x in sorted(wd_set - wp_set):
        print("  only Wikidata: ", x)

    # ---- people: birthplace, portrait, birth year, sex -----------------------------------
    qids = sorted({tq[a["title"]]["qid"] for a in awards})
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

    wiki_path = RAW / "wiki_places.json"
    wiki: dict[str, dict] = json.loads(wiki_path.read_text(encoding="utf-8")) if wiki_path.exists() and not args.refresh else {}
    title_of = {tq[a["title"]]["qid"]: tq[a["title"]]["title"] for a in awards}
    need = [q for q in qids if not (info.get(q, {}).get("bp") and cities.city(info[q]["bp"]))]
    for q in need:
        if q in wiki:
            continue
        page = wp({"action": "parse", "page": title_of[q], "prop": "wikitext", "section": 0, "redirects": 1})
        raw = infobox_fields(page.get("parse", {}).get("wikitext", "")).get("birth_place", "")
        wiki[q] = {"raw": raw[:200], "cands": linked_places(raw, COUNTRY_WORDS) if raw else []}
        wiki_path.write_text(json.dumps(wiki, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(0.3)
    cities.load({c["qid"] for q in need for c in wiki.get(q, {}).get("cands", [])[:1] if c.get("qid")})

    places: list[dict] = []
    place_idx: dict[str, int] = {}

    def add_place(key: str, name: str, country: str, ll) -> int:
        if key not in place_idx:
            place_idx[key] = len(places)
            places.append({"n": re.sub(r",.*$| Municipality$", "", name), "c": country, "lat": round(ll[0], 4), "lon": round(ll[1], 4)})
        return place_idx[key]

    people, missing, review = [], [], []
    by_q: dict[str, list[dict]] = collections.defaultdict(list)
    for a in awards:
        by_q[tq[a["title"]]["qid"]].append(a)
    for q, aws in by_q.items():
        it = info.get(q, {})
        aws.sort(key=lambda a: a["year"])
        rec = {
            "n": aws[0]["name"],
            "g": it.get("sex") or "m",
            "b": it.get("born"),
            "p": None,
            "aw": [{"c": a["prize"], "y": a["year"], "m": a["why"] or ""} for a in aws],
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
        if city and "Q23306" in cities.chain(start):  # anywhere in Greater London (Wimbledon) is London
            city = {**city, "key": "london", "name": "London", "ll": [51.5072, -0.1276]}
        if rec["n"] in PERSON_FIX:
            name, country, lat, lon = PERSON_FIX[rec["n"]]
            city = {"key": f"fix:{name}", "name": name, "country": country, "ll": [lat, lon]}
        if city and rec["n"] in KEEP_BIRTHPLACE:
            nd = cities.nodes[start]
            city = {**city, "key": start, "name": nd["name"], "ll": nd["ll"] or list(COORD_FIX[nd["name"]])}
        if city:
            rec["p"] = add_place(city["key"], city["name"], city["country"], city["ll"])
            if start and cities.nodes.get(start, {}).get("name") != city["name"]:
                review.append((rec["n"], cities.nodes.get(start, {}).get("name"), "->", city["name"], city.get("is_city")))
        else:
            missing.append((rec["n"], wiki.get(q, {}).get("raw", "")))
        people.append(rec)

    for r in sorted(review):
        print("  roll-up:", r)
    places = fold_nearby(places, people)
    people.sort(key=lambda r: (r["aw"][0]["y"], r["n"]))
    OUT.write_text(json.dumps({"source": "en.wikipedia Fields Medal and Turing Award tables; birthplaces from Wikidata",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "people": people},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(people)} people, {sum(len(p['aw']) for p in people)} awards, "
          f"{len(places)} places")
    print("Not located:", missing)


if __name__ == "__main__":
    main()
