import type { ReactNode } from 'react'
import type { ExternalMatch } from '../services/externalCricket'
import type { Batter, Bowler, Coverage, Delivery, Info, Innings, Intelligence, MatchTab, Over, Rates, Squad } from '../services/externalIntelligence'
import { LocalTime } from './ExternalCricket'

const missing = '—'
export function overs(balls?: number | null) {
  return balls == null ? missing : `${Math.floor(balls / 6)}.${balls % 6}`
}
function number(value?: number | null) { return value ?? missing }

export function CoverageNotice({ state, label }: { state?: Coverage; label: string }) {
  const notes: Record<Coverage['status'], string> = {
    pending: `${label} is awaiting provider data.`,
    unsupported: `${label} is unavailable for this match with the current provider access.`,
    unavailable: `${label} could not be obtained from the provider.`,
    partial: 'Some details may be missing. Previously cached information is retained.',
    stale: 'These details are from an earlier update and may have changed.',
    ready: '',
  }
  if (!state) return null
  return (notes[state.status] || state.observed_at) && <p className="match-meta hub-notice">
    {notes[state.status]} {state.observed_at && <> {state.finalized ? 'Final snapshot' : 'Details synced'} <LocalTime value={state.observed_at} />.</>}
  </p>
}

function Table({ caption, columns, rows }: { caption: string; columns: string[]; rows: ReactNode[][] }) {
  return <div className="external-table-wrap hub-table" tabIndex={0} role="region" aria-label={caption + ' scroll area'}>
    <table aria-label={caption}>
      <thead><tr>{columns.map(column => <th key={column} scope="col">{column}</th>)}</tr></thead>
      <tbody>{rows.map(([heading, ...cells], i) => <tr key={i}><th scope="row">{heading}</th>
        {cells.map((cell, j) => <td key={j}>{cell}</td>)}</tr>)}</tbody>
    </table>
  </div>
}

function Batting({ rows, title = 'Batting' }: { rows: Batter[]; title?: string }) {
  return <Table caption={title} columns={['Batter', 'Dismissal', 'R', 'B', '4s', '6s', 'SR']}
    rows={rows.map(row => [row.player.name, row.dismissal ?? missing, number(row.runs), number(row.balls),
      number(row.fours), number(row.sixes), number(row.strike_rate)])} />
}

function Bowling({ rows, title = 'Bowling' }: { rows: Bowler[]; title?: string }) {
  return <Table caption={title} columns={['Bowler', 'O', 'M', 'R', 'W', 'Econ', 'Wd', 'NB']}
    rows={rows.map(row => [row.player.name, overs(row.balls), number(row.maidens), number(row.runs), number(row.wickets),
      number(row.economy), number(row.wides), number(row.no_balls)])} />
}

function Card({ data }: { data: Innings }) {
  const extras = data.extras && Object.entries(data.extras).filter(([, value]) => value != null)
  return <div className="hub-stack">
    <div className="hub-detail-heading"><h3>{data.label}</h3>
      {(data.runs != null || data.wickets != null || data.balls != null) &&
        <strong>{number(data.runs)}/{number(data.wickets)} ({overs(data.balls)} overs)</strong>}</div>
    {data.batting.length > 0 && <Batting rows={data.batting} />}
    {data.bowling.length > 0 && <Bowling rows={data.bowling} />}
    {extras && extras.length > 0 && <p>Extras · {extras.map(([key, value]) => `${key.replaceAll('_', ' ')} ${value}`).join(' · ')}</p>}
    {data.falls.length > 0 && <Table caption="Fall of wickets" columns={['Batter', 'Score', 'Wickets', 'Overs']}
      rows={data.falls.map(row => [row.player?.name ?? missing, number(row.runs), number(row.wickets), overs(row.balls)])} />}
    {data.did_not_bat.length > 0 && <p>Did not bat · {data.did_not_bat.map(player => player.name).join(', ')}</p>}
    {data.partnerships.length > 0 && <Table caption="Partnerships" columns={['Batters', 'Runs', 'Balls']}
      rows={data.partnerships.map(pair => [pair.players.map(player => player.name).join(' and ') || missing, number(pair.runs), number(pair.balls)])} />}
  </div>
}

function Facts({ facts }: { facts: [string, ReactNode][] }) {
  return <dl className="hub-facts">{facts.filter(([, value]) => value != null && value !== '')
    .map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
}

function InfoPanel({ match, info }: { match: ExternalMatch; info?: Info | null }) {
  return <Facts facts={[
    ['Match', match.name], ['Series', match.series_name], ['Format', match.format], ['Venue', match.venue],
    ['Scheduled start', <LocalTime value={match.scheduled_at} />], ['Status', match.status_text ?? match.result],
    ['Teams', match.teams.map(team => team.name).join(' vs ')], ['Toss winner', info?.toss_winner],
    ['Toss decision', info?.toss_decision], ['Match winner', info?.winner], ['Player of the Match', info?.player_of_match?.name],
    ['On-field umpires', info?.umpires.join(', ')], ['Third umpire', info?.third_umpire], ['Match referee', info?.referee],
  ]} />
}

export function InningsTotals({ match }: { match: ExternalMatch }) {
  return <section className="hub-stack">
    <h3>Innings scores</h3>
    {match.scores?.length ? <Table caption="Innings totals" columns={['Innings', 'Runs', 'Wickets', 'Overs']}
      rows={match.scores.map(row => [row.label, row.runs, row.wickets, overs(row.balls)])} />
      : <p>{match.team_scores?.some(Boolean) ? 'The provider’s team scores are shown above.' : 'No innings totals are available for this match.'}</p>}
  </section>
}

function Figures({ rows }: { rows: Rates[] }) {
  return rows.length > 0 && <div className="hub-grid">{rows.map(row => <section key={row.innings} className="hub-inset">
    <h3>{row.innings}</h3>
    <Facts facts={[
      ['Runs', row.runs], ['Wickets', row.wickets], ['Overs', row.balls == null ? null : overs(row.balls)],
      ['Run rate', row.run_rate], ['Target', row.target], ['Runs required', row.runs_required],
      ['Balls remaining', row.balls_remaining], ['Required rate', row.required_rate],
    ]} />
  </section>)}</div>
}

function SquadList({ squads }: { squads: Squad[] }) {
  return <div className="hub-grid">{squads.map((squad, index) => <section key={squad.team + index} className="hub-inset">
    <h3>{squad.team}</h3>
    {([
      ['Confirmed playing XI', squad.players.filter(player => player.playing === true && !player.substitute)],
      ['Substitutes', squad.players.filter(player => player.substitute)],
      ['Other squad members', squad.players.filter(player => player.playing !== true && !player.substitute)],
    ] as const).filter(([, players]) => players.length).map(([title, players]) => <div key={title} className="hub-squad">
      <h4>{title}</h4><ul>{players.map((player, index) => <li key={player.id ?? index}>
        <span className="team-code" aria-hidden="true">{player.name.split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase()}</span>
        <span><strong>{player.name}</strong>
          <span className="match-meta">{[player.role, player.captain && 'Captain', player.keeper && 'Wicketkeeper'].filter(Boolean).join(' · ')}</span></span>
      </li>)}</ul>
    </div>)}
    {!squad.players.some(player => player.playing === true && !player.substitute) &&
      <p className="match-meta">The provider has not confirmed a playing XI.</p>}
  </section>)}</div>
}

function EventList({ events, mode }: { events: Delivery[]; mode: 'overs' | 'highlights' | 'commentary' }) {
  return <ol className="hub-events" aria-label={mode === 'commentary' ? 'Provider commentary' : 'Recorded deliveries'}>
    {events.map(event => <li key={`${event.innings}:${event.id}`}>
      <span className="match-tag">{event.notation ?? `Over ${event.over}`}</span>
      <div>
        <strong>{event.wicket ? 'Wicket' : event.boundary ? `${event.boundary === 4 ? 'Four' : 'Six'}` :
          event.legal && event.runs === 0 ? 'Dot ball' : event.runs == null ? 'Delivery' : `${event.runs} ${event.runs === 1 ? 'run' : 'runs'}`}</strong>
        <p className="match-meta">{[event.innings, event.bowler && event.batter ? `${event.bowler.name} to ${event.batter.name}` :
          event.batter?.name ?? event.bowler?.name, event.extra].filter(Boolean).join(' · ')}</p>
        {event.commentary && mode !== 'highlights' && <p>{event.commentary}</p>}
      </div>
    </li>)}
  </ol>
}

function Graph({ points }: { points: Over[] }) {
  const peak = Math.max(1, ...points.map(over => over.runs))
  const cumulative = Math.max(1, ...points.map(over => over.cumulative_runs ?? 0))
  return <Table caption="Runs by over" columns={['Over', 'Runs per over', 'Wickets', 'Cumulative runs']}
    rows={points.map(over => [over.number, <div className="hub-graph-bar"><b>{over.runs}</b>
      <div className="over-track" aria-hidden="true"><span style={{ width: `${100 * over.runs / peak}%` }} /></div></div>,
      number(over.wickets), over.cumulative_runs == null ? missing :
        <div className="hub-graph-bar"><b>{over.cumulative_runs}</b><div className="over-track" aria-hidden="true">
          <span className="over-chase" style={{ width: `${100 * over.cumulative_runs / cumulative}%` }} />
        </div></div>])} />
}

export function IntelligencePanel({ tab, match, data }: { tab: MatchTab; match: ExternalMatch; data?: Intelligence | null }) {
  if (tab === 'info') return <InfoPanel match={match} info={data?.info} />
  if (tab === 'summary') return <div className="hub-stack">
    <InningsTotals match={match} />
    {data?.info?.player_of_match && <p>Player of the Match · {data.info.player_of_match.name}</p>}
    {data?.live && <Facts facts={[
      ['Current innings', data.live.innings], ['Batting team', data.live.batting_team], ['Bowling team', data.live.bowling_team],
      ['Current partnership', data.live.partnership?.runs], ['Last wicket', data.live.last_wicket?.player?.name],
    ]} />}
    <Figures rows={data?.rates ?? []} />
    {!!data?.live?.current_batters.length && <Batting title="Current batters" rows={data.live.current_batters} />}
    {!!data?.live?.current_bowlers.length && <Bowling title="Current bowlers" rows={data.live.current_bowlers} />}
    {!!data?.deliveries.length && <section><h3>Recent deliveries</h3><EventList events={data.deliveries} mode="overs" /></section>}
    {!data?.live && !data?.deliveries.length && <p className="match-meta">Player scorecards, bowling figures and ball-by-ball coverage are unavailable for this match unless supplied by the provider.</p>}
  </div>
  if (tab === 'scorecard') return data?.scorecard ? <Card data={data.scorecard} /> : <InningsTotals match={match} />
  if (tab === 'squads') return data?.squads.length ? <SquadList squads={data.squads} /> : null
  if (tab === 'graphs') return data?.overs.length ? <Graph points={data.overs} /> : null
  if (tab === 'statistics') return <Figures rows={data?.rates ?? []} />
  if (tab === 'highlights') return <div className="hub-stack">
    {match.result && <p>{match.result}</p>}
    {data?.info?.player_of_match && <p>Player of the Match · {data.info.player_of_match.name}</p>}
    {!!data?.deliveries.length && <><h3>Recorded match events</h3><EventList events={data.deliveries} mode="highlights" /></>}
    <p className="match-meta">Authorized video highlights are unavailable.</p>
  </div>
  if (tab === 'commentary') return data?.deliveries.length ? <>
    <p className="match-meta">Commentary supplied by CricketData.</p><EventList events={data.deliveries} mode="commentary" />
  </> : null
  return <div className="hub-stack">
    {!!data?.overs.length && <Graph points={data.overs} />}
    {!!data?.deliveries.length && <EventList events={data.deliveries} mode="overs" />}
    {!!data?.overs.length && !data.deliveries.length && <p className="match-meta">Over totals are available. Individual deliveries are unavailable for this selection.</p>}
  </div>
}
