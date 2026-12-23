
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import type { ExternalMatch } from '../services/externalCricket'
import type { Intelligence } from '../services/externalIntelligence'

const id = 'e7eb6adc-ae59-4c52-850e-a89da13ceec9'
const path = `/real-matches/${id}`
const when = '2026-12-23T08:00:00Z'
const match: ExternalMatch = {
  id, name: 'India vs Australia, 2nd Test', provider: 'cricketdata', source: 'external', format: 'Test',
  teams: [{ name: 'India', code: 'IND' }, { name: 'Australia', code: 'AUS' }], venue: 'Sample Oval',
  series_name: 'Australia tour of India', status: 'live', status_text: 'In progress', result: null,
  scheduled_at: when, last_synced_at: when, stale: false, team_scores: ['98/4 (16.3)', null],
  scores: [{ label: 'India innings 1', runs: 98, wickets: 4, balls: 99 }],
}
const info = {
  toss_winner: 'India', toss_decision: 'bat', winner: null, player_of_match: { name: 'Sample Player', id: 'p1' },
  umpires: ['Sample Official'], third_umpire: null, referee: null,
}
const payload: Intelligence = {
  coverage: { status: 'ready', observed_at: when, finalized: false },
  info, innings: [], scorecard: null, squads: [], live: null, rates: [], overs: [], available_overs: [], deliveries: [], has_more: false,
}
const scorecard = {
  id: 'one', label: 'India innings 1', runs: 98, wickets: 4, balls: 99,
  batting: [{ player: { name: 'Sample Batter', id: 'p1' }, dismissal: null, runs: 50, balls: 0, fours: 6, sixes: null, strike_rate: null }],
  bowling: [{ player: { name: 'Sample Bowler', id: 'p2' }, balls: 99, maidens: 0, runs: 49, wickets: 4, economy: null, wides: 1, no_balls: 0 }],
  extras: { total: 1, wides: 1 }, falls: [], did_not_bat: [], partnerships: [],
}
const ball = {
  id: 'ball', innings: 'one', sequence: 1, over: 1, notation: '0.1', legal: true, runs: 4, bat_runs: 4,
  extra: null, wicket: false, boundary: 4 as const, batter: null, bowler: null, commentary: 'Driven for four.',
}

function Location() {
  return <span data-testid="url">{useLocation().search}</span>
}

function start(tab: string, response: (params: URLSearchParams) => Intelligence, fixture = match) {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async input => {
    const url = String(input)
    if (url.includes('intelligence?')) return Response.json(response(new URLSearchParams(url.split('?')[1])))
    if (url.includes(`/matches/${id}`)) return Response.json(fixture)
    return Response.json({ ticker: [], series: {}, teams: {} })
  })
  vi.stubGlobal('fetch', fetcher)
  render(<MemoryRouter initialEntries={[`${path}?tab=${tab}`]}><App /><Location /></MemoryRouter>)
  return fetcher
}

afterEach(() => vi.unstubAllGlobals())

test('opens the live dashboard with a provider target and accessible deep-linked tabs', async () => {
  const user = userEvent.setup()
  const calls = start('summary', () => ({ ...payload, rates: [{
    innings: 'India innings 1', runs: 98, wickets: 4, balls: 99, run_rate: 5.94, target: 120,
    runs_required: 22, balls_remaining: 21, required_rate: 6.29,
  }] }))
  const panel = await screen.findByRole('tabpanel', { name: 'Live' })
  expect(await within(panel).findByText('6.29')).toBeVisible()
  expect(await screen.findByText('Toss · India chose to bat')).toBeVisible()
  const tab = screen.getByRole('tab', { name: 'Live' })
  tab.focus()
  await user.keyboard('{ArrowLeft}')
  expect(screen.getByRole('tab', { name: 'Info' })).toHaveFocus()
  expect(screen.getByTestId('url')).toHaveTextContent('tab=info')
  expect(await screen.findByText('Sample Official')).toBeVisible()
  expect(calls.mock.calls.every(([url]) => String(url).startsWith('/api/'))).toBe(true)
})

test('renders innings batting and bowling and distinguishes squad from confirmed XI', async () => {
  const user = userEvent.setup()
  start('scorecard', params => ({ ...payload, innings: [{ id: 'one', label: 'India innings 1' }, { id: 'two', label: 'Australia innings 2' }],
    scorecard: params.get('innings') === 'two' ? { ...scorecard, label: 'Australia innings 2' } : scorecard,
    squads: [{ team: 'India', players: [
      { id: 'x1', name: 'Confirmed XI', role: null, playing: true, captain: true, keeper: false, substitute: false },
      { id: 'x2', name: 'Listed squad member', role: null, playing: null, captain: null, keeper: null, substitute: null },
    ] }],
  }))
  const batting = await screen.findByRole('table', { name: 'Batting' })
  expect(within(batting).getByText('0')).toBeVisible()
  expect(within(batting).getAllByText('—').length).toBeGreaterThan(0)
  expect(within(screen.getByRole('table', { name: 'Bowling' })).getByText('16.3')).toBeVisible()
  await user.selectOptions(screen.getByLabelText('Innings'), 'two')
  expect(await screen.findByRole('heading', { name: 'Australia innings 2' })).toBeVisible()
  await user.click(screen.getByRole('tab', { name: 'Squads' }))
  expect(await screen.findByRole('heading', { name: 'Confirmed playing XI' })).toBeVisible()
  expect(screen.getByRole('heading', { name: 'Other squad members' })).toBeVisible()
})

test('opens completed overs, graphs, highlights and provider commentary from cached records', async () => {
  const user = userEvent.setup()
  const completed = { ...match, status: 'completed' as const, result: 'India won by 3 runs' }
  start('overs', () => ({ ...payload, coverage: { ...payload.coverage, finalized: true },
    innings: [{ id: 'one', label: 'India innings 1' }], available_overs: [1],
    overs: [{ innings: 'one', number: 1, runs: 4, wickets: 0, cumulative_runs: 4 }], deliveries: [ball],
  }), completed)
  expect(await screen.findByRole('list', { name: 'Recorded deliveries' })).toHaveTextContent('Four')
  await user.click(screen.getByRole('tab', { name: 'Graphs' }))
  expect(await screen.findByRole('table', { name: 'Runs by over' })).toHaveTextContent('Cumulative runs')
  await user.click(screen.getByRole('tab', { name: 'Highlights' }))
  expect(await within(screen.getByRole('tabpanel', { name: 'Highlights' })).findByText('India won by 3 runs')).toBeVisible()
  await user.click(screen.getByRole('tab', { name: 'Commentary' }))
  expect(await screen.findByRole('list', { name: 'Provider commentary' })).toHaveTextContent('Driven for four.')
})

test('shows unsupported advanced data and preserves the basic innings fallback', async () => {
  start('scorecard', () => ({ ...payload, info: null, coverage: { status: 'unsupported', observed_at: null, finalized: false } }))
  expect(await screen.findByText(/Scorecard is unavailable for this match with the current provider access/)).toBeVisible()
  expect(within(screen.getByRole('table', { name: 'Innings totals' })).getByText('16.3')).toBeVisible()
  expect(screen.queryByRole('table', { name: 'Batting' })).toBeNull()
})
