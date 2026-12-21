import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { useMatchChat } from '../hooks/useMatchChat'
import { errorMessage } from '../services/cricket'
import { CHAT_LIMIT, dateTime, engagementApi } from '../services/engagement'

export function MatchChat({ match }: { match: string }) {
  const { session } = useAuth()
  const room = useMatchChat(match)
  const list = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  const beforeHeight = useRef<number | null>(null)

  useLayoutEffect(() => {
    const element = list.current
    if (!element) return
    if (follow.current) element.scrollTop = element.scrollHeight
    else if (!room.loadingOlder && beforeHeight.current !== null) {
      element.scrollTop += element.scrollHeight - beforeHeight.current
    }
    if (!room.loadingOlder) beforeHeight.current = null
  }, [room.messages, room.loadingOlder])

  function loadEarlier() {
    beforeHeight.current = list.current?.scrollHeight ?? null
    follow.current = false
    void room.loadOlder()
  }

  return <section className="panel cricket-panel engagement-panel" id="fan-chat" tabIndex={-1} aria-labelledby="chat-title">
    <div className="engagement-heading"><h2 id="chat-title">Fan chat</h2>
      <span className="match-meta" role="status">{room.connection}</span></div>
    {room.loading && <p role="status">Loading chat…</p>}
    {room.error && <div><p className="form-error" role="alert">{room.error}</p>
      <button className="button button-outline" onClick={room.reconnect}>Retry chat</button></div>}
    {!room.loading && !room.error && !room.messages.length && <p className="match-meta">No messages yet.</p>}
    {room.hasMore && <button className="button button-outline" disabled={room.loadingOlder} onClick={loadEarlier}>
      {room.loadingOlder ? 'Loading…' : 'Load earlier messages'}
    </button>}
    {room.olderError && <p className="form-error" role="alert">{room.olderError}</p>}
    <div ref={list} className="chat-scroll" tabIndex={0} aria-label="Match chat history" onScroll={event => {
      const { scrollHeight, scrollTop, clientHeight } = event.currentTarget
      follow.current = scrollHeight - scrollTop - clientHeight < 48
    }}>
      <ol className="chat-messages">
        {room.messages.map(message => <li key={message.id}>
          <div><strong>{message.sender}</strong> <time dateTime={message.created_at}>{dateTime(message.created_at)}</time></div>
          <p>{message.body}</p>
        </li>)}
      </ol>
    </div>
    {session.status === 'anonymous' && <Link to="/login" state={{ from: `/matches/${match}` }}>Log in to join the chat</Link>}
    {session.status === 'authenticated' && session.user.role === 'fan' && <ChatComposer
      key={session.token} match={match} token={session.token} revision={room.restrictionRevision} />}
  </section>
}

function ChatComposer({ match, token, revision }: { match: string; token: string; revision: number }) {
  const [draft, setDraft] = useState('')
  const [mutedUntil, setMutedUntil] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [statusError, setStatusError] = useState('')
  const [statusReady, setStatusReady] = useState(false)
  const [busy, setBusy] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [sent, setSent] = useState(false)
  const pending = useRef<{ id: string; body: string } | null>(null)
  const submitting = useRef<AbortController | null>(null)
  const count = Array.from(draft).length

  useEffect(() => () => submitting.current?.abort(), [])
  useEffect(() => {
    if (revision === 0) return
    const aborter = new AbortController()
    engagementApi.chatStatus(match, token, aborter.signal).then(status => {
      if (aborter.signal.aborted) return
      setMutedUntil(status.muted_until)
      setStatusReady(true)
      setStatusError('')
    }).catch(cause => {
      if (!aborter.signal.aborted) {
        setStatusReady(false)
        setStatusError(errorMessage(cause))
      }
    })
    return () => aborter.abort()
  }, [match, token, revision, refresh])

  useEffect(() => {
    if (!mutedUntil) return
    const timeout = setTimeout(() => setRefresh(value => value + 1),
      Math.max(500, Date.parse(mutedUntil) - Date.now() + 500))
    return () => clearTimeout(timeout)
  }, [mutedUntil])

  async function send(event: FormEvent) {
    event.preventDefault()
    const body = draft.trim()
    if (!body || busy || !statusReady || mutedUntil || count > CHAT_LIMIT) return
    const current = pending.current?.body === body ? pending.current : { id: crypto.randomUUID(), body }
    pending.current = current
    const controller = new AbortController()
    submitting.current = controller
    setBusy(true)
    setError('')
    setSent(false)
    try {
      const result = await engagementApi.send(match, token, current.id, body, controller.signal)
      if (controller.signal.aborted) return
      pending.current = null
      setDraft('')
      setSent(!result.removed)
      if (result.removed) setError('That message was removed by a moderator.')
    } catch (cause) {
      if (controller.signal.aborted) return
      setError(errorMessage(cause))
      setRefresh(value => value + 1)
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  return <form className="chat-composer" onSubmit={send}>
    {mutedUntil && <p className="notice" role="status">You are muted until {dateTime(mutedUntil)}.</p>}
    {statusError && <div className="match-feedback">
      <p className="form-error" role="alert">{statusError}</p>
      <button type="button" className="button button-outline" onClick={() => setRefresh(value => value + 1)}>Retry posting status</button>
    </div>}
    <label className="form-field">Message<textarea rows={2} value={draft} disabled={busy || Boolean(mutedUntil)}
      aria-describedby="chat-count" onChange={event => { setDraft(event.target.value); setSent(false) }} /></label>
    <div className="engagement-heading">
      <span className={count > CHAT_LIMIT ? 'field-error' : 'match-meta'} id="chat-count">{count}/{CHAT_LIMIT}</span>
      <button className="button button-primary" disabled={busy || !statusReady || Boolean(mutedUntil) || !draft.trim() || count > CHAT_LIMIT}>
        {busy ? 'Sending…' : 'Send message'}
      </button>
    </div>
    {sent && <span role="status" className="chat-sent">Message sent.</span>}
    {error && <p className="form-error" role="alert">{error}</p>}
  </form>
}
