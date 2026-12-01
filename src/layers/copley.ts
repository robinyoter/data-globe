// Layer: Copley Medal recipients (the Royal Society's oldest award, since 1731), at their birthplace.

import { esc } from '../ui/dom';
import { plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Award {
  y: number;
  m: string; // the Society's rationale
}
interface Recipient {
  n: string;
  b: number | null; // birth year
  d: number | null; // death year
  g: 'm' | 'f';
  aw: Award[];
  p: number | null; // birthplace index
  img?: string;
  w?: string;
}
interface CopleyData {
  places: Place[];
  people: Recipient[];
}
interface Entry {
  r: Recipient;
  awards: Award[]; // the medals inside the timeline range
}

const FORMS: Forms = ['scientist', 'scientists'];

export async function createCopleyLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/copley.json`);
  if (!res.ok) throw new Error(`copley.json: HTTP ${res.status}`);
  const data: CopleyData = await res.json();
  const years = data.people.flatMap((r) => r.aw.map((a) => a.y));
  const min = Math.min(...years);
  const max = Math.max(...years);

  const s = { from: min, to: max };
  let byPlace = new Map<number, Entry[]>();

  const initials = (name: string) =>
    name.split(/\s+/).filter((w) => w && w !== 'Sir').slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person({ r, awards }: Entry): string {
    const avatar = r.img
      ? `<img src="${esc(r.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(r.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(r.n))}</span>`;
    const life = r.b ? `${r.b}–${r.d ?? ''}` : '';
    const lines = awards
      .map(
        (a) => `<div class="person__prize">
            <span class="tag">Copley Medal · ${a.y}</span>
            ${a.m ? `<p class="person__why">${esc(a.m)}</p>` : ''}
          </div>`,
      )
      .join('');
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(r.n)}</div>
          ${life ? `<div class="person__where">${life}</div>` : ''}
          ${lines}
          ${r.w ? `<a class="person__link" href="${esc(r.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'copley',
    tab: 'Copley Medal',
    title: 'Copley Medal',
    subtitle: `The Royal Society's oldest award · birthplaces · ${min}–${max}`,
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'scientists born here',
    missingText: 'without a known birthplace',
    color: '#a07a12',
    uiColor: '#ad8c24',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Medals',
      forms: ['medal', 'medals'],
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const y of years) bins[y - min]++;
        return bins;
      },
    },

    mountFilters() {},

    view() {
      byPlace = new Map();
      let total = 0;
      for (const r of data.people) {
        const awards = r.aw.filter((a) => a.y >= s.from && a.y <= s.to);
        if (!awards.length) continue;
        total++;
        if (r.p === null) continue;
        const list = byPlace.get(r.p);
        if (list) list.push({ r, awards });
        else byPlace.set(r.p, [{ r, awards }]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((e) => e.r.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const sorted = [...list].sort((a, b) => a.awards[0].y - b.awards[0].y);
      return { sub: `${n} ${plural(n, FORMS)} born here`, html: sorted.map(person).join('') };
    },
  };
}
