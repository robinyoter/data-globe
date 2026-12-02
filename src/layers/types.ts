// What a data layer gives the shared globe, panel, card and timeline.

export type Forms = [string, string]; // singular / plural

export interface Place {
  n: string; // city (or country for approximate places)
  c: string; // country
  lat: number;
  lon: number;
  approx?: 1; // country-level guess, not a real city
}

export interface LayerView {
  /** One feature per place, properties { place, count }. */
  points: GeoJSON.FeatureCollection<GeoJSON.Point>;
  counts: Map<number, number>;
  top: [string, number][]; // countries by count
  onMap: number;
  missing: number; // records with no known place
}

export interface LayerTimeline {
  min: number;
  max: number;
  label: string; // "Prizes"
  forms: Forms; // prize / prizes
  range(): [number, number];
  setRange(from: number, to: number): void;
  bins(): number[]; // per year, min..max
}

export interface Layer {
  id: string;
  tab: string; // label in the layer switcher
  title: string;
  subtitle: string;
  forms: Forms; // laureate / laureates
  placeForms: Forms; // birthplace / birthplaces
  topTitle: string;
  legend: string;
  missingText: string; // "without a known birthplace"
  color: string; // dot color on the paper map
  uiColor: string; // same hue, step for the dark UI
  places: Place[];
  /** Dot radius relative to other sections (metro: 1/3, its counts are km); default 1. */
  sizeScale?: number;
  /** The three counts shown in the size legend; default 1, 10, 50. */
  legendSizes?: [number, number, number];
  timeline?: LayerTimeline;
  /** Render filter controls into `el`; call `changed` after any change. */
  mountFilters(el: HTMLElement, changed: () => void): void;
  view(): LayerView;
  tooltipNames(place: number): string[];
  /** The tooltip's count line, where it is not "N <records>" (most visited cities: the visitors). */
  tooltipCount?(place: number): string;
  card(place: number): { sub: string; html: string };
}

/** plural(5, ['laureate', 'laureates']) -> 'laureates'. */
export function plural(n: number, forms: Forms): string {
  return n === 1 ? forms[0] : forms[1];
}

/** Points + per-country totals from place -> count. */
export function pointsFrom(places: Place[], counts: Map<number, number>) {
  const points: LayerView['points'] = { type: 'FeatureCollection', features: [] };
  const countries = new Map<string, number>();
  for (const [idx, count] of counts) {
    const pl = places[idx];
    points.features.push({
      type: 'Feature',
      id: idx,
      geometry: { type: 'Point', coordinates: [pl.lon, pl.lat] },
      properties: { place: idx, count },
    });
    countries.set(pl.c, (countries.get(pl.c) ?? 0) + count);
  }
  const top = [...countries.entries()].sort((a, b) => b[1] - a[1]).slice(0, 7) as [string, number][];
  return { points, top };
}

/** Single-choice or multi-choice chip row. */
export function chipRow<T extends string>(
  el: HTMLElement,
  label: string,
  options: { id: T; label: string }[],
  isOn: (id: T) => boolean,
  onClick: (id: T, e: MouseEvent) => void,
): () => void {
  const block = document.createElement('section');
  block.className = 'block';
  block.innerHTML = `<div class="block__label">${label}</div><div class="chips">${options
    .map((o) => `<button type="button" class="chip" data-id="${o.id}">${o.label}</button>`)
    .join('')}</div>`;
  el.append(block);
  const buttons = [...block.querySelectorAll<HTMLButtonElement>('[data-id]')];
  block.addEventListener('click', (e) => {
    const b = (e.target as HTMLElement).closest<HTMLButtonElement>('[data-id]');
    if (b) onClick(b.dataset.id as T, e as MouseEvent);
  });
  const render = () => buttons.forEach((b) => b.setAttribute('aria-pressed', String(isOn(b.dataset.id as T))));
  render();
  return render;
}
