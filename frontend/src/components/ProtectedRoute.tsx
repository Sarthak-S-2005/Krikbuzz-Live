import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { SessionStatus } from './SessionStatus'

export function ProtectedRoute() {
  const { session } = useAuth()

  if (session.status === 'anonymous') return <Navigate to="/login" replace />
  if (session.status !== 'authenticated') return <SessionStatus />
  return <Outlet />
}
