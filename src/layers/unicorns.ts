// Layer: the most valuable private startups ("unicorns", $1B+) at their headquarters city.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Unicorn {
  r: number; // rank by valuation
  n: string;
  u: string; // CB Insights company slug
  v: number; // valuation, $B
  y: number | null; // year it became a unicorn
  ind: string; // industry (CB Insights)
  inv: string; // select investors
  p: number | null; // HQ city index
}
interface UnicornsData {
  generated: string;
  places: Place[];
  unicorns: Unicorn[];
}

type Size = '100' | '250' | '500' | 'all';
const SIZES: { id: Size; label: string }[] = [
  { id: '100', label: 'Top 100' },
  { id: '250', label: 'Top 250' },
  { id: '500', label: 'Top 500' },
  { id: 'all', label: 'All' },
];
const INDUSTRY_LABEL: Record<string, string> = {
  'Consumer & Retail': 'Consumer',
  'Healthcare & Life Sciences': 'Healthcare',
  'Media & Entertainment': 'Media',
};
const FORMS: Forms = ['company', 'companies'];

const num = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
const usd = (bn: number) => `$${num.format(bn)}B`;

export async function createUnicornsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/unicorns.json`);
  if (!res.ok) throw new Error(`unicorns.json: HTTP ${res.status}`);
  const data: UnicornsData = await res.json();
  const all = [...data.unicorns].sort((a, b) => a.r - b.r);

  // Industry chips in order of how many unicorns each has.
  const byInd = new Map<string, number>();
  for (const u of all) byInd.set(u.ind, (byInd.get(u.ind) ?? 0) + 1);
  const INDUSTRIES = [
    { id: 'all', label: 'All' },
    ...[...byInd.entries()].sort((a, b) => b[1] - a[1]).map(([id]) => ({ id, label: INDUSTRY_LABEL[id] ?? id })),
  ];

  const years = all.map((u) => u.y).filter((y): y is number => y !== null);
  const min = Math.min(...years);
  const max = Math.max(...years);
  const s = { from: min, to: max, size: 'all' as Size, ind: 'all' };
  let byPlace = new Map<number, Unicorn[]>();

  const kept = (u: Unicorn) => (s.size === 'all' || u.r <= Number(s.size)) && (s.ind === 'all' || u.ind === s.ind);
  const yearOk = (u: Unicorn) => (u.y === null ? s.from === min && s.to === max : u.y >= s.from && u.y <= s.to);

  function row(u: Unicorn): string {
    return `<li class="company">
        <span class="company__rank">${u.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(u.n)}</div>
          <div class="person__where">Valued at ${usd(u.v)}${u.y ? ` · unicorn since ${u.y}` : ''}</div>
          <div class="person__prize">
            <span class="tag">${esc(INDUSTRY_LABEL[u.ind] ?? u.ind)}</span>
            ${u.inv ? `<p class="person__why">Investors: ${esc(u.inv)}</p>` : ''}
          </div>
          <a class="person__link" href="https://www.cbinsights.com/company/${encodeURIComponent(u.u)}" target="_blank" rel="noopener">CB Insights ↗</a>
        </div>
      </li>`;
  }

  return {
    id: 'unicorns',
    tab: 'Unicorns',
    title: 'Unicorn startups',
    subtitle: 'Private, valued at $1B+ · headquarters',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'HQ countries',
    legend: 'companies headquartered here',
    missingText: 'without a city',
    color: '#d55181',
    uiColor: '#d55181',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Became unicorns',
      forms: FORMS,
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const u of all) if (u.y !== null && kept(u)) bins[u.y - min]++;
        return bins;
      },
    },

    mountFilters(el, changed) {
      const renders: (() => void)[] = [];
      const rerender = () => renders.forEach((r) => r());
      renders.push(
        chipRow(el, 'How many', SIZES, (id) => s.size === id, (id) => {
          s.size = id;
          rerender();
          changed();
        }),
        chipRow(el, 'Industry', INDUSTRIES, (id) => s.ind === id, (id) => {
          s.ind = id;
          rerender();
          changed();
        }),
      );
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const u of all) {
        if (!kept(u) || !yearOk(u)) continue;
        total++;
        if (u.p === null) continue;
        const list = byPlace.get(u.p);
        if (list) list.push(u);
        else byPlace.set(u.p, [u]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((x, y) => x + y, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((u) => u.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const total = list.reduce((x, u) => x + u.v, 0);
      return { sub: `${n} ${plural(n, FORMS)} · ${usd(total)} combined`, html: list.map(row).join('') };
    },
  };
}
