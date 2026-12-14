import { Link } from 'react-router'

import { Icon } from '../../ui/Icon.tsx'
import { PageHeader } from '../../ui/PageHeader.tsx'
import { button, card, pill } from '../../ui/styles.ts'
import { useApprovals, useThreads } from './queries.ts'
import { timeLabel } from './time.ts'

/** Chats, most recent first, with a banner when actions wait for approval. */
export default function ChatList() {
  const threads = useThreads()
  const approvals = useApprovals()
  const waiting = approvals.data?.length ?? 0

  return (
    <div className="flex flex-col gap-5 py-6">
      <PageHeader
        title="Chat"
        eyebrow="Plan and organise with the assistant"
        action={
          <Link to="/chat/new" className={button('primary', { small: true })}>
            <Icon name="plus" className="size-4" />
            New chat
          </Link>
        }
      />
      {waiting > 0 && (
        <Link to="/approvals" className="flex items-center gap-3 rounded-3xl bg-accent-soft p-4 font-semibold">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-surface text-accent">
            <Icon name="bell" className="size-5" />
          </span>
          <span className="flex-1">
            {waiting === 1 ? '1 action waits' : `${waiting} actions wait`} for your approval
          </span>
          <Icon name="forward" className="size-5 text-muted" />
        </Link>
      )}
      {threads.isError && (
        <p role="alert" className="text-sm text-danger">
          Couldn't load chats. {threads.error.message}
        </p>
      )}
      {threads.isSuccess && threads.data.length === 0 && (
        <p className="py-12 text-center text-muted">No chats yet. Start one to ask about your tasks.</p>
      )}
      {threads.data && threads.data.length > 0 && (
        <ul className={`${card} flex flex-col divide-y divide-line overflow-hidden`}>
          {threads.data.map((thread) => (
            <li key={thread.id}>
              <Link to={`/chat/${thread.id}`} className="flex min-h-16 items-center gap-3 px-4 py-3">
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
                      {thread.pending_approval && (
                        <span className={`${pill} bg-accent-soft text-ink`}>Needs approval</span>
                      )}
                      {thread.running && <span className="text-xs text-muted">Working…</span>}
                    </span>
                  )}
                </span>
                <time dateTime={thread.updated_at} className="shrink-0 text-xs text-muted">
                  {timeLabel(thread.updated_at)}
                </time>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
