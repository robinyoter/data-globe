// Layer: the 100 cities with the most international visitors (Euromonitor 2018). Unlike the other
// sections a place holds one record, so the dot size is the city's visitors, in millions.

import { chipRow, pointsFrom, type Forms, type Layer, type Place } from './types';

interface City {
  r: number; // Euromonitor rank, 2018
  n: string;
  a: number; // international arrivals 2018 (Euromonitor)
  mr?: number; // Mastercard rank, 2016
  ma?: number; // Mastercard arrivals, 2016
  r25?: number; // Euromonitor rank, 2025 (top 10 only)
  a25?: number; // arrivals 2025, millions
  p: number | null;
}
interface VisitorsData {
  places: Place[];
  cities: City[];
}

type Size = '10' | '25' | '50' | '100';
const SIZES: { id: Size; label: string }[] = [
  { id: '10', label: 'Top 10' },
  { id: '25', label: 'Top 25' },
  { id: '50', label: 'Top 50' },
  { id: '100', label: 'Top 100' },
];
const FORMS: Forms = ['million visitors', 'million visitors'];
const millions = (n: number) => `${(n / 1e6).toFixed(1)} million`;

export async function createVisitorsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/visitors.json`);
  if (!res.ok) throw new Error(`visitors.json: HTTP ${res.status}`);
  const data: VisitorsData = await res.json();
  const all = [...data.cities].sort((a, b) => a.r - b.r);
  const s = { size: '100' as Size };
  let byPlace = new Map<number, City>();

  function rows(c: City): string {
    const line = (label: string, value: string) =>
      `<li class="company company--plain"><div class="person__body"><div class="person__name">${label}</div><div class="person__where">${value}</div></div></li>`;
    return [
      line('Euromonitor 2018', `#${c.r} · ${millions(c.a)} international visitors`),
      c.r25 && c.a25 ? line('Euromonitor 2025', `#${c.r25} · ${c.a25.toFixed(1)} million`) : '',
      c.mr && c.ma ? line('Mastercard 2016', `#${c.mr} · ${millions(c.ma)} overnight visitors`) : '',
    ].join('');
  }

  return {
    id: 'visitors',
    tab: 'Most visited cities',
    title: 'Most visited cities',
    subtitle: 'International visitors a year · Euromonitor 2018',
    forms: FORMS,
    placeForms: ['city', 'cities'],
    topTitle: 'Visitors by country, million',
    legend: 'million visitors a year',
    missingText: 'without a city',
    color: '#c2571a',
    uiColor: '#d6662a',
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
      const counts = new Map<number, number>();
      let total = 0;
      for (const c of all) {
        if (c.r > Number(s.size) || c.p === null) continue;
        byPlace.set(c.p, c);
        const m = Math.max(1, Math.round(c.a / 1e6));
        counts.set(c.p, m);
        total += m;
      }
      return { ...pointsFrom(data.places, counts), counts, onMap: total, missing: 0 };
    },

    tooltipNames: () => [],
    tooltipCount: (place) => {
      const c = byPlace.get(place);
      return c ? `#${c.r} · ${millions(c.a)} international visitors` : '';
    },

    card(place) {
      const c = byPlace.get(place);
      if (!c) return { sub: '', html: '' };
      return { sub: `#${c.r} of 100 · ${millions(c.a)} international visitors (2018)`, html: rows(c) };
    },
  };
}
