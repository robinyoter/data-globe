// Left panel: layer switcher, the layer's filters, headline numbers, top countries, legend.

import { radiusAt } from '../map/overlays';
import { plural, type Layer, type LayerView } from '../layers/types';
import { $, esc, fmt } from './dom';

export function createPanel(tabs: { id: string; tab: string; color: string }[], onLayer: (id: string) => void) {
  // Layer menu: an icon button that opens the list of sections; the active one
  // carries a dot in its own map color, the rest an empty ring.
  const switcher = $('layers');
  const menuBtn = $<HTMLButtonElement>('layers-btn');
  switcher.innerHTML = tabs
    .map(
      (t) => `<li role="none"><button type="button" role="menuitemradio" data-layer="${t.id}" aria-checked="false" style="--dot:${t.color}">
        <span>${esc(t.tab)}</span><span class="layers__dot" aria-hidden="true"></span></button></li>`,
    )
    .join('');
  // The menu ends above the attribution button in the bottom-left corner and scrolls inside.
  const fitMenu = () => {
    if (switcher.hidden) return;
    const top = switcher.getBoundingClientRect().top;
    const corner = document.querySelector('.maplibregl-ctrl-bottom-left .maplibregl-ctrl');
    const floor = corner ? corner.getBoundingClientRect().top - 8 : window.innerHeight - 16;
    switcher.style.maxHeight = `${Math.max(160, floor - top)}px`;
  };
  window.addEventListener('resize', fitMenu);
  const setOpen = (open: boolean) => {
    switcher.hidden = !open;
    menuBtn.setAttribute('aria-expanded', String(open));
    if (open) {
      fitMenu();
      switcher.querySelector<HTMLButtonElement>('[aria-checked="true"]')?.focus();
    }
  };
  menuBtn.addEventListener('click', () => setOpen(switcher.hidden !== false));
  switcher.addEventListener('click', (e) => {
    const b = (e.target as HTMLElement).closest<HTMLButtonElement>('[data-layer]');
    if (!b) return;
    setOpen(false);
    if (b.getAttribute('aria-checked') !== 'true') onLayer(b.dataset.layer!);
  });
  document.addEventListener('pointerdown', (e) => {
    if (!switcher.hidden && !(e.target as HTMLElement).closest('.layers')) setOpen(false);
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !switcher.hidden) {
      setOpen(false);
      menuBtn.focus();
    }
  });

  const toggle = $<HTMLButtonElement>('panel-toggle');
  toggle.addEventListener('click', () => {
    const collapsed = $('panel').classList.toggle('is-collapsed');
    toggle.setAttribute('aria-expanded', String(!collapsed));
    toggle.title = collapsed ? 'Expand panel' : 'Collapse panel';
  });
  if (window.matchMedia('(max-width: 720px)').matches) toggle.click();

  /** Switch the panel to a layer: header, filters, legend. */
  function setLayer(layer: Layer, changed: () => void) {
    switcher.querySelectorAll<HTMLButtonElement>('[data-layer]').forEach((b) => {
      b.setAttribute('aria-checked', String(b.dataset.layer === layer.id));
    });
    $('title').textContent = layer.title;
    $('subtitle').textContent = layer.subtitle;
    $('top-title').textContent = layer.topTitle;
    const filters = $('filters');
    filters.innerHTML = '';
    layer.mountFilters(filters, changed);
    renderLegend(layer);
  }

  function renderStats(layer: Layer, v: LayerView) {
    const places = v.counts.size;
    $('stat-total').textContent = fmt.format(v.onMap);
    $('stat-total-label').innerHTML =
      `${plural(v.onMap, layer.forms)} on the map · ${fmt.format(places)} ${plural(places, layer.placeForms)}` +
      (v.missing > 0 ? `<span class="muted"> · ${fmt.format(v.missing)} more ${esc(layer.missingText)}</span>` : '');

    const max = v.top[0]?.[1] ?? 1;
    $('toplist').innerHTML = v.top.length
      ? v.top
          .map(
            ([country, count]) => `<li>
              <span class="toplist__name">${esc(country)}</span>
              <span class="toplist__bar"><span style="width:${(count / max) * 100}%;background:${layer.uiColor}"></span></span>
              <span class="toplist__num">${fmt.format(count)}</span>
            </li>`,
          )
          .join('')
      : `<li class="muted">No data</li>`;
  }

  function renderLegend(layer: Layer) {
    // Sizes as drawn near the opening zoom, slightly enlarged so the key stays legible.
    const k = (layer.sizeScale ?? 1) ** 2;
    const r = (c: number) => radiusAt(2, c * k) * 1.25;
    let x = 4;
    const circles = (layer.legendSizes ?? [1, 10, 50])
      .map((c) => {
        const rr = r(c);
        const cx = x + rr;
        x = cx + rr + 16;
        return `<circle cx="${cx}" cy="${24 - rr}" r="${rr}" fill="${layer.uiColor}" fill-opacity="0.9" stroke="#fbf8f1" stroke-width="1"/>
          <text x="${cx}" y="36" text-anchor="middle">${c}</text>`;
      })
      .join('');
    $('legend').innerHTML = `
      <div class="legend__row">
        <svg width="${x}" height="40" class="legend__sizes" aria-hidden="true">${circles}</svg>
        <span>${esc(layer.legend)}</span>
      </div>`;
  }

  return { setLayer, renderStats };
}
