import { request } from './api'

export type MatchWindow = 'live' | 'upcoming' | 'recent'
export type ExternalStatus = 'scheduled' | 'live' | 'completed' | 'abandoned' | 'cancelled' | 'postponed' | 'unknown'

export type ExternalPhase = ExternalStatus | 'toss' | 'innings_break' | 'delayed' | 'interrupted'

export type ExternalMatch = {
  id: string
  source: 'external'
  provider: string
  name: string
  teams: [{ name: string; code: string | null }, { name: string; code: string | null }]
  format: string | null
  venue: string | null
  series_name: string | null
  status: ExternalStatus
  phase?: ExternalPhase
  provider_updated_at?: string | null
  status_text: string | null
  result: string | null
  scheduled_at: string
  last_synced_at: string
  stale: boolean
  scores: { label: string; runs: number; wickets: number; balls: number | null }[] | null
  team_scores: [string | null, string | null] | null
}

export type ProviderHealth = {
  status: 'disabled' | 'pending' | 'ok' | 'partial' | 'degraded'
  last_successful_sync_at: string | null
  stale: boolean
}

const root = '/api/external-cricket'

export const externalCricketApi = {
  health: (signal: AbortSignal) => request<ProviderHealth>(`${root}/status`, { signal, cache: 'no-store' }),
  list: (signal: AbortSignal, window: MatchWindow, limit: number, offset: number, q: string, format?: string) => {
    const params = new URLSearchParams({ window, limit: String(limit), offset: String(offset), priority: 'true' })
    if (q) params.set('q', q)
    if (format) params.set('format', format)
    return request<ExternalMatch[]>(`${root}/matches?${params}`, { signal, cache: 'no-store' })
  },
  detail: (id: string, signal: AbortSignal) =>
    request<ExternalMatch>(`${root}/matches/${encodeURIComponent(id)}`, { signal, cache: 'no-store' }),
}
