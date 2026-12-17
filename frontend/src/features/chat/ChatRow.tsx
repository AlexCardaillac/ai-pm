import { Link } from 'react-router'

import { Icon } from '../../ui/Icon.tsx'
import { pill } from '../../ui/styles.ts'
import { useSwipe } from '../../ui/useSwipe.ts'
import { timeLabel } from './time.ts'
import type { Thread } from './types.ts'

/**
 * One chat in the list. Tap opens it; swipe left asks to delete it (the thread screen has a
 * Delete button too, for keyboards and anyone who doesn't swipe). A running chat can't be
 * deleted, so it doesn't swipe.
 */
export function ChatRow({ thread, onDelete }: { thread: Thread; onDelete: (thread: Thread) => void }) {
  const { offset, handlers, style } = useSwipe({
    onLeft: thread.running ? undefined : () => onDelete(thread),
  })

  return (
    <li className="relative overflow-hidden" data-thread-id={thread.id}>
      <div
        aria-hidden="true"
        className={`absolute inset-0 flex items-center justify-end gap-2 px-5 text-sm font-semibold text-danger ${offset < 0 ? 'bg-danger-soft' : ''}`}
      >
        {offset < 0 && (
          <>
            Delete <Icon name="trash" className="size-5" />
          </>
        )}
      </div>
      <Link
        to={`/chat/${thread.id}`}
        draggable={false} // a native link drag would cancel the swipe on desktop
        className="relative flex min-h-16 touch-pan-y items-center gap-3 bg-surface px-4 py-3 select-none"
        style={style}
        {...handlers}
      >
        <span
          aria-hidden="true"
          className="flex size-10 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent"
        >
          <Icon name="sparkle" className="size-5" />
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-1">
          <span className="truncate font-medium">{thread.title}</span>
          {(thread.pending_approval || thread.running) && (
            <span className="flex gap-1.5">
              {thread.pending_approval && <span className={`${pill} bg-accent-soft text-ink`}>Needs approval</span>}
              {thread.running && <span className="text-xs text-muted">Working…</span>}
            </span>
          )}
        </span>
        <time dateTime={thread.updated_at} className="shrink-0 text-xs text-muted">
          {timeLabel(thread.updated_at)}
        </time>
      </Link>
    </li>
  )
}
