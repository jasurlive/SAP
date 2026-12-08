import { useEffect, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { FiArrowLeft, FiArrowRight, FiTrash2 } from 'react-icons/fi'
import { useGet } from '../../hooks/GET/useGet'
import { usePage } from '../../hooks/GET/usePages'
import { isDynamic, usePreview } from '../../hooks/POST/usePreview'
import { api, ApiError, errorText, fieldErrors } from '../../lib/api'
import { initialValues, isDerived, toFormValue, toPayload } from '../../lib/fields'
import { formatDate } from '../../lib/format'
import type { AuditEvent, FieldDef, PageDef, RecordRow, Transition } from '../../lib/types'
import { validateAll, validateValue, type FormValue } from '../../lib/validate'
import DynamicForm from '../../components/form/DynamicForm'
import RelatedRecords from '../../components/RelatedRecords'
import ChildRecords from '../../components/ChildRecords'
import ActivityFeed from '../../shared/ActivityFeed'
import Modal from '../../shared/Modal'
import StatusBadge from '../../shared/StatusBadge'
import { ErrorState, Skeleton } from '../../shared/States'
import NotFound from '../NotFound'

// loads the page definition (+ the record when editing), then hands both to the editor.
// the editor is keyed by record version: after any save it starts again from the server's copy
export default function RecordForm() {
  const { slug = '', id } = useParams()
  const isNew = !id
  const page = usePage(slug)
  const record = useGet<RecordRow>(isNew ? '' : `/pages/${slug}/records/${id}/`)
  const [params] = useSearchParams() // /app/<slug>/new?customer=12 fills the link in ("+ New" on a related list)

  const failed = page.error ? page : !isNew && record.error ? record : null
  if (failed) {
    return failed.status === 404 ? <NotFound /> : <div className="page-container"><ErrorState message={failed.error!} onRetry={failed.retry} /></div>
  }
  if (!page.data || (!isNew && !record.data)) return <div className="page-container"><Skeleton rows={8} height="2.5rem" /></div>

  return (
    <RecordEditor
      key={isNew ? 'new' : `${record.data!.id}-${record.data!.version}`}
      page={page.data}
      record={isNew ? null : record.data}
      reload={record.retry}
      prefill={isNew ? Object.fromEntries(params) : {}}
    />
  )
}

function RecordEditor({ page, record, reload, prefill }: { page: PageDef; record: RecordRow | null; reload: () => void; prefill: Record<string, string> }) {
  const navigate = useNavigate()
  const fields: FieldDef[] = page.fields ?? []
  const prefilled = Object.fromEntries(
    fields
      .filter((f) => f.key in prefill && !isDerived(f) && f.type !== 'file')
      .map((f) => [f.key, toFormValue(f, ['reference', 'user', 'integer'].includes(f.type) ? Number(prefill[f.key]) : prefill[f.key])]),
  )
  const editable = record ? !!record.permissions?.can_edit : page.permissions.can_create
  // records inside records: the record this one sits inside (its parent link), where Back and Delete lead
  const parentLink = fields.find((f) => f.is_parent_link && f.reference_page)
  const ancestors = record?.ancestors ?? []
  const parentId = record ? ancestors[ancestors.length - 1]?.id : parentLink && Number(prefill[parentLink.key]) || null
  const parentSlug = record ? ancestors[ancestors.length - 1]?.page?.slug : parentLink?.reference_page
  const backTo = parentId && parentSlug ? `/app/${parentSlug}/${parentId}` : `/app/${page.slug}`
  const [initial] = useState(() => initialValues(fields, record?.data))
  const [startValues] = useState(() => ({ ...initial, ...prefilled }))
  const [values, setValues] = useState<Record<string, FormValue>>(startValues)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ text: string; conflict?: boolean } | null>(null)
  const [noting, setNoting] = useState<Transition | null>(null) // a move that needs a note
  const [note, setNote] = useState('')

  // conditions and formulas are decided by the server; it answers while people type
  const restricted = !!record?.permissions?.editable_fields.length
  const preview = usePreview(page.slug, fields, values, record?.id ?? null, isDynamic(fields) || restricted)
  const state = preview?.state
  const shown = preview
    ? { ...values, ...Object.fromEntries(fields.filter(isDerived).map((f) => [f.key, toFormValue(f, preview.computed[f.key])])) }
    : values
  const fieldRequired = (f: FieldDef) => f.required || !!state?.required.has(f.key)

  // leaving the tab with unsaved changes asks first
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const change = (key: string, value: FormValue) => {
    setValues((v) => ({ ...v, [key]: value }))
    setDirty(true)
    // once a field shows an error, re-check it on every keystroke so it clears as soon as it's fixed
    if (errors[key]) {
      const field = fields.find((f) => f.key === key)!
      setErrors((e) => {
        const next = { ...e }
        const msg = validateValue(field, value, fieldRequired(field))
        if (msg) next[key] = msg
        else delete next[key]
        return next
      })
    }
  }

  const blur = (key: string) => {
    const field = fields.find((f) => f.key === key)
    if (!field) return
    const msg = validateValue(field, values[key] ?? null, fieldRequired(field))
    setErrors((e) => {
      const next = { ...e }
      if (msg) next[key] = msg
      else delete next[key]
      return next
    })
  }

  function handleError(err: unknown) {
    const perField = fieldErrors(err, 'data')
    const general = perField._ // page rules without a field
    delete perField._
    setErrors(perField)
    if (err instanceof ApiError && err.status === 409) setMessage({ text: err.message, conflict: true })
    else setMessage({ text: general ?? errorText(err) })
    // bring the first problem into view
    requestAnimationFrame(() => document.querySelector<HTMLElement>('.dform-field.has-error input, .dform-field.has-error select, .dform-field.has-error textarea')?.focus())
  }

  async function save(e?: FormEvent) {
    e?.preventDefault()
    setMessage(null)
    const local = validateAll(fields, values, state)
    if (Object.keys(local).length) {
      setErrors(local)
      setMessage({ text: 'Some values need fixing, see the highlighted fields.' })
      requestAnimationFrame(() => document.querySelector<HTMLElement>('.dform-field.has-error input, .dform-field.has-error select, .dform-field.has-error textarea')?.focus())
      return
    }
    setBusy(true)
    try {
      // edits send only what changed (PATCH): untouched read-only or hidden fields never get in the way
      const changed = record ? fields.filter((f) => JSON.stringify(values[f.key]) !== JSON.stringify(initial[f.key])) : fields
      const data = toPayload(changed, values)
      if (record) {
        await api.patch(`/pages/${page.slug}/records/${record.id}/`, { data, version: record.version })
        setDirty(false)
        reload()
      } else {
        const created = await api.post<RecordRow>(`/pages/${page.slug}/records/`, { data })
        setDirty(false)
        // added from a parent record ("+ Add" on its table): back to it, where the new row shows
        const fromParent = parentLink && parentId && created.data[parentLink.key] === parentId
        navigate(fromParent ? backTo : `/app/${page.slug}/${created.id}`, { replace: true })
      }
    } catch (err) {
      handleError(err)
    } finally {
      setBusy(false)
    }
  }

  // a move asks for a note or a confirmation first when its workflow says so
  function startMove(t: Transition) {
    if (dirty) {
      setMessage({ text: 'Save your changes first.' })
      return
    }
    if (t.require_note) {
      setNote('')
      setNoting(t)
    } else if (!t.confirm || confirm(t.confirm)) {
      move(t)
    }
  }

  async function move(t: Transition, withNote = '') {
    if (!record) return
    setBusy(true)
    setMessage(null)
    try {
      await api.post(`/pages/${page.slug}/records/${record.id}/transition/`, { transition: t.key, note: withNote, version: record.version })
      setNoting(null)
      reload()
    } catch (err) {
      handleError(err)
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    if (!record || !confirm(`Delete ${record.number} and every record inside it? This can't be undone.`)) return
    setBusy(true)
    try {
      await api.delete(`/pages/${page.slug}/records/${record.id}/`)
      navigate(backTo, { replace: true })
    } catch (err) {
      handleError(err)
      setBusy(false)
    }
  }

  // Ctrl/⌘+S saves from anywhere in the form, including inside inputs
  const onKeyDown = (e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault()
      if (editable && !busy) save()
    }
  }

  return (
    <div className="page-container">
      <header className="page-head">
        <Link to={backTo} className="ui-icon-btn" aria-label={backTo === `/app/${page.slug}` ? `Back to ${page.title}` : 'Back to the record it sits inside'}>
          <FiArrowLeft />
        </Link>
        <div className="ui-grow">
          <nav className="crumbs" aria-label="Inside">
            {ancestors.map((a) =>
              a.page ? (
                <Link key={a.id} to={`/app/${a.page.slug}/${a.id}`} className="ui-link" title={a.page.title}>
                  <span className="mono">{a.number}</span> {a.title}
                </Link>
              ) : (
                <span key={a.id}>
                  <span className="mono">{a.number}</span> {a.title}
                </span>
              ),
            )}
            <Link to={`/app/${page.slug}`} className="ui-link">
              {page.title}
            </Link>
          </nav>
          <h1 className="page-title">
            {record ? (
              <>
                <span className="mono">{record.number}</span> {record.title}
              </>
            ) : (
              `New ${page.title.replace(/s$/, '').toLowerCase()}`
            )}
          </h1>
        </div>
        {record && page.workflow_enabled && <StatusBadge status={record.status} label={record.status_label} color={record.status_color} />}
      </header>

      {fields.length === 0 ? (
        <p className="ui-state">This page has no fields yet. An administrator can add them in the page builder.</p>
      ) : (
        <div className="record-layout">
          <div className="record-col">
            <form className="ui-card record-main" onSubmit={save} onKeyDown={onKeyDown} noValidate>
              {message && (
                <div className="ui-form-error" role="alert">
                  {message.text}{' '}
                  {message.conflict && (
                    <button type="button" className="btn btn-sm" onClick={reload}>
                      Load latest version
                    </button>
                  )}
                </div>
              )}
              {record && !editable && (
                <p className="ui-note">
                  {page.workflow_enabled
                    ? `This record is ${record.status_label.toLowerCase()}: you can view it but not change it now.`
                    : 'You can view this record but not change it.'}
                </p>
              )}
              <DynamicForm fields={fields} values={shown} errors={errors} refs={record?.refs} onChange={change} onBlur={blur}
                readOnly={!editable || busy} state={state} pageSlug={page.slug} people={record?.people} files={record?.files} />
              {editable && (
                <div className="ui-form-actions">
                  <Link to={backTo} className="btn">
                    Cancel
                  </Link>
                  <button className="btn btn-primary" disabled={busy || (!!record && !dirty)} aria-keyshortcuts="Control+S">
                    {busy ? 'Saving…' : record ? 'Save changes' : 'Create'}
                  </button>
                </div>
              )}
            </form>
            {record && <ChildRecords pageSlug={page.slug} recordId={record.id} version={record.version} />}
          </div>

          {record && (
            <aside className="record-side">
              {record.permissions && (record.permissions.transitions.length > 0 || record.permissions.can_delete) && (
                <section className="ui-card">
                  <h2 className="card-title">Actions</h2>
                  <div className="action-list">
                    {record.permissions.transitions.map((t) => (
                      <button key={t.key} type="button" disabled={busy} title={`Moves it to ${t.to_label}`}
                        className={`btn ${t.style === 'primary' ? 'btn-primary' : t.style === 'danger' ? 'btn-danger' : ''}`}
                        onClick={() => startMove(t)}>
                        <FiArrowRight /> {t.label}
                      </button>
                    ))}
                    {record.permissions.can_delete && (
                      <button type="button" className="btn btn-danger" onClick={remove} disabled={busy}>
                        <FiTrash2 /> Delete
                      </button>
                    )}
                  </div>
                </section>
              )}
              <section className="ui-card">
                <h2 className="card-title">Details</h2>
                <dl className="meta-list">
                  <dt>Created</dt>
                  <dd>
                    {formatDate(record.created)}
                    {record.created_by && ` by ${record.created_by.name}`}
                  </dd>
                  <dt>Last change</dt>
                  <dd>
                    {formatDate(record.updated)}
                    {record.updated_by && ` by ${record.updated_by.name}`}
                  </dd>
                  <dt>Version</dt>
                  <dd>{record.version}</dd>
                </dl>
              </section>
              <History page={page} record={record} />
              <RelatedRecords pageSlug={page.slug} recordId={record.id} version={record.version} />
            </aside>
          )}
        </div>
      )}

      <Modal open={!!noting} onClose={() => setNoting(null)} title={noting ? `${noting.label}: add a note` : ''}>
        <form
          className="ui-form"
          onSubmit={(e) => {
            e.preventDefault()
            if (noting) move(noting, note)
          }}
        >
          {noting?.confirm && <p>{noting.confirm}</p>}
          <label className="ui-field">
            <span>Note (kept in the history, shown to the author)</span>
            <textarea className="ui-control" required maxLength={500} autoFocus value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="ui-form-actions">
            <button type="button" className="btn" onClick={() => setNoting(null)}>
              Cancel
            </button>
            <button className={`btn ${noting?.style === 'danger' ? 'btn-danger' : 'btn-primary'}`} disabled={busy || !note.trim()}>
              {noting?.label}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

function History({ page, record }: { page: PageDef; record: RecordRow }) {
  const { data, error } = useGet<AuditEvent[]>(`/pages/${page.slug}/records/${record.id}/history/?v=${record.version}`)
  const labels = Object.fromEntries((page.fields ?? []).map((f) => [f.key, f.label]))
  const statusLabels = Object.fromEntries((page.workflow?.statuses ?? []).map((s) => [s.key, s.label]))
  return (
    <section className="ui-card">
      <h2 className="card-title">History</h2>
      {error ? <p className="ui-muted">{error}</p> : !data ? <Skeleton rows={3} /> : <ActivityFeed events={data} labels={labels} statusLabels={statusLabels} showRecord={false} />}
    </section>
  )
}
