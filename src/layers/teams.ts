// Layer: the most valuable sports teams (Forbes), at the town they play in. The dot size is the
// town's team value, in billions of dollars.

import { esc } from '../ui/dom';
import { chipRow, plural, pointsFrom, type Forms, type Layer, type Place } from './types';

type League = 'NFL' | 'NBA' | 'MLB' | 'Soccer' | 'F1';
interface Team {
  n: string;
  w: string; // Wikipedia article
  l: League;
  v: number; // value, billion USD
  y: number; // year of the valuation
  p: number | null;
}
interface TeamsData {
  places: Place[];
  teams: Team[];
}

const LEAGUES: { id: League | 'all'; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'NFL', label: 'NFL' },
  { id: 'NBA', label: 'NBA' },
  { id: 'MLB', label: 'MLB' },
  { id: 'Soccer', label: 'Soccer' },
  { id: 'F1', label: 'Formula One' },
];
const LEAGUE_NAME: Record<League, string> = { NFL: 'NFL', NBA: 'NBA', MLB: 'MLB', Soccer: 'Soccer', F1: 'Formula One' };
const FORMS: Forms = ['billion $', 'billion $'];
const TEAMS: Forms = ['team', 'teams'];
const usd = (b: number) => `$${b.toLocaleString('en-US', { maximumFractionDigits: 2 })} billion`;
const wiki = (title: string) => `https://en.wikipedia.org/wiki/${encodeURIComponent(title.replace(/ /g, '_'))}`;

export async function createTeamsLayer(): Promise<Layer> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/teams.json`);
  if (!res.ok) throw new Error(`teams.json: HTTP ${res.status}`);
  const data: TeamsData = await res.json();
  const all = [...data.teams].sort((a, b) => b.v - a.v);
  const s = { league: 'all' as League | 'all' };
  let byPlace = new Map<number, Team[]>();

  const value = (list: Team[]) => list.reduce((a, x) => a + x.v, 0);

  function row(x: Team): string {
    return `<li class="company company--plain">
        <div class="person__body">
          <div class="person__name">${esc(x.n)}</div>
          <div class="person__where">${LEAGUE_NAME[x.l]} · ${usd(x.v)} (Forbes ${x.y})</div>
          <a class="person__link" href="${esc(wiki(x.w))}" target="_blank" rel="noopener">Wikipedia ↗</a>
        </div>
      </li>`;
  }

  return {
    id: 'teams',
    tab: 'Most valuable teams',
    title: 'Most valuable sports teams',
    subtitle: 'Forbes: top 50 teams (2025) and top 30 soccer clubs (2026) · dot size is value in $ billion',
    forms: FORMS,
    placeForms: ['town', 'towns'],
    topTitle: 'Team value by country, $ billion',
    legend: 'billion $ of teams based here',
    missingText: 'without a town',
    color: '#2e8b57',
    uiColor: '#43a56b',
    places: data.places,
    legendSizes: [1, 10, 30],

    mountFilters(el, changed) {
      const render = chipRow(el, 'League', LEAGUES, (id) => s.league === id, (id) => {
        s.league = id;
        render();
        changed();
      });
    },

    view() {
      byPlace = new Map();
      for (const x of all) {
        if ((s.league !== 'all' && x.l !== s.league) || x.p === null) continue;
        const list = byPlace.get(x.p);
        if (list) list.push(x);
        else byPlace.set(x.p, [x]);
      }
      const counts = new Map([...byPlace].map(([k, v]) => [k, Math.max(1, Math.round(value(v)))]));
      const onMap = [...counts.values()].reduce((a, b) => a + b, 0);
      return { ...pointsFrom(data.places, counts), counts, onMap, missing: 0 };
    },

    tooltipNames: (place) => (byPlace.get(place) ?? []).map((x) => x.n),
    tooltipCount: (place) => {
      const list = byPlace.get(place) ?? [];
      return `${usd(value(list))} · ${list.length} ${plural(list.length, TEAMS)}`;
    },

    card(place) {
      const list = byPlace.get(place) ?? [];
      return {
        sub: `${list.length} ${plural(list.length, TEAMS)} · ${usd(value(list))}`,
        html: list.map(row).join(''),
      };
    },
  };
}
