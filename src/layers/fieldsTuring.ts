// Layer: Fields Medal and Turing Award laureates, at their birthplace.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

type Prize = 'fields' | 'turing';

interface Award {
  c: Prize;
  y: number;
  m: string; // citation
}
interface Laureate {
  n: string;
  g: 'm' | 'f';
  b: number | null; // birth year
  p: number | null; // birthplace index
  aw: Award[];
  img?: string;
  w?: string;
}
interface FieldsTuringData {
  places: Place[];
  people: Laureate[];
}

const PRIZES: { id: Prize; label: string }[] = [
  { id: 'fields', label: 'Fields Medal' },
  { id: 'turing', label: 'Turing Award' },
];
const PRIZE_LABEL = Object.fromEntries(PRIZES.map((p) => [p.id, p.label])) as Record<Prize, string>;
const FORMS: Forms = ['laureate', 'laureates'];

interface Entry {
  l: Laureate;
  awards: Award[]; // awards matching the filter
}

export async function createFieldsTuringLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/fields_turing.json`);
  if (!res.ok) throw new Error(`fields_turing.json: HTTP ${res.status}`);
  const data: FieldsTuringData = await res.json();

  let min = Infinity;
  let max = -Infinity;
  for (const l of data.people)
    for (const a of l.aw) {
      min = Math.min(min, a.y);
      max = Math.max(max, a.y);
    }

  const s = { from: min, to: max, prizes: new Set<Prize>(PRIZES.map((p) => p.id)) };
  let byPlace = new Map<number, Entry[]>();

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person({ l, awards }: Entry): string {
    const avatar = l.img
      ? `<img src="${esc(l.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(l.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(l.n))}</span>`;
    const lines = awards
      .map(
        (a) => `<div class="person__prize">
            <span class="tag">${PRIZE_LABEL[a.c]} · ${a.y}</span>
            ${a.m ? `<p class="person__why">${esc(a.m)}</p>` : ''}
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
    id: 'fields-turing',
    tab: 'Fields & Turing',
    title: 'Fields Medal & Turing Award',
    subtitle: `Birthplaces · ${min}–${max}`,
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'laureates born here',
    missingText: 'without a known birthplace',
    color: '#62840e',
    uiColor: '#7c9a1c',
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
        for (const l of data.people) for (const a of l.aw) if (s.prizes.has(a.c)) bins[a.y - min]++;
        return bins;
      },
    },

    mountFilters(el, changed) {
      const render = chipRow(el, 'Prize', PRIZES, (id) => s.prizes.has(id), (id, e) => {
        if (e.altKey || e.ctrlKey || e.metaKey) s.prizes = new Set([id]); // isolate
        else if (s.prizes.has(id)) {
          if (s.prizes.size === 1) s.prizes = new Set(PRIZES.map((p) => p.id)); // never empty
          else s.prizes.delete(id);
        } else s.prizes.add(id);
        render();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const l of data.people) {
        const awards = l.aw.filter((a) => s.prizes.has(a.c) && a.y >= s.from && a.y <= s.to);
        if (!awards.length) continue;
        total++;
        if (l.p === null) continue;
        const list = byPlace.get(l.p);
        if (list) list.push({ l, awards });
        else byPlace.set(l.p, [{ l, awards }]);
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
      const sorted = [...entries].sort((a, b) => a.awards[0].y - b.awards[0].y);
      return { sub, html: sorted.map(person).join('') };
    },
  };
}
