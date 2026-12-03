import { useState } from 'react'
import { FiPlus, FiTrash2 } from 'react-icons/fi'
import { refreshPages } from '../../hooks/GET/usePages'
import { api, errorText, fieldErrors } from '../../lib/api'
import type { PageDef, RuleDef } from '../../lib/types'
import ExpressionInput from '../../components/builder/ExpressionInput'

type Draft = Omit<RuleDef, 'id' | 'position'> & { id?: number }

const BLANK: Draft = { condition: '', message: '', field_key: '', applies_on: [], active: true }

// cross-field checks: "the condition must be true, else show the message". The server runs them on every
// save (after the field checks), so they hold for the browser, imports and the API alike
export default function RulesEditor({ page }: { page: PageDef }) {
  const rules = page.rules ?? []
  const [adding, setAdding] = useState(false)
  return (
    <section className="settings-card-wide">
      <p className="ui-note">
        A rule blocks saving when its condition is false, e.g. <span className="mono">delivery_date &gt;= order_date</span> with the message
        “Delivery can't be before the order”. Rules run on the server after every field check.
      </p>
      <div className="rule-list">
        {rules.map((r) => (
          <RuleCard key={`${r.id}-${page.updated}`} page={page} rule={r} />
        ))}
        {rules.length === 0 && !adding && <p className="ui-state">No rules yet.</p>}
        {adding && <RuleCard page={page} rule={BLANK} onDone={() => setAdding(false)} />}
      </div>
      {!adding && (
        <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
          <FiPlus /> Add rule
        </button>
      )}
    </section>
  )
}

function RuleCard({ page, rule, onDone }: { page: PageDef; rule: Draft; onDone?: () => void }) {
  const [d, setD] = useState<Draft>(rule)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const moves = new Set((page.workflow?.transitions ?? []).map((t) => t.key))
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setD((old) => ({ ...old, [key]: value }))
  const when = ['create', 'update', 'transition', ...[...moves].map((m) => `transition:${m}`)]
  const toggleWhen = (w: string) => set('applies_on', d.applies_on.includes(w) ? d.applies_on.filter((x) => x !== w) : [...d.applies_on, w])

  async function save() {
    setBusy(true)
    setErrors({})
    setError(null)
    const body = { condition: d.condition, message: d.message, field_key: d.field_key, applies_on: d.applies_on, active: d.active }
    try {
      if (d.id) await api.patch(`/rules/${d.id}/`, body)
      else await api.post(`/pages/${page.slug}/rules/`, body)
      refreshPages()
      onDone?.()
    } catch (err) {
      setErrors(fieldErrors(err))
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    if (!d.id) return onDone?.()
    if (!confirm(`Delete the rule “${d.message}”?`)) return
    setBusy(true)
    try {
      await api.delete(`/rules/${d.id}/`)
      refreshPages()
    } catch (err) {
      setError(errorText(err))
      setBusy(false)
    }
  }

  return (
    <div className="ui-card wf-move">
      <ExpressionInput label="Must be true" value={d.condition} onChange={(v) => set('condition', v)} page={page.slug} rows={2}
        placeholder='coalesce(discount, 0) <= 20 or customer.segment == "ent"' error={errors.condition} />
      <div className="ui-form-row">
        <label className="ui-field">
          <span>Message when it isn't</span>
          <input className="ui-control" maxLength={200} value={d.message} onChange={(e) => set('message', e.target.value)} />
          {errors.message && <small className="dform-error">{errors.message}</small>}
        </label>
        <label className="ui-field">
          <span>Show next to</span>
          <select className="ui-control" value={d.field_key} onChange={(e) => set('field_key', e.target.value)}>
            <option value="">Top of the form</option>
            {(page.fields ?? []).map((f) => (
              <option key={f.key} value={f.key}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="check-row">
        <span className="ui-muted">Check on:</span>
        {when.map((w) => (
          <label key={w} className="ui-check">
            <input type="checkbox" checked={d.applies_on.includes(w)} onChange={() => toggleWhen(w)} />
            {w === 'transition' ? 'any move' : w.replace('transition:', 'move ')}
          </label>
        ))}
        <span className="ui-hint">{d.applies_on.length ? '' : '(none ticked = always)'}</span>
      </div>
      <div className="wf-head">
        <label className="ui-check">
          <input type="checkbox" checked={d.active} onChange={(e) => set('active', e.target.checked)} />
          Active
        </label>
        {error && <span className="dform-error">{error}</span>}
        <span className="ui-grow" />
        <button type="button" className="ui-icon-btn is-danger" aria-label="Delete rule" onClick={remove} disabled={busy}>
          <FiTrash2 />
        </button>
        {onDone && !d.id && (
          <button type="button" className="btn" onClick={onDone}>
            Cancel
          </button>
        )}
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy || !d.condition.trim() || !d.message.trim()}>
          {busy ? 'Saving…' : d.id ? 'Save rule' : 'Add rule'}
        </button>
      </div>
    </div>
  )
}
