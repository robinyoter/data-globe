"""Build public/data/unesco.json: UNESCO World Heritage cultural (and mixed) sites.

List:   the official World Heritage List, whc.unesco.org/en/list/xml/ - name, category
        (Cultural / Mixed / Natural), year inscribed, region, states, "in danger", and one
        or more points (serial sites list every component). Natural sites are left out.
Places: the site's own coordinates; a serial site is shown at its most central component.

Usage (from the project root):
    python -I scripts/build_unesco.py            # uses the cached list in data-raw/unesco/
    python -I scripts/build_unesco.py --refresh  # re-download
"""

from __future__ import annotations

import argparse
import collections
import html
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "unesco"
OUT = ROOT / "public" / "data" / "unesco.json"
URL = "https://whc.unesco.org/en/list/xml/"
USER_AGENT = "geo-globe-prototype/0.1 (data visualization prototype)"

# UNESCO's official state names -> the short names used on the other layers.
SHORT = {
    "United Kingdom of Great Britain and Northern Ireland": "United Kingdom",
    "United States of America": "United States",
    "Russian Federation": "Russia",
    "Iran (Islamic Republic of)": "Iran",
    "Republic of Korea": "South Korea",
    "Democratic People's Republic of Korea": "North Korea",
    "Türkiye": "Turkey",
    "Viet Nam": "Vietnam",
    "Syrian Arab Republic": "Syria",
    "Lao People's Democratic Republic": "Laos",
    "Bolivia (Plurinational State of)": "Bolivia",
    "Venezuela (Bolivarian Republic of)": "Venezuela",
    "United Republic of Tanzania": "Tanzania",
    "Republic of Moldova": "Moldova",
    "Netherlands (Kingdom of the)": "Netherlands",
    "Holy See": "Vatican City",
    "Micronesia (Federated States of)": "Micronesia",
    "Democratic Republic of the Congo": "DR Congo",
    "Côte d'Ivoire": "Ivory Coast",
    "Libyan Arab Jamahiriya": "Libya",
    "State of Palestine": "Palestine",
    "Czechia": "Czech Republic",
    "Jerusalem (Site proposed by Jordan)": "Jerusalem",
}
# Serial sites the list gives no coordinates for: (lat, lon) of one of their components.
NO_POINTS = {
    # 139 components from Ypres to the Vosges; shown at the Notre-Dame-de-Lorette necropolis
    # and Ring of Remembrance (Ablain-Saint-Nazaire), one of them.
    "Funerary and memory sites of the First World War (Western Front)": (50.4019, 2.7186, "fr"),
    # en.wikipedia article coordinates (the Gironde section of the routes).
    "Routes of Santiago de Compostela in France": (45.1841, -0.7229, "fr"),
}
REGIONS = {
    "Europe and North America": "eur",
    "Asia and the Pacific": "asia",
    "Latin America and the Caribbean": "lat",
    "Africa": "afr",
    "Arab States": "arab",
}


def text(el: ET.Element, tag: str) -> str:
    return (el.findtext(tag) or "").strip()


def plain(s: str) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s)))
    return " ".join(s.split())


def short(s: str, n: int = 260) -> str:
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0]
    end = max(cut.rfind(". "), cut.rfind("; "))
    return (cut[: end + 1] if end > n * 0.5 else cut + "…").strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    src = RAW / "whc.xml"
    if args.refresh or not src.exists():
        req = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT})
        src.write_bytes(urllib.request.urlopen(req, timeout=120).read())
    rows = ET.parse(src).getroot().findall("row")
    print(f"UNESCO list: {len(rows)} sites, {dict(collections.Counter(text(r, 'category') for r in rows))}")

    # iso2 -> state name, learned from the single-state sites.
    iso_name: dict[str, str] = {}
    for r in rows:
        codes, states = text(r, "iso_code").split(","), text(r, "states")
        if len(codes) == 1 and codes[0] and "," not in states:
            iso_name.setdefault(codes[0], SHORT.get(states, states))

    places, sites, skipped = [], [], []
    for r in rows:
        cat = text(r, "category")
        if cat == "Natural":
            continue
        pois = [(float(p.findtext("latitude")), float(p.findtext("longitude")), (p.findtext("iso2") or "").strip())
                for p in r.iter("poi") if p.findtext("latitude") and p.findtext("longitude")]
        if not pois and text(r, "site") in NO_POINTS:
            pois = [NO_POINTS[text(r, "site")]]
        if not pois:
            skipped.append(text(r, "site"))
            continue
        # Most central component: least total distance to the others (in degrees; fine for picking).
        lat, lon, iso = min(pois, key=lambda a: sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for b in pois))
        states = [SHORT.get(s.strip(), s.strip()) for s in re.split(r",(?! )", text(r, "states")) if s.strip()]
        country = iso_name.get(iso) or (states[0] if states else "")
        name = html.unescape(text(r, "site"))
        sites.append({
            "n": name,
            "y": int(text(r, "date_inscribed") or 0) or None,
            "t": "m" if cat == "Mixed" else "c",
            "r": REGIONS.get(text(r, "regions").split(",")[0].strip(), "eur"),
            "dg": 1 if text(r, "danger") == "1" else 0,
            "id": int(text(r, "id_number")),
            "s": states,
            "d": short(plain(text(r, "short_description"))),
            "p": len(places),
        })
        places.append({"n": name, "c": country, "lat": round(lat, 4), "lon": round(lon, 4)})

    OUT.write_text(json.dumps({"source": "UNESCO World Heritage List (whc.unesco.org/en/list/xml)",
                               "generated": time.strftime("%Y-%m-%d"), "places": places, "sites": sites},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(sites)} sites "
          f"({sum(s['t'] == 'c' for s in sites)} cultural, {sum(s['t'] == 'm' for s in sites)} mixed); no coordinates: {skipped}")
    print("countries:", collections.Counter(p["c"] for p in places).most_common(12))
    print("unmapped codes:", sorted({p['c'] for p in places if len(p['c']) <= 3}))


if __name__ == "__main__":
    main()
