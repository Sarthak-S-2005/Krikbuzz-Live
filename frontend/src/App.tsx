import { Link, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/AppLayout'
import { AuthProvider } from './components/AuthProvider'
import { ProtectedRoute } from './components/ProtectedRoute'
import { Account } from './pages/Account'
import { AdminMatch } from './pages/AdminMatch'
import { AdminMatches } from './pages/AdminMatches'
import { MatchDetail } from './pages/MatchDetail'
import { AuthPage } from './pages/AuthPage'
import { MatchCentre } from './pages/MatchCentre'

export function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<MatchCentre />} />
          <Route path="matches/:matchId" element={<MatchDetail />} />
          <Route element={<ProtectedRoute admin />}>
            <Route path="admin" element={<AdminMatches />} />
            <Route path="admin/matches/:matchId" element={<AdminMatch />} />
          </Route>
          <Route path="login" element={<AuthPage key="login" mode="login" />} />
          <Route path="signup" element={<AuthPage key="signup" mode="signup" />} />
          <Route element={<ProtectedRoute />}>
            <Route path="account" element={<Account />} />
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
