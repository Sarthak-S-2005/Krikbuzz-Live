import { useEffect, useState } from 'react'
import { cricketApi, errorMessage } from '../services/cricket'
import type { Match, MatchEvent, MatchMessage } from '../types/cricket'

type Connection = 'connecting' | 'connected' | 'reconnecting' | 'unavailable'
type LiveState = { match: Match | null; events: MatchEvent[]; alerts: MatchEvent[]; connection: Connection; error: string | null }
const initial: LiveState = { match: null, events: [], alerts: [], connection: 'connecting', error: null }

function mergeEvents(existing: MatchEvent[], incoming: MatchEvent[]) {
  const bySequence = new Map(existing.map(event => [event.sequence, event]))
  for (const event of incoming) bySequence.set(event.sequence, event)
  return [...bySequence.values()].sort((a, b) => a.sequence - b.sequence)
}

function isAlert(event: MatchEvent) {
  return Boolean(event.dismissal || event.data.action === 'match_started' ||
    event.data.phase === 'innings_break' || event.data.phase === 'completed')
}

export function useLiveMatch(id: string, includeAlerts = false) {
  const [state, setState] = useState(initial)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const aborter = new AbortController()
    let socket: WebSocket | undefined
    let retry: ReturnType<typeof setTimeout> | undefined
    let watchdog: ReturnType<typeof setTimeout> | undefined
    let cursor = 0
    let attempts = 0
    let fatal = false

    function connect() {
      if (aborter.signal.aborted) return
      const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:'
      const next = new WebSocket(`${scheme}//${location.host}/ws/matches/${encodeURIComponent(id)}?since=${cursor}`)
      socket = next
      let handshakeHead: number | undefined
      function watch() {
        clearTimeout(watchdog)
        watchdog = setTimeout(() => next.close(), 25_000)
      }
      watch()
      next.onmessage = ({ data }) => {
        if (aborter.signal.aborted || socket !== next) return
        let message: MatchMessage
        try { message = JSON.parse(data) as MatchMessage } catch { next.close(); return }
        if (message.match_id !== id) return
        watch()
        if (message.type === 'error') {
          if (message.code !== 'unavailable') {
            fatal = true
            setState(current => ({ ...current, connection: 'unavailable', error: message.message }))
          }
          next.close()
          return
        }
        if (message.type === 'snapshot') {
          handshakeHead = message.sequence
          if (cursor === handshakeHead) {
            attempts = 0
            setState(current => ({
              ...current, match: message.match, events: mergeEvents(current.events, message.recent_events),
              connection: 'connected',
            }))
          }
          return
        }
        if (message.type === 'heartbeat') return
        if (message.sequence <= cursor) return
        if (handshakeHead === undefined || message.sequence !== cursor + 1 ||
            message.event.sequence !== message.sequence || message.event.match_id !== id) {
          next.close()
          return
        }
        cursor = message.sequence
        const caughtUp = cursor >= handshakeHead && message.match?.last_sequence === cursor
        if (caughtUp) attempts = 0
        setState(current => ({
          ...current,
          match: message.match && message.match.last_sequence >= (current.match?.last_sequence ?? 0)
            ? message.match : current.match,
          events: mergeEvents(current.events, [message.event]),
          alerts: includeAlerts && isAlert(message.event) ? [...current.alerts.slice(-2), message.event] : current.alerts,
          connection: caughtUp ? 'connected' : current.connection,
        }))
      }
      next.onerror = () => next.close()
      next.onclose = () => {
        clearTimeout(watchdog)
        if (aborter.signal.aborted || fatal || socket !== next) return
        setState(current => ({ ...current, connection: 'reconnecting' }))
        retry = setTimeout(connect, Math.min(8000, 400 * 2 ** attempts++))
      }
    }

    setState(current => current.match?.id === id ? { ...current, connection: 'connecting', error: null } : initial)
    cricketApi.snapshot(id, aborter.signal).then(snapshot => {
      if (aborter.signal.aborted) return
      cursor = snapshot.match.last_sequence
      setState(current => {
        const keepHistory = current.match?.id === snapshot.match.id &&
          current.match.last_sequence <= snapshot.match.last_sequence &&
          (current.events.at(-1)?.sequence ?? 0) + 1 >= (snapshot.recent_events[0]?.sequence ?? 1)
        return {
          match: snapshot.match,
          events: mergeEvents(keepHistory ? current.events : [], snapshot.recent_events),
          alerts: [], connection: 'connecting', error: null,
        }
      })
      connect()
    }).catch(error => {
      if (!aborter.signal.aborted) {
        setState(current => ({ ...current, error: errorMessage(error), connection: 'unavailable' }))
      }
    })
    return () => {
      aborter.abort()
      clearTimeout(retry)
      clearTimeout(watchdog)
      socket?.close()
    }
  }, [id, attempt, includeAlerts])

  return {
    ...state,
    clearAlerts: () => setState(current => ({ ...current, alerts: [] })),
    retry: () => setAttempt(value => value + 1),
    addHistory: (events: MatchEvent[]) => {
      setState(current => current.match?.id === id
        ? { ...current, events: mergeEvents(current.events, events) } : current)
    },
  }
}
