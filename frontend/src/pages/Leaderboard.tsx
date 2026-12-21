import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { errorMessage } from '../services/cricket'
import { dateTime, engagementApi, PAGE_SIZE, type Page, type Prediction, type Standing } from '../services/engagement'

function PagedResults<T>({ load, empty, render }: {
  load: (offset: number, signal: AbortSignal) => Promise<Page<T>>
  empty: string
  render: (items: T[]) => ReactNode
}) {
  const [offset, setOffset] = useState(0)
  const [attempt, setAttempt] = useState(0)
  const [page, setPage] = useState<Page<T> | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const aborter = new AbortController()
    load(offset, aborter.signal).then(result => {
      if (!aborter.signal.aborted) setPage(result)
    }).catch(cause => {
      if (!aborter.signal.aborted) setError(errorMessage(cause))
    })
    return () => aborter.abort()
  }, [load, offset, attempt])

  function navigate(next: number) {
    setPage(null)
    setError('')
    if (next === offset) setAttempt(value => value + 1)
    else setOffset(next)
  }

  return <>
    {!page && !error && <p className="match-meta" role="status">Loading…</p>}
    {error && <><p className="form-error" role="alert">{error}</p>
      <button className="button button-outline" onClick={() => navigate(offset)}>Retry</button></>}
    {page && (page.items.length ? render(page.items) : <p className="match-meta">{empty}</p>)}
    {(offset > 0 || page?.has_more) && <nav className="engagement-pagination" aria-label="Result pages">
      <button className="button button-outline" disabled={!offset} onClick={() => navigate(offset - PAGE_SIZE)}>Previous</button>
      <span className="match-meta">Page {offset / PAGE_SIZE + 1}</span>
      <button className="button button-outline" disabled={!page?.has_more} onClick={() => navigate(offset + PAGE_SIZE)}>Next</button>
    </nav>}
  </>
}

function Standings({ items }: { items: Standing[] }) {
  const columns = ['Rank', 'Fan', 'Points', 'Settled', 'Correct', 'Incorrect', 'Accuracy']
  return <table className="standings-table">
    <thead><tr>{columns.map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
    <tbody>{items.map(item => <tr key={item.rank ?? 'own'}>
      <td data-label="Rank">{item.rank ?? 'Unranked'}</td>
      <th scope="row" data-label="Fan">{item.name}</th>
      <td data-label="Points"><strong>{item.points}</strong></td>
      <td data-label="Settled">{item.settled}</td>
      <td data-label="Correct">{item.correct}</td>
      <td data-label="Incorrect">{item.incorrect}</td>
      <td data-label="Accuracy">{item.accuracy === null ? '—' : `${item.accuracy}%`}</td>
    </tr>)}</tbody>
  </table>
}

function OwnStanding({ token }: { token: string }) {
  const [standing, setStanding] = useState<Standing | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const aborter = new AbortController()
    engagementApi.standing(token, aborter.signal).then(result => {
      if (!aborter.signal.aborted) setStanding(result)
    }).catch(cause => {
      if (!aborter.signal.aborted) setError(errorMessage(cause))
    })
    return () => aborter.abort()
  }, [token, attempt])

  return <section className="panel cricket-panel engagement-panel">
    <h2>Your standing</h2>
    {standing && <Standings items={[standing]} />}
    {!standing && !error && <p role="status">Loading your standing…</p>}
    {error && <><p className="form-error" role="alert">{error}</p>
      <button className="button button-outline" onClick={() => {
        setError(''); setAttempt(value => value + 1)
      }}>Retry standing</button></>}
  </section>
}

export function Leaderboard() {
  const { session } = useAuth()
  return <>
    <h1 className="cricket-title">Leaderboard</h1>
    {session.status === 'authenticated' && session.user.role === 'fan' &&
      <OwnStanding key={session.token} token={session.token} />}
    <section className="panel cricket-panel engagement-panel" aria-label="Fan rankings">
      <PagedResults load={engagementApi.leaderboard} empty="No settled predictions yet."
        render={items => <Standings items={items} />} />
    </section>
    <Link className="back-link" to="/predictions/upcoming">Find upcoming matches to predict</Link>
  </>
}

export function UpcomingPredictions() {
  return <>
    <Link className="back-link" to="/leaderboard">Leaderboard</Link>
    <h1 className="cricket-title">Upcoming predictions</h1>
    <section className="panel cricket-panel engagement-panel" aria-label="Matches open for predictions">
      <PagedResults load={engagementApi.upcoming} empty="No matches are open for predictions."
        render={items => <ul className="engagement-list">{items.map(match => <li key={match.id}>
          <Link to={`/matches/${match.id}`}>{match.match}</Link>
          <p className="match-meta">Deadline <time dateTime={match.deadline}>{dateTime(match.deadline)}</time></p>
        </li>)}</ul>} />
    </section>
  </>
}

function PredictionHistoryItem({ item }: { item: Prediction }) {
  return <li>
    <Link to={`/matches/${item.match_id}`}>{item.match}</Link>
    <p>Pick <strong>{item.team}</strong> · <span className="prediction-status">{item.status}</span> · {item.points} points</p>
    {item.winner && <p>Winner {item.winner}</p>}
    <p className="match-meta">Deadline <time dateTime={item.deadline}>{dateTime(item.deadline)}</time></p>
    <p className="match-meta">Submitted <time dateTime={item.created_at}>{dateTime(item.created_at)}</time>
      {item.updated_at !== item.created_at && <> · Updated <time dateTime={item.updated_at}>{dateTime(item.updated_at)}</time></>}
      {item.settled_at && <> · Settled <time dateTime={item.settled_at}>{dateTime(item.settled_at)}</time></>}
    </p>
  </li>
}

export function PredictionHistory({ token }: { token: string }) {
  const [load] = useState(() => (offset: number, signal: AbortSignal) => engagementApi.predictions(token, offset, signal))
  return <>
    <OwnStanding token={token} />
    <section className="panel cricket-panel engagement-panel" aria-labelledby="history-title">
      <h2 id="history-title">My predictions</h2>
      <PagedResults load={load} empty="You haven’t made any predictions yet."
        render={items => <ul className="engagement-list">
          {items.map(item => <PredictionHistoryItem key={item.match_id} item={item} />)}
        </ul>} />
      <Link className="back-link" to="/predictions/upcoming">Find upcoming matches</Link>
    </section>
  </>
}
