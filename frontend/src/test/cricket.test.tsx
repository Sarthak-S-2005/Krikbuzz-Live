import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { SESSION_KEY } from '../hooks/auth-context'
import type { Innings, Match, MatchEvent, MatchMessage, Team } from '../types/cricket'

const id = 'a54a5ec0-9842-44af-933e-580b499e9e97'
const home: Team = { id: 'home', name: 'Harbour Hawks', code: 'HH', players: [{ id: 'h1', name: 'Home Opener' }, { id: 'h2', name: 'Home Anchor' }] }
const away: Team = { id: 'away', name: 'Summit Strikers', code: 'SS', players: [{ id: 'a1', name: 'Away Bowler' }, { id: 'a2', name: 'Away Spinner' }] }
const innings: Innings = {
  number: 1, batting_team_id: 'home', bowling_team_id: 'away', runs: 0, wickets: 0, legal_balls: 0, overs: '0.0',
  run_rate: 0, extras: { wide: 0, no_ball: 0, bye: 0, leg_bye: 0 },
  striker_id: 'h1', non_striker_id: 'h2', bowler_id: 'a1', eligible_bowler_ids: ['a1', 'a2'],
  free_hit: false, completed: false, target: null, required_run_rate: null,
  batting: { h1: { runs: 0, balls: 0, fours: 0, sixes: 0, dismissal: null } }, bowling: {},
}
const scheduled: Match = {
  id, home, away, venue: 'Harbour Ground', format: 'T20', overs_limit: 20, scheduled_at: '2026-12-21T10:00:00Z',
  simulated: true, status: 'scheduled', phase: 'scheduled', innings: [], current_innings: 0, last_sequence: 0,
  toss_winner_id: null, toss_decision: null, winner_id: null, result: null, margin: null,
}
const active: Match = {
  ...scheduled, status: 'live', phase: 'playing', innings: [innings], current_innings: 1, last_sequence: 1,
  toss_winner_id: 'home', toss_decision: 'bat',
}

function delivery(sequence: number, runs: number, total: number): MatchEvent {
  return {
    kind: 'delivery', match_id: id, sequence, innings_number: 1, striker_id: 'h1', bowler_id: 'a1', over_number: 1,
    ball_number: sequence - 1, bat_runs: runs, extra_type: null, extra_runs: 0, dismissal: null, dismissed_id: null,
    legal: true, data: { runs: total, wickets: 0 }, created_at: scheduled.scheduled_at,
  }
}

function updated(sequence: number, runs: number): Match {
  return { ...active, last_sequence: sequence, innings: [{
    ...innings, runs, legal_balls: sequence - 1, overs: `0.${sequence - 1}`,
    batting: { h1: { runs, balls: sequence - 1, fours: 1, sixes: 0, dismissal: null } },
  }] }
}

class FakeSocket {
  static instances: FakeSocket[] = []
  onmessage?: (event: { data: string }) => void
  onerror?: () => void
  onclose?: () => void
  constructor(readonly url: string) { FakeSocket.instances.push(this) }
  close() { this.onclose?.() }
  emit(message: MatchMessage) { act(() => this.onmessage?.({ data: JSON.stringify(message) })) }
}

function handshake(socket: FakeSocket, match: Match, recent_events: MatchEvent[] = []) {
  socket.emit({ type: 'snapshot', sequence: match.last_sequence, match_id: id, match, recent_events })
}

function frame(socket: FakeSocket, event: MatchEvent, match?: Match, replay = false) {
  socket.emit({ type: 'delivery', sequence: event.sequence, match_id: id, event, match, replay })
}

function startAt(path: string) {
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

function fetchMock(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async (url, init) => {
    if (String(url) === '/api/external-cricket/status') return Response.json({ status: 'disabled' })
    if (String(url).endsWith('/insights')) return Response.json({ commentary: [], summaries: [], mode: 'local' })
    if (String(url).endsWith('/chat')) return Response.json({ messages: [], cursor: '0', has_more: false })
    return handler(String(url), init)
  })
  vi.stubGlobal('fetch', fetcher)
  return fetcher
}

function userResponse(role: 'fan' | 'admin') {
  return Response.json({ id: 'user', name: 'Sample User', email: 'person@example.com', role, created_at: scheduled.scheduled_at })
}

beforeEach(() => {
  FakeSocket.instances = []
  vi.stubGlobal('WebSocket', FakeSocket)
})

afterEach(() => vi.unstubAllGlobals())

test('lists database matches, filters by status and links to details', async () => {
  const user = userEvent.setup()
  const fetcher = fetchMock(url => Response.json(url.includes('status=scheduled')
    ? [scheduled] : [scheduled, { ...updated(2, 4), id: 'second' }]))
  startAt('/')
  expect(screen.getByRole('status')).toHaveTextContent('Loading matches')
  const card = await screen.findByRole('link', { name: /Live.*Harbour Hawks/ })
  expect(card).toHaveAttribute('href', '/matches/second')
  expect(card).toHaveTextContent('4/0 (0.1)')
  await user.click(screen.getByRole('button', { name: 'Upcoming' }))
  expect(screen.queryByRole('link', { name: /Live Simulated T20/ })).toBeNull()
  expect(await screen.findByRole('link', { name: /Upcoming.*Harbour Hawks/ })).toHaveAttribute('href', `/matches/${id}`)
  expect(fetcher.mock.calls.at(-1)?.[0]).toContain('status=scheduled')
})

test('shows the list error, then the empty state after retry', async () => {
  const user = userEvent.setup()
  let calls = 0
  fetchMock(() => calls++ === 0 ? Response.json({ error: { message: 'Match data unavailable' } }, { status: 503 }) : Response.json([]))
  startAt('/')
  expect(await screen.findByRole('alert')).toHaveTextContent('Match data unavailable')
  await user.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByRole('heading', { name: 'No fixtures yet' })).toBeInTheDocument()
})

test('renders REST scorecard, applies ordered live updates and ignores duplicates', async () => {
  fetchMock(() => Response.json({ match: active, recent_events: [] }))
  startAt(`/matches/${id}`)
  expect(screen.getByRole('status')).toHaveTextContent('Loading match')
  expect(await screen.findByRole('heading', { name: 'Harbour Hawks vs Summit Strikers' })).toBeInTheDocument()
  expect(screen.getByText('Home Opener', { exact: false, selector: 'dd' })).toBeInTheDocument()
  expect(screen.getByRole('table', { name: 'Batting' })).toBeInTheDocument()
  expect(FakeSocket.instances[0].url).toContain('since=1')
  handshake(FakeSocket.instances[0], active)
  expect(screen.getByText('Live updates connected')).toBeInTheDocument()
  const four = { ...delivery(2, 4, 4), dismissal: 'run_out' as const, dismissed_id: 'h1' }
  frame(FakeSocket.instances[0], four, updated(2, 4))
  frame(FakeSocket.instances[0], four, updated(2, 88))
  expect(screen.getAllByText('4/0').length).toBeGreaterThan(0)
  expect(within(screen.getByRole('list', { name: 'Ball-by-ball timeline' })).getAllByRole('listitem')).toHaveLength(1)
  expect(screen.queryByText('88/0')).toBeNull()
  expect(within(screen.getByRole('log', { name: 'Recent match alerts' })).getAllByText(/Wicket/)).toHaveLength(1)
})

test('reconnects from the last applied cursor after a gap and catches up in sequence', async () => {
  fetchMock(() => Response.json({ match: updated(2, 4), recent_events: [delivery(2, 4, 4)] }))
  startAt(`/matches/${id}`)
  expect(await screen.findByRole('heading', { name: 'Ball by ball' })).toBeInTheDocument()
  const socket = FakeSocket.instances[0]
  handshake(socket, updated(2, 4))
  frame(socket, delivery(4, 2, 7), updated(4, 7))
  expect(screen.getByText('Reconnecting', { exact: false })).toBeInTheDocument()
  await waitFor(() => expect(FakeSocket.instances.filter(socket => socket.url.includes('/ws/matches/'))).toHaveLength(2))
  const reconnect = FakeSocket.instances.filter(socket => socket.url.includes('/ws/matches/'))[1]
  expect(reconnect.url).toContain('since=2')
  handshake(reconnect, updated(4, 7))
  expect(screen.queryByText('7/0')).toBeNull()
  frame(reconnect, delivery(3, 1, 5), undefined, true)
  frame(reconnect, delivery(4, 2, 7), updated(4, 7), true)
  expect(screen.getByText('Live updates connected')).toBeInTheDocument()
  expect(screen.getAllByText('7/0').length).toBeGreaterThan(0)
  const items = within(screen.getByRole('list', { name: 'Ball-by-ball timeline' })).getAllByRole('listitem')
  expect(items.map(row => row.getAttribute('data-sequence'))).toEqual(['4', '3', '2'])
})

test('shows missing match errors with a route back to the match centre', async () => {
  fetchMock(() => Response.json({ error: { message: 'Match not found.' } }, { status: 404 }))
  startAt(`/matches/${id}`)
  expect(await screen.findByRole('alert')).toHaveTextContent('Match not found.')
  expect(screen.getAllByRole('link', { name: 'Match centre' })[0]).toHaveAttribute('href', '/')
  expect(FakeSocket.instances).toHaveLength(0)
})

test('fans cannot access admin routes or see admin navigation', async () => {
  sessionStorage.setItem(SESSION_KEY, 'fan-token')
  const fetcher = fetchMock(() => userResponse('fan'))
  startAt('/admin')
  expect(await screen.findByRole('heading', { name: 'Administrator access required' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Manage matches' })).toBeNull()
  expect(fetcher).toHaveBeenCalledTimes(1)
})

test('admin match creation uses eligible teams and opens its score controls', async () => {
  sessionStorage.setItem(SESSION_KEY, 'admin-token')
  const user = userEvent.setup()
  const fetcher = fetchMock(url => {
    if (url === '/api/auth/me') return userResponse('admin')
    if (url === '/api/admin/teams') return Response.json([home, away])
    if (url === '/api/admin/matches') return Response.json(scheduled, { status: 201 })
    if (url === `/api/matches/${id}`) return Response.json({ match: scheduled, recent_events: [] })
    return Response.json([])
  })
  startAt('/admin')
  const selectHome = await screen.findByLabelText('Home team')
  await waitFor(() => expect(selectHome).toBeEnabled())
  await user.selectOptions(selectHome, 'home')
  expect(within(screen.getByLabelText('Away team')).getByRole('option', { name: 'Harbour Hawks' })).toBeDisabled()
  await user.selectOptions(screen.getByLabelText('Away team'), 'away')
  await user.type(screen.getByLabelText('Venue'), 'Harbour Ground')
  await user.type(screen.getByLabelText('Scheduled start (local time)'), '2026-12-21T15:30')
  await user.click(screen.getByLabelText('Simulated match'))
  await user.click(screen.getByRole('button', { name: 'Create match' }))
  expect(await screen.findByRole('heading', { name: 'Start match' })).toBeInTheDocument()
  const request = fetcher.mock.calls.find(([path]) => path === '/api/admin/matches')?.[1]
  expect(request?.headers).toMatchObject({ Authorization: 'Bearer admin-token' })
  expect(JSON.parse(String(request?.body))).toMatchObject({ home_team_id: 'home', away_team_id: 'away', simulated: true })
})

test('admin submits wicket and extras through the scoring endpoint', async () => {
  sessionStorage.setItem(SESSION_KEY, 'admin-token')
  const user = userEvent.setup()
  const fetcher = fetchMock(url => {
    if (url === '/api/auth/me') return userResponse('admin')
    if (url.endsWith('/simulator')) return Response.json({ status: 'stopped', interval: null, error: null })
    if (url.endsWith('/deliveries')) return Response.json(delivery(2, 0, 1))
    return Response.json({ match: active, recent_events: [] })
  })
  startAt(`/admin/matches/${id}`)
  expect(await screen.findByRole('heading', { name: 'Score a delivery' })).toBeInTheDocument()
  handshake(FakeSocket.instances[0], active)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Record delivery' })).toBeEnabled())
  await user.selectOptions(screen.getByLabelText('Extras'), 'wide')
  expect(screen.queryByRole('option', { name: 'bowled' })).toBeNull()
  await user.selectOptions(screen.getByLabelText('Wicket'), 'stumped')
  await user.click(screen.getByRole('button', { name: 'Record delivery' }))
  expect(await screen.findByText('Delivery recorded.')).toBeInTheDocument()
  const request = fetcher.mock.calls.find(([path]) => String(path).endsWith('/deliveries'))?.[1]
  expect(JSON.parse(String(request?.body))).toMatchObject({
    expected_sequence: 1, bowler_id: 'a1', dismissal: 'stumped', extra_type: 'wide', extra_runs: 1, bat_runs: 0,
  })
})

test('admin starts, pauses, resumes and stops the simulator', async () => {
  sessionStorage.setItem(SESSION_KEY, 'admin-token')
  const user = userEvent.setup()
  const actionLog: string[] = []
  fetchMock((url, init) => {
    if (url === '/api/auth/me') return userResponse('admin')
    if (url.endsWith('/simulator')) {
      const action = init?.body ? JSON.parse(String(init.body)).action as string : 'read'
      if (action !== 'read') actionLog.push(action)
      return Response.json({ status: action === 'pause' ? 'paused' :
        ['start', 'resume'].includes(action) ? 'running' : 'stopped', interval: 1.25, error: null })
    }
    return Response.json({ match: active, recent_events: [] })
  })
  startAt(`/admin/matches/${id}`)
  expect(await screen.findByRole('heading', { name: 'Simulator' })).toBeInTheDocument()
  handshake(FakeSocket.instances[0], active)
  await user.click(await screen.findByRole('button', { name: 'Start simulator' }))
  await user.click(await screen.findByRole('button', { name: 'Pause' }))
  await user.click(await screen.findByRole('button', { name: 'Resume' }))
  await user.click(await screen.findByRole('button', { name: 'Stop' }))
  expect(await screen.findByText('Simulator stopped')).toBeInTheDocument()
  expect(actionLog).toEqual(['start', 'pause', 'resume', 'stop'])
})
