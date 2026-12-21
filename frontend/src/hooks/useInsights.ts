import { useEffect, useRef, useState } from 'react'
import { intelligenceApi, type Commentary, type Insights } from '../services/intelligence'

function merge(current: Record<number, Commentary>, page: Insights) {
  const next = { ...current }
  for (const item of page.commentary) {
    if (item.text !== null || !(item.sequence in next)) next[item.sequence] = item
  }
  return next
}

function isInsights(value: unknown): value is Insights {
  if (!value || typeof value !== 'object') return false
  const page = value as Partial<Insights>
  return Array.isArray(page.commentary) && Array.isArray(page.summaries) && typeof page.mode === 'string'
}

export function useInsights(match: string, enabled: boolean) {
  const [commentary, setCommentary] = useState<Record<number, Commentary>>({})
  const [snapshot, setSnapshot] = useState<Insights | null>(null)
  const [issue, setIssue] = useState('')
  const [revision, setRevision] = useState(0)
  const lifetime = useRef<AbortController | null>(null)

  useEffect(() => {
    if (!enabled) return
    const aborter = new AbortController()
    lifetime.current = aborter
    let socket: WebSocket | undefined
    let restart: ReturnType<typeof setTimeout>
    let watchdog: ReturnType<typeof setTimeout>
    let backoff = 400
    let receivedStream = false

    function apply(page: Insights) {
      setSnapshot(page)
      setCommentary(current => merge(current, page))
      setIssue('')
    }

    function connect() {
      if (aborter.signal.aborted) return
      const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const next = new WebSocket(`${scheme}//${window.location.host}/ws/insights/${encodeURIComponent(match)}`)
      socket = next
      const watch = () => {
        clearTimeout(watchdog)
        watchdog = setTimeout(() => next.close(), 25_000)
      }
      watch()
      next.onmessage = ({ data }) => {
        if (aborter.signal.aborted || next !== socket) return
        watch()
        try {
          const incoming = JSON.parse(data)
          if (incoming.type === 'insights' && isInsights(incoming)) {
            receivedStream = true
            backoff = 400
            apply(incoming)
          }
        } catch {
          next.close()
        }
      }
      next.onerror = () => next.close()
      next.onclose = event => {
        if (aborter.signal.aborted || socket !== next) return
        clearTimeout(watchdog)
        setIssue('Live analysis is reconnecting.')
        if (event?.code === 4404 || event?.code === 4400) {
          setIssue('Match analysis is unavailable.')
          return
        }
        restart = setTimeout(connect, backoff)
        backoff = Math.min(backoff * 2, 8000)
      }
    }

    void intelligenceApi.insights(match, aborter.signal).then(page => {
      if (!aborter.signal.aborted && !receivedStream && isInsights(page)) apply(page)
    }).catch(() => {
      if (!aborter.signal.aborted && !receivedStream) setIssue('Match analysis is temporarily unavailable.')
    })
    connect()
    return () => {
      aborter.abort()
      clearTimeout(restart)
      clearTimeout(watchdog)
      socket?.close()
    }
  }, [enabled, match, revision])

  async function earlier(before: number) {
    const signal = lifetime.current?.signal
    if (!signal) return
    try {
      const page = await intelligenceApi.insights(match, signal, before)
      if (!signal.aborted && isInsights(page)) setCommentary(current => merge(current, page))
    } catch {
      if (!signal.aborted) setIssue('Earlier commentary is temporarily unavailable.')
    }
  }

  return { commentary, snapshot, issue, earlier, retry: () => setRevision(value => value + 1) }
}
