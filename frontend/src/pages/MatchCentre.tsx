import { ArrowRight, CalendarDays } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { MatchCard, statuses } from '../components/Cricket'
import { useAuth } from '../hooks/auth-context'
import { cricketApi, errorMessage } from '../services/cricket'
import type { Match, MatchStatus } from '../types/cricket'
import stadium from '../assets/stadium.webp'

const groups = ['live', 'scheduled', 'completed'] as const
const PAGE_SIZE = 30

export function MatchCentre() {
  const { session } = useAuth()
  const { state } = useLocation()
  const [matches, setMatches] = useState<Match[] | null>(null)
  const [error, setError] = useState('')
  const [filter, setFilter] = useState<MatchStatus | 'all'>('all')
  const [revision, setRevision] = useState(0)
  const [pages, setPages] = useState(1)
  const [more, setMore] = useState(false)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function load() {
      try {
        const results: Match[] = []
        let hasMore = false
        for (let page = 0; page < pages; page++) {
          const items = await cricketApi.list(controller.signal, page * PAGE_SIZE, PAGE_SIZE + 1)
          hasMore = items.length > PAGE_SIZE
          results.push(...items.slice(0, PAGE_SIZE))
          if (!hasMore) break
        }
        if (!controller.signal.aborted) {
          setMatches(results)
          setMore(hasMore)
          setError('')
        }
      } catch (error) {
        if (!controller.signal.aborted) setError(errorMessage(error))
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
          timer = setTimeout(load, 12_000)
        }
      }
    }
    void load()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [pages, revision])

  const visible = matches?.filter(match => filter === 'all' || match.status === filter)

  return (
    <>
      {state?.signedOut && <p className="notice" role="status">You’re logged out.</p>}
      <section className="match-hero" aria-labelledby="match-title">
        <img src={stadium} alt="" fetchPriority="high" />
        <div className="hero-copy">
          <h1 id="match-title">The Match <span>Centre.</span></h1>
          <p>Your home for live cricket scores and ball-by-ball coverage.</p>
          {session.status === 'anonymous' && (
            <Link className="button button-primary hero-button" to="/signup">
              Create an account <ArrowRight size={18} aria-hidden="true" />
            </Link>
          )}
          {session.status === 'authenticated' && (
            <Link className="button button-primary hero-button" to="/account">
              My account <ArrowRight size={18} aria-hidden="true" />
            </Link>
          )}
        </div>
      </section>
      <section className="matches-section" aria-labelledby="matches-title">
        <div className="section-heading">
          <span className="section-marker" aria-hidden="true" />
          <h2 id="matches-title">Matches</h2>
        </div>
        {matches && matches.length > 0 && <div className="match-filters" role="group" aria-label="Filter matches">
          {(['all', ...groups] as const).map(value => <button
            className="button button-outline" type="button" key={value} aria-pressed={filter === value}
            onClick={() => setFilter(value)}>{value === 'all' ? 'All matches' : statuses[value]}</button>)}
        </div>}
        {!matches && loading && <p className="panel match-feedback" role="status">Loading matches…</p>}
        {error && <div className="panel match-feedback">
          <p role="alert">{error}</p>
          <button className="button button-outline" onClick={() => { setLoading(true); setRevision(value => value + 1) }}>
            Retry
          </button>
        </div>}
        {visible?.length === 0 && <div className="panel empty-matches">
          <span className="empty-icon"><CalendarDays size={25} strokeWidth={1.7} aria-hidden="true" /></span>
          <h3>{filter === 'all' ? 'No live matches yet' : `No ${statuses[filter].toLowerCase()} matches on this page`}</h3>
          {filter === 'all' && <p>Scores and ball-by-ball updates will appear here once match coverage is available.</p>}
        </div>}
        {groups.map(group => {
          const items = visible?.filter(match => match.status === group)
          return items?.length ? <section className="match-group" key={group}>
            <h3>{statuses[group]}</h3>
            <div className="match-grid">{items.map(match => <MatchCard key={match.id} match={match} />)}</div>
          </section> : null
        })}
        {more && <button className="button button-outline" disabled={loading} onClick={() => {
          setLoading(true); setPages(value => value + 1)
        }}>{loading ? 'Loading…' : 'Load more matches'}</button>}
      </section>
    </>
  )
}
