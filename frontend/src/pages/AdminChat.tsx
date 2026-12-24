import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AIRecommendations } from '../components/AIRecommendations'
import { useAuth } from '../hooks/auth-context'
import { cricketApi, errorMessage } from '../services/cricket'
import { dateTime, engagementApi, type AdminMessage, type ModerationAction } from '../services/engagement'

type Target = { action: 'remove' | 'mute' | 'unmute'; message: AdminMessage }

export function AdminChat() {
  const { matchId } = useParams()
  const { session } = useAuth()
  return matchId && session.status === 'authenticated' && session.user.role === 'admin' ?
    <ModerationRoom key={matchId} match={matchId} token={session.token} /> : null
}

function ModerationRoom({ match, token }: { match: string; token: string }) {
  const [messages, setMessages] = useState<AdminMessage[]>([])
  const [actions, setActions] = useState<ModerationAction[]>([])
  const [title, setTitle] = useState('')
  const [target, setTarget] = useState<Target | null>(null)
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(true)
  const [working, setWorking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [more, setMore] = useState(false)
  const [moreActions, setMoreActions] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [operationError, setOperationError] = useState('')
  const [lifetime] = useState(() => ({ controller: new AbortController() }))
  const reasonField = useRef<HTMLInputElement>(null)
  const targetControl = useRef<HTMLButtonElement | null>(null)
  const feedback = useRef<HTMLParagraphElement>(null)

  useEffect(() => {
    lifetime.controller = new AbortController()
    return () => lifetime.controller.abort()
  }, [lifetime])
  useEffect(() => {
    if (target) reasonField.current?.focus()
  }, [target])
  useEffect(() => {
    if (notice) feedback.current?.focus()
  }, [notice])
  useEffect(() => {
    const controller = new AbortController()
    Promise.all([
      engagementApi.adminChat(match, token, controller.signal),
      engagementApi.actions(match, token, controller.signal),
      match === 'demo' ? null : cricketApi.snapshot(match, controller.signal),
    ]).then(([page, log, snapshot]) => {
      if (controller.signal.aborted) return
      setMessages(page.messages)
      setMore(page.has_more)
      setActions(log.items)
      setMoreActions(log.has_more)
      setTitle(snapshot ? `${snapshot.match.home.name} vs ${snapshot.match.away.name}` : 'Competition demo')
    }).catch(cause => {
      if (!controller.signal.aborted) setError(errorMessage(cause))
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false)
    })
    return () => controller.abort()
  }, [match, token, revision])

  async function earlier(source: 'messages' | 'actions') {
    const { signal } = lifetime.controller
    setWorking(true)
    setError('')
    try {
      if (source === 'messages') {
        const page = await engagementApi.adminChat(match, token, signal, messages[0]?.id)
        setMessages([...page.messages, ...messages])
        setMore(page.has_more)
      } else {
        const page = await engagementApi.actions(match, token, signal, actions.at(-1)?.id)
        setActions([...actions, ...page.items])
        setMoreActions(page.has_more)
      }
    } catch (cause) {
      if (!signal.aborted) setError(errorMessage(cause))
    } finally {
      if (!signal.aborted) setWorking(false)
    }
  }

  async function moderate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!target || saving || working) return
    const { signal } = lifetime.controller
    const form = new FormData(event.currentTarget)
    const reason = String(form.get('reason')).trim()
    setSaving(true)
    setOperationError('')
    setNotice('')
    try {
      const result = target.action === 'remove'
        ? await engagementApi.remove(match, token, target.message.id, reason, signal)
        : await engagementApi.restrict(match, token, target.message.sender_id, target.action,
          reason, Number(form.get('minutes') || 15), signal)
      if (signal.aborted) return
      setActions(current => [result, ...current.filter(action => action.id !== result.id)])
      setMessages(current => current.map(message => {
        if (result.message_id === message.id) return { ...message, removed: true }
        if (result.fan_id === message.sender_id) return { ...message, muted_until: result.muted_until }
        return message
      }))
      setNotice(result.action === 'remove' ? 'Message removed.' : result.action === 'mute' ? 'Fan muted.' : 'Fan unmuted.')
      setTarget(null)
    } catch (cause) {
      if (!signal.aborted) setOperationError(errorMessage(cause))
    } finally {
      if (!signal.aborted) setSaving(false)
    }
  }

  function refresh() {
    setLoading(true)
    setError('')
    setRevision(value => value + 1)
  }

  return <>
    <div className="match-links"><Link className="back-link" to="/admin">Choose another match</Link>
      <Link className="back-link" to={match === 'demo' ? '/matches/demo' : `/admin/matches/${match}`}>{match === 'demo' ? 'Watch the demo' : 'Match management'}</Link></div>
    <h1 className="cricket-title">Chat moderation</h1>
    {title && <p className="match-meta">{title}</p>}
    <button className="button button-outline history-button" disabled={loading || saving || working}
      onClick={refresh}>Refresh moderation</button>
    {loading && <p role="status">Loading moderation…</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    {notice && <p className="notice" tabIndex={-1} role="status" ref={feedback}>{notice}</p>}
    {target && <form className="panel cricket-panel admin-form" onSubmit={moderate}>
      <h2>{target.action === 'remove' ? 'Remove this message?' :
        `${target.action === 'mute' ? 'Mute' : 'Unmute'} ${target.message.sender}?`}</h2>
      <fieldset disabled={saving}>
        <label className="form-field">Moderation reason<input ref={reasonField} name="reason" required maxLength={300} /></label>
        {target.action === 'mute' && <label className="form-field">Mute duration in minutes
          <input name="minutes" type="number" min={1} max={1440} defaultValue={15} required /></label>}
        <div className="moderation-controls">
          <button className="button button-primary">{saving ? 'Saving…' : `Confirm ${target.action}`}</button>
          <button type="button" className="button button-outline" onClick={() => {
            setTarget(null); setOperationError(''); targetControl.current?.focus()
          }}>Cancel</button>
        </div>
      </fieldset>
      {operationError && <p className="form-error" role="alert">{operationError}</p>}
    </form>}
    <AIRecommendations match={match} token={token} removedIds={messages.filter(message => message.removed).map(message => message.id)}
      onRemoval={action => {
        setMessages(current => current.map(message => message.id === action.message_id ? { ...message, removed: true } : message))
        setActions(current => [action, ...current.filter(item => item.id !== action.id)])
      }} />
    <div className="admin-grid">
      <section className="panel cricket-panel engagement-panel"><h2>Match messages</h2>
        {!loading && !error && !messages.length && <p className="match-meta">No messages to moderate.</p>}
        {more && <button className="button button-outline" disabled={working || loading || saving}
          onClick={() => earlier('messages')}>Load earlier messages</button>}
        <ul className="engagement-list">{messages.map(message => {
          const muted = message.muted_until && Date.parse(message.muted_until) > Date.now()
          function choose(action: Target['action'], button: HTMLButtonElement) {
            targetControl.current = button
            setOperationError('')
            setTarget({ action, message })
          }
          return <li key={message.id}>
            <strong>{message.sender}</strong> <time className="match-meta" dateTime={message.created_at}>{dateTime(message.created_at)}</time>
            <p className="chat-body">{message.body}</p>
            {message.removed && <p className="match-meta">Removed from public chat</p>}
            {muted && <p className="match-meta">Muted until {dateTime(message.muted_until!)}</p>}
            <div className="moderation-controls">
              {!message.removed && <button className="button button-outline" disabled={saving || working}
                onClick={event => choose('remove', event.currentTarget)}>Remove message</button>}
              <button className="button button-outline" disabled={saving || working}
                onClick={event => choose(muted ? 'unmute' : 'mute', event.currentTarget)}>
                {muted ? 'Unmute fan' : 'Mute fan'}
              </button>
            </div>
          </li>
        })}</ul>
      </section>
      <section className="panel cricket-panel engagement-panel"><h2>Moderation log</h2>
        {!loading && !error && !actions.length && <p className="match-meta">No moderation actions yet.</p>}
        <ol className="engagement-list">{actions.map(action => <li key={action.id}>
          <strong className="prediction-status">{action.action}</strong> <time className="match-meta" dateTime={action.created_at}>{dateTime(action.created_at)}</time>
          <p>{action.reason}</p>
          <p className="match-meta">Admin {action.admin_id}</p>
          <p className="match-meta">{action.message_id ? `Message ${action.message_id}` : `Fan ${action.fan_id}`}</p>
        </li>)}</ol>
        {moreActions && <button className="button button-outline" disabled={working || loading || saving}
          onClick={() => earlier('actions')}>Load earlier actions</button>}
      </section>
    </div>
  </>
}
