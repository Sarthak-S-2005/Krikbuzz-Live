import { ArrowLeft } from 'lucide-react'
import { useCallback, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ExternalFlags, ExternalTeams, LocalTime } from '../components/ExternalCricket'
import { CoverageNotice, IntelligencePanel } from '../components/MatchIntelligencePanels'
import { useCachedCricket } from '../hooks/useCachedCricket'
import { externalCricketApi, type ExternalMatch } from '../services/externalCricket'
import { matchIntelligence, matchTabs, type MatchTab } from '../services/externalIntelligence'

const tabs = Object.keys(matchTabs) as MatchTab[]

export function ExternalMatchDetail() {
  const { matchId } = useParams()
  return <ExternalMatchScorecard key={matchId} id={matchId ?? ''} />
}

function ExternalMatchScorecard({ id }: { id: string }) {
  const read = useCallback((signal: AbortSignal) => externalCricketApi.detail(id, signal), [id])
  const { data: match, unavailable, retry } = useCachedCricket(read)
  return <div className="external-detail">
    <Link className="button button-outline" to="/"><ArrowLeft size={16} aria-hidden="true" /> Match centre</Link>
    {unavailable && <div className="panel match-feedback">
      <p role="alert">{match ? 'Score updates are unavailable. Showing the last loaded score.' : 'This real-world match is unavailable.'}</p>
      <button className="button button-outline" type="button" onClick={retry}>Retry scorecard</button>
    </div>}
    {!match && !unavailable && <p className="panel match-feedback" role="status">Loading real-world match…</p>}
    {match && <MatchHub match={match} />}
  </div>
}

function MatchHub({ match }: { match: ExternalMatch }) {
  const [search, setSearch] = useSearchParams()
  const value = search.get('tab') ?? 'summary'
  const active = tabs.find(tab => tab === value) ?? 'summary'
  const buttons = useRef<Partial<Record<MatchTab, HTMLButtonElement | null>>>({})
  const [toss, setToss] = useState('')
  const shareToss = useCallback((text: string) => setToss(text), [])
  const activeLabel = active === 'summary' && match.status === 'live' ? 'Live' : matchTabs[active]
  function select(tab: MatchTab) {
    const next = new URLSearchParams(search)
    next.set('tab', tab)
    setSearch(next, { preventScrollReset: true })
  }

  return <>
    <header className="panel score-header hub-header">
      <ExternalFlags match={match} />
      <h1>{match.name}</h1>
      <div className="external-match-meta">
        {match.series_name && <span>{match.series_name}</span>}
        {match.venue && <span>{match.venue}</span>}
        <span><LocalTime value={match.scheduled_at} /></span>
      </div>
      <ExternalTeams match={match} />
      {(match.result ?? match.status_text) && <p className="external-result">{match.result ?? match.status_text}</p>}
      {toss && <p className="match-meta">{toss}</p>}
      <div className="external-match-source">
        <a href="https://cricketdata.org/">Data from CricketData</a>
        <span>Cache synced <LocalTime value={match.last_synced_at} /></span>
        {match.provider_updated_at && <span>Provider update <LocalTime value={match.provider_updated_at} /></span>}
      </div>
    </header>
    {match.stale && <p className="panel match-feedback">These scores are from the last successful update and may have changed.</p>}
    <nav className="hub-tab-nav" aria-label="Match information">
      <div className="hub-tabs" role="tablist" aria-label="Match views">
        {tabs.map((tab, index) => <button key={tab} type="button" role="tab" id={`match-tab-${tab}`}
          ref={node => { buttons.current[tab] = node }} tabIndex={tab === active ? 0 : -1}
          aria-controls="match-hub-panel" aria-selected={tab === active} onClick={() => select(tab)}
          onKeyDown={event => {
            const target = event.key === 'ArrowRight' ? tabs[(index + 1) % tabs.length] :
              event.key === 'ArrowLeft' ? tabs[(index + tabs.length - 1) % tabs.length] :
                event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs.at(-1) : undefined
            if (target) {
              event.preventDefault()
              select(target)
              buttons.current[target]?.focus()
            }
          }}>
          {tab === 'summary' && match.status === 'live' ? 'Live' : matchTabs[tab]}
        </button>)}
      </div>
    </nav>
    <section className="panel external-scorecard" role="tabpanel" id="match-hub-panel" aria-labelledby={`match-tab-${active}`}>
      <h2>{activeLabel}</h2>
      <TabContent key={active} match={match} tab={active} label={activeLabel} onToss={shareToss} />
    </section>
  </>
}

function TabContent({ match, tab, label, onToss }: { match: ExternalMatch; tab: MatchTab; label: string; onToss: (text: string) => void }) {
  const [innings, setInnings] = useState('')
  const [over, setOver] = useState('')
  const [page, setPage] = useState(0)
  const read = useCallback(async (signal: AbortSignal) => {
    const data = await matchIntelligence(match.id, tab, signal, innings, over, page)
    if (!signal.aborted && data.info?.toss_winner) {
      onToss(`Toss · ${data.info.toss_winner}${data.info.toss_decision ? ` chose to ${data.info.toss_decision}` : ''}`)
    }
    return data.coverage ? data : null
  }, [match.id, tab, innings, over, page, onToss])
  const { data, unavailable, retry } = useCachedCricket(read)
  const fallback = tab === 'info' || tab === 'summary' || tab === 'scorecard' || tab === 'highlights'
  return <>
    {unavailable && <div className="match-feedback">
      <p role="alert">{data ? 'The detailed cache could not refresh. Showing previously loaded data.' : 'Detailed match information could not load.'}</p>
      <button className="button button-outline" type="button" onClick={retry}>Retry details</button>
    </div>}
    {!data && !unavailable && !fallback && <p role="status">Loading match details…</p>}
    <CoverageNotice state={data?.coverage} label={tab === 'summary' ? 'Delivery detail' : label} />
    {(!!data?.innings.length || !!data?.available_overs.length) && <div className="hub-selects">
      {!!data?.innings.length && <label className="form-field">Innings
        <select value={innings || data.innings[0].id} onChange={event => { setInnings(event.target.value); setOver(''); setPage(0) }}>
          {data.innings.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>}
      {tab === 'overs' && !!data?.available_overs.length && <label className="form-field">Over
        <select value={over} onChange={event => { setOver(event.target.value); setPage(0) }}>
          <option value="">All available overs</option>
          {data.available_overs.map(value => <option key={value} value={value}>Over {value}</option>)}
        </select>
      </label>}
    </div>}
    {(data || fallback) && <IntelligencePanel tab={tab} match={match} data={data} />}
    {(page > 0 || data?.has_more) && <nav className="match-pagination" aria-label="Match detail pages">
      <button className="button button-outline" type="button" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
      <span>Page {page + 1}</span>
      <button className="button button-outline" type="button" disabled={!data?.has_more} onClick={() => setPage(page + 1)}>Next</button>
    </nav>}
  </>
}
