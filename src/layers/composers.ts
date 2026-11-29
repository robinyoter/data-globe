// Layer: classical composers from the Middle Ages to the end of the Romantic era, at their birthplace.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

type Era = 'medieval' | 'renaissance' | 'baroque' | 'classical' | 'romantic';
type Who = 'all' | 'key';

interface Composer {
  n: string;
  b: number; // birth year (approximate for the early ones)
  d: number | null; // death year
  e: Era[]; // eras on the timeline (two for a career across both)
  k: 0 | 1; // bold on the source timeline: the best known
  g: 'm' | 'f';
  p: number | null; // birthplace index
  img?: string;
  w?: string | null;
}
interface ComposersData {
  places: Place[];
  people: Composer[];
}

const ERAS: { id: Era; label: string }[] = [
  { id: 'medieval', label: 'Medieval' },
  { id: 'renaissance', label: 'Renaissance' },
  { id: 'baroque', label: 'Baroque' },
  { id: 'classical', label: 'Classical' },
  { id: 'romantic', label: 'Romantic' },
];
const ERA_LABEL = Object.fromEntries(ERAS.map((e) => [e.id, e.label])) as Record<Era, string>;
const WHO: { id: Who; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'key', label: 'Best known' },
];
const FORMS: Forms = ['composer', 'composers'];

export async function createComposersLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/composers.json`);
  if (!res.ok) throw new Error(`composers.json: HTTP ${res.status}`);
  const data: ComposersData = await res.json();
  const min = Math.min(...data.people.map((c) => c.b));
  const max = Math.max(...data.people.map((c) => c.b));

  const s = { from: min, to: max, eras: new Set<Era>(ERAS.map((e) => e.id)), who: 'all' as Who };
  let byPlace = new Map<number, Composer[]>();

  const kept = (c: Composer) => c.e.some((e) => s.eras.has(e)) && (s.who === 'all' || c.k === 1);

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person(c: Composer): string {
    const avatar = c.img
      ? `<img src="${esc(c.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(c.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(c.n))}</span>`;
    const life = `${c.b}–${c.d ?? '?'}`;
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(c.n)}</div>
          <div class="person__where">${life}</div>
          <div class="person__prize">${c.e.map((e) => `<span class="tag">${ERA_LABEL[e]}</span>`).join(' ')}</div>
          ${c.w ? `<a class="person__link" href="${esc(c.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'composers',
    tab: 'Composers',
    title: 'Classical composers',
    subtitle: `Birthplaces · ${min}–${max}`,
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'composers born here',
    missingText: 'without a known birthplace',
    color: '#2f5d9e',
    uiColor: '#5a86cc',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Born',
      forms: FORMS,
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const c of data.people) if (kept(c)) bins[c.b - min]++;
        return bins;
      },
    },

    mountFilters(el, changed) {
      const renders: (() => void)[] = [];
      const rerender = () => renders.forEach((r) => r());
      renders.push(
        chipRow(el, 'Era', ERAS, (id) => s.eras.has(id), (id, e) => {
          if (e.altKey || e.ctrlKey || e.metaKey) s.eras = new Set([id]); // isolate
          else if (s.eras.has(id)) {
            if (s.eras.size === 1) s.eras = new Set(ERAS.map((x) => x.id)); // never empty
            else s.eras.delete(id);
          } else s.eras.add(id);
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
      for (const c of data.people) {
        if (!kept(c) || c.b < s.from || c.b > s.to) continue;
        total++;
        if (c.p === null) continue;
        const list = byPlace.get(c.p);
        if (list) list.push(c);
        else byPlace.set(c.p, [c]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((c) => c.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const sub = `${n} ${plural(n, FORMS)} born here`;
      return { sub, html: [...list].sort((a, b) => a.b - b.b).map(person).join('') };
    },
  };
}
