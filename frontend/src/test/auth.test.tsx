import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { SESSION_KEY } from '../hooks/auth-context'

const fan = {
  id: '08e127d1-3cfb-49a9-b0ad-a4000736ba83',
  email: 'fan@example.com',
  name: 'Cricket Fan',
  role: 'fan',
  created_at: '2026-12-21T00:00:00Z',
}

function startAt(path: string) {
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

function mockFetch() {
  const fetcher = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', (path: string, options?: RequestInit) => {
    if (path.startsWith('/api/predictions/history')) return Promise.resolve(Response.json({ items: [], has_more: false }))
    if (path === '/api/leaderboard/me') return Promise.resolve(Response.json({
      rank: null, name: fan.name, points: 0, settled: 0, correct: 0, incorrect: 0, accuracy: null,
    }))
    return fetcher(path, options)
  })
  return fetcher
}

async function enterCredentials(user: ReturnType<typeof userEvent.setup>, password: string) {
  await user.type(screen.getByLabelText('Email address'), fan.email)
  await user.type(screen.getByLabelText('Password'), password)
}

afterEach(() => vi.unstubAllGlobals())

test('validates signup and focuses the first invalid field', async () => {
  const user = userEvent.setup()
  const fetcher = mockFetch()
  startAt('/signup')
  await user.click(screen.getByRole('button', { name: 'Create account' }))
  expect(screen.getByLabelText('Name')).toHaveFocus()
  expect(screen.getByLabelText('Email address')).toHaveAccessibleDescription('Enter a valid email address.')
  await user.type(screen.getByLabelText('Password'), 'short')
  await user.click(screen.getByRole('button', { name: 'Create account' }))
  expect(screen.getByLabelText('Password')).toHaveAccessibleDescription('Use at least 12 characters.')
  expect(fetcher).not.toHaveBeenCalled()
})

test('signs up, stores the token and opens the account', async () => {
  const user = userEvent.setup()
  const fetcher = mockFetch().mockResolvedValue(Response.json({ token: 'signup-token', user: fan }, { status: 201 }))
  startAt('/signup')
  await user.type(screen.getByLabelText('Name'), fan.name)
  await enterCredentials(user, 'sample test phrase')
  await user.click(screen.getByRole('button', { name: 'Create account' }))
  expect(await screen.findByRole('heading', { name: 'My account' })).toBeInTheDocument()
  expect(screen.getByText(/signed in as Cricket Fan/)).toBeInTheDocument()
  expect(sessionStorage.getItem(SESSION_KEY)).toBe('signup-token')
  expect(fetcher).toHaveBeenCalledWith('/api/auth/signup', expect.objectContaining({
    method: 'POST',
    body: JSON.stringify({ name: fan.name, email: fan.email, password: 'sample test phrase' }),
  }))
})

test('toggles password visibility and handles a rejected pending login', async () => {
  const user = userEvent.setup()
  let finish!: (response: Response) => void
  const fetcher = mockFetch().mockImplementation(() => new Promise((resolve) => { finish = resolve }))
  startAt('/login')
  await enterCredentials(user, 'wrong password')
  await user.click(screen.getByRole('button', { name: 'Show password' }))
  expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'text')
  await user.click(screen.getByRole('button', { name: 'Hide password' }))
  expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password')
  await user.click(screen.getByRole('button', { name: 'Log in' }))
  expect(screen.getByRole('button', { name: 'Logging in…' })).toBeDisabled()
  finish(Response.json({ error: { message: 'Invalid email or password.' } }, { status: 401 }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password.')
  expect(screen.getByRole('button', { name: 'Log in' })).toBeEnabled()
  expect(fetcher).toHaveBeenCalledTimes(1)
  expect(sessionStorage.getItem(SESSION_KEY)).toBeNull()
})

test('maps a backend field error to the corresponding input', async () => {
  const user = userEvent.setup()
  mockFetch().mockResolvedValue(Response.json({
    error: { message: 'Check your information.', fields: { email: 'Enter a valid email address.' } },
  }, { status: 422 }))
  startAt('/login')
  await enterCredentials(user, 'sample test phrase')
  await user.click(screen.getByRole('button', { name: 'Log in' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Check your information.')
  expect(screen.getByLabelText('Email address')).toHaveAccessibleDescription('Enter a valid email address.')
})

test('redirects an unauthenticated visitor to login', async () => {
  const fetcher = mockFetch()
  startAt('/account')
  expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()
  expect(fetcher).not.toHaveBeenCalled()
})

test('restores a stored session with a Bearer token and logs out', async () => {
  const user = userEvent.setup()
  sessionStorage.setItem(SESSION_KEY, 'stored-token')
  const fetcher = mockFetch().mockImplementation(async path => Response.json(String(path).startsWith('/api/matches') ? [] : fan))
  startAt('/account')
  expect(screen.getByRole('status')).toHaveTextContent('Restoring your session')
  expect(await screen.findByRole('heading', { name: 'My account' })).toBeInTheDocument()
  expect(fetcher).toHaveBeenCalledWith('/api/auth/me', expect.objectContaining({
    headers: { Authorization: 'Bearer stored-token' },
  }))
  await user.click(screen.getByRole('button', { name: 'Log out' }))
  expect(await screen.findByRole('heading', { name: 'No live matches yet' })).toBeInTheDocument()
  expect(sessionStorage.getItem(SESSION_KEY)).toBeNull()
})

test('clears a rejected stored token and requires login', async () => {
  sessionStorage.setItem(SESSION_KEY, 'expired-token')
  mockFetch().mockResolvedValue(Response.json({ error: { message: 'Token expired' } }, { status: 401 }))
  startAt('/account')
  expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()
  expect(sessionStorage.getItem(SESSION_KEY)).toBeNull()
})

test('retries restoration after a temporary server outage', async () => {
  const user = userEvent.setup()
  sessionStorage.setItem(SESSION_KEY, 'stored-token')
  const fetcher = mockFetch()
    .mockResolvedValueOnce(Response.json({}, { status: 503 }))
    .mockResolvedValueOnce(Response.json(fan))
  startAt('/account')
  expect(await screen.findByRole('heading', { name: 'Session unavailable' })).toBeInTheDocument()
  expect(sessionStorage.getItem(SESSION_KEY)).toBe('stored-token')
  await user.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByRole('heading', { name: 'My account' })).toBeInTheDocument()
  expect(fetcher).toHaveBeenCalledTimes(2)
})
