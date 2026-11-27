import { getCurrentScope, onScopeDispose, ref, watch, type Ref, type WatchSource } from 'vue'
import type { Envelope, Meta } from '@/api/types'
import { usePublications, type PublicationOptions } from './usePublications'

export function useAsync<T>(fetcher: () => Promise<Envelope<T>>, deps: WatchSource | WatchSource[], publications?: PublicationOptions) {
  const data = ref<T | null>(null) as Ref<T | null>
  const meta = ref<Meta | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)
  let seq = 0
  let disposed = false
  let refreshPending = false

  async function run() {
    if (disposed) return
    refreshPending = false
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
    } finally {
      if (id === seq) {
        loading.value = false
        if (refreshPending && !disposed) void run()
      }
    }
  }

  watch(deps as WatchSource[], () => {
    data.value = null
    meta.value = null
    void run()
  }, { immediate: true, deep: true })
  if (getCurrentScope()) {
    onScopeDispose(() => { disposed = true; seq += 1 })
    if (publications) usePublications(publications, (reset) => {
      if (reset) {
        data.value = null
        meta.value = null
        void run()
      } else if (loading.value) {
        refreshPending = true
      } else {
        void run()
      }
    })
  }
  return { data, meta, loading, error, reload: run }
}
