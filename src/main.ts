import 'maplibre-gl/dist/maplibre-gl.css';
import './style.css';

import { Map as MlMap, AttributionControl, NavigationControl, setWorkerUrl } from 'maplibre-gl';
import type { MapLayerMouseEvent } from 'maplibre-gl';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';

import { basemapStyle } from './map/basemap';
import { addOverlays, radiusAt, renderOverlays, renderSelection } from './map/overlays';
import { createNobelLayer } from './layers/nobel';
import { createCompaniesLayer } from './layers/companies';
import { createAuthorsLayer } from './layers/authors';
import { createArtistsLayer } from './layers/artists';
import { createUnicornsLayer } from './layers/unicorns';
import { createUniversitiesLayer } from './layers/universities';
import { createGamesLayer } from './layers/games';
import { createBillionairesLayer } from './layers/billionaires';
import { createOscarsLayer } from './layers/oscars';
import { createFieldsTuringLayer } from './layers/fieldsTuring';
import { createPrivateLayer } from './layers/private';
import { createComposersLayer } from './layers/composers';
import { createChessLayer } from './layers/chess';
import { createPritzkerLayer } from './layers/pritzker';
import { createCopleyLayer } from './layers/copley';
import { createBoxOfficeLayer } from './layers/boxoffice';
import { createHospitalsLayer } from './layers/hospitals';
import { createHIndexLayer } from './layers/hindex';
import { createVisitorsLayer } from './layers/visitors';
import { createMetroLayer } from './layers/metro';
import { createStadiumsLayer } from './layers/stadiums';
import { createMuseumsLayer } from './layers/museums';
import { createYouTubersLayer } from './layers/youtubers';
import { createPhLayer } from './layers/ph';
import { createUnescoLayer } from './layers/unesco';
import { createSkyscrapersLayer } from './layers/skyscrapers';
import { createMichelinLayer } from './layers/michelin';
import { createFamousLayer } from './layers/famous';
import { createAstronautsLayer } from './layers/astronauts';
import { createParksLayer } from './layers/parks';
import { createTeamsLayer } from './layers/teams';
import { plural, type Layer, type LayerView } from './layers/types';
import { createPanel } from './ui/panel';
import { createTimeline } from './ui/timeline';
import { createCard } from './ui/card';
import { drawStars } from './ui/stars';
import { $, esc, fmt } from './ui/dom';

setWorkerUrl(workerUrl);

/** Available layers; each loads its own data the first time it is shown. */
const LAYERS: { id: string; tab: string; color: string; create: () => Promise<Layer> }[] = [
  { id: 'nobel', tab: 'Nobel laureates', color: '#d95926', create: createNobelLayer },
  { id: 'famous', tab: 'Most famous people', color: '#9a80e0', create: createFamousLayer },
  { id: 'companies', tab: 'Public companies', color: '#3987e5', create: createCompaniesLayer },
  { id: 'private', tab: 'Private companies', color: '#b8743f', create: createPrivateLayer },
  { id: 'authors', tab: 'Best-selling authors', color: '#199e70', create: createAuthorsLayer },
  { id: 'artists', tab: 'Spotify artists', color: '#9085e9', create: createArtistsLayer },
  { id: 'youtubers', tab: 'YouTubers', color: '#e0524c', create: createYouTubersLayer },
  { id: 'ph', tab: 'Pornhub performers', color: '#d67308', create: createPhLayer },
  { id: 'unicorns', tab: 'Unicorn startups', color: '#d55181', create: createUnicornsLayer },
  { id: 'universities', tab: 'Richest universities', color: '#c98500', create: createUniversitiesLayer },
  { id: 'hindex', tab: 'Universities by h-index', color: '#b07cc6', create: createHIndexLayer },
  { id: 'games', tab: 'Video game companies', color: '#e66767', create: createGamesLayer },
  { id: 'hospitals', tab: "World's best hospitals", color: '#2a99c4', create: createHospitalsLayer },
  { id: 'billionaires', tab: 'Billionaires', color: '#1fa3b5', create: createBillionairesLayer },
  { id: 'oscars', tab: 'Oscar winners', color: '#c565b8', create: createOscarsLayer },
  { id: 'boxoffice', tab: 'Highest-grossing films', color: '#d9535b', create: createBoxOfficeLayer },
  { id: 'fields-turing', tab: 'Fields Medal & Turing Award', color: '#7c9a1c', create: createFieldsTuringLayer },
  { id: 'copley', tab: 'Copley Medal', color: '#ad8c24', create: createCopleyLayer },
  { id: 'pritzker', tab: 'Pritzker Prize', color: '#d46f2e', create: createPritzkerLayer },
  { id: 'composers', tab: 'Classical composers', color: '#5a86cc', create: createComposersLayer },
  { id: 'chess', tab: 'Chess grandmasters', color: '#9a63d1', create: createChessLayer },
  { id: 'astronauts', tab: 'Astronauts', color: '#5b93d6', create: createAstronautsLayer },
  { id: 'visitors', tab: 'Most visited cities', color: '#d6662a', create: createVisitorsLayer },
  { id: 'museums', tab: 'Most visited art museums', color: '#c7729f', create: createMuseumsLayer },
  { id: 'parks', tab: 'Theme parks', color: '#d85f97', create: createParksLayer },
  { id: 'unesco', tab: 'UNESCO World Heritage', color: '#14a089', create: createUnescoLayer },
  { id: 'skyscrapers', tab: 'Tallest buildings', color: '#7083dc', create: createSkyscrapersLayer },
  { id: 'metro', tab: 'Metro systems', color: '#4fa85a', create: createMetroLayer },
  { id: 'stadiums', tab: 'Largest stadiums', color: '#00a8a9', create: createStadiumsLayer },
  { id: 'teams', tab: 'Most valuable teams', color: '#43a56b', create: createTeamsLayer },
  { id: 'michelin', tab: 'Three Michelin stars', color: '#d9506a', create: createMichelinLayer },
];

const stars = $<HTMLCanvasElement>('stars');
drawStars(stars);
window.addEventListener('resize', () => drawStars(stars));

const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const narrow = window.matchMedia('(max-width: 720px)').matches;

const map = new MlMap({
  container: 'map',
  style: basemapStyle(),
  center: [18, 32],
  zoom: narrow ? 0.85 : 1.55,
  minZoom: 0.4,
  maxZoom: 9,
  attributionControl: false,
  renderWorldCopies: false,
});
// Center the globe in the space the side panel leaves free.
if (!narrow) map.setPadding({ left: 340, right: 0, top: 0, bottom: 90 });
if (import.meta.env.DEV) (window as unknown as { __map: MlMap }).__map = map;
map.addControl(
  new AttributionControl({ compact: true, customAttribution: 'Data: Nobel Prize API, UNESCO, CTBUH, companiesmarketcap.com, Forbes, kworb.net, CB Insights, NACUBO, Box Office Mojo, Newsweek & Statista, OpenAlex, Euromonitor, Mastercard, The Art Newspaper, TEA/AECOM, Pantheon (MIT), Pornhub, Wikipedia, Wikidata, Wikimedia Commons' }),
  'bottom-left',
);
map.addControl(new NavigationControl({ showCompass: false }), 'bottom-right');

// Slow spin until the first interaction.
let spinning = !reducedMotion;
const stopSpin = () => (spinning = false);
for (const ev of ['mousedown', 'touchstart', 'wheel', 'dragstart'] as const) map.on(ev, stopSpin);
function spin() {
  if (!spinning) return;
  const c = map.getCenter();
  map.jumpTo({ center: [c.lng - 0.035, c.lat] });
  requestAnimationFrame(spin);
}

// --- layers & state --------------------------------------------------------------

const loaded = new Map<string, Promise<Layer>>();
const getLayer = (id: string) => {
  const def = LAYERS.find((l) => l.id === id) ?? LAYERS[0];
  if (!loaded.has(def.id)) loaded.set(def.id, def.create());
  return loaded.get(def.id)!;
};

const initialId = LAYERS.some((l) => l.id === location.hash.slice(1)) ? location.hash.slice(1) : LAYERS[0].id;
const [first] = await Promise.all([getLayer(initialId), new Promise((r) => map.once('load', r))]);

let layer: Layer = first;
let view: LayerView = layer.view();
let place: number | null = null;

addOverlays(map);
const panel = createPanel(LAYERS, (id) => void showLayer(id));
const card = createCard(() => select(null));
const timelineEl = $('timeline');
const timeline = createTimeline(); // shared; each layer with years re-configures it

let frame = 0;
/** Recompute after a filter change; batched with setTimeout so it also runs in background tabs. */
function refresh() {
  if (frame) return;
  frame = window.setTimeout(() => {
    frame = 0;
    view = layer.view();
    renderOverlays(map, view, layer.color, layer.sizeScale);
    panel.renderStats(layer, view);
    if (layer.timeline) {
      const [from, to] = layer.timeline.range();
      timeline.render(from, to, layer.timeline.bins());
    }
    if (place !== null && !view.counts.has(place)) place = null;
    renderSelection(map, place);
    card.render(layer, place);
  }, 0);
}

function select(idx: number | null) {
  place = idx;
  renderSelection(map, place);
  card.render(layer, place);
}

function mountLayer(next: Layer) {
  layer = next;
  place = null;
  timeline.stop();
  history.replaceState(null, '', `#${layer.id}`);
  panel.setLayer(layer, refresh);
  const t = layer.timeline;
  if (t) timeline.configure({ ...t, color: layer.uiColor }, (from, to) => (t.setRange(from, to), refresh()));
  timelineEl.hidden = !t;
  document.body.classList.toggle('no-timeline', !t);
  tooltip.hidden = true;
  refresh();
}

async function showLayer(id: string) {
  const next = await getLayer(id);
  if (next !== layer) mountLayer(next);
}

// --- map interaction -------------------------------------------------------------

const tooltip = $('tooltip');

/**
 * Which place the pointer means. Inside a drawn disc beats any near miss; among
 * discs, the one whose center is relatively closest (d / r) wins, so a big city
 * isn't stolen by a suburb dot sitting on top of it.
 */
function pickPlace(point: { x: number; y: number }, features: { properties: Record<string, number> }[]): number | null {
  let best: number | null = null;
  let bestScore = Infinity;
  const zoom = map.getZoom();
  for (const f of features) {
    const idx = f.properties.place;
    const pl = layer.places[idx];
    const p = map.project([pl.lon, pl.lat]);
    const r = radiusAt(zoom, f.properties.size);
    const d = Math.hypot(p.x - point.x, p.y - point.y);
    const score = d <= r ? d / r - 1000 : d - r;
    if (score < bestScore) {
      bestScore = score;
      best = idx;
    }
  }
  return best;
}

map.on('mousemove', 'places-hit', (e: MapLayerMouseEvent) => {
  const idx = pickPlace(e.point, e.features ?? []);
  if (idx === null) return;
  map.getCanvas().style.cursor = 'pointer';
  const names = layer.tooltipNames(idx);
  const p = layer.places[idx];
  const more = names.length > 3 ? ` and ${names.length - 3} more` : '';
  tooltip.innerHTML = `<strong>${esc(p.approx ? p.c : `${p.n}, ${p.c}`)}</strong>
    <span>${layer.tooltipCount ? esc(layer.tooltipCount(idx)) : `${fmt.format(names.length)} ${plural(names.length, layer.forms)}`}</span>
    <span class="muted">${names.slice(0, 3).map(esc).join(', ')}${more}</span>`;
  tooltip.hidden = false;
  const { x, y } = e.point;
  const flip = x > window.innerWidth - 280;
  tooltip.style.transform = `translate(${flip ? x - 14 - tooltip.offsetWidth : x + 14}px, ${y + 14}px)`;
});
map.on('mouseleave', 'places-hit', () => {
  map.getCanvas().style.cursor = '';
  tooltip.hidden = true;
});

map.on('click', (e) => {
  const hits = map.queryRenderedFeatures(e.point, { layers: ['places-hit'] });
  if (!hits.length) {
    if (place !== null) select(null);
    return;
  }
  stopSpin();
  const idx = pickPlace(e.point, hits);
  if (idx !== null) select(idx === place ? null : idx);
});

window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && place !== null) select(null);
});

// Links like #companies switch layers, also when only the hash changes.
window.addEventListener('hashchange', () => {
  const id = location.hash.slice(1);
  if (LAYERS.some((l) => l.id === id) && id !== layer.id) void showLayer(id);
});

mountLayer(layer);
spin();
