import { useEffect, useRef, useState } from 'react'
import { errorMessage } from '../services/cricket'
import { engagementApi, type ChatEvent, type ChatMessage } from '../services/engagement'

function ordered(messages: ChatMessage[]) {
  return [...new Map(messages.map(message => [message.id, message])).values()]
    .sort((left, right) => BigInt(left.id) < BigInt(right.id) ? -1 : 1)
}

export function useMatchChat(match: string) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [connection, setConnection] = useState('Connecting')
  const [error, setError] = useState('')
  const [olderError, setOlderError] = useState('')
  const [loading, setLoading] = useState(true)
  const [loadingOlder, setLoadingOlder] = useState(false)
  const [hasMore, setHasMore] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [restrictionRevision, setRestrictionRevision] = useState(0)
  const older = useRef<AbortController | null>(null)
  const before = useRef<string | undefined>(undefined)
  const removed = useRef(new Set<string>())

  useEffect(() => {
    const aborter = new AbortController()
    let socket: WebSocket | undefined
    let retry: ReturnType<typeof setTimeout>
    let heartbeat: ReturnType<typeof setTimeout>
    let cursor = ''
    let delay = 300
    const cancel = () => {
      aborter.abort()
      older.current?.abort()
      clearTimeout(retry)
      clearTimeout(heartbeat)
      socket?.close()
    }

    function connect() {
      if (aborter.signal.aborted) return
      const url = new URL(`/ws/chat/${encodeURIComponent(match)}?since=${cursor}`, window.location.href)
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
      const opened = new WebSocket(url.href)
      socket = opened
      const renew = () => {
        clearTimeout(heartbeat)
        heartbeat = setTimeout(() => opened.close(), 25_000)
      }
      renew()
      opened.onmessage = event => {
        if (aborter.signal.aborted || socket !== opened) return
        renew()
        try {
          const frame = JSON.parse(event.data) as ChatEvent
          if (frame.type === 'error') {
            setError(frame.message)
            opened.close(4000)
            return
          }
          if (frame.type === 'heartbeat') return
          if (frame.type === 'ready') {
            delay = 300
            setConnection('Connected')
            setRestrictionRevision(value => value + 1)
            return
          }
          if (!/^\d+$/.test(frame.sequence) || BigInt(frame.sequence) <= BigInt(cursor)) return
          if (frame.type === 'message') {
            if (!removed.current.has(frame.message.id)) {
              setMessages(current => ordered([...current, frame.message]))
            }
          } else if (frame.type === 'removed') {
            removed.current.add(frame.message_id)
            setMessages(current => current.filter(message => message.id !== frame.message_id))
          } else if (frame.type === 'restriction') {
            setRestrictionRevision(value => value + 1)
          }
          cursor = frame.sequence
        } catch {
          opened.close()
        }
      }
      opened.onclose = event => {
        if (aborter.signal.aborted || socket !== opened) return
        clearTimeout(heartbeat)
        if ([4000, 4400, 4404].includes(event?.code)) {
          setConnection('Disconnected')
          setError(current => current || 'The chat connection closed.')
          return
        }
        setConnection('Reconnecting')
        retry = setTimeout(connect, delay)
        delay = Math.min(delay * 2, 8_000)
      }
      opened.onerror = () => opened.close()
    }

    engagementApi.chat(match, aborter.signal).then(page => {
      if (aborter.signal.aborted) return
      cursor = page.cursor
      before.current = page.messages[0]?.id
      removed.current.clear()
      setMessages(page.messages)
      setHasMore(page.has_more)
      setLoading(false)
      connect()
    }).catch(cause => {
      if (aborter.signal.aborted) return
      setError(errorMessage(cause))
      setConnection('Disconnected')
      setLoading(false)
    })
    return cancel
  }, [match, attempt])

  async function loadOlder() {
    if (!before.current || loadingOlder) return
    const aborter = new AbortController()
    older.current = aborter
    setLoadingOlder(true)
    setOlderError('')
    try {
      const page = await engagementApi.chat(match, aborter.signal, before.current)
      if (aborter.signal.aborted) return
      before.current = page.messages[0]?.id
      setMessages(current => ordered([...page.messages, ...current].filter(message => !removed.current.has(message.id))))
      setHasMore(page.has_more)
    } catch (cause) {
      if (!aborter.signal.aborted) setOlderError(errorMessage(cause))
    } finally {
      if (!aborter.signal.aborted) setLoadingOlder(false)
    }
  }

  function reconnect() {
    setLoading(true)
    setLoadingOlder(false)
    setError('')
    setOlderError('')
    setConnection('Connecting')
    setAttempt(value => value + 1)
  }

  return { messages, connection, error, olderError, loading, loadingOlder, hasMore, restrictionRevision, loadOlder, reconnect }
}
