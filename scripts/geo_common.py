"""Shared helpers for the data build scripts: polite Wikidata / Wikipedia access,
rolling a place up to its city, and folding near-duplicate points together.

Imported by build_artists.py. (Older build scripts carry their own copies.)
"""

from __future__ import annotations

import json
import math
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

USER_AGENT = "geo-globe-prototype/0.1 (data visualization prototype)"
SPARQL_URL = "https://query.wikidata.org/sparql"
WD_API = "https://www.wikidata.org/w/api.php"
WP_API = "https://en.wikipedia.org/w/api.php"

COUNTRY_ALIASES = {
    "United States of America": "United States",
    "People's Republic of China": "China",
    "Kingdom of the Netherlands": "Netherlands",
    "Republic of Korea": "South Korea",
    "Republic of Ireland": "Ireland",
    "Russian Federation": "Russia",
}


# Wikidata files these under a sovereign state (Puerto Rico -> United States); on a
# map of where people come from they read as their own place.
TERRITORIES = {
    "Q1183": "Puerto Rico",
    "Q8646": "Hong Kong",
    "Q14773": "Macau",
    "Q16635": "Guam",
    "Q11703": "U.S. Virgin Islands",
}


# ------------------------------------------------------------------------- network

def http_json(req: urllib.request.Request, timeout: int = 120):
    """GET/POST with retries; honours Retry-After on 429."""
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"), strict=False)
        except Exception as e:  # noqa: BLE001 - retry transient failures
            if attempt == 5:
                raise
            wait = 5 * (attempt + 1)
            retry_after = getattr(e, "headers", None) and e.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                wait = max(wait, int(retry_after))
            print(f"  retry in {wait}s: {e}")
            time.sleep(wait)


def sparql(query: str) -> list[dict]:
    req = urllib.request.Request(
        SPARQL_URL,
        data=urllib.parse.urlencode({"query": query}).encode(),
        headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"},
    )
    return http_json(req)["results"]["bindings"]


def batched(template: str, values: list[str], size: int, what: str, quote: bool = False) -> list[dict]:
    """Run a SPARQL template with {values} filled batch by batch."""
    rows: list[dict] = []
    for n in range(0, len(values), size):
        batch = values[n : n + size]
        vals = " ".join(f'"{v}"' if quote else f"wd:{v}" for v in batch)
        print(f"  {what} {n + len(batch)}/{len(values)}")
        rows += sparql(template.format(values=vals))
        time.sleep(1)
    return rows


def wp(params: dict, host: str = WP_API) -> dict:
    params = {**params, "format": "json", "formatversion": "2"}
    req = urllib.request.Request(f"{host}?{urllib.parse.urlencode(params)}", headers={"User-Agent": USER_AGENT})
    out = http_json(req)
    time.sleep(0.5)
    return out


def cached(path: Path, refresh: bool, fetch):
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    data = fetch()
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def page_items(titles: list[str], path: Path, refresh: bool) -> dict[str, str | None]:
    """en.wikipedia titles -> Wikidata items, 50 titles a request, following redirects;
    disambiguation pages and missing pages map to None. Cached in `path`."""
    pages: dict[str, str | None] = json.loads(path.read_text(encoding="utf-8")) if path.exists() and not refresh else {}
    todo = sorted({t for t in titles if t not in pages})
    for n in range(0, len(todo), 50):
        batch = todo[n: n + 50]
        res = wp({"action": "query", "titles": "|".join(batch), "redirects": 1, "prop": "pageprops",
                  "ppprop": "wikibase_item|disambiguation"}).get("query", {})
        nrm = {x["from"]: x["to"] for x in res.get("normalized", [])}
        red = {x["from"]: x["to"] for x in res.get("redirects", [])}
        got = {x["title"]: x for x in res.get("pages", [])}
        for t in batch:
            pp = got.get(red.get(nrm.get(t, t), nrm.get(t, t)), {}).get("pageprops", {})
            pages[t] = None if "disambiguation" in pp else pp.get("wikibase_item")
        path.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    return pages


def qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


def point(wkt: str) -> list[float]:
    lon, lat = wkt[wkt.index("(") + 1 : wkt.index(")")].split()
    return [float(lat), float(lon)]


def km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(min(1, math.sqrt(h)))


# ------------------------------------------------------------------- place -> city

CITY_CLASSES_QUERY = "SELECT ?c WHERE { ?c wdt:P279* wd:Q515 }"
NODE_QUERY = """
SELECT ?a ?en ?mul ?type ?coord ?pop ?parent ?ccl WHERE {{
  VALUES ?a {{ {values} }}
  OPTIONAL {{ ?a wdt:P31 ?type }}
  OPTIONAL {{ ?a wdt:P625 ?coord }}
  OPTIONAL {{ ?a wdt:P1082 ?pop }}
  OPTIONAL {{ ?a wdt:P131 ?parent }}
  OPTIONAL {{ ?a wdt:P17 ?cc . ?cc rdfs:label ?ccl FILTER(lang(?ccl) = "en") }}
  OPTIONAL {{ ?a rdfs:label ?en FILTER(lang(?en) = "en") }}
  OPTIONAL {{ ?a rdfs:label ?mul FILTER(lang(?mul) = "mul") }}
}}
"""


class Cities:
    """Walks each place's "located in" (P131) chain one level at a time (a single
    P131* query times out) and picks the most populous city on it:
    Hampstead -> London, Kita -> Tokyo, Brooklyn -> New York City."""

    def __init__(self, raw: Path, refresh: bool):
        self.city_classes = set(cached(raw / "city_classes.json", refresh,
                                       lambda: [qid(r["c"]["value"]) for r in sparql(CITY_CLASSES_QUERY)]))
        self.path = raw / "nodes.json"
        self.nodes: dict[str, dict] = {}
        if self.path.exists() and not refresh:
            self.nodes = json.loads(self.path.read_text(encoding="utf-8"))

    def load(self, start: set[str]) -> None:
        frontier = set(start)
        for _ in range(7):
            todo = sorted(frontier - set(self.nodes))
            if todo:
                for r in batched(NODE_QUERY, todo, 120, "places"):
                    nd = self.nodes.setdefault(qid(r["a"]["value"]),
                                               {"name": "", "types": [], "ll": None, "pop": 0, "parents": [], "cc": []})
                    if "en" in r:  # English label wins over the multilingual one ("Osaka", not "Ōsaka-shi")
                        nd["name"] = r["en"]["value"]
                    elif not nd["name"]:
                        nd["name"] = r.get("mul", {}).get("value", "")
                    if "type" in r and qid(r["type"]["value"]) not in nd["types"]:
                        nd["types"].append(qid(r["type"]["value"]))
                    if "coord" in r and not nd["ll"]:
                        nd["ll"] = point(r["coord"]["value"])
                    if "pop" in r:
                        nd["pop"] = max(nd["pop"], float(r["pop"]["value"] or 0))
                    if "parent" in r and qid(r["parent"]["value"]) not in nd["parents"]:
                        nd["parents"].append(qid(r["parent"]["value"]))
                    if "ccl" in r:
                        c = COUNTRY_ALIASES.get(r["ccl"]["value"], r["ccl"]["value"])
                        if c not in nd["cc"]:
                            nd["cc"].append(c)
                for q in todo:
                    self.nodes.setdefault(q, {"name": "", "types": [], "ll": None, "pop": 0, "parents": [], "cc": []})
                self.path.write_text(json.dumps(self.nodes, ensure_ascii=False), encoding="utf-8")
            frontier = {p for q in frontier for p in self.nodes.get(q, {}).get("parents", [])}
            if not frontier:
                break

    def chain(self, start: str) -> list[str]:
        seen, out, level = set(), [], [start]
        for _ in range(7):
            nxt = []
            for a in level:
                if a in seen or a not in self.nodes:
                    continue
                seen.add(a)
                out.append(a)
                nxt += self.nodes[a]["parents"]
            level = nxt
        return out

    def city(self, place: str) -> dict | None:
        """{'key', 'name', 'country', 'll', 'is_city'} for a place QID, or None."""
        chain = self.chain(place)
        cities = [a for a in chain if self.nodes[a]["ll"] and set(self.nodes[a]["types"]) & self.city_classes]
        if cities:
            best = max(cities, key=lambda a: self.nodes[a]["pop"])
            is_city = True
        else:
            located = [a for a in chain if self.nodes[a]["ll"]]
            if not located:
                return None
            # No city above (a hospital in a borough): the nearest populated place, else the place itself.
            # (Stanford, CA is a census place, not a city: keep it rather than its county.)
            settled = [a for a in located if self.nodes[a]["pop"]]
            best = settled[0] if settled and self.nodes[settled[0]]["pop"] < 2_000_000 else located[0]
            is_city = False
        nd = self.nodes[best]
        territory = next((TERRITORIES[a] for a in chain if a in TERRITORIES), None)
        country = territory or next((self.nodes[a]["cc"][0] for a in [best] + chain if self.nodes[a]["cc"]), "")
        return {"key": best, "name": nd["name"], "country": country, "ll": nd["ll"], "is_city": is_city}


# ------------------------------------------------------------------- point clean-up

def fold_nearby(places: list[dict], records: list[dict], key: str = "p", radius_km: float = 10) -> list[dict]:
    """Points of one country closer than `radius_km` are one city on a globe (London
    and the City of Westminster): fold each into the neighbour holding more records,
    then drop unused places and renumber. Returns the new place list."""
    load: dict[int, int] = {}
    for r in records:
        if r.get(key) is not None:
            load[r[key]] = load.get(r[key], 0) + 1
    into: dict[int, int] = {}
    for i in sorted(load, key=lambda i: -load[i]):
        if i in into:
            continue
        for j in load:
            if j != i and j not in into and j not in into.values() and load[j] <= load[i] \
                    and places[j]["c"] == places[i]["c"] \
                    and km((places[i]["lat"], places[i]["lon"]), (places[j]["lat"], places[j]["lon"])) < radius_km:
                into[j] = i
    for r in records:
        if r.get(key) in into:
            r[key] = into[r[key]]
    used = sorted({r[key] for r in records if r.get(key) is not None})
    renum = {old: new for new, old in enumerate(used)}
    for r in records:
        if r.get(key) is not None:
            r[key] = renum[r[key]]
    return [places[i] for i in used]


# ------------------------------------------------------------ Wikipedia infobox

LINK = re.compile(r"\[\[([^\]|#]+)(?:\|([^\]]*))?\]\]")


def infobox_fields(wikitext: str) -> dict[str, str]:
    """Infobox `| key = value`, keeping values that continue over several lines."""
    fields: dict[str, str] = {}
    key = None
    for line in wikitext.splitlines():
        m = re.match(r"^\s*\|\s*([a-z_0-9]+)\s*=(.*)$", line)
        if m:
            key = m.group(1)
            if key in fields:
                key = None
            else:
                fields[key] = m.group(2).strip()
        elif line.strip().startswith("}}") and not line.strip().startswith("}}}"):
            key = None
        elif key:
            fields[key] += " " + line.strip()
    return fields


def plain_text(s: str) -> str:
    s = re.sub(r"\{\{[^{}]*\}\}", " ", s)
    s = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<[^>]+>", " ", s, flags=re.S)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    return " ".join(s.split())


def linked_places(raw: str, skip: set[str]) -> list[dict]:
    """Wikilinks in an infobox value that have coordinates: [{'title', 'text', 'll'}]."""
    links = [(m.group(1).strip(), (m.group(2) or m.group(1)).strip()) for m in LINK.finditer(raw)]
    links = [(t, x) for t, x in links if t not in skip and not t.lower().startswith(("file:", "image:"))]
    # "District, City, Country": prefer the city over a district when both are given.
    if len(links) > 1 and re.search(r"\b(district|ward|borough|neighborhood|neighbourhood)\b|-ku\b", links[0][0], re.I):
        links = links[1:] + links[:1]
    if not links:
        return []
    info = wp({"action": "query", "prop": "coordinates|pageprops", "ppprop": "wikibase_item",
               "titles": "|".join(t for t, _ in links[:6]), "redirects": 1, "coprimary": "primary"})
    q = info.get("query", {})
    redirects = {r["from"]: r["to"] for r in q.get("redirects", [])}
    normalized = {n["from"]: n["to"] for n in q.get("normalized", [])}
    pages = {pg["title"]: pg for pg in q.get("pages", [])}
    out = []
    for t, x in links[:6]:
        t2 = redirects.get(normalized.get(t, t), normalized.get(t, t))
        pg = pages.get(t2, {})
        if pg.get("coordinates") and t2 not in skip:
            c = pg["coordinates"][0]
            out.append({"title": t2, "text": x, "ll": [c["lat"], c["lon"]],
                        "qid": pg.get("pageprops", {}).get("wikibase_item")})
    return out
