import { useState, type ReactNode } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router'
import { FiChevronsLeft, FiChevronsRight, FiEdit, FiGrid, FiLogOut, FiSettings, FiUsers } from 'react-icons/fi'
import { clearSession, useAuth } from '../lib/auth'
import { pageIcon } from '../lib/icons'
import { APP_NAME } from '../lib/config'
import { usePages } from '../hooks/GET/usePages'
import { ancestorSlugs, buildTree, groupByModule } from '../lib/pageTree'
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
  const location = useLocation()
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('sidebar-collapsed') === 'true')

  const toggle = () =>
    setCollapsed((v) => {
      localStorage.setItem('sidebar-collapsed', String(!v))
      return !v
    })
  useShortcuts({ '`': toggle, 'ctrl+j': toggleTheme })

  // only top-level pages, grouped by module in the order the server sends them. Sub-pages (at any depth) open
  // from their page's screen, which lists them and shows breadcrumbs; the top page stays lit while inside it.
  const modules = groupByModule(buildTree(pages ?? []))
  const current = location.pathname.match(/^\/app\/([^/]+)/)?.[1]
  const above = new Set(current && pages ? ancestorSlugs(pages, current) : [])

  const logout = () => {
    clearSession()
    navigate('/login')
  }

  const link = (to: string, label: string, icon: ReactNode, extra?: ReactNode, inside = false) => (
    <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => `side-link ${isActive || inside ? 'active' : ''}`} title={label}>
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

          {modules.map(({ module, nodes }) => (
            <div key={module || '_'} className="side-group">
              <p className="side-heading">{module || 'General'}</p>
              {nodes.map(({ page, children }) =>
                link(
                  `/app/${page.slug}`,
                  page.title,
                  pageIcon(page.icon),
                  <>
                    {!page.is_published && <span className="side-draft side-label" title="Draft: only admins see it" aria-label="draft" />}
                    {children.length > 0 && (
                      <span className="side-count side-label" title={`${children.length} page${children.length === 1 ? '' : 's'} inside`}>
                        {children.length}
                      </span>
                    )}
                  </>,
                  above.has(page.slug),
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
