"""Build public/data/artists.json: the most streamed artists on Spotify, placed where
they were born (solo artists) or formed (groups).

List:   kworb.net/spotify/artists.html (all-time Spotify streams; top N by total streams).
Places: Wikidata, matched exactly by Spotify artist ID (P1902): place of birth (P19) or,
        for groups, location of formation (P740), rolled up to the city. Fallback: the
        English Wikipedia infobox ("birth_place" / "origin").

Usage (from the project root):
    python -I scripts/build_artists.py            # uses cached answers in data-raw/spotify/
    python -I scripts/build_artists.py --refresh  # re-download everything
    python -I scripts/build_artists.py --top 500
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; geo_common lives here
from geo_common import (  # noqa: E402
    USER_AGENT, Cities, batched, cached, fold_nearby, infobox_fields, km, linked_places, plain_text, qid, wp,
)

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "spotify"
OUT = ROOT / "public" / "data" / "artists.json"
KWORB_URL = "https://kworb.net/spotify/artists.html"

ARTIST_QUERY = """
SELECT ?item ?sid ?type ?bp ?formed ?born ?inception ?img ?wiki WHERE {{
  VALUES ?sid {{ {values} }}
  ?item wdt:P1902 ?sid .
  OPTIONAL {{ ?item wdt:P31 ?type }}
  OPTIONAL {{ ?item wdt:P19 ?bp }}
  OPTIONAL {{ ?item wdt:P740 ?formed }}
  OPTIONAL {{ ?item wdt:P569 ?born }}
  OPTIONAL {{ ?item wdt:P571 ?inception }}
  OPTIONAL {{ ?item wdt:P18 ?img }}
  OPTIONAL {{ ?wiki schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> }}
}}
"""

MUSIC_INFOBOX = re.compile(r"\{\{\s*Infobox[ _](musical artist|person|singer|musician|band|rapper)", re.I)
COUNTRY_WORDS = {
    "U.S.", "US", "USA", "United States", "United States of America", "UK", "U.K.", "United Kingdom", "England",
    "Scotland", "Wales", "Northern Ireland", "Canada", "Puerto Rico", "Mexico", "Colombia", "Brazil", "Argentina",
    "South Korea", "Korea", "Japan", "Germany", "France", "Spain", "Italy", "Australia", "Sweden", "Norway",
    "Netherlands", "Ireland", "Republic of Ireland", "India", "Nigeria", "Jamaica", "Barbados", "Trinidad and Tobago",
    "Chile", "Peru", "Venezuela", "Dominican Republic", "Cuba", "Panama", "New Zealand", "Belgium", "Denmark",
}

# Last resort, each with its source; also replaces wrong Wikipedia matches.
# name -> (city, country, lat, lon)
OVERRIDES: dict[str, tuple[str, str, float, float]] = {
    # Audio-drama series (en search hit "Die Flippers" was wrong); recorded at Studio Körting, Hamburg (de.wikipedia "Europa (Label)").
    "Die drei ???": ("Hamburg", "Germany", 53.5511, 9.9937),
    # Children's audio drama of the label Kiddinx, seated in Berlin (de.wikipedia "Kiddinx").
    "Bibi Blocksberg": ("Berlin", "Germany", 52.5200, 13.4050),
    # pt.wikipedia "MC Ryan SP": nascimento_cidade = São Paulo (en search hit "MC Kevin" was wrong).
    "MC Ryan SP": ("São Paulo", "Brazil", -23.5505, -46.6333),
    # en.wikipedia: "a Mexican banda from Mazatlán, Sinaloa".
    "La Arrolladora Banda El Limón De Rene Camacho": ("Mazatlán", "Mexico", 23.2494, -106.4111),
    # Game soundtrack account; Riot Games is based in Los Angeles (en.wikipedia "Riot Games").
    "League of Legends": ("Los Angeles", "United States", 34.0522, -118.2437),
    # Label account (Magenta Discos), "localización: Ciudad Autónoma de Buenos Aires" (es.wikipedia).
    "Magenta": ("Buenos Aires", "Argentina", -34.6037, -58.3816),
    # en.wikipedia origin "Gama, Federal District": an administrative region of Brasília.
    "Grupo Menos É Mais": ("Brasília", "Brazil", -15.7939, -47.8828),
}
# Not placed on purpose: "White Noise Radiance" (rain-sounds account, no place of origin);
# "Kumaar" and "Mambo Kingz" (no birthplace in Wikidata or any Wikipedia checked).


def parse_kworb(page: str) -> list[dict]:
    rows = []
    for m in re.finditer(
        r'<a href="/spotify/artist/([0-9A-Za-z]{22})_songs\.html">(.*?)</a></div></td>\s*'
        r"<td>([\d,.]+)</td>\s*<td>([\d,.\-]*)</td>",
        page,
    ):
        rows.append({
            "sid": m.group(1),
            "name": html.unescape(m.group(2)),
            "streams": float(m.group(3).replace(",", "")),  # millions
            "daily": float(m.group(4).replace(",", "") or 0),  # millions per day
        })
    return rows


def norm(s: str) -> set[str]:
    s = re.sub(r"[^a-z0-9 ]+", " ", s.lower())
    return {w for w in s.split() if w not in {"the", "a", "and", "band", "singer", "rapper", "musician"}}


def wiki_place(name: str, title: str | None, group: bool) -> dict:
    """Infobox place for an artist: {'title', 'field', 'raw', 'cands'} or {'error'}."""
    titles = [title] if title else []
    for q in (name, f"{name} singer", f"{name} band", f"{name} rapper"):
        for h in wp({"action": "query", "list": "search", "srsearch": q, "srlimit": 3}).get("query", {}).get("search", []):
            if h["title"] not in titles:
                titles.append(h["title"])
        if len(titles) >= 6:
            break
    want = norm(name)
    for t in titles[:8]:
        if not norm(re.sub(r"\(.*?\)", "", t)) & want:
            continue
        page = wp({"action": "parse", "page": t, "prop": "wikitext", "section": 0, "redirects": 1})
        text = page.get("parse", {}).get("wikitext", "")
        if not MUSIC_INFOBOX.search(text):
            continue
        f = infobox_fields(text)
        order = ("origin", "birth_place", "location") if group else ("birth_place", "origin", "location")
        field = next((k for k in order if plain_text(f.get(k, "")).strip()), None)
        if not field:
            continue
        cands = linked_places(f[field], COUNTRY_WORDS)
        return {"title": page["parse"]["title"], "field": field, "raw": f[field][:200], "cands": cands}
    return {"error": "no artist page"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--top", type=int, default=500)
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    page_path = RAW / "artists.html"
    if args.refresh or not page_path.exists():
        req = urllib.request.Request(KWORB_URL, headers={"User-Agent": USER_AGENT})
        page_path.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    rows = parse_kworb(page_path.read_text(encoding="utf-8"))[: args.top]
    print(f"kworb: top {len(rows)} artists ({rows[0]['name']} .. {rows[-1]['name']})")

    print("Wikidata by Spotify ID ...")
    wd = cached(RAW / "wd_artists.json", args.refresh,
                lambda: batched(ARTIST_QUERY, [r["sid"] for r in rows], 100, "artists", quote=True))
    items: dict[str, dict] = {}  # spotify id -> best item
    by_q: dict[str, dict] = {}
    for r in wd:
        q = qid(r["item"]["value"])
        it = by_q.setdefault(q, {"q": q, "sid": r["sid"]["value"], "types": set(), "bp": None, "formed": None,
                                 "year": None, "img": None, "wiki": None})
        if "type" in r:
            it["types"].add(qid(r["type"]["value"]))
        for k, src in (("bp", "bp"), ("formed", "formed")):
            if src in r and not it[k]:
                it[k] = qid(r[src]["value"])
        for src in ("born", "inception"):
            y = r.get(src, {}).get("value", "")[:4]
            if y.isdigit() and not it["year"]:
                it["year"] = int(y)
        if "img" in r and not it["img"]:
            it["img"] = r["img"]["value"].replace("http://", "https://", 1) + "?width=160"
        if "wiki" in r:
            it["wiki"] = r["wiki"]["value"]
    for it in by_q.values():
        it["group"] = "Q5" not in it["types"]
        cur = items.get(it["sid"])
        # Several items per Spotify ID (rare): keep the one that has a place.
        if not cur or (not (cur["bp"] or cur["formed"]) and (it["bp"] or it["formed"])):
            items[it["sid"]] = it
    print(f"  matched {len(items)} of {len(rows)}")

    def place_of(it: dict) -> str | None:
        if not it:
            return None
        return (it["formed"] or it["bp"]) if it["group"] else (it["bp"] or it["formed"])

    cities = Cities(RAW, args.refresh)
    cities.load({p for it in items.values() if (p := place_of(it))})

    # English Wikipedia for whatever Wikidata can't place (incremental cache).
    wiki_path = RAW / "wiki_places.json"
    wiki: dict[str, dict] = json.loads(wiki_path.read_text(encoding="utf-8")) if wiki_path.exists() and not args.refresh else {}
    need = [r for r in rows if not (items.get(r["sid"]) and place_of(items[r["sid"]])
                                    and cities.city(place_of(items[r["sid"]])))]
    print(f"Wikipedia: {len(need)} artists without a Wikidata place ...")
    for r in need:
        it = items.get(r["sid"])
        if r["name"] in wiki and wiki[r["name"]].get("cands"):
            continue
        title = urllib.parse.unquote(it["wiki"].rsplit("/", 1)[-1]).replace("_", " ") if it and it.get("wiki") else None
        try:
            wiki[r["name"]] = wiki_place(r["name"], title, bool(it and it["group"]))
        except Exception as e:  # noqa: BLE001
            wiki[r["name"]] = {"error": str(e)}
        wiki_path.write_text(json.dumps(wiki, ensure_ascii=False, indent=1), encoding="utf-8")
    cities.load({c["qid"] for r in need for c in wiki.get(r["name"], {}).get("cands", [])[:1] if c.get("qid")})

    places: list[dict] = []
    place_idx: dict[str, int] = {}

    def add_place(key: str, name: str, country: str, ll) -> int:
        if key not in place_idx:
            place_idx[key] = len(places)
            places.append({"n": name, "c": country, "lat": round(ll[0], 4), "lon": round(ll[1], 4)})
        return place_idx[key]

    artists, missing, how = [], [], {"wikidata": 0, "wikipedia": 0, "override": 0}
    for i, r in enumerate(rows):
        it = items.get(r["sid"]) or {}
        rec = {
            "r": i + 1,
            "n": r["name"],
            "s": round(r["streams"], 1),
            "d": round(r["daily"], 2),
            "g": "group" if it.get("group") else "person",
            "b": it.get("year"),
            "p": None,
        }
        if it.get("img"):
            rec["img"] = it["img"]
        if it.get("wiki"):
            rec["w"] = it["wiki"]
        city = cities.city(place_of(it)) if place_of(it) else None
        if r["name"] in OVERRIDES:
            c, cc, lat, lon = OVERRIDES[r["name"]]
            rec["p"] = add_place(f"override:{c}", c, cc, (lat, lon))
            how["override"] += 1
        elif city:
            rec["p"] = add_place(city["key"], city["name"], city["country"], city["ll"])
            how["wikidata"] += 1
        else:
            res = wiki.get(r["name"], {})
            cand = (res.get("cands") or [None])[0]
            if cand:
                c = cities.city(cand["qid"]) if cand.get("qid") else None
                if c:
                    rec["p"] = add_place(c["key"], c["name"], c["country"], c["ll"])
                else:
                    rec["p"] = add_place(f"wp:{cand['title']}", re.sub(r",.*$", "", cand["text"]), "", cand["ll"])
                rec.setdefault("w", "https://en.wikipedia.org/wiki/" + urllib.parse.quote(res["title"].replace(" ", "_")))
                how["wikipedia"] += 1
            else:
                missing.append((r["name"], res.get("error") or res.get("raw", "")[:60]))
        artists.append(rec)

    # Places with no country (Wikipedia-only): borrow the nearest known place's.
    for pl in places:
        if not pl["c"]:
            near = min((p for p in places if p["c"]), key=lambda p: km((pl["lat"], pl["lon"]), (p["lat"], p["lon"])))
            pl["c"] = near["c"]

    places = fold_nearby(places, artists)
    result = {
        "source": "kworb.net Spotify all-time streams; birthplaces / formation places from Wikidata and Wikipedia",
        "generated": time.strftime("%Y-%m-%d"),
        "places": places,
        "artists": artists,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(artists)} artists, {len(places)} places; placed by {how}")
    print("No place:", missing)


if __name__ == "__main__":
    main()
