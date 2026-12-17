// Small pieces shared by the chat screens: message bubbles, tool chips and the approval card.
import { type ReactNode, useState } from 'react'

import { Icon } from '../../ui/Icon.tsx'
import { button, field } from '../../ui/styles.ts'
import { toolLabel } from './run.ts'
import type { ApprovalAction, Decision, ToolTaskRef } from './types.ts'

/** Assistant replies may use **bold**; everything else is shown as typed. */
export function RichText({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*\n]+\*\*)/g)
  return (
    <>
      {parts.map((part, index) =>
        part.startsWith('**') && part.endsWith('**') && part.length > 4 ? (
          <strong key={index}>{part.slice(2, -2)}</strong>
        ) : (
          part
        ),
      )}
    </>
  )
}

export function UserBubble({ children }: { children: ReactNode }) {
  return (
    <li className="ml-12 self-end rounded-3xl rounded-br-md bg-ink px-4 py-2.5 whitespace-pre-wrap text-canvas">
      {children}
    </li>
  )
}

export function AssistantBubble({ children }: { children: ReactNode }) {
  return (
    <li
      data-role="assistant"
      className="mr-8 flex flex-col gap-2 self-start rounded-3xl rounded-bl-md bg-surface px-4 py-3 shadow-card"
    >
      {children}
    </li>
  )
}

export interface ChipTool {
  call_id: string
  name: string
  ok: boolean | null
  summary: string | null
  task?: ToolTaskRef | null
}

/**
 * One chip per tool call. A tool that returned one task (added, changed, done...) shows the
 * task's project, and, given `onOpenTask`, opens a preview of it when tapped.
 */
export function ToolChips({ tools, onOpenTask }: { tools: ChipTool[]; onOpenTask?: (taskId: number) => void }) {
  if (tools.length === 0) return null
  return (
    <ul className="flex flex-wrap gap-1" aria-label="Tools used">
      {tools.map((tool) => {
        const state = tool.ok === null ? 'running' : tool.ok ? 'ok' : 'failed'
        const mark = state === 'running' ? '…' : state === 'ok' ? '✓' : '✗'
        const task = state === 'ok' ? (tool.task ?? null) : null
        const content = (
          <>
            {toolLabel(tool.name)} {mark}
            {tool.summary && state !== 'running' && <span className="opacity-70"> · {tool.summary}</span>}
            {task?.project && (
              <span data-project className="inline-flex items-center gap-0.5 font-medium text-ink">
                {' · '}
                <Icon name="folder" className="size-3.5" />
                {task.project}
              </span>
            )}
          </>
        )
        const colours =
          state === 'failed' ? 'bg-danger-soft text-danger' : state === 'ok' ? 'bg-surface-2 text-muted' : 'bg-accent-soft text-ink'
        return (
          <li
            key={tool.call_id}
            data-tool={tool.name}
            data-state={state}
            title={tool.summary ?? undefined}
            className={`rounded-full text-xs ${colours}`}
          >
            {task && onOpenTask ? (
              <button
                type="button"
                aria-haspopup="dialog"
                onClick={() => onOpenTask(task.id)}
                className="inline-flex min-h-8 items-center gap-0.5 rounded-full px-2.5 py-1 text-left active:bg-line"
              >
                <span>{content}</span>
                <Icon name="forward" className="size-3.5 shrink-0" />
              </button>
            ) : (
              <span className="inline-block px-2.5 py-1">{content}</span>
            )}
          </li>
        )
      })}
    </ul>
  )
}

/**
 * Approve or reject paused actions. One decision applies to every action on the card;
 * the agent sees a rejection's reason.
 */
export function ApprovalCard({
  actions,
  busy,
  onDecide,
  heading,
}: {
  actions: ApprovalAction[]
  busy: boolean
  onDecide: (decisions: Decision[]) => void
  heading?: ReactNode
}) {
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')

  function decide(type: Decision['type']) {
    const message = type === 'reject' && reason.trim() ? reason.trim() : null
    onDecide(actions.map(() => ({ type, message })))
  }

  return (
    <section
      aria-label="Approval needed"
      className="flex flex-col gap-3 rounded-3xl bg-accent-soft p-5"
    >
      {heading}
      <p className="text-sm font-semibold">The assistant wants to:</p>
      <ul className="flex flex-col gap-2">
        {actions.map((action, index) => (
          <li key={index} className="rounded-2xl bg-surface px-4 py-3 font-medium">
            {action.description}
          </li>
        ))}
      </ul>
      {rejecting && (
        <label className="flex flex-col gap-1 text-sm">
          Reason (optional, the assistant sees it)
          <input
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            maxLength={500}
            className={field}
          />
        </label>
      )}
      <div className="grid grid-cols-2 gap-2">
        {rejecting ? (
          <>
            <button
              type="button"
              disabled={busy}
              onClick={() => setRejecting(false)}
              className={button('secondary')}
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => decide('reject')}
              className={`${button('primary')} bg-danger text-on-accent`}
            >
              Reject
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              disabled={busy}
              onClick={() => setRejecting(true)}
              className={button('secondary')}
            >
              Reject…
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => decide('approve')}
              className={button('primary')}
            >
              Approve
            </button>
          </>
        )}
      </div>
    </section>
  )
}
