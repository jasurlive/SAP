// record status pill; colors in erp.css (.status-draft, .status-approved ...)
export default function StatusBadge({ status, label }: { status: string; label?: string }) {
  return <span className={`ui-badge status-badge status-${status}`}>{label ?? status}</span>
}
