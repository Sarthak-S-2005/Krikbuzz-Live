import { ArrowLeft, ArrowRight, Eye, EyeOff, LoaderCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { SubmitEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { SessionStatus } from '../components/SessionStatus'
import { useAuth } from '../hooks/auth-context'
import { ApiError, authApi } from '../services/api'
import type { FieldErrors, SignupInput } from '../types/auth'
import stadium from '../assets/stadium.webp'

const PASSWORD_MIN = 12
const PASSWORD_MAX = 128
const NAME_MAX = 100

export function AuthPage({ mode }: { mode: 'login' | 'signup' }) {
  const isSignup = mode === 'signup'
  const { state } = useLocation()
  const from = typeof state?.from === 'string' && /^\/matches\/[0-9a-f-]{36}$/i.test(state.from)
    ? state.from : '/account'
  const { session, startSession } = useAuth()
  const [values, setValues] = useState<SignupInput>({ email: '', name: '', password: '' })
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const activeRequest = useRef<AbortController>(null)

  useEffect(() => () => activeRequest.current?.abort(), [])

  if (session.status === 'authenticated') return <Navigate to={from} replace />
  if (session.status !== 'anonymous') return <SessionStatus />

  function update(field: keyof SignupInput, value: string) {
    setValues((current) => ({ ...current, [field]: value }))
    setFieldErrors((current) => ({ ...current, [field]: undefined }))
    setError('')
  }

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (activeRequest.current) return
    const form = event.currentTarget
    const name = values.name.trim()
    const email = values.email.trim()
    const password = values.password
    const errors: FieldErrors = {}
    const passwordLength = Array.from(password).length

    if (isSignup && (!name || Array.from(name).length > NAME_MAX)) errors.name = 'Enter a name between 1 and 100 characters.'
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) errors.email = 'Enter a valid email address.'
    if (!passwordLength) errors.password = 'Enter your password.'
    else if (isSignup && passwordLength < PASSWORD_MIN) errors.password = 'Use at least 12 characters.'
    else if (passwordLength > PASSWORD_MAX) errors.password = 'Use 128 characters or fewer.'

    setFieldErrors(errors)
    setError('')
    const firstError = Object.keys(errors)[0]
    if (firstError) {
      const input = form.elements.namedItem(firstError)
      if (input instanceof HTMLElement) input.focus()
      return
    }

    const controller = new AbortController()
    activeRequest.current = controller
    setPending(true)
    try {
      const result = isSignup
        ? await authApi.signup({ name, email, password }, controller.signal)
        : await authApi.login({ email, password }, controller.signal)
      if (controller.signal.aborted) return
      startSession(result)
    } catch (cause) {
      if (controller.signal.aborted) return
      if (cause instanceof ApiError) {
        setError(cause.message)
        setFieldErrors(cause.fields)
      } else {
        setError('We couldn’t reach the server. Try again.')
      }
    } finally {
      if (!controller.signal.aborted) {
        activeRequest.current = null
        setPending(false)
      }
    }
  }

  const heading = isSignup ? 'Create your account' : 'Log in'

  return (
    <section className="auth-layout" aria-labelledby="auth-title">
      <div className="auth-art" aria-hidden="true">
        <img src={stadium} alt="" />
      </div>
      <div className="panel auth-panel">
        <Link className="back-link" to="/"><ArrowLeft size={15} aria-hidden="true" /> Match centre</Link>
        <h1 id="auth-title">{heading}</h1>
        <p className="auth-switch">
          {isSignup ? 'Already have an account? ' : 'New to Krikbuzz Live? '}
          <Link to={isSignup ? '/login' : '/signup'} state={state}>{isSignup ? 'Log in' : 'Sign up'}</Link>
        </p>
        <form noValidate onSubmit={submit} aria-busy={pending} aria-labelledby="auth-title">
          <fieldset disabled={pending}>
            {isSignup && (
              <div className="form-field">
                <label htmlFor="name">Name</label>
                <input
                  id="name" name="name" autoComplete="name" required
                  value={values.name} onChange={(event) => update('name', event.target.value)}
                  aria-invalid={Boolean(fieldErrors.name)} aria-describedby={fieldErrors.name ? 'name-error' : undefined}
                />
                {fieldErrors.name && <p className="field-error" id="name-error">{fieldErrors.name}</p>}
              </div>
            )}
            <div className="form-field">
              <label htmlFor="email">Email address</label>
              <input
                id="email" name="email" type="email" inputMode="email" autoComplete="email" required
                spellCheck={false} autoCapitalize="none"
                value={values.email} onChange={(event) => update('email', event.target.value)}
                aria-invalid={Boolean(fieldErrors.email)} aria-describedby={fieldErrors.email ? 'email-error' : undefined}
              />
              {fieldErrors.email && <p className="field-error" id="email-error">{fieldErrors.email}</p>}
            </div>
            <div className="form-field">
              <label htmlFor="password">Password</label>
              <div className="password-field">
                <input
                  id="password" name="password" type={showPassword ? 'text' : 'password'} required
                  autoComplete={isSignup ? 'new-password' : 'current-password'}
                  value={values.password} onChange={(event) => update('password', event.target.value)}
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby={fieldErrors.password ? 'password-error' : isSignup ? 'password-hint' : undefined}
                />
                <button
                  className="password-toggle" type="button" onClick={() => setShowPassword(!showPassword)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <EyeOff size={19} aria-hidden="true" /> : <Eye size={19} aria-hidden="true" />}
                </button>
              </div>
              {fieldErrors.password
                ? <p className="field-error" id="password-error">{fieldErrors.password}</p>
                : isSignup && <p className="field-hint" id="password-hint">Use 12 to 128 characters.</p>}
            </div>
            {error && <p className="form-error" role="alert">{error}</p>}
            <button type="submit" className="button button-primary auth-submit" disabled={pending}>
              {pending
                ? <><LoaderCircle className="motion-safe:animate-spin" size={18} aria-hidden="true" /> {isSignup ? 'Creating account…' : 'Logging in…'}</>
                : <>{isSignup ? 'Create account' : 'Log in'} <ArrowRight size={18} aria-hidden="true" /></>}
            </button>
          </fieldset>
        </form>
        {pending && <p className="sr-only" role="status">{isSignup ? 'Creating your account' : 'Logging in'}</p>}
      </div>
    </section>
  )
}
