import { describe, it, expect } from 'vitest'
import { parseSSE } from '../sse'

function streamOf(chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(c) { for (const k of chunks) c.enqueue(k); c.close() },
  })
}
async function collect(s: ReadableStream<Uint8Array>) {
  const out: { event: string; data: string }[] = []
  for await (const e of parseSSE(s)) out.push(e)
  return out
}
const enc = (s: string) => new TextEncoder().encode(s)

describe('parseSSE', () => {
  it('handles events split across chunks and multibyte boundaries', async () => {
    const bytes = enc('event: answer\ndata: {"text":"流感"}\n\nevent: end\r\ndata: {}\r\n\r\n')
    // 第 30 字节落在「流」的 UTF-8 字节中间
    const chunks = [bytes.slice(0, 7), bytes.slice(7, 30), bytes.slice(30)]
    expect(await collect(streamOf(chunks))).toEqual([
      { event: 'answer', data: '{"text":"流感"}' },
      { event: 'end', data: '{}' },
    ])
  })
  it('joins multi-line data and flushes a final event without blank line', async () => {
    const out = await collect(streamOf([enc('event: a\ndata: x\ndata: y\n\nevent: b\ndata: z')]))
    expect(out).toEqual([{ event: 'a', data: 'x\ny' }, { event: 'b', data: 'z' }])
  })
  it('does not split an event when \r\n straddles chunks', async () => {
    const out = await collect(streamOf([enc('event: a\r\ndata: x\r'), enc('\n\r\n')]))
    expect(out).toEqual([{ event: 'a', data: 'x' }])
  })
})
