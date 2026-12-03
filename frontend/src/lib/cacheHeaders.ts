// Headers the service worker adds to API answers it serves from its offline cache.
// Shared by src/sw.ts and the API client; no imports, so the worker bundle stays small.
export const FROM_CACHE_HEADER = 'x-aipm-from-cache'
export const FETCHED_AT_HEADER = 'x-aipm-fetched-at'
