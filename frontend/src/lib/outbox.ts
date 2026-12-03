// Offline outbox (shell): writes that must survive no signal, kept in IndexedDB and replayed
// when the app is online again. Features register a sender per `kind` and enqueue entries;
// the shell flushes on start, on the `online` event and when the app becomes visible.
// No Background Sync: iOS Safari doesn't support it (docs/PLAN.md, Offline behaviour).
//
// Each entry's id is the request's client_id, so a replay the server already saw is a no-op.
import { type DBSchema, type IDBPDatabase, openDB } from 'idb'

import { ApiError, isNetworkError } from '../api/client.ts'

export interface OutboxEntry {
  /** The request's client_id (uuid). */
  id: string
  /** Which registered sender replays it, e.g. "tasks.quick_add". */
  kind: string
  payload: unknown
  createdAt: string
  attempts: number
}

/** An entry the server refused (a 4xx other than auth or rate limit). It is removed. */
export interface DroppedEntry {
  entry: OutboxEntry
  error: ApiError
}

type Sender = (payload: unknown) => Promise<void>

interface OutboxDB extends DBSchema {
  entries: { key: string; value: OutboxEntry; indexes: { createdAt: string } }
}

const DB_NAME = 'aipm-outbox'
const senders = new Map<string, Sender>()
const changeListeners = new Set<() => void>()
const dropListeners = new Set<(dropped: DroppedEntry) => void>()
let dbPromise: Promise<IDBPDatabase<OutboxDB>> | null = null
let flushing: Promise<void> | null = null
let flushAgain = false

function db(): Promise<IDBPDatabase<OutboxDB>> {
  dbPromise ??= openDB<OutboxDB>(DB_NAME, 1, {
    upgrade(database) {
      const store = database.createObjectStore('entries', { keyPath: 'id' })
      store.createIndex('createdAt', 'createdAt')
    },
  })
  return dbPromise
}

function changed(): void {
  for (const listener of changeListeners) listener()
}

export function registerSender(kind: string, sender: Sender): void {
  senders.set(kind, sender)
}

export function onOutboxChange(listener: () => void): () => void {
  changeListeners.add(listener)
  return () => changeListeners.delete(listener)
}

export function onOutboxDrop(listener: (dropped: DroppedEntry) => void): () => void {
  dropListeners.add(listener)
  return () => dropListeners.delete(listener)
}

/** Pending entries, oldest first. */
export async function listOutbox(kind?: string): Promise<OutboxEntry[]> {
  const entries = await (await db()).getAllFromIndex('entries', 'createdAt')
  return kind ? entries.filter((entry) => entry.kind === kind) : entries
}

/** Store an entry, then try to send everything. Resolves once it is stored, not sent. */
export async function enqueue(kind: string, id: string, payload: unknown): Promise<void> {
  const entry: OutboxEntry = { id, kind, payload, createdAt: new Date().toISOString(), attempts: 0 }
  await (await db()).put('entries', entry)
  changed()
  void flushOutbox()
}

/** Should this failure keep the entry for a later try? */
function isRetryable(error: unknown): boolean {
  if (isNetworkError(error)) return true
  if (error instanceof ApiError) {
    return error.status >= 500 || [401, 408, 429].includes(error.status)
  }
  return true // a bug in a sender must not lose the user's data
}

/** One pass over the outbox. False if it stopped early to retry later. */
async function flushOnce(): Promise<boolean> {
  for (const entry of await listOutbox()) {
    const send = senders.get(entry.kind)
    if (!send) continue // its feature isn't loaded; keep it
    const store = await db()
    try {
      await send(entry.payload)
    } catch (error) {
      if (isRetryable(error)) {
        await store.put('entries', { ...entry, attempts: entry.attempts + 1 })
        changed()
        return false // offline or the server is unwell: stop, keep the order, retry later
      }
      await store.delete('entries', entry.id)
      changed()
      for (const listener of dropListeners) listener({ entry, error: error as ApiError })
      continue
    }
    await store.delete('entries', entry.id)
    changed()
  }
  return true
}

/**
 * Send pending entries in order. Calls during a run share it; entries added meanwhile are
 * sent by the same run.
 */
export function flushOutbox(): Promise<void> {
  if (flushing) {
    flushAgain = true
    return flushing
  }
  flushing = (async () => {
    let completed = true
    do {
      flushAgain = false
      completed = await flushOnce()
    } while (completed && flushAgain)
  })().finally(() => {
    flushing = null
  })
  return flushing
}

/** Flush now, when the connection returns and when the app comes back to the foreground. */
export function startOutbox(): () => void {
  const flush = () => void flushOutbox()
  const onVisible = () => {
    if (document.visibilityState === 'visible') flush()
  }
  window.addEventListener('online', flush)
  document.addEventListener('visibilitychange', onVisible)
  flush()
  return () => {
    window.removeEventListener('online', flush)
    document.removeEventListener('visibilitychange', onVisible)
  }
}

/** Tests only: forget the open database and every registration. */
export async function resetOutboxForTests(): Promise<void> {
  if (dbPromise) (await dbPromise).close()
  dbPromise = null
  flushing = null
  flushAgain = false
  senders.clear()
  changeListeners.clear()
  dropListeners.clear()
}
