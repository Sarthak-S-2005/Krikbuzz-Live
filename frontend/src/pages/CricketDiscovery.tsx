
import { ArrowLeft, ArrowUpRight, ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { CacheNotice, CompactMatch, DiscoveryLoading, FixtureSection, WindowEmpty } from '../components/DiscoveryFixtures'
import { LocalTime } from '../components/ExternalCricket'
import { useCachedCricket } from '../hooks/useCachedCricket'
import {
  browserTimezone, categories, discoveryApi, type Category, type DiscoveryOptions, type DiscoveryPage, type DiscoveryWindow,
  type EntityLink, type SeriesDetail, type SeriesSummary, type TeamDetail, type TeamSummary,
} from '../services/cricketDiscovery'

const formats = ['T20', 'T20I', 'ODI', 'Test', 'T10', 'List A', 'First-class', 'The Hundred']
const states = { current: 'Current', upcoming: 'Upcoming', recent: 'Recent' } as const
const teamTitles: Record<Category, string> = {
  international: 'International Men’s Teams', women: 'Women’s Teams', associate: 'Associate Nations',
  domestic: 'Other Domestic Teams', franchise: 'Franchise Teams', youth: 'Youth and Development Teams',
  other: 'Other / Unclassified',
}
const uuidPattern = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i

function Header({ title, children }: { title: string; children: ReactNode }) {
  return <header className="panel discovery-header"><h1>{title}</h1><div>{children}</div></header>
}

function useFilters() {
  const [params, setParams] = useSearchParams()
  function change(key: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    if (key !== 'page') next.delete('page')
    setParams(next, { preventScrollReset: true })
  }
  const raw = Number(params.get('page') ?? '1')
  const page = Number.isInteger(raw) ? Math.max(1, Math.min(raw, 63)) : 1
  return { params, change, page }
}

function query(params: URLSearchParams, fields: string[], page: number, size = 24) {
  const result = new URLSearchParams({ limit: String(size), offset: String((page - 1) * size) })
  for (const key of fields) {
    const value = params.get(key)?.trim()
    if (!value) continue
    if (key === 'q') result.set(key, value.replace(/[\u0000-\u001f\u007f]/g, ' ').slice(0, 120))
    else if (key === 'category' && Object.hasOwn(categories, value)) result.set(key, value)
    else if (key === 'state' && Object.hasOwn(states, value)) result.set(key, value)
    else if (key === 'format' && formats.includes(value)) result.set(key, value)
    else if (key === 'country') result.set(key, value.slice(0, 80))
    else if (key === 'india' && value === 'true') result.set(key, 'true')
    else if ((key === 'team' || key === 'series') && uuidPattern.test(value)) result.set(key, value)
    else if (key === 'day' && /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(Date.parse(value))) result.set(key, value)
  }
  return result
}

function SearchBox({ value, onSearch }: { value: string; onSearch: (value: string) => void }) {
  const [draft, setDraft] = useState(value)
  useEffect(() => setDraft(value), [value])
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSearch(draft.trim())
  }
  return <form className="match-search" role="search" onSubmit={submit}>
    <label className="form-field">Search cricket
      <input type="search" value={draft} maxLength={120} onChange={event => setDraft(event.target.value)}
        placeholder="Team, series or venue" />
    </label>
    <button type="submit" className="button button-outline"><Search size={15} aria-hidden="true" /> Search</button>
  </form>
}

function Select({ label, value, options, change }: {
  label: string; value: string; options: [string, string][]; change: (value: string) => void
}) {
  return <label className="form-field">{label}
    <select value={value} onChange={event => change(event.target.value)}>
      <option value="">All</option>
      {value && !options.some(([id]) => id === value) && <option value={value}>Selected {label.toLowerCase()}</option>}
      {options.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select>
  </label>
}

function filterOptions(data: DiscoveryOptions | null, dataSet: 'series' | 'teams' | 'countries'): [string, string][] {
  if (dataSet === 'countries') return (data?.countries ?? []).map(value => [value, value])
  return (data?.[dataSet] ?? []).map(value => [value.id, value.name])
}

function Pager({ page, more, change }: { page: number; more?: boolean; change: (page: number) => void }) {
  return (page > 1 || more) && <nav className="match-pagination" aria-label="Discovery pages">
    <button type="button" className="button button-outline" disabled={page === 1} onClick={() => change(page - 1)}>Previous</button>
    <span>Page {page}</span>
    <button type="button" className="button button-outline" disabled={!more || page === 63} onClick={() => change(page + 1)}>Next</button>
  </nav>
}

function localDay() {
  const date = new Date()
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(value => String(value).padStart(2, '0')).join('-')
}

function DateFilter({ value, change }: { value: string; change: (value: string) => void }) {
  function shift(days: number) {
    const date = new Date(`${value || localDay()}T12:00:00Z`)
    date.setUTCDate(date.getUTCDate() + days)
    change(date.toISOString().slice(0, 10))
  }
  return <div className="discovery-date">
    <button type="button" className="button button-outline" aria-label="Previous date" onClick={() => shift(-1)}><ChevronLeft size={16} /></button>
    <label className="form-field">Fixture date
      <input type="date" value={value} onChange={event => change(event.target.value)} />
    </label>
    <button type="button" className="button button-outline" aria-label="Next date" onClick={() => shift(1)}><ChevronRight size={16} /></button>
    {value && <button type="button" className="button button-quiet" onClick={() => change('')}>Clear date</button>}
  </div>
}

const windowPages = {
  live: { title: 'Live Scores', description: 'Matches currently marked in progress by CricketData.' },
  upcoming: { title: 'Schedule', description: 'Upcoming matches in the provider’s cached schedule.' },
  recent: { title: 'Results', description: 'Results in the provider cache. When a finish time is unavailable, dates use the best recorded fixture evidence.' },
}

export function FixtureDiscovery({ window }: { window: keyof typeof windowPages }) {
  const { params, change, page } = useFilters()
  const { data: options } = useCachedCricket(discoveryApi.options)
  const filters = query(params, ['q', 'category', 'format', 'country', 'series', 'team', 'day', 'india'], page)
  const queryString = new URLSearchParams({ ...Object.fromEntries(filters), window, tz: browserTimezone() }).toString()
  const info = windowPages[window]
  const selected = (key: string) => filters.get(key) ?? ''
  return <div className="discovery-page">
    <Header title={info.title}><p>{info.description}</p></Header>
    <div className="panel discovery-filters">
      <SearchBox value={selected('q')} onSearch={value => change('q', value)} />
      <Select label="Category" value={selected('category')} options={Object.entries(categories)} change={value => change('category', value)} />
      <Select label="Match format" value={selected('format')} options={formats.map(value => [value, value])} change={value => change('format', value)} />
      <Select label="Country" value={selected('country')} options={filterOptions(options, 'countries')} change={value => change('country', value)} />
      <Select label="Series" value={selected('series')} options={filterOptions(options, 'series')} change={value => change('series', value)} />
      <Select label="Team" value={selected('team')} options={filterOptions(options, 'teams')} change={value => change('team', value)} />
      {window !== 'live' && <DateFilter value={selected('day')} change={value => change('day', value)} />}
    </div>
    <FixtureResults key={queryString} queryString={queryString} page={page} change={value => change('page', String(value))} />
  </div>
}

function FixtureResults({ queryString, page, change }: { queryString: string; page: number; change: (page: number) => void }) {
  const read = useCallback((signal: AbortSignal) => discoveryApi.fixtures(signal, new URLSearchParams(queryString)), [queryString])
  const { data, unavailable, retry } = useCachedCricket(read)
  return <>
    {!data && !unavailable && <DiscoveryLoading />}
    <CacheNotice info={data} unavailable={unavailable} retry={retry} />
    {data?.items.length === 0 && <WindowEmpty info={data} />}
    <div className="compact-match-grid">
      {data?.items.map(match => <CompactMatch key={match.id} match={match} />)}
    </div>
    <Pager page={page} more={data?.has_more} change={change} />
  </>
}

export function EntityDirectory({ kind }: { kind: 'series' | 'teams' }) {
  const { params, change, page } = useFilters()
  const { data: options } = useCachedCricket(discoveryApi.options)
  const filters = query(params, ['q', 'category', 'country', 'state', 'team', 'india'], page)
  const queryString = filters.toString()
  const isSeries = kind === 'series'
  return <div className="discovery-page">
    <Header title={isSeries ? 'Series' : 'Teams'}>
      <p>{isSeries ? 'Series and competitions found in the CricketData fixture cache.' :
        'Find representative, domestic, franchise and development teams in the cached fixtures.'}</p>
    </Header>
    <div className="panel discovery-filters">
      <SearchBox value={filters.get('q') ?? ''} onSearch={value => change('q', value)} />
      <Select label="Category" value={filters.get('category') ?? ''} options={Object.entries(categories)} change={value => change('category', value)} />
      <Select label="Country" value={filters.get('country') ?? ''} options={filterOptions(options, 'countries')} change={value => change('country', value)} />
      {isSeries && <>
        <Select label="Fixture activity" value={filters.get('state') ?? ''} options={Object.entries(states)} change={value => change('state', value)} />
        <Select label="Team" value={filters.get('team') ?? ''} options={filterOptions(options, 'teams')} change={value => change('team', value)} />
      </>}
      <label className="discovery-checkbox"><input type="checkbox" checked={filters.get('india') === 'true'}
        onChange={event => change('india', event.target.checked ? 'true' : '')} /> India Cricket</label>
    </div>
    <EntityResults key={`${kind}:${queryString}`} kind={kind} queryString={queryString} page={page} change={value => change('page', String(value))} />
  </div>
}

function EntityCard({ item, kind }: { item: TeamSummary | SeriesSummary; kind: 'series' | 'teams' }) {
  return <Link className="panel discovery-entity-card" to={`/${kind}/${item.id}`}>
    <span className="discovery-entity-head">
      {kind === 'teams' && <span className="team-code">{item.code || item.name.split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase()}</span>}
      <strong>{item.name}</strong><ArrowUpRight size={17} aria-hidden="true" />
    </span>
    <span className="match-meta">
      {[categories[item.category], item.country, 'season' in item ? item.season : null,
        `${item.fixture_count} cached ${item.fixture_count === 1 ? 'fixture' : 'fixtures'}`].filter(Boolean).join(' · ')}
    </span>
    {'states' in item && item.states.length > 0 && <span className="match-flags">
      {item.states.map(state => <span className="match-tag" key={state}>{states[state]} fixtures</span>)}
    </span>}
  </Link>
}

function EntityResults({ kind, queryString, page, change }: {
  kind: 'series' | 'teams'; queryString: string; page: number; change: (page: number) => void
}) {
  const read = useCallback((signal: AbortSignal) => kind === 'series' ? discoveryApi.series(signal, new URLSearchParams(queryString)) :
    discoveryApi.teams(signal, new URLSearchParams(queryString)), [kind, queryString])
  const { data, unavailable, retry } = useCachedCricket<DiscoveryPage<TeamSummary | SeriesSummary>>(read)
  const groups = new Map<string, (TeamSummary | SeriesSummary)[]>()
  for (const item of data?.items ?? []) {
    const label = kind === 'series' ? 'Available series' : item.category === 'domestic' && item.country === 'India'
      ? 'Indian Domestic Teams' : teamTitles[item.category]
    const bucket = groups.get(label) ?? []
    bucket.push(item)
    groups.set(label, bucket)
  }
  return <>
    {!data && !unavailable && <DiscoveryLoading />}
    <CacheNotice info={data} unavailable={unavailable} retry={retry} />
    {data?.items.length === 0 && <p className="panel match-feedback">No {kind} match this selection in the cache.</p>}
    {[...groups].map(([label, items]) => <section className="discovery-section" key={label}>
      <h2>{label}</h2>
      <div className="discovery-entity-grid">{items.map(item => <EntityCard key={item.id} item={item} kind={kind} />)}</div>
    </section>)}
    <Pager page={page} more={data?.has_more} change={change} />
  </>
}

function EntityLinks({ items, kind }: { items: EntityLink[]; kind: 'teams' | 'series' }) {
  return <ul className="discovery-links">
    {items.map(item => <li key={item.id}>
      <Link to={`/${kind}/${item.id}`}>
        <strong>{item.name}</strong>
        <span>{item.country || categories[item.category]}</span>
      </Link>
    </li>)}
  </ul>
}

export function DiscoveryDetail({ kind }: { kind: 'series' | 'teams' }) {
  const { entityId = '' } = useParams()
  return <EntityDetails key={`${kind}:${entityId}`} kind={kind} id={entityId} />
}

function EntityDetails({ kind, id }: { kind: 'series' | 'teams'; id: string }) {
  const read = useCallback((signal: AbortSignal) => kind === 'series' ? discoveryApi.seriesDetail(signal, id) :
    discoveryApi.teamDetail(signal, id), [kind, id])
  const { data, unavailable, retry } = useCachedCricket<SeriesDetail | TeamDetail>(read)
  const entity = kind === 'series' ? 'series' : 'team'
  const [tab, setTab] = useState<'overview' | DiscoveryWindow | 'related'>('overview')
  const relatedLabel = kind === 'series' ? 'Teams' : 'Series'
  return <div className="discovery-page">
    <Link to={`/${kind}`} className="discovery-back"><ArrowLeft size={16} aria-hidden="true" /> All {kind}</Link>
    {!data && !unavailable && <DiscoveryLoading />}
    <CacheNotice unavailable={unavailable} retry={retry} />
    {data && <>
      <Header title={data.name}>
        <p>{[data.code, categories[data.category], data.country, 'season' in data ? data.season : null].filter(Boolean).join(' · ')}</p>
        <p className="match-meta">{data.fixture_count} cached fixtures · CricketData · Last seen <LocalTime value={data.last_synced_at} /></p>
      </Header>
      <div className="match-filters" role="group" aria-label="Detail sections">
        {([['overview', 'Overview'], ['live', 'Live'], ['upcoming', 'Schedule'], ['recent', 'Results'], ['related', relatedLabel]] as const)
          .map(([key, label]) => <button className="button button-outline" key={key} type="button"
            aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}
      </div>
      {tab === 'overview' && <>
        <section className="panel discovery-overview">
          <h2>Overview</h2>
          <p>Based on fixtures available in the provider cache.</p>
          {'teams' in data ? <>
            <p>First listed start <LocalTime value={data.starts_at} /> · Last listed start <LocalTime value={data.ends_at} /></p>
            {data.venues.length > 0 && <p>Known venues · {data.venues.join(' · ')}</p>}
          </> : data.formats.length > 0 && <p>Formats · {data.formats.join(' · ')}</p>}
        </section>
        <FixtureSection title="Available matches" window="all" entity={entity} id={id} />
      </>}
      {tab === 'related' && <section className="discovery-section">
        <h2>{relatedLabel}</h2>
        {('teams' in data ? data.teams : data.series).length === 0 && <p>No linked {relatedLabel.toLowerCase()} in the cache.</p>}
        {'teams' in data ? <EntityLinks items={data.teams} kind="teams" /> : <EntityLinks items={data.series} kind="series" />}
      </section>}
      {tab !== 'overview' && tab !== 'related' &&
        <FixtureSection key={tab} title={tab === 'live' ? 'Live matches' : tab === 'upcoming' ? 'Schedule' : 'Results'} window={tab} entity={entity} id={id} />}
    </>}
  </div>
}

const indiaWindows = [['live', 'Live matches', '/live'], ['upcoming', 'Upcoming fixtures', '/schedule'], ['recent', 'Recent results', '/results']] as const

export function IndiaCricket() {
  const { params, change } = useFilters()
  const value = params.get('category') ?? ''
  const category = Object.hasOwn(categories, value) ? value : ''
  return <div className="discovery-page">
    <Header title="India Cricket">
      <p>India’s representative teams, domestic competitions and franchises in the CricketData cache.</p>
    </Header>
    <div className="panel discovery-filters india-filters">
      <Select label="Category" value={category} options={Object.entries(categories)} change={value => change('category', value)} />
      <Link className="button button-outline" to="/series?india=true">India series</Link>
      <Link className="button button-outline" to="/teams?india=true">India teams</Link>
    </div>
    <IndiaResults key={category} category={category} />
  </div>
}

function IndiaResults({ category }: { category: string }) {
  const read = useCallback((signal: AbortSignal) => discoveryApi.india(signal, new URLSearchParams(category ? { category } : {})), [category])
  const { data, unavailable, retry } = useCachedCricket(read)
  return <>
    {!data && !unavailable && <DiscoveryLoading />}
    <CacheNotice info={data} unavailable={unavailable} retry={retry} />
    {data && <>
      {indiaWindows.map(([window, title, route]) => <section className="discovery-section" key={window}>
        <div className="discovery-section-title"><h2>{title}</h2>
          <Link to={`${route}?${new URLSearchParams(category ? { india: 'true', category } : { india: 'true' })}`}>View all</Link></div>
        {data.matches[window].length ? <div className="compact-match-grid">
          {data.matches[window].map(match => <CompactMatch key={match.id} match={match} />)}
        </div> : <WindowEmpty info={data} />}
      </section>)}
      <div className="india-series-grid">
        {(['current', 'upcoming', 'recent'] as const).map(state => <section className="panel discovery-overview" key={state}>
          <h2>{states[state]} series</h2>
          {data.series[state].length ? <EntityLinks items={data.series[state]} kind="series" /> :
            <p className="match-meta">No matching series in the current cache window.</p>}
        </section>)}
      </div>
      <section className="discovery-section">
        <h2>Participating teams</h2>
        {data.teams.length ? <EntityLinks items={data.teams} kind="teams" /> : <p>No participating teams in this selection.</p>}
      </section>
    </>}
  </>
}
