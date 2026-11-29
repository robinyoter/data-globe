// Layer: the 100 largest university endowments, at the campus (or system headquarters) city.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface University {
  r: number; // rank by endowment
  n: string;
  e: number; // endowment, $B
  c: string; // country
  y: number | null; // founding year
  p: number | null; // city index
  img?: string; // seal / logo
  w?: string;
}
interface UniversitiesData {
  places: Place[];
  universities: University[];
}

type Size = '25' | '50' | '100';
const SIZES: { id: Size; label: string }[] = [
  { id: '25', label: 'Top 25' },
  { id: '50', label: 'Top 50' },
  { id: '100', label: 'Top 100' },
];
type Where = 'all' | 'us' | 'world';
const WHERE: { id: Where; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'us', label: 'US' },
  { id: 'world', label: 'Rest of world' },
];
const FORMS: Forms = ['university', 'universities'];

const num = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 });
const usd = (bn: number) => `$${num.format(bn)}B`;

export async function createUniversitiesLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/universities.json`);
  if (!res.ok) throw new Error(`universities.json: HTTP ${res.status}`);
  const data: UniversitiesData = await res.json();
  const all = [...data.universities].sort((a, b) => a.r - b.r);

  const years = all.map((u) => u.y).filter((y): y is number => y !== null);
  const min = Math.min(...years);
  const max = Math.max(...years);
  const s = { from: min, to: max, size: '100' as Size, where: 'all' as Where };
  let byPlace = new Map<number, University[]>();

  const kept = (u: University) =>
    u.r <= Number(s.size) &&
    (s.where === 'all' || (s.where === 'us') === (u.c === 'United States'));
  const yearOk = (u: University) => (u.y === null ? s.from === min && s.to === max : u.y >= s.from && u.y <= s.to);

  const initials = (name: string) =>
    name.replace(/\(.*?\)/g, '').split(/\s+/).filter((w) => /^[A-Z]/.test(w)).slice(0, 2).map((w) => w[0]).join('');

  function row(u: University): string {
    const avatar = u.img
      ? `<img src="${esc(u.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar avatar--seal" data-initials="${esc(initials(u.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(u.n))}</span>`;
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(u.n)}</div>
          ${u.y ? `<div class="person__where">Founded ${u.y}</div>` : ''}
          <div class="person__prize">
            <span class="tag">#${u.r} · endowment ${usd(u.e)}</span>
          </div>
          ${u.w ? `<a class="person__link" href="${esc(u.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'universities',
    tab: 'Universities',
    title: 'Richest universities',
    subtitle: 'Top 100 by endowment · campus cities',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries',
    legend: 'universities in this city',
    missingText: 'without a city',
    color: '#a16a00',
    uiColor: '#c98500',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Founded',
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
        chipRow(el, 'Where', WHERE, (id) => s.where === id, (id) => {
          s.where = id;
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
      const total = list.reduce((x, u) => x + u.e, 0);
      return { sub: `${n} ${plural(n, FORMS)} · ${usd(total)} combined`, html: list.map(row).join('') };
    },
  };
}
