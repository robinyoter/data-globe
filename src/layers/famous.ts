// Layer: the most famous people in history (MIT's Pantheon, Historical Popularity Index), at the
// city where they were born.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

type Domain = 'leaders' | 'religion' | 'arts' | 'letters' | 'science' | 'other';
interface Person {
  r: number; // Pantheon rank among individuals
  n: string;
  o: string; // occupation
  d: Domain;
  b?: number; // birth year, negative = BC
  g?: 'f' | 'm';
  img?: string;
  w: string; // Wikipedia URL
  p: number; // birthplace index
}
interface FamousData {
  places: Place[];
  people: Person[];
}

const DOMAINS: { id: Domain | 'all'; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'leaders', label: 'Rulers & politicians' },
  { id: 'religion', label: 'Religion' },
  { id: 'letters', label: 'Writers & thinkers' },
  { id: 'arts', label: 'Arts' },
  { id: 'science', label: 'Science & exploration' },
  { id: 'other', label: 'Other' },
];
type Size = '100' | '500' | 'all';
const FORMS: Forms = ['person', 'people'];
const year = (y: number) => (y < 0 ? `${-y} BC` : `${y}`);

export async function createFamousLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/famous.json`);
  if (!res.ok) throw new Error(`famous.json: HTTP ${res.status}`);
  const data: FamousData = await res.json();
  const all = [...data.people].sort((a, b) => a.r - b.r);
  const sizes: { id: Size; label: string }[] = [
    { id: '100', label: 'Top 100' },
    { id: '500', label: 'Top 500' },
    { id: 'all', label: `Top ${all.length.toLocaleString('en-US')}` },
  ];
  const s = { domain: 'all' as Domain | 'all', size: 'all' as Size };
  let byPlace = new Map<number, Person[]>();

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person(x: Person): string {
    const avatar = x.img
      ? `<img src="${esc(x.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(x.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(x.n))}</span>`;
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(x.n)}</div>
          <div class="person__where">#${x.r} · ${esc(x.o)}${x.b !== undefined ? ` · born ${year(x.b)}` : ''}</div>
          <a class="person__link" href="${esc(x.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>
        </div>
      </li>`;
  }

  return {
    id: 'famous',
    tab: 'Most famous people',
    title: 'Most famous people in history',
    subtitle: `Top ${all.length.toLocaleString('en-US')} by Pantheon's popularity index · birthplaces`,
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth (today’s borders)',
    legend: 'people born here',
    missingText: 'without a known birthplace',
    color: '#7a5cc4',
    uiColor: '#9a80e0',
    places: data.places,

    mountFilters(el, changed) {
      const renderDomain = chipRow(el, 'Known for', DOMAINS, (id) => s.domain === id, (id) => {
        s.domain = id;
        renderDomain();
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
      all.forEach((x, i) => {
        if ((s.size !== 'all' && i >= Number(s.size)) || (s.domain !== 'all' && x.d !== s.domain)) return;
        const list = byPlace.get(x.p);
        if (list) list.push(x);
        else byPlace.set(x.p, [x]);
      });
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: 0 };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((x) => x.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      return { sub: `${list.length} ${plural(list.length, FORMS)} born here`, html: list.map(person).join('') };
    },
  };
}
