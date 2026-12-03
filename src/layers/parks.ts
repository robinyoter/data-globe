// Layer: the most-visited amusement and theme parks (TEA / AECOM), at their town. The dot size is
// the town's park visits a year, in millions.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Park {
  r: number; // rank by attendance
  n: string;
  w: string; // Wikipedia article
  v: number; // visits in the year
  p: number | null;
}
interface ParksData {
  year: number;
  places: Place[];
  parks: Park[];
}

type Size = '25' | '50' | 'all';
const FORMS: Forms = ['million visits', 'million visits'];
const PARKS: Forms = ['park', 'parks'];
const millions = (n: number) => `${(n / 1e6).toFixed(1)} million`;
const wiki = (title: string) => `https://en.wikipedia.org/wiki/${encodeURIComponent(title.replace(/ /g, '_'))}`;

export async function createParksLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/parks.json`);
  if (!res.ok) throw new Error(`parks.json: HTTP ${res.status}`);
  const data: ParksData = await res.json();
  const all = [...data.parks].sort((a, b) => a.r - b.r);
  const sizes: { id: Size; label: string }[] = [
    { id: '25', label: 'Top 25' },
    { id: '50', label: 'Top 50' },
    { id: 'all', label: `All ${all.length}` },
  ];
  const s = { size: 'all' as Size };
  let byPlace = new Map<number, Park[]>();

  const visits = (list: Park[]) => list.reduce((a, x) => a + x.v, 0);

  function row(x: Park): string {
    return `<li class="company">
        <span class="company__rank">${x.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(x.n)}</div>
          <div class="person__where">${millions(x.v)} visits in ${data.year}</div>
          <a class="person__link" href="${esc(wiki(x.w))}" target="_blank" rel="noopener">Wikipedia ↗</a>
        </div>
      </li>`;
  }

  return {
    id: 'parks',
    tab: 'Theme parks',
    title: 'Most-visited theme parks',
    subtitle: `${all.length} parks by visits in ${data.year} · TEA / AECOM · dot size is millions of visits`,
    forms: FORMS,
    placeForms: ['town', 'towns'],
    topTitle: 'Visits by country, million',
    legend: 'million park visits a year',
    missingText: 'without a town',
    color: '#c2477f',
    uiColor: '#d85f97',
    places: data.places,
    legendSizes: [1, 10, 40],

    mountFilters(el, changed) {
      const render = chipRow(el, 'How many', sizes, (id) => s.size === id, (id) => {
        s.size = id;
        render();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      for (const x of all) {
        if ((s.size !== 'all' && x.r > Number(s.size)) || x.p === null) continue;
        const list = byPlace.get(x.p);
        if (list) list.push(x);
        else byPlace.set(x.p, [x]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, Math.max(1, Math.round(visits(v) / 1e6))]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: 0 };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((x) => x.n),
    tooltipCount: (place) => {
      const list = byPlace.get(place) ?? [];
      return `${millions(visits(list))} visits · ${list.length} ${plural(list.length, PARKS)}`;
    },

    card(place) {
      const list = byPlace.get(place) ?? [];
      return {
        sub: `${list.length} ${plural(list.length, PARKS)} · ${millions(visits(list))} visits in ${data.year}`,
        html: list.map(row).join(''),
      };
    },
  };
}
