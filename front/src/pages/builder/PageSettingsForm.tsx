import { useState, type FormEvent } from 'react'
import { useGet } from '../../hooks/GET/useGet'
import { api, errorText, fieldErrors } from '../../lib/api'
import { slugFromTitle } from '../../lib/fields'
import IconPicker from '../../components/icons/IconPicker'
import { buildTree, flatten, subtreeSlugs } from '../../lib/pageTree'
import type { PageDef, StatusProfile } from '../../lib/types'

type Values = Pick<PageDef, 'title' | 'slug' | 'description' | 'parent' | 'module' | 'icon' | 'number_pattern' | 'number_reset' | 'status_profile' | 'is_published' | 'title_field'>

const EMPTY: Values = {
  title: '', slug: '', description: '', parent: null, module: '', icon: 'grid', number_pattern: '{seq:5}', number_reset: 'never',
  status_profile: 'simple', is_published: false, title_field: '',
}

// a field key from a page address: "sales-orders" -> "sales_orders"
const keyFromSlug = (slug: string) => {
  const key = slug.replace(/-/g, '_').replace(/[^a-z0-9_]/g, '').slice(0, 50)
  return /^[a-z]/.test(key) ? key : `parent_${key}`.slice(0, 50)
}

// what a number looks like with this pattern (the server formats the real ones, back/apps/builder/numbering.py)
function exampleNumber(pattern: string, seq = 1) {
  const now = new Date()
  return pattern.replace(/\{([a-z]+)(?::(\d+))?\}/g, (all, name: string, width?: string) => {
    if (name === 'seq') return width ? String(seq).padStart(Number(width), '0') : String(seq)
    if (name === 'yyyy') return String(now.getFullYear())
    if (name === 'yy') return String(now.getFullYear() % 100).padStart(2, '0')
    if (name === 'mm') return String(now.getMonth() + 1).padStart(2, '0')
    if (name === 'page') return 'PAGE'
    return all
  })
}

// create a page (no `page`) or edit its settings. `pages` (all of them) feed the parent picker: a page can sit
// inside another one, as deep as needed
export default function PageSettingsForm({ page, pages, parent, modules, onSaved, onCancel }: {
  page?: PageDef
  pages: PageDef[]
  parent?: string | null // new pages: start inside this one
  modules: string[]
  onSaved: (page: PageDef) => void
  onCancel?: () => void
}) {
  const [v, setV] = useState<Values>(() => (page ? { ...EMPTY, ...page } : { ...EMPTY, parent: parent ?? null }))
  // new sub-page: its records belong to a record of the parent page (adds a parent link field)
  const [belongs, setBelongs] = useState(false)
  const blocked = page ? subtreeSlugs(pages, page.slug) : new Set<string>()
  const parentOptions = flatten(buildTree(pages)).filter((n) => !blocked.has(n.page.slug))
  const parentPage = pages.find((p) => p.slug === v.parent)
  const [statusMap, setStatusMap] = useState<Record<string, string>>({})
  const profiles = useGet<StatusProfile[]>('/status-profiles/')
  const chosen = profiles.data?.find((p) => p.key === v.status_profile)
  // switching workflow: records in statuses the new one lacks need a new status
  const counts = page?.status_counts ?? {}
  const unmapped = page && chosen && v.status_profile !== page.status_profile
    ? Object.entries(counts).filter(([key]) => !chosen.statuses.some((s) => s.key === key))
    : []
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
      const body = unmapped.length ? { ...v, status_map: statusMap } : v
      const saved = page ? await api.patch<PageDef>(`/pages/${page.slug}/`, body) : await api.post<PageDef>('/pages/', body)
      if (!page && belongs && parentPage) {
        try {
          await api.post(`/pages/${saved.slug}/fields/`, {
            key: keyFromSlug(parentPage.slug), label: parentPage.title, type: 'reference', reference_page: parentPage.slug,
            is_parent_link: true, required: true, show_in_list: true, width: 'full',
          })
        } catch (err) {
          // the page exists already: open it anyway, the link can be added in its designer
          alert(`The page was created, but its link to ${parentPage.title} wasn't: ${errorText(err)}`)
        }
      }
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
          <span>Inside page</span>
          <select className="ui-control" value={v.parent ?? ''} onChange={(e) => set('parent', e.target.value || null)}>
            <option value="">— top level —</option>
            {parentOptions.map((n) => (
              <option key={n.page.slug} value={n.page.slug}>
                {'  '.repeat(n.depth)}
                {n.depth ? '└ ' : ''}
                {n.page.title}
              </option>
            ))}
          </select>
          <small className="ui-hint">Pages nest as deep as you like; a sub-page shows inside its page and in the menu.</small>
          {err('parent')}
        </label>
        <label className="ui-field">
          <span>Module</span>
          <input className="ui-control" list="modules" maxLength={40} placeholder="e.g. Sales" disabled={!!parentPage}
            value={parentPage ? parentPage.module : v.module} onChange={(e) => set('module', e.target.value)} />
          <datalist id="modules">
            {modules.map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
          {parentPage && <small className="ui-hint">Sub-pages use the module of their top page.</small>}
        </label>
      </div>
      {!page && parentPage && (
        <label className="ui-check">
          <input type="checkbox" checked={belongs} onChange={(e) => setBelongs(e.target.checked)} />
          Each record belongs to a {parentPage.title} record (records inside records: they show as a table on it)
        </label>
      )}
      <div className="ui-form-row">
        <label className="ui-field">
          <span>Record numbers</span>
          <input className="ui-control mono" maxLength={60} placeholder="SO-{yyyy}-{seq:5}" value={v.number_pattern} onChange={(e) => set('number_pattern', e.target.value)} />
          <small className="ui-hint">
            Next: <span className="mono">{exampleNumber(v.number_pattern)}</span> · tokens {'{seq:5}'} {'{yyyy}'} {'{yy}'} {'{mm}'} {'{page}'}. Existing records keep their numbers.
          </small>
          {err('number_pattern')}
        </label>
        <label className="ui-field">
          <span>Start again from 1</span>
          <select className="ui-control" value={v.number_reset} onChange={(e) => set('number_reset', e.target.value as Values['number_reset'])}>
            <option value="never">Never</option>
            <option value="yearly">Every year (needs {'{yyyy}'})</option>
            <option value="monthly">Every month (needs {'{yyyy}'} and {'{mm}'})</option>
          </select>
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
        <IconPicker value={v.icon} onChange={(icon) => set('icon', icon)} />
        {err('icon')}
      </div>
      <label className="ui-field">
        <span>Workflow</span>
        <select className="ui-control" value={v.status_profile} onChange={(e) => set('status_profile', e.target.value)}>
          {(profiles.data ?? [{ key: v.status_profile, label: v.status_profile, statuses: [] } as unknown as StatusProfile]).map((p) => (
            <option key={p.key} value={p.key}>
              {p.label}
            </option>
          ))}
        </select>
        {chosen && <small className="ui-hint">{chosen.statuses.map((s) => s.label).join(' → ')}. Edit workflows in the Workflow tab.</small>}
        {err('status_profile')}
      </label>
      {unmapped.length > 0 && chosen && (
        <fieldset className="validator-box">
          <legend>Move existing records to the new workflow</legend>
          {unmapped.map(([key, n]) => (
            <label key={key} className="ui-field">
              <span>
                {n} record{n === 1 ? '' : 's'} in “{key}” go to
              </span>
              <select className="ui-control" value={statusMap[key] ?? ''} onChange={(e) => setStatusMap((m) => ({ ...m, [key]: e.target.value }))}>
                <option value="">— pick a status —</option>
                {chosen.statuses.map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
          ))}
          {err('status_map')}
        </fieldset>
      )}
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
        <button className="btn btn-primary" disabled={busy || !v.title.trim() || !v.slug || unmapped.some(([key]) => !statusMap[key])}>
          {busy ? 'Saving…' : page ? 'Save settings' : 'Create page'}
        </button>
      </div>
    </form>
  )
}
