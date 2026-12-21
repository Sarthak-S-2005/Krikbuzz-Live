import { request } from './api'

export type Page<T> = { items: T[]; has_more: boolean }
export type Prediction = {
  match_id: string; match: string; team_id: string; team: string; winner: string | null
  status: 'pending' | 'locked' | 'correct' | 'incorrect' | 'void'; points: number
  deadline: string; created_at: string; updated_at: string; settled_at: string | null
}
export type PredictionState = { open: boolean; deadline: string; prediction: Prediction | null }
export type Standing = {
  rank: number | null; name: string; points: number; correct: number; incorrect: number
  settled: number; accuracy: number | null
}
export type UpcomingMatch = { id: string; match: string; deadline: string }
export type ChatMessage = { id: string; sender: string; body: string; created_at: string }
export type AdminMessage = ChatMessage & { sender_id: string; removed: boolean; muted_until: string | null }
export type ChatPage<T = ChatMessage> = { messages: T[]; cursor: string; has_more: boolean }
export type ChatEvent =
  | { type: 'ready'; sequence: string }
  | { type: 'message'; sequence: string; message: ChatMessage }
  | { type: 'removed'; sequence: string; message_id: string }
  | { type: 'restriction'; sequence: string }
  | { type: 'heartbeat' }
  | { type: 'error'; message: string; code: string }
export type ModerationAction = {
  id: string; action: 'remove' | 'mute' | 'unmute'; admin_id: string; message_id: string | null
  fan_id: string | null; reason: string; muted_until: string | null; created_at: string
}

function authenticated<T>(path: string, token: string, signal?: AbortSignal, data?: object) {
  return request<T>(path, {
    signal,
    headers: { Authorization: `Bearer ${token}`, ...(data && { 'Content-Type': 'application/json' }) },
    ...(data && { method: 'POST', body: JSON.stringify(data) }),
  })
}

const matchPath = (match: string) => `/api/matches/${match}`
const adminChat = (match: string) => `/api/admin/matches/${match}/chat`
const older = (before?: string) => before ? `?before=${before}` : ''

export const PAGE_SIZE = 20
export const CHAT_LIMIT = 500
export const dateTime = (value: string) => new Date(value).toLocaleString(undefined, {
  dateStyle: 'medium', timeStyle: 'short',
})

export const engagementApi = {
  prediction: (match: string, token: string, signal: AbortSignal) =>
    authenticated<PredictionState>(`${matchPath(match)}/prediction`, token, signal),
  predict: (match: string, token: string, team_id: string, signal: AbortSignal) =>
    authenticated<PredictionState>(`${matchPath(match)}/prediction`, token, signal, { team_id }),
  predictions: (token: string, offset: number, signal: AbortSignal) =>
    authenticated<Page<Prediction>>(`/api/predictions/history?offset=${offset}`, token, signal),
  upcoming: (offset: number, signal: AbortSignal) =>
    request<Page<UpcomingMatch>>(`/api/predictions/upcoming?offset=${offset}`, { signal }),
  leaderboard: (offset: number, signal: AbortSignal) =>
    request<Page<Standing>>(`/api/leaderboard?offset=${offset}`, { signal }),
  standing: (token: string, signal: AbortSignal) => authenticated<Standing>('/api/leaderboard/me', token, signal),
  chat: (match: string, signal: AbortSignal, before?: string) =>
    request<ChatPage>(`${matchPath(match)}/chat${older(before)}`, { signal }),
  chatStatus: (match: string, token: string, signal: AbortSignal) =>
    authenticated<{ muted_until: string | null }>(`${matchPath(match)}/chat/me`, token, signal),
  send: (match: string, token: string, submission_id: string, body: string, signal: AbortSignal) =>
    authenticated<{ id: string; removed: boolean }>(`${matchPath(match)}/chat`, token, signal, { submission_id, body }),
  adminChat: (match: string, token: string, signal: AbortSignal, before?: string) =>
    authenticated<ChatPage<AdminMessage>>(`${adminChat(match)}${older(before)}`, token, signal),
  actions: (match: string, token: string, signal: AbortSignal, before?: string) =>
    authenticated<Page<ModerationAction>>(`${adminChat(match)}/actions${older(before)}`, token, signal),
  remove: (match: string, token: string, message: string, reason: string, signal: AbortSignal) =>
    authenticated<ModerationAction>(`${adminChat(match)}/messages/${message}/remove`, token, signal, { reason }),
  restrict: (match: string, token: string, fan: string, action: 'mute' | 'unmute', reason: string, minutes: number, signal: AbortSignal) =>
    authenticated<ModerationAction>(`${adminChat(match)}/fans/${fan}`, token, signal, { action, reason, minutes }),
}
