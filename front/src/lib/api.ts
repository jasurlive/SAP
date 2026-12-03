// tiny fetch wrapper: base URL from .env, JSON in/out, errors thrown as ApiError
// the login token is added from lib/auth.ts; a 401 logs the user out (expired or revoked token)
import { clearSession, getToken } from './auth'

export class ApiError extends Error {
  status: number
  data: unknown

  constructor(status: number, message: string, data?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

type Options = Omit<RequestInit, 'body'> & { body?: unknown }

// "/api" (same origin) or "http://localhost:8000/api" (dev)
export const API_URL = (import.meta.env.VITE_API_URL || '/api').replace(/\/$/, '')

export async function api<T = unknown>(path: string, { body, headers, ...options }: Options = {}): Promise<T> {
  const token = getToken()
  const isForm = body instanceof FormData

  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      Accept: 'application/json',
      ...(body !== undefined && !isForm && { 'Content-Type': 'application/json' }),
      ...(token && { Authorization: `Bearer ${token}` }),
      ...headers,
    },
    body: isForm ? body : body !== undefined ? JSON.stringify(body) : undefined,
  })

  const text = await res.text()
  let data: unknown = text
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    // not JSON, keep as text
  }

  if (!res.ok) {
    if (res.status === 401 && token) clearSession() // token expired / password changed / user deactivated
    const body = data as { message?: string; detail?: string } | null
    const message =
      body?.detail ?? body?.message ?? (res.status >= 500 ? 'The server had a problem. Try again in a moment.' : `HTTP ${res.status}`)
    throw new ApiError(res.status, message, data)
  }

  return data as T
}

// DRF validation errors come as {"field": ["msg"]}; turn them into one readable line
export function errorText(err: unknown): string {
  if (err instanceof ApiError && err.data && typeof err.data === 'object') {
    const parts = Object.entries(err.data as Record<string, unknown>).flatMap(([field, msgs]) => {
      if (field === 'data' && msgs && typeof msgs === 'object' && !Array.isArray(msgs)) return [] // shown next to inputs
      const msg = Array.isArray(msgs) ? msgs.join(' ') : String(msgs)
      return field === 'detail' || field === 'non_field_errors' ? [msg] : [`${field}: ${msg}`]
    })
    if (parts.length) return parts.join(' · ')
    if ('data' in (err.data as object)) return 'Some values need fixing, see the highlighted fields.'
  }
  if (err instanceof TypeError) return "Can't reach the server. Check your connection."
  return err instanceof Error ? err.message : String(err)
}

// per-input errors: {"data": {"email": ["..."]}} for records, {"key": ["..."]} for forms like the field editor
export function fieldErrors(err: unknown, nested?: string): Record<string, string> {
  if (!(err instanceof ApiError) || !err.data || typeof err.data !== 'object') return {}
  const source = (nested ? (err.data as Record<string, unknown>)[nested] : err.data) as Record<string, unknown> | undefined
  if (!source || typeof source !== 'object') return {}
  return Object.fromEntries(
    Object.entries(source).map(([key, msgs]) => [key, Array.isArray(msgs) ? msgs.join(' ') : String(msgs)]),
  )
}

// downloads (CSV) need the token too, so a plain <a href> won't do
export async function download(path: string, fallbackName: string) {
  const token = getToken()
  const res = await fetch(`${API_URL}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!res.ok) throw new ApiError(res.status, `Download failed (HTTP ${res.status})`)
  const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? fallbackName
  const url = URL.createObjectURL(await res.blob())
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// a protected file as an object URL (for <img> previews and "open"); revoke it when done
export async function blobUrl(path: string) {
  const token = getToken()
  const res = await fetch(`${API_URL}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!res.ok) throw new ApiError(res.status, `Download failed (HTTP ${res.status})`)
  return URL.createObjectURL(await res.blob())
}

api.get = <T>(path: string, options?: Options) => api<T>(path, { ...options, method: 'GET' })
api.post = <T>(path: string, body?: unknown, options?: Options) => api<T>(path, { ...options, method: 'POST', body })
api.put = <T>(path: string, body?: unknown, options?: Options) => api<T>(path, { ...options, method: 'PUT', body })
api.patch = <T>(path: string, body?: unknown, options?: Options) => api<T>(path, { ...options, method: 'PATCH', body })
api.delete = <T>(path: string, options?: Options) => api<T>(path, { ...options, method: 'DELETE' })
