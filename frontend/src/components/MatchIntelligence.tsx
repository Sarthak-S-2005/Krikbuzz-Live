import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { errorMessage } from '../services/cricket'
import { intelligenceApi, modeLabel, sourceLabel, type Answer, type Insights } from '../services/intelligence'
import type { Match } from '../types/cricket'

const MAX_QUESTION = 320

function suggestions(match: Match) {
  if (match.status === 'scheduled') return ['Who won the toss?', 'Explain the match situation']
  if (match.status === 'completed') return ['Summarize the match', 'Who was the leading run scorer?', 'What was a key moment?']
  if (match.current_innings === 2) return ['How many runs are required to win?', 'Why did the required run rate change?', 'What happened in the previous over?']
  return ['Summarize the current innings', 'Who is the leading run scorer?', 'What happened in the previous over?']
}

export function MatchIntelligence({ match, snapshot }: { match: Match; snapshot: Insights | null }) {
  const { session } = useAuth()
  return <>
    {snapshot?.summaries.map(summary => <section className="panel cricket-panel engagement-panel ai-panel" key={summary.key}>
      <div className="engagement-heading">
        <h2>{summary.key === 'match' ? 'Match summary' : `Innings ${summary.key.at(-1)} summary`}</h2>
        <span className="match-meta">{sourceLabel[summary.source]}</span>
      </div>
      <p>{summary.text}</p>
    </section>)}
    <section className="panel cricket-panel engagement-panel ai-panel" aria-labelledby="ask-title">
      <div className="engagement-heading">
        <h2 id="ask-title">Ask the Match</h2>
        {snapshot && <span className="match-meta">{modeLabel[snapshot.mode]}</span>}
      </div>
      {session.status === 'authenticated' &&
        <QuestionForm key={session.token} match={match} token={session.token} />}
      {session.status === 'anonymous' &&
        <Link to="/login" state={{ from: `/matches/${match.id}` }}>Log in to ask a question</Link>}
    </section>
  </>
}

function QuestionForm({ match, token }: { match: Match; token: string }) {
  const [question, setQuestion] = useState('')
  const [answers, setAnswers] = useState<{ question: string; result: Answer }[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const field = useRef<HTMLInputElement>(null)
  const pending = useRef<AbortController | null>(null)
  const needed = question.trim()
  const count = Array.from(question).length
  useEffect(() => () => pending.current?.abort(), [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (pending.current || needed.length < 3 || count > MAX_QUESTION) return
    const aborter = new AbortController()
    pending.current = aborter
    setBusy(true)
    setError('')
    try {
      const result = await intelligenceApi.ask(match.id, token, needed, aborter.signal)
      if (aborter.signal.aborted) return
      setAnswers(current => [...current, { question: needed, result }].slice(-5))
      setQuestion('')
    } catch (cause) {
      if (!aborter.signal.aborted) setError(errorMessage(cause))
    } finally {
      if (!aborter.signal.aborted) {
        pending.current = null
        setBusy(false)
      }
    }
  }

  return <>
    <div className="ai-suggestions" aria-label="Suggested questions">
      {suggestions(match).map(text => <button className="button button-outline" disabled={busy} type="button"
        onClick={() => { setQuestion(text); setError(''); field.current?.focus() }} key={text}>{text}</button>)}
    </div>
    <form className="ai-question" onSubmit={submit}>
      <label className="form-field">Question about this match
        <input ref={field} value={question} onChange={event => setQuestion(event.target.value)}
          disabled={busy} aria-describedby="ask-limit" />
      </label>
      <div className="engagement-heading">
        <span id="ask-limit" className={count > MAX_QUESTION ? 'field-error' : 'match-meta'}>{count}/{MAX_QUESTION}</span>
        <button className="button button-primary" disabled={busy || needed.length < 3 || count > MAX_QUESTION}>
          {busy ? 'Checking the match…' : error ? 'Retry question' : 'Ask question'}
        </button>
      </div>
    </form>
    {error && <p role="alert" className="form-error">{error}</p>}
    <ol aria-live="polite" className="engagement-list ai-answers">
      {answers.map(({ question: submitted, result }, index) => <li key={`${index}-${submitted}`}>
        <strong>{submitted}</strong>
        <p>{result.answer}</p>
        <small className="match-meta">{sourceLabel[result.source]}
          {result.simulated && ' · Simulated fixture'}
          {match.last_sequence > result.sequence && ' · Based on an earlier score'}</small>
      </li>)}
    </ol>
  </>
}
