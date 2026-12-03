import { Link } from 'react-router'
import type { AuditEvent } from '../lib/types'
import { formatDate, timeAgo } from '../lib/format'

function describe(e: AuditEvent, labels?: Record<string, string>, statusLabels?: Record<string, string>) {
  if (e.action === 'status') {
    const [, to] = e.changes.status ?? []
    return `moved to ${(statusLabels?.[String(to)] ?? String(to)).toLowerCase()}`
  }
  if (e.action === 'updated') {
    const keys = Object.keys(e.changes)
    const names = keys.map((k) => labels?.[k] ?? k)
    return `changed ${names.slice(0, 3).join(', ')}${names.length > 3 ? ` and ${names.length - 3} more` : ''}`
  }
  return e.action_label.toLowerCase()
}

// timeline of audit events; `labels` maps field keys to labels when we know the page
export default function ActivityFeed({ events, labels, statusLabels, showRecord = true }: {
  events: AuditEvent[]
  labels?: Record<string, string>
  statusLabels?: Record<string, string> // workflow status key -> label, when we know the page
  showRecord?: boolean
}) {
  if (!events.length) return <p className="ui-muted">No activity yet.</p>
  return (
    <ol className="ui-feed">
      {events.map((e) => (
        <li key={e.id} className="ui-feed-item">
          <p className="ui-feed-title">
            <strong>{e.actor?.name ?? 'Someone'}</strong> {describe(e, labels, statusLabels)}
            {showRecord && (
              <>
                {' '}
                {e.record_id && e.action !== 'deleted' ? (
                  <Link className="ui-link" to={`/app/${e.page.slug}/${e.record_id}`}>
                    {e.record_number} {e.record_title}
                  </Link>
                ) : (
                  <span>
                    {e.record_number} {e.record_title}
                  </span>
                )}
                <span className="ui-muted"> · {e.page.title}</span>
              </>
            )}
          </p>
          {e.note && <p className="feed-note">“{e.note}”</p>}
          <time className="ui-muted" dateTime={e.created} title={formatDate(e.created)}>
            {timeAgo(e.created)}
          </time>
        </li>
      ))}
    </ol>
  )
}
