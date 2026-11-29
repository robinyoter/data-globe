// Layer: UNESCO World Heritage cultural (and mixed cultural-natural) sites.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

type Region = 'eur' | 'asia' | 'lat' | 'afr' | 'arab';
interface Site {
  n: string;
  y: number | null; // year inscribed
  t: 'c' | 'm'; // cultural / mixed
  r: Region;
  dg: 0 | 1; // on the List of World Heritage in Danger
  id: number; // whc.unesco.org/en/list/<id>
  s: string[]; // states parties
  d: string; // short description
  p: number;
}
interface UnescoData {
  places: Place[];
  sites: Site[];
}

const REGIONS: { id: Region | 'all'; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'eur', label: 'Europe & N. America' },
  { id: 'asia', label: 'Asia & Pacific' },
  { id: 'lat', label: 'Latin America' },
  { id: 'arab', label: 'Arab States' },
  { id: 'afr', label: 'Africa' },
];
type Kind = 'all' | 'c' | 'm' | 'danger';
const KINDS: { id: Kind; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'c', label: 'Cultural' },
  { id: 'm', label: 'Cultural & natural' },
  { id: 'danger', label: 'In danger' },
];
const FORMS: Forms = ['site', 'sites'];

export async function createUnescoLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/unesco.json`);
  if (!res.ok) throw new Error(`unesco.json: HTTP ${res.status}`);
  const data: UnescoData = await res.json();
  const years = data.sites.map((x) => x.y).filter((y): y is number => y !== null);
  const min = Math.min(...years);
  const max = Math.max(...years);
  const s = { from: min, to: max, region: 'all' as Region | 'all', kind: 'all' as Kind };
  let byPlace = new Map<number, Site[]>();

  const kept = (x: Site) =>
    (s.region === 'all' || x.r === s.region) &&
    (s.kind === 'all' || (s.kind === 'danger' ? x.dg === 1 : x.t === s.kind));

  function row(x: Site): string {
    const tags = [
      `<span class="tag">${x.t === 'm' ? 'Cultural & natural' : 'Cultural'} · ${x.y ?? '?'}</span>`,
      x.dg ? `<span class="tag">In danger</span>` : '',
    ].join(' ');
    return `<li class="company company--plain">
        <div class="person__body">
          <div class="person__name">${esc(x.n)}</div>
          ${x.s.length > 1 ? `<div class="person__where">${esc(x.s.join(', '))}</div>` : ''}
          <div class="person__prize">${tags}${x.d ? `<p class="person__why">${esc(x.d)}</p>` : ''}</div>
          <a class="person__link" href="https://whc.unesco.org/en/list/${x.id}" target="_blank" rel="noopener">UNESCO ↗</a>
        </div>
      </li>`;
  }

  return {
    id: 'unesco',
    tab: 'UNESCO',
    title: 'UNESCO World Heritage',
    subtitle: 'Cultural sites',
    forms: FORMS,
    placeForms: ['location', 'locations'],
    topTitle: 'Countries',
    legend: 'sites here',
    missingText: 'without a location',
    color: '#00806a',
    uiColor: '#14a089',
    places: data.places,

    timeline: {
      min,
      max,
      label: 'Inscribed',
      forms: FORMS,
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const x of data.sites) if (x.y !== null && kept(x)) bins[x.y - min]++;
        return bins;
      },
    },

    mountFilters(el, changed) {
      const renders: (() => void)[] = [];
      const rerender = () => renders.forEach((r) => r());
      renders.push(
        chipRow(el, 'Region', REGIONS, (id) => s.region === id, (id) => {
          s.region = id;
          rerender();
          changed();
        }),
        chipRow(el, 'Type', KINDS, (id) => s.kind === id, (id) => {
          s.kind = id;
          rerender();
          changed();
        }),
      );
    },

    view() {
      byPlace = new Map();
      let total = 0;
      for (const x of data.sites) {
        if (!kept(x) || (x.y !== null && (x.y < s.from || x.y > s.to))) continue;
        total++;
        const list = byPlace.get(x.p);
        if (list) list.push(x);
        else byPlace.set(x.p, [x]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, v.length]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: total - onMap };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((x) => x.n),

    card(place) {
      const list = byPlace.get(place) ?? [];
      const n = list.length;
      return { sub: `${n} ${plural(n, FORMS)}`, html: list.map(row).join('') };
    },
  };
}
