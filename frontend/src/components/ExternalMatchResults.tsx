import { useCallback, useState } from 'react'
import { ExternalMatchCard, LocalTime } from './ExternalCricket'
import { useCachedCricket } from '../hooks/useCachedCricket'
import { externalCricketApi, type MatchWindow } from '../services/externalCricket'
import type { MatchStatus } from '../types/cricket'

const windows = [
  { window: 'live', title: 'Live matches', empty: 'No live matches in the provider feed.' },
  { window: 'upcoming', title: 'Upcoming matches', empty: 'No fixtures in the next 48 hours.' },
  { window: 'recent', title: 'Recent results', empty: 'No results in the past 48 hours.' },
] as const
const forStatus: Record<MatchStatus, MatchWindow> = { live: 'live', scheduled: 'upcoming', completed: 'recent' }
const PAGE_SIZE = 12

type Search = { q: string; format?: string }

function ExternalWindow({ bucket, q, format }: Search & { bucket: typeof windows[number] }) {
  const [page, setPage] = useState(0)
  return <section className="match-group" aria-labelledby={`external-${bucket.window}`}>
    <h3 id={`external-${bucket.window}`}>{bucket.title}</h3>
    <WindowPage key={page} bucket={bucket} q={q} format={format} page={page} setPage={setPage} />
  </section>
}

function WindowPage({ bucket, q, format, page, setPage }: Search & {
  bucket: typeof windows[number]; page: number; setPage: (page: number) => void
}) {
  const read = useCallback((signal: AbortSignal) =>
    externalCricketApi.list(signal, bucket.window, PAGE_SIZE + 1, page * PAGE_SIZE, q, format),
  [bucket.window, page, q, format])
  const { data, unavailable, retry } = useCachedCricket(read)

  return <>
    {unavailable && <div className="panel match-feedback">
      <p>{data ? 'Could not refresh these matches. Showing the last loaded fixtures.' : 'These fixtures are temporarily unavailable.'}</p>
      <button type="button" className="button button-outline" onClick={retry}>Retry {bucket.title.toLowerCase()}</button>
    </div>}
    {!data && !unavailable && <p className="match-meta" aria-live="polite">Loading {bucket.title.toLowerCase()}…</p>}
    {data && data.length === 0 && <p className="panel match-feedback">
      {q || format ? 'No fixtures match these filters.' : bucket.empty}
    </p>}
    {data && data.length > 0 && <div className="match-grid">
      {data.slice(0, PAGE_SIZE).map(match => <ExternalMatchCard key={match.id} match={match} />)}
    </div>}
    {(page > 0 || (data?.length ?? 0) > PAGE_SIZE) && <nav className="match-pagination" aria-label={`${bucket.title} pages`}>
      <button className="button button-outline" type="button" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
      <span>Page {page + 1}</span>
      <button className="button button-outline" type="button" disabled={(data?.length ?? 0) <= PAGE_SIZE || (page + 1) * PAGE_SIZE > 10000}
        onClick={() => setPage(page + 1)}>Next</button>
    </nav>}
  </>
}

export function ExternalMatchResults({ q, status, format }: Search & { status?: MatchStatus }) {
  const { data: health, unavailable, retry } = useCachedCricket(externalCricketApi.health)

  return <div className="real-world-matches">
    {unavailable && <div className="panel match-feedback">
      <p>CricketData status is temporarily unavailable.</p>
      <button type="button" className="button button-outline" onClick={retry}>Retry provider status</button>
    </div>}
    {!health && !unavailable && <p className="match-meta" aria-live="polite">Checking for real-world matches…</p>}
    {health?.status === 'disabled' && <p className="panel match-feedback">Real-world cricket is disabled on this server.</p>}
    {health?.status === 'pending' && <p className="panel match-feedback">Waiting for the first CricketData update.</p>}
    {health?.status === 'degraded' && <p className="panel match-feedback">
      CricketData is temporarily unavailable. {health.last_successful_sync_at && 'Showing any saved fixtures.'}
    </p>}
    {health?.status === 'partial' && <p className="panel match-feedback">Some CricketData fixtures or match details may be missing.</p>}
    {health?.stale && health.last_successful_sync_at && health.status !== 'disabled' &&
      <p className="panel match-feedback"><span>Scores may be stale. Last successful update <LocalTime value={health.last_successful_sync_at} />.</span></p>}
    {health && health.status !== 'disabled' && windows.filter(bucket => !status || forStatus[status] === bucket.window)
      .map(bucket => <ExternalWindow key={JSON.stringify([bucket.window, q, format])} bucket={bucket} q={q} format={format} />)}
  </div>
}
