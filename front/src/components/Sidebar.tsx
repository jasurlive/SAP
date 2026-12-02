import { useState, type ReactNode } from 'react'
import { NavLink, useNavigate } from 'react-router'
import { FiChevronsLeft, FiChevronsRight, FiEdit, FiGrid, FiLogOut, FiSettings, FiUsers } from 'react-icons/fi'
import { clearSession, useAuth } from '../lib/auth'
import { pageIcon } from '../lib/icons'
import { APP_NAME } from '../lib/config'
import { usePages } from '../hooks/GET/usePages'
import { useTheme } from '../hooks/LOCAL/useTheme'
import { useShortcuts } from '../hooks/LOCAL/useShortcuts'
import { useLocale } from '../hooks/LOCAL/useLocale'

// desktop: fixed left sidebar (collapsible with `); phones: a drawer opened from the top bar
export default function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { user, isAdmin } = useAuth()
  const { t } = useLocale()
  const { toggleTheme } = useTheme()
  const navigate = useNavigate()
  const { data: pages } = usePages()
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('sidebar-collapsed') === 'true')

  const toggle = () =>
    setCollapsed((v) => {
      localStorage.setItem('sidebar-collapsed', String(!v))
      return !v
    })
  useShortcuts({ '`': toggle, 'ctrl+j': toggleTheme })

  // pages grouped by module, in the order the server sends them (module, position, title)
  const modules = new Map<string, NonNullable<typeof pages>>()
  for (const page of pages ?? []) {
    const name = page.module || 'General'
    modules.set(name, [...(modules.get(name) ?? []), page])
  }

  const logout = () => {
    clearSession()
    navigate('/login')
  }

  const link = (to: string, label: string, icon: ReactNode, extra?: ReactNode) => (
    <NavLink to={to} end={to === '/'} className="side-link" title={label}>
      <span className="side-icon">{icon}</span>
      <span className="side-label">{label}</span>
      {extra}
    </NavLink>
  )

  return (
    <>
      <div className={`side-backdrop ${open ? 'is-open' : ''}`} onClick={onClose} aria-hidden />
      <nav className={`side ${collapsed ? 'is-collapsed' : ''} ${open ? 'is-open' : ''}`} aria-label="Main">
        <div className="side-brand">
          <span className="side-logo" aria-hidden>
            {APP_NAME.slice(0, 1)}
          </span>
          <span className="side-label side-brand-name">{APP_NAME}</span>
          <button type="button" className="ui-icon-btn side-collapse" onClick={toggle} aria-label={t('menu.toggle')} title={t('menu.toggle')}>
            {collapsed ? <FiChevronsRight /> : <FiChevronsLeft />}
          </button>
        </div>

        <div className="side-scroll">
          {link('/', t('menu.launchpad'), <FiGrid />)}

          {[...modules.entries()].map(([module, list]) => (
            <div key={module} className="side-group">
              <p className="side-heading">{module}</p>
              {list.map((page) =>
                link(
                  `/app/${page.slug}`,
                  page.title,
                  pageIcon(page.icon),
                  !page.is_published && <span className="ui-badge is-muted side-label">draft</span>,
                ),
              )}
            </div>
          ))}

          {isAdmin && (
            <div className="side-group">
              <p className="side-heading">{t('menu.admin')}</p>
              {link('/builder', t('menu.builder'), <FiEdit />)}
              {link('/users', t('menu.users'), <FiUsers />)}
            </div>
          )}
        </div>

        <div className="side-foot">
          {link('/settings', t('menu.settings'), <FiSettings />)}
          <div className="side-user">
            <span className="ui-avatar" aria-hidden>
              {(user?.display_name ?? '?').slice(0, 1).toUpperCase()}
            </span>
            <span className="side-label side-user-text">
              <strong>{user?.display_name}</strong>
              <small>{user?.role}</small>
            </span>
            <button type="button" className="ui-icon-btn side-label" onClick={logout} aria-label={t('menu.logout')} title={t('menu.logout')}>
              <FiLogOut />
            </button>
          </div>
        </div>
      </nav>
    </>
  )
}
