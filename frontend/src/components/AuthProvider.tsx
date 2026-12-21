import { useEffect, useState } from 'react'
import type { PropsWithChildren } from 'react'
import { AuthContext, SESSION_KEY } from '../hooks/auth-context'
import type { Session } from '../hooks/auth-context'
import { ApiError, authApi } from '../services/api'
import type { AuthResponse } from '../types/auth'

function readSession(): Session {
  try {
    const token = sessionStorage.getItem(SESSION_KEY)
    if (token) return { status: 'restoring', token }
  } catch {
    // Storage can be disabled. The in-memory session still works.
  }
  return { status: 'anonymous' }
}

function storeToken(token?: string) {
  try {
    if (token) sessionStorage.setItem(SESSION_KEY, token)
    else sessionStorage.removeItem(SESSION_KEY)
  } catch {
    // Storage can be disabled. The in-memory session still works.
  }
}

export function AuthProvider({ children }: PropsWithChildren) {
  const [session, setSession] = useState<Session>(readSession)

  useEffect(() => {
    if (session.status !== 'restoring') return
    const { token } = session
    const controller = new AbortController()

    void authApi.me(token, controller.signal).then((user) => {
      if (!controller.signal.aborted) setSession({ status: 'authenticated', token, user })
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof ApiError && error.status === 401) {
        storeToken()
        setSession({ status: 'anonymous' })
      } else {
        setSession({ status: 'unavailable', token })
      }
    })

    return () => controller.abort()
  }, [session])

  function startSession({ user, token }: AuthResponse) {
    storeToken(token)
    setSession({ status: 'authenticated', user, token })
  }

  function endSession() {
    storeToken()
    setSession({ status: 'anonymous' })
  }

  function retrySession() {
    setSession((current) => current.status === 'unavailable'
      ? { status: 'restoring', token: current.token }
      : current)
  }

  return (
    <AuthContext.Provider value={{ session, startSession, endSession, retrySession }}>
      {children}
    </AuthContext.Provider>
  )
}
