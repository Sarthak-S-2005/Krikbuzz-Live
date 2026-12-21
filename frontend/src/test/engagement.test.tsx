import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { SESSION_KEY } from '../hooks/auth-context'
import type { Match } from '../types/cricket'

const id = 'a54a5ec0-9842-44af-933e-580b499e9e97'
const path = `/matches/${id}`
const deadline = '2080-12-21T10:00:00Z'
const fixture: Match = {
  id, home: { id: 'home', code: 'HH', name: 'Hawks', players: [] },
  away: { id: 'away', code: 'SS', name: 'Strikers', players: [] },
  venue: 'Ground', format: 'Custom', overs_limit: 1, scheduled_at: deadline,
  simulated: true, status: 'scheduled', phase: 'scheduled', innings: [], current_innings: 0,
  last_sequence: 0, toss_winner_id: null, toss_decision: null, winner_id: null, result: null, margin: null,
}

class Socket {
  static sockets: Socket[] = []
  onmessage?: (message: { data: string }) => void
  onclose?: (event: { code: number }) => void
  constructor(readonly url: string) { Socket.sockets.push(this) }
  close(code = 1006) { this.onclose?.({ code }) }
  frame(value: object) { act(() => this.onmessage?.({ data: JSON.stringify(value) })) }
}

const matchSocket = () => Socket.sockets.find(socket => socket.url.includes('/ws/matches/'))!
const chatSockets = () => Socket.sockets.filter(socket => socket.url.includes('/ws/chat/'))
const standing = { rank: 1, name: 'Test Fan', points: 10, settled: 1, correct: 1, incorrect: 0, accuracy: 100 }
const saved = {
  match_id: id, match: 'Hawks vs Strikers', team_id: 'away', team: 'Strikers', winner: 'Strikers',
  deadline, status: 'correct', created_at: deadline, updated_at: deadline, settled_at: deadline, points: 10,
}
function snapshot(match: Match) {
  return { type: 'snapshot', match_id: id, sequence: match.last_sequence, match, recent_events: [] }
}

function startAt(
  route: string, handler: (url: string, input?: RequestInit) => unknown = () => undefined,
  role: 'fan' | 'admin' | null = 'fan',
) {
  if (role) sessionStorage.setItem(SESSION_KEY, `${role}-token`)
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async (target, input) => {
    const url = String(target)
    const custom = handler(url, input)
    if (custom instanceof Response) return custom
    if (custom !== undefined) return Response.json(custom)
    if (url === '/api/auth/me') return Response.json({ id: 'fan', name: 'Test Fan', role, email: 'fan@example.com' })
    if (url.endsWith('/insights')) return Response.json({ commentary: [], summaries: [], mode: 'local' })
    if (url.endsWith('/recommendations')) return Response.json({ items: [], has_more: false })
    if (url.endsWith('/chat/me')) return Response.json({ muted_until: null })
    if (url.endsWith('/chat')) return Response.json({ messages: [], cursor: '0', has_more: false })
    if (url.endsWith('/prediction')) return Response.json({ open: true, deadline, prediction: null })
    if (url.endsWith('/leaderboard/me')) return Response.json(standing)
    if (url.includes('/predictions/history')) return Response.json({ items: [], has_more: false })
    return Response.json(snapshot(fixture))
  })
  vi.stubGlobal('fetch', fetcher)
  render(<MemoryRouter initialEntries={[route]}><App /></MemoryRouter>)
  return fetcher
}

beforeEach(() => { Socket.sockets = []; vi.stubGlobal('WebSocket', Socket) })
afterEach(() => vi.unstubAllGlobals())

test('a fan can save, update and see a selection lock and settle on score updates', async () => {
  const user = userEvent.setup()
  let status = 'pending'
  let team = ''
  const fetcher = startAt(path, (url, init) => {
    if (!url.endsWith('/prediction')) return
    if (init?.method === 'POST') team = JSON.parse(String(init.body)).team_id
    return {
      open: status === 'pending', deadline,
      prediction: team ? {
        ...saved, team_id: team, team: team === 'home' ? 'Hawks' : 'Strikers', status,
        winner: status === 'correct' ? 'Strikers' : null, points: status === 'correct' ? 10 : 0,
        settled_at: status === 'correct' ? deadline : null,
      } : null,
    }
  })
  await user.click(await screen.findByRole('radio', { name: 'Hawks' }))
  await user.click(screen.getByRole('button', { name: 'Save prediction' }))
  await screen.findByText('Prediction saved.')
  await user.click(screen.getByRole('radio', { name: 'Strikers' }))
  await user.click(screen.getByRole('button', { name: 'Update prediction' }))
  await waitFor(() => expect(fetcher.mock.calls.filter(([, input]) => input?.method === 'POST')).toHaveLength(2))
  const socket = matchSocket()
  socket.frame(snapshot(fixture))
  const live = { ...fixture, last_sequence: 1, status: 'live', phase: 'playing' }
  status = 'locked'
  socket.frame({ type: 'state', match_id: id, sequence: 1, event: { sequence: 1, match_id: id, kind: 'state', data: {} }, match: live })
  expect(await screen.findByText('locked')).toBeInTheDocument()
  expect(screen.queryByRole('radio')).toBeNull()
  status = 'correct'
  socket.frame({ type: 'state', match_id: id, sequence: 2, event: { sequence: 2, match_id: id, kind: 'state', data: {} },
    match: { ...fixture, last_sequence: 2, status: 'completed', phase: 'completed' } })
  expect(await screen.findByText('correct')).toBeInTheDocument()
  expect(screen.getByRole('region', { name: 'Match prediction' })).toHaveTextContent('10 points')
})

test('chat sends plain text, reconnects by cursor, deduplicates and applies removals', async () => {
  const user = userEvent.setup()
  const fetcher = startAt(path, (url, input) => url.endsWith('/chat') && input?.method === 'POST' ?
    { id: '3', removed: false } : undefined)
  await screen.findByText('No messages yet.')
  const socket = chatSockets()[0]
  socket.frame({ type: 'ready', sequence: '0' })
  await user.type(await screen.findByRole('textbox', { name: 'Message' }), '<img src=x>')
  expect(screen.getByText('11/500')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Send message' }))
  await screen.findByText('Message sent.')
  const post = fetcher.mock.calls.find(([url, input]) => String(url).endsWith('/chat') && input?.method === 'POST')
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({ body: '<img src=x>', submission_id: expect.any(String) })
  const incoming = { type: 'message', sequence: '3', message: { id: '3', sender: 'Fan', body: '<img src=x>', created_at: deadline } }
  socket.frame(incoming)
  socket.frame(incoming)
  expect(screen.getAllByText('<img src=x>')).toHaveLength(1)
  expect(screen.getByLabelText('Match chat history').querySelector('img')).toBeNull()
  act(() => socket.close())
  expect(screen.getByText('Reconnecting', { exact: true })).toBeInTheDocument()
  await waitFor(() => expect(chatSockets()).toHaveLength(2))
  const resumed = chatSockets()[1]
  expect(resumed.url).toContain('since=3')
  resumed.frame({ type: 'ready', sequence: '3' })
  resumed.frame({ type: 'removed', sequence: '5', message_id: '3' })
  expect(screen.queryByText('<img src=x>')).toBeNull()
})

test('guests have login prompts, and chat errors can be retried', async () => {
  let fail = true
  startAt(path, url => url.endsWith('/chat') && fail
    ? Response.json({ error: { message: 'Chat unavailable' } }, { status: 503 }) : undefined, null)
  const user = userEvent.setup()
  expect(await screen.findByText('Chat unavailable')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Log in to predict' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Log in to join the chat' })).toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: 'Message' })).toBeNull()
  fail = false
  await user.click(screen.getByRole('button', { name: 'Retry chat' }))
  expect(await screen.findByText('No messages yet.')).toBeInTheDocument()
})

test('leaderboard shows rankings, personal points and bounded pages', async () => {
  const user = userEvent.setup()
  startAt('/leaderboard', url => {
    if (url.endsWith('offset=0')) return { items: [standing], has_more: true }
    if (url.endsWith('offset=20')) return { items: [{ ...standing, rank: 21, name: 'Next Fan' }], has_more: false }
  })
  expect(screen.getByText('Loading…')).toBeInTheDocument()
  const rankings = screen.getByRole('region', { name: 'Fan rankings' })
  expect(await within(rankings).findByRole('rowheader', { name: 'Test Fan' })).toBeInTheDocument()
  expect(await screen.findByRole('heading', { name: 'Your standing' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Next' }))
  expect(await within(rankings).findByRole('rowheader', { name: 'Next Fan' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
})

test('account shows personal prediction history and the actual winner', async () => {
  startAt('/account', url => url.includes('/predictions/history') ? { items: [saved], has_more: false } : undefined)
  const history = await screen.findByRole('region', { name: 'My predictions' })
  expect(await within(history).findByRole('link', { name: 'Hawks vs Strikers' })).toHaveAttribute('href', path)
  expect(history).toHaveTextContent('Winner Strikers')
  expect(history).toHaveTextContent('10 points')
})

test('fans cannot access the moderation page', async () => {
  const fetcher = startAt(`/admin${path}/chat`)
  expect(await screen.findByRole('heading', { name: 'Administrator access required' })).toBeInTheDocument()
  expect(fetcher).toHaveBeenCalledTimes(1)
})

test('administrators can moderate a message with a reason and see the audit result', async () => {
  const user = userEvent.setup()
  const fetcher = startAt(`/admin${path}/chat`, url => {
    if (url.endsWith('/actions')) return { items: [], has_more: false }
    if (url.endsWith('/chat')) return { messages: [{
      id: '4', sender_id: 'fan', sender: 'Test Fan', body: 'Review this', created_at: deadline, removed: false, muted_until: null,
    }], has_more: false, cursor: '4' }
    if (url.endsWith('/remove')) return {
      id: '5', action: 'remove', fan_id: null, message_id: '4', admin_id: 'admin', reason: 'Rule violation', created_at: deadline,
    }
  }, 'admin')
  await user.click(await screen.findByRole('button', { name: 'Remove message' }))
  await user.type(screen.getByRole('textbox', { name: 'Moderation reason' }), 'Rule violation')
  await user.click(screen.getByRole('button', { name: 'Confirm remove' }))
  expect(await screen.findByText('Message removed.')).toBeInTheDocument()
  expect(screen.getByText('Removed from public chat')).toBeInTheDocument()
  expect(screen.getByText('Rule violation')).toBeInTheDocument()
  expect(fetcher.mock.calls.find(([url]) => String(url).endsWith('/remove'))?.[1]?.body)
    .toBe(JSON.stringify({ reason: 'Rule violation' }))
})
