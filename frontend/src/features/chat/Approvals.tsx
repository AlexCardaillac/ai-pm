import { Link, useNavigate } from 'react-router'

import { useToast } from '../../shell/useToast.ts'
import { ApprovalCard } from './parts.tsx'
import { resumeRun, useApprovals } from './queries.ts'
import { timeLabel } from './time.ts'
import type { Approval, Decision } from './types.ts'
import { useChatRun } from './useChatRun.ts'

/** Every action waiting for approval, across chats. The approval push (M4) opens this screen. */
export default function Approvals() {
  const approvals = useApprovals()

  return (
    <div className="flex flex-col gap-4 py-6">
      <h1 className="text-2xl font-bold">Approvals</h1>
      {approvals.isError && (
        <p role="alert" className="text-sm text-red-600">
          Couldn't load approvals. {approvals.error.message}
        </p>
      )}
      {approvals.isSuccess && approvals.data.length === 0 && (
        <p className="py-12 text-center text-zinc-500">Nothing waits for your approval.</p>
      )}
      {approvals.data?.map((approval) => (
        <ApprovalItem key={approval.thread_id} approval={approval} />
      ))}
    </div>
  )
}

function ApprovalItem({ approval }: { approval: Approval }) {
  const { busy, execute } = useChatRun()
  const toast = useToast()
  const navigate = useNavigate()
  const chat = `/chat/${approval.thread_id}`

  async function decide(decisions: Decision[]) {
    const run = await execute(null, () => resumeRun(approval.thread_id, decisions))
    const open = { label: 'Open chat', run: () => void navigate(chat) }
    if (run.status === 'error' && run.error) {
      toast.show({ message: run.error.message, action: open, duration: 0 })
    } else if (run.status === 'disconnected') {
      toast.show({ message: 'Connection lost. The assistant finishes on the server.', action: open })
    } else {
      const reply = run.text.trim() || (run.status === 'approval' ? 'Another action needs approval.' : 'Done.')
      toast.show({ message: reply.length > 140 ? `${reply.slice(0, 140)}…` : reply, action: open, duration: 8000 })
    }
  }

  return (
    <ApprovalCard
      actions={approval.actions}
      busy={busy}
      onDecide={(decisions) => void decide(decisions)}
      heading={
        <p className="flex justify-between gap-2 text-sm">
          <Link to={chat} className="truncate font-semibold text-sky-700 dark:text-sky-400">
            {approval.thread_title}
          </Link>
          <time dateTime={approval.requested_at} className="text-zinc-500">
            {timeLabel(approval.requested_at)}
          </time>
        </p>
      }
    />
  )
}
