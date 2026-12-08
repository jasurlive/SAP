import { useState, type FormEvent } from 'react'
import { FiPlus, FiSearch } from 'react-icons/fi'
import { useGet, type Paginated } from '../hooks/GET/useGet'
import { api, errorText, fieldErrors } from '../lib/api'
import { updateUser, useAuth } from '../lib/auth'
import { timeAgo } from '../lib/format'
import type { Meta, Role, User } from '../lib/types'
import Modal from '../shared/Modal'
import { ErrorState, Skeleton } from '../shared/States'

const ROLE_HELP: Record<Role, string> = {
  admin: 'Everything, including the page builder and users.',
  manager: 'Edits, deletes and approves any record.',
  member: 'Creates records and edits their own open ones.',
  viewer: 'Reads everything, changes nothing.',
}

export default function Users() {
  const [search, setSearch] = useState('')
  const [editing, setEditing] = useState<User | 'new' | null>(null)
  const users = useGet<Paginated<User>>(`/users/?page_size=200${search ? `&search=${encodeURIComponent(search)}` : ''}`)
  const meta = useGet<Meta>('/meta/')
  const roles = meta.data?.accounts.roles ?? []

  return (
    <div className="page-container">
      <header className="page-head">
        <div className="ui-grow">
          <h1 className="page-title">Users</h1>
          <p className="ui-muted">Who can sign in and what their role lets them do.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setEditing('new')}>
          <FiPlus /> New user
        </button>
      </header>

      <div className="ui-toolbar">
        <div className="ui-search-box ui-search">
          <FiSearch aria-hidden />
          <input className="ui-control" type="search" placeholder="Search name, username, email…" aria-label="Search users" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
      </div>

      {users.error ? (
        <ErrorState message={users.error} onRetry={users.retry} />
      ) : !users.data ? (
        <Skeleton rows={6} height="2.4rem" />
      ) : (
        <div className="ui-table-wrap">
          <table className="ui-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Username</th>
                <th>Email</th>
                <th>Role</th>
                <th>Status</th>
                <th>Last sign-in</th>
              </tr>
            </thead>
            <tbody>
              {users.data.results.map((u) => (
                <tr key={u.id} className="is-clickable" onClick={() => setEditing(u)}>
                  <td>
                    <span className="ui-avatar">{u.display_name.slice(0, 1).toUpperCase()}</span>
                    {u.display_name}
                  </td>
                  <td className="mono">{u.username}</td>
                  <td>{u.email}</td>
                  <td>
                    <span className="ui-badge">{u.role}</span>
                  </td>
                  <td>{u.is_active ? 'Active' : <span className="ui-badge is-muted">deactivated</span>}</td>
                  <td className="ui-muted">{u.last_login ? timeAgo(u.last_login) : 'never'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={editing !== null} onClose={() => setEditing(null)} title={editing === 'new' ? 'New user' : 'Edit user'}>
        {editing !== null && (
          <UserForm
            user={editing === 'new' ? null : editing}
            roles={roles}
            simplePasswords={meta.data?.accounts.simple_passwords ?? false}
            minLength={meta.data?.accounts.password_min_length ?? 8}
            onDone={() => {
              setEditing(null)
              users.retry()
            }}
            onCancel={() => setEditing(null)}
          />
        )}
      </Modal>
    </div>
  )
}

function UserForm({ user, roles, simplePasswords, minLength, onDone, onCancel }: {
  user: User | null
  roles: { value: string; label: string }[]
  simplePasswords: boolean
  minLength: number
  onDone: () => void
  onCancel: () => void
}) {
  const { user: me } = useAuth()
  const isMe = user?.id === me?.id
  const [v, setV] = useState({
    username: user?.username ?? '',
    first_name: user?.first_name ?? '',
    last_name: user?.last_name ?? '',
    email: user?.email ?? '',
    role: user?.role ?? ('member' as Role),
    is_active: user?.is_active ?? true,
    password: '',
  })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (key: keyof typeof v, value: string | boolean) => setV((old) => ({ ...old, [key]: value }))

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setErrors({})
    setError(null)
    const body: Record<string, unknown> = { ...v }
    if (!v.password) delete body.password
    try {
      const saved = user ? await api.patch<User>(`/users/${user.id}/`, body) : await api.post<User>('/users/', body)
      if (saved.id === me?.id) updateUser(saved) // the sidebar shows the new name at once
      onDone()
    } catch (err) {
      setErrors(fieldErrors(err))
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const err = (key: string) => errors[key] && <small className="dform-error">{errors[key]}</small>

  return (
    <form className="ui-form" onSubmit={submit} noValidate>
      {error && <p className="ui-form-error">{error}</p>}
      <div className="ui-form-row">
        <label className="ui-field">
          <span>First name</span>
          <input className="ui-control" maxLength={150} value={v.first_name} onChange={(e) => set('first_name', e.target.value)} />
        </label>
        <label className="ui-field">
          <span>Last name</span>
          <input className="ui-control" maxLength={150} value={v.last_name} onChange={(e) => set('last_name', e.target.value)} />
        </label>
      </div>
      <div className="ui-form-row">
        <label className="ui-field">
          <span>Username *</span>
          <input className="ui-control" required maxLength={150} autoComplete="off" value={v.username} onChange={(e) => set('username', e.target.value)} />
          {err('username')}
        </label>
        <label className="ui-field">
          <span>Email</span>
          <input className="ui-control" type="email" value={v.email} onChange={(e) => set('email', e.target.value)} />
          {err('email')}
        </label>
      </div>
      <label className="ui-field">
        <span>Role</span>
        <select className="ui-control" value={v.role} disabled={isMe} onChange={(e) => set('role', e.target.value)}>
          {roles.map((r) => (
            <option key={r.value} value={r.value}>
              {r.label}
            </option>
          ))}
        </select>
        <small className="ui-hint">{isMe ? "You can't change your own role." : ROLE_HELP[v.role]}</small>
        {err('role')}
      </label>
      <label className="ui-field">
        <span>{user ? 'New password (leave empty to keep)' : 'Password *'}</span>
        <input className="ui-control" type="password" autoComplete="new-password" value={v.password} onChange={(e) => set('password', e.target.value)} />
        <small className="ui-hint">
          {simplePasswords ? 'Any password is allowed (SIMPLE_PASSWORDS is on).' : `At least ${minLength} characters, not too common, not only digits.`}
        </small>
        {err('password')}
      </label>
      {user && !isMe && (
        <label className="ui-check">
          <input type="checkbox" checked={v.is_active} onChange={(e) => set('is_active', e.target.checked)} />
          Active (deactivated users can't sign in; their history stays)
        </label>
      )}
      <div className="ui-form-actions">
        <button type="button" className="btn" onClick={onCancel}>
          Cancel
        </button>
        <button className="btn btn-primary" disabled={busy || !v.username}>
          {busy ? 'Saving…' : user ? 'Save' : 'Create user'}
        </button>
      </div>
    </form>
  )
}
