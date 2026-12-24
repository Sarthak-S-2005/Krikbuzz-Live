import { ArrowLeft, Radio } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { extraLabels, MatchFlags, matchTime, notation, playerName, resultText, TeamCode, teamFor } from '../components/Cricket'
import { FavoriteButton } from '../components/FavoriteButton'
import { MatchAlerts } from '../components/MatchAlerts'
import { MatchAnalyticsPanel } from '../components/MatchAnalytics'
import { useLiveMatch } from '../hooks/useLiveMatch'
import { MatchIntelligence } from '../components/MatchIntelligence'
import { useInsights } from '../hooks/useInsights'
import { sourceLabel, type Commentary } from '../services/intelligence'
import { MatchChat } from '../components/MatchChat'
import { OverPredictions } from '../components/OverPredictions'
import { useCachedCricket } from '../hooks/useCachedCricket'
import { request } from '../services/api'
import { PredictionPanel } from '../components/PredictionPanel'
import { cricketApi, errorMessage } from '../services/cricket'
import type { Innings, Match, MatchEvent } from '../types/cricket'

const connectionLabels = {
  connecting: 'Connecting to live scores…', connected: 'Live updates connected',
  reconnecting: 'Reconnecting to live scores…', unavailable: 'Live updates unavailable',
}

export function ConnectionStatus({ connection }: { connection: keyof typeof connectionLabels }) {
  return <p role="status" className={`stream-status stream-${connection}`}>
    <Radio size={16} aria-hidden="true" /> {connectionLabels[connection]}
  </p>
}

export function ScoreHeader({ match }: { match: Match }) {
  const innings = match.innings.at(-1)
  const result = resultText(match)
  return <header className="panel score-header">
    <MatchFlags match={match} />
    <h1>{match.home.name} <span>vs</span> {match.away.name}</h1>
    <p className="match-meta">{match.venue} <span aria-hidden="true">·</span> {matchTime(match)}</p>
    <div className="score-teams">
      {[match.home, match.away].map(team => {
        const score = match.innings.find(item => item.batting_team_id === team.id)
        return <div className="score-team" key={team.id}>
          <TeamCode team={team} />
          <div><h2>{team.name}</h2>
            {score && <p className="team-score"><strong>{score.runs}/{score.wickets}</strong> <span>{score.overs} ov</span></p>}
          </div>
        </div>
      })}
    </div>
    {result && <p className="match-result">{result}</p>}
    {match.phase === 'innings_break' && innings &&
      <p className="match-result">Innings break · {teamFor(match, innings.bowling_team_id).name} need {innings.runs + 1} to win</p>}
    {match.phase === 'playing' && innings && <div className="live-metrics">
      <p><strong>{teamFor(match, innings.batting_team_id).code}</strong> batting <span>·</span> <strong>{teamFor(match, innings.bowling_team_id).code}</strong> bowling</p>
      <p>Innings <strong>{innings.number}</strong></p>
      <p>Run rate <strong>{innings.run_rate.toFixed(2)}</strong></p>
      {innings.target !== null && <p>Target <strong>{innings.target}</strong></p>}
      {innings.target !== null && <p><strong>{innings.target - innings.runs}</strong> needed from <strong>{match.overs_limit * 6 - innings.legal_balls}</strong> balls</p>}
      {innings.required_run_rate !== null && <p>Required rate <strong>{innings.required_run_rate.toFixed(2)}</strong></p>}
      {innings.free_hit && <p className="match-state match-state-live">Free hit next ball</p>}
    </div>}
  </header>
}

const battingColumns = [['R', 'Runs'], ['B', 'Balls faced'], ['4s', 'Fours'], ['6s', 'Sixes']]
const bowlingColumns = [['O', 'Overs'], ['R', 'Runs conceded'], ['W', 'Wickets'], ['Wd', 'Wides'], ['Nb', 'No-balls']]

function Scorecard({ match, innings }: { match: Match; innings: Innings }) {
  const batting = teamFor(match, innings.batting_team_id)
  const bowling = teamFor(match, innings.bowling_team_id)
  const extras = Object.entries(innings.extras)
  return <section className="panel cricket-panel">
    <h2>Innings {innings.number} · {batting.name}</h2>
    <p className="match-meta">{innings.runs}/{innings.wickets} in {innings.overs} overs · {innings.run_rate.toFixed(2)} run rate · {innings.completed ? 'Complete' : 'In progress'}</p>
    <table className="score-table">
      <caption>Batting</caption>
      <thead><tr><th scope="col">Batter</th>{battingColumns.map(([label, name]) => <th key={label} scope="col" aria-label={name}>{label}</th>)}</tr></thead>
      <tbody>{batting.players.filter(player => innings.batting[player.id]).map(player => {
        const figures = innings.batting[player.id]
        return <tr key={player.id}>
          <th scope="row">{player.name} <small>{figures.dismissal?.replace('_', ' ') ??
            (player.id === innings.striker_id ? 'on strike' : 'not out')}</small></th>
          <td>{figures.runs}</td><td>{figures.balls}</td><td>{figures.fours}</td><td>{figures.sixes}</td>
        </tr>
      })}</tbody>
    </table>
    <p className="extras-summary">
      <strong>Extras {extras.reduce((sum, [, value]) => sum + value, 0)}</strong>
      <span>{extras.map(([type, value]) => `${extraLabels[type as keyof typeof extraLabels]} ${value}`).join(' · ')}</span>
    </p>
    <table className="score-table">
      <caption>Bowling · {bowling.name}</caption>
      <thead><tr><th scope="col">Bowler</th>{bowlingColumns.map(([label, name]) => <th key={label} scope="col" aria-label={name}>{label}</th>)}</tr></thead>
      <tbody>{bowling.players.filter(player => innings.bowling[player.id]).map(player => {
        const figures = innings.bowling[player.id]
        return <tr key={player.id}>
          <th scope="row">{player.name}</th>
          <td>{Math.floor(figures.legal_balls / 6)}.{figures.legal_balls % 6}</td>
          <td>{figures.runs}</td><td>{figures.wickets}</td><td>{figures.wides}</td><td>{figures.no_balls}</td>
        </tr>
      })}</tbody>
    </table>
    {!Object.keys(innings.bowling).length && <p className="match-meta">No deliveries yet.</p>}
  </section>
}

function deliveryText(match: Match, event: MatchEvent) {
  const bat = event.bat_runs ?? 0
  const parts: string[] = []
  if (event.extra_type) {
    const label = { wide: 'wide', no_ball: 'no-ball', bye: 'bye', leg_bye: 'leg-bye' }[event.extra_type]
    parts.push(`${event.extra_runs} ${label}${event.extra_runs === 1 ? '' : 's'}`)
  }
  if (bat) parts.push(bat === 4 ? 'four' : bat === 6 ? 'six' : `${bat} ${bat === 1 ? 'run' : 'runs'}`)
  if (event.dismissal) parts.push(`${playerName(match, event.dismissed_id)} out ${event.dismissal.replace('_', ' ')}`)
  return parts.join(' · ') || 'Dot ball'
}

function Timeline({ match, events, commentary }: {
  match: Match; events: MatchEvent[]; commentary: Record<number, Commentary>
}) {
  return <ol className="event-list" aria-label="Ball-by-ball timeline" tabIndex={0}>
    {[...events].reverse().map(event => <li key={event.sequence} data-sequence={event.sequence}>
      {event.kind === 'state' ? <>
        <span className="event-position">Innings {event.innings_number}</span>
        <strong>{event.data.action === 'match_started' ? 'Match started' : 'Chase started'}</strong>
      </> : <>
        <span className="event-position">{event.over_number! - 1}.{event.ball_number}{!event.legal && ' · extra'}</span>
        <span className={`ball-token${event.dismissal ? ' ball-wicket' : ''}`}>{notation(event)}</span>
        <div><strong>{playerName(match, event.bowler_id)} to {playerName(match, event.striker_id)}</strong>
          <p>{deliveryText(match, event)}{event.data.free_hit && ' · Free hit'}</p>
        </div>
        <span className="event-total">{event.data.runs}/{event.data.wickets}</span>
        {commentary[event.sequence]?.text && <p className="ai-commentary">
          <span>{sourceLabel[commentary[event.sequence].source]}</span>{commentary[event.sequence].text}
        </p>}
      </>}
    </li>)}
  </ol>
}

function MatchDetailContent({ id, demo = false }: { id: string; demo?: boolean }) {
  const { match, events, alerts, connection, error, retry, addHistory, clearAlerts } = useLiveMatch(id, true)
  const analysis = useInsights(id, Boolean(match))
  const history = useRef<AbortController | null>(null)
  const [historyError, setHistoryError] = useState('')
  const [loadingHistory, setLoadingHistory] = useState(false)
  useEffect(() => () => history.current?.abort(), [])
  const matchTitle = match && `${match.home.name} vs ${match.away.name}`
  useEffect(() => { if (matchTitle) document.title = `${matchTitle} | Krikbuzz Live` }, [matchTitle])

  async function earlier() {
    const controller = new AbortController()
    history.current = controller
    setLoadingHistory(true)
    setHistoryError('')
    try {
      const page = await cricketApi.earlier(id, events[0].sequence, controller.signal)
      if (!controller.signal.aborted) {
        void analysis.earlier(events[0].sequence)
        addHistory(page.events)
      }
    } catch (error) {
      if (!controller.signal.aborted) setHistoryError(errorMessage(error))
    } finally {
      if (!controller.signal.aborted) setLoadingHistory(false)
    }
  }

  const leaderboardChange = events.reduce((latest, event) =>
    event.data.leaderboard_changed ? Math.max(latest, event.sequence) : latest, 0)
  const innings = match?.innings.at(-1)
  const recent = events.filter(event => event.kind === 'delivery' && event.innings_number === innings?.number).slice(-8)

  return <>
    <Link className="back-link" to="/"><ArrowLeft size={16} aria-hidden="true" /> Match centre</Link>
    {!match && !error && <p className="panel match-feedback" role="status">Loading match…</p>}
    {error && <div className="panel match-feedback"><p role="alert">{error}</p>
      <button className="button button-outline" onClick={retry}>Retry</button></div>}
    {match && <>
      <ScoreHeader match={match} />
      <div className="match-toolbar">
        <ConnectionStatus connection={connection} />
        {demo ? <span className="match-meta">Simulated demo · {match.overs_limit} overs per side</span> : <FavoriteButton id={id} />}
      </div>
      <MatchAlerts match={match} events={alerts} clear={clearAlerts} />
      {match.toss_winner_id && <p className="toss-line">{teamFor(match, match.toss_winner_id).name} won the toss and chose to {match.toss_decision}.</p>}
      <nav className="match-section-nav" aria-label="Match sections">
        {innings && <a href="#scorecards">Scorecards</a>}
        <a href="#ball-by-ball">Ball by ball</a>
        <a href="#analytics">Analytics</a>
        <a href="#fan-chat">Fan chat</a>
      </nav>
      <div className="match-detail-grid">
        <div>
          {innings && <div id="scorecards" tabIndex={-1}>
            {[...match.innings].reverse().map(item => <Scorecard match={match} innings={item} key={item.number} />)}
          </div>}
          {innings && !innings.completed && <section className="panel cricket-panel">
            <h2>At the crease</h2>
            <dl className="crease"><div><dt>Striker</dt><dd>{playerName(match, innings.striker_id)}</dd></div>
              <div><dt>Non-striker</dt><dd>{playerName(match, innings.non_striker_id)}</dd></div>
              <div><dt>Bowler</dt><dd>{playerName(match, innings.bowler_id)}</dd></div></dl>
          </section>}
          <section className="panel cricket-panel" id="ball-by-ball" tabIndex={-1} aria-labelledby="timeline-title">
            <h2 id="timeline-title">Ball by ball</h2>
            {recent.length > 0 && <div className="recent-balls" aria-label="Recent deliveries">
              {recent.map(event => <span key={event.sequence} className={`ball-token${event.dismissal ? ' ball-wicket' : ''}`}
                title={deliveryText(match, event)}>{notation(event)}</span>)}
            </div>}
            {events.length ? <Timeline match={match} events={events} commentary={analysis.commentary} /> :
              <p className="match-meta">{match.status === 'scheduled' ? 'Coverage begins when the match starts.' : 'No deliveries yet.'}</p>}
            {analysis.issue && <div className="ai-stream-feedback">
              <p className="match-meta">{analysis.issue}</p>
              <button className="button button-outline" onClick={analysis.retry}>Retry analysis</button>
            </div>}
            {historyError && <p role="alert" className="field-error">{historyError}</p>}
            {events.length > 0 && events[0].sequence > 1 && <button className="button button-outline history-button"
              onClick={earlier} disabled={loadingHistory}>{loadingHistory ? 'Loading…' : 'Load earlier events'}</button>}
          </section>
        </div>
        <div>
          <MatchAnalyticsPanel match={match} />
          {!demo && <PredictionPanel match={match} />}
          <OverPredictions match={match} changed={leaderboardChange} />
          <MatchIntelligence match={match} snapshot={analysis.snapshot} />
          <MatchChat match={demo ? 'demo' : id} />
        </div>
      </div>
    </>}
  </>
}

type DemoHead = { current_match_id: string; seq: number }

export function CompetitionDemo() {
  const latest = useRef<DemoHead | null>(null)
  const [rotated, setRotated] = useState('')
  useEffect(() => {
    if (!rotated) return
    const timer = setTimeout(() => setRotated(''), 8_000)
    return () => clearTimeout(timer)
  }, [rotated])
  const loadDemo = useCallback(async (signal: AbortSignal) => {
    const head = await request<DemoHead>('/api/matches/demo', { signal, cache: 'no-store' })
    if (signal.aborted) return head
    const previous = latest.current
    if (previous && head.seq <= previous.seq) return previous
    if (previous && head.current_match_id !== previous.current_match_id) setRotated(head.current_match_id)
    latest.current = head
    return head
  }, [])
  const { data, unavailable, retry } = useCachedCricket(loadDemo, true, 2_000)
  return <>
    {rotated && data && <p role="status" className="match-meta">
      New simulated match started. Scores, over predictions and rankings are for this match.
    </p>}
    {unavailable && <div className="panel match-feedback">
      <p role="status">The demo feed is temporarily unavailable.</p>
      <button className="button button-outline" onClick={retry}>Retry</button>
    </div>}
    {data ? <MatchDetailContent key={data.current_match_id} id={data.current_match_id} demo /> :
      !unavailable && <p className="panel match-feedback" role="status">Loading the competition demo…</p>}
  </>
}

export function MatchDetail() {
  const { matchId } = useParams()
  return matchId ? <MatchDetailContent key={matchId} id={matchId} /> : null
}
