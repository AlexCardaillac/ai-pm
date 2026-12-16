import { useEffect, useRef } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { useToast } from '../../shell/useToast.ts'
import { PageHeader } from '../../ui/PageHeader.tsx'
import { ApprovalCard } from './parts.tsx'
import { resumeRun, useApprovals } from './queries.ts'
import { timeLabel } from './time.ts'
import type { Approval, Decision } from './types.ts'
import { useChatRun } from './useChatRun.ts'

/** Every action waiting for approval, across chats. The approval push opens this screen at
 * `/approvals#<thread_id>`, and that item is scrolled to and highlighted. */
export default function Approvals() {
  const approvals = useApprovals()
  const highlighted = decodeURIComponent(useLocation().hash.slice(1))

  return (
    <div className="flex flex-col gap-4 py-6">
      <PageHeader title="Approvals" eyebrow="Actions the assistant wants to take" />
      {approvals.isError && (
        <p role="alert" className="text-sm text-danger">
          Couldn't load approvals. {approvals.error.message}
        </p>
      )}
      {approvals.isSuccess && approvals.data.length === 0 && (
        <p className="py-12 text-center text-muted">Nothing waits for your approval.</p>
      )}
      {approvals.data?.map((approval) => (
        <ApprovalItem
          key={approval.thread_id}
          approval={approval}
          highlighted={approval.thread_id === highlighted}
        />
      ))}
    </div>
  )
}

function ApprovalItem({ approval, highlighted }: { approval: Approval; highlighted: boolean }) {
  const { busy, execute } = useChatRun()
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (highlighted) ref.current?.scrollIntoView({ block: 'center' })
  }, [highlighted])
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
    <div
      ref={ref}
      id={`approval-${approval.thread_id}`}
      data-highlighted={highlighted || undefined}
      className={highlighted ? 'rounded-3xl ring-2 ring-accent ring-offset-2 ring-offset-canvas' : undefined}
    >
      <ApprovalCard
        actions={approval.actions}
        busy={busy}
        onDecide={(decisions) => void decide(decisions)}
        heading={
          <p className="flex justify-between gap-2 text-sm">
            <Link to={chat} className="truncate font-semibold text-accent">
              {approval.thread_title}
            </Link>
            <time dateTime={approval.requested_at} className="text-muted">
              {timeLabel(approval.requested_at)}
            </time>
          </p>
        }
      />
    </div>
  )
}
