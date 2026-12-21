import { useEffect, useState } from 'react'
import { teamFor } from './Cricket'
import { cricketApi, errorMessage } from '../services/cricket'
import type { InningsAnalytics, Match, MatchAnalytics, OverAnalytics } from '../types/cricket'

function inningsFigures(innings: InningsAnalytics) {
  return innings.overs.reduce((totals, over) => ({
    dots: totals.dots + over.dots,
    fours: totals.fours + over.fours,
    sixes: totals.sixes + over.sixes,
  }), { dots: 0, fours: 0, sixes: 0 })
}

function OverTotal({ item, maximum, innings }: { item?: OverAnalytics; maximum: number; innings: number }) {
  if (!item) return <td aria-label="No deliveries">—</td>
  return <td>
    <strong>{item.total_runs}</strong>
    {item.legal_balls < 6 && <small> · {item.legal_balls}/6 balls</small>}
    <div className="over-track" aria-hidden="true">
      <span className={innings === 2 ? 'over-chase' : ''} style={{ width: `${100 * item.total_runs / maximum}%` }} />
    </div>
  </td>
}

function AnalyticsContent({ match }: { match: Match }) {
  const [data, setData] = useState<MatchAnalytics | null>(null)
  const [error, setError] = useState('')
  const stale = data !== null && data.sequence < match.last_sequence
  const id = match.id
  const sequence = data?.sequence

  useEffect(() => {
    if (error || (sequence !== undefined && !stale)) return
    const controller = new AbortController()
    async function load() {
      try {
        const result = await cricketApi.analytics(id, controller.signal)
        if (!controller.signal.aborted) setData(result)
      } catch (cause) {
        if (!controller.signal.aborted) setError(errorMessage(cause))
      }
    }
    let started = false
    function start() {
      if (started || (stale && document.hidden)) return
      started = true
      void load()
    }
    const timer = setTimeout(start, stale ? 2500 : 0)
    const resume = () => {
      if (!document.hidden && stale) start()
    }
    document.addEventListener('visibilitychange', resume)
    return () => {
      controller.abort()
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', resume)
    }
  }, [id, sequence, stale, error])

  const innings = data?.innings ?? []
  const mostOvers = Math.max(0, ...innings.map(item => item.overs.length))
  const maximum = Math.max(1, ...innings.map(item => item.overs.at(-1)?.total_runs ?? 0))
  return <>
    {!data && !error && <p role="status">Loading match analytics…</p>}
    {error && <div className="match-feedback">
      <p role="alert">{error}</p>
      <button className="button button-outline" onClick={() => setError('')}>Retry analytics</button>
    </div>}
    {data && stale && <p className="match-meta">Showing figures through scoring event {data.sequence}.</p>}
    {data && !mostOvers && <p className="match-meta">Analytics will appear after the first delivery.</p>}
    {mostOvers > 0 && <>
      <div className="analytics-summary">
        {innings.map(item => {
          const totals = inningsFigures(item)
          const team = teamFor(match, item.batting_team_id)
          return <section key={item.number}>
            <h3>{team.name}</h3>
            <p className="match-meta">Innings {item.number} · {item.completed ? 'Complete' : 'In progress'}</p>
            <dl>
              <div><dt>Dot balls</dt><dd>{totals.dots}</dd></div>
              <div><dt>Fours</dt><dd>{totals.fours}</dd></div>
              <div><dt>Sixes</dt><dd>{totals.sixes}</dd></div>
            </dl>
          </section>
        })}
      </div>
      <div className="analytics-scroll" tabIndex={0} role="region" aria-label="Runs by over">
        <table className="score-table over-table">
          <caption>Cumulative runs by over</caption>
          <thead><tr>
            <th scope="col">Over</th>
            {innings.map(item => <th scope="col" key={item.number}>{teamFor(match, item.batting_team_id).name}</th>)}
          </tr></thead>
          <tbody>{Array.from({ length: mostOvers }, (_, index) => <tr key={index}>
            <th scope="row">{index + 1}</th>
            {innings.map(item => <OverTotal key={item.number} item={item.overs[index]} maximum={maximum} innings={item.number} />)}
          </tr>)}</tbody>
        </table>
      </div>
      <p className="match-meta">Dot balls are legal deliveries with zero runs.</p>
    </>}
  </>
}

export function MatchAnalyticsPanel({ match }: { match: Match }) {
  const [open, setOpen] = useState(false)
  return <section className="panel cricket-panel analytics-panel" id="analytics" tabIndex={-1} aria-labelledby="analytics-title">
    <div className="match-section-heading">
      <h2 id="analytics-title">Match analytics</h2>
      <button className="button button-outline" aria-expanded={open} aria-controls="analytics-content"
        onClick={() => setOpen(value => !value)}>{open ? 'Hide analytics' : 'Show analytics'}</button>
    </div>
    <div id="analytics-content" hidden={!open}>
      {open && <AnalyticsContent match={match} />}
    </div>
    {!open && <p className="match-meta">Compare innings and see the runs, boundaries and dot balls behind the score.</p>}
  </section>
}
