import { describe, expect, it } from 'vitest'

import { type SseMessage, readSse } from './sse.ts'

function streamOf(...chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
}

async function collect(stream: ReadableStream<Uint8Array>): Promise<SseMessage[]> {
  const out: SseMessage[] = []
  for await (const message of readSse(stream)) out.push(message)
  return out
}

describe('readSse', () => {
  it('reads events with CRLF line endings, as sse-starlette sends them', async () => {
    const body = 'event: token\r\ndata: {"text":"Hi"}\r\n\r\nevent: done\r\ndata: {}\r\n\r\n'
    expect(await collect(streamOf(body))).toEqual([
      { event: 'token', data: '{"text":"Hi"}' },
      { event: 'done', data: '{}' },
    ])
  })

  it('joins events split across chunks, including a CRLF split in two', async () => {
    const chunks = ['event: tok', 'en\r', '\ndata: {"text":', '"a"}\r\n', '\r\n']
    expect(await collect(streamOf(...chunks))).toEqual([{ event: 'token', data: '{"text":"a"}' }])
  })

  it('skips keep-alive comments and blocks without data', async () => {
    const body = ': ping - 2026-12-04\r\n\r\nevent: x\n\nevent: done\ndata: {}\n\n'
    expect(await collect(streamOf(body))).toEqual([{ event: 'done', data: '{}' }])
  })

  it('joins multi-line data and defaults the event name', async () => {
    expect(await collect(streamOf('data: a\ndata: b\n\n'))).toEqual([{ event: 'message', data: 'a\nb' }])
  })

  it('flushes a last event that has no trailing blank line', async () => {
    expect(await collect(streamOf('event: done\ndata: {}'))).toEqual([{ event: 'done', data: '{}' }])
  })
})
