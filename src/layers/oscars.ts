// Layer: Academy Award winners for acting and directing, at their birthplace.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

type Cat = 'actor' | 'actress' | 'sactor' | 'sactress' | 'director';

interface Win {
  c: Cat;
  y: number; // ceremony year
  f: string | null; // film
}
interface Winner {
  n: string;
  g: 'm' | 'f';
  b: number | null; // birth year
  p: number | null; // birthplace index
  aw: Win[];
  img?: string;
  w?: string;
}
interface OscarsData {
  places: Place[];
  people: Winner[];
}

const CATS: { id: Cat; label: string }[] = [
  { id: 'actor', label: 'Actor' },
  { id: 'actress', label: 'Actress' },
  { id: 'sactor', label: 'Supporting actor' },
  { id: 'sactress', label: 'Supporting actress' },
  { id: 'director', label: 'Director' },
];
const CAT_LABEL: Record<Cat, string> = {
  actor: 'Best Actor',
  actress: 'Best Actress',
  sactor: 'Best Supporting Actor',
  sactress: 'Best Supporting Actress',
  director: 'Best Director',
};
const FORMS: Forms = ['winner', 'winners'];

interface Entry {
  l: Winner;
  wins: Win[]; // wins matching the filter
}

export async function createOscarsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/oscars.json`);
  if (!res.ok) throw new Error(`oscars.json: HTTP ${res.status}`);
  const data: OscarsData = await res.json();

  let min = Infinity;
  let max = -Infinity;
  for (const l of data.people)
    for (const a of l.aw) {
      min = Math.min(min, a.y);
      max = Math.max(max, a.y);
    }

  const s = { from: min, to: max, cats: new Set<Cat>(CATS.map((c) => c.id)) };
  let byPlace = new Map<number, Entry[]>();

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person({ l, wins }: Entry): string {
    const avatar = l.img
      ? `<img src="${esc(l.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(l.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(l.n))}</span>`;
    const lines = wins
      .map(
        (a) => `<div class="person__prize">
            <span class="tag">${CAT_LABEL[a.c]} · ${a.y}</span>
            ${a.f ? `<p class="person__why"><i>${esc(a.f)}</i></p>` : ''}
          </div>`,
      )
      .join('');
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(l.n)}</div>
          ${l.b ? `<div class="person__where">Born ${l.b}</div>` : ''}
          ${lines}
          ${l.w ? `<a class="person__link" href="${esc(l.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'oscars',
    tab: 'Oscars',
    title: 'Oscar winners',
    subtitle: `Birthplaces · ${min}–${max}`,
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'winners born here',
    missingText: 'without a known birthplace',
    color: '#a8459c',
    uiColor: '#c565b8',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Awards',
      forms: ['award', 'awards'],
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const l of data.people) for (const a of l.aw) if (s.cats.has(a.c)) bins[a.y - min]++;
        return bins;
      },
    },

    mountFilters(el, changed) {
      const render = chipRow(el, 'Category', CATS, (id) => s.cats.has(id), (id, e) => {
        if (e.altKey || e.ctrlKey || e.metaKey) s.cats = new Set([id]); // isolate
        else if (s.cats.has(id)) {
          if (s.cats.size === 1) s.cats = new Set(CATS.map((c) => c.id)); // never empty
          else s.cats.delete(id);
        } else s.cats.add(id);
        render();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const l of data.people) {
        const wins = l.aw.filter((a) => s.cats.has(a.c) && a.y >= s.from && a.y <= s.to);
        if (!wins.length) continue;
        total++;
        if (l.p === null) continue;
        const list = byPlace.get(l.p);
        if (list) list.push({ l, wins });
        else byPlace.set(l.p, [{ l, wins }]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((e) => e.l.n),

    card(place) {
      const entries = byPlace.get(place) ?? [];
      const n = entries.length;
      const sub = `${n} ${plural(n, FORMS)} born here`;
      const sorted = [...entries].sort((a, b) => a.wins[0].y - b.wins[0].y);
      return { sub, html: sorted.map(person).join('') };
    },
  };
}
