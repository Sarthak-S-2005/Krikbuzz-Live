import type { AuthResponse, FieldErrors, LoginInput, SignupInput, User } from '../types/auth'

type ErrorBody = {
  error?: { message?: string; fields?: FieldErrors }
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly fields: FieldErrors = {},
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const timeout = AbortSignal.timeout(12_000)
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout
  const response = await fetch(path, { ...options, signal })
  const body = await response.json().catch(() => null) as T | ErrorBody | null

  if (!response.ok || body === null) {
    const error = (body as ErrorBody | null)?.error
    throw new ApiError(response.status, error?.message ?? 'The server could not complete the request.', error?.fields)
  }
  return body as T
}

function post<T>(path: string, data: LoginInput | SignupInput, signal: AbortSignal) {
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
    signal,
  })
}

export const authApi = {
  login: (data: LoginInput, signal: AbortSignal) => post<AuthResponse>('/api/auth/login', data, signal),
  signup: (data: SignupInput, signal: AbortSignal) => post<AuthResponse>('/api/auth/signup', data, signal),
  me: (token: string, signal: AbortSignal) =>
    request<User>('/api/auth/me', { headers: { Authorization: `Bearer ${token}` }, signal }),
}
