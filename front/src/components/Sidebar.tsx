import { useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router'
import { FiChevronDown, FiChevronsLeft, FiChevronsRight, FiEdit, FiGrid, FiSettings, FiUsers } from 'react-icons/fi'
import { useAuth } from '../lib/auth'
import { pageIcon } from '../lib/icons'
import { APP_NAME } from '../lib/config'
import { usePages } from '../hooks/GET/usePages'
import { ancestorSlugs, buildTree, groupByModule } from '../lib/pageTree'
import { useTheme } from '../hooks/LOCAL/useTheme'
import { useShortcuts } from '../hooks/LOCAL/useShortcuts'
import { useLocale } from '../hooks/LOCAL/useLocale'

// desktop: fixed left sidebar (collapsible with ` or Space); phones get MobileNav instead
export default function Sidebar() {
  const { isAdmin } = useAuth()
  const { t } = useLocale()
  const { toggleTheme } = useTheme()
  const { data: pages } = usePages()
  const location = useLocation()
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('sidebar-collapsed') === 'true')

  const toggle = () =>
    setCollapsed((v) => {
      localStorage.setItem('sidebar-collapsed', String(!v))
      return !v
    })
  useShortcuts({ '`': toggle, ' ': toggle, 'ctrl+j': toggleTheme })

  // categories folded by hand, remembered per browser
  const [folded, setFolded] = useState(() => {
    try {
      return new Set<string>(JSON.parse(localStorage.getItem('sidebar-folded') ?? '[]'))
    } catch {
      return new Set<string>()
    }
  })
  const fold = (key: string) =>
    setFolded((old) => {
      const next = new Set(old)
      if (!next.delete(key)) next.add(key)
      localStorage.setItem('sidebar-folded', JSON.stringify([...next]))
      return next
    })

  // a category: its heading folds and unfolds it. Folded, it shows how many items hide inside and a dot
  // when the open screen is one of them. The icon-only sidebar ignores folding (no headings there).
  const group = (key: string, title: string, count: number, hasActive: boolean, items: ReactNode) => {
    const isFolded = folded.has(key)
    return (
      <div key={key} className={`side-group ${isFolded ? 'is-folded' : ''}`}>
        <button type="button" className="side-heading" aria-expanded={!isFolded} onClick={() => fold(key)}
          title={isFolded ? `Show ${title}` : `Hide ${title}`}>
          <span className="side-heading-text">{title}</span>
          {isFolded && <span className={`side-heading-count ${hasActive ? 'has-active' : ''}`}>{count}</span>}
          <FiChevronDown className="side-heading-caret" aria-hidden />
        </button>
        <div className="side-group-body">
          <div>{items}</div>
        </div>
      </div>
    )
  }

  // only top-level pages, grouped by module in the order the server sends them. Sub-pages (at any depth) open
  // from their page's screen, which lists them and shows breadcrumbs; the top page stays lit while inside it.
  const modules = groupByModule(buildTree(pages ?? []))
  const current = location.pathname.match(/^\/app\/([^/]+)/)?.[1]
  const above = new Set(current && pages ? ancestorSlugs(pages, current) : [])

  const link = (to: string, label: string, icon: ReactNode, extra?: ReactNode, inside = false) => (
    <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => `side-link ${isActive || inside ? 'active' : ''}`} title={label}>
      <span className="side-icon">{icon}</span>
      <span className="side-label">{label}</span>
      {extra}
    </NavLink>
  )

  return (
    <>
      <nav className={`side ${collapsed ? 'is-collapsed' : ''}`} aria-label="Main">
        {/* the whole header is the collapse/expand button; collapsed, the logo turns into the chevron on hover */}
        <button type="button" className="side-brand" onClick={toggle} aria-label={t('menu.toggle')} title={`${t('menu.toggle')} (\` / Space)`}>
          <span className="side-logo" aria-hidden>
            <span className="side-logo-letter">{APP_NAME.slice(0, 1).toUpperCase()}</span>
            <FiChevronsRight className="side-logo-expand" />
          </span>
          <span className="side-label side-brand-name">{APP_NAME}</span>
          <span className="side-collapse side-label" aria-hidden>
            <FiChevronsLeft />
          </span>
        </button>

        <div className="side-scroll">
          {link('/', t('menu.launchpad'), <FiGrid />)}

          {modules.map(({ module, nodes }) =>
            group(
              `m:${module}`,
              module || 'General',
              nodes.length,
              nodes.some(({ page }) => page.slug === current || above.has(page.slug)),
              nodes.map(({ page, children }) =>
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
              ),
            ),
          )}

          {isAdmin &&
            group(
              'admin',
              t('menu.admin'),
              2,
              /^\/(builder|users)/.test(location.pathname),
              <>
                {link('/builder', t('menu.builder'), <FiEdit />)}
                {link('/users', t('menu.users'), <FiUsers />)}
              </>,
            )}
        </div>

        <div className="side-foot">
          {link('/settings', t('menu.settings'), <FiSettings />)}
        </div>
      </nav>
    </>
  )
}
