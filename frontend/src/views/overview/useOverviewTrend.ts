import { inject, provide, type InjectionKey } from 'vue'
import { getTrend } from '@/api/endpoints'
import type { TrendData } from '@/api/types'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'

type TrendRequest = ReturnType<typeof useAsync<TrendData>>
const trendKey: InjectionKey<TrendRequest> = Symbol('overview-trend')

function createTrendRequest() {
  const filters = useFiltersStore()
  return useAsync((signal) => getTrend(filters.params(), signal), () => filters.params(),
    { datasets: ['daily_count'] }, { debounceMs: 150 })
}

export function provideOverviewTrend() {
  const request = createTrendRequest()
  provide(trendKey, request)
  return request
}

export function useOverviewTrend() {
  return inject(trendKey, null) ?? createTrendRequest()
}
