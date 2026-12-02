"""Build public/data/boxoffice.json: the directors of the 1,000 highest-grossing films worldwide,
at the city where they were born.

List:   Box Office Mojo "Top Lifetime Grosses - Worldwide" (boxofficemojo.com/chart/top_lifetime_gross/
        ?area=XWW), 5 pages of 200: rank, title, IMDb ID, worldwide gross, year.
Films:  the IMDb ID (Wikidata P345) -> the film's item -> its director(s) (P57); where Wikidata
        names none, the English Wikipedia infobox "director".
Places: each director's birthplace: Wikidata P19 rolled up to the city, else the article infobox
        (scripts/people_places.py).

Usage (from the project root):
    python -I scripts/build_boxoffice.py            # uses cached answers in data-raw/boxoffice/
    python -I scripts/build_boxoffice.py --refresh  # re-download everything
"""

from __future__ import annotations

import argparse
import collections
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import USER_AGENT, batched, cached, fold_nearby, infobox_fields, qid, wp  # noqa: E402
from people_places import Birthplaces, PlaceIndex, people_in_cell  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "boxoffice"
OUT = ROOT / "public" / "data" / "boxoffice.json"
CHART = "https://www.boxofficemojo.com/chart/top_lifetime_gross/?area=XWW&offset={}"
# (the year is a link for most films, plain text for some older ones; rank 1,000 has a comma)
ROW = re.compile(r'mojo-field-type-rank">([\d,]+)</td><td[^>]*><a[^>]*href="/title/(tt\d+)/[^"]*">(.*?)</a></td>'
                 r'<td[^>]*>\$([\d,]+)</td><td[^>]*>(?:<a[^>]*>)?(\d{4})?', re.S)

FILMS_QUERY = """
SELECT ?imdb ?film ?filmTitle ?dir ?dirLabel ?dirTitle WHERE {{
  VALUES ?imdb {{ {values} }}
  ?film wdt:P345 ?imdb .
  OPTIONAL {{ ?fa schema:about ?film ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?filmTitle }}
  OPTIONAL {{
    ?film wdt:P57 ?dir .
    OPTIONAL {{ ?da schema:about ?dir ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?dirTitle }}
    OPTIONAL {{ ?dir rdfs:label ?dirLabel FILTER(lang(?dirLabel) = "en") }}
  }}
}}
"""
DUO_QUERY = """
SELECT ?duo ?part ?partLabel ?partTitle WHERE {{
  VALUES ?duo {{ {values} }}
  FILTER NOT EXISTS {{ ?duo wdt:P31 wd:Q5 }}
  ?duo wdt:P527 ?part . ?part wdt:P31 wd:Q5 .
  OPTIONAL {{ ?pa schema:about ?part ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?partTitle }}
  OPTIONAL {{ ?part rdfs:label ?partLabel FILTER(lang(?partLabel) = "en") }}
}}
"""
PERSON_FIX: dict = {}
# Chinese films Wikidata gives no director: the names in their English Wikipedia infobox (unlinked -
# no article, no Wikidata item, so no birthplace: they are counted, not placed).
FILM_DIRECTORS = {
    "Lost in the Stars": ["Cui Rui", "Liu Xiang"],  # "Lost in the Stars (2022 film)"
    "All Wishes Come True!": ["Mu Zhengyang"],
    "The Ex-File 3: Return of the Exes": ["Tian Yusheng"],
    "Lighting up the Stars": ["Liu Jiangjiang"],
    "Nobody": ["Yu Shui"],  # "Nobody (2025 film)"
}


def chart(refresh: bool) -> list[dict]:
    """The chart's rows; each page is kept in data-raw/boxoffice/chart_<offset>.html."""
    rows = []
    for offset in range(0, 1000, 200):
        path = RAW / f"chart_{offset}.html"
        if refresh or not path.exists():
            req = urllib.request.Request(CHART.format(offset), headers={"User-Agent": USER_AGENT})
            path.write_bytes(urllib.request.urlopen(req, timeout=60).read())
            time.sleep(2)
        page = path.read_text(encoding="utf-8", errors="replace")
        for tr in re.findall(r"<tr><td class=\"a-text-right mojo-header-column.*?</tr>", page, re.S):
            m = ROW.search(tr)
            if not m:
                raise ValueError(f"chart row not parsed: {tr[:400]}")
            rows.append({"rank": int(m.group(1).replace(",", "")), "imdb": m.group(2),
                         "title": html.unescape(m.group(3)).strip(),
                         "gross": int(m.group(4).replace(",", "")), "year": int(m.group(5)) if m.group(5) else None})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    films = chart(args.refresh)
    assert len(films) == 1000 and [f["rank"] for f in films] == list(range(1, 1001)), "chart parse"
    print(f"{len(films)} films: {films[0]['title']} ${films[0]['gross']:,} .. {films[-1]['title']} ${films[-1]['gross']:,}")

    # ---- films -> directors ------------------------------------------------------------------
    by_imdb: dict[str, dict] = {}
    for x in cached(RAW / "wd_films.json", args.refresh,
                    lambda: batched(FILMS_QUERY, [f["imdb"] for f in films], 100, "films", quote=True)):
        f = by_imdb.setdefault(x["imdb"]["value"], {"film": qid(x["film"]["value"]), "article": None, "dirs": {}})
        if "filmTitle" in x:
            f["article"] = x["filmTitle"]["value"]
        if "dir" in x:
            d = qid(x["dir"]["value"])
            f["dirs"].setdefault(d, {"title": x.get("dirTitle", {}).get("value"), "label": x.get("dirLabel", {}).get("value")})
    print(f"Wikidata: {len(by_imdb)} of {len(films)} films found by IMDb ID;"
          f" {sum(1 for f in by_imdb.values() if f['dirs'])} with a director")

    # A director credited as a pair (the Russo brothers, Lord & Miller): its members.
    dir_items = sorted({q for f in by_imdb.values() for q in f["dirs"]})
    duos: dict[str, list[tuple[str, str | None, str | None]]] = collections.defaultdict(list)
    for x in cached(RAW / "wd_duos.json", args.refresh, lambda: batched(DUO_QUERY, dir_items, 150, "directors")):
        duos[qid(x["duo"]["value"])].append((qid(x["part"]["value"]), x.get("partLabel", {}).get("value"),
                                             x.get("partTitle", {}).get("value")))
    print("Pairs split into their members:", {by_q: [m[1] for m in ms] for by_q, ms in duos.items()})

    # Films Wikidata gives no director: the English Wikipedia infobox (the article's title may carry
    # the year: "Lost in the Stars (2023 film)").
    ib_path = RAW / "film_infobox.json"
    ib: dict[str, list] = json.loads(ib_path.read_text(encoding="utf-8")) if ib_path.exists() and not args.refresh else {}
    for f in films:
        w = by_imdb.get(f["imdb"])
        if w and w["dirs"]:
            continue
        if not ib.get(f["imdb"]):
            for title in dict.fromkeys(filter(None, [(w or {}).get("article"), f"{f['title']} ({f['year']} film)",
                                                     f"{f['title']} (film)", f["title"]])):
                pg = wp({"action": "parse", "page": title, "prop": "wikitext", "section": 0, "redirects": 1})
                found = people_in_cell(infobox_fields(pg.get("parse", {}).get("wikitext", "")).get("director", ""))
                if found:
                    ib[f["imdb"]] = found
                    break
            ib_path.write_text(json.dumps(ib, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  no director in Wikidata: #{f['rank']} {f['title']} ({f['year']}) -> infobox {ib.get(f['imdb'])}")

    # Director key: the Wikidata item (a name's article may be a duo's); an article title for the
    # few known only from a film's infobox.
    credits: dict[str, list[int]] = collections.defaultdict(list)
    items: dict[str, tuple[str, str, str | None]] = {}
    ib_titles: dict[str, str] = {}
    no_director = []
    for i, f in enumerate(films):
        w = by_imdb.get(f["imdb"]) or {"dirs": {}}
        keys = []
        for q, d in w["dirs"].items():
            for m, label, title in duos.get(q) or [(q, d["label"], d["title"])]:
                items[m] = (label or title or m, m, title)
                keys.append(m)
        if not keys:
            for title, shown in ib.get(f["imdb"]) or []:
                ib_titles[title] = shown
                keys.append(title)
        if not keys:
            for name in FILM_DIRECTORS.get(f["title"], []):
                ib_titles[f"name:{name}"] = name
                keys.append(f"name:{name}")
        if not keys:
            no_director.append(f"#{f['rank']} {f['title']}")
        for k in keys:
            if i not in credits[k]:
                credits[k].append(i)
    print(f"{len(credits)} directors; no director found: {no_director}")

    # ---- directors -> birthplaces ----------------------------------------------------------------
    bp = Birthplaces(RAW, args.refresh, PERSON_FIX)
    bp.load(sorted(k for k in ib_titles if not k.startswith("name:")), items)
    places = PlaceIndex()
    directors, missing, how = [], [], collections.Counter()
    for key, idx in credits.items():
        who = bp.person(key)
        name = items[key][0] if key in items else ib_titles.get(key) or who["name"]
        rec = {"n": re.sub(r"\s*\(.*\)$", "", name), "b": who["born"], "g": who["sex"] or "m", "f": sorted(idx), "p": None}
        if who["img"]:
            rec["img"] = who["img"]
        if who["wiki"]:
            rec["w"] = who["wiki"]
        city = bp.city(key)
        if city:
            rec["p"] = places.add(city)
            how[city["how"]] += 1
        else:
            missing.append((rec["n"], len(idx), bp.birthplace_text(key)))
        directors.append(rec)
    directors.sort(key=lambda d: d["f"][0])

    pl = fold_nearby(places.places, directors)
    out_films = [{"r": f["rank"], "t": f["title"], "y": f["year"], "g": round(f["gross"] / 1e6)} for f in films]
    OUT.write_text(json.dumps({"source": "Box Office Mojo, Top Lifetime Grosses (worldwide); directors and birthplaces from Wikidata",
                               "generated": time.strftime("%Y-%m-%d"), "places": pl, "films": out_films,
                               "directors": directors}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(directors)} directors, {len(pl)} places; birthplace from {dict(how)}")
    print("Top places:", collections.Counter(pl[d["p"]]["n"] for d in directors if d["p"] is not None).most_common(15))
    print("Countries:", collections.Counter(pl[d["p"]]["c"] for d in directors if d["p"] is not None).most_common(15))
    print(f"Not located ({len(missing)}):", sorted(missing, key=lambda x: -x[1]))


if __name__ == "__main__":
    main()
