import { Activity, ChevronRight, LogOut } from 'lucide-react'
import { startTransition, useEffect, useRef } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { useCachedCricket } from '../hooks/useCachedCricket'
import { discoveryApi } from '../services/cricketDiscovery'
import { CricketNavigation, CricketStrip } from './GlobalCricket'

export function AppLayout() {
  const { session, endSession } = useAuth()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const fanRoute = !/^\/(?:login|signup|account|admin)(?:\/|$)/.test(pathname)
  const discovery = useCachedCricket(discoveryApi.navigation, fanRoute)
  const main = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)

  useEffect(() => {
    const titles: Record<string, string> = {
      '/login': 'Log in', '/signup': 'Sign up', '/account': 'My account',
      '/leaderboard': 'Leaderboard', '/predictions/upcoming': 'Upcoming predictions',
      '/account/favorites': 'Saved matches', '/admin': 'Manage matches',
      '/live': 'Live Scores', '/schedule': 'Schedule', '/results': 'Results',
      '/series': 'Series', '/teams': 'Teams', '/india': 'India Cricket',
    }
    const routeTitle = pathname.startsWith('/admin/matches/')
      ? (pathname.endsWith('/chat') ? 'Chat moderation' : 'Match scoring')
      : /^\/(?:real-)?matches\//.test(pathname) ? 'Match scorecard'
        : pathname.startsWith('/series/') ? 'Series detail'
          : pathname.startsWith('/teams/') ? 'Team detail' : 'Match centre'
    document.title = `${titles[pathname] ?? routeTitle} | Krikbuzz Live`

    if (previousPath.current !== pathname) {
      main.current?.focus()
      previousPath.current = pathname
    }
  }, [pathname])

  function logout() {
    startTransition(() => {
      endSession()
      navigate('/', { replace: true, state: { signedOut: true } })
    })
  }

  return (
    <div className="app-layout">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <header className="site-header">
        <div className="page-width header-inner">
          <Link className="brand" to="/" aria-label="Krikbuzz Live home">
            <span className="brand-icon"><Activity strokeWidth={2.7} size={21} aria-hidden="true" /></span>
            <span>Krikbuzz<span className="brand-live">Live</span></span>
          </Link>
          <CricketNavigation data={discovery.data} />
          <nav className="site-nav cricket-account-nav" aria-label="Account navigation">
            {session.status === 'authenticated' && (
              <>
                <NavLink className="button button-quiet" to="/account">My account</NavLink>
                <button type="button" className="button button-outline" onClick={logout}>
                  <LogOut size={16} aria-hidden="true" /> Log out
                </button>
              </>
            )}
            {session.status === 'anonymous' && (
              <>
                <NavLink className="button button-quiet" to="/login">Log in</NavLink>
                <NavLink className="button button-primary" to="/signup">Sign up <ChevronRight size={17} aria-hidden="true" /></NavLink>
              </>
            )}
            {session.status === 'unavailable' && (
              <Link className="button button-outline" to="/account">My session</Link>
            )}
          </nav>
        </div>
      </header>
      {fanRoute && <CricketStrip data={discovery.data} unavailable={discovery.unavailable} />}
      <main className="page-width main-content" id="main-content" tabIndex={-1} ref={main}>
        <Outlet />
      </main>
      <footer className="site-footer">
        <div className="page-width footer-inner">
          <span>Krikbuzz <strong>Live</strong></span>
          <Link to="/">Match centre <ChevronRight aria-hidden="true" size={14} /></Link>
        </div>
      </footer>
    </div>
  )
}
