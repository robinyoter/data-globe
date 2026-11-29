// Layer: restaurants holding three Michelin stars, by city.

import { esc } from '../ui/dom';
import { plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Restaurant {
  n: string;
  ch: string; // chef(s)
  y: number | null; // year of the third star
  p: number | null;
  w?: string;
}
interface MichelinData {
  places: Place[];
  restaurants: Restaurant[];
}

const FORMS: Forms = ['restaurant', 'restaurants'];

export async function createMichelinLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/michelin.json`);
  if (!res.ok) throw new Error(`michelin.json: HTTP ${res.status}`);
  const data: MichelinData = await res.json();
  const years = data.restaurants.map((r) => r.y).filter((y): y is number => y !== null);
  const min = Math.min(...years);
  const max = Math.max(...years);
  const s = { from: min, to: max };
  let byPlace = new Map<number, Restaurant[]>();

  function row(r: Restaurant): string {
    return `<li class="company company--plain">
        <div class="person__body">
          <div class="person__name">${esc(r.n)}</div>
          ${r.ch ? `<div class="person__where">Chef: ${esc(r.ch)}</div>` : ''}
          ${r.y ? `<div class="person__prize"><span class="tag">★★★ since ${r.y}</span></div>` : ''}
          ${r.w ? `<a class="person__link" href="${esc(r.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'michelin',
    tab: 'Michelin',
    title: 'Three Michelin stars',
    subtitle: 'Restaurants by city',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries',
    legend: 'three-star restaurants here',
    missingText: 'without a city',
    color: '#b3203d',
    uiColor: '#d9506a',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Third star since',
      forms: FORMS,
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const r of data.restaurants) if (r.y !== null) bins[r.y - min]++;
        return bins;
      },
    },

    mountFilters() {},

    view() {
      byPlace = new Map();
      let total = 0;
      for (const r of data.restaurants) {
        if (r.y !== null && (r.y < s.from || r.y > s.to)) continue;
        total++;
        if (r.p === null) continue;
        const list = byPlace.get(r.p);
        if (list) list.push(r);
        else byPlace.set(r.p, [r]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((r) => r.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      return { sub: `${n} ${plural(n, FORMS)}`, html: [...list].sort((a, b) => (a.y ?? 0) - (b.y ?? 0)).map(row).join('') };
    },
  };
}
