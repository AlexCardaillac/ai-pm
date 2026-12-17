import { type FormEvent, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'

import { useOnline } from '../../shell/online.ts'
import { useToast } from '../../shell/useToast.ts'
import { useStickToBottom } from '../../ui/useStickToBottom.ts'
import { Icon } from '../../ui/Icon.tsx'
import { BackButton, PageHeader } from '../../ui/PageHeader.tsx'
import { button } from '../../ui/styles.ts'
import { confirmDeleteThread } from './confirmDelete.ts'
import { ApprovalCard, AssistantBubble, RichText, ToolChips, UserBubble } from './parts.tsx'
import { createThread, resumeRun, sendMessage, useDeleteThread, useRenameThread, useThread } from './queries.ts'
import { RenameForm } from './RenameForm.tsx'
import { Starters } from './Starters.tsx'
import { TaskPreview } from './TaskPreview.tsx'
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
  const [renaming, setRenaming] = useState(false)
  // The task a tapped tool chip opened in the preview sheet.
  const [previewTask, setPreviewTask] = useState<number | null>(null)
  const rename = useRenameThread()
  const remove = useDeleteThread()
  const toast = useToast()
  const online = useOnline()
  const navigate = useNavigate()
  const page = useRef<HTMLDivElement>(null)
  const stick = useStickToBottom(page)
  const input = useRef<HTMLInputElement>(null)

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

  async function send(message: string, planned: boolean) {
    setBaseline(messages.length)
    stick()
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
    stick()
    void execute(null, () => resumeRun(id, decisions))
  }

  const title = data?.thread.title ?? 'New chat'
  // Not while the assistant is answering: the server refuses to delete a running chat.
  const canManage = id !== null && data !== undefined && online && !busy && !serverRunning

  async function saveTitle(newTitle: string) {
    if (!id) return
    try {
      await rename.mutateAsync({ id, title: newTitle })
      setRenaming(false)
    } catch (error) {
      toast.show({ message: `Not renamed: ${error instanceof Error ? error.message : String(error)}` })
    }
  }

  async function deleteThread() {
    if (!id || !confirmDeleteThread(title)) return
    try {
      await remove.mutateAsync(id)
      void navigate('/chat', { replace: true })
    } catch (error) {
      toast.show({ message: `Not deleted: ${error instanceof Error ? error.message : String(error)}` })
    }
  }

  const actions = id !== null && (
    <div className="flex gap-2">
      <button
        type="button"
        aria-label="Rename chat"
        disabled={!canManage}
        onClick={() => setRenaming(true)}
        className="flex size-11 items-center justify-center rounded-full text-ink active:bg-surface-2 disabled:opacity-40"
      >
        <Icon name="pencil" className="size-5" />
      </button>
      <button
        type="button"
        aria-label="Delete chat"
        disabled={!canManage || remove.isPending}
        onClick={() => void deleteThread()}
        className="flex size-11 items-center justify-center rounded-full text-danger active:bg-danger-soft disabled:opacity-40"
      >
        <Icon name="trash" className="size-5" />
      </button>
    </div>
  )

  const live =
    run !== null &&
    messages.length === baseline &&
    (run.status === 'streaming' || run.status === 'approval' || run.status === 'done')

  return (
    <div ref={page} className="flex flex-col gap-4 py-4">
      {renaming ? (
        <div className="flex flex-col gap-3 pt-2">
          <BackButton back={{ to: '/chat', label: 'Chats' }} />
          <RenameForm
            title={title}
            saving={rename.isPending}
            onSave={(newTitle) => void saveTitle(newTitle)}
            onCancel={() => setRenaming(false)}
          />
        </div>
      ) : (
        <PageHeader compact back={{ to: '/chat', label: 'Chats' }} title={title} action={actions} />
      )}

      {thread.isError && (
        <p role="alert" className="text-sm text-danger">
          Couldn't load this chat. {thread.error.message}
        </p>
      )}
      {!id && messages.length === 0 && !run && (
        <Starters
          disabled={!online || busy}
          onSend={(message, planned) => void send(message, planned)}
          onFill={(message) => {
            setText(message)
            input.current?.focus()
          }}
        />
      )}

      <ol aria-label="Messages" className="flex flex-col gap-3">
        {messages.map((message) =>
          message.role === 'user' ? (
            <UserBubble key={message.id}>{message.text}</UserBubble>
          ) : (
            <AssistantBubble key={message.id}>
              <ToolChips tools={message.tools} onOpenTask={setPreviewTask} />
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
            <ToolChips tools={run.tools} onOpenTask={setPreviewTask} />
            {run.text ? (
              <p className="whitespace-pre-wrap">
                <RichText text={run.text} />
              </p>
            ) : (
              run.status === 'streaming' && (
                <p aria-label="Thinking" className="animate-pulse text-muted">
                  •••
                </p>
              )
            )}
          </AssistantBubble>
        )}
      </ol>

      {serverRunning && (
        <p role="status" className="animate-pulse text-sm text-muted">
          Still working on your last message…
        </p>
      )}
      {pending && <ApprovalCard actions={pending} busy={busy} onDecide={decide} />}
      {run?.status === 'error' && run.error && (
        <div role="alert" className="flex flex-col gap-3 rounded-3xl bg-danger-soft p-4 text-sm text-danger">
          <p>{run.error.message}</p>
          <div className="flex gap-2">
            {run.userText && run.error.code !== 'approval_pending' && (
              <button
                type="button"
                disabled={!online}
                onClick={() => run.userText && void send(run.userText, false)}
                className={`${button('primary', { small: true })} bg-danger text-on-accent`}
              >
                Retry
              </button>
            )}
            <button type="button" onClick={clear} className={button('ghost', { small: true })}>
              Dismiss
            </button>
          </div>
        </div>
      )}
      {run?.status === 'disconnected' && (
        <p role="status" className="rounded-3xl bg-surface-2 p-4 text-sm">
          Connection lost. The assistant finishes on the server; this chat updates when you're back online.
        </p>
      )}

      {previewTask !== null && <TaskPreview taskId={previewTask} onClose={() => setPreviewTask(null)} />}

      <form
        onSubmit={submit}
        className="fixed inset-x-0 bottom-[calc(3.5rem+env(safe-area-inset-bottom))] z-20 mx-auto max-w-xl bg-linear-to-t from-canvas from-70% to-transparent px-4 pt-4 pb-2"
      >
        <div className="flex items-center gap-1 rounded-full bg-surface p-1.5 shadow-float">
          <button
            type="button"
            aria-pressed={plan}
            onClick={() => setPlan((current) => !current)}
            title="Use the planning model for this message"
            className={`min-h-11 shrink-0 rounded-full px-4 text-sm font-semibold transition ${
              plan ? 'bg-accent text-on-accent' : 'bg-surface-2 text-muted'
            }`}
          >
            Plan
          </button>
          <input
            ref={input}
            aria-label="Message"
            placeholder={online ? 'Ask about your tasks…' : 'Offline: chat needs a connection'}
            enterKeyHint="send"
            autoComplete="off"
            maxLength={4000}
            disabled={!online}
            value={text}
            onChange={(event) => setText(event.target.value)}
            className="min-h-11 min-w-0 flex-1 bg-transparent px-2 text-base placeholder:text-muted focus:outline-none"
          />
          <button
            type="submit"
            aria-label="Send"
            disabled={!canSend}
            className="flex size-11 shrink-0 items-center justify-center rounded-full bg-ink text-canvas transition active:scale-95 disabled:opacity-30"
          >
            <Icon name="arrowUp" className="size-5" />
          </button>
        </div>
      </form>
    </div>
  )
}
