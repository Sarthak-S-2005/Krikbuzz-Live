import { createContext, useContext } from 'react'
import type { AuthResponse, User } from '../types/auth'

export type Session =
  | { status: 'anonymous' }
  | { status: 'restoring' | 'unavailable'; token: string }
  | { status: 'authenticated'; token: string; user: User }

type AuthContextValue = {
  session: Session
  startSession: (response: AuthResponse) => void
  endSession: () => void
  retrySession: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)
export const SESSION_KEY = 'krikbuzz.access_token'

export function useAuth() {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('AuthProvider is required.')
  return auth
}
