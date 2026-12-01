"""Build public/data/pritzker.json: Pritzker Architecture Prize laureates at the city where they
were born.

List:   en.wikipedia "Pritzker Architecture Prize" - the winners table: year, laureate(s),
        nationality, an example work.
Places: Wikidata place of birth (P19) rolled up to the city, else the article infobox
        (scripts/people_places.py).

Usage (from the project root):
    python -I scripts/build_pritzker.py            # uses cached answers in data-raw/pritzker/
    python -I scripts/build_pritzker.py --refresh  # re-download everything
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
from geo_common import cached, fold_nearby, plain_text, wp  # noqa: E402
from city_links import parse_wikitable  # noqa: E402
from people_places import Birthplaces, PlaceIndex, people_in_cell  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "pritzker"
OUT = ROOT / "public" / "data" / "pritzker.json"
PAGE = "Pritzker Architecture Prize"

# The table links a firm for a shared prize: the partners, each with an article.
FIRMS = {
    "Herzog & de Meuron": [("Jacques Herzog", "Jacques Herzog"), ("Pierre de Meuron", "Pierre de Meuron")],
    "RCR Arquitectes": [("Ramon Vilalta", "Ramon Vilalta")],
}
# No article of their own (the names redirect to the firm). Britannica, "RCR Arquitectes": Rafael
# Aranda (born 1961, Olot), Carme Pigem (1962, Olot), Ramon Vilalta (1960, Olot).
PERSON_FIX = {"Rafael Aranda": ("Olot", "Spain", 42.1817, 2.4900),
              "Ramon Vilalta": ("Olot", "Spain", 42.1817, 2.4900)}


def parse(wikitext: str) -> list[dict]:
    i = wikitext.index("{|")
    out = []
    for cells in parse_wikitable(wikitext[i: wikitext.index("\n|}", i)]):
        cells = [c.lstrip("| ").strip() for c in cells]
        year = next((int(m.group()) for c in cells[:2] for m in [re.match(r"(19|20)\d\d", c)] if m), None)
        k = next((n for n, c in enumerate(cells) if n < 3 and people_in_cell(c) and "[[File:" not in c), None)
        if not year or k is None:
            continue
        people = []
        for title, name in people_in_cell(cells[k]):
            people += FIRMS.get(title, [(title, name)])
        rest = [c for c in cells[k + 1:] if c and "[[File:" not in c and "{{center" not in c and not c.startswith("<ref")]
        nat = " / ".join(x.strip() for x in re.split(r"<br\s*/?>", re.sub(r"\{\{ref label[^}]*\}\}|<small>.*?</small>", "", rest[0])) if x.strip()) if rest else ""
        work = plain_text(rest[1]) if len(rest) > 1 else ""
        for title, name in people:
            out.append({"year": year, "title": title, "name": name, "nat": plain_text(nat), "work": work})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page = cached(RAW / "list.json", args.refresh,
                  lambda: {"wikitext": wp({"action": "parse", "page": PAGE, "prop": "wikitext"})["parse"]["wikitext"]})
    rows = parse(page["wikitext"])
    print(f"{len(rows)} laureates, {min(r['year'] for r in rows)}-{max(r['year'] for r in rows)}")

    bp = Birthplaces(RAW, args.refresh, PERSON_FIX)
    bp.load([r["title"] for r in rows])
    places = PlaceIndex()
    people, missing, how = [], [], collections.Counter()
    for r in rows:
        who = bp.person(r["title"])
        if who["title"] in FIRMS:  # a partner's name redirects to the firm's article
            who = {**who, "qid": None, "img": None, "wiki": None, "born": None, "sex": None}
        rec = {"n": r["name"], "y": r["year"], "nat": r["nat"], "work": r["work"],
               "b": who["born"], "g": who["sex"] or "m", "p": None}
        if who["img"]:
            rec["img"] = who["img"]
        if who["wiki"]:
            rec["w"] = who["wiki"]
        city = bp.city(r["title"])
        if city:
            rec["p"] = places.add(city)
            how[city["how"]] += 1
        else:
            missing.append((r["name"], bp.birthplace_text(r["title"])))
        people.append(rec)

    pl = fold_nearby(places.places, people)
    OUT.write_text(json.dumps({"source": "en.wikipedia Pritzker Architecture Prize; birthplaces from Wikidata",
                               "generated": time.strftime("%Y-%m-%d"), "places": pl, "people": people},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(people)} laureates, {len(pl)} places; birthplace from {dict(how)}")
    for x in people:
        print(f"  {x['y']} {x['n']}: {pl[x['p']]['n'] + ', ' + pl[x['p']]['c'] if x['p'] is not None else '-'}")
    print("Not located:", missing)


if __name__ == "__main__":
    main()
