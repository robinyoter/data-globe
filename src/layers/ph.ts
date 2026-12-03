// Layer: the most-viewed performers on Pornhub (its ranking by video views), at the city where they were born.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Performer {
  r: number; // place in the ranking by video views
  n: string;
  v: number; // video views
  vd: number; // videos
  s?: 'f' | 'm';
  w?: string; // English Wikipedia article
  p: number; // birthplace index
}
interface PhData {
  generated: string;
  places: Place[];
  performers: Performer[];
}

type Who = 'all' | 'f' | 'm';
const WHO: { id: Who; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'f', label: 'Women' },
  { id: 'm', label: 'Men' },
];
type Size = '50' | '100' | 'all';
const FORMS: Forms = ['performer', 'performers'];
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });
const num = new Intl.NumberFormat('en-US');
const wiki = (title: string) => `https://en.wikipedia.org/wiki/${encodeURIComponent(title.replace(/ /g, '_'))}`;

export async function createPhLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/ph.json`);
  if (!res.ok) throw new Error(`ph.json: HTTP ${res.status}`);
  const data: PhData = await res.json();
  const all = [...data.performers].sort((a, b) => a.r - b.r);
  const s = { who: 'all' as Who, size: 'all' as Size };
  const sizes: { id: Size; label: string }[] = [
    { id: '50', label: 'Top 50' },
    { id: '100', label: 'Top 100' },
    { id: 'all', label: `Top ${all.length}` },
  ];
  let byPlace = new Map<number, Performer[]>();

  function row(x: Performer): string {
    return `<li class="company">
        <span class="company__rank">${x.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(x.n)}</div>
          <div class="person__where">${compact.format(x.v)} views · ${num.format(x.vd)} videos</div>
          ${x.w ? `<a class="person__link" href="${esc(wiki(x.w))}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'ph',
    tab: 'Pornhub performers',
    title: 'Most-viewed Pornhub performers',
    subtitle: `Top ${all.length} by video views · December 2026 · birthplaces`,
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'performers born here',
    missingText: 'without a known birthplace',
    color: '#b86200',
    uiColor: '#d67308',
    places: data.places,

    mountFilters(el, changed) {
      const renderWho = chipRow(el, 'Who', WHO, (id) => s.who === id, (id) => {
        s.who = id;
        renderWho();
        changed();
      });
      const renderSize = chipRow(el, 'How many', sizes, (id) => s.size === id, (id) => {
        s.size = id;
        renderSize();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      let total = 0;
      all.forEach((x, i) => {
        if ((s.size !== 'all' && i >= Number(s.size)) || (s.who !== 'all' && x.s !== s.who)) return;
        total++;
        const list = byPlace.get(x.p);
        if (list) list.push(x);
        else byPlace.set(x.p, [x]);
      });
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((x) => x.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const views = list.reduce((a, x) => a + x.v, 0);
      return {
        sub: `${list.length} ${plural(list.length, FORMS)} born here · ${compact.format(views)} views`,
        html: list.map(row).join(''),
      };
    },
  };
}
