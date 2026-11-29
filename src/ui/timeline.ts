// Bottom timeline: dual-handle year range over a per-year histogram, with play.
// One instance for the page; each layer with years re-configures it.

import { plural, type Forms } from '../layers/types';
import { $, fmt, UI_COLOR } from './dom';

export interface TimelineOptions {
  min: number;
  max: number;
  label: string; // caption prefix, e.g. "Prizes"
  forms: Forms; // prize / prizes
  color: string; // in-range bars
}

export function createTimeline() {
  const fromEl = $<HTMLInputElement>('range-from');
  const toEl = $<HTMLInputElement>('range-to');
  const hist = $('histogram') as unknown as SVGSVGElement;
  const caption = $('range-caption');
  const play = $<HTMLButtonElement>('play');
  const track = fromEl.parentElement as HTMLElement;
  const base = document.createElement('div');
  base.className = 'timeline__base';
  const rangeBar = document.createElement('div');
  rangeBar.className = 'timeline__range';
  track.insertBefore(rangeBar, fromEl);
  track.insertBefore(base, rangeBar);

  let opts: TimelineOptions = { min: 0, max: 1, label: '', forms: ['', ''], color: '' };
  let onChange: (from: number, to: number) => void = () => {};
  let bins: number[] = [];
  let from = 0;
  let to = 1;
  let hoverYear: number | null = null;

  /** Point the timeline at a layer: its year span, wording, color and handler. */
  function configure(next: TimelineOptions, handler: (from: number, to: number) => void) {
    stop();
    opts = next;
    onChange = handler;
    const { min, max } = opts;
    for (const el of [fromEl, toEl]) {
      el.min = String(min);
      el.max = String(max);
      el.step = '1';
    }
    // Round ticks between the ends: 5 years for short spans up to centuries for long ones.
    const span = max - min;
    const step = span <= 20 ? 5 : span <= 60 ? 10 : span <= 150 ? 25 : span <= 300 ? 50 : 100;
    const inner: number[] = [];
    for (let y = Math.ceil(min / step) * step; y < max; y += step) {
      if (y > min + span * 0.1 && y < max - span * 0.1) inner.push(y);
    }
    $('ticks').innerHTML = [min, ...inner, max]
      .map((y) => `<span style="left:${((y - min) / span) * 100}%">${y}</span>`)
      .join('');
  }

  fromEl.addEventListener('input', () => {
    const v = Math.min(Number(fromEl.value), to);
    fromEl.value = String(v);
    onChange(v, to);
  });
  toEl.addEventListener('input', () => {
    const v = Math.max(Number(toEl.value), from);
    toEl.value = String(v);
    onChange(from, v);
  });

  // Hover readout: which year is under the pointer, and how many records it had.
  track.addEventListener('pointermove', (e) => {
    const r = track.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
    hoverYear = Math.round(opts.min + f * (opts.max - opts.min));
    renderCaption();
  });
  track.addEventListener('pointerleave', () => {
    hoverYear = null;
    renderCaption();
  });

  // Play: grow the range from its start, so the map fills up over time (~13 s end to end).
  let timer: number | undefined;
  function stop() {
    clearInterval(timer);
    timer = undefined;
    play.classList.remove('is-playing');
    play.title = 'Play through the years';
  }
  play.addEventListener('click', () => {
    if (timer !== undefined) return stop();
    const { max } = opts;
    const step = Math.max(1, Math.round((max - opts.min) / 120));
    let cur = to >= max ? from : to;
    onChange(from, cur);
    play.classList.add('is-playing');
    play.title = 'Pause';
    timer = window.setInterval(() => {
      if (cur >= max) return stop();
      cur = Math.min(max, cur + step);
      onChange(from, cur);
    }, 110);
  });

  function renderCaption() {
    const { min } = opts;
    const inRange = bins.slice(from - min, to - min + 1).reduce((a, b) => a + b, 0);
    const range = from === to ? `${from}` : `${from}–${to}`;
    let html = `${opts.label} <strong>${range}</strong> · ${fmt.format(inRange)} ${plural(inRange, opts.forms)}`;
    if (hoverYear !== null) {
      const n = bins[hoverYear - min] ?? 0;
      html += `<span class="timeline__hover">${hoverYear}: ${n} ${plural(n, opts.forms)}</span>`;
    }
    caption.innerHTML = html;
  }

  function render(nextFrom: number, nextTo: number, nextBins: number[]) {
    const { min, max } = opts;
    from = nextFrom;
    to = nextTo;
    bins = nextBins;
    fromEl.value = String(from);
    toEl.value = String(to);
    // Selected span on the baseline, inset by half a thumb like the histogram.
    const pct = (y: number) => (y - min) / (max - min);
    rangeBar.style.left = `calc(var(--thumb) / 2 + (100% - var(--thumb)) * ${pct(from)})`;
    rangeBar.style.width = `calc((100% - var(--thumb)) * ${pct(to) - pct(from)})`;
    const peak = Math.max(1, ...bins);
    hist.setAttribute('viewBox', `0 0 ${bins.length} ${peak}`);
    hist.innerHTML = bins
      .map((n, i) => {
        const y = min + i;
        const on = y >= from && y <= to;
        return n
          ? `<rect x="${i + 0.12}" y="${peak - n}" width="${bins.length > 200 ? 1 : 0.76}" height="${n}" fill="${on ? opts.color : UI_COLOR.idle}"/>`
          : '';
      })
      .join('');
    renderCaption();
  }

  return { configure, render, stop };
}
