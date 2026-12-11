export interface SSEEvent { event: string; data: string }

function parseBlock(block: string): SSEEvent | null {
  let event = 'message'
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line === '' || line.startsWith(':')) continue
    const i = line.indexOf(':')
    const field = i < 0 ? line : line.slice(0, i)
    let value = i < 0 ? '' : line.slice(i + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') event = value
    else if (field === 'data') data.push(value)
  }
  return data.length ? { event, data: data.join('\n') } : null
}

export async function* parseSSE(body: ReadableStream<Uint8Array>): AsyncGenerator<SSEEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buf = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      buf += decoder.decode(value, { stream: !done })
      // 末尾孤立的 \r 可能与下一块开头的 \n 组成 \r\n，留到下一轮再归一化
      const keep = !done && buf.endsWith('\r') ? '\r' : ''
      if (keep) buf = buf.slice(0, -1)
      buf = buf.replace(/\r\n?/g, '\n') 
      let i: number
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const ev = parseBlock(buf.slice(0, i))
        buf = buf.slice(i + 2)
        if (ev) yield ev
      }
      buf += keep
      if (done) break
    }
    const last = parseBlock(buf)
    if (last) yield last
  } finally {
    reader.releaseLock()
  }
}
