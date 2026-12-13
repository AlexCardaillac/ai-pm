// Small pieces shared by the chat screens: message bubbles, tool chips and the approval card.
import { type ReactNode, useState } from 'react'

import { toolLabel } from './run.ts'
import type { ApprovalAction, Decision } from './types.ts'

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
    <li className="ml-10 self-end rounded-2xl rounded-br-sm bg-sky-600 px-4 py-2 whitespace-pre-wrap text-white">
      {children}
    </li>
  )
}

export function AssistantBubble({ children }: { children: ReactNode }) {
  return (
    <li
      data-role="assistant"
      className="mr-6 flex flex-col gap-2 self-start rounded-2xl rounded-bl-sm bg-white px-4 py-2 shadow-sm dark:bg-zinc-800"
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
}

export function ToolChips({ tools }: { tools: ChipTool[] }) {
  if (tools.length === 0) return null
  return (
    <ul className="flex flex-wrap gap-1" aria-label="Tools used">
      {tools.map((tool) => {
        const state = tool.ok === null ? 'running' : tool.ok ? 'ok' : 'failed'
        const mark = state === 'running' ? '…' : state === 'ok' ? '✓' : '✗'
        return (
          <li
            key={tool.call_id}
            data-tool={tool.name}
            data-state={state}
            title={tool.summary ?? undefined}
            className={`rounded-full px-2 py-0.5 text-xs ${
              state === 'failed'
                ? 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300'
                : 'bg-zinc-100 text-zinc-600 dark:bg-zinc-700 dark:text-zinc-300'
            }`}
          >
            {toolLabel(tool.name)} {mark}
            {tool.summary && state !== 'running' && <span className="opacity-70"> · {tool.summary}</span>}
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
      className="flex flex-col gap-3 rounded-2xl border-2 border-amber-400 bg-amber-50 p-4 dark:border-amber-700 dark:bg-amber-950"
    >
      {heading}
      <p className="text-sm font-semibold">The assistant wants to:</p>
      <ul className="flex flex-col gap-1">
        {actions.map((action, index) => (
          <li key={index} className="font-medium">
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
            className="min-h-11 rounded-xl border border-zinc-300 bg-white px-3 dark:border-zinc-700 dark:bg-zinc-900"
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
              className="min-h-12 rounded-xl border border-zinc-300 font-semibold dark:border-zinc-700"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => decide('reject')}
              className="min-h-12 rounded-xl bg-red-600 font-semibold text-white disabled:opacity-40"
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
              className="min-h-12 rounded-xl border border-zinc-300 font-semibold disabled:opacity-40 dark:border-zinc-700"
            >
              Reject…
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => decide('approve')}
              className="min-h-12 rounded-xl bg-sky-600 font-semibold text-white disabled:opacity-40"
            >
              Approve
            </button>
          </>
        )}
      </div>
    </section>
  )
}
