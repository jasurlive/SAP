import { useEffect, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { FiArrowLeft, FiCheck, FiRotateCcw, FiSend, FiTrash2, FiX } from 'react-icons/fi'
import { useGet } from '../../hooks/GET/useGet'
import { usePage } from '../../hooks/GET/usePages'
import { api, ApiError, errorText, fieldErrors } from '../../lib/api'
import { initialValues, toPayload } from '../../lib/fields'
import { formatDate } from '../../lib/format'
import type { AuditEvent, FieldDef, PageDef, RecordRow, Transition } from '../../lib/types'
import { validateAll, validateValue, type FormValue } from '../../lib/validate'
import DynamicForm from '../../components/form/DynamicForm'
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
    />
  )
}

function RecordEditor({ page, record, reload }: { page: PageDef; record: RecordRow | null; reload: () => void }) {
  const navigate = useNavigate()
  const fields: FieldDef[] = page.fields ?? []
  const editable = record ? record.permissions.can_edit : page.permissions.can_create
  const [values, setValues] = useState<Record<string, FormValue>>(() => initialValues(fields, record?.data))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ text: string; conflict?: boolean } | null>(null)
  const [rejecting, setRejecting] = useState<Transition | null>(null)
  const [note, setNote] = useState('')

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
        const msg = validateValue(field, value)
        if (msg) next[key] = msg
        else delete next[key]
        return next
      })
    }
  }

  const blur = (key: string) => {
    const field = fields.find((f) => f.key === key)
    if (!field) return
    const msg = validateValue(field, values[key] ?? null)
    setErrors((e) => {
      const next = { ...e }
      if (msg) next[key] = msg
      else delete next[key]
      return next
    })
  }

  function handleError(err: unknown) {
    const perField = fieldErrors(err, 'data')
    setErrors(perField)
    if (err instanceof ApiError && err.status === 409) setMessage({ text: err.message, conflict: true })
    else setMessage({ text: errorText(err) })
    // bring the first problem into view
    requestAnimationFrame(() => document.querySelector<HTMLElement>('.dform-field.has-error input, .dform-field.has-error select, .dform-field.has-error textarea')?.focus())
  }

  async function save(e?: FormEvent) {
    e?.preventDefault()
    setMessage(null)
    const local = validateAll(fields, values)
    if (Object.keys(local).length) {
      setErrors(local)
      setMessage({ text: 'Some values need fixing, see the highlighted fields.' })
      requestAnimationFrame(() => document.querySelector<HTMLElement>('.dform-field.has-error input, .dform-field.has-error select, .dform-field.has-error textarea')?.focus())
      return
    }
    setBusy(true)
    try {
      const data = toPayload(fields, values)
      if (record) {
        await api.patch(`/pages/${page.slug}/records/${record.id}/`, { data, version: record.version })
        setDirty(false)
        reload()
      } else {
        const created = await api.post<RecordRow>(`/pages/${page.slug}/records/`, { data })
        setDirty(false)
        navigate(`/app/${page.slug}/${created.id}`, { replace: true })
      }
    } catch (err) {
      handleError(err)
    } finally {
      setBusy(false)
    }
  }

  async function move(t: Transition, withNote = '') {
    if (!record) return
    if (dirty) {
      setMessage({ text: 'Save your changes first.' })
      return
    }
    setBusy(true)
    setMessage(null)
    try {
      await api.post(`/pages/${page.slug}/records/${record.id}/transition/`, { to: t.to, note: withNote, version: record.version })
      setRejecting(null)
      reload()
    } catch (err) {
      handleError(err)
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    if (!record || !confirm(`Delete ${record.number}? This can't be undone.`)) return
    setBusy(true)
    try {
      await api.delete(`/pages/${page.slug}/records/${record.id}/`)
      navigate(`/app/${page.slug}`, { replace: true })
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

  const TRANSITION_ICON: Record<string, ReactNode> = { submitted: <FiSend />, approved: <FiCheck />, rejected: <FiX />, draft: <FiRotateCcw /> }

  return (
    <div className="page-container">
      <header className="page-head">
        <Link to={`/app/${page.slug}`} className="ui-icon-btn" aria-label={`Back to ${page.title}`}>
          <FiArrowLeft />
        </Link>
        <div className="ui-grow">
          <p className="ui-muted">{page.title}</p>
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
        {record && page.workflow_enabled && <StatusBadge status={record.status} label={record.status_label} />}
      </header>

      {fields.length === 0 ? (
        <p className="ui-state">This page has no fields yet. An administrator can add them in the page builder.</p>
      ) : (
        <div className="record-layout">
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
                {record.status === 'approved'
                  ? 'Approved records are locked.'
                  : record.status === 'submitted'
                    ? 'Submitted for approval: only managers can change it now.'
                    : "You can view this record but not change it."}
              </p>
            )}
            <DynamicForm fields={fields} values={values} errors={errors} refs={record?.refs} onChange={change} onBlur={blur} readOnly={!editable || busy} />
            {editable && (
              <div className="ui-form-actions">
                <Link to={`/app/${page.slug}`} className="btn">
                  Cancel
                </Link>
                <button className="btn btn-primary" disabled={busy || (!!record && !dirty)} aria-keyshortcuts="Control+S">
                  {busy ? 'Saving…' : record ? 'Save changes' : 'Create'}
                </button>
              </div>
            )}
          </form>

          {record && (
            <aside className="record-side">
              {(record.permissions.transitions.length > 0 || record.permissions.can_delete) && (
                <section className="ui-card">
                  <h2 className="card-title">Actions</h2>
                  <div className="action-list">
                    {record.permissions.transitions.map((t) => (
                      <button key={t.to} type="button" disabled={busy}
                        className={`btn ${t.to === 'approved' || t.to === 'submitted' ? 'btn-primary' : ''} ${t.to === 'rejected' ? 'btn-danger' : ''}`}
                        onClick={() => (t.to === 'rejected' ? setRejecting(t) : move(t))}>
                        {TRANSITION_ICON[t.to]} {t.label}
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
            </aside>
          )}
        </div>
      )}

      <Modal open={!!rejecting} onClose={() => setRejecting(null)} title="Reject record">
        <form
          className="ui-form"
          onSubmit={(e) => {
            e.preventDefault()
            if (rejecting) move(rejecting, note)
          }}
        >
          <label className="ui-field">
            <span>Reason (shown to the author)</span>
            <textarea className="ui-control" required maxLength={500} autoFocus value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="ui-form-actions">
            <button type="button" className="btn" onClick={() => setRejecting(null)}>
              Cancel
            </button>
            <button className="btn btn-primary" disabled={busy || !note.trim()}>
              Reject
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
  return (
    <section className="ui-card">
      <h2 className="card-title">History</h2>
      {error ? <p className="ui-muted">{error}</p> : !data ? <Skeleton rows={3} /> : <ActivityFeed events={data} labels={labels} showRecord={false} />}
    </section>
  )
}
