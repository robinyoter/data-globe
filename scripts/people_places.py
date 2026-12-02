"""Birthplaces of people known by their English Wikipedia article.

Wikidata place of birth (P19), rolled up its "located in" (P131) chain to the city; where Wikidata
has none, the article infobox birth_place. A country or a region (state, province, oblast, county,
district) never counts as a birthplace: such a person is left unplaced.

    bp = Birthplaces(RAW, refresh, person_fix={...})
    bp.load(titles)                 # resolves articles, Wikidata, places, infoboxes (all cached)
    bp.person(title)                # {'title', 'qid', 'name', 'img', 'born', 'died', 'sex', 'wiki'}
    bp.city(title)                  # {'key', 'name', 'country', 'll'} or None
    places = PlaceIndex(); places.add(city) -> index
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from geo_common import Cities, batched, cached, infobox_fields, linked_places, plain_text, qid, sparql, wp

PEOPLE_QUERY = """
SELECT ?item ?bp ?img ?born ?died ?sex WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item wdt:P19 ?bp }}
  OPTIONAL {{ ?item wdt:P18 ?img }}
  OPTIONAL {{ ?item wdt:P569 ?born }}
  OPTIONAL {{ ?item wdt:P570 ?died }}
  OPTIONAL {{ ?item wdt:P21 ?sex }}
}}
"""
# Countries, and the regions under them: states, provinces, oblasts, counties, districts.
REGION_QUERY = """
SELECT DISTINCT ?c WHERE {
  VALUES ?top { wd:Q6256 wd:Q3624078 wd:Q10864048 wd:Q13220204 wd:Q28575 wd:Q34876 }
  ?c wdt:P279* ?top
}
"""
COUNTRY_QUERY = "SELECT DISTINCT ?c WHERE { VALUES ?top { wd:Q6256 wd:Q3624078 } ?c wdt:P279* ?top }"
# Cities that Wikidata files as a region: Philadelphia (a consolidated city-county), Brussels,
# Kaohsiung (a special municipality of Taiwan).
CITY_ANYWAY = {"Q1345", "Q240", "Q181557"}
# Regions by name, for those not under a region class: districts, provinces, Soviet republics, ...
REGION_NAME = re.compile(r"\b(District|Province|Oblast|Region|County|Governorate|Prefecture|Voivodeship|Krai|Okrug|"
                         r"Raion|Rayon|Uyezd|Shire)$|Socialist Republic|^(Czechoslovakia|Soviet Union|Yugoslavia)$",
                         re.I)  # "Raichur district"
# The roll-up overshoots a village or town to its district or municipality: keep the place itself.
# (and a city to its metropolitan area: "Bordeaux Métropole", Makati -> "Metro Manila")
OVERSHOOT = re.compile(r"\b(District|Municipality|Governorate|Raion|Rayon|Urban|Métropole)$|^(Amt|Metropolis of|Canton of|Metro) ",
                       re.I)
# Display names: a municipality or parish named after its town is shown as the town.
NAME_FIX = [(re.compile(r" (Municipality|Parish|Partido)$"), ""), (re.compile(r"^City of "), ""),
            (re.compile(r"^Brussels-Capital Region$"), "Brussels"), (re.compile(r"-shi$"), ""),  # Ōita-shi
            (re.compile(r"^Heroica Puebla de Zaragoza$"), "Puebla")]
GREATER_LONDON = "Q23306"


class Birthplaces:
    def __init__(self, raw: Path, refresh: bool, person_fix: dict | None = None):
        self.raw, self.refresh = raw, refresh
        # article title -> (town, country, lat, lon), or None for "no reliable birthplace"
        self.person_fix = person_fix or {}
        self.pages: dict[str, dict] = {}
        self.info: dict[str, dict] = {}
        self.wiki: dict[str, dict] = {}
        self.cities = Cities(raw, refresh)
        self.regions = set(cached(raw / "region_classes.json", refresh,
                                  lambda: [qid(x["c"]["value"]) for x in sparql(REGION_QUERY)])) - self.cities.city_classes
        self.countries = set(cached(raw / "country_classes.json", refresh,
                                    lambda: [qid(x["c"]["value"]) for x in sparql(COUNTRY_QUERY)])) - self.cities.city_classes

    # ---- loading ----------------------------------------------------------------------------
    def load(self, titles: list[str], items: dict[str, tuple[str, str, str | None]] | None = None) -> None:
        """titles: English Wikipedia articles, looked up by title. items: people whose Wikidata item is
        already known, key -> (name, item, English article or None) - a name may redirect to a duo's
        article (Anthony Russo -> Russo brothers), so the item, not the title, decides."""
        self._resolve(titles)
        for key, (name, q, title) in (items or {}).items():
            self.pages[key] = {"title": title or name, "qid": q, "no_article": not title}
        keys = set(titles) | set(items or {})
        qids = sorted({p["qid"] for k, p in self.pages.items() if k in keys and p["qid"]})
        path = self.raw / "wd_people.json"
        rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() and not self.refresh else []
        have = {qid(x["item"]["value"]) for x in rows}
        todo = [q for q in qids if q not in have]
        if todo:  # only the people not asked about before
            rows += batched(PEOPLE_QUERY, todo, 100, "people")
            path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        for x in rows:
            it = self.info.setdefault(qid(x["item"]["value"]), {"bp": None, "img": None, "born": None, "died": None, "sex": None})
            if "bp" in x and not it["bp"]:
                it["bp"] = qid(x["bp"]["value"])
            if "img" in x and not it["img"]:
                it["img"] = x["img"]["value"].replace("http://", "https://", 1) + "?width=160"
            for k in ("born", "died"):
                y = re.match(r"-?\d+", x.get(k, {}).get("value", "").lstrip("+"))
                if y and it[k] is None:
                    it[k] = int(y.group())
            if "sex" in x and not it["sex"]:
                it["sex"] = {"Q6581072": "f", "Q6581097": "m"}.get(qid(x["sex"]["value"]))
        self.cities.load({it["bp"] for it in self.info.values() if it["bp"]})

        path = self.raw / "wiki_places.json"
        self.wiki = json.loads(path.read_text(encoding="utf-8")) if path.exists() and not self.refresh else {}
        need = [t for t in sorted(keys) if self.pages.get(t, {}).get("qid") and not self.pages[t].get("no_article")
                and not self._from_wikidata(t)]
        print(f"Wikipedia infobox for {len(need)} people without a Wikidata birthplace ...")
        for t in need:
            if t in self.wiki:
                continue
            pg = wp({"action": "parse", "page": self.pages[t]["title"], "prop": "wikitext", "section": 0, "redirects": 1})
            raw = infobox_fields(pg.get("parse", {}).get("wikitext", "")).get("birth_place", "")
            cands = linked_places(raw, set()) if raw else []
            town = plain_text(raw).split(",")[0].strip()
            if not cands and town:  # an unlinked infobox ("New Orleans, LA"): look the town's name up
                cands = linked_places(f"[[{town}]]", set())
            self.wiki[t] = {"raw": raw[:200], "cands": cands}
            path.write_text(json.dumps(self.wiki, ensure_ascii=False, indent=1), encoding="utf-8")
            time.sleep(0.2)
        self.cities.load({c["qid"] for t in need for c in self.wiki.get(t, {}).get("cands", []) if c.get("qid")})

    def _resolve(self, titles: list[str]) -> None:
        path = self.raw / "pages.json"
        self.pages = json.loads(path.read_text(encoding="utf-8")) if path.exists() and not self.refresh else {}
        todo = sorted(set(titles) - set(self.pages))
        for n in range(0, len(todo), 50):
            batch = todo[n: n + 50]
            res = wp({"action": "query", "titles": "|".join(batch), "redirects": 1, "prop": "pageprops",
                      "ppprop": "wikibase_item|disambiguation"}).get("query", {})
            nrm = {x["from"]: x["to"] for x in res.get("normalized", [])}
            red = {x["from"]: x["to"] for x in res.get("redirects", [])}
            pages = {p["title"]: p for p in res.get("pages", [])}
            for t in batch:
                t2 = red.get(nrm.get(t, t), nrm.get(t, t))
                pp = pages.get(t2, {}).get("pageprops", {})
                ok = not pages.get(t2, {}).get("missing") and "disambiguation" not in pp
                self.pages[t] = {"title": t2, "qid": pp.get("wikibase_item") if ok else None}
            path.write_text(json.dumps(self.pages, ensure_ascii=False), encoding="utf-8")
        bad = sorted(t for t in titles if not self.pages[t]["qid"])
        if bad:
            print("No article / disambiguation page:", bad)

    # ---- answers -------------------------------------------------------------------------------
    def person(self, title: str) -> dict:
        p = self.pages.get(title, {"title": title, "qid": None})
        it = self.info.get(p["qid"] or "", {})
        return {"title": p["title"], "qid": p["qid"], "name": re.sub(r"\s*\(.*\)$", "", p["title"]),
                "img": it.get("img"), "born": it.get("born"), "died": it.get("died"), "sex": it.get("sex"),
                "wiki": ("https://en.wikipedia.org/wiki/" + p["title"].replace(" ", "_"))
                if p["qid"] and not p.get("no_article") else None}

    def city(self, title: str) -> dict | None:
        if title in self.person_fix:
            fix = self.person_fix[title]
            return fix and {"key": f"fix:{fix[0]}", "name": fix[0], "country": fix[1], "ll": [fix[2], fix[3]],
                            "how": "fix"}
        got = self._from_wikidata(title)
        if got:
            return {**got, "how": "wikidata"}
        for c in self.wiki.get(title, {}).get("cands", []):
            got = self.settle(c.get("qid"))
            if got:
                return {**got, "how": "infobox"}
        return None

    def birthplace_text(self, title: str) -> str:
        """What the infobox says, for the 'not located' report."""
        return self.wiki.get(title, {}).get("raw", "")[:80]

    def _from_wikidata(self, title: str) -> dict | None:
        p = self.pages.get(title, {})
        return self.settle(self.info.get(p.get("qid") or "", {}).get("bp"))

    def _is_region(self, q: str) -> bool:
        if q in CITY_ANYWAY:
            return False
        nd = self.cities.nodes.get(q, {})
        types = set(nd.get("types", []))
        # a region with 300,000+ people (a Russian "town of oblast significance" is a small one)
        return bool(types & self.countries) or bool(types & self.regions and nd.get("pop", 0) >= 300_000)

    def settle(self, start: str | None) -> dict | None:
        """A place item -> its city, or None when it is a country or a region."""
        c = self.cities
        if not start or start not in c.nodes:
            return None
        got = c.city(start)
        if not got:
            return None
        if GREATER_LONDON in c.chain(start):  # anywhere in Greater London is London
            return {"key": "london", "name": "London", "country": "United Kingdom", "ll": [51.5072, -0.1276]}
        nd = c.nodes[start]
        own = {"key": start, "name": nd["name"], "country": got["country"], "ll": nd["ll"]}
        if got["is_city"]:
            if OVERSHOOT.search(got["name"]) or REGION_NAME.search(got["name"]):
                return None if REGION_NAME.search(nd["name"]) or not nd["ll"] else own
            return {k: got[k] for k in ("key", "name", "country", "ll")}
        if self._is_region(start) or (REGION_NAME.search(nd["name"]) and start not in CITY_ANYWAY):
            return None  # "Russia", "California", "Hertfordshire", "Ararat Province"
        if self._is_region(got["key"]) or OVERSHOOT.search(got["name"]) or REGION_NAME.search(got["name"]):
            return own if nd["ll"] else None  # a village rolled up to its district
        return {k: got[k] for k in ("key", "name", "country", "ll")}


class PlaceIndex:
    """The output's places[]: one entry per city key."""

    def __init__(self):
        self.places: list[dict] = []
        self.idx: dict[str, int] = {}

    def add(self, city: dict) -> int:
        if city["key"] not in self.idx:
            self.idx[city["key"]] = len(self.places)
            n = re.sub(r",.*$", "", city["name"])
            for pat, rep in NAME_FIX:
                n = pat.sub(rep, n)
            self.places.append({"n": n, "c": city["country"], "lat": round(city["ll"][0], 4), "lon": round(city["ll"][1], 4)})
        return self.idx[city["key"]]


SORTNAME = re.compile(r"\{\{\s*sortname\s*\|([^|}]*)\|([^|}]*)(?:\|([^|}]*))?[^}]*\}\}", re.I)
PERSON_LINK = re.compile(r"\[\[(?!(?:File|Image):)([^\]|#]+)(?:\|([^\]]*))?\]\]")


def people_in_cell(cell: str) -> list[tuple[str, str]]:
    """[(article title, shown name)] for {{sortname|First|Last|Link}} templates and plain links."""
    out = []
    for m in SORTNAME.finditer(cell):
        name = f"{m.group(1).strip()} {m.group(2).strip()}".strip()
        third = (m.group(3) or "").strip()
        title = f"{name} ({third[4:]})" if third.startswith("dab=") else (third or name)
        out.append((title, name))
    for m in PERSON_LINK.finditer(SORTNAME.sub("", cell)):
        out.append((m.group(1).strip(), (m.group(2) or m.group(1)).strip()))
    return out
