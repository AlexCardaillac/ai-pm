import { timeLabel } from './dates.ts'

/** "Last updated hh:mm" when the list came from the offline cache. */
export function CachedBanner({ cachedAt }: { cachedAt: string | null }) {
  if (!cachedAt) return null
  return (
    <p role="status" className="rounded-lg bg-zinc-100 px-3 py-2 text-sm text-zinc-600 dark:bg-zinc-900 dark:text-zinc-400">
      Last updated {timeLabel(cachedAt)}
    </p>
  )
}
