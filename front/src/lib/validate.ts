// instant feedback while typing. This mirrors back/apps/builder/fieldtypes.py, but the server is the judge:
// it checks everything again (plus `unique` and links, which need the database) and its errors win.
import type { FieldDef, Rules } from './types'

export type FormValue = string | number | boolean | string[] | null

const PHONE = /^\+?[0-9]{7,15}$/
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export const isEmpty = (v: unknown) => v === null || v === undefined || v === '' || (Array.isArray(v) && v.length === 0)

const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

// `required` overrides field.required when the server said a condition (required_when) applies
export function validateValue(field: FieldDef, raw: FormValue, required = field.required): string | null {
  if (field.type === 'computed' || field.type === 'rollup') return null
  const v = field.validators as Rules
  const value = typeof raw === 'string' ? (field.type === 'textarea' ? raw.trim() : raw.trim().replace(/\s+/g, ' ')) : raw

  if (field.type === 'boolean') {
    return v.must_be_true && value !== true ? 'This must be checked.' : null
  }
  if (isEmpty(value)) return required ? 'This field is required.' : null

  switch (field.type) {
    case 'text':
    case 'textarea':
    case 'email':
    case 'url': {
      const text = String(value)
      if (field.type === 'email' && !EMAIL.test(text)) return 'Enter a valid email address.'
      if (field.type === 'url' && !/^https?:\/\/[^\s]+\.[^\s]+/i.test(text)) return 'Enter a valid web address starting with http:// or https://.'
      if (v.min_length && text.length < v.min_length) return `Use at least ${v.min_length} characters.`
      if (v.max_length && text.length > v.max_length) return `Use at most ${v.max_length} characters.`
      if (v.pattern) {
        try {
          // Python's \d, \w ... behave the same here for ASCII input; anything exotic is left to the server
          if (!new RegExp(`^(?:${v.pattern})$`, 'u').test(text)) return v.pattern_message || "The value doesn't have the expected format."
        } catch {
          /* pattern uses Python-only syntax: server decides */
        }
      }
      if (v.allowed_domains) {
        const domain = text.split('@').pop()!.toLowerCase()
        const ok = v.allowed_domains.some((d) => domain === d || domain.endsWith(`.${d}`))
        if (!ok) return `Use an address at ${v.allowed_domains.join(', ')}.`
      }
      return null
    }
    case 'phone':
      return PHONE.test(String(value).replace(/[\s\-().]/g, '')) ? null : 'Enter a phone number with 7 to 15 digits, optionally starting with +.'
    case 'integer':
    case 'decimal': {
      const text = String(value).replace(/,/g, '')
      const n = Number(text)
      if (text === '' || !Number.isFinite(n)) return field.type === 'integer' ? 'Enter a whole number.' : 'Enter a number.'
      if (field.type === 'integer' && !Number.isInteger(n)) return 'Enter a whole number.'
      if (v.min_value !== undefined && n < Number(v.min_value)) return `Must be at least ${v.min_value}.`
      if (v.max_value !== undefined && n > Number(v.max_value)) return `Must be at most ${v.max_value}.`
      if (v.decimal_places !== undefined) {
        const places = (text.split('.')[1] ?? '').replace(/0+$/, '').length
        if (places > v.decimal_places) return `Use at most ${v.decimal_places} decimal places.`
      }
      return null
    }
    case 'date':
    case 'datetime': {
      const day = String(value).slice(0, 10)
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return 'Enter a date.'
      if (v.min_date && day < v.min_date) return `Must be on or after ${v.min_date}.`
      if (v.max_date && day > v.max_date) return `Must be on or before ${v.max_date}.`
      if (v.no_past && day < today()) return "Can't be in the past."
      if (v.no_future && day > today()) return "Can't be in the future."
      return null
    }
    case 'multiselect': {
      const n = (value as string[]).length
      if (v.min_choices && n < v.min_choices) return `Pick at least ${v.min_choices}.`
      if (v.max_choices && n > v.max_choices) return `Pick at most ${v.max_choices}.`
      return null
    }
    default:
      return null
  }
}

// what the server last said about the form: hidden and read-only fields are skipped, required may be conditional
export type FormState = { hidden: Set<string>; readonly: Set<string>; required: Set<string> }

export function validateAll(fields: FieldDef[], values: Record<string, FormValue>, state?: FormState) {
  const errors: Record<string, string> = {}
  for (const field of fields) {
    if (state?.hidden.has(field.key) || state?.readonly.has(field.key)) continue
    const message = validateValue(field, values[field.key] ?? null, field.required || !!state?.required.has(field.key))
    if (message) errors[field.key] = message
  }
  return errors
}
