import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { MatchCard } from '../components/Cricket'
import { useAuth } from '../hooks/auth-context'
import { cricketApi, errorMessage } from '../services/cricket'
import type { Match, MatchFormat, Team } from '../types/cricket'

function TeamForm({ token, onCreated }: { token: string; onCreated: (team: Team) => void }) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    const players = String(data.get('players')).split(/\r?\n/).map(name => name.trim()).filter(Boolean)
    setSuccess('')
    if (players.length < 2 || players.length > 11 || new Set(players.map(name => name.toLowerCase())).size !== players.length ||
        players.some(name => name.length > 80)) {
      setError('Enter 2–11 unique player names, up to 80 characters each.')
      return
    }
    setPending(true)
    setError('')
    try {
      const team = await cricketApi.createTeam(token, {
        name: String(data.get('name')).trim(), code: String(data.get('code')).trim().toUpperCase(), players,
      })
      onCreated(team)
      form.reset()
      setSuccess(`${team.name} is ready to select.`)
    } catch (error) {
      setError(errorMessage(error))
    } finally {
      setPending(false)
    }
  }

  return <form className="panel cricket-panel admin-form" onSubmit={submit}>
    <h2>Create a team</h2>
    <fieldset disabled={pending}>
      <label className="form-field">Team name<input name="name" required maxLength={80} /></label>
      <label className="form-field">Team code<input name="code" required pattern="[A-Za-z0-9]{2,6}" maxLength={6} /></label>
      <label className="form-field">Players in batting order
        <textarea name="players" required rows={5} aria-describedby="team-players-hint" />
      </label>
      <p id="team-players-hint" className="field-hint">Enter 2–11 players, one name per line.</p>
      <button className="button button-outline">{pending ? 'Saving team…' : 'Save team'}</button>
    </fieldset>
    {error && <p className="form-error" role="alert">{error}</p>}
    {success && <p className="notice" role="status">{success}</p>}
  </form>
}

function CreateMatch({ teams, token }: { teams: Team[]; token: string }) {
  const [format, setFormat] = useState<MatchFormat>('T20')
  const [overs, setOvers] = useState(20)
  const [home, setHome] = useState('')
  const [away, setAway] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const navigate = useNavigate()

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!home || !away || home === away) return
    const data = new FormData(event.currentTarget)
    setPending(true)
    setError('')
    try {
      const match = await cricketApi.createMatch(token, {
        home_team_id: home, away_team_id: away, format, overs_limit: overs,
        venue: String(data.get('venue')).trim(), scheduled_at: new Date(String(data.get('time'))).toISOString(),
        simulated: data.has('simulated'),
      })
      navigate(`/admin/matches/${match.id}`, { state: { created: true } })
    } catch (error) {
      setError(errorMessage(error))
    } finally {
      setPending(false)
    }
  }

  return <form className="panel cricket-panel admin-form" onSubmit={submit}>
    <h2>Create a match</h2>
    {teams.length < 2 && <p className="match-meta">Add two teams to schedule a match.</p>}
    <fieldset disabled={pending || teams.length < 2}>
      <div className="form-pair">
        <label className="form-field">Home team<select value={home} onChange={event => setHome(event.target.value)} required>
          <option value="">Select home team</option>
          {teams.map(team => <option key={team.id} value={team.id} disabled={away === team.id}>{team.name}</option>)}
        </select></label>
        <label className="form-field">Away team<select value={away} onChange={event => setAway(event.target.value)} required>
          <option value="">Select away team</option>
          {teams.map(team => <option key={team.id} value={team.id} disabled={home === team.id}>{team.name}</option>)}
        </select></label>
      </div>
      <label className="form-field">Venue<input name="venue" required maxLength={120} /></label>
      <label className="form-field">Scheduled start (local time)<input name="time" type="datetime-local" required /></label>
      <div className="form-pair">
        <label className="form-field">Format<select value={format} onChange={event => {
          const selection = event.target.value as MatchFormat
          setFormat(selection); setOvers({ T20: 20, ODI: 50, Custom: 2 }[selection])
        }}><option>T20</option><option>ODI</option><option>Custom</option></select></label>
        <label className="form-field">Overs per innings<input type="number" min={1} max={format === 'T20' ? 20 : 50}
          value={overs || ''} required onChange={event => setOvers(Number(event.target.value))} /></label>
      </div>
      <label className="checkbox-field"><input type="checkbox" name="simulated" /> Simulated match</label>
      <button className="button button-primary">{pending ? 'Creating…' : 'Create match'}</button>
    </fieldset>
    {error && <p className="form-error" role="alert">{error}</p>}
  </form>
}

export function AdminMatches() {
  const { session } = useAuth()
  const token = session.status === 'authenticated' ? session.token : ''
  const [teams, setTeams] = useState<Team[]>([])
  const [matches, setMatches] = useState<Match[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const [more, setMore] = useState(false)

  useEffect(() => {
    const aborter = new AbortController()
    Promise.all([cricketApi.teams(token), cricketApi.list(aborter.signal, 0, 31)]).then(([teams, matches]) => {
      if (aborter.signal.aborted) return
      setTeams(teams)
      setMatches(matches.slice(0, 30))
      setMore(matches.length > 30)
    }).catch(error => {
      if (!aborter.signal.aborted) setError(errorMessage(error))
    }).finally(() => {
      if (!aborter.signal.aborted) setLoading(false)
    })
    return () => aborter.abort()
  }, [token, revision])

  async function loadMore() {
    setLoading(true)
    setError('')
    try {
      const extra = await cricketApi.list(new AbortController().signal, matches.length, 31)
      setMatches([...matches, ...extra.slice(0, 30)])
      setMore(extra.length > 30)
    } catch (error) {
      setError(errorMessage(error))
    } finally {
      setLoading(false)
    }
  }

  return <>
    <Link className="back-link" to="/">Match centre</Link>
    <h1 className="cricket-title">Manage matches</h1>
    {loading && <p className="panel match-feedback" role="status">Loading match management…</p>}
    {error && <div className="panel match-feedback"><p role="alert">{error}</p>
      <button className="button button-outline" disabled={loading} onClick={() => {
        setError(''); setLoading(true); setRevision(value => value + 1)
      }}>Retry</button></div>}
    <div className="admin-grid">
      <CreateMatch teams={teams} token={token} />
      <TeamForm token={token} onCreated={team => setTeams(current => [...current, team])} />
    </div>
    <section className="match-group">
      <h2>Manage an existing match</h2>
      {matches.some(match => match.id === 'demo') && <Link className="button button-outline"
        to="/admin/matches/demo/chat">Moderate demo chat</Link>}
      {!loading && !error && !matches.length && <p className="match-meta">No matches created yet.</p>}
      <div className="match-grid">{matches.map(match => <MatchCard key={match.id} match={match} admin />)}</div>
      {more && <button className="button button-outline history-button" disabled={loading} onClick={loadMore}>Load more matches</button>}
    </section>
  </>
}
