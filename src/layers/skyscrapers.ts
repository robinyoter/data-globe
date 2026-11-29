// Layer: the world's tallest completed buildings (350 m and up), by city.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Building {
  r: number; // rank by height (ties share a rank)
  n: string;
  h: number; // metres
  fl: number | null; // floors above ground
  y: number | null; // completed
  p: number | null;
  w?: string;
}
interface SkyscrapersData {
  places: Place[];
  buildings: Building[];
}

type Size = '10' | '25' | '50' | 'all';
const SIZES: { id: Size; label: string }[] = [
  { id: '10', label: 'Top 10' },
  { id: '25', label: 'Top 25' },
  { id: '50', label: 'Top 50' },
  { id: 'all', label: 'All' },
];
const FORMS: Forms = ['building', 'buildings'];
const num = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });

export async function createSkyscrapersLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/skyscrapers.json`);
  if (!res.ok) throw new Error(`skyscrapers.json: HTTP ${res.status}`);
  const data: SkyscrapersData = await res.json();
  const all = [...data.buildings].sort((a, b) => a.r - b.r);
  const years = all.map((b) => b.y).filter((y): y is number => y !== null);
  const min = Math.min(...years);
  const max = Math.max(...years);
  const s = { from: min, to: max, size: 'all' as Size };
  let byPlace = new Map<number, Building[]>();

  const kept = (b: Building) => s.size === 'all' || b.r <= Number(s.size);

  function row(b: Building): string {
    const facts = [`${num.format(b.h)} m`, b.fl ? `${b.fl} floors` : '', b.y ? `completed ${b.y}` : '']
      .filter(Boolean)
      .join(' · ');
    return `<li class="company">
        <span class="company__rank">${b.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(b.n)}</div>
          <div class="person__where">${facts}</div>
          ${b.w ? `<a class="person__link" href="${esc(b.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'skyscrapers',
    tab: 'Skyscrapers',
    title: 'Tallest buildings',
    subtitle: '350 m and taller · by city',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries',
    legend: 'buildings in this city',
    missingText: 'without a city',
    color: '#4a5fc1',
    uiColor: '#7083dc',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Completed',
      forms: FORMS,
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const b of all) if (b.y !== null && kept(b)) bins[b.y - min]++;
        return bins;
      },
    },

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
      for (const b of all) {
        if (!kept(b) || (b.y !== null && (b.y < s.from || b.y > s.to))) continue;
        total++;
        if (b.p === null) continue;
        const list = byPlace.get(b.p);
        if (list) list.push(b);
        else byPlace.set(b.p, [b]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((b) => b.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const tallest = list.reduce((m, b) => Math.max(m, b.h), 0);
      return { sub: `${n} ${plural(n, FORMS)} · tallest ${num.format(tallest)} m`, html: list.map(row).join('') };
    },
  };
}
