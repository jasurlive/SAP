// turning stored record values into what people read, and into what form inputs hold
import type { FieldDef, RecordRow } from './types'
import type { FormValue } from './validate'
import { isEmpty } from './validate'

const pad = (n: number) => String(n).padStart(2, '0')

// "2026-12-02T05:00:00Z" -> "2026-12-02T10:00" in the viewer's time zone, for <input type="datetime-local">
export function toLocalInput(iso: string) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// form state for one field from a stored value (or the field's default for new records)
export function toFormValue(field: FieldDef, stored: unknown): FormValue {
  if (field.type === 'computed' || field.type === 'rollup') return field.result_type === 'boolean' ? stored === true : isEmpty(stored) ? '' : String(stored)
  if (field.type === 'user') return typeof stored === 'number' ? stored : null
  if (field.type === 'file') return Array.isArray(stored) ? (stored as string[]) : []
  if (field.type === 'boolean') return stored === true
  if (field.type === 'multiselect') return Array.isArray(stored) ? (stored as string[]) : []
  if (field.type === 'reference') return typeof stored === 'number' ? stored : null
  if (isEmpty(stored)) return ''
  if (field.type === 'datetime') return toLocalInput(String(stored))
  return String(stored)
}

export function initialValues(fields: FieldDef[], data?: Record<string, unknown>) {
  return Object.fromEntries(fields.map((f) => [f.key, toFormValue(f, data ? data[f.key] : f.default)]))
}

// form state -> what the API gets (the server does the real cleaning; it calculates computed fields itself)
export function toPayload(fields: FieldDef[], values: Record<string, FormValue>) {
  return Object.fromEntries(
    fields.filter((f) => !isDerived(f)).map((f) => {
      const v = values[f.key]
      if (f.type === 'datetime' && typeof v === 'string' && v) return [f.key, new Date(v).toISOString()]
      if (typeof v === 'string') return [f.key, v.trim() === '' ? null : v]
      return [f.key, v ?? null]
    }),
  )
}

const optionLabel = (field: FieldDef, value: string) => field.options.find((o) => o.value === value)?.label ?? value

// values the server calculates (formulas, summaries): shown, never sent
export const isDerived = (field: FieldDef) => field.type === 'computed' || field.type === 'rollup'

// a calculated field shows its value like a field of its result type
const shownType = (field: FieldDef) => (isDerived(field) ? field.result_type || 'decimal' : field.type)

export function displayValue(field: FieldDef, record: Pick<RecordRow, 'data' | 'refs'> & Partial<Pick<RecordRow, 'people' | 'files'>>): string {
  const value = record.data[field.key]
  const type = shownType(field)
  if (type === 'boolean') return value ? 'Yes' : 'No'
  if (isEmpty(value)) return ''
  switch (type) {
    case 'select':
      return optionLabel(field, String(value))
    case 'multiselect':
      return (value as string[]).map((v) => optionLabel(field, v)).join(', ')
    case 'user': {
      const person = record.people?.[String(value)]
      return person ? `${person.name}${person.active ? '' : ' (inactive)'}` : `#${value}`
    }
    case 'file': {
      const ids = value as string[]
      const names = ids.map((id) => record.files?.find((f) => f.id === id)?.name).filter(Boolean)
      return names.length ? names.join(', ') : `${ids.length} file${ids.length === 1 ? '' : 's'}`
    }
    case 'reference': {
      const ref = record.refs[field.key]
      return ref ? `${ref.number} ${ref.title}`.trim() : `#${value}`
    }
    case 'decimal':
    case 'integer': {
      const n = Number(value)
      const places = String(value).split('.')[1]?.length ?? 0
      return Number.isFinite(n) ? n.toLocaleString(undefined, { minimumFractionDigits: places, maximumFractionDigits: 10 }) : String(value)
    }
    case 'date':
      return new Date(`${value}T00:00:00`).toLocaleDateString(undefined, { dateStyle: 'medium' })
    case 'datetime':
      return new Date(String(value)).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
    default:
      return String(value)
  }
}

export const isNumeric = (field: FieldDef) => ['integer', 'decimal'].includes(shownType(field))

// "Customer name" -> "customer_name": the builder suggests a key from the label
export const keyFromLabel = (label: string) =>
  label
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[^\w\s]/g, '')
    .trim()
    .replace(/\s+/g, '_')
    .replace(/^[^a-z]+/, '')
    .slice(0, 50)

export const slugFromTitle = (title: string) =>
  title
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[^a-z0-9\s-]/g, '')
    .trim()
    .replace(/[\s-]+/g, '-')
    .slice(0, 50)
