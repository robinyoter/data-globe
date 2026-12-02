// Layer: the 100 most-visited art museums (The Art Newspaper, 2025), by city.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Museum {
  r: number; // rank by visitors
  n: string;
  w: string; // Wikipedia article
  v: number; // visitors in 2025
  p: number | null; // city index
}
interface MuseumsData {
  generated: string;
  places: Place[];
  museums: Museum[];
}

type Size = '10' | '25' | '50' | '100';
const SIZES: { id: Size; label: string }[] = [
  { id: '10', label: 'Top 10' },
  { id: '25', label: 'Top 25' },
  { id: '50', label: 'Top 50' },
  { id: '100', label: 'Top 100' },
];
const FORMS: Forms = ['museum', 'museums'];
const millions = (n: number) => `${(n / 1e6).toFixed(1)} million`;
const wiki = (title: string) => `https://en.wikipedia.org/wiki/${encodeURIComponent(title.replace(/ /g, '_'))}`;

export async function createMuseumsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/museums.json`);
  if (!res.ok) throw new Error(`museums.json: HTTP ${res.status}`);
  const data: MuseumsData = await res.json();
  const all = [...data.museums].sort((a, b) => a.r - b.r);
  const s = { size: '100' as Size };
  let byPlace = new Map<number, Museum[]>();

  function row(m: Museum): string {
    return `<li class="company">
        <span class="company__rank">${m.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(m.n)}</div>
          <div class="person__where">${millions(m.v)} visitors in 2025</div>
          <a class="person__link" href="${esc(wiki(m.w))}" target="_blank" rel="noopener">Wikipedia ↗</a>
        </div>
      </li>`;
  }

  return {
    id: 'museums',
    tab: 'Most visited art museums',
    title: 'Most visited art museums',
    subtitle: 'The Art Newspaper · top 100 · visitors in 2025',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries',
    legend: 'museums in the city',
    missingText: 'without a city',
    color: '#994975',
    uiColor: '#c7729f',
    places: data.places,

    mountFilters(el, changed) {
      const render = chipRow(el, 'How many', SIZES, (id) => s.size === id, (id) => {
        s.size = id;
        render();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const m of all) {
        if (m.r > Number(s.size)) continue;
        total++;
        if (m.p === null) continue;
        const list = byPlace.get(m.p);
        if (list) list.push(m);
        else byPlace.set(m.p, [m]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((m) => m.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const visitors = list.reduce((a, m) => a + m.v, 0);
      return {
        sub: `${list.length} ${plural(list.length, FORMS)} · ${millions(visitors)} visitors in 2025`,
        html: list.map(row).join(''),
      };
    },
  };
}
