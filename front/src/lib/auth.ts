// who is logged in: one shared store (like useTheme) so every component sees login/logout at once.
// the token is a signed string from POST /api/auth/login/; the server decides what it allows.
import { useSyncExternalStore } from 'react'
import type { User } from './types'

type Session = { token: string; user: User } | null

const KEY = 'session'
const listeners = new Set<() => void>()

function load(): Session {
  try {
    const raw = localStorage.getItem(KEY)
    return raw ? (JSON.parse(raw) as Session) : null
  } catch {
    return null
  }
}

let session: Session = load()

function emit() {
  listeners.forEach((l) => l())
}

export function setSession(next: Session) {
  session = next
  try {
    if (next) localStorage.setItem(KEY, JSON.stringify(next))
    else localStorage.removeItem(KEY)
  } catch {}
  emit()
}

export const clearSession = () => setSession(null)
export const getToken = () => session?.token ?? null

export function updateUser(user: User) {
  if (session && JSON.stringify(session.user) !== JSON.stringify(user)) setSession({ ...session, user })
}

// another tab logged in or out: follow it
window.addEventListener('storage', (e) => {
  if (e.key === KEY) {
    session = load()
    emit()
  }
})

const subscribe = (listener: () => void) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

const RANK = { viewer: 0, member: 1, manager: 2, admin: 3 } as const

export function useAuth() {
  const current = useSyncExternalStore(subscribe, () => session)
  const user = current?.user ?? null
  const can = (role: keyof typeof RANK) => !!user && RANK[user.role] >= RANK[role]
  return { user, token: current?.token ?? null, can, isAdmin: can('admin'), isManager: can('manager') }
}
