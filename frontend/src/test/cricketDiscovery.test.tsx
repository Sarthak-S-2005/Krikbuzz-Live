
import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import type { DiscoveryMatch, SeriesDetail, TeamDetail } from '../services/cricketDiscovery'

const seriesId = '7145dc17-e458-4d5f-937b-af21a81139ad'
const teamId = '4a699dcd-1ae0-4db7-b590-35d483a29e61'
const otherTeam = '49f7af98-d291-47a2-99c7-fba651482bd2'
const matchId = 'def4399b-59c5-4336-88e7-2b04e529fbf5'
const time = '2026-12-23T08:00:00Z'
const health = { status: 'ok', stale: false, last_successful_sync_at: time }
const meta = { health, truncated: false }
const team: TeamDetail = {
  id: teamId, name: 'India Women', code: 'IND-W', category: 'women', india: true, country: 'India',
  provider: 'cricketdata', formats: ['T20I'], fixture_count: 1, last_synced_at: time, series: [],
}
const series: SeriesDetail = {
  id: seriesId, name: 'South Africa Women tour of India 2026', category: 'women', country: null, code: null, india: true,
  provider: 'cricketdata', states: ['current'], season: '2026', starts_at: time, ends_at: time, last_synced_at: time,
  countries: ['India', 'South Africa'], fixture_count: 1, teams: [team], venues: ['Discovery Oval'],
}
const match: DiscoveryMatch = {
  id: matchId, name: 'India Women vs South Africa Women', provider: 'cricketdata',
  teams: [{ name: 'India Women', code: 'IND-W' }, { name: 'South Africa Women', code: 'SA-W' }],
  team_ids: [teamId, otherTeam], series_id: seriesId, series_name: series.name, format: 'T20I', category: 'women',
  level: 'international', india: true, countries: series.countries, venue: 'Discovery Oval', phase: 'innings_break',
  status: 'live', status_text: 'Innings break', fixture_label: '2nd T20I', result: null, scheduled_at: time,
  result_at: null, last_synced_at: time, stale: false, team_scores: ['145/5', null],
}

const prefix = '/api/external-cricket/discovery'
function start(path: string, fixtureResponse = [match]) {
  const mock = vi.fn<typeof fetch>().mockImplementation(async url => {
    const req = String(url)
    if (req === `${prefix}/navigation`) return Response.json({ ...meta, ticker: [match], series: { current: [series] }, teams: { india: [team] } })
    if (req === `${prefix}/options`) return Response.json({ countries: series.countries, teams: [team], series: [series] })
    if (req.startsWith(`${prefix}/fixtures?`)) return Response.json({ ...meta, items: fixtureResponse, has_more: false })
    if (req.startsWith(`${prefix}/series?`)) return Response.json({ ...meta, items: [series], has_more: false })
    if (req.startsWith(`${prefix}/teams?`)) return Response.json({ ...meta, items: [team], has_more: false })
    if (req === `${prefix}/series/${seriesId}`) return Response.json(series)
    if (req === `${prefix}/teams/${teamId}`) return Response.json({ ...team, series: [series] })
    if (req.startsWith(`${prefix}/india`)) return Response.json({ ...meta, matches: { live: [match], upcoming: [], recent: [] },
      teams: [team], series: { current: [series], upcoming: [], recent: [] } })
    if (req.startsWith('/api/external-cricket/status')) return Response.json(health)
    if (req === `/api/external-cricket/matches/${matchId}`) return Response.json({ ...match, source: 'external', scores: null })
    return Response.json([])
  })
  vi.stubGlobal('fetch', mock)
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
  return mock
}

afterEach(() => vi.unstubAllGlobals())

test('shows a clickable compact ticker and a category and series grouped match directory', async () => {
  const user = userEvent.setup()
  const fetcher = start('/schedule')
  const ticker = await screen.findByLabelText('Match ticker')
  const tile = await within(ticker).findByRole('link')
  expect(tile).toHaveTextContent('IND-W vs SA-W')
  expect(tile).toHaveTextContent('145/5')
  expect(tile).toHaveAttribute('href', `/real-matches/${matchId}`)
  await user.click(screen.getByRole('button', { name: 'Matches' }))
  const directory = screen.getByRole('region', { name: 'Match directory' })
  expect(await within(directory).findByRole('heading', { name: 'Women’s Cricket' })).toBeVisible()
  expect(within(directory).getByRole('link', { name: series.name })).toHaveAttribute('href', `/series/${seriesId}`)
  await user.click(within(directory).getByRole('button', { name: 'Live Now' }))
  expect(await within(directory).findByText('India Women vs South Africa Women')).toBeVisible()
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('window=live'))).toBe(true)
  await user.click(tile)
  expect(await screen.findByRole('heading', { name: match.name })).toBeVisible()
  expect(screen.queryByRole('region', { name: 'Match directory' })).toBeNull()
  expect(fetcher.mock.calls.every(([url]) => String(url).startsWith('/api/'))).toBe(true)
})

test('supports keyboard and outside dismissal and navigates from dynamic menus', async () => {
  const user = userEvent.setup()
  start('/schedule')
  await screen.findByLabelText('Match ticker')
  const nav = screen.getByRole('navigation', { name: 'Main navigation' })
  const trigger = within(nav).getByRole('button', { name: 'Series' })
  trigger.focus()
  await user.keyboard('{ArrowDown}')
  expect(within(nav).getByRole('link', { name: 'View all series' })).toHaveFocus()
  await user.keyboard('{Escape}')
  expect(trigger).toHaveFocus()
  expect(trigger).toHaveAttribute('aria-expanded', 'false')
  const teams = within(nav).getByRole('button', { name: 'Teams' })
  await user.click(teams)
  expect(await within(nav).findByRole('link', { name: 'India Women' })).toBeVisible()
  await user.click(screen.getByRole('heading', { name: 'Schedule' }))
  expect(teams).toHaveAttribute('aria-expanded', 'false')
  await user.click(teams)
  await user.click(within(nav).getByRole('link', { name: 'India Women' }))
  expect(await screen.findByRole('heading', { name: 'India Women' })).toBeVisible()
  await user.click(within(screen.getByRole('main')).getByRole('button', { name: 'Series' }))
  expect(within(screen.getByRole('main')).getByRole('link', { name: new RegExp(series.name) })).toBeVisible()
})

test('schedule and results send distinct local date filters', async () => {
  const user = userEvent.setup()
  const fetcher = start('/schedule?series=' + seriesId, [])
  await screen.findByText('No cached fixtures match this selection.')
  fireEvent.change(screen.getByLabelText('Fixture date'), { target: { value: '2026-12-24' } })
  expect(await screen.findByText('No cached fixtures match this selection.')).toBeVisible()
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('day=2026-12-24') &&
    String(url).includes('window=upcoming') && String(url).includes(seriesId))).toBe(true)
  await user.click(screen.getByRole('link', { name: 'Results' }))
  fireEvent.change(screen.getByLabelText('Fixture date'), { target: { value: '2026-12-22' } })
  expect(await screen.findByText('No cached fixtures match this selection.')).toBeVisible()
  expect(fetcher.mock.calls.some(([url]) => String(url).includes('day=2026-12-22') &&
    String(url).includes('window=recent') && String(url).includes('tz='))).toBe(true)
})

test('India discovery links its series and participating teams without duplicate fixture cards', async () => {
  const user = userEvent.setup()
  const fetcher = start('/india')
  const main = screen.getByRole('main')
  expect(await within(main).findByRole('heading', { name: 'Participating teams' })).toBeVisible()
  expect(within(main).getAllByRole('link', { name: new RegExp(match.name) })).toHaveLength(1)
  await user.selectOptions(within(main).getByLabelText('Category'), 'women')
  expect(await within(main).findByRole('heading', { name: 'Participating teams' })).toBeVisible()
  expect(fetcher.mock.calls.some(([url]) => String(url).endsWith('/india?category=women'))).toBe(true)
  await user.click(within(main).getByRole('link', { name: new RegExp(series.name) }))
  expect(await within(main).findByRole('heading', { name: series.name })).toBeVisible()
  expect(within(main).getByText(/Known venues/)).toBeVisible()
})
