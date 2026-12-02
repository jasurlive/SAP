import { Link } from 'react-router'
import { FiCheckCircle, FiEdit3, FiPlus } from 'react-icons/fi'
import { useGet } from '../hooks/GET/useGet'
import { usePagesVersion } from '../hooks/GET/usePages'
import { useAuth } from '../lib/auth'
import { pageIcon } from '../lib/icons'
import type { Dashboard } from '../lib/types'
import { EmptyState, ErrorState, Skeleton } from '../shared/States'
import ActivityFeed from '../shared/ActivityFeed'

function greeting() {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

export default function Launchpad() {
  const { user, isAdmin, isManager } = useAuth()
  const v = usePagesVersion()
  const { data, loading, error, retry } = useGet<Dashboard>(`/dashboard/?v=${v}`)

  if (error) return <div className="page-container"><ErrorState message={error} onRetry={retry} /></div>
  if (loading && !data) return <div className="page-container"><Skeleton rows={6} height="3rem" /></div>
  if (!data) return null

  const modules = new Map<string, Dashboard['tiles']>()
  for (const tile of data.tiles) modules.set(tile.module, [...(modules.get(tile.module) ?? []), tile])
  const peak = Math.max(1, ...data.per_day.map((d) => d.count))

  return (
    <div className="page-container launchpad">
      <header className="page-head">
        <div className="ui-grow">
          <h1 className="page-title">
            {greeting()}, {user?.first_name || user?.username}
          </h1>
          <p className="ui-muted">
            {data.totals.records} records in {data.totals.pages} apps · {data.totals.users} active users
          </p>
        </div>
      </header>

      <section className="ui-stats">
        <div className="ui-card">
          <span className="ui-muted">
            <FiEdit3 /> My open drafts
          </span>
          <span className="ui-stat-value">{data.inbox.my_open}</span>
        </div>
        {isManager && (
          <div className="ui-card">
            <span className="ui-muted">
              <FiCheckCircle /> Waiting for approval
            </span>
            <span className="ui-stat-value">{data.inbox.to_approve ?? 0}</span>
          </div>
        )}
        <div className="ui-card chart-card">
          <span className="ui-muted">New records, last 14 days</span>
          <div className="spark" role="img" aria-label={`Records created per day: ${data.per_day.map((d) => d.count).join(', ')}`}>
            {data.per_day.map((d) => (
              <span key={d.date} className="spark-bar" style={{ height: `${(d.count / peak) * 100}%` }} title={`${d.date}: ${d.count}`} />
            ))}
          </div>
        </div>
      </section>

      {data.tiles.length === 0 ? (
        <div className="launchpad-empty">
          <EmptyState title="No apps yet" text={isAdmin ? 'Design your first page in the page builder.' : 'Ask an administrator to publish a page.'}>
            {isAdmin && (
              <Link to="/builder" className="btn btn-primary">
                <FiPlus /> Open page builder
              </Link>
            )}
          </EmptyState>
        </div>
      ) : (
        [...modules.entries()].map(([module, tiles]) => (
          <section key={module}>
            <h2 className="page-subtitle">{module}</h2>
            <div className="tile-grid">
              {tiles.map((tile) => (
                <Link key={tile.slug} to={`/app/${tile.slug}`} className="tile">
                  <span className="tile-head">
                    <span className="tile-icon">{pageIcon(tile.icon)}</span>
                    {!tile.is_published && <span className="ui-badge is-muted">unpublished</span>}
                  </span>
                  <span className="tile-title">{tile.title}</span>
                  <span className="tile-text">{tile.description}</span>
                  <span className="tile-foot">
                    <span className="tile-count">{tile.count}</span>
                    {tile.workflow_enabled && tile.by_status.submitted ? (
                      <span className="ui-badge status-badge status-submitted">{tile.by_status.submitted} to approve</span>
                    ) : null}
                  </span>
                </Link>
              ))}
            </div>
          </section>
        ))
      )}

      <section>
        <h2 className="page-subtitle">Recent activity</h2>
        <div className="ui-card">
          <ActivityFeed events={data.recent} />
        </div>
      </section>
    </div>
  )
}
