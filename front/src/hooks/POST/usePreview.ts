import { useEffect, useRef, useState } from 'react'
import { api } from '../../lib/api'
import { toPayload } from '../../lib/fields'
import type { FieldDef, PreviewResult } from '../../lib/types'
import type { FormState, FormValue } from '../../lib/validate'

export type Preview = { state: FormState; computed: Record<string, unknown> }

// asks the server which fields are hidden / locked / required and what the formulas give for the values typed
// so far (POST records/preview/, nothing is saved). The rules live only on the server; this is how the form
// follows them without a JavaScript copy. Runs at once, then 300 ms after the last change.
export function usePreview(slug: string, fields: FieldDef[], values: Record<string, FormValue>, recordId: number | null, enabled: boolean) {
  const [preview, setPreview] = useState<Preview | null>(null)
  const answered = useRef(false) // the first request goes out at once, later ones wait for typing to pause
  const body = JSON.stringify({ data: toPayload(fields, values), id: recordId })

  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    const timer = setTimeout(
      () => {
        api
          .post<PreviewResult>(`/pages/${slug}/records/preview/`, JSON.parse(body), { signal: controller.signal })
          .then((r) => {
            answered.current = true
            setPreview({
              state: { hidden: new Set(r.hidden), readonly: new Set(r.readonly), required: new Set(r.required) },
              computed: r.computed,
            })
          })
          .catch(() => {}) // only hints: saving still shows the server's real answer
      },
      answered.current ? 300 : 0,
    )
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [slug, body, enabled])

  return enabled ? preview : null
}

// does this page need the server while typing? (conditions or formulas)
export const isDynamic = (fields: FieldDef[]) =>
  fields.some((f) => f.type === 'computed' || f.type === 'rollup' || f.visible_when || f.required_when || f.readonly_when)
