// Layer: Forbes' World's Billionaires at the city they live in.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Billionaire {
  r: number; // Forbes rank (ties share a rank)
  n: string;
  u: string; // Forbes profile slug
  w: number; // net worth, $B
  s: string; // source of wealth
  a: number | null; // age
  sm: 0 | 1; // self-made
  p: number; // city index
  ct?: string; // own town when the point is a neighbour's (Atherton -> Palo Alto)
}
interface BillionairesData {
  generated: string;
  places: Place[];
  people: Billionaire[];
}

type Size = '100' | '500' | '1000' | 'all';
const SIZES: { id: Size; label: string }[] = [
  { id: '100', label: '100' },
  { id: '500', label: '500' },
  { id: '1000', label: '1000' },
  { id: 'all', label: 'All' },
];
type Origin = 'all' | 'self' | 'heir';
const ORIGINS: { id: Origin; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'self', label: 'Self-made' },
  { id: 'heir', label: 'Inherited' },
];
const FORMS: Forms = ['billionaire', 'billionaires'];
const num = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
const usd = (bn: number) => `$${num.format(bn >= 100 ? Math.round(bn) : bn)}B`;
const years = (n: number) => `age ${n}`;

export async function createBillionairesLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/billionaires.json`);
  if (!res.ok) throw new Error(`billionaires.json: HTTP ${res.status}`);
  const data: BillionairesData = await res.json();
  const all = [...data.people].sort((a, b) => a.r - b.r || b.w - a.w);
  const s = { size: 'all' as Size, origin: 'all' as Origin };
  let byPlace = new Map<number, Billionaire[]>();

  const kept = (b: Billionaire) =>
    (s.size === 'all' || b.r <= Number(s.size)) && (s.origin === 'all' || (s.origin === 'self') === (b.sm === 1));

  function row(b: Billionaire): string {
    const where = [b.ct, b.a ? years(b.a) : '', b.sm ? 'self-made' : 'inherited']
      .filter(Boolean)
      .join(' · ');
    return `<li class="company">
        <span class="company__rank">${b.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(b.n)}</div>
          <div class="person__where">${usd(b.w)}${b.s ? ` · ${esc(b.s)}` : ''}</div>
          <div class="person__where">${esc(where)}</div>
          <a class="person__link" href="https://www.forbes.com/profile/${encodeURIComponent(b.u)}/" target="_blank" rel="noopener">Forbes ↗</a>
        </div>
      </li>`;
  }

  return {
    id: 'billionaires',
    tab: 'Billionaires',
    title: 'Billionaires',
    subtitle: 'Forbes list · where they live',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries of residence',
    legend: 'billionaires live here',
    missingText: 'without a city',
    color: '#00869c',
    uiColor: '#1fa3b5',
    places: data.places,

    mountFilters(el, changed) {
      const renders: (() => void)[] = [];
      const rerender = () => renders.forEach((r) => r());
      renders.push(
        chipRow(el, 'Forbes top', SIZES, (id) => s.size === id, (id) => {
          s.size = id;
          rerender();
          changed();
        }),
        chipRow(el, 'Wealth', ORIGINS, (id) => s.origin === id, (id) => {
          s.origin = id;
          rerender();
          changed();
        }),
      );
    },

    view() {
      byPlace = new Map();
      for (const b of all) {
        if (!kept(b)) continue;
        const list = byPlace.get(b.p);
        if (list) list.push(b);
        else byPlace.set(b.p, [b]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((x, y) => x + y, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: 0 };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((b) => b.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const total = list.reduce((x, b) => x + b.w, 0);
      return { sub: `${n} ${plural(n, FORMS)} · ${usd(total)} combined`, html: list.map(row).join('') };
    },
  };
}
