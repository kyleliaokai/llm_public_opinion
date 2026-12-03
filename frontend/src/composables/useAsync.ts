import { getCurrentScope, onScopeDispose, ref, watch, type Ref, type WatchSource } from 'vue'
import type { Envelope, Meta } from '@/api/types'
import { usePublications, type PublicationOptions } from './usePublications'

interface AsyncOptions {
  enabled?: () => boolean
  debounceMs?: number
}

export function useAsync<T>(
  fetcher: (signal: AbortSignal) => Promise<Envelope<T>>,
  deps: WatchSource | WatchSource[],
  publications?: PublicationOptions,
  options: AsyncOptions = {},
) {
  const data = ref<T | null>(null) as Ref<T | null>
  const meta = ref<Meta | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)
  let seq = 0
  let disposed = false
  let refreshPending = false
  let controller: AbortController | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  const enabled = () => options.enabled?.() ?? true

  function cancel() {
    seq += 1
    controller?.abort()
    clearTimeout(timer)
    timer = undefined
    refreshPending = false
    loading.value = false
  }

  async function run() {
    if (disposed || !enabled()) return
    cancel()
    controller = new AbortController()
    const id = seq
    loading.value = true
    error.value = null
    try {
      const res = await fetcher(controller.signal)
      if (id !== seq) return
      data.value = res.data
      meta.value = res.meta
    } catch (e) {
      if (id !== seq) return
      error.value = e instanceof Error ? e.message : String(e)
    } finally {
      if (id === seq) {
        loading.value = false
        if (refreshPending && !disposed) schedule()
      }
    }
  }

  function schedule() {
    if (disposed || !enabled()) return
    clearTimeout(timer)
    if (options.debounceMs) {
      loading.value = true
      timer = setTimeout(() => { void run() }, options.debounceMs)
    } else {
      void run()
    }
  }

  const sources = Array.isArray(deps) ? deps : [deps]
  watch([...sources, enabled], () => {
    cancel()
    data.value = null
    meta.value = null
    error.value = null
    schedule()
  }, { immediate: true, deep: true })
  if (getCurrentScope()) {
    onScopeDispose(() => { disposed = true; cancel() })
    if (publications) usePublications(publications, (reset) => {
      if (reset) {
        cancel()
        data.value = null
        meta.value = null
        schedule()
      } else if (loading.value) {
        refreshPending = true
      } else {
        schedule()
      }
    })
  }
  return { data, meta, loading, error, reload: run }
}
