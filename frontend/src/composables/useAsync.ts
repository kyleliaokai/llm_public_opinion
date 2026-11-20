import { ref, watch, type Ref, type WatchSource } from 'vue'
import type { Envelope, Meta } from '@/api/types'

export function useAsync<T>(fetcher: () => Promise<Envelope<T>>, deps: WatchSource | WatchSource[]) {
  const data = ref<T | null>(null) as Ref<T | null>
  const meta = ref<Meta | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)
  let seq = 0

  async function run() {
    const id = ++seq
    loading.value = true
    error.value = null
    try {
      const res = await fetcher()
      if (id !== seq) return
      data.value = res.data
      meta.value = res.meta
    } catch (e) {
      if (id !== seq) return
      error.value = e instanceof Error ? e.message : String(e)
      data.value = null
    } finally {
      if (id === seq) loading.value = false
    }
  }

  watch(deps as WatchSource[], run, { immediate: true, deep: true })
  return { data, meta, loading, error, reload: run }
}
