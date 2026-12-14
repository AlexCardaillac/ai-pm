import { timeLabel } from './dates.ts'

/** "Last updated hh:mm" when the list came from the offline cache. */
export function CachedBanner({ cachedAt }: { cachedAt: string | null }) {
  if (!cachedAt) return null
  return (
    <p role="status" className="rounded-2xl bg-surface-2 px-4 py-2 text-sm text-muted">
      Last updated {timeLabel(cachedAt)}
    </p>
  )
}
