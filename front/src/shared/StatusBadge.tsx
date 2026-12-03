import type { CSSProperties } from 'react'

// record status pill; the colour comes from the page's workflow (builder → Workflow), the classes in erp.css
// are the fallback for places that only know the status key
export default function StatusBadge({ status, label, color }: { status: string; label?: string; color?: string }) {
  return (
    <span className={`ui-badge status-badge status-${status} ${color ? 'is-colored' : ''}`} style={color ? ({ '--status': color } as CSSProperties) : undefined}>
      {label ?? status}
    </span>
  )
}
