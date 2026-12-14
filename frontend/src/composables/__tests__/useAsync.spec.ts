import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'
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


describe('useAsync request lifecycle', () => {
  afterEach(() => { vi.useRealTimers() })

  it('aborts an outdated request when filters change', async () => {
    const dep = ref(1)
    const signals: AbortSignal[] = []
    const scope = effectScope()
    scope.run(() => useAsync((signal) => {
      signals.push(signal)
      return new Promise<Envelope<string>>(() => {})
    }, dep))
    dep.value = 2
    await nextTick()
    expect(signals).toHaveLength(2)
    expect(signals[0]!.aborted).toBe(true)
    expect(signals[1]!.aborted).toBe(false)
    scope.stop()
    expect(signals[1]!.aborted).toBe(true)
  })

  it('only fetches the final filters during rapid changes', async () => {
    vi.useFakeTimers()
    const dep = ref(1)
    const fetcher = vi.fn(async () => ({ data: dep.value, meta: META }))
    const scope = effectScope()
    const result = scope.run(() => useAsync(fetcher, dep, undefined, { debounceMs: 150 }))!
    dep.value = 2
    await nextTick()
    await vi.advanceTimersByTimeAsync(100)
    dep.value = 3
    await nextTick()
    await vi.advanceTimersByTimeAsync(149)
    expect(fetcher).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(fetcher).toHaveBeenCalledTimes(1)
    expect(result.data.value).toBe(3)
    scope.stop()
  })

  it('does not request an inactive tab and aborts when leaving it', async () => {
    const active = ref(false)
    const dep = ref(1)
    const signals: AbortSignal[] = []
    const scope = effectScope()
    const result = scope.run(() => useAsync((signal) => {
      signals.push(signal)
      return new Promise<Envelope<string>>(() => {})
    }, dep, undefined, { enabled: () => active.value }))!
    await result.reload()
    expect(signals).toHaveLength(0)
    active.value = true
    await nextTick()
    expect(signals).toHaveLength(1)
    active.value = false
    await nextTick()
    expect(signals[0]!.aborted).toBe(true)
    expect(result.loading.value).toBe(false)
    dep.value = 2
    await nextTick()
    expect(signals).toHaveLength(1)
    active.value = true
    await nextTick()
    expect(signals).toHaveLength(2)
    scope.stop()
  })

  it('clears a pending debounce when its scope is disposed', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn(async () => ({ data: 1, meta: META }))
    const scope = effectScope()
    scope.run(() => useAsync(fetcher, ref(1), undefined, { debounceMs: 150 }))
    scope.stop()
    await vi.advanceTimersByTimeAsync(200)
    expect(fetcher).not.toHaveBeenCalled()
  })
})
