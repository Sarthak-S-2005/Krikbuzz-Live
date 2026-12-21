import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { ApiError } from '../services/api'
import { errorMessage } from '../services/cricket'
import { dateTime, engagementApi, type PredictionState } from '../services/engagement'
import type { Match } from '../types/cricket'

export function PredictionPanel({ match }: { match: Match }) {
  const { session } = useAuth()
  const token = session.status === 'authenticated' && session.user.role === 'fan' ? session.token : ''
  if (session.status === 'authenticated' && session.user.role === 'admin') return null
  return <PredictionContent key={token} match={match} token={token} anonymous={session.status === 'anonymous'} />
}

function PredictionContent({ match, token, anonymous }: { match: Match; token: string; anonymous: boolean }) {
  const [state, setState] = useState<PredictionState | null>(null)
  const [team, setTeam] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [revision, setRevision] = useState(0)
  const [expired, setExpired] = useState(Date.now() >= Date.parse(match.scheduled_at))
  const [lifetime] = useState(() => ({ controller: new AbortController() }))

  useEffect(() => {
    lifetime.controller = new AbortController()
    return () => lifetime.controller.abort()
  }, [lifetime])

  useEffect(() => {
    if (!token) return
    const aborter = new AbortController()
    engagementApi.prediction(match.id, token, aborter.signal).then(next => {
      if (aborter.signal.aborted) return
      setState(next)
      setError('')
      setTeam(previous => previous || next.prediction?.team_id || '')
    }).catch(cause => {
      if (!aborter.signal.aborted) setError(errorMessage(cause))
    })
    return () => aborter.abort()
  }, [match.id, match.status, token, revision])

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>
    function check() {
      const remaining = Date.parse(match.scheduled_at) - Date.now()
      setExpired(remaining <= 0)
      if (remaining > 0) timer = setTimeout(check, Math.min(remaining, 2_147_483_647))
    }
    check()
    return () => clearTimeout(timer)
  }, [match.scheduled_at])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!team || busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const signal = lifetime.controller.signal
      const next = await engagementApi.predict(match.id, token, team, signal)
      if (signal.aborted) return
      setState(current => current?.prediction?.settled_at ? current : next)
      setNotice('Prediction saved.')
    } catch (cause) {
      if (!lifetime.controller.signal.aborted) {
        setError(errorMessage(cause))
        if (cause instanceof ApiError && cause.status === 409) setRevision(value => value + 1)
      }
    } finally {
      if (!lifetime.controller.signal.aborted) setBusy(false)
    }
  }

  const locked = match.status !== 'scheduled' || expired || state?.open === false
  const prediction = state?.prediction
  const status = locked && prediction?.status === 'pending' ? 'locked' : prediction?.status
  return <section className="panel cricket-panel engagement-panel" aria-labelledby="prediction-title">
    <h2 id="prediction-title">Match prediction</h2>
    <p className="match-meta">Deadline <time dateTime={state?.deadline ?? match.scheduled_at}>
      {dateTime(state?.deadline ?? match.scheduled_at)}
    </time></p>
    {prediction && <p>Your pick <strong>{prediction.team}</strong> · <span className="prediction-status">{status}</span>
      {prediction.settled_at && <> · {prediction.points} points</>}
      {prediction.winner && <> · Winner {prediction.winner}</>}
    </p>}
    {locked && !prediction && <p>Predictions are closed.</p>}
    {!locked && anonymous && <Link to="/login" state={{ from: `/matches/${match.id}` }}>Log in to predict</Link>}
    {token && !state && !error && <p role="status">Loading prediction…</p>}
    {token && !locked && state && <form onSubmit={submit}>
      <fieldset className="prediction-choices" disabled={busy}>
        <legend>Pick the winner</legend>
        {[match.home, match.away].map(option => <label key={option.id} className="prediction-choice">
          <input type="radio" name="predicted-team" value={option.id} checked={team === option.id}
            onChange={() => setTeam(option.id)} /> {option.name}
        </label>)}
      </fieldset>
      <button className="button button-primary" disabled={!team || busy || team === prediction?.team_id}>
        {busy ? 'Saving…' : prediction ? 'Update prediction' : 'Save prediction'}
      </button>
    </form>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    {!state && error && <button className="button button-outline" onClick={() => {
      setError(''); setRevision(value => value + 1)
    }}>Retry prediction</button>}
  </section>
}
