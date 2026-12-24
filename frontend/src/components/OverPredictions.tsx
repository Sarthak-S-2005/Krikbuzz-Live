import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { request } from '../services/api'
import { errorMessage } from '../services/cricket'
import type { Match } from '../types/cricket'

type Standing = { rank: number; user_id: string; name: string; points: number }

export function OverPredictions({ match, publicId, changed }: {
  match: Match; publicId: string; changed: number
}) {
  const { session } = useAuth()
  const token = session.status === 'authenticated' && session.user.role === 'fan' ? session.token : ''
  const [standings, setStandings] = useState<Standing[] | null>(null)
  const [leaderboardError, setLeaderboardError] = useState(false)
  const [revision, setRevision] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    request<{ leaderboard: Standing[] }>(`/api/matches/${publicId}/leaderboard`, { signal: controller.signal })
      .then(result => {
        if (controller.signal.aborted) return
        setStandings(result.leaderboard)
        setLeaderboardError(false)
      })
      .catch(() => { if (!controller.signal.aborted) setLeaderboardError(true) })
    return () => controller.abort()
  }, [publicId, changed, revision])

  async function predict(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !token) return
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await request(`/api/matches/${match.id}/predictions`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ innings: Number(fields.get('innings')), over: Number(fields.get('over')),
          bucket: fields.get('bucket') }),
      })
      setNotice('Prediction saved.')
    } catch (cause) {
      setError(errorMessage(cause))
    } finally {
      setBusy(false)
    }
  }

  return <section className="panel cricket-panel engagement-panel" aria-labelledby="over-predictions-title">
    <h2 id="over-predictions-title">Over predictions</h2>
    <p className="match-meta">Pick the total runs before the first delivery of an over.</p>
    {session.status === 'anonymous' && <Link to="/login">Log in for over predictions</Link>}
    {token && match.status !== 'completed' && <form className="over-prediction-form" onSubmit={predict}>
      <label className="form-field">Innings
        <select name="innings" defaultValue={Math.max(1, match.current_innings)}>
          <option value="1">1</option>
          <option value="2">2</option>
        </select>
      </label>
      <label className="form-field">Over
        <input name="over" type="number" min={1} max={match.overs_limit} defaultValue={match.overs_limit} required />
      </label>
      <label className="form-field">Run bucket
        <select name="bucket">
          <option value="0-5">0–5 runs</option>
          <option value="6-10">6–10 runs</option>
          <option value="11+">11+ runs</option>
        </select>
      </label>
      <button className="button button-primary" disabled={busy}>{busy ? 'Saving…' : 'Save over prediction'}</button>
    </form>}
    {error && <p className="field-error" role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    <h3>Match leaderboard</h3>
    {leaderboardError && <p role="status">Leaderboard unavailable.{' '}
      <button className="button button-outline" onClick={() => setRevision(value => value + 1)}>Retry</button>
    </p>}
    {!standings && !leaderboardError && <p role="status">Loading leaderboard…</p>}
    {standings?.length === 0 && <p className="match-meta">No settled predictions yet.</p>}
    {Boolean(standings?.length) && <ol aria-label="Over prediction standings">
      {standings?.map(row => <li key={row.user_id}>{row.name} <strong>{row.points} points</strong></li>)}
    </ol>}
  </section>
}
