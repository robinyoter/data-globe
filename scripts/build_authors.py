"""Build public/data/authors.json: best-selling fiction authors at their birthplace city.

List:   en.wikipedia "List of best-selling fiction authors" (estimated sales >= 100 million).
Places: Wikidata - the author's article -> item -> place of birth (P19), rolled up its
        "located in" (P131) chain to the city, so Hampstead -> London, Kita -> Tokyo.

Usage (from the project root):
    python -I scripts/build_authors.py            # uses cached answers in data-raw/authors/
    python -I scripts/build_authors.py --refresh  # re-download everything
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "authors"
OUT = ROOT / "public" / "data" / "authors.json"

PAGE = "List_of_best-selling_fiction_authors"
WP_API = "https://en.wikipedia.org/w/api.php"
SPARQL_URL = "https://query.wikidata.org/sparql"
USER_AGENT = "geo-globe-prototype/0.1 (data visualization prototype)"

PEOPLE_QUERY = """
SELECT ?item ?bp ?bpLabel ?coord ?cc ?ccLabel ?born ?img WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item wdt:P19 ?bp . ?bp wdt:P625 ?coord .
             OPTIONAL {{ ?bp rdfs:label ?bpLabel FILTER(lang(?bpLabel) IN ("en", "mul")) }}
             OPTIONAL {{ ?bp wdt:P17 ?cc . OPTIONAL {{ ?cc rdfs:label ?ccLabel FILTER(lang(?ccLabel) IN ("en", "mul")) }} }} }}
  OPTIONAL {{ ?item wdt:P569 ?born }}
  OPTIONAL {{ ?item wdt:P18 ?img }}
}}
"""

# Walked one level at a time (a single P131* query times out).
CITY_CLASSES_QUERY = "SELECT ?c WHERE { ?c wdt:P279* wd:Q515 }"
NODE_QUERY = """
SELECT ?a ?en ?mul ?type ?coord ?pop ?parent WHERE {{
  VALUES ?a {{ {values} }}
  OPTIONAL {{ ?a wdt:P31 ?type }}
  OPTIONAL {{ ?a wdt:P625 ?coord }}
  OPTIONAL {{ ?a wdt:P1082 ?pop }}
  OPTIONAL {{ ?a wdt:P131 ?parent }}
  OPTIONAL {{ ?a rdfs:label ?en FILTER(lang(?en) = "en") }}
  OPTIONAL {{ ?a rdfs:label ?mul FILTER(lang(?mul) = "mul") }}
}}
"""

# Duo article without a birthplace; both were born in Philadelphia (en.wikipedia).
OVERRIDES = {
    "Stan and Jan Berenstain": ("Philadelphia", "United States", 39.9526, -75.1652),
    # Wikidata gives the house (Ashfield) / the suburb (Edgbaston); show the town.
    "Agatha Christie": ("Torquay", "United Kingdom", 50.4619, -3.5253),
    "Barbara Cartland": ("Birmingham", "United Kingdom", 52.4862, -1.8904),
    # The roll-up picks the larger "Mangaung Metropolitan Municipality" over the city itself.
    "J. R. R. Tolkien": ("Bloemfontein", "South Africa", -29.0852, 26.1596),
}

COUNTRY_ALIASES = {
    "United States of America": "United States",
    "People's Republic of China": "China",
    "Kingdom of the Netherlands": "Netherlands",
    "Republic of Korea": "South Korea",
    "Republic of Ireland": "Ireland",
    "Russian Federation": "Russia",
}


def qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


def point(wkt: str) -> list[float]:
    lon, lat = wkt[wkt.index("(") + 1 : wkt.index(")")].split()
    return [float(lat), float(lon)]


def http_json(req: urllib.request.Request, timeout=120):
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"), strict=False)
        except Exception as e:  # noqa: BLE001 - retry transient failures
            if attempt == 4:
                raise
            wait = 5 * (attempt + 1)
            retry_after = getattr(e, "headers", None) and e.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                wait = max(wait, int(retry_after))
            print(f"  retry in {wait}s: {e}")
            time.sleep(wait)


def wp(params: dict) -> dict:
    params = {**params, "format": "json", "formatversion": "2"}
    req = urllib.request.Request(f"{WP_API}?{urllib.parse.urlencode(params)}", headers={"User-Agent": USER_AGENT})
    res = http_json(req)
    time.sleep(1)
    return res


def sparql(query: str) -> list[dict]:
    req = urllib.request.Request(
        SPARQL_URL,
        data=urllib.parse.urlencode({"query": query}).encode(),
        headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"},
    )
    return http_json(req)["results"]["bindings"]


def cached(path: Path, refresh: bool, fetch):
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    data = fetch()
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


# ---------------------------------------------------------------- wikitext table

def strip_markup(s: str) -> str:
    s = re.sub(r"<ref[^>]*/>|<ref.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"'''?|<[^>]+>", "", s)
    return " ".join(s.split())


def cell_value(cell: str) -> str:
    """Drop the cell's attribute part ('data-sort-value=... |2 billion')."""
    if "|" in cell and not cell.strip().startswith(("[[", "{{")):
        head, _, rest = cell.partition("|")
        if "=" in head and "[[" not in head and "{{" not in head:
            return rest
    return cell


def sales(cell: str) -> float | None:
    """'data-sort-value="2,000 million" |2 billion<ref..>' -> 2000 (millions)."""
    m = re.search(r'data-sort-value="([\d,.]+)\s*million"', cell)
    if m:
        return float(m.group(1).replace(",", ""))
    text = strip_markup(cell_value(cell)).lower()
    m = re.search(r"([\d.,]+)\s*(billion|million)", text)
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return n * 1000 if m.group(2) == "billion" else n


def author_cell(cell: str) -> tuple[str, str]:
    """(display name, article title) from {{sortname|First|Last|link}} or [[Title|Name]]."""
    m = re.search(r"\{\{\s*sortname\s*\|([^}]*)\}\}", cell, re.I)
    if m:
        parts = [p.strip() for p in m.group(1).split("|")]
        pos = [p for p in parts if "=" not in p]
        named = dict(p.split("=", 1) for p in parts if "=" in p)
        name = " ".join(pos[:2]).strip()
        title = pos[2] if len(pos) > 2 and pos[2] else name
        if named.get("dab"):
            title = f"{name} ({named['dab']})"
        if named.get("nolink"):
            title = ""
        return name, title
    m = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", cell)
    if m:
        return (m.group(2) or m.group(1)).strip(), m.group(1).strip()
    return strip_markup(cell), ""


def parse_table(wikitext: str) -> list[dict]:
    start = wikitext.index("{|")
    table = wikitext[start : wikitext.index("\n|}", start)]
    rows = []
    for chunk in table.split("\n|-")[1:]:
        lines = [l for l in chunk.split("\n") if l.startswith("|") and not l.startswith(("|-", "|}"))]
        cells: list[str] = []
        for l in lines:
            cells += l[1:].split("||")
        if len(cells) < 7:
            continue
        name, title = author_cell(cells[0])
        lo, hi = sales(cells[1]), sales(cells[2])
        rows.append({
            "name": strip_markup(name),
            "title": title,
            "min": lo,
            "max": hi if hi is not None else lo,
            "lang": strip_markup(cell_value(cells[3])),
            "works": strip_markup(cell_value(cells[4]))[:160],
            "books": strip_markup(cell_value(cells[5])),
            "nat": strip_markup(cell_value(cells[6])),
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    print("Wikipedia list ...")
    page = cached(RAW / "list.json", args.refresh, lambda: wp({"action": "parse", "page": PAGE, "prop": "wikitext"}))
    rows = parse_table(page["parse"]["wikitext"])
    print(f"  {len(rows)} authors")

    # Article titles -> Wikidata items (follows redirects).
    def fetch_qids():
        found = {}
        titles = [r["title"] for r in rows if r["title"]]
        for n in range(0, len(titles), 50):
            res = wp({"action": "query", "prop": "pageprops", "ppprop": "wikibase_item",
                      "titles": "|".join(titles[n : n + 50]), "redirects": 1})
            q = res.get("query", {})
            norm = {x["from"]: x["to"] for x in q.get("normalized", [])}
            redir = {x["from"]: x["to"] for x in q.get("redirects", [])}
            pages = {p["title"]: p.get("pageprops", {}).get("wikibase_item") for p in q.get("pages", [])}
            for t in titles[n : n + 50]:
                t2 = redir.get(norm.get(t, t), norm.get(t, t))
                found[t] = {"qid": pages.get(t2), "title": t2}
        return found

    qids = cached(RAW / "qids.json", args.refresh, fetch_qids)
    items = sorted({v["qid"] for v in qids.values() if v.get("qid")})
    people_rows = cached(RAW / "people.json", args.refresh,
                         lambda: sparql(PEOPLE_QUERY.format(values=" ".join(f"wd:{q}" for q in items))))
    people: dict[str, dict] = {}
    for r in people_rows:
        p = people.setdefault(qid(r["item"]["value"]), {})
        if "coord" in r and "bp" not in p:
            p.update(bp=qid(r["bp"]["value"]), bpName=r.get("bpLabel", {}).get("value", ""),
                     ll=point(r["coord"]["value"]), countries=[])
        if "ccLabel" in r and "bp" in r and p.get("bp") == qid(r["bp"]["value"]):
            c = COUNTRY_ALIASES.get(r["ccLabel"]["value"], r["ccLabel"]["value"])
            if c not in p["countries"]:
                p["countries"].append(c)
        if "born" in r and "born" not in p:
            y = r["born"]["value"][:4]
            p["born"] = int(y) if y.isdigit() else None
        if "img" in r and "img" not in p:
            p["img"] = r["img"]["value"].replace("http://", "https://", 1) + "?width=160"

    # ---- birthplace -> city ------------------------------------------------------------
    city_classes = set(cached(RAW / "city_classes.json", args.refresh,
                              lambda: [qid(r["c"]["value"]) for r in sparql(CITY_CLASSES_QUERY)]))
    nodes_path = RAW / "nodes.json"
    nodes: dict[str, dict] = {}
    if nodes_path.exists() and not args.refresh:
        nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
    frontier = {p["bp"] for p in people.values() if p.get("bp")}
    for _ in range(6):
        todo = sorted(frontier - set(nodes))
        for n in range(0, len(todo), 150):
            for r in sparql(NODE_QUERY.format(values=" ".join(f"wd:{q}" for q in todo[n : n + 150]))):
                nd = nodes.setdefault(qid(r["a"]["value"]), {"name": "", "types": [], "ll": None, "pop": 0, "parents": []})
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
            time.sleep(1)
        for q in todo:
            nodes.setdefault(q, {"name": "", "types": [], "ll": None, "pop": 0, "parents": []})
        nodes_path.write_text(json.dumps(nodes, ensure_ascii=False), encoding="utf-8")
        frontier = {pa for q in frontier for pa in nodes.get(q, {}).get("parents", [])}
        if not frontier:
            break

    def city_of(bp: str):
        """(key, name, [lat, lon]) of the most populous city on the chain, or None."""
        seen, level, cands = set(), [bp], []
        for _ in range(6):
            nxt = []
            for a in level:
                if a in seen or a not in nodes:
                    continue
                seen.add(a)
                nd = nodes[a]
                if nd["ll"] and set(nd["types"]) & city_classes:
                    cands.append(a)
                nxt += nd["parents"]
            level = nxt
        if not cands:
            return None
        best = max(cands, key=lambda a: nodes[a]["pop"])
        return best, nodes[best]["name"], nodes[best]["ll"]

    places: list[dict] = []
    place_idx: dict[str, int] = {}

    def add_place(key: str, name: str, country: str, ll) -> int:
        if key not in place_idx:
            place_idx[key] = len(places)
            places.append({"n": name, "c": country, "lat": round(ll[0], 4), "lon": round(ll[1], 4)})
        return place_idx[key]

    import math

    def km(a, b) -> float:
        la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
        h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
        return 2 * 6371 * math.asin(min(1, math.sqrt(h)))

    places_before = places  # same list objects; used to map renumbered places back to keys
    rolled: set[int] = set()  # places that are real cities (rolled up, or overrides)
    late: list[tuple[dict, str, str, str, list[float]]] = []  # districts with no city above them
    authors = []
    missing = []
    for i, r in enumerate(rows):
        info = qids.get(r["title"], {}) if r["title"] else {}
        q = info.get("qid")
        p = people.get(q, {}) if q else {}
        rec = {
            "id": str(i),
            "n": r["name"],
            "min": r["min"] if r["min"] is not None else r["max"],
            "max": r["max"],
            "lang": r["lang"],
            "works": r["works"],
            "books": r["books"],
            "nat": r["nat"],
            "b": p.get("born"),
            "p": None,
        }
        if p.get("img"):
            rec["img"] = p["img"]
        if info.get("title"):
            rec["w"] = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(info["title"].replace(" ", "_"))
        # Current country of the birthplace (several for historical ones: take the last listed).
        country = (p.get("countries") or [r["nat"]])[-1]
        if r["name"] in OVERRIDES:
            city, cc, lat, lon = OVERRIDES[r["name"]]
            rec["p"] = add_place(f"override:{city}", city, cc, (lat, lon))
            rolled.add(rec["p"])
        elif p.get("ll"):
            city = city_of(p["bp"])
            if city:
                key, name, ll = city
                rec["p"] = add_place(key, name or p["bpName"], country, ll)
                rolled.add(rec["p"])
            else:
                late.append((rec, p["bp"], p["bpName"] or country, country, p["ll"]))
        else:
            missing.append(r["name"])
        authors.append(rec)

    # A district with no city above it (London boroughs): join a city of the same
    # country within 15 km if one is on the map, else keep it as it is.
    for rec, key, name, country, ll in late:
        near = [(km(ll, (places[i]["lat"], places[i]["lon"])), i) for i in rolled if places[i]["c"] == country]
        near = [x for x in near if x[0] < 15]
        rec["p"] = min(near)[1] if near else add_place(key, name, country, ll)

    # Points of one country closer than 10 km are one city on a globe (London and
    # the City of Westminster): fold each into the neighbour holding more authors.
    load: dict[int, int] = {}
    for a in authors:
        if a["p"] is not None:
            load[a["p"]] = load.get(a["p"], 0) + 1
    into: dict[int, int] = {}
    for i in sorted(load, key=lambda i: -load[i]):
        if i in into:
            continue
        for j in load:
            if j != i and j not in into and load[j] <= load[i] and places[j]["c"] == places[i]["c"]                     and km((places[i]["lat"], places[i]["lon"]), (places[j]["lat"], places[j]["lon"])) < 10:
                into[j] = i
    for a in authors:
        if a["p"] in into:
            a["p"] = into[a["p"]]
    # Drop places nobody points at any more and renumber.
    used = sorted({a["p"] for a in authors if a["p"] is not None})
    renum = {old: new for new, old in enumerate(used)}
    places = [places[i] for i in used]
    for a in authors:
        if a["p"] is not None:
            a["p"] = renum[a["p"]]

    # Names Wikidata only has in the local script (府中町): use the English Wikipedia title.
    odd = [pl for pl in places if not re.search(r"[A-Za-z]", pl["n"])]
    for pl in odd:
        key = next((k for k, i in place_idx.items() if places_before[i] is pl), None)
        if key and key.startswith("Q"):
            ent = http_json(urllib.request.Request(
                "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
                    {"action": "wbgetentities", "ids": key, "props": "sitelinks", "sitefilter": "enwiki", "format": "json"}),
                headers={"User-Agent": USER_AGENT}))
            title = ent.get("entities", {}).get(key, {}).get("sitelinks", {}).get("enwiki", {}).get("title")
            if title:
                pl["n"] = re.sub(r",.*$", "", title)

    result = {
        "source": "en.wikipedia List of best-selling fiction authors; birthplaces from Wikidata",
        "generated": time.strftime("%Y-%m-%d"),
        "places": places,
        "authors": authors,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(authors)} authors, {len(places)} places")
    print("No birthplace:", missing)


if __name__ == "__main__":
    main()
