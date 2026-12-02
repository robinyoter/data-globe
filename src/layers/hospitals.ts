// Layer: Newsweek's World's Best Hospitals 2026 (the global top 250), by city.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Hospital {
  r: number; // rank
  n: string;
  u?: string; // website
  p: number | null; // city index
}
interface HospitalsData {
  places: Place[];
  hospitals: Hospital[];
}

type Size = '10' | '50' | '100' | 'all';
const SIZES: { id: Size; label: string }[] = [
  { id: '10', label: 'Top 10' },
  { id: '50', label: 'Top 50' },
  { id: '100', label: 'Top 100' },
  { id: 'all', label: 'All 250' },
];
const FORMS: Forms = ['hospital', 'hospitals'];

export async function createHospitalsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/hospitals.json`);
  if (!res.ok) throw new Error(`hospitals.json: HTTP ${res.status}`);
  const data: HospitalsData = await res.json();
  const all = [...data.hospitals].sort((a, b) => a.r - b.r);
  const s = { size: 'all' as Size };
  let byPlace = new Map<number, Hospital[]>();

  const kept = (h: Hospital) => s.size === 'all' || h.r <= Number(s.size);

  function row(h: Hospital): string {
    return `<li class="company">
        <span class="company__rank">${h.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(h.n)}</div>
          ${h.u ? `<a class="person__link" href="${esc(h.u)}" target="_blank" rel="noopener">Website ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'hospitals',
    tab: 'Hospitals',
    title: "World's best hospitals",
    subtitle: 'Newsweek & Statista 2026 · top 250 · by city',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries',
    legend: 'hospitals in this city',
    missingText: 'without a city',
    color: '#0089b0',
    uiColor: '#2a99c4',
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
      for (const h of all) {
        if (!kept(h)) continue;
        total++;
        if (h.p === null) continue;
        const list = byPlace.get(h.p);
        if (list) list.push(h);
        else byPlace.set(h.p, [h]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((h) => h.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      return { sub: `${n} ${plural(n, FORMS)} · best #${list[0]?.r ?? ''}`, html: list.map(row).join('') };
    },
  };
}
