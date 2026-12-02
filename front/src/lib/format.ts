// display helpers for values that come back from Django

// ISO datetime -> "Dec 2, 2026, 4:26 PM" in the viewer's locale
export const formatDate = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

// "3 min ago", "yesterday", or a date
export function timeAgo(iso: string) {
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })
  if (seconds < 60) return rtf.format(-Math.round(seconds), 'second')
  if (seconds < 3600) return rtf.format(-Math.round(seconds / 60), 'minute')
  if (seconds < 86400) return rtf.format(-Math.round(seconds / 3600), 'hour')
  if (seconds < 86400 * 7) return rtf.format(-Math.round(seconds / 86400), 'day')
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: 'medium' })
}
