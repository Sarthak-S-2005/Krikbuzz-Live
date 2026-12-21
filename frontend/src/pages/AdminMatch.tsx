import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { playerName } from '../components/Cricket'
import { useAuth } from '../hooks/auth-context'
import { useLiveMatch } from '../hooks/useLiveMatch'
import { ApiError } from '../services/api'
import { cricketApi, errorMessage } from '../services/cricket'
import type { DeliveryInput, Dismissal, Extra, Innings, Match, MatchEvent, Simulation } from '../types/cricket'
import { ConnectionStatus, ScoreHeader } from './MatchDetail'

function StartMatch({ match, disabled, onStart }: {
  match: Match; disabled: boolean; onStart: (winner: string, decision: 'bat' | 'bowl') => void
}) {
  return <form className="panel cricket-panel admin-form" onSubmit={event => {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    onStart(String(data.get('winner')), data.get('decision') === 'bowl' ? 'bowl' : 'bat')
  }}>
    <h2>Start match</h2>
    <fieldset disabled={disabled}>
      <label className="form-field">Toss winner<select name="winner">
        {[match.home, match.away].map(team => <option value={team.id} key={team.id}>{team.name}</option>)}
      </select></label>
      <label className="form-field">Toss decision<select name="decision"><option value="bat">Bat</option><option value="bowl">Bowl</option></select></label>
      <button className="button button-primary">Start match</button>
    </fieldset>
  </form>
}

function DeliveryForm({ match, innings, disabled, onSubmit }: {
  match: Match; innings: Innings; disabled: boolean; onSubmit: (data: DeliveryInput) => void
}) {
  const [runs, setRuns] = useState(0)
  const [extra, setExtra] = useState<Extra | ''>('')
  const [extras, setExtras] = useState(0)
  const [dismissal, setDismissal] = useState<Dismissal | ''>('')
  const [bowler, setBowler] = useState(innings.bowler_id ?? '')
  const noBatRuns = extra !== '' && extra !== 'no_ball'
  const maximumExtras = extra === 'wide' ? 5 : 4
  const winning = innings.target !== null && innings.runs + runs + extras >= innings.target
  const winningPenalty = innings.target === innings.runs + 1 && (extra === 'wide' || extra === 'no_ball')
  const invalidChaseRuns = innings.target !== null && innings.runs + runs + extras > innings.target &&
    (winningPenalty || !([4, 6].includes(runs) || (extra === 'wide' ? extras === 5 : extras === 4)))
  const availableDismissals: Dismissal[] = winning ? [] :
    innings.free_hit || extra === 'no_ball' ? ['run_out'] :
      extra === 'wide' ? ['stumped', 'hit_wicket', 'run_out'] :
        extra ? ['run_out'] : ['bowled', 'caught', 'lbw', 'stumped', 'hit_wicket', 'run_out']
  const validDismissal = !dismissal || (availableDismissals.includes(dismissal) &&
    (dismissal === 'run_out' ? runs <= 3 && extras <= (extra === 'wide' ? 4 : 3) :
      runs === 0 && extras <= 1))

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!validDismissal || invalidChaseRuns || !bowler) return
    const data = new FormData(event.currentTarget)
    onSubmit({
      submission_id: crypto.randomUUID(), expected_sequence: match.last_sequence, bowler_id: bowler,
      bat_runs: runs, extra_type: extra || null, extra_runs: extras, dismissal: dismissal || null,
      dismissed_id: dismissal === 'run_out' ? String(data.get('dismissed')) : null, crossed: data.has('crossed'),
    })
  }

  return <form className="panel cricket-panel admin-form" onSubmit={submit}>
    <h2>Score a delivery</h2>
    <p className="match-meta">{playerName(match, innings.striker_id)} on strike · {innings.overs} overs</p>
    <fieldset disabled={disabled}>
      <label className="form-field">Bowler<select value={bowler} onChange={event => setBowler(event.target.value)}>
        {innings.eligible_bowler_ids.map(id => <option key={id} value={id}>{playerName(match, id)}</option>)}
      </select></label>
      <div className="form-field"><span id="bat-runs">Runs off the bat</span>
        <div className="run-options" role="group" aria-labelledby="bat-runs">
          {[0, 1, 2, 3, 4, 6].map(value => <button key={value} type="button" className="button button-outline"
            disabled={noBatRuns && value !== 0} aria-pressed={value === runs} onClick={() => setRuns(value)}>{value}</button>)}
        </div>
      </div>
      <div className="form-pair">
        <label className="form-field">Extras<select value={extra} onChange={event => {
          const value = event.target.value as Extra | ''
          setExtra(value); setExtras(value ? 1 : 0); setDismissal('')
          if (value && value !== 'no_ball') setRuns(0)
        }}><option value="">None</option><option value="wide">Wide</option><option value="no_ball">No-ball</option>
          <option value="bye">Bye</option><option value="leg_bye">Leg-bye</option>
        </select></label>
        {extra && <label className="form-field">Extra runs<select value={extras}
          onChange={event => setExtras(Number(event.target.value))} disabled={extra === 'no_ball'}>
          {Array.from({ length: extra === 'no_ball' ? 1 : maximumExtras }, (_, i) => i + 1)
            .map(value => <option key={value}>{value}</option>)}
        </select></label>}
      </div>
      <label className="form-field">Wicket<select value={dismissal} onChange={event => setDismissal(event.target.value as Dismissal | '')}>
        <option value="">No wicket</option>
        {availableDismissals.map(value => <option key={value} value={value}>{value.replace('_', ' ')}</option>)}
        {dismissal && !availableDismissals.includes(dismissal) && <option value={dismissal} disabled>{dismissal.replace('_', ' ')}</option>}
      </select></label>
      {dismissal === 'run_out' && <>
        <label className="form-field">Batter run out<select name="dismissed">
          {[innings.striker_id, innings.non_striker_id].map(id => <option key={id} value={id ?? ''}>{playerName(match, id)}</option>)}
        </select></label>
        <label className="checkbox-field"><input name="crossed" type="checkbox" /> Crossed on the incomplete run</label>
      </>}
      {!validDismissal && <p className="field-error">This wicket is unavailable with the selected runs or extras.</p>}
      {invalidChaseRuns && <p className="field-error">Enter only the winning runs for this delivery.</p>}
      <button className="button button-primary" disabled={!validDismissal || invalidChaseRuns}>Record delivery</button>
    </fieldset>
  </form>
}

type SimulatorAction = 'start' | 'pause' | 'resume' | 'stop'

function SimulatorControls({ simulation, busy, onAction }: {
  simulation: Simulation | null; busy: boolean; onAction: (action: SimulatorAction, interval: number, seed?: number) => void
}) {
  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const seed = data.get('seed')
    onAction('start', Number(data.get('interval')), seed === '' ? undefined : Number(seed))
  }
  return <section className="panel cricket-panel admin-form">
    <h2>Simulator</h2>
    <p className="match-meta" role="status">{simulation ? `Simulator ${simulation.status}` : 'Checking simulator status…'}</p>
    {simulation?.error && <p className="form-error" role="alert">{simulation.error}</p>}
    {simulation?.status === 'stopped' && <form onSubmit={start}>
      <fieldset disabled={busy}>
        <label className="form-field">Seconds per delivery<input name="interval" type="number" defaultValue="1.25" min="0.05" max="60" step="0.05" required /></label>
        <label className="form-field">Random seed (optional)<input name="seed" type="number" min="0" max="4294967295" step="1" /></label>
        <button className="button button-primary">Start simulator</button>
      </fieldset>
    </form>}
    {simulation && simulation.status !== 'stopped' && <div className="run-options">
      {simulation.status === 'running' ?
        <button className="button button-outline" disabled={busy} onClick={() => onAction('pause', 1.25)}>Pause</button> :
        <button className="button button-outline" disabled={busy} onClick={() => onAction('resume', 1.25)}>Resume</button>}
      <button className="button button-outline" disabled={busy} onClick={() => onAction('stop', 1.25)}>Stop</button>
    </div>}
  </section>
}

function AdminMatchContent({ id }: { id: string }) {
  const { session } = useAuth()
  const token = session.status === 'authenticated' ? session.token : ''
  const { state } = useLocation()
  const { match, connection, error, retry } = useLiveMatch(id)
  const [pending, setPending] = useState(false)
  const [committed, setCommitted] = useState(0)
  const [actionError, setActionError] = useState('')
  const [success, setSuccess] = useState('')
  const [simulation, setSimulation] = useState<Simulation | null>(null)
  const [simError, setSimError] = useState('')
  const [uncertain, setUncertain] = useState<DeliveryInput | null>(null)
  const simRevision = useRef(0)
  const isLive = match?.status === 'live'

  useEffect(() => {
    if (!isLive) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    let inFlight = false
    async function poll() {
      if (controller.signal.aborted || document.hidden || inFlight) return
      inFlight = true
      const revision = simRevision.current
      try {
        const data = await cricketApi.simulation(token, id, controller.signal)
        if (!controller.signal.aborted && revision === simRevision.current) { setSimulation(data); setSimError('') }
      } catch (error) {
        if (!controller.signal.aborted && revision === simRevision.current) setSimError(errorMessage(error))
      } finally {
        inFlight = false
        if (!controller.signal.aborted && !document.hidden) timer = setTimeout(poll, 5000)
      }
    }
    function visibilityChanged() {
      clearTimeout(timer)
      if (!document.hidden) void poll()
    }
    document.addEventListener('visibilitychange', visibilityChanged)
    void poll()
    return () => {
      controller.abort()
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', visibilityChanged)
    }
  }, [id, isLive, token])

  async function apply(action: () => Promise<MatchEvent>, message: string, delivery?: DeliveryInput) {
    setPending(true)
    setActionError('')
    setSuccess('')
    try {
      const event = await action()
      setCommitted(event.sequence)
      setUncertain(null)
      setSuccess(message)
    } catch (error) {
      const ambiguous = !(error instanceof ApiError) || error.status >= 500
      setUncertain(delivery && ambiguous ? delivery : null)
      setActionError(errorMessage(error))
    } finally {
      setPending(false)
    }
  }

  function submitDelivery(data: DeliveryInput) {
    return apply(() => cricketApi.delivery(token, id, data), 'Delivery recorded.', data)
  }

  async function simulate(action: SimulatorAction, interval: number, seed?: number) {
    simRevision.current++
    setPending(true)
    setActionError('')
    setSuccess('')
    try {
      setSimulation(await cricketApi.simulate(token, id, action, interval, seed))
      setSimError('')
    } catch (error) {
      setActionError(errorMessage(error))
    } finally {
      simRevision.current++
      setPending(false)
    }
  }

  const waiting = pending || connection !== 'connected' || (match?.last_sequence ?? 0) < committed
  const innings = match?.innings.at(-1)
  const simulatorReady = simulation !== null && !simError
  return <>
    <div className="match-links"><Link className="back-link" to="/admin">Manage matches</Link>
      <Link className="back-link" to={`/matches/${id}`}>Public scorecard</Link>
      {match && <Link className="back-link" to={`/admin/matches/${id}/chat`}>Moderate chat</Link>}</div>
    {!match && !error && <p className="panel match-feedback" role="status">Loading match…</p>}
    {error && <div className="panel match-feedback"><p role="alert">{error}</p>
      <button className="button button-outline" onClick={retry}>Retry</button></div>}
    {match && <>
      <ScoreHeader match={match} />
      <ConnectionStatus connection={connection} />
      {pending && <p className="match-meta" role="status">Saving match changes…</p>}
      {(success || state?.created) && <p className="notice" role="status">{success || 'Match created.'}</p>}
      {actionError && <p className="form-error" role="alert">{actionError}</p>}
      {uncertain && <div className="panel match-feedback">
        <p>The delivery may already be recorded. Retry the same submission to confirm it.</p>
        <button className="button button-outline" disabled={pending} onClick={() => submitDelivery(uncertain)}>Retry delivery</button>
      </div>}
      <div className="admin-grid">
        {match.phase === 'scheduled' && <StartMatch match={match} disabled={waiting} onStart={(winner, decision) => {
          void apply(() => cricketApi.start(token, id, { toss_winner_id: winner, toss_decision: decision }), 'Match started.')
        }} />}
        {match.phase === 'playing' && innings && <DeliveryForm key={match.last_sequence} match={match} innings={innings}
          disabled={waiting || !!uncertain || !simulatorReady || simulation.status === 'running'} onSubmit={submitDelivery} />}
        {match.phase === 'innings_break' && <section className="panel cricket-panel">
          <h2>Innings break</h2>
          <button className="button button-primary history-button" disabled={waiting || !!uncertain || !simulatorReady || simulation.status === 'running'}
            onClick={() => apply(() => cricketApi.nextInnings(token, id), 'Second innings started.')}>Start second innings</button>
        </section>}
        {isLive && <SimulatorControls simulation={simulation} busy={pending ||
          (simulation?.status === 'stopped' && (waiting || !!uncertain || !!simError))} onAction={simulate} />}
        {isLive && simError && <p className="form-error" role="alert">{simError}</p>}
      </div>
    </>}
  </>
}

export function AdminMatch() {
  const { matchId } = useParams()
  return matchId ? <AdminMatchContent key={matchId} id={matchId} /> : null
}
