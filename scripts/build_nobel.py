"""Build public/data/nobel.json from the Nobel Prize API + Wikidata.

Usage (from the project root):
    python -I scripts/build_nobel.py            # uses cached raw data if present
    python -I scripts/build_nobel.py --refresh  # re-download everything

Raw downloads are cached in data-raw/ (not shipped). The output is a compact
JSON file the front end loads directly.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw"
OUT = ROOT / "public" / "data" / "nobel.json"

NOBEL_URL = "https://api.nobelprize.org/2.1/laureates?limit=2000"
SPARQL_URL = "https://query.wikidata.org/sparql"
USER_AGENT = "geo-globe-prototype/0.1 (data visualization prototype)"

CATEGORIES = {
    "Physics": "phy",
    "Chemistry": "che",
    "Physiology or Medicine": "med",
    "Literature": "lit",
    "Peace": "pea",
    "Economic Sciences": "eco",
}


# --------------------------------------------------------------------------- io

def http_get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def sparql(query: str) -> list[dict]:
    body = urllib.parse.urlencode({"query": query}).encode()
    req = urllib.request.Request(
        SPARQL_URL,
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/sparql-results+json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)["results"]["bindings"]
        except Exception as e:  # noqa: BLE001 - retry on any transient failure
            if attempt == 3:
                raise
            wait = 5 * (attempt + 1)
            print(f"  sparql retry in {wait}s: {e}")
            time.sleep(wait)
    return []


def cached(path: Path, refresh: bool, fetch):
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    data = fetch()
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


# ---------------------------------------------------------------- small helpers

def en(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict):
        return v.get("en", "") or ""
    return str(v)


def qid_of(node) -> str | None:
    """Pull the Wikidata QID out of a Nobel API `sameAs` list/string."""
    if not node:
        return None
    same = node.get("sameAs") if isinstance(node, dict) else None
    if isinstance(same, str):
        same = [same]
    for url in same or []:
        if "wikidata.org/wiki/Q" in url:
            return url.rsplit("/", 1)[-1]
    return None


def latlon(node) -> tuple[float, float] | None:
    if isinstance(node, dict) and node.get("latitude") and node.get("longitude"):
        try:
            return float(node["latitude"]), float(node["longitude"])
        except ValueError:
            return None
    return None


def parse_point(wkt: str) -> tuple[float, float] | None:
    # "Point(lon lat)"
    try:
        lon, lat = wkt[wkt.index("(") + 1 : wkt.index(")")].split()
        return float(lat), float(lon)
    except (ValueError, IndexError):
        return None


def chunks(seq, n):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i : i + n]


# ------------------------------------------------------------------- wikidata

def fetch_people(qids: list[str]) -> dict:
    """Portrait (P18) and birthplace coordinates (P19/P625) per laureate."""
    out: dict[str, dict] = {}
    for i, batch in enumerate(chunks(sorted(qids), 200)):
        print(f"  wikidata people batch {i + 1}")
        values = " ".join(f"wd:{q}" for q in batch)
        rows = sparql(
            f"""SELECT ?item ?img ?bpc WHERE {{
                VALUES ?item {{ {values} }}
                OPTIONAL {{ ?item wdt:P18 ?img }}
                OPTIONAL {{ ?item wdt:P19/wdt:P625 ?bpc }}
            }}"""
        )
        for r in rows:
            q = r["item"]["value"].rsplit("/", 1)[-1]
            rec = out.setdefault(q, {})
            if "img" in r and "img" not in rec:
                rec["img"] = r["img"]["value"]
            if "bpc" in r and "bpc" not in rec:
                rec["bpc"] = r["bpc"]["value"]
        time.sleep(1)
    return out


def fetch_places(qids: list[str]) -> dict:
    out: dict[str, str] = {}
    for i, batch in enumerate(chunks(sorted(qids), 200)):
        print(f"  wikidata places batch {i + 1}")
        values = " ".join(f"wd:{q}" for q in batch)
        rows = sparql(f"SELECT ?item ?c WHERE {{ VALUES ?item {{ {values} }} ?item wdt:P625 ?c }}")
        for r in rows:
            q = r["item"]["value"].rsplit("/", 1)[-1]
            out.setdefault(q, r["c"]["value"])
        time.sleep(1)
    return out


def commons_thumb(url: str, width: int = 160) -> str:
    # http://commons.wikimedia.org/wiki/Special:FilePath/Foo.jpg -> https ... ?width=160
    url = url.replace("http://", "https://", 1)
    return f"{url}?width={width}"


# ----------------------------------------------------------------------- build

class Places:
    """Deduplicated place table; laureates reference places by index."""

    def __init__(self):
        self.rows: list[dict] = []
        self.index: dict[str, int] = {}

    def add(self, key: str, name: str, country: str, lat: float, lon: float, approx: bool) -> int:
        if key in self.index:
            return self.index[key]
        self.index[key] = len(self.rows)
        row = {"n": name, "c": country, "lat": round(lat, 4), "lon": round(lon, 4)}
        if approx:
            row["approx"] = 1
        self.rows.append(row)
        return self.index[key]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="re-download raw data")
    args = ap.parse_args()

    RAW.mkdir(exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    print("Nobel API ...")
    nobel = cached(RAW / "laureates.json", args.refresh, lambda: http_get_json(NOBEL_URL))
    laureates = nobel["laureates"]
    print(f"  {len(laureates)} laureates")

    # Coordinates we already know, keyed by Wikidata QID (cities and countries).
    # Affiliation places are harvested too: they fill gaps for birth cities.
    known: dict[str, tuple[float, float]] = {}
    city_qids: set[str] = set()

    def harvest(place: dict | None):
        if not place:
            return
        for key in ("cityNow", "countryNow"):
            node = place.get(key)
            q, ll = qid_of(node), latlon(node)
            if q and ll:
                known.setdefault(q, ll)
            elif q and key == "cityNow":
                city_qids.add(q)

    for l in laureates:
        harvest((l.get("birth") or l.get("founded") or {}).get("place"))
        for p in l.get("nobelPrizes", []):
            for a in p.get("affiliations") or []:
                harvest(a)

    print("Wikidata ...")
    people = cached(
        RAW / "wikidata_people.json",
        args.refresh,
        lambda: fetch_people([l["wikidata"]["id"] for l in laureates if l.get("wikidata")]),
    )
    missing_places = sorted(q for q in city_qids if q not in known)
    place_coords = cached(RAW / "wikidata_places.json", args.refresh, lambda: fetch_places(missing_places))
    for q, wkt in place_coords.items():
        ll = parse_point(wkt)
        if ll:
            known.setdefault(q, ll)

    places = Places()
    stats = {"exact": 0, "wikidata": 0, "person_p19": 0, "country": 0, "none": 0}

    def resolve(place: dict | None, person_q: str | None = None) -> int | None:
        """Return a place index for a Nobel API place dict, or None."""
        if not place:
            return None
        city, country = place.get("cityNow"), place.get("countryNow")
        city_name = en(city) or en(place.get("city"))
        country_name = en(country) or en(place.get("country"))
        cq, kq = qid_of(city), qid_of(country)

        if latlon(city):
            stats["exact"] += 1
            return places.add(cq or f"name:{city_name}|{country_name}", city_name, country_name, *latlon(city), False)
        if cq and cq in known:
            stats["wikidata"] += 1
            return places.add(cq, city_name, country_name, *known[cq], False)
        if person_q and people.get(person_q, {}).get("bpc"):
            ll = parse_point(people[person_q]["bpc"])
            if ll:
                stats["person_p19"] += 1
                return places.add(f"p19:{person_q}", city_name or country_name, country_name, *ll, False)
        ll = latlon(country) or (known.get(kq) if kq else None)
        if ll:
            stats["country"] += 1
            # Country centroid: approximate, flagged so the UI can say so.
            return places.add(f"country:{kq or country_name}", country_name, country_name, *ll, True)
        stats["none"] += 1
        return None

    out_laureates = []
    for l in laureates:
        is_org = "orgName" in l
        wq = (l.get("wikidata") or {}).get("id")
        origin = l.get("founded") if is_org else l.get("birth")
        born = None
        if origin and origin.get("year"):
            born = int(origin["year"])
        elif origin and origin.get("date", "")[:4].isdigit():
            born = int(origin["date"][:4])

        prizes = []
        for p in l.get("nobelPrizes", []):
            prize = {
                "y": int(p["awardYear"]),
                "c": CATEGORIES.get(en(p.get("category")), "oth"),
                "m": en(p.get("motivation")).strip().strip('"'),
                "s": p.get("portion", "1"),
            }
            if p.get("prizeStatus") not in (None, "received"):
                prize["st"] = p["prizeStatus"]
            prizes.append(prize)

        rec = {
            "id": l["id"],
            "n": en(l.get("orgName")) if is_org else en(l.get("knownName")) or en(l.get("fullName")),
            "g": "org" if is_org else l.get("gender", ""),
            "b": born,
            "bp": resolve((origin or {}).get("place"), wq),
            "pr": prizes,
        }
        if wq and people.get(wq, {}).get("img"):
            rec["img"] = commons_thumb(people[wq]["img"])
        wiki = (l.get("wikipedia") or {}).get("english")
        if wiki:
            rec["w"] = wiki
        out_laureates.append(rec)

    out = {
        "source": "Nobel Prize API v2.1 (api.nobelprize.org), coordinates and portraits from Wikidata/Wikimedia Commons",
        "generated": time.strftime("%Y-%m-%d"),
        "places": places.rows,
        "laureates": out_laureates,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    n_prizes = sum(len(l["pr"]) for l in out_laureates)
    n_img = sum(1 for l in out_laureates if "img" in l)
    n_bp = sum(1 for l in out_laureates if l["bp"] is not None)
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(out_laureates)} laureates, {n_prizes} prizes, "
          f"{len(places.rows)} places, {n_bp} with birthplace, {n_img} with portrait")
    print("Place resolution:", stats)


if __name__ == "__main__":
    main()
