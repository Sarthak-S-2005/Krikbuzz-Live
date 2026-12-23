import { request } from './api'

export const matchTabs = {
  info: 'Info', summary: 'Summary', scorecard: 'Scorecard', squads: 'Squads',
  overs: 'Overs', graphs: 'Graphs', highlights: 'Highlights', commentary: 'Commentary', statistics: 'Statistics',
} as const
export type MatchTab = keyof typeof matchTabs
export type Coverage = { status: 'ready' | 'partial' | 'pending' | 'unsupported' | 'unavailable' | 'stale'; observed_at: string | null; finalized: boolean }
type Person = { name: string; id: string | null }
export type Batter = { player: Person; dismissal: string | null; runs: number | null; balls: number | null; fours: number | null; sixes: number | null; strike_rate: number | null }
export type Bowler = { player: Person; balls: number | null; maidens: number | null; runs: number | null; wickets: number | null; economy: number | null; wides: number | null; no_balls: number | null }
type Fall = { player: Person | null; runs: number | null; wickets: number | null; balls: number | null }
type Partnership = { players: Person[]; runs: number | null; balls: number | null }
export type Innings = { id: string; label: string; runs: number | null; wickets: number | null; balls: number | null;
  batting: Batter[]; bowling: Bowler[]; extras: Record<string, number | null> | null; falls: Fall[];
  did_not_bat: Person[]; partnerships: Partnership[] }
type Member = Person & { role: string | null; playing: boolean | null; captain: boolean | null; keeper: boolean | null; substitute: boolean | null }
export type Squad = { team: string; players: Member[] }
export type Info = { toss_winner: string | null; toss_decision: string | null; winner: string | null; player_of_match: Person | null;
  umpires: string[]; third_umpire: string | null; referee: string | null }
export type Delivery = { id: string; innings: string; sequence: number; over: number; notation: string | null; legal: boolean | null;
  runs: number | null; bat_runs: number | null; extra: string | null; wicket: boolean | null; boundary: 4 | 6 | null;
  batter: Person | null; bowler: Person | null; commentary: string | null }
export type Over = { innings: string; number: number; runs: number; wickets: number | null; cumulative_runs: number | null }
export type Rates = { innings: string; runs: number | null; wickets: number | null; balls: number | null; run_rate: number | null;
  target: number | null; runs_required: number | null; balls_remaining: number | null; required_rate: number | null }
type Live = { innings: string | null; batting_team: string | null; bowling_team: string | null; runs: number | null; wickets: number | null;
  balls: number | null; target: number | null; allocated_balls: number | null; current_batters: Batter[]; current_bowlers: Bowler[];
  partnership: Partnership | null; last_wicket: Fall | null }
export type Intelligence = { coverage: Coverage; info: Info | null; innings: { id: string; label: string }[]; scorecard: Innings | null;
  squads: Squad[]; live: Live | null; rates: Rates[]; overs: Over[]; available_overs: number[]; deliveries: Delivery[]; has_more: boolean }

export function matchIntelligence(id: string, tab: MatchTab, signal: AbortSignal, innings: string, over: string, page: number) {
  const params = new URLSearchParams({ section: tab, offset: String(page * 30) })
  if (innings) params.set('innings', innings)
  if (over) params.set('over', over)
  return request<Intelligence>(`/api/external-cricket/matches/${encodeURIComponent(id)}/intelligence?${params}`, { signal, cache: 'no-store' })
}
