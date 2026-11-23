// 按当前地区筛选，取全部历史完整周的分病原周声量，计算每个病原的预警状态。
// 全球态势的“预警病原”指标与预警预测页共用这一份计算，保证两处数字一致。
import { computed } from 'vue'
import { getTrend } from '@/api/endpoints'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'
import { HISTORY_START, lastSunday, LEVEL_RANK, statusOf } from '@/utils/volumeForecast'

export function useVolumeStatus() {
  const filters = useFiltersStore()
  const meta = useMetaStore()
  const params = () => ({
    country: filters.country ?? undefined,
    province: filters.country === 'CHN' ? filters.province ?? undefined : undefined,
    start: HISTORY_START,
    end: lastSunday(meta.asOf ?? filters.end),
  })
  const req = useAsync(() => getTrend(params()), params)

  const weeks = computed(() => req.data.value?.dates ?? [])
  const rows = computed(() => (req.data.value?.series ?? []).map((s) => ({
    code: s.pathogen, name: s.name, color: s.color, values: s.values, status: statusOf(s.values),
  })))
  const selected = computed(() => {
    const set = new Set(filters.pathogens)
    return set.size ? rows.value.filter((r) => set.has(r.code)) : rows.value
  })
  /** 所选病原逐周合计 */
  const total = computed(() => {
    const out = weeks.value.map(() => 0)
    for (const r of selected.value) r.values.forEach((v, i) => (out[i] += v))
    return out
  })
  const ranked = computed(() => [...selected.value].sort((a, b) =>
    LEVEL_RANK[b.status.level] - LEVEL_RANK[a.status.level] || LEVEL_RANK[b.status.worst] - LEVEL_RANK[a.status.worst] ||
    (b.status.current / Math.max(b.status.th.alert, 1)) - (a.status.current / Math.max(a.status.th.alert, 1))))
  return { req, weeks, rows, selected, total, ranked }
}
