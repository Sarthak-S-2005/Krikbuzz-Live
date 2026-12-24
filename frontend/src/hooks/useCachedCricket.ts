import { useEffect, useState } from 'react'

export function useCachedCricket<T>(read: (signal: AbortSignal) => Promise<T>, enabled = true, interval = 30_000) {
  const [data, setData] = useState<T | null>(null)
  const [unavailable, setUnavailable] = useState(false)
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    let inFlight = false

    async function load() {
      if (inFlight || controller.signal.aborted) return
      inFlight = true
      clearTimeout(timer)
      try {
        const value = await read(controller.signal)
        if (!controller.signal.aborted) {
          setData(value)
          setUnavailable(false)
        }
      } catch {
        if (!controller.signal.aborted) setUnavailable(true)
      } finally {
        inFlight = false
        if (!controller.signal.aborted && !document.hidden) timer = setTimeout(load, interval)
      }
    }

    function visibilityChanged() {
      if (document.hidden) clearTimeout(timer)
      else void load()
    }

    document.addEventListener('visibilitychange', visibilityChanged)
    void load()
    return () => {
      controller.abort()
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', visibilityChanged)
    }
  }, [read, revision, enabled, interval])

  return { data, unavailable, retry: () => setRevision(value => value + 1) }
}
