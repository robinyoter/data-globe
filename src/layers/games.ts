// Layer: the largest video game companies by revenue (en.wikipedia list), at their HQ city.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface GameCompany {
  r: number;
  n: string;
  rev: number | null; // $B
  c: string;
  p: number | null;
  w?: string;
}
interface GamesData {
  places: Place[];
  companies: GameCompany[];
}

type Size = '10' | '25' | '50';
const SIZES: { id: Size; label: string }[] = [
  { id: '10', label: 'Top 10' },
  { id: '25', label: 'Top 25' },
  { id: '50', label: 'Top 50' },
];
const FORMS: Forms = ['company', 'companies'];
const num = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 });
const usd = (bn: number) => `$${num.format(bn)}B`;

export async function createGamesLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/games.json`);
  if (!res.ok) throw new Error(`games.json: HTTP ${res.status}`);
  const data: GamesData = await res.json();
  const all = [...data.companies].sort((a, b) => a.r - b.r);
  const s = { size: '50' as Size };
  let byPlace = new Map<number, GameCompany[]>();

  return {
    id: 'games',
    tab: 'Games',
    title: 'Video game companies',
    subtitle: 'Largest by revenue · headquarters',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries',
    legend: 'companies headquartered here',
    missingText: 'without a city',
    color: '#c93a3a',
    uiColor: '#e66767',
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
      const onMap = [...counts.values()].reduce((x, y) => x + y, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: top.length - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((c) => c.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const total = list.reduce((x, c) => x + (c.rev ?? 0), 0);
      const html = list
        .map(
          (c) => `<li class="company">
            <span class="company__rank">${c.r}</span>
            <div class="person__body">
              <div class="person__name">${esc(c.n)}</div>
              ${c.rev ? `<div class="person__where">Revenue ${usd(c.rev)}</div>` : ''}
              ${c.w ? `<a class="person__link" href="${esc(c.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
            </div>
          </li>`,
        )
        .join('');
      return { sub: `${n} ${plural(n, FORMS)} · combined revenue ${usd(total)}`, html };
    },
  };
}
