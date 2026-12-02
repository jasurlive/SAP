import { useId } from 'react'
import type { FieldDef, RefInfo, Rules } from '../../lib/types'
import type { FormValue } from '../../lib/validate'
import ReferencePicker from './ReferencePicker'

type Props = {
  fields: FieldDef[]
  values: Record<string, FormValue>
  errors: Record<string, string>
  refs?: Record<string, RefInfo>
  onChange: (key: string, value: FormValue) => void
  onBlur?: (key: string) => void
  readOnly?: boolean
}

// renders any page's form from its field definitions: sections, widths, one input per type
export default function DynamicForm({ fields, values, errors, refs, onChange, onBlur, readOnly }: Props) {
  // sections in the order their first field appears
  const sections: { name: string; fields: FieldDef[] }[] = []
  for (const field of fields) {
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
                onChange={(v) => onChange(field.key, v)}
                onBlur={() => onBlur?.(field.key)}
                readOnly={readOnly}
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

function FieldInput({ field, value, error, current, onChange, onBlur, readOnly }: {
  field: FieldDef
  value: FormValue
  error?: string
  current?: RefInfo
  onChange: (v: FormValue) => void
  onBlur: () => void
  readOnly?: boolean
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
    'aria-required': field.required || undefined,
    onBlur,
  }

  let control
  switch (field.type) {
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
    <div className={`ui-field dform-field w-${field.width} ${error ? 'has-error' : ''}`}>
      <label htmlFor={field.type === 'multiselect' || field.type === 'boolean' ? undefined : id} id={`${id}-label`} className="dform-label">
        {field.label}
        {field.required && <span className="dform-required" aria-hidden> *</span>}
      </label>
      {control}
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
