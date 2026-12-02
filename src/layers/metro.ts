// Layer: the world's metro systems at their city. The dot size is the length of the city's
// metro in km, across all its systems.

import { esc } from '../ui/dom';
import { plural, pointsFrom, type Forms, type Layer, type Place } from './types';

interface System {
  n: string;
  w: string; // Wikipedia article
  o: number; // year opened
  x?: number; // year last expanded
  st: number; // stations
  km: number; // length
  rd?: number; // riders a year, millions
  ry?: number; // year of the riders figure
  p: number | null; // city index
}
interface MetroData {
  generated: string;
  places: Place[];
  systems: System[];
}

const FORMS: Forms = ['km', 'km'];
const STATIONS: Forms = ['station', 'stations'];
const SYSTEMS: Forms = ['system', 'systems'];
const num = new Intl.NumberFormat('en-US');
const one = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });

export async function createMetroLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/metro.json`);
  if (!res.ok) throw new Error(`metro.json: HTTP ${res.status}`);
  const data: MetroData = await res.json();
  const all = [...data.systems].sort((a, b) => b.km - a.km);
  const min = Math.min(...all.map((m) => m.o));
  const max = Math.max(...all.map((m) => m.o));

  const s = { from: min, to: max };
  let byPlace = new Map<number, System[]>();

  const km = (list: System[]) => list.reduce((a, m) => a + m.km, 0);
  const stations = (list: System[]) => list.reduce((a, m) => a + m.st, 0);

  function row(m: System): string {
    const years = `Opened ${m.o}${m.x ? ` · extended ${m.x}` : ''}`;
    return `<li class="company company--plain">
        <div class="person__body">
          <div class="person__name">${esc(m.n)}</div>
          <div class="person__where">${one.format(m.km)} km · ${num.format(m.st)} ${plural(m.st, STATIONS)} · ${years}</div>
          ${m.rd ? `<div class="person__where">${one.format(m.rd)} million rides a year (${m.ry})</div>` : ''}
          <a class="person__link" href="https://en.wikipedia.org/wiki/${esc(encodeURIComponent(m.w.replace(/ /g, '_')))}" target="_blank" rel="noopener">Wikipedia ↗</a>
        </div>
      </li>`;
  }

  return {
    id: 'metro',
    tab: 'Metro systems',
    title: 'Metro systems',
    subtitle: `${all.length} systems in service · dot size is the length in km`,
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Length by country, km',
    legend: 'km of metro in the city',
    missingText: 'without a city',
    color: '#2f7d3a',
    uiColor: '#4fa85a',
    places: data.places,
    sizeScale: 1 / 3,
    legendSizes: [10, 100, 500],

    timeline: {
      min,
      max,
      label: 'Opened',
      forms: SYSTEMS,
      range: () => [s.from, s.to],
      setRange(from, to) {
        s.from = from;
        s.to = to;
      },
      bins() {
        const bins = new Array(max - min + 1).fill(0);
        for (const m of all) bins[m.o - min]++;
        return bins;
      },
    },

    mountFilters() {},

    view() {
      byPlace = new Map();
      let missing = 0;
      for (const m of all) {
        if (m.o < s.from || m.o > s.to) continue;
        if (m.p === null) {
          missing += Math.round(m.km);
          continue;
        }
        const list = byPlace.get(m.p);
        if (list) list.push(m);
        else byPlace.set(m.p, [m]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, Math.max(1, Math.round(km(v)))]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((m) => m.n),
    tooltipCount: (place) => {
      const list = byPlace.get(place) ?? [];
      const st = stations(list);
      return `${num.format(Math.round(km(list)))} km · ${num.format(st)} ${plural(st, STATIONS)}`;
    },

    card(place) {
      const list = byPlace.get(place) ?? [];
      const st = stations(list);
      return {
        sub: `${list.length} ${plural(list.length, SYSTEMS)} · ${num.format(Math.round(km(list)))} km · ${num.format(st)} ${plural(st, STATIONS)}`,
        html: list.map(row).join(''),
      };
    },
  };
}
