import 'fake-indexeddb/auto'

import { IDBFactory } from 'fake-indexeddb'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '../api/client.ts'
import {
  type DroppedEntry,
  enqueue,
  flushOutbox,
  listOutbox,
  onOutboxDrop,
  registerSender,
  resetOutboxForTests,
} from './outbox.ts'

const offline = () => new TypeError('Failed to fetch')

beforeEach(() => {
  globalThis.indexedDB = new IDBFactory()
})

afterEach(async () => {
  await resetOutboxForTests()
})

async function settle(): Promise<void> {
  await flushOutbox()
}

describe('outbox', () => {
  it('sends an entry and removes it once the server accepts it', async () => {
    const send = vi.fn().mockResolvedValue(undefined)
    registerSender('test', send)

    await enqueue('test', 'a', { text: 'one' })
    await settle()

    expect(send).toHaveBeenCalledExactlyOnceWith({ text: 'one' })
    expect(await listOutbox()).toEqual([])
  })

  it('keeps entries offline, in order, and sends each exactly once on reconnect', async () => {
    let online = false
    const sent: unknown[] = []
    registerSender('test', async (payload) => {
      if (!online) throw offline()
      sent.push(payload)
    })

    await enqueue('test', 'a', 1)
    await enqueue('test', 'b', 2)
    await settle()
    const pending = await listOutbox()

    online = true
    await Promise.all([flushOutbox(), flushOutbox(), flushOutbox()])

    expect(pending.map((e) => [e.id, e.attempts > 0])).toEqual([
      ['a', true],
      ['b', false],
    ])
    expect(sent).toEqual([1, 2])
    expect(await listOutbox()).toEqual([])
  })

  it.each([401, 429, 500, 503])('keeps the entry when the server answers %i', async (status) => {
    registerSender('test', () => Promise.reject(new ApiError(status, 'x', 'x')))

    await enqueue('test', 'a', 1)
    await settle()

    expect((await listOutbox()).map((e) => e.id)).toEqual(['a'])
  })

  it('drops an entry the server refuses, reports it and carries on', async () => {
    const dropped: DroppedEntry[] = []
    onOutboxDrop((d) => dropped.push(d))
    const sent: unknown[] = []
    registerSender('test', async (payload) => {
      if (payload === 'bad') throw new ApiError(422, 'empty_title', 'Add a title')
      sent.push(payload)
    })

    await enqueue('test', 'a', 'bad')
    await enqueue('test', 'b', 'good')
    await settle()

    expect(dropped.map((d) => [d.entry.id, d.error.code])).toEqual([['a', 'empty_title']])
    expect(sent).toEqual(['good'])
    expect(await listOutbox()).toEqual([])
  })

  it('sends entries added while a flush is running in the same run', async () => {
    const sent: unknown[] = []
    let addLater = true
    registerSender('test', async (payload) => {
      sent.push(payload)
      if (addLater) {
        addLater = false
        await enqueue('test', 'b', 2)
      }
    })

    await enqueue('test', 'a', 1)
    await settle()

    expect(sent).toEqual([1, 2])
    expect(await listOutbox()).toEqual([])
  })

  it('keeps entries whose sender is not registered', async () => {
    await enqueue('unknown', 'a', 1)
    await settle()

    expect((await listOutbox()).map((e) => e.kind)).toEqual(['unknown'])
  })

  it('survives a reload: entries live in IndexedDB', async () => {
    await enqueue('test', 'a', 1) // no sender registered yet
    await settle()
    await resetOutboxForTests() // like closing the app; the IndexedDB factory is kept

    const send = vi.fn().mockResolvedValue(undefined)
    registerSender('test', send)
    await settle()

    expect(send).toHaveBeenCalledExactlyOnceWith(1)
  })
})
