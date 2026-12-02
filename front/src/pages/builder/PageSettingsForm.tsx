import { useState, type FormEvent } from 'react'
import { api, errorText, fieldErrors } from '../../lib/api'
import { slugFromTitle } from '../../lib/fields'
import { pageIcon } from '../../lib/icons'
import type { PageDef } from '../../lib/types'

type Values = Pick<PageDef, 'title' | 'slug' | 'description' | 'module' | 'icon' | 'number_prefix' | 'workflow_enabled' | 'is_published' | 'title_field'>

const EMPTY: Values = {
  title: '', slug: '', description: '', module: '', icon: 'grid', number_prefix: '', workflow_enabled: false, is_published: false, title_field: '',
}

// create a page (no `page`) or edit its settings
export default function PageSettingsForm({ page, icons, modules, onSaved, onCancel }: {
  page?: PageDef
  icons: string[]
  modules: string[]
  onSaved: (page: PageDef) => void
  onCancel?: () => void
}) {
  const [v, setV] = useState<Values>(() => (page ? { ...EMPTY, ...page } : EMPTY))
  const [slugTouched, setSlugTouched] = useState(!!page)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const set = <K extends keyof Values>(key: K, value: Values[K]) =>
    setV((old) => ({ ...old, [key]: value, ...(key === 'title' && !slugTouched ? { slug: slugFromTitle(String(value)) } : {}) }))

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setErrors({})
    setError(null)
    try {
      const saved = page ? await api.patch<PageDef>(`/pages/${page.slug}/`, v) : await api.post<PageDef>('/pages/', v)
      onSaved(saved)
    } catch (err) {
      setErrors(fieldErrors(err))
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const err = (key: string) => errors[key] && <small className="dform-error">{errors[key]}</small>

  return (
    <form className="ui-form" onSubmit={submit} noValidate>
      {error && <p className="ui-form-error">{error}</p>}
      <div className="ui-form-row">
        <label className="ui-field">
          <span>Title *</span>
          <input className="ui-control" required maxLength={80} value={v.title} onChange={(e) => set('title', e.target.value)} autoFocus={!page} />
          {err('title')}
        </label>
        <label className="ui-field">
          <span>Address</span>
          <input className="ui-control mono" required maxLength={50} value={v.slug}
            onChange={(e) => {
              setSlugTouched(true)
              set('slug', e.target.value.toLowerCase())
            }} />
          <small className="ui-hint">/app/{v.slug || '…'}</small>
          {err('slug')}
        </label>
      </div>
      <label className="ui-field">
        <span>Description</span>
        <input className="ui-control" maxLength={300} value={v.description} onChange={(e) => set('description', e.target.value)} />
      </label>
      <div className="ui-form-row">
        <label className="ui-field">
          <span>Module</span>
          <input className="ui-control" list="modules" maxLength={40} placeholder="e.g. Sales" value={v.module} onChange={(e) => set('module', e.target.value)} />
          <datalist id="modules">
            {modules.map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
        </label>
        <label className="ui-field">
          <span>Number prefix</span>
          <input className="ui-control mono" maxLength={10} placeholder="SO-" value={v.number_prefix} onChange={(e) => set('number_prefix', e.target.value)} />
          <small className="ui-hint">Records: {v.number_prefix}00001</small>
        </label>
      </div>
      {page && (
        <label className="ui-field">
          <span>Record title field</span>
          <select className="ui-control" value={v.title_field} onChange={(e) => set('title_field', e.target.value)}>
            <option value="">— none —</option>
            {(page.fields ?? []).map((f) => (
              <option key={f.key} value={f.key}>
                {f.label}
              </option>
            ))}
          </select>
          <small className="ui-hint">Names each record in lists, links and search results.</small>
          {err('title_field')}
        </label>
      )}
      <div className="ui-field">
        <span>Icon</span>
        <div className="icon-picker" role="radiogroup" aria-label="Icon">
          {icons.map((name) => (
            <button key={name} type="button" role="radio" aria-checked={v.icon === name} title={name} className="icon-option" onClick={() => set('icon', name)}>
              {pageIcon(name)}
            </button>
          ))}
        </div>
      </div>
      <label className="ui-check">
        <input type="checkbox" checked={v.workflow_enabled} onChange={(e) => set('workflow_enabled', e.target.checked)} />
        Approval workflow (draft → submitted → approved / rejected)
      </label>
      <label className="ui-check">
        <input type="checkbox" checked={v.is_published} onChange={(e) => set('is_published', e.target.checked)} />
        Published (visible to everyone, not only admins)
      </label>
      <div className="ui-form-actions">
        {onCancel && (
          <button type="button" className="btn" onClick={onCancel}>
            Cancel
          </button>
        )}
        <button className="btn btn-primary" disabled={busy || !v.title.trim() || !v.slug}>
          {busy ? 'Saving…' : page ? 'Save settings' : 'Create page'}
        </button>
      </div>
    </form>
  )
}
