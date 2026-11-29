// A quiet "paper atlas" basemap on OpenFreeMap vector tiles (OpenMapTiles schema).
// The data layers carry the color; the basemap stays in warm neutrals.

import type { StyleSpecification } from 'maplibre-gl';

export const PAPER = {
  land: '#ece4d1',
  water: '#c4d3d8',
  ice: '#f6f3ea',
  wood: '#dedcc2',
  border: '#a99f88',
  label: '#6b6353',
  labelHalo: '#ece4d1',
  waterLabel: '#6f8790',
};

const name = ['coalesce', ['get', 'name:en'], ['get', 'name']];

export function basemapStyle(): StyleSpecification {
  return {
    version: 8,
    projection: { type: 'globe' },
    glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
    sky: {
      'sky-color': '#0d1422',
      'horizon-color': '#24364d',
      'fog-color': '#24364d',
      'sky-horizon-blend': 0.6,
      'horizon-fog-blend': 0.6,
      'fog-ground-blend': 0.9,
      'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 1, 5, 1, 7, 0],
    },
    sources: {
      omt: {
        type: 'vector',
        url: 'https://tiles.openfreemap.org/planet',
        attribution:
          '<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> · ' +
          '<a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">© OpenMapTiles</a> · ' +
          '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a>',
      },
    },
    layers: [
      { id: 'land', type: 'background', paint: { 'background-color': PAPER.land } },
      {
        id: 'ice',
        type: 'fill',
        source: 'omt',
        'source-layer': 'landcover',
        filter: ['==', ['get', 'class'], 'ice'],
        paint: { 'fill-color': PAPER.ice },
      },
      {
        id: 'wood',
        type: 'fill',
        source: 'omt',
        'source-layer': 'landcover',
        filter: ['in', ['get', 'class'], ['literal', ['wood', 'forest']]],
        paint: { 'fill-color': PAPER.wood, 'fill-opacity': 0.5 },
      },
      {
        id: 'water',
        type: 'fill',
        source: 'omt',
        'source-layer': 'water',
        paint: { 'fill-color': PAPER.water },
      },
      {
        id: 'borders',
        type: 'line',
        source: 'omt',
        'source-layer': 'boundary',
        filter: ['all', ['==', ['get', 'admin_level'], 2], ['!=', ['get', 'maritime'], 1]],
        paint: {
          'line-color': PAPER.border,
          'line-width': ['interpolate', ['linear'], ['zoom'], 1, 0.5, 6, 1.2],
          'line-dasharray': ['case', ['==', ['get', 'disputed'], 1], ['literal', [2, 2]], ['literal', [1, 0]]],
        },
      },
      {
        id: 'ocean-labels',
        type: 'symbol',
        source: 'omt',
        'source-layer': 'water_name',
        filter: ['==', ['get', 'class'], 'ocean'],
        layout: {
          'text-field': name as never,
          'text-font': ['Noto Sans Italic'],
          'text-size': 11,
          'text-letter-spacing': 0.2,
          'text-max-width': 6,
        },
        paint: { 'text-color': PAPER.waterLabel },
      },
      {
        id: 'country-labels',
        type: 'symbol',
        source: 'omt',
        'source-layer': 'place',
        filter: ['==', ['get', 'class'], 'country'],
        layout: {
          'text-field': name as never,
          'text-font': ['Noto Sans Regular'],
          'text-size': ['interpolate', ['linear'], ['zoom'], 1, 9, 5, 13],
          'text-transform': 'uppercase',
          'text-letter-spacing': 0.12,
          'text-max-width': 7,
        },
        paint: { 'text-color': PAPER.label, 'text-halo-color': PAPER.labelHalo, 'text-halo-width': 1.2, 'text-opacity': 0.8 },
      },
      {
        id: 'city-labels',
        type: 'symbol',
        source: 'omt',
        'source-layer': 'place',
        minzoom: 4,
        filter: ['==', ['get', 'class'], 'city'],
        layout: {
          'text-field': name as never,
          'text-font': ['Noto Sans Regular'],
          'text-size': ['interpolate', ['linear'], ['zoom'], 4, 10, 8, 13],
          'text-anchor': 'top',
          'text-offset': [0, 0.6],
        },
        paint: { 'text-color': PAPER.label, 'text-halo-color': PAPER.labelHalo, 'text-halo-width': 1.2 },
      },
    ],
  };
}
