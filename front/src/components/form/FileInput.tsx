import { useEffect, useRef, useState } from 'react'
import { FiDownload, FiPaperclip, FiX } from 'react-icons/fi'
import { api, blobUrl, download, errorText } from '../../lib/api'
import type { FileInfo, Rules } from '../../lib/types'

const IMAGE = /^image\/(png|jpeg|webp|gif)$/
const size = (n: number) => (n < 1024 ? `${n} B` : n < 1024 ** 2 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1024 ** 2).toFixed(1)} MB`)

// "Files / photos" fields: uploads go to POST /pages/<slug>/files/ right away, the record stores their ids
// and claims them when it is saved. Files are fetched with the login token (never public URLs).
export default function FileInput({ id, pageSlug, fieldKey, value, known, onChange, readOnly, rules, describedBy }: {
  id: string
  pageSlug: string
  fieldKey: string
  value: string[]
  known: FileInfo[]
  onChange: (ids: string[]) => void
  readOnly?: boolean
  rules: Rules & { max_files?: number; allowed_extensions?: string[] }
  describedBy?: string
}) {
  const input = useRef<HTMLInputElement>(null)
  const [infos, setInfos] = useState<FileInfo[]>(known)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const files = value.map((fid) => infos.find((f) => f.id === fid) ?? { id: fid, name: 'file', size: 0, content_type: '' })
  const full = rules.max_files !== undefined && value.length >= rules.max_files

  async function upload(list: FileList | null) {
    if (!list?.length) return
    setBusy(true)
    setError(null)
    const added: FileInfo[] = []
    try {
      for (const file of Array.from(list)) {
        const form = new FormData()
        form.append('field', fieldKey)
        form.append('file', file)
        added.push(await api.post<FileInfo>(`/pages/${pageSlug}/files/`, form))
      }
    } catch (err) {
      setError(errorText(err))
    } finally {
      setInfos((old) => [...old, ...added])
      if (added.length) onChange([...value, ...added.map((f) => f.id)])
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }

  return (
    <div className="file-input" aria-describedby={describedBy}>
      {files.length > 0 && (
        <ul className="file-list">
          {files.map((f) => (
            <li key={f.id} className="file-item">
              {IMAGE.test(f.content_type) ? <Thumb id={f.id} name={f.name} /> : <FiPaperclip aria-hidden />}
              <span className="ui-grow file-name" title={f.name}>
                {f.name} {f.size > 0 && <small className="ui-muted">{size(f.size)}</small>}
              </span>
              <button type="button" className="ui-icon-btn" aria-label={`Download ${f.name}`} onClick={() => download(`/files/${f.id}/?download=1`, f.name).catch((e) => setError(errorText(e)))}>
                <FiDownload />
              </button>
              {!readOnly && (
                <button type="button" className="ui-icon-btn is-danger" aria-label={`Remove ${f.name}`} onClick={() => onChange(value.filter((v) => v !== f.id))}>
                  <FiX />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {!readOnly && (
        <>
          <input ref={input} id={id} type="file" hidden multiple={!rules.max_files || rules.max_files > 1}
            accept={rules.allowed_extensions?.map((e) => `.${e}`).join(',')} onChange={(e) => upload(e.target.files)} />
          <button type="button" className="btn btn-sm" onClick={() => input.current?.click()} disabled={busy || full}>
            <FiPaperclip /> {busy ? 'Uploading…' : full ? 'Limit reached' : 'Attach files'}
          </button>
        </>
      )}
      {readOnly && files.length === 0 && <span className="ui-muted">—</span>}
      {error && <small className="dform-error">{error}</small>}
    </div>
  )
}

function Thumb({ id, name }: { id: string; name: string }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    let made: string | null = null
    let cancelled = false
    blobUrl(`/files/${id}/`)
      .then((u) => {
        made = u
        if (cancelled) URL.revokeObjectURL(u)
        else setUrl(u)
      })
      .catch(() => {})
    return () => {
      cancelled = true
      if (made) URL.revokeObjectURL(made)
    }
  }, [id])
  return url ? <img className="file-thumb" src={url} alt={name} /> : <span className="file-thumb" aria-hidden />
}
