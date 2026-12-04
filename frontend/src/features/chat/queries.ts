// Server state for chat (TanStack Query). Every key starts with "chat".
import { type QueryClient, useQuery } from '@tanstack/react-query'

import { api, unwrap } from '../../api/client.ts'
import type { Decision } from './types.ts'

export const chatKeys = {
  all: ['chat'] as const,
  threads: ['chat', 'threads'] as const,
  thread: (id: string) => ['chat', 'thread', id] as const,
  approvals: ['chat', 'approvals'] as const,
  usage: ['chat', 'usage'] as const,
}

/** While a run continues on the server (the stream was lost), poll until it ends. */
const RUNNING_POLL_MS = 2_000

export function useThreads() {
  return useQuery({
    queryKey: chatKeys.threads,
    queryFn: () => unwrap(api.GET('/api/chat/threads')),
  })
}

export function useThread(id: string | null) {
  return useQuery({
    queryKey: chatKeys.thread(id ?? 'new'),
    queryFn: () =>
      unwrap(api.GET('/api/chat/threads/{thread_id}/messages', { params: { path: { thread_id: id ?? '' } } })),
    enabled: id !== null,
    refetchInterval: (query) => (query.state.data?.thread.running ? RUNNING_POLL_MS : false),
  })
}

export function useApprovals() {
  return useQuery({
    queryKey: chatKeys.approvals,
    queryFn: () => unwrap(api.GET('/api/approvals')),
  })
}

export function useUsage() {
  return useQuery({
    queryKey: chatKeys.usage,
    queryFn: () => unwrap(api.GET('/api/chat/usage')),
  })
}

export function createThread(): Promise<string> {
  return unwrap(api.POST('/api/chat/threads', { body: {} })).then((thread) => thread.id)
}

export function sendMessage(threadId: string, text: string, plan: boolean) {
  return unwrap(
    api.POST('/api/chat/threads/{thread_id}/messages', {
      params: { path: { thread_id: threadId } },
      body: { text, plan },
      parseAs: 'stream',
    }),
  )
}

export function resumeRun(threadId: string, decisions: Decision[]) {
  return unwrap(
    api.POST('/api/chat/threads/{thread_id}/resume', {
      params: { path: { thread_id: threadId } },
      body: { decisions },
      parseAs: 'stream',
    }),
  )
}

/**
 * After a run: refresh chat, and, if tools ran, every other feature's data too (the agent may
 * have changed tasks). Chat can't know other features' keys, so it refreshes all but its own.
 */
export async function refreshAfterRun(queryClient: QueryClient, toolsRan: boolean): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: chatKeys.all }),
    toolsRan ? queryClient.invalidateQueries({ predicate: (query) => query.queryKey[0] !== 'chat' }) : null,
  ])
}
