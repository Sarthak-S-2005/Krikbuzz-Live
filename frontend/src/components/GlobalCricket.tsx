import { ChevronDown, ChevronLeft, ChevronRight, Menu, X } from 'lucide-react'
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { useCachedCricket } from '../hooks/useCachedCricket'
import { browserTimezone, categories, discoveryApi, type DiscoveryMatch, type DiscoveryWindow, type EntityLink, type Navigation } from '../services/cricketDiscovery'
import { CacheNotice, CompactMatch, DiscoveryLoading, WindowEmpty } from './DiscoveryFixtures'
import { phaseLabels } from './ExternalCricket'

const seriesGroups = {
  current: 'Current Series', upcoming: 'Upcoming Series', recent: 'Recent Series',
  international: 'International Series', domestic: 'Domestic Competitions', franchise: 'Franchise Leagues', women: 'Women’s Cricket',
}
const teamGroups = {
  india: 'India Cricket', international: 'International Men’s Teams', women: 'International Women’s Teams',
  associate: 'Associate Nations', indian_domestic: 'Indian Domestic Teams', other_domestic: 'Other Domestic Teams',
  franchise: 'Franchise Teams', youth: 'Youth and Development Teams',
}
type MenuName = 'Series' | 'Teams' | 'More'

function MenuGroups({ groups, data, route, close }: {
  groups: Record<string, string>; data?: Record<string, EntityLink[]>; route: 'series' | 'teams'; close: () => void
}) {
  return <div className="cricket-menu-grid">
    {Object.entries(groups).flatMap(([key, title]) => {
      const entries = data?.[key] ?? []
      return entries.length ? [<section key={key}>
        <h2>{title}</h2>
        {entries.map(entry => <Link key={entry.id} to={`/${route}/${entry.id}`} onClick={close}>{entry.name}</Link>)}
      </section>] : []
    })}
  </div>
}

export function CricketNavigation({ data }: { data?: Navigation | null }) {
  const { session } = useAuth()
  const { pathname, search } = useLocation()
  const [open, setOpen] = useState<MenuName | null>(null)
  const [mobile, setMobile] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const mobileButton = useRef<HTMLButtonElement>(null)
  const triggers = useRef<Partial<Record<MenuName, HTMLButtonElement | null>>>({})
  const panel = useRef<HTMLDivElement>(null)
  const keyboardOpen = useRef(false)
  const id = useId()

  const close = useCallback(() => {
    setOpen(null)
    setMobile(false)
  }, [])

  useEffect(close, [pathname, search, close])
  useEffect(() => {
    if (open && keyboardOpen.current) {
      panel.current?.querySelector<HTMLElement>('a')?.focus()
      keyboardOpen.current = false
    }
  }, [open])

  useEffect(() => {
    if (!open && !mobile) return
    function outside(event: PointerEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) close()
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      event.preventDefault()
      if (open) {
        setOpen(null)
        triggers.current[open]?.focus()
      } else {
        setMobile(false)
        mobileButton.current?.focus()
      }
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [open, mobile, close])

  function menu(label: MenuName, content: ReactNode) {
    const active = label !== 'More' && pathname.startsWith(`/${label.toLowerCase()}`)
    return <div className="cricket-nav-item">
      <button type="button" className="cricket-nav-link" data-active={active}
        aria-expanded={open === label} aria-controls={open === label ? `${id}-panel` : undefined}
        ref={node => { triggers.current[label] = node }}
        onClick={() => setOpen(open === label ? null : label)}
        onKeyDown={event => {
          if (event.key === 'ArrowDown') {
            event.preventDefault()
            if (open === label) panel.current?.querySelector<HTMLElement>('a')?.focus()
            else {
              keyboardOpen.current = true
              setOpen(label)
            }
          }
        }}>
        {label}<ChevronDown size={14} aria-hidden="true" />
      </button>
      {open === label && <div className="cricket-menu panel" ref={panel} id={`${id}-panel`}>
        {content}
      </div>}
    </div>
  }

  return <div className="cricket-navigation" ref={root}>
    <button className="button button-outline cricket-mobile-button" ref={mobileButton} type="button"
      aria-expanded={mobile} aria-controls={`${id}-nav`} onClick={mobile ? close : () => setMobile(true)}>
      {mobile ? <X size={16} aria-hidden="true" /> : <Menu size={16} aria-hidden="true" />} Menu
    </button>
    <nav id={`${id}-nav`} className="cricket-nav" data-mobile-open={mobile} aria-label="Main navigation">
      <NavLink to="/" end className="cricket-nav-link" onClick={close}>Match centre</NavLink>
      <NavLink to="/live" className="cricket-nav-link" onClick={close}>Live Scores</NavLink>
      <NavLink to="/schedule" className="cricket-nav-link" onClick={close}>Schedule</NavLink>
      <NavLink to="/results" className="cricket-nav-link" onClick={close}>Results</NavLink>
      {menu('Series', <>
        <NavLink className="cricket-menu-index" to="/series" onClick={close}>View all series <ChevronRight size={15} aria-hidden="true" /></NavLink>
        <MenuGroups groups={seriesGroups} data={data?.series} route="series" close={close} />
      </>)}
      {menu('Teams', <>
        <NavLink className="cricket-menu-index" to="/teams" onClick={close}>View all teams <ChevronRight size={15} aria-hidden="true" /></NavLink>
        <MenuGroups groups={teamGroups} data={data?.teams} route="teams" close={close} />
      </>)}
      <NavLink to="/india" className="cricket-nav-link india-nav-link" onClick={close}>India Cricket</NavLink>
      {menu('More', <div className="cricket-menu-more">
        <NavLink to="/predictions/upcoming" onClick={close}>Predictions</NavLink>
        <NavLink to="/leaderboard" onClick={close}>Leaderboard</NavLink>
        {session.status === 'authenticated' && <NavLink to="/account/favorites" onClick={close}>Saved matches</NavLink>}
        {session.status === 'authenticated' && session.user.role === 'admin' &&
          <NavLink to="/admin" onClick={close}>Manage matches</NavLink>}
      </div>)}
    </nav>
  </div>
}

const windows: { id: DiscoveryWindow; label: string }[] = [
  { id: 'all', label: 'All' }, { id: 'live', label: 'Live Now' }, { id: 'today', label: 'Today' },
  { id: 'upcoming', label: 'Upcoming' }, { id: 'recent', label: 'Recent' },
]

function MatchDirectory({ window }: { window: DiscoveryWindow }) {
  const [page, setPage] = useState(0)
  const read = useCallback((signal: AbortSignal) => discoveryApi.fixtures(signal,
    new URLSearchParams({ window, order: 'priority', tz: browserTimezone(), limit: '36', offset: String(page * 36) })), [window, page])
  const { data, unavailable, retry } = useCachedCricket(read)
  const allGroups = new Map<string, { id: string | null; name: string; items: DiscoveryMatch[] }[]>()
  for (const match of data?.items ?? []) {
    const groups = allGroups.get(match.category) ?? []
    const group = groups.find(item => item.id === match.series_id)
    if (group) group.items.push(match)
    else groups.push({ id: match.series_id, name: match.series_name ?? 'Series unavailable', items: [match] })
    allGroups.set(match.category, groups)
  }
  return <div className="global-directory-body">
    {!data && !unavailable && <DiscoveryLoading />}
    <CacheNotice info={data} unavailable={unavailable} retry={retry} />
    {data?.items.length === 0 && <WindowEmpty info={data} />}
    <div className="directory-grid">
      {Object.entries(categories).map(([key, label]) => {
        const groups = allGroups.get(key)
        return groups && <section className="directory-category" key={key}>
          <h3>{label}</h3>
          {groups.map(group => <div key={group.id ?? 'missing'} className="directory-series">
            <h4>{group.id ? <Link to={`/series/${group.id}`}>{group.name}</Link> : group.name}</h4>
            {group.items.map(match => <CompactMatch key={match.id} match={match} />)}
          </div>)}
        </section>
      })}
    </div>
    {(page > 0 || data?.has_more) && <div className="match-pagination">
      <button type="button" className="button button-outline" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
      <span>Page {page + 1}</span>
      <button type="button" className="button button-outline" disabled={!data?.has_more} onClick={() => setPage(page + 1)}>Next</button>
    </div>}
  </div>
}

export function CricketStrip({ data, unavailable }: { data?: Navigation | null; unavailable: boolean }) {
  const list = useRef<HTMLDivElement>(null)
  const [expanded, setExpanded] = useState(false)
  const [window, setWindow] = useState<DiscoveryWindow>('all')
  const { pathname } = useLocation()
  useEffect(() => setExpanded(false), [pathname])
  const matches = data?.ticker ?? []
  return <aside className="cricket-strip" aria-label="Global match discovery">
    <div className="page-width cricket-strip-inner">
      <div className="cricket-ticker">
        {matches.length > 0 ? <>
          <div className="ticker-scroller" ref={list} aria-label="Match ticker">
            {matches.map(match => <Link className="ticker-match" key={match.id} to={`/real-matches/${match.id}`}>
              <span className="ticker-state">{phaseLabels[match.phase]} <span>· CricketData{match.stale ? ' · Stale' : ''}</span></span>
              <strong>{match.teams.map(team => team.code || team.name).join(' vs ')}</strong>
              <span className="ticker-score">{match.team_scores?.filter(Boolean).join(' · ') ||
                match.result || match.status_text || match.series_name || phaseLabels[match.phase]}</span>
            </Link>)}
          </div>
          {matches.length > 2 && <div className="ticker-arrows">
            <button type="button" className="button button-quiet" aria-label="Scroll matches left"
              onClick={() => list.current?.scrollBy({ left: -500, behavior: 'smooth' })}><ChevronLeft size={18} /></button>
            <button type="button" className="button button-quiet" aria-label="Scroll matches right"
              onClick={() => list.current?.scrollBy({ left: 500, behavior: 'smooth' })}><ChevronRight size={18} /></button>
          </div>}
        </> : <span className="ticker-empty">{unavailable || data?.health?.status === 'degraded' ?
          'Cricket cache unavailable' : data?.health?.status === 'disabled' ? 'Real-world cricket disabled' :
            data?.health?.status === 'ok' ? 'No fixtures in the current cache' : 'Cricket fixtures'}</span>}
        <button type="button" className="button button-outline directory-toggle" aria-expanded={expanded}
          aria-controls={expanded ? 'global-directory' : undefined} onClick={() => setExpanded(!expanded)}>
          Matches <ChevronDown size={15} aria-hidden="true" />
        </button>
      </div>
      {expanded && <section id="global-directory" className="global-directory" aria-label="Match directory">
        <div className="match-filters" role="group" aria-label="Directory window">
          {windows.map(item => <button key={item.id} type="button" className="button button-outline"
            aria-pressed={window === item.id} onClick={() => setWindow(item.id)}>{item.label}</button>)}
        </div>
        <MatchDirectory key={window} window={window} />
      </section>}
    </div>
  </aside>
}
