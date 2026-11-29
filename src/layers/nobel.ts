// Layer: birthplaces of Nobel laureates, 1901 to the latest award year.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

type Cat = 'phy' | 'che' | 'med' | 'lit' | 'pea' | 'eco';
type Who = 'all' | 'female' | 'male' | 'org';

interface Prize {
  y: number;
  c: Cat;
  m: string; // motivation
  s: string; // portion, e.g. "1/3"
  st?: string; // "declined" | "restricted"
}
interface Laureate {
  id: string;
  n: string;
  g: string; // male | female | org
  b: number | null; // birth / founding year
  bp: number | null; // birth / founding place index
  pr: Prize[];
  img?: string;
  w?: string;
}
interface NobelData {
  places: Place[];
  laureates: Laureate[];
}

const CATS: { id: Cat; label: string }[] = [
  { id: 'phy', label: 'Physics' },
  { id: 'che', label: 'Chemistry' },
  { id: 'med', label: 'Medicine' },
  { id: 'lit', label: 'Literature' },
  { id: 'pea', label: 'Peace' },
  { id: 'eco', label: 'Economics' },
];
const CAT_LABEL = Object.fromEntries(CATS.map((c) => [c.id, c.label])) as Record<Cat, string>;
const WHO: { id: Who; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'female', label: 'Women' },
  { id: 'male', label: 'Men' },
  { id: 'org', label: 'Organizations' },
];
const FORMS: Forms = ['laureate', 'laureates'];

interface Entry {
  l: Laureate;
  prizes: Prize[]; // prizes matching the filter
}

export async function createNobelLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/nobel.json`);
  if (!res.ok) throw new Error(`nobel.json: HTTP ${res.status}`);
  const data: NobelData = await res.json();

  let min = Infinity;
  let max = -Infinity;
  for (const l of data.laureates)
    for (const p of l.pr) {
      min = Math.min(min, p.y);
      max = Math.max(max, p.y);
    }

  const s = { from: min, to: max, cats: new Set<Cat>(CATS.map((c) => c.id)), who: 'all' as Who };
  let byPlace = new Map<number, Entry[]>();

  const whoMatches = (l: Laureate) => s.who === 'all' || l.g === s.who;

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person({ l, prizes }: Entry): string {
    const avatar = l.img
      ? `<img src="${esc(l.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(l.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(l.n))}</span>`;
    const lines = prizes
      .map((p) => {
        const status =
          p.st === 'declined' ? ' · declined'
          : p.st === 'restricted' ? ' · could not accept'
          : '';
        return `<div class="person__prize">
            <span class="tag">${CAT_LABEL[p.c]} · ${p.y}${p.s !== '1' ? ` · ${p.s}` : ''}${status}</span>
            ${p.m ? `<p class="person__why">${esc(p.m)}</p>` : ''}
          </div>`;
      })
      .join('');
    const born = l.g === 'org' ? 'Founded' : 'Born';
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(l.n)}</div>
          ${l.b ? `<div class="person__where">${born} ${l.b}</div>` : ''}
          ${lines}
          ${l.w ? `<a class="person__link" href="${esc(l.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'nobel',
    tab: 'Nobel',
    title: 'Nobel laureates',
    subtitle: `Birthplaces · ${min}–${max}`,
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'laureates born here',
    missingText: 'without a known birthplace',
    color: '#d95926',
    uiColor: '#d95926',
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
        for (const l of data.laureates) {
          if (!whoMatches(l)) continue;
          for (const p of l.pr) if (s.cats.has(p.c)) bins[p.y - min]++;
        }
        return bins;
      },
    },

    mountFilters(el, changed) {
      const renders: (() => void)[] = [];
      const rerender = () => renders.forEach((r) => r());
      renders.push(
        chipRow(el, 'Field', CATS, (id) => s.cats.has(id), (id, e) => {
          if (e.altKey || e.ctrlKey || e.metaKey) s.cats = new Set([id]); // isolate
          else if (s.cats.has(id)) {
            if (s.cats.size === 1) s.cats = new Set(CATS.map((c) => c.id)); // never empty
            else s.cats.delete(id);
          } else s.cats.add(id);
          rerender();
          changed();
        }),
        chipRow(el, 'Who', WHO, (id) => s.who === id, (id) => {
          s.who = id;
          rerender();
          changed();
        }),
      );
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const l of data.laureates) {
        if (!whoMatches(l)) continue;
        const prizes = l.pr.filter((p) => s.cats.has(p.c) && p.y >= s.from && p.y <= s.to);
        if (!prizes.length) continue;
        total++;
        if (l.bp === null) continue;
        const list = byPlace.get(l.bp);
        if (list) list.push({ l, prizes });
        else byPlace.set(l.bp, [{ l, prizes }]);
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
      const sorted = [...entries].sort((a, b) => a.prizes[0].y - b.prizes[0].y);
      return { sub, html: sorted.map(person).join('') };
    },
  };
}
