import { computed, onScopeDispose, ref, watch, type Ref, type WatchSource } from 'vue'

export function useSequentialCarousel<T>(items: Ref<T[]>, options: {
  enabled?: () => boolean; scope?: WatchSource; capacity?: () => number
} = {}) {
  const index = ref(0)
  const moving = ref(false)
  const hovered = ref(false)
  const focused = ref(false)
  const enabled = () => options.enabled?.() ?? true
  const visibleCount = computed(() => Math.min(options.capacity?.() ?? 3, items.value.length))
  const active = computed(() => enabled() ? items.value[index.value] : undefined)
  const trackItems = computed(() => {
    const count = items.value.length
    if (!count) return []
    return Array.from({ length: visibleCount.value + (count > 1 ? 1 : 0) }, (_, slot) => {
      const itemIndex = (index.value + slot) % count
      return { item: items.value[itemIndex]!, slot, current: itemIndex === index.value,
        buffer: slot === visibleCount.value }
    })
  })
  let timer: ReturnType<typeof setInterval> | undefined
  let settle: ReturnType<typeof setTimeout> | undefined
  function clear() {
    clearInterval(timer)
    clearTimeout(settle)
    moving.value = false
  }
  watch([items, enabled, options.scope ?? (() => '')], () => {
    clear()
    index.value = 0
    if (enabled() && items.value.length > 1) timer = setInterval(() => {
      if (hovered.value || focused.value || moving.value || document.hidden) return
      moving.value = true
      settle = setTimeout(() => {
        index.value = (index.value + 1) % items.value.length
        moving.value = false
      }, 450)
    }, 5000)
  }, { immediate: true })
  function move(step: number) {
    clearTimeout(settle)
    moving.value = false
    if (enabled() && items.value.length) index.value = (index.value + step + items.value.length) % items.value.length
  }
  onScopeDispose(clear)
  return { index, moving, hovered, focused, visibleCount, active, trackItems, move }
}
