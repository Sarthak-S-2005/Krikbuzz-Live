import { request } from './api'

export type Source = 'local' | 'gemini' | 'groq'
export type AIMode = 'local' | 'available' | 'configured' | 'unconfigured' | 'degraded'
export type Commentary = { sequence: number; text: string | null; source: Source }
export type Summary = { key: 'match' | 'innings-1' | 'innings-2'; text: string; source: Source }
export type Insights = { commentary: Commentary[]; summaries: Summary[]; mode: AIMode }
export type Answer = { answer: string; source: Source; sequence: number; simulated: boolean; topic: string }
export type Recommendation = {
  id: string; message_id: string; sender: string; body: string; labels: string[]; source: Source; policy: string
  finished_at: string; reviewed_at: string | null; reviewer_id: string | null; removed: boolean
}

const path = (match: string) => `/api/matches/${encodeURIComponent(match)}`
const reviewPath = (match: string) => `/api/admin/matches/${encodeURIComponent(match)}/chat/recommendations`
const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

export const intelligenceApi = {
  insights: (match: string, signal: AbortSignal, before?: number) =>
    request<Insights>(`${path(match)}/insights${before ? `?before=${before}` : ''}`, { signal }),
  ask: (match: string, token: string, question: string, signal: AbortSignal) =>
    request<Answer>(`${path(match)}/ask/details`, {
      method: 'POST', headers: { ...auth(token), 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }), signal,
    }),
  recommendations: (match: string, token: string, signal: AbortSignal, before?: string) =>
    request<{ items: Recommendation[]; has_more: boolean }>(`${reviewPath(match)}${before ? `?before=${before}` : ''}`,
      { headers: auth(token), signal }),
  review: (match: string, id: string, token: string, signal: AbortSignal) =>
    request<{ reviewed_at: string; reviewer_id: string }>(`${reviewPath(match)}/${id}/review`,
      { method: 'POST', headers: auth(token), signal }),
}

export const sourceLabel: Record<Source, string> = { local: 'Local analysis', gemini: 'Gemini-assisted', groq: 'Groq-assisted' }
export const modeLabel: Record<AIMode, string> = {
  local: 'Local analysis', configured: 'Provider configured', available: 'Provider available',
  unconfigured: 'Local fallback · provider configuration incomplete', degraded: 'Local fallback · provider unavailable',
}
