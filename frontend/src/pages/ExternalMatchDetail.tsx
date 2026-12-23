import { ArrowLeft } from 'lucide-react'
import { useCallback } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ExternalFlags, ExternalTeams, LocalTime } from '../components/ExternalCricket'
import { useCachedCricket } from '../hooks/useCachedCricket'
import { externalCricketApi } from '../services/externalCricket'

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
    {match && <>
      <header className="panel score-header">
        <ExternalFlags match={match} />
        <h1>{match.name}</h1>
        <div className="external-match-meta">
          {match.series_name && <span>{match.series_name}</span>}
          {match.venue && <span>{match.venue}</span>}
          <span>Scheduled start <LocalTime value={match.scheduled_at} /></span>
        </div>
        <ExternalTeams match={match} />
        {(match.result ?? match.status_text) && <p className="external-result">{match.result ?? match.status_text}</p>}
        <div className="external-match-source">
          <a href="https://cricketdata.org/">Data from CricketData</a>
          <span>Cache synced <LocalTime value={match.last_synced_at} /></span>
          {match.provider_updated_at && <span>Provider update <LocalTime value={match.provider_updated_at} /></span>}
        </div>
      </header>
      {match.stale && <p className="panel match-feedback">These scores are from the last successful update and may have changed.</p>}
      <section className="panel external-scorecard" aria-labelledby="external-innings">
        <h2 id="external-innings">Innings scores</h2>
        {match.scores?.length ? <div className="external-table-wrap">
          <table aria-label="Innings totals">
            <thead><tr><th scope="col">Innings</th><th scope="col">Runs</th><th scope="col">Wickets</th><th scope="col">Overs</th></tr></thead>
            <tbody>{match.scores.map((score, index) =>
              <tr key={index}>
                <th scope="row">{score.label}</th><td>{score.runs}</td><td>{score.wickets}</td>
                <td>{score.balls === null ? '—' : `${Math.floor(score.balls / 6)}.${score.balls % 6}`}</td>
              </tr>)}</tbody>
          </table>
        </div> : <p>{match.team_scores?.some(Boolean) ? 'The provider’s team scores are shown above.' : 'Scores are unavailable for this match.'}</p>}
        <p className="match-meta">Player scorecards, bowling figures and ball-by-ball coverage are unavailable for this match.</p>
      </section>
    </>}
  </div>
}
