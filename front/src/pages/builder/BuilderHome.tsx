import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { FiGrid, FiList, FiPlus } from 'react-icons/fi'
import { useGet } from '../../hooks/GET/useGet'
import { refreshPages, usePages } from '../../hooks/GET/usePages'
import { pageIcon } from '../../lib/icons'
import { timeAgo } from '../../lib/format'
import type { Schema } from '../../lib/types'
import Modal from '../../shared/Modal'
import { EmptyState, ErrorState, Skeleton } from '../../shared/States'
import MenuOrder from './MenuOrder'
import PageSettingsForm from './PageSettingsForm'
import TemplateGallery from './TemplateGallery'

export default function BuilderHome() {
  const navigate = useNavigate()
  const pages = usePages()
  const schema = useGet<Schema>('/builder/schema/')
  const [creating, setCreating] = useState(false)
  const [gallery, setGallery] = useState(false)
  const [ordering, setOrdering] = useState(false)
  const modules = [...new Set((pages.data ?? []).map((p) => p.module).filter(Boolean))]

  return (
    <div className="page-container">
      <header className="page-head">
        <div className="ui-grow">
          <h1 className="page-title">Page builder</h1>
          <p className="ui-muted">Design the screens your team fills in: fields, validation rules, numbering and approvals.</p>
        </div>
        <button type="button" className="btn" onClick={() => setOrdering(true)} disabled={!pages.data?.length}>
          <FiList /> Menu order
        </button>
        <button type="button" className="btn" onClick={() => setGallery(true)}>
          <FiGrid /> App templates
        </button>
        <button type="button" className="btn btn-primary" onClick={() => setCreating(true)} disabled={!schema.data}>
          <FiPlus /> New page
        </button>
      </header>

      {pages.error ? (
        <ErrorState message={pages.error} onRetry={pages.retry} />
      ) : !pages.data ? (
        <Skeleton rows={5} height="2.4rem" />
      ) : pages.data.length === 0 ? (
        <EmptyState title="No pages yet" text="Create a page, add fields, then publish it.">
          <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
            <FiPlus /> New page
          </button>
        </EmptyState>
      ) : (
        <div className="ui-table-wrap">
          <table className="ui-table">
            <thead>
              <tr>
                <th>Page</th>
                <th>Module</th>
                <th className="is-num">Records</th>
                <th>Workflow</th>
                <th>Status</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {pages.data.map((p) => (
                <tr key={p.slug} className="is-clickable" onClick={() => navigate(`/builder/${p.slug}`)}>
                  <td>
                    <Link to={`/builder/${p.slug}`} className="cell-page" onClick={(e) => e.stopPropagation()}>
                      <span className="page-icon is-small">{pageIcon(p.icon)}</span>
                      <span>
                        <strong>{p.title}</strong>
                        <small className="ui-muted mono"> /{p.slug}</small>
                      </span>
                    </Link>
                  </td>
                  <td>{p.module || '—'}</td>
                  <td className="is-num">{p.record_count}</td>
                  <td>{p.status_profile}</td>
                  <td>{p.is_published ? <span className="ui-badge status-badge status-approved">published</span> : <span className="ui-badge is-muted">draft</span>}</td>
                  <td className="ui-muted">{timeAgo(p.updated)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={gallery} onClose={() => setGallery(false)} title="App templates" wide>
        {gallery && <TemplateGallery />}
      </Modal>

      <Modal open={ordering} onClose={() => setOrdering(false)} title="Menu order">
        {ordering && pages.data && <MenuOrder pages={pages.data} />}
      </Modal>

      <Modal open={creating} onClose={() => setCreating(false)} title="New page">
        {schema.data && (
          <PageSettingsForm
            modules={modules}
            onCancel={() => setCreating(false)}
            onSaved={(page) => {
              refreshPages()
              navigate(`/builder/${page.slug}`)
            }}
          />
        )}
      </Modal>
    </div>
  )
}
