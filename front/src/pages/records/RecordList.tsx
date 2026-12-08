import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { FiArrowDown, FiArrowUp, FiChevronRight, FiDownload, FiEdit, FiPlus, FiSearch, FiX } from 'react-icons/fi'
import { useGet, type Paginated } from '../../hooks/GET/useGet'
import { usePage } from '../../hooks/GET/usePages'
import { useShortcuts } from '../../hooks/LOCAL/useShortcuts'
import { useLocale } from '../../hooks/LOCAL/useLocale'
import { download, errorText } from '../../lib/api'
import { displayValue, isNumeric } from '../../lib/fields'
import { pageIcon } from '../../lib/icons'
import { formatDate, timeAgo } from '../../lib/format'
import type { RecordRow } from '../../lib/types'
import { EmptyState, ErrorState, Skeleton } from '../../shared/States'
import StatusBadge from '../../shared/StatusBadge'
import NotFound from '../NotFound'

const MAX_COLUMNS = 8

export default function RecordList() {
  const { slug = '' } = useParams()
  const navigate = useNavigate()
  const { t } = useLocale()
  const [params, setParams] = useSearchParams()
  const page = usePage(slug)
  const searchRef = useRef<HTMLInputElement>(null)
  const [search, setSearch] = useState(params.get('search') ?? '')
  const [exportError, setExportError] = useState<string | null>(null)

  // the URL holds the filters, so a filtered list can be bookmarked or shared
  const setParam = (name: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(name, value)
    else next.delete(name)
    if (name !== 'page') next.delete('page')
    setParams(next, { replace: true })
  }

  // typing waits 300 ms before it becomes a request
  useEffect(() => {
    const timer = setTimeout(() => {
      if ((params.get('search') ?? '') !== search) setParam('search', search)
    }, 300)
    return () => clearTimeout(timer)
  }, [search]) // eslint-disable-line react-hooks/exhaustive-deps

  const query = params.toString()
  const records = useGet<Paginated<RecordRow>>(`/pages/${slug}/records/${query ? `?${query}` : ''}`)

  useShortcuts({
    '/': () => searchRef.current?.focus(),
    n: () => page.data?.permissions.can_create && navigate(`/app/${slug}/new`),
  })

  if (page.error) return page.status === 404 ? <NotFound /> : (
    <div className="page-container"><ErrorState message={page.error} onRetry={page.retry} /></div>
  )
  if (!page.data) return <div className="page-container"><Skeleton rows={8} height="2.2rem" /></div>

  const def = page.data
  const fields = def.fields ?? []
  const columns = fields.filter((f) => f.show_in_list && f.key !== def.title_field).slice(0, MAX_COLUMNS)
  const titleField = fields.find((f) => f.key === def.title_field)
  const ordering = params.get('ordering') ?? '-number'
  const pageNo = Number(params.get('page') ?? 1)
  const personField = fields.find((f) => f.type === 'user')
  const statusFilters = [{ value: '', label: 'All' }, ...(def.workflow?.statuses ?? []).map((s) => ({ value: s.key, label: s.label }))]

  const sortBy = (name: string) => setParam('ordering', ordering === name ? `-${name}` : ordering === `-${name}` ? '' : name)
  const sortIcon = (name: string) => (ordering === name ? <FiArrowUp /> : ordering === `-${name}` ? <FiArrowDown /> : null)
  const header = (name: string, label: string, numeric = false) => (
    <th key={name} className={numeric ? 'is-num' : undefined} aria-sort={ordering === name ? 'ascending' : ordering === `-${name}` ? 'descending' : undefined}>
      <button type="button" className="th-sort" onClick={() => sortBy(name)}>
        {label} {sortIcon(name)}
      </button>
    </th>
  )

  async function exportCsv() {
    setExportError(null)
    const filters = new URLSearchParams(params)
    filters.delete('page')
    try {
      await download(`/pages/${slug}/records/export/?${filters}`, `${slug}.csv`)
    } catch (err) {
      setExportError(errorText(err))
    }
  }

  const data = records.data
  const pages = data ? Math.max(1, Math.ceil(data.count / 25)) : 1
  const filtered = !!(params.get('search') || params.get('status') || params.get('mine') || params.get('parent') || [...params.keys()].some((k) => k.startsWith('field.')))
  // a parent link to this same page nests records in records: the list can show the top level only
  const selfNesting = fields.some((f) => f.is_parent_link && f.reference_page === slug)
  const insideId = params.get('parent') && params.get('parent') !== 'none' ? params.get('parent') : null

  return (
    <div className="page-container">
      <header className="page-head">
        <span className="page-icon">{pageIcon(def.icon)}</span>
        <div className="ui-grow">
          {!!def.ancestors?.length && (
            <nav className="crumbs" aria-label="Inside">
              {def.ancestors.map((a) => (
                <Link key={a.slug} to={`/app/${a.slug}`} className="ui-link">
                  {a.title}
                </Link>
              ))}
            </nav>
          )}
          <h1 className="page-title">
            {def.title} {!def.is_published && <span className="ui-badge is-muted">unpublished</span>}
          </h1>
          {def.description && <p className="ui-muted">{def.description}</p>}
        </div>
        {def.permissions.can_design && (
          <>
            <Link to={`/builder?parent=${slug}`} className="btn" title={`New page inside ${def.title}`}>
              <FiPlus /> Sub-page
            </Link>
            <Link to={`/builder/${slug}`} className="btn">
              <FiEdit /> Design
            </Link>
          </>
        )}
        {def.permissions.can_create && (
          <Link to={`/app/${slug}/new`} className="btn btn-primary" aria-keyshortcuts="n">
            <FiPlus /> {t('common.new')}
          </Link>
        )}
      </header>

      {/* the pages inside this one: the sidebar lists top-level pages only, sub-pages open from here */}
      {!!def.children?.length && (
        <section className="subpages" aria-label={`Pages inside ${def.title}`}>
          <h2 className="card-title">
            Pages inside <span className="ui-muted">· {def.children.length}</span>
          </h2>
          <nav className="subpage-grid">
            {def.children.map((c) => (
              <Link key={c.slug} to={`/app/${c.slug}`} className="subpage" title={c.description || c.title}>
                <span className="page-icon is-small">{pageIcon(c.icon)}</span>
                <span className="ui-grow subpage-text">
                  <strong>{c.title}</strong>
                  <small className="ui-muted">
                    {c.record_count} record{c.record_count === 1 ? '' : 's'}
                    {!c.is_published && ' · unpublished'}
                  </small>
                </span>
                {c.child_count > 0 && (
                  <span className="subpage-more" title={`${c.child_count} page${c.child_count === 1 ? '' : 's'} inside`}>
                    {c.child_count} <FiChevronRight aria-hidden />
                  </span>
                )}
              </Link>
            ))}
          </nav>
        </section>
      )}

      <div className="ui-toolbar">
        <div className="ui-search-box ui-search">
          <FiSearch aria-hidden />
          <input ref={searchRef} className="ui-control" type="search" placeholder={`${t('common.search')}  /`} aria-label="Search records"
            value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        {def.workflow_enabled && (
          <div className="ui-segmented" role="group" aria-label="Status">
            {statusFilters.map((s) => (
              <button key={s.value} type="button" aria-pressed={(params.get('status') ?? '') === s.value} onClick={() => setParam('status', s.value)}>
                {s.label}
              </button>
            ))}
          </div>
        )}
        {selfNesting && !insideId && (
          <label className="ui-check">
            <input type="checkbox" checked={params.get('parent') === 'none'} onChange={(e) => setParam('parent', e.target.checked ? 'none' : '')} />
            Top level only
          </label>
        )}
        {insideId && (
          <button type="button" className="ui-badge filter-chip" onClick={() => setParam('parent', '')} title="Show all records">
            Inside record #{insideId} <FiX aria-label="clear" />
          </button>
        )}
        <label className="ui-check">
          <input type="checkbox" checked={params.get('mine') === 'true'} onChange={(e) => setParam('mine', e.target.checked ? 'true' : '')} />
          Mine only
        </label>
        {personField && (
          <label className="ui-check">
            <input type="checkbox" checked={params.get(`field.${personField.key}`) === 'me'}
              onChange={(e) => setParam(`field.${personField.key}`, e.target.checked ? 'me' : '')} />
            {personField.label}: me
          </label>
        )}
        <button type="button" className="btn ui-toolbar-end" onClick={exportCsv}>
          <FiDownload /> {t('common.export')}
        </button>
      </div>
      {exportError && <p className="ui-form-error">{exportError}</p>}

      {records.error ? (
        <ErrorState message={records.error} onRetry={records.retry} />
      ) : !data ? (
        <Skeleton rows={8} height="2.2rem" />
      ) : data.count === 0 ? (
        <EmptyState
          title={filtered ? 'No records match' : 'No records yet'}
          text={filtered ? 'Try another search or filter.' : fields.length === 0 ? 'This page has no fields yet.' : undefined}
        >
          {!filtered && def.permissions.can_create && fields.length > 0 && (
            <Link to={`/app/${slug}/new`} className="btn btn-primary">
              <FiPlus /> Create the first one
            </Link>
          )}
        </EmptyState>
      ) : (
        <>
          <div className={`ui-table-wrap ${records.loading ? 'is-loading' : ''}`}>
            <table className="ui-table record-table">
              <thead>
                <tr>
                  {header('number', 'Number')}
                  {titleField && header('title', titleField.label)}
                  {columns.map((f) => header(f.key, f.label, isNumeric(f)))}
                  {def.workflow_enabled && header('status', 'Status')}
                  {header('updated', 'Updated')}
                </tr>
              </thead>
              <tbody>
                {data.results.map((r) => (
                  <tr key={r.id} onClick={() => navigate(`/app/${slug}/${r.id}`)} className="is-clickable">
                    <td>
                      <Link to={`/app/${slug}/${r.id}`} className="ui-link mono" onClick={(e) => e.stopPropagation()}>
                        {r.number}
                      </Link>
                    </td>
                    {titleField && <td className="cell-title">{r.title}</td>}
                    {columns.map((f) => (
                      <td key={f.key} className={isNumeric(f) ? 'is-num' : undefined}>
                        {displayValue(f, r)}
                      </td>
                    ))}
                    {def.workflow_enabled && (
                      <td>
                        <StatusBadge status={r.status} label={r.status_label} color={r.status_color} />
                      </td>
                    )}
                    <td className="ui-muted" title={formatDate(r.updated)}>
                      {timeAgo(r.updated)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <nav className="pager" aria-label="Pages">
            <span className="ui-muted">
              {data.count} record{data.count === 1 ? '' : 's'}
            </span>
            <button type="button" className="btn btn-sm" disabled={!data.previous} onClick={() => setParam('page', String(pageNo - 1))}>
              Previous
            </button>
            <span className="ui-muted">
              {pageNo} / {pages}
            </span>
            <button type="button" className="btn btn-sm" disabled={!data.next} onClick={() => setParam('page', String(pageNo + 1))}>
              Next
            </button>
          </nav>
        </>
      )}
    </div>
  )
}
