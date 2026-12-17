// A run as it streams in: the assistant's text so far, its tool chips, and how it ended.
// Pure functions, so the screen logic is tested without a server.
import { type SseMessage, readSse } from '../../lib/sse.ts'
import type { ApprovalAction, ChatError, ChatEvent, ToolTaskRef } from './types.ts'

export interface LiveTool {
  call_id: string
  name: string
  ok: boolean | null
  summary: string | null
  /** The task the tool returned, when it returned one: the chip shows its project and opens it. */
  task: ToolTaskRef | null
}

export type RunStatus = 'streaming' | 'done' | 'approval' | 'error' | 'disconnected'

export interface LiveRun {
  /** The message that started the run; null when it resumes after an approval. */
  userText: string | null
  text: string
  tools: LiveTool[]
  status: RunStatus
  approval: ApprovalAction[] | null
  error: ChatError | null
}

export function startRun(userText: string | null): LiveRun {
  return { userText, text: '', tools: [], status: 'streaming', approval: null, error: null }
}

export function applyEvent(run: LiveRun, event: ChatEvent): LiveRun {
  switch (event.event) {
    case 'token':
      return { ...run, text: run.text + event.data.text }
    case 'tool_start':
      return {
        ...run,
        tools: [
          ...run.tools,
          { call_id: event.data.call_id, name: event.data.name, ok: null, summary: null, task: null },
        ],
      }
    case 'tool_end': {
      const known = run.tools.some((tool) => tool.call_id === event.data.call_id)
      const ended: LiveTool = {
        call_id: event.data.call_id,
        name: event.data.name,
        ok: event.data.ok,
        summary: event.data.summary,
        task: event.data.task ?? null,
      }
      return {
        ...run,
        tools: known
          ? run.tools.map((tool) =>
              tool.call_id === ended.call_id ? { ...ended, name: tool.name || ended.name } : tool,
            )
          : [...run.tools, ended],
      }
    }
    case 'approval_required':
      return { ...run, status: 'approval', approval: event.data.actions }
    case 'done':
      return run.status === 'approval' ? run : { ...run, status: 'done' }
    case 'error':
      return { ...run, status: 'error', error: event.data }
  }
}

/** The run's state once its stream has closed: a stream that just stops is a lost connection. */
export function endRun(run: LiveRun): LiveRun {
  return run.status === 'streaming' ? { ...run, status: 'disconnected' } : run
}

const EVENT_NAMES = new Set<string>(['token', 'tool_start', 'tool_end', 'approval_required', 'done', 'error'])

export function toChatEvent(message: SseMessage): ChatEvent | null {
  if (!EVENT_NAMES.has(message.event)) return null
  try {
    return { event: message.event, data: JSON.parse(message.data) } as ChatEvent
  } catch {
    return null
  }
}

export async function* chatEvents(stream: ReadableStream<Uint8Array>): AsyncGenerator<ChatEvent> {
  for await (const message of readSse(stream)) {
    const event = toChatEvent(message)
    if (event) yield event
  }
}

/** "list_tasks" -> "List tasks": tool names come from any feature, so no per-tool wording. */
export function toolLabel(name: string): string {
  const words = name.replaceAll('_', ' ').trim()
  return words ? words[0].toUpperCase() + words.slice(1) : 'Tool'
}
