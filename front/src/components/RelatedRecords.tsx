import { Link } from 'react-router'
import { FiPlus } from 'react-icons/fi'
import { useGet } from '../hooks/GET/useGet'
import { pageIcon } from '../lib/icons'
import type { RelatedGroup } from '../lib/types'
import StatusBadge from '../shared/StatusBadge'
import { Skeleton } from '../shared/States'

// records on other pages that link to this one (a unit's repair cases, a part's stock moves ...), with
// "+ New" that opens the other page's form with the link already filled in
export default function RelatedRecords({ pageSlug, recordId, version }: { pageSlug: string; recordId: number; version: number }) {
  const { data, error } = useGet<RelatedGroup[]>(`/pages/${pageSlug}/records/${recordId}/related/?v=${version}`)
  if (error) return null
  if (!data) return <Skeleton rows={2} />
  return (
    <>
      {data.map((group) => (
        <section key={`${group.page.slug}.${group.field.key}`} className="ui-card related-card">
          <div className="related-head">
            <span className="page-icon is-small">{pageIcon(group.page.icon)}</span>
            <h2 className="card-title ui-grow">
              {group.page.title} <span className="ui-muted">· {group.count}</span>
            </h2>
            {group.can_create && (
              <Link className="btn btn-sm" to={`/app/${group.page.slug}/new?${group.field.key}=${recordId}`} title={`New ${group.page.title} for this record`}>
                <FiPlus /> New
              </Link>
            )}
          </div>
          {group.records.length === 0 ? (
            <p className="ui-muted">None yet ({group.field.label}).</p>
          ) : (
            <ul className="related-list">
              {group.records.map((r) => (
                <li key={r.id}>
                  <Link className="ui-link" to={`/app/${group.page.slug}/${r.id}`}>
                    <span className="mono">{r.number}</span> {r.title}
                  </Link>
                  {r.workflow && <StatusBadge status={r.status} label={r.status_label} color={r.status_color} />}
                </li>
              ))}
            </ul>
          )}
          {group.count > group.records.length && (
            <Link className="ui-link" to={`/app/${group.page.slug}?field.${group.field.key}=${recordId}`}>
              All {group.count} →
            </Link>
          )}
        </section>
      ))}
    </>
  )
}
