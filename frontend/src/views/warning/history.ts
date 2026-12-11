import type { VolumeWarningItem } from '@/api/types'
import { addDays } from '@/utils/date'

/** Restore absent days for one visible chart without dropping any reported observation. */
export function expandHistory(item: VolumeWarningItem, start: string, end: string, today: string): VolumeWarningItem {
  const observations = new Map(item.history.map(point => [point.date, point]))
  const history: VolumeWarningItem['history'] = []
  for (let day = start; day <= end; day = addDays(day, 1)) {
    history.push(observations.get(day) ?? {
      date: day, value: null, partial: day >= today, weekly_value: null, previous_week_value: null,
      weekly_change: null, weekly_growth: null, baseline: null, alert_threshold: null,
      warning_grade: null, thresholds: [], level: 'insufficient',
    })
  }
  return { ...item, history }
}
