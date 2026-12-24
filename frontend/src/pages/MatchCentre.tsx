import { Bookmark, CalendarDays, Radio, Search } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { MatchCard, statuses } from '../components/Cricket'
import { ExternalMatchResults } from '../components/ExternalMatchResults'
import { useAuth } from '../hooks/auth-context'
import { cricketApi, errorMessage } from '../services/cricket'
import type { Match, MatchFormat, MatchStatus } from '../types/cricket'
import stadium from '../assets/stadium.webp'

const groups = ['live', 'scheduled', 'completed'] as const
const localFormats = ['T20', 'ODI', 'Custom'] as const
const formats = ['T20', 'T20I', 'ODI', 'Test', 'T10', 'List A', 'First-class', 'The Hundred', 'Custom'] as const
const sources = [
  { value: 'external', label: 'Real-world' },
  { value: 'simulated', label: 'Simulated' },
  { value: 'manual', label: 'Manual' },
] as const
const localSources = [
  { simulated: true, title: 'Simulated matches' },
  { simulated: false, title: 'Manual matches' },
] as const
const PAGE_SIZE = 24
const MAX_PAGE = Math.floor(10000 / PAGE_SIZE) + 1

type Source = typeof sources[number]['value']
type Filters = { q: string; status?: MatchStatus; format?: string; source?: Source; page: number }

function readFilters(params: URLSearchParams): Filters {
  const status = groups.find(value => value === params.get('status'))
  const format = formats.find(value => value === params.get('format'))
  const page = Number(params.get('page'))
  return {
    q: (params.get('q') ?? '').replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, 120),
    status, format, source: sources.find(({ value }) => value === params.get('source'))?.value, page: Number.isInteger(page) && page >= 1 && page <= MAX_PAGE ? page : 1,
  }
}

function MatchResults({ q, status, format, source, page, onPage, clear }: Omit<Filters, 'format'> & {
  format?: MatchFormat;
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
        const results = await cricketApi.list(controller.signal, offset, PAGE_SIZE + 1, {
          q, status, format, liveFirst: true, simulated: source ? source === 'simulated' : undefined,
        })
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
  }, [offset, page, q, status, format, source, revision])

  const visible = matches?.slice(0, PAGE_SIZE)
  const filtered = Boolean(q || status || format || source)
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
    {localSources.map(({ simulated, title }) => {
      const fixtures = visible?.filter(match => match.simulated === simulated)
      return fixtures?.length ? <section key={title} className="match-group local-match-group">
        <h3>{title}</h3>
        {groups.map(group => {
          const items = fixtures.filter(match => match.status === group)
          return items.length > 0 && <div key={group} className="match-group">
            <h4>{statuses[group]}</h4>
            <div className="match-grid">{items.map(match => <MatchCard key={match.id} match={match} />)}</div>
          </div>
        })}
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
    <label className="form-field">Team, series or venue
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
  const localOnly = filters.source === 'simulated' || filters.source === 'manual'
  const availableFormats = localOnly ? localFormats : formats
  const heading = useRef<HTMLHeadingElement>(null)

  function update(change: Partial<Filters>) {
    const next = { ...filters, page: 1, ...change }
    const values = new URLSearchParams()
    if (next.q) values.set('q', next.q)
    if (next.status) values.set('status', next.status)
    if (next.format && ((next.source !== 'simulated' && next.source !== 'manual') ||
        localFormats.some(format => format === next.format))) values.set('format', next.format)
    if (next.source) values.set('source', next.source)
    if (next.page !== 1) values.set('page', String(next.page))
    setParams(values, { preventScrollReset: true })
  }

  return <>
    {state?.signedOut && <p className="notice" role="status">You’re logged out.</p>}
    <section className="match-hero" aria-labelledby="match-title">
      <img src={stadium} alt="" fetchPriority="high" />
      <div className="hero-copy">
        <h1 id="match-title">The Match <span>Centre.</span></h1>
        <p>Find live cricket, upcoming fixtures and recent results.</p>
        <div className="hero-actions">
          <Link className="button button-primary hero-button" to="/matches/demo">
            <Radio size={17} aria-hidden="true" /> Watch the live demo
          </Link>
          {session.status === 'authenticated' && <Link className="button button-outline hero-button" to="/account/favorites">
            <Bookmark size={17} aria-hidden="true" /> Saved matches
          </Link>}
        </div>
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
            <select value={availableFormats.find(format => format === filters.format) ?? ''} onChange={event => {
              update({ format: formats.find(format => format === event.target.value) })
            }}>
              <option value="">All formats</option>
              {availableFormats.map(format => <option key={format}>{format}</option>)}
            </select>
          </label>
        </div>
        <div className="match-filters" role="group" aria-label="Match source">
          <button className="button button-outline" type="button" aria-pressed={!filters.source}
            onClick={() => update({ source: undefined })}>All sources</button>
          {sources.map(({ value, label }) => <button key={value} className="button button-outline" type="button"
            aria-pressed={filters.source === value} onClick={() => update({ source: value })}>{label}</button>)}
        </div>
        <div className="match-filters" role="group" aria-label="Match status">
          {(['all', ...groups] as const).map(value => <button
            className="button button-outline" type="button" key={value} aria-pressed={(filters.status ?? 'all') === value}
            onClick={() => update({ status: value === 'all' ? undefined : value })}>{value === 'all' ? 'All matches' : statuses[value]}</button>)}
        </div>
      </div>
      {(!filters.source || filters.source === 'external') && <ExternalMatchResults {...filters} />}
      {localOnly && filters.format && !localFormats.some(value => value === filters.format) &&
        <p className="panel match-feedback">This match format is unavailable for the selected source.</p>}
      {filters.source !== 'external' && (!filters.format || localFormats.some(value => value === filters.format)) &&
        <MatchResults key={JSON.stringify(filters)} {...filters} format={localFormats.find(value => value === filters.format)}
          onPage={page => { update({ page }); heading.current?.focus() }}
          clear={() => { setParams({}); heading.current?.focus() }} />}
    </section>
  </>
}
