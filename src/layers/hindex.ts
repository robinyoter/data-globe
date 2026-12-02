// Layer: the 1,000 universities with the highest h-index (OpenAlex), by city.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface University {
  r: number; // rank by h-index
  n: string;
  h: number; // h-index
  wc: number; // works
  cc: number; // citations
  oa: string; // OpenAlex id
  u?: string; // homepage
  now?: string; // merged into
  p: number | null; // city index
}
interface HIndexData {
  generated: string;
  places: Place[];
  universities: University[];
}

type Size = '100' | '250' | '500' | 'all';
const SIZES: { id: Size; label: string }[] = [
  { id: '100', label: 'Top 100' },
  { id: '250', label: 'Top 250' },
  { id: '500', label: 'Top 500' },
  { id: 'all', label: 'Top 1,000' },
];
const FORMS: Forms = ['university', 'universities'];
const num = new Intl.NumberFormat('en-US');
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });

export async function createHIndexLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/hindex.json`);
  if (!res.ok) throw new Error(`hindex.json: HTTP ${res.status}`);
  const data: HIndexData = await res.json();
  const all = [...data.universities].sort((a, b) => a.r - b.r);
  const s = { size: 'all' as Size };
  let byPlace = new Map<number, University[]>();

  const kept = (u: University) => s.size === 'all' || u.r <= Number(s.size);

  function row(u: University): string {
    const links = [
      u.u ? `<a class="person__link" href="${esc(u.u)}" target="_blank" rel="noopener">Website ↗</a>` : '',
      `<a class="person__link" href="https://openalex.org/${esc(u.oa)}" target="_blank" rel="noopener">OpenAlex ↗</a>`,
    ].join(' ');
    return `<li class="company">
        <span class="company__rank">${u.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(u.n)}</div>
          <div class="person__where">h-index ${num.format(u.h)} · ${compact.format(u.wc)} works · ${compact.format(u.cc)} citations</div>
          ${u.now ? `<div class="person__where">Now part of ${esc(u.now)}</div>` : ''}
          ${links}
        </div>
      </li>`;
  }

  return {
    id: 'hindex',
    tab: 'Universities by h-index',
    title: 'Universities by h-index',
    subtitle: `OpenAlex · the 1,000 highest · by city`,
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries',
    legend: 'universities in this city',
    missingText: 'without a city',
    color: '#8a4f9e',
    uiColor: '#b07cc6',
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
      for (const u of all) {
        if (!kept(u)) continue;
        total++;
        if (u.p === null) continue;
        const list = byPlace.get(u.p);
        if (list) list.push(u);
        else byPlace.set(u.p, [u]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((u) => u.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      return { sub: `${n} ${plural(n, FORMS)} · highest h-index ${num.format(list[0]?.h ?? 0)}`, html: list.map(row).join('') };
    },
  };
}
