import { useId, useState } from 'react'
import { api, errorText } from '../../lib/api'

type CheckResult = { ok: boolean; error: string | null; sample?: unknown; sample_error?: string; sample_record?: boolean }

// a text box for an expression (conditions, formulas, rules) with a "Check" button: the server parses it
// against the page's fields and, when the page has records, shows what it gives for the latest one
export default function ExpressionInput({ label, value, onChange, page, placeholder, hint, error, rows = 1 }: {
  label: string
  value: string
  onChange: (value: string) => void
  page?: string
  placeholder?: string
  hint?: string
  error?: string
  rows?: number
}) {
  const id = useId()
  const [result, setResult] = useState<CheckResult | null>(null)
  const [busy, setBusy] = useState(false)

  async function check() {
    setBusy(true)
    try {
      setResult(await api.post<CheckResult>('/builder/check-expression/', { expression: value, page }))
    } catch (err) {
      setResult({ ok: false, error: errorText(err) })
    } finally {
      setBusy(false)
    }
  }

  const shown = (v: unknown) => (v === null || v === undefined ? 'empty' : v === true ? 'true' : v === false ? 'false' : String(v))

  return (
    <div className="ui-field expr-field">
      <label htmlFor={id}>{label}</label>
      <div className="expr-row">
        <textarea id={id} className="ui-control mono" rows={rows} maxLength={1000} spellCheck={false} placeholder={placeholder}
          value={value} aria-invalid={error || (result && !result.ok) ? true : undefined}
          onChange={(e) => {
            onChange(e.target.value)
            setResult(null)
          }} />
        <button type="button" className="btn btn-sm" onClick={check} disabled={busy || !value.trim()}>
          Check
        </button>
      </div>
      {hint && <small className="ui-hint">{hint}</small>}
      {error && <small className="dform-error">{error}</small>}
      {result && !result.ok && <small className="dform-error">{result.error}</small>}
      {result?.ok && (
        <small className="try-ok">
          ✓ Valid
          {result.sample_error
            ? ` · on the latest record: ${result.sample_error}`
            : result.sample_record
              ? ` · on the latest record it gives ${shown(result.sample)}`
              : ''}
        </small>
      )}
    </div>
  )
}
