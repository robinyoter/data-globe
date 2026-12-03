# Data Globe

An interactive 3D globe of "where in the world" statistics. Each section is one dataset, one point per place: dot size is the number of records there, click a dot for the list.

**Live site:** https://robinyoter.github.io/data-globe/

| Section | What is on the map | Source |
|---|---|---|
| Nobel laureates | birthplaces, 1901–2026 | Nobel Prize API, Wikidata |
| Most famous people | birthplaces of the 1,000 most famous people in history by Pantheon's Historical Popularity Index (MIT, 2025) whose birth city is known, with Known for and Top 100 / 500 / 1,000 filters | Pantheon (pantheon.world), Wikidata |
| Public companies | HQs of the 1,000 largest public companies by trailing 12-month revenue | companiesmarketcap.com, Wikidata, Wikipedia |
| Private companies | HQs of every private non-state company with revenue of $10B or more (161) | Wikipedia list, Forbes America's Largest Private Companies 2025 |
| Best-selling authors | birthplaces of fiction authors with 100M+ copies sold | Wikipedia list, Wikidata |
| Spotify artists | top 500 by all-time streams: birthplace (solo) or where formed (groups) | kworb.net, Wikidata |
| YouTubers | birthplaces of the 380 most-subscribed YouTubers with a known birthplace: people with the occupation YouTuber, so no brand channels or music artists | Wikidata (subscriber counts, birthplaces) |
| Pornhub performers | birthplaces of the 200 most-viewed performers in Pornhub's ranking by video views whose birth city is known (they reach down to #308 of 351 names copied from the site on 2026-12-03, `data-src/ph_most_viewed.tsv`); couples, studios, anonymous channels and anyone known only by country are left out; Women / Men filter | Pornhub (views), Wikidata (birthplaces), IMDb and biographies (a few birthplaces) |
| Unicorn startups | HQs of all 1,444 private startups valued at $1B+ on the CB Insights list | CB Insights |
| Richest universities | campus cities of the top 100 endowments | NACUBO and university reports |
| Universities by h-index | the 1,000 universities with the highest h-index, by city (systems such as the University of California System and schools inside a listed university left out) | OpenAlex |
| Video game companies | HQs of the 50 largest by revenue | Wikipedia list |
| World's best hospitals | the global top 250 of Newsweek's World's Best Hospitals 2026, by city | Newsweek & Statista |
| Billionaires | city of residence of 3,350 of the 3,428 people on the Forbes 2026 list | Forbes |
| Oscar winners | birthplaces of the acting and directing winners, 1929–2026 | Wikipedia, Wikidata |
| Highest-grossing films | birthplaces of the directors of the 1,000 highest-grossing films worldwide | Box Office Mojo, Wikidata |
| Fields Medal & Turing Award | birthplaces of the laureates | Wikipedia, Wikidata |
| Copley Medal | birthplaces of the Royal Society's Copley medallists, 1731–2026 | Wikipedia, Wikidata |
| Pritzker Prize | birthplaces of the Pritzker Architecture Prize laureates, 1979–2026 | Wikipedia, Wikidata |
| Classical composers | birthplaces, Middle Ages to the late Romantic era | Wikipedia, Wikidata |
| Chess grandmasters | birthplaces of every FIDE grandmaster since 1950, plus the world champions | Wikipedia list (FIDE title applications), Wikidata |
| Astronauts | birthplaces of everyone who has crossed 100 km, from Gagarin on, with a timeline of first flights and a Women / Men filter | Wikipedia list of space travelers, Wikidata |
| Most visited cities | the 100 cities with the most international visitors (Euromonitor 2018; dot size is the visitors) | Wikipedia list (Euromonitor, Mastercard) |
| UNESCO World Heritage | the 1,033 cultural and mixed (cultural & natural) sites; natural sites left out | UNESCO World Heritage List |
| Tallest buildings | the 98 completed buildings of 350 m and taller, by city | Wikipedia list (CTBUH data) |
| Most visited art museums | the 100 art museums with the most visitors in 2025 (The Art Newspaper), by city | Wikipedia list (The Art Newspaper) |
| Theme parks | the most-visited amusement and theme parks in 2024 (TEA / AECOM: the world top 25 and each region's top 10–20), by town; dot size is millions of visits | Wikipedia list of amusement park rankings (TEA / AECOM) |
| Metro systems | every metro system in service, by city; dot size is the length in km, the timeline is the year it opened | Wikipedia list of metro systems |
| Largest stadiums | the 500 stadiums with the most seats (40,000+), by city, with a sport filter | Wikipedia list of stadiums by capacity |
| Most valuable teams | Forbes' 50 most valuable sports teams (2025) and 30 most valuable soccer clubs (2026), at the town of their home venue; dot size is team value, with a league filter | Wikipedia lists of Forbes valuations, Wikidata (venues) |
| Three Michelin stars | restaurants holding three stars, by city | Wikipedia list |

Link straight to a section with its hash: `#nobel`, `#famous`, `#companies`, `#private`, `#authors`, `#artists`, `#youtubers`, `#ph`, `#unicorns`, `#universities`, `#hindex`, `#games`, `#hospitals`, `#billionaires`, `#oscars`, `#boxoffice`, `#fields-turing`, `#copley`, `#pritzker`, `#composers`, `#chess`, `#astronauts`, `#visitors`, `#museums`, `#parks`, `#unesco`, `#skyscrapers`, `#metro`, `#stadiums`, `#teams`, `#michelin`.

## Run it

```bash
npm install
npm run dev     # http://localhost:5173
npm run build   # static site in dist/
```

Every push to `main` builds the site and publishes it to GitHub Pages (`.github/workflows/pages.yml`).

## Data

The built datasets are in `public/data/*.json` (a list of places plus records that point at them). Each one is made by a Python script in `scripts/` (standard library only):

```bash
npm run data:nobel          # or: python -I scripts/build_nobel.py --refresh
npm run data:companies
npm run data:private
npm run data:authors
npm run data:artists
npm run data:unicorns
npm run data:universities
npm run data:games
npm run data:billionaires
npm run data:oscars
npm run data:fields-turing
npm run data:composers
npm run data:chess
npm run data:copley
npm run data:boxoffice
npm run data:hospitals
npm run data:hindex
npm run data:visitors
npm run data:youtubers
npm run data:ph
npm run data:pritzker
npm run data:unesco
npm run data:skyscrapers
npm run data:metro
npm run data:stadiums
npm run data:museums
npm run data:michelin
npm run data:famous
npm run data:astronauts
npm run data:parks
npm run data:teams
```

Scripts cache what they download in `data-raw/` (not in the repo; `--refresh` downloads again). Inputs that cannot be downloaded again are in `data-src/`: the companiesmarketcap.com revenue export and the university endowment table.

### How places are found

- **People** — place of birth (Wikidata P19), walked up its "located in" (P131) chain to the city, so Brooklyn becomes New York City and the 11th arrondissement becomes Paris. Anywhere in Greater London is London. Where Wikidata has no birthplace, the English Wikipedia infobox is used.
- **Chess grandmasters** — the birthplace given in the Wikipedia list of grandmasters, mostly taken from the player's FIDE title application. Where it is missing: Wikidata, then the article infobox. Where the list and Wikidata disagree (5% of players) and the row cites no FIDE application, the infobox decides. Regions and countries ("Shandong", "Russia") are never used as a birthplace.
- **Places, not people** — a UNESCO site sits at its own coordinates (a serial site at its most central component); buildings and restaurants at the city their table links, rolled up the same way (`scripts/city_links.py`).
- **Companies** — headquarters (Wikidata P159) rolled up the same way, with the Wikipedia infobox as fallback; for US companies on the Forbes list, the Forbes city.
- **No country centroids.** A record is placed at a real city or not at all. Records with no known place are counted in the panel ("N more without a known birthplace") — mostly medieval composers whose birthplace is unknown. Billionaires for whom Forbes gives no city, or only a region, are left out.
- Points of one country closer than 10 km are merged (Atherton into Palo Alto); cards still show each record's own town.
- Every manual fix lives in its build script with the reason or source next to it (`OVERRIDES`, `PERSON_FIX`, `HQ_FIX`, `ROLLUP_FIX`, …): Wikidata giving a district, a hospital, a colony or a region; namesake towns; a listed company that is no longer private.

## Structure

```
index.html                  page shell
src/main.ts                 map, layer menu, hover and click
src/layers/types.ts         what a layer gives the globe: points, filters, card, timeline
src/layers/*.ts             one module per section
src/map/basemap.ts          "paper atlas" style on OpenFreeMap vector tiles
src/map/overlays.ts         data points, selection, dot sizes
src/ui/*.ts                 panel, timeline, card, star background
scripts/geo_common.py       shared helpers: Wikidata / Wikipedia access, place -> city, merging nearby points
scripts/people_places.py    a person's birthplace: Wikidata, then the infobox; never a country or region
scripts/build_*.py          one data build per section
```

To add a section: write `scripts/build_<name>.py` that outputs `places[]` plus records with place indexes, a `src/layers/<name>.ts` implementing `Layer`, and one line in `LAYERS` in `src/main.ts`.

## Credits

Built with [MapLibre GL](https://maplibre.org/) and [OpenFreeMap](https://openfreemap.org/) tiles (© OpenMapTiles, © OpenStreetMap contributors). Data from the Nobel Prize API, Wikidata, Wikipedia, Wikimedia Commons (portraits), companiesmarketcap.com, Forbes, kworb.net, CB Insights and NACUBO; each section's sources are listed above.
