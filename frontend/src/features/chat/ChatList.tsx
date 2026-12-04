import { Link } from 'react-router'

import { useApprovals, useThreads } from './queries.ts'
import { timeLabel } from './time.ts'

/** Chats, most recent first, with a banner when actions wait for approval. */
export default function ChatList() {
  const threads = useThreads()
  const approvals = useApprovals()
  const waiting = approvals.data?.length ?? 0

  return (
    <div className="flex flex-col gap-4 py-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Chat</h1>
        <Link
          to="/chat/new"
          className="min-h-11 content-center rounded-xl bg-sky-600 px-4 font-semibold text-white"
        >
          New chat
        </Link>
      </div>
      {waiting > 0 && (
        <Link
          to="/approvals"
          className="rounded-xl border-2 border-amber-400 bg-amber-50 px-4 py-3 font-semibold dark:border-amber-700 dark:bg-amber-950"
        >
          {waiting === 1 ? '1 action waits' : `${waiting} actions wait`} for your approval →
        </Link>
      )}
      {threads.isError && (
        <p role="alert" className="text-sm text-red-600">
          Couldn't load chats. {threads.error.message}
        </p>
      )}
      {threads.isSuccess && threads.data.length === 0 && (
        <p className="py-12 text-center text-zinc-500">No chats yet. Start one to ask about your tasks.</p>
      )}
      <ul className="flex flex-col gap-2">
        {threads.data?.map((thread) => (
          <li key={thread.id}>
            <Link
              to={`/chat/${thread.id}`}
              className="flex min-h-14 items-center gap-3 rounded-xl bg-white px-4 shadow-sm dark:bg-zinc-800"
            >
              <span className="flex-1 truncate">{thread.title}</span>
              {thread.pending_approval && (
                <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-900 dark:bg-amber-900 dark:text-amber-100">
                  Needs approval
                </span>
              )}
              {thread.running && <span className="text-xs text-zinc-500">Working…</span>}
              <time dateTime={thread.updated_at} className="text-xs text-zinc-500">
                {timeLabel(thread.updated_at)}
              </time>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}
