// draws a stored icon name; see lib/icons.tsx for the three kinds
import type { CSSProperties } from 'react'
import { FiGrid } from 'react-icons/fi'
import { BASIC_ICONS, svgUrl, useIconAssets, usePack, type IconAsset } from '../../lib/icons'

export function AssetIcon({ asset, title }: { asset: IconAsset; title?: string }) {
  if (asset.colored) {
    const style: CSSProperties = { backgroundImage: svgUrl(asset.svg) }
    return <span className="app-icon is-asset is-colored" style={style} role="img" aria-label={title ?? asset.name} />
  }
  const mask = svgUrl(asset.svg)
  const style: CSSProperties = { maskImage: mask, WebkitMaskImage: mask }
  return <span className="app-icon is-asset" style={style} role="img" aria-label={title ?? asset.name} />
}

// one icon from its stored name; unknown or still loading shows the grid icon / an empty square
export default function AppIcon({ name, title }: { name: string; title?: string }) {
  const [pack, component] = name.includes(':') ? name.split(':', 2) : [null, null]
  const loaded = usePack(pack && pack !== 'asset' ? pack : null)
  const uploaded = useIconAssets()

  if (!pack) {
    const Basic = BASIC_ICONS[name] ?? FiGrid
    return <Basic title={title} />
  }
  if (pack === 'asset') {
    const asset = uploaded?.find((a) => a.id === component)
    return asset ? <AssetIcon asset={asset} title={title} /> : <span className="app-icon" aria-hidden />
  }
  const Icon = loaded?.[component!]
  return Icon ? <Icon title={title} /> : <span className="app-icon" aria-hidden />
}

