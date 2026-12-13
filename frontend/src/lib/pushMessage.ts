// What a push carries and how a tap on it is handled. Shared by src/sw.ts and the app; no
// imports, so the worker bundle stays small. The backend sends {title, body, url, tag}
// (backend/app/features/push/sender.py).

export interface PushPayload {
  title: string
  body: string
  /** A path inside the app, e.g. /approvals#<thread>. */
  url: string
  tag: string
}

/** The worker asks an open window to go to a URL without reloading the app. */
export const OPEN_URL_MESSAGE = 'OPEN_URL'

export interface OpenUrlMessage {
  type: typeof OPEN_URL_MESSAGE
  url: string
}

const FALLBACK: PushPayload = { title: 'AI PM', body: '', url: '/today', tag: 'aipm' }

function text(value: unknown, fallback: string): string {
  return typeof value === 'string' && value.trim() ? value : fallback
}

/** Only paths inside the app: a push must never open another site. */
export function safePath(value: unknown): string {
  return typeof value === 'string' && value.startsWith('/') && !value.startsWith('//')
    ? value
    : FALLBACK.url
}

/** Read a push's data. Anything unexpected still shows a notification (browsers require
 * one for every push) that opens Today. */
export function parsePushPayload(data: string | null | undefined): PushPayload {
  let raw: unknown = null
  try {
    raw = data ? JSON.parse(data) : null
  } catch {
    raw = { body: data }
  }
  const record = typeof raw === 'object' && raw !== null ? (raw as Record<string, unknown>) : {}
  return {
    title: text(record.title, FALLBACK.title),
    body: text(record.body, FALLBACK.body),
    url: safePath(record.url),
    tag: text(record.tag, FALLBACK.tag),
  }
}

export function isOpenUrlMessage(data: unknown): data is OpenUrlMessage {
  return (
    typeof data === 'object' &&
    data !== null &&
    (data as { type?: unknown }).type === OPEN_URL_MESSAGE &&
    typeof (data as { url?: unknown }).url === 'string'
  )
}

/** Which open window a tap should use: a focused one of ours first, then any of ours. */
export function pickWindow<T extends { url: string; focused: boolean }>(
  windows: readonly T[],
  origin: string,
): T | undefined {
  const ours = windows.filter((client) => new URL(client.url).origin === origin)
  return ours.find((client) => client.focused) ?? ours[0]
}
