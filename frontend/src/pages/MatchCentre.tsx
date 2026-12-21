import { Bookmark, CalendarDays, Search } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { MatchCard, statuses } from '../components/Cricket'
import { useAuth } from '../hooks/auth-context'
import { cricketApi, errorMessage } from '../services/cricket'
import type { Match, MatchFormat, MatchStatus } from '../types/cricket'
import stadium from '../assets/stadium.webp'

const groups = ['live', 'scheduled', 'completed'] as const
const formats = ['T20', 'ODI', 'Custom'] as const
const PAGE_SIZE = 24
const MAX_PAGE = Math.floor(10000 / PAGE_SIZE) + 1

type Filters = { q: string; status?: MatchStatus; format?: MatchFormat; page: number }

function readFilters(params: URLSearchParams): Filters {
  const status = groups.find(value => value === params.get('status'))
  const format = formats.find(value => value === params.get('format'))
  const page = Number(params.get('page'))
  return {
    q: (params.get('q') ?? '').replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, 120),
    status, format, page: Number.isInteger(page) && page >= 1 && page <= MAX_PAGE ? page : 1,
  }
}

function MatchResults({ q, status, format, page, onPage, clear }: Filters & {
  onPage: (page: number) => void; clear: () => void
}) {
  const [matches, setMatches] = useState<Match[] | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [revision, setRevision] = useState(0)
  const offset = (page - 1) * PAGE_SIZE

  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    let inFlight = false
    const autoRefresh = page === 1 && (!status || status === 'live')

    async function load() {
      if (inFlight || controller.signal.aborted) return
      inFlight = true
      clearTimeout(timer)
      try {
        const results = await cricketApi.list(controller.signal, offset, PAGE_SIZE + 1, { q, status, format, liveFirst: true })
        if (!controller.signal.aborted) {
          setMatches(results)
          setError('')
        }
      } catch (cause) {
        if (!controller.signal.aborted) setError(errorMessage(cause))
      } finally {
        inFlight = false
        if (!controller.signal.aborted) {
          setLoading(false)
          if (autoRefresh && !document.hidden) timer = setTimeout(load, 30_000)
        }
      }
    }

    function visibilityChanged() {
      if (document.hidden) clearTimeout(timer)
      else void load()
    }

    if (autoRefresh) document.addEventListener('visibilitychange', visibilityChanged)
    void load()
    return () => {
      controller.abort()
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', visibilityChanged)
    }
  }, [offset, page, q, status, format, revision])

  const visible = matches?.slice(0, PAGE_SIZE)
  const filtered = Boolean(q || status || format)
  return <>
    {loading && <p className="panel match-feedback" role="status">Loading matches…</p>}
    {error && <div className="panel match-feedback">
      <p role="alert">{error}{matches && ' Showing the last loaded scores.'}</p>
      <button className="button button-outline" disabled={loading} onClick={() => {
        setLoading(true)
        setRevision(value => value + 1)
      }}>Retry</button>
    </div>}
    {visible?.length === 0 && <div className="panel empty-matches">
      <span className="empty-icon"><CalendarDays size={25} strokeWidth={1.7} aria-hidden="true" /></span>
      <h3>{page > 1 ? 'No matches on this page' : filtered ? 'No matches found' : 'No fixtures yet'}</h3>
      <p>{filtered ? 'Try another team or venue, or clear the filters.' : 'Fixtures and scores will appear here when matches are scheduled.'}</p>
      {filtered && <button className="button button-outline" onClick={clear}>Clear filters</button>}
    </div>}
    {groups.map(group => {
      const items = visible?.filter(match => match.status === group)
      return items?.length ? <section className="match-group" key={group}>
        <h3>{statuses[group]}</h3>
        <div className="match-grid">{items.map(match => <MatchCard key={match.id} match={match} />)}</div>
      </section> : null
    })}
    {(page > 1 || (matches?.length ?? 0) > PAGE_SIZE) && <nav className="match-pagination" aria-label="Match pages">
      <button className="button button-outline" disabled={page === 1} onClick={() => onPage(page - 1)}>Previous</button>
      <span>Page {page}</span>
      <button className="button button-outline" disabled={!matches || matches.length <= PAGE_SIZE || page >= MAX_PAGE}
        onClick={() => onPage(page + 1)}>Next</button>
    </nav>}
  </>
}

function MatchSearch({ query, onSearch }: { query: string; onSearch: (q: string) => void }) {
  const [draft, setDraft] = useState(query)
  useEffect(() => setDraft(query), [query])
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSearch(draft.trim())
  }
  return <form className="match-search" role="search" onSubmit={submit}>
    <label className="form-field">Team or venue
      <input type="search" value={draft} maxLength={120} onChange={event => setDraft(event.target.value)}
        placeholder="Search fixtures" />
    </label>
    <button className="button button-outline"><Search size={16} aria-hidden="true" /> Search</button>
  </form>
}

export function MatchCentre() {
  const { session } = useAuth()
  const { state } = useLocation()
  const [params, setParams] = useSearchParams()
  const filters = readFilters(params)
  const heading = useRef<HTMLHeadingElement>(null)

  function update(change: Partial<Filters>) {
    const next = { ...filters, page: 1, ...change }
    const values = new URLSearchParams()
    if (next.q) values.set('q', next.q)
    if (next.status) values.set('status', next.status)
    if (next.format) values.set('format', next.format)
    if (next.page !== 1) values.set('page', String(next.page))
    setParams(values, { preventScrollReset: true })
  }

  return <>
    {state?.signedOut && <p className="notice" role="status">You’re logged out.</p>}
    <section className="match-hero" aria-labelledby="match-title">
      <img src={stadium} alt="" fetchPriority="high" />
      <div className="hero-copy">
        <h1 id="match-title">The Match <span>Centre.</span></h1>
        <p>Your home for live cricket scores and ball-by-ball coverage.</p>
        {session.status === 'authenticated' && <Link className="button button-primary hero-button" to="/account/favorites">
          <Bookmark size={17} aria-hidden="true" /> Saved matches
        </Link>}
      </div>
    </section>
    <section className="matches-section" aria-labelledby="matches-title">
      <div className="section-heading">
        <span className="section-marker" aria-hidden="true" />
        <h2 id="matches-title" ref={heading} tabIndex={-1}>Matches</h2>
      </div>
      <div className="panel discovery-controls">
        <div className="discovery-inputs">
          <MatchSearch query={filters.q} onSearch={q => update({ q })} />
          <label className="form-field">Match format
            <select value={filters.format ?? ''} onChange={event => {
              update({ format: formats.find(format => format === event.target.value) })
            }}>
              <option value="">All formats</option>
              {formats.map(format => <option key={format}>{format}</option>)}
            </select>
          </label>
        </div>
        <div className="match-filters" role="group" aria-label="Match status">
          {(['all', ...groups] as const).map(value => <button
            className="button button-outline" type="button" key={value} aria-pressed={(filters.status ?? 'all') === value}
            onClick={() => update({ status: value === 'all' ? undefined : value })}>{value === 'all' ? 'All matches' : statuses[value]}</button>)}
        </div>
      </div>
      <MatchResults key={JSON.stringify(filters)} {...filters}
        onPage={page => { update({ page }); heading.current?.focus() }}
        clear={() => { setParams({}); heading.current?.focus() }} />
    </section>
  </>
}
