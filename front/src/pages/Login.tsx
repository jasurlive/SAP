import { useState, type FormEvent } from 'react'
import { Navigate, useLocation } from 'react-router'
import { api, errorText } from '../lib/api'
import { setSession, useAuth } from '../lib/auth'
import { APP_NAME } from '../lib/config'
import type { User } from '../lib/types'
import { useLocale } from '../hooks/LOCAL/useLocale'

export default function Login() {
  const { user } = useAuth()
  const { t } = useLocale()
  const location = useLocation()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const from = (location.state as { from?: string } | null)?.from
  if (user) return <Navigate to={from && from !== '/login' ? from : '/'} replace />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const res = await api.post<{ token: string; user: User }>('/auth/login/', { username: username.trim(), password })
      setSession({ token: res.token, user: res.user }) // re-render redirects
    } catch (err) {
      setError(errorText(err))
      setBusy(false)
    }
  }

  return (
    <div className="login">
      <form className="login-card ui-form" onSubmit={submit} noValidate>
        <div className="login-brand">
          <span className="side-logo" aria-hidden>
            {APP_NAME.slice(0, 1)}
          </span>
          <span>{APP_NAME}</span>
        </div>
        <div>
          <h1 className="page-title">{t('auth.title')}</h1>
          <p className="ui-muted">{from ? t('auth.expired') : t('auth.subtitle')}</p>
        </div>
        {error && (
          <p className="ui-form-error" role="alert">
            {error}
          </p>
        )}
        <label className="ui-field">
          <span>{t('auth.username')}</span>
          <input className="ui-control" autoComplete="username" autoFocus required value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label className="ui-field">
          <span>{t('auth.password')}</span>
          <input className="ui-control" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button className="btn btn-primary login-submit" disabled={busy || !username || !password}>
          {busy ? '…' : t('auth.submit')}
        </button>
      </form>
    </div>
  )
}
