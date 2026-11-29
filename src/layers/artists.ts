// Layer: the most streamed artists on Spotify, where they were born (solo) or formed (groups).

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface Artist {
  r: number; // rank by all-time streams
  n: string;
  s: number; // all-time streams, millions
  d: number; // daily streams, millions
  g: 'person' | 'group';
  b: number | null; // birth / formation year
  p: number | null; // place index
  img?: string;
  w?: string;
}
interface ArtistsData {
  generated: string;
  places: Place[];
  artists: Artist[];
}

type Size = '100' | '250' | '500';
type Kind = 'all' | 'person' | 'group';
const SIZES: { id: Size; label: string }[] = [
  { id: '100', label: 'Top 100' },
  { id: '250', label: 'Top 250' },
  { id: '500', label: 'Top 500' },
];
const KINDS: { id: Kind; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'person', label: 'Solo' },
  { id: 'group', label: 'Groups' },
];
const FORMS: Forms = ['artist', 'artists'];

const num = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
/** Millions of streams -> "144.9 billion" / "850 million". */
function streams(m: number): string {
  return m >= 1000 ? `${num.format(m / 1000)} billion` : `${num.format(Math.round(m))} million`;
}

export async function createArtistsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/artists.json`);
  if (!res.ok) throw new Error(`artists.json: HTTP ${res.status}`);
  const data: ArtistsData = await res.json();
  const all = [...data.artists].sort((a, b) => a.r - b.r);

  const years = all.map((a) => a.b).filter((y): y is number => y !== null);
  const min = Math.min(...years);
  const max = Math.max(...years);
  const s = { from: min, to: max, size: String(Math.min(500, all.length)) as Size, kind: 'all' as Kind };
  let byPlace = new Map<number, Artist[]>();

  const kept = (a: Artist) => a.r <= Number(s.size) && (s.kind === 'all' || a.g === s.kind);
  // Artists without a known year stay visible unless the range is narrowed.
  const yearOk = (a: Artist) => (a.b === null ? s.from === min && s.to === max : a.b >= s.from && a.b <= s.to);

  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function row(a: Artist): string {
    const avatar = a.img
      ? `<img src="${esc(a.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(a.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(a.n))}</span>`;
    const year = a.b ? (a.g === 'group' ? `Formed ${a.b}` : `Born ${a.b}`) : a.g === 'group' ? 'Group' : '';
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(a.n)}</div>
          ${year ? `<div class="person__where">${year}</div>` : ''}
          <div class="person__prize">
            <span class="tag">#${a.r} · ${streams(a.s)} streams</span>
            <p class="person__why">${streams(a.d)} a day</p>
          </div>
          ${a.w ? `<a class="person__link" href="${esc(a.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ''}
        </div>
      </li>`;
  }

  return {
    id: 'artists',
    tab: 'Spotify',
    title: 'Most-streamed on Spotify',
    subtitle: 'All-time streams · where born or formed',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Countries',
    legend: 'artists born (groups formed) here',
    missingText: 'without a known birthplace',
    color: '#6250d6',
    uiColor: '#9085e9',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Born or formed',
      forms: FORMS,
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const a of all) if (a.b !== null && kept(a)) bins[a.b - min]++;
        return bins;
      },
    },

    mountFilters(el, changed) {
      const renders: (() => void)[] = [];
      const rerender = () => renders.forEach((r) => r());
      renders.push(
        chipRow(el, 'How many', SIZES, (id) => s.size === id, (id) => {
          s.size = id;
          rerender();
          changed();
        }),
        chipRow(el, 'Who', KINDS, (id) => s.kind === id, (id) => {
          s.kind = id;
          rerender();
          changed();
        }),
      );
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const a of all) {
        if (!kept(a) || !yearOk(a)) continue;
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
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const total = list.reduce((x, a) => x + a.s, 0);
      return { sub: `${n} ${plural(n, FORMS)} · ${streams(total)} streams combined`, html: list.map(row).join('') };
    },
  };
}
