// Layer: headquarters of the largest public companies by revenue (trailing 12 months).

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Company {
  r: number; // revenue rank
  n: string;
  t: string; // ticker
  rev: number; // USD millions, trailing twelve months
  c: string; // country as listed
  p: number | null; // HQ place index
  w?: string; // wikipedia url
}
interface CompaniesData {
  generated: string;
  places: Place[];
  companies: Company[];
}

type Size = '100' | '500' | '1000';
const SIZES: { id: Size; label: string }[] = [
  { id: '100', label: 'Top 100' },
  { id: '500', label: 'Top 500' },
  { id: '1000', label: 'Top 1000' },
];
const FORMS: Forms = ['company', 'companies'];

const money = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
/** USD millions -> "$777B" / "$13.8B". */
export function usd(millions: number): string {
  const bn = millions / 1000;
  return `$${money.format(bn >= 100 ? Math.round(bn) : Math.round(bn * 10) / 10)}B`;
}

export async function createCompaniesLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/companies.json`);
  if (!res.ok) throw new Error(`companies.json: HTTP ${res.status}`);
  const data: CompaniesData = await res.json();
  const all = [...data.companies].sort((a, b) => a.r - b.r);

  const s = { size: String(Math.min(1000, all.length)) as Size };
  let byPlace = new Map<number, Company[]>();

  return {
    id: 'companies',
    tab: 'Companies',
    title: 'Largest public companies',
    subtitle: `By trailing 12-month revenue · headquarters`,
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'HQ countries',
    legend: 'companies headquartered here',
    missingText: 'without a known HQ',
    color: '#2a78d6',
    uiColor: '#3987e5',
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
      const top = all.filter((c) => c.r <= Number(s.size));
      for (const c of top) {
        if (c.p === null) continue;
        const list = byPlace.get(c.p);
        if (list) list.push(c);
        else byPlace.set(c.p, [c]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: top.length - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((c) => c.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const total = list.reduce((a, c) => a + c.rev, 0);
      const sub = `${n} ${plural(n, FORMS)} · combined revenue ${usd(total)}`;
      const html = list
        .map(
          (c) => `<li class="company">
            <span class="company__rank">${c.r}</span>
            <div class="person__body">
              <div class="person__name">${esc(c.n)}</div>
              <div class="person__where">${esc(c.t)} · revenue ${usd(c.rev)}</div>
              ${c.w ? `<a class="person__link" href="${esc(c.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
            </div>
          </li>`,
        )
        .join('');
      return { sub, html };
    },
  };
}
