// Layer: the 500 largest stadiums by seats, by city.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Stadium {
  r: number; // rank by seats
  n: string;
  w: string; // Wikipedia article
  cap: number; // seats
  sp: string; // sport codes: f football, a American football, b baseball, c cricket, r rugby
  sports: string; // as the list gives them
  t?: string[]; // tenants
  p: number | null; // city index
}
interface StadiumsData {
  generated: string;
  places: Place[];
  stadiums: Stadium[];
}

type Sport = 'all' | 'f' | 'a' | 'b' | 'c' | 'r';
const SPORTS: { id: Sport; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'f', label: 'Football' },
  { id: 'a', label: 'American football' },
  { id: 'b', label: 'Baseball' },
  { id: 'c', label: 'Cricket' },
  { id: 'r', label: 'Rugby' },
];
type Size = '50' | '100' | '250' | '500';
const SIZES: { id: Size; label: string }[] = [
  { id: '50', label: 'Top 50' },
  { id: '100', label: 'Top 100' },
  { id: '250', label: 'Top 250' },
  { id: '500', label: 'Top 500' },
];
const FORMS: Forms = ['stadium', 'stadiums'];
const num = new Intl.NumberFormat('en-US');
const wiki = (title: string) => `https://en.wikipedia.org/wiki/${encodeURIComponent(title.replace(/ /g, '_'))}`;

export async function createStadiumsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/stadiums.json`);
  if (!res.ok) throw new Error(`stadiums.json: HTTP ${res.status}`);
  const data: StadiumsData = await res.json();
  const all = [...data.stadiums].sort((a, b) => a.r - b.r);
  const s = { sport: 'all' as Sport, size: '500' as Size };
  let byPlace = new Map<number, Stadium[]>();

  const kept = (x: Stadium) => x.r <= Number(s.size) && (s.sport === 'all' || x.sp.includes(s.sport));

  function row(x: Stadium): string {
    return `<li class="company">
        <span class="company__rank">${x.r}</span>
        <div class="person__body">
          <div class="person__name">${esc(x.n)}</div>
          <div class="person__where">${num.format(x.cap)} seats${x.sports ? ` · ${esc(x.sports)}` : ''}</div>
          ${x.t?.length ? `<div class="person__where">Home of ${esc(x.t.join(', '))}</div>` : ''}
          <a class="person__link" href="${esc(wiki(x.w))}" target="_blank" rel="noopener">Wikipedia ↗</a>
        </div>
      </li>`;
  }

  return {
    id: 'stadiums',
    tab: 'Largest stadiums',
    title: 'Largest stadiums',
    subtitle: `The 500 with the most seats · ${num.format(all[all.length - 1].cap)} and more`,
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries',
    legend: 'stadiums in the city',
    missingText: 'without a city',
    color: '#00918f',
    uiColor: '#00a8a9',
    places: data.places,

    mountFilters(el, changed) {
      const renderSport = chipRow(el, 'Sport', SPORTS, (id) => s.sport === id, (id) => {
        s.sport = id;
        renderSport();
        changed();
      });
      const renderSize = chipRow(el, 'How many', SIZES, (id) => s.size === id, (id) => {
        s.size = id;
        renderSize();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const x of all) {
        if (!kept(x)) continue;
        total++;
        if (x.p === null) continue;
        const list = byPlace.get(x.p);
        if (list) list.push(x);
        else byPlace.set(x.p, [x]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((x) => x.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const seats = list.reduce((a, x) => a + x.cap, 0);
      return {
        sub: `${list.length} ${plural(list.length, FORMS)} · ${num.format(seats)} seats`,
        html: list.map(row).join(''),
      };
    },
  };
}
