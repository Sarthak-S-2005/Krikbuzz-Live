import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { SESSION_KEY } from '../hooks/auth-context'
import type { Match, MatchEvent } from '../types/cricket'

const id = 'a54a5ec0-9842-44af-933e-580b499e9e97'
const path = `/matches/${id}`
const now = '2026-12-21T10:00:00Z'
const match: Match = {
  id, home: { id: 'h', code: 'HH', name: 'Hawks', players: [{ id: 'batter', name: 'Opener' }] },
  away: { id: 'a', code: 'SS', name: 'Strikers', players: [{ id: 'bowler', name: 'Spinner' }] },
  venue: 'Test Ground', format: 'Custom', overs_limit: 1, scheduled_at: now,
  simulated: true, status: 'live', phase: 'playing', innings: [], current_innings: 1,
  last_sequence: 2, toss_winner_id: 'h', toss_decision: 'bat', winner_id: null, result: null, margin: null,
}
const delivery: MatchEvent = {
  match_id: id, sequence: 2, kind: 'delivery', innings_number: 1, striker_id: 'batter', bowler_id: 'bowler',
  over_number: 1, ball_number: 1, bat_runs: 4, extra_type: null, extra_runs: 0, dismissal: null,
  dismissed_id: null, legal: true, data: { runs: 4, wickets: 0 }, created_at: now,
}
const packet = { type: 'insights', commentary: [{ sequence: 2, source: 'local', text: 'Opener hits four. The score is 4/0.' }],
  summaries: [{ key: 'innings-1', source: 'local', text: 'Hawks finished on 4/1.' }], mode: 'degraded' }

class Socket {
  static opened: Socket[] = []
  onmessage?: (message: { data: string }) => void
  onclose?: (event: { code: number }) => void
  constructor(readonly url: string) { Socket.opened.push(this) }
  close() { this.onclose?.({ code: 1006 }) }
  send(frame: object) { act(() => this.onmessage?.({ data: JSON.stringify(frame) })) }
}

function renderAt(route: string) {
  return render(<MemoryRouter initialEntries={[route]}><App /></MemoryRouter>)
}

function mock(handler: (url: string, init?: RequestInit) => unknown = () => undefined, role: 'fan' | 'admin' | null = 'fan') {
  if (role) sessionStorage.setItem(SESSION_KEY, 'fixture-token')
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async (url, init) => {
    const path = String(url)
    const value = await handler(path, init)
    if (value instanceof Response) return value
    if (value !== undefined) return Response.json(value)
    if (path.endsWith('/auth/me')) return Response.json({ id: 'user', role, name: 'Fan' })
    if (path.endsWith('/insights')) return Response.json({ commentary: [], summaries: [], mode: 'local' })
    if (path.endsWith('/prediction')) return Response.json({ prediction: null, deadline: now, open: false })
    if (path.endsWith('/chat')) return Response.json({ messages: [], has_more: false, cursor: '0' })
    if (path.endsWith('/chat/me')) return Response.json({ muted_until: null })
    if (path.endsWith('/actions')) return Response.json({ items: [], has_more: false })
    return Response.json({ match, recent_events: [delivery] })
  })
  vi.stubGlobal('fetch', fetcher)
  return fetcher
}

beforeEach(() => { Socket.opened = []; vi.stubGlobal('WebSocket', Socket) })
afterEach(() => vi.unstubAllGlobals())

test('insights update the timeline in place and reconcile on reconnect and refresh', async () => {
  let persisted = false
  mock(url => url.endsWith('/insights') && persisted ? packet : undefined, null)
  const first = renderAt(path)
  const timeline = await screen.findByRole('list', { name: 'Ball-by-ball timeline' })
  expect(within(timeline).getByText('Spinner to Opener')).toBeInTheDocument()
  const sockets = () => Socket.opened.filter(socket => socket.url.includes('/ws/insights/'))
  await waitFor(() => expect(sockets()).toHaveLength(1))
  sockets()[0].send(packet)
  sockets()[0].send(packet)
  expect(within(timeline).getAllByText('Opener hits four. The score is 4/0.', { exact: false })).toHaveLength(1)
  expect(screen.getByRole('heading', { name: 'Innings 1 summary' })).toBeInTheDocument()
  expect(screen.getByText(/Local fallback.*provider unavailable/)).toBeInTheDocument()
  act(() => sockets()[0].close())
  expect(screen.getByText('Live analysis is reconnecting.')).toBeInTheDocument()
  await waitFor(() => expect(sockets()).toHaveLength(2))
  sockets()[1].send(packet)
  expect(screen.queryByText('Live analysis is reconnecting.')).toBeNull()
  persisted = true
  first.unmount()
  renderAt(path)
  expect(await screen.findByText('Hawks finished on 4/1.')).toBeInTheDocument()
})

test('fans can submit a suggested question, see pending and retry with a local answer', async () => {
  let resolve!: (value: Response) => void
  let attempts = 0
  const fetcher = mock(url => {
    if (!url.endsWith('/ask/details')) return
    attempts++
    if (attempts === 1) return new Promise<Response>(finish => { resolve = finish })
    return { answer: 'Hawks have 4/0 from 0.1 overs. <b>Plain text.</b>', sequence: 2, source: 'local', simulated: true, topic: 'innings' }
  })
  const user = userEvent.setup()
  renderAt(path)
  await user.click(await screen.findByRole('button', { name: 'Summarize the current innings' }))
  expect(screen.getByRole('textbox', { name: 'Question about this match' })).toHaveValue('Summarize the current innings')
  await user.click(screen.getByRole('button', { name: 'Ask question' }))
  expect(screen.getByRole('button', { name: 'Checking the match…' })).toBeDisabled()
  resolve(Response.json({ error: { message: 'Try again shortly.' } }, { status: 503 }))
  expect(await screen.findByText('Try again shortly.')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Retry question' }))
  const answer = await screen.findByText(/Hawks have 4\/0 from 0.1 overs/)
  expect(answer.querySelector('b')).toBeNull()
  expect(screen.getByText(/Local analysis.*Simulated fixture/)).toBeInTheDocument()
  expect(fetcher.mock.calls.find(([url]) => String(url).endsWith('/ask/details'))?.[1])
    .toMatchObject({ headers: { Authorization: 'Bearer fixture-token' } })
})

test('guests can read commentary but must log in to ask', async () => {
  mock(url => url.endsWith('/insights') ? packet : undefined, null)
  renderAt(path)
  expect(await screen.findByText('Hawks finished on 4/1.')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Log in to ask a question' })).toHaveAttribute('href', '/login')
  expect(screen.queryByRole('textbox', { name: 'Question about this match' })).toBeNull()
})

test('an administrator can review a recommendation and remove through the existing moderation action', async () => {
  const fetcher = mock(url => {
    if (url.endsWith('/recommendations')) return { items: [{
      id: '5', message_id: '2', sender: 'Fan', body: 'Fixture flagged for review', labels: ['threat'], source: 'local',
      policy: '1', finished_at: now, reviewed_at: null, reviewer_id: null, removed: false,
    }], has_more: false }
    if (url.endsWith('/review')) return { reviewer_id: 'admin', reviewed_at: now }
    if (url.endsWith('/remove')) return { id: '8', admin_id: 'admin', message_id: '2', action: 'remove',
      created_at: now, reason: 'Fixture reason' }
  }, 'admin')
  const user = userEvent.setup()
  renderAt(`/admin${path}/chat`)
  expect(await screen.findByText('Threat · Local analysis')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Mark reviewed' }))
  expect(await screen.findByText('Recommendation marked reviewed.')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Remove flagged message' }))
  await user.type(screen.getByRole('textbox', { name: 'Reason for removing this message' }), 'Fixture reason')
  await user.click(screen.getByRole('button', { name: 'Confirm flagged message removal' }))
  expect(await screen.findByText('Flagged message removed.')).toBeInTheDocument()
  expect(fetcher.mock.calls.find(([url]) => String(url).endsWith('/messages/2/remove'))?.[1]?.body)
    .toBe(JSON.stringify({ reason: 'Fixture reason' }))
})

test('demo rollover isolates late activity, rankings and prediction submissions by fixture', async () => {
  const secondId = 'edfe6278-4f1f-4f13-a990-e5ea9d094213'
  const other = { ...match, id: secondId, overs_limit: 5, venue: 'Next cycle ground' }
  let head = { current_match_id: id, seq: 50 }
  let resolveOld!: (result: Response) => void
  const late = new Promise<Response>(resolve => { resolveOld = resolve })
  const fetcher = mock((url, init) => {
    if (url === '/api/matches/demo') return head
    if (url === '/api/matches/' + id) return { match, recent_events: [delivery] }
    if (url === '/api/matches/' + secondId) return { match: other, recent_events: [{ ...delivery, match_id: secondId }] }
    if (url === '/api/matches/' + id + '/leaderboard') return late
    if (url === '/api/matches/' + secondId + '/leaderboard') return { leaderboard: [] }
    if (url.endsWith('/predictions') && init?.method === 'POST') return { points: null }
  })
  const user = userEvent.setup()
  renderAt('/matches/demo')
  expect(await screen.findByText(/Simulated demo.*1 overs/)).toBeInTheDocument()
  await waitFor(() => expect(Socket.opened.some(socket => socket.url.includes('/insights/' + id))).toBe(true))
  const old = [...Socket.opened]
  head = { current_match_id: secondId, seq: 55 }
  act(() => document.dispatchEvent(new Event('visibilitychange')))
  expect(await screen.findByText(/Simulated demo.*5 overs/)).toBeInTheDocument()
  expect(screen.getByText(/New simulated match started/)).toBeInTheDocument()
  head = { current_match_id: id, seq: 51 }
  await act(async () => {
    document.dispatchEvent(new Event('visibilitychange'))
    resolveOld(Response.json({ leaderboard: [{ user_id: 'old', name: 'Old leader', rank: 1, points: 99 }] }))
  })
  for (const socket of old) {
    if (socket.url.includes('/ws/insights/')) socket.send(packet)
    if (socket.url.includes('/ws/matches/')) socket.send({
      type: 'snapshot', match_id: id, sequence: 2, match, recent_events: [delivery],
    })
  }
  expect(await screen.findByText('No settled predictions yet.')).toBeInTheDocument()
  expect(screen.queryByText('Old leader')).toBeNull()
  expect(screen.queryByText(packet.commentary[0].text, { exact: false })).toBeNull()
  expect(screen.getByRole('spinbutton', { name: 'Over' })).toHaveAttribute('max', '5')
  await user.click(screen.getByRole('button', { name: 'Save over prediction' }))
  expect(await screen.findByText('Prediction saved.')).toBeInTheDocument()
  expect(fetcher.mock.calls.some(([url]) => String(url) === '/api/matches/' + secondId + '/predictions')).toBe(true)
})
