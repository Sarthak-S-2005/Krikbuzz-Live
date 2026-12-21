import { request } from './api'
import type { Match } from '../types/cricket'

const path = '/api/account/favorites'

export const favoritesApi = {
  list: (token: string, signal: AbortSignal, offset: number, limit: number) =>
    request<Match[]>(`${path}?offset=${offset}&limit=${limit}`, {
      headers: { Authorization: `Bearer ${token}` }, signal,
    }),
  status: (token: string, id: string, signal: AbortSignal, method: 'GET' | 'PUT' | 'DELETE' = 'GET') =>
    request<{ saved: boolean }>(`${path}/${id}`, { method, headers: { Authorization: `Bearer ${token}` }, signal }),
}
