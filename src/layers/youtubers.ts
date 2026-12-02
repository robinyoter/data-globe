// Layer: the 380 most-subscribed YouTubers with a known birthplace (people, not brands or music artists).

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface YouTuber {
  r: number; // rank by subscribers
  n: string;
  s: number; // subscribers of their biggest channel
  ch: string; // YouTube channel id
  b: number | null; // birth year
  g: 'm' | 'f';
  p: number | null; // birthplace index
  img?: string;
  w?: string;
}
interface YouTubersData {
  generated: string;
  places: Place[];
  youtubers: YouTuber[];
}

type Size = '50' | '150' | '380';
const SIZES: { id: Size; label: string }[] = [
  { id: '50', label: 'Top 50' },
  { id: '150', label: 'Top 150' },
  { id: '380', label: 'Top 380' },
];
const FORMS: Forms = ['YouTuber', 'YouTubers'];
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });

export async function createYouTubersLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/youtubers.json`);
  if (!res.ok) throw new Error(`youtubers.json: HTTP ${res.status}`);
  const data: YouTubersData = await res.json();
  const all = [...data.youtubers].sort((a, b) => a.r - b.r);
  const s = { size: '380' as Size };
  let byPlace = new Map<number, YouTuber[]>();

  const kept = (y: YouTuber) => y.r <= Number(s.size);
  const initials = (name: string) =>
    name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

  function person(y: YouTuber): string {
    const avatar = y.img
      ? `<img src="${esc(y.img)}" alt="" loading="lazy" referrerpolicy="no-referrer" class="avatar" data-initials="${esc(initials(y.n))}">`
      : `<span class="avatar avatar--empty">${esc(initials(y.n))}</span>`;
    const links = [
      `<a class="person__link" href="https://www.youtube.com/channel/${esc(y.ch)}" target="_blank" rel="noopener">YouTube ↗</a>`,
      y.w ? `<a class="person__link" href="${esc(y.w)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : '',
    ].join(' ');
    return `<li class="person">
        ${avatar}
        <div class="person__body">
          <div class="person__name">${esc(y.n)}</div>
          <div class="person__where">#${y.r} · ${compact.format(y.s)} subscribers${y.b ? ` · born ${y.b}` : ''}</div>
          ${links}
        </div>
      </li>`;
  }

  return {
    id: 'youtubers',
    tab: 'YouTubers',
    title: 'Most-subscribed YouTubers',
    subtitle: 'Top 380 people · no brands or music artists · birthplaces',
    forms: FORMS,
    placeForms: ['birthplace', 'birthplaces'],
    topTitle: 'Countries of birth',
    legend: 'YouTubers born here',
    missingText: 'without a known birthplace',
    color: '#c4302b',
    uiColor: '#e0524c',
    places: data.places,

    mountFilters(el, changed) {
      const render = chipRow(el, 'How many', SIZES, (id) => s.size === id, (id) => {
        s.size = id;
        render();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const y of all) {
        if (!kept(y)) continue;
        total++;
        if (y.p === null) continue;
        const list = byPlace.get(y.p);
        if (list) list.push(y);
        else byPlace.set(y.p, [y]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((y) => y.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      const subs = list.reduce((a, y) => a + y.s, 0);
      return { sub: `${n} ${plural(n, FORMS)} born here · ${compact.format(subs)} subscribers`, html: list.map(person).join('') };
    },
  };
}
