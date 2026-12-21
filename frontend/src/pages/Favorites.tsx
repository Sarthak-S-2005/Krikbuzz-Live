import { ArrowLeft } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { MatchCard } from '../components/Cricket'
import { useAuth } from '../hooks/auth-context'
import { errorMessage } from '../services/cricket'
import { favoritesApi } from '../services/favorites'
import type { Match } from '../types/cricket'

const PAGE_SIZE = 20

function SavedMatches({ token }: { token: string }) {
  const [page, setPage] = useState(0)
  const [matches, setMatches] = useState<Match[] | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const title = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    const controller = new AbortController()
    favoritesApi.list(token, controller.signal, page * PAGE_SIZE, PAGE_SIZE + 1).then(results => {
      if (!controller.signal.aborted) setMatches(results)
    }).catch(cause => {
      if (!controller.signal.aborted) setError(errorMessage(cause))
    })
    return () => controller.abort()
  }, [token, page, revision])

  function navigate(next: number) {
    setError('')
    setMatches(null)
    setPage(next)
    title.current?.focus()
  }

  return <>
    <Link className="back-link" to="/account"><ArrowLeft size={16} aria-hidden="true" /> My account</Link>
    <h1 className="cricket-title" tabIndex={-1} ref={title}>Saved matches</h1>
    {!matches && !error && <p role="status" className="panel match-feedback">Loading saved matches…</p>}
    {error && <div className="panel match-feedback">
      <p role="alert">{error}</p>
      <button className="button button-outline" onClick={() => { setError(''); setRevision(value => value + 1) }}>Retry</button>
    </div>}
    {matches?.length === 0 && <div className="panel empty-matches">
      <h2>{page ? 'No saved matches on this page' : 'No saved matches yet'}</h2>
      <p>Open a fixture and select Save match to find it here later.</p>
      <Link className="button button-primary" to="/">Browse matches</Link>
    </div>}
    {matches && <div className="match-grid">
      {matches.slice(0, PAGE_SIZE).map(match => <MatchCard match={match} key={match.id} />)}
    </div>}
    {(page > 0 || (matches?.length ?? 0) > PAGE_SIZE) && <nav className="match-pagination" aria-label="Saved match pages">
      <button className="button button-outline" disabled={page === 0} onClick={() => navigate(page - 1)}>Previous</button>
      <span>Page {page + 1}</span>
      <button className="button button-outline" disabled={!matches || matches.length <= PAGE_SIZE || page >= 500}
        onClick={() => navigate(page + 1)}>Next</button>
    </nav>}
  </>
}

export function Favorites() {
  const { session } = useAuth()
  return session.status === 'authenticated' ? <SavedMatches key={session.token} token={session.token} /> : null
}
