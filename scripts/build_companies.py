"""Build public/data/companies.json: the largest public companies by revenue,
placed at their headquarters city.

Input:  data-src/companies_revenue.csv  (export of companiesmarketcap.com
        "Companies ranked by revenue": Rank, Name, Symbol, revenue_ttm, price, country)
Coords: Wikidata - company matched by stock ticker (P414 / P249), then by name,
        then by full-text search; headquarters (P159) rolled up to its city (P131*).

Usage (from the project root):
    python -I scripts/build_companies.py            # uses cached Wikidata answers
    python -I scripts/build_companies.py --refresh  # re-query Wikidata
    python -I scripts/build_companies.py --top 1000
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "companies"
CSV_PATH = ROOT / "data-src" / "companies_revenue.csv"
OUT = ROOT / "public" / "data" / "companies.json"

SPARQL_URL = "https://query.wikidata.org/sparql"
API_URL = "https://www.wikidata.org/w/api.php"
USER_AGENT = "geo-globe-prototype/0.1 (data visualization prototype)"

# Every listed company with a ticker and a headquarters that has coordinates.
TICKER_QUERY = """
SELECT ?item ?itemLabel ?ticker ?hq ?hqLabel ?coord ?hqCountry ?country ?wiki WHERE {
  ?item p:P414 ?st . ?st pq:P249 ?ticker .
  ?item wdt:P159 ?hq . ?hq wdt:P625 ?coord .
  OPTIONAL { ?item rdfs:label ?itemLabel FILTER(lang(?itemLabel) IN ("en", "mul")) }
  OPTIONAL { ?hq rdfs:label ?hqLabel FILTER(lang(?hqLabel) IN ("en", "mul")) }
  OPTIONAL { ?hq wdt:P17 ?hqCountry }
  OPTIONAL { ?item wdt:P17 ?country }
  OPTIONAL { ?wiki schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> }
}
"""

# HQ of arbitrary companies (search hits without a ticker in Wikidata).
HQ_QUERY = """
SELECT ?item ?itemLabel ?hq ?hqLabel ?coord ?hqCountry ?country ?wiki WHERE {{
  VALUES ?item {{ {values} }}
  ?item wdt:P159 ?hq . ?hq wdt:P625 ?coord .
  OPTIONAL {{ ?item rdfs:label ?itemLabel FILTER(lang(?itemLabel) IN ("en", "mul")) }}
  OPTIONAL {{ ?hq rdfs:label ?hqLabel FILTER(lang(?hqLabel) IN ("en", "mul")) }}
  OPTIONAL {{ ?hq wdt:P17 ?hqCountry }}
  OPTIONAL {{ ?item wdt:P17 ?country }}
  OPTIONAL {{ ?wiki schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> }}
}}
"""

# Walk an HQ's "located in" (P131) chain one level at a time (a single P131*
# query times out) and keep the ancestors that are cities, so districts,
# buildings and wards roll up to their city.
CITY_CLASSES_QUERY = "SELECT ?c WHERE { ?c wdt:P279* wd:Q515 }"
NODE_QUERY = """
SELECT ?a ?aLabel ?type ?coord ?pop ?parent ?cc WHERE {{
  VALUES ?a {{ {values} }}
  OPTIONAL {{ ?a wdt:P31 ?type }}
  OPTIONAL {{ ?a wdt:P625 ?coord }}
  OPTIONAL {{ ?a wdt:P1082 ?pop }}
  OPTIONAL {{ ?a wdt:P131 ?parent }}
  OPTIONAL {{ ?a wdt:P17 ?cc }}
  OPTIONAL {{ ?a rdfs:label ?aLabel FILTER(lang(?aLabel) IN ("en", "mul")) }}
}}
"""

COUNTRY_LABELS_QUERY = """
SELECT ?c ?label WHERE {{ VALUES ?c {{ {values} }} ?c rdfs:label ?label FILTER(lang(?label) IN ("en", "mul")) }}
"""

# Wikidata gives a legal/registered address for a few big names; place them at the
# operational headquarters instead. CSV name -> (city, country, lat, lon)
OVERRIDES = {
    "Tencent": ("Shenzhen", "China", 22.5431, 114.0579),
    "Universal Music Group": ("Hilversum", "Netherlands", 52.2292, 5.1669),
    # No P159 on Wikidata; moved its headquarters from San Ramon to Houston.
    "Chevron": ("Houston", "United States", 29.7604, -95.3698),
    # Operational HQ is Singapore (en.wikipedia "Shein": 112 Robinson Road); the listing says China.
    "SHEIN Global Holdings": ("Singapore", "Singapore", 1.2796, 103.8490),
    # No usable English page or Wikidata HQ. Source in each comment.
    "MediPal Holdings Corporation": ("Tokyo", "Japan", 35.6762, 139.6503),  # ja.wikipedia: Chuo, Tokyo
    "Alfresa Holdings Corporation": ("Tokyo", "Japan", 35.6762, 139.6503),  # ja.wikipedia: Otemachi, Chiyoda
    "Suzuken Co., Ltd.": ("Nagoya", "Japan", 35.1815, 136.9066),  # ja.wikipedia: Higashi-ku, Nagoya
    "Hanwa Co., Ltd.": ("Osaka", "Japan", 34.6937, 135.5023),  # ja.wikipedia: Osaka head office (also Tokyo)
    "Vietnam National Petroleum Group": ("Hanoi", "Vietnam", 21.0285, 105.8542),  # vi.wikipedia: 1 Kham Thien, Hanoi
    "Muyuan Foods": ("Nanyang", "China", 32.9907, 112.5283),  # Wikidata P740: Wolong District, Nanyang
    "CMOC": ("Luanchuan", "China", 33.7850, 111.6150),  # en.wikipedia "CMOC Group Limited"
    "ENN Natural Gas Co.,Ltd.": ("Langfang", "China", 39.5380, 116.6837),  # en.wikipedia "ENN Group"
    "Synnex Technology International": ("Taipei", "Taiwan", 25.0330, 121.5654),  # Taiwanese distributor, not US SYNNEX
    "Redington India": ("Chennai", "India", 13.0827, 80.2707),  # registered office, Guindy, Chennai
    "Is Yatirim Menkul Degerler Anonim Sirketi": ("Istanbul", "Turkey", 41.0082, 28.9784),  # Is Kuleleri, Levent
    "Guangdong HAID Group": ("Guangzhou", "China", 23.1291, 113.2644),  # Panyu District, Guangzhou
    "Jiangsu Eastern Shenghong": ("Suzhou", "China", 31.2989, 120.5853),  # Shengze, Wujiang District, Suzhou
    "Zhejiang Huayou Cobalt": ("Tongxiang", "China", 30.6302, 120.5650),  # en.wikipedia: Tongxiang Economic Development Zone
    # Not confirmed by a public page here; best knowledge, check the annual report if it matters.
    "New Hope Liuhe": ("Beijing", "China", 39.9042, 116.4074),
    "Citic Pacific Special Steel Group": ("Jiangyin", "China", 31.9108, 120.2852),
}

# City-states: an unplaced company there goes to the city itself, not a guess.
CITY_STATES = {"Hong Kong", "Singapore", "Macau", "Monaco"}


def filed_under_china(country: str, ccs) -> bool:
    """Wikidata files Hong Kong/Macau under China; keep the listed name for them."""
    return country in ("Hong Kong", "Macau") and "China" in ccs

# Wikidata country labels that differ from the CSV's country names.
COUNTRY_ALIASES = {
    "United States of America": "United States",
    "People's Republic of China": "China",
    "Kingdom of the Netherlands": "Netherlands",
    "Republic of Korea": "South Korea",
    "Republic of China": "Taiwan",
    "Republic of Ireland": "Ireland",
    "Russian Federation": "Russia",
}

LEGAL_SUFFIXES = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|ag|se|sa|s\.a|nv|n\.v|ab|asa|oyj|spa|s\.p\.a|"
    r"holdings?|group|the|kk|k\.k|bhd|berhad|tbk|pcl|public|gmbh|kgaa|lp|llc|sab de cv|de cv|sab|as|a/s)\b\.?"
)


def norm_country(c: str) -> str:
    return COUNTRY_ALIASES.get(c, c)


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = s.replace("&", " and ")
    s = LEGAL_SUFFIXES.sub(" ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def base_ticker(sym: str) -> str:
    """'2222.SR' -> '2222', 'BRK-B' -> 'BRK.B', 'AMZN' -> 'AMZN'."""
    if "." in sym and not sym.endswith((".A", ".B")):
        sym = sym.rsplit(".", 1)[0]
    return sym.replace("-", ".").upper()


def parse_point(wkt: str) -> tuple[float, float] | None:
    try:
        lon, lat = wkt[wkt.index("(") + 1 : wkt.index(")")].split()
        return float(lat), float(lon)
    except (ValueError, IndexError):
        return None


def qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


def http_json(req: urllib.request.Request, timeout=180):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"), strict=False)
        except Exception as e:  # noqa: BLE001 - retry transient failures
            if attempt == 3:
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


def batched_sparql(template: str, qids: list[str], size: int, what: str) -> list[dict]:
    rows: list[dict] = []
    for n in range(0, len(qids), size):
        batch = qids[n : n + size]
        print(f"  {what} {n + len(batch)}/{len(qids)}")
        rows += sparql(template.format(values=" ".join(f"wd:{q}" for q in batch)))
        time.sleep(1)
    return rows


def search_entity(name: str) -> list[str]:
    params = urllib.parse.urlencode(
        {"action": "wbsearchentities", "search": name, "language": "en", "type": "item", "limit": 5, "format": "json"}
    )
    req = urllib.request.Request(f"{API_URL}?{params}", headers={"User-Agent": USER_AGENT})
    return [r["id"] for r in http_json(req, 60).get("search", [])]


# ---- Wikipedia fallback ----------------------------------------------------------
# For companies Wikidata can't place, read "Headquarters" from the English
# Wikipedia infobox and take the coordinates of the city it links to.
WP_API = "https://en.wikipedia.org/w/api.php"
HQ_FIELDS = ("hq_location_city", "location_city", "hq_location", "headquarters", "location")
COUNTRY_FIELDS = ("hq_location_country", "location_country")
LINK = re.compile(r"\[\[([^\]|#]+)(?:\|([^\]]*))?\]\]")


def wp(params: dict) -> dict:
    params = {**params, "format": "json", "formatversion": "2"}
    req = urllib.request.Request(f"{WP_API}?{urllib.parse.urlencode(params)}", headers={"User-Agent": USER_AGENT})
    out = http_json(req, 60)
    time.sleep(0.3)
    return out


def infobox_fields(wikitext: str) -> dict[str, str]:
    """Infobox `| key = value`, keeping values that continue over several lines."""
    fields: dict[str, str] = {}
    key = None
    for line in wikitext.splitlines():
        m = re.match(r"^\s*\|\s*([a-z_0-9]+)\s*=(.*)$", line)
        if m:
            key = m.group(1)
            if key in fields:
                key = None  # a second infobox: keep the first value
            else:
                fields[key] = m.group(2).strip()
        elif line.strip().startswith("}}") and not line.strip().startswith("}}}"):
            key = None
        elif key:
            fields[key] += " " + line.strip()
    return fields


COMPANY_INFOBOX = re.compile(r"\{\{\s*Infobox[ _](company|dot-com company|bank|corporation|organization|financial|brand)", re.I)


COUNTRY_WORDS = {
    "United States": ("United States", "U.S.", "American", "US"),
    "United Kingdom": ("United Kingdom", "UK", "British", "England", "English", "Scotland"),
    "South Korea": ("South Korea", "Korea", "Korean"),
    "China": ("China", "Chinese"),
    "Hong Kong": ("Hong Kong",),
    "Taiwan": ("Taiwan", "Taiwanese"),
    "Japan": ("Japan", "Japanese"),
}
INFOBOX_COUNTRY = {"U.S.": "United States", "US": "United States", "USA": "United States", "U.S": "United States",
                   "UK": "United Kingdom", "England": "United Kingdom", "Scotland": "United Kingdom",
                   "Republic of Ireland": "Ireland", "Korea": "South Korea", "PRC": "China",
                   "People's Republic of China": "China", "Mainland China": "China", "Republic of China": "Taiwan",
                   "ROC": "Taiwan", "United States of America": "United States", "Korea, South": "South Korea",
                   "Republic of Korea": "South Korea", "Russian Federation": "Russia", "UAE": "United Arab Emirates"}
HQ_SENTENCE = re.compile(r"(?:headquartered|headquarters|based)\s+(?:is\s+)?in\s+((?:[^.\n]*?\[\[[^\]]+\]\]){1,3})", re.I)
# Sub-city units only: a zone or county may be the real place (Tongxiang, Luanchuan).
DISTRICT = re.compile(r"\b(district|ward|subdistrict)\b|-ku\b", re.I)


def plain_text(s: str) -> str:
    s = re.sub(r"\{\{[^{}]*\}\}", " ", s)
    s = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<[^>]+>", " ", s, flags=re.S)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    return s


def company_country_ok(text: str, fields: dict, country: str) -> bool:
    """The page must not place the company in another country than the listing."""
    for k in COUNTRY_FIELDS:
        v = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", fields.get(k, "")).strip()
        if v:
            v = INFOBOX_COUNTRY.get(v, norm_country(v))
            return v == country or v in COUNTRY_WORDS.get(country, ())
    lead = plain_text(text)[:6000]
    return any(w in lead for w in COUNTRY_WORDS.get(country, (country,)))


def find_company_page(name: str, wiki_url: str | None, country: str) -> tuple[str, str, dict] | None:
    """(title, wikitext, fields) of the company's own page. Accepted when the title
    shares at least half the name's words (or the lead spells the full name), the
    page doesn't place the company in another country, and it states an HQ."""
    titles: list[str] = []
    if wiki_url:
        titles.append(urllib.parse.unquote(wiki_url.rsplit("/", 1)[-1]).replace("_", " "))
    q = re.sub(r"\(.*?\)", "", name).strip()
    for query in (q, f"{q} company", f"{norm_name(q)} company"):
        for h in wp({"action": "query", "list": "search", "srsearch": query, "srlimit": 5}).get("query", {}).get("search", []):
            if h["title"] not in titles:
                titles.append(h["title"])
        if len(titles) >= 8:
            break
    want = set(norm_name(q).split())
    alias = set(norm_name(" ".join(re.findall(r"\((.*?)\)", name))).split())
    full = norm_name(q)
    for n, title in enumerate(titles[:10]):
        have = set(norm_name(re.sub(r"\(.*?\)", "", title)).split())
        overlap = len(have & want) / max(1, len(want))
        # A title with no word in common (Petrolimex for "Vietnam National Petroleum
        # Group") is still checked if it is a top hit: its lead must spell the name.
        if not (overlap > 0 or (alias and have & alias) or n < 4):
            continue
        page = wp({"action": "parse", "page": title, "prop": "wikitext", "section": 0, "redirects": 1})
        text = page.get("parse", {}).get("wikitext", "")
        if not text:
            continue
        if overlap < 0.5 and not (alias and have & alias) and full not in norm_name(plain_text(text)[:3000]):
            continue
        fields = infobox_fields(text) if COMPANY_INFOBOX.search(text) else {}
        if not company_country_ok(text, fields, country):
            continue
        if any(fields.get(k) for k in HQ_FIELDS):
            return page["parse"]["title"], text, fields
        m = HQ_SENTENCE.search(text[:8000])
        if m:
            return page["parse"]["title"], text, {"headquarters": m.group(1)}
    return None


def wikipedia_hq(name: str, wiki_url: str | None, country: str, country_names: set[str]) -> dict:
    """{'title', 'field', 'raw', 'plain', 'cands': [{'title', 'text', 'lat', 'lon'}], 'country'} or {'error'}."""
    found = find_company_page(name, wiki_url, country)
    if not found:
        return {"error": "no company page"}
    title, text, f = found
    field = next(k for k in HQ_FIELDS if f.get(k))
    raw = f[field]
    hq_country = next((re.sub(r"[\[\]]", "", f[k]).split("|")[-1].strip() for k in COUNTRY_FIELDS if f.get(k)), "")
    links = [(m.group(1).strip(), (m.group(2) or m.group(1)).strip()) for m in LINK.finditer(raw)]
    links = [(t, x) for t, x in links if t not in country_names and not t.lower().startswith(("file:", "image:"))]
    # "District, City, Province": prefer the city over a district or zone when both are given.
    if len(links) > 1 and DISTRICT.search(links[0][0]):
        links = links[1:] + links[:1]
    plain = plain_text(raw).replace("|", " ").split(",")[0].strip()
    cands = []
    if links:
        info = wp({"action": "query", "prop": "coordinates", "titles": "|".join(t for t, _ in links[:6]),
                   "redirects": 1, "coprimary": "primary"})
        redirects = {r["from"]: r["to"] for r in info.get("query", {}).get("redirects", [])}
        normalized = {n["from"]: n["to"] for n in info.get("query", {}).get("normalized", [])}
        coords = {pg["title"]: pg["coordinates"][0] for pg in info.get("query", {}).get("pages", []) if pg.get("coordinates")}
        for t, x in links[:6]:
            t2 = redirects.get(normalized.get(t, t), normalized.get(t, t))
            if t2 in coords and t2 not in country_names:
                cands.append({"title": t2, "text": x, "lat": coords[t2]["lat"], "lon": coords[t2]["lon"]})
    return {"title": title, "field": field, "raw": raw[:200], "plain": plain, "cands": cands, "country": hq_country}


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    import math
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(min(1, math.sqrt(h)))


def cached(path: Path, refresh: bool, fetch):
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))
    data = fetch()
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--top", type=int, default=1000)
    args = ap.parse_args()
    OUT.parent.mkdir(parents=True, exist_ok=True)

    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    rows = [r for r in rows if r.get("revenue_ttm")]
    for r in rows:
        r["Name"] = html.unescape(r["Name"])
    rows.sort(key=lambda r: int(r["Rank"]))
    rows = rows[: args.top]
    print(f"CSV: top {len(rows)} by revenue (#{rows[0]['Rank']}..#{rows[-1]['Rank']})")

    print("Wikidata tickers ...")
    wd = cached(RAW / "wd_tickers.json", args.refresh, lambda: sparql(TICKER_QUERY))
    country_qids = sorted({qid(r[k]["value"]) for r in wd for k in ("hqCountry", "country") if k in r})
    clabels: dict[str, str] = cached(
        RAW / "wd_countries.json",
        args.refresh,
        lambda: {
            qid(r["c"]["value"]): r["label"]["value"]
            for r in sparql(COUNTRY_LABELS_QUERY.format(values=" ".join(f"wd:{q}" for q in country_qids)))
        },
    )

    def country_of(r: dict, key: str) -> str:
        return norm_country(clabels.get(qid(r[key]["value"]), "")) if key in r else ""

    # ---- index Wikidata companies --------------------------------------------------
    items: dict[str, dict] = {}
    by_ticker: dict[str, set[str]] = {}
    by_name: dict[tuple[str, str], set[str]] = {}

    def add_row(r: dict) -> None:
        q = qid(r["item"]["value"])
        it = items.setdefault(q, {"q": q, "label": "", "hqs": {}, "countries": set()})
        it["label"] = it["label"] or r.get("itemLabel", {}).get("value", "")
        ll = parse_point(r["coord"]["value"])
        if ll:
            it["hqs"].setdefault(
                qid(r["hq"]["value"]),
                {"name": r.get("hqLabel", {}).get("value", ""), "ll": ll, "country": country_of(r, "hqCountry")},
            )
        for k in ("country", "hqCountry"):
            if k in r:
                it["countries"].add(country_of(r, k))
        if "wiki" in r:
            it["wiki"] = r["wiki"]["value"]
        if "ticker" in r:
            by_ticker.setdefault(r["ticker"]["value"].replace("-", ".").upper(), set()).add(q)

    for r in wd:
        add_row(r)
    for q, it in items.items():
        for c in it["countries"] or {""}:
            by_name.setdefault((norm_name(it["label"]), c), set()).add(q)

    def country_ok(q: str, country: str) -> bool:
        # Same ticker/name can belong to another exchange's company: require the
        # country to agree whenever Wikidata knows it.
        cs = items[q]["countries"] - {""}
        return not cs or country in cs

    def pick(cands: set[str], country: str) -> str | None:
        cands = {q for q in cands if items[q]["hqs"] and country_ok(q, country)}
        return next(iter(cands)) if len(cands) == 1 else None

    # ---- match: 1) ticker, 2) normalized name, 3) full-text search ------------------
    match: dict[int, tuple[str, str]] = {}
    for i, r in enumerate(rows):
        q = pick(by_ticker.get(base_ticker(r["Symbol"]), set()), r["country"])
        how = "ticker"
        if not q:
            q = pick(by_name.get((norm_name(r["Name"]), r["country"]), set()), r["country"])
            how = "name"
        if q:
            match[i] = (q, how)

    left = [i for i in range(len(rows)) if i not in match]
    print(f"  matched {len(match)}; searching {len(left)} by name ...")
    # Incremental: progress is saved after each lookup, so a rate-limit stop loses nothing.
    search_path = RAW / "wd_search.json"
    found: dict[str, list[str]] = {}
    if search_path.exists() and not args.refresh:
        found = json.loads(search_path.read_text(encoding="utf-8"))
    for n, i in enumerate(left):
        name = rows[i]["Name"]
        if name in found:
            continue
        try:
            found[name] = search_entity(re.sub(r"\(.*?\)", "", name).strip())
        except Exception as e:  # noqa: BLE001
            print(f"  search failed for {name!r}: {e} - rerun later to fill it in")
            break
        search_path.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
        if n % 25 == 0:
            print(f"  searched {n}/{len(left)}")
        time.sleep(1.0)

    # Search hits without a ticker in Wikidata (Chevron, for one): fetch their HQs.
    extra_q = sorted({q for i in left for q in found.get(rows[i]["Name"], [])[:3]} - set(items))
    extra_path = RAW / "wd_extra.json"
    extra: dict[str, list[dict]] = {}  # qid -> rows; incremental
    if extra_path.exists() and not args.refresh:
        extra = json.loads(extra_path.read_text(encoding="utf-8"))
    todo = [q for q in extra_q if q not in extra]
    if todo:
        for r in batched_sparql(HQ_QUERY, todo, 100, "extra HQs"):
            extra.setdefault(qid(r["item"]["value"]), []).append(r)
        for q in todo:
            extra.setdefault(q, [])
        extra_path.write_text(json.dumps(extra, ensure_ascii=False), encoding="utf-8")
    extra_rows = [r for rs in extra.values() for r in rs]
    missing_c = sorted({qid(r[k]["value"]) for r in extra_rows for k in ("hqCountry", "country") if k in r} - set(clabels))
    if missing_c:
        for r in sparql(COUNTRY_LABELS_QUERY.format(values=" ".join(f"wd:{q}" for q in missing_c))):
            clabels[qid(r["c"]["value"])] = r["label"]["value"]
        (RAW / "wd_countries.json").write_text(json.dumps(clabels, ensure_ascii=False), encoding="utf-8")
    for r in extra_rows:
        add_row(r)
    for i in left:
        # Text search is fuzzy: demand a positive country match, not just "no conflict".
        hits = [
            q
            for q in found.get(rows[i]["Name"], [])[:3]
            if q in items and items[q]["hqs"] and rows[i]["country"] in items[q]["countries"]
        ]
        if hits:
            match[i] = (hits[0], "search")

    # ---- HQ -> city ---------------------------------------------------------------
    def hq_for(q: str, country: str) -> tuple[str, dict]:
        hqs = items[q]["hqs"]
        # Prefer an HQ in the company's listed country when Wikidata has several.
        for key, h in sorted(hqs.items()):
            if h["country"] == country:
                return key, h
        return sorted(hqs.items())[0]

    chosen = {i: hq_for(match[i][0], rows[i]["country"]) for i in match}

    city_classes = set(
        cached(RAW / "wd_city_classes.json", args.refresh,
               lambda: [qid(r["c"]["value"]) for r in sparql(CITY_CLASSES_QUERY)])
    )
    nodes_path = RAW / "wd_nodes.json"
    nodes: dict[str, dict] = {}  # qid -> {name, types, ll, pop, parents, cc}; incremental cache
    if nodes_path.exists() and not args.refresh:
        nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
    frontier = {key for key, _ in chosen.values()}
    for depth in range(7):
        todo = sorted(frontier - set(nodes))
        if todo:
            for r in batched_sparql(NODE_QUERY, todo, 150, f"places level {depth}"):
                n = nodes.setdefault(qid(r["a"]["value"]), {"name": "", "types": [], "ll": None, "pop": 0, "parents": [], "cc": []})
                n["name"] = n["name"] or r.get("aLabel", {}).get("value", "")
                if "type" in r and qid(r["type"]["value"]) not in n["types"]:
                    n["types"].append(qid(r["type"]["value"]))
                if "coord" in r and not n["ll"]:
                    n["ll"] = parse_point(r["coord"]["value"])
                if "pop" in r:
                    n["pop"] = max(n["pop"], float(r["pop"]["value"] or 0))
                if "parent" in r and qid(r["parent"]["value"]) not in n["parents"]:
                    n["parents"].append(qid(r["parent"]["value"]))
                cc = country_of(r, "cc") if "cc" in r else ""
                if cc and cc not in n["cc"]:
                    n["cc"].append(cc)
            for q in todo:
                nodes.setdefault(q, {"name": "", "types": [], "ll": None, "pop": 0, "parents": [], "cc": []})
            nodes_path.write_text(json.dumps(nodes, ensure_ascii=False), encoding="utf-8")
        frontier = {p for q in frontier for p in nodes.get(q, {}).get("parents", [])}
        if not frontier:
            break

    def chain(q: str, depth: int = 7) -> list[str]:
        seen, out, level = set(), [], [q]
        for _ in range(depth):
            nxt = []
            for a in level:
                if a in seen or a not in nodes:
                    continue
                seen.add(a)
                out.append(a)
                nxt += nodes[a]["parents"]
            level = nxt
        return out

    def city_for(hq_key: str, h: dict, country: str) -> tuple[str, str, str, tuple[float, float]]:
        """(place key, name, country, (lat, lon)) - the most populous city up the chain."""
        cands = [a for a in chain(hq_key) if nodes[a]["ll"] and set(nodes[a]["types"]) & city_classes]
        if cands:
            best = max(cands, key=lambda a: nodes[a]["pop"])
            n = nodes[best]
            ccs = n["cc"] or [h["country"]]
            cc = country if country in ccs or filed_under_china(country, ccs) else (ccs[0] or country)
            return best, n["name"] or h["name"], cc, tuple(n["ll"])
        cc = country if filed_under_china(country, [h["country"]]) else h["country"] or country
        return hq_key, h["name"], cc, h["ll"]

    # ---- places & records -----------------------------------------------------------
    places: list[dict] = []
    place_idx: dict[str, int] = {}
    stats = {"ticker": 0, "name": 0, "search": 0, "override": 0, "country": 0}
    sums: dict[str, list[float]] = {}  # per-country mean of known HQs, for the unplaced

    def add_place(key: str, name: str, country: str, ll, approx: bool = False) -> int:
        if key not in place_idx and not approx:
            # Same city reached another way (an override, a second Wikidata item)?
            for k, i in place_idx.items():
                p = places[i]
                if not p.get("approx") and p["c"] == country and abs(p["lat"] - ll[0]) < 0.25 and abs(p["lon"] - ll[1]) < 0.25 and p["n"] == name:
                    place_idx[key] = i
                    break
        if key not in place_idx:
            place_idx[key] = len(places)
            row = {"n": name, "c": country, "lat": round(ll[0], 4), "lon": round(ll[1], 4)}
            if approx:
                row["approx"] = 1
            places.append(row)
        return place_idx[key]

    companies = []
    pending: list[int] = []
    for i, r in enumerate(rows):
        rec = {
            "r": int(r["Rank"]),
            "n": r["Name"],
            "t": r["Symbol"],
            "rev": round(int(r["revenue_ttm"]) / 1e6),  # USD millions
            "c": r["country"],
        }
        q = match.get(i, (None, None))[0]
        if q and items[q].get("wiki"):
            rec["w"] = items[q]["wiki"]
        if r["Name"] in OVERRIDES:
            city, cc, lat, lon = OVERRIDES[r["Name"]]
            rec["p"] = add_place(f"override:{city}", city, cc, (lat, lon))
            stats["override"] += 1
        elif q:
            hq_key, h = chosen[i]
            key, name, cc, ll = city_for(hq_key, h, r["country"])
            # Wikidata sometimes gives the country itself as the HQ: that is a guess, flag it.
            is_country = name in (cc, r["country"]) and r["country"] not in CITY_STATES
            rec["p"] = add_place(f"country:{cc}" if is_country else key, name, cc, ll, approx=is_country)
            stats[match[i][1]] += 1
            s = sums.setdefault(r["country"], [0.0, 0.0, 0])
            s[0] += ll[0]
            s[1] += ll[1]
            s[2] += 1
        else:
            pending.append(i)
        companies.append(rec)

    for i in pending:
        rec = companies[i]
        if rec["c"] in CITY_STATES:
            # A city-state's HQ is the city itself: reuse its known place, not a guess.
            known = [c["p"] for c in companies if c.get("p") is not None and rec["c"] in (places[c["p"]]["c"], places[c["p"]]["n"])]
            if known:
                rec["p"] = max(set(known), key=known.count)
                stats["country"] += 1
                continue
        s = sums.get(rec["c"])
        if not s:
            rec["p"] = None
            continue
        # Country-level guess at the mean of that country's known HQs; flagged.
        rec["p"] = add_place(f"country:{rec['c']}", rec["c"], rec["c"], (s[0] / s[2], s[1] / s[2]), approx=True)
        stats["country"] += 1

    # ---- Wikipedia fallback for whatever is still unplaced or country-level ----------
    country_names = set(norm_country(v) for v in clabels.values()) | set(clabels.values()) | {r["country"] for r in rows} | {
        "U.S.", "US", "USA", "United States", "People's Republic of China", "PRC", "UK", "England", "Scotland"}
    wiki_path = RAW / "wiki_hq.json"
    wiki: dict[str, dict] = json.loads(wiki_path.read_text(encoding="utf-8")) if wiki_path.exists() and not args.refresh else {}
    weak = [c for c in companies if c["p"] is None or places[c["p"]].get("approx")]
    print(f"Wikipedia: {len(weak)} companies without an exact city ...")
    for c in weak:
        if c["n"] not in wiki or not wiki[c["n"]].get("cands"):
            try:
                wiki[c["n"]] = wikipedia_hq(c["n"], c.get("w"), c["c"], country_names)
            except Exception as e:  # noqa: BLE001
                wiki[c["n"]] = {"error": str(e)}
            wiki_path.write_text(json.dumps(wiki, ensure_ascii=False, indent=1), encoding="utf-8")
        res = wiki[c["n"]]
        if not res.get("cands"):
            # City written as plain text ("New York"): use a city already on the map.
            plain = (res.get("plain") or "").lower()
            same = [i for i, p in enumerate(places) if not p.get("approx") and p["c"] == c["c"]
                    and plain and (p["n"].lower() == plain or p["n"].lower().startswith(plain + " "))]
            if same:
                c["p"] = same[0]
                c.setdefault("w", f"https://en.wikipedia.org/wiki/{urllib.parse.quote(res['title'].replace(' ', '_'))}")
                stats["wikipedia"] = stats.get("wikipedia", 0) + 1
            continue
        best = res["cands"][0]
        ll = (best["lat"], best["lon"])
        cc = INFOBOX_COUNTRY.get(res.get("country") or "", norm_country(res.get("country") or "")) or c["c"]
        if cc not in country_names:
            cc = c["c"]
        # Snap to a city already on the map: anything within 8 km, or a hub
        # (3+ companies) within 30 km - so Nakano-ku joins Tokyo, Summit stays Summit.
        load = {}
        for x in companies:
            if x.get("p") is not None:
                load[x["p"]] = load.get(x["p"], 0) + 1
        near = [(km(ll, (p["lat"], p["lon"])), i) for i, p in enumerate(places) if not p.get("approx")]
        near = [x for x in near if x[0] < 8 or (x[0] < 30 and load.get(x[1], 0) >= 3)]
        if near:
            c["p"] = min(near)[1]
        else:
            name = re.sub(r",.*$|\s*\(.*\)$", "", best["text"] or best["title"]).strip()
            c["p"] = add_place(f"wp:{best['title']}", name, cc, ll)
        c.setdefault("w", f"https://en.wikipedia.org/wiki/{urllib.parse.quote(res['title'].replace(' ', '_'))}")
        stats["wikipedia"] = stats.get("wikipedia", 0) + 1

    # Wikidata files Hong Kong/Macau under China; show them under their own name.
    for pl in places:
        if pl["n"] in ("Hong Kong", "Macau") and not pl.get("approx"):
            pl["c"] = pl["n"]

    # SPARQL sometimes returns no English label for a city; ask the entity API.
    unnamed = [k for k, i in place_idx.items() if not places[i]["n"] and k.startswith("Q")]
    if unnamed:
        names_path = RAW / "wd_labels.json"
        labels: dict[str, str] = json.loads(names_path.read_text(encoding="utf-8")) if names_path.exists() else {}
        todo = [k for k in unnamed if k not in labels]
        for n in range(0, len(todo), 50):
            params = urllib.parse.urlencode({"action": "wbgetentities", "ids": "|".join(todo[n : n + 50]),
                                             "props": "labels", "languages": "en|mul", "format": "json"})
            req = urllib.request.Request(f"{API_URL}?{params}", headers={"User-Agent": USER_AGENT})
            for k, e in http_json(req, 60).get("entities", {}).items():
                labels[k] = (e.get("labels", {}).get("en") or e.get("labels", {}).get("mul") or {}).get("value", "")
            time.sleep(1)
        names_path.write_text(json.dumps(labels, ensure_ascii=False), encoding="utf-8")
        for k in unnamed:
            places[place_idx[k]]["n"] = labels.get(k) or places[place_idx[k]]["c"]

    stats["country"] = sum(1 for c in companies if c["p"] is not None and places[c["p"]].get("approx"))

    out = {
        "source": "companiesmarketcap.com (revenue, trailing twelve months, USD); headquarters from Wikidata",
        "generated": time.strftime("%Y-%m-%d"),
        "places": places,
        "companies": companies,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(companies)} companies, {len(places)} places")
    print("Placed by:", stats, "| no location:", sum(1 for c in companies if c["p"] is None))


if __name__ == "__main__":
    main()
