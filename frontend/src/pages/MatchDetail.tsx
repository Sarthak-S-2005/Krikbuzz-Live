import { ArrowLeft, Radio } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { extraLabels, MatchFlags, matchTime, notation, playerName, resultText, TeamCode, teamFor } from '../components/Cricket'
import { useLiveMatch } from '../hooks/useLiveMatch'
import { MatchIntelligence } from '../components/MatchIntelligence'
import { useInsights } from '../hooks/useInsights'
import { sourceLabel, type Commentary } from '../services/intelligence'
import { MatchChat } from '../components/MatchChat'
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
      {innings.required_run_rate !== null && <p>Required rate <strong>{innings.required_run_rate.toFixed(2)}</strong></p>}
      {innings.free_hit && <p className="match-state match-state-live">Free hit next ball</p>}
    </div>}
  </header>
}

function Scorecard({ match, innings }: { match: Match; innings: Innings }) {
  const batting = teamFor(match, innings.batting_team_id)
  const bowling = teamFor(match, innings.bowling_team_id)
  const extras = Object.entries(innings.extras)
  return <section className="panel cricket-panel">
    <h2>Innings {innings.number} · {batting.name}</h2>
    <p className="match-meta">{innings.runs}/{innings.wickets} in {innings.overs} overs · {innings.run_rate.toFixed(2)} run rate</p>
    <table className="score-table">
      <caption>Batting</caption>
      <thead><tr><th scope="col">Batter</th><th scope="col">R</th><th scope="col">B</th><th scope="col">4s</th><th scope="col">6s</th></tr></thead>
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
      <thead><tr><th scope="col">Bowler</th><th scope="col">O</th><th scope="col">R</th><th scope="col">W</th><th scope="col">Wd</th><th scope="col">Nb</th></tr></thead>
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
  return <ol className="event-list" aria-label="Ball-by-ball timeline">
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

function MatchDetailContent({ id }: { id: string }) {
  const { match, events, connection, error, retry, addHistory } = useLiveMatch(id)
  const analysis = useInsights(id, Boolean(match))
  const history = useRef<AbortController | null>(null)
  const [historyError, setHistoryError] = useState('')
  const [loadingHistory, setLoadingHistory] = useState(false)
  useEffect(() => () => history.current?.abort(), [])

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

  const innings = match?.innings.at(-1)
  const recent = events.filter(event => event.kind === 'delivery' && event.innings_number === innings?.number).slice(-8)

  return <>
    <Link className="back-link" to="/"><ArrowLeft size={16} aria-hidden="true" /> Match centre</Link>
    {!match && !error && <p className="panel match-feedback" role="status">Loading match…</p>}
    {error && <div className="panel match-feedback"><p role="alert">{error}</p>
      <button className="button button-outline" onClick={retry}>Retry</button></div>}
    {match && <>
      <ScoreHeader match={match} />
      <ConnectionStatus connection={connection} />
      {match.toss_winner_id && <p className="toss-line">{teamFor(match, match.toss_winner_id).name} won the toss and chose to {match.toss_decision}.</p>}
      <div className="match-detail-grid">
        <div>
          {innings && !innings.completed && <section className="panel cricket-panel">
            <h2>At the crease</h2>
            <dl className="crease"><div><dt>Striker</dt><dd>{playerName(match, innings.striker_id)}</dd></div>
              <div><dt>Non-striker</dt><dd>{playerName(match, innings.non_striker_id)}</dd></div>
              <div><dt>Bowler</dt><dd>{playerName(match, innings.bowler_id)}</dd></div></dl>
          </section>}
          <section className="panel cricket-panel">
            <h2>Ball by ball</h2>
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
          {[...match.innings].reverse().map(item => <Scorecard match={match} innings={item} key={item.number} />)}
          <PredictionPanel match={match} />
          <MatchIntelligence match={match} snapshot={analysis.snapshot} />
          <MatchChat match={id} />
        </div>
      </div>
    </>}
  </>
}

export function MatchDetail() {
  const { matchId } = useParams()
  return matchId ? <MatchDetailContent key={matchId} id={matchId} /> : null
}
