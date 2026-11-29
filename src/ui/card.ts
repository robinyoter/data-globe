// Right card: what the selected place holds in the current layer.

import type { Layer } from '../layers/types';
import { $ } from './dom';

export function createCard(onClose: () => void) {
  const card = $('card');
  const list = $('card-list');
  $('card-close').addEventListener('click', onClose);

  // Broken portrait -> initials (error events don't bubble, so listen in capture).
  list.addEventListener(
    'error',
    (e) => {
      const img = e.target;
      if (!(img instanceof HTMLImageElement)) return;
      const span = document.createElement('span');
      span.className = 'avatar avatar--empty';
      span.textContent = img.dataset.initials ?? '';
      img.replaceWith(span);
    },
    true,
  );

  function render(layer: Layer, place: number | null) {
    if (place === null) {
      card.hidden = true;
      return;
    }
    card.hidden = false;
    const p = layer.places[place];
    const { sub, html } = layer.card(place);
    $('card-title').textContent = p.approx ? p.c : p.n;
    $('card-sub').textContent = `${p.approx ? `${p.c} · city not found` : p.c} · ${sub}`;
    list.innerHTML = html || `<li class="muted card__empty">Nothing here with the current filters.</li>`;
    list.scrollTop = 0;
  }

  return { render };
}
