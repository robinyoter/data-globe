"""Build public/data/copley.json: Copley Medal recipients (the Royal Society, since 1731) at the
city where they were born.

List:   en.wikipedia "Copley Medal" - the recipients table: year, recipient(s), rationale.
        The 2022 medal went to a team (the Oxford-AstraZeneca vaccine): no birthplace, left out.
Places: Wikidata place of birth (P19) rolled up to the city, else the article infobox
        (scripts/people_places.py).

Usage (from the project root):
    python -I scripts/build_copley.py            # uses cached answers in data-raw/copley/
    python -I scripts/build_copley.py --refresh  # re-download everything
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
RAW = ROOT / "data-raw" / "copley"
OUT = ROOT / "public" / "data" / "copley.json"
PAGE = "Copley Medal"
NOT_PEOPLE = {"Oxford–AstraZeneca COVID-19 vaccine"}
# Wikidata gives only the county; the article body names the town.
PERSON_FIX = {
    # "born ... at Fakenham, Norfolk, on 11 December 1767"
    "Robert Seppings": ("Fakenham", "United Kingdom", 52.8356, 0.8510),
    # "was born in Richmond, Surrey" - in Greater London today, which the map counts as London
    "William Lewis (chemist, died 1781)": ("London", "United Kingdom", 51.5072, -0.1276),
}


def parse(wikitext: str) -> list[dict]:
    """[{'year', 'title', 'name', 'why'}], one per recipient and year."""
    i = wikitext.index("{|")
    out = []
    for cells in parse_wikitable(wikitext[i: wikitext.index("\n|}", i)]):
        year = next((int(m.group()) for c in cells[:1] for m in [re.match(r"\d{4}", plain_text(c))] if m), None)
        k = next((n for n, c in enumerate(cells) if n > 0 and "[[File:" not in c and people_in_cell(c)), None)
        if not year or k is None:
            continue
        why = plain_text(cells[k + 1]).strip(' "“”') if len(cells) > k + 1 else ""
        why = "" if why in ("—", "-") else why
        for title, name in people_in_cell(cells[k]):
            if title not in NOT_PEOPLE:
                out.append({"year": year, "title": title, "name": name, "why": why})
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
    titles = list(dict.fromkeys(r["title"] for r in rows))
    print(f"{len(rows)} medals, {len(titles)} people, {min(r['year'] for r in rows)}-{max(r['year'] for r in rows)}")

    bp = Birthplaces(RAW, args.refresh, PERSON_FIX)
    bp.load(titles)
    # One record per person (a few won it several times: Stephen Gray, Desaguliers ...).
    by_person: dict[str, dict] = {}
    for r in rows:
        key = bp.person(r["title"])["qid"] or r["title"]
        by_person.setdefault(key, {"title": r["title"], "name": r["name"], "aw": []})["aw"].append({"y": r["year"], "m": r["why"]})

    places = PlaceIndex()
    people, missing, how = [], [], collections.Counter()
    for x in by_person.values():
        who = bp.person(x["title"])
        # The article title, without a peerage ("Sir John Pringle, 1st Baronet" -> "Sir John Pringle").
        name = re.sub(r",\s.*$", "", who["name"]) if who["qid"] else x["name"]
        rec = {"n": name, "b": who["born"], "d": who["died"],
               "g": who["sex"] or "m", "aw": x["aw"], "p": None}
        if who["img"]:
            rec["img"] = who["img"]
        if who["wiki"]:
            rec["w"] = who["wiki"]
        city = bp.city(x["title"])
        if city:
            rec["p"] = places.add(city)
            how[city["how"]] += 1
        else:
            missing.append((x["name"], bp.birthplace_text(x["title"])))
        people.append(rec)

    pl = fold_nearby(places.places, people)
    OUT.write_text(json.dumps({"source": "en.wikipedia Copley Medal; birthplaces from Wikidata",
                               "generated": time.strftime("%Y-%m-%d"), "places": pl, "people": people},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(people)} people, {len(pl)} places; birthplace from {dict(how)}")
    print("Top places:", collections.Counter(pl[x["p"]]["n"] for x in people if x["p"] is not None).most_common(15))
    print("Countries:", collections.Counter(pl[x["p"]]["c"] for x in people if x["p"] is not None).most_common(15))
    print(f"Not located ({len(missing)}):", missing)


if __name__ == "__main__":
    main()
