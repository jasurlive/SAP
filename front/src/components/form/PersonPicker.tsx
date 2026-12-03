import { useGet } from '../../hooks/GET/useGet'
import type { Person } from '../../lib/types'

// "Person" fields: active people to choose from (GET /people/: names only); a stored inactive person stays shown
export default function PersonPicker({ id, value, current, onChange, onBlur, describedBy, invalid, placeholder }: {
  id: string
  value: number | null
  current?: Person
  onChange: (value: number | null) => void
  onBlur?: () => void
  describedBy?: string
  invalid?: boolean
  placeholder?: string
}) {
  const people = useGet<Person[]>('/people/')
  const list = people.data ?? []
  const missing = value !== null && !list.some((p) => p.id === value)
  return (
    <select id={id} className="ui-control" value={value ?? ''} aria-describedby={describedBy} aria-invalid={invalid || undefined} onBlur={onBlur}
      onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
      <option value="">{people.loading ? 'Loading…' : placeholder || '—'}</option>
      {missing && <option value={value!}>{current ? `${current.name}${current.active ? '' : ' (inactive)'}` : `#${value}`}</option>}
      {list.map((p) => (
        <option key={p.id} value={p.id}>
          {p.name}
        </option>
      ))}
    </select>
  )
}
