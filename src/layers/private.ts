// Layer: the world's largest privately held (non-state) companies, revenue $10B+, at their HQ city.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface PrivateCompany {
  r: number; // rank by revenue
  n: string;
  rev: number; // $B
  y: string | null; // revenue year as reported ("2023", "2019/20")
  c: string; // country
  f: number | null; // founded
  p: number | null; // HQ city index
  w?: string; // Wikipedia
  fb?: string; // Forbes company slug
}
interface PrivateData {
  places: Place[];
  companies: PrivateCompany[];
}

type Size = '25' | '50' | '100' | 'all';
const SIZES: { id: Size; label: string }[] = [
  { id: '25', label: 'Top 25' },
  { id: '50', label: 'Top 50' },
  { id: '100', label: 'Top 100' },
  { id: 'all', label: 'All' },
];
const FORMS: Forms = ['company', 'companies'];
const num = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
const usd = (bn: number) => `$${num.format(bn >= 100 ? Math.round(bn) : bn)}B`;

export async function createPrivateLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/private.json`);
  if (!res.ok) throw new Error(`private.json: HTTP ${res.status}`);
  const data: PrivateData = await res.json();
  const all = [...data.companies].sort((a, b) => a.r - b.r);
  const s = { size: 'all' as Size };
  let byPlace = new Map<number, PrivateCompany[]>();

  function row(c: PrivateCompany): string {
    const link = c.w
      ? `<a class="person__link" href="${esc(c.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>`
      : c.fb
        ? `<a class="person__link" href="https://www.forbes.com/companies/${encodeURIComponent(c.fb)}/" target="_blank" rel="noopener">Forbes ↗</a>`
        : '';
    return `<li class="company">
        <span class="company__rank">${c.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(c.n)}</div>
          <div class="person__where">Revenue ${usd(c.rev)}${c.y ? ` (${esc(c.y)})` : ''}</div>
          ${c.f ? `<div class="person__where">Founded ${c.f}</div>` : ''}
          ${link}
        </div>
      </li>`;
  }

  return {
    id: 'private',
    tab: 'Private companies',
    title: 'Largest private companies',
    subtitle: 'Revenue of $10B or more',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'HQ countries',
    legend: 'companies headquartered here',
    missingText: 'without a city',
    color: '#9a5a2a',
    uiColor: '#b8743f',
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
      const top = all.filter((c) => s.size === 'all' || c.r <= Number(s.size));
      for (const c of top) {
        if (c.p === null) continue;
        const list = byPlace.get(c.p);
        if (list) list.push(c);
        else byPlace.set(c.p, [c]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((x, y) => x + y, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: top.length - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((c) => c.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const total = list.reduce((x, c) => x + c.rev, 0);
      return { sub: `${n} ${plural(n, FORMS)} · combined revenue ${usd(total)}`, html: list.map(row).join('') };
    },
  };
}
