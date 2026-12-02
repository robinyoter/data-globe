"""Build public/data/youtubers.json: the 380 most-subscribed YouTubers whose birthplace is known -
people, not brands or music artists - at the city where they were born.

List:   Wikidata people (P31 human) whose occupation is YouTuber or a kind of it (P106, subclass of
        Q17125263), with the subscriber counts Wikidata keeps per YouTube channel (P8687 "social
        media followers" with the channel ID, P2397, and a date). A person's number is the
        latest count of their biggest channel; counts older than 2024 are not used, and nor are
        impossible ones (vandalism: a billion or more).
        So: anonymous and brand channels (T-Series, Cocomelon) are not people and drop out, and
        neither are music artists' official channels (Taylor Swift is not a YouTuber); YouTubers
        who also make music (KSI) stay.
Places: Wikidata place of birth rolled up to the city, else the article infobox
        (scripts/people_places.py). Of the 500 most-subscribed, the first 380 with a known
        birthplace are kept (384 have one; Mark Rober, #7, has only a county), ranked 1-380.

Usage (from the project root):
    python -I scripts/build_youtubers.py            # uses cached answers in data-raw/youtubers/
    python -I scripts/build_youtubers.py --refresh  # re-download everything
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import batched, cached, fold_nearby, qid, sparql  # noqa: E402
from people_places import Birthplaces, PlaceIndex  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "youtubers"
OUT = ROOT / "public" / "data" / "youtubers.json"
TOP = 500  # looked up
KEEP = 380  # kept: the first this many with a known birthplace

COUNTS_QUERY = """
SELECT ?p ?subs ?when ?chan WHERE {
  ?p wdt:P31 wd:Q5 ; wdt:P106 ?occ .
  ?occ wdt:P279* wd:Q17125263 .
  ?p p:P8687 ?st .
  ?st ps:P8687 ?subs ; pq:P2397 ?chan .
  OPTIONAL { ?st pq:P585 ?when }
  FILTER(?subs >= 1000000)
}
"""
NAMES_QUERY = """
SELECT ?p ?label ?other ?title WHERE {{
  VALUES ?p {{ {values} }}
  OPTIONAL {{ ?p rdfs:label ?label FILTER(lang(?label) = "en") }}
  OPTIONAL {{ ?p rdfs:label ?other FILTER(lang(?other) IN ("mul", "es", "pt", "id", "vi", "ru", "hi", "ko", "ja", "ar")) }}
  OPTIONAL {{ ?a schema:about ?p ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?title }}
}}
"""
PERSON_FIX: dict = {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    rows = cached(RAW / "counts.json", args.refresh, lambda: {"fetched": time.strftime("%Y-%m-%d"), "rows": sparql(COUNTS_QUERY)})
    per: dict[str, dict] = collections.defaultdict(dict)  # person -> channel -> (date, subscribers)
    for r in rows["rows"]:
        q, ch = qid(r["p"]["value"]), r["chan"]["value"]
        when, subs = r.get("when", {}).get("value", ""), int(float(r["subs"]["value"]))
        if ch not in per[q] or when > per[q][ch][0]:
            per[q][ch] = (when, subs)
    people = []
    for q, chans in per.items():
        fresh = {ch: v for ch, v in chans.items() if v[0] >= "2024" and v[1] < 1_000_000_000}
        if fresh:
            ch, (when, subs) = max(fresh.items(), key=lambda kv: kv[1][1])
            people.append({"q": q, "subs": subs, "when": when[:10], "channel": ch})
    people.sort(key=lambda x: -x["subs"])
    people = people[:TOP]
    print(f"{len(per)} YouTubers with a count of 1M+; top {len(people)}: {people[0]['subs']:,} .. {people[-1]['subs']:,};"
          f" counts dated {min(p['when'] for p in people)} .. {max(p['when'] for p in people)}")

    names: dict[str, tuple[str, str | None]] = {}
    for x in cached(RAW / "names.json", args.refresh, lambda: batched(NAMES_QUERY, [p["q"] for p in people], 150, "names")):
        q = qid(x["p"]["value"])
        # (a few have no English label: their name in another language)
        label = x.get("label", {}).get("value") or x.get("other", {}).get("value")
        title = x.get("title", {}).get("value")
        old = names.get(q, (None, None))
        names[q] = (label or old[0], title or old[1])

    bp = Birthplaces(RAW, args.refresh, PERSON_FIX)
    items = {p["q"]: ((names.get(p["q"], (None, None))[0] or names.get(p["q"], (None, None))[1] or p["q"]), p["q"],
                      names.get(p["q"], (None, None))[1]) for p in people}
    bp.load([], items)
    places = PlaceIndex()
    out, missing, how = [], [], collections.Counter()
    for n, p in enumerate(people, 1):
        city = bp.city(p["q"])
        if not city:
            missing.append((n, items[p["q"]][0], bp.birthplace_text(p["q"])))
            continue
        if len(out) == KEEP:
            continue
        who = bp.person(p["q"])
        rec = {"r": len(out) + 1, "n": items[p["q"]][0], "s": p["subs"], "ch": p["channel"], "b": who["born"],
               "g": who["sex"] or "m", "p": places.add(city)}
        if who["img"]:
            rec["img"] = who["img"]
        if who["wiki"]:
            rec["w"] = who["wiki"]
        how[city["how"]] += 1
        out.append(rec)

    pl = fold_nearby(places.places, out)
    OUT.write_text(json.dumps({"source": "Wikidata: YouTubers' subscriber counts (P8687) and birthplaces",
                               "generated": rows["fetched"], "places": pl, "youtubers": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out)} YouTubers, {len(pl)} places; birthplace from {dict(how)}")
    print("Top places:", collections.Counter(pl[x["p"]]["n"] for x in out if x["p"] is not None).most_common(15))
    print("Countries:", collections.Counter(pl[x["p"]]["c"] for x in out if x["p"] is not None).most_common(15))
    print(f"Left out, no known birthplace ({len(missing)} of the top {TOP}):", missing)


if __name__ == "__main__":
    main()
