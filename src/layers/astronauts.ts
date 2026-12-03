// Layer: everyone who has been to space, at the city where they were born.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Astronaut {
  n: string;
  f: number; // year of the first flight
  k?: number; // flights
  d?: number; // days in space
  s?: 1; // first flight sub-orbital
  g?: 'f' | 'm';
  img?: string;
  w?: string; // English Wikipedia article
  p: number | null; // birthplace index
}
interface AstronautsData {
  generated: string;
  places: Place[];
  astronauts: Astronaut[];
}

type Who = 'all' | 'f' | 'm';
const WHO: { id: Who; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'f', label: 'Women' },
  { id: 'm', label: 'Men' },
];
const FORMS: Forms = ['space traveller', 'space travellers'];
const FLIGHTS: Forms = ['flight', 'flights'];
const days = (d: number) =>
  d >= 1
    ? `${Math.round(d).toLocaleString('en-US')} ${d >= 1.5 ? 'days' : 'day'}`
    : d * 24 >= 1
      ? `${Math.round(d * 24)} h`
      : `${Math.max(1, Math.round(d * 1440))} min`;
const wiki = (title: string) => `https://en.wikipedia.org/wiki/${encodeURIComponent(title.replace(/ /g, '_'))}`;

export async function createAstronautsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/astronauts.json`);
  if (!res.ok) throw new Error(`astronauts.json: HTTP ${res.status}`);
  const data: AstronautsData = await res.json();
  const all = data.astronauts; // in order of first flight
  const min = Math.min(...all.map((x) => x.f));
  const max = Math.max(...all.map((x) => x.f));
  const s = { who: 'all' as Who, from: min, to: max };
  let byPlace = new Map<number, Astronaut[]>();

  const facts = (x: Astronaut) =>
    [
      `First flight ${x.f}${x.s ? ' (sub-orbital)' : ''}`,
      x.k && x.k > 1 ? `${x.k} ${plural(x.k, FLIGHTS)}` : '',
      x.d ? `${days(x.d)} in space` : '',
    ]
      .filter(Boolean)
      .join(' · ');
  const shown = (x: Astronaut) => x.f >= s.from && x.f <= s.to && (s.who === 'all' || x.g === s.who);
  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person(x: Astronaut): string {
    const avatar = x.img
      ? `<img src="${esc(x.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(x.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(x.n))}</span>`;
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(x.n)}</div>
          <div class="person__where">${facts(x)}</div>
          ${x.w ? `<a class="person__link" href="${esc(wiki(x.w))}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'astronauts',
    tab: 'Astronauts',
    title: 'Everyone who has been to space',
    subtitle: `All ${all.length} people who have crossed 100 km, to ${max} · birthplaces`,
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'space travellers born here',
    missingText: 'without a known birthplace',
    color: '#2f6fb3',
    uiColor: '#5b93d6',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'First flight',
      forms: FORMS,
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const x of all) if (s.who === 'all' || x.g === s.who) bins[x.f - min]++;
        return bins;
      },
    },

    mountFilters(el, changed) {
      const render = chipRow(el, 'Who', WHO, (id) => s.who === id, (id) => {
        s.who = id;
        render();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const x of all) {
        if (!shown(x)) continue;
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
      return { sub: `${list.length} ${plural(list.length, FORMS)} born here`, html: list.map(person).join('') };
    },
  };
}
