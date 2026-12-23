import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import type { ExternalMatch, MatchWindow, ProviderHealth } from '../services/externalCricket'

const start = '2026-12-23T08:00:00Z'
const live: ExternalMatch = {
  id: 'def4399b-59c5-4336-88e7-2b04e529fbf5', provider: 'cricketdata', source: 'external',
  name: 'North vs South', teams: [{ name: 'North', code: 'NTH' }, { name: 'South', code: null }],
  venue: 'North Ground', series_name: 'Winter Cup', format: 'Test', status: 'live', status_text: 'Lunch',
  scheduled_at: start, last_synced_at: start, stale: false, result: null,
  team_scores: ['100/2 (20.3)', null], scores: [{ label: 'North innings 1', runs: 100, wickets: 2, balls: 123 }],
}
const upcoming: ExternalMatch = { ...live, id: 'upcoming', status: 'scheduled', status_text: null, team_scores: null, scores: null,
  teams: [{ name: 'East', code: 'EST' }, { name: 'West', code: 'WST' }] }
const recent: ExternalMatch = { ...live, id: 'recent', status: 'completed', status_text: null, result: 'Valley won by 10 runs',
  teams: [{ name: 'Valley', code: null }, { name: 'Coast', code: null }] }
const health: ProviderHealth = { status: 'ok', last_successful_sync_at: start, stale: false }
const source = '/api/external-cricket'

function startAt(path: string, response: (path: string) => Response) {
  const mock = vi.fn<typeof fetch>().mockImplementation(async url => response(String(url)))
  vi.stubGlobal('fetch', mock)
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
  return mock
}

afterEach(() => vi.unstubAllGlobals())

test('discovers real-world matches by window and applies the shared filters', async () => {
  const user = userEvent.setup()
  const rows = { live: [live], upcoming: [upcoming], recent: [recent] }
  const fetcher = startAt('/', (url) => {
    if (url === `${source}/status`) return Response.json(health)
    if (url.startsWith(`${source}/matches?`)) {
      const params = new URLSearchParams(url.split('?')[1])
      return Response.json(params.get('q') ? [] : rows[params.get('window') as MatchWindow])
    }
    return Response.json([])
  })
  const liveSection = await screen.findByRole('region', { name: 'Live matches' })
  expect(await within(liveSection).findByRole('link')).toHaveAttribute('href', `/real-matches/${live.id}`)
  expect(await within(screen.getByRole('region', { name: 'Upcoming matches' })).findByText('East')).toBeVisible()
  expect(await within(screen.getByRole('region', { name: 'Recent results' })).findByText('Valley won by 10 runs')).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Real-world' }))
  await user.click(screen.getByRole('button', { name: 'Upcoming' }))
  await user.selectOptions(screen.getByLabelText('Match format'), 'Test')
  await user.type(screen.getByRole('searchbox'), 'Winter Cup')
  await user.click(screen.getByRole('button', { name: 'Search' }))
  expect(await screen.findByText('No fixtures match these filters.')).toBeVisible()
  expect(screen.queryByRole('region', { name: 'Live matches' })).toBeNull()
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('window=upcoming') &&
    String(url).includes('q=Winter+Cup') && String(url).includes('format=Test'))).toBe(true)
  expect(fetcher.mock.calls.every(([url]) => String(url).startsWith('/api/'))).toBe(true)
})

test('refreshes visible cached fixtures and shows degraded and stale data', async () => {
  let change = false
  startAt('/?source=external&status=live', url => {
    if (url === `${source}/status`) return Response.json(change ? { ...health, status: 'degraded', stale: true } : health)
    return Response.json(change ? [{ ...live, stale: true }, { ...upcoming, status: 'live' }] : [live])
  })
  await screen.findByText('North')
  change = true
  act(() => document.dispatchEvent(new Event('visibilitychange')))
  expect(await screen.findByText('East')).toBeVisible()
  expect(await screen.findByText('Stale data')).toBeVisible()
  expect(await screen.findByText(/CricketData is temporarily unavailable/)).toBeVisible()
})

test('shows a read-only external scorecard and renders provider strings as text', async () => {
  const hostile = '<img src=x onerror=alert(1)>'
  startAt(`/real-matches/${live.id}`, () => Response.json({ ...live, status_text: hostile }))
  expect(await screen.findByRole('heading', { name: live.name })).toBeVisible()
  expect(screen.getByText(hostile)).toBeVisible()
  expect(screen.queryByRole('img')).toBeNull()
  expect(within(screen.getByRole('table', { name: 'Innings totals' })).getByText('20.3')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Data from CricketData' })).toBeVisible()
  expect(screen.getByText(/ball-by-ball coverage are unavailable/)).toBeVisible()
  expect(screen.queryByRole('link', { name: 'Analytics' })).toBeNull()
})
