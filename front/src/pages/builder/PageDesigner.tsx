import { useState, type DragEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { FiArrowDown, FiArrowLeft, FiArrowUp, FiEdit2, FiExternalLink, FiMove, FiPlus, FiTrash2 } from 'react-icons/fi'
import { useGet } from '../../hooks/GET/useGet'
import { refreshPages, usePage, usePages } from '../../hooks/GET/usePages'
import { api, errorText } from '../../lib/api'
import { initialValues, isDerived, toFormValue } from '../../lib/fields'
import { isDynamic, usePreview } from '../../hooks/POST/usePreview'
import { pageIcon } from '../../lib/icons'
import type { FieldDef, PageDef, Schema } from '../../lib/types'
import { validateValue, type FormValue } from '../../lib/validate'
import DynamicForm from '../../components/form/DynamicForm'
import Modal from '../../shared/Modal'
import { ErrorState, Skeleton } from '../../shared/States'
import NotFound from '../NotFound'
import FieldEditor from './FieldEditor'
import PageSettingsForm from './PageSettingsForm'
import RulesEditor from './RulesEditor'
import WorkflowEditor from './WorkflowEditor'

type Tab = 'fields' | 'rules' | 'workflow' | 'preview' | 'settings'
const TAB_LABELS: Record<Tab, string> = { fields: 'Fields', rules: 'Rules', workflow: 'Workflow', preview: 'Preview & test', settings: 'Settings' }

export default function PageDesigner() {
  const { slug = '' } = useParams()
  const page = usePage(slug)
  const schema = useGet<Schema>('/builder/schema/')
  const pages = usePages()

  if (page.status === 404) return <NotFound />
  const failed = page.error ? page : schema.error ? schema : null
  if (failed) return <div className="page-container"><ErrorState message={failed.error!} onRetry={failed.retry} /></div>
  if (!page.data || !schema.data) return <div className="page-container"><Skeleton rows={8} height="2.5rem" /></div>
  return <Designer page={page.data} schema={schema.data} pages={pages.data ?? []} />
}

function Designer({ page, schema, pages }: { page: PageDef; schema: Schema; pages: PageDef[] }) {
  const navigate = useNavigate()
  const fields = page.fields ?? []
  const [tab, setTab] = useState<Tab>('fields')
  const [editing, setEditing] = useState<FieldDef | 'new' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [dragKey, setDragKey] = useState<number | null>(null)

  const typeLabel = (t: string) => schema.types.find((x) => x.value === t)?.label ?? t

  async function run(fn: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await fn()
      refreshPages()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const reorder = (ids: number[]) => run(() => api.post(`/pages/${page.slug}/fields/reorder/`, { order: ids }))
  const move = (index: number, delta: number) => {
    const ids = fields.map((f) => f.id)
    const [id] = ids.splice(index, 1)
    ids.splice(index + delta, 0, id)
    reorder(ids)
  }
  const onDrop = (e: DragEvent, targetId: number) => {
    e.preventDefault()
    if (dragKey === null || dragKey === targetId) return
    const ids = fields.map((f) => f.id).filter((id) => id !== dragKey)
    ids.splice(ids.indexOf(targetId), 0, dragKey)
    setDragKey(null)
    reorder(ids)
  }

  const removeField = (f: FieldDef) => {
    const warn = page.record_count
      ? `Delete "${f.label}"? Its values stay stored in the ${page.record_count} existing records but are hidden. Adding a field with the same key shows them again.`
      : `Delete "${f.label}"?`
    if (confirm(warn)) run(() => api.delete(`/fields/${f.id}/`))
  }

  const togglePublish = () => run(() => api.patch(`/pages/${page.slug}/`, { is_published: !page.is_published }))

  async function deletePage() {
    const force = page.record_count > 0
    const question = force
      ? `Delete "${page.title}" and all its ${page.record_count} records? This can't be undone.`
      : `Delete "${page.title}"?`
    if (!confirm(question)) return
    if (force && prompt(`Type the page address "${page.slug}" to confirm.`) !== page.slug) return
    setBusy(true)
    try {
      await api.delete(`/pages/${page.slug}/${force ? '?force=true' : ''}`)
      refreshPages()
      navigate('/builder', { replace: true })
    } catch (err) {
      setError(errorText(err))
      setBusy(false)
    }
  }

  return (
    <div className="page-container">
      <header className="page-head">
        <Link to="/builder" className="ui-icon-btn" aria-label="Back to page builder">
          <FiArrowLeft />
        </Link>
        <span className="page-icon">{pageIcon(page.icon)}</span>
        <div className="ui-grow">
          {!!page.ancestors?.length && (
            <nav className="crumbs" aria-label="Inside">
              {page.ancestors.map((a) => (
                <Link key={a.slug} to={`/builder/${a.slug}`} className="ui-link">
                  {a.title}
                </Link>
              ))}
            </nav>
          )}
          <h1 className="page-title">{page.title}</h1>
          <p className="ui-muted">
            /app/{page.slug} · {fields.length} fields · {page.record_count} records
            {` · ${page.workflow?.label ?? page.status_profile} workflow`} · numbers like <span className="mono">{page.number_example}</span>
          </p>
        </div>
        <Link to={`/app/${page.slug}`} className="btn">
          <FiExternalLink /> Open
        </Link>
        <button type="button" className={`btn ${page.is_published ? '' : 'btn-primary'}`} onClick={togglePublish} disabled={busy}>
          {page.is_published ? 'Unpublish' : 'Publish'}
        </button>
      </header>

      {error && (
        <p className="ui-form-error" role="alert">
          {error}
        </p>
      )}

      <div className="ui-segmented designer-tabs" role="tablist">
        {(Object.keys(TAB_LABELS) as Tab[]).map((t) => (
          <button key={t} type="button" role="tab" aria-selected={tab === t} aria-pressed={tab === t} onClick={() => setTab(t)}>
            {TAB_LABELS[t]}
            {t === 'fields' && ` (${fields.length})`}
            {t === 'rules' && page.rules?.length ? ` (${page.rules.length})` : ''}
          </button>
        ))}
      </div>

      {tab === 'fields' && (
        <section>
          {fields.length === 0 ? (
            <p className="ui-state">No fields yet. Add the first one: each field becomes an input with its own validation rules.</p>
          ) : (
            <ol className="field-list">
              {fields.map((f, i) => (
                <li
                  key={f.id}
                  className={`field-row ${dragKey === f.id ? 'is-dragging' : ''}`}
                  draggable
                  onDragStart={() => setDragKey(f.id)}
                  onDragEnd={() => setDragKey(null)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => onDrop(e, f.id)}
                >
                  <FiMove className="drag-handle" aria-hidden />
                  <div className="ui-grow">
                    <p className="field-row-title">
                      {f.label}
                      {f.required && <span className="dform-required"> *</span>}
                      {page.title_field === f.key && <span className="ui-badge">title</span>}
                      {f.is_parent_link && <span className="ui-badge" title="Records of this page sit inside the linked record">parent link</span>}
                    </p>
                    <p className="ui-muted">
                      <span className="mono">{f.key}</span> · {typeLabel(f.type)}
                      {f.reference_page_title && ` → ${f.reference_page_title}`}
                      {f.section && ` · ${f.section}`}
                    </p>
                    {f.type === 'computed' && <p className="ui-muted mono">= {f.expression}</p>}
                    {(f.visible_when || f.required_when || f.readonly_when) && (
                      <p className="rule-badges">
                        {f.visible_when && <span className="ui-badge is-muted mono" title="Show only when">if {f.visible_when}</span>}
                        {f.required_when && <span className="ui-badge is-muted mono" title="Required when">required if {f.required_when}</span>}
                        {f.readonly_when && <span className="ui-badge is-muted mono" title="Read-only when">locked if {f.readonly_when}</span>}
                      </p>
                    )}
                    <RuleBadges field={f} schema={schema} />
                  </div>
                  <div className="row-actions">
                    <button type="button" className="ui-icon-btn" aria-label={`Move ${f.label} up`} disabled={busy || i === 0} onClick={() => move(i, -1)}>
                      <FiArrowUp />
                    </button>
                    <button type="button" className="ui-icon-btn" aria-label={`Move ${f.label} down`} disabled={busy || i === fields.length - 1} onClick={() => move(i, 1)}>
                      <FiArrowDown />
                    </button>
                    <button type="button" className="ui-icon-btn" aria-label={`Edit ${f.label}`} onClick={() => setEditing(f)}>
                      <FiEdit2 />
                    </button>
                    <button type="button" className="ui-icon-btn is-danger" aria-label={`Delete ${f.label}`} disabled={busy} onClick={() => removeField(f)}>
                      <FiTrash2 />
                    </button>
                  </div>
                </li>
              ))}
            </ol>
          )}
          <button type="button" className="btn btn-primary add-field" onClick={() => setEditing('new')}>
            <FiPlus /> Add field
          </button>
        </section>
      )}

      {tab === 'rules' && <RulesEditor page={page} />}

      {tab === 'workflow' && <WorkflowEditor page={page} schema={schema} />}

      {tab === 'preview' && <Preview key={page.updated} page={page} fields={fields} />}

      {tab === 'settings' && (
        <section className="ui-card settings-card-wide">
          <PageSettingsForm
            key={page.updated}
            page={page}
            pages={pages}
            modules={[...new Set(pages.map((p) => p.module).filter(Boolean))]}
            onSaved={(saved) => {
              refreshPages()
              if (saved.slug !== page.slug) navigate(`/builder/${saved.slug}`, { replace: true })
            }}
          />
          <div className="danger-zone">
            <div className="ui-grow">
              <strong>Delete this page</strong>
              <p className="ui-muted">
                {page.record_count ? `Also deletes its ${page.record_count} records and their history.` : 'It has no records.'}
              </p>
            </div>
            <button type="button" className="btn btn-danger" onClick={deletePage} disabled={busy}>
              <FiTrash2 /> Delete page
            </button>
          </div>
        </section>
      )}

      <Modal open={editing !== null} onClose={() => setEditing(null)} title={editing === 'new' ? 'Add field' : 'Edit field'} wide>
        {editing !== null && (
          <FieldEditor
            page={page}
            field={editing === 'new' ? null : editing}
            schema={schema}
            pages={pages}
            onCancel={() => setEditing(null)}
            onSaved={() => {
              setEditing(null)
              refreshPages()
            }}
          />
        )}
      </Modal>
    </div>
  )
}

function RuleBadges({ field, schema }: { field: FieldDef; schema: Schema }) {
  const rules = Object.entries(field.validators).filter(([name]) => name !== 'pattern_message')
  if (!rules.length) return null
  const label = (name: string) => schema.validators.find((v) => v.name === name)?.label ?? name
  return (
    <p className="rule-badges">
      {rules.map(([name, value]) => (
        <span key={name} className="ui-badge is-muted" title={typeof value === 'string' ? value : undefined}>
          {value === true ? label(name) : `${label(name)}: ${Array.isArray(value) ? value.join(', ') : String(value).slice(0, 24)}`}
        </span>
      ))}
    </p>
  )
}

// the real form, filled in locally: admins can check layout, conditions, formulas and validation before publishing
function Preview({ page, fields }: { page: PageDef; fields: FieldDef[] }) {
  const [values, setValues] = useState<Record<string, FormValue>>(() => initialValues(fields))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const preview = usePreview(page.slug, fields, values, null, isDynamic(fields))
  const shown = preview
    ? { ...values, ...Object.fromEntries(fields.filter(isDerived).map((f) => [f.key, toFormValue(f, preview.computed[f.key])])) }
    : values
  const check = (key: string, value: FormValue) => {
    const field = fields.find((f) => f.key === key)!
    const msg = validateValue(field, value, field.required || !!preview?.state.required.has(key))
    setErrors((e) => {
      const next = { ...e }
      if (msg) next[key] = msg
      else delete next[key]
      return next
    })
  }
  if (!fields.length) return <p className="ui-state">Add fields to see the form.</p>
  return (
    <section className="ui-card">
      <p className="ui-note">Preview: nothing is saved. Rules that need the database (unique values, links) are checked when a real record is saved.</p>
      <DynamicForm
        fields={fields}
        values={shown}
        errors={errors}
        state={preview?.state}
        onChange={(key, value) => {
          setValues((v) => ({ ...v, [key]: value }))
          if (errors[key]) check(key, value)
        }}
        onBlur={(key) => check(key, values[key] ?? null)}
      />
    </section>
  )
}
