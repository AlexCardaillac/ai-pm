import { Link } from 'react-router'

import { useToast } from '../../shell/useToast.ts'
import { Icon } from '../../ui/Icon.tsx'
import { PageHeader } from '../../ui/PageHeader.tsx'
import { button, card } from '../../ui/styles.ts'
import { ChatRow } from './ChatRow.tsx'
import { confirmDeleteThread } from './confirmDelete.ts'
import { useApprovals, useDeleteThread, useThreads } from './queries.ts'

/** Chats, most recent first, with a banner when actions wait for approval. Swipe left deletes. */
export default function ChatList() {
  const threads = useThreads()
  const approvals = useApprovals()
  const waiting = approvals.data?.length ?? 0
  const remove = useDeleteThread()
  const toast = useToast()

  async function deleteThread(id: string, title: string) {
    if (!confirmDeleteThread(title)) return
    try {
      await remove.mutateAsync(id)
    } catch (error) {
      toast.show({ message: `Not deleted: ${error instanceof Error ? error.message : String(error)}` })
    }
  }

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
            <ChatRow key={thread.id} thread={thread} onDelete={(chat) => void deleteThread(chat.id, chat.title)} />
          ))}
        </ul>
      )}
    </div>
  )
}
