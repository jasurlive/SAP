import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { FiSearch, FiX } from 'react-icons/fi'
import { api } from '../../lib/api'
import type { RefInfo } from '../../lib/types'

// a combobox that searches another page's records (GET /pages/<slug>/records/lookup/?search=)
export default function ReferencePicker({ id, pageSlug, value, current, onChange, onBlur, disabled, invalid, describedBy }: {
  id: string
  pageSlug: string | null
  value: number | null
  current?: RefInfo // label for the stored value, sent with the record
  onChange: (value: number | null, info?: RefInfo) => void
  onBlur?: () => void
  disabled?: boolean
  invalid?: boolean
  describedBy?: string
}) {
  const listId = useId()
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [results, setResults] = useState<RefInfo[]>([])
  const [active, setActive] = useState(0)
  const [picked, setPicked] = useState<RefInfo | undefined>(current)
  const box = useRef<HTMLDivElement>(null)

  const selected = value === null ? undefined : picked?.id === value ? picked : current?.id === value ? current : undefined

  // the label for a value we only know by id (e.g. a default or a value set by code)
  useEffect(() => {
    if (value === null || selected || !pageSlug) return
    const controller = new AbortController()
    api
      .get<RefInfo[]>(`/pages/${pageSlug}/records/lookup/?ids=${value}`, { signal: controller.signal })
      .then((rows) => rows[0] && setPicked(rows[0]))
      .catch(() => {})
    return () => controller.abort()
  }, [value, selected, pageSlug])

  useEffect(() => {
    if (!open || !pageSlug) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      api
        .get<RefInfo[]>(`/pages/${pageSlug}/records/lookup/?search=${encodeURIComponent(query)}`, { signal: controller.signal })
        .then((rows) => {
          setResults(rows)
          setActive(0)
        })
        .catch(() => {})
    }, 200)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [open, query, pageSlug])

  function choose(item: RefInfo) {
    setPicked(item)
    onChange(item.id, item)
    setOpen(false)
    setQuery('')
  }

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setOpen(true)
      setActive((i) => Math.min(i + 1, results.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter' && open && results[active]) {
      e.preventDefault()
      choose(results[active])
    } else if (e.key === 'Escape') {
      setOpen(false)
    }
  }

  const label = selected ? `${selected.number} ${selected.title}`.trim() : value !== null ? `#${value}` : ''

  return (
    <div
      className="ref-picker"
      ref={box}
      onBlur={(e) => {
        if (!box.current?.contains(e.relatedTarget as Node)) {
          setOpen(false)
          onBlur?.()
        }
      }}
    >
      <div className="ui-search-box">
        <FiSearch aria-hidden />
        <input
          id={id}
          className="ui-control"
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          aria-activedescendant={open && results[active] ? `${listId}-${results[active].id}` : undefined}
          disabled={disabled || !pageSlug}
          placeholder={label || 'Search…'}
          value={open ? query : label}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value)
            setOpen(true)
          }}
          onKeyDown={onKeyDown}
        />
        {value !== null && !disabled && (
          <button type="button" className="ui-icon-btn ref-clear" aria-label="Clear" onClick={() => onChange(null)}>
            <FiX />
          </button>
        )}
      </div>
      {open && (
        <ul className="ref-list" id={listId} role="listbox">
          {results.length === 0 && <li className="ref-empty">No matches</li>}
          {results.map((item, i) => (
            <li
              key={item.id}
              id={`${listId}-${item.id}`}
              role="option"
              aria-selected={item.id === value}
              className={i === active ? 'is-active' : ''}
              onMouseDown={(e) => {
                e.preventDefault() // keep focus in the input
                choose(item)
              }}
            >
              <span className="ref-number">{item.number}</span> {item.title}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
