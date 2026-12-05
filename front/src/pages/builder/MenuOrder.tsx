import { useState, type DragEvent } from 'react'
import { FiArrowDown, FiArrowUp, FiMove } from 'react-icons/fi'
import { api, errorText } from '../../lib/api'
import { pageIcon } from '../../lib/icons'
import type { PageDef } from '../../lib/types'
import { refreshPages } from '../../hooks/GET/usePages'

type Group = { module: string; pages: PageDef[] }

// pages grouped by module in menu order: a module sits where its first page is (same as the sidebar)
const groupPages = (pages: PageDef[]): Group[] => {
  const groups: Group[] = []
  for (const page of pages) {
    const group = groups.find((g) => g.module === page.module)
    if (group) group.pages.push(page)
    else groups.push({ module: page.module, pages: [page] })
  }
  return groups
}

const move = <T,>(list: T[], from: number, to: number) => {
  const next = [...list]
  const [item] = next.splice(from, 1)
  next.splice(to, 0, item)
  return next
}

// the sidebar and launchpad order: categories (modules) and the pages inside them. Saves on every change.
export default function MenuOrder({ pages }: { pages: PageDef[] }) {
  const [groups, setGroups] = useState(() => groupPages(pages))
  const [dragging, setDragging] = useState<string | null>(null) // page slug
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function save(next: Group[]) {
    const before = groups
    setGroups(next)
    setSaving(true)
    setError(null)
    try {
      await api.post('/pages/reorder/', { order: next.flatMap((g) => g.pages.map((p) => p.slug)) })
      refreshPages()
    } catch (err) {
      setGroups(before)
      setError(errorText(err))
    } finally {
      setSaving(false)
    }
  }

  const moveGroup = (from: number, to: number) => save(move(groups, from, to))
  const movePage = (gi: number, from: number, to: number) =>
    save(groups.map((g, i) => (i === gi ? { ...g, pages: move(g.pages, from, to) } : g)))

  const onDrop = (e: DragEvent, gi: number, target: number) => {
    e.preventDefault()
    const from = groups[gi].pages.findIndex((p) => p.slug === dragging)
    setDragging(null)
    if (from >= 0 && from !== target) movePage(gi, from, target)
  }

  return (
    <div className="menu-order">
      <p className="ui-muted">
        Drag pages, or use the arrows. A page's category is its <em>Module</em> in page settings.
        {saving && ' Saving…'}
      </p>
      {error && <p className="dform-error" role="alert">{error}</p>}
      {groups.map((group, gi) => (
        <section key={group.module || '_'} className="menu-order-group" aria-label={group.module || 'General'}>
          <header className="menu-order-head">
            <h3>{group.module || 'General'}</h3>
            <button type="button" className="ui-icon-btn" aria-label={`Move ${group.module || 'General'} up`} title="Move category up"
              disabled={gi === 0 || saving} onClick={() => moveGroup(gi, gi - 1)}>
              <FiArrowUp />
            </button>
            <button type="button" className="ui-icon-btn" aria-label={`Move ${group.module || 'General'} down`} title="Move category down"
              disabled={gi === groups.length - 1 || saving} onClick={() => moveGroup(gi, gi + 1)}>
              <FiArrowDown />
            </button>
          </header>
          <ul className="field-list">
            {group.pages.map((page, pi) => {
              // a page can only be dropped inside its own category
              const sameGroup = group.pages.some((p) => p.slug === dragging)
              return (
                <li
                  key={page.slug}
                  className={`field-row ${dragging === page.slug ? 'is-dragging' : ''}`}
                  draggable={!saving}
                  onDragStart={() => setDragging(page.slug)}
                  onDragEnd={() => setDragging(null)}
                  onDragOver={(e) => sameGroup && e.preventDefault()}
                  onDrop={(e) => onDrop(e, gi, pi)}
                >
                  <FiMove className="drag-handle" aria-hidden />
                  <span className="page-icon is-small">{pageIcon(page.icon)}</span>
                  <span className="ui-grow">{page.title}</span>
                  <button type="button" className="ui-icon-btn" aria-label={`Move ${page.title} up`} disabled={pi === 0 || saving}
                    onClick={() => movePage(gi, pi, pi - 1)}>
                    <FiArrowUp />
                  </button>
                  <button type="button" className="ui-icon-btn" aria-label={`Move ${page.title} down`} disabled={pi === group.pages.length - 1 || saving}
                    onClick={() => movePage(gi, pi, pi + 1)}>
                    <FiArrowDown />
                  </button>
                </li>
              )
            })}
          </ul>
        </section>
      ))}
    </div>
  )
}
