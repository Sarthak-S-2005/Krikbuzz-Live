import { request } from './api'
import type { DeliveryInput, EventsPage, Match, MatchAnalytics, MatchEvent, MatchFormat, MatchStatus, Simulation, Snapshot, Team } from '../types/cricket'

function admin<T>(token: string, path: string, data?: object, signal?: AbortSignal) {
  const authorization = { Authorization: `Bearer ${token}` }
  if (data === undefined) return request<T>(`/api/admin${path}`, { headers: authorization, signal })
  return request<T>(`/api/admin${path}`, {
    method: 'POST',
    headers: { ...authorization, 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
}

export const cricketApi = {
  list: (signal: AbortSignal, offset = 0, limit = 30, options: {
    q?: string; status?: MatchStatus; format?: MatchFormat; liveFirst?: boolean; simulated?: boolean
  } = {}) => {
    const params = new URLSearchParams({ offset: String(offset), limit: String(limit) })
    if (options.q) params.set('q', options.q)
    if (options.status) params.set('status', options.status)
    if (options.format) params.set('format', options.format)
    if (options.liveFirst) params.set('live_first', 'true')
    if (options.simulated !== undefined) params.set('simulated', String(options.simulated))
    return request<Match[]>(`/api/matches?${params}`, { signal })
  },
  analytics: (id: string, signal: AbortSignal) => request<MatchAnalytics>(`/api/matches/${id}/analytics`, { signal }),
  snapshot: (id: string, signal: AbortSignal) => request<Snapshot>(`/api/matches/${id}`, { signal }),
  earlier: (id: string, before: number, signal: AbortSignal) =>
    request<EventsPage>(`/api/matches/${id}/events?before=${before}&limit=40`, { signal }),
  teams: (token: string) => admin<Team[]>(token, '/teams'),
  createTeam: (token: string, input: { name: string; code: string; players: string[] }) =>
    admin<Team>(token, '/teams', input),
  createMatch: (token: string, input: {
    home_team_id: string; away_team_id: string; venue: string; format: MatchFormat
    overs_limit: number; scheduled_at: string; simulated: boolean
  }) => admin<Match>(token, '/matches', input),
  start: (token: string, id: string, input: { toss_winner_id: string; toss_decision: 'bat' | 'bowl' }) =>
    admin<MatchEvent>(token, `/matches/${id}/start`, input),
  delivery: (token: string, id: string, input: DeliveryInput) =>
    admin<MatchEvent>(token, `/matches/${id}/deliveries`, input),
  nextInnings: (token: string, id: string) => admin<MatchEvent>(token, `/matches/${id}/innings`, {}),
  simulation: (token: string, id: string, signal: AbortSignal) => admin<Simulation>(token, `/matches/${id}/simulator`, undefined, signal),
  simulate: (token: string, id: string, action: 'start' | 'pause' | 'resume' | 'stop', interval: number, seed?: number) =>
    admin<Simulation>(token, `/matches/${id}/simulator`, { action, interval, seed }),
}

export function errorMessage(error: unknown) {
  return error instanceof TypeError ? 'The server could not be reached. Try again.' :
    error instanceof Error ? error.message : 'The request could not be completed.'
}
