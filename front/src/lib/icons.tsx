// Icons, three kinds, all stored as one string on the server (back/apps/builder/models.py validate_icon):
//   "box"                 a short name from the original set (below)
//   "lu:LuTrainFront"     any icon of a react-icons pack; each pack is its own chunk, loaded on first use
//   "asset:<uuid>"        an uploaded SVG (GET /api/icons/), cleaned by the server, drawn as a CSS mask in the
//                         text colour (or as an image when it keeps its own colours) – never inserted as markup
import { useEffect, useSyncExternalStore, type ReactNode } from 'react'
import type { IconType } from 'react-icons'
import {
  FiBox, FiBriefcase, FiCalendar, FiClipboard, FiDatabase, FiDollarSign, FiFileText, FiFlag, FiGrid,
  FiHome, FiLayers, FiMap, FiPackage, FiPhone, FiShoppingCart, FiTag, FiTool, FiTruck, FiUser, FiUsers,
} from 'react-icons/fi'
import { api } from './api'
import AppIcon from '../components/icons/AppIcon'

export const BASIC_ICONS: Record<string, IconType> = {
  grid: FiGrid, box: FiBox, users: FiUsers, user: FiUser, cart: FiShoppingCart, truck: FiTruck, file: FiFileText,
  clipboard: FiClipboard, briefcase: FiBriefcase, dollar: FiDollarSign, calendar: FiCalendar, tool: FiTool,
  package: FiPackage, database: FiDatabase, layers: FiLayers, home: FiHome, flag: FiFlag, tag: FiTag, map: FiMap, phone: FiPhone,
}

type Pack = Record<string, unknown>

// keep in sync with ICON_PACKS in back/apps/builder/models.py
export const ICON_PACKS: { key: string; label: string; load: () => Promise<Pack> }[] = [
  { key: 'lu', label: 'Lucide', load: () => import('react-icons/lu') },
  { key: 'tb', label: 'Tabler', load: () => import('react-icons/tb') },
  { key: 'md', label: 'Material', load: () => import('react-icons/md') },
  { key: 'pi', label: 'Phosphor', load: () => import('react-icons/pi') },
  { key: 'fa6', label: 'Font Awesome 6', load: () => import('react-icons/fa6') },
  { key: 'ri', label: 'Remix', load: () => import('react-icons/ri') },
  { key: 'bs', label: 'Bootstrap', load: () => import('react-icons/bs') },
  { key: 'hi2', label: 'Heroicons 2', load: () => import('react-icons/hi2') },
  { key: 'io5', label: 'Ionicons 5', load: () => import('react-icons/io5') },
  { key: 'bi', label: 'BoxIcons', load: () => import('react-icons/bi') },
  { key: 'gi', label: 'Game Icons (objects, machines)', load: () => import('react-icons/gi') },
  { key: 'ci', label: 'Circum', load: () => import('react-icons/ci') },
  { key: 'si', label: 'Simple Icons (brands)', load: () => import('react-icons/si') },
  { key: 'fi', label: 'Feather', load: () => import('react-icons/fi') },
]

// loaded packs live outside React; components read them through useSyncExternalStore so they re-render
// when a pack arrives (a plain read in render would be cached by the React Compiler and never update)
const packs = new Map<string, Record<string, IconType>>()
const loading = new Map<string, Promise<Record<string, IconType>>>()
const packListeners = new Set<() => void>()

export function loadPack(key: string): Promise<Record<string, IconType>> {
  const known = packs.get(key)
  if (known) return Promise.resolve(known)
  if (!loading.has(key)) {
    const spec = ICON_PACKS.find((p) => p.key === key)
    if (!spec) return Promise.resolve({})
    loading.set(
      key,
      spec.load().then(
        (mod) => {
          const icons = Object.fromEntries(Object.entries(mod).filter(([name, v]) => /^[A-Z]/.test(name) && typeof v === 'function')) as Record<string, IconType>
          packs.set(key, icons)
          packListeners.forEach((l) => l())
          return icons
        },
        (err) => {
          loading.delete(key) // a failed chunk request may be retried by the next icon that needs it
          throw err
        },
      ),
    )
  }
  return loading.get(key)!
}

const subscribePacks = (listener: () => void) => {
  packListeners.add(listener)
  return () => packListeners.delete(listener)
}

export function usePack(key: string | null) {
  const icons = useSyncExternalStore(subscribePacks, () => (key ? (packs.get(key) ?? null) : null))
  useEffect(() => {
    if (key && !packs.has(key)) loadPack(key).catch(() => {})
  }, [key])
  return icons
}

// ---- uploaded icons: loaded once, shared by every place that shows icons

export type IconAsset = { id: string; name: string; svg: string; colored: boolean; created: string }

let assets: IconAsset[] | null = null
let assetsRequest: Promise<void> | null = null
const listeners = new Set<() => void>()

export function refreshIconAssets() {
  assetsRequest = api
    .get<IconAsset[]>('/icons/')
    .then((list) => {
      assets = list
      listeners.forEach((l) => l())
    })
    .catch(() => {
      assetsRequest = null
    })
  return assetsRequest
}

export function useIconAssets() {
  const list = useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => assets,
  )
  useEffect(() => {
    if (assets === null && !assetsRequest) refreshIconAssets()
  }, [])
  return list
}

export const svgUrl = (svg: string) => `url("data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}")`

export const pageIcon = (name: string): ReactNode => <AppIcon name={name || 'grid'} />
