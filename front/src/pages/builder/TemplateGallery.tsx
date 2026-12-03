import { useState } from 'react'
import { FiCheck, FiDownloadCloud } from 'react-icons/fi'
import { useGet } from '../../hooks/GET/useGet'
import { refreshPages } from '../../hooks/GET/usePages'
import { api, errorText } from '../../lib/api'
import { pageIcon } from '../../lib/icons'
import { ErrorState, Skeleton } from '../../shared/States'

type Template = {
  key: string
  title: string
  description: string
  pages: { slug: string; title: string; icon: string; module: string }[]
  installed: string[]
}

// whole apps described as builder data (back/apps/builder/app_templates/*.json): installing creates their
// workflows and pages through the builder's own checks; afterwards everything is editable like any page
export default function TemplateGallery() {
  const list = useGet<Template[]>('/builder/templates/')
  const [busy, setBusy] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  async function install(t: Template) {
    setBusy(t.key)
    setMessage(null)
    try {
      const res = await api.post<{ created: string[]; skipped: string[] }>(`/builder/templates/${t.key}/install/`)
      setMessage(`Installed: ${res.created.length} parts created${res.skipped.length ? `, ${res.skipped.length} already existed` : ''}.`)
      refreshPages()
      list.retry()
    } catch (err) {
      setMessage(errorText(err))
    } finally {
      setBusy(null)
    }
  }

  if (list.error) return <ErrorState message={list.error} onRetry={list.retry} />
  if (!list.data) return <Skeleton rows={3} />
  return (
    <div className="template-list">
      {message && <p className="ui-note">{message}</p>}
      {list.data.map((t) => {
        const done = t.installed.length === t.pages.length
        return (
          <section key={t.key} className="ui-card template-card">
            <div className="wf-head">
              <h3 className="card-title ui-grow">{t.title}</h3>
              <button type="button" className={`btn ${done ? '' : 'btn-primary'}`} disabled={done || busy !== null} onClick={() => install(t)}>
                {done ? <><FiCheck /> Installed</> : <><FiDownloadCloud /> {busy === t.key ? 'Installing…' : t.installed.length ? 'Install missing pages' : 'Install'}</>}
              </button>
            </div>
            <p className="ui-muted">{t.description}</p>
            <ul className="template-pages">
              {t.pages.map((p) => (
                <li key={p.slug} className={t.installed.includes(p.slug) ? 'is-installed' : ''}>
                  <span className="page-icon is-small">{pageIcon(p.icon)}</span> {p.title}
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}
