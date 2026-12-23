import { request } from './api'
import type { ExternalMatch, ExternalPhase, ProviderHealth } from './externalCricket'

export const categories = {
  international: 'International',
  franchise: 'Franchise / League',
  domestic: 'Domestic',
  women: 'Women’s Cricket',
  associate: 'Associate Nations',
  youth: 'Youth and Development',
  other: 'Other / Unclassified',
} as const

export type Category = keyof typeof categories
export type DiscoveryWindow = 'all' | 'live' | 'today' | 'upcoming' | 'recent'
export type SeriesState = 'current' | 'upcoming' | 'recent'

export type DiscoveryMatch = Omit<ExternalMatch, 'source' | 'scores'> & {
  team_ids: [string, string]
  series_id: string | null
  category: Category
  level: 'international' | 'domestic' | 'franchise' | 'development' | 'unknown'
  india: boolean
  countries: string[]
  fixture_label: string | null
  phase: ExternalPhase
  result_at: string | null
}

export type EntityLink = {
  id: string
  name: string
  category: Category
  india: boolean
  country: string | null
  code: string | null
}

export type SeriesSummary = EntityLink & {
  season: string | null
  states: SeriesState[]
  countries: string[]
  fixture_count: number
  starts_at: string
  ends_at: string
  provider: string
  last_synced_at: string
}

export type TeamSummary = EntityLink & {
  fixture_count: number
  formats: string[]
  provider: string
  last_synced_at: string
}

export type SeriesDetail = SeriesSummary & { teams: EntityLink[]; venues: string[] }
export type TeamDetail = TeamSummary & { series: EntityLink[] }
export type DiscoveryHealth = { health: ProviderHealth; truncated: boolean }
export type DiscoveryPage<T> = DiscoveryHealth & { items: T[]; has_more: boolean }
export type Navigation = DiscoveryHealth & {
  ticker: DiscoveryMatch[]
  series: Record<string, EntityLink[]>
  teams: Record<string, EntityLink[]>
}
export type DiscoveryOptions = { series: EntityLink[]; teams: EntityLink[]; countries: string[] }
export type IndiaOverview = DiscoveryHealth & {
  matches: Record<'live' | 'upcoming' | 'recent', DiscoveryMatch[]>
  series: Record<SeriesState, EntityLink[]>
  teams: EntityLink[]
}

const base = '/api/external-cricket/discovery'

function read<T>(path: string, signal: AbortSignal, filters?: URLSearchParams) {
  return request<T>(`${base}/${path}${filters?.size ? '?' + filters.toString() : ''}`, { signal, cache: 'no-store' })
}

export const discoveryApi = {
  navigation: (signal: AbortSignal) => read<Navigation>('navigation', signal),
  options: (signal: AbortSignal) => read<DiscoveryOptions>('options', signal),
  fixtures: (signal: AbortSignal, filters: URLSearchParams) => read<DiscoveryPage<DiscoveryMatch>>('fixtures', signal, filters),
  series: (signal: AbortSignal, filters: URLSearchParams) => read<DiscoveryPage<SeriesSummary>>('series', signal, filters),
  teams: (signal: AbortSignal, filters: URLSearchParams) => read<DiscoveryPage<TeamSummary>>('teams', signal, filters),
  seriesDetail: (signal: AbortSignal, id: string) => read<SeriesDetail>(`series/${encodeURIComponent(id)}`, signal),
  teamDetail: (signal: AbortSignal, id: string) => read<TeamDetail>(`teams/${encodeURIComponent(id)}`, signal),
  india: (signal: AbortSignal, filters: URLSearchParams) => read<IndiaOverview>('india', signal, filters),
}

export function browserTimezone() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
}
