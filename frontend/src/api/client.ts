// The one way the app talks to the API: openapi-fetch over the types generated from the
// backend's OpenAPI schema (`just openapi`). Never hand-write request or response types.
import createClient, { type Middleware } from 'openapi-fetch'

import { FETCHED_AT_HEADER, FROM_CACHE_HEADER } from '../lib/cacheHeaders.ts'
import type { components, paths } from './schema'

export type Schemas = components['schemas']
export type Task = Schemas['TaskOut']
export type TaskPatch = Schemas['TaskPatch']
export type TaskEvent = Schemas['TaskEventOut']
export type TodayView = Schemas['TodayView']
export type Project = Schemas['ProjectOut']
export type QuickAddIn = Schemas['QuickAddIn']
export type Status = Schemas['Status']
export type Priority = Schemas['Priority']

/** An error response from the API, in its `{"error": {"code", "message"}}` shape. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

/** Read the API's error shape; anything else (a proxy's HTML page) gets a generic message. */
export function toApiError(status: number, body: unknown): ApiError {
  const error = isRecord(body) ? body.error : undefined
  if (isRecord(error) && typeof error.code === 'string' && typeof error.message === 'string') {
    return new ApiError(status, error.code, error.message)
  }
  return new ApiError(status, 'http_error', `The server answered ${status}`)
}

/** True when the request never got an HTTP answer (offline, DNS, connection reset). */
export function isNetworkError(error: unknown): boolean {
  return error instanceof TypeError
}

const unauthorizedListeners = new Set<() => void>()

/** Called whenever the session has expired, so the shell can show the login screen. */
export function onUnauthorized(listener: () => void): () => void {
  unauthorizedListeners.add(listener)
  return () => unauthorizedListeners.delete(listener)
}

const unauthorized: Middleware = {
  onResponse({ request, response }) {
    if (response.status === 401 && !request.url.endsWith('/api/auth/login')) {
      for (const listener of unauthorizedListeners) listener()
    }
  },
}

export function createApi(options: { baseUrl?: string; fetch?: (input: Request) => Promise<Response> } = {}) {
  const client = createClient<paths>({
    baseUrl: options.baseUrl ?? globalThis.location?.origin ?? '',
    fetch: options.fetch,
  })
  client.use(unauthorized)
  return client
}

export const api = createApi()

type Result<T> = { data?: T; error?: unknown; response: Response }

/** Await an openapi-fetch call: return its data, or throw an ApiError. */
export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await call
  if (!response.ok) throw toApiError(response.status, error)
  return data as T
}

export interface WithCacheInfo<T> {
  data: T
  /** When the data was fetched, if it came from the offline cache; null if fresh. */
  cachedAt: string | null
}

/** Like unwrap, and says whether the answer came from the offline cache. */
export async function unwrapWithCacheInfo<T>(call: Promise<Result<T>>): Promise<WithCacheInfo<T>> {
  const { data, error, response } = await call
  if (!response.ok) throw toApiError(response.status, error)
  const fromCache = response.headers.get(FROM_CACHE_HEADER) === '1'
  return { data: data as T, cachedAt: fromCache ? response.headers.get(FETCHED_AT_HEADER) : null }
}
