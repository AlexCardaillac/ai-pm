import { type FormEvent, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { useOnline } from '../../shell/online.ts'
import { ApprovalCard, AssistantBubble, RichText, ToolChips, UserBubble } from './parts.tsx'
import { createThread, resumeRun, sendMessage, useThread } from './queries.ts'
import type { Decision } from './types.ts'
import { useChatRun } from './useChatRun.ts'

/** One conversation: its history, the run streaming in, approvals, and the message box. */
export default function ChatThread() {
  const params = useParams()
  const id = params.id && params.id !== 'new' ? params.id : null
  const thread = useThread(id)
  const { run, busy, execute, clear } = useChatRun()
  const [text, setText] = useState('')
  const [plan, setPlan] = useState(false)
  // How many messages the history had when the run started: once the refreshed history has
  // more, it contains the run, and the live bubbles step aside (nothing shows twice).
  const [baseline, setBaseline] = useState(0)
  const online = useOnline()
  const navigate = useNavigate()
  const end = useRef<HTMLDivElement>(null)

  const data = thread.data
  const messages = data?.messages ?? []
  const serverRunning = Boolean(data?.thread.running) && !run
  const pending =
    run?.status === 'approval'
      ? run.approval
      : run?.status === 'streaming'
        ? null
        : (data?.thread.pending_approval?.actions ?? null)
  const canSend = online && !busy && !serverRunning && !pending && text.trim().length > 0

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, run?.text, run?.tools.length, pending])

  async function send(message: string, planned: boolean) {
    setBaseline(messages.length)
    let threadId = id
    if (!threadId) {
      threadId = await createThread()
      void navigate(`/chat/${threadId}`, { replace: true })
    }
    const target = threadId
    await execute(message, () => sendMessage(target, message, planned))
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!canSend) return
    const message = text.trim()
    setText('')
    setPlan(false)
    void send(message, plan)
  }

  function decide(decisions: Decision[]) {
    if (!id) return
    setBaseline(messages.length)
    void execute(null, () => resumeRun(id, decisions))
  }

  const live =
    run !== null &&
    messages.length === baseline &&
    (run.status === 'streaming' || run.status === 'approval' || run.status === 'done')

  return (
    <div className="flex flex-col gap-4 py-4">
      <header className="flex items-center gap-3">
        <Link to="/chat" className="min-h-11 content-center text-sm text-sky-600">
          ← Chats
        </Link>
        <h1 className="flex-1 truncate text-lg font-bold">{data?.thread.title ?? 'New chat'}</h1>
      </header>

      {thread.isError && (
        <p role="alert" className="text-sm text-red-600">
          Couldn't load this chat. {thread.error.message}
        </p>
      )}
      {!id && messages.length === 0 && !run && (
        <p className="py-8 text-center text-zinc-500">
          Ask about your tasks: "What should I do first today?", "Add a task to reply to the reviewers by
          Friday". Tap Plan for planning questions.
        </p>
      )}

      <ol aria-label="Messages" className="flex flex-col gap-3">
        {messages.map((message) =>
          message.role === 'user' ? (
            <UserBubble key={message.id}>{message.text}</UserBubble>
          ) : (
            <AssistantBubble key={message.id}>
              <ToolChips tools={message.tools} />
              {message.text && (
                <p className="whitespace-pre-wrap">
                  <RichText text={message.text} />
                </p>
              )}
            </AssistantBubble>
          ),
        )}
        {live && run.userText && <UserBubble>{run.userText}</UserBubble>}
        {live && (run.tools.length > 0 || run.text || run.status === 'streaming') && (
          <AssistantBubble>
            <ToolChips tools={run.tools} />
            {run.text ? (
              <p className="whitespace-pre-wrap">
                <RichText text={run.text} />
              </p>
            ) : (
              run.status === 'streaming' && (
                <p aria-label="Thinking" className="animate-pulse text-zinc-400">
                  •••
                </p>
              )
            )}
          </AssistantBubble>
        )}
      </ol>

      {serverRunning && (
        <p role="status" className="animate-pulse text-sm text-zinc-500">
          Still working on your last message…
        </p>
      )}
      {pending && <ApprovalCard actions={pending} busy={busy} onDecide={decide} />}
      {run?.status === 'error' && run.error && (
        <div role="alert" className="flex flex-col gap-2 rounded-xl bg-red-50 p-3 text-sm text-red-800 dark:bg-red-950 dark:text-red-200">
          <p>{run.error.message}</p>
          <div className="flex gap-2">
            {run.userText && run.error.code !== 'approval_pending' && (
              <button
                type="button"
                disabled={!online}
                onClick={() => run.userText && void send(run.userText, false)}
                className="min-h-11 rounded-lg bg-red-600 px-4 font-semibold text-white disabled:opacity-40"
              >
                Retry
              </button>
            )}
            <button type="button" onClick={clear} className="min-h-11 px-3 font-semibold">
              Dismiss
            </button>
          </div>
        </div>
      )}
      {run?.status === 'disconnected' && (
        <p role="status" className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-100">
          Connection lost. The assistant finishes on the server; this chat updates when you're back online.
        </p>
      )}
      <div ref={end} />

      <form
        onSubmit={submit}
        className="fixed inset-x-0 bottom-[calc(3.5rem+env(safe-area-inset-bottom))] z-20 mx-auto flex max-w-xl flex-col gap-2 border-t border-zinc-200 bg-zinc-50/95 px-4 py-2 backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/95"
      >
        <div className="flex gap-2">
          <button
            type="button"
            aria-pressed={plan}
            onClick={() => setPlan((current) => !current)}
            title="Use the planning model for this message"
            className={`min-h-12 rounded-xl border px-3 text-sm font-semibold ${
              plan ? 'border-sky-600 bg-sky-50 text-sky-700 dark:bg-sky-950 dark:text-sky-300' : 'border-zinc-300 dark:border-zinc-700'
            }`}
          >
            Plan
          </button>
          <input
            aria-label="Message"
            placeholder={online ? 'Ask about your tasks…' : 'Offline: chat needs a connection'}
            enterKeyHint="send"
            autoComplete="off"
            maxLength={4000}
            disabled={!online}
            value={text}
            onChange={(event) => setText(event.target.value)}
            className="min-h-12 min-w-0 flex-1 rounded-xl border border-zinc-300 bg-white px-4 text-base dark:border-zinc-700 dark:bg-zinc-900"
          />
          <button
            type="submit"
            disabled={!canSend}
            className="min-h-12 rounded-xl bg-sky-600 px-4 font-semibold text-white disabled:opacity-40"
          >
            Send
          </button>
        </div>
      </form>
    </div>
  )
}
