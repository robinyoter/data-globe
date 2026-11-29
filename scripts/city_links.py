"""City cells of Wikipedia tables ("[[Dubai]]", "[[Saint-Bonnet-le-Froid]]") -> a city point.

The first linked place with coordinates is taken (country links skipped), then rolled up to
its city through Wikidata (a district link becomes its city). Answers are cached.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from geo_common import WD_API, Cities, linked_places, plain_text, wp


def split_top(s: str, sep: str) -> list[str]:
    """Split on `sep` outside [[...]] and {{...}}."""
    out, depth, cur, i = [], 0, [], 0
    while i < len(s):
        two = s[i:i + 2]
        if two in ("[[", "{{"):
            depth += 1
            cur.append(two)
            i += 2
            continue
        if two in ("]]", "}}"):
            depth = max(0, depth - 1)
            cur.append(two)
            i += 2
            continue
        if depth == 0 and s.startswith(sep, i):
            out.append("".join(cur))
            cur = []
            i += len(sep)
            continue
        cur.append(s[i])
        i += 1
    out.append("".join(cur))
    return out


def parse_wikitable(table: str) -> list[list[str]]:
    """Rows of a wikitable as lists of cell wikitext, with rowspan cells repeated downwards."""
    rows: list[list[str]] = []
    pending: dict[int, list] = {}  # column -> [rows left, content]
    for chunk in table.split("\n|-")[1:]:
        raw: list[str] = []
        for line in chunk.split("\n")[1:]:
            if line.startswith(("|}", "|+")):
                continue
            if line.startswith("|"):
                raw += split_top(line[1:], "||")
            elif line.startswith("!"):
                raw += split_top(line[1:], "!!")
            elif raw:
                raw[-1] += "\n" + line
        cells = []
        for c in raw:
            parts = split_top(c, "|")
            if len(parts) > 1 and re.match(r"\s*[\w-]+\s*=", parts[0]) and "[[" not in parts[0]:
                attrs, content = parts[0], "|".join(parts[1:])
            else:
                attrs, content = "", c
            rs = re.search(r"rowspan\s*=\s*\"?(\d+)", attrs)
            cells.append((int(rs.group(1)) if rs else 1, content.strip()))
        row: list[str] = []
        col = 0
        queue = list(cells)
        while queue or any(k >= col for k in pending):
            if col in pending:
                left, content = pending[col]
                row.append(content)
                if left <= 1:
                    del pending[col]
                else:
                    pending[col][0] = left - 1
            elif queue:
                span, content = queue.pop(0)
                row.append(content)
                if span > 1:
                    pending[col] = [span - 1, content]
            else:
                row.append("")
            col += 1
        rows.append(row)
    return rows

COUNTRY_WORDS = {
    "United States", "U.S.", "US", "USA", "United Kingdom", "UK", "England", "Scotland", "France", "Monaco",
    "Germany", "Italy", "Spain", "Portugal", "Belgium", "Netherlands", "Switzerland", "Austria", "Denmark",
    "Sweden", "Norway", "Finland", "Slovenia", "Japan", "China", "Hong Kong", "Macau", "Taiwan", "South Korea",
    "Singapore", "Thailand", "Malaysia", "Indonesia", "Vietnam", "Philippines", "India", "United Arab Emirates",
    "Saudi Arabia", "Qatar", "Kuwait", "Bahrain", "Russia", "Turkey", "Egypt", "Brazil", "Mexico", "Canada",
    "Australia", "Argentina", "Chile", "South Africa",
}


# A roll-up that lands on a canton or district rather than a bigger city: keep the town.
OVERSHOOT = re.compile(r"^Canton of |\b(District|Municipality|County|Prefecture)$")


class CityLinks:
    def __init__(self, raw: Path, refresh: bool):
        self.path = raw / "city_links.json"
        self.cache: dict[str, list] = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() and not refresh else {}
        self.cities = Cities(raw, refresh)

    def save(self) -> None:
        self.path.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")

    def city(self, cell: str, country: str = "") -> dict | None:
        """{'key', 'name', 'country', 'll'} for the cell's first linked place, or None."""
        if cell not in self.cache:
            cands = linked_places(cell, COUNTRY_WORDS | {country})
            town = plain_text(cell).split(",")[0].strip()
            if not cands and town and not town.isdigit():
                # Tables link a city only on its first row: look the plain name up. (No skip list:
                # the cell is a city even when it is also a country - Hong Kong, Singapore.)
                cands = linked_places(f"[[{town}]]", set())
            if not cands and town and not town.isdigit():
                # A town whose article has no coordinates (they live on Wikidata) or no article.
                cands = self._wikidata(cell, town)
            self.cache[cell] = cands
            self.save()
        cands = self.cache[cell]
        if not cands:
            return None
        c = cands[0]
        got = None
        if c.get("qid"):
            self.cities.load({c["qid"]})
            got = self.cities.city(c["qid"])
            if got and "Q23306" in self.cities.chain(c["qid"]):  # anywhere in Greater London is London
                return {"key": "london", "name": "London", "country": "United Kingdom", "ll": [51.5072, -0.1276]}
            # Keep the linked place itself unless it is a district or ward inside a real city.
            if got and got["is_city"] and got["key"] != c["qid"] and not OVERSHOOT.search(got["name"]):
                return {"key": got["key"], "name": got["name"], "country": got["country"], "ll": got["ll"]}
        ll = c["ll"] or self.cities.nodes.get(c.get("qid") or "", {}).get("ll")
        if not ll:
            return None
        name = plain_text(f"[[{c['title']}|{c['text']}]]").split(",")[0].strip()
        return {"key": c.get("qid") or c["title"], "name": name,
                "country": (got or {}).get("country") or country, "ll": ll}

    @staticmethod
    def _wikidata(cell: str, town: str) -> list[dict]:
        """The cell's article -> its Wikidata item; else a Wikidata search for the town name."""
        link = re.search(r"\[\[([^\]|#]+)", cell)
        title = link.group(1).strip() if link else town
        res = wp({"action": "query", "titles": title, "redirects": 1, "prop": "pageprops",
                  "ppprop": "wikibase_item"}).get("query", {})
        for pg in res.get("pages", []):
            q = pg.get("pageprops", {}).get("wikibase_item")
            if q:
                return [{"title": pg["title"], "text": town, "ll": None, "qid": q}]
        hits = wp({"action": "wbsearchentities", "search": town, "language": "en", "type": "item", "limit": 1},
                  WD_API).get("search", [])
        return [{"title": town, "text": town, "ll": None, "qid": hits[0]["id"]}] if hits else []
