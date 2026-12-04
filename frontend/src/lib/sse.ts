// Server-sent events over fetch. EventSource can't POST, and the chat endpoints are POSTs,
// so the stream is read from the response body and parsed here (WHATWG SSE rules).

export interface SseMessage {
  event: string
  data: string
}

/** Split a byte stream into SSE messages. Comment lines (keep-alive pings) are skipped. */
export async function* readSse(stream: ReadableStream<Uint8Array>): AsyncGenerator<SseMessage> {
  const reader = stream.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let event = ''
  let data: string[] = []

  function* takeLines(final: boolean): Generator<string> {
    for (;;) {
      const end = buffer.search(/[\r\n]/)
      if (end < 0) break
      // A lone \r at the end of a chunk may be the first half of \r\n: wait for more.
      if (buffer[end] === '\r' && end === buffer.length - 1 && !final) break
      const line = buffer.slice(0, end)
      const skip = buffer[end] === '\r' && buffer[end + 1] === '\n' ? 2 : 1
      buffer = buffer.slice(end + skip)
      yield line
    }
  }

  function* handle(line: string): Generator<SseMessage> {
    if (line === '') {
      if (data.length > 0) yield { event: event || 'message', data: data.join('\n') }
      event = ''
      data = []
      return
    }
    if (line.startsWith(':')) return
    const colon = line.indexOf(':')
    const field = colon < 0 ? line : line.slice(0, colon)
    let value = colon < 0 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') event = value
    else if (field === 'data') data.push(value)
  }

  for (;;) {
    const { value, done } = await reader.read()
    buffer += value ? decoder.decode(value, { stream: true }) : decoder.decode()
    for (const line of takeLines(done)) yield* handle(line)
    if (done) {
      if (buffer) yield* handle(buffer)
      yield* handle('')
      return
    }
  }
}
