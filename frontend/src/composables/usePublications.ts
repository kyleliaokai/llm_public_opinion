import { onScopeDispose, watch } from 'vue'
import { getPublications } from '@/api/endpoints'
import type { PublicationDataset } from '@/api/types'
import { useAppStore } from '@/stores/app'
import { createPublicationPoller } from '@/utils/publications'

const publications = createPublicationPoller(async (signal) => (await getPublications(signal)).data)

export interface PublicationOptions {
  datasets: readonly PublicationDataset[]
  enabled?: () => boolean
}

export function usePublications(options: PublicationOptions, refresh: (reset: boolean) => void) {
  const app = useAppStore()
  let unsubscribe: (() => void) | undefined
  let subscribed = false
  watch(() => !app.demoMode && (options.enabled?.() ?? true), (enabled) => {
    unsubscribe?.()
    unsubscribe = enabled ? publications.subscribe(options.datasets, refresh) : undefined
    if (enabled) {
      if (subscribed) refresh(false)
      subscribed = true
    }
  }, { immediate: true, flush: 'sync' })
  onScopeDispose(() => { unsubscribe?.() })
}
