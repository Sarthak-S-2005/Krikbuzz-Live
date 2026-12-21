import { LoaderCircle } from 'lucide-react'
import { useAuth } from '../hooks/auth-context'

export function SessionStatus() {
  const { session, retrySession, endSession } = useAuth()

  if (session.status === 'restoring') {
    return (
      <div className="panel session-status" role="status">
        <LoaderCircle aria-hidden="true" className="motion-safe:animate-spin text-accent" size={20} />
        Restoring your session…
      </div>
    )
  }
  return (
    <div className="panel session-status session-error">
      <div role="alert">
        <h1>Session unavailable</h1>
        <p>We couldn’t verify your session. Retry or clear it to log in again.</p>
      </div>
      <div className="flex flex-wrap gap-3">
        <button type="button" className="button button-primary" onClick={retrySession}>Retry</button>
        <button type="button" className="button button-quiet" onClick={endSession}>Clear session</button>
      </div>
    </div>
  )
}
