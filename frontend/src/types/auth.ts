export type User = {
  id: string
  email: string
  name: string
  role: 'fan' | 'admin'
  created_at: string
}

export type AuthResponse = { token: string; user: User }
export type LoginInput = { email: string; password: string }
export type SignupInput = LoginInput & { name: string }
export type FieldErrors = Partial<Record<keyof SignupInput, string>>
