// Layer: chess grandmasters (FIDE title since 1950) and the world champions, at their birthplace.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

type Who = 'all' | 'women' | 'champions' | 'wchampions';

interface Player {
  n: string;
  b: number | null; // birth year
  t: number | null; // year of the GM title
  f: string; // federation when the title was awarded
  g: 'm' | 'f';
  p: number | null; // birthplace index
  ch?: 'w' | 'ww'; // world champion / women's world champion
  cy?: string; // years as champion
  ng?: 1; // a champion who never held the GM title
  w?: string; // Wikipedia
  fid?: string; // FIDE ID
  img?: string;
}
interface ChessData {
  places: Place[];
  people: Player[];
}

const WHO: { id: Who; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'women', label: 'Women' },
  { id: 'champions', label: 'World champions' },
  { id: 'wchampions', label: "Women's world champions" },
];
const FORMS: Forms = ['player', 'players'];

export async function createChessLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/chess.json`);
  if (!res.ok) throw new Error(`chess.json: HTTP ${res.status}`);
  const data: ChessData = await res.json();
  const years = data.people.map((c) => c.b).filter((y): y is number => y !== null);
  const min = Math.min(...years);
  const max = Math.max(...years);

  const s = { from: min, to: max, who: 'all' as Who };
  let byPlace = new Map<number, Player[]>();

  const kept = (c: Player) =>
    s.who === 'all' ||
    (s.who === 'women' && c.g === 'f') ||
    (s.who === 'champions' && c.ch === 'w') ||
    (s.who === 'wchampions' && c.ch === 'ww');
  const yearOk = (c: Player) => (c.b === null ? s.from === min && s.to === max : c.b >= s.from && c.b <= s.to);

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person(c: Player): string {
    const avatar = c.img
      ? `<img src="${esc(c.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(c.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(c.n))}</span>`;
    const where = [c.b ? `Born ${c.b}` : '', c.f].filter(Boolean).join(' · ');
    const tags = [
      c.ch ? `<span class="tag">${c.ch === 'w' ? 'World champion' : "Women's world champion"} ${esc(c.cy ?? '')}</span>` : '',
      c.t ? `<span class="tag">Grandmaster ${c.t}</span>` : '',
    ].join(' ');
    const links = [
      c.w ? `<a class="person__link" href="${esc(c.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : '',
      c.fid ? `<a class="person__link" href="https://ratings.fide.com/profile/${esc(c.fid)}" target="_blank" rel="noopener">FIDE ↗</a>` : '',
    ].join(' ');
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(c.n)}</div>
          <div class="person__where">${esc(where)}</div>
          <div class="person__prize">${tags}</div>
          ${links}
        </div>
      </li>`;
  }

  return {
    id: 'chess',
    tab: 'Chess',
    title: 'Chess grandmasters',
    subtitle: 'Birthplaces · FIDE title since 1950',
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'players born here',
    missingText: 'without a known birthplace',
    color: '#6a3aa0',
    uiColor: '#9a63d1',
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
        for (const c of data.people) if (c.b !== null && kept(c)) bins[c.b - min]++;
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
      for (const c of data.people) {
        if (!kept(c) || !yearOk(c)) continue;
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
      const champs = list.filter((c) => c.ch).length;
      const sub = `${n} ${plural(n, FORMS)} born here${champs ? ` · ${champs} world ${plural(champs, ['champion', 'champions'])}` : ''}`;
      // World champions first, then by birth year.
      const sorted = [...list].sort((a, b) => Number(!a.ch) - Number(!b.ch) || (a.b ?? 9999) - (b.b ?? 9999));
      return { sub, html: sorted.map(person).join('') };
    },
  };
}
