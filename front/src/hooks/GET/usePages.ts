import { useSyncExternalStore } from 'react'
import type { PageDef } from '../../lib/types'
import { useGet } from './useGet'

// the list of pages feeds the sidebar, the launchpad and the builder; when the builder changes a page
// it calls refreshPages() and every place that shows pages loads them again
let version = 0
const listeners = new Set<() => void>()

export function refreshPages() {
  version += 1
  listeners.forEach((l) => l())
}

const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

export function usePagesVersion() {
  return useSyncExternalStore(subscribe, () => version)
}

export function usePages() {
  const v = usePagesVersion()
  return useGet<PageDef[]>(`/pages/?v=${v}`)
}

// one page with its fields
export function usePage(slug: string) {
  const v = usePagesVersion()
  return useGet<PageDef>(`/pages/${slug}/?v=${v}`)
}
