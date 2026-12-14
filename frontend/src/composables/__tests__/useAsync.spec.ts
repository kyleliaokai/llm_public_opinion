import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { nextTick, ref } from 'vue'
import type { Envelope } from '@/api/types'
import { useAsync } from '../useAsync'

const META = { source: 'mock' as const, as_of: '2026-09-11', note: null }

describe('useAsync', () => {
  it('ignores stale responses', async () => {
    const dep = ref(1)
    const resolvers: Array<(v: any) => void> = []
    const { data } = useAsync<string>(() => new Promise<Envelope<string>>((r) => resolvers.push(r)), dep)
    dep.value = 2
    await nextTick()
    resolvers[1]({ data: 'new', meta: META })
    await flushPromises()
    resolvers[0]({ data: 'old', meta: META })
    await flushPromises()
    expect(data.value).toBe('new')
  })

  it('exposes error message and clears loading', async () => {
    const { error, loading, data } = useAsync(() => Promise.reject(new Error('坏了')), ref(0))
    await flushPromises()
    expect(error.value).toBe('坏了')
    expect(loading.value).toBe(false)
    expect(data.value).toBeNull()
  })

  it('reload refetches', async () => {
    let n = 0
    const { data, reload } = useAsync(() => Promise.resolve({ data: ++n, meta: META }), ref(0))
    await flushPromises()
    reload()
    await flushPromises()
    expect(data.value).toBe(2)
  })
})
