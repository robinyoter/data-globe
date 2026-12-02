// Data layer drawn on top of the basemap: places as circles sized by how many records they hold.

import type { Map as MlMap, GeoJSONSource, FilterSpecification } from 'maplibre-gl';
import type { LayerView } from '../layers/types';

/** Default dot color and chrome on the light paper map; layers set their own dot color. */
export const MARK = { dot: '#d95926', ring: '#fbf8f1', ink: '#1a1a19' };

const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] };
const NONE: FilterSpecification = ['==', ['get', 'place'], -1];

/**
 * Circle radius = base + k * sqrt(size), so area tracks the number of records. `size` is the
 * count times the layer's sizeScale squared (metro: km, drawn at a third of the radius).
 * Interpolated between zoom 1 and zoom 5. One source of truth for the map layer,
 * click picking and the legend.
 */
const R = { z1: { base: 1.6, k: 0.9 }, z5: { base: 2.4, k: 1.6 } };

export function radiusAt(zoom: number, size: number): number {
  const t = Math.min(1, Math.max(0, (zoom - 1) / 4));
  const s = Math.sqrt(size);
  return (R.z1.base + R.z1.k * s) * (1 - t) + (R.z5.base + R.z5.k * s) * t;
}

const radiusExpr = (extra = 0) =>
  [
    'interpolate', ['linear'], ['zoom'],
    1, ['+', R.z1.base + extra, ['*', R.z1.k, ['sqrt', ['get', 'size']]]],
    5, ['+', R.z5.base + extra, ['*', R.z5.k, ['sqrt', ['get', 'size']]]],
  ] as never;

export function addOverlays(map: MlMap): void {
  map.addSource('places', { type: 'geojson', data: EMPTY });

  map.addLayer({
    id: 'places',
    type: 'circle',
    source: 'places',
    layout: { 'circle-sort-key': ['-', 0, ['get', 'size']] },
    paint: {
      'circle-radius': radiusExpr(),
      'circle-color': MARK.dot,
      'circle-opacity': 0.9,
      'circle-stroke-color': MARK.ring,
      'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 1, 0.8, 5, 1.2],
      'circle-pitch-alignment': 'map',
    },
  });
  map.addLayer({
    id: 'places-selected',
    type: 'circle',
    source: 'places',
    filter: NONE,
    paint: {
      'circle-radius': radiusExpr(2.5),
      'circle-color': 'rgba(0,0,0,0)',
      'circle-stroke-color': MARK.ink,
      'circle-stroke-width': 1.8,
      'circle-pitch-alignment': 'map',
    },
  });
  // Count on the biggest circles only: selective direct labels.
  map.addLayer({
    id: 'places-count',
    type: 'symbol',
    source: 'places',
    filter: ['>=', ['get', 'size'], 30], // big enough to hold the number
    layout: {
      'text-field': ['to-string', ['get', 'count']],
      'text-font': ['Noto Sans Bold'],
      'text-size': ['interpolate', ['linear'], ['zoom'], 1, 8, 5, 11],
      'text-allow-overlap': true,
      'symbol-sort-key': ['-', 0, ['get', 'size']],
    },
    paint: { 'text-color': '#ffffff' },
  });
  // Invisible, larger hit target so small dots are easy to hover and tap.
  map.addLayer({
    id: 'places-hit',
    type: 'circle',
    source: 'places',
    paint: {
      'circle-radius': ['+', 6, ['*', 1.2, ['sqrt', ['get', 'size']]]],
      'circle-color': '#000',
      'circle-opacity': 0,
      'circle-pitch-alignment': 'map',
    },
  });
}

export function renderOverlays(map: MlMap, view: LayerView, color: string, sizeScale = 1): void {
  const k = sizeScale * sizeScale;
  const features = view.points.features.map((f) => ({
    ...f,
    properties: { ...f.properties, size: (f.properties?.count ?? 0) * k },
  }));
  (map.getSource('places') as GeoJSONSource).setData({ ...view.points, features });
  map.setPaintProperty('places', 'circle-color', color);
}

export function renderSelection(map: MlMap, place: number | null): void {
  map.setFilter('places-selected', place === null ? NONE : ['==', ['get', 'place'], place]);
}
