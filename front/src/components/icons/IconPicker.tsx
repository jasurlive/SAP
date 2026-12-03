import { useMemo, useRef, useState } from 'react'
import { FiUpload, FiX } from 'react-icons/fi'
import { api, errorText } from '../../lib/api'
import { BASIC_ICONS, ICON_PACKS, refreshIconAssets, useIconAssets, usePack } from '../../lib/icons'
import AppIcon, { AssetIcon } from './AppIcon'

type Tab = 'basic' | 'library' | 'uploaded'
const SHOWN = 160 // a pack has thousands of icons: show the first matches, search narrows them

// pick a page icon: the basic set, any react-icons icon (searchable, per pack) or an uploaded SVG.
// Admins upload SVGs here; the server cleans them (scripts, links and event handlers are removed).
export default function IconPicker({ value, onChange }: { value: string; onChange: (icon: string) => void }) {
  const [tab, setTab] = useState<Tab>(value.startsWith('asset:') ? 'uploaded' : value.includes(':') ? 'library' : 'basic')
  return (
    <div className="icon-picker-box">
      <div className="icon-picker-head">
        <span className="icon-current" title={value}>
          <AppIcon name={value} />
        </span>
        <div className="ui-segmented" role="tablist" aria-label="Icon source">
          {(['basic', 'library', 'uploaded'] as Tab[]).map((t) => (
            <button key={t} type="button" role="tab" aria-selected={tab === t} aria-pressed={tab === t} onClick={() => setTab(t)}>
              {t === 'basic' ? 'Basic' : t === 'library' ? 'Icon library' : 'My SVG icons'}
            </button>
          ))}
        </div>
        <small className="ui-hint mono">{value}</small>
      </div>
      {tab === 'basic' && (
        <div className="icon-grid" role="radiogroup" aria-label="Basic icons">
          {Object.entries(BASIC_ICONS).map(([name, Icon]) => (
            <button key={name} type="button" role="radio" aria-checked={value === name} title={name} className="icon-option" onClick={() => onChange(name)}>
              <Icon />
            </button>
          ))}
        </div>
      )}
      {tab === 'library' && <Library value={value} onChange={onChange} />}
      {tab === 'uploaded' && <Uploaded value={value} onChange={onChange} />}
    </div>
  )
}

function Library({ value, onChange }: { value: string; onChange: (icon: string) => void }) {
  const [pack, setPack] = useState(value.includes(':') && !value.startsWith('asset:') ? value.split(':')[0] : 'lu')
  const [query, setQuery] = useState('')
  const icons = usePack(pack)
  const matches = useMemo(() => {
    if (!icons) return []
    const words = query.toLowerCase().split(/\s+/).filter(Boolean)
    return Object.keys(icons).filter((name) => words.every((w) => name.toLowerCase().includes(w)))
  }, [icons, query])

  return (
    <>
      <div className="icon-picker-head">
        <select className="ui-control" value={pack} onChange={(e) => setPack(e.target.value)} aria-label="Icon pack">
          {ICON_PACKS.map((p) => (
            <option key={p.key} value={p.key}>
              {p.label}
            </option>
          ))}
        </select>
        <input className="ui-control" type="search" placeholder="Search: train, wrench, gear, box…" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search icons" />
      </div>
      {!icons ? (
        <p className="ui-muted">Loading icons…</p>
      ) : (
        <>
          <div className="icon-grid" role="radiogroup" aria-label="Library icons">
            {matches.slice(0, SHOWN).map((name) => {
              const Icon = icons[name]
              const id = `${pack}:${name}`
              return (
                <button key={name} type="button" role="radio" aria-checked={value === id} title={name} className="icon-option" onClick={() => onChange(id)}>
                  <Icon />
                </button>
              )
            })}
          </div>
          <small className="ui-hint">
            {matches.length > SHOWN ? `Showing ${SHOWN} of ${matches.length}: type to narrow.` : `${matches.length} icons.`}
          </small>
        </>
      )}
    </>
  )
}

function Uploaded({ value, onChange }: { value: string; onChange: (icon: string) => void }) {
  const assets = useIconAssets()
  const input = useRef<HTMLInputElement>(null)
  const [colored, setColored] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function upload(files: FileList | null) {
    if (!files?.length) return
    setBusy(true)
    setError(null)
    try {
      let last: { id: string } | null = null
      for (const file of Array.from(files)) {
        const form = new FormData()
        form.append('file', file)
        form.append('colored', String(colored))
        last = await api.post<{ id: string }>('/icons/', form)
      }
      await refreshIconAssets()
      if (last) onChange(`asset:${last.id}`)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }

  async function remove(id: string, name: string) {
    if (!confirm(`Delete the icon “${name}”?`)) return
    setError(null)
    try {
      await api.delete(`/icons/${id}/`)
      await refreshIconAssets()
    } catch (err) {
      setError(errorText(err))
    }
  }

  return (
    <>
      <div className="icon-picker-head">
        <input ref={input} type="file" accept=".svg,image/svg+xml" multiple hidden onChange={(e) => upload(e.target.files)} />
        <button type="button" className="btn btn-sm" onClick={() => input.current?.click()} disabled={busy}>
          <FiUpload /> {busy ? 'Uploading…' : 'Upload SVG'}
        </button>
        <label className="ui-check">
          <input type="checkbox" checked={colored} onChange={(e) => setColored(e.target.checked)} />
          Keep its own colours
        </label>
        <small className="ui-hint">Otherwise it's drawn in the text colour, so it fits light and dark themes.</small>
      </div>
      {error && <p className="dform-error">{error}</p>}
      {!assets ? (
        <p className="ui-muted">Loading…</p>
      ) : assets.length === 0 ? (
        <p className="ui-muted">No uploaded icons yet. SVG files up to 100 KB.</p>
      ) : (
        <div className="icon-grid" role="radiogroup" aria-label="Uploaded icons">
          {assets.map((a) => (
            <span key={a.id} className="icon-asset-cell">
              <button type="button" role="radio" aria-checked={value === `asset:${a.id}`} title={a.name} className="icon-option" onClick={() => onChange(`asset:${a.id}`)}>
                <AssetIcon asset={a} />
              </button>
              <button type="button" className="icon-remove" aria-label={`Delete ${a.name}`} onClick={() => remove(a.id, a.name)}>
                <FiX />
              </button>
            </span>
          ))}
        </div>
      )}
    </>
  )
}
