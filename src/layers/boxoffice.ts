// Layer: the directors of the 1,000 highest-grossing films worldwide, at their birthplace.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Film {
  r: number; // rank by worldwide gross
  t: string;
  y: number | null;
  g: number; // worldwide gross, $ million
}
interface Director {
  n: string;
  b: number | null; // birth year
  g: 'm' | 'f';
  f: number[]; // indexes into films
  p: number | null; // birthplace index
  img?: string;
  w?: string;
}
interface BoxOfficeData {
  places: Place[];
  films: Film[];
  directors: Director[];
}
interface Entry {
  d: Director;
  films: Film[]; // the director's films that pass the filters
}

type Size = '100' | '250' | '500' | '1000';
const SIZES: { id: Size; label: string }[] = [
  { id: '100', label: 'Top 100' },
  { id: '250', label: 'Top 250' },
  { id: '500', label: 'Top 500' },
  { id: '1000', label: 'Top 1,000' },
];
const FORMS: Forms = ['director', 'directors'];

const usd = (m: number) => (m >= 1000 ? `$${(m / 1000).toFixed(2)}B` : `$${m}M`);

export async function createBoxOfficeLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/boxoffice.json`);
  if (!res.ok) throw new Error(`boxoffice.json: HTTP ${res.status}`);
  const data: BoxOfficeData = await res.json();
  const years = data.films.map((f) => f.y).filter((y): y is number => y !== null);
  const min = Math.min(...years);
  const max = Math.max(...years);

  const s = { from: min, to: max, size: '1000' as Size };
  let byPlace = new Map<number, Entry[]>();

  const filmOk = (f: Film) =>
    f.r <= Number(s.size) && (f.y === null ? s.from === min && s.to === max : f.y >= s.from && f.y <= s.to);

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person({ d, films }: Entry): string {
    const avatar = d.img
      ? `<img src="${esc(d.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(d.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(d.n))}</span>`;
    const total = films.reduce((a, f) => a + f.g, 0);
    const where = [d.b ? `Born ${d.b}` : '', `${films.length} ${plural(films.length, ['film', 'films'])} · ${usd(total)}`]
      .filter(Boolean)
      .join(' · ');
    const list = `<ul class="films">${films
      .map(
        (f) => `<li><span class="films__rank">#${f.r}</span><span>${esc(f.t)}${f.y ? ` <span class="films__year">${f.y}</span>` : ''}</span><span class="films__gross">${usd(f.g)}</span></li>`,
      )
      .join('')}</ul>`;
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(d.n)}</div>
          <div class="person__where">${esc(where)}</div>
          ${list}
          ${d.w ? `<a class="person__link" href="${esc(d.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'boxoffice',
    tab: 'Box office',
    title: 'Highest-grossing films',
    subtitle: 'Top 1,000 worldwide · where the directors were born',
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'directors born here',
    missingText: 'without a known birthplace',
    color: '#b8323a',
    uiColor: '#d9535b',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Released',
      forms: ['film', 'films'],
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const f of data.films) if (f.y !== null && f.r <= Number(s.size)) bins[f.y - min]++;
        return bins;
      },
    },

    mountFilters(el, changed) {
      const render = chipRow(el, 'Films', SIZES, (id) => s.size === id, (id) => {
        s.size = id;
        render();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const d of data.directors) {
        const films = d.f.map((i) => data.films[i]).filter(filmOk);
        if (!films.length) continue;
        total++;
        if (d.p === null) continue;
        const list = byPlace.get(d.p);
        if (list) list.push({ d, films });
        else byPlace.set(d.p, [{ d, films }]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((e) => e.d.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      // A film two directors from here share counts once.
      const films = new Set(list.flatMap((e) => e.films));
      const gross = [...films].reduce((a, f) => a + f.g, 0);
      const sorted = [...list].sort((a, b) => a.films[0].r - b.films[0].r);
      return {
        sub: `${n} ${plural(n, FORMS)} · ${films.size} ${plural(films.size, ['film', 'films'])} · ${usd(gross)} worldwide`,
        html: sorted.map(person).join(''),
      };
    },
  };
}
