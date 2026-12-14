import type { Envelope } from '@/api/types'

export const CURSOR_REQUEST_LIMIT = 3

export async function loadCursorPage<T extends { items: unknown[]; next_cursor?: string | null }>(
  fetcher: (cursor: string | null) => Promise<Envelope<T>>,
  cursor: string | null,
  isCurrent: () => boolean,
  name = '',
): Promise<Envelope<T>> {
  const visited = new Set<string>()
  if (cursor) visited.add(cursor)
  for (let attempt = 0; ; attempt += 1) {
    const result = await fetcher(cursor)
    const next = result.data.next_cursor
    if (!isCurrent() || result.data.items.length || !next) return result
    if (visited.has(next)) throw new Error(`${name}续查位置未前进，请重试`)
    if (attempt + 1 >= CURSOR_REQUEST_LIMIT) return result
    visited.add(next)
    cursor = next
  }
}
