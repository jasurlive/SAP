import { useId } from 'react'
import { displayValue, isDerived } from '../../lib/fields'
import type { FieldDef, FileInfo, Person, RefInfo, Rules } from '../../lib/types'
import type { FormState, FormValue } from '../../lib/validate'
import FileInput from './FileInput'
import PersonPicker from './PersonPicker'
import ReferencePicker from './ReferencePicker'

type Props = {
  fields: FieldDef[]
  values: Record<string, FormValue>
  errors: Record<string, string>
  refs?: Record<string, RefInfo>
  onChange: (key: string, value: FormValue) => void
  onBlur?: (key: string) => void
  readOnly?: boolean
  // from the server (POST records/preview/): conditions decide which fields show, lock or are required
  state?: FormState
  pageSlug?: string // where file fields upload to
  people?: Record<string, Person>
  files?: FileInfo[]
}

// renders any page's form from its field definitions: sections, widths, one input per type
export default function DynamicForm({ fields, values, errors, refs, onChange, onBlur, readOnly, state, pageSlug, people, files }: Props) {
  // sections in the order their first field appears; hidden fields are left out
  const sections: { name: string; fields: FieldDef[] }[] = []
  for (const field of fields) {
    if (state?.hidden.has(field.key)) continue
    const name = field.section.trim()
    const section = sections.find((s) => s.name === name)
    if (section) section.fields.push(field)
    else sections.push({ name, fields: [field] })
  }

  return (
    <div className="dform">
      {sections.map((section) => (
        <fieldset key={section.name || '_'} className="dform-section" disabled={readOnly}>
          {section.name && <legend className="dform-legend">{section.name}</legend>}
          <div className="dform-grid">
            {section.fields.map((field) => (
              <FieldInput
                key={field.key}
                field={field}
                value={values[field.key] ?? null}
                error={errors[field.key]}
                current={refs?.[field.key]}
                pageSlug={pageSlug}
                people={people}
                files={files}
                onChange={(v) => onChange(field.key, v)}
                onBlur={() => onBlur?.(field.key)}
                readOnly={readOnly}
                locked={!!state?.readonly.has(field.key)}
                required={field.required || !!state?.required.has(field.key)}
              />
            ))}
          </div>
        </fieldset>
      ))}
    </div>
  )
}

const INPUT_TYPE: Partial<Record<FieldDef['type'], string>> = {
  text: 'text', email: 'email', url: 'url', phone: 'tel', integer: 'text', decimal: 'text', date: 'date', datetime: 'datetime-local',
}
const INPUT_MODE: Partial<Record<FieldDef['type'], 'numeric' | 'decimal' | 'email' | 'tel' | 'url'>> = {
  integer: 'numeric', decimal: 'decimal', email: 'email', phone: 'tel', url: 'url',
}

function FieldInput({ field, value, error, current, onChange, onBlur, readOnly, locked, required, pageSlug, people, files }: {
  field: FieldDef
  value: FormValue
  error?: string
  current?: RefInfo
  pageSlug?: string
  people?: Record<string, Person>
  files?: FileInfo[]
  onChange: (v: FormValue) => void
  onBlur: () => void
  readOnly?: boolean
  locked?: boolean
  required: boolean
}) {
  const id = useId()
  const hintId = `${id}-hint`
  const errorId = `${id}-error`
  const describedBy = [field.help_text && hintId, error && errorId].filter(Boolean).join(' ') || undefined
  const v = field.validators as Rules
  const common = {
    id,
    'aria-invalid': error ? true : undefined,
    'aria-describedby': describedBy,
    'aria-required': required || undefined,
    onBlur,
  }

  let control
  switch (field.type) {
    case 'user':
      control = (
        <PersonPicker id={id} value={typeof value === 'number' ? value : null} current={typeof value === 'number' ? people?.[String(value)] : undefined}
          onChange={onChange} onBlur={onBlur} describedBy={describedBy} invalid={!!error} placeholder={field.placeholder} />
      )
      break
    case 'file':
      control = pageSlug ? (
        <FileInput id={id} pageSlug={pageSlug} fieldKey={field.key} value={Array.isArray(value) ? value : []} known={files ?? []}
          onChange={onChange} readOnly={readOnly || locked} rules={field.validators as Rules} describedBy={describedBy} />
      ) : (
        <span className="ui-muted">Files can be attached on real records.</span>
      )
      break
    case 'rollup':
    case 'computed': {
      const shown = displayValue(field, { data: { [field.key]: value === '' ? null : value }, refs: {} })
      control = (
        <output id={id} className="ui-control dform-computed" aria-describedby={describedBy} aria-live="polite">
          {shown || '—'}
        </output>
      )
      break
    }
    case 'textarea':
      control = (
        <textarea {...common} className="ui-control" rows={4} maxLength={v.max_length} placeholder={field.placeholder}
          value={String(value ?? '')} onChange={(e) => onChange(e.target.value)} />
      )
      break
    case 'boolean':
      control = (
        <label className="ui-check">
          <input {...common} type="checkbox" checked={value === true} onChange={(e) => onChange(e.target.checked)} />
          <span>{field.placeholder || 'Yes'}</span>
        </label>
      )
      break
    case 'select':
      control = (
        <select {...common} className="ui-control" value={String(value ?? '')} onChange={(e) => onChange(e.target.value)}>
          <option value="">{field.placeholder || '—'}</option>
          {field.options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      )
      break
    case 'multiselect': {
      const picked = Array.isArray(value) ? value : []
      control = (
        <div className="chip-group" role="group" aria-labelledby={`${id}-label`} aria-describedby={describedBy} onBlur={onBlur}>
          {field.options.map((o) => {
            const on = picked.includes(o.value)
            return (
              <label key={o.value} className={`chip ${on ? 'is-on' : ''}`}>
                <input type="checkbox" checked={on}
                  onChange={() => onChange(on ? picked.filter((p) => p !== o.value) : [...picked, o.value])} />
                {o.label}
              </label>
            )
          })}
        </div>
      )
      break
    }
    case 'reference':
      control = (
        <ReferencePicker id={id} pageSlug={field.reference_page} value={typeof value === 'number' ? value : null} current={current}
          onChange={(v) => onChange(v)} onBlur={onBlur} disabled={readOnly} invalid={!!error} describedBy={describedBy} />
      )
      break
    default:
      control = (
        <input
          {...common}
          className="ui-control"
          type={INPUT_TYPE[field.type] ?? 'text'}
          inputMode={INPUT_MODE[field.type]}
          maxLength={v.max_length}
          min={field.type === 'date' ? v.min_date : undefined}
          max={field.type === 'date' ? v.max_date : undefined}
          placeholder={field.placeholder}
          value={String(value ?? '')}
          onChange={(e) => onChange(e.target.value)}
          autoComplete="off"
        />
      )
  }

  return (
    <div className={`ui-field dform-field w-${field.width} ${error ? 'has-error' : ''} ${locked ? 'is-locked' : ''}`}>
      <label htmlFor={field.type === 'multiselect' || field.type === 'boolean' || isDerived(field) || field.type === 'file' ? undefined : id} id={`${id}-label`} className="dform-label">
        {field.label}
        {required && <span className="dform-required" aria-hidden> *</span>}
        {locked && !readOnly && <span className="ui-muted dform-lock"> (locked)</span>}
      </label>
      {locked && !isDerived(field) && field.type !== 'file' ? <fieldset disabled className="dform-locked">{control}</fieldset> : control}
      {field.help_text && (
        <small id={hintId} className="ui-hint">
          {field.help_text}
        </small>
      )}
      {error && (
        <small id={errorId} className="dform-error" role="alert">
          {error}
        </small>
      )}
    </div>
  )
}
