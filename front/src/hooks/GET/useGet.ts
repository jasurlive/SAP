import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from '../../lib/api'

// generic GET for the Django API (base URL from VITE_API_URL, see lib/api.ts)
// returns { data, loading, error, status, retry }; refetches when `path` changes, skips an empty path
// the endpoint hooks next to this file wrap it with the right type and path
export function useGet<T>(path: string) {
  const [attempt, setAttempt] = useState(0)
  const key = `${path}#${attempt}`
  // the last finished request; while `key` differs from it, a new one is in flight
  const [result, setResult] = useState<{ key: string; data: T | null; error: string | null; status: number | null }>({
    key: '',
    data: null,
    error: null,
    status: null,
  })

  useEffect(() => {
    if (!path) return // nothing to load (e.g. a "new record" form)
    const controller = new AbortController()

    api
      .get<T>(path, { signal: controller.signal })
      .then((data) => setResult({ key, data, error: null, status: 200 }))
      .catch((err: Error) => {
        if (err.name !== 'AbortError')
          setResult({ key, data: null, error: err.message, status: err instanceof ApiError ? err.status : null })
      })

    return () => controller.abort()
  }, [path, key])

  const retry = useCallback(() => setAttempt((n) => n + 1), [])
  const loading = !!path && result.key !== key
  // on retry (same path) keep showing the old data until the new one arrives, so lists don't flash
  const sameData = result.key.startsWith(`${path}#`)

  return {
    data: loading && !sameData ? null : result.data,
    loading,
    error: loading ? null : result.error,
    status: loading ? null : result.status, // 404, 403 ... when error is set
    retry,
  }
}

// DRF's PageNumberPagination wraps lists like this
export type Paginated<T> = {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}
