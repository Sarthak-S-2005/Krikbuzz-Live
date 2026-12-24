import { ArrowUpRight } from 'lucide-react'
import type { Match, MatchEvent, Team } from '../types/cricket'
import { Link } from 'react-router-dom'

export const statuses = { scheduled: 'Upcoming', live: 'Live', completed: 'Completed' }
export const extraLabels = { wide: 'Wides', no_ball: 'No-balls', bye: 'Byes', leg_bye: 'Leg-byes' }

export function teamFor(match: Match, id: string | null) {
  return id === match.home.id ? match.home : match.away
}

export function playerName(match: Match, id: string | null) {
  return [...match.home.players, ...match.away.players].find(player => player.id === id)?.name ?? '—'
}

export function matchTime(match: Match) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
    .format(new Date(match.scheduled_at))
}

export function resultText(match: Match) {
  if (match.result === 'tie') return 'Match tied'
  if (!match.result) return null
  const unit = match.margin === 1 ? match.result.slice(0, -1) : match.result
  return `${teamFor(match, match.winner_id).name} won by ${match.margin} ${unit}`
}

export function notation(event: MatchEvent) {
  const bat = event.bat_runs ?? 0
  const extras = event.extra_runs ?? 0
  const extra = event.extra_type && { wide: 'Wd', no_ball: 'Nb', bye: 'B', leg_bye: 'Lb' }[event.extra_type]
  const value = extra ? `${extras > 1 ? extras : ''}${extra}${bat ? `+${bat}` : ''}` : String(bat)
  return event.dismissal ? (bat + extras ? `${value}+W` : 'W') : value
}

export function TeamCode({ team }: { team: Team }) {
  return <span className="team-code" aria-hidden="true">{team.code}</span>
}

export function MatchFlags({ match }: { match: Match }) {
  return <div className="match-flags">
    <span className={`match-state match-state-${match.status}`}>{statuses[match.status]}</span>
    {match.simulated && <span className="match-tag">Simulated</span>}
    <span className="match-tag">{match.format}</span>
  </div>
}

export function MatchCard({ match, admin = false }: { match: Match; admin?: boolean }) {
  return <Link className="panel match-card" data-status={match.status} to={`${admin && match.id !== 'demo' ? '/admin' : ''}/matches/${match.id}`}>
    <div className="match-card-top">
      <MatchFlags match={match} /> <ArrowUpRight size={18} aria-hidden="true" />
    </div>
    {[match.home, match.away].map(team => {
      const innings = match.innings.find(item => item.batting_team_id === team.id)
      return <div className="match-team-row" key={team.id}>
        <TeamCode team={team} /><strong>{team.name}</strong>
        {innings && <span><b>{innings.runs}/{innings.wickets}</b> <small>({innings.overs})</small></span>}
      </div>
    })}
    <div className="match-card-bottom">
      <span>{match.venue}</span>
      <strong>{resultText(match) ?? (match.status === 'scheduled' ? matchTime(match) :
        match.phase === 'innings_break' ? 'Innings break' : `Innings ${match.current_innings}`)}</strong>
    </div>
  </Link>
}
