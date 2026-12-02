import { useState, type FormEvent } from 'react'
import { api, errorText, fieldErrors } from '../../lib/api'
import { keyFromLabel, toFormValue, toPayload } from '../../lib/fields'
import type { FieldDef, FieldType, Option, PageDef, Schema, ValidatorSpec } from '../../lib/types'
import { validateValue, type FormValue } from '../../lib/validate'
import DynamicForm from '../../components/form/DynamicForm'

type Draft = Omit<FieldDef, 'id' | 'position' | 'reference_page_title'>

const BLANK: Draft = {
  key: '', label: '', type: 'text', required: false, help_text: '', placeholder: '', default: null, options: [],
  validators: {}, reference_page: null, width: 'full', show_in_list: true, section: '',
}

// "value | Label" per line <-> [{value, label}]
const optionsToText = (options: Option[]) => options.map((o) => (o.label === o.value ? o.value : `${o.value} | ${o.label}`)).join('\n')
const textToOptions = (text: string): Option[] =>
  text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [value, ...rest] = line.split('|')
      const label = rest.join('|').trim()
      return { value: value.trim(), label: label || value.trim() }
    })

// add or edit one field: its type, rules and validators. The validator inputs come from the server's
// schema (GET /builder/schema/), so a validator added in fieldtypes.py shows up here by itself.
export default function FieldEditor({ page, field, schema, pages, onSaved, onCancel }: {
  page: PageDef
  field: FieldDef | null
  schema: Schema
  pages: PageDef[]
  onSaved: () => void
  onCancel: () => void
}) {
  const [d, setD] = useState<Draft>(() => (field ? { ...field } : BLANK))
  const [keyTouched, setKeyTouched] = useState(!!field)
  const [optionsText, setOptionsText] = useState(() => optionsToText(field?.options ?? []))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [sample, setSample] = useState<FormValue>(null)

  const locked = !!field && page.record_count > 0 // key and type are fixed once records exist
  const typeSpec = schema.types.find((t) => t.value === d.type)!
  const validatorSpecs = typeSpec.validators.map((name) => schema.validators.find((v) => v.name === name)!).filter(Boolean)
  const options = typeSpec.needs_options ? textToOptions(optionsText) : []

  const set = <K extends keyof Draft>(key: K, value: Draft[K]) =>
    setD((old) => ({ ...old, [key]: value, ...(key === 'label' && !keyTouched ? { key: keyFromLabel(String(value)) } : {}) }))

  const setValidator = (name: string, value: unknown) =>
    setD((old) => {
      const validators = { ...old.validators }
      if (value === '' || value === false || value === null || value === undefined) delete validators[name]
      else validators[name] = value
      return { ...old, validators }
    })

  const changeType = (type: FieldType) => {
    const spec = schema.types.find((t) => t.value === type)!
    // keep only the validators the new type understands
    const validators = Object.fromEntries(Object.entries(d.validators).filter(([k]) => spec.validators.includes(k)))
    setD((old) => ({ ...old, type, validators, default: null, reference_page: spec.needs_reference ? old.reference_page : null }))
    setSample(null)
  }

  // the field as it would be saved, for the default-value input and the "try it" box
  const preview: FieldDef = { ...d, id: 0, position: 0, reference_page_title: null, options, required: false }
  const previewWithRules: FieldDef = { ...preview, required: d.required }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setErrors({})
    setError(null)
    const defaultValue = d.type === 'reference' ? null : toPayload([preview], { [d.key]: toFormValue(preview, d.default) })[d.key]
    const body = { ...d, options, default: defaultValue }
    try {
      if (field) await api.patch(`/fields/${field.id}/`, body)
      else await api.post(`/pages/${page.slug}/fields/`, body)
      onSaved()
    } catch (err) {
      setErrors(fieldErrors(err))
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const err = (key: string) => errors[key] && <small className="dform-error">{errors[key]}</small>
  const sampleError = sample !== null ? validateValue(previewWithRules, sample) : null

  return (
    <form className="ui-form field-editor" onSubmit={submit} noValidate>
      {error && <p className="ui-form-error">{error}</p>}

      <div className="ui-form-row">
        <label className="ui-field">
          <span>Label *</span>
          <input className="ui-control" required maxLength={80} autoFocus value={d.label} onChange={(e) => set('label', e.target.value)} />
          {err('label')}
        </label>
        <label className="ui-field">
          <span>Key *</span>
          <input className="ui-control mono" required maxLength={50} disabled={locked} value={d.key}
            onChange={(e) => {
              setKeyTouched(true)
              set('key', e.target.value.toLowerCase())
            }} />
          <small className="ui-hint">{locked ? 'Fixed: this page has records.' : 'Name in the data and the API.'}</small>
          {err('key')}
        </label>
        <label className="ui-field">
          <span>Type *</span>
          <select className="ui-control" disabled={locked} value={d.type} onChange={(e) => changeType(e.target.value as FieldType)}>
            {schema.types.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
          {err('type')}
        </label>
      </div>

      {typeSpec.needs_reference && (
        <label className="ui-field">
          <span>Links to page *</span>
          <select className="ui-control" value={d.reference_page ?? ''} onChange={(e) => set('reference_page', e.target.value || null)}>
            <option value="">— pick a page —</option>
            {pages.map((p) => (
              <option key={p.slug} value={p.slug}>
                {p.title}
              </option>
            ))}
          </select>
          {err('reference_page')}
        </label>
      )}

      {typeSpec.needs_options && (
        <label className="ui-field">
          <span>Options * (one per line, "value | Label" or just a value)</span>
          <textarea className="ui-control mono" rows={5} value={optionsText} onChange={(e) => setOptionsText(e.target.value)} placeholder={'smb | Small business\nent | Enterprise'} />
          {err('options')}
        </label>
      )}

      <div className="ui-form-row">
        <label className="ui-field">
          <span>Help text</span>
          <input className="ui-control" maxLength={200} value={d.help_text} onChange={(e) => set('help_text', e.target.value)} />
        </label>
        <label className="ui-field">
          <span>{d.type === 'boolean' ? 'Checkbox text' : 'Placeholder'}</span>
          <input className="ui-control" maxLength={100} value={d.placeholder} onChange={(e) => set('placeholder', e.target.value)} />
        </label>
      </div>

      <div className="ui-form-row">
        <label className="ui-field">
          <span>Width</span>
          <select className="ui-control" value={d.width} onChange={(e) => set('width', e.target.value as Draft['width'])}>
            {schema.widths.map((w) => (
              <option key={w.value} value={w.value}>
                {w.label}
              </option>
            ))}
          </select>
        </label>
        <label className="ui-field">
          <span>Section</span>
          <input className="ui-control" maxLength={60} list="sections" placeholder="e.g. Billing" value={d.section} onChange={(e) => set('section', e.target.value)} />
          <datalist id="sections">
            {[...new Set((page.fields ?? []).map((f) => f.section).filter(Boolean))].map((s) => (
              <option key={s} value={s} />
            ))}
          </datalist>
        </label>
      </div>

      <div className="check-row">
        {d.type !== 'boolean' && (
          <label className="ui-check">
            <input type="checkbox" checked={d.required} onChange={(e) => set('required', e.target.checked)} />
            Required
          </label>
        )}
        <label className="ui-check">
          <input type="checkbox" checked={d.show_in_list} onChange={(e) => set('show_in_list', e.target.checked)} />
          Show as a column in the list
        </label>
      </div>

      {validatorSpecs.length > 0 && (
        <fieldset className="validator-box">
          <legend>Validation rules</legend>
          <div className="validator-grid">
            {validatorSpecs.map((spec) => (
              <ValidatorInput key={spec.name} spec={spec} value={d.validators[spec.name]} onChange={(v) => setValidator(spec.name, v)}
                hidden={spec.name === 'pattern_message' && !d.validators.pattern} />
            ))}
          </div>
          {err('validators')}
        </fieldset>
      )}

      {d.type !== 'reference' && (
        <div className="validator-box">
          <p className="dform-legend">Default value for new records</p>
          <DynamicForm
            fields={[{ ...preview, label: 'Default', help_text: '', width: 'full', section: '' }]}
            values={{ [d.key]: toFormValue(preview, d.default) }}
            errors={errors.default ? { [d.key]: errors.default } : {}}
            onChange={(_, value) => set('default', value)}
          />
        </div>
      )}

      {d.type !== 'reference' && d.key && (
        <div className="validator-box try-box">
          <p className="dform-legend">Try it: type a value to check it against the rules</p>
          <DynamicForm
            fields={[{ ...previewWithRules, label: d.label || 'Value', width: 'full', section: '' }]}
            values={{ [d.key]: sample ?? toFormValue(preview, null) }}
            errors={sampleError ? { [d.key]: sampleError } : {}}
            onChange={(_, value) => setSample(value)}
          />
          {sample !== null && !sampleError && <p className="try-ok">✓ Passes the rules checked in the browser. Uniqueness is checked on save.</p>}
        </div>
      )}

      <div className="ui-form-actions">
        <button type="button" className="btn" onClick={onCancel}>
          Cancel
        </button>
        <button className="btn btn-primary" disabled={busy || !d.label.trim() || !d.key}>
          {busy ? 'Saving…' : field ? 'Save field' : 'Add field'}
        </button>
      </div>
    </form>
  )
}

function ValidatorInput({ spec, value, onChange, hidden }: { spec: ValidatorSpec; value: unknown; onChange: (v: unknown) => void; hidden?: boolean }) {
  if (hidden) return null
  if (spec.kind === 'bool') {
    return (
      <label className="ui-check" title={spec.help}>
        <input type="checkbox" checked={value === true} onChange={(e) => onChange(e.target.checked)} />
        {spec.label}
      </label>
    )
  }
  const text = value === undefined || value === null ? '' : Array.isArray(value) ? value.join(', ') : String(value)
  const parse = (raw: string): unknown => {
    if (raw.trim() === '') return null
    if (spec.kind === 'int') return Number.isInteger(Number(raw)) ? Number(raw) : raw
    if (spec.kind === 'number') return Number.isFinite(Number(raw)) ? Number(raw) : raw
    return raw
  }
  return (
    <label className={`ui-field ${spec.kind === 'regex' || spec.kind === 'string' || spec.kind === 'list' ? 'is-wide' : ''}`}>
      <span>{spec.label}</span>
      <input
        className={`ui-control ${spec.kind === 'regex' ? 'mono' : ''}`}
        type={spec.kind === 'date' ? 'date' : spec.kind === 'int' || spec.kind === 'number' ? 'number' : 'text'}
        step={spec.kind === 'number' ? 'any' : undefined}
        value={text}
        onChange={(e) => onChange(parse(e.target.value))}
      />
      {spec.help && <small className="ui-hint">{spec.help}</small>}
    </label>
  )
}
