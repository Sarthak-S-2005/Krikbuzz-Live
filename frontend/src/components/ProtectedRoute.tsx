import { Link, Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { SessionStatus } from './SessionStatus'

export function ProtectedRoute({ admin = false }: { admin?: boolean }) {
  const { session } = useAuth()

  if (session.status === 'anonymous') return <Navigate to="/login" replace />
  if (session.status !== 'authenticated') return <SessionStatus />
  if (admin && session.user.role !== 'admin') return (
    <section className="panel session-status session-error">
      <h1>Administrator access required</h1>
      <Link className="button button-outline" to="/">Back to match centre</Link>
    </section>
  )
  return <Outlet />
}
