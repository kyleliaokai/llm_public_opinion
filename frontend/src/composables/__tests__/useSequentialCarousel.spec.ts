import { effectScope, nextTick, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useSequentialCarousel } from '../useSequentialCarousel'

beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
})
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

function setup(values = ['A', 'B', 'C', 'D']) {
  const scope = effectScope()
  const items = ref(values)
  const enabled = ref(true)
  const key = ref('first')
  const carousel = scope.run(() => useSequentialCarousel(items, {
    enabled: () => enabled.value, scope: () => key.value,
  }))!
  return { scope, items, enabled, key, carousel }
}

describe('automatic sequential carousel', () => {
  it('slides one record every five seconds, wraps, and clears timers on disposal', async () => {
    const { scope, carousel } = setup()
    try {
      expect(carousel.trackItems.value.filter(item => !item.buffer).map(item => item.item)).toEqual(['A', 'B', 'C'])
      expect(carousel.trackItems.value.at(-1)).toMatchObject({ item: 'D', buffer: true })
      await vi.advanceTimersByTimeAsync(5000)
      expect(carousel.moving.value).toBe(true)
      expect(carousel.index.value).toBe(0)
      await vi.advanceTimersByTimeAsync(450)
      expect(carousel.moving.value).toBe(false)
      expect(carousel.active.value).toBe('B')
      await vi.advanceTimersByTimeAsync(15000)
      expect(carousel.active.value).toBe('A')
    } finally { scope.stop() }
    expect(vi.getTimerCount()).toBe(0)
  })

  it('pauses for pointer, keyboard focus and hidden tabs, then resumes', async () => {
    const { scope, carousel } = setup()
    try {
      carousel.hovered.value = true
      await vi.advanceTimersByTimeAsync(10000)
      expect(carousel.index.value).toBe(0)
      carousel.hovered.value = false
      carousel.focused.value = true
      await vi.advanceTimersByTimeAsync(5000)
      expect(carousel.index.value).toBe(0)
      carousel.focused.value = false
      vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
      await vi.advanceTimersByTimeAsync(5000)
      expect(carousel.index.value).toBe(0)
      vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
      await vi.advanceTimersByTimeAsync(5450)
      expect(carousel.index.value).toBe(1)
    } finally { scope.stop() }
  })

  it('cancels an in-flight slide when filters, records or loading change', async () => {
    const { scope, carousel, items, enabled, key } = setup()
    try {
      await vi.advanceTimersByTimeAsync(5000)
      key.value = 'second'
      await nextTick()
      await vi.advanceTimersByTimeAsync(450)
      expect(carousel.index.value).toBe(0)
      expect(carousel.moving.value).toBe(false)
      enabled.value = false
      await nextTick()
      expect(carousel.active.value).toBeUndefined()
      expect(vi.getTimerCount()).toBe(0)
      enabled.value = true
      items.value = ['Only']
      await nextTick()
      expect(carousel.active.value).toBe('Only')
      expect(carousel.trackItems.value).toHaveLength(1)
      expect(vi.getTimerCount()).toBe(0)
      items.value = []
      await nextTick()
      expect(carousel.trackItems.value).toEqual([])
    } finally { scope.stop() }
  })

  it('keeps manual navigation working without a delayed double advance', async () => {
    const { scope, carousel } = setup()
    try {
      await vi.advanceTimersByTimeAsync(5000)
      carousel.move(1)
      await vi.advanceTimersByTimeAsync(450)
      expect(carousel.active.value).toBe('B')
      expect(carousel.moving.value).toBe(false)
      carousel.move(-1)
      expect(carousel.active.value).toBe('A')
      carousel.move(-1)
      expect(carousel.active.value).toBe('D')
    } finally { scope.stop() }
  })
})
