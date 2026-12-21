import { ArrowRight, CalendarDays } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import stadium from '../assets/stadium.webp'

export function MatchCentre() {
  const { session } = useAuth()
  const { state } = useLocation()

  return (
    <>
      {state?.signedOut && <p className="notice" role="status">You’re logged out.</p>}
      <section className="match-hero" aria-labelledby="match-title">
        <img src={stadium} alt="" fetchPriority="high" />
        <div className="hero-copy">
          <h1 id="match-title">The Match <span>Centre.</span></h1>
          <p>Your home for live cricket scores and ball-by-ball coverage.</p>
          {session.status === 'anonymous' && (
            <Link className="button button-primary hero-button" to="/signup">
              Create an account <ArrowRight size={18} aria-hidden="true" />
            </Link>
          )}
          {session.status === 'authenticated' && (
            <Link className="button button-primary hero-button" to="/account">
              My account <ArrowRight size={18} aria-hidden="true" />
            </Link>
          )}
        </div>
      </section>
      <section className="matches-section" aria-labelledby="matches-title">
        <div className="section-heading">
          <span className="section-marker" aria-hidden="true" />
          <h2 id="matches-title">Matches</h2>
        </div>
        <div className="panel empty-matches">
          <span className="empty-icon"><CalendarDays size={25} strokeWidth={1.7} aria-hidden="true" /></span>
          <h3>No live matches yet</h3>
          <p>Scores and ball-by-ball updates will appear here once match coverage is available.</p>
        </div>
      </section>
    </>
  )
}
