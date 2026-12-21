import { ArrowRight, CircleUserRound } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { PredictionHistory } from './Leaderboard'

export function Account() {
  const { session } = useAuth()
  if (session.status !== 'authenticated') return null
  const { user } = session

  return (
    <div className="account-engagement">
      <section className="panel account-panel" aria-labelledby="account-title">
        <span className="empty-icon"><CircleUserRound size={26} aria-hidden="true" /></span>
        <h1 id="account-title">My account</h1>
        <p role="status">You’re signed in as {user.name}.</p>
        <dl className="account-details">
          <div><dt>Name</dt><dd>{user.name}</dd></div>
          <div><dt>Email address</dt><dd>{user.email}</dd></div>
          <div><dt>Role</dt><dd className="role-tag">{user.role === 'admin' ? 'Admin' : 'Fan'}</dd></div>
        </dl>
        <Link className="button button-primary" to="/">Go to match centre <ArrowRight size={18} aria-hidden="true" /></Link>
      </section>
      <section className="panel cricket-panel">
        <h2>Saved matches</h2>
        <p className="match-meta">Find the fixtures you’ve bookmarked.</p>
        <Link className="button button-outline history-button" to="/account/favorites">View saved matches</Link>
      </section>
      {user.role === 'fan' && <PredictionHistory key={session.token} token={session.token} />}
    </div>
  )
}
