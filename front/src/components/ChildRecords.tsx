import { Link, useNavigate } from 'react-router'
import { FiChevronRight, FiPlus } from 'react-icons/fi'
import { useGet } from '../hooks/GET/useGet'
import { displayValue, isNumeric } from '../lib/fields'
import { pageIcon } from '../lib/icons'
import type { ChildGroup } from '../lib/types'
import StatusBadge from '../shared/StatusBadge'

// records inside this record (order lines of an order, sub-tasks of a task ...): one table per page whose
// parent link points here. Each row opens the child record, which shows its own children: as deep as needed.
export default function ChildRecords({ pageSlug, recordId, version }: { pageSlug: string; recordId: number; version: number }) {
  const navigate = useNavigate()
  const { data, error } = useGet<ChildGroup[]>(`/pages/${pageSlug}/records/${recordId}/children/?v=${version}`)
  if (error) return <p className="ui-form-error">{error}</p>
  if (!data) return null // most records have nothing inside: no placeholder flash
  return (
    <>
      {data.map((group) => {
        const open = (id: number) => navigate(`/app/${group.page.slug}/${id}`)
        const addUrl = `/app/${group.page.slug}/new?${group.field.key}=${recordId}`
        return (
          <section key={`${group.page.slug}.${group.field.key}`} className="ui-card child-card" aria-label={group.page.title}>
            <div className="related-head">
              <span className="page-icon is-small">{pageIcon(group.page.icon)}</span>
              <h2 className="card-title ui-grow">
                {group.page.title} <span className="ui-muted">· {group.count}</span>
              </h2>
              {group.can_create && (
                <Link className="btn btn-sm btn-primary" to={addUrl} title={`New ${group.page.title} inside this record`}>
                  <FiPlus /> Add
                </Link>
              )}
            </div>
            {group.records.length === 0 ? (
              <p className="ui-muted">
                Nothing inside yet.{' '}
                {group.can_create && (
                  <Link className="ui-link" to={addUrl}>
                    Add the first one
                  </Link>
                )}
              </p>
            ) : (
              <div className="ui-table-wrap">
                <table className="ui-table record-table">
                  <thead>
                    <tr>
                      <th>Number</th>
                      {group.page.title_field && <th>{group.title_label}</th>}
                      {group.columns.map((f) => (
                        <th key={f.key} className={isNumeric(f) ? 'is-num' : undefined}>
                          {f.label}
                        </th>
                      ))}
                      {group.page.workflow_enabled && <th>Status</th>}
                      <th aria-label="Inside" />
                    </tr>
                  </thead>
                  <tbody>
                    {group.records.map((r) => (
                      <tr key={r.id} className="is-clickable" onClick={() => open(r.id)}>
                        <td>
                          <Link to={`/app/${group.page.slug}/${r.id}`} className="ui-link mono" onClick={(e) => e.stopPropagation()}>
                            {r.number}
                          </Link>
                        </td>
                        {group.page.title_field && <td className="cell-title">{r.title}</td>}
                        {group.columns.map((f) => (
                          <td key={f.key} className={isNumeric(f) ? 'is-num' : undefined}>
                            {displayValue(f, r)}
                          </td>
                        ))}
                        {group.page.workflow_enabled && (
                          <td>
                            <StatusBadge status={r.status} label={r.status_label} color={r.status_color} />
                          </td>
                        )}
                        <td className="ui-muted child-inside">
                          {!!r.inside && (
                            <span title={`${r.inside} record${r.inside === 1 ? '' : 's'} inside`}>
                              {r.inside} <FiChevronRight aria-hidden />
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {group.count > group.records.length && (
              <Link className="ui-link" to={`/app/${group.page.slug}?parent=${recordId}`}>
                All {group.count} →
              </Link>
            )}
          </section>
        )
      })}
    </>
  )
}
