import { useEffect, useRef, useState, type FormEvent } from 'react'
import { errorMessage } from '../services/cricket'
import { dateTime, engagementApi, type ModerationAction } from '../services/engagement'
import { intelligenceApi, sourceLabel, type Recommendation } from '../services/intelligence'

const labels: Record<string, string> = {
  harassment: 'Harassment', abuse: 'Abusive language', hate: 'Hate speech', threat: 'Threat',
  spam: 'Spam', disruption: 'Repeated disruption',
}

export function AIRecommendations({ match, token, removedIds, onRemoval }: {
  match: string; token: string; removedIds: string[]; onRemoval: (action: ModerationAction) => void
}) {
  const [items, setItems] = useState<Recommendation[]>([])
  const [more, setMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [target, setTarget] = useState<Recommendation | null>(null)
  const active = useRef<AbortController | null>(null)
  const reasonInput = useRef<HTMLInputElement>(null)

  async function load(signal: AbortSignal, before?: string) {
    setError('')
    setLoading(true)
    try {
      const page = await intelligenceApi.recommendations(match, token, signal, before)
      if (signal.aborted) return
      setItems(current => before ? [...current, ...page.items] : page.items)
      setMore(page.has_more)
    } catch (cause) {
      if (!signal.aborted) setError(errorMessage(cause))
    } finally {
      if (!signal.aborted) setLoading(false)
    }
  }

  useEffect(() => {
    const aborter = new AbortController()
    active.current = aborter
    void load(aborter.signal)
    return () => aborter.abort()
  }, [match, token])

  useEffect(() => { if (target) reasonInput.current?.focus() }, [target])

  async function acknowledge(item: Recommendation) {
    const signal = active.current?.signal
    if (!signal || saving) return
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const review = await intelligenceApi.review(match, item.id, token, signal)
      if (signal.aborted) return
      setItems(current => current.map(row => row.id === item.id ? { ...row, ...review } : row))
      setNotice('Recommendation marked reviewed.')
    } catch (cause) {
      if (!signal.aborted) setError(errorMessage(cause))
    } finally {
      if (!signal.aborted) setSaving(false)
    }
  }

  async function remove(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const signal = active.current?.signal
    if (!signal || !target || saving) return
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const reason = String(new FormData(event.currentTarget).get('reason')).trim()
      const action = await engagementApi.remove(match, token, target.message_id, reason, signal)
      if (signal.aborted) return
      setItems(current => current.map(row => row.id === target.id ? { ...row, removed: true } : row))
      onRemoval(action)
      setNotice('Flagged message removed.')
      setTarget(null)
    } catch (cause) {
      if (!signal.aborted) setError(errorMessage(cause))
    } finally {
      if (!signal.aborted) setSaving(false)
    }
  }

  return <section className="panel cricket-panel engagement-panel ai-panel" aria-labelledby="recommendations-title">
    <div className="engagement-heading">
      <h2 id="recommendations-title">Moderation recommendations</h2>
      <button className="button button-outline" disabled={loading || saving}
        onClick={() => active.current && load(active.current.signal)}>Refresh recommendations</button>
    </div>
    {loading && !items.length && <p role="status" className="match-meta">Loading recommendations…</p>}
    {!loading && !error && !items.length && <p className="match-meta">No messages flagged for review.</p>}
    {error && <p role="alert" className="form-error">{error}</p>}
    {notice && <p role="status" className="notice">{notice}</p>}
    {target && <form className="ai-question" onSubmit={remove} aria-label="Remove flagged message">
      <label className="form-field">Reason for removing this message
        <input ref={reasonInput} name="reason" required maxLength={300} disabled={saving} />
      </label>
      <div className="moderation-controls">
        <button className="button button-primary" disabled={saving}>Confirm flagged message removal</button>
        <button className="button button-outline" type="button" disabled={saving} onClick={() => setTarget(null)}>Cancel removal</button>
      </div>
    </form>}
    <ul className="engagement-list">
      {items.map(item => {
        const removed = item.removed || removedIds.includes(item.message_id)
        return <li key={item.id}>
          <p><strong>{item.sender}</strong> <time className="match-meta" dateTime={item.finished_at}>{dateTime(item.finished_at)}</time></p>
          <p className="chat-body">{item.body}</p>
          <p className="match-meta">{item.labels.map(label => labels[label] ?? label).join(' · ')} · {sourceLabel[item.source]}</p>
          {removed && <p className="match-meta">Removed from public chat</p>}
          {item.reviewed_at && <p className="match-meta">Reviewed {dateTime(item.reviewed_at)}</p>}
          <div className="moderation-controls">
            {!item.reviewed_at && <button className="button button-outline" disabled={saving || loading}
              onClick={() => acknowledge(item)}>Mark reviewed</button>}
            {!removed && <button className="button button-outline" disabled={saving || loading}
              onClick={() => setTarget(item)}>Remove flagged message</button>}
          </div>
        </li>
      })}
    </ul>
    {more && <button className="button button-outline" disabled={loading || saving}
      onClick={() => active.current && load(active.current.signal, items.at(-1)?.id)}>Load earlier recommendations</button>}
  </section>
}
