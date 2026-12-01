// Layer: Pritzker Architecture Prize laureates, at their birthplace.

import { esc } from '../ui/dom';
import { plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Laureate {
  n: string;
  y: number; // prize year
  nat: string; // nationality as the prize lists it
  work: string; // an example work
  b: number | null; // birth year
  g: 'm' | 'f';
  p: number | null; // birthplace index
  img?: string;
  w?: string;
}
interface PritzkerData {
  places: Place[];
  people: Laureate[];
}

const FORMS: Forms = ['laureate', 'laureates'];

export async function createPritzkerLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/pritzker.json`);
  if (!res.ok) throw new Error(`pritzker.json: HTTP ${res.status}`);
  const data: PritzkerData = await res.json();
  const min = Math.min(...data.people.map((l) => l.y));
  const max = Math.max(...data.people.map((l) => l.y));

  const s = { from: min, to: max };
  let byPlace = new Map<number, Laureate[]>();

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person(l: Laureate): string {
    const avatar = l.img
      ? `<img src="${esc(l.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(l.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(l.n))}</span>`;
    const where = [l.b ? `Born ${l.b}` : '', l.nat].filter(Boolean).join(' · ');
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(l.n)}</div>
          ${where ? `<div class="person__where">${esc(where)}</div>` : ''}
          <div class="person__prize">
            <span class="tag">Pritzker Prize · ${l.y}</span>
            ${l.work ? `<p class="person__why">${esc(l.work)}</p>` : ''}
          </div>
          ${l.w ? `<a class="person__link" href="${esc(l.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'pritzker',
    tab: 'Pritzker Prize',
    title: 'Pritzker Architecture Prize',
    subtitle: `Birthplaces of the laureates · ${min}–${max}`,
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'laureates born here',
    missingText: 'without a known birthplace',
    color: '#b5531a',
    uiColor: '#d46f2e',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Prizes',
      forms: ['prize', 'prizes'],
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const l of data.people) bins[l.y - min]++;
        return bins;
      },
    },

    mountFilters() {},

    view() {
      byPlace = new Map();
      let total = 0;
      for (const l of data.people) {
        if (l.y < s.from || l.y > s.to) continue;
        total++;
        if (l.p === null) continue;
        const list = byPlace.get(l.p);
        if (list) list.push(l);
        else byPlace.set(l.p, [l]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((l) => l.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      return { sub: `${n} ${plural(n, FORMS)} born here`, html: [...list].sort((a, b) => a.y - b.y).map(person).join('') };
    },
  };
}
