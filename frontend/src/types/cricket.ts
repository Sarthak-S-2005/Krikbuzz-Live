export type MatchStatus = 'scheduled' | 'live' | 'completed'
export type MatchFormat = 'T20' | 'ODI' | 'Custom'
export type Phase = 'scheduled' | 'playing' | 'innings_break' | 'completed'
export type Extra = 'wide' | 'no_ball' | 'bye' | 'leg_bye'
export type Dismissal = 'bowled' | 'caught' | 'lbw' | 'stumped' | 'hit_wicket' | 'run_out'

export interface Player { id: string; name: string }
export interface Team { id: string; name: string; code: string; players: Player[] }

export interface Innings {
  number: number
  batting_team_id: string
  bowling_team_id: string
  runs: number
  wickets: number
  legal_balls: number
  overs: string
  run_rate: number
  extras: Record<Extra, number>
  batting: Record<string, { runs: number; balls: number; fours: number; sixes: number; dismissal: Dismissal | null }>
  bowling: Record<string, { legal_balls: number; runs: number; wickets: number; wides: number; no_balls: number }>
  striker_id: string | null
  non_striker_id: string | null
  bowler_id: string | null
  eligible_bowler_ids: string[]
  free_hit: boolean
  completed: boolean
  target: number | null
  required_run_rate: number | null
}

export interface Match {
  id: string
  home: Team
  away: Team
  venue: string
  format: MatchFormat
  overs_limit: number
  scheduled_at: string
  simulated: boolean
  status: MatchStatus
  phase: Phase
  innings: Innings[]
  current_innings: number
  last_sequence: number
  toss_winner_id: string | null
  toss_decision: 'bat' | 'bowl' | null
  winner_id: string | null
  result: 'tie' | 'runs' | 'wickets' | null
  margin: number | null
}

export interface MatchEvent {
  match_id: string
  sequence: number
  innings_number: number
  kind: 'state' | 'delivery'
  striker_id: string | null
  bowler_id: string | null
  over_number: number | null
  ball_number: number | null
  bat_runs: number | null
  extra_type: Extra | null
  extra_runs: number | null
  dismissal: Dismissal | null
  dismissed_id: string | null
  legal: boolean | null
  data: { action?: string; phase?: Phase; runs?: number; wickets?: number; free_hit?: boolean; generated?: boolean; leaderboard_changed?: boolean }
  created_at: string
}

export interface Snapshot { match: Match; recent_events: MatchEvent[] }
export interface OverAnalytics {
  over: number
  total_runs: number
  legal_balls: number
  dots: number
  fours: number
  sixes: number
}

export interface InningsAnalytics {
  number: number
  batting_team_id: string
  completed: boolean
  overs: OverAnalytics[]
}

export interface MatchAnalytics { sequence: number; innings: InningsAnalytics[] }

export interface EventsPage { events: MatchEvent[]; has_more: boolean; next_since: number }

export type MatchMessage =
  | { type: 'snapshot'; match_id: string; sequence: number; match: Match; recent_events: MatchEvent[] }
  | { type: 'state' | 'delivery'; match_id: string; sequence: number; replay: boolean; event: MatchEvent; match?: Match }
  | { type: 'heartbeat'; match_id: string; sequence: number }
  | { type: 'error'; match_id: string; code: string; message: string }

export interface DeliveryInput {
  submission_id: string
  expected_sequence: number
  bowler_id: string
  bat_runs: number
  extra_type: Extra | null
  extra_runs: number
  dismissal: Dismissal | null
  dismissed_id: string | null
  crossed: boolean
}

export interface Simulation {
  status: 'stopped' | 'running' | 'paused'
  interval: number | null
  error: string | null
}
