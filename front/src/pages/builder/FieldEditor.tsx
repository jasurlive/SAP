import { useState, type FormEvent } from 'react'
import { api, errorText, fieldErrors } from '../../lib/api'
import { keyFromLabel, toFormValue, toPayload } from '../../lib/fields'
import type { FieldDef, FieldType, Option, PageDef, RollupDef, Schema, ValidatorSpec } from '../../lib/types'
import { useGet } from '../../hooks/GET/useGet'
import { validateValue, type FormValue } from '../../lib/validate'
import DynamicForm from '../../components/form/DynamicForm'
import ExpressionInput from '../../components/builder/ExpressionInput'

type Draft = Omit<FieldDef, 'id' | 'position' | 'reference_page_title'>

const BLANK: Draft = {
  key: '', label: '', type: 'text', required: false, help_text: '', placeholder: '', default: null, options: [],
  validators: {}, reference_page: null, width: 'full', show_in_list: true, section: '',
  visible_when: '', required_when: '', readonly_when: '', expression: '', result_type: '', rollup: null, is_parent_link: false,
}

const NEW_ROLLUP: RollupDef = { link: '', agg: 'count', field: '', filter: '' }
const AGG_LABELS: Record<RollupDef['agg'], string> = { count: 'Count records', sum: 'Sum of', min: 'Smallest', max: 'Largest', avg: 'Average of' }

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
  const computed = typeSpec.computed // formulas and summaries: calculated by the server
  const isRollup = typeSpec.rollup
  const [showConditions, setShowConditions] = useState(!!(field?.visible_when || field?.required_when || field?.readonly_when))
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
    setD((old) => ({
      ...old, type, validators, default: null, reference_page: spec.needs_reference ? old.reference_page : null,
      is_parent_link: type === 'reference' && old.is_parent_link,
      result_type: spec.computed && !spec.rollup ? old.result_type || 'decimal' : '',
      rollup: spec.rollup ? old.rollup ?? NEW_ROLLUP : null,
    }))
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
    const defaultValue = d.type === 'reference' || computed ? null : toPayload([preview], { [d.key]: toFormValue(preview, d.default) })[d.key]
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

      {d.type === 'reference' && (
        <label className="ui-check">
          <input type="checkbox" checked={d.is_parent_link} onChange={(e) => set('is_parent_link', e.target.checked)}
            disabled={!d.is_parent_link && (page.fields ?? []).some((f) => f.is_parent_link && f.id !== field?.id)} />
          <span>
            Parent link: each record sits inside the linked record
            <small className="ui-hint">
              {' '}
              The linked record lists these records as a table with “+ Add”, and deleting it deletes them too.
              {d.reference_page === page.slug && ' Linking to this same page nests records in records as deep as you like (tasks and sub-tasks).'}
              {(page.fields ?? []).some((f) => f.is_parent_link && f.id !== field?.id) && ' Another field of this page is already its parent link.'}
            </small>
          </span>
          {err('is_parent_link')}
        </label>
      )}

      {isRollup && (
        <RollupEditor page={page} pages={pages} draft={d} error={errors.rollup ?? errors.reference_page}
          setSource={(slug) => set('reference_page', slug)} setRollup={(r) => set('rollup', r)}
          places={d.validators.decimal_places as number | undefined} setPlaces={(n) => setValidator('decimal_places', n)} />
      )}

      {computed && !isRollup && (
        <fieldset className="validator-box">
          <legend>Formula</legend>
          <ExpressionInput label="Calculate as *" value={d.expression} onChange={(v) => set('expression', v)} page={page.slug} rows={2}
            placeholder="quantity * product.price * (1 - coalesce(discount, 0) / 100)" error={errors.expression}
            hint="Use field keys; read a linked record's field with a dot (customer.segment). Recalculated and stored on every save." />
          <div className="ui-form-row">
            <label className="ui-field">
              <span>Result</span>
              <select className="ui-control" value={d.result_type || 'decimal'} onChange={(e) => set('result_type', e.target.value as Draft['result_type'])}>
                {schema.result_types.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </label>
            {(d.result_type || 'decimal') === 'decimal' && (
              <label className="ui-field">
                <span>Round to decimal places</span>
                <input className="ui-control" type="number" min={0} max={10} value={String(d.validators.decimal_places ?? '')}
                  onChange={(e) => setValidator('decimal_places', e.target.value === '' ? null : Number(e.target.value))} />
              </label>
            )}
          </div>
          <FunctionList functions={schema.functions} />
        </fieldset>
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
        {d.type !== 'boolean' && !computed && (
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

      <div className="validator-box">
        <button type="button" className="btn btn-sm" aria-expanded={showConditions} onClick={() => setShowConditions((x) => !x)}>
          {showConditions ? '▾' : '▸'} Conditions {d.visible_when || d.required_when || d.readonly_when ? '(set)' : ''}
        </button>
        {showConditions && (
          <div>
            <p className="ui-hint">
              Expressions over this record's fields, e.g. <span className="mono">delivery == "express"</span>,{' '}
              <span className="mono">status != "draft"</span>, <span className="mono">total &gt; 1000 and me.role == "member"</span>. Leave empty for “always”.
            </p>
            <ExpressionInput label="Show only when" value={d.visible_when} onChange={(v) => set('visible_when', v)} page={page.slug}
              error={errors.visible_when} hint="Hidden fields are not checked and keep their stored value." />
            {!computed && (
              <>
                <ExpressionInput label="Required when" value={d.required_when} onChange={(v) => set('required_when', v)} page={page.slug}
                  error={errors.required_when} />
                <ExpressionInput label="Read-only when" value={d.readonly_when} onChange={(v) => set('readonly_when', v)} page={page.slug}
                  error={errors.readonly_when} hint="People can't change it then; formulas and the workflow still can." />
              </>
            )}
          </div>
        )}
      </div>

      {validatorSpecs.length > 0 && !computed && (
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

      {d.type !== 'reference' && !computed && (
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

      {d.type !== 'reference' && !computed && d.key && (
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
    <label className={`ui-field ${['regex', 'string', 'list', 'extensions'].includes(spec.kind) ? 'is-wide' : ''}`}>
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

function FunctionList({ functions }: { functions: Schema['functions'] }) {
  return (
    <details>
      <summary className="ui-hint">Functions you can use</summary>
      <p className="fn-list">
        {functions.map((f) => (
          <span key={f.name} className="ui-badge is-muted mono" title={f.help}>
            {f.name}()
          </span>
        ))}
      </p>
    </details>
  )
}

// "Summary of linked records": count / sum / ... of another page's records that link to this one,
// e.g. Spare parts → On hand = sum of Stock moves.qty where Stock moves.part is this part
function RollupEditor({ page, pages, draft, error, setSource, setRollup, places, setPlaces }: {
  page: PageDef
  pages: PageDef[]
  draft: Draft
  error?: string
  setSource: (slug: string | null) => void
  setRollup: (r: RollupDef) => void
  places?: number
  setPlaces: (n: number | null) => void
}) {
  const r = draft.rollup ?? NEW_ROLLUP
  const source = useGet<PageDef>(draft.reference_page ? `/pages/${draft.reference_page}/` : '')
  const fields = source.data?.fields ?? []
  const links = fields.filter((f) => f.type === 'reference' && f.reference_page === page.slug)
  const numbers = fields.filter((f) => ['integer', 'decimal'].includes(f.type) || (['computed', 'rollup'].includes(f.type) && ['integer', 'decimal', ''].includes(f.result_type)))
  const set = (patch: Partial<RollupDef>) => setRollup({ ...r, ...patch })

  return (
    <fieldset className="validator-box">
      <legend>Summary</legend>
      <div className="ui-form-row">
        <label className="ui-field">
          <span>Records of page *</span>
          <select className="ui-control" value={draft.reference_page ?? ''} onChange={(e) => {
            setSource(e.target.value || null)
            setRollup({ ...NEW_ROLLUP, agg: r.agg })
          }}>
            <option value="">— pick a page —</option>
            {pages.map((p) => (
              <option key={p.slug} value={p.slug}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
        <label className="ui-field">
          <span>Linked through *</span>
          <select className="ui-control" value={r.link} disabled={!draft.reference_page} onChange={(e) => set({ link: e.target.value })}>
            <option value="">— its link to {page.title} —</option>
            {links.map((f) => (
              <option key={f.key} value={f.key}>
                {f.label}
              </option>
            ))}
          </select>
          {draft.reference_page && source.data && links.length === 0 && (
            <small className="dform-error">{source.data.title} has no field linking to {page.title}. Add one there first.</small>
          )}
        </label>
      </div>
      <div className="ui-form-row">
        <label className="ui-field">
          <span>Calculate</span>
          <select className="ui-control" value={r.agg} onChange={(e) => set({ agg: e.target.value as RollupDef['agg'] })}>
            {(Object.keys(AGG_LABELS) as RollupDef['agg'][]).map((a) => (
              <option key={a} value={a}>
                {AGG_LABELS[a]}
              </option>
            ))}
          </select>
        </label>
        {r.agg !== 'count' && (
          <label className="ui-field">
            <span>Number field *</span>
            <select className="ui-control" value={r.field} onChange={(e) => set({ field: e.target.value })}>
              <option value="">— pick —</option>
              {numbers.map((f) => (
                <option key={f.key} value={f.key}>
                  {f.label}
                </option>
              ))}
            </select>
          </label>
        )}
        {r.agg !== 'count' && (
          <label className="ui-field">
            <span>Round to decimal places</span>
            <input className="ui-control" type="number" min={0} max={10} value={places ?? ''} onChange={(e) => setPlaces(e.target.value === '' ? null : Number(e.target.value))} />
          </label>
        )}
      </div>
      <ExpressionInput label="Only records where (optional)" value={r.filter} onChange={(v) => set({ filter: v })} page={draft.reference_page ?? undefined}
        placeholder='direction == "out" and status != "cancelled"' hint={`Reads the fields of ${source.data?.title ?? 'that page'} and its status.`} />
      {error && <small className="dform-error">{error}</small>}
      <p className="ui-hint">Kept up to date whenever one of those records is added, changed or deleted.</p>
    </fieldset>
  )
}
