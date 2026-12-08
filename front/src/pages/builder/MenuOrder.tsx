import { useState, type CSSProperties, type DragEvent } from 'react'
import { FiArrowDown, FiArrowUp, FiMove } from 'react-icons/fi'
import { api, errorText } from '../../lib/api'
import { pageIcon } from '../../lib/icons'
import { buildTree, flatten, groupByModule, type PageNode } from '../../lib/pageTree'
import type { PageDef } from '../../lib/types'
import { refreshPages } from '../../hooks/GET/usePages'

type Node = PageNode<PageDef>
type Group = { module: string; nodes: Node[] }

const move = <T,>(list: T[], from: number, to: number) => {
  const next = [...list]
  const [item] = next.splice(from, 1)
  next.splice(to, 0, item)
  return next
}

// every page once, depth-first: modules in order, each page before the pages inside it
const fullOrder = (groups: Group[]) => groups.flatMap((g) => flatten(g.nodes)).map((n) => n.page.slug)

// the sidebar and launchpad order: categories (modules), the pages in them and the sub-pages inside pages
// (at any depth). A page moves among its siblings and takes its sub-pages along. Saves on every change.
export default function MenuOrder({ pages }: { pages: PageDef[] }) {
  const [order, setOrder] = useState(() => pages.map((p) => p.slug))
  const [dragging, setDragging] = useState<string | null>(null) // page slug
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const bySlug = new Map(pages.map((p) => [p.slug, p]))
  const groups = groupByModule(buildTree(order.map((s) => bySlug.get(s)!).filter(Boolean)))

  async function save(next: string[]) {
    const before = order
    setOrder(next)
    setSaving(true)
    setError(null)
    try {
      await api.post('/pages/reorder/', { order: next })
      refreshPages()
    } catch (err) {
      setOrder(before)
      setError(errorText(err))
    } finally {
      setSaving(false)
    }
  }

  const moveGroup = (from: number, to: number) => save(fullOrder(move(groups, from, to)))

  // siblings and their sub-pages sit together in the depth-first order: put them back there in the new order
  function moveSibling(siblings: Node[], from: number, to: number) {
    const block = move(siblings, from, to).flatMap((n) => flatten([n]).map((x) => x.page.slug))
    const inBlock = new Set(block)
    const current = fullOrder(groups)
    const start = current.findIndex((s) => inBlock.has(s))
    const rest = current.filter((s) => !inBlock.has(s))
    save([...rest.slice(0, start), ...block, ...rest.slice(start)])
  }

  const onDrop = (e: DragEvent, siblings: Node[], target: number) => {
    e.preventDefault()
    const from = siblings.findIndex((n) => n.page.slug === dragging)
    setDragging(null)
    if (from >= 0 && from !== target) moveSibling(siblings, from, target)
  }

  const list = (siblings: Node[]) => (
    <ul className="field-list menu-order-list">
      {siblings.map((node, i) => {
        const page = node.page
        // a page can only be dropped among its own siblings
        const sameLevel = siblings.some((n) => n.page.slug === dragging)
        return (
          <li key={page.slug} className="menu-order-node" style={{ '--depth': node.depth } as CSSProperties}>
            <div
              className={`field-row ${dragging === page.slug ? 'is-dragging' : ''}`}
              draggable={!saving}
              onDragStart={(e) => {
                e.stopPropagation()
                setDragging(page.slug)
              }}
              onDragEnd={() => setDragging(null)}
              onDragOver={(e) => sameLevel && e.preventDefault()}
              onDrop={(e) => onDrop(e, siblings, i)}
            >
              <FiMove className="drag-handle" aria-hidden />
              <span className="page-icon is-small">{pageIcon(page.icon)}</span>
              <span className="ui-grow">
                {page.title}
                {node.children.length > 0 && <small className="ui-muted"> · {node.children.length} inside</small>}
              </span>
              <button type="button" className="ui-icon-btn" aria-label={`Move ${page.title} up`} disabled={i === 0 || saving}
                onClick={() => moveSibling(siblings, i, i - 1)}>
                <FiArrowUp />
              </button>
              <button type="button" className="ui-icon-btn" aria-label={`Move ${page.title} down`} disabled={i === siblings.length - 1 || saving}
                onClick={() => moveSibling(siblings, i, i + 1)}>
                <FiArrowDown />
              </button>
            </div>
            {node.children.length > 0 && list(node.children)}
          </li>
        )
      })}
    </ul>
  )

  return (
    <div className="menu-order">
      <p className="ui-muted">
        Drag pages, or use the arrows. A page's category is its <em>Module</em>, and a sub-page moves among the pages
        next to it, inside the same page. Pick where a page sits with <em>Inside page</em> in its settings.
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
          {list(group.nodes)}
        </section>
      ))}
    </div>
  )
}
