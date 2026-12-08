import type { ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router'
import { FiEdit, FiGrid, FiSettings, FiUsers } from 'react-icons/fi'
import { useAuth } from '../lib/auth'
import { pageIcon } from '../lib/icons'
import { usePages } from '../hooks/GET/usePages'
import { ancestorSlugs, buildTree, groupByModule } from '../lib/pageTree'
import { useLocale } from '../hooks/LOCAL/useLocale'
import { useFlipMenu } from '../hooks/LOCAL/useFlipMenu'

type Item = { href: string; label: string; icon: ReactNode }

// phones (same as the django-react template): a floating glass bar at the bottom with
// Launchpad + Settings, and one rotating slot with the top-level pages (and Builder / Users for admins)
export default function MobileNav() {
  const { isAdmin } = useAuth()
  const { t } = useLocale()
  const { pathname } = useLocation()
  const { data: pages } = usePages()

  const roots: Item[] = groupByModule(buildTree(pages ?? [])).flatMap((m) => m.nodes).map(({ page }) => ({ href: `/app/${page.slug}`, label: page.title, icon: pageIcon(page.icon) }))
  const admin: Item[] = isAdmin
    ? [
        { href: '/builder', label: t('menu.builder'), icon: <FiEdit /> },
        { href: '/users', label: t('menu.users'), icon: <FiUsers /> },
      ]
    : []
  const flipItems = [...roots, ...admin]

  // which flip item the current screen belongs to: a sub-page or record keeps its top-level page lit
  const slug = pathname.match(/^\/app\/([^/]+)/)?.[1]
  const top = slug && pages ? ([slug, ...ancestorSlugs(pages, slug)].find((s) => roots.some((r) => r.href === `/app/${s}`)) ?? null) : null
  const active = top ? `/app/${top}` : (admin.find((a) => pathname.startsWith(a.href))?.href ?? null)
  const flip = useFlipMenu(
    flipItems.map((i) => i.href),
    active,
  )

  const link = (item: Item, className = '', extra?: object) => (
    <NavLink
      key={item.href}
      to={item.href}
      end={item.href === '/'}
      className={({ isActive }) => `mnav-item ${className} ${isActive || item.href === active ? 'active' : ''}`}
      title={item.label}
      aria-label={item.label}
      {...extra}
    >
      <span className="mnav-icon">{item.icon}</span>
    </NavLink>
  )

  return (
    <nav className="mnav" aria-label="Main">
      {link({ href: '/', label: t('menu.launchpad'), icon: <FiGrid /> })}
      {flipItems.filter((i) => flip.isShowing(i.href)).map((i) => link(i, flip.className, flip.bind(i.href)))}
      {link({ href: '/settings', label: t('menu.settings'), icon: <FiSettings /> })}
    </nav>
  )
}
