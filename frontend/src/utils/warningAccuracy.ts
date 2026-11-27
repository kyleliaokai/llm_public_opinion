import type { WarningRecord } from '@/api/types'

const DAY = 86400000
const GROUP_FIELDS = ['region_code', 'source_dataset', 'model_version', 'rule_version', 'rate_unit'] as const
const RECONSTRUCTED = 'reconstructed_from_current_source_snapshot_not_original_issue_history'

export type WarningRange = '26' | '52' | 'all'
export interface WarningWindow { start: string | null; end: string | null }

function dateValue(value: string | null): number | null {
  const day = value?.slice(0, 10) ?? ''
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return null
  const time = Date.parse(`${day}T00:00:00Z`)
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === day ? time : null
}

export function warningWindow(rows: WarningRecord[], range: WarningRange): WarningWindow {
  const dates = rows.map((row) => dateValue(row.record_type === 'history' ? row.end_date
    : row.record_type === 'forecast' ? row.forecast_origin_date : null)).filter((value): value is number => value !== null)
  if (!dates.length) return { start: null, end: null }
  const end = Math.max(...dates)
  const first = range === 'all' ? Math.min(...dates) : end - (Number(range) - 1) * 7 * DAY
  const start = first - ((new Date(first).getUTCDay() + 6) % 7) * DAY
  return { start: new Date(start).toISOString().slice(0, 10), end: new Date(end).toISOString().slice(0, 10) }
}

export function inWarningWindow(value: string | null, window: WarningWindow): boolean {
  const time = dateValue(value)
  const start = dateValue(window.start)
  const end = dateValue(window.end)
  return time !== null && start !== null && end !== null && time >= start && time <= end
}

function targetKey(row: WarningRecord): string | null {
  const start = dateValue(row.start_date)
  const end = dateValue(row.end_date)
  if (start === null || end === null || end - start !== 6 * DAY || new Date(start).getUTCDay() !== 1
    || row.year === null || row.week === null || !Number.isInteger(row.year)
    || !Number.isInteger(row.week) || row.week < 1 || row.week > 53) return null
  return JSON.stringify([row.year, row.week, start, end])
}

const validRate = (value: number | null): value is number => value !== null && Number.isFinite(value) && value >= 0 && value <= 1

export function warningAccuracy(rows: WarningRecord[], subject: WarningRecord | undefined, window: WarningWindow) {
  const points = [1, 2, 3, 4].map((horizon) => ({ horizon, mape: null as number | null, samples: 0 }))
  const result = { points, ...window, reconstructed: false, skippedZero: 0 }
  if (!subject || subject.region_code !== 'South' || subject.rate_unit !== 'proportion_0_to_1'
    || !subject.source_dataset || !subject.model_version) return result
  const records = rows.filter((row) => GROUP_FIELDS.every((field) => row[field] === subject[field]))
  const actuals = new Map<string, number | null>()
  for (const row of records.filter((item) => item.record_type === 'history')) {
    const key = targetKey(row)
    if (key === null || !validRate(row.actual_rate) || !inWarningWindow(row.start_date, window)
      || !inWarningWindow(row.end_date, window)) continue
    const previous = actuals.get(key)
    actuals.set(key, previous !== undefined && previous !== row.actual_rate ? null : row.actual_rate)
  }
  const pairs = new Map<string, { predictions: Partial<Record<'clinical' | 'clinical_opinion', number | null>>;
    actual: number; horizon: number; reconstructed: boolean }>()
  for (const row of records.filter((item) => item.record_type === 'forecast')) {
    const type = row.forecast_type
    if (type !== 'clinical' && type !== 'clinical_opinion') continue
    const key = targetKey(row)
    const actual = key === null ? undefined : actuals.get(key)
    const origin = dateValue(row.forecast_origin_date)
    if (actual == null || origin === null || !inWarningWindow(row.forecast_origin_date, window)
      || !validRate(row.predicted_rate) || row.horizon === null
      || !Number.isInteger(row.horizon) || row.horizon < 1 || row.horizon > 4) continue
    const originStart = origin - ((new Date(origin).getUTCDay() + 6) % 7) * DAY
    if (dateValue(row.start_date)! - originStart !== row.horizon * 7 * DAY) continue
    const pairKey = JSON.stringify([origin, key, row.horizon])
    const pair = pairs.get(pairKey) ?? { predictions: {}, actual, horizon: row.horizon, reconstructed: false }
    const previous = pair.predictions[type]
    pair.predictions[type] = previous !== undefined && previous !== row.predicted_rate ? null : row.predicted_rate
    pair.reconstructed ||= row.archive_kind === RECONSTRUCTED
    pairs.set(pairKey, pair)
  }
  const errors = points.map(() => ({ clinical: [] as number[], opinion: [] as number[] }))
  for (const pair of pairs.values()) {
    const { clinical, clinical_opinion: opinion } = pair.predictions
    if (clinical == null || opinion == null) continue
    if (pair.actual === 0) {
      result.skippedZero++
      continue
    }
    errors[pair.horizon - 1]!.clinical.push(Math.abs(clinical - pair.actual) / pair.actual * 100)
    errors[pair.horizon - 1]!.opinion.push(Math.abs(opinion - pair.actual) / pair.actual * 100)
    result.reconstructed ||= pair.reconstructed
  }
  for (const point of points) {
    const values = errors[point.horizon - 1]!
    point.samples = values.clinical.length
    point.mape = point.samples ? Math.min(
      values.clinical.reduce((total, value) => total + value, 0) / point.samples,
      values.opinion.reduce((total, value) => total + value, 0) / point.samples,
    ) : null
  }
  return result
}
