import { Bookmark } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/auth-context'
import { errorMessage } from '../services/cricket'
import { favoritesApi } from '../services/favorites'

function FavoriteControl({ token, id }: { token: string; id: string }) {
  const [saved, setSaved] = useState<boolean | null>(null)
  const [busy, setBusy] = useState(true)
  const [issue, setIssue] = useState('')
  const [refresh, setRefresh] = useState(0)
  const active = useRef<AbortController | null>(null)

  async function update(method: 'GET' | 'PUT' | 'DELETE') {
    const controller = new AbortController()
    active.current = controller
    setBusy(true)
    setIssue('')
    try {
      const result = await favoritesApi.status(token, id, controller.signal, method)
      if (!controller.signal.aborted) setSaved(result.saved)
    } catch (cause) {
      if (!controller.signal.aborted) {
        setSaved(null)
        setIssue(errorMessage(cause))
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  useEffect(() => {
    void update('GET')
    return () => active.current?.abort()
  }, [token, id, refresh])

  return <div className="match-favorite">
    <button className="button button-outline" disabled={busy} aria-pressed={saved ?? undefined}
      onClick={() => {
        if (saved === null) setRefresh(value => value + 1)
        else void update(saved ? 'DELETE' : 'PUT')
      }}>
      <Bookmark size={17} fill={saved ? 'currentColor' : 'none'} aria-hidden="true" />
      {issue ? 'Retry saved status' : saved ? 'Saved' : busy ? 'Checking saved status…' : 'Save match'}
    </button>
    {saved && <Link to="/account/favorites">Saved matches</Link>}
    {issue && <p className="form-error" role="alert">{issue}</p>}
  </div>
}

export function FavoriteButton({ id }: { id: string }) {
  const { session } = useAuth()
  if (session.status === 'authenticated') return <FavoriteControl key={session.token} token={session.token} id={id} />
  if (session.status === 'anonymous') return <Link className="button button-outline" to="/login"
    state={{ from: `/matches/${id}` }}><Bookmark size={17} aria-hidden="true" /> Log in to save match</Link>
  return null
}
