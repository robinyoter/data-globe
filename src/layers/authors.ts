// Layer: best-selling fiction authors (estimated sales >= 100 million) at their birthplace.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Author {
  id: string;
  n: string;
  min: number | null; // estimated copies sold, millions
  max: number | null;
  lang: string; // original language
  works: string; // genre and/or major works
  books: string;
  nat: string;
  b: number | null; // birth year
  p: number | null; // birthplace index
  img?: string;
  w?: string;
}
interface AuthorsData {
  places: Place[];
  authors: Author[];
}

type Lang = 'all' | 'en' | 'ja' | 'other';
const LANGS: { id: Lang; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'en', label: 'English' },
  { id: 'ja', label: 'Japanese' },
  { id: 'other', label: 'Other' },
];
const FORMS: Forms = ['author', 'authors'];

const num = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
/** Millions of copies -> "2–4 billion" / "500–800 million". */
function copies(min: number | null, max: number | null): string {
  const lo = min ?? max ?? 0;
  const hi = max ?? lo;
  const big = hi >= 1000;
  const f = (v: number) => num.format(big ? v / 1000 : v);
  const unit = big ? 'billion' : 'million';
  return lo === hi ? `${f(hi)} ${unit}` : `${f(lo)}–${f(hi)} ${unit}`;
}

export async function createAuthorsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/authors.json`);
  if (!res.ok) throw new Error(`authors.json: HTTP ${res.status}`);
  const data: AuthorsData = await res.json();

  const years = data.authors.map((a) => a.b).filter((y): y is number => y !== null);
  const min = Math.min(...years);
  const max = Math.max(...years);
  const s = { from: min, to: max, lang: 'all' as Lang };
  let byPlace = new Map<number, Author[]>();

  const langOk = (a: Author) =>
    s.lang === 'all' ||
    (s.lang === 'en' && a.lang === 'English') ||
    (s.lang === 'ja' && a.lang === 'Japanese') ||
    (s.lang === 'other' && a.lang !== 'English' && a.lang !== 'Japanese');
  // Authors without a known birth year stay visible unless the range is narrowed.
  const yearOk = (a: Author) => (a.b === null ? s.from === min && s.to === max : a.b >= s.from && a.b <= s.to);

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person(a: Author): string {
    const avatar = a.img
      ? `<img src="${esc(a.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(a.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(a.n))}</span>`;
    const lang = a.lang;
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(a.n)}</div>
          ${a.b ? `<div class="person__where">Born ${a.b}</div>` : ''}
          <div class="person__prize">
            <span class="tag">${copies(a.min, a.max)} copies · ${esc(lang)}</span>
            ${a.works ? `<p class="person__why">${esc(a.works)}</p>` : ''}
          </div>
          ${a.w ? `<a class="person__link" href="${esc(a.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'authors',
    tab: 'Authors',
    title: 'Best-selling fiction authors',
    subtitle: '100 million copies or more · birthplaces',
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'authors born here',
    missingText: 'without a known birthplace',
    // Third hue (green), stepped dark enough for >= 3:1 on the paper map. Layers never
    // share the screen, and the switcher names them, so near-orange CVD is not an issue.
    color: '#148a62',
    uiColor: '#199e70',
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
        for (const a of data.authors) if (a.b !== null && langOk(a)) bins[a.b - min]++;
        return bins;
      },
    },

    mountFilters(el, changed) {
      const render = chipRow(el, 'Original language', LANGS, (id) => s.lang === id, (id) => {
        s.lang = id;
        render();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const a of data.authors) {
        if (!langOk(a) || !yearOk(a)) continue;
        total++;
        if (a.p === null) continue;
        const list = byPlace.get(a.p);
        if (list) list.push(a);
        else byPlace.set(a.p, [a]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((x, y) => x + y, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((a) => a.n),

    card(place) {
      const list = [...(byPlace.get(place) ?? [])].sort((a, b) => (b.max ?? 0) - (a.max ?? 0));
      const n = list.length;
      const sub = `${n} ${plural(n, FORMS)} born here`;
      return { sub, html: list.map(person).join('') };
    },
  };
}
