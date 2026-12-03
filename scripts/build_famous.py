"""Build public/data/famous.json: the most famous people in history, at the city where they were born.

List:   MIT's Pantheon (pantheon.world), 2025 update: everyone with a Wikipedia biography in 15+
        languages, ranked by its Historical Popularity Index (HPI: languages, page views, age).
        The open dataset person_2025_update.csv.bz2 gives each person's Wikidata item, occupation
        and HPI. Groups (bands, duos) are left out.
Places: Wikidata place of birth rolled up to the city like the other sections, else the article
        infobox (scripts/people_places.py). Pantheon's own birthplace is not used: it is a
        GeoNames point that is sometimes a whole region. People with no known birth city (Homer,
        Moses) drop out; the first KEEP placed are kept and keep their Pantheon rank.

Usage (from the project root):
    python -I scripts/build_famous.py            # uses cached answers in data-raw/pantheon/
    python -I scripts/build_famous.py --refresh  # re-download
"""

from __future__ import annotations

import argparse
import bz2
import collections
import csv
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import USER_AGENT  # noqa: E402
from people_places import Birthplaces, PlaceIndex  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "pantheon"
OUT = ROOT / "public" / "data" / "famous.json"
URL = "https://storage.googleapis.com/pantheon-public-data/person_2025_update.csv.bz2"
LOOK = 1400  # looked up
KEEP = 1000  # kept: the first this many with a known birth city

# Pantheon occupation -> the section's domain filter.
DOMAINS = {
    "leaders": {"POLITICIAN", "NOBLEMAN", "MILITARY PERSONNEL", "DIPLOMAT", "COMPANION", "PUBLIC WORKER",
                "JUDGE", "LAWYER"},
    "religion": {"RELIGIOUS FIGURE", "OCCULTIST", "INSPIRATION"},
    "arts": {"PAINTER", "COMPOSER", "ACTOR", "SINGER", "FILM DIRECTOR", "MUSICIAN", "ARCHITECT", "ARTIST",
             "SCULPTOR", "DESIGNER", "FASHION DESIGNER", "PRODUCER", "DANCER", "COMEDIAN", "PHOTOGRAPHER",
             "CONDUCTOR", "CELEBRITY", "MODEL", "PRESENTER", "SCREENWRITER", "COMIC ARTIST", "YOUTUBER"},
    "letters": {"WRITER", "PHILOSOPHER", "HISTORIAN", "LINGUIST", "SOCIOLOGIST", "ECONOMIST", "PSYCHOLOGIST",
                "CRITIC", "JOURNALIST", "POLITICAL SCIENTIST", "ANTHROPOLOGIST", "ARCHAEOLOGIST"},
    "science": {"PHYSICIST", "MATHEMATICIAN", "INVENTOR", "ASTRONOMER", "BIOLOGIST", "PHYSICIAN", "CHEMIST",
                "ASTRONAUT", "GEOGRAPHER", "COMPUTER SCIENTIST", "ENGINEER", "EXPLORER", "PILOT", "STATISTICIAN",
                "GEOLOGIST", "COSMONAUT"},
}
# Ancient and royal birthplaces Wikidata gives as a state, region or building. None: no city, the
# person drops out; else the town itself as (name, today's country[, lat, lon]); a name that is
# already a place (Istanbul) joins it.
PLACE_FIX: dict[str, tuple | None] = {
    **{n: None for n in ("Herodian Kingdom of Judea", "Ionia", "Mongol Empire", "Francia", "Ancient Egypt", "Canaan",
                         "Achaemenid Empire", "Babylonia", "Palestine", "Ancient Rome", "Edom", "Judaea",
                         "Kingdom of Wessex", "Qi", "Kingdom of Judah", "Roman Italy", "Roman Republic",
                         "Gallia Narbonensis", "Dalmatia", "Persis", "Persian Empire", "Pannonia", "Holy Land",
                         "Ramathaim-Zophim")},
    "Constantinople": ("Istanbul", "Turkey"),
    "Classical Athens": ("Athens", "Greece"),
    "Corduba": ("Córdoba", "Spain"),
    "Lugdunum": ("Lyon", "France"),
    "Sinope": ("Sinop", "Turkey"),
    "Ancient Abdera": ("Abdera", "Greece"),
    "Andes": ("Andes", "Italy"),  # Virgil's village near Mantua
    "Königsberg": ("Königsberg", "Russia"),  # Kaliningrad
    "County Dublin": ("Dublin", "Ireland"),  # James Joyce, born in Rathgar
    "UCSF Health Saint Francis Hospital": ("San Francisco", "United States"),
    "Mount Auburn Hospital": ("Cambridge", "United States", 42.3736, -71.1097),  # Cambridge, Massachusetts
    "Jakob and Johannes parish": ("Stockholm", "Sweden"),
    "Stockholm Palace": ("Stockholm", "Sweden"),
    "Haga Palace": ("Solna", "Sweden"),
    "Östra Ämtervik church parish": ("Östra Ämtervik", "Sweden"),
    "Dunfermline Palace": ("Dunfermline", "United Kingdom"),
    "Beaumont Palace": ("Oxford", "United Kingdom"),
    "Charlottenlund Palace": ("Charlottenlund", "Denmark"),
    "Sorgenfri Palace": ("Kongens Lyngby", "Denmark"),
}
DOMAIN_OF = {occ: d for d, occs in DOMAINS.items() for occ in occs}  # the rest: "other" (sports, business, ...)


def merge_same(places: list[dict], records: list[dict]) -> list[dict]:
    """One place per (name, country) within 25 km: Constantinople joins Istanbul, two Edinburgh items join."""
    keep: list[dict] = []
    where: dict[int, int] = {}
    for i, p in enumerate(places):
        j = next((k for k, q in enumerate(keep) if q["n"] == p["n"] and q["c"] == p["c"]
                  and abs(q["lat"] - p["lat"]) < 0.25 and abs(q["lon"] - p["lon"]) < 0.35), None)
        if j is None:
            keep.append(p)
            j = len(keep) - 1
        where[i] = j
    for r in records:
        r["p"] = where[r["p"]]
    return keep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    src = RAW / "person_2025_update.csv.bz2"
    if args.refresh or not src.exists():
        print("Downloading", URL)
        with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": USER_AGENT}), timeout=300) as r:
            src.write_bytes(r.read())
    with bz2.open(src, "rt", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["is_group"] != "TRUE" and r["wd_id"] and r["hpi"]]
    rows.sort(key=lambda r: -float(r["hpi"]))
    for n, r in enumerate(rows, 1):
        r["rank"] = n
    rows = rows[:LOOK]
    print(f"Pantheon: top {len(rows)} individuals, HPI {rows[0]['hpi']} .. {rows[-1]['hpi']}")

    bp = Birthplaces(RAW, args.refresh)
    items = {r["wd_id"]: (r["name"], r["wd_id"], r["slug"].replace("_", " ")) for r in rows}
    bp.load([], items)

    places = PlaceIndex()
    out, missing, how = [], [], collections.Counter()
    for r in rows:
        q = r["wd_id"]
        city = bp.city(q)
        if city and city["name"] in PLACE_FIX:
            fix = PLACE_FIX[city["name"]]
            city = fix and {"key": f"fix:{fix[0]}|{fix[1]}", "name": fix[0], "country": fix[1],
                            "ll": list(fix[2:4]) if len(fix) > 2 else city["ll"], "how": city["how"]}
        if not city:
            missing.append((r["rank"], r["name"], r["bplace_name"]))
            continue
        if len(out) == KEEP:
            break
        who = bp.person(q)
        rec = {"r": r["rank"], "n": r["name"], "o": r["occupation"].capitalize(),
               "d": DOMAIN_OF.get(r["occupation"], "other"), "p": places.add(city)}
        year = r["birthyear"] or (who["born"] and str(who["born"]))
        if year:
            rec["b"] = int(float(year))
        if r["gender"] in ("F", "M"):
            rec["g"] = r["gender"].lower()
        if who["img"]:
            rec["img"] = who["img"]
        rec["w"] = "https://en.wikipedia.org/wiki/" + r["slug"]
        how[city["how"]] += 1
        out.append(rec)

    pl = merge_same(places.places, out)
    OUT.write_text(json.dumps({"source": "Pantheon 2025 (pantheon.world), Historical Popularity Index",
                               "generated": "2026-12-03", "places": pl, "people": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} people (down to #{out[-1]['r']}), {len(pl)} places;"
          f" birthplace from {dict(how)}")
    print("Domains:", collections.Counter(x["d"] for x in out))
    print("Other occupations:", collections.Counter(x["o"] for x in out if x["d"] == "other").most_common(30))
    print("Top places:", collections.Counter(pl[x["p"]]["n"] for x in out).most_common(15))
    print("Countries:", collections.Counter(pl[x["p"]]["c"] for x in out).most_common(15))
    cut = out[-1]["r"]
    print(f"Not located ({sum(1 for m in missing if m[0] <= cut)} above #{cut}):", [m for m in missing if m[0] <= cut])


if __name__ == "__main__":
    main()
