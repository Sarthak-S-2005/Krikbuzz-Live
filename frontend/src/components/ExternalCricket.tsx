import { ArrowUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { ExternalMatch, ExternalPhase } from '../services/externalCricket'

export const phaseLabels: Record<ExternalPhase, string> = {
  scheduled: 'Upcoming', live: 'Live', completed: 'Completed', abandoned: 'Abandoned',
  cancelled: 'Cancelled', postponed: 'Postponed', unknown: 'Status unavailable',
  toss: 'Toss completed', innings_break: 'Innings break', delayed: 'Delayed', interrupted: 'Play interrupted',
}

const localDateTime = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export function LocalTime({ value }: { value: string }) {
  return <time dateTime={value}>{localDateTime.format(new Date(value))}</time>
}

export function ExternalFlags({ match }: { match: ExternalMatch }) {
  return <div className="match-flags">
    <span className={`match-state match-state-${match.status}`}>{phaseLabels[match.phase ?? match.status]}</span>
    {match.format && <span className="match-tag">{match.format}</span>}
    {match.stale && <span className="match-tag cricket-stale">Stale data</span>}
  </div>
}

export function ExternalTeams({ match }: { match: ExternalMatch }) {
  return <div className="external-teams">
    {match.teams.map((team, index) => <div className="match-team-row" key={index}>
      {team.code && <span className="team-code">{team.code}</span>}
      <strong>{team.name}</strong>
      {match.team_scores?.[index] && <span className="external-team-score">{match.team_scores[index]}</span>}
    </div>)}
  </div>
}

export function ExternalMatchCard({ match }: { match: ExternalMatch }) {
  return <Link className="panel match-card external-match-card" data-status={match.status} to={`/real-matches/${match.id}`}>
    <div className="match-card-top"><ExternalFlags match={match} /><ArrowUpRight size={18} aria-hidden="true" /></div>
    {match.series_name && <p className="match-meta">{match.series_name}</p>}
    <ExternalTeams match={match} />
    {(match.result ?? match.status_text) && <p className="external-result">{match.result ?? match.status_text}</p>}
    <div className="external-match-meta">
      {match.venue && <span>{match.venue}</span>}
      <LocalTime value={match.scheduled_at} />
    </div>
    <div className="external-match-source"><span>CricketData</span><span>Updated <LocalTime value={match.last_synced_at} /></span></div>
  </Link>
}
