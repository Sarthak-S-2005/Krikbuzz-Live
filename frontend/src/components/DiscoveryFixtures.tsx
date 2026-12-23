import { ArrowUpRight } from 'lucide-react'
import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import { useCachedCricket } from '../hooks/useCachedCricket'
import { browserTimezone, categories, discoveryApi, type DiscoveryHealth, type DiscoveryMatch, type DiscoveryWindow } from '../services/cricketDiscovery'
import { LocalTime, phaseLabels } from './ExternalCricket'

export function CacheNotice({ info, unavailable, retry }: {
  info?: DiscoveryHealth | null; unavailable: boolean; retry: () => void
}) {
  const health = info?.health
  return <>
    {unavailable && <div className="panel match-feedback">
      <p role="alert">{info ? 'The cache could not be refreshed. Showing the last loaded data.' : 'The cricket cache is temporarily unavailable.'}</p>
      <button type="button" className="button button-outline" onClick={retry}>Retry discovery</button>
    </div>}
    {health?.status === 'disabled' && <p className="panel match-feedback">Real-world cricket is disabled on this server.</p>}
    {health?.status === 'pending' && <p className="panel match-feedback">Waiting for the first CricketData update.</p>}
    {health?.status === 'degraded' && <p className="panel match-feedback">CricketData is temporarily unavailable. Saved fixtures remain accessible.</p>}
    {(health?.status === 'partial' || info?.truncated) && <p className="panel match-feedback">Some provider fixtures or details may be missing.</p>}
    {health?.stale && health.last_successful_sync_at && <p className="panel match-feedback">
      <span>Cached scores may be stale. Last successful sync <LocalTime value={health.last_successful_sync_at} />.</span>
    </p>}
  </>
}

export function DiscoveryLoading() {
  return <div className="discovery-loading" aria-live="polite">
    <span>Loading cricket data…</span><div className="discovery-skeleton" aria-hidden="true" />
  </div>
}

export function knownCoverage(info?: DiscoveryHealth | null) {
  return info?.health.status === 'ok' || info?.health.status === 'partial'
}

export function WindowEmpty({ info }: { info: DiscoveryHealth }) {
  return <p className="panel match-feedback">
    {knownCoverage(info) ? 'No cached fixtures match this selection.' : 'Fixture coverage is currently unavailable.'}
  </p>
}

export function CompactMatch({ match }: { match: DiscoveryMatch }) {
  const score = match.team_scores?.filter(Boolean).join(' · ')
  const outcome = match.result ?? match.status_text
  const level = match.level === 'international' ? 'International' : match.level === 'domestic' ? 'Domestic' : null
  return <Link to={`/real-matches/${match.id}`} className="compact-match">
    <div className="compact-match-main">
      <span className="match-meta">{[match.fixture_label, level, match.format].filter(Boolean).join(' · ') || categories[match.category]}</span>
      <strong>{match.teams.map(team => team.name).join(' vs ')}</strong>
      {score && <span className="compact-score">{score}</span>}
      {outcome && <span className="match-meta">{outcome}</span>}
    </div>
    <div className="compact-match-state">
      <ArrowUpRight aria-hidden="true" size={15} />
      <span className={`match-state match-state-${match.status}`}>{phaseLabels[match.phase]}</span>
      {match.stale && <span className="cricket-stale-text">Stale</span>}
      <LocalTime value={match.result_at ?? match.scheduled_at} />
    </div>
  </Link>
}

export function FixtureSection({ title, window, entity, id }: {
  title: string; window: DiscoveryWindow; entity: 'series' | 'team'; id: string
}) {
  const read = useCallback((signal: AbortSignal) => discoveryApi.fixtures(signal,
    new URLSearchParams({ window, [entity]: id, limit: '12' })), [window, entity, id])
  const { data, unavailable, retry } = useCachedCricket(read)
  const path = { all: '/schedule', today: '/schedule', live: '/live', upcoming: '/schedule', recent: '/results' }[window]
  return <section className="discovery-section">
    <div className="discovery-section-title"><h2>{title}</h2>
      <Link to={`${path}?${new URLSearchParams({ [entity]: id, tz: browserTimezone() })}`}>{window === 'all' ? 'Full schedule' : 'View all'}</Link>
    </div>
    {!data && !unavailable && <DiscoveryLoading />}
    <CacheNotice info={data} unavailable={unavailable} retry={retry} />
    {data?.items.length === 0 && <WindowEmpty info={data} />}
    <div className="compact-match-grid">
      {data?.items.map(match => <CompactMatch key={match.id} match={match} />)}
    </div>
  </section>
}
