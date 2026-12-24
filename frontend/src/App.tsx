import { Link, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/AppLayout'
import { AuthProvider } from './components/AuthProvider'
import { ProtectedRoute } from './components/ProtectedRoute'
import { Account } from './pages/Account'
import { Favorites } from './pages/Favorites'
import { AdminMatch } from './pages/AdminMatch'
import { AdminMatches } from './pages/AdminMatches'
import { AdminChat } from './pages/AdminChat'
import { Leaderboard, UpcomingPredictions } from './pages/Leaderboard'
import { CompetitionDemo, MatchDetail } from './pages/MatchDetail'
import { ExternalMatchDetail } from './pages/ExternalMatchDetail'
import { AuthPage } from './pages/AuthPage'
import { MatchCentre } from './pages/MatchCentre'
import { DiscoveryDetail, EntityDirectory, FixtureDiscovery, IndiaCricket } from './pages/CricketDiscovery'

export function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<MatchCentre />} />
          <Route path="live" element={<FixtureDiscovery window="live" />} />
          <Route path="schedule" element={<FixtureDiscovery window="upcoming" />} />
          <Route path="results" element={<FixtureDiscovery window="recent" />} />
          <Route path="series" element={<EntityDirectory kind="series" />} />
          <Route path="series/:entityId" element={<DiscoveryDetail kind="series" />} />
          <Route path="teams" element={<EntityDirectory kind="teams" />} />
          <Route path="teams/:entityId" element={<DiscoveryDetail kind="teams" />} />
          <Route path="india" element={<IndiaCricket />} />
          <Route path="matches/demo" element={<CompetitionDemo />} />
          <Route path="matches/:matchId" element={<MatchDetail />} />
          <Route path="real-matches/:matchId" element={<ExternalMatchDetail />} />
          <Route path="leaderboard" element={<Leaderboard />} />
          <Route path="predictions/upcoming" element={<UpcomingPredictions />} />
          <Route element={<ProtectedRoute admin />}>
            <Route path="admin" element={<AdminMatches />} />
            <Route path="admin/matches/:matchId" element={<AdminMatch />} />
            <Route path="admin/matches/:matchId/chat" element={<AdminChat />} />
          </Route>
          <Route path="login" element={<AuthPage key="login" mode="login" />} />
          <Route path="signup" element={<AuthPage key="signup" mode="signup" />} />
          <Route element={<ProtectedRoute />}>
            <Route path="account" element={<Account />} />
            <Route path="account/favorites" element={<Favorites />} />
          </Route>
          <Route path="*" element={
            <section className="panel session-status session-error">
              <h1>Page not found</h1>
              <Link className="button button-primary" to="/">Back to match centre</Link>
            </section>
          } />
        </Route>
      </Routes>
    </AuthProvider>
  )
}
