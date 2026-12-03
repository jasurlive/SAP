import { useState } from 'react'
import { FiArrowRight, FiCopy, FiPlus, FiTrash2 } from 'react-icons/fi'
import { useGet } from '../../hooks/GET/useGet'
import { refreshPages } from '../../hooks/GET/usePages'
import { api, errorText, fieldErrors } from '../../lib/api'
import { keyFromLabel } from '../../lib/fields'
import type { PageDef, Schema, StatusDef, StatusProfile, TransitionDef } from '../../lib/types'
import ExpressionInput from '../../components/builder/ExpressionInput'
import StatusBadge from '../../shared/StatusBadge'
import { ErrorState, Skeleton } from '../../shared/States'

// the page's workflow: its statuses and the moves between them. A workflow can be shared by several pages,
// so changes here apply to all of them (the header says which). Saved as a whole: PUT /status-profiles/<key>/
export default function WorkflowEditor({ page, schema }: { page: PageDef; schema: Schema }) {
  const profile = useGet<StatusProfile>(`/status-profiles/${page.status_profile}/?p=${page.updated}`)
  if (profile.error) return <ErrorState message={profile.error} onRetry={profile.retry} />
  if (!profile.data) return <Skeleton rows={6} height="2.4rem" />
  return <Editor key={profile.data.updated} page={page} schema={schema} profile={profile.data} reload={profile.retry} />
}

const NEW_STATUS: StatusDef = {
  key: '', label: '', category: 'open', color: '#7c8591', is_initial: false, owner_can_edit: true, locks_record: false, allow_delete: true, editable_fields: [],
}
const NEW_MOVE: TransitionDef = {
  key: '', label: '', source: null, target: '', min_role: 'member', owner_only: false, condition: '', require_note: false,
  required_fields: [], validate: false, confirm_text: '', style: 'default',
}

function Editor({ page, schema, profile, reload }: { page: PageDef; schema: Schema; profile: StatusProfile; reload: () => void }) {
  const [label, setLabel] = useState(profile.label)
  const [statuses, setStatuses] = useState<StatusDef[]>(profile.statuses)
  const [moves, setMoves] = useState<TransitionDef[]>(profile.transitions)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const fields = page.fields ?? []
  const others = profile.pages.filter((p) => p.slug !== page.slug)
  const inUse = (key: string) => (profile.status_counts[key] ?? 0) > 0
  const original = new Set(profile.statuses.map((s) => s.key))

  const setStatus = (i: number, patch: Partial<StatusDef>) =>
    setStatuses((list) => list.map((s, j) => (j === i ? { ...s, ...patch } : patch.is_initial ? { ...s, is_initial: false } : s)))
  const setMove = (i: number, patch: Partial<TransitionDef>) => setMoves((list) => list.map((m, j) => (j === i ? { ...m, ...patch } : m)))
  const statusLabel = (key: string | null) => (key === null ? 'any status' : (statuses.find((s) => s.key === key)?.label ?? key))

  async function save() {
    setBusy(true)
    setError(null)
    setSaved(false)
    try {
      await api.put(`/status-profiles/${profile.key}/`, { key: profile.key, label, description: profile.description, statuses, transitions: moves })
      setSaved(true)
      refreshPages()
      reload()
    } catch (err) {
      const perField = fieldErrors(err)
      setError(Object.values(perField).join(' ') || errorText(err))
    } finally {
      setBusy(false)
    }
  }

  // a private copy for this page: same statuses, so no record has to move
  async function copyForPage() {
    const name = prompt('Name of the new workflow', `${page.title} workflow`)
    if (!name) return
    setBusy(true)
    setError(null)
    try {
      const key = `${keyFromLabel(name).slice(0, 40) || 'workflow'}_${Date.now().toString(36).slice(-4)}`
      await api.post('/status-profiles/', { key, label: name, description: '', statuses, transitions: moves })
      await api.patch(`/pages/${page.slug}/`, { status_profile: key })
      refreshPages()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="ui-card settings-card-wide workflow-editor">
      <div className="wf-head">
        <label className="ui-field ui-grow">
          <span>Workflow name</span>
          <input className="ui-control" maxLength={80} value={label} onChange={(e) => setLabel(e.target.value)} />
        </label>
        <button type="button" className="btn" onClick={copyForPage} disabled={busy}>
          <FiCopy /> Copy for this page only
        </button>
      </div>
      <p className="ui-hint">
        {profile.is_system && 'Built-in workflow. '}
        {others.length
          ? `Shared with ${others.map((p) => p.title).join(', ')}: changes apply there too. Use “Copy for this page only” to change it just here.`
          : 'Only this page uses it.'}{' '}
        To use another workflow, pick it in Settings.
      </p>

      <div className="wf-graph" aria-label="Moves">
        {statuses.map((s) => (
          <StatusBadge key={s.key || s.label} status={s.key} label={`${s.label || '…'}${s.is_initial ? ' (start)' : ''}`} color={s.color} />
        ))}
      </div>

      <h3 className="card-title">Statuses</h3>
      <div className="wf-status-list">
        {statuses.map((s, i) => {
          const fixed = original.has(s.key) && inUse(s.key)
          return (
            <div key={i} className="wf-move wf-status" style={{ borderInlineStartColor: s.color }}>
              <div className="wf-head">
                <StatusBadge status={s.key} label={s.label || 'New status'} color={s.color} />
                {fixed && <span className="ui-hint">{profile.status_counts[s.key]} records</span>}
                <button type="button" className="ui-icon-btn is-danger ui-toolbar-end" aria-label={`Remove ${s.label}`} disabled={fixed}
                  title={fixed ? 'Records are in this status' : undefined}
                  onClick={() => {
                    setStatuses((list) => list.filter((_, j) => j !== i))
                    setMoves((list) => list.filter((m) => m.source !== s.key && m.target !== s.key))
                  }}>
                  <FiTrash2 />
                </button>
              </div>
              <div className="ui-form-row">
                <label className="ui-field">
                  <span>Label</span>
                  <input className="ui-control" maxLength={80} value={s.label}
                    onChange={(e) => setStatus(i, { label: e.target.value, ...(original.has(s.key) ? {} : { key: keyFromLabel(e.target.value) }) })} />
                </label>
                <label className="ui-field">
                  <span>Key</span>
                  <input className="ui-control mono" maxLength={50} value={s.key} disabled={fixed}
                    title={fixed ? 'Fixed: records use it' : undefined}
                    onChange={(e) => setStatus(i, { key: e.target.value.toLowerCase() })} />
                </label>
                <label className="ui-field">
                  <span>Kind</span>
                  <select className="ui-control" value={s.category} onChange={(e) => setStatus(i, { category: e.target.value as StatusDef['category'] })}>
                    {schema.status_categories.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="ui-field wf-color">
                  <span>Colour</span>
                  <input type="color" value={s.color} onChange={(e) => setStatus(i, { color: e.target.value })} />
                </label>
              </div>
              <div className="check-row">
                <label className="ui-check">
                  <input type="radio" name="initial" checked={s.is_initial} onChange={() => setStatus(i, { is_initial: true })} />
                  Start status
                </label>
                <label className="ui-check">
                  <input type="checkbox" checked={s.owner_can_edit} onChange={(e) => setStatus(i, { owner_can_edit: e.target.checked })} />
                  Owner can edit
                </label>
                <label className="ui-check">
                  <input type="checkbox" checked={s.locks_record} onChange={(e) => setStatus(i, { locks_record: e.target.checked })} />
                  Locked
                </label>
                <label className="ui-check">
                  <input type="checkbox" checked={s.allow_delete} onChange={(e) => setStatus(i, { allow_delete: e.target.checked })} />
                  Deletable
                </label>
              </div>
              <label className="ui-field">
                <span>Fields that stay editable (empty = all)</span>
                <KeyList value={s.editable_fields} options={fields.map((f) => f.key)} onChange={(v) => setStatus(i, { editable_fields: v })} label={`Editable fields ${i}`} />
              </label>
            </div>
          )
        })}
      </div>
      <button type="button" className="btn btn-sm" onClick={() => setStatuses((list) => [...list, { ...NEW_STATUS, is_initial: list.length === 0 }])}>
        <FiPlus /> Add status
      </button>

      <h3 className="card-title">Moves</h3>
      {moves.length === 0 && <p className="ui-muted">No moves: records stay in the start status (no approval).</p>}
      {moves.map((m, i) => (
        <div key={i} className="wf-move">
          <div className="wf-head">
            <strong>{m.label || 'New move'}</strong>
            <span className="ui-muted">
              {statusLabel(m.source)} <FiArrowRight aria-hidden /> {statusLabel(m.target || null)}
            </span>
            <button type="button" className="ui-icon-btn is-danger ui-toolbar-end" aria-label={`Remove ${m.label}`} onClick={() => setMoves((list) => list.filter((_, j) => j !== i))}>
              <FiTrash2 />
            </button>
          </div>
          <div className="ui-form-row">
            <label className="ui-field">
              <span>Button label</span>
              <input className="ui-control" maxLength={80} value={m.label}
                onChange={(e) => setMove(i, { label: e.target.value, ...(profile.transitions.some((t) => t.key === m.key) ? {} : { key: keyFromLabel(e.target.value) }) })} />
            </label>
            <label className="ui-field">
              <span>Key</span>
              <input className="ui-control mono" maxLength={50} value={m.key} onChange={(e) => setMove(i, { key: e.target.value.toLowerCase() })} />
            </label>
            <label className="ui-field">
              <span>From</span>
              <select className="ui-control" value={m.source ?? ''} onChange={(e) => setMove(i, { source: e.target.value || null })}>
                <option value="">Any status</option>
                {statuses.map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="ui-field">
              <span>To</span>
              <select className="ui-control" value={m.target} onChange={(e) => setMove(i, { target: e.target.value })}>
                <option value="">— pick —</option>
                {statuses.map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="ui-form-row">
            <label className="ui-field">
              <span>Who</span>
              <select className="ui-control" value={m.min_role} onChange={(e) => setMove(i, { min_role: e.target.value as TransitionDef['min_role'] })}>
                {schema.roles.map((r) => (
                  <option key={r} value={r}>
                    {r} and above
                  </option>
                ))}
              </select>
            </label>
            <label className="ui-field">
              <span>Button style</span>
              <select className="ui-control" value={m.style} onChange={(e) => setMove(i, { style: e.target.value as TransitionDef['style'] })}>
                {schema.transition_styles.map((st) => (
                  <option key={st.value} value={st.value}>
                    {st.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="ui-field">
              <span>Fields that must be filled</span>
              <KeyList value={m.required_fields} options={fields.map((f) => f.key)} onChange={(v) => setMove(i, { required_fields: v })} label="Required fields" />
            </label>
          </div>
          <div className="check-row">
            <label className="ui-check">
              <input type="checkbox" checked={m.owner_only} onChange={(e) => setMove(i, { owner_only: e.target.checked })} />
              Members only on their own records
            </label>
            <label className="ui-check">
              <input type="checkbox" checked={m.require_note} onChange={(e) => setMove(i, { require_note: e.target.checked })} />
              Needs a note
            </label>
            <label className="ui-check">
              <input type="checkbox" checked={m.validate} onChange={(e) => setMove(i, { validate: e.target.checked })} />
              Check all fields and rules first
            </label>
          </div>
          <ExpressionInput label="Only when (condition)" value={m.condition} onChange={(v) => setMove(i, { condition: v })} page={page.slug}
            placeholder='total <= 10000 or me.role == "admin"' hint="The button shows only when this is true. Empty = always." />
          <label className="ui-field">
            <span>Ask to confirm</span>
            <input className="ui-control" maxLength={200} placeholder="Approve {number}?" value={m.confirm_text} onChange={(e) => setMove(i, { confirm_text: e.target.value })} />
            <small className="ui-hint">Shown before the move runs; {'{field_key}'} and {'{number}'} are filled in.</small>
          </label>
        </div>
      ))}
      <button type="button" className="btn btn-sm" onClick={() => setMoves((list) => [...list, { ...NEW_MOVE }])} disabled={statuses.length < 2}>
        <FiPlus /> Add move
      </button>

      {error && (
        <p className="ui-form-error" role="alert">
          {error}
        </p>
      )}
      <div className="ui-form-actions">
        {saved && <span className="try-ok">✓ Saved</span>}
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>
          {busy ? 'Saving…' : 'Save workflow'}
        </button>
      </div>
    </section>
  )
}

// a few field keys, picked from the page's fields (comma separated, checked by the server)
function KeyList({ value, options, onChange, label }: { value: string[]; options: string[]; onChange: (v: string[]) => void; label: string }) {
  const [text, setText] = useState(value.join(', '))
  const listId = `keys-${label.replace(/\s/g, '')}`
  return (
    <>
      <input className="ui-control mono" aria-label={label} placeholder="all" list={listId} value={text}
        onChange={(e) => {
          setText(e.target.value)
          onChange(e.target.value.split(',').map((k) => k.trim()).filter(Boolean))
        }} />
      <datalist id={listId}>
        {options.map((o) => (
          <option key={o} value={o} />
        ))}
      </datalist>
    </>
  )
}
